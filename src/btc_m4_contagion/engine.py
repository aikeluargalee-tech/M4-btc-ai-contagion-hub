"""Separated two-track evidence-based risk engine for M4.

Track 1 (AI_CREDIT): Is the AI boom / broader financial system experiencing contagion?
Track 2 (BTC):       Is financial stress actually reaching Bitcoin through flows, liquidity, or leverage?

Zero automated BUY / SELL / TRIM directives.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional

TIER_RANK = {
    "NORMAL": 0,
    "EARLY WARNING": 1,
    "CONFIRMED STRESS": 2,
    "SYSTEMIC CRISIS": 3,
}


@dataclass
class IndicatorResult:
    id: int
    track: str  # "AI_CREDIT" | "BTC"
    priority: str  # "CRITICAL" | "HIGH" | "IMPORTANT"
    name: str
    status: str  # "GREEN" | "AMBER" | "RED" | "NA"
    reading: str
    velocity_note: str
    threshold_note: str
    source: str
    freshness: str
    is_proxy: bool = False
    is_override: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TrackAssessment:
    track_name: str
    tier: str
    confidence: str
    red_count: int
    amber_count: int
    green_count: int
    na_count: int
    supporting_evidence: List[str]
    contradictory_evidence: List[str]
    missing_or_delayed: List[str]
    what_would_change: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ContagionAssessment:
    ai_credit: TrackAssessment
    btc: TrackAssessment
    overall_diagnosis: str
    overall_traffic_light: str
    phase2_decoupling: bool
    phase2_note: str
    vetoes: List[str]
    overrides_active: List[str]
    indicators: List[IndicatorResult]
    bottom_line: Dict[str, str]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ai_credit": self.ai_credit.to_dict(),
            "btc": self.btc.to_dict(),
            "overall_diagnosis": self.overall_diagnosis,
            "overall_traffic_light": self.overall_traffic_light,
            "phase2_decoupling": self.phase2_decoupling,
            "phase2_note": self.phase2_note,
            "vetoes": self.vetoes,
            "overrides_active": self.overrides_active,
            "indicators": [ind.to_dict() for ind in self.indicators],
            "bottom_line": self.bottom_line,
        }


def _clean_status(val: Any) -> Optional[str]:
    if not isinstance(val, str):
        return None
    s = val.strip().upper()
    return s if s in ("GREEN", "AMBER", "RED") else None


def _compute_confidence(inds: List[IndicatorResult], has_extra_blind_spot: bool = False) -> str:
    na_count = sum(1 for i in inds if i.status == "NA")
    proxy_count = sum(1 for i in inds if i.is_proxy)
    if na_count >= 2:
        return "LOW"
    if na_count == 1 or proxy_count >= 1 or has_extra_blind_spot:
        return "MEDIUM"
    return "HIGH"


def _traffic_light_for_overall(ai_tier: str, btc_tier: str) -> str:
    max_rank = max(TIER_RANK[ai_tier], TIER_RANK[btc_tier])
    if max_rank >= 3 or (TIER_RANK[ai_tier] >= 2 and TIER_RANK[btc_tier] >= 2):
        return "RED"
    if max_rank >= 2:
        return "RED" if TIER_RANK[btc_tier] >= 2 else "YELLOW"
    if max_rank == 1:
        return "YELLOW"
    return "GREEN"


def evaluate_regime(
    market_data: Dict[str, Any],
    manual_inputs: Optional[Dict[str, Any]] = None,
) -> ContagionAssessment:
    manual = manual_inputs or {}
    fred = market_data.get("fred", {}) or {}
    yahoo = market_data.get("yahoo", {}) or {}
    quotes = yahoo.get("quotes", {}) or {}
    llama = market_data.get("defillama", {}) or {}
    okx = market_data.get("okx", {}) or {}
    deribit = market_data.get("deribit", {}) or {}
    mempool = market_data.get("mempool", {}) or {}

    fred_cache_tag = " [CACHED]" if fred.get("from_cache") else ""
    fred_stale_tag = " [STALE]" if fred.get("is_stale_cache") else ""

    indicators: List[IndicatorResult] = []
    overrides_active: List[str] = []
    vetoes: List[str] = []

    ai_red_ev: List[str] = []
    ai_amb_ev: List[str] = []
    ai_contradictory: List[str] = []
    ai_missing: List[str] = []
    btc_red_ev: List[str] = []
    btc_amb_ev: List[str] = []
    btc_contradictory: List[str] = []
    btc_missing: List[str] = []

    ai_infra_status = "NA"
    ai_infra_is_override = False
    ndx_status = "NA"

    ndx = quotes.get("^NDX")
    btc = quotes.get("BTC-USD")
    dxy = quotes.get("DX-Y.NYB")
    ibit = quotes.get("IBIT")
    fbtc = quotes.get("FBTC")
    mstr = quotes.get("MSTR")

    ndx_dd_pct: Optional[float] = ndx.get("drawdown_pct") if ndx else None
    ndx_20d_pct: Optional[float] = yahoo.get("ndx_20d_pct")
    if ndx_20d_pct is None and ndx:
        ndx_20d_pct = ndx.get("ret_20d_pct")
    qqqe_dd = yahoo.get("qqqe_dd_pct")
    rsp_dd = yahoo.get("rsp_dd_pct")
    breadth_spreading = bool(yahoo.get("breadth_spreading"))

    # ── Track 1: AI & Credit Contagion ──────────────────────────────────────

    hy = fred.get("hy_oas")
    hy_latest: Optional[float] = hy.get("latest") if hy else None
    dxy_price: Optional[float] = dxy.get("price") if dxy else None
    hy_status = "NA"
    if hy_latest is None:
        indicators.append(
            IndicatorResult(
                1, "AI_CREDIT", "CRITICAL", "US HY Credit Spreads + Vel", "NA",
                "N/A", "N/A", "R >5% or 14d>=+0.75pp@>=4%", "FRED BAMLH0A0HYM2", "UNAVAILABLE",
            )
        )
        ai_missing.append("FRED BAMLH0A0HYM2 unavailable.")
    else:
        hy_d14 = hy.get("delta_14d")
        hy_d30 = hy.get("delta_30d")
        hy_pk = hy.get("peak_20td")
        hy_tight = hy.get("tightening_from_peak_20td")
        if (
            hy_latest > 5.0
            or (hy_d14 is not None and hy_d14 >= 0.75 and hy_latest >= 4.0)
            or (hy_d30 is not None and hy_d30 >= 1.25)
        ):
            hy_status = "RED"
        elif (
            hy_latest >= 4.0
            or (hy_d14 is not None and hy_d14 >= 0.50)
            or (hy_d30 is not None and hy_d30 >= 0.80)
            or (dxy_price is not None and dxy_price >= 108.0 and hy_d14 is not None and hy_d14 > 0.05)
        ):
            hy_status = "AMBER"
        else:
            hy_status = "GREEN"

        if hy_latest >= 7.0:
            vetoes.append(f"HY_SEVERE_STRESS_7PCT (HY OAS {hy_latest:.2f}% >= 7.00%)")

        vel_parts = []
        if hy_d14 is not None:
            vel_parts.append(f"14d {hy_d14:+.2f}pp")
        if hy_d30 is not None:
            vel_parts.append(f"30d {hy_d30:+.2f}pp")
        if hy_pk is not None and hy_tight is not None and hy_tight <= -0.15:
            vel_parts.append(f"off 20td pk {hy_pk:.2f}% ({hy_tight:+.2f}pp)")
        vel_note = " | ".join(vel_parts) if vel_parts else "steady"
        dxy_str = f" | DXY {dxy_price:.1f}" if dxy_price is not None else ""

        indicators.append(
            IndicatorResult(
                1, "AI_CREDIT", "CRITICAL", "US HY Credit Spreads + Vel", hy_status,
                f"{hy_latest:.2f}%{dxy_str}",
                vel_note,
                "G <4% calm | A >=4% or +0.5/14d | R >5% or +0.75/14d",
                f"FRED BAMLH0A0HYM2{fred_cache_tag}",
                f"{hy['date']}{fred_stale_tag}",
            )
        )
        if hy_status == "RED":
            ai_red_ev.append(f"HY credit spreads stressed ({hy_latest:.2f}%, {vel_note}).")
        elif hy_status == "AMBER":
            ai_amb_ev.append(f"HY credit spreads caution ({hy_latest:.2f}%, {vel_note}).")
        elif hy_d14 is not None and hy_d14 <= -0.15:
            ai_contradictory.append(f"US HY OAS easing ({hy_latest:.2f}%, 14d {hy_d14:+.2f}pp) — no credit-market contagion confirmed.")
        else:
            ai_contradictory.append(f"US HY OAS calm at {hy_latest:.2f}% (below 4.0% stress watch).")

    ai_ov = manual.get("ai_infra") or {}
    ov_st = _clean_status(ai_ov.get("status")) if ai_ov.get("enabled") else None
    ai_avg_dd = yahoo.get("ai_infra_avg_dd_pct")
    ai_avg_20d = yahoo.get("ai_infra_avg_20d_pct")
    if ov_st:
        ai_infra_status = ov_st
        ai_infra_is_override = True
        overrides_active.append("ai_infra")
        note = ai_ov.get("note") or "Manual AI infra credit/contract flag"
        indicators.append(
            IndicatorResult(
                2, "AI_CREDIT", "CRITICAL", "AI Infra Stress (Defaults/Eq)", ov_st,
                note[:44], "Manual override active", "Manual defaults/contracts/refi",
                "Manual override", "Manual", is_proxy=False, is_override=True,
            )
        )
        if ov_st == "RED":
            ai_red_ev.append(f"AI infra override RED: {note}")
        elif ov_st == "AMBER":
            ai_amb_ev.append(f"AI infra override AMBER: {note}")
        else:
            ai_contradictory.append(f"AI infra manual check GREEN: {note}")
    elif ai_avg_dd is None:
        indicators.append(
            IndicatorResult(
                2, "AI_CREDIT", "CRITICAL", "AI Infra (NVDA/CRWV/ORCL/NBIS)", "NA",
                "N/A", "N/A", "G <20% | A 20–35% | R >35% DD", "Yahoo basket", "UNAVAILABLE",
            )
        )
        ai_missing.append("AI infrastructure equity basket unavailable.")
    else:
        dd_abs = max(0.0, -ai_avg_dd)
        r20 = ai_avg_20d if ai_avg_20d is not None else 0.0
        if dd_abs > 35.0 or r20 <= -20.0:
            st = "RED"
        elif dd_abs >= 20.0 or r20 <= -10.0:
            st = "AMBER"
        else:
            st = "GREEN"
        ai_infra_status = st
        parts = [f"{s} {quotes[s]['drawdown_pct']:+.0f}%" for s in ("NVDA", "CRWV", "ORCL", "NBIS") if s in quotes]
        indicators.append(
            IndicatorResult(
                2, "AI_CREDIT", "CRITICAL", "AI Infra (NVDA/CRWV/ORCL/NBIS)", st,
                f"Avg {ai_avg_dd:+.1f}% ({', '.join(parts)})",
                f"20d {r20:+.1f}% [eq proxy]",
                "A >=20% DD/-10% 20d | R >35% DD/-20% 20d",
                "Yahoo basket [PROXY]",
                quotes["NVDA"]["date"] if "NVDA" in quotes else "Daily",
                is_proxy=True,
            )
        )
        ai_missing.append("Private-credit AI debt defaults, rating actions & contract cancellations require manual/filing review.")
        if st == "RED":
            ai_red_ev.append(f"AI infra equity proxy deeply drawn down (avg {ai_avg_dd:+.1f}%, 20d {r20:+.1f}%).")
        elif st == "AMBER":
            ai_amb_ev.append(f"AI infra equity proxy weakening (avg {ai_avg_dd:+.1f}%, 20d {r20:+.1f}%).")
        else:
            ai_contradictory.append(f"AI infra equities resilient (avg {ai_avg_dd:+.1f}% vs 52W).")

    if ndx_dd_pct is None:
        indicators.append(
            IndicatorResult(
                3, "AI_CREDIT", "HIGH", "Nasdaq-100 & Breadth", "NA",
                "N/A", "N/A", "Early warn before -20%", "Yahoo ^NDX/QQQE/RSP", "UNAVAILABLE",
            )
        )
        ai_missing.append("Nasdaq-100 (^NDX) unavailable.")
    else:
        dd_abs = max(0.0, -ndx_dd_pct)
        v20 = ndx_20d_pct if ndx_20d_pct is not None else 0.0
        if dd_abs > 20.0 or (dd_abs >= 12.0 and breadth_spreading and v20 <= -8.0):
            st = "RED"
        elif dd_abs >= 10.0 or v20 <= -7.0 or breadth_spreading:
            st = "AMBER"
        else:
            st = "GREEN"
        ndx_status = st
        b_parts = []
        if qqqe_dd is not None:
            b_parts.append(f"QQQE {qqqe_dd:+.1f}%")
        if rsp_dd is not None:
            b_parts.append(f"RSP {rsp_dd:+.1f}%")
        b_label = f" | {' '.join(b_parts)}" if b_parts else ""
        indicators.append(
            IndicatorResult(
                3, "AI_CREDIT", "HIGH", "Nasdaq-100 & Breadth", st,
                f"{ndx['price']:,.0f} ({ndx_dd_pct:+.1f}% vs 52W){b_label}",
                f"20d {v20:+.1f}% | breadth={'SPREADING' if breadth_spreading else 'contained'}",
                "A >=10% DD / -7% 20d / breadth | R >20%",
                "Yahoo ^NDX/QQQE/RSP",
                ndx["date"],
            )
        )
        if st == "RED":
            ai_red_ev.append(f"Broad equity breakdown: NDX {ndx_dd_pct:+.1f}% vs 52W, 20d {v20:+.1f}%.")
        elif st == "AMBER":
            ai_amb_ev.append(f"Nasdaq-100 in early caution ({ndx_dd_pct:+.1f}% vs 52W, 20d {v20:+.1f}%).")
            if not breadth_spreading:
                ai_contradictory.append(
                    f"Equal-weight breadth still contained (QQQE {qqqe_dd:+.1f}%, RSP {rsp_dd:+.1f}%)."
                    if (qqqe_dd is not None and rsp_dd is not None)
                    else "Broad market breadth not yet breaking down."
                )
        else:
            ai_contradictory.append(f"Nasdaq-100 healthy ({ndx_dd_pct:+.1f}% vs 52W, 20d {v20:+.1f}%).")

    dff = fred.get("dff")
    walcl = fred.get("walcl")
    t10y2y = fred.get("t10y2y")
    fed_status = "NA"
    if not dff:
        indicators.append(
            IndicatorResult(
                4, "AI_CREDIT", "CRITICAL", "Fed Policy & Liquidity", "NA",
                "N/A", "N/A", "R hike in >=10% DD or >=4% in >20%", "FRED DFF/WALCL", "UNAVAILABLE",
            )
        )
        ai_missing.append("FRED DFF policy rate unavailable.")
    else:
        rate = dff["latest"]
        d180 = dff["delta_180d"]
        w90 = walcl["chg_90d_pct"] if walcl else None
        ndx_dd_abs = max(0.0, -(ndx_dd_pct or 0.0))
        if (d180 >= 0.25 and ndx_dd_abs >= 10.0) or (rate >= 4.0 and ndx_dd_abs > 20.0):
            fed_status = "RED"
        elif ndx_dd_abs >= 10.0 and (d180 > -0.25 or (w90 is not None and w90 <= -2.0)):
            fed_status = "AMBER"
        else:
            fed_status = "GREEN"
        w_str = f" | BS ${walcl['latest_usd_t']:.2f}T (90d {w90:+.1f}%)" if walcl else ""
        yc_str = f" | 10Y-2Y {t10y2y['latest']:+.2f}%" if t10y2y else ""
        indicators.append(
            IndicatorResult(
                4, "AI_CREDIT", "CRITICAL", "Fed Policy & Liquidity", fed_status,
                f"DFF {rate:.2f}%{w_str}",
                f"180d {d180:+.2f}pp{yc_str}",
                "A hold/QT in >=10% DD | R hike or >=4%/>20%",
                f"FRED DFF/WALCL/T10Y2Y{fred_cache_tag}",
                f"{dff['date']}{fred_stale_tag}",
            )
        )
        if fed_status == "RED":
            ai_red_ev.append(f"Fed restrictive/tightening into equity drawdown (DFF {rate:.2f}%, 180d {d180:+.2f}pp).")
        elif fed_status == "AMBER":
            ai_amb_ev.append(f"Fed not yet easing into NDX pullback (DFF {rate:.2f}%, 180d {d180:+.2f}pp).")
        elif d180 <= -0.25:
            ai_contradictory.append(f"Fed already easing (DFF 180d {d180:+.2f}pp), cushioning liquidity.")

    pce = fred.get("core_pce")
    cpi = fred.get("cpi")
    unrate = fred.get("unrate")
    growth_ov = manual.get("macro_growth_weakening") or {}
    manual_weak = bool(growth_ov.get("enabled") and growth_ov.get("weakening"))
    if manual_weak:
        overrides_active.append("macro_growth_weakening")
    inf_status = "NA"
    if not pce and not cpi:
        indicators.append(
            IndicatorResult(
                5, "AI_CREDIT", "CRITICAL", "Inflation & Growth (Stagfl)", "NA",
                "N/A", "N/A", "R hot infl + weak growth", "FRED PCE/CPI/UR", "UNAVAILABLE",
            )
        )
        ai_missing.append("FRED Core PCE / CPI unavailable.")
    else:
        pce_yoy = pce["yoy_pct"] if pce else None
        cpi_yoy = cpi["yoy_pct"] if cpi else None
        sahm_rise = unrate["sahm_rise_pp"] if unrate else 0.0
        weak_growth = manual_weak or sahm_rise >= 0.30
        hot_infl = (pce_yoy is not None and pce_yoy > 3.0) or (cpi_yoy is not None and cpi_yoy > 3.3)
        elev_infl = (pce_yoy is not None and pce_yoy > 2.5) or (cpi_yoy is not None and cpi_yoy > 2.8)
        if hot_infl and weak_growth:
            inf_status = "RED"
        elif elev_infl or weak_growth:
            inf_status = "AMBER"
        else:
            inf_status = "GREEN"

        pce_str = f"PCE {pce_yoy:.2f}%" if pce_yoy is not None else "PCE N/A"
        cpi_str = f"CPI {cpi_yoy:.2f}%" if cpi_yoy is not None else "CPI N/A"
        ur_str = f"UR {unrate['latest']:.1f}% ({sahm_rise:+.2f}pp)" if unrate else "UR N/A"
        p3m = f"PCE 3m ann {pce['pace_3m_ann_pct']:.2f}%" if (pce and pce.get("pace_3m_ann_pct") is not None) else ""
        ref_dt = pce["date"] if pce else (cpi["date"] if cpi else "Monthly")
        indicators.append(
            IndicatorResult(
                5, "AI_CREDIT", "CRITICAL", "Inflation & Growth (Stagfl)", inf_status,
                f"{pce_str} | {cpi_str} | {ur_str}",
                p3m or "monthly series",
                "G PCE<=2.5% | R hot+UR>=+0.3pp",
                f"FRED PCE/CPI/UR{fred_cache_tag}",
                f"{ref_dt} (monthly lag){fred_stale_tag}",
                is_override=manual_weak,
            )
        )
        ai_missing.append(f"CPI/PCE/UNRATE are monthly lagged releases (latest ref: {ref_dt}).")
        if inf_status == "RED":
            ai_red_ev.append(f"Stagflation risk active ({pce_str}, {cpi_str}, {ur_str}).")
        elif inf_status == "AMBER":
            ai_amb_ev.append(f"Inflation/growth constraint ({pce_str}, {cpi_str}, {ur_str}).")
            if not weak_growth:
                ai_contradictory.append(f"Labor market not cracking yet ({ur_str}, below +0.30pp trigger).")
        else:
            ai_contradictory.append(f"Inflation contained & labor stable ({pce_str}, {ur_str}).")

    if fed_status == "RED" and inf_status == "RED":
        vetoes.append("STAGFLATION_TRAP_VETO (Fed restrictive/hiking + sticky inflation with weakening growth)")

    # ── Track 2: Bitcoin Contagion ──────────────────────────────────────────

    corr_qqq: Optional[float] = yahoo.get("btc_qqq_corr_30d")
    corr_soxx: Optional[float] = yahoo.get("btc_soxx_corr_30d")
    if corr_qqq is None:
        indicators.append(
            IndicatorResult(
                6, "BTC", "HIGH", "BTC–QQQ / SOXX 30d Corr", "NA",
                "N/A", "N/A", "R >0.60 in NDX>=10% DD", "Yahoo 30d log ret", "UNAVAILABLE",
            )
        )
        btc_missing.append("BTC–QQQ 30d correlation unavailable.")
    else:
        ndx_dd_abs = max(0.0, -(ndx_dd_pct or 0.0))
        if corr_qqq > 0.60 and ndx_dd_abs >= 10.0:
            st = "RED"
        elif (corr_qqq >= 0.35 and ndx_dd_abs >= 10.0) or corr_qqq >= 0.55:
            st = "AMBER"
        else:
            st = "GREEN"
        soxx_str = f" | SOXX {corr_soxx:+.2f}" if corr_soxx is not None else ""
        indicators.append(
            IndicatorResult(
                6, "BTC", "HIGH", "BTC–QQQ / SOXX 30d Corr", st,
                f"QQQ {corr_qqq:+.2f}{soxx_str}",
                "30 trading-day log returns",
                "A >=0.35 in DD / >=0.55 calm | R >0.60 in DD",
                "Yahoo Finance",
                btc["date"] if btc else "Daily",
            )
        )
        if st == "RED":
            btc_red_ev.append(f"High equity lockstep during pullback (BTC–QQQ {corr_qqq:+.2f}).")
        elif st == "AMBER":
            btc_amb_ev.append(f"Moderate equity coupling (BTC–QQQ {corr_qqq:+.2f}) during NDX pullback.")
        else:
            btc_contradictory.append(f"BTC decoupled from Nasdaq (30d corr {corr_qqq:+.2f}).")

    etf_ov = manual.get("etf_weekly_flows") or {}
    if etf_ov.get("enabled") and isinstance(etf_ov.get("weekly_net_usd_m"), list) and etf_ov["weekly_net_usd_m"]:
        flows = [float(x) for x in etf_ov["weekly_net_usd_m"]]
        consec_out = 0
        for v in reversed(flows):
            if v < 0:
                consec_out += 1
            else:
                break
        last_4w = sum(flows[-4:])
        if consec_out >= 3 or last_4w <= -1500.0:
            st = "RED"
        elif consec_out >= 2 or last_4w <= -500.0:
            st = "AMBER"
        else:
            st = "GREEN"
        overrides_active.append("etf_weekly_flows")
        indicators.append(
            IndicatorResult(
                7, "BTC", "HIGH", "Spot BTC ETF Flows", st,
                f"4w {last_4w:+,.0f}M USD",
                f"{consec_out}wk consecutive outflow streak",
                "A 2wk out / <=-$500M | R >=3wk / <=-$1.5B",
                "Manual override (exact USD)",
                manual.get("updated_utc", "Manual"),
                is_proxy=False, is_override=True,
            )
        )
        if st == "RED":
            btc_red_ev.append(f"Spot BTC ETF net outflows: 4w {last_4w:+,.0f}M USD ({consec_out}wk streak).")
        elif st == "AMBER":
            btc_amb_ev.append(f"Spot BTC ETF net outflows: 4w {last_4w:+,.0f}M USD ({consec_out}wk streak).")
        else:
            btc_contradictory.append(f"Spot BTC ETF flows resilient (4w {last_4w:+,.0f}M USD).")
    elif ibit or fbtc:
        proxies = [q for q in (ibit, fbtc) if q]
        avg_ret_20d = sum(q["ret_20d_pct"] for q in proxies) / len(proxies)
        avg_ud_vol = sum(q["up_down_vol_ratio_20d"] for q in proxies) / len(proxies)
        if avg_ret_20d <= -15.0 and avg_ud_vol < 0.85:
            st = "RED"
        elif avg_ret_20d <= -7.0 or avg_ud_vol < 0.90:
            st = "AMBER"
        else:
            st = "GREEN"
        indicators.append(
            IndicatorResult(
                7, "BTC", "HIGH", "Spot BTC ETF Flows [PROXY]", st,
                f"IBIT/FBTC 20d {avg_ret_20d:+.1f}%",
                f"Up/Down Vol {avg_ud_vol:.2f}x (proxy only)",
                "R 20d<=-15% & U/D<0.85x",
                "Yahoo IBIT/FBTC [PROXY]",
                proxies[0]["date"],
                is_proxy=True,
            )
        )
        btc_missing.append("Official spot BTC ETF net flow USD totals not scraped (Farside Cloudflare-gated); using IBIT/FBTC proxy.")
        if st == "RED":
            btc_red_ev.append(f"ETF proxy shows heavy selling pressure (20d {avg_ret_20d:+.1f}%, U/D vol {avg_ud_vol:.2f}x).")
        elif st == "AMBER":
            btc_amb_ev.append(f"ETF proxy softening (20d {avg_ret_20d:+.1f}%, U/D vol {avg_ud_vol:.2f}x).")
        else:
            btc_contradictory.append(f"ETF proxy steady (20d {avg_ret_20d:+.1f}%, U/D vol {avg_ud_vol:.2f}x).")
    else:
        indicators.append(
            IndicatorResult(
                7, "BTC", "HIGH", "Spot BTC ETF Flows", "NA",
                "N/A", "N/A", "R >=3wk out or 4w <=-$1.5B", "UNAVAILABLE", "UNAVAILABLE",
            )
        )
        btc_missing.append("Both official ETF flows and IBIT/FBTC proxy unavailable.")

    stable_7d = llama.get("chg_7d_pct") if llama else None
    stable_30d = llama.get("chg_30d_pct") if llama else None
    stable_90d = llama.get("chg_90d_pct") if llama else None
    if stable_30d is None:
        indicators.append(
            IndicatorResult(
                8, "BTC", "HIGH", "Stablecoin Market Cap", "NA",
                "N/A", "N/A", "R 30d<-2.5% or 90d<-5.0%", "DefiLlama", "UNAVAILABLE",
            )
        )
        btc_missing.append("DefiLlama stablecoin supply unavailable.")
    else:
        if stable_30d < -2.5 or (stable_90d is not None and stable_90d < -5.0):
            st = "RED"
        elif stable_30d < 0.0 or (stable_7d is not None and stable_7d < -1.0):
            st = "AMBER"
        else:
            st = "GREEN"
        s7 = f"7d {stable_7d:+.2f}% | " if stable_7d is not None else ""
        btc_30d = btc["ret_30d_pct"] if btc else None
        coincide = " + BTC selling" if (st == "RED" and btc_30d is not None and btc_30d < -5.0) else ""
        indicators.append(
            IndicatorResult(
                8, "BTC", "HIGH", "Stablecoin Market Cap", st,
                f"${llama['total_usd_b']:.1f}B",
                f"{s7}30d {stable_30d:+.2f}% | 90d {stable_90d:+.2f}%{coincide}",
                "G 30d>=0% | A <0% | R <-2.5%/30d or <-5%/90d",
                "DefiLlama",
                llama.get("date_utc", "Daily"),
            )
        )
        if st == "RED":
            btc_red_ev.append(f"Stablecoin supply contracting (${llama['total_usd_b']:.1f}B, 30d {stable_30d:+.2f}%, 90d {stable_90d:+.2f}%{coincide}).")
        elif st == "AMBER":
            btc_amb_ev.append(f"Stablecoin supply edging lower (30d {stable_30d:+.2f}%).")
        else:
            btc_contradictory.append(f"Stablecoin liquidity expanding/stable (30d {stable_30d:+.2f}%, 90d {stable_90d:+.2f}%).")

    funding_8h = okx.get("funding_8h_pct")
    oi_7d = okx.get("oi_chg_7d_pct")
    basis_ann = deribit.get("basis_ann_pct")
    btc_7d = btc.get("ret_7d_pct") if btc else None
    deriv_src = f"{okx.get('source', 'OKX')} + Deribit"
    btc_missing.append("Cross-exchange USD liquidation totals require a paid API (e.g., CoinGlass); not fabricated.")
    if funding_8h is None and basis_ann is None:
        indicators.append(
            IndicatorResult(
                9, "BTC", "HIGH", "BTC Perps, OI & Basis", "NA",
                "N/A", "N/A", "R falling+lev or panic flush", deriv_src, "UNAVAILABLE",
            )
        )
        btc_missing.append("Perp funding and futures basis feeds unavailable.")
    else:
        f_val = funding_8h if funding_8h is not None else 0.0
        b_val = basis_ann if basis_ann is not None else 6.0
        btc7 = btc_7d if btc_7d is not None else 0.0
        oi7 = oi_7d if oi_7d is not None else 0.0
        falling_with_lev = btc7 < -7.0 and f_val > 0.005 and oi7 >= 0.0
        panic_flush = f_val < -0.02 or b_val < 0.0
        amber_lev = (
            f_val > 0.015
            or b_val < 2.0
            or b_val > 15.0
            or (oi7 > 5.0 and -7.0 <= btc7 <= -3.0)
        )
        if falling_with_lev or panic_flush:
            st = "RED"
        elif amber_lev:
            st = "AMBER"
        else:
            st = "GREEN"
        oi_str = f"OI 7d {oi7:+.1f}%" if oi_7d is not None else "OI 7d N/A"
        b_str = f" | Basis {b_val:+.1f}%/yr" if basis_ann is not None else ""
        indicators.append(
            IndicatorResult(
                9, "BTC", "HIGH", "BTC Perps, OI & Basis", st,
                f"Fund {f_val:+.4f}%/8h{b_str}",
                f"{oi_str} | BTC 7d {btc7:+.1f}%",
                "R BTC<-7%+lev or Basis<0%",
                deriv_src,
                "Live snapshot",
                is_proxy=bool(okx.get("is_fallback")),
            )
        )
        if st == "RED":
            reason = "falling price + lingering leverage" if falling_with_lev else "negative funding/basis flush"
            btc_red_ev.append(f"Derivatives stress ({reason}: Fund {f_val:+.4f}%/8h, Basis {b_val:+.1f}%/yr).")
        elif st == "AMBER":
            btc_amb_ev.append(f"Derivatives caution (Fund {f_val:+.4f}%/8h, Basis {b_val:+.1f}%/yr).")
        else:
            btc_contradictory.append(f"Derivatives leverage calm & healthy (Fund {f_val:+.4f}%/8h, Basis {b_val:+.1f}%/yr).")

    tr_ov = manual.get("btc_treasury") or {}
    ov_st = _clean_status(tr_ov.get("status")) if tr_ov.get("enabled") else None
    if ov_st:
        overrides_active.append("btc_treasury")
        note = tr_ov.get("note") or "Manual treasury status"
        indicators.append(
            IndicatorResult(
                10, "BTC", "IMPORTANT", "BTC Treasury Cos (MSTR)", ov_st,
                note[:42], "Manual override active", "Forced sales / refi stress",
                "Manual override", "Manual", is_override=True,
            )
        )
        if ov_st == "RED":
            btc_red_ev.append(f"BTC treasury override RED: {note}")
        elif ov_st == "AMBER":
            btc_amb_ev.append(f"BTC treasury override AMBER: {note}")
        else:
            btc_contradictory.append(f"BTC treasury manual check GREEN: {note}")
    elif mstr is None:
        indicators.append(
            IndicatorResult(
                10, "BTC", "IMPORTANT", "BTC Treasury Cos (MSTR)", "NA",
                "N/A", "N/A", "R >60% DD & >15% lag vs BTC", "Yahoo MSTR", "UNAVAILABLE",
            )
        )
        btc_missing.append("MSTR equity proxy unavailable.")
    else:
        mstr_dd = max(0.0, -mstr["drawdown_pct"])
        rel_30d = mstr["ret_30d_pct"] - (btc["ret_30d_pct"] if btc else 0.0)
        if mstr_dd > 60.0 and rel_30d < -15.0:
            st = "RED"
        elif mstr_dd >= 35.0 or rel_30d < -15.0:
            st = "AMBER"
        else:
            st = "GREEN"
        indicators.append(
            IndicatorResult(
                10, "BTC", "IMPORTANT", "BTC Treasury Cos (MSTR)", st,
                f"MSTR {mstr['drawdown_pct']:+.1f}% vs 52W",
                f"30d vs BTC {rel_30d:+.1f}%",
                "A >=35% DD / <-15% lag | R >60%+lag",
                "Yahoo MSTR [PROXY]",
                mstr["date"],
                is_proxy=True,
            )
        )
        btc_missing.append("Corporate debt-maturity & covenant schedules require filing review unless overridden.")
        if st == "RED":
            btc_red_ev.append(f"MSTR severe stress ({mstr['drawdown_pct']:+.1f}% vs 52W, 30d vs BTC {rel_30d:+.1f}%).")
        elif st == "AMBER":
            btc_amb_ev.append(f"MSTR elevated drawdown ({mstr['drawdown_pct']:+.1f}% vs 52W, 30d vs BTC {rel_30d:+.1f}%).")
        else:
            btc_contradictory.append(f"MSTR balance-sheet equity proxy stable ({mstr['drawdown_pct']:+.1f}% vs 52W).")

    mn_ov = manual.get("miners") or {}
    ov_st = _clean_status(mn_ov.get("status")) if mn_ov.get("enabled") else None
    hr_dd = mempool.get("drawdown_pct")
    miner_dd = yahoo.get("miner_avg_dd_pct")
    if ov_st:
        overrides_active.append("miners")
        note = mn_ov.get("note") or "Manual miner status"
        indicators.append(
            IndicatorResult(
                11, "BTC", "IMPORTANT", "BTC Miners & Hashrate", ov_st,
                note[:42], "Manual override active", "Forced reserve liquidation",
                "Manual override", "Manual", is_override=True,
            )
        )
        if ov_st == "RED":
            btc_red_ev.append(f"Miner override RED: {note}")
        elif ov_st == "AMBER":
            btc_amb_ev.append(f"Miner override AMBER: {note}")
        else:
            btc_contradictory.append(f"Miner manual check GREEN: {note}")
    elif hr_dd is None and miner_dd is None:
        indicators.append(
            IndicatorResult(
                11, "BTC", "IMPORTANT", "BTC Miners & Hashrate", "NA",
                "N/A", "N/A", "R HR<-10% or Miners<-45%", "mempool + Yahoo", "UNAVAILABLE",
            )
        )
        btc_missing.append("Miner equities and hashrate unavailable.")
    else:
        hr_abs = max(0.0, -(hr_dd or 0.0))
        mn_abs = max(0.0, -(miner_dd or 0.0))
        if hr_abs > 10.0 or mn_abs > 45.0:
            st = "RED"
        elif hr_abs >= 5.0 or mn_abs >= 25.0:
            st = "AMBER"
        else:
            st = "GREEN"
        hr_str = f"HR {mempool['hashrate_7d_eh']:.0f} EH/s ({hr_dd:+.1f}%)" if hr_dd is not None else "HR N/A"
        mn_str = f"Miners {miner_dd:+.1f}%" if miner_dd is not None else "Miners N/A"
        indicators.append(
            IndicatorResult(
                11, "BTC", "IMPORTANT", "BTC Miners & Hashrate", st,
                hr_str, mn_str,
                "A HR -5..-10% / Mn -25..-45% | R <-10% / <-45%",
                "mempool.space + Yahoo",
                mempool.get("date_utc", "Daily"),
            )
        )
        if st == "RED":
            btc_red_ev.append(f"Miner/hashrate distress ({hr_str}, {mn_str}).")
        elif st == "AMBER":
            btc_amb_ev.append(f"Miner/hashrate softening ({hr_str}, {mn_str}).")
        else:
            btc_contradictory.append(f"Hashrate & miner equities healthy ({hr_str}, {mn_str}).")

    # ── Multi-Indicator Track Classifications ───────────────────────────────

    ai_inds = [i for i in indicators if i.track == "AI_CREDIT"]
    btc_inds = [i for i in indicators if i.track == "BTC"]

    ai_red = sum(1 for i in ai_inds if i.status == "RED")
    ai_amb = sum(1 for i in ai_inds if i.status == "AMBER")
    ai_grn = sum(1 for i in ai_inds if i.status == "GREEN")
    ai_na = sum(1 for i in ai_inds if i.status == "NA")

    ai_supporting = ai_red_ev + ai_amb_ev
    btc_supporting = btc_red_ev + btc_amb_ev

    # Track 1 requires a contagion-spread confirmation before escalating to CONFIRMED STRESS
    # (prevents equity-only proxy DD + restrictive Fed from mimicking a credit crisis while HY is calm).
    contagion_spreading = (
        hy_status in ("AMBER", "RED")
        or ndx_status == "RED"
        or (ai_infra_is_override and ai_infra_status == "RED")
    )

    if (ai_red >= 3 and hy_status == "RED") or (hy_latest is not None and hy_latest >= 7.0 and ai_red >= 2):
        ai_tier = "SYSTEMIC CRISIS"
    elif contagion_spreading and (ai_red >= 2 or (ai_red >= 1 and ai_amb >= 3)):
        ai_tier = "CONFIRMED STRESS"
    elif ai_red >= 1 or ai_amb >= 2:
        ai_tier = "EARLY WARNING"
    else:
        ai_tier = "NORMAL"

    btc_red = sum(1 for i in btc_inds if i.status == "RED")
    btc_amb = sum(1 for i in btc_inds if i.status == "AMBER")
    btc_grn = sum(1 for i in btc_inds if i.status == "GREEN")
    btc_na = sum(1 for i in btc_inds if i.status == "NA")

    ind7_etf = next((i for i in btc_inds if i.id == 7), None)
    ind8_stab = next((i for i in btc_inds if i.id == 8), None)
    ind9_deriv = next((i for i in btc_inds if i.id == 9), None)

    if btc_red >= 4 or (
        btc_red >= 3
        and ind9_deriv is not None
        and ind9_deriv.status == "RED"
        and ((ind8_stab and ind8_stab.status == "RED") or (ind7_etf and ind7_etf.status == "RED"))
    ):
        btc_tier = "SYSTEMIC CRISIS"
    elif btc_red >= 2 or (btc_red == 1 and btc_amb >= 3):
        btc_tier = "CONFIRMED STRESS"
    elif btc_red == 1 or btc_amb >= 2:
        btc_tier = "EARLY WARNING"
    else:
        btc_tier = "NORMAL"

    ai_change = [
        "Escalate if HY OAS breaks >4.0% (or widens >=+0.50pp in 14d) alongside AI infra defaults/contract cancellations."
        if ai_tier in ("NORMAL", "EARLY WARNING")
        else "De-escalate if HY OAS stays below 4.0%, equal-weight breadth recovers, and Fed pivots to easing.",
        "Confirm private-credit health via debt-issuance / rating-change updates in manual_inputs.json.",
    ]
    btc_change = [
        "Escalate if spot ETF outflows persist >=3 weeks, stablecoins contract >2.5%/30d, and leverage rises into falling spot."
        if btc_tier in ("NORMAL", "EARLY WARNING")
        else "De-escalate if stablecoin 30d/90d turns flat-to-positive, miner/hashrate drop stabilizes, and ETF flows turn positive.",
        "Add official weekly USD ETF flows in manual_inputs.json to raise BTC track confidence.",
    ]

    ai_track = TrackAssessment(
        track_name="AI & Credit Contagion",
        tier=ai_tier,
        confidence=_compute_confidence(ai_inds, has_extra_blind_spot=bool(fred.get("is_stale_cache"))),
        red_count=ai_red, amber_count=ai_amb, green_count=ai_grn, na_count=ai_na,
        supporting_evidence=ai_supporting or ["No active AI/credit warning signals."],
        contradictory_evidence=ai_contradictory or ["No offsetting evidence offsetting current stress."],
        missing_or_delayed=ai_missing,
        what_would_change=ai_change,
    )
    btc_track = TrackAssessment(
        track_name="Bitcoin Contagion",
        tier=btc_tier,
        confidence=_compute_confidence(btc_inds),
        red_count=btc_red, amber_count=btc_amb, green_count=btc_grn, na_count=btc_na,
        supporting_evidence=btc_supporting or ["No active BTC contagion signals."],
        contradictory_evidence=btc_contradictory or ["No offsetting BTC liquidity signals."],
        missing_or_delayed=btc_missing,
        what_would_change=btc_change,
    )

    ai_r, btc_r = TIER_RANK[ai_tier], TIER_RANK[btc_tier]
    if ai_r >= 3 and btc_r >= 3:
        overall = "SYSTEMIC CROSS-MARKET CRISIS REACHING BITCOIN"
    elif ai_r >= 2 and btc_r >= 2:
        overall = "CROSS-MARKET CONTAGION REACHING BITCOIN"
    elif ai_r >= 2 and btc_r <= 1:
        overall = "AI / CREDIT STRESS (BTC CURRENTLY INSULATED)"
    elif btc_r >= 2 and ai_r <= 1:
        overall = "CRYPTO / MINER STRESS (US CREDIT CALM)"
    elif ai_r == 1 and btc_r == 1:
        overall = "DUAL EARLY WARNING (MONITORING — NO CRISIS)"
    elif ai_r == 1:
        overall = "AI / MACRO EARLY WARNING (BTC CALM)"
    elif btc_r == 1:
        overall = "BTC EARLY WARNING (AI / CREDIT CALM)"
    else:
        overall = "CONTAINED — NO DEVELOPING CONTAGION"

    dff_180d = dff["delta_180d"] if dff else None
    p2_fed = dff_180d is not None and dff_180d <= -0.25
    p2_ndx = ndx_dd_pct is not None and ndx_dd_pct <= -10.0
    p2_corr = corr_qqq is not None and corr_qqq < 0.35
    p2_stab = stable_30d is not None and stable_30d >= 0.0
    phase2_decoupling = p2_fed and p2_ndx and p2_corr and p2_stab
    if phase2_decoupling:
        phase2_note = "ACTIVE — Fed easing + NDX pullback + BTC decoupled + stablecoins growing."
    else:
        pending = []
        if not p2_ndx:
            pending.append("no >=10% NDX DD")
        if not p2_fed:
            pending.append("Fed 180d not cutting >=0.25pp")
        if not p2_corr:
            pending.append("BTC–QQQ corr >=0.35")
        if not p2_stab:
            pending.append("stablecoins 30d <0%")
        phase2_note = f"Inactive ({'; '.join(pending)})"

    btc_txt = f"BTC ${btc['price']:,.0f}" if btc else "BTC N/A"
    ndx_txt = f"NDX {ndx_dd_pct:+.1f}% vs 52W" if ndx_dd_pct is not None else "NDX N/A"
    hy_txt = f"HY OAS {hy_latest:.2f}%" if hy_latest is not None else "HY OAS N/A"
    corr_txt = f"BTC–QQQ {corr_qqq:+.2f}" if corr_qqq is not None else "corr N/A"

    whats_happening = (
        f"AI/Credit: {ai_tier} ({ai_red}R/{ai_amb}A/{ai_grn}G, conf {ai_track.confidence}) | "
        f"BTC: {btc_tier} ({btc_red}R/{btc_amb}A/{btc_grn}G, conf {btc_track.confidence}). "
        f"{btc_txt} | {ndx_txt} | {hy_txt} | {corr_txt}."
    )
    if vetoes:
        why_risk_check = f"Active threshold notice: {' ; '.join(vetoes)}."
    else:
        key_contra = ai_contradictory[0] if ai_contradictory else ""
        key_sup = btc_supporting[0] if btc_supporting else (ai_supporting[0] if ai_supporting else "")
        why_risk_check = f"Key pressure: {key_sup}  |  Offset: {key_contra}"

    next_move = (
        "Monitoring posture only (no automated trade instruction). Cross-check official weekly ETF flows "
        "and private-credit AI financing updates; reassess tier only when multiple independent indicators confirm together."
    )

    return ContagionAssessment(
        ai_credit=ai_track,
        btc=btc_track,
        overall_diagnosis=overall,
        overall_traffic_light=_traffic_light_for_overall(ai_tier, btc_tier),
        phase2_decoupling=phase2_decoupling,
        phase2_note=phase2_note,
        vetoes=vetoes,
        overrides_active=overrides_active,
        indicators=indicators,
        bottom_line={
            "whats_happening": whats_happening,
            "why_risk_check": why_risk_check,
            "next_move": next_move,
        },
    )
