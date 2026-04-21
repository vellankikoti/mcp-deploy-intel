from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from deploy_intel.core.context import DeployContext
from deploy_intel.core.models import Capability
from deploy_intel.tools.get_outbound_traffic import NEEDS, get_outbound_traffic


def _ctx_with_prom(rps_result: list, lat_result: list) -> DeployContext:
    prom = MagicMock()

    async def _query(promql: str):  # type: ignore[no-untyped-def]
        if "duration" in promql:
            return {"resultType": "vector", "result": lat_result}
        return {"resultType": "vector", "result": rps_result}

    prom.query = _query
    return DeployContext(k8s=MagicMock(), prom=prom, llm=MagicMock(), sqlite=MagicMock())


@pytest.mark.asyncio
async def test_get_outbound_two_callees_with_rps_and_latency() -> None:
    rps_result = [
        {
            "metric": {"destination_namespace": "data", "destination_workload": "postgres"},
            "value": [1_700_000_000, "8.0"],
        },
        {
            "metric": {"destination_namespace": "cache", "destination_workload": "redis"},
            "value": [1_700_000_000, "50.0"],
        },
    ]
    lat_result = [
        {
            "metric": {"destination_namespace": "data", "destination_workload": "postgres"},
            "value": [1_700_000_000, "0.02"],
        },
    ]
    ctx = _ctx_with_prom(rps_result, lat_result).guard(needs=NEEDS)
    edges = await get_outbound_traffic(ctx, "prod", "Deployment", "api")
    assert len(edges) == 2
    by_name = {e.remote_name: e for e in edges}
    pg_edge = by_name["postgres"]
    assert pg_edge.rps == pytest.approx(8.0)
    assert pg_edge.p95_latency_ms == pytest.approx(20.0)
    assert pg_edge.direction == "outbound"
    assert pg_edge.protocol == "http"
    redis_edge = by_name["redis"]
    assert redis_edge.rps == pytest.approx(50.0)
    assert redis_edge.p95_latency_ms is None


@pytest.mark.asyncio
async def test_get_outbound_no_callees_returns_empty_list() -> None:
    ctx = _ctx_with_prom([], []).guard(needs=NEEDS)
    edges = await get_outbound_traffic(ctx, "prod", "Deployment", "api")
    assert edges == []


@pytest.mark.asyncio
async def test_get_outbound_missing_latency_metric_leaves_p95_none() -> None:
    rps_result = [
        {
            "metric": {"destination_namespace": "ext", "destination_workload": "billing"},
            "value": [1_700_000_000, "2.2"],
        },
    ]
    # lat_result has a different key — no match
    lat_result = [
        {
            "metric": {"destination_namespace": "other", "destination_workload": "svc"},
            "value": [1_700_000_000, "0.01"],
        },
    ]
    ctx = _ctx_with_prom(rps_result, lat_result).guard(needs=NEEDS)
    edges = await get_outbound_traffic(ctx, "prod", "Deployment", "api")
    assert len(edges) == 1
    assert edges[0].p95_latency_ms is None
    assert edges[0].rps == pytest.approx(2.2)


def test_needs_is_k8s_and_prom() -> None:
    assert frozenset({Capability.K8S, Capability.PROM}) == NEEDS
