"""A selected specialist target runs the real worker or fails without local fallback."""
import hashlib
import json
from pathlib import Path
import pytest
import torch


def test_explicit_recipe_rejects_unavailable_cuda_before_any_engine(monkeypatch, tmp_path):
    from backend.engine.execution_recipe import run_recipe
    monkeypatch.setattr(torch.cuda, 'is_available', lambda: False)
    with pytest.raises(ValueError, match='CUDA.*unavailable'):
        run_recipe('classification', 'predict', tmp_path/'missing.pt', {}, {}, tmp_path/'output', 'cuda:0')
    assert not (tmp_path/'output').exists()




def test_recipe_support_matrix_has_every_supported_family():
    from backend.engine.execution_recipe import support_matrix
    matrix=support_matrix()
    assert set(matrix)=={'classification','detection','segmentation','anomaly'} and all(row['train'] and row['evaluate'] for row in matrix.values())
    assert all(row['predict'] and not row['generate'] for row in matrix.values())
    assert all(matrix[t]['native_recipe_stages']==['evaluate','predict','benchmark'] for t in ('classification','detection','segmentation','anomaly'))
    assert 'never pipeline' in matrix['anomaly']['benchmark_scope']
    from backend.engine.execution_recipe import request_model
    for task,row in matrix.items():
        for stage in row['native_recipe_stages']:assert request_model(task,stage).model_fields['job_id']
