"""A store that the product writes and no backup holds must not go unnoticed: the names in the code against the backup list.

Read from the code, not from a run: every database file named anywhere in the backend, and every file or folder name that
backend/api/v2 and the modules directly in backend/ join to a path. Each has to be in backend/team_contents.py, as part of
the backup or in LEFT_OUT with a reason, or below in ELSEWHERE with the place where it lies.

A name made only of variables cannot be judged here, and folder names of the older engine (backend/engine) are not read,
only its databases. backend/tests/data_names_plugin.py looks at the data folders of a test run instead."""
import ast
from collections import defaultdict
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

import pytest

from backend import team_contents

REPO = Path(__file__).resolve().parents[2]
DATABASES = (".sqlite", ".sqlite3", ".db")
LISTS = (team_contents.ROOT, team_contents.PROJECTS, team_contents.PROJECT, team_contents.V2, team_contents.ACCOUNTS,
         team_contents.ASSISTANT, team_contents.STATE, team_contents.TLS)
MODEL, INSPECTION = "projects/p/models/m", "projects/p/v2/inspections/i"
# Inside a folder that is kept whole: {folder: names}. The folder is checked against the list as well.
INSIDE = {
    MODEL: """acceleration.json timing.json *.scores.npy model_meta.json model.onnx classifier.onnx detector.onnx patch.onnx
        best_model.pt orientation.onnx enhancement.onnx tuned.onnx metrics.json recipe.json split.json samples.json pairs.json
        evaluations.json epoch.txt worker.log worker-input.json getitune-input.json patchcore-input.json photos.json
        anomaly-results.json patch-results.json segmentation-results.json detection_evaluation.json validation_scores.json
        validation-only.json validation-groups.json test-source.json heatmaps patch-heatmaps runtime-check.json
        local_job.json run.json runs progress.jsonl .journal.lock learning-check-failed""",
    INSPECTION: "run.sqlite intake.sqlite .worker.lock .spool .room .read-again",
    "projects/p/v2/line-originals": "index.sqlite .*.part",
    "projects/p/v2/line-passes": ".*.part",
    "projects/p/v2/label-staging/key": "paths.json review-*",
    "projects/p/v2/manifests/d": "manifest.json .class-names.json comparison-*.bin",
    "projects/p/v2/.uploads/u": "targets.json targets.tmp",
    "projects/p/v2/family-inputs/f": "region-* annotations_*.json annotations_train.json images",
    "projects/p/v2/reports/r": "report.* report.csv report.html report.xlsx",
    "projects/p/delivery": "observability.sqlite3 operator_reviews.sqlite3",
    "projects/p/.retention": "retention.sqlite3",
    "projects/p/runtime_service": "runtime_deployments.sqlite3 inspection_service.sqlite3",
    "projects/p/fleet": "agents.sqlite3",
    "state/jobs": "ledger.sqlite3",
    "thumbs": "v2-*.jpg v2-*-*.png",
    "state/getitune-weights": "*.approval.json",
    "state/getitune-weights/.uploads/u": "data.part meta.json",
    "server-settings": "copy-retention-confirm.json",
}
# Not in the data folder, or gone when the step that wrote it ends: {why: names}.
NOT_DATA = {
    "in backups/, which LEFT_OUT names": """history.json history-unreadable-*.json last-success.json last-restore.json
        last-scheduled-failure schedule-started scheduled order.json successes.json damaged.json .staging-*.json requested.json
        upgrade.lock last-drill.json last-upgrade-check.json upgrades""",
    "in .before-upgrade/, which LEFT_OUT names": "return.json links.jsonl",
    "in tmp/, the folder of a restore drill that is removed when the drill ends": """backup-drill *-removed-* config home
        output.log result.json""",
    "the installation checkout and what its installer notes there": """.git .installed-options .team-backend RELEASE backend deploy
        team_upgrade_precheck.py product_version.py inspection_device.py optional-weights.tsv teamctl upgrade bin lib python dist""",
    "in the installation checkout, what deploy/upgrade keeps for a return": """.team-previous .upgrade-returns tools seal.json
        web-dist new copies.jsonl""",
    "a project that is being deleted at this moment": ".deleted-*-*",
    "a temporary folder": "data files file certificate sample record.json image.png mask.png preview.png project project-*",
    "a package or export that is handed to a person": "metadata.json",
    "the installation: its code, web files and licences": """assets index.html favicon.svg web renderer native-helper build
        node_modules main compiler.tsbuildinfo third_party common_passwords.txt sample_photos dense_patch.py
        inspection_tiles.py oriented_portable.py package_example.py patch_inspection.py photo_format.py region_geometry.py""",
    "pretrained files that are looked up, not written": """hub torch training.safetensors resnet34.a1.safetensors
        wide_resnet50_2.racm_in1k.safetensors sam2.1_hiera_tiny.*.onnx ppocr-v5-ko
        det.onnx server_det.onnx""",
    "the home folder of the account": ".config modu-team env .cache .local share .modu_vision",
    "the single-computer app, which has no team data folder": """AppData Library Local modu-vision-web .tls-generation.lock
        .web-instance.lock localhost-cert.pem localhost-key.pem registrations.sqlite3 backup-jobs.sqlite3""",
    "written by the file browser of an operating system": "Thumbs.db thumbs.db",
}
ELSEWHERE = {name for group in (INSIDE, NOT_DATA) for names in group.values() for name in names.split()}
ELSEWHERE |= {"Application Support", "Modu Vision Web"}  # the single-computer app


def text(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(part.value if isinstance(part, ast.Constant) else "*" for part in node.values)
    return None


def constants(tree):
    found = {}
    for node in tree.body:
        for target in node.targets if isinstance(node, ast.Assign) else ():
            pairs = [(target, node.value)]
            if isinstance(target, ast.Tuple) and isinstance(node.value, ast.Tuple):
                pairs = zip(target.elts, node.value.elts)
            found.update({name.id: text(value) for name, value in pairs if isinstance(name, ast.Name) and text(value)})
    return found


def names_in(trees):
    """{first part of a joined name, or a database file: the modules that use it}. ``trees``: {path below the repository:
    syntax tree}."""
    named, found = {path: constants(tree) for path, tree in trees.items()}, defaultdict(set)
    modules = defaultdict(dict)
    for path, values in named.items():
        modules[PurePosixPath(path).stem].update(values)
    for path, tree in trees.items():
        joins = path.startswith("backend/api/v2/") or path.count("/") == 1
        origin = {alias.asname or alias.name: ((node.module or "").rsplit(".", 1)[-1], alias.name)
                  for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) for alias in node.names}

        def values(node):
            if text(node):
                return {text(node)}
            if isinstance(node, ast.Name):
                module, name = origin.get(node.id, ("", ""))
                return {named[path].get(node.id) or modules[module].get(name)} - {None}
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                _, module = origin.get(node.value.id, ("", node.value.id))
                return {modules[module].get(node.attr)} - {None}
            if isinstance(node, ast.IfExp):
                return values(node.body) | values(node.orelse)
            return set()

        for node in ast.walk(tree):
            value = text(node)
            if value and value.endswith(DATABASES) and value not in DATABASES and not set(" \n:") & set(value):
                found[PurePosixPath(value).name].add(path)
            parts = []
            if joins and isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
                parts = [node.right]
            elif joins and isinstance(node, ast.Call):
                called = getattr(node.func, "attr", getattr(node.func, "id", ""))
                parts = node.args if called in ("joinpath", "with_name") else \
                    node.args[1:] if called in ("Path", "PurePosixPath") else []
            for part in parts:
                for value in values(part):
                    found[value.strip("/").split("/")[0]].add(path)
    return {name: paths for name, paths in found.items() if name.strip("*.-_") and name != ".."
            and not (name.startswith("*") and name.count(".") == 1 and not name.endswith(DATABASES))
            and name not in ("*.sqlite", "*.sqlite3")}


def unlisted(found):
    def placed(name):
        plain = [name] + [name.removesuffix(suffix) for suffix in team_contents.SIDECARS]
        return any(one in names or any("*" in known and (fnmatchcase(one, known) or known == one) for known in names)
                   for one in plain for names in (*LISTS, team_contents.LEFT_OUT, ELSEWHERE))

    return {name: sorted(paths) for name, paths in sorted(found.items()) if not placed(name)}


@pytest.fixture(scope="module")
def product():
    return names_in({path.relative_to(REPO).as_posix(): ast.parse(path.read_text(encoding="utf-8"))
                     for path in sorted((REPO / "backend").rglob("*.py")) if "tests" not in path.relative_to(REPO).parts})


def test_every_name_the_product_writes_is_in_the_backup_list_or_left_out_with_a_reason(product):
    missing = unlisted(product)
    assert not missing, (
        "No backup would hold these names. Add each to backend/team_contents.py: to the list of its folder when a restore "
        "needs it, or to LEFT_OUT with the reason. A name that lies inside a folder that is kept whole, or outside the data "
        "folder, goes to INSIDE or NOT_DATA in this file.\n" + "\n".join(f"{name}  {paths[:3]}" for name, paths in missing.items()))


def test_the_scan_sees_each_way_a_store_is_named():
    trees = {
        "backend/api/v2/one.py": 'STORE = "one.sqlite"\ndef f(v2): return v2 / STORE\n',
        "backend/api/v2/two.py": 'FOLDER, X = "two-folder", 1\ndef f(v2): return v2 / FOLDER / "originals"\n',
        "backend/api/v2/three.py": 'from .two import FOLDER as PLACE\nfrom . import four\n'
                                   'def f(v2): return v2.joinpath("three-folder"), v2 / four.NAME\n',
        "backend/api/v2/four.py": 'NAME = "four.json"\ndef f(v2, day): return v2 / f"five-{day}.jsonl"\n',
        "backend/engine/deep.py": 'def f(root): return str(root) + "/state/six.sqlite3"\n',
        "backend/seven.py": 'def f(root, new): return root / ("seven-new" if new else "seven-old")\n',
    }
    found = names_in({path: ast.parse(source) for path, source in trees.items()})
    assert set(unlisted(found)) == {"one.sqlite", "two-folder", "three-folder", "four.json", "five-*.jsonl", "six.sqlite3",
                                    "seven-new", "seven-old"}


def test_what_is_said_to_lie_inside_a_kept_folder_is_in_the_backup(tmp_path):
    project = tmp_path / "projects/p"
    project.mkdir(parents=True)
    (project / "project.json").write_text("{}", encoding="utf-8")
    for folder, names in INSIDE.items():
        for name in names.split():
            path = PurePosixPath(folder, name)
            for place in [path, *path.parents][:-1]:
                assert team_contents.written_by_product(tmp_path, place), place


def test_nothing_is_both_kept_and_left_out():
    for name, reason in team_contents.LEFT_OUT.items():
        assert reason and not any(name in names for names in LISTS), name
        assert not team_contents.written_by_product(Path("/nonexistent"), PurePosixPath(name)), name


def test_joint_stores_and_six_label_tables_survive_backup_and_restore(tmp_path):
    from contextlib import closing
    import sqlite3
    from fastapi.testclient import TestClient
    from backend import team_restore
    from backend.api.v2 import label_order, label_requests, label_undo, missed_evidence, photo_pages
    from backend.main import create_app
    from backend.tests.test_api_v2 import create
    from backend.tests.test_crosscheck_verdict import project_of

    root, archive, again = tmp_path / "source", tmp_path / "copy.tar.gz", tmp_path / "restored"
    app = create_app(project_dir=str(root / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        project = project_of(app, create(api))
        with photo_pages.connection(project) as db:
            for statement in (*label_requests.SCHEMA, *missed_evidence.SCHEMA, label_order.SCHEMA, label_undo.SCHEMA):
                db.execute(statement)
            db.execute("insert into missed_truths values('kept', '{}')")
            catalog = Path(db.execute("pragma database_list").fetchone()[2]).relative_to(root)
    v2 = catalog.parent
    assert catalog.name == "catalog.sqlite" and v2.name == "v2"
    files = [Path("line-timing.sqlite"), v2 / "shown.sqlite", v2 / "anomaly-score-maps.sqlite"]
    for name in files:
        with closing(sqlite3.connect(root / name)) as db:
            db.execute("create table if not exists saved(value)")
    staged = v2 / "label-staging" / "entry" / "paths.json"
    (root / staged).parent.mkdir(parents=True)
    (root / staged).write_bytes(b"[]")
    team_restore.migrate(root, str(root))
    team_restore.backup(root, archive)
    team_restore.restore(again, archive)
    assert (again / staged).read_bytes() == b"[]"
    for name in files:
        with closing(sqlite3.connect((again / name).as_uri() + "?mode=ro", uri=True)) as db:
            assert db.execute("select count(*) from saved").fetchone() == (0,)
    with closing(sqlite3.connect((again / catalog).as_uri() + "?mode=ro", uri=True)) as db:
        assert {"label_requests", "missed_truths", "missed_defects", "missed_scans", "label_order", "label_undo"} <= {
            name for name, in db.execute("select name from sqlite_master where type='table'")}
        assert db.execute("select body from missed_truths where digest='kept'").fetchone() == ("{}",)
