from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from deploy_intel.core.context import DeployContext
from deploy_intel.core.models import Capability


def _make_ctx() -> DeployContext:
    return DeployContext(
        k8s=MagicMock(),
        prom=MagicMock(),
        llm=MagicMock(),
        sqlite=MagicMock(),
    )


def test_guarded_k8s_accessible_when_declared() -> None:
    ctx = _make_ctx()
    guarded = ctx.guard(needs=frozenset({Capability.K8S}))
    # Should not raise — just returns the mock
    adapter = guarded.k8s
    assert adapter is ctx.k8s


def test_guarded_sqlite_raises_when_undeclared() -> None:
    ctx = _make_ctx()
    guarded = ctx.guard(needs=frozenset({Capability.K8S}))
    with pytest.raises(PermissionError, match="capability not declared: sqlite"):
        _ = guarded.sqlite
