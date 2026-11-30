"""Prepare a pinned, separate local ClaimLens replica for Faultline validation."""

import copy
import difflib
import hashlib
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/KartikP12s/claimlens-ai-claims-processing.git"
REVISION = "7adcef8b346b46acba2bbdf73f833be7d2d8255f"
WORKSPACE = ROOT / "artifacts" / "claimlens-validation"


READ_QUERY = "            return [summary(c) for c in db.scalars(query)]"
RETRY_QUERY = """            from sqlalchemy.exc import OperationalError

            try:
                return [summary(c) for c in db.scalars(query)]
            except OperationalError as error:
                if getattr(error.orig, "sqlstate", None) != "57014":
                    raise
                db.rollback()
                return [summary(c) for c in db.scalars(query)]"""


def candidate_source(source):
    main = source / "backend" / "claimlens" / "main.py"
    original = main.read_text()
    if original.count(READ_QUERY) != 1:
        raise ValueError(
            "The ClaimLens read query no longer matches the reviewed source"
        )
    candidate = original.replace(READ_QUERY, RETRY_QUERY, 1)
    path = WORKSPACE / "candidate_main.py"
    path.write_text(candidate)
    (WORKSPACE / "candidate.diff").write_text(
        "".join(
            difflib.unified_diff(
                original.splitlines(keepends=True),
                candidate.splitlines(keepends=True),
                fromfile="a/backend/claimlens/main.py",
                tofile="b/backend/claimlens/main.py",
            )
        )
    )
    revision = hashlib.sha256(candidate.encode()).hexdigest()
    return path, revision


def main():
    source = WORKSPACE / "source"
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    if not source.exists():
        subprocess.run(
            ["git", "clone", "--no-checkout", REPOSITORY, str(source)], check=True
        )
        subprocess.run(
            ["git", "checkout", "--detach", REVISION], cwd=source, check=True
        )
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=source, text=True
    ).strip()
    dirty = subprocess.check_output(
        ["git", "status", "--porcelain"], cwd=source, text=True
    )
    if revision != REVISION or dirty:
        raise SystemExit(
            "Use a clean checkout at the pinned ClaimLens revision in the validation workspace."
        )

    config = yaml.safe_load((source / "compose.yaml").read_text())
    config["name"] = "faultline-claimlens-validation"
    config["services"].pop("web")
    # Keep the original API/worker + real database on a separate network.
    for service in config["services"].values():
        service.pop("ports", None)
        if "build" in service:
            service["build"] = str(source)
        service.setdefault("environment", {})["AWS_EC2_METADATA_DISABLED"] = "true"
        service.update(mem_limit="768m", cpus=1, pids_limit=128)
    api = config["services"]["api"]
    api["ports"] = ["127.0.0.1:18030:8030"]
    api["volumes"] += [
        f"{ROOT / 'backend' / 'chaos'}:/adapter/chaos:ro",
        f"{ROOT / 'examples' / 'claimlens-validation' / 'adapter.py'}:/adapter/adapter.py:ro",
    ]
    api["environment"].update(
        PYTHONPATH="/adapter",
        FAULTLINE_HOOK_TOKEN="claimlens-local-test-hook-only",
        CLAIMLENS_REVISION=REVISION,
        SUBMITTER_TOKEN="local-submitter-only",
    )
    api["command"] = ["uvicorn", "adapter:app", "--host", "0.0.0.0", "--port", "8030"]
    path, candidate_revision = candidate_source(source)
    candidate = copy.deepcopy(api)
    candidate["ports"] = ["127.0.0.1:18031:8030"]
    # ClaimLens seeds its demo users on startup. Wait for the original to finish first.
    candidate.setdefault("depends_on", {})["api"] = {"condition": "service_healthy"}
    candidate["environment"]["CLAIMLENS_REVISION"] = candidate_revision
    candidate["volumes"].append(
        f"{path}:/usr/local/lib/python3.12/site-packages/claimlens/main.py:ro"
    )
    config["services"]["candidate"] = candidate
    (WORKSPACE / "candidate_revision.txt").write_text(candidate_revision + "\n")
    compose = WORKSPACE / "compose.yaml"
    compose.write_text(yaml.safe_dump(config))
    subprocess.run(
        ["docker", "compose", "-f", str(compose), "up", "-d", "--build", "--wait"],
        check=True,
    )


if __name__ == "__main__":
    main()
