from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from deploy_intel.core.context import DeployContext
from deploy_intel.core.models import Capability
from deploy_intel.tools.get_workload import NEEDS, get_workload


def _fake_workload():
    meta = SimpleNamespace(uid="u-1", generation=3, labels={"app": "api"}, annotations={})
    container = SimpleNamespace(
        name="api",
        image="registry.example.com/api:v2.3.1",
        resources=SimpleNamespace(
            requests={"cpu": "100m", "memory": "128Mi"},
            limits={"memory": "256Mi"},
        ),
    )
    pod_spec = SimpleNamespace(containers=[container])
    template = SimpleNamespace(spec=pod_spec)
    spec = SimpleNamespace(replicas=3, template=template)
    status = SimpleNamespace(observed_generation=3, ready_replicas=3, available_replicas=3)
    return SimpleNamespace(metadata=meta, spec=spec, status=status)


def _fake_event():
    return SimpleNamespace(
        type="Normal",
        reason="ScalingReplicaSet",
        message="Scaled up to 3",
        count=1,
        last_timestamp=datetime(2026, 4, 21, tzinfo=UTC),
    )


def _ctx():
    k8s = MagicMock()
    k8s.read_workload = AsyncMock(return_value=_fake_workload())
    core_stub = MagicMock()
    core_stub.list_namespaced_event = AsyncMock(return_value=SimpleNamespace(items=[_fake_event()]))
    k8s._core = core_stub
    return DeployContext(k8s=k8s, prom=MagicMock(), llm=MagicMock(), sqlite=MagicMock())


@pytest.mark.asyncio
async def test_get_workload_returns_snapshot_with_events():
    ctx = _ctx().guard(needs=NEEDS)
    snap = await get_workload(ctx, "prod", "Deployment", "api")
    assert snap.ref.namespace == "prod"
    assert snap.replicas_desired == 3
    assert snap.image == "registry.example.com/api:v2.3.1"
    assert snap.resources["api"]["requests"]["cpu"] == "100m"
    assert len(snap.recent_events) == 1
    assert snap.recent_events[0].reason == "ScalingReplicaSet"


@pytest.mark.asyncio
async def test_get_workload_rejects_unsupported_kind():
    ctx = _ctx().guard(needs=NEEDS)
    with pytest.raises(AssertionError, match="unsupported kind"):
        await get_workload(ctx, "prod", "Pod", "api")


@pytest.mark.asyncio
async def test_needs_is_only_k8s():
    assert frozenset({Capability.K8S}) == NEEDS
