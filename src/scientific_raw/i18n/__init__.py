"""Internationalization helpers and Qt Linguist catalog utilities for Scientific RAW."""

from scientific_raw.i18n.translator import (
    DEFAULT_LANG,
    LANGUAGE_LABELS,
    SUPPORTED_LANGS,
    TranslationManager,
    bind_ui_id,
    get_translation_manager,
    normalize_lang,
    resolve_qm_path,
    tr_ui,
)

__all__ = [
    "DEFAULT_LANG",
    "LANGUAGE_LABELS",
    "SUPPORTED_LANGS",
    "TranslationManager",
    "bind_ui_id",
    "get_translation_manager",
    "normalize_lang",
    "resolve_qm_path",
    "tr_ui",
]
