"""This release opens no data folder that holds line records, or of which nobody can say whether it does.

The rule and the count are in ``team_upgrade_precheck`` (``refusals``), which also runs without the rest of the program.
This is the same question at every other place that picks a data folder: before the first folder is made, the first store
is opened and the first record is changed (docs/rebuild/design-release-locks-2026-12-23.md, 2.2)."""
from __future__ import annotations

from pathlib import Path
import tempfile
from zipfile import ZipFile

from backend import release_gate
from backend.team_upgrade_precheck import project_refusal, refusal_lines, refusals

START = "서버를 시작하지 않았습니다. 이 데이터 폴더를 만든 버전으로 여십시오."
MOVE = "데이터를 옮기지 않았습니다. 이 데이터 폴더를 만든 버전으로 여십시오."
RESTORE = "이 버전으로 열 수 없는 백업이라 복원하지 않았습니다. 백업 파일은 그대로입니다. 백업을 만든 버전으로 복원하십시오."
LEDGER, PHOTOS = "v2/line-decisions.sqlite", "v2/line-originals/"


class CannotOpen(ValueError):
    """The data is whole. This version is the wrong one for it."""


def refuse(data, said=START, *, projects=None):
    if release_gate.line():
        return
    if found := list(refusals(data, projects=projects)):
        raise CannotOpen("\n".join([*refusal_lines(found), said]))


def refuse_archive(source: ZipFile, name):
    """The same for the backup of one project, before anything of it is unpacked where the server looks: only what the
    question reads is taken out, into a temporary folder."""
    if release_gate.line():
        return
    with tempfile.TemporaryDirectory() as folder:
        project = Path(folder) / "project"
        for info in source.infolist():
            relative = info.filename.removeprefix("project/")
            if relative == info.filename or info.is_dir():
                continue
            asked = relative in ("project.json", LEDGER, LEDGER + "-wal", LEDGER + "-journal") or relative.startswith(
                PHOTOS + "index.sqlite")
            if relative.startswith("v2/"):
                (project / "v2").mkdir(parents=True, exist_ok=True)
            if not asked and not relative.startswith(PHOTOS):
                continue
            place = project / (relative if asked else PHOTOS + "photo")
            place.parent.mkdir(parents=True, exist_ok=True)
            with source.open(info) as inside, place.open("wb") as out:
                while asked and (chunk := inside.read(1024**2)):   # of a photo only that it is there
                    out.write(chunk)
        if (why := project_refusal(project)) is not None:
            raise CannotOpen("\n".join([*refusal_lines([(name, why)]), RESTORE]))
