"""
Sandbox backends for executing LLM-generated pytest suites.

Default: Python subprocess sandbox (no Docker, no daemon, runs anywhere).
Upgrade: E2B Firecracker microVMs (set SANDBOX_BACKEND=e2b in .env).

Usage::

    from litelord.sandbox import get_sandbox_runner

    runner = get_sandbox_runner()
    result = runner.run_tests(repo_path=Path("/tmp/repo"))
"""
from __future__ import annotations

from litelord.sandbox.runner import SandboxRunner

__all__ = ["SandboxRunner", "get_sandbox_runner"]


def get_sandbox_runner() -> SandboxRunner:
    """Return the configured sandbox backend.

    Reads SANDBOX_BACKEND from settings:
      - "subprocess" (default): Python-native subprocess isolation
      - "e2b": E2B Firecracker microVM (requires e2b-code-interpreter + API key)
    """
    import os
    backend = os.getenv("SANDBOX_BACKEND", "subprocess").lower()

    if backend == "e2b":
        from litelord.sandbox.e2b_runner import E2BSandboxRunner
        return E2BSandboxRunner()  # type: ignore[return-value]

    return SandboxRunner()
