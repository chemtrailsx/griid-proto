"""
Root conftest.py — ensures the backend package is importable.

Adds ``backend/`` to sys.path so that ``app.*`` imports resolve
correctly when running tests from the repo root with:
    pytest tests/
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Add the backend directory to sys.path so ``app.*`` imports resolve.
_BACKEND_DIR = Path(__file__).parent / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))


def pytest_collection_modifyitems(config, items):
    """
    Skip CV2-dependent tests when cv2 is not installed locally.
    Those tests run correctly inside Docker where the full ML stack is present.
    """
    try:
        import cv2  # noqa: F401
        return  # cv2 available — run everything
    except ImportError:
        pass

    skip_cv2 = pytest.mark.skip(reason="cv2 not installed locally; runs inside Docker")
    cv2_modules = {
        "test_preprocessor", "test_detector", "test_classifier",
        "test_lpr", "test_evidence", "test_xai",
    }
    for item in items:
        module_name = item.module.__name__.split(".")[-1]
        if module_name in cv2_modules:
            item.add_marker(skip_cv2)
