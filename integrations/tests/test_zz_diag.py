"""Diagnosis only: the new tests of the client with the client as it was."""
import pytest

import diag_old_client
import modu_line
import test_review_claude_line_2026_12_22 as review


@pytest.mark.parametrize("which", ["old", "new"])
def test_client(which, monkeypatch):
    monkeypatch.setattr(review, "Client", (diag_old_client if which == "old" else modu_line).Client)
    for name, call in (("trickle", review.test_an_answer_that_trickles_in_behind_a_silent_address_is_cut_at_the_end_of_the_call),
                       ("reject in time", lambda m: review.test_an_address_that_does_not_answer_takes_no_more_than_the_time_of_the_call(m, 0, "불합격")),
                       ("no answer", lambda m: review.test_an_address_that_does_not_answer_takes_no_more_than_the_time_of_the_call(m, 5, "재검"))):
        with monkeypatch.context() as patch:
            try:
                call(patch)
                print("DIAG", which, name, "ok", flush=True)
            except Exception as error:
                print("DIAG", which, name, "fails", str(error)[:100], flush=True)
