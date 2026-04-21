from __future__ import annotations

from deploy_intel.core.context import GuardedContext
from deploy_intel.core.models import Capability, DependencyEdge, WorkloadRef
from deploy_intel.core.tracing import tracer

NEEDS = frozenset({Capability.K8S, Capability.PROM})

_PROMQL_RPS = (
    "sum by (destination_namespace, destination_workload) ("
    'rate(http_requests_total{{source_namespace="{ns}",source_workload="{name}"}}[5m])'
    ")"
)
_PROMQL_P95 = (
    "histogram_quantile(0.95, sum by (destination_namespace, destination_workload, le) ("
    "rate(http_request_duration_seconds_bucket"
    '{{source_namespace="{ns}",source_workload="{name}"}}[5m])'
    "))"
)


async def get_outbound_traffic(
    ctx: GuardedContext, namespace: str, kind: str, name: str
) -> list[DependencyEdge]:
    with tracer().start_as_current_span("tool.get_outbound_traffic") as span:
        span.set_attribute("tool.name", "get_outbound_traffic")
        span.set_attribute("namespace", namespace)
        span.set_attribute("name", name)
        local = WorkloadRef(kind=kind, namespace=namespace, name=name)
        rps_data = await ctx.prom.query(_PROMQL_RPS.format(ns=namespace, name=name))
        lat_data = await ctx.prom.query(_PROMQL_P95.format(ns=namespace, name=name))
        edges: dict[tuple[str, str], DependencyEdge] = {}
        for s in rps_data.get("result") or []:
            m = s.get("metric") or {}
            key = (
                m.get("destination_namespace", "unknown"),
                m.get("destination_workload", "unknown"),
            )
            value = float(s["value"][1])
            edges[key] = DependencyEdge(
                direction="outbound",
                local_ref=local,
                remote_namespace=key[0] if key[0] != "unknown" else None,
                remote_name=key[1] if key[1] != "unknown" else None,
                protocol="http",
                rps=value,
            )
        for s in lat_data.get("result") or []:
            m = s.get("metric") or {}
            key = (
                m.get("destination_namespace", "unknown"),
                m.get("destination_workload", "unknown"),
            )
            if key in edges:
                edges[key].p95_latency_ms = float(s["value"][1]) * 1000
        return list(edges.values())
