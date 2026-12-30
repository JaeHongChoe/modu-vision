"""What a lane leaves about its tests: the record that ``outcomes.py`` joins. It is a pytest plugin.

python -m pytest -p scripts.ci.record --record FILE.xml ...

The record of a hosted run is public, so it is made of these fields and of nothing else: for every test that was collected,
before any of them was deselected, its name, its outcome, whether its body was entered, and why it was skipped. No output,
no failure text, no host, no property. What pytest prints in such a run is public as well.

- The proof rests on names, so two collected tests with one name are refused: at collection by ``refuse_doubled`` (called by
  the ``conftest.py`` of the tests), and by the join, which finds ``doubled`` in the record.
- ``entered`` is said by the code of the test's own ``def`` and by nothing else: ``yes``, ``no``, or ``unknown`` where that
  code cannot be found, for example under a decorator that does not use ``functools.wraps``.
- Nothing of the machine is recorded or printed: a folder of this run is written as ``<work>``, ``<home>``, ``<tmp>`` or
  ``<python>``, with what the tests name below it. Any other absolute path ends its line, because it can hold any character
  and nobody can tell where it ends. The name of a test stays as the published source writes it, also with a route in it.
"""
from __future__ import annotations

import ast
from functools import lru_cache
import getpass
from importlib.util import resolve_name
import inspect
import os
from pathlib import Path
import platform
import re
import sys
import tempfile
import xml.etree.ElementTree as ElementTree

import pytest

TOOL = 4   # of sys.monitoring: 0, 1, 2 and 5 belong to debuggers, coverage, profilers and optimizers

# ---------------------------------------------------------------- what may be public

ADDRESS = r"""https?://[^\s'"<>]*"""                 # a page, not a file
ROUTE = r"""(?<![\w.])/api/[^\s'"<>\\]*"""           # of the product's own server
BEGINS = r"""(?<![A-Za-z])[A-Za-z]:[\\/]            # C:\ and C:/
    | (?<![\w.])\\{2,}[^\s\\]                      # \\server
    | (?<![\w.])\\(?!u[0-9a-f]{4}|x[0-9a-f]{2})[^\\/\r\n]{2,}[\\/]    # \folder\file, and not an escaped letter
    | (?<![\w.<])/+(?!<(?:work|home|tmp|python)>)[^\s/]    # /folder, //server
    | <//?[^\s/>]+/                                  # </folder/, and not </b>
    | (?<=\s-[A-Za-z])/[^\s/]                         # -I/folder
    | (?<![\w.<])/\s+[^\\/\r\n]*[\\/](?!\s)           # / folder/, and not: one / other
"""
ROLE = r'<(?:work|home|tmp|python)>[\\/]*'            # a folder of this run: what follows it begins no path
FOUND = re.compile(f'{ROLE}|{ADDRESS}|{ROUTE}|(?P<path>(?x:{BEGINS}))')


@lru_cache(maxsize=1)
def _known() -> dict[str, str]:
    """``{a folder of this run: its role}``. The first role of a folder stands."""
    temporary, found = tempfile.gettempdir(), {}
    own = [(str(Path.cwd()), 'work'), (temporary, 'tmp'), (sys.prefix, 'python'), (sys.base_prefix, 'python'), (str(Path.home()), 'home')]
    try:
        own.append((os.path.join(temporary, f'pytest-of-{getpass.getuser()}'), 'tmp'))   # pytest puts the user into its name
    except (OSError, KeyError):
        pass
    for folder, role in own:
        for written in (folder, str(Path(folder).resolve())):
            depth = len(Path(written).parts)
            if depth > 2 or depth == 2 and role != 'python':   # /usr says nothing about this run
                found.setdefault(written, role)
    return found


@lru_cache
def _roles(own: tuple):
    """What finds these folders, the longest first, however they are written: ``(expression, the role of each group)``."""
    texts, own = [], sorted(own, key=lambda pair: -len(pair[0]))
    for folder, _ in own:
        parts = re.split(r'[\\/]+', folder)
        text = re.escape(folder)
        if re.match('[A-Za-z]:', folder) or folder.startswith('\\'):   # Windows: either separator, doubled in a repr, any case
            text = '(?i:' + r'[\\/]{1,4}'.join(map(re.escape, parts)) + ')'
        # A short one such as /tmp is also the end of a relative path. A longer one is found behind a letter as well.
        texts.append(('' if len(parts) > 2 else r'(?<![\w.])') + f'({text})')
    # Not the beginning of a longer name beside it, and not a way out of the folder.
    return re.compile(f"(?:{'|'.join(texts)})" r"(?=[\\/]|\.?(?:\s|$)|[^\w.@~+-])(?![\\/]+(?:[^\\/\s]+[\\/]+)*\.\.(?:[\\/]|\W|$))"), [role for _, role in own]


def _named(text, own=None) -> str:
    """This text with the folders of this run under the names of their roles."""
    own = _known() if own is None else own
    if not own:
        return text
    expression, roles = _roles(tuple(own.items()))
    return expression.sub(lambda found: f'<{roles[found.lastindex - 1]}>', text)


def public(text, names=()) -> str:
    """This text without anything of the machine that it was written on. Its lines stay lines.

    A folder of this run becomes the name of its role, and the line goes on: what lies below it comes from the tests. Any
    other absolute path ends the line. The parameters of these tests stay as the source writes them: a route is no path."""
    text, lines, host = str(text), [], platform.node()
    kept_names = [part for part in {name[name.index('['):] for name in names if '[' in name} if part in text]
    for at, part in enumerate(kept_names):
        text = text.replace(part, f'\0{at}\0')
    for line in text.splitlines(keepends=True):
        body = line.rstrip('\r\n')
        kept = _named(body)
        if at := next((found.start() + 1 for found in FOUND.finditer(kept) if found.group('path')), 0):
            kept = kept[:at - 1] + '<path>'
        if host:
            kept = re.sub(rf'(?<!\w){re.escape(host)}(?!\w)', '<host>', kept)
        lines.append(kept + line[len(body):])
    return re.sub('\0(\\d+)\0', lambda found: kept_names[int(found[1])], ''.join(lines))


def names(path) -> list[str]:
    """The names in a record that look like a path."""
    return [name for name in (row.get('name') for row in ElementTree.parse(path).iter('test')) if public(name) != name]


def reason(text) -> str:
    """The first line of a reason, as it may be public."""
    line = public(next(iter(str(text).strip().splitlines()), ''))
    return re.sub(r'[^ -~\xa0-\ud7ff\ue000-\ufffd]+', ' ', line)[:200].strip()


class Public:
    """Where pytest writes its report, without anything of the machine."""

    def __init__(self, stream, names):
        self.stream, self.names = stream, names

    def write(self, text):
        return self.stream.write(public(text, self.names))

    def __getattr__(self, name):
        return getattr(self.stream, name)


# ---------------------------------------------------------------- which test it is

def _combination(item):
    """``(what tells it from another test of this name, how it is told to a person)``."""
    spec = getattr(item, 'callspec', None)
    code = getattr(getattr(item, 'function', None), '__code__', None)
    told = getattr(spec, '_idlist', None) or [f'{name} {at}' for name, at in getattr(spec, 'indices', {}).items()]
    return (code, tuple(sorted(getattr(spec, 'indices', {}).items()))), '(' + ', '.join(map(repr, told)) + ')'


def refuse_doubled(items):
    """End the collection where two tests have one name, and say which two. The same test chosen twice is one test."""
    seen, doubled = {}, []
    for item in items:
        own, told = _combination(item)
        first = seen.setdefault(item.nodeid, (own, told))
        if first[0] != own:
            doubled.append(f'{item.nodeid}: {first[1]} and {told}')
    if doubled:
        raise pytest.UsageError('two collected tests have one name. Give their parameters ids that differ:\n' + '\n'.join(doubled))


def _is(code, module, name):
    return code.co_qualname == name and Path(code.co_filename).name == Path(getattr(module, '__file__', None) or '').name


def _defined(code, module, name):
    """Whether this is the code of ``def name`` in this module, or in the module that it is imported from."""
    if module is None or _is(code, module, name):
        return module is not None
    try:
        tree = ast.parse(Path(module.__file__).read_text(encoding='utf-8'))
    except (OSError, TypeError, SyntaxError):
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            source = resolve_name('.' * node.level + (node.module or ''), module.__package__) if node.level else node.module
            for alias in node.names:
                if alias.name == '*' or (alias.asname or alias.name) == name:
                    there = sys.modules.get(source)
                    if there is not module and _defined(code, there, name if alias.name == '*' else alias.name):
                        return True
    return False


def body(item):
    """The code of the test's own ``def``, under its decorators, or None when what is found there is something else."""
    code = getattr(inspect.unwrap(getattr(item, 'function', None) or item), '__code__', None)
    name = getattr(item, 'originalname', None) or getattr(item, 'name', '')
    if code is None:
        return None
    for owner in getattr(getattr(item, 'cls', None), '__mro__', ()):
        if name in vars(owner):
            return code if _is(code, sys.modules.get(owner.__module__), f'{owner.__qualname__}.{name}') else None
    return code if _defined(code, getattr(item, 'module', None), name) else None


# ---------------------------------------------------------------- the plugin

class Record:
    def __init__(self, config, path):
        self.path, self.config = Path(path).resolve(), config
        self.tests, self.entered, self.now = {}, set(), None   # {test: [outcome, why]}
        self.seen, self.doubled, self.unknown, self.routes = {}, {}, set(), set()

    def _name(self, nodeid):
        file, *inner = nodeid.split('::', 1)
        file = (self.config.rootpath / file).resolve().relative_to(Path(self.config.invocation_params.dir).resolve())
        name = '::'.join([file.as_posix(), *inner])
        # A folder of this machine in a parameter. /tmp stays: the source can say it, and not every lane has its files there.
        return _named(name, {folder: role for folder, role in _known().items() if len(Path(folder).parts) > 2})

    # ---- what there is, before anything is deselected

    def pytest_itemcollected(self, item):
        name, (own, told) = self._name(item.nodeid), _combination(item)
        self.tests.setdefault(name, [None, ''])
        if public(name) != name:
            self.routes.add(name)
        first = self.seen.setdefault(name, (own, told))
        if first[0] != own:
            self.doubled.setdefault(name, reason(f'two collected tests have this name: {first[1]} and {told}'))

    def pytest_collectreport(self, report):
        if report.nodeid and not report.passed:
            self.tests[self._name(report.nodeid)] = ['skipped', self._why(report)] if report.skipped else ['failed', '']

    # ---- whether the body was entered: the interpreter tells when that code starts, whatever runs around it

    @pytest.hookimpl(tryfirst=True)
    def pytest_sessionstart(self):
        writer = self.config.get_terminal_writer()
        writer._file = Public(writer._file, self.routes)
        sys.monitoring.use_tool_id(TOOL, __name__)
        sys.monitoring.register_callback(TOOL, sys.monitoring.events.PY_START, self._started)

    def _started(self, code, _):
        if self.now and code is self.now[1]:
            self.entered.add(self.now[0])

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_call(self, item):
        if code := body(item):
            self.now = self._name(item.nodeid), code
            sys.monitoring.set_local_events(TOOL, code, sys.monitoring.events.PY_START)
        else:
            self.unknown.add(self._name(item.nodeid))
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
            if name in self.doubled:
                outcome, why = 'doubled', self.doubled[name]
            test = ElementTree.SubElement(record, 'test', name=name)
            if outcome:
                test.set('outcome', outcome)
                test.set('entered', 'yes' if name in self.entered and outcome != 'doubled' else 'unknown' if name in self.unknown else 'no')
            if why:
                test.set('why', why)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        ElementTree.ElementTree(record).write(self.path, encoding='utf-8', xml_declaration=True)


def pytest_addoption(parser):
    parser.addoption('--record', metavar='FILE', help='write the record that scripts/ci/outcomes.py joins')


def pytest_configure(config):
    if path := config.getoption('--record'):
        config.pluginmanager.register(Record(config, path))
