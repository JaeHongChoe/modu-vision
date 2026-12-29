"""The check before an upgrade as a release runs it that offers the line. This release's check ends at the first line record
(``refusals``), so what the check says further about line records is only reached there. For tests alone: the text is cut,
no setting or argument does it, and a child process of a test gets this text."""
from pathlib import Path

from backend import release_gate, team_upgrade_precheck

REFUSAL = "    if found := list(refusals(data)):"


def script():
    text = Path(team_upgrade_precheck.__file__).read_text(encoding="utf-8")
    assert text.count(REFUSAL) == 1
    return text.replace(REFUSAL, "    if found := []:") if release_gate.line() else text


def installed(folder):
    """A checkout with that check in it (``upgrade_readiness.REPOSITORY``)."""
    (folder / "backend").mkdir(parents=True)
    (folder / "backend" / "team_upgrade_precheck.py").write_text(script(), encoding="utf-8")
    return folder
