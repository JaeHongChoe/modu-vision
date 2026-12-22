# 라인 연결

카메라와 PLC를 검사 서버에 연결하는 절차입니다. 라인 PC에서 두 프로그램이 실행됩니다.

- **카메라 수집기**: 카메라에서 부품마다 사진 한 장을 받아 스풀 폴더에 둡니다.
- **PLC 게이트웨이**: PLC와 통신하며, 부품이 들어오면 그 부품의 사진을 라인 키로 검사 서버에 보내고 결과를 PLC에 씁니다.

**이 버전은 라인에 불합격과 재검만 내보내고, 합격은 내보내지 않습니다.** 모델이 합격으로 판정한 부품은 사유 `capture_unproven`으로 재검입니다. 사진이 바로 그 트리거의 부품을 촬영한 것인지 증명할 수 있는 카메라 연결이 아직 없기 때문입니다. 사진이 한 장씩 밀리거나 이전 장면이 도착해도 파일 시각, 도착 시각, 촬영 번호로는 구별되지 않는 경우가 있습니다. 불량 부품이 앞 부품의 사진으로 합격하는 일을 막기 위해 사람이 재검합니다.

통신 단절, 시간 초과, 사진 없음, 사진 두 장, 알 수 없는 응답도 모두 재검입니다. 두 프로그램은 판정을 만들지 않습니다.

라인의 자동 합격은 이후 버전에서 다음 두 가지를 갖춘 뒤에 지원합니다. 지금 버전의 설정으로는 켤 수 없습니다.

- 카메라가 사진마다 PLC가 낸 트리거의 발생 번호를 표시하는 장치
- 그 장치와 PLC를 실물로 연결해 사진 누락, 지연, 중복, 재시작을 시험한 기록

[모의 장치 실행 절차](#모의-장치로-먼저-확인하기)로 실물 장비 없이 먼저 확인할 수 있습니다. Linux 절차와 명령은 개발 서버에서 시뮬레이터(PLC, 가짜 GigE 카메라, RTSP 서버)로 확인했습니다. 실물 PLC와 실물 카메라로 확인한 항목은 아직 없습니다. 현장에서 확인할 항목은 [9절](#9-현장-반나절-점검)에 있습니다.

## 1. 지원 범위

| 구분 | 지원 |
| --- | --- |
| 라인 PC | Windows 10/11 x64, 일반 CPython 3.13 또는 Linux x86_64, glibc 2.34 이상(Ubuntu 22.04, Debian 12, RHEL 9 이상), Python 3.13 |
| PLC | Modbus TCP(게이트웨이가 서버 또는 클라이언트), OPC UA(게이트웨이가 서버, 익명 또는 서명·암호화), MELSEC MC 프로토콜 3E(바이너리, ASCII), LS ELECTRIC XGT FEnet, EtherNet/IP 명시적 메시지(Logix 태그), EtherNet/IP 암시적 I/O(클래스 1, 게이트웨이가 어댑터) |
| 카메라 | GenICam(GigE Vision, USB3 Vision; GenTL 생산자 필요), RTSP, ONVIF(RTSP 주소 조회), UVC(Windows DirectShow, Linux Video4Linux2) |
| 트리거 | 하드웨어, 소프트웨어(GenICam), 자유 촬영 |

| 사진을 받는 방법 | 모델이 합격으로 판정한 부품 | 모델이 불합격으로 판정한 부품 |
| --- | --- | --- |
| GenICam, 하드웨어 트리거 | 재검(`capture_unproven`) | 불합격 |
| GenICam, 소프트웨어 트리거 | 재검(`capture_unproven`) | 불합격 |
| GenICam, RTSP, ONVIF, UVC, 자유 촬영 | 재검(`capture_unproven`) | 불합격 |
| `image` 사진 파일 | 재검(`capture_unproven`) | 불합격 |
| 시운전 중의 모든 방식 | 재검(`capture_unproven`) | 불합격 |

이 표는 서버가 응답을 다시 보낼 때와 부품 코드를 함께 쓸 때도 같습니다. 합격 부품이 재검으로 쌓이므로 재검 인력과 자리를 준비하십시오.

**라인 사진을 확인한 기록은 자동 합격을 여는 근거로 세지 않습니다.** 게이트웨이가 보낸 사진에서 사람이 양품이나 불량을 확인해도 확인한 양품과 잡아낸 불량의 수는 늘지 않습니다. 모델이 합격으로 본 사진에서 불량을 확인하면 놓친 불량(미검)으로 셉니다. 사진과 부품이 서로 다를 수 있기 때문입니다.

**불합격의 부품 번호도 증명된 것은 아닙니다.** 사진이 밀리면 불량을 촬영한 사진이 다른 부품의 불합격으로 나갈 수 있습니다. 불합격이 나오면 그 부품과 앞뒤 부품을 함께 확인하십시오.

게이트웨이와 수집기는 같은 컴퓨터에서 실행해야 합니다. 두 프로그램이 같은 단조 시계로 부품과 사진의 시각을 비교합니다.

## 2. 설치

Windows에서는 다음 절차를 따르십시오. 검사 서버는 Linux에서 운영합니다. Windows 서비스와 장치 연결은 아직 실기 검증 전입니다. 생산에 투입하기 전에 8절과 9절의 시운전을 마치십시오.

### Windows 10/11 x64

**설치 준비**

설비를 정지한 뒤 **빠른 시작을 끄고 PC를 다시 시작하십시오.** 제어판의 전원 옵션에서 **전원 단추 작동 설정 → 현재 사용할 수 없는 설정 변경 → 빠른 시작 켜기**를 해제하고 저장합니다. 이 항목이 없으면 관리자 권한의 Windows PowerShell에서 다음 명령으로 빠른 시작을 끄고 다시 시작합니다. 최대 절전이나 절전 모드로 자동 전환되지 않도록 전원 관리 옵션도 조정하십시오.

```powershell
$power = 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power'
New-ItemProperty -LiteralPath $power -Name HiberbootEnabled -PropertyType DWord -Value 0 -Force
```

점검 명령과 두 서비스는 이 값이 0인지 확인합니다. 빠른 시작이 켜져 있거나 값을 읽지 못하면 점검에 실패하고 서비스를 시작하지 않습니다.

일반 CPython 3.13 x64 설치 화면에서 **모든 사용자용 설치**를 선택하고 기본 위치인 `%ProgramFiles%\Python313`을 유지합니다. 개인 프로필이나 일반 계정이 수정할 수 있는 폴더는 사용하지 마십시오. 서비스의 가상 환경도 기본 Python의 실행 파일, 표준 라이브러리와 DLL을 사용합니다. 인터넷에 연결된 같은 사양의 준비용 PC에서 배포본 최상위 폴더를 열고 PowerShell로 휠 19개를 받습니다.

```powershell
$python = Join-Path $env:ProgramFiles 'Python313\python.exe'
& $python -m pip download --only-binary=:all: --require-hashes -r .\integrations\gateway\constraints-windows-py313.txt -d .\wheels
```

배포본과 `wheels` 폴더를 라인 PC에 옮깁니다. 관리자 권한으로 64비트 Windows PowerShell 5.1을 열고 배포본 최상위 폴더에서 실행합니다. 승인된 스크립트만 실행하는 설비에서는 설치 담당자가 먼저 서명해야 합니다.

```powershell
$python = Join-Path $env:ProgramFiles 'Python313\python.exe'
$dest = Join-Path $env:ProgramFiles 'Modu Line'
$cfg = Join-Path $env:ProgramData 'modu-line'
.\integrations\windows\install.ps1 -Python $python -Wheels (Resolve-Path .\wheels).Path -Destination $dest
```

설치 프로그램은 지정한 Python을 실행하기 전에 설치 경로의 소유자와 접근 권한을 확인합니다. 생성한 가상 환경의 `pyvenv.cfg`에서 `home`이 기본 설치 폴더인지 확인한 뒤 해시가 일치하는 휠만 설치하고 두 서비스를 자동 시작으로 등록합니다. 등록 직후에는 서비스를 시작하지 않습니다. 설정을 마칠 때까지 PC를 다시 시작하지 마십시오. 게이트웨이는 `NT SERVICE\ModuLine`, 수집기는 `NT SERVICE\ModuCollector` 가상 계정으로 실행됩니다. 계정 암호를 따로 설정하지 않습니다.

**설정과 키 보호**

- `%PROGRAMDATA%\modu-line`의 `site.toml`과 `camera.toml`을 3절과 4절에 따라 수정합니다. 설치 프로그램이 스풀과 상태 파일 경로를 지정합니다. 검사 서버 주소, CA 인증서와 카메라 생산자 경로 등 예시의 나머지 값도 현장에 맞게 바꾸십시오. 운영 체제 신뢰 저장소를 쓰려면 `certificate` 줄을 삭제합니다.
- Windows에서는 검사 서버 주소(`inference_url`)에 **HTTPS**를 사용합니다. 사진은 보호된 스풀이나 `{trigger}`가 파일 이름에 포함된 로컬 절대 경로(`image`)로 전달합니다. 평문 HTTP 검사 서버 주소나 HTTP·HTTPS 사진 주소를 입력하면 점검이 실패하고 두 서비스 모두 시작하지 않습니다. 수집기도 시작할 때 `camera.toml`과 같은 폴더의 `site.toml`에서 주소를 확인합니다.
- 모든 설정과 암호 파일을 **UTF-8**로 저장합니다. 첫머리에 BOM이 있어도 읽을 수 있습니다. TOML에서는 역슬래시가 그대로 유지되도록 작은따옴표로 경로를 묶거나 슬래시를 사용합니다. 환경 변수는 자동으로 치환되지 않습니다. 스풀은 같은 PC의 로컬 NTFS 폴더로 지정합니다. 서비스가 쓸 수 있는 기본 폴더는 `$cfg\state`입니다.
- 관리자 권한의 편집기로 `key.env`에 `MODU_LINE_KEY=` 뒤에 프로젝트에서 발급받은 키를 넣습니다. 서명·암호화 OPC UA에는 별도 줄에 `MODU_LINE_PLC_PASSWORD=`와 암호를 넣습니다. 6.3절의 인증서와 개인 키는 설정 폴더 아래에 두고 실제 Windows 경로를 지정합니다. 카메라 암호가 필요하면 `camera.env`에 `MODU_CAMERA_PASSWORD=` 뒤에 암호를 넣습니다. 키와 암호를 명령행에 입력하지 마십시오.
- 설치 프로그램은 폴더마다 상위 권한 상속을 끊고 관리자 그룹과 SYSTEM에 모든 권한을 부여합니다. `key.env`는 게이트웨이만, `camera.env`는 수집기만 추가로 읽을 수 있습니다. 두 파일에는 설정 폴더의 공통 권한을 복원하지 마십시오. OPC UA 개인 키는 `$cfg\opcua`에서 게이트웨이 권한만 추가로 상속받도록 합니다. 관리자 권한으로 저장한 뒤에도 파일을 교체하는 편집기에서는 소유자와 권한이 바뀔 수 있습니다. **속성 → 보안 → 고급**에서 확인하십시오.
- CA 파일은 `$cfg\certs`, 카메라 프로그램과 관련 DLL은 `$cfg\camera`, 두 서비스가 모두 수정할 수 있는 스풀은 `$cfg\state\spool`에 둡니다. 일반 계정에는 이 경로의 쓰기·삭제·권한 변경을 허용하지 마십시오. 다른 계정이 소유하거나 수정할 수 있는 사진은 검사하지 않습니다. 별도의 보호된 NTFS 볼륨을 사용해도 됩니다. 드라이브 루트까지 경로 교체 권한을 확인하며, 네트워크 경로와 연결 지점, 심볼릭 링크, 폴더에 탑재된 볼륨은 사용하지 않습니다. ProgramData에서 일반 사용자가 다른 폴더를 만들 수 있는 기본 권한은 그대로 둡니다.
- GenICam은 Windows x64용 GenTL 생산자(`.cti`)의 절대 경로를 `camera.producer`에 지정합니다. RTSP·ONVIF·UVC는 `-stats_enc_post`를 지원하는 FFmpeg 실행 파일의 절대 경로를 `camera.ffmpeg`에 지정합니다. UVC는 DirectShow를 지원해야 합니다. `ffmpeg.exe -list_devices true -f dshow -i dummy`로 표시되는 영상 장치 이름만 `camera.device`에 넣습니다. 비압축 픽셀 형식을 지정할 때만 `camera.input_format`을 사용합니다. 로그인하지 않은 상태에서도 서비스가 장치를 열 수 있는지 시험합니다.
- RTSP·ONVIF에는 카메라 전용 읽기 계정을 사용하고 주소에 암호를 적지 마십시오. 수집기는 인증 정보가 있는 스트림 주소를 FFmpeg의 표준 입력으로 전달합니다. FFmpeg는 `concat` 입력 형식과 `pipe` 프로토콜을 지원해야 합니다. 시험용 암호로 프로세스 생성 감사 기록과 카메라 연결 실패 기록에 암호가 남지 않는지 확인하십시오.
- PLC가 게이트웨이에 접속할 때는 설비망에서만 해당 TCP 포트와 암시적 I/O의 UDP 포트를 허용하십시오. `w32tm /query /status`로 시각 동기화 원본과 마지막 동기화 시각을 확인합니다. Windows의 `clock` 항목은 검사 서버와의 시각 차이를 확인합니다.

**점검과 서비스 운전**

같은 PowerShell 창에서 설비를 정지한 상태로 시작 전 점검을 실행합니다. 5절의 각 항목을 확인하고 실패 원인을 해결합니다. 점검 명령은 카메라와 PLC를 직접 열 수 있으므로 다른 시험 프로그램을 종료합니다.

```powershell
$exe = Join-Path $dest 'venv\Scripts\python.exe'
$doctor = Join-Path $dest 'gateway\doctor.py'
& $exe -X utf8 $doctor "$cfg\site.toml" --camera "$cfg\camera.toml" --before-start
```

점검 명령은 기본 Python과 가상 환경, **시스템 환경 변수 PATH**에 등록된 모든 폴더를 확인합니다. 일반 계정이 해당 폴더에 DLL을 넣으면 장치 프로그램이 이 파일을 불러올 수 있습니다. `config` 항목에 표시된 폴더의 소유자와 쓰기 권한을 확인하고, 사용하지 않는 경로는 시스템 PATH에서 제거하십시오. 변경 후 PC를 다시 시작해 점검을 반복합니다.

설정·인증서·스풀·카메라 프로그램의 소유자나 권한을 확인할 수 없으면 `config` 단계에서 중단합니다. 비밀 파일의 권한을 확인하지 못하면 `key-file` 단계에서 중단합니다. 두 경우 모두 서버와 PLC에 접속하기 전에 원인을 해결하십시오.

점검을 통과하면 수집기와 게이트웨이를 차례로 시작합니다. PLC가 연결되고 하트비트가 움직이면 다시 점검합니다.

```powershell
Start-Service ModuCollector
Start-Service ModuLine
Get-Service ModuCollector,ModuLine
& $exe -X utf8 $doctor "$cfg\site.toml" --camera "$cfg\camera.toml"
```

`services` 항목은 두 서비스가 모두 `Running`일 때 통과합니다. 하나라도 없거나 중지되면 종료 코드는 1입니다. `--before-start`는 이 항목만 생략합니다. 상태 파일과 `gateway.log`, `collector.log`는 `$cfg\state`에 있습니다. 서비스가 비정상 종료되면 첫 번째는 2초, 두 번째는 5초, 이후에는 30초 뒤 다시 시작합니다. 수집기를 사용하지 않고 `image`로 운전할 때는 수집기를 시작하지 말고 `Set-Service ModuCollector -StartupType Disabled`로 자동 시작을 끕니다. 두 점검 명령에서 `--camera`와 해당 경로를 빼면 게이트웨이만 점검합니다.

게이트웨이는 연결 직후 PLC에 비준비 상태를 보냅니다. 절전·최대 절전 진입이나 복귀를 감지하면 이전 요청을 무효화하고 서비스를 다시 시작합니다. 이전 부품 번호를 유지한 채 운전을 재개하지 마십시오. 해당 부품을 재검 대상으로 분리하고 PLC가 부품 번호를 0으로 되돌린 뒤 하트비트와 준비 상태를 확인합니다.

**업그레이드와 제거**

새 부품 투입을 중단하고 진행 중인 검사와 배출이 끝났는지 확인합니다. 다음 순서로 서비스를 중지합니다. 중지 중에는 게이트웨이가 비준비 상태를 보내고 진행 중인 요청을 정리할 때까지 기다립니다. Windows가 정상 종료 전에 서비스에 중지를 요청한 경우의 대기 한도는 게이트웨이 10분, 수집기 1분입니다. 전원 차단이나 최대 절전 시에는 정리 시간이 보장되지 않습니다. 작업 관리자에서 강제로 종료하지 마십시오.

```powershell
Stop-Service ModuLine
Stop-Service ModuCollector
.\integrations\windows\uninstall.ps1
```

제거 스크립트는 서비스 등록을 해제하며 프로그램, 설정, 사진과 로그는 보존합니다. 업그레이드할 때는 설정과 키를 접근 권한이 제한된 위치에 백업하고 새 배포본과 휠로 **새 설치 폴더**를 지정해 설치합니다. 이미 있는 `site.toml`, `camera.toml`, `key.env`, `camera.env`는 바꾸지 않고 그대로 두었다고 출력합니다. 설정을 예시로 되돌리려면 `install.ps1`에 `-ReplaceConfiguration`을 붙입니다. 이때 이전 파일은 같은 폴더에 `.before-`와 시각을 붙여 남기고 관리자만 읽을 수 있게 합니다. 여러 번 실행해도 앞서 남긴 파일을 덮어쓰지 않습니다. 키가 든 파일은 확인이 끝나면 지웁니다. 기존 경로의 소유자나 쓰기 권한이 허용 범위를 벗어나면 설치가 중단됩니다. 특히 공용 계정으로 운전했던 이전 버전은 기존 폴더를 분리해 보관하고 새로 설치하십시오. 설정값을 검토해 새 파일에 옮기고, 비밀이 노출됐을 가능성이 있으면 키와 암호를 교체합니다. 이전 사진과 스풀 요청은 새 운전 폴더에 복원하지 마십시오. 새 예시와 설정을 대조한 뒤 시작 전 점검, 서비스 시작과 재점검을 반복합니다. 완전히 철거할 때는 라인 키를 회수하고 보존 기간과 백업을 확인한 뒤 프로그램 폴더와 설정 폴더를 삭제합니다.

### Linux

서비스 계정으로 로그인해 저장소 루트에서 실행합니다. 인터넷이 없는 현장에서는 `constraints-linux-py313.txt`에 적힌 휠 19개를 미리 받아 한 폴더에 두고 그 폴더를 `WHEELS`로 지정합니다. 설치 명령은 해시가 다른 휠을 설치하지 않습니다.

이 명령 묶음은 처음 설치할 때 실행합니다. 다시 실행해도 이미 있는 `site.toml`, `camera.toml`, `key.env`는 내용을 바꾸지 않고 그대로 두었다고 출력합니다. 다른 계정이 읽을 수 있던 파일은 권한을 600으로 바꿉니다. 설정을 예시로 되돌리려면 `REPLACE_CONFIG=yes`를 지정해 실행합니다. 이때 이전 파일은 같은 폴더에 `.before-`와 시각을 붙여 남기며, 여러 번 실행해도 앞서 남긴 파일을 덮어쓰지 않습니다. 이전 `key.env`에는 라인 키가 들어 있으므로 확인이 끝나면 지웁니다. **운전 중인 라인 PC에서는 이 묶음을 실행하지 마십시오.** 프로그램 파일이 바뀝니다. 업그레이드는 [아래 순서](#linux-업그레이드)를 따르십시오.

```sh
# 1) 설치
WHEELS="${WHEELS:?휠 폴더를 지정하십시오}"
dest="$HOME/.local/share/modu-line"
cfg="$HOME/.config/modu-line"
mkdir -p "$dest/gateway" "$dest/collector" "$cfg" "$HOME/.config/systemd/user" "$HOME/.local/state/modu-line/spool"
python3.13 -m venv "$dest/venv"
"$dest/venv/bin/python" -m pip install --no-index --find-links "$WHEELS" --require-hashes \
  -r integrations/gateway/constraints-linux-py313.txt
cp -R integrations/gateway/. "$dest/gateway/"
cp -R integrations/python/modu_line "$dest/gateway/"
cp -R integrations/collector/. "$dest/collector/"
stamp=$(date +%Y%m%d-%H%M%S)
for pair in site.toml:integrations/gateway/example.toml camera.toml:integrations/collector/example.toml key.env:/dev/null; do
  file="$cfg/${pair%%:*}"
  if [ -e "$file" ] || [ -L "$file" ]; then
    # 키가 든 파일을 다른 계정이 읽지 못하게 합니다. 옮긴 이전 파일도 같습니다.
    [ ! -e "$file" ] || chmod 600 "$file"
    if [ "${REPLACE_CONFIG:-no}" != yes ]; then
      echo "기존 설정을 그대로 둡니다: $file"
      continue
    fi
    old="$file.before-$stamp"
    n=1
    while [ -e "$old" ] || [ -L "$old" ]; do n=$((n + 1)); old="$file.before-$stamp-$n"; done
    mv "$file" "$old"
    echo "기존 설정을 옮겼습니다: $old"
  fi
  install -m 600 "${pair#*:}" "$file"
done
install -m 644 integrations/gateway/modu-line.service integrations/collector/modu-collector.service \
  "$HOME/.config/systemd/user/"
```

### Linux 업그레이드

생산을 멈추고 라인이 재검 쪽에 있는 상태에서 새 배포본의 저장소 루트로 이동해 진행합니다. 설정 폴더는 바꾸지 않습니다.

```sh
(
set -e
WHEELS="${WHEELS:?휠 폴더를 지정하십시오}"
dest="$HOME/.local/share/modu-line"
cfg="$HOME/.config/modu-line"
systemctl --user stop modu-line.service modu-collector.service
stamp=$(date +%Y%m%d-%H%M%S)
while [ -e "$cfg.before-$stamp" ] || [ -e "$dest.before-$stamp" ]; do sleep 1; stamp=$(date +%Y%m%d-%H%M%S); done
for file in "$cfg/key.env" "$cfg/camera.env"; do [ ! -e "$file" ] || chmod 600 "$file"; done
cp -Rp "$cfg" "$cfg.before-$stamp"
mv "$dest" "$dest.before-$stamp"
mkdir -p "$dest/gateway" "$dest/collector"
python3.13 -m venv "$dest/venv"
"$dest/venv/bin/python" -m pip install --no-index --find-links "$WHEELS" --require-hashes \
  -r integrations/gateway/constraints-linux-py313.txt
cp -R integrations/gateway/. "$dest/gateway/"
cp -R integrations/python/modu_line "$dest/gateway/"
cp -R integrations/collector/. "$dest/collector/"
install -m 644 integrations/gateway/modu-line.service integrations/collector/modu-collector.service \
  "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
)
```

오류로 멈추면 서비스를 시작하지 말고 원인을 확인하거나 아래 방법으로 되돌립니다. 새 예시 파일과 기존 설정을 대조하고 [점검 명령](#5-점검-명령)에 `fail`이 없을 때 두 서비스를 시작합니다. 시작한 뒤 점검 명령을 한 번 더 실행합니다. 되돌리려면 서비스를 멈추고 새 `modu-line` 프로그램 폴더를 다른 이름으로 옮긴 뒤 `.before-`가 붙은 프로그램 폴더와 설정 폴더의 이름을 원래대로 바꾸고, 이전 배포본의 서비스 파일을 다시 복사해 `systemctl --user daemon-reload`를 실행합니다. 설정 사본에는 라인 키가 들어 있으므로 확인이 끝나면 지웁니다.

### 모의 장치로 먼저 확인하기

실제 설비와 연결하지 않은 시험용 컴퓨터에서 실행합니다. 2절의 가상 환경을 준비한 뒤 서비스는 시작하지 마십시오. 배포본의 `integrations/tests` 폴더가 필요합니다. 이 폴더가 없으면 설치 담당자에게 같은 버전의 소스 묶음을 요청하십시오. 실제 라인 키나 장비 주소를 넣지 않습니다.

**모의 PLC와 카메라**는 다음 명령으로 함께 시작합니다. 저장소 맨 위 폴더에서 실행합니다. 시험마다 새 작업 폴더를 씁니다.

```sh
dest="$HOME/.local/share/modu-line"
work=$(mktemp -d)
PYTHONPATH=integrations/python:integrations/gateway:integrations/collector \
  "$dest/venv/bin/python" integrations/tests/install_smoke.py \
  integrations/gateway/constraints-linux-py313.txt "$work"
```

- 실제 게이트웨이에 모의 PLC, 사진과 판정 응답을 연결합니다. 이 컴퓨터 안에서만 통신하고 종료할 때 모의 장치를 정지합니다.
- 통신 방식 8개에 각각 부품 5개를 보냅니다. 각 줄에 `audit clean`, 마지막에 `smoke passed`가 나오면 부품과 판정의 대응이 맞습니다. 판정은 미리 정한 값이므로 모델 성능을 확인한 것은 아닙니다.
- `GenICam: skipped`는 별도 모의 카메라를 확인하지 않았다는 뜻입니다. 실물 장비는 [현장 점검](#9-현장-반나절-점검)을 따로 진행하십시오.

### GigE와 RTSP 모의 카메라

두 시험에 필요한 별도 도구의 버전과 이용 조건은 배포본 `integrations/DEPENDENCIES.md`의 ‘시험에만 쓰는 도구’에 있습니다. 설치 담당자에게 해당 버전의 실행 파일과 라이브러리를 받아 시험용 컴퓨터에서 준비합니다. 다음 환경 변수에는 각 파일의 절대 경로를 지정합니다.

- **GigE**는 Aravis에서 GenTL 생산자와 모의 카메라를 준비합니다. `MODU_GENTL_PRODUCER`에는 생산자 파일(`.cti`), `MODU_FAKE_GV`에는 `arv-fake-gv-camera` 실행 파일을 지정합니다. 공유 라이브러리 폴더를 `LD_LIBRARY_PATH`에 추가합니다. 두 변수를 내보낸 뒤 앞의 모의 PLC 명령을 다시 실행하면 카메라도 실행합니다. `fake camera found`가 나오는지 확인합니다.
- **RTSP**는 `MODU_MEDIAMTX`에 MediaMTX 실행 파일, `MODU_FFMPEG`에 OpenH264 인코더를 지원하는 FFmpeg 실행 파일을 지정합니다. `TEST_PYTHON`은 같은 버전의 서버 시험 환경에서 pytest를 실행할 수 있는 Python 3.13입니다. 아래 명령으로 모의 서버와 발행기, 수집기를 함께 시작합니다.

```sh
export MODU_MEDIAMTX MODU_FFMPEG
site=$("$dest/venv/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
PYTHONPATH="integrations/collector:integrations/tests:$site" \
  "$TEST_PYTHON" -m pytest -q -rs integrations/tests/test_rtsp.py \
  -k test_steady_stream_serves_every_part_and_passes_none
```

H.264와 MJPEG 두 시험이 끝나면 모의 서버도 종료됩니다. `2 passed`가 나오면 부품마다 사진을 받아 판정했고, 자유 촬영 카메라이므로 합격으로 나간 부품이 없습니다. `skipped`가 나오면 실행 파일 경로를 확인한 뒤 다시 시험합니다.

### 실제 설비에 연결하기

설치한 뒤 다음을 고칩니다.

- `key.env`: 편집기로 `MODU_LINE_KEY=` 뒤에 발급받은 라인 키를 이어 쓴 한 줄을 넣습니다. 라인 키는 프로젝트 담당자가 `프로젝트 설정` 맨 아래의 `라인 키`에서, 서버 관리자가 `관리` → `라인 연동`에서 발급합니다([관리자](administrator.md)). 원문은 발급 창에서 한 번만 보입니다. 파일 권한은 0600으로 둡니다.
- `site.toml`: 게이트웨이 설정입니다([4절](#4-plc-게이트웨이-설정)).
- `camera.toml`: 수집기 설정입니다([3절](#3-카메라-수집기-설정)). 카메라 암호가 필요하면 `key.env`와 같은 폴더의 `camera.env`에 `MODU_CAMERA_PASSWORD=` 한 줄을 넣고 권한을 0600으로 둡니다. 점검 명령도 이 파일을 읽어 수집기 서비스와 같은 암호로 카메라를 확인합니다.
- 예시 파일의 `LINE_USER`, `SERVER_NAME`, `PROJECT`를 실제 값으로 바꿉니다.

점검 명령([5절](#5-점검-명령))이 모두 통과한 뒤 서비스를 시작합니다.

```sh
systemctl --user daemon-reload
systemctl --user enable --now modu-collector.service modu-line.service
systemctl --user status modu-collector.service modu-line.service
```

두 서비스는 설정 파일을 시작할 때 한 번만 읽습니다. `site.toml`, `camera.toml`, `key.env`나 `camera.env`를 고친 뒤에는 라인을 멈추고 두 서비스를 다시 시작하십시오.

두 서비스는 비정상 종료되면 2초 뒤 다시 시작합니다. 로그는 `journalctl --user -u modu-line.service`와 `journalctl --user -u modu-collector.service`로 봅니다. 서비스 계정이 로그인하지 않아도 부팅 때 시작하려면 관리자가 서비스 계정 이름을 붙여 `loginctl enable-linger`를 실행합니다.

## 3. 카메라 수집기 설정

`camera.toml`의 맨 위에는 스풀 폴더와 상태 파일을, `[camera]` 절에는 카메라를 적습니다. 노출, 이득, 픽셀 형식은 이 파일의 값이 카메라에 쓰이며 화면에서는 바꾸지 않습니다.

| 키 | 의미 | 기본값 |
| --- | --- | --- |
| `spool` | 게이트웨이의 `spool`과 같은 절대 경로 | 필수 |
| `status_file` | 점검 명령이 읽는 상태 파일. 폴더가 없으면 수집기가 만듭니다(권한 0700). 쓰지 못하면 수집기 로그에 한 번 알립니다 | 없음 |
| `mirror_folder` | 넘긴 사진의 사본을 둘 감시 폴더(실시간 검사에 등록한 폴더) | 없음 |
| `camera.kind` | `genicam`, `rtsp`, `onvif`, `uvc` | 필수 |
| `camera.trigger` | `hardware`, `software`, `free`. RTSP·ONVIF·UVC는 `free`만 | GenICam `hardware`, 그 밖 `free` |
| `camera.producer` | GenTL 생산자(`.cti`) 경로 | GenICam 필수 |
| `camera.serial` | 카메라 일련번호. 비우면 처음 찾은 카메라 | 없음 |
| `camera.trigger_line` | 하드웨어 트리거 입력 | `Line1` |
| `camera.exposure_us`, `camera.gain_db` | 노출(마이크로초), 이득(dB) | 카메라 값 |
| `camera.pixel_format` | `Mono8`, `Mono10`, `Mono12`, `Mono16`, `BayerRG8`·`GR8`·`GB8`·`BG8`(10, 12, 16비트 포함), `RGB8`, `BGR8` | 카메라 값 |
| `camera.url`, `camera.user` | RTSP 주소와 계정. 암호는 `camera.env`의 `MODU_CAMERA_PASSWORD` | RTSP 필수 |
| `camera.host`, `camera.port` | ONVIF 장치 주소 | ONVIF 필수, 포트 80 |
| `camera.device`, `camera.width`, `camera.height`, `camera.input_format` | UVC 장치 | Linux `/dev/video0`. Windows는 `camera.device` 필수 |
| `camera.ffmpeg` | ffmpeg 실행 파일(RTSP·ONVIF·UVC) | `ffmpeg` |
| `camera.settle_s` | 자유 촬영: 부품 등록 뒤 이 시간(초)이 지나 찍힌 사진부터 사용 | 없음. 자유 촬영이면 필수(0보다 큰 값) |
| `camera.stall_s` | 자유 촬영: 이보다 긴 사진 간격은 영상 재동기화로 봄 | 0.5 |
| `camera.retrigger_s` | 소프트웨어 트리거: 사진이 없으면 이 간격으로 다시 실행 | 0.5 |
| `camera.lost_s`, `camera.first_frame_s` | 자유 촬영과 소프트웨어 트리거: 사진이 이 시간 동안 없으면 카메라를 다시 엶(처음 연결은 `first_frame_s`). 하드웨어 트리거는 사진이 없는 것만으로 카메라를 다시 열지 않음 | 2, 8 |

이름이 `_s`로 끝나는 값은 0~10초입니다.

부품과 사진은 다음 규칙으로 묶습니다.

- 게이트웨이는 PLC 트리거를 받으면 그 트리거에만 쓰는 번호(토큰)를 스풀 폴더의 `armed.json`에 적고, 그 뒤에 PLC에 `준비`(상태 15 = 1)를 알립니다. **카메라는 PLC가 `준비`를 받은 뒤에만 촬영해야 합니다.** 그 전에 찍은 사진은 이 부품에 쓰지 않습니다.
- **하드웨어 트리거**: PLC는 `준비`를 받은 스캔에서 카메라 트리거를 한 번 냅니다. 부품 등록 뒤 처음 찍힌 사진을 그 부품의 사진으로 검사합니다. 한 부품에 사진이 두 장 오면 재검입니다. 찍힌 시각은 카메라 시각 정보(타임스탬프)로만 판단합니다. 앞 부품이 기한 초과로 닫힌 뒤 늦게 도착한 사진은 다음 부품에 쓰지 않습니다.
  - 카메라 시각을 주지 않는 카메라는 모든 부품이 재검입니다. 점검 명령의 `camera` 항목이 이 경우 실패합니다. 카메라 설정 도구에서 장치 타임스탬프(청크 데이터의 Timestamp 또는 카메라의 타임스탬프 기능)를 켜거나 `camera.trigger`를 `software`로 바꾸십시오. 수집기가 꺼져 있을 때 점검 명령은 소프트웨어 촬영 명령으로 사진 한 장을 받아 이를 확인하고, 수집기가 시작되면 촬영 방식은 설정값으로 돌아갑니다.
  - **카메라 시각 확인**: 카메라 시각과 이 PC 시각의 차이는 사진이 전달되는 데 걸린 시간에서 구합니다. 첫 사진은 네트워크에서 기다렸다 도착했을 수 있으므로, 전달 지연이 서로 일치하는 사진 다섯 장을 받은 뒤에야 이 차이를 신뢰합니다. 그 전에 촬영한 부품은 사유 `camera_clock_unverified`로 재검입니다. 수집기가 시작되거나 카메라를 다시 연 뒤(케이블 분리, 카메라 재시작 포함) 대개 처음 다섯 부품이 이에 해당하며, 그 뒤에는 정상으로 판정합니다. 수집기 상태 파일의 `clockVerified`가 `true`이면 확인을 마친 것입니다. 사진 없이 끝난 부품이 있으면 그 뒤의 사진이 한 장씩 밀렸을 수 있습니다. 이때는 확인을 마친 뒤라도 다음 사진을 그 부품에 쓰지 않고 따로 검사하며, 카메라를 다시 열고 처음부터 확인합니다. 그래서 사진을 한 장 놓치면 뒤따르는 부품이 대개 여섯 개까지 재검입니다. 라인이 오래 멈췄다가 다시 돌 때 전달 지연이 0.02초 넘게 달라졌거나, 트리거로 찍은 사진이 3초 이상 계속 늦게 도착할 때도 다시 확인하므로 그동안의 부품은 재검입니다.
- **소프트웨어 트리거**: 수집기가 부품 등록 뒤 쌓여 있던 사진을 버리고 촬영 명령을 냅니다. 앞 부품에 낸 촬영 명령의 사진이 아직 오지 않았으면, 카메라 시각으로 확인한 사진만 씁니다. 확인할 수 없으면 그 부품은 재검입니다. 카메라를 연 뒤 첫 부품도 이에 해당합니다(사유 `camera_clock_unverified`).
- **자유 촬영**: 부품 등록 뒤 `settle_s`가 지나 찍힌 첫 사진을 씁니다. 찍힌 시각은 카메라 또는 영상 스트림의 시각 정보로 계산한 추정값입니다. 수집기가 시작되거나 영상이 끊겼다 이어진 직후(약 3초)에 등록된 부품은 재검입니다.
- 사진이 없으면 그 부품은 기한 초과로 재검입니다. 카메라 시각 확인을 통과하지 못한 사진은 그 부품의 사진으로 쓰지 않고 사유 `camera_clock_unverified`로 재검입니다.
- **어느 부품의 사진인지 확실하지 않은 사진도 검사합니다.** 트리거로 찍은 두 번째 사진, 시각을 확인하지 못한 사진, 부품이 없을 때 도착한 사진과 늦은 사진, 서버에 보내지 못한 사진은 스풀의 `unattributed/`에 두었다가 부품을 검사하지 않는 동안 부품 번호 없이 서버에 보냅니다. 서버가 불합격으로 판정하면 MQTT로 알리고(`partId`는 비어 있고 사유는 `unattributed_photo`) 상태 파일의 `unattributedRejects`에 셉니다. 어느 부품인지 알 수 없으므로 PLC에는 보내지 않습니다. 이런 불합격이 나오면 그 시각에 지나간 부품을 모두 확인하십시오. 자유 촬영 카메라가 부품 사이에 찍은 사진은 여기에 넣지 않습니다.
- 서버가 받았다고 확인한 사진만 `inspected/`로 옮기고 `keep_frames`장을 남깁니다. 서버에 없는 사진은 `keep_frames`가 0이어도 지우지 않습니다.
- 게이트웨이는 판정을 PLC에 쓰기 전에 스풀의 부품 등록을 먼저 거둔 뒤 사진 두 장 여부를 확인합니다. 두 작업은 스풀 폴더의 잠금 파일(`.spool.lock`)로 수집기의 파일 쓰기와 겹치지 않습니다. 등록을 거둔 뒤에는 수집기가 그 부품의 파일을 쓰지 않고, 그 뒤 발견된 사진은 `unattributed/`로 옮깁니다. 두 번째 사진이 온 부품의 판정이 불합격이면 불합격 그대로 보내고 사유에 `second_frame`을 더합니다. 잠금 파일은 지우지 마십시오.

**`settle_s` 정하기**: 기본값이 없습니다. 지정하지 않으면 수집기가 시작하지 않고 점검 명령도 실패합니다. 이 값은 이전 장면을 이 부품의 사진으로 검사하는 일을 줄이는 데 쓰입니다. 재서 넣어도 어느 부품의 사진인지 증명되지는 않습니다. 카메라 앞에 밀리초 시계를 띄워 놓고 부품 등록 시각(게이트웨이 로그)과 사진에 찍힌 시계를 비교해 노출부터 도착까지의 시간을 잽니다. 카메라를 여러 번 다시 연결해 반복하고, 가장 긴 값에 여유를 더하십시오. 이 지연은 영상을 다시 연결할 때마다 달라집니다. 개발 서버의 루프백 RTSP 서버에서도 대개 0.14~0.21초이던 지연이 다시 연결한 뒤 0.34초나 0.47초가 되는 경우가 있었습니다.

H.264 영상은 ffmpeg에 들어 있는 FFmpeg 자체 디코더(LGPL)가 풉니다. 시험에는 x264가 없는 LGPL 빌드를 썼습니다.

### 부품에 인쇄한 코드로 부품 번호 확인하기

수집기를 사용하는 경우 DataMatrix, QR 코드, Code 128을 읽어 부품 번호로 보낼 수 있습니다. 두 서비스가 멈춘 상태에서 `site.toml`과 `camera.toml`의 첫 번째 대괄호 항목 위에 **같은** `part_code` 값을 넣으십시오. 생략하면 기존처럼 PLC 트리거 번호를 보냅니다.

| 두 파일의 설정 | 판독 위치 |
| --- | --- |
| `part_code = "photo"` | 검사 사진 |
| `part_code = "camera"` | 별도 코드 카메라가 같은 트리거로 찍은 사진 |
| `part_code = "both"` | 두 사진에서 읽은 번호가 일치해야 합니다. |

별도 카메라를 쓰면 `camera.toml`에 `[code_camera]`를 추가하십시오. `[camera]`와 같은 항목을 사용하고 장치 또는 일련번호로 두 카메라를 구분하십시오. 코드 카메라 암호는 `camera.env`의 `MODU_CODE_CAMERA_PASSWORD`에 저장합니다. Windows에서는 두 카메라 모두 프로그램의 절대 경로를 지정하십시오. 하드웨어 트리거 방식이면 두 카메라에 같은 부품의 촬영 신호를 한 번씩 보내십시오.

- 공백으로 시작하거나 끝나지 않는 UTF-8 문자열(1~128자)을 사용하십시오. 코드에 문자 인코딩(ECI)을 지정하려면 UTF-8 또는 ASCII만 사용하십시오. 그 밖의 인코딩을 지정한 코드와 UTF-8로 읽을 수 없는 코드는 `code_conflict`입니다. 두 코드는 바이트와 지정한 인코딩이 모두 같을 때만 같은 번호로 봅니다. 읽은 코드는 서버 기록의 부품 번호가 될 뿐, 합격의 근거로 쓰지 않습니다. PLC 응답 번호는 그대로 트리거 번호입니다.
- 코드를 읽지 못하거나 코드 카메라가 응답하지 않아도 검사 사진을 서버에 보냅니다. 이때 부품 번호를 비워 두며, 서버의 사진 판정이 합격이어도 라인에는 **재검**을 보냅니다. 서버가 **불합격**으로 판정하면 불합격을 그대로 보내고 사유에 코드 사유를 더합니다. 수집기와 게이트웨이의 설정이 다를 때도 같습니다.
- `code_unreadable`이면 초점·조명·촬영 신호를 확인하십시오. `code_conflict`이면 같은 사진의 서로 다른 코드, 코드의 문자 인코딩, 두 카메라의 부품 위치를 확인하십시오. 코드 카메라가 한 부품에 사진을 두 장 보내면 `second_frame`입니다. `code_configuration`이면 두 파일의 설정을 맞추십시오. `part_unverified`이면 서버의 부품 번호 응답을 확인하십시오.
- 코드 카메라는 검사 카메라와 동시에 작동합니다. 검사 사진이 먼저 도착하면 게이트웨이가 추가로 기다리는 시간은 `site.toml`의 `code_wait`(기본 0.1초, 최대 2초)와 남은 검사 기한의 1/4 중 짧은 쪽입니다. 검사 사진에서 코드를 읽는 시간은 부품 기한에 포함됩니다. 실제 사진으로 [측정값](#10-측정값)을 확인하십시오.

## 4. PLC 게이트웨이 설정

| 키 | 의미 | 기본값 |
| --- | --- | --- |
| `mode` | `modbus-server`, `modbus-client`, `opcua-server`, `melsec-3e`, `melsec-3e-ascii`, `xgt-fenet`, `ethernet-ip`, `ethernet-ip-io` | 필수 |
| `host`, `port` | 게이트웨이가 서버인 방식(`modbus-server`, `opcua-server`, `ethernet-ip-io`)은 열어 둘 로컬 주소와 포트, 나머지는 PLC 주소와 포트. `port`에는 방식별 기본값이 없으므로 반드시 적음 | 필수 |
| `io_port` | `ethernet-ip-io`의 UDP 포트 | 2222 |
| `inference_url` | `https://SERVER_NAME/api/v2/projects/PROJECT/models/MODEL/infer`(서버 이름, 프로젝트 번호, 모델) | 필수 |
| `certificate` | 검사 서버 인증서를 발급한 CA의 PEM 파일. 비우면 운영 체제 신뢰 저장소 | 없음 |
| `spool` | 수집기와 같은 스풀 폴더. 수집기 대신 사진 경로를 쓰면 `image`(`{trigger}` 포함, 아래 설명) | 둘 중 하나 |
| `status_file` | 점검 명령이 읽는 상태 파일 | 없음 |
| `command`, `status` | PLC 쪽 주소(MC, XGT, EtherNet/IP 명시적) | 아래 표 |
| `route` | EtherNet/IP 명시적: 백플레인 경로(포트, 슬롯). 빈 문자열이면 경로 없음 | `"1,0"` |
| `opcua_certificate`, `opcua_key`, `opcua_trust` | 서명·암호화 OPC UA([6.3절](#63-opc-ua)) | 없음 |
| `poll`, `watchdog`, `deadline` | 순회 주기, 하트비트 감시, 부품 기한(초) | 0.05, 2, 7 |
| `send_margin` | 부품 기한보다 이만큼 먼저 촬영 대기, 검사 요청, 결과 쓰기를 모두 끝냄(초). PLC 통신과 스캔 시간의 여유. 0 이상, `deadline`의 절반 이하 | 0.3초와 `deadline`의 10분의 1 중 작은 값 |
| `keep_frames` | `inspected/`에 남길 사진 수. 서버가 받은 사진만 지웁니다 | 200 |

`image`의 `{trigger}`는 사진마다 PLC 트리거 번호로 바뀝니다.

**카메라는 반드시 PLC가 `준비`를 받은 뒤에 촬영하고 저장해야 합니다.** 순서는 다음과 같습니다.

1. PLC가 새 발생 번호로 검사를 요청합니다([6.1절](#61-한-사이클)).
2. 게이트웨이가 부품을 등록하고 `준비`를 알립니다.
3. PLC가 `준비`를 받았다고 쓰고 카메라에 촬영 신호를 냅니다.
4. 카메라 프로그램이 같은 폴더에 임시 이름으로 새 파일을 만들어 저장하고, 저장을 마치면 최종 이름으로 바꿉니다. 임시 이름은 사진마다 다르게 정하십시오.

**파일 이름과 파일 시각은 어느 부품을 촬영했는지 증명하지 못합니다.** 카메라 프로그램이 앞 부품의 장면을 이번 번호로 저장해도, 이전 사진을 새로 복사해도 파일은 새것으로 보입니다. 그래서 이 방식으로 검사한 부품도 합격하지 않으며, 불합격은 그대로 보냅니다.

- 부품을 등록할 때 같은 번호의 사진이 이미 있으면 그 사진은 이전 부품의 것으로 보고 `unattributed/`로 옮깁니다. 그 부품은 다음에 저장된 사진으로 검사합니다.
- 부품이 끝난 뒤 남아 있거나 늦게 저장된 사진, 게이트웨이가 시작할 때 남아 있던 사진도 `unattributed/`로 옮깁니다. 이 사진들은 부품 번호 없이 따로 검사합니다([3절](#3-카메라-수집기-설정)).
- 한 부품에 사진을 두 번 저장해도 첫 사진으로 판정하며, 두 장이 온 사실은 알리지 않습니다. 부품이 끝날 때 남은 사진은 따로 검사합니다.

- 로컬 경로에서는 파일 이름을 문자 그대로 사용하므로 대괄호(`[`, `]`)나 `*`가 들어간 이름도 그대로 찾고 정리합니다. Linux에서는 `{trigger}`를 폴더 이름에 둘 수 있습니다(예: `/data/검사 사진/{trigger}/frame.jpg`). 이때 `inspected/`, `taken/`, `unattributed/`는 `{trigger}` 바로 위 폴더에 만듭니다. Windows에서는 파일 이름에만 둘 수 있습니다.
- **HTTP·HTTPS 사진 주소는 지원하지 않습니다.** 카메라 서버가 이전 사진을 계속 제공해도 구별할 수 없기 때문입니다. `image`에 사진 주소가 있으면 Linux와 Windows 모두 게이트웨이가 시작하지 않고 점검 명령도 실패합니다. 수집기와 `spool`을 사용하거나, 카메라 프로그램이 사진을 이 PC의 폴더에 저장하게 하고 그 절대 경로를 `image`에 지정하십시오.

### MQTT로 MES에 판정 알리기

MQTT는 PLC 응답을 보낸 뒤 MES에 결과를 알리는 선택 기능입니다. 부품 통과 여부는 계속 PLC 응답으로 제어하십시오.

**MES는 메시지가 누락되거나 수신에 실패한 부품을 절대로 합격으로 처리하지 마십시오.**

`site.toml` 맨 아래에 다음 항목을 추가하고 꺾쇠괄호 안을 현장 값으로 바꾸십시오. `outbox`는 다른 게이트웨이와 공유하지 않는 로컬 파일입니다. 스풀 밖에 있는 보호된 상태 폴더에 두십시오. 대기열, 상태 파일(`status_file`), 스풀이 같은 위치이거나 서로 겹치면 대소문자, 링크, 짧은 이름을 풀어 비교한 뒤 설정을 거부합니다. Windows의 파일 경로는 작은따옴표로 감싸십시오.

```toml
[mqtt]
host = "<브로커 인증서의 서버 이름>"
port = 8883
username = "<발행 계정>"
topic = "<이 게이트웨이 전용 주제>"
outbox = '<대기열 파일의 절대 경로>'
# ca = '<사설 CA의 PEM 파일 절대 경로>'
```

1. `key.env`에 `MODU_LINE_MQTT_PASSWORD`를 추가하십시오. 라인 키와 같은 권한을 적용합니다. Linux는 파일 권한을 0600으로 지정하고 Windows는 설치 프로그램이 지정한 게이트웨이 서비스와 관리자 권한을 유지하십시오. 설정 파일에 암호를 쓰지 마십시오.
2. 기본 연결은 TLS로 서버 인증서와 이름을 확인하고 계정과 암호로 인증합니다. `ca`를 생략하면 운영 체제의 신뢰 저장소를 사용합니다. Linux에서만 `insecure = true`를 명시하면 평문 연결을 허용합니다. 암호도 평문으로 전송되므로 점검 명령에 경고가 표시됩니다. Windows에서는 평문 연결을 거부합니다.
3. 점검 명령으로 대기열과 브로커 인증을 확인하십시오. 점검 중에는 결과를 발행하지 않습니다. 시운전 때 MES에서 불합격·재검과 연결 복구 후 지연 알림을 각각 확인하십시오. 이 버전은 합격을 발행하지 않습니다.

게이트웨이는 PLC에 결과를 쓴 뒤 그 결과를 라인 PC의 대기열에 저장하고 UTF-8 JSON으로 발행합니다. 저장과 발행은 PLC 주기와 따로 진행하므로 디스크나 브로커가 느려도 PLC 응답은 늦어지지 않으며, 그때 알림은 늦게(`late=true`) 갑니다. QoS 1을 사용하며 브로커에 마지막 메시지를 보관하지 않습니다. 브로커 확인 응답을 받은 건만 대기열에서 지웁니다. 연결이 끊겨도 PLC 검사는 계속합니다.

모든 부품 결과를 알립니다. 모델 판정을 보낸 부품뿐 아니라 기한 초과, 검사 오류, 부품 번호 불일치, 사진 두 장, 코드 문제, 대기 확인 없는 트리거로 재검을 보낸 부품, 어느 부품인지 알 수 없는 사진의 불합격, PLC 연결이 끊겨 결과를 전하지 못한 부품(준비 안 됨)도 알립니다.

PLC에 보낸 판정, 상태 파일, MQTT 메시지는 모두 하나의 판정에서 만듭니다. 기한이 지난 뒤 서버가 불합격으로 답하면 같은 `cycle`의 불합격을 한 번 더 발행하므로, 같은 `cycle`에서도 나중 메시지를 쓰십시오.

**MES 규칙: 한 부품 번호에 대해서는 가장 나중 메시지(같은 `stream`에서는 `sequence`가 가장 큰 메시지)만 유효하며, `verdict`가 합격이 아닌 메시지는 어떤 경우에도 합격이 아닙니다.**

**MES는 결과 주제만 구독하십시오. `commissioning: true`가 있는 메시지는 어떤 경우에도 판정이 아닙니다.** [시운전](commissioning.md) 중 게이트웨이는 결과를 결과 주제 뒤에 `/commissioning`을 붙인 시운전 주제로만 보내고, 메시지에 `commissioning: true`와 실행 번호 `run`을 담습니다. 대기열에 남았다가 나중에 보내도 주제와 표시는 그대로입니다.

| 필드 | MES 처리 방법 |
| --- | --- |
| `stream`, `sequence` | 대기열 식별자와 그 안에서 주제마다 따로 증가하는 순번입니다. 시운전 알림은 결과 주제의 순번을 쓰지 않습니다. 같은 `stream`과 `sequence`가 다시 오면 한 번만 반영하십시오. 대기열 파일을 새로 만들면 `stream`이 바뀌고 순번은 1부터 다시 시작합니다. |
| `cycle`, `trigger` | 검사 시도 식별자와 PLC 트리거 번호입니다. 같은 부품을 다시 검사하면 `cycle`이 다르므로 이전 시도와 구별됩니다. |
| `partId` | 게이트웨이가 직접 아는 부품 번호입니다. 부품 코드를 쓰면 게이트웨이가 읽은 코드, 쓰지 않으면 트리거 번호입니다. 서버 응답에 담긴 번호는 쓰지 않습니다. 합격·불합격뿐 아니라 기한 초과, 재검(`second_frame`, `camera_clock_unverified` 포함), 대기 확인 없는 트리거에도 같은 번호가 들어가므로, 같은 부품의 나중 재검이 앞선 합격을 대체합니다. 코드를 쓸 때 사진 두 장이나 기한 초과로 끝난 결과에도 카메라가 읽은 코드가 하나면 그 코드를 넣습니다. 코드를 읽지 못했거나 서로 다른 코드가 읽히면 비어 있습니다. 트리거 번호는 부품마다 고유하지 않습니다. 부품 번호가 없거나 다르면 통과시키지 마십시오. 사유가 `unattributed_photo`인 불합격은 어느 부품인지 알 수 없는 사진의 판정이라 항상 비어 있으며, `cycle`에는 사진 이름이 들어 있습니다. |
| `verdict`, `reasons` | 판정 값(불합격, 재검, 준비 안 됨)과 사유 목록입니다. 모델이 합격으로 판정한 부품은 재검이고 첫 사유가 `capture_unproven`입니다. 모델 판정이 없는 결과의 사유는 `no_photo`(기한까지 사진이 오지 않음), `deadline`(기한까지 서버 응답이 오지 않음), `inspection_error`(검사 오류), `answer_incomplete`(서버의 합격 응답에 모델 번호나 판정 기준이 없음), `part_unverified`(부품 번호 불일치), `second_frame`(한 카메라에서 사진 두 장, 감지 시점과 관계없음), `camera_clock_unverified`(카메라 시각 확인 전이거나 카메라 시각이 없어 촬영 시각을 확인할 수 없음), `not_armed`(대기 확인 없는 트리거), `plc_sync`(PLC 연결·하트비트 문제로 결과를 전하지 못함)입니다. |
| `decisionId`, `modelId`, `modelVersion`, `policyVersion` | 서버 판정 ID, 모델 ID, 모델 버전, 판정 기준 식별자입니다. 모델 판정이 없는 결과에서는 비어 있습니다. |
| `time`, `late` | 원래 판정 시각과 지연 여부입니다. 지연은 게이트웨이에 판정이 준비된 때부터 발행할 때까지 잽니다. PLC 쓰기, 대기열 저장, 브로커 지연이 모두 포함되며 1초를 넘으면 `late=true`입니다. 재접속·재시작 뒤의 알림과 앞선 알림이 남아 있을 때의 알림도 `late=true`입니다. **`late=true`인 합격은 어떤 경우에도 적용하지 마십시오.** |
| `missed` | 이 메시지 바로 앞에서 저장하지 못한 알림 수입니다. 누락 뒤 처음 발행하는 메시지에 같은 `stream` 안에서 한 번만 담깁니다. 알리지 못한 누락은 게이트웨이를 다시 시작한 뒤 첫 메시지에 담깁니다. 전원 차단이나 강제 종료처럼 게이트웨이가 정상 종료하지 못한 뒤에는 메모리에 남아 있던 알림을 알 수 없으므로, 실제 누락이 없어도 첫 메시지의 값이 1 이상입니다. **0보다 크면 어떤 합격도 적용하기 전에 게이트웨이 상태(상태 파일의 `mqtt.lost`, `lastPart`, `lastResult`)와 PLC 기록으로 그 사이 부품을 대조하십시오.** |

대기열에 저장하지 못한 알림(디스크 오류, 2초 넘는 잠금이 세 번 연속 등)은 게이트웨이 로그에 기록하고 개수를 셉니다. 로그는 별도 스레드가 쓰므로 로그 기록이 늦어도 PLC 주기는 기다리지 않습니다. 개수는 상태 파일의 `mqtt.lost`, 점검 명령의 `mqtt` 항목(경고), 다음 메시지의 `missed`에 나타납니다. 확인 응답이 지연되면 대기열이 늘어납니다(상태 파일의 `mqtt.unsent`). 디스크 여유 공간과 게이트웨이 로그를 확인하십시오. 대기열을 삭제하면 미전송 결과가 사라지고 새 `stream`이 시작됩니다. 대기열 파일을 백업에서 되살리지 마십시오. 같은 `stream`에서 순번이 되돌아가 MES가 새 알림을 중복으로 버릴 수 있습니다. 수신처를 바꾸기 전에는 기존 대기열 전송을 마치고 MES에서 마지막 순번을 확인하십시오. 같은 `outbox`를 두고 `host`, `port`, `username`, `topic`, `insecure` 가운데 하나라도 바꾸면 게이트웨이는 그 옆에 `.to-`로 이어지는 새 대기열 파일을 만들고 새 `stream`으로 계속 알립니다. 이전 수신처의 미전송 알림은 새 수신처로 보내지 않고 이전 파일에 남기며, 그 수를 상태 파일의 `mqtt.otherRecipients`, 점검 명령의 경고, 새 수신처가 받는 첫 메시지의 `missed`로 알립니다. 설정을 되돌리면 이전 대기열을 이어서 보냅니다. PLC에 결과를 쓴 직후 전원이 꺼지면 그 알림은 저장되지 않을 수 있으며, 다음 시작 뒤 첫 메시지의 `missed`가 이를 알립니다. 대기열을 열지 못한 채 운전하면 누락 수를 대기열 파일 옆의 `.lost` 파일에 남겼다가 대기열을 다시 연 뒤 첫 메시지로 알립니다. 디스크 고장으로 이 파일도 쓰지 못하면 게이트웨이 로그에만 남습니다.

## 5. 점검 명령

설치 직후, 서비스 시작 전, 라인이 멈췄을 때 실행합니다. 키와 암호는 출력하지 않습니다. 한 항목이라도 `fail`이면 종료 코드는 1입니다. `key.env`와 같은 폴더의 `camera.env`를 서비스처럼 읽으며, 다른 위치의 파일은 `--camera-env 경로`로 지정합니다.

```sh
# 2) 점검
dest="$HOME/.local/share/modu-line"
cfg="$HOME/.config/modu-line"
"$dest/venv/bin/python" "$dest/gateway/doctor.py" "$cfg/site.toml" --camera "$cfg/camera.toml"
```

게이트웨이나 수집기가 실행 중이면 그 상태 파일을 읽고 PLC와 카메라에 새로 연결하지 않습니다(MELSEC 포트와 GigE 카메라는 한 연결만 받는 경우가 많습니다). 실행 중이 아니면 PLC의 명령 워드를 직접 읽고 카메라를 직접 찾습니다.

라인 키 확인은 사진 없이 빈 요청을 보냅니다. 서버는 키를 먼저 확인하므로, 키가 맞으면 빈 요청이라는 이유로 거절하고(HTTP 422) 기록을 남기지 않습니다. 이 요청은 라인 키 사용 횟수에 한 번 들어갑니다.

각 줄은 `pass`, `warn`, `fail`, `skip` 가운데 하나입니다. `warn`은 종료 코드를 바꾸지 않으므로 직접 읽고 판단합니다. `skip`은 확인하지 않았다는 뜻이며 통과가 아닙니다. 기본 항목은 `config`부터 `camera`까지 여덟 개이고, `part-code`, `mqtt`, `mqtt-tls`는 그 기능을 쓸 때, `services`는 Windows에서 나옵니다. `--camera`를 빼면 `camera`가 `skip`이고, 수집기 대신 `image`를 쓰면 `spool`과 `camera`가 `skip`입니다.

| 항목 | 통과 조건 |
| --- | --- |
| `part-code` | 코드 사용 시 두 설정이 일치하며 판독기를 불러올 수 있고 별도 카메라가 있으면 상태가 정상임 |
| `mqtt` | MQTT 사용 시 키 파일의 암호로 브로커 인증에 성공하고 대기열을 열 수 있음. Windows에서는 점검을 실행한 관리자 계정이 아니라 게이트웨이 서비스 계정(`NT SERVICE\ModuLine`)이 대기열 폴더와 파일에 수정 권한을 가져야 함. 실행 중인 게이트웨이가 저장하지 못한 알림이 있으면 경고, 대기열을 열지 못했으면 실패 |
| `mqtt-tls` | Linux에서 평문 연결을 선택하면 경고 |
| `config` | `site.toml`과 `camera.toml`을 읽고 값이 올바름 |
| `key-file` | 키 파일이 있고 서비스 계정만 읽을 수 있으며 `MODU_LINE_KEY`가 있음. 서명·암호화 OPC UA이면 `MODU_LINE_PLC_PASSWORD`도 있어야 하고, `camera.env`가 있으면 그 권한도 같아야 함 |
| `certificate` | 검사 서버 인증서를 CA로 검증했고 이름이 주소와 같으며 30일 넘게 남음 |
| `line-key` | 서버가 라인 키를 받아들임 |
| `clock` | 서버 시각과 5초 안, 시간 동기화(NTP) 켜짐 |
| `plc` | 게이트웨이가 PLC와 연결되어 있고 PLC 하트비트가 움직이며, PLC가 명령을 표시와 함께 쓰고 결과를 받았다고 확인함. 게이트웨이가 꺼져 있으면 명령 워드를 읽음. PLC가 접속하는 방식(`modbus-server`, `opcua-server`, `ethernet-ip-io`)은 시작 전에 읽을 것이 없으므로 설정, 게이트웨이가 열 포트(TCP, `ethernet-ip-io`는 UDP도), OPC UA 인증서와 신뢰 폴더를 확인해 통과로 표시하고, 연결과 하트비트는 서비스를 시작한 뒤 다시 실행해서 확인한다고 적음 |
| `spool` | 스풀 폴더에 쓸 수 있고 두 설정의 폴더가 같음. 따로 검사할 사진, 서버에 알리지 못한 결과, 부품을 알 수 없는 불합격이 있으면 경고 |
| `camera` | 수집기가 카메라를 열었음. 수집기가 꺼져 있으면 GenICam 카메라를 찾거나 영상 한 장을 받음. 하드웨어 트리거 카메라는 사진에 카메라 시각이 있어야 함. 정상이어도 이 버전이 합격을 내보내지 않는다는 경고(`warn`)로 표시 |

## 6. PLC 연결

### 6.1 한 사이클

모든 방식에서 사이클은 같습니다. PLC는 명령 7워드를 쓰고, 게이트웨이는 상태 18워드를 씁니다. 게이트웨이는 명령 워드를 쓰지 않습니다. 이 절이 워드 배치와 신호 순서의 기준이며, 주소는 [6.2절](#62-방식별-주소)에 있습니다.

| 명령 워드 | 이름 | 값 |
| --- | --- | --- |
| 0 | 부품 번호 | 0 없음, 1~65535 |
| 1 | PLC 하트비트 | 250 ms 정도마다 1 증가, 65535 다음 0 |
| 2 | 세션 | PLC가 시작될 때마다 1 증가(정전 유지), 65535 다음 1 |
| 3 | 발생 번호 | 검사를 요청할 때마다 1 증가. 65535를 쓴 뒤에는 세션을 올리고 1부터 |
| 4 | 단계 | 0 요청 없음 또는 포기, 1 검사 요청, 2 준비를 받음, 3 결과를 받음 |
| 5 | 시작 표시 | 명령을 바꿀 때 가장 먼저 1 증가(65535 다음 1) |
| 6 | 완료 표시 | 명령을 모두 바꾼 뒤 가장 나중에 시작 표시와 같은 값 |

| 상태 워드 | 이름 | 값 |
| --- | --- | --- |
| 0 | 응답 번호 | 이 상태가 가리키는 부품 번호. 대기 중에는 0 |
| 1 | 검사 중 | 1 검사 중, 0 완료 또는 대기 |
| 2 | 결과 | 2 불합격, 3 재검. 이 버전은 1(합격)을 쓰지 않습니다 |
| 3 | 게이트웨이 하트비트 | 순회마다 1 증가 |
| 4 | 오류 | 0 정상, 1 동기화, 2 대기 확인 없음, 3 기한 초과, 4 검사 실패 |
| 5~12 | 결정 ID | 128비트, 상위 워드부터. 각 워드를 4자리 16진수로 이으면 서버의 결정 ID. 부품에 응답할 때는 그 부품의 결정이 있을 때만 채워지고, 모두 0이면 결정 없는 재검. 대기 중에는 가장 최근 결정 ID가 남으므로 부품 기록에 쓰지 않음 |
| 13, 14 | 세션, 발생 번호 | 이 상태가 답하는 요청. PLC가 쓴 값을 그대로 돌려줍니다 |
| 15 | 단계 | 0 대기, 1 준비(이제 촬영해도 됨), 2 완료(결과를 읽어도 됨) |
| 16, 17 | 시작 표시, 완료 표시 | 명령의 표시와 같은 규칙으로 게이트웨이가 씁니다 |

**검사를 시작하는 신호는 부품 번호가 아니라 새 발생 번호입니다.** 부품 번호는 되풀이될 수 있지만 세션과 발생 번호의 짝은 되풀이되지 않습니다. 같은 짝을 다시 쓰거나 더 작은 발생 번호를 쓰면 오류 2와 재검입니다.

**여러 워드는 한 번에 바뀌지 않습니다.** 시작 표시와 완료 표시가 다른 상태는 쓰는 중이므로 읽지 마십시오. 표시가 같고 세션과 발생 번호가 지금 요청과 같을 때만 단계와 결과를 읽습니다. 하트비트는 표시와 관계없이 바뀝니다. 명령을 쓸 때는 시작 표시, 내용, 완료 표시 순서를 지키십시오. 게이트웨이는 표시가 바뀌지 않은 채 달라진 명령을 처리하지 않습니다.

| 순서 | PLC | 게이트웨이 |
| --- | --- | --- |
| 1 | 대기(단계 0)와 오류 0을 확인하고 새 발생 번호와 단계 1을 씁니다 | |
| 2 | | 부품을 등록하고 단계 1(준비)을 씁니다 |
| 3 | 준비를 읽고 단계 2를 쓰며, **이때 처음 카메라에 촬영 신호를 냅니다** | |
| 4 | | 사진을 검사하고 결과와 단계 2(완료)를 씁니다 |
| 5 | 결과를 한 번 읽고 단계 3을 씁니다 | |
| 6 | 부품 번호를 0으로 내립니다 | 단계 0(대기)을 씁니다 |

1. 기동하거나 복구하면 세션을 1 올리고, 배출을 재검 쪽에 두고, 부품 번호와 단계를 0으로 씁니다. 시작하기 전에 남아 있던 명령과 상태는 세션이 달라 쓰이지 않습니다.
2. 한 번에 한 부품만 검사합니다. 결과를 받을 때까지 부품 번호와 발생 번호를 유지하고, 짧은 펄스는 쓰지 않습니다.
3. **모든 부품은 재검 상태로 시작합니다.** PLC의 부품 타이머가 끝나기 전에 온전한 완료 상태를 읽으면 결과를 정합니다. 오류 0이고 결과 2이면 불합격, 그 밖은 모두 재검입니다. 한 번 정한 결과는 다시 읽거나 바꾸지 않습니다.
4. 게이트웨이 하트비트가 멈추거나 부품 타이머가 끝나면 PLC가 스스로 재검을 정하고 단계 0을 씁니다.
5. PLC가 단계 3을 쓰지 않으면 게이트웨이는 결과가 전달되지 않은 것으로 봅니다(상태 파일의 `notTaken`, `lastTaken`).

**불합격은 사라지지 않습니다.** 사진 두 장, 기한 초과, 파일 정리 실패, PLC 쓰기 실패가 겹쳐도 서버가 답한 불합격은 결정 ID와 함께 MQTT와 상태 파일에 남습니다. 기한이 지난 뒤 온 불합격은 PLC가 아직 그 부품의 요청을 유지하고 있을 때만 상태 워드를 불합격으로 바꾸며, 다음 부품의 결과를 덮어쓰지 않습니다. PLC 연결이 끊겼다 이어졌을 때 같은 요청이 그대로 있으면 불합격을 다시 씁니다.

**기한은 라인 쪽이 지킵니다.** 게이트웨이는 `deadline`에서 `send_margin`을 뺀 시각에 그 부품을 닫습니다. 그때까지 판정이 없으면 재검과 오류 3을 쓰고 상태 파일의 `late`에 셉니다. 재시도는 처음 정한 기한 안에서만 하며, 요청마다 그 순간 남은 시간을 질의 항목 `remainingMs`(정수 밀리초)로 보냅니다.

**재검의 이유는 상태 워드로 구별할 수 없습니다.** 서버가 다른 사진을 판정 중이거나(`inference_busy`) 추론 제한 시간을 넘겼거나(`timeout`) 모델이 재검으로 판정한 경우, 모델의 합격을 재검으로 낮춘 경우(`capture_unproven`)는 모두 결과 3, 오류 0입니다. 오류 0은 결정 ID를 부품 기록에 써도 된다는 뜻이므로 이 경우들에 오류 번호를 붙이지 않았습니다. 이유는 서버의 결정 기록(결정 ID로 찾음), MQTT 알림의 `reasons`, 게이트웨이 상태 파일의 `lastReasons`(마지막 부품만)에서 확인하십시오. PLC의 재검 수만으로 원인을 정하지 마십시오. 상태 파일의 `lastReasons`에서 첫 사유가 `capture_unproven`이면 모델은 합격으로 판정했습니다.

검사 서버는 라인 사진을 한 번에 한 장 판정합니다. 판정 중에 다른 요청이 도착하면 즉시 재검(`inference_busy`)으로 답합니다. 장비마다 라인 키를 따로 발급하십시오. 키 하나당 분당 120회까지 요청할 수 있습니다. 겹치거나 한도를 넘어 판정하지 못한 수는 [라인 응답 시간](line-response.md)에서 봅니다.

요청에 `remainingMs`(선택)를 넣으면 서버가 부품의 남은 시간을 압니다. 요청을 보내는 시점에 그 부품에 남은 시간을 밀리초 정수로 적어 `timeoutSeconds`처럼 주소의 쿼리로 보냅니다. 서버는 요청을 받은 때부터 단조 시계로 시간을 줄여 세고, 이 값과 `timeoutSeconds` 가운데 짧은 쪽을 판정 시간의 한도로 씁니다. 응답을 보내기 전에 남은 시간이 다 지나면 합격이 아니라 재검(`timeout`)으로 답합니다. 요청이 서버까지 오는 시간과 응답이 돌아가는 시간은 서버가 알 수 없으므로 장비의 기한은 그대로 지켜야 합니다. 같은 요청 키로 다시 보낼 때는 그때 남은 시간을 넣습니다. 값이 달라도 같은 요청으로 봅니다. 이 항목을 보내지 않으면 `timeoutSeconds`만 적용합니다.

요청에 `capture=unproven`을 넣으면 서버는 그 요청에 **합격으로 답하지 않습니다.** 사진이 이 부품의 트리거로 찍힌 것임을 장비가 증명할 수 없다는 뜻이며, 다른 항목처럼 주소의 쿼리로 보냅니다. 모델이 합격으로 본 사진도 재검(`capture_unproven`)으로 기록하고 답합니다. 목록, 내려받기, 통보, 집계, 재전송이 모두 같고 시운전에도 예외가 없습니다. 모델의 불합격은 그대로 불합격입니다. 사진과 모델의 판정은 기록에 남아 재검 목록에서 사람이 확정하며, 여기서 확인한 불량은 모델이 놓친 불량으로 셉니다. 사람이 합격으로 확정하면 기록은 그 사람의 합격이 되지만 재전송에는 여전히 재검으로 답합니다. 이 버전은 증명을 받아들이지 않으므로 `proven`을 비롯한 다른 값도 `unproven`과 똑같이 처리합니다. 재전송에만 이 항목이 있어도 앞서 저장한 자동 합격은 재검이 됩니다. 이 항목을 보내지 않는 요청은 이전과 같습니다.

자동 합격 보류(변화 감지)나 사람의 불합격이 저장을 기다리는 동안 같은 프로젝트의 라인은 합격으로 답하지 않습니다. 보류 여부를 요청의 제한 시간(`timeoutSeconds`) 안에 확인하지 못한 경우도 같습니다. 이때의 응답은 재검(`stop_unconfirmed`)이며 사진은 재검 목록에 올라갑니다. 저장이 끝나면 다음 사진부터 평소대로 판정합니다. 판정을 기록하지 못하면 HTTP 503(`decision_pending`)으로 답하며 그 부품은 재검입니다.

부품 간격이 짧으면 이 재검이 늘어납니다. 개발 서버(논리 CPU 24개, CPU 판정, 1분 부하 24~46)에서 1280×960 사진을 라인 키 하나로 일정한 간격으로 보냈을 때 이 재검이 처음 나온 간격은 분류 0.3~0.4초, 이상 영역 0.4~0.6초였습니다. 같은 간격이라도 부하에 따라 재검이 나오거나 나오지 않았으므로 보장하는 간격이 아닙니다. 실제 장비, 사진, 모델과 부하로 시운전에서 재검 수를 세고 부품 간격을 정하십시오.

다음 ST는 모든 방식에 공통입니다. 변수 이름을 각 방식의 주소에 연결합니다([6.2절](#62-방식별-주소)).

```text
(* 명령 7워드: CmdPart, PlcBeat, CmdSession, CmdOccurrence, CmdPhase, CmdBegin, CmdEnd.
   상태 18워드: Reply, Busy, Result, GwBeat, Err, 결정 ID 8워드, ReplySession, ReplyOccurrence,
   ReplyPhase, ReplyBegin, ReplyEnd. 스캔을 시작할 때 상태를 한 번 복사해 그 값만 씁니다. *)
(* Session: 정전 유지. FirstScan: PLC가 시작된 뒤 첫 스캔에서만 참. *)
(* PhotoReady: 부품이 촬영 위치에 있음. Eject: 0 재검, 1 합격, 2 불합격. *)
Photo := FALSE;                                                (* 카메라 트리거 출력 *)
Eject := 0;                                                    (* 모든 스캔은 재검에서 시작 *)
IF FirstScan THEN                                              (* 시작 전의 명령과 응답은 쓰지 않음 *)
  Session := Session MOD 65535 + 1;
  Occurrence := 0; Trig := 0; Phase := 0; Step := 0;
END_IF;
BeatTimer(IN := NOT BeatTimer.Q, PT := T#250MS);
IF BeatTimer.Q THEN PlcBeat := PlcBeat + 1; END_IF;          (* 65535 다음 0 *)

GwWatch(IN := GwBeat = LastGwBeat, PT := T#3S);
IF GwBeat <> LastGwBeat THEN LastGwBeat := GwBeat; END_IF;
GwAlive := NOT GwWatch.Q;
Whole := ReplyBegin = ReplyEnd AND ReplySession = Session;     (* 쓰는 중이거나 다른 세션의 응답은 버림 *)

CASE Step OF
  0: (* 대기 확인 *)
     Trig := 0;
     PartTimer(IN := FALSE);
     IF GwAlive AND Whole AND ReplyPhase = 0 AND Err = 0 AND PhotoReady THEN
       Part := Part MOD 65535 + 1;
       IF Occurrence = 65535 THEN Session := Session MOD 65535 + 1; Occurrence := 0; END_IF;
       Occurrence := Occurrence + 1;                            (* 발생 번호가 트리거입니다 *)
       Trig := Part;
       Phase := 1;                                              (* 검사 요청 *)
       Step := 1;
     END_IF;
  1: (* 준비와 결과 대기: 부품 번호 유지 *)
     PartTimer(IN := TRUE, PT := T#8S);
     IF NOT GwAlive OR PartTimer.Q THEN
       Phase := 0;                                              (* 재검: 이 부품을 포기 *)
       Step := 2;
     ELSIF Whole AND ReplyOccurrence = Occurrence AND Reply = Part THEN
       IF ReplyPhase = 1 AND Phase = 1 THEN
         Phase := 2;                                            (* 준비를 받음 *)
         Photo := TRUE;                                         (* 한 스캔만 촬영 *)
       ELSIF ReplyPhase = 2 THEN
         IF Err = 0 AND Result = 2 THEN Eject := 2;
         ELSIF Err = 0 AND Result = 1 AND Phase = 2 THEN Eject := 1; END_IF;
         Phase := 3;                                            (* 이 발생의 결과를 받음 *)
         Step := 2;
       END_IF;
     END_IF;
  2: (* 부품 번호를 내림. Phase는 다음 요청까지 유지 *)
     Trig := 0;
     Step := 0;
END_CASE;

IF Trig <> CmdPart OR Session <> CmdSession OR Occurrence <> CmdOccurrence OR Phase <> CmdPhase THEN
  CmdBegin := CmdBegin MOD 65535 + 1;                           (* 시작 표시를 먼저 *)
  CmdPart := Trig;
  CmdSession := Session;
  CmdOccurrence := Occurrence;
  CmdPhase := Phase;
  CmdEnd := CmdBegin;                                          (* 완료 표시를 마지막에 *)
END_IF;
```

`Photo`는 `준비`를 받은 스캔에서 한 번만 참입니다. 카메라 입력의 최소 펄스 폭보다 길게 유지하는 출력에 연결하십시오. 이보다 먼저 촬영하면 그 사진은 앞 부품의 것으로 취급되어 이 부품은 사진 없이 재검이 됩니다.

`Session`은 정전 유지 변수로, `FirstScan`은 PLC가 운전을 시작한 첫 스캔에서만 참인 신호로 연결하십시오. 세션이 유지되지 않으면 재시작 앞뒤의 요청을 구별하지 못합니다.

예제는 결과 1(합격)도 처리하지만 이 버전의 게이트웨이는 1을 쓰지 않습니다. PLC에서 결과 1을 지금 사용하지 않도록 막아 두어도 됩니다.

**`Eject`는 `Step = 2`인 스캔의 값을 그 부품의 결과로 저장해 배출기에 넘기십시오.** 그 밖의 스캔에서는 항상 재검(0)입니다. 대기 단계의 `Eject := 0;`을 빼면 안 됩니다. 게이트웨이 PC의 전원이나 통신이 끊기면 PLC에는 마지막 상태 워드가 그대로 남고 예제는 대기 단계에 머뭅니다. 이때 `Eject`를 되돌리지 않으면 마지막 부품의 결과가 뒤따르는 모든 부품에 적용됩니다. 배출기도 저장된 결과가 없는 부품은 재검 쪽으로 보내야 합니다.

`PartTimer`는 게이트웨이 `deadline`(기본 7초)보다 길게, 배출기까지의 이동 시간보다 짧게 둡니다.

### 6.2 방식별 주소

| 방식 | 명령(PLC가 씀) | 상태(게이트웨이가 씀) | 비고 |
| --- | --- | --- | --- |
| `modbus-server` | 게이트웨이 HR 0~6 (FC16) | 게이트웨이 IR 0~17 (FC04) | PLC가 게이트웨이에 접속. 장치 번호 1. 주소는 PDU 기준 0부터(40001 표기면 HR 0 = 40001) |
| `modbus-client` | PLC HR 0~6 (게이트웨이가 FC03으로 읽음) | PLC HR 7~24 (게이트웨이가 FC16으로 씀) | 게이트웨이가 PLC에 접속. 장치 번호 1 |
| `opcua-server` | `Command` UInt16[7] | `Status` UInt16[18] | `opc.tcp://GATEWAY:PORT/modu/`(게이트웨이 주소와 포트), 네임스페이스 `urn:modu:line:v1`, 문자열 NodeId |
| `melsec-3e`, `melsec-3e-ascii` | D100~D106 | D107~D124 | 워드 장치 D, W, R, ZR. 일괄 읽기 0401, 일괄 쓰기 1401 |
| `xgt-fenet` | %DB200~%DB213 (%DW100~%DW106) | %DB214~%DB249 (%DW107~%DW124) | 연속 바이트 읽기·쓰기, 포트 2004 |
| `ethernet-ip` | 태그 `ModuCommand` INT[7] | 태그 `ModuStatus` INT[18] | 포트 44818, 경로 `1,0`(백플레인, CPU 슬롯 0) |
| `ethernet-ip-io` | 출력 조립체 150, INT 7개 | 입력 조립체 100, INT 18개 | 구성 조립체 151(크기 0), UDP 2222 |

주소는 `command`, `status`로 바꿀 수 있습니다. 25워드가 다른 용도와 겹치지 않게 둡니다. 명령 영역과 상태 영역이 겹치면 게이트웨이가 시작하지 않습니다.

- **MELSEC**: 이더넷 설정에서 MC 프로토콜용 TCP 포트(예 5000)를 열고, 통신 데이터 코드를 바이너리 또는 ASCII로 설정과 맞춥니다. RUN 중 쓰기를 허용합니다.
- **XGT**: FEnet 모듈의 전용 서비스(포트 2004)를 켜고, 쓰기를 허용합니다.
- **EtherNet/IP 명시적**: 컨트롤러 범위 태그 `ModuCommand`(INT[7])와 `ModuStatus`(INT[18])를 만들고 외부 접근을 읽기/쓰기로 둡니다. 게이트웨이는 세션을 등록한 뒤 연결 없는 메시지로 읽고 씁니다.
- **EtherNet/IP 암시적**: I/O 구성에 Generic Ethernet Module을 추가합니다. 통신 형식 Data-INT, 입력 조립체 100 크기 18, 출력 조립체 150 크기 7, 구성 조립체 151 크기 0, 입력 연결은 유니캐스트, 전자 키 사용 안 함, RPI는 10 ms 이상을 권장합니다. 명령은 `O.Data[0..6]`, 상태는 `I.Data[0..17]`입니다. 게이트웨이는 연결 시간 제한(RPI × 4 × 2^배수) 동안 출력이 오지 않거나 PLC가 Idle이면 PLC 연결을 잃은 것으로 보고 진행 중인 부품을 재검으로 닫습니다. 게이트웨이는 ODVA 제조사 번호가 없어 제조사 0으로 응답합니다.

**이전 버전에서 바뀐 주소**

| 방식 | 이전 명령 / 상태 | 이 버전의 명령 / 상태 |
| --- | --- | --- |
| `modbus-server` | HR 0~1 / IR 0~12 | HR 0~6 / IR 0~17 |
| `modbus-client` | HR 0~1 / HR 2~14 | HR 0~6 / HR 7~24 |
| `opcua-server` | UInt16[2] / UInt16[13] | UInt16[7] / UInt16[18] |
| `melsec-3e`, `melsec-3e-ascii` | D100~D101 / D102~D114 | D100~D106 / D107~D124 |
| `xgt-fenet` | %DB200~%DB203 / %DB204~%DB229 | %DB200~%DB213 / %DB214~%DB249 |
| `ethernet-ip` | INT[2] / INT[13] | INT[7] / INT[18] |
| `ethernet-ip-io` | INT 2개 / INT 13개 | INT 7개 / INT 18개 |

명령 0~1과 상태 0~12의 뜻은 그대로이고 나머지 워드가 추가됐습니다. `site.toml`에 `status`를 직접 적은 현장은 주소를 다시 정하십시오.

### 업데이트할 때 설치 담당자가 확인할 것

이전 PLC 프로그램은 이 버전과 함께 쓸 수 없습니다. 이전 프로그램이 부품 번호만 올리면 검사가 시작되지 않고, PLC의 부품 타이머가 재검을 정합니다. 설비를 멈추고 다음 순서로 바꾸십시오.

1. 라인에 부품이 없는 상태에서 배출을 막고, 진행 중이던 부품은 모두 재검으로 처리합니다.
2. 게이트웨이와 수집기를 멈추고 두 프로그램을 모두 새 버전으로 바꿉니다.
3. PLC 프로그램을 [6.1절](#61-한-사이클)의 7워드·18워드 예제로 바꾸고, 새 명령·상태 영역 25워드를 0으로 지웁니다. 이전 상태 워드가 남아 있던 주소가 새 명령 영역에 들어갑니다.
4. PLC를 다시 시작해 세션이 1 늘었는지 확인합니다.
5. 게이트웨이를 시작하고 상태 파일의 `lastResult`가 비어 있고 `passes`가 0인지 확인합니다. 이전 실행의 마지막 결과는 새 실행의 결과가 아닙니다.
6. MQTT를 쓰면 이전 버전이 보내지 못한 합격을 확인합니다. 게이트웨이는 시작할 때 대기열의 합격을 `set_aside` 표에 따로 보관하고, 같은 순번으로 사유 `capture_unproven`의 재검을 보냅니다. 불합격과 재검은 그대로 보냅니다. MES가 이미 반영한 이전 버전의 합격은 바뀌지 않으므로, 해당 부품을 합격으로 둘지는 품질 담당자가 정하십시오.
7. 이전 버전의 `discarded/` 폴더에 사진이 있으면 확인한 뒤 옮기거나 삭제합니다. 이 버전은 그 사진을 검사하지도 지우지도 않습니다.
8. 점검 명령을 실행하고, 알려진 합격 부품이 재검, 불합격 부품이 불합격으로 나오는지 확인합니다. PLC가 결과 1을 받은 적이 없어야 합니다.

### 6.3 OPC UA

인증서 파일을 설정하지 않으면 익명 서버입니다. 익명은 설비 전용망에서만 씁니다. 서명·암호화를 쓰면 다음이 모두 필요합니다.

- 게이트웨이 인증서와 키(PEM), 신뢰할 PLC 인증서를 둔 폴더, `key.env`의 `MODU_LINE_PLC_PASSWORD`.
- 보안 정책은 Basic256Sha256 서명·암호화 하나입니다. 암호화되지 않은 채널은 세션을 받지 않습니다.
- PLC 클라이언트는 사용자 이름 `plc`와 위 암호로 접속합니다. 신뢰 폴더에 없는 인증서, 유효 기간 밖의 인증서, 틀린 암호, 익명은 거부합니다.

```sh
# 3) OPC UA 인증서
cfg="$HOME/.config/modu-line"
mkdir -p "$cfg/opcua/trusted"
openssl req -x509 -newkey rsa:2048 -sha256 -days 825 -nodes \
  -keyout "$cfg/opcua/gateway-key.pem" -out "$cfg/opcua/gateway.pem" \
  -subj "/CN=modu-line-gateway" \
  -addext "subjectAltName=URI:urn:modu:line:gateway" \
  -addext "keyUsage=critical,digitalSignature,nonRepudiation,keyEncipherment,dataEncipherment" \
  -addext "extendedKeyUsage=serverAuth,clientAuth"
chmod 600 "$cfg/opcua/gateway-key.pem"
```

PLC 인증서는 PEM으로 바꿔 `trusted` 폴더에 둡니다(`openssl x509 -inform der -in plc.der -out "$cfg/opcua/trusted/plc.pem"`). `site.toml`에는 다음을 넣습니다.

```text
mode = "opcua-server"
opcua_certificate = "/home/LINE_USER/.config/modu-line/opcua/gateway.pem"
opcua_key = "/home/LINE_USER/.config/modu-line/opcua/gateway-key.pem"
opcua_trust = "/home/LINE_USER/.config/modu-line/opcua/trusted"
```

### 6.4 같은 요청 키로 다시 보낼 때

게이트웨이는 모든 요청에 `capture=unproven`을 붙이므로 서버와 게이트웨이 가운데 어느 쪽도 합격으로 답하지 않습니다. 아래의 합격 응답은 이 항목 없이 SDK로 서버를 직접 부르는 프로그램에 해당합니다. **SDK의 응답을 PLC나 배출기의 합격 신호로 쓰지 마십시오.** SDK는 사진이 어느 부품의 것인지, 결과가 그 부품에 전달됐는지 확인하지 않습니다.

게이트웨이와 SDK는 응답을 받지 못하면 같은 요청 키로 사진을 다시 보냅니다. 서버는 그 요청 키의 판정 기록을 찾아 **현재 판정**을 돌려줍니다. 처음 보낸 응답을 그대로 되풀이하지 않습니다. 현재 판정이 합격이면 그 합격을 지금 내보내도 되는지 다시 묻고, 안 되면 HTTP 200의 `재검`과 사유 하나로 답합니다. 장비는 오류를 따로 처리하지 않고 응답의 `verdict`대로 부품을 보내면 됩니다. 사유는 아래와 같습니다. 이때 자동 합격이던 판정 기록도 같은 사유의 `재검`으로 바뀌어 통보와 집계가 라인이 받은 답과 같아집니다(기록의 `passStopped`에 처음 사유가 남습니다). 원인이 사라져도 그 기록은 스스로 합격으로 돌아가지 않습니다. 사람이 합격으로 확정한 기록은 재전송에만 재검으로 답하고 기록은 바꾸지 않습니다.

| 사유 | 재전송에 합격으로 답하지 않는 이유 |
| --- | --- |
| `pass_rule_changed`, `normal_label_changed`, `inspection_region_changed` | 판정한 뒤 판정 기준, 양품 라벨, 검사 영역이 바뀌었습니다. 원래대로 되돌린 경우도 같습니다. |
| `model_not_designated`, `redesignation_confirmation_required` | 운영 모델이 바뀌었거나 다시 지정되었습니다. |
| `drift_hold` | 사진이 도착한 뒤 변화 감지로 자동 합격을 보류한 적이 있습니다. 보류를 이미 해제한 경우와, 접수할 때의 상태가 기록에 없는 이전 버전의 합격도 같습니다. |
| `drift_collecting`, `drift_no_reference`, `drift_calculation_failed` | 변화 감지가 그 라인의 사진 200장을 아직 확인하지 못했거나, 비교 기준이 없거나, 최근 사진을 확인하지 못하고 있습니다. |
| `pass_candidate_held`와 현장 근거의 사유 | 저장 평가나 현장 확인 결과가 자동 합격 기준을 더 이상 충족하지 않습니다. |
| `stop_unconfirmed` | 자동 합격 보류나 사람의 불합격을 저장하는 중입니다. |
| `capture_unproven` | 장비가 사진이 이 부품의 촬영임을 증명하지 못합니다. |
| `timeout` | 부품의 남은 시간이 지났습니다. |

- 처음 응답이 합격이었더라도 그 뒤 사람이 그 판정을 불합격으로 고쳤다면 재전송의 응답은 `불합격`입니다. 합격으로 돌아오지 않습니다.
- 처음 응답 뒤에 판정이 바뀐 응답에는 `changedAfterFirstReply`가 들어 있습니다. `firstVerdict`와 `firstReasons`는 처음 응답의 판정과 사유이고 `changedAt`은 마지막으로 고친 시각입니다. 사람이 고친 판정을 되돌려 처음 판정과 같아진 뒤에도 이 항목은 남습니다.
- 사람은 자신이 내린 확정만 되돌릴 수 있습니다. 되돌리면 그 확정만 취소되고 재전송의 응답은 남은 판정입니다. 앞서 다른 사람이 확정한 판정이 있었으면 그 판정이 다시 섭니다. 사람이 한 번 판단한 기록은 되돌려도 **모델의 자동 합격으로 돌아가지 않습니다.** 사람의 판정이 하나도 남지 않으면 기록은 `재검`이 되어 사람의 확정을 기다리고(사유 `REVIEW`), 재전송의 응답도 `재검`입니다. 다른 사람이 내린 판정을 되돌리려 하면 그 판정은 되돌려지지도 지워지지도 않고 다른 의견으로 기록되어, 그 판정을 한 사람이 바꾸거나 담당자가 이견을 정리할 때까지 `재검`(사유 `conflicting_decisions`)입니다. 다른 사람의 불합격이 남아 있는 기록에 합격을 보내도 같습니다: 합격은 다른 의견으로 기록되고 기록은 `재검`입니다. 담당자의 정리는 이력에 `settlement`와 사유(`reason`)로 남습니다. 판정 기록의 이력에도 되돌림(`undo`)이 아니라 다른 의견(`disagreement`)으로 남습니다. 이 응답에도 `changedAfterFirstReply`가 들어 있습니다. 자동 불합격을 합격으로 고쳤다가 되돌리면 자동 불합격으로 돌아갑니다. 이어받은 합격은 원래 판정이 그대로일 때만 다시 섭니다.
- 자동 합격이 답으로 남아 있는 기록(아무도 판정하지 않은 기록)은 **같은 사진에 대해 사람이 내린 다른 판정이 이를 부정하지 않을 때만** 합격으로 답합니다. 폴더 검사나 실시간 검사에서 같은 사진(같은 화소)을 사람이 불합격으로 판정했거나 사람들의 판정이 서로 다르면, 그리고 같은 파일 이름의 다른 사진에 내린 가장 최근 판정이 불합격이면 재전송의 응답은 `재검`이고 사유는 `conflicting_decisions`입니다. 서버는 이때 그 판정 기록도 `재검`으로 바꿉니다(기록의 `sourceDecisionChanged`에 사유와 시각이 남습니다). 그때부터 집계·수율·CSV에서 합격으로 세지 않고, 재검 목록에 올리며, 운영 알림 `line_pass_withdrawn`을 보냅니다. 그 다른 판정이 나중에 취소되어도 기록은 스스로 합격으로 돌아가지 않습니다. 사람이 그 기록을 확정한 뒤의 재전송은 그 판정으로 답합니다.
- 처음 응답이 모델의 자동 합격이었고 그 판정 기록을 아무도 고치지 않았더라도 같은 규칙을 씁니다. 그 뒤 폴더 검사나 실시간 검사에서 같은 사진을 사람이 불합격으로 확정했거나 사람들의 판정이 서로 다르면(두 사람 확인에서 다른 의견이 난 경우 포함) 재전송의 응답은 `재검`, 사유는 `conflicting_decisions`입니다. `changedAfterFirstReply`가 들어 있고 `changedAt`은 null입니다. 같은 사진을 새 요청 키로 보낼 때와 같은 결과입니다. 이 경우에도 판정 기록은 위와 같이 `재검`으로 바뀌고 알림이 나갑니다. 다른 라인 기록에서 같은 사진(픽셀이 같은 사진)을 사람이 불합격으로 판정했거나, 사람의 판정을 되돌려 재검이 되었거나, 의견이 갈려 재검인 경우도 같습니다: 요청 키와 부품 번호가 달라도 새 요청은 자동 합격하지 않습니다. 사진을 판정한 뒤 응답을 저장하기 직전에 그런 판정이 들어온 경우에도 저장하는 순간 다시 대조하므로 첫 응답부터 `재검`입니다. 응답과 판정 기록의 `fieldAssignment.automaticPass`는 첫 응답이 자동 합격이었는지를 나타냅니다. 사람의 판정으로는 바뀌지 않습니다. 모델은 합격으로 보았지만 라인에 합격을 주지 않았거나 장비가 전달하지 못했다고 알린 기록은 이 값이 `false`이고 `fieldAssignment.passWithheld`가 `true`입니다. 어느 쪽이든 사람이 불량으로 확인하면 모델이 놓친 불량으로 셉니다. 지금의 판정은 `verdict`를 보십시오.
- 처음 응답이 사람의 합격을 이어받은 `합격`(`carriedDecision`이 있는 응답)이었는데 그 사람의 판정이 바뀌었거나 의견이 갈렸다면, 재전송에는 `재검`(`source_decision_changed`)으로 답합니다. 서버는 그 요청의 판정 기록을 `재검`으로 바꾸고(기록의 `sourceDecisionChanged`에 사유와 시각, 이어받았던 판정이 남습니다) 재검 목록에 올리며, 운영 알림 `line_pass_withdrawn`을 웹훅과 메일로 보냅니다. 장비가 이미 받은 답은 서버가 바꿀 수 없으므로, 이 알림을 받으면 해당 부품이 이미 배출되었는지 확인하십시오. 사람이 그 기록을 다시 확정한 뒤의 재전송은 그 판정으로 답합니다. 그 확정을 되돌려도 서버는 이어받았던 판정을 계속 따라가므로, 원래 판정이 바뀐 기록은 합격으로 돌아가지 않습니다. 원래 판정이 바뀌면 그 기록에서 사람이 합격으로 확정했더라도 그 합격을 거둡니다. 부품을 확인했다고 적고 다른 사람이 동의한 합격이었다면 사유는 `conflicting_decisions`입니다. 이전 버전에서 기록된 이어받은 합격은 업데이트할 때 한 번 대조하며, 원래 판정을 확인할 수 없는 기록은 사유 `unverified_source`로 재검이 됩니다. 이때의 알림은 기록마다가 아니라 건수(`count`)를 적은 한 건입니다.
- 사진을 판정하는 동안 판정 기준이나 검사 영역이 바뀐 경우에는 첫 응답부터 합격으로 답하지 않습니다.
- 요청 키는 처음 사용한 라인 키에 속합니다. 다른 라인 키가 같은 요청 키를 보내면 사진과 조건이 같아도 HTTP 409(`idempotency_conflict`)로 거절하며 그 부품은 재검입니다. **장비에 새 라인 키를 발급해 교체하면 이전 라인 키로 보낸 요청 키로는 다시 보낼 수 없습니다.** 응답을 받지 못한 요청이 없는지 확인한 뒤 교체하고, 남은 부품은 새 요청 키로 보내거나 재검하십시오. 라인 키를 기록하지 않던 이전 버전에서 저장한 판정은 어느 장비의 요청인지 알 수 없으므로, 프로젝트에 발급한 라인 키가 하나뿐일 때(회수한 키도 셉니다)만 재전송에 답하고 그 밖에는 같은 오류로 거절합니다.
- 처음 응답이 모델의 자동 합격이었으면 **지금 같은 사진을 새로 보내도 자동 합격할 수 있을 때만** 재전송에 합격으로 답합니다. 그 사이 현장 확인에서 놓친 불량이 나왔거나 저장된 평가가 기준에 못 미치게 된 경우처럼 자동 합격이 멈췄으면 응답은 `재검`이고, `changedAfterFirstReply`에 처음 응답이 들어 있습니다. 사람이 합격으로 확정한 기록은 그 판정으로 답합니다. 다만 같은 사진을 다른 검사나 다른 라인 기록에서 사람이 불합격으로 판정했거나 의견이 갈렸으면 재전송에는 `재검`(`conflicting_decisions`)으로 답합니다. 되돌리기로 돌아온 합격도 같습니다.
- 부품 번호(`partId`)를 붙여 보낸 요청은 사람의 판정을 이어받지 않습니다. 폴더 검사나 실시간 검사에서 사람이 판정한 사진과 같은 사진(같은 화소)이 부품 번호와 함께 들어오면, 그 판정이 합격이든 불합격이든 응답은 `재검`이고 사유는 `same_photo_other_part`입니다. 이 규칙이 없던 이전 버전에서 합격으로 답한 요청을 다시 보내도 같습니다. 다른 부품에 같은 사진이 들어온 것은 카메라가 멈추었거나 이전 사진을 다시 보내고 있다는 신호일 수 있으므로 카메라와 촬영 신호를 확인하십시오. 부품 번호 없이 보낸 요청과 폴더 검사에서 같은 사진에 사람의 판정을 이어받는 규칙은 그대로입니다.
- 변화 감지가 자동 합격을 보류한 뒤 담당자가 그 전의 합격을 다시 확인하도록 보내면, 그 요청의 판정 기록도 `재검`(사유 `drift_recheck`)이 되어 재전송의 응답은 `재검`입니다. 기록의 `sourceDecisionChanged`에 사유와 시각이 남습니다. 장비가 이미 받은 합격은 바뀌지 않으므로 [해당 부품이 어디에 있는지 확인](drift-watch.md)하십시오.
- `decisionId`와 `photoHash`는 처음 응답과 같습니다. 게이트웨이와 SDK는 받은 응답의 `verdict`만 PLC에 씁니다.
- 응답에는 서버가 그 요청 키로 저장한 부품 번호 `partId`가 처음 응답과 재전송에 똑같이 들어 있습니다(검사 유형이나 현장 표본 기준과 무관, 부품 번호 없이 보낸 요청은 null). Python SDK는 이 값이 자신이 보낸 부품 번호와 다르거나 없으면 합격을 재검으로 바꿉니다(사유 `part_unverified`). 불합격과 재검은 부품 번호를 대조하지 못해도 그대로 씁니다. 이 값을 돌려주지 않는 이전 버전의 서버에 연결하면 합격은 모두 재검이 됩니다.
- 프로젝트의 두 사람 확인 대상으로 뽑힌 사진은 한 사람이 합격으로 판정해도 재전송의 응답이 `재검`입니다(사유 `second_check_pending`). 첫 판정자가 아닌 다른 사람이 합격으로 확인한 뒤의 재전송부터 `합격`(사유 `operator_decision`)으로 답합니다. 다른 사람이 불합격으로 판정해 의견이 갈리면 누군가 다시 확정할 때까지 `재검`(사유 `conflicting_decisions`)입니다. 사람의 불합격은 한 사람의 판정으로 바로 `불합격`으로 답합니다.
- 서버는 `합격`을 기록한 뒤 첫 응답을 보내기 전에 재전송과 **똑같은 확인**을 한 번 더 합니다. 판정 기록과 같은 사진에 대한 사람의 판정, 판정 기준, 검사 영역, 저장된 평가, 자동 합격 보류, 남은 시간을 봅니다. 그 사이 하나라도 합격을 막게 되었으면 첫 응답부터 `재검`입니다. 확인하지 못하면(판정 기록을 읽을 수 없는 경우 등) 첫 응답과 기록은 `재검`이고 사유는 `not_delivered`입니다.
- 첫 응답을 아직 보내는 중인 요청 키를 다시 보내면 HTTP 503(`decision_pending`)입니다. 잠시 뒤 다시 보내십시오.
- 재전송이 `재검`으로 바뀌는 자동 합격은 판정 기록 목록과 내려받기에서도 `재검`으로 표시합니다. 처음 응답은 `changedAfterFirstReply`에 남습니다. 판정 기준이나 검사 영역, 운영 모델이 바뀌었거나 변화 감지로 보류한 경우는 그 부품의 판정이 새로 나온 것이 아니므로, 라인이 다시 요청하기 전까지 처음 판정대로 표시합니다.
- 처음에 합격으로 답한 요청의 판정 기록을 찾을 수 없으면 서버는 HTTP 409와 `decision_record_missing`으로 거절합니다. SDK는 200이 아닌 응답을 모두 재검으로 돌려줍니다.

#### 전달하지 못한 합격

서버는 합격을 먼저 **재검(`not_delivered`)** 으로 기록하고, 응답을 부품의 남은 시간 안에 내보낸 뒤에 합격으로 확정합니다. 그 전에 서버가 멈추거나, 장비가 연결을 끊었거나, 남은 시간이 지난 뒤에 응답이 나갔으면 기록은 재검으로 남습니다. 목록, 내려받기, 통보, 집계, 재전송이 모두 이 기록을 읽으므로 어디에도 합격으로 나오지 않습니다. 이런 기록은 재검 목록에 올라가며, 부품을 직접 확인한 사람이 확정할 수 있습니다. 서버는 응답이 장비에 실제로 닿았는지까지는 알 수 없습니다.

장비가 합격 응답을 받고도 PLC에 전하지 못했으면 같은 라인 키로 서버에 알립니다.

```text
POST /api/v2/projects/<프로젝트>/line-answers/not-delivered
{"requestKey": "처음 보낸 요청 키", "decisionId": "응답의 decisionId", "reason": "plc_not_accepted"}
```

| `reason` | 뜻 |
| --- | --- |
| `plc_not_accepted` | PLC가 결과를 받지 않았습니다. |
| `deadline_passed` | 결과를 쓰기 전에 부품의 기한이 지났습니다. |
| `restart` | 결과를 전하기 전에 라인 PC나 게이트웨이가 다시 시작했습니다. |
| `capture_unproven` | 사진이 이 부품의 촬영인지 증명할 수 없어 합격을 쓰지 않았습니다. |

합격 기록은 사유 `not_delivered`의 재검이 되고, 그 뒤의 재전송도 재검입니다. 사람이 합격으로 확정한 기록도 같습니다. 사람의 판정 이력은 지워지지 않으며, 부품을 다시 확인한 사람이 새로 확정할 수 있습니다. 불합격이나 재검인 기록은 그대로 둡니다. 이 요청으로 합격이 되는 기록은 없고, 여러 번 보내도 결과가 같습니다. 응답은 `decisionId`, `verdict`, `reasons`입니다. 모르는 요청 키는 HTTP 404, 요청 키와 맞지 않는 `decisionId`는 409(`decision_mismatch`), 다른 라인 키의 요청은 409(`idempotency_conflict`)로 거절합니다. 결과가 아직 정해지지 않은 요청은 503(`decision_pending`)이므로 잠시 뒤 다시 보내십시오.

#### 기록하지 못한 불합격

모델이 불합격으로 본 결과는 응답을 만들기 전에 먼저 저장합니다. 그 뒤 판정 기록을 쓰지 못하거나 서버가 다시 시작해도, 같은 요청 키로 다시 보낸 사진을 새로 판정하지 않고 저장한 불합격으로 답합니다. 다시 보내지 않은 불합격은 서버가 재검 기록(`not_delivered`)으로 남기며 `modelVerdict`는 `NG`입니다. 시간 초과로 재검을 답한 뒤에 모델이 불합격을 낸 경우에도 그 재검 기록에 모델의 판정과 사진을 더합니다. 이미 보낸 응답과 기록의 판정은 바꾸지 않습니다.

`changedAfterFirstReply`가 있는 응답을 받았다면 처음 응답으로 이미 배출한 부품이 있는지 확인하십시오. 재전송 조건과 거절 응답은 [라인 판정 재전송](administrator.md#라인-판정-재전송)에 있습니다.

## 7. 오류 코드별 조치

### 7.1 PLC 상태의 오류 워드

| 오류 | 뜻 | 조치 |
| --- | --- | --- |
| 0 | 정상. 결과 3(재검)이면 모델이 재검으로 판정했거나, 모델의 합격을 재검으로 낮췄습니다 | 서버 결정 기록의 사유를 확인합니다. `capture_unproven`은 이 버전에서 정상입니다. |
| 1 | 기동, 연결 복구, PLC 하트비트 정체, 이전 요청 정리 중 | 진행 중 부품은 재검입니다. PLC 하트비트 증가와 게이트웨이 서비스 상태를 확인하고 대기 확인을 다시 받습니다. |
| 2 | 대기 확인 없이 검사를 요청했거나, 이미 쓴 발생 번호를 다시 썼거나, 게이트웨이 기동 때 요청이 이미 올라와 있었습니다 | 그 부품은 재검입니다. 대기 확인을 받은 뒤 발생 번호를 1 올려 요청하는지, 세션이 정전 유지되는지 확인합니다. |
| 3 | 부품 기한 초과(사진이 오지 않았거나 서버가 늦음, 또는 PLC가 `준비`를 받지 않음) | 그 부품은 재검입니다. 늦게 온 불합격은 PLC가 그 요청을 유지하는 동안에만 전달됩니다. 수집기 로그의 `closed without a frame`, 카메라 트리거 배선, 서버 응답 시간, 스풀 디스크 속도를 확인합니다. |
| 4 | 사진 읽기, 인증, 네트워크, 서버 응답 검증 실패, 한 부품에 사진 두 장(불합격은 제외), 찍힌 시각을 확인할 수 없는 사진 | 그 부품은 재검입니다. 점검 명령으로 키, 인증서, 시각을 확인하고 게이트웨이 로그의 원인 문장을 봅니다. |

### 7.2 판정이 끝나지 않는다는 경고

운영 현황이나 통보에 `받은 사진의 판정이 끝나지 않습니다`가 나오면 사진 한 장의 판정이 1분 넘게 끝나지 않은 상태입니다. 서버는 라인 사진을 한 번에 한 장 판정하므로 그 판정이 끝날 때까지 **이 서버에 연결한 모든 라인이 재검(`inference_busy`)으로 답합니다.** 합격은 나가지 않습니다. 경고에는 판정이 끝나지 않는 사진을 보낸 라인의 이름이 나옵니다. 다른 프로젝트의 라인이면 이름 대신 `다른 프로젝트의 라인`으로 표시합니다. 그동안 사진을 보낸 다른 라인에도 같은 경고가 나옵니다.

1. 라인 작업자는 부품을 모두 재검으로 보냅니다. 라인을 멈출지는 현장 기준에 따라 정합니다.
2. 서버 관리자에게 경고의 라인 이름과 발생 시각을 알립니다.
3. 서버 관리자는 모든 라인 담당자와 중단 시간을 합의하고 서비스 계정에서 `systemctl --user restart modu-team`을 실행합니다. 다시 시작하는 동안 보낸 사진은 응답을 받지 못하므로 재검입니다. 진행 중이던 폴더 검사와 학습도 함께 중단되므로 다시 시작한 뒤 상태를 확인합니다.
4. 부품 한 개를 보내 정상으로 답하는지 확인한 뒤 자동 배출을 재개합니다. 같은 경고가 다시 나오면 재시작을 되풀이하지 말고 운영 모델과 서버 장치(GPU)를 점검하십시오.

판정이 늦게라도 끝나면 경고는 저절로 사라집니다. 서버가 스스로 다시 시작하지는 않습니다. 라인 입력 재개로는 이 상태가 풀리지 않습니다.

### 7.3 판정할 수 없는 사진

유효한 라인 키와 함께 부품 번호(`partId`)나 요청 키(`Idempotency-Key`)를 보낸 요청은 사진을 판정할 수 없어도 **항상 재검 기록을 남깁니다.** 응답은 HTTP 200의 `재검`이고 사유는 아래와 같습니다. 같은 요청 키로 다시 보내면 같은 기록으로 답합니다. 결정 기록에서 부품 번호와 라인 이름으로 부품을 찾으십시오. 부품 번호 없이 요청 키만 보냈으면 응답의 `decisionId`를 장비의 기록과 맞추어 찾습니다. 기록에는 부품 번호, 라인, 시각, 파일 이름, 사유가 남습니다. 끝까지 받은 사진은 사진 해시도 남습니다. 사진 자체는 보관하지 않습니다.

| 사유 | 뜻 | 조치 |
| --- | --- | --- |
| `unsupported_depth` | 16비트처럼 밝기 단계가 8비트를 넘는 사진 | 카메라의 픽셀 형식을 8비트로 바꿉니다. |
| `multiple_frames` | 한 파일에 사진이 여러 장 | 한 장씩 저장하도록 바꿉니다. |
| `unsupported_format` | PNG, JPEG, BMP, TIFF, WebP가 아닌 형식 | 저장 형식을 바꿉니다. |
| `derived_image`, `synthetic` | 화질 개선 사진이나 합성 사진 | 촬영한 원본을 보냅니다. |
| `unreadable` | 사진으로 열 수 없거나 중간이 깨진 파일 | 카메라 프로그램의 저장과 전송을 확인합니다. |
| `too_large` | 50 MiB를 넘거나 화소 수가 너무 많은 사진 | 해상도나 압축을 조정합니다. |
| `no_photo` | 요청에 사진이 없음, 빈 파일, 사진 양식이 아닌 요청 | 장비가 사진을 `file` 항목으로 보내는지 확인합니다. |
| `photo_incomplete` | 사진이 끝까지 도착하지 않음 | 장비와 서버 사이의 연결을 확인합니다. 같은 요청 키로 사진 전체를 다시 보내도 이 재검으로 답합니다. |
| `invalid_request_key` | 부품 번호는 있으나 요청 키의 형식이 올바르지 않음 | 요청 키를 고칩니다. 이 경우에만 재전송이 새 기록을 남깁니다. |

라인 키가 올바르지 않은 요청은 기록 없이 거절합니다. 부품 번호와 요청 키가 모두 없는 요청에는 이 규칙을 적용하지 않습니다. 어느 부품인지 알 수 없으므로 기록 없이 거절할 수 있습니다(HTTP 413, 422). 운영 모델이 없거나 다른 모델을 지정한 요청, 양품 라벨이 없는 프로젝트의 요청, `partId` 말고 다른 항목의 값이 올바르지 않은 요청은 사진과 관계없는 설정 오류이므로 부품 번호가 있어도 HTTP 오류로 거절하며 기록을 남기지 않습니다. 그 부품은 재검입니다.

### 7.4 점검 명령

| 항목 | 표시 | 조치 |
| --- | --- | --- |
| `config` | 설정 값이 올바르지 않습니다 | 표시된 값을 [3절](#3-카메라-수집기-설정)·[4절](#4-plc-게이트웨이-설정)과 대조합니다. |
| `key-file` | 다른 계정이 읽을 수 있습니다 | `chmod 600 ~/.config/modu-line/key.env ~/.config/modu-line/camera.env` |
| `key-file` | `MODU_LINE_PLC_PASSWORD` 값이 필요합니다 | 서명·암호화 OPC UA를 쓰면 `key.env`에 `MODU_LINE_PLC_PASSWORD=` 한 줄을 넣습니다(게이트웨이는 `key.env`만 읽습니다). |
| `certificate` | 신뢰할 수 없습니다 / 유효 기간이 지났습니다 / 이름이 다릅니다 | `certificate`에 서버 인증서를 발급한 CA 파일을 지정하고, `inference_url`의 이름이 인증서에 있는지 확인합니다. 만료는 서버 관리자에게 알립니다. |
| `line-key` | 라인 키를 거부했습니다 | 키가 회수되었거나 다른 프로젝트의 키입니다. 새 키를 발급합니다. |
| `line-key` | 경로가 올바르지 않습니다 | `inference_url`이 `/api/v2/projects/PROJECT/models/MODEL/infer` 형식인지 확인합니다. |
| `line-key` | 요청이 너무 많아 잠시 거절했습니다 | 1분 뒤 다시 실행합니다(라인 키는 분당 120회). |
| `clock` | 서버 시각과 차이가 납니다 | `timedatectl`로 시간 동기화를 켭니다. 결정 기록의 시각이 어긋납니다. |
| `plc` | PLC 하트비트가 바뀌지 않습니다 | PLC 프로그램의 하트비트 증가와 명령 주소를 확인합니다. |
| `plc` | 게이트웨이가 시운전 모드로 실행 중입니다 | 중단된 시운전이 남긴 상태입니다. 모든 부품이 재검이 됩니다. 게이트웨이 서비스를 다시 시작합니다. |
| `plc` | PLC가 접속하는지와 하트비트는 확인하지 못했습니다 | 오류가 아닙니다. 게이트웨이가 서버인 방식이라 시작 전에는 연결을 볼 수 없습니다. 서비스를 시작한 뒤 점검 명령을 다시 실행합니다. |
| `plc` | 포트를 이미 사용 중입니다 / 주소가 이 컴퓨터의 주소가 아닙니다 | 다른 프로그램이나 이미 실행 중인 게이트웨이가 포트를 쓰고 있거나 `host`가 틀렸습니다. 게이트웨이가 실행 중이면 `site.toml`에 `status_file`을 지정합니다. |
| `plc` | OPC UA 인증서·개인 키·신뢰 폴더를 읽지 못했습니다 | `opcua_certificate`, `opcua_key`, `opcua_trust`의 경로와 권한, 신뢰 폴더의 PEM 파일을 확인합니다. |
| `plc` | 명령 워드를 읽지 못했습니다 | 주소·포트·설비망, MC 포트 설정, XGT 전용 서비스, EtherNet/IP 경로를 확인합니다. 괄호 안 코드는 아래 표를 봅니다. |
| `spool` | 스풀 폴더가 다릅니다 | `site.toml`과 `camera.toml`의 `spool`을 같게 둡니다. |
| `camera` | 카메라를 열지 못했습니다 / 찾지 못했습니다 | GenTL 생산자 경로, 일련번호, 케이블과 전원, RTSP 주소와 계정을 확인합니다. |
| `config` | 자유 촬영 카메라에는 settle_s(초)를 반드시 지정하십시오 | [3절](#3-카메라-수집기-설정)의 방법으로 지연을 재서 `camera.settle_s`에 넣습니다. |
| `config` | HTTP·HTTPS 사진 주소(image)는 사용할 수 없습니다 | 수집기와 `spool`을 쓰거나 `image`에 이 PC의 사진 파일 경로를 지정합니다. |
| `plc` | 명령 워드를 바꾸면서 시작 표시와 완료 표시를 바꾸지 않습니다 | 이전 PLC 프로그램이거나 표시를 쓰지 않는 프로그램입니다. [6.1절](#61-한-사이클)의 예제로 바꿉니다. |
| `plc` | PLC가 결과를 받았다고 확인하지 않은 부품이 있습니다(경고) | PLC 프로그램이 결과를 읽은 뒤 단계 3을 쓰는지, 기한 안에 읽는지 확인합니다. |
| `config` | PLC 명령 영역(7워드)과 상태 영역(18워드)이 겹칩니다 | [6.2절](#62-방식별-주소)의 주소로 `command`와 `status`를 다시 정합니다. |
| `spool` | unattributed 폴더에서 검사를 기다립니다(경고) | 부품 사이에 자동으로 검사합니다. 수가 줄지 않으면 검사 서버 연결을 확인합니다. |
| `spool` | 부품을 알 수 없는 사진에서 불합격이 나왔습니다(경고) | 서버 결정 기록에서 부품 번호가 없는 불합격의 사진과 시각을 보고 그 무렵 지나간 부품을 확인합니다. |
| `spool` | 전달하지 않은 합격을 서버에 아직 알리지 못했습니다(경고) | 서버 연결과 버전을 확인합니다. 이전 버전의 서버에서만 나타납니다. |
| `camera`, `spool` | 이 버전은 라인에서 합격을 내보내지 않습니다(경고) | 오류가 아닙니다. 모든 카메라와 사진 파일 방식에 표시합니다. |
| `camera` | 하드웨어 트리거 카메라의 사진에 카메라 시각(타임스탬프)이 없습니다 | 카메라 설정 도구에서 장치 타임스탬프(청크 데이터의 Timestamp 또는 카메라의 타임스탬프 기능)를 켜거나 `camera.trigger`를 `software`로 바꿉니다. |

### 7.5 PLC가 돌려준 오류

| 방식 | 코드 | 뜻 |
| --- | --- | --- |
| MELSEC | `MC end code 0xC051` | 읽기·쓰기 점수가 범위 밖 |
| MELSEC | `0xC056` | 주소가 장치 범위를 넘음 |
| MELSEC | `0xC059` | 명령 또는 부명령을 지원하지 않음(3E 프레임, Q/L 호환 설정 확인) |
| MELSEC | `0xC05B` | CPU가 그 장치를 읽거나 쓸 수 없음 |
| MELSEC | `0xC05C` | 요청 내용 오류(비트 장치를 16의 배수가 아닌 곳에서 워드로 사용) |
| MELSEC | `0xC050` | ASCII 코드 설정 불일치 |
| XGT | `XGT error code 0x0003` | 그 CPU에 없는 장치 |
| XGT | `0x0004` | 장치 범위를 넘는 주소 |
| XGT | `0x0075`~`0x0078` | 헤더, 길이, 체크섬, 명령 오류(전용 서비스 설정 확인) |
| EtherNet/IP | 일반 상태 `0x05`, `0x04` | 태그 이름 또는 경로 오류(`route`, 태그 이름 확인) |
| EtherNet/IP | 확장 상태 `0x2107` | 태그 형식 불일치(INT 배열인지 확인) |
| EtherNet/IP 암시적 | 연결 거부 `0x0106` | 다른 스캐너가 이미 연결을 가지고 있음 |
| EtherNet/IP 암시적 | `0x0111` | RPI가 1 ms~10 s 밖 |
| EtherNet/IP 암시적 | `0x0114` | 전자 키 불일치(키 사용 안 함으로 설정) |
| EtherNet/IP 암시적 | `0x0117`, `0x0118` | 조립체 번호 오류(입력 100, 출력 150, 구성 151) |
| EtherNet/IP 암시적 | `0x0123`, `0x0124`, `0x0127`, `0x0128` | 연결 형식 또는 크기 오류(입력 유니캐스트, 크기 18·7 INT) |

## 8. 시운전 체크리스트

PLC가 읽은 결과와 응답 시간, 장애 시험을 기록하려면 [라인 시운전 기록](commissioning.md)의 준비 절차를 먼저 확인하십시오.

- [ ] 점검 명령에 `fail`이 없습니다. `camera` 항목(`image` 방식은 `spool` 항목)은 이 버전이 합격을 내보내지 않는다는 경고(`warn`)입니다.
- [ ] 설비를 멈춘 상태에서 PLC 주소, 워드 수, 바이트 순서를 대조합니다. 한 부품을 요청하고 게이트웨이 로그의 `part=1`을 확인합니다. PLC를 다시 시작할 때마다 세션이 1 느는지 확인합니다.
- [ ] 카메라 촬영 신호가 `준비`를 받은 뒤에만 나가는지 PLC 기록으로 확인합니다.
- [ ] 노출, 이득, 픽셀 형식이 `camera.toml`의 값으로 카메라에 쓰였는지 카메라 도구로 확인합니다.
- [ ] 하드웨어·소프트웨어 트리거 카메라: 수집기를 시작한 뒤 수집기 상태 파일의 `timestamps`가 `true`이고, 다섯 번째 부품부터 `clockVerified`가 `true`이며 `untimed`가 늘지 않는지 확인합니다. 계속 늘면 카메라 타임스탬프 설정과 네트워크 지연을 확인합니다.
- [ ] 알려진 불합격 부품의 PLC 결과가 불합격(2)이고, 알려진 합격 부품의 PLC 결과가 재검(3), 서버 기록의 사유가 `capture_unproven`인지 확인합니다. 부품 번호와 결정 ID도 서버 결정 기록과 대조합니다.
- [ ] `image` 방식: 번호를 올리기 전에 저장한 사진이 그 부품에 쓰이지 않고 `unattributed/`를 거쳐 `inspected/`로 옮겨지는지 확인합니다.
- [ ] 카메라 케이블 분리, 서버 인증서 오류, 라인 키 회수, PLC 케이블 분리, 게이트웨이 재시작, PLC 재시작을 각각 해 보고 진행 중 부품이 재검인지 확인합니다.
- [ ] 대기 확인 없이 다음 발생 번호로 요청하면 오류 2와 재검인지 확인합니다.
- [ ] 목표 택트로 10분 흘려 처리량과 최대 지연을 재고, 재검이 배출 시점 전에 정해지는지 확인합니다.

## 9. 현장 반나절 점검

개발 서버의 시뮬레이터로 확인하지 못한 것은 실물 PLC의 주소 설정과 스캔 주기, 실물 카메라의 트리거 배선과 시각 정보, 현장 네트워크, 배출기입니다. 카메라 한 대와 PLC 한 대로 다음을 확인합니다.

| 시간 | 확인 |
| --- | --- |
| 0:00~0:30 | 설치와 점검 명령 여덟 항목 |
| 0:30~1:15 | PLC 주소표와 래더의 대기 확인, 준비, 결과 확인, 재검 분기, 하트비트 정체 때 재검 |
| 1:15~2:00 | 카메라 설정 반영, 하드웨어 트리거 한 번에 사진 한 장, 합격 부품이 재검(`capture_unproven`)으로 나오는지 |
| 2:00~2:45 | 알려진 부품 20개를 흘려 PLC 결과와 결정 기록 대조 |
| 2:45~3:30 | 케이블 분리, 서비스 재시작, PLC 재시작, 키 회수 때 재검 |
| 3:30~4:00 | 목표 택트 처리량, 최대 지연, 배출 시점과의 여유 |

## 10. 측정값

개발 서버에서 1920×1080 합성 JPEG를 종류별로 100회씩 판독했습니다. 검사 사진에서 직접 읽을 때 추가되는 시간의 중앙값과 95백분위수는 DataMatrix 13.08·15.34 ms, QR 코드 15.88·21.11 ms, Code 128 18.42·23.20 ms였습니다. JPEG 압축 해제를 포함하며 카메라 전송 시간은 제외했습니다. 별도 코드 카메라를 쓰면 검사 사진이 도착하기 전에 끝난 판독 시간은 추가되지 않습니다. 현장에서는 코드가 흐리거나 없는 사진을 포함해 트리거부터 응답까지 직접 재십시오.

개발 서버(24코어, 다른 작업과 공유)의 루프백에서 프로토콜마다 120초 동안 부품을 연속으로 흘린 값입니다. 서버 추론은 즉시 답하는 대역, 카메라는 부품 등록 즉시 사진을 쓰는 대역이므로 실제 라인의 지연은 여기에 카메라와 모델 추론 시간이 더해집니다. 조건: `poll` 0.01초, `watchdog` 0.5초, `deadline` 1초, nice 10.

**아래 표는 명령 2워드·상태 13워드를 쓰던 이전 버전의 값입니다.** 이 버전은 `준비`를 주고받는 단계가 늘었고 새 상태를 세 번에 나누어 쓰므로 한 부품에 걸리는 시간이 더 깁니다. 이 버전의 값은 아직 재지 않았으므로 표의 값으로 택트를 정하지 말고 현장에서 재십시오.

| 방식 | 부품 | 중앙값 ms | p95 ms | p99 ms | 최대 ms | 분당 부품 | 누락 | 오판정 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| modbus-server | 3694 | 21.1 | 23.4 | 23.9 | 55.7 | 1846.7 | 0 | 0 |
| modbus-client | 3517 | 22.9 | 26.0 | 28.6 | 141.9 | 1758.3 | 0 | 0 |
| opcua-server | 3604 | 20.3 | 23.7 | 30.2 | 143.4 | 1801.9 | 0 | 0 |
| melsec-3e | 3637 | 22.6 | 23.6 | 25.9 | 151.8 | 1818.4 | 0 | 0 |
| melsec-3e-ascii | 3641 | 22.5 | 23.5 | 27.6 | 91.8 | 1820.1 | 0 | 0 |
| xgt-fenet | 3629 | 22.6 | 23.7 | 26.4 | 106.6 | 1814.3 | 0 | 0 |
| ethernet-ip | 3615 | 22.6 | 23.7 | 33.0 | 179.0 | 1807.3 | 0 | 0 |
| ethernet-ip-io (RPI 10 ms, 20초) | 382 | 28.9 | 39.3 | 41.4 | 41.8 | 1145.4 | 0 | 0 |

`ethernet-ip-io`는 명령과 상태가 RPI마다 오가므로 한 사이클이 RPI의 여러 배입니다. 실제 PLC의 스캔 주기와 RPI로 다시 잽니다.
