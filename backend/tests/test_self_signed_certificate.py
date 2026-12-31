"""The certificate of the first day for any host name (a hosted machine's name was longer than a common name may be)."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "deploy/self-signed-cert"
pytestmark = pytest.mark.skipif(not shutil.which("openssl"), reason="openssl")
LONG = "inspection-01." + "a" * 39 + ".example.internal"


def make(tmp_path, *args, host="vision"):
    tools = tmp_path / "bin"
    tools.mkdir(exist_ok=True)
    (tools / "hostname").write_text(f"#!/bin/sh\necho '{host}'\n")
    (tools / "hostname").chmod(0o755)
    return subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, timeout=60,
                          env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}", "MV_DATA": str(tmp_path / "data")})


def certificate(tmp_path):
    return subprocess.run(["openssl", "x509", "-noout", "-subject", "-text", "-in", str(tmp_path / "data/tls/server.crt")],
                          capture_output=True, text=True, check=True).stdout


def test_a_long_host_name_goes_into_the_alternative_names_in_full(tmp_path):
    assert len(LONG) == 70
    reply = make(tmp_path, host=LONG)
    assert reply.returncode == 0, reply.stderr
    text = certificate(tmp_path)
    assert f"DNS:{LONG}," in text
    subject = text.splitlines()[0]
    assert subject.replace(" ", "").endswith("CN=inspection-01")
    assert LONG in reply.stdout


@pytest.mark.parametrize("length", [64, 65])
def test_the_longest_common_name_and_one_character_more(tmp_path, length):
    """The name is given here and not taken from the machine: every machine says the same."""
    host = "inspection-01." + "a" * (length - 23) + ".internal"
    assert len(host) == length
    reply = make(tmp_path, "--name", host)
    assert reply.returncode == 0, reply.stderr
    text = certificate(tmp_path)
    assert f"DNS:{host}," in text
    assert text.splitlines()[0].replace(" ", "").endswith("CN=" + (host if length == 64 else "inspection-01"))


def test_an_ordinary_name_stays_the_common_name(tmp_path):
    assert make(tmp_path, "--name", "vision.example.internal").returncode == 0
    text = certificate(tmp_path)
    assert text.splitlines()[0].replace(" ", "").endswith("CN=vision.example.internal")
    assert "DNS:vision.example.internal," in text


@pytest.mark.parametrize("host", ["a" * 64 + ".example", ".".join(["a" * 62] * 5), "-vision", "vision-", "a..b", "(none)"])
def test_a_name_no_certificate_can_carry_is_refused_in_words(tmp_path, host):
    reply = make(tmp_path, host=host)
    assert reply.returncode == 2 and not reply.stdout
    assert f"인증서에 쓸 수 없는 이름입니다: {host}" in reply.stderr and "--name" in reply.stderr
    assert not (tmp_path / "data").exists()


def test_a_failed_attempt_says_why_and_leaves_no_half_pair(tmp_path):
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/openssl").write_text('#!/bin/sh\nfor f; do [ "$p" != -keyout ] || echo half > "$f"; p=$f; done\necho no entropy >&2\nexit 1\n')
    (tmp_path / "bin/openssl").chmod(0o755)
    reply = make(tmp_path)
    assert reply.returncode == 1 and "no entropy" in reply.stderr and "만들지 못했습니다" in reply.stderr
    assert not list((tmp_path / "data/tls").iterdir())


def test_manual_pair_from_published_guide_is_not_an_installer_certificate(tmp_path):
    """The published guide used only the two loopback SANs. The generator always added a name before them."""
    tls = tmp_path / "data/tls"
    tls.mkdir(parents=True)
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:3072", "-nodes", "-days", "30",
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
                    "-keyout", "server.key", "-out", "server.crt"], cwd=tls, check=True, capture_output=True)
    before = certificate(tmp_path)
    assert make(tmp_path, "--signs-others").returncode != 0
    assert make(tmp_path, "--renew").returncode == 1
    assert certificate(tmp_path) == before


@pytest.mark.parametrize("prefix,expected", [("", False), ("DNS:localhost,", True), ("DNS:vision,", True)])
def test_precheck_agrees_with_installer_about_the_published_pair(tmp_path, prefix, expected):
    from backend.team_upgrade_precheck import signing_certificate

    tls = tmp_path / "data/tls"
    tls.mkdir(parents=True)
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "30",
                    "-subj", "/CN=localhost", "-addext", "basicConstraints=critical,CA:TRUE",
                    "-addext", f"subjectAltName={prefix}DNS:localhost,IP:127.0.0.1",
                    "-keyout", "server.key", "-out", "server.crt"], cwd=tls, check=True, capture_output=True)
    assert (make(tmp_path, "--signs-others").returncode == 0) is expected
    assert signing_certificate(tls.parent) is expected
