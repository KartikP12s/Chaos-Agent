"""Only this reviewed transform is supported; no model-generated code execution."""

import ast
import difflib
from pathlib import Path


def patch(source: Path, destination: Path) -> str:
    before = source.read_text()
    markers = [
        "await asyncpg.connect(os.environ['DATABASE_URL'])",
        'await asyncpg.connect(os.environ["DATABASE_URL"])',
    ]
    marker = next(
        (value for value in markers if before.count(value) == 1), "__unsupported__"
    )
    if before.count(marker) != 1 or before.count("    finally:") != 1:
        raise ValueError("Unsupported fixture: patch preconditions failed")
    after = before.replace(
        marker,
        "await asyncpg.connect(os.environ['DATABASE_URL'], timeout=0.25, command_timeout=0.25)",
    )
    after = after.replace(
        "    finally:",
        "    except (TimeoutError, OSError, asyncpg.PostgresConnectionError):\n        raise HTTPException(status_code=503, detail='Database temporarily unavailable')\n    finally:",
    )
    ast.parse(after)
    destination.write_text(after)
    return "".join(
        difflib.unified_diff(
            before.splitlines(True),
            after.splitlines(True),
            fromfile="a/demo/app.py",
            tofile="b/demo/app.py",
        )
    )
