import json
import pytest
from backend.tests.test_product_delivery import project


READY={'runtime':{'status':'ready','manifest_sha256':'a'*64},'active':{'release':{'manifest_sha256':'a'*64}}}
METRICS={'disk':{'free_bytes':10000000000,'total_bytes':20000000000,'available':True},'gpu':{'available':False,'devices':[],'reason':'no_local_nvidia'}}


def store_for(p):
    from backend.engine.observability import ObservabilityStore
    return ObservabilityStore(p)


def test_training_events_are_scoped_and_stream_replacement_cannot_skip_records(tmp_path):
    from backend.engine.job_store import JobStore
    from backend.contracts.context import ProjectContext
    p=project(tmp_path);ctx=ProjectContext(workspace_id='w',project_id=p['id'],actor_id='a',mode='local')
    jobs=JobStore(tmp_path/'jobs.sqlite3');first=jobs.submit(ctx,'owned-project','training',{'model':'synthetic'})
    jobs.submit(ctx,'foreign-project','training',{'model':'foreign'})
    ops=store_for(p);ops.collect(READY,metrics=METRICS,training=(jobs,ctx,'owned-project'))
    records=ops.logs(job_id=first.id)['items'];assert len(records)==1 and records[0]['kind']=='training'
    assert 'foreign' not in json.dumps(ops.logs())
    replacement=JobStore(tmp_path/'replacement.sqlite3');new=replacement.submit(ctx,'owned-project','training',{'model':'new'})
    ops.collect(READY,metrics=METRICS,training=(replacement,ctx,'owned-project'))
    assert ops.logs(job_id=new.id)['total']==1
    assert ops.logs(job_id=first.id)['items']==records


def test_invalid_filters_and_policy_values_are_refused(tmp_path):
    ops=store_for(project(tmp_path))
    for args in ({'limit':0},{'limit':501},{'offset':-1},{'state':'foreign'},{'job_id':'../other'}):
        with pytest.raises(ValueError):ops.logs(**args)
    for enabled in ('yes',1,None):
        with pytest.raises(ValueError):ops.configure(enabled,expected_revision=1,actor='a',reason='Explicit local policy')


def test_training_callback_retains_redacted_epoch_logs_without_websocket_and_refuses_foreign_identity(tmp_path,monkeypatch):
    from backend.engine.job_store import JobStore
    from backend.contracts.context import ProjectContext,current_project_context
    from backend.api import websocket_telemetry as telemetry
    p=project(tmp_path);ctx=ProjectContext(workspace_id='w',project_id=p['id'],actor_id='a',mode='local')
    jobs=JobStore(tmp_path/'jobs.sqlite3');job=jobs.submit(ctx,'owned','training',{})
    monkeypatch.setattr(telemetry,'observation_ledger',lambda:jobs,raising=False)
    monkeypatch.setattr(telemetry.broadcaster,'broadcast_sync',lambda *args:None)
    token=current_project_context.set(ctx)
    try:callback=telemetry.WebSocketTelemetryCallback(job.id)
    finally:current_project_context.reset(token)
    callback.on_training_start({'epochs':2,'token':'private-callback-fixture'})
    callback.on_epoch_end(0,2,.5,.6,.01,{'accuracy':.5})
    callback.on_step_end(0,1,.5,0);callback.on_hardware_stats({'gpu_utilization':1})
    callback.on_epoch_end(1,2,.3,.4,.01,{'accuracy':.6})
    callback.on_training_completed(job.id,1,.4,'/private/person/checkpoint.pt')
    events=jobs.events(job.id);saved=[r for r in events if r['event']!='submit']
    assert [r['event'] for r in saved]==['training_started','epoch_progress','epoch_progress','training_completed']
    assert 'private-callback-fixture' not in json.dumps(saved) and '/private/person' not in json.dumps(saved)
    assert json.loads(saved[1]['payload_json'])['train_loss']==.5
    foreign=ctx.model_copy(update={'actor_id':'other'})
    token=current_project_context.set(foreign)
    try:imposter=telemetry.WebSocketTelemetryCallback(job.id)
    finally:current_project_context.reset(token)
    imposter.on_epoch_end(0,1,999,None,.01,{})
    assert jobs.events(job.id)==events
    ops=store_for(p);ops.collect(READY,metrics=METRICS,training=(jobs,ctx,'owned'))
    assert ops.logs(job_id=job.id)['total']==5
    assert store_for(p).logs(job_id=job.id)['items']==ops.logs(job_id=job.id)['items']
