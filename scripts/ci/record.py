"""What a lane leaves about its tests: the record that ``outcomes.py`` joins. It is a pytest plugin.

python -m pytest -p scripts.ci.record --record FILE.xml ...

The record of a hosted run is public, so it is made of these fields and of nothing else: for every test that was collected,
before any of them was deselected, its name, its parameter ids, its outcome, whether its body was entered, and why it was skipped. No output,
no failure text, no host, no property. What pytest prints in such a run is public as well.

- The proof rests on names, so two collected tests with one name are refused: at collection by ``refuse_doubled`` (called by
  the ``conftest.py`` of the tests), and by the join, which finds ``doubled`` in the record.
  ``ids`` holds the list of parameter ids behind a name: the joined text does not tell ``a-b, c`` from ``a, b-c``.
- A name is made once, at collection. Nothing that a test does while it runs changes the name of any later line.
- ``entered`` is said by the code of the test's own ``def`` and by nothing else: ``yes``, ``no``, or ``unknown`` where that
  code cannot be found, for example under a decorator that does not use ``functools.wraps``. Its own is what stands in the
  file that the test was collected from, or in the file that this one imports the test from by name.
- Nothing of the machine is recorded or printed: a folder of this run is written as ``<work>``, ``<home>``, ``<tmp>`` or
  ``<python>``, with what the tests name below it. Any other absolute path ends its line, because it can hold any character
  and nobody can tell where it ends. The name of a test stays as the published source writes it, also with a route in it.
- The account and the host of this machine become ``<user>`` and ``<host>`` where they stand as whole words. A name of one or
  two letters is left. These two and the folders of the run are all that is protected: no other value that a test prints is.
"""
from __future__ import annotations

import ast
from functools import lru_cache
import getpass
from importlib.util import resolve_name
import inspect
import json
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
ROLE = r'<(?:work|home|tmp|python|host|user)>[\\/]*'  # what this file wrote: what follows it begins no path
WRITTEN = '<(?:work|home|tmp|python|path|host|user)>'
FOUND = re.compile(f'{ROLE}|{ADDRESS}|{ROUTE}|(?P<path>(?x:{BEGINS}))')


BASES = []   # the folder that ``--basetemp`` names. Only itself: what lies beside it is of the machine


@lru_cache(maxsize=1)
def _known() -> dict[str, str]:
    """``{a folder of this run: its role}``. The first role of a folder stands."""
    temporary, found = tempfile.gettempdir(), {written: 'tmp' for base in BASES for written in (os.path.abspath(base), str(Path(base).resolve()))}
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
    # Not the beginning of a longer name beside it. A parent component anywhere behind it can be a way out of the folder:
    # a name may hold spaces, so nobody can tell that the path ended before it.
    return re.compile(f"(?:{'|'.join(texts)})" r"(?=[\\/]|\.?(?:\s|$)|[^\w.@~+-])(?P<out>[\\/](?:[^\r\n]*[\\/])?\.\.(?:[^\w.\r\n][^\r\n]*)?$)?"), [role for _, role in own]


def _named(text, own=None) -> str:
    """This text with the folders of this run under the names of their roles."""
    own = _known() if own is None else own
    if not own:
        return text
    expression, roles = _roles(tuple(own.items()))
    return expression.sub(lambda found: '<path>' if found['out'] else f'<{roles[found.lastindex - 1]}>', text)


def _nobody(text, *who) -> str:
    """This text without the host or the account of this machine, whichever is asked for."""
    for role, name in (('host', platform.node), ('user', getpass.getuser)):
        try:
            name = name() if role in who else ''
        except (OSError, KeyError):   # an account without a name
            continue
        if len(name) > 2:
            text = re.sub(rf'{WRITTEN}|(?<!\w){re.escape(name)}(?!\w)', lambda found: f'<{role}>' if found[0] == name else found[0], text)
    return text


def public(text, names=()) -> str:
    """This text without anything of the machine that it was written on. Its lines stay lines.

    A folder of this run becomes the name of its role, and the line goes on: what lies below it comes from the tests. Any
    other absolute path ends the line. The parameters of these tests stay as the source writes them: a route is no path.
    ``names`` holds the tests, or says for the brackets that pytest prints how the record writes them."""
    text, lines = str(text), []
    if not isinstance(names, dict):
        names = {name[name.index('['):]: name[name.index('['):] for name in names if '[' in name}
    kept_names = [(printed, told) for printed, told in names.items() if printed in text]
    for at, (printed, _) in enumerate(kept_names):
        text = text.replace(printed, f'\0{at}\0')
    for line in text.splitlines(keepends=True):
        body = line.rstrip('\r\n')
        kept = _named(body)
        if at := next((found.start() + 1 for found in FOUND.finditer(kept) if found.group('path')), 0):
            kept = kept[:at - 1] + '<path>'
        lines.append(_nobody(kept, 'host', 'user') + line[len(body):])
    return re.sub('\0(\\d+)\0', lambda found: kept_names[int(found[1])][1], ''.join(lines))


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

def _ids(item):
    """The ids of the parameters, one for each decorator. pytest joins them with ``-``, which an id can hold as well."""
    spec = getattr(item, 'callspec', None)
    told = getattr(spec, '_idlist', None)
    return [str(one) for one in told] if told and '-'.join(map(str, told)) == spec.id else [spec.id] if spec else []


def _stable(text):
    """This id without what only this machine has. /tmp stays: the source can say it, and not every lane has its files there."""
    return _nobody(_named(text, {folder: role for folder, role in _known().items() if len(Path(folder).parts) > 2}), 'host')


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


def _is(code, path, name):
    """Whether this is the code of ``def name`` in this file. A file of the same name elsewhere is another one."""
    return path is not None and code.co_qualname == name and Path(code.co_filename).resolve() == Path(path).resolve()


def _imported(code, item, name):
    """Whether the file of this test has no ``def name`` itself, and imports the test from the file that this code stands in."""
    module = getattr(item, 'module', None)
    try:
        nodes = list(ast.walk(ast.parse(item.path.read_text(encoding='utf-8'))))
    except (OSError, SyntaxError):
        return False
    if any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name for node in nodes):
        return False
    for node in nodes:
        if isinstance(node, ast.ImportFrom):
            source = resolve_name('.' * node.level + (node.module or ''), module.__package__) if node.level else node.module
            for alias in node.names:
                if (alias.name == '*' or (alias.asname or alias.name) == name) and _is(
                        code, getattr(sys.modules.get(source), '__file__', None), name if alias.name == '*' else alias.name):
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
            return code if _is(code, item.path, f'{owner.__qualname__}.{name}') else None
    return code if _is(code, item.path, name) or _imported(code, item, name) else None


# ---------------------------------------------------------------- the plugin

class Record:
    def __init__(self, config, path):
        self.path, self.config = Path(path).resolve(), config
        self.tests, self.entered, self.now = {}, set(), None   # {test: [outcome, why]}
        self.seen, self.doubled, self.unknown = {}, {}, set()
        self.names, self.ids, self.brackets = {}, {}, {}   # {as pytest says it: the public name}, {name: ids}, what `public` leaves

    def _name(self, nodeid):
        """The name that this test got at collection."""
        if nodeid not in self.names:
            file, *inner = nodeid.split('::', 1)
            file = (self.config.rootpath / file).resolve().relative_to(Path(self.config.invocation_params.dir).resolve())
            self.names[nodeid] = '::'.join([file.as_posix(), *inner])
        return self.names[nodeid]

    # ---- what there is, before anything is deselected

    def pytest_itemcollected(self, item):
        name, (own, told), ids = self._name(item.nodeid), _combination(item), _ids(item)
        printed = f"[{'-'.join(ids)}]"
        if ids and name.endswith(printed):
            stable = [_stable(one) for one in ids]
            written = f"[{'-'.join(stable)}]"
            name = self.names[item.nodeid] = name.removesuffix(printed) + written
            self.ids[name] = stable
            if public(printed) != printed:
                self.brackets[printed] = written
        self.tests.setdefault(name, [None, ''])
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
        writer._file = Public(writer._file, self.brackets)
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
            if name in self.ids:
                test.set('ids', json.dumps(self.ids[name]))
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
        if config.option.basetemp:
            BASES[:] = [str(config.option.basetemp)]
            _known.cache_clear()
        config.pluginmanager.register(Record(config, path))
