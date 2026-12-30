"""The CLI reports file system errors as JSON, like the scientific ones."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from scientific_raw.cli.main import main


def test_io_error_is_reported_without_traceback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise PermissionError(13, "Access is denied", str(tmp_path))

    # ``scientific_raw.cli.main`` as an attribute is the function, not the module.
    monkeypatch.setattr(sys.modules["scientific_raw.cli.main"], "develop_raw_service", fail)
    assert main(["develop", str(tmp_path / "a.dng"), "--output", str(tmp_path / "a.tif")]) == 2
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == "IO_ERROR"
    assert error["details"] == {"type": "PermissionError"}
    assert "Access is denied" in error["message"]
