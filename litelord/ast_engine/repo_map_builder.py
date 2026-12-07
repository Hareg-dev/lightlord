"""
Builds a Repo Map from a git diff and the filesystem.

The Repo Map is the context payload sent to LLM agents. It contains:
  - Import lines (for dependency tracing)
  - Function/class signatures + type annotations
  - Docstrings (truncated to 200 chars)
  - [MODIFIED] markers on symbols touched in the PR

Function bodies of unmodified files are stripped entirely.
"""
from __future__ import annotations

import logging
from pathlib import Path

from litelord.ast_engine.diff_parser import DiffParser, FileDiff
from litelord.ast_engine.extractor import ASTExtractor
from litelord.models.repo_map import RepoMap

logger = logging.getLogger(__name__)


class RepoMapBuilder:
    """Constructs RepoMap objects for every modified Python file in a PR."""

    def __init__(self) -> None:
        self._extractor = ASTExtractor()
        self._diff_parser = DiffParser()

    def build_from_diff(
        self,
        diff_text: str,
        repo_root: Path,
    ) -> list[RepoMap]:
        """Build a RepoMap for each modified Python file.

        Args:
            diff_text: Raw unified diff string from `git diff base...head`.
            repo_root: Absolute path to the repository on disk.

        Returns:
            One RepoMap per modified .py file that exists on disk.
        """
        file_diffs = self._diff_parser.modified_python_files(diff_text)
        maps: list[RepoMap] = []

        for fd in file_diffs:
            full_path = repo_root / fd.path
            if not full_path.exists():
                logger.warning("File in diff not found on disk: %s", fd.path)
                continue

            try:
                source = full_path.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                logger.error("Could not read %s: %s", fd.path, exc)
                continue

            symbols = self._extractor.extract_symbols(
                source=source,
                file_path=fd.path,
                modified_lines=fd.changed_lines,
            )
            imports = self._extractor.extract_imports(source)

            maps.append(RepoMap(
                file_path=fd.path,
                symbols=symbols,
                imports=imports,
            ))

        return maps

    def build_context_string(self, repo_maps: list[RepoMap]) -> str:
        """Render all repo maps into a single context block for prompt injection."""
        blocks = [rm.to_context_block() for rm in repo_maps]
        return "\n\n".join(blocks)

    def read_lines(
        self,
        repo_root: Path,
        file_path: str,
        start: int,
        end: int,
    ) -> str:
        """Provide the Fixer agent a targeted line-range read tool.

        The agent calls this instead of receiving entire file contents upfront,
        keeping token usage proportional to what it actually needs.

        Args:
            repo_root: Absolute repository root.
            file_path: Repo-relative path to the file.
            start: 1-indexed start line (inclusive).
            end: 1-indexed end line (inclusive).

        Returns:
            The requested lines as a string, with line numbers prepended.
        """
        full_path = repo_root / file_path
        if not full_path.exists():
            return f"# File not found: {file_path}"

        lines = full_path.read_text(encoding="utf-8", errors="replace").splitlines()
        selected = lines[max(0, start - 1) : end]
        numbered = [f"{start + i:4d} | {line}" for i, line in enumerate(selected)]
        return "\n".join(numbered)
