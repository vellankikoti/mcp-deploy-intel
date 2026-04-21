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
from deploy_intel.watcher import run_watcher
from tests.golden._runner import KindCluster, apply_manifests


@pytest.mark.integration
@pytest.mark.asyncio
async def test_watcher_captures_deploy(kind_cluster: KindCluster, tmp_path: Path) -> None:
    db_path = str(tmp_path / "test.db")
    k8s = K8sAdapter(K8sConfig(kubeconfig=str(kind_cluster.kubeconfig)))
    await k8s.connect()
    sqlite = SQLiteAdapter(db_path)
    await sqlite.connect()
    ctx = DeployContext(
        k8s=k8s,
        prom=PromAdapter(PromConfig()),
        llm=LLMAdapter(LLMConfig(offline=True)),
        sqlite=sqlite,
    )
    shutdown = asyncio.Event()
    task = asyncio.create_task(run_watcher(ctx, None, shutdown))
    try:
        # Apply manifest
        manifest = Path("tests/golden/get_workload/single-container/input.yaml")
        apply_manifests(kind_cluster, manifest)
        # Wait up to 30s for a row
        start = time.time()
        while time.time() - start < 30:
            rows = await sqlite.fetchall(
                "SELECT * FROM deploys WHERE namespace = 'golden-gw-simple'"
            )
            if rows:
                assert rows[0]["name"] == "pause-app"
                return
            await asyncio.sleep(1)
        raise AssertionError("No row captured within 30s")
    finally:
        shutdown.set()
        try:
            await asyncio.wait_for(task, timeout=5)
        except TimeoutError:
            task.cancel()
        await k8s.close()
        await sqlite.close()
