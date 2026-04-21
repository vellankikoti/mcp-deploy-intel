from __future__ import annotations

import os
from pathlib import Path

from fastmcp import FastMCP

from deploy_intel.adapters.k8s import K8sAdapter, K8sConfig
from deploy_intel.adapters.llm import LLMAdapter, LLMConfig
from deploy_intel.adapters.prom import PromAdapter, PromConfig
from deploy_intel.adapters.sqlite import SQLiteAdapter
from deploy_intel.core.context import DeployContext
from deploy_intel.core.models import (
    DependencyEdge,
    DeployRecord,
    DeploySource,
    RiskBrief,
    TimeSeries,
    WorkloadSnapshot,
)
from deploy_intel.tools.generate_risk_brief import NEEDS as GENERATE_RISK_BRIEF_NEEDS
from deploy_intel.tools.generate_risk_brief import generate_risk_brief as _generate_risk_brief
from deploy_intel.tools.get_deploy_history import NEEDS as GET_DEPLOY_HISTORY_NEEDS
from deploy_intel.tools.get_deploy_history import get_deploy_history as _get_deploy_history
from deploy_intel.tools.get_inbound_traffic import NEEDS as GET_INBOUND_NEEDS
from deploy_intel.tools.get_inbound_traffic import get_inbound_traffic as _get_inbound_traffic
from deploy_intel.tools.get_metric_trend import NEEDS as GET_TREND_NEEDS
from deploy_intel.tools.get_metric_trend import get_metric_trend as _get_metric_trend
from deploy_intel.tools.get_outbound_traffic import NEEDS as GET_OUTBOUND_NEEDS
from deploy_intel.tools.get_outbound_traffic import get_outbound_traffic as _get_outbound_traffic
from deploy_intel.tools.get_rollback_history import NEEDS as GET_ROLLBACK_HISTORY_NEEDS
from deploy_intel.tools.get_rollback_history import (
    get_rollback_history as _get_rollback_history,
)
from deploy_intel.tools.get_workload import NEEDS as GET_WORKLOAD_NEEDS
from deploy_intel.tools.get_workload import get_workload as _get_workload
from deploy_intel.tools.list_workloads_in_namespace import (
    NEEDS as LIST_WORKLOADS_NEEDS,
)
from deploy_intel.tools.list_workloads_in_namespace import (
    WorkloadInventory,
)
from deploy_intel.tools.list_workloads_in_namespace import (
    list_workloads_in_namespace as _list_workloads_in_namespace,
)
from deploy_intel.tools.record_deploy import NEEDS as RECORD_DEPLOY_NEEDS
from deploy_intel.tools.record_deploy import record_deploy as _record_deploy


def _default_db_path() -> str:
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return str(Path(base) / "deploy-intel" / "history.db")


def build_server() -> FastMCP:
    server = FastMCP("mcp-deploy-intel")

    @server.tool(name="get_workload")
    async def get_workload_tool(namespace: str, kind: str, name: str) -> WorkloadSnapshot:
        """Fetch a workload snapshot with recent events."""
        k8s = K8sAdapter(K8sConfig())
        await k8s.connect()
        sqlite = SQLiteAdapter(_default_db_path())
        await sqlite.connect()
        ctx = DeployContext(
            k8s=k8s,
            prom=PromAdapter(PromConfig()),
            llm=LLMAdapter(LLMConfig.from_sources()),
            sqlite=sqlite,
        )
        try:
            return await _get_workload(ctx.guard(needs=GET_WORKLOAD_NEEDS), namespace, kind, name)
        finally:
            await k8s.close()
            await sqlite.close()

    @server.tool(name="list_workloads_in_namespace")
    async def list_workloads_tool(namespace: str) -> WorkloadInventory:
        """List Deployments + StatefulSets in a namespace."""
        k8s = K8sAdapter(K8sConfig())
        await k8s.connect()
        sqlite = SQLiteAdapter(_default_db_path())
        await sqlite.connect()
        ctx = DeployContext(
            k8s=k8s,
            prom=PromAdapter(PromConfig()),
            llm=LLMAdapter(LLMConfig.from_sources()),
            sqlite=sqlite,
        )
        try:
            return await _list_workloads_in_namespace(
                ctx.guard(needs=LIST_WORKLOADS_NEEDS), namespace
            )
        finally:
            await k8s.close()
            await sqlite.close()

    @server.tool(name="get_metric_trend")
    async def get_metric_trend_tool(promql: str, window: str = "30d") -> TimeSeries:
        """Fetch a PromQL range query with auto-chosen step, returns TimeSeries."""
        k8s = K8sAdapter(K8sConfig())
        await k8s.connect()
        sqlite = SQLiteAdapter(_default_db_path())
        await sqlite.connect()
        ctx = DeployContext(
            k8s=k8s,
            prom=PromAdapter(PromConfig()),
            llm=LLMAdapter(LLMConfig.from_sources()),
            sqlite=sqlite,
        )
        try:
            return await _get_metric_trend(ctx.guard(needs=GET_TREND_NEEDS), promql, window)
        finally:
            await k8s.close()
            await sqlite.close()

    @server.tool(name="get_inbound_traffic")
    async def get_inbound_traffic_tool(
        namespace: str, kind: str, name: str
    ) -> list[DependencyEdge]:
        """List upstream callers inferred from Prometheus traffic metrics."""
        k8s = K8sAdapter(K8sConfig())
        await k8s.connect()
        sqlite = SQLiteAdapter(_default_db_path())
        await sqlite.connect()
        ctx = DeployContext(
            k8s=k8s,
            prom=PromAdapter(PromConfig()),
            llm=LLMAdapter(LLMConfig.from_sources()),
            sqlite=sqlite,
        )
        try:
            return await _get_inbound_traffic(
                ctx.guard(needs=GET_INBOUND_NEEDS), namespace, kind, name
            )
        finally:
            await k8s.close()
            await sqlite.close()

    @server.tool(name="get_outbound_traffic")
    async def get_outbound_traffic_tool(
        namespace: str, kind: str, name: str
    ) -> list[DependencyEdge]:
        """List downstream callees inferred from Prometheus traffic metrics."""
        k8s = K8sAdapter(K8sConfig())
        await k8s.connect()
        sqlite = SQLiteAdapter(_default_db_path())
        await sqlite.connect()
        ctx = DeployContext(
            k8s=k8s,
            prom=PromAdapter(PromConfig()),
            llm=LLMAdapter(LLMConfig.from_sources()),
            sqlite=sqlite,
        )
        try:
            return await _get_outbound_traffic(
                ctx.guard(needs=GET_OUTBOUND_NEEDS), namespace, kind, name
            )
        finally:
            await k8s.close()
            await sqlite.close()

    @server.tool(name="record_deploy")
    async def record_deploy_tool(
        namespace: str,
        kind: str,
        name: str,
        revision: int,
        image: str,
        actor: str | None = None,
        commit_sha: str | None = None,
        source: str = "manual",
    ) -> DeployRecord:
        """Record a deploy event with K8s pre-snapshot into SQLite."""
        k8s = K8sAdapter(K8sConfig())
        await k8s.connect()
        sqlite = SQLiteAdapter(_default_db_path())
        await sqlite.connect()
        ctx = DeployContext(
            k8s=k8s,
            prom=PromAdapter(PromConfig()),
            llm=LLMAdapter(LLMConfig.from_sources()),
            sqlite=sqlite,
        )
        try:
            return await _record_deploy(
                ctx.guard(needs=RECORD_DEPLOY_NEEDS),
                namespace,
                kind,
                name,
                revision,
                image,
                actor=actor,
                commit_sha=commit_sha,
                source=DeploySource(source),
            )
        finally:
            await k8s.close()
            await sqlite.close()

    @server.tool(name="get_deploy_history")
    async def get_deploy_history_tool(
        namespace: str, kind: str, name: str, limit: int = 10
    ) -> list[DeployRecord]:
        """Fetch recent deploy records from SQLite, most-recent-first."""
        sqlite = SQLiteAdapter(_default_db_path())
        await sqlite.connect()
        k8s = K8sAdapter(K8sConfig())
        await k8s.connect()
        ctx = DeployContext(
            k8s=k8s,
            prom=PromAdapter(PromConfig()),
            llm=LLMAdapter(LLMConfig.from_sources()),
            sqlite=sqlite,
        )
        try:
            return await _get_deploy_history(
                ctx.guard(needs=GET_DEPLOY_HISTORY_NEEDS), namespace, kind, name, limit
            )
        finally:
            await k8s.close()
            await sqlite.close()

    @server.tool(name="get_rollback_history")
    async def get_rollback_history_tool(
        namespace: str, kind: str, name: str, limit: int = 10
    ) -> list[DeployRecord]:
        """Fetch rollback records (status=rolled_back) from SQLite, most-recent-first."""
        sqlite = SQLiteAdapter(_default_db_path())
        await sqlite.connect()
        k8s = K8sAdapter(K8sConfig())
        await k8s.connect()
        ctx = DeployContext(
            k8s=k8s,
            prom=PromAdapter(PromConfig()),
            llm=LLMAdapter(LLMConfig.from_sources()),
            sqlite=sqlite,
        )
        try:
            return await _get_rollback_history(
                ctx.guard(needs=GET_ROLLBACK_HISTORY_NEEDS), namespace, kind, name, limit
            )
        finally:
            await k8s.close()
            await sqlite.close()

    @server.tool(name="generate_risk_brief")
    async def generate_risk_brief_tool(
        namespace: str,
        kind: str,
        name: str,
        target_image: str,
    ) -> RiskBrief:
        """Generate an AI-synthesised RiskBrief for a proposed image change."""
        k8s = K8sAdapter(K8sConfig())
        await k8s.connect()
        sqlite = SQLiteAdapter(_default_db_path())
        await sqlite.connect()
        ctx = DeployContext(
            k8s=k8s,
            prom=PromAdapter(PromConfig()),
            llm=LLMAdapter(LLMConfig.from_sources()),
            sqlite=sqlite,
        )
        try:
            return await _generate_risk_brief(
                ctx.guard(needs=GENERATE_RISK_BRIEF_NEEDS), namespace, kind, name, target_image
            )
        finally:
            await k8s.close()
            await sqlite.close()

    return server


def run_stdio() -> None:
    build_server().run()
