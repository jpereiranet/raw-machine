"""Draw the process of one run as a PDF to attach to a report. Needs PySide6.

Page one is the data flow: each result and the results or files it was computed from. Then come the
steps in time order and the detail of every result. Nothing here is absent from ``console.jsonl``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPageLayout,
    QPageSize,
    QPainter,
    QPdfWriter,
    QPen,
    QPolygonF,
)

from metron_evidence.crate import ReportContext
from metron_evidence.reader import Record
from metron_evidence.steps import build_steps, latest_results

_TEXT = {
    "en": {
        "title": "Process workflow",
        "run": "Run",
        "app": "Application",
        "started": "Started (UTC)",
        "digest": "SHA-256 of console.jsonl",
        "partial": "PARTIAL evidence",
        "flow": "Data flow",
        "legend": "Each arrow goes from a file or result to what was computed from it. "
        "§ numbers refer to the detail sections.",
        "file": "File",
        "from": "from",
        "version": "version",
        "empty": "No result was recorded in this run.",
        "summary": "Delta E 2000 by model",
        "model": "Model",
        "steps": "Steps in time order",
        "step": "Step",
        "outcome": "Outcome",
        "seconds": "Seconds",
        "decision": "Manual decision",
        "success": "completed",
        "failure": "FAILED",
        "cancelled": "cancelled",
        "continued": "continues",
        "running": "not finished",
        "detail": "Detail of results",
        "files": "Files",
        "input": "Input",
        "output": "Output",
        "none": "None recorded.",
        "page": "Page",
    },
    "es": {
        "title": "Flujo del proceso",
        "run": "Ejecución",
        "app": "Aplicación",
        "started": "Inicio (UTC)",
        "digest": "SHA-256 de console.jsonl",
        "partial": "Evidencia PARCIAL",
        "flow": "Flujo de datos",
        "legend": "Cada flecha va de un fichero o resultado a lo que se calculó con él. "
        "Los números § remiten al detalle.",
        "file": "Fichero",
        "from": "de",
        "version": "versión",
        "empty": "No se registró ningún resultado en esta ejecución.",
        "summary": "Delta E 2000 por modelo",
        "model": "Modelo",
        "steps": "Pasos en orden temporal",
        "step": "Paso",
        "outcome": "Resultado",
        "seconds": "Segundos",
        "decision": "Decisión manual",
        "success": "completado",
        "failure": "FALLIDO",
        "cancelled": "cancelado",
        "continued": "continúa",
        "running": "sin terminar",
        "detail": "Detalle de resultados",
        "files": "Ficheros",
        "input": "Entrada",
        "output": "Salida",
        "none": "Ninguno registrado.",
        "page": "Página",
    },
}
_FILLS = {
    "file": "#e3f0fb",
    "model": "#fdf0dc",
    "validation": "#e4f4e4",
    "profile": "#e4f4e4",
}
_BOX_WIDTH = 220.0
_GAP = 18.0


class _Page:
    """A cursor that moves down the pages of a PDF, in units of 1/96 inch."""

    MARGIN = 48.0
    FOOT = 36.0

    def __init__(self, writer: QPdfWriter, words: Mapping[str, str]) -> None:
        self.writer = writer
        self.words = words
        self.painter = QPainter(writer)
        self.width = float(writer.width())
        self.height = float(writer.height())
        self.y = self.MARGIN
        self.number = 1
        self._foot()

    @property
    def inner(self) -> float:
        return self.width - 2 * self.MARGIN

    @property
    def bottom(self) -> float:
        return self.height - self.FOOT - 8

    def _foot(self) -> None:
        self.font(8, colour="#666666")
        self.painter.drawText(
            QRectF(self.MARGIN, self.height - self.FOOT, self.inner, 14),
            Qt.AlignmentFlag.AlignRight,
            f"{self.words['page']} {self.number}",
        )

    def new_page(self) -> None:
        self.writer.newPage()
        self.number += 1
        self.y = self.MARGIN
        self._foot()

    def room(self, needed: float) -> bool:
        """Start a new page if ``needed`` does not fit; say whether it did."""
        if self.y + needed <= self.bottom:
            return False
        self.new_page()
        return True

    def font(self, size: float, *, bold: bool = False, colour: str = "#111111") -> None:
        font = QFont("Arial")
        font.setPointSizeF(size)
        font.setBold(bold)
        self.painter.setFont(font)
        self.painter.setPen(QColor(colour))

    def text(
        self,
        value: str,
        size: float = 9,
        *,
        bold: bool = False,
        colour: str = "#111111",
        space: float = 3,
    ) -> None:
        self.font(size, bold=bold, colour=colour)
        flags = Qt.TextFlag.TextWordWrap | Qt.TextFlag.TextWrapAnywhere
        metrics = QFontMetricsF(self.painter.font(), self.writer)
        area = metrics.boundingRect(QRectF(0, 0, self.inner, 10000), int(flags), value)
        self.room(area.height())
        self.font(size, bold=bold, colour=colour)
        box = QRectF(self.MARGIN, self.y, self.inner, area.height())
        self.painter.drawText(box, int(flags), value)
        self.y += area.height() + space

    def line(
        self,
        value: str,
        rect: QRectF,
        size: float,
        *,
        bold: bool = False,
        align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignCenter,
    ) -> None:
        """One line, cut in the middle if it is too long."""
        self.font(size, bold=bold)
        metrics = QFontMetricsF(self.painter.font(), self.writer)
        shown = metrics.elidedText(value, Qt.TextElideMode.ElideMiddle, rect.width())
        self.painter.drawText(rect, align, shown)

    def table(
        self, columns: Sequence[str], rows: Sequence[Sequence[Any]], first: float = 1.6
    ) -> None:
        """A grid whose header is repeated on every page; the first column is wider."""
        if not columns:
            return
        unit = self.inner / (len(columns) - 1 + first)
        widths = [unit * first] + [unit] * (len(columns) - 1)

        def row(cells: Sequence[Any], *, header: bool = False) -> None:
            x = self.MARGIN
            if header:
                self.painter.fillRect(QRectF(x, self.y, self.inner, 13), QColor("#eeeeee"))
            for cell, width in zip(cells, widths, strict=False):
                shown = f"{cell:.4g}" if isinstance(cell, float) else str(cell)
                self.line(
                    shown if cell is not None else "",
                    QRectF(x + 2, self.y, width - 4, 13),
                    7.5,
                    bold=header,
                    align=Qt.AlignmentFlag.AlignLeft,
                )
                x += width
            self.y += 13

        self.room(39)
        row(columns, header=True)
        for cells in rows:
            if self.room(13):
                row(columns, header=True)
            row(cells)
        self.y += 8


def _ranges(numbers: Sequence[int]) -> str:
    """``[8, 9, 10, 12]`` as ``§8-10, §12``."""
    runs: list[list[int]] = []
    for number in sorted(set(numbers)):
        if runs and number == runs[-1][1] + 1:
            runs[-1][1] = number
        else:
            runs.append([number, number])
    return ", ".join(f"§{a}" if a == b else f"§{a}-{b}" for a, b in runs)


def _delta_e_rows(validations: Sequence[Mapping[str, Any]], keys: Sequence[str]) -> list[list[Any]]:
    return [
        [r["name"], *(r["values"].get(f"validation.delta_e00.{k}") for k in keys)]
        for r in validations
    ]


def _files(records: Sequence[Record]) -> dict[str, dict[str, Any]]:
    return {
        str(r.attributes["metron.file.sha256"]): r.attributes
        for r in records
        if "metron.file.sha256" in r.attributes
    }


def flow_layers(
    results: Sequence[Mapping[str, Any]], files: Mapping[str, Mapping[str, Any]]
) -> list[list[dict[str, Any]]]:
    """Nodes of the drawing by depth: a node is one row below the deepest thing it uses."""
    nodes: dict[str, dict[str, Any]] = {}
    depth: dict[str, int] = {}
    for result in results:
        for source in result["sources"]:
            digest = source.removeprefix("file:")
            if source.startswith("file:") and digest in files and source not in nodes:
                nodes[source] = {
                    "id": source,
                    "kind": "file",
                    "title": str(files[digest]["metron.file.name"]),
                    "headline": [["SHA-256", f"{digest[:16]}…"]],
                    "sources": [],
                }
    for result in results:
        nodes[result["id"]] = dict(result)

    def level(identifier: str, seen: frozenset[str] = frozenset()) -> int:
        if identifier not in depth:
            parents = [p for p in nodes[identifier]["sources"] if p in nodes and p not in seen]
            depth[identifier] = 1 + max(
                (level(p, seen | {identifier}) for p in parents), default=-1
            )
        return depth[identifier]

    layers: dict[int, list[dict[str, Any]]] = {}
    for identifier, node in nodes.items():
        layers.setdefault(level(identifier), []).append(node)
    # A wide layer is split so that its boxes stay readable.
    return [
        layers[key][start : start + 3]
        for key in sorted(layers)
        for start in range(0, len(layers[key]), 3)
    ]


def _box_height(node: Mapping[str, Any]) -> float:
    return 34 + 11 * min(len(node["headline"]), 5)


def _draw_flow(
    page: _Page, layers: list[list[dict[str, Any]]], sections: Mapping[str, int]
) -> None:
    painter = page.painter
    width = 3 * _BOX_WIDTH + 2 * _GAP
    height = sum(max(_box_height(n) for n in layer) + 30 for layer in layers)
    scale = min(1.0, page.inner / width, (page.bottom - page.y) / height)
    painter.save()
    painter.translate(page.width / 2 - width * scale / 2, page.y)
    painter.scale(scale, scale)
    places: dict[str, QRectF] = {}
    y = 0.0
    for layer in layers:
        used = len(layer) * _BOX_WIDTH + (len(layer) - 1) * _GAP
        x = (width - used) / 2
        for node in layer:
            places[node["id"]] = QRectF(x, y, _BOX_WIDTH, _box_height(node))
            x += _BOX_WIDTH + _GAP
        y += max(_box_height(n) for n in layer) + 30
    # Arrows first: the boxes are drawn over whatever they cross.
    for layer in layers:
        for node in layer:
            end = places[node["id"]]
            for source in node["sources"]:
                if source not in places:
                    continue
                start = places[source]
                a = QPointF(start.center().x(), start.bottom())
                b = QPointF(end.center().x(), end.top())
                painter.setPen(QPen(QColor("#8a8a8a"), 1))
                painter.drawLine(a, b)
                painter.setBrush(QColor("#8a8a8a"))
                painter.drawPolygon(QPolygonF([b, b + QPointF(-3.5, -7), b + QPointF(3.5, -7)]))
    for layer in layers:
        for node in layer:
            rect = places[node["id"]]
            painter.setPen(QPen(QColor("#555555"), 1))
            painter.setBrush(QColor(_FILLS.get(node["kind"], "#f4f4f4")))
            painter.drawRoundedRect(rect, 5, 5)
            title = node["title"]
            if node["id"] in sections:
                title = f"§{sections[node['id']]}  {title}"
            inner = rect.adjusted(6, 4, -6, -4)
            page.line(title, QRectF(inner.left(), inner.top(), inner.width(), 14), 8.5, bold=True)
            for row, (label, value) in enumerate(node["headline"][:5]):
                shown = f"{value:.4g}" if isinstance(value, float) else str(value)
                area = QRectF(inner.left(), inner.top() + 17 + 11 * row, inner.width(), 11)
                page.line(f"{label}: {shown}", area, 7.5)
    painter.restore()
    page.y += height * scale


def render_workflow_pdf(
    context: ReportContext,
    *,
    language: str = "en",
    titles: Mapping[str, str] | None = None,
) -> bytes:
    """The PDF of one run: data flow, ΔE by model, steps, then each result in full."""
    words = _TEXT.get(language, _TEXT["en"])
    titles = titles or {}
    records = context.records
    results = latest_results(records)
    files = _files(records)
    sections = {result["id"]: number for number, result in enumerate(results, 1)}

    def name_of(result: Mapping[str, Any]) -> str:
        label = titles.get(str(result["kind"]))
        return f"{label} {result['name']}".strip() if label else str(result["title"])

    for result in results:
        result["title"] = name_of(result)

    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    writer = QPdfWriter(buffer)
    writer.setResolution(96)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QPageLayout().margins())
    writer.setTitle(words["title"])
    page = _Page(writer, words)
    try:
        started = datetime.fromtimestamp(records[0].time_unix_nano / 1e9, tz=UTC)
        app = context.resource.get("service.name", "")
        version = context.resource.get("service.version", "")
        page.text(words["title"], 16, bold=True, space=6)
        page.text(f"{words['app']}: {app} {version}")
        page.text(f"{words['run']}: {records[0].attributes['metron.run.id']}")
        page.text(f"{words['started']}: {started:%Y-%m-%d %H:%M:%S}")
        page.text(f"{words['digest']}: {context.console_sha256}", 8)
        _, partial, reasons = context.description.partition("PARTIAL: ")
        if partial:
            page.text(f"{words['partial']}: {reasons}", 8, colour="#8a4b00")
        page.y += 6
        page.text(words["flow"], 12, bold=True)
        page.text(words["legend"], 8, colour="#666666", space=10)
        if results:
            _draw_flow(page, flow_layers(results, files), sections)
        else:
            page.text(words["empty"])

        page.new_page()
        validations = [r for r in results if r["kind"] == "validation"]
        if validations:
            page.text(words["summary"], 12, bold=True, space=6)
            keys = ["mean", "median", "p95", "max"]
            page.table([words["model"], *keys], _delta_e_rows(validations, keys))

        page.text(words["steps"], 12, bold=True, space=6)
        rows = []
        for step in build_steps(records):
            seconds = (step.end_ns - step.start_ns) / 1e9 if step.end_ns else None
            label = titles.get(step.name, step.name)
            if step.decision:
                label = f"{words['decision']}: {label}"
            produced = _ranges([sections[x["id"]] for x in step.results if x["id"] in sections])
            rows.append(
                [
                    label,
                    words.get(step.outcome, step.outcome),
                    round(seconds, 1) if seconds is not None and not step.decision else "",
                    produced,
                ]
            )
        page.table([words["step"], words["outcome"], words["seconds"], "§"], rows, first=3.0)
        for step in build_steps(records):
            for message in [*step.errors, *step.warnings]:
                page.text(f"{titles.get(step.name, step.name)}: {message}", 7.5, colour="#8a4b00")

        page.y += 8
        page.text(words["detail"], 13, bold=True, space=8)
        for result in results:
            page.room(80)
            title = f"§{sections[result['id']]}  {result['title']}"
            if result["version"] > 1:
                title += f"  ({words['version']} {result['version']})"
            page.text(title, 11, bold=True)
            sources = [
                str(files[s[5:]]["metron.file.name"])
                if s.startswith("file:")
                else f"§{sections[s]}"
                for s in result["sources"]
                if s in sections or s[5:] in files
            ]
            if sources:
                page.text(f"{words['from']}: {', '.join(sources)}", 8, colour="#666666")
            for key, value in result["values"].items():
                page.text(f"{key}: {value}", 7.5, space=1)
            page.y += 4
            for table in result["tables"]:
                page.room(52)
                page.text(table["name"], 8.5, bold=True)
                page.table(table["columns"], table["rows"])

        page.room(60)
        page.text(words["files"], 12, bold=True, space=6)
        for digest, attributes in files.items():
            role = words[str(attributes["metron.file.role"])]
            page.text(
                f"{role}: {attributes['metron.file.name']} ({attributes['metron.file.size']} B)",
                space=0,
            )
            page.text(f"SHA-256 {digest}", 7.5, colour="#555555")
        if not files:
            page.text(words["none"])
    finally:
        page.painter.end()
        buffer.close()
    return bytes(data.data())
