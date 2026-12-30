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
# Asked for on a machine with a GPU only.
ELSEWHERE = {'test_getitune_cuda.py': 'engine'}


@lru_cache(maxsize=None)
def _module(path: Path):
    """``({name: its source}, {imported name: (test module, name in it or None)}, its tree)`` of a test file. An import inside a
    function counts as well."""
    text = path.read_text(encoding='utf-8')
    tree, lines = ast.parse(text), text.splitlines()
    own, brought = {}, {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = [node.name]
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            names = [part.id for part in ast.walk(node) if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store)]
        else:
            continue
        first = min([node.lineno, *(mark.lineno for mark in getattr(node, 'decorator_list', ()))])
        own.update(dict.fromkeys(names, (node, '\n'.join(lines[first - 1:node.end_lineno]))))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == 'backend.tests':
            brought.update({name.asname or name.name: (name.name, None) for name in node.names})
        elif isinstance(node, ast.ImportFrom) and (node.module or '').startswith('backend.tests.'):
            brought.update({name.asname or name.name: (node.module.removeprefix('backend.tests.'), name.name) for name in node.names})
    return own, brought, tree


def _mentioned(node, brought):
    for part in ast.walk(node):
        if isinstance(part, ast.Name):
            yield part.id, None
        elif isinstance(part, ast.Attribute) and isinstance(part.value, ast.Name) and brought.get(part.value.id, ('', ''))[1] is None:
            yield part.value.id, part.attr


def _behind(path: Path, names) -> str:
    """The source of these names, and of every name of the test modules that they rest on."""
    found, waiting, texts = set(), [(path, *name) for name in names], []
    while waiting:
        where, name, attribute = waiting.pop()
        if (where, name, attribute) in found or not where.is_file():
            continue
        found.add((where, name, attribute))
        own, brought, _ = _module(where)
        if name in brought:
            module, original = brought[name]
            if original or attribute:
                waiting.append((where.parent / (module.replace('.', '/') + '.py'), original or attribute, None))
        elif name in own and attribute is None:
            node, text = own[name]
            texts.append(text)
            waiting += [(where, *other) for other in _mentioned(node, brought)]
    return '\n'.join(texts)


def skips(path: Path) -> str:
    """What decides whether cases of this file are skipped: the conditions of its marks and the functions that skip, with
    everything they take from other test modules."""
    _, brought, tree = _module(path)
    names, own = [], []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'skipif':
            names += _mentioned(node, brought)
            own.append(ast.unparse(node))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                isinstance(part, ast.Call) and isinstance(part.func, ast.Attribute) and part.func.attr == 'skip' for part in ast.walk(node)):
            names += _mentioned(node, brought)
            own.append(ast.unparse(node))
    # A mark or a fixture that was made in another test module skips here too.
    for name in brought:
        if 'skip' in (text := _behind(path, [(name, None)])):
            own.append(text)
    return '\n'.join([*own, _behind(path, names)])


def discover(lane: str, root: Path = ROOT) -> list[str]:
    paths = full_pytest_references(root)
    if lane == 'backend':
        return paths
    marker = MARKERS[lane]
    selected = []
    for path in paths:
        if ELSEWHERE.get(Path(path).name) == lane:
            continue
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


def run(parts: list[list[str]]) -> int:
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
            with log.open('wb') as output:
                jobs.append((subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT), log))
        failed = False
        for process, log in jobs:
            while True:
                try:
                    status = process.wait(timeout=300)
                    break
                except subprocess.TimeoutExpired:
                    print(f'{log.name} still running', flush=True)
            print(f'::group::{log.name} (exit {status})')
            print(log.read_text(encoding='utf-8', errors='replace'))
            print('::endgroup::', flush=True)
            failed |= status != 0
        return int(failed)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('lane', choices=['backend', 'engine', 'anomaly', 'smartlabel'])
    parser.add_argument('--part', default='1/1', help='one-based index/count')
    parser.add_argument('--processes', type=int, choices=[1, 2, 3], default=1)
    parser.add_argument('--selection', type=Path, help='PR selection, one test path per line')
    args = parser.parse_args()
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
    return run(parts)


if __name__ == '__main__':
    sys.exit(main())
