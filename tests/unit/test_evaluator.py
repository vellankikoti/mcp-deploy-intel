from __future__ import annotations

from types import SimpleNamespace

import pytest

from deploy_intel.core.models import DeployStatus
from deploy_intel.evaluator import _score


def _make_snap(*, generation: int, replicas_desired: int = 2, replicas_ready: int = 2):
    """Build a minimal WorkloadSnapshot-like object for _score tests."""
    return SimpleNamespace(
        generation=generation,
        replicas_desired=replicas_desired,
        replicas_ready=replicas_ready,
    )


# ---------------------------------------------------------------------------
# _score unit tests
# ---------------------------------------------------------------------------


def test_score_rolled_back_when_generation_went_backwards() -> None:
    """Workload generation < recorded revision → ROLLED_BACK."""
    snap = _make_snap(generation=1, replicas_desired=2, replicas_ready=2)
    status, notes = _score(
        revision=2,
        post_snap=snap,
        post_gone=False,
        prom_before=None,
        prom_after=None,
    )
    assert status is DeployStatus.ROLLED_BACK
    assert "generation" in notes


def test_score_degraded_when_prom_error_rate_doubles() -> None:
    """Error rate doubles above 0.01 threshold → DEGRADED."""
    snap = _make_snap(generation=3, replicas_desired=2, replicas_ready=2)
    status, notes = _score(
        revision=3,
        post_snap=snap,
        post_gone=False,
        prom_before=0.005,
        prom_after=0.025,  # 5× before, > 0.01
    )
    assert status is DeployStatus.DEGRADED
    assert "error rate" in notes


def test_score_success_when_replicas_all_ready() -> None:
    """All replicas ready, no Prom signal → SUCCESS."""
    snap = _make_snap(generation=2, replicas_desired=3, replicas_ready=3)
    status, notes = _score(
        revision=2,
        post_snap=snap,
        post_gone=False,
        prom_before=None,
        prom_after=None,
    )
    assert status is DeployStatus.SUCCESS
    assert "no regression" in notes


def test_score_degraded_when_replicas_short() -> None:
    """replicas_ready < replicas_desired → DEGRADED."""
    snap = _make_snap(generation=5, replicas_desired=3, replicas_ready=1)
    status, notes = _score(
        revision=5,
        post_snap=snap,
        post_gone=False,
        prom_before=None,
        prom_after=None,
    )
    assert status is DeployStatus.DEGRADED
    assert "1/3" in notes
