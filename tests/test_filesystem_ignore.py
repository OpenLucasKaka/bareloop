from pathlib import Path

import pytest

from bareloop.tools.dispatcher import dispatch_tool_result
from bareloop.tools.filesystem import run_glob, run_read


def write_file(root: Path, name: str, content: str = "content") -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


@pytest.mark.parametrize("directory", ["node_modules", "__pycache__", ".git"])
@pytest.mark.parametrize("prefix", ["", "nested/"])
def test_default_directories_are_ignored_at_any_depth(tmp_path, directory, prefix):
    hidden = write_file(tmp_path, f"{prefix}{directory}/noise.txt")
    write_file(tmp_path, "src/visible.txt")

    assert run_glob("**/*.txt", cwd=tmp_path) == "src/visible.txt"
    assert run_glob(f"{prefix}{directory}/**", cwd=tmp_path) == "(no matches)"
    assert run_read(str(hidden), cwd=tmp_path).startswith("Error: path is ignored")
    assert run_read(str(hidden.relative_to(tmp_path)), cwd=tmp_path).startswith(
        "Error: path is ignored"
    )


def test_directory_patterns_do_not_hide_regular_files(tmp_path):
    write_file(tmp_path, "node_modules", "ordinary file")
    assert run_read("node_modules", cwd=tmp_path) == "ordinary file"
    assert run_glob("*", cwd=tmp_path) == "node_modules"


@pytest.mark.parametrize(
    ("rule", "ignored", "visible"),
    [
        ("*.log", "nested/run.log", "nested/run.txt"),
        ("cache/", "nested/cache/data.txt", "nested/cache.txt"),
        ("/generated/", "generated/data.txt", "nested/generated/data.txt"),
        ("/root.txt", "root.txt", "nested/root.txt"),
        ("private/*.txt", "private/nested/data.txt", "nested/private/data.txt"),
        ("file?.[ch]", "nested/file1.c", "nested/file10.c"),
    ],
)
def test_custom_patterns_and_directory_descendants(tmp_path, rule, ignored, visible):
    write_file(tmp_path, ".bareloopignore", f"# generated files\n\n  {rule}  \n")
    write_file(tmp_path, ignored)
    write_file(tmp_path, visible)

    matches = run_glob("**/*", cwd=tmp_path).splitlines()
    assert ignored not in matches
    assert visible in matches
    assert run_read(ignored, cwd=tmp_path).startswith("Error: path is ignored")
    assert run_read(visible, cwd=tmp_path) == "content"


def test_ignore_rules_reload_and_are_scoped_to_each_workspace(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    write_file(first, "data.txt")
    write_file(second, "data.txt")
    config = write_file(first, ".bareloopignore", "data.txt\n")

    assert run_glob("*.txt", cwd=first) == "(no matches)"
    assert run_glob("*.txt", cwd=second) == "data.txt"
    assert run_read("data.txt", cwd=second) == "content"
    config.write_text("# no custom ignores\n", encoding="utf-8")
    assert run_glob("*.txt", cwd=first) == "data.txt"
    assert run_read("data.txt", cwd=first) == "content"


def test_symlinks_respect_both_requested_and_resolved_ignore_paths(tmp_path):
    ignored = write_file(tmp_path, "node_modules/hidden.txt")
    visible = write_file(tmp_path, "visible.txt")
    (tmp_path / "alias.txt").symlink_to(ignored)
    (tmp_path / "node_modules" / "alias.txt").symlink_to(visible)

    assert run_glob("**/*.txt", cwd=tmp_path) == "visible.txt"
    assert run_read("alias.txt", cwd=tmp_path).startswith("Error: path is ignored")
    assert run_read("node_modules/alias.txt", cwd=tmp_path).startswith("Error: path is ignored")


def test_ignore_config_cannot_read_outside_workspace(tmp_path):
    outside = write_file(tmp_path, "outside.txt", "private contents")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    write_file(workspace, "visible.txt")
    (workspace / ".bareloopignore").symlink_to(outside)

    for result in (run_glob("*", cwd=workspace), run_read("visible.txt", cwd=workspace)):
        assert result.startswith("Error: path escapes working directory:")
        assert "private contents" not in result


def test_invalid_ignore_config_reports_an_error(tmp_path):
    write_file(tmp_path, "visible.txt")
    (tmp_path / ".bareloopignore").write_bytes(b"\xff")

    assert run_glob("*", cwd=tmp_path) == "Error: .bareloopignore is not a UTF-8 text file"
    assert (
        run_read("visible.txt", cwd=tmp_path) == "Error: .bareloopignore is not a UTF-8 text file"
    )


def test_ignore_rules_do_not_weaken_workspace_containment(tmp_path):
    outside = write_file(tmp_path, "outside.txt", "private contents")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    write_file(workspace, ".bareloopignore", "*.txt\n")
    (workspace / "link.txt").symlink_to(outside)

    assert run_glob("**/*.txt", cwd=workspace) == "(no matches)"
    assert run_read("link.txt", cwd=workspace).startswith("Error: path escapes working directory:")
    assert run_read("../outside.txt", cwd=workspace).startswith(
        "Error: path escapes working directory:"
    )


@pytest.mark.parametrize("scope", ["main", "subagent"])
def test_dispatcher_uses_host_workspace_ignore_rules(tmp_path, scope):
    write_file(tmp_path, ".bareloopignore", "*.log\n")
    write_file(tmp_path, "run.log")
    result = dispatch_tool_result(
        "read", {"path": "run.log", "cwd": "/tmp"}, workspace=tmp_path, scope=scope
    )

    assert result.outcome == "error"
    assert result.output.startswith("Error: path is ignored")
    assert result.security_block is False
