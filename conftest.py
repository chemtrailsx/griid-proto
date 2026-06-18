"""
Root conftest.py — ensures the backend package is importable.

Adds ``backend/`` to sys.path so that internal ``app.*`` imports resolve
correctly when running tests from the repo root with:
    pytest tests/
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add the backend directory to sys.path so ``app.*`` imports resolve.
_BACKEND_DIR = Path(__file__).parent / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))
