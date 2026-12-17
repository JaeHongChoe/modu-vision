"""Exercise the operator's installation checks without fetching any weights."""
import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(not shutil.which('bash') or not shutil.which('sha256sum'),
                                reason='Linux installer uses bash and sha256sum')


@pytest.fixture
def installation(tmp_path):
    deploy = tmp_path / 'deploy'
    deploy.mkdir()
    for script in ('install', 'install-optional'):
        shutil.copyfile(ROOT / 'deploy' / script, deploy / script)
    weights = tmp_path / 'data' / 'weights'
    weights.mkdir(parents=True)
    for command in ('curl', 'uv'):
        binary = tmp_path / command
        binary.write_text('#!/bin/sh\ntouch "$MV_DATA/unexpected-install"\nexit 88\n')
        binary.chmod(0o700)
    manifest = []
    for flag, name in [('MV_ENABLE_ANOMALY', 'first'), ('MV_ENABLE_OCR', 'other'),
                       ('MV_ENABLE_ANOMALY', 'last')]:
        digest = hashlib.sha256(name.encode()).hexdigest()
        manifest.append(f'{flag}\t{name}\t{digest}\tunreachable\n')
        if flag == 'MV_ENABLE_ANOMALY':
            (weights / name).write_bytes(name.encode())
    (deploy / 'optional-weights.tsv').write_text(''.join(manifest))

    def run(*args, **flags):
        result = subprocess.run(
            ['bash', *args], cwd=deploy, text=True, capture_output=True, timeout=10,
            env={'PATH': str(tmp_path) + os.pathsep + os.defpath, 'MV_DATA': str(weights.parent),
                 'HOME': str(tmp_path), **flags},
        )
        assert not (weights.parent / 'unexpected-install').exists()
        return result

    return weights, run


def test_check_only_requested_engines_without_skipping_their_missing_or_damaged_files(installation):
    weights, run = installation
    command = ('install-optional', 'verify-selected')
    flags = dict(MV_ENABLE_ANOMALY='1')
    result = run(*command, **flags)
    assert result.returncode == 0, result.stderr
    assert 'first' in result.stdout and 'last' in result.stdout and 'other' not in result.stdout
    assert run(*command, MV_ENABLE_OCR='1', **flags).returncode != 0
    assert run('install-optional', 'verify', **flags).returncode != 0
    (weights / 'other').write_bytes(b'other')
    assert run('install-optional', 'verify').returncode == 0
    (weights / 'last').write_bytes(b'wrong')
    assert run(*command, **flags).returncode != 0
    (weights / 'last').unlink()
    assert run(*command, **flags).returncode != 0


def test_empty_selection_or_mistyped_verification_does_not_install_anything(installation):
    _, run = installation
    result = run('install-optional', 'verify-selected')
    assert result.returncode == 2 and 'MV_ENABLE_' in result.stderr
    for args in (('verfiy',), ('verify', 'selected'), ('',)):
        result = run('install-optional', *args, MV_ENABLE_OCR='1')
        assert result.returncode == 2 and 'verify' in result.stderr


@pytest.mark.parametrize('device,flag,setting', [
    ('unknown', '', 'MV_DEVICE'),
    ('cpu', 'MV_ENABLE_ANOMALY', 'MV_DEVICE=cuda'),
    ('cpu', 'MV_ENABLE_RFDETR_OBB', 'MV_DEVICE=cuda'),
])
def test_install_reports_device_requirements_before_creating_environments(installation, device, flag, setting):
    _, run = installation
    result = run('install', MV_DEVICE=device, **({flag: '1'} if flag else {}))
    assert result.returncode == 2
    assert setting in result.stderr and '설치' in result.stderr and flag in result.stderr
