from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from deploy_intel.core.context import DeployContext
from deploy_intel.core.models import Capability
from deploy_intel.tools.get_metric_trend import NEEDS, _parse_window, get_metric_trend


def _ctx_with_prom(query_range_return: dict) -> DeployContext:
    prom = MagicMock()
    prom.query_range = AsyncMock(return_value=query_range_return)
    return DeployContext(k8s=MagicMock(), prom=prom, llm=MagicMock(), sqlite=MagicMock())


@pytest.mark.asyncio
async def test_get_metric_trend_happy_path_two_series() -> None:
    ts1 = 1_700_000_000.0
    ts2 = 1_700_000_060.0
    ts3 = 1_700_000_120.0
    data = {
        "resultType": "matrix",
        "result": [
            {"metric": {"job": "api"}, "values": [[ts1, "1.5"], [ts2, "2.0"]]},
            {"metric": {"job": "worker"}, "values": [[ts3, "0.7"]]},
        ],
    }
    ctx = _ctx_with_prom(data).guard(needs=NEEDS)
    series = await get_metric_trend(ctx, "up", window="1h")
    assert len(series.samples) == 3
    assert series.promql == "up"
    assert series.step_s == 15.0  # 3600/300=12, max(15, 12)=15
    for dt, val in series.samples:
        assert dt.tzinfo is not None


@pytest.mark.asyncio
async def test_get_metric_trend_rejects_invalid_window() -> None:
    ctx = _ctx_with_prom({}).guard(needs=NEEDS)
    with pytest.raises(ValueError, match="invalid window"):
        await get_metric_trend(ctx, "up", window="invalid")


@pytest.mark.asyncio
async def test_get_metric_trend_empty_result_returns_empty_samples() -> None:
    data = {"resultType": "matrix", "result": []}
    ctx = _ctx_with_prom(data).guard(needs=NEEDS)
    series = await get_metric_trend(ctx, "up{job='nonexistent'}", window="5m")
    assert series.samples == []
    assert series.promql == "up{job='nonexistent'}"


def test_needs_is_k8s_and_prom() -> None:
    assert NEEDS == frozenset({Capability.K8S, Capability.PROM})
