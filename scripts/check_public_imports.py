"""Check pinned public repository imports and local replay without deploying them."""

import argparse
import json
from pathlib import Path

import httpx

# Repository, revision, profile, modeled service under test, and expected route (if any).
SAMPLES = (
    (
        "aws-samples/aws-step-functions-waitable-pattern",
        "d8418b0e6f906c0bad43b935faf45b8e92128869",
        "aws:template.yaml",
        "AWS:stepfunctions",
        ("AWS:stepfunctions", "AWS:dynamodb"),
    ),
    (
        "KartikP12s/claimlens-ai-claims-processing",
        "7adcef8b346b46acba2bbdf73f833be7d2d8255f",
        "aws:deploy/template.yaml",
        "AWS:textract",
        ("AWS:lambda", "AWS:textract"),
    ),
    (
        "Azure-Samples/todo-nodejs-mongo",
        "16695b06631a166eb5dc90ea2f0d52b917578013",
        "bicep:infra/main.bicep",
        "Azure:appservice",
        None,
    ),
    (
        "GoogleCloudPlatform/terraform-google-cloud-run",
        "4af0fec6b0115f23a7b87fb79e891331112be24a",
        "terraform:.",
        "GCP:run",
        None,
    ),
    (
        "GoogleCloudPlatform/cloud-alerting-notification-forwarding",
        "6de548a0ae3ba23a6c7a9b545372e319889f2466",
        "terraform:environments/main",
        "GCP:run",
        ("GCP:pubsub", "GCP:run"),
    ),
)


def check(client, sample):
    repository, ref, profile_id, service_id, expected_route = sample
    response = client.post(
        "/api/projects/github",
        json={"url": f"https://github.com/{repository}", "ref": ref},
    )
    if response.is_error:
        raise RuntimeError(
            f"{repository}: import HTTP {response.status_code}: {response.json().get('detail')}"
        )
    project = response.json()
    profiles = {profile["id"]: profile for profile in project["profiles"]}
    profile = profiles[profile_id]
    modeled = {
        i: node
        for i, node in enumerate(profile["services"])
        if node["service"] and not node.get("review_only")
    }
    target = next(i for i, node in modeled.items() if node["service"] == service_id)
    edges = [(a, b) for a, b in profile["edges"] if a in modeled and b in modeled]
    routes = {(modeled[a]["service"], modeled[b]["service"]) for a, b in edges}
    if expected_route and expected_route not in routes:
        raise RuntimeError(f"{repository}: missing route {expected_route}")
    if profile_id.startswith("bicep:") and (
        "Azure:cosmos" not in {n["service"] for n in modeled.values()}
        or not profile["relationships"]
        or edges
    ):
        raise RuntimeError(
            f"{repository}: expected Azure App Service/Cosmos declarations and configuration-only links"
        )

    response = client.post(
        "/api/cloud/simulate",
        json={
            "nodes": [
                {"id": f"n{i}", "service": node["service"], "label": node["label"]}
                for i, node in modeled.items()
            ],
            "edges": [{"source": f"n{a}", "target": f"n{b}"} for a, b in edges],
            "target": f"n{target}",
            "fault": "latency",
            "duration": 10,
        },
    )
    response.raise_for_status()
    frames = response.json()["frames"]
    readings = [
        next(node for node in frame["nodes"] if node["id"] == f"n{target}")
        for frame in frames
    ]
    if not (
        readings[0]["phase"] == "baseline"
        and readings[3]["phase"] == "injection"
        and readings[3]["latency"] > readings[0]["latency"]
        and readings[-1]["phase"] == "recovery"
        and readings[-1]["latency"] < readings[3]["latency"]
    ):
        raise RuntimeError(
            f"{repository}: target did not exhibit the expected latency and recovery"
        )

    print(
        f"{repository} | {profile_id} | {len(modeled)} modeled nodes | {len(edges)} routes | latency and recovery passed"
    )
    return project


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", default="http://127.0.0.1:8000")
    parser.add_argument(
        "--save-claimlens",
        action="store_true",
        help="Keep the scanned ClaimLens graph for its browser test",
    )
    args = parser.parse_args()
    with httpx.Client(base_url=args.server, timeout=75, trust_env=False) as client:
        for sample in SAMPLES:
            project = check(client, sample)
            if args.save_claimlens and sample[0].startswith("KartikP12s/"):
                path = (
                    Path(__file__).resolve().parents[1]
                    / "artifacts/claimlens-import/discovery.json"
                )
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(project) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
