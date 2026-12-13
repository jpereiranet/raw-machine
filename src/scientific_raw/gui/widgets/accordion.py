"""Collapsible accordion container for the tool sidebar."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QFrame,
    QScrollArea,
    QSizePolicy,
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
        self.toggle_btn.setText(f"  {title}")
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
                background-color: #2c2c30;
                color: #ebebeb;
                border: 1px solid #3f3f46;
                border-radius: 4px;
                padding: 6px 8px;
                font-weight: 600;
                text-align: left;
            }
            QToolButton:hover {
                background-color: #36363c;
                border-color: #2a82da;
            }
            QToolButton:checked {
                border-bottom-left-radius: 0px;
                border-bottom-right-radius: 0px;
            }
            """
        )
        root.addWidget(self.toggle_btn)

        self.body_frame = QFrame()
        self.body_frame.setObjectName("accordion_body")
        self.body_frame.setStyleSheet(
            """
            QFrame#accordion_body {
                background-color: #1e1e1e;
                border: 1px solid #3f3f46;
                border-top: none;
                border-bottom-left-radius: 4px;
                border-bottom-right-radius: 4px;
            }
            """
        )
        self.body_layout = QVBoxLayout(self.body_frame)
        self.body_layout.setContentsMargins(8, 8, 8, 8)
        self.body_layout.setSpacing(6)
        self.body_frame.setVisible(expanded)
        root.addWidget(self.body_frame)

        self.toggle_btn.toggled.connect(self._on_toggled)

    def _on_toggled(self, checked: bool) -> None:
        self._expanded = checked
        self.body_frame.setVisible(checked)
        self.toggle_btn.setArrowType(
            Qt.ArrowType.DownArrow if checked else Qt.ArrowType.RightArrow
        )

    def set_title(self, title: str) -> None:
        """Update the collapsible section header title."""
        self.toggle_btn.setText(f"  {title}")

    def set_content_widget(self, widget: QWidget) -> None:
        """Add a child widget inside the collapsible body."""
        self.body_layout.addWidget(widget)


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

    def add_section(self, section: AccordionSection) -> None:
        """Insert a section before the trailing stretch."""
        idx = max(0, self._layout.count() - 1)
        self._layout.insertWidget(idx, section)
