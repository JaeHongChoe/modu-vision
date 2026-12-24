# Windows 라인 PC 이식 점검표

대상은 Windows 10/11 x64, 일반 CPython 3.13과 로컬 NTFS입니다. 검사 서버는 Linux에 둡니다. 설치 순서는 [라인 연결](../manual/line-connection.md)을 참조하십시오.

| 위치 | 기존 가정·위험 | 결정 |
|---|---|---|
| gateway·collector/example.toml, doctor.Context, 설명서 2~5절, line-gateway.md | 홈 디렉터리, /etc, /opt, 사용자별 상태 경로 | Windows 서비스 설정은 ProgramData 아래 modu-line, 실행 파일은 관리자만 수정하는 폴더, 상태와 스풀은 별도 state 폴더입니다. TOML에는 실제 절대 경로를 씁니다. |
| gateway/doctor.py, 두 .service, OPC UA 개인 키 | EnvironmentFile과 0600 모드, UMask=0077 | Linux 검사를 유지합니다. Windows 서비스와 점검 명령은 키·카메라 암호·OPC UA 개인 키의 소유자와 DACL을 확인합니다. 해당 서비스의 가상 계정, Administrators와 SYSTEM만 허용합니다. |
| collector.write_status, gateway.Health, Spool | 0700, 서로 다른 드라이브의 relpath, 기본 문자 집합 | Windows는 상위 폴더 ACL을 상속합니다. 상대 경로를 만들 수 없으면 파일 이름만 표시합니다. 상태와 요청은 UTF-8입니다. |
| gateway.SpoolFrames·TemplateFrames·Retention, collector.Spool·mirror | 프로세스 내부 Lock과 같은 볼륨의 os.replace, 열린 파일 이동·삭제 | 프로세스 간 flock은 없습니다. 생산자는 닫은 뒤 게시하고 소비자는 즉시 닫습니다. Windows에서 요청 파일 게시와 사진 이동의 짧은 공유 충돌을 제한적으로 재시도합니다. 검사 사진은 쓰기와 이름 변경을 차단한 같은 핸들에서 권한을 확인하고 읽습니다. 파일을 복사해서 대체하지 않습니다. |
| gateway.run, collector.main, systemd 유닛 | add_signal_handler(SIGTERM), 메인 스레드 signal.signal | SCM의 중지·종료 요청을 Event로 전달합니다. 기존 serve의 finally가 비준비 프레임을 쓰고 진행 중인 요청을 기다립니다. 콘솔은 Ctrl+C, Linux 서비스는 기존 SIGTERM을 씁니다. [시스템 종료 대기 시간](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/ns-winsvc-service_preshutdown_info)은 게이트웨이 10분, 수집기 1분으로 설정합니다. |
| 두 .service, README, 설명서, tests/systemd_check.py | 사용자 systemd·linger·journalctl, 실행 경로와 재시작 정책 | Windows는 sc.exe와 표준 라이브러리 서비스 호스트, 자동 시작 및 실패 복구, UTF-8 로그를 사용합니다. Linux 점검 명령은 상태 JSON을 읽으며 systemctl을 직접 호출하지 않습니다. Windows에서는 SCM도 조회합니다. |
| gateway/protocols.py, families.py, melsec.py, xgt.py, enip*.py, doctor._bind_problem | TCP·UDP, SO_REUSEADDR, 1024 미만 포트 권한 안내 | PLC 8개 모드에 POSIX 전용 전송은 없습니다. Windows에서는 포트 재사용을 요청하지 않습니다. 방화벽, 예약 포트와 암시적 I/O의 실제 주기를 확인합니다. |
| gateway, collector.Clock, sources.username_token, doctor.clock_check | CLOCK_MONOTONIC, timedatectl, HTTP Date, UTC | 같은 PC의 time.monotonic()을 사용합니다. UTC와 상태 시각은 기존 방식으로 유지합니다. Windows에서는 서버 시각과 비교하고 시간 서비스 동기화는 별도 확인합니다. |
| collector/sources.py GenicamSource | Linux .cti, stdin 파이프 select, 바이너리 메시지 | Windows x64 생산자는 별도 설치합니다. 파이프 명령은 읽기 스레드와 큐로 전달하고 JSON은 UTF-8, 영상은 바이트로 유지합니다. |
| collector/sources.py FfmpegSource, collector.open_source | pass_fds, /dev/video0, v4l2, 명령행 URL | Windows에서는 표준 오류 파이프로 프레임별 시각을 받습니다. JPEG는 표준 출력으로 받습니다. UVC는 DirectShow 장치 이름을 지정합니다. RTSP 인증 정보가 있는 주소는 표준 입력으로만 전달합니다. 시각 기록과 오류 줄을 분리하고 주소와 암호를 가립니다. |
| python/modu_line, dotnet, cpp/inspect.cpp | Python pathlib과 .NET 파일 API는 유니코드 지원, C++의 좁은 argv와 CA 경로, Linux 링커 예시 | Python SDK는 공통 구현을 씁니다. .NET 8은 한글 파일 경로로 검사합니다. MSVC에서는 /utf-8, 유니코드 경로와 CA 파일의 바이트를 사용합니다. |
| gateway/constraints-linux-py313.txt, DEPENDENCIES.md | manylinux 휠과 Linux 번들 고지 | cffi, cryptography, genicam, numpy, pillow의 win_amd64 휠과 공통 휠 12개를 별도로 고정합니다. FFmpeg와 GenTL 생산자는 잠금 파일 밖의 현장 구성품입니다. |
| tests/server-test.sh, conftest, test_soak, test_doctor, test_install, test_rtsp, test_gige, linesim, test_faults, clockjump, fault_hour | 셸, PYTHONPATH 구분자, Linux 서버 fixture, chmod, unshare, SIGKILL·프로세스 그룹, 기본 인코딩 | Windows CI는 Python과 .NET으로 직접 실행합니다. Linux 서버·셸·장비 전용 시험은 구분하고 강제 종료는 Popen.kill을 씁니다. |

## 독립 검토 조치 내역

[검토 원문](review-line-windows-2026-12-18.md)의 기준 커밋과 재현 결과는 그대로 보존했습니다. 판정 기준, 부품 식별, 두 사람의 승인 절차와 검사 서버 코드는 변경하지 않았습니다.

| 항목 | 조치와 검증 방법 |
|---|---|
| W1·W2 | 설치할 때 기존 구성 트리의 소유자·권한을 먼저 확인합니다. 새 폴더는 명시적 DACL로 만들고 속성을 다시 확인합니다. 점검 명령과 각 서비스는 자신이 사용하는 설정, 비밀 파일, CA, OPC UA 신뢰 파일, 스풀·사진 폴더, 상태 경로, 카메라 프로그램과 그 폴더를 사용 전에 검사합니다. 조회 실패나 지원하지 않는 접근 항목은 거부합니다. FFmpeg와 생산자 경로는 설치 폴더 또는 ProgramData 아래의 로컬 절대 경로를 사용합니다. |
| W2·W3 | 두 가상 계정 모두에 스풀 수정 권한이 있어야 합니다. 관리자 권한으로 시험 파일을 쓸 수 있다는 이유로 통과시키지 않습니다. 스풀에 넣은 사진의 소유자가 외부 계정이거나 외부 쓰기 권한이 남아 있으면 검사 요청 전에 거부합니다. 모의 핸들과 Windows 전용 NTFS 시험을 구분했습니다. |
| W4·W7 | 서비스 이름으로 가상 계정 SID를 구합니다. 일반 읽기·쓰기·실행·모든 권한 비트를 파일 권한으로 변환합니다. 키와 카메라 암호는 각 서비스만 추가로 읽을 수 있습니다. LocalService와 다른 서비스가 읽을 수 있으면 거부합니다. |
| W5 | 짧은 공유 위반은 이동을 재시도하고 이전 부품의 사진 정리 실패는 경고로 기록합니다. 현재 부품 종료에 실패하면 재검 한 건만 기록하고 비준비 프레임을 쓰는 절차를 실행합니다. 수신은 PLC 연결 상태에 달려 있습니다. |
| W6 | 환경 파일과 두 TOML 파일의 UTF-8 BOM을 허용합니다. |
| W8 | 점검 명령과 서비스는 빠른 시작 레지스트리 값이 DWORD 0인지 확인합니다. SCM의 절전·복귀 알림으로 세션을 폐기합니다. 알림이 늦을 때도 [전체 인터럽트 시간](https://learn.microsoft.com/en-us/windows/win32/api/realtimeapiset/nf-realtimeapiset-queryinterrupttime)과 [절전 시간을 제외한 값](https://learn.microsoft.com/en-us/windows/win32/api/realtimeapiset/nf-realtimeapiset-queryunbiasedinterrupttime)의 차이가 바뀌면 이전 세션의 결과 전송을 차단합니다. 재시작한 게이트웨이는 연결 직후 비준비 프레임을 먼저 보냅니다. 모의 시계와 콜백으로 확인했으며 실제 절전 복귀는 V1에서 확인합니다. |
| W9·W10 | FFmpeg 오류와 시각 기록을 표준 오류에서 구분합니다. 인증 정보나 쿼리가 있는 RTSP 주소는 [concat 입력](https://ffmpeg.org/ffmpeg-formats.html#concat)에 한 개만 담아 익명 파이프로 전달합니다. 임시 파일을 만들지 않습니다. 디코더 환경에서 기본 암호 변수와 FFREPORT를 제거하고 오류 메시지에서 암호를 가립니다. |
| W11 | 시험용 휠 6개와 vcpkg 기준 커밋을 고정했습니다. [Windows 전용 휠 5개의 파일별 해시](../../integrations/windows/WHEEL-NOTICES.md)와 [Microsoft 런타임 재배포 확인 사항](../../integrations/DEPENDENCIES.md)을 추가했습니다. |

### 상위 폴더에 적용하는 기준

경로의 각 항목을 드라이브 루트까지 확인합니다. 보호 대상의 소유자는 Administrators, SYSTEM 또는 서비스 SID여야 합니다. 상위 폴더에는 Windows가 관리하는 TrustedInstaller도 허용합니다. 다른 계정이 해당 항목을 삭제하거나 하위 항목을 지울 수 있거나, 소유권이나 DACL을 변경할 수 있으면 거부합니다. ProgramData에 새 하위 폴더를 만드는 기본 권한은 허용합니다. 미리 만든 폴더의 소유자가 허용 대상이 아니면 설치를 중단합니다. 연결 지점·심볼릭 링크·폴더 탑재 지점은 대상 전체의 권한을 보장할 수 없어 소유자와 관계없이 거부합니다. 별도 보호 볼륨은 선택 사항입니다.

### 검토 재현 시험의 입력 변경 대조

[재현 파일](../../integrations/tests/test_review_line_windows_2026_12_18.py)의 12개 예상 실패 표시를 해제했습니다. 1차 수정에서는 모든 단언과 대조 시험을 유지했습니다. 2차 수정에서 바꾼 W1 시험은 아래에 따로 기록했습니다. 아래는 검토 당시와 현재의 모의 접근 목록입니다. 숫자는 십진수 접근 마스크입니다. G는 ModuLine의 SID, C는 ModuCollector의 SID입니다.

| 입력 | 검토 당시 | 변경 후 |
|---|---|---|
| 공통 응답 | 조회 경로 하나의 접근 항목 배열, 소유자 없음 | 경로부터 루트까지 각 항목에 Administrators 소유자와 접근 항목 배열을 반환합니다. PowerShell 조회와 Win32 핸들 조회에 같은 응답을 사용합니다. |
| 보호된 일반 파일과 상위 폴더 | Administrators 2032127, LocalService 1179817 | Administrators 2032127, G와 C 각각 1179817 |
| 정상 대조와 W2 신뢰 파일 시험의 key.env | Administrators 2032127, LocalService 1179817 | Administrators 2032127, G 1179817만 추가 |
| 정상 대조와 W2 신뢰 파일 시험의 스풀 | LocalService 1179817 또는 일반 계정이 수정 가능한 기본 권한 | 두 경우 모두 Administrators 2032127, G와 C 각각 1245631 |
| W2 신뢰 파일 시험의 취약 경로 | 환경 파일을 제외한 모든 경로에 Authenticated Users 1245631 포함 | CA 파일과 해당 폴더, ffmpeg.exe 및 bin과 그 위의 ffmpeg 폴더만 같은 취약 권한입니다. 나머지는 정상 대조와 같습니다. |
| W2 쓰기 가능한 스풀 | 모든 경로에 기본 권한으로 Authenticated Users 1245631 포함 | 스풀에만 같은 취약 권한을 유지하고 G와 C 각각 1245631을 추가합니다. 상위 폴더는 보호합니다. 서비스 권한 부족이 실패 원인이 될 수 없습니다. |
| W3 읽기 전용 스풀 | Administrators 2032127, LocalService 1179817 | Administrators 2032127, G와 C 각각 1179817입니다. 두 서비스에 수정 권한이 없습니다. |
| W7 일반 읽기 | Administrators 2032127, LocalService 2147483648 | Administrators 2032127, G 2147483648입니다. 읽기 마스크와 참이어야 한다는 단언을 유지합니다. |

## 2차 검토 조치

- **W12** 설치 프로그램은 Python을 처음 실행하기 전에 지정한 실행 파일, 설치 폴더, 라이브러리 경로와 드라이브 루트까지의 상위 폴더를 검사합니다. 일반 CPython 3.13 x64를 확인하고 생성한 가상 환경의 실행기와 `pyvenv.cfg`, `home`을 다시 검사합니다. 두 서비스와 점검 명령은 [Python 가상 환경의 기본 설치 경로](https://docs.python.org/3.13/library/venv.html)를 `sys.base_prefix`, `sys.executable`, `sys.prefix` 및 `pyvenv.cfg`에서 확인합니다. 이 검사는 이미 실행된 Python 코드의 무결성을 보장하지 않습니다. 설치 전부터 보호한 기본 Python을 사용해야 합니다.
- **N1** Windows에서는 두 서비스가 `site.toml`을 확인합니다. 사진은 로컬 파일 또는 스풀만 허용하며 검사 서버는 HTTPS를 요구합니다. 점검 명령도 같은 안내 문구로 접속 전에 중단합니다. Linux에서는 루프백 HTTP 사진 주소를 점검할 때 `spool` 항목에 경고만 표시합니다. Windows용 모의 검사 서버는 시험마다 발급한 인증서로 TLS를 사용합니다.
- **N2** Windows 점검 명령은 [CreateEnvironmentBlock](https://learn.microsoft.com/en-us/windows/win32/api/userenv/nf-userenv-createenvironmentblock)에 사용자 토큰을 전달하지 않고 환경 상속을 꺼서 시스템 PATH만 가져옵니다. 각 폴더에 일반 계정의 쓰기 권한이 있거나 경로를 확인할 수 없으면 실패합니다. Windows가 관리하는 폴더에는 TrustedInstaller를 허용합니다. 일회용 CI 실행기에서는 도구 캐시의 Python을 Program Files 아래로 복사하고, 시험 중에만 시스템 PATH를 Windows 기본 폴더 두 곳으로 지정한 뒤 원래 값과 형식을 복원합니다.
- **재현 시험** W12는 예상 실패 표시만 해제하고 원래 단언을 유지했습니다. 모의 시스템 PATH에는 기본 Python 폴더를 사용합니다. W1은 같은 DACL에서 소유자만 바꾸면 비밀 파일을 거부하는지 확인합니다. W5는 부품을 처리하는 중 PLC 읽기가 끊겨 `finally`에서 닫기 훅이 실패해도 마지막에 비준비 프레임을 쓰고 원래 연결 오류를 전달하는지 확인합니다. 권한 조회에서 루트가 빠진 응답도 거부해야 합니다.

### 2차 시험 기록

2026-12-18 개발 서버에서 코드 커밋 `8e68e36bc`의 `integrations/tests` 전체를 실행했습니다. **433건 통과, 29건 건너뜀, 실패 0건, 예상 실패 0건**이며 경고는 9건입니다. 실행 시간은 227.71초입니다. Windows 전용 7건, GigE 11건, RTSP 9건과 libplctag 모의 서버 2건을 건너뛰었습니다. 독립 EtherNet/IP 스캐너와 앞서 중단했던 Modbus 시험도 통과했습니다. 실행 명령은 `sh integrations/tests/server-test.sh -o faulthandler_timeout=90 -n 4 -q -rsf --tb=short integrations/tests`입니다.

첫 전체 실행은 431건 통과, 30건 건너뜀, 실패 0건이었습니다. 독립 EtherNet/IP 스캐너를 추가한 다음 실행에서는 `integrations/tests/test_measure.py::test_latency_throughput_and_soak[modbus-server]`가 모의 PLC 종료 중 멈췄습니다. 이 시험의 게이트웨이와 작업 프로세스를 중단해 421건 통과, 29건 건너뜀, 1건 실패에서 해당 실행을 종료했습니다. 통신 중 pymodbus가 취소를 일반 통신 오류로 변환해도 시험용 하트비트 루프가 종료되도록 수정하고 별도 시험을 추가했습니다. 실제 판정 처리에는 변경이 없습니다.

개발 서버에서 원본과 분리한 시험용 복사본의 소유자 검사와 종료 처리 보호 구문을 제거했습니다. 아래 두 시험이 각각 예상대로 실패했습니다. 수정한 원본에서는 두 시험이 모두 통과합니다.

- `integrations/tests/test_review_line_windows_2026_12_18.py::test_the_secret_file_check_also_looks_at_the_owner`
- `integrations/tests/test_windows.py::test_connection_loss_during_inspection_still_sends_initial_when_final_close_raises`

개발 중 다음 두 시험에서 시스템 환경 문자열의 종료 문자 처리 오류와 시험 폴더 중복을 발견했습니다. 종료 문자를 명시적으로 비교하고 시스템 PATH 시험 폴더를 가상 환경의 기본 경로와 분리한 뒤 두 시험을 다시 실행해 통과했습니다.

- `integrations/tests/test_windows.py::test_machine_environment_is_not_derived_from_shell_path`
- `integrations/tests/test_windows.py::test_doctor_checks_the_machine_path_including_later_folders`

Linux에서 PowerShell 7.7.1로 설치·제거·서비스 시험 스크립트 3개의 구문을 확인하고 actionlint로 Windows 워크플로를 검사했습니다. Windows 전용 시험에는 시스템 PATH에서 현재 셸의 변경을 제외하는지 확인하는 항목을 추가했습니다. 실제 서비스 설치 시험에는 일반 계정에 쓰기를 허용한 Python 폴더를 거부하는지 확인하는 절차를 추가했습니다. 이 두 항목은 아직 Windows에서 실행하지 않았습니다.

## 1차 검증 범위

개발 서버의 전체 시험은 Linux에서 휠 묶음, C++ 실행 파일, 프로토콜 대조 패키지와 pytest-xdist를 준비한 뒤 `sh integrations/tests/server-test.sh -n 4 -q -rsf --tb=short integrations/tests`로 실행했습니다. 2026-12-18 코드 커밋 `1d6542bbf`의 최종 집계는 **410건 통과, 28건 건너뜀, 실패 0건**입니다. 예상 실패 0건, 경고 9건입니다. Windows 전용 6건, GigE 11건, RTSP 9건과 libplctag 모의 서버 2건을 건너뛰었습니다. RTSP 전체 시험에는 OpenH264 인코더가 포함된 별도 FFmpeg가 필요합니다.

- **Linux 모의 검증**은 Windows 경로·한글·공백, 소유자 SID와 DACL, 일반 권한, 상위 경로 교체, 신뢰할 수 없는 사진의 검사 차단, 서비스 기동 전 거부, SCM 명령·콜백·전원 이벤트, 절전 시간 변화, 공유 위반, FFmpeg 인자와 오류 처리를 포함합니다. 검사 중 중지와 비준비 전송에는 실제 게이트웨이 루프와 모의 PLC를 사용했습니다.
- **개발 서버에서 실행한 별도 검증**으로 MediaMTX 1.22.1을 로컬에만 열어 시험 영상을 발행했습니다. Linux용 FFmpeg에 인증 정보가 있는 주소를 표준 입력으로 전달해 기본 파이프와 Windows 모의 파이프에서 각각 시각이 증가하는 사진 10장을 받았습니다. 닫힌 로컬 포트에서는 두 방식 모두 암호를 드러내지 않고 연결 거부 원인이 기록됐습니다. 카메라의 실제 인증, 실물 장치와 Windows 이벤트 로그는 확인하지 않았습니다.
- Windows 제품용 휠 17개와 시험용 휠 6개를 개발 서버에서 내려받아 잠금 파일의 SHA-256과 대조했습니다. Windows 전용 휠 5개는 압축을 풀어 파일별 해시를 기록했습니다. Linux용 PowerShell 7.7.1에서 설치·제거·서비스 시험·ACL 조회 스크립트 4개의 구문을 검사하고 actionlint로 워크플로를 검사했습니다. Windows PowerShell 5.1에서의 실행과 구별해야 합니다.
- **미검증** 항목은 실제 Windows 서비스 관리자의 호출 규약과 계정 권한, NTFS 핸들·소유자·연결 지점, 부팅과 절전 복귀, 실제 카메라와 PLC입니다. [Windows CI](../../.github/workflows/line-windows.yml)는 수동 실행으로 정의했으며 실행 결과가 없습니다. 이전 단계에서 Linux로 실행한 .NET SDK 8.0.428 검사 13단계는 모두 통과했습니다. 이번 검토 수정에서는 .NET 소스 변경과 재실행이 없었습니다.

## Windows 10·11 x64 실기 확인

시험 설비와 시험용 키를 사용하고 각 항목의 Windows 판, 장치·드라이버 판과 결과를 기록하십시오.

- [ ] **V1** 빠른 시작이 켜져 있거나 값을 읽을 수 없으면 점검과 기동이 거부되는지 확인합니다. 끈 뒤 검사 도중 절전·최대 절전·재부팅과 업데이트 재시작을 각각 시험합니다. 복귀 직후 비준비 전송, 이전 토큰 무효화, 하트비트와 부품 번호 0 확인 전 합격 차단을 PLC 기록과 대조합니다.
- [ ] **V2·V6** 로그인 없이 두 가상 계정으로 자동 기동하고 로그오프·사용자 전환 후에도 유지되는지 확인합니다. 시험 설비에서 실행기와 자식 프로세스의 비정상 종료, 고아 프로세스 유무와 자동 복구를 확인합니다.
- [ ] **V3** Program Files의 모든 사용자용 기본 설치가 통과하는지 확인합니다. 별도 시험 설치에서 일반 계정이 Python 실행 파일·설치 폴더·가상 환경의 `home`과 상위 폴더를 수정하거나 교체할 수 있게 하면 설치·점검·서비스 시작이 거부되는지 확인합니다. 설치 전에 일반 계정 소유의 설정·스풀 폴더를 만들면 설치가 중단되는지 확인합니다. 정상 설치 후 일반 계정과 상대 서비스의 비밀 파일 읽기, 외부 소유·수정 가능한 설정·CA·카메라 프로그램·사진, 스풀 쓰기 부족, 상위 삭제 권한과 연결 지점을 각각 시험합니다. 일반 읽기 권한은 해당 서비스에만 허용하고 외부 사진은 검사 서버에 도달하지 않아야 합니다. 한국어 Windows와 실행 제한 정책에서도 확인합니다.
- [ ] **V4·V10** 시스템 PATH의 **모든 폴더**에 일반 계정의 쓰기 권한이 없는지 확인합니다. 시험용 폴더 하나에만 일반 계정의 파일 생성 권한을 주면 점검 명령이 실패하고 폴더를 표시해야 합니다. 권한 복원 후 재점검합니다. 로그인 전 GenTL·USB3·GigE·DirectShow와 인증이 필요한 RTSP·ONVIF를 열어 봅니다. FFmpeg 시각과 사진 순서, 케이블 분리 원인 기록과 재접속을 확인합니다.
- [ ] **V5·V7** 진행 중 중지 시 비준비 전송과 요청 정리 후 중지를 확인합니다. 백신·색인기를 켜고 목표 주기로 10분 이상 운전해 이동 충돌, 재검 수와 중복 집계를 확인합니다.
- [ ] **V8·V9** 평문 HTTP 검사 서버 주소와 HTTP 사진 주소를 각각 입력했을 때 두 서비스와 점검 명령이 거부하는지 확인합니다. 실제 PLC에서 하트비트, 기한과 EtherNet/IP 암시적 I/O 주기를 측정합니다. 설비망 방화벽, 포트 중복 점유와 시각 동기화를 확인합니다.
- [ ] **V11·V12** 한글과 공백이 있는 경로로 오프라인 설치하고 로그 회전, 업그레이드와 제거 후 자료 보존을 확인합니다. 프로세스 명령행·감사 이벤트·서비스 로그·상태 파일에 시험용 암호가 남지 않는지 확인합니다.
- [ ] **V13·V14** 실제 인증서와 한글 사진 경로로 MSVC 예제와 .NET 검사를 실행합니다. Windows 워크플로의 설치·중지·제거, 통합 시험, Windows 전용 시험과 SDK 결과를 기록합니다.
