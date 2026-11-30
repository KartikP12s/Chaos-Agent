from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class Experiment(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    target: Literal["orbit-store"] = "orbit-store"
    fault: Literal["database_stall"] = "database_stall"
    duration_seconds: int = Field(default=15, ge=10, le=20)
    samples: int = Field(default=5, ge=3, le=8)
    hypothesis: str = "A stalled PostgreSQL connection causes requests to exceed the 1.2 second observation deadline."
    acceptance: str = "All patched fault requests return HTTP 503 within 600ms; healthy and recovered requests return HTTP 200."
    cleanup: str = "Reset the fixed local proxy and remove the verification container; proxy faults expire independently."
    max_duration_seconds: Literal[120] = 120


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approved: Literal[True]


class Diagnosis(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cause: str
    evidence: list[str]
    uncertainty: str
    strategy: Literal["bounded_database_timeout"]
