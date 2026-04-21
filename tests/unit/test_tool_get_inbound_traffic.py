from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from deploy_intel.core.context import DeployContext
from deploy_intel.core.models import Capability
from deploy_intel.tools.get_inbound_traffic import NEEDS, get_inbound_traffic


def _ctx_with_prom(rps_result: list, lat_result: list) -> DeployContext:
    prom = MagicMock()

    async def _query(promql: str):  # type: ignore[no-untyped-def]
        if "duration" in promql:
            return {"resultType": "vector", "result": lat_result}
        return {"resultType": "vector", "result": rps_result}

    prom.query = _query
    return DeployContext(k8s=MagicMock(), prom=prom, llm=MagicMock(), sqlite=MagicMock())


@pytest.mark.asyncio
async def test_get_inbound_two_callers_with_rps_and_latency() -> None:
    rps_result = [
        {
            "metric": {"source_namespace": "frontend", "source_workload": "web"},
            "value": [1_700_000_000, "12.5"],
        },
        {
            "metric": {"source_namespace": "jobs", "source_workload": "batch"},
            "value": [1_700_000_000, "3.0"],
        },
    ]
    lat_result = [
        {
            "metric": {"source_namespace": "frontend", "source_workload": "web"},
            "value": [1_700_000_000, "0.085"],
        },
    ]
    ctx = _ctx_with_prom(rps_result, lat_result).guard(needs=NEEDS)
    edges = await get_inbound_traffic(ctx, "prod", "Deployment", "api")
    assert len(edges) == 2
    by_name = {e.remote_name: e for e in edges}
    web_edge = by_name["web"]
    assert web_edge.rps == pytest.approx(12.5)
    assert web_edge.p95_latency_ms == pytest.approx(85.0)
    assert web_edge.direction == "inbound"
    assert web_edge.protocol == "http"
    batch_edge = by_name["batch"]
    assert batch_edge.rps == pytest.approx(3.0)
    assert batch_edge.p95_latency_ms is None


@pytest.mark.asyncio
async def test_get_inbound_no_upstream_returns_empty_list() -> None:
    ctx = _ctx_with_prom([], []).guard(needs=NEEDS)
    edges = await get_inbound_traffic(ctx, "prod", "Deployment", "api")
    assert edges == []


@pytest.mark.asyncio
async def test_get_inbound_missing_latency_metric_leaves_p95_none() -> None:
    rps_result = [
        {
            "metric": {"source_namespace": "ns-a", "source_workload": "svc-a"},
            "value": [1_700_000_000, "5.5"],
        },
    ]
    # lat_result intentionally has a different key — no match
    lat_result = [
        {
            "metric": {"source_namespace": "ns-b", "source_workload": "svc-b"},
            "value": [1_700_000_000, "0.05"],
        },
    ]
    ctx = _ctx_with_prom(rps_result, lat_result).guard(needs=NEEDS)
    edges = await get_inbound_traffic(ctx, "prod", "Deployment", "api")
    assert len(edges) == 1
    assert edges[0].p95_latency_ms is None
    assert edges[0].rps == pytest.approx(5.5)


def test_needs_is_k8s_and_prom() -> None:
    assert frozenset({Capability.K8S, Capability.PROM}) == NEEDS
