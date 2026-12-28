"""식약처 화장품 원료성분정보 API -> 로컬 INCI 사전(data/inci_dict.json) 동기화 CLI."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

API_URL = (
    "https://apis.data.go.kr/1471000/"
    "CsmtcsIngdCpntInfoService01/getCsmtcsIngdCpntInfoService01"
)
_SPLIT_RE = re.compile(r"[,;]+")


def _load_dotenv(dotenv_path: Path = Path(".env")) -> None:
    if not dotenv_path.exists():
        return
    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        os.environ.setdefault(key, val)


def _extract_items(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    body = payload.get("body") or payload.get("response", {}).get("body") or {}
    total_count = int(body.get("totalCount") or 0)
    items = body.get("items") or []
    if isinstance(items, dict):
        items = items.get("item") or []
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list):
        items = []
    return items, total_count


def _fetch_page(
    api_key: str, page_no: int, num_of_rows: int, timeout: int = 30
) -> dict[str, Any]:
    params = {
        "serviceKey": re.sub(r"\s+", "", api_key),
        "pageNo": str(page_no),
        "numOfRows": str(num_of_rows),
        "type": "json",
    }
    url = f"{API_URL}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw)


def sync_inci_dict(
    api_key: str,
    max_pages: int = 5,
    rows: int = 100,
    out_path: Path = Path("data/inci_dict.json"),
) -> dict[str, str]:
    mapping: dict[str, str] = {}
    if out_path.exists():
        try:
            existing = json.loads(out_path.read_text(encoding="utf-8"))
            if isinstance(existing, dict):
                mapping.update(existing)
        except Exception:
            pass

    page = 1
    total_pages: int | None = None

    while True:
        if max_pages > 0 and page > max_pages:
            break
        if total_pages is not None and page > total_pages:
            break

        payload = _fetch_page(api_key=api_key, page_no=page, num_of_rows=rows)
        items, total_count = _extract_items(payload)
        if total_count > 0 and total_pages is None:
            total_pages = math.ceil(total_count / rows)
        if not items:
            break

        for item in items:
            eng = str(item.get("INGR_ENG_NAME") or "").strip()
            if not eng:
                continue

            kor = str(item.get("INGR_KOR_NAME") or "").strip()
            if kor:
                mapping[kor] = eng

            synonym_raw = str(item.get("INGR_SYNONYM") or "").strip()
            if synonym_raw:
                for syn in _SPLIT_RE.split(synonym_raw):
                    cleaned = syn.strip()
                    if cleaned:
                        mapping[cleaned] = eng

        page += 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(mapping, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return mapping


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MFDS INCI 성분 사전 동기화")
    parser.add_argument("--max-pages", type=int, default=5, help="0이면 전체 페이지 수집")
    parser.add_argument("--rows", type=int, default=100, help="페이지당 건수")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("data/inci_dict.json"),
        help="출력 JSON 경로",
    )
    args = parser.parse_args(argv)

    _load_dotenv()
    api_key = os.getenv("MFDS_API_KEY_DECODING", "").strip()
    if not api_key:
        print(
            "MFDS_API_KEY_DECODING is not set in .env or environment.",
            file=sys.stderr,
        )
        return 1

    synced = sync_inci_dict(
        api_key=api_key,
        max_pages=args.max_pages,
        rows=args.rows,
        out_path=args.out,
    )
    print(f"Synced {len(synced)} INCI entries -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
