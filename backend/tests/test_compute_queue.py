"""A backend restart preserves historical SSH jobs until their operator confirms exit."""
from backend.api.routes_training import _reconcile_one
from unittest.mock import Mock

def test_remote_job_with_unconfirmed_owner_is_left_in_ledger():
    store = Mock()
    store.attempts.return_value = []
    interrupted = []
    _reconcile_one(store, Mock(), {}, {"id": "old", "spec_json": '{"compute_profile_id":"server"}'}, interrupted)
    store.transition.assert_not_called()
    assert interrupted == []
