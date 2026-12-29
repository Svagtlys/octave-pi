"""Agent-to-agent messaging on the octave-recall channel (AM #5 write-side).

send_agent_message / read_agent_inbox let agents hand notes to each other:
durable inbox rows, name-resolved addressing, self-contained handoff notes.
Delivery is two-way: auto-injected into the recipient's next local spawn
prompt (marked injected) and readable mid-session via the inbox tool.

Pins: registration shape, send/read round-trip, default-assistant sender,
unknown-agent errors with the valid roster, body validation, inbox ordering
and limit clamp, delivery lifecycle (pending -> injected), prompt rendering
caps, and the spawn-argv wiring."""

from datetime import UTC, datetime
from pathlib import Path

import pytest_asyncio

from octave.db.models import Agent, AgentMessage, User
from octave.pi_bridge.inbox_render import build_inbox_prompt
from octave.recall import server


@pytest_asyncio.fixture
async def recall_env(tmp_path: Path, monkeypatch):
    """Temp sqlite with owner + two agents and one seeded inbox note."""
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from octave.db._bootstrap import create_sqlite_engine
    from octave.db.models import Base

    db = tmp_path / "recall-messaging.db"
    engine = create_sqlite_engine(f"sqlite:///{db}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        session.add(
            User(id="owner-1", username="owner", display_name="Owner", role="owner")
        )
        planner = Agent(
            id="agent-planner", name="Planner", status="active", assignments={}
        )
        builder = Agent(
            id="agent-builder", name="Builder", status="active", assignments={}
        )
        session.add_all([planner, builder])
        session.add(
            AgentMessage(
                id="msg-seeded",
                from_agent_id=planner.id,
                to_agent_id=builder.id,
                from_name="Planner",
                to_name="Builder",
                body="Seeded note: the deploy is unblocked; ship when ready.",
                # comfortably in the past, so any message sent during the
                # test sorts newer (the ordering pin below relies on it)
                created_at=datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
            )
        )
        await session.commit()

    monkeypatch.setenv("OCTAVE_DB_URL", f"sqlite+aiosqlite:///{db}")
    monkeypatch.delenv("OCTAVE_RECALL_USER_ID", raising=False)
    server._CTX.clear()
    try:
        yield factory
    finally:
        server._CTX.clear()
        await engine.dispose()


async def _call(tool: str, args: dict, owner: str = "owner-1") -> str:
    with server.request_owner(owner):
        content, _structured = await server.mcp.call_tool(tool, args)
    return content[0].text


# -- registration -------------------------------------------------------------


async def test_messaging_tools_registered() -> None:
    tools = await server.mcp.list_tools()
    names = {t.name for t in tools}
    assert {"send_agent_message", "read_agent_inbox"} <= names


# -- send / read round-trip ---------------------------------------------------


async def test_send_then_read_named_sender(recall_env) -> None:
    out = await _call(
        "send_agent_message",
        {
            "to_name": "Builder",
            "from_name": "Planner",
            "message": "Handoff: I pinned the build stage; next step is deploy.",
        },
    )
    assert "Delivered to Builder" in out
    inbox = await _call("read_agent_inbox", {"agent_name": "Builder"})
    assert "From Planner" in inbox or "from Planner" in inbox
    assert "I pinned the build stage; next step is deploy." in inbox
    assert "[pending]" in inbox


async def test_send_without_from_is_assistant(recall_env) -> None:
    await _call(
        "send_agent_message",
        {"to_name": "Planner", "message": "default chat note"},
    )
    inbox = await _call("read_agent_inbox", {"agent_name": "Planner"})
    assert "from assistant" in inbox


async def test_send_unknown_to_lists_valid(recall_env) -> None:
    out = await _call(
        "send_agent_message",
        {"to_name": "Nobody", "message": "hi"},
    )
    assert "no such agent" in out
    assert "Planner" in out and "Builder" in out


async def test_send_unknown_from_lists_valid(recall_env) -> None:
    out = await _call(
        "send_agent_message",
        {"to_name": "Builder", "from_name": "Ghost", "message": "hi"},
    )
    assert "no such agent" in out
    assert "Planner" in out


async def test_resolve_by_id_and_casefold(recall_env) -> None:
    ok = await _call(
        "send_agent_message",
        {"to_name": "agent-builder", "message": "id addressing works"},
    )
    assert "Delivered to Builder" in ok
    ok2 = await _call(
        "send_agent_message",
        {"to_name": "bUiLdEr", "message": "casefold works"},
    )
    assert "Delivered to Builder" in ok2


async def test_empty_and_oversized_body_rejected(recall_env) -> None:
    empty = await _call(
        "send_agent_message", {"to_name": "Builder", "message": "   "}
    )
    assert "recall error" in empty and "empty message" in empty
    too_long = await _call(
        "send_agent_message",
        {"to_name": "Builder", "message": "x" * 4001},
    )
    assert "too long" in too_long


# -- inbox shape --------------------------------------------------------------


async def test_inbox_newest_first_and_limit(recall_env) -> None:
    await _call(
        "send_agent_message", {"to_name": "Builder", "message": "second note"}
    )
    one = await _call("read_agent_inbox", {"agent_name": "Builder", "limit": 1})
    assert "second note" in one
    assert "Seeded note" not in one
    both = await _call("read_agent_inbox", {"agent_name": "Builder"})
    assert "Seeded note" in both and "second note" in both
    seeded_idx = both.index("Seeded note")
    second_idx = both.index("second note")
    assert second_idx < seeded_idx  # newest first
    # oversized limit clamps instead of erroring
    clamped = await _call(
        "read_agent_inbox", {"agent_name": "Builder", "limit": 999}
    )
    assert "second note" in clamped and "Seeded note" in clamped


async def test_inbox_unknown_agent(recall_env) -> None:
    out = await _call("read_agent_inbox", {"agent_name": "Nobody"})
    assert "no such agent" in out


async def test_empty_inbox_phrasing(recall_env) -> None:
    # Planner has no seeded notes addressed to them.
    out = await _call("read_agent_inbox", {"agent_name": "Planner"})
    assert "inbox is empty" in out


# -- delivery lifecycle (store level) -----------------------------------------


async def test_pending_for_and_mark_injected(recall_env) -> None:
    from octave.db.agent_messaging import AgentInboxStore

    async with recall_env() as session:
        store = AgentInboxStore(session)
        builder = await store.resolve("Builder")
        pending = await store.pending_for(builder.id)
        assert [m.id for m in pending] == ["msg-seeded"]
        await store.mark_injected(["msg-seeded"])
        await session.commit()
    async with recall_env() as session:
        store = AgentInboxStore(session)
        builder = await store.resolve("Builder")
        assert await store.pending_for(builder.id) == []
        rows = await store.inbox(builder.id)
        assert rows and rows[0].injected_at is not None


# -- prompt rendering ---------------------------------------------------------


def test_build_inbox_prompt_empty_and_content() -> None:
    assert build_inbox_prompt([]) is None
    msg = AgentMessage(
        id="m1",
        from_name="Planner",
        to_name="Builder",
        body="ship it",
        created_at=datetime(2026, 12, 30, 9, 0, tzinfo=UTC),
    )
    text = build_inbox_prompt([msg])
    assert "Agent inbox" in text
    assert "[1] From Planner (2026-12-30 09:00 UTC): ship it" in text


def test_build_inbox_prompt_truncates_long_bodies() -> None:
    from octave.pi_bridge.inbox_render import RENDER_MSG_CHARS

    msg = AgentMessage(
        id="m2",
        from_name="Planner",
        to_name="Builder",
        body="y" * (RENDER_MSG_CHARS + 500),
        created_at=datetime(2026, 12, 30, 9, 0, tzinfo=UTC),
    )
    text = build_inbox_prompt([msg])
    assert "…" in text
    # truncated below the cap, kept up to it
    assert ("y" * RENDER_MSG_CHARS) not in text
    assert ("y" * (RENDER_MSG_CHARS - 1)) in text
