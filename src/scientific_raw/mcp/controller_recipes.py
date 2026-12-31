"""Agent controller: development recipes."""

from __future__ import annotations

import hashlib
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any

from scientific_raw.color.rendering import active_layers
from scientific_raw.core.crop import set_crop_parameters
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.mcp.exceptions import (
    McpPreconditionError,
    ScientificRawMcpError,
)
from scientific_raw.optics.lens_catalog import catalog_lens_id
from scientific_raw.optics.lens_manual import MANUAL_PARAMS
from scientific_raw.provenance.develop_recipe import (
    recipe_catalog_snapshot,
    upgrade_recipe_parameters,
)

if TYPE_CHECKING:
    pass
from scientific_raw.mcp.controller_attributes import ControllerAttributes


class RecipeTools(ControllerAttributes):
    """Agent controller: development recipes."""

    def _catalog_snapshot(
        self, manifest_path: Path | None, *, color: bool = False
    ) -> dict[str, Any] | None:
        """Catalogue data behind the current settings, to be embedded in the recipe."""
        from scientific_raw.catalog.client import CatalogUnavailable
        from scientific_raw.catalog.snapshot import build_snapshot
        from scientific_raw.gui.state import (
            lens_options_from_parameters,
            noise_options_from_parameters,
        )

        params = self.session.params
        report = self.session.inspection
        noise = noise_options_from_parameters(params)
        lens = lens_options_from_parameters(params)
        exposure = bool(
            params.apply_baseline_exposure
            and self.session.raw_path is not None
            and self.session.raw_path.suffix.lower() != ".dng"
        )
        uses_noise = noise.get("catalog", False) if noise and params.denoise_strength > 0 else False
        if not report.camera_make or not report.camera_model:
            return None
        try:
            return build_snapshot(
                report.camera_make,
                report.camera_model,
                noise=uses_noise,
                lens_id=catalog_lens_id(lens),
                color=color,
                exposure=exposure,
                previous=recipe_catalog_snapshot(manifest_path),
            )
        except (CatalogUnavailable, KeyError, TypeError) as exc:
            raise ValueError(f"The camera data cannot be included in the recipe: {exc}") from exc

    def save_develop_recipe(self, recipe_path: str | None = None) -> dict[str, Any]:
        """Save the effective session settings with the CAL, or without one with a DCP or database color."""
        from scientific_raw.calibration.manifest import ManifestProfileAdapter, load_manifest_json
        from scientific_raw.provenance.develop_recipe import (
            create_recipe,
            read_recipe,
            write_recipe,
        )
        from scientific_raw.workflows.inputs import (
            require_manifest_capture,
            resolve_authorized_recipe_inputs,
        )

        if self.session.inspection is None:
            raise McpPreconditionError(
                "A loaded RAW is required.", stage="input", missing_prerequisite="raw"
            )
        if recipe_path is None:
            if self.session.raw_path is None:
                raise McpPreconditionError(
                    "The RAW path is required to propose the name.",
                    stage="input",
                    missing_prerequisite="raw_path",
                )
            recipe_path = str(self.session.raw_path.with_suffix(".recipe"))
            if Path(recipe_path).exists():
                raise McpPreconditionError(
                    "The default recipe already exists; give an explicit path.",
                    stage="calibration",
                    missing_prerequisite="recipe_path",
                )
        try:
            manifest_path = self.session.manifest_path
            manifest_bytes = dcp = source_capture = None
            if manifest_path is not None and manifest_path.suffix.lower() == ".recipe":
                loaded, manifest_bytes, dcp = read_recipe(manifest_path)
                source_capture = loaded.source_capture
                resolve_authorized_recipe_inputs(
                    manifest_path,
                    self.session.inspection.file_sha256,
                    self.session.recipe_authorization,
                    sensor=self._sensor_metadata(),
                )
            elif manifest_path is not None:
                manifest_bytes = manifest_path.read_bytes()
            if self.session.profile_path is not None:
                dcp = self.session.profile_path.read_bytes()
            manifest = manifest_hash = None
            if manifest_bytes is not None:
                manifest, manifest_hash = load_manifest_json(
                    raw_text=manifest_bytes.decode("utf-8")
                )
                if manifest_path.suffix.lower() != ".recipe":
                    require_manifest_capture(manifest, self.session.inspection.file_sha256)
                if (
                    self.session.calibration is None
                    or self.session.calibration.manifest_sha256 != manifest_hash
                ):
                    raise ValueError("The CAL must be validated and unchanged since it was loaded")
            elif (
                self.session.calibration is None
                or self.session.calibration_validation_pending
                or self.session.calibration.profile_source not in ("dcp_only", "catalog")
            ):
                raise ValueError("Without a CAL, choose a DCP or the database as color source")
            # The recipe keeps the source that was actually used, never "auto".
            used = {"manifest": "cal", "dcp_only": "dcp", "catalog": "catalog"}[
                self.session.calibration.profile_source
            ]
            if manifest is None:
                report = self.session.inspection
                if source_capture is None:
                    if not report.camera_make or not report.camera_model:
                        raise ValueError(
                            "The RAW does not identify the camera; without a CAL the recipe cannot be saved"
                        )
                    source_capture = {
                        "sha256": report.file_sha256,
                        "manufacturer": report.camera_make,
                        "model": report.camera_model,
                    }
                if used != "dcp":
                    dcp = None
                source_sha = source_capture["sha256"]
            else:
                source_capture = None
                source_sha = manifest.get("source_capture", {}).get("sha256")
                if used != "dcp" and dcp is not None:
                    try:
                        ManifestProfileAdapter.from_manifest(manifest, external_dcp_bytes=dcp)
                    except ScientificRawError:
                        dcp = None  # a loaded DCP that is not the CAL's companion was not used
            adjustments = {
                "neutral": self.session.chart_neutral,
                "tone_nodes": self.session.chart_tone_nodes,
                "exposure_gain": self.session.chart_exposure_gain,
                "wb_evidence": self.session.chart_wb_evidence,
                "tone_evidence": self.session.chart_tone_evidence,
            }
            for name, value, evidence in (
                ("WB", self.session.chart_neutral, self.session.chart_wb_evidence),
                (
                    "tono",
                    self.session.chart_tone_nodes or self.session.chart_exposure_gain,
                    self.session.chart_tone_evidence,
                ),
            ):
                if value is not None and (
                    not isinstance(evidence, dict)
                    or evidence.get("capture_sha256") != source_sha
                    or evidence.get("manifest_sha256") != manifest_hash
                ):
                    raise ValueError(
                        f"The active {name} evidence does not match the capture and the CAL"
                    )
            recipe = create_recipe(
                manifest_bytes,
                {**asdict(self.session.params), "color_source": used},
                adjustments,
                dcp_bytes=dcp,
                source_capture=source_capture,
                catalog_snapshot=self._catalog_snapshot(manifest_path, color=used == "catalog"),
                crop_reference={
                    "capture_sha256": self.session.inspection.file_sha256,
                    "sensor_size": list(self.session.inspection.geometry.visible_size),
                }
                if self.session.params.crop_enabled
                else None,
            )
            write_recipe(Path(recipe_path), recipe)
            if (
                self.session.recipe_authorization is not None
                and manifest_path is not None
                and manifest_path.resolve() == Path(recipe_path).resolve()
            ):
                self.session.recipe_authorization = self.session.recipe_authorization.model_copy(
                    update={"recipe_sha256": recipe.payload_sha256}
                )
        except (ScientificRawError, OSError, ValueError, TypeError) as exc:
            raise ScientificRawMcpError(
                str(exc), code="RECIPE_SAVE_ERROR", stage="calibration"
            ) from exc
        return self._envelope(
            action="save_develop_recipe",
            stage="calibration",
            summary="Recipe saved.",
            data={"recipe_path": recipe_path, "payload_sha256": recipe.payload_sha256},
        )

    def inspect_develop_recipe(self, recipe_path: str) -> dict[str, Any]:
        """Verify a recipe without applying settings or authorizing its use."""
        from scientific_raw.provenance.develop_recipe import read_recipe

        try:
            recipe, _, _ = read_recipe(Path(recipe_path))
        except (ScientificRawError, OSError, ValueError, TypeError) as exc:
            raise ScientificRawMcpError(
                str(exc), code="RECIPE_READ_ERROR", stage="calibration"
            ) from exc
        return self._envelope(
            action="inspect_develop_recipe",
            stage="calibration",
            summary="Recipe verified; not applied.",
            data=recipe.model_dump(
                mode="json", exclude={"manifest", "manifest_original_json", "external_dcp"}
            ),
        )

    def audit_develop_recipe(self, recipe_path: str) -> dict[str, Any]:
        """Verify a recipe and compare it with the current capture and CAL."""
        from scientific_raw.calibration.manifest import load_manifest_json
        from scientific_raw.calibration.recipe_audit import audit_recipe, audit_recipe_without_cal
        from scientific_raw.provenance.develop_recipe import (
            has_cal,
            read_recipe,
            recipe_accepts_camera,
            recipe_binding,
            recipe_color_source,
            recipe_profile,
        )
        from scientific_raw.provenance.recipe_adjustments import validate_recipe_adjustments

        if self.session.inspection is None:
            raise McpPreconditionError(
                "A loaded RAW is required.", stage="input", missing_prerequisite="raw"
            )
        try:
            recipe, manifest_bytes, dcp_bytes = read_recipe(Path(recipe_path))
            from scientific_raw.mcp.tools import _UpdateParametersArgs

            expected_params = set(asdict(self.session.params))
            # Recipes written before the color selector do not carry it.
            stored = {
                "color_source": "auto",
                "apply_baseline_exposure": False,
                "rotate_quarter_turns": 0,
                "crop_enabled": False,
                "crop_left": 0.0,
                "crop_top": 0.0,
                "crop_width": 1.0,
                "crop_height": 1.0,
                "lens_source": "auto",
                "tca_source": "lens_source",
                "aberration_apply": True,
                "distortion_apply": True,
                **{name: spec[3] for name, spec in MANUAL_PARAMS.items()},
                "sharpen_amount": 0.0,
                "sharpen_method": "multiscale",
                "sharpen_radius": 1.0,
                "sharpen_noise_threshold": 2.0,
                "sharpen_halo_limit": 0.8,
                "lca_method": "auto",
                "lca_red_1": 0.0,
                "lca_red_3": 0.0,
                "lca_red_5": 0.0,
                "lca_blue_1": 0.0,
                "lca_blue_3": 0.0,
                "lca_blue_5": 0.0,
                **recipe.parameters,
            }
            stored = upgrade_recipe_parameters(stored)
            if set(stored) != expected_params or any(v is None for v in stored.values()):
                raise ValueError("The recipe does not contain every session parameter")
            validated_params = _UpdateParametersArgs.model_validate(
                stored, strict=True
            ).model_dump()
            clean_params = self.update_parameters(_validate_only=True, **validated_params)
            if clean_params != stored:
                raise ValueError("The recipe parameters require an implicit conversion")
            if {"visible_pattern", "target_dtype", "memmap_path"} & set(
                clean_params["demosaicing_params"]
            ):
                raise ValueError("The demosaicing parameters include reserved fields")
            manifest, manifest_sha = (
                load_manifest_json(raw_text=manifest_bytes.decode("utf-8"))
                if manifest_bytes is not None
                else (None, None)
            )
            current, current_sha = (
                load_manifest_json(self.session.manifest_path)
                if has_cal(self.session.manifest_path)
                else (None, None)
            )
            if manifest is not None:
                result = audit_recipe(manifest, self.session.inspection, current)
            else:
                report = self.session.inspection
                if not recipe_accepts_camera(recipe, report.camera_make, report.camera_model):
                    raise ValueError("The recipe belongs to another camera model")
                result = audit_recipe_without_cal(recipe.source_capture, report)
            source_sha = recipe_binding(recipe, manifest).get("sha256")
            if not isinstance(source_sha, str) or not source_sha:
                raise ValueError("The recipe CAL does not identify its original capture")
            validate_recipe_adjustments(
                recipe.chart_adjustments, source_sha256=source_sha, manifest_sha256=manifest_sha
            )
            profile = recipe_profile(
                manifest, dcp_bytes, recipe_color_source(recipe), recipe.catalog_snapshot
            )
            p = stored
            for name in ("wb_evidence", "tone_evidence"):
                evidence = recipe.chart_adjustments[name]
                if (
                    evidence is not None
                    and evidence.get("profile_sha256") != profile.profile_sha256
                ):
                    raise ValueError(f"The {name} evidence does not match the profile")
            tone_evidence = recipe.chart_adjustments["tone_evidence"]
            if tone_evidence is not None and "wb_mode" in tone_evidence:
                if (
                    tone_evidence["wb_mode"] != p["wb_mode"]
                    or tone_evidence.get("camera_neutral_override")
                    != recipe.chart_adjustments["neutral"]
                ):
                    raise ValueError(
                        "The tone adjustment does not correspond to the recipe balance"
                    )
            external_reference = any(
                isinstance(recipe.chart_adjustments[name], dict)
                and recipe.chart_adjustments[name].get("reference_sha256") != manifest_sha
                for name in ("wb_evidence", "tone_evidence")
            )
            if (p["output_format"] == "jpeg" and p["encoding"] != "uint8") or (
                p["output_format"] == "tiff" and p["encoding"] not in ("float32", "uint16")
            ):
                raise ValueError("The encoding does not correspond to the output format")
            if p["exposure_ev"] != 0 and (
                recipe.chart_adjustments["tone_nodes"] is not None
                or recipe.chart_adjustments["exposure_gain"] is not None
            ):
                raise ValueError(
                    "Manual exposure cannot be combined with the chart tone adjustment"
                )
            if p["mode"] != "standard" and any(
                recipe.chart_adjustments.get(k) is not None
                for k in ("neutral", "tone_nodes", "exposure_gain")
            ):
                raise ValueError("Chart adjustments require standard (Fine Tuning) mode")
            if (
                p["lca_enabled"]
                and p.get("aberration_apply", True)
                and p["demosaicing"] not in ("bilinear", "malvar2004")
            ):
                raise ValueError("LCA requires bilinear or Malvar")
            if (
                p["mode"] == "standard"
                and p["denoise_strength"]
                and p["denoise_source"] == "MANIFEST"
                and source_sha != self.session.inspection.file_sha256
            ):
                raise ValueError("The noise model of the CAL is tied to another capture")
            look_on, tone_on = active_layers(profile, p["apply_look_table"], p["apply_tone_curve"])
            if (look_on or tone_on or p.get("apply_baseline_exposure")) and p["mode"] != "standard":
                raise ValueError(
                    "BaselineExposure, LookTable and tone curve require standard (Fine Tuning) mode"
                )
            report = self.session.inspection
            size = getattr(report.geometry, "visible_size", None)
            reference = recipe.crop_reference or {}
            result["crop"] = {
                "present": bool(recipe.parameters.get("crop_enabled")),
                "same_capture": reference.get("capture_sha256") == report.file_sha256,
                "same_sensor_size": size is not None and list(size) == reference.get("sensor_size"),
            }
            result.update(
                {
                    "recipe_sha256": recipe.payload_sha256,
                    "manifest_sha256": manifest_sha,
                    "chart_adjustments_status": "validated",
                    "parameters_status": "validated",
                    "external_reference_not_embedded": external_reference,
                    "current_manifest_sha256": current_sha,
                    "current_manifest_validated": bool(
                        current_sha
                        and self.session.calibration is not None
                        and self.session.calibration.manifest_sha256 == current_sha
                    ),
                }
            )
        except (ScientificRawError, OSError, ValueError, TypeError) as exc:
            raise ScientificRawMcpError(
                str(exc), code="RECIPE_AUDIT_ERROR", stage="calibration"
            ) from exc
        return self._envelope(
            action="audit_develop_recipe",
            stage="calibration",
            summary="Recipe audit; nothing applied.",
            data=result,
        )

    def load_develop_recipe(
        self,
        recipe_path: str,
        *,
        accepted_recipe_sha256: str,
        accepted_capture_sha256: str,
        accepted_current_manifest_sha256: str | None,
        accept_deviations: bool = False,
        apply_crop: bool = False,
    ) -> dict[str, Any]:
        """Apply a reviewed recipe to one inspected capture, after explicit acceptance.

        ``apply_crop`` also takes the crop drawn on another capture of the same sensor size.
        """
        from scientific_raw.calibration.manifest import load_manifest_json
        from scientific_raw.provenance.develop_recipe import (
            RecipeCaptureAuthorization,
            read_recipe,
            recipe_binding,
            recipe_crop_decision,
        )
        from scientific_raw.workflows.inputs import resolve_authorized_recipe_inputs

        if not accept_deviations:
            raise McpPreconditionError(
                "Explicit acceptance of the audit is required.",
                stage="calibration",
                missing_prerequisite="accept_deviations",
            )
        if self.session.raw_path is None or self.session.inspection is None:
            raise McpPreconditionError(
                "A loaded RAW is required.", stage="input", missing_prerequisite="raw"
            )
        try:
            audit = self.audit_develop_recipe(recipe_path)["data"]
            capture_sha = self.session.inspection.file_sha256
            if (
                audit["recipe_sha256"] != accepted_recipe_sha256
                or capture_sha != accepted_capture_sha256
            ):
                raise ValueError("The recipe or the capture changed since the confirmation")
            if audit["current_manifest_sha256"] != accepted_current_manifest_sha256:
                raise ValueError("The session CAL changed since the confirmation")
            with self.session.raw_path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != capture_sha:
                    raise ValueError("The RAW changed since its inspection")
            recipe, manifest_bytes, _ = read_recipe(Path(recipe_path))
            if recipe.payload_sha256 != accepted_recipe_sha256:
                raise ValueError("The recipe changed while loading")
            manifest, manifest_sha = (
                load_manifest_json(raw_text=manifest_bytes.decode("utf-8"))
                if manifest_bytes is not None
                else (None, None)
            )
            source_sha = recipe_binding(recipe, manifest)["sha256"]
            approval = RecipeCaptureAuthorization(
                recipe_sha256=recipe.payload_sha256,
                manifest_sha256=manifest_sha,
                source_capture_sha256=source_sha,
                target_capture_sha256=capture_sha,
                accepted_deviations=True,
                audit={
                    "capture": audit["capture"],
                    "calibration": audit["calibration"],
                    "current_manifest_sha256": audit["current_manifest_sha256"],
                    "external_reference_not_embedded": audit["external_reference_not_embedded"],
                },
            )
            p = recipe.parameters
            if p["mode"] != "standard" and any(
                recipe.chart_adjustments.get(k) is not None
                for k in ("neutral", "tone_nodes", "exposure_gain")
            ):
                raise ValueError("Chart adjustments require standard (Fine Tuning) mode")
            if (
                p["lca_enabled"]
                and p.get("aberration_apply", True)
                and p["demosaicing"] not in ("bilinear", "malvar2004")
            ):
                raise ValueError("LCA requires bilinear or Malvar")
            sensor = self._sensor_metadata()
            _, _, profile, resolution, _ = resolve_authorized_recipe_inputs(
                Path(recipe_path), capture_sha, approval, sensor=sensor, mode=p["mode"]
            )
            if p["mode"] == "strict" and resolution.binding_status == "incompatible":
                raise ValueError("The profile is incompatible in strict mode")
            look_on, tone_on = active_layers(profile, p["apply_look_table"], p["apply_tone_curve"])
            if (look_on or tone_on or p.get("apply_baseline_exposure")) and p["mode"] != "standard":
                raise ValueError(
                    "BaselineExposure, LookTable and tone curve require standard (Fine Tuning) mode"
                )
            params = type(self.session.params)(**deepcopy(p))
            geometry = self.session.inspection.geometry
            crop_applied, crop_reason = recipe_crop_decision(
                recipe,
                capture_sha,
                getattr(geometry, "visible_size", None),
                other_captures=apply_crop,
            )
            if not crop_applied:
                set_crop_parameters(params, None)
            a = recipe.chart_adjustments
            neutral = tuple(a["neutral"]) if a["neutral"] is not None else None
            nodes = (
                tuple(tuple(row) for row in a["tone_nodes"])
                if a["tone_nodes"] is not None
                else None
            )
        except (
            ScientificRawError,
            OSError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
        ) as exc:
            raise ScientificRawMcpError(
                str(exc), code="RECIPE_LOAD_ERROR", stage="calibration"
            ) from exc

        updates = {
            "params": params,
            "manifest_path": Path(recipe_path),
            "profile_path": None,
            "calibration": resolution,
            "recipe_authorization": approval,
            "chart_neutral": neutral,
            "chart_tone_nodes": nodes,
            "chart_exposure_gain": a["exposure_gain"],
            "chart_wb_evidence": deepcopy(a["wb_evidence"]),
            "chart_tone_evidence": deepcopy(a["tone_evidence"]),
        }
        previous = {key: getattr(self.session, key) for key in updates}
        try:
            for key, value in updates.items():
                setattr(self.session, key, value)
            self._notify_ui("recipe_loaded", {"path": recipe_path, "audit": audit})
        except Exception as exc:
            for key, value in previous.items():
                setattr(self.session, key, value)
            try:
                self._notify_ui("recipe_load_rolled_back", {})
            except Exception:
                pass
            raise ScientificRawMcpError(
                str(exc), code="RECIPE_LOAD_ERROR", stage="calibration"
            ) from exc
        self._invalidate_headless_noise()
        self._headless_cgats_path = None
        self._headless_cgats_table = None
        return self._envelope(
            action="load_develop_recipe",
            stage="calibration",
            summary="Recipe loaded for the authorized RAW.",
            data={
                "audit": audit,
                "authorization": approval.model_dump(mode="json"),
                "parameters": asdict(params),
                "crop": {"applied": crop_applied, "reason": crop_reason},
            },
        )

    def _discard_recipe_adjustments(self) -> None:
        if self.session.recipe_authorization is not None:
            self.session.chart_neutral = None
            self.session.chart_tone_nodes = None
            self.session.chart_exposure_gain = None
            self.session.chart_wb_evidence = None
            self.session.chart_tone_evidence = None
        self.session.recipe_authorization = None
