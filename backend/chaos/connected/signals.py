"""Bounded OTLP JSON metric points and log metadata. Raw log bodies are never stored."""

import json
import math
import time
from fastapi import APIRouter, Request, Header, HTTPException
from . import store

router = APIRouter(prefix="/api/connected")


def parse(payload, signal, inventory):
    ids = {r["id"] for r in inventory["resources"]}
    names = {
        r["name"]: r["id"]
        for r in inventory["resources"]
        if sum(x["name"] == r["name"] for x in inventory["resources"]) == 1
    }
    groups = payload.get("resourceMetrics" if signal == "metrics" else "resourceLogs")
    if not isinstance(groups, list):
        raise ValueError("Missing resource groups")
    rows = []
    for group in groups:
        attrs = {
            a["key"]: a.get("value", {}).get("stringValue")
            for a in group.get("resource", {}).get("attributes", [])
        }
        rid = attrs.get("faultline.resource.id") or names.get(attrs.get("service.name"))
        for scope in group.get(
            "scopeMetrics" if signal == "metrics" else "scopeLogs", []
        ):
            if signal == "logs":
                for log in scope.get("logRecords", []):
                    rows.append(
                        {
                            "service": rid if rid in ids else None,
                            "time_ns": str(int(log.get("timeUnixNano", "0"))),
                            "trace_id": str(log.get("traceId", ""))[:64],
                            "span_id": str(log.get("spanId", ""))[:32],
                            "severity": int(log.get("severityNumber", 0)),
                        }
                    )
            else:
                for metric in scope.get("metrics", []):
                    kind = next(
                        (k for k in ["gauge", "sum", "histogram"] if k in metric), None
                    )
                    if not kind:
                        continue
                    for point in metric[kind].get("dataPoints", []):
                        numeric = {}
                        for key in ["asDouble", "asInt", "count", "sum", "min", "max"]:
                            if key in point:
                                value = float(point[key])
                                if not math.isfinite(value):
                                    raise ValueError("Nonfinite metric")
                                numeric[key] = value
                        rows.append(
                            {
                                "service": rid if rid in ids else None,
                                "time_ns": str(int(point.get("timeUnixNano", "0"))),
                                "name": str(metric.get("name", ""))[:160],
                                "unit": str(metric.get("unit", ""))[:30],
                                "kind": kind,
                                "values": numeric,
                                "temporality": metric[kind].get(
                                    "aggregationTemporality"
                                ),
                                "trace_ids": [
                                    str(x.get("traceId", ""))[:64]
                                    for x in point.get("exemplars", [])[:10]
                                    if x.get("traceId")
                                ],
                            }
                        )
            if len(rows) > 2000:
                raise ValueError("Too many data points")
    return rows


@router.post("/agent/{id}/v1/{signal}")
async def ingest(
    id: str,
    signal: str,
    request: Request,
    authorization: str | None = Header(default=None),
):
    from .api import get, authorize

    if signal not in {"metrics", "logs"}:
        raise HTTPException(404, "Signal not supported")
    with store.transaction() as db:
        env = get(db, "environments", id)
        authorize(env, authorization)
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "OTLP JSON required")
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 2_000_000:
            raise HTTPException(413, "Batch exceeds 2 MB")
    try:
        rows = parse(json.loads(raw), signal, env["inventory"])
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise HTTPException(422, "Invalid signal batch")
    with store.transaction() as db:
        key = id + ":" + signal
        try:
            old = store.get(db, "signals", key)["rows"]
        except KeyError:
            old = []
        store.put(
            db,
            "signals",
            key,
            {"rows": (old + rows)[-2000:], "received_at": store.now()},
        )
    return {}


@router.get("/environments/{id}/signals")
def latest(id: str):
    from .api import get

    result = {}
    now = time.time_ns()
    with store.transaction() as db:
        get(db, "environments", id)
        for signal in ["metrics", "logs"]:
            try:
                value = store.get(db, "signals", id + ":" + signal)
            except KeyError:
                value = {"rows": [], "received_at": None}
            result[signal] = {
                **value,
                "rows": [
                    r
                    for r in value["rows"]
                    if 0 <= now - int(r["time_ns"]) <= 60_000_000_000
                ],
            }
    return result


def correlate(db, environment, run_id, samples):
    """Seal only exported telemetry explicitly associated with recorded requests."""
    request_ids = {s.trace_id for s in samples if s.trace_id}
    try:
        spans = store.get(db, "telemetry", environment)["spans"]
    except KeyError:
        spans = []
    matched = [
        s
        for s in spans
        if s.get("run_id") == run_id and s.get("request_id") in request_ids
    ][:200]
    trace_ids = {s["trace_id"] for s in matched if s.get("trace_id")}
    result = {"traces": matched, "metrics": [], "logs": []}
    if trace_ids:
        for signal in ("metrics", "logs"):
            try:
                rows = store.get(db, "signals", environment + ":" + signal)["rows"]
            except KeyError:
                continue
            result[signal] = [
                r
                for r in rows
                if r.get("trace_id") in trace_ids
                or trace_ids.intersection(r.get("trace_ids", []))
            ][:100]
    return result
