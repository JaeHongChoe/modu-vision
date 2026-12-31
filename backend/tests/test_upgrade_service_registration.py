"""Only an active service of this installation without a registration note needs the reminder."""
from pathlib import Path
import sys

import pytest

from backend.tests.test_acceptance_rollback_2026_12_22 import script, site, upgrade  # noqa: F401

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux deploy scripts")


@pytest.mark.parametrize("note", ["", "MODU_SERVICE_WRITE_RESTRICTION=unrestricted"])
def test_upgrade_names_the_registration_step_for_an_older_unit(site, note):  # noqa: F811
    script(Path(site.env["PATH"].partition(":")[0]) / "systemctl", '''#!/bin/sh
case "$*" in
    *"show -p ActiveState -p WorkingDirectory -p Environment -- modu-team.service")
        echo ActiveState=active
        echo "WorkingDirectory=$PWD"
        echo "Environment=OTHER=hidden $NOTE";;
esac
exit 0
''')
    release = site.release("deploy/install", "#!/bin/sh\nexit 0 # next\n")
    done = upgrade(site, release, NOTE=note)
    assert site.head() == release and site.health() == 200
    assert "OTHER=hidden" not in done.stdout + done.stderr
    lines = [line for line in done.stdout.splitlines() if "쓰기 제한 확인 기록" in line]
    if note:
        assert lines == []
    else:
        line, = lines
        assert "관리자 안내의 ‘서비스 쓰기 제한’" in line
        assert "처음 등록할 때와 같은 인수" in line and "서비스를 중지" in line
        assert "MV_DATA=" in line and "deploy/install-service" in line
