"""Repeat a local experiment in CI; exit 1 when acceptance fails, 2 on runner error."""

import argparse
import asyncio
import json
import os
from pathlib import Path

from .api import create_project, create_run, create_target, TASKS, get
from .models import Project, Experiment, Target


async def main(args):
    root = Path(args.project).resolve()
    config = json.loads((root / "faultline.json").read_text())
    files = {}
    for path in root.rglob("*"):
        name = path.relative_to(root).as_posix()
        if any(
            part in {".git", ".venv", "node_modules", "__pycache__"}
            or part.startswith(".env")
            for part in path.relative_to(root).parts
        ):
            continue
        if path.is_symlink():
            raise ValueError("Symlinks are not supported")
        if not path.is_file():
            continue
        if path.stat().st_size > 2_000_000:
            raise ValueError("Project file exceeds 2 MB")
        try:
            files[name] = path.read_text()
        except UnicodeDecodeError:
            continue
        if len(files) > 200 or sum(len(v.encode()) for v in files.values()) > 2_000_000:
            raise ValueError("Project exceeds import limits")
    project = create_project(
        Project(**config, files=files, install_dependencies=args.install_dependencies)
    )
    spec = json.loads(Path(args.experiment).read_text())
    spec["project_id"] = project["id"]
    if args.target:
        if not args.authorized:
            raise ValueError(
                "--target requires --authorized for an endpoint you may test"
            )
        name, url = args.target.split("=", 1)
        target = await create_target(
            Target(
                name=name,
                url=url,
                method=args.method,
                authorized=True,
                allow_private=args.allow_private,
                bearer_token=os.getenv("FAULTLINE_BACKEND_TOKEN", ""),
            )
        )
        spec.update(mode="connected", target_ids=[target["id"]])
    else:
        spec.update(mode="fixture", target_ids=[])
    run = await create_run(Experiment(**spec))
    await TASKS[run["id"]]
    result = get("runs", run["id"])
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2))
    print(
        json.dumps(
            {
                "run_id": run["id"],
                "status": result["status"],
                "passed": result.get("passed"),
                "summary": result.get("summary"),
                "output": str(output),
                "error": result.get("error"),
            }
        )
    )
    return 0 if result.get("passed") else 1 if result["status"] == "complete" else 2


def entry():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--experiment", required=True)
    parser.add_argument("--output", default="artifacts/experiment-result.json")
    parser.add_argument("--install-dependencies", action="store_true")
    parser.add_argument(
        "--target",
        help="Exact authorized backend: inventory=http://127.0.0.1:8091/api/products",
    )
    parser.add_argument(
        "--method", default="GET", choices=["GET", "POST", "PUT", "PATCH", "DELETE"]
    )
    parser.add_argument("--authorized", action="store_true")
    parser.add_argument("--allow-private", action="store_true")
    args = parser.parse_args()
    try:
        code = asyncio.run(main(args))
    except KeyboardInterrupt:
        code = 130
    except Exception as exc:
        print(f"Experiment failed: {exc}")
        code = 2
    raise SystemExit(code)


if __name__ == "__main__":
    entry()
