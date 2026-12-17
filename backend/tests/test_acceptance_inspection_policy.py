"""Acceptance review: no path turns an uninspected or failed inspection into a pass.

The rule is the one the product states: a defect must never be missed. These call the
verdict and routing functions directly, with the inputs a failed or unfinished inspection
actually produces.
"""
import pytest

from backend.api.v2.field_evidence import REJECTED_STREAM, route
from backend.api.v2.inspection import failed
from backend.api.v2.verdict import routed, verdict


def assignment(**over):
    base = dict(stream="unsampled", suspended=False, sampled=False, wouldPass=True,
                reason=None)
    base.update(over)
    return base


@pytest.mark.parametrize("item", [
    {"processingError": "processing_failed"},
    {"reason": "unreadable"},
    {"reason": "too_large"},
    {"reason": "engine_error"},
    {"reason": "model_evidence_unavailable"},
    {"reason": "processing_failed"},
])
def test_a_failed_inspection_is_a_failure(item):
    assert failed(item)


def test_an_unscored_photo_is_not_a_pass():
    assert verdict(None, None, {"OK"}) == "REVIEW"
    assert verdict("OK", None, {"OK"}) == "REVIEW"
    assert verdict("NG", None, {"OK"}) == "NG"


@pytest.mark.parametrize("model_verdict", ["OK", "NG", "REVIEW", None])
def test_a_held_pass_never_becomes_a_pass(model_verdict):
    """While automatic pass is held, the only pass a photo can keep is one the model did not give."""
    held = route(model_verdict, assignment(suspended=True, stream="audit"))
    assert held is None or held.get("verdict") != "OK"
    rejected = route(model_verdict, assignment(stream=REJECTED_STREAM, sampled=False))
    if rejected and rejected.get("verdict") == "OK":
        pytest.fail(rejected)
    assert routed("OK", pass_held=True) == "REVIEW"
    assert routed("NG", pass_held=True) == "NG"
