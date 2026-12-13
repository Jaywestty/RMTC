"""Data models for step files and run results."""

from __future__ import annotations

import enum
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, model_validator


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class StepType(str, enum.Enum):
    command = "command"
    service = "service"
    http_check = "http_check"
    manual = "manual"


class NetworkPolicy(str, enum.Enum):
    always = "always"
    installs_only = "installs-only"
    never = "never"


class RunAs(str, enum.Enum):
    nonroot = "nonroot"
    root = "root"


class StepSpec(BaseModel):
    """One step taken from a README."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    type: StepType
    run: str | None = None
    url: str | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    expect_status: int = Field(default=200, ge=100, le=599)
    timeout_seconds: int = Field(default=300, gt=0)
    env: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_per_type(self) -> StepSpec:
        if self.type in (StepType.command, StepType.service) and not self.run:
            raise ValueError(f"step '{self.id}' of type '{self.type.value}' needs 'run'")
        if self.type is StepType.service and self.port is None:
            raise ValueError(f"step '{self.id}' of type 'service' needs 'port'")
        if self.type is StepType.http_check and not self.url:
            raise ValueError(f"step '{self.id}' of type 'http_check' needs 'url'")
        return self


class StepFile(BaseModel):
    """A full step file: container settings plus the ordered steps."""

    model_config = ConfigDict(extra="forbid")

    image: str = "python:3.12-slim"
    workdir: str = "/workspace"
    env: dict[str, str] = Field(default_factory=dict)
    network: NetworkPolicy = NetworkPolicy.installs_only
    allow_host_network: bool = False
    run_as: RunAs = RunAs.nonroot
    steps: list[StepSpec] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids(self) -> StepFile:
        seen: set[str] = set()
        duplicates: set[str] = set()
        for step in self.steps:
            if step.id in seen:
                duplicates.add(step.id)
            seen.add(step.id)
        if duplicates:
            raise ValueError(f"duplicate step ids: {', '.join(sorted(duplicates))}")
        return self


class StepStatus(str, enum.Enum):
    passed = "passed"
    failed = "failed"
    not_verified = "not_verified"


class RunStatus(str, enum.Enum):
    passed = "passed"
    failed = "failed"
    partial = "partial"
    error = "error"

    @property
    def exit_code(self) -> int:
        return {
            RunStatus.passed: 0,
            RunStatus.failed: 1,
            RunStatus.partial: 2,
            RunStatus.error: 3,
        }[self]


class StepResult(BaseModel):
    id: str
    type: StepType
    status: StepStatus
    exit_code: int | None = None
    duration_seconds: float = 0.0
    detail: str = ""
    output_tail: str = ""


class RunResult(BaseModel):
    run_id: str
    status: RunStatus
    repo: str = ""
    image: str = ""
    network: NetworkPolicy | None = None
    started_at: str = Field(default_factory=utc_now_iso)
    duration_seconds: float = 0.0
    steps: list[StepResult] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None

    @property
    def exit_code(self) -> int:
        return self.status.exit_code


def summarize(steps: list[StepResult]) -> RunStatus:
    """Aggregate step results into the run status."""
    if any(step.status is StepStatus.failed for step in steps):
        return RunStatus.failed
    if any(step.status is StepStatus.not_verified for step in steps):
        return RunStatus.partial
    return RunStatus.passed
