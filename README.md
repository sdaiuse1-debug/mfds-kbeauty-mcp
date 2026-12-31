# Korean K-Beauty & Skincare Compliance, Recall & INCI Checker MCP (MFDS)

Pre-screen **Korean cosmetics and K-Beauty skincare suppliers** for **Amazon FBA, TikTok Shop, wholesale sourcing, and AI agents** using daily-normalized official **Korean MFDS (Ministry of Food and Drug Safety)** records—covering **cosmetic recalls, safety violations, functional skincare filings (SPF/PA, whitening, anti-wrinkle), and INCI ingredient mapping** in clean English JSON.

## Who Is This For?
- **Amazon FBA & TikTok Shop K-Beauty Sellers:** Verify whether a Korean skincare brand or product has an active MFDS recall or safety warning before wiring money to a supplier.
- **K-Beauty Wholesale & Sourcing Agencies:** Check functional claims (`UV_PROTECTION`, `WHITENING`, `ANTI_WRINKLE`) and standardized English INCI ingredients without translating Korean government portals.
- **AI Agent & Automation Builders (Claude Desktop, Cursor, n8n):** Connect via native **Apify MCP** to query structured Korean skincare regulatory data in under 1 second.

## Key Features
- **Sub-second reads:** Queries a pre-normalized English JSON index updated daily at `04:00 KST` (no slow live scraping of Korean portals during runs).
- **Latest 2026 K-Beauty coverage:** Reverse-paginated daily ingestion capturing the newest Korean functional cosmetic filings alongside all active cosmetic recalls.
- **Agent-ready English schema:** Standardized fields (`product_name_en`, `brand_en`, `inci_ingredients`, `functional_claims`, `compliance_status`, `risk_level`, `action_summary_en`, `effective_date`).
- **Pay-Per-Event pricing:** Transparent per-record pricing (`$0.005` per matched record returned).

## Input Example
```json
{
  "query": "Mediheal",
  "record_type": "all",
  "risk_level": "all",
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
  "brand_en": "Loa Global Co., Ltd.",
  "manufacturer_ko": "로아글로벌주식회사",
  "functional_claims": [],
  "inci_ingredients": [],
  "compliance_status": "RECALLED",
  "risk_level": "HIGH",
  "action_summary_en": "Voluntary recall initiated for lot number 02BS2601 only.",
  "effective_date": "2026-11-20",
  "source_url": "https://apis.data.go.kr/1471000/CsmtcsRtrvlSleStpgeInfo/getCsmtcsRtrvlSleStpgeInfo",
  "last_verified_at": "2026-12-30T03:00:00Z",
  "disclaimer": "Public Korean MFDS data translated for informational/pre-screening purposes only; not official legal or FDA regulatory advice."
}
```

## MCP Connections (Claude Desktop, Cursor, n8n)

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

## Free Sample Dataset
- GitHub Open Index (updated daily): [https://github.com/sdaiuse1-debug/mfds-kbeauty-mcp/blob/main/data/latest_index.json](https://github.com/sdaiuse1-debug/mfds-kbeauty-mcp/blob/main/data/latest_index.json)

## Disclaimer
> Public Korean MFDS data translated for informational/pre-screening purposes only; not official legal or FDA regulatory advice.
