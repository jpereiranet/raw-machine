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
        choices=("strict", "standard", "experimental"),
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
        choices=("strict", "standard", "experimental"),
        default="strict",
    )
    return parser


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
    except ScientificRawError as exc:
        print(
            json.dumps({"error": exc.code.value, "message": exc.message, "details": exc.details}),
            file=sys.stderr,
        )
        return 2

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
