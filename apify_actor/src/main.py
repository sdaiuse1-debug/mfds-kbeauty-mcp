from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
from apify import Actor

from .search import filter_records

FALLBACK_INDEX_PATH = Path(__file__).resolve().parent / "fallback_index.json"
DEFAULT_INDEX_URL = (
    "https://raw.githubusercontent.com/sdaiuse1-debug/mfds-kbeauty-mcp/main/data/latest_index.json"
)


def _extract_records(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)]
    if isinstance(payload, dict):
        for key in ("records", "items", "data"):
            val = payload.get(key)
            if isinstance(val, list):
                return [r for r in val if isinstance(r, dict)]
    return []


def _load_fallback_index() -> list[dict[str, Any]]:
    if not FALLBACK_INDEX_PATH.exists():
        return []
    data = json.loads(FALLBACK_INDEX_PATH.read_text(encoding="utf-8"))
    return _extract_records(data)


async def _fetch_remote_index(index_url: str) -> list[dict[str, Any]] | None:
    if not index_url or "OWNER/REPO" in index_url:
        return None
    timeout = httpx.Timeout(connect=0.5, read=1.5, write=0.5, pool=0.5)
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.get(index_url)
            resp.raise_for_status()
            records = _extract_records(resp.json())
            return records if records else None
    except Exception as exc:
        Actor.log.warning(f"Remote index fetch failed ({exc}); using fallback.")
        return None


async def main() -> None:
    async with Actor:
        actor_input = await Actor.get_input() or {}
        query = str(actor_input.get("query") or "")
        record_type = str(actor_input.get("record_type") or "all")
        risk_level = str(actor_input.get("risk_level") or "all")
        limit = int(actor_input.get("limit") or 20)
        index_url = str(actor_input.get("index_url") or DEFAULT_INDEX_URL)

        records = await _fetch_remote_index(index_url)
        source_mode = "remote_json"
        if records is None:
            records = _load_fallback_index()
            source_mode = "fallback_json"

        results = filter_records(
            records=records,
            query=query,
            record_type=record_type,
            risk_level=risk_level,
            limit=limit,
        )

        enriched = [
            {
                **rec,
                "query": query or rec.get("query", ""),
                "index_source": source_mode,
            }
            for rec in results
        ]

        if enriched:
            await Actor.push_data(enriched)

        try:
            await Actor.charge(event_name="record-returned", count=len(enriched))
        except Exception as exc:
            Actor.log.debug(f"Charge skipped or unavailable in local mode: {exc}")


if __name__ == "__main__":
    asyncio.run(main())
