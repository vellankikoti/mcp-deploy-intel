from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from deploy_intel.adapters.sqlite import SQLiteAdapter
from deploy_intel.core.context import DeployContext
from deploy_intel.core.models import DeployStatus
from deploy_intel.tools.record_deploy import NEEDS, record_deploy


def _fake_workload() -> SimpleNamespace:
    meta = SimpleNamespace(uid="uid-abc", generation=1, labels={}, annotations={})
    container = SimpleNamespace(
        name="myapp",
        image="registry.example.com/myapp:v1.0.0",
        resources=SimpleNamespace(
            requests={"cpu": "100m", "memory": "128Mi"},
            limits={"memory": "256Mi"},
        ),
    )
    pod_spec = SimpleNamespace(containers=[container])
    template = SimpleNamespace(spec=pod_spec)
    spec = SimpleNamespace(replicas=2, template=template)
    status = SimpleNamespace(observed_generation=1, ready_replicas=2, available_replicas=2)
    return SimpleNamespace(metadata=meta, spec=spec, status=status)


async def _build_ctx(tmp_path: object) -> DeployContext:
    k8s = MagicMock()
    k8s.read_workload = AsyncMock(return_value=_fake_workload())
    core_stub = MagicMock()
    core_stub.list_namespaced_event = AsyncMock(return_value=SimpleNamespace(items=[]))
    k8s._core = core_stub

    adapter = SQLiteAdapter(tmp_path / "test.db")  # type: ignore[operator]
    await adapter.connect()

    return DeployContext(k8s=k8s, prom=MagicMock(), llm=MagicMock(), sqlite=adapter)


@pytest.mark.asyncio
async def test_record_deploy_inserts_row_and_returns_record(tmp_path: object) -> None:
    ctx = await _build_ctx(tmp_path)
    try:
        result = await record_deploy(
            ctx.guard(needs=NEEDS),
            namespace="prod",
            kind="Deployment",
            name="myapp",
            revision=1,
            image="registry.example.com/myapp:v1.0.0",
        )
        assert result.uid == "uid-abc"
        assert result.revision == 1
        assert result.image == "registry.example.com/myapp:v1.0.0"
        assert result.status == DeployStatus.IN_PROGRESS
        assert result.actor is None
        assert result.commit_sha is None
        assert result.ref.namespace == "prod"
        assert result.ref.name == "myapp"
        assert result.id >= 1
        assert isinstance(result.recorded_at, datetime)
    finally:
        await ctx.sqlite.close()


@pytest.mark.asyncio
async def test_record_deploy_stores_actor_and_commit_sha(tmp_path: object) -> None:
    ctx = await _build_ctx(tmp_path)
    try:
        result = await record_deploy(
            ctx.guard(needs=NEEDS),
            namespace="staging",
            kind="Deployment",
            name="api",
            revision=7,
            image="registry.example.com/api:v7.0.0",
            actor="koti",
            commit_sha="abc1234",
        )
        assert result.actor == "koti"
        assert result.commit_sha == "abc1234"
        assert result.revision == 7
        assert result.status == DeployStatus.IN_PROGRESS
    finally:
        await ctx.sqlite.close()


@pytest.mark.asyncio
async def test_record_deploy_pre_snapshot_is_populated(tmp_path: object) -> None:
    ctx = await _build_ctx(tmp_path)
    try:
        result = await record_deploy(
            ctx.guard(needs=NEEDS),
            namespace="prod",
            kind="Deployment",
            name="myapp",
            revision=3,
            image="registry.example.com/myapp:v3.0.0",
        )
        assert result.pre_snapshot_json is not None
        assert isinstance(result.pre_snapshot_json, dict)
        # The snapshot should contain ref information
        assert "uid" in result.pre_snapshot_json or "ref" in result.pre_snapshot_json
    finally:
        await ctx.sqlite.close()
