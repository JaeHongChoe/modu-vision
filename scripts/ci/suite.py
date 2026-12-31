"""Plan complete pytest files deterministically, then run this machine's part."""
from __future__ import annotations

import argparse
import ast
from functools import lru_cache
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from scripts.ci.related_checks import GUARD_ONLY, ROOT, full_pytest_references

# Hosted seconds from the release snapshot. Keys omit test_ and .py.
SECONDS = json.loads(Path(__file__).with_name('seconds.json').read_text(encoding='utf-8'))
# A part of the fast lane has 25 minutes, and its installation takes some of them. A selection that needs longer by the
# seconds above is not started there: the full regression decides.
FAST_MINUTES = 18


def seconds(path: str, lane: str, root: Path = ROOT) -> int:
    if '::' in path:
        return 3
    key = Path(path).stem.removeprefix('test_')
    known = SECONDS.get(key, {}).get(lane)
    if known:
        return known
    if lane == 'engine':
        return 60
    # Observed bytes of source per second of backend tests.
    return max(3, (root / path).stat().st_size // 364)


# How a test file names the engine (or the weights) that a lane has.
MARKERS = {'engine': 'MODU_GETITUNE_PYTHON', 'anomaly': 'MODU_ANOMALY_', 'smartlabel': 'MV_SAM_COLD_'}


def _root(path: Path) -> Path:
    """The folder that ``backend.tests`` is imported from."""
    return next((folder.parent.parent for folder in path.parents if folder.name == 'tests' and folder.parent.name == 'backend'),
                path.parent)


def _imported(node, path: Path):
    """The full dotted names of an import: ``(name in the file, or '*', what it stands for)``."""
    if isinstance(node, ast.Import):
        for name in node.names:
            yield (name.asname, name.name) if name.asname else (name.name.split('.')[0],) * 2
        return
    package = node.module or ''
    if node.level:
        folder = path.parents[node.level - 1].relative_to(_root(path)).parts
        package = '.'.join([*folder, *([node.module] if node.module else [])])
    for name in node.names:
        yield (name.name, package) if name.name == '*' else (name.asname or name.name, f'{package}.{name.name}')


def _given(node):
    """The names that ``@fixture(name=…)`` gives this function."""
    return [word.value.value for mark in getattr(node, 'decorator_list', ()) if isinstance(mark, ast.Call)
            for word in mark.keywords if word.arg == 'name' and isinstance(word.value, ast.Constant)]


@lru_cache(maxsize=None)
def _module(path: Path):
    """``({name: [its statement and source]}, {imported name: what it stands for}, [modules of which it has every name],
    its tree)`` of a test file. An import inside a function counts as well."""
    text = path.read_text(encoding='utf-8')
    tree, lines = ast.parse(text), text.splitlines()
    own, brought, whole = {}, {}, []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = [node.name, *_given(node)]
        else:   # also a name that is set below an ``if`` or a ``try``
            names = [part.id for part in ast.walk(node) if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store)]
            if isinstance(node, (ast.If, ast.Try, ast.With)):
                names += [part.name for part in ast.walk(node) if isinstance(part, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
        first = min([node.lineno, *(mark.lineno for mark in getattr(node, 'decorator_list', ()))])
        for name in dict.fromkeys(names):
            own.setdefault(name, []).append((node, '\n'.join(lines[first - 1:node.end_lineno])))
        if 'pytest_plugins' in names:   # their fixtures are fixtures of this file
            whole += [part.value for part in ast.walk(node) if isinstance(part, ast.Constant) and isinstance(part.value, str)]
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for name, target in _imported(node, path):
                if target == 'backend' or target == 'backend.tests' or target.startswith('backend.tests.'):
                    if name == '*':
                        whole.append(target)
                    else:
                        brought[name] = target
    return own, brought, [name for name in whole if name.startswith('backend.tests.')], tree


@lru_cache(maxsize=None)
def _conftests(path: Path) -> list[Path]:
    """The files whose fixtures ``path`` can ask for without an import, the nearest first."""
    root = _root(path)
    return [file for folder in path.parents if folder == root or root in folder.parents
            if (file := folder / 'conftest.py').is_file() and file != path]


def _asked(tree):
    """The names by which a function can ask for a fixture: its arguments, ``usefixtures`` and ``getfixturevalue``."""
    for part in ast.walk(tree):
        if isinstance(part, ast.arg):
            yield part.arg
        elif isinstance(part, ast.Call) and getattr(part.func, 'attr', None) in ('usefixtures', 'getfixturevalue'):
            yield from (name.value for name in part.args if isinstance(name, ast.Constant) and isinstance(name.value, str))


def _autouse(node):
    """``@fixture(autouse=…)`` over a function, or ``name = fixture(autouse=…)(function)``."""
    made = getattr(node, 'decorator_list', None)
    return any(word.arg == 'autouse' and getattr(word.value, 'value', True)
               for part in ([node] if made is None else made) for call in ast.walk(part) if isinstance(call, ast.Call)
               for word in call.keywords)


def _origin(path: Path, name: str):
    """The statements that give this name its value, in the test module that the file has it from."""
    found, waiting = set(), [(path, name)]
    while waiting:
        file, name = place = waiting.pop()
        if place in found:
            continue
        found.add(place)
        own, brought, whole, _ = _module(file)
        if name in own:
            yield from (node for node, _ in own[name])
        elif name in brought:
            file, rest = _file(_root(file), brought[name])
            waiting += [(file, rest[0])] if file and rest else []
        else:
            waiting += [(file, name) for file in (_file(_root(file), module)[0] for module in whole) if file]


def _for_all(path: Path, name: str):
    """A fixture that nobody has to ask for, wherever the file has it from, or a hook."""
    return name.startswith('pytest_') and name != 'pytest_plugins' or any(map(_autouse, _origin(path, name)))


@lru_cache(maxsize=None)
def _named(path: Path):
    """``{the name= of an imported fixture: its name in this file}``."""
    return {given: name for name in _module(path)[1] for node in _origin(path, name) for given in _given(node)}


def _mentioned(node):
    """Every name in it with the attributes that follow: ``a.b.c`` gives ``a``, ``a.b`` and ``a.b.c``."""
    for part in ast.walk(node):
        rest, base = [], part
        while isinstance(base, ast.Attribute):
            rest.insert(0, base.attr)
            base = base.value
        if isinstance(base, ast.Name):
            yield base.id, tuple(rest)


def _file(root: Path, dotted: str):
    """The test module that a dotted name begins with, and the rest of the name."""
    parts = dotted.split('.')
    for end in range(len(parts), 2, -1):
        path = root.joinpath(*parts[:end])
        for file in (path.with_name(path.name + '.py'), path / '__init__.py'):
            if file.is_file():
                return file, tuple(parts[end:])
    return None, ()


@lru_cache(maxsize=None)
def _step(where: Path, name: str, rest: tuple):
    """The source of this name in this file, and the names that it rests on: ``(sources, ((file, name, attributes), ...))``."""
    own, brought, whole, _ = _module(where)
    if name in brought:
        file, left = _file(_root(where), '.'.join([brought[name], *rest]))
        return (), ((file, left[0], left[1:]),) if file and left else ()
    if name in own:
        return (tuple(text for _, text in own[name]),
                tuple(dict.fromkeys((where, *other) for node, _ in own[name]
                                    for other in (*_mentioned(node), *((asked, ()) for asked in _asked(node))))))
    if name in _named(where):
        return (), ((where, _named(where)[name], rest),)
    files = [*(_file(_root(where), module)[0] for module in whole), *_conftests(where)]
    return (), tuple((file, name, rest) for file in files if file)


def _behind(path: Path, names) -> str:
    """The source of these names, and of every name of the test modules that they rest on."""
    found, waiting, texts = set(), [(path, *name) for name in names], {}
    while waiting:
        place = waiting.pop()
        if place not in found:
            found.add(place)
            sources, more = _step(*place)
            texts.update(dict.fromkeys(sources))
            waiting += more
    return '\n'.join(texts)


def _skips(node, words=('skip', 'skipif')):
    return any(isinstance(part, ast.Call) and getattr(part.func, 'attr', getattr(part.func, 'id', None)) in words for part in ast.walk(node))


def skips(path: Path) -> str:
    """What decides whether cases of this file are skipped: the conditions of its marks and the functions that skip, with
    everything they take from other test modules."""
    own_names, brought, whole, tree = _module(path)
    names, own = [], []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and getattr(node.func, 'attr', getattr(node.func, 'id', None)) == 'skipif'
                or isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _skips(node, ('skip',))
                or isinstance(node, ast.If) and node in tree.body and _skips(node, ('skip',))):   # the whole file
            names += _mentioned(node)
            own.append(ast.unparse(node))
    # A mark or a fixture that was made in another test module skips here too.
    used = {(name, ()) for name in brought}
    used.update(place for place in _mentioned(tree) if place[1] and place[0] in brought)
    waiting, seen = [*(_file(_root(path), module)[0] for module in whole), *_conftests(path)], set()
    arguments = set(_asked(tree))
    if whole:
        used.update(place for place in _mentioned(tree) if place[0] not in own_names and place[0] not in brought)
    while waiting:   # a fixture is asked for by its name
        file = waiting.pop()
        if file and file not in seen:
            seen.add(file)
            there, taken, more, _ = _module(file)
            used.update((name, ()) for name in {*there, *taken, *_named(file)} if name not in own_names and name not in brought
                        and (name in arguments or _for_all(file, name)))
            waiting += [_file(_root(file), module)[0] for module in more]
    for place in sorted(used):
        if 'skip' in (text := _behind(path, [place])):
            own.append(text)
    return '\n'.join([*own, _behind(path, names)])


def discover(lane: str, root: Path = ROOT) -> list[str]:
    paths = full_pytest_references(root)
    if lane == 'backend':
        return paths
    marker = MARKERS[lane]
    selected = []
    for path in paths:
        source = (root / path).read_text(encoding='utf-8')
        if marker in source and (lane != 'anomaly' or 'skip' in source) or marker in skips(root / path):
            selected.append(path)
    return selected


def split(paths: list[str], count: int, lane: str, root: Path = ROOT) -> list[list[str]]:
    """Longest first. Equal loads go to the lower part number."""
    if count < 1:
        raise ValueError('positive part count required')
    costs = {path: seconds(path, lane, root) for path in paths}
    parts = [[] for _ in range(count)]
    loads = [0] * count
    for path in sorted(costs, key=lambda p: (-costs[p], p)):
        at = loads.index(min(loads))
        parts[at].append(path)
        loads[at] += costs[path]
    return parts


def minutes(paths: list[str], count: int, processes: int, root: Path = ROOT) -> float:
    """How long the longest of so many parts takes, by the seconds of the hosted run."""
    return max((sum(seconds(path, 'backend', root) for path in own) for part in split(paths, count, 'backend', root)
                for own in split(part, processes, 'backend', root)), default=0) / 60


def plan(paths: list[str], count: int, processes: int, root: Path = ROOT) -> bool:
    """Whether the fast lane starts this selection. The answer goes to the later steps of the job, the reason to its page."""
    needed = minutes(paths, count, processes, root)
    fits = needed <= FAST_MINUTES
    text = (f'{len(paths)} related test files, about {needed:.0f} minutes for each part.' if fits else
            f'This change selects more than the fast lane runs: {len(paths)} test files, about {needed:.0f} minutes for each '
            f'part, where {FAST_MINUTES} are possible. None of them was started here. The full regression on this exact head '
            'decides: the merge check fails until it has passed.')
    print(text)
    for name, line in (('GITHUB_OUTPUT', f'fits={str(fits).lower()}'), ('GITHUB_STEP_SUMMARY', text)):
        if os.environ.get(name):
            with open(os.environ[name], 'a', encoding='utf-8') as stream:
                print(line, file=stream)
    return fits


def run(parts: list[list[str]], outcomes: Path | None = None) -> int:
    from scripts.ci.record import names, public   # needs pytest, which a job that only plans or joins does not have
    # conftest.py releases FastAPI caches after each test. Separate logs and
    # basetemps keep concurrently running files independent.
    with tempfile.TemporaryDirectory() as folder:
        jobs = []
        for number, paths in enumerate(parts):
            if not paths:
                continue
            print(f'Process {number}: {len(paths)} files', *paths, sep='\n', flush=True)
            log = Path(folder) / f'{number}.log'
            command = [sys.executable, '-m', 'pytest', '-q', '-rfEs', '--tb=short',
                       '--durations=25', '-p', 'no:cacheprovider', '-o', 'faulthandler_timeout=3000',
                       '--basetemp', str(Path(folder) / f'tmp-{number}'), *paths]
            # For scripts/ci/outcomes.py. The fast lane joins nothing and needs only the names in it.
            record = (outcomes.resolve() if outcomes else Path(folder)) / f'{number}.xml'
            command += ['-p', 'scripts.ci.record', '--record', str(record)]
            with log.open('wb') as output:
                jobs.append((subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT), log, record))
        failed = False
        for process, log, record in jobs:
            while True:
                try:
                    status = process.wait(timeout=300)
                    break
                except subprocess.TimeoutExpired:
                    print(f'{log.name} still running', flush=True)
            print(f'::group::{log.name} (exit {status})')
            # Once more, for what did not come from pytest itself.
            print(public(log.read_text(encoding='utf-8', errors='replace'), names(record) if record.is_file() else ()))
            print('::endgroup::', flush=True)
            failed |= status != 0
        return int(failed)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('lane', choices=['backend', 'engine', 'anomaly', 'smartlabel'])
    parser.add_argument('--part', default='1/1', help='one-based index/count')
    parser.add_argument('--processes', type=int, choices=[1, 2, 3], default=1)
    parser.add_argument('--selection', type=Path, help='PR selection, one test path per line')
    parser.add_argument('--plan', action='store_true', help='only say whether the fast lane starts the selection')
    parser.add_argument('--outcomes', type=Path, help='folder for the result files')
    args = parser.parse_args()
    if args.plan and not args.selection:
        parser.error('only a selection is planned')
    index, count = map(int, args.part.split('/'))
    if not 1 <= index <= count:
        parser.error('part outside the matrix')
    paths = discover(args.lane)
    if not paths:
        parser.error(f'no files discovered for {args.lane}')
    if args.selection:
        chosen = set(args.selection.read_text(encoding='utf-8').splitlines())
        allowed = {f'{file}::{node}' for file, node in GUARD_ONLY.items() if file in paths and file not in chosen}
        if chosen.difference(paths, allowed):
            parser.error('selection contains unknown files')
        paths = sorted(chosen)
    if args.plan:
        plan(paths, count, args.processes)
        return 0
    mine = split(paths, count, args.lane)[index - 1]
    if not mine:
        if not args.selection:
            parser.error('empty release shard')
        print('No related files in this part')
        return 0
    if args.lane == 'backend':
        parts = split(mine, args.processes, args.lane)
    else:
        # No inherited weight cache, including on a reused runner.
        os.environ['TORCH_HOME'] = tempfile.mkdtemp(prefix='torch-')
        os.environ['HF_HUB_OFFLINE'] = '1'
        parts = [sorted(mine)]
    return run(parts, args.outcomes)


if __name__ == '__main__':
    sys.exit(main())
