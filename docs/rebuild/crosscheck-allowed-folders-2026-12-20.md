# 허용 경로와 설치 마무리 독립 검토 · 2026-12-20

**판정은 배포 보류입니다.** 팀 서버에서 관리자로 로그인하지 않은 스크립트가 허용 경로를 추가하고 해제했습니다. 현재 허용 목록 밖에 있는 이전 등록 폴더의 사진도 가져오기 미리보기에 나타났습니다. 해제 전 백업을 복원하자 같은 경로를 다시 사용할 수 있었습니다. 실행 중인 폴더 검사에서는 입력을 받기 직전에 등록과 허용을 차례로 해제하면 검사 자체가 실패했습니다.

검토 대상은 `464a635ec..19c4ffd3a`입니다. 아래는 해당 시점의 동작입니다. 이전 버전에서 이어진 동작도 이번 인수 조건에 영향을 주면 포함했습니다. 제품 소스는 변경하지 않았습니다. 인용문은 의뢰서 원문입니다. 허용 범위 밖의 접근, 권한 확대, 관리자 이외의 변경은 Major로 분류했습니다. 그 밖의 항목은 Minor입니다. 같은 원인의 서로 다른 실행 상태도 구분했습니다.

## 허용 범위와 변경 권한

아래에서 `폴더`는 `backend/api/v2/inspection_folders.py`입니다. 각 번호는 `backend/tests/test_crosscheck_allowed_folders_2026_12_20.py`의 `@known` 사유와 같습니다. 이 표시는 확인된 불일치에만 `strict=True, raises=Gap`을 적용합니다. 준비 실패나 예상 밖의 응답은 일반 실패로 남습니다.

| 번호·등급 | 적용 규칙 | 관찰 결과와 근거 |
|---|---|---|
| A1 Major | “Only the administrator role may change folders, and adding one needs re-authentication.” | 팀 서버에서 프로세스 API 키만 제시한 요청이 추가 201, 해제 204를 받았습니다. 사용자와 비밀번호 확인이 모두 빠집니다. `backend/team_server.py:193–196,221–255`에서 스크립트에는 사용자 정보를 붙이지 않습니다. `backend/api/v2/access.py:82,464`는 사용자가 없으면 관리자로 처리하고 폴더 238–243행은 재확인을 생략합니다. 개인용 설치와 별개로 계정이 있는 팀 설치에서 재현했습니다. |
| F1 Major | “a path that is not inside a registered folder is refused” | 설치 설정의 고정 경로가 없으면 이전 등록의 예외가 계속 적용됩니다. 화면에서 출력만 허용했는데 형제 입력의 사진 1장이 미리보기에 포함됐습니다. 폴더 90–105, 276–290, 333–343행과 `backend/api/v2/label_exchange.py:912–918`에서 확인했습니다. |
| F2 Major | “Adding a folder that contains the data folder, a system location, another project's folder or a parent of a fixed folder is refused.” | 프로젝트에서 미리보기에 사용한 이전 등록 경로의 상위 폴더를 추가하고 형제 폴더까지 새로 등록할 수 있었습니다. 폴더 219–230행은 허용 경로만 비교합니다. 286–289행에서 옮긴 등록은 비교 대상에 없습니다. |
| F4 Major | “Overlapping entries never leave wider access than intended, whatever the order of adds and removes.” | 상위 경로를 화면에서 허용하고 다음 기동 때 하위만 고정해도 형제 폴더 등록이 201입니다. 폴더 85–97행이 두 목록을 합치며 219–230행의 겹침 검사는 화면에서 추가할 때만 적용됩니다. 좁은 고정 경로를 우선한다는 의뢰 조건으로 판정했습니다. |
| F5 Major | “it is not inside the product's own data folder or a system location” | 임시 데이터 폴더를 고정 경로로 주자 그 안의 프로젝트 저장소가 입력으로 등록됐습니다. 폴더 85–87, 398–404행은 화면 추가 시점의 보호 위치 검사인 186–195, 209–215행을 거치지 않습니다. |
| B1 Major | “a restored backup cannot re-add a folder the administrator removed.” | 허용 직후 백업하고 해제한 뒤 빈 대상에 이전 백업을 복원했습니다. 기존 경로가 목록에 다시 나타났고 입력과 출력 등록도 성공했습니다. `backend/team_restore.py:364–372,1196–1205,1234`에서 복원한 등록부와 백업 이후 해제 이력을 대조하지 않습니다. 해제 이력을 독립적으로 유지할지 복원 후 다시 승인받을지 결정이 필요합니다. |
| A2 Major | “check a member, a manager, an API key, a line key, the assistant, an expired session, a stale screen and a replayed request” | 같은 유효 세션과 올바른 비밀번호가 담긴 추가 요청은 중복일 때 409였지만 해제 직후 재전송하면 201로 다시 허용됩니다. 폴더 467–476행은 목록 변경이나 요청 재사용을 검사하지 않습니다. 유효한 관리자의 재전송과 명시적인 재허용을 구별해야 한다는 기준입니다. 만료된 세션으로 성공한 사례는 없습니다. |
| A3 Minor | “Every change is audited with who and when, including refused ones.” | 중복 추가, 이미 해제된 항목 삭제, 구성원의 해제, 비밀번호 누락에서 등록부 감사 행이 늘지 않았습니다. 폴더 266–274, 294–301, 467–499행은 성공 시에만 경로 변경을 기록합니다. 성공 행의 사용자와 시각은 확인했습니다. 일반 로그인 기록은 폴더 변경 거부 이력으로 세지 않았습니다. |
| F3 Minor | “There is one shared registry and approved-root check, the one import already goes through, and no second check.” | 도우미의 이름표 가져오기 미리보기는 화면에서 허용하고 등록한 정상 입력을 409로 거부했습니다. `backend/assistant/runtime.py:1382–1386`과 `backend/assistant/label_preview.py:33–44`에서 등록부를 연 다음 이전 설정 파일과 다시 비교합니다. |

## 사용 중인 폴더와 동시 요청

| 번호·등급 | 적용 규칙 | 관찰 결과와 근거 |
|---|---|---|
| R1 Minor | “Removing a folder used by a running watch, a project, an import in progress or a scheduled inspection is refused, with the list of what uses it.” | 실제 작업 대장에 접수된 폴더 검사의 실행만 보류했습니다. 처음 해제하면 409와 프로젝트가 나옵니다. 등록을 먼저 지우면 아직 접수 상태인데도 허용 해제가 204입니다. 폴더 311–318, 432–439, 450–464, 485–497행은 실시간 검사만 등록 삭제를 막고, 남은 등록 이름으로 사용처를 찾습니다. |
| R2 Minor | “Removing a folder used by a running watch, a project, an import in progress or a scheduled inspection is refused, with the list of what uses it.” | 이름표 가져오기가 입력을 연 시점에서 대기시켰습니다. 등록이 남아 있으면 409지만 가져오는 프로젝트가 빠집니다. 등록을 지운 뒤에는 204가 되고 이미 열린 입력의 미리보기는 완료됩니다. `backend/api/v2/label_exchange.py:966–976`과 폴더 333–343, 450–464행에서 가져오기 작업을 추적하지 않습니다. |
| R3 Minor | “A running inspection is not interrupted.” | 실제 작업이 실행 상태로 바뀐 뒤 입력을 다시 열기 직전에 등록과 허용을 해제했습니다. 검사 결과는 실패, 처리 수는 0장이었습니다. `backend/api/v2/inspection.py:587–595,1203–1209,856–874`와 폴더 311–318행에서 확인했습니다. 실시간 검사와 달리 일반 폴더 검사에 영향을 줍니다. |

등록 추가와 허용 해제 자체는 폴더 261–266, 398–411, 480–499행의 같은 쓰기 트랜잭션으로 직렬화됩니다. 두 요청을 동시에 출발시켜 등록 성공과 해제 거부 또는 해제 성공과 등록 거부 중 한 조합만 허용했습니다. 실시간 검사 시작도 `backend/api/v2/inspection.py:1242–1261`에서 작업 등록까지 잠금을 유지합니다. 기존 실시간 검사 시험은 다른 경로를 추가·해제하는 동안 사진 2장을 처리했고 사용 중인 경로를 해제하면 프로젝트와 등록 이름을 받았습니다. 일반 검사 및 가져오기는 위와 같이 등록을 해제하는 단계에서 보호가 끊깁니다. 별도 달력 예약 기능은 확인하지 못해 R1은 실행 전 접수 상태로 한정했습니다.

## 경로를 읽는 곳과 운영체제별 확인

- Linux에서 일반 등록은 폴더 78–82, 100–140, 177–184, 209–230, 333–347행을 거칩니다. 상대 경로와 상위 이동은 거부하며 현재 폴더 표기는 정리합니다. 추가할 때 링크의 실제 목적지를 저장합니다. 사용할 때 경로 구성 요소를 하나씩 열며 링크로 바뀌면 거부합니다. 기존 별칭의 새 목적지를 따라가지 않습니다. 읽기 권한이 없는 경우와 누락된 경로, 보호 위치의 부모·자식, 고정 경로의 부모, 형제 두 곳을 차례로 해제하기 전의 상위 경로 추가를 확인했습니다. 대소문자와 한글 NFC·NFD가 다른 별도 디렉터리는 동일하게 취급하지 않았습니다.
- `test_reader_boundaries`는 정상 검사 후 허용 경로를 다른 곳으로 바꾸거나 원래 디렉터리를 링크로 교체합니다. 두 경우에 이름표 가져오기, 폴더 검사, 실시간 검사, 판정별 복사가 422였습니다. 도우미의 검사·실시간 검사·복사 미리보기도 거부했습니다. 근거는 `backend/api/v2/label_exchange.py:916`, `backend/api/v2/inspection.py:389–395,414–416,1040–1042,1205–1209,1244–1259,2467–2469`, `backend/assistant/operation_preview.py:78–117`입니다. 사본 보관 정리는 `backend/api/v2/inspection_retention.py:98–105`에서 같은 검사 함수를 호출합니다. 보관 주기 실행은 코드만 확인했습니다.
- 썸네일과 결과 CSV는 원본 공유 폴더에 다시 접근하지 않습니다. `backend/api/v2/inspection.py:1981–2005,2325–2347`에서 프로젝트에 받은 이미지와 검사 기록을 사용합니다. 입력 경로 변경 후에도 기존 결과에서 JPEG와 CSV를 받았습니다. 도우미의 추가·해제 명령은 `backend/assistant/route_policy.py:35–36`과 실제 명령 실행 양쪽에서 차단됐습니다.
- 팀 설치에서 구성원과 프로젝트 담당자는 403, 라인 키와 만료 세션은 401이었습니다. 관리자 세션도 비밀번호를 생략하거나 틀리면 거부됐습니다. 재등록 후 이전 항목 번호로 해제하면 404이며 새 항목이 남았습니다. 화면의 고정 표시와 비밀번호 입력은 `web/src/screens/admin/AllowedFolders.tsx:124–140,154–170,183–202,230–245`에서 읽었습니다. 브라우저는 실행하지 않았습니다.

### W1 Minor · Windows 경로를 사용할 수 없습니다

> “Deployment is Windows-based as well as Linux, so path rules must hold on both.”

**아래 Windows 항목은 코드 검토이며 Windows에서 실행하지 않았습니다.** Linux에서 `PureWindowsPath`로 교체한 구문 검사만 실행했습니다. 폴더 78–82행은 경로 기준점이 슬래시 하나여야 하고 109–127행은 POSIX 디렉터리 핸들과 상대 열기를 전제로 합니다. 157–162행은 Linux 시스템 위치만 열거합니다.

| 형식 | 검토 결과 |
|---|---|
| 드라이브 상대 경로 | 절대 경로 조건에서 거부됩니다. 정상 드라이브 절대 경로까지 기준점 검사에서 거부됩니다. |
| UNC | 공유 경로의 기준점도 허용되지 않습니다. 정상 공유를 사용할 수 없습니다. |
| 8.3 짧은 이름 | 드라이브 절대 경로 단계에서 거부됩니다. 긴 이름과 같은 파일인지 비교하는 별도 처리까지 도달하지 않습니다. |
| `:stream` | Windows 스트림을 구별하는 검사가 없습니다. 드라이브 경로 전체가 먼저 거부됩니다. |
| 끝의 점·공백 | 폴더 148–153행에서 전체 문자열 끝 공백을 거부합니다. 각 구성 요소의 끝점·공백에 대한 Windows 처리 규칙은 없습니다. |
| 대소문자·유니코드·정션 | Windows 볼륨의 실제 동일성이나 재분석 지점 처리를 확인할 수 없습니다. Linux의 결과를 적용하지 않았습니다. |

설치 스크립트도 Bash, Linux 소켓 목록과 사용자 서비스 관리자에 의존합니다. `deploy/check-other-installation:24–49`, `deploy/install-service:67–70,119–125` 및 `docs/deploy.md:3` 기준으로 Windows 기본 환경의 설치·서비스 등록·충돌 검출을 보장할 수 없습니다.

## 설치 마무리

임시 복제본에서 배포 스크립트와 OpenSSL을 실행했습니다. 패키지 도구, 서버 초기화 명령과 서비스 관리자는 대역을 사용했습니다. 실제 다운로드, 운영 서비스 등록이나 기동, 인증서 신뢰 저장소 변경은 하지 않았습니다.

| 번호·등급 | 적용 규칙 | 관찰 결과와 근거 |
|---|---|---|
| I1 Minor | “Before downloading, it says what will be fetched and roughly how large and how long.” | 최초 설치는 안내가 먼저 나옵니다. 재설치 때 문자 읽기 추가 학습을 새로 선택하면 크기·시간 안내 없이 패키지 설치 명령이 시작됩니다. `deploy/install:24–25,45,60–72,93–94`에서 기존 실행 파일 유무만 확인합니다. 실제 전송량은 측정하지 않았습니다. |
| I2 Minor | “Paths with spaces and Korean names.” | 한글과 공백이 포함된 데이터 경로에서 설치와 인증서 생성은 성공하지만 사용자 서비스 등록은 종료 코드 2로 거부됩니다. 한글만 있는 경로는 성공합니다. `deploy/install-service:45–65`에서 인증서 처리 뒤 공백을 검사합니다. |
| I3 Minor | “It gives a clear message when another instance is installed or running on the same machine” | 현재 설치 폴더 아래 별도 설치의 서비스가 등록돼 있으면 교체 옵션 없이 서비스 파일이 덮어써집니다. `deploy/check-other-installation:28–34`에서 작업 디렉터리 전체를 비교하지 않고 파일 안의 경로 일부로 판단합니다. `deploy/install-service:103–113`에서 파일을 바꿉니다. |
| I4 Minor | “Detection of another installation or a running instance, and the advice it gives.” | 기존 서비스가 실행 중이라고 응답하도록 한 뒤 별도의 임시 수신기가 사용하는 다른 포트로 재등록했습니다. 충돌 안내 없이 성공했습니다. `deploy/check-other-installation:35–39,101–109`에서 현재 서비스가 활성 상태이면 요청한 포트의 점유자를 구분하지 않습니다. |
| I5 Minor | “its names (localhost, host name, IP)” | 포트 표기가 없는 대괄호 IPv6 접속 주소로 발급은 성공했지만 인증서의 대체 이름에 요청한 주소가 없었습니다. `deploy/install-service:45–51`이 끝의 콜론부터 잘라 IPv6 주소 일부를 제거합니다. |
| I6 Minor | “Folders given at start by configuration stay, and are shown as fixed.” | 설치 셸의 고정 경로는 생성한 서비스 쓰기 허용 목록에만 들어갑니다. 서비스 환경 파일과 실행 명령에는 고정 경로 설정이 없습니다. 별도 환경 주입이 없으면 서버가 고정 경로를 받지 못합니다. `deploy/install-service:71–83,91–107`, `deploy/modu-team.service:7–9`, 폴더 85–87행을 확인했습니다. |
| I7 Minor | “Re-running the installer over an existing installation.” | 데이터 경로를 바꿔 재등록하면 새 인증서와 쓰기 허용 위치를 쓰면서 서비스 환경은 이전 데이터를 가리킵니다. `deploy/install-service:71–94,103–107`은 기존 환경 파일을 유지하며 `deploy/run:6–7,64`는 그 파일에서 받은 위치로 실행합니다. 생성 파일까지 대조했습니다. |

- `deploy/self-signed-cert:24–26,37–47,49–59`의 기본 저장 위치는 데이터 폴더 아래 `tls/server.key`와 `tls/server.crt`입니다. 폴더 0700, 개인 키 0600, 인증서 0644, 기본 유효 기간 365일을 확인했습니다. 기본 인증서에는 호스트 이름과 localhost, IPv4 루프백이 포함됩니다. IP를 직접 지정한 시험도 통과했습니다. 모든 네트워크 인터페이스 주소를 자동으로 넣지는 않습니다.
- 경고에는 인증 기관의 보증이 없다는 점, 브라우저 경고와 지문 대조, 시험·시연 용도, 발급받은 두 파일로 교체하고 키 권한을 설정한 뒤 서비스를 다시 시작하는 방법이 들어 있습니다. 기존 인증서와 키는 재설치 후에도 파일 번호와 수정 시각이 유지됐습니다. 지정한 두 파일이 서비스 명령에 반영됐고 자체 서명과 동시 지정은 거부됐습니다. `deploy/install:97–110`과 `deploy/install-service:33–61`을 확인했습니다.
- 첫 설치는 CPU 기본 4.4 GiB, 선택 기능을 포함한 GPU 사례 20.3 GiB의 **설치 후 크기**와 압축 비율 및 회선 기준 예상 시간을 패키지 명령 전에 표시합니다. 같은 데이터 경로의 실행 표식은 설치를 중단시키며 다른 경로의 실행 표식은 데이터 폴더, 포트, 접속 주소와 서비스 계정 변경을 안내합니다. 별도 경로의 기존 서비스는 명시적 교체 전까지 유지됐고, 일반적인 루프백 포트 충돌은 등록과 실행 모두 중단했습니다. `deploy/install:29–67`, `deploy/check-other-installation:41–109`, `deploy/run:8–20`에 근거합니다. 실행하지 않고 서비스도 등록하지 않은 다른 설치를 기기 전체에서 검색하는 동작은 없습니다.

## 기존 테스트가 놓치는 조건

아래는 기존 테스트가 해당 규칙이 빠진 검토 대상에서 실제로 통과한 이유입니다. 별도 제품 코드 변이는 하지 않았습니다.

| 기존 테스트 | 검사 범위가 끝나는 곳 |
|---|---|
| `test_only_an_administrator_who_enters_the_password_again_adds_a_folder` | 쿠키 로그인과 성공 감사 행을 봅니다. 스크립트 변경 차단과 거부 감사가 빠져도 통과합니다. |
| `test_overlap_cannot_widen_a_narrower_permission` | 고정 경로를 먼저 설정합니다. 이전 등록만 있거나 다음 기동 때 범위를 좁힌 경우를 다루지 않습니다. |
| `test_removing_a_folder_in_use_is_refused_with_what_uses_it` | 실시간 검사 대역과 등록 자체만 사용합니다. 접수된 일반 검사나 가져오기의 사용 목록이 빠져도 통과합니다. |
| `test_the_assistant_cannot_add_or_remove_an_allowed_folder` | 변경 명령 차단을 봅니다. 정상 등록을 도우미가 읽지 못해도 통과합니다. |
| `test_a_repeated_installation_does_not_announce_again` | 똑같은 재설치에서 안내가 없어야 한다고 명시합니다. 새 옵션을 추가할 때도 예고가 빠지는 문제는 검출하지 못합니다. |
| `test_the_service_installer_creates_the_certificate_for_the_origin_name` | 포트를 포함한 DNS 이름만 검증합니다. 포트 없는 IPv6의 대체 이름이 달라도 통과합니다. |
| `test_a_service_of_another_checkout_is_not_overwritten_without_replace`, `test_a_taken_port_is_refused_with_what_to_change` | 서로 떨어진 설치 경로와 기존 서비스가 비활성인 상태만 다룹니다. 하위 설치와 재등록 시 다른 포트의 점유를 구별하지 않습니다. |

## 개발 서버 실행 기록

테스트 커밋 `82c7c6c5c4c3a6120652239eefd172802352495d`에서 CPU로 세 파일을 차례로 실행했습니다. 결과는 **Major 7항목, Minor 13항목**입니다. 매개변수가 다른 경우를 포함해 불일치 25건이 예상 실패로 확인됐습니다. 이 중 W1은 Linux에서 수행한 경로 파서 단위 검사입니다.

| `backend/tests/` 아래 파일 | 통과 | 엄격한 예상 실패 | 건너뜀 | 일반 실패 | 예상 밖 통과 |
|---|---:|---:|---:|---:|---:|
| `test_crosscheck_allowed_folders_2026_12_20.py` | 11 | 25 | 0 | 0 | 0 |
| `test_allowed_folders.py` | 26 | 0 | 0 | 0 | 0 |
| `test_installer_first_day.py` | 12 | 0 | 0 | 0 | 0 |
| 합계 | 49 | 25 | 0 | 0 | 0 |

초기 설치 시험에서 `backend/tests/test_crosscheck_allowed_folders_2026_12_20.py::TestInstall::test_origin_without_explicit_port`가 일반 실패했습니다. 발급 실패만 예상했으나 실제로는 발급된 인증서에 요청한 주소가 누락됐습니다. 이 경우도 I5로 구별하도록 테스트를 수정해 위 커밋에서 다시 실행했습니다.

전체 백엔드 묶음과 브라우저, Windows 실기, 실제 패키지 설치 및 서비스 기동은 실행하지 않았습니다. 임시 폴더에 만든 등록부·계정·프로젝트와 합성 이미지로 검사했습니다. 실행한 pytest, 배포 스크립트, 패키지 대역, OpenSSL 및 임시 수신기는 종료됐습니다. 개발 서버 작업 폴더와 임시 폴더를 작업 디렉터리로 사용하는 잔여 프로세스는 0개였습니다. `mvr --drop`으로 이 검토용 서버 복제본과 임시 폴더를 제거했습니다.
