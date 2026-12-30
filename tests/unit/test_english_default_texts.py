"""Every untranslated text is English; Spanish lives only in the Qt catalog."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[2] / "src" / "scientific_raw"
# A language names itself in its own language.
ALLOWED = {"Español"}
# Accented letters, or words that are frequent in messages and do not exist in English.
SPANISH = re.compile(
    r"[áéíóúñ¿¡]|(?i:\b(?:del|los|las|una|que|para|hay|falta|faltan|archivo|carta|parches?|receta|"
    r"perfil|salida|entrada|ruta|curva|ganancia|ajuste|lote|cargad[oa]|cargue|tarea|vista|ruido|"
    r"lente|objetivo|datos|imagen|inactivo|aplicado|cancelad[oa]|guardad[oa]|iniciad[oa]|pendiente|"
    r"modo|muestra|indique|espacio|algoritmo|intensidad|directorio|aplicar|consultar|autenticar|"
    r"verificar|ambos|ausentes?|duplicados|exclusivos|extremos|ficheros|finales|finitos|incoherentes?|"
    r"limpiar|modelo|niveles|nodos|ordenados|permitir|previos|recuento|referencia|muestras|"
    r"resaltados|sustituir|tonales|no se|sin (?:perfil|raw|datos))\b)"
)


def _literals(path: Path):
    """String literals of a module, without module and function docstrings.

    Class docstrings stay in: Pydantic publishes them in the JSON schemas the agent reads.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skipped = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                skipped.add(id(first.value))
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in skipped
        ):
            yield node.lineno, node.value


def test_no_spanish_literal_in_the_package():
    found = [
        f"{path.relative_to(PACKAGE).as_posix()}:{line}: {text!r}"
        for path in sorted(PACKAGE.rglob("*.py"))
        for line, text in _literals(path)
        if text not in ALLOWED and SPANISH.search(text)
    ]
    assert not found, (
        "Write these texts in English and translate GUI ones in the .ts:\n" + "\n".join(found)
    )


@pytest.mark.parametrize(
    ("lang", "expected"), [("en", "Not recommended: the curve"), ("es", "No recomendado: la curva")]
)
def test_window_advice_follows_the_interface_language(lang, expected):
    from PySide6.QtWidgets import QApplication

    from scientific_raw.gui import agent_texts
    from scientific_raw.i18n import get_translation_manager

    app = QApplication.instance() or QApplication([])
    manager = get_translation_manager()
    previous = manager.current_lang
    data = {
        "severity": "not_recommended",
        "ev_shift": 0.1,
        "delta_e_impact": {"mean_before": 0.5, "mean_curve": 1.25, "count": 24},
    }
    try:
        manager.apply_language(lang, app, persist=False)
        text = agent_texts.recommendation(data)
        assert text.startswith(expected)
        assert "(0.50 → 1.25" in text and "24" in text
    finally:
        manager.apply_language(previous, app, persist=False)
