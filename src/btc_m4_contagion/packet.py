"""Neutral copyable Markdown AI Data Packet renderer for M4 (UTC & SGT pinned)."""

from __future__ import annotations

from typing import Any, Dict, List


def _md_cell(text: Any) -> str:
    """Replace inner Markdown table pipes and newlines so columns never break."""
    val = "" if text is None else str(text)
    return val.replace("\n", " ").replace("|", "·").strip()


def render_packet_md(envelope: Dict[str, Any]) -> str:
    """Render a compact Markdown contagion context packet for M1 + M2 AI workflows."""
    ai = envelope["ai_credit"]
    btc = envelope["btc"]
    fh = envelope.get("feeds_health") or {}
    feeds_str = " | ".join(f"{k}:{v}" for k, v in sorted(fh.items()))

    lines: List[str] = [
        f"# M4 — AI Bubble & Financial Contagion Packet (Pack #{envelope.get('pack_no', 1)})",
        f"- **Mode:** `{envelope.get('mode', 'LIVE_LOCAL')}`",
        f"- **Time (UTC):** `{envelope['timestamp_display_utc']}`",
        f"- **Time (SGT / UTC+8):** `{envelope['timestamp_sgt']}`",
        f"- **Feeds:** `{feeds_str}`",
        "",
        "## Two-Track Classification",
        f"- **Track 1 — AI & Credit Contagion:** **`{ai['tier']}`** (`{ai['red_count']}R / {ai['amber_count']}A / {ai['green_count']}G`, conf `{ai['confidence']}`)",
        f"- **Track 2 — Bitcoin Contagion:** **`{btc['tier']}`** (`{btc['red_count']}R / {btc['amber_count']}A / {btc['green_count']}G`, conf `{btc['confidence']}`)",
        f"- **Overall Matrix Diagnosis:** `{envelope['overall_diagnosis']}`",
        f"- **Phase 2 Decoupling Overlay:** `{'ACTIVE' if envelope.get('phase2_decoupling') else 'INACTIVE'}` — {envelope.get('phase2_note', '')}",
        "",
        "## 11-Indicator Snapshot",
        "| # | Track | Priority | Indicator | Reading | Velocity / Context | Status | Source |",
        "|---:|---|:---:|---|---|---|:---:|---|",
    ]

    for ind in envelope.get("indicators", []):
        lines.append(
            f"| {ind['id']} | {_md_cell(ind['track'])} | {_md_cell(ind['priority'])} | {_md_cell(ind['name'])} | "
            f"{_md_cell(ind['reading'])} | {_md_cell(ind['velocity_note'])} | **{_md_cell(ind['status'])}** | "
            f"{_md_cell(ind['freshness'])} / {_md_cell(ind['source'])} |"
        )

    lines.extend(["", "## Evidence Balance (AI & Credit)"])
    for s in ai.get("supporting_evidence", [])[:5]:
        lines.append(f"- (+) {s}")
    for c in ai.get("contradictory_evidence", [])[:3]:
        lines.append(f"- (-) {c}")

    lines.extend(["", "## Evidence Balance (Bitcoin Contagion)"])
    for s in btc.get("supporting_evidence", [])[:5]:
        lines.append(f"- (+) {s}")
    for c in btc.get("contradictory_evidence", [])[:3]:
        lines.append(f"- (-) {c}")

    missing = list(dict.fromkeys(ai.get("missing_or_delayed", []) + btc.get("missing_or_delayed", [])))
    if missing:
        lines.extend(["", "## Missing / Delayed / Proxy Disclosures"])
        for m in missing:
            lines.append(f"- {m}")

    alerts = envelope.get("alerts") or []
    if alerts:
        lines.extend(["", "## Recent Alerts"])
        for a in alerts[:5]:
            lines.append(f"- `[{a['severity']}]` **{a['type']}** (`{a['timestamp_sgt']}`): {a['message']}")

    lines.extend(
        [
            "",
            "> Neutral telemetry packet — risk-monitoring context only, no trade directives.",
        ]
    )
    return "\n".join(lines) + "\n"
