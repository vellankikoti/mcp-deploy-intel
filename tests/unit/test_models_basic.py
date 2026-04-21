from __future__ import annotations

import pytest
from pydantic import ValidationError

from deploy_intel.core.models import WorkloadRef


def test_workload_ref_is_frozen() -> None:
    ref = WorkloadRef(kind="Deployment", namespace="default", name="my-app")
    with pytest.raises((TypeError, ValidationError)):
        ref.name = "other"  # type: ignore[misc]


def test_workload_ref_rejects_pod_kind() -> None:
    with pytest.raises(ValidationError):
        WorkloadRef(kind="Pod", namespace="default", name="my-pod")  # type: ignore[arg-type]
