"""Unit tests for SearchReplacePatch validation and application."""
import pytest
from pydantic import ValidationError
from litelord.models.patch import SearchReplacePatch, PatchSet


def test_patch_applies_correctly():
    source = "def add(x, y):\n    return x - y\n"
    patch = SearchReplacePatch(
        file_path="math_ops.py",
        search="    return x - y",
        replace="    return x + y",
        description="Fix subtraction bug",
    )
    result = patch.apply(source)
    assert "return x + y" in result
    assert "return x - y" not in result


def test_patch_raises_when_search_not_found():
    patch = SearchReplacePatch(
        file_path="math_ops.py",
        search="this string does not exist",
        replace="something",
    )
    with pytest.raises(ValueError, match="Search string not found"):
        patch.apply("def foo(): pass")


def test_empty_search_raises_validation_error():
    with pytest.raises(ValidationError, match="search block cannot be empty"):
        SearchReplacePatch(file_path="f.py", search="   ", replace="x")


def test_absolute_path_raises_validation_error():
    with pytest.raises(ValidationError, match="repo-relative"):
        SearchReplacePatch(file_path="/absolute/path.py", search="a", replace="b")


def test_identical_search_replace_raises():
    with pytest.raises(ValidationError, match="no-op"):
        SearchReplacePatch(file_path="f.py", search="x = 1", replace="x = 1")


def test_patch_set_requires_at_least_one_patch():
    with pytest.raises(ValidationError, match="at least one patch"):
        PatchSet(patches=[])


def test_patch_set_content_hash_is_stable():
    patch = SearchReplacePatch(file_path="f.py", search="old", replace="new")
    ps1 = PatchSet(patches=[patch])
    ps2 = PatchSet(patches=[patch])
    assert ps1.content_hash() == ps2.content_hash()


def test_different_patches_have_different_hashes():
    p1 = PatchSet(patches=[SearchReplacePatch(file_path="f.py", search="a", replace="b")])
    p2 = PatchSet(patches=[SearchReplacePatch(file_path="f.py", search="a", replace="c")])
    assert p1.content_hash() != p2.content_hash()
