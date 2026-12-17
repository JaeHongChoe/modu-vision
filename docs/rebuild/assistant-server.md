# 서버 도우미 연결

팀 서버 한 프로세스에서 실행합니다. 기존 팀 로그인 쿠키, 쓰기 요청의 HTTPS Origin과 CSRF 헤더를 사용합니다. 사용자별 실행 기록은 데이터 디렉터리의 assistant 폴더에 저장합니다. 관리자는 서비스 계정만 데이터와 백업을 읽을 수 있도록 운영해야 합니다.

|팀 서버 API|화면 동작|
|---|---|
|GET, PUT /api/v2/assistant/settings|관리자가 모델, 실행 단계·토큰·시간 상한, 사진 파일명 전송 여부를 읽고 변경합니다. PUT의 선택적 key는 서버에만 저장됩니다.|
|POST /api/v2/assistant/uploads?purpose=import_photos 또는 predict|기존 가져오기와 같은 multipart(files와 relativePaths) 또는 판정용 multipart(file)를 보내 handle을 받습니다. 기존 프로젝트라면 쿼리에 project를 지정합니다. 1시간 동안 한 실행에 첨부할 수 있습니다.|
|POST /api/v2/assistant/runs|JSON의 message, 선택적 project와 handles 배열을 보냅니다. 202의 id로 조회합니다. 프로젝트를 새로 만들면 events의 project 값이 갱신됩니다.|
|GET /api/v2/assistant/runs/{id}/events?after=0|state, message, project, events, cursor를 받습니다. 다음 요청의 after에 직전 cursor를 넣습니다. 한 페이지는 최대 250개이며 마지막 상태에서도 남은 페이지를 읽습니다.|
|POST /api/v2/assistant/runs/{id}/answer|question 이벤트의 requestId와 answer를 전송합니다.|
|POST /api/v2/assistant/runs/{id}/approval|approval 이벤트의 작업·대상·영향을 표시한 다음 사람의 클릭으로 requestId와 approve(참/거짓)를 보냅니다.|
|POST /api/v2/assistant/runs/{id}/cancel|도우미 실행을 중단합니다. 접수한 학습을 중단하려면 작업 취소를 별도로 요청합니다.|
|GET /api/v2/assistant/runs?project=…|로그인한 작업자의 기록을 반환합니다. project를 생략하면 전체입니다.|

도구 이력에는 operationId, 인자 필드, 사용자, 누적 토큰과 결과 요약이 있습니다. 이름표는 실행별 별칭으로 치환합니다. 사진·파일 경로는 도구 결과에서 제외합니다. 원본과 미리보기 조회 결과는 서버 내부 판정에 쓸 수 있는 핸들입니다. 모델에는 요구 사항과 선택한 도구의 요약을 전달합니다. 요청·답변에는 현장 기밀을 입력하지 마십시오. 실행 중 서버가 재시작되면 interrupted로 표시합니다. 작업 화면에서 접수 여부를 확인한 뒤 새 요청을 시작할 수 있습니다.

### 회사 API 키와 실시간 확인

서비스 환경 변수 MODU_ASSISTANT_OPENAI_API_KEY에 회사 API 키를 주입해야 외부 호출이 열립니다. 관리자가 별도 키를 저장한 경우 해당 키를 우선 사용합니다. 환경 변수 자체에는 키를 넣고, 배포 파일·쉘 이력·로그에 키를 적지 마십시오. 관리자 설정과 실행 기록은 서버 비공개 SQLite에 저장하므로 OS 디스크 및 백업 암호화 정책이 적용됩니다. 모델 허용 목록은 gpt-4.1-mini와 gpt-4.1입니다.

실제 키를 환경에 공급한 뒤 아래 명령을 실행하면 텍스트 응답 1건이 과금될 수 있습니다. 일반 시험은 모의 공급자와 HTTP 모의 응답을 사용합니다.

```sh
MODU_ASSISTANT_LIVE_SMOKE=1 "$VISION_AI_PYTHON" -m pytest backend/tests/test_team_assistant.py::test_live_provider -q
```

### 사내 설치 모델 (OpenAI 호환 주소)

`PUT /settings`의 `provider`가 `local`이면 도우미는 `local_url`(OpenAI 호환 API의 기준 주소)과 `local_model`로 Chat Completions(`POST {local_url}/chat/completions`)만 호출합니다. 선택적 `local_key`는 Bearer 키로 보내며, 회사 API 키처럼 서버 비공개 SQLite에만 저장하고 응답에는 `local_key_set`만 줍니다. `DELETE /settings/key?provider=local`로 지웁니다. 선택적 `local_ca`(PEM)는 https 연결의 검증에 시스템 인증 기관과 함께 씁니다. 검증은 끌 수 없습니다.

- 주소 제한: 저장할 때와 요청마다 이름을 조회해 모든 IP 주소가 허용 네트워크 안에 있어야 합니다. 요청은 확인한 IP로 보내고 Host 헤더와 TLS 서버 이름은 원래 이름을 씁니다. 리디렉션은 따르지 않고, 프록시 환경 변수는 읽지 않습니다. 허용 네트워크는 기본으로 사설 주소와 루프백이며 `MODU_ASSISTANT_LOCAL_NETWORKS`(쉼표로 구분한 CIDR)가 있으면 그 목록만 씁니다.
- 공급자 분리: `local`인 동안 실행은 회사 API 키(`MODU_ASSISTANT_OPENAI_API_KEY` 포함)와 개인 구독을 쓰지 않으며, 개인 구독 연결(`POST /subscription/login`)은 409입니다. `GET /status`는 `provider:"local"`, `model`, `toolCalling`을 줍니다.
- 도구 호출: `POST /settings/test`는 도구 없는 요청, 도구 하나를 준 요청, `GET {local_url}/models`를 차례로 보내 `{provider,model,answer,tokens,toolCalling,models}`를 돌려주고, 도구 호출 결과를 설정의 `local_tools`에 기록합니다(주소·모델·인증서·키를 바꾸면 지웁니다). `local_tools`가 거짓이면 실행은 도구 없이 설명만 하며 마지막 `final` 사건에 `toolless:true`가 붙습니다. 시험 전(null)에 서버가 도구 목록을 거절하면(도구를 언급한 400·404·422·500, 501) 그 실행만 같은 방식으로 이어 갑니다. 모델이 도구 호출을 문장으로 흉내 내면 실행을 멈춥니다.
- 실패 코드: 연결 시험의 502와 설정 저장의 422는 `{code,message}`이고, 실행의 `error` 사건은 `reason`에 같은 코드를 담습니다. `assistant_local_address`(허용 네트워크 밖), `assistant_local_url`, `assistant_local_unresolved`, `assistant_local_networks`, `assistant_local_ca`, `assistant_local_unreachable`, `assistant_local_tls`, `assistant_local_timeout`, `assistant_local_auth`, `assistant_local_not_found`, `assistant_local_model`, `assistant_local_redirect`, `assistant_local_status`, `assistant_local_format`, `assistant_local_tool_format`.
- 응답의 `<think>…</think>` 부분은 답변에서 뺍니다. 사용량을 주지 않는 서버는 요청·응답 크기로 토큰 수를 보수적으로 셉니다.

시험은 개발 기계의 루프백에 띄우는 OpenAI 호환 시험 서버(`backend/tests/openai_compatible_stub.py`)를 씁니다. 외부 주소나 실제 키는 쓰지 않습니다.

```sh
"$VISION_AI_PYTHON" -m pytest backend/tests/test_assistant_local_provider.py -q
```

### 화면에서 바로 사용할 상태·사용량·첨부

아래 경로는 모두 `/api/v2/assistant` 아래에 있습니다.

| 호출 또는 사건 | 화면 동작 |
|---|---|
| `GET /status` | 로그인한 구성원에게 `configured,provider,model`을 반환합니다. 사내 설치 모델이면 `local`(그리고 `toolCalling`), 개인 연결이 활성화되어 있으면 `subscription`, 회사 키가 있으면 `openai`, 모두 없으면 null입니다. 요청 실행 전에 연결 상태를 표시할 수 있습니다. |
| `POST /settings/test` | 관리자의 회사 API 키·모델로 도구 없는 요청을 한 번 보냅니다. 출력 한도는 16토큰입니다. `{provider,model,answer,tokens}`의 answer는 공급자가 실제로 보낸 문장입니다. 사용 가능한 키가 없으면 503, 공급자 호출이 실패하면 502입니다. 시험용 실행 기록을 만들 필요가 없습니다. |
| `GET /usage` | `byUser,byProject,items`에 사용자별·프로젝트별·두 항목의 조합별 실행 수와 공급자가 보고한 누적 토큰을 반환합니다. 관리자는 전체, 구성원은 자신의 실행만 봅니다. 프로젝트를 지정하지 않은 실행의 project는 null입니다. 과거 실행 페이지를 반복 조회하지 않아도 됩니다. 비용 추정이나 연결 시험 토큰은 이 실행 집계에 포함되지 않습니다. |
| `files` 사건 | 실행이 `state:"files"`에서 대기합니다. 사건의 `requestId,purpose`와 현재 프로젝트를 사용해 파일을 기존 uploads 경로에 올립니다. `POST /runs/{id}/files`에 `{requestId,handles}`를 보내면 실행이 이어집니다. 만료·다른 목적·다른 계정·다른 로그인 세션·다른 프로젝트·이미 사용한 핸들은 거절합니다. 여러 핸들 중 하나가 잘못되어도 나머지를 소비하지 않습니다. |
| `progress` 사건 | 같은 작업의 `progressId`를 키로 한 줄만 갱신합니다. 변경은 더 큰 feed cursor로 전달하고 서버에는 최신 진행 사건 하나를 보관합니다. |
| `result.displayNames` | 사건의 `displayNames`는 label 별칭·사진 ID를 화면에서 표시할 실제 이름에 연결합니다. 도구 결과와 별도로 로그인한 사용자의 실행 이력에 저장합니다. 공급자의 도구 결과·다음 턴 기록에는 이 사전이나 사진 파일명을 넣지 않습니다. |

도우미가 파일을 요청하면 기존 실행 안에서 첨부할 수 있습니다. 사용자가 새 실행을 만들거나 모델이 사진을 요청할 가능성을 문장에서 미리 추측할 필요가 없습니다.
