from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from deploy_intel.core.context import DeployContext
from deploy_intel.core.models import Capability, DeployStatus
from deploy_intel.core.tracing import tracer
from deploy_intel.tools.get_workload import get_workload

NEEDS = frozenset({Capability.K8S, Capability.SQLITE, Capability.PROM})
_LOG = logging.getLogger("deploy_intel.evaluator")


async def run_evaluator(
    ctx: DeployContext,
    *,
    window_s: int = 600,
    interval_s: float = 60.0,
    shutdown: asyncio.Event,
) -> None:
    """Periodically score pending deploys. Loops until `shutdown` is set."""
    while not shutdown.is_set():
        try:
            n = await _evaluate_batch(ctx, window_s)
            if n:
                _LOG.info("evaluated %d deploy(s)", n)
        except Exception as exc:
            _LOG.warning("evaluate_batch failed: %s", exc)
        try:
            async with asyncio.timeout(interval_s):
                await shutdown.wait()
            return
        except TimeoutError:
            continue


async def _evaluate_batch(ctx: DeployContext, window_s: int) -> int:
    cutoff = (datetime.now(UTC) - timedelta(seconds=window_s)).isoformat()
    rows = await ctx.sqlite.fetchall(
        "SELECT * FROM deploys WHERE evaluated_at IS NULL AND recorded_at < ? ORDER BY recorded_at LIMIT 20",
        (cutoff,),
    )
    for row in rows:
        try:
            await _evaluate_one(ctx, row, window_s)
        except Exception as exc:
            _LOG.warning("evaluate_one failed for id=%s: %s", row["id"], exc)
    return len(rows)


async def _evaluate_one(ctx: DeployContext, row: dict[str, Any], window_s: int) -> None:
    with tracer().start_as_current_span("evaluator.evaluate_one") as span:
        span.set_attribute("deploy.id", row["id"])

        kind = row["kind"]
        namespace = row["namespace"]
        name = row["name"]
        revision = row["revision"]

        # Post snapshot
        guarded = ctx.guard(needs=frozenset({Capability.K8S}))
        post_snap = None
        post_gone = False
        try:
            post_snap = await get_workload(guarded, namespace, kind, name)
        except Exception:
            post_gone = True

        # Prom before/after error rates (optional).
        prom_before = None
        prom_after = None
        if ctx.prom.available:
            try:
                promql = (
                    f'sum(rate(http_requests_total{{namespace="{namespace}",workload="{name}",status=~"5.."}}[5m])) '
                    f'/ sum(rate(http_requests_total{{namespace="{namespace}",workload="{name}"}}[5m]))'
                )
                before_data = await _instant_prom_query(
                    ctx,
                    promql,
                    at=datetime.fromisoformat(row["recorded_at"]) - timedelta(minutes=5),
                )
                after_data = await _instant_prom_query(ctx, promql, at=datetime.now(UTC))
                prom_before = _first_scalar(before_data)
                prom_after = _first_scalar(after_data)
            except Exception:
                pass

        # Scoring
        status, notes = _score(
            revision=revision,
            post_snap=post_snap,
            post_gone=post_gone,
            prom_before=prom_before,
            prom_after=prom_after,
        )
        evaluated_at = datetime.now(UTC).isoformat()

        await ctx.sqlite.execute(
            """UPDATE deploys SET
               evaluated_at = ?, evaluation_notes = ?, post_snapshot_json = ?,
               prom_error_rate_before = ?, prom_error_rate_after = ?, status = ?
               WHERE id = ?""",
            (
                evaluated_at,
                notes,
                post_snap.model_dump_json() if post_snap else None,
                prom_before,
                prom_after,
                status.value,
                row["id"],
            ),
        )
        span.set_attribute("outcome", status.value)


async def _instant_prom_query(ctx: DeployContext, promql: str, *, at: datetime) -> dict[str, Any]:
    # `PromAdapter.query` returns instant-vector result at "now". For an at-time query we'd need
    # query_range with a short window around `at`, but for v1 we just use instant query() and
    # accept that the "before" data is "now" (limitation — the improvement is to store pre_prom
    # at record time, which we can add in v1.x).
    return await ctx.prom.query(promql)


def _first_scalar(data: dict[str, Any]) -> float | None:
    result = data.get("result") or []
    if not result:
        return None
    try:
        return float(result[0]["value"][1])
    except (KeyError, IndexError, ValueError, TypeError):
        return None


def _score(
    *,
    revision: int,
    post_snap: Any,
    post_gone: bool,
    prom_before: float | None,
    prom_after: float | None,
) -> tuple[DeployStatus, str]:
    if post_gone or post_snap is None:
        return DeployStatus.ROLLED_BACK, "workload not found (deleted / rolled back)"
    if post_snap.generation < revision:
        return (
            DeployStatus.ROLLED_BACK,
            f"generation ({post_snap.generation}) < revision ({revision})",
        )
    prom_degraded = (
        prom_before is not None
        and prom_after is not None
        and prom_after > 2 * prom_before
        and prom_after > 0.01
    )
    if prom_degraded:
        return DeployStatus.DEGRADED, f"error rate {prom_before:.3f} → {prom_after:.3f}"
    replicas_degraded = (
        post_snap.replicas_ready < post_snap.replicas_desired and post_snap.replicas_desired > 0
    )
    if replicas_degraded:
        return DeployStatus.DEGRADED, (
            f"only {post_snap.replicas_ready}/{post_snap.replicas_desired} replicas ready"
        )
    if prom_before is None and prom_after is None and post_snap.replicas_desired == 0:
        return DeployStatus.UNKNOWN, "no Prom signal and no replica info"
    return DeployStatus.SUCCESS, "no regression detected"
