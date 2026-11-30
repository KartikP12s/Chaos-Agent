"""Human-readable reports, generated exclusively from recorded evidence."""


def markdown(run: dict) -> str:
    lines = [
        f"# CHAOS investigation {run['id']}",
        "",
        f"Outcome: **{run['state']}**",
        f"Reasoning mode: **{run['mode']}**",
        "",
        "## Experiment",
        run["spec"]["hypothesis"],
        "",
        run["spec"]["acceptance"],
        "",
        "## Measurements",
        "| Phase | Requests | p95 latency (ms) | HTTP 200 rate | Observer timeouts |",
        "|---|---:|---:|---:|---:|",
    ]
    for phase, stats in run["summary"].items():
        lines.append(
            f"| {phase} | {stats['requests']} | {stats['p95_ms']} | {stats['success_rate']}% | {stats['timeouts']} |"
        )
    lines += [
        "",
        "The faulted observer deadline is 1.2 seconds. Timeout measurements are censored: they do not measure when the original request would finish. A bounded 503 is controlled failure, not availability.",
        "",
        "## Diagnosis",
    ]
    if run.get("diagnosis"):
        lines += [run["diagnosis"]["cause"], "", "Evidence:"]
        lines += [f"- {entry}" for entry in run["diagnosis"]["evidence"]]
        lines += ["", run["diagnosis"]["uncertainty"]]
    else:
        lines += ["No diagnosis completed."]
    if run.get("patch"):
        lines += [
            "",
            "## Candidate patch",
            "```diff",
            run["patch"],
            "```",
            "",
            "Candidate test output: `tests.txt`. Raw samples: `<phase>.json`. Container output: `containers.log`.",
        ]
    if run.get("error"):
        lines += ["", "## Execution error", run["error"]]
    lines += [
        "",
        "## Cleanup",
        *(
            run.get("cleanup_errors")
            or ["Proxy reset completed; verification container removed."]
        ),
        "",
        "## Scope and remaining risks",
        "One trusted fixture and one connection-stall fault. Five sequential samples per phase; not a load test or general reliability benchmark. No production targets, arbitrary repository execution, generalized patch generation, or durability guarantees for agent-host crashes. Originals remain unchanged.",
        "",
    ]
    return "\n".join(lines)
