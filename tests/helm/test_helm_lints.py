from __future__ import annotations

import shutil
import subprocess

import pytest

pytestmark = pytest.mark.skipif(shutil.which("helm") is None, reason="helm not installed")


def test_chart_lints_clean():
    r = subprocess.run(
        ["helm", "lint", "charts/deploy-intel"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 0, f"helm lint failed:\n{r.stdout}\n{r.stderr}"


def test_deployment_has_watcher_and_evaluator_containers():
    import yaml

    r = subprocess.run(
        ["helm", "template", "pr", "charts/deploy-intel", "--namespace", "pr"],
        capture_output=True,
        text=True,
        check=True,
    )
    docs = [d for d in yaml.safe_load_all(r.stdout) if d]
    deploy = next(d for d in docs if d.get("kind") == "Deployment")
    names = {c["name"] for c in deploy["spec"]["template"]["spec"]["containers"]}
    assert names == {"watcher", "evaluator"}
