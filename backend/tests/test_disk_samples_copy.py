"""Ten independent preparations of each finished-copy case for the R736 measurement."""
import pytest
from backend.tests.test_crosscheck_drift_round3_2026_12_22 import pytestmark, test_finished_copy, watching  # noqa: F401


@pytest.fixture(autouse=True, params=range(10))
def sample(request):
    return request.param
