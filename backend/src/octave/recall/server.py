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


_APP_STATE_CV: ContextVar[dict[str, Any] | None] = ContextVar(
    "octave_recall_app_state", default=None
)
"""In-app capabilities for in-process callers (AM #6 session targeting):
``{"pi_runtime": <PiRuntime|None>, "base_url": "https://host/"}``.
Set by ``request_app_state`` in the recall REST endpoint. stdio mode never
sets it — tools that need a live pi runtime degrade to inbox delivery."""


@contextmanager
def request_app_state(state: dict[str, Any]) -> Iterator[None]:
    """Bind app-state capabilities for one in-process recall call."""
    token = _APP_STATE_CV.set(state)
    try:
        yield
    finally:
        _APP_STATE_CV.reset(token)


def _fail(msg: str) -> str:
    return f"recall error: {msg}"


def _app_state() -> dict[str, Any] | None:
    """The bound app-state capabilities, or None (stdio channel)."""
    return _APP_STATE_CV.get()


def _session_liveness(runtime: Any, session_id: str) -> str | None:
    """Best-effort liveness value ('live'/'stopped'/…) for one session."""
    try:
        sess = runtime.supervisor.status(session_id)
    except Exception:  # noqa: BLE001 - supervisor not consulted; cosmetic
        return None
    if sess is None:
        return "stopped"
    value = getattr(getattr(sess, "liveness", None), "value", None)
    return value or "unknown"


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


# -- session targeting (AM #6): find / push / start chat pages ---------------


@mcp.tool()
async def find_sessions(query: str, limit: int = 5) -> str:
    """Find the user's chat sessions by title, recorded summary, or recent transcript.

    query: a few distinctive words (a topic, a name, a decision).
    limit: max results (default 5).
    Each hit shows its session id, agent, host, liveness, and the matching
    snippet. Send into one with send_to_session(session_id, message), or open
    a fresh page with start_session. If nothing matches, start_session is
    the right move — do not guess ids.
    """
    try:
        ctx = await _ctx()
    except RuntimeError as exc:
        return _fail(str(exc))
    owner_id = ctx["owner"]

    from octave.db.session_search import SessionHit, SessionSearchStore

    async with ctx["factory"]() as session:
        hits: list[SessionHit] = await SessionSearchStore(session).search(
            owner_id, query, limit=max(1, min(limit, 20))
        )
        agent_ids = {h.agent_id for h in hits if h.agent_id}
        agents: dict[str, str] = {}
        if agent_ids:
            from sqlalchemy import select

            rows = (
                await session.execute(
                    select(Agent).where(Agent.id.in_(list(agent_ids)))
                )
            ).scalars().all()
            agents = {a.id: a.name for a in rows}

    runtime = (_app_state() or {}).get("pi_runtime")
    if not hits:
        return (
            f"no sessions matching {query!r} — open a fresh page with "
            "start_session(message, agent_name=...)"
        )
    lines: list[str] = []
    for i, hit in enumerate(hits, 1):
        when = (
            hit.last_activity.strftime("%b %d %H:%M UTC")
            if hasattr(hit.last_activity, "strftime")
            else "?"
        )
        live = _session_liveness(runtime, hit.session_id) if runtime else "?"
        lines.append(
            f"{i}. {hit.title or '(untitled)'} — session_id={hit.session_id}\n"
            "   agent=" + str(agents.get(hit.agent_id or "", "unassigned"))
            + f" · host={hit.runtime_host or 'server'} · liveness={live}"
            + f" · last active {when}\n"
            f"   matched in {hit.matched_in}: …{hit.snippet}…"
        )
    return (
        "\n\n".join(lines)
        + "\n\nSend into one with send_to_session(session_id, message); "
        "or open a fresh page with start_session."
    )


@mcp.tool()
async def send_to_session(session_id: str, message: str) -> str:
    """Push a message into one of the user's chat sessions.

    session_id: from find_sessions or start_session (not invented).
    message: the full text to deliver — self-attribute it (e.g. start with
    'From Planner:') so the human sees who sent it.
    If the session is running, this steers it live; if it was idle or
    crashed, it respawns with your message. The user's Octave UI shows the
    turn in that chat immediately.
    """
    try:
        ctx = await _ctx()
    except RuntimeError as exc:
        return _fail(str(exc))
    owner_id = ctx["owner"]
    message = (message or "").strip()
    if not message:
        return "send_to_session: message is empty"

    from octave.db.session_store import SessionStore

    # Access guard + title/agent for the reply line (one transaction).
    async with ctx["factory"]() as session:
        store = SessionStore(session)
        verdict = await store.resolve_access(session_id, owner_id)
        if verdict != "granted":
            return (
                f"no writable session {session_id!r} for this user — check "
                "find_sessions for valid ids"
            )
        row = await session.get(Session, session_id)
        title = row.title if row else None
        agent_id = None
        if row is not None and row.agent_id:
            agent_id = row.agent_id

    runtime = (_app_state() or {}).get("pi_runtime")
    if runtime is None:
        # stdio channel: no live pi here. Fall back to the session agent's
        # inbox so the handoff still lands when that agent next runs.
        if agent_id is None:
            return (
                f"session {session_id!r} has no agent and this channel has "
                "no live runtime — use start_session instead"
            )
        from octave.db.agent_messaging import AgentInboxStore

        async with ctx["factory"]() as session:
            agent = await session.get(Agent, agent_id)
            if agent is None:
                return (
                    f"session {session_id!r} has no live runtime and its "
                    "agent vanished — use start_session instead"
                )
            try:
                msg = await AgentInboxStore(session).send(
                    from_agent=None, to_agent=agent, body=message
                )
            except ValueError as exc:
                return f"inbox fallback failed for {session_id!r}: {exc}"
            await session.commit()
        return (
            f"this channel has no live pi runtime — left in {agent.name}'s "
            f"inbox (id={msg.id}) instead of session {session_id!r}"
        )

    liveness = _session_liveness(runtime, session_id)
    try:
        await runtime.prompt(session_id, message)
    except Exception as exc:  # noqa: BLE001 - report, don't raise into MCP
        return f"send_to_session failed for {session_id!r}: {exc}"
    try:
        await runtime.record_user_message(session_id, owner_id, message)
    except Exception:  # noqa: BLE001 - transcript row is best-effort
        pass
    mode = (
        "pushed to a RUNNING session (live steer)"
        if liveness in ("live", "spawning")
        else "delivered — the session was not running and respawned with your message"
    )
    return f"sent to {title or 'the session'} ({session_id}): {mode}"


@mcp.tool()
async def start_session(
    message: str,
    title: str | None = None,
    agent_name: str | None = None,
    host: str | None = None,
) -> str:
    """Create a NEW chat page and open the conversation in it.

    Use when find_sessions turned up nothing fitting. message is the first
    turn — write it as a self-contained brief (who you are, what you did,
    what you need). title: optional page title; agent_name: which agent to
    assign (see list_agents); host: pi runner name, or omit for auto-routing
    (the user's paired device if they have one, else this server).
    Returns the session id and a page link the user can open.
    """
    try:
        ctx = await _ctx()
    except RuntimeError as exc:
        return _fail(str(exc))
    owner_id = ctx["owner"]
    message = (message or "").strip()
    if not message:
        return "start_session: message is empty — write the first turn"

    from octave.db.models.notebooks import DEFAULT_NOTEBOOK_NAME
    from octave.db.notebook_store import NotebookStore
    from octave.db.runner_store import RunnerStore
    from octave.db.session_store import SessionStore

    host = (host or "").strip() or None
    async with ctx["factory"]() as session:
        if host not in (None, "", "server", "local"):
            runner = await RunnerStore(session).get_by_name(host)
            if runner is None or not runner.enabled:
                rows = await RunnerStore(session).list_rows()
                valid = ", ".join(r.name for r in rows if r.enabled) or "none"
                return (
                    f"no enabled pi runner named {host!r} — valid runners: "
                    f"{valid}; or omit host for the default routing"
                )
        else:
            # Pairing-flow default (mirrors POST /api/sessions): the owner's
            # dial-in device if they have one, else this server.
            from octave.db.device_store import DeviceStore

            device = await DeviceStore(session).device_for_user(owner_id)
            host = device.name if device else None
        store = SessionStore(session)
        participant = await store.get_participant_for_user(owner_id)
        if participant is None:
            return "start_session: no participant profile for this user yet"
        notebook = await NotebookStore(session).default_for_user(
            owner_id, name=DEFAULT_NOTEBOOK_NAME
        )
        row = await store.create_session(
            owner_user_id=owner_id,
            owner_participant_id=participant.id,
            title=title or None,
            # Creator-supplied title is user-sourced: the autonamer must not
            # clobber it (same contract as the canonical create route).
            title_source=("user" if title else None),
            runtime_host=None if host in (None, "server", "local") else host,
            notebook_id=notebook.id,
        )
        session_id = row.id
        agent_line = "unassigned"
        if agent_name:
            from octave.db.agent_messaging import AgentInboxStore, AgentNameError

            try:
                agent = await AgentInboxStore(session).resolve(agent_name)
            except AgentNameError as exc:
                await session.rollback()
                valid = ", ".join(exc.valid) or "none"
                return f"unknown agent {exc.name!r} — valid: {valid}"
            await store.set_agent(session_id, agent.id)
            agent_line = agent.name
        await session.commit()

    runtime = (_app_state() or {}).get("pi_runtime")
    delivered = False
    if runtime is not None:
        try:
            await runtime.prompt(session_id, message)
            delivered = True
            # Same contract as send_to_session: the brief must land in the
            # persisted transcript (best-effort; the page already exists).
            try:
                await runtime.record_user_message(session_id, owner_id, message)
            except Exception:  # noqa: BLE001 - transcript row is best-effort
                pass
        except Exception as exc:  # noqa: BLE001 - the page exists; report
            return (
                f"page created (session_id={session_id}) but the first turn "
                f"failed to deliver: {exc}"
            )
    base = (_app_state() or {}).get("base_url")
    rel = f"/sessions/{session_id}"
    link = f"{base.rstrip('/')}{rel}" if base else rel
    if delivered:
        state_line = "first turn delivered — the chat is live"
    else:
        state_line = (
            "this channel has no live runtime — the first turn was NOT sent; "
            "open the page and send it there"
        )
    return (
        f"new session started: {title or '(untitled)'} (session_id={session_id})\n"
        f"agent={agent_line} · host={host or 'server'} · {state_line}\n"
        f"page link for the user: {link}"
    )


def main() -> None:
    mcp.run()  # stdio transport


if __name__ == "__main__":
    main()
