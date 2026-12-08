"""Module entrypoint for running the MCP stdio/HTTP server (`python -m scientific_raw.mcp`)."""

from __future__ import annotations

import sys

from scientific_raw.cli.main import main

if __name__ == "__main__":
    raise SystemExit(main(["mcp", *sys.argv[1:]]))
