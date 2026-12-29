"""Inter-agent result sharing on the octave-recall channel (read-side v1).

list_agent_results / get_agent_result let an agent REQUEST and RECEIVE
completed results from other agents (TODO.md, Agent Manager #5):
session-scoped summaries with agent attribution, addressable by agent
name or session id. Pins: registration shape, owner scoping, agent
filter, limit clamp, no-result phrasing, uniform not-found (no
cross-owner enumeration)."""

from datetime import UTC, datetime
from pathlib import Path

import pytest_asyncio

from octave.db.models import Agent, Session, User, VaultItem
from octave.recall import server


@pytest_asyncio.fixture
async def recall_env(tmp_path: Path, monkeypatch):
    """Temp sqlite seeded with two agents, three owner sessions (one of
    each agent + one unassigned), matching session_summary vault items,
    one item with no session_id meta (must be skipped), and a member's
    own session + summary for scoping."""
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from octave.db._bootstrap import create_sqlite_engine
    from octave.db.models import Base

    db = tmp_path / "recall-results.db"
    engine = create_sqlite_engine(f"sqlite:///{db}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        session.add(
            User(id="owner-1", username="owner", display_name="Owner",
                 role="owner"),
        )
        session.add(
            User(id="member-1", username="member", display_name="Member",
                 role="member"),
        )
        planner = Agent(
            id="agent-planner", name="Planner", status="active",
            assignments={},
        )
        builder = Agent(
            id="agent-builder", name="Builder", status="active",
            assignments={},
        )
        session.add_all([planner, builder])

        s_planner = Session(
            id="s-planner", created_by_user_id="owner-1", agent_id=planner.id)
        s_builder = Session(
            id="s-builder", created_by_user_id="owner-1", agent_id=builder.id)
        s_none = Session(id="s-none", created_by_user_id="owner-1", agent_id=None)
        s_member = Session(
            id="s-member", created_by_user_id="member-1", agent_id=builder.id)
        session.add_all([s_planner, s_builder, s_none, s_member])

        base = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
        items = [
            VaultItem(
                id="session_summary:s-planner",
                user_id="owner-1",
                kind="session_summary",
                name="Pinned the build stage",
                content=(
                    "Fixed the deploy by pinning the build stage. Root cause: "
                    "cache key drift in the frontend layer."
                ),
                meta={"session_id": "s-planner", "model_name": "qwen-test"},
                created_at=base,
                updated_at=base,
            ),
            VaultItem(
                id="session_summary:s-builder",
                user_id="owner-1",
                kind="session_summary",
                name="Drawer resize landed",
                content=(
                    "Squeezed the phone drawers: resize handle, nudge, reset. "
                    "Gate green, deployed to thought."
                ),
                meta={"session_id": "s-builder", "model_name": "qwen-test"},
                created_at=base,
                updated_at=datetime(2026, 12, 29, 13, 0, tzinfo=UTC),
            ),
            VaultItem(
                id="session_summary:s-none",
                user_id="owner-1",
                kind="session_summary",
                name="Ad-hoc chat",
                content="General help session without a chosen agent.",
                meta={"session_id": "s-none"},
                created_at=base,
                updated_at=datetime(2026, 12, 29, 14, 0, tzinfo=UTC),
            ),
            VaultItem(
                id="orphan-summary",
                user_id="owner-1",
                kind="session_summary",
                name="Orphan",
                content="An item whose meta has no session_id — must be skipped.",
                meta={},
                created_at=base,
                updated_at=base,
            ),
            VaultItem(
                id="session_summary:s-member",
                user_id="member-1",
                kind="session_summary",
                name="Member's own result",
                content="A result belonging to the member account.",
                meta={"session_id": "s-member"},
                created_at=base,
                updated_at=base,
            ),
        ]
        session.add_all(items)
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


def _parse(text: str) -> dict:
    import json

    return json.loads(text)


async def test_result_tools_registered() -> None:
    tools = await server.mcp.list_tools()
    names = {t.name for t in tools}
    assert {"list_agent_results", "get_agent_result"} <= names


async def test_list_all_newest_first(recall_env) -> None:
    data = _parse(await _call("list_agent_results", {}))
    assert data["count"] == 3
    agents = [r["agent"] for r in data["results"]]
    # newest first: s-none (14:00) > s-builder (13:00) > s-planner (12:00)
    assert agents == ["unassigned", "Builder", "Planner"]
    ids = [r["session_id"] for r in data["results"]]
    assert "orphan-summary" not in ids  # no session_id meta -> skipped


async def test_list_filter_by_agent_name(recall_env) -> None:
    data = _parse(await _call("list_agent_results", {"agent_name": "builder"}))
    assert data["count"] == 1
    assert data["results"][0]["session_id"] == "s-builder"


async def test_list_unknown_agent_is_empty(recall_env) -> None:
    data = _parse(await _call("list_agent_results", {"agent_name": "Nobody"}))
    assert data["count"] == 0
    assert data["results"] == []


async def test_list_limit_clamped(recall_env) -> None:
    one = _parse(await _call("list_agent_results", {"limit": 1}))
    assert one["count"] == 1
    big = _parse(await _call("list_agent_results", {"limit": 999}))
    assert big["count"] <= 25
    bad = await _call("list_agent_results", {"limit": 0})
    assert bad.startswith("recall error:")


async def test_get_result_full(recall_env) -> None:
    data = _parse(await _call("get_agent_result", {"session_id": "s-builder"}))
    assert data["agent"] == "Builder"
    assert data["title"] == "Drawer resize landed"
    assert "phone drawers" in data["result"]
    assert data["model"] == "qwen-test"


async def test_get_result_unsummarized(recall_env) -> None:
    # A session with no summary item yet.
    async with recall_env() as session:
        session.add(Session(id="s-pending", created_by_user_id="owner-1"))
        await session.commit()
    out = await _call("get_agent_result", {"session_id": "s-pending"})
    assert "not been summarized" in out


async def test_get_result_not_found_uniform(recall_env) -> None:
    bogus = await _call("get_agent_result", {"session_id": "s-bogus"})
    cross_owner = await _call(
        "get_agent_result", {"session_id": "s-member"}, owner="owner-1"
    )
    assert "no result for session" in bogus
    # Same sentence for a real-but-other-owner id: no enumeration.
    assert "no result for session" in cross_owner


async def test_member_scope(recall_env) -> None:
    mine = _parse(await _call("list_agent_results", {}, owner="member-1"))
    assert mine["count"] == 1
    assert mine["results"][0]["session_id"] == "s-member"
