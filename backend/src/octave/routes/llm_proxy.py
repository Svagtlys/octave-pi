"""LLM completion proxy — captures ``x_lemonade_context`` for the UI.

Why: Lemonade (llama.cpp) stamps every chat completion with
``x_lemonade_context.slot_id`` — the slot that served it — in both the JSON
body and the final SSE chunk (see docs/api/openai.md, "Response Headers"/
context fields). pi (the agent runtime) does not surface this field, so the
UI had no way to map a session to its inference slot exactly.

This route sits between pi and Lemonade for that one reason: it forwards
``POST /v1/chat/completions`` transparently (SSE passthrough, unbuffered),
extracts ``slot_id`` + context token stats as the response finishes, and
records ``{ts, slot_id, model}`` in a small ring. The This-page card then
asks "which slot served completions during this run's window?" — exact,
server-declared, no guessing (Momo 2026-12-31).

Trust model: same LAN-implicit trust as the recall/naming clients that call
Lemonade directly with no credentials. pi's local-model provider URL is
pointed here; everything else flows through untouched.

Status note (2026-12-31): the current Lemonade build does NOT emit
``x_lemonade_context`` in responses — verified across loaded models,
streamed and non-streamed (docs describe the field upstream). The proxy
therefore records nothing today; the panel falls back to baseline
heuristics. Keep this route: it becomes the exact path the moment the
Lemonade build emits the field, with no UI change.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections import deque
from typing import Any, AsyncIterator

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from octave.auth.deps import get_current_user
from octave.db.models import User

router = APIRouter(prefix="/llm", tags=["llm-proxy"])
log = logging.getLogger(__name__)

#: (ts, slot_id, model) for recent completions through this proxy.
_COMPLETIONS: deque[dict[str, Any]] = deque(maxlen=200)


def _base_url() -> str:
    return os.environ.get(
        "OCTAVE_LEMONADE_BASE_URL", "https://lemonade.internal/api/v1"
    ).rstrip("/")


def _verify_tls() -> bool:
    return os.environ.get("OCTAVE_LEMONADE_VERIFY_TLS", "0") == "1"


def record_completion(
    slot_id: int | None,
    model: str | None,
    retained: int | None = None,
    capacity: int | None = None,
) -> None:
    if slot_id is None:
        return
    _COMPLETIONS.append(
        {
            "ts": time.time(),
            "slot_id": slot_id,
            "model": model,
            "retained_context_tokens": retained,
            "capacity_tokens": capacity,
        }
    )
    log.info("llm relay: captured completion on lemonade slot %d", slot_id)


def recent_completions(since_ts: float) -> list[dict[str, Any]]:
    return [c for c in _COMPLETIONS if c["ts"] >= since_ts]


def _extract_context(obj: dict[str, Any]) -> None:
    """Pull x_lemonade_context out of one completion payload (JSON or SSE chunk)."""
    ctx = obj.get("x_lemonade_context")
    if not isinstance(ctx, dict):
        return
    slot_id = ctx.get("slot_id")
    if not isinstance(slot_id, int):
        return
    model = None
    if isinstance(obj.get("model"), str):
        model = obj["model"]
    retained = ctx.get("retained_context_tokens")
    capacity = ctx.get("capacity_tokens")
    record_completion(
        slot_id,
        model,
        retained if isinstance(retained, int) else None,
        capacity if isinstance(capacity, int) else None,
    )


@router.post("/chat/completions")
async def proxy_chat_completions(request: Request) -> Any:
    """Transparent forward to Lemonade; captures slot_id on the way back."""
    body = await request.body()
    headers = {k: v for k, v in request.headers.items() if k.lower() in (
        "content-type", "authorization",
    )}
    upstream = f"{_base_url()}/chat/completions"
    try:
        client = httpx.AsyncClient(verify=_verify_tls(), timeout=httpx.Timeout(600.0, connect=10.0))
        req = client.build_request("POST", upstream, content=body, headers=headers)
        resp = await client.send(req, stream=True)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"lemonade unreachable: {exc}") from exc

    if resp.status_code != 200:
        err = await resp.aread()
        await client.aclose()
        return JSONResponse(status_code=resp.status_code, content={"detail": err.decode(errors="replace")[:2000]})

    ctype = resp.headers.get("content-type", "")
    if "text/event-stream" in ctype:
        async def relay() -> AsyncIterator[bytes]:
            buf = ""

            def try_parse(line: str) -> None:
                line = line.strip().removeprefix("data:").strip()
                if not line or line == "[DONE]":
                    return
                try:
                    _extract_context(json.loads(line))
                except ValueError:
                    pass

            try:
                async for chunk in resp.aiter_bytes():
                    buf += chunk.decode(errors="replace")
                    # Parse complete lines only; a line split mid-JSON by TCP
                    # framing stays in the buffer until its newline arrives.
                    *lines, buf = buf.split("\n")
                    for line in lines:
                        try_parse(line)
                    yield chunk
            finally:
                try_parse(buf)  # trailing payload without a final newline
                await resp.aclose()
                await client.aclose()

        return StreamingResponse(
            relay(),
            status_code=200,
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache"},
        )

    payload = await resp.aread()
    await client.aclose()
    try:
        _extract_context(json.loads(payload))
    except ValueError:
        pass
    return JSONResponse(status_code=200, content=json.loads(payload))


@router.get("/models")
async def proxy_models(user: User = Depends(get_current_user)) -> Any:
    """Small passthrough so clients can list models through the same host."""
    try:
        async with httpx.AsyncClient(verify=_verify_tls(), timeout=10.0) as client:
            r = await client.get(f"{_base_url()}/models")
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"lemonade unreachable: {exc}") from exc
    return JSONResponse(status_code=r.status_code, content=r.json())


@router.get("/completions")
def completions_log(user: User = Depends(get_current_user), since: float | None = None) -> dict[str, Any]:
    """Recent completions seen by the proxy — the session→slot join table.

    ``since`` is a unix timestamp; the UI passes this run's start so it only
    sees work done during the page it is looking at.
    """
    floor = since if since is not None and since > 0 else 0.0
    return {"completions": recent_completions(floor)}
