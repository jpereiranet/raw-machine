"""Main window: saving and loading development recipes."""

from __future__ import annotations

from dataclasses import asdict

from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QMessageBox,
)

from scientific_raw.gui.window_parts.attributes import WindowAttributes
from scientific_raw.i18n import (
    bind_ui_id,
    tr_ui,
)

_CTX = "MainWindow"


class RecipeActions(WindowAttributes):
    """Main window: saving and loading development recipes."""

    def _save_develop_recipe(self) -> None:
        proposed_path = (
            str(self.state.raw_path.with_suffix(".recipe")) if self.state.raw_path else ""
        )
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr_ui(_CTX, "recipe.save.title", "Save recipe"),
            proposed_path,
            tr_ui(_CTX, "recipe.file_filter", "Recipe (*.recipe)"),
        )
        if not path:
            return
        if not path.lower().endswith(".recipe"):
            path += ".recipe"
        try:
            self.mcp_bridge.controller.save_develop_recipe(path)
        except Exception as exc:
            QMessageBox.warning(
                self, tr_ui(_CTX, "recipe.save.failed", "Could not save recipe"), str(exc)
            )
            return
        self.state.status_message.emit(
            tr_ui(_CTX, "recipe.save.ok", "Recipe saved: {path}").format(path=path)
        )

    def _on_catalog_updated(self) -> None:
        self.input_section.refresh_catalog_status()
        self.preview_service.drop_lens_data()
        self.optics_section.reload_if_loaded()
        self.noise_section.sync_sources()
        self.optics_section.sync_sources()
        if self.state.engine_color_source() == "catalog":
            self.input_section._revalidate_calibration()
        self.state.preview_requested.emit()

    def _load_develop_recipe(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr_ui(_CTX, "recipe.load.title", "Load recipe"),
            "",
            tr_ui(_CTX, "recipe.file_filter", "Recipe (*.recipe)"),
        )
        if not path:
            return
        try:
            result = self.mcp_bridge.controller.audit_develop_recipe(path)["data"]
            lines = []
            capture_title = tr_ui(_CTX, "recipe.audit.capture", "Capture")
            cal_title = tr_ui(_CTX, "recipe.audit.calibration", "Calibration")
            for title, block in (
                (capture_title, result["capture"]),
                (cal_title, result["calibration"]),
            ):
                lines.append(f"{title}: {block['status']}")
                if block.get("reason") == "no_current_manifest":
                    lines.append(
                        tr_ui(
                            _CTX,
                            "recipe.audit.no_session_cal",
                            "  No session CAL available for comparison.",
                        )
                    )
                for check in block["checks"]:
                    if check["status"] != "match":
                        left = check.get("reference", check.get("recipe"))
                        right = check.get("actual", check.get("current"))
                        lines.append(
                            tr_ui(
                                _CTX,
                                "recipe.audit.mismatch",
                                "  {field}: {status}\n    Recipe: {left}\n    Current: {right}",
                            ).format(
                                field=check["field"],
                                status=check["status"],
                                left=left,
                                right=right,
                            )
                        )
            if result["calibration"].get("reason") == "recipe_without_cal":
                lines.append(
                    tr_ui(
                        _CTX,
                        "recipe.audit.without_cal",
                        "The recipe has no CAL: only the camera model can be checked.",
                    )
                )
            lines.append(
                tr_ui(
                    _CTX,
                    "recipe.audit.unverified_identity",
                    "Unit identity and illumination are not verified.",
                )
            )
            if result["current_manifest_sha256"] and not result["current_manifest_validated"]:
                lines.append(
                    tr_ui(
                        _CTX,
                        "recipe.audit.unvalidated_cal",
                        "Session CAL is not validated or has changed since validation.",
                    )
                )
            if result["external_reference_not_embedded"]:
                lines.append(
                    tr_ui(
                        _CTX,
                        "recipe.audit.external_ref",
                        "Evidence uses an unembedded external reference; charts will use the "
                        "CAL reference.",
                    )
                )
            lines.append(
                tr_ui(
                    _CTX,
                    "recipe.audit.confirm_question",
                    "Do you want to accept the differences and load the recipe for this image?",
                )
            )
            crop = result["crop"]
            offer_crop = crop["present"] and not crop["same_capture"]
            if offer_crop and not crop["same_sensor_size"]:
                offer_crop = False
                lines.insert(
                    -1,
                    tr_ui(
                        _CTX,
                        "recipe.audit.crop_other_size",
                        "The crop of the recipe belongs to another sensor size and will not be "
                        "applied.",
                    ),
                )
            accepted, apply_crop = self._confirm_recipe("\n".join(lines), offer_crop)
            if not accepted:
                return
            self.mcp_bridge.controller.load_develop_recipe(
                path,
                accepted_recipe_sha256=result["recipe_sha256"],
                accepted_capture_sha256=result["capture"]["capture_sha256"],
                accepted_current_manifest_sha256=result["current_manifest_sha256"],
                accept_deviations=True,
                apply_crop=apply_crop,
            )
        except Exception as exc:
            QMessageBox.warning(
                self, tr_ui(_CTX, "recipe.load.failed", "Could not load recipe"), str(exc)
            )

    def _confirm_recipe(self, text: str, offer_crop: bool) -> tuple[bool, bool]:
        """Ask to load the recipe; a crop drawn on another image needs its own tick."""
        title = tr_ui(_CTX, "recipe.load.confirm_title", "Confirm recipe load")
        buttons = QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        if not offer_crop:
            choice = QMessageBox.question(self, title, text, buttons, QMessageBox.StandardButton.No)
            return choice == QMessageBox.StandardButton.Yes, False
        box = QMessageBox(QMessageBox.Icon.Question, title, text, buttons, self)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        check = bind_ui_id(
            QCheckBox(
                tr_ui(
                    _CTX,
                    "recipe.load.apply_crop",
                    "Also apply the crop, drawn on another image of this sensor size",
                )
            ),
            "recipe.load.apply_crop",
        )
        box.setCheckBox(check)
        accepted = box.exec() == QMessageBox.StandardButton.Yes
        return accepted, accepted and check.isChecked()

    def _on_recipe_discarded(self) -> None:
        self.mcp_bridge._sync_widgets_from_params()
        self._logged_params = asdict(self.state.params)
        self.state.status_message.emit(
            tr_ui(
                _CTX,
                "recipe.discarded",
                "Previous recipe deactivated; load it again for the new RAW.",
            )
        )

    def _on_new_raw_selected(self) -> None:
        self._clear_chart()
        self.lca_tab.clear_plot()
        self._has_preview_image = False
        self.zoom_bar.set_low_quality_warning(False)
        self.preview_service.invalidate()
        self._schedule_preview()
