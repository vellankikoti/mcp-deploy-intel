# mcp-deploy-intel — Design Spec

- **Date:** 2026-04-21
- **Project:** 03-mcp-deploy-intel (second of four conference MCP projects)
- **Sibling project:** `mcp-prod-readiness` v1.0.1 — same stack, same release pipeline, same testing pyramid. Patterns carry over; `Check` ABC does **not**.
- **Status:** Approved for implementation planning
- **Prior art reused:** `mcp-prod-readiness` scaffolding (adapters, renderers, Typer CLI, FastMCP server, golden kind harness, Helm chart shape, release workflow, GitHub Action template).

## 1. Purpose & Vision

Give a team (or a Claude agent) **typed, composable primitives for reasoning about a Kubernetes deployment before it ships**, plus one LLM-using synthesis tool that produces a structured `RiskBrief`. Unlike prod-readiness (audits current posture), deploy-intel audits *proposed change* and *history of change*.

The core value is **the data plane**: 8 raw query tools covering cluster state, metrics history, and a persisted deploy log. The 9th tool, `generate_risk_brief`, composes the other 8 into an LLM-synthesised risk assessment. Users call the 9 tools individually from Claude Desktop or via CLI, OR have the LLM brief them.

**Non-goals for v1:**
- Writing changes to the cluster. Deploy-intel is read-only against K8s.
- Running policy / approval gates. It informs humans; it doesn't block deploys.
- Multi-cluster federation in a single history file. One SQLite DB per cluster context.
- Capturing `Job` / `CronJob` / `DaemonSet` rollouts. Only `Deployment` + `StatefulSet` for v1.

## 2. Delivery Goals

- Shipped as CLI + MCP server (same dual-surface model as prod-readiness).
- Production-grade utility: Helm chart (in-cluster Deployment running watcher+evaluator), GitHub Action, cosign-signed image, CycloneDX SBOM.
- Phased SemVer releases `v0.1.0 → v1.0.0` across ~7 plans. Each plan ends in a tagged release.
- Workshop-friendly: runs on a local kind cluster with no Prom; users add Prom for richer scoring.

## 3. Technical Stack

- **Language:** Python 3.11+, async-first (`asyncio`, `kubernetes_asyncio`, `httpx`, `aiosqlite`).
- **MCP framework:** FastMCP 3.x (stdio transport).
- **CLI framework:** Typer.
- **Data models:** pydantic v2.
- **LLM access:** `litellm` + `instructor` for typed structured output. Provider-agnostic.
- **Observability:** OpenTelemetry (OTLP export when configured; no-op otherwise).
- **Packaging:** PyPI (`mcp-deploy-intel`), multi-arch OCI (`ghcr.io/<you>/mcp-deploy-intel`), Helm chart (`charts/deploy-intel/`), GitHub Action (repo-root `action.yml`).

## 4. Architecture

### 4.1 Repository layout

```
deploy-intel/
├─ src/deploy_intel/
│  ├─ adapters/
│  │  ├─ k8s.py      # lifted from prod-readiness
│  │  ├─ prom.py     # lifted
│  │  ├─ llm.py      # lifted
│  │  └─ sqlite.py   # NEW: aiosqlite + schema migrations
│  ├─ core/
│  │  ├─ context.py  # DeployContext + capability guard
│  │  ├─ models.py   # pydantic DTOs
│  │  ├─ schema.py   # DDL + forward-only migrations
│  │  └─ tracing.py  # OTel tracer (lifted)
│  ├─ tools/
│  │  ├─ get_workload.py
│  │  ├─ list_workloads_in_namespace.py
│  │  ├─ get_metric_trend.py
│  │  ├─ get_inbound_traffic.py
│  │  ├─ get_outbound_traffic.py
│  │  ├─ record_deploy.py
│  │  ├─ get_deploy_history.py
│  │  ├─ get_rollback_history.py
│  │  └─ generate_risk_brief.py
│  ├─ watcher.py     # K8s informer → record_deploy(source=watch)
│  ├─ evaluator.py   # Outcome scoring + post-snapshot capture
│  ├─ mcp_server.py  # FastMCP: 9 tools
│  └─ cli.py         # Typer: 9 subcommands + watch + evaluate + serve-mcp
└─ tests/ (unit / golden / integration / mcp — same pyramid as prod-readiness)
```

### 4.2 Data flow — `get_workload` (simplest)
1. CLI (or MCP call) → `DeployContext.build(kubeconfig, prom_url, llm_config, db_path)`.
2. `ctx.guard(needs=frozenset({Capability.K8S}))` returns a guarded view; other adapters raise `PermissionError` on access.
3. `get_workload(ctx_guarded, namespace, kind, name) → WorkloadSnapshot`.
4. CLI renders `WorkloadSnapshot` as JSON (default) or Markdown.

### 4.3 Data flow — `generate_risk_brief` (composite)
1. Call resolves to `tools/generate_risk_brief.py`.
2. Inside, fan out the 8 primitive tools concurrently via `asyncio.gather`:
   - current `get_workload`
   - last 30 days metric trend for the workload's PromQL (CPU, memory, rps, error rate)
   - inbound + outbound dependency edges
   - last 5 deploy records + last rollback record
3. Bundle the 4 dicts into a prompt and ask `ctx.llm.structured(prompt, response_model=RiskBrief)`.
4. If LLM is offline, fall back to a deterministic `RiskBrief` with `overall_risk="unknown"` + a reasons list derived from the raw evidence (replicas_jump > N ⇒ "medium"; recent rollback ⇒ "high"; etc.). Never errors.

### 4.4 Watcher (`deploy-intel watch`)
Long-running process. Opens a `kubernetes_asyncio.watch.Watch` on `Deployments` + `StatefulSets` (cluster-wide unless `--namespace` given). Dedup by `(uid, generation)`. On new generation, captures a `WorkloadSnapshot` as `pre_snapshot`, writes a `DeployRecord(source="watch", status="in_progress", evaluated_at=None)`. Reconnects on `TIMEOUT`/`GONE` events with exponential backoff (1s → 2s → 4s → ... cap 60s). No leader election in v1 — the Helm chart runs a single replica.

### 4.5 Evaluator (`deploy-intel evaluate`)
Long-running process. Loop with 60s sleep. Each tick:
1. `SELECT * FROM deploys WHERE evaluated_at IS NULL AND recorded_at < now() - window` (default window = 10 min).
2. For each row: call `get_workload` for a fresh snapshot (`post_snapshot`). If Prom available, query error-rate for 5m before recording vs. 5m after window. Score:
   - `prom_error_rate_after > 2 * prom_error_rate_before` AND > 1%/s absolute → `DEGRADED`.
   - `replicas_ready < replicas_desired` after 2× window → `DEGRADED`.
   - `generation` moved backwards (rollback) → `ROLLED_BACK`.
   - Everything else → `SUCCESS`.
   - Prom absent AND no pods-ready signal available → `UNKNOWN`.
3. `UPDATE deploys SET status=?, post_snapshot_json=?, evaluated_at=?, evaluation_notes=? WHERE id=?`.

### 4.6 Capability gating
Same pattern as prod-readiness. `DeployContext.guard(needs=frozenset({...}))` returns a `GuardedContext` that raises `PermissionError` when a tool touches an undeclared adapter. Each tool declares its `NEEDS` at module level; the CLI and MCP shims pass it when constructing the guarded view.

## 5. Data Model (pydantic) — abbreviated

See `core/models.py` in the implementation. Key types:

- `WorkloadRef` (frozen): `kind`, `namespace`, `name`.
- `WorkloadSnapshot`: pod-spec-relevant fields + recent events.
- `K8sEvent`: type, reason, message, count, last_seen.
- `TimeSeries`: promql, start/end/step, samples.
- `DependencyEdge`: direction, local `WorkloadRef`, remote coords, protocol, p95/rps.
- `DeployRecord`: full deploy history row.
- `RiskBrief`: `overall_risk` + reasons + dependency_risks + historical_signals + recommendations + evidence.

## 6. SQLite Schema

Three tables managed by a forward-only migration runner (`core/schema.py`). Timestamps as ISO-8601 UTC strings.

```sql
CREATE TABLE schema_version (version INTEGER PRIMARY KEY);

CREATE TABLE deploys (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  recorded_at TEXT NOT NULL,
  source TEXT NOT NULL,
  kind TEXT NOT NULL,
  namespace TEXT NOT NULL,
  name TEXT NOT NULL,
  uid TEXT NOT NULL,
  revision INTEGER NOT NULL,
  image TEXT NOT NULL,
  commit_sha TEXT,
  actor TEXT,
  status TEXT NOT NULL,
  evaluated_at TEXT,
  evaluation_notes TEXT,
  pre_snapshot_json TEXT,
  post_snapshot_json TEXT,
  prom_error_rate_before REAL,
  prom_error_rate_after REAL
);
CREATE INDEX idx_deploys_ref ON deploys(kind, namespace, name);
CREATE INDEX idx_deploys_status ON deploys(status);
CREATE INDEX idx_deploys_pending_eval
  ON deploys(evaluated_at) WHERE evaluated_at IS NULL;

CREATE TABLE dependency_cache (
  local_kind TEXT NOT NULL,
  local_namespace TEXT NOT NULL,
  local_name TEXT NOT NULL,
  direction TEXT NOT NULL,
  captured_at TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  PRIMARY KEY (local_kind, local_namespace, local_name, direction)
);
```

## 7. The 9 Tools

| # | Tool | Needs | Purpose (one line) |
|---|---|---|---|
| 1 | `get_workload` | K8S | Full snapshot of one workload incl. recent events. |
| 2 | `list_workloads_in_namespace` | K8S | Quick inventory + ready/desired counts. |
| 3 | `get_metric_trend` | K8S+PROM | PromQL over a range; returns `TimeSeries`. |
| 4 | `get_inbound_traffic` | K8S+PROM | Upstream callers inferred from `http_requests_total{destination_*}`. |
| 5 | `get_outbound_traffic` | K8S+PROM | Downstream callees inferred symmetrically. |
| 6 | `record_deploy` | K8S+SQLITE | Write a `DeployRecord(source="manual")`. |
| 7 | `get_deploy_history` | SQLITE | Last N deploys for a workload. |
| 8 | `get_rollback_history` | SQLITE | Last N `ROLLED_BACK` deploys for a workload. |
| 9 | `generate_risk_brief` | K8S+PROM+SQLITE+LLM | Fan out 1/3/4/5/7; LLM synthesises `RiskBrief`. Offline → deterministic brief. |

## 8. Surfaces

### CLI (Typer) — 1:1 with tools plus lifecycle
- `deploy-intel get-workload <ns>/<kind>/<name>` etc. for each of the 8 raw tools.
- `deploy-intel risk-brief <ns>/<kind>/<name> --target-image <img>` for tool 9.
- `deploy-intel watch` — starts the watcher.
- `deploy-intel evaluate` — starts the evaluator.
- `deploy-intel serve-mcp` — starts the MCP stdio server.

Shared flags: `--context`, `--kubeconfig`, `--prom-url`, `--db-path`, `--llm-provider`, `--llm-base-url`, `--llm-api-key`, `--no-llm`, `--format json|md|html`, `--output FILE`.

### MCP server (FastMCP 3.x)
Nine tools exposed, one per raw/composite tool. Names match the CLI subcommands (snake-case in Python, same in MCP tool registration).

### Helm chart — in-cluster Deployment mode
A single `Deployment` runs `deploy-intel watch`. A sidecar container runs `deploy-intel evaluate` on a 60s loop. Both share a PVC at `/var/lib/deploy-intel/history.db`. RBAC: cluster-scoped read on Deployments+StatefulSets+Pods+Events+Services; no writes.

## 9. LLM Configuration

Identical to prod-readiness. `litellm` via provider strings (`anthropic/...`, `openai/...`, `ollama/...`), flag/env precedence, Ollama auto-detect when unconfigured, `--no-llm`/`PROD_READINESS_OFFLINE` equivalent (`DEPLOY_INTEL_OFFLINE=1`). `generate_risk_brief` uses `instructor.from_litellm` to coerce the response into `RiskBrief` pydantic.

## 10. Testing

Four-layer pyramid mirrored from prod-readiness:

1. **Unit** (`tests/unit/`): each tool's pure function tested with a mocked `DeployContext`. Each tool ≥ 3 tests covering happy / adapter-missing / adapter-errors paths.
2. **Golden** (`tests/golden/<tool_name>/<scenario>/{input.yaml, expected.json}`): kind-ephemeral scenarios; per-tool isolation (`pytest -m golden -k "<tool>"`) for reliability on macOS.
3. **Integration** (`tests/integration/`): CLI subprocess against kind; asserts end-to-end round-trip for one happy workload.
4. **MCP stdio contract** (`tests/mcp/`): spawn `cli serve-mcp`, send JSON-RPC `initialize` + `tools/list`, assert all 9 tool names returned.

Watcher + evaluator additionally get **unit tests** using a fake `Watch` iterator and a frozen clock; **integration** tests that launch the process against a kind cluster, apply a manifest, and assert a row lands in SQLite within 30s.

## 11. Observability of the Tool Itself

OTel spans per tool call: attributes `tool.name`, `tool.args_hash`, `duration_ms`, `status`, `llm_tokens` (when applicable). OTLP export enabled when `OTEL_EXPORTER_OTLP_ENDPOINT` is set.

## 12. Release & Versioning

SemVer. `0.x.y` until all 9 tools + watcher + evaluator pass their golden suites on kind + EKS + GKE + AKS; then `1.0.0`. Keep-a-Changelog. GitHub Release on tag: PyPI publish → multi-arch image → cosign keyless sign → CycloneDX SBOM.

Phase milestones:
- `v0.1.0` — Walking skeleton + first 2 K8s-only tools + CLI + MCP + golden harness.
- `v0.2.0` — 3 Prom-using tools.
- `v0.3.0` — SQLite schema + 3 history tools.
- `v0.4.0` — Watcher (auto-capture).
- `v0.5.0` — Evaluator (outcome scoring).
- `v0.6.0` — `generate_risk_brief` (LLM synthesis).
- `v1.0.0` — Helm chart + GitHub Action + cluster matrix + cosign/SBOM + workshop doc.

## 13. Workshop Path (1–3 hr)

1. **30 min** — Run `deploy-intel get-workload` / `list-workloads-in-namespace` / `get-metric-trend` on a local kind cluster. Compose them manually via CLI to understand "what's deployed and how it's behaving".
2. **30 min** — Start `deploy-intel watch` in a terminal; `kubectl apply -f` a deliberately-broken Deployment; watch a row appear in SQLite. Start `deploy-intel evaluate`; watch the status transition to `DEGRADED`.
3. **45 min** — Configure an LLM provider; run `deploy-intel risk-brief` against the proposed change. Discuss how the brief is grounded in the raw tool outputs. Swap between Anthropic and local Ollama to compare brief depth.
4. **30 min** — Install via Helm; watch the in-cluster daemon publish records. Query SQLite from the host via `kubectl port-forward`.

## 14. Open Decisions (all taken during brainstorming)

| Decision | Choice |
|---|---|
| Stack | Python-only, copy prod-readiness scaffold verbatim |
| Engine shape | Tool-centric (no `Check` ABC); two-layer explicit wiring |
| MVP scope | 8 raw query tools + 1 LLM-using `generate_risk_brief` |
| History depth | Manual + auto-capture (watcher) + outcome tracking (evaluator) |
| Surfaces | CLI + MCP + Helm Deployment + GH Action, Prom optional |
| Targets | Deployment + StatefulSet only in v1 |
| SQLite location | `$XDG_DATA_HOME/deploy-intel/history.db` by default; Helm PVC in cluster |
| Timestamps | ISO-8601 UTC strings in SQLite |
| Schema migrations | Forward-only, applied on process startup |
| Tool registration | Explicit shims in `mcp_server.py` and `cli.py` — no decorator registry |

## 15. Success Criteria (`v1.0.0` exit)

1. All 9 tools pass their golden suites on kind, 20 consecutive CI runs, zero flakes.
2. Full query-and-brief flow completes in ≤ 3s wall-clock on a 20-workload kind cluster (excluding LLM latency).
3. Cluster-matrix job passes on kind + EKS + GKE + AKS.
4. `uvx mcp-deploy-intel serve-mcp` works from a fresh machine; Claude Desktop connects; `generate_risk_brief` returns a valid `RiskBrief`.
5. Helm chart installs on kind; watcher captures a new deploy record within 30s; evaluator scores it within `window + 60s`.
6. Cosign signature validates on the pushed `v1.0.0` image.
7. `v1.0.0` published to PyPI + GHCR + GitHub Releases with SBOM attached.
