"""The container's backup and restore, exactly as docs/rebuild/offline-delivery.md says them (review of 2026-12-22, F-09).

No image is built: `docker` is a stand-in that runs the documented command of this checkout in a mount namespace,
with one folder per Compose project mounted where the container has its data volume.
"""
from contextlib import closing
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys

from fastapi.testclient import TestClient
import pytest

from backend import team_restore
from backend.main import create_app
from backend.tests.test_api_v2 import create

ROOT = Path(__file__).resolve().parents[2]
DOCUMENT = ROOT / "docs/rebuild/offline-delivery.md"
DOCKER = r"""#!/bin/bash
set -euo pipefail
[ "$1" = compose ]; shift
project=modu
if [ "$1" = -p ]; then project=$2; shift 2; fi
[ "$1 $2" = "--profile cpu" ]; shift 2
echo "$project $*" >> "$SITE/docker.log"
case $1 in stop|up) exit 0;; run) shift;; *) exit 64;; esac
[ "$1 $2 $3 $4" = "--rm --no-deps -T --entrypoint" ]; command=$5; [ "$6" = cpu ]; shift 6
mkdir -p "$SITE/volumes/$project"
words=("$command")
for word; do  # by way of marks: $SITE can hold /tmp/ or /data itself
    word=${word//\/tmp\//@layer@}; word=${word//\/data/@data@}
    word=${word//@layer@/$SITE/layer/}; words+=("${word//@data@/$SITE/data}")
done
export MV_DATA="$SITE/data"
unshare --user --map-root-user --mount bash -c '
    mount --bind "$SITE/volumes/$1" "$SITE/data"; shift
    exec unshare --user --map-user=10001 --map-group=10001 "$@"' _ "$project" "${words[@]}"
"""


def blocks():
    text = DOCUMENT.read_text(encoding="utf-8")
    section = text[text.index("## 컨테이너 설치"):text.index("## 인수 기준과 라이선스")]
    return re.findall(r"```bash\n(.*?)```", section, re.S)


def test_the_document_backs_up_with_the_product_and_never_with_plain_tar():
    commands = "\n".join(blocks())
    assert "deploy/backup" in commands and "deploy/restore" in commands
    assert "--entrypoint tar" not in commands and " tar -" not in commands
    assert "MODU_SERVICE_ENV=/dev/null" in (ROOT / "deploy/offline/Dockerfile").read_text(encoding="utf-8")


@pytest.mark.skipif(sys.platform != "linux" or not shutil.which("unshare"), reason="Linux mount namespace")
def test_the_documented_commands_back_up_and_restore_a_volume(tmp_path):
    site = tmp_path / "site"
    for name in ("volumes/modu", "data", "layer", "bin"):
        (site / name).mkdir(parents=True)
    (site / "volumes/modu").chmod(0o700)
    probe = subprocess.run(["unshare", "--user", "--map-root-user", "--mount", "mount", "--bind",
                            str(site / "layer"), str(site / "layer")], capture_output=True, text=True)
    if probe.returncode:
        pytest.skip("this kernel gives the account no mount namespace")
    (site / "bin/docker").write_text(DOCKER)
    (site / "bin/docker").chmod(0o755)
    # The volume's files as the server writes them at its own path, then moved below the volume.
    app = create_app(project_dir=str(site / "data/projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api, "컨테이너")
    from backend.tests.prepared_installation import prepare
    prepare(site / "data")
    pem = "-----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----\n"
    (site / "data/tls").mkdir()
    (site / "data/tls/server.key").write_text(pem)
    for item in (site / "data").iterdir():
        shutil.move(item, site / "volumes/modu" / item.name)
    (site / "server.key").write_text(pem)
    env = {**os.environ, "SITE": str(site), "PATH": f"{site / 'bin'}:{os.environ['PATH']}",
           "VISION_AI_PYTHON": sys.executable, "MODU_SERVICE_ENV": "/dev/null", "PYTHONPATH": str(ROOT)}
    shell = site / "work"
    shell.mkdir()
    # The container's working directory is the installation; the host's redirections stay in the operator's folder.
    commands = [block for block in blocks() if "deploy/backup" in block or "deploy/restore" in block]
    assert len(commands) == 2
    output = []
    shutil.copy2(site / "server.key", shell / "server.key")
    for block in commands:
        script = re.sub(r"(?m)([<>]) (\S+)$", rf"\1 {shell}/\2", block).replace("\nsha256sum ", f"\nsha256sum {shell}/")
        reply = subprocess.run(["bash", "-euo", "pipefail", "-c", script], cwd=ROOT, env=env, capture_output=True,
                               text=True, timeout=240, stdin=subprocess.DEVNULL)
        assert reply.returncode == 0, reply.stdout + reply.stderr
        output.append(reply.stdout)
    assert "백업 완료" in output[0] and "복원 완료" in output[1]
    sums = re.findall(r"(?m)^([0-9a-f]{64}) ", output[0])
    assert len(sums) == 2 and sums[0] == sums[1]
    restored = site / "volumes/modu-restored"
    assert not (restored / team_restore.INCOMPLETE).exists()
    assert (restored / "tls/server.key").read_text() == pem and (restored / "tls/server.key").stat().st_mode & 0o077 == 0
    for volume in ("modu", "modu-restored"):
        assert [p.name for p in (site / "volumes" / volume / "projects").glob(f"*-{pid}")], volume
    with closing(sqlite3.connect(next(restored.glob("projects/*/v2/catalog.sqlite")))) as db:
        assert db.execute("pragma integrity_check").fetchone() == ("ok",)
    assert (site / "docker.log").read_text().splitlines()[-1] == "modu-restored up -d"


def test_a_volume_that_holds_anything_is_refused_and_a_failed_restore_can_be_repeated(tmp_path, monkeypatch):
    source, volume = tmp_path / "source", tmp_path / "volume"
    app = create_app(project_dir=str(source / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        create(api)
    good, broken = tmp_path / "good.tar.gz", tmp_path / "broken.tar.gz"
    team_restore.backup(source, good)
    broken.write_bytes(good.read_bytes()[:-2000])
    volume.mkdir()
    with pytest.raises(ValueError, match="이미 있습니다"):
        team_restore.restore(volume, good)  # an ordinary folder, even an empty one, as before
    monkeypatch.setattr(team_restore.os.path, "ismount", lambda path: Path(path) == volume)
    (volume / "something").touch()
    with pytest.raises(ValueError, match="복원 대상에 이미 자료가 있습니다"):
        team_restore.restore(volume, good)
    assert (volume / "something").exists()
    (volume / "something").unlink()
    identity = volume.stat().st_ino
    with pytest.raises(Exception):
        team_restore.restore(volume, broken)
    assert not list(volume.iterdir())
    # A restore cut by a power failure leaves the mark and part of the files.
    team_restore.begin_restore(volume)
    (volume / "projects").mkdir()
    team_restore.restore(volume, good)
    assert volume.stat().st_ino == identity and not (volume / team_restore.INCOMPLETE).exists()
    assert team_restore.inventory(volume).keys() == team_restore.inventory(source).keys()
