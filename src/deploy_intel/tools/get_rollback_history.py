from __future__ import annotations

from deploy_intel.core.context import GuardedContext
from deploy_intel.core.models import Capability, DeployRecord
from deploy_intel.core.tracing import tracer
from deploy_intel.tools.record_deploy import _row_to_record

NEEDS = frozenset({Capability.SQLITE})


async def get_rollback_history(
    ctx: GuardedContext, namespace: str, kind: str, name: str, limit: int = 10
) -> list[DeployRecord]:
    with tracer().start_as_current_span("tool.get_rollback_history") as span:
        span.set_attribute("tool.name", "get_rollback_history")
        span.set_attribute("namespace", namespace)
        span.set_attribute("name", name)
        rows = await ctx.sqlite.fetchall(
            "SELECT * FROM deploys WHERE kind = ? AND namespace = ? AND name = ? "
            "AND status = 'rolled_back' ORDER BY recorded_at DESC LIMIT ?",
            (kind, namespace, name, limit),
        )
        return [_row_to_record(r) for r in rows]
