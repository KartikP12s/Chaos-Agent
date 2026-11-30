"""Compare a scoped transient read fault in ClaimLens original and candidate replicas."""

import argparse
import asyncio
import json
import os
from pathlib import Path

import httpx
from start_claimlens_validation import REVISION, WORKSPACE
from test_claimlens_journey import record
from chaos.connected.models import Plan


def config(port, revision, variant):
    origin = f"http://127.0.0.1:{port}"
    step_ids = ["first", "second"]
    return {
        "registration": {
            "inventory": {
                "name": f"ClaimLens claim listing {variant}",
                "environment": "local",
                "resources": [
                    {"id": "api", "name": "ClaimLens API", "revision": revision},
                    {"id": "db", "name": "ClaimLens PostgreSQL"},
                ],
                "links": [{"source": "api", "target": "db", "kind": "sql"}],
            },
            "workloads": [
                {
                    "id": "list-claims-twice",
                    "service": "api",
                    "path": "/api/claims",
                    "revision": revision,
                    "steps": [
                        {"id": id, "service": "api", "path": "/api/claims"}
                        for id in step_ids
                    ],
                }
            ],
            "capabilities": [
                {
                    "target": "db",
                    "protocols": ["sql"],
                    "resources": ["claims"],
                    "operations": ["SELECT"],
                }
            ],
        },
        "hook": {
            "url": origin + "/__faultline",
            "allow_private": True,
            "token_env": "CLAIMLENS_HOOK_TOKEN",
        },
        "workloads": {
            "list-claims-twice": {
                "url": origin + "/api/claims",
                "allow_private": True,
                "steps": {
                    id: {
                        "url": origin + "/api/claims",
                        "allow_private": True,
                        "token_env": "CLAIMLENS_TEST_TOKEN",
                    }
                    for id in step_ids
                },
            }
        },
    }


async def compare(server):
    os.environ["CLAIMLENS_TEST_TOKEN"] = "local-submitter-only"
    os.environ["CLAIMLENS_HOOK_TOKEN"] = "claimlens-local-test-hook-only"
    ids = []
    for port, revision, variant in [
        (18030, REVISION, "original"),
        (
            18031,
            (WORKSPACE / "candidate_revision.txt").read_text().strip(),
            "candidate",
        ),
    ]:
        plan = Plan(
            environment_id="claimlens-local",
            workload="list-claims-twice",
            target="db",
            requests_per_phase=2,
            max_latency_ms=4000,
            request_timeout_ms=6000,
            program={
                "title": "Every second SELECT is cancelled",
                "protocol": "sql",
                "rules": [
                    {
                        "resource": "claims",
                        "operation": "SELECT",
                        "every_n": 2,
                        "actions": [
                            {
                                "type": "error",
                                "code": "57014",
                                "message": "Transient query cancellation",
                            }
                        ],
                    }
                ],
            },
            assertions=[
                {"path": "steps.first.0.id", "equals_path": "steps.second.0.id"}
            ],
        )
        run_id, evidence, result = await record(
            server, config(port, revision, variant), plan
        )
        ids.append(run_id)
        print(
            json.dumps(
                {
                    "variant": variant,
                    "run_id": run_id,
                    "fault": result["phases"]["fault"],
                    "cleanup": evidence.cleanup,
                }
            ),
            flush=True,
        )
    async with httpx.AsyncClient(
        base_url=server, timeout=10, trust_env=False
    ) as client:
        response = await client.get(
            "/api/connected/compare", params={"before": ids[0], "after": ids[1]}
        )
        response.raise_for_status()
        result = response.json()
    (WORKSPACE / "comparison.json").write_text(json.dumps(result, indent=2))
    assert result["verified_for_this_experiment"], (
        "ClaimLens candidate did not meet the matched experiment"
    )
    print("Verified improvement for the recorded ClaimLens workload.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", default="http://127.0.0.1:8000")
    asyncio.run(compare(parser.parse_args().server))
