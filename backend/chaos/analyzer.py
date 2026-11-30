"""AST-derived facts; source text never becomes agent instructions."""

import ast
from pathlib import Path


def analyze(path: Path) -> dict:
    tree = ast.parse(path.read_text())
    endpoints, calls, findings = [], [], []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for decorator in node.decorator_list:
                if (
                    isinstance(decorator, ast.Call)
                    and isinstance(decorator.func, ast.Attribute)
                    and decorator.func.attr in {"get", "post"}
                ):
                    if decorator.args and isinstance(decorator.args[0], ast.Constant):
                        endpoints.append(
                            {
                                "method": decorator.func.attr.upper(),
                                "path": decorator.args[0].value,
                                "line": node.lineno,
                            }
                        )
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "asyncpg"
            and node.func.attr == "connect"
        ):
            bounded = any(k.arg == "timeout" for k in node.keywords)
            calls.append(
                {
                    "dependency": "PostgreSQL",
                    "driver": "asyncpg",
                    "line": node.lineno,
                    "explicit_timeout": bounded,
                }
            )
            if not bounded:
                findings.append(
                    {
                        "id": "DB-TIMEOUT-001",
                        "line": node.lineno,
                        "severity": "high",
                        "title": "No explicit connection deadline",
                        "file": "demo/app.py",
                    }
                )
    return {
        "entrypoint": "demo/app.py",
        "endpoints": endpoints,
        "dependencies": calls,
        "findings": findings,
    }
