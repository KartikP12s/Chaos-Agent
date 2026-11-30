"""Opt-in HTTP dependency sidecar. Fixed upstream; no arbitrary forwarding destination."""

import argparse
import json
import os
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from .hooks import FaultGate, InjectedFailure
from ..experiments.broker import outbound
from ..experiments.models import Target


def create_app(config):
    token = os.environ[config["token_env"]]
    gate = FaultGate(token, config["revision"], config["caller"], config["bindings"])
    upstream = config["upstream"].rstrip("/")
    # Validate locally configured destination using the existing outbound broker boundary.
    Target(
        name="upstream",
        url=upstream,
        authorized=True,
        allow_private=config.get("allow_private", False),
    )
    app = FastAPI()
    app.include_router(gate.router())
    app.state.gate = gate

    @app.api_route(
        "/{path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
    )
    async def forward(path: str, request: Request):
        route = "/" + path
        binding = next(
            (
                b
                for b in config["bindings"]
                if b["protocol"] == "http"
                and b["resource"] == route
                and request.method in b["operations"]
            ),
            None,
        )
        if not binding:
            return JSONResponse({"detail": "Route is not allowlisted"}, status_code=404)
        if request.url.query:
            return JSONResponse(
                {"detail": "Query parameters are not supported by this adapter"},
                status_code=422,
            )
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 128000:
                return Response(status_code=413)
        try:
            body = json.loads(raw) if raw else None
        except ValueError:
            return JSONResponse(
                {"detail": "Only JSON request bodies are supported"}, status_code=415
            )

        async def actual():
            return await outbound(
                Target(
                    name="upstream",
                    url=upstream + route,
                    method=request.method,
                    authorized=True,
                    allow_private=config.get("allow_private", False),
                    bearer_token=os.getenv(
                        config.get("upstream_token_env", "FAULTLINE_UNUSED_TOKEN"), ""
                    ),
                ),
                request.method,
                body,
                config.get("timeout_seconds", 5),
            )

        try:
            result = await gate.call(
                request.headers.get("X-Faultline-Run"),
                request.headers.get("X-Faultline-Request"),
                binding["target"],
                route,
                request.method,
                actual,
            )
            if result.get("json") is not None:
                return JSONResponse(result["json"], status_code=result["status"])
            return Response(
                result.get("body", ""),
                status_code=result["status"],
                media_type="text/plain",
            )
        except InjectedFailure as exc:
            code = (
                int(exc.code)
                if str(exc.code).isdigit() and 400 <= int(exc.code) <= 599
                else 503
            )
            return JSONResponse(
                {"detail": str(exc), "injected": True}, status_code=code
            )
        except TimeoutError:
            return JSONResponse({"detail": "Dependency timeout"}, status_code=504)
        except Exception:
            return JSONResponse({"detail": "Upstream request failed"}, status_code=502)

    return app


def main():
    import uvicorn

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", required=True)
    p.add_argument("--port", type=int, default=8096)
    args = p.parse_args()
    uvicorn.run(
        create_app(json.loads(Path(args.config).read_text())),
        host="127.0.0.1",
        port=args.port,
    )


if __name__ == "__main__":
    main()
