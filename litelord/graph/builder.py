"""
LangGraph graph construction.

The graph encodes the full cyclic agent loop:

    build_context
         │
    write_tests
         │
    run_baseline        ← Stage A: verify tests fail on base branch
         │
    run_tests           ← Stage B: run against PR head
         │
    route_after_run ────────────────────┐
         │ (FAIL, budget ok, no oscillation)   │ (PASS)
    fix_code                            post_success
         │
    apply_patch
         │
    run_tests  (cycle back, capped at max_iterations)
         │
    post_failure  (oscillation / budget / exhausted)
"""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from litelord.graph.nodes import (
    apply_patch,
    build_context,
    fix_code,
    post_failure,
    post_success,
    route_after_run,
    run_baseline,
    run_tests,
    write_tests,
)


def build_graph() -> StateGraph:
    """Construct and compile the LangGraph agent graph.

    Returns a compiled graph that accepts a state dict and streams
    node updates as it executes.
    """
    graph = StateGraph(dict)

    # Register nodes
    graph.add_node("build_context", build_context)
    graph.add_node("write_tests", write_tests)
    graph.add_node("run_baseline", run_baseline)
    graph.add_node("run_tests", run_tests)
    graph.add_node("fix_code", fix_code)
    graph.add_node("apply_patch", apply_patch)
    graph.add_node("post_success", post_success)
    graph.add_node("post_failure", post_failure)

    # Linear edges (happy path and setup)
    graph.add_edge(START, "build_context")
    graph.add_edge("build_context", "write_tests")
    graph.add_edge("write_tests", "run_baseline")
    graph.add_edge("run_baseline", "run_tests")

    # Conditional edge after every test run
    graph.add_conditional_edges(
        "run_tests",
        route_after_run,
        {
            "post_success": "post_success",
            "post_failure": "post_failure",
            "fix_code": "fix_code",
        },
    )

    # Fix cycle
    graph.add_edge("fix_code", "apply_patch")
    graph.add_edge("apply_patch", "run_tests")  # loop back

    # Terminal nodes
    graph.add_edge("post_success", END)
    graph.add_edge("post_failure", END)

    return graph.compile()
