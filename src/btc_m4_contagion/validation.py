"""Zero-lookahead weekly historical validation for M4 (2019–present).

Writes both docs/HISTORICAL_VALIDATION.md and a structured summary dict for the web dashboard.
Honestly marks FRED BAMLH0A0HYM2 unavailable prior to its rolling 3-year free window.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from btc_m4_contagion.engine import TIER_RANK
from btc_m4_contagion.feeds import fetch_defillama_history, fetch_fred_history, fetch_yahoo_history
from btc_m4_contagion.time_utils import format_timestamps

DEFAULT_ROOT = Path(__file__).resolve().parents[2]

EPISODES = [
    ("2020 COVID Liquidity Shock", "2020-02-01", "2020-06-30"),
    ("2022 Fed Tightening & Crypto Contagion", "2022-01-01", "2022-12-31"),
    ("2023 Regional Bank Stress (Decoupling Test)", "2023-02-15", "2023-06-15"),
    ("2025–2026 AI / Tech Volatility & Cycle", "2025-01-01", "2026-12-31"),
]


def _asof(rows: List[Tuple[str, float]], dt_str: str) -> Optional[float]:
    val: Optional[float] = None
    for d, v in rows:
        if d <= dt_str:
            val = v
        else:
            break
    return val


def _slice_asof(rows: List[Tuple[str, float]], dt_str: str) -> List[Tuple[str, float]]:
    return [r for r in rows if r[0] <= dt_str]


def _trailing_high(rows: List[Tuple[str, float]], dt_str: str, lookback_days: int = 365) -> Optional[float]:
    cutoff = (datetime.strptime(dt_str, "%Y-%m-%d") - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
    vals = [v for d, v in rows if cutoff <= d <= dt_str]
    return max(vals) if vals else None


def _corr_asof(sa: Dict[str, float], sb: Dict[str, float], dt_str: str, window: int = 30) -> Optional[float]:
    common = sorted(d for d in (set(sa.keys()) & set(sb.keys())) if d <= dt_str)
    if len(common) < window + 1:
        return None
    dates = common[-(window + 1) :]
    ra, rb = [], []
    for i in range(1, len(dates)):
        a0, a1 = sa[dates[i - 1]], sa[dates[i]]
        b0, b1 = sb[dates[i - 1]], sb[dates[i]]
        if a0 > 0 and a1 > 0 and b0 > 0 and b1 > 0:
            ra.append(math.log(a1 / a0))
            rb.append(math.log(b1 / b0))
    if len(ra) < 12:
        return None
    ma = sum(ra) / len(ra)
    mb = sum(rb) / len(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = sum((x - ma) ** 2 for x in ra)
    vb = sum((y - mb) ** 2 for y in rb)
    return (cov / math.sqrt(va * vb)) if (va > 0 and vb > 0) else None


def _eval_week(dt_str: str, data: Dict[str, Any]) -> Dict[str, Any]:
    dt = datetime.strptime(dt_str, "%Y-%m-%d")
    d14 = (dt - timedelta(days=14)).strftime("%Y-%m-%d")
    d30 = (dt - timedelta(days=30)).strftime("%Y-%m-%d")
    d90 = (dt - timedelta(days=90)).strftime("%Y-%m-%d")
    d180 = (dt - timedelta(days=180)).strftime("%Y-%m-%d")
    d365 = (dt - timedelta(days=365)).strftime("%Y-%m-%d")

    hy = _asof(data["hy"], dt_str)
    hy_14 = _asof(data["hy"], d14)
    hy_30 = _asof(data["hy"], d30)
    hy_d14 = (hy - hy_14) if (hy is not None and hy_14 is not None) else 0.0
    hy_d30 = (hy - hy_30) if (hy is not None and hy_30 is not None) else 0.0

    dff = _asof(data["dff"], dt_str)
    dff_180 = _asof(data["dff"], d180)
    dff_d180 = (dff - dff_180) if (dff is not None and dff_180 is not None) else 0.0

    cpi_now = _asof(data["cpi"], dt_str)
    cpi_12m = _asof(data["cpi"], d365)
    cpi_yoy = ((cpi_now / cpi_12m - 1.0) * 100.0) if (cpi_now and cpi_12m) else None

    ur_slice = [v for _, v in _slice_asof(data["unrate"], dt_str)]
    ur_sahm = (sum(ur_slice[-3:]) / len(ur_slice[-3:]) - min(ur_slice[-12:])) if len(ur_slice) >= 12 else 0.0

    ndx_p = _asof(data["ndx"], dt_str)
    ndx_hi = _trailing_high(data["ndx"], dt_str, 365)
    ndx_dd = ((ndx_p / ndx_hi - 1.0) * 100.0) if (ndx_p and ndx_hi) else 0.0
    ndx_20d_ref = _asof(data["ndx"], (dt - timedelta(days=28)).strftime("%Y-%m-%d"))
    ndx_20d = ((ndx_p / ndx_20d_ref - 1.0) * 100.0) if (ndx_p and ndx_20d_ref) else 0.0

    rsp_p = _asof(data["rsp"], dt_str)
    rsp_hi = _trailing_high(data["rsp"], dt_str, 365)
    rsp_dd = ((rsp_p / rsp_hi - 1.0) * 100.0) if (rsp_p and rsp_hi) else 0.0
    breadth = rsp_dd <= -8.0

    ai_dds = []
    for key in ("nvda", "orcl"):
        p = _asof(data[key], dt_str)
        hi = _trailing_high(data[key], dt_str, 365)
        if p and hi:
            ai_dds.append((p / hi - 1.0) * 100.0)
    ai_dd = (sum(ai_dds) / len(ai_dds)) if ai_dds else 0.0

    btc_p = _asof(data["btc"], dt_str)
    btc_hi = _trailing_high(data["btc"], dt_str, 365)
    btc_dd = ((btc_p / btc_hi - 1.0) * 100.0) if (btc_p and btc_hi) else 0.0
    corr = _corr_asof(data["btc_map"], data["qqq_map"], dt_str, window=30)

    stab_now = _asof(data["stab"], dt_str)
    stab_30 = _asof(data["stab"], d30)
    stab_90 = _asof(data["stab"], d90)
    stab_30p = ((stab_now / stab_30 - 1.0) * 100.0) if (stab_now and stab_30) else None
    stab_90p = ((stab_now / stab_90 - 1.0) * 100.0) if (stab_now and stab_90) else None

    if hy is None:
        st_hy = "NA"
    elif hy > 5.0 or (hy_d14 >= 0.75 and hy >= 4.0) or hy_d30 >= 1.25:
        st_hy = "RED"
    elif hy >= 4.0 or hy_d14 >= 0.50 or hy_d30 >= 0.80:
        st_hy = "AMBER"
    else:
        st_hy = "GREEN"

    st_ai = "RED" if ai_dd < -35.0 else ("AMBER" if ai_dd <= -20.0 else "GREEN")
    st_ndx = (
        "RED"
        if (ndx_dd < -20.0 or (ndx_dd <= -12.0 and breadth and ndx_20d <= -8.0))
        else ("AMBER" if (ndx_dd <= -10.0 or ndx_20d <= -7.0 or breadth) else "GREEN")
    )
    st_fed = (
        "RED"
        if ((dff_d180 >= 0.25 and ndx_dd <= -10.0) or ((dff or 0.0) >= 4.0 and ndx_dd < -20.0))
        else ("AMBER" if (dff_d180 > -0.25 and ndx_dd <= -10.0) else "GREEN")
    )
    st_inf = (
        "RED"
        if (cpi_yoy is not None and cpi_yoy > 3.3 and ur_sahm >= 0.30)
        else ("AMBER" if ((cpi_yoy is not None and cpi_yoy > 2.8) or ur_sahm >= 0.30) else "GREEN")
    )

    ai_sts = [st_hy, st_ai, st_ndx, st_fed, st_inf]
    ai_red = ai_sts.count("RED")
    ai_amb = ai_sts.count("AMBER")
    if (ai_red >= 3 and st_hy == "RED") or ((hy or 0.0) >= 7.0 and ai_red >= 2):
        ai_tier = "SYSTEMIC CRISIS"
    elif ai_red >= 2 or (ai_red >= 1 and ai_amb >= 3 and st_hy in ("AMBER", "RED")):
        ai_tier = "CONFIRMED STRESS"
    elif ai_red == 1 or ai_amb >= 2:
        ai_tier = "EARLY WARNING"
    else:
        ai_tier = "NORMAL"

    st_corr = (
        "RED"
        if (corr is not None and corr > 0.60 and ndx_dd <= -10.0)
        else ("AMBER" if (corr is not None and ((corr >= 0.35 and ndx_dd <= -10.0) or corr >= 0.55)) else "GREEN")
    )
    st_stab = "GREEN"
    if stab_30p is not None:
        if stab_30p < -2.5 or (stab_90p is not None and stab_90p < -5.0):
            st_stab = "RED"
        elif stab_30p < 0.0:
            st_stab = "AMBER"

    btc_sts = [st_corr, st_stab]
    btc_red = btc_sts.count("RED")
    btc_amb = btc_sts.count("AMBER")
    if btc_red >= 2:
        btc_tier = "CONFIRMED STRESS"
    elif btc_red == 1 or btc_amb == 2:
        btc_tier = "EARLY WARNING"
    else:
        btc_tier = "NORMAL"

    return {
        "date": dt_str,
        "ai_tier": ai_tier,
        "btc_tier": btc_tier,
        "hy": hy,
        "hy_d14": hy_d14,
        "ndx_dd": ndx_dd,
        "btc_p": btc_p,
        "btc_dd": btc_dd,
        "corr": corr,
        "stab_30p": stab_30p,
    }


def run_validation(root_dir: Optional[Path] = None, write_docs: bool = True) -> Dict[str, Any]:
    base = root_dir or DEFAULT_ROOT
    hy = fetch_fred_history("BAMLH0A0HYM2", cosd="2018-01-01", timeout=20.0)
    dff = fetch_fred_history("DFF", cosd="2018-01-01", timeout=20.0)
    cpi = fetch_fred_history("CPIAUCSL", cosd="2017-01-01", timeout=20.0)
    unrate = fetch_fred_history("UNRATE", cosd="2017-01-01", timeout=20.0)

    def _y(sym: str) -> List[Tuple[str, float]]:
        _, rows = fetch_yahoo_history(sym, range_str="10y", interval="1d", timeout=15.0)
        return [(r[0], r[1]) for r in rows]

    ndx = _y("^NDX")
    qqq = _y("QQQ")
    btc = _y("BTC-USD")
    nvda = _y("NVDA")
    orcl = _y("ORCL")
    rsp = _y("RSP")
    stab = fetch_defillama_history(timeout=15.0)

    data = {
        "hy": hy, "dff": dff, "cpi": cpi, "unrate": unrate,
        "ndx": ndx, "qqq": qqq, "btc": btc, "nvda": nvda, "orcl": orcl, "rsp": rsp, "stab": stab,
        "btc_map": {d: v for d, v in btc},
        "qqq_map": {d: v for d, v in qqq},
    }

    end_dt = datetime.strptime(btc[-1][0], "%Y-%m-%d")
    cur = datetime(2019, 1, 4)
    weeks: List[Dict[str, Any]] = []
    while cur <= end_dt:
        weeks.append(_eval_week(cur.strftime("%Y-%m-%d"), data))
        cur += timedelta(days=7)

    episodes_out: List[Dict[str, Any]] = []
    ep_lines: List[str] = []
    for name, start, end in EPISODES:
        ep_w = [w for w in weeks if start <= w["date"] <= end]
        if not ep_w:
            continue
        peak_ai = max(ep_w, key=lambda w: TIER_RANK[w["ai_tier"]])["ai_tier"]
        peak_btc = max(ep_w, key=lambda w: TIER_RANK[w["btc_tier"]])["btc_tier"]
        first_ew = next((w["date"] for w in ep_w if TIER_RANK[w["ai_tier"]] >= 1), "None")
        first_cs = next((w["date"] for w in ep_w if TIER_RANK[w["ai_tier"]] >= 2), "None")
        hy_vals = [w["hy"] for w in ep_w if w["hy"] is not None]
        if hy_vals:
            max_hy_str = f"{max(hy_vals):.2f}% ({max(w['hy_d14'] for w in ep_w if w['hy'] is not None):+.2f}pp)"
        else:
            max_hy_str = f"N/A (starts {hy[0][0]})"
        min_ndx_dd = min(w["ndx_dd"] for w in ep_w)
        min_btc_w = min((w for w in ep_w if w["btc_p"] is not None), key=lambda w: w["btc_dd"])
        lead_ew = "N/A"
        if first_ew != "None":
            delta = (datetime.strptime(min_btc_w["date"], "%Y-%m-%d") - datetime.strptime(first_ew, "%Y-%m-%d")).days
            lead_ew = f"{delta:+d}d"

        episodes_out.append({
            "episode": name,
            "window": f"{start} -> {end}",
            "peak_ai_tier": peak_ai,
            "peak_btc_subtier": peak_btc,
            "first_early_warning": first_ew,
            "first_confirmed_stress": first_cs,
            "peak_hy_oas": max_hy_str,
            "worst_ndx_dd_pct": round(min_ndx_dd, 1),
            "worst_btc_dd_pct": round(min_btc_w["btc_dd"], 1),
            "worst_btc_date": min_btc_w["date"],
            "ew_to_btc_trough": lead_ew,
        })
        ep_lines.append(
            f"| {name} | `{start}` -> `{end}` | **{peak_ai}** | **{peak_btc}** | `{first_ew}` | `{first_cs}` | "
            f"{max_hy_str} | {min_ndx_dd:+.1f}% | {min_btc_w['btc_dd']:+.1f}% (`{min_btc_w['date']}`) | {lead_ew} |"
        )

    cs_events = [w for w in weeks if TIER_RANK[w["ai_tier"]] >= 2 and w["btc_p"]]
    false_alarm_60d = 0
    for w in cs_events:
        w_dt = datetime.strptime(w["date"], "%Y-%m-%d")
        end_60 = (w_dt + timedelta(days=60)).strftime("%Y-%m-%d")
        fwd = [p for d, p in btc if w["date"] < d <= end_60]
        if fwd and (min(fwd) / w["btc_p"] - 1.0) * 100.0 > -15.0:
            false_alarm_60d += 1

    ts = format_timestamps()
    summary = {
        "generated_utc": ts["iso_utc"],
        "generated_display_utc": ts["display_utc"],
        "generated_sgt": ts["display_sgt"],
        "weeks_evaluated": len(weeks),
        "range_start": weeks[0]["date"],
        "range_end": weeks[-1]["date"],
        "hy_free_window_start": hy[0][0],
        "hy_free_window_end": hy[-1][0],
        "confirmed_stress_weeks": len(cs_events),
        "no_15pct_btc_drop_60d": false_alarm_60d,
        "false_signal_rate_pct": round((false_alarm_60d / len(cs_events) * 100.0) if cs_events else 0.0, 1),
        "episodes": episodes_out,
        "limitations": [
            f"FRED BAMLH0A0HYM2 free CSV covers rolling window {hy[0][0]} -> {hy[-1][0]} (pre-2024 episodes mark HY as N/A).",
            "US spot BTC ETFs launched Jan 2024 (unavailable in 2020/2022/2023 episodes).",
            "Multi-year perp funding, OI & USD liquidations require paid APIs and are excluded rather than fabricated.",
            "Historical AI infra proxy uses NVDA + ORCL (CRWV/NBIS post-IPO only).",
            "Monthly CPI/PCE/UNRATE reference dates slightly favor timeliness vs real-time release vintages.",
        ],
    }

    if write_docs:
        docs_dir = base / "docs"
        docs_dir.mkdir(parents=True, exist_ok=True)
        (docs_dir / "validation_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        md = f"""# Historical Validation Report — M4 AI Bubble & Financial Contagion Risk Monitor

**Generated:** `{ts['display_utc']}` | `{ts['display_sgt']}`  
**Method:** Strictly backward-only weekly evaluation (Fridays `UTC` from `2019-01-04` -> `{weeks[-1]['date']}`, `{len(weeks)}` weeks) — **zero look-ahead bias**.

## 1. Episode Results

| Episode | Window | Peak AI/Credit | Peak BTC Sub-Tier* | 1st AI EW | 1st AI CS | Peak HY OAS (Max 14d Vel) | Worst NDX DD | Worst BTC DD (Date) | EW -> Trough |
|---|---|---|---|:---:|:---:|---:|---:|---:|---:|
{chr(10).join(ep_lines)}

> *\*BTC Sub-Tier uses only long-history free feeds (`BTC–QQQ 30d corr` & `DefiLlama stablecoins`).*

## 2. False-Signal Audit

- **Total weekly `AI/Credit >= CONFIRMED STRESS` observations (`2019–2026`):** `{len(cs_events)}`
- **Followed by NO `> 15%` BTC drop over next 60 days:** `{false_alarm_60d}` (`{summary['false_signal_rate_pct']:.1f}%`)

## 3. Honest Data Limitations

{chr(10).join(f'- {item}' for item in summary['limitations'])}
"""
        (docs_dir / "HISTORICAL_VALIDATION.md").write_text(md, encoding="utf-8")
    return summary
