# Branching Strategy

LiteLord uses a **milestone branch** model. Each milestone is developed on its
own branch, reviewed via a PR into `main`, and merged with a merge commit that
preserves the branch history.

```
main
 ├── milestone/1-sandbox          → Sandbox runner (subprocess isolation)
 ├── milestone/2-ast-engine       → tree-sitter extractor + repo-map builder
 ├── milestone/3-cyclic-graph     → LangGraph agent loop + patch validation
 └── milestone/4-webhook-evals   → FastAPI webhook + Celery + eval harness
```

## Commit conventions

Format: `<type>(<scope>): <imperative summary>`

| Type | When to use |
|------|-------------|
| `feat` | New capability |
| `fix` | Bug fix |
| `refactor` | Code change without behaviour change |
| `test` | Tests only |
| `docs` | Documentation only |
| `chore` | Build / config / CI |

Examples:
```
feat(sandbox): add Python subprocess runner with network blocking
feat(sandbox): add E2B Firecracker backend as opt-in upgrade
test(sandbox): add unit tests covering timeout and secret stripping
chore: remove docker dependency, add RestrictedPython + psutil
```

## Branch lifecycle

1. `git checkout -b milestone/N-name` from `main`
2. Commit in small, atomic units (one behaviour per commit)
3. Open a PR — title mirrors the milestone description
4. Squash only if the branch has noisy WIP commits; prefer merge commits
   so the per-commit history is visible on the public repo
5. After merge, tag the tip: `git tag v0.N.0`
