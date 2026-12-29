"""승인 카드는 화면의 이름으로 말합니다. 쓰는 도구 모두의 카드를 열어 내부 번호와 라틴 문자 코드가 없는지 봅니다.

도구 목록은 제품의 도구 등록부에서 읽습니다. 카드가 열리지 않는 도구는 요청 형식의 모든 값과 항목을 봅니다."""

import json
import re

import pytest

from backend.assistant import card_names
from backend.assistant.approval_labels import FIELDS, display
from backend.tests.assistant_every_tool import Everything, call_every
from backend.tests.test_api_v2_prelabel import prelabel_project  # noqa: F401
from backend.tests.test_assistant_reads_change_nothing_2026_12_22 import NO_CARD
from backend.tests.test_crosscheck_astra_round2_2026_12_22 import server  # noqa: F401
from backend.tests.test_crosscheck_astra_round3_2026_12_22 import stop_transport
from backend.tests.test_team_assistant import session  # noqa: F401

pytest_plugins = ["backend.tests.test_team_server"]

# An id of a photo, model, snapshot, run, key or record, and any other long number of the server.
NUMBER = re.compile(r"(?<![0-9a-zA-Z])(?:p_|s_|job_|label_)?[0-9a-f]{12,}(?![0-9a-zA-Z])|\b(?:job|p|s|label)_[0-9a-f]+")
WORDS = re.compile(r"(?:사진|모델|검사|작업|프로젝트|보고서|스냅샷|저장한 시점|결정|판정|수정) (?:번호|ID)\b|초안 버전")
CODE = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*")
# What people of this project have typed themselves, and the format that the page calls by the same word.
TYPED = {"crack", "member", "admin"}
HANGUL = re.compile("[가-힣]")


def visible(card):
    """Every text of a card that somebody reads without opening the technical details."""
    target = card["target"]
    yield "text", card["text"]
    if card.get("loss"):
        yield "loss", card["loss"]
    for row in card["writeValues"]["rows"]:
        yield row["path"], row["label"]
        if not row.get("technical"):
            for field in ("value", "defaultValue", "storedValue"):
                if field in row:
                    yield row["path"], row[field]
    for line in [*(target.get("modelLines") or []), *((target.get("writeChange") or {}).get("lines") or [])]:
        yield "line", line
    for photo in target.get("cardPhotos") or []:
        yield "photo", photo["name"]
        yield "photo", photo["label"]
    for name in (target.get("photoNames") or {}).values():
        yield "photo", name
    item = target.get("reviewItem") or {}
    for field in ("photoName", "inspection", "partId"):
        if item.get(field):
            yield "item", item[field]


def faults(card):
    found = []
    for place, text in visible(card):
        if NUMBER.search(text) or WORDS.search(text) or CODE.fullmatch(text) and text not in TYPED:
            found.append((place, text))
    return found


@pytest.mark.usefixtures("opened_release")
def test_no_card_of_a_writing_tool_shows_an_internal_number_or_a_code(  # noqa: F811
        session, prelabel_project, monkeypatch, tmp_path_factory):
    it = Everything(session, prelabel_project, monkeypatch, tmp_path_factory.mktemp("folders"), decided=True)
    it.upload()
    stop_transport(it.app)
    calls = [(name, args) for name, args in it.arguments() if it.tools[name]["approval"]]
    outcomes = call_every(session, it.pid, calls, handles=it.uploads.values())
    cards = {name: outcome["card"] for name, outcome in outcomes.items() if outcome["card"]}
    assert {name for name, _ in calls} - cards.keys() <= NO_CARD.keys() and len(cards) > 35
    assert {name: found for name, card in cards.items() if (found := faults(card))} == {}
    # The number itself goes along for the technical details, and only there.
    row = next(row for row in cards["flag_expert" if "flag_expert" in cards else "exclude_photos"]["writeValues"]["rows"]
               if row.get("id") in it.photos)
    assert row["value"].endswith(".png")
    # A photo without a name is said once: 이름을 확인할 수 없는 사진, not 사진 이름을 확인할 수 없는 사진.
    assert not [text for card in cards.values() for _, text in visible(card) if re.search(r"(사진|검사|모델) 이름을 확인할", text)]
    # Neither the names nor the numbers of the card reach the provider.
    for name, outcome in outcomes.items():
        assert "writeValues" not in json.dumps(outcome["provider"], ensure_ascii=False), name


@pytest.mark.usefixtures("opened_release")
def test_a_thing_without_a_name_is_said_to_have_none(session, prelabel_project, monkeypatch):  # noqa: F811
    it = Everything(session, prelabel_project, monkeypatch)
    runtime = it.app.state.assistant
    for kind in {card_names.PHOTO, card_names.MODEL, card_names.RUN, card_names.JOB, card_names.SNAPSHOT}:
        assert HANGUL.search(card_names.unknown(kind)) and not NUMBER.search(card_names.unknown(kind))
    told = card_names.names(it.app.state.core, "admin", "delete_photo", dict(project_id=it.pid, photo_id="p_" + "e" * 32), {})
    assert (card_names.PHOTO, "p_" + "e" * 32) not in told and runtime.entries


def options(schema, field=None):
    """``(field, value, schema)`` of every fixed choice, and ``(field, None, schema)`` of every field of a request."""
    for name, child in (schema.get("properties") or {}).items():
        yield name, None, child
        yield from options(child, name)
    for child in [*schema.get("anyOf", ()), *schema.get("allOf", ()), *([schema["items"]] if "items" in schema else ())]:
        yield from options(child, field)
    for value in schema.get("enum", ()):
        yield field, value, schema


def test_every_choice_and_every_number_of_a_writing_tool_has_words(session):  # noqa: F811
    """Also of the tools whose card this project cannot open."""
    app, _ = session
    codes, numbers = set(), set()
    for name, tool in app.state.assistant.entries.items():
        if not tool["approval"]:
            continue
        for field, value, schema in options(tool["schema"]):
            if value is None:
                if (re.search(r"(?:^id|_id|Id|Ids|[rR]evisions?|Hash|Digest)$", field) and not field.startswith("expected")
                        and not card_names.kind(name, field) and field not in card_names.TECHNICAL):
                    numbers.add((name, field))
            elif isinstance(value, str) and field in FIELDS and CODE.fullmatch(shown := display(field, value, schema)):
                codes.add((name, field, shown))
    assert codes == set()
    assert numbers <= OWN_WORDS, numbers - OWN_WORDS


# The group number of an inspection is a text that a person gave. A copy of an inspection has none: its card is refused with
# one (``operation_preview``).
OWN_WORDS = {("inspect_folder", "bundleId"), ("inspect_uploaded", "bundleId"), ("copy_inspection", "bundleId")}


@pytest.mark.parametrize("text", ["p_" + "a" * 32, "job_abc123", "b" * 32, "모델 번호 abcdef", "hold_until_verified", "초안 버전 · 3"])
def test_the_check_itself_finds_a_number_and_a_code(text):
    card = dict(text="확인하십시오.", target={}, writeValues=dict(rows=[dict(path="body.x", label="값", value=text)]))
    assert faults(card)
