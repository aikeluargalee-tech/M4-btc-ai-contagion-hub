"""Live & historical data pipeline for M4 — AI Bubble & Financial Contagion Risk Monitor.

Cross-platform resilient transport:
  - Uses curl / curl.exe when available for FRED CSVs (avoids Python Akamai TLS hangs)
    with fallback to requests.get and a 6-hour disk cache.
  - Automatically falls back from OKX to Deribit BTC-PERPETUAL if OKX is geo-blocked
    (e.g., on US GitHub Actions runners), clearly disclosing the active source.
  - Produces a 120-day `charts` payload for pure-SVG trend charts in the web terminal.
  - Never scrapes Cloudflare-gated sites (e.g., farside.co.uk).
All timestamps are strictly pinned to UTC and SGT (UTC+8).
"""

from __future__ import annotations

import concurrent.futures
import csv
import io
import json
import math
import re
import shutil
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

from btc_m4_contagion.time_utils import UTC, format_timestamps

DEFAULT_ROOT = Path(__file__).resolve().parents[2]
FRED_CACHE_TTL_S = 6 * 3600

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/csv,*/*",
}

YAHOO_SYMBOLS = [
    "^NDX",
    "QQQ",
    "QQQE",
    "RSP",
    "SOXX",
    "BTC-USD",
    "DX-Y.NYB",
    "IBIT",
    "FBTC",
    "MSTR",
    "NVDA",
    "CRWV",
    "ORCL",
    "NBIS",
    "IREN",
    "CORZ",
    "MARA",
    "CLSK",
    "RIOT",
]

AI_INFRA_TICKERS = ["NVDA", "CRWV", "ORCL", "NBIS"]
MINER_TICKERS = ["IREN", "CORZ", "MARA", "CLSK", "RIOT"]

FRED_SPECS = [
    ("BAMLH0A0HYM2", "2025-01-01"),
    ("DFF", "2025-01-01"),
    ("PCEPILFE", "2024-01-01"),
    ("CPIAUCSL", "2024-01-01"),
    ("UNRATE", "2024-01-01"),
    ("WALCL", "2024-01-01"),
    ("T10Y2Y", "2025-01-01"),
]

MONTH_MAP = {
    "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
    "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
}


def _make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(HEADERS)
    return session


def _parse_fred_csv_text(text: str) -> List[Tuple[str, float]]:
    rows: List[Tuple[str, float]] = []
    reader = csv.reader(io.StringIO(text))
    next(reader, None)
    for line in reader:
        if len(line) < 2:
            continue
        dt_str, val_str = line[0].strip(), line[1].strip()
        if not dt_str or val_str in ("", "."):
            continue
        try:
            rows.append((dt_str, float(val_str)))
        except ValueError:
            continue
    return rows


def fetch_fred_history(
    series_id: str,
    cosd: str = "2018-01-01",
    timeout: float = 15.0,
) -> List[Tuple[str, float]]:
    """Fetch a FRED CSV series using cross-platform curl first, falling back to requests."""
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}&cosd={cosd}"
    last_err: Optional[str] = None
    curl_bin = shutil.which("curl.exe") or shutil.which("curl")

    if curl_bin:
        try:
            proc = subprocess.run(
                [curl_bin, "-sS", "--fail", "--max-time", str(max(5, int(timeout))), url],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout + 4.0,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                rows = _parse_fred_csv_text(proc.stdout)
                if rows:
                    return rows
                last_err = f"curl returned empty CSV for {series_id}"
            else:
                last_err = f"curl rc={proc.returncode}: {proc.stderr.strip()[:120]}"
        except Exception as exc:
            last_err = f"curl error: {exc}"

    try:
        resp = requests.get(
            url,
            headers={"User-Agent": HEADERS["User-Agent"]},
            timeout=timeout,
        )
        resp.raise_for_status()
        rows = _parse_fred_csv_text(resp.text)
        if rows:
            return rows
        raise ValueError(f"requests returned empty CSV for {series_id}")
    except Exception as exc:
        raise RuntimeError(f"{series_id} failed ({last_err}; requests: {exc})") from exc


def _cache_file(root_dir: Optional[Path]) -> Path:
    base = root_dir or DEFAULT_ROOT
    return base / "data" / "cache" / "fred_cache.json"


def _load_fred_cache(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _save_fred_cache(path: Path, series_data: Dict[str, List[Tuple[str, float]]]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        ts = format_timestamps()
        payload = {
            "cached_epoch": time.time(),
            "cached_utc": ts["iso_utc"],
            "cached_sgt": ts["display_sgt"],
            "series": series_data,
        }
        path.write_text(json.dumps(payload), encoding="utf-8")
    except Exception:
        pass


def _value_on_or_before(rows: List[Tuple[str, float]], target_date: Any) -> Optional[Tuple[str, float]]:
    target_str = target_date.isoformat()
    candidate: Optional[Tuple[str, float]] = None
    for dt_str, val in rows:
        if dt_str <= target_str:
            candidate = (dt_str, val)
        else:
            break
    return candidate


def _summarize_fred_series(
    series_data: Dict[str, List[Tuple[str, float]]],
    is_stale_cache: bool = False,
    from_cache: bool = False,
    cached_utc: Optional[str] = None,
    errors: Optional[List[str]] = None,
) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "from_cache": from_cache,
        "is_stale_cache": is_stale_cache,
        "cached_utc": cached_utc,
        "_errors": errors or [],
    }

    hy = series_data.get("BAMLH0A0HYM2", [])
    if hy:
        last_dt_str, last_val = hy[-1]
        last_dt = datetime.strptime(last_dt_str, "%Y-%m-%d").date()
        ref_14d = _value_on_or_before(hy, last_dt - timedelta(days=14))
        ref_30d = _value_on_or_before(hy, last_dt - timedelta(days=30))
        ref_10td = hy[-11] if len(hy) >= 11 else hy[0]
        recent = hy[-20:] if len(hy) >= 20 else hy
        peak_dt, peak_val = max(recent, key=lambda x: x[1])
        out["hy_oas"] = {
            "latest": last_val,
            "date": last_dt_str,
            "delta_10td": last_val - ref_10td[1],
            "ref_10td_date": ref_10td[0],
            "ref_10td_val": ref_10td[1],
            "delta_14d": (last_val - ref_14d[1]) if ref_14d else None,
            "ref_14d_date": ref_14d[0] if ref_14d else None,
            "ref_14d_val": ref_14d[1] if ref_14d else None,
            "delta_30d": (last_val - ref_30d[1]) if ref_30d else None,
            "peak_20td": peak_val,
            "peak_20td_date": peak_dt,
            "tightening_from_peak_20td": last_val - peak_val,
        }
        out["_hy_chart"] = [{"d": d, "v": round(v, 3)} for d, v in hy[-120:]]

    dff = series_data.get("DFF", [])
    if dff:
        last_dt_str, last_val = dff[-1]
        last_dt = datetime.strptime(last_dt_str, "%Y-%m-%d").date()
        ref_90d = _value_on_or_before(dff, last_dt - timedelta(days=90))
        ref_180d = _value_on_or_before(dff, last_dt - timedelta(days=180))
        out["dff"] = {
            "latest": last_val,
            "date": last_dt_str,
            "delta_90d": (last_val - ref_90d[1]) if ref_90d else 0.0,
            "delta_180d": (last_val - ref_180d[1]) if ref_180d else 0.0,
            "ref_180d_date": ref_180d[0] if ref_180d else None,
            "ref_180d_val": ref_180d[1] if ref_180d else None,
        }

    for key, sid in [("core_pce", "PCEPILFE"), ("cpi", "CPIAUCSL")]:
        rows = series_data.get(sid, [])
        if len(rows) >= 13:
            last_dt_str, last_val = rows[-1]
            _, prev_12m = rows[-13]
            yoy_pct = (last_val / prev_12m - 1.0) * 100.0
            pace_3m = None
            if len(rows) >= 4:
                _, prev_3m = rows[-4]
                pace_3m = ((last_val / prev_3m) ** 4 - 1.0) * 100.0
            out[key] = {
                "date": last_dt_str,
                "index": last_val,
                "yoy_pct": yoy_pct,
                "pace_3m_ann_pct": pace_3m,
            }

    unrate = series_data.get("UNRATE", [])
    if unrate:
        last_dt_str, last_val = unrate[-1]
        last_3 = [v for _, v in unrate[-3:]]
        last_12 = [v for _, v in unrate[-12:]]
        avg_3m = sum(last_3) / len(last_3)
        min_12m = min(last_12)
        out["unrate"] = {
            "date": last_dt_str,
            "latest": last_val,
            "avg_3m": avg_3m,
            "min_12m": min_12m,
            "sahm_rise_pp": avg_3m - min_12m,
        }

    walcl = series_data.get("WALCL", [])
    if walcl:
        last_dt_str, last_val = walcl[-1]
        last_dt = datetime.strptime(last_dt_str, "%Y-%m-%d").date()
        ref_90d = _value_on_or_before(walcl, last_dt - timedelta(days=90))
        chg_90d_pct = ((last_val / ref_90d[1] - 1.0) * 100.0) if (ref_90d and ref_90d[1] > 0) else 0.0
        out["walcl"] = {
            "date": last_dt_str,
            "latest_usd_t": last_val / 1e6,
            "chg_90d_pct": chg_90d_pct,
        }

    t10y2y = series_data.get("T10Y2Y", [])
    if t10y2y:
        last_dt_str, last_val = t10y2y[-1]
        last_dt = datetime.strptime(last_dt_str, "%Y-%m-%d").date()
        ref_30d = _value_on_or_before(t10y2y, last_dt - timedelta(days=30))
        out["t10y2y"] = {
            "date": last_dt_str,
            "latest": last_val,
            "delta_30d": (last_val - ref_30d[1]) if ref_30d else None,
        }

    return out


def _fetch_fred_bundle(
    timeout: float = 15.0,
    use_cache: bool = True,
    root_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    cpath = _cache_file(root_dir)
    cache = _load_fred_cache(cpath)
    if use_cache and cache:
        age_s = time.time() - float(cache.get("cached_epoch", 0))
        raw_series = cache.get("series") or {}
        if age_s < FRED_CACHE_TTL_S and len(raw_series) >= len(FRED_SPECS):
            typed_series = {k: [(r[0], float(r[1])) for r in v] for k, v in raw_series.items()}
            return _summarize_fred_series(
                typed_series,
                is_stale_cache=False,
                from_cache=True,
                cached_utc=cache.get("cached_utc"),
                errors=[],
            )

    series_data: Dict[str, List[Tuple[str, float]]] = {}
    errors: List[str] = []
    for sid, cosd in FRED_SPECS:
        try:
            series_data[sid] = fetch_fred_history(sid, cosd=cosd, timeout=timeout)
        except Exception as exc:
            errors.append(str(exc))

    if len(series_data) == len(FRED_SPECS):
        _save_fred_cache(cpath, series_data)
        return _summarize_fred_series(series_data, errors=[])

    if cache and isinstance(cache.get("series"), dict):
        cached_series = cache["series"]
        used_stale = False
        for sid, _ in FRED_SPECS:
            if sid not in series_data and sid in cached_series:
                series_data[sid] = [(r[0], float(r[1])) for r in cached_series[sid]]
                used_stale = True
        if series_data:
            return _summarize_fred_series(
                series_data,
                is_stale_cache=used_stale,
                from_cache=used_stale,
                cached_utc=cache.get("cached_utc"),
                errors=errors,
            )

    return _summarize_fred_series(series_data, errors=errors)


def fetch_yahoo_history(
    symbol: str,
    range_str: str = "1y",
    interval: str = "1d",
    timeout: float = 12.0,
) -> Tuple[Dict[str, Any], List[Tuple[str, float, float, float]]]:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range={range_str}&interval={interval}"
    resp = _make_session().get(url, timeout=timeout)
    resp.raise_for_status()
    payload = resp.json()
    result = payload["chart"]["result"][0]
    meta = result.get("meta", {})
    timestamps = result.get("timestamp") or []
    quote = (result.get("indicators", {}).get("quote") or [{}])[0]
    closes = quote.get("close") or []
    highs = quote.get("high") or []
    volumes = quote.get("volume") or []

    dedup: Dict[str, Tuple[str, float, float, float]] = {}
    for idx, ts in enumerate(timestamps):
        c = closes[idx] if idx < len(closes) else None
        if c is None or not math.isfinite(c) or c <= 0:
            continue
        h = highs[idx] if idx < len(highs) and highs[idx] is not None else c
        v = volumes[idx] if idx < len(volumes) and volumes[idx] is not None else 0.0
        dt_str = datetime.fromtimestamp(ts, tz=UTC).strftime("%Y-%m-%d")
        dedup[dt_str] = (dt_str, float(c), float(h), float(v))

    daily = [dedup[k] for k in sorted(dedup.keys())]
    if not daily:
        raise ValueError(f"No valid bars returned for {symbol}")
    return meta, daily


def _bar_return_pct(daily: List[Tuple[str, float, float, float]], lookback: int, latest_close: float) -> float:
    if len(daily) <= 1:
        return 0.0
    idx = max(0, len(daily) - 1 - lookback)
    base = daily[idx][1]
    return (latest_close / base - 1.0) * 100.0 if base > 0 else 0.0


def _fetch_yahoo_symbol(symbol: str, timeout: float = 12.0) -> Dict[str, Any]:
    meta, daily = fetch_yahoo_history(symbol, range_str="1y", interval="1d", timeout=timeout)
    latest_date, latest_close, _, _ = daily[-1]
    reg_price = meta.get("regularMarketPrice")
    if isinstance(reg_price, (int, float)) and reg_price > 0:
        latest_close = float(reg_price)

    high_52w = max(max(r[2], r[1]) for r in daily)
    meta_high = meta.get("fiftyTwoWeekHigh")
    if isinstance(meta_high, (int, float)) and meta_high > high_52w:
        high_52w = float(meta_high)

    drawdown_pct = (latest_close / high_52w - 1.0) * 100.0 if high_52w > 0 else 0.0
    ret_7d = _bar_return_pct(daily, 5 if symbol != "BTC-USD" else 7, latest_close)
    ret_20d = _bar_return_pct(daily, 20, latest_close)
    ret_30d = _bar_return_pct(daily, 22 if symbol != "BTC-USD" else 30, latest_close)

    up_vol = 0.0
    down_vol = 0.0
    start_idx = max(1, len(daily) - 20)
    for i in range(start_idx, len(daily)):
        if daily[i][1] >= daily[i - 1][1]:
            up_vol += daily[i][3]
        else:
            down_vol += daily[i][3]
    up_down_vol_ratio = (up_vol / down_vol) if down_vol > 0 else (2.0 if up_vol > 0 else 1.0)

    return {
        "symbol": symbol,
        "date": latest_date,
        "price": latest_close,
        "high_52w": high_52w,
        "drawdown_pct": drawdown_pct,
        "ret_7d_pct": ret_7d,
        "ret_20d_pct": ret_20d,
        "ret_30d_pct": ret_30d,
        "up_down_vol_ratio_20d": up_down_vol_ratio,
        "series": {r[0]: r[1] for r in daily},
    }


def _rolling_log_return_corr(
    series_a: Dict[str, float],
    series_b: Dict[str, float],
    window: int = 30,
) -> Optional[float]:
    common_dates = sorted(set(series_a.keys()) & set(series_b.keys()))
    if len(common_dates) < window + 1:
        return None
    dates = common_dates[-(window + 1) :]
    return _pearson_from_dates(series_a, series_b, dates)


def _pearson_from_dates(sa: Dict[str, float], sb: Dict[str, float], dates: List[str]) -> Optional[float]:
    ra: List[float] = []
    rb: List[float] = []
    for i in range(1, len(dates)):
        pa0, pa1 = sa[dates[i - 1]], sa[dates[i]]
        pb0, pb1 = sb[dates[i - 1]], sb[dates[i]]
        if pa0 > 0 and pa1 > 0 and pb0 > 0 and pb1 > 0:
            ra.append(math.log(pa1 / pa0))
            rb.append(math.log(pb1 / pb0))
    if len(ra) < 10:
        return None
    n = len(ra)
    ma = sum(ra) / n
    mb = sum(rb) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = sum((x - ma) ** 2 for x in ra)
    vb = sum((y - mb) ** 2 for y in rb)
    if va <= 0 or vb <= 0:
        return None
    return cov / math.sqrt(va * vb)


def _dd_series(series: Dict[str, float], tail_days: int = 120) -> List[Dict[str, Any]]:
    dates = sorted(series.keys())
    if not dates:
        return []
    peak = 0.0
    out: List[Dict[str, Any]] = []
    for d in dates:
        p = series[d]
        if p > peak:
            peak = p
        dd = ((p / peak - 1.0) * 100.0) if peak > 0 else 0.0
        out.append({"d": d, "v": round(dd, 2)})
    return out[-tail_days:]


def _corr_chart_series(
    sa: Dict[str, float],
    sb: Dict[str, float],
    window: int = 30,
    tail_days: int = 120,
) -> List[Dict[str, Any]]:
    common = sorted(set(sa.keys()) & set(sb.keys()))
    if len(common) < window + 1:
        return []
    start = max(window, len(common) - tail_days)
    out: List[Dict[str, Any]] = []
    for idx in range(start, len(common)):
        slice_dates = common[idx - window : idx + 1]
        c = _pearson_from_dates(sa, sb, slice_dates)
        if c is not None:
            out.append({"d": common[idx], "v": round(c, 3)})
    return out


def _fetch_yahoo_bundle(timeout: float = 12.0) -> Dict[str, Any]:
    quotes: Dict[str, Dict[str, Any]] = {}
    errors: List[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(_fetch_yahoo_symbol, sym, timeout): sym for sym in YAHOO_SYMBOLS}
        for fut in concurrent.futures.as_completed(futs):
            sym = futs[fut]
            try:
                quotes[sym] = fut.result()
            except Exception as exc:
                errors.append(f"{sym}: {exc}")

    corr_qqq = None
    corr_soxx = None
    corr_series: List[Dict[str, Any]] = []
    if "BTC-USD" in quotes and "QQQ" in quotes:
        corr_qqq = _rolling_log_return_corr(quotes["BTC-USD"]["series"], quotes["QQQ"]["series"], window=30)
        corr_series = _corr_chart_series(quotes["BTC-USD"]["series"], quotes["QQQ"]["series"], window=30, tail_days=120)
    if "BTC-USD" in quotes and "SOXX" in quotes:
        corr_soxx = _rolling_log_return_corr(quotes["BTC-USD"]["series"], quotes["SOXX"]["series"], window=30)

    # Build chart arrays before stripping raw series
    btc_chart = []
    if "BTC-USD" in quotes:
        bs = quotes["BTC-USD"]["series"]
        btc_chart = [{"d": d, "v": round(bs[d], 2)} for d in sorted(bs.keys())[-120:]]

    charts_sub = {
        "ndx_dd": _dd_series(quotes["^NDX"]["series"], 120) if "^NDX" in quotes else [],
        "qqqe_dd": _dd_series(quotes["QQQE"]["series"], 120) if "QQQE" in quotes else [],
        "rsp_dd": _dd_series(quotes["RSP"]["series"], 120) if "RSP" in quotes else [],
        "btc_price": btc_chart,
        "btc_qqq_corr": corr_series,
    }

    compact_quotes = {
        sym: {k: v for k, v in data.items() if k != "series"}
        for sym, data in quotes.items()
    }

    ai_dds = [compact_quotes[s]["drawdown_pct"] for s in AI_INFRA_TICKERS if s in compact_quotes]
    ai_20ds = [compact_quotes[s]["ret_20d_pct"] for s in AI_INFRA_TICKERS if s in compact_quotes]
    miner_dds = [compact_quotes[s]["drawdown_pct"] for s in MINER_TICKERS if s in compact_quotes]

    ndx = compact_quotes.get("^NDX")
    qqqe = compact_quotes.get("QQQE")
    rsp = compact_quotes.get("RSP")
    qqqe_dd = qqqe["drawdown_pct"] if qqqe else None
    rsp_dd = rsp["drawdown_pct"] if rsp else None
    breadth_spreading = (
        (qqqe_dd is not None and qqqe_dd <= -10.0)
        or (rsp_dd is not None and rsp_dd <= -8.0)
    )

    return {
        "quotes": compact_quotes,
        "btc_qqq_corr_30d": corr_qqq,
        "btc_soxx_corr_30d": corr_soxx,
        "ai_infra_avg_dd_pct": (sum(ai_dds) / len(ai_dds)) if ai_dds else None,
        "ai_infra_avg_20d_pct": (sum(ai_20ds) / len(ai_20ds)) if ai_20ds else None,
        "miner_avg_dd_pct": (sum(miner_dds) / len(miner_dds)) if miner_dds else None,
        "ndx_20d_pct": ndx["ret_20d_pct"] if ndx else None,
        "qqqe_dd_pct": qqqe_dd,
        "qqqe_20d_pct": qqqe["ret_20d_pct"] if qqqe else None,
        "rsp_dd_pct": rsp_dd,
        "rsp_20d_pct": rsp["ret_20d_pct"] if rsp else None,
        "breadth_spreading": breadth_spreading,
        "_charts": charts_sub,
        "_errors": errors,
    }


def _sum_circulating(entry: Dict[str, Any]) -> float:
    circ = entry.get("totalCirculatingUSD") or entry.get("totalCirculating") or {}
    if isinstance(circ, dict):
        return float(sum(v for v in circ.values() if isinstance(v, (int, float))))
    return 0.0


def fetch_defillama_history(timeout: float = 12.0) -> List[Tuple[str, float]]:
    url = "https://stablecoins.llama.fi/stablecoincharts/all"
    resp = _make_session().get(url, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, list) or len(data) < 31:
        raise ValueError("DefiLlama returned insufficient history")
    out: List[Tuple[str, float]] = []
    for entry in data:
        ts = int(entry["date"])
        dt_str = datetime.fromtimestamp(ts, tz=UTC).strftime("%Y-%m-%d")
        out.append((dt_str, _sum_circulating(entry) / 1e9))
    return out


def _fetch_defillama(timeout: float = 12.0) -> Dict[str, Any]:
    url = "https://stablecoins.llama.fi/stablecoincharts/all"
    resp = _make_session().get(url, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, list) or len(data) < 31:
        raise ValueError("DefiLlama returned insufficient history")
    latest = data[-1]
    latest_ts = int(latest["date"])
    latest_val = _sum_circulating(latest)

    def _find_days_ago(days: int) -> float:
        target = latest_ts - days * 86400
        best = min(data, key=lambda x: abs(int(x["date"]) - target))
        return _sum_circulating(best)

    val_7d = _find_days_ago(7)
    val_30d = _find_days_ago(30)
    val_90d = _find_days_ago(90)
    chart = [
        {
            "d": datetime.fromtimestamp(int(e["date"]), tz=UTC).strftime("%Y-%m-%d"),
            "v": round(_sum_circulating(e) / 1e9, 2),
        }
        for e in data[-120:]
    ]
    return {
        "date_utc": datetime.fromtimestamp(latest_ts, tz=UTC).strftime("%Y-%m-%d"),
        "total_usd_b": latest_val / 1e9,
        "chg_7d_pct": ((latest_val / val_7d - 1.0) * 100.0) if val_7d > 0 else 0.0,
        "chg_30d_pct": ((latest_val / val_30d - 1.0) * 100.0) if val_30d > 0 else 0.0,
        "chg_90d_pct": ((latest_val / val_90d - 1.0) * 100.0) if val_90d > 0 else 0.0,
        "_chart": chart,
    }


def _fetch_okx(timeout: float = 10.0) -> Dict[str, Any]:
    sess = _make_session()
    fr_resp = sess.get("https://www.okx.com/api/v5/public/funding-rate?instId=BTC-USDT-SWAP", timeout=timeout)
    fr_resp.raise_for_status()
    fr_item = fr_resp.json()["data"][0]
    funding_8h_pct = float(fr_item["fundingRate"]) * 100.0
    funding_ann_pct = funding_8h_pct * 3.0 * 365.0

    oi_resp = sess.get(
        "https://www.okx.com/api/v5/rubik/stat/contracts/open-interest-volume?ccy=BTC&period=1D",
        timeout=timeout,
    )
    oi_resp.raise_for_status()
    oi_rows = oi_resp.json().get("data") or []
    oi_latest_usd_b = None
    oi_chg_7d_pct = None
    if oi_rows:
        oi_rows_sorted = sorted(oi_rows, key=lambda r: int(r[0]))
        oi_latest = float(oi_rows_sorted[-1][1])
        oi_latest_usd_b = oi_latest / 1e9
        if len(oi_rows_sorted) >= 8:
            oi_7d = float(oi_rows_sorted[-8][1])
            if oi_7d > 0:
                oi_chg_7d_pct = (oi_latest / oi_7d - 1.0) * 100.0

    return {
        "source": "OKX",
        "is_fallback": False,
        "funding_8h_pct": funding_8h_pct,
        "funding_ann_pct": funding_ann_pct,
        "oi_usd_b": oi_latest_usd_b,
        "oi_chg_7d_pct": oi_chg_7d_pct,
    }


def _parse_deribit_expiry(name: str) -> Optional[datetime]:
    m = re.match(r"^BTC-(\d{1,2})([A-Z]{3})(\d{2})$", name)
    if not m:
        return None
    day = int(m.group(1))
    mon = MONTH_MAP.get(m.group(2))
    year = 2000 + int(m.group(3))
    if not mon:
        return None
    return datetime(year, mon, day, 8, 0, tzinfo=UTC)


def _fetch_deribit(timeout: float = 12.0) -> Dict[str, Any]:
    url = "https://www.deribit.com/api/v2/public/get_book_summary_by_currency?currency=BTC&kind=future"
    resp = _make_session().get(url, timeout=timeout)
    resp.raise_for_status()
    items = resp.json().get("result") or []
    now_utc = datetime.now(UTC)

    perp_price = None
    perp_funding_8h_pct = None
    perp_oi_usd_b = None
    candidates: List[Tuple[float, str, float, float]] = []
    for item in items:
        name = item.get("instrument_name", "")
        mark = item.get("mark_price") or item.get("last")
        underlying = item.get("underlying_price")
        if name == "BTC-PERPETUAL":
            if mark:
                perp_price = float(mark)
            if item.get("funding_8h") is not None:
                perp_funding_8h_pct = float(item["funding_8h"]) * 100.0
            if item.get("open_interest") is not None:
                perp_oi_usd_b = float(item["open_interest"]) / 1e9
            continue
        exp = _parse_deribit_expiry(name)
        if not exp or not mark:
            continue
        dte = (exp - now_utc).total_seconds() / 86400.0
        if 20.0 <= dte <= 120.0:
            ref = float(underlying) if underlying else (perp_price or 0.0)
            candidates.append((dte, name, float(mark), ref))

    if not candidates:
        for item in items:
            name = item.get("instrument_name", "")
            mark = item.get("mark_price") or item.get("last")
            underlying = item.get("underlying_price")
            exp = _parse_deribit_expiry(name)
            if not exp or not mark:
                continue
            dte = (exp - now_utc).total_seconds() / 86400.0
            if dte > 7.0:
                ref = float(underlying) if underlying else (perp_price or 0.0)
                candidates.append((dte, name, float(mark), ref))

    if not candidates:
        raise ValueError("No eligible dated Deribit BTC futures found")

    candidates.sort(key=lambda x: x[0])
    dte, name, mark, ref = candidates[0]
    spot_ref = ref if ref > 0 else (perp_price or mark)
    basis_pct = ((mark / spot_ref - 1.0) * 100.0) if spot_ref > 0 else 0.0
    basis_ann_pct = basis_pct * (365.0 / dte) if dte > 0 else 0.0

    return {
        "contract": name,
        "dte_days": dte,
        "mark_price": mark,
        "spot_ref": spot_ref,
        "basis_raw_pct": basis_pct,
        "basis_ann_pct": basis_ann_pct,
        "perp_funding_8h_pct": perp_funding_8h_pct,
        "perp_oi_usd_b": perp_oi_usd_b,
    }


def _fetch_mempool(timeout: float = 12.0) -> Dict[str, Any]:
    url = "https://mempool.space/api/v1/mining/hashrate/3m"
    resp = _make_session().get(url, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    rows = data.get("hashrates") or []
    if not rows:
        raise ValueError("mempool.space returned empty hashrate array")
    eh_values = [float(r["avgHashrate"]) / 1e18 for r in rows if r.get("avgHashrate")]
    if not eh_values:
        raise ValueError("mempool.space returned invalid hashrate values")
    tail = eh_values[-7:] if len(eh_values) >= 7 else eh_values
    latest_eh = sum(tail) / len(tail)
    peak_90d_eh = max(eh_values)
    dd_pct = ((latest_eh / peak_90d_eh - 1.0) * 100.0) if peak_90d_eh > 0 else 0.0
    latest_ts = int(rows[-1]["timestamp"])
    return {
        "date_utc": datetime.fromtimestamp(latest_ts, tz=UTC).strftime("%Y-%m-%d"),
        "hashrate_7d_eh": latest_eh,
        "peak_90d_eh": peak_90d_eh,
        "drawdown_pct": dd_pct,
    }


def apply_okx_deribit_fallback(
    okx_data: Dict[str, Any],
    deribit_data: Dict[str, Any],
    feeds_health: Dict[str, str],
    feed_errors: Dict[str, str],
) -> Dict[str, Any]:
    """If OKX failed/geo-blocked, populate funding & OI from Deribit BTC-PERPETUAL."""
    if okx_data.get("funding_8h_pct") is not None:
        return okx_data
    pf = deribit_data.get("perp_funding_8h_pct")
    if pf is not None:
        feeds_health["OKX"] = "FALLBACK"
        feed_errors.pop("OKX", None)
        return {
            "source": "Deribit Perp [OKX fallback]",
            "is_fallback": True,
            "funding_8h_pct": pf,
            "funding_ann_pct": pf * 3.0 * 365.0,
            "oi_usd_b": deribit_data.get("perp_oi_usd_b"),
            "oi_chg_7d_pct": None,
        }
    return okx_data


def build_offline_fixture() -> Dict[str, Any]:
    """Deterministic fixture for --offline CI and unit tests (zero network)."""
    ts = format_timestamps(datetime(2026, 12, 30, 4, 0, 0, tzinfo=UTC))
    dates = [(datetime(2026, 12, 30, tzinfo=UTC) - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(59, -1, -1)]
    return {
        "fetched_utc": ts["iso_utc"],
        "fetched_display_utc": ts["display_utc"],
        "fetched_sgt": ts["display_sgt"],
        "feeds_health": {k: "ONLINE" for k in ("FRED", "YAHOO", "DEFILLAMA", "OKX", "DERIBIT", "MEMPOOL")},
        "feed_errors": {},
        "fred": {
            "from_cache": False,
            "is_stale_cache": False,
            "hy_oas": {
                "latest": 3.52, "date": "2026-12-28",
                "delta_10td": -0.30, "delta_14d": -0.33, "delta_30d": -0.16,
                "peak_20td": 3.91, "peak_20td_date": "2026-12-15", "tightening_from_peak_20td": -0.39,
            },
            "dff": {"latest": 4.14, "date": "2026-12-28", "delta_90d": 0.25, "delta_180d": 0.51},
            "core_pce": {"date": "2026-11-01", "index": 131.71, "yoy_pct": 3.41, "pace_3m_ann_pct": 3.71},
            "cpi": {"date": "2026-11-01", "index": 337.20, "yoy_pct": 3.73, "pace_3m_ann_pct": 3.50},
            "unrate": {"date": "2026-11-01", "latest": 4.0, "avg_3m": 4.0, "min_12m": 3.9, "sahm_rise_pp": 0.10},
            "walcl": {"date": "2026-12-23", "latest_usd_t": 6.76, "chg_90d_pct": 0.2},
            "t10y2y": {"date": "2026-12-28", "latest": 0.22, "delta_30d": 0.04},
        },
        "yahoo": {
            "quotes": {
                "^NDX": {"date": "2026-12-29", "price": 27756.0, "drawdown_pct": -11.5, "ret_7d_pct": 0.8, "ret_20d_pct": 2.6, "ret_30d_pct": 3.1},
                "BTC-USD": {"date": "2026-12-30", "price": 47670.0, "drawdown_pct": -45.0, "ret_7d_pct": -0.7, "ret_20d_pct": -12.0, "ret_30d_pct": -18.0},
                "DX-Y.NYB": {"date": "2026-12-29", "price": 106.8, "drawdown_pct": -2.1, "ret_7d_pct": 0.1, "ret_20d_pct": 0.4, "ret_30d_pct": 0.9},
                "IBIT": {"date": "2026-12-29", "price": 27.11, "drawdown_pct": -44.0, "ret_7d_pct": -1.2, "ret_20d_pct": -17.7, "ret_30d_pct": -20.0, "up_down_vol_ratio_20d": 0.43},
                "FBTC": {"date": "2026-12-29", "price": 41.64, "drawdown_pct": -44.0, "ret_7d_pct": -1.1, "ret_20d_pct": -17.7, "ret_30d_pct": -19.8, "up_down_vol_ratio_20d": 0.43},
                "MSTR": {"date": "2026-12-29", "price": 62.61, "drawdown_pct": -68.2, "ret_7d_pct": -2.0, "ret_20d_pct": -14.0, "ret_30d_pct": -19.2},
                "NVDA": {"date": "2026-12-29", "price": 140.11, "drawdown_pct": -42.0, "ret_7d_pct": 1.0, "ret_20d_pct": 3.0, "ret_30d_pct": -5.0},
                "CRWV": {"date": "2026-12-29", "price": 56.46, "drawdown_pct": -59.0, "ret_7d_pct": 0.5, "ret_20d_pct": 2.0, "ret_30d_pct": -8.0},
                "ORCL": {"date": "2026-12-29", "price": 115.26, "drawdown_pct": -54.0, "ret_7d_pct": 0.8, "ret_20d_pct": 2.5, "ret_30d_pct": -4.0},
                "NBIS": {"date": "2026-12-29", "price": 91.11, "drawdown_pct": -70.0, "ret_7d_pct": 0.2, "ret_20d_pct": 2.1, "ret_30d_pct": -9.0},
            },
            "btc_qqq_corr_30d": 0.43,
            "btc_soxx_corr_30d": 0.36,
            "ai_infra_avg_dd_pct": -56.3,
            "ai_infra_avg_20d_pct": 2.4,
            "miner_avg_dd_pct": -65.7,
            "ndx_20d_pct": 2.6,
            "qqqe_dd_pct": -8.0,
            "qqqe_20d_pct": 1.8,
            "rsp_dd_pct": -3.0,
            "rsp_20d_pct": 1.2,
            "breadth_spreading": False,
        },
        "defillama": {"date_utc": "2026-12-30", "total_usd_b": 281.1, "chg_7d_pct": 0.06, "chg_30d_pct": -0.37, "chg_90d_pct": -7.54},
        "okx": {"source": "OKX", "is_fallback": False, "funding_8h_pct": 0.006, "funding_ann_pct": 6.57, "oi_usd_b": 2.32, "oi_chg_7d_pct": 2.1},
        "deribit": {"contract": "BTC-26MAR27", "dte_days": 86.0, "basis_ann_pct": 3.3, "perp_funding_8h_pct": 0.0055, "perp_oi_usd_b": 0.9},
        "mempool": {"date_utc": "2026-12-29", "hashrate_7d_eh": 912.0, "peak_90d_eh": 1227.0, "drawdown_pct": -25.7},
        "charts": {
            "hy_oas": [{"d": d, "v": round(3.4 + 0.5 * math.sin(i / 8.0), 2)} for i, d in enumerate(dates)],
            "ndx_dd": [{"d": d, "v": round(-5.0 - 6.5 * (i / 60.0), 2)} for i, d in enumerate(dates)],
            "qqqe_dd": [{"d": d, "v": round(-3.0 - 5.0 * (i / 60.0), 2)} for i, d in enumerate(dates)],
            "rsp_dd": [{"d": d, "v": round(-1.0 - 2.0 * (i / 60.0), 2)} for i, d in enumerate(dates)],
            "stablecoins_usd_b": [{"d": d, "v": round(295.0 - 14.0 * (i / 60.0), 2)} for i, d in enumerate(dates)],
            "btc_price": [{"d": d, "v": round(68000.0 - 20000.0 * (i / 60.0), 2)} for i, d in enumerate(dates)],
            "btc_qqq_corr": [{"d": d, "v": round(0.35 + 0.25 * math.sin(i / 10.0), 3)} for i, d in enumerate(dates)],
        },
    }


def fetch_all_market_data(
    timeout: float = 15.0,
    use_cache: bool = True,
    root_dir: Optional[Path] = None,
    offline: bool = False,
) -> Dict[str, Any]:
    if offline:
        return build_offline_fixture()

    feeds_health: Dict[str, str] = {}
    feed_errors: Dict[str, str] = {}
    results: Dict[str, Any] = {}

    tasks = {
        "FRED": lambda: _fetch_fred_bundle(timeout=timeout, use_cache=use_cache, root_dir=root_dir),
        "YAHOO": lambda: _fetch_yahoo_bundle(timeout=min(12.0, timeout)),
        "DEFILLAMA": lambda: _fetch_defillama(timeout=min(12.0, timeout)),
        "OKX": lambda: _fetch_okx(timeout=min(10.0, timeout)),
        "DERIBIT": lambda: _fetch_deribit(timeout=min(12.0, timeout)),
        "MEMPOOL": lambda: _fetch_mempool(timeout=min(12.0, timeout)),
    }

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(fn): name for name, fn in tasks.items()}
        for fut in concurrent.futures.as_completed(futs):
            name = futs[fut]
            try:
                val = fut.result()
                results[name] = val
                sub_errs = val.get("_errors") if isinstance(val, dict) else None
                if sub_errs:
                    feeds_health[name] = "PARTIAL"
                    feed_errors[name] = "; ".join(sub_errs)
                elif name == "FRED" and isinstance(val, dict) and val.get("is_stale_cache"):
                    feeds_health[name] = "STALE"
                else:
                    feeds_health[name] = "ONLINE"
            except Exception as exc:
                results[name] = {}
                feeds_health[name] = "ERROR"
                feed_errors[name] = str(exc)

    # Automatic OKX -> Deribit BTC-PERPETUAL fallback (important for US cloud runners)
    okx_final = apply_okx_deribit_fallback(
        results.get("OKX", {}),
        results.get("DERIBIT", {}),
        feeds_health,
        feed_errors,
    )

    fred_res = results.get("FRED", {})
    yahoo_res = results.get("YAHOO", {})
    llama_res = results.get("DEFILLAMA", {})
    yc = yahoo_res.pop("_charts", {}) if isinstance(yahoo_res, dict) else {}
    charts = {
        "hy_oas": fred_res.pop("_hy_chart", []) if isinstance(fred_res, dict) else [],
        "ndx_dd": yc.get("ndx_dd", []),
        "qqqe_dd": yc.get("qqqe_dd", []),
        "rsp_dd": yc.get("rsp_dd", []),
        "stablecoins_usd_b": llama_res.pop("_chart", []) if isinstance(llama_res, dict) else [],
        "btc_price": yc.get("btc_price", []),
        "btc_qqq_corr": yc.get("btc_qqq_corr", []),
    }

    ts = format_timestamps()
    return {
        "fetched_utc": ts["iso_utc"],
        "fetched_display_utc": ts["display_utc"],
        "fetched_sgt": ts["display_sgt"],
        "feeds_health": feeds_health,
        "feed_errors": feed_errors,
        "fred": fred_res,
        "yahoo": yahoo_res,
        "defillama": llama_res,
        "okx": okx_final,
        "deribit": results.get("DERIBIT", {}),
        "mempool": results.get("MEMPOOL", {}),
        "charts": charts,
    }
