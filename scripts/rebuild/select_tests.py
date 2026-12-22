"""Choose the backend test files for a change from what each test really executed.

  python scripts/rebuild/select_tests.py --base <commit> [--head <commit>] [--map <map.json.gz>]
  python scripts/rebuild/select_tests.py --module backend/api/v2/store.py     (as if every function in it changed)

Prints one test file per line; the summary goes to stderr. The map comes from scripts/rebuild/record_test_map.py and
is named by --map or MV_TEST_MAP. A test file is chosen when

* it changed, or it imports a changed helper of backend/tests;
* it ran a function whose own code changed (comments do not count), or a function that uses a changed constant, class,
  import or new function. A top-level statement that binds no name stands for the whole module: every test file that
  ran any of it. A changed signature or decorator also chooses the files that build the whole API description;
* a function that more than COMMON files run (start-up, every request) chooses only those that also name its module, and
  the summary counts such functions: only the whole suite covers a change there;
* it read a changed file as text (a manual page, a source file, a generated type);
* the map does not know the file, and its text names a changed module.

A test file that starts another process is not followed into it. Those files are chosen by the same rules plus the
text rule; the rest are counted in the summary. This picks the runs of a fix round. It does not replace the whole suite.
"""
from __future__ import annotations

import argparse
import ast
import gzip
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
MODULE = '<module>'
COMMON = 60  # a function that more test files run than this does not tell which of them test it
API_DESCRIPTION = re.compile(r'\.openapi\(\)|operation_catalog\(')


def git(*args: str, root: Path) -> str:
    return subprocess.run(['git', *args], cwd=root, check=True, capture_output=True, text=True, encoding='utf-8').stdout


def source(root: Path, commit: str | None, path: str) -> str:
    """The file at ``commit``, or in the working tree for None; empty when it does not exist there."""
    if commit is None:
        target = root / path
        return target.read_text(encoding='utf-8') if target.is_file() else ''
    found = subprocess.run(['git', 'show', f'{commit}:{path}'], cwd=root, capture_output=True)
    return found.stdout.decode('utf-8') if found.returncode == 0 else ''


def parts(text: str) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """Each function's own body, each function's signature with decorators, and each other top-level name (a constant,
    a class without its methods, an import). A top-level statement that binds no name is MODULE."""
    bodies: dict[str, str] = {}
    signatures: dict[str, str] = {}
    names: dict[str, str] = {}

    def add(table, name, node):
        # A second definition of one name (an overload, a platform branch) counts towards the same entry.
        table[name] = table.get(name, '') + ast.dump(node)

    class Own(ast.NodeTransformer):
        def __init__(self, prefix):
            self.prefix = prefix

        def visit_ClassDef(self, node):
            inner = Own(f'{self.prefix}{node.name}.')
            node.body = [inner.visit(child) for child in node.body]
            return node

        def function(self, node):
            name = f'{self.prefix}{node.name}'
            inner = Own(f'{name}.<locals>.')
            node.body = [inner.visit(child) for child in node.body]
            add(bodies, name, ast.Module(node.body, []))
            node.body, node.name = [], ''  # its own name would make it a user of itself
            add(signatures, name, node)
            return ast.Pass()

        visit_FunctionDef = visit_AsyncFunctionDef = function

    for node in ast.parse(text).body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue  # the module's own description
        for name in bound(node) if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else ():
            add(names, name, Own('').visit(node))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            Own('').visit(node)
    return bodies, signatures, names


def bound(node) -> list[str]:
    """The names a top-level statement gives a value to, or MODULE when it does something else."""
    if isinstance(node, ast.ClassDef):
        return [node.name]
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return [(alias.asname or alias.name).split('.')[0] for alias in node.names]
    if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        found = [part.id for target in targets for part in ast.walk(target) if isinstance(part, ast.Name)]
        if found and not any(isinstance(target, (ast.Attribute, ast.Subscript)) for target in targets):
            return found
    return [MODULE]


class Change:
    """What differs in one product module: functions by qualified name, other top-level names, and a signature."""

    def __init__(self, functions=(), names=(), signature=False):
        self.functions, self.names, self.signature = set(functions), set(names), signature

    def __eq__(self, other):
        return vars(self) == vars(other)

    def __repr__(self):
        return f'Change({sorted(self.functions)}, {sorted(self.names)}, {self.signature})'


def compare(before: str, after: str) -> Change:
    old, new = parts(before), parts(after)
    bodies, signs, names = ({name for name in a.keys() | b.keys() if a.get(name) != b.get(name)} for a, b in zip(old, new))
    # Nothing recorded a function that did not exist yet. Whoever uses its name is what can change behaviour.
    added = {name.split('.')[-1] for name in new[0].keys() - old[0].keys()}
    functions = bodies | signs | ({MODULE} & names)
    functions |= {name for name in old[0] if name.split('.')[0] in names}  # the methods of a changed class
    return Change(functions, (names - {MODULE}) | added, bool(signs))


def uses(text: str) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """What each function and each other top-level name refers to: ``name`` for its own module's names and
    ``module.name`` for a name imported from, or read through, another module."""
    modules, imported = {}, {}
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.ImportFrom):
            stem = (node.module or '').split('.')[-1]
            for alias in node.names:
                modules[alias.asname or alias.name] = alias.name
                imported[alias.asname or alias.name] = f'{stem}.{alias.name}'
        elif isinstance(node, ast.Import):
            for alias in node.names:
                modules[(alias.asname or alias.name).split('.')[0]] = alias.name.split('.')[-1]

    def references(dump):
        names = set(re.findall(r"Name\(id='(\w+)'", dump))
        through = re.findall(r"Attribute\(value=Name\(id='(\w+)'(?:, ctx=Load\(\))?\), attr='(\w+)'", dump)
        return names | {imported[name] for name in names & imported.keys()} | {
            f'{modules[owner]}.{name}' for owner, name in through if owner in modules}

    bodies, signatures, names = parts(text)
    return ({key: references(bodies[key] + signatures[key]) for key in bodies},
            {key: references(dump) for key, dump in names.items() if key != MODULE})


def users(changes: dict[str, Change], sources: dict[str, str]) -> dict[str, set[str]]:
    """Functions of the product that use a changed top-level name, directly or through another constant or class."""
    found: dict[str, set[str]] = {}
    waiting = [(path, name) for path, change in changes.items() for name in change.names]
    seen = set(waiting)
    words = {path: set(re.findall(r'\w+', text)) for path, text in sources.items()}
    index: dict[str, tuple[dict[str, set[str]], dict[str, set[str]]]] = {}
    while waiting:
        origin, name = waiting.pop()
        stem = Path(origin).parent.name if origin.endswith('/__init__.py') else Path(origin).stem
        for path, text in sources.items():
            if name not in words[path] or (path != origin and stem not in words[path]):
                continue
            if path not in index:
                index[path] = uses(text)
            functions, names = index[path]
            wanted = name if path == origin else f'{stem}.{name}'
            found.setdefault(path, set()).update(key for key, used in functions.items() if wanted in used)
            for other, used in names.items():
                if wanted in used and (path, other) not in seen:
                    seen.add((path, other))
                    waiting.append((path, other))
    return found


def text_patterns(path: str) -> list[re.Pattern[str]]:
    """How a test names the module at ``path``: dotted, as a path, or imported from its package."""
    names = list(Path(path).with_suffix('').parts)
    if names[-1] == '__init__':
        names.pop()
    dotted, package, name = '.'.join(names), '.'.join(names[:-1]), names[-1]
    return [re.compile(r'\b' + re.escape(dotted) + r'\b'), re.compile(re.escape(path)),
            re.compile(r'from\s+' + re.escape(package) + r'\s+import\s+(?:\([^)]*|[^\n]*)\b' + re.escape(name) + r'\b')]


def select(changes: dict[str, Change], texts: dict[str, str], table: dict, sources: dict[str, str],
           common: set[str] | None = None) -> dict[str, str]:
    """Chosen test file -> the reason it was chosen first. ``sources`` is the product after the change; ``common``
    receives the changed functions that too many files run to choose by."""
    common = set() if common is None else common
    chosen: dict[str, str] = {}
    known, functions, reads = table.get('tests', []), table.get('functions', {}), table.get('reads', {})
    unfollowed = {known[index] for index in table.get('children', [])} | (texts.keys() - set(known))

    def choose(files, reason):
        for file in files:
            if file in texts:
                chosen.setdefault(file, reason)

    def ran(path, names, reason):
        table_of = functions.get(path, {})
        patterns = text_patterns(path)
        for name in table_of if MODULE in names else names:
            files = [known[index] for index in table_of.get(name, [])]
            if len(files) > COMMON:  # start-up or every-request code: most of the suite runs it, whatever it tests
                common.add(f'{path}:{name}')
                files = [file for file in files if any(p.search(texts.get(file, '')) for p in patterns)]
            choose(files, reason)

    for path, change in changes.items():
        if path in texts:
            choose([path], 'changed')
        elif path.startswith('backend/tests/') and path.endswith('.py'):
            patterns = text_patterns(path)
            choose([file for file, text in texts.items() if any(p.search(text) for p in patterns)], f'uses {path}')
        choose([known[index] for index in reads.get(path, [])], f'reads {path}')
        if not product(path):
            continue
        ran(path, change.functions, f'runs {path}')
        if change.signature:
            choose([file for file, text in texts.items() if API_DESCRIPTION.search(text)], 'reads the API description')
        patterns = text_patterns(path)
        choose([file for file in sorted(unfollowed & texts.keys()) if any(p.search(texts[file]) for p in patterns)],
               f'names {path}')
    for path, names in users({path: change for path, change in changes.items() if product(path)}, sources).items():
        ran(path, names, f'runs a user of a changed name in {path}')
    return chosen


def product(path: str) -> bool:
    return path.startswith('backend/') and path.endswith('.py') and '/tests/' not in path and not path.endswith('conftest.py')


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n', 1)[0])
    parser.add_argument('--base', help='commit the change started from (the merge base with --head is used)')
    parser.add_argument('--head', help='commit to check; the working tree when absent')
    parser.add_argument('--module', action='append', default=[], help='treat this whole module as changed')
    parser.add_argument('--map', type=Path, default=os.environ.get('MV_TEST_MAP'))
    parser.add_argument('--reasons', action='store_true', help='print why each file was chosen')
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args(argv)
    if not args.base and not args.module:
        parser.error('give --base or --module')
    root, table = args.root, {}
    if args.map:
        with gzip.open(args.map, 'rt', encoding='utf-8') as handle:
            table = json.load(handle)
    else:
        print('# no map (--map or MV_TEST_MAP): only changed tests and tests that name a changed module', file=sys.stderr)
    changes = {path: Change({MODULE}, signature=True) for path in args.module}
    if args.base:
        base = git('merge-base', args.base, args.head or 'HEAD', root=root).strip()
        listed = git('diff', '--name-only', '--no-renames', base, *([args.head] if args.head else []), root=root).splitlines()
        if not args.head:
            listed += git('ls-files', '--others', '--exclude-standard', root=root).splitlines()
        for path in filter(None, listed):
            changes[path] = (compare(source(root, base, path), source(root, args.head, path)) if product(path)
                             else Change())
    listing = (git('ls-tree', '-r', '--name-only', args.head, 'backend', root=root).splitlines() if args.head
               else [path.relative_to(root).as_posix() for path in (root / 'backend').rglob('*.py')])
    texts = read_all(root, args.head, listed_tests(listing))
    needed = any(change.names for change in changes.values())
    common: set[str] = set()
    chosen = select(changes, texts, table, read_all(root, args.head, filter(product, listing)) if needed else {}, common)
    seconds = dict(zip(table.get('tests', []), table.get('seconds', [])))
    left = [table['tests'][index] for index in table.get('children', []) if table['tests'][index] not in chosen]
    print(f'# {len(chosen)} of {len(texts)} test files, {sum(seconds.get(file, 0) for file in chosen):.0f} s of test time '
          f'in the recorded run ({sum(file not in seconds for file in chosen)} not in it); {len(left)} files that start '
          f'another process were not chosen', file=sys.stderr)
    if common:
        print(f'# {len(common)} changed functions run in more than {COMMON} test files (e.g. {min(common)}): for them only '
              f'files that name the module were chosen; the whole suite is the check', file=sys.stderr)
    for file in sorted(chosen):
        print(f'{file}\t{chosen[file]}' if args.reasons else file)
    return 0


def read_all(root: Path, commit: str | None, paths) -> dict[str, str]:
    """Many files at once: one git process for a commit instead of one per file."""
    paths = sorted(paths)
    if commit is None:
        return {path: (root / path).read_text(encoding='utf-8') for path in paths}
    asked = ''.join(f'{commit}:{path}\n' for path in paths).encode()
    stream = io.BytesIO(subprocess.run(['git', 'cat-file', '--batch'], cwd=root, input=asked, check=True, capture_output=True).stdout)
    found = {}
    for path in paths:
        size = int(stream.readline().split()[2])
        found[path] = stream.read(size).decode('utf-8')
        stream.read(1)
    return found


def listed_tests(paths) -> list[str]:
    return sorted(path for path in paths if re.fullmatch(r'backend/tests/test_[^/]+\.py', path))


if __name__ == '__main__':
    sys.exit(main())
