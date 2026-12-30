"""Rich terminal HUD runner for M4 CLI mode (--cli --once / --watch / --json)."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from rich import box
from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table

from btc_m4_contagion.alerts import evaluate_alerts
from btc_m4_contagion.engine import ContagionAssessment, TrackAssessment, evaluate_regime
from btc_m4_contagion.feeds import fetch_all_market_data
from btc_m4_contagion.time_utils import format_timestamps

DEFAULT_ROOT = Path(__file__).resolve().parents[2]


def _load_manual(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _status_badge(status: str) -> str:
    if status == "GREEN":
        return "[bold black on green] GREEN [/bold black on green]"
    if status == "AMBER":
        return "[bold black on yellow] AMBER [/bold black on yellow]"
    if status == "RED":
        return "[bold white on red]  RED  [/bold white on red]"
    return "[dim]  N/A  [/dim]"


def _tier_badge(tier: str) -> str:
    if tier == "NORMAL":
        return "[bold black on green] NORMAL [/bold black on green]"
    if tier == "EARLY WARNING":
        return "[bold black on yellow] EARLY WARNING [/bold black on yellow]"
    return f"[bold white on red] {tier} [/bold white on red]"


def _feed_pills(feeds_health: Dict[str, str]) -> str:
    order = ["FRED", "YAHOO", "DEFILLAMA", "OKX", "DERIBIT", "MEMPOOL"]
    pills = []
    for name in order:
        st = feeds_health.get(name, "OFF")
        if st == "ONLINE":
            pills.append(f"[green]{name} ●[/green]")
        elif st in ("PARTIAL", "STALE", "FALLBACK"):
            pills.append(f"[yellow]{name} ◐[/yellow]")
        else:
            pills.append(f"[red]{name} ○[/red]")
    return "  ".join(pills)


def _ev_panel(track: TrackAssessment, title: str, border: str) -> Panel:
    lines = [
        f"Tier: {_tier_badge(track.tier)} | Conf: [bold]{track.confidence}[/bold] | "
        f"[red]{track.red_count}R[/red] / [yellow]{track.amber_count}A[/yellow] / [green]{track.green_count}G[/green]",
        "[bold white]Supporting:[/bold white]",
    ]
    for s in track.supporting_evidence[:3]:
        lines.append(f"  [yellow]•[/yellow] {s}")
    lines.append("[bold white]Contradictory / Offset:[/bold white]")
    for c in track.contradictory_evidence[:2]:
        lines.append(f"  [green]•[/green] {c}")
    return Panel("\n".join(lines), title=title, box=box.ROUNDED, border_style=border, padding=(0, 1))


def build_hud(
    market_data: Dict[str, Any],
    assessment: ContagionAssessment,
    alerts: Optional[List[Dict[str, Any]]] = None,
    next_refresh_s: Optional[int] = None,
) -> Group:
    ts = format_timestamps()
    hdr = Table.grid(expand=True, padding=(0, 1))
    hdr.add_column(ratio=5, justify="left")
    hdr.add_column(ratio=5, justify="center")
    hdr.add_column(ratio=5, justify="right")
    refresh_txt = f"Next refresh: {next_refresh_s}s | {ts['short_sgt']}" if next_refresh_s is not None else "Mode: --cli --once"
    hdr.add_row(
        f"[bold white]M4 — AI CONTAGION MONITOR v1.0[/bold white]\n[cyan]{market_data['fetched_display_utc']}[/cyan]\n[magenta]{market_data['fetched_sgt']}[/magenta]",
        f"AI/Credit: {_tier_badge(assessment.ai_credit.tier)}   BTC: {_tier_badge(assessment.btc.tier)}\n[bold white]{assessment.overall_diagnosis}[/bold white]",
        f"{_feed_pills(market_data.get('feeds_health', {}))}\n[dim]{refresh_txt}[/dim]",
    )
    banner = Panel(hdr, box=box.ROUNDED, border_style="cyan", padding=(0, 1))

    tbl = Table(box=box.SIMPLE_HEAVY, expand=True, show_header=True, header_style="bold white", padding=(0, 1))
    tbl.add_column("#", width=2, justify="right", style="dim")
    tbl.add_column("Track", width=8, no_wrap=True)
    tbl.add_column("Prio", width=5, justify="center")
    tbl.add_column("Indicator", width=31, no_wrap=True)
    tbl.add_column("Live Reading", ratio=3)
    tbl.add_column("Velocity / Context", ratio=3)
    tbl.add_column("Status", width=9, justify="center")
    tbl.add_column("Freshness / Source", ratio=2, style="dim")
    for idx, ind in enumerate(assessment.indicators):
        if idx == 5:
            tbl.add_section()
        tbl.add_row(
            str(ind.id),
            "[cyan]AI/CRED[/cyan]" if ind.track == "AI_CREDIT" else "[magenta]BTC[/magenta]",
            ind.priority[:4],
            ind.name,
            ind.reading,
            ind.velocity_note,
            _status_badge(ind.status),
            f"{ind.freshness} | {ind.source}",
        )
    matrix = Panel(tbl, title="[bold green]1. Two-Track Contagion Matrix — 11 Indicators[/bold green]", box=box.ROUNDED, border_style="green", padding=(0, 1))

    ev_grid = Table.grid(expand=True, padding=(0, 1))
    ev_grid.add_column(ratio=1)
    ev_grid.add_column(ratio=1)
    ev_grid.add_row(
        _ev_panel(assessment.ai_credit, "[bold cyan]2A. AI & Credit Audit[/bold cyan]", "cyan"),
        _ev_panel(assessment.btc, "[bold magenta]2B. Bitcoin Contagion Audit[/bold magenta]", "magenta"),
    )

    bl = assessment.bottom_line
    border = {"GREEN": "green", "YELLOW": "yellow", "RED": "red"}.get(assessment.overall_traffic_light, "yellow")
    bl_panel = Panel(
        f"[bold white]What's Happening :[/bold white] {bl['whats_happening']}\n"
        f"[bold white]Evidence Balance :[/bold white] {bl['why_risk_check']}\n"
        f"[bold white]Monitoring Stance:[/bold white] {bl['next_move']}",
        title="[bold yellow]3. Executive Bottom Line (No Auto Buy/Sell)[/bold yellow]",
        box=box.ROUNDED,
        border_style=border,
        padding=(0, 1),
    )
    return Group(banner, matrix, ev_grid, bl_panel)


def run_cli(
    watch: bool = False,
    interval: int = 300,
    as_json: bool = False,
    no_cache: bool = False,
    offline: bool = False,
    save_snapshot: bool = True,
    root_dir: Optional[Path] = None,
) -> int:
    base = root_dir or DEFAULT_ROOT
    manual = _load_manual(base / "config" / "manual_inputs.json")
    state_p = base / "data" / "state.json"
    alerts_p = base / "data" / "alerts.jsonl"

    market_data = fetch_all_market_data(use_cache=not no_cache, root_dir=base, offline=offline)
    assessment = evaluate_regime(market_data, manual)
    alerts = evaluate_alerts(market_data, assessment, state_p, alerts_p, persist=save_snapshot)

    if not watch:
        if as_json:
            ts = format_timestamps()
            payload = {
                "version": "1.0.0",
                "mode": "OFFLINE_FIXTURE" if offline else "CLI_ONCE",
                "timestamp_utc": ts["iso_utc"],
                "timestamp_display_utc": ts["display_utc"],
                "timestamp_sgt": ts["display_sgt"],
                "feeds_health": market_data.get("feeds_health", {}),
                "feed_errors": market_data.get("feed_errors", {}),
                **assessment.to_dict(),
                "alerts": alerts,
            }
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            Console(width=155, force_terminal=False).print(build_hud(market_data, assessment, alerts=alerts))
        return 0

    console = Console()
    last_fetch = time.monotonic()
    interval = max(30, interval)
    try:
        with Live(build_hud(market_data, assessment, alerts=alerts, next_refresh_s=interval), console=console, refresh_per_second=1.0, screen=False) as live:
            while True:
                elapsed = time.monotonic() - last_fetch
                remaining = int(max(0.0, interval - elapsed))
                if elapsed >= interval:
                    manual = _load_manual(base / "config" / "manual_inputs.json")
                    market_data = fetch_all_market_data(use_cache=not no_cache, root_dir=base, offline=offline)
                    assessment = evaluate_regime(market_data, manual)
                    alerts = evaluate_alerts(market_data, assessment, state_p, alerts_p, persist=save_snapshot)
                    last_fetch = time.monotonic()
                    remaining = interval
                live.update(build_hud(market_data, assessment, alerts=alerts, next_refresh_s=remaining))
                time.sleep(1.0)
    except KeyboardInterrupt:
        console.print("\n[dim]M4 CLI monitor stopped cleanly.[/dim]")
    return 0
