from __future__ import annotations

import asyncio

from deploy_intel.mcp_server import build_server


def test_server_exposes_expected_tools() -> None:
    server = build_server()
    tools = asyncio.run(server.list_tools())
    names = {t.name for t in tools}
    assert {"get_workload", "list_workloads_in_namespace"}.issubset(names)
