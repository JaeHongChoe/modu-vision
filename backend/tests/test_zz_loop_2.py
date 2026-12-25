"""Not for the branch: the four cases again and again, each on a server whose training has just ended."""
import shutil

import pytest

from backend.tests import test_model_identity_after_a_move_2026_12_24 as cases
from backend.tests.test_model_identity_after_a_move_2026_12_24 import server_folder  # noqa: F401
from backend.tests.test_model_identity_after_a_move_2026_12_24 import test_a_moved_server_has_the_operating_model_it_had as case

del case
ROUNDS = [n for n in range(200) if n % 3 == 2 - 1]


@pytest.fixture(params=ROUNDS)
def installation(request, tmp_path_factory):
    made, base = cases.installation, tmp_path_factory.getbasetemp()
    before = set(base.iterdir())
    yield getattr(made, "_get_wrapped_function", lambda: made.__wrapped__)()(tmp_path_factory)
    for made_here in set(base.iterdir()) - before:  # 200 servers do not fit on a hosted machine
        shutil.rmtree(made_here, ignore_errors=True)


def test_moved(request, installation, server_folder):  # noqa: F811
    n = request.node.callspec.params["installation"]
    cases.test_a_moved_server_has_the_operating_model_it_had(server_folder, cases.FORMS[0] if n % 4 < 2 else cases.FORMS[1], cases.PLACES[n % 2])
