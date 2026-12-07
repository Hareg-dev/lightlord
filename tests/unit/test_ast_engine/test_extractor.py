"""Unit tests for ASTExtractor — exercises both tree-sitter and heuristic paths."""
import pytest
from litelord.ast_engine.extractor import ASTExtractor
from litelord.models.repo_map import SymbolKind

SAMPLE_SOURCE = '''\
import os
from typing import Optional

class UserService:
    """Manages user lifecycle."""

    def create(self, name: str, email: str) -> "User":
        """Create a new user."""
        pass

    def delete(self, user_id: int) -> bool:
        pass

def standalone_helper(x: int, y: int = 0) -> int:
    """Add two numbers."""
    return x + y
'''

BROKEN_SOURCE = '''\
def broken_func(
    # missing closing paren and colon
    x: int
'''


@pytest.fixture
def extractor() -> ASTExtractor:
    return ASTExtractor()


def test_extracts_class(extractor: ASTExtractor):
    symbols = extractor.extract_symbols(SAMPLE_SOURCE, "service.py")
    names = [s.name for s in symbols]
    assert "UserService" in names


def test_extracts_top_level_function(extractor: ASTExtractor):
    symbols = extractor.extract_symbols(SAMPLE_SOURCE, "service.py")
    names = [s.name for s in symbols]
    assert "standalone_helper" in names


def test_extracts_methods(extractor: ASTExtractor):
    symbols = extractor.extract_symbols(SAMPLE_SOURCE, "service.py")
    kinds = {s.kind for s in symbols}
    assert SymbolKind.METHOD in kinds


def test_modified_lines_marked(extractor: ASTExtractor):
    # standalone_helper is at line 15; mark it as modified
    symbols = extractor.extract_symbols(SAMPLE_SOURCE, "service.py", modified_lines={15})
    modified = [s for s in symbols if s.is_modified]
    assert any("helper" in s.name for s in modified)


def test_does_not_crash_on_broken_syntax(extractor: ASTExtractor):
    """tree-sitter is fault-tolerant; heuristic fallback must also not raise."""
    symbols = extractor.extract_symbols(BROKEN_SOURCE, "broken.py")
    # We don't assert specific output — just that it doesn't throw
    assert isinstance(symbols, list)


def test_extract_imports(extractor: ASTExtractor):
    imports = extractor.extract_imports(SAMPLE_SOURCE)
    assert any("import os" in imp for imp in imports)
    assert any("from typing" in imp for imp in imports)


def test_class_symbol_kind(extractor: ASTExtractor):
    symbols = extractor.extract_symbols(SAMPLE_SOURCE, "service.py")
    class_sym = next(s for s in symbols if s.name == "UserService")
    assert class_sym.kind == SymbolKind.CLASS
