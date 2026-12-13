"""Module entry point for ``python -m scientific_raw.gui``."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from scientific_raw.gui.app import launch_gui


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scientific-raw-gui")
    parser.add_argument(
        "--mcp",
        action="store_true",
        help="Automatically start the local MCP server inside the GUI.",
    )
    parser.add_argument("--mcp-host", default="127.0.0.1")
    parser.add_argument("--mcp-port", type=int, default=8766)
    parser.add_argument(
        "--lang",
        choices=("en", "es"),
        default=None,
        help="UI language (en or es). Overrides saved QSettings preference.",
    )
    args, remaining = parser.parse_known_args(list(argv) if argv is not None else None)
    return launch_gui(
        remaining,
        start_mcp=bool(args.mcp),
        mcp_host=str(args.mcp_host),
        mcp_port=int(args.mcp_port),
        lang=args.lang,
    )


if __name__ == "__main__":
    raise SystemExit(main())
