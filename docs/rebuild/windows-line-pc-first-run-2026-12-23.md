# Windows 라인 PC 첫 실행 기록 (2026-12-23)

**이 저장소의 Windows 스크립트는 이날 처음으로 Windows에서 실행됐습니다.** 그 전의 기록은 모두 Linux 모의 시험이었습니다. 실행 환경은 GitHub 호스팅 실행기 `windows-latest`(Windows 빌드 26100, Windows PowerShell 5.1.26100, CPython 3.13.17)입니다. 작업은 [워크플로](../../.github/workflows/line-windows.yml)의 `line-pc` 작업 그대로이며, 공개 저장소의 `ci/win-line` 브랜치에 올린 압축 사본에서 실행했습니다.

찾은 결함은 15건입니다. **제품 결함이 5건(D1~D5)이며, 고치기 전에는 설치가 첫 확인에서 멈췄고 설치가 됐더라도 게이트웨이 서비스가 시작되지 않았을 것입니다.** 나머지 10건은 시험과 워크플로의 결함입니다. 단계를 없애거나 오류를 무시하는 설정은 넣지 않았습니다. 이 문서를 담은 커밋의 실행 번호는 문서에 적을 수 없으므로 작업 완료 보고에 적습니다.

## 1. 찾은 결함

번호 순서는 찾은 순서입니다. "제품"은 라인 PC에서 실제로 문제가 되는 결함이고, "시험"은 시험이나 워크플로만의 결함입니다.

| 번호 | 구분 | 위치 | Windows에서 나온 오류 | 원인 | 조치 |
|---|---|---|---|---|---|
| D1 | 제품 | `integrations/windows/install.ps1`의 `Assert-LineItem`(기준 커밋의 46행) | `System.InvalidCastException: Specified cast is not valid.` | `AceFlags`는 바이트 열거형입니다. Windows PowerShell 5.1은 두 바이트 열거형 값에 `-band`를 적용하지 못합니다. 모든 설치가 첫 접근 항목에서 멈췄습니다. | 두 값을 `[int]`로 바꾼 뒤 비교합니다. |
| D2 | 제품 | `integrations/gateway/line_platform.py`의 `_ACL` 조회 | D1과 같은 식 | D1과 같습니다. 이 조회는 `key.env`와 `camera.env`를 확인하므로 두 서비스가 자기 비밀 파일을 거부했을 것입니다. D1을 고칠 때 함께 찾아 따로 실패시켜 보지는 않았습니다. | D1과 같습니다. |
| D3 | 제품 | `install.ps1`의 기본 Python 확인, `line_platform.py`의 `require_python` | `다른 계정이 경로를 변경할 수 있습니다. C:\Program Files\Line Test Python` | Program Files 아래의 모든 폴더는 TrustedInstaller의 모든 권한을 상속합니다. 이 계정을 상위 폴더에서만 허용했기 때문에 설명서가 권하는 모든 사용자용 Python도 거부했습니다. 상속 전용 CREATOR OWNER 항목도 서비스 쪽에서 거부했습니다. | 2절에 적었습니다. |
| D4 | 제품 | `line_platform.py`의 `PowerSession.sleep_time` | `AttributeError: function 'QueryInterruptTime' not found` | `kernel32.dll`은 이 함수를 내보내지 않습니다. 게이트웨이 서비스는 PLC에 연결하기 전에 끝났을 것입니다. | 두 시계 함수를 모두 `kernelbase.dll`에서 부릅니다. |
| D5 | 제품 | `line_platform.py`의 `_powershell` | `... but the module could not be loaded. For more information, run 'Import-Module Microsoft.PowerShell.Security'.` 화면에는 `키 파일의 접근 권한을 확인하십시오`로 나옵니다. | PowerShell 7 창은 자기 모듈 경로(`PSModulePath`)를 실행한 프로그램에 넘깁니다. 그 값을 물려받은 5.1은 `Get-Acl`을 불러오지 못합니다. PowerShell 7 창에서 점검 명령을 실행하면 정상 키 파일도 거부됩니다. | Windows에 포함된 모듈 폴더만 지정해 5.1을 실행합니다. |
| D6 | 시험 | `integrations/tests/conftest.py` | 새 임시 폴더의 접근 목록에 `S-1-3-4 flags=3 mask=1F01FF` | Python 3.13은 `0o700`으로 만든 폴더에 상속을 끊은 별도 목록과 OWNER RIGHTS 항목을 넣습니다. pytest의 임시 폴더가 모두 여기에 해당해 제품의 경로 검사를 통과할 수 없습니다. | Windows에서는 임시 폴더가 상태 폴더의 권한을 상속하게 합니다. 제품의 검사 기준은 바꾸지 않았습니다. |
| D7 | 시험 | 워크플로의 C++ 단계 | `ModuleNotFoundError: No module named 'gateway'` | `test_client.py`에 게이트웨이를 쓰는 시험이 추가됐지만 이 단계의 `PYTHONPATH`에는 `integrations\python`만 있었습니다. | `integrations\gateway`를 추가했습니다. |
| D8 | 시험 | `integrations/tests/windows_services.ps1`의 거부 시험 | 오류 없음. 시험이 엉뚱한 이유로 통과할 수 있었습니다. | D3 때문에 Program Files 아래의 폴더는 시험이 준 권한이 없어도 거부됐습니다. 실행 51113995684의 임시 진단에서 권한을 주지 않은 폴더도 같은 문구로 거부된 것을 확인했습니다. | 거부 문구에 계정 SID를 넣고, 시험은 자기가 권한을 준 `S-1-5-11`이 적혔는지 확인합니다. |
| D9 | 시험 | `integrations/tests/test_mqtt_output.py::test_mqtt_transport_and_secret_rules[False]` | `assert ('fail' == 'pass')` | Linux 규칙을 흉내 내는 쪽입니다. Windows에서는 `chmod(0o600)`이 파일 모드를 바꾸지 않습니다. | Windows에서는 이유를 적고 건너뜁니다. 같은 시험의 Windows 쪽(`[True]`)은 실행합니다. |
| D10 | 시험 | `integrations/tests/test_crosscheck_line_2026_12_20.py::test_latest_for_part_after_wrong_echo` 2건 | `assert 3 == 1` | 시험 주소의 `localhost`는 먼저 `::1`로 연결합니다. 듣는 곳이 없을 때 Windows는 약 2초 동안 다시 시도한 뒤 `127.0.0.1`로 넘어가므로, 응답 기한이 지나 재검이 됐습니다. | 시험용 주소를 `localhost` 대신 서버가 실제로 쓰는 주소로 바꿨습니다. |
| D11 | 시험 | `integrations/tests/test_windows_scripts.py::test_both_queries_read_the_same_access_list`(이번에 추가한 시험) | 두 목록의 항목 순서가 다름 | `Get-Acl`은 프로세스 내부 조회와 다른 순서로 항목을 돌려줍니다. 허용 항목끼리의 순서는 판단에 영향이 없습니다. | 정렬한 뒤 비교합니다. |
| D12 | 시험 | `integrations/tests/test_doctor.py`의 `test_plc_states_from_the_gateway_status_file`과 `test_signed_opc_ua_files_are_verified_before_the_start` | `assert not True` | 점검을 여러 번 되풀이하는 동안 처음에 쓴 상태 파일이 5초보다 오래됐습니다. Windows에서는 점검마다 PowerShell을 시작해 더 걸립니다. 코드를 읽고 추정한 원인이며, 고친 뒤 통과했습니다. | 처음에는 한 시험만 고쳤고 다음 실행에서 두 번째 시험이 실패했습니다. 이제 Windows에서는 실행 중인 서비스처럼 점검 직전에 상태 파일을 갱신합니다. 오래된 상태로 쓴 파일은 그대로 둡니다. |
| D13 | 시험 | `integrations/tests/linesim.py`의 게이트웨이 종료. `test_rc1_commissioning_notifications_are_distinguishable_from_production`에서 발견 | `TimeoutError` | Windows의 SIGTERM은 프로세스를 즉시 끝냅니다. 마지막 결과가 발신함에 저장되기 전에 끝났습니다. 실제 서비스는 중지 이벤트로 요청합니다. | 시험도 Windows에서 중지를 요청하고 끝나기를 기다립니다. 강제 종료 시험은 그대로 강제 종료합니다. |
| D14 | 시험 | `integrations/tests/linesim.py`의 `FaultProxy._accept`. `test_faults.py::test_gateway_sigkill_mid_part_then_restart[modbus-server]`에서 발견 | `assert 'recheck' == 'pass'`(부품 3 또는 4) | 게이트웨이가 꺼져 있는 동안 중계기의 연결 시도가 약 2초씩 남았습니다. PLC가 이미 포기한 연결의 `trigger=0`이 새 게이트웨이에 뒤늦게 전달됐습니다. 로그에 `abandoned (trigger=0 live=True)`가 있고 두 연결의 거래 번호가 섞여 있습니다. 게이트웨이가 재검으로 답한 것은 맞는 동작입니다. | Windows에서 중계기의 연결 시도를 0.25초로 제한합니다. |
| D15 | 시험 | 워크플로의 C++ 단계 | `PermissionError: 사진 파일의 소유자 또는 접근 권한이 올바르지 않습니다.` | D7을 고친 뒤 드러났습니다. 이 단계의 pytest가 사용자 임시 폴더를 써서 게이트웨이가 사진을 거부했습니다. | 앞 단계와 같이 상태 폴더 아래를 임시 폴더로 씁니다. |

D14는 연결 거부를 일부러 늦춘 다른 환경에서 가끔만 재현됐습니다. 고치지 않은 코드도 8번 연속 통과한 적이 있어 그 재현은 증거로 쓰지 않습니다. Windows에서는 고치기 전에 실행 51133026976에서 9번 모두 실패했고, 고친 뒤 실행 51143672889와 51149809121에서 통과했습니다.

바이트 순서 표시(BOM)는 세 스크립트 모두 맞았습니다. `install.ps1`과 `uninstall.ps1`에는 있고, `windows_services.ps1`에는 없지만 ASCII 문자만 있습니다.

## 2. 허용 계정과 권한 기준에서 바뀐 것

바뀐 것은 하나입니다. **기본 Python 설치 폴더와 그 안의 `python.exe`, `python313.dll`, `Lib`, `DLLs`에 TrustedInstaller를 허용합니다.** 근거는 Program Files 아래에 새로 만든 폴더의 접근 목록입니다(실행 51113995684).

```
C:\Program Files\Line Diagnose owner=S-1-5-32-544
  AccessAllowed flags=16 mask=1F01FF S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464
  AccessAllowed flags=26 mask=10000000 S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464
  AccessAllowed flags=16 mask=1F01FF S-1-5-18
  AccessAllowed flags=27 mask=10000000 S-1-5-18
  AccessAllowed flags=16 mask=1F01FF S-1-5-32-544
  AccessAllowed flags=27 mask=10000000 S-1-5-32-544
  AccessAllowed flags=16 mask=1200A9 S-1-5-32-545
  AccessAllowed flags=27 mask=A0000000 S-1-5-32-545
  AccessAllowed flags=27 mask=10000000 S-1-3-0
  AccessAllowed flags=16 mask=1200A9 S-1-15-2-1
  AccessAllowed flags=27 mask=A0000000 S-1-15-2-1
  AccessAllowed flags=16 mask=1200A9 S-1-15-2-2
  AccessAllowed flags=27 mask=A0000000 S-1-15-2-2
```

- TrustedInstaller(`S-1-5-80-956008885-...`)는 Windows 구성 요소를 관리하는 계정이며 Program Files 자체에도 같은 권한이 있습니다.
- 설치 프로그램이 만드는 프로그램 폴더, 가상 환경, 설정 폴더, `key.env`, 상태 폴더에는 이 예외를 **적용하지 않습니다**.
- 쓰기로 보는 권한 비트(상위 폴더 `0xD0040`, 대상 `0xD0156`)는 그대로입니다.
- **상속 전용 항목**은 그 폴더가 아니라 나중에 만들 하위 항목에 적용됩니다. 상위 폴더에서는 전과 같이 건너뜁니다. 대상 폴더에서는 `install.ps1`이 전에는 건너뛰었지만 이제 서비스 쪽과 같이 거부합니다. 예외는 기본 Python의 CREATOR OWNER(`S-1-3-0`) 하나입니다. 하위 항목을 만든 계정을 뜻하는데, 같은 검사가 허용 계정 외에는 하위 항목을 만들 수 없음을 확인합니다.
- `-Shallow`로 확인하는 폴더의 하위 항목은 다음과 같이 확인합니다. 기본 Python은 `python.exe`, `python313.dll`, `Lib`, `DLLs`를 각각 확인합니다. `Lib`과 `DLLs` 안의 파일은 하나씩 확인하지 않습니다. 이 점은 전과 같습니다. 두 폴더의 상속 전용 항목은 이제 설치할 때도 확인합니다.

**거부를 증명하는 시험**

| 무엇을 거부하는가 | 어디서 확인하는가 |
|---|---|
| Authenticated Users가 쓸 수 있는 빈 Python 폴더 | `windows_services.ps1`, 실제 설치 스크립트 |
| 허용되는 것과 같은 Python에서 `Lib`에 쓰기, `python.exe`에 수정, 폴더에 상속 전용 쓰기를 하나씩 준 경우 | `windows_services.ps1` |
| 설정 폴더, `site.toml`, `state\spool`에 수정 권한을 하나씩 준 경우 | `windows_services.ps1`, 두 번째 설치 직전 |
| 폴더 9종에 대한 설치 프로그램과 서비스의 판단 일치. TrustedInstaller 권한은 기본 Python에서만 통과 | `test_windows_scripts.py::test_installer_and_services_judge_real_folders_alike`(Windows 전용) |
| 같은 규칙의 모의 항목 | `test_windows_scripts.py::test_the_servicing_account_counts_only_for_the_installed_python`(Linux에서도 실행) |

접근 규칙은 두 곳에 있습니다. `install.ps1`은 Python을 믿기 전에 확인해야 하므로 Python 코드를 부를 수 없습니다. 대신 `test_windows_scripts.py`가 계정과 권한 비트를 Linux에서 비교하고, Windows에서는 실제 폴더로 두 구현의 답을 비교합니다. `_ACL` 조회와 프로세스 내부 조회가 같은 목록을 읽는지도 Windows에서 비교합니다.

## 3. Linux에서 같은 실수를 막는 검사

`integrations/tests/test_windows_scripts.py`가 모든 `.ps1`과 게이트웨이의 `.py`, 워크플로에 든 PowerShell을 읽습니다. 바이트 열거형에 숫자 변환 없이 비트 연산자를 쓰거나, 한글이 있는 스크립트에 BOM이 없거나, 두 접근 규칙의 계정과 권한 비트가 다르면 실패합니다. D1의 원래 식을 실제로 찾아내는지도 확인합니다. D4와 D5 같은 결함은 글자만 읽어서 알 수 없으므로 Linux 검사를 만들지 않았습니다.

## 4. 새로 확인한 동작

`windows_services.ps1`에 다음을 추가했습니다. 모두 전에는 Windows에서 실행한 적이 없습니다.

- 업그레이드: 서비스가 남긴 파일이 있는 설정 폴더 위에 새 프로그램 폴더로 다시 설치하고, `site.toml`이 그대로인지와 서비스가 새 폴더를 가리키는지 확인합니다.
- 시운전 전환: 시운전 도구의 서비스 제어 명령으로 게이트웨이를 시운전 모드로 다시 시작하고 운영 모드로 되돌립니다. 게이트웨이 로그로 모드를 확인합니다.

## 5. 서버 패키지가 없는 Windows에서의 시험 파일 6개

| 파일 | Windows에서 | 이유 |
|---|---|---|
| `test_doctor.py`, `test_commission.py`, `test_review_commission_2026_12_19.py`, `test_review_line_windows_2026_12_18.py` | 수집하고 실행합니다. | 서버 모듈은 `os.name != "nt"`일 때만 불러옵니다. 실제 서버를 띄우는 시험 1건만 이유(`Linux inspection server`)와 함께 건너뜁니다. |
| `test_replay.py` | 수집하지 않습니다(`conftest.py`). | 검사 서버의 재전송 처리만 확인합니다. 라인 PC의 코드를 부르지 않습니다. |
| `test_soak.py` | 수집하지 않습니다(`conftest.py`). | 실제 검사 서버를 같은 프로세스에서 띄웁니다. 라인 PC 쪽에서 지키는 것은 "답에 읽은 부품 코드가 없으면 합격을 쓰지 않는다"인데, 같은 규칙을 `test_client.py::test_the_gateway_writes_a_pass_only_for_the_part_the_answer_names`와 `test_crosscheck_line_2026_12_20.py::test_latest_for_part_after_wrong_echo`가 Windows에서 확인합니다. |

이 구분은 처음부터 있었고 Windows에서 수집 오류는 없었습니다. 두 파일을 제외한 사실이 결과에 보이지 않던 점만 고쳐, 이제 시험 요약에 이유와 함께 적힙니다.

## 6. 실행 기록

| 실행 | 내용 | `line-pc` | `integrations`(Linux) |
|---|---|---|---|
| 51110265127, 51110240412 | 조정자의 실행: 기준 트리와 통합 트리 | 실패, 설치 단계(D1) | 수집 오류 |
| 51112710516 | 조정자의 진단 | 진단 작업 | 없음 |
| 51113995684 | D1만 고침, 뒤 단계를 계속 실행하는 임시 설정 | 실패. 설치 단계는 D3, pytest는 상태 폴더가 없어 2건 실패(D4)·147건 통과·42건 건너뜀·405건 오류, C++는 빌드 성공 후 D7 | 1건 실패, 557건 통과, 45건 건너뜀 |
| 51120423637 | D2~D8을 고침, C++는 임시로 제외 | 설치 단계 통과(86초). pytest 53건 실패·511건 통과·43건 건너뜀·3건 오류. 56건 중 53건이 D5, 나머지가 D9와 D10 | 1건 실패, 569건 통과, 47건 건너뜀 |
| 51126098362 | D9, D10과 거부 시험, 시운전 전환 추가 | 설치 단계 통과. pytest 4건 실패(D11~D14)·562건 통과·44건 건너뜀. C++ 단계는 실행되지 않음 | 1건 실패, 569건 통과, 47건 건너뜀 |
| 51133026976 | D11~D13을 고침, 재시작 시험을 8번 되풀이하는 임시 단계 | 설치 단계 통과. pytest 1건 실패(D14)·565건 통과·44건 건너뜀. 되풀이 8번 모두 같은 1건 실패·15건 통과. C++ 빌드 성공, 1건 실패(D15)·3건 통과 | 1건 실패, 569건 통과, 47건 건너뜀 |
| 51143672889 | D14, D15를 고침, 임시 단계 없음 | 실패. 설치 단계 통과. pytest 2건 실패(D12의 두 번째 시험과 아래의 MQTT 대조)·564건 통과·44건 건너뜀. C++ 단계는 실행되지 않음 | 1건 실패, 569건 통과, 47건 건너뜀 |
| 51149809121 | D12를 시험 준비 코드에서 고침, MQTT 시운전 시험을 16번 되풀이하는 임시 단계 | **전체 통과.** pytest 566건 통과·44건 건너뜀, 되풀이 16번 모두 통과, C++ 4건 통과 | 1건 실패, 569건 통과, 47건 건너뜀 |
| 51562881632 (2026-12-24) | 라인 쪽 승인 커밋 `ea5d16ef6`을 병합한 커밋 `bd04f8862`, 임시 단계 없음 | **전체 통과.** pytest 566건 통과·44건 건너뜀, C++ 4건 통과 | **전체 통과.** 570건 통과, 47건 건너뜀. 아래의 `test_soak.py` 실패는 병합한 커밋에서 고쳐졌음 |

Windows에서 건너뛴 44건의 이유는 네 가지입니다. 교차 확인용 패키지나 프로그램이 없는 환경, 카메라 생산자·FFmpeg·MediaMTX·휠 폴더가 없는 환경, Linux에만 있는 기능(`timedatectl`, 파일 모드, 검사 서버), 보호된 위치에 설치한 카메라 생산자가 필요한 구성 확인입니다.

Linux의 실패 1건은 여섯 번 모두 `integrations/tests/test_soak.py::test_code_pass_requires_the_http_response_to_echo_the_identity`입니다(합격이어야 할 답이 재검). 이 작업의 기준 커밋에도 있던 실패이며 Windows와 관계가 없고, 이 작업의 변경 범위 밖이라 고치지 않았습니다.

### 원인을 확정하지 못했던 실패 1건

`integrations/tests/test_commission.py::test_commission_with_broker`가 실행 51143672889에서 한 번 실패했고, 당시에는 원인을 확정하지 못했습니다. 원인은 9절에 있습니다.

## 7. 호스팅 실행기로 증명할 수 없는 것

- **재부팅**: 자동 시작, 빠른 시작을 끈 뒤의 첫 부팅, 업데이트 재시작, Windows 종료 시 대기 시간.
- **절전과 복귀**: 시계 함수가 깨어 있는 동안 안정적인 것까지만 확인했습니다.
- **두 번째 PC**: 다른 PC의 PLC와 검사 서버, 방화벽, 실제 인증서 배포.
- **실제 장치**: 카메라, GenTL 생산자, FFmpeg의 DirectShow 입력, PLC. 수집기는 빈 생산자 파일로 시작해 카메라를 열지 못한 상태를 기록하는 것까지 확인했습니다.
- **도메인 계정과 그룹 정책**: 서비스 로그온 권한을 제한하는 정책, 스크립트 서명 정책, 한국어 Windows.
- **Windows 10·11 데스크톱 판**: 실행기는 Windows Server입니다.
- **설치 프로그램으로 설치한 Python**: 실행기의 도구 캐시에 있는 Python을 Program Files로 복사하고 소유자를 Administrators로 바꿔 사용했습니다. python.org 설치 프로그램이 만든 접근 목록은 확인하지 않았습니다.
- **일반 계정으로 로그인한 상태**: 접근 목록에 따른 거부만 확인했습니다. 일반 계정으로 로그인해 파일을 바꿔 보지는 않았습니다.

## 8. 설명서와 문서에서 맞지 않게 된 문장

이 작업에서는 고치지 않았습니다.

| 파일 | 문장 | 지금 사실 |
|---|---|---|
| `docs/manual/line-connection.md` 2절 첫 문단 | "Windows 서비스와 장치 연결은 아직 실기 검증 전입니다." | 서비스 설치·시작·중지·제거는 호스팅 Windows에서 확인했습니다. 장치 연결은 여전히 확인 전입니다. |
| `docs/rebuild/line-windows.md` "상위 폴더에 적용하는 기준" | "보호 대상의 소유자는 Administrators, SYSTEM 또는 서비스 SID여야 합니다. 상위 폴더에는 Windows가 관리하는 TrustedInstaller도 허용합니다." | 기본 Python 설치 폴더에도 TrustedInstaller를 허용합니다(2절). |
| `docs/rebuild/line-windows.md` "2차 시험 기록" 마지막 문단 | "이 두 항목은 아직 Windows에서 실행하지 않았습니다." | 두 항목 모두 실행했습니다. |
| `docs/rebuild/line-windows.md` "1차 검증 범위" | "실제 Windows 서비스 관리자의 호출 규약과 계정 권한, NTFS 핸들·소유자·연결 지점" 미검증, "수동 실행으로 정의했으며 실행 결과가 없습니다." | 이 기록의 실행으로 확인했습니다. 부팅, 절전, 실제 카메라와 PLC는 여전히 미검증입니다. |

## 9. 우연히 실패하던 시험의 원인 (2026-12-25)

호스팅 Windows 작업에서 네 시험이 가끔 실패했습니다. 시각을 기록하는 임시 코드로 같은 시험을 조용한 PC, 디스크가 바쁜 PC, 프로세서가 바쁜 PC에서 40번씩 되풀이했습니다(실행 51686394516). 추적 코드와 되풀이 단계는 최종 커밋에 없습니다.

| 시험 | 원인 | 보인 증거 | 고친 곳 |
|---|---|---|---|
| `test_commission_with_broker` | 알림 대기열이 알림 하나를 저장하는 데 0.66~1.68초가 걸려 알림이 지연 알림(`late=true`)으로 발행되었고, 시운전 도구가 이를 "MQTT 알림이 PLC 결과와 다르다"고 적었습니다. | 조용한 PC의 기준 부품 1: 저장 0.662초 | 제품의 시운전 도구 |
| `test_commission_with_broker` | 카메라 시각 확인에 쓴 트리거 횟수를 시험이 10회로 고정했습니다. 실제 횟수는 11회와 12회였습니다. | 바쁜 프로세서, 되풀이 18과 20 | 시험 |
| `test_two_frames…[opcua-server]`, `test_server_slow…[opcua-server]` | 게이트웨이의 PLC 주기가 스풀 파일 작업에서 멈췄습니다. 그동안 하트비트와 부품 처리가 함께 멈춥니다. | 확인 단계 2.249초와 2.55초, 대기 단계 1.85초와 2.02초 | 시험은 증거가 있을 때만 다시 시도. 제품은 멈춘 시간을 상태와 로그에 남김 |
| 같은 두 시험 | 수집기가 `armed.json`을 읽는 순간에 게이트웨이가 이 파일을 바꾸지 못했습니다(WinError 5). | 바쁜 프로세서, 되풀이 18과 10 | 제품: 최대 0.1초 동안 다시 시도 |
| 장애 시험표 전체(부품 제한 시간 1초일 때) | 부품의 기록이 사진을 요청하기 전과 결과를 내보내기 전에 한 번씩 디스크에 저장되어야 합니다. 이 저장이 부품의 시간을 다 썼습니다. | 저장 시간이 조용한 PC에서 최대 1.6초, 디스크가 바쁜 PC에서 최대 5.9초(실행 51705253115). 디스크가 바쁠 때 160번 중 160번 실패 | 시험: 부품 제한 시간 3초. 제품: 저장에 걸린 시간을 상태에 남기고, 점검 명령과 시운전이 검사 서버가 아니라 디스크를 원인으로 안내 |
| `test_commission_each_family`(모든 연결 방식) | 게이트웨이의 PLC 주기가 멈춰, 하트비트 정지 항목에서 감시 시간 안에 "검사 중" 상태를 알리지 못했습니다. | 실패한 작업의 기록: 부품 4의 하트비트가 멈춘 채 상태가 "대기, 오류 1"이고 0.3초 통신이 두 번 응답하지 않음 | 제품: PLC 주기가 상태 파일과 로그의 저장을 기다리지 않음. 시운전 기록이 디스크가 아니라 실제 원인을 안내 |
| `test_a_photo_another_program_holds_costs_that_part_only[held]` | 사진 파일을 잡아 두는 시험용 프로그램이 `armed.json`의 교체 거부를 사진의 거부로 셌습니다. 그 뒤로 사진을 잡아 두지 않아 두 부품이 모두 합격이 되었습니다. | 실패 기록의 거부된 파일이 사진이 아니라 `.armed.json.tmp`임 | 시험: 사진의 거부만 셈. `armed.json`이 먼저 거부되는 경우를 추가 |
| 시운전 시험(Linux) | 시운전 도구가 자체 제한 시간이 되면 PLC 읽기를 도중에 끊었습니다. 늦게 온 응답이 다음 읽기의 응답으로 쓰였습니다. | 실행 51759505533의 통신 라이브러리 기록 | 제품의 시운전 도구: 제한 시간을 읽기와 읽기 사이에서만 확인 |
| 그 밖의 시험 | 정해진 시간만 기다린 뒤 결과를 확인했습니다. | 파일 이름 변경과 로그를 일부러 늦춘 실행 | 시험: 시간이 아니라 조건을 기다림. 기대 결과는 그대로 |

`test_server_unavailable_503_is_recheck[melsec-3e]`의 실패는 그 실행의 로그에 부품 기록이 없어 원인을 확정하지 못했습니다. 같은 프로토콜이 다른 실행에서 스풀 파일 작업 때문에 2.48초 멈춘 적이 있어 위의 원인과 맞습니다.

### 라인에 전달되는 값

라인에 전달되는 값은 한 경우에만 바뀌었습니다. 서버가 기한 안에 불합격으로 답했지만 그 기록이 기한까지 디스크에 저장되지 않은 부품입니다. 전에는 PLC가 먼저 재검(오류 3)을 읽을 수 있었고, 이제는 처음부터 불합격(오류 0)을 읽습니다. 합격으로 바뀐 경우는 없으며, 이유가 있어 재검이던 부품은 계속 재검입니다. 0.1초 안에 끝나는 파일 충돌만 부품의 원래 판정으로 이어집니다.
