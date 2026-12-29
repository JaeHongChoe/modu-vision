"""The values of backend/release_gate.py for a child process of a test: it does not inherit what ``opened_release`` set."""
from backend import release_gate


def opening(opened=None):
    """The first lines of the code of a child process. It gets the values this process has now, or ``opened`` for both: a
    fixture that lives longer than one test is made before ``opened_release``, and asks the run (``by_name``)."""
    line, by_itself = (release_gate.LINE, release_gate.AUTOMATIC_PASS) if opened is None else (opened, opened)
    return (f"from backend import release_gate\nrelease_gate.LINE, release_gate.AUTOMATIC_PASS = {bool(line)}, "
            f"{bool(by_itself)}\n")


def by_name(request):
    """Whether ``opened_release`` opens anything in this run."""
    return not request.config.getoption("--shipped-release")
