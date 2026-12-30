"""Fail on type errors that are not in the recorded baseline.

The package carries a known mypy debt (``tools/mypy_baseline.json``). This gate runs
mypy with the project configuration and fails only on what is new, so the debt can
shrink but not grow. Errors are identified by file, code and message, never by line.

The main window and the agent controller are one class each, written in several
modules. mypy checks every part on its own and reports what another part defines as
missing; those are checked here against the composed class instead, so a misspelt
``self.`` name still fails.

    python tools/mypy_gate.py            # check
    python tools/mypy_gate.py --update   # record the current errors as the baseline
"""

from __future__ import annotations

import argparse
import ast
import inspect
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / "tools" / "mypy_baseline.json"
ERROR_LINE = re.compile(r"^(?P<file>.+?):\d+: error: (?P<message>.*?)\s+\[(?P<code>[\w-]+)\]$")
MISSING_ATTRIBUTE = re.compile(r'^"(?P<owner>\w+)" has no attribute "(?P<name>\w+)"')


def composed_names() -> dict[str, set[str]]:
    """For every part of a composed class, the names the whole class provides."""
    sys.path.insert(0, str(ROOT / "src"))
    from scientific_raw.gui.main_window import ScientificRawMainWindow
    from scientific_raw.mcp.controller import ScientificRawAgentController

    parts: dict[str, set[str]] = {}
    for composed in (ScientificRawMainWindow, ScientificRawAgentController):
        own = [k for k in composed.__mro__ if k.__module__.startswith("scientific_raw.")]
        names = set(dir(composed))
        for klass in own:
            tree = ast.parse(inspect.getsource(klass).lstrip())
            names.update(
                node.attr
                for node in ast.walk(tree)
                if isinstance(node, ast.Attribute)
                and isinstance(node.ctx, ast.Store)
                and isinstance(node.value, ast.Name)
                and node.value.id == "self"
            )
        parts.update({klass.__name__: names for klass in own})
    return parts


def current_errors() -> Counter[tuple[str, str]]:
    run = subprocess.run(
        [sys.executable, "-m", "mypy", "--no-pretty", "--no-error-summary"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if run.returncode not in (0, 1):
        sys.exit(f"mypy could not run:\n{run.stdout}{run.stderr}")
    parts = composed_names()
    errors: Counter[tuple[str, str]] = Counter()
    for line in run.stdout.splitlines():
        found = ERROR_LINE.match(line)
        if not found:
            continue
        missing = MISSING_ATTRIBUTE.match(found["message"])
        if missing and missing["name"] in parts.get(missing["owner"], ()):
            continue
        message = re.sub(r"\bline \d+", "line N", found["message"])
        errors[(Path(found["file"]).as_posix(), f"[{found['code']}] {message}")] += 1
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--update", action="store_true", help="rewrite the baseline")
    args = parser.parse_args()
    errors = current_errors()

    if args.update:
        recorded: dict[str, dict[str, int]] = {}
        for (file, message), count in sorted(errors.items()):
            recorded.setdefault(file, {})[message] = count
        BASELINE.write_text(json.dumps(recorded, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"Baseline written: {sum(errors.values())} errors in {len(recorded)} files.")
        return 0

    baseline: Counter[tuple[str, str]] = Counter(
        {
            (file, message): count
            for file, messages in json.loads(BASELINE.read_text(encoding="utf-8")).items()
            for message, count in messages.items()
        }
    )
    new = errors - baseline
    fixed = sum((baseline - errors).values())
    for (file, message), count in sorted(new.items()):
        print(f"{file}: {message}" + (f" (x{count} new)" if count > 1 else ""))
    print(
        f"{sum(new.values())} new type errors; {sum(errors.values())} known or new in total;"
        f" {fixed} of the baseline no longer occur."
    )
    if fixed and not new:
        print("Run `python tools/mypy_gate.py --update` to lower the baseline.")
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main())
