from __future__ import annotations

import re

import pytest
from typer.testing import CliRunner

from deploy_intel.cli import app

runner = CliRunner()
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _plain(s: str) -> str:
    return re.sub(r"\s+", "", _ANSI.sub("", s)).lower()


@pytest.fixture(autouse=True)
def _wide_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLUMNS", "200")
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("TERM", "dumb")


def test_help_mentions_expected_commands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    out = _plain(result.output)
    for cmd in ("get-workload", "list-workloads-in-namespace", "serve-mcp"):
        assert cmd.replace("-", "") in out or cmd in _plain(result.output)


def test_get_workload_help_has_context_and_kubeconfig_flags() -> None:
    result = runner.invoke(app, ["get-workload", "--help"])
    assert result.exit_code == 0
    collapsed = _plain(result.output)
    assert "--context" in collapsed
    assert "--kubeconfig" in collapsed
    assert "--format" in collapsed


def test_list_workloads_help_has_namespace_arg() -> None:
    result = runner.invoke(app, ["list-workloads-in-namespace", "--help"])
    assert result.exit_code == 0
    collapsed = _plain(result.output)
    assert "namespace" in collapsed


def test_get_metric_trend_help_has_promql_and_window() -> None:
    result = runner.invoke(app, ["get-metric-trend", "--help"])
    assert result.exit_code == 0
    collapsed = _plain(result.output)
    assert "promql" in collapsed
    assert "window" in collapsed


def test_get_inbound_traffic_help_has_target_arg() -> None:
    result = runner.invoke(app, ["get-inbound-traffic", "--help"])
    assert result.exit_code == 0
    collapsed = _plain(result.output)
    assert "target" in collapsed


def test_get_outbound_traffic_help_has_target_arg() -> None:
    result = runner.invoke(app, ["get-outbound-traffic", "--help"])
    assert result.exit_code == 0
    collapsed = _plain(result.output)
    assert "target" in collapsed


def test_record_deploy_help_has_revision_and_image() -> None:
    result = runner.invoke(app, ["record-deploy", "--help"])
    assert result.exit_code == 0
    collapsed = _plain(result.output)
    assert "--revision" in collapsed
    assert "--image" in collapsed


def test_get_deploy_history_help_has_limit_option() -> None:
    result = runner.invoke(app, ["get-deploy-history", "--help"])
    assert result.exit_code == 0
    collapsed = _plain(result.output)
    assert "--limit" in collapsed
    assert "target" in collapsed


def test_get_rollback_history_help_has_limit_option() -> None:
    result = runner.invoke(app, ["get-rollback-history", "--help"])
    assert result.exit_code == 0
    collapsed = _plain(result.output)
    assert "--limit" in collapsed
    assert "target" in collapsed


def test_watch_help_has_namespace_and_context_flags() -> None:
    result = runner.invoke(app, ["watch", "--help"])
    assert result.exit_code == 0
    collapsed = _plain(result.output)
    assert "--namespace" in collapsed or "namespace" in collapsed
    assert "--context" in collapsed or "context" in collapsed


def test_risk_brief_help_has_target_image_flag() -> None:
    result = runner.invoke(app, ["risk-brief", "--help"])
    assert result.exit_code == 0
    collapsed = _plain(result.output)
    assert "--target-image" in collapsed
    assert "target" in collapsed
