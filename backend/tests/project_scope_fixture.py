from contextlib import contextmanager
from pathlib import Path

@contextmanager
def project_scope(project):
    from backend.engine.annotation_storage import set_request_annotation_root,reset_request_annotation_root,set_request_project_root,reset_request_project_root
    from backend.engine.dataset_loaders import set_request_split_root,reset_request_split_root
    annotation=set_request_annotation_root(Path(project['annotations_dir']))
    root=set_request_project_root(Path(project['project_dir']))
    splits=set_request_split_root(Path(project['dataset_dir'])/'splits')
    try:yield
    finally:
        reset_request_split_root(splits);reset_request_project_root(root);reset_request_annotation_root(annotation)
