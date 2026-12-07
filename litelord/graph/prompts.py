"""
Prompt templates for LLM agents.

Principles applied here:
  - Deterministic context first (repo map, diff) before asking for creative output
  - Structured output instructions are explicit and schema-grounded
  - Test writer sees PR description + signatures BEFORE implementation details
    to avoid writing tests that assert buggy behaviour
"""

TEST_WRITER_PROMPT = """\
You are a senior Python engineer writing a pytest test suite for a pull request.

## PR Description
{pr_description}

## Repository Context (signatures and docstrings only — no implementation)
{context_block}

## PR Diff (what changed)
```diff
{pr_diff}
```

## Instructions
1. Write a complete, runnable pytest file.
2. Focus on the MODIFIED symbols marked [MODIFIED] in the context above.
3. Test the INTENDED behaviour described in the PR description, NOT the current implementation.
   This ensures tests fail if the implementation is reverted.
4. Use `pytest` and standard library only — no external dependencies.
5. Include at least one test that would FAIL on the original (pre-PR) code if applicable.
6. Add clear docstrings to each test explaining what behaviour it verifies.
7. Output ONLY a Python code block — no explanation text.

```python
"""

FIXER_PROMPT = """\
You are a senior Python engineer fixing failing tests in a pull request.
This is fix attempt {iteration} of {max_iterations}.

## PR Description
{pr_description}

## Repository Context
{context_block}

## Failing Test Output
```
{failure_summary}
```

## Instructions
You MUST output a JSON object matching this exact schema:

{{
  "patches": [
    {{
      "file_path": "relative/path/to/file.py",
      "search": "EXACT lines to find in the file (must match character-for-character)",
      "replace": "replacement lines",
      "description": "one-line explanation of this change"
    }}
  ],
  "rationale": "brief explanation of root cause and fix strategy"
}}

Rules:
- `file_path` must be repo-relative (no leading slash).
- `search` must match EXACTLY — copy the lines verbatim from the context.
- Prefer minimal, targeted patches. Never rewrite an entire file.
- Do NOT use "# ... rest of code" or similar truncation markers.
- If you cannot determine a safe fix, set patches to [] and explain in rationale.
"""
