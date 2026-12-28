"""No page, paper, mail or file may show a clock of its own (design-time-basis, section 5.3).

This test reads the syntax tree of ``backend/`` and the ``date`` calls of ``deploy/``. A time a person reads goes through
``backend/site_time.py``. What does not yet, or never will, stands in ``docs/rebuild/site-time-exceptions.json`` with
its file, its function and one reason. A new place fails, and so does an entry that has no place any more, so the list
only shrinks. The pages are read by the ESLint rule ``web/eslint.site-time.js`` with the same list.
"""
import ast
import json
from pathlib import Path
import re

import pytest

ROOT = Path(__file__).resolve().parents[2]
SHARED = "backend/site_time.py"
EXCEPTIONS = json.loads((ROOT / "docs/rebuild/site-time-exceptions.json").read_text(encoding="utf-8"))["exceptions"]
FORMATTED = re.compile(r"%[-#]?[YymdHIMSjBbpcxX]")
PARTS = {"year", "month", "day", "hour", "minute", "second"}


def _names(tree):
    """What this file calls the modules and classes in question: {local name: "time", "datetime.datetime", ...}."""
    names = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for item in node.names:
                if item.name in ("time", "datetime", "zoneinfo"):
                    names[item.asname or item.name] = item.name
        elif isinstance(node, ast.ImportFrom) and node.module in ("time", "datetime", "zoneinfo"):
            for item in node.names:
                names[item.asname or item.name] = f"{node.module}.{item.name}"
    return names


def _called(func, names):
    """The full name of a called function as far as the imports tell it, otherwise ``?.name``."""
    if isinstance(func, ast.Name):
        return names.get(func.id, func.id)
    if isinstance(func, ast.Attribute):
        owner = _called(func.value, names) if isinstance(func.value, (ast.Name, ast.Attribute)) else "?"
        # Another module's ``time`` or ``datetime`` (``routes.time.strftime``) is the same module or class.
        owner = {"?.time": "time", "?.datetime": "datetime.datetime"}.get(owner, owner)
        known = owner in ("time", "datetime", "zoneinfo") or owner.startswith(("time.", "datetime.", "zoneinfo."))
        return f"{owner if known else '?'}.{func.attr}"
    return "?"


def _forbidden(node, names):
    if isinstance(node, ast.FormattedValue):
        spec = node.format_spec.values if node.format_spec is not None else ()
        formatted = FORMATTED.search("".join(part.value for part in spec if isinstance(part, ast.Constant)))
        parts = any(isinstance(part, ast.Attribute) and part.attr in PARTS for part in ast.walk(node.value))
        return "a time formatted inside an f-string" if formatted or parts else None
    if not isinstance(node, ast.Call):
        return None
    name = _called(node.func, names)
    # A zone that is None is the zone of the host, as if nothing were given.
    given = sum(not (isinstance(value, ast.Constant) and value.value is None)
                for value in (*node.args, *(keyword.value for keyword in node.keywords)))
    last = name.rsplit(".", 1)[-1]
    if last == "astimezone" and not given:
        return "astimezone() in the zone of the host"
    if name in ("datetime.datetime.now", "datetime.datetime.today", "datetime.date.today") and not given:
        return f"{last}() in the zone of the host"
    if name in ("datetime.datetime.fromtimestamp", "datetime.date.fromtimestamp") and given < 2:
        return "fromtimestamp() in the zone of the host"
    if name in ("datetime.datetime.utcnow", "datetime.datetime.utcfromtimestamp"):
        return f"{last}() without its zone"
    if name in ("time.localtime", "time.mktime", "time.ctime", "time.asctime"):
        return f"{name}()"
    if name == "time.strftime":
        utc = len(node.args) > 1 and isinstance(node.args[1], ast.Call) \
            and _called(node.args[1].func, names) == "time.gmtime"
        return None if utc else "time.strftime() of a time that is not gmtime()"
    if last == "format":
        words = " ".join(part.value for part in ast.walk(node)
                         if isinstance(part, ast.Constant) and isinstance(part.value, str))
        written = name == "format" or re.search(r"\{[^{}]*:[^{}]*" + FORMATTED.pattern, words)
        return "a time formatted by format()" if written and FORMATTED.search(words) else None
    if last == "strftime":
        return "strftime() of a datetime"
    if name == "zoneinfo.ZoneInfo":
        return "ZoneInfo()"
    return None


def places(source):
    """[(function, line, what)] of one Python source. A method is ``Class.method``; outside a function: ``<module>``."""
    tree = ast.parse(source)
    names, found = _names(tree), []

    def visit(node, inside):
        for child in ast.iter_child_nodes(node):
            deeper = inside
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                deeper = (*inside, child.name)
            what = _forbidden(child, names)
            if what:
                found.append((".".join(deeper) or "<module>", child.lineno, what))
            visit(child, deeper)

    visit(tree, ())
    return found


# ``date`` as a command: at the beginning of a line or behind ``$(``, a backtick, a pipe, ``;``, ``&`` or ``(``.
DATE = re.compile(r"(?:^|[`|;&(])\s*date\b(?P<rest>[^\n)`|;&]*)")


def shell_places(source):
    found = []
    for number, line in enumerate(source.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        for call in DATE.finditer(line):
            rest = call["rest"]
            if rest.lstrip().startswith(("=", "+=")):  # a variable named date
                continue
            utc = re.search(r"(^|\s)(-\w*u\w*|--utc|--universal)\b", rest)
            if not utc and not re.match(r"\s+[\"']?\+%s[\"']?\s*$", rest):
                found.append(("<script>", number, "date in the zone of the host"))
    return found


def _python_files():
    for path in sorted((ROOT / "backend").rglob("*.py")):
        name = path.relative_to(ROOT).as_posix()
        if "/tests/" not in name and name not in (SHARED, "backend/conftest.py"):
            yield name, path


def _scripts(root=ROOT):
    """The shell files of ``deploy/``. A file that others source has no ``#!``, so only another interpreter leaves."""
    for path in sorted((root / "deploy").rglob("*")):
        if path.is_file() and path.suffix in ("", ".sh", ".bash"):
            text = path.read_text(encoding="utf-8")
            first = text.partition("\n")[0]
            if not first.startswith("#!") or re.search(r"\b(ba|da|k|z)?sh\b", first):
                yield path.relative_to(root).as_posix(), text


def _function_source(source, function):
    tree = ast.parse(source)
    node = tree
    for part in () if function == "<module>" else function.split("."):
        node = next((n for n in ast.walk(node) if getattr(n, "name", None) == part
                     and isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))), None)
        if node is None:
            return None
    return source if node is tree else ast.get_source_segment(source, node)


def _entries(prefix, *, code):
    return [e for e in EXCEPTIONS if e["file"].startswith(prefix) and ("code" in e) is code]


def test_every_time_a_person_reads_goes_through_the_shared_functions():
    found = {}
    for name, path in _python_files():
        for function, line, what in places(path.read_text(encoding="utf-8")):
            found.setdefault((name, function), []).append(f"{name}:{line} {function}: {what}")
    for name, text in _scripts():
        for function, line, what in shell_places(text):
            found.setdefault((name, function), []).append(f"{name}:{line}: {what}")
    allowed = {(e["file"], e["function"]) for e in _entries(("backend/", "deploy/"), code=False)}
    new = [line for key, lines in found.items() if key not in allowed for line in lines]
    assert not new, "Use backend/site_time.py, or name the place and its reason in the list:\n" + "\n".join(new)
    gone = sorted(allowed - set(found))
    assert not gone, f"These entries have no place any more; remove them from the list: {gone}"


def test_the_places_no_syntax_shows_are_still_there():
    """Names with a time in them, a bound cut in UTC, a file name: the later batches find them by their code."""
    gone = []
    for entry in _entries("backend/", code=True):
        path = ROOT / entry["file"]
        source = _function_source(path.read_text(encoding="utf-8"), entry["function"]) if path.is_file() else None
        if source is None or entry["code"] not in source:
            gone.append((entry["file"], entry["function"], entry["code"]))
    assert not gone, f"Repaired or moved? Remove or correct these entries: {gone}"


def test_the_list_is_well_formed():
    keys = [(e["file"], e["function"], e.get("code")) for e in EXCEPTIONS]
    assert len(keys) == len(set(keys))
    for entry in EXCEPTIONS:
        assert set(entry) <= {"file", "function", "code", "batch", "reason"}
        assert entry["batch"] in (2, 3, 4, 5, 6, "stays"), entry
        assert len(entry["reason"]) > 20, entry
        assert entry["file"].startswith(("backend/", "deploy/", "web/src/")), entry


FORBIDDEN = [
    "from datetime import datetime\nmoment.astimezone()",
    "from datetime import datetime\ndatetime.now()",
    "import datetime\ndatetime.datetime.now()",
    "from datetime import datetime as dt\ndt.now()",
    "from datetime import datetime\ndatetime.today()",
    "from datetime import date\ndate.today()",
    "from datetime import datetime\ndatetime.fromtimestamp(5)",
    "import time\ntime.localtime()",
    "import time as clock\nclock.localtime(5)",
    "from time import localtime\nlocaltime()",
    "import time\ntime.mktime(parts)",
    "import time\ntime.ctime()",
    "import time\ntime.strftime('%H:%M')",
    "import time\ntime.strftime('%H:%M', parts)",
    "moment.strftime('%Y')",
    "from datetime import datetime, timezone\ndatetime.now(timezone.utc).strftime('%Y')",
    "f'{moment:%Y-%m-%d}'",
    "from backend.api import routes\nroutes.time.strftime('%H:%M')",
    "from backend.api import routes\nroutes.datetime.now()",
    "from zoneinfo import ZoneInfo\nZoneInfo('Asia/Seoul')",
    "import zoneinfo\nzoneinfo.ZoneInfo('Asia/Seoul')",
    "from datetime import datetime\ndatetime.now(None)",
    "from datetime import datetime\ndatetime.now(tz=None)",
    "moment.astimezone(None)",
    "moment.astimezone(tz=None)",
    "from datetime import datetime\ndatetime.fromtimestamp(5, None)",
    "from datetime import datetime\ndatetime.fromtimestamp(5, tz=None)",
    "from datetime import datetime\ndatetime.utcnow()",
    "import datetime\ndatetime.datetime.utcfromtimestamp(5)",
    "f'{moment.hour}'",
    "f'{moment.hour:02d}'",
    "f'{moment.minute // 15 * 15:02d}'",
    "'{:%H}'.format(moment)",
    "'{0:%Y-%m-%d} {1}'.format(moment, name)",
    "format(moment, '%H:%M')",
]
ALLOWED = [
    "import time\ntime.strftime('%Y%m%dT%H%M%SZ', time.gmtime())",
    "import time\ntime.strftime('%Y', time.gmtime(5))",
    "from backend.api import routes\nroutes.time.strftime('%H:%M', routes.time.gmtime())",
    "import time\ntime.time() - time.monotonic()",
    "from datetime import datetime, timezone\ndatetime.now(timezone.utc)",
    "from datetime import datetime, timezone\ndatetime.now(tz=timezone.utc).isoformat()",
    "from datetime import datetime, timezone\ndatetime.fromtimestamp(5, timezone.utc)",
    "from datetime import datetime, timezone\ndatetime.fromtimestamp(5, tz=timezone.utc)",
    "from datetime import timezone\nmoment.astimezone(timezone.utc)",
    "moment.isoformat()",
    "self.now()",
    "accounts.now()",
    "today()",
    "f'{share:.1%} {count:,}'",
    "'{:.1%} of {}'.format(share, count)",
    "format(share, '.1%')",
    "f'{hour} {settings.days}'",
    "from backend import site_time\nsite_time.text(moment)",
]


@pytest.mark.parametrize("source", FORBIDDEN)
def test_the_guard_sees_every_forbidden_form(source):
    assert len(places(source)) == 1


@pytest.mark.parametrize("source", ALLOWED)
def test_the_guard_leaves_durations_numbers_and_machine_instants_alone(source):
    assert places(source) == []


def test_the_guard_names_the_function_a_place_stands_in():
    source = "class Mail:\n    def sent(self):\n        def inner():\n            return moment.astimezone()\nmoment.strftime('%Y')\n"
    assert [(function, line) for function, line, _ in places(source)] == [("Mail.sent.inner", 4), ("<module>", 5)]


@pytest.mark.parametrize("line,seen", [
    ("stamp=$(date +%Y%m%d)", 1), ("date", 1), ("echo `date`", 1), ("x=$(date '+%F %T')", 1), ("true; date +%H", 1),
    ("stamp=$(date -u +%Y%m%dT%H%M%SZ)", 0), ("x=$(date --utc +%F)", 0), ("start=$(date +%s)", 0), ("# date +%F", 0),
    ("date=$1", 0), ("echo \"up to date\"", 0), ("update date-range", 0), ("openssl x509 -checkend 5", 0),
])
def test_the_guard_reads_the_date_calls_of_the_scripts(line, seen):
    assert len(shell_places(line)) == seen


def test_the_guard_reads_sourced_shell_files_without_an_interpreter_line(tmp_path):
    """A file such as the lock of the installation is sourced by the others and tells a person when it began."""
    deploy = tmp_path / "deploy"
    (deploy / "offline").mkdir(parents=True)
    sourced = ("# Sourced by deploy/install.\n"
               "printf '%s · 시작 %s\\n' \"$0\" \"$(date '+%Y-%m-%d %H:%M:%S')\" > lock.log\n")
    (deploy / "sourced").write_text(sourced, encoding="utf-8")
    (deploy / "offline" / "shared.sh").write_text(sourced, encoding="utf-8")
    (deploy / "command").write_text("#!/usr/bin/env bash\ndate +%H\n", encoding="utf-8")
    (deploy / "other").write_text("#!/usr/bin/env python3\ndate = 5\n", encoding="utf-8")
    seen = {name: [line for _, line, _ in shell_places(text)] for name, text in _scripts(tmp_path)}
    assert seen == {"deploy/command": [2], "deploy/offline/shared.sh": [2], "deploy/sourced": [2]}
