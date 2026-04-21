from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from deploy_intel.core.models import Capability

if TYPE_CHECKING:
    from deploy_intel.adapters.k8s import K8sAdapter
    from deploy_intel.adapters.llm import LLMAdapter
    from deploy_intel.adapters.prom import PromAdapter
    from deploy_intel.adapters.sqlite import SQLiteAdapter


@dataclass
class DeployContext:
    k8s: K8sAdapter
    prom: PromAdapter
    llm: LLMAdapter
    sqlite: SQLiteAdapter
    scratch: dict[str, object] = field(default_factory=dict)

    def guard(self, *, needs: frozenset[Capability]) -> GuardedContext:
        return GuardedContext(self, needs)


class GuardedContext:
    def __init__(self, inner: DeployContext, needs: frozenset[Capability]) -> None:
        self._inner = inner
        self._needs = needs

    @property
    def k8s(self) -> K8sAdapter:
        if Capability.K8S not in self._needs:
            raise PermissionError("capability not declared: k8s")
        return self._inner.k8s

    @property
    def prom(self) -> PromAdapter:
        if Capability.PROM not in self._needs:
            raise PermissionError("capability not declared: prom")
        return self._inner.prom

    @property
    def llm(self) -> LLMAdapter:
        if Capability.LLM not in self._needs:
            raise PermissionError("capability not declared: llm")
        return self._inner.llm

    @property
    def sqlite(self) -> SQLiteAdapter:
        if Capability.SQLITE not in self._needs:
            raise PermissionError("capability not declared: sqlite")
        return self._inner.sqlite

    @property
    def scratch(self) -> dict[str, object]:
        return self._inner.scratch
