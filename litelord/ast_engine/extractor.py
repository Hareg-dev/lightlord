"""
Fault-tolerant Python symbol extractor using tree-sitter.

Why tree-sitter and not stdlib ast?
  - tree-sitter builds partial syntax trees on broken code, so a PR that
    introduces a syntax error doesn't crash the extraction pipeline.
  - It handles encoding edge cases and large files more gracefully.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from litelord.models.repo_map import FileSymbol, SymbolKind

logger = logging.getLogger(__name__)

# tree-sitter query that matches top-level and class-method definitions,
# imports, and class declarations.
_PYTHON_SYMBOLS_QUERY = """
(function_definition
  name: (identifier) @func.name
  parameters: (parameters) @func.params
  return_type: (_)? @func.return_type
) @func.def

(class_definition
  name: (identifier) @class.name
  superclasses: (argument_list)? @class.bases
) @class.def

(import_statement) @import
(import_from_statement) @import
"""


class ASTExtractor:
    """Extracts symbols from Python source using tree-sitter.

    Falls back to a line-scan heuristic if tree-sitter is unavailable,
    ensuring the pipeline never hard-crashes on a parse error.
    """

    def __init__(self) -> None:
        self._parser = self._build_parser()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def extract_symbols(
        self,
        source: str,
        file_path: str,
        modified_lines: Optional[set[int]] = None,
    ) -> list[FileSymbol]:
        """Return all symbols in *source*, marking those that overlap *modified_lines*.

        Args:
            source: Full file content as a string.
            file_path: Repo-relative path (for error messages only).
            modified_lines: Set of 1-indexed line numbers changed in the PR diff.

        Returns:
            List of FileSymbol, one per top-level function, class, or method.
        """
        if self._parser is None:
            logger.warning("tree-sitter unavailable, falling back to heuristic for %s", file_path)
            return self._heuristic_extract(source, modified_lines)

        try:
            return self._ts_extract(source, file_path, modified_lines or set())
        except Exception:
            logger.exception("tree-sitter extraction failed for %s, using heuristic", file_path)
            return self._heuristic_extract(source, modified_lines)

    def extract_imports(self, source: str) -> list[str]:
        """Return all import lines from *source* (raw strings)."""
        lines = []
        for line in source.splitlines():
            stripped = line.strip()
            if stripped.startswith("import ") or stripped.startswith("from "):
                lines.append(stripped)
        return lines

    # ------------------------------------------------------------------
    # tree-sitter extraction
    # ------------------------------------------------------------------

    def _ts_extract(
        self,
        source: str,
        file_path: str,
        modified_lines: set[int],
    ) -> list[FileSymbol]:
        symbols: list[FileSymbol] = []
        source_bytes = source.encode("utf-8")
        tree = self._parser.parse(source_bytes)  # type: ignore[union-attr]
        source_lines = source.splitlines()

        def visit(node: object, class_name: Optional[str] = None) -> None:
            # We access tree-sitter node attributes dynamically to avoid
            # importing the C extension types at module level.
            node_type = getattr(node, "type", "")
            children = getattr(node, "children", [])
            start_line: int = getattr(getattr(node, "start_point", (0, 0)), "__getitem__", lambda i: 0)(0) + 1
            end_line: int = getattr(getattr(node, "end_point", (0, 0)), "__getitem__", lambda i: 0)(0) + 1

            if node_type == "function_definition":
                name = self._child_text(node, "name", source_bytes)
                params = self._child_text(node, "parameters", source_bytes)
                return_type = self._child_text(node, "return_type", source_bytes)
                sig = self._build_func_signature(
                    name, params, return_type,
                    is_method=class_name is not None
                )
                docstring = self._extract_docstring(node, source_bytes)
                kind = SymbolKind.METHOD if class_name else SymbolKind.FUNCTION
                is_modified = bool(modified_lines & set(range(start_line, end_line + 1)))
                symbols.append(FileSymbol(
                    name=f"{class_name}.{name}" if class_name else name,
                    kind=kind,
                    start_line=start_line,
                    end_line=end_line,
                    signature=sig,
                    docstring=docstring,
                    is_modified=is_modified,
                ))
                # Don't recurse into nested functions — they bloat the repo map

            elif node_type == "class_definition":
                name = self._child_text(node, "name", source_bytes)
                bases = self._child_text(node, "argument_list", source_bytes)
                sig = f"class {name}({bases})" if bases else f"class {name}"
                docstring = self._extract_docstring(node, source_bytes)
                is_modified = bool(modified_lines & set(range(start_line, end_line + 1)))
                symbols.append(FileSymbol(
                    name=name,
                    kind=SymbolKind.CLASS,
                    start_line=start_line,
                    end_line=end_line,
                    signature=sig,
                    docstring=docstring,
                    is_modified=is_modified,
                ))
                # Recurse into class body to pick up methods
                for child in children:
                    visit(child, class_name=name)
            else:
                for child in children:
                    visit(child, class_name=class_name)

        visit(tree.root_node)
        return symbols

    # ------------------------------------------------------------------
    # Fallback heuristic (regex-based, works without tree-sitter)
    # ------------------------------------------------------------------

    @staticmethod
    def _heuristic_extract(
        source: str,
        modified_lines: Optional[set[int]],
    ) -> list[FileSymbol]:
        """Simple line-scan that finds def/class declarations."""
        import re
        symbols: list[FileSymbol] = []
        ml = modified_lines or set()
        lines = source.splitlines()
        func_re = re.compile(r"^(\s*)(async\s+)?def\s+(\w+)\s*(\(.*\))\s*(->\s*.+)?:")
        class_re = re.compile(r"^(\s*)class\s+(\w+)(\(.*\))?:")

        for i, line in enumerate(lines, start=1):
            m = func_re.match(line)
            if m:
                indent, _, name, params, ret = m.groups()
                sig = f"{'async ' if _ else ''}def {name}{params}{' ' + ret.strip() if ret else ''}"
                symbols.append(FileSymbol(
                    name=name,
                    kind=SymbolKind.FUNCTION if not indent else SymbolKind.METHOD,
                    start_line=i,
                    end_line=i,
                    signature=sig,
                    is_modified=(i in ml),
                ))
                continue
            m = class_re.match(line)
            if m:
                _, name, bases = m.groups()
                sig = f"class {name}{bases or ''}"
                symbols.append(FileSymbol(
                    name=name,
                    kind=SymbolKind.CLASS,
                    start_line=i,
                    end_line=i,
                    signature=sig,
                    is_modified=(i in ml),
                ))
        return symbols

    # ------------------------------------------------------------------
    # tree-sitter helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _child_text(node: object, field_name: str, source: bytes) -> str:
        child = getattr(node, "child_by_field_name", lambda _: None)(field_name)
        if child is None:
            return ""
        start = getattr(child, "start_byte", 0)
        end = getattr(child, "end_byte", 0)
        return source[start:end].decode("utf-8", errors="replace")

    @staticmethod
    def _extract_docstring(node: object, source: bytes) -> Optional[str]:
        """Return the first string literal inside a function/class body, if any."""
        body = getattr(node, "child_by_field_name", lambda _: None)("body")
        if body is None:
            return None
        children = getattr(body, "children", [])
        for child in children:
            if getattr(child, "type", "") == "expression_statement":
                expr_children = getattr(child, "children", [])
                for expr in expr_children:
                    if getattr(expr, "type", "") == "string":
                        start = getattr(expr, "start_byte", 0)
                        end = getattr(expr, "end_byte", 0)
                        raw = source[start:end].decode("utf-8", errors="replace")
                        return raw.strip('"""').strip("'''").strip()
        return None

    @staticmethod
    def _build_func_signature(
        name: str,
        params: str,
        return_type: str,
        is_method: bool,
    ) -> str:
        prefix = "    def " if is_method else "def "
        sig = f"{prefix}{name}{params}"
        if return_type:
            sig += f" -> {return_type.lstrip('- >')}"
        return sig

    @staticmethod
    def _build_parser() -> Optional[object]:
        """Construct a tree-sitter Parser for Python, returning None on failure."""
        try:
            import tree_sitter_python as tspython
            from tree_sitter import Language, Parser

            PY_LANGUAGE = Language(tspython.language())
            parser = Parser(PY_LANGUAGE)
            return parser
        except Exception as exc:
            logger.warning("Could not initialise tree-sitter parser: %s", exc)
            return None
