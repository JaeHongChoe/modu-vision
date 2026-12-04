"""Actual dependency check on an owned CPU worker; no inference/quality claim."""
import hashlib,json
from pathlib import Path
import pytest,torch
from PIL import Image
from backend.tests.test_model_comparisons import _client




@pytest.mark.parametrize('target',[{'kind':'selected_compute','device':'cpu'},{'kind':'selected_compute','compute_profile_id':'x','device':'mps'},{'kind':'selected_compute','compute_profile_id':'x','device':'cuda:1'}])
def test_selected_preflight_requires_one_explicit_supported_target(target):
    from backend.engine.flow_preflight import normalize_target
    with pytest.raises(ValueError):normalize_target(target)
