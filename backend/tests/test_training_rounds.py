"""Which validated round a training keeps, and what a person reads when none is left (S151). No engine runs here."""
import pytest

from backend.api.v2 import search_jobs, training_history
from backend.engine.training_rounds import (FROM_NOTHING_EXIT, FROM_WEIGHTS_EXIT, NOTHING_LEARNED, SWITCHED_OFF_EXIT,
                                            kept_round, nothing_learned, nothing_learned_exit, tells_nothing)


def raw(code):
    return (f"RuntimeError: getitune 학습 엔진이 오류로 끝났습니다 (종료 코드 {code}). "
            "자세한 내용은 학습 작업 폴더의 local_worker.log에 있습니다.")


def rounds(*counts, defects=9, goods=18):
    return [dict(epoch=n, missed=missed, rejected=rejected, defects=defects, goods=goods)
            for n, (missed, rejected) in enumerate(counts, 1)]


@pytest.mark.parametrize("counts, kept", [
    # The walk of 2026-12-23: round 3 calls every photo a defect, a later one gets 22 of 27 right with two misses.
    ([(9, 0), (9, 0), (0, 18), (2, 3)], 4),
    ([(2, 3), (0, 18)], 1),
    # Among usable rounds the order stays: fewest missed defects, then fewest over-rejects, then the earliest.
    ([(1, 0), (0, 17), (0, 5), (0, 6)], 3),
    ([(1, 4), (1, 2), (1, 2)], 2),
    ([(0, 0)], 1),
    # Rejecting all good photos while missing a defect is still two answers.
    ([(1, 18)], 1),
    # Finding one defect of nine is enough to be kept when no round does better.
    ([(9, 1), (8, 0), (0, 18), (9, 0)], 2),
])
def test_the_kept_round_tells_the_two_kinds_apart(counts, kept):
    chosen = kept_round(rounds(*counts))
    assert chosen["epoch"] == kept
    assert not nothing_learned(rounds(*counts))


@pytest.mark.parametrize("counts", [
    [(0, 18), (0, 18), (0, 18)],
    [(9, 0), (9, 0)],
    [(9, 0), (0, 18), (9, 0)],
    [(0, 18)],
    [(9, 3)],
], ids=["every round rejects everything", "every round passes everything", "both in turn", "a single round",
        "no defect found and three good photos rejected"])
def test_no_round_is_kept_when_none_tells_the_kinds_apart(counts):
    assert kept_round(rounds(*counts)) is None
    assert nothing_learned(rounds(*counts))


@pytest.mark.parametrize("counts, kept", [
    ([(0, 10), (10, 1)], None),
    ([(10, 0), (0, 10), (10, 3)], None),
    ([(0, 10), (9, 0), (10, 3)], (9, 0)),
])
def test_a_round_that_finds_no_defect_is_never_kept(counts, kept):
    """Ten defects and ten good photos. A model that misses every defect must not come out of a training."""
    seen = rounds(*counts, defects=10, goods=10)
    chosen = kept_round(seen)
    assert (chosen and (chosen["missed"], chosen["rejected"])) == kept
    assert nothing_learned(seen) is (kept is None)


def test_with_defects_alone_only_a_round_that_finds_none_is_dropped():
    """People often label only photos with a defect, so the validation photos may hold no good one."""
    found = rounds((2, 0), (0, 0), (0, 0), defects=4, goods=0)
    assert not any(map(tells_nothing, found))
    assert kept_round(found)["epoch"] == 2 and not nothing_learned(found)
    late = rounds((4, 0), (1, 0), (0, 0), defects=4, goods=0)
    assert kept_round(late)["epoch"] == 3 and not nothing_learned(late)
    none = rounds((4, 0), (4, 0), defects=4, goods=0)
    assert kept_round(none) is None and nothing_learned(none)


def test_validation_photos_without_a_defect_decide_nothing():
    only_goods = rounds((0, 3), (0, 0), (0, 4), defects=0, goods=4)
    assert kept_round(only_goods) is None and not nothing_learned(only_goods)
    assert kept_round([]) is None and not nothing_learned([])


def test_the_round_kept_so_far_is_the_round_kept_at_the_end():
    """The training writes its checkpoint whenever the newest round is the kept one."""
    seen, saved = [], None
    for row in rounds((0, 18), (3, 1), (9, 0), (1, 6), (1, 6), (0, 18), (1, 2)):
        seen.append(row)
        if kept_round(seen) is row:
            saved = row
    assert saved is kept_round(seen) and saved["epoch"] == 7


def test_the_only_good_photo_does_not_decide_which_round_is_kept():
    """R102, the examiner's pair: nine defects and one good photo. The round that finds every defect is the better one."""
    seen = rounds((0, 1), (8, 0), defects=9, goods=1)
    assert kept_round(seen)["epoch"] == 1 and not nothing_learned(seen)
    # Two rejected good photos are an answer that never changes.
    assert kept_round(rounds((0, 2), (8, 0), defects=9, goods=2))["epoch"] == 2


def test_a_training_without_a_kept_round_fails_with_a_reason_and_a_next_step():
    for code, sentence in NOTHING_LEARNED.items():
        assert training_history.explain(raw(code)) == {"code": "nothing_learned", "detail": sentence}
        assert sentence.startswith("학습하지 못했습니다.") and sentence.endswith("십시오.")
        # Other exit codes stay what they were.
        other = raw(f"{code}0")
        assert training_history.explain(other) == {"code": "unknown", "detail": other}


def test_the_missing_file_comes_first_and_only_when_no_file_was_used():
    without, used = NOTHING_LEARNED[FROM_NOTHING_EXIT], NOTHING_LEARNED[FROM_WEIGHTS_EXIT]
    order = [without.index(word) for word in ("사전 학습 파일 없이", "관리자에게", "고급 학습", "사진을 늘려")]
    assert order == sorted(order)
    assert "파일" not in used and "사진을 늘려" in used
    # From nothing every strength is the same training (R161), so no sentence sends anybody to a strength.
    assert not any("강도" in sentence for sentence in NOTHING_LEARNED.values())


def test_a_person_who_switched_the_file_off_is_not_sent_to_the_administrator():
    """S360: the file is installed, so asking for it is the wrong advice."""
    sentence = NOTHING_LEARNED[SWITCHED_OFF_EXIT]
    assert "관리자" not in sentence and sentence.index("가중치를 켜고") < sentence.index("사진을 늘려")
    ends = [nothing_learned_exit(recipe) for recipe in (
        dict(pretrained=False), dict(pretrained=False, pretrainedSwitchedOff=True), dict(pretrained=True),
        dict(pretrained=False, pretrainedSwitchedOff=True, advanced=dict(warmStart="job_1")))]
    assert ends == [FROM_NOTHING_EXIT, SWITCHED_OFF_EXIT, FROM_WEIGHTS_EXIT, FROM_WEIGHTS_EXIT]


@pytest.mark.parametrize("code", NOTHING_LEARNED)
def test_members_read_the_reason_too_but_no_worker_text(code):
    error, sentence = raw(code), NOTHING_LEARNED[code]
    entry = {"last_state": "failed", "runs": 1, "maxRuns": 2, "automatic": True, "error": error,
             "created_at": 1_000.0, "finished_at": 1_060.0,
             "candidates": [{"options": {}, "jobId": "job_a", "state": "failed", "error": error}]}
    view = search_jobs.view({"id": "p"}, "job_search", entry)
    member = training_history.visible_job({**view, "kind": "search"}, {"administrator": False})
    assert member["candidates"][0]["failure"] == {"code": "nothing_learned", "detail": sentence}
    assert "error" not in member and "error" not in member["candidates"][0]
    run = training_history.visible_run(training_history.row("job_search", entry, {}), {"administrator": False})
    assert run["failure"] == {"code": "nothing_learned", "detail": sentence}
