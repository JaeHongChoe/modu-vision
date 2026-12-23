"""Installing again on a line PC keeps its configuration and its line key.

Before 2026-12-22 the install commands of the manual, run a second time, replaced site.toml and camera.toml with the
examples and emptied key.env. The Linux blocks run here as written with HOME in a test folder and stand-ins for Python
and systemd; test_install.py runs the same block with the real wheels. Nothing here proves Windows behaviour: that part
only reads install.ps1. windows_services.ps1 installs again on the Windows runner.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from test_install import INTEGRATIONS, MANUAL, manual_block

linux_only = pytest.mark.skipif(os.name == "nt" or not shutil.which("install"), reason="Linux install commands")
PYTHON = """#!/bin/sh
[ "$1 $2" = "-m venv" ] || exit 0
mkdir -p "$3/bin"
cp "$0" "$3/bin/python"
"""
CONFIG = {"site.toml": 'mode = "this line"\n', "camera.toml": 'camera = "this camera"\n', "key.env": "MODU_LINE_KEY=x\n"}


@pytest.fixture
def pc(tmp_path):
    home, tools = tmp_path / "home", tmp_path / "bin"
    home.mkdir()
    tools.mkdir()
    for name, text in (("python3.13", PYTHON), ("systemctl", '#!/bin/sh\necho "$*" >> "$HOME/systemctl.log"\n')):
        (tools / name).write_text(text)
        (tools / name).chmod(0o755)
    env = {"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}", "HOME": str(home), "WHEELS": str(tmp_path),
           "LANG": "C.UTF-8"}

    def run(block, **extra):
        done = subprocess.run(["sh", "-e", "-c", block], cwd=INTEGRATIONS.parent, env={**env, **extra},
                              capture_output=True, encoding="utf-8", timeout=60)
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stdout

    return home, home / ".config" / "modu-line", run


def configure(cfg):
    for name, text in CONFIG.items():
        (cfg / name).write_text(text)


@linux_only
def test_the_first_installation_writes_private_examples(pc):
    _, cfg, run = pc
    assert "기존 설정" not in run(manual_block("1) 설치"))
    assert (cfg / "site.toml").read_bytes() == (INTEGRATIONS / "gateway" / "example.toml").read_bytes()
    assert (cfg / "camera.toml").read_bytes() == (INTEGRATIONS / "collector" / "example.toml").read_bytes()
    assert (cfg / "key.env").read_bytes() == b""
    assert sorted(path.name for path in cfg.iterdir()) == sorted(CONFIG)
    assert all(path.stat().st_mode & 0o777 == 0o600 for path in cfg.iterdir())


@linux_only
def test_installing_again_keeps_the_configuration_and_the_key_and_says_so(pc):
    _, cfg, run = pc
    run(manual_block("1) 설치"))
    configure(cfg)
    told = run(manual_block("1) 설치"))
    for name, text in CONFIG.items():
        assert (cfg / name).read_text() == text
        assert f"기존 설정을 그대로 둡니다: {cfg / name}" in told
    assert sorted(path.name for path in cfg.iterdir()) == sorted(CONFIG)


@linux_only
def test_replacing_the_configuration_takes_an_explicit_option_and_keeps_the_previous_files(pc):
    _, cfg, run = pc
    run(manual_block("1) 설치"))
    configure(cfg)
    told = run(manual_block("1) 설치"), REPLACE_CONFIG="yes")
    assert (cfg / "key.env").read_bytes() == b"" and "this line" not in (cfg / "site.toml").read_text()
    for name, text in CONFIG.items():
        previous, = cfg.glob(f"{name}.before-*")
        assert previous.read_text() == text and previous.stat().st_mode & 0o777 == 0o600
        assert str(previous) in told


@linux_only
def test_two_upgrades_in_the_same_second_keep_both_copies_and_no_key_stays_readable(pc):
    home, cfg, run = pc
    run(manual_block("1) 설치"))
    configure(cfg)
    (cfg / "key.env").chmod(0o644)
    # The clock stands still for the first five questions and then moves on.
    clock = home.parent / "bin" / "date"
    clock.write_text('#!/bin/sh\necho x >> "$HOME/clock"\n'
                     'if [ "$(wc -l < "$HOME/clock")" -lt 5 ]; then echo 20261222-120000; else echo 20261222-120001; fi\n')
    clock.chmod(0o755)
    section = MANUAL.read_text(encoding="utf-8").split("### Linux 업그레이드")[1]
    block = re.search(r"```sh\n(.*?)```", section, re.S).group(1)
    run(block)
    (cfg / "site.toml").write_text("second")
    run(block)
    kept = sorted(cfg.parent.glob("modu-line.before-*"))
    assert [(path / "site.toml").read_text() for path in kept] == [CONFIG["site.toml"], "second"]
    assert len(list((home / ".local" / "share").glob("modu-line.before-*"))) == 2
    assert all(path.stat().st_mode & 0o077 == 0 for path in cfg.parent.rglob("key.env"))


@linux_only
def test_the_upgrade_commands_replace_the_programs_and_not_the_configuration(pc):
    home, cfg, run = pc
    run(manual_block("1) 설치"))
    configure(cfg)
    programs = home / ".local" / "share" / "modu-line"
    (programs / "gateway" / "old.py").write_text("old")
    unit = home / ".config" / "systemd" / "user" / "modu-line.service"
    unit.write_text("old")
    section = MANUAL.read_text(encoding="utf-8").split("### Linux 업그레이드")[1]
    run(re.search(r"```sh\n(.*?)```", section, re.S).group(1))
    assert {name: (cfg / name).read_text() for name in CONFIG} == CONFIG
    saved, = cfg.parent.glob("modu-line.before-*")
    assert {name: (saved / name).read_text() for name in CONFIG} == CONFIG
    before, = programs.parent.glob("modu-line.before-*")
    assert (before / "gateway" / "old.py").exists() and not (programs / "gateway" / "old.py").exists()
    assert (programs / "gateway" / "gateway.py").is_file() and (programs / "venv" / "bin" / "python").is_file()
    assert unit.read_bytes() == (INTEGRATIONS / "gateway" / "modu-line.service").read_bytes()
    calls = (home / "systemctl.log").read_text().splitlines()
    assert calls == ["--user stop modu-line.service modu-collector.service", "--user daemon-reload"]


def test_the_windows_installer_writes_a_configuration_only_when_none_exists_or_on_request():
    """Unverified on Windows: the text of install.ps1 only."""
    script = (INTEGRATIONS / "windows" / "install.ps1").read_text(encoding="utf-8-sig")
    assert re.search(r"param\((.*?)\n\)", script, re.S).group(1).rstrip().endswith("[switch]$ReplaceConfiguration")
    decide = re.search(r"function Test-LineConfigurationNeeded.*?\n}\n", script, re.S).group(0)
    keep = decide.index("if (!$ReplaceConfiguration) {")
    # A second run in the same second finds another name, and the moved file is readable for administrators only.
    assert "Test-Path -LiteralPath $old" in decide and "Set-LineAccess $old @() 'Read' -File" in decide
    assert decide.index("Assert-LineItem $Path") < keep < decide.index("return $false") < decide.index("Move-Item")
    assert "기존 설정을 그대로 둡니다. $Path" in decide[keep:decide.index("return $false")]
    # Every command that creates one of the four files comes straight after that question.
    loops = re.findall(r"foreach \(\$file in ([^)]*)\) \{\n(.*?)\n}\n", script, re.S)
    files = {name for names, _ in loops for name in re.findall(r"'([^']+)'", names)}
    assert files == {"site.toml", "camera.toml", "key.env", "camera.env"}
    for _, body in loops:
        write = re.search(r"WriteAllText\(\$target|New-Item -ItemType File -Path \$target", body)
        assert body.count("if (Test-LineConfigurationNeeded $target) {") == 1
        assert body.index("if (Test-LineConfigurationNeeded $target) {") < write.start()
    assert len(re.findall(r"WriteAllText\(|New-Item ", script)) == 2


def test_the_windows_runner_installs_again():
    runner = Path(INTEGRATIONS / "tests" / "windows_services.ps1").read_text(encoding="ascii")
    assert "-ReplaceConfiguration:($round -eq 'replace')" in runner and "Did not keep $file" in runner
