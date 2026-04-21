# Changelog

All notable changes to this project will be documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [1.0.0] — 2026-04-21 — production-ready

### Added
- Helm chart: Deployment with watcher + evaluator containers sharing a PVC-mounted SQLite database; minimal cluster-scoped read-only RBAC; non-root containers.
- Cluster matrix CI: workflow_dispatch + weekly Pulumi-spun EKS/GKE/AKS validation.
- Workshop doc: 4-module hands-on path.
- Production/Stable classifier in pyproject.

### Notes
- Chart `appVersion` now `1.0.0`; chart `version` stays at `0.1.0` (first stable chart).

## [0.6.0] — 2026-04-20

### Added
- Tool: `generate_risk_brief(ns, kind, name, target_image)` — the 9th tool and final MVP piece. Fans out in parallel to `get_workload`, `get_metric_trend`, `get_inbound_traffic`, `get_deploy_history`, and `get_rollback_history`; assembles an evidence dict; calls the LLM via `instructor` for a structured `_BriefLLMOutput`; falls back deterministically (rule-based risk scoring) when the LLM is offline or errors.
- Model: `RiskBrief` pydantic model — `ref`, `target_image`, `overall_risk` (low/medium/high/blocker/unknown), `reasons`, `dependency_risks`, `historical_signals`, `recommendations`, `evidence`.
- CLI subcommand: `deploy-intel risk-brief <ns>/<kind>/<name> --target-image <img> [--prom-url] [--llm-provider] [--llm-base-url] [--llm-api-key] [--no-llm] [--db-path] [--format]`.
- MCP tool: `generate_risk_brief` shim (9 tools registered total — MVP tool-set complete).
- Unit tests (6): offline fallback → unknown risk; LLM success → parsed brief; LLM error → deterministic fallback; rollback history → high risk; degraded replicas → medium risk; NEEDS assertion.

## [0.5.0] — 2026-04-20

### Added
- Evaluator: `run_evaluator(ctx, window_s, interval_s, shutdown)` — async scoring loop that picks up deploys older than `window_s` seconds, fetches a post-snapshot, optionally queries Prometheus error rates, and writes `evaluated_at`, `post_snapshot_json`, `prom_error_rate_before/after`, `status`, and `evaluation_notes` back to SQLite.
- Scoring rules: `ROLLED_BACK` if current generation < recorded revision or workload is gone; `DEGRADED` if Prom error rate doubled above 0.01 threshold or `replicas_ready < replicas_desired`; `UNKNOWN` if no Prom and no replica signal; `SUCCESS` otherwise.
- CLI subcommand `deploy-intel evaluate [--window-s N] [--interval-s N] [--context CTX] [--kubeconfig PATH] [--prom-url URL] [--db-path PATH]` — registers `SIGINT`/`SIGTERM` handlers and delegates to `run_evaluator`.
- Integration test `tests/integration/test_evaluator_scores_deploys.py`: applies `pause-app`, records a deploy, back-dates `recorded_at`, runs evaluator with `window_s=3`, and asserts `status=SUCCESS`.
- Unit tests (4): `test_score_rolled_back_when_generation_went_backwards`, `test_score_degraded_when_prom_error_rate_doubles`, `test_score_success_when_replicas_all_ready`, `test_score_degraded_when_replicas_short`.

## [0.4.0] — 2026-04-20

### Added
- Watcher: `run_watcher(ctx, namespaces, shutdown)` — async informer loop that streams `Deployment` and `StatefulSet` events via `kubernetes_asyncio.Watch`, deduplicates by `(uid, generation)`, and inserts a `DeployRecord` row per new rollout with `source=watch`.
- Backoff: exponential 1→60 s reconnect delay (`_BACKOFF_SEQ`); `asyncio.timeout()` pattern ensures shutdown is honoured during backoff sleep.
- CLI subcommand `deploy-intel watch [--namespace NS] [--context CTX] [--kubeconfig PATH] [--db-path PATH]` — registers `SIGINT`/`SIGTERM` handlers and delegates to `run_watcher`.
- Integration test `tests/integration/test_watcher_captures_rollout.py`: applies `pause-app` manifest to kind cluster and asserts a row appears in `deploys` within 30 s (skipped in unit CI gate via `@pytest.mark.integration`).
- Unit tests (4): `test_new_generation_creates_deploy_record`, `test_duplicate_generation_deduped`, `test_shutdown_event_stops_loop`, `test_backoff_respects_shutdown`.

## [0.3.0] — 2026-04-21

### Added
- Tool: `record_deploy(ns, kind, name, revision, image, *, actor, commit_sha, source)` — captures K8s pre-snapshot and persists a deploy record to SQLite with `status=in_progress`.
- Tool: `get_deploy_history(ns, kind, name, limit)` — returns most-recent-first deploy records from SQLite.
- Tool: `get_rollback_history(ns, kind, name, limit)` — returns rolled-back deploys from SQLite.
- Models: `DeploySource`, `DeployStatus`, `DeployRecord`.
- SQLite migration v2: adds `revision`, `commit_sha`, `actor`, `evaluation_notes`, `pre_snapshot_json`, `post_snapshot_json`, `prom_error_rate_before`, `prom_error_rate_after` columns.
- CLI subcommands: `record-deploy`, `get-deploy-history`, `get-rollback-history`.
- MCP tools: `record_deploy`, `get_deploy_history`, `get_rollback_history` (8 total).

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
