"""Check crop and quarter turns on real RAW captures (ADR-012, phase 3).

For each capture the uncropped export is the reference. The expected cropped export is
built from it with NumPy alone, so the check does not reuse the application geometry:
undo the camera orientation, slice the sensor rectangle, turn it again.

    python tools/validate_framing_raw.py --cases cases.json --workdir DIR --result result.json

``cases.json`` stays outside the repository because it names private captures::

    [{"name": "D90 calibration capture", "raw": "...", "manifest": "...",
      "routes": ["mcp", "batch", "window", "resample"], "transfer": "...",
      "options": ["--sharpen", "0.5"]}]

``manifest`` (CAL) or ``profile`` (DCP) gives the colour. The CLI route always runs.
The result holds camera, hash, sizes and outcomes, never paths.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import platform
import shutil
import time
import traceback
from pathlib import Path
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SCIENTIFIC_RAW_PROFILES_OFFLINE", "1")  # no camera data is fetched

import numpy as np
import tifffile

from scientific_raw.cli.main import main as cli_main
from scientific_raw.core.crop import to_fractions
from scientific_raw.execution import device
from scientific_raw.workflows.pipeline import inspect_raw_service

# Clockwise quarter turns of each LibRaw orientation code used by cameras.
CAMERA_TURNS = {0: 0, 3: 2, 5: 3, 6: 1}
Rect = tuple[int, int, int, int]


def turned(image: np.ndarray, quarters: int) -> np.ndarray:
    return np.rot90(image, -(quarters % 4))


def expected(plain: np.ndarray, camera: int, rect: Rect, user: int) -> np.ndarray:
    """What an export of ``rect`` must contain, given the uncropped export."""
    sensor = turned(plain, -camera)
    x, y, width, height = rect
    return turned(sensor[y : y + height, x : x + width], camera + user)


def rectangles(width: int, height: int) -> tuple[Rect, Rect]:
    """An inner rectangle at odd offsets and a square touching the far corner."""
    inner = (width // 5 | 1, height // 7 | 1, width // 2 | 1, height // 3 | 1)
    side = (min(width, height) // 2) | 1
    return inner, (width - side, height - side, side, side)


def fraction_parameters(rect: Rect, size: tuple[int, int]) -> dict[str, float]:
    left, top, width, height = to_fractions(rect, size)
    return {"crop_left": left, "crop_top": top, "crop_width": width, "crop_height": height}


class Case:
    def __init__(self, spec: dict[str, Any], workdir: Path, backend: str) -> None:
        self.spec = spec
        self.raw = Path(spec["raw"])
        self.dir = workdir
        self.backend = backend
        info = inspect_raw_service(self.raw)
        self.camera = info.camera_model
        self.size = tuple(info.geometry.visible_size)
        self.orientation = info.geometry.orientation
        self.sha = info.file_sha256
        self.checks: list[dict[str, Any]] = []
        self.commands: list[str] = []
        self.seconds: dict[str, float] = {}

    def check(self, route: str, name: str, ok: bool, **detail: Any) -> bool:
        self.checks.append({"route": route, "check": name, "ok": bool(ok), **detail})
        print(f"  [{'ok' if ok else 'FAIL'}] {route}: {name} {detail or ''}", flush=True)
        return bool(ok)

    def same(self, route: str, name: str, got: np.ndarray, want: np.ndarray) -> None:
        equal = got.shape == want.shape and bool(np.array_equal(got, want))
        detail: dict[str, Any] = {"size": list(got.shape[1::-1])}
        if not equal and got.shape == want.shape:
            difference = np.abs(got.astype(np.float64) - want.astype(np.float64))
            detail |= {"max_abs": float(difference.max()), "differing": int((difference > 0).sum())}
        elif not equal:
            detail["expected_size"] = list(want.shape[1::-1])
        self.check(route, name, equal, **detail)

    def safe(self, text: str) -> str:
        """An error message without the private paths it may carry."""
        for path in [self.raw, self.dir, *map(Path, filter(None, self._inputs()))]:
            for form in (str(path), path.as_posix(), str(path).replace("\\", "\\\\")):
                text = text.replace(form, f"<{'dir' if path == self.dir else 'file'}>")
        return text[:400]

    def _inputs(self) -> list[str | None]:
        return [self.spec.get(k) for k in ("manifest", "profile", "transfer")]

    # --- routes --------------------------------------------------------------------------

    def cli(self, name: str, *extra: str) -> tuple[np.ndarray, dict[str, Any]]:
        out = self.dir / f"{name}.tif"
        args = ["develop", str(self.raw), "--output", str(out), "--backend", self.backend]
        args += ["--color-space", "srgb", "--encoding", "uint16", *self.spec.get("options", [])]
        if self.spec.get("manifest"):
            args += ["--manifest", self.spec["manifest"], "--color-source", "cal"]
        else:
            args += ["--profile", self.spec["profile"], "--color-source", "dcp"]
        args += list(extra)
        shown = [
            "<raw>" if a == str(self.raw)
            else "<cal>" if a == self.spec.get("manifest")
            else "<dcp>" if a == self.spec.get("profile")
            else f"<{name}>.tif" if a == str(out)
            else a
            for a in args
        ]  # fmt: skip
        self.commands.append("scientific-raw " + " ".join(shown))
        captured = io.StringIO()
        start = time.perf_counter()
        with contextlib.redirect_stdout(captured), contextlib.redirect_stderr(captured):
            code = cli_main(args)
        self.seconds[name] = round(time.perf_counter() - start, 1)
        if code != 0:
            raise RuntimeError(f"CLI exit {code}: {captured.getvalue().strip()[-600:]}")
        report = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
        return tifffile.imread(out), report

    def controller(self) -> Any:
        from scientific_raw.mcp.controller import ScientificRawAgentController

        controller = ScientificRawAgentController()
        controller.load_raw_file(str(self.raw), render_preview=False)
        if self.spec.get("manifest"):
            controller.load_calibration_manifest(self.spec["manifest"])
            source = "cal"
        else:
            controller.load_dcp_profile(self.spec["profile"])
            source = "dcp"
        controller.update_parameters(color_source=source, color_space="srgb", encoding="uint16")
        return controller

    def batch(
        self, name: str, recipe: Path, source: Path, **spec: Any
    ) -> tuple[Any, np.ndarray | None]:
        from scientific_raw.batch.runner import run_batch
        from scientific_raw.batch.schemas import BatchJobSpec

        inputs, outputs = self.dir / f"{name}-in", self.dir / f"{name}-out"
        inputs.mkdir()
        shutil.copyfile(source, inputs / f"capture{source.suffix}")
        policy = {"accept_capture_deviations": True} | spec.pop("policy", {})
        job = {
            "recipe_path": str(recipe),
            "input": {"directory": str(inputs)},
            "output": {"directory": str(outputs)},
            "policy": policy,
            **spec,
        }
        done = run_batch(BatchJobSpec.model_validate(job))
        for entry in done.entries:
            if entry.status == "failed":
                print("    batch entry:", self.safe(str(entry.error)), flush=True)
        produced = sorted(outputs.rglob("*.tif"))
        return done, tifffile.imread(produced[0]) if produced else None


def run_optics(case: Case, parameters: dict[str, Any]) -> None:
    """Lens correction and sharpening use neighbours: they must happen before the cut."""
    controller = case.controller()
    camera = CAMERA_TURNS[case.orientation]
    inner, _ = rectangles(*case.size)

    def export(name: str) -> tuple[np.ndarray, list[str]]:
        out = case.dir / f"{name}.tif"
        start = time.perf_counter()
        controller.develop_and_export(output_path=str(out), save_report_json=True)
        case.seconds[name] = round(time.perf_counter() - start, 1)
        report = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
        return tifffile.imread(out), [s["operator_id"] for s in report["steps"]]

    untouched, _ = export("untouched")
    controller.update_parameters(**parameters)
    whole, operators = export("whole")
    case.check(
        "mcp",
        "correction and sharpening changed the image",
        not np.array_equal(whole, untouched),
        operators=operators,
    )
    controller.update_parameters(rotate_quarter_turns=1, **fraction_parameters(inner, case.size))
    cut, _ = export("cut")
    case.same("mcp", "crop equals the slice of the corrected image", cut,
              expected(whole, camera, inner, 1))  # fmt: skip


def run_case(case: Case) -> None:
    if case.spec.get("parameters"):
        run_optics(case, case.spec["parameters"])
        return
    routes = case.spec.get("routes", [])
    camera = CAMERA_TURNS[case.orientation]
    inner, square = rectangles(*case.size)

    plain, _ = case.cli("plain")
    cut, report = case.cli("inner", "--crop", ",".join(map(str, inner)))
    case.same("cli", "odd-offset crop equals the slice", cut, expected(plain, camera, inner, 0))
    framing = next(s for s in report["steps"] if s["operator_id"] == "geometry.framing")
    case.check(
        "cli",
        "report records the sensor rectangle",
        framing["diagnostics"].get("crop_pixels") == list(inner),
        crop_pixels=framing["diagnostics"].get("crop_pixels"),
    )
    turned_cut, _ = case.cli("square", "--crop", ",".join(map(str, square)), "--rotate", "90")
    want = expected(plain, camera, square, 1)
    case.same("cli", "square crop at the far corner plus 90 degrees", turned_cut, want)
    del cut

    recipe = case.dir / "crop.recipe"
    if {"mcp", "batch", "window", "resample"} & set(routes):
        controller = case.controller()
        controller.update_parameters(
            rotate_quarter_turns=1, **fraction_parameters(square, case.size)
        )
        out = case.dir / "agent.tif"
        controller.develop_and_export(output_path=str(out), save_report_json=False)
        case.same("mcp", "same pixels as the CLI", tifffile.imread(out), turned_cut)
        controller.save_develop_recipe(str(recipe))

    if "batch" in routes:
        done, got = case.batch("batch", recipe, case.raw)
        case.check("batch", "capture processed", done.counts["succeeded"] == 1)
        if got is not None:
            case.same("batch", "same pixels as the CLI", got, turned_cut)

    if "window" in routes:
        run_window(case, square, turned_cut)

    if "resample" in routes:
        run_resample(case, square)

    if case.spec.get("transfer"):
        run_transfer(case, recipe, square)


def run_resample(case: Case, rect: Rect) -> None:
    """Crop then halve, against halving the slice of the uncropped linear export."""
    from scientific_raw.export.resample import downsample_image

    controller = case.controller()
    controller.update_parameters(color_space="xyz_d50", encoding="float32")
    out = case.dir / "linear.tif"
    controller.develop_and_export(output_path=str(out), save_report_json=False)
    linear = tifffile.imread(out)
    camera = CAMERA_TURNS[case.orientation]
    controller.update_parameters(rotate_quarter_turns=0, **fraction_parameters(rect, case.size))
    recipe = case.dir / "linear.recipe"
    controller.save_develop_recipe(str(recipe))
    done, got = case.batch(
        "resample",
        recipe,
        case.raw,
        resample={"enabled": True, "mode": "factor", "value": 0.5, "method": "area"},
    )
    case.check(
        "batch",
        "resampled capture processed",
        done.counts["succeeded"] == 1,
        errors=[case.safe(e.error) for e in done.entries if e.error],
    )
    if got is None:
        return
    want = downsample_image(expected(linear, camera, rect, 0), mode="factor", value=0.5)[0]
    close = got.shape == want.shape
    worst = float(np.abs(got - want).max()) if close else None
    case.check(
        "batch",
        "0.5 resample is applied to the cropped frame",
        close and worst < 1e-5,
        size=list(got.shape[1::-1]),
        max_abs=worst,
    )


def run_transfer(case: Case, recipe: Path, rect: Rect) -> None:
    """The recipe of one capture on another of the same sensor size."""
    other = Path(case.spec["transfer"])
    info = inspect_raw_service(other)
    camera = CAMERA_TURNS[info.geometry.orientation]
    controller = case.controller()
    whole = case.dir / "whole.recipe"
    controller.save_develop_recipe(str(whole))
    done, plain = case.batch("whole", whole, other)
    case.check("batch", "other capture developed whole", plain is not None)
    for name, policy, applied in (
        ("omitted", {}, False),
        ("asked", {"apply_crop_to_other_captures": True}, True),
    ):
        done, got = case.batch(name, recipe, other, policy=dict(policy))
        label = "crop applied when asked" if applied else "crop left out unless asked"
        reasons = [w for entry in done.entries for w in entry.warnings]
        case.check(
            "batch",
            f"other capture processed ({label})",
            done.counts["succeeded"] == 1,
            sha256=info.file_sha256[:12],
            orientation=info.geometry.orientation,
            warnings=[case.safe(w) for w in reasons if "CROP" in w],
        )
        if got is not None:
            want = expected(plain, camera, rect, 1) if applied else turned(plain, 1)
            case.same("batch", label, got, want)


def run_window(case: Case, rect: Rect, reference: np.ndarray) -> None:
    """Load, preview, crop and export through the real window."""
    from PySide6.QtCore import QEventLoop
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

    from scientific_raw.gui import window_settings
    from scientific_raw.gui.main_window import ScientificRawMainWindow

    store: dict = {}
    window_settings.load, window_settings.save = store.get, store.__setitem__
    app = QApplication.instance() or QApplication([])
    warnings: list[str] = []
    QMessageBox.warning = lambda parent, title, text, *a, **k: warnings.append(text)

    def wait(done: Any, seconds: float = 600.0) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
            if done():
                return True
            time.sleep(0.02)
        return False

    def idle() -> bool:
        return window.state.tasks.snapshot()["active"] is None

    window = ScientificRawMainWindow()
    try:
        window.resize(1600, 1000)
        window.show()
        state = window.state
        window.input_section.start_raw_path(case.raw, render_preview=False)
        case.check("window", "capture loaded", wait(lambda: state.inspection and idle()))
        key = "manifest" if case.spec.get("manifest") else "profile"
        QFileDialog.getOpenFileName = lambda *a, **k: (case.spec[key], "")
        browse = window.input_section._browse_manifest
        (browse if key == "manifest" else window.input_section._browse_dcp)()
        wait(lambda: state.has_color_inputs() and idle())
        state.params.color_source = "cal" if key == "manifest" else "dcp"
        state.params.color_space, state.params.encoding = "srgb", "uint16"
        state.params.output_format = "tiff"
        window._run_fast_preview()
        ready = wait(lambda: window._latest_preview is not None and idle())
        case.check("window", "fast preview built", ready, warnings=len(warnings))
        preview = window._latest_preview.display_rgb_u8.copy()

        state.set_crop(to_fractions(rect, case.size))
        state.params.rotate_quarter_turns = 1
        state.framing_changed.emit()
        app.processEvents()
        canvas = window.preview_canvas
        ph, pw = preview.shape[:2]
        shown = canvas.display_size()
        upright = CAMERA_TURNS[case.orientation] + 1
        want = (rect[2] * pw / case.size[0], rect[3] * ph / case.size[1])
        want = want[::-1] if upright % 2 else want
        case.check(
            "window",
            "preview shows the crop, within 1 px of the export",
            canvas.crop_mode == "cropped"
            and all(abs(a - b) <= 1.0 for a, b in zip(shown, want, strict=True)),
            preview_size=list(shown),
            export_size=list(reference.shape[1::-1]),
        )
        shift = preview_shift(preview, reference, rect, case.size, upright)
        case.check(
            "window",
            "preview crop and export show the same area",
            max(map(abs, shift[:2])) <= 1,
            best_shift_px=list(shift[:2]),
            correlation=round(shift[2], 4),
        )
        window._start_hfp()
        wait(lambda: not window._hfp_running and idle())
        histogram = getattr(window._hfp_result, "histogram", None)
        pixels = histogram["pixels"] if histogram else None
        kept = None if pixels is None else pixels / (rect[2] * rect[3])
        case.check(
            "window",
            "HFP histogram counts only the crop",
            kept is not None and abs(kept - 1) < 0.01,
            histogram_pixels=pixels,
            crop_pixels=rect[2] * rect[3],
        )
        window.grab().save(str(case.dir.parent / f"window-{case.sha[:12]}.png"))

        out = case.dir / "window.tif"
        QFileDialog.getSaveFileName = lambda *a, **k: (str(out), "")
        window.export_section._on_export_clicked()
        done = wait(lambda: out.with_suffix(".json").is_file() and idle())
        case.check("window", "export button wrote the file", done)
        if done:
            case.same("window", "same pixels as the CLI", tifffile.imread(out), reference)
    finally:
        window.close()
        app.processEvents()


def preview_shift(
    preview: np.ndarray, export: np.ndarray, rect: Rect, size: tuple[int, int], upright: int
) -> tuple[int, int, float]:
    """Offset, in preview pixels, at which the preview crop best matches the export."""
    ph, pw = preview.shape[:2]
    x, y = round(rect[0] * pw / size[0]), round(rect[1] * ph / size[1])
    w, h = round(rect[2] * pw / size[0]), round(rect[3] * ph / size[1])
    grey = turned(export.astype(np.float64).mean(axis=2), -upright)  # back to the sensor
    fy, fx = grey.shape[0] / h, grey.shape[1] / w
    rows = np.minimum((np.arange(h) * fy + fy / 2).astype(int), grey.shape[0] - 1)
    cols = np.minimum((np.arange(w) * fx + fx / 2).astype(int), grey.shape[1] - 1)
    small = grey[np.ix_(rows, cols)]
    small -= small.mean()
    image = preview.astype(np.float64).mean(axis=2)
    best = (0, 0, -2.0)
    for dy in range(-4, 5):
        for dx in range(-4, 5):
            top, left = y + dy, x + dx
            if top < 0 or left < 0 or top + h > ph or left + w > pw:
                continue
            window = image[top : top + h, left : left + w]
            window = window - window.mean()
            norm = float(np.sqrt((window**2).sum() * (small**2).sum()))
            score = float((window * small).sum() / norm) if norm else 0.0
            if score > best[2]:
                best = (dx, dy, score)
    return best


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--workdir", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--backend", choices=("auto", "cpu", "gpu"), default="auto")
    args = parser.parse_args()
    if args.backend != "auto":  # auto follows the saved preference
        os.environ[device.ENV_VAR] = args.backend
    args.workdir.mkdir(parents=True, exist_ok=True)

    import rawpy

    result: dict[str, Any] = {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "rawpy": rawpy.__version__,
        "libraw": ".".join(map(str, rawpy.libraw_version)),
        "backend": args.backend if args.backend != "auto" else device.preferred_device(),
        "cases": [],
    }
    for index, spec in enumerate(json.loads(args.cases.read_text(encoding="utf-8"))):
        print(spec["name"], flush=True)
        folder = args.workdir / f"case{index}"
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir()
        record: dict[str, Any] = {"name": spec["name"]}
        case = None
        start = time.perf_counter()
        try:
            record["sha256"] = hashlib.sha256(Path(spec["raw"]).read_bytes()).hexdigest()[:12]
            case = Case(spec, folder, args.backend)
            record |= {
                "camera": case.camera,
                "visible_size": list(case.size),
                "orientation": case.orientation,
                "colour": "CAL" if spec.get("manifest") else "DCP",
                "options": spec.get("options", []),
            }
            run_case(case)
        except Exception as exc:  # one failing camera must not hide the others
            message = f"{type(exc).__name__}: {exc}"
            record["error"] = case.safe(message) if case else message.split(":")[0]
            print("  ERROR", record["error"], flush=True)
            traceback.print_exc()
        if case is not None:
            record |= {"checks": case.checks, "commands": case.commands, "seconds": case.seconds}
        record["total_seconds"] = round(time.perf_counter() - start, 1)
        result["cases"].append(record)
        args.result.write_text(json.dumps(result, indent=2), encoding="utf-8")
        shutil.rmtree(folder, ignore_errors=True)  # full-size TIFFs: keep only the outcome
    failed = [c for r in result["cases"] for c in r.get("checks", []) if not c["ok"]]
    errors = [r["name"] for r in result["cases"] if "error" in r]
    print(f"{len(failed)} failed checks, {len(errors)} cases with errors")
    return 1 if failed or errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
