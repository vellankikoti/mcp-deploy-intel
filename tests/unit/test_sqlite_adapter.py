from __future__ import annotations

import pytest

from deploy_intel.adapters.sqlite import SQLiteAdapter


@pytest.mark.asyncio
async def test_connect_creates_tables(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db_path = tmp_path / "test.db"
    adapter = SQLiteAdapter(db_path)
    await adapter.connect()
    try:
        result = await adapter.fetchall(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        table_names = {r["name"] for r in result}
        assert "deploys" in table_names
        assert "schema_version" in table_names
        assert "dependency_cache" in table_names
    finally:
        await adapter.close()


@pytest.mark.asyncio
async def test_connect_is_idempotent(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db_path = tmp_path / "test.db"
    # First connect — creates tables
    adapter1 = SQLiteAdapter(db_path)
    await adapter1.connect()
    await adapter1.close()

    # Second connect — should not fail or re-run migrations
    adapter2 = SQLiteAdapter(db_path)
    await adapter2.connect()
    try:
        result = await adapter2.fetchone("SELECT MAX(version) AS v FROM schema_version")
        assert result is not None
        assert result["v"] == 1
    finally:
        await adapter2.close()


@pytest.mark.asyncio
async def test_insert_and_fetchone_round_trip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db_path = tmp_path / "test.db"
    adapter = SQLiteAdapter(db_path)
    await adapter.connect()
    try:
        await adapter.execute(
            """
            INSERT INTO deploys
              (recorded_at, source, kind, namespace, name, uid, image, status, payload_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "2026-04-20T00:00:00Z",
                "test",
                "Deployment",
                "default",
                "my-app",
                "uid-123",
                "nginx:1.25",
                "pending",
                "{}",
            ),
        )
        row = await adapter.fetchone(
            "SELECT name, namespace, image FROM deploys WHERE uid = ?", ("uid-123",)
        )
        assert row is not None
        assert row["name"] == "my-app"
        assert row["namespace"] == "default"
        assert row["image"] == "nginx:1.25"
    finally:
        await adapter.close()
