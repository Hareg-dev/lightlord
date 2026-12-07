"""
Parses unified git diffs to extract modified files and their changed line ranges.

Used by RepoMapBuilder to mark which symbols were actually touched in the PR,
so the LLM gets a focused context block rather than the entire repository.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath


@dataclass
class FileDiff:
    """Modified lines for one file in a git diff."""

    path: str                              # repo-relative path
    added_lines: set[int] = field(default_factory=set)
    removed_lines: set[int] = field(default_factory=set)
    is_new_file: bool = False
    is_deleted: bool = False

    @property
    def changed_lines(self) -> set[int]:
        """Union of added and the original positions of removed lines."""
        return self.added_lines | self.removed_lines


# Matches "--- a/path" / "+++ b/path"
_FILE_HEADER_RE = re.compile(r"^(?:---|\+\+\+) [ab]/(.+)$")
# Matches "@@ -start,count +start,count @@"
_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")


class DiffParser:
    """Parses a unified diff string into structured FileDiff objects."""

    def parse(self, diff_text: str) -> list[FileDiff]:
        """Return one FileDiff per modified file found in *diff_text*."""
        result: dict[str, FileDiff] = {}
        current_path: str = ""
        old_line = 0
        new_line = 0

        for raw_line in diff_text.splitlines():
            # New file header
            if raw_line.startswith("+++ b/"):
                current_path = raw_line[6:]
                if current_path not in result:
                    result[current_path] = FileDiff(path=current_path)
                continue

            if raw_line.startswith("--- /dev/null"):
                # Mark next +++ file as new
                continue

            if raw_line.startswith("+++ /dev/null"):
                if current_path in result:
                    result[current_path].is_deleted = True
                continue

            if raw_line.startswith("diff --git"):
                continue

            if raw_line.startswith("new file"):
                if current_path in result:
                    result[current_path].is_new_file = True
                continue

            # Hunk header: @@ -old_start +new_start @@
            m = _HUNK_HEADER_RE.match(raw_line)
            if m:
                old_line = int(m.group(1))
                new_line = int(m.group(2))
                continue

            if not current_path:
                continue

            fd = result[current_path]

            if raw_line.startswith("+") and not raw_line.startswith("+++"):
                fd.added_lines.add(new_line)
                new_line += 1
            elif raw_line.startswith("-") and not raw_line.startswith("---"):
                fd.removed_lines.add(old_line)
                old_line += 1
            else:
                # Context line
                old_line += 1
                new_line += 1

        return list(result.values())

    def modified_python_files(self, diff_text: str) -> list[FileDiff]:
        """Filter to only .py files, excluding deleted files."""
        return [
            fd for fd in self.parse(diff_text)
            if fd.path.endswith(".py") and not fd.is_deleted
        ]
