"""What every lane of the full regression did with each test, joined: the proof that a test runs somewhere.

Each lane of ``.github/workflows/ci.yml`` leaves its results as JUnit XML. A test counts as run when it passed, failed or
failed as expected in at least one lane. A test that every lane skipped is told, unless ``skipped-everywhere.txt`` names it
with the reason. That list is told as well where it is no longer true: a test that ran, or that no lane collected.

python -m scripts.ci.outcomes FOLDER    (one folder for each lane, named outcomes-<lane>, as the artifacts of a run)
"""
from __future__ import annotations

from collections import Counter
import os
from pathlib import Path
import sys
import xml.etree.ElementTree as ElementTree

from scripts.ci.related_checks import ROOT, _pytest_files

LIST = Path(__file__).with_name('skipped-everywhere.txt')
# {lane: (its parts, the result files of one part)}
LANES = {'backend': (8, 3), 'engine': (3, 1), 'anomaly': (1, 1), 'smartlabel': (1, 1), 'integrations': (1, 1), 'line-pc-windows': (1, 2)}


def expected() -> dict[str, int]:
    """``{name of the artifact: how many files it holds}``."""
    return {f'outcomes-{lane}' + (f'-{part}' if parts > 1 else ''): files
            for lane, (parts, files) in LANES.items() for part in range(1, parts + 1)}


def known(path: Path = LIST) -> dict[str, str]:
    """``{test: why no lane runs it}``. A line in brackets gives the reason of the tests below it."""
    found, reason = {}, None
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.startswith('[') and line.endswith(']'):
            reason = line[1:-1].strip()
        elif line and not line.startswith('#'):
            if not reason or line in found:
                raise ValueError(f'{path.name}: {line} has no reason, or stands there twice')
            found[line] = reason
    return found


def _identity(case, root: Path) -> str:
    """``file::Class::test[parameters]``, or the file alone when the whole file was skipped."""
    words, name = [word for word in case.get('classname', '').split('.') if word], case.get('name', '')
    for end in range(len(words), 0, -1):
        file = Path(*words[:end - 1], words[end - 1] + '.py')
        if (root / file).is_file():
            return '::'.join([file.as_posix(), *words[end:], name])
    whole = '/'.join([*words, *name.split('.')]) + '.py'
    if (root / whole).is_file():
        return whole
    raise ValueError(f'no test file for {case.get("classname")} {name}')


def _state(case) -> tuple[str, str]:
    if case.find('failure') is not None or case.find('error') is not None:
        return 'failed', ''
    if (skipped := case.find('skipped')) is None:
        return 'passed', ''
    why = skipped.get('message') or ''
    # An expected failure that is marked run=False was never started.
    if skipped.get('type') == 'pytest.xfail' and not why.startswith('[NOTRUN]'):
        return 'expected failure', why
    return 'skipped', why


def read(paths, root: Path = ROOT) -> dict[str, list[tuple[str, str]]]:
    """``{test: [(what happened, why)]}`` of these result files."""
    found = {}
    for path in paths:
        for case in ElementTree.parse(path).iter('testcase'):
            found.setdefault(_identity(case, root), []).append(_state(case))
    return found


def join(lanes, listed) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """``([(test that no lane ran, why)], [(entry of the list that is not true, why)])``."""
    states = {}
    for outcome in lanes:
        for test, seen in outcome.items():
            states.setdefault(test, []).extend(seen)
    # A file that one lane skips as a whole and another opens is judged by its tests.
    opened = {test.split('::', 1)[0] for test in states if '::' in test}
    closed = {test: ' / '.join(sorted({why for _, why in seen if why})) for test, seen in states.items()
              if test not in opened and all(state == 'skipped' for state, _ in seen)}
    stale = [(test, 'a lane runs it' if test in states else 'no lane collected it') for test in listed if test not in closed]
    return sorted((test, why) for test, why in closed.items() if test not in listed), sorted(stale)


def report(folder: Path, root: Path = ROOT, listed=None) -> tuple[list[str], bool]:
    """``(the lines to print, whether every test is accounted for)``."""
    listed = known() if listed is None else listed
    lines, missing, lanes = [], [], {}
    for name, files in expected().items():
        paths = sorted((folder / name).glob('*.xml'))
        if len(paths) != files:
            missing.append(f'{name}: {len(paths)} of {files} result files')
        lanes[name] = read(paths, root)
        count = Counter(state for seen in lanes[name].values() for state, _ in seen)
        lines.append(f'{name}: ' + (', '.join(f'{number} {state}' for state, number in sorted(count.items())) or 'nothing'))
    files = {test.split('::', 1)[0] for lane in lanes.values() for test in lane}
    empty = [path for path in (*_pytest_files(root, 'backend/tests'), *_pytest_files(root, 'integrations/tests')) if path not in files]
    closed, stale = join(lanes.values(), listed)
    lines.append(f'{len({test for lane in lanes.values() for test in lane})} tests, {len(listed)} on the list of what no lane runs')
    for title, rows in (
            ('Results are missing, so the answers below can be wrong. Repair the lane first', missing),
            ('No lane collected anything from these files', empty),
            ('Skipped in every lane. Let a lane run it, or name it with its reason in scripts/ci/skipped-everywhere.txt',
             [f'{test}    ({why})' for test, why in closed]),
            ('These lines of scripts/ci/skipped-everywhere.txt are not true. Take them out', [f'{test}    ({why})' for test, why in stale])):
        if rows:
            lines += ['', f'{title}: {len(rows)}', *rows]
    good = not (missing or empty or closed or stale)
    return [*lines, '', 'Every test ran in at least one lane or is on the list.' if good else 'NOT every test is accounted for.'], good


def main(argv=None) -> int:
    folder, = sys.argv[1:] if argv is None else argv
    lines, good = report(Path(folder))
    print(*lines, sep='\n')
    if summary := os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(summary, 'a', encoding='utf-8') as stream:
            print('```', *lines, '```', sep='\n', file=stream)
    return 0 if good else 1


if __name__ == '__main__':
    sys.exit(main())
