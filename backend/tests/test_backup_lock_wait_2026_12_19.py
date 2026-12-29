"""A backup started while the stopped server is still shutting down waits instead of failing.

Buyer evaluation 2026-12-19: `deploy/backup` 4 seconds after stopping the server failed with
"팀 서버 또는 백업이 실행 중입니다" because the server still held the installation lock.
"""

import fcntl
import os
import threading
import time

import pytest

from backend.team_restore import BACKUP_BUSY, backup_lock_wait, data_lock


def _hold(root, seconds, ready):
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    fcntl.flock(fd, fcntl.LOCK_EX)
    ready.set()
    time.sleep(seconds)
    os.close(fd)


def test_waits_for_a_lock_released_during_shutdown(tmp_path, capsys):
    ready = threading.Event()
    holder = threading.Thread(target=_hold, args=(tmp_path, 1.0, ready))
    holder.start()
    assert ready.wait(5)
    started = time.monotonic()
    with data_lock(tmp_path, busy=BACKUP_BUSY, wait=10, waiting="기다립니다"):
        waited = time.monotonic() - started
    holder.join()
    assert 0.5 <= waited < 9
    assert capsys.readouterr().err.count("기다립니다") == 1


def test_gives_up_with_a_message_that_names_the_next_step(tmp_path):
    ready = threading.Event()
    holder = threading.Thread(target=_hold, args=(tmp_path, 2.0, ready))
    holder.start()
    assert ready.wait(5)
    try:
        with pytest.raises(ValueError, match="완전히 멈춘 것을 확인한 뒤"):
            with data_lock(tmp_path, busy=BACKUP_BUSY, wait=0.3):
                pytest.fail("the lock was not exclusive")
    finally:
        holder.join()


def test_without_wait_the_lock_fails_at_once(tmp_path):
    with data_lock(tmp_path):
        started = time.monotonic()
        with pytest.raises(ValueError, match="실행 중"), data_lock(tmp_path):
            pytest.fail("the lock was not exclusive")
        assert time.monotonic() - started < 0.5


def test_wait_setting_is_bounded(monkeypatch):
    monkeypatch.delenv("MV_BACKUP_LOCK_WAIT", raising=False)
    assert backup_lock_wait() == 30.0
    monkeypatch.setenv("MV_BACKUP_LOCK_WAIT", "5")
    assert backup_lock_wait() == 5.0
    for bad in ("-1", "9999", "soon"):
        monkeypatch.setenv("MV_BACKUP_LOCK_WAIT", bad)
        assert backup_lock_wait() == 30.0
