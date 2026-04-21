from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.golden._runner import KindCluster, apply_manifests


@pytest.mark.integration
def test_cli_get_workload_against_kind(kind_cluster: KindCluster, tmp_path: Path) -> None:
    manifest = Path("tests/golden/get_workload/single-container/input.yaml")
    apply_manifests(kind_cluster, manifest)

    env = {
        **os.environ,
        "KUBECONFIG": str(kind_cluster.kubeconfig),
        "DEPLOY_INTEL_OFFLINE": "1",
    }
    # apply_manifests already polls until the deployment resource is visible in the API;
    # we do NOT wait for pod readiness here — replicas_desired comes from spec, not status.
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "deploy_intel.cli",
            "get-workload",
            "golden-gw-simple/Deployment/pause-app",
            "--kubeconfig",
            str(kind_cluster.kubeconfig),
            "--format",
            "json",
        ],
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"stdout={result.stdout}\nstderr={result.stderr}"
    data = json.loads(result.stdout)
    assert data["ref"]["name"] == "pause-app"
    assert data["ref"]["kind"] == "Deployment"
    assert data["replicas_desired"] == 2
