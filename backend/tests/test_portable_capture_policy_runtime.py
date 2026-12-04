"""Fresh packages must validate capture policy and start without a host backend."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from backend.engine import flow_package
from backend.engine.flowchart_engine import FlowchartPipeline, get_single_detection_flowchart


def build_package(tmp_path: Path, *, capture_policy: bool = False) -> Path:
    checkpoint = tmp_path / "job_detector" / "best_model.pt"
    checkpoint.parent.mkdir(exist_ok=True)
    # Startup verifies bytes and policy without loading or executing a model.
    checkpoint.write_bytes(b"owned detector checkpoint fixture")
    data = get_single_detection_flowchart(job_id="job_detector").model_dump()
    result = flow_package.build_flow_package(
        pipeline=FlowchartPipeline.model_validate(data),
        checkpoints={"job_detector": checkpoint},
        output_base_dir=tmp_path / "exports",
        package_name="portable_capture",
    )
    return Path(result["package_path"])


@pytest.mark.parametrize("name", ["__init__.py", "file_replace.py"])
def test_changed_portable_helper_refuses_package_verification(tmp_path: Path, name: str):
    package = build_package(tmp_path)
    helper = package / "backend" / "engine" / name
    helper.write_bytes(helper.read_bytes() + b"\n# changed after export\n")
    from backend.engine.flow_package_runtime import verify_flow_package
    with pytest.raises(ValueError):verify_flow_package(package)


@pytest.mark.parametrize("unsafe", ["missing_file", "file_link", "directory_link", "copy_drift"])
def test_portable_dependency_source_refusal_publishes_no_package(tmp_path: Path, monkeypatch, unsafe: str):
    source_root = Path(flow_package.__file__).resolve().parents[2]
    copied = tmp_path / "owned_source"
    for directory in ("backend/engine",):
        shutil.copytree(source_root / directory, copied / directory,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    remote = copied / "backend" / "engine"
    helper = remote / "file_replace.py"
    if unsafe == "missing_file":
        helper.unlink()
    elif unsafe == "file_link":
        outside = tmp_path / "outside_helper.py"
        helper.replace(outside)
        helper.symlink_to(outside)
    elif unsafe == "directory_link":
        outside = tmp_path / "outside_remote"
        remote.rename(outside)
        remote.symlink_to(outside, target_is_directory=True)
    else:
        copy = flow_package.shutil.copyfile
        def changed_copy(source, destination, **kwargs):
            result = copy(source, destination, **kwargs)
            if Path(source) == helper:
                helper.write_bytes(helper.read_bytes() + b"\n# source drift during copy\n")
            return result
        monkeypatch.setattr(flow_package.shutil, "copyfile", changed_copy)
    monkeypatch.setattr(flow_package, "__file__", str(copied / "backend" / "engine" / "flow_package.py"))
    with pytest.raises(ValueError, match="(?i)portable.*source"):
        build_package(tmp_path, capture_policy=False)
    assert list((tmp_path / "exports").iterdir()) == []
