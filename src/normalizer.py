"""MFDS 레코드 영문 JSON 스키마 정규화기 (Mock + CDP Bridge 실전)."""

from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from src.inci_mapper import map_ingredients_to_inci
from src.models import (
    ComplianceStatus,
    NormalizedRecord,
    RawRecord,
    RecordType,
    RiskLevel,
)

SCHEMA_FIELDS: tuple[str, ...] = (
    "query",
    "record_type",
    "product_name_ko",
    "product_name_en",
    "brand_en",
    "manufacturer_ko",
    "functional_claims",
    "inci_ingredients",
    "compliance_status",
    "risk_level",
    "action_summary_en",
    "effective_date",
    "source_url",
    "last_verified_at",
    "disclaimer",
)

_CLAIM_MAP: dict[str, str] = {
    "자외선차단": "UV_PROTECTION",
    "미백": "WHITENING",
    "주름개선": "ANTI_WRINKLE",
    "uv": "UV_PROTECTION",
    "whitening": "WHITENING",
    "anti_wrinkle": "ANTI_WRINKLE",
}

_BRIDGE_LOG_RE = re.compile(r"^\[CDP Bridge\].*$")
_FENCE_START_RE = re.compile(r"^```(?:json)?\s*$", re.IGNORECASE)
_FENCE_END_RE = re.compile(r"^```\s*$")


class Normalizer(Protocol):
    def normalize_batch(
        self, records: list[RawRecord]
    ) -> list[tuple[str, NormalizedRecord]]:
        ...


def _extract_ingredients(payload: dict[str, Any]) -> list[str]:
    val = (
        payload.get("INGREDIENTS_KO")
        or payload.get("ingredients")
        or payload.get("raw_ingredients")
        or []
    )
    if isinstance(val, list):
        return [str(x) for x in val]
    if isinstance(val, str):
        return [part.strip() for part in val.replace(";", ",").split(",") if part.strip()]
    return []


def _extract_claims(payload: dict[str, Any]) -> list[str]:
    claims = payload.get("FUNCTIONAL_TYPE") or payload.get("functional_claims") or []
    if isinstance(claims, str):
        claims = [c.strip() for c in claims.split(",") if c.strip()]
    out: list[str] = []
    for c in claims:
        key = str(c).strip().lower()
        mapped = _CLAIM_MAP.get(key) or _CLAIM_MAP.get(str(c).strip()) or str(c).strip().upper()
        if mapped and mapped not in out:
            out.append(mapped)

    if payload.get("SPF") or payload.get("PA"):
        if "UV_PROTECTION" not in out:
            out.append("UV_PROTECTION")
    ee_text = str(payload.get("EE_NAME") or payload.get("EE_DOC_DATA") or "")
    if "자외선" in ee_text and "UV_PROTECTION" not in out:
        out.append("UV_PROTECTION")
    if "미백" in ee_text and "WHITENING" not in out:
        out.append("WHITENING")
    if "주름" in ee_text and "ANTI_WRINKLE" not in out:
        out.append("ANTI_WRINKLE")
    return out


def _parse_effective_date(payload: dict[str, Any]) -> date:
    raw_date = (
        payload.get("RECALL_COMMAND_DATE")
        or payload.get("RECALL_DATE")
        or payload.get("DISPOS_DATE")
        or payload.get("REPORT_DATE")
        or payload.get("effective_date")
        or "2026-12-20"
    )
    text = str(raw_date).strip()
    if len(text) == 8 and text.isdigit():
        text = f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    try:
        return date.fromisoformat(text)
    except ValueError:
        return date(2026, 12, 20)


def _infer_status_and_risk(
    record_type: RecordType,
) -> tuple[ComplianceStatus, RiskLevel]:
    if record_type == RecordType.RECALL:
        return ComplianceStatus.RECALLED, RiskLevel.HIGH
    if record_type == RecordType.ADMIN_DISPOSITION:
        return ComplianceStatus.VIOLATION, RiskLevel.MEDIUM
    return ComplianceStatus.APPROVED, RiskLevel.LOW


class MockNormalizer:
    """API/LLM 없이 규칙 + INCI 사전 매핑으로 가이드 3장 스키마 생성."""

    def normalize_batch(
        self, records: list[RawRecord]
    ) -> list[tuple[str, NormalizedRecord]]:
        now_utc = datetime.now(timezone.utc)
        results: list[tuple[str, NormalizedRecord]] = []

        for rec in records:
            payload = rec.raw_payload
            product_ko = str(payload.get("ITEM_NAME") or payload.get("product_name_ko") or rec.external_id)
            manufacturer_ko = str(
                payload.get("ENTP_NAME")
                or payload.get("ENTRPS_NAME")
                or payload.get("MANUF_NAME")
                or payload.get("manufacturer_ko")
                or "Unknown"
            )
            brand_en = str(payload.get("BRAND_EN") or payload.get("brand_en") or manufacturer_ko)
            product_en = str(payload.get("ITEM_NAME_EN") or payload.get("product_name_en") or product_ko)

            inci_list, unmapped_ko = map_ingredients_to_inci(_extract_ingredients(payload))
            claims = _extract_claims(payload)
            status, risk = _infer_status_and_risk(rec.record_type)

            if status == ComplianceStatus.RECALLED:
                reason = payload.get("RECALL_REASON") or payload.get("DISPS_CONT") or "Safety non-compliance"
                etc = payload.get("ETC")
                extra = f" ({etc})" if etc else ""
                summary = f"MFDS recall & sales suspension issued for {product_en} (KR disposition: {reason}{extra})."
            elif status == ComplianceStatus.VIOLATION:
                action = payload.get("DISPOS_ACTION") or "Administrative penalty"
                summary = f"MFDS administrative violation recorded for {product_en} (KR action: {action})."
            else:
                claim_txt = ", ".join(claims) if claims else "GENERAL_COSMETIC"
                summary = f"MFDS functional cosmetic report verified for {product_en} ({claim_txt})."

            if unmapped_ko:
                summary = f"{summary} Unmapped KO ingredients: {', '.join(unmapped_ko)}."

            normalized = NormalizedRecord(
                query=f"{brand_en} {product_en}".strip(),
                record_type=rec.record_type,
                product_name_ko=product_ko,
                product_name_en=product_en,
                brand_en=brand_en,
                manufacturer_ko=manufacturer_ko,
                functional_claims=claims,
                inci_ingredients=inci_list,
                compliance_status=status,
                risk_level=risk,
                action_summary_en=summary,
                effective_date=_parse_effective_date(payload),
                source_url=rec.source_url or "https://nedrug.mfds.go.kr/",
                last_verified_at=now_utc,
            )
            results.append((rec.record_key, normalized))

        return results


def _strip_bridge_output(stdout: str) -> str:
    cleaned_lines: list[str] = []
    for line in stdout.splitlines():
        stripped = line.strip()
        if _BRIDGE_LOG_RE.match(stripped):
            continue
        if _FENCE_START_RE.match(stripped) or _FENCE_END_RE.match(stripped):
            continue
        cleaned_lines.append(line)
    text = "\n".join(cleaned_lines).strip()
    start = text.find("[")
    end = text.rfind("]")
    if start != -1 and end != -1 and end >= start:
        return text[start : end + 1]
    return text


class CDPBridgeNormalizer:
    """Phase 2: $HOME/cdp-bridge/cdp_chat_bridge.py 배치 영문 정규화 연동."""

    def __init__(
        self,
        bridge_python: Path | None = None,
        bridge_script: Path | None = None,
        fallback: Normalizer | None = None,
        timeout_sec: int = 300,
        batch_size: int = 20,
    ) -> None:
        self.bridge_python = bridge_python or Path(
            os.getenv("CDP_BRIDGE_PYTHON", os.path.expanduser("~/cdp-bridge/venv/bin/python"))
        )
        self.bridge_script = bridge_script or Path(
            os.getenv("CDP_BRIDGE_SCRIPT", os.path.expanduser("~/cdp-bridge/cdp_chat_bridge.py"))
        )
        self.fallback = fallback or MockNormalizer()
        self.timeout_sec = timeout_sec
        self.batch_size = max(1, batch_size)

    def _build_prompt(self, records: list[RawRecord]) -> str:
        compact_items: list[dict[str, Any]] = []
        for rec in records:
            payload = rec.raw_payload
            mapped_inci, unmapped_ko = map_ingredients_to_inci(_extract_ingredients(payload))
            status, risk = _infer_status_and_risk(rec.record_type)
            compact_items.append(
                {
                    "record_key": rec.record_key,
                    "record_type": rec.record_type.value,
                    "product_name_ko": payload.get("ITEM_NAME") or payload.get("product_name_ko") or rec.external_id,
                    "manufacturer_ko": payload.get("ENTP_NAME") or payload.get("ENTRPS_NAME") or payload.get("MANUF_NAME") or "Unknown",
                    "functional_claims": _extract_claims(payload),
                    "compliance_status": status.value,
                    "risk_level": risk.value,
                    "effective_date": _parse_effective_date(payload).isoformat(),
                    "mapped_inci": mapped_inci,
                    "unmapped_ko": unmapped_ko,
                    "disposition_ko": (
                        payload.get("RECALL_REASON")
                        or payload.get("DISPS_CONT")
                        or payload.get("DISPOS_ACTION")
                        or ""
                    ),
                    "etc": payload.get("ETC") or "",
                }
            )
        return (
            "Return ONLY a valid JSON array (no markdown, no explanation) with one object per input item. "
            "Required keys for each object: record_key, query, record_type, product_name_ko, product_name_en, "
            "brand_en, manufacturer_ko, functional_claims (list), inci_ingredients (list), compliance_status "
            "(RECALLED|VIOLATION|APPROVED), risk_level (HIGH|MEDIUM|LOW), action_summary_en (1 concise English sentence), "
            "effective_date (YYYY-MM-DD). Keep mapped_inci in inci_ingredients and translate any unmapped_ko to INCI; "
            "translate product_name_ko, manufacturer/brand, and disposition_ko/etc into natural English.\n"
            + json.dumps(compact_items, ensure_ascii=False)
        )

    def _invoke_chunk(self, chunk: list[RawRecord]) -> dict[str, NormalizedRecord]:
        if not chunk:
            return {}
        if not self.bridge_python.exists() or not self.bridge_script.exists():
            return {}

        prompt = self._build_prompt(chunk)
        proc = subprocess.run(
            [
                str(self.bridge_python),
                str(self.bridge_script),
                "--mode",
                "chat",
                "--model",
                "자동",
                "--new-chat",
                "--prompt",
                prompt,
            ],
            capture_output=True,
            text=True,
            timeout=self.timeout_sec,
            check=False,
        )
        if proc.returncode != 0:
            return {}

        cleaned = _strip_bridge_output(proc.stdout)
        try:
            parsed = json.loads(cleaned)
        except Exception:
            return {}
        if not isinstance(parsed, list):
            return {}

        key_to_rec = {rec.record_key: rec for rec in chunk}
        validated: dict[str, NormalizedRecord] = {}

        for idx, item in enumerate(parsed):
            if not isinstance(item, dict):
                continue
            rec_key = str(item.get("record_key") or "").strip()
            if not rec_key and idx < len(chunk):
                rec_key = chunk[idx].record_key
            rec = key_to_rec.get(rec_key)
            if rec is None:
                continue
            try:
                candidate = dict(item)
                candidate.pop("record_key", None)
                candidate.setdefault("record_type", rec.record_type)
                candidate.setdefault("source_url", rec.source_url or "https://nedrug.mfds.go.kr/")
                candidate.setdefault("last_verified_at", datetime.now(timezone.utc).isoformat())
                validated[rec_key] = NormalizedRecord.model_validate(candidate)
            except Exception:
                continue

        return validated

    def normalize_batch(
        self, records: list[RawRecord]
    ) -> list[tuple[str, NormalizedRecord]]:
        if not records:
            return []

        results_by_key: dict[str, NormalizedRecord] = {}

        for start in range(0, len(records), self.batch_size):
            chunk = records[start : start + self.batch_size]
            first_pass = self._invoke_chunk(chunk)
            results_by_key.update(first_pass)

            missing = [rec for rec in chunk if rec.record_key not in results_by_key]
            if missing:
                retry_pass = self._invoke_chunk(missing)
                results_by_key.update(retry_pass)

            still_missing = [rec for rec in chunk if rec.record_key not in results_by_key]
            if still_missing:
                for key, fallback_rec in self.fallback.normalize_batch(still_missing):
                    results_by_key[key] = fallback_rec

        return [(rec.record_key, results_by_key[rec.record_key]) for rec in records]
