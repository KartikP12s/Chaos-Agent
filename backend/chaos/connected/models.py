import hashlib
import json
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from ..behavior_program import Behavior


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Resource(Strict):
    id: str = Field(pattern=r"^[\w:./@-]{1,200}$")
    name: str = Field(min_length=1, max_length=160)
    kind: str = Field(default="service", max_length=80)
    provider: str = Field(default="Local", max_length=30)
    region: str | None = Field(default=None, max_length=100)
    zones: list[str] = Field(default_factory=list, max_length=20)
    revision: str | None = Field(default=None, max_length=160)
    source: str = Field(default="declared manifest", max_length=200)
    protocols: list[Literal["http", "sql", "cache", "queue", "storage"]] = Field(
        default_factory=list
    )
    config: dict[str, str | int | float | bool | None] = Field(default_factory=dict)

    @model_validator(mode="after")
    def public_config(self):
        allowed = {
            "replicas",
            "min_replicas",
            "max_replicas",
            "multi_az",
            "engine",
            "instance_type",
            "port",
            "namespace",
            "rto_seconds",
            "rpo_seconds",
            "autoscaling",
            "source_revision",
            "environment",
            "application",
            "observed_at",
        }
        if set(self.config) - allowed:
            raise ValueError(
                "Inventory config accepts only operational metadata; omit secrets and application settings"
            )
        if len(json.dumps(self.config)) > 4000:
            raise ValueError("Config metadata exceeds 4 KB")
        return self


class Link(Strict):
    source: str
    target: str
    kind: Literal[
        "http", "sql", "cache", "async", "replication", "deployment", "unknown"
    ] = "unknown"
    provenance: Literal["declared", "configured", "observed"] = "declared"


class Inventory(Strict):
    name: str = Field(min_length=1, max_length=100)
    environment: Literal["local", "staging", "production"] = "staging"
    resources: list[Resource] = Field(min_length=1, max_length=500)
    links: list[Link] = Field(default_factory=list, max_length=2000)
    captured_at: str | None = None
    warnings: list[str] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def graph(self):
        ids = {n.id for n in self.resources}
        if len(ids) != len(self.resources):
            raise ValueError("Resource IDs must be unique")
        if any(e.source not in ids or e.target not in ids for e in self.links):
            raise ValueError("Links must reference existing resources")
        # Real runtime graphs may have cycles; simulation DAG restrictions do not apply.
        return self


class JourneyStep(Strict):
    id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,39}$")
    service: str
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    path: str = Field(pattern=r"^/[^?#]*$", max_length=300)
    expected_status: int = Field(default=200, ge=100, le=599)
    captures: dict[str, str] = Field(default_factory=dict, max_length=20)
    encoding: Literal["json", "form"] = "json"


class Workload(Strict):
    id: str = Field(pattern=r"^[\w-]{1,80}$")
    service: str
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    path: str = Field(pattern=r"^/[^?#]*$", max_length=300)
    revision: str = Field(default="unreported", max_length=160)
    steps: list[JourneyStep] = Field(default_factory=list, max_length=10)


class Capability(Strict):
    adapter: Literal["application-hook", "aws-fis"] = "application-hook"
    target: str
    protocols: list[str] = Field(default_factory=list, max_length=10)
    resources: list[str] = Field(default_factory=list, max_length=100)
    operations: list[str] = Field(default_factory=list, max_length=20)
    actions: list[str] = Field(
        default_factory=lambda: ["error", "delay", "timeout"], max_length=10
    )
    template: str | None = Field(default=None, max_length=100)


class Registration(Strict):
    inventory: Inventory
    workloads: list[Workload] = Field(default_factory=list, max_length=30)
    capabilities: list[Capability] = Field(default_factory=list, max_length=100)
    allow_production: bool = False

    @model_validator(mode="after")
    def bindings(self):
        ids = {r.id for r in self.inventory.resources}
        if any(w.service not in ids for w in self.workloads) or any(
            c.target not in ids for c in self.capabilities
        ):
            raise ValueError("Execution bindings must reference the inventory")
        for w in self.workloads:
            if len({s.id for s in w.steps}) != len(w.steps) or any(
                s.service not in ids for s in w.steps
            ):
                raise ValueError(
                    "Journey step IDs must be unique and services must exist"
                )
        if len({w.id for w in self.workloads}) != len(self.workloads):
            raise ValueError("Workload IDs must be unique")
        return self


class Assertion(Strict):
    phase: Literal["all", "baseline", "fault", "recovery"] = "all"
    path: str = Field(pattern=r"^[\w.-]{1,120}$")
    equals: str | int | float | bool | None = None
    equals_path: str | None = Field(default=None, pattern=r"^[\w.-]{1,120}$")


class Plan(Strict):
    environment_id: str
    title: str = Field(default="Connected resilience experiment", max_length=160)
    workload: str
    target: str
    adapter: Literal["application-hook", "aws-fis"] = "application-hook"
    template: str | None = None
    program: Behavior | None = None
    requests_per_phase: int = Field(default=3, ge=1, le=20)
    interval_ms: int = Field(default=100, ge=0, le=2000)
    request_timeout_ms: int = Field(default=4000, ge=100, le=15000)
    fault_ttl_seconds: int = Field(default=30, ge=1, le=60)
    expected_status: int = Field(default=200, ge=100, le=599)
    max_latency_ms: int = Field(default=2000, ge=1, le=15000)
    assertions: list[Assertion] = Field(default_factory=list, max_length=12)
    stop_after_failures: int = Field(default=5, ge=1, le=20)
    baseline_required: bool = True

    def comparison_key(self):
        return fingerprint(self.model_dump(exclude={"environment_id", "title"}))


class Launch(Strict):
    plan_id: str
    reviewed_digest: str
    environment_confirmation: str


class Sample(Strict):
    phase: Literal["baseline", "fault", "recovery"]
    index: int = Field(ge=0, le=19)
    service: str
    timestamp: str
    status: int | None = Field(default=None, ge=100, le=599)
    elapsed_ms: float = Field(ge=0, le=300000)
    error: str | None = Field(default=None, max_length=300)
    values: dict[str, Any] = Field(default_factory=dict)
    trace_id: str | None = None


class Evidence(Strict):
    samples: list[Sample] = Field(default_factory=list, max_length=60)
    spans: list[dict] = Field(default_factory=list, max_length=2000)
    events: list[dict] = Field(default_factory=list, max_length=100)
    cleanup: Literal["confirmed", "unknown", "not-needed"] = "not-needed"
    stopped: bool = False
    error: str | None = Field(default=None, max_length=400)
    duration_ms: float = Field(default=0, ge=0)
    observed_revision: str = Field(default="unreported", max_length=160)

    @model_validator(mode="after")
    def bounded(self):
        if len(json.dumps(self.model_dump())) > 1_000_000:
            raise ValueError("Evidence exceeds 1 MB")
        return self
