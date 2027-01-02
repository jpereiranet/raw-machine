"""Event catalogues: every name a tool emits is declared (evidence specification, section 5.8).

``events.common.json`` holds what several tools share; each tool adds its ``events.json``. A name in
braces stands for one of the declared operations or areas, or for any source or tool.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from metron_evidence.otlp import Severity

COMMON_CATALOG = Path(__file__).with_name("events.common.json")


class Catalog:
    """The common catalogue and that of one tool, read together."""

    def __init__(self, application: str, path: str | Path) -> None:
        self.application = application
        self.events: dict[str, dict[str, Any]] = {}
        self.operations: set[str] = set()
        self.areas: set[str] = set()
        for source in (COMMON_CATALOG, Path(path)):
            data = json.loads(source.read_text(encoding="utf-8"))
            if data["application"] not in ("common", application):
                raise ValueError(f"{source.name} is the catalogue of '{data['application']}'")
            self.operations.update(data.get("operations", ()))
            self.areas.update(data.get("areas", ()))
            for entry in data["events"]:
                if entry["name"] in self.events:
                    raise ValueError(f"'{entry['name']}' is declared twice")
                Severity[entry["severity"]]
                self.events[entry["name"]] = entry
        choices = {"operation": self.operations, "area": self.areas}
        self._patterns = [
            re.compile(
                "".join(
                    re.escape(part)
                    if index % 2 == 0
                    else "(?:" + "|".join(map(re.escape, sorted(choices[part]))) + ")"
                    if part in choices
                    else r"[A-Za-z0-9_-]+"
                    for index, part in enumerate(re.split(r"\{(\w+)\}", name))
                )
            )
            for name in self.events
            if "{" in name
        ]

    def severities(self, level: str) -> frozenset[str]:
        return frozenset(k for k, v in self.events.items() if v["severity"] == level)

    def declares(self, event_name: str) -> bool:
        name = event_name.removeprefix(f"{self.application}.")
        # A message recorded with the exception it reported keeps its own name.
        names = {name, name.removesuffix(".exception")}
        return any(n in self.events for n in names) or any(
            pattern.fullmatch(name) for pattern in self._patterns
        )

    def undeclared(self, event_names: Iterable[str]) -> list[str]:
        return sorted({n for n in event_names if not self.declares(n)})
