from backend.api.v2.search_jobs import rank


def candidate(missed, reviewed, rejected, wrong=0):
    return {"validation": {"missed": missed, "review": reviewed, "falseRejects": rejected, "wrong": wrong}}


def test_rank_counts_all_manual_interventions_after_misses():
    assert rank(candidate(0, 2, 1)) < rank(candidate(0, 1, 9))
    assert rank(candidate(0, 20, 9)) < rank(candidate(1, 0, 0))
    assert rank(candidate(0, 1, 2)) == rank(candidate(0, 2, 1))


def test_rank_preserves_multiclass_error_order():
    assert rank(candidate(None, 1, None, 3)) < rank(candidate(None, 0, None, 4))
