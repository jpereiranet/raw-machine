"""The vendored ``metron_evidence`` is not edited here (see ``vendor/``)."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_the_copy_matches_its_manifest() -> None:
    manifest = ROOT / "vendor" / "metron_evidence.json"
    files = json.loads(manifest.read_text("utf-8"))["files"]
    found = {}
    for name in files:
        if (ROOT / name).is_file():
            data = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
            found[name] = hashlib.sha256(data).hexdigest()
    assert found == files
