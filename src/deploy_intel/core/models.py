from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class Capability(StrEnum):
    K8S = "k8s"
    PROM = "prom"
    SQLITE = "sqlite"
    LLM = "llm"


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
