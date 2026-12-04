# 개인 ChatGPT 구독 연결 실험

## 현재 구현과 운영 절차

**개인 ChatGPT 구독은 설치별로 켜는 실험 기능입니다.** 0.172.0의 MCP 도구 호출을 제품이 직접 승인·실행하며 Codex가 같은 턴에서 추가 응답을 생성할 수 있습니다. 각 제품 사용자의 ID로 선택된 전용 인증 파일만 해당 프로세스에 전달합니다. 관리자는 기능 설정과 연결된 제품 사용자 ID를 확인하고 연결을 해제할 수 있습니다. 다른 사용자의 구독으로 실행하는 API는 없습니다.

| API | 용도 |
|---|---|
| GET /api/v2/assistant/subscription | 로그인한 작업자 자신의 연결 상태와 연결된 이메일 확인 |
| POST /api/v2/assistant/subscription/login | 자기 계정 연결 시작. 응답의 공식 verificationUrl과 userCode를 해당 작업자에게 표시 |
| DELETE /api/v2/assistant/subscription | 해당 작업자의 실행·진행 중인 로그인 중단 및 로컬 인증 파일 삭제 |
| GET, PUT /api/v2/assistant/subscription/admin | 관리자만 설치 상태·연결 사용자 ID 조회, enabled 설정 |
| DELETE /api/v2/assistant/subscription/admin/{user_id} | 관리자 강제 연결 해제 |

개발 서버에서 아래 명령으로 고정 버전을 설치하고 격리를 검증합니다. 검증 실패 시 인증 표시 파일이 제거되고 활성화 요청은 503이 됩니다. 실행 파일·카탈로그·검증된 구독 모듈의 지문이 달라져도 검증을 다시 받아야 합니다.

```sh
export MV_CODEX_PROBE_INSTALL="$MV_DATA/tools/assistant-codex-0.172.0"
bash backend/tests/fixtures/codex_subscription/prepare.sh
"$VISION_AI_PYTHON" -m backend.assistant.subscription.qualification
```

관리자가 enabled를 true로 설정한 뒤 사용자가 자기 HTTPS 제품 세션에서 로그인을 시작합니다. 공식 주소에서 인증을 마치면 상태가 pending에서 connected로 바뀝니다. 15분 만료나 실패 시 새 로그인을 시작합니다. 연결을 끊으면 제품에 저장한 인증 파일이 삭제됩니다. 계정의 다른 기기나 OpenAI 전체 세션에 대한 철회는 별개입니다. 연결이 없으면 구성된 회사 키를 사용합니다. 두 연결이 모두 없으면 503과 안내 문구를 반환합니다.

**실행 제한** — 호출마다 실행 전용 MCP 자격과 웹 세션, 프로젝트 범위, 권한, 단계 수를 확인합니다. 삭제 등 기존 승인 대상은 동일한 실행 원장의 요청·대상·리비전에 맞는 사람이 승인해야 수행합니다. 단계 소진 뒤에는 추가 호출을 거절하고 프로세스를 종료합니다. 하드 시간 만료·취소·강제 연결 해제 시에도 자식 프로세스를 종료합니다. 구독 토큰은 Codex의 누적 통지를 기록하고 다음 도구 경계 또는 턴 종료 시 확인합니다. 그 전에 Codex가 스스로 요청을 더 보낼 수 있어 예산을 초과할 수 있으며, 중단된 응답의 사용량은 누락될 수 있습니다. 구독 한도 이벤트에는 제공되는 사용률·시간 창·초기화 시각 등이 표시됩니다.

**서버 밖으로 나가는 정보** — 사용자 코드·인증과 갱신에 필요한 정보는 Codex가 TLS로 auth.openai.com 및 chatgpt.com과 교환합니다. 모델에는 사용자 요청, 프로젝트 ID, 첨부 핸들과 용도, 실행 이력, 한국어 지시문, 도구 이름·설명·인자 스키마, 사용자 답변, 도구 결과 요약을 전송합니다. 요약에는 작업·모델·사진 ID, 상태, 이름표 별칭, 건수·지표·판정이 포함될 수 있으며 관리자 설정이 허용하면 파일명도 포함될 수 있습니다. Codex가 모델·클라이언트 식별자와 프로토콜 메타데이터를 추가합니다. 사진 바이트와 업로드 경로는 모델 도구에 전달되지 않습니다. 인증된 실제 TLS 본문을 열어 검증하지 않았습니다. 회사 키 경로는 동일한 제품 문맥과 도구 스키마를 Responses API에 보내며 요청 전 토큰 상한을 유지합니다.

서버 계정의 기존 홈은 마운트하지 않습니다. 네임스페이스에는 자체 PID·네트워크, 빈 작업 공간, 읽기 전용 실행 파일 및 런타임, 그 사용자의 임시 CODEX_HOME이 있습니다. 새 TLS 연결의 목적지는 두 개의 고정 호스트뿐이며 인증 헤더를 읽지 않고 바이트를 전달합니다. 실행 종료 후에는 인증 파일만 해당 사용자의 비공개 디렉터리에 남깁니다. 서비스 계정을 장악한 경우까지 사용자 간 저장소를 격리하려면 별도 OS 사용자나 컨테이너 경계가 필요합니다.

아래 내용은 종전 버전 비교와 **이전 예산 정책**을 검증했을 때의 기록입니다. 현재 실험판은 모델 요청별 사전 승인 대신 위 도구 경계를 사용합니다. 실제 구독 차감률과 지연 시간은 소유자 로그인 후에만 측정할 수 있습니다.

## 2026년 12월 1일 실계정 검증 상태

격리 시험 18개와 모의 Codex를 사용한 구독 제공자 시험 3개가 통과했습니다. 실제 제품 세션을 준비했지만 소유자가 인증을 시작하기 전에 종료했습니다. 기기 코드는 발급되지 않았고 연결 해제 응답을 확인했습니다. 실계정 학습·판정, 삭제 거부, 취소 결과와 구독 한도 변화·지연 시간은 미측정입니다. 소유자가 검증할 때는 개발 서버의 검증된 설치에서 아래 명령을 실행하면 됩니다.

```sh
CUDA_VISIBLE_DEVICES="" "$VISION_AI_PYTHON" -u -m backend.tests.fixtures.codex_subscription.live
```

## 최초 고정 버전 0.130.0

서버의 Node로 `$MV_DATA/tools/assistant-codex-0.130.0` 아래에 `@openai/codex@0.130.0`을 설치해 버전을 확인했습니다. 사용자 네임스페이스와 패키지에 포함된 bubblewrap으로 일반 사용자 권한에서 빈 루트 파일시스템을 만들었습니다. 정적 Codex 실행 파일, 해당 제품 사용자 전용 디렉터리, 임시 작업 디렉터리, 최소 장치 파일만 노출합니다. 홈 디렉터리 이름은 인증된 제품 사용자 ID의 SHA-256 값이며 권한은 0700입니다. 자식 프로세스는 호스트 환경 변수와 네트워크를 상속하지 않습니다. 시험용 셸에서 다른 사용자의 모의 인증 파일 경로와 서버 홈, `/proc`, 외부 데이터 볼륨을 볼 수 없는 것을 확인했습니다. 이 보장은 격리된 자식에 적용됩니다. 서버 서비스 계정 자체는 모든 사용자의 저장소를 관리할 수 있습니다.

실제 바이너리에서 shell_tool, unified_exec, plugins, hooks, apps, multi_agent, computer_use, browser_use, in_app_browser, image_generation을 끄고 features list 결과가 각각 false인 것을 확인했습니다. 루프백의 모의 모델 서버에서 실제 CLI가 보낸 tools 배열을 수집했습니다. gpt-5.4, 읽기 전용 샌드박스, web_search="disabled", tools.view_image=false, experimental_use_freeform_apply_patch=false 조합에서도 apply_patch, view_image, update_plan, request_user_input이 노출됐습니다. 운영 데이터에는 접근하지 않았습니다. 네임스페이스 안에는 Codex 자체 인증을 위한 /connection이 보이므로 내장 도구가 작업 디렉터리 밖을 읽을 수 없는지는 입증하지 못했습니다. 고정 버전의 view_image 구현은 원격 환경에서만 파일 샌드박스 컨텍스트를 전달합니다. 로컬 실행에서는 전달하지 않고, 이미지 디코딩 전에 대상 파일 바이트를 읽습니다. 인증 저장소를 마운트한 현재 구조는 작업 디렉터리 밖 읽기 금지 요건을 충족하지 못합니다. 실제 인증 파일을 읽거나 유출을 재현하지 않았습니다. [고정 버전 view_image 구현](https://github.com/openai/codex/blob/rust-v0.130.0/codex-rs/core/src/tools/handlers/view_image.rs#L140-L191) 운영용 네트워크 허용 목록과 MCP 연결도 아직 구현하지 않았습니다.

## 0.172.0에서 바뀐 도구 경계

2026년 12월 1일 조회 시 npm의 latest와 GitHub의 최신 정식 릴리스는 모두 0.172.0이었습니다. 개발 서버의 임시 디렉터리에 설치하고 Node 24로 실행했습니다. 아래 목록은 로컬 모의 Responses 서버가 실제 요청에서 받은 이름입니다. [정식 릴리스](https://github.com/openai/codex/releases/tag/rust-v0.172.0)

| CLI와 모델 | 설정 | 모델 요청에 들어간 도구 |
|---|---|---|
| 0.130.0, gpt-5.4 | 기존 제한 설정 | apply_patch, request_user_input, update_plan, view_image |
| 0.172.0, gpt-5.4 | 동일 설정 | create_goal, get_goal, request_user_input, update_goal, view_image |
| 0.172.0, gpt-5.4 | view_image 기능도 비활성화 | create_goal, get_goal, request_user_input, update_goal |
| 0.172.0, gpt-5.5 | 태그에 포함된 모델 카탈로그, view_image 비활성화 | apply_patch, create_goal, get_goal, request_user_input, update_goal |
| 0.172.0, gpt-5.5 | 해당 모델의 apply_patch_tool_type을 null로 지정한 시작 카탈로그 | create_goal, get_goal, request_user_input, update_goal |
| 0.172.0, gpt-5.5, app-server | 제한 카탈로그, 목표·질문 도구 비활성화, 환경 배열 비움, 전용 MCP 등록 | list_mcp_resources, list_mcp_resource_templates, read_mcp_resource, mcp__modu.check_fixture |

마지막 행은 네임스페이스에 들어 있는 함수 이름까지 검사했습니다. 모의 MCP는 제품 도구 한 개만 등록하고 리소스를 제공하지 않았습니다. 실제 제품 전체 카탈로그로 수행한 시험은 아닙니다. 모델 카탈로그에서 supports_search_tool을 끄기 전에는 전용 MCP 함수가 tool_search를 통해 지연 노출됐습니다.

0.172.0에서는 features.view_image가 핸들러 등록을 제어합니다. apply_patch 등록 여부는 선택한 모델의 메타데이터에 달려 있습니다. TypeScript SDK의 ThreadOptions와 공개 thread/start, turn/start에서 전체 내장 도구를 제한하는 허용 목록은 찾지 못했습니다. dynamicTools는 추가할 도구를 지정합니다. 실험적 environments에 빈 배열을 주면 기본 도구 환경이 연결되지 않습니다. MCP 서버별 enabled_tools와 disabled_tools는 해당 서버에만 적용됩니다. model_catalog_json은 프로세스 시작 시 적용되며 OpenAI 제공자는 명시적 카탈로그에 정적 모델 관리자를 사용합니다. [도구 등록](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/core/src/tools/spec_plan.rs) · [모델 관리자 선택](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/model-provider/src/provider.rs) · [스레드 환경과 동적 도구](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/app-server-protocol/src/protocol/v2/thread.rs) · [SDK 설정](https://github.com/openai/codex/blob/rust-v0.172.0/sdk/typescript/src/threadOptions.ts)

## 인증 저장소와 파일 접근 시험

0.172.0의 로컬 view_image는 메타데이터 조회와 읽기 모두에 파일시스템 정책을 전달합니다. 도구를 켠 상태에서 파일시스템 정책에 최소 런타임 경로와 시험용 작업 폴더 읽기를 허용하고 별도 CODEX_HOME에 deny를 설정했습니다. 2×2픽셀 이미지를 작업 폴더에 두면 실제 도구가 모의 모델에 이미지를 반환했고, 같은 이미지를 CODEX_HOME에 두면 조회·읽기 오류를 반환했습니다. 이 시험은 해당 디렉터리의 일반 파일에 대한 검증이며 실제 토큰 파일을 대상으로 하지 않았습니다. [0.172.0 로컬 이미지 핸들러](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/core/src/tools/handlers/view_image.rs) · [업스트림 파일 거부 시험](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/core/tests/suite/view_image.rs)

| 저장 방식 | 오프라인 시험 및 한계 |
|---|---|
| file | 네트워크가 없는 전용 네임스페이스 안에서 무효한 시험 문자열을 저장했습니다. auth.json이 생성됐고 새 프로세스의 login status가 저장 상태를 확인했습니다. Codex 인증 코드는 파일에 접근합니다. 제품은 도구에서 인증 디렉터리 전체를 거부해야 합니다. |
| keyring | 전용 네임스페이스에 D-Bus·Secret Service가 없어 저장이 실패했고 auth.json이 생기지 않았습니다. 호스트 사용자 공용 키링을 마운트하는 방식은 시험하지 않았습니다. auto 모드는 파일로 대체할 수 있습니다. |
| ephemeral | 같은 무효 문자열이 메모리에 저장됐고 파일은 생기지 않았습니다. 프로세스를 다시 시작하면 연결 상태가 사라졌습니다. 장기 유지·재시작 후 재연결에는 별도 설계가 필요합니다. |
| 부모 환경·FD·별도 인증 프로세스 | 자식에 전달하지 않은 값은 자식 인증에 사용할 수 없습니다. stdin 입력은 선택한 저장 방식으로 전달됩니다. 공식 responses-api-proxy의 대상은 API 키 또는 GitHub Actions OIDC입니다. 호스트가 ChatGPT 토큰을 주입하는 chatgptAuthTokens는 이 태그에서도 내부 전용입니다. 독립적인 구독 요청 브로커나 Landlock 전용 구성은 검증하지 않았습니다. |

0.172.0은 인증 명령에서 /proc/self/exe를 사용했습니다. 최신 시험 네임스페이스에는 자체 PID 공간의 /proc, 읽기 전용 런타임, 해당 사용자용 홈과 작업 폴더가 있습니다. 호스트 네트워크는 격리하고 모의 응답 서버로 향하는 로컬 소켓만 연결했습니다. 별도 OS 계정·컨테이너를 사용하면 서비스 계정이나 다른 구성요소가 침해됐을 때에도 사용자 간 경계를 강화할 수 있습니다. 제품 운영 서버의 외부 통신 허용 목록과 사용자 계정별 모델 라우팅은 미검증입니다. [인증 저장 구현](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/login/src/auth/storage.rs) · [프록시 지원 대상](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/responses-api-proxy/README.md) · [외부 토큰 모드의 제한](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/app-server-protocol/src/protocol/v2/account.rs)

파일과 셸을 차단하고 접근 가능한 리소스를 빈 작업 공간과 승인된 제품 도구로 한정하면 파일 접근 요건은 충족할 수 있습니다. 이름표나 파일명에 섞인 지시가 모델의 도구 선택에 영향을 줄 수 있으므로, 제품은 매 호출의 사용자·프로젝트·세션을 검증하고 삭제는 웹 세션의 승인을 받아야 합니다. 파일 접근 시험은 이 권한 검증의 증거가 아닙니다.

## 모델 응답과 제품 단계 사이에서 확인한 제약

모의 서버가 첫 응답에 도구 호출과 사용량 25토큰을 보내고, 다음 요청이 오면 종료하도록 했습니다. app-server 한 턴을 시작하고 실제 MCP 호출과 후속 HTTP 요청을 따로 셌습니다.

| 처리 방식 | 실제 결과 |
|---|---|
| MCP가 도구 접수 결과를 즉시 반환 | 제품 도구 1회, 모델 요청 2회. 제품의 다음 turn/start 없이 같은 턴이 계속됐습니다. |
| Codex의 내부 rollout 예산을 1토큰으로 설정 | 모델 요청 1회, 사용량 25토큰, 제품 도구 0회. 첫 응답의 도구 실행까지 막혔습니다. |
| MCP를 대기시킨 뒤 제품이 turn/interrupt 전송 | 모델 요청 1회. 사용량 25토큰이 이미 도착하면 이를 받을 수 있었습니다. |
| 같은 중단 절차에서 완료·사용량 전송을 2초 늦춤 | 모델 요청 1회, 도구 제안 1회. 턴이 종료됐지만 thread/tokenUsage/updated는 오지 않았습니다. 누락된 사용량을 0으로 기록하면 안 됩니다. |

공개 토큰 이벤트는 대기 중인 도구가 완료된 뒤 발행됩니다. 정확한 응답 완료 이벤트 rawResponse/completed는 내부 전용입니다. PreModelRequest와 PostModelRequest 훅은 관찰에 사용할 수 있지만, PreModelRequest의 거부 응답으로 다음 모델 요청을 차단할 수 없다는 시험이 업스트림에 있습니다. [이벤트 발행 순서](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/core/src/session/turn.rs) · [완료 이벤트의 지원 범위](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/app-server-protocol/src/protocol/common.rs) · [모델 요청 훅 시험](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/core/tests/suite/hooks.rs)

**모델 요청마다 사전 승인이 필요했던 이전 정책에서의 판단** — 당시 조건은 충족되지 않았습니다. 파일 도구 차단은 가능했습니다. 제품이 한 응답의 사용량을 받은 뒤 다음 모델 요청을 명시적으로 허가하는 경계가 필요합니다. 공개 app-server에 단일 응답 실행 모드 또는 다음 샘플링 요청의 기본 거부·승인 절차와 응답별 사용량 정산을 제공하면 이 시험을 다시 적용할 수 있습니다. 외부 프로세스가 사용자의 인증된 HTTPS를 복호화하는 방식은 도입하지 않았습니다.

## 재검증

서버에서 아래 명령을 실행합니다. 기존 0.130.0 설치가 필요합니다. 준비 스크립트는 임시 폴더에 0.172.0을 설치하고 공식 모델 카탈로그의 SHA-256을 확인합니다.

```sh
bash backend/tests/fixtures/codex_subscription/prepare.sh
export MV_CODEX_PROBE_INSTALL="$TMPDIR/compare" CUDA_VISIBLE_DEVICES=""
"$VISION_AI_PYTHON" -m pytest -q --basetemp="$TMPDIR/pytest" \
  backend/tests/test_assistant_codex_tools.py backend/tests/test_assistant_codex_mcp.py \
  backend/tests/test_assistant_subscription_launch.py backend/tests/test_assistant_codex_permissions.py \
  backend/tests/test_assistant_subscription_sandbox.py
```

검증 결과는 18개 통과입니다. 이 수치는 지원 경계와 실패 조건을 재현하는 실험의 결과입니다.

## 첫 실험의 예산 정책 기록

회사 키 제공자는 매 요청 전 입력 크기를 보수적으로 예약하고 남은 예산에 맞춰 max_output_tokens를 설정합니다. Codex 0.130.0의 생성된 ThreadStartParams 및 TurnStartParams, 공식 config.schema.json에 같은 출력 한도 필드가 없습니다. 이 버전의 ResponsesApiRequest 구조체도 해당 필드를 보내지 않습니다. tool_output_token_limit은 도구 결과의 크기만 제한합니다. thread/tokenUsage/updated 이벤트가 도착한 뒤 실행을 중단해도 앞선 응답에서 소비한 토큰을 회수할 수 없습니다. [고정 버전 요청 구조체](https://github.com/openai/codex/blob/rust-v0.130.0/codex-rs/codex-api/src/common.rs) · [설정 스키마](https://github.com/openai/codex/blob/rust-v0.130.0/codex-rs/core/config.schema.json)

첫 실험에서는 응답 후 토큰 합산을 허용했습니다. 이전 정책은 실행 이벤트에 “토큰 한도는 응답마다 확인하므로 최대 한 응답만큼 초과할 수 있습니다”를 표시하고, 한도 초과 시 다음 모델 요청을 막아야 합니다. 각 모델 응답마다 Codex가 반환한 사용량과 한도 스냅샷을 기록하고, 요청 전에 단계와 남은 시간을 확인하며 시간 만료 시 진행 중인 프로세스를 종료해야 합니다. 회사 키의 선제 한도는 그대로 적용됩니다.

이번 검증에서 외부 모델에 전송한 작업 텍스트와 사진은 없으며, 구독 사용량과 실행 지연은 측정하지 않았습니다. 기존 회사 키 경로는 model, store, parallel_tool_calls, instructions, input(message, project, handles, history), tools, max_output_tokens를 전송합니다. 응답 토큰과 계정의 한도 사용률은 서로 다른 값입니다. 실계정으로 확인할 때에는 전후 한도 스냅샷의 시간 창과 정밀도도 기록해야 합니다.

고객 설치판 출시 전에는 개별 계정으로 서버 측 Codex를 실행하는 방식에 대해 OpenAI의 계약상 허용 범위, 조직 정책, 사용량 귀속과 철회·지원 절차를 확인해야 합니다. 기기 코드 만료, 한도 도달, 버전 변경 시의 프로토콜 회귀도 별도 검증 대상입니다.
