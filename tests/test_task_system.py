from __future__ import annotations

import errno
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

import pytest

from bareloop.task_system import TaskDependencyCycleError
from bareloop.task_system import model as task_model
from bareloop.task_system import utils as task_utils
from bareloop.task_system.model import Task, TaskStore
from bareloop.worktree import index as worktree_index


@pytest.fixture
def task_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TaskStore:
    task_dir = tmp_path / ".bareloop" / ".tasks"
    store = TaskStore(task_dir)
    monkeypatch.setattr(task_model, "TASK_DIR", task_dir)
    monkeypatch.setattr(task_model, "TASK_LOCK_PATH", task_dir / ".lock")
    monkeypatch.setattr(task_model, "_task_store_state", threading.local())
    monkeypatch.setattr(task_utils, "TASK", store)
    monkeypatch.setattr(worktree_index, "WORKDIR", tmp_path.resolve())
    worktree_index.teammate_assignment_info.clear()
    yield store
    worktree_index.teammate_assignment_info.clear()


def test_task_lock_is_a_nested_context_manager(
    task_store: TaskStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[int] = []
    monkeypatch.setattr(task_model.fcntl, "flock", lambda _fd, operation: events.append(operation))

    with task_model.task_lock():
        assert events == [task_model.fcntl.LOCK_EX]
        with task_model.task_lock():
            assert events == [task_model.fcntl.LOCK_EX]
        assert events == [task_model.fcntl.LOCK_EX]

    assert events == [task_model.fcntl.LOCK_EX, task_model.fcntl.LOCK_UN]
    assert not hasattr(task_model._task_store_state, "depth")


@pytest.mark.parametrize("failure_point", ["open", "acquire", "interrupted"])
def test_lock_acquisition_failure_preserves_task_and_allows_retry(
    task_store: TaskStore, monkeypatch: pytest.MonkeyPatch, failure_point: str
) -> None:
    task = task_store.create("original")
    task.worktree = "keep-binding"
    task_store.save(task)
    path = task_store.get_path(task.id)
    original = path.read_bytes()
    task.subject = "saved after retry"
    failure = (
        KeyboardInterrupt("injected lock interruption")
        if failure_point == "interrupted"
        else PermissionError(errno.EACCES, "injected lock acquisition failure")
    )
    real_open = Path.open
    real_flock = task_model.fcntl.flock
    opened = []

    def open_lock(target: Path, *args, **kwargs):
        if target == task_model.TASK_LOCK_PATH and failure_point == "open":
            raise failure
        handle = real_open(target, *args, **kwargs)
        if target == task_model.TASK_LOCK_PATH:
            opened.append(handle)
        return handle

    def fail_acquire(fd: int, operation: int) -> None:
        if operation == task_model.fcntl.LOCK_EX:
            raise failure
        real_flock(fd, operation)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", open_lock)
        patch.setattr(task_model.fcntl, "flock", fail_acquire)
        with pytest.raises(type(failure)) as error:
            task_utils.save_task(task)

    assert error.value is failure
    assert path.read_bytes() == original
    assert len(opened) == (0 if failure_point == "open" else 1)
    assert all(handle.closed for handle in opened)
    assert not list(task_store.directory.glob("*.tmp"))

    with task_model.task_lock():
        with task_model.TASK_LOCK_PATH.open("a+") as probe, pytest.raises(BlockingIOError):
            real_flock(probe.fileno(), task_model.fcntl.LOCK_EX | task_model.fcntl.LOCK_NB)
        task_utils.save_task(task)

    with task_model.TASK_LOCK_PATH.open("a+") as probe:
        real_flock(probe.fileno(), task_model.fcntl.LOCK_EX | task_model.fcntl.LOCK_NB)
        real_flock(probe.fileno(), task_model.fcntl.LOCK_UN)
    assert task_utils.load_task(task.id) == task


def test_store_create_save_load_and_list(task_store: TaskStore) -> None:
    first = task_store.create("first")
    second = task_store.create("second", "details", [first.id, first.id])

    assert first.worktree is None
    assert second.blocked_by == [first.id]
    assert [task.id for task in task_store.list()] == sorted([first.id, second.id])

    second.subject = "updated"
    second.status = "in_process"
    second.owner = "worker"
    task_store.save(second)

    assert task_store.load(second.id) == second
    assert not list(task_store.directory.glob("*.tmp"))


@pytest.mark.parametrize(
    "failure_kind", ["invalid_json", "non_object", "id_mismatch", "invalid_status", "unreadable"]
)
def test_list_rejects_unreadable_or_invalid_tasks_and_recovers(
    task_store: TaskStore, monkeypatch: pytest.MonkeyPatch, failure_kind: str
) -> None:
    healthy, damaged = sorted(
        [task_store.create("first"), task_store.create("second")], key=lambda task: task.id
    )
    damaged.worktree = "keep-binding"
    task_store.save(damaged)
    path = task_store.get_path(damaged.id)
    healthy_path = task_store.get_path(healthy.id)
    original = path.read_bytes()
    healthy_original = healthy_path.read_bytes()
    payloads = {
        "invalid_json": "{broken",
        "non_object": "[]",
        "id_mismatch": json.dumps({**asdict(damaged), "id": healthy.id}),
        "invalid_status": json.dumps({**asdict(damaged), "status": "unknown"}),
        "unreadable": original.decode("utf-8"),
    }
    path.write_text(payloads[failure_kind], encoding="utf-8")
    damaged_content = path.read_bytes()
    failure = PermissionError(errno.EACCES, "injected task read failure")
    real_read_text = Path.read_text

    def fail_read(target: Path, *args, **kwargs) -> str:
        if target == path:
            raise failure
        return real_read_text(target, *args, **kwargs)

    with monkeypatch.context() as patch:
        if failure_kind == "unreadable":
            patch.setattr(Path, "read_text", fail_read)
        expected = PermissionError if failure_kind == "unreadable" else ValueError
        with pytest.raises(expected) as error:
            task_utils.list_tasks()

    if failure_kind == "unreadable":
        assert error.value is failure
    assert path.read_bytes() == damaged_content
    assert healthy_path.read_bytes() == healthy_original
    assert task_utils.load_task(healthy.id) == healthy

    path.write_bytes(original)

    assert task_utils.list_tasks() == [healthy, damaged]
    assert path.read_bytes() == original
    assert healthy_path.read_bytes() == healthy_original


@pytest.mark.parametrize("failure_point", ["partial_write", "replace"])
def test_save_failure_preserves_tasks_and_allows_retry(
    task_store: TaskStore, monkeypatch: pytest.MonkeyPatch, failure_point: str
) -> None:
    task = task_store.create("keep original")
    task.worktree = "active"
    task_store.save(task)
    sibling = task_store.create("keep sibling", blocked_by=[task.id])
    path = task_store.get_path(task.id)
    sibling_path = task_store.get_path(sibling.id)
    original = path.read_bytes()
    sibling_original = sibling_path.read_bytes()
    task.subject = "updated after retry"
    task.worktree = None
    failure = OSError(
        errno.ENOSPC if failure_point == "partial_write" else errno.EACCES,
        "injected task save failure",
    )
    real_write_text = Path.write_text

    def fail_write(target: Path, data: str, *, encoding: str) -> None:
        real_write_text(target, data[: len(data) // 2], encoding=encoding)
        raise failure

    def fail_replace(source: Path, destination: Path) -> None:
        assert destination == path
        assert path.read_bytes() == original
        assert json.loads(source.read_text(encoding="utf-8")) == asdict(task)
        raise failure

    with monkeypatch.context() as patch:
        if failure_point == "partial_write":
            patch.setattr(Path, "write_text", fail_write)
        else:
            patch.setattr(task_model.os, "replace", fail_replace)
        with pytest.raises(OSError) as error:
            task_store.save(task)

    assert error.value is failure
    assert path.read_bytes() == original
    assert sibling_path.read_bytes() == sibling_original
    assert task_store.load(task.id).worktree == "active"
    assert not list(task_store.directory.glob("*.tmp"))

    task_store.save(task)

    assert task_store.load(task.id) == task
    assert sibling_path.read_bytes() == sibling_original
    assert {item.id for item in task_store.list()} == {task.id, sibling.id}
    assert not list(task_store.directory.glob("*.tmp"))


def test_store_loads_legacy_json_without_worktree(task_store: TaskStore) -> None:
    task_id = "task_1234abcd"
    path = task_store.get_path(task_id, create_root=True)
    path.write_text(
        json.dumps(
            {
                "id": task_id,
                "subject": "legacy",
                "description": "",
                "owner": None,
                "blocked_by": [],
                "status": "pending",
            }
        ),
        encoding="utf-8",
    )

    assert task_store.load(task_id).worktree is None


def test_store_uses_its_own_directory_and_validates_errors(
    task_store: TaskStore, tmp_path: Path
) -> None:
    assert task_store.get_path("task_00000000").is_relative_to(tmp_path)
    with pytest.raises(ValueError, match="Invalid task id"):
        task_store.get_path("../escape")
    with pytest.raises(ValueError, match="subject"):
        task_store.create("  ")
    with pytest.raises(ValueError, match="dependency does not exist"):
        task_store.create("blocked", blocked_by=["task_deadbeef"])
    with pytest.raises(FileNotFoundError):
        task_store.load("task_deadbeef")

    invalid = Task("task_00000000", "bad", "", None, [], "in_progress")
    with pytest.raises(ValueError, match="Invalid task status"):
        task_store.save(invalid)


def test_blocked_by_and_error_contracts(task_store: TaskStore) -> None:
    dependency = task_utils.create_task("dependency")
    blocked = task_utils.create_task("blocked", blocked_by=[dependency.id])

    assert task_utils.can_start(blocked.id) is False
    with pytest.raises(ValueError, match=f"task is blocked by: {dependency.id}"):
        task_utils.claim_task(blocked.id, "worker")
    with pytest.raises(ValueError, match="must be claimed"):
        task_utils.complete_task(blocked.id, "worker")

    dependency.status = "completed"
    task_utils.save_task(dependency)
    assert task_utils.can_start(blocked.id) is True


@pytest.mark.parametrize("length", [1, 2, 3])
def test_save_rejects_dependency_cycles_without_changing_disk(task_store: TaskStore, length):
    tasks = [task_store.create("root")]
    for _ in range(length - 1):
        tasks.append(task_store.create("dependent", blocked_by=[tasks[-1].id]))
    root = tasks[0]
    original = task_store.get_path(root.id).read_bytes()
    root.blocked_by = [tasks[-1].id]

    with pytest.raises(TaskDependencyCycleError, match="dependency cycle detected") as error:
        task_utils.save_task(root)

    assert root.id in str(error.value)
    assert tasks[-1].id in str(error.value)
    assert task_store.get_path(root.id).read_bytes() == original


def test_save_rejects_missing_dependencies(task_store: TaskStore):
    task = task_store.create("root")
    task.blocked_by = ["task_deadbeef"]

    with pytest.raises(ValueError, match="dependency does not exist: task_deadbeef"):
        task_store.save(task)

    assert task_store.load(task.id).blocked_by == []


def test_shared_prerequisite_is_not_a_cycle(task_store: TaskStore):
    root = task_store.create("root")
    left = task_store.create("left", blocked_by=[root.id])
    right = task_store.create("right", blocked_by=[root.id])
    leaf = task_store.create("leaf", blocked_by=[left.id, right.id])
    leaf.subject = "updated"

    task_store.save(leaf)

    assert task_store.load(leaf.id) == leaf


def test_create_rejects_existing_cycle_and_allows_repair(task_store: TaskStore):
    first = task_store.create("first")
    second = task_store.create("second", blocked_by=[first.id])
    first.blocked_by = [second.id]
    task_store.get_path(first.id).write_text(json.dumps(asdict(first)), encoding="utf-8")

    with pytest.raises(TaskDependencyCycleError, match="dependency cycle detected"):
        task_store.create("blocked", blocked_by=[first.id])

    assert len(task_store.list()) == 2
    first.blocked_by = []
    task_store.save(first)
    assert task_store.create("repaired", blocked_by=[second.id]).blocked_by == [second.id]


def test_long_dependency_chain_does_not_use_python_recursion(task_store: TaskStore):
    dependencies = []
    for index in range(1100):
        task = Task(f"task_{index:08x}", "chain", "", None, dependencies, "pending")
        task_store.get_path(task.id, create_root=True).write_text(
            json.dumps(asdict(task)), encoding="utf-8"
        )
        dependencies = [task.id]

    leaf = task_store.create("leaf", blocked_by=dependencies)
    assert task_store.load(leaf.id) == leaf


def test_concurrent_dependency_updates_cannot_create_a_cycle(task_store: TaskStore):
    first = task_store.create("first")
    second = task_store.create("second")
    first.blocked_by = [second.id]
    second.blocked_by = [first.id]
    barrier = threading.Barrier(2)

    def save(task):
        barrier.wait()
        try:
            task_store.save(task)
            return task
        except ValueError as error:
            return error

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(save, [first, second]))

    assert sum(isinstance(result, Task) for result in results) == 1
    errors = [result for result in results if isinstance(result, ValueError)]
    assert len(errors) == 1
    assert "dependency cycle detected" in str(errors[0])


@pytest.mark.parametrize("dependency", [[], {}, 123, "invalid"])
def test_create_reports_invalid_dependency_values(task_store: TaskStore, dependency):
    with pytest.raises(ValueError, match="Invalid task id"):
        task_store.create("invalid", blocked_by=[dependency])


def test_claim_creates_assignment_lease_and_uses_in_process_status(
    task_store: TaskStore, tmp_path: Path
) -> None:
    task = task_utils.create_task("claim me")

    claimed = task_utils.claim_task(task.id, "worker")

    assert claimed.status == "in_process"
    assert claimed.owner == "worker"
    assert task_utils.owner_in_progress("worker") == claimed
    assert worktree_index.teammate_assignment_info["worker"] == {
        "task_id": task.id,
        "cwd": tmp_path.resolve(),
    }
    assert worktree_index.assignment_cwd("worker") == tmp_path.resolve()


def test_owner_cannot_claim_a_second_task(task_store: TaskStore) -> None:
    first = task_utils.create_task("first")
    second = task_utils.create_task("second")
    task_utils.claim_task(first.id, "worker")

    with pytest.raises(ValueError, match=f"must complete {first.id}"):
        task_utils.claim_task(second.id, "worker")

    assert task_utils.load_task(second.id).status == "pending"


def test_claim_is_atomic_between_competing_owners(task_store: TaskStore) -> None:
    task = task_utils.create_task("one owner")
    barrier = threading.Barrier(2)

    def claim(owner: str) -> Task | Exception:
        barrier.wait()
        try:
            return task_utils.claim_task(task.id, owner)
        except Exception as exc:  # noqa: BLE001 - result is asserted by the test
            return exc

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(claim, ["one", "two"]))

    assert sum(isinstance(result, Task) for result in results) == 1
    assert sum(isinstance(result, ValueError) for result in results) == 1
    persisted = task_utils.load_task(task.id)
    assert persisted.status == "in_process"
    assert persisted.owner in {"one", "two"}


def test_complete_is_atomic_and_keeps_lease_until_turn_boundary(task_store: TaskStore) -> None:
    task = task_utils.create_task("complete once")
    task_utils.claim_task(task.id, "worker")
    barrier = threading.Barrier(2)

    def complete() -> Task | Exception:
        barrier.wait()
        try:
            return task_utils.complete_task(task.id, "worker")
        except Exception as exc:  # noqa: BLE001 - result is asserted by the test
            return exc

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _unused: complete(), range(2)))

    assert sum(isinstance(result, Task) for result in results) == 1
    assert sum(isinstance(result, ValueError) for result in results) == 1
    assert task_utils.load_task(task.id).status == "completed"
    assert worktree_index.assignment_cwd("worker") == worktree_index.WORKDIR.resolve()


def test_assignment_cwd_rejects_missing_or_changed_lease(task_store: TaskStore) -> None:
    with pytest.raises(FileNotFoundError, match="no task assignment"):
        worktree_index.assignment_cwd("worker")

    task = task_utils.create_task("leased")
    task_utils.claim_task(task.id, "worker")
    worktree_index.teammate_assignment_info["worker"]["cwd"] = task_store.directory

    with pytest.raises(ValueError, match="Assignment cwd changed"):
        worktree_index.assignment_cwd("worker")
