"""Command-line interface for Scientific RAW (H07)."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from scientific_raw.catalog import client as catalog_client
from scientific_raw.core.crop import MIN_SIZE, to_fractions
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.output_guard import ensure_outputs_preserve_sources
from scientific_raw.execution.device import compute_device
from scientific_raw.optics.lens_catalog import list_lenses
from scientific_raw.workflows import (
    develop_raw_service,
    inspect_raw_service,
    validate_calibration_service,
)
from scientific_raw.workflows.pipeline import write_report_sidecar


def _crop_pixels(text: str) -> tuple[int, int, int, int]:
    """``X,Y,WIDTH,HEIGHT`` of the ``--crop`` option."""
    try:
        x, y, width, height = (int(part) for part in text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("expected four integers: X,Y,WIDTH,HEIGHT") from None
    if x < 0 or y < 0 or width < MIN_SIZE or height < MIN_SIZE:
        raise argparse.ArgumentTypeError(
            f"the origin cannot be negative and each side needs at least {MIN_SIZE} pixels"
        )
    return x, y, width, height


def _crop_fractions(raw_path: Path, crop: tuple[int, int, int, int]) -> tuple[float, ...] | None:
    """The same rectangle as fractions of the sensor image of one capture."""
    geometry = inspect_raw_service(raw_path).geometry
    if geometry is None:
        raise ScientificRawError(ErrorCode.UNSUPPORTED_INPUT, "The RAW declares no image size")
    width, height = geometry.visible_size
    x, y, w, h = crop
    if x + w > width or y + h > height:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"--crop does not fit in the sensor image of {width}x{height} pixels",
        )
    return to_fractions(crop, (width, height))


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
        "--color-source",
        choices=("auto", "cal", "dcp", "catalog"),
        default="auto",
        help="Color source; catalog uses downloaded camera data and needs --raw",
    )
    p_validate.add_argument(
        "--mode",
        choices=("strict", "standard"),
        default="strict",
    )

    p_lens = sub.add_parser("lens-list", help="Catalogue lenses for the camera of a RAW file")
    p_lens.add_argument("raw_path", type=Path, help="Path to RAW file")
    p_lens.add_argument("--search", default=None, help="Words that the lens name must contain")
    p_lens.add_argument(
        "--all", action="store_true", help="Do not limit to the EXIF name and focal length"
    )
    p_lens.add_argument(
        "--offline-profiles", action="store_true", help="Use only camera data already downloaded"
    )

    p_profiles = sub.add_parser(
        "profiles", help="Camera data downloaded for the camera of a RAW file"
    )
    p_profiles.add_argument("raw_path", type=Path, help="Path to RAW file")
    p_profiles.add_argument(
        "--update",
        action="store_true",
        help="Download it again (sends camera make and model and lens id)",
    )
    p_profiles.add_argument(
        "--lens-id", default=None, help="With --update, also download this lens"
    )
    p_profiles.add_argument("--offline-profiles", action="store_true", help="Never connect")

    p_develop = sub.add_parser("develop", help="Develop a RAW file to scientific TIFF")
    p_develop.add_argument(
        "--backend",
        choices=("auto", "cpu", "gpu"),
        default="auto",
        help="compute device; auto follows the saved preference (GPU by default)",
    )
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
    p_develop.add_argument(
        "--manifest", type=Path, default=None, help="Path to calibration JSON or .recipe"
    )
    p_develop.add_argument(
        "--look-table", action="store_true", help="Apply the profile LookTable (calibrated mode)"
    )
    p_develop.add_argument(
        "--tone-curve", action="store_true", help="Apply the profile tone curve (calibrated mode)"
    )
    p_develop.add_argument(
        "--baseline-exposure",
        action="store_true",
        help="Apply BaselineExposure from the DNG or downloaded camera data (calibrated mode)",
    )
    p_develop.add_argument("--profile", type=Path, default=None, help="Path to external DCP")
    p_develop.add_argument(
        "--color-source",
        choices=("auto", "cal", "dcp", "catalog"),
        default="auto",
        help="Color source; catalog uses camera data downloaded with 'profiles --update'",
    )
    p_develop.add_argument(
        "--report", type=Path, default=None, help="Metadata sidecar path (default: <output>.json)"
    )
    p_develop.add_argument(
        "--denoise",
        action="store_true",
        help="Authorize experimental CFA-NLM with automatic noise resolution; requires --mode standard",
    )
    p_develop.add_argument(
        "--denoise-strength", type=float, default=0.3, help="CFA-NLM blend strength from 0 to 1"
    )
    p_develop.add_argument(
        "--denoise-backend",
        choices=("auto", "cpu", "gpu"),
        default="auto",
        help="CFA-NLM device; auto follows --backend (GPU computes in float32)",
    )
    p_develop.add_argument(
        "--denoise-source",
        choices=("AUTO", "MANIFEST", "EXTERNAL"),
        default="AUTO",
        help="Noise model source; EXTERNAL uses the camera profile database",
    )
    p_develop.add_argument(
        "--denoise-catalog",
        action="store_true",
        help="In AUTO, complete the model with the camera profile database (sends camera make and model)",
    )
    p_develop.add_argument(
        "--sharpen",
        type=float,
        default=None,
        metavar="AMOUNT",
        help="Authorize multiscale sharpening, 0 to 1 (calibrated mode, needs a profile)",
    )
    p_develop.add_argument(
        "--sharpen-radius", type=float, default=1.0, help="Sharpening radius, 0.5 to 2 px"
    )
    p_develop.add_argument(
        "--sharpen-threshold",
        type=float,
        default=2.0,
        help="Leave detail below this many noise sigmas untouched, 0 to 5",
    )
    p_develop.add_argument("--sharpen-halo", type=float, default=0.8, help="Halo limit, 0 to 1")
    p_develop.add_argument(
        "--offline-profiles", action="store_true", help="Use only camera data already downloaded"
    )
    p_develop.add_argument(
        "--lens-id",
        default=None,
        help="Authorize the correction of this catalogue lens (see lens-list), or 'cal' for the lens of --manifest",
    )
    p_develop.add_argument(
        "--lens-components",
        default="distortion,chromatic,vignetting",
        help="Comma-separated: distortion, chromatic (TCA), vignetting",
    )
    p_develop.add_argument(
        "--rotate",
        type=int,
        choices=(0, 90, 180, 270),
        default=0,
        help="Turn the output clockwise, added to the capture orientation",
    )
    p_develop.add_argument(
        "--crop",
        type=_crop_pixels,
        default=None,
        metavar="X,Y,WIDTH,HEIGHT",
        help="Keep this rectangle of the sensor image, in pixels, before turning it",
    )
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

    p_detail = sub.add_parser(
        "detail", help="Spectral detail analysis of a RAW file (band energy maps and statistics)"
    )
    p_detail.add_argument("raw_path", type=Path, help="Path to RAW file")
    p_detail.add_argument(
        "--stage",
        choices=("capture", "developed"),
        default="capture",
        help="capture: camera green after demosaicing; developed: linear luminance "
        "(needs a profile; lens, LCA and noise reduction are not applied here)",
    )
    p_detail.add_argument("--window", type=int, choices=(64, 128, 256), default=128)
    p_detail.add_argument(
        "--demosaicing",
        default="malvar2004",
        choices=(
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
    )
    p_detail.add_argument("--manifest", type=Path, default=None, help="Calibration JSON or .recipe")
    p_detail.add_argument(
        "--profile", type=Path, default=None, help="External DCP (developed stage)"
    )
    p_detail.add_argument(
        "--color-source", choices=("auto", "cal", "dcp", "catalog"), default="auto"
    )
    p_detail.add_argument("--mode", choices=("strict", "standard"), default="strict")
    p_detail.add_argument("--wb", choices=("evaluator", "measured", "camera"), default="evaluator")
    p_detail.add_argument(
        "--noise-source",
        choices=("AUTO", "MANIFEST", "EXTERNAL"),
        default="AUTO",
        help="Noise model of the capture stage; EXTERNAL uses the camera database",
    )
    p_detail.add_argument(
        "--denoise-catalog",
        action="store_true",
        help="In AUTO, complete the noise model with the camera database "
        "(sends camera make and model)",
    )
    p_detail.add_argument(
        "--output", type=Path, default=None, help="Write <name>.json, .npz and .png"
    )
    p_detail.add_argument(
        "--map",
        default="fine_band_energy",
        choices=(
            "fine_band_energy",
            "very_fine",
            "fine",
            "medium",
            "coarse",
            "hfer",
            "centroid",
            "state",
        ),
        help="Map drawn in the PNG",
    )
    p_detail.add_argument("--overwrite", action="store_true", help="Replace existing output files")

    p_batch = sub.add_parser("batch", help="Audit or execute a batch develop job from a .recipe")
    p_batch.add_argument("recipe", nargs="?", type=Path, default=None, help="Path to .recipe file")
    p_batch.add_argument("--spec", type=Path, default=None, help="Path to BatchJobSpec JSON file")
    p_batch.add_argument(
        "--input-dir", type=Path, default=None, help="Input directory with RAW files"
    )
    p_batch.add_argument("--output-dir", type=Path, default=None, help="Output directory")
    p_batch.add_argument(
        "--recursive", action="store_true", help="Scan input subfolders recursively"
    )
    p_batch.add_argument(
        "--extensions",
        nargs="+",
        default=None,
        help="Optional list of RAW extensions (e.g. .raf .dng)",
    )
    p_batch.add_argument("--format", dest="batch_format", choices=("tiff", "jpeg"), default=None)
    p_batch.add_argument(
        "--color-space",
        dest="batch_color_space",
        choices=(
            "xyz_d50",
            "srgb_linear",
            "srgb",
            "adobe_rgb_linear",
            "adobe_rgb",
            "prophoto_linear",
            "prophoto",
        ),
        default=None,
    )
    p_batch.add_argument(
        "--encoding",
        dest="batch_encoding",
        choices=("float32", "uint16", "uint8"),
        default=None,
    )
    p_batch.add_argument("--quality", dest="batch_quality", type=int, default=None)
    p_batch.add_argument(
        "--collision",
        choices=("skip", "overwrite", "suffix"),
        default="skip",
    )
    resample_grp = p_batch.add_mutually_exclusive_group()
    resample_grp.add_argument(
        "--scale", type=float, default=None, help="Downsample scale factor in (0, 1]"
    )
    resample_grp.add_argument(
        "--max-edge", type=int, default=None, help="Downsample max long edge in px"
    )
    p_batch.add_argument(
        "--resample-method",
        choices=("area", "lanczos3", "bilinear"),
        default="area",
    )
    proxy_grp = p_batch.add_mutually_exclusive_group()
    proxy_grp.add_argument(
        "--proxy-1to1", action="store_true", help="Generate 1:1 sRGB JPEG proxies"
    )
    proxy_grp.add_argument(
        "--proxy-max-edge", type=int, default=None, help="Generate sRGB JPEG proxies capped at N px"
    )
    proxy_grp.add_argument(
        "--proxy-factor",
        type=float,
        default=None,
        help="Generate sRGB JPEG proxies scaled by factor",
    )
    p_batch.add_argument("--proxy-quality", type=int, default=85)
    p_batch.add_argument("--proxy-subfolder", default="proxies")
    p_batch.add_argument(
        "--no-proxy-exif", action="store_true", help="Do not embed EXIF in proxy JPEGs"
    )
    p_batch.add_argument(
        "--accept-deviations",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Authorize recipe transfer to matching-camera non-source RAW captures (default: enabled)",
    )
    p_batch.add_argument(
        "--apply-crop-to-others",
        action="store_true",
        help="Take the recipe crop also for other captures of the same sensor size",
    )
    p_batch.add_argument(
        "--on-mismatch",
        choices=("skip", "abort", "authorize_same_camera"),
        default="authorize_same_camera",
    )
    p_batch.add_argument(
        "--manifest-noise-policy",
        choices=("reject", "fallback_auto", "disable"),
        default="disable",
    )
    p_batch.add_argument("--workers", type=int, default=1)
    p_batch.add_argument(
        "--backend",
        choices=("auto", "cpu", "gpu"),
        default="auto",
        help="compute device; auto follows the saved preference (GPU by default)",
    )
    p_batch.add_argument(
        "--audit-only", action="store_true", help="Audit batch without writing images"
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


def _build_batch_spec_from_args(
    args: argparse.Namespace,
    parser: argparse.ArgumentParser,
) -> object:
    from scientific_raw.batch.schemas import (
        DEFAULT_RAW_EXTENSIONS,
        BatchExecutionSpec,
        BatchInputSpec,
        BatchJobSpec,
        BatchOutputSpec,
        BatchPolicySpec,
        BatchProxySpec,
        BatchResampleSpec,
        parse_batch_job_spec_json,
    )

    if args.spec is not None:
        if args.recipe is not None or args.input_dir is not None or args.output_dir is not None:
            parser.error(
                "--spec cannot be combined with positional recipe, --input-dir, or --output-dir"
            )
        try:
            return parse_batch_job_spec_json(Path(args.spec).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            from scientific_raw.core.errors import ErrorCode

            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER, f"Invalid batch spec: {exc}"
            ) from exc

    if args.recipe is None or args.input_dir is None or args.output_dir is None:
        parser.error(
            "batch requires either --spec <job.json> or <recipe> --input-dir <dir> --output-dir <dir>"
        )

    if args.scale is not None:
        resample = BatchResampleSpec(
            enabled=True,
            mode="factor",
            value=float(args.scale),
            method=args.resample_method,
        )
    elif args.max_edge is not None:
        resample = BatchResampleSpec(
            enabled=True,
            mode="max_edge",
            value=int(args.max_edge),
            method=args.resample_method,
        )
    else:
        resample = BatchResampleSpec(enabled=False, method=args.resample_method)

    if args.proxy_1to1:
        proxy = BatchProxySpec(
            enabled=True,
            subfolder=args.proxy_subfolder,
            resolution_mode="match_1to1",
            jpeg_quality=int(args.proxy_quality),
            embed_basic_exif=not bool(args.no_proxy_exif),
        )
    elif args.proxy_max_edge is not None:
        proxy = BatchProxySpec(
            enabled=True,
            subfolder=args.proxy_subfolder,
            resolution_mode="max_edge",
            max_edge=int(args.proxy_max_edge),
            jpeg_quality=int(args.proxy_quality),
            embed_basic_exif=not bool(args.no_proxy_exif),
        )
    elif args.proxy_factor is not None:
        proxy = BatchProxySpec(
            enabled=True,
            subfolder=args.proxy_subfolder,
            resolution_mode="factor",
            scale_factor=float(args.proxy_factor),
            jpeg_quality=int(args.proxy_quality),
            embed_basic_exif=not bool(args.no_proxy_exif),
        )
    else:
        proxy = BatchProxySpec(enabled=False)

    return BatchJobSpec(
        recipe_path=args.recipe,
        input=BatchInputSpec(
            directory=args.input_dir,
            recursive=bool(args.recursive),
            extensions=tuple(args.extensions) if args.extensions else DEFAULT_RAW_EXTENSIONS,
        ),
        output=BatchOutputSpec(
            directory=args.output_dir,
            format=args.batch_format,
            color_space=args.batch_color_space,
            encoding=args.batch_encoding,
            jpeg_quality=args.batch_quality,
            collision_policy=args.collision,
        ),
        resample=resample,
        proxy=proxy,
        policy=BatchPolicySpec(
            accept_capture_deviations=bool(args.accept_deviations),
            on_mismatch=args.on_mismatch,
            manifest_noise_policy=args.manifest_noise_policy,
            apply_crop_to_other_captures=bool(args.apply_crop_to_others),
        ),
        execution=BatchExecutionSpec(max_workers=int(args.workers), backend=args.backend),
    )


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


def _run_detail(args: argparse.Namespace) -> int:
    from scientific_raw.detail.render import export_analysis, export_paths, report
    from scientific_raw.detail.service import DetailRequest, run_detail_analysis
    from scientific_raw.scratch import ScratchSession

    if args.output is not None and not args.overwrite:
        existing = [p.name for p in export_paths(args.output) if p.exists()]
        if existing:  # refuse before spending the analysis
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER, f"Files already exist: {', '.join(existing)}"
            )
    develop = scratch = None
    if args.stage == "developed":
        wb = args.wb
        if args.color_source in ("dcp", "catalog") and wb != "camera":
            print(
                "white balance set to camera: the chosen color source has no neutral of its own",
                file=sys.stderr,
            )
            wb = "camera"
        develop = {
            "manifest_path": args.manifest,
            "profile_path": args.profile,
            "color_source": args.color_source,
            "mode": args.mode,
            "wb_mode": wb,
            "backend": compute_device(),
        }
        scratch = ScratchSession()
    request = DetailRequest(
        raw_path=args.raw_path,
        stage=args.stage,
        window=args.window,
        demosaicing=args.demosaicing,
        manifest_path=args.manifest,
        noise_source=args.noise_source,
        noise_catalog=True if args.denoise_catalog else "downloaded",
        develop_options=develop,
    )
    try:
        analysis = run_detail_analysis(request, scratch=scratch)
    finally:
        if scratch is not None:
            scratch.close()
    document = report(analysis.result)
    if args.output is not None:
        document["files"] = export_analysis(
            analysis.result,
            args.output,
            preview=analysis.preview,
            preview_scale=analysis.preview_scale,
            map_name=args.map,
            overwrite=args.overwrite,
        )
    print(json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False))
    return 0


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
                color_source=args.color_source,
            )
            print(json.dumps(resolution.model_dump(mode="json"), indent=2, ensure_ascii=False))
            return 0

        if getattr(args, "offline_profiles", False):
            catalog_client.set_offline(True)

        if args.command == "profiles":
            report = inspect_raw_service(args.raw_path)
            camera = (report.camera_make, report.camera_model)
            if not all(camera):
                raise ScientificRawError(
                    ErrorCode.MISSING_CALIBRATION_CONTEXT,
                    "The RAW file does not identify its camera",
                )
            try:
                result = (
                    catalog_client.update_camera(*camera, lens_id=args.lens_id)
                    if args.update
                    else catalog_client.camera_status(*camera)
                )
            except catalog_client.CatalogUnavailable as exc:
                raise ScientificRawError(
                    ErrorCode.MISSING_CALIBRATION_CONTEXT, f"Camera data unavailable: {exc}"
                ) from exc
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0

        if args.command == "lens-list":
            report = inspect_raw_service(args.raw_path)
            lenses = list_lenses(
                report.camera_make,
                report.camera_model,
                exif_lens=report.capture.lens_model,
                search=args.search,
                focal_mm=report.capture.focal_length_mm,
            )
            if not args.all:
                lenses = [
                    item
                    for item in lenses
                    if item["covers_focal"] and (args.search or item["matches_exif"])
                ]
            print(
                json.dumps(
                    {"exif_lens": report.capture.lens_model, "lenses": lenses},
                    indent=2,
                    ensure_ascii=False,
                )
            )
            return 0

        if args.command == "develop":
            from scientific_raw.provenance.develop_recipe import has_cal

            without_cal = args.manifest is not None and not has_cal(
                args.manifest
            )  # recipe without CAL
            if (args.color_source in ("dcp", "catalog") or without_cal) and args.wb != "camera":
                print(
                    "white balance set to camera: the chosen color source has no neutral of its own",
                    file=sys.stderr,
                )
                args.wb = "camera"
            report_path = args.report or args.output.with_suffix(".json")
            ensure_outputs_preserve_sources(
                (args.output, report_path), (args.raw_path, args.manifest, args.profile)
            )
            device = compute_device() if args.backend == "auto" else args.backend
            denoise_device = device if args.denoise_backend == "auto" else args.denoise_backend
            _, proc_report, _ = develop_raw_service(
                args.raw_path,
                output_path=args.output,
                manifest_path=args.manifest,
                profile_path=args.profile,
                color_source=args.color_source,
                apply_look_table=args.look_table,
                apply_tone_curve=args.tone_curve,
                apply_baseline_exposure=args.baseline_exposure,
                demosaicing=args.demosaicing,
                lens_options=(
                    {
                        "lens_id": args.lens_id,
                        "authorized": True,
                        "components": [c for c in args.lens_components.split(",") if c],
                    }
                    if args.lens_id
                    else None
                ),
                noise_options=(
                    {
                        "enabled": True,
                        "authorized": True,
                        "strength": args.denoise_strength,
                        "backend": denoise_device,
                        "source": args.denoise_source,
                        "catalog": args.denoise_catalog,
                    }
                    if args.denoise
                    else None
                ),
                sharpen_options=(
                    {
                        "amount": args.sharpen,
                        "radius": args.sharpen_radius,
                        "noise_threshold": args.sharpen_threshold,
                        "halo_limit": args.sharpen_halo,
                        "authorized": True,
                    }
                    if args.sharpen is not None
                    else None
                ),
                encoding=args.encoding,
                mode=args.mode,
                rotate_quarter_turns=args.rotate // 90,
                crop=None if args.crop is None else _crop_fractions(args.raw_path, args.crop),
                wb_mode=args.wb,
                color_space=args.color_space,
                target_dtype=args.precision,
                backend=device,
                collect_scientific_metrics=True,
                keep_output_buffer=False,
            )
            proc_report = write_report_sidecar(proc_report, args.output, report_path)
            print(json.dumps(proc_report.model_dump(mode="json"), indent=2, ensure_ascii=False))
            return 0

        if args.command == "detail":
            return _run_detail(args)

        if args.command == "batch":
            from scientific_raw.batch import BatchJobSpec, audit_batch, run_batch

            spec = _build_batch_spec_from_args(args, parser)
            assert isinstance(spec, BatchJobSpec)
            if args.audit_only:
                audit_report = audit_batch(spec)
                print(
                    json.dumps(audit_report.model_dump(mode="json"), indent=2, ensure_ascii=False)
                )
                return 0
            manifest = run_batch(spec)
            print(json.dumps(manifest.model_dump(mode="json"), indent=2, ensure_ascii=False))
            return 0 if manifest.status == "completed" else 2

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
    except OSError as exc:
        print(
            json.dumps(
                {"error": "IO_ERROR", "message": str(exc), "details": {"type": type(exc).__name__}}
            ),
            file=sys.stderr,
        )
        return 2

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
