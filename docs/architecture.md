# Architecture Decision Records

## ADR-001: LangGraph over raw LangChain chains

**Decision**: Use LangGraph for orchestration.

**Rationale**: The fix loop is inherently cyclic (Test → Run → Fail → Fix → Run).
LangGraph models this as an explicit state machine graph with typed edges. Plain
LangChain chains are acyclic by design, forcing awkward manual recursion to
implement retry logic. LangGraph also gives us:
- Persistent, inspectable state between nodes
- Conditional edges (the `route_after_run` function)
- Built-in streaming so the Celery task can emit progress

---

## ADR-002: tree-sitter over stdlib ast

**Decision**: Use tree-sitter for Python AST extraction.

**Rationale**: stdlib `ast` raises `SyntaxError` on broken code. A PR that
introduces a syntax error would crash the context-building phase before any LLM
call. tree-sitter builds partial syntax trees on broken input, keeping the
pipeline alive. It also handles encoding edge cases more gracefully.

Fallback: if tree-sitter is unavailable (import error), `ASTExtractor` falls
back to a regex line-scanner. The pipeline never hard-crashes on a parse error.

---

## ADR-003: Search/Replace patches over full-file rewrites

**Decision**: Force the Fixer agent to output `SearchReplacePatch` blocks.

**Rationale**: LLMs truncate large files with `# ... rest of code`. A 400-line
file rewrite will silently lose code. Targeted Search/Replace blocks:
- Are Pydantic-validated before touching the filesystem
- Fail loudly if the search string is not found (stale context)
- Produce reviewable, minimal diffs

---

## ADR-004: Celery + Redis over async FastAPI background tasks

**Decision**: Use Celery with Redis as the job queue.

**Rationale**: GitHub webhook callbacks time out after 10 seconds. FastAPI
`BackgroundTasks` run in-process and don't survive worker restarts. Celery
gives us durable queuing, retries on worker crash (`acks_late=True`), and
the ability to scale workers independently.

---

## ADR-005: network_mode="none" as a hard runtime constraint

**Decision**: All sandbox containers run with `network_mode="none"`.

**Rationale**: An LLM might hallucinate a test that makes an HTTP call to an
external service, exfiltrating environment variables or triggering unintended
side effects. Network isolation is enforced at the Docker API level, not inside
the container, so a compromised test binary cannot bypass it.
