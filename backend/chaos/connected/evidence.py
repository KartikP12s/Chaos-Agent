import math
from .models import Plan, Evidence


def assess(plan: Plan, evidence: Evidence):
    rows = []
    for sample in evidence.samples:
        checks = [
            {
                "name": f"HTTP {plan.expected_status}",
                "passed": sample.status == plan.expected_status and not sample.error,
            },
            {
                "name": f"Latency ≤ {plan.max_latency_ms} ms",
                "passed": sample.elapsed_ms <= plan.max_latency_ms,
            },
        ]
        for a in plan.assertions:
            if a.phase in {"all", sample.phase}:
                checks.append(
                    {
                        "name": f"{a.path} equals {a.equals_path or repr(a.equals)}",
                        "passed": a.path in sample.values
                        and (not a.equals_path or a.equals_path in sample.values)
                        and sample.values[a.path]
                        == (
                            sample.values.get(a.equals_path)
                            if a.equals_path
                            else a.equals
                        ),
                    }
                )
        rows.append(
            {
                **sample.model_dump(),
                "checks": checks,
                "passed": all(c["passed"] for c in checks),
            }
        )
    phases = {}
    for phase in ["baseline", "fault", "recovery"]:
        values = [r for r in rows if r["phase"] == phase]
        latencies = sorted(r["elapsed_ms"] for r in values)
        phases[phase] = {
            "requests": len(values),
            "failures": sum(not r["passed"] for r in values),
            "http_errors": sum(
                r["status"] is None or r["status"] >= 500 for r in values
            ),
            "p95_ms": latencies[max(0, math.ceil(len(latencies) * 0.95) - 1)]
            if latencies
            else None,
            "passed": len(values) == plan.requests_per_phase
            and all(r["passed"] for r in values),
        }
    injected = [s for s in evidence.spans if s.get("injected")]
    completed = all(p["requests"] == plan.requests_per_phase for p in phases.values())
    exercised = {s.get("rule") for s in injected if s.get("completed_fault")}
    expected = set(range(1, len(plan.program.rules) + 1)) if plan.program else set()
    fault_exercised = (
        expected <= exercised
        if plan.adapter == "application-hook"
        else any(e.get("provider_active") for e in evidence.events)
    )
    return {
        "samples": rows,
        "phases": phases,
        "injected_calls": len(injected),
        "passed": completed
        and all(p["passed"] for p in phases.values())
        and evidence.cleanup == "confirmed"
        and not evidence.stopped
        and not evidence.error
        and fault_exercised,
        "coverage": {
            "fault_exercised": fault_exercised,
            "rules_exercised": sorted(exercised),
            "rules_expected": sorted(expected),
            "business_assertions": len(plan.assertions),
            "instrumented_services": sorted(
                {s.get("service") for s in evidence.spans if s.get("service")}
            ),
            "note": "Only reported requests and instrumented operations were measured. Unobserved services remain unknown; small samples do not establish a production latency percentile.",
        },
    }


def recommendations(plan, inventory, evidence, assessment):
    findings = []

    def add(id, title, why, change, verify, tradeoff, links):
        findings.append(
            dict(
                id=id,
                title=title,
                evidence=why,
                proposal=change,
                verification=verify,
                tradeoff=tradeoff,
                references=links,
                status="hypothesis",
            )
        )

    affected = [s for s in evidence.spans if s.get("injected")]
    if affected and assessment["phases"]["fault"]["failures"]:
        resources = ", ".join(
            sorted({s.get("resource", "dependency") for s in affected})
        )
        codes = ", ".join(
            sorted({str(s.get("code") or s.get("outcome")) for s in affected})
        )
        add(
            "dependency-response",
            "Contain this dependency failure",
            f"{len(affected)} recorded injections at {resources} ({codes}); {assessment['phases']['fault']['failures']} fault-phase requests failed acceptance.",
            "Inspect the recorded call site. Add a bounded deadline and an explicit failure response; for read-only data, consider a freshness-limited fallback. Do not report a successful write that did not complete.",
            "Repeat this exact workload and fault. Check response semantics, recovery, and your business assertions.",
            "Fallback data can be stale; shorter deadlines can reject work that would eventually succeed.",
            [
                "https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/"
            ],
        )
    grouped = {}
    for s in evidence.spans:
        if s.get("request_id"):
            key = (
                s["request_id"],
                s.get("service"),
                s.get("resource"),
                s.get("operation"),
            )
            grouped[key] = grouped.get(key, 0) + 1
    if any(n > 1 for n in grouped.values()):
        add(
            "repeated-calls",
            "Investigate repeated calls before adding capacity",
            "At least one request recorded repeated operations on the same dependency. These may be retries or intended application work.",
            "Inspect source/trace evidence; if these are retries, bound attempts and use backoff with jitter. Verify write idempotency.",
            "Compare calls per request and business outcomes under the same fault after the change.",
            "Fewer retries may lower eventual success; longer backoff increases latency.",
            [
                "https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/"
            ],
        )
    for n in inventory.resources:
        if n.config.get("multi_az") is False or len(n.zones) == 1:
            add(
                "placement-" + n.id,
                "Review single-zone exposure: " + n.name,
                "Configured inventory reports one zone or multi_az=false; this experiment did not test zone loss.",
                "Evaluate placement across availability zones and sufficient surviving capacity; inspect database failover mode.",
                "Run a separate, supported zone/failover experiment in staging; measure reconnects and recovery time.",
                "Additional replicas and replication cost money. Zone redundancy does not establish regional disaster recovery.",
                [
                    "https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Concepts.MultiAZ.html"
                ],
            )
        if (
            n.config.get("rto_seconds") is not None
            or n.config.get("rpo_seconds") is not None
        ):
            add(
                "recovery-" + n.id,
                "Validate the recovery objective: " + n.name,
                "Recovery objectives are configured; no regional recovery measurement is attached.",
                "Compare backup/restore, pilot-light and warm-standby designs against the required recovery time and acceptable data loss.",
                "Rehearse restore/failover with isolated data; record recovery time and unrecovered writes.",
                "Cross-region replication adds cost, consistency choices and operating complexity.",
                [
                    "https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-options-in-the-cloud.html"
                ],
            )
    if not plan.assertions:
        add(
            "business-coverage",
            "Add a business correctness assertion",
            "This plan checks status and latency only.",
            "Add response assertions and application-side invariant checks for order uniqueness, inventory or checkout availability.",
            "Run baseline, fault and recovery with the same assertions. A 200 response alone is insufficient.",
            "Response assertions cannot prove database invariants unless the application exposes those observations.",
            [],
        )
    return findings[:20]


def compare(first, second):
    if first["comparison_key"] != second["comparison_key"]:
        raise ValueError(
            "Comparison requires the same workload ID, fault, timings and acceptance criteria"
        )
    if {r["id"] for r in first["inventory"]["resources"]} != {
        r["id"] for r in second["inventory"]["resources"]
    }:
        raise ValueError("Resource identity differs; these are not comparable systems")
    if first["status"] not in {"complete", "failed", "stopped"} or second[
        "status"
    ] not in {"complete", "failed", "stopped"}:
        raise ValueError("Both runs must be finished")
    rows = []
    for phase in ["baseline", "fault", "recovery"]:
        a = first["assessment"]["phases"][phase]
        b = second["assessment"]["phases"][phase]
        rows.append(
            {
                "phase": phase,
                "before": a,
                "after": b,
                "p95_delta_ms": round(b["p95_ms"] - a["p95_ms"], 2)
                if a["p95_ms"] is not None and b["p95_ms"] is not None
                else None,
            }
        )
    adequate = all(
        r["before"]["requests"]
        == r["after"]["requests"]
        == first["plan"]["requests_per_phase"]
        for r in rows
    )
    verified = (
        adequate
        and second["assessment"]["passed"]
        and not first["assessment"]["passed"]
        and first["assessment"]["coverage"]["fault_exercised"]
        and first["assessment"]["phases"]["baseline"]["passed"]
        and first["assessment"]["phases"]["recovery"]["passed"]
        and not first["assessment"]["phases"]["fault"]["passed"]
        and first["evidence"]["cleanup"] == "confirmed"
        and not first["evidence"].get("error")
        and not first["evidence"].get("stopped")
    )
    return {
        "before": first["id"],
        "after": second["id"],
        "phases": rows,
        "verified_for_this_experiment": verified,
        "source_revisions": [
            first["evidence"].get("observed_revision"),
            second["evidence"].get("observed_revision"),
        ],
        "limitations": "Comparison covers these recorded requests. It does not establish general resilience or isolate causality if other configuration/data changed.",
    }
