"""프로젝트 이름에 개인 키 표시의 일부가 있어도 팀 백업에 프로젝트 설명 파일을 보존한다."""
import json
import tarfile

from fastapi.testclient import TestClient

ORIGIN = "https://team.test"
PASSWORD = "fixture-password-123"


def test_repro_project_name_with_key_marker_does_not_block_team_backup(tmp_path):
    from backend.team_restore import backup
    from backend.team_server import make_app

    data, dist = tmp_path / "data", tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("frontend", encoding="utf-8")
    data.mkdir()
    app = make_app(data, dist, ORIGIN)
    app.state.accounts.bootstrap("admin", PASSWORD)
    client = TestClient(app, base_url=ORIGIN)
    login = client.post("/api/session/login", headers={"Origin": ORIGIN},
                        json={"username": "admin", "password": PASSWORD})
    assert login.status_code == 200, login.text
    headers = {"Origin": ORIGIN, "X-CSRF-Token": login.json()["csrf_token"]}
    created = client.post("/api/v2/projects", headers=headers,
                          json={"name": "키 PRIVATE KEY----- 안내", "task": "classification"})
    assert created.status_code == 201, created.text
    project = created.json()["id"]

    archive = tmp_path / "backup.tar.gz"
    backup(data, archive)
    with tarfile.open(archive) as tar:
        names = tar.getnames()
        [metadata] = (data / "projects").glob(f"*-{project}/project.json")
        assert json.load(tar.extractfile(str(metadata.relative_to(data))))["name"] == "키 PRIVATE KEY----- 안내"
    assert any(name.startswith("projects/") and project in name and name.endswith("/project.json")
               for name in names), "백업에 그 프로젝트의 설명 파일이 없다"
