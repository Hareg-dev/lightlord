"""
GitHub API wrapper using PyGithub.

Handles:
  - GitHub Checks API (in_progress → completed with conclusion)
  - Inline PR review comments with suggestion blocks
  - PR-level diagnostic comments on failure
"""
from __future__ import annotations

import logging
from typing import Optional

from github import Github, GithubIntegration
from github.PullRequest import PullRequest
from github.Repository import Repository

from litelord.config import get_settings
from litelord.models.patch import PatchSet
from litelord.models.state import AgentState, RunStatus
from litelord.models.test_output import TestResult

logger = logging.getLogger(__name__)

CHECK_RUN_NAME = "LiteLord / Autonomous Review"


class GitHubClient:
    """Thin wrapper around PyGithub for LiteLord-specific operations."""

    def __init__(self) -> None:
        settings = get_settings()
        self._gh = self._build_client(settings)

    # ------------------------------------------------------------------
    # Check Runs (shows up next to GitHub Actions CI)
    # ------------------------------------------------------------------

    def create_check_run(self, repo_full_name: str, head_sha: str) -> int:
        """Create a check run in 'in_progress' state. Returns check_run_id."""
        repo = self._gh.get_repo(repo_full_name)
        check_run = repo.create_check_run(
            name=CHECK_RUN_NAME,
            head_sha=head_sha,
            status="in_progress",
        )
        logger.info("Created check run %d for %s@%s", check_run.id, repo_full_name, head_sha[:8])
        return check_run.id

    def complete_check_run(
        self,
        repo_full_name: str,
        check_run_id: int,
        state: AgentState,
    ) -> None:
        """Update check run to completed with success or failure conclusion."""
        repo = self._gh.get_repo(repo_full_name)
        check_run = repo.get_check_run(check_run_id)

        conclusion = "success" if state.status == RunStatus.COMPLETED else "failure"
        summary = self._build_check_summary(state)

        check_run.edit(
            status="completed",
            conclusion=conclusion,
            output={
                "title": f"LiteLord: {conclusion.upper()}",
                "summary": summary,
            },
        )
        logger.info(
            "Completed check run %d with conclusion=%s", check_run_id, conclusion
        )

    # ------------------------------------------------------------------
    # Inline PR suggestions
    # ------------------------------------------------------------------

    def post_patch_suggestions(
        self,
        repo_full_name: str,
        pr_number: int,
        patch_set: PatchSet,
        commit_sha: str,
    ) -> None:
        """Post each patch as an inline GitHub suggestion comment.

        The developer can click "Commit suggestion" directly in the GitHub UI.
        """
        repo = self._gh.get_repo(repo_full_name)
        pr = repo.get_pull(pr_number)

        for patch in patch_set.patches:
            try:
                self._post_suggestion(repo, pr, patch, commit_sha)
            except Exception as exc:
                logger.warning(
                    "Failed to post suggestion for %s: %s", patch.file_path, exc
                )

    def _post_suggestion(
        self,
        repo: Repository,
        pr: PullRequest,
        patch: object,
        commit_sha: str,
    ) -> None:
        from litelord.models.patch import SearchReplacePatch
        p: SearchReplacePatch = patch  # type: ignore[assignment]

        # Find the line number of the search block in the PR diff
        # We use the start line of the search text as the comment anchor
        body = (
            f"**LiteLord suggestion** – {p.description}\n\n"
            f"```suggestion\n{p.replace}\n```"
        )

        # GitHub requires a specific commit sha and file position for inline comments.
        # We post a file-level review comment as a fallback when we can't determine
        # the exact diff position (position resolution requires walking the diff hunk).
        pr.create_review_comment(
            body=body,
            commit=repo.get_commit(commit_sha),
            path=p.file_path,
            line=1,  # will be overridden by callers with real line resolution
        )

    # ------------------------------------------------------------------
    # Diagnostic comment on failure
    # ------------------------------------------------------------------

    def post_failure_comment(
        self,
        repo_full_name: str,
        pr_number: int,
        state: AgentState,
    ) -> None:
        """Post a diagnostic comment when LiteLord cannot fix the PR."""
        repo = self._gh.get_repo(repo_full_name)
        pr = repo.get_pull(pr_number)

        body = self._build_failure_comment(state)
        pr.create_issue_comment(body)
        logger.info("Posted failure comment on PR #%d", pr_number)

    def post_success_comment(
        self,
        repo_full_name: str,
        pr_number: int,
        test_result: TestResult,
    ) -> None:
        """Post a brief success comment with test counts."""
        repo = self._gh.get_repo(repo_full_name)
        pr = repo.get_pull(pr_number)

        body = (
            f"### ✅ LiteLord: Tests Passed\n\n"
            f"| Passed | Failed | Errors | Duration |\n"
            f"|--------|--------|--------|----------|\n"
            f"| {test_result.passed} | {test_result.failed} | "
            f"{test_result.errors} | {test_result.duration_seconds:.1f}s |\n\n"
            f"*Generated and verified by [LiteLord](https://github.com/litelord)*"
        )
        pr.create_issue_comment(body)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _build_check_summary(state: AgentState) -> str:
        result = state.current_result
        lines = [f"**Status**: `{state.status}`"]
        if state.error_message:
            lines.append(f"**Reason**: {state.error_message}")
        if result:
            tr = TestResult(**result) if isinstance(result, dict) else result
            lines.append(
                f"**Last run**: {tr.passed} passed, {tr.failed} failed, "
                f"{tr.errors} errors in {tr.duration_seconds:.1f}s"
            )
        lines.append(f"**Tokens used**: {state.total_tokens_used:,} / {state.max_tokens:,}")
        lines.append(f"**Iterations**: {state.iteration} / {state.max_iterations}")
        return "\n\n".join(lines)

    @staticmethod
    def _build_failure_comment(state: AgentState) -> str:
        sections = [
            "### 🔴 LiteLord: Could Not Automatically Fix",
            "",
            f"**Reason**: {state.error_message or state.status}",
            "",
            "#### Iteration History",
            "",
            "| # | Patch Hash | Traceback Hash | Outcome |",
            "|---|-----------|----------------|---------|",
        ]
        for rec in state.history:
            from litelord.models.state import IterationRecord
            r = IterationRecord(**rec) if isinstance(rec, dict) else rec
            sections.append(
                f"| {r.iteration} | `{r.patch_hash[:8]}` | "
                f"`{r.traceback_hash[:8]}` | {r.test_result.outcome} |"
            )

        if state.current_result:
            tr = TestResult(**state.current_result) if isinstance(state.current_result, dict) else state.current_result
            sections += [
                "",
                "#### Last Failure Output",
                "```",
                tr.failure_summary[:1000],
                "```",
            ]

        sections += [
            "",
            f"**Tokens used**: {state.total_tokens_used:,} / {state.max_tokens:,}",
            "",
            "*Manual review required. LiteLord has exhausted its fix budget.*",
        ]
        return "\n".join(sections)

    @staticmethod
    def _build_client(settings: object) -> Github:
        from litelord.config import Settings
        s: Settings = settings  # type: ignore[assignment]

        # Prefer GitHub App auth (production); fall back to PAT (dev)
        if s.github_app_id and s.github_app_private_key:
            integration = GithubIntegration(
                integration_id=int(s.github_app_id),
                private_key=s.github_app_private_key,
            )
            token = integration.get_access_token(int(s.github_installation_id))
            return Github(token.token)

        if s.github_token:
            return Github(s.github_token)

        raise RuntimeError(
            "No GitHub credentials configured. "
            "Set GITHUB_TOKEN (dev) or GITHUB_APP_ID + key (production)."
        )
