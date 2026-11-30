"""Evidence-located static facts. Missing patterns are hypotheses, never runtime findings."""

import ast
import re


def inspect_sources(files):
    facts = []
    hypotheses = []
    dependencies = []
    families = {
        "asyncpg": "PostgreSQL client",
        "psycopg": "PostgreSQL client",
        "sqlalchemy": "SQL toolkit",
        "redis": "Redis client",
        "celery": "Job queue",
        "pika": "AMQP client",
        "tenacity": "Retry policy",
        "backoff": "Retry policy",
        "boto3": "AWS SDK",
    }
    for path, text in files.items():
        if path.endswith(".py"):
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            nodes = list(ast.walk(tree))
            aliases = {}
            for node in nodes:
                modules = []
                if isinstance(node, ast.Import):
                    for item in node.names:
                        aliases[item.asname or item.name] = item.name
                        modules.append(item.name)
                elif (
                    isinstance(node, ast.ImportFrom) and node.module and not node.level
                ):
                    modules.append(node.module)
                for module in modules:
                    root = module.split(".")[0]
                    if root in families:
                        dependencies.append(
                            {
                                "file": path,
                                "line": node.lineno,
                                "library": module,
                                "kind": families[root],
                            }
                        )
            for node in nodes:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for dec in node.decorator_list:
                        if (
                            isinstance(dec, ast.Call)
                            and isinstance(dec.func, ast.Attribute)
                            and dec.func.attr
                            in {"get", "post", "put", "delete", "patch"}
                            and dec.args
                            and isinstance(dec.args[0], ast.Constant)
                            and isinstance(dec.args[0].value, str)
                        ):
                            facts.append(
                                {
                                    "kind": "route",
                                    "file": path,
                                    "line": dec.lineno,
                                    "method": dec.func.attr.upper(),
                                    "path": dec.args[0].value,
                                    "confidence": "static declaration",
                                }
                            )
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                ):
                    module = aliases.get(node.func.value.id, node.func.value.id)
                    if (
                        module == "requests"
                        and node.func.attr
                        in {"get", "post", "put", "delete", "patch", "request"}
                        and not any(k.arg == "timeout" for k in node.keywords)
                    ):
                        hypotheses.append(
                            {
                                "title": "Outbound request has no explicit timeout",
                                "file": path,
                                "line": node.lineno,
                                "evidence": "A requests call has no timeout keyword at this call site.",
                                "test": "Inject a dependency delay and measure whether this journey exceeds its deadline.",
                                "limitation": "Wrapper policies, monkey patches and environment behavior are not resolved.",
                            }
                        )
        if path.endswith((".js", ".ts", ".tsx", ".jsx")):
            for match in re.finditer(
                r"\b(?:app|router)\.(get|post|put|delete|patch)\(\s*[\'\"]([^\'\"]+)[\'\"]",
                text,
            ):
                facts.append(
                    {
                        "kind": "route",
                        "file": path,
                        "line": text.count("\n", 0, match.start()) + 1,
                        "method": match[1].upper(),
                        "path": match[2],
                        "confidence": "text pattern; verify router mount prefix",
                    }
                )
    return {
        "facts": facts[:300],
        "hypotheses": hypotheses[:100],
        "dependencies": dependencies[:200],
        "limits": "Static evidence only. Dynamic routes, wrappers and deployed revisions require runtime verification.",
    }
