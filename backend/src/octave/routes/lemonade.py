"""Lemonade slot status proxy — feeds the UI indicator.

Lemonade (the local inference server) exposes per-slot live state at
``GET {base}/slots``: slot id, busy/idle, prompt-eval progress and
generation progress for each in-flight request. Octave proxies it so the
browser never learns engine URLs (same pattern as :mod:`octave.routes.speech`),
and the sidebar indicator can poll a same-origin endpoint with session auth.

Env:
- ``OCTAVE_LEMONADE_BASE_URL`` (default ``https://lemonade.internal/api/v1``,
  matches the recall/embedding client)
- ``OCTAVE_LEMONADE_VERIFY_TLS`` (default off — LAN self-signed cert;
  opt back in with ``1``)

Failures surface as 502 with actionable text, never tracebacks in the UI.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from octave.auth.deps import get_current_user
from octave.db.models import User

router = APIRouter(prefix="/lemonade", tags=["lemonade"])


def _base_url() -> str:
    return os.environ.get(
        "OCTAVE_LEMONADE_BASE_URL", "https://lemonade.internal/api/v1"
    ).rstrip("/")


def _verify_tls() -> bool:
    return os.environ.get("OCTAVE_LEMONADE_VERIFY_TLS", "0") == "1"


class SlotStatus(BaseModel):
    """One slot, flattened for the UI (progress bars + state)."""

    id: int
    state: str  # "idle" | "prompt-eval" | "generating"
    task: int | None = None
    prompt_done: int = 0
    prompt_total: int = 0
    prompt_cache: int = 0
    gen_decoded: int = 0
    gen_remain: int | None = None
    max_tokens: int | None = None


class SlotsStatus(BaseModel):
    ts: str
    slots: list[SlotStatus]


def _slot_state(slot: dict[str, Any]) -> str:
    if not slot.get("is_processing"):
        return "idle"
    next_tok = (slot.get("next_token") or [{}])[0]
    decoded = int(next_tok.get("n_decoded") or 0)
    done = int(slot.get("n_prompt_tokens_processed") or 0)
    total = int(slot.get("n_prompt_tokens") or 0)
    if decoded > 0 or (total > 0 and done >= total):
        return "generating"
    return "prompt-eval"


@router.get("/slots", response_model=SlotsStatus)
async def lemonade_slots(user: User = Depends(get_current_user)) -> SlotsStatus:
    """Live per-slot status of the Lemonade inference server."""
    url = f"{_base_url()}/slots"
    try:
        async with httpx.AsyncClient(verify=_verify_tls(), timeout=5.0) as client:
            r = await client.get(url)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502, detail=f"lemonade unreachable: {exc}"
        ) from exc
    if r.status_code != 200:
        raise HTTPException(status_code=502, detail=f"lemonade returned {r.status_code}")
    try:
        raw = r.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="lemonade returned non-JSON") from exc
    if not isinstance(raw, list):
        raise HTTPException(status_code=502, detail="unexpected slots payload shape")

    slots: list[SlotStatus] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        next_list = item.get("next_token")
        next_tok = next_list[0] if isinstance(next_list, list) and next_list else {}
        if not isinstance(next_tok, dict):
            next_tok = {}
        params = item.get("params") if isinstance(item.get("params"), dict) else {}
        remain = next_tok.get("n_remain")
        max_tokens = params.get("max_tokens")
        slots.append(
            SlotStatus(
                id=int(item.get("id", -1)),
                state=_slot_state(item),
                task=item.get("id_task"),
                prompt_done=int(item.get("n_prompt_tokens_processed") or 0),
                prompt_total=int(item.get("n_prompt_tokens") or 0),
                prompt_cache=int(item.get("n_prompt_tokens_cache") or 0),
                gen_decoded=int(next_tok.get("n_decoded") or 0),
                gen_remain=int(remain) if isinstance(remain, int) and remain >= 0 else None,
                max_tokens=max_tokens if isinstance(max_tokens, int) else None,
            )
        )
    return SlotsStatus(ts=datetime.now(UTC).isoformat(), slots=slots)
