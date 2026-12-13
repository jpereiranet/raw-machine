"""Qt TS XML generation, pyside6-lrelease compilation, and MCP ui_catalog export."""

from __future__ import annotations

import ast
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scientific_raw.i18n.translator import DEFAULT_LANG, SUPPORTED_LANGS

UI_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$")

_REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_GUI_ROOT = _REPO_ROOT / "src" / "scientific_raw" / "gui"
DEFAULT_TS_PATH = _REPO_ROOT / "resources" / "i18n" / "scientific_raw_es.ts"
DEFAULT_QM_DIR = _REPO_ROOT / "src" / "scientific_raw" / "resources" / "i18n"


@dataclass(frozen=True, slots=True)
class UiCatalogEntry:
    """One extracted translatable UI element or message tied to a canonical ui_id."""

    ui_id: str
    context: str
    stage_key: str
    kind: str
    label_en: str
    source_file: str
    line: int


def infer_stage_and_kind(ui_id: str) -> tuple[str, str]:
    """Derive ``(stage_key, kind)`` consistently from a dotted ``ui_id``."""
    parts = ui_id.split(".")
    stage_key = parts[0]
    leaf = parts[-1]
    if "tooltip" in parts or leaf.startswith("tooltip"):
        return stage_key, "tooltip"
    if leaf.startswith("tab_") or "tab" in parts[:-1]:
        return stage_key, "tab"
    if leaf.startswith("action_") or "menu" in parts:
        return stage_key, "menu_action"
    if leaf.startswith("opt_") or any(p.startswith("opt_") for p in parts):
        return stage_key, "option_label"
    if leaf.startswith("col_"):
        return stage_key, "column_header"
    if leaf.endswith(("_btn", "_button")):
        return stage_key, "action_button"
    if leaf.endswith(("_chk", "_check")):
        return stage_key, "checkbox"
    if leaf.endswith("_radio"):
        return stage_key, "radio_button"
    if leaf.endswith("_combo"):
        return stage_key, "combo_box"
    if leaf.endswith("_spin"):
        return stage_key, "spin_box"
    if leaf.endswith("_edit"):
        return stage_key, "text_input"
    if leaf.endswith(("_group", "_box")):
        return stage_key, "group_box"
    if leaf.endswith("_table"):
        return stage_key, "table"
    if leaf.endswith("_tree"):
        return stage_key, "tree"
    if leaf.startswith(("status_", "msg_", "err_", "warn_")):
        return stage_key, "status_message"
    if leaf.startswith("title_") or leaf == "window_title":
        return stage_key, "window_title"
    if leaf.startswith("placeholder_"):
        return stage_key, "placeholder"
    return stage_key, "label"


def _collect_module_str_consts(tree: ast.Module) -> dict[str, str]:
    """Collect module-level string constant assignments such as ``_CTX = 'MainWindow'``."""
    consts: dict[str, str] = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            target = stmt.targets[0]
            if (
                isinstance(target, ast.Name)
                and isinstance(stmt.value, ast.Constant)
                and isinstance(stmt.value.value, str)
            ):
                consts[target.id] = stmt.value.value
        elif (
            isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.target, ast.Name)
            and isinstance(stmt.value, ast.Constant)
            and isinstance(stmt.value.value, str)
        ):
            consts[stmt.target.id] = stmt.value.value
    return consts


def _literal_str(node: ast.AST | None, consts: Mapping[str, str] | None = None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if consts and isinstance(node, ast.Name) and node.id in consts:
        return consts[node.id]
    return None


def _is_tr_ui_call(node: ast.Call) -> bool:
    if isinstance(node.func, ast.Name):
        return node.func.id == "tr_ui"
    if isinstance(node.func, ast.Attribute):
        return node.func.attr == "tr_ui"
    return False


def _is_qcore_translate_call(node: ast.Call) -> bool:
    return (
        isinstance(node.func, ast.Attribute)
        and node.func.attr == "translate"
        and (
            (isinstance(node.func.value, ast.Name) and node.func.value.id == "QCoreApplication")
            or (
                isinstance(node.func.value, ast.Attribute)
                and node.func.value.attr == "QCoreApplication"
            )
        )
    )


def extract_ui_entries(
    gui_root: Path = DEFAULT_GUI_ROOT,
) -> tuple[list[UiCatalogEntry], list[str]]:
    """Scan Python UI modules for ``tr_ui`` and ``QCoreApplication.translate`` calls."""
    entries: list[UiCatalogEntry] = []
    scan_errors: list[str] = []

    for py_file in sorted(gui_root.rglob("*.py")):
        rel_path = py_file.relative_to(gui_root).as_posix()
        source = py_file.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(py_file))
        mod_consts = _collect_module_str_consts(tree)

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if _is_tr_ui_call(node):
                kw = {k.arg: k.value for k in node.keywords if k.arg is not None}
                ctx_node = node.args[0] if len(node.args) > 0 else kw.get("context")
                uid_node = node.args[1] if len(node.args) > 1 else kw.get("ui_id")
                en_node = node.args[2] if len(node.args) > 2 else kw.get("en_text")
                ctx = _literal_str(ctx_node, mod_consts)
                uid = _literal_str(uid_node)
                en_text = _literal_str(en_node)
                if ctx is None or uid is None or en_text is None:
                    scan_errors.append(
                        f"{rel_path}:{node.lineno}: non-literal argument in tr_ui() call"
                    )
                    continue
                stage_key, kind = infer_stage_and_kind(uid)
                entries.append(
                    UiCatalogEntry(
                        ui_id=uid,
                        context=ctx,
                        stage_key=stage_key,
                        kind=kind,
                        label_en=en_text,
                        source_file=rel_path,
                        line=node.lineno,
                    )
                )
            elif _is_qcore_translate_call(node):
                ctx = _literal_str(node.args[0] if len(node.args) > 0 else None, mod_consts)
                en_text = _literal_str(node.args[1] if len(node.args) > 1 else None)
                uid = _literal_str(node.args[2] if len(node.args) > 2 else None)
                if uid is None:
                    scan_errors.append(
                        f"{rel_path}:{node.lineno}: QCoreApplication.translate() missing "
                        "string ui_id disambiguation (3rd argument)"
                    )
                    continue
                if ctx is None or en_text is None:
                    scan_errors.append(
                        f"{rel_path}:{node.lineno}: non-literal argument in "
                        "QCoreApplication.translate()"
                    )
                    continue
                stage_key, kind = infer_stage_and_kind(uid)
                entries.append(
                    UiCatalogEntry(
                        ui_id=uid,
                        context=ctx,
                        stage_key=stage_key,
                        kind=kind,
                        label_en=en_text,
                        source_file=rel_path,
                        line=node.lineno,
                    )
                )

    entries.sort(key=lambda e: (e.ui_id, e.source_file, e.line))
    return entries, scan_errors


def validate_extracted_entries(entries: Sequence[UiCatalogEntry]) -> list[str]:
    """Validate ui_id format, non-empty canonical text, and uniqueness across contexts."""
    errors: list[str] = []
    by_uid: dict[str, UiCatalogEntry] = {}

    for entry in entries:
        if not UI_ID_PATTERN.match(entry.ui_id):
            errors.append(
                f"{entry.source_file}:{entry.line}: invalid ui_id '{entry.ui_id}' "
                "(must match <scope>.<element_key>)"
            )
        if not entry.label_en.strip():
            errors.append(
                f"{entry.source_file}:{entry.line}: empty canonical English text "
                f"for '{entry.ui_id}'"
            )
        prev = by_uid.get(entry.ui_id)
        if prev is not None and (prev.context != entry.context or prev.label_en != entry.label_en):
            errors.append(
                f"duplicate conflicting ui_id '{entry.ui_id}': "
                f"{prev.source_file}:{prev.line} ({prev.context!r}, {prev.label_en!r}) vs "
                f"{entry.source_file}:{entry.line} ({entry.context!r}, {entry.label_en!r})"
            )
        else:
            by_uid[entry.ui_id] = entry

    return errors


def deduplicate_entries(entries: Sequence[UiCatalogEntry]) -> list[UiCatalogEntry]:
    """Return unique entries keyed by ``ui_id`` in sorted deterministic order."""
    seen: dict[str, UiCatalogEntry] = {}
    for entry in sorted(entries, key=lambda e: (e.ui_id, e.source_file, e.line)):
        if entry.ui_id not in seen:
            seen[entry.ui_id] = entry
    return list(seen.values())


def parse_ts_file(ts_path: Path) -> dict[str, str]:
    """Read a Qt Linguist ``.ts`` XML file into a ``{ui_id: translated_text}`` map."""
    if not ts_path.is_file():
        return {}
    tree = ET.parse(ts_path)
    root = tree.getroot()
    out: dict[str, str] = {}
    for ctx_el in root.findall("context"):
        for msg_el in ctx_el.findall("message"):
            comment_el = msg_el.find("comment")
            trans_el = msg_el.find("translation")
            if comment_el is None or comment_el.text is None or trans_el is None:
                continue
            if trans_el.attrib.get("type") == "unfinished":
                continue
            uid = comment_el.text.strip()
            text = "".join(trans_el.itertext())
            if uid and text:
                out[uid] = text
    return out


def sync_ts_file(
    ts_path: Path,
    entries: Sequence[UiCatalogEntry],
    translations: Mapping[str, str],
    *,
    lang: str = "es",
) -> Path:
    """Write a deterministic Qt Linguist ``.ts`` XML file from extracted entries."""
    unique_entries = deduplicate_entries(entries)
    by_context: dict[str, list[UiCatalogEntry]] = defaultdict(list)
    for entry in unique_entries:
        by_context[entry.context].append(entry)

    root = ET.Element("TS", {"version": "2.1", "language": lang})
    for context in sorted(by_context):
        ctx_el = ET.SubElement(root, "context")
        name_el = ET.SubElement(ctx_el, "name")
        name_el.text = context
        for entry in sorted(by_context[context], key=lambda e: e.ui_id):
            msg_el = ET.SubElement(ctx_el, "message")
            loc_el = ET.SubElement(msg_el, "location")
            loc_el.set("filename", f"../../src/scientific_raw/gui/{entry.source_file}")
            loc_el.set("line", str(entry.line))
            src_el = ET.SubElement(msg_el, "source")
            src_el.text = entry.label_en
            cmt_el = ET.SubElement(msg_el, "comment")
            cmt_el.text = entry.ui_id
            tr_el = ET.SubElement(msg_el, "translation")
            tr_text = translations.get(entry.ui_id, "")
            if tr_text:
                tr_el.text = tr_text
            else:
                tr_el.set("type", "unfinished")
                tr_el.text = ""

    ET.indent(root, space="  ")
    ts_path.parent.mkdir(parents=True, exist_ok=True)
    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    ts_path.write_bytes(xml_bytes + b"\n")
    return ts_path


def find_lrelease_executable() -> Path | None:
    """Locate ``pyside6-lrelease`` inside the active Python environment or PATH."""
    py_dir = Path(sys.executable).resolve().parent
    candidates = [
        py_dir / "Scripts" / "pyside6-lrelease.exe",
        py_dir / "pyside6-lrelease.exe",
        py_dir / "bin" / "pyside6-lrelease",
        py_dir / "pyside6-lrelease",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    which_hit = shutil.which("pyside6-lrelease")
    return Path(which_hit) if which_hit else None


def compile_ts_to_qm(ts_path: Path, qm_path: Path) -> Path:
    """Compile a Qt Linguist ``.ts`` file to binary ``.qm`` using ``pyside6-lrelease``."""
    exe = find_lrelease_executable()
    if exe is None:
        raise FileNotFoundError(
            "Could not find 'pyside6-lrelease' in active Python environment or PATH."
        )
    qm_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [str(exe), str(ts_path), "-qm", str(qm_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"pyside6-lrelease failed ({proc.returncode}): {proc.stderr or proc.stdout}"
        )
    return qm_path


def build_ui_catalog(
    *,
    gui_root: Path = DEFAULT_GUI_ROOT,
    ts_dir: Path | None = None,
    tool_targets: Mapping[str, tuple[str, str | None]] | None = None,
    supported_langs: Sequence[str] = SUPPORTED_LANGS,
) -> dict[str, Any]:
    """Build the Metron manifest ``ui_catalog`` dict from code entries and ``.ts`` files."""
    resolved_ts_dir = ts_dir or DEFAULT_TS_PATH.parent
    raw_entries, scan_errors = extract_ui_entries(gui_root)
    val_errors = validate_extracted_entries(raw_entries)
    if scan_errors or val_errors:
        joined = "; ".join([*scan_errors, *val_errors])
        raise ValueError(f"UI extraction/validation errors: {joined}")

    unique_entries = deduplicate_entries(raw_entries)
    translations_by_lang: dict[str, dict[str, str]] = {}
    for lang in supported_langs:
        if lang == DEFAULT_LANG:
            continue
        ts_path = resolved_ts_dir / f"scientific_raw_{lang}.ts"
        translations_by_lang[lang] = parse_ts_file(ts_path)

    tools_by_ui_id: dict[str, list[str]] = defaultdict(list)
    if tool_targets is not None:
        for tool_name, (_stage_key, element_id) in sorted(tool_targets.items()):
            if element_id:
                tools_by_ui_id[element_id].append(tool_name)

    elements: list[dict[str, Any]] = []
    for entry in unique_entries:
        trans_map: dict[str, str] = {}
        for lang, lang_dict in translations_by_lang.items():
            if entry.ui_id in lang_dict:
                trans_map[lang] = lang_dict[entry.ui_id]
        elem: dict[str, Any] = {
            "ui_id": entry.ui_id,
            "context": entry.context,
            "stage_key": entry.stage_key,
            "kind": entry.kind,
            "label_en": entry.label_en,
            "translations": trans_map,
        }
        linked = sorted(tools_by_ui_id.get(entry.ui_id, []))
        if linked:
            elem["mcp_tools"] = linked
        elements.append(elem)

    return {
        "default_lang": DEFAULT_LANG,
        "supported_langs": list(supported_langs),
        "elements": elements,
    }
