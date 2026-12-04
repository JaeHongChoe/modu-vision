# 팀 서버에서 개인 ChatGPT 구독을 연결할 수 있는가

**권고는 다중 사용자 제품에 지금 구현하지 않는 것입니다.** 사용자 PC에서 서버의 Codex 로그인을 완료하는 경로는 있습니다. 다만 고객사 LAN에 설치한 웹 제품이 개인별 구독으로 추론을 제공할 때의 지원 범위와 계약 조건은 확인되지 않았습니다. 회사 API 키 경로를 출시하고, 이 배포 형태를 명시해 OpenAI에 문의하는 편이 타당합니다.

## 개발 서버 실측

Ubuntu 개발 서버의 전역 npm 패키지는 0.130.0입니다. 개발용 Node 24.23.0으로 실행해도 전역 설치에는 플랫폼 패키지가 빠져 `Missing optional dependency @openai/codex-linux-x64`로 종료됐습니다. 작업 전용 임시 디렉터리에 동일 버전을 설치한 뒤 HOME과 CODEX_HOME을 임시 위치로 지정하고 API 키 환경 변수를 해제했습니다. 이때 버전 출력은 `codex-cli 0.130.0`, `login --help`에는 `--device-auth`, `exec --help`에는 비대화형 실행과 세션 재개가 표시됐습니다. 로그인 시작, 기존 자격 증명 열람, 모델 호출, 사용량 차감은 실험 범위에서 제외했습니다.

같은 바이너리에서 `codex app-server generate-json-schema`를 실행했습니다. 생성된 v2 로그인 요청에 `chatgptDeviceCode`가 있고 응답은 `loginId`, `userCode`, `verificationUrl`을 요구합니다. 브라우저 패널은 터미널 출력을 해석할 필요 없이 해당 사용자에게 링크와 코드를 표시할 수 있습니다. 같은 스키마의 외부 액세스 토큰 주입 방식(`chatgptAuthTokens`)에는 “FOR OPENAI INTERNAL USE ONLY” 표시가 있습니다. 별도의 임시 설정에서 `codex mcp add`와 `mcp get --json`으로 stdio 서버가 등록되고 다시 읽히는 것도 확인했습니다. 등록 시험의 대상은 실행하지 않는 더미 명령이었으며, 실제 MCP 도구 왕복을 검증한 결과는 아닙니다. [Codex app-server 소스와 프로토콜](https://github.com/openai/codex/tree/rust-v0.130.0/codex-rs/app-server)

## 인증과 구독 사용

공식 안내는 “prefer device code authentication (beta)”라고 설명합니다. 개인 계정 보안 설정 또는 워크스페이스 관리자가 허용하면 서버 CLI가 일회용 코드를 표시하고 사용자는 자기 PC에서 공식 링크를 열어 입력합니다. 서버 쪽 소스의 “Poll token endpoint until a code is issued or timeout occurs”처럼 CLI가 결과를 기다립니다. 사용자 PC의 루프백으로 서버 토큰을 돌려보낼 필요가 없습니다. 이 방식으로 로그인하는 클라이언트는 Codex입니다. 제품 자체의 OAuth 등록에는 별도의 클라이언트·호스트 식별자와 동의 절차가 있습니다. [Codex 인증](https://developers.openai.com/codex/auth/) · [CLI 구현](https://github.com/openai/codex/blob/main/codex-rs/login/src/device_code_auth.rs) · [제품 등록과 플랜 사용](https://developers.openai.com/siwc/token-sharing-open-source)

## 서버에서 도구를 연결한다면

각 사용자가 별도 OS 격리 환경과 비밀 저장소에서 Codex를 실행해야 합니다. 웹 로그인 세션이 확인된 사용자에게만 기기 코드를 잠시 표시하고, 계정 전환·만료·철회 시 해당 작업을 중지합니다. 비대화형 exec의 JSON 이벤트나 SDK의 턴 스트림을 실행 원장에 연결할 수 있습니다. MCP 어댑터는 서버가 해당 실행에 발급한 제한 권한으로 동일한 v2 작업만 요청합니다. 삭제 승인은 기존 웹 세션에서 받고, 파일 핸들과 최소 요약만 전달합니다. 셸·파일 탐색·네트워크·임의 플러그인 등 기본 코딩 도구를 통해 이 경계를 건널 수 없는지 별도 검증이 필요합니다. 읽기 전용 셸도 공용 파일을 읽을 수 있으므로 홈 경로 분리만으로 충분하지 않습니다. [비대화형 실행](https://developers.openai.com/codex/noninteractive/) · [Codex SDK](https://github.com/openai/codex/tree/main/sdk/typescript) · [MCP 설정](https://developers.openai.com/codex/mcp/)

## 배포 판단과 비용

공식 제품 안내는 “paid or remotely hosted app”에 관심 양식 제출을 요청합니다. 같은 사용자의 자체 VM으로 등록 정보를 옮기는 절차는 문서화되어 있습니다. 개인 약관도 “You may not share your account credentials”라고 명시합니다. 사용자마다 별도 계정을 쓰면 공용 계정 공유 문제는 줄지만, 상용 LAN 제품에서 Codex를 다른 용도의 추론 서비스로 제공할 권리까지 이 문구로 판단할 수는 없습니다. 적용 계약, 허용되는 용도, 조직 정책, 한도 귀속, 사용자별 철회, 장애 시 지원을 배포 전에 확인해야 합니다. [공식 배포 범위](https://developers.openai.com/siwc/token-sharing-open-source) · [자체 VM](https://developers.openai.com/siwc/token-sharing-open-source/self-hosted-vms) · [개인 약관](https://openai.com/policies/terms-of-use/)

지원이 확인될 경우 단독 운영자 검증판은 대략 1~2인주, 다중 사용자 격리·회수·사용량·업데이트 회귀시험은 추가 3~6인주로 추정합니다. 이는 구현 견적이며 실측치는 아닙니다. 실제 플랜 차감과 한도 소진, 갱신, 동시 사용은 소유자 동의가 있는 별도 실계정 시험이 필요합니다.
