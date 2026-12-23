"""The term change tool: particles follow the new word, unknown forms stay and are listed, a second run changes nothing."""
from __future__ import annotations

import importlib.util
import re
import subprocess
from collections import Counter
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "rebuild" / "apply_terms.py"
_spec = importlib.util.spec_from_file_location("apply_terms", SOURCE)
terms = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(terms)


@pytest.mark.parametrize("before, after", [
    ("이름표가", "라벨이"), ("이름표를", "라벨을"), ("이름표는", "라벨은"), ("이름표와", "라벨과"),
    ("이름표로", "라벨로"), ("이름표로는", "라벨로는"), ("이름표라고", "라벨이라고"), ("이름표입니다", "라벨입니다"),
    ("이름표예요", "라벨이에요"), ("이름표였습니다", "라벨이었습니다"), ("이름표나", "라벨이나"), ("이름표란", "라벨이란"),
    ("이름표의", "라벨의"), ("이름표마다", "라벨마다"), ("이름표별로", "라벨별로"), ("이름표에서", "라벨에서"),
    ("이름표와의", "라벨과의"), ("이름표이므로", "라벨이므로"), ("이름표", "라벨"),
    ("`이름표`를", "`라벨`을"), ("‘이름표’는", "‘라벨’은"), ("**이름표**가", "**라벨**이"),
    ("이름표(불량 종류)를 고릅니다", "라벨(불량 종류)을 고릅니다"), ("이름표·박스", "라벨·박스"),
])
def test_the_particle_follows_the_new_word(before, after):
    assert terms.words(before) == after
    assert terms.words(after) == after


@pytest.mark.parametrize("text", ["이름표하지 않습니다", "이름표쓰기", "양품 이름표${ok ? '이므로' : '가 아니므로'}"])
def test_an_unknown_form_is_left_and_listed(text):
    left: list = []
    assert terms.words(text, left) == text
    assert len(left) == 1


@pytest.mark.parametrize("before, after", [
    ("이름표를 붙입니다", "라벨을 지정합니다"), ("이름표를 나중에 붙여도", "라벨을 나중에 지정해도"),
    ("이름표(양품·불량)를 붙인 뒤", "라벨(양품·불량)을 지정한 뒤"), ("붙인 이름표가", "지정한 라벨이"),
    ("이름표가 붙은 사진", "라벨이 지정된 사진"), ("이름표 붙이기", "라벨 지정"), ("비교 묶음이 같은", "자료 구성이 같은"),
])
def test_the_verb_changes_with_the_word(before, after):
    families: Counter = Counter()
    assert terms.words(before, families=families) == after
    assert sum(families.values()) == 1


def test_code_that_reads_both_words_keeps_both():
    for literal in terms.KEEP:
        assert terms.words(f"x {literal} y") == f"x {literal} y"


def test_links_follow_the_headings():
    assert terms.anchors("(quality.md#3-사진과-이름표-등록)") == "(quality.md#3-사진과-라벨-등록)"
    assert terms.anchors("'사진과-이름표-보기'") == "'사진과-라벨-보기'"
    assert terms.anchors("'administrator', '운영-모델-지정']") == "'administrator', '운영-모델-지정배포']"
    assert terms.anchors("(#운영-모델-지정)") == "(#운영-모델-지정배포)"
    assert terms.anchors("(#운영-모델-지정-창)") == "(#운영-모델-지정-창)"


def test_the_trade_word_stands_beside_the_first_mention_only():
    text = "# 놓친 불량\n\n`놓친 불량`과 ‘놓친 불량’은 화면의 말입니다. 놓친 불량 정정, 사진(놓친 불량)과 놓친 불량을 보고 놓친 불량(미검)을 셉니다.\n"
    done = terms.beside(text)
    assert done == ("# 놓친 불량\n\n`놓친 불량`과 ‘놓친 불량’은 화면의 말입니다. "
                    "놓친 불량 정정, 사진(놓친 불량)과 놓친 불량(미검)을 보고 놓친 불량을 셉니다.\n")
    assert terms.beside(done) == done


def test_every_sentence_written_by_hand_is_stable():
    for where, before, after in terms.EDITS:
        re.compile(where)
        assert before != after and before not in after, before
        for _, other, _ in terms.EDITS:
            assert other not in after or other == before, (other, after)
        assert terms.words(after) == after, after


@pytest.mark.parametrize("path, name", [
    ("web/src/messages.ts", "web copy"), ("web/src/messages.record.test.ts", "web tests"),
    ("web/e2e-http/journey.spec.ts", "browser specs"), ("backend/api/v2/store.py", "server sentences"),
    ("backend/tests/test_api_v2_reports.py", "backend tests"), ("docs/manual/quality.md", "manual"),
    ("README.md", "README"), ("docs/rebuild/copy-audit-2026-12-22.md", None), ("web/src/api/generated.ts", None),
    ("web/src/api/fake/sampleReport.ts", None),
    ("scripts/rebuild/apply_terms.py", None), ("scripts/tests/test_apply_terms.py", None),
])
def test_the_areas(path, name):
    assert terms.area(path) == name


@pytest.fixture
def tree(tmp_path):
    def write(path, data):
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data.encode("utf-8"))
    write("web/src/messages.ts", "  a: '이름표를 고르십시오.',\r\n  b: '이름표하지',\r\n")
    write("web/src/messages.test.ts", "expect(a).toBe('이름표를 고르십시오.');\n")
    write("docs/manual/verification-findings.md", "이름표는 그날의 말입니다. [보기](quality.md#이름표-보기)\n")
    write("docs/research/note.md", "이름표를\n")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
    return tmp_path


def content(tree):
    return {p.relative_to(tree).as_posix(): p.read_bytes().decode("utf-8")
            for p in tree.rglob("*") if p.is_file() and ".git" not in p.relative_to(tree).parts}


def test_check_writes_nothing_and_shows_both_sentences(tree, capsys):
    before = content(tree)
    assert terms.main(["--check", "--root", str(tree)]) == 3
    out = capsys.readouterr().out
    assert content(tree) == before
    assert "- a: '이름표를 고르십시오.'," in out and "+ a: '라벨을 고르십시오.'," in out
    assert "left for a hand (1):" in out and "web/src/messages.ts:2: b: '이름표하지'," in out


def test_apply_changes_a_sentence_and_its_test_once(tree, capsys):
    terms.main(["--apply", "--root", str(tree)])
    once = content(tree)
    assert once["web/src/messages.ts"] == "  a: '라벨을 고르십시오.',\r\n  b: '이름표하지',\r\n"
    assert once["web/src/messages.test.ts"] == "expect(a).toBe('라벨을 고르십시오.');\n"
    assert once["docs/manual/verification-findings.md"] == "이름표는 그날의 말입니다. [보기](quality.md#라벨-보기)\n"
    assert once["docs/research/note.md"] == "이름표를\n"
    capsys.readouterr()
    terms.main(["--apply", "--root", str(tree)])
    assert content(tree) == once
    assert "all: 0 files, 0 sentences" in capsys.readouterr().out
