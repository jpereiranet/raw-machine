"""Accordion section: crop and quarter turns of what is shown and exported."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSignalBlocker
from PySide6.QtWidgets import QComboBox, QGridLayout, QLabel, QPushButton, QWidget

from scientific_raw.core.crop import (
    FULL,
    RATIO_KEYS,
    Rect,
    crop_from_parameters,
    fit_ratio,
    fits_ratio,
    match_ratio,
    pixel_rect,
    ratio_for,
    swapped,
    to_fractions,
)
from scientific_raw.core.framing import capture_framing
from scientific_raw.gui.state import GuiSessionState
from scientific_raw.i18n import bind_ui_id, tr_ui

_CTX = "FramingSection"


class FramingSection(QWidget):
    """Crop and turns frame the output; the RAW and every measurement stay put."""

    def __init__(self, state: GuiSessionState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state
        self._shown_crop = crop_from_parameters(state.params)

        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setHorizontalSpacing(6)
        layout.setVerticalSpacing(6)

        self.rotate_left = bind_ui_id(QPushButton(), "framing.rotate_left")
        self.rotate_right = bind_ui_id(QPushButton(), "framing.rotate_right")
        self.rotate_left.clicked.connect(lambda: self._turn(-1))
        self.rotate_right.clicked.connect(lambda: self._turn(1))
        layout.addWidget(self.rotate_left, 0, 0)
        layout.addWidget(self.rotate_right, 0, 1)

        self.edit_crop = bind_ui_id(QPushButton(), "framing.edit_crop")
        self.edit_crop.setCheckable(True)
        self.edit_crop.toggled.connect(state.set_crop_editing)
        layout.addWidget(self.edit_crop, 1, 0, 1, 2)

        self.aspect_label = bind_ui_id(QLabel(), "framing.aspect_label")
        self.aspect_combo = bind_ui_id(QComboBox(), "framing.aspect_combo")
        for key in RATIO_KEYS:
            self.aspect_combo.addItem(key, key)
        self.aspect_combo.activated.connect(self._ratio_chosen)
        layout.addWidget(self.aspect_label, 2, 0)
        layout.addWidget(self.aspect_combo, 2, 1)

        self.swap_button = bind_ui_id(QPushButton(), "framing.swap")
        self.swap_button.clicked.connect(self._swap)
        self.remove_button = bind_ui_id(QPushButton(), "framing.remove_crop")
        self.remove_button.clicked.connect(self._remove)
        layout.addWidget(self.swap_button, 3, 0)
        layout.addWidget(self.remove_button, 3, 1)

        self.turn_label = bind_ui_id(QLabel(), "framing.turn")
        self.size_label = bind_ui_id(QLabel(), "framing.size")
        self.note_label = bind_ui_id(QLabel(), "framing.note")
        for row, label in enumerate((self.turn_label, self.size_label, self.note_label), 4):
            label.setWordWrap(True)
            layout.addWidget(label, row, 0, 1, 2)
        self.note_label.setStyleSheet("color: #9ca3af; font-size: 11px;")

        state.framing_changed.connect(self.sync_from_state)
        state.params_changed.connect(self.sync_from_state)  # recipes, agents and demosaicing
        state.raw_loaded.connect(lambda _report: self.sync_from_state())
        self.retranslate_ui()

    def _turn(self, step: int) -> None:
        self._state.set_quarter_turns(self._state.params.rotate_quarter_turns + step)

    def _rect(self, size: tuple[int, int]) -> Rect:
        """The crop in sensor pixels; the whole image when there is none."""
        return pixel_rect(crop_from_parameters(self._state.params) or FULL, size)

    def _ratio_chosen(self, index: int) -> None:
        size = self._state.sensor_size()
        if size is None:
            return
        key = str(self.aspect_combo.itemData(index))
        self._state.crop_ratio_key = key
        rect = self._rect(size)
        ratio = ratio_for(key, rect, size)
        if ratio is not None:
            self._set_rect(fit_ratio(rect, ratio, size), size)
        self._state.framing_changed.emit()  # the editor changes its handles

    def _swap(self) -> None:
        size = self._state.sensor_size()
        if size is not None:
            self._set_rect(swapped(self._rect(size), size), size)

    def _set_rect(self, rect: Rect, size: tuple[int, int]) -> None:
        crop = to_fractions(rect, size)
        self._shown_crop = crop  # chosen here: the ratio in the combo already describes it
        self._state.set_crop(crop)

    def _remove(self) -> None:
        self._state.crop_ratio_key = "free"
        self._state.set_crop(None)

    def show_crop_size(self, crop: tuple[float, float, float, float] | None) -> None:
        """Size of the framed image for ``crop``, also while it is being dragged."""
        inspection = self._state.inspection
        geometry = getattr(inspection, "geometry", None)
        self.size_label.setVisible(geometry is not None)
        if geometry is None:
            return
        width, height = geometry.visible_size
        if self._state.params.demosaicing == "superpixel":  # one pixel per 2x2 cell
            width, height = width // 2, height // 2
        if crop is not None:
            _, _, width, height = pixel_rect(crop, (width, height))
        framing = capture_framing(inspection, self._state.params.rotate_quarter_turns)
        shown = framing.output_size(width, height)
        self.size_label.setText(
            tr_ui(_CTX, "framing.size", "Framed size: {width} × {height} px").format(
                width=round(shown[0]), height=round(shown[1])
            )
        )

    def sync_from_state(self) -> None:
        """Show the session framing, for buttons, the editor, recipes and agents."""
        state = self._state
        size = state.sensor_size()
        crop = crop_from_parameters(state.params)
        # A crop that did not come from this panel may have another shape than the combo says.
        if size is not None and crop != self._shown_crop and not state.crop_editing:
            rect = pixel_rect(crop or FULL, size)
            if crop is None:
                state.crop_ratio_key = "free"
            elif state.crop_ratio_key == "free" or not fits_ratio(state.crop_ratio_key, rect, size):
                state.crop_ratio_key = match_ratio(rect, size)
        self._shown_crop = crop
        for button in (
            self.rotate_left,
            self.rotate_right,
            self.edit_crop,
            self.aspect_combo,
            self.swap_button,
        ):
            button.setEnabled(size is not None)
        self.remove_button.setEnabled(size is not None and crop is not None)
        with QSignalBlocker(self.edit_crop):
            self.edit_crop.setChecked(state.crop_editing)
        self.aspect_combo.setCurrentIndex(self.aspect_combo.findData(state.crop_ratio_key))
        self.turn_label.setText(
            tr_ui(_CTX, "framing.turn", "Turn added to the capture: {degrees}° clockwise").format(
                degrees=90 * state.params.rotate_quarter_turns
            )
        )
        self.show_crop_size(crop)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.rotate_left.setText(tr_ui(_CTX, "framing.rotate_left", "↶ Rotate 90° left"))
        self.rotate_right.setText(tr_ui(_CTX, "framing.rotate_right", "Rotate 90° right ↷"))
        self.edit_crop.setText(tr_ui(_CTX, "framing.edit_crop", "Edit crop"))
        self.edit_crop.setToolTip(
            tr_ui(
                _CTX,
                "framing.edit_crop.tooltip",
                "Drag the rectangle on the fast preview. Enter keeps it, Esc undoes the edit.",
            )
        )
        self.aspect_label.setText(tr_ui(_CTX, "framing.aspect_label", "Aspect ratio:"))
        self.aspect_combo.setToolTip(
            tr_ui(_CTX, "framing.aspect_combo", "Shape of the crop rectangle")
        )
        self.aspect_combo.setItemText(0, tr_ui(_CTX, "framing.aspect_combo.free", "Free"))
        self.aspect_combo.setItemText(1, tr_ui(_CTX, "framing.aspect_combo.original", "Original"))
        self.swap_button.setText(tr_ui(_CTX, "framing.swap", "Swap width/height"))
        self.remove_button.setText(tr_ui(_CTX, "framing.remove_crop", "Remove crop"))
        self.note_label.setText(
            tr_ui(
                _CTX,
                "framing.note",
                "Crops and turns the preview and the exported files without interpolating. The "
                "RAW and the measurements do not change.",
            )
        )
        self.sync_from_state()
