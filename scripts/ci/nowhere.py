"""The fast first look for tests that would be skipped in every lane. The proof is the joined result of the full regression
(``outcomes.py``). pytest itself says what a test uses: ``discover`` reads the source and can miss a way to ask for an engine,
but the test then stands here.

A child process collects, without running a test, the files that load any file with a skip, under the settings of the
processor lane (no engine is named). It tells the marks that skip a test there, and every function that runs for a test:
itself, its fixtures (also those that nobody asks for by name) and the hooks of a ``conftest.py``.

- A test that a mark skips there has to be free of it in a lane that has its file. A second collection with the variables
  of that lane tells, also for the tests of a file that only opens there.
- A test whose body skips before any condition runs nowhere.
- A function that skips, and names a lane's variable with all it rests on, needs its file in that lane.
- A variable that the same file sets, for itself or for its own child process, is no request to a lane.
- What no lane runs on purpose stands in ``skipped-everywhere.txt``. The fixtures that skip for another reason and the
  variables that no lane sets stand below with where they run. A new one is told until somebody writes it down.
  Only published files are named below. The exception of a file that is not published lies beside it, in
  ``test_<name>.nowhere.json`` as ``{fixture: where it runs}``, and is left out together with it.

A test that skips in its own body under a condition without a variable (a tool that the machine lacks) is not judged here.

python -m scripts.ci.nowhere    prints what it finds
"""
from __future__ import annotations

import ast
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import inspect
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

SKIP = re.compile(r'\b(?:skip|importorskip|skipTest|skipif|skipIf|skipUnless)\(')
VARIABLE = re.compile(r'''(?:environ(?:\.get)?|getenv)\s*[\[(]\s*['"]([A-Z][A-Z0-9_]*[A-Z0-9])['"]''')
HOOKS = ('pytest_runtest_protocol', 'pytest_runtest_setup', 'pytest_runtest_call', 'pytest_fixture_setup', 'pytest_pyfunc_call')
SETUPS = ('setUpModule', 'setup_module', 'setup_function', 'setUpClass', 'setup_class', 'setUp', 'setup_method')

PROOF = ('This is the fast first look. The proof is the joined result of the full regression: the job "every test ran in some lane" '
         'of .github/workflows/ci.yml (scripts/ci/outcomes.py).')

CODEX, REAL, MACHINE = 'by hand, with a pinned Codex', 'by hand, on photos of a customer', 'on a hosted or server machine that has it'
# The reasons of marks that a hosted lane does not have. What no lane runs stands in skipped-everywhere.txt.
REASONS = {
    'this machine has the command': 'on a machine without a GPU driver',
    'builds an image from the network: hosted machines only': 'on the hosted machines',
    'the file of that case is not in this copy of the tree': 'in the whole tree',
}
FIXTURES = {   # (test file without test_ and .py, fixture)
    ('acceptance_old_python_2026_12_30', 'oldest'): MACHINE,
    ('annotation_save_source_spelling', 'aliased'): 'wherever links can be made',
    ('crosscheck_explain_round2_2026_12_22', 'screen_results'): 'wherever the packages of web/ are installed, also hosted',
    ('crosscheck_explain_round3_2026_12_22', 'screens'): 'wherever the packages of web/ are installed, also hosted',
    ('crosscheck_perf_2026_12_20', 'model'): 'wherever onnx is installed, also hosted',
    ('crosscheck_perf_round2_2026_12_22', 'model'): 'wherever onnx is installed, also hosted',
    ('crosscheck_perf_round4_2026_12_23', 'classifier'): 'wherever onnx is installed, also hosted',
    ('crosscheck_perf_round5_2026_12_23', 'classifier'): 'wherever onnx is installed, also hosted',
    ('migration_guard_writer_ownership', 'owned'): 'on Linux and on a Mac',
    ('runtime_precision_approval', 'measured_candidate'): MACHINE,
    ('server_care_systemd_2026_12_22', 'installation'): MACHINE,
    ('server_care_systemd_2026_12_22', 'timer'): MACHINE,
}
VARIABLES = {
    'MODU_ASSISTANT_LIVE_REPLAY': 'by hand', 'MODU_ASSISTANT_LIVE_SMOKE': 'by hand', 'MODU_ENHANCEMENT_PYTHON': 'by hand, with that engine',
    'MODU_GETITUNE_CUDA_PYTHON': 'by hand, on a free GPU', 'MODU_V2_SEGMENTATION_GPU_SMOKE': 'by hand, on a free GPU',
    'MODU_OCR_TEST_ASSETS': 'by hand, with the weights', 'MODU_OCR_TEST_TRAIN_PYTHON': 'by hand, with that engine',
    'MODU_YOLO_PRETRAINED_CHECKPOINT': 'by hand, with the weights', 'VISION_QA_DINOV3_CHECKPOINT': 'by hand, with the weights',
    'P08_CAPTURE_EVIDENCE': 'by hand', 'MODU_VISION_REAL_TEST_DIR': REAL, 'VISION_AI_STUDIO_REAL_DATASET_DIR': REAL,
    'VISION_AI_STUDIO_REAL_QC_DIR': REAL, 'MV_CODEX_PROBE_INSTALL': CODEX, 'MV_DEV': CODEX, 'MV_FAULT_FULL': 'by hand, about an hour each', 'MEASURE_BUSY_IDLE': 'by hand, about nine minutes',
    'MV_PUBLISHED_BACKEND_ARCHIVE': 'on the hosted machines, which fetch that commit, and wherever the history has it', 'GITHUB_ACTIONS': 'on the hosted machines',
    'RUNNER_TOOL_CACHE': 'on the hosted machines',
}
# Read by a test that can skip, and not what it skips for.
ORDINARY = {'PATH', 'PYTHONPATH', 'XDG_RUNTIME_DIR', 'VISION_AI_STUDIO_USER_DATA_DIR', 'MV_TIMEZONE', 'MV_TEST_NO_FSYNC', 'GITHUB_RUN_ATTEMPT',
            'LD_LIBRARY_PATH'}   # the last one: of the machine, handed on to a child


# ---------------------------------------------------------------- in the child

class Collected:
    """What pytest knows of each test before it runs one."""

    def __init__(self, root):
        self.root, self.marks, self.functions = root, [], {}

    def _where(self, function):
        function = inspect.unwrap(getattr(function, '__func__', function))
        code = getattr(function, '__code__', None)
        path = Path(code.co_filename) if code else None
        if path and path.is_absolute() and path.is_relative_to(self.root):
            return path.relative_to(self.root).as_posix(), function.__qualname__.split('.')[0]
        return None

    def pytest_collectreport(self, report):
        if report.skipped:   # the whole file
            self.marks.append((report.nodeid.split('::')[0], '', report.longrepr[2].removeprefix('Skipped: ')))

    def pytest_collection_finish(self, session):
        from _pytest.skipping import evaluate_skip_marks
        hooks = [own.function for name in HOOKS for own in getattr(session.config.hook, name).get_hookimpls()]
        for item in session.items:
            file = item.path.relative_to(self.root).as_posix()
            if skipped := evaluate_skip_marks(item):
                self.marks.append((file, item.name, skipped.reason))
            runs = {'': [getattr(item, 'function', None), *hooks]}
            runs[''] += [getattr(owner, name, None) for owner in (getattr(item, 'module', None), getattr(item, 'cls', None)) if owner
                         for name in SETUPS]
            for name, made in getattr(getattr(item, '_fixtureinfo', None), 'name2fixturedefs', {}).items():
                runs[name] = [own.func for own in made]
            for name, functions in runs.items():
                for place in filter(None, map(self._where, filter(None, functions))):
                    if name or not place[0].endswith('conftest.py') or Path(place[0]).parent in Path(file).parents:
                        self.functions.setdefault(file, set()).add((name, *place))


def _child(listed, answer):
    import pytest
    root = Path.cwd().resolve()
    seen = Collected(root)
    status = pytest.main(['--collect-only', '-qq', '-p', 'no:cacheprovider', '-p', 'no:randomly',
                          *json.loads(Path(listed).read_text(encoding='utf-8'))], plugins=[seen])
    Path(answer).write_text(json.dumps(dict(marks=seen.marks, functions={k: sorted(v) for k, v in seen.functions.items()})),
                            encoding='utf-8')
    return int(status)


# ---------------------------------------------------------------- the answer

def _collect(root, paths, variables):
    if not paths:
        return [], {}
    with tempfile.TemporaryDirectory() as folder:
        listed, answer = Path(folder, 'files'), Path(folder, 'answer')
        listed.write_text(json.dumps(paths), encoding='utf-8')
        env = {name: value for name, value in os.environ.items() if not name.startswith(('MODU_', 'MV_', 'PYTEST_'))}
        done = subprocess.run([sys.executable, '-P', __file__, str(listed), str(answer)], cwd=root, capture_output=True, encoding='utf-8', errors='replace',
                              env=dict(env, PYTHONPATH=str(root), CUDA_VISIBLE_DEVICES='', **variables))
        if done.returncode not in (0, 5):   # 5: every file is skipped as a whole
            raise RuntimeError(f'the tests were not collected:\n{done.stdout[-3000:]}\n{done.stderr[-3000:]}')
        told = json.loads(answer.read_text(encoding='utf-8'))
    return [tuple(mark) for mark in told['marks']], told['functions']


def _closed(root, file):
    """``(test, why)`` of every test of this file whose body skips before any condition."""
    def why(body):
        for node in body:
            if isinstance(node, (ast.With, ast.AsyncWith)) and 'raises' not in ast.unparse(node.items[0]) and (found := why(node.body)):
                return found
            call = node.value if isinstance(node, ast.Expr) else node.exc if isinstance(node, ast.Raise) else None
            name = ast.unparse(call.func if isinstance(call, ast.Call) else call) if call else ''
            if isinstance(call, ast.Call) and name in ('pytest.skip', 'skip', 'self.skipTest') or name.split('.')[-1] == 'SkipTest':
                return f'always skips: {ast.unparse(call)}'
        return None

    waiting = [ast.parse((root / file).read_text(encoding='utf-8'))]
    while waiting:
        for node in waiting.pop().body:
            if isinstance(node, ast.ClassDef):
                waiting.append(node)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith('test') and (told := why(node.body)):
                yield node.name, told


@lru_cache
def _given(path):
    """The variables that this file sets for itself or for a process of its own: such a name is no request to a lane."""
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
        if isinstance(node, ast.Call):
            found |= {own.arg for own in node.keywords}
            if ast.unparse(node.func).split('.')[-1] == 'setenv' and node.args and isinstance(node.args[0], ast.Constant):
                found.add(node.args[0].value)
        elif isinstance(node, ast.Dict):
            found |= {key.value for key in node.keys if isinstance(key, ast.Constant)}
    return found


def _beside(root):
    """``{(test file, fixture): where it runs}`` of the files that are not published. The published tree has none."""
    found = {}
    for path in sorted((root / 'backend/tests').rglob('*.nowhere.json')):
        file = path.with_name(path.name.removesuffix('.nowhere.json') + '.py')
        source = file.read_text(encoding='utf-8') if file.is_file() else ''
        for fixture, where in json.loads(path.read_text(encoding='utf-8')).items():
            if not where or not re.search(rf'^\s*def {re.escape(fixture)}\(', source, re.M):
                raise ValueError(f'{path.name}: there is no {file.name} with {fixture}, or it does not say where that runs')
            found[file.stem.removeprefix('test_'), fixture] = where
    return found


def nowhere(root=None, processes=2):
    """``[(test file, the test or function, why)]`` of what no lane runs."""
    from scripts.ci import outcomes, suite
    from scripts.ci.related_checks import ROOT, _consumers
    root = Path(root or ROOT).resolve()
    paths, fixtures = suite.discover('backend', root), FIXTURES | _beside(root)
    every = [path.relative_to(root).as_posix() for path in (root / 'backend').rglob('*.py')
             if path.name == 'conftest.py' or path.is_relative_to(root / 'backend/tests')]
    skipping = {path for path in every if 'skip' in (root / path).read_text(encoding='utf-8').lower()}
    paths = sorted(set().union(*_consumers(skipping, set(paths), root).values()))
    lanes = {lane: set(suite.discover(lane, root)) for lane in suite.MARKERS}
    listed = {(test.split('::')[0], test.split('::')[-1]) for test in outcomes.known()}
    with ThreadPoolExecutor(processes) as pool, tempfile.TemporaryDirectory() as folder:
        told = list(pool.map(lambda part: _collect(root, part, {}), suite.split(paths, processes, 'backend', root)))
        marks = [mark for part, _ in told for mark in part]
        functions = {file: {tuple(place) for place in own} for _, part in told for file, own in part.items()}
        held = {file for file, *_ in marks}
        # Any file and any folder stand for an engine and its weights: nothing is started.
        engine = dict(MODU_GETITUNE_PYTHON=sys.executable)
        named = dict(engine=engine, anomaly=dict(engine, MODU_ANOMALY_PYTHON=sys.executable, MODU_ANOMALY_WEIGHTS=sys.executable),
                     smartlabel=dict(MV_SAM_COLD_CPU_PYTHON=sys.executable, MV_SAM_COLD_MODELS=folder))
        asked = [(sorted(held & lanes[lane]), named[lane]) for lane in lanes]
        still = list(pool.map(lambda own: _collect(root, *own), asked))
    for _, part in still:
        for file, own in part.items():
            functions.setdefault(file, set()).update(tuple(place) for place in own)
    # What each lane skips, the processor lane first. A file that only an engine opens shows its own marks only there.
    skipped = [(held, {mark[:2] for mark in marks}), *((set(own), {mark[:2] for mark in part}) for (own, _), (part, _) in zip(asked, still))]
    found = [(file, name, why) for file in skipping & set(paths) for name, why in _closed(root, file) if (file, name) not in listed]
    for file, name, why in {*marks, *(mark for part, _ in still for mark in part)}:
        runs = any(file in own and not {(file, name), (file, '')} & closed for own, closed in skipped)
        if not runs and why not in REASONS and (file, name or file) not in listed:
            found.append((file, name or 'the whole file', why))
    for file, own in functions.items():
        for fixture, place, name in own:
            text = suite._behind(root / place, [(name, ())])
            if not SKIP.search(text):
                continue
            needs = [lane for lane, marker in suite.MARKERS.items() if marker in text]
            found += [(file, name, f'needs the {lane} lane') for lane in needs if file not in lanes[lane]]
            asked = set(VARIABLE.findall(text)) - ORDINARY
            asked -= _given(root / place) - VARIABLES.keys()
            if any(marker in text for marker in suite.MARKERS.values()) or asked & VARIABLES.keys() or (Path(place).stem.removeprefix('test_'), fixture) in fixtures:
                continue
            if fixture and not asked:
                found.append((file, fixture, 'the fixture skips'))
            found += [(file, name, f'asks for {variable}') for variable in sorted(asked)]
    return sorted(set(found))


if __name__ == '__main__':
    if sys.argv[1:]:
        sys.exit(_child(*sys.argv[1:]))
    rows = nowhere()
    print(*(' | '.join(row) for row in rows), PROOF, sep='\n')
    sys.exit(bool(rows))
