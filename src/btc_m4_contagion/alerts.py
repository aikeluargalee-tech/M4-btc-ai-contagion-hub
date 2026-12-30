"""State-transition alert system for M4 AI Bubble & Financial Contagion Risk Monitor.

Avoids noisy repeated alerts by firing primarily on:
  - Tier upgrades/downgrades on Track 1 (AI & Credit) or Track 2 (BTC)
  - Credit spread widening velocity (>= +0.50pp / 14d or >= +1.00pp / 30d)
  - Equity deterioration velocity (^NDX 20d <= -8.0%)
  - Cross-sector contagion (both tracks >= CONFIRMED STRESS)
  - Risk resolution (downgrade or HY OAS tightening >= 0.35pp off 20td peak)
  - Feed health errors
All timestamps strictly use UTC and SGT (UTC+8).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from btc_m4_contagion.engine import TIER_RANK, ContagionAssessment
from btc_m4_contagion.time_utils import format_timestamps


def _load_state(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_state(path: Path, state: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, ensure_ascii=False)


def _append_alerts(path: Path, alerts: List[Dict[str, Any]]) -> None:
    if not alerts:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        for alert in alerts:
            fh.write(json.dumps(alert, ensure_ascii=False) + "\n")


def read_recent_alerts(path: Path, limit: int = 20) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    items: List[Dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except Exception:
                continue
    except Exception:
        return []
    return list(reversed(items[-limit:]))


def evaluate_alerts(
    market_data: Dict[str, Any],
    assessment: ContagionAssessment,
    state_path: Path,
    alerts_log_path: Path,
    persist: bool = True,
) -> List[Dict[str, Any]]:
    prev = _load_state(state_path)
    ts = format_timestamps()
    alerts: List[Dict[str, Any]] = []

    def _emit(severity: str, alert_type: str, message: str) -> None:
        alerts.append(
            {
                "timestamp_utc": ts["iso_utc"],
                "timestamp_sgt": ts["display_sgt"],
                "severity": severity,
                "type": alert_type,
                "message": message,
            }
        )

    cur_ai = assessment.ai_credit.tier
    cur_btc = assessment.btc.tier
    prev_ai = prev.get("ai_tier")
    prev_btc = prev.get("btc_tier")

    if prev_ai is None:
        _emit("INFO", "BASELINE_INITIALIZED", f"Initial baseline recorded — AI/Credit: {cur_ai}, BTC: {cur_btc}.")
    else:
        if cur_ai != prev_ai:
            if TIER_RANK[cur_ai] > TIER_RANK[prev_ai]:
                sev = "CRITICAL" if TIER_RANK[cur_ai] >= 2 else "WARNING"
                _emit(sev, "AI_TRACK_CHANGE", f"AI & Credit tier escalated: {prev_ai} -> {cur_ai}.")
            else:
                _emit("INFO", "RISK_RESOLUTION", f"AI & Credit tier eased: {prev_ai} -> {cur_ai}.")
        if cur_btc != prev_btc:
            if TIER_RANK[cur_btc] > TIER_RANK[prev_btc]:
                sev = "CRITICAL" if TIER_RANK[cur_btc] >= 2 else "WARNING"
                _emit(sev, "BTC_TRACK_CHANGE", f"BTC Contagion tier escalated: {prev_btc} -> {cur_btc}.")
            else:
                _emit("INFO", "RISK_RESOLUTION", f"BTC Contagion tier eased: {prev_btc} -> {cur_btc}.")

    hy = (market_data.get("fred") or {}).get("hy_oas") or {}
    hy_date = hy.get("date")
    hy_latest = hy.get("latest")
    hy_d14 = hy.get("delta_14d")
    hy_d30 = hy.get("delta_30d")
    hy_tight = hy.get("tightening_from_peak_20td")
    hy_sig = f"{hy_date}:{hy_latest}" if hy_date and hy_latest is not None else None
    hy_already = prev.get("last_hy_sig") == hy_sig

    if not hy_already and hy_latest is not None:
        if (hy_d14 is not None and hy_d14 >= 0.50) or (hy_d30 is not None and hy_d30 >= 1.00):
            if hy_d14 is not None and hy_d30 is not None:
                msg = f"HY OAS widening rapidly: {hy_latest:.2f}% (14d {hy_d14:+.2f}pp, 30d {hy_d30:+.2f}pp)."
            else:
                msg = f"HY OAS widening rapidly: {hy_latest:.2f}%."
            _emit("WARNING", "CREDIT_VELOCITY", msg)
        elif hy_tight is not None and hy_tight <= -0.35:
            _emit(
                "INFO",
                "RISK_RESOLUTION",
                f"HY OAS eased {abs(hy_tight):.2f}pp off 20-trading-day peak ({hy.get('peak_20td', 0):.2f}% -> {hy_latest:.2f}%).",
            )

    ndx_20d = (market_data.get("yahoo") or {}).get("ndx_20d_pct")
    ndx_date = ((market_data.get("yahoo") or {}).get("quotes") or {}).get("^NDX", {}).get("date")
    ndx_vel_active = ndx_20d is not None and ndx_20d <= -8.0
    if ndx_vel_active and not prev.get("ndx_vel_alerted"):
        _emit("WARNING", "EQUITY_VELOCITY", f"Nasdaq-100 20d decline accelerated to {ndx_20d:+.1f}%.")

    corr_qqq = (market_data.get("yahoo") or {}).get("btc_qqq_corr_30d")
    cross_active = TIER_RANK[cur_ai] >= 2 and TIER_RANK[cur_btc] >= 2
    if cross_active and not bool(prev.get("cross_contagion_active")):
        _emit(
            "CRITICAL",
            "CROSS_SECTOR_CONTAGION",
            f"Both AI/Credit ({cur_ai}) and BTC ({cur_btc}) in confirmed stress (BTC–QQQ 30d corr {corr_qqq:+.2f})."
            if corr_qqq is not None
            else f"Both AI/Credit ({cur_ai}) and BTC ({cur_btc}) in confirmed stress.",
        )

    feeds_health = market_data.get("feeds_health") or {}
    err_feeds = sorted(k for k, v in feeds_health.items() if v == "ERROR")
    if err_feeds and err_feeds != prev.get("last_err_feeds"):
        _emit("WARNING", "FEED_HEALTH", f"Data feed errors detected: {', '.join(err_feeds)}.")

    new_state = {
        "updated_utc": ts["iso_utc"],
        "updated_sgt": ts["display_sgt"],
        "ai_tier": cur_ai,
        "btc_tier": cur_btc,
        "overall_diagnosis": assessment.overall_diagnosis,
        "last_hy_sig": hy_sig,
        "ndx_date": ndx_date,
        "ndx_vel_alerted": ndx_vel_active,
        "cross_contagion_active": cross_active,
        "last_err_feeds": err_feeds,
    }

    if persist:
        _save_state(state_path, new_state)
        _append_alerts(alerts_log_path, alerts)

    return alerts
