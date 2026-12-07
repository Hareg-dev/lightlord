"""Repo-map models produced by the AST engine."""
from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel


class SymbolKind(str, Enum):
    FUNCTION = "function"
    CLASS = "class"
    METHOD = "method"
    IMPORT = "import"
    VARIABLE = "variable"


class FileSymbol(BaseModel):
    """One symbol extracted from a source file by tree-sitter."""

    name: str
    kind: SymbolKind
    start_line: int
    end_line: int
    signature: str          # e.g. "def process(user: User, ctx: Context) -> Result"
    docstring: Optional[str] = None
    is_modified: bool = False   # True if this symbol was touched in the PR diff


class RepoMap(BaseModel):
    """Lightweight representation of repository structure for LLM context.

    Contains function/class signatures and type annotations ONLY.
    Function bodies of unmodified files are stripped to save tokens.
    """

    file_path: str
    language: str = "python"
    symbols: list[FileSymbol] = []
    imports: list[str] = []         # raw import lines for quick dependency tracing

    def modified_symbols(self) -> list[FileSymbol]:
        return [s for s in self.symbols if s.is_modified]

    def to_context_block(self) -> str:
        """Render as a compact, LLM-readable context block."""
        lines = [f"# {self.file_path}"]
        for imp in self.imports:
            lines.append(imp)
        lines.append("")
        for sym in self.symbols:
            marker = " [MODIFIED]" if sym.is_modified else ""
            lines.append(f"{sym.signature}{marker}  # L{sym.start_line}–{sym.end_line}")
            if sym.docstring:
                lines.append(f'    """{sym.docstring[:200]}"""')
        return "\n".join(lines)
