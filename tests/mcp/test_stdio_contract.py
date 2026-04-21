from __future__ import annotations

import asyncio
import json
import os
import sys

import pytest

from tests.golden._runner import KindCluster


async def _readline_timeout(reader: asyncio.StreamReader, deadline_s: float = 10.0) -> bytes:
    async with asyncio.timeout(deadline_s):
        return await reader.readline()


@pytest.mark.mcp_contract
@pytest.mark.asyncio
async def test_mcp_tools_list_over_stdio(kind_cluster: KindCluster) -> None:
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "deploy_intel.cli",
        "serve-mcp",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={**os.environ, "KUBECONFIG": str(kind_cluster.kubeconfig), "DEPLOY_INTEL_OFFLINE": "1"},
    )
    assert proc.stdin is not None
    assert proc.stdout is not None
    try:
        # 1. initialize
        init = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "t", "version": "0"},
            },
        }
        proc.stdin.write((json.dumps(init) + "\n").encode())
        await proc.stdin.drain()
        init_line = await _readline_timeout(proc.stdout, deadline_s=15.0)
        init_resp = json.loads(init_line)
        assert init_resp.get("id") == 1

        # 2. notifications/initialized
        initialized = {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}
        proc.stdin.write((json.dumps(initialized) + "\n").encode())
        await proc.stdin.drain()

        # 3. tools/list
        list_req = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
        proc.stdin.write((json.dumps(list_req) + "\n").encode())
        await proc.stdin.drain()

        # 4. Read tools/list response (skip any non-matching lines)
        tools_resp = None
        for _ in range(10):
            raw = await _readline_timeout(proc.stdout, deadline_s=10.0)
            if not raw:
                break
            try:
                r = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if r.get("id") == 2 and "result" in r:
                tools_resp = r
                break
        assert tools_resp is not None, "did not receive tools/list response"
        tool_names = {t["name"] for t in tools_resp["result"]["tools"]}
        assert {"get_workload", "list_workloads_in_namespace"}.issubset(tool_names)
    finally:
        proc.terminate()
        await proc.wait()
