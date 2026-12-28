"""로컬 한글 화장품 성분 -> INCI 영문 매핑 사전 (KO_TO_INCI + data/inci_dict.json)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable

DEFAULT_INCI_DICT_PATH = Path("data/inci_dict.json")

KO_TO_INCI: dict[str, str] = {
    "정제수": "Water",
    "부틸렌글라이콜": "Butylene Glycol",
    "1,2-헥산다이올": "1,2-Hexanediol",
    "나이아신아마이드": "Niacinamide",
    "아데노신": "Adenosine",
    "징크옥사이드": "Zinc Oxide",
    "산화아연": "Zinc Oxide",
    "티타늄디옥사이드": "Titanium Dioxide",
    "이산화티타늄": "Titanium Dioxide",
    "히알루론산": "Sodium Hyaluronate",
    "소듐하이알루로네이트": "Sodium Hyaluronate",
    "가수분해히알루론산": "Hydrolyzed Hyaluronic Acid",
    "병풀추출물": "Centella Asiatica Extract",
    "레티놀": "Retinol",
    "레티날": "Retinal",
    "살리실릭애씨드": "Salicylic Acid",
    "판테놀": "Panthenol",
    "세라마이드엔피": "Ceramide NP",
    "세라마이드이오피": "Ceramide EOP",
    "세라마이드에이피": "Ceramide AP",
    "글리세린": "Glycerin",
    "스쿠알란": "Squalane",
    "알란토인": "Allantoin",
    "베타인": "Betaine",
    "마데카소사이드": "Madecassoside",
    "아시아티코사이드": "Asiaticoside",
    "토코페롤": "Tocopherol",
    "아스코빅애씨드": "Ascorbic Acid",
    "에칠아스코빌에터": "3-O-Ethyl Ascorbic Acid",
    "바쿠치올": "Bakuchiol",
    "글루타치온": "Glutathione",
    "아하": "Glycolic Acid",
    "글라이콜릭애씨드": "Glycolic Acid",
    "락틱애씨드": "Lactic Acid",
    "만델릭애씨드": "Mandelic Acid",
    "비사보롤": "Bisabolol",
    "어성초추출물": "Houttuynia Cordata Extract",
    "약모밀추출물": "Houttuynia Cordata Extract",
    "쌀추출물": "Oryza Sativa (Rice) Extract",
    "티트리잎추출물": "Melaleuca Alternifolia (Tea Tree) Leaf Extract",
    "프로폴리스추출물": "Propolis Extract",
    "달팽이점액여과물": "Snail Secretion Filtrate",
    "디부틸아디페이트": "Dibutyl Adipate",
    "미리스틱애씨드": "Myristic Acid",
    "수산화칼륨": "Potassium Hydroxide",
    "페녹시에탄올": "Phenoxyethanol",
}

_NORM_RE = re.compile(r"[\s·・()\[\]/_-]+")

_DICT_CACHE: dict[str, str] | None = None
_NORM_CACHE: dict[str, str] | None = None


def _normalize_ko(name: str) -> str:
    return _NORM_RE.sub("", name.strip().lower())


def _build_merged_dict(dict_path: Path) -> dict[str, str]:
    merged = dict(KO_TO_INCI)
    if dict_path.exists():
        try:
            loaded = json.loads(dict_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                for k, v in loaded.items():
                    key = str(k).strip()
                    val = str(v).strip()
                    if key and val:
                        merged[key] = val
        except Exception:
            pass
    return merged


def reload_inci_dict(path: Path | str | None = None) -> dict[str, str]:
    """data/inci_dict.json을 재로드해 KO_TO_INCI와 병합·캐시 갱신."""
    global _DICT_CACHE, _NORM_CACHE
    target = Path(path) if path is not None else DEFAULT_INCI_DICT_PATH
    merged = _build_merged_dict(target)
    _DICT_CACHE = merged
    _NORM_CACHE = {_normalize_ko(k): v for k, v in merged.items() if _normalize_ko(k)}
    return merged


def _get_dicts() -> tuple[dict[str, str], dict[str, str]]:
    if _DICT_CACHE is None or _NORM_CACHE is None:
        reload_inci_dict(DEFAULT_INCI_DICT_PATH)
    assert _DICT_CACHE is not None and _NORM_CACHE is not None
    return _DICT_CACHE, _NORM_CACHE


def map_ingredients_to_inci(
    raw_ingredients: Iterable[str],
) -> tuple[list[str], list[str]]:
    """성분 목록을 (매핑된 INCI 리스트, 미매핑 원본 리스트)로 분리 반환."""
    exact_dict, norm_dict = _get_dicts()

    mapped: list[str] = []
    unmapped: list[str] = []
    seen_mapped: set[str] = set()
    seen_unmapped: set[str] = set()

    for item in raw_ingredients:
        cleaned = item.strip()
        if not cleaned:
            continue
        inci = exact_dict.get(cleaned) or norm_dict.get(_normalize_ko(cleaned))
        if inci:
            if inci not in seen_mapped:
                seen_mapped.add(inci)
                mapped.append(inci)
        else:
            if cleaned not in seen_unmapped:
                seen_unmapped.add(cleaned)
                unmapped.append(cleaned)

    return mapped, unmapped
