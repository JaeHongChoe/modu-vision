"""What every lane of the full regression did with each test, joined: the proof that a test runs somewhere.

Each lane of ``.github/workflows/ci.yml`` leaves a record (``record.py``). The claim is about the body of each test, with its
parameters: it ran when a lane entered it and it passed, failed or failed as expected. Whatever does not show that counts as
not run: a skip, an expected or a real failure before the body, a test that was collected and then deselected.
A test that no lane ran is told, unless ``skipped-everywhere.txt`` names it with the words of the skip that really happens.
That list is told as well where it is not true: a test that ran, that no lane collected, or that is skipped for another reason.

Every result file has to be there, hold tests, and come from one and the same attempt of the run.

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
RAN = {'passed', 'failed', 'expected failure'}   # and its body was entered
LANES = {'backend': (8, 3), 'engine': (3, 1), 'anomaly': (1, 1), 'smartlabel': (1, 1), 'integrations': (1, 1), 'line-pc-windows': (1, 2)}


def expected() -> dict[str, int]:
    """``{name of the artifact: how many files it holds}``."""
    return {f'outcomes-{lane}' + (f'-{part}' if parts > 1 else ''): files
            for lane, (parts, files) in LANES.items() for part in range(1, parts + 1)}


def known(path: Path = LIST) -> dict[str, frozenset[str]]:
    """``{test: the reasons of its skips}``. A line in brackets holds one reason. The lines of brackets that stand together
    give all the reasons of the tests below them."""
    found, reasons, open_ = {}, frozenset(), False
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.startswith('[') and line.endswith(']'):
            reasons, open_ = (reasons if open_ else frozenset()) | {line[1:-1].strip()} - {''}, True
        elif line and not line.startswith('#'):
            if not reasons or line in found:
                raise ValueError(f'{path.name}: {line} has no reason, or stands there twice')
            found[line], open_ = reasons, False
    return found


def _reasons(said) -> frozenset[str]:
    """One sentence is one reason. A caller that writes a text puts " / " between two."""
    return frozenset(said.split(' / ') if isinstance(said, str) else said)


def _told(reasons) -> str:
    """Every reason in brackets of its own, as the list holds them."""
    return ' '.join(f'[{reason}]' for reason in sorted(reasons))


def _rows(path):
    """The tests of a record. Any other file holds none."""
    tree = ElementTree.parse(path).getroot()
    return tree.findall('test') if tree.tag == 'outcomes' else []


def _attempt(path) -> int:
    return int(ElementTree.parse(path).getroot().get('attempt', 0))


def read(paths, root: Path = ROOT) -> dict[str, list[tuple[str, str]]]:
    """``{test: [(what happened, why)]}`` of these records. ``not entered``: something came out, and not of its body."""
    found = {}
    for path in paths:
        for row in _rows(path):
            if not (root / row.get('name').split('::', 1)[0]).is_file():
                raise ValueError(f'{path.parent.name}: {row.get("name")} is not in this tree')
            if outcome := row.get('outcome'):
                if outcome in ('skipped', 'doubled') or row.get('entered') == 'yes':
                    state = outcome, row.get('why', '')
                elif row.get('entered') == 'unknown':
                    state = 'not provable', 'its own function cannot be identified'
                else:
                    state = 'not entered', f'{outcome} before its body'
                found.setdefault(row.get('name'), []).append(state)
    return found


def collected(paths) -> set[str]:
    """Every test that was there before any was deselected."""
    return {row.get('name') for path in paths for row in _rows(path)}


def ambiguous(found) -> dict[str, str]:
    """``{name: which lane means what}`` of the names that stand for two lists of parameter ids. ``found`` is ``{lane: its files}``.

    pytest joins the ids with a hyphen: ``a-b, c`` in one lane and ``a, b-c`` in another are two tests with one name."""
    meant = {}
    for lane, paths in found.items():
        for path in paths:
            for row in _rows(path):
                if ids := row.get('ids'):
                    meant.setdefault(row.get('name'), {}).setdefault(ids, set()).add(lane)
    return {name: '; '.join(f'{ids} in {", ".join(sorted(lanes))}' for ids, lanes in sorted(lists.items()))
            for name, lists in meant.items() if len(lists) > 1}


def join(lanes, listed, every=()) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """``([(test that no lane ran, why)], [(entry of the list that is not true, why)])``."""
    states = {test: [] for test in every}
    for outcome in lanes:
        for test, seen in outcome.items():
            states.setdefault(test, []).extend(seen)
    # A file that one lane skips as a whole and another opens is judged by its tests.
    opened = {test.split('::', 1)[0] for test in states if '::' in test}
    closed = {test: frozenset(why or 'no reason given' for _, why in seen) or frozenset(['collected, and then deselected or never started'])
              for test, seen in states.items() if test not in opened and not any(state in RAN for state, _ in seen)}
    stale = [(test, f'it says {_told(_reasons(said))}, and what happens is {_told(closed[test])}' if test in closed else
              'a lane runs it' if test in states else 'no lane collected it')
             for test, said in listed.items() if closed.get(test) != _reasons(said)]
    return sorted((test, _told(why)) for test, why in closed.items() if test not in listed), sorted(stale)


def report(folder: Path, root: Path = ROOT, listed=None) -> tuple[list[str], bool]:
    """``(the lines to print, whether every test is accounted for)``."""
    listed = known() if listed is None else listed
    lines, missing, lanes, every = [], [], {}, set()
    found = {name: sorted((folder / name).glob('*.xml')) for name in expected()}
    # One attempt of the run: that of this job, or the newest one that left a record.
    attempts = {path: _attempt(path) for paths in found.values() for path in paths}
    newest = max([int(os.environ.get('GITHUB_RUN_ATTEMPT') or 0), *attempts.values()])
    for name, files in expected().items():
        paths = found[name]
        if len(paths) != files:
            missing.append(f'{name}: {len(paths)} of {files} result files')
        missing += [f'{name}: {path.name} holds no result of a test' for path in paths if not read([path], root)]
        missing += [f'{name}: {path.name} is of attempt {attempts[path]}, and the newest is {newest}. Run all jobs again'
                    for path in paths if attempts[path] < newest]
        lanes[name], every = read(paths, root), every | collected(paths)
        count = Counter(state for seen in lanes[name].values() for state, _ in seen)
        lines.append(f'{name}: ' + (', '.join(f'{number} {state}' for state, number in sorted(count.items())) or 'nothing'))
    files = {test.split('::', 1)[0] for test in every}
    empty = [path for path in (*_pytest_files(root, 'backend/tests'), *_pytest_files(root, 'integrations/tests')) if path not in files]
    mixed = ambiguous(found)
    for lane in lanes.values():   # no guess which one was meant: neither is proven
        lane.update({test: [('ambiguous', 'one name for two lists of parameter ids')] for test in lane.keys() & mixed.keys()})
    closed, stale = join(lanes.values(), listed, every)
    doubled = sorted({f'{test}    ({why})' for lane in lanes.values() for test, seen in lane.items() for state, why in seen if state == 'doubled'})
    lines.append(f'{len(every)} tests, {len(listed)} on the list of what no lane runs')
    for title, rows in (
            ('Results are missing, so the answers below can be wrong. Repair the lane first', missing),
            ('Two collected tests have one name, so neither is proven. Give their parameters ids that differ', doubled),
            ('One name stands for different parameters in two lanes, so no lane proves either. Give the parameters ids that differ',
             [f'{test}    ({why})' for test, why in sorted(mixed.items())]),
            ('No lane collected anything from these files', empty),
            ('Not run in any lane. Let a lane run it, or name it with the words of its skip in scripts/ci/skipped-everywhere.txt',
             [f'{test}    {why}' for test, why in closed]),
            ('These lines of scripts/ci/skipped-everywhere.txt are not true. Look at the test, then correct or remove the line',
             [f'{test}    ({why})' for test, why in stale])):
        if rows:
            lines += ['', f'{title}: {len(rows)}', *rows]
    good = not (missing or doubled or mixed or empty or closed or stale)
    return [*lines, '', 'Every test ran in at least one lane or is on the list.' if good else 'NOT every test is accounted for.'], good


def main(argv=None) -> int:
    folder, = sys.argv[1:] if argv is None else argv
    try:
        lines, good = report(Path(folder))
    except (ValueError, ElementTree.ParseError) as wrong:   # its trace would show the folders of the machine
        lines, good = [f'The records cannot be read: {wrong}', 'NOT every test is accounted for.'], False
    print(*lines, sep='\n')
    if summary := os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(summary, 'a', encoding='utf-8') as stream:
            print('```', *lines, '```', sep='\n', file=stream)
    return 0 if good else 1


if __name__ == '__main__':
    sys.exit(main())
