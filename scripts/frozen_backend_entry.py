"""Frozen launcher with an offline diagnostic mode before server imports."""
from __future__ import annotations
import hashlib
import importlib
import json
import multiprocessing
from pathlib import Path
import runpy
import sys


# Internal children are launched as `<executable> -m <module>` in both source
# and frozen builds, which keeps their command lines identifiable by owners.
# Only these modules may be run this way from the frozen executable.
FROZEN_MODULES = frozenset({'backend.engine.worker_preflight', 'backend.training_cli'})


def run_internal_module(argv):
    if len(argv) < 2 or argv[1] not in FROZEN_MODULES:
        requested = argv[1] if len(argv) > 1 else ''
        print(f'Unsupported frozen module request: {requested!r}', file=sys.stderr)
        return 2
    sys.argv = [sys.argv[0], *argv[2:]]
    runpy.run_module(argv[1], run_name='__main__', alter_sys=True)
    return 0


def diagnostics():
    root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))
    inventory_path = root / 'backend-build-inventory.json'
    inventory = json.loads(inventory_path.read_text(encoding='utf-8'))
    dependencies = []
    for row in inventory['dependencies']:
        result = dict(row)
        if row['available']:
            try:
                importlib.import_module(row['module'])
                result['import_status'] = 'ready'
            except Exception as exc:
                result['import_status'] = 'failed'
                result['error_type'] = type(exc).__name__
        else: result['import_status'] = 'unavailable'
        dependencies.append(result)
    required_ready = all(row['import_status'] == 'ready' for row in dependencies if row['required'])
    print(json.dumps({'schema_version': 1, 'frozen': bool(getattr(sys, 'frozen', False)),
                      'status': 'ready' if required_ready else 'failed',
                      'build_identity_sha256': inventory['build_identity_sha256'],
                      'inventory_sha256': hashlib.sha256(inventory_path.read_bytes()).hexdigest(),
                      'dependencies': dependencies, 'offline': inventory['offline']}), flush=True)
    return 0 if required_ready else 1


def openvino_device_discovery():
    """Run the fixed isolated probe without entering application ownership."""
    sys.modules['pyarrow'] = None
    import openvino as ov
    core = ov.Core()
    print(json.dumps({'backend': 'openvino', 'version': ov.__version__,
        'devices': core.available_devices,
        'names': {device: str(core.get_property(device, 'FULL_DEVICE_NAME'))
                  for device in core.available_devices}}), flush=True)
    return 0


if __name__ == '__main__':
    multiprocessing.freeze_support()
    if len(sys.argv)>1 and sys.argv[1]=='--openvino-device-discovery':
        if sys.argv[1:] != ['--openvino-device-discovery']:
            print('OpenVINO device discovery accepts no arguments', file=sys.stderr)
            raise SystemExit(2)
        raise SystemExit(openvino_device_discovery())
    if sys.argv[1:] == ['--backend-diagnostics']:
        raise SystemExit(diagnostics())
    if len(sys.argv)>1 and sys.argv[1] in ('--flow-package-runner','--flow-package-worker'):
        from backend.engine.frozen_package_dispatch import main
        raise SystemExit(main(sys.argv[2:],worker=sys.argv[1]=='--flow-package-worker'))
    if len(sys.argv)>1 and sys.argv[1]=='-m':
        raise SystemExit(run_internal_module(sys.argv[1:]))
    if len(sys.argv)>1 and sys.argv[1]=='--basic-training-worker':
        del sys.argv[1]
        runpy.run_module('backend.training_cli',run_name='__main__')
        raise SystemExit(0)
    from backend.main import main as backend_main
    backend_main()
