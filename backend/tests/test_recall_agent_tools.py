"""LLM-facing agent tools on the octave-recall channel (owner-gated).

create_agent / update_agent / delete_agent / list_agents /
list_model_tags extend the built-in recall server (and, via
POST /api/devices/recall, the device bridge) with agent definition
management. These pin the tool contract: registration shape,
owner gate, tag validation, two-step delete, cascade safety,
persistence."""

from pathlib import Path

import pytest_asyncio
from sqlalchemy import select

from octave.db.models import Agent, ModelTagDef, Session, User
from octave.recall import server


@pytest_asyncio.fixture
async def recall_env(tmp_path: Path, monkeypatch):
    """A temp sqlite the recall server resolves via OCTAVE_DB_URL, seeded
    with an owner, a member, and one model tag."""
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from octave.db._bootstrap import create_sqlite_engine
    from octave.db.models import Base

    db = tmp_path / "recall-agents.db"
    engine = create_sqlite_engine(f"sqlite:///{db}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        session.add(
            User(id="owner-1", username="owner", display_name="Owner", role="owner")
        )
        session.add(
            User(id="member-1", username="member", display_name="Member", role="member")
        )
        session.add(ModelTagDef(name="thinking", description="deep reasoning"))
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


async def test_agent_tools_registered() -> None:
    tools = await server.mcp.list_tools()
    by_name = {t.name: t for t in tools}
    create = by_name["create_agent"].inputSchema
    assert set(create["properties"]) == {"name", "model_tags", "prompt"}
    assert create["required"] == ["name", "model_tags"]
    update = by_name["update_agent"].inputSchema
    assert set(update["properties"]) == {"agent_id", "prompt", "model_tags"}
    assert update["required"] == ["agent_id"]
    delete = by_name["delete_agent"].inputSchema
    assert set(delete["properties"]) == {"agent_id", "confirmed"}
    assert delete["required"] == ["agent_id"]
    assert "list_agents" in by_name and "list_model_tags" in by_name


async def test_create_agent_requires_owner(recall_env) -> None:
    out = await _call(
        "create_agent", {"name": "Butler", "model_tags": ["thinking"]}, owner="member-1"
    )
    assert "owner-only" in out
    async with recall_env() as session:
        got = await session.execute(select(Agent).where(Agent.name == "Butler"))
        assert got.scalar_one_or_none() is None


async def test_create_agent_validates_tags(recall_env) -> None:
    out = await _call("create_agent", {"name": "Butler", "model_tags": ["bogus"]})
    assert "unknown model tag" in out and "bogus" in out
    async with recall_env() as session:
        got = await session.execute(select(Agent).where(Agent.name == "Butler"))
        assert got.scalar_one_or_none() is None


async def test_create_agent_happy_path(recall_env) -> None:
    out = await _call(
        "create_agent",
        {"name": "Butler", "model_tags": ["thinking"], "prompt": "Dry British wit."},
    )
    assert "created agent 'Butler'" in out
    async with recall_env() as session:
        row = (
            await session.execute(select(Agent).where(Agent.name == "Butler"))
        ).scalar_one()
        assert row.model_binding == {"kind": "tag", "tags": ["thinking"]}
        assert row.assignments["prompt"] == "Dry British wit."


async def test_list_agents_shows_default_and_new(recall_env) -> None:
    out = await _call("list_agents", {})
    assert "octave-default" in out
    await _call(
        "create_agent", {"name": "Butler", "model_tags": ["thinking"]}
    )
    out = await _call("list_agents", {})
    assert "Butler" in out


async def test_list_model_tags(recall_env) -> None:
    out = await _call("list_model_tags", {})
    assert "thinking" in out and "deep reasoning" in out


# -- update_agent -------------------------------------------------------------


async def _make_butler() -> None:
    await _call(
        "create_agent",
        {"name": "Butler", "model_tags": ["thinking"], "prompt": "Dry British wit."},
    )


async def _agent_id(recall_env, name: str = "Butler") -> str:
    async with recall_env() as session:
        row = (
            await session.execute(select(Agent).where(Agent.name == name))
        ).scalar_one()
    return row.id


async def test_update_agent_requires_owner(recall_env) -> None:
    await _make_butler()
    agent_id = await _agent_id(recall_env)
    out = await _call(
        "update_agent",
        {"agent_id": agent_id, "prompt": "Sneaky new tone."},
        owner="member-1",
    )
    assert "owner-only" in out
    async with recall_env() as session:
        row = await session.get(Agent, agent_id)
        assert row.assignments["prompt"] == "Dry British wit."


async def test_update_agent_prompt_and_tags_preserves_timestamps(recall_env) -> None:
    await _make_butler()
    agent_id = await _agent_id(recall_env)
    async with recall_env() as session:
        created_before = (
            await session.execute(select(Agent.created_at).where(Agent.id == agent_id))
        ).scalar_one()
    out = await _call(
        "update_agent",
        {"agent_id": agent_id, "prompt": "Warmer now.", "model_tags": ["thinking"]},
    )
    assert "updated agent 'Butler'" in out and "prompt set" in out
    async with recall_env() as session:
        row = await session.get(Agent, agent_id)
        assert row.assignments["prompt"] == "Warmer now."
        assert row.model_binding == {"kind": "tag", "tags": ["thinking"]}
        created_after = (
            await session.execute(select(Agent.created_at).where(Agent.id == agent_id))
        ).scalar_one()
    assert created_before == created_after


async def test_update_agent_unknown_tag_lists_valid(recall_env) -> None:
    await _make_butler()
    agent_id = await _agent_id(recall_env)
    out = await _call("update_agent", {"agent_id": agent_id, "model_tags": ["bogus"]})
    assert "unknown model tag" in out and "bogus" in out
    assert "thinking" in out  # the valid list, per spec 2.1
    async with recall_env() as session:
        row = await session.get(Agent, agent_id)
        assert row.model_binding == {"kind": "tag", "tags": ["thinking"]}


async def test_update_agent_not_found(recall_env) -> None:
    out = await _call("update_agent", {"agent_id": "nope", "prompt": "x"})
    assert "agent not found" in out and "nope" in out


async def test_update_agent_requires_a_field(recall_env) -> None:
    await _make_butler()
    agent_id = await _agent_id(recall_env)
    out = await _call("update_agent", {"agent_id": agent_id})
    assert "nothing to update" in out


async def test_update_agent_clears_prompt(recall_env) -> None:
    await _make_butler()
    agent_id = await _agent_id(recall_env)
    out = await _call("update_agent", {"agent_id": agent_id, "prompt": ""})
    assert "prompt cleared" in out
    async with recall_env() as session:
        row = await session.get(Agent, agent_id)
        assert row.assignments.get("prompt") is None


# -- delete_agent -------------------------------------------------------------


async def test_delete_agent_two_step(recall_env) -> None:
    await _make_butler()
    agent_id = await _agent_id(recall_env)
    out = await _call("delete_agent", {"agent_id": agent_id})
    assert "about to delete" in out and "confirmed=true" in out
    assert "Nothing was deleted yet" in out
    async with recall_env() as session:
        assert await session.get(Agent, agent_id) is not None  # still there
    out = await _call("delete_agent", {"agent_id": agent_id, "confirmed": True})
    assert "deleted agent 'Butler'" in out
    async with recall_env() as session:
        assert await session.get(Agent, agent_id) is None


async def test_delete_agent_requires_owner(recall_env) -> None:
    await _make_butler()
    agent_id = await _agent_id(recall_env)
    out = await _call("delete_agent", {"agent_id": agent_id}, owner="member-1")
    assert "owner-only" in out
    out = await _call(
        "delete_agent", {"agent_id": agent_id, "confirmed": True}, owner="member-1"
    )
    assert "owner-only" in out
    async with recall_env() as session:
        assert await session.get(Agent, agent_id) is not None


async def test_member_cannot_probe_existence(recall_env) -> None:
    """Review finding 2: a non-owner gets the identical generic gate for an
    existing agent and a bogus id — no existence enumeration."""
    await _make_butler()
    agent_id = await _agent_id(recall_env)
    for tool, args in (
        ("delete_agent", {"agent_id": agent_id}),
        ("delete_agent", {"agent_id": "nope"}),
        ("update_agent", {"agent_id": "nope", "prompt": "x"}),
    ):
        out = await _call(tool, args, owner="member-1")
        assert "owner-only" in out
        assert "not found" not in out and "about to delete" not in out


async def test_delete_agent_refuses_default(recall_env) -> None:
    await _call("list_agents", {})  # ensure the built-in default row exists
    out = await _call("delete_agent", {"agent_id": "octave-default", "confirmed": True})
    assert "cannot be deleted" in out
    async with recall_env() as session:
        assert await session.get(Agent, "octave-default") is not None


async def test_delete_agent_not_found(recall_env) -> None:
    out = await _call("delete_agent", {"agent_id": "nope"})
    assert "agent not found" in out and "nope" in out


async def test_delete_agent_keeps_session_history(recall_env) -> None:
    """Cascade safety (spec 2.2): sessions referencing the agent survive,
    their agent_id clears via SET NULL; nothing transcript-side is lost."""
    await _make_butler()
    agent_id = await _agent_id(recall_env)
    async with recall_env() as session:
        session.add(
            Session(id="sess-1", created_by_user_id="owner-1", agent_id=agent_id)
        )
        await session.commit()
    await _call("delete_agent", {"agent_id": agent_id, "confirmed": True})
    async with recall_env() as session:
        survivor = await session.get(Session, "sess-1")
        assert survivor is not None
        assert survivor.agent_id is None


# -- device path: POST /api/devices/recall dispatch ---------------------------


@pytest_asyncio.fixture
async def device_app(tmp_path: Path, monkeypatch):
    """App wiring mirroring test_devices, sharing the recall temp DB."""
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from octave.auth.config import AuthSettings
    from octave.auth.passwords import DummyHasher
    from octave.db._bootstrap import create_sqlite_engine
    from octave.db.device_store import DeviceStore  # noqa: F401
    from octave.db.models import Base
    from octave.middleware import add_error_handlers
    from octave.routes.auth import router as auth_router
    from octave.routes.devices import router as devices_router

    db = tmp_path / "device-recall.db"
    engine = create_sqlite_engine(f"sqlite:///{db}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        from octave.db.models import ModelTagDef

        session.add(ModelTagDef(name="thinking", description="deep reasoning"))
        await session.commit()
    app = FastAPI()
    app.state.db_session_factory = factory
    app.state.auth_hasher = DummyHasher()
    app.state.auth_settings = AuthSettings(cookie_secure=False)
    add_error_handlers(app)
    app.include_router(auth_router, prefix="/api")
    app.include_router(devices_router, prefix="/api")
    monkeypatch.setenv("OCTAVE_DB_URL", f"sqlite+aiosqlite:///{db}")
    monkeypatch.delenv("OCTAVE_RECALL_USER_ID", raising=False)
    server._CTX.clear()
    try:
        yield app, factory
    finally:
        server._CTX.clear()
        await engine.dispose()


async def test_device_recall_create_agent(device_app) -> None:
    from httpx import ASGITransport, AsyncClient

    from octave.db.device_store import DeviceStore

    app, factory = device_app
    client = AsyncClient(transport=ASGITransport(app=app), base_url="http://t")
    r = await client.post(
        "/api/auth/bootstrap",
        json={"username": "owner", "password": "pw12345678", "display_name": "Owner"},
    )
    assert r.status_code == 201, r.text
    owner_id = r.json()["id"]

    async with factory() as session:
        store = DeviceStore(session)
        pair = await store.create_pair_code(created_by=owner_id)
        runner, token = await store.redeem_pair_code(pair.code, device_name="Desk")
        assert await store.assign_user(runner.id, owner_id)
        await session.commit()

    r = await client.post(
        "/api/devices/recall",
        json={
            "tool": "create_agent",
            "args": {"name": "Desk Butler", "model_tags": ["thinking"]},
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 200, r.text
    assert "created agent 'Desk Butler'" in r.json()["result"]

    r = await client.post(
        "/api/devices/recall",
        json={"tool": "list_agents", "args": {}},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert "Desk Butler" in r.json()["result"]


async def test_device_recall_update_and_delete(device_app) -> None:
    from httpx import ASGITransport, AsyncClient

    from octave.db.device_store import DeviceStore

    app, factory = device_app
    client = AsyncClient(transport=ASGITransport(app=app), base_url="http://t")
    r = await client.post(
        "/api/auth/bootstrap",
        json={"username": "owner", "password": "pw12345678", "display_name": "Owner"},
    )
    assert r.status_code == 201, r.text
    owner_id = r.json()["id"]
    async with factory() as session:
        store = DeviceStore(session)
        pair = await store.create_pair_code(created_by=owner_id)
        runner, token = await store.redeem_pair_code(pair.code, device_name="Desk")
        assert await store.assign_user(runner.id, owner_id)
        await session.commit()
    auth = {"Authorization": f"Bearer {token}"}

    # create → update (prompt + tags) → two-step delete, all over the bridge
    r = await client.post(
        "/api/devices/recall",
        json={
            "tool": "create_agent",
            "args": {"name": "Desk Butler", "model_tags": ["thinking"]},
        },
        headers=auth,
    )
    assert r.status_code == 200, r.text
    from sqlalchemy import select

    async with factory() as session:
        agent_id = (
            await session.execute(select(Agent).where(Agent.name == "Desk Butler"))
        ).scalar_one().id

    r = await client.post(
        "/api/devices/recall",
        json={
            "tool": "update_agent",
            "args": {"agent_id": agent_id, "prompt": "Sharp morning service."},
        },
        headers=auth,
    )
    assert r.status_code == 200, r.text
    assert "updated agent 'Desk Butler'" in r.json()["result"]

    r = await client.post(
        "/api/devices/recall",
        json={"tool": "delete_agent", "args": {"agent_id": agent_id}},
        headers=auth,
    )
    assert "about to delete" in r.json()["result"]
    r = await client.post(
        "/api/devices/recall",
        json={
            "tool": "delete_agent",
            "args": {"agent_id": agent_id, "confirmed": True},
        },
        headers=auth,
    )
    assert "deleted agent 'Desk Butler'" in r.json()["result"]
