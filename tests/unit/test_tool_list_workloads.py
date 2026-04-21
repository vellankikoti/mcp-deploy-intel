# tests/unit/test_tool_list_workloads.py
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from deploy_intel.core.context import DeployContext
from deploy_intel.core.models import Target
from deploy_intel.tools.list_workloads_in_namespace import (
    NEEDS,
    list_workloads_in_namespace,
)


def _wl(replicas_desired: int, replicas_ready: int, generation: int = 1):
    return SimpleNamespace(
        spec=SimpleNamespace(replicas=replicas_desired),
        status=SimpleNamespace(ready_replicas=replicas_ready),
        metadata=SimpleNamespace(generation=generation),
    )


def _ctx(targets: list[Target], workloads: list[object]) -> DeployContext:
    k8s = MagicMock()
    k8s.list_targets = AsyncMock(return_value=targets)
    k8s.read_workload = AsyncMock(side_effect=workloads)
    return DeployContext(k8s=k8s, prom=MagicMock(), llm=MagicMock(), sqlite=MagicMock())


@pytest.mark.asyncio
async def test_empty_namespace_returns_empty_rows():
    ctx = _ctx(targets=[], workloads=[]).guard(needs=NEEDS)
    out = await list_workloads_in_namespace(ctx, "default")
    assert out.namespace == "default"
    assert out.rows == []


@pytest.mark.asyncio
async def test_one_deployment_one_statefulset_returns_two_rows():
    targets = [
        Target(kind="Deployment", namespace="d", name="api", uid="u-1"),
        Target(kind="StatefulSet", namespace="d", name="db", uid="u-2"),
    ]
    workloads = [_wl(3, 3, 1), _wl(2, 1, 5)]
    ctx = _ctx(targets, workloads).guard(needs=NEEDS)
    out = await list_workloads_in_namespace(ctx, "d")
    assert len(out.rows) == 2
    assert out.rows[0].ref.kind == "Deployment"
    assert out.rows[0].replicas_ready == 3
    assert out.rows[1].ref.kind == "StatefulSet"
    assert out.rows[1].generation == 5


@pytest.mark.asyncio
async def test_missing_replicas_defaults_to_zero():
    targets = [Target(kind="Deployment", namespace="d", name="x", uid="u")]
    workload = SimpleNamespace(
        spec=SimpleNamespace(replicas=None),
        status=SimpleNamespace(ready_replicas=None),
        metadata=SimpleNamespace(generation=None),
    )
    ctx = _ctx(targets, [workload]).guard(needs=NEEDS)
    out = await list_workloads_in_namespace(ctx, "d")
    assert out.rows[0].replicas_desired == 0
    assert out.rows[0].replicas_ready == 0
    assert out.rows[0].generation == 0
