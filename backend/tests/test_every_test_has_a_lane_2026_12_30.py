"""No test of the tree is skipped in every lane, however it says what it needs. ``scripts/ci/nowhere.py`` tells how that
is computed and what it cannot see."""
import re
import sys
from pathlib import Path

import pytest

from scripts.ci import nowhere, suite

ROOT = Path(__file__).parents[2]
ENGINE = "MODU_" + "GETITUNE_PYTHON"
SKIPS = f"    if not os.getenv('{ENGINE}'): pytest.skip('engine')\n"
MADE = "import os, pytest\ndef made():\n  @pytest.fixture(autouse=True)\n  def engine():\n  " + SKIPS + "  return engine\nneeded = made()\n"
BODY = "def test_body(): pass\n"


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the lanes run on Linux")
def test_every_test_runs_in_some_lane():
    assert nowhere.nowhere() == [], "let scripts/ci/suite.py find its lane, or write it down. " + nowhere.PROOF


def test_the_variables_of_a_lane_are_those_of_its_hosted_job():
    jobs = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    for name in (ENGINE, "MODU_" + "ANOMALY_PYTHON", "MODU_" + "ANOMALY_WEIGHTS", "MV_SAM_" + "COLD_CPU_PYTHON", "MV_SAM_" + "COLD_MODELS"):
        assert re.search(rf"^\s+{name}: \S", jobs, re.M), name


@pytest.mark.parametrize("conftest, source, told", [
    # Discovery does not see this one: the fixture is the answer of a function.
    (MADE, BODY, ("made", "needs the engine lane")),
    ("", "import pytest\n@pytest.mark.skipif(True, reason='nobody')\n" + BODY, ("test_body", "nobody")),
    ("", "import pytest\npytest.skip('gone', allow_module_level=True)\n" + BODY, ("the whole file", "gone")),
    ("import pytest\n@pytest.fixture\ndef size(): pytest.skip('no')\n", "def test_body(size): pass\n", ("size", "the fixture skips")),
    ("", "import os, pytest\ndef test_body():\n    if not os.getenv('MV_" + "NEW'): pytest.skip('no')\n", ("test_body", "asks for MV_NEW")),
    ("import os, pytest\ndef pytest_runtest_setup(item):\n    if not os.getenv('MV_" + "NEW'): pytest.skip('no')\n", BODY,
     ("pytest_runtest_setup", "asks for MV_NEW")),
    ("import os, pytest\n@pytest.fixture(autouse=True)\ndef engine():\n" + SKIPS, BODY, None),
    ("", f"import os, pytest\n@pytest.mark.skipif(not os.getenv('{ENGINE}'), reason='engine')\n" + BODY, None),
    ("", "import pytest\n@pytest.mark.skipif(True, reason='this machine has the command')\n" + BODY, None),
    ("", BODY, None),
    ("", "import unittest\nclass TestIt(unittest.TestCase):\n    def test_body(self):\n        self.skipTest('no')\n",
     ("test_body", "always skips: self.skipTest('no')")),
    ("", "import pytest\ndef test_body(tmp_path):\n    with open(__file__):\n        pytest.skip('no')\n", ("test_body", "always skips: pytest.skip('no')")),
    ("", "import pytest\ndef test_body():\n    with pytest.raises(BaseException):\n        pytest.skip('no')\n", None),
    ("", "import shutil, pytest\ndef test_body():\n    if not shutil.which('no-such-tool'):\n        pytest.skip('no')\n", None),   # the joined result tells
], ids=["made", "mark", "module", "fixture", "variable", "hook", "found fixture", "found mark", "written down", "plain", "case",
        "with", "caught", "a tool"])
def test_what_no_lane_runs_is_told(tmp_path, conftest, source, told):
    folder = tmp_path / "backend/tests"
    folder.mkdir(parents=True)
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    for name, text in {"__init__.py": "", "conftest.py": conftest, "test_use.py": source}.items():
        (folder / name).write_text(text, encoding="utf-8")
    assert nowhere.nowhere(tmp_path, processes=1) == ([("backend/tests/test_use.py", *told)] if told else [])
    assert (suite.discover("engine", tmp_path) == []) is (told is not None or ENGINE not in conftest + source)
