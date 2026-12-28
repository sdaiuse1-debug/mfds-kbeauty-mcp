from __future__ import annotations

from typing import Any

RISK_ORDER: dict[str, int] = {
    "HIGH": 0,
    "MEDIUM": 1,
    "LOW": 2,
}


def _normalize_str(value: Any) -> str:
    return str(value or "").strip().lower()


def _matches_query(record: dict[str, Any], query_norm: str) -> bool:
    if not query_norm:
        return True

    text_fields = [
        record.get("product_name_ko"),
        record.get("product_name_en"),
        record.get("brand_en"),
        record.get("manufacturer_ko"),
        record.get("action_summary_en"),
        record.get("compliance_status"),
    ]
    if any(query_norm in _normalize_str(v) for v in text_fields):
        return True

    inci_list = record.get("inci_ingredients") or []
    if any(query_norm in _normalize_str(ing) for ing in inci_list):
        return True

    claims = record.get("functional_claims") or []
    if any(query_norm in _normalize_str(claim) for claim in claims):
        return True

    return False


def filter_records(
    records: list[dict[str, Any]],
    query: str = "",
    record_type: str = "all",
    risk_level: str = "all",
    limit: int = 20,
) -> list[dict[str, Any]]:
    query_norm = _normalize_str(query)
    rtype_norm = (record_type or "all").strip()
    risk_norm = (risk_level or "all").strip().upper()
    safe_limit = max(1, min(int(limit or 20), 100))

    filtered: list[dict[str, Any]] = []
    for rec in records:
        if rtype_norm.lower() != "all" and rec.get("record_type") != rtype_norm:
            continue
        if risk_norm != "ALL" and str(rec.get("risk_level", "")).upper() != risk_norm:
            continue
        if not _matches_query(rec, query_norm):
            continue
        filtered.append(rec)

    filtered.sort(
        key=lambda r: (
            RISK_ORDER.get(str(r.get("risk_level", "")).upper(), 99),
            [-ord(ch) for ch in str(r.get("effective_date") or "")[:16]],
        )
    )

    return filtered[:safe_limit]
