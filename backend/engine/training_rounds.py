"""Which validated round of a training is kept, and how a training ends when none is worth keeping.

Counts are photos: ``defects`` and ``goods`` are the validation photos of each kind, ``missed`` the defects the round
took for good, ``rejected`` the good photos it took for defects.

A round that calls every photo a defect misses none. Ordered by missed defects alone it beat every round that had
learned something. It tells the two kinds apart no better than the round that calls every photo good, so neither is
kept. No backend imports: the isolated engine reads this file by its own folder.
"""

# The engine script ends with this code when no round is left. Its parent reports exit codes in the failure text.
NOTHING_LEARNED_EXIT = 23
# web/src/messages.rounds.ts holds the same two sentences apart, as cause and next step.
NOTHING_LEARNED = (
    "학습하지 못했습니다. 모든 회차의 모델이 검증 사진 전체에 같은 판정을 내려 보관할 모델이 없습니다. "
    "이름표를 확인하고 양품과 불량 사진을 늘린 뒤 학습 강도를 ‘꼼꼼하게’로 정해 다시 학습하십시오. "
    "반복되면 서버의 사전 학습 파일 상태를 관리자와 확인하십시오.")


def same_answer(row):
    """True when photos of both kinds were judged and all of them got one answer. One kind alone cannot show this."""
    if not row["defects"] or not row["goods"]:
        return False
    return (row["missed"], row["rejected"]) in ((0, row["goods"]), (row["defects"], 0))


def kept_round(rounds):
    """The round with the fewest missed defects, then the fewest over-rejects; the earliest of equals. None if none is left.

    Validation photos without a defect give nothing to order by, so no round is chosen here either.
    """
    usable = [row for row in rounds if row["defects"] and not same_answer(row)]
    return min(usable, key=lambda row: (row["missed"], row["rejected"]), default=None)


def nothing_learned(rounds):
    """True when rounds were validated on both kinds of photos and every one of them gave a single answer."""
    return bool(rounds) and all(same_answer(row) for row in rounds)
