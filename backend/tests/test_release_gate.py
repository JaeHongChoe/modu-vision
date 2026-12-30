"""T1 of docs/rebuild/design-release-locks-2026-12-23.md: the two values ship closed, and nothing the product offers opens
one of them.

The guarantee covers the ways of starting that the product offers. It does not cover a person who edits the installed
files or the memory of a running process, and the scan reads syntax: code that hides the name on purpose (built from
pieces) is not found."""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / "backend/release_gate.py"
VALUES = ("LINE", "AUTOMATIC_PASS")
QUESTIONS = ("line", "automatic_pass")
TEXTS = {
    "LINE_CODE": "line_not_offered",
    "LINE_MESSAGE": "이번 버전은 라인 연동을 제공하지 않습니다.",
    "AUTOMATIC_PASS_CODE": "automatic_pass_not_offered",
    "AUTOMATIC_PASS_MESSAGE": "이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다.",
}
# Start scripts of the installation and of the earlier local application that are not Python.
START_SCRIPTS = ("scripts/local-web.cjs", "scripts/studio-cli.cjs", "src/main/supervisor.ts")
START_PYTHON = ("scripts/frozen_backend_entry.py", "scripts/build_backend_binary.py", "scripts/bootstrap_env.py")
# The one product file that names test files: a command run by hand (nothing in the tree calls it) runs these five in a
# process of its own (pytest) to qualify the assistant's sandbox. The server takes ``qualified`` from it, which only compares a stored fingerprint.
QUALIFIES = "backend/assistant/subscription/qualification.py"
QUALIFYING_TESTS = {f"backend/tests/test_assistant_{name}.py" for name in (
    "codex_tools", "codex_mcp", "subscription_launch", "codex_permissions", "subscription_sandbox")}
NAMES_GATE = re.compile(r"(?<![A-Za-z0-9_])release_gate(?![A-Za-z0-9_])")
NAMES_TESTS = re.compile(r"backend[./]tests|integrations[./]tests|(?<![A-Za-z0-9_])conftest(?![A-Za-z0-9_])|web/e2e")


# ---------------------------------------------------------------- the file itself

def test_the_file_holds_two_closed_values_the_texts_and_the_two_questions_and_nothing_else():
    body = ast.parse(GATE.read_text(encoding="utf-8")).body
    assert isinstance(body[0], ast.Expr) and isinstance(body[0].value.value, str)
    constants, functions = {}, {}
    for node in body[1:]:
        if isinstance(node, ast.FunctionDef):
            assert node.name not in functions and not node.decorator_list
            functions[node.name] = node
            continue
        assert isinstance(node, ast.Assign) and len(node.targets) == 1, ast.dump(node)
        name = node.targets[0].id
        assert name not in constants and isinstance(node.value, ast.Constant), name
        constants[name] = node.value.value
    assert constants == {"LINE": False, "AUTOMATIC_PASS": False, **TEXTS}
    assert all(constants[name] is False for name in VALUES)
    assert tuple(functions) == QUESTIONS
    for question, value in zip(QUESTIONS, VALUES):
        node = functions[question]
        assert ast.unparse(node.args) == ""
        assert [ast.unparse(line) for line in node.body[1:]] == [f"return globals().get('{value}') is True"]


# ---------------------------------------------------------------- what a process answers

def answers(change="", *, env=None, argv=()):
    """The two answers, asked three times each, in a process of its own that ran ``change`` first."""
    code = ("import json\nfrom backend import release_gate as gate\n" + change +
            "\nprint(json.dumps([[gate.line(), gate.automatic_pass()] for _ in range(3)]))")
    done = subprocess.run([sys.executable, "-c", code, *argv], cwd=ROOT, env={**os.environ, **(env or {})},
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    first, *rest = json.loads(done.stdout)
    assert all(again == first for again in rest), "repeated reads differ"
    return first


def test_both_are_closed_as_shipped():
    assert answers() == [False, False]


def test_each_value_opens_only_its_own_answer():
    assert answers("gate.LINE = True") == [True, False]
    assert answers("gate.AUTOMATIC_PASS = True") == [False, True]


def test_the_answer_is_read_at_the_time_of_the_call():
    assert answers("gate.LINE = True\nassert gate.line()\ngate.LINE = False") == [False, False]


@pytest.mark.parametrize("change", ["del gate.{0}", *(f"gate.{{0}} = {value}" for value in (
    "None", "0", "1", "1.0", "'True'", "'true'", "'1'", "[True]", "(True,)", "object()"))])
def test_a_missing_or_malformed_value_is_closed(change):
    assert answers("\n".join(change.format(name) for name in VALUES)) == [False, False]


def test_no_environment_variable_and_no_argument_opens_a_value():
    names = [prefix + name for name in VALUES for prefix in (
        "", "MV_", "MODU_", "MODU_VISION_", "VISION_AI_STUDIO_", "RELEASE_GATE_", "MV_RELEASE_GATE_", "MV_ENABLE_")]
    argv = [f"--{name.lower().replace('_', '-')}" for name in VALUES] + [f"{name}=True" for name in VALUES]
    for value in ("1", "true", "True"):
        env = {spelled: value for name in names for spelled in (name, name.lower())}
        assert answers(env=env, argv=argv) == [False, False]


# ---------------------------------------------------------------- what the product code does with it

def misuse(source):
    """What the source does with the release gate other than asking one of the two questions inside a function or
    reading a code or a sentence: one line of text per finding."""
    found, docstrings = [], set()

    def visit(node, parent, grand, running):
        def says(what):
            found.append(f"{getattr(node, 'lineno', 0)}: {what}")

        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            head = node.body[0]
            if isinstance(head, ast.Expr) and isinstance(head.value, ast.Constant):
                docstrings.add(id(head.value))
        if isinstance(node, ast.Import) and any(a.name.split(".")[-1] == "release_gate" for a in node.names):
            says("imported by its dotted name")
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[-1] == "release_gate":
                says("a name is copied out of the module")
            if any(a.name == "release_gate" and a.asname not in (None, "release_gate") for a in node.names):
                says("imported under another name")
        elif isinstance(node, ast.Attribute) and node.attr == "release_gate":
            says("reached through its package")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            if NAMES_GATE.search(node.value):
                says("named in a string")
        elif isinstance(node, ast.Name) and node.id == "release_gate":
            attribute = parent.attr if isinstance(parent, ast.Attribute) else None
            if not isinstance(node.ctx, ast.Load) or attribute is None or not isinstance(parent.ctx, ast.Load):
                says("assigned, passed on or given another name")
            elif attribute in QUESTIONS:
                if not (isinstance(grand, ast.Call) and grand.func is parent and not grand.args and not grand.keywords):
                    says("a question is passed on instead of asked")
                elif not running:
                    says("asked once, when the module is loaded")
            elif attribute not in TEXTS:
                says(f"reads or uses {attribute}")
        inside = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
        for field, value in ast.iter_fields(node):
            for child in value if isinstance(value, list) else [value]:
                if isinstance(child, ast.AST):
                    visit(child, node, parent, running or (inside and field == "body"))

    visit(ast.parse(source), None, None, False)
    return found


def uses_tests(source):
    """Where the source imports or names test code."""
    found, tree = [], ast.parse(source)
    docstrings = {id(node.body[0].value) for node in ast.walk(tree)
                  if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body
                  and isinstance(node.body[0], ast.Expr)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            named = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            named = [f"{node.module or ''}.{a.name}" for a in node.names]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            if NAMES_TESTS.search(node.value):
                found.append(f"{node.lineno}: names test code")
            continue
        else:
            continue
        if any({"tests", "conftest"} & set(name.split(".")) for name in named):
            found.append(f"{node.lineno}: imports test code")
    return found


def product_python():
    """Python of the product: the server, the programs of the line, the installation and the start scripts."""
    files = [ROOT / name for name in START_PYTHON]
    for folder in ("backend", "integrations", "deploy"):
        files += [path for path in (ROOT / folder).rglob("*.py")
                  if not {"tests", "site-packages", "node_modules", "__pycache__"} & set(path.relative_to(ROOT).parts)
                  and not any(part.startswith(".") for part in path.relative_to(ROOT).parts)
                  and path.name != "conftest.py"]
    files += [path for path in (ROOT / "deploy").rglob("*")
              if path.is_file() and not path.suffix and path.read_bytes()[:64].split(b"\n")[0].endswith(b"python3")]
    return sorted(set(files) - {GATE})


def shell_and_node():
    """The other start scripts: everything under deploy/ that is not Python, and the starters outside it."""
    python = set(product_python())
    files = [path for path in (ROOT / "deploy").rglob("*") if path.is_file() and path not in python
             and "__pycache__" not in path.parts]
    return sorted(files + [ROOT / name for name in START_SCRIPTS])


def relative(path):
    return path.relative_to(ROOT).as_posix()


def test_the_product_only_asks_and_never_sets_copies_or_renames():
    files = product_python()
    names = {relative(path) for path in files}
    # The scan sees what it is about: the server, the line programs, the installation, a Python file without a suffix.
    assert {"backend/team_server.py", "backend/main.py", "backend/web.py", "backend/api/v2/line_keys.py",
            "backend/api/v2/pass_invariant.py", "backend/team_upgrade_precheck.py", "integrations/gateway/gateway.py",
            "integrations/python/modu_line/__init__.py", "deploy/check-workers", "deploy/offline/health.py",
            *START_PYTHON} <= names, sorted(names)[:20]
    # Development tools under scripts/ may use test code, but they do not touch the values either.
    tools = [path for path in (ROOT / "scripts").rglob("*.py") if "tests" not in path.relative_to(ROOT).parts]
    found = {relative(path): misuse(path.read_text(encoding="utf-8")) for path in sorted({*files, *tools})}
    assert {name: what for name, what in found.items() if what} == {}


def test_no_product_or_start_code_calls_test_code():
    found = {relative(path): uses_tests(path.read_text(encoding="utf-8")) for path in product_python()}
    assert {name for name, what in found.items() if what} == {QUALIFIES}, {n: w for n, w in found.items() if w}
    tree = ast.parse((ROOT / QUALIFIES).read_text(encoding="utf-8"))
    named = [node.value for node in ast.walk(tree)
             if isinstance(node, ast.Constant) and isinstance(node.value, str) and NAMES_TESTS.search(node.value)]
    assert sorted(named) == sorted(QUALIFYING_TESTS) and len(found[QUALIFIES]) == len(named)
    assert not [name for name in QUALIFYING_TESTS if NAMES_GATE.search((ROOT / name).read_text(encoding="utf-8"))]
    # Only its own command runs them: product code imports nothing but ``qualified``.
    imports = {(relative(path), a.name) for path in product_python() for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
               if isinstance(node, (ast.Import, ast.ImportFrom)) for a in node.names
               if "qualification" in (*(getattr(node, "module", None) or "").split("."), *a.name.split("."))}
    assert imports == {("backend/assistant/subscription/connections.py", "qualified")}


def test_no_other_start_script_names_the_gate_or_test_code():
    files = shell_and_node()
    assert {"deploy/run", "deploy/install", "deploy/upgrade", "deploy/offline/start", "deploy/offline/build",
            "deploy/modu-team.service", *START_SCRIPTS} <= {relative(path) for path in files}
    texts = {relative(path): path.read_text(encoding="utf-8", errors="replace") for path in files}
    assert [name for name, text in texts.items() if NAMES_GATE.search(text) or NAMES_TESTS.search(text)] == []


IMPORT = "from backend import release_gate\n"


@pytest.mark.parametrize("source", [
    IMPORT + "release_gate.LINE = True",
    IMPORT + "release_gate.AUTOMATIC_PASS |= True",
    IMPORT + "del release_gate.LINE",
    IMPORT + "def f():\n    return release_gate.LINE",
    IMPORT + "OPEN = release_gate.line()",
    IMPORT + "def f(open=release_gate.line()):\n    return open",
    IMPORT + "class C:\n    open = release_gate.automatic_pass()",
    IMPORT + "f = release_gate.line",
    IMPORT + "def f():\n    return release_gate.line(True)",
    IMPORT + "gate = release_gate\ngate.LINE = True",
    IMPORT + "setattr(release_gate, 'LINE', True)",
    IMPORT + "vars(release_gate)['LINE'] = True",
    IMPORT + "def f():\n    release_gate.__dict__.update(LINE=True)",
    IMPORT + "release_gate.line = lambda: True",
    IMPORT + "for release_gate in (): pass",
    "from backend import release_gate as gate",
    "from .. import release_gate as gate",
    "import backend.release_gate",
    "import backend.release_gate as gate",
    "import backend\nbackend.release_gate.LINE = True",
    "from backend.release_gate import LINE",
    "from backend.release_gate import *",
    "from .release_gate import line",
    "import importlib\nimportlib.import_module('backend.release_gate').LINE = True",
    "import sys\nsys.modules['backend.release_gate'].LINE = True",
    "import runpy\nrunpy.run_path('backend/release_gate.py')",
    "exec('from backend import release_gate; release_gate.LINE = True')",
])
def test_the_scan_finds_every_planted_misuse(source):
    assert misuse(source), source


@pytest.mark.parametrize("source", [
    IMPORT + "def f():\n    if not release_gate.line():\n        return release_gate.LINE_CODE",
    IMPORT + "f = lambda: release_gate.automatic_pass()",
    IMPORT + "MESSAGES = {release_gate.AUTOMATIC_PASS_CODE: release_gate.AUTOMATIC_PASS_MESSAGE}",
    '"""See backend/release_gate.py."""\nLINE = "line:"\nname = "distribution_release_gate"',
])
def test_the_scan_accepts_the_uses_that_are_meant(source):
    assert misuse(source) == []


@pytest.mark.parametrize("source", [
    "from backend.tests import helpers",
    "from backend.tests.test_team_server import team",
    "from . import tests",
    "import backend.conftest",
    "def f():\n    from backend import conftest",
    "import runpy\nrunpy.run_module('backend.tests.opened')",
    "command = ['python', 'web/e2e-line/serve_opened.py']",
])
def test_the_scan_finds_planted_test_code(source):
    assert uses_tests(source), source


@pytest.mark.usefixtures("opened_release")
def test_one_that_closes_the_opened_values_itself(monkeypatch):
    from backend import release_gate

    monkeypatch.setattr(release_gate, "LINE", False)
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)


def test_leaves_the_next_one_on_the_shipped_values():
    """``monkeypatch`` is undone after ``opened_release`` and puts the opened values back. The two run in this order."""
    from backend import release_gate

    assert (release_gate.LINE, release_gate.AUTOMATIC_PASS) == (False, False)
