"""FastAPI local server for M4 — AI Bubble & Financial Contagion Risk Monitor."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from btc_m4_contagion.alerts import evaluate_alerts, read_recent_alerts
from btc_m4_contagion.engine import evaluate_regime
from btc_m4_contagion.feeds import fetch_all_market_data
from btc_m4_contagion.packet import render_packet_md
from btc_m4_contagion.time_utils import format_timestamps

DEFAULT_ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = Path(__file__).resolve().parent / "web"


class MonitorStore:
    def __init__(self, root_dir: Path, offline: bool = False) -> None:
        self.root_dir = root_dir
        self.offline = offline
        self.lock = threading.Lock()
        self.manual_path = root_dir / "config" / "manual_inputs.json"
        self.data_dir = root_dir / "data"
        self.state_path = self.data_dir / "state.json"
        self.alerts_path = self.data_dir / "alerts.jsonl"
        self.snapshots_path = self.data_dir / "snapshots.jsonl"
        self.validation_path = root_dir / "docs" / "validation_summary.json"
        self.pack_no = self._count_snapshots()
        self.market_data: Optional[Dict[str, Any]] = None
        self.latest_envelope: Optional[Dict[str, Any]] = None

    def _count_snapshots(self) -> int:
        if not self.snapshots_path.exists():
            return 0
        try:
            return sum(1 for ln in self.snapshots_path.read_text(encoding="utf-8").splitlines() if ln.strip())
        except Exception:
            return 0

    def load_manual(self) -> Dict[str, Any]:
        if not self.manual_path.exists():
            return {}
        try:
            data = json.loads(self.manual_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def save_manual(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        ts = format_timestamps()
        payload = dict(payload)
        payload["updated_utc"] = ts["iso_utc"]
        payload["updated_sgt"] = ts["display_sgt"]
        self.manual_path.parent.mkdir(parents=True, exist_ok=True)
        self.manual_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return payload

    def refresh(self, no_cache: bool = False, persist: bool = True) -> Dict[str, Any]:
        with self.lock:
            self.market_data = fetch_all_market_data(
                use_cache=not no_cache,
                root_dir=self.root_dir,
                offline=self.offline,
            )
            return self._score_locked(increment_pack=True, persist=persist and not self.offline)

    def rescore_current(self) -> Dict[str, Any]:
        with self.lock:
            if self.market_data is None:
                self.market_data = fetch_all_market_data(root_dir=self.root_dir, offline=self.offline)
            return self._score_locked(increment_pack=True, persist=False)

    def ensure_loaded(self) -> Dict[str, Any]:
        with self.lock:
            if self.latest_envelope is not None:
                return self.latest_envelope
            self.market_data = fetch_all_market_data(root_dir=self.root_dir, offline=self.offline)
            return self._score_locked(increment_pack=True, persist=not self.offline)

    def _score_locked(self, increment_pack: bool = True, persist: bool = True) -> Dict[str, Any]:
        assert self.market_data is not None
        manual = self.load_manual()
        assessment = evaluate_regime(self.market_data, manual)
        new_alerts = evaluate_alerts(
            self.market_data,
            assessment,
            state_path=self.state_path,
            alerts_log_path=self.alerts_path,
            persist=persist,
        )
        recent = read_recent_alerts(self.alerts_path, limit=20)
        combined_alerts = new_alerts + [a for a in recent if a not in new_alerts]
        combined_alerts = combined_alerts[:20]

        if increment_pack:
            self.pack_no += 1
        ts = format_timestamps()
        env = {
            "version": "1.0.0",
            "mode": "OFFLINE_FIXTURE" if self.offline else "LIVE_LOCAL",
            "pack_no": self.pack_no,
            "timestamp_utc": ts["iso_utc"],
            "timestamp_display_utc": ts["display_utc"],
            "timestamp_sgt": ts["display_sgt"],
            "feeds_health": self.market_data.get("feeds_health", {}),
            "feed_errors": self.market_data.get("feed_errors", {}),
            **assessment.to_dict(),
            "alerts": combined_alerts,
            "manual_inputs": manual,
        }
        self.latest_envelope = env
        if persist:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            with self.snapshots_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({k: v for k, v in env.items() if k != "manual_inputs"}, ensure_ascii=False) + "\n")
        return env

    def charts(self) -> Dict[str, Any]:
        with self.lock:
            if self.market_data is None:
                self.market_data = fetch_all_market_data(root_dir=self.root_dir, offline=self.offline)
            return self.market_data.get("charts", {})

    def health(self) -> Dict[str, Any]:
        env = self.ensure_loaded()
        ts = format_timestamps()
        return {
            "status": "OK" if "ERROR" not in (env.get("feeds_health") or {}).values() else "DEGRADED",
            "mode": env["mode"],
            "pack_no": env["pack_no"],
            "timestamp_utc": ts["iso_utc"],
            "timestamp_display_utc": ts["display_utc"],
            "timestamp_sgt": ts["display_sgt"],
            "data_timestamp_utc": env["timestamp_utc"],
            "data_timestamp_sgt": env["timestamp_sgt"],
            "feeds_health": env.get("feeds_health", {}),
            "feed_errors": env.get("feed_errors", {}),
            "snapshots_saved": self._count_snapshots(),
        }

    def validation(self) -> Dict[str, Any]:
        if self.validation_path.exists():
            try:
                return json.loads(self.validation_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"available": False, "episodes": [], "limitations": ["Run `python run.py --validate` to generate historical validation."]}


def create_app(root_dir: Optional[Path] = None, offline: bool = False) -> FastAPI:
    base = root_dir or DEFAULT_ROOT
    store = MonitorStore(root_dir=base, offline=offline)
    app = FastAPI(title="M4 — AI Bubble & Financial Contagion Risk Monitor", version="1.0.0")
    app.state.store = store

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html")

    @app.get("/api/latest")
    def api_latest() -> Dict[str, Any]:
        return store.ensure_loaded()

    @app.get("/api/charts")
    def api_charts() -> Dict[str, Any]:
        store.ensure_loaded()
        return store.charts()

    @app.get("/api/health")
    def api_health() -> Dict[str, Any]:
        return store.health()

    @app.get("/api/packet")
    def api_packet(format: str = Query("md", pattern="^(md|json)$")) -> Any:
        env = store.ensure_loaded()
        if format == "json":
            return {"pack_no": env["pack_no"], "timestamp_utc": env["timestamp_utc"], "timestamp_sgt": env["timestamp_sgt"], "packet_md": render_packet_md(env)}
        return PlainTextResponse(render_packet_md(env), media_type="text/markdown; charset=utf-8")

    @app.get("/api/manual")
    def api_get_manual() -> Dict[str, Any]:
        return store.load_manual()

    @app.post("/api/manual")
    def api_post_manual(payload: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="Payload must be a JSON object")
        saved = store.save_manual(payload)
        env = store.rescore_current()
        return {"saved": saved, "latest": env}

    @app.post("/api/refresh")
    def api_refresh(no_cache: bool = Query(False)) -> Dict[str, Any]:
        return store.refresh(no_cache=no_cache, persist=True)

    @app.get("/api/validation")
    def api_validation() -> Dict[str, Any]:
        return store.validation()

    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="static")
    return app
