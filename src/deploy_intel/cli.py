from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import typer

from deploy_intel.adapters.k8s import K8sAdapter, K8sConfig
from deploy_intel.adapters.llm import LLMAdapter, LLMConfig
from deploy_intel.adapters.prom import PromAdapter, PromConfig
from deploy_intel.adapters.sqlite import SQLiteAdapter
from deploy_intel.core.context import DeployContext
from deploy_intel.reports.json import render_json
from deploy_intel.reports.markdown import render_markdown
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
    list_workloads_in_namespace as _list_workloads_in_namespace,
)

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Kubernetes deployment intelligence — typed query tools + AI risk briefs.",
)


def _default_db_path() -> str:
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return str(Path(base) / "deploy-intel" / "history.db")


def _render(model: object, fmt: str) -> str:
    from pydantic import BaseModel

    if not isinstance(model, BaseModel):
        raise TypeError(f"expected BaseModel, got {type(model)}")
    if fmt == "json":
        return render_json(model)
    if fmt in ("md", "markdown"):
        return render_markdown(model)
    raise typer.BadParameter(f"unknown format: {fmt}")


async def _build_ctx(
    *,
    context: str | None = None,
    kubeconfig: str | None = None,
    prom_url: str | None = None,
    llm_provider: str | None = None,
    llm_base_url: str | None = None,
    llm_api_key: str | None = None,
    offline: bool = False,
    db_path: str | None = None,
) -> DeployContext:
    k8s = K8sAdapter(K8sConfig(context=context, kubeconfig=kubeconfig))
    await k8s.connect()
    prom = PromAdapter(PromConfig(base_url=prom_url))
    llm = LLMAdapter(
        LLMConfig.from_sources(
            cli_provider=llm_provider,
            cli_base_url=llm_base_url,
            cli_api_key=llm_api_key,
            cli_offline=offline or None,
        )
    )
    sqlite = SQLiteAdapter(db_path or _default_db_path())
    await sqlite.connect()
    return DeployContext(k8s=k8s, prom=prom, llm=llm, sqlite=sqlite)


@app.command("get-workload")
def get_workload_cmd(
    target: str = typer.Argument(..., help="namespace/kind/name"),
    context: str | None = typer.Option(None, "--context"),
    kubeconfig: str | None = typer.Option(None, "--kubeconfig"),
    fmt: str = typer.Option("json", "--format", "-f"),
) -> None:
    """Fetch a workload snapshot with recent events."""
    try:
        ns, kind, name = target.split("/")
    except ValueError as exc:
        typer.echo(f"error: target must be namespace/kind/name ({exc})", err=True)
        raise typer.Exit(3) from exc

    async def _go() -> int:
        ctx = await _build_ctx(context=context, kubeconfig=kubeconfig)
        try:
            result = await _get_workload(ctx.guard(needs=GET_WORKLOAD_NEEDS), ns, kind, name)
            sys.stdout.write(_render(result, fmt))
            return 0
        finally:
            await ctx.k8s.close()
            await ctx.sqlite.close()

    raise typer.Exit(asyncio.run(_go()))


@app.command("list-workloads-in-namespace")
def list_workloads_cmd(
    namespace: str = typer.Argument(..., help="Kubernetes namespace"),
    context: str | None = typer.Option(None, "--context"),
    kubeconfig: str | None = typer.Option(None, "--kubeconfig"),
    fmt: str = typer.Option("json", "--format", "-f"),
) -> None:
    """List Deployments + StatefulSets in a namespace with readiness counts."""

    async def _go() -> int:
        ctx = await _build_ctx(context=context, kubeconfig=kubeconfig)
        try:
            result = await _list_workloads_in_namespace(
                ctx.guard(needs=LIST_WORKLOADS_NEEDS), namespace
            )
            sys.stdout.write(_render(result, fmt))
            return 0
        finally:
            await ctx.k8s.close()
            await ctx.sqlite.close()

    raise typer.Exit(asyncio.run(_go()))


@app.command("get-metric-trend")
def get_metric_trend_cmd(
    promql: str = typer.Argument(..., help="PromQL expression"),
    window: str = typer.Option("30d", "--window", "-w", help="Look-back window (e.g. 1h, 7d, 30d)"),
    prom_url: str | None = typer.Option(None, "--prom-url"),
    fmt: str = typer.Option("json", "--format", "-f"),
) -> None:
    """Fetch a PromQL range query with auto-chosen step."""

    async def _go() -> int:
        ctx = await _build_ctx(prom_url=prom_url)
        try:
            result = await _get_metric_trend(ctx.guard(needs=GET_TREND_NEEDS), promql, window)
            sys.stdout.write(_render(result, fmt))
            return 0
        finally:
            await ctx.k8s.close()
            await ctx.sqlite.close()

    raise typer.Exit(asyncio.run(_go()))


@app.command("get-inbound-traffic")
def get_inbound_traffic_cmd(
    target: str = typer.Argument(..., help="namespace/kind/name"),
    prom_url: str | None = typer.Option(None, "--prom-url"),
    fmt: str = typer.Option("json", "--format", "-f"),
) -> None:
    """List upstream callers inferred from Prometheus traffic metrics."""
    try:
        ns, kind, name = target.split("/")
    except ValueError as exc:
        typer.echo(f"error: target must be namespace/kind/name ({exc})", err=True)
        raise typer.Exit(3) from exc

    async def _go() -> int:
        ctx = await _build_ctx(prom_url=prom_url)
        try:
            result = await _get_inbound_traffic(ctx.guard(needs=GET_INBOUND_NEEDS), ns, kind, name)
            for edge in result:
                sys.stdout.write(_render(edge, fmt) + "\n")
            return 0
        finally:
            await ctx.k8s.close()
            await ctx.sqlite.close()

    raise typer.Exit(asyncio.run(_go()))


@app.command("get-outbound-traffic")
def get_outbound_traffic_cmd(
    target: str = typer.Argument(..., help="namespace/kind/name"),
    prom_url: str | None = typer.Option(None, "--prom-url"),
    fmt: str = typer.Option("json", "--format", "-f"),
) -> None:
    """List downstream callees inferred from Prometheus traffic metrics."""
    try:
        ns, kind, name = target.split("/")
    except ValueError as exc:
        typer.echo(f"error: target must be namespace/kind/name ({exc})", err=True)
        raise typer.Exit(3) from exc

    async def _go() -> int:
        ctx = await _build_ctx(prom_url=prom_url)
        try:
            result = await _get_outbound_traffic(
                ctx.guard(needs=GET_OUTBOUND_NEEDS), ns, kind, name
            )
            for edge in result:
                sys.stdout.write(_render(edge, fmt) + "\n")
            return 0
        finally:
            await ctx.k8s.close()
            await ctx.sqlite.close()

    raise typer.Exit(asyncio.run(_go()))


@app.command("serve-mcp")
def serve_mcp() -> None:
    """Run the MCP stdio server."""
    from deploy_intel.mcp_server import run_stdio

    run_stdio()


if __name__ == "__main__":
    app()
