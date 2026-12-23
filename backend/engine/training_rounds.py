"""Which validated round of a training is kept, and how a training ends when none is worth keeping.

Counts are photos: ``defects`` and ``goods`` are the validation photos of each kind, ``missed`` the defects the round
took for good, ``rejected`` the good photos it took for defects.

A round that calls every photo a defect misses none. Ordered by missed defects alone it beat every round that had
learned something. It tells the two kinds apart no better than the round that calls every photo good, so neither is
kept. A round that finds no defect at all is not kept either, even when it also rejects some good photos: a model
that misses every defect is of no use for an inspection. No backend imports: the isolated engine reads this file by
its own folder.
"""

# The engine script ends with one of these codes when no round is left. Its parent reports exit codes in the failure
# text, so the code also carries whether the training started from learned weights.
FROM_NOTHING_EXIT = 23
FROM_WEIGHTS_EXIT = 24
# web/src/messages.rounds.ts holds the same sentences apart, as cause and next step.
REASON = "학습하지 못했습니다. 양품과 불량을 가려낸 회차가 없어 보관할 모델이 없습니다."
NEXT_FROM_NOTHING = (
    "이 학습은 사전 학습 파일 없이 진행했습니다. 먼저 관리자에게 파일 설치를 요청하십시오. "
    "관리자는 ‘고급 학습’의 모델 목록에서 설치 상태를 확인할 수 있습니다. "
    "그다음 이름표를 확인하고 양품과 불량의 차이가 분명한 사진을 늘려 다시 학습하십시오. "
    "그래도 같으면 학습 강도를 ‘꼼꼼하게’로 정하십시오.")
NEXT_FROM_WEIGHTS = (
    "이름표를 확인하고 양품과 불량의 차이가 분명한 사진을 늘려 다시 학습하십시오. "
    "그래도 같으면 학습 강도를 ‘꼼꼼하게’로 정하십시오.")
NOTHING_LEARNED = {FROM_NOTHING_EXIT: f"{REASON} {NEXT_FROM_NOTHING}", FROM_WEIGHTS_EXIT: f"{REASON} {NEXT_FROM_WEIGHTS}"}


def tells_nothing(row):
    """True when the round found no defect, or called every photo a defect.

    The first holds for validation photos that all have a defect too: such a model misses every one. The second needs
    photos of both kinds, because with defects alone it cannot be told from a model that learned.
    """
    found_none = row["defects"] > 0 and row["missed"] == row["defects"]
    rejected_all = row["goods"] > 0 and row["missed"] == 0 and row["rejected"] == row["goods"]
    return found_none or row["defects"] > 0 and rejected_all


def kept_round(rounds):
    """The round with the fewest missed defects, then the fewest over-rejects; the earliest of equals. None if none is left.

    Validation photos without a defect give nothing to order by, so no round is chosen here either.
    """
    usable = [row for row in rounds if row["defects"] and not tells_nothing(row)]
    return min(usable, key=lambda row: (row["missed"], row["rejected"]), default=None)


def nothing_learned(rounds):
    """True when rounds were validated on photos with defects and none of them is worth keeping."""
    return bool(rounds) and all(tells_nothing(row) for row in rounds)
