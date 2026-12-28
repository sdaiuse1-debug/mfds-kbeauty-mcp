# Korean MFDS K-Beauty Compliance & Recall MCP

Pre-screen Korean cosmetics and functional skincare suppliers using daily-normalized **MFDS (Ministry of Food and Drug Safety)** records—covering recalls, administrative dispositions, and functional cosmetic filings—with **INCI ingredient mapping** and **risk tagging**.

## Why This Actor
- **Sub-second reads:** Queries a pre-normalized static JSON index updated daily at `04:00 KST` (no live scraping of MFDS portals during Actor runs).
- **Agent-ready schema:** Standardized English fields (`product_name_en`, `inci_ingredients`, `compliance_status`, `risk_level`, `action_summary_en`).
- **Pay-Per-Event pricing:** Charges `record-returned` per matched record returned.

## Input Example
```json
{
  "query": "Henna",
  "record_type": "recall",
  "risk_level": "HIGH",
  "limit": 20
}
```

## Output Example
```json
{
  "query": "Henna",
  "index_source": "remote_json",
  "record_type": "recall",
  "product_name_ko": "수자타헤나브라운",
  "product_name_en": "Sujata Henna Brown",
  "brand_en": "Loa Global",
  "manufacturer_ko": "로아글로벌주식회사",
  "functional_claims": [],
  "inci_ingredients": [],
  "compliance_status": "RECALLED",
  "risk_level": "HIGH",
  "action_summary_en": "Voluntary recall initiated limited to lot number 02BS2601.",
  "effective_date": "2026-11-20",
  "source_url": "https://apis.data.go.kr/1471000/CsmtcsRtrvlSleStpgeInfo/getCsmtcsRtrvlSleStpgeInfo",
  "last_verified_at": "2026-12-28T03:00:00Z",
  "disclaimer": "Public Korean MFDS data translated for informational/pre-screening purposes only; not official legal or FDA regulatory advice."
}
```

## MCP Connections

### Claude Desktop (`claude_desktop_config.json`)
```json
{
  "mcpServers": {
    "apify-mfds": {
      "command": "npx",
      "args": ["-y", "@apify/mcp-server"],
      "env": {
        "APIFY_TOKEN": "YOUR_APIFY_TOKEN",
        "APIFY_ACTORS": "facilitative_magic/korean-mfds-kbeauty-compliance-mcp"
      }
    }
  }
}
```

### Cursor (`.cursor/mcp.json`)
```json
{
  "mcpServers": {
    "mfds-compliance": {
      "url": "https://mcp.apify.com/sse?actors=facilitative_magic/korean-mfds-kbeauty-compliance-mcp",
      "headers": {
        "Authorization": "Bearer YOUR_APIFY_TOKEN"
      }
    }
  }
}
```

### n8n (MCP Client Tool)
- **Transport:** SSE / Streamable HTTP via Apify MCP endpoint (`https://mcp.apify.com/sse`)
- **Auth:** Bearer token (`APIFY_TOKEN`)
- **Target Actor:** `facilitative_magic/korean-mfds-kbeauty-compliance-mcp`

## Disclaimer
> Public Korean MFDS data translated for informational/pre-screening purposes only; not official legal or FDA regulatory advice.
