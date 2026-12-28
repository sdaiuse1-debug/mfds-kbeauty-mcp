#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="/home/ubuntu/mfds_mcp_hub"
cd "$PROJECT_DIR"

if [[ -f "$PROJECT_DIR/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$PROJECT_DIR/.env"
  set +a
fi

mkdir -p data logs apify_actor/src

"$PROJECT_DIR/.venv/bin/python" -m src.pipeline \
  --limit 200 \
  --normalizer cdp \
  --db data/mfds_live.db \
  --export data/latest_index.json

cp -f data/latest_index.json apify_actor/src/fallback_index.json

PUBLISHED="false"
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  if ! git diff --quiet -- data/latest_index.json apify_actor/src/fallback_index.json \
     || [[ -n "$(git ls-files --others --exclude-standard -- data/latest_index.json apify_actor/src/fallback_index.json)" ]]; then
    git add data/latest_index.json apify_actor/src/fallback_index.json
    git commit -m "chore(index): update MFDS snapshot $(date -u +'%Y-%m-%dT%H:%M:%SZ')"
    if git remote get-url origin >/dev/null 2>&1; then
      git push origin HEAD
      PUBLISHED="true"
    fi
  fi
fi

if [[ -n "${TELEGRAM_BOT_TOKEN:-}" && -n "${TELEGRAM_CHAT_ID:-}" ]]; then
  SUMMARY="$("$PROJECT_DIR/.venv/bin/python" - <<'PY'
import json
from pathlib import Path

p = Path("data/latest_index.json")
records = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
if isinstance(records, dict):
    records = records.get("records") or records.get("items") or []

total = len(records)
recalls = sum(1 for r in records if r.get("record_type") == "recall")
violations = sum(1 for r in records if r.get("record_type") == "admin_disposition")
high_risk = sum(1 for r in records if str(r.get("risk_level", "")).upper() == "HIGH")
print(f"total={total} recalls={recalls} violations={violations} high={high_risk}")
PY
)"
  MSG="MFDS Daily Sync (published=${PUBLISHED}): ${SUMMARY}"
  curl -fsS -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
    -d "chat_id=${TELEGRAM_CHAT_ID}" \
    --data-urlencode "text=${MSG}" >/dev/null || true
fi
