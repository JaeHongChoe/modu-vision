import threading
import time

import pytest


def test_budget_starts_only_after_admission_and_closes_watchdog(tmp_path):
    from backend.engine.runtime_budget import RuntimeBudget
    from backend.engine.shared_scheduler import ResourceLeases,compute_lease_scope
    event=threading.Event();starts=[];reasons=[]
    leases=ResourceLeases(tmp_path/'user'/'leases.sqlite')
    budget=RuntimeBudget(.1,event,starts.append,lambda:reasons.append('time_limit'))
    time.sleep(.15) # constructed/admission wait is excluded
    assert not event.is_set() and not starts
    with compute_lease_scope('owned-control','cuda:0',leases=leases),budget:
        assert len(starts)==1 and len(leases.list())==1
        assert event.wait(2)
        with pytest.raises(InterruptedError,match='runtime limit'):budget.seal()
    assert reasons==['time_limit'] and leases.list()==[]
    assert not budget._thread.is_alive()


def test_completed_budget_does_not_cancel_later_or_turn_manual_stop_into_timeout():
    from backend.engine.runtime_budget import RuntimeBudget
    event=threading.Event();reasons=[]
    with RuntimeBudget(.08,event,lambda _:None,lambda:reasons.append('timeout')) as budget:
        budget.seal()
    assert not event.wait(.12) and reasons==[]
    with RuntimeBudget(1,event,lambda _:None,lambda:reasons.append('timeout')) as manual:
        event.set()
        with pytest.raises(InterruptedError,match='^Training cancelled$'):manual.check()
    assert not manual.spent and reasons==[] and not manual._thread.is_alive()


def test_budget_journal_failure_before_runner_and_expiry_fail_closed():
    from backend.engine.runtime_budget import RuntimeBudget
    event=threading.Event()
    def broken(*args):raise OSError('Controlled budget journal outage')
    budget=RuntimeBudget(.1,event,broken,lambda:None)
    with pytest.raises(OSError,match='Controlled budget journal'):budget.__enter__()
    assert budget._thread is None
    expiry=RuntimeBudget(.04,event,lambda _:None,broken)
    with expiry:
        assert event.wait(2)
        expiry._thread.join(1)
        with pytest.raises(OSError,match='cancellation journal'):expiry.check()
    assert expiry.spent and not expiry._thread.is_alive()
