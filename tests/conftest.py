"""Test session setup."""

import pytest

from scientific_raw.execution import device
from scientific_raw.execution.backend import prepare_cupy_environment

# Before any test module imports CuPy directly (see the function docstring).
prepare_cupy_environment()


@pytest.fixture(autouse=True)
def _compute_on_cpu(monkeypatch):
    """Tests run on the CPU unless they ask otherwise, and never touch the saved preference."""
    monkeypatch.setenv(device.ENV_VAR, "cpu")
    monkeypatch.setattr(device, "_load", lambda: None)
    monkeypatch.setattr(device, "_save", lambda _device: None)
    device.reset_preferred_device()
    yield
    device.reset_preferred_device()


@pytest.fixture(autouse=True)
def _window_settings_in_memory(monkeypatch):
    """Tests never touch the saved window geometry or the recent files."""
    from scientific_raw.gui import window_settings

    store: dict = {}
    monkeypatch.setattr(window_settings, "load", store.get)
    monkeypatch.setattr(window_settings, "save", store.__setitem__)
