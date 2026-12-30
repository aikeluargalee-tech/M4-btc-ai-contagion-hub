# M4 — AI Bubble & Financial Contagion Risk Monitor (`v1.0.0`)

Dedicated, zero-API-key, dark terminal-style monitoring hub that evaluates **Track 1 (`AI & Credit Contagion`)** and **Track 2 (`Bitcoin Contagion`)** separately — built with the exact local + GitHub Pages architecture of `M2-btc-footprint-hub`.

- **Live GitHub Pages Viewer:** https://aikeluargalee-tech.github.io/M4-btc-ai-contagion-hub/ *(rebuilt every 2 hours at `:20` UTC + on push + manual dispatch)*
- **Architecture & Methodology Paper:** [docs/PAPER.md](docs/PAPER.md)
- **Owner Notes & Reminders:** [docs/OWNER_NOTES.md](docs/OWNER_NOTES.md)
- **Historical Validation Report:** [docs/HISTORICAL_VALIDATION.md](docs/HISTORICAL_VALIDATION.md)
- **Public Machine-Readable Feeds (Pages):** `data/latest.json`, `data/charts.json`, `data/health.json`, `data/packet.md`, `data/validation.json`

## Quick Start (Local Server)

```powershell
python -m pip install --no-deps -e .
python run.py --host 127.0.0.1 --port 8029
```

Open **`http://127.0.0.1:8029`** for the dark terminal dashboard with:
- Separated **Track 1 (`AI & Credit Contagion`)** and **Track 2 (`Bitcoin Contagion`)** status cards
- 4 pure-SVG 120-day trend charts (**HY Credit Spreads**, **Nasdaq-100 & Breadth**, **Stablecoin Supply**, **BTC + 30d Correlation**)
- Full 11-indicator matrix with priority, velocity, status, freshness, and source tags
- Side-by-side **Supporting / Contradictory / Missing / What-Changes** evidence audits
- **1-click Copy AI Packet** (`packet.md`) to paste straight into your `M1 + M2` AI workflow
- Built-in **Edit Manual Inputs** modal (local mode only) for exact weekly Spot BTC ETF flows and private-credit/default flags

## CLI Terminal HUD & Utilities

```powershell
# One-shot Rich terminal HUD
python run.py --cli --once

# Auto-refreshing Rich terminal HUD (every 300s)
python run.py --cli --watch --interval 300

# JSON output (UTC + SGT pinned)
python run.py --cli --once --json

# Run zero-lookahead historical validation
python run.py --validate

# Build static GitHub Pages site locally
python -m btc_m4_contagion.static_build --out-dir site
```

## API Endpoints (Local Mode)

| Endpoint | Purpose |
| :--- | :--- |
| `GET /api/latest` | Full two-track JSON envelope (`LIVE_LOCAL`, `pack_no`, `UTC` & `SGT`, indicators, alerts) |
| `GET /api/charts` | 120-day daily series for the 4 SVG trend charts |
| `GET /api/health` | Transport mode, timestamps, feed status, snapshot count |
| `GET /api/packet?format=md\|json` | Neutral copyable AI Data Packet (`UTC` + `SGT (UTC+8)`) |
| `GET /api/manual` & `POST /api/manual` | Read/update `config/manual_inputs.json` and immediately re-score |
| `POST /api/refresh?no_cache=1` | Force live re-fetch, evaluate alerts, append snapshot |
| `GET /api/validation` | Historical validation summary JSON |

## Non-Negotiable Standards & Honest Limitations

- **Timezone Standard:** Strictly **`UTC`** and **`SGT (UTC+8)`** across Python, JS, JSON, `packet.md`, and CI summaries.
- **No Automated Trade Calls:** Strictly objective risk monitoring — zero `BUY`/`SELL`/`TRIM` directives.
- **No Fabricated Data / No Anti-Bot Bypass:** `farside.co.uk` is Cloudflare-gated and is intentionally not scraped (uses `IBIT`/`FBTC` tagged `[PROXY]` until exact weekly USD flows are added in `config/manual_inputs.json`). Cross-exchange USD liquidations and private-credit defaults are disclosed as unavailable via free APIs.
- **Cloud IP Fallback:** If `OKX` is geo-blocked on GitHub Actions US runners, perpetual funding & OI automatically fall back to **Deribit `BTC-PERPETUAL`** and disclose the source honestly.
- **Tests:** `python -m pytest -v`
