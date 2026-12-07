"""
LangGraph agent state.

This is the single source of truth that flows through every graph node.
All fields are immutable-by-convention; nodes return a dict of updates
rather than mutating this object in place.
"""
from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field

from litelord.models.patch import PatchSet
from litelord.models.repo_map import RepoMap
from litelord.models.test_output import TestResult


class RunStatus(str, Enum):
    PENDING = "pending"
    CONTEXT_BUILT = "context_built"
    TESTS_WRITTEN = "tests_written"
    TESTS_RUNNING = "tests_running"
    TESTS_PASSED = "tests_passed"
    FIXING = "fixing"
    FIX_APPLIED = "fix_applied"
    OSCILLATION_DETECTED = "oscillation_detected"
    TOKEN_BUDGET_EXCEEDED = "token_budget_exceeded"
    COMPLETED = "completed"
    FAILED = "failed"


class IterationRecord(BaseModel):
    """Snapshot of one fix→run cycle, kept for diagnostics and oscillation detection."""

    iteration: int
    patch_hash: str
    traceback_hash: str
    test_result: TestResult
    tokens_used: int = 0


class AgentState(BaseModel):
    """Full mutable state passed between LangGraph nodes."""

    # --- PR metadata ---
    pr_number: int
    repo_full_name: str           # "owner/repo"
    base_sha: str = ""
    head_sha: str = ""
    pr_diff: str = ""
    pr_description: str = ""

    # --- Context ---
    repo_maps: list[RepoMap] = Field(default_factory=list)
    modified_files: list[str] = Field(default_factory=list)

    # --- Generated tests ---
    generated_tests: str = ""       # raw pytest source written by TestWriter agent
    test_file_path: str = "tests/test_litelord_generated.py"

    # --- Execution ---
    baseline_result: Optional[TestResult] = None    # Stage A: run on main
    current_result: Optional[TestResult] = None     # latest sandbox run

    # --- Fixing ---
    current_patch: Optional[PatchSet] = None
    applied_patches: list[PatchSet] = Field(default_factory=list)
    iteration: int = 0
    history: list[IterationRecord] = Field(default_factory=list)

    # --- Budgets ---
    total_tokens_used: int = 0
    max_tokens: int = 50_000
    max_iterations: int = 4

    # --- Status ---
    status: RunStatus = RunStatus.PENDING
    error_message: str = ""

    # --- GitHub ---
    check_run_id: Optional[int] = None

    # --- Oscillation detection ---
    @property
    def is_oscillating(self) -> bool:
        """True if the last two traceback hashes are identical.

        Catches both direct repetition (t == t-1) and two-step cycles
        (t == t-2) by looking at the last three records.
        """
        hashes = [r.traceback_hash for r in self.history]
        if len(hashes) < 2:
            return False
        if hashes[-1] == hashes[-2]:
            return True
        if len(hashes) >= 3 and hashes[-1] == hashes[-3]:
            return True
        return False

    @property
    def budget_exceeded(self) -> bool:
        return self.total_tokens_used >= self.max_tokens

    @property
    def iterations_exhausted(self) -> bool:
        return self.iteration >= self.max_iterations
