from __future__ import annotations

import asyncio

from deploy_intel.mcp_server import build_server


def test_server_exposes_expected_tools() -> None:
    server = build_server()
    tools = asyncio.run(server.list_tools())
    names = {t.name for t in tools}
    assert {
        "get_workload",
        "list_workloads_in_namespace",
        "get_metric_trend",
        "get_inbound_traffic",
        "get_outbound_traffic",
        "record_deploy",
        "get_deploy_history",
        "get_rollback_history",
        "generate_risk_brief",
    }.issubset(names)
    assert len(names) == 9
