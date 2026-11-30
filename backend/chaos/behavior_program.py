"""Declarative call-behavior programs authored by the planner, never evaluated as host code."""

import math
import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Action(Strict):
    type: Literal["error", "delay", "timeout"] = "error"
    code: str | None = Field(default=None, max_length=80)
    message: str | None = Field(default=None, max_length=400)
    delay_ms: int = Field(default=0, ge=0, le=30000)


class Rule(Strict):
    resource: str | None = Field(default=None, max_length=160)
    operation: str = Field(default="*", max_length=30)
    caller: str | None = Field(default=None, max_length=80)
    after_calls: int = Field(default=0, ge=0, le=1000000)
    every_n: int = Field(default=1, ge=1, le=10000)
    actions: list[Action] = Field(
        default_factory=lambda: [Action()], min_length=1, max_length=4
    )


class Traffic(Strict):
    resource: str = Field(min_length=1, max_length=160)
    operation: str = Field(min_length=1, max_length=30)
    caller: str | None = Field(default=None, max_length=80)
    share: float = Field(default=1, gt=0, le=1)


class Behavior(Strict):
    title: str = Field(default="Custom call behavior", min_length=1, max_length=140)
    protocol: Literal["sql", "http", "cache", "queue", "storage"] = "sql"
    rules: list[Rule] = Field(
        default_factory=lambda: [Rule()], min_length=1, max_length=8
    )
    traffic: list[Traffic] = Field(default_factory=list, max_length=8)


PROTOCOL_FAMILIES = {
    "sql": {"database"},
    "http": {
        "compute",
        "container",
        "function",
        "gateway",
        "loadbalancer",
        "cdn",
        "identity",
        "security",
    },
    "cache": {"cache"},
    "queue": {"queue", "stream"},
    "storage": {"storage", "nosql"},
}
OPERATIONS = {
    "sql": {"SELECT", "INSERT", "UPDATE", "DELETE", "*"},
    "http": {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "*"},
    "cache": {"GET", "SET", "DELETE", "*"},
    "queue": {"SEND", "RECEIVE", "ACK", "*"},
    "storage": {"GET", "PUT", "DELETE", "LIST", "QUERY", "*"},
}
DEFAULT_OP = {
    "sql": "SELECT",
    "http": "GET",
    "cache": "GET",
    "queue": "RECEIVE",
    "storage": "GET",
}


def protocol_allowed(program, node, services):
    if program.protocol == "queue":
        return node.service in {
            "AWS:sqs",
            "Azure:servicebus",
            "GCP:pubsub",
            "GCP:tasks",
        }
    if program.protocol == "storage":
        return (
            node.service in {"AWS:s3", "Azure:blob", "GCP:storage"}
            or services[node.service]["family"] == "nosql"
        )
    if program.protocol == "sql":
        return node.service in {
            "AWS:rds",
            "AWS:aurora",
            "Azure:postgres",
            "Azure:sql",
            "GCP:sql",
            "GCP:alloydb",
        }
    return services[node.service]["family"] in PROTOCOL_FAMILIES[program.protocol]


def validate_program(program, target, nodes, edges, services):
    if not program or not protocol_allowed(program, nodes[target], services):
        raise ValueError("The service does not support this call protocol")
    operations = set(OPERATIONS[program.protocol])
    if program.protocol == "storage":
        operations.discard(
            "QUERY"
            if services[nodes[target].service]["family"] == "storage"
            else "LIST"
        )
    parents = {e.source for e in edges if e.target == target}
    for i, rule in enumerate(program.rules):
        if not rule.resource:
            raise ValueError("Choose a resource for every behavior rule")
        if rule.operation not in operations:
            raise ValueError("Operation does not match the selected protocol")
        if rule.caller is not None and rule.caller not in parents:
            raise ValueError("Caller must be directly connected to this service")
        if sum(a.type in {"error", "timeout"} for a in rule.actions) > 1:
            raise ValueError(
                "Combine delays with at most one terminal error/timeout per rule"
            )
        for a in rule.actions:
            if a.type in {"delay", "timeout"} and a.delay_ms <= 0:
                raise ValueError(
                    "Delay and timeout actions require a positive delay_ms"
                )
            if a.type == "error":
                if not a.code or not a.message:
                    raise ValueError("Specify the exact error code and message")
                if program.protocol == "sql" and (
                    not re.fullmatch(r"[A-Z0-9]{5}", a.code)
                    or a.code[:2] in {"00", "01", "02"}
                ):
                    raise ValueError(
                        "SQL errors need a five-character error SQLSTATE, not a success/warning class"
                    )
                if program.protocol == "http" and not re.fullmatch(
                    r"[45][0-9]{2}", a.code
                ):
                    raise ValueError("HTTP errors require a 4xx or 5xx response status")
        for other in program.rules[:i]:
            if (
                (
                    rule.resource == other.resource
                    or "*" in {rule.resource, other.resource}
                )
                and (
                    rule.operation == other.operation
                    or "*" in {rule.operation, other.operation}
                )
                and (
                    rule.caller == other.caller
                    or rule.caller is None
                    or other.caller is None
                )
            ):
                raise ValueError(
                    "Overlapping selectors need one combined rule; put delay and error actions together"
                )
    if not program.traffic:
        raise ValueError("Declare the workload that exercises this behavior")
    for i, profile in enumerate(program.traffic):
        if any(
            profile.resource == q.resource
            and profile.operation == q.operation
            and (
                profile.caller == q.caller or profile.caller is None or q.caller is None
            )
            for q in program.traffic[:i]
        ):
            raise ValueError("Combine duplicate workload profiles into one share")
        if profile.resource == "*":
            raise ValueError(
                "Workload resources must be concrete; wildcard selectors require an explicit example workload"
            )
        if profile.operation not in operations - {"*"}:
            raise ValueError("Workload operations must be concrete")
        if profile.caller is not None and profile.caller not in parents:
            raise ValueError("Workload caller is not connected")
    for caller in parents or {None}:
        if (
            sum(p.share for p in program.traffic if p.caller in {None, caller})
            > 1.000001
        ):
            raise ValueError("Workload shares must sum to at most 100% for each caller")


def matches(rule, event):
    return (
        (rule.resource in {"*", event.resource})
        and (rule.operation in {"*", event.operation})
        and (rule.caller is None or rule.caller == event.caller)
    )


def evaluate(program, incoming, counters, active, strength=1):
    """Count matching calls analytically, including nth-call gates, without per-request loops."""
    total = sum(incoming.values())
    failed = 0.0
    delay = 0.0
    traces = []
    by_caller = {}
    delay_by_caller = {}
    for caller, rate in incoming.items():
        caller_failed = 0.0
        caller_delay = 0.0
        for profile in program.traffic:
            if profile.caller is not None and caller != profile.caller:
                continue
            event = profile.model_copy(update={"caller": caller})
            volume = rate * profile.share
            for index, rule in enumerate(program.rules):
                if not matches(rule, event):
                    continue
                key = (index, caller, profile.resource, profile.operation)
                # Gate counters begin when injection becomes active, not during baseline.
                before = counters.get(key, 0.0)
                after = before + volume if active else before
                if active:
                    counters[key] = after

                # Continuous request mass preserves nth-call behavior at fractional modeled RPS.
                def qualifying(x):
                    return math.floor(x / rule.every_n) + max(
                        0.0, x % rule.every_n - (rule.every_n - 1)
                    )

                eligible = (
                    max(
                        0, qualifying(after) - qualifying(max(before, rule.after_calls))
                    )
                    if active and after > rule.after_calls
                    else 0
                )
                affected = min(volume, eligible) * strength
                terminal = next(
                    (a for a in rule.actions if a.type in {"error", "timeout"}), None
                )
                wait = sum(a.delay_ms for a in rule.actions)
                if terminal:
                    caller_failed += affected
                caller_delay += affected * wait
                if affected > 0:
                    traces.append(
                        {
                            "resource": profile.resource,
                            "operation": profile.operation,
                            "caller": caller,
                            "matched_calls": round(volume, 3),
                            "affected_calls": round(affected, 3),
                            "code": terminal.code if terminal else None,
                            "message": terminal.message if terminal else None,
                            "outcome": terminal.type if terminal else "delayed",
                            "delay_ms": wait,
                            "rule": index + 1,
                            "every_n": rule.every_n,
                            "after_calls": rule.after_calls,
                        }
                    )
        failed += caller_failed
        delay += caller_delay
        by_caller[caller] = min(1, caller_failed / max(rate, 1e-9))
        delay_by_caller[caller] = caller_delay / max(rate, 1e-9)
    return {
        "error": min(1, failed / max(total, 1e-9)),
        "delay_ms": delay / max(total, 1e-9),
        "by_caller": by_caller,
        "delay_by_caller": delay_by_caller,
        "traces": traces[:16],
        "affected_calls": round(failed, 3),
        "total_calls": round(total, 3),
    }


def schema_resources(files):
    """Read names from supplied CREATE TABLE statements; do not execute SQL or infer live state."""
    result = []
    for path, source in files.items():
        if not path.lower().endswith(".sql"):
            continue
        source = re.sub(r"/\*.*?\*/|--[^\n]*", "", source, flags=re.S)
        for match in re.finditer(
            r'\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?((?:"[^"\n]+"|[A-Za-z_][\w$]*)(?:\.(?:"[^"\n]+"|[A-Za-z_][\w$]*))?)',
            source,
            re.I,
        ):
            name = match[1].replace('"', "")
            if name not in [v["name"] for v in result]:
                result.append({"name": name, "source": path})
    return result[:100]
