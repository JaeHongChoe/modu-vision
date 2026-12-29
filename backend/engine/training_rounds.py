"""Which validated round of a training is kept, and how a training ends when none is worth keeping.

Counts are photos: ``defects`` and ``goods`` are the validation photos of each kind, ``missed`` the defects the round
took for good, ``rejected`` the good photos it took for defects.

A round that calls every photo a defect misses none. Ordered by missed defects alone it beat every round that had
learned something. It tells the two kinds apart no better than the round that calls every photo good, so neither is
kept. The same rule judges a finished model of every trainer (finished_model.py) and the candidates of a search. A round that finds no defect at all is not kept either, even when it also rejects some good photos: a model
that misses every defect is of no use for an inspection. No backend imports: the isolated engine reads this file by
its own folder.
"""

# The engine script ends with one of these codes when no round is left. Its parent reports exit codes in the failure
# text, so the code also carries whether the training started from learned weights.
FROM_NOTHING_EXIT = 23
FROM_WEIGHTS_EXIT = 24
SWITCHED_OFF_EXIT = 25  # from nothing although the server has the file: a person switched it off
# web/src/messages.rounds.ts holds the same sentences apart, as cause and next step.
REASON = "학습하지 못했습니다. 검증 사진에서 양품과 불량을 가려내지 못해 보관할 모델이 없습니다."
PHOTOS = "이름표를 확인하고 양품과 불량의 차이가 분명한 사진을 늘려 다시 학습하십시오."
# Detection and segmentation learn from places drawn by a person, not from the label of a photo.
PLACES = "불량 위치가 정확히 표시되어 있는지 확인하고 불량이 잘 보이는 사진을 늘려 다시 학습하십시오."
# For a reader who is no administrator. The page says it to an administrator in the words of its start notice.
ASK_FOR_FILE = (
    "이 학습은 사전 학습 파일 없이 진행했습니다. 먼저 관리자에게 이 파일의 설치를 요청하십시오. "
    "관리자는 ‘고급 학습’의 모델 목록에서 설치 상태를 확인할 수 있습니다. 그다음 ")
SWITCH_ON = (
    "사전 학습 가중치를 쓰지 않도록 선택한 학습입니다. 고급 학습에서 사전 학습 가중치를 켜고 다시 학습하십시오. "
    "그래도 같으면 ")
NEXT = {FROM_NOTHING_EXIT: ASK_FOR_FILE, FROM_WEIGHTS_EXIT: "", SWITCHED_OFF_EXIT: SWITCH_ON}
NOTHING_LEARNED = {code: f"{REASON} {before}{PHOTOS}" for code, before in NEXT.items()}
NO_DEFECT_PLACED = {code: f"{REASON} {before}{PLACES}" for code, before in NEXT.items()}


class NothingLearned(RuntimeError):
    """A training that ran to its end and whose model tells nothing apart. The text is for the person who started it."""


def nothing_learned_exit(recipe):
    """``pretrainedSwitchedOff`` comes from the adapter, which knows what the server would have done by itself."""
    if recipe["pretrained"] or (recipe.get("advanced") or {}).get("warmStart"):
        return FROM_WEIGHTS_EXIT
    return SWITCHED_OFF_EXIT if recipe.get("pretrainedSwitchedOff") else FROM_NOTHING_EXIT


def nothing_learned_text(recipe):
    """What a person reads when a finished model tells nothing apart, for every kind of training."""
    places = recipe.get("task") in ("detection", "segmentation")
    return (NO_DEFECT_PLACED if places else NOTHING_LEARNED)[nothing_learned_exit(recipe)]


def answered(defects, goods, *, placed=False):
    """The row of a finished model from its answers ("OK", "REVIEW" or "NG") on the validation photos of each kind.

    A good photo counts as rejected when its answer is at least as strict as the strictest answer to a defect. A model
    that holds good photos for a person and rejects defects by itself therefore told them apart. ``placed`` says that a
    detection or segmentation model marked at least one defect where it is.
    """
    strictness = {"OK": 0, "REVIEW": 1, "NG": 2}
    strictest = max((strictness[a] for a in defects), default=0)
    return dict(defects=len(defects), goods=len(goods), missed=defects.count("OK"), placed=placed,
                rejected=sum(a != "OK" and strictness[a] >= strictest for a in goods))


def tells_nothing(row):
    """True when the round found no defect, or called every photo a defect.

    The first holds for validation photos that all have a defect too: such a model misses every one. The second needs
    photos of both kinds, because with defects alone it cannot be told from a model that learned, and at least two good
    ones: one rejected photo is one mistake, not an answer that never changes. A model that marked a defect where it is
    has learned something, however many good photos it rejects.
    """
    found_none = row["defects"] > 0 and row["missed"] == row["defects"]
    rejected_all = row["goods"] >= 2 and row["missed"] == 0 and row["rejected"] == row["goods"]
    return found_none or row["defects"] > 0 and rejected_all and not row.get("placed")


def kept_round(rounds):
    """The round with the fewest missed defects, then the fewest over-rejects; the earliest of equals. None if none is left.

    Validation photos without a defect give nothing to order by, so no round is chosen here either.
    """
    usable = [row for row in rounds if row["defects"] and not tells_nothing(row)]
    return min(usable, key=lambda row: (row["missed"], row["rejected"]), default=None)


def nothing_learned(rounds):
    """True when rounds were validated on photos with defects and none of them is worth keeping."""
    return bool(rounds) and all(tells_nothing(row) for row in rounds)
