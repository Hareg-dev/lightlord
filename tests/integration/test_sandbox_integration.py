"""
Integration test: full sandbox run with real subprocess execution.

Marked with @pytest.mark.integration so they can be excluded in fast CI:
    pytest -m "not integration"
"""
from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from litelord.sandbox.runner import SandboxRunner
from litelord.models.test_output import TestOutcome

pytestmark = pytest.mark.integration


@pytest.fixture
def runner() -> SandboxRunner:
    return SandboxRunner()


def _scaffold_repo(directory: Path, test_src: str) -> None:
    (directory / "tests").mkdir()
    (directory / "tests" / "__init__.py").write_text("")
    (directory / "tests" / "test_generated.py").write_text(textwrap.dedent(test_src))


def test_full_pass_cycle(runner: SandboxRunner, tmp_path: Path):
    _scaffold_repo(tmp_path, """\
        def test_sanity():
            assert 2 + 2 == 4

        def test_string_ops():
            assert "litelord".title() == "Litelord"
    """)
    result = runner.run_tests(tmp_path, test_file="tests/test_generated.py")
    assert result.outcome == TestOutcome.PASSED
    assert result.passed == 2
    assert result.failed == 0


def test_full_fail_cycle(runner: SandboxRunner, tmp_path: Path):
    _scaffold_repo(tmp_path, """\
        def test_wrong_math():
            assert 1 + 1 == 3
    """)
    result = runner.run_tests(tmp_path, test_file="tests/test_generated.py")
    assert result.outcome == TestOutcome.FAILED
    assert result.failed == 1
    assert result.traceback_hash  # must be non-empty for oscillation detection


def test_network_blocked_integration(runner: SandboxRunner, tmp_path: Path):
    _scaffold_repo(tmp_path, """\
        import socket

        def test_cannot_connect():
            s = socket.socket()
            s.connect(("1.1.1.1", 80))
    """)
    result = runner.run_tests(tmp_path, test_file="tests/test_generated.py")
    # Should fail with BlockedNetworkError, not succeed
    assert result.outcome in (TestOutcome.FAILED, TestOutcome.ERROR)
