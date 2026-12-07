# LiteLord

**Autonomous PR Reviewer & Test Generator**

LiteLord is a production-grade agentic system that reviews GitHub pull requests, generates tests, runs them in isolated containers, and proposes fixes — posting inline GitHub suggestions back to the PR thread.

```
PR Opened → Webhook → Queue → [AST Context Engine]
                                     ↓
                              [Test Writer Agent]
                                     ↓
                           [Sandbox Executor (Docker)]
                                 ↙         ↘
                            PASS           FAIL
                              ↓               ↓
                        GitHub ✅      [Fixer Agent (N≤4)]
                                             ↓
                                    [Sandbox Executor]
                                         ↙       ↘
                                     PASS         FAIL / Oscillation
                                       ↓               ↓
                                 GitHub ✅     GitHub 🔴 + Partial Diagnostic
```

---

## Architecture

| Layer | Technology | Role |
|---|---|---|
| Orchestration | LangGraph | Cyclic agent graph with persistent state |
| API / Ingress | FastAPI | HMAC-verified webhook receiver, 202 Accepted immediately |
| Queue | Celery + Redis | Background job execution, decoupled from webhook timeout |
| Code Parsing | tree-sitter | Fault-tolerant AST extraction and repo-map generation |
| Sandbox | docker-py (Docker SDK) | Ephemeral containers, `network_mode=none`, resource-capped |
| GitHub API | PyGithub | PR comments, inline suggestions, GitHub Checks API |
| Observability | Langfuse | Token tracking, latency per graph node, failure loop tracing |
| LLM | OpenAI / Anthropic | Structured output via Pydantic, never raw string responses |

---

## Milestones

| # | Branch | Description |
|---|---|---|
| 1 | `milestone/1-sandbox` | Standalone Docker sandbox runner with pytest capture |
| 2 | `milestone/2-ast-engine` | tree-sitter extractor → dependency slice + repo-map |
| 3 | `milestone/3-cyclic-graph` | LangGraph agent loop with Search/Replace patching, state hashing |
| 4 | `milestone/4-webhook-evals` | FastAPI + Redis webhook, GitHub integration, eval harness |

---

## Hard Constraints (Baked In)

- **Zero network egress** in sandbox containers (`network_mode="none"`)
- **Resource caps**: `mem_limit=512m`, `cpu_quota=50000`, `timeout=30s`
- **Max fix iterations**: N = 4
- **Token ceiling**: 50k tokens per PR run (tracked in graph state)
- **Oscillation detection**: SHA-256 hash of diff/traceback; break loop if `state_t == state_t-1` or `state_t-2`

---

## Project Structure

```
litelord/
├── litelord/
│   ├── api/              # FastAPI app + webhook handler
│   ├── worker/           # Celery tasks
│   ├── graph/            # LangGraph nodes and state definitions
│   ├── ast_engine/       # tree-sitter repo-map and dependency extractor
│   ├── sandbox/          # Docker execution wrapper
│   ├── github_client/    # PyGithub wrapper (comments, checks, suggestions)
│   ├── models/           # Pydantic schemas (patches, test output, graph state)
│   └── observability/    # Langfuse tracing helpers
├── tests/
├── docker/
│   ├── sandbox/          # Base Dockerfile for sandboxed test execution
│   └── worker/           # Dockerfile for Celery worker
├── docs/
├── pyproject.toml
├── docker-compose.yml
└── .env.example
```

---

## Publishing to GitHub

```bash
# 1. Create the repo on GitHub (empty, no auto-init)
#    Then push everything — all branches and tags in one go:

git remote add origin https://github.com/<you>/litelord.git

# Push main + all milestone branches
git push -u origin main
git push origin milestone/1-sandbox milestone/2-ast-engine \
                   milestone/3-cyclic-graph milestone/4-webhook-evals

# Push all version tags
git push origin --tags
```

The public repo will then show:
- `main` with the full merge history (each milestone visible as a branch-off)
- Four named branches, each with their own atomic commits
- Tags `v0.1.0` → `v0.4.0` aligned to each milestone

---

## Quickstart

```bash
# 1. Clone and set up environment
git clone <repo>
cd litelord
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# 2. Configure secrets
cp .env.example .env
# Fill in GITHUB_WEBHOOK_SECRET, GITHUB_APP_ID, OPENAI_API_KEY, etc.

# 3. Start infrastructure
docker compose up -d redis

# 4. Run the API and worker
uvicorn litelord.api.app:app --reload
celery -A litelord.worker.celery_app worker --loglevel=info
```

---

## Development

```bash
# Run tests
pytest

# Type check
mypy litelord/

# Lint
ruff check litelord/
```
