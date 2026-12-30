# Windows 라인 PC 브랜치 독립 검토 (2026-12-18)

이 문서는 라인 PC 쪽(게이트웨이, 수집기, 점검 명령, SDK)을 Windows 10/11에서 실행하게 만든 브랜치를, 그 코드를 쓰지 않은 검토자가 확인한 결과다. 작성자의 보고([Windows 라인 PC 이식 점검표](line-windows.md))는 믿지 않고 병합 기준과의 차이를 직접 읽고 실행했다. 판단 기준은 제품 규칙 하나다. **불량 부품은 절대 합격하면 안 되고, 사람이 더 보는 것(재검)은 허용한다.**

작성자와 검토자 모두 Windows 기계가 없었다. 이 브랜치를 Windows에서 실행한 사람은 아직 없다. 아래 결론은 코드 읽기, Linux에서 Windows 분기를 흉내 낸 시험, 실제 Windows 휠과 FFmpeg로 확인한 사실에 근거하며, Windows에서만 드러나는 항목은 마지막 절에 실기 확인 목록으로 따로 적었다.

## 검토 대상

| 항목 | 값 |
|---|---|
| 검토한 커밋 | `ee3e52b49` (브랜치 머리, 커밋 4개) |
| 기준 | `rebuild/web-simple` (병합 기준 `8c7e74bda`) |
| 변경 규모 | 파일 37개, +1,243 / −192줄 (`integrations/`, `docs/`, `.github/workflows/`) |
| 실행 환경 | 개발 서버의 내 작업 사본(Ubuntu x86_64, CPython 3.13, CPU만). Windows 실기와 Windows CI는 쓰지 않았다. H100 서버와 팀 데모는 쓰지 않았다. |
| 재현 시험 | `integrations/tests/test_review_line_windows_2026_12_18.py` (xfail strict 12개, 대조 시험 1개). 제품 코드는 고치지 않았다. |

## 결론

**목록의 수정 후 병합 (merge after listed fixes).** 그리고 생산 투입 전에 마지막 절의 실기 확인을 마칠 것.

- **판정 경로는 바뀌지 않았다.** `gateway.py`, `collector.py`, `sources.py`, `modu_line`, `Client.cs`, `inspect.cpp`의 변경을 한 줄씩 읽었다. Linux에서 PLC에 합격이 나가는 조건, 부품 식별(발생별 토큰, 사진 해시, 결정 번호), 기한, 오류·중지·재시작 처리는 그대로다. Windows 분기에서도 바뀐 코드가 합격을 만들거나 다른 부품의 사진으로 합격을 내는 길은 찾지 못했다. 새로 생긴 오류 경로(`armed.json` 교체 실패, 사진 이동 실패)는 모두 재검으로 끝난다(W5는 그 끝맺음이 깔끔하지 않다는 것이다).
- **그러나 Windows 설치가 만드는 환경에서는 같은 PC의 일반 사용자 계정이 판정과 비밀을 건드릴 수 있다.** 서비스가 믿는 파일과 폴더(스풀, CA 파일, ffmpeg.exe, GenTL 생산자 DLL, 설정 파일)를 누가 쓸 수 있는지 아무도 확인하지 않고(W2), 비밀 파일 확인은 소유자를 보지 않는다(W1). 스풀에 쓸 수 있는 사람은 무장된 토큰 이름으로 양품 사진을 넣어 불량 부품을 합격시킬 수 있고, CA 파일을 바꿀 수 있는 사람은 추론 서버를 가장해 합격을 보낼 수 있다. Linux에서는 홈 폴더와 `/etc`·`/opt`의 기본 권한이 이것을 막아 주었지만, Windows에서는 관리자가 `C:\` 바로 아래에 만든 폴더(`C:\ffmpeg`, `C:\line\spool` 등)를 모든 인증된 사용자가 수정할 수 있다.
- **병합 전에 고칠 것:** W1, W2 (불량 합격 또는 비밀 유출 가능).
- **생산 투입 전에 고칠 것:** W5 (Windows의 공유 위반이 정상 합격을 재검과 PLC 연결 끊김으로 바꾸고, 그때 비준비 프레임을 쓰지 않음), W8 (빠른 시작에서는 서비스 중지 경로를 타지 않는데 설명서는 탄다고 적음).
- **후속으로 넘겨도 되는 것:** W3, W4, W6, W7, W9, W10, W11.
- **Linux 회귀는 찾지 못했다.** 경로, 권한 검사, 점검 명령의 항목과 문구(합격 문구 한 줄 제외), 카메라 파이프 처리 모두 같다. Linux FFmpeg 경로는 실제 FFmpeg로 다시 확인했다(§확인하고 문제없던 것).

## 발견 사항

심각도: **major** = 불량을 합격시킬 수 있거나, 비밀이 새거나, 기존 Linux 라인을 깨뜨림. **minor** = 그 밖의 것.

재현 열의 시험 이름은 모두 `integrations/tests/test_review_line_windows_2026_12_18.py` 안에 있다. `--runxfail`로 돌리면 적힌 값으로 실패한다. W8~W11은 문서·운영·의존성 결함이어서 단위 시험으로 재현하지 않았다(이유는 각 행에 적었다).

| ID | 심각도 | 위치 | 일어나는 일 | 재현 | 고칠 방향 |
|---|---|---|---|---|---|
| W1 | major | `integrations/gateway/line_platform.py:46-56` (`_ACL`), `integrations/windows/install.ps1:50-63` | 비밀 파일 확인은 DACL만 읽고 소유자를 보지 않는다. 소유자는 DACL과 무관하게 항상 권한 읽기·변경(READ_CONTROL, WRITE_DAC)을 가진다. `C:\ProgramData`는 일반 사용자도 하위 폴더와 파일을 만들 수 있으므로, 설치 전에 일반 사용자가 `C:\ProgramData\modu-line\key.env`(또는 `site.toml`, `state\spool`)를 만들어 두면 설치 프로그램은 그 파일을 그대로 두고(`Test-Path`면 건너뜀) 폴더 DACL만 바꾼다. 상속 항목이 바뀌어 확인은 통과하지만 소유자는 그 사용자로 남는다. 그 사용자는 언제든 자기에게 읽기를 주고 관리자가 넣은 라인 키·PLC 암호를 읽은 뒤 권한을 되돌릴 수 있다. 소유한 `site.toml`이면 `inference_url`을 바꿔 키를 자기 서버로 보내게 할 수 있고, 소유한 `spool` 폴더면 W2의 사진 주입이 된다. 재설치(설정 폴더가 남은 상태)에서도 같다. | `test_the_secret_file_check_also_looks_at_the_owner`: `private_file() never asks who owns the file` (조회 스크립트에 소유자가 없다). | 확인 스크립트가 소유자 SID도 출력하고 Administrators·SYSTEM·서비스 SID 외에는 거부한다. 설치 프로그램은 기존 설정 폴더 아래 모든 항목의 소유자를 Administrators로 바꾸고 명시 항목을 지운 뒤 상속을 복원하거나, 설정 폴더가 이미 있고 관리자 소유가 아니면 설치를 멈춘다. |
| W2 | major | `integrations/gateway/doctor.py:197-207, 402-418`, `integrations/collector/collector.py:431-450`, `integrations/windows/install.ps1:55-56`, `gateway/example.toml:5`, `collector/example.toml:9`, `docs/manual/line-connection.md:52` | 서비스가 믿는 파일과 폴더를 다른 계정이 쓸 수 있는지 점검 명령도 설치 프로그램도 확인하지 않는다. ① **스풀**: 쓸 수 있는 사람은 `armed.json`에서 토큰을 읽고 카메라보다 먼저 `<토큰>.jpg`로 양품 사진을 넣을 수 있다. 게이트웨이는 그 사진을 이 부품의 사진으로 검사한다(불량 합격). ② **`certificate` CA 파일**: 바꿀 수 있는 사람은 추론 서버를 가장해 합격과 맞는 사진 해시를 보낼 수 있고 라인 키를 받는다. ③ **`ffmpeg.exe`, GenTL 생산자(`.cti`, DLL)**: 서비스 계정으로 실행·적재되므로 그 계정이 읽는 `key.env`를 가져간다. ④ `site.toml`, `camera.toml`도 같다. Windows에서는 관리자가 `C:\` 바로 아래에 만든 폴더가 "Authenticated Users: 수정"을 상속하므로 `C:\ffmpeg\bin\ffmpeg.exe`, `C:\line\spool` 같은 흔한 선택이 모두 해당한다. 설치 프로그램은 예시의 `/home/LINE_USER` 경로만 바꾸고 `certificate = "/etc/modu/site-ca.pem"`, `producer = "/opt/aravis/..."`를 남긴다. Windows에서 이 값은 시스템 드라이브의 `C:\etc`, `C:\opt`를 뜻하며 이 폴더는 누구나 만들 수 있다. 설명서는 "스풀은 같은 PC의 로컬 NTFS 폴더로 지정합니다"라고만 한다. | `test_the_doctor_refuses_trust_files_and_programs_that_other_accounts_can_replace`: 점검 명령이 권한을 물은 파일은 `key.env`뿐(CA 파일과 ffmpeg.exe는 묻지 않음), 모든 항목 통과. `test_the_windows_spool_check_refuses_a_folder_other_accounts_can_write`: 누구나 쓸 수 있는 스풀에서 `pass`. `test_the_windows_configuration_written_by_the_installer_has_no_posix_root_paths[gateway/example.toml]`: `certificate = "/etc/modu/site-ca.pem"`, `[collector/example.toml]`: `producer = "/opt/aravis/lib/x86_64-linux-gnu/gentlproducer/ProducerAravis-0.10.cti"`. 대조 시험 `test_control_a_protected_windows_site_passes_every_local_check`는 같은 구성이 보호된 권한에서 통과함을 보여 준다. | Windows 점검 명령과 서비스 시작에서 스풀(쓰기), CA 파일·신뢰 폴더, ffmpeg, 생산자, 설정 파일(쓰기·교체)에 Administrators·SYSTEM·서비스 계정 외의 쓰기 권한이 있으면 실패시킨다(W1의 소유자 확인 포함). 설치 프로그램은 Windows용 예시를 쓰거나 `/etc`·`/opt` 값을 주석 처리하고, 설명서는 스풀·CA·ffmpeg를 설정 폴더 또는 Program Files 아래에 두라고 적는다. `image` 경로를 쓰는 설비의 카메라 폴더도 같은 확인을 받아야 한다. |
| W3 | minor | `integrations/gateway/doctor.py:411-416` | Windows의 스풀 확인은 점검 명령을 실행한 계정으로 임시 파일을 만든다. 설명서는 관리자 PowerShell에서 실행하라고 하므로, 서비스 계정(LocalService)이 읽기만 할 수 있는 스풀도 통과한다. 그러면 게이트웨이는 시작 단계(`frames.startup()`)에서 쓰기에 실패해 서비스가 재시작을 반복한다(합격은 나가지 않음). Linux 점검 명령은 서비스 계정으로 실행하므로 같은 문제가 없다. | `test_the_windows_spool_check_asks_whether_the_service_account_may_write`: 서비스가 읽기만 가능한 DACL에서 `pass`. | W2의 권한 조회에서 서비스 SID에 쓰기(파일 추가·삭제) 권한이 있는지도 본다. |
| W4 | minor | `integrations/gateway/windows_service.py:24`, `line_platform.py:10` | 두 서비스가 Windows 공용 계정 `NT AUTHORITY\LocalService`로 실행되고, 비밀 파일 확인이 허용하는 독자도 그 SID(S-1-5-19)다. 같은 PC에서 LocalService로 실행되는 다른 모든 서비스(Windows 기본 서비스와 제3자 서비스)도 `key.env`를 읽을 수 있다. 그중 하나가 뚫리면 라인 키와 PLC 암호가 나간다. | `test_each_line_service_runs_under_its_own_identity`: `{'NT AUTHORITY\\LOCALSERVICE'}`. | 서비스별 가상 계정(`NT SERVICE\ModuLine`, `NT SERVICE\ModuCollector`)으로 실행하고, 설정 폴더와 확인의 허용 목록을 그 서비스 SID로 바꾼다. 게이트웨이 키와 카메라 암호를 서로 다른 서비스에만 허용할 수도 있다. |
| W5 | minor | `integrations/gateway/gateway.py:187-204, 206-220, 494-503` | Windows에서는 백신이나 검색 색인기가 새 파일을 잠깐 열어 두는 동안 이름 바꾸기가 공유 위반(PermissionError, winerror 32·5)으로 실패한다. 이 브랜치는 `armed.json` 교체에만 재시도를 넣었다. ① `take()`는 자기 부품 사진의 이동이 한 번 실패하면 곧바로 오류로 끝나 정상 부품이 재검이 된다. ② `close()`는 남은 사진을 치울 때 `FileNotFoundError`만 허용하므로, 합격을 정한 직후의 `close_part`가 예외를 내고 결과가 재검으로 바뀐다. 이때 로그에는 같은 부품이 `result=1`과 `result=3`으로 두 번 남고 상태 집계(passes, rechecks)도 둘 다 오른다. 예외가 계속되면 `serve()`의 `finally`에서도 같은 `close_part`가 예외를 내 **비준비 프레임(`INITIAL`)을 쓰지 않고** PLC 연결이 끊긴다. PLC는 다시 연결될 때까지 바쁨·재검 프레임을 본다. 합격이 나가지는 않는다(시험이 확인). | `test_the_part_frame_is_taken_after_a_short_sharing_violation`: 한 번의 공유 위반에 `PermissionError`. `test_a_stray_frame_held_open_by_another_program_does_not_break_closing_a_part`: `PermissionError`. `test_the_not_ready_frame_is_written_even_when_closing_a_part_fails`: 마지막 기록이 `[1, 1, 3, 3, 0, 0, …]`(바쁨, 재검)이고 `INITIAL`이 아니다. 같은 시험의 "합격이 PLC에 가지 않았다"는 단언은 통과한다. | `take()`와 `close()`의 이동에 `publish_request`와 같은 짧은 재시도를 두고, 남은 사진 정리의 실패는 기록만 한다. `serve()`의 `finally`에서 `close_part`를 별도 `try`로 감싸 비준비 프레임 기록이 항상 실행되게 한다. 합격 결정 뒤 정리 단계의 실패가 로그의 결과를 두 번 남기지 않게 한다. |
| W6 | minor | `integrations/gateway/doctor.py:92`, `gateway.load` (`tomllib`) | BOM이 붙은 UTF-8 `key.env`는 첫 이름이 `\ufeffMODU_LINE_KEY`가 되어 점검 명령이 "MODU_LINE_KEY 값이 없습니다"라고 하고 서비스는 시작하지 않는다. BOM이 붙은 `site.toml`은 `Invalid statement (at line 1, column 1)`로 거부된다. Windows PowerShell 5.1의 `Set-Content -Encoding UTF8`과 메모장의 "UTF-8(BOM)"이 BOM을 쓴다. 설명서는 BOM 없이 저장하라고 하지만 오류 문구가 원인을 가리키지 않는다. 합격 쪽 위험은 없다. | `test_a_key_file_saved_with_a_byte_order_mark_still_names_the_key`: `{'\ufeffMODU_LINE_KEY': 'line-key-7f3a'}`. | 환경 파일과 TOML을 `utf-8-sig`로 읽거나, BOM을 발견하면 "BOM 없는 UTF-8로 다시 저장하십시오"라고 알린다. |
| W7 | minor | `integrations/gateway/line_platform.py:66` | 읽기 권한을 `FILE_READ_DATA`(1) 비트로만 판단한다. `icacls key.env /grant *S-1-5-19:(GR)`처럼 명시 항목에 일반 권한(GENERIC_READ 0x80000000, GENERIC_ALL)이 저장되면 서비스가 실제로 읽을 수 있어도 "접근 권한을 확인하십시오"로 실패한다(과잉 거부, 안전한 쪽). | `test_a_generic_read_grant_to_the_service_counts_as_read_access`: `False`. | 일반 권한을 파일 권한으로 바꾼 뒤(GENERIC_READ → FILE_GENERIC_READ 등) 판단한다. |
| W8 | minor (실기 확인 V1에 따라 major일 수 있음) | `docs/manual/line-connection.md:81`, `docs/rebuild/line-windows.md:13` | 설명서는 "PC 종료 시 서비스 관리자가 기다리는 시간은 게이트웨이 최대 10분"이라고 한다. Windows 10/11의 기본값인 빠른 시작(Fast Startup)에서는 시작 메뉴의 "시스템 종료"가 서비스가 있는 세션을 최대 절전으로 저장한다. 서비스는 중지 요청(PRESHUTDOWN, SHUTDOWN)을 받지 않고 그 상태 그대로 얼었다가 다음 부팅에 이어서 실행되는 것으로 알려져 있다. 그러면 이 브랜치가 의존하는 중지 경로(비준비 프레임, 진행 중 요청 정리)를 타지 않는다. 더 나쁜 경우는 `time.monotonic()`(Windows의 QueryPerformanceCounter)이 최대 절전 시간을 세지 않을 때다. 부품 기한이 지나지 않은 것으로 보여 종료 전에 무장된 토큰에 부팅 뒤 찍힌 다른 부품의 사진이 붙을 수 있다(서버 모드 PLC 연결처럼 재개 직후 읽기가 실패하지 않는 경로에서). 이 부분은 개발 서버에서 확인할 수 없다. | 단위 시험 없음: 운영 체제 동작이다. 실기 확인 V1. | 설치 프로그램이 빠른 시작과 최대 절전을 끄거나(`powercfg /h off`), 점검 명령이 `HiberbootEnabled`를 확인해 실패시킨다. 서비스가 전원 이벤트(SERVICE_ACCEPT_POWEREVENT)를 받아 일시 중단 직전에 진행 중인 부품을 모두 재검으로 닫게 한다. 설명서의 문장을 고친다. |
| W9 | minor | `integrations/collector/sources.py:474` | Windows에서는 표준 오류를 시각 기록 전용으로 쓰려고 FFmpeg를 `-loglevel quiet`로 실행한다. 그래서 카메라 연결 실패의 원인이 사라진다. 실제 FFmpeg 8.1로 같은 실패(닫힌 RTSP 포트)를 만들면 Linux 방식은 `ffmpeg ended: [tcp @ …] Connection to tcp://127.0.0.1:9… failed: Connection refused …`, Windows 방식은 `ffmpeg ended: `(빈 원인)이다. 수집기 상태의 `lastError`와 점검 명령의 카메라 항목도 원인을 보여 주지 못한다. 판정과 무관하다. | 단위 시험 없음: 실제 FFmpeg가 필요하다. 개발 서버에서 실행한 확인은 §실행 결과. | 시각 기록은 지금처럼 표준 오류로 받고, 오류는 `-report`(환경 변수 `FFREPORT`로 파일 지정)로 따로 받거나, 시각 기록 줄 형식과 구분되는 오류 줄을 남기도록 `-loglevel error`를 유지하고 `Stamps`가 형식이 다른 줄을 오류로 모은다. |
| W10 | minor (비밀) | `integrations/collector/collector.py:439-441`, `sources.py:660`, `docs/manual/line-connection.md:53` | RTSP·ONVIF 카메라 암호는 FFmpeg 명령행의 URL에 들어간다(이전부터 Linux도 같음). Windows에서는 "프로세스 생성 감사에 명령줄 포함" 정책(보안 이벤트 4688)이나 Sysmon이 켜진 PC에서 이 명령행이 이벤트 로그에 남고, 그런 로그는 흔히 사내 로그 수집기로 전달된다. 이 브랜치의 내부 점검표는 "RTSP 암호가 프로세스 인자에 포함되므로 PC 접근을 제한합니다"라고 적지만 사용자 설명서에는 없다. 라인 키와 PLC 암호는 명령행, 서비스 등록 정보(레지스트리), 서비스 로그, 이벤트 로그 어디에도 들어가지 않음을 확인했다. | 단위 시험 없음: 운영 체제의 감사 정책이다. 실기 확인 V12. | 설명서 카메라 절에 이 사실과 대안(카메라 전용 읽기 계정, 감사 로그 접근 제한)을 적는다. 가능하면 FFmpeg에 암호를 명령행 밖으로 넘기는 방법을 찾는다. |
| W11 | minor (의존성·CI) | `.github/workflows/line-windows.yml:39, 48`, `integrations/DEPENDENCIES.md` Windows 절 | ① 워크플로는 제품 휠은 해시로 고정하지만 `pip install --only-binary=:all: pytest`는 판과 해시가 없고 `vcpkg install curl openssl nlohmann-json`도 판이 없다(시험 도구라 제품에는 들어가지 않음). ② Windows 휠은 Linux 휠과 다른 원시 파일을 묶는다. 내려받아 확인한 결과 `numpy-2.5.5-cp313-cp313-win_amd64.whl`은 `numpy.libs/msvcp140-….dll`(Microsoft Visual C++ 런타임, Microsoft 재배포 조건)과 `libscipy_openblas64_-….dll`을, `genicam-1.6.0-cp313-cp313-win_amd64.whl`은 VC142로 빌드한 GenICam DLL 6개와 `licenses/GenICam_License.pdf`, `CLSerAll_LICENSE.txt` 등 13개 고지 파일을 담는다. DEPENDENCIES.md는 Linux 휠의 고지 파일 해시만 기록하고 Windows 쪽은 "보존하십시오"라고만 한다. | 단위 시험 없음. 휠 내용은 §실행 결과. | pytest를 해시로 고정한 시험용 잠금 파일로 설치하고 vcpkg 기준 판(`builtin-baseline`)을 고정한다. Windows 휠 5개의 묶인 DLL과 고지 파일을 Linux 절처럼 경로와 SHA-256으로 기록하고, MSVC 런타임 재배포 조건을 적는다. |

## 중지·충돌·종료·재시작: Linux(systemd)와 Windows(SCM) 비교

| 상황 | Linux (`modu-line.service`) | Windows (`windows_service.py`) | 판정 |
|---|---|---|---|
| 정상 중지 | SIGTERM → 메인 작업 취소 → `serve()`의 `finally`가 진행 중 부품을 오류 1(재검)로 닫고 `INITIAL`(`[0, 0, 3, 0, 1, …]`)을 쓴 뒤 진행 중 요청을 기다림. systemd 기본 90초 뒤 SIGKILL. | SCM 중지 → `Event` → 50 ms 안에 같은 메인 작업 취소 → 같은 `finally`. 중지 중에는 2초마다 진행 표시(대기 힌트 10초)를 보내므로 SCM이 강제로 끝내지 않는다. `uninstall.ps1`은 10분까지 기다린다. | 같음. `test_service_stop_drains_in_flight_inspection`이 실제 `serve()`로 확인한다. |
| 프로세스 충돌·강제 종료 | `finally` 없음. 클라이언트 모드에서는 PLC 메모리에 마지막으로 쓴 값이 남는다. | 같음. 추가로 venv의 `python.exe`는 기본 인터프리터를 자식으로 띄우는 실행기여서 서비스 프로세스가 두 단계다(V2). | 같음. 마지막 값이 합격이면 그것은 그 번호 부품의 정당한 결과이고, PLC가 번호와 하트비트를 확인해야 한다는 기존 계약에 의존한다. |
| 시작 실패 | `Restart=on-failure`, 2초. | 종료 코드 1067로 STOPPED 보고 + `failureflag 1` → 2초, 5초, 이후 30초마다 재시작. 키 파일 권한 실패도 같은 반복(재검 쪽). | 같음. |
| PC 종료 | systemd가 사용자 유닛에 SIGTERM. | PRESHUTDOWN 수락, 게이트웨이 10분·수집기 1분. 단 빠른 시작에서는 중지 요청이 오지 않을 수 있다(W8, V1). | Windows 확인 필요. |
| 재시작 뒤 | `startup()`이 `armed.json`을 비우고 남은 사진을 `discarded/`로 옮김. 시작 시 이미 올라 있는 트리거는 오류 2(재검). | 같음. | 같음. |
| 오류 | 링크 오류는 재검 후 1초 뒤 재연결. | 같음. 새 오류: `armed.json` 교체가 네 번 모두 공유 위반이면 예외 → 재검 → 재연결(안전). 사진 이동의 공유 위반은 W5. | 합격 쪽 변화 없음. |

## 확인하고 문제없던 것

- **판정 경로(우선순위 1).** `gateway.py`의 변경은 `run()`의 중지 신호 연결, `SpoolFrames._publish`의 `publish_request`(Linux에서는 `os.replace` 그대로), UTF-8 지정뿐이다. 합격 코드가 쓰이는 분기(`RESULT`, `decision_words`, `confirm`, 기한)는 바뀌지 않았다. `modu_line`과 `Client.cs`는 인코딩 지정뿐이고, `inspect.cpp`는 인자 검사 순서만 바뀌었으며(같은 의미) Windows 분기는 넓은 문자 인자를 UTF-8로 바꾸고 CA를 바이트로 넘긴다. CA 파일을 읽지 못하면 재검이다. 사진 해시·결정 번호 형식 검사는 그대로다.
- **GenICam 명령 읽기.** `select` 대신 읽기 스레드와 큐로 바뀐 부분은 Linux에도 적용되지만 동작(같은 묶음의 두 명령 처리, `stop`·EOF에서 종료, 명령 처리 뒤 사진 읽기)이 같다.
- **FFmpeg 파이프(우선순위 2).** 개발 서버에서 LGPL 정적 빌드 FFmpeg n8.1.4로 `FfmpegSource`를 직접 실행했다(`lavfi` 시험 영상, 10 fps). Linux 방식(별도 파일 설명자)과 Windows 방식(표준 오류)을 Linux에서 각각 실행해 둘 다 10장, 시각 0.1·0.2·0.3·0.4초…로 증가했다. RTSP·GigE 시험이 이 서버에서 건너뛰어져 이 확인으로 대신했다.
- **Linux 점검 명령.** 기본 키 경로(`~/.config/modu-line/key.env`), 0o077 권한 검사, `timedatectl`, `SO_REUSEADDR`, 포트 오류 문구, 스풀 확인이 그대로다. 합격 문구만 "키 파일이 있고 서비스 계정만 읽을 수 있습니다." → "키 파일과 접근 권한을 확인했습니다."로 바뀌었다(설명서 표 `docs/manual/line-connection.md:240`의 설명은 여전히 맞다).
- **SCM 연결.** 상수와 구조를 Windows 문서와 대조했다: `SERVICE_WIN32_OWN_PROCESS`=0x10, 수락 STOP 1 · SHUTDOWN 4 · PRESHUTDOWN 0x100, 제어 코드 1·5·15, `SERVICE_STATUS` 필드 7개의 순서, `SERVICE_CONFIG_PRESHUTDOWN_INFO`=7(DWORD 하나), `SC_MANAGER_CONNECT`=1, `SERVICE_CHANGE_CONFIG`=2, `ServiceMain`·`HandlerEx`의 호출 규약과 인자. 콜백 객체는 디스패처가 반환할 때까지 살아 있다.
- **비밀(우선순위 3).** 제품 코드는 `icacls`를 쓰지 않는다(`icacls`는 시험 도우미에서 SID 표기 `*S-1-5-…`로만 쓴다). 권한 확인은 원시 보안 설명자를 읽어 SID와 형식 이름(영문 열거값), 숫자 마스크만 출력하므로 지역화된 그룹 이름이나 콘솔 코드 페이지에 영향을 받지 않는다. 상속 항목도 포함되고, Users·Everyone·Authenticated Users·SYSTEM·거부·조건부 항목·널 DACL·연결 지점·조회 실패는 모두 거부된다. 라인 키와 PLC 암호는 서비스 명령행, 서비스 등록 정보, 서비스 로그(예외 형식 이름만 기록)에 들어가지 않는다. 남은 문제는 W1(소유자), W4(공용 계정), W10(카메라 암호의 명령행).
- **설치·제거(우선순위 4).** 경로는 PowerShell의 `-LiteralPath`와 Python `list2cmdline`으로 넘긴다. `sc.exe create`의 `binPath=` 값은 안쪽 따옴표가 `\"`로 넘어가 공백·한글 경로에서 `"C:\…\python.exe" -I -X utf8 "C:\…\windows_service.py" gateway`가 된다. `install.ps1`·`uninstall.ps1`에는 Windows PowerShell 5.1이 한글 문자열을 읽도록 BOM이 있다. 같은 서비스가 있거나 설치 폴더가 있으면 다시 설치하지 않는다. 제거는 서비스를 멈추고 등록만 해제하며 아무것도 지우지 않는다(비밀이 남는다는 사실은 설명서에 적혀 있다). 실패 시 재시작 2·5·30초, 하루 뒤 초기화, 비충돌 실패에도 적용(`failureflag 1`).
- **의존성(우선순위 6).** 개발 서버에서 `pip download --platform win_amd64 --python-version 3.13 --implementation cp --only-binary=:all: --require-hashes -r integrations/gateway/constraints-windows-py313.txt`로 17개 휠을 모두 받았고 해시가 모두 맞았다. Linux 잠금 파일과 판이 같다(기존 시험이 확인). 워크플로는 수동 실행(`workflow_dispatch`)만, 권한은 `contents: read`뿐이고 외부 동작은 커밋 SHA로 고정되어 있다.

## Windows를 흉내 낸 시험이 증명하는 것과 못 하는 것 (우선순위 5)

`test_windows.py`에서 Linux에서도 실행되는 15개 함수(매개변수 포함 25건) 중 실제 동작을 증명하는 것은 `test_service_stop_drains_in_flight_inspection`(실제 `serve()`), `test_dacl_allow_list`(순수 판단 함수), `test_acl_error_blocks_both_readers`(조회 실패 시 거부), `test_genicam_commands_and_eof`(실제 익명 파이프), `test_status_error_across_drives`다. 다음 시험은 Windows 분기가 틀려도 통과한다.

- `test_configuration_and_utf8_paths`, `test_doctor_service_state`: PowerShell 조회를 통째로 가짜로 바꾼다. 권한 조회 스크립트(`_ACL`)와 서비스 상태 스크립트는 한 번도 실행되지 않는다. 스크립트가 문법 오류여도, 소유자를 빠뜨려도(W1) 통과한다.
- `test_service_dispatcher_reports_shutdown_or_start_failure`: `WinDLL`과 `WINFUNCTYPE`을 바꾸고, 제어 콜백을 `SetServiceStatus` 안에서 ServiceMain 스레드로 부른다. 실제로는 제어 콜백이 디스패처(주 스레드)에서 동시에 불린다. 구조 배치와 호출 규약이 틀려도 통과한다(시험의 설명문이 이를 인정한다).
- `test_preshutdown_timeout_and_handle_cleanup`: `Mock` API에 넘긴 값만 본다.
- `test_decoder_uses_two_standard_pipes_for_windows`: `Popen`을 가짜로 바꾸고 인자 목록만 본다. Windows용 FFmpeg가 `pipe:2`에 시각 기록만 쓰는지, `-loglevel quiet`의 대가(W9)는 보지 않는다.
- `test_request_publish_retries_only_sharing_errors`: `os.replace`를 가짜로 바꾼다. 열린 파일을 대상으로 한 교체가 실제로 내는 오류 번호(보통 5, ERROR_ACCESS_DENIED)는 시험하지 않는다(코드는 5도 허용).
- `test_windows_doctor_clock_spool_and_port`의 스풀 부분: 시험 계정이 쓸 수 있으면 통과한다. 실제 Windows에서는 관리자가 점검 명령을 실행하므로 서비스 계정의 권한을 증명하지 못한다(W3).
- `test_boot_and_recovery_commands`: 안쪽 명령 문자열만 본다. `sc.exe`가 바깥 따옴표를 어떻게 읽는지, 한글 경로가 등록 정보에 그대로 남는지는 보지 않는다.
- `test_collector_service_stop_without_signal_registration`: 중지 신호를 미리 켜서 수집 루프가 한 번도 돌지 않는다. 신호 처리기를 등록하지 않는다는 것만 증명한다.
- Windows 전용 3건(`test_sharing_violation_keeps_previous_request`, `test_native_acl_and_service_query`, `test_windows_powershell_accepts_service_scripts`)과 `windows_services.ps1`은 Windows CI에서만 실행되며, 그 워크플로는 아직 한 번도 실행되지 않았다.

## 실행 결과

개발 서버의 내 작업 사본에서 실행했다. 부하 평균 10~12, GPU는 쓰지 않았다.

| 실행 | 결과 |
|---|---|
| `integrations/tests` 전체, 최종 (커밋 `f68c75b37`; `sh integrations/tests/server-test.sh -n 4 -q -rfEsxX integrations/tests`, `MODU_WHEELS`=Linux 휠 17개, C++ 예제 빌드본, 독립 프로토콜 대조 패키지, pytest-xdist) | **364 통과, 25 건너뜀, 12 xfail, 실패 0, XPASS 0**, 244초. 앞선 실행(커밋 `32083866d`, 재현 시험 11개)도 364 통과, 25 건너뜀, 11 xfail, 실패 0. |
| 건너뛴 25건 | GigE 11(`MODU_GENTL_PRODUCER`·`MODU_FAKE_GV` 없음, 점검 명령 1건 포함), RTSP 9(`MODU_MEDIAMTX`·`MODU_FFMPEG` 없음, 점검 명령 1건 포함), libplctag `ab_server` 2, Windows 전용 3. 작성자 보고의 25건과 같은 구성이다. |
| 통과 364건 | 작성자 보고의 363건 + 이 검토의 대조 시험 1건. `--runxfail`로 이 검토의 시험 파일만 돌리면 12건 모두 발견 사항 표의 값으로 실패하고 대조 시험 1건은 통과한다. |
| C++ 예제 | 개발 서버의 libcurl 7.81(OpenSSL)·OpenSSL 3에 curl 7.81.0 헤더와 nlohmann/json 3.10.5 헤더로 `g++ -std=c++17` 빌드. 인자 없이 실행하면 재검 기록을 내고 종료 코드 1, `test_client.py`의 C++ 경로(응답 유실 재시도)는 위 전체 실행에서 통과. Windows(MSVC) 빌드는 하지 않았다. |
| FFmpeg 확인 | §확인하고 문제없던 것, W9. |
| Windows 휠 | 17개 해시 일치. 묶인 원시 파일은 W11. |

## Windows 실기에서 사람이 확인할 것

이 목록은 어느 시험도 대신할 수 없다. 위에서부터 중요한 순서다. 각 항목은 Windows 10과 11 각각에서, 한글과 공백이 들어간 설치 경로로 한다.

- [ ] **V1 빠른 시작·최대 절전.** 빠른 시작이 켜진 PC에서 부품 검사 중(게이트웨이가 바쁨을 보낸 상태)에 시작 메뉴로 "시스템 종료" → 전원 켜기. 서비스가 중지 요청을 받았는지(게이트웨이 로그의 `gateway stopped`), PLC가 종료 시점에 `INITIAL`을 받았는지, 재개 직후 그 부품 번호로 합격이 나가지 않는지 확인한다. 같은 PC에서 `time.monotonic()`이 최대 절전 시간을 세는지 기록한다(절전 전후 `time.monotonic()`과 `time.time()`의 차이). 세지 않으면 W8을 major로 올리고 병합 전에 고친다. "다시 시작"과 Windows 업데이트 재시작에서도 중지 경로를 확인한다.
- [ ] **V2 가상 환경 실행기와 SCM.** `venv\Scripts\python.exe`는 기본 인터프리터를 자식으로 띄운다. 이 구성에서 서비스가 시작되는지(오류 1053이 아닌지), `Stop-Service`가 자식에게 전달되는지, 작업 관리자에서 자식 `python.exe`를 끝내면 SCM이 2초 뒤 재시작하는지, 실행기만 끝내면 자식도 끝나는지 확인한다.
- [ ] **V3 권한 확인.** 한국어 Windows에서 `key.env`에 대해 ① 설치 그대로 ② Users 읽기 추가 ③ Everyone 읽기 ④ Authenticated Users 수정 ⑤ 일반 사용자를 소유자로 지정(W1) ⑥ `icacls … /grant *S-1-5-19:(GR)`(W7)를 각각 만들고 점검 명령과 서비스 시작의 결과를 기록한다. 일반 사용자로 로그인해 `key.env`, `site.toml`, `state\spool`을 읽기·쓰기 시도한다. PowerShell 조회 시간(10초 제한)과 AppLocker·WDAC의 제한 언어 모드에서 점검 명령과 서비스 시작이 거부되는지(안전한 쪽) 확인한다.
- [ ] **V4 서비스 계정과 장치.** 로그인하지 않은 상태로 재부팅해 LocalService(또는 고친 뒤의 서비스 계정)가 GenTL 생산자, USB3·GigE 카메라 드라이버, DirectShow 장치를 세션 0에서 여는지 확인한다.
- [ ] **V5 중지 중 정리.** 부품 검사 중 `Stop-Service ModuLine` → PLC 기록이 감시 시간 안에 `[0, 0, 3, 0, 1, …]`이 되고 진행 중 요청이 끝난 뒤 STOPPED가 되는지. 이벤트 로그에 서비스 오류가 남지 않는지. 수집기를 먼저 멈춘 경우 진행 중 부품이 기한 뒤 재검이 되는지.
- [ ] **V6 로그오프.** 운영자가 로그오프·사용자 전환을 해도 두 서비스가 계속 실행되는지(콘솔 프로그램인 `python.exe`가 로그오프 신호로 끝나지 않는지).
- [ ] **V7 백신·색인기.** Defender(또는 현장 백신)를 켠 채 목표 택트로 10분 이상 흘려 오류 4(`E_FAILED`) 재검 수, `PLC link lost` 횟수, `armed.json` 재시도 실패를 센다(W5). 스풀 폴더를 검사 예외로 둘지 결정한다.
- [ ] **V8 시간 해상도와 암시적 I/O.** Windows 타이머 해상도(기본 약 15.6 ms)에서 `poll`, 하트비트, EtherNet/IP 암시적 I/O의 실제 주기가 PLC의 RPI와 연결 시간 제한을 지키는지 측정한다.
- [ ] **V9 방화벽과 포트.** 서버 모드(Modbus 서버, OPC UA, EtherNet/IP)의 수신 규칙을 설비망으로만 열고, 다른 프로그램이 같은 포트를 동시에 열 수 없는지 확인한다.
- [ ] **V10 FFmpeg.** 현장에서 쓸 Windows용 FFmpeg로 `-stats_enc_post pipe:2`와 `-loglevel quiet`가 시각 기록만 내는지, 케이블 분리 시 수집기 상태에 원인이 남는지(W9), 이름에 `:`가 들어간 DirectShow 장치를 열 수 있는지 확인한다.
- [ ] **V11 경로와 로그.** `sc.exe qc ModuLine`의 BINARY_PATH_NAME이 한글·공백 경로를 그대로 담는지, 일반 CPython을 "모든 사용자"로 설치했는지, 누군가 `gateway.log`를 열어 둔 채 5 MB 회전이 일어날 때 로그가 계속 기록되는지 확인한다.
- [ ] **V12 감사 로그.** 프로세스 생성 감사(명령줄 포함)나 Sysmon이 켜진 PC에서 카메라 암호가 이벤트 로그에 남는지 확인하고 현장 정책과 맞춘다(W10).
- [ ] **V13 SDK.** MSVC로 `inspect.cpp`를 빌드해 한글 사진 경로와 `MODU_LINE_CA`로 검사하고, .NET 검사 프로그램을 실행한다.
- [ ] **V14 Windows CI.** `Windows line PC` 워크플로를 한 번 실행하고 결과를 이 문서와 `line-windows.md`에 남긴다.

## 이 검토가 하지 않은 것

- Windows 실기, Windows CI, MSVC·.NET 빌드는 하지 않았다.
- RTSP(MediaMTX)·가짜 GigE·libplctag `ab_server` 시험은 이 서버에 도구가 없어 건너뛰었다(위 25건).
- 제품 코드는 고치지 않았다. 재현 시험은 고칠 때 표시(xfail)를 함께 지운다.

## 2차 검토: 수정 커밋 `1d6542bbf`·`f31386c53` (2026-12-18)

작성자가 이 검토 브랜치를 병합하고 W1~W11을 고친 머리 `f31386c53`을 내 작업 사본에 병합해, 1차 검토 이후 바뀐 부분(파일 20개, +1,213/−186줄)만 다시 봤다. 조정자의 결정(소유자·쓰기 권한 실패 시 거부, SID로 계정 판단, 상위 폴더는 교체·삭제·이름 바꾸기·소유권·권한 변경 권한만 거부, ProgramData의 하위 폴더 생성 허용, 연결 지점 거부, 서비스별 가상 계정, 공유 위반은 재검·비준비, 시작과 재개는 비준비에서, 빠른 시작이면 점검 실패, 카메라 암호는 명령행 밖)은 판단 기준으로 받아들였고 다시 따지지 않았다.

### 결론

**W12를 고친 뒤 병합 (fix W12 first, then merge).** 나머지 수정은 실제로 동작하고 실패 시 거부(fail closed)한다. Linux 회귀는 없고 PLC에 합격이 나가는 시점도 그대로다.

### (1) 재현 시험이 아직 의미가 있는가

작성자는 내 시험에서 xfail 표시와 `finding` 도우미를 지우고, 가짜 권한 입력을 서비스 SID와 소유자 형식으로 바꿨다(`line-windows.md`의 표). 수정 전 코드로 되돌리면 시험 파일이 새 이름(`platform.GATEWAY`, `_path_chain`)을 못 찾아 수집 단계에서 깨지므로, 대신 수정 하나씩을 되돌린 변이 20개를 만들어 이 파일과 `test_windows.py`, `test_install.py`, `test_doctor.py`, `test_collector.py`를 돌렸다(변이 없는 기준 실행은 복사본에 워크플로 폴더가 없어 생기는 `test_windows_ci_dependencies_and_native_notices_are_pinned` 1건 외 모두 통과).

| 재현 | 수정을 되돌리면 | 판단 |
|---|---|---|
| W1 `test_the_secret_file_check_also_looks_at_the_owner` | 소유자 검사를 지워도 **통과**한다. 조회 스크립트에 `owner`라는 글자가 있는지만 보는 정적 시험이다. | **공허함(vacuous).** 입력이 바뀌어서가 아니라 처음부터 약했다. 대신 작성자의 `test_windows.py::test_foreign_owner_blocks_secret_and_program_even_with_safe_dacl[0/1/-1]`, `test_gateway_refuses_untrusted_path_before_loading_key[site.toml/ca.pem/spool]`, `test_untrusted_armed_frame_never_reaches_inspection[S-1-5-11-0]`가 실패하므로 소유자 규칙은 지켜진다. |
| W2 신뢰 파일 `test_the_doctor_refuses_trust_files_and_programs_that_other_accounts_can_replace` | `require_gateway`·`require_camera`를 비우면 실패. | 의미 있음. |
| W2 스풀 `test_the_windows_spool_check_refuses_a_folder_other_accounts_can_write` | `require_spool`을 비우면 실패. | 의미 있음. 다만 입력의 Authenticated Users 권한(1245631)에 삭제가 들어 있어, 파일 쪽 규칙을 "교체 권한만 거부"로 느슨하게 해도 통과한다. 그 경우(파일 추가만 허용)는 작성자의 `test_untrusted_armed_frame_never_reaches_inspection[…-2]`와 `test_service_refuses_untrusted_input_before_ready[spool/inspected/…]`가 잡는다. |
| W2 설치 `…_has_no_posix_root_paths[*]` | 정적 시험, 입력 변경 없음. | 의미 있음. |
| W3 `test_the_windows_spool_check_asks_whether_the_service_account_may_write` | 스풀의 두 서비스 Modify 확인을 지우면 실패(이 변이를 잡는 유일한 시험). | 의미 있음. |
| W4 `test_each_line_service_runs_under_its_own_identity` | 계정을 LocalService로 되돌리면 실패. | 의미 있음. |
| W5 세 시험 | 재시도를 1회로 줄이면 `…taken_after_a_short_sharing_violation`, 정리 중 공유 위반 허용을 지우면 `…does_not_break_closing_a_part`가 실패. `serve()`의 `finally`에서 `close_part`를 감싼 `try`를 지워도 `…not_ready_frame_is_written_even_when_closing_a_part_fails`는 **통과**한다. | 앞의 둘은 의미 있음. 셋째는 수정 뒤 닫기 실패가 합격 분기 안에서 먼저 처리되어(`part`가 `None`이 됨) `finally`의 `try`까지 오지 않는다. 시험은 여전히 "합격이 가지 않고 마지막이 비준비"를 확인하지만, `finally` 쪽 보호는 어느 시험도 지키지 않는다(시험 공백, 결함 아님). |
| W6 `…byte_order_mark…` | `utf-8-sig`를 `utf-8`로 되돌리면 실패. | 의미 있음. |
| W7 `…generic_read_grant…` | 일반 권한 변환을 지우면 실패. 입력의 SID만 바뀌었다. | 의미 있음. |
| 대조 시험 | 보호된 구성에서 통과. | 그대로. |

그 밖에 어느 시험도 잡지 못한 변이는 `protected()`의 경로 길이 확인(`len(chain) == len(path.parents) + 1`) 하나다. 가짜 조회가 항상 전체 경로를 돌려주기 때문이다. 시험 공백이고 결함은 아니다.

### (2) 수정이 실제로 동작하고 실패 시 거부하는가

확인하고 문제없던 것:

- **스풀.** 스풀과 `inspected`·`discarded`는 신뢰 계정 외에 쓰기(파일 추가 0x2, 하위 폴더 0x4, 속성, 삭제, 권한·소유권 변경) 권한이 하나라도 있으면 거부하고, 두 서비스 모두 Modify를 요구한다. 사진은 공유 읽기로 연 핸들 자체의 소유자와 DACL을 확인한 뒤 같은 핸들에서 읽으므로, 이동한 파일이나 하드 링크(소유자가 남음)로 바꿔치기할 틈이 없다. 상속 전용 항목은 Win32 조회에서 따로 모아 비상위 폴더에서는 쓰기를 거부한다. 일반 사용자가 무장된 토큰의 사진을 넣는 길은 찾지 못했다.
- **상위 폴더 규칙(완화된 것).** 상위 폴더에서는 교체 권한(DELETE, WRITE_DAC, WRITE_OWNER, FILE_DELETE_CHILD)만 거부하고 소유자는 신뢰 계정 또는 TrustedInstaller여야 한다. `C:\`와 `C:\ProgramData`의 기본 DACL(Users의 하위 폴더·파일 생성)은 상위 폴더로 통과하고, `C:\` 아래에 관리자가 새로 만든 폴더(Authenticated Users 수정)는 그 경로 자체로서 거부된다. 생성 권한만으로는 이미 있는 경로 구성 요소를 바꿀 수 없고, 구성 요소는 연결 지점·심볼릭 링크를 거부하며, 아직 없는 설정 폴더를 선점한 경우는 설치 프로그램이 외부 소유자를 보고 멈춘다. TrustedInstaller SID(`S-1-5-80-956008885-…-2271478464`)를 서비스 SID 계산식으로 다시 계산해 일치를 확인했다.
- **비밀.** `key.env`와 `camera.env`는 각자의 서비스 SID만 읽을 수 있고 소유자는 그 서비스·Administrators·SYSTEM이어야 한다. 거부 항목이나 알 수 없는 ACE 종류가 있으면 실패한다. FFmpeg 자식 프로세스의 환경에서 비밀 변수를 지우고, 자격 증명이 든 RTSP 주소는 표준 입력의 ffconcat 문서로 넘기며(따옴표 처리 확인), 오류 줄에서 주소와 암호를 가린다.

**W12 (major, 새 발견): 서비스를 실행하는 Python 설치 폴더를 아무도 확인하지 않는다.**

| 항목 | 내용 |
|---|---|
| 위치 | `integrations/windows/install.ps1:10, 84-93, 106`, `integrations/gateway/windows_service.py:82-105`, `integrations/gateway/doctor.py`(Windows 설정 확인), `docs/manual/line-connection.md:40` |
| 일어나는 일 | 서비스는 `venv\Scripts\python.exe -I`로 시작하지만, Windows의 가상 환경 실행기는 `pyvenv.cfg`의 `home`에 적힌 기본 인터프리터를 실행하고 `python313.dll`과 표준 라이브러리를 그 설치 폴더에서 읽는다. 설치 프로그램은 설치 폴더와 설정 폴더, 그 상위 폴더의 소유자와 권한은 확인하지만 `$Python`이 가리키는 설치는 판(3.13, x64)만 본다. 서비스 시작과 점검 명령도 이 폴더를 보지 않는다. 설명서는 "모든 사용자용으로 일반 CPython 3.13 x64를 설치합니다"라고만 한다. 모든 사용자용 설치의 기본 위치(`C:\Program Files\Python313`)는 안전하지만, 설치 위치를 `C:\Python313`처럼 드라이브 바로 아래로 바꾸면 그 폴더는 "Authenticated Users: 수정"을 상속한다. 그러면 같은 PC의 일반 사용자가 표준 라이브러리 모듈이나 DLL을 바꿔 다음 서비스 시작 때 **게이트웨이 계정으로 코드를 실행**할 수 있다. 그 계정은 `key.env`를 읽고 PLC에 보낼 판정을 만든다(비밀 유출과 불량 합격 모두 가능). 이 브랜치가 막은 다른 경로(스풀, CA, ffmpeg, 생산자)와 같은 종류인데 이것만 빠졌다. |
| 재현 | `test_review_line_windows_2026_12_18.py::test_the_doctor_refuses_a_python_installation_other_accounts_can_replace` (xfail strict): 기본 인터프리터 폴더 아래를 모두 "Authenticated Users: 수정"으로 답하게 해도 점검 명령은 그 아래 경로를 하나도 묻지 않고 모든 항목이 통과한다. |
| 고칠 방향 | 서비스 시작과 Windows 점검 명령에서 `sys.base_prefix`(그리고 `sys.executable`, `pyvenv.cfg`)에 같은 `require` 규칙을 적용해 실패 시 거부한다. 설치 프로그램도 `$Python`의 설치 폴더와 상위 폴더를 `Assert-LineItem`으로 확인한다. 설명서에 "기본 위치(Program Files)에 설치"를 적는다. 다른 방법은 기본 인터프리터를 설치 폴더 아래로 복사해 같은 DACL을 받게 하는 것이다. 시험은 고친 곳에 맞게 조정해도 된다(점검 명령 대신 서비스 시작에서 확인하는 경우 등). |

결정이 필요한 것(재현 시험은 넣지 않음):

- **N1 (이전부터, 두 운영 체제 공통).** `image`를 HTTP 주소로 쓰는 구성(`TemplateFrames`)과 `http://` 추론 주소는 권한 확인 대상이 아니다. 주소가 같은 PC의 루프백(`http://127.0.0.1:…/{trigger}.jpg`)이면, 원래 서버가 멈춘 사이 일반 사용자가 그 포트를 열어 부품 번호에 맞는 양품 사진을 줄 수 있다. 예시와 설명서는 Windows에서 스풀만 안내하므로 기본 구성의 문제는 아니다. Windows에서 HTTP `image`를 막을지, 설명서에 "루프백 HTTP 사진 원본 금지"를 적을지 정해야 한다.
- **N2 (실기 확인).** GenTL 생산자 DLL이 자기 의존 DLL을 표준 검색 순서로 읽으면, 사용자가 쓸 수 있는 시스템 `PATH` 폴더가 끼어들 수 있다. Python의 `ctypes`·확장 모듈 적재는 `PATH`를 쓰지 않지만 생산자 내부 적재는 공급사 코드다. 실기 확인 V4에 "시스템 `PATH`의 각 폴더를 일반 사용자가 쓸 수 없는지"를 더한다.

### (3) Linux 회귀와 PLC 합격 시점

- **합격 시점은 그대로다.** 합격 분기는 여전히 `status[2]`를 정한 뒤 `close_part`(닫기 훅 → 기록)가 끝나야 `publish()`로 PLC에 쓴다. 바뀐 것은 훅과 기록의 순서와, 훅이 예외를 내면 그 부품을 재검으로 기록하고 `serve()` 밖으로 나가 비준비 프레임을 쓴다는 것뿐이다. 둘 다 더 보수적이다. Linux에서 `replace_file`, `sharing_error`, `read_frame`은 예전 `os.replace`·`read_bytes`와 같은 동작이다.
- **Linux 카메라 경로의 변경 두 가지를 실제 도구로 확인했다.** ① 자격 증명이나 질의 문자열이 든 RTSP 주소는 이제 Linux에서도 ffconcat(표준 입력)으로 열린다. 실제 MediaMTX 1.22.1과 FFmpeg 8.1.4로 `test_rtsp.py`를 원래대로 8건 통과(250초), 시험 안의 수집기 주소에 `with_credentials(url, "line", "p@ss'w:rd")`를 씌워 ffconcat 경로를 강제한 사본으로도 8건 통과(249초)했다. 정상 흐름, 발행기 멈춤, 망 절단·재설정, RTSP 서버 재시작 모두에서 무장 이전 프레임이 부품에 붙지 않았다. ② `with_credentials`가 `rtsp://`·`rtsps://`가 아닌 주소를 거부하므로 `kind = "rtsp"`에 HTTP 주소를 적은 기존 설정은 수집기 시작에서 멈춘다(안전한 쪽, 예시·설명서에 없는 구성).
- `load`가 BOM을 허용하게 된 것과 FFmpeg 로그 수준 `error`는 판정과 무관하다.

### (4) .NET·C++ 확인

작성자가 다시 돌리지 않은 .NET 확인을 개발 서버의 내 임시 폴더에 .NET 8 SDK 8.0.428을 받아 `python -m scripts.rebuild.verify_examples --dotnet …`으로 실행했다: `dotnet build Modu.Line`(`-warnaserror`) 통과, `dotnet Checks` 통과, C++ 예제 11단계 포함 **13단계 통과, 실패 0, 건너뜀 0**. `integrations/dotnet`과 `scripts/rebuild`는 1차 검토 이후 바뀌지 않았다. 끝난 뒤 컴파일러 서버(`dotnet build-server shutdown`)를 내렸다.

### 실행 결과 (2차)

| 항목 | 결과 |
|---|---|
| 전체 `integrations/tests` | `e436dd351`(병합 + W12 재현)에서 **419 통과, 19 건너뜀, 1 xfail(W12), 실패 0**, 404초, `-n 4`. 이번에는 `MODU_MEDIAMTX`·`MODU_FFMPEG`를 주어 RTSP 9건(시험 8 + 점검 명령 1)도 실행했다. 작성자 보고(410 통과, 28 건너뜀)와의 차이는 이 9건이다. |
| 건너뛴 19건 | GigE 11(`MODU_GENTL_PRODUCER`·`MODU_FAKE_GV` 없음, 점검 명령 1건 포함), libplctag `ab_server` 2, Windows 전용 6. |
| 변이 시험 | 20개, 위 (1)의 표. |
| RTSP | 위 (3). |
| .NET·C++ | 위 (4). |
| 실행하지 않은 것 | Windows 실기, Windows CI, MSVC 빌드, GigE·`ab_server` 시험. |

실기 확인 목록(V1~V14)은 그대로 유효하다. V3에는 "일반 사용자로 `C:\Python313`처럼 사용자 지정 위치에 설치한 Python에 쓰기 시도"(W12), V4에는 N2를 더한다.

## 3차 검토: `e436dd351..49e6fc432` (병합 `9db2e78c3`, 2026-12-19)

작성자가 W12, N1, N2와 시험 공백 둘을 고친 변경만 봤다. 수정 하나씩을 되돌린 변이 12개로 시험을 확인하고, 모의 PLC 변경이 가리킨 pymodbus 동작을 실제 게이트웨이에서 재현했다.

### 결론

**병합된 수정은 그대로 두어도 된다. 다만 이전부터 있던 W13(Modbus 클라이언트 모드에서 중지 요청이 사라짐)은 고쳐야 한다.** W13은 불량을 합격시키지 않으므로 병합을 되돌릴 이유는 아니다. 그러나 Modbus 클라이언트 모드로 라인을 운영하기 전에는 고쳐야 한다.

| 질문 | 답 |
|---|---|
| W12 수정이 실패 시 거부하는가 | 그렇다. 서비스 시작(`run_program`, `--install`), Windows 점검 명령, 설치 프로그램이 `sys.base_prefix`·`sys.executable`·`pyvenv.cfg`의 `home`과 각 상위 폴더에 같은 소유자·쓰기 규칙을 적용하고, 읽기·해석 오류는 실패로 끝난다. 점검 명령의 호출을 지우거나, 서비스의 호출을 지우거나, 함수를 비우면 `test_windows.py::test_both_services_and_doctor_refuse_untrusted_python[base/venv/home/exe/cfg/parent]`가 실패한다. 남는 한계(결함 아님): 기본 설치 폴더 안은 `Lib`, `DLLs`, `python.exe`, `python313.dll`까지만 본다. 예전에 쓰기가 열려 있던 설치에 일반 사용자가 남긴(그 사용자 소유) 표준 라이브러리 파일은 찾지 못한다. 그런 설치는 다시 설치해야 한다고 설명서에 적는 것으로 충분하다. `require(home)` 한 줄을 지워도 잡는 시험이 없지만, `home`은 `sys.base_prefix`와 같은 폴더여서 이미 확인된다. |
| W12 재현이 공허하지 않은가 | **공허했다. 이번에 고쳤다.** 작성자가 공용 가짜 함수 `_windows_doctor`에서 시스템 PATH를 `sys.base_prefix`로 두었기 때문이다. 그래서 내 시험 `test_the_doctor_refuses_a_python_installation_other_accounts_can_replace`는 W12 확인을 지워도 N2(PATH) 확인 때문에 실패하지 않고 통과했다. 이 시험 안에서만 PATH를 별도의 보호된 폴더로 바꿨다(`c7e3b192b`). 이제 점검 명령의 W12 호출을 지우면 이 시험이 실패한다. |
| N1이 Linux에서 경고 말고 바꾼 것 | 없다. `require_endpoints`는 `WINDOWS`일 때만 불린다(`gateway.main`, `require_gateway`, 수집기 진입점). Linux 점검 명령은 루프백 HTTP 사진 주소에서 `skip` 대신 `warn`을 낸다. `warn`은 종료 코드를 바꾸지 않는다(`failed`는 `fail`만 센다). 모의 추론 서버의 TLS는 `os.name == "nt"`일 때만 켜지고, `test_doctor.py`의 Linux 쪽 단언은 그대로다. |
| 모의 PLC 변경이 실제 게이트웨이의 중지 결함을 가렸는가 | 모의 PLC 변경 자체는 시험 쪽 수정으로 맞다. 그러나 **같은 pymodbus 동작이 실제 게이트웨이에도 있다(W13).** |
| W1·W5 공백 시험이 이제 실제인가 | 그렇다. W1 시험은 이제 같은 파일에서 소유자만 바꿔 `private_file()`의 결과가 뒤집히는지 본다. 소유자 검사를 지우면 이 시험과 작성자의 소유자 시험 7건이 실패한다. W5 `finally` 보호를 지우면 `test_windows.py::test_connection_loss_during_inspection_still_sends_initial_when_final_close_raises`가 실패한다. 경로 길이 확인을 지우면 `test_short_acl_response_cannot_omit_the_root`가 실패한다. |

### W13 (major, 운영; 이전부터 있음): 대기 중인 Modbus 요청에 걸린 중지 요청이 사라진다

| 항목 | 내용 |
|---|---|
| 위치 | `integrations/gateway/gateway.py`의 `main()` 재연결 루프(`except Exception` → "PLC link lost" → 1초 뒤 재연결), `run()`·`_wait_for_stop()`(취소를 한 번만 보냄), `integrations/gateway/protocols.py`의 `RemoteModbus` |
| 일어나는 일 | pymodbus 3.11.4의 클라이언트는 대기 중인 요청이 취소되면 `CancelledError` 대신 `ModbusIOException("Request cancelled outside pymodbus")`을 낸다. 개발 서버에서 읽기·쓰기 모두, 취소 시점 0~0.9초 모두 그랬다. systemd의 SIGTERM이나 Windows 서비스 중지가 PLC 응답을 기다리는 중에 오면 `serve()`는 링크 끊김처럼 끝난다. 이때 `finally`에서 비준비 프레임은 쓴다. 그 뒤 `main()`은 "PLC link lost"를 기록하고 다시 연결해 검사를 계속하고, 취소는 다시 오지 않는다. 응답에 0.3초 걸리는 PLC로 실제 `gateway.run()`을 돌려 보니, 1.5초에 중지를 요청했는데 게이트웨이는 다시 연결해 계속 실행되었다. Linux에서는 systemd가 중지 제한 시간(기본 90초)을 기다린 뒤 강제 종료하고, 그때는 비준비 프레임 없이 끝난다. Windows 서비스는 STOP_PENDING에 머무는 동안에도 검사를 계속한다. 판정은 바뀌지 않으므로 불량 합격은 없다. 다만 중지·재시작·업그레이드가 운에 맡겨진다. 응답 시간이 `poll` 간격에 견줄 만한 라인이면 중지의 상당 부분이 이렇게 된다. 모의 PLC(`Ladder`)가 이번에 고친 것과 같은 원인이다. |
| 재현 | `test_review_line_windows_2026_12_18.py::test_a_stop_during_a_pending_modbus_client_request_stops_the_gateway` (xfail strict, 약 3초). 시험 안의 스레드에서 0.3초 늦게 답하는 실제 pymodbus 서버를 띄우고, 게이트웨이의 읽기가 대기 중일 때 중지를 요청한다. 3초 안에 `run()`이 끝나지 않는다. `main()`의 `except`에 아래 방향의 수정을 넣은 변이에서는 이 시험이 XPASS(strict)로 실패했다. 그러니 시험은 공허하지 않다. |
| 고칠 방향 | `main()`의 `except Exception`에서 `asyncio.current_task().cancelling()`이면 `CancelledError`로 다시 올리거나, `run()`이 중지 이벤트·SIGTERM을 본 뒤 작업이 끝날 때까지 취소를 반복한다. 어느 쪽이든 `serve()`의 `finally`가 비준비 프레임을 쓰는 순서는 그대로 둔다. |

### 실행 결과 (3차)

| 항목 | 결과 |
|---|---|
| 전체 `integrations/tests`, `rebuild/web-simple`의 `9db2e78c3` | **442 통과, 20 건너뜀, 실패 0**, 366초, `-n 4`. `MODU_MEDIAMTX`·`MODU_FFMPEG`·`MODU_CPP_EXAMPLE`·`MODU_WHEELS`를 주어 RTSP 9건을 실행했다. 작성자 보고(433 통과, 29 건너뜀)와의 차이는 이 9건이다. 건너뛴 20건: GigE 11(점검 명령 1건 포함), libplctag `ab_server` 2, Windows 전용 7. |
| 이 브랜치(`9db2e78c3` + 재현 시험 2커밋) | 이 파일과 `test_windows.py`: 93 통과, 7 건너뜀, 1 xfail(W13). |
| 변이 | 12개, 위 표. |
| 실행하지 않은 것 | Windows 실기, Windows CI, MSVC·.NET 빌드(1차 이후 .NET 코드 변경 없음), GigE·`ab_server` 시험. |
