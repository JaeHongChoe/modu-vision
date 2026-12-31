"""What a return to the release before an upgrade would undo, apart from the records themselves.

A return puts the data back to an earlier time. Whatever a person has withdrawn since would hold again without a word:
a revoked line key opens the line, a removed member gets in, a withdrawn model passes parts. So everything that grants
something or decides a verdict is compared between the present data and the kept copy (upgrade_return.py), and every
difference is named. Which way a difference goes is not judged here: that is for the person who reads the list.

ENTRIES is the whole list. A store, a column or a setting this file does not know, or cannot read, is a row of its own
("비교하지 못함"), so that nothing new in the product stays silent. Standard library only: deploy/upgrade runs this file of
the new release with the Python of the old one.
"""

from contextlib import closing
import filecmp
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import sqlite3
from typing import NamedTuple
from urllib.parse import urlsplit

if __package__:
    from .team_upgrade_precheck import shown_name
else:
    from team_upgrade_precheck import shown_name

CHANGED, UNREAD = "change", "unread"
READING = (sqlite3.Error, OSError, ValueError, TypeError, KeyError, AttributeError, IndexError)
NOTHING = "없음"
ACCOUNTS = "accounts/accounts.sqlite"
FOLDERS = "inspection-folders.sqlite"
KEYS = "line-keys.sqlite"
ASSISTANT = "assistant/assistant.sqlite"
LEDGER = "v2/line-decisions.sqlite"
CATALOG = "v2/catalog.sqlite"
RESOURCES = "state/resource_leases.sqlite3"
JOBS = "state/jobs/ledger.sqlite3"


class Table(NamedTuple):
    """One entry kept as rows of a table. Every column is a key, shown, secret or known not to matter."""
    code: str
    label: str
    store: str                    # below the data folder, or below each project when it starts with v2/
    table: str
    keys: tuple
    shown: dict                   # column -> words
    secret: dict = {}             # column -> words; only that it differs is told
    other: tuple = ()             # counters, times and authors: no decision depends on them


TABLES = (
    Table("line_key", "라인 키", KEYS, "keys", ("id",), {"revoked": "폐기"}, {"digest": "키 값"},
          ("project", "window", "used")),
    Table("line_key_settings", "라인 키 설정", KEYS, "key_settings", ("id",),
          {"name": "이름", "monitor_since": "입력 감시"}),
    Table("account", "계정", ACCOUNTS, "users", ("id",),
          {"username": "사용자 이름", "administrator": "서버 관리자", "disabled": "사용 중지",
           "must_change_password": "비밀번호를 바꿔야 함"}, {"password_hash": "비밀번호", "salt": "비밀번호"}, ("display_name",)),
    Table("membership", "프로젝트 구성원", ACCOUNTS, "members", ("project_id", "user_id"), {"role": "역할"}),
    Table("legacy_grant", "이전 관리자의 프로젝트 권한", ACCOUNTS, "legacy_admin_grants", ("project_id", "user_id"), {}),
    Table("sso_account", "통합 로그인 계정", ACCOUNTS, "sso_accounts", ("user_id",),
          {"approved": "승인", "password_login": "비밀번호 로그인", "origin": "등록 방법"}, {}, ("at", "label")),
    Table("identity", "외부 로그인 연결", ACCOUNTS, "external_identities", ("provider", "issuer", "subject"),
          {"user_id": "계정"}),
    Table("folder", "검사 폴더", FOLDERS, "folders", ("id",),
          {"name": "이름", "input": "입력 폴더", "output": "출력 폴더", "outputName": "출력 이름"}, {}, ("legacy",)),
    Table("folder_permit", "허용한 서버 폴더", FOLDERS, "roots", ("id",), {"path": "경로", "pending": "승인 대기"}, {},
          ("at", "actor")),
    Table("label_input", "이름표를 읽는 폴더", FOLDERS, "label_inputs", ("folder_id",), {}, {"identity": "폴더 확인 값"}),
    Table("assistant_key", "도우미 설정", ASSISTANT, "settings", ("id",), {"config": "설정"}, {"secret": "도우미 키"}),
    Table("assistant_local_key", "사내 도우미 키", ASSISTANT, "local_secret", ("id",), {}, {"secret": "키"}),
    Table("assistant_subscription", "도우미 구독 사용", ASSISTANT, "subscription_settings", ("id",), {"enabled": "사용"}),
    Table("assistant_member", "구성원의 도우미 구독", ASSISTANT, "subscription_accounts", ("actor",), {},
          {"email": "구독 계정"}),
    Table("receiver", "판정 통보 주소", LEDGER, "hook", ("id",), {"url": "수신 서버"}, {"secret": "서명 암호"}),
    Table("mail_receiver", "메일 수신자", LEDGER, "mail_route", ("id",), {"recipients": "받는 사람"}, {},
          ("actor", "updated_at")),
    Table("unlinked_words", "사진과 연결하지 못한 불합격 기록에 따른 합격 보류", LEDGER, "unlinked_words",
          ("id",), {}, {}, ("run", "pid", "name", "why", "at")),
    Table("unread_runs", "검사 기록을 읽지 못해 합격 보류", LEDGER, "unread_runs", ("run",), {}, {}, ("at",)),
    Table("gpu_settings", "GPU 선택과 동시 학습 수", RESOURCES, "gpu_settings", ("id",), {"settings": "학습 제한"}),
    Table("reject_stop", "자동 불합격 중지", LEDGER, "reject_safety", ("model",), {"body": "중지"}),
)
# The other tables of the stores compared here, those of earlier releases too: records, counts, queues and logs. Nothing in
# them grants anything. A table that is neither here nor in TABLES is told as not compared.
# Of the change watch in the ledger:
# - ``ledger_identity``: which ledger this is. A ledger that was put back is another one, and the watch looks anew.
# - ``drift_order``: the order in which the records came in. It is filled again from the records where it is missing.
# - ``drift_note``: from which input a record came and whether it is left out, read from the record itself.
# - ``drift_recalls``: earlier passes on their way back to a person. A return of them ends a pass and never gives one.
LEFT = {store: set(names.split()) for store, names in {
    ACCOUNTS: """account_meta audit failures login_failures member_revisions member_uploads oidc_pending permission_audit
        projects quota_refusals selections sessions sso_pending""",
    FOLDERS: """audit data_folder folder_version former_names grants_review migration output_marks training_inputs
        training_recorded""",
    # key_errors.first_number is the first occurrence of the current uninterrupted error.
    KEYS: "audit key_errors key_input key_model_switches key_stats",
    ASSISTANT: "events runs uploads",
    RESOURCES: "devices leases member_jobs",
    JOBS: "artifacts attempts cancel_intents events jobs member_jobs meta migrations quotas",
    CATALOG: """excluded_photos import_receipts jobs label_order label_requests label_undo meta missed_defects missed_scans missed_truths
        model_files original_transfer parts photo_answers photo_assign photo_assignment_undo photo_changes photo_info photo_tags photo_writes photos
        prelabel_batches prelabel_calibrations prelabel_events repaired_preview_models session_reuse snapshot_photos snapshots suffixes
        transfer_rate""",
    # On upgrade, notice_pass_due starts with passes and uncertain receipts in notice_told and passes still in outbox.
    # Like those delivery records it is left out of the settings comparison. It remembers which decisions may need
    # a correction before removal, but grants no access and never decides a verdict.
    # On first creation, notice_corrections lists ended passes the receiver may still hold, including
    # uncertain receipts after a restore or before notice_told existed. It is outside the settings comparison.
    # It grants no access and never decides a verdict.
    # trend_waiting_changes starts with one marker on first open. Its sequence only invalidates
    # the cached review order. It grants no access and creates no decision or work to undo.
    LEDGER: """alert_first_failure alert_round_start carry_index carry_lines carry_pending carry_returned carry_runs
        commissioning_decisions commissioning_window copy_files copy_findings damaged_decisions decision_revisions decisions deleted_read deleted_words
        delivery_attempts drift_facts drift_fill drift_dirty drift_note drift_order drift_queued drift_recalls drift_sent export_copy_returns export_copy_started failed_alerts
        field_behind field_bundle_links field_bundle_size field_checks field_credit_recounts field_image_writes field_images field_notices field_policy field_recounts
        field_repairs field_review_state field_summary field_tallies field_tally_cohorts field_tally_delta field_tally_names
        field_tally_rows field_tally_units field_units hook_actor hook_revision input_stopped ledger_identity legacy_held line_copies
        line_findings line_question line_requests line_single_checked line_single_passes line_words live_copy_returns
        live_copy_returns_by_photo mail_accepted mail_active mail_attempts mail_coverage mail_failed mail_first_failure
        mail_manual_round mail_outbox mail_round_start manual_alert_round notice_change_items notice_changes notice_corrections notice_look
        notice_pass_due notice_place notice_receiver notice_start notice_told outbox photo_copies photo_decisions photo_disputes reject_alerts
        removal_revision restored_at restored_copies restored_folders restored_numbers restored_records restored_revision
        restored_runs review_pace sheet_changes sheet_choices trend_facts trend_line_reviews trend_lookup trend_lookup_fill
        trend_ready trend_run_passes trend_run_reviews trend_totals trend_types trend_waiting trend_waiting_changes unread_notices""",
}.items()}
LABELS = {ACCOUNTS: "계정", FOLDERS: "검사 폴더", KEYS: "라인 키", ASSISTANT: "도우미", RESOURCES: "학습 자원", JOBS: "작업",
          CATALOG: "사진 목록과 설정", LEDGER: "판정 기록"}
# The databases with nothing of this list in them, by the folder they lie in ({}: a project, *: one folder of any name).
# team_contents.py has the names of everything the product writes at the levels it lists. A database at any other place below
# the data folder, or under any other name, is told as not compared.
# ``drift-watch.sqlite`` holds the last look of the change watch and what each input has confirmed. It is no setting: where it is
# missing, from another version or of another ledger, every input waits for a full window of photos again.
STORES = {
    "": "inspection-copies.sqlite line-decisions.sqlite line-timing.sqlite",
    "accounts": "", "assistant": "", "state": "", "state/jobs": "",
    "projects": ".context.sqlite3 dataset_index.sqlite3 inspection_run_index.sqlite3 .v2-training-times.sqlite",
    "projects/{}": """comparison_jobs.sqlite3 configuration_changes.sqlite3 inspection_history.sqlite3 model_deployments.sqlite3
        upload-receipts.sqlite .v2-training-times.sqlite""",
    "projects/{}/v2": """anomaly-score-maps.sqlite shown.sqlite acceleration.sqlite evaluation-jobs.sqlite
        unseen-comparisons.sqlite drift-watch.sqlite photo-pixels.sqlite label-drafts.sqlite reading-drafts.sqlite smallest-defect.sqlite
        upload-receipts.sqlite""",
    "projects/{}/v2/inspections/*": "run.sqlite intake.sqlite",
    "projects/{}/v2/line-originals": "index.sqlite",
    "projects/{}/delivery": "observability.sqlite3 operator_reviews.sqlite3",
    "projects/{}/.retention": "retention.sqlite3",
    "projects/{}/runtime_service": "runtime_deployments.sqlite3 inspection_service.sqlite3",
    "projects/{}/fleet": "agents.sqlite3",
}
DATABASES = (".sqlite", ".sqlite3", ".db")
# Folders without data of the product. At the top of the data folder: what a return leaves where it is (upgrade_return.LEFT)
# and the small pictures, which are made again. Anywhere: an environment of Python or Node and what they keep for themselves.
NO_DATA = {"backups", "tmp", "cache", "lost+found", "thumbs", ".before-upgrade"}
ENVIRONMENT = {"__pycache__", ".cache", ".venv", "venv", "site-packages", "node_modules"}
FILE_BROWSER = "thumbs.db"   # what Windows writes beside pictures
FLAGS = {"revoked", "administrator", "disabled", "must_change_password", "approved", "password_login", "pending", "enabled",
         "suspended", "monitor_since"}

# Every key of a project's settings record is in one of the two. One that is in neither is told as not compared.
SETTINGS = {
    "reviewCapacity": "근무조당 확인 가능 수", "unnumberedParts": "번호 없는 사진의 부품 수 확인",
    "smallestDefectPixels": "찾아야 하는 가장 작은 불량 크기", "partCheckAllowed": "부품 직접 확인 합격",
    "activeModelId": "운영 모델", "designationRemoval": "운영 모델 지정 해제", "passRuleRevision": "자동 합격 기준 번호",
    "review_threshold": "판정 기준", "missRateTarget": "놓친 불량 비율 목표", "targetReviewShare": "확인으로 보낼 양품 비율",
    "autoPassMinimumDefects": "자동 합격에 필요한 확인 불량 수", "autoPassPolicyVersion": "자동 합격 규칙의 판",
    "autoOkOverride": "자동 합격 허용", "autoPassException": "자동 합격 예외", "legacyUnverifiedPass": "확인 전 자동 합격",
    "exceptionWithdrawal": "자동 합격 예외 해제", "missTargetReset": "놓친 불량 비율 목표 초기화",
    "minimumReset": "확인 불량 수 초기화", "passesBeforeTightening": "기준을 조이기 전의 합격 모델",
    "calibrations": "판정 기준 보정", "driftThresholds": "변화 감지 기준", "driftWatchSettings": "변화 감지 보류 설정",
    "driftHold": "변화 감지에 따른 자동 합격 보류", "inspectionRegion": "검사 영역과 가릴 영역",
    "secondCheckPercent": "두 사람 확인", "secondCheckBlind": "두 번째 확인 화면에서 앞선 판정 가림",
    "fieldAuditPercent": "현장 표본 확인 비율", "fieldPendingHours": "현장 표본 확인 기한",
    "goodOnlyStartingMode": "양품만으로 학습한 모델의 시작 조건", "lineOriginals": "라인 원본 보관 설정",
    "normal_label": "양품 이름표", "normal_aliases": "양품 이름표의 다른 이름", "normalRevision": "양품 이름표 지정 번호",
    "normalLabelRequired": "양품 이름표 지정 필요", "normalLabelCleared": "양품 이름표 비움",
    "explicit_roles": "양품 이름표를 직접 지정", "labels": "이름표 목록", "variant": "분류 방식",
    "directionEnabled": "방향 표시", "enhancementRecipe": "화질 개선 설정", "customSplit": "학습·평가 분할 설정",
    "labelAgreementThreshold": "이름표 일치 기준", "defectBook": "불량 종류 설명", "keepRecentModels": "최근 모델 보관 수",
    "watchBehindSeconds": "감시 지연 알림 기준",
    "projectRoles": "프로젝트 역할", "accessMode": "프로젝트 공개 범위", "teamDefaultRole": "팀 기본 역할",
    "projectOwner": "프로젝트 소유자", "members": "프로젝트 구성원의 역할",  # early releases kept the roles here
}
RECORDS = {
    "uprightPixels",  # Derived duplicate index, rebuilt from the photos.
    "labelRevision", "criterionEvents", "reviewCapacityAt", "restoreConfirmations", "evaluationSheets",
    "labelRequests", "labelRenames", "missedAgreements", "modelFiles",
    "version", "photos", "jobs", "photoTombstones", "replacedPhotos", "partitionsPending", "frozenTrainingSplits",
    "labelAgreements", "labelRejections", "labelClaimsReconciled", "expertFlags", "reviewResults", "reviewClaims",
    "archivedInspections", "inspectionReviewRevision", "designationHistory", "passCriterionHistory", "autoOkHistory",
    "calibrationHistory", "inspectionRegionHistory", "driftHoldHistory", "accessHistory", "mapNotes", "artifactAudit",
    "artifactAuditOffset", "import_keys", "fieldCandidates", "fieldComparisons", "fieldFrozenAt", "fieldHoldout",
    "usedRequests",       # the requests whose object was deleted
    "creationReceipt", "created_by", "account_user", "project_context", "driftReference", "driftWatch", "driftBaseline",
    "driftHoldNumber",    # how many holds there ever were: it only goes up; the hold itself is above
    "driftWatchStart",    # from which record on the watch compares
    "driftNotices",       # notices of the watch that are not queued yet
    "evaluationInputs",  # current photo contents and confirmed labels against each training manifest
    "evidenceUnits",  # which test photos of each training manifest are independent evidence
    "evaluationFilesNotedAt",  # when the files behind the stored evaluations of earlier models were noted
    "stateRevision",      # counts the saves
    "secondCheckFollow",  # what turning the check on still has to do; the setting itself is above
}
# Saved on the screen, one file each in server-settings: what they are called and how a number reads.
SERVER = {"copy-retention-days": ("검사 출력 사본 보관 기한", lambda days: f"{days:,}일" if days else "자동으로 지우지 않음"),
          "backup-keep": ("예약 백업 보관 개수", lambda count: f"{count:,}개")}
OTHERS = {"model_changed": "지정한 뒤에 모델 파일이 바뀌어 자동 합격 보류",
          "runtime": "모델의 검사 실행 가속", "live": "실시간 검사", "project": "프로젝트", "deleted": "지운 사진과 작업"}
ENTRIES = {**{entry.code: entry.label for entry in TABLES}, **{f"setting:{key}": label for key, label in SETTINGS.items()},
           **{f"server:{name}": label for name, (label, _) in SERVER.items()}, **OTHERS}


class Unread(Exception):
    """What this comparison does not know or cannot read. The text names it."""


def plain(value, limit=160):
    """Names come from people and machines. A terminal must show them, not obey them."""
    text = shown_name(str(value))
    return text if len(text) <= limit else text[:limit] + "…"


def words(value, flag=False):
    if flag:
        return "예" if value else "아니요"
    if value is None or value == "" or value == [] or value == {}:
        return NOTHING
    if isinstance(value, bool):
        return "켜짐" if value else "꺼짐"
    if isinstance(value, (list, tuple)):
        simple = all(not isinstance(item, (dict, list)) for item in value)
        return plain(", ".join(map(str, value))) if simple else f"항목 {len(value)}개"
    if isinstance(value, str) and "://" in value:  # the rest of an address may carry a credential
        return plain(urlsplit(value).hostname or "읽을 수 없는 주소")
    if isinstance(value, dict):
        simple = len(value) <= 6 and all(not isinstance(item, (dict, list)) for item in value.values())
        return plain(", ".join(f"{key} {words(item)}" for key, item in value.items())) if simple else f"항목 {len(value)}개"
    return plain(value)


def open_store(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30))


def tables(db):
    return {name for name, in db.execute("select name from sqlite_master where type='table'")}


def _present(path):
    if path.is_symlink() or path.exists() and not path.is_file():
        raise Unread("저장소가 일반 파일이 아님")
    return path.is_file()


def _content(entry, path):
    """({key: row}, columns), or None when the store or the table is not there."""
    if not _present(path):
        return None
    with open_store(path) as db:
        if entry.table not in tables(db):
            return None
        reader = db.execute(f"select * from {entry.table}")
        columns = [column[0] for column in reader.description]
        if missing := set(entry.keys) - set(columns):
            raise Unread(f"항목 {', '.join(sorted(missing))}이(가) 없음")
        rows = [dict(zip(columns, row)) for row in reader]
    return {tuple(row[key] for key in entry.keys): row for row in rows}, set(columns)


def pair(after, before):
    """Both values in words. Of two records only what differs between them."""
    if isinstance(after, dict) and isinstance(before, dict):
        differing = [key for key in {**before, **after} if after.get(key) != before.get(key)]
        after, before = ({key: side.get(key) for key in differing} for side in (after, before))
    return words(after), words(before)


def _shown(entry, column, value):
    if column in FLAGS:
        return words(value, flag=True)
    if entry.code == "reject_stop":
        return words(json.loads(value).get("suspended"), flag=True) if value else NOTHING
    if entry.code == "gpu_settings":
        settings = json.loads(value)
        allowed = settings["allowedGpuIndices"]
        devices = "모두" if allowed is None else words(allowed)
        return f"허용한 GPU {devices}, 동시 학습 최대 {words(settings['maxConcurrentJobs'])}건"
    if entry.code == "assistant_key" and value:
        return words(json.loads(value))
    if entry.table == "mail_route" and value and value.startswith("["):
        return words(json.loads(value))
    return words(value)


def _second_check(value):
    """Off or every pass: this release reads each stored value but 0 as every pass, the one before it as a share."""
    if value is None or type(value) is int and value == 0:
        return "꺼짐"
    return "모든 합격" if value == 100 else f"모든 합격(저장된 비율 {plain(value)})"


def _row(code, name, now, kept, *, project=None, field=None, identifier=None):
    if now == kept:
        now, kept = f"{now} (지금 내용)", f"{kept} (이전 내용)"
    return dict(kind=CHANGED, entry=code, label=ENTRIES[code], project=project and plain(project), name=plain(name),
                field=field, now=now, kept=kept, id=identifier)


def unread(label, why, *, project=None, code=None, identifier=None):
    return dict(kind=UNREAD, entry=code, label=label, project=project and plain(project), why=plain(why),
                **({"id": plain(identifier)} if identifier is not None else {}))


def _table_rows(entry, now_path, kept_path, name_of, project=None):
    now, kept = _content(entry, now_path), _content(entry, kept_path)
    if now is None and kept and kept[0]:
        raise Unread("지금 데이터에 저장소가 없음")
    known = {*entry.keys, *entry.shown, *entry.secret, *entry.other}
    for side in (now, kept):
        if side and (more := side[1] - known):
            raise Unread(f"이 도구가 모르는 항목 {', '.join(sorted(more))}")
        if side and side[0] and (less := {*entry.shown, *entry.secret} - side[1]) and side is now:
            raise Unread(f"항목 {', '.join(sorted(less))}이(가) 없음")
    now, kept = (now or ({}, set())), (kept or ({}, set()))
    for key in sorted({*now[0], *kept[0]}, key=str):
        after, before = now[0].get(key), kept[0].get(key)
        title, identifier = name_of(entry, key, after or before), "/".join(map(str, key))
        if after is None or before is None:
            row = after or before
            said = ", ".join(f"{label} {_shown(entry, column, row.get(column))}" for column, label in entry.shown.items())
            values = (NOTHING, said or "있음") if after is None else (said or "있음", NOTHING)
            yield _row(entry.code, title, *values, project=project, identifier=identifier)
            continue
        for column, label in entry.shown.items():
            told = _shown(entry, column, after[column]), _shown(entry, column, before.get(column))
            if entry.code == "assistant_key" and after[column] and before.get(column):
                told = pair(json.loads(after[column]), json.loads(before[column]))
            # An older release without the column had nothing there: only a value that says something differs.
            same = (told[0] == told[1] if column in FLAGS or entry.code == "reject_stop" else
                    after[column] == before[column] if column in before else not after[column])
            if not same:
                yield _row(entry.code, title, *told, project=project, field=label, identifier=identifier)
        for label in dict.fromkeys(entry.secret.values()):
            columns = [column for column, words_ in entry.secret.items() if words_ == label]
            if any(after[column] != before.get(column) for column in columns):
                # A copy made from a backup holds no secret at all: nothing comes back in its place.
                told = (word if any(side.get(column) for column in columns) else NOTHING
                        for side, word in ((after, "새 값"), (before, "이전 값")))
                yield _row(entry.code, title, *told, project=project, field=label, identifier=identifier)


def _unknown_tables(store, now_path, kept_path):
    """The tables of a compared store that this file does not know and that a return would change."""
    known = LEFT[store] | {entry.table for entry in TABLES if entry.store == store}

    def content(path):
        if not _present(path):
            return {}
        with open_store(path) as db:
            return {name: db.execute('select * from "' + name.replace('"', '""') + '"').fetchall()
                    for name in tables(db) - known if not name.startswith("sqlite_")}

    now, kept = content(now_path), content(kept_path)
    return sorted(name for name in {*now, *kept} if now.get(name, []) != kept.get(name, []))


def _databases(root, project):
    """The names below ``root`` (the data folder, or a ``project``) of every database in it, at any depth. A link is followed
    nowhere. A project is walked by itself, and one that is being deleted is none."""
    def failed(error):
        if not isinstance(error, FileNotFoundError):   # gone since its folder was read
            raise error

    for here, folders, files in os.walk(root, onerror=failed):
        below = Path(here).relative_to(root)
        folders[:] = [name for name in folders if name not in ENVIRONMENT and not (
            not project and (not below.parts and (name in NO_DATA or name.startswith(".after-upgrade-"))
                             or below.parts == ("projects",) and (not name.startswith(".") or name.startswith(".deleted-"))))]
        for name in files:
            if name.endswith(DATABASES) and name.lower() != FILE_BROWSER:
                yield (below / name).as_posix()


def _known_store(name, project):
    if name in LEFT and name.startswith("v2/") == project:
        return True
    folder, _, file = name.rpartition("/")
    place = "/".join(filter(None, ("projects/{}" if project else "", folder)))
    return any(place.count("/") == known.count("/") and fnmatchcase(place, known) and file in names.split()
               for known, names in STORES.items())


def _same_store(now, kept):
    """Would a return change nothing in this database? What was written last can lie in its log (``-wal``) only."""
    if not (_present(now) and _present(kept) and filecmp.cmp(now, kept, shallow=False)):
        return False
    logs = [path.with_name(path.name + "-wal") for path in (now, kept)]
    logs = [path.read_bytes() if path.is_file() else b"" for path in logs]
    if logs[0] == logs[1]:
        return True
    with open_store(now) as after, open_store(kept) as before:   # a log can hold what the file has already
        return list(after.iterdump()) == list(before.iterdump())


def _unknown_stores(now, kept, project):
    """The same for the databases themselves: every one below the data folder, or below a ``project``, that this file does not
    know by its place and name."""
    for name in sorted({name for root in (now, kept) for name in _databases(root, project) if not _known_store(name, project)}):
        try:
            same = _same_store(now / name, kept / name)
        except (Unread, *READING):
            same = False   # it is named all the more
        if not same:
            yield name


def _settings(folder):
    """The settings record of a project, {} for one without."""
    path = folder / CATALOG
    if not _present(path):
        return None
    with open_store(path) as db:
        if "meta" not in tables(db):
            return None
        row = db.execute("select body from meta where id=1").fetchone()
    value = json.loads(row[0]) if row and row[0] else {}
    if not isinstance(value, dict):
        raise Unread("설정 기록의 모양이 다름")
    return value


def _setting_rows(now, kept, title, users):
    def stopped(state):
        files = state.get("modelFiles") or {}
        return files["modelId"] if files.get("changedAt") else None

    model = stopped(now)
    if model and model != stopped(kept):
        yield _row("model_changed", model, "보류", "보류 해제", project=title, identifier=model)
    for key in sorted({*now, *kept} - RECORDS):
        after, before = now.get(key), kept.get(key)
        if after == before:
            continue
        if key not in SETTINGS:
            yield unread(f"프로젝트 설정 {plain(key)}", "이 도구가 모르는 설정", project=title)
        elif key == "projectRoles":
            after, before = after or {}, before or {}
            for user in sorted({*after, *before}):
                if after.get(user) != before.get(user):
                    yield _row(f"setting:{key}", users.get(user, user), words(after.get(user)), words(before.get(user)),
                               project=title, identifier=user)
        elif key == "secondCheckPercent":
            yield _row(f"setting:{key}", SETTINGS[key], _second_check(after), _second_check(before), project=title,
                       identifier=key)
        else:
            yield _row(f"setting:{key}", SETTINGS[key], *pair(after, before), project=title, identifier=key)


def _runtime(folder):
    """{model: the accelerated runtime it judges with}."""
    found = {}
    for path in folder.glob("models/*/acceleration.json"):
        found[path.parent.name] = json.loads(path.read_text(encoding="utf-8"))["runtime"]
    return found


def _jobs(root):
    path = root / JOBS
    if not _present(path):
        return {}
    with open_store(path) as db:
        return dict(db.execute("select id,state from jobs where kind='inspection'")) if "jobs" in tables(db) else {}


def _live(folder, states):
    """{live inspection: ended, paused or running}."""
    # watch_stop.number identifies a pause or error for resume. It is not a change of operating state.
    found = {}
    for path in sorted(folder.glob("v2/inspections/[!.]*/run.sqlite")):
        if path.is_symlink() or path.parent.is_symlink():
            continue
        with open_store(path) as db:
            if "watch_state" not in tables(db):
                continue
            paused = db.execute("select paused from watch_state").fetchone()
        state = states.get(path.parent.name)
        found[path.parent.name] = ("끝냄" if state == "aborted" else "일시 정지" if paused and paused[0] else "계속")
    return found


def _missing_ids(now, kept):
    counts = {}
    for table, label in (("photos", "사진"), ("jobs", "작업")):
        ids = []
        for folder in (now, kept):
            path = folder / CATALOG
            if not _present(path):
                ids.append(set())
                continue
            with open_store(path) as db:
                ids.append({row[0] for row in db.execute(f"select id from {table}")} if table in tables(db) else set())
        if gone := ids[1] - ids[0]:
            counts[label] = len(gone)
    return counts


def _title(folder):
    try:
        return json.loads((folder / "project.json").read_text(encoding="utf-8")).get("name") or folder.name
    except (OSError, ValueError, AttributeError):
        return folder.name


def _server_setting(root, name):
    path = root / "server-settings" / f"{name}.json"
    if not _present(path):
        return "서비스 환경의 값"
    if path.is_symlink() or path.parent.is_symlink():
        raise Unread("바로 가기")
    return SERVER[name][1](json.loads(path.read_text(encoding="utf-8"))["value"])


def compare(data, kept, back=()):
    """One row per difference of ENTRIES between the data folder and the kept copy, and one per entry not compared.
    ``back``: the names in the data folder that a return which was cut short has exchanged already. They are not compared."""
    rows = []

    def add(label, found, project=None, code=None):
        try:
            rows.extend(found())
        except Unread as exc:
            rows.append(unread(label, exc, project=project, code=code))
        except READING as exc:
            rows.append(unread(label, f"읽을 수 없음({type(exc).__name__})", project=project, code=code))

    def projects(root):
        folder = root / "projects"
        if "projects" in back:
            return {}
        return {path.name: path for path in sorted(folder.iterdir())
                if not path.is_symlink() and path.is_dir() and not path.name.startswith(".")} if folder.is_dir() else {}

    now_projects, kept_projects = projects(data), projects(kept)
    titles, users, key_names, states = {}, {}, {}, ({}, {})
    for folder in (*kept_projects.values(), *now_projects.values()):
        title = _title(folder)
        titles[folder.name] = titles[folder.name.rsplit("-", 1)[-1]] = title
    for root in (kept, data):  # names only; what cannot be read is told by its own entry below
        for path, query, target in ((ACCOUNTS, "select id,username from users", users),
                                    (KEYS, "select id,name from key_settings", key_names)):
            try:
                with open_store(root / path) as db:
                    target.update(db.execute(query))
            except READING:
                pass
    try:
        states = ({}, {}) if "state" in back else (_jobs(data), _jobs(kept))
    except READING as exc:
        rows.append(unread(OTHERS["live"], f"읽을 수 없음({type(exc).__name__})", code="live"))

    def name_of(entry, key, row):
        if entry.store == KEYS:
            of = titles.get(row.get("project"))
            return " · ".join(filter(None, (of, key_names.get(key[0]) or key[0])))
        if entry.code in ("membership", "legacy_grant"):
            return f"{titles.get(key[0], key[0])} · {users.get(key[1], key[1])}"
        if entry.code == "sso_account":
            return users.get(key[0], key[0])
        if entry.code == "identity":
            return users.get(row["user_id"], row["user_id"])
        return row.get("username") or row.get("name") or row.get("path") or (entry.label if key == (1,) else key[0])

    for entry in TABLES:
        if not entry.store.startswith("v2/") and entry.store.split("/")[0] not in back:
            add(entry.label, lambda entry=entry: list(_table_rows(entry, data / entry.store, kept / entry.store, name_of)),
                code=entry.code)
    for name, (label, _) in SERVER.items():
        def server(name=name, label=label):
            now, before = _server_setting(data, name), _server_setting(kept, name)
            return [_row(f"server:{name}", label, now, before, identifier=name)] if now != before else []
        if "server-settings" not in back:
            add(label, server, code=f"server:{name}")
    def unknown(now, before, project=None, place=""):
        """What a newer release put beside the entries of this file: tables in the stores that are compared, and stores."""
        for store in LEFT:
            if store.startswith("v2/") == (project is not None) and (project or store.split("/")[0] not in back):
                add(LABELS[store], lambda store=store: [
                    unread(LABELS[store], f"이 도구가 모르는 표 {', '.join(map(plain, names))}", project=project)
                    for names in [_unknown_tables(store, now / store, before / store)] if names], project)
        add("저장소", lambda: [unread("저장소", "이 도구가 모르는 저장소", project=project, identifier=place + name)
                            for name in _unknown_stores(now, before, project is not None)
                            if project or name.split("/")[0] not in back], project)

    unknown(data, kept)
    for name in sorted({*now_projects, *kept_projects}):
        now, before, title = now_projects.get(name), kept_projects.get(name), titles[name]
        if before is None:
            continue  # a project made since is lost as a whole: upgrade_return.losses names it
        if now is None:
            rows.append(_row("project", title, "지움", "다시 나타남", identifier=name))
            continue
        if (before / "project.json").is_file() and not (now / "project.json").is_file():
            rows.append(_row("project", _title(before), "설명 파일 없음", "설명 파일 있음", identifier=name))

        def settings(now=now, before=before, title=title):
            after, earlier = _settings(now), _settings(before)
            if after is None and earlier:
                raise Unread("지금 데이터에 설정 기록이 없음")
            return list(_setting_rows(after or {}, earlier or {}, title, users))

        def runtime(now=now, before=before, title=title):
            after, earlier = _runtime(now), _runtime(before)
            return [_row("runtime", model, words(after.get(model)), words(earlier.get(model)), project=title,
                         identifier=model)
                    for model in sorted({*after, *earlier}) if after.get(model) != earlier.get(model)]

        def live(now=now, before=before, title=title):
            after, earlier = _live(now, states[0]), _live(before, states[1])
            return [_row("live", run, after.get(run, "지움"), state, project=title, identifier=run)
                    for run, state in earlier.items() if after.get(run, "지움") != state]

        def deleted(now=now, before=before, title=title):
            return [_row("deleted", label, f"{count:,}개 지움", "다시 나타남", project=title, identifier=label)
                    for label, count in _missing_ids(now, before).items()]

        add("프로젝트 설정", settings, title, "settings")
        unknown(now, before, title, f"projects/{name}/")
        for entry in TABLES:
            if entry.store.startswith("v2/"):
                add(entry.label, lambda entry=entry, now=now, before=before, title=title: list(
                    _table_rows(entry, now / entry.store, before / entry.store, name_of, title)), title, entry.code)
        add(OTHERS["runtime"], runtime, title, "runtime")
        add(OTHERS["live"], live, title, "live")
        add(OTHERS["deleted"], deleted, title, "deleted")
    return rows


def sentence(row):
    """One line an installer can act on."""
    place = " · ".join(filter(None, (row["label"], row["project"])))
    if row["kind"] == UNREAD:
        return f"비교하지 못함: {place}{' · ' + row['id'] if row.get('id') else ''} ({row['why']})"
    name = "" if row["name"] == row["label"] else f" · {row['name']}"
    field = f" · {row['field']}" if row["field"] else ""
    return f"{place}{name}{field}: 지금 {row['now']} → 되돌리면 {row['kept']}"
