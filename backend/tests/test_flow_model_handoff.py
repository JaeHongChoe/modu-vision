from pathlib import Path
import json,hashlib
import numpy as np
from PIL import Image
import torch
from backend.engine.flow_package import build_flow_package, verify_flow_parity
from backend.engine.flow_package_runtime import run_flow_package
from backend.engine.flowchart_engine import FlowNode,FlowNodeData,FlowEdge,FlowchartPipeline,FlowchartEngine


def test_package_parity_checks_raw_anomaly_values_even_when_visual_maps_match():
    from backend.engine.flow_package_runtime import compare_flow_results
    import copy
    reference={'crops':[{'defect_score':.5,'anomaly_map':'same PNG','anomaly_values':{'dtype':'float32','encoding':'base64','shape':[1,1],'data':'AAAAAA=='}}]}
    modified=copy.deepcopy(reference);modified['crops'][0]['anomaly_values']['data']='AACAPw=='
    assert 'crops[0].anomaly_values' in compare_flow_results(reference,modified)['mismatched_fields']




def test_anomaly_region_mask_reaches_blob_and_artifacts(monkeypatch):
    class Model:
        def predict_anomaly_map(self,tensor):
            values=np.zeros((16,16),np.float32);values[2:5,2:5]=0.9
            return values,0.9
    nodes=[FlowNode(id=n,position={},data=FlowNodeData(label=n,node_type=t,task='anomaly' if n=='anomaly' else None,model_job_id='job_anomaly' if n=='anomaly' else None,params={'anomaly_mode':'region','min_defect_area_px':2} if n=='anomaly' else {})) for n,t in [('input','input'),('anomaly','inspection'),('blob','blob_measure'),('decision','decision'),('output','output')]]
    graph=FlowchartPipeline(nodes=nodes,edges=[FlowEdge(id=f'e{i}',source=nodes[i].id,target=nodes[i+1].id) for i in range(4)])
    engine=FlowchartEngine(device='cpu');monkeypatch.setattr(engine,'_get_inspection_model',lambda **kw:(Model(),True));monkeypatch.setattr(engine,'_resolve_checkpoint',lambda *a:None)
    result=engine.execute(pipeline=graph,image=np.zeros((32,32,3),np.uint8))
    assert result['final_verdict']=='NG'
    assert result['crops'][0]['blob_count']==1
    assert result['crops'][0]['mask'].startswith('data:')
    assert result['crops'][0]['anomaly_values']['shape']==[16,16]
    assert next(s for s in result['execution_steps'] if s['node_id']=='anomaly')['artifacts'][0]['mask']
