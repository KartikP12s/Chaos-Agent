"""Runs the approved demo through the single local control plane."""

import argparse
import asyncio
import json
from pathlib import Path
import httpx


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--approve",
        action="store_true",
        help="Approve the fixed local demo and isolated patch replay",
    )
    parser.add_argument(
        "--repeat", type=int, default=1, choices=range(1, 11), metavar="1..10"
    )
    args = parser.parse_args()
    results = []
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8000", timeout=10, trust_env=False
    ) as client:
        for _ in range(args.repeat):
            response = await client.post("/api/runs")
            response.raise_for_status()
            run = response.json()
            print(json.dumps(run["spec"], indent=2))
            if not args.approve:
                print(
                    "Plan only. Pass --approve to execute. Start the API with make api first."
                )
                return
            response = await client.post(
                f"/api/runs/{run['id']}/approve", json={"approved": True}
            )
            response.raise_for_status()
            async with asyncio.timeout(150):
                while True:
                    response = await client.get(f"/api/runs/{run['id']}")
                    response.raise_for_status()
                    run = response.json()
                    if run["state"] in {
                        "verified",
                        "failed",
                        "stopped",
                        "interrupted",
                    } and run.get("finished_at"):
                        break
                    await asyncio.sleep(1)
            results.append(
                {
                    k: run.get(k)
                    for k in (
                        "id",
                        "state",
                        "verified",
                        "summary",
                        "created_at",
                        "finished_at",
                        "error",
                        "cleanup_errors",
                    )
                }
            )
            print(json.dumps(results[-1], indent=2))
    if args.repeat > 1:
        destination = (
            Path(__file__).resolve().parents[1] / "artifacts" / "repeatability.json"
        )
        destination.write_text(
            json.dumps(
                {
                    "scope": "Single trusted fixture; repeatability check, not a general benchmark",
                    "attempted": len(results),
                    "verified": sum(r["verified"] for r in results),
                    "runs": results,
                },
                indent=2,
            )
        )
    if not all(r["verified"] for r in results):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
