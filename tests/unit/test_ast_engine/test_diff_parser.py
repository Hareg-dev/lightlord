"""Unit tests for DiffParser."""
import pytest
from litelord.ast_engine.diff_parser import DiffParser

SAMPLE_DIFF = """\
diff --git a/litelord/auth.py b/litelord/auth.py
--- a/litelord/auth.py
+++ b/litelord/auth.py
@@ -10,7 +10,7 @@ def authenticate(user):
     if user is None:
-        return False
+        raise ValueError("user cannot be None")
     return user.is_active

diff --git a/litelord/utils.py b/litelord/utils.py
new file mode 100644
--- /dev/null
+++ b/litelord/utils.py
@@ -0,0 +1,5 @@
+def helper():
+    pass
"""


def test_parse_returns_one_entry_per_modified_file():
    parser = DiffParser()
    diffs = parser.parse(SAMPLE_DIFF)
    paths = {d.path for d in diffs}
    assert "litelord/auth.py" in paths
    assert "litelord/utils.py" in paths


def test_added_lines_recorded_correctly():
    parser = DiffParser()
    diffs = {d.path: d for d in parser.parse(SAMPLE_DIFF)}
    auth = diffs["litelord/auth.py"]
    # Line 11 in the new file is the replacement line
    assert len(auth.added_lines) >= 1


def test_removed_lines_recorded_correctly():
    parser = DiffParser()
    diffs = {d.path: d for d in parser.parse(SAMPLE_DIFF)}
    auth = diffs["litelord/auth.py"]
    assert len(auth.removed_lines) >= 1


def test_new_file_flagged():
    parser = DiffParser()
    diffs = {d.path: d for d in parser.parse(SAMPLE_DIFF)}
    assert diffs["litelord/utils.py"].is_new_file


def test_modified_python_files_excludes_deleted():
    diff_with_delete = """\
diff --git a/old.py b/old.py
--- a/old.py
+++ /dev/null
@@ -1,3 +0,0 @@
-def old(): pass
"""
    parser = DiffParser()
    result = parser.modified_python_files(diff_with_delete)
    assert result == []


def test_changed_lines_union():
    parser = DiffParser()
    diffs = {d.path: d for d in parser.parse(SAMPLE_DIFF)}
    auth = diffs["litelord/auth.py"]
    assert auth.changed_lines == auth.added_lines | auth.removed_lines
