"""Cross-check of the six repairs of open marks. OM numbers: docs/rebuild/crosscheck-openmarks-2026-12-30.md."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest

from backend.api.v2 import line_inference, routes
from backend.tests.test_team_data_start import SERVER, run

REPO = Path(__file__).resolve().parents[2]
EVALUATE, PREDICT, MODEL = line_inference.evaluate, routes._predict, routes._model


def tree(folder):
    return {str(p.relative_to(folder)): p.read_bytes() if p.is_file() else None for p in folder.rglob("*")}


# ---------------------------------------------------------------- A. the data folder is not there

@pytest.fixture
def server(tmp_path, request):
    """A copy of the scripts beside the real programs. The service is registered; systemd and the network are stand-ins."""
    case = getattr(request.node, "callspec", None)
    if case and case.params.get("name") in ("install-service", "install-service-self-signed"):
        # The service cannot see /tmp or /var/tmp. A refusal of a temporary path would hide the disk check.
        place = TemporaryDirectory(dir=REPO)
        request.addfinalizer(place.cleanup)
        tmp_path = Path(place.name)
    install, home, tools = tmp_path / "install", tmp_path / "home", tmp_path / "bin"
    shutil.copytree(REPO / "deploy", install / "deploy")
    (install / ".offline-device").write_text("cpu\n")
    (install / ".offline-weights").mkdir()
    python = install / ".team-backend/bin/python"
    python.parent.mkdir(parents=True)
    python.write_text(f'#!/bin/bash\nexec "{sys.executable}" "$@"\n')
    python.chmod(0o755)
    tools.mkdir()
    for name, text in (("systemctl", '#!/bin/sh\necho "$*" >> "$SYSTEMCTL_LOG"\ncase "$*" in *ActiveState*) echo ${UNIT_STATE:-inactive};; '
                                     '*Result*) echo success;; esac\n'),
                       ("curl", "#!/bin/sh\nexit 6\n"), ("loginctl", "#!/bin/sh\necho yes\n"), ("journalctl", "#!/bin/sh\nexit 0\n"),
                       ("systemd-run", "#!/bin/sh\nexit 1\n"), ("nvidia-smi", "#!/bin/sh\nexit 1\n")):
        (tools / name).write_text(text)
        (tools / name).chmod(0o755)
    volume = tmp_path / "volume"
    volume.mkdir()
    data = volume / "data"
    config = home / ".config/modu-team"
    config.mkdir(parents=True)
    (config / "env").write_text(f"MV_DATA={data}\nMV_DEVICE=cpu\nMV_TIMEZONE=Asia/Seoul\n")
    env = {"PATH": f"{tools}:{os.environ['PATH']}", "HOME": str(home), "LANG": "C.UTF-8", "MV_DATA": str(data), "TMPDIR": str(tmp_path),
           "PYTHONPATH": str(REPO), "VISION_AI_PYTHON": sys.executable, "SYSTEMCTL_LOG": str(tmp_path / "systemctl.log"),
           "MV_TIMEZONE": "Asia/Seoul", "MV_BACKUP_KEEP": "7"}

    def call(*command, incoming="", **more):
        return subprocess.run([str(word) for word in command], cwd=install, input=incoming, text=True, capture_output=True,
                              timeout=300, env={**env, **more})

    return SimpleNamespace(install=install, data=data, volume=volume, call=call, tmp=tmp_path, env=env)


ENTRIES = {
    "run": ["deploy/run", "--behind-proxy"],
    "offline-start": ["deploy/offline/start", "--behind-proxy"],
    "backup": ["deploy/backup", "save.tar.gz"],
    "backup-into-the-data": ["deploy/backup", "DATA/backups/save.tar.gz"],
    "backup-stop-service": ["deploy/backup", "--stop-service", "save.tar.gz"],
    "backup-scheduled": ["deploy/backup-scheduled"],
    "resume-after-backup": ["deploy/resume-after-backup"],
    "install-service": ["deploy/install-service", "--port", "18499"],
    "install-service-self-signed": ["deploy/install-service", "--port", "18499", "--self-signed"],
    "self-signed-cert": ["deploy/self-signed-cert", "--name", "vision.example.internal"],
    "install-optional": ["deploy/install-optional", "weights"],
    "install-runtime": ["deploy/install-runtime", "auto"],
    "register-pretrained": ["deploy/register-pretrained", "RFDETR", "--licence-note", "검토한 기록"],
    "check-installation": ["deploy/check-installation"],
    "check-boot": ["deploy/teamctl", "check-boot"],
    "check-prerequisites": ["deploy/check-prerequisites"],
    "device-probe": [sys.executable, "-m", "backend.inspection_device", "probe", "--data", "DATA", "--print-device"],
    "check": [sys.executable, "-m", "backend.team_restore", "check", "DATA"],
    "migrate": [sys.executable, "-m", "backend.team_restore", "migrate", "DATA"],
    "schedule-prepare": [sys.executable, "-m", "backend.backup_schedule", "prepare", "DATA"],
    "copy-expire": [sys.executable, "-m", "backend.upgrade_return", "expire", "DATA", "."],
    "receivers": [sys.executable, "-m", "backend.webhook_transport", "DATA"],
    "retention": [sys.executable, "-m", "backend.api.v2.inspection_retention", "DATA"],
    "precheck": [sys.executable, "-m", "backend.team_upgrade_precheck", "DATA"],
}


def called(server, name):
    from backend import team_pretrained

    digest = team_pretrained.registration_files()["rfdetr_nano_obb"][1]
    if name == "resume-after-backup":   # a scheduled backup that was killed left its mark
        (server.install / ".team-service-stopped.log").write_text(f"{server.data}\n")
    return server.call(*(word.replace("DATA", str(server.data)).replace("RFDETR", digest) for word in ENTRIES[name]),
                       MV_ENABLE_OCR="1")


@pytest.mark.parametrize("name, state", [pytest.param(name, state, id=f"{name}-{state}")
                                         for name in ENTRIES for state in ("missing", "empty")])
def test_no_entry_writes_where_the_disk_is_not_mounted(server, name, state):
    if state == "empty":
        server.data.mkdir()
    before = tree(server.volume)
    result = called(server, name)
    assert tree(server.volume) == before, (result.returncode, result.stdout[-600:], result.stderr[-600:])
    if name in ("install-service", "install-service-self-signed"):
        assert result.returncode == 78 and str(server.data) in result.stderr and "디스크" in result.stderr, result.stderr


PASSWORD = "a first installation phrase\n"


@pytest.fixture
def prepared(server):
    """The first preparation is done. The start runs the real probe and the real program up to the listening."""
    python = server.install / ".team-backend/bin/python"
    python.write_text(f"""#!/bin/bash
if [[ $1 == -m && $2 == backend.team_server ]]; then shift 2; exec "{sys.executable}" -c "$SERVER" "$@"; fi
exec "{sys.executable}" "$@"
""")
    server.env.update(SERVER=SERVER, MV_INSPECTION_DEVICE="cpu")
    made = server.call("deploy/offline/start", "--init-only", "--new-installation", incoming=PASSWORD)
    assert made.returncode == 0, made.stderr
    server.accounts = server.data / "accounts/accounts.sqlite"
    server.start = lambda **more: server.call("deploy/run", "--behind-proxy", **more)
    return server


def cut_short(server):
    server.accounts.write_bytes(server.accounts.read_bytes()[:5000])


def emptied(server):
    server.accounts.write_bytes(b"")


def not_a_database(server):
    server.accounts.write_bytes(b"x" * 9000)


def not_readable(server):
    server.accounts.chmod(0)


def no_account_in_it(server):
    import sqlite3

    with sqlite3.connect(server.accounts) as db:
        db.execute("delete from users")


def restore_cut(server):
    (server.data / ".team-restore-incomplete").write_text("{}")


DAMAGED = dict(cut=cut_short, empty=emptied, garbage=not_a_database, unreadable=not_readable, no_account=no_account_in_it,
               restore_cut=restore_cut)


@pytest.mark.parametrize("damage", DAMAGED)
def test_a_start_beside_an_account_store_that_cannot_be_used(prepared, damage):
    DAMAGED[damage](prepared)
    try:
        names = {str(p.relative_to(prepared.data)) for p in prepared.data.rglob("*")}
        result = prepared.start()
        after = {str(p.relative_to(prepared.data)) for p in prepared.data.rglob("*")}
    finally:
        prepared.accounts.chmod(0o600)
    assert "started" not in result.stdout
    assert (result.returncode, after - names, "Traceback" in result.stderr) == (78, set(), False), result.stderr[-900:]


def test_a_start_after_a_power_failure_in_a_write_of_the_accounts(prepared):
    """What the power failure leaves: the changed file and its journal, held by nobody. Any ordinary opening rolls it back."""
    import sqlite3

    writer = sqlite3.connect(prepared.accounts, isolation_level=None)
    writer.execute("pragma cache_size=2")
    writer.execute("begin immediate")
    for number in range(400):   # more than the cache holds, so the file itself is changed before the commit
        writer.execute("insert into audit values(?,1,'admin','x',?)", (str(number), "y" * 900))
    journal = Path(str(prepared.accounts) + "-journal")
    left = {path: path.read_bytes() for path in (prepared.accounts, journal)}
    writer.execute("rollback")
    writer.close()
    assert left[journal] and not journal.exists()
    for path, data in left.items():
        path.write_bytes(data)
    first, second = prepared.start(), prepared.start()   # the service manager tries again
    still = journal.exists()
    with sqlite3.connect(prepared.accounts) as db:   # the control: an ordinary opening finds the account
        assert db.execute("select count(*) from users").fetchone() == (1,)
    assert prepared.start().returncode == 0
    assert (first.returncode, second.returncode, still) == (0, 0, False), first.stderr[-600:]


def test_a_start_while_another_process_holds_the_account_store(prepared):
    import sqlite3

    holder = sqlite3.connect(prepared.accounts, isolation_level=None)
    holder.execute("begin exclusive")
    try:
        result = prepared.start()
    finally:
        holder.close()
    assert "started" not in result.stdout and "Traceback" not in result.stderr
    assert result.returncode == 1 and "계정" in result.stderr, result.stderr[-900:]   # tried again by the service manager


def test_a_start_on_a_folder_that_became_read_only(prepared):
    folders = [prepared.data, *(p for p in prepared.data.rglob("*") if p.is_dir())]
    for folder in folders:
        folder.chmod(0o500)
    try:
        result = prepared.start()
    finally:
        for folder in folders:
            folder.chmod(0o700)
    assert "started" not in result.stdout and result.returncode != 0
    assert "Traceback" not in result.stderr, result.stderr[-900:]


def test_projects_without_accounts_are_refused_and_stay_as_they_are(prepared):
    shutil.rmtree(prepared.data / "accounts")
    (prepared.data / "projects/old").mkdir(parents=True)
    before = tree(prepared.data)
    result = prepared.start()
    assert (result.returncode, tree(prepared.data)) == (78, before) and "deploy/install" in result.stderr


def test_a_link_and_a_moved_folder_with_korean_letters_and_blanks_start(prepared):
    link = prepared.volume / "바로 가기"
    link.symlink_to(prepared.data)
    result = prepared.start(MV_DATA=str(link))
    assert result.returncode == 0 and "started 1 accounts" in result.stdout, result.stderr
    link.unlink()
    moved = prepared.volume / "검사 자료 폴더"
    prepared.data.rename(moved)
    result = prepared.start(MV_DATA=str(moved))
    assert result.returncode == 0 and "started 1 accounts" in result.stdout, result.stderr
    assert not prepared.data.exists()


def test_the_disk_that_comes_after_a_refused_start_is_whole(prepared):
    away = prepared.volume / "away"
    prepared.data.rename(away)
    prepared.data.mkdir()
    assert prepared.start().returncode == 78 and not list(prepared.data.iterdir())
    prepared.data.rmdir()
    away.rename(prepared.data)
    result = prepared.start()
    assert result.returncode == 0 and "started 1 accounts" in result.stdout, result.stderr


from backend.tests.test_installer_first_day import site  # noqa: E402,F401


def test_a_repeated_installation_does_not_begin_a_second_one_on_a_missing_disk(site):  # noqa: F811
    """The whole ``deploy/install`` with the real account program. The service is registered with this folder, so this is no
    first preparation; the operator adds an option while the disk is away."""
    root, env, tmp = site
    uv = tmp / "bin/uv"
    uv.write_text(uv.read_text().replace(
        'cp "$STUB_PYTHON" "$last/bin/python"', 'cp "$REAL" "$last/bin/python"'))
    assert "$REAL" in uv.read_text()
    real = tmp / "real"
    real.write_text(f'#!/bin/bash\nif [[ $2 == backend.team_server ]]; then shift 2; exec "{sys.executable}" -c "$SERVER" "$@"; fi\nexit 0\n')
    real.chmod(0o755)
    env.update(REAL=str(real), SERVER=SERVER, PYTHONPATH=str(REPO))
    data = Path(env["MV_DATA"])

    def call(script, *more, incoming=""):
        return subprocess.run(["bash", str(root / "deploy" / script), *more], cwd=root, env=env, input=incoming, text=True,
                              capture_output=True, timeout=200)

    first = call("install", incoming=PASSWORD)
    assert first.returncode == 0 and (data / "accounts/accounts.sqlite").is_file(), first.stdout + first.stderr
    config = Path(env["XDG_CONFIG_HOME"]) / "modu-team"
    config.mkdir(parents=True)
    (config / "env").write_text(f"MV_DATA={data}\n")
    data.rename(tmp / "the disk")
    again = call("install", incoming=PASSWORD)
    started = call("run", "--behind-proxy")
    assert "started" not in started.stdout, (again.returncode, again.stdout[-300:], "an empty second installation answers")


def test_an_upgrade_leaves_an_empty_mount_point_as_it_is(server):
    server.data.mkdir()
    git = ["git", "-c", "user.name=t", "-c", "user.email=t", "-C", server.install]
    for words in (["init", "-q"], ["add", "deploy"], ["commit", "-qm", "x"]):
        assert server.call(*git, *words).returncode == 0
    result = server.call("deploy/upgrade", server.install, server.install / "deploy/teamctl", "0" * 40)
    assert result.returncode != 0 and not list(server.data.iterdir()), result.stderr[-500:]


def test_a_restore_into_a_folder_the_operator_made_says_what_path_to_name(prepared):
    archive = prepared.tmp / "save.tar.gz"
    assert prepared.start().returncode == 0
    saved = run(prepared.data, "backup", archive)
    assert saved.returncode == 0, saved.stderr
    empty = prepared.tmp / "새 폴더"
    empty.mkdir()
    result = run(empty, "restore", archive)
    assert result.returncode == 1 and not list(empty.iterdir())
    assert "아직 없는" in result.stderr or "새 데이터 경로" in result.stderr, result.stderr


def test_a_disk_mounted_after_a_night_without_it_takes_a_restore(server):
    """What the nightly backup left in the empty mount point stays below the mount and hides nothing."""
    server.data.mkdir()
    called(server, "backup-scheduled")
    refused = server.call("deploy/run", "--behind-proxy")
    assert refused.returncode == 78 and "deploy/install" in refused.stderr


# ---------------------------------------------------------------- B. the eight reasons and the passes

EIGHT = ("model_deleted", "not_found", "line_model_mode", "enhancement_mismatch", "unsupported_model",
         "learned_enhancement_requires_review", "calibration_processing_failed", "insufficient_good_score_variation")


def test_one_place_of_the_product_reads_the_classes():
    import re

    readers = [str(p.relative_to(REPO)) for p in (REPO / "backend").rglob("*.py") if "tests" not in p.parts
               and re.search(r"pass_stops\.REASONS|pass_stops import .*REASONS", p.read_text(encoding="utf-8"))]
    assert readers == ["backend/api/v2/live_copies.py"]


def exits(case):
    """``inspection_file`` asks for the column of a photo that was sent back; an ordinary re-check is read here directly."""
    said = {one.__name__: one(case) for one in (*every.SHOWN, *every.HANDING_OUT) if one is not every.inspection_file}
    return {**said, "inspection_file": every._csv(case, case.run + "/results.csv", ("번호", "1"))["현재 판정"]}


from backend.tests import test_one_verdict_at_every_exit as every  # noqa: E402
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: E402,F401
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: E402,F401  (autouse)
from backend.tests.test_team_server import team  # noqa: E402,F401


@pytest.mark.parametrize("opened", [False, True], ids=["as shipped", "opened"])
@pytest.mark.parametrize("code", EIGHT)
def test_a_photo_with_one_of_the_eight_is_a_pass_nowhere(code, opened, reviewers, monkeypatch, request):  # noqa: F811
    from backend.api.v2 import pass_stops

    if opened:
        request.getfixturevalue("opened_release")
    failed = code not in ("learned_enhancement_requires_review", "calibration_processing_failed", "insufficient_good_score_variation")
    answer = dict(prediction=None if failed else "OK", confidence=None if failed else .99, verdict="REVIEW", reason=code,
                  **({"processingError": code} if failed else {"heldModelGood": True}))
    case = every.Case(reviewers, monkeypatch).automatic(lambda name: answer)
    case.expected, case.state = (every.REVIEW, every.REVIEW, None), "one of the eight"
    now = exits(case)
    assert {(word[0] if isinstance(word, tuple) else word) for word in now.values()} == {every.REVIEW}, now
    with monkeypatch.context() as before:
        before.setattr(pass_stops, "REASONS", {k: v for k, v in pass_stops.REASONS.items() if k != code})
        assert exits(case) == now
    row, = case.api.get(case.run + "/photos").raise_for_status().json()["items"]
    assert row["verdict"] == "REVIEW" and row["reasonCode"] == code, row


@pytest.mark.parametrize("code", EIGHT)
def test_a_pass_that_the_model_evidence_ends_with_one_of_the_eight(code, reviewers, monkeypatch, opened_release):  # noqa: F811
    """The one place where a class counts. A pass stood and the evidence of its model now answers with such a code."""
    from dataclasses import replace

    from backend.api.v2 import pass_stops

    case = every.Case(reviewers, monkeypatch).automatic()
    case.expected, case.state = (every.PASS, every.PASS, None), "the model's pass"
    assert set(map(lambda word: word[0] if isinstance(word, tuple) else word, exits(case).values())) == {every.PASS}
    monkeypatch.setattr(pass_stops, "CONDITIONS", tuple(
        replace(one, ask=lambda stops, given: code) if one.name == "stored_evaluation" else one for one in pass_stops.CONDITIONS))
    case.expected, case.state = (every.REVIEW, every.REVIEW, code), "ended by the evidence"
    now = exits(case)
    assert {(word[0] if isinstance(word, tuple) else word) for word in now.values()} == {every.REVIEW}, now


# ---------------------------------------------------------------- three of the reasons through the product's own doors

from backend.tests.test_answer_of_the_model_2026_12_25 import inspected, photo, plant, weights  # noqa: E402,F401


def test_a_photo_judged_with_other_enhancement_settings_than_the_training(plant, monkeypatch):  # noqa: F811
    from backend.api.v2 import store
    from backend.api.v2.enhancement_options import EnhancementRecipe
    from backend.tests.model_fixture import write_model

    monkeypatch.setattr(routes, "_model", lambda *_, **__: {})
    monkeypatch.setattr(routes, "_predict", PREDICT)
    recorded = EnhancementRecipe(name="화질 개선", method="realesrnet").resolved()
    write_model(weights(plant.project).parent)   # the description of the files names no enhancement
    with store.edit_job(plant.project, "model") as job:
        job["enhancement"] = recorded
    row = photo(plant.manager, inspected(plant))
    assert (row["verdict"], row["reasonCode"]) == ("REVIEW", "enhancement_mismatch"), row
    from backend.api.v2.decision_reasons import MESSAGES

    sentence = MESSAGES[row["reasonCode"]]
    assert "모델 담당자" in sentence and "다시 학습" in sentence
    messages = (REPO / "web/src/messages.enhancement.ts").read_text(encoding="utf-8")
    assert messages.split("enhancement_mismatch:", 1)[1].lstrip().startswith(f"'{sentence}'")


def test_good_photos_without_a_spread_of_scores(plant, monkeypatch):  # noqa: F811
    import numpy as np

    from backend.api.v2 import anomaly, field_evidence, inspection
    from backend.engine import patchcore_runtime

    rows = [dict(photoId=f"p{i}", groupKey=f"p{i}", split=split, label=label, score=score) for i, (split, label, score) in enumerate(
        [("val", "good", .2), ("val", "good", .2), ("val", "defect", .9), ("test", "good", .2), ("test", "defect", .9)])]
    facts = anomaly.assessment(rows, {}, "model", .1)
    assert facts["reason"] == "insufficient_good_score_variation"
    monkeypatch.setattr(routes, "_model", lambda *_, **__: {})
    monkeypatch.setattr(routes, "_anomaly_data", lambda *_: (None, None, facts))
    monkeypatch.setattr(patchcore_runtime, "evaluate", lambda *_, **__: (np.full((8, 8), .1), None))
    monkeypatch.setattr(patchcore_runtime, "render", lambda *_: (b"", []))
    monkeypatch.setattr(routes.anomaly, "capture_fault", lambda *_: None)
    monkeypatch.setattr(routes, "_predict", lambda request, project, model, data, name, **more: routes._anomaly_predict(
        project, model, data, name))
    frozen = inspection.freeze_policy
    monkeypatch.setattr(inspection, "freeze_policy", lambda *args, **more: dict(frozen(*args, **more), task="anomaly"))
    from backend.api.v2 import image_cache
    monkeypatch.setattr(image_cache, "save_encoded_mask", lambda *_: "0" * 64)
    policy = field_evidence.configuration("model", facts, dict(fieldAuditPercent=5))
    monkeypatch.setattr(inspection, "run_policy", lambda *args: dict(
        fieldConfig=policy, reviewThreshold=.8, normalLabel="OK", automaticPassSuspended=False))
    row = photo(plant.manager, inspected(plant))
    assert (row["verdict"], row["reasonCode"]) == ("REVIEW", "insufficient_good_score_variation"), row


def test_a_line_whose_operating_model_is_deleted(opened_release, reviewers, monkeypatch):  # noqa: F811
    from backend.api.v2 import store
    from backend.tests.test_api_v2 import png

    api, _, base, project = reviewers
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).raise_for_status().json()["key"]
    # The product refuses to delete an operating model, and refuses a request that names another one before it is judged. Only a
    # deletion between that check and the judgement gets here, and lines are not in the release as shipped.
    with store.edit_job(project, "model") as job:
        job["deletedAt"] = "2026-12-30T00:00:00Z"
    monkeypatch.setattr(line_inference, "evaluate", EVALUATE)
    monkeypatch.setattr(routes, "_model", MODEL)
    answer = api.post(base + "/models/operating/infer", files={"file": ("part.png", png(dot=5), "image/png")},
                      headers={"Authorization": "Bearer " + key, "Idempotency-Key": "deleted"})
    listed = [row for row in api.get(base + "/decisions?limit=1000").raise_for_status().json()["items"] if "model_deleted" in str(row)]
    assert answer.json().get("verdict") != "합격" and "model_deleted" in answer.text and len(listed) == 1


# ---------------------------------------------------------------- R753: whose photo is outside the evaluated part

from backend.api.v2 import model_manifests, store  # noqa: E402
from backend.tests.test_api_v2 import server as api_server  # noqa: E402,F401
from backend.tests.test_crosscheck_explain_2026_12_20 import JOB, PID, saved_result  # noqa: E402

OTHER = "p_" + "2" * 32
OUTSIDE = "이 사진은 이번 평가 대상에 포함되지 않았습니다."


@pytest.fixture
def evaluated(api_server, monkeypatch):  # noqa: F811
    """An evaluation of the test part: PID has its row there, OTHER is in the part the case names."""
    project, _, path, _, url = saved_result(*api_server, monkeypatch, "plain")

    def make(split="test", edit=lambda job: None):
        photos = {PID: dict(split="test", label="OK", file="quadrants.png"), OTHER: dict(split=split, label="OK", file="other.png")}
        store.photo_path(project, photos[OTHER]).write_bytes(path.read_bytes())
        digest = model_manifests.freeze(project, dict(photos=photos), {})
        with store.edit_job(project, JOB) as job:
            job.update(manifestDigest=digest, frozenSource=str(model_manifests.directory(project, digest) / "photos"))
            job["photos"]["OK/other.png"] = OTHER
            edit(job)
        return digest

    def ask(photo):
        answer = api_server[1].get(url.replace(PID, photo)).raise_for_status().json()
        return answer["reasonCode"], answer["reason"], answer["available"]

    return SimpleNamespace(project=project, api=api_server[1], url=url, make=make, ask=ask)


def test_a_photo_added_after_the_training_was_not_evaluated(evaluated):
    evaluated.make()
    assert evaluated.ask("p_" + "3" * 32) == ("not_evaluated", OUTSIDE, False)


def test_the_part_at_the_time_of_the_training_counts_and_not_the_one_of_today(evaluated):
    evaluated.make("val")
    with store.transaction(evaluated.project) as state:
        state["photos"][OTHER] = dict(split="test", label="OK", file="other.png", name="other.png", added_at=1)
    assert evaluated.ask(OTHER)[0] == "not_evaluated"


def test_an_evaluation_that_ended_halfway_does_not_call_its_photo_outside(evaluated):
    evaluated.make("test")
    assert evaluated.ask(OTHER)[0] == "no_prediction"


@pytest.mark.parametrize("damage", ["gone", "damaged"])
def test_a_record_that_cannot_be_read_does_not_call_a_photo_outside(evaluated, damage):
    digest = evaluated.make("val")
    manifest = model_manifests.directory(evaluated.project, digest) / "manifest.json"
    manifest.parent.chmod(0o700)
    if damage == "gone":
        manifest.unlink()
    else:
        manifest.chmod(0o600)
        manifest.write_bytes(b"{}")
    code, sentence, available = evaluated.ask(OTHER)
    assert not available and code in ("no_prediction", "failed") and sentence != OUTSIDE


def test_a_photo_deleted_after_the_training_keeps_its_part(evaluated):
    """The part of the time of the training decides, also when the photo is not in the project any more."""
    evaluated.make("val")
    with store.transaction(evaluated.project) as state:
        state["photos"].pop(OTHER, None)
    assert evaluated.ask(OTHER)[0] == "not_evaluated"


def test_the_list_of_results_counts_only_photos_with_an_answer(evaluated):
    from backend.api.v2 import explanations

    evaluated.make("val")
    entry = store.job_entry(evaluated.project, JOB)
    assert set(explanations._members(entry)) == {PID}


# ---------------------------------------------------------------- the time estimate

@pytest.fixture
def pretraining_enabled(monkeypatch):
    # The CPU journey lane disables all classifier pretraining. These cases explicitly request it.
    monkeypatch.delenv("MODU_GETITUNE_PRETRAINED", raising=False)


@pytest.mark.usefixtures("pretraining_enabled")
@pytest.mark.parametrize("model", ["efficientnet_b0", "efficientnet_b3"])
def test_a_chosen_model_is_asked_and_recorded_under_the_same_basis(api_server, monkeypatch, model):  # noqa: F811
    """The author's case leaves the model to the server. Here a person chooses it in the form."""
    from backend.api import routes_training
    from backend.api.v2 import durations, routes, training_options
    from backend.tests.test_api_v2 import create, imported, wait
    from backend.tests.test_crosscheck_verdict import project_of

    app, api = api_server
    pid = create(api)
    imported(api, pid)
    path = f"/api/v2/projects/{pid}/training"
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", sys.executable)
    monkeypatch.setattr(app.state, "v2_training_profile", "product")
    monkeypatch.setattr(routes, "_getitune_device", lambda *a, **k: "cpu")
    monkeypatch.setattr(routes, "_duration_device", lambda *a: "cpu")
    monkeypatch.setattr(training_options, "frozen_available", lambda: True)
    monkeypatch.setattr(training_options, "available", lambda name: True)
    asked, estimate = [], durations.estimate
    monkeypatch.setattr(durations, "estimate", lambda request, project, basis, *a: (asked.append(dict(basis)), estimate(
        request, project, basis, *a))[1])

    def stop(config, request):
        raise routes.ApiV2Error(409, "test_stop", "멈춤")

    monkeypatch.setattr(routes_training, "start_training", stop)
    advanced = dict(model=model, pretrained=True)
    form = api.post(path + "/estimate?validationOnly=false", json=dict(advanced=advanced)).raise_for_status().json()
    assert form["estimatedSeconds"] is None
    basis = asked[-1]
    started = api.post(path, json=dict(advanced=advanced))
    if started.status_code == 409 and started.json()["code"] == "confirmation_required":
        started = api.post(path, json=dict(advanced=advanced, confirmations=[c["code"] for c in started.json()["details"]["confirmations"]]
                                           if "details" in started.json() else ["pretrained_required"]))
    job = started.raise_for_status().json()["id"]
    wait(api, pid, job)
    kept = store.job_entry(project_of(app, pid), job)["durationBasis"]
    assert basis["model"] == kept["model"] == model
    assert {k: v for k, v in kept.items() if k != "device"} == {k: v for k, v in basis.items() if k != "device"}


# ---------------------------------------------------------------- the shown batch size

@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_the_form_of_every_task_shows_the_batch_the_engine_uses(api_server, monkeypatch, task):  # noqa: F811
    """getitune_fit.fit caps the batch at the training photos for all three tasks."""
    import time

    from backend.api.v2 import photo_pages, routes
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = api_server
    monkeypatch.setattr(routes, "_training_profile", lambda request: "product")
    monkeypatch.setattr(routes, "_getitune_device", lambda *a, **k: "cpu")
    pid = create(api, "적은 사진", task)
    if task == "detection":
        with store.transaction(_project(app, pid)) as state:
            state["labels"] = ["불량"]
    with photo_pages.connection(_project(app, pid)) as db:
        photo_pages.insert_photos(db, {f"p_{i:032x}": dict(
            name=f"{i}.png", label="", file=f"{i}.png", split="train" if i < 2 else "val", width=64, height=64, reviewed=True,
            boxes=[dict(id="b", cls="불량", x=1, y=1, w=9, h=9)] if task == "detection" else [], sha256=f"{i:064x}",
            added_at=time.time() + i) for i in range(12)})
    with store.transaction(_project(app, pid)) as state:
        state["frozenTrainingSplits"] = {p["sha256"]: p["split"] for p in state["photos"].values()}
    models = api.get(f"/api/v2/projects/{pid}/training/catalogue").raise_for_status().json()["models"]
    shown = {m["model"]: m["defaults"].get("batchSize") for m in models if m["defaults"].get("batchSize")}
    assert shown and {model: n for model, n in shown.items() if n > 2 and model != "rfdetr_nano_obb"} == {}, shown


# ---------------------------------------------------------------- the file that vanishes after the last check

ENGINE = os.environ.get("MODU_GETITUNE_PYTHON", "")


@pytest.mark.skipif(not Path(ENGINE).is_file(), reason="Set MODU_GETITUNE_PYTHON to the separate GetiTune interpreter")
@pytest.mark.usefixtures("pretraining_enabled")
@pytest.mark.parametrize("model, name", [("efficientnet_b0", "분류 경량형"), ("efficientnet_b3", "분류 정밀형")])
def test_a_file_that_vanishes_after_the_last_check_ends_the_job_without_a_model(api_server, tmp_path, monkeypatch, model, name):  # noqa: F811
    """The whole way: the training is accepted, the file goes when the engine process begins, and the real engine reads it."""
    import socket
    import threading

    from backend.api.v2 import training_options
    from backend.tests.test_api_v2 import create, imported, wait
    from backend.tests.test_crosscheck_verdict import project_of

    app, api = api_server
    folder = tmp_path / "cache" if model == "efficientnet_b0" else tmp_path / "torch/hub/checkpoints"
    folder.mkdir(parents=True)
    file = folder / training_options.CACHE_FILES[model]
    file.write_bytes(b"present")
    wrapper, reached = tmp_path / "python", tmp_path / "reached"
    wrapper.write_text(f"""#!/bin/bash
case "$*" in *getitune_fit.py*) [[ -f "{file}" ]] && echo there > "{reached}"; rm -f -- "{file}";; esac
exec "{ENGINE}" "$@"
""")
    wrapper.chmod(0o755)
    seen, proxy = [], socket.create_server(("127.0.0.1", 0))

    def listen():
        while True:
            try:
                seen.append(proxy.accept()[0].recv(200))
            except OSError:
                return

    threading.Thread(target=listen, daemon=True).start()
    address = f"http://127.0.0.1:{proxy.getsockname()[1]}"
    for variable in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY"):
        monkeypatch.setenv(variable, address)
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", str(wrapper))
    monkeypatch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("TORCH_HOME", str(tmp_path / "torch"))
    monkeypatch.setattr(app.state, "v2_training_profile", "product")
    pid = create(api)
    imported(api, pid)
    base = f"/api/v2/projects/{pid}"
    body = dict(advanced=dict(model=model, pretrained=True, epochs=1))
    started = api.post(base + "/training", json=body)
    if started.status_code == 409:
        started = api.post(base + "/training", json=dict(body, confirmations=["pretrained_required"]))
    assert started.status_code == 202, started.text
    job = started.json()["id"]
    view = wait(api, pid, job, timeout=400)
    proxy.close()
    assert reached.is_file() and not file.exists()
    assert view["state"] == "failed" and f"‘{name}’ 모델의 사전 학습 파일이 없거나 손상되었습니다." in str(view), view
    assert seen == []
    project = project_of(app, pid)
    entry = store.job_entry(project, job)
    assert entry["last_state"] == "failed" and not entry.get("durationRecorded")
    assert not list(Path(project["models_dir"]).glob(f"{job}/**/*.onnx"))
    used = api.post(base + f"/models/{job}/predict", files={"file": ("a.png", b"x", "image/png")})
    chosen = api.put(base + "/operating-model", json={"modelId": job})
    assert used.status_code >= 400 and chosen.status_code >= 400
    assert store.metadata(project)[0].get("activeModelId") != job
