"""
E2B Firecracker microVM sandbox backend (optional upgrade).

Drop-in replacement for SandboxRunner. Use when you want sub-second
VM boot times and kernel-level isolation without managing Docker daemons.

Install:   pip install e2b-code-interpreter
Configure: set E2B_API_KEY in .env

Switch at runtime by setting SANDBOX_BACKEND=e2b in your environment.
The factory function `get_sandbox_runner()` in __init__.py picks the right
backend automatically.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Optional

from litelord.config import get_settings
from litelord.models.test_output import TestOutcome, TestResult
from litelord.sandbox.runner import SandboxRunner  # re-use _parse_result

logger = logging.getLogger(__name__)


class E2BSandboxRunner:
    """Runs pytest inside an E2B Firecracker microVM.

    Requires the `e2b-code-interpreter` package and an E2B_API_KEY.
    Falls back to the subprocess SandboxRunner if E2B is unavailable.
    """

    def __init__(self) -> None:
        settings = get_settings()
        self.timeout = settings.sandbox_timeout_seconds
        self._api_key: str = getattr(settings, "e2b_api_key", "")

    def run_tests(
        self,
        repo_path: Path,
        test_file: str = "",
        extra_pytest_args: Optional[list[str]] = None,
    ) -> TestResult:
        try:
            from e2b_code_interpreter import Sandbox  # type: ignore[import]
        except ImportError:
            logger.warning(
                "e2b-code-interpreter not installed. "
                "Falling back to subprocess sandbox. "
                "Install with: pip install e2b-code-interpreter"
            )
            return SandboxRunner().run_tests(repo_path, test_file, extra_pytest_args)

        pytest_target = test_file or "tests/"
        cmd = (
            f"cd /home/user/repo && "
            f"python -m pytest {pytest_target} --tb=short --no-header -q"
        )

        start = time.monotonic()
        try:
            with Sandbox(api_key=self._api_key, timeout=self.timeout) as sbx:
                # Upload repo files
                for f in repo_path.rglob("*"):
                    if f.is_file():
                        rel = f.relative_to(repo_path)
                        sbx.files.write(f"/home/user/repo/{rel}", f.read_bytes())

                result = sbx.commands.run(cmd, timeout=self.timeout)
                stdout = result.stdout or ""
                stderr = result.stderr or ""
                exit_code = result.exit_code if result.exit_code is not None else -1
        except Exception as exc:
            logger.exception("E2B sandbox execution failed")
            return TestResult(
                outcome=TestOutcome.SANDBOX_ERROR,
                stderr=str(exc),
                exit_code=-1,
                duration_seconds=time.monotonic() - start,
            )

        duration = time.monotonic() - start
        return SandboxRunner._parse_result(stdout, stderr, exit_code, duration)
