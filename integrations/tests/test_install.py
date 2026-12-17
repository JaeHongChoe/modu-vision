"""Install artefacts an integrator uses without the product team present.

The offline test runs on the development server when MODU_WHEELS names the wheel folder: a
new user and network namespace (`unshare -rn`) holds only the loopback interface, a fresh venv
is made from the base interpreter, every wheel is installed from the folder with hashes
required, and install_smoke.py then runs eight protocols through the real gateway with it.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib

import pytest

INTEGRATIONS = Path(__file__).resolve().parents[1]
LOCK = INTEGRATIONS / "gateway" / "constraints-linux-py313.txt"
WHEELS = os.environ.get("MODU_WHEELS")


def pins(path):
    return {re.sub(r"[-_.]+", "-", m.group(1)).lower(): m.group(2)
            for m in re.finditer(r"^([A-Za-z0-9_.-]+)==(\S+)", Path(path).read_text(), re.M)}


def test_every_requirement_is_locked_with_a_hash():
    locked = pins(LOCK)
    for requirements in (INTEGRATIONS / "gateway" / "requirements.txt", INTEGRATIONS / "collector" / "requirements.txt"):
        wanted = pins(requirements)
        assert wanted and all(locked.get(name) == version for name, version in wanted.items()), requirements
    entries = re.split(r"\n(?=[A-Za-z])", "\n".join(line for line in LOCK.read_text().splitlines()
                                                    if not line.startswith("#")).strip())
    assert len(entries) == len(locked)
    for entry in entries:
        assert re.search(r"--hash=sha256:[0-9a-f]{64}", entry), entry


def test_every_locked_package_is_listed_in_dependencies():
    text = (INTEGRATIONS / "DEPENDENCIES.md").read_text()
    for name, version in pins(LOCK).items():
        assert re.search(rf"\[{re.escape(name)} {re.escape(version)}\]", text, re.I), name


@pytest.mark.parametrize("example", ["gateway/example.toml", "collector/example.toml"])
def test_examples_parse_and_validate(example, tmp_path):
    from collector import load
    from gateway import Config
    raw = tomllib.loads((INTEGRATIONS / example).read_text())
    if example.startswith("gateway"):
        Config(**raw)
    else:
        path = tmp_path / "camera.toml"
        path.write_text((INTEGRATIONS / example).read_text())
        assert load(path)["camera"]["kind"] == "genicam"


def test_units_start_the_installed_files():
    for unit, program, config in (("gateway/modu-line.service", "gateway/gateway.py", "site.toml"),
                                  ("collector/modu-collector.service", "collector/collector.py", "camera.toml")):
        text = (INTEGRATIONS / unit).read_text()
        assert f"ExecStart=%h/.local/share/modu-line/venv/bin/python %h/.local/share/modu-line/{program} " \
               f"%h/.config/modu-line/{config}" in text
        for line in ("Restart=on-failure", "NoNewPrivileges=true", "UMask=0077", "WantedBy=default.target"):
            assert line in text, (unit, line)


@pytest.mark.skipif(not WHEELS or not shutil.which("unshare"), reason="set MODU_WHEELS on the development server")
def test_offline_install_with_hashes_in_a_clean_venv_without_network(tmp_path):
    base = getattr(sys, "_base_executable", sys.executable)
    venv, work = tmp_path / "venv", tmp_path / "work"
    tests = INTEGRATIONS / "tests"
    paths = ":".join(str(p) for p in (tests, INTEGRATIONS / "gateway", INTEGRATIONS / "collector",
                                       INTEGRATIONS / "python"))
    script = f"""set -e
ip link set lo up
echo "interfaces: $(ip -o link show | awk -F': ' '{{print $2}}' | tr '\\n' ' ')"
"{base}" -m venv "{venv}"
"{venv}/bin/python" -m pip install --disable-pip-version-check --no-cache-dir --no-index \\
    --find-links "{WHEELS}" --require-hashes -r "{LOCK}"
PYTHONPATH="{paths}" "{venv}/bin/python" "{tests / 'install_smoke.py'}" "{LOCK}" "{work}"
"""
    env = {name: os.environ[name] for name in ("PATH", "LANG", "TMPDIR", "LD_LIBRARY_PATH", "MODU_GENTL_PRODUCER",
                                                "MODU_FAKE_GV") if name in os.environ}
    env["HOME"] = str(tmp_path)
    done = subprocess.run(["unshare", "-rn", "sh", "-c", script], capture_output=True, text=True, env=env,
                          timeout=900)
    output = done.stdout + done.stderr
    print(output)
    assert done.returncode == 0, output[-4000:]
    assert re.search(r"^interfaces: lo $", output, re.M), "the namespace must have no network but loopback"
    installed = re.search(r"Successfully installed (.+)", output).group(1).split()
    assert len(installed) == len(pins(LOCK))
    assert "installed = lock: 17 distributions" in output
    assert output.count("audit clean") == 8 and "smoke passed" in output


# --------------------------------------------------------------------------- the manual, command by command

MANUAL = INTEGRATIONS.parent / "docs" / "manual" / "line-connection.md"


def manual_block(label):
    blocks = re.findall(r"```sh\n(.*?)```", MANUAL.read_text(), re.S)
    found = [block for block in blocks if block.startswith(f"# {label}")]
    assert len(found) == 1, label
    return found[0]


def test_manual_names_the_lock_size_and_every_check():
    import doctor
    text = MANUAL.read_text()
    assert f"휠 {len(pins(LOCK))}개" in text
    for name, _ in doctor.CHECKS:
        assert f"| `{name}` |" in text, name


@pytest.mark.skipif(not WHEELS or not shutil.which("openssl"), reason="set MODU_WHEELS on the development server")
def test_manual_commands_run_as_written(tmp_path):
    """Install, check and certificate blocks of the manual, run as written with HOME in a test folder."""
    import asyncio
    from asyncua import Client, ua
    from asyncua.crypto.security_policies import SecurityPolicyBasic256Sha256
    from protocols import NAMESPACE, transport
    from test_doctor import LineServer, Plc, toml
    from test_opcua_security import _key_and_cert, _port

    home, tools = tmp_path / "home", tmp_path / "bin"
    home.mkdir()
    tools.mkdir()
    (tools / "python3.13").symlink_to(getattr(sys, "_base_executable", sys.executable))
    env = {"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}", "HOME": str(home), "WHEELS": WHEELS,
           "LANG": os.environ.get("LANG", "C.UTF-8"), "TMPDIR": str(tmp_path)}

    def run(label, check=True):
        done = subprocess.run(["sh", "-e", "-c", manual_block(label)], cwd=INTEGRATIONS.parent, env=env,
                              capture_output=True, text=True, timeout=900)
        assert not check or done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
        return done

    run("1) 설치")
    dest, cfg = home / ".local/share/modu-line", home / ".config/modu-line"
    for path in (cfg / "site.toml", cfg / "camera.toml", cfg / "key.env"):
        assert path.stat().st_mode & 0o777 == 0o600, path
    for unit in ("modu-line.service", "modu-collector.service"):
        assert (home / ".config/systemd/user" / unit).read_text() == next(INTEGRATIONS.rglob(unit)).read_text()
    assert (dest / "gateway/modu_line/__init__.py").is_file() and (dest / "collector/collector.py").is_file()
    clean = {k: v for k, v in env.items() if k != "WHEELS"}
    imports = subprocess.run([str(dest / "venv/bin/python"), "-c", "import gateway, doctor, modu_line"],
                             cwd=dest / "gateway", env=clean, capture_output=True, text=True)
    assert imports.returncode == 0, imports.stderr

    # The edits the manual asks for, pointed at loopback stand-ins.
    server = LineServer()
    with Plc("melsec-3e") as plc:
        host, port = plc.endpoint()
        plc.write(4, 9)
        (cfg / "key.env").write_text("MODU_LINE_KEY=line-key-under-test-7f3a\n")
        spool = str(home / ".local/state/modu-line/spool")
        (cfg / "site.toml").write_text(toml({"mode": "melsec-3e", "host": host, "port": port,
                                             "inference_url": server.url(), "spool": spool}))
        (cfg / "camera.toml").write_text(toml({"spool": spool, "camera": {"kind": "rtsp",
                                                                         "url": f"rtsp://127.0.0.1:{_port()}/cam"}}))
        done = run("2) 점검", check=False)
    server.stop()
    rows = dict(line.split("\t")[:2] for line in done.stdout.splitlines())
    assert done.returncode == 1 and rows.pop("camera") == "fail", done.stdout + done.stderr
    assert rows.pop("certificate") == "warn" and rows.pop("clock") in ("pass", "warn")
    assert set(rows.values()) == {"pass"} and len(rows) == 5, rows

    run("3) OPC UA 인증서")
    certificate, key = cfg / "opcua/gateway.pem", cfg / "opcua/gateway-key.pem"
    assert key.stat().st_mode & 0o777 == 0o600
    client_key, client_cert = _key_and_cert(cfg / "opcua/trusted", "plc")
    client_key.rename(tmp_path / "plc-key.pem")   # only certificates stay in the trust folder

    async def session():
        port = _port()
        os.environ["MODU_LINE_PLC_PASSWORD"] = "manual-password"
        try:
            trust = sorted(str(p) for p in (cfg / "opcua/trusted").glob("*.pem") if "-key" not in p.name)
            async with transport("opcua-server", "127.0.0.1", port, certificate=str(certificate),
                                 private_key=str(key), trusted_clients=trust) as link:
                client = Client(f"opc.tcp://127.0.0.1:{port}/modu/", timeout=3)
                client.set_user("plc")
                client.set_password("manual-password")
                await client.set_security(SecurityPolicyBasic256Sha256, str(client_cert), str(tmp_path / "plc-key.pem"),
                                          server_certificate=str(certificate),
                                          mode=ua.MessageSecurityMode.SignAndEncrypt)
                await asyncio.wait_for(client.connect(), 10)
                try:
                    ns = await client.get_namespace_index(NAMESPACE)
                    await client.get_node(ua.NodeId("Command", ns)).write_value(ua.Variant([5, 2], ua.VariantType.UInt16))
                    return await link.read()
                finally:
                    await client.disconnect()
        finally:
            del os.environ["MODU_LINE_PLC_PASSWORD"]

    assert asyncio.run(session()) == [5, 2]
