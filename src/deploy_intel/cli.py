from __future__ import annotations

import asyncio
import contextlib
import os
import sys
from pathlib import Path

import typer

from deploy_intel.adapters.k8s import K8sAdapter, K8sConfig
from deploy_intel.adapters.llm import LLMAdapter, LLMConfig
from deploy_intel.adapters.prom import PromAdapter, PromConfig
from deploy_intel.adapters.sqlite import SQLiteAdapter
from deploy_intel.core.context import DeployContext
from deploy_intel.core.models import DeploySource
from deploy_intel.reports.json import render_json
from deploy_intel.reports.markdown import render_markdown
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
    list_workloads_in_namespace as _list_workloads_in_namespace,
)
from deploy_intel.tools.record_deploy import NEEDS as RECORD_DEPLOY_NEEDS
from deploy_intel.tools.record_deploy import record_deploy as _record_deploy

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


@app.command("record-deploy")
def record_deploy_cmd(
    target: str = typer.Argument(..., help="namespace/kind/name"),
    revision: int = typer.Option(..., "--revision", "-r", help="Deploy revision number"),
    image: str = typer.Option(..., "--image", "-i", help="Container image (with tag)"),
    actor: str | None = typer.Option(None, "--actor", help="Who triggered this deploy"),
    commit_sha: str | None = typer.Option(None, "--commit-sha", help="Git commit SHA"),
    fmt: str = typer.Option("json", "--format", "-f"),
) -> None:
    """Record a deploy event — captures K8s pre-snapshot into SQLite."""
    try:
        ns, kind, name = target.split("/")
    except ValueError as exc:
        typer.echo(f"error: target must be namespace/kind/name ({exc})", err=True)
        raise typer.Exit(3) from exc

    async def _go() -> int:
        ctx = await _build_ctx()
        try:
            result = await _record_deploy(
                ctx.guard(needs=RECORD_DEPLOY_NEEDS),
                ns,
                kind,
                name,
                revision,
                image,
                actor=actor,
                commit_sha=commit_sha,
                source=DeploySource.MANUAL,
            )
            sys.stdout.write(_render(result, fmt))
            return 0
        finally:
            await ctx.k8s.close()
            await ctx.sqlite.close()

    raise typer.Exit(asyncio.run(_go()))


@app.command("get-deploy-history")
def get_deploy_history_cmd(
    target: str = typer.Argument(..., help="namespace/kind/name"),
    limit: int = typer.Option(10, "--limit", "-n", help="Maximum rows to return"),
    fmt: str = typer.Option("json", "--format", "-f"),
) -> None:
    """Fetch recent deploy records from SQLite, most-recent-first."""
    try:
        ns, kind, name = target.split("/")
    except ValueError as exc:
        typer.echo(f"error: target must be namespace/kind/name ({exc})", err=True)
        raise typer.Exit(3) from exc

    async def _go() -> int:
        ctx = await _build_ctx()
        try:
            results = await _get_deploy_history(
                ctx.guard(needs=GET_DEPLOY_HISTORY_NEEDS), ns, kind, name, limit
            )
            for rec in results:
                sys.stdout.write(_render(rec, fmt) + "\n")
            return 0
        finally:
            await ctx.k8s.close()
            await ctx.sqlite.close()

    raise typer.Exit(asyncio.run(_go()))


@app.command("get-rollback-history")
def get_rollback_history_cmd(
    target: str = typer.Argument(..., help="namespace/kind/name"),
    limit: int = typer.Option(10, "--limit", "-n", help="Maximum rows to return"),
    fmt: str = typer.Option("json", "--format", "-f"),
) -> None:
    """Fetch rollback records (status=rolled_back) from SQLite, most-recent-first."""
    try:
        ns, kind, name = target.split("/")
    except ValueError as exc:
        typer.echo(f"error: target must be namespace/kind/name ({exc})", err=True)
        raise typer.Exit(3) from exc

    async def _go() -> int:
        ctx = await _build_ctx()
        try:
            results = await _get_rollback_history(
                ctx.guard(needs=GET_ROLLBACK_HISTORY_NEEDS), ns, kind, name, limit
            )
            for rec in results:
                sys.stdout.write(_render(rec, fmt) + "\n")
            return 0
        finally:
            await ctx.k8s.close()
            await ctx.sqlite.close()

    raise typer.Exit(asyncio.run(_go()))


@app.command("watch")
def watch_cmd(
    namespace: list[str] = typer.Option([], "--namespace", "-n"),
    context: str | None = typer.Option(None, "--context"),
    kubeconfig: str | None = typer.Option(None, "--kubeconfig"),
    db_path: str | None = typer.Option(None, "--db-path"),
) -> None:
    """Watch cluster deployments; auto-record each new generation."""
    import signal

    from deploy_intel.watcher import run_watcher

    async def _go() -> int:
        ctx = await _build_ctx(context=context, kubeconfig=kubeconfig, db_path=db_path)
        shutdown = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            with contextlib.suppress(NotImplementedError):
                loop.add_signal_handler(sig, shutdown.set)
        typer.echo(
            f"watch started, PID={__import__('os').getpid()}, namespaces={namespace or 'all'}"
        )
        try:
            await run_watcher(ctx, namespace or None, shutdown)
            return 0
        finally:
            await ctx.k8s.close()
            await ctx.sqlite.close()

    raise typer.Exit(asyncio.run(_go()))


@app.command("evaluate")
def evaluate_cmd(
    window_s: int = typer.Option(
        600, "--window-s", help="Seconds a deploy must be old before scoring"
    ),
    interval_s: float = typer.Option(
        60.0, "--interval-s", help="Seconds between evaluation passes"
    ),
    context: str | None = typer.Option(None, "--context"),
    kubeconfig: str | None = typer.Option(None, "--kubeconfig"),
    prom_url: str | None = typer.Option(None, "--prom-url"),
    db_path: str | None = typer.Option(None, "--db-path"),
) -> None:
    """Score pending deploys: ROLLED_BACK / DEGRADED / SUCCESS / UNKNOWN."""
    import signal

    from deploy_intel.evaluator import run_evaluator

    async def _go() -> int:
        ctx = await _build_ctx(
            context=context,
            kubeconfig=kubeconfig,
            prom_url=prom_url,
            db_path=db_path,
        )
        shutdown = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            with contextlib.suppress(NotImplementedError):
                loop.add_signal_handler(sig, shutdown.set)
        typer.echo(
            f"evaluate started, PID={__import__('os').getpid()}, "
            f"window_s={window_s}, interval_s={interval_s}"
        )
        try:
            await run_evaluator(ctx, window_s=window_s, interval_s=interval_s, shutdown=shutdown)
            return 0
        finally:
            await ctx.k8s.close()
            await ctx.sqlite.close()

    raise typer.Exit(asyncio.run(_go()))


@app.command("risk-brief")
def risk_brief_cmd(
    target: str = typer.Argument(..., help="namespace/kind/name"),
    target_image: str = typer.Option(..., "--target-image", help="Proposed image ref."),
    context: str | None = typer.Option(None, "--context"),
    kubeconfig: str | None = typer.Option(None, "--kubeconfig"),
    prom_url: str | None = typer.Option(None, "--prom-url"),
    llm_provider: str | None = typer.Option(None, "--llm-provider"),
    llm_base_url: str | None = typer.Option(None, "--llm-base-url"),
    llm_api_key: str | None = typer.Option(None, "--llm-api-key"),
    offline: bool = typer.Option(False, "--no-llm"),
    db_path: str | None = typer.Option(None, "--db-path"),
    fmt: str = typer.Option("json", "--format", "-f"),
) -> None:
    """Generate an AI-synthesised RiskBrief for a proposed image change."""
    ns, kind, name = target.split("/")

    async def _go() -> int:
        ctx = await _build_ctx(
            context=context,
            kubeconfig=kubeconfig,
            prom_url=prom_url,
            llm_provider=llm_provider,
            llm_base_url=llm_base_url,
            llm_api_key=llm_api_key,
            offline=offline,
            db_path=db_path,
        )
        from deploy_intel.tools.generate_risk_brief import NEEDS as RB_NEEDS
        from deploy_intel.tools.generate_risk_brief import generate_risk_brief

        try:
            result = await generate_risk_brief(
                ctx.guard(needs=RB_NEEDS), ns, kind, name, target_image
            )
            sys.stdout.write(_render(result, fmt))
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
