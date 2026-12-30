"""What a lane leaves about its tests: the record that ``outcomes.py`` joins. It is a pytest plugin.

python -m pytest -p scripts.ci.record --record FILE.xml ...

The record of a hosted run is public, so it is made of these fields and of nothing else: for every test that was collected,
before any of them was deselected, its name, its outcome, whether its body was entered, and why it was skipped. No output,
no failure text, no host, no property. A reason is one line, and it ends where an absolute path begins.
"""
from __future__ import annotations

import inspect
import os
from pathlib import Path
import platform
import re
import sys
import xml.etree.ElementTree as ElementTree

import pytest

PATH = re.compile(r'(?<![\w.])(?:[A-Za-z]:)?[\\/]+[\w.@~+-]+[\\/].*')
TOOL = 4   # of sys.monitoring: 0, 1, 2 and 5 belong to debuggers, coverage, profilers and optimizers


def reason(text) -> str:
    """The first line of a reason, without a path of this machine and without its name."""
    line = PATH.sub('<path>', next(iter(str(text).strip().splitlines()), ''))
    if host := platform.node():
        line = line.replace(host, '<host>')
    return re.sub(r'[^ -~\xa0-\ud7ff\ue000-\ufffd]+', ' ', line)[:200].strip()


def _body(item):
    """The code of the test function itself, under its decorators."""
    return getattr(inspect.unwrap(getattr(item, 'function', None) or item), '__code__', None)


class Record:
    def __init__(self, config, path):
        self.path, self.config = Path(path).resolve(), config
        self.tests, self.entered, self.now = {}, set(), None   # {test: [outcome, why]}

    def _name(self, nodeid):
        file, *inner = nodeid.split('::', 1)
        file = (self.config.rootpath / file).resolve().relative_to(Path(self.config.invocation_params.dir).resolve())
        return '::'.join([file.as_posix(), *inner])

    # ---- what there is, before anything is deselected

    def pytest_itemcollected(self, item):
        self.tests.setdefault(self._name(item.nodeid), [None, ''])

    def pytest_collectreport(self, report):
        if report.nodeid and not report.passed:
            self.tests[self._name(report.nodeid)] = ['skipped', self._why(report)] if report.skipped else ['failed', '']

    # ---- whether the body was entered: the interpreter tells when that code starts, whatever runs around it

    def pytest_sessionstart(self):
        sys.monitoring.use_tool_id(TOOL, __name__)
        sys.monitoring.register_callback(TOOL, sys.monitoring.events.PY_START, self._started)

    def _started(self, code, _):
        if self.now and code is self.now[1]:
            self.entered.add(self.now[0])

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_call(self, item):
        if code := _body(item):
            self.now = self._name(item.nodeid), code
            sys.monitoring.set_local_events(TOOL, code, sys.monitoring.events.PY_START)
        try:
            return (yield)
        finally:
            self.now = None

    # ---- what came out

    @staticmethod
    def _why(report):
        told = report.longrepr[2] if isinstance(report.longrepr, tuple) else report.longrepr
        return reason(str(told).removeprefix('Skipped: '))

    def pytest_runtest_logreport(self, report):
        test = self.tests.setdefault(self._name(report.nodeid), [None, ''])
        if report.failed:
            test[:] = 'failed', ''
        elif report.when != 'teardown' and report.skipped:
            test[:] = ('expected failure', '') if hasattr(report, 'wasxfail') else ('skipped', self._why(report))
        elif report.when == 'call':
            test[:] = 'passed', ''

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self):
        sys.monitoring.free_tool_id(TOOL)
        record = ElementTree.Element('outcomes', attempt=os.environ.get('GITHUB_RUN_ATTEMPT') or '1')
        for name, (outcome, why) in sorted(self.tests.items()):
            test = ElementTree.SubElement(record, 'test', name=name)
            if outcome:
                test.set('outcome', outcome)
                test.set('entered', 'yes' if name in self.entered else 'no')
            if why:
                test.set('why', why)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        ElementTree.ElementTree(record).write(self.path, encoding='utf-8', xml_declaration=True)


def pytest_addoption(parser):
    parser.addoption('--record', metavar='FILE', help='write the record that scripts/ci/outcomes.py joins')


def pytest_configure(config):
    if path := config.getoption('--record'):
        config.pluginmanager.register(Record(config, path))
