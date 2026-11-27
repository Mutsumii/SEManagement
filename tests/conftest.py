"""Pytest configuration for member 6."""

from __future__ import annotations

import pytest

from tests.support.release_gate import build_release_report


@pytest.fixture(scope="session")
def release_report() -> dict:
    return build_release_report()
