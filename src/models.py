from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

DEFAULT_DISCLAIMER = (
    "Public Korean MFDS data translated for informational/pre-screening purposes only; "
    "not official legal or FDA regulatory advice."
)


def compute_payload_hash(payload: dict[str, Any] | str) -> str:
    canonical = (
        payload
        if isinstance(payload, str)
        else json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class RecordType(StrEnum):
    RECALL = "recall"
    ADMIN_DISPOSITION = "admin_disposition"
    FUNCTIONAL_COSMETIC = "functional_cosmetic"


class ComplianceStatus(StrEnum):
    RECALLED = "RECALLED"
    VIOLATION = "VIOLATION"
    APPROVED = "APPROVED"


class RiskLevel(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class RawRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    record_key: str = Field(..., min_length=1)
    source_name: str = Field(default="mfds_openapi", min_length=1)
    record_type: RecordType
    external_id: str = Field(..., min_length=1)
    payload_hash: str = Field(..., min_length=64, max_length=64)
    raw_payload: dict[str, Any] = Field(default_factory=dict)
    source_url: str | None = None
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class NormalizedRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(..., min_length=1)
    record_type: RecordType
    product_name_ko: str = Field(..., min_length=1)
    product_name_en: str = Field(..., min_length=1)
    brand_en: str = Field(..., min_length=1)
    manufacturer_ko: str = Field(..., min_length=1)
    functional_claims: list[str] = Field(default_factory=list)
    inci_ingredients: list[str] = Field(default_factory=list)
    compliance_status: ComplianceStatus
    risk_level: RiskLevel
    action_summary_en: str = Field(..., min_length=1)
    effective_date: date
    source_url: str = Field(..., min_length=1)
    last_verified_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    disclaimer: str = Field(default=DEFAULT_DISCLAIMER, min_length=1)

    @field_validator("functional_claims", "inci_ingredients", mode="before")
    @classmethod
    def _clean_string_list(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            items = [value]
        else:
            items = list(value)
        cleaned: list[str] = []
        for item in items:
            text = str(item).strip()
            if text and text not in cleaned:
                cleaned.append(text)
        return cleaned


class SyncRun(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    run_id: str = Field(..., min_length=1)
    mode: str = Field(default="mock", min_length=1)
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    finished_at: datetime | None = None
    status: str = Field(default="running", min_length=1)
    fetched_count: int = Field(default=0, ge=0)
    inserted_count: int = Field(default=0, ge=0)
    updated_count: int = Field(default=0, ge=0)
    unchanged_count: int = Field(default=0, ge=0)
    normalized_count: int = Field(default=0, ge=0)
    error_message: str | None = None
