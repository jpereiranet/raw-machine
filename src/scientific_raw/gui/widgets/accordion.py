"""Collapsible accordion container for the tool sidebar."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QSize, Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QComboBox,
    QDial,
    QFrame,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from scientific_raw.gui.resources.icons import lucide_icon


class AccordionSection(QWidget):
    """Single collapsible section with Lucide icon header and content body."""

    def __init__(
        self,
        title: str,
        *,
        icon_name: str,
        expanded: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._expanded = expanded

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.toggle_btn = QToolButton()
        self.set_title(title)
        self.toggle_btn.setIcon(lucide_icon(icon_name, size=15))
        self.toggle_btn.setIconSize(QSize(15, 15))
        self.toggle_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.toggle_btn.setCheckable(True)
        self.toggle_btn.setChecked(expanded)
        self.toggle_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.toggle_btn.setArrowType(
            Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow
        )
        self.toggle_btn.setStyleSheet(
            """
            QToolButton {
                background-color: #242427;
                color: #d8d8de;
                border: none;
                border-top: 1px solid #1a1a1c;
                padding: 6px 8px;
                font-weight: 600;
                text-align: left;
            }
            QToolButton:hover {
                background-color: #2c2c30;
                color: #ffffff;
            }
            QToolButton:checked {
                background-color: #28282b;
                color: #f0f0f4;
            }
            """
        )
        root.addWidget(self.toggle_btn)

        self.body_frame = QFrame()
        self.body_frame.setObjectName("accordion_body")
        self.body_frame.setStyleSheet(
            """
            QFrame#accordion_body {
                background-color: #242426;
                border: none;
            }
            """
        )
        self.body_layout = QVBoxLayout(self.body_frame)
        self.body_layout.setContentsMargins(6, 4, 6, 6)
        self.body_layout.setSpacing(6)
        self.body_frame.setVisible(expanded)
        root.addWidget(self.body_frame)

        self.toggle_btn.toggled.connect(self._on_toggled)

    def _on_toggled(self, checked: bool) -> None:
        self._expanded = checked
        self.body_frame.setVisible(checked)
        self.toggle_btn.setArrowType(Qt.ArrowType.DownArrow if checked else Qt.ArrowType.RightArrow)

    def set_title(self, title: str) -> None:
        """Update the collapsible section header title."""
        # "&&" shows a literal ampersand; a single "&" would become a keyboard mnemonic.
        self.toggle_btn.setText("  " + title.replace("&", "&&"))

    def set_content_widget(self, widget: QWidget) -> None:
        """Add a child widget inside the collapsible body."""
        self.body_layout.addWidget(widget)


_VALUE_WIDGETS = (QComboBox, QAbstractSpinBox, QSlider, QDial)


class _WheelGuard(QObject):
    """The wheel scrolls the panel; it only changes a control the user has clicked into."""

    def watch(self, widget: QWidget) -> None:
        for child in (widget, *widget.findChildren(QWidget)):
            child.installEventFilter(self)
            # WheelFocus would give the control focus before the wheel reaches it.
            if (
                isinstance(child, _VALUE_WIDGETS)
                and child.focusPolicy() == Qt.FocusPolicy.WheelFocus
            ):
                child.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.ChildPolished and isinstance(event.child(), QWidget):
            self.watch(event.child())  # controls created after their section
        elif (
            event.type() == QEvent.Type.Wheel
            and isinstance(watched, _VALUE_WIDGETS)
            and not watched.hasFocus()
        ):
            event.ignore()  # an ignored wheel moves on to the parent, up to the scroll area
            return True
        return False


class AccordionContainer(QScrollArea):
    """Scrollable vertical stack of AccordionSection widgets."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        # Preserve access to controls if fonts or display scaling need more width.
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        # Keep the scrollbar's space reserved even when scrolling is unnecessary.
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)

        self._container = QWidget()
        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(4, 4, 4, 4)
        self._layout.setSpacing(6)
        self._layout.addStretch(1)
        self.setWidget(self._container)
        self._wheel_guard = _WheelGuard(self)

    def add_section(self, section: AccordionSection) -> None:
        """Insert a section before the trailing stretch."""
        idx = max(0, self._layout.count() - 1)
        self._layout.insertWidget(idx, section)
        self._wheel_guard.watch(section)
