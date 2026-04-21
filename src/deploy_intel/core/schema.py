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
      image TEXT NOT NULL,
      status TEXT NOT NULL,
      evaluated_at TEXT,
      risk_score REAL,
      risk_summary TEXT,
      payload_json TEXT NOT NULL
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
