from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tests.golden._runner import KindCluster, apply_manifests, normalise, run_tool_against_cluster

GOLDEN_ROOT = Path("tests/golden")


def _discover() -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for tool_dir in sorted(GOLDEN_ROOT.iterdir()):
        if not tool_dir.is_dir():
            continue
        if tool_dir.name.startswith("_") or tool_dir.name == "__pycache__":
            continue
        for scenario_dir in sorted(tool_dir.iterdir()):
            if not scenario_dir.is_dir():
                continue
            if (scenario_dir / "input.yaml").exists() and (scenario_dir / "meta.json").exists():
                out.append((tool_dir.name, scenario_dir.name))
    return out


def _scenario_meta(scenario_dir: Path) -> dict:  # type: ignore[type-arg]
    return json.loads((scenario_dir / "meta.json").read_text())


SCENARIOS = _discover()


@pytest.mark.golden
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool_name,scenario", SCENARIOS, ids=[f"{t}/{s}" for t, s in SCENARIOS]
)
async def test_golden_scenario(kind_cluster: KindCluster, tool_name: str, scenario: str) -> None:
    scenario_dir = GOLDEN_ROOT / tool_name / scenario
    apply_manifests(kind_cluster, scenario_dir / "input.yaml")

    meta = _scenario_meta(scenario_dir)

    # For get_workload: wait for rollout so replicas_ready is stable
    if tool_name == "get_workload" and meta.get("match") != "contains":
        args = meta["args"]
        subprocess.run(
            [
                "kubectl",
                "--kubeconfig",
                str(kind_cluster.kubeconfig),
                "rollout",
                "status",
                f"deployment/{args['name']}",
                "-n",
                args["namespace"],
                "--timeout=90s",
            ],
            check=True,
        )

    # For list_workloads_in_namespace: wait for all deployments and statefulsets in namespace
    if tool_name == "list_workloads_in_namespace":
        ns = meta["args"]["namespace"]
        subprocess.run(
            [
                "kubectl",
                "--kubeconfig",
                str(kind_cluster.kubeconfig),
                "rollout",
                "status",
                "deployment",
                "-n",
                ns,
                "--timeout=90s",
            ],
            check=True,
        )
        subprocess.run(
            [
                "kubectl",
                "--kubeconfig",
                str(kind_cluster.kubeconfig),
                "rollout",
                "status",
                "statefulset",
                "-n",
                ns,
                "--timeout=90s",
            ],
            check=True,
        )

    actual = await run_tool_against_cluster(kind_cluster, tool_name, **meta["args"])

    if meta.get("match") == "contains":
        ass = meta["assertions"]
        if "recent_events_min" in ass:
            assert len(actual["recent_events"]) >= ass["recent_events_min"], (
                f"expected >= {ass['recent_events_min']} events, got {len(actual['recent_events'])}"
            )
        if ass.get("has_warning"):
            assert any(e["type"] == "Warning" for e in actual["recent_events"]), (
                f"no Warning events found: {actual['recent_events']}"
            )
        if "replicas_desired" in ass:
            assert actual["replicas_desired"] == ass["replicas_desired"]
    else:
        actual = normalise(actual)
        expected = json.loads((scenario_dir / "expected.json").read_text())
        assert actual == expected
