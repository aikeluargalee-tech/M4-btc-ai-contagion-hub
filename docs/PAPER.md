# M4: AI Bubble & Financial Contagion Risk Monitor — Architecture & Methodology Paper (`v1.0.0`)

## Abstract

**M4: AI Bubble & Financial Contagion Risk Monitor** (`btc-m4-contagion-hub` `v1.0.0`, repository `M4-btc-ai-contagion-hub`) is a standalone, zero-API-key, evidence-driven macro and crypto contagion monitoring platform built with the exact local + GitHub Pages operational pattern of **`M2-btc-footprint-hub`**.

Its sole mandate is to answer **two separate, skeptical questions** across 2027 and beyond — without assuming an AI bubble burst is inevitable and without forcing a predetermined bullish or bearish conclusion:
1. **Track 1 — `AI & Credit Contagion`:** Is financial stress originating in AI infrastructure and equities spreading into broader equity breadth, US credit markets, or monetary-policy constraints?
2. **Track 2 — `Bitcoin Contagion`:** Is that stress actually reaching Bitcoin through equity correlation, spot ETF outflows, stablecoin contraction, derivatives leverage, corporate treasury distress, or miner capitulation?

By decoupling the two tracks, requiring multi-indicator confirmation, measuring **rate-of-change velocity** alongside absolute thresholds, documenting missing/proxy data transparently, and pinning every timestamp to **`UTC`** and **`SGT (UTC+8)`**, `M4` complements `M1` (hourly market structure), `M2` (fast order-flow Footprints), and `M3` (red-team/cycle diagnostics) without issuing automated `BUY`/`SELL`/`TRIM` directives.

---

## 1. Non-Negotiable Architectural Principles

1. **Strict Two-Track Separation:** An AI-sector valuation reset does not automatically cause a Bitcoin crash, and a crypto/miner sell-off does not prove a US credit crisis. The engine must always be capable of reporting `AI & Credit: CONFIRMED STRESS` / `BTC: NORMAL`, the reverse (`CRYPTO / MINER STRESS (US CREDIT CALM)`), or dual confirmation.
2. **Multi-Indicator Confirmation (No Single-Point Panic):** No single indicator — not even `HY OAS >= 7.0%` alone — can unilaterally trigger `CONFIRMED STRESS` or `SYSTEMIC CRISIS`. Escalations require corroboration across independent indicators.
3. **Velocity & Breadth Over Late Static Cutoffs:** Waiting for a `-20%` Nasdaq-100 drawdown or a `5.0%` HY spread risks reacting after contagion is already priced. `M4` tracks **14-day / 30-day credit widening speed**, **20-trading-day Nasdaq decline velocity**, and **equal-weight breadth** (`QQQE`, `RSP`).
4. **Honest Data & Zero Anti-Bot Bypass:** Unavailable feeds (e.g., paid cross-exchange USD liquidations, private-credit defaults) are disclosed explicitly rather than fabricated. Cloudflare-gated sites (e.g., `farside.co.uk`) are intentionally **not** scraped; proxies are tagged `[PROXY]` and reduce confidence scores honestly.
5. **No Automated Trade Directives:** Outputs strictly objective classifications, supporting/contradictory evidence, and monitoring posture — never automated `BUY`, `SELL`, or `TRIM` commands.
6. **Mandatory Dual `UTC` and `SGT (UTC+8)` Timezone Pinning:** Every timestamp in Python (`time_utils.py`), browser JavaScript (`Intl.DateTimeFormat` pinned to `UTC` and `Asia/Singapore`), JSON feeds, `packet.md`, `docs/`, and GitHub Actions summaries explicitly displays **`UTC`** and **`SGT (UTC+8)`**.

---

## 2. System Architecture & Data Pipeline

```text
6 Free Public Data Sources (Zero API Keys Required)
├── FRED CSV (curl/curl.exe + requests fallback + 6h disk cache)
│   └── BAMLH0A0HYM2 (HY OAS), DFF, WALCL, T10Y2Y, PCEPILFE, CPIAUCSL, UNRATE
├── Yahoo Finance v8 Charts (1y daily history + 120d chart series)
│   └── ^NDX, QQQ, QQQE, RSP, SOXX, BTC-USD, DX-Y.NYB,
│       IBIT, FBTC, MSTR, NVDA, CRWV, ORCL, NBIS, IREN, CORZ, MARA, CLSK, RIOT
├── DefiLlama Stablecoins (stablecoins.llama.fi/stablecoincharts/all)
├── OKX Public Futures (funding rate + 7d OI) ──[auto-fallback if geo-blocked]──┐
├── Deribit Public Futures (front quarterly basis + BTC-PERPETUAL) ◄───────────┘
└── mempool.space Mining (3-month smoothed 7d hashrate)
                                  │
                                  ▼
                  fetch_all_market_data()  (feeds.py)
        + Optional human overrides (config/manual_inputs.json)
                                  │
                                  ▼
                  evaluate_regime()  (engine.py)
      ┌───────────────────────────┴───────────────────────────┐
      ▼                                                       ▼
Track 1: AI & Credit Contagion                  Track 2: Bitcoin Contagion
  5 Indicators (4 CRIT, 1 HIGH)                   6 Indicators (4 HIGH, 2 IMPT)
  Supporting / Contradictory / Missing / Conf     Supporting / Contradictory / Missing / Conf
      └───────────────────────────┬───────────────────────────┘
                                  ▼
        alerts.py (state.json / alerts.jsonl transitions & hysteresis)
        packet.py (neutral Markdown AI packet, Pack # monotonic)
                                  │
         ┌────────────────────────┼────────────────────────┐
         ▼                        ▼                        ▼
  FastAPI Local Server      GitHub Pages Builder     Rich Terminal HUD
  (http://127.0.0.1:8029)   (pages.yml :20 */2 UTC)  (run.py --cli)
```

### Cloud-Runner & Cross-Platform Resilience
- **FRED Transport:** Python `requests` occasionally hits Akamai/TLS read timeouts on `fred.stlouisfed.org`. `feeds.py` detects `curl.exe` (Windows) or `curl` (Linux/GitHub Actions) as primary transport (`<0.5s` per CSV), falling back to `requests.get`, backed by a 6-hour local cache (`data/cache/fred_cache.json`).
- **OKX → Deribit Perpetual Fallback:** If `OKX` is geo-blocked or unreachable on US cloud runners, `apply_okx_deribit_fallback()` automatically pulls `funding_8h` and `open_interest` from Deribit `BTC-PERPETUAL`, flips health status to `FALLBACK`, and labels the indicator source honestly (`Deribit Perp [OKX fallback]`).

---

## 3. Complete 11-Indicator Specification

### 3.1 Track 1 — AI & Credit Contagion (`AI_CREDIT`)

| # | Priority | Indicator | Automated Source | `AMBER` Condition | `RED` Condition |
|---:|:---:|---|---|---|---|
| 1 | `CRITICAL` | **US HY Credit Spreads + Velocity** | FRED `BAMLH0A0HYM2` + Yahoo `DX-Y.NYB` | `OAS 4.0%–5.0%` OR `14d >= +0.50pp` OR `30d >= +0.80pp` OR (`DXY >= 108` & `14d > +0.05pp`) | `OAS > 5.0%` OR (`14d >= +0.75pp` & `OAS >= 4.0%`) OR `30d >= +1.25pp` *(threshold notice at `>= 7.0%`)* |
| 2 | `CRITICAL` | **AI Infra Stress (`NVDA`, `CRWV`, `ORCL`, `NBIS`)** | Yahoo basket `[PROXY]` or `manual_inputs.json` | Avg 52W DD `20%–35%` OR 20d `<= -10%` | Avg 52W DD `> 35%` OR 20d `<= -20%`, OR manual default/contract cancellation flag |
| 3 | `HIGH` | **Nasdaq-100 & Broad Market Breadth** | Yahoo `^NDX`, `QQQE`, `RSP` | `^NDX` DD `>= 10%` OR 20d `<= -7%` OR breadth spreading (`QQQE <= -10%` or `RSP <= -8%`) | `^NDX` DD `> 20%` OR (`DD >= 12%` & breadth spreading & `20d <= -8%`) |
| 4 | `CRITICAL` | **Fed Policy & Liquidity** | FRED `DFF`, `WALCL`, `T10Y2Y` | `^NDX` DD `>= 10%` & (`DFF 180d > -0.25pp` or `WALCL 90d <= -2.0%`) | `DFF 180d >= +0.25pp` in `>= 10%` DD, OR `DFF >= 4.0%` in `> 20%` DD |
| 5 | `CRITICAL` | **Inflation & Growth / Stagflation** | FRED `PCEPILFE`, `CPIAUCSL`, `UNRATE` | Elevated inflation (`PCE > 2.5%` / `CPI > 2.8%`) OR weak labor (`UR` 3m avg `>= +0.30pp` vs 12m low / manual flag) | **Both** hot inflation (`PCE > 3.0%` / `CPI > 3.3%`) **and** weak growth |

### 3.2 Track 2 — Bitcoin Contagion (`BTC`)

| # | Priority | Indicator | Automated Source | `AMBER` Condition | `RED` Condition |
|---:|:---:|---|---|---|---|
| 6 | `HIGH` | **BTC–QQQ / SOXX 30d Correlation** | Yahoo 30 trading-day log returns | `corr >= 0.35` in `>= 10%` NDX DD, OR `corr >= 0.55` calm | `corr > 0.60` while `^NDX` DD `>= 10%` |
| 7 | `HIGH` | **Spot BTC ETF Flows** | `manual_inputs.json` (exact USD M) or `IBIT`/`FBTC` `[PROXY]` | Manual: `2` consec outflow wks or `4w <= -$500M` · Proxy: 20d `<= -7%` or U/D vol `< 0.90x` | Manual: `>= 3` consec outflow wks or `4w <= -$1,500M` · Proxy: 20d `<= -15%` & U/D vol `< 0.85x` |
| 8 | `HIGH` | **Stablecoin Market Cap** | DefiLlama (`stablecoins.llama.fi`) | `30d < 0%` OR `7d < -1.0%` | `30d < -2.5%` OR `90d < -5.0%` |
| 9 | `HIGH` | **BTC Perps, OI & Basis** | OKX (or Deribit fallback) + Deribit quarterly | `fund > +0.015%/8h`, basis `< 2%` or `> 15%/yr`, or `OI 7d > +5%` into `-3%..-7%` drop | Falling price + lingering leverage (`BTC 7d < -7%`, `fund > +0.005%/8h`, `OI 7d >= 0%`) OR panic flush (`fund < -0.02%/8h` or basis `< 0%`) |
| 10 | `IMPORTANT` | **BTC Treasury Cos (`MSTR`)** | Yahoo `MSTR` `[PROXY]` or `manual_inputs.json` | 52W DD `35%–60%` OR 30d lag vs BTC `< -15%` | 52W DD `> 60%` & 30d lag `< -15%`, OR manual forced-sale/refi flag |
| 11 | `IMPORTANT` | **BTC Miners & Hashrate** | `mempool.space` 3m + `IREN/CORZ/MARA/CLSK/RIOT` | Hashrate DD `5%–10%` OR miner basket DD `25%–45%` | Hashrate DD `> 10%` OR miner basket DD `> 45%`, OR manual liquidation flag |

---

## 4. Multi-Indicator Classification, Confidence & Matrix Diagnosis

### 4.1 Track Classification Rules
- **Track 1 (`AI & Credit Contagion`):**
  - `SYSTEMIC CRISIS`: (`red_count >= 3` AND `HY OAS == RED`) OR (`HY OAS >= 7.0%` AND `red_count >= 2`).
  - `CONFIRMED STRESS`: **contagion-spread gate** (`HY OAS in {AMBER, RED}` OR `Nasdaq-100 & Breadth == RED` OR confirmed manual `AI Infra == RED` override) **AND** (`red_count >= 2` OR (`red_count >= 1` AND `amber_count >= 3`)). Without contagion-spread confirmation, Track 1 caps at `EARLY WARNING`.
  - `EARLY WARNING`: `red_count >= 1` OR `amber_count >= 2`.
  - `NORMAL`: `red_count == 0` AND `amber_count <= 1`.
- **Track 2 (`Bitcoin Contagion`):**
  - `SYSTEMIC CRISIS`: `red_count >= 4`, OR (`red_count >= 3` AND `Perps == RED` AND (`Stablecoins == RED` OR `ETF == RED`)).
  - `CONFIRMED STRESS`: `red_count >= 2`, OR (`red_count == 1` AND `amber_count >= 3`).
  - `EARLY WARNING`: `red_count == 1` OR `amber_count >= 2`.
  - `NORMAL`: `red_count == 0` AND `amber_count <= 1`.

### 4.2 Confidence Level & Evidence Audit Schema
Every `TrackAssessment` emits `supporting_evidence`, `contradictory_evidence`, `missing_or_delayed`, `what_would_change`, and a `confidence` rating:
- **`HIGH`:** `0` unavailable indicators and `0` proxy indicators.
- **`MEDIUM`:** `1` unavailable indicator OR `>= 1` proxy indicator (e.g., `IBIT`/`FBTC` ETF proxy or unverified private-credit debt filings).
- **`LOW`:** `>= 2` unavailable indicators.

### 4.3 Cross-Market Matrix Diagnosis & Phase 2 Decoupling Overlay
- Combines `(AI/Credit Tier, BTC Tier)` into plain-English diagnoses such as:
  - `CONTAINED — NO DEVELOPING CONTAGION`
  - `AI / CREDIT STRESS (BTC CURRENTLY INSULATED)`
  - `CRYPTO / MINER STRESS (US CREDIT CALM)`
  - `CROSS-MARKET CONTAGION REACHING BITCOIN`
  - `SYSTEMIC CROSS-MARKET CRISIS REACHING BITCOIN`
- **Phase 2 Policy Pivot / Decoupling Overlay** flags `ACTIVE` only when all four hold simultaneously: `DFF 180d <= -0.25pp`, `^NDX DD <= -10%`, `BTC–QQQ 30d corr < 0.35`, and `Stablecoins 30d >= 0%`.

---

## 5. State-Transition Alert Engine (`alerts.py`)

To prevent alert fatigue, `alerts.py` compares each evaluation against `data/state.json` and logs JSONL entries to `data/alerts.jsonl` only on meaningful transitions:
- `BASELINE_INITIALIZED` — First recorded state on a fresh host.
- `AI_TRACK_CHANGE` / `BTC_TRACK_CHANGE` — Tier escalation on either track.
- `CREDIT_VELOCITY` — `HY OAS 14d >= +0.50pp` or `30d >= +1.00pp` (deduplicated by `date:value` signature).
- `EQUITY_VELOCITY` — `^NDX 20d <= -8.0%`.
- `CROSS_SECTOR_CONTAGION` — Both tracks simultaneously `>= CONFIRMED STRESS`.
- `RISK_RESOLUTION` — Track tier downgrade, OR `HY OAS` tightening `>= 0.35pp` off its 20-trading-day peak.
- `FEED_HEALTH` — Any of the 6 core feeds entering `ERROR` state.

---

## 6. Operational Surfaces & Integration

- **Local FastAPI Web Terminal (`http://127.0.0.1:8029`):** Zero-dependency dark monospace UI (`#0b0f17` background, `#121826` cards, `#273248` borders) featuring live `UTC`/`SGT` clocks, 4 pure-SVG 120-day trend charts, the 11-indicator matrix, side-by-side Evidence Audits, Alerts, Historical Validation summary, **1-click `Copy AI Packet`** (`packet.md`), and a browser **Edit Manual Inputs** modal (`GET/POST /api/manual`).
- **GitHub Pages Static Snapshot:** Hosted at `https://aikeluargalee-tech.github.io/M4-btc-ai-contagion-hub/`, rebuilt automatically every **2 hours (`20 */2 * * *` UTC)**, on `push` to `main`, and via manual `workflow_dispatch`. Publishes `data/latest.json`, `data/charts.json`, `data/health.json`, `data/packet.md`, and `data/validation.json`.
- **Rich CLI HUD:** `python run.py --cli --once` / `--cli --watch --interval 300` / `--cli --once --json`.
- **Integration with `M1` & `M2`:** Paste `packet.md` (via the **Copy AI Packet** button or `data/packet.md`) directly into AI analysis sessions alongside `M1` (hourly macro/options/on-chain) and `M2` (fast executed Footprint order flow).

---

## 7. Historical Validation & Honest Data Gaps

See full report in [docs/HISTORICAL_VALIDATION.md](HISTORICAL_VALIDATION.md) (`417` backward-only weekly Friday evaluations, `2019-01-04` → `2026-12-25`, zero look-ahead bias):
- **2025–2026 Cycle:** Caught `EARLY WARNING` on `2025-03-14`, `CONFIRMED STRESS` on `2025-04-04`, and recorded `HY OAS` peaking at `4.45%` with **`+1.24pp` 14-day widening velocity**.
- **False-Signal Audit:** Out of `51` weekly `AI/Credit >= CONFIRMED STRESS` observations (`2019–2026`), **`29` (`56.9%`)** were **not** followed by a `>15%` BTC drop over the next 60 days — proving empirically why macro/credit stress flags must remain **independent from BTC contagion assessments** and must never trigger automatic selling.
- **Documented Data Limits:**
  1. FRED's free `BAMLH0A0HYM2` CSV export is restricted by ICE BofA to a **rolling 3-year window** (starting `2023-12-31` in the `2026-12-30` run). Earlier episodes (`2020`, `2022`, `2023`) mark HY OAS `N/A` rather than assuming `0.00%` or `GREEN`.
  2. US spot BTC ETFs launched in January 2024 (no pre-2024 ETF history).
  3. Multi-year perpetual funding, OI, and aggregate USD liquidations require paid APIs.
  4. `CRWV` and `NBIS` are post-IPO only, so long-history validation uses `NVDA + ORCL`.
  5. Private-credit defaults and contract cancellations have no free machine-readable real-time feed.
  6. `CPIAUCSL`, `PCEPILFE`, and `UNRATE` carry ~2–5 week monthly publication lag.

---

## 8. Testing & Disaster Recovery

- **Automated Test Suite (`tests/test_m4.py`):** 10 pytest tests covering decoupled two-track cases, credit velocity trigger, single-indicator crisis protection, `OKX → Deribit` fallback, `UTC`/`SGT` formatting, Markdown neutrality (no imperative trade directives), alert transitions/deduplication, offline FastAPI CRUD, and offline static Pages build — executed on every push/PR in `.github/workflows/ci.yml` and before every Pages deploy in `.github/workflows/pages.yml`.
- **Recovery Backups:** Clean full-recovery archives (source snapshot + verified full-history `.bundle` + `BACKUP_MANIFEST.json` + SHA-256 checksum) are produced only after verifying zero Git drift (`main...origin/main`) and are uploaded both to Google Drive and as GitHub Release assets.
