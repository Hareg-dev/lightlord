"""
Celery tasks — the background execution layer.

The FastAPI webhook handler enqueues a `review_pull_request` task immediately
after HMAC verification and returns 202 Accepted. This task does all the work:
  1. Clone the repo at the PR's head SHA into a temp directory
  2. Fetch the unified diff via the GitHub API
  3. Run the LangGraph agent loop
  4. Post results back to GitHub via the Checks API and PR comments
  5. Clean up the temp directory
"""
from __future__ import annotations

import logging
import shutil
import tempfile
from pathlib import Path

import git as gitpython

from litelord.worker.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    bind=True,
    name="litelord.review_pull_request",
    max_retries=2,
    default_retry_delay=30,
)
def review_pull_request(
    self: object,
    pr_number: int,
    repo_full_name: str,
    head_sha: str,
    base_sha: str,
    pr_diff: str,
    pr_description: str,
    clone_url: str,
    diff_url: str = "",
) -> dict:
    """Full agent pipeline for one PR review job.

    Args:
        pr_number: GitHub PR number.
        repo_full_name: "owner/repo" string.
        head_sha: SHA of the PR head commit.
        base_sha: SHA of the base branch tip.
        pr_diff: Raw unified diff (may be empty; fetched via diff_url if so).
        pr_description: PR title + body combined.
        clone_url: HTTPS clone URL (token-authenticated for private repos).
        diff_url: GitHub diff URL — used to fetch the diff if pr_diff is empty.

    Returns:
        Dict with final status and token usage for Celery result backend.
    """
    from litelord.config import get_settings
    from litelord.github_client.client import GitHubClient
    from litelord.graph.builder import build_graph
    from litelord.models.patch import PatchSet
    from litelord.models.state import AgentState, RunStatus
    from litelord.models.test_output import TestResult
    from litelord.observability.tracing import trace_graph_run

    settings = get_settings()
    gh = GitHubClient()
    tmp_dir: Path | None = None

    try:
        # Create a check run so the PR shows "LiteLord in progress" immediately
        check_run_id = gh.create_check_run(repo_full_name, head_sha)

        # Fetch the diff if the webhook didn't include it
        actual_diff = pr_diff or _fetch_diff(diff_url, gh)

        # Clone the repo at the PR head SHA into a temp directory
        tmp_dir = Path(tempfile.mkdtemp(prefix="litelord_"))
        logger.info("Cloning %s@%s into %s", repo_full_name, head_sha[:8], tmp_dir)
        repo = gitpython.Repo.clone_from(clone_url, tmp_dir)
        repo.git.checkout(head_sha)

        # Build initial state
        initial_state: dict = AgentState(
            pr_number=pr_number,
            repo_full_name=repo_full_name,
            head_sha=head_sha,
            base_sha=base_sha,
            pr_diff=actual_diff,
            pr_description=pr_description,
            check_run_id=check_run_id,
            max_iterations=settings.max_fix_iterations,
            max_tokens=settings.max_tokens_per_run,
        ).model_dump()
        initial_state["repo_local_path"] = str(tmp_dir)

        # Run the agent graph
        graph = build_graph()

        with trace_graph_run(pr_number=pr_number, repo_full_name=repo_full_name):
            final_state_dict = initial_state.copy()
            for chunk in graph.stream(initial_state):
                for node_name, node_output in chunk.items():
                    logger.debug("Node %s completed: %s", node_name, list(node_output.keys()))
                    final_state_dict.update(node_output)

        final_state = AgentState(**final_state_dict)

        # Post results back to GitHub
        gh.complete_check_run(repo_full_name, check_run_id, final_state)

        if final_state.status == RunStatus.COMPLETED:
            if final_state.current_result:
                tr = TestResult(**final_state.current_result)
                gh.post_success_comment(repo_full_name, pr_number, tr)
            if final_state.applied_patches:
                last_patch = PatchSet(**final_state.applied_patches[-1])
                gh.post_patch_suggestions(repo_full_name, pr_number, last_patch, head_sha)
        else:
            gh.post_failure_comment(repo_full_name, pr_number, final_state)

        return {
            "status": final_state.status,
            "tokens_used": final_state.total_tokens_used,
            "iterations": final_state.iteration,
        }

    except Exception as exc:
        logger.exception("Unhandled error in review_pull_request task")
        try:
            self.retry(exc=exc)  # type: ignore[attr-defined]
        except Exception:
            pass
        return {"status": "error", "error": str(exc)}

    finally:
        if tmp_dir and tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)
            logger.debug("Cleaned up temp dir %s", tmp_dir)


def _fetch_diff(diff_url: str, gh: object) -> str:
    """Fetch the raw unified diff from GitHub if not already provided."""
    if not diff_url:
        return ""
    try:
        import httpx
        from litelord.config import get_settings
        settings = get_settings()
        headers = {"Authorization": f"token {settings.github_token}"}
        resp = httpx.get(diff_url, headers=headers, follow_redirects=True, timeout=15)
        resp.raise_for_status()
        return resp.text
    except Exception as exc:
        logger.warning("Could not fetch diff from %s: %s", diff_url, exc)
        return ""
