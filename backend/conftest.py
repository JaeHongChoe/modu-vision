"""Test isolation for the application data stores, and shared fixtures for the backend's production-module tests.

pytest loads this file before any backend test module (it is the parent of backend/tests, and tests/e2e/conftest.py
imports it), so module-level stores (the training manager's reservation DB, the job ledger, local and remote job
journals, flow templates, saved splits, the thumbnail cache) resolve inside one temporary folder per test session
instead of the user's application data. HOME is never changed. A shell value of VISION_AI_STUDIO_USER_DATA_DIR is
deliberately replaced, as are the other store variables: they may name the user's real stores. A test that needs its
own folder sets VISION_AI_STUDIO_USER_DATA_DIR with monkeypatch where the store reads it when used (the job ledger);
stores fixed at import (the training manager's reservation DB, the split and thumbnail folders) are monkeypatched on
the module instead (routes_dataset.SPLIT_MANIFEST_DIR or THUMBNAIL_CACHE_DIR, dataset_loaders.SPLIT_MANIFEST_DIR).
The session folder is left in place after the run (temporary folders are never deleted by the tests).
"""

from pathlib import Path
import os
import shutil
import sys
import tempfile
import time

import pytest

# No backend test depends on the machine's time zone: the session runs in UTC with no site zone, before any
# product module is imported. A test about zones sets its own (MV_TIMEZONE or TZ, with monkeypatch).
os.environ['TZ'] = 'UTC'
os.environ.pop('MV_TIMEZONE', None)
if hasattr(time, 'tzset'):
    time.tzset()

# A backup asks the installed service which secret files to leave out. No test may read this account's own service:
# a test about that names its own environment file.
os.environ['MODU_SERVICE_ENV'] = os.devnull

# MODU_TEST_DATA_DIR names an explicit folder for this session (a reviewer's or CI run); it is used, never removed.
# Exporting it makes any second run of this block in the same process reuse the folder.
_SESSION_DATA = os.environ.get('MODU_TEST_DATA_DIR')
if not _SESSION_DATA:
    # Only our newly created private temp folder may resolve OS aliases such as macOS /var.
    # An explicit caller path keeps its original spelling and the product's linked-path guards.
    _SESSION_DATA = str(Path(tempfile.mkdtemp(prefix='modu-vision-tests-')).resolve(strict=True))
os.environ['MODU_TEST_DATA_DIR'] = _SESSION_DATA
os.environ['VISION_AI_STUDIO_USER_DATA_DIR'] = os.path.join(_SESSION_DATA, 'user_data')
os.environ['MODU_FLOW_TEMPLATE_DIR'] = os.path.join(_SESSION_DATA, 'flow_templates')
os.environ['MODU_SPLIT_MANIFEST_DIR'] = os.path.join(_SESSION_DATA, 'splits')
os.environ['MODU_THUMBNAIL_CACHE_DIR'] = os.path.join(_SESSION_DATA, 'thumbnails')
os.environ.pop('VISION_RESOURCE_LEASE_DB', None)  # derived from the user-data folder above

# Keep the import-time session baseline separate from per-case fixture overrides.
_SESSION_STORE_ENV = {name: os.environ.get(name) for name in (
    'MODU_TEST_DATA_DIR', 'VISION_AI_STUDIO_USER_DATA_DIR', 'MODU_FLOW_TEMPLATE_DIR',
    'MODU_SPLIT_MANIFEST_DIR', 'MODU_THUMBNAIL_CACHE_DIR', 'VISION_RESOURCE_LEASE_DB',
)}


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items):
    """Two tests with one name cannot be told apart in the results (scripts/ci/record.py)."""
    from scripts.ci.record import refuse_doubled

    refuse_doubled(items)


@pytest.fixture(scope="session", autouse=True)
def steady_disk():
    """Keep the real capacity calculation and all its import aliases. Cases can override either layer."""
    from backend.tests.steady_disk.sitecustomize import disk_usage

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(shutil, "disk_usage", disk_usage)
        yield


def pytest_runtest_logfinish():
    """Let the applications of a finished test be freed.

    FastAPI remembers how it classified the last 4,096 endpoint functions, and an endpoint defined inside a function
    keeps its whole application alive (about 50 MB for the team server). A process that builds one per test grew to
    several GB. The tables only save asking again whether a function is a generator or a coroutine.
    """
    models = sys.modules.get('fastapi.dependencies.models')
    for name in ('_is_gen_callable_cached', '_is_async_gen_callable_cached', '_is_coroutine_callable_cached'):
        clear = getattr(getattr(models, name, None), 'cache_clear', None)
        if clear is not None:
            clear()


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    """Restore the session stores before fixtures; their per-case monkeypatches still take precedence."""
    begin_as_shipped()
    for name, value in _SESSION_STORE_ENV.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value
    # A passed tmp_path may have been removed and then reused by the next
    # parameter. Repoint the already-loaded ledger through its ordinary public
    # resolver before that case selects its own path; never weaken its guards.
    job_store = sys.modules.get('backend.engine.job_store')
    if job_store is not None:
        job_store.ledger()


@pytest.hookimpl(trylast=True)
def pytest_runtest_teardown(item, nextitem):
    """Finish the automatic model timing a test started before the next test begins.

    Training completion queues a measurement on one background worker that outlives the test. Left running, it
    calls the prediction function the next test may have replaced, with the earlier test's project, and changes
    that test's outcome. A sentinel behind the queue also waits for measurements that have not started yet.
    """
    timing = sys.modules.get('backend.api.v2.model_timing')
    if timing is not None:
        timing._background.submit(lambda: None).result(timeout=600)
    # The same for inspection files a decision left to be corrected in the background (carried.flush): they belong
    # to the test that made the decision, and nothing of it may open a store while the next test runs.
    carried = sys.modules.get('backend.api.v2.carried')
    if carried is not None:
        carried.idle(60, drop=True)


@pytest.fixture(autouse=True)
def drift_watch_already_satisfied(request, monkeypatch):
    """No test sends the 200 photos an input needs before it passes by itself, and most have no watch loop running.

    Where the shipped rule answers "not confirmed yet", and only then, the watch's own store is given what the watch
    writes after a full window in range, and the shipped rule is asked again. A model a test names in the settings
    directly, without a designation, gets a comparison baseline with that first write. Everything else stays as
    shipped: a missing baseline, a failed look, a stalled watch and a change that waits to be stored close the input
    here too. A test about the 200 photos themselves asks for ``real_watch``."""
    watch = sys.modules.get('backend.api.v2.drift_watch')
    if watch is None or 'real_watch' in request.fixturenames:
        return
    from backend.tests.drift_seed import already_satisfied
    already_satisfied(monkeypatch)


@pytest.fixture
def real_watch():
    """The shipped rule: nothing passes by itself until the drift watch can vouch for the input."""


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# Before collection imports any model code. Ordinary Python workers load the same
# setup at startup, including grandchildren launched by a test server.
from backend.tests.thread_limits import sitecustomize as _pools  # noqa: E402

os.environ['PYTHONPATH'] = _pools.worker_path(os.environ)


SHIPPED = '--shipped-release'
_shipped = {}


def begin_as_shipped():
    """Every test begins on the values of backend/release_gate.py as they ship. A test that opens them (``opened_release``) and
    closes them itself with ``monkeypatch`` leaves them open: that one is undone last, and puts back what it had found. Each
    later test of the process would run opened then, and could not fail for the lock."""
    from backend import release_gate

    if not _shipped:
        _shipped.update(LINE=release_gate.LINE, AUTOMATIC_PASS=release_gate.AUTOMATIC_PASS)
    for name, value in _shipped.items():
        setattr(release_gate, name, value)


def pytest_addoption(parser):
    parser.addoption(SHIPPED, action='store_true', default=False, help=(
        'the fixture opened_release opens nothing: every test meets the values this release ships with'))


@pytest.fixture(scope='session', autouse=True)
def _release_mode_on_record(request, record_testsuite_property):
    """Which of the two ways this run (this shard) went, in its result file."""
    record_testsuite_property('release_values', 'shipped' if request.config.getoption(SHIPPED) else 'opened by name')


@pytest.fixture
def opened_release(request):
    """Both values of backend/release_gate.py open for one test, for what this release ships closed and a later one
    opens: a pass by the model alone, an answer to the line. Never on by itself: a test (or a file, with
    ``pytestmark = pytest.mark.usefixtures("opened_release")``) names it. A child process does not inherit it."""
    if request.config.getoption(SHIPPED):
        yield
        return
    from backend import release_gate

    with pytest.MonkeyPatch.context() as values:
        values.setattr(release_gate, 'LINE', True)
        values.setattr(release_gate, 'AUTOMATIC_PASS', True)
        yield


def pytest_configure(config):
    """Name the marks of this suite. Load the switches for iteration runs only when one of their variables is set
    (backend/tests/iteration_switches.py)."""
    config.addinivalue_line("markers", "unconfirmed_folders: the output folders of the settings file are not confirmed yet, "
                                       "as after the update of an installation")
    config.addinivalue_line("markers", "nobody_signs_in: the server under test is asked itself whether it has accounts")
    if os.environ.get('MV_TEST_NO_FSYNC') or os.environ.get('MV_TEST_ONE_API_DESCRIPTION'):
        from backend.tests import iteration_switches

        config.pluginmanager.register(iteration_switches, 'iteration-switches')


@pytest.fixture
def device_module():
    from backend.engine import device

    return device


@pytest.fixture
def synthetic_module():
    from backend.engine import synthetic_generator

    return synthetic_generator


@pytest.fixture
def loader_module():
    from backend.engine import dataset_loaders

    return dataset_loaders


@pytest.fixture
def temp_dir():
    tmp = tempfile.mkdtemp(prefix="modu_vision_test_")
    try:
        yield tmp
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture
def isolated_comparison_dispatch(monkeypatch):
    """Synthetic reserved jobs in comparison tests may deliberately never dispatch."""
    from backend.engine import comparison_jobs

    monkeypatch.setattr(comparison_jobs, '_LIVE', set())
    monkeypatch.setattr(comparison_jobs, '_RUNNING', set())


@pytest.fixture
def line_passes(monkeypatch):
    """The line route may answer 합격, as it did before the release rule (``line_answers.PASS_RELEASED``, false in the product).
    Only for tests of the pass path: ``pytestmark = pytest.mark.usefixtures("line_passes")``."""
    from backend.api.v2 import line_answers

    monkeypatch.setattr(line_answers, "PASS_RELEASED", True)


@pytest.fixture(autouse=True)
def a_slow_machine_finishes_its_comparison(monkeypatch):
    """A page waits 1.5 s for a comparison of the project's records that is still running, and is then told to come back
    (503 ``upgrade_check_running``). A browser does; most tests ask once and are about something else, so they wait as
    long as a busy machine may need. The tests of the wait itself set their own."""
    from backend.api.v2 import carried

    monkeypatch.setattr(carried, "START_WAIT_SECONDS", 15.)


@pytest.fixture(autouse=True)
def the_check_may_be_turned_on(request, monkeypatch):
    """The two-person check cannot be turned on where nobody signs in (``access.has_accounts``). Most tests of what the
    check does run on the application without a team, name their people in the records, and turn it on through its route:
    they stand for an installation that has accounts. The tests of the rule itself have the mark ``nobody_signs_in``."""
    if request.node.get_closest_marker("nobody_signs_in"):
        return
    from backend.api.v2 import review_queue

    monkeypatch.setattr(review_queue, "require_accounts", lambda request, state, value: None)


@pytest.fixture(autouse=True)
def folders_of_the_settings_file_are_confirmed(request, monkeypatch):
    """The first step after an update: an administrator confirms each output folder that an earlier version registered
    (``inspection_folders.confirm_output_folder``). Most tests set their folders up through the settings file of such a
    version (``MODU_INSPECTION_FOLDERS``) and are about something else, so they begin after that step. The tests of the step
    itself have the mark ``unconfirmed_folders``. A folder registered by a request is never touched here."""
    if request.node.get_closest_marker("unconfirmed_folders"):
        return
    from backend.api.v2 import inspection_folders

    marks = inspection_folders._marks

    def confirmed(db, row):
        own, same = marks(db, row)
        if own is None and row["legacy"] and row["output"] and os.path.isdir(row["output"]):
            folder = os.open(row["output"], os.O_RDONLY)
            try:
                own = inspection_folders.write_mark(folder)
                db.execute("insert or ignore into output_marks values(?, ?)", (row["id"], own))
            except OSError:
                pass   # a folder that cannot be written is confirmed by nobody
            finally:
                os.close(folder)
        return own, same

    monkeypatch.setattr(inspection_folders, "_marks", confirmed)
