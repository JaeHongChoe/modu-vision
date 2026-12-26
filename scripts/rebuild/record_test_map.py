"""Record which product functions each backend test executes, for scripts/rebuild/select_tests.py.

A pytest plugin (nothing in the repository loads it) and the step that folds its records into one map file:

  MV_TEST_MAP_DIR=<empty folder> PYTHONPATH=scripts/rebuild PYTEST_ADDOPTS='-p record_test_map' <any pytest command>
  python scripts/rebuild/record_test_map.py <that folder> <map.json.gz> --commit <the commit that ran>

``sys.monitoring`` reports a function the first time a test enters it and then stays silent until the next test. A
child process is not followed: the map names the test files that start one, because their record is incomplete.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import gzip
import inspect
import json
import os
from pathlib import Path
import sys

TOOL = 4
TEXT = ('.py', '.md', '.ts', '.tsx', '.json', '.yml', '.sh', '.toml', '.txt', '.css', '.js', '.mjs', '.cjs', '.lock')
LOADERS = ('linecache.py', 'rewrite.py')


class Recorder:
    """The functions entered, repository files read and child processes started since the last ``begin``."""

    def __init__(self, root: Path):
        self.root = os.path.join(os.path.normpath(root), '')
        self.product: dict[str, str] = {}
        self.functions: set[tuple[str, str]] = set()
        self.reads: set[str] = set()
        self.children = 0
        self.active = False

    def inside(self, path: str) -> str:
        full = os.path.normpath(os.path.join(os.getcwd(), path))
        return full[len(self.root):].replace(os.sep, '/') if full.startswith(self.root) else ''

    def entered(self, code, _offset):
        if not code.co_flags & inspect.CO_OPTIMIZED:
            return sys.monitoring.DISABLE  # a module or class body runs once, for whichever test imports it first
        path = self.product.get(code.co_filename)
        if path is None:
            path = self.inside(code.co_filename)
            if not path.startswith('backend/') or '/tests/' in path or path.endswith('conftest.py'):
                path = ''
            self.product[code.co_filename] = path
        if path:
            self.functions.add((path, code.co_qualname))
        return sys.monitoring.DISABLE

    def audit(self, event, args):
        if not self.active:
            return
        if event == 'subprocess.Popen':
            words = args[1] if isinstance(args[1], (list, tuple)) else [args[1]]
            self.children += 'python' in str(words[0] if words else '') or str(args[0]) == sys.executable
        elif event == 'open' and isinstance(args[0], str) and args[0].endswith(TEXT):
            opener = sys._getframe(1).f_code.co_filename
            if 'importlib' not in opener and not opener.endswith(LOADERS):
                path = self.inside(args[0])
                if path and 'node_modules/' not in path:
                    self.reads.add(path)

    def install(self):
        watch = sys.monitoring
        watch.use_tool_id(TOOL, 'test-map')
        watch.register_callback(TOOL, watch.events.PY_START, self.entered)
        watch.set_events(TOOL, watch.events.PY_START)
        sys.addaudithook(self.audit)
        self.active = True

    def remove(self):
        sys.monitoring.set_events(TOOL, 0)
        sys.monitoring.free_tool_id(TOOL)
        self.active = False  # an audit hook cannot be taken off, so it goes quiet instead

    def begin(self):
        self.functions.clear()
        self.reads.clear()
        self.children = 0
        sys.monitoring.restart_events()


def pytest_configure(config):
    folder = os.environ.get('MV_TEST_MAP_DIR')
    if folder:
        config.pluginmanager.register(Writer(Recorder(Path.cwd()), Path(folder)))


class Writer:
    def __init__(self, recorder: Recorder, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        self.recorder, self.seconds, self.pid = recorder, 0.0, os.getpid()
        self.out = open(folder / f'map-{self.pid}.jsonl', 'w', encoding='utf-8')
        recorder.install()

    def pytest_runtest_logstart(self, nodeid, location):
        self.recorder.begin()
        self.seconds = 0.0

    def pytest_runtest_logreport(self, report):
        self.seconds += report.duration

    def pytest_runtest_logfinish(self, nodeid, location):
        if os.getpid() != self.pid:
            return
        found = self.recorder
        self.out.write(json.dumps({'test': nodeid, 'seconds': round(self.seconds, 3), 'children': found.children,
                                   'functions': sorted(map(list, set(found.functions))), 'reads': sorted(found.reads)}) + '\n')
        self.out.flush()

    def pytest_unconfigure(self):
        self.recorder.remove()  # before the interpreter clears the modules the callback uses
        self.out.close()


def fold(records, commit: str) -> dict:
    """One map per test file: what it runs, what it reads, how long it takes and whether it starts children."""
    seconds: dict[str, float] = defaultdict(float)
    functions: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    reads: dict[str, set[str]] = defaultdict(set)
    children: set[str] = set()
    for record in records:
        file = record['test'].split('::', 1)[0]
        file = file if file.startswith('backend/') else 'backend/' + file
        seconds[file] += record['seconds']
        if record['children']:
            children.add(file)
        for path, name in record['functions']:
            functions[path][name].add(file)
        for path in record['reads']:
            reads[path].add(file)
    tests = sorted(seconds)
    number = {file: index for index, file in enumerate(tests)}
    return {'commit': commit, 'tests': tests, 'seconds': [round(seconds[file], 1) for file in tests],
            'children': sorted(number[file] for file in children),
            'functions': {path: {name: sorted(number[file] for file in files) for name, files in sorted(names.items())}
                          for path, names in sorted(functions.items())},
            'reads': {path: sorted(number[file] for file in files) for path, files in sorted(reads.items())}}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n', 1)[0])
    parser.add_argument('records', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--commit', required=True)
    args = parser.parse_args(argv)

    def lines():
        for path in sorted(args.records.glob('map-*.jsonl')):
            with path.open(encoding='utf-8') as handle:
                for line in handle:
                    yield json.loads(line)

    table = fold(lines(), args.commit)
    with gzip.open(args.output, 'wt', encoding='utf-8') as handle:
        json.dump(table, handle, separators=(',', ':'))
    print(f'{len(table["tests"])} test files, {len(table["functions"])} product modules, '
          f'{len(table["children"])} test files start a child process')
    return 0


if __name__ == '__main__':
    sys.exit(main())
