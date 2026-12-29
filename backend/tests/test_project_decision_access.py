"""운영 → 기록: 프로젝트의 결정 기록은 그 프로젝트의 역할로 읽고 내려받는다. 역할이 없는 프로젝트의 기록은 읽지 못한다."""
import re

import pytest

from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)


@pytest.mark.parametrize("role", ["manager", "inspector"])
def test_project_roles_read_and_export_their_own_decision_records_only(team, role):  # noqa: F811
    app, client = team
    admin = login(client, "admin")
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")

    def project(name):
        created = client.post("/api/v2/projects", headers=admin, json={"name": name, "task": "classification"})
        path = "/api/v2/projects/" + created.json()["id"]
        assert client.put(path + "/access", headers=admin,
                          json={"mode": "assigned", "losingAccess": [uid]}).is_success
        return path

    own, other = project("기록 있음"), project("역할 없음")
    assert client.put(own + "/access/assignment", headers=admin, json={"userId": uid, "role": role}).is_success

    login(client, "member")
    page = client.get(own + "/decisions", params={"start": "2026-12-01"})
    assert page.status_code == 200, page.text
    assert page.json() == {"items": [], "nextCursor": None}
    exported = client.get(own + "/decisions", params={"format": "csv"})
    assert exported.status_code == 200 and exported.headers["content-type"].startswith("text/csv")
    header = exported.content.decode("utf-8-sig").splitlines()[0]
    # The published columns remain a prefix for positional readers. New fields follow them.
    assert header.split(",")[:26] == [
        "판정 번호", "시각", "프로젝트", "출처", "모델", "모델 번호", "모델 생성 시각",
        "판정 기준 버전", "판정 기준", "사진 해시", "사진", "판정", "사유", "영역", "판정 변경 이력",
        "영역 판정", "이전 검사 번호", "게시", "검사 설정", "사유 상세", "자동 합격 기준", "자동 합격 예외 사유",
        "검사 구분", "두 사람 확인", "부품 번호", "모델 식별자(지원용)"]
    assert re.search(r",부품 직접 확인,삭제한 검사,시각\([^)]+\),모델 생성 시각\([^)]+\)$", header)
    # 다른 프로젝트의 기록은 그 프로젝트가 있다는 것도 알리지 않는다
    assert client.get(other + "/decisions").status_code == 404
    assert client.get(other + "/decisions", params={"format": "csv"}).status_code == 404


def test_designation_requires_operating_permission_and_ownership():
    from backend.api.v2.access import effective_access
    actor = {"id": "member", "username": "owner", "administrator": False}
    for assigned in ("viewer", "labeller", "manager"):
        state = {"created_by": "owner", "projectRoles": {"member": assigned}}
        assert effective_access(state, actor)["canDesignate"] == (assigned == "manager")
    assert not effective_access({"created_by": "other"}, actor)["canDesignate"]
