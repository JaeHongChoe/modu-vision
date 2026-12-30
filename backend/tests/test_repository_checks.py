"""Product workflow contracts, independent of the desktop qualification."""
from collections import Counter
import os
from pathlib import Path
import subprocess

import pytest
import yaml

from scripts.ci import related_checks as related
from scripts.ci import suite

ROOT = related.ROOT
WORKFLOWS = ROOT / '.github/workflows'


def workflow(name):
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding='utf-8'))


@pytest.mark.parametrize('lane,count', [('backend', 8), ('engine', 3)])
def test_unknown_nested_files_and_equal_weights_have_one_owner_per_lane(tmp_path, lane, count):
    folder = tmp_path / 'backend/tests'
    folder.mkdir(parents=True)
    paths = []
    for n in range(25):
        path = folder / ('nested' if n % 2 else '') / f'test_new_{n}.py'
        path.parent.mkdir(exist_ok=True)
        path.write_text('# MODU_' + 'GETITUNE_PYTHON\n', encoding='utf-8')
        paths.append(path.relative_to(tmp_path).as_posix())
    found = suite.discover(lane, tmp_path)
    assert sorted(paths) == found
    parts = suite.split(found, count, lane, tmp_path)
    assert parts == suite.split(list(reversed(found)), count, lane, tmp_path)
    assert all(parts)
    assert Counter(path for part in parts for path in part) == Counter(paths)
    workers = [worker for part in parts for worker in suite.split(part, 3, lane, tmp_path)]
    assert Counter(path for worker in workers for path in worker) == Counter(paths)


def test_largest_first_and_unknown_size_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(suite, 'SECONDS', {'big': {'backend': 100, 'engine': 200}, 'mid': {'backend': 50}})
    files = ['test_unknown.py', 'test_mid.py', 'test_big.py']
    (tmp_path / files[0]).write_bytes(b' ' * (364 * 10))
    assert suite.seconds(files[0], 'backend', tmp_path) == 10
    assert suite.seconds(files[0], 'engine', tmp_path) == 60
    assert suite.seconds(files[-1], 'engine', tmp_path) == 200
    assert suite.split(files, 2, 'backend', tmp_path) == [[files[2]], files[1::-1]]


def test_a_file_whose_cases_need_an_engine_runs_in_a_job_that_has_it():
    """Whatever a skip asks for, also through another test module (R566)."""
    chosen = {lane: set(suite.discover(lane)) for lane in suite.MARKERS}
    asked, nowhere = set(), []
    for path in suite.discover('backend'):
        text = suite.skips(ROOT / path)
        for lane, marker in suite.MARKERS.items():
            if marker in text and suite.ELSEWHERE.get(Path(path).name) != lane:
                asked.add(lane)
                if path not in chosen[lane]:
                    nowhere.append((lane, path))
    assert asked == set(suite.MARKERS) and not nowhere


@pytest.mark.parametrize('source, chosen', [
    ("from backend.tests.test_first import ENGINE\n@pytest.mark.skipif(not ENGINE, reason='')\ndef test_it(): pass", True),
    ("from backend.tests.test_first import NEEDED\n@NEEDED\ndef test_it(): pass", True),
    ("from backend.tests.test_first import trained\ndef test_it(trained): pass", True),
    ("from backend.tests.test_second import AGAIN\n@pytest.mark.skipif(not AGAIN, reason='')\ndef test_it(): pass", True),
    ("from backend.tests import test_first\n@pytest.mark.skipif(not test_first.ENGINE, reason='')\ndef test_it(): pass", True),
    ("@pytest.mark.parametrize('a', [pytest.param(1, marks=pytest.mark.skipif(not ENGINE, reason=''))])\ndef test_it(a):\n"
     "    from backend.tests.test_first import ENGINE", True),
    ("from backend.tests.test_first import helper\ndef test_it(): helper()", False),
    ("from backend.tests.test_first import ENGINE\ndef test_it(): print(ENGINE)", False),
])
def test_the_word_for_an_engine_is_followed_into_other_test_modules(tmp_path, source, chosen):
    folder = tmp_path / 'backend/tests'
    folder.mkdir(parents=True)
    word = 'MODU_' + 'GETITUNE_PYTHON'
    (folder / 'test_first.py').write_text(
        f"import os\nENGINE = os.environ.get('{word}')\nNEEDED = pytest.mark.skipif(not ENGINE, reason='')\n"
        "@pytest.fixture\ndef trained():\n    if not ENGINE:\n        pytest.skip('')\ndef helper(): pass\n", encoding='utf-8')
    (folder / 'test_second.py').write_text('from backend.tests.test_first import ENGINE as FOUND\nAGAIN = bool(FOUND)\n', encoding='utf-8')
    (folder / 'test_third.py').write_text(source, encoding='utf-8')
    assert ('backend/tests/test_third.py' in suite.discover('engine', tmp_path)) is chosen


def test_every_backend_file_reaches_the_matrix_and_engine_filters_are_live():
    paths = suite.discover('backend')
    assert set(related.ALWAYS_PYTEST) <= set(paths)
    assert set(paths) == {p.relative_to(ROOT).as_posix() for p in (ROOT / 'backend/tests').glob('test_*.py')} | {
        path for path in paths if path.count('/') > 2}
    assert 'backend/tests/test_automatic_training.py' in suite.discover('engine')
    assert 'backend/tests/test_getitune_cuda.py' not in suite.discover('engine')
    assert {'backend/tests/test_anomalib_catalogue.py', 'backend/tests/test_sample_project.py',
            'backend/tests/test_api_v2_patchcore.py'} <= set(suite.discover('anomaly'))
    assert 'backend/tests/test_smartlabel_cold_start.py' in suite.discover('smartlabel')


def test_changed_server_source_and_page_specs_select_current_product(tmp_path):
    for name, source in [('backend/tests/test_new.py', 'from backend.api.v2 import new'),
                         ('backend/tests/test_guard.py', 'ast.parse(source)'),
                         ('backend/tests/test_unrelated.py', ''),
                         ('backend/tests/test_moved.py', ''),
                         ('backend/tests/test_reader.py', 'path = "deploy/install"')]:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding='utf-8')
    chosen = related.select_pytest(['backend/api/v2/new.py', 'backend/tests/test_moved.py', 'deploy/install'], tmp_path)
    assert chosen == ['backend/tests/test_guard.py', 'backend/tests/test_moved.py',
                      'backend/tests/test_new.py', 'backend/tests/test_reader.py']
    specs = [f'web/{group}/new.spec.ts' for group in related.PAGE_GROUPS]
    for spec in specs:
        path = tmp_path / spec
        path.parent.mkdir(parents=True)
        path.touch()
    assert related.select_specs(specs, tmp_path) == sorted(specs)
    assert related.select_specs(['web/src/new.tsx'], tmp_path) == sorted(specs)
    assert related.select_specs(['web/e2e-http/shared.ts'], tmp_path) == ['web/e2e-http/new.spec.ts']
    assert related.select_specs(['web/playwright.team.config.ts'], tmp_path) == ['web/e2e-team/new.spec.ts']
    assert related.select_specs(['scripts/e2e/old.spec.ts'], tmp_path) == []


def test_line_tests_follow_shared_inputs_and_backend_imports(tmp_path):
    files = ['integrations/tests/test_client.py', 'integrations/tests/test_server.py']
    folder = tmp_path / 'integrations/tests'
    folder.mkdir(parents=True)
    (tmp_path / files[0]).touch()
    (tmp_path / files[1]).write_text('from backend.api.v2 import (\n    line_answers,\n    line_inference,\n)')
    assert related.select_line(['integrations/gateway/gateway.py'], tmp_path) == files
    assert related.select_line([files[0]], tmp_path) == files[:1]
    assert related.select_line(['backend/api/v2/line_inference.py'], tmp_path) == files[1:]
    assert not related.select_line(['web/src/example.ts'], tmp_path)


def test_guard_in_a_long_journey_runs_once_and_expands_on_a_related_change():
    for path, node in related.GUARD_ONLY.items():
        guard = f'{path}::{node}'
        assert f'def {node}(' in (ROOT / path).read_text(encoding='utf-8')
        assert [p for p in related.select_pytest([]) if p.startswith(path)] == [guard]
        assert [p for p in related.select_pytest([path]) if p.startswith(path)] == [path]


def test_product_workflows_are_read_only_and_never_publish_test_data():
    full = workflow('ci.yml')
    fast = workflow('ci-fast.yml')
    assert full['on'] == {'push': {'branches': ['main']}, 'workflow_dispatch': None}
    assert fast['on'] == {'pull_request': None, 'workflow_dispatch': None}
    assert all(job['timeout-minutes'] <= 25 for job in fast['jobs'].values())
    for flow in (full, fast):
        assert flow['permissions'] == {'contents': 'read'}
        assert flow['env']['HF_HUB_OFFLINE'] == '1'
        assert 'secrets.' not in str(flow)
        # The result files of the tests, and nothing else, leave the machine (test_joined_outcomes_2026_12_30).
        uploads = [step for job in flow['jobs'].values() for step in job['steps'] if 'upload-artifact' in step.get('uses', '')]
        assert all(step['with']['path'] == '${{ runner.temp }}/outcomes/*.xml' for step in uploads) and (flow is full or not uploads)
        for job in flow['jobs'].values():
            assert job['steps'][0]['with']['persist-credentials'] is False
    sizes = {'backend': 8, 'web-browser': 4, 'team-browser': 3, 'http-browser': 8, 'engine': 3}
    assert set(full['jobs']) == set(sizes) | {'web', 'root-static', 'integrations', 'line-pc-windows',
                                             'assistant-browser', 'anomaly', 'smartlabel', 'outcomes'}
    for name, count in sizes.items():
        job = full['jobs'][name]
        key, parts = next(iter(job['strategy']['matrix'].items()))
        assert parts == list(range(1, count + 1))
        assert '${{ matrix.' + key + ' }}/' + str(count) in str(job['steps'])
    for lane in ('backend', 'engine', 'anomaly', 'smartlabel'):
        assert f'python -m scripts.ci.suite {lane}' in str(full['jobs'][lane]['steps'])
    fixtures = str(full['jobs']['anomaly']['steps'])
    assert all(f'resnet{size}.a1.safetensors' in fixtures for size in (18, 34))
    assert 'vit_small_patch14_reg4_dinov2.lvd142m.safetensors' in fixtures
    for path in WORKFLOWS.glob('legacy-*.yml'):
        assert set(workflow(path.name)['on']) == {'workflow_dispatch'}


@pytest.mark.parametrize('first,second,expected', [(0, 1, 0), (124, 0, 0), (124, 124, 124)])
def test_browser_install_retries_once_with_a_bound(tmp_path, first, second, expected):
    stub = tmp_path / 'timeout'
    stub.write_text('#!/bin/sh\necho "$*" >> calls\n'
                    f'if [ -f tried ]; then exit {second}; fi\ntouch tried\nexit {first}\n')
    stub.chmod(0o755)
    result = subprocess.run(['bash', str(ROOT / 'scripts/ci/install-browser.sh'), 'install', 'chromium'],
                            cwd=tmp_path, env=dict(os.environ, PATH=str(tmp_path) + os.pathsep + os.environ['PATH']))
    assert result.returncode == expected
    assert (tmp_path / 'calls').read_text().splitlines() == [
        '--kill-after=10s 10m npx playwright install chromium'] * (1 if first == 0 else 2)
