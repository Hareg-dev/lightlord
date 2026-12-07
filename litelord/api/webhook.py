"""
GitHub webhook receiver.

Security model:
  1. Verify HMAC-SHA256 signature BEFORE reading any payload content.
  2. Return 202 Accepted immediately after enqueuing — GitHub times out at 10s.
  3. All actual work happens in the Celery worker.

Supported events: pull_request (opened, synchronize, reopened)
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Request, status

from litelord.config import get_settings
from litelord.worker.tasks import review_pull_request

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks", tags=["webhooks"])

# PR actions that should trigger a review
_REVIEWABLE_ACTIONS = {"opened", "synchronize", "reopened"}


@router.post("/github", status_code=status.HTTP_202_ACCEPTED)
async def github_webhook(
    request: Request,
    x_github_event: Annotated[str, Header()] = "",
    x_hub_signature_256: Annotated[str, Header()] = "",
) -> dict:
    """Receive and dispatch GitHub webhook events.

    Returns 202 immediately; actual review work is enqueued to Celery.
    """
    raw_body = await request.body()

    # --- Step 1: HMAC signature verification ---
    _verify_signature(raw_body, x_hub_signature_256)

    # --- Step 2: Only handle pull_request events ---
    if x_github_event != "pull_request":
        logger.debug("Ignoring event type: %s", x_github_event)
        return {"accepted": False, "reason": f"event '{x_github_event}' not handled"}

    payload = json.loads(raw_body)
    action: str = payload.get("action", "")

    if action not in _REVIEWABLE_ACTIONS:
        return {"accepted": False, "reason": f"action '{action}' not reviewable"}

    # --- Step 3: Extract PR metadata ---
    pr = payload["pull_request"]
    repo = payload["repository"]

    pr_number: int = pr["number"]
    repo_full_name: str = repo["full_name"]
    head_sha: str = pr["head"]["sha"]
    base_sha: str = pr["base"]["sha"]
    clone_url: str = repo["clone_url"]
    pr_title: str = pr.get("title", "")
    pr_body: str = pr.get("body") or ""
    pr_description = f"{pr_title}\n\n{pr_body}".strip()

    # The diff is fetched inside the worker (after the token is resolved there)
    # We pass the diff_url so the worker can retrieve it with authentication.
    diff_url: str = pr.get("diff_url", "")

    logger.info(
        "Enqueueing review for PR #%d on %s (action=%s)",
        pr_number, repo_full_name, action,
    )

    # --- Step 4: Enqueue background task ---
    # We fetch the actual diff inside the task so this handler stays fast.
    review_pull_request.delay(
        pr_number=pr_number,
        repo_full_name=repo_full_name,
        head_sha=head_sha,
        base_sha=base_sha,
        pr_diff="",         # fetched inside the task via GitHub API
        pr_description=pr_description,
        clone_url=clone_url,
        diff_url=diff_url,
    )

    return {
        "accepted": True,
        "pr_number": pr_number,
        "repo": repo_full_name,
    }


def _verify_signature(body: bytes, signature_header: str) -> None:
    """Raise HTTP 401 if the HMAC-SHA256 signature does not match.

    Uses hmac.compare_digest to prevent timing attacks.
    """
    settings = get_settings()
    secret = settings.github_webhook_secret

    if not secret:
        logger.warning("GITHUB_WEBHOOK_SECRET is not set — skipping signature check")
        return

    if not signature_header.startswith("sha256="):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or malformed X-Hub-Signature-256 header",
        )

    expected = "sha256=" + hmac.new(
        secret.encode(),
        body,
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(expected, signature_header):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Signature mismatch — webhook secret incorrect",
        )
