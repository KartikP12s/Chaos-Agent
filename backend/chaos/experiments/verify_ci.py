"""Repeat a reviewed source change in isolated local fixture experiments; no cloud mutation."""

import argparse, asyncio, json
from pathlib import Path
from .models import Project, Experiment
from . import api, candidates


def project(folder):
    root = Path(folder)
    config = json.loads((root / "faultline.json").read_text())
    files = {}
    total = 0
    for p in root.rglob("*"):
        rel = p.relative_to(root)
        if any(
            v in {".git", ".venv", "node_modules", "__pycache__", "dist"}
            or v.startswith(".env")
            for v in rel.parts
        ):
            continue
        if p.is_symlink():
            raise ValueError("Symlinks are not supported")
        if not p.is_file():
            continue
        if p.stat().st_size > 2_000_000:
            raise ValueError("File too large")
        try:
            text = p.read_text()
        except UnicodeDecodeError:
            continue
        total += len(text.encode())
        if total > 2_000_000 or len(files) >= 200:
            raise ValueError("Project exceeds runner limits")
        files[rel.as_posix()] = text
    return Project(**config, files=files)


async def run(args):
    before = project(args.baseline)
    after = project(args.candidate)
    if (before.runtime, before.handler) != (after.runtime, after.handler):
        raise ValueError("Keep the runtime and handler contract unchanged")
    original = api.create_project(before)
    replacements = {
        k: after.files.get(k)
        for k in set(before.files) | set(after.files)
        if before.files.get(k) != after.files.get(k)
    }
    change = candidates.propose(
        candidates.Candidate(
            project_id=original["id"],
            expected_revision=original["revision"],
            replacements=replacements,
            rationale="CI source comparison",
        )
    )
    spec = json.loads(Path(args.experiment).read_text())
    spec.update(project_id=change["baseline"], mode="fixture", target_ids=[])
    job = await candidates.verify(
        candidates.Verification(
            candidate_id=change["id"],
            reviewed_revision=change["candidate_revision"],
            experiment=Experiment(**spec),
            repetitions=args.repetitions,
        )
    )
    await candidates.JOBS[job["id"]]
    result = candidates.result(job["id"])
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(result, indent=2))
    passed = result["status"] == "complete" and all(
        api.get("runs", p["after"])["passed"] for p in result["pairs"]
    )
    print(
        json.dumps(
            {
                "status": result["status"],
                "candidate_passed": passed,
                "improvement_verified": result["verified"],
                "output": args.output,
            }
        )
    )
    return 0 if passed and (not args.require_improvement or result["verified"]) else 1


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline", required=True)
    p.add_argument("--candidate", required=True)
    p.add_argument("--experiment", required=True)
    p.add_argument("--repetitions", type=int, choices=[1, 2, 3], default=2)
    p.add_argument("--require-improvement", action="store_true")
    p.add_argument("--output", default="artifacts/candidate-ci.json")
    args = p.parse_args()
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
