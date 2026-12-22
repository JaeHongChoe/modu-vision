"""Opt-in: list the names that the product wrote into a data folder during a test run and that no backup would hold.

    MODU_DATA_NAMES=/some/folder python -m pytest -p backend.tests.data_names_plugin backend/tests/...
    cat /some/folder/*.txt | sort -u

Backups contain only what backend/team_contents.py lists. A name printed here is either something a test put into the
folder itself, or a new file of the product that belongs on that list.
"""
import os
from pathlib import Path, PurePosixPath
import re

from backend.team_contents import is_project, written_by_product

LEVELS = ("", "projects", "state", "accounts", "assistant", "tls")
EXPECTED = {"backups", "tmp", "admin-password", "secrets"}
missing = {}


def unlisted(root):
    places = [PurePosixPath(level) for level in LEVELS]
    if (root / "projects").is_dir():
        for project in (root / "projects").iterdir():
            if project.is_dir() and is_project(project):
                places += [PurePosixPath("projects", project.name), PurePosixPath("projects", project.name, "v2")]
    for place in places:
        if (root / place).is_dir():
            for name in os.listdir(root / place):
                if not (place == PurePosixPath("") and name in EXPECTED) and not written_by_product(root, place / name):
                    yield place / name


def look(top, item):
    for here, folders, _ in os.walk(top):
        if "projects" in folders:
            for path in unlisted(Path(here)):
                name = re.sub(r"[0-9a-f]{8,}", "#", str(path))
                name = re.sub(r"^projects/[^/]+/", "projects/<project>/", name) if name.count("/") > 1 else name
                missing.setdefault(name, item)
            folders.remove("projects")


def pytest_runtest_teardown(item):
    path = getattr(item, "funcargs", {}).get("tmp_path")
    if path:
        look(path, item.nodeid)


def pytest_sessionfinish(session):
    factory = getattr(session.config, "_tmp_path_factory", None)
    if factory:
        look(factory.getbasetemp(), "(a folder shared by a module or the session)")
    target = os.environ.get("MODU_DATA_NAMES")
    if target:
        Path(target).mkdir(parents=True, exist_ok=True)
        (Path(target) / f"{os.getpid()}.txt").write_text(
            "".join(f"{name}\t{item}\n" for name, item in sorted(missing.items())))
