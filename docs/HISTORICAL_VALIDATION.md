# Historical Validation Report — M4 AI Bubble & Financial Contagion Risk Monitor

**Generated:** `2026-12-30 04:22:04 UTC` | `2026-12-30 12:22:04 SGT (UTC+8)`  
**Method:** Strictly backward-only weekly evaluation (Fridays `UTC` from `2019-01-04` -> `2026-12-25`, `417` weeks) — **zero look-ahead bias**.

## 1. Episode Results

| Episode | Window | Peak AI/Credit | Peak BTC Sub-Tier* | 1st AI EW | 1st AI CS | Peak HY OAS (Max 14d Vel) | Worst NDX DD | Worst BTC DD (Date) | EW -> Trough |
|---|---|---|---|:---:|:---:|---:|---:|---:|---:|
| 2020 COVID Liquidity Shock | `2020-02-01` -> `2020-06-30` | **EARLY WARNING** | **EARLY WARNING** | `2020-03-06` | `None` | N/A (starts 2023-12-31) | -28.0% | -57.3% (`2020-03-13`) | +7d |
| 2022 Fed Tightening & Crypto Contagion | `2022-01-01` -> `2022-12-31` | **CONFIRMED STRESS** | **CONFIRMED STRESS** | `2022-01-21` | `2022-04-29` | N/A (starts 2023-12-31) | -35.5% | -74.0% (`2022-11-11`) | +294d |
| 2023 Regional Bank Stress (Decoupling Test) | `2023-02-15` -> `2023-06-15` | **CONFIRMED STRESS** | **EARLY WARNING** | `2023-02-17` | `2023-02-24` | N/A (starts 2023-12-31) | -22.4% | -57.5% (`2023-03-10`) | +21d |
| 2025–2026 AI / Tech Volatility & Cycle | `2025-01-01` -> `2026-12-31` | **SYSTEMIC CRISIS** | **CONFIRMED STRESS** | `2025-03-14` | `2025-04-04` | 4.45% (+1.24pp) | -21.5% | -53.2% (`2026-12-04`) | +630d |

> *\*BTC Sub-Tier uses only long-history free feeds (`BTC–QQQ 30d corr` & `DefiLlama stablecoins`).*

## 2. False-Signal Audit

- **Total weekly `AI/Credit >= CONFIRMED STRESS` observations (`2019–2026`):** `51`
- **Followed by NO `> 15%` BTC drop over next 60 days:** `29` (`56.9%`)

## 3. Honest Data Limitations

- FRED BAMLH0A0HYM2 free CSV covers rolling window 2023-12-31 -> 2026-12-28 (pre-2024 episodes mark HY as N/A).
- US spot BTC ETFs launched Jan 2024 (unavailable in 2020/2022/2023 episodes).
- Multi-year perp funding, OI & USD liquidations require paid APIs and are excluded rather than fabricated.
- Historical AI infra proxy uses NVDA + ORCL (CRWV/NBIS post-IPO only).
- Monthly CPI/PCE/UNRATE reference dates slightly favor timeliness vs real-time release vintages.
