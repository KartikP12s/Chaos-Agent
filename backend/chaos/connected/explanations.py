"""Deterministic, navigable statements tied to recorded evidence, not inferred causality."""

from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api/connected")


@router.get("/runs/{id}/explanation")
def explain(id: str):
    from .api import run

    r = run(id)
    ev = r.get("evidence", {})
    facts = []
    for i, s in enumerate(ev.get("spans", [])):
        if s.get("injected"):
            facts.append(
                {
                    "kind": "observed",
                    "text": f"{s.get('operation', 'Call')} {s.get('resource', '')}: {s.get('code') or s.get('outcome')}. Requested fault "
                    + (
                        "completed."
                        if s.get("completed_fault")
                        else "was not confirmed complete."
                    ),
                    "service": s.get("service"),
                    "trace_id": s.get("trace_id"),
                    "source": s.get("source"),
                    "revision": s.get("revision"),
                    "evidence_url": f"/api/connected/runs/{id}/evidence/spans/{i}",
                }
            )
    for i, s in enumerate(ev.get("samples", [])):
        facts.append(
            {
                "kind": "observed",
                "text": f"{s['phase']} request {s['index'] + 1}: HTTP {s.get('status')}, {s['elapsed_ms']} ms.",
                "service": s["service"],
                "trace_id": s.get("trace_id"),
                "evidence_url": f"/api/connected/runs/{id}/evidence/samples/{i}",
            }
        )
    for i, event in enumerate(ev.get("events", [])):
        if event.get("step"):
            facts.append(
                {
                    "kind": "observed",
                    "text": event["message"],
                    "service": event.get("service"),
                    "trace_id": event.get("request_id"),
                    "evidence_url": f"/api/connected/runs/{id}/evidence/events/{i}",
                }
            )
    for kind, records in r.get("telemetry_evidence", {}).items():
        for i, item in enumerate(records[:15]):
            label = (
                item.get("name") or f"Log severity {item.get('severity', 'unknown')}"
            )
            facts.append(
                {
                    "kind": "observed",
                    "text": f"Correlated {kind}: {label}.",
                    "service": item.get("service"),
                    "trace_id": item.get("trace_id"),
                    "evidence_url": f"/api/connected/runs/{id}/evidence/{kind}/{i}",
                }
            )
    return {
        "facts": facts[:185],
        "hypotheses": r.get("recommendations", []),
        "limits": [
            "Related timestamps alone do not establish causality.",
            "Source revision is application-reported, not independently attested.",
            "Uninstrumented internal operations remain unknown.",
        ],
    }


@router.get("/runs/{id}/evidence/{kind}/{index}")
def evidence_item(id: str, kind: str, index: int):
    from .api import run

    if (
        kind not in {"spans", "samples", "events", "traces", "metrics", "logs"}
        or index < 0
    ):
        raise HTTPException(404, "Evidence item not found")
    record = run(id)
    category = (
        "telemetry_evidence" if kind in {"traces", "metrics", "logs"} else "evidence"
    )
    values = record.get(category, {}).get(kind, [])
    if index >= len(values):
        raise HTTPException(404, "Evidence item not found")
    return values[index]
