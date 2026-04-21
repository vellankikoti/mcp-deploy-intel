from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Capability(StrEnum):
    K8S = "k8s"
    PROM = "prom"
    SQLITE = "sqlite"
    LLM = "llm"


class DeploySource(StrEnum):
    MANUAL = "manual"
    WATCH = "watch"


class DeployStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    SUCCESS = "success"
    DEGRADED = "degraded"
    ROLLED_BACK = "rolled_back"
    UNKNOWN = "unknown"


class WorkloadRef(BaseModel):
    model_config = ConfigDict(frozen=True)
    kind: Literal["Deployment", "StatefulSet"]
    namespace: str
    name: str


class K8sEvent(BaseModel):
    type: Literal["Normal", "Warning"]
    reason: str
    message: str
    count: int
    last_seen: datetime


class WorkloadSnapshot(BaseModel):
    ref: WorkloadRef
    uid: str
    generation: int
    observed_generation: int
    replicas_desired: int
    replicas_ready: int
    replicas_available: int
    image: str
    resources: dict[str, Any]
    labels: dict[str, str]
    annotations: dict[str, str]
    recent_events: list[K8sEvent]


class Target(BaseModel):
    model_config = ConfigDict(frozen=True)
    kind: Literal["Deployment", "StatefulSet"]
    namespace: str
    name: str
    uid: str


class TimeSeries(BaseModel):
    promql: str
    start: datetime
    end: datetime
    step_s: float
    samples: list[tuple[datetime, float]]


class DependencyEdge(BaseModel):
    direction: Literal["inbound", "outbound"]
    local_ref: WorkloadRef
    remote_namespace: str | None = None
    remote_name: str | None = None
    protocol: Literal["http", "grpc", "tcp", "unknown"] = "unknown"
    p95_latency_ms: float | None = None
    rps: float | None = None


class DeployRecord(BaseModel):
    id: int
    recorded_at: datetime
    source: DeploySource
    ref: WorkloadRef
    uid: str
    revision: int
    image: str
    commit_sha: str | None = None
    actor: str | None = None
    status: DeployStatus
    evaluated_at: datetime | None = None
    evaluation_notes: str | None = None
    pre_snapshot_json: dict[str, Any] | None = None
    post_snapshot_json: dict[str, Any] | None = None
    prom_error_rate_before: float | None = None
    prom_error_rate_after: float | None = None


class RiskBrief(BaseModel):
    ref: WorkloadRef
    target_image: str
    overall_risk: Literal["low", "medium", "high", "blocker", "unknown"]
    reasons: list[str] = Field(default_factory=list)
    dependency_risks: list[str] = Field(default_factory=list)
    historical_signals: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    evidence: dict[str, Any] = Field(default_factory=dict)
