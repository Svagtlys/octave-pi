"""Agent inbox store — send / read / delivery bookkeeping for agent_messages.

App-validated semantics (the DB stays dumb):
- names resolve exact → casefolded → id; ambiguous or unknown = error with
  the valid roster (mirrors the ``list_agents`` tool contract);
- bodies are capped at ``BODY_MAX_CHARS`` (prompt-budget, not a database
  concern);
- delivery is optimistic: spawn marks pending messages injected AFTER the
  transport is built, so a failed spawn keeps them pending;
- nothing here commits except :meth:`AgentInboxStore.mark_injected` (the one
  write that must land before the next read — caller still owns the session).
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from octave.db.models import Agent, AgentMessage
from octave.db.models.base import utcnow

__all__ = ["AgentInboxStore", "AgentNameError", "BODY_MAX_CHARS"]

BODY_MAX_CHARS = 4000
"""Max message body (send-side gate; the render side re-caps lower)."""

DEFAULT_SENDER_LABEL = "assistant"
"""Label used when a message is sent from an unnamed/default chat."""


class AgentNameError(ValueError):
    """A from/to name resolved to nothing (or to several agents).

    ``.valid`` carries the roster sentence for the caller's error text."""

    def __init__(self, name: str, valid: list[str]) -> None:
        self.name = name
        self.valid = valid
        super().__init__(f"no such agent as {name!r}")


class AgentInboxStore:
    """Queries + writes over ``agent_messages``. Constructed with the
    caller's session; never commits (except mark_injected, which flushes a
    single UPDATE and leaves commit to the caller)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # -- roster -----------------------------------------------------------

    async def roster(self) -> list[str]:
        """Agent names, ordered (the valid-name list for error sentences)."""
        result = await self._session.execute(select(Agent.name))
        return sorted(result.scalars().all(), key=str.casefold)

    async def resolve(self, name_or_id: str) -> Agent:
        """Exact name → casefolded name → exact id. Raises AgentNameError."""
        name = (name_or_id or "").strip()
        agent = await self._session.scalar(
            select(Agent).where(Agent.name == name)
        )
        if agent is None and name:
            agent = await self._session.scalar(
                select(Agent).where(func.lower(Agent.name) == name.casefold())
            )
        if agent is None and name:
            agent = await self._session.get(Agent, name)
        if agent is None:
            raise AgentNameError(name, await self.roster())
        return agent

    # -- send / read ------------------------------------------------------

    async def send(
        self,
        *,
        from_agent: Agent | None,
        to_agent: Agent,
        body: str,
    ) -> AgentMessage:
        """Record one message. Body must be non-empty and within cap.
        Never commits."""
        text = (body or "").strip()
        if not text:
            raise ValueError("empty message")
        if len(text) > BODY_MAX_CHARS:
            raise ValueError(
                f"message too long ({len(text)} chars; max {BODY_MAX_CHARS})"
            )
        msg = AgentMessage(
            id=uuid.uuid4().hex,
            from_agent_id=from_agent.id if from_agent else None,
            to_agent_id=to_agent.id,
            from_name=from_agent.name if from_agent else DEFAULT_SENDER_LABEL,
            to_name=to_agent.name,
            body=text,
        )
        self._session.add(msg)
        await self._session.flush()
        return msg

    async def inbox(
        self, to_agent_id: str, *, limit: int = 15
    ) -> list[AgentMessage]:
        """Recent messages addressed to one agent, newest first (cap 50)."""
        limit = max(1, min(limit, 50))
        rows = (
            await self._session.execute(
                select(AgentMessage)
                .where(AgentMessage.to_agent_id == to_agent_id)
                .order_by(AgentMessage.created_at.desc(), AgentMessage.id.desc())
                .limit(limit)
            )
        ).scalars().all()
        return list(rows)

    async def pending_for(
        self, agent_id: str, *, limit: int = 8
    ) -> list[AgentMessage]:
        """Not-yet-injected messages for one agent, oldest first (the spawn
        injection feed; capped so a backlog can't eat the prompt budget)."""
        rows = (
            await self._session.execute(
                select(AgentMessage)
                .where(
                    AgentMessage.to_agent_id == agent_id,
                    AgentMessage.injected_at.is_(None),
                )
                .order_by(AgentMessage.created_at.asc(), AgentMessage.id.asc())
                .limit(limit)
            )
        ).scalars().all()
        return list(rows)

    async def mark_injected(self, message_ids: list[str]) -> int:
        """Stamp ``injected_at`` on delivered messages (flush only)."""
        if not message_ids:
            return 0
        await self._session.execute(
            update(AgentMessage)
            .where(AgentMessage.id.in_(message_ids))
            .values(injected_at=utcnow())
        )
        await self._session.flush()
        return len(message_ids)
