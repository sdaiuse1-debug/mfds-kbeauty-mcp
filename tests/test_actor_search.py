from __future__ import annotations

from apify_actor.src.search import filter_records

SAMPLE_RECORDS = [
    {
        "record_type": "functional_cosmetic",
        "product_name_ko": "나이아신아마이드 세럼",
        "product_name_en": "Niacinamide Serum",
        "brand_en": "SeoulGlow",
        "manufacturer_ko": "코스맥스",
        "functional_claims": ["WHITENING"],
        "inci_ingredients": ["Niacinamide", "Zinc Oxide"],
        "compliance_status": "APPROVED",
        "risk_level": "LOW",
        "action_summary_en": "Approved whitening cosmetic.",
        "effective_date": "2026-12-20",
    },
    {
        "record_type": "recall",
        "product_name_ko": "시카 진정 크림",
        "product_name_en": "Cica Soothing Cream",
        "brand_en": "HanLab",
        "manufacturer_ko": "한국콜마",
        "functional_claims": [],
        "inci_ingredients": ["Centella Asiatica Extract", "Adenosine"],
        "compliance_status": "RECALLED",
        "risk_level": "HIGH",
        "action_summary_en": "Mandatory recall due to microbial contamination.",
        "effective_date": "2026-12-18",
    },
    {
        "record_type": "admin_disposition",
        "product_name_ko": "선스틱 프로",
        "product_name_en": "Sun Stick Pro",
        "brand_en": "K-Derma",
        "manufacturer_ko": "비앤비코리아",
        "functional_claims": ["UV_PROTECTION"],
        "inci_ingredients": ["Titanium Dioxide", "Niacinamide"],
        "compliance_status": "VIOLATION",
        "risk_level": "MEDIUM",
        "action_summary_en": "Sales suspension for labeling omission.",
        "effective_date": "2026-12-25",
    },
    {
        "record_type": "recall",
        "product_name_ko": "레티놀 앰플",
        "product_name_en": "Retinol Ampoule",
        "brand_en": "SeoulGlow",
        "manufacturer_ko": "코스맥스",
        "functional_claims": ["ANTI_WRINKLE"],
        "inci_ingredients": ["Retinol"],
        "compliance_status": "RECALLED",
        "risk_level": "HIGH",
        "action_summary_en": "Recall due to unregistered ingredient.",
        "effective_date": "2026-12-27",
    },
]


def test_query_korean_english_and_inci() -> None:
    assert len(filter_records(SAMPLE_RECORDS, query="나이아신아마이드")) == 1
    assert len(filter_records(SAMPLE_RECORDS, query="Sun Stick")) == 1
    assert len(filter_records(SAMPLE_RECORDS, query="Niacinamide")) == 2


def test_record_type_and_risk_level_filters() -> None:
    recalls = filter_records(SAMPLE_RECORDS, record_type="recall")
    assert len(recalls) == 2
    assert all(r["record_type"] == "recall" for r in recalls)

    medium = filter_records(SAMPLE_RECORDS, risk_level="MEDIUM")
    assert len(medium) == 1
    assert medium[0]["product_name_en"] == "Sun Stick Pro"


def test_risk_priority_order_high_medium_low() -> None:
    results = filter_records(SAMPLE_RECORDS, limit=10)
    assert [r["risk_level"] for r in results] == ["HIGH", "HIGH", "MEDIUM", "LOW"]
    assert results[0]["product_name_en"] == "Retinol Ampoule"
    assert results[1]["product_name_en"] == "Cica Soothing Cream"


def test_limit_enforcement() -> None:
    results = filter_records(SAMPLE_RECORDS, limit=2)
    assert len(results) == 2
    assert [r["risk_level"] for r in results] == ["HIGH", "HIGH"]
