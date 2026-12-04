"""Flow cancellation terminates owned work and leaves a reusable handle."""
import os
import subprocess
import sys
import threading

import pytest

from backend.tests.test_flow_runtime_process import real_package


def cancel_started_call(executor, invoke, monkeypatch):
    # Observe the actual owned child launch, rather than guessing when inference starts.
    started = threading.Event()
    original = subprocess.Popen

    def launch(*args, **kwargs):
        child = original(*args, **kwargs)
        started.set()
        return child

    monkeypatch.setattr(subprocess, 'Popen', launch)
    results, errors = [], []

    def run():
        try:
            results.append(invoke())
        except BaseException as error:
            errors.append(error)

    thread = threading.Thread(target=run)
    thread.start()
    try:
        assert started.wait(10), errors
        assert executor.cancel() is True
    finally:
        thread.join(15)
    assert not thread.is_alive(), 'Cancellation must not wait for the inference deadline'
    assert not errors, errors
    result = results[0]
    assert result['status'] == 'cancelled'
    assert result['final_verdict'] == 'REVIEW'
    assert result['rejection_reason'] == 'CANCELLED'
    assert result['deadline']['terminated'] is True
    assert executor.cancel() is False
    if os.name != 'nt':
        with pytest.raises(ProcessLookupError):
            os.kill(result['deadline']['pid'], 0)
    return result


def test_python_cancellation_reaps_child_and_reuses_handle(real_package, monkeypatch):
    from backend.engine.flow_package_runtime import Executor
    package, image = real_package
    executor = Executor(package, deadline_ms=30000, cpu_threads=1)
    assert executor.cancel() is False
    cancel_started_call(executor, lambda: executor.predict(image, 'cancelled-image'), monkeypatch)
    result = executor.execute({'image_path': str(image), 'image_id': 'next-image'})
    assert result['final_verdict'] == 'NG' and result['image_id'] == 'next-image'
    assert executor.cancel() is False
    with pytest.raises(RuntimeError, match='Inspection image not found'):
        executor.predict(image.with_name('absent.png'))
    assert executor.cancel() is False, 'Exceptions must also clear the active cancellation scope'




def test_interruption_reaps_the_actual_owned_child(monkeypatch):
    from backend.engine.runtime_deadline import execute_owned_process
    original = subprocess.Popen
    children = []
    def launch(*args, **kwargs):
        process = original(*args, **kwargs)
        if children:
            return process
        children.append(process)
        wait = process.wait
        interrupted = False
        def interrupt_once(*args, **kwargs):
            nonlocal interrupted
            if not interrupted:
                interrupted = True
                raise KeyboardInterrupt()
            return wait(*args, **kwargs)
        process.wait = interrupt_once
        return process
    monkeypatch.setattr(subprocess, 'Popen', launch)
    try:
        with pytest.raises(KeyboardInterrupt):
            execute_owned_process([sys.executable, '-c', 'import time;time.sleep(30)'], deadline_ms=30000)
        assert children[0].poll() is not None, 'Interrupted CLI must reap its owned inference child'
    finally:
        # Preserve cleanup even when reproducing the pre-fix failure.
        for process in children:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
