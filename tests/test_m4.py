"""Comprehensive pytest suite for M4 AI Bubble & Financial Contagion Risk Monitor."""

from __future__ import annotations

import copy
import re
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from btc_m4_contagion.alerts import evaluate_alerts
from btc_m4_contagion.api import create_app
from btc_m4_contagion.engine import evaluate_regime
from btc_m4_contagion.feeds import apply_okx_deribit_fallback, build_offline_fixture
from btc_m4_contagion.packet import render_packet_md
from btc_m4_contagion.static_build import build_static_site
from btc_m4_contagion.time_utils import format_timestamps


def _calm_fixture() -> dict:
    m = build_offline_fixture()
    m["fred"]["hy_oas"].update({"latest": 3.30, "delta_14d": -0.10, "delta_30d": -0.15, "tightening_from_peak_20td": -0.10})
    m["fred"]["dff"].update({"latest": 3.50, "delta_180d": -0.50})
    m["fred"]["core_pce"]["yoy_pct"] = 2.20
    m["fred"]["cpi"]["yoy_pct"] = 2.30
    m["fred"]["unrate"]["sahm_rise_pp"] = 0.05
    m["yahoo"]["quotes"]["^NDX"].update({"drawdown_pct": -2.5, "ret_20d_pct": 3.0})
    m["yahoo"]["quotes"]["BTC-USD"].update({"ret_7d_pct": 2.0, "ret_30d_pct": 5.0})
    m["yahoo"]["quotes"]["IBIT"].update({"ret_20d_pct": 4.0, "up_down_vol_ratio_20d": 1.3})
    m["yahoo"]["quotes"]["FBTC"].update({"ret_20d_pct": 4.0, "up_down_vol_ratio_20d": 1.3})
    m["yahoo"]["quotes"]["MSTR"].update({"drawdown_pct": -15.0, "ret_30d_pct": 7.0})
    m["yahoo"].update({
        "btc_qqq_corr_30d": 0.22,
        "ai_infra_avg_dd_pct": -8.0,
        "ai_infra_avg_20d_pct": 3.0,
        "miner_avg_dd_pct": -10.0,
        "ndx_20d_pct": 3.0,
        "breadth_spreading": False,
    })
    m["defillama"].update({"chg_7d_pct": 0.4, "chg_30d_pct": 1.8, "chg_90d_pct": 5.0})
    m["okx"].update({"funding_8h_pct": 0.008, "oi_chg_7d_pct": 1.5})
    m["deribit"]["basis_ann_pct"] = 8.0
    m["mempool"]["drawdown_pct"] = -2.0
    return m


def test_both_tracks_normal() -> None:
    res = evaluate_regime(_calm_fixture())
    assert res.ai_credit.tier == "NORMAL"
    assert res.btc.tier == "NORMAL"
    assert res.overall_traffic_light == "GREEN"


def test_decoupled_ai_stress_btc_normal() -> None:
    m = _calm_fixture()
    m["fred"]["hy_oas"]["latest"] = 5.40
    m["yahoo"]["ai_infra_avg_dd_pct"] = -42.0
    m["yahoo"]["quotes"]["^NDX"]["drawdown_pct"] = -22.0
    res = evaluate_regime(m)
    assert res.ai_credit.tier in ("CONFIRMED STRESS", "SYSTEMIC CRISIS")
    assert res.btc.tier == "NORMAL"
    assert "INSULATED" in res.overall_diagnosis


def test_decoupled_btc_stress_credit_calm() -> None:
    m = _calm_fixture()
    m["defillama"]["chg_30d_pct"] = -3.2
    m["yahoo"]["miner_avg_dd_pct"] = -55.0
    m["mempool"]["drawdown_pct"] = -18.0
    res = evaluate_regime(m)
    assert res.ai_credit.tier == "NORMAL"
    assert res.btc.tier == "CONFIRMED STRESS"
    assert "CREDIT CALM" in res.overall_diagnosis


def test_credit_velocity_and_single_indicator_protection() -> None:
    m = _calm_fixture()
    m["fred"]["hy_oas"]["latest"] = 4.40
    m["fred"]["hy_oas"]["delta_14d"] = 0.80
    res = evaluate_regime(m)
    ind1 = next(i for i in res.indicators if i.id == 1)
    assert ind1.status == "RED"
    assert res.ai_credit.tier == "EARLY WARNING"  # single RED never confirms crisis!


def test_okx_to_deribit_perp_fallback() -> None:
    health = {"OKX": "ERROR", "DERIBIT": "ONLINE"}
    errs = {"OKX": "HTTP 403 geo-blocked"}
    deribit = {"perp_funding_8h_pct": 0.0052, "perp_oi_usd_b": 0.88}
    out = apply_okx_deribit_fallback({}, deribit, health, errs)
    assert out["is_fallback"] is True
    assert "Deribit" in out["source"]
    assert out["funding_8h_pct"] == 0.0052
    assert health["OKX"] == "FALLBACK"
    assert "OKX" not in errs


def test_timezone_utc_and_sgt_only() -> None:
    ts = format_timestamps(datetime(2026, 12, 30, 4, 20, 0, tzinfo=timezone.utc))
    assert ts["display_utc"] == "2026-12-30 04:20:00 UTC"
    assert ts["display_sgt"] == "2026-12-30 12:20:00 SGT (UTC+8)"
    assert "local" not in " ".join(ts.values()).lower()


def test_packet_neutrality_no_trade_directives() -> None:
    m = build_offline_fixture()
    res = evaluate_regime(m)
    env = {
        "pack_no": 7,
        "mode": "OFFLINE_FIXTURE",
        "timestamp_display_utc": m["fetched_display_utc"],
        "timestamp_sgt": m["fetched_sgt"],
        "feeds_health": m["feeds_health"],
        **res.to_dict(),
        "alerts": [],
    }
    md = render_packet_md(env)
    assert "UTC" in md and "SGT (UTC+8)" in md
    assert "Pack #7" in md
    # Ensure no imperative trade recommendation words
    assert not re.search(r"\b(BUY NOW|SELL NOW|STRONG BUY|STRONG SELL|TRIM NOW|SHORT BTC|LONG BTC)\b", md, re.I)


def test_alerts_transitions_and_deduplication(tmp_path: Path) -> None:
    st_p = tmp_path / "state.json"
    log_p = tmp_path / "alerts.jsonl"
    m1 = _calm_fixture()
    a1 = evaluate_regime(m1)
    assert any(a["type"] == "BASELINE_INITIALIZED" for a in evaluate_alerts(m1, a1, st_p, log_p))
    assert evaluate_alerts(m1, a1, st_p, log_p) == []

    m2 = copy.deepcopy(m1)
    m2["fred"]["hy_oas"].update({"latest": 5.3, "date": "2026-12-29", "delta_14d": 0.9})
    m2["yahoo"]["ai_infra_avg_dd_pct"] = -45.0
    a2 = evaluate_regime(m2)
    emitted = evaluate_alerts(m2, a2, st_p, log_p)
    assert any(a["type"] == "AI_TRACK_CHANGE" for a in emitted)
    assert any(a["type"] == "CREDIT_VELOCITY" for a in emitted)


def test_fastapi_endpoints_offline(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "manual_inputs.json").write_text("{}", encoding="utf-8")
    app = create_app(root_dir=tmp_path, offline=True)
    client = TestClient(app)

    assert client.get("/").status_code == 200
    assert client.get("/api/health").status_code == 200
    latest = client.get("/api/latest").json()
    assert latest["mode"] == "OFFLINE_FIXTURE"
    assert len(latest["indicators"]) == 11
    charts = client.get("/api/charts").json()
    assert len(charts["hy_oas"]) > 0
    pkt = client.get("/api/packet?format=md")
    assert pkt.status_code == 200 and "M4 — AI Bubble" in pkt.text

    # Manual override POST re-scores immediately
    post = client.post(
        "/api/manual",
        json={"etf_weekly_flows": {"enabled": True, "weekly_net_usd_m": [-600, -700, -500]}},
    )
    assert post.status_code == 200
    ind7 = next(i for i in post.json()["latest"]["indicators"] if i["id"] == 7)
    assert ind7["is_override"] is True and ind7["status"] == "RED"


def test_static_build_offline(tmp_path: Path) -> None:
    out_dir = tmp_path / "site"
    res = build_static_site(out_dir=out_dir, root_dir=tmp_path, offline=True)
    for rel in ("index.html", "styles.css", "app.js", ".nojekyll", "data/latest.json", "data/charts.json", "data/health.json", "data/packet.md", "data/validation.json"):
        assert (out_dir / rel).exists(), f"Missing {rel}"
    # Stateless Pages builds must not emit noisy BASELINE_INITIALIZED alerts
    assert all(a["type"] != "BASELINE_INITIALIZED" for a in res["envelope"]["alerts"])


def test_track1_caps_at_early_warning_when_credit_and_breadth_calm() -> None:
    m = build_offline_fixture()  # HY OAS 3.52% GREEN, NDX AMBER (contained), AI Infra proxy RED, Fed RED
    res = evaluate_regime(m)
    assert res.ai_credit.red_count == 2
    assert res.ai_credit.tier == "EARLY WARNING"
    assert res.btc.tier == "CONFIRMED STRESS"
    assert res.overall_diagnosis == "CRYPTO / MINER STRESS (US CREDIT CALM)"


def test_packet_table_pipe_escaping_and_red_evidence_priority() -> None:
    m = build_offline_fixture()
    res = evaluate_regime(m)
    # RED evidence (e.g. BTC Miners & Hashrate) must appear ahead of AMBER correlation
    btc_sup = res.btc.supporting_evidence
    miner_idx = next(i for i, s in enumerate(btc_sup) if "Miner" in s or "hashrate" in s.lower())
    corr_idx = next(i for i, s in enumerate(btc_sup) if "coupling" in s.lower())
    assert miner_idx < corr_idx

    env = {
        "pack_no": 5,
        "mode": "STATIC_SNAPSHOT",
        "timestamp_display_utc": m["fetched_display_utc"],
        "timestamp_sgt": m["fetched_sgt"],
        "feeds_health": m["feeds_health"],
        **res.to_dict(),
        "alerts": [],
    }
    md = render_packet_md(env)
    # Every indicator table row must have strictly 9 pipes (= 8 columns)
    data_rows = [ln for ln in md.splitlines() if re.match(r"^\|\s*\d+\s*\|", ln)]
    assert len(data_rows) == 11
    for row in data_rows:
        assert row.count("|") == 9, f"Broken Markdown columns ({row.count('|')} pipes): {row}"
    assert "Miner/hashrate distress" in md
