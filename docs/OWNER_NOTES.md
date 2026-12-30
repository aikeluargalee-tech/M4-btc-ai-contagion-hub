# M4 Owner Notes, Reminders & Quick Reference

Keep this file handy as a plain-English checklist for operating **`M4-btc-ai-contagion-hub` (`v1.0.0`)** day-to-day.

---

## 1. Quick-Reference URLs & Local Paths

- **GitHub Repository:** https://github.com/aikeluargalee-tech/M4-btc-ai-contagion-hub (`main`)
- **Live GitHub Pages Dashboard (auto-updates every 2h):** https://aikeluargalee-tech.github.io/M4-btc-ai-contagion-hub/
- **Manual Snapshot Refresh (`pages.yml`):** https://github.com/aikeluargalee-tech/M4-btc-ai-contagion-hub/actions/workflows/pages.yml
- **Public Machine-Readable Feeds (GitHub Pages):**
  - `https://aikeluargalee-tech.github.io/M4-btc-ai-contagion-hub/data/latest.json`
  - `https://aikeluargalee-tech.github.io/M4-btc-ai-contagion-hub/data/charts.json`
  - `https://aikeluargalee-tech.github.io/M4-btc-ai-contagion-hub/data/health.json`
  - `https://aikeluargalee-tech.github.io/M4-btc-ai-contagion-hub/data/packet.md`
  - `https://aikeluargalee-tech.github.io/M4-btc-ai-contagion-hub/data/validation.json`
- **Local Web Dashboard:** `http://127.0.0.1:8029`
- **Local Project Folder:** `C:\Users\aikel\.gemini\antigravity\scratch\M4-btc-ai-contagion-hub`
- **Architecture Paper:** [docs/PAPER.md](PAPER.md)
- **Historical Validation Report:** [docs/HISTORICAL_VALIDATION.md](HISTORICAL_VALIDATION.md)

---

## 2. Update Schedule & GitHub Pages vs. Local Mode

- **Automatic GitHub Pages cron (`20 */2 * * *` UTC):**
  - **`UTC`:** `00:20`, `02:20`, `04:20`, `06:20`, `08:20`, `10:20`, `12:20`, `14:20`, `16:20`, `18:20`, `20:20`, `22:20 UTC`
  - **`SGT (UTC+8)`:** `08:20`, `10:20`, `12:20`, `14:20`, `16:20`, `18:20`, `20:20`, `22:20`, `00:20`, `02:20`, `04:20`, `06:20 SGT`
  - Also rebuilds automatically on every **`git push`** to `main` (e.g., when updating `config/manual_inputs.json`).
  - Manual refresh anytime: open `pages.yml` Actions URL above → **`Run workflow`** → **`Run workflow`** (~1 min).

| Aspect | GitHub Pages (`github.io`) | Local Server (`http://127.0.0.1:8029`) |
| :--- | :--- | :--- |
| **Macro & Daily Accuracy** | Identical (same 6 live feeds & engine) | Identical |
| **Intraday Freshness** | Up to 2h behind (`:20 UTC` cron) | Instant when you click **Refresh** |
| **Multi-Day Alert History** | Stateless (snapshot alerts only) | Persists `data/state.json` & `data/alerts.jsonl` |
| **Manual Inputs Editor** | Read-only (push `manual_inputs.json` to update) | Built-in **Edit Manual Inputs** modal in browser |
| **Best Use** | Daily quick check from phone/desktop | Fast sell-offs & weekly manual-data maintenance |

---

## 3. Copy-Paste PowerShell Commands

```powershell
# Start local web dashboard -> http://127.0.0.1:8029
cd C:\Users\aikel\.gemini\antigravity\scratch\M4-btc-ai-contagion-hub
python run.py --host 127.0.0.1 --port 8029

# Stop local server: press Ctrl+C in that terminal window

# Run Rich terminal HUD (one-shot or auto-refreshing)
python run.py --cli --once
python run.py --cli --watch --interval 300

# Run full pytest verification suite (10 tests)
python -m pytest -v

# Re-run zero-lookahead historical validation (updates docs/HISTORICAL_VALIDATION.md)
python run.py --validate
```

---

## 4. Weekly Maintenance Routine (5 Minutes)

Most indicators are 100% automated. Once a week (or when breaking AI-credit news hits), check these **3 manual blind spots** and update `config/manual_inputs.json` (either locally via **Edit Manual Inputs**, or edit + push to `main` to update GitHub Pages):

1. **Spot BTC ETF Weekly Net Flows (`USD Millions`):** Check Farside or SoSoValue in your browser and paste chronological weekly totals (oldest → newest, e.g. `[-420, -610, -530]`) with `"enabled": true`. This replaces the `[PROXY]` `IBIT`/`FBTC` estimate and upgrades Track 2 confidence.
2. **AI Infrastructure Credit / Contracts (`ai_infra`):** Flag `AMBER` or `RED` if you see real private-credit defaults, bond rating downgrades, cancelled hyperscaler leases/GPU contracts, or stalled data-center financing for Nvidia, CoreWeave, Oracle, Nebius, or peers.
3. **BTC Treasuries / Miners (`btc_treasury` / `miners`):** Flag `AMBER` or `RED` for confirmed forced BTC sales, convertible-debt refinancing distress, or distressed miner liquidations.

---

## 5. Important Reminders & Honest Status Flags

- **Do NOT overreact to a single RED indicator.** By design, one metric alone cannot confirm stress or crisis. Wait for **independent multi-indicator confirmation** (especially credit spreads widening alongside AI financing trouble).
- **Watch the `HY OAS` easing offset:** A reading around `3.5%` (especially tightening off a recent peak like `3.91% → 3.52%`) means public US credit markets are *not* yet confirming a systemic credit crisis — even if AI stocks or miners are deeply drawn down.
- **56.9% historical false-signal rate:** In our 417-week validation (`2019–2026`), `29` of `51` `AI/Credit >= CONFIRMED STRESS` weeks were *not* followed by a `>15%` BTC drop over the next 60 days. Treat `M4` as a **risk thermometer**, not a trade-timing signal.
- **Honest status badges (not bugs):**
  - `[PROXY]` — Using liquid equity/ETF proxies (`IBIT`/`FBTC`, `NVDA/CRWV/ORCL/NBIS`, `MSTR`) because official USD flows or private-credit filings aren't freely machine-readable.
  - `FALLBACK` — `OKX` was unreachable/geo-blocked (common on US cloud IPs); perpetual funding & OI automatically fell back to Deribit `BTC-PERPETUAL`.
  - `[CACHED]` — FRED CSVs served from the 6-hour local disk cache (`data/cache/fred_cache.json`). Use `--no-cache` or click **Refresh** to force live fetch.
  - `[STALE]` — Snapshot is older than 6 hours or served from an expired cache after a network error.
  - `STATIC_SNAPSHOT` — Viewing GitHub Pages rather than local `127.0.0.1:8029`.
  - `monthly lag` — `CPI`, `Core PCE`, and `UNRATE` update once per month with a ~2–5 week publication lag.
- **Use `Copy AI Packet` with `M1 + M2`:** One click copies a neutral, compact Markdown brief (`Pack #`, `UTC` + `SGT (UTC+8)`, both track tiers, 11 readings, evidence balance, and missing-data caveats) ready to paste alongside your `M1` and `M2` packets.

---

## 6. Security, Timezone & Backup Rules

- **No secrets in Git:** `M4` uses zero API keys. Never commit `.env`, API tokens, `site/`, `data/cache/`, `data/state.json`, `data/alerts.jsonl`, or `data/snapshots.jsonl`.
- **Timezone rule:** Always display and record timestamps strictly in **`UTC`** and **`SGT (UTC+8)`** (or `MYT` for Malaysian context).
- **Mandatory sync before backup:** Always commit and push changes to `origin/main` and confirm `git status -sb` shows zero `[ahead]`/`[behind]` drift before creating any recovery backup ZIP or GitHub Release.
- **Recovery backups:** Stored both on **Google Drive** (uploaded manually by you) and as **GitHub Release assets** (`v1.0.0+`: `.zip`, `.zip.sha256`, `.bundle`).
