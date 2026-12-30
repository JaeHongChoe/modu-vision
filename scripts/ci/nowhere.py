"""The tests that would be skipped in every lane. pytest itself says what a test uses: ``discover`` reads the source and can
miss a way to ask for an engine, but the test then stands here.

A child process collects, without running a test, the files that load any file with a skip, under the settings of the
processor lane (no engine is named). It tells the marks that skip a test there, and every function that runs for a test:
itself, its fixtures (also those that nobody asks for by name) and the hooks of a ``conftest.py``.

- A test that a mark skips there has to be free of it in a lane that has its file. A second collection with the variables
  of that lane tells.
- A function that skips, and names a lane's variable with all it rests on, needs its file in that lane.
- What no lane runs on purpose stands below with where it runs: the reasons of marks, the fixtures that skip for another
  reason, and the variables that no lane sets. A new one is told until somebody writes it down.

A test that skips in its own body for a reason without a variable (a tool that the machine lacks) is not judged.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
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

CODEX, REAL, MACHINE = 'by hand, with a pinned Codex', 'by hand, on photos of a customer', 'on a hosted or server machine that has it'
REASONS = {
    'ONNX Runtime with the OpenVINO execution provider is not installed': MACHINE,
    'requires an explicitly selected free CUDA GPU and the CUDA GetiTune interpreter': 'by hand, on a free GPU',
    'requires pinned development installation': CODEX, 'requires throwaway Codex 0.172': CODEX,
    'requires two development Codex installs': CODEX, 'requires development server': CODEX,
    'requires pinned Linux Codex installation': CODEX,
    'needs transformers and the local SAM2 / Grounding DINO folders (MV_SAM2_DIR, MV_GROUNDING_DINO_DIR)': 'by hand, with the weights',
    'this machine has the command': 'on a machine without a GPU driver',
    'Darwin metadata integration': 'on a Mac', 'actual macOS inherited ACL fixture': 'on a Mac', 'actual macOS ACL fixtures': 'on a Mac',
    'Metal device unavailable': 'on a Mac', 'Windows file sharing semantics': 'on Windows',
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
    ('review_security_third_ft_upgradecmp_1_2026_12_22', 'site'): 'on Linux',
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
    'VISION_AI_STUDIO_REAL_QC_DIR': REAL, 'MV_CODEX_PROBE_INSTALL': CODEX, 'MV_DEV': CODEX, 'MV_FAULT_FULL': 'by hand, about an hour each',
    'MV_PUBLISHED_BACKEND_ARCHIVE': 'wherever the history has the published version', 'GITHUB_ACTIONS': 'on the hosted machines',
    'RUNNER_TOOL_CACHE': 'on the hosted machines',
}
# Read by a test that can skip, and not what it skips for.
ORDINARY = {'PATH', 'PYTHONPATH', 'XDG_RUNTIME_DIR', 'VISION_AI_STUDIO_USER_DATA_DIR', 'MV_TIMEZONE', 'MV_TEST_NO_FSYNC'}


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


def nowhere(root=None, processes=2):
    """``[(test file, the test or function, why)]`` of what no lane runs."""
    from scripts.ci import suite
    from scripts.ci.related_checks import ROOT, _consumers
    root = Path(root or ROOT).resolve()
    paths = suite.discover('backend', root)
    every = [path.relative_to(root).as_posix() for path in (root / 'backend').rglob('*.py')
             if path.name == 'conftest.py' or path.is_relative_to(root / 'backend/tests')]
    skipping = {path for path in every if SKIP.search((root / path).read_text(encoding='utf-8'))}
    paths = sorted(set().union(*_consumers(skipping, set(paths), root).values()))
    lanes = {lane: set(suite.discover(lane, root)) for lane in suite.MARKERS}
    with ThreadPoolExecutor(processes) as pool, tempfile.TemporaryDirectory() as folder:
        told = list(pool.map(lambda part: _collect(root, part, {}), suite.split(paths, processes, 'backend', root)))
        marks = [mark for part, _ in told for mark in part]
        functions = {file: own for _, part in told for file, own in part.items()}
        held = {file for file, *_ in marks}
        # Any file and any folder stand for an engine and its weights: nothing is started.
        engine = dict(MODU_GETITUNE_PYTHON=sys.executable)
        named = dict(engine=engine, anomaly=dict(engine, MODU_ANOMALY_PYTHON=sys.executable, MODU_ANOMALY_WEIGHTS=sys.executable),
                     smartlabel=dict(MV_SAM_COLD_CPU_PYTHON=sys.executable, MV_SAM_COLD_MODELS=folder))
        asked = [(sorted(held & lanes[lane]), named[lane]) for lane in lanes]
        still = [{mark[:2] for mark in part} for part, _ in pool.map(lambda own: _collect(root, *own), asked)]
    found = []
    for file, name, why in marks:
        runs = any(file in own and not {(file, name), (file, '')} & skipped for (own, _), skipped in zip(asked, still))
        if not runs and why not in REASONS:
            found.append((file, name or 'the whole file', why))
    for file, own in functions.items():
        for fixture, place, name in own:
            text = suite._behind(root / place, [(name, ())])
            if not SKIP.search(text):
                continue
            needs = [lane for lane, marker in suite.MARKERS.items() if marker in text and suite.ELSEWHERE.get(Path(file).name) != lane]
            found += [(file, name, f'needs the {lane} lane') for lane in needs if file not in lanes[lane]]
            asked = set(VARIABLE.findall(text)) - ORDINARY
            if any(marker in text for marker in suite.MARKERS.values()) or asked & VARIABLES.keys() or (Path(place).stem.removeprefix('test_'), fixture) in FIXTURES:
                continue
            if fixture and not asked:
                found.append((file, fixture, 'the fixture skips'))
            found += [(file, name, f'asks for {variable}') for variable in sorted(asked)]
    return sorted(set(found))


if __name__ == '__main__':
    sys.exit(_child(*sys.argv[1:]))
