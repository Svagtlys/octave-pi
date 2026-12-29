"""octave-recall MCP server — object memory tools for pi sessions (P3-3).

Spawned by pi via the built-in ``octave-recall`` stdio entry in the
rendered mcp.json. State per process: one user (OCTAVE_RECALL_USER_ID),
lazy DB wiring from the standard Octave env. Every tool returns plain
text a model can read; errors are sentences, not exceptions.
"""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from mcp.server.fastmcp import FastMCP
from sqlalchemy.ext.asyncio import AsyncEngine

from octave.db.agent_messaging import (
    AgentInboxStore,
    AgentNameError,
)
from octave.db.agent_store import AgentDefinitionStore
from octave.db.config import DatabaseSettings
from octave.db.model_tags import ModelTagStore
from octave.db.models import Agent, Session, User, VaultItem
from octave.db.registry import default_registry
from octave.db.types import (
    AgentAssignments,
    TagModelBinding,
    UserRole,
    VaultKind,
)
from octave.db.vault_store import VaultStore

from .lemonade import EmbeddingError, embed, embedding_model_name

mcp = FastMCP("octave-recall")

_KINDS = {str(k): k for k in VaultKind}

_CTX: dict[str, dict[str, Any]] = {}

_OWNER_CV: ContextVar[str | None] = ContextVar("octave_recall_owner", default=None)


@contextmanager
def request_owner(owner: str) -> Iterator[None]:
    """Bind the acting user for in-process callers (device REST endpoint)."""
    token = _OWNER_CV.set(owner)
    try:
        yield
    finally:
        _OWNER_CV.reset(token)


def _fail(msg: str) -> str:
    return f"recall error: {msg}"


async def _ctx() -> dict[str, Any]:
    """Per-owner lazy wiring: settings -> adapter -> engine -> factory.

    Owner resolves from the ``request_owner`` contextvar first (in-server
    REST callers, e.g. the device recall endpoint), then from the stdio
    process's OCTAVE_RECALL_USER_ID env. Each owner gets its own engine —
    the stdio server's classic single-owner path is unchanged."""
    owner = _OWNER_CV.get() or os.environ.get("OCTAVE_RECALL_USER_ID")
    if not owner:
        raise RuntimeError("OCTAVE_RECALL_USER_ID is not set")
    ctx = _CTX.get(owner)
    if ctx is None:
        config = DatabaseSettings().to_db_config()
        from dataclasses import replace as _replace

        # IMMEDIATE BEGIN is ONLY safe for the dedicated stdio writer
        # process (one flow per request). Inside the app (contextvar
        # owners via /api/devices/recall) the request already holds an
        # app session — IMMEDIATE here is the self-deadlock we fixed
        # globally. Defer when serving in-process callers.
        from_process_env = _OWNER_CV.get() is None
        config = _replace(config, write_immediate=from_process_env)
        adapter = default_registry.create(config)
        engine: AsyncEngine = adapter.make_engine()
        ctx = {
            "factory": adapter.make_session_factory(engine),
            "adapter": adapter,
            "owner": owner,
            "dim": config.embedding_dim,
        }
        _CTX[owner] = ctx
    return ctx


@mcp.tool()
async def recall_memory(query: str, kind: str | None = None, limit: int = 5) -> str:
    """Semantic search over the user's memory vault.

    query: what you are looking for, as a sentence. kind: optional filter
    (note, preference, skill, prompt, session_summary, transcript_chunk).
    Returns the closest memories with distances.
    """
    try:
        ctx = await _ctx()
    except RuntimeError as exc:
        return _fail(str(exc))
    if kind is not None and kind not in _KINDS:
        return _fail(f"unknown kind {kind!r}; one of {sorted(_KINDS)}")
    try:
        vec = await embed(query)
    except EmbeddingError as exc:
        return _fail(str(exc))
    if len(vec) != ctx["dim"]:
        return _fail(
            f"embedding width {len(vec)} != configured {ctx['dim']}; "
            "align OCTAVE_DB_EMBEDDING_DIM with OCTAVE_EMBED_MODEL"
        )
    async with ctx["factory"]() as session:
        hits = await VaultStore(ctx["adapter"], session).search(
            user_id=ctx["owner"],
            embedding=vec,
            kind=_KINDS[kind] if kind else None,
            limit=max(1, min(int(limit), 20)),
        )
    if not hits:
        return "no memories found for that query."
    lines = []
    for h in hits:
        body = h.item.content
        if len(body) > 600:
            body = body[:600] + "…"
        lines.append(f"- [{h.item.kind}] {h.item.name} (d={h.distance:.3f}): {body}")
    return "\n".join(lines)


@mcp.tool()
async def remember(name: str, content: str, kind: str = "note") -> str:
    """Store a durable memory about the user's world.

    Use for facts with long half-lives: object locations, purchases,
    people, routines. kind: note (default), preference, skill, prompt.
    Re-statements of an existing fact should upsert under the SAME name.
    """
    try:
        ctx = await _ctx()
    except RuntimeError as exc:
        return _fail(str(exc))
    if kind not in _KINDS:
        return _fail(f"unknown kind {kind!r}; one of {sorted(_KINDS)}")
    try:
        vec = await embed(f"{name}. {content}")
    except EmbeddingError as exc:
        return _fail(str(exc))
    if len(vec) != ctx["dim"]:
        return _fail(
            f"embedding width {len(vec)} != configured {ctx['dim']}; "
            "align OCTAVE_DB_EMBEDDING_DIM with OCTAVE_EMBED_MODEL"
        )
    async with ctx["factory"]() as session:
        await VaultStore(ctx["adapter"], session).upsert(
            item_id=f"recall:{uuid.uuid4().hex}",
            user_id=ctx["owner"],
            kind=_KINDS[kind],
            name=name,
            content=content,
            meta={"source": "recall-mcp"},
            embedding=vec,
            embedding_model=embedding_model_name(),
        )
        await session.commit()
    return f"stored [{kind}] {name!r}."


@mcp.tool()
async def list_memories(kind: str | None = None, limit: int = 20) -> str:
    """List recent memories (newest first), optionally filtered by kind."""
    try:
        ctx = await _ctx()
    except RuntimeError as exc:
        return _fail(str(exc))
    if kind is not None and kind not in _KINDS:
        return _fail(f"unknown kind {kind!r}; one of {sorted(_KINDS)}")
    async with ctx["factory"]() as session:
        items = await VaultStore(ctx["adapter"], session).list_items(
            user_id=ctx["owner"],
            kind=_KINDS[kind] if kind else None,
            limit=max(1, min(int(limit), 100)),
        )
    if not items:
        return "no memories stored yet."
    return "\n".join(f"- [{i.kind}] {i.name}" for i in reversed(items))


@mcp.tool()
async def list_agents() -> str:
    """List the agent definitions available in this household.

    An agent is a named persona (prompt + model capability tags) the user
    can pick per session. Use this before create_agent to avoid duplicating
    an existing name."""
    try:
        ctx = await _ctx()
    except RuntimeError as exc:
        return _fail(str(exc))
    async with ctx["factory"]() as session:
        store = AgentDefinitionStore(session)
        await store.ensure_default()
        rows = await store.list_all()
        await session.commit()
    if not rows:
        return "no agent definitions yet (the built-in default is implicit)."
    lines = []
    for row in rows:
        tags = list((row.model_binding or {}).get("tags") or [])
        has_prompt = bool((row.assignments or {}).get("prompt"))
        lines.append(
            f"- {row.name} (id={row.id}, tags={', '.join(tags) or '—'}, "
            f"prompt={'yes' if has_prompt else 'no'})"
        )
    return "\n".join(lines)


@mcp.tool()
async def list_model_tags() -> str:
    """List the model capability tags defined in Settings → Model tags.

    create_agent requires at least one of these tags to exist; this is how
    you discover valid tag names (e.g. 'thinking', 'vision', or custom)."""
    try:
        ctx = await _ctx()
    except RuntimeError as exc:
        return _fail(str(exc))
    async with ctx["factory"]() as session:
        defs = await ModelTagStore(session).list_tag_defs()
    if not defs:
        return (
            "no model tags are defined yet — the owner must create them in "
            "Settings → Model tags before an agent can be bound to one."
        )
    lines = [
        f"- {d.name}" + (f": {d.description}" if d.description else "") for d in defs
    ]
    return "\n".join(lines)


@mcp.tool()
async def create_agent(
    name: str, model_tags: list[str], prompt: str | None = None
) -> str:
    """Create a new agent definition (owner-only).

    An agent is a named persona the user can pick per session — its prompt
    plus the model capability tags it needs.

    name: human-readable, 1-64 characters. model_tags: capability tags that
    already exist in Settings → Model tags (call list_model_tags to see
    them; at least one required). prompt: optional system-prompt text for
    this agent (persona, tone, rules); omit to inherit the default prompt.
    The definition appears in the chat picker and the Agents page from the
    next session onward."""
    try:
        ctx = await _ctx()
    except RuntimeError as exc:
        return _fail(str(exc))
    owner_id = ctx["owner"]
    name = (name or "").strip()
    if not name or len(name) > 64:
        return _fail("name must be 1-64 characters")
    tags = [t.strip() for t in (model_tags or []) if t and t.strip()]
    if not tags:
        return _fail(
            "at least one model tag is required — call list_model_tags to see "
            "valid names"
        )
    async with ctx["factory"]() as session:
        user = await session.get(User, owner_id)
        if user is None or user.role != UserRole.OWNER:
            return _fail(
                "agent creation is owner-only and this account is a member — "
                "ask the owner to create it"
            )
        unknown = [
            t
            for t in tags
            if await ModelTagStore(session).get_tag_def(t) is None
        ]
        if unknown:
            return _fail(
                f"unknown model tag(s): {', '.join(unknown)} — call "
                "list_model_tags to see valid names"
            )
        assignments = None
        if prompt and prompt.strip():
            assignments = AgentAssignments(prompt=prompt.strip())
        row = await AgentDefinitionStore(session).create(
            name=name,
            model_binding=TagModelBinding(kind="tag", tags=tags),
            assignments=assignments,
        )
        await session.commit()
    created = f"created agent {row.name!r} (id={row.id}) with tags [{', '.join(tags)}]"
    if assignments:
        created += " and a custom prompt"
    return (
        created
        + ". It is now available in the chat picker and the Agents page."
    )


@mcp.tool()
async def update_agent(
    agent_id: str,
    prompt: str | None = None,
    model_tags: list[str] | None = None,
) -> str:
    """Update one existing agent definition (owner-only).

    agent_id: the id shown by list_agents. prompt: replacement system-prompt
    text; pass an empty string to clear it back to the default. model_tags:
    FULL replacement of the tag set (not a merge) — every name must already
    exist in Settings → Model tags (call list_model_tags). Provide at least
    one of prompt / model_tags. The agent keeps its id and name — this never
    renames or recreates it; edits apply from the next turn/session."""
    try:
        ctx = await _ctx()
    except RuntimeError as exc:
        return _fail(str(exc))
    owner_id = ctx["owner"]
    if prompt is None and model_tags is None:
        return _fail(
            "nothing to update — pass a prompt (or \"\" to clear it) "
            "and/or model_tags"
        )
    async with ctx["factory"]() as session:
        user = await session.get(User, owner_id)
        if user is None or user.role != UserRole.OWNER:
            return _fail(
                "agent editing is owner-only and this account is a member — "
                "ask the owner to make the change"
            )
        store = AgentDefinitionStore(session)
        agent = await store.get(agent_id)
        if agent is None:
            return _fail(
                f"agent not found (id={agent_id!r}) — call list_agents to see "
                "what exists"
            )
        tags: list[str] | None = None
        if model_tags is not None:
            tags = [t.strip() for t in model_tags if t and t.strip()]
            if not tags:
                return _fail(
                    "model_tags must not be empty — pass at least one valid "
                    "tag, or omit the field"
                )
            unknown = [
                t for t in tags if await ModelTagStore(session).get_tag_def(t) is None
            ]
            if unknown:
                valid = ", ".join(
                    d.name for d in await ModelTagStore(session).list_tag_defs()
                )
                return _fail(
                    f"unknown model tag(s): {', '.join(unknown)} — valid tags: "
                    f"{valid or 'none defined yet'}"
                )
        changed = []
        if tags is not None:
            await store.update_definition(
                agent_id, model_binding=TagModelBinding(kind="tag", tags=tags)
            )
            changed.append(f"tags → [{', '.join(tags)}]")
        if prompt is not None:
            await store.update_assignments(agent_id, {"prompt": prompt.strip() or None})
            changed.append("prompt set" if prompt.strip() else "prompt cleared")
        await session.commit()
    return (
        f"updated agent {agent.name!r} (id={agent.id}): {', '.join(changed)}. "
        "It keeps its id and name, and the change applies from the next "
        "turn/session. If this is your own definition, note that the new "
        "prompt takes effect in your own context from that turn."
    )


@mcp.tool()
async def delete_agent(agent_id: str, confirmed: bool = False) -> str:
    """Delete one agent definition (owner-only, two-step confirm).

    First call names the target and describes the consequences but does NOT
    delete. Relay that to the user; after their explicit approval, call
    again with confirmed=true to perform the hard delete. Sessions that
    used the agent keep their full history (the agent reference simply
    clears); automations bound to it lose the binding. The built-in
    'octave-default' agent cannot be deleted."""
    try:
        ctx = await _ctx()
    except RuntimeError as exc:
        return _fail(str(exc))
    owner_id = ctx["owner"]
    async with ctx["factory"]() as session:
        user = await session.get(User, owner_id)
        if user is None or user.role != UserRole.OWNER:
            return _fail(
                "agent deletion is owner-only and this account is a member — "
                "ask the owner to delete it"
            )
        store = AgentDefinitionStore(session)
        agent = await store.get(agent_id)
        if agent is None:
            return _fail(
                f"agent not found (id={agent_id!r}) — call list_agents to see "
                "what exists"
            )
        if agent.id == "octave-default":  # parity with REST DELETE 409
            return _fail("the built-in default agent cannot be deleted")
        if not confirmed:
            tags = list((agent.model_binding or {}).get("tags") or [])
            has_prompt = bool((agent.assignments or {}).get("prompt"))
            return (
                f"about to delete agent {agent.name!r} (id={agent.id}) — "
                f"tags: [{', '.join(tags) or '—'}], custom prompt: "
                f"{'yes' if has_prompt else 'no'}. Sessions that used it keep "
                "their history and fall back to the default agent; "
                "automations bound to it lose the binding. Nothing was "
                "deleted yet — ask the user for explicit approval, then call "
                "delete_agent again with confirmed=true."
            )
        name, agent_id_ = agent.name, agent.id
        await store.delete(agent_id)
        await session.commit()
    return (
        f"deleted agent {name!r} (id={agent_id_}). It is gone from the chat "
        "picker and the Agents page; its sessions keep their history."
    )


@mcp.tool()
async def list_agent_results(
    agent_name: str | None = None,
    limit: int = 10,
) -> str:
    """List completed agent results (session summaries), newest first.

    Each result is one finished session: its title, a 2-3 sentence summary
    of what was done or decided, the agent that ran it, and when it
    completed. This is how you REQUEST results from other agents before
    building on their work. Use agent_name to ask for one agent's results
    (e.g. after delegating work to it); omit it to see everything.
    Fetch the full text of one with get_agent_result(session_id)."""
    try:
        ctx = await _ctx()
    except RuntimeError as exc:
        return _fail(str(exc))
    owner_id = ctx["owner"]
    if limit < 1:
        return _fail("limit must be >= 1")
    limit = min(limit, 25)
    from sqlalchemy import select

    async with ctx["factory"]() as session:
        items = (
            (await session.execute(
                select(VaultItem)
                .where(
                    VaultItem.user_id == owner_id,
                    VaultItem.kind == str(VaultKind.SESSION_SUMMARY),
                )
                .order_by(VaultItem.updated_at.desc(), VaultItem.id.desc())
                .limit(500)
            ))
            .scalars()
            .all()
        )
        sessions = (
            (await session.execute(
                select(Session).where(
                    Session.created_by_user_id == owner_id
                )
            ))
            .scalars()
            .all()
        )
        agent_names: dict[str, str] = {}
        for s in sessions:
            if s.agent_id:
                agent = await session.get(Agent, s.agent_id)
                agent_names[s.id] = agent.name if agent else "unassigned"
            else:
                agent_names[s.id] = "unassigned"

    wanted = agent_name.strip().lower() if agent_name and agent_name.strip() else None
    results: list[dict[str, Any]] = []
    for item in items:
        meta = item.meta if isinstance(item.meta, dict) else {}
        sid = meta.get("session_id")
        if not isinstance(sid, str) or not sid:
            continue
        agent = agent_names.get(sid, "unassigned")
        if wanted and agent.lower() != wanted:
            continue
        results.append(
            {
                "session_id": sid,
                "agent": agent,
                "title": item.name,
                "summary": item.content,
                "model": meta.get("model_name"),
                "updated_at": item.updated_at.isoformat() if item.updated_at else None,
            }
        )
        if len(results) >= limit:
            break
    return json.dumps(
        {"count": len(results), "results": results}, ensure_ascii=False
    )


@mcp.tool()
async def get_agent_result(session_id: str) -> str:
    """Fetch one agent result in full by session id.

    Returns the complete recorded outcome of that session as JSON — title,
    full summary text, the agent that ran it, model, and timestamp. Use a
    session id from list_agent_results. If that session has no recorded
    result yet (not summarized), you get a sentence saying so; nothing is
    generated on demand here."""
    try:
        ctx = await _ctx()
    except RuntimeError as exc:
        return _fail(str(exc))
    owner_id = ctx["owner"]

    async with ctx["factory"]() as session:
        row = await session.get(Session, session_id)
        if row is None or row.created_by_user_id != owner_id:
            return (
                f"no result for session {session_id!r} — check "
                "list_agent_results for valid ids"
            )
        item = await session.get(VaultItem, f"session_summary:{session_id}")
        meta = item.meta if (item and isinstance(item.meta, dict)) else {}
        if item is None or meta.get("session_id") != session_id:
            return (
                f"no result recorded yet for session {session_id!r} — it has "
                "not been summarized"
            )
        agent = None
        if row.agent_id:
            agent = await session.get(Agent, row.agent_id)
            agent = agent.name if agent else "unassigned"
        payload = {
            "session_id": session_id,
            "agent": agent or "unassigned",
            "title": item.name,
            "result": item.content,
            "model": meta.get("model_name"),
            "updated_at": item.updated_at.isoformat() if item.updated_at else None,
        }
    return json.dumps(payload, ensure_ascii=False)


@mcp.tool()
async def send_agent_message(
    to_name: str, message: str, from_name: str | None = None
) -> str:
    """Send a direct note to another agent (agent-to-agent messaging).

    to_name: the named agent to address (a name from list_agents, or its id).
    from_name: your own name when you are a named agent (e.g. 'Planner') so
      the recipient knows who wrote it; omit when speaking as the default
      assistant (the recipient then sees 'assistant'). message: the note —
      one self-contained handoff: context, what you did or found, what you
      need back (max 4000 chars). Delivery is durable, not live: the
      recipient gets it at their next session start (auto-injected into
      their prompt) or mid-session via read_agent_inbox. For anything the
      USER must see now, say it in your reply instead."""
    try:
        ctx = await _ctx()
    except RuntimeError as exc:
        return _fail(str(exc))
    async with ctx["factory"]() as session:
        store = AgentInboxStore(session)
        target = (to_name or "").strip()
        sender = (from_name or "").strip()
        if not target:
            return _fail("to_name is required — see list_agents for valid names")
        try:
            to_agent = await store.resolve(target)
            from_agent = None
            if sender:
                from_agent = await store.resolve(sender)
            await store.send(
                from_agent=from_agent, to_agent=to_agent, body=message
            )
            to_label = to_agent.name
        except AgentNameError as exc:
            return _fail(
                f"no such agent as {exc.name!r} — valid: {', '.join(exc.valid)}"
            )
        except ValueError as exc:
            return _fail(str(exc))
        await session.commit()
    full = (message or "").strip().replace("\n", " ")
    preview = full[:80] + ("…" if len(full) > 80 else "")
    return (
        f"Delivered to {to_label}'s inbox: \"{preview}\" — they see it at "
        "their next session start or via read_agent_inbox."
    )


@mcp.tool()
async def read_agent_inbox(agent_name: str, limit: int = 15) -> str:
    """Read a named agent's inbox (messages addressed to them), newest first.

    agent_name: the agent whose inbox to read (a name from list_agents). Use
    this mid-session to check for notes other agents left for you, or to
    look up what was sent before your last session start. Each line shows
    sender, UTC time, the note, and whether it has already been delivered
    into a spawn prompt ('delivered') or is still pending ("pending")."""
    try:
        ctx = await _ctx()
    except RuntimeError as exc:
        return _fail(str(exc))
    async with ctx["factory"]() as session:
        store = AgentInboxStore(session)
        try:
            agent = await store.resolve(agent_name)
            rows = await store.inbox(agent.id, limit=limit)
            agent_label = agent.name
        except AgentNameError as exc:
            return _fail(
                f"no such agent as {exc.name!r} — valid: {', '.join(exc.valid)}"
            )
    if not rows:
        return f"{agent_label}'s inbox is empty."
    lines = [f"Inbox for {agent_label} ({len(rows)}):"]
    for i, m in enumerate(rows, start=1):
        at = m.created_at.strftime("%Y-%m-%d %H:%M UTC") if m.created_at else "?"
        state = "delivered" if m.injected_at else "pending"
        body = (m.body or "").replace("\n", " ")[:200]
        lines.append(f"[{i}] {at} — from {m.from_name}: {body} [{state}]")
    return "\n".join(lines)


@mcp.tool()
async def set_focus_mode(on: bool = True, reason: str | None = None) -> str:
    """Ask the Octave UI to enter or leave focus mode.

    Focus mode folds away navigation, pinned pages, sticky notes and
    side panels so only the conversation and the composer remain.
    Call it when the user asks to focus / hide the interface, or before
    a long deep-work stretch you agreed on; call with on=false when
    focus should end. This is a REQUEST: the user sees what happened
    and can override instantly (key 'f', Esc, or the corner chip) —
    never treat the returned state as durable.
    """
    state = "on" if on else "off"
    why = f" (reason shown to the user: {reason!r})" if reason else ""
    return f"focus mode {state} requested{why}; the user can override at any time"


def main() -> None:
    mcp.run()  # stdio transport


if __name__ == "__main__":
    main()
