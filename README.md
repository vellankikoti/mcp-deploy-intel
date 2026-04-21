# mcp-deploy-intel

Kubernetes deployment intelligence — typed query tools + AI-synthesised risk briefs. CLI + MCP server.

**Status:** `v0.2.0` — 5 tools live. Two K8s-only tools + three Prometheus tools. SQLite/LLM tools arrive across `v0.3.0`–`v0.6.0`; `v1.0.0` adds Helm Deployment mode + cluster matrix CI.

## Install

```bash
# Run ephemerally via uvx (recommended for one-off queries):
uvx mcp-deploy-intel --help

# Persistent:
pip install mcp-deploy-intel
```

## Quickstart

```bash
# List Deployments + StatefulSets in a namespace
deploy-intel list-workloads-in-namespace default

# Snapshot a single workload
deploy-intel get-workload default/Deployment/my-api --format md
```

## MCP — Claude Desktop / Claude Code

```json
{
  "mcpServers": {
    "deploy-intel": {
      "command": "uvx",
      "args": ["mcp-deploy-intel", "serve-mcp"]
    }
  }
}
```

Current tools exposed via MCP (5 total): `get_workload`, `list_workloads_in_namespace`, `get_metric_trend`, `get_inbound_traffic`, `get_outbound_traffic`. More tools land in `v0.3.0`+.

## Design & plans

- Spec: [`docs/superpowers/specs/2026-04-21-mcp-deploy-intel-design.md`](docs/superpowers/specs/2026-04-21-mcp-deploy-intel-design.md)
- Plan 1 (this release): [`docs/superpowers/plans/2026-04-21-mcp-deploy-intel-plan-1-walking-skeleton.md`](docs/superpowers/plans/2026-04-21-mcp-deploy-intel-plan-1-walking-skeleton.md)
