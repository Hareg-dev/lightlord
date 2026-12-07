"""
Langfuse tracing integration.

Wraps LangGraph runs with Langfuse traces so every node's token usage,
latency, and failure loops are visible in the observability dashboard.
"""
from __future__ import annotations

import contextlib
import logging
import time
from contextlib import contextmanager
from typing import Any, Generator, Optional

from litelord.config import get_settings

logger = logging.getLogger(__name__)


def get_tracer() -> Optional[Any]:
    """Return a Langfuse client, or None if credentials are not configured."""
    settings = get_settings()
    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        logger.debug("Langfuse credentials not set — tracing disabled")
        return None
    try:
        from langfuse import Langfuse
        return Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host,
        )
    except ImportError:
        logger.warning("langfuse package not installed — tracing disabled")
        return None
    except Exception as exc:
        logger.warning("Failed to initialise Langfuse: %s", exc)
        return None


@contextmanager
def trace_graph_run(
    pr_number: int,
    repo_full_name: str,
) -> Generator[Optional[Any], None, None]:
    """Context manager that wraps one full agent graph run in a Langfuse trace.

    Usage::

        with trace_graph_run(pr_number=42, repo_full_name="owner/repo") as trace:
            result = graph.invoke(state)
    """
    tracer = get_tracer()

    if tracer is None:
        yield None
        return

    trace = tracer.trace(
        name="litelord_pr_run",
        metadata={
            "pr_number": pr_number,
            "repo": repo_full_name,
        },
    )
    start = time.monotonic()

    try:
        yield trace
    except Exception as exc:
        trace.update(
            status_message=f"Graph run failed: {exc}",
            level="ERROR",
        )
        raise
    finally:
        duration = time.monotonic() - start
        trace.update(metadata={"duration_seconds": round(duration, 2)})
        with contextlib.suppress(Exception):
            tracer.flush()


def record_node_span(
    trace: Optional[Any],
    node_name: str,
    tokens_used: int = 0,
    **metadata: Any,
) -> None:
    """Record a single graph node as a Langfuse span."""
    if trace is None:
        return
    with contextlib.suppress(Exception):
        trace.span(
            name=node_name,
            metadata={"tokens_used": tokens_used, **metadata},
        )
