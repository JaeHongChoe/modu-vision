"""Which version of the product this is: its number, its commit and when that commit was made.

The number alone does not order two installations, because it changes seldom. The commit time does. A checkout asks
git. An offline bundle or a source download has no git folder; ``git archive`` fills in ``deploy/RELEASE`` for them
(``export-subst`` in ``.gitattributes``). Neither: the commit is unknown and stays unknown.
"""
from datetime import datetime, timezone
from pathlib import Path
import re
import subprocess

VERSION = "0.1.0"
REPOSITORY = Path(__file__).resolve().parent.parent
COMMIT = re.compile(r"([0-9a-f]{40}) (\d{1,12})")


def _number_in(folder):
    if folder == REPOSITORY:
        return VERSION
    try:
        found = re.search(r'^VERSION = "([0-9.]+)"$', (folder / "backend" / "product_version.py").read_text("utf-8"), re.M)
    except (OSError, ValueError):
        found = None
    return found[1] if found else "0.1.0"  # what every release from before this file was


def of(folder):
    text, number = "", _number_in(folder)
    if (folder / ".git").exists():
        try:
            text = subprocess.run(["git", "--no-optional-locks", "-C", str(folder), "show", "-s", "--format=%H %ct", "HEAD"],
                                  capture_output=True, encoding="utf-8", errors="replace", timeout=20).stdout
        except (OSError, subprocess.TimeoutExpired):
            pass
    else:
        try:
            text = (folder / "deploy" / "RELEASE").read_text(encoding="utf-8")
        except (OSError, ValueError):
            pass
    found = COMMIT.fullmatch(text.strip())
    if not found:
        return dict(version=number, revision=None, committedAt=None)
    return dict(version=number, revision=found[1],
                committedAt=datetime.fromtimestamp(int(found[2]), timezone.utc).isoformat())


def current():
    return of(REPOSITORY)


def _number(product):
    return tuple(int(part) for part in str(product["version"]).split("."))


def newer(product, here):
    """Is ``product`` newer than ``here``? None when it cannot be told."""
    try:
        if _number(product) != _number(here):
            return _number(product) > _number(here)
        if product.get("revision") and product["revision"] == here.get("revision"):
            return False
        return datetime.fromisoformat(product["committedAt"]) > datetime.fromisoformat(here["committedAt"])
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def name(product):
    revision, at = product.get("revision"), product.get("committedAt")
    return f"{product.get('version')} (커밋 {revision[:12]}, {at[:10]})" if revision and at else f"{product.get('version')} (커밋 확인 불가)"
