"""seed_demo_conversations: idempotent demo-page seeding into a dev DB."""

import importlib.util
from pathlib import Path

import pytest_asyncio
import uuid
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from octave.db._bootstrap import create_sqlite_engine
from octave.db.models import Base, Event, Session, User
from octave.db.event_store import EventStore  # noqa: F401  (payload validation path)

SCRIPT = Path(__file__).parents[2] / "scripts" / "seed_demo_conversations.py"


def _load_seed_module():
    import sys

    spec = importlib.util.spec_from_file_location("seed_demo_conversations", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclasses field resolution needs it registered
    spec.loader.exec_module(mod)
    return mod


@pytest_asyncio.fixture
async def tmp_db(tmp_path):
    url = f"sqlite:///{tmp_path / 'seed.db'}"
    engine = create_sqlite_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        user = User(
            id=uuid.uuid4().hex,
            username="momo",
            display_name="Momo",
            role="owner",
            status="active",
        )
        session.add(user)
        await session.commit()
        yield url, user.id
    await engine.dispose()


async def _session_count(url: str) -> int:
    engine = create_sqlite_engine(url)
    try:
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as session:
            return (await session.execute(select(func.count(Session.id)))).scalar_one()
    finally:
        await engine.dispose()


async def _events_for(url: str, session_id: str) -> list[Event]:
    engine = create_sqlite_engine(url)
    try:
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as session:
            rows = (
                await session.execute(
                    select(Event).where(Event.session_id == session_id).order_by(Event.seq)
                )
            ).scalars().all()
            return list(rows)
    finally:
        await engine.dispose()


async def test_seed_creates_demo_pages(tmp_db):
    mod = _load_seed_module()
    url, user_id = tmp_db
    rc = await mod.seed(url, username=None, reset=False)
    assert rc == 0
    assert await _session_count(url) == len(mod.DEMO_CONVERSATIONS)

    # Each page: alternating user/assistant turns, gap-free seq from 1,
    # assistant rows carry NULL author (live pi-path shape).
    engine = create_sqlite_engine(url)
    try:
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as session:
            first = (await session.execute(select(Session))).scalars().first()
            assert first.created_by_user_id == user_id
            # Shelf assigned like the API's create-route (Notebook UI lists by shelf).
            from octave.db.models.notebooks import Notebook

            nb = (
                await session.execute(
                    select(Notebook).where(Notebook.id == first.notebook_id)
                )
            ).scalar_one()
            assert nb.name == "Loose pages"
            events = (
                await session.execute(
                    select(Event).where(Event.session_id == first.id).order_by(Event.seq)
                )
            ).scalars().all()
        assert [e.seq for e in events] == list(range(1, len(events) + 1))
        assert events[0].kind == "user_message"
        assert events[0].author_participant_id is not None
        assert events[1].kind == "assistant_message"
        assert events[1].author_participant_id is None
        assert "content" in events[1].payload
    finally:
        await engine.dispose()


async def test_seed_is_idempotent(tmp_db):
    mod = _load_seed_module()
    url, _ = tmp_db
    before = await _session_count(url)
    await mod.seed(url, username=None, reset=False)
    assert await _session_count(url) == before + 3
    # Second run: everything skipped, no duplicates.
    await mod.seed(url, username=None, reset=False)
    assert await _session_count(url) == before + 3


async def test_reset_replaces_demo_set(tmp_db):
    mod = _load_seed_module()
    url, _ = tmp_db
    await mod.seed(url, username=None, reset=False)
    first_ids = set()
    engine = create_sqlite_engine(url)
    try:
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as session:
            first_ids = {s.id for s in (await session.execute(select(Session))).scalars()}
    finally:
        await engine.dispose()

    await mod.seed(url, username=None, reset=True)
    assert await _session_count(url) == 3
    engine = create_sqlite_engine(url)
    try:
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as session:
            new_ids = {s.id for s in (await session.execute(select(Session))).scalars()}
            # Old pages are gone; their events cascade away.
            assert not (first_ids & new_ids)
            orphaned = (
                await session.execute(
                    select(func.count(Event.id)).where(
                        Event.session_id.not_in(new_ids)
                    )
                )
            ).scalar_one()
            assert orphaned == 0
    finally:
        await engine.dispose()
