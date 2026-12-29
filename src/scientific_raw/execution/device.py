"""The compute device of this machine: one preference for every process.

The preference is ``"gpu"`` unless the user chose the CPU. It belongs to the machine,
not to a development: recipes never carry it. The core services keep taking an explicit
``backend``; the GUI, CLI, MCP and batch layers ask this module which one to pass.
"""

from __future__ import annotations

import os
from typing import Any

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.execution.backend import gpu_status

COMPUTE_DEVICES = ("gpu", "cpu")
DEFAULT_DEVICE = "gpu"
ENV_VAR = "SCIENTIFIC_RAW_DEVICE"

_SETTINGS_ORG = "ScientificRaw"
_SETTINGS_APP = "scientific_raw"
_SETTINGS_KEY = "compute/device"

_override: str | None = None


def _validated(device: str) -> str:
    value = str(device).strip().lower()
    if value not in COMPUTE_DEVICES:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER,
                                 f"Compute device must be one of {COMPUTE_DEVICES}")
    return value


def _settings() -> Any | None:
    try:
        from PySide6.QtCore import QSettings
    except ImportError:  # headless installation without the GUI extra
        return None
    return QSettings(_SETTINGS_ORG, _SETTINGS_APP)


def _load() -> str | None:
    settings = _settings()
    value = None if settings is None else settings.value(_SETTINGS_KEY)
    return str(value) if value in COMPUTE_DEVICES else None


def _save(device: str) -> None:
    settings = _settings()
    if settings is not None:
        settings.setValue(_SETTINGS_KEY, device)
        settings.sync()


def preferred_device() -> str:
    """What was chosen: this process, else the environment, else the saved preference."""
    if _override is not None:
        return _override
    from_environment = os.environ.get(ENV_VAR, "").strip()
    if from_environment:
        return _validated(from_environment)
    return _load() or DEFAULT_DEVICE


def set_preferred_device(device: str, *, persist: bool = False) -> None:
    """Choose the device for this process, and with ``persist`` for the next sessions too."""
    global _override
    _override = _validated(device)
    if persist:
        _save(_override)


def reset_preferred_device() -> None:
    """Forget the choice made in this process."""
    global _override
    _override = None


def compute_device() -> str:
    """The device to work on now: the preference, or the CPU where there is no usable GPU."""
    if preferred_device() == "gpu" and gpu_status()["available"]:
        return "gpu"
    return "cpu"


def device_report() -> dict[str, Any]:
    """Preference, device in use and detected GPU, for the menu, MCP and logs."""
    status = gpu_status()
    preferred = preferred_device()
    return {
        "preferred": preferred,
        "in_use": "gpu" if preferred == "gpu" and status["available"] else "cpu",
        "gpu_available": status["available"],
        "gpu_name": status["device"],
        "gpu_vram_bytes": status["vram_bytes"],
        "gpu_unavailable_reason": status["reason"],
    }
