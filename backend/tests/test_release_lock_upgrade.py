"""T13 of docs/rebuild/design-release-locks-2026-12-23.md: an upgrade says once, in its check and in its report, that this
release opens no automatic pass, in the words of the target commit, and is never stopped by that alone."""
import json
import sys

import pytest

from backend import release_gate, team_upgrade_precheck, upgrade_comparison
from backend.tests.test_acceptance_rollback_2026_12_22 import REPO, site, upgrade  # noqa: F401  (fixture)

MORE = "자동 합격을 사용하던 프로젝트에서는 사람이 확인할 사진이 늘어납니다."
SAID = f"{release_gate.AUTOMATIC_PASS_MESSAGE} {MORE}"
NEXT = "a" * 40


@pytest.mark.parametrize("tool", [team_upgrade_precheck, upgrade_comparison], ids=["check", "report"])
def test_the_files_that_run_by_themselves_say_what_the_release_gate_says(tool):
    """The commit that opens automatic pass empties both."""
    assert tool.RELEASE_NOTICES == ((release_gate.AUTOMATIC_PASS_MESSAGE, MORE) if not release_gate.automatic_pass() else ())


def model(**counts):
    return dict(project="p", name="부품", folder="p", task="classification", model="m", basis="recent", notPassed=0, waiting=0,
                photos=1, judged=1, newPass=0, lostPass=0, changed=0, unchanged=0, notCompared=0, neitherJudged=0,
                scoreMoved=0, scoreMovedMost=0, unread=[], modelFilesChanged=False, criterionChanged=False,
                undesignated=False, modelSha256="", criterion="") | counts


@pytest.mark.parametrize("models", [[], [model(photos=0, judged=0)], [model(lostPass=1)]],
                         ids=["no model", "no photo to compare", "a pass that became a re-check"])
def test_the_report_says_it_once_and_goes_on(models, tmp_path, capsys):
    assert upgrade_comparison.finish(tmp_path, NEXT, dict(models=models, blocks=[], rows=[], rowsTotal=0)) == 0
    assert capsys.readouterr().out.count(SAID) == 1
    report, = upgrade_comparison.report_files(tmp_path)
    kept = json.loads(report.read_text(encoding="utf-8"))
    assert (kept["result"], kept["notices"]) == ("passed", [release_gate.AUTOMATIC_PASS_MESSAGE, MORE])


def test_a_report_of_an_earlier_release_is_shown_without_it():
    report = dict(next=NEXT, models=[], blocks=[], result="passed", rowsTotal=0)
    assert SAID not in "\n".join(upgrade_comparison.summary(report))


@pytest.mark.skipif(sys.platform != "linux", reason="Linux deploy scripts")
def test_the_real_upgrade_says_it_in_the_words_of_the_target_and_goes_through(site):  # noqa: F811
    """The installed release says something else: only the files of the target commit can have the sentence below."""
    texts = {name: (REPO / "backend" / name).read_text(encoding="utf-8")
             for name in ("team_upgrade_precheck.py", "upgrade_comparison.py")}
    other = "대상 커밋만 하는 말입니다."
    assert all(text.count(MORE) == 1 for text in texts.values())
    (site.checkout / "backend/team_upgrade_precheck.py").write_text(
        texts["team_upgrade_precheck.py"].replace(MORE, other), encoding="utf-8")
    release = site.release("backend/upgrade_comparison.py", texts["upgrade_comparison.py"].replace(MORE, other))
    assert release != site.previous and MORE in (site.checkout / "backend/upgrade_comparison.py").read_text(encoding="utf-8")
    done = upgrade(site, release, check=False)
    assert done.returncode == 0, (done.stdout[-3000:], done.stderr[-3000:])
    said = f"{release_gate.AUTOMATIC_PASS_MESSAGE} {other}"
    assert (done.stderr.count(said), done.stdout.count(said)) == (1, 1), (done.stdout, done.stderr)
    assert MORE not in done.stdout + done.stderr
    # The three outcomes apart: the commit, the data, the start.
    assert site.head() == release and site.calls()[-1] == "start" and site.health() == 200
    report, = upgrade_comparison.report_files(site.data)
    kept = json.loads(report.read_text(encoding="utf-8"))
    assert (kept["result"], kept["notices"][-1], kept["next"]) == ("passed", other, release)
