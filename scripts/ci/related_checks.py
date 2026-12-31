"""Select product checks for a change and verify the full run for the exact PR head.

The product workflow compares the complete PR with its merge base, including
changes from earlier cancelled runs. The manual desktop job retains its
explicit pytest references and optional last-green comparison.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LEGACY_WORKFLOW = '.github/workflows/legacy-ci.yml'
FAST_WORKFLOW = 'ci-fast.yml'
FAST_STEP = 'Related backend tests and source guards'   # skipped when the selection is too long for that lane
CPU_STEP = 'CPU contract and recovery regressions'
DIAGNOSTIC_STEP = 'Isolated flow outcome diagnostic controls'
STARTUP_STEP = 'Owned startup identity controls'
REFERENCE = re.compile(r'(?:backend/tests|scripts/tests)/[A-Za-z0-9_./-]+\.py(?:::[A-Za-z0-9_\[\]-]+)*')
# Checks of the CI definitions themselves; cheap, and they guard every lane, so the fast lane always runs them.
ALWAYS_PYTEST = (
    'backend/tests/test_source_ci_model_lanes.py',
    'backend/tests/test_service_s6_07.py',
    'backend/tests/test_service_s6_05.py',
    'backend/tests/test_service_ci_dependencies.py',
    'backend/tests/test_repository_checks.py',
    'backend/tests/test_studio_cli_workflow.py',
    'backend/tests/test_project_documents_2026_12_29.py',
    'backend/tests/test_install_guards.py',
    'backend/tests/test_no_training_fetches_a_file.py',
    'backend/tests/test_v2_hardening_contract.py',
    'backend/tests/test_web_api_generator.py',
)


def _git(*args: str, root: Path = ROOT) -> str:
    return subprocess.run(['git', *args], cwd=root, check=True, capture_output=True, text=True, encoding='utf-8').stdout


def legacy_pytest_references(root: Path = ROOT) -> list[str]:
    """Every recognized pytest step's references, in full workflow order."""
    import yaml
    workflow = yaml.safe_load((root / LEGACY_WORKFLOW).read_text(encoding='utf-8'))
    steps = [step for step in workflow['jobs']['source']['steps'] if step.get('name') in (STARTUP_STEP, CPU_STEP, DIAGNOSTIC_STEP)]
    references: list[str] = []
    for step in steps:
        for reference in REFERENCE.findall(step['run']):
            if reference not in references:
                references.append(reference)
    return references


# This file also runs over half an hour of journeys. When only the source
# guard is needed, name it explicitly. A related change selects the whole file.
GUARD_ONLY = {
    'backend/tests/test_one_verdict_at_every_exit.py': 'test_every_way_out_has_a_row',
}

HISTORY_PAGE, HISTORY_PAGES = 50, 10   # what the gate reads of the full regressions on one commit
PAGE_GROUPS = ('e2e', 'e2e-team', 'e2e-http', 'e2e-assistant')


def _files(root: Path, directory: str, suffix: str, prefix: str = '') -> list[str]:
    found = []
    for base, dirs, names in os.walk(root / directory):
        dirs[:] = [d for d in dirs if not d.startswith('private-')]
        found.extend((Path(base) / name).relative_to(root).as_posix() for name in names
                     if name.startswith(prefix) and name.endswith(suffix))
    return sorted(found)


def _pytest_files(root: Path, directory: str) -> list[str]:
    """Every file that pytest collects by itself: ``test_*.py`` and ``*_test.py``."""
    return sorted({*_files(root, directory, '.py', 'test_'), *_files(root, directory, '_test.py')})


def full_pytest_references(root: Path = ROOT) -> list[str]:
    return _pytest_files(root, 'backend/tests')


def public_specs(root: Path = ROOT, *, legacy=False) -> list[str]:
    if legacy:
        return _files(root, 'scripts/e2e', '.spec.ts')
    return [path for group in PAGE_GROUPS for path in _files(root, 'web/' + group, '.spec.ts')]


def _module_patterns(path: str) -> list[re.Pattern[str]]:
    """How a test file can read the changed backend module at `path`."""
    parts = Path(path).with_suffix('').parts
    if parts[-1] == '__init__':
        parts = parts[:-1]
    dotted, package, name = '.'.join(parts), '.'.join(parts[:-1]), parts[-1]
    patterns = [re.compile(r'\b' + re.escape(dotted) + r'\b'), re.compile(re.escape(path))]
    if package:
        patterns.append(re.compile(r'from\s+' + re.escape(package) + r'\s+import\s+(?:\([^)]*|[^\n]*)\b' + re.escape(name) + r'\b'))
    return patterns


def _taken(file: str, root: Path) -> set[str]:
    """The files of the test package that this one reads when it is loaded, those that load with every file of a folder
    (``conftest.py``, ``__init__.py``) included. A module that is named in a text (``pytest_plugins``) counts as well."""
    names = set()
    for node in ast.walk(ast.parse((root / file).read_text(encoding='utf-8'))):
        if isinstance(node, ast.Import):
            names.update(name.name for name in node.names)
        elif isinstance(node, ast.ImportFrom):
            folder = Path(file).parts[:-node.level] if node.level else ()
            package = '.'.join([*folder, *([node.module] if node.module else [])])
            names.update([package, *(f'{package}.{name.name}' for name in node.names)])
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith('backend.tests.'):
            names.add(node.value)
    paths = [Path(*name.split('.')) for name in names if name.startswith('backend.') and re.fullmatch(r'[\w.]+', name)]
    found = {path for name in paths if name.parts[1] in ('tests', 'conftest') for path in (name.with_suffix('.py'), name / '__init__.py')}
    found |= {folder / own for path in (Path(file), *found) for folder in path.parents for own in ('conftest.py', '__init__.py')}
    return {path.as_posix() for path in found if (root / path).is_file()} - {file}


def _consumers(changed: set[str], files: set[str], root: Path) -> dict[str, set[str]]:
    """``{changed file of the test package: the test files that load it, by however many steps}``."""
    loaded, users = {}, {path: set() for path in changed}
    for file in files:
        seen, waiting = set(), [file]
        while waiting:
            if (path := waiting.pop()) not in seen:
                seen.add(path)
                if path not in loaded:
                    loaded[path] = _taken(path, root)
                waiting += loaded[path]
        for path in seen & changed:
            users[path].add(file)
    return users


# A change below these that no test is found for selects every test. The other folders have checks of their own.
PLACED = ('backend/', 'scripts/', 'deploy/', 'build/')


def select_pytest(changed: list[str], root: Path = ROOT, extra: list[str] = (), *, legacy=False) -> list[str]:
    references = legacy_pytest_references(root) if legacy else full_pytest_references(root)
    files = {reference.split('::', 1)[0] for reference in references}
    unknown = [value for value in extra if value not in references and value not in files]
    if unknown:
        raise SystemExit(f'Not in the full CPU lane, so not selectable here: {" ".join(unknown)}')
    changed_set = set(changed)
    modules = [path for path in changed if path.startswith(('backend/', 'scripts/')) and path.endswith('.py')]
    patterns = {path: _module_patterns(path) for path in modules}
    package = {path for path in changed if path.endswith('.py') and (path.startswith('backend/tests/') or path == 'backend/conftest.py')}
    users = _consumers(package, files, root) if package and not legacy else {}
    placed, chosen = set(), []
    for reference in references:
        file = reference.split('::', 1)[0]
        source = (root / file).read_text(encoding='utf-8')
        # Source guards can cover a whole directory without importing the changed module.
        guard = not legacy and ('ast.parse(' in source or 'ast.walk(' in source)
        own = {Path(file).name.removeprefix('test_'), Path(file).stem.removesuffix('_test') + '.py'}
        related = {path for path in changed_set if path == file or Path(path).name in own or file in users.get(path, ())
                   or '/' in path and path in source or any(pattern.search(source) for pattern in patterns.get(path, ()))}
        placed |= related
        if related or file in ALWAYS_PYTEST or reference in extra or file in extra:
            chosen.append(reference)
        elif guard:
            chosen.append(f'{file}::{GUARD_ONLY[file]}' if file in GUARD_ONLY else file)
    # Of a test file that was deleted there is nothing left to run.
    lost = [path for path in sorted(changed_set - placed) if path.startswith(PLACED) and not path.endswith('.md')
            and ((root / path).exists() or not re.fullmatch(r'backend/tests/(.*/)?(test_[^/]*|[^/]*_test)\.py', path))]
    if lost and not legacy:
        print(f'# every test, because none is found for {", ".join(lost[:5])}', file=sys.stderr)
        return references
    return chosen


def select_line(changed: list[str], root: Path = ROOT) -> list[str]:
    """The Linux runner puts gateway, collector, python and tests on PYTHONPATH."""
    files = _pytest_files(root, 'integrations/tests')
    # A shared dependency, service template or gateway interface can affect all protocols.
    if any(path.startswith('integrations/') and path not in files for path in changed):
        return files
    patterns = [pattern for path in changed if path.startswith('backend/') and path.endswith('.py')
                for pattern in _module_patterns(path)]
    selected = []
    for file in files:
        source = (root / file).read_text(encoding='utf-8')
        if file in changed or any(pattern.search(source) for pattern in patterns):
            selected.append(file)
    return selected


def select_specs(changed: list[str], root: Path = ROOT, extra: list[str] = (), *, legacy=False) -> list[str]:
    known = set(public_specs(root, legacy=legacy))
    unknown = [value for value in extra if value not in known]
    if unknown:
        raise SystemExit(f'Unknown browser spec: {" ".join(unknown)}')
    selected = known.intersection(changed).union(extra)
    if not legacy:
        stems = {Path(path).stem for path in changed if path.startswith('web/src/')}
        for path in known:
            group = path.split('/')[1]
            if Path(path).name.removesuffix('.spec.ts') in stems:
                selected.add(path)
            if any(change.startswith(f'web/{group}/') and not change.endswith('.spec.ts')
                   or change == f"web/playwright{group[3:].replace('-', '.')}.config.ts"
                   or group == 'e2e-team' and change == 'web/scripts/team-e2e.sh' for change in changed):
                selected.add(path)
    return sorted(selected)


def shard(values: list[str], index: int, count: int) -> list[str]:
    """Split by test file, keeping a file's references together, balancing by file size."""
    if not 1 <= index <= count:
        raise SystemExit(f'Shard {index}/{count} is out of range')
    groups: dict[str, list[str]] = {}
    for value in values:
        groups.setdefault(value.split('::', 1)[0], []).append(value)
    loads = [0] * count
    owner: dict[str, int] = {}
    for file in sorted(groups, key=lambda name: (-((ROOT / name).stat().st_size if (ROOT / name).is_file() else 0), name)):
        target = loads.index(min(loads))
        owner[file] = target
        loads[target] += (ROOT / file).stat().st_size if (ROOT / file).is_file() else 1
    return [value for value in values if owner[value.split('::', 1)[0]] == index - 1]


def passed_fast_heads(repo: str, branch: str) -> list[str] | None:
    """Head commits of this branch's fast runs that passed, newest first (None when the API cannot be read).

    A cancelled, failed or still running fast run is not listed, so the changes it would have checked stay in the
    next run's range. Neither is one that did not start its tests because they were too many. The merge gate is a separate
    workflow, so it never holds a passing fast run back."""
    def ask(path, query):
        raw = subprocess.run(['gh', 'api', f'repos/{repo}/actions/{path}', '-q', query],
                             check=True, capture_output=True, text=True, encoding='utf-8').stdout
        return json.loads(raw or '[]')
    try:
        return [sha for run, sha in ask(f'workflows/{FAST_WORKFLOW}/runs?branch={branch}&status=success&per_page=10',
                                        '[.workflow_runs[]|[.id,.head_sha]]')
                if set(ask(f'runs/{run}/jobs?per_page=100', f'[.jobs[].steps[]|select(.name=="{FAST_STEP}").conclusion]')) == {'success'}]
    except (OSError, subprocess.CalledProcessError):
        return None


def last_green_fast_head(repo: str, branch: str, head: str, root: Path = ROOT, passed=passed_fast_heads) -> str | None:
    """Newest commit of this branch, strictly before head and an ancestor of it, whose fast run passed."""
    shas = passed(repo, branch)
    if not shas:
        return None
    head_sha = _git('rev-parse', head, root=root).strip()
    for sha in shas:
        if sha == head_sha:
            continue
        if subprocess.run(['git', 'merge-base', '--is-ancestor', sha, head_sha], cwd=root, capture_output=True).returncode == 0:
            return sha
    return None


def changed_files(base: str, head: str, root: Path = ROOT) -> list[str]:
    paths = _git('diff', '--no-renames', '--name-only', '-z', f'{base}...{head}', root=root)
    return [path for path in paths.split('\0') if path]


class HistoryTooLong(Exception):
    """The newest start on this commit is not known."""


def gate_decision(runs: list[dict], sha: str) -> tuple[bool, str]:
    """The full regression on exactly `sha` that was started last decides, in whatever state it is. Only its success passes.

    An older success does not count beside a newer run that still runs, failed or was cancelled. A run that was started
    again counts from that start. GitHub lists the newest run first, which decides between two of the same second."""
    exact = [run for run in runs if run.get('head_sha') == sha]
    if not exact:
        return False, (f'Refused: the full regression has not run on {sha}. Before merging, run it on this exact head: '
                       f'gh workflow run ci.yml --ref <this branch>; then re-run this check.')
    last = max(exact, key=lambda run: run.get('run_started_at') or run.get('created_at') or '')
    since = (f'started {last["run_started_at"]}' if last.get('run_started_at') else
             f'created {last["created_at"]}' if last.get('created_at') else 'at an unknown time')
    named = (f'run {last.get("id", "without a number")}, attempt {last.get("run_attempt", 1)}, {since}, is the newest full regression on {sha}')
    page = last.get('html_url', '')
    if last.get('status') != 'completed':
        return False, f'Waiting: {named}, and it is not finished ({last.get("status")}). Re-run this check when it is. {page}'
    if last.get('conclusion') == 'success':
        return True, f'Passed: {named}, and it succeeded. {page}'
    if last.get('conclusion') == 'cancelled':
        return False, f'Refused: {named}, and it was cancelled, which proves nothing. An older success does not count. Start a new full run. {page}'
    return False, f'Refused: {named}, and it ended with {last.get("conclusion")}. {page}'


def full_regression_runs(repo: str, sha: str) -> list[dict]:
    """Every run on this commit. A run that was started again keeps its place, so the newest start can be on the last page."""
    runs = []
    for page in range(1, HISTORY_PAGES + 1):
        more = f'&page={page}' if page > 1 else ''
        raw = subprocess.run(['gh', 'api', f'repos/{repo}/actions/workflows/ci.yml/runs?head_sha={sha}&per_page={HISTORY_PAGE}{more}',
                              '-q', '.workflow_runs'], check=True, capture_output=True, text=True, encoding='utf-8').stdout
        rows = json.loads(raw or '[]')
        runs += rows
        if len(rows) < HISTORY_PAGE:
            return runs
    raise HistoryTooLong(f'Refused: {sha} has {len(runs)} full regressions or more, and this check reads no further '
                         f'(HISTORY_PAGES in scripts/ci/related_checks.py). The one that started last can be behind them. Make a new commit.')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n', 1)[0])
    commands = parser.add_subparsers(dest='command', required=True)
    select = commands.add_parser('select')
    select.add_argument('--legacy', action='store_true')
    select.add_argument('--group', choices=PAGE_GROUPS)
    select.add_argument('--kind', choices=('pytest', 'specs', 'line'), required=True)
    select.add_argument('--base', default='')
    select.add_argument('--head', default='HEAD')
    select.add_argument('--base-branch', default='main')
    select.add_argument('--repo', default='')
    select.add_argument('--branch', default='')
    select.add_argument('--shard', default='1/1')
    select.add_argument('--extra', default='')
    gate = commands.add_parser('full-regression')
    gate.add_argument('--repo', required=True)
    gate.add_argument('--sha', required=True)
    args = parser.parse_args(argv)
    if args.command == 'full-regression':
        try:
            passed, message = gate_decision(full_regression_runs(args.repo, args.sha), args.sha)
        except HistoryTooLong as wrong:
            passed, message = False, str(wrong)
        print(message)
        return 0 if passed else 1
    base = args.base
    if not base and args.repo and args.branch:
        base = last_green_fast_head(args.repo, args.branch, args.head) or ''
    if not base:
        base = _git('merge-base', f'origin/{args.base_branch}', args.head).strip()
    changed = changed_files(base, args.head)
    extra = args.extra.split()
    if args.kind == 'specs':
        values = select_specs(changed, extra=extra, legacy=args.legacy)
        if args.group:
            values = [value for value in values if value.startswith(f"web/{args.group}/")]
    else:
        if args.kind == 'line':
            values = select_line(changed)
        else:
            values = select_pytest(changed, extra=extra, legacy=args.legacy)
        index, count = (int(part) for part in args.shard.split('/'))
        values = shard(values, index, count)
    print(f'# {args.kind} related to {len(changed)} changed files since {base[:12]}: {len(values)} selected', file=sys.stderr)
    for value in values:
        if '\n' in value or '\r' in value:
            parser.error('test filenames must fit on one line')
        print(value)
    return 0


if __name__ == '__main__':
    sys.exit(main())
