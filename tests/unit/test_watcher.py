from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from deploy_intel.adapters.sqlite import SQLiteAdapter
from deploy_intel.core.context import DeployContext
from deploy_intel.watcher import _handle_event, run_watcher


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_event(uid: str, gen: int, etype: str = "ADDED") -> tuple[str, dict]:
    """Return a (kind, event_dict) as _stream_events would yield."""
    container = SimpleNamespace(image="registry.io/app:v1")
    pod_spec = SimpleNamespace(containers=[container])
    template = SimpleNamespace(spec=pod_spec)
    spec = SimpleNamespace(template=template)
    meta = SimpleNamespace(
        uid=uid,
        generation=gen,
        namespace="test-ns",
        name="my-app",
    )
    obj = SimpleNamespace(metadata=meta, spec=spec)
    return ("Deployment", {"type": etype, "object": obj})


async def _build_ctx(tmp_path: Path) -> DeployContext:
    """Build a DeployContext with a real SQLiteAdapter and a mocked K8sAdapter."""
    k8s = MagicMock()
    # Stub the async get_workload dependency inside _handle_event
    from deploy_intel.core.models import WorkloadRef, WorkloadSnapshot

    fake_snap = WorkloadSnapshot(
        ref=WorkloadRef(kind="Deployment", namespace="test-ns", name="my-app"),
        uid="uid-1",
        generation=1,
        observed_generation=1,
        replicas_desired=1,
        replicas_ready=1,
        replicas_available=1,
        image="registry.io/app:v1",
        resources={},
        labels={},
        annotations={},
        recent_events=[],
    )
    # _get_wl is called inside _handle_event via ctx.guard(needs={K8S})
    k8s.read_workload = AsyncMock(return_value=_raw_workload())
    core_stub = MagicMock()
    core_stub.list_namespaced_event = AsyncMock(return_value=SimpleNamespace(items=[]))
    k8s._core = core_stub

    sqlite = SQLiteAdapter(tmp_path / "test.db")
    await sqlite.connect()

    return DeployContext(k8s=k8s, prom=MagicMock(), llm=MagicMock(), sqlite=sqlite)


def _raw_workload():
    """Raw K8s object returned by k8s.read_workload (used inside get_workload)."""
    container = SimpleNamespace(
        name="app",
        image="registry.io/app:v1",
        resources=SimpleNamespace(requests=None, limits=None),
    )
    pod_spec = SimpleNamespace(containers=[container])
    template = SimpleNamespace(spec=pod_spec, metadata=SimpleNamespace(labels={}))
    spec = SimpleNamespace(replicas=1, template=template)
    status = SimpleNamespace(observed_generation=1, ready_replicas=1, available_replicas=1)
    meta = SimpleNamespace(
        uid="uid-1",
        generation=1,
        labels={},
        annotations={},
        namespace="test-ns",
        name="my-app",
    )
    return SimpleNamespace(metadata=meta, spec=spec, status=status)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_new_generation_creates_deploy_record(tmp_path: Path) -> None:
    """A fresh ADDED event with gen=1 should insert one row into deploys."""
    ctx = await _build_ctx(tmp_path)
    try:
        seen: dict[str, int] = {}
        event = _make_event(uid="uid-1", gen=1, etype="ADDED")
        await _handle_event(ctx, event, seen)

        rows = await ctx.sqlite.fetchall("SELECT * FROM deploys")
        assert len(rows) == 1
        assert rows[0]["uid"] == "uid-1"
        assert rows[0]["revision"] == 1
        assert rows[0]["source"] == "watch"
    finally:
        await ctx.sqlite.close()


@pytest.mark.asyncio
async def test_duplicate_generation_deduped(tmp_path: Path) -> None:
    """Calling _handle_event twice with the same (uid, gen) inserts only one row."""
    ctx = await _build_ctx(tmp_path)
    try:
        seen: dict[str, int] = {}
        event = _make_event(uid="uid-2", gen=3, etype="MODIFIED")
        await _handle_event(ctx, event, seen)
        await _handle_event(ctx, event, seen)  # second call — same uid+gen

        rows = await ctx.sqlite.fetchall("SELECT * FROM deploys WHERE uid = 'uid-2'")
        assert len(rows) == 1, "duplicate event should not create a second row"
    finally:
        await ctx.sqlite.close()


@pytest.mark.asyncio
async def test_shutdown_event_stops_loop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """If shutdown is already set, run_watcher must return without processing events."""
    ctx = await _build_ctx(tmp_path)
    try:
        shutdown = asyncio.Event()
        shutdown.set()  # already shut down before we even start

        async def _empty_stream(apps, namespaces):
            # Yield nothing — the loop should still stop because shutdown is set.
            return
            yield  # make it an async generator

        monkeypatch.setattr("deploy_intel.watcher._stream_events", _empty_stream)

        # Should complete almost instantly (well under 100ms)
        await asyncio.wait_for(run_watcher(ctx, None, shutdown), timeout=0.5)
    finally:
        await ctx.sqlite.close()


@pytest.mark.asyncio
async def test_backoff_respects_shutdown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """If _stream_events raises, the watcher backs off; setting shutdown during
    backoff causes run_watcher to return (not restart the loop)."""
    ctx = await _build_ctx(tmp_path)
    try:
        shutdown = asyncio.Event()
        call_count = 0

        async def _failing_stream(apps, namespaces):
            nonlocal call_count
            call_count += 1
            raise RuntimeError("simulated stream error")
            yield  # make it an async generator

        monkeypatch.setattr("deploy_intel.watcher._stream_events", _failing_stream)

        async def _trigger_shutdown():
            await asyncio.sleep(0.15)
            shutdown.set()

        # Run watcher + shutdown trigger concurrently; watcher must finish within 2s
        task = asyncio.create_task(run_watcher(ctx, None, shutdown))
        asyncio.create_task(_trigger_shutdown())
        await asyncio.wait_for(task, timeout=2.0)

        # The stream was called at least once (the error path was exercised)
        assert call_count >= 1
    finally:
        await ctx.sqlite.close()
