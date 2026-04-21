from __future__ import annotations

import os
from pathlib import Path

from fastmcp import FastMCP

from deploy_intel.adapters.k8s import K8sAdapter, K8sConfig
from deploy_intel.adapters.llm import LLMAdapter, LLMConfig
from deploy_intel.adapters.prom import PromAdapter, PromConfig
from deploy_intel.adapters.sqlite import SQLiteAdapter
from deploy_intel.core.context import DeployContext
from deploy_intel.core.models import DependencyEdge, TimeSeries, WorkloadSnapshot
from deploy_intel.tools.get_inbound_traffic import NEEDS as GET_INBOUND_NEEDS
from deploy_intel.tools.get_inbound_traffic import get_inbound_traffic as _get_inbound_traffic
from deploy_intel.tools.get_metric_trend import NEEDS as GET_TREND_NEEDS
from deploy_intel.tools.get_metric_trend import get_metric_trend as _get_metric_trend
from deploy_intel.tools.get_outbound_traffic import NEEDS as GET_OUTBOUND_NEEDS
from deploy_intel.tools.get_outbound_traffic import get_outbound_traffic as _get_outbound_traffic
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

    return server


def run_stdio() -> None:
    build_server().run()
