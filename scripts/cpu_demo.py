"""CPU demo for a fresh checkout: a real training run with no GPU, network or downloaded weights.

    python scripts/cpu_demo.py [--workdir PATH] [--keep]

The app trains ResNet18 from scratch on two synthetic color classes, evaluates
independent test photos and records the job in the demo's own data directory.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import hashlib
import time
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SPLITS = {'train': 32, 'val': 8, 'test': 16}


def dataset(source: Path) -> None:
    from PIL import Image, ImageDraw
    for split_index, (split, count) in enumerate(SPLITS.items()):
        for index in range(count):
            label, color = ('OK', (20, 150, 40)) if index % 2 == 0 else ('NG', (190, 30, 30))
            folder = source / split / label
            folder.mkdir(parents=True, exist_ok=True)
            image = Image.new('RGB', (64, 64), color)
            ImageDraw.Draw(image).rectangle((index, 10 + split_index, index + 8, 25 + split_index), fill='white')
            image.save(folder / f'{split}-{index}.png')


def run(workdir: Path) -> dict:
    source, output, app_data = workdir / 'source images', workdir / 'model output', workdir / 'app data'
    os.environ.update(VISION_AI_STUDIO_USER_DATA_DIR=str(app_data),
                      MODU_SPLIT_MANIFEST_DIR=str(app_data / 'splits'),
                      MODU_FLOW_TEMPLATE_DIR=str(app_data / 'flows'),
                      MODU_THUMBNAIL_CACHE_DIR=str(app_data / 'thumbnails'))
    os.environ.pop('VISION_RESOURCE_LEASE_DB', None)
    sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient
    from backend.main import create_app
    dataset(source)
    app = create_app(project_dir=str(output))
    with TestClient(app, headers={'X-Vision-Token': app.state.api_token}) as api:
        def call(method, route, **kwargs):
            response = api.request(method, route, **kwargs)
            response.raise_for_status()
            return response.json()

        project = call('POST', '/api/project/create', json={'name': 'CPU demo', 'task': 'classification'})
        call('PUT', '/api/project/update', json={'source_dataset_dir': str(source)})
        config = {'backbone': 'resnet18', 'pretrained': False, 'epochs': 3, 'seed': 42,
                  'image_size': 64, 'batch_size': 8, 'num_workers': 0}
        job = call('POST', '/api/training/start', json={'dataset_path': str(source), 'task': 'classification',
                   'device': 'cpu', 'config_overrides': config})
        job_id = job['job_id']
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            row = call('GET', '/api/training/status', params={'job_id': job_id})
            if row['status'] == 'completed':
                break
            if row['status'] in ('failed', 'aborted', 'interrupted'):
                raise RuntimeError(str(row.get('error') or row['status']))
            time.sleep(0.25)
        else:
            raise TimeoutError('CPU demo training exceeded five minutes')
        evaluation = call('GET', '/api/evaluation/results', params={'job_id': job_id, 'source_dataset_path': str(source)})
    model_dir = Path(project['models_dir']) / job_id
    result_file = output / 'evaluation.json'
    result_file.write_text(json.dumps(evaluation, ensure_ascii=False), encoding='utf-8')
    predictions = evaluation['test_predictions']
    return {'run_id': job_id, 'evaluated_split': evaluation['metrics']['evaluated_split'],
            'test_images': len(predictions), 'accuracy': sum(row['is_correct'] for row in predictions) / len(predictions),
            'checkpoint_sha256': hashlib.sha256((model_dir / 'best_model.pt').read_bytes()).hexdigest(),
            'output': str(output), 'delivered_files': sorted([p.name for p in model_dir.iterdir() if p.is_file()] + [result_file.name])}


def main(argv: list[str] | None = None) -> int:
    options = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    options.add_argument('--workdir', help='Folder for the synthetic data and the model output (default: a temporary folder)')
    options.add_argument('--keep', action='store_true', help='Keep the temporary folder and print its location')
    arguments = options.parse_args(argv)
    if arguments.workdir:
        workdir = Path(arguments.workdir).resolve()
        if workdir.exists() and any(workdir.iterdir()):
            raise SystemExit(f'{workdir} is not empty; choose a new folder')
        result = run(workdir)
    elif arguments.keep:
        result = run(Path(tempfile.mkdtemp(prefix='modu-vision-cpu-demo-')))
    else:
        # (a cleanup error, such as a file still held open on Windows, does not turn a finished demo into a failure)
        with tempfile.TemporaryDirectory(prefix='modu-vision-cpu-demo-', ignore_cleanup_errors=True) as temporary:
            result = run(Path(temporary))
        result['output'] = None  # removed with the temporary folder; use --keep or --workdir to keep it
    # A console whose code page cannot show a path's characters (cp1252 and Korean, say) shows a replacement instead
    # of failing after the training succeeded.
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    complete = result['evaluated_split'] == 'test' and result['test_images'] and result['accuracy'] is not None
    print(json.dumps({'cpu_demo': 'completed' if complete else 'incomplete', **result}, ensure_ascii=False, indent=1))
    return 0 if complete else 1


if __name__ == '__main__':
    raise SystemExit(main())
