"""Static GitHub Pages snapshot builder for M4 AI Bubble & Financial Contagion Monitor."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict

from btc_m4_contagion.alerts import evaluate_alerts
from btc_m4_contagion.engine import evaluate_regime
from btc_m4_contagion.feeds import fetch_all_market_data
from btc_m4_contagion.packet import render_packet_md
from btc_m4_contagion.time_utils import format_timestamps

DEFAULT_ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = Path(__file__).resolve().parent / "web"


def _load_manual(root_dir: Path) -> Dict[str, Any]:
    path = root_dir / "config" / "manual_inputs.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def build_static_site(
    out_dir: Path,
    root_dir: Path = DEFAULT_ROOT,
    offline: bool = False,
    no_cache: bool = False,
) -> Dict[str, Any]:
    data_dir = out_dir / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)

    env_run = os.getenv("GITHUB_RUN_NUMBER", "").strip()
    pack_no = int(env_run) if env_run.isdigit() else 1

    manual = _load_manual(root_dir)
    market_data = fetch_all_market_data(
        use_cache=not no_cache,
        root_dir=root_dir,
        offline=offline,
    )
    assessment = evaluate_regime(market_data, manual)

    with tempfile.TemporaryDirectory() as td:
        raw_alerts = evaluate_alerts(
            market_data,
            assessment,
            state_path=Path(td) / "state.json",
            alerts_log_path=Path(td) / "alerts.jsonl",
            persist=False,
        )
    # Stateless Pages builds run on a fresh runner each time, so omit BASELINE_INITIALIZED noise
    alerts = [a for a in raw_alerts if a.get("type") != "BASELINE_INITIALIZED"]

    ts = format_timestamps()
    envelope = {
        "version": "1.0.0",
        "mode": "OFFLINE_FIXTURE" if offline else "STATIC_SNAPSHOT",
        "pack_no": pack_no,
        "timestamp_utc": ts["iso_utc"],
        "timestamp_display_utc": ts["display_utc"],
        "timestamp_sgt": ts["display_sgt"],
        "feeds_health": market_data.get("feeds_health", {}),
        "feed_errors": market_data.get("feed_errors", {}),
        **assessment.to_dict(),
        "alerts": alerts,
        "manual_inputs": manual,
    }
    health = {
        "status": "OK" if "ERROR" not in (envelope.get("feeds_health") or {}).values() else "DEGRADED",
        "mode": envelope["mode"],
        "pack_no": pack_no,
        "timestamp_utc": ts["iso_utc"],
        "timestamp_display_utc": ts["display_utc"],
        "timestamp_sgt": ts["display_sgt"],
        "data_timestamp_utc": market_data["fetched_utc"],
        "data_timestamp_sgt": market_data["fetched_sgt"],
        "feeds_health": envelope["feeds_health"],
        "feed_errors": envelope["feed_errors"],
    }

    (data_dir / "latest.json").write_text(json.dumps(envelope, indent=2, ensure_ascii=False), encoding="utf-8")
    (data_dir / "charts.json").write_text(json.dumps(market_data.get("charts", {}), indent=2), encoding="utf-8")
    (data_dir / "health.json").write_text(json.dumps(health, indent=2, ensure_ascii=False), encoding="utf-8")
    (data_dir / "packet.md").write_text(render_packet_md(envelope), encoding="utf-8")

    # Include historical validation summary if available
    val_src = root_dir / "docs" / "validation_summary.json"
    if val_src.exists():
        shutil.copy2(val_src, data_dir / "validation.json")
    else:
        (data_dir / "validation.json").write_text(
            json.dumps({"available": False, "episodes": [], "limitations": ["Run python run.py --validate to populate historical validation."]}, indent=2),
            encoding="utf-8",
        )

    # Copy static web assets
    for fname in ("index.html", "styles.css", "app.js"):
        shutil.copy2(WEB_DIR / fname, out_dir / fname)
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    return {"envelope": envelope, "health": health}


def main() -> int:
    parser = argparse.ArgumentParser(description="Build static GitHub Pages site for M4")
    parser.add_argument("--out-dir", type=str, default="site")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--no-cache", action="store_true")
    args = parser.parse_args()

    res = build_static_site(Path(args.out_dir), offline=args.offline, no_cache=args.no_cache)
    env = res["envelope"]
    print(
        f"Static site built -> {args.out_dir} | Pack #{env['pack_no']} | "
        f"AI/Credit={env['ai_credit']['tier']} | BTC={env['btc']['tier']} | "
        f"Feeds={env['feeds_health']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
