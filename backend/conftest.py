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
def pytest_runtest_setup(item):
    """Restore the session stores before fixtures; their per-case monkeypatches still take precedence."""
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
    from backend.api.v2 import photo_pages
    from backend.tests.drift_seed import baseline, confirm_inputs
    shipped, write, based = watch.unwatched, photo_pages.write_metadata, set()

    def with_baseline(db, project, state):
        model, key = state.get('activeModelId'), (str(project['project_dir']), state.get('activeModelId'))
        if model and watch.START not in state and key not in based:
            based.add(key)
            if (state.get(watch.REFERENCE) or {}).get('modelId') != model:
                state[watch.REFERENCE] = baseline(model)
        return write(db, project, state)

    def unwatched(state, model_id, stream, *, ledger=None, gate=None):
        reason = shipped(state, model_id, stream, ledger=ledger, gate=gate)
        if reason != watch.COLLECTING or gate is not None or getattr(state, 'directory', None) is None:
            return reason
        confirm_inputs(state, model_id, watch.RUN if stream == watch.ANY_INPUT else stream, ledger=ledger)
        return shipped(state, model_id, stream, ledger=ledger, gate=gate)

    monkeypatch.setattr(photo_pages, 'write_metadata', with_baseline)
    monkeypatch.setattr(watch, 'unwatched', unwatched)


@pytest.fixture
def real_watch():
    """The shipped rule: nothing passes by itself until the drift watch can vouch for the input."""


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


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
