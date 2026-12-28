"""scripts/rebuild/select_tests.py chooses test files by what each test executed, not by module names in their text."""
import gzip
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts' / 'rebuild'


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


selector, recorder = load('select_tests'), load('record_test_map')
A, B, C, D = (f'backend/tests/test_{name}.py' for name in 'abcd')
STORE = 'backend/api/v2/store.py'
SOURCE = '''LIMIT = 3
class Box:
    size: int = 1
    def area(self):
        return self.size
def read(path):
    def clean(text):
        return text.strip()
    return clean(path)
def write(path, text="x"):
    return text
'''


Change = selector.Change


@pytest.mark.parametrize('old,new,expected', [
    ('return text\n', 'return text  # said again\n', Change()),
    ('    return text\n', '    return text + "."\n', Change({'write'})),
    ('text.strip()', 'text', Change({'read.<locals>.clean'})),
    ('return self.size', 'return 2', Change({'Box.area'})),
    ('text="x"', 'text="y"', Change({'write'}, signature=True)),
    ('LIMIT = 3', 'LIMIT = 4', Change(names={'LIMIT'})),
    ('LIMIT = 3', 'LIMIT = 3\nprint(LIMIT)', Change({'<module>'})),
    ('size: int = 1', 'size: int = 2', Change({'Box.area'}, {'Box'})),
    ('def write', '@cached\ndef write', Change({'write'}, signature=True)),
    ('def write(path', 'def added(): pass\ndef write(path', Change({'added'}, {'added'}, True)),
])
def test_a_change_is_named_by_what_holds_it(old, new, expected):
    assert old in SOURCE
    assert selector.compare(SOURCE, SOURCE.replace(old, new)) == expected


def test_a_new_or_deleted_module_names_everything_in_it():
    for before, after in (('', SOURCE), (SOURCE, '')):
        change = selector.compare(before, after)
        assert change.functions == {'read', 'read.<locals>.clean', 'write', 'Box.area'}
        assert {'LIMIT', 'Box'} <= change.names and change.signature


def test_a_changed_name_is_followed_to_the_functions_that_use_it():
    sources = {STORE: 'LIMIT = 3\nDOUBLE = LIMIT * 2\ndef own(): return LIMIT\ndef not_it(): return 1\n',
               'backend/a.py': 'from backend.api.v2.store import DOUBLE\ndef through(): return DOUBLE\ndef idle(): pass\n',
               'backend/b.py': 'from backend.api.v2 import store\nclass M:\n    def go(self, n=store.LIMIT): return n\n',
               'backend/c.py': 'LIMIT = 9\ndef unrelated(): return LIMIT\n'}
    found = selector.users({STORE: Change(names={'LIMIT'})}, sources)
    assert {path: names for path, names in found.items() if names} == {
        STORE: {'own'}, 'backend/a.py': {'through'}, 'backend/b.py': {'M.go'}}


def test_a_name_counts_only_where_it_comes_from_the_changed_module():
    sources = {STORE: 'LIMIT = 3\ndef word(): return "LIMIT"\n',
               'backend/a.py': 'from backend.api.v2 import store as s\ndef through(): return s.LIMIT\n'
                               'def other(x): return x.LIMIT\n',
               'backend/b.py': 'import backend.c\n# store\ndef own(LIMIT): return LIMIT\n',
               'backend/d.py': 'def late():\n    from .api.v2.store import LIMIT as top\n    return top\n'}
    found = selector.users({STORE: Change(names={'LIMIT'})}, sources)
    assert {path: names for path, names in found.items() if names} == {'backend/a.py': {'through'}, 'backend/d.py': {'late'}}


def test_a_function_most_files_run_chooses_only_files_that_name_its_module(monkeypatch):
    monkeypatch.setattr(selector, 'COMMON', 2)
    table = recorder.fold([record(f'tests/test_{name}.py::one', [(STORE, 'open_store')]) for name in 'abc'], 'abc')
    common = set()
    chosen = selector.select({STORE: Change({'open_store'})}, {**TEXTS, A: 'from backend.api.v2 import store'}, table,
                             {STORE: SOURCE}, common)
    assert set(chosen) == {A} and common == {f'{STORE}:open_store'}
    monkeypatch.setattr(selector, 'COMMON', 3)
    assert set(selector.select({STORE: Change({'open_store'})}, TEXTS, table, {STORE: SOURCE})) == {A, B, C}


def record(test, functions=(), reads=(), children=0, seconds=1.0):
    return {'test': test, 'functions': [list(name) for name in functions], 'reads': list(reads),
            'children': children, 'seconds': seconds}


@pytest.fixture
def table():
    return recorder.fold([
        record('tests/test_a.py::one', [(STORE, 'read')]),
        record('tests/test_a.py::two[x::y]', [(STORE, 'write')], seconds=2.5),
        record('tests/test_b.py::one', [(STORE, 'write')], reads=['docs/manual/inspector.md']),
        record('tests/test_c.py::one', [('backend/api/v2/other.py', 'go')], children=1),
    ], 'abc')


def test_the_map_adds_up_a_file_and_keeps_which_tests_start_a_process(table):
    assert table['tests'] == [A, B, C] and table['seconds'] == [3.5, 1.0, 1.0]
    assert table['functions'][STORE] == {'read': [0], 'write': [0, 1]}
    assert table['children'] == [2] and table['reads'] == {'docs/manual/inspector.md': [1]}


TEXTS = {A: '', B: '', C: '', D: ''}


@pytest.mark.parametrize('changes,texts,expected', [
    ({STORE: Change({'read'})}, {}, {A}),
    ({STORE: Change({'write'})}, {}, {A, B}),
    ({STORE: Change({'<module>'})}, {}, {A, B}),
    ({STORE: Change({'nobody'})}, {}, set()),
    ({STORE: Change(names={'read'})}, {}, set()),
    ({'docs/manual/inspector.md': Change({'<module>'})}, {}, {B}),
    ({C: Change({'<module>'})}, {}, {C}),
    # Named in the text: only where the record is incomplete (C starts a process, D is not in the map).
    ({STORE: Change({'nobody'})}, {B: 'from backend.api.v2 import store', C: 'from backend.api.v2 import (\n  x, store)',
                                    D: 'import backend.api.v2.store'}, {C, D}),
    ({STORE: Change({'nobody'})}, {D: 'from backend.api.v2 import storefront'}, set()),
    ({STORE: Change({'read'}, signature=True)}, {B: 'spec = app.openapi()'}, {A, B}),
    ({'backend/tests/helpers.py': Change({'<module>'})}, {B: 'from backend.tests.helpers import sample'}, {B}),
])
def test_each_rule_chooses_its_files_and_no_other(table, changes, texts, expected):
    assert set(selector.select(changes, {**TEXTS, **texts}, table, {STORE: SOURCE})) == expected


def test_the_recorder_keeps_product_functions_only(tmp_path):
    found = recorder.Recorder(tmp_path)
    for path in ('backend/engine/job.py', 'backend/tests/test_a.py', 'backend/conftest.py', '../elsewhere/backend/x.py'):
        found.entered(compile('def go(): pass', str(tmp_path / path), 'exec').co_consts[0], 0)
    assert found.functions == {('backend/engine/job.py', 'go')}


def test_command_line_compares_a_branch_with_its_base(tmp_path):
    def git(*args):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@localhost', *args], cwd=tmp_path, check=True,
                              capture_output=True, text=True).stdout.strip()

    for path, text in {STORE: SOURCE, A: 'one', B: 'two', C: 'three'}.items():
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding='utf-8')
    git('init', '-q')
    git('add', '.')
    git('commit', '-qm', 'base')
    base = git('rev-parse', 'HEAD')
    table = recorder.fold([record('tests/test_a.py::x', [(STORE, 'read')], seconds=4),
                           record('tests/test_b.py::x', [(STORE, 'write')])], base)
    with gzip.open(tmp_path / 'map.json.gz', 'wt', encoding='utf-8') as handle:
        json.dump(table, handle)
    (tmp_path / STORE).write_text(SOURCE.replace('text.strip()', 'text').replace('return clean(path)', 'return clean(path) or ""'),
                                  encoding='utf-8')
    (tmp_path / D).write_text('new', encoding='utf-8')
    command = [sys.executable, str(SCRIPTS / 'select_tests.py'), '--root', str(tmp_path), '--base', base,
               '--map', str(tmp_path / 'map.json.gz')]
    working = subprocess.run(command, capture_output=True, text=True, check=True)
    assert working.stdout.split() == [A, D]
    assert '2 of 4 test files, 4 s' in working.stderr and '(1 not in it)' in working.stderr
    git('add', '-A', 'backend')
    git('commit', '-qm', 'change')
    assert subprocess.run([*command, '--head', 'HEAD'], capture_output=True, text=True, check=True).stdout.split() == [A, D]
