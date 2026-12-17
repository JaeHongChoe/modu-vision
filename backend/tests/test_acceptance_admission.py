"""Acceptance review: request admission, spreadsheet cells, and names shown to people.

These call the product functions and the team listener on the loopback test client.
"""
import io
import json
import tarfile

import pytest
from backend.tests.test_team_server import login, team  # noqa: F401


def test_a_write_without_a_length_is_refused(team):
    _, client = team
    headers = login(client, "admin")
    response = client.post("/api/v2/projects", headers={**headers, "content-length": ""},
                           json={"name": "sized", "task": "classification"})
    assert response.status_code == 411


def test_a_declared_length_larger_than_the_body_cannot_stall_the_listener(team):
    """A client that announces 1 MiB and then stops must be cut off, not held open.

    The test client sends exactly the bytes it is given, so a short body against a long
    Content-Length is the slow-request case the listener has to bound itself.
    """
    _, client = team
    headers = login(client, "admin")
    sent = client.build_request("POST", "/api/session/activity", headers={
        **headers, "content-type": "application/json", "content-length": "1000",
    }, content=b"{}")
    response = client.send(sent)
    assert response.status_code == 400, response.status_code


def test_formula_cells_are_text_in_every_spreadsheet_writer(tmp_path):
    import csv
    from xml.etree import ElementTree as ET
    from zipfile import ZipFile

    from backend.api.routes_inspections import _csv_cell
    from backend.api.v2.photo_tags import cell
    from backend.api.v2.report_files import write_evaluation_csv, write_xlsx
    from backend.api.v2.report_tables import Table

    hostile = ("=cmd|'/c calc'!A1", "+1+1", "-2+3", "@SUM(A1)", "\t=1", " =1+1", "\n=1")
    for value in hostile:
        assert str(_csv_cell(value)).startswith("'"), value
        assert str(cell(value)).startswith("'"), value
    table = Table("이름", ("항목",), [(value,) for value in hostile])
    csv_path = tmp_path / "evaluation.csv"
    write_evaluation_csv(csv_path, [Table("모델 평가 집계", ("항목",), [(value,) for value in hostile])])
    rows = list(csv.reader(csv_path.open(encoding="utf-8-sig")))
    for row in rows[1:]:
        assert row[0].startswith("'"), row
    book = tmp_path / "report.xlsx"
    write_xlsx(book, [table])
    sheet = ZipFile(book).read("xl/worksheets/sheet1.xml")
    root = ET.fromstring(sheet)
    cells = [node.text or "" for node in root.iter() if node.tag.endswith("}t")]
    for value in hostile:
        assert any(item.startswith("'") and value.lstrip(" \t\r\n") in item for item in cells), value


def test_a_project_name_cannot_break_out_of_a_mail_header(tmp_path, monkeypatch):
    from email import message_from_bytes
    from email.policy import default
    from backend.api.v2.alert_mail import compose

    monkeypatch.setenv("MODU_SMTP_HOST", "relay.mail.test")
    monkeypatch.setenv("MODU_SMTP_FROM", "alerts@mail.test")
    project = tmp_path / "proj"
    (project / "v2").mkdir(parents=True)
    (project / "project.json").write_text(json.dumps({
        "name": "라인1\r\nBcc: other@mail.test", "id": "abcd1234",
    }), encoding="utf-8")
    raw = compose(project / "v2", {"type": "test", "message": "확인"}, 7, ["ops@mail.test"])
    parsed = message_from_bytes(raw, policy=default)
    assert "bcc" not in {name.lower() for name in parsed.keys()}
    assert "\r" not in parsed["Subject"] and "\n" not in parsed["Subject"]


def test_a_name_with_markup_is_text_in_an_html_report(tmp_path):
    from backend.api.v2.report_files import write_html
    from backend.api.v2.report_tables import Table

    title = '<script>alert(1)</script>'
    table = Table(title, ("<b>항목</b>",), [("<img src=x onerror=alert(1)>",)])
    path = tmp_path / "report.html"
    write_html(path, title, [table])
    text = path.read_text(encoding="utf-8")
    assert "<script>" not in text
    assert "&lt;script&gt;" in text
    assert "<img src=x" not in text


def test_restore_refuses_an_archive_that_points_outside_the_data_folder(tmp_path):
    from backend.team_restore import restore

    archive = tmp_path / "hostile.tar.gz"
    outside = tmp_path / "outside"
    root = tmp_path / "restored"
    with tarfile.open(archive, "w:gz") as tar:
        payload = b"owned"
        info = tarfile.TarInfo("../outside/planted.txt")
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))
    with pytest.raises((ValueError, tarfile.TarError, OSError)):
        restore(root, archive)
    assert not outside.exists()
    assert not root.exists() or not any(root.rglob("planted.txt"))


def test_restore_refuses_a_truncated_archive(tmp_path):
    from backend.team_restore import backup, restore

    source = tmp_path / "source"
    (source / "projects").mkdir(parents=True)
    (source / "projects" / "note.txt").write_text("kept", encoding="utf-8")
    archive = tmp_path / "backup.tar.gz"
    backup(source, archive)
    archive.write_bytes(archive.read_bytes()[:40])
    target = tmp_path / "restored"
    with pytest.raises((ValueError, tarfile.TarError, OSError, EOFError)):
        restore(target, archive)
    assert not target.exists()
