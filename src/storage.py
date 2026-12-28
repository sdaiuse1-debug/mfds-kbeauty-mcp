from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.models import NormalizedRecord, RawRecord, RecordType, SyncRun, compute_payload_hash


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class MFDSStorage:
    """SQLite 저장소 및 SHA-256 diff 기반 증분 동기화 관리."""

    def __init__(self, db_path: str | Path = "data/mfds_hub.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    def _init_db(self) -> None:
        schema = """
        CREATE TABLE IF NOT EXISTS raw_records (
            record_key TEXT PRIMARY KEY,
            source_name TEXT NOT NULL,
            record_type TEXT NOT NULL,
            external_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            source_url TEXT,
            needs_normalization INTEGER NOT NULL DEFAULT 1,
            fetched_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_raw_pending
            ON raw_records (needs_normalization, record_type);

        CREATE TABLE IF NOT EXISTS normalized_records (
            record_key TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            record_type TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            risk_level TEXT NOT NULL,
            compliance_status TEXT NOT NULL,
            normalized_at TEXT NOT NULL,
            FOREIGN KEY (record_key) REFERENCES raw_records(record_key) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_norm_filters
            ON normalized_records (record_type, risk_level, compliance_status);

        CREATE TABLE IF NOT EXISTS sync_runs (
            run_id TEXT PRIMARY KEY,
            mode TEXT NOT NULL,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            status TEXT NOT NULL,
            fetched_count INTEGER NOT NULL,
            inserted_count INTEGER NOT NULL,
            updated_count INTEGER NOT NULL,
            unchanged_count INTEGER NOT NULL,
            normalized_count INTEGER NOT NULL,
            error_message TEXT
        );
        """
        with self._connect() as conn:
            conn.executescript(schema)

    def upsert_raw_records(self, records: list[RawRecord]) -> dict[str, int]:
        """SHA-256 해시를 비교해 신규/변경분만 needs_normalization=1로 표시."""
        now = _utc_now_iso()
        inserted = 0
        updated = 0
        unchanged = 0

        with self._connect() as conn:
            for rec in records:
                payload_json = json.dumps(rec.raw_payload, ensure_ascii=False, sort_keys=True)
                payload_hash = rec.payload_hash or compute_payload_hash(rec.raw_payload)

                row = conn.execute(
                    "SELECT payload_hash FROM raw_records WHERE record_key = ?",
                    (rec.record_key,),
                ).fetchone()

                if row is None:
                    conn.execute(
                        """
                        INSERT INTO raw_records (
                            record_key, source_name, record_type, external_id,
                            payload_json, payload_hash, source_url,
                            needs_normalization, fetched_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                        """,
                        (
                            rec.record_key,
                            rec.source_name,
                            rec.record_type.value,
                            rec.external_id,
                            payload_json,
                            payload_hash,
                            rec.source_url,
                            now,
                            now,
                        ),
                    )
                    inserted += 1
                elif row["payload_hash"] != payload_hash:
                    conn.execute(
                        """
                        UPDATE raw_records
                        SET payload_json = ?, payload_hash = ?, source_url = ?,
                            needs_normalization = 1, fetched_at = ?, updated_at = ?
                        WHERE record_key = ?
                        """,
                        (payload_json, payload_hash, rec.source_url, now, now, rec.record_key),
                    )
                    updated += 1
                else:
                    conn.execute(
                        "UPDATE raw_records SET fetched_at = ? WHERE record_key = ?",
                        (now, rec.record_key),
                    )
                    unchanged += 1

        return {
            "inserted": inserted,
            "updated": updated,
            "unchanged": unchanged,
            "diff_total": inserted + updated,
        }

    def get_pending_raw_records(
        self,
        limit: int = 100,
        record_type: str | None = None,
    ) -> list[RawRecord]:
        """정규화 대기 중인 신규/변경 raw 레코드 조회."""
        sql = """
            SELECT record_key, source_name, record_type, external_id,
                   payload_json, payload_hash, source_url, fetched_at
            FROM raw_records
            WHERE needs_normalization = 1
        """
        params: list[Any] = []
        if record_type:
            sql += " AND record_type = ?"
            params.append(record_type)
        sql += " ORDER BY updated_at ASC LIMIT ?"
        params.append(limit)

        results: list[RawRecord] = []
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            for row in rows:
                results.append(
                    RawRecord(
                        record_key=row["record_key"],
                        source_name=row["source_name"],
                        record_type=RecordType(row["record_type"]),
                        external_id=row["external_id"],
                        payload_hash=row["payload_hash"],
                        raw_payload=json.loads(row["payload_json"]),
                        source_url=row["source_url"],
                        fetched_at=datetime.fromisoformat(row["fetched_at"]),
                    )
                )
        return results

    def save_normalized_records(
        self, items: list[tuple[str, NormalizedRecord]]
    ) -> int:
        """정규화 완료 레코드 저장 및 raw_records의 대기 플래그 해제."""
        now = _utc_now_iso()
        saved = 0

        with self._connect() as conn:
            for record_key, rec in items:
                payload_json = json.dumps(rec.model_dump(mode="json"), ensure_ascii=False)
                raw_row = conn.execute(
                    "SELECT payload_hash FROM raw_records WHERE record_key = ?",
                    (record_key,),
                ).fetchone()
                payload_hash = (
                    raw_row["payload_hash"]
                    if raw_row
                    else compute_payload_hash(payload_json)
                )

                conn.execute(
                    """
                    INSERT INTO normalized_records (
                        record_key, payload_hash, record_type, payload_json,
                        risk_level, compliance_status, normalized_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(record_key) DO UPDATE SET
                        payload_hash = excluded.payload_hash,
                        record_type = excluded.record_type,
                        payload_json = excluded.payload_json,
                        risk_level = excluded.risk_level,
                        compliance_status = excluded.compliance_status,
                        normalized_at = excluded.normalized_at
                    """,
                    (
                        record_key,
                        payload_hash,
                        rec.record_type.value,
                        payload_json,
                        rec.risk_level.value,
                        rec.compliance_status.value,
                        now,
                    ),
                )
                conn.execute(
                    """
                    UPDATE raw_records
                    SET needs_normalization = 0
                    WHERE record_key = ? AND payload_hash = ?
                    """,
                    (record_key, payload_hash),
                )
                saved += 1

        return saved

    def record_sync_run(self, run: SyncRun) -> None:
        """동기화 실행 이력 저장."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sync_runs (
                    run_id, mode, started_at, finished_at, status,
                    fetched_count, inserted_count, updated_count,
                    unchanged_count, normalized_count, error_message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    finished_at = excluded.finished_at,
                    status = excluded.status,
                    fetched_count = excluded.fetched_count,
                    inserted_count = excluded.inserted_count,
                    updated_count = excluded.updated_count,
                    unchanged_count = excluded.unchanged_count,
                    normalized_count = excluded.normalized_count,
                    error_message = excluded.error_message
                """,
                (
                    run.run_id,
                    run.mode,
                    run.started_at.isoformat(),
                    run.finished_at.isoformat() if run.finished_at else None,
                    run.status,
                    run.fetched_count,
                    run.inserted_count,
                    run.updated_count,
                    run.unchanged_count,
                    run.normalized_count,
                    run.error_message,
                ),
            )

    def export_normalized_json(
        self,
        output_path: str | Path,
        limit: int | None = None,
    ) -> int:
        """정규화된 레코드를 JSON 배열 파일로 내보내기."""
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)

        sql = "SELECT payload_json FROM normalized_records ORDER BY record_key ASC"
        params: list[Any] = []
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)

        items: list[Any] = []
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            for row in rows:
                items.append(json.loads(row["payload_json"]))

        out.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
        return len(items)
