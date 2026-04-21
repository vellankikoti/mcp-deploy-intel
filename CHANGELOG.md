# Changelog

All notable changes to this project will be documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.2.0] — 2026-04-21

### Added
- Tool: `get_metric_trend(promql, window)` — range PromQL query with auto-step, returns TimeSeries.
- Tool: `get_inbound_traffic(ns, kind, name)` — upstream callers inferred from Prom.
- Tool: `get_outbound_traffic(ns, kind, name)` — downstream callees inferred from Prom.
- Models: `TimeSeries`, `DependencyEdge`.
- CLI + MCP surfaces for all 3 new tools.

## [0.1.0] — 2026-04-21 — walking skeleton

### Added
- Project scaffolding — Python 3.11, `uv`, Typer CLI, FastMCP 3.x MCP server.
- Adapters: `K8sAdapter` (read-cache + PDB/HPA helpers), `PromAdapter`, `LLMAdapter` (litellm + instructor + offline fallback via `DEPLOY_INTEL_OFFLINE`), `SQLiteAdapter` (aiosqlite + forward-only migrations).
- Core: `DeployContext` + `GuardedContext` capability gate; core pydantic models (`WorkloadRef`, `WorkloadSnapshot`, `K8sEvent`, `Target`).
- Schema: SQLite DDL for `deploys`, `dependency_cache`, `schema_version` (Plans 3+ use it).
- Tools: `get_workload` (K8s only, with recent events); `list_workloads_in_namespace` (K8s only, inventory).
- Renderers: JSON + Markdown for tool outputs.
- Testing: 18 unit + 3 golden (kind) + 1 integration + 1 MCP stdio contract + 1 helm lint + 4 action metadata.
- Packaging: multi-arch Dockerfile (non-root, kubectl bundled), Helm chart skeleton (RBAC read-only), composite GitHub Action.
- Release pipeline: cosign keyless sign + CycloneDX SBOM attached to GitHub Release.
- OpenTelemetry spans on each tool.
