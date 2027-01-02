"""Runtime Qt Linguist translator management and canonical ui_id translation helpers."""

from __future__ import annotations

import json
import logging
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from PySide6.QtCore import QCoreApplication, QSettings, QTranslator

logger = logging.getLogger(__name__)

DEFAULT_LANG = "en"
SUPPORTED_LANGS: tuple[str, ...] = ("en", "es")
LANGUAGE_LABELS: dict[str, str] = {
    "en": "English",
    "es": "Español",
}

_SETTINGS_ORG = "MetronLab"
_SETTINGS_APP = "ScientificRaw"
_SETTINGS_KEY = "ui/language"
_ENV_VAR = "SCIENTIFIC_RAW_LANG"

_PKG_QM_DIR = Path(__file__).resolve().parents[1] / "resources" / "i18n"
_REPO_QM_DIR = Path(__file__).resolve().parents[3] / "resources" / "i18n"


def normalize_lang(lang: str | None) -> str:
    """Normalize a requested language tag to a supported language code."""
    if not lang:
        return DEFAULT_LANG
    cleaned = lang.strip().lower().replace("_", "-")
    base = cleaned.split("-", 1)[0]
    if base in SUPPORTED_LANGS:
        return base
    raise ValueError(
        f"Unsupported language '{lang}'. Supported languages: {', '.join(SUPPORTED_LANGS)}"
    )


class UiText(str):
    """A console message or task name that remembers its key, English template and values.

    It behaves as the shown text. ``format`` keeps them; any other derived string is a plain ``str``.
    """

    ui_id: str
    source: str
    params: dict[str, Any]

    def __new__(cls, text: str, ui_id: str, source: str, params: dict[str, Any]) -> UiText:
        message = super().__new__(cls, text)
        message.ui_id, message.source, message.params = ui_id, source, params
        return message

    def format(self, *args: Any, **kwargs: Any) -> UiText:
        shown = str.format(self, *args, **kwargs)
        return UiText(shown, self.ui_id, self.source, {**self.params, **kwargs})

    def __reduce__(self) -> tuple[type[UiText], tuple[str, str, str, dict[str, Any]]]:
        return type(self), (str(self), self.ui_id, self.source, self.params)

    def english(self) -> str:
        try:
            return self.source.format(**self.params) if self.params else self.source
        except (KeyError, IndexError, ValueError, TypeError):
            return self.source


@lru_cache(maxsize=1)
def _recorded_keys() -> frozenset[str]:
    """The keys of the event catalogue: only those keep their identity."""
    catalogue = Path(__file__).resolve().parents[1] / "events.json"
    events = json.loads(catalogue.read_text(encoding="utf-8"))["events"]
    # The parameter change is recorded from the state; its key says which message to skip.
    return frozenset(entry["ui_id"] for entry in events) | {"log.param_changed"}


def tr_ui(context: str, ui_id: str, en_text: str, /, **kwargs: Any) -> str:
    """Translate canonical English UI text keyed by its unambiguous ``ui_id``."""
    text = _translate(context, ui_id, en_text, kwargs)
    return UiText(text, ui_id, en_text, kwargs) if ui_id in _recorded_keys() else text


def _translate(context: str, ui_id: str, en_text: str, kwargs: dict[str, Any]) -> str:
    translated = QCoreApplication.translate(context, en_text, ui_id)
    if not kwargs:
        return translated
    try:
        return translated.format(**kwargs)
    except (KeyError, IndexError, ValueError):
        return en_text.format(**kwargs)


def bind_ui_id(widget: Any, ui_id: str) -> Any:
    """Attach a canonical ``ui_id`` Qt dynamic property onto a widget or QAction."""
    if hasattr(widget, "setProperty"):
        widget.setProperty("ui_id", ui_id)
    return widget


def resolve_qm_path(lang: str, qm_dir: Path | None = None) -> Path | None:
    """Find the compiled Qt ``.qm`` catalog for ``lang`` if present on disk."""
    norm = normalize_lang(lang)
    if norm == DEFAULT_LANG:
        return None
    filename = f"scientific_raw_{norm}.qm"
    candidates = (
        [qm_dir / filename]
        if qm_dir is not None
        else [_PKG_QM_DIR / filename, _REPO_QM_DIR / filename]
    )
    for path in candidates:
        if path.is_file():
            return path
    return None


class TranslationManager:
    """Coordinates active QTranslator installation and persisted language preference."""

    def __init__(self, *, qm_dir: Path | None = None) -> None:
        self._qm_dir = qm_dir
        self._current_lang: str = DEFAULT_LANG
        self._translator: QTranslator | None = None

    @property
    def current_lang(self) -> str:
        return self._current_lang

    def resolve_initial_language(self, cli_lang: str | None = None) -> str:
        """Determine startup language from CLI flag, environment variable, or QSettings."""
        if cli_lang is not None and cli_lang.strip():
            return normalize_lang(cli_lang)
        env_val = os.environ.get(_ENV_VAR)
        if env_val is not None and env_val.strip():
            return normalize_lang(env_val)
        settings = QSettings(_SETTINGS_ORG, _SETTINGS_APP)
        saved = settings.value(_SETTINGS_KEY, DEFAULT_LANG)
        try:
            return normalize_lang(str(saved) if saved is not None else DEFAULT_LANG)
        except ValueError:
            return DEFAULT_LANG

    def apply_language(
        self,
        lang: str,
        app: QCoreApplication | None = None,
        *,
        persist: bool = True,
        require_qm: bool = True,
    ) -> str:
        """Install or clear the QTranslator for ``lang``, triggering LanguageChange."""
        target = normalize_lang(lang)
        qt_app = app if app is not None else QCoreApplication.instance()

        if qt_app is not None and self._translator is not None:
            qt_app.removeTranslator(self._translator)
            self._translator = None

        if target != DEFAULT_LANG:
            qm_path = resolve_qm_path(target, qm_dir=self._qm_dir)
            if qm_path is None:
                msg = f"Missing compiled Qt translation catalog for '{target}'"
                if require_qm:
                    raise FileNotFoundError(msg)
                logger.warning("%s; falling back to canonical '%s'", msg, DEFAULT_LANG)
            elif qt_app is not None:
                translator = QTranslator(qt_app)
                if not translator.load(str(qm_path)):
                    raise RuntimeError(f"Failed to load Qt translation file: {qm_path}")
                if not qt_app.installTranslator(translator):
                    raise RuntimeError(f"Failed to install Qt translator for '{target}'")
                self._translator = translator

        self._current_lang = target
        if persist:
            settings = QSettings(_SETTINGS_ORG, _SETTINGS_APP)
            settings.setValue(_SETTINGS_KEY, target)
            settings.sync()
        return target


_GLOBAL_MANAGER = TranslationManager()


def get_translation_manager() -> TranslationManager:
    """Return the process-wide TranslationManager singleton."""
    return _GLOBAL_MANAGER
