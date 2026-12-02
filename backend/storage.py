"""Transactional SQLite event journal; all browser streams can resume from sequence IDs."""

import json
import math
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    title TEXT NOT NULL, scenario_id TEXT, mode TEXT NOT NULL, language TEXT NOT NULL,
                    status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                    duration_ms INTEGER NOT NULL DEFAULT 0, tokens INTEGER NOT NULL DEFAULT 0,
                    original_code TEXT NOT NULL, patched_code TEXT NOT NULL DEFAULT '',
                    tests TEXT NOT NULL, diff TEXT NOT NULL DEFAULT '', error TEXT,
                    result TEXT NOT NULL DEFAULT '{}'
                );
                CREATE TABLE IF NOT EXISTS events (
                    run_id TEXT NOT NULL REFERENCES runs(id), seq INTEGER NOT NULL,
                    type TEXT NOT NULL, timestamp TEXT NOT NULL, data TEXT NOT NULL,
                    PRIMARY KEY (run_id, seq)
                );
                CREATE INDEX IF NOT EXISTS runs_created ON runs(created_at DESC);
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def recover(self):
        with self.connect() as db:
            ids = [
                row[0]
                for row in db.execute(
                    "SELECT id FROM runs WHERE status IN ('queued','running')"
                )
            ]
            db.execute(
                "UPDATE runs SET status='interrupted', error='Server restarted before verification completed', updated_at=? WHERE status IN ('queued','running')",
                (now(),),
            )
        for run_id in ids:
            self.event(
                run_id,
                "run_finished",
                {"status": "interrupted", "error": "Server restarted"},
            )

    def create(self, run_id, request):
        with self.connect() as db:
            db.execute(
                "INSERT INTO runs (id,created_at,updated_at,title,scenario_id,mode,language,status,original_code,tests) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    run_id,
                    now(),
                    now(),
                    request.title,
                    request.scenario_id,
                    request.mode,
                    request.language,
                    "queued",
                    request.code,
                    request.tests,
                ),
            )

    def update(self, run_id, **fields):
        allowed = {
            "status",
            "attempts",
            "duration_ms",
            "tokens",
            "patched_code",
            "diff",
            "error",
            "result",
        }
        if not fields.keys() <= allowed:
            raise ValueError("Invalid run fields")
        fields["updated_at"] = now()
        if "result" in fields:
            fields["result"] = json.dumps(fields["result"])
        with self.connect() as db:
            db.execute(
                f"UPDATE runs SET {','.join(k + '=?' for k in fields)} WHERE id=?",
                (*fields.values(), run_id),
            )

    def get(self, run_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["result"] = json.loads(result["result"])
        return result

    def list(self, limit=50, offset=0):
        with self.connect() as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT id,created_at,updated_at,title,scenario_id,mode,language,status,attempts,duration_ms,tokens,error FROM runs ORDER BY created_at DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                )
            ]

    def event(self, run_id, kind, data):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            seq = db.execute(
                "SELECT COALESCE(MAX(seq),0)+1 FROM events WHERE run_id=?", (run_id,)
            ).fetchone()[0]
            timestamp = now()
            db.execute(
                "INSERT INTO events VALUES (?,?,?,?,?)",
                (run_id, seq, kind, timestamp, json.dumps(data)),
            )
        return {
            "run_id": run_id,
            "seq": seq,
            "type": kind,
            "timestamp": timestamp,
            "data": data,
        }

    def events(self, run_id, after=0, limit=1000):
        with self.connect() as db:
            return [
                dict(
                    run_id=row["run_id"],
                    seq=row["seq"],
                    type=row["type"],
                    timestamp=row["timestamp"],
                    data=json.loads(row["data"]),
                )
                for row in db.execute(
                    "SELECT * FROM events WHERE run_id=? AND seq>? ORDER BY seq LIMIT ?",
                    (run_id, after, limit),
                )
            ]

    def metrics(self):
        with self.connect() as db:
            total = db.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
            rows = list(
                db.execute(
                    "SELECT status,attempts,duration_ms,tokens FROM runs WHERE status IN ('passed','failed','error','cancelled','interrupted')"
                )
            )
        passed = sum(r["status"] == "passed" for r in rows)
        latencies = sorted(r["duration_ms"] for r in rows)
        return {
            "total_runs": total,
            "completed_runs": len(rows),
            "passed_runs": passed,
            "pass_rate": passed / len(rows) if rows else 0,
            "mean_repair_loops": sum(max(0, r["attempts"] - 1) for r in rows)
            / len(rows)
            if rows
            else 0,
            "p95_latency_ms": latencies[max(0, math.ceil(len(latencies) * 0.95) - 1)]
            if rows
            else 0,
            "total_tokens": sum(r["tokens"] for r in rows),
        }
