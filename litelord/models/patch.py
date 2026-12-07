"""
Structured patch models.

The Fixer agent MUST output SearchReplacePatch blocks, never full-file rewrites.
This prevents truncation ("# ... rest of code") and makes diffs reviewable.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from pydantic import BaseModel, field_validator, model_validator


class SearchReplacePatch(BaseModel):
    """A single Search/Replace operation on one file.

    Analogous to Aider's SEARCH/REPLACE blocks, but Pydantic-validated
    so malformed patches are rejected before touching the filesystem.
    """

    file_path: str
    search: str
    replace: str
    description: str = ""

    @field_validator("search")
    @classmethod
    def search_must_not_be_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("search block cannot be empty — use an append patch instead")
        return v

    @field_validator("file_path")
    @classmethod
    def path_must_be_relative(cls, v: str) -> str:
        p = Path(v)
        if p.is_absolute():
            raise ValueError(f"file_path must be repo-relative, got absolute path: {v}")
        return v

    @model_validator(mode="after")
    def search_and_replace_must_differ(self) -> "SearchReplacePatch":
        if self.search == self.replace:
            raise ValueError("search and replace are identical — this patch is a no-op")
        return self

    def apply(self, source: str) -> str:
        """Apply this patch to *source* and return the modified text.

        Raises ValueError if the search string is not found (prevents silent
        misapplication on wrong files or outdated context).
        """
        if self.search not in source:
            raise ValueError(
                f"Search string not found in {self.file_path}.\n"
                f"Search block (first 120 chars): {self.search[:120]!r}"
            )
        return source.replace(self.search, self.replace, 1)

    def content_hash(self) -> str:
        payload = f"{self.file_path}:{self.search}:{self.replace}"
        return hashlib.sha256(payload.encode()).hexdigest()


class PatchSet(BaseModel):
    """An ordered collection of patches produced by one Fixer agent response."""

    patches: list[SearchReplacePatch]
    rationale: str = ""

    @field_validator("patches")
    @classmethod
    def at_least_one_patch(cls, v: list[SearchReplacePatch]) -> list[SearchReplacePatch]:
        if not v:
            raise ValueError("PatchSet must contain at least one patch")
        return v

    def content_hash(self) -> str:
        """Stable hash of the full patch set for oscillation detection."""
        combined = "|".join(p.content_hash() for p in self.patches)
        return hashlib.sha256(combined.encode()).hexdigest()
