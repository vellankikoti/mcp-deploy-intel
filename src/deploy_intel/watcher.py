from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any

from kubernetes_asyncio import client as k8s_client
from kubernetes_asyncio.watch import Watch

from deploy_intel.core.context import DeployContext
from deploy_intel.core.models import Capability, DeploySource, DeployStatus
from deploy_intel.core.tracing import tracer

NEEDS = frozenset({Capability.K8S, Capability.SQLITE})
_LOG = logging.getLogger("deploy_intel.watcher")
_BACKOFF_SEQ = [1, 2, 4, 8, 16, 32, 60]


async def run_watcher(
    ctx: DeployContext,
    namespaces: list[str] | None,
    shutdown: asyncio.Event,
) -> None:
    """Watch Deployments + StatefulSets; insert DeployRecord on each new generation."""
    seen: dict[str, int] = {}  # uid -> last-recorded generation
    attempt = 0
    apps: k8s_client.AppsV1Api = ctx.k8s._apps  # type: ignore[assignment]

    while not shutdown.is_set():
        try:
            async for event in _stream_events(apps, namespaces):
                if shutdown.is_set():
                    break
                await _handle_event(ctx, event, seen)
            attempt = 0  # clean stream end — reset backoff
        except Exception as exc:  # broad catch: K8s client raises many types
            delay = _BACKOFF_SEQ[min(attempt, len(_BACKOFF_SEQ) - 1)]
            _LOG.warning("watch stream error (%s); reconnecting in %ds", exc, delay)
            attempt += 1
            try:
                async with asyncio.timeout(delay):
                    await shutdown.wait()
                return  # shutdown during backoff
            except TimeoutError:
                continue


async def _stream_events(
    apps: k8s_client.AppsV1Api,
    namespaces: list[str] | None,
) -> AsyncGenerator[tuple[str, dict[str, Any]], None]:
    """Yield (kind, event_dict) pairs from the K8s watch stream."""
    w = Watch()
    if namespaces:
        for ns in namespaces:
            async for e in w.stream(
                apps.list_namespaced_deployment, namespace=ns, timeout_seconds=120
            ):
                yield ("Deployment", e)
            async for e in w.stream(
                apps.list_namespaced_stateful_set, namespace=ns, timeout_seconds=120
            ):
                yield ("StatefulSet", e)
    else:
        async for e in w.stream(apps.list_deployment_for_all_namespaces, timeout_seconds=120):
            yield ("Deployment", e)
        async for e in w.stream(apps.list_stateful_set_for_all_namespaces, timeout_seconds=120):
            yield ("StatefulSet", e)


async def _handle_event(
    ctx: DeployContext,
    kind_and_event: tuple[str, dict[str, Any]],
    seen: dict[str, int],
) -> None:
    """Process a single watch event; insert a row if this is a new generation."""
    kind, e = kind_and_event
    etype = e.get("type")
    if etype not in {"ADDED", "MODIFIED"}:
        return
    obj: Any = e.get("object")
    if obj is None:
        return
    meta = obj.metadata
    spec = obj.spec
    uid: str = meta.uid
    gen: int = meta.generation or 0
    last = seen.get(uid)
    if last == gen:
        return  # dedup — already recorded
    seen[uid] = gen
    # Only write if this is a true rollout (generation > 0)
    if gen < 1:
        return
    image: str = (
        spec.template.spec.containers[0].image if spec.template.spec.containers else "unknown"
    )
    with tracer().start_as_current_span("watcher.handle_event"):
        # Capture pre_snapshot
        from deploy_intel.tools.get_workload import get_workload as _get_wl

        guarded = ctx.guard(needs=frozenset({Capability.K8S}))
        pre_snap = await _get_wl(guarded, meta.namespace, kind, meta.name)

        await ctx.sqlite.execute(
            """INSERT INTO deploys
               (recorded_at, source, kind, namespace, name, uid, revision, image,
                status, payload_json, pre_snapshot_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                datetime.now(UTC).isoformat(),
                DeploySource.WATCH.value,
                kind,
                meta.namespace,
                meta.name,
                uid,
                gen,
                image,
                DeployStatus.IN_PROGRESS.value,
                "{}",  # v1 schema backward-compat
                pre_snap.model_dump_json(),
            ),
        )
