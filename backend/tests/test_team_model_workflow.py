"""Selected target and exact execution/model handoff contracts; no SSH jobs launched."""
from types import SimpleNamespace
from pathlib import Path
import pytest


def test_catalog_advertises_all_remote_runner_families():
    from backend.engine.model_catalog import model_family_catalog
    from backend.engine.automated_trials import _RUNNERS
    families = {row['task']: row for row in model_family_catalog()['families']}
    assert set(families) == set(_RUNNERS)
    assert all(row['remote_training'] for row in families.values())


def test_task_inventory_retains_saved_model_and_prepared_input(tmp_path):
    from backend.api.routes_training_workspace import task_record
    record=SimpleNamespace(job_id='job_'+'a'*32,task='rotation',status='completed',phase='completed',
        source_dataset_path=str(tmp_path/'source'),dataset_path=str(tmp_path/'prepared'),dataset_binding={'labelset_id':'reviewed'},
        remote_profile_id='worker',current_epoch=2,total_epochs=2,error=None,
        launch_spec={'local_model_id':'a'*32},warm_start=None)
    row=task_record(record)
    assert row['execution_job_id']=='job_'+'a'*32
    assert row['model_id']=='a'*32
    assert row['dataset_path']==str(tmp_path/'prepared')
    assert row['training_provenance']['labelset_id']=='reviewed'








def test_prepared_input_preflight_rejects_other_project_without_versions(tmp_path):
    from backend.engine.model_execution import resolve_training_input
    own=tmp_path/'project';(own/'datasets').mkdir(parents=True)
    source=tmp_path/'source';source.mkdir()
    foreign=tmp_path/'foreign';foreign.mkdir()
    project={'project_dir':str(own),'dataset_dir':str(own/'datasets'),'source_dataset_dir':str(source)}
    with pytest.raises(ValueError,match='active project'):
        resolve_training_input(project,'classification',foreign)
    assert list((own/'datasets').iterdir())==[]
