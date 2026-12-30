"""Thirty independent preparations of all card cases for the R736 measurement."""
from backend.tests.test_card_ends_no_model_hold_2026_12_29 import *  # noqa: F403


@pytest.fixture(autouse=True, params=range(30))
def sample(request):
    return request.param
