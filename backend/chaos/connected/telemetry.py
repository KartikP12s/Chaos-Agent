"""Authenticated, bounded OTLP/HTTP JSON trace ingestion; separate from run evidence."""

import json
import time
from fastapi import APIRouter, Header, HTTPException, Request
from . import store
from .models import Inventory
from .discovery import otlp_spans, observed_links

router = APIRouter(prefix="/api/connected")


@router.post("/agent/{id}/v1/traces")
async def ingest(
    id: str, request: Request, authorization: str | None = Header(default=None)
):
    from .api import get, authorize

    with store.transaction() as db:
        env = get(db, "environments", id)
        authorize(env, authorization)
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "This receiver supports OTLP/HTTP JSON only")
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 2_000_000:
            raise HTTPException(413, "Trace batch exceeds 2 MB")
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict) or not isinstance(
            payload.get("resourceSpans"), list
        ):
            raise ValueError("Expected resourceSpans array")
        spans = otlp_spans(payload, Inventory(**env["inventory"]))
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise HTTPException(422, "Invalid OTLP JSON trace batch")
    with store.transaction() as db:
        env = get(db, "environments", id)
        authorize(env, authorization)
        try:
            current = store.get(db, "telemetry", id)
        except KeyError:
            current = {"spans": [], "batches": 0}
        # Deduplicate exporter retries; retain a rolling bounded window per environment.
        indexed = {(s["trace_id"], s["span_id"]): s for s in current["spans"]}
        for s in spans:
            indexed[(s["trace_id"], s["span_id"])] = s
        retained = list(indexed.values())[-2000:]
        store.put(
            db,
            "telemetry",
            id,
            {
                "spans": retained,
                "batches": current["batches"] + 1,
                "received_at": store.now(),
                "received_epoch": time.time(),
            },
        )
    return {}


@router.get("/environments/{id}/telemetry")
def latest(id: str):
    from .api import get

    with store.transaction() as db:
        get(db, "environments", id)
        try:
            value = store.get(db, "telemetry", id)
        except KeyError:
            return {"spans": [], "links": [], "fresh": False, "received_at": None}
    now_ns = time.time_ns()
    # Old/replayed spans cannot become fresh merely because they arrived recently.
    recent = [
        s for s in value["spans"] if 0 <= now_ns - int(s["end_ns"]) <= 60_000_000_000
    ]
    fresh = time.time() - value["received_epoch"] < 60 and bool(recent)
    return {
        **value,
        "fresh": fresh,
        "spans": recent if fresh else [],
        "retained_spans": len(value["spans"]),
        "links": [e.model_dump() for e in observed_links(recent)] if fresh else [],
    }
