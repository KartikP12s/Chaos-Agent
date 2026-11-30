"""Opt-in synchronous SQLAlchemy adapter; compiled table metadata, never SQL text matching.

For sync engines executed outside the ASGI event loop. Unsupported/textual statements are
not injected. Install only in staging replicas. This raises an application-side exception;
it does not change server-side transaction state.
"""

import asyncio
import time
from contextvars import ContextVar

cohort = ContextVar("faultline_cohort", default=(None, None))


def install(app, engine, gate):
    from sqlalchemy import event

    if getattr(engine.dialect, "is_async", False):
        raise ValueError("Only synchronous SQLAlchemy engines are supported")
    if engine.dialect.driver == "psycopg":
        from psycopg.errors import QueryCanceled
        from sqlalchemy.exc import OperationalError

        def driver_error(code, message):
            if code == "57014":
                return OperationalError(None, None, QueryCanceled(message))
            return None

        gate.sql_exception_factory = driver_error
    app.include_router(gate.router())

    @app.middleware("http")
    async def context(request, call_next):
        token = cohort.set(
            (
                request.headers.get("X-Faultline-Run"),
                request.headers.get("X-Faultline-Request"),
            )
        )
        try:
            return await call_next(request)
        finally:
            cohort.reset(token)

    @event.listens_for(engine, "before_cursor_execute")
    def before(conn, cursor, statement, parameters, context, executemany):
        rid, qid = cohort.get()
        if not rid:
            return
        compiled = getattr(context, "compiled", None)
        expression = getattr(compiled, "statement", None)
        if expression is None:
            return
        operation = next(
            (
                name
                for flag, name in [
                    ("is_select", "SELECT"),
                    ("is_insert", "INSERT"),
                    ("is_update", "UPDATE"),
                    ("is_delete", "DELETE"),
                ]
                if getattr(expression, flag, False)
            ),
            None,
        )
        if not operation:
            return
        tables = []

        def visit(table):
            if getattr(table, "name", None):
                tables.append(table.name)
            for field in ("left", "right"):
                child = getattr(table, field, None)
                if child is not None:
                    visit(child)

        if operation == "SELECT":
            for table in expression.get_final_froms():
                visit(table)
        else:
            visit(expression.table)
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            raise RuntimeError(
                "Sync SQL adapter requires database work outside the ASGI event loop"
            )

        async def proceed():
            return None

        context._faultline_observations = []
        for b in gate.bindings:
            if (
                b["protocol"] == "sql"
                and b["resource"] in tables
                and operation in b["operations"]
            ):
                started = time.perf_counter()
                observations = []

                def capture(span):
                    span["source"] = {
                        "kind": "SQLAlchemy instrumentation",
                        "file": "sqlalchemy_adapter.py",
                    }
                    observations.append(span)

                asyncio.run(
                    gate.call(
                        rid,
                        qid,
                        b["target"],
                        b["resource"],
                        operation,
                        proceed,
                        on_span=capture,
                    )
                )
                if observations:
                    span = observations[0]
                    if span["outcome"] == "success":
                        span["outcome"] = "operation-pending"
                    context._faultline_observations.append((span, started))

    @event.listens_for(engine, "after_cursor_execute")
    def after(conn, cursor, statement, parameters, context, executemany):
        for span, started in getattr(context, "_faultline_observations", []):
            if span["outcome"] == "operation-pending":
                span["outcome"] = "success"
            span["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 3)

    @event.listens_for(engine, "handle_error")
    def failed(error_context):
        for span, started in getattr(
            error_context.execution_context, "_faultline_observations", []
        ):
            span.update(
                outcome="operation-error",
                error_type=type(error_context.original_exception).__name__,
                elapsed_ms=round((time.perf_counter() - started) * 1000, 3),
            )
