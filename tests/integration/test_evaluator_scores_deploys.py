from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest

from deploy_intel.adapters.k8s import K8sAdapter, K8sConfig
from deploy_intel.adapters.llm import LLMAdapter, LLMConfig
from deploy_intel.adapters.prom import PromAdapter, PromConfig
from deploy_intel.adapters.sqlite import SQLiteAdapter
from deploy_intel.core.context import DeployContext
from deploy_intel.core.models import Capability, DeploySource, DeployStatus
from deploy_intel.evaluator import run_evaluator
from deploy_intel.tools.record_deploy import NEEDS as RECORD_DEPLOY_NEEDS
from deploy_intel.tools.record_deploy import record_deploy
from tests.golden._runner import KindCluster, apply_manifests


@pytest.mark.integration
@pytest.mark.asyncio
async def test_evaluator_scores_success(kind_cluster: KindCluster, tmp_path: Path) -> None:
    """Apply a Deployment, record it, wait for the evaluation window, run the evaluator once,
    then assert the row's status is SUCCESS."""
    db_path = str(tmp_path / "test.db")
    k8s = K8sAdapter(K8sConfig(kubeconfig=str(kind_cluster.kubeconfig)))
    await k8s.connect()
    sqlite = SQLiteAdapter(db_path)
    await sqlite.connect()
    ctx = DeployContext(
        k8s=k8s,
        prom=PromAdapter(PromConfig()),  # no Prom URL → prom.available = False
        llm=LLMAdapter(LLMConfig(offline=True)),
        sqlite=sqlite,
    )

    # Apply the Deployment manifest
    manifest = Path("tests/golden/get_workload/single-container/input.yaml")
    apply_manifests(kind_cluster, manifest)

    # Wait up to 30s for the pods to become ready
    start = time.time()
    ready = False
    while time.time() - start < 30:
        r = await k8s._apps.list_namespaced_deployment(namespace="golden-gw-simple")  # type: ignore[union-attr]
        for deploy in r.items:
            if deploy.metadata.name == "pause-app":
                if (deploy.status.ready_replicas or 0) >= 1:
                    ready = True
                    break
        if ready:
            break
        await asyncio.sleep(2)

    # Record the deploy manually with window_s=3 so evaluation triggers quickly
    guarded = ctx.guard(needs=RECORD_DEPLOY_NEEDS)
    deploy_record = await record_deploy(
        guarded,
        "golden-gw-simple",
        "Deployment",
        "pause-app",
        revision=1,
        image="registry.k8s.io/pause:3.9",
        source=DeploySource.MANUAL,
    )
    assert deploy_record.id is not None

    # Back-date the recorded_at to be older than window_s=3 so evaluator picks it up
    past = "2000-01-01T00:00:00+00:00"
    await sqlite.execute(
        "UPDATE deploys SET recorded_at = ? WHERE id = ?",
        (past, deploy_record.id),
    )

    # Run evaluator with a short window (3s) and a short interval; shut it down after 2s
    shutdown = asyncio.Event()

    async def _stop_after():
        await asyncio.sleep(2)
        shutdown.set()

    stop_task = asyncio.create_task(_stop_after())
    try:
        await run_evaluator(ctx, window_s=3, interval_s=1.0, shutdown=shutdown)
    finally:
        stop_task.cancel()
        await k8s.close()
        await sqlite.close()

    # Re-open DB to inspect the row
    sqlite2 = SQLiteAdapter(db_path)
    await sqlite2.connect()
    try:
        rows = await sqlite2.fetchall(
            "SELECT * FROM deploys WHERE id = ?", (deploy_record.id,)
        )
        assert rows, "deploy row not found"
        row = rows[0]
        assert row["evaluated_at"] is not None, "evaluated_at should be set"
        assert row["status"] == DeployStatus.SUCCESS.value, (
            f"expected SUCCESS, got {row['status']}: {row['evaluation_notes']}"
        )
    finally:
        await sqlite2.close()
