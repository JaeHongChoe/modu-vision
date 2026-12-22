"""An observed original exit boundary does not authorize signals or children."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
import uuid

import psutil
import pytest

from backend.engine import runtime_deadline as runtime
from backend.tests.test_runtime_deadline_tree import _CHILD, owned_fixture, assert_live, refuse_scope, publish_owned_stop


pytestmark = pytest.mark.skipif(os.name != 'posix', reason='Original unreaped POSIX child identity boundary')


@contextmanager
def cooperative_leader(directory):
    directory.mkdir()
    script = directory / 'leader.py'
    script.write_text(_CHILD)
    nonce = uuid.uuid4().hex
    fixture = {'directory': directory, 'nonce': nonce,
               'command': [sys.executable, '-I', '-B', str(script), str(directory), nonce]}
    try:
        yield fixture
    finally:
        owner = fixture.get('owner')
        if owner is not None and owner.process.poll() is None:
            identity = json.loads((directory / 'registered.json').read_text())
            process = psutil.Process(identity['pid'])
            assert process.create_time() == identity['birth']
            # The actual fixture command is checked with the original reader;
            # a controlled parent reader never changes the child command.
            assert fixture['original_cmdline'](process) == identity['command']
            publish_owned_stop(directory, nonce)
            owner.process.wait(timeout=3)
        if owner is not None:
            assert owner.process.returncode == 0
            assert json.loads((directory / 'exit.json').read_text()) == {
                'cause': 'owned_cooperative_stop', 'exit_code': 0, 'nonce': nonce}


def identity_boundary(monkeypatch, fixture, mode, *, stop_on_observation=True):
    """Use actual children/OS reads; model only the declared reader boundary."""
    original_init = runtime._OwnedGroup.__init__
    original_cmdline = psutil.Process.cmdline
    original_birth = psutil.Process.create_time
    original_session = os.getsid
    original_group = runtime._group_members
    fixture.update(original_cmdline=original_cmdline, comparisons=[], observed_rows=[], returned_rows=[],
                   session_faults=0, census_active=False)

    def exec_published(process):
        # Linux resumes the parent of a vfork()ed child (CPython's Popen) once the
        # child's new image is mapped but before its argv is copied in, so for a
        # moment the child reads as an empty command. The owner then rightly
        # withholds the leader identity (the admission tests cover that path).
        # These cases are about an established leader: start them once the exec
        # has finished, read with the unmodified reader.
        while process.poll() is None:
            try:
                if original_cmdline(psutil.Process(process.pid)):
                    return
            except psutil.NoSuchProcess:
                return
            time.sleep(.001)

    def initialize(owner, process, *args, **kwargs):
        if isinstance(process, subprocess.Popen):
            exec_published(process)
        original_init(owner, process, *args, **kwargs)
        fixture['owner'] = owner
        assert owner.leader is not None and owner.leader[1]

    def selected(pid):
        owner = fixture.get('owner')
        return (owner is not None and pid == owner.process.pid
                and (mode == 'empty_with_child' or (fixture['directory'] / 'registered.json').exists()))

    def command(process):
        actual = original_cmdline(process)
        if not selected(process.pid):
            return actual
        changed = mode == 'changed_command' or (mode == 'empty_then_changed_command' and fixture['comparisons'])
        returned = ['controlled-nonempty-foreign-command'] if changed else []
        fixture['comparisons'].append({'pid': process.pid, 'actual_command': actual, 'returned_command': returned,
                                       'original_returncode': fixture['owner'].process.returncode})
        return returned

    def birth(process):
        actual = original_birth(process)
        return actual + 1 if mode == 'changed_birth' and selected(process.pid) else actual

    def session(pid):
        actual = original_session(pid)
        if mode == 'changed_session' and not fixture['census_active'] and selected(pid):
            fixture['session_faults'] += 1
            return actual + 1
        return actual

    def group(identifier):
        fixture['census_active'] = True
        try:
            rows = original_group(identifier)
        finally:
            fixture['census_active'] = False
        owner = fixture.get('owner')
        boundary_observed = fixture['session_faults'] > 0 if mode == 'changed_session' else bool(fixture['comparisons'])
        if owner is not None and selected(owner.process.pid) and boundary_observed:
            fixture['observed_rows'].append({pid: dict(row) for pid, row in rows.items()})
            if stop_on_observation and (mode != 'empty_then_changed_command' or len(fixture['observed_rows']) >= 2):
                publish_owned_stop(fixture['directory'], fixture['nonce'])
            if mode == 'observation_error':
                raise PermissionError('controlled original group reader refusal')
            if mode == 'reused_after_reap':
                owner.process.wait(timeout=3)
                # A different generation reusing the original numeric leader
                # after the actual Popen was reaped cannot borrow the fact.
                rows = {owner.process.pid: {'state': 'R', 'session': owner.session}}
            if mode == 'foreign_session_row' and owner.process.pid in rows:
                rows = {**rows, owner.process.pid: {**rows[owner.process.pid], 'session': owner.session + 1}}
            if mode == 'missing_session_row' and owner.process.pid in rows:
                rows = {**rows, owner.process.pid: {'state': rows[owner.process.pid]['state']}}
            fixture['returned_rows'].append({pid: dict(row) for pid, row in rows.items()})
        return rows

    def forbidden_signal(*args, **kwargs):
        pytest.fail('An unavailable command may not authorize group signals')

    monkeypatch.setattr(runtime._OwnedGroup, '__init__', initialize)
    monkeypatch.setattr(psutil.Process, 'cmdline', command)
    monkeypatch.setattr(psutil.Process, 'create_time', birth)
    monkeypatch.setattr(runtime.os, 'getsid', session)
    monkeypatch.setattr(runtime, '_group_members', group)
    monkeypatch.setattr(runtime.os, 'killpg', forbidden_signal)


@pytest.fixture
def fixture_phase(monkeypatch, tmp_path):
    """Control registration visibility between readers without a scheduling race.

    This tests the reader fixture's stop/activation boundary only. Literal
    synthetic readers perform no process lookup, launch, signal or OS query;
    the existing integration cases below still use actual owned children.
    """
    directory = tmp_path / 'fixture-phase'
    directory.mkdir()
    process = SimpleNamespace(pid=733, returncode=None)
    fixture = {'directory': directory, 'nonce': 'owned-fixture-phase'}
    calls = []

    def initialize(owner, original_process, _module):
        calls.append(original_process)
        owner.process = original_process
        owner.group = owner.session = 733
        owner.leader = (42.5, tuple(psutil.Process.cmdline(original_process)))

    monkeypatch.setattr(runtime._OwnedGroup, '__init__', initialize)
    monkeypatch.setattr(psutil.Process, 'cmdline', lambda _process: ['phase-owned-command'])
    monkeypatch.setattr(psutil.Process, 'create_time', lambda _process: 42.5)
    monkeypatch.setattr(runtime.os, 'getsid', lambda _pid: 733)
    monkeypatch.setattr(runtime, '_group_members', lambda _group: {733: {'state': 'S', 'session': 733}})
    return SimpleNamespace(fixture=fixture, process=process, calls=calls)


@pytest.mark.parametrize('census_reads_session', [False, True])
def test_changed_session_fixture_cannot_stop_before_actual_fault_is_observed(monkeypatch, fixture_phase, census_reads_session):
    case = fixture_phase
    if census_reads_session:
        # The supported macOS ps census queries getsid itself. That census
        # metadata must not be mistaken for the leader identity fault.
        monkeypatch.setattr(runtime, '_group_members',
            lambda _group: {733: {'state': 'S', 'session': runtime.os.getsid(733)}})
    identity_boundary(monkeypatch, case.fixture, 'changed_session')
    owner = runtime._OwnedGroup(case.process, None)
    assert case.calls == [case.process] and owner.leader == (42.5, ('phase-owned-command',))
    assert runtime.os.getsid(733) == 733
    # Exact hosted-compatible ordering: registration becomes visible after the
    # unchanged session read, before the following census. No fault occurred.
    (case.fixture['directory'] / 'registered.json').write_text('{}')
    assert runtime._group_members(733) == {733: {'state': 'S', 'session': 733}}
    assert case.fixture['session_faults'] == 0
    assert not (case.fixture['directory'] / 'stop.json').exists()
    assert runtime.os.getsid(733) == 734
    assert case.fixture['session_faults'] == 1
    assert runtime._group_members(733) == {733: {'state': 'S', 'session': 733}}
    assert json.loads((case.fixture['directory'] / 'stop.json').read_text()) == {'nonce': 'owned-fixture-phase'}


def test_child_fixture_withholds_argv_from_first_post_init_before_registration(monkeypatch, fixture_phase):
    case = fixture_phase
    identity_boundary(monkeypatch, case.fixture, 'empty_with_child', stop_on_observation=False)
    owner = runtime._OwnedGroup(case.process, None)
    assert case.calls == [case.process] and owner.leader == (42.5, ('phase-owned-command',))
    assert not (case.fixture['directory'] / 'registered.json').exists()
    assert psutil.Process.cmdline(case.process) == []
    assert case.fixture['comparisons'] == [{'pid': 733, 'actual_command': ['phase-owned-command'],
        'returned_command': [], 'original_returncode': None}]
    assert case.fixture['observed_rows'] == []


@pytest.mark.parametrize('mode', ['empty_at_exit', 'persistent_empty', 'changed_command',
    'empty_then_changed_command', 'changed_birth', 'changed_session', 'foreign_session_row',
    'missing_session_row', 'observation_error', 'reused_after_reap'])
def test_other_fixture_modes_retain_registration_activation(monkeypatch, fixture_phase, mode):
    case = fixture_phase
    identity_boundary(monkeypatch, case.fixture, mode)
    owner = runtime._OwnedGroup(case.process, None)
    assert owner.leader == (42.5, ('phase-owned-command',))
    assert psutil.Process.cmdline(case.process) == ['phase-owned-command']
    assert case.fixture['comparisons'] == [] and case.fixture['observed_rows'] == []


def execute(fixture, event, *, deadline=2000):
    return runtime.execute_owned_process(fixture['command'], deadline_ms=deadline, cancel_event=event,
        cwd=fixture['directory'], env={'PATH': os.defpath, 'LANG': 'C.UTF-8',
            'PYTHONDONTWRITEBYTECODE': '1', 'CUDA_VISIBLE_DEVICES': '', 'NVIDIA_VISIBLE_DEVICES': 'none'})


def record(fixture, outcome, mode):
    root = os.environ.get('MV_RUNTIME_TREE_RECEIPT_DIR')
    if root:
        value = {'mode': mode, 'outcome': outcome, 'comparisons': fixture['comparisons'],
                 'original_group_rows': fixture['observed_rows'], 'returned_group_rows': fixture['returned_rows'],
                 'reader_boundary_controlled': True,
                 'actual_cooperative_child': True, 'signals_sent': False,
                 'process_tree_qualified': False, 'model_or_native_qualified': False}
        (Path(root) / (mode + '-' + uuid.uuid4().hex + '.json')).write_text(json.dumps(value, indent=2) + '\n')


def test_unavailable_command_at_original_exit_does_not_become_unknown(monkeypatch, tmp_path):
    handle = runtime.CancellableExecution()
    with cooperative_leader(tmp_path / 'original-exit') as fixture:
        identity_boundary(monkeypatch, fixture, 'empty_at_exit')
        with handle.running() as event:
            outcome = execute(fixture, event)
        record(fixture, outcome, 'empty_at_exit')
        assert any(row['returned_command'] == [] and row['original_returncode'] is None
                   and row['actual_command'] == fixture['command'] for row in fixture['comparisons'])
        assert any(fixture['owner'].process.pid in rows for rows in fixture['observed_rows'])
        assert outcome['status'] == 'completed' and outcome['returncode'] == 0
        assert fixture['owner'].process.returncode == 0 and handle._quarantine is None
        assert handle.cancel() is False


def test_persistent_unavailable_command_refuses_deadline_without_signal(monkeypatch, tmp_path):
    handle = runtime.CancellableExecution()
    with cooperative_leader(tmp_path / 'persistent') as fixture:
        identity_boundary(monkeypatch, fixture, 'persistent_empty', stop_on_observation=False)
        with handle.running() as event:
            outcome = execute(fixture, event, deadline=300)
        record(fixture, outcome, 'persistent_empty')
        assert outcome['status'] == 'uncertain' and outcome['returncode'] != 0
        assert outcome['leader_returncode'] is None and outcome['ownership']['termination_attempted'] is False
        assert fixture['owner'].leader_matches() is False
        assert fixture['owner'].process.pid in outcome['ownership']['unknown_members']
        assert handle._active is event
        refuse_scope(handle)
    refuse_scope(handle)  # The prior deadline uncertainty cannot clear on disappearance.


@pytest.mark.parametrize('mode', ['changed_command', 'empty_then_changed_command', 'changed_birth', 'changed_session',
                                 'foreign_session_row', 'missing_session_row', 'observation_error', 'reused_after_reap'])
def test_unavailable_fact_cannot_mask_foreign_or_unproven_identity(monkeypatch, tmp_path, mode):
    handle = runtime.CancellableExecution()
    with cooperative_leader(tmp_path / mode) as fixture:
        identity_boundary(monkeypatch, fixture, mode)
        with handle.running() as event:
            outcome = execute(fixture, event)
        record(fixture, outcome, mode)
        if mode == 'changed_session':
            assert fixture['session_faults'] > 0, 'No changed session was actually observed'
        assert outcome['status'] == 'uncertain' and outcome['returncode'] != 0
        assert outcome['leader_returncode'] == 0
        assert outcome['ownership']['observation_failed'] or outcome['pid'] in outcome['ownership']['unknown_members']
        assert handle._active is event
        refuse_scope(handle)


def test_unavailable_original_command_cannot_enroll_observed_child(monkeypatch, tmp_path):
    handle = runtime.CancellableExecution()
    with owned_fixture(tmp_path / 'unregistered-child') as fixture:
        identity_boundary(monkeypatch, fixture, 'empty_with_child', stop_on_observation=False)
        with handle.running() as event:
            outcome = execute(fixture, event)
        identity, _ = assert_live(fixture)
        record(fixture, outcome, 'empty_with_child')
        assert outcome['status'] == 'uncertain' and outcome['returncode'] != 0
        assert identity['pid'] in outcome['ownership']['unknown_members']
        assert identity['pid'] not in [row['pid'] for row in outcome['ownership']['registered_members']]
        assert handle._active is event
        refuse_scope(handle)
        fixture['stop']()
        refuse_scope(handle)
