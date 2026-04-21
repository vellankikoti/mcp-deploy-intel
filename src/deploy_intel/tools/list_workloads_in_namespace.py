# src/deploy_intel/tools/list_workloads_in_namespace.py
from __future__ import annotations

from pydantic import BaseModel

from deploy_intel.core.context import GuardedContext
from deploy_intel.core.models import Capability, WorkloadRef
from deploy_intel.core.tracing import tracer

NEEDS = frozenset({Capability.K8S})


class WorkloadInventoryRow(BaseModel):
    ref: WorkloadRef
    replicas_desired: int
    replicas_ready: int
    generation: int


class WorkloadInventory(BaseModel):
    namespace: str
    rows: list[WorkloadInventoryRow]


async def list_workloads_in_namespace(ctx: GuardedContext, namespace: str) -> WorkloadInventory:
    with tracer().start_as_current_span("tool.list_workloads_in_namespace") as span:
        span.set_attribute("tool.name", "list_workloads_in_namespace")
        span.set_attribute("namespace", namespace)

        targets = await ctx.k8s.list_targets(namespaces=[namespace], label_selector=None)
        rows: list[WorkloadInventoryRow] = []
        for t in targets:
            wl = await ctx.k8s.read_workload(t)
            spec = wl.spec
            status = wl.status
            rows.append(
                WorkloadInventoryRow(
                    ref=WorkloadRef(kind=t.kind, namespace=t.namespace, name=t.name),
                    replicas_desired=spec.replicas or 0,
                    replicas_ready=(getattr(status, "ready_replicas", 0) or 0),
                    generation=wl.metadata.generation or 0,
                )
            )
        span.set_attribute("status", "ok")
        return WorkloadInventory(namespace=namespace, rows=rows)
