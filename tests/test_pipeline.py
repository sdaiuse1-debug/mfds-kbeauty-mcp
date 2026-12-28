"""Phase 1~2 파이프라인 및 SHA-256 diff / 영문 JSON 스키마 검증 테스트."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

from src.fetcher import MFDSFetcher
from src.models import RawRecord, compute_payload_hash
from src.normalizer import MockNormalizer, SCHEMA_FIELDS
from src.pipeline import run_pipeline


class _MutableMockFetcher(MFDSFetcher):
    """테스트 중 특정 레코드 변형을 시뮬레이션하기 위한 Fetcher."""

    def __init__(self, records: list[RawRecord]) -> None:
        super().__init__(mock=True)
        self._records = records

    def fetch_all(self, num_of_rows: int = 50, page_no: int = 1) -> list[RawRecord]:
        return deepcopy(self._records[:num_of_rows])


def test_pipeline_diff_skip_and_reprocess_on_mutation(tmp_path: Path) -> None:
    db_path = tmp_path / "mfds_test.db"
    export_path = tmp_path / "sample_mock.json"

    base_records = MFDSFetcher(mock=True).fetch_all()
    assert len(base_records) == 6

    fetcher = _MutableMockFetcher(base_records)
    normalizer = MockNormalizer()

    # 1차 실행: 6건 신규 수집·저장·정규화
    first = run_pipeline(
        use_mock=True,
        db_path=db_path,
        export_path=export_path,
        limit=100,
        fetcher=fetcher,
        normalizer=normalizer,
    )
    assert first["fetched"] == 6
    assert first["inserted"] == 6
    assert first["updated"] == 0
    assert first["diff"] == 6
    assert first["normalized"] == 6

    # 2차 실행: 동일 해시 -> diff=0 (전량 스킵)
    second = run_pipeline(
        use_mock=True,
        db_path=db_path,
        export_path=export_path,
        limit=100,
        fetcher=fetcher,
        normalizer=normalizer,
    )
    assert second["fetched"] == 6
    assert second["diff"] == 0
    assert second["unchanged"] == 6
    assert second["normalized"] == 0

    # 3차 실행: 1건 원문 변경 -> 해당 1건만 재처리
    mutated = fetcher._records[4]
    mutated.raw_payload["INGREDIENTS_KO"] += ", 마데카소사이드"
    mutated.payload_hash = compute_payload_hash(mutated.raw_payload)

    third = run_pipeline(
        use_mock=True,
        db_path=db_path,
        export_path=export_path,
        limit=100,
        fetcher=fetcher,
        normalizer=normalizer,
    )
    assert third["fetched"] == 6
    assert third["inserted"] == 0
    assert third["updated"] == 1
    assert third["unchanged"] == 5
    assert third["diff"] == 1
    assert third["normalized"] == 1

    # JSON 스키마 필수 필드 및 INCI 매핑 검증
    exported = json.loads(export_path.read_text(encoding="utf-8"))
    assert len(exported) == 6
    for doc in exported:
        for field in SCHEMA_FIELDS:
            assert field in doc, f"Missing required field: {field}"
        assert isinstance(doc["functional_claims"], list)
        assert isinstance(doc["inci_ingredients"], list)
        assert len(doc["inci_ingredients"]) > 0
        assert doc["risk_level"] in {"HIGH", "MEDIUM", "LOW"}
        assert doc["compliance_status"] in {"RECALLED", "VIOLATION", "APPROVED"}
        assert "not official legal or FDA regulatory advice" in doc["disclaimer"]

    # 변경된 레코드에 Madecassoside가 반영되었는지 확인
    cosrx_doc = next(d for d in exported if d["brand_en"] == "COSRX")
    assert "Madecassoside" in cosrx_doc["inci_ingredients"]
