"""Extend S6-07's CI/version checks to the public entry points. No network or subprocesses."""
from importlib.util import find_spec
import json
import os
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from backend.tests.test_service_s6_07 import ROOT, read


DOCUMENTS = ("README.md", "CONTRIBUTING.md", "docs/STATUS.md", "docs/CODE_GUIDE.md",
             "docs/README.md", "docs/rebuild/README.md")
LINK = re.compile(r'''(?:\]\(|(?:href|src)=["']|^\s*\[[^]]+\]:\s*)([^\s"')]+)''')
PATH = re.compile(r"(?:[\w.-]+/)+[\w.-]*|[\w.-]+\.(?:md|py|tsx?|m?js|json|lock|ya?ml|sh|css|txt)|LICENSE")


def anchors(path):
    # GitHub keeps hyphens and underscores, drops heading punctuation and numbers duplicates.
    seen = set()
    for heading in re.findall(r"^#{1,6} +(.+)$", path.read_text(encoding="utf-8"), re.M):
        name = re.sub(r"[^\w -]", "", heading.strip().lower()).replace(" ", "-")
        slug = name
        suffix = 0
        while slug in seen:
            suffix += 1
            slug = f"{name}-{suffix}"
        seen.add(slug)
    return seen


def module_exists(name):
    # A local module need not be importable on this platform. Do not import its parents.
    module = ROOT.joinpath(*name.split("."))
    if module.with_suffix(".py").is_file() or (module / "__main__.py").is_file():
        return True
    if "." not in name and find_spec(name) is not None:
        return True
    # README creates a venv before invoking pip. The test runner itself may be pip-free.
    if name == "pip" and find_spec("ensurepip") is not None:
        import ensurepip
        return bool(ensurepip.version())
    return False


def test_project_documents():
    scripts = {folder: json.loads(read(folder / "package.json"))["scripts"]
               for folder in (Path("."), Path("web"))}
    missing = []
    indexed = set()
    for doc in DOCUMENTS:
        source = ROOT / doc
        if not source.is_file():
            missing.append(f"{doc}:1: document missing")
            continue
        fenced = False
        cwd = Path(".")
        for number, line in enumerate(read(doc).splitlines(), 1):
            def require(ok, target):
                if not ok:
                    missing.append(f"{doc}:{number}: {target}")

            if line.startswith("```"):
                fenced = not fenced
                cwd = Path(".")
                continue
            if not fenced:
                for url in LINK.findall(line):
                    ref = urlsplit(url)
                    if ref.scheme or ref.netloc:
                        continue
                    target = (source.parent / unquote(ref.path)).resolve() if ref.path else source
                    require(target.exists(), url)
                    if ref.fragment and target.is_file():
                        require(unquote(ref.fragment) in anchors(target), url)
                    if doc == "docs/README.md":
                        indexed.add(target)
            # The guide's browser table gives each command's working directory in the first cell.
            base = Path("web") if line.startswith("| `web/e2e") else cwd
            if fenced and line.strip() in ("cd web", "cd .."):
                cwd = Path("web") if line.strip() == "cd web" else Path(".")
                continue
            for command in ([line] if fenced else re.findall(r"`([^`]+)`", line)):
                for part in command.split():
                    name = part.strip("'\"(),")
                    if PATH.fullmatch(name) and not name.startswith(".venv/"):
                        path = ROOT / (Path(".") if name.startswith("web/") else base) / name
                        require(path.is_dir() if name.endswith("/") else path.exists(), name)
            for script in re.findall(r"\bnpm run ([\w:-]+)", line):
                require(script in scripts[base], f"npm run {script} ({base}/package.json)")
            for name in re.findall(r"\bpython -m ([\w.]+)", line):
                require(module_exists(name), f"python -m {name}")
            for tool in re.findall(r"(?<![\w/])deploy/[\w-]+(?![\w./-])", line):
                path = ROOT / tool
                require(path.is_file() and os.access(path, os.X_OK), tool)

    for path in (ROOT / "docs").iterdir():
        if path.is_file() and path.resolve() not in indexed:
            missing.append(f"docs/README.md:1: missing index entry for {path.name}")
    assert not missing, "\n".join(missing)
