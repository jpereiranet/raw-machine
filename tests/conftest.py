"""Test session setup."""

from scientific_raw.execution.backend import prepare_cupy_environment

# Before any test module imports CuPy directly (see the function docstring).
prepare_cupy_environment()
