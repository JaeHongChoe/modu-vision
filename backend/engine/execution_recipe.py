"""Device-explicit native family recipes shared by the API and owned worker."""
import base64
import hashlib
import io
import json
from pathlib import Path
import numpy as np
from PIL import Image
from pydantic import BaseModel,ConfigDict
from typing import Literal
from backend.engine.runtime_device import resolve_runtime_device

FAMILIES=('classification','segmentation','detection','anomaly')



def support_matrix():
    return {task:{'train':True,'evaluate':True,'predict':True,'generate':False,'flow':True,
                  'quality_approved':False,'adapter':'native_trial_recipe_and_frozen_flow',
                  'evaluation_scope':'explicit heldout',
                  'generation_only':False,
                  'benchmark':True,
                  'benchmark_scope':'features or DINO export forward; never pipeline timing' if task=='anomaly' else 'model_forward_only',
                  'native_recipe_stages':['evaluate','predict','benchmark'],
                  'target_acceptance':'pending; CPU control execution is not physical GPU qualification'} for task in FAMILIES}


def request_model(task,stage):
    if task in FAMILIES:
        if stage=='evaluate':
            from backend.engine.core_evaluation_recipe import CoreEvaluationRequest
            return CoreEvaluationRequest
        from backend.engine.core_model_trials import CorePredictRequest,CoreBenchmarkRequest
        if stage in ('predict','benchmark'):return CorePredictRequest if stage=='predict' else CoreBenchmarkRequest
    raise ValueError('This model stage has no native recipe adapter')


def run_recipe(task,stage,checkpoint,inputs,options,output,device):
    # This check precedes loading the model and prevents the legacy engine's
    # get_device() fallback from silently changing a requested accelerator.
    target=str(resolve_runtime_device(device));checkpoint=Path(checkpoint);output=Path(output)
    request_model(task,stage)
    if stage=='evaluate':
        from backend.engine.core_evaluation_recipe import run_core_evaluation
        result=run_core_evaluation(checkpoint,inputs,output,target)
    else:
        from backend.engine.core_model_trials import execute_core_trial
        result=execute_core_trial(task,stage,checkpoint,inputs,options,target)
    result.update(job_id=options['job_id'],model_sha256=hashlib.sha256(checkpoint.read_bytes()).hexdigest())
    return result
