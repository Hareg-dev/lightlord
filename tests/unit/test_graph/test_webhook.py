"""Unit tests for the FastAPI webhook handler."""
import hashlib
import hmac
import json
import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch

from litelord.api.app import app

client = TestClient(app)

SECRET = "test_webhook_secret"

def _sign(body: bytes) -> str:
    return "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()


def _pr_payload(action: str = "opened") -> dict:
    return {
        "action": action,
        "pull_request": {
            "number": 42,
            "title": "Fix auth bug",
            "body": "Fixes the login issue",
            "head": {"sha": "abc123def456"},
            "base": {"sha": "000000000000"},
            "diff_url": "https://github.com/owner/repo/pull/42.diff",
        },
        "repository": {
            "full_name": "owner/repo",
            "clone_url": "https://github.com/owner/repo.git",
        },
    }


@patch("litelord.api.webhook.review_pull_request")
@patch("litelord.api.webhook.get_settings")
def test_valid_webhook_returns_202(mock_settings, mock_task):
    settings = mock_settings.return_value
    settings.github_webhook_secret = SECRET

    body = json.dumps(_pr_payload()).encode()
    response = client.post(
        "/webhooks/github",
        content=body,
        headers={
            "X-GitHub-Event": "pull_request",
            "X-Hub-Signature-256": _sign(body),
            "Content-Type": "application/json",
        },
    )
    assert response.status_code == 202
    assert response.json()["accepted"] is True
    mock_task.delay.assert_called_once()


@patch("litelord.api.webhook.get_settings")
def test_invalid_signature_returns_401(mock_settings):
    settings = mock_settings.return_value
    settings.github_webhook_secret = SECRET

    body = json.dumps(_pr_payload()).encode()
    response = client.post(
        "/webhooks/github",
        content=body,
        headers={
            "X-GitHub-Event": "pull_request",
            "X-Hub-Signature-256": "sha256=invalidsignature",
            "Content-Type": "application/json",
        },
    )
    assert response.status_code == 401


@patch("litelord.api.webhook.review_pull_request")
@patch("litelord.api.webhook.get_settings")
def test_non_pr_event_not_accepted(mock_settings, mock_task):
    settings = mock_settings.return_value
    settings.github_webhook_secret = SECRET

    body = json.dumps({"action": "created"}).encode()
    response = client.post(
        "/webhooks/github",
        content=body,
        headers={
            "X-GitHub-Event": "push",
            "X-Hub-Signature-256": _sign(body),
            "Content-Type": "application/json",
        },
    )
    assert response.status_code == 202
    assert response.json()["accepted"] is False
    mock_task.delay.assert_not_called()


@patch("litelord.api.webhook.review_pull_request")
@patch("litelord.api.webhook.get_settings")
def test_closed_action_not_accepted(mock_settings, mock_task):
    settings = mock_settings.return_value
    settings.github_webhook_secret = SECRET

    body = json.dumps(_pr_payload(action="closed")).encode()
    response = client.post(
        "/webhooks/github",
        content=body,
        headers={
            "X-GitHub-Event": "pull_request",
            "X-Hub-Signature-256": _sign(body),
            "Content-Type": "application/json",
        },
    )
    assert response.json()["accepted"] is False
    mock_task.delay.assert_not_called()
