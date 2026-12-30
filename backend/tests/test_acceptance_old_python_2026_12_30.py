"""The acceptance scripts are read by the oldest python3 of the hosted machines (Ubuntu 22.04: 3.10), not only by ours.

One line for Python 3.11 kept the receiver of the customer journey from starting, on that machine alone."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest

FOLDER = Path(__file__).parents[2] / "scripts/acceptance"
READ = "import sys; [compile(open(name, encoding='utf-8').read(), name, 'exec') for name in sys.argv[1:]]"


@pytest.fixture(scope="module")
def oldest():
    tools = Path(os.environ.get("RUNNER_TOOL_CACHE", "/opt/hostedtoolcache")) / "Python"
    found = shutil.which("python3.10") or next((str(file) for file in sorted(tools.glob("3.10.*/x64/bin/python3.10"))), None)
    if found is None:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            pytest.fail("this hosted machine has no Python 3.10: nothing proves that Ubuntu 22.04 can read the scripts")
        pytest.skip("no Python 3.10 here")
    return found


def read(python, *files):
    return subprocess.run([python, "-I", "-c", READ, *map(str, files)], capture_output=True, text=True, timeout=60)


def test_every_acceptance_script_is_read_by_the_oldest_python(oldest):
    files = sorted(FOLDER.glob("*.py"))
    assert FOLDER / "customer_api.py" in files
    for file in files:
        done = read(oldest, file)
        assert done.returncode == 0, done.stderr


def test_the_line_that_stopped_the_receiver_is_found(oldest, tmp_path):
    (tmp_path / "a.py").write_text('says[*place, "OK"] = 1\n', encoding="utf-8")
    assert "SyntaxError" in read(oldest, tmp_path / "a.py").stderr


def test_the_receiver_starts_with_it(oldest, tmp_path):
    """Its imports too: the machine's python3 has none of the product's packages. It ends at an address
    that no machine has."""
    done = subprocess.run([oldest, "-I", str(FOLDER / "customer_api.py"), "listen", str(tmp_path), "192.0.2.1"],
                          capture_output=True, text=True, timeout=60)
    assert "in listen" in done.stderr and "Cannot assign requested address" in done.stderr


def test_the_journey_says_which_line_cannot_be_read_and_stops(tmp_path):
    """The function of customer_life.sh, with a script that no python reads."""
    text = (FOLDER / "customer_life.sh").read_text(encoding="utf-8")
    function = text[text.index("readable() {"):text.index("\ncertificate() {")]
    folder = tmp_path / "scripts/acceptance"
    folder.mkdir(parents=True)
    (folder / "customer_api.py").write_text("fine = 1\nsays[ = 2\n", encoding="utf-8")
    script = f'set -euo pipefail\nsrc={tmp_path}\nfail() {{ echo "FAILED $*"; }}\n{function}\nreadable\necho went on\n'
    done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 1 and "went on" not in done.stdout
    assert "cannot read customer_api.py line 2: says[ = 2" in done.stdout
    (folder / "customer_api.py").write_text("fine = 1\n", encoding="utf-8")
    assert subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60).stdout == "went on\n"
    assert text.index("\nreadable\n") < text.index("\nfirst_day\n")
