"""Generate the assistant coverage table from the team and core OpenAPI routes."""

import os
from pathlib import Path

from generate_api_types import ROOT, main


def render(spec):
    from backend.assistant.catalogue import operation_coverage
    from backend.assistant.tool_help import PROVIDER_NAMES

    rows = sorted(operation_coverage(spec), key=lambda row: (row[2], row[1]))
    lines = [
        "# 도우미 API 적용 범위",
        "",
        "`scripts/generate_assistant_coverage.py`로 팀 서버의 OpenAPI 계약에서 생성합니다.",
        "",
        "| HTTP 작업 | 도구 | 위험 | 사람 승인 | 역할 | 프로젝트 작업 권한 | 직접 사용 이유 |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, method, path, _, policy in rows:
        tool = f"`{PROVIDER_NAMES.get(name, name)}`" if policy["exposed"] else "직접 사용"
        approval = "필수" if policy["approval"] else "—"
        role = {"member": "구성원", "admin": "관리자"}.get(policy["role"], policy["role"])
        lines.append(
            f"| `{method.upper()} {path}` | {tool} | {policy['risk']} | "
            f"{approval} | {role} | {policy['action'] or '—'} | {policy.get('reason', '—')} |"
        )
    lines += [
        "",
        f"전체 {len(rows)}개 중 도구 {sum(row[4]['exposed'] for row in rows)}개.",
        "프로젝트에 대한 실제 접근과 작업 권한은 제품 경로가 세션을 기준으로 확인합니다.",
        "",
    ]
    return "\n".join(lines)


def generate():
    from backend.assistant.api import install
    from backend.main import create_app

    data = Path(os.environ["VISION_AI_STUDIO_USER_DATA_DIR"])
    app = create_app(str(data / "projects"))
    install(app, app, data, "https://localhost")
    app.openapi_schema = None
    return render(app.openapi())


if __name__ == "__main__":
    raise SystemExit(main(
        output_path=ROOT / "docs/rebuild/assistant-coverage.md",
        render=generate,
        script="generate_assistant_coverage.py",
    ))
