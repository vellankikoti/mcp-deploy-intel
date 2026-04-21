from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

import deploy_intel.tools.generate_risk_brief as module
from deploy_intel.core.models import Capability, WorkloadRef
from deploy_intel.tools.generate_risk_brief import (
    NEEDS,
    _BriefLLMOutput,
    generate_risk_brief,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _fake_ref() -> WorkloadRef:
    return WorkloadRef(kind="Deployment", namespace="prod", name="api")


def _offline_ctx() -> MagicMock:
    """GuardedContext where LLM is offline."""
    llm = MagicMock()
    llm.ensure_ready = AsyncMock(return_value=None)
    llm.effectively_offline = True
    ctx = MagicMock()
    ctx.llm = llm
    ctx.guard = MagicMock(return_value=ctx)
    return ctx


def _online_ctx() -> MagicMock:
    """GuardedContext where LLM is online."""
    llm = MagicMock()
    llm.ensure_ready = AsyncMock(return_value=None)
    llm.effectively_offline = False
    ctx = MagicMock()
    ctx.llm = llm
    ctx.guard = MagicMock(return_value=ctx)
    return ctx


def _patch_primitives(monkeypatch: pytest.MonkeyPatch, *, workload=None, rollback=None) -> None:
    """Patch all 5 primitive tool calls to return simple dicts."""
    workload_val = workload or {"replicas_desired": 2, "replicas_ready": 2}
    rollback_val = rollback if rollback is not None else []

    monkeypatch.setattr(module, "get_workload", AsyncMock(return_value=workload_val))
    monkeypatch.setattr(module, "get_metric_trend", AsyncMock(return_value={}))
    monkeypatch.setattr(module, "get_inbound_traffic", AsyncMock(return_value=[]))
    monkeypatch.setattr(module, "get_deploy_history", AsyncMock(return_value=[]))
    monkeypatch.setattr(module, "get_rollback_history", AsyncMock(return_value=rollback_val))


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_offline_fallback_returns_unknown_risk(monkeypatch: pytest.MonkeyPatch) -> None:
    """Offline LLM + no special signals → unknown risk, evidence populated."""
    ctx = _offline_ctx()
    _patch_primitives(monkeypatch)

    brief = await generate_risk_brief(ctx, "prod", "Deployment", "api", "registry/api:v2")

    assert brief.overall_risk == "unknown"
    assert brief.ref == _fake_ref()
    assert brief.target_image == "registry/api:v2"
    assert "workload" in brief.evidence
    assert "rollback_history" in brief.evidence
    assert any("offline" in r.lower() for r in brief.reasons)


@pytest.mark.asyncio
async def test_llm_success_returns_parsed_brief(monkeypatch: pytest.MonkeyPatch) -> None:
    """LLM responds with structured output → RiskBrief fields match."""
    ctx = _online_ctx()
    _patch_primitives(monkeypatch)

    llm_out = _BriefLLMOutput(
        overall_risk="medium",
        reasons=["r1", "r2"],
        dependency_risks=["dep-risk"],
        historical_signals=["1 rollback"],
        recommendations=["audit first"],
    )
    ctx.llm.structured = AsyncMock(return_value=llm_out)

    brief = await generate_risk_brief(ctx, "prod", "Deployment", "api", "registry/api:v2")

    assert brief.overall_risk == "medium"
    assert brief.reasons == ["r1", "r2"]
    assert brief.dependency_risks == ["dep-risk"]
    assert brief.historical_signals == ["1 rollback"]
    assert brief.recommendations == ["audit first"]
    assert "workload" in brief.evidence


@pytest.mark.asyncio
async def test_llm_error_falls_back_deterministic(monkeypatch: pytest.MonkeyPatch) -> None:
    """LLM.structured raises → deterministic fallback with 'LLM call failed' note."""
    ctx = _online_ctx()
    _patch_primitives(monkeypatch)

    ctx.llm.structured = AsyncMock(side_effect=RuntimeError("connection refused"))

    brief = await generate_risk_brief(ctx, "prod", "Deployment", "api", "registry/api:v2")

    assert any("LLM call failed" in r for r in brief.reasons)
    # deterministic path → overall risk is unknown (no rollbacks, replicas OK)
    assert brief.overall_risk == "unknown"


@pytest.mark.asyncio
async def test_rollback_in_history_triggers_high_in_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Offline + non-empty rollback_history → overall_risk='high'."""
    ctx = _offline_ctx()
    _patch_primitives(
        monkeypatch,
        rollback=[{"id": 1, "status": "rolled_back"}],
    )

    brief = await generate_risk_brief(ctx, "prod", "Deployment", "api", "registry/api:v2")

    assert brief.overall_risk == "high"
    assert any("rollback" in r.lower() for r in brief.reasons)


@pytest.mark.asyncio
async def test_replicas_short_triggers_medium_in_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Offline + replicas_ready < replicas_desired → overall_risk='medium'."""
    ctx = _offline_ctx()
    _patch_primitives(
        monkeypatch,
        workload={"replicas_desired": 3, "replicas_ready": 1},
        rollback=[],
    )

    brief = await generate_risk_brief(ctx, "prod", "Deployment", "api", "registry/api:v2")

    assert brief.overall_risk == "medium"
    assert any("replicas" in r.lower() for r in brief.reasons)


def test_needs_has_all_four_capabilities() -> None:
    """NEEDS must include K8S, PROM, SQLITE, and LLM."""
    assert frozenset({Capability.K8S, Capability.PROM, Capability.SQLITE, Capability.LLM}) == NEEDS
