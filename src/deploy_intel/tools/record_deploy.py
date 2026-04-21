from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from deploy_intel.core.context import GuardedContext
from deploy_intel.core.models import (
    Capability,
    DeployRecord,
    DeploySource,
    DeployStatus,
    WorkloadRef,
)
from deploy_intel.core.tracing import tracer
from deploy_intel.tools.get_workload import get_workload

NEEDS = frozenset({Capability.K8S, Capability.SQLITE})


async def record_deploy(
    ctx: GuardedContext,
    namespace: str,
    kind: str,
    name: str,
    revision: int,
    image: str,
    *,
    actor: str | None = None,
    commit_sha: str | None = None,
    source: DeploySource = DeploySource.MANUAL,
) -> DeployRecord:
    with tracer().start_as_current_span("tool.record_deploy") as span:
        span.set_attribute("tool.name", "record_deploy")
        span.set_attribute("namespace", namespace)
        span.set_attribute("name", name)
        span.set_attribute("revision", revision)

        # Capture pre_snapshot via get_workload (reuses K8s adapter).
        pre_snap = await get_workload(ctx, namespace, kind, name)
        recorded_at = datetime.now(UTC)

        # Insert and get back the row id.
        await ctx.sqlite.execute(
            """
            INSERT INTO deploys
              (recorded_at, source, kind, namespace, name, uid, revision, image,
               commit_sha, actor, status, payload_json, pre_snapshot_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                recorded_at.isoformat(),
                source.value,
                kind,
                namespace,
                name,
                pre_snap.uid,
                revision,
                image,
                commit_sha,
                actor,
                DeployStatus.IN_PROGRESS.value,
                "{}",
                pre_snap.model_dump_json(),
            ),
        )
        row = await ctx.sqlite.fetchone("SELECT * FROM deploys WHERE rowid = last_insert_rowid()")
        assert row is not None
        return _row_to_record(row)


def _row_to_record(row: dict[str, Any]) -> DeployRecord:
    return DeployRecord(
        id=int(row["id"]),
        recorded_at=datetime.fromisoformat(str(row["recorded_at"])),
        source=DeploySource(str(row["source"])),
        ref=WorkloadRef(
            kind=row["kind"],
            namespace=str(row["namespace"]),
            name=str(row["name"]),
        ),
        uid=str(row["uid"]),
        revision=int(row["revision"]),
        image=str(row["image"]),
        commit_sha=str(row["commit_sha"]) if row["commit_sha"] is not None else None,
        actor=str(row["actor"]) if row["actor"] is not None else None,
        status=DeployStatus(str(row["status"])),
        evaluated_at=(
            datetime.fromisoformat(str(row["evaluated_at"])) if row["evaluated_at"] else None
        ),
        evaluation_notes=(
            str(row["evaluation_notes"]) if row["evaluation_notes"] is not None else None
        ),
        pre_snapshot_json=(
            json.loads(str(row["pre_snapshot_json"])) if row["pre_snapshot_json"] else None
        ),
        post_snapshot_json=(
            json.loads(str(row["post_snapshot_json"])) if row["post_snapshot_json"] else None
        ),
        prom_error_rate_before=(
            float(row["prom_error_rate_before"])
            if row["prom_error_rate_before"] is not None
            else None
        ),
        prom_error_rate_after=(
            float(row["prom_error_rate_after"])
            if row["prom_error_rate_after"] is not None
            else None
        ),
    )
