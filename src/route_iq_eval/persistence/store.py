from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS evaluation_runs (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,
    budget_usd REAL NOT NULL,
    estimated_cost_usd REAL,
    actual_cost_usd REAL NOT NULL DEFAULT 0,
    cost_completeness TEXT NOT NULL DEFAULT 'unknown',
    config_json TEXT NOT NULL,
    pricing_snapshot_id TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS model_evaluation_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    task TEXT NOT NULL,
    model_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    eligible INTEGER NOT NULL,
    disqualify_reason TEXT,
    quality_score REAL NOT NULL DEFAULT 0,
    quality_metrics_json TEXT NOT NULL,
    mean_latency_ms REAL,
    mean_cost_usd REAL,
    total_cost_usd REAL NOT NULL DEFAULT 0,
    n_ok INTEGER NOT NULL DEFAULT 0,
    n_error INTEGER NOT NULL DEFAULT 0,
    n_cached INTEGER NOT NULL DEFAULT 0,
    n_cases INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (run_id) REFERENCES evaluation_runs(id),
    UNIQUE (run_id, task, model_id)
);

CREATE TABLE IF NOT EXISTS evaluation_request_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    task TEXT NOT NULL,
    model_id TEXT NOT NULL,
    test_case_id TEXT NOT NULL,
    status TEXT NOT NULL,
    output TEXT,
    error TEXT,
    latency_ms REAL,
    latency_is_replayed INTEGER NOT NULL DEFAULT 0,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    cached_tokens INTEGER,
    reasoning_tokens INTEGER,
    provider_cost_usd REAL,
    calculated_cost_usd REAL,
    settled_cost_usd REAL,
    cost_source TEXT NOT NULL,
    case_score REAL,
    metrics_json TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES evaluation_runs(id),
    UNIQUE (run_id, task, model_id, test_case_id)
);

CREATE TABLE IF NOT EXISTS budget_ledger_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    op TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (run_id) REFERENCES evaluation_runs(id)
);
"""


class SqliteStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def create_run(
        self,
        run_id: str,
        created_at: str,
        budget_usd: float,
        config_json: str,
        pricing_snapshot_id: str,
    ) -> None:
        self._conn.execute(
            """
            INSERT INTO evaluation_runs (id, created_at, status, budget_usd, config_json, pricing_snapshot_id)
            VALUES (?, ?, 'running', ?, ?, ?)
            """,
            (run_id, created_at, budget_usd, config_json, pricing_snapshot_id),
        )
        self._conn.commit()

    def update_run(
        self,
        run_id: str,
        *,
        status: str | None = None,
        actual_cost_usd: float | None = None,
        estimated_cost_usd: float | None = None,
        cost_completeness: str | None = None,
    ) -> None:
        current = self._conn.execute("SELECT * FROM evaluation_runs WHERE id = ?", (run_id,)).fetchone()
        if current is None:
            raise KeyError(run_id)
        self._conn.execute(
            """
            UPDATE evaluation_runs
            SET status = ?, actual_cost_usd = ?, estimated_cost_usd = ?, cost_completeness = ?
            WHERE id = ?
            """,
            (
                status or current["status"],
                current["actual_cost_usd"] if actual_cost_usd is None else actual_cost_usd,
                current["estimated_cost_usd"] if estimated_cost_usd is None else estimated_cost_usd,
                cost_completeness or current["cost_completeness"],
                run_id,
            ),
        )
        self._conn.commit()

    def completed_keys(self, run_id: str) -> set[tuple[str, str, str]]:
        rows = self._conn.execute(
            """
            SELECT task, model_id, test_case_id
            FROM evaluation_request_results
            WHERE run_id = ? AND status IN ('ok', 'cached')
            """,
            (run_id,),
        ).fetchall()
        return {(r["task"], r["model_id"], r["test_case_id"]) for r in rows}

    def upsert_request(self, run_id: str, record: dict[str, Any]) -> None:
        self._conn.execute(
            """
            INSERT INTO evaluation_request_results (
                run_id, task, model_id, test_case_id, status, output, error, latency_ms,
                latency_is_replayed, prompt_tokens, completion_tokens, cached_tokens, reasoning_tokens,
                provider_cost_usd, calculated_cost_usd, settled_cost_usd, cost_source, case_score, metrics_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id, task, model_id, test_case_id) DO UPDATE SET
                status=excluded.status,
                output=excluded.output,
                error=excluded.error,
                latency_ms=excluded.latency_ms,
                latency_is_replayed=excluded.latency_is_replayed,
                prompt_tokens=excluded.prompt_tokens,
                completion_tokens=excluded.completion_tokens,
                cached_tokens=excluded.cached_tokens,
                reasoning_tokens=excluded.reasoning_tokens,
                provider_cost_usd=excluded.provider_cost_usd,
                calculated_cost_usd=excluded.calculated_cost_usd,
                settled_cost_usd=excluded.settled_cost_usd,
                cost_source=excluded.cost_source,
                case_score=excluded.case_score,
                metrics_json=excluded.metrics_json
            """,
            (
                run_id,
                record["task"],
                record["model_id"],
                record["test_case_id"],
                record["status"],
                record.get("output"),
                record.get("error"),
                record.get("latency_ms"),
                int(record.get("latency_is_replayed") or False),
                record.get("prompt_tokens"),
                record.get("completion_tokens"),
                record.get("cached_tokens"),
                record.get("reasoning_tokens"),
                record.get("provider_cost_usd"),
                record.get("calculated_cost_usd"),
                record.get("settled_cost_usd"),
                record["cost_source"],
                record.get("case_score"),
                json.dumps(record.get("metrics") or {}),
            ),
        )
        self._conn.commit()

    def replace_model_result(self, run_id: str, result: dict[str, Any]) -> None:
        self._conn.execute(
            """
            INSERT INTO model_evaluation_results (
                run_id, task, model_id, provider, eligible, disqualify_reason, quality_score,
                quality_metrics_json, mean_latency_ms, mean_cost_usd, total_cost_usd,
                n_ok, n_error, n_cached, n_cases
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id, task, model_id) DO UPDATE SET
                eligible=excluded.eligible,
                disqualify_reason=excluded.disqualify_reason,
                quality_score=excluded.quality_score,
                quality_metrics_json=excluded.quality_metrics_json,
                mean_latency_ms=excluded.mean_latency_ms,
                mean_cost_usd=excluded.mean_cost_usd,
                total_cost_usd=excluded.total_cost_usd,
                n_ok=excluded.n_ok,
                n_error=excluded.n_error,
                n_cached=excluded.n_cached,
                n_cases=excluded.n_cases
            """,
            (
                run_id,
                result["task"],
                result["model_id"],
                result["provider"],
                int(result["eligible"]),
                result.get("disqualify_reason"),
                result["quality_score"],
                json.dumps(result.get("quality_metrics") or {}),
                result.get("mean_latency_ms"),
                result.get("mean_cost_usd"),
                result.get("total_cost_usd") or 0,
                result.get("n_ok") or 0,
                result.get("n_error") or 0,
                result.get("n_cached") or 0,
                result.get("n_cases") or 0,
            ),
        )
        self._conn.commit()

    def load_requests(self, run_id: str) -> list[sqlite3.Row]:
        return list(
            self._conn.execute(
                "SELECT * FROM evaluation_request_results WHERE run_id = ? ORDER BY id",
                (run_id,),
            )
        )
