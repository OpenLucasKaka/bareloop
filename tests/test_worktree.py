from __future__ import annotations

import subprocess
import threading
from pathlib import Path

import pytest

from bareloop.task_system import model as task_model
from bareloop.task_system import utils as task_utils
from bareloop.task_system.model import Task, TaskStore
from bareloop.worktree import index as worktree_index


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)
    return result.stdout.strip()


@pytest.fixture
def git_task_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, TaskStore]:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "bareloop@example.invalid")
    _git(repo, "config", "user.name", "BareLoop Test")
    _git(repo, "config", "--local", "commit.gpgSign", "false")
    (repo / "README.md").write_text("test\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "initial")

    task_dir = repo / ".bareloop" / ".tasks"
    store = TaskStore(task_dir)
    monkeypatch.setattr(task_model, "TASK_DIR", task_dir)
    monkeypatch.setattr(task_model, "TASK_LOCK_PATH", task_dir / ".lock")
    monkeypatch.setattr(task_model, "_task_store_state", threading.local())
    monkeypatch.setattr(task_utils, "TASK", store)
    monkeypatch.setattr(worktree_index, "WORKDIR", repo.resolve())
    monkeypatch.setattr(worktree_index, "WORKTREE_DIR", (tmp_path / "worktrees").resolve())
    real_run_git = worktree_index._run_git
    monkeypatch.setattr(
        worktree_index,
        "_run_git",
        lambda args, cwd=None: real_run_git(args, cwd=repo if cwd is None else cwd),
    )
    worktree_index.teammate_assignment_info.clear()
    yield repo, store
    worktree_index.teammate_assignment_info.clear()


@pytest.mark.parametrize("name", ["", ".hidden", "../escape", "two/names", "a..b", 7])
def test_validate_worktree_name_rejects_unsafe_names(name: object) -> None:
    error = worktree_index.validate_worktree_name(name)  # type: ignore[arg-type]
    assert error is not None
    assert "Invalid worktree name" in error


@pytest.mark.parametrize("name", ["feature", "feature-1", "A_b.c"])
def test_validate_worktree_name_accepts_safe_names(name: str) -> None:
    assert worktree_index.validate_worktree_name(name) is None


def test_default_worktree_dir_is_external_and_repo_scoped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bareloop_home = tmp_path / "bareloop-home"
    repo_a = tmp_path / "projects" / "a"
    repo_b = tmp_path / "projects" / "b"
    monkeypatch.setenv("BARELOOP_HOME", str(bareloop_home))

    path_a = worktree_index._default_worktree_dir(repo_a)
    path_b = worktree_index._default_worktree_dir(repo_b)

    assert path_a.parent == (bareloop_home / "worktrees").resolve()
    assert len(path_a.name) == 12
    assert path_a != path_b
    assert not path_a.is_relative_to(repo_a)


def test_task_worktree_cwd_returns_a_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    task = Task("task_1234abcd", "task", "", None, [], "pending")
    monkeypatch.setattr(worktree_index, "WORKDIR", tmp_path.resolve())

    cwd, error = worktree_index.task_worktree_cwd(task)

    assert cwd == tmp_path.resolve()
    assert isinstance(cwd, Path)
    assert error is None

    checkout = tmp_path / "checkout"
    checkout.mkdir()
    task.worktree = "feature"
    monkeypatch.setattr(worktree_index, "_read_registered_worktree", lambda _name: (checkout, None))
    cwd, error = worktree_index.task_worktree_cwd(task)
    assert cwd == checkout
    assert isinstance(cwd, Path)
    assert error is None


def test_create_worktree_binds_task_in_real_git_repository(
    git_task_store: tuple[Path, TaskStore],
) -> None:
    repo, _store = git_task_store
    task = task_utils.create_task("isolated")

    result = worktree_index.create_worktree("feature", task.id)

    checkout = worktree_index.WORKTREE_DIR / "feature"
    assert result == f"Worktree 'feature' created at {checkout} for task {task.id}"
    assert checkout.is_dir()
    assert task_utils.load_task(task.id).worktree == "feature"
    assert _git(repo, "branch", "--show-current") != "wt/feature"
    assert "wt/feature" in _git(repo, "branch", "--list", "wt/feature")


def test_worktree_commits_ignore_global_signing_settings(
    git_task_store: tuple[Path, TaskStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _store = git_task_store
    config = repo.parent / "signing.gitconfig"
    for key, value in [
        ("commit.gpgSign", "true"),
        ("gpg.format", "openpgp"),
        ("gpg.program", str(repo.parent / "missing-test-signer")),
    ]:
        _git(repo, "config", "--file", str(config), key, value)
    original_config = config.read_bytes()
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    task = task_utils.create_task("commit without personal signing key")
    assert worktree_index.create_worktree("unsigned", task.id).startswith("Worktree 'unsigned'")
    checkout = worktree_index.WORKTREE_DIR / "unsigned"

    _git(checkout, "commit", "--allow-empty", "-m", "test commit without signing")

    assert _git(checkout, "log", "-1", "--format=%s") == "test commit without signing"
    assert config.read_bytes() == original_config


def test_create_worktree_returns_error_for_invalid_or_missing_task(
    git_task_store: tuple[Path, TaskStore],
) -> None:
    assert worktree_index.create_worktree("../escape", "task_deadbeef").startswith(
        "Error: Invalid worktree name"
    )
    assert worktree_index.create_worktree("safe", "task_deadbeef") == (
        "Error: Task task_deadbeef not found"
    )


def test_create_worktree_rolls_back_if_task_binding_fails(
    git_task_store: tuple[Path, TaskStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _store = git_task_store
    task = task_utils.create_task("rollback")

    def fail_save(_task: Task) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(worktree_index, "save_task", fail_save)
    result = worktree_index.create_worktree("rollback", task.id)

    checkout = worktree_index.WORKTREE_DIR / "rollback"
    assert result.startswith("Error: Could not bind worktree 'rollback'")
    assert not checkout.exists()
    assert _git(repo, "branch", "--list", "wt/rollback") == ""
    assert task_utils.load_task(task.id).worktree is None


@pytest.mark.parametrize("failed_cleanup", ["worktree", "branch"])
def test_create_worktree_reports_artifacts_when_rollback_fails(
    git_task_store: tuple[Path, TaskStore],
    monkeypatch: pytest.MonkeyPatch,
    failed_cleanup: str,
) -> None:
    repo, store = git_task_store
    task = task_utils.create_task("incomplete rollback")
    original_task = store.get_path(task.id).read_bytes()
    real_run_git = worktree_index._run_git

    def fail_save(_task: Task) -> None:
        raise OSError("disk full")

    def fail_cleanup(args: list[str], cwd: Path | None = None) -> tuple[bool, str]:
        prefix = ["worktree", "remove"] if failed_cleanup == "worktree" else ["branch", "-D"]
        if args[:2] == prefix:
            return False, "injected cleanup failure"
        return real_run_git(args, cwd)

    monkeypatch.setattr(worktree_index, "save_task", fail_save)
    monkeypatch.setattr(worktree_index, "_run_git", fail_cleanup)

    result = worktree_index.create_worktree("recovery", task.id)

    assert result.startswith("Partial operation: Could not bind worktree 'recovery'")
    assert f"{task.id}: disk full" in result
    assert "Rollback needs manual recovery" in result
    assert f"{failed_cleanup} removal failed: injected cleanup failure" in result
    checkout = worktree_index.WORKTREE_DIR / "recovery"
    registered = _git(repo, "worktree", "list", "--porcelain")
    if failed_cleanup == "worktree":
        assert (checkout / "README.md").read_text(encoding="utf-8") == "test\n"
        assert f"worktree {checkout}" in registered
        assert "branch removal failed:" in result
    else:
        assert not checkout.exists()
        assert f"worktree {checkout}" not in registered
    assert _git(repo, "rev-parse", "wt/recovery") == _git(repo, "rev-parse", "HEAD")
    assert store.get_path(task.id).read_bytes() == original_task
    assert task_utils.load_task(task.id).worktree is None


def test_create_worktree_reports_partial_git_add_without_binding_task(
    git_task_store: tuple[Path, TaskStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, store = git_task_store
    task = task_utils.create_task("partial add")
    original_task = store.get_path(task.id).read_bytes()
    real_run_git = worktree_index._run_git

    def fail_after_add(args: list[str], cwd: Path | None = None) -> tuple[bool, str]:
        ok, output = real_run_git(args, cwd)
        if args[:2] == ["worktree", "add"]:
            assert ok, output
            return False, "injected failure after checkout"
        return ok, output

    monkeypatch.setattr(worktree_index, "_run_git", fail_after_add)

    result = worktree_index.create_worktree("partial", task.id)

    checkout = worktree_index.WORKTREE_DIR / "partial"
    assert result.startswith("Partial operation: git worktree add reported an error")
    assert f"checkout path '{checkout}'" in result
    assert "registered Git worktree" in result
    assert "branch 'wt/partial'" in result
    assert f"Task {task.id} remains unbound" in result
    assert "Git error: injected failure after checkout" in result
    assert (checkout / "README.md").read_text(encoding="utf-8") == "test\n"
    assert f"worktree {checkout}" in _git(repo, "worktree", "list", "--porcelain")
    assert _git(repo, "rev-parse", "wt/partial") == _git(repo, "rev-parse", "HEAD")
    assert store.get_path(task.id).read_bytes() == original_task
    assert task_utils.load_task(task.id).worktree is None


def test_remove_worktree_rejects_invalid_or_missing_name(
    git_task_store: tuple[Path, TaskStore],
) -> None:
    repo, _store = git_task_store
    registered = _git(repo, "worktree", "list", "--porcelain")

    assert worktree_index.remove_worktree("..bad").startswith("Error: Invalid worktree name")
    assert worktree_index.remove_worktree("missing") == "Error: Worktree 'missing' does not exist"
    assert _git(repo, "worktree", "list", "--porcelain") == registered


@pytest.mark.parametrize("force", [False, True])
def test_remove_worktree_rejects_symlink_to_external_checkout(
    git_task_store: tuple[Path, TaskStore], force: bool
) -> None:
    repo, store = git_task_store
    task = task_utils.create_task("preserve moved checkout")
    assert worktree_index.create_worktree("linked", task.id).startswith("Worktree 'linked'")
    checkout = worktree_index.WORKTREE_DIR / "linked"
    moved = repo.parent / "moved-checkout"
    _git(repo, "worktree", "move", str(checkout), str(moved))
    checkout.symlink_to(moved, target_is_directory=True)
    registered = _git(repo, "worktree", "list", "--porcelain")
    revision = _git(repo, "rev-parse", "wt/linked")
    original_task = store.get_path(task.id).read_bytes()

    result = worktree_index.remove_worktree("linked", force=force)

    assert checkout.is_symlink()
    assert (moved / "README.md").read_text(encoding="utf-8") == "test\n"
    assert _git(repo, "worktree", "list", "--porcelain") == registered
    assert _git(repo, "rev-parse", "wt/linked") == revision
    assert store.get_path(task.id).read_bytes() == original_task
    assert result == "Error: Invalid worktree name: linked"


@pytest.mark.parametrize("force", [False, True])
@pytest.mark.parametrize("failure_kind", ["timeout", "permission"])
def test_remove_worktree_stops_when_registry_read_fails(
    git_task_store: tuple[Path, TaskStore],
    monkeypatch: pytest.MonkeyPatch,
    force: bool,
    failure_kind: str,
) -> None:
    repo, store = git_task_store
    task = task_utils.create_task("preserve checkout on registry failure")
    assert worktree_index.create_worktree("guarded", task.id).startswith("Worktree 'guarded'")
    checkout = worktree_index.WORKTREE_DIR / "guarded"
    registered = _git(repo, "worktree", "list", "--porcelain")
    revision = _git(repo, "rev-parse", "wt/guarded")
    original_task = store.get_path(task.id).read_bytes()
    registry_command = ["git", "worktree", "list", "--porcelain"]
    failure = (
        subprocess.TimeoutExpired(registry_command, 60)
        if failure_kind == "timeout"
        else PermissionError("injected Git registry read failure")
    )
    real_run = subprocess.run

    def fail_registry(command: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
        if command == registry_command:
            raise failure
        return real_run(command, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(worktree_index.subprocess, "run", fail_registry)
        result = worktree_index.remove_worktree("guarded", force=force)

    assert (checkout / "README.md").read_text(encoding="utf-8") == "test\n"
    assert _git(repo, "worktree", "list", "--porcelain") == registered
    assert _git(repo, "rev-parse", "wt/guarded") == revision
    assert store.get_path(task.id).read_bytes() == original_task
    assert result == (
        f"Error: cannot read Git worktree registry: {type(failure).__name__}: {failure}"
    )

    assert worktree_index.remove_worktree("guarded", force=force) == (
        "Worktree 'guarded' removed successfully"
    )
    assert not checkout.exists()
    assert f"worktree {checkout}" not in _git(repo, "worktree", "list", "--porcelain")
    assert _git(repo, "branch", "--list", "wt/guarded") == ""
    assert task_utils.load_task(task.id).worktree is None


def test_remove_worktree_cleans_only_target_checkout_branch_and_task_binding(
    git_task_store: tuple[Path, TaskStore],
) -> None:
    repo, _store = git_task_store
    target = task_utils.create_task("remove")
    sibling = task_utils.create_task("keep")
    for name, task in [("target", target), ("sibling", sibling)]:
        assert worktree_index.create_worktree(name, task.id).startswith(
            f"Worktree '{name}' created"
        )

    result = worktree_index.remove_worktree("target")

    assert result == "Worktree 'target' removed successfully"
    assert not (worktree_index.WORKTREE_DIR / "target").exists()
    assert _git(repo, "branch", "--list", "wt/target") == ""
    assert task_utils.load_task(target.id).worktree is None
    assert (worktree_index.WORKTREE_DIR / "sibling").is_dir()
    assert _git(repo, "branch", "--list", "wt/sibling")
    assert task_utils.load_task(sibling.id).worktree == "sibling"


@pytest.mark.parametrize("filename", ["README.md", "untracked.txt"])
def test_remove_worktree_preserves_uncommitted_files_and_task_binding(
    git_task_store: tuple[Path, TaskStore], filename: str
) -> None:
    repo, _store = git_task_store
    task = task_utils.create_task("keep local work")
    assert worktree_index.create_worktree("dirty", task.id).startswith("Worktree 'dirty' created")
    checkout = worktree_index.WORKTREE_DIR / "dirty"
    local_file = checkout / filename
    local_file.write_text("unsaved work\n", encoding="utf-8")
    registered = _git(repo, "worktree", "list", "--porcelain")
    revision = _git(repo, "rev-parse", "wt/dirty")

    result = worktree_index.remove_worktree("dirty")

    assert result.startswith("Error: Could not remove worktree:")
    assert local_file.read_text(encoding="utf-8") == "unsaved work\n"
    assert _git(repo, "worktree", "list", "--porcelain") == registered
    assert _git(repo, "rev-parse", "wt/dirty") == revision
    assert task_utils.load_task(task.id).worktree == "dirty"


@pytest.mark.parametrize("force", [False, True])
def test_remove_worktree_preserves_locked_checkout_and_task_binding(
    git_task_store: tuple[Path, TaskStore], force: bool
) -> None:
    repo, _store = git_task_store
    task = task_utils.create_task("keep locked worktree")
    assert worktree_index.create_worktree("locked", task.id).startswith("Worktree 'locked' created")
    checkout = worktree_index.WORKTREE_DIR / "locked"
    _git(repo, "worktree", "lock", "--reason", "in use", str(checkout))
    registered = _git(repo, "worktree", "list", "--porcelain")
    revision = _git(repo, "rev-parse", "wt/locked")

    result = worktree_index.remove_worktree("locked", force=force)

    assert result.startswith("Error: Could not remove worktree:")
    assert (checkout / "README.md").read_text(encoding="utf-8") == "test\n"
    assert _git(repo, "worktree", "list", "--porcelain") == registered
    assert _git(repo, "rev-parse", "wt/locked") == revision
    assert task_utils.load_task(task.id).worktree == "locked"


def test_remove_worktree_can_preserve_branch_with_unmerged_commit(
    git_task_store: tuple[Path, TaskStore],
) -> None:
    repo, _store = git_task_store
    task = task_utils.create_task("keep committed work")
    assert worktree_index.create_worktree("saved", task.id).startswith("Worktree 'saved' created")
    checkout = worktree_index.WORKTREE_DIR / "saved"
    (checkout / "saved.txt").write_text("branch-only content\n", encoding="utf-8")
    _git(checkout, "add", "saved.txt")
    _git(checkout, "commit", "-m", "keep work on the branch")
    revision = _git(repo, "rev-parse", "wt/saved")
    assert _git(repo, "rev-list", "HEAD..wt/saved") == revision

    result = worktree_index.remove_worktree("saved", delete_branch=False)

    assert result == "Worktree 'saved' removed successfully"
    assert not checkout.exists()
    assert f"worktree {checkout}" not in _git(repo, "worktree", "list", "--porcelain")
    assert _git(repo, "rev-parse", "wt/saved") == revision
    assert _git(repo, "show", "wt/saved:saved.txt") == "branch-only content"
    assert task_utils.load_task(task.id).worktree is None


@pytest.mark.parametrize("branch_failure", ["unmerged", "locked_ref"])
def test_remove_worktree_unbinds_task_when_branch_deletion_fails(
    git_task_store: tuple[Path, TaskStore], branch_failure: str
) -> None:
    repo, store = git_task_store
    task = task_utils.create_task("recover after partial deletion")
    sibling = task_utils.create_task("keep sibling")
    assert worktree_index.create_worktree("partial", task.id).startswith("Worktree 'partial'")
    assert worktree_index.create_worktree("sibling", sibling.id).startswith("Worktree 'sibling'")
    sibling_state = store.get_path(sibling.id).read_bytes()
    checkout = worktree_index.WORKTREE_DIR / "partial"
    branch_lock = repo / ".git" / "refs" / "heads" / "wt" / "partial.lock"
    if branch_failure == "unmerged":
        (checkout / "saved.txt").write_text("unmerged work\n", encoding="utf-8")
        _git(checkout, "add", "saved.txt")
        _git(checkout, "commit", "-m", "preserve unmerged work")
    else:
        branch_lock.write_text("", encoding="utf-8")
    revision = _git(repo, "rev-parse", "wt/partial")

    try:
        result = worktree_index.remove_worktree("partial")
    finally:
        branch_lock.unlink(missing_ok=True)

    assert result.startswith("Worktree 'partial' removed, but branch deletion failed:")
    assert not checkout.exists()
    assert f"worktree {checkout}" not in _git(repo, "worktree", "list", "--porcelain")
    assert _git(repo, "rev-parse", "wt/partial") == revision
    if branch_failure == "unmerged":
        assert _git(repo, "show", "wt/partial:saved.txt") == "unmerged work"
    assert store.get_path(sibling.id).read_bytes() == sibling_state
    assert (worktree_index.WORKTREE_DIR / "sibling" / "README.md").read_text() == "test\n"
    assert worktree_index.remove_worktree("partial") == "Error: Worktree 'partial' does not exist"
    assert _git(repo, "rev-parse", "wt/partial") == revision
    assert task_utils.load_task(task.id).worktree is None
    assert worktree_index.task_worktree_cwd(task_utils.load_task(task.id)) == (repo.resolve(), None)
    assert worktree_index.create_worktree("replacement", task.id).startswith(
        "Worktree 'replacement' created"
    )
    assert task_utils.load_task(task.id).worktree == "replacement"
