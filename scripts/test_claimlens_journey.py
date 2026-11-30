"""Exercise the independently imported ClaimLens replica via the generic journey/SQL adapters.
Requires the isolated validation stack on port 18030. Never targets the user's deployment.
"""

import argparse, asyncio, json, os, uuid
import httpx
from start_claimlens_validation import REVISION
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from chaos.connected.models import Plan
from chaos.connected.connector import execute
from chaos.connected.evidence import assess


async def main(server):
    os.environ["CLAIMLENS_TEST_TOKEN"] = "local-submitter-only"
    os.environ["CLAIMLENS_HOOK_TOKEN"] = "claimlens-local-test-hook-only"
    steps = [
        {"id": "me", "service": "api", "path": "/api/me"},
        {
            "id": "create",
            "service": "api",
            "method": "POST",
            "path": "/api/claims",
            "expected_status": 201,
            "encoding": "form",
            "captures": {"id": "id"},
        },
        {
            "id": "repeat",
            "service": "api",
            "method": "POST",
            "path": "/api/claims",
            "expected_status": 201,
            "encoding": "form",
        },
        {"id": "lookup", "service": "api", "path": "/api/claims/${create.id}"},
    ]
    bindings = {
        s["id"]: {
            "url": "http://127.0.0.1:18030" + s["path"],
            "method": s.get("method", "GET"),
            "allow_private": True,
            "token_env": "CLAIMLENS_TEST_TOKEN",
        }
        for s in steps
    }
    for key in ["create", "repeat"]:
        bindings[key].update(
            body={
                "fields": json.dumps(
                    {
                        "claim_number": "FAULTLINE-LOCAL",
                        "claimant_name": "Synthetic validation",
                        "claimed_amount": 42,
                        "claim_type": "equipment_damage",
                    }
                )
            },
            idempotency_key="${request_id}",
        )
    cfg = {
        "registration": {
            "inventory": {
                "name": "ClaimLens isolated validation",
                "environment": "local",
                "resources": [
                    {"id": "api", "name": "ClaimLens API"},
                    {"id": "db", "name": "ClaimLens PostgreSQL"},
                ],
                "links": [{"source": "api", "target": "db", "kind": "sql"}],
            },
            "workloads": [
                {
                    "id": "claim-journey",
                    "service": "api",
                    "path": "/api/me",
                    "revision": REVISION,
                    "steps": steps,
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
            "url": "http://127.0.0.1:18030/__faultline",
            "allow_private": True,
            "token_env": "CLAIMLENS_HOOK_TOKEN",
        },
        "workloads": {
            "claim-journey": {
                "url": "http://127.0.0.1:18030/api/me",
                "allow_private": True,
                "steps": bindings,
            }
        },
    }
    p = Plan(
        environment_id="claimlens-local",
        workload="claim-journey",
        target="db",
        requests_per_phase=1,
        max_latency_ms=5000,
        request_timeout_ms=10000,
        program={
            "title": "Claims reads fail",
            "protocol": "sql",
            "rules": [
                {
                    "resource": "claims",
                    "operation": "SELECT",
                    "actions": [
                        {
                            "type": "error",
                            "code": "P0001",
                            "message": "Claim read unavailable",
                        }
                    ],
                }
            ],
        },
        assertions=[
            {"path": "steps.create.id", "equals_path": "steps.repeat.id"},
            {"path": "steps.lookup.id", "equals_path": "steps.create.id"},
        ],
    )
    run_id, evidence, result = await record(server, cfg, p)
    out = Path("artifacts/claimlens-validation/journey.json")
    out.write_text(
        json.dumps(
            {
                "run_id": run_id,
                "environment_id": p.environment_id,
                "revision": REVISION,
                "assessment": result,
                "evidence": evidence.model_dump(),
            },
            indent=2,
        )
    )
    print(
        json.dumps(
            {
                "phases": result["phases"],
                "cleanup": evidence.cleanup,
                "fault_exercised": result["coverage"]["fault_exercised"],
                "error": evidence.error,
            },
            indent=2,
        )
    )
    assert (
        result["phases"]["baseline"]["passed"]
        and result["phases"]["recovery"]["passed"]
    )
    assert (
        result["phases"]["fault"]["failures"] == 1
        and result["coverage"]["fault_exercised"]
        and evidence.cleanup == "confirmed"
    )


async def record(server, cfg, p):
    run_id = uuid.uuid4().hex
    if not server:
        evidence = await execute({"id": run_id, "plan": p.model_dump()}, cfg)
        result = assess(p, evidence)
    else:
        from chaos.connected.models import Evidence

        async with httpx.AsyncClient(
            base_url=server, timeout=20, trust_env=False
        ) as client:

            async def post(path, **options):
                response = await client.post("/api/connected" + path, **options)
                response.raise_for_status()
                return response.json()

            registered = await post("/environments", json=cfg["registration"])
            p.environment_id = registered["environment"]["id"]
            agent = "/agent/" + p.environment_id
            headers = {"Authorization": "Bearer " + registered["connector_token"]}
            await post(agent + "/poll", headers=headers)
            review = await post("/plans", json=p.model_dump())
            started = await post(
                "/runs",
                json={
                    "plan_id": review["id"],
                    "reviewed_digest": review["digest"],
                    "environment_confirmation": registered["environment"]["inventory"][
                        "name"
                    ],
                },
            )
            job = (await post(agent + "/poll", headers=headers))["job"]
            run_id = started["id"]
            assert job["id"] == run_id
            evidence = await execute(job, cfg)
            finished = await post(
                f"{agent}/runs/{run_id}/evidence",
                headers=headers,
                json={"lease": job["lease"], "evidence": evidence.model_dump()},
            )
            evidence = Evidence(**finished["evidence"])
            result = finished["assessment"]
    return run_id, evidence, result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--server", help="Optional local Faultline API for a recorded canvas run"
    )
    asyncio.run(main(parser.parse_args().server))
