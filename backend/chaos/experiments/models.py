import hashlib
import json
import re
from pathlib import PurePosixPath
from typing import Literal, Any
from pydantic import BaseModel, Field, field_validator, model_validator

MAX_PROJECT = 2_000_000


class Project(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    runtime: Literal["python", "node"] = "python"
    handler: str = Field(default="app.handler", max_length=160)
    files: dict[str, str]
    install_dependencies: bool = False

    @field_validator("handler")
    @classmethod
    def handler_name(cls, v):
        if not re.fullmatch(
            r"[A-Za-z0-9_/-]+(?:\.(?:mjs|cjs|js))?\.[A-Za-z_][A-Za-z0-9_]*", v
        ):
            raise ValueError(
                "Use module.export, for example app.handler or index.mjs.handler"
            )
        return v

    @field_validator("files")
    @classmethod
    def file_limits(cls, files):
        if (
            not files
            or len(files) > 200
            or sum(len(v.encode()) for v in files.values()) > MAX_PROJECT
        ):
            raise ValueError(
                "Projects must contain 1–200 text files, at most 2 MB total"
            )
        for name, source in files.items():
            p = PurePosixPath(name)
            if (
                not p.parts
                or name != str(p)
                or not name
                or p.is_absolute()
                or ".." in p.parts
                or "\\" in name
                or len(name) > 200
                or "\x00" in name
            ):
                raise ValueError("Unsafe project path")
            if any(
                part in {".git", ".venv", "node_modules"} or part.startswith(".env")
                for part in p.parts
            ):
                raise ValueError(
                    "Exclude credentials, .git, virtual environments and node_modules"
                )
            if (
                any(
                    part.startswith("__faultline")
                    or part in {"faultline_backend.py", "faultline_backend.cjs"}
                    for part in p.parts
                )
                or name in {"faultline_backend.py", "faultline_backend.cjs", "vendor"}
                or p.parts[0] == "vendor"
            ):
                raise ValueError("Reserved runner path")
        return files

    def revision(self):
        return hashlib.sha256(
            json.dumps(self.model_dump(), sort_keys=True).encode()
        ).hexdigest()


class Target(BaseModel):
    name: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,39}$")
    url: str = Field(max_length=2000)
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    allow_private: bool = False
    authorized: bool = False
    bearer_token: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def authority(self):
        if not self.authorized:
            raise ValueError("Confirm this endpoint is yours or authorized for testing")
        return self


class RequestSpec(BaseModel):
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    path: str = Field(default="/products", max_length=300, pattern=r"^/[^?#]*$")
    query: dict[str, str] = Field(default_factory=dict)
    headers: dict[str, str] = Field(default_factory=dict)
    body: Any = None

    @model_validator(mode="after")
    def limit(self):
        if len(json.dumps(self.model_dump())) > 16000:
            raise ValueError("Request must be below 16 KB")
        if any(
            k.lower() in {"authorization", "cookie", "proxy-authorization"}
            for k in self.headers
        ):
            raise ValueError(
                "Do not put credentials in saved request headers; use an ephemeral backend credential"
            )
        return self


class Fault(BaseModel):
    kind: Literal["none", "status", "latency", "timeout"] = "status"
    target: str = Field(default="inventory", max_length=40)
    status: int = Field(default=503, ge=400, le=599)
    latency_ms: int = Field(default=1200, ge=0, le=5000)
    every_n: int = Field(default=1, ge=1, le=20)


class Experiment(BaseModel):
    project_id: str
    request: RequestSpec = Field(default_factory=RequestSpec)
    mode: Literal["fixture", "connected"] = "fixture"
    target_ids: list[str] = Field(default_factory=list, max_length=3)
    fault: Fault = Field(default_factory=Fault)
    requests_per_phase: int = Field(default=1, ge=1, le=5)
    concurrency: int = Field(default=1, ge=1, le=3)
    timeout_ms: int = Field(default=5000, ge=500, le=15000)
    expected_status: int = Field(default=200, ge=100, le=599)
    max_latency_ms: int = Field(default=3000, ge=1, le=15000)
    expected_json_path: str = Field(default="", max_length=100)
    expected_json_value: Any = None
