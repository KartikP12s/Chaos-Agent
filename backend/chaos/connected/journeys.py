"""Bounded sequential user journeys. Captured response values stay inside the connector."""

import asyncio
import re
from urllib.parse import urlsplit, urlunsplit, quote
from .store import now


def substitute(value, context):
    if isinstance(value, str) and re.fullmatch(r"\$\{[\w.]+\}", value):
        key = value[2:-1]
        if key not in context:
            raise ValueError("Journey references an uncaptured value")
        return context[key]
    if isinstance(value, dict):
        return {k: substitute(v, context) for k, v in value.items()}
    if isinstance(value, list):
        return [substitute(v, context) for v in value]
    return value


async def run_journey(
    workload, binding, run_id, request_id, timeout, check_stop, events, phase
):
    from .connector import target, pick
    from ..experiments.broker import outbound

    local = binding.get("steps", {})
    if set(local) != {s.id for s in workload.steps}:
        raise ValueError("Local journey steps differ from the registered contract")
    # Validate every destination before making any request.
    for s in workload.steps:
        b = local[s.id]
        if urlsplit(b["url"]).path != s.path or b.get("method", "GET") != s.method:
            raise ValueError("Journey endpoint differs from its registered contract")
    context = {"run_id": run_id, "request_id": request_id}
    results = {}
    async with asyncio.timeout(timeout):
        for step in workload.steps:
            await check_stop()
            b = local[step.id]
            parsed = urlsplit(b["url"])

            def replace_path(match):
                key = match.group(1)
                if key not in context:
                    raise ValueError("Path references an uncaptured value")
                value = str(context[key])
                if value in {".", ".."}:
                    raise ValueError("Unsafe captured path segment")
                return quote(value, safe="")

            path = re.sub(r"\$\{([\w.]+)\}", replace_path, parsed.path)
            headers = {"X-Faultline-Run": run_id, "X-Faultline-Request": request_id}
            if b.get("idempotency_key"):
                headers["Idempotency-Key"] = str(
                    substitute(b["idempotency_key"], context)
                )
            response = await outbound(
                target({**b, "url": urlunsplit(parsed._replace(path=path))}),
                step.method,
                substitute(b.get("body"), context),
                timeout,
                extra_headers=headers,
                form=step.encoding == "form",
            )
            if len(events) < 90:
                events.append(
                    {
                        "phase": phase,
                        "timestamp": now(),
                        "message": f"Journey {step.id}: HTTP {response['status']}",
                        "service": step.service,
                        "request_id": request_id,
                        "step": step.id,
                        "expected_status": step.expected_status,
                        "status": response["status"],
                    }
                )
            if response["status"] != step.expected_status:
                return {
                    "status": response["status"] if response["status"] >= 400 else 502,
                    "json": {"steps": results, "failed_step": step.id},
                }
            results[step.id] = response.get("json")
            for name, path in step.captures.items():
                context[step.id + "." + name] = pick(response.get("json"), path)
    return {"status": 200, "json": {"steps": results, "completed": True}}
