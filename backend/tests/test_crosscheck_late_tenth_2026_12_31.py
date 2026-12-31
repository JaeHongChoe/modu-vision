"""Tenth reading. Exercise the prior reader and the shape of a hosted failure on synthetic input."""
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from scripts.ci import record

ROOT = Path(__file__).resolve().parents[2]
SKIP_WORDS = "backend/tests/test_crosscheck_late_eighth_2026_12_31.py::test_skip_words"


class Unnoticed(AssertionError):
    """An expected failure concerns the observation only."""


def environment():
    return {key: value for key, value in os.environ.items() if not key.startswith(("PYTEST_", "MV_", "MODU_"))}


@pytest.mark.parametrize("write_cache", [False, True])
def test_skip_words_with_one_timestamp(tmp_path, write_cache):
    """Q76. Force all four rewrites into one second, including with bytecode enabled for the reader."""
    (tmp_path / "same_tick.py").write_text("""
from pathlib import Path
import os

write = Path.write_text

def fixed(file, *args, **kwargs):
    result = write(file, *args, **kwargs)
    if file.name == "test_sample.py" and file.parent.name == "tests" and file.parent.parent.parent.name == "tree":
        os.utime(file, (1700000000, 1700000000))
    return result

Path.write_text = fixed
""", encoding="utf-8")
    env = environment()
    env.update(PYTHONPATH=os.pathsep.join((str(tmp_path), str(ROOT))))
    env.pop("PYTHONPYCACHEPREFIX", None)
    if write_cache:
        env.pop("PYTHONDONTWRITEBYTECODE", None)
    else:
        env["PYTHONDONTWRITEBYTECODE"] = "1"
    base = tmp_path / "cases"
    job = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "same_tick",
         "--basetemp", str(base), "--tb=short", SKIP_WORDS],
        env=env, cwd=ROOT, capture_output=True, encoding="utf-8",
    )
    assert job.returncode == 0, job.stdout + job.stderr
    assert "1 passed" in job.stdout


def failure(tmp_path, use_record):
    source = tmp_path / "test_state.py"
    # The sample ends as the training waits of the anomaly lane do.
    source.write_text("""
import pytest
pytest.register_assert_rewrite("backend.tests.training_end")
from backend.tests.training_end import require_done

def test_job():
    done = dict(cancel=dict(exitConfirmed=True, requested=False, reservationReleased=True),
                createdAt='synthetic', createdBy='fixture', device='cpu', error='synthetic cause',
                id='example', model='example', state='failed', steps=1)
    require_done(done)
""", encoding="utf-8")
    command = [sys.executable, "-m", "pytest", "-q", "-rfEs", "--tb=short", "-p", "no:cacheprovider"]
    if use_record:
        command += ["-p", "scripts.ci.record", "--record", "out.xml"]
    job = subprocess.run([*command, source.name], cwd=tmp_path, env=dict(environment(), PYTHONPATH=str(ROOT)),
                         capture_output=True, encoding="utf-8")
    assert job.returncode == 1 and "assert 'failed' == 'done'" in job.stdout
    return next(line for line in job.stdout.splitlines() if line.startswith("E   AssertionError:"))


def test_filter_leaves_the_failure_summary_alone(tmp_path):
    plain = failure(tmp_path, False)
    assert plain == failure(tmp_path, True) == record.public(plain)
    assert "<path>" not in plain


def test_training_error_visible_in_quiet_output(tmp_path):
    line = failure(tmp_path, True)
    if "synthetic cause" not in line:
        assert "'device': 'cpu', ...}" in line
        raise Unnoticed(line)


@pytest.mark.xfail(strict=True, raises=Unnoticed, reason="Q78 Parameter IDs preserve even a whole synthetic account name")
def test_account_in_parameter_id(tmp_path):
    (tmp_path / "test_value.py").write_text("""
import getpass
import pytest
getpass.getuser = lambda: 'synthetic-person'
@pytest.mark.parametrize('account', [getpass.getuser()])
def test_display(account):
    pytest.skip('missing ' + account)
""", encoding="utf-8")
    job = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "scripts.ci.record",
         "--record", "out.xml", "test_value.py"],
        cwd=tmp_path, env=dict(environment(), PYTHONPATH=str(ROOT)), capture_output=True,
    )
    assert job.returncode == 0
    row = ET.parse(tmp_path / "out.xml").find("test")
    assert row.get("why") == "missing <user>"
    if any("synthetic-person" in row.get(key, "") for key in ("name", "ids")):
        raise Unnoticed("The reason hides the account, the ID does not")
