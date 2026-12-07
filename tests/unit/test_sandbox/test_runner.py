"""
Unit tests for the Python-native SandboxRunner.

No Docker daemon required. Tests exercise the subprocess execution path
using real in-process pytest invocations against temporary directories.
"""
from __future__ import annotations

import textwrap
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from litelord.models.test_output import TestOutcome
from litelord.sandbox.runner import SandboxRunner


@pytest.fixture
def runner() -> SandboxRunner:
    return SandboxRunner()


# ---------------------------------------------------------------------------
# Helpers that write real Python test files into temp dirs
# ---------------------------------------------------------------------------

def _write_passing_test(directory: Path) -> None:
    (directory / "tests").mkdir(exist_ok=True)
    (directory / "tests" / "test_pass.py").write_text(
        textwrap.dedent("""\
            def test_addition():
                assert 1 + 1 == 2

            def test_string():
                assert "hello".upper() == "HELLO"
        """)
    )


def _write_failing_test(directory: Path) -> None:
    (directory / "tests").mkdir(exist_ok=True)
    (directory / "tests" / "test_fail.py").write_text(
        textwrap.dedent("""\
            def test_this_should_fail():
                assert 1 == 2, "intentional failure"
        """)
    )


def _write_network_test(directory: Path) -> None:
    """Test that attempts a network connection — must be blocked."""
    (directory / "tests").mkdir(exist_ok=True)
    (directory / "tests" / "test_network.py").write_text(
        textwrap.dedent("""\
            import socket

            def test_network_access():
                # This should raise BlockedNetworkError, not succeed
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.connect(("8.8.8.8", 53))
        """)
    )


def _write_infinite_loop_test(directory: Path) -> None:
    (directory / "tests").mkdir(exist_ok=True)
    (directory / "tests" / "test_loop.py").write_text(
        textwrap.dedent("""\
            def test_infinite_loop():
                while True:
                    pass
        """)
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_passing_tests_return_passed_outcome(runner: SandboxRunner, tmp_path: Path):
    _write_passing_test(tmp_path)
    result = runner.run_tests(tmp_path)
    assert result.outcome == TestOutcome.PASSED
    assert result.passed >= 2


def test_failing_tests_return_failed_outcome(runner: SandboxRunner, tmp_path: Path):
    _write_failing_test(tmp_path)
    result = runner.run_tests(tmp_path)
    assert result.outcome == TestOutcome.FAILED
    assert result.failed >= 1
    assert result.failure_summary  # should contain assertion info


def test_network_access_is_blocked(runner: SandboxRunner, tmp_path: Path):
    """The network-blocking bootstrap must prevent socket connections."""
    _write_network_test(tmp_path)
    result = runner.run_tests(tmp_path)
    # The test should fail (blocked) or error — it must NOT pass
    assert result.outcome in (TestOutcome.FAILED, TestOutcome.ERROR)


def test_timeout_kills_infinite_loop(runner: SandboxRunner, tmp_path: Path):
    """A test with an infinite loop must be killed by the wall-clock timeout."""
    _write_infinite_loop_test(tmp_path)
    # Use a very short timeout so the test suite doesn't hang
    runner.timeout = 3
    result = runner.run_tests(tmp_path)
    assert result.outcome == TestOutcome.TIMEOUT
    assert "timeout" in result.failure_summary.lower()


def test_original_tree_not_modified(runner: SandboxRunner, tmp_path: Path):
    """The sandbox copy must not mutate the original repo directory."""
    _write_passing_test(tmp_path)
    sentinel = tmp_path / "sentinel.txt"
    sentinel.write_text("original")

    # A test that writes to its working directory
    (tmp_path / "tests" / "test_write.py").write_text(
        textwrap.dedent("""\
            from pathlib import Path
            def test_write_file():
                Path("sentinel.txt").write_text("modified")
                assert True
        """)
    )

    runner.run_tests(tmp_path)
    # Original sentinel must be unchanged
    assert sentinel.read_text() == "original"


def test_secrets_stripped_from_subprocess_env(runner: SandboxRunner, tmp_path: Path):
    """API keys and tokens must not be visible to test code."""
    _write_passing_test(tmp_path)

    with patch.dict(
        "os.environ",
        {"OPENAI_API_KEY": "sk-secret", "GITHUB_TOKEN": "ghp_secret"},
    ):
        from pathlib import Path as _Path
        bootstrap = _Path(tmp_path / "_litelord_sandbox_bootstrap.py")
        env = runner._build_env(tmp_path, bootstrap)

    assert "OPENAI_API_KEY" not in env
    assert "GITHUB_TOKEN" not in env


def test_specific_test_file_is_targeted(runner: SandboxRunner, tmp_path: Path):
    """Passing a test_file arg should run only that file."""
    _write_passing_test(tmp_path)
    _write_failing_test(tmp_path)

    # Run only the passing file — should not pick up the failing one
    result = runner.run_tests(tmp_path, test_file="tests/test_pass.py")
    assert result.outcome == TestOutcome.PASSED


def test_missing_tests_dir_returns_error(runner: SandboxRunner, tmp_path: Path):
    """If there are no tests, pytest exits with code 5 (no tests collected)."""
    # tmp_path has no tests/ directory
    result = runner.run_tests(tmp_path)
    assert result.outcome == TestOutcome.ERROR


def test_get_sandbox_runner_returns_subprocess_by_default(monkeypatch):
    monkeypatch.delenv("SANDBOX_BACKEND", raising=False)
    from litelord.sandbox import get_sandbox_runner
    r = get_sandbox_runner()
    assert isinstance(r, SandboxRunner)
