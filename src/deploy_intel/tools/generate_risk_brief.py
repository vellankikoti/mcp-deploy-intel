from __future__ import annotations

import asyncio
from typing import Any, Literal

from pydantic import BaseModel, Field

from deploy_intel.core.context import GuardedContext
from deploy_intel.core.models import Capability, RiskBrief, WorkloadRef
from deploy_intel.core.tracing import tracer
from deploy_intel.tools.get_deploy_history import get_deploy_history
from deploy_intel.tools.get_inbound_traffic import get_inbound_traffic
from deploy_intel.tools.get_metric_trend import get_metric_trend
from deploy_intel.tools.get_rollback_history import get_rollback_history
from deploy_intel.tools.get_workload import get_workload

NEEDS = frozenset({Capability.K8S, Capability.PROM, Capability.SQLITE, Capability.LLM})


class _BriefLLMOutput(BaseModel):
    overall_risk: Literal["low", "medium", "high", "blocker", "unknown"] = Field(
        description="Overall risk assessment."
    )
    reasons: list[str] = Field(description="Short bullets, grounded in the evidence.")
    dependency_risks: list[str] = Field(
        description="Risks specific to upstream/downstream services."
    )
    historical_signals: list[str] = Field(description="What history tells us about past deploys.")
    recommendations: list[str] = Field(description="Concrete actions to reduce risk.")


async def _safe(fn, *args, **kwargs):
    try:
        return await fn(*args, **kwargs)
    except Exception as exc:
        return {"__error__": str(exc)}


def _deterministic_brief(
    ref: WorkloadRef,
    target_image: str,
    evidence: dict[str, Any],
    note: str = "LLM unavailable — offline mode",
) -> RiskBrief:
    reasons = [note]
    overall: Literal["low", "medium", "high", "blocker", "unknown"] = "unknown"

    # Rule-based fallback
    rollback = evidence.get("rollback_history", [])
    if isinstance(rollback, list) and rollback:
        reasons.append(f"{len(rollback)} recent rollback(s) in history")
        overall = "high"

    workload = evidence.get("workload", {})
    if isinstance(workload, dict):
        desired = workload.get("replicas_desired", 0) or 0
        ready = workload.get("replicas_ready", 0) or 0
        if desired > 0 and ready < desired:
            reasons.append(f"only {ready}/{desired} replicas ready currently")
            overall = "medium" if overall == "unknown" else overall

    return RiskBrief(
        ref=ref,
        target_image=target_image,
        overall_risk=overall,
        reasons=reasons,
        dependency_risks=[],
        historical_signals=[f"{len(rollback)} rollback(s) in history"]
        if isinstance(rollback, list)
        else [],
        recommendations=[
            "Run prod-readiness audit first",
            "Compare error rates pre/post with get_metric_trend",
        ],
        evidence=evidence,
    )


async def generate_risk_brief(
    ctx: GuardedContext,
    namespace: str,
    kind: str,
    name: str,
    target_image: str,
) -> RiskBrief:
    with tracer().start_as_current_span("tool.generate_risk_brief") as span:
        span.set_attribute("tool.name", "generate_risk_brief")
        span.set_attribute("namespace", namespace)
        span.set_attribute("name", name)
        span.set_attribute("target_image", target_image)
        ref = WorkloadRef(kind=kind, namespace=namespace, name=name)

        # Fan out. We pass a context that allows each tool its needs. Since the OUTER
        # guard here already has all four capabilities, sub-tools can use the full context.
        k8s_guard = ctx.guard(needs=frozenset({Capability.K8S}))  # noqa: F841
        # Pragmatic v1: call the inner tool functions with `ctx` directly (it's already broad).
        inner_ctx = ctx  # type: ignore[assignment]

        trend_promql = (
            f'sum(rate(http_requests_total{{namespace="{namespace}",workload="{name}"}}[5m]))'
        )

        results = await asyncio.gather(
            _safe(get_workload, inner_ctx, namespace, kind, name),
            _safe(get_metric_trend, inner_ctx, trend_promql, "7d"),
            _safe(get_inbound_traffic, inner_ctx, namespace, kind, name),
            _safe(get_deploy_history, inner_ctx, namespace, kind, name, 5),
            _safe(get_rollback_history, inner_ctx, namespace, kind, name, 3),
            return_exceptions=False,
        )
        workload, trend, inbound, history, rollback = results

        evidence: dict[str, Any] = {
            "workload": _to_jsonable(workload),
            "metric_trend": _to_jsonable(trend),
            "inbound_traffic": _to_jsonable(inbound),
            "deploy_history": _to_jsonable(history),
            "rollback_history": _to_jsonable(rollback),
        }

        await ctx.llm.ensure_ready()
        if ctx.llm.effectively_offline:
            return _deterministic_brief(ref, target_image, evidence)

        prompt = _build_prompt(ref, target_image, evidence)
        try:
            brief_out = await ctx.llm.structured(prompt, response_model=_BriefLLMOutput)
        except Exception as exc:
            return _deterministic_brief(ref, target_image, evidence, note=f"LLM call failed: {exc}")

        return RiskBrief(
            ref=ref,
            target_image=target_image,
            overall_risk=brief_out.overall_risk,
            reasons=brief_out.reasons,
            dependency_risks=brief_out.dependency_risks,
            historical_signals=brief_out.historical_signals,
            recommendations=brief_out.recommendations,
            evidence=evidence,
        )


def _to_jsonable(obj) -> Any:
    if isinstance(obj, dict):
        return obj
    # pydantic model:
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    # list of pydantic models:
    if isinstance(obj, list):
        return [_to_jsonable(x) for x in obj]
    return obj


def _build_prompt(ref: WorkloadRef, target_image: str, evidence: dict[str, Any]) -> str:
    return (
        f"You are assessing deploy risk for {ref.kind}/{ref.namespace}/{ref.name} "
        f"transitioning to image {target_image}.\n\n"
        f"Evidence (JSON):\n{evidence}\n\n"
        "Produce an overall_risk verdict (low|medium|high|blocker|unknown) plus short "
        "reason bullets (tied to the evidence), dependency risks, historical signals, "
        "and concrete recommendations. Ground every bullet in the provided evidence."
    )
