from __future__ import annotations

import json
import re
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path


@dataclass
class KindCluster:
    name: str
    kubeconfig: Path

    def delete(self) -> None:
        subprocess.run(["kind", "delete", "cluster", "--name", self.name], check=False)


def create_kind() -> KindCluster:
    name = f"di-golden-{uuid.uuid4().hex[:6]}"
    kubeconfig = Path(f"/tmp/kubeconfig-{name}")
    subprocess.run(
        ["kind", "create", "cluster", "--name", name, "--kubeconfig", str(kubeconfig)],
        check=True,
    )
    # Wait for the API server to be ready before returning
    _wait_for_api(kubeconfig)
    return KindCluster(name=name, kubeconfig=kubeconfig)


def _wait_for_api(kubeconfig: Path, timeout: int = 120) -> None:
    """Poll until kubectl can reach the API server."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = subprocess.run(
            ["kubectl", "--kubeconfig", str(kubeconfig), "cluster-info"],
            capture_output=True,
            text=True,
        )
        if r.returncode == 0 and "running" in r.stdout.lower():
            return
        time.sleep(3)
    raise RuntimeError(f"kind API server did not become ready within {timeout}s")


def apply_manifests(cluster: KindCluster, manifest: Path) -> None:
    subprocess.run(
        [
            "kubectl",
            "--kubeconfig",
            str(cluster.kubeconfig),
            "apply",
            "--validate=false",
            "-f",
            str(manifest),
        ],
        check=True,
    )
    # Poll briefly until the resource shows up in the API
    for _ in range(20):
        r = subprocess.run(
            ["kubectl", "--kubeconfig", str(cluster.kubeconfig), "get", "deploy,sts", "-A"],
            capture_output=True,
            text=True,
            check=False,
        )
        if "golden" in r.stdout:
            return
        time.sleep(0.5)


async def run_tool_against_cluster(cluster: KindCluster, tool_name: str, **kwargs) -> dict:  # type: ignore[type-arg]
    """Invoke a deploy-intel tool by name against the cluster, return its pydantic model as dict."""
    import os
    import tempfile

    os.environ["KUBECONFIG"] = str(cluster.kubeconfig)

    from deploy_intel.adapters.k8s import K8sAdapter, K8sConfig
    from deploy_intel.adapters.llm import LLMAdapter, LLMConfig
    from deploy_intel.adapters.prom import PromAdapter, PromConfig
    from deploy_intel.adapters.sqlite import SQLiteAdapter
    from deploy_intel.core.context import DeployContext

    k8s = K8sAdapter(K8sConfig(kubeconfig=str(cluster.kubeconfig)))
    await k8s.connect()
    db_path = tempfile.mkdtemp() + f"/{uuid.uuid4().hex}.db"
    sqlite = SQLiteAdapter(db_path)
    await sqlite.connect()
    ctx = DeployContext(
        k8s=k8s,
        prom=PromAdapter(PromConfig()),
        llm=LLMAdapter(LLMConfig(offline=True)),
        sqlite=sqlite,
    )
    try:
        if tool_name == "get_workload":
            from deploy_intel.tools.get_workload import NEEDS, get_workload

            result = await get_workload(ctx.guard(needs=NEEDS), **kwargs)
        elif tool_name == "list_workloads_in_namespace":
            from deploy_intel.tools.list_workloads_in_namespace import (
                NEEDS,
                list_workloads_in_namespace,
            )

            result = await list_workloads_in_namespace(ctx.guard(needs=NEEDS), **kwargs)
        else:
            raise ValueError(f"unknown tool: {tool_name}")
        return result.model_dump(mode="json")
    finally:
        await k8s.close()
        await sqlite.close()


def normalise(data: dict) -> dict:  # type: ignore[type-arg]
    """Replace UIDs, timestamps, and generations with placeholders for deterministic diff."""
    # Strip kubectl's last-applied-configuration annotation before JSON serialisation
    _strip_kubectl_annotation(data)

    s = json.dumps(data)
    # Replace UIDs (36-char uuids)
    s = re.sub(r'"uid":\s*"[a-f0-9-]{20,}"', '"uid": "<uid>"', s)
    # Replace ISO timestamps in last_seen
    s = re.sub(r'"last_seen":\s*"[^"]+"', '"last_seen": "<ts>"', s)
    # Normalise generation/observed_generation to 1
    s = re.sub(r'"generation":\s*\d+', '"generation": 1', s)
    s = re.sub(r'"observed_generation":\s*\d+', '"observed_generation": 1', s)
    # Normalise pause image tag
    s = re.sub(
        r'"image":\s*"registry\.k8s\.io/pause:[^"]+"',
        '"image": "registry.k8s.io/pause:3.9"',
        s,
    )
    # Normalise replica set names in event messages (strip pod-template-hash suffix)
    # e.g. "pause-two-79d4db58d9" -> "pause-two-<hash>"
    s = re.sub(
        r'(replica set \S+)-[a-f0-9]{7,10}( )',
        r'\1-<hash>\2',
        s,
    )
    return json.loads(s)


def _strip_kubectl_annotation(data: dict) -> None:  # type: ignore[type-arg]
    """Remove kubectl.kubernetes.io/last-applied-configuration from annotations in-place."""
    annotations = data.get("annotations")
    if isinstance(annotations, dict):
        annotations.pop("kubectl.kubernetes.io/last-applied-configuration", None)
    # Also handle nested rows (list_workloads_in_namespace)
    for row in data.get("rows", []):
        row_annotations = row.get("annotations")
        if isinstance(row_annotations, dict):
            row_annotations.pop("kubectl.kubernetes.io/last-applied-configuration", None)
