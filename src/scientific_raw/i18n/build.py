"""CLI tool to synchronize Qt .ts translation catalogs and compile .qm binaries."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from scientific_raw.i18n.catalog import (
    DEFAULT_GUI_ROOT,
    DEFAULT_QM_DIR,
    DEFAULT_TS_PATH,
    compile_ts_to_qm,
    deduplicate_entries,
    extract_ui_entries,
    parse_ts_file,
    sync_ts_file,
    validate_extracted_entries,
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scientific_raw.i18n.build",
        description="Synchronize Qt .ts files from UI sources and compile .qm binaries.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate that code ui_ids, .ts translations, and .qm files are complete and synced.",
    )
    parser.add_argument("--ts", type=Path, default=DEFAULT_TS_PATH, help="Target .ts XML path.")
    parser.add_argument(
        "--qm",
        type=Path,
        default=DEFAULT_QM_DIR / "scientific_raw_es.qm",
        help="Compiled .qm output path.",
    )
    ns = parser.parse_args(argv)

    entries, scan_errors = extract_ui_entries(DEFAULT_GUI_ROOT)
    val_errors = validate_extracted_entries(entries)
    if scan_errors or val_errors:
        for err in [*scan_errors, *val_errors]:
            print(f"ERROR: {err}")
        return 1

    unique = deduplicate_entries(entries)
    translations = parse_ts_file(ns.ts)

    if ns.check:
        missing = [e.ui_id for e in unique if not translations.get(e.ui_id, "").strip()]
        if missing:
            print(f"ERROR: {len(missing)} untranslated ui_id(s) in {ns.ts}: {missing[:10]}")
            return 1
        extra = sorted(set(translations) - {e.ui_id for e in unique})
        if extra:
            print(f"ERROR: {len(extra)} stale translation key(s) in {ns.ts}: {extra[:10]}")
            return 1
        if not ns.qm.is_file():
            print(f"ERROR: compiled .qm missing at {ns.qm}")
            return 1
        print(f"OK: {len(unique)} ui_id entries synced and compiled ({ns.qm}).")
        return 0

    sync_ts_file(ns.ts, unique, translations, lang="es")
    compile_ts_to_qm(ns.ts, ns.qm)
    missing_after = [e.ui_id for e in unique if not translations.get(e.ui_id, "").strip()]
    print(
        f"Synced {len(unique)} ui_id entries to {ns.ts} and compiled {ns.qm} "
        f"(unfinished={len(missing_after)})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
