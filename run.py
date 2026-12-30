"""Single CLI entrypoint for M4 — AI Bubble & Financial Contagion Risk Monitor."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


def main() -> int:
    parser = argparse.ArgumentParser(description="M4: AI Bubble & Financial Contagion Risk Monitor")
    parser.add_argument("--host", default="127.0.0.1", help="Web server bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8029, help="Web server port (default: 8029)")
    parser.add_argument("--offline", action="store_true", help="Use deterministic offline fixture (no network)")
    parser.add_argument("--cli", action="store_true", help="Run Rich terminal HUD instead of local web server")
    parser.add_argument("--once", action="store_true", help="With --cli: fetch once and exit")
    parser.add_argument("--watch", action="store_true", help="With --cli: continuous auto-refreshing terminal HUD")
    parser.add_argument("--interval", type=int, default=300, help="Refresh interval seconds for --watch")
    parser.add_argument("--json", action="store_true", help="With --cli: print JSON payload")
    parser.add_argument("--no-cache", action="store_true", help="Bypass 6h FRED local disk cache")
    parser.add_argument("--validate", action="store_true", help="Run zero-lookahead historical validation report")
    args = parser.parse_args()

    if args.validate:
        from btc_m4_contagion.validation import run_validation
        run_validation()
        return 0

    if args.cli or args.once or args.watch or args.json:
        from btc_m4_contagion.cli_hud import run_cli
        return run_cli(
            watch=args.watch,
            interval=args.interval,
            as_json=args.json,
            no_cache=args.no_cache,
            offline=args.offline,
            save_snapshot=not args.offline,
        )

    import uvicorn
    from btc_m4_contagion.api import create_app

    app = create_app(root_dir=ROOT, offline=args.offline)
    print(f"M4 AI Contagion Hub starting at http://{args.host}:{args.port} (offline={args.offline})")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
