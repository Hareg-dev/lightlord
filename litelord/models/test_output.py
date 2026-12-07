"""Models for sandbox test execution results."""
from __future__ import annotations

import hashlib
from enum import Enum

from pydantic import BaseModel, computed_field


class TestOutcome(str, Enum):
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"      # pytest collection / import error
    TIMEOUT = "timeout"
    SANDBOX_ERROR = "sandbox_error"


class TestResult(BaseModel):
    """Captures everything from one pytest run inside the sandbox."""

    outcome: TestOutcome
    stdout: str = ""
    stderr: str = ""
    exit_code: int = -1
    duration_seconds: float = 0.0

    # Parsed pytest summary counts
    passed: int = 0
    failed: int = 0
    errors: int = 0
    skipped: int = 0

    # Set by the graph node after parsing stderr/stdout
    failure_summary: str = ""

    @computed_field  # type: ignore[prop-decorator]
    @property
    def traceback_hash(self) -> str:
        """SHA-256 of the failure traceback for oscillation detection.

        Uses stderr as the primary signal; falls back to stdout if stderr
        is empty (some test runners write everything to stdout).
        """
        content = self.stderr.strip() or self.stdout.strip()
        return hashlib.sha256(content.encode()).hexdigest()

    @property
    def is_success(self) -> bool:
        return self.outcome == TestOutcome.PASSED

    @property
    def has_assertion_coverage(self) -> bool:
        """True when the test suite contains at least one assertion that ran."""
        return self.passed + self.failed + self.errors > 0
