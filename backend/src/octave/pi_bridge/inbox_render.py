"""Render a recipient's pending agent-inbox into spawn-prompt text.

Pure function (no DB): the runtime feeds it already-fetched, already-capped
messages and appends the result to ``--append-system-prompt``. Kept separate
from ``collab.py`` because it is a different concern (inter-agent comms vs
human calibration) even though both ride the same flag.
"""

from __future__ import annotations

from datetime import UTC, datetime

from octave.db.models import AgentMessage

__all__ = ["RENDER_MSG_CHARS", "build_inbox_prompt"]

RENDER_MSG_CHARS = 2000
"""Per-message cap at render time (the send-side cap is higher; a backlog of
long notes must not eat the prompt budget)."""


def build_inbox_prompt(messages: list[AgentMessage]) -> str | None:
    """One "Agent inbox" section, or None when there is nothing to deliver.

    Ordering is the caller's (oldest first for stable delivery); each entry
    shows sender, UTC time, and the note (truncated with an ellipsis marker)."""
    if not messages:
        return None
    lines = [
        "Agent inbox — direct notes from your fellow agents. Take them into "
        "account when relevant; relay anything the user should know.",
    ]
    for i, msg in enumerate(messages, start=1):
        at = msg.created_at or datetime.now(UTC)
        stamp = at.strftime("%Y-%m-%d %H:%M UTC")
        body = (msg.body or "").strip()
        if len(body) > RENDER_MSG_CHARS:
            body = body[: RENDER_MSG_CHARS - 1].rstrip() + "…"
        lines.append(f"[{i}] From {msg.from_name} ({stamp}): {body}")
    return "\n".join(lines)
