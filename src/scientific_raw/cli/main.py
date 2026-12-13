"""Command-line interface for Scientific RAW (H07)."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from scientific_raw.core.errors import ScientificRawError
from scientific_raw.workflows import (
    develop_raw_service,
    inspect_raw_service,
    validate_calibration_service,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scientific-raw",
        description="Scientific RAW Processing and Reconstruction Engine CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_inspect = sub.add_parser("inspect", help="Inspect RAW file metadata and CFA layout")
    p_inspect.add_argument("raw_path", type=Path, help="Path to RAW file")

    p_validate = sub.add_parser("validate", help="Validate calibration manifest and/or DCP")
    p_validate.add_argument("--manifest", type=Path, default=None, help="Path to calibration JSON")
    p_validate.add_argument("--profile", type=Path, default=None, help="Path to external DCP")
    p_validate.add_argument("--raw", type=Path, default=None, help="Optional RAW file")
    p_validate.add_argument(
        "--mode",
        choices=("strict", "standard"),
        default="strict",
    )

    p_develop = sub.add_parser("develop", help="Develop a RAW file to scientific TIFF")
    p_develop.add_argument("raw_path", type=Path, help="Path to RAW file")
    p_develop.add_argument("--output", type=Path, required=True, help="Output TIFF path")
    p_develop.add_argument(
        "--demosaicing",
        choices=(
            "superpixel",
            "bilinear",
            "malvar2004",
            "menon2007",
            "mlri",
            "dlmmse2005",
            "ari",
            "dcb",
            "ahd",
            "vng4",
        ),
        default="malvar2004",
    )
    p_develop.add_argument("--manifest", type=Path, default=None, help="Path to calibration JSON")
    p_develop.add_argument("--profile", type=Path, default=None, help="Path to external DCP")
    p_develop.add_argument("--report", type=Path, default=None, help="Optional report JSON path")
    p_develop.add_argument("--denoise", action="store_true", help="Authorize experimental CFA-NLM with automatic noise resolution")
    p_develop.add_argument("--denoise-strength", type=float, default=0.3, help="CFA-NLM blend strength from 0 to 1")
    p_develop.add_argument("--denoise-backend", choices=("cpu", "gpu"), default="cpu", help="CFA-NLM backend (GPU is experimental float32)")
    p_develop.add_argument("--encoding", choices=("float32", "uint16"), default="float32")
    p_develop.add_argument(
        "--precision",
        choices=("float64", "float32"),
        default="float64",
        help="Internal processing dtype (float64 reference or float32 production)",
    )
    p_develop.add_argument(
        "--wb",
        choices=("evaluator", "measured", "camera"),
        default="evaluator",
        help="White balance source (evaluator nominal, measured_neutral, or camera gains)",
    )
    p_develop.add_argument(
        "--color-space",
        choices=(
            "xyz_d50",
            "srgb_linear",
            "srgb",
            "adobe_rgb_linear",
            "adobe_rgb",
            "prophoto_linear",
            "prophoto",
        ),
        default="xyz_d50",
        help="Output color space (xyz_d50 scientific master or working RGB)",
    )
    p_develop.add_argument(
        "--mode",
        choices=("strict", "standard"),
        default="strict",
    )

    p_mcp = sub.add_parser("mcp", help="Run or inspect the Scientific RAW MCP agent server")
    mcp_sub = p_mcp.add_subparsers(dest="mcp_action")
    mcp_srv = mcp_sub.add_parser("serve", help="Run MCP server over stdio or HTTP")
    mcp_srv.add_argument("--transport", default="stdio", choices=("stdio", "http"))
    mcp_srv.add_argument("--mode", default="bridge", choices=("bridge", "standalone"))
    mcp_srv.add_argument("--host", default="127.0.0.1")
    mcp_srv.add_argument("--port", type=int, default=8766)

    mcp_cfg = mcp_sub.add_parser("config", help="Print MCP client configuration JSON snippets")
    mcp_cfg.add_argument("--host", default="127.0.0.1")
    mcp_cfg.add_argument("--port", type=int, default=8766)
    mcp_cfg.add_argument("--python", default=None)

    mcp_st = mcp_sub.add_parser("status", help="Query live GUI MCP server health")
    mcp_st.add_argument("--host", default="127.0.0.1")
    mcp_st.add_argument("--port", type=int, default=8766)

    mcp_manifest = mcp_sub.add_parser(
        "manifest",
        help="Export MCP capability manifest with ui_catalog and ui_element_ids",
    )
    mcp_manifest.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional output JSON file path (prints to stdout when omitted).",
    )

    p_gui = sub.add_parser("gui", help="Launch the PySide6 + PyQtGraph desktop workbench")
    p_gui.add_argument(
        "--mcp",
        action="store_true",
        help="Automatically start the local MCP server inside the GUI.",
    )
    p_gui.add_argument("--mcp-host", default="127.0.0.1")
    p_gui.add_argument("--mcp-port", type=int, default=8766)
    p_gui.add_argument(
        "--lang",
        choices=("en", "es"),
        default=None,
        help="UI language (en or es). Overrides saved QSettings preference.",
    )
    return parser


def _run_mcp(args: argparse.Namespace) -> int:
    import time

    action = args.mcp_action
    if action == "manifest":
        from scientific_raw.mcp.manifest_exporter import export_manifest

        manifest = export_manifest(output_path=args.output)
        if args.output is None:
            print(json.dumps(manifest, indent=2, ensure_ascii=False))
        else:
            print(f"Wrote capability manifest ({len(manifest['tools'])} tools) to {args.output}")
        return 0

    from scientific_raw.mcp import (
        BridgeHttpClient,
        EmbeddedHttpMcpServer,
        McpExecutionMode,
        McpProtocolHandler,
        McpServerConfig,
        ScientificRawAgentController,
        StdioMcpServer,
        build_default_registry,
    )

    cfg = McpServerConfig(host=args.host, port=int(args.port))
    if action == "config":
        py_exec = args.python or sys.executable
        print(json.dumps(cfg.build_client_config_snippets(python_executable=py_exec), indent=2))
        return 0
    if action == "status":
        health = BridgeHttpClient(cfg).check_health()
        print(json.dumps(health, indent=2, ensure_ascii=False))
        return 0
    if action == "serve":
        if args.transport == "stdio":
            mode = McpExecutionMode(args.mode)
            return StdioMcpServer(mode=mode, config=cfg).serve_streams()
        ctrl = ScientificRawAgentController()
        reg = build_default_registry(ctrl)
        proto = McpProtocolHandler(reg, cfg)
        srv = EmbeddedHttpMcpServer(
            proto,
            cfg,
            health_provider=lambda: {
                "gui_connected": False,
                "raw_loaded": ctrl.session.raw_path is not None,
            },
        )
        url = srv.start()
        sys.stderr.write(f"MCP Streamable HTTP server listening on {url}\n")
        try:
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            srv.stop()
        return 0
    raise ValueError(f"Unhandled mcp action: {action!r}")


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning POSIX exit code."""
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        if args.command == "inspect":
            report = inspect_raw_service(args.raw_path)
            print(json.dumps(report.model_dump(mode="json"), indent=2, ensure_ascii=False))
            return 0

        if args.command == "validate":
            resolution = validate_calibration_service(
                manifest_path=args.manifest,
                profile_path=args.profile,
                raw_path=args.raw,
                mode=args.mode,
            )
            print(json.dumps(resolution.model_dump(mode="json"), indent=2, ensure_ascii=False))
            return 0

        if args.command == "develop":
            _, proc_report, _ = develop_raw_service(
                args.raw_path,
                output_path=args.output,
                manifest_path=args.manifest,
                profile_path=args.profile,
                demosaicing=args.demosaicing,
                noise_options=({"enabled": True, "authorized": True, "strength": args.denoise_strength,
                                "backend": args.denoise_backend}
                               if args.denoise else None),
                encoding=args.encoding,
                mode=args.mode,
                wb_mode=args.wb,
                color_space=args.color_space,
                target_dtype=args.precision,
            )
            report_json = json.dumps(
                proc_report.model_dump(mode="json"), indent=2, ensure_ascii=False
            )
            if args.report is not None:
                args.report.parent.mkdir(parents=True, exist_ok=True)
                args.report.write_text(report_json, encoding="utf-8")
            print(report_json)
            return 0

        if args.command == "mcp":
            if args.mcp_action is None:
                parser.error("the 'mcp' command requires serve, config, status, or manifest")
            return _run_mcp(args)

        if args.command == "gui":
            from scientific_raw.gui.app import launch_gui

            return launch_gui(
                start_mcp=bool(args.mcp),
                mcp_host=str(args.mcp_host),
                mcp_port=int(args.mcp_port),
                lang=args.lang,
            )
    except ScientificRawError as exc:
        print(
            json.dumps({"error": exc.code.value, "message": exc.message, "details": exc.details}),
            file=sys.stderr,
        )
        return 2

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
