"""Session discovery for agent-directed chat (AM #6).

Pure query store over ``sessions`` + ``vault_items`` + ``events``: find the
owner's sessions by title, recorded summary, or transcript tail. The recall
tools layer ranks/renders; this module owns the SQL. No commits.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from octave.db.models import Event, Session, VaultItem

__all__ = ["SessionHit", "SessionSearchStore"]

# Candidate ceiling per query: the owner's most recently active sessions.
# Deeper history is reachable by title (exact) — substring search over a
# whole vault would be the slow path we don't need at household scale.
CANDIDATE_LIMIT = 100
# Transcript tail scanned per candidate session (newest events first).
TRANSCRIPT_TAIL_EVENTS = 25
# Snippet length returned around a match.
SNIPPET_CHARS = 120


@dataclass(frozen=True)
class SessionHit:
    """One matching session with the field that matched + a snippet."""

    session_id: str
    title: str | None
    agent_id: str | None
    runtime_host: str | None
    last_activity: object  # datetime; `object` keeps this module import-light
    matched_in: str  # "title" | "summary" | "transcript"
    snippet: str


def _snippet_around(text: str, needle: str) -> str:
    """A window of ``text`` around the first ``needle`` hit (casefolded)."""
    idx = text.casefold().find(needle.casefold())
    if idx < 0:
        return text[:SNIPPET_CHARS].rstrip()
    start = max(0, idx - SNIPPET_CHARS // 3)
    chunk = text[start : start + SNIPPET_CHARS]
    return chunk.strip()


class SessionSearchStore:
    """Owner-scoped search across titles, summaries, transcript tails."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def search(
        self, owner_id: str, query: str, *, limit: int = 5
    ) -> list[SessionHit]:
        """Sessions matching ``query`` anywhere in title/summary/transcript.

        Ranked title > summary > transcript; within a field, most recently
        active first. ``limit`` clamps to [1, 20]."""
        needle = (query or "").strip()
        if not needle:
            return []
        limit = max(1, min(limit, 20))

        # ``last_activity`` is derived (see SessionStore.list_sessions):
        # COALESCE(MAX(events.created_at), sessions.created_at).
        last_activity = func.coalesce(
            select(func.max(Event.created_at))
            .where(Event.session_id == Session.id)
            .correlate(Session)
            .scalar_subquery(),
            Session.created_at,
        ).label("last_activity")

        result = await self._session.execute(
            select(Session, last_activity)
            .where(
                Session.created_by_user_id == owner_id,
                Session.deleted_at.is_(None),
            )
            .order_by(last_activity.desc(), Session.id.desc())
            .limit(CANDIDATE_LIMIT)
        )
        rows = result.all()

        hits: list[SessionHit] = []
        for row, activity in rows:
            title = row.title or ""
            if needle.casefold() in title.casefold():
                hits.append(
                    self._hit(row, activity, "title", _snippet_around(title, needle))
                )
                continue
            summary_text = await self._summary_text(row.id)
            if summary_text and needle.casefold() in summary_text.casefold():
                hits.append(
                    self._hit(
                        row,
                        activity,
                        "summary",
                        _snippet_around(summary_text, needle),
                    )
                )
                continue
            tail = await self._transcript_tail(row.id)
            if tail and needle.casefold() in tail.casefold():
                hits.append(
                    self._hit(
                        row, activity, "transcript", _snippet_around(tail, needle)
                    )
                )
        return hits[:limit]

    # -- internals ----------------------------------------------------------

    def _hit(
        self,
        row: Session,
        activity: object,
        matched_in: str,
        snippet: str,
    ) -> SessionHit:
        return SessionHit(
            session_id=row.id,
            title=row.title,
            agent_id=row.agent_id,
            runtime_host=row.runtime_host,
            last_activity=activity,
            matched_in=matched_in,
            snippet=snippet,
        )

    async def _summary_text(self, session_id: str) -> str | None:
        """The recorded summary for one session (name + body), or None."""
        item = await self._session.get(VaultItem, f"session_summary:{session_id}")
        if item is None:
            return None
        meta = item.meta if isinstance(item.meta, dict) else {}
        if meta.get("session_id") != session_id:
            return None
        text = "\n".join(p for p in (item.name or "", item.content or "") if p)
        return text or None

    def _event_text(self, ev: Event) -> str | None:
        """Human text for one transcript event.

        Message kinds carry a ``content`` key — prefer the conversation
        text so hits read like speech, not JSON wrappers; anything else
        (tool calls, state) falls back to the JSON dump."""
        payload = ev.payload
        if isinstance(payload, str):
            return payload or None
        if isinstance(payload, dict) and isinstance(payload.get("content"), str):
            return payload["content"] or None
        if payload:
            return json.dumps(payload, ensure_ascii=False)
        return None

    async def _transcript_tail(self, session_id: str) -> str | None:
        """Newest ``TRANSCRIPT_TAIL_EVENTS`` as one string, or None."""
        events = (
            (
                await self._session.execute(
                    select(Event)
                    .where(Event.session_id == session_id)
                    .order_by(Event.seq.desc())
                    .limit(TRANSCRIPT_TAIL_EVENTS)
                )
            )
            .scalars()
            .all()
        )
        if not events:
            return None
        chunks = [text for ev in events if (text := self._event_text(ev))]
        return "\n".join(chunks) or None
