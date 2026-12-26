import pytest
from backend.tests import test_region_hidden as case

@pytest.mark.parametrize("status", [200, 409])
def test_unrelated_reason_must_fail(monkeypatch, status):
    def unrelated(*args, **kwargs):
        if status == 409:
            raise case.ApiV2Error(409, "unrelated", "다른 사유")
        return {"verdict": "재검", "reasons": ["unrelated"]}
    monkeypatch.setattr(case, "line", unrelated)
    with pytest.raises(AssertionError):
        case.test_a_resend_of_a_line_pass_judged_with_the_same_place_hidden(None, None)
