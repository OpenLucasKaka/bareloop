from __future__ import annotations

import fcntl
import multiprocessing
import os
from multiprocessing.connection import Connection
from pathlib import Path

import pytest

from bareloop.task_system import model as task_model


def _hold_task_lock(lock_path: Path, connection: Connection) -> None:
    task_model.TASK_LOCK_PATH = lock_path
    try:
        try:
            with task_model.task_lock(), task_model.task_lock():
                connection.send("held")
                assert connection.poll(20), "parent did not request lock release"
                exit_mode = connection.recv()
                if exit_mode == "abrupt":
                    os._exit(17)
                if exit_mode == "exception":
                    raise ValueError("test lock cleanup")
        except ValueError as error:
            assert str(error) == "test lock cleanup"
        assert not hasattr(task_model._task_store_state, "depth")
        assert not hasattr(task_model._task_store_state, "handle")
        connection.send("released")
        # Stay alive so OS process cleanup cannot hide a missing context-manager unlock.
        assert connection.poll(20), "parent did not finish probing the lock"
        assert connection.recv() == "done"
    finally:
        connection.close()


@pytest.mark.parametrize("exit_mode", ["normal", "exception", "abrupt"])
def test_task_lock_excludes_other_processes_and_releases(tmp_path: Path, exit_mode: str) -> None:
    lock_path = tmp_path / "tasks" / ".lock"
    context = multiprocessing.get_context("spawn")
    parent, child = context.Pipe()
    owner = context.Process(target=_hold_task_lock, args=(lock_path, child))
    try:
        owner.start()
        child.close()
        assert parent.poll(20), "lock holder did not become ready"
        assert parent.recv() == "held"

        with lock_path.open("a+") as probe:
            with pytest.raises(BlockingIOError):
                fcntl.flock(probe.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

            parent.send(exit_mode)
            if exit_mode == "abrupt":
                owner.join(timeout=20)
                assert owner.exitcode == 17
            else:
                assert parent.poll(20), "lock holder did not release the lock"
                assert parent.recv() == "released"
                assert owner.is_alive()

            fcntl.flock(probe.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(probe.fileno(), fcntl.LOCK_UN)

        if exit_mode != "abrupt":
            parent.send("done")
            owner.join(timeout=20)
            assert owner.exitcode == 0
    finally:
        if owner.pid is not None:
            if owner.is_alive():
                owner.kill()
            owner.join(timeout=20)
            owner.close()
        parent.close()
        child.close()
