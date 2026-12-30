from __future__ import annotations

import math
import os
import re
from typing import Any
from urllib.parse import unquote

import httpx

from src.models import RawRecord, RecordType, compute_payload_hash

DATA_GO_KR_ENDPOINTS: dict[RecordType, str] = {
    RecordType.FUNCTIONAL_COSMETIC: (
        "https://apis.data.go.kr/1471000/FtnltCosmRptPrdlstInfoService01/getRptPrdlstInq01"
    ),
    RecordType.RECALL: (
        "https://apis.data.go.kr/1471000/CsmtcsRtrvlSleStpgeInfo/getCsmtcsRtrvlSleStpgeInfo"
    ),
}

INGREDIENTS_ENDPOINT: str = (
    "https://apis.data.go.kr/1471000/CsmtcsIngdCpntInfoService01/getCsmtcsIngdCpntInfoService01"
)


def _normalize_service_key(raw_key: str) -> str:
    """공공데이터포털 Decoding 키 형태로 통일(공백 제거 + httpx params 이중 인코딩 방지)."""
    return unquote(re.sub(r"\s+", "", raw_key))


def build_record_key(record_type: RecordType, external_id: str) -> str:
    """동일 레코드의 내용 변경(diff)을 감지할 수 있도록 안정적인 키 생성."""
    return f"mfds:{record_type.value}:{external_id}"


class MFDSFetcher:
    """식약처(MFDS) 공공데이터포털 OpenAPI 및 Mock 수집기."""

    def __init__(
        self,
        service_key: str | None = None,
        mock: bool = True,
        timeout: float = 45.0,
    ) -> None:
        env_key = (
            os.getenv("MFDS_API_KEY_DECODING")
            or os.getenv("MFDS_API_KEY")
            or os.getenv("DATA_GO_KR_KEY")
            or ""
        )
        self.service_key = _normalize_service_key(service_key or env_key)
        self.mock = mock
        self.timeout = timeout

    def fetch_all(self, num_of_rows: int = 50, page_no: int = 1) -> list[RawRecord]:
        if self.mock:
            return self._mock_records()[:num_of_rows]

        if not self.service_key:
            raise ValueError(
                "MFDS_API_KEY_DECODING (공공데이터포털 Decoding 키)가 설정되지 않았습니다. "
                "--mock 모드를 사용하거나 .env를 확인하세요."
            )

        records: list[RawRecord] = []
        with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
            # 회수·판매중지(전체 소량, 우선 수집) + 기능성화장품 보고품목
            recall_items = self._fetch_endpoint(
                client=client,
                url=DATA_GO_KR_ENDPOINTS[RecordType.RECALL],
                record_type=RecordType.RECALL,
                num_of_rows=min(num_of_rows, 100),
                page_no=page_no,
            )
            records.extend(recall_items)

            remaining = max(0, num_of_rows - len(records))
            if remaining > 0:
                func_items = self._fetch_latest_functional_cosmetics(
                    client=client,
                    url=DATA_GO_KR_ENDPOINTS[RecordType.FUNCTIONAL_COSMETIC],
                    limit=remaining,
                )
                records.extend(func_items)
        return records

    def _extract_items(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        body = (data.get("body") if isinstance(data, dict) else None) or (
            data.get("response", {}).get("body", {}) if isinstance(data, dict) else {}
        )
        items = body.get("items") or []
        if isinstance(items, dict):
            items = items.get("item") or []
        if isinstance(items, dict):
            items = [items]
        return items if isinstance(items, list) else []

    def _extract_total_count(self, data: dict[str, Any]) -> int:
        body = (data.get("body") if isinstance(data, dict) else None) or (
            data.get("response", {}).get("body", {}) if isinstance(data, dict) else {}
        )
        try:
            return int(body.get("totalCount") or 0)
        except (TypeError, ValueError):
            return 0

    def _fetch_latest_functional_cosmetics(
        self, client: httpx.Client, url: str, limit: int
    ) -> list[RawRecord]:
        """기능성화장품 보고품목을 마지막 페이지부터 역순으로 수집해 최신순을 유지."""
        if limit <= 0:
            return []

        resp = client.get(
            url,
            params={
                "serviceKey": self.service_key,
                "pageNo": "1",
                "numOfRows": "1",
                "type": "json",
            },
        )
        resp.raise_for_status()
        total_count = self._extract_total_count(resp.json())
        if total_count <= 0:
            return []

        page_size = 100
        last_page = math.ceil(total_count / page_size)
        record_type = RecordType.FUNCTIONAL_COSMETIC
        records: list[RawRecord] = []
        seen_keys: set[str] = set()

        for page in range(last_page, 0, -1):
            if len(records) >= limit:
                break

            page_resp = client.get(
                url,
                params={
                    "serviceKey": self.service_key,
                    "pageNo": str(page),
                    "numOfRows": str(page_size),
                    "type": "json",
                },
            )
            page_resp.raise_for_status()
            items = self._extract_items(page_resp.json())
            if not items:
                continue

            for idx, item in enumerate(reversed(items), start=1):
                parts = [
                    str(item.get("ENTP_SEQ") or item.get("BIZRNO") or ""),
                    str(item.get("REPORT_DATE") or ""),
                    str(item.get("ITEM_NAME") or idx),
                ]
                external_id = "_".join(p for p in parts if p)
                record_key = build_record_key(record_type, external_id)
                if record_key in seen_keys:
                    continue
                seen_keys.add(record_key)

                records.append(
                    RawRecord(
                        record_key=record_key,
                        source_name="data_go_kr",
                        record_type=record_type,
                        external_id=external_id,
                        payload_hash=compute_payload_hash(item),
                        raw_payload=item,
                        source_url=url,
                    )
                )
                if len(records) >= limit:
                    break

        return records

    def fetch_ingredients_sample(
        self, num_of_rows: int = 100, page_no: int = 1
    ) -> list[dict[str, Any]]:
        """식약처 화장품 원료성분정보(한글 <-> 영문 INCI) 조회."""
        if not self.service_key:
            raise ValueError("MFDS_API_KEY_DECODING가 설정되지 않았습니다.")
        with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
            resp = client.get(
                INGREDIENTS_ENDPOINT,
                params={
                    "serviceKey": self.service_key,
                    "pageNo": str(page_no),
                    "numOfRows": str(num_of_rows),
                    "type": "json",
                },
            )
            resp.raise_for_status()
            data = resp.json()
        return self._extract_items(data)

    def _fetch_endpoint(
        self,
        client: httpx.Client,
        url: str,
        record_type: RecordType,
        num_of_rows: int,
        page_no: int,
    ) -> list[RawRecord]:
        params = {
            "serviceKey": self.service_key,
            "pageNo": str(page_no),
            "numOfRows": str(num_of_rows),
            "type": "json",
        }
        resp = client.get(url, params=params)
        resp.raise_for_status()
        data = resp.json()

        items = self._extract_items(data)

        records: list[RawRecord] = []
        for idx, item in enumerate(items, start=1):
            if record_type == RecordType.RECALL:
                parts = [
                    str(item.get("BIZRNO") or item.get("ENTP_NAME") or ""),
                    str(item.get("ITEM_NAME") or ""),
                    str(item.get("RECALL_COMMAND_DATE") or ""),
                    str(item.get("MAKE_NO") or idx),
                ]
                external_id = "_".join(p for p in parts if p)
            elif record_type == RecordType.FUNCTIONAL_COSMETIC:
                parts = [
                    str(item.get("ENTP_SEQ") or item.get("BIZRNO") or ""),
                    str(item.get("REPORT_DATE") or ""),
                    str(item.get("ITEM_NAME") or idx),
                ]
                external_id = "_".join(p for p in parts if p)
            else:
                external_id = str(
                    item.get("ITEM_SEQ")
                    or item.get("PRDLST_REPORT_NO")
                    or item.get("RECALL_NO")
                    or item.get("DISPOS_NO")
                    or f"{record_type.value}_{page_no}_{idx}"
                )
            records.append(
                RawRecord(
                    record_key=build_record_key(record_type, external_id),
                    source_name="data_go_kr",
                    record_type=record_type,
                    external_id=external_id,
                    payload_hash=compute_payload_hash(item),
                    raw_payload=item,
                    source_url=url,
                )
            )
        return records

    def _mock_records(self) -> list[RawRecord]:
        """실제 식약처 응답 구조와 유사한 K-뷰티 모의 데이터 6건."""
        raw_items: list[tuple[RecordType, str, str, dict[str, Any]]] = [
            (
                RecordType.FUNCTIONAL_COSMETIC,
                "FC-2026-001",
                "https://nedrug.mfds.go.kr/pbp/CCBAE01/getItemDetail?itemSeq=FC-2026-001",
                {
                    "PRDLST_REPORT_NO": "FC-2026-001",
                    "ITEM_NAME": "조선미녀 맑은쌀 선크림 SPF50+ PA++++",
                    "BRAND_EN": "Beauty of Joseon",
                    "ITEM_NAME_EN": "Relief Sun: Rice + Probiotics SPF50+ PA++++",
                    "ENTRPS_NAME": "구다이글로벌",
                    "FUNCTIONAL_TYPE": "자외선차단",
                    "REPORT_DATE": "2026-11-12",
                    "INGREDIENTS_KO": "정제수, 디부틸아디페이트, 징크옥사이드, 나이아신아마이드, 아데노신, 쌀추출물, 부틸렌글라이콜",
                },
            ),
            (
                RecordType.FUNCTIONAL_COSMETIC,
                "FC-2026-002",
                "https://nedrug.mfds.go.kr/pbp/CCBAE01/getItemDetail?itemSeq=FC-2026-002",
                {
                    "PRDLST_REPORT_NO": "FC-2026-002",
                    "ITEM_NAME": "닥터지 블랙 스네일 톤업 세럼",
                    "BRAND_EN": "Dr.G",
                    "ITEM_NAME_EN": "Black Snail Tone-Up Serum",
                    "ENTRPS_NAME": "고운세상코스메틱",
                    "FUNCTIONAL_TYPE": "미백,주름개선",
                    "REPORT_DATE": "2026-12-01",
                    "INGREDIENTS_KO": "정제수, 나이아신아마이드, 달팽이점액여과물, 아데노신, 글리세린, 판테놀",
                },
            ),
            (
                RecordType.ADMIN_DISPOSITION,
                "AD-2026-104",
                "https://nedrug.mfds.go.kr/pbp/CCBAJ01/getDetail?disposNo=AD-2026-104",
                {
                    "DISPOS_NO": "AD-2026-104",
                    "ITEM_NAME": "아누아 어성초 77 진정 토너 기획세트",
                    "BRAND_EN": "Anua",
                    "ITEM_NAME_EN": "Heartleaf 77% Soothing Toner Special Set",
                    "ENTRPS_NAME": "더파운더즈",
                    "DISPOS_REASON": "기능성화장품 심사·보고 범위 이탈 광고(의약품 오인 표시)",
                    "DISPOS_ACTION": "해당 품목 광고업무정지 3개월",
                    "DISPOS_DATE": "2026-12-08",
                    "INGREDIENTS_KO": "약모밀추출물, 정제수, 1,2-헥산다이올, 글리세린, 베타인",
                },
            ),
            (
                RecordType.ADMIN_DISPOSITION,
                "AD-2026-118",
                "https://nedrug.mfds.go.kr/pbp/CCBAJ01/getDetail?disposNo=AD-2026-118",
                {
                    "DISPOS_NO": "AD-2026-118",
                    "ITEM_NAME": "라네즈 워터뱅크 블루 히알루로닉 크림",
                    "BRAND_EN": "LANEIGE",
                    "ITEM_NAME_EN": "Water Bank Blue Hyaluronic Cream",
                    "ENTRPS_NAME": "아모레퍼시픽",
                    "DISPOS_REASON": "제조번호별 품질검사 기록서 일부 누락",
                    "DISPOS_ACTION": "제조업무정지 15일",
                    "DISPOS_DATE": "2026-12-14",
                    "INGREDIENTS_KO": "정제수, 부틸렌글라이콜, 글리세린, 스쿠알란, 가수분해히알루론산, 세라마이드엔피",
                },
            ),
            (
                RecordType.RECALL,
                "RC-2026-019",
                "https://nedrug.mfds.go.kr/pbp/CCBAI01/getDetail?recallNo=RC-2026-019",
                {
                    "RECALL_NO": "RC-2026-019",
                    "ITEM_NAME": "코스알엑스 시카 핏 클렌징 폼",
                    "BRAND_EN": "COSRX",
                    "ITEM_NAME_EN": "Cica Fit Cleansing Foam",
                    "ENTRPS_NAME": "코스알엑스",
                    "RECALL_REASON": "사용기한 내 미생물 한도시험 부적합",
                    "RECALL_ACTION": "위해화장품 회수 및 판매중지(제조번호 C2604A)",
                    "RECALL_DATE": "2026-12-18",
                    "INGREDIENTS_KO": "정제수, 미리스틱애씨드, 글리세린, 수산화칼륨, 병풀추출물, 살리실릭애씨드",
                },
            ),
            (
                RecordType.RECALL,
                "RC-2026-022",
                "https://nedrug.mfds.go.kr/pbp/CCBAI01/getDetail?recallNo=RC-2026-022",
                {
                    "RECALL_NO": "RC-2026-022",
                    "ITEM_NAME": "토리든 다이브인 저분자 히알루론산 앰플",
                    "BRAND_EN": "Torriden",
                    "ITEM_NAME_EN": "DIVE-IN Low Molecular Hyaluronic Acid Serum",
                    "ENTRPS_NAME": "토리든",
                    "RECALL_REASON": "보존료 함량 기준 초과(페녹시에탄올)",
                    "RECALL_ACTION": "위해화장품 회수·폐기 명령",
                    "RECALL_DATE": "2026-12-22",
                    "INGREDIENTS_KO": "정제수, 부틸렌글라이콜, 소듐하이알루로네이트, 판테놀, 페녹시에탄올, 알란토인",
                },
            ),
        ]

        records: list[RawRecord] = []
        for record_type, external_id, source_url, item in raw_items:
            records.append(
                RawRecord(
                    record_key=build_record_key(record_type, external_id),
                    source_name="mfds_mock",
                    record_type=record_type,
                    external_id=external_id,
                    payload_hash=compute_payload_hash(item),
                    raw_payload=item,
                    source_url=source_url,
                )
            )
        return records
