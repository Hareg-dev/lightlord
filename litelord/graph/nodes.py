"""
LangGraph node implementations.

Each node receives the current AgentState dict, performs one unit of work,
and returns a dict of state keys to update. Nodes never mutate state in place.

Node execution order (happy path):
  build_context → write_tests → run_baseline → run_tests →
    [PASS] → post_success
    [FAIL] → fix_code → apply_patch → run_tests → (cycle, max N=4)
      [oscillating / budget / exhausted] → post_failure
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from litelord.ast_engine.repo_map_builder import RepoMapBuilder
from litelord.graph.prompts import FIXER_PROMPT, TEST_WRITER_PROMPT
from litelord.models.patch import PatchSet
from litelord.models.state import AgentState, IterationRecord, RunStatus
from litelord.models.test_output import TestOutcome, TestResult
from litelord.sandbox import get_sandbox_runner

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Type alias for the state dict LangGraph passes to nodes
# ---------------------------------------------------------------------------
StateDict = dict[str, Any]


# ---------------------------------------------------------------------------
# Node: build_context
# ---------------------------------------------------------------------------

def build_context(state: StateDict) -> StateDict:
    """Parse the PR diff with tree-sitter and build the repo map."""
    s = AgentState(**state)
    logger.info("[build_context] PR #%d – building repo map", s.pr_number)

    builder = RepoMapBuilder()
    repo_root = Path(state.get("repo_local_path", "/workspace"))

    repo_maps = builder.build_from_diff(s.pr_diff, repo_root)
    modified_files = [rm.file_path for rm in repo_maps]

    return {
        "repo_maps": [rm.model_dump() for rm in repo_maps],
        "modified_files": modified_files,
        "status": RunStatus.CONTEXT_BUILT,
    }


# ---------------------------------------------------------------------------
# Node: write_tests
# ---------------------------------------------------------------------------

def write_tests(state: StateDict) -> StateDict:
    """Call the TestWriter LLM to generate a pytest suite."""
    from litelord.graph.llm import get_structured_llm
    from litelord.models.repo_map import RepoMap

    s = AgentState(**state)
    logger.info("[write_tests] PR #%d – generating tests", s.pr_number)

    repo_maps = [RepoMap(**rm) for rm in s.repo_maps]
    builder = RepoMapBuilder()
    context_block = builder.build_context_string(repo_maps)

    llm = get_structured_llm(output_schema=None)  # plain text for test code
    prompt = TEST_WRITER_PROMPT.format(
        pr_description=s.pr_description,
        context_block=context_block,
        pr_diff=s.pr_diff[:4000],  # cap raw diff to save tokens
    )

    response = llm.invoke(prompt)
    generated_tests = _extract_code_block(str(response.content))

    tokens = _count_tokens(response)

    return {
        "generated_tests": generated_tests,
        "status": RunStatus.TESTS_WRITTEN,
        "total_tokens_used": s.total_tokens_used + tokens,
    }


# ---------------------------------------------------------------------------
# Node: run_baseline
# ---------------------------------------------------------------------------

def run_baseline(state: StateDict) -> StateDict:
    """Stage A: run the generated tests against the base branch.

    This verifies that the tests DON'T trivially pass on main (i.e. they
    actually test the new behaviour introduced in the PR).
    """
    s = AgentState(**state)
    logger.info("[run_baseline] PR #%d – running baseline", s.pr_number)

    repo_root = Path(state.get("repo_local_path", "/workspace"))
    _write_test_file(repo_root, s.test_file_path, s.generated_tests)

    runner = get_sandbox_runner()
    result = runner.run_tests(repo_root, test_file=s.test_file_path)

    logger.info(
        "[run_baseline] outcome=%s passed=%d failed=%d",
        result.outcome, result.passed, result.failed,
    )

    return {"baseline_result": result.model_dump()}


# ---------------------------------------------------------------------------
# Node: run_tests
# ---------------------------------------------------------------------------

def run_tests(state: StateDict) -> StateDict:
    """Execute the current test suite in the sandbox and record the result."""
    s = AgentState(**state)
    logger.info(
        "[run_tests] PR #%d – iteration %d", s.pr_number, s.iteration
    )

    repo_root = Path(state.get("repo_local_path", "/workspace"))
    _write_test_file(repo_root, s.test_file_path, s.generated_tests)

    runner = get_sandbox_runner()
    result = runner.run_tests(repo_root, test_file=s.test_file_path)

    logger.info(
        "[run_tests] outcome=%s passed=%d failed=%d",
        result.outcome, result.passed, result.failed,
    )

    return {
        "current_result": result.model_dump(),
        "status": RunStatus.TESTS_RUNNING,
    }


# ---------------------------------------------------------------------------
# Node: fix_code
# ---------------------------------------------------------------------------

def fix_code(state: StateDict) -> StateDict:
    """Call the Fixer LLM to produce a structured PatchSet."""
    from litelord.graph.llm import get_structured_llm
    from litelord.models.repo_map import RepoMap

    s = AgentState(**state)
    logger.info("[fix_code] PR #%d – iteration %d", s.pr_number, s.iteration)

    repo_maps = [RepoMap(**rm) for rm in s.repo_maps]
    builder = RepoMapBuilder()
    context_block = builder.build_context_string(repo_maps)

    current_result = TestResult(**s.current_result) if s.current_result else None
    failure_summary = current_result.failure_summary if current_result else "Unknown failure"

    llm = get_structured_llm(output_schema=PatchSet)
    prompt = FIXER_PROMPT.format(
        pr_description=s.pr_description,
        context_block=context_block,
        failure_summary=failure_summary,
        iteration=s.iteration,
        max_iterations=s.max_iterations,
    )

    response = llm.invoke(prompt)
    tokens = _count_tokens(response)

    try:
        patch_set = PatchSet.model_validate(response.content if hasattr(response, "content") else response)
    except Exception as exc:
        logger.error("[fix_code] Failed to parse PatchSet: %s", exc)
        return {
            "status": RunStatus.FAILED,
            "error_message": f"Fixer agent returned invalid patch structure: {exc}",
            "total_tokens_used": s.total_tokens_used + tokens,
        }

    return {
        "current_patch": patch_set.model_dump(),
        "status": RunStatus.FIXING,
        "total_tokens_used": s.total_tokens_used + tokens,
    }


# ---------------------------------------------------------------------------
# Node: apply_patch
# ---------------------------------------------------------------------------

def apply_patch(state: StateDict) -> StateDict:
    """Apply the current PatchSet to the working tree."""
    s = AgentState(**state)

    if not s.current_patch:
        return {"status": RunStatus.FAILED, "error_message": "No patch to apply."}

    patch_set = PatchSet(**s.current_patch)
    repo_root = Path(state.get("repo_local_path", "/workspace"))
    errors: list[str] = []

    for patch in patch_set.patches:
        full_path = repo_root / patch.file_path
        if not full_path.exists():
            errors.append(f"File not found: {patch.file_path}")
            continue
        source = full_path.read_text(encoding="utf-8")
        try:
            new_source = patch.apply(source)
            full_path.write_text(new_source, encoding="utf-8")
            logger.info("[apply_patch] Patched %s", patch.file_path)
        except ValueError as exc:
            errors.append(str(exc))

    if errors:
        logger.warning("[apply_patch] %d patch(es) failed to apply", len(errors))

    # Record this iteration for oscillation detection
    current_result = TestResult(**s.current_result) if s.current_result else TestResult(
        outcome=TestOutcome.ERROR, failure_summary="No previous run"
    )
    record = IterationRecord(
        iteration=s.iteration,
        patch_hash=patch_set.content_hash(),
        traceback_hash=current_result.traceback_hash,
        test_result=current_result,
        tokens_used=s.total_tokens_used,
    )

    return {
        "iteration": s.iteration + 1,
        "applied_patches": [*[p.model_dump() for p in s.applied_patches], patch_set.model_dump()],
        "history": [*[r.model_dump() for r in s.history], record.model_dump()],
        "status": RunStatus.FIX_APPLIED,
    }


# ---------------------------------------------------------------------------
# Node: post_success
# ---------------------------------------------------------------------------

def post_success(state: StateDict) -> StateDict:
    """Mark the run as completed and trigger GitHub success reporting."""
    s = AgentState(**state)
    logger.info("[post_success] PR #%d – all tests passed", s.pr_number)
    return {"status": RunStatus.COMPLETED}


# ---------------------------------------------------------------------------
# Node: post_failure
# ---------------------------------------------------------------------------

def post_failure(state: StateDict) -> StateDict:
    """Mark the run as failed and package a diagnostic for GitHub."""
    s = AgentState(**state)
    reason = "unknown"
    if s.is_oscillating:
        reason = "oscillation detected"
        status = RunStatus.OSCILLATION_DETECTED
    elif s.budget_exceeded:
        reason = f"token budget exceeded ({s.total_tokens_used}/{s.max_tokens})"
        status = RunStatus.TOKEN_BUDGET_EXCEEDED
    elif s.iterations_exhausted:
        reason = f"max iterations ({s.max_iterations}) reached without passing tests"
        status = RunStatus.FAILED
    else:
        status = RunStatus.FAILED

    logger.warning("[post_failure] PR #%d – %s", s.pr_number, reason)
    return {"status": status, "error_message": reason}


# ---------------------------------------------------------------------------
# Conditional edge router
# ---------------------------------------------------------------------------

def route_after_run(state: StateDict) -> str:
    """LangGraph conditional edge: decide what happens after run_tests."""
    s = AgentState(**state)
    result = TestResult(**s.current_result) if s.current_result else None

    if result and result.is_success:
        return "post_success"

    if s.is_oscillating or s.budget_exceeded or s.iterations_exhausted:
        return "post_failure"

    return "fix_code"


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------

def _write_test_file(repo_root: Path, test_file_path: str, content: str) -> None:
    target = repo_root / test_file_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _extract_code_block(text: str) -> str:
    """Strip ```python ... ``` fences from LLM output."""
    import re
    m = re.search(r"```(?:python)?\n(.*?)```", text, re.DOTALL)
    if m:
        return m.group(1).strip()
    return text.strip()


def _count_tokens(response: Any) -> int:
    """Extract token count from LangChain response metadata."""
    try:
        usage = response.response_metadata.get("token_usage", {})
        return usage.get("total_tokens", 0)
    except AttributeError:
        return 0
