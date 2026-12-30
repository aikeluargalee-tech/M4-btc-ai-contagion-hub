"""Strict UTC and SGT (UTC+8) timestamp formatting utilities."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Dict, Optional

UTC = timezone.utc
SGT = timezone(timedelta(hours=8))


def format_timestamps(dt: Optional[datetime] = None) -> Dict[str, str]:
    """Return explicit UTC and SGT (UTC+8) timestamp strings."""
    now_utc = (dt or datetime.now(UTC)).astimezone(UTC)
    now_sgt = now_utc.astimezone(SGT)
    return {
        "iso_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "display_utc": now_utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
        "display_sgt": now_sgt.strftime("%Y-%m-%d %H:%M:%S SGT (UTC+8)"),
        "short_sgt": now_sgt.strftime("%H:%M:%S SGT"),
        "short_utc": now_utc.strftime("%H:%M:%S UTC"),
    }
