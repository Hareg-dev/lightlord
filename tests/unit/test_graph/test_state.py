"""Unit tests for AgentState — especially oscillation detection and budget checks."""
import pytest
from litelord.models.state import AgentState, IterationRecord, RunStatus
from litelord.models.test_output import TestOutcome, TestResult


def _make_result(stderr: str = "some error") -> TestResult:
    return TestResult(outcome=TestOutcome.FAILED, stderr=stderr, failure_summary=stderr)


def _make_record(iteration: int, traceback_hash: str) -> IterationRecord:
    result = TestResult(outcome=TestOutcome.FAILED, stderr=traceback_hash)
    return IterationRecord(
        iteration=iteration,
        patch_hash="abc123",
        traceback_hash=traceback_hash,
        test_result=result,
    )


def _base_state(**kwargs) -> AgentState:
    return AgentState(pr_number=1, repo_full_name="owner/repo", **kwargs)


def test_no_oscillation_with_fewer_than_two_records():
    state = _base_state(history=[_make_record(0, "hash_a")])
    assert not state.is_oscillating


def test_direct_oscillation_detected():
    state = _base_state(history=[
        _make_record(0, "hash_a"),
        _make_record(1, "hash_a"),  # same as previous → oscillating
    ])
    assert state.is_oscillating


def test_two_step_cycle_detected():
    state = _base_state(history=[
        _make_record(0, "hash_a"),
        _make_record(1, "hash_b"),
        _make_record(2, "hash_a"),  # same as t-2 → cycle
    ])
    assert state.is_oscillating


def test_no_oscillation_with_distinct_hashes():
    state = _base_state(history=[
        _make_record(0, "hash_a"),
        _make_record(1, "hash_b"),
        _make_record(2, "hash_c"),
    ])
    assert not state.is_oscillating


def test_budget_exceeded():
    state = _base_state(total_tokens_used=50_001, max_tokens=50_000)
    assert state.budget_exceeded


def test_budget_not_exceeded():
    state = _base_state(total_tokens_used=49_999, max_tokens=50_000)
    assert not state.budget_exceeded


def test_iterations_exhausted():
    state = _base_state(iteration=4, max_iterations=4)
    assert state.iterations_exhausted


def test_iterations_not_exhausted():
    state = _base_state(iteration=3, max_iterations=4)
    assert not state.iterations_exhausted


def test_default_status_is_pending():
    state = _base_state()
    assert state.status == RunStatus.PENDING
