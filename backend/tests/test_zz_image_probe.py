"""One-off: the first layer of deploy/offline/Dockerfile has zone data for the product's kind of Python."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
PROBE = """
FROM {base}
USER root
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uv
RUN /uv python install 3.13
RUN /uv run --no-project --python 3.13 python -c "import datetime, sys, zoneinfo; print('PY', sys.version.split()[0]); print('ZONE', datetime.datetime(2026, 12, 24, 3, tzinfo=zoneinfo.ZoneInfo('Asia/Seoul')).isoformat())"
"""


def build(text, tmp_path, tag):
    path = tmp_path / tag
    path.write_text(text)
    return subprocess.run(["docker", "build", "--progress=plain", "-t", f"probe-{tag}", "-f", str(path), str(tmp_path)],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=900)


def test_image(tmp_path):
    text = (ROOT / "deploy/offline/Dockerfile").read_text().split("ARG DEVICE")[0]
    first = build(text, tmp_path, "runtime")
    assert first.returncode == 0, first.stderr[-3000:]
    good = build(PROBE.format(base="probe-runtime"), tmp_path, "good")
    assert good.returncode == 0 and "ZONE 2026-12-24T03:00:00+09:00" in good.stderr + good.stdout, good.stderr[-3000:]
    without = build(text.replace(" tzdata", ""), tmp_path, "without")
    assert without.returncode == 0, without.stderr[-3000:]
    bad = build(PROBE.format(base="probe-without"), tmp_path, "bad")
    assert bad.returncode != 0 and "ZoneInfoNotFoundError" in bad.stderr + bad.stdout, bad.stderr[-3000:]
