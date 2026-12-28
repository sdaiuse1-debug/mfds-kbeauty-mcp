"""Phase 1~2 CLI 파이프라인: 수집 -> SHA-256 diff 저장 -> 신규/변경분 정규화 -> JSON 출력."""

from __future__ import annotations

import argparse
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from src.fetcher import MFDSFetcher
from src.models import SyncRun
from src.normalizer import CDPBridgeNormalizer, MockNormalizer, Normalizer
from src.storage import MFDSStorage


def run_pipeline(
    *,
    use_mock: bool = True,
    db_path: Path = Path("data/mfds_hub.db"),
    export_path: Path = Path("data/sample_mock.json"),
    limit: int = 100,
    normalizer_mode: str = "mock",
    fetcher: MFDSFetcher | None = None,
    normalizer: Normalizer | None = None,
) -> dict[str, Any]:
    load_dotenv(".env")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    export_path.parent.mkdir(parents=True, exist_ok=True)

    run = SyncRun(
        run_id=f"run-{uuid.uuid4().hex[:12]}",
        mode="mock" if use_mock else "live",
        started_at=datetime.now(timezone.utc),
    )

    storage = MFDSStorage(db_path)
    active_fetcher = fetcher or MFDSFetcher(mock=use_mock)
    active_normalizer: Normalizer = normalizer or (
        CDPBridgeNormalizer() if normalizer_mode == "cdp" else MockNormalizer()
    )

    try:
        raw_records = active_fetcher.fetch_all(num_of_rows=limit)
        diff_stats = storage.upsert_raw_records(raw_records)

        pending = storage.get_pending_raw_records(limit=limit)
        normalized_items = active_normalizer.normalize_batch(pending) if pending else []
        normalized_count = storage.save_normalized_records(normalized_items)

        exported_count = storage.export_normalized_json(export_path)

        run.fetched_count = len(raw_records)
        run.inserted_count = diff_stats["inserted"]
        run.updated_count = diff_stats["updated"]
        run.unchanged_count = diff_stats["unchanged"]
        run.normalized_count = normalized_count
        run.status = "success"
        run.finished_at = datetime.now(timezone.utc)
        storage.record_sync_run(run)

        return {
            "run_id": run.run_id,
            "mode": run.mode,
            "fetched": run.fetched_count,
            "inserted": run.inserted_count,
            "updated": run.updated_count,
            "unchanged": run.unchanged_count,
            "diff": diff_stats["diff_total"],
            "normalized": run.normalized_count,
            "exported_count": exported_count,
            "export_path": str(export_path),
            "db_path": str(db_path),
        }
    except Exception as exc:
        run.status = "failed"
        run.error_message = str(exc)
        run.finished_at = datetime.now(timezone.utc)
        storage.record_sync_run(run)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description="MFDS MCP Hub Phase 1-2 Pipeline")
    parser.add_argument("--mock", action="store_true", help="Use mock MFDS dataset (no API key required)")
    parser.add_argument("--db", type=Path, default=Path("data/mfds_hub.db"))
    parser.add_argument("--export", type=Path, default=Path("data/sample_mock.json"))
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument(
        "--normalizer",
        choices=["mock", "cdp"],
        default="mock",
        help="Normalization backend (mock=rule+INCI, cdp=cdp-bridge LLM)",
    )
    args = parser.parse_args()

    summary = run_pipeline(
        use_mock=args.mock,
        db_path=args.db,
        export_path=args.export,
        limit=args.limit,
        normalizer_mode=args.normalizer,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
