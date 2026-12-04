"""Model family identifiers retained to recognize discontinued stored work."""
REMOVED_TRAINING_FAMILIES = frozenset({"ocr", "rotated_detection", "rotation", "enhancement", "defect_gan", "patch_classification"})


def removed_family_message(task: str) -> str:
    return f"{task} 모델 유형은 지원이 종료되었습니다."


FLOW_TASKS = ('classification', 'detection', 'segmentation', 'anomaly')

def flow_model_task(node):
    if node.data.node_type=='detection_crop': return 'detection'
    if node.data.node_type=='inspection': return node.data.task
    return None

def valid_flow_job(job_id,task):
    from backend.engine.checkpoint_paths import is_job_id
    return task in FLOW_TASKS and is_job_id(job_id)
