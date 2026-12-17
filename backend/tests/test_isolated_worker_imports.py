"""Training workers run isolated (``python -I`` with only backend/engine on the path) in an installed server.

The installed product keeps the engines in separate environments that do not contain this repository, so a worker
script or any engine module it imports must not need the ``backend`` package, unless the import is guarded and
falls back to loading the file directly. The round 2 sellability review found exactly this defect after every
development-layout test had passed (approved pretrained file check in ``training_recipes``).
"""
import ast
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1] / "engine"
# Scripts started by getitune_adapter.py with "-I" from the engine environments.
ENTRIES = ("getitune_fit", "patch_classifier_fit", "patchcore_fit", "frozen_classifier_fit", "anomalib_fit", "rfdetr_fit")


def _guarded(tree, node):
    """True when the import sits in a try whose handlers catch ModuleNotFoundError/ImportError."""
    for parent in ast.walk(tree):
        if isinstance(parent, ast.Try) and any(node is n for stmt in parent.body for n in ast.walk(stmt)):
            names = {getattr(h.type, "id", None) for h in parent.handlers}
            if names & {"ModuleNotFoundError", "ImportError", "Exception"}:
                return True
    return False


def _closure():
    local = {path.stem for path in ENGINE.glob("*.py")}
    seen, problems = set(), []

    def visit(module, chain):
        if module in seen:
            return
        seen.add(module)
        tree = ast.parse((ENGINE / f"{module}.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = ([node.module] if isinstance(node, ast.ImportFrom) and node.module and node.level == 0
                     else [a.name for a in node.names] if isinstance(node, ast.Import) else [])
            for name in names:
                top = name.split(".")[0]
                if top == "backend" and not _guarded(tree, node):
                    problems.append(f"{' -> '.join(chain + [module])}: line {node.lineno} imports {name}")
                elif top in local:
                    visit(top, chain + [module])

    for entry in ENTRIES:
        visit(entry, [])
    return seen, problems


def test_isolated_workers_do_not_need_the_backend_package():
    seen, problems = _closure()
    assert "training_recipes" in seen  # the module of the review's defect is in scope
    assert problems == []


def test_the_check_flags_an_unguarded_backend_import(tmp_path, monkeypatch):
    source = "def check():\n    from backend.team_upgrade_precheck import weight_approved\n"
    tree = ast.parse(source)
    node = next(n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom))
    assert not _guarded(tree, node)
    guarded = ast.parse("try:\n    from backend.x import y\nexcept ModuleNotFoundError:\n    y = None\n")
    assert _guarded(guarded, next(n for n in ast.walk(guarded) if isinstance(n, ast.ImportFrom)))
