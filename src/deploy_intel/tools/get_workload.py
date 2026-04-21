from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from deploy_intel.core.context import GuardedContext
from deploy_intel.core.models import (
    Capability,
    K8sEvent,
    Target,
    WorkloadRef,
    WorkloadSnapshot,
)
from deploy_intel.core.tracing import tracer

NEEDS = frozenset({Capability.K8S})


async def get_workload(
    ctx: GuardedContext, namespace: str, kind: str, name: str
) -> WorkloadSnapshot:
    assert kind in ("Deployment", "StatefulSet"), f"unsupported kind: {kind}"
    with tracer().start_as_current_span("tool.get_workload") as span:
        span.set_attribute("tool.name", "get_workload")
        span.set_attribute("namespace", namespace)
        span.set_attribute("kind", kind)
        span.set_attribute("name", name)

        ref = WorkloadRef(kind=kind, namespace=namespace, name=name)

        wl = await ctx.k8s.read_workload(_target(ref))  # reuse prod-readiness's read_workload
        meta = wl.metadata
        spec = wl.spec
        status = wl.status

        first_container = spec.template.spec.containers[0]
        resources = _render_resources(spec.template.spec.containers)

        events = await _recent_events(ctx, meta.uid, namespace)

        span.set_attribute("status", "ok")
        return WorkloadSnapshot(
            ref=ref,
            uid=meta.uid,
            generation=meta.generation or 0,
            observed_generation=getattr(status, "observed_generation", 0) or 0,
            replicas_desired=spec.replicas or 0,
            replicas_ready=getattr(status, "ready_replicas", 0) or 0,
            replicas_available=getattr(status, "available_replicas", 0) or 0,
            image=first_container.image,
            resources=resources,
            labels=(meta.labels or {}),
            annotations=(meta.annotations or {}),
            recent_events=events,
        )


def _target(ref: WorkloadRef) -> Target:
    return Target(kind=ref.kind, namespace=ref.namespace, name=ref.name, uid="")


def _render_resources(containers: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for c in containers:
        r = getattr(c, "resources", None)
        out[c.name] = {
            "requests": getattr(r, "requests", None) or {},
            "limits": getattr(r, "limits", None) or {},
        }
    return out


async def _recent_events(ctx: GuardedContext, uid: str, namespace: str) -> list[K8sEvent]:
    core = ctx.k8s._core
    resp = await core.list_namespaced_event(  # type: ignore[union-attr]
        namespace=namespace, field_selector=f"involvedObject.uid={uid}", limit=20
    )
    out: list[K8sEvent] = []
    for e in resp.items[-20:]:
        out.append(
            K8sEvent(
                type=e.type or "Normal",
                reason=e.reason or "",
                message=e.message or "",
                count=e.count or 1,
                last_seen=(e.last_timestamp or datetime.now(UTC)),
            )
        )
    return out
