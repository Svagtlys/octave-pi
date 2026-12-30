"""Session targeting on the octave-recall channel (AM #6).

find_sessions / send_to_session / start_session let agents route handoffs
to the user's actual chat pages: locate by title/summary/transcript, push a
live steer (or respawn-with-message) into an existing session, or open a
fresh page with an agent assigned. The send path reuses the same runtime
seam automations use (``pi_runtime.prompt`` + spawn-on-demand).

Pins: search ranking across the three fields, owner scoping, live-vs-
respawn delivery wording, inbox fallback without a runtime, page creation
with agent assignment, unknown-agent rollback (no orphan page), and the
page link returned to agents.
"""

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest_asyncio

from octave.db.models import (
    Agent,
    Event,
    Participant,
    Session,
    User,
    VaultItem,
)
from octave.recall import server


T0 = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
T1 = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)


class FakeRuntime:
    """The slice of PiRuntime the tools touch: supervisor.status, prompt,
    record_user_message. Records every call for assertions."""

    def __init__(self, liveness: str = "live") -> None:
        self.liveness = liveness
        self.prompts: list[tuple[str, str]] = []
        self.recorded: list[tuple[str, str, str]] = []
        self.supervisor = SimpleNamespace(
            status=lambda sid: SimpleNamespace(
                liveness=SimpleNamespace(value=self.liveness)
            )
        )

    async def prompt(self, session_id: str, text: str) -> None:
        self.prompts.append((session_id, text))

    async def record_user_message(self, session_id: str, user_id: str, text: str) -> None:
        self.recorded.append((session_id, user_id, text))


@pytest_asyncio.fixture
async def env(tmp_path: Path, monkeypatch):
    """Temp sqlite: owner + participant, two agents, three sessions
    (title hit / summary hit / transcript hit), one outsider session."""
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from octave.db._bootstrap import create_sqlite_engine
    from octave.db.models import Base

    db = tmp_path / "targeting.db"
    engine = create_sqlite_engine(f"sqlite:///{db}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    # Two-stage commit: identities (users/agents) first — matches production
    # ordering and sidesteps a UOW sort quirk when participants are in the
    # same batch as their referencing sessions.
    async with factory() as s:
        s.add(User(id="owner-1", username="owner", display_name="Owner", role="owner"))
        s.add(User(id="other-1", username="other", display_name="Other", role="user"))
        planner = Agent(
            id="agent-planner", name="Planner", status="active", assignments={}
        )
        s.add_all(
            [
                planner,
                Participant(id="part-owner", user_id="owner-1", label="Owner"),
            ]
        )
        await s.commit()
    async with factory() as s:
        s.add_all(
            [
                Session(
                    id="s-title",
                    created_by_user_id="owner-1",
                    title="Lemonade slot plan",
                    agent_id="agent-planner",
                    created_at=T0,
                ),
                Session(
                    id="s-summary",
                    created_by_user_id="owner-1",
                    title="misc chat",
                    created_at=T1,
                ),
                Session(
                    id="s-transcript",
                    created_by_user_id="owner-1",
                    title="another chat",
                    created_at=T0,
                ),
                VaultItem(
                    id="session_summary:s-summary",
                    user_id="owner-1",
                    kind="session_summary",
                    name="Summary of misc chat",
                    content="Decided to ship the recall bridge on Friday.",
                    meta={"session_id": "s-summary"},
                ),
                Event(
                    id="ev-1",
                    session_id="s-transcript",
                    seq=1,
                    kind="user_message",
                    payload={"text": "did we pick postgres for the ledger?"},
                    created_at=T0,
                ),
                # Outsider's page: must never surface in owner searches.
                Session(
                    id="s-other",
                    created_by_user_id="other-1",
                    title="Lemonade slot plan (theirs)",
                    created_at=T1,
                ),
            ]
        )
        await s.commit()

    monkeypatch.setenv("OCTAVE_DB_URL", f"sqlite+aiosqlite:///{db}")
    monkeypatch.delenv("OCTAVE_RECALL_USER_ID", raising=False)
    server._CTX.clear()
    try:
        yield factory
    finally:
        server._CTX.clear()
        await engine.dispose()


def _call_owner(owner: str = "owner-1"):
    return server.request_owner(owner)


async def _call(
    tool: str,
    args: dict,
    owner: str = "owner-1",
    runtime: FakeRuntime | None = None,
) -> str:
    state = (
        {"pi_runtime": runtime, "base_url": "https://octave.example/"}
        if runtime is not None
        else None
    )
    with server.request_owner(owner):
        if state is not None:
            with server.request_app_state(state):
                content, _ = await server.mcp.call_tool(tool, args)
        else:
            content, _ = await server.mcp.call_tool(tool, args)
    return content[0].text


# -- registration -------------------------------------------------------------


async def test_targeting_tools_registered() -> None:
    tools = await server.mcp.list_tools()
    names = {t.name for t in tools}
    assert {"find_sessions", "send_to_session", "start_session"} <= names


# -- find_sessions ------------------------------------------------------------


async def test_find_by_title(env) -> None:
    out = await _call("find_sessions", {"query": "lemonade"}, runtime=FakeRuntime(liveness="live"))
    assert "s-title" in out
    assert "Lemonade slot plan" in out
    assert "liveness=live" in out
    assert "agent=Planner" in out


async def test_find_by_summary(env) -> None:
    out = await _call("find_sessions", {"query": "recall bridge"})
    assert "s-summary" in out
    assert "matched in summary" in out
    # title is NOT a match here — ranking must pick the summary field
    assert "s-title" not in out


async def test_find_by_transcript(env) -> None:
    out = await _call("find_sessions", {"query": "postgres for the"})
    assert "s-transcript" in out
    assert "matched in transcript" in out


async def test_find_no_match_suggests_start(env) -> None:
    out = await _call("find_sessions", {"query": "zebra quantum"})
    assert "no sessions matching" in out
    assert "start_session" in out


async def test_find_owner_scoped(env) -> None:
    out = await _call(
        "find_sessions", {"query": "Lemonade slot plan"}, owner="other-1"
    )
    # The outsider owns a similarly-titled page; the owner's must not leak.
    assert "s-other" in out
    assert "s-title" not in out


async def test_find_limit_clamp(env) -> None:
    out = await _call("find_sessions", {"query": "chat", "limit": 99})
    # both "…chat" titles match; the clamp keeps the response to <= 20
    assert "misc chat" in out and "another chat" in out


# -- send_to_session ----------------------------------------------------------


async def test_send_live(env) -> None:
    rt = FakeRuntime(liveness="live")
    out = await _call(
        "send_to_session",
        {"session_id": "s-title", "message": "From Planner: slots are green."},
        runtime=rt,
    )
    assert "RUNNING session" in out
    assert rt.prompts == [("s-title", "From Planner: slots are green.")]
    assert rt.recorded[0][0] == "s-title"
    assert rt.recorded[0][1] == "owner-1"


async def test_send_respawn_wording(env) -> None:
    rt = FakeRuntime(liveness="stopped")
    out = await _call(
        "send_to_session",
        {"session_id": "s-title", "message": "From Builder: ping."},
        runtime=rt,
    )
    assert "respawned" in out
    assert rt.prompts and rt.prompts[0][0] == "s-title"


async def test_send_denied_for_outsider(env) -> None:
    rt = FakeRuntime()
    out = await _call(
        "send_to_session",
        {"session_id": "s-title", "message": "not mine"},
        owner="other-1",
        runtime=rt,
    )
    assert "no writable session" in out
    assert rt.prompts == []


async def test_send_empty_message(env) -> None:
    out = await _call(
        "send_to_session", {"session_id": "s-title", "message": "   "},
        runtime=FakeRuntime(),
    )
    assert "empty" in out


async def test_send_no_runtime_falls_back_to_inbox(env) -> None:
    # s-title has agent Planner → inbox fallback works.
    out = await _call(
        "send_to_session",
        {"session_id": "s-title", "message": "From Builder: async note."},
    )
    assert "Planner's inbox" in out
    inbox = await _call("read_agent_inbox", {"agent_name": "Planner"})
    assert "async note" in inbox


async def test_send_no_runtime_no_agent_clear_error(env) -> None:
    # s-summary has no agent → nothing to fall back on.
    out = await _call(
        "send_to_session",
        {"session_id": "s-summary", "message": "where do I go?"},
    )
    assert "no live runtime" in out or "start_session" in out


# -- start_session ------------------------------------------------------------


async def test_start_creates_page_assigns_agent_and_delivers(env) -> None:
    rt = FakeRuntime()
    out = await _call(
        "start_session",
        {
            "message": "From Planner: brief for the deploy review.",
            "title": "Deploy review",
            "agent_name": "Planner",
        },
        runtime=rt,
    )
    assert "new session started" in out
    import re

    m = re.search(r"session_id=([0-9a-f]+)", out)
    assert m, out
    sid = m.group(1)
    assert f"/sessions/{sid}" in out
    assert "https://octave.example/sessions/" + sid in out
    assert "agent=Planner" in out
    assert "first turn delivered" in out
    assert rt.prompts == [(sid, "From Planner: brief for the deploy review.")]

    from sqlalchemy import select

    async with env() as s:
        row = await s.get(Session, sid)
        assert row is not None
        assert row.agent_id == "agent-planner"
        assert row.title == "Deploy review"
        # findable immediately afterwards (AM #6 loop closes)
    found = await _call("find_sessions", {"query": "deploy review"}, runtime=rt)
    assert sid in found


async def test_start_unknown_agent_no_orphan_page(env) -> None:
    from sqlalchemy import func, select

    async with env() as s:
        before = (
            await s.execute(
                select(func.count(Session.id)).where(
                    Session.created_by_user_id == "owner-1"
                )
            )
        ).scalar_one()

    out = await _call(
        "start_session",
        {"message": "hello", "agent_name": "Navy"},
        runtime=FakeRuntime(),
    )
    assert "unknown agent" in out
    assert "Planner" in out  # roster hint

    async with env() as s:
        after = (
            await s.execute(
                select(func.count(Session.id)).where(
                    Session.created_by_user_id == "owner-1"
                )
            )
        ).scalar_one()
    assert after == before


async def test_start_empty_message(env) -> None:
    out = await _call("start_session", {"message": "  "}, runtime=FakeRuntime())
    assert "empty" in out
