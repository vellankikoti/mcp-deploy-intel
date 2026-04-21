from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from deploy_intel.adapters.sqlite import SQLiteAdapter
from deploy_intel.core.context import DeployContext
from deploy_intel.core.models import DeployStatus
from deploy_intel.tools.get_rollback_history import NEEDS, get_rollback_history


def _fake_workload() -> SimpleNamespace:
    meta = SimpleNamespace(uid="uid-rb", generation=1, labels={}, annotations={})
    container = SimpleNamespace(
        name="svc",
        image="registry.example.com/svc:v1.0.0",
        resources=SimpleNamespace(
            requests={"cpu": "50m", "memory": "64Mi"},
            limits={"memory": "128Mi"},
        ),
    )
    pod_spec = SimpleNamespace(containers=[container])
    template = SimpleNamespace(spec=pod_spec)
    spec = SimpleNamespace(replicas=1, template=template)
    status = SimpleNamespace(observed_generation=1, ready_replicas=1, available_replicas=1)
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


async def _insert_deploy(
    ctx: DeployContext,
    *,
    recorded_at: str,
    revision: int,
    image: str,
    status: str,
) -> None:
    await ctx.sqlite.execute(
        """
        INSERT INTO deploys
          (recorded_at, source, kind, namespace, name, uid, revision, image,
           status, payload_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            recorded_at,
            "manual",
            "Deployment",
            "prod",
            "svc",
            "uid-rb",
            revision,
            image,
            status,
            "{}",
        ),
    )


@pytest.mark.asyncio
async def test_get_rollback_history_empty(tmp_path: object) -> None:
    ctx = await _build_ctx(tmp_path)
    try:
        result = await get_rollback_history(
            ctx.guard(needs=NEEDS), namespace="prod", kind="Deployment", name="svc"
        )
        assert result == []
    finally:
        await ctx.sqlite.close()


@pytest.mark.asyncio
async def test_get_rollback_history_filters_to_rolled_back(tmp_path: object) -> None:
    ctx = await _build_ctx(tmp_path)
    try:
        # Insert mixed statuses
        await _insert_deploy(
            ctx,
            recorded_at="2026-04-01T00:00:00+00:00",
            revision=1,
            image="svc:v1",
            status="in_progress",
        )
        await _insert_deploy(
            ctx,
            recorded_at="2026-04-10T00:00:00+00:00",
            revision=2,
            image="svc:v2",
            status="rolled_back",
        )
        await _insert_deploy(
            ctx,
            recorded_at="2026-04-20T00:00:00+00:00",
            revision=3,
            image="svc:v3",
            status="rolled_back",
        )
        result = await get_rollback_history(
            ctx.guard(needs=NEEDS), namespace="prod", kind="Deployment", name="svc"
        )
        # Only rolled_back rows, most recent first
        assert len(result) == 2
        assert result[0].revision == 3
        assert result[1].revision == 2
        for rec in result:
            assert rec.status == DeployStatus.ROLLED_BACK
            assert isinstance(rec.recorded_at, datetime)
    finally:
        await ctx.sqlite.close()
