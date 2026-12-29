"""Seed ready-made demo conversations into an Octave database.

Use when you want pages in the ToC without chatting to create them (dev
boxes, demos, fresh installs):

    cd backend
    uv run python scripts/seed_demo_conversations.py            # first user (owner)
    uv run python scripts/seed_demo_conversations.py --user alice
    uv run python scripts/seed_demo_conversations.py --reset    # re-seed the demo set
    OCTAVE_DB_URL="sqlite+aiosqlite:///other.db" uv run python scripts/seed_demo_conversations.py

Behaviour:
  * Uses the app's own stores (SessionStore/EventStore) so seeded rows are
    exactly what the API would write — same tables, payload validation,
    gap-free seq. Assistant turns carry ``author=NULL`` like the live pi
    path (the UI renders sides from ``kind``, not author).
  * Idempotent by default: a demo title that already exists for the user is
    skipped. ``--reset`` deletes the demo set for that user first.
  * DB URL resolution mirrors ``octave.db.config.DatabaseSettings``
    (``OCTAVE_DB_URL`` env / ``.env`` / ``sqlite:///octave.db`` in cwd).

The demo set deliberately exercises UI surface: one short Q&A, one long
multi-paragraph answer (scroll + "↑ top"), one planning thread.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from octave.db._bootstrap import create_sqlite_engine
from octave.db.event_store import EventStore
from octave.db.models import Base, Event, Participant, Session, User
from octave.db.notebook_store import NotebookStore
from octave.db.session_store import SessionStore
from octave.db.types import EventKind


@dataclass(frozen=True)
class Turn:
    who: str  # "user" | "assistant"
    text: str
    thinking: str | None = None


DEMO_CONVERSATIONS: list[tuple[str, datetime, list[Turn]]] = [
    (
        "Where did I put the good coffee?",
        datetime.now(timezone.utc) - timedelta(hours=26),
        [
            Turn("user", "Where did I put the good coffee? The Colombian, not the supermarket stuff."),
            Turn(
                "assistant",
                "You moved it to the **top shelf of the pantry** on Saturday — next to "
                "the oat milk, in the brown box with the lid.\n\nI noted it when you "
                "told me, so I wouldn't send you rummaging. Want me to also remind you "
                "when the bag runs low?",
            ),
        ],
    ),
    (
        "Plan the Saturday garden shift",
        datetime.now(timezone.utc) - timedelta(hours=3),
        [
            Turn("user", "Plan the Saturday garden shift. I've got three hours before lunch."),
            Turn(
                "assistant",
                "Here's a plan that fits three hours without eating into lunch:\n\n"
                "1. **09:00 — Clear the beds** (30 min). Pull the dead beans and the "
                "straggly basil; the tomatoes are still going, so leave them.\n"
                "2. **09:30 — Watering + mulch top-up** (45 min). The beans drink most; "
                "the mulch in the south bed has thinned out.\n"
                "3. **10:15 — Compost turn** (20 min). It's ready to turn — it smells "
                "right, not sour.\n"
                "4. **10:35 — Seed starting** (45 min). Succession sow the beetroot "
                "and the second batch of coriander; both want a shallow sowing.\n"
                "5. **11:20 — Weeds + tidy-up** (30 min). Then tools back on the rack, "
                "hoses coiled, and you've got twenty minutes to spare before lunch.\n\n"
                "Two cautions: don't feed the tomatoes this week — they're still "
                "setting fruit and extra nitrogen now means lush growth, fewer "
                "tomatoes. And check the drip line timer on Friday; it's been off by "
                "a day or two.\n\nWant me to set a 08:45 reminder for Saturday so the "
                "watering goes in while the soil is cold?",
                thinking="Three hours, before lunch. Order matters: heavy work first "
                "while it's cool, seed starting needs dry hands and a calm hour, "
                "tidy-up last so nothing gets tracked over clean work.",
            ),
            Turn(
                "user",
                "Good plan. Add the reminder, and if it's forecast wet, push seed "
                "starting to Sunday morning.",
            ),
            Turn(
                "assistant",
                "Done — Saturday 08:45 reminder is set. I'll check the forecast on "
                "Friday afternoon: if rain is likely before midday, seed starting "
                "moves to **Sunday 09:00** and Saturday's slot becomes an extra "
                "weeding pass (which the beds will enjoy). I'll confirm the call "
                "when I have the numbers.",
            ),
        ],
    ),
    (
        "What's on the UI backlog?",
        datetime.now(timezone.utc) - timedelta(minutes=40),
        [
            Turn(
                "user",
                "Give me a quick rundown of what's still open on the mobile UI backlog.",
            ),
            Turn(
                "assistant",
                "Here's where things stand in `docs/uiux-to-do.md` §1 (mobile):\n\n"
                "- **Done this week:** bottom-sheet pullouts instead of "
                "right-anchored overlays, pinned drawer dismiss, re-open-at-newest "
                "with an “↑ top” button.\n"
                "- **Next up:** responsive layout pass (the D4 quiet-room model at "
                "wider phone sizes), and full backlinks v2 — showing which "
                "responses *referenced* a given message.\n"
                "- **Blocked-ish:** image history in reopened transcripts. Pi stores "
                "the bytes in the session file, but ingest replays text only, so "
                "reopened pages show no thumbnails. Needs thread image blocks "
                "through `pi_bridge/ingest` and the transcript endpoint.\n\n"
                "Want me to open the checklist and mark anything off?",
            ),
        ],
    ),
]


def _db_url(cli_value: str | None) -> str:
    """Resolve like ``DatabaseSettings`` but return a logical sqlite URL."""
    raw = cli_value or os.environ.get("OCTAVE_DB_URL")
    if not raw:
        env_file = os.path.join(os.getcwd(), ".env")
        if os.path.exists(env_file):
            for line in open(env_file, encoding="utf-8"):
                line = line.strip()
                if line.startswith("OCTAVE_DB_URL="):
                    raw = line.split("=", 1)[1].strip().strip('"').strip("'")
                    break
    if not raw:
        return "sqlite:///octave.db"
    return raw.replace("sqlite+aiosqlite://", "sqlite://", 1)


async def _resolve_user(session, username: str | None):
    if username:
        user = (
            await session.execute(
                select(User).where(
                    (User.username == username.lower()) | (User.id == username)
                )
            )
        ).scalar_one_or_none()
        if user is None:
            raise SystemExit(f"error: no user {username!r} (try --list-users)")
        return user
    users = (await session.execute(select(User).order_by(User.role, User.username))).scalars().all()
    if not users:
        raise SystemExit("error: no users in this database — create one first")
    # Owner first when present; otherwise the alphabetically first account.
    owners = [u for u in users if u.role == "owner"]
    return (owners or users)[0]


async def _ensure_user_participant(session, user: User) -> str:
    part = (
        await session.execute(select(Participant).where(Participant.user_id == user.id))
    ).scalar_one_or_none()
    if part is None:
        part = Participant(id=uuid.uuid4().hex, user_id=user.id, label=user.display_name)
        session.add(part)
        await session.flush()
    return part.id


async def seed(
    url: str,
    *,
    username: str | None,
    reset: bool,
    list_users: bool = False,
) -> int:
    engine = create_sqlite_engine(url)
    try:
        # Fresh-install tolerance: a brand-new DB has no schema yet.
        async with engine.connect() as conn:
            rows = (await conn.exec_driver_sql("PRAGMA table_info(sessions)")).fetchall()
        if not rows:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as session:
            user = await _resolve_user(session, username)
            if list_users:
                all_users = (
                    (await session.execute(select(User))).scalars().all()
                )
                for u in all_users:
                    print(f"{u.username}  ({u.display_name}, {u.role})")
                return 0
            part_id = await _ensure_user_participant(session, user)
            # The Notebook UI lists pages *by shelf*; the API's create-route
            # always assigns one (default "Loose pages", created on demand).
            # NULL-shelf sessions are invisible there — mirror the route.
            from octave.db.models.notebooks import DEFAULT_NOTEBOOK_NAME

            notebook = await NotebookStore(session).default_for_user(
                user.id, name=DEFAULT_NOTEBOOK_NAME
            )
            await session.commit()
            notebook_id = notebook.id

            titles = [t for t, _, _ in DEMO_CONVERSATIONS]
            if reset:
                existing = (
                    await session.execute(
                        select(Session).where(
                            Session.created_by_user_id == user.id,
                            Session.title.in_(titles),
                        )
                    )
                ).scalars().all()
                for row in existing:
                    await session.execute(delete(Event).where(Event.session_id == row.id))
                    await session.delete(row)
                await session.commit()
                print(f"reset: removed {len(existing)} previous demo page(s)")

            created = skipped = 0
            for title, start_ts, turns in DEMO_CONVERSATIONS:
                already = (
                    await session.execute(
                        select(Session).where(
                            Session.created_by_user_id == user.id,
                            Session.title == title,
                        )
                    )
                ).scalar_one_or_none()
                if already is not None:
                    print(f"skip  {title!r} (exists: {already.id[:8]})")
                    skipped += 1
                    continue

                store = SessionStore(session)
                row = await store.create_session(
                    owner_user_id=user.id,
                    owner_participant_id=part_id,
                    title=title,
                    title_source="user",
                    notebook_id=notebook_id,
                )
                events = EventStore(session)
                for i, turn in enumerate(turns):
                    kind = (
                        EventKind.USER_MESSAGE
                        if turn.who == "user"
                        else EventKind.ASSISTANT_MESSAGE
                    )
                    author = part_id if turn.who == "user" else None
                    payload: dict = {"content": turn.text}
                    if kind is EventKind.ASSISTANT_MESSAGE:
                        payload["model_name"] = "local-model"
                        if turn.thinking:
                            payload["thinking"] = turn.thinking
                            payload["thinking_secs"] = 4
                    ev = await events.append(row.id, kind, author_participant_id=author, payload=payload)
                    # Stagger timestamps so the page reads like a real exchange.
                    ev.created_at = start_ts + timedelta(minutes=4 * i)
                created += 1
                print(f"seed  {title!r} -> session {row.id[:8]} ({len(turns)} messages)")
            await session.commit()
            print(f"done: {created} seeded, {skipped} skipped (user: {user.username})")
            return 0
    finally:
        await engine.dispose()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db-url", help="sqlite URL (default: OCTAVE_DB_URL / .env / ./octave.db)")
    ap.add_argument("--user", help="username or id to seed for (default: owner/first user)")
    ap.add_argument("--reset", action="store_true", help="delete this demo set for the user first")
    ap.add_argument("--list-users", action="store_true", help="print users and exit")
    args = ap.parse_args()
    try:
        sys.exit(asyncio.run(seed(_db_url(args.db_url), username=args.user, reset=args.reset, list_users=args.list_users)))
    except SystemExit:
        raise
    except Exception as exc:  # surface a clean one-line failure for dev use
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
