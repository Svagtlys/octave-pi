"""Agent-to-agent messaging: a durable inbox between named agents (AM #5).

A message is one addressed note from one agent to another, written while the
sender is talking with the human and delivered to the recipient two ways:
auto-injected into the recipient's next local spawn prompt (``injected_at``)
and always readable mid-session via ``read_agent_inbox``. Display names are
denormalised (``Participant.label`` posture) so deleting an agent never
destroys or un-legends its notes — both FKs SET NULL, the labels survive.
"""

from datetime import datetime

from sqlalchemy import ForeignKey, Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from octave.db.models.base import Base, UTCDateTime, utcnow

__all__ = ["AgentMessage"]


class AgentMessage(Base):
    """One inter-agent message (the board between agent inboxes).

    ``to_agent_id`` is the hard addressing target; ``from_agent_id`` NULL =
    a message sent from a generic/default chat (no named agent behind it),
    rendered as "assistant". Neither FK may destroy history: both SET NULL.
    """

    __tablename__ = "agent_messages"
    __table_args__ = (
        Index("ix_agent_messages_to_injected", "to_agent_id", "injected_at"),
        Index("ix_agent_messages_from_created", "from_agent_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    from_agent_id: Mapped[str | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL")
    )
    to_agent_id: Mapped[str | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL")
    )
    """Addressed-to agent. SET NULL (house posture: deleting a definition
    never destroys history); ``to_name`` keeps the addressing legible."""
    from_name: Mapped[str] = mapped_column(Text, nullable=False)
    """Sender display name at send time ("assistant" when unnamed)."""
    to_name: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    injected_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    """Set the moment the message is rendered into the recipient's spawn
    prompt. NULL = still pending (delivered at next local spawn, or read
    mid-session via the inbox tool)."""
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, nullable=False
    )
