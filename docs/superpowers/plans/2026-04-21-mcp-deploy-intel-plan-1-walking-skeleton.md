# mcp-deploy-intel — Plan 1: Walking Skeleton + First Two K8s Tools

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship `mcp-deploy-intel v0.1.0` — scaffold the repo mirroring `mcp-prod-readiness` v1.0.1, port the adapters, build the `DeployContext` + `GuardedContext`, wire up CLI + MCP surfaces, and ship the first two K8s-only tools (`get_workload`, `list_workloads_in_namespace`) with full unit + golden + integration + mcp_contract coverage.

**Architecture:** Python 3.11, async-first. Two-layer explicit wiring (no decorator registry): each tool is a pure async function in `tools/`; thin shims in `mcp_server.py` and `cli.py` expose them. Adapters lifted from prod-readiness. SQLite adapter scaffolded (schema present) but not yet used by any tool — that arrives in Plan 3.

**Tech Stack:** `kubernetes_asyncio`, `httpx`, `pydantic` v2, `fastmcp` ≥3.x, `typer`, `litellm`, `instructor`, `aiosqlite`, `opentelemetry-api`, `pytest` + `pytest-asyncio`, `kind` for golden tests, `uv` for env.

**Spec:** `docs/superpowers/specs/2026-04-21-mcp-deploy-intel-design.md`
**Working directory:** `03-mcp-deploy-intel/` (currently empty aside from README/PROPOSAL; Task 1 inits git).
**Reference project:** `../04-mcp-prod-readiness/` — copy-paste source for adapters, Helm chart skeleton, release workflow, golden harness.

---

## Conventions (from prod-readiness lessons, encoded upfront)

- `from __future__ import annotations` at top of every file.
- `datetime.UTC` (not `timezone.utc`). `StrEnum`. Unquoted forward refs.
- `TimeoutError` (builtin), not `asyncio.TimeoutError`.
- Strict `mypy` + `ruff {E,F,I,UP,B,SIM,ASYNC,RUF}` with `B008` ignored (Typer convention).
- `uv run <cmd>` for everything.
- Before any push to CI, run BOTH: `uv run ruff check .` AND `uv run ruff format --check .`.
- `@server.tool(name="...")` to register MCP tools under explicit names.
- `pytest-asyncio` mode `auto`; markers `golden`, `integration`, `mcp_contract`.
- `K8sConfig` accepts explicit `kubeconfig: str | None` and passes `config_file=` to `load_kube_config` (`kubernetes_asyncio` evaluates `KUBECONFIG` at import time — the bug we hit in prod-readiness).
- `MagicMock`-fixture `name` collision avoided: build mock first, then assign `.name` explicitly.
- Typer CLI `--help` tests must set `COLUMNS=200`, `NO_COLOR=1`, `TERM=dumb` via autouse fixture; strip ANSI; collapse whitespace before substring match.
- Conventional Commits (`feat:`, `fix:`, `test:`, `chore:`, `refactor:`, `docs:`, `ci:`).

---

## Task 1: Repo scaffolding

**Files:**
- Create: `03-mcp-deploy-intel/pyproject.toml`
- Create: `03-mcp-deploy-intel/.gitignore`
- Create: `03-mcp-deploy-intel/.python-version`
- Create: `03-mcp-deploy-intel/README.md` (stub)
- Create: `03-mcp-deploy-intel/src/deploy_intel/__init__.py`
- Create: `03-mcp-deploy-intel/src/deploy_intel/py.typed`
- Create: `03-mcp-deploy-intel/tests/__init__.py`
- Create: `03-mcp-deploy-intel/.pre-commit-config.yaml`
- Create: `03-mcp-deploy-intel/.github/workflows/ci.yml`

- [ ] **Step 1: Init git in `03-mcp-deploy-intel/`**

```bash
cd 03-mcp-deploy-intel
git init
git branch -M main
```

- [ ] **Step 2: Write `.gitignore`**

```
__pycache__/
*.py[cod]
.venv/
.pytest_cache/
.ruff_cache/
.mypy_cache/
dist/
build/
*.egg-info/
.coverage
coverage.xml
htmlcov/
.env
.DS_Store
kind-*.yaml
/tmp/
history.db
history.db-journal
```

- [ ] **Step 3: Write `.python-version`** — just `3.11`.

- [ ] **Step 4: Write `pyproject.toml`**

```toml
[project]
name = "mcp-deploy-intel"
version = "0.1.0"
description = "Kubernetes deployment intelligence — typed query tools + AI-synthesised risk briefs. CLI + MCP server."
readme = "README.md"
requires-python = ">=3.11"
license = { text = "Apache-2.0" }
authors = [{ name = "vellankikoti", email = "vellankikoti@gmail.com" }]
keywords = ["kubernetes", "mcp", "sre", "deploy", "risk-assessment"]
classifiers = [
  "Development Status :: 3 - Alpha",
  "License :: OSI Approved :: Apache Software License",
  "Programming Language :: Python :: 3.11",
  "Topic :: System :: Systems Administration",
]
dependencies = [
  "pydantic>=2.7",
  "kubernetes-asyncio>=30.1",
  "httpx>=0.27",
  "aiosqlite>=0.20",
  "typer>=0.12",
  "fastmcp>=3.0",
  "litellm>=1.40",
  "instructor>=1.3",
  "opentelemetry-api>=1.25",
  "opentelemetry-sdk>=1.25",
  "rich>=13.7",
]

[project.optional-dependencies]
dev = [
  "pytest>=8.2",
  "pytest-asyncio>=0.23",
  "pytest-cov>=5.0",
  "pytest-httpx>=0.30",
  "ruff>=0.4",
  "mypy>=1.10",
  "PyYAML>=6.0",
  "types-PyYAML",
  "pre-commit>=3.7",
]

[project.scripts]
deploy-intel = "deploy_intel.cli:app"
mcp-deploy-intel = "deploy_intel.cli:app"

[project.urls]
Homepage = "https://github.com/vellankikoti/mcp-deploy-intel"
Repository = "https://github.com/vellankikoti/mcp-deploy-intel"
Issues = "https://github.com/vellankikoti/mcp-deploy-intel/issues"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/deploy_intel"]

[tool.ruff]
line-length = 100
target-version = "py311"

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "SIM", "ASYNC", "RUF"]
ignore = ["E501", "B008"]

[tool.mypy]
python_version = "3.11"
strict = true
plugins = ["pydantic.mypy"]

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
addopts = "-ra --strict-markers"
markers = [
  "integration: tests requiring a live kind cluster",
  "golden: golden-test scenarios (requires ephemeral kind)",
  "mcp_contract: MCP stdio contract tests",
]
```

- [ ] **Step 5: Create `src/deploy_intel/__init__.py`** and `src/deploy_intel/py.typed` (empty file).

```python
# src/deploy_intel/__init__.py
__version__ = "0.1.0"
```

- [ ] **Step 6: Write `README.md` (stub)**

```markdown
# mcp-deploy-intel

Kubernetes deployment intelligence — typed query tools + AI-synthesised risk briefs. CLI + MCP server.

Status: pre-1.0. See `docs/superpowers/specs/` for the design and `docs/superpowers/plans/` for implementation plans.
```

- [ ] **Step 7: Install uv + bootstrap env**

```bash
uv venv
uv pip install -e ".[dev]"
```

- [ ] **Step 8: Write `.pre-commit-config.yaml`**

```yaml
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.4.10
    hooks:
      - id: ruff
      - id: ruff-format
  - repo: https://github.com/pre-commit/mirrors-mypy
    rev: v1.10.0
    hooks:
      - id: mypy
        additional_dependencies: [pydantic>=2.7, types-PyYAML]
```

- [ ] **Step 9: Write `.github/workflows/ci.yml`** (mirror prod-readiness's CI: lint + format-check + mypy + pytest-non-cluster)

```yaml
name: ci
on:
  push:
    branches: [main]
  pull_request:
permissions:
  contents: read
jobs:
  lint-and-test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v3
      - run: uv python install 3.11
      - run: uv venv
      - run: uv pip install -e ".[dev]"
      - run: uv run ruff check .
      - run: uv run ruff format --check .
      - run: uv run mypy src
      - run: uv run pytest -m "not integration and not golden and not mcp_contract" --cov=deploy_intel --cov-report=xml
```

- [ ] **Step 10: Verify env**

```bash
uv run ruff check .
uv run mypy src
uv run pytest --collect-only
```

Expected: all exit 0 (pytest reports "no tests" exit 5 — that's fine, CI's real test run comes once tasks land code).

- [ ] **Step 11: Commit**

```bash
git add -A
git commit -m "chore: scaffold mcp-deploy-intel project"
```

---

## Task 2: Port adapters + capability-guarded DeployContext

Lift verbatim (with project renames) from prod-readiness and add `aiosqlite`-based `SQLiteAdapter`.

**Files:**
- Create: `src/deploy_intel/adapters/__init__.py` (empty)
- Create: `src/deploy_intel/adapters/k8s.py` — copy from `04-mcp-prod-readiness/src/prod_readiness/adapters/k8s.py`; rename `K8sAdapter` unchanged; keep all helpers (`pdb_matches_workload`, `find_hpa_for_workload`) as they're useful in Plans 2+. Keep read-through cache.
- Create: `src/deploy_intel/adapters/prom.py` — copy verbatim.
- Create: `src/deploy_intel/adapters/llm.py` — copy verbatim; change the offline env var to `DEPLOY_INTEL_OFFLINE`.
- Create: `src/deploy_intel/adapters/sqlite.py` — **NEW**. `aiosqlite` wrapper exposing:
  - `async def connect(path: str) -> None`
  - `async def close() -> None`
  - `async def execute(sql, params=()) -> None`
  - `async def fetchone(sql, params=()) -> dict | None`
  - `async def fetchall(sql, params=()) -> list[dict]`
  - internal `_migrate()` applies forward-only migrations from `core/schema.py`.
- Create: `src/deploy_intel/core/__init__.py` (empty)
- Create: `src/deploy_intel/core/models.py` — `Capability` StrEnum (`K8S`, `PROM`, `SQLITE`, `LLM`), `WorkloadRef` frozen model, stubs for `WorkloadSnapshot` and `K8sEvent` (full fields — see spec §5).
- Create: `src/deploy_intel/core/schema.py` — single `MIGRATIONS: list[str]` containing the DDL from spec §6. `async def apply(db)` runs unapplied migrations.
- Create: `src/deploy_intel/core/context.py` — `DeployContext` + `GuardedContext` (direct lift from prod-readiness's `AuditContext`; add `sqlite` attribute).
- Create: `src/deploy_intel/core/tracing.py` — copy verbatim.
- Create: `tests/unit/test_sqlite_adapter.py`, `tests/unit/test_context.py`, `tests/unit/test_models_basic.py`.

**Step-by-step follows the prod-readiness Plan 1 Task 5 → 8 shape. Reuse the test patterns verbatim; change module paths and class names.**

Key additions beyond the lift:

### `core/models.py` (new types for deploy-intel)

```python
from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class Capability(StrEnum):
    K8S = "k8s"
    PROM = "prom"
    SQLITE = "sqlite"
    LLM = "llm"


class WorkloadRef(BaseModel):
    model_config = ConfigDict(frozen=True)
    kind: Literal["Deployment", "StatefulSet"]
    namespace: str
    name: str


class K8sEvent(BaseModel):
    type: Literal["Normal", "Warning"]
    reason: str
    message: str
    count: int
    last_seen: datetime


class WorkloadSnapshot(BaseModel):
    ref: WorkloadRef
    uid: str
    generation: int
    observed_generation: int
    replicas_desired: int
    replicas_ready: int
    replicas_available: int
    image: str
    resources: dict[str, Any]
    labels: dict[str, str]
    annotations: dict[str, str]
    recent_events: list[K8sEvent]
```

### `core/schema.py`

```python
from __future__ import annotations

MIGRATIONS: list[str] = [
    # v1: initial schema
    """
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
    INSERT INTO schema_version (version) VALUES (1);
    """,
]
```

### `adapters/sqlite.py`

```python
from __future__ import annotations

from pathlib import Path
from typing import Any

import aiosqlite

from deploy_intel.core.schema import MIGRATIONS


class SQLiteAdapter:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self.path)
        self._conn.row_factory = aiosqlite.Row
        await self._migrate()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()

    async def execute(self, sql: str, params: tuple = ()) -> None:
        assert self._conn is not None
        await self._conn.execute(sql, params)
        await self._conn.commit()

    async def fetchone(self, sql: str, params: tuple = ()) -> dict[str, Any] | None:
        assert self._conn is not None
        cur = await self._conn.execute(sql, params)
        row = await cur.fetchone()
        return dict(row) if row else None

    async def fetchall(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        assert self._conn is not None
        cur = await self._conn.execute(sql, params)
        rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def _migrate(self) -> None:
        assert self._conn is not None
        cur = await self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_version'"
        )
        exists = await cur.fetchone()
        current = 0
        if exists:
            cur = await self._conn.execute("SELECT MAX(version) FROM schema_version")
            r = await cur.fetchone()
            current = (r[0] or 0) if r else 0
        for i, migration in enumerate(MIGRATIONS, start=1):
            if i <= current:
                continue
            await self._conn.executescript(migration)
        await self._conn.commit()
```

Unit tests for `SQLiteAdapter` assert: first `connect()` creates schema; second `connect()` is idempotent; `execute` + `fetchone` round-trip a row.

Commit after each adapter lands:
```bash
git commit -m "feat(adapters): port k8s/prom/llm adapters from prod-readiness"
git commit -m "feat(adapters): aiosqlite SQLiteAdapter with forward-only migrations"
git commit -m "feat(core): DeployContext with capability guard + WorkloadSnapshot models"
```

---

## Task 3: First tool — `get_workload`

**Files:**
- Create: `src/deploy_intel/tools/__init__.py` (empty)
- Create: `src/deploy_intel/tools/get_workload.py`
- Create: `tests/unit/test_tool_get_workload.py`

### Tool signature

```python
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from deploy_intel.core.context import GuardedContext
from deploy_intel.core.models import (
    Capability,
    K8sEvent,
    WorkloadRef,
    WorkloadSnapshot,
)

NEEDS = frozenset({Capability.K8S})


async def get_workload(
    ctx: GuardedContext, namespace: str, kind: str, name: str
) -> WorkloadSnapshot:
    assert kind in ("Deployment", "StatefulSet"), f"unsupported kind: {kind}"
    ref = WorkloadRef(kind=kind, namespace=namespace, name=name)

    wl = await ctx.k8s.read_workload(_target(ref))  # reuse prod-readiness's read_workload
    meta = wl.metadata
    spec = wl.spec
    status = wl.status

    first_container = spec.template.spec.containers[0]
    resources = _render_resources(spec.template.spec.containers)

    events = await _recent_events(ctx, meta.uid, namespace)

    return WorkloadSnapshot(
        ref=ref,
        uid=meta.uid,
        generation=meta.generation or 0,
        observed_generation=getattr(status, "observed_generation", 0) or 0,
        replicas_desired=spec.replicas or 0,
        replicas_ready=getattr(status, "ready_replicas", 0) or 0,
        replicas_available=getattr(status, "available_replicas", 0) or 0,
        image=first_container.image,
        resources=resources,
        labels=(meta.labels or {}),
        annotations=(meta.annotations or {}),
        recent_events=events,
    )


def _target(ref: WorkloadRef):
    from deploy_intel.core.models import WorkloadRef  # noqa: F401  # ensure import
    # delegate: the K8sAdapter already has read_workload(Target) from prod-readiness.
    # deploy-intel uses WorkloadRef as the public name; adapter still takes prod-readiness's Target.
    # For v1, copy the Target shape and convert here.
    from dataclasses import dataclass

    @dataclass
    class _T:
        kind: str
        namespace: str
        name: str
        uid: str = ""

    return _T(kind=ref.kind, namespace=ref.namespace, name=ref.name)


def _render_resources(containers) -> dict[str, Any]:
    out = {}
    for c in containers:
        r = getattr(c, "resources", None)
        out[c.name] = {
            "requests": getattr(r, "requests", None) or {},
            "limits": getattr(r, "limits", None) or {},
        }
    return out


async def _recent_events(ctx: GuardedContext, uid: str, namespace: str) -> list[K8sEvent]:
    core = ctx.k8s._core  # type: ignore[attr-defined]
    resp = await core.list_namespaced_event(
        namespace=namespace, field_selector=f"involvedObject.uid={uid}", limit=20
    )
    out: list[K8sEvent] = []
    for e in resp.items[-20:]:
        out.append(
            K8sEvent(
                type=e.type or "Normal",
                reason=e.reason or "",
                message=e.message or "",
                count=e.count or 1,
                last_seen=(e.last_timestamp or datetime.now(UTC)),
            )
        )
    return out
```

> Pragmatic v1 simplification: `WorkloadRef → Target` shim in `_target()` keeps the adapter reuse clean without refactoring the adapter's public interface. Plan 3 can unify.

### Unit tests

```python
# tests/unit/test_tool_get_workload.py
from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from deploy_intel.core.context import DeployContext
from deploy_intel.core.models import Capability
from deploy_intel.tools.get_workload import NEEDS, get_workload


def _fake_workload():
    meta = SimpleNamespace(uid="u-1", generation=3, labels={"app": "api"}, annotations={})
    container = SimpleNamespace(
        name="api",
        image="registry.example.com/api:v2.3.1",
        resources=SimpleNamespace(
            requests={"cpu": "100m", "memory": "128Mi"},
            limits={"memory": "256Mi"},
        ),
    )
    pod_spec = SimpleNamespace(containers=[container])
    template = SimpleNamespace(spec=pod_spec)
    spec = SimpleNamespace(replicas=3, template=template)
    status = SimpleNamespace(observed_generation=3, ready_replicas=3, available_replicas=3)
    return SimpleNamespace(metadata=meta, spec=spec, status=status)


def _fake_event():
    return SimpleNamespace(
        type="Normal",
        reason="ScalingReplicaSet",
        message="Scaled up to 3",
        count=1,
        last_timestamp=datetime(2026, 4, 21, tzinfo=UTC),
    )


def _ctx():
    k8s = MagicMock()
    k8s.read_workload = AsyncMock(return_value=_fake_workload())
    core_stub = MagicMock()
    core_stub.list_namespaced_event = AsyncMock(return_value=SimpleNamespace(items=[_fake_event()]))
    k8s._core = core_stub
    return DeployContext(k8s=k8s, prom=MagicMock(), llm=MagicMock(), sqlite=MagicMock())


@pytest.mark.asyncio
async def test_get_workload_returns_snapshot_with_events():
    ctx = _ctx().guard(needs=NEEDS)
    snap = await get_workload(ctx, "prod", "Deployment", "api")
    assert snap.ref.namespace == "prod"
    assert snap.replicas_desired == 3
    assert snap.image == "registry.example.com/api:v2.3.1"
    assert snap.resources["api"]["requests"]["cpu"] == "100m"
    assert len(snap.recent_events) == 1
    assert snap.recent_events[0].reason == "ScalingReplicaSet"


@pytest.mark.asyncio
async def test_get_workload_rejects_unsupported_kind():
    ctx = _ctx().guard(needs=NEEDS)
    with pytest.raises(AssertionError, match="unsupported kind"):
        await get_workload(ctx, "prod", "Pod", "api")


@pytest.mark.asyncio
async def test_needs_is_only_k8s():
    assert NEEDS == frozenset({Capability.K8S})
```

Steps follow the pattern: RED → GREEN → mypy → ruff → commit.

```bash
git commit -m "feat(tools): get_workload — K8s-only snapshot with recent events"
```

---

## Task 4: Second tool — `list_workloads_in_namespace`

**Files:**
- Create: `src/deploy_intel/tools/list_workloads_in_namespace.py`
- Create: `tests/unit/test_tool_list_workloads.py`

### Tool

```python
from __future__ import annotations

from pydantic import BaseModel

from deploy_intel.core.context import GuardedContext
from deploy_intel.core.models import Capability, WorkloadRef

NEEDS = frozenset({Capability.K8S})


class WorkloadInventoryRow(BaseModel):
    ref: WorkloadRef
    replicas_desired: int
    replicas_ready: int
    generation: int


class WorkloadInventory(BaseModel):
    namespace: str
    rows: list[WorkloadInventoryRow]


async def list_workloads_in_namespace(
    ctx: GuardedContext, namespace: str
) -> WorkloadInventory:
    targets = await ctx.k8s.list_targets(namespaces=[namespace], label_selector=None)
    rows: list[WorkloadInventoryRow] = []
    for t in targets:
        wl = await ctx.k8s.read_workload(t)
        spec = wl.spec
        status = wl.status
        rows.append(
            WorkloadInventoryRow(
                ref=WorkloadRef(kind=t.kind, namespace=t.namespace, name=t.name),
                replicas_desired=spec.replicas or 0,
                replicas_ready=(getattr(status, "ready_replicas", 0) or 0),
                generation=wl.metadata.generation or 0,
            )
        )
    return WorkloadInventory(namespace=namespace, rows=rows)
```

> Reuses `K8sAdapter.list_targets` (also lifted from prod-readiness) which already lists Deployments + StatefulSets in a namespace.

### Unit tests (3): empty namespace → empty rows; one Deployment + one StatefulSet → 2 rows; replicas_desired defaults to 0 when `spec.replicas is None`.

```bash
git commit -m "feat(tools): list_workloads_in_namespace — inventory with readiness counts"
```

---

## Task 5: CLI + MCP surfaces for the 2 tools

**Files:**
- Create: `src/deploy_intel/cli.py`
- Create: `src/deploy_intel/mcp_server.py`
- Create: `src/deploy_intel/reports/__init__.py`
- Create: `src/deploy_intel/reports/json.py`
- Create: `src/deploy_intel/reports/markdown.py`
- Create: `tests/unit/test_cli.py`
- Create: `tests/unit/test_mcp_server_smoke.py`

### CLI skeleton

`cli.py` shape (abbreviated — full code in the actual task):

```python
app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Kubernetes deployment-intelligence — typed query tools + risk briefs.",
)

@app.command("get-workload")
def get_workload_cmd(target: str, context: Optional[str] = None,
                     kubeconfig: Optional[str] = None,
                     fmt: str = typer.Option("json", "--format", "-f")) -> None:
    ns, kind, name = target.split("/")
    async def _go():
        ctx = await _build_ctx(context=context, kubeconfig=kubeconfig)
        guarded = ctx.guard(needs=get_workload_tool.NEEDS)
        result = await get_workload_tool.get_workload(guarded, ns, kind, name)
        sys.stdout.write(_render(result, fmt))
        await ctx.k8s.close()
    raise typer.Exit(asyncio.run(_go()))
# ... + list-workloads-in-namespace + serve-mcp stubs ...
```

### MCP server

```python
def build_server() -> FastMCP:
    server = FastMCP("mcp-deploy-intel")

    @server.tool(name="get_workload")
    async def get_workload_mcp(namespace: str, kind: str, name: str) -> WorkloadSnapshot:
        k8s = K8sAdapter(K8sConfig())
        await k8s.connect()
        ctx = DeployContext(k8s=k8s, prom=PromAdapter(PromConfig()),
                            llm=LLMAdapter(LLMConfig.from_sources()),
                            sqlite=SQLiteAdapter(_default_db_path()))
        try:
            return await get_workload(ctx.guard(needs=GW_NEEDS), namespace, kind, name)
        finally:
            await k8s.close()

    @server.tool(name="list_workloads_in_namespace")
    async def list_workloads_mcp(namespace: str) -> WorkloadInventory:
        # similar shape
        ...

    return server
```

### Tests
- `test_cli.py`: assert `list-workloads-in-namespace --help` shows command; assert `get-workload --help` lists `--context`, `--kubeconfig`, `--format` (using the `COLUMNS=200, NO_COLOR=1, TERM=dumb` autouse fixture + ANSI-stripping + whitespace collapse — copy exact pattern from prod-readiness `tests/unit/test_cli_explain_diff.py`).
- `test_mcp_server_smoke.py`: `asyncio.run(build_server().list_tools())` must include `{"get_workload", "list_workloads_in_namespace"}`.

Commits:
```bash
git commit -m "feat(reports): JSON + Markdown renderers for tool outputs"
git commit -m "feat(cli+mcp): surfaces for get_workload and list_workloads_in_namespace"
```

---

## Task 6: Golden harness + scenarios

**Files:**
- Create: `tests/conftest.py` — session-scoped `kind_cluster` fixture (copy from prod-readiness).
- Create: `tests/golden/__init__.py` (empty)
- Create: `tests/golden/_runner.py` — `KindCluster`, `create_kind`, `apply_manifests`, `normalise` helpers (copy + adapt from prod-readiness).
- Create: `tests/golden/test_golden.py` — parametrised auto-discovery runner.
- Create: `tests/golden/get_workload/single-container/input.yaml` + `expected.json`
- Create: `tests/golden/get_workload/with-events/input.yaml` + `expected.json`
- Create: `tests/golden/list_workloads_in_namespace/two-workloads/input.yaml` + `expected.json`

Each `expected.json` normalises timestamps to `"<ts>"` and UIDs to `"<uid>"`; the runner strips them before diff.

Commit:
```bash
git commit -m "test(golden): kind harness + 3 scenarios (get_workload×2, list_workloads×1)"
```

---

## Task 7: Integration + MCP contract tests

**Files:**
- Create: `tests/integration/__init__.py` (empty)
- Create: `tests/integration/test_cli_vs_kind.py` — spawns `python -m deploy_intel.cli get-workload ...` against a kind-applied manifest; asserts exit 0 and JSON contains the right `ref`.
- Create: `tests/mcp/__init__.py` (empty)
- Create: `tests/mcp/test_stdio_contract.py` — spawn `serve-mcp`, send `initialize` → `notifications/initialized` → `tools/list`, assert `{get_workload, list_workloads_in_namespace}` present.

Use the `_readline_timeout(reader, deadline_s: float)` pattern from prod-readiness to satisfy `ASYNC109`.

Commit:
```bash
git commit -m "test: integration + MCP stdio contract"
```

---

## Task 8: OpenTelemetry tracing wired into tools

**Files:**
- Modify: `src/deploy_intel/tools/get_workload.py` — wrap body in `with tracer().start_as_current_span("tool.get_workload") as span:` and set attrs `tool.name`, `namespace`, `kind`, `name`.
- Modify: `src/deploy_intel/tools/list_workloads_in_namespace.py` — same shape.

(Task 8 intentionally small — just adds 6 lines per tool. Sets the pattern for future tools. Tests from Tasks 3/4 pass unchanged because trace spans don't affect return values.)

Commit:
```bash
git commit -m "feat: OTel spans on tool execution"
```

---

## Task 9: Dockerfile + Helm chart skeleton (no CronJob yet) + GitHub Action stub

**Files:**
- Create: `.dockerignore`
- Create: `Dockerfile` — multi-stage, non-root user, ARCH-adaptive kubectl via `dpkg --print-architecture`. Lift from prod-readiness.
- Create: `charts/deploy-intel/Chart.yaml` — `apiVersion: v2`, `appVersion: "0.1.0"`, `version: 0.1.0`, `kubeVersion: ">=1.26.0-0"`.
- Create: `charts/deploy-intel/values.yaml` — minimal placeholder (image + resources); no Deployment template yet (lands in Plan 4 when watcher exists).
- Create: `charts/deploy-intel/templates/_helpers.tpl` — `deploy-intel.fullname`, `labels`, etc.
- Create: `action.yml` — composite action at repo root. Mirrors prod-readiness's action; renames IO fields to deploy-intel terms.
- Create: `tests/action/test_action_metadata.py` — 4 metadata tests (composite, expected inputs, outputs, default image pins SemVer tag).
- Create: `tests/helm/test_helm_lints.py` — single test: `helm lint charts/deploy-intel` returns 0.

No full Helm Deployment template in Plan 1 — we wait until the watcher+evaluator exist (Plans 4+5) so the Helm mode is actually meaningful. For now, `helm lint` passing proves the chart shape is valid.

Commit:
```bash
git commit -m "chore: Dockerfile + Helm chart skeleton + composite GitHub Action"
```

---

## Task 10: Release workflow + v0.1.0 release

**Files:**
- Create: `.github/workflows/release.yml` — full cosign+SBOM version (lift from prod-readiness `65f5e89`). ID-token OIDC for PyPI trusted publisher. `image` job builds multi-arch, cosign-signs keyless, attaches CycloneDX SBOM to Release.
- Create: `.github/workflows/integration.yml` — runs golden + integration + mcp_contract on kind (lift from prod-readiness).
- Create: `CHANGELOG.md` — Keep-a-Changelog; `[0.1.0] — 2026-04-21` section listing: scaffolding, 2 tools, surfaces, adapters, tests.
- Modify: `README.md` — replace stub with proper install + quickstart (shorter than prod-readiness's — full README comes at v1.0.0).
- Create: `docs/superpowers/specs/` + `docs/superpowers/plans/` directories already exist; commit the spec + Plan 1 to the repo as part of this task.

Full release gate:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest -m "not integration and not golden and not mcp_contract" -v
for tool in get_workload list_workloads_in_namespace; do
  echo "=== $tool ==="
  uv run pytest -m golden -k "$tool" --tb=short || exit 1
done
uv run pytest -m integration -v
uv run pytest -m mcp_contract -v
uv run pytest tests/action/ -v
uv run pytest tests/helm/ -v
helm lint charts/deploy-intel
```

All must exit 0.

Once green, push + tag:

```bash
git add -A
git commit -m "chore(release): v0.1.0 — walking skeleton + 2 K8s-only tools"
# push main
# when GH repo exists + PyPI pending publisher added:
git tag -a v0.1.0 -m "v0.1.0: walking skeleton"
git push origin v0.1.0
```

---

## Plan 1 exit checklist

- [ ] Unit tests pass (≥ 15).
- [ ] 3 golden scenarios pass 20× consecutively on kind.
- [ ] 1 integration + 1 mcp_contract test pass.
- [ ] Helm chart lints clean.
- [ ] Action metadata tests pass.
- [ ] `uvx mcp-deploy-intel list-workloads-in-namespace default` works on a fresh machine against a kind cluster.
- [ ] `v0.1.0` published to PyPI + GHCR + GitHub Releases with SBOM attached.
- [ ] Cosign keyless signature verifies on the published image.

## Hand-off to Plan 2

Plan 2 adds the three Prom-using tools (`get_metric_trend`, `get_inbound_traffic`, `get_outbound_traffic`) + 3 golden scenarios each. Ships `v0.2.0` with 5 tools total.

---

## Self-review

**Spec coverage (Plan 1 slice):**

| Spec section | Covered by task |
|---|---|
| §4.1 Repo layout | Tasks 1, 2 |
| §4.6 Capability gating | Task 2 |
| §5 Data model (subset) | Task 2 (`WorkloadRef`, `K8sEvent`, `WorkloadSnapshot`) |
| §6 SQLite schema | Task 2 |
| §7 Tools 1+2 | Tasks 3, 4 |
| §8 Surfaces (CLI + MCP) | Task 5 |
| §10 Testing (all 4 layers) | Tasks 3, 4, 6, 7 |
| §11 OTel | Task 8 |
| §12 Release (`v0.1.0`) | Tasks 9, 10 |

**Placeholder scan:** no `TBD`/`TODO`. `_target` shim in Task 3 explicitly called out as a v1 simplification.

**Type/name consistency:** `DeployContext`, `GuardedContext`, `Capability`, `WorkloadRef`, `WorkloadSnapshot`, `get_workload`, `list_workloads_in_namespace`, `NEEDS` — names match across tasks. `K8sAdapter`, `PromAdapter`, `LLMAdapter`, `SQLiteAdapter` — same adapter surfaces throughout.

**Scope:** 10 tasks — slightly smaller than prod-readiness Plan 1 (17 tasks) because ~60% of the foundation lifts directly and adapters don't need re-deriving. Produces a releasable `v0.1.0`.
