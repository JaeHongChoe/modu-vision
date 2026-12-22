# 라인 연결

카메라와 PLC를 검사 서버에 연결하는 절차입니다. 라인 PC에서 두 프로그램이 실행됩니다.

- **카메라 수집기**: 카메라에서 부품마다 사진 한 장을 받아 스풀 폴더에 둡니다.
- **PLC 게이트웨이**: PLC와 통신하며, 부품이 들어오면 그 부품의 사진을 라인 키로 검사 서버에 보내고 결과를 PLC에 씁니다.

두 프로그램은 판정을 만들지 않습니다. PLC에 합격이 나가는 경우는 지정한 운영 모델이 바로 그 부품의 사진을 검사하고 합격으로 판정했을 때뿐입니다. 통신 단절, 시간 초과, 사진 없음, 사진 두 장, 알 수 없는 응답은 모두 재검입니다.

[모의 장치 실행 절차](#모의-장치로-먼저-확인하기)로 실물 장비 없이 먼저 확인할 수 있습니다. Linux 절차와 명령은 개발 서버에서 시뮬레이터(PLC, 가짜 GigE 카메라, RTSP 서버)로 확인했습니다. 실물 PLC와 실물 카메라로 확인한 항목은 아직 없습니다. 현장에서 확인할 항목은 [9절](#9-현장-반나절-점검)에 있습니다.

## 1. 지원 범위

| 구분 | 지원 |
| --- | --- |
| 라인 PC | Windows 10/11 x64, 일반 CPython 3.13 또는 Linux x86_64, glibc 2.34 이상(Ubuntu 22.04, Debian 12, RHEL 9 이상), Python 3.13 |
| PLC | Modbus TCP(게이트웨이가 서버 또는 클라이언트), OPC UA(게이트웨이가 서버, 익명 또는 서명·암호화), MELSEC MC 프로토콜 3E(바이너리, ASCII), LS ELECTRIC XGT FEnet, EtherNet/IP 명시적 메시지(Logix 태그), EtherNet/IP 암시적 I/O(클래스 1, 게이트웨이가 어댑터) |
| 카메라 | GenICam(GigE Vision, USB3 Vision; GenTL 생산자 필요), RTSP, ONVIF(RTSP 주소 조회), UVC(Windows DirectShow, Linux Video4Linux2) |
| 트리거 | 하드웨어, 소프트웨어(GenICam), 자유 촬영(모든 종류) |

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
- Windows에서는 검사 서버 주소(`inference_url`)에 **HTTPS**를 사용합니다. 사진은 보호된 스풀이나 `{trigger}`가 파일 이름에 포함된 로컬 절대 경로(`image`)로 전달합니다. HTTP·HTTPS 사진 주소나 평문 HTTP 검사 서버 주소를 입력하면 점검이 실패하고 두 서비스 모두 시작하지 않습니다. 수집기도 시작할 때 `camera.toml`과 같은 폴더의 `site.toml`에서 주소를 확인합니다.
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

제거 스크립트는 서비스 등록을 해제하며 프로그램, 설정, 사진과 로그는 보존합니다. 업그레이드할 때는 설정과 키를 접근 권한이 제한된 위치에 백업하고 새 배포본과 휠로 **새 설치 폴더**를 지정해 설치합니다. 이미 있는 `site.toml`, `camera.toml`, `key.env`, `camera.env`는 바꾸지 않고 그대로 두었다고 출력합니다. 설정을 예시로 되돌리려면 `install.ps1`에 `-ReplaceConfiguration`을 붙입니다. 이때 이전 파일은 같은 폴더에 `.before-`와 시각을 붙여 남기므로, 키가 든 파일은 확인이 끝나면 지웁니다. 기존 경로의 소유자나 쓰기 권한이 허용 범위를 벗어나면 설치가 중단됩니다. 특히 공용 계정으로 운전했던 이전 버전은 기존 폴더를 분리해 보관하고 새로 설치하십시오. 설정값을 검토해 새 파일에 옮기고, 비밀이 노출됐을 가능성이 있으면 키와 암호를 교체합니다. 이전 사진과 스풀 요청은 새 운전 폴더에 복원하지 마십시오. 새 예시와 설정을 대조한 뒤 시작 전 점검, 서비스 시작과 재점검을 반복합니다. 완전히 철거할 때는 라인 키를 회수하고 보존 기간과 백업을 확인한 뒤 프로그램 폴더와 설정 폴더를 삭제합니다.

### Linux

서비스 계정으로 로그인해 저장소 루트에서 실행합니다. 인터넷이 없는 현장에서는 `constraints-linux-py313.txt`에 적힌 휠 19개를 미리 받아 한 폴더에 두고 그 폴더를 `WHEELS`로 지정합니다. 설치 명령은 해시가 다른 휠을 설치하지 않습니다.

이 명령 묶음은 처음 설치할 때 실행합니다. 다시 실행해도 이미 있는 `site.toml`, `camera.toml`, `key.env`는 바꾸지 않고 그대로 두었다고 출력합니다. 설정을 예시로 되돌리려면 `REPLACE_CONFIG=yes`를 지정해 실행합니다. 이때 이전 파일은 같은 폴더에 `.before-`와 시각을 붙여 남깁니다. 이전 `key.env`에는 라인 키가 들어 있으므로 확인이 끝나면 지웁니다. **운전 중인 라인 PC에서는 이 묶음을 실행하지 마십시오.** 프로그램 파일이 바뀝니다. 업그레이드는 [아래 순서](#linux-업그레이드)를 따르십시오.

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
    if [ "${REPLACE_CONFIG:-no}" != yes ]; then
      echo "기존 설정을 그대로 둡니다: $file"
      continue
    fi
    mv "$file" "$file.before-$stamp"
    echo "기존 설정을 옮겼습니다: $file.before-$stamp"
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
  -k test_every_part_gets_a_frame_made_after_it_was_armed
```

H.264와 MJPEG 두 시험이 끝나면 모의 서버도 종료됩니다. `2 passed`가 나오면 부품마다 요청 후 촬영한 사진을 받았습니다. `skipped`가 나오면 실행 파일 경로를 확인한 뒤 다시 시험합니다.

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
| `camera.settle_s` | 자유 촬영: 부품 등록 뒤 이 시간이 지나 찍힌 사진부터 사용 | 0.2 |
| `camera.stall_s` | 자유 촬영: 이보다 긴 사진 간격은 영상 재동기화로 봄 | 0.5 |
| `camera.retrigger_s` | 소프트웨어 트리거: 사진이 없으면 이 간격으로 다시 실행 | 0.5 |
| `camera.lost_s`, `camera.first_frame_s` | 자유 촬영과 소프트웨어 트리거: 사진이 이 시간 동안 없으면 카메라를 다시 엶(처음 연결은 `first_frame_s`). 하드웨어 트리거는 사진이 없는 것만으로 카메라를 다시 열지 않음 | 2, 8 |

이름이 `_s`로 끝나는 값은 0~10초입니다.

부품과 사진은 다음 규칙으로 묶습니다.

- 게이트웨이는 PLC 트리거를 받으면 그 트리거에만 쓰는 번호(토큰)를 스풀 폴더의 `armed.json`에 적고, 그 뒤에 PLC에 `검사 중`을 알립니다.
- **하드웨어 트리거**: PLC는 `검사 중`이 1이 된 것을 본 뒤에 카메라 트리거를 한 번 냅니다. 부품 등록 뒤 처음 찍힌 사진이 그 부품의 사진입니다. 한 부품에 사진이 두 장 오면 재검입니다. 찍힌 시각은 카메라 시각 정보(타임스탬프)로만 판단합니다. 앞 부품이 기한 초과로 닫힌 뒤 늦게 도착한 사진은 다음 부품에 쓰지 않습니다.
  - 카메라 시각을 주지 않는 카메라는 모든 부품이 재검입니다. 점검 명령의 `camera` 항목이 이 경우 실패합니다. 카메라 설정 도구에서 장치 타임스탬프(청크 데이터의 Timestamp 또는 카메라의 타임스탬프 기능)를 켜거나 `camera.trigger`를 `software`로 바꾸십시오. 수집기가 꺼져 있을 때 점검 명령은 소프트웨어 촬영 명령으로 사진 한 장을 받아 이를 확인하고, 수집기가 시작되면 촬영 방식은 설정값으로 돌아갑니다.
  - **카메라 시각 확인**: 카메라 시각과 이 PC 시각의 차이는 사진이 전달되는 데 걸린 시간에서 구합니다. 첫 사진은 네트워크에서 기다렸다 도착했을 수 있으므로, 전달 지연이 서로 일치하는 사진이 다섯 장째 도착해야 이 차이를 신뢰합니다. 그 전에 촬영한 부품은 사유 `camera_clock_unverified`로 재검입니다. 수집기가 시작되거나 카메라를 다시 연 뒤(케이블 분리, 카메라 재시작 포함) 적어도 처음 네 부품이 이에 해당하고, 전달 지연이 들쭉날쭉하면 더 늘어납니다. 그 뒤에는 정상으로 판정합니다. 수집기 상태 파일의 `clockVerified`가 `true`이면 확인을 마친 것입니다.
- **소프트웨어 트리거**: 수집기가 부품 등록 뒤 쌓여 있던 사진을 버리고 촬영 명령을 냅니다. 앞 부품에 낸 촬영 명령의 사진이 아직 오지 않았으면, 카메라 시각으로 확인한 사진만 씁니다. 확인할 수 없으면 그 부품은 재검입니다.
- **자유 촬영**: 부품 등록 뒤 `settle_s`가 지나 찍힌 첫 사진을 씁니다. 찍힌 시각은 카메라 또는 영상 스트림의 시각 정보로 정하므로 네트워크에서 늦게 도착한 사진이 다음 부품에 붙지 않습니다. 수집기가 시작되거나 영상이 끊겼다 이어진 직후(약 3초)에 등록된 부품은 재검입니다.
- 어느 부품에도 맞지 않는 사진은 버립니다. 사진이 없으면 그 부품은 기한 초과로 재검입니다. 카메라 시각 확인을 통과하지 못한 사진은 서버에 보내지 않고 사유 `camera_clock_unverified`로 재검입니다.
- 게이트웨이는 판정을 PLC에 쓰기 전에 스풀의 부품 등록을 먼저 거둔 뒤 사진 두 장 여부를 확인합니다. 두 작업은 스풀 폴더의 잠금 파일(`.spool.lock`)로 수집기의 파일 쓰기와 겹치지 않습니다. 등록을 거둔 뒤에는 수집기가 그 부품의 파일을 쓰지 않고, 그 뒤 발견된 파일은 `discarded/`로 옮겨 사용하지 않습니다. 정리 중 두 번째 사진의 표시가 발견되거나 정리를 마친 시점에 부품 기한이 지났으면 합격 대신 재검을 씁니다. 잠금 파일은 지우지 마십시오.

RTSP 카메라는 `settle_s`를 카메라의 노출부터 도착까지 걸리는 가장 짧은 시간보다 크게 둡니다. 시운전 때 [8절](#8-시운전-체크리스트)의 방법으로 잽니다. 개발 서버의 루프백 RTSP 서버에서는 0.3초로 부품 30개가 모두 그 부품 등록 뒤 찍힌 사진을 받았습니다.

H.264 영상은 ffmpeg에 들어 있는 FFmpeg 자체 디코더(LGPL)가 풉니다. 시험에는 x264가 없는 LGPL 빌드를 썼습니다.

### 부품에 인쇄한 코드로 부품 번호 확인하기

수집기를 사용하는 경우 DataMatrix, QR 코드, Code 128을 읽어 부품 번호로 보낼 수 있습니다. 두 서비스가 멈춘 상태에서 `site.toml`과 `camera.toml`의 첫 번째 대괄호 항목 위에 **같은** `part_code` 값을 넣으십시오. 생략하면 기존처럼 PLC 트리거 번호를 보냅니다.

| 두 파일의 설정 | 판독 위치 |
| --- | --- |
| `part_code = "photo"` | 검사 사진 |
| `part_code = "camera"` | 별도 코드 카메라가 같은 트리거로 찍은 사진 |
| `part_code = "both"` | 두 사진에서 읽은 번호가 일치해야 합니다. |

별도 카메라를 쓰면 `camera.toml`에 `[code_camera]`를 추가하십시오. `[camera]`와 같은 항목을 사용하고 장치 또는 일련번호로 두 카메라를 구분하십시오. 코드 카메라 암호는 `camera.env`의 `MODU_CODE_CAMERA_PASSWORD`에 저장합니다. Windows에서는 두 카메라 모두 프로그램의 절대 경로를 지정하십시오. 하드웨어 트리거 방식이면 두 카메라에 같은 부품의 촬영 신호를 한 번씩 보내십시오.

- 공백으로 시작하거나 끝나지 않는 UTF-8 문자열(1~128자)을 사용하십시오. 코드에 문자 인코딩(ECI)을 지정하려면 UTF-8 또는 ASCII만 사용하십시오. 그 밖의 인코딩을 지정한 코드와 UTF-8로 읽을 수 없는 코드는 `code_conflict`입니다. 두 코드는 바이트와 지정한 인코딩이 모두 같을 때만 같은 번호로 봅니다. 검사 서버가 응답에 돌려준 부품 번호가 요청과 일치해야 합격 처리합니다. PLC 응답 번호는 그대로 트리거 번호입니다.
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
| `poll`, `watchdog`, `deadline` | 순회 주기, 하트비트 감시, 부품 기한(초). `poll`은 0.01 이상이고 `watchdog`의 1/3보다 작아야 함. `watchdog`은 0.1~30, `deadline`은 `poll`보다 크고 120 이하 | 0.05, 2, 7 |
| `keep_frames` | 스풀에 남길 검사한 사진 수(0~100,000) | 200 |

**부품 기한과 서버의 시간 제한은 다릅니다.** 검사 서버는 요청마다 5초 안에 추론을 마치지 못하면 재검(사유 `timeout`)으로 답합니다. 이때 PLC가 읽는 값은 오류 0, 결과 3입니다. `deadline`만 늘려도 이 5초는 늘어나지 않습니다. 추론이 더 오래 걸리는 모델이면 `inference_url` 끝에 `?timeoutSeconds=10`처럼 붙입니다(0초 초과 30초 이하). `deadline`은 이 값에 사진을 받는 시간을 더한 것보다 길게, PLC의 부품 타이머는 `deadline`보다 길게 두십시오. 재검이 늘었다고 기한만 늘리지 말고 [결정 기록](administrator.md#5-결정-기록과-웹훅)의 사유를 먼저 확인합니다.

`image`의 `{trigger}`는 사진마다 PLC 트리거 번호로 바뀝니다.

- 로컬 경로에서는 파일 이름을 문자 그대로 사용하므로 대괄호(`[`, `]`)나 `*`가 들어간 이름도 그대로 찾고 정리합니다. Linux에서는 `{trigger}`를 폴더 이름에 둘 수 있습니다(예: `/data/검사 사진/{trigger}/frame.jpg`). 이때 `inspected/`와 `discarded/`는 `{trigger}` 바로 위 폴더에 만듭니다. Windows에서는 파일 이름에만 둘 수 있습니다.
- 게이트웨이가 시작할 때 사진 경로 형식에 맞는 기존 사진을 모두 `discarded/`로 옮깁니다. 재시작 전에 남은 사진으로 판정하지 않으므로, 시작 뒤에는 카메라 프로그램이 새로 촬영한 사진만 씁니다.
- HTTP 사진 주소에서는 `{trigger}`를 경로나 질의 문자열(`?` 뒤)에 넣으십시오. `#` 뒤의 내용은 카메라 서버에 전달되지 않으므로 `#`이 들어간 주소는 설정 오류입니다.

Linux에서는 HTTP 사진 주소를 계속 사용할 수 있습니다. 다만 `localhost` 등 루프백 HTTP 주소를 쓰면 점검 명령의 `spool` 항목에 경고가 표시됩니다. 사진 서버가 중지된 사이 같은 PC의 다른 계정이 그 포트를 열어 해당 부품 번호에 다른 사진을 제공할 수 있습니다. 여러 계정이 있는 PC에서는 서비스 계정만 쓸 수 있는 로컬 스풀을 사용하십시오.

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
3. 점검 명령으로 대기열과 브로커 인증을 확인하십시오. 점검 중에는 결과를 발행하지 않습니다. 시운전 때 MES에서 합격·불합격·재검과 연결 복구 후 지연 알림을 각각 확인하십시오.

게이트웨이는 PLC에 결과를 쓴 뒤 그 결과를 라인 PC의 대기열에 저장하고 UTF-8 JSON으로 발행합니다. 저장과 발행은 PLC 주기와 따로 진행하므로 디스크나 브로커가 느려도 PLC 응답은 늦어지지 않으며, 그때 알림은 늦게(`late=true`) 갑니다. QoS 1을 사용하며 브로커에 마지막 메시지를 보관하지 않습니다. 브로커 확인 응답을 받은 건만 대기열에서 지웁니다. 연결이 끊겨도 PLC 검사는 계속합니다.

모든 부품 결과를 알립니다. 모델 판정을 보낸 부품뿐 아니라 기한 초과, 검사 오류, 부품 번호 불일치, 사진 두 장, 코드 문제, 대기 확인 없는 트리거로 재검을 보낸 부품, PLC 연결이 끊겨 결과를 전하지 못한 부품(준비 안 됨)도 알립니다.

**MES 규칙: 한 부품 번호에 대해서는 가장 나중 메시지(같은 `stream`에서는 `sequence`가 가장 큰 메시지)만 유효하며, `verdict`가 합격이 아닌 메시지는 어떤 경우에도 합격이 아닙니다.**

**MES는 결과 주제만 구독하십시오. `commissioning: true`가 있는 메시지는 어떤 경우에도 판정이 아닙니다.** [시운전](commissioning.md) 중 게이트웨이는 결과를 결과 주제 뒤에 `/commissioning`을 붙인 시운전 주제로만 보내고, 메시지에 `commissioning: true`와 실행 번호 `run`을 담습니다. 대기열에 남았다가 나중에 보내도 주제와 표시는 그대로입니다.

| 필드 | MES 처리 방법 |
| --- | --- |
| `stream`, `sequence` | 대기열 식별자와 그 안에서 주제마다 따로 증가하는 순번입니다. 시운전 알림은 결과 주제의 순번을 쓰지 않습니다. 같은 `stream`과 `sequence`가 다시 오면 한 번만 반영하십시오. 대기열 파일을 새로 만들면 `stream`이 바뀌고 순번은 1부터 다시 시작합니다. |
| `cycle`, `trigger` | 검사 시도 식별자와 PLC 트리거 번호입니다. 같은 부품을 다시 검사하면 `cycle`이 다르므로 이전 시도와 구별됩니다. |
| `partId` | 게이트웨이가 직접 아는 부품 번호입니다. 부품 코드를 쓰면 게이트웨이가 읽은 코드, 쓰지 않으면 트리거 번호입니다. 서버 응답에 담긴 번호는 쓰지 않습니다. 합격·불합격뿐 아니라 기한 초과, 재검(`second_frame`, `camera_clock_unverified` 포함), 대기 확인 없는 트리거에도 같은 번호가 들어가므로, 같은 부품의 나중 재검이 앞선 합격을 대체합니다. 코드를 쓰는데 코드를 읽기 전에 끝난 결과는 비어 있습니다. 트리거 번호는 부품마다 고유하지 않습니다. 부품 번호가 없거나 다르면 통과시키지 마십시오. |
| `verdict`, `reasons` | 라인에 보낸 판정 값(합격, 불합격, 재검, 준비 안 됨)과 사유 목록입니다. 모델 판정이 없는 결과의 사유는 `deadline`(기한 초과), `inspection_error`(검사 오류), `part_unverified`(부품 번호 불일치), `second_frame`(한 카메라에서 사진 두 장, 감지 시점과 관계없음), `camera_clock_unverified`(카메라 시각 확인 전이거나 카메라 시각이 없어 촬영 시각을 확인할 수 없음), `not_armed`(대기 확인 없는 트리거), `plc_sync`(PLC 연결·하트비트 문제로 결과를 전하지 못함)입니다. |
| `decisionId`, `modelId`, `modelVersion`, `policyVersion` | 서버 판정 ID, 모델 ID, 모델 버전, 판정 기준 식별자입니다. 모델 판정이 없는 결과에서는 비어 있습니다. |
| `time`, `late` | 원래 판정 시각과 지연 여부입니다. 지연은 게이트웨이에 판정이 준비된 때부터 발행할 때까지 잽니다. PLC 쓰기, 대기열 저장, 브로커 지연이 모두 포함되며 1초를 넘으면 `late=true`입니다. 재접속·재시작 뒤의 알림과 앞선 알림이 남아 있을 때의 알림도 `late=true`입니다. **`late=true`인 합격은 어떤 경우에도 적용하지 마십시오.** |
| `missed` | 이 메시지 바로 앞에서 저장하지 못한 알림 수입니다. 누락 뒤 처음 발행하는 메시지에 같은 `stream` 안에서 한 번만 담깁니다. **0보다 크면 어떤 합격도 적용하기 전에 게이트웨이 상태(상태 파일의 `mqtt.lost`, `lastPart`, `lastResult`)와 PLC 기록으로 그 사이 부품을 대조하십시오.** |

대기열에 저장하지 못한 알림(디스크 오류, 2초 넘는 잠금이 세 번 연속 등)은 게이트웨이 로그에 기록하고 개수를 셉니다. 로그는 별도 스레드가 쓰므로 로그 기록이 늦어도 PLC 주기는 기다리지 않습니다. 개수는 상태 파일의 `mqtt.lost`, 점검 명령의 `mqtt` 항목(경고), 다음 메시지의 `missed`에 나타납니다. 확인 응답이 지연되면 대기열이 늘어납니다(상태 파일의 `mqtt.unsent`). 디스크 여유 공간과 게이트웨이 로그를 확인하십시오. 대기열을 삭제하면 미전송 결과가 사라지고 새 `stream`이 시작됩니다. 대기열 파일을 백업에서 되살리지 마십시오. 같은 `stream`에서 순번이 되돌아가 MES가 새 알림을 중복으로 버릴 수 있습니다. **수신처를 바꿀 때는 대기열 파일도 새로 지정해야 합니다.** 대기열은 만들어질 때의 `host`, `port`, `username`, `topic`, `insecure`를 기억합니다. 이 가운데 하나라도 바꾸고 같은 `outbox`를 쓰면 게이트웨이는 PLC 검사를 계속하지만 대기열을 열지 못해 **그 뒤의 알림을 모두 잃습니다**. 점검 명령의 `mqtt` 항목은 실패합니다. 기존 대기열의 전송을 마치고(`mqtt.unsent` 0) MES에서 마지막 순번을 확인한 다음, 게이트웨이를 멈추고 수신처와 함께 `outbox`를 아직 없는 새 파일 경로로 바꾸십시오. 새 `stream`이 시작되므로 MES에도 알립니다. 시작한 뒤 점검 명령으로 `mqtt`가 통과하는지 확인합니다. PLC에 결과를 쓴 직후 전원이 꺼지면 그 알림은 저장되지 않을 수 있습니다.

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
| `plc` | 게이트웨이가 PLC와 연결되어 있고 PLC 하트비트가 움직임. 게이트웨이가 꺼져 있으면 명령 워드를 읽음. PLC가 접속하는 방식(`modbus-server`, `opcua-server`, `ethernet-ip-io`)은 시작 전에 읽을 것이 없으므로 설정, 게이트웨이가 열 포트(TCP, `ethernet-ip-io`는 UDP도), OPC UA 인증서와 신뢰 폴더를 확인해 통과로 표시하고, 연결과 하트비트는 서비스를 시작한 뒤 다시 실행해서 확인한다고 적음 |
| `spool` | 스풀 폴더에 쓸 수 있고 두 설정의 폴더가 같음 |
| `camera` | 수집기가 카메라를 열었음. 수집기가 꺼져 있으면 GenICam 카메라를 찾거나 영상 한 장을 받음. 하드웨어 트리거 카메라는 사진에 카메라 시각이 있어야 함 |

## 6. PLC 연결

### 6.1 한 사이클

모든 방식에서 사이클은 같습니다. PLC는 명령 2워드를 쓰고, 게이트웨이는 상태 13워드를 씁니다. 게이트웨이는 명령 워드를 쓰지 않습니다.

| 워드 | 이름 | 값 |
| --- | --- | --- |
| 명령 0 | 트리거 | 0 대기, 1~65535 부품 번호 |
| 명령 1 | PLC 하트비트 | 250 ms 정도마다 1 증가, 65535 다음 0 |
| 상태 0 | 응답 번호 | 이 상태가 가리키는 트리거 |
| 상태 1 | 검사 중 | 1 검사 중, 0 완료 또는 대기 |
| 상태 2 | 결과 | 1 합격, 2 불합격, 3 재검 |
| 상태 3 | 게이트웨이 하트비트 | 순회마다 1 증가 |
| 상태 4 | 오류 | 0 정상, 1 동기화, 2 대기 확인 없음, 3 기한 초과, 4 검사 실패 |
| 상태 5~12 | 결정 ID | 128비트, 상위 워드부터. 각 워드를 4자리 16진수로 이으면 서버의 결정 ID |

1. 기동하거나 복구하면 배출을 재검 쪽에 두고 트리거를 0으로 씁니다.
2. 게이트웨이 하트비트가 움직이고 응답 번호 0, 검사 중 0, 오류 0이면 대기 확인입니다.
3. 부품이 오면 부품 번호를 쓰고 결과를 받을 때까지 유지합니다. 짧은 펄스는 쓰지 않습니다. 한 번에 한 부품만 검사합니다.
4. 응답 번호가 그 부품 번호이고 검사 중이 0이면 결과를 **한 번** 읽습니다. 오류 0이고 결과 1이면 합격, 오류 0이고 결과 2이면 불합격, 그 밖은 모두 재검입니다.
5. 게이트웨이 하트비트가 멈추거나 부품 기한을 넘기면 PLC가 스스로 재검을 정하고, 늦게 온 결과는 버립니다.
6. 트리거를 0으로 내리고 다음 대기 확인을 받습니다.

**게이트웨이나 서버가 답하지 않을 때 PLC가 읽는 값**

| 상황 | PLC가 읽는 상태 워드 |
| --- | --- |
| 서버가 5초 안에 추론을 마치지 못함, 다른 사진을 판정 중임 | 응답 번호 = 부품 번호, 결과 3, 오류 0 |
| 부품 기한까지 사진이나 서버 응답이 없음 | 응답 번호 = 부품 번호, 결과 3, 오류 3 |
| 서버에 연결하지 못함, 인증 실패, 요청 거절 | 응답 번호 = 부품 번호, 결과 3, 오류 4 |
| PLC 하트비트 정체, 연결 복구, 게이트웨이의 정상 종료와 기동 | **응답 번호 0**, 검사 중 0, 결과 3, 오류 1. 진행 중이던 부품 번호로는 답이 오지 않음 |
| 게이트웨이 PC의 전원이나 통신선이 끊김 | **마지막으로 쓴 값이 그대로 남음.** 앞 부품의 합격일 수도 있음 |

마지막 줄은 게이트웨이가 PLC 메모리에 쓰는 방식(`modbus-client`, `melsec-3e`, `melsec-3e-ascii`, `xgt-fenet`, `ethernet-ip`)에서 특히 중요합니다. PLC에는 통신이 끊겼다는 표시가 따로 없으며 게이트웨이 하트비트가 멈춘 것으로만 알 수 있습니다. 하트비트 감시, 응답 번호 대조, PLC의 부품 타이머를 하나라도 빼지 마십시오. 결과 워드만 읽어 배출을 정하면 불량이 통과할 수 있습니다.

검사 서버는 라인 사진을 한 번에 한 장 판정합니다. 판정 중에 다른 요청이 도착하면 즉시 재검(`inference_busy`)으로 답합니다. 장비마다 라인 키를 따로 발급하십시오. 키 하나당 분당 120회까지 요청할 수 있습니다.

다음 ST는 모든 방식에 공통입니다. 변수 이름을 각 방식의 주소에 연결합니다([6.2절](#62-방식별-주소)).

```text
(* Trig, PlcBeat: PLC가 쓰는 명령 2워드. Reply, Busy, Result, GwBeat, Err: 게이트웨이가 쓰는 상태 워드. *)
(* PhotoReady: 부품이 촬영 위치에 있음. Eject: 0 재검, 1 합격, 2 불합격. *)
BeatTimer(IN := NOT BeatTimer.Q, PT := T#250MS);
IF BeatTimer.Q THEN PlcBeat := PlcBeat + 1; END_IF;          (* 65535 다음 0 *)

GwWatch(IN := GwBeat = LastGwBeat, PT := T#3S);
IF GwBeat <> LastGwBeat THEN LastGwBeat := GwBeat; END_IF;
GwAlive := NOT GwWatch.Q;

CASE Step OF
  0: (* 대기 확인 *)
     Trig := 0;
     PartTimer(IN := FALSE);
     IF GwAlive AND Reply = 0 AND Busy = 0 AND Err = 0 AND PhotoReady THEN
       Part := Part MOD 65535 + 1;
       Trig := Part;
       Step := 1;
     END_IF;
  1: (* 결과 대기: 트리거 유지 *)
     PartTimer(IN := TRUE, PT := T#8S);
     IF NOT GwAlive OR PartTimer.Q THEN
       Eject := 0;  Step := 2;                                  (* 재검 *)
     ELSIF Reply = Part AND Busy = 0 THEN
       IF Err = 0 AND Result = 1 THEN Eject := 1;
       ELSIF Err = 0 AND Result = 2 THEN Eject := 2;
       ELSE Eject := 0; END_IF;
       Step := 2;
     END_IF;
  2: (* 결과를 한 번 넘기고 트리거를 내림 *)
     Trig := 0;
     Step := 0;
END_CASE;
```

하드웨어 트리거 카메라는 `Step = 1 AND Reply = Part AND Busy = 1`이 처음 참이 된 스캔에서 카메라 트리거 출력을 한 번 냅니다. `PartTimer`는 게이트웨이 `deadline`(기본 7초)보다 길게, 배출기까지의 이동 시간보다 짧게 둡니다.

### 6.2 방식별 주소

| 방식 | 명령(PLC가 씀) | 상태(게이트웨이가 씀) | 비고 |
| --- | --- | --- | --- |
| `modbus-server` | 게이트웨이 HR 0~1 (FC16) | 게이트웨이 IR 0~12 (FC04) | PLC가 게이트웨이에 접속. 장치 번호 1. 주소는 PDU 기준 0부터(40001 표기면 HR 0 = 40001) |
| `modbus-client` | PLC HR 0~1 (게이트웨이가 FC03으로 읽음) | PLC HR 2~14 (게이트웨이가 FC16으로 씀) | 게이트웨이가 PLC에 접속. 장치 번호 1 |
| `opcua-server` | `Command` UInt16[2] | `Status` UInt16[13] | `opc.tcp://GATEWAY:PORT/modu/`(게이트웨이 주소와 포트), 네임스페이스 `urn:modu:line:v1`, 문자열 NodeId |
| `melsec-3e`, `melsec-3e-ascii` | D100~D101 | D102~D114 | 워드 장치 D, W, R, ZR. 일괄 읽기 0401, 일괄 쓰기 1401 |
| `xgt-fenet` | %DB200~%DB203 (%DW100~%DW101) | %DB204~%DB229 (%DW102~%DW114) | 연속 바이트 읽기·쓰기, 포트 2004 |
| `ethernet-ip` | 태그 `ModuCommand` INT[2] | 태그 `ModuStatus` INT[13] | 포트 44818, 경로 `1,0`(백플레인, CPU 슬롯 0) |
| `ethernet-ip-io` | 출력 조립체 150, INT 2개 | 입력 조립체 100, INT 13개 | 구성 조립체 151(크기 0), UDP 2222 |

주소는 `command`, `status`로 바꿀 수 있습니다. 15워드가 다른 용도와 겹치지 않게 둡니다.

- **MELSEC**: 이더넷 설정에서 MC 프로토콜용 TCP 포트(예 5000)를 열고, 통신 데이터 코드를 바이너리 또는 ASCII로 설정과 맞춥니다. RUN 중 쓰기를 허용합니다.
- **XGT**: FEnet 모듈의 전용 서비스(포트 2004)를 켜고, 쓰기를 허용합니다.
- **EtherNet/IP 명시적**: 컨트롤러 범위 태그 `ModuCommand`(INT[2])와 `ModuStatus`(INT[13])를 만들고 외부 접근을 읽기/쓰기로 둡니다. 게이트웨이는 세션을 등록한 뒤 연결 없는 메시지로 읽고 씁니다.
- **EtherNet/IP 암시적**: I/O 구성에 Generic Ethernet Module을 추가합니다. 통신 형식 Data-INT, 입력 조립체 100 크기 13, 출력 조립체 150 크기 2, 구성 조립체 151 크기 0, 입력 연결은 유니캐스트, 전자 키 사용 안 함, RPI는 10 ms 이상을 권장합니다. 명령은 `O.Data[0..1]`, 상태는 `I.Data[0..12]`입니다. 게이트웨이는 연결 시간 제한(RPI × 4 × 2^배수) 동안 출력이 오지 않거나 PLC가 Idle이면 PLC 연결을 잃은 것으로 보고 진행 중인 부품을 재검으로 닫습니다. 게이트웨이는 ODVA 제조사 번호가 없어 제조사 0으로 응답합니다.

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

게이트웨이와 SDK는 응답을 받지 못하면 같은 요청 키로 사진을 다시 보냅니다. 서버는 그 요청 키의 판정 기록을 찾아 **현재 판정**을 돌려줍니다. 처음 보낸 응답을 그대로 되풀이하지 않습니다. 변화 감지로 자동 합격을 보류한 동안에는 현재 판정이 합격이어도 재전송 요청을 거절합니다(HTTP 409, `drift_hold`). 기존 기록은 유지됩니다. 모델의 자동 합격을 재전송할 때는 지금 새로 보낸 요청도 자동 합격할 수 있는지 다시 묻습니다. 저장 평가가 자동 합격 기준을 더 이상 충족하지 않거나(`pass_candidate_held`) 검사 영역이 바뀌었으면(`inspection_region_changed`) 재전송을 HTTP 409로 거절합니다. 새 요청 키로 사진을 보내 재검하십시오.

- 처음 응답이 합격이었더라도 그 뒤 사람이 그 판정을 불합격으로 고쳤다면 재전송의 응답은 `불합격`입니다. 합격으로 돌아오지 않습니다.
- 처음 응답 뒤에 판정이 바뀐 응답에는 `changedAfterFirstReply`가 들어 있습니다. `firstVerdict`와 `firstReasons`는 처음 응답의 판정과 사유이고 `changedAt`은 마지막으로 고친 시각입니다. 사람이 고친 판정을 되돌려 처음 판정과 같아진 뒤에도 이 항목은 남습니다.
- **처음 응답이 `불합격`이면 재전송의 응답은 언제나 `불합격`입니다.** 뒤에 사람이 합격으로 판정하거나 되돌리거나 담당자가 정리해도 바뀌지 않으며, 웹훅·CSV·집계도 같습니다. 사람의 판정은 `overrideHistory`에 의견으로 남습니다. 다시 검사하려면 새 요청 키로 사진을 보내십시오. 아래의 규칙은 처음 응답이 합격이거나 재검인 기록에 적용합니다.
- 사람은 자신이 내린 확정만 되돌릴 수 있습니다. 되돌리면 그 확정만 취소되고 재전송의 응답은 남은 판정입니다. 앞서 사람이 내린 불합격이 있었으면 그 불합격이 다시 섭니다. 되돌리기로 합격이 다시 서지는 않으므로(앞서 내린 판정이 합격이었어도) 기록은 `재검`이 되고, 합격이 맞으면 사람이 다시 확정해야 합니다. 사람이 한 번 판단한 기록은 되돌려도 **모델의 자동 합격으로 돌아가지 않습니다.** 사람의 판정이 하나도 남지 않으면 기록은 `재검`이 되어 사람의 확정을 기다리고(사유 `REVIEW`), 재전송의 응답도 `재검`입니다. 다른 사람이 내린 판정을 되돌리려 하면 그 판정은 되돌려지지도 지워지지도 않고 다른 의견으로 기록되어, 그 판정을 한 사람이 바꾸거나 담당자가 이견을 정리할 때까지 `재검`(사유 `conflicting_decisions`)입니다. 다른 사람의 불합격이 남아 있는 기록에 합격을 보내도 같습니다: 합격은 다른 의견으로 기록되고 기록은 `재검`입니다. 담당자의 정리는 이력에 `settlement`와 사유(`reason`)로 남습니다. 합격으로 정리해도 불량 의견이 남아 있으면 기록은 `재검`(사유 `settlement_open`)이며, 불량 의견을 낸 사람이 철회한 뒤 다시 합격으로 판정하거나, 다른 한 사람이 양품으로 확인하면 합격이 됩니다. 판정 기록의 이력에도 되돌림(`undo`)이 아니라 다른 의견(`disagreement`)으로 남습니다. 이 응답에도 `changedAfterFirstReply`가 들어 있습니다.
- 자동 합격이 답으로 남아 있는 기록(아무도 판정하지 않은 기록)은 **같은 사진에 대해 사람이 내린 다른 판정이 이를 부정하지 않을 때만** 합격으로 답합니다. 폴더 검사나 실시간 검사에서 같은 사진(같은 화소)을 사람이 불합격으로 판정했거나 사람들의 판정이 서로 다르면, 그리고 같은 파일 이름의 다른 사진에 내린 가장 최근 판정이 불합격이면 재전송의 응답은 `재검`이고 사유는 `conflicting_decisions`입니다. 서버는 이때 그 판정 기록도 `재검`으로 바꿉니다(기록의 `sourceDecisionChanged`에 사유와 시각이 남습니다). 그때부터 집계·수율·CSV에서 합격으로 세지 않고, 재검 목록에 올리며, 운영 알림 `line_pass_withdrawn`을 보냅니다. 그 다른 판정이 나중에 취소되어도 기록은 스스로 합격으로 돌아가지 않습니다. 사람이 그 기록을 확정한 뒤의 재전송은 그 판정으로 답합니다.
- 처음 응답이 모델의 자동 합격이었고 그 판정 기록을 아무도 고치지 않았더라도 같은 규칙을 씁니다. 그 뒤 폴더 검사나 실시간 검사에서 같은 사진을 사람이 불합격으로 확정했거나 사람들의 판정이 서로 다르면(두 사람 확인에서 다른 의견이 난 경우 포함) 재전송의 응답은 `재검`, 사유는 `conflicting_decisions`입니다. `changedAfterFirstReply`가 들어 있고 `changedAt`은 null입니다. 같은 사진을 새 요청 키로 보낼 때와 같은 결과입니다. 이 경우에도 판정 기록은 위와 같이 `재검`으로 바뀌고 알림이 나갑니다. 다른 라인 기록에서 같은 사진(픽셀이 같은 사진)을 사람이 불합격으로 판정했거나, 사람의 판정을 되돌려 재검이 되었거나, 의견이 갈려 재검인 경우도 같습니다: 요청 키와 부품 번호가 달라도 새 요청은 자동 합격하지 않습니다. 사진을 판정한 뒤 응답을 저장하기 직전에 그런 판정이 들어온 경우에도 저장하는 순간 다시 대조하므로 첫 응답부터 `재검`입니다. 응답과 판정 기록의 `fieldAssignment.automaticPass`는 첫 응답이 자동 합격이었는지를 나타내며 나중에 바뀌지 않습니다. 지금의 판정은 `verdict`를 보십시오.
- 이 판의 라인은 사람의 합격을 이어받아 답하지 않습니다. 같은 사진을 사람이 합격으로 확정했어도 응답은 그 기록의 판정(보류 중이면 `재검`)이며 `carriedDecision`이 없습니다. 사람의 불합격은 그대로 이어받습니다. 이전 버전에서 사람의 합격을 이어받아 `합격`으로 답한 기록은 업데이트 뒤 처음 시작할 때 원래 판정과 관계없이 `재검`이 됩니다(기록의 `sourceDecisionChanged.reason`은 `carried_pass_ended`). 이미 보낸 답은 바꾸지 않으며 이 단계로는 기록마다 알림을 보내지 않습니다. 아래는 그런 이전 기록에 해당합니다.
- 처음 응답이 사람의 합격을 이어받은 `합격`(`carriedDecision`이 있는 응답)이었는데 그 사람의 판정이 바뀌었거나 의견이 갈렸다면, 재전송은 HTTP 409 `source_decision_changed`로 거절합니다. 서버는 그 요청의 판정 기록을 `재검`으로 바꾸고(기록의 `sourceDecisionChanged`에 사유와 시각, 이어받았던 판정이 남습니다) 재검 목록에 올리며, 운영 알림 `line_pass_withdrawn`을 웹훅과 메일로 보냅니다. 장비가 이미 받은 답은 서버가 바꿀 수 없으므로, 이 알림을 받으면 해당 부품이 이미 배출되었는지 확인하십시오. 사람이 그 기록을 다시 확정한 뒤의 재전송은 그 판정으로 답합니다. 그 확정을 되돌려도 서버는 이어받았던 판정을 계속 따라가므로, 원래 판정이 바뀐 기록은 합격으로 돌아가지 않습니다. 원래 판정이 바뀌면 그 기록에서 사람이 합격으로 확정했더라도 그 합격을 거둡니다. 부품을 확인했다고 적고 다른 사람이 동의한 합격이었다면 사유는 `conflicting_decisions`입니다. 이전 버전에서 기록된 이어받은 합격은 업데이트할 때 한 번 대조하며, 원래 판정을 확인할 수 없는 기록은 사유 `unverified_source`로 재검이 됩니다. 이때의 알림은 기록마다가 아니라 건수(`count`)를 적은 한 건입니다.
- 부품 번호(`partId`)를 붙여 보낸 요청은 사람의 판정을 이어받지 않습니다. 폴더 검사나 실시간 검사에서 사람이 판정한 사진과 같은 사진(같은 화소)이 부품 번호와 함께 들어오면, 그 판정이 합격이든 불합격이든 응답은 `재검`이고 사유는 `same_photo_other_part`입니다. 다른 부품에 같은 사진이 들어온 것은 카메라가 멈추었거나 이전 사진을 다시 보내고 있다는 신호일 수 있으므로 카메라와 촬영 신호를 확인하십시오. 부품 번호 없이 보낸 요청과 폴더 검사에서 같은 사진에 사람의 판정을 이어받는 규칙은 그대로입니다.
- 서버는 `합격`을 기록한 뒤 첫 응답을 보내기 전에, 같은 요청을 다시 보냈을 때와 똑같이 그 기록과 같은 사진에 대한 사람의 판정(폴더 검사, 실시간 검사, 다른 라인 기록)을 다시 대조합니다. 그 사이 사람이 불합격이나 다른 의견을 저장했으면 첫 응답도 그 판정을 따릅니다. 이 대조를 하지 못하면(결정 기록을 읽을 수 없는 경우 등) 첫 응답은 `재검`이고 사유는 `answer_unconfirmed`입니다. 같은 요청 키로 다시 보내면 그때의 기록과 판정으로 답합니다.
- `decisionId`와 `photoHash`는 처음 응답과 같습니다. 게이트웨이와 SDK는 받은 응답의 `verdict`만 PLC에 씁니다.
- 응답에는 서버가 그 요청 키로 저장한 부품 번호 `partId`가 처음 응답과 재전송에 똑같이 들어 있습니다(검사 유형이나 현장 표본 기준과 무관, 부품 번호 없이 보낸 요청은 null). 게이트웨이와 Python SDK는 이 값이 자신이 보낸 부품 번호와 같을 때만 합격을 씁니다. 다르거나 없으면 그 부품은 재검입니다(SDK의 사유 `part_unverified`, 게이트웨이는 오류 4). 불합격과 재검은 부품 번호를 대조하지 못해도 그대로 씁니다. 이 값을 돌려주지 않는 이전 버전의 서버에 연결하면 합격은 모두 재검이 됩니다.
- 프로젝트의 두 사람 확인 대상으로 뽑힌 사진은 한 사람이 합격으로 판정해도 재전송의 응답이 `재검`입니다(사유 `second_check_pending`). 첫 판정자가 아닌 다른 사람이 합격으로 확인한 뒤의 재전송부터 `합격`(사유 `operator_decision`)으로 답합니다. 다른 사람이 불합격으로 판정해 의견이 갈리면 누군가 다시 확정할 때까지 `재검`(사유 `conflicting_decisions`)입니다. 사람의 불합격은 한 사람의 판정으로 바로 `불합격`으로 답합니다.
- 처음에 합격으로 답한 요청의 판정 기록을 찾을 수 없으면 서버는 HTTP 409와 `decision_record_missing`으로 거절합니다. SDK는 200이 아닌 응답을 모두 재검으로 돌려줍니다.

`changedAfterFirstReply`가 있는 응답을 받았다면 처음 응답으로 이미 배출한 부품이 있는지 확인하십시오. 재전송 조건과 거절 응답은 [라인 판정 재전송](administrator.md#라인-판정-재전송)에 있습니다.

## 7. 오류 코드별 조치

### 7.1 PLC 상태의 오류 워드

| 오류 | 뜻 | 조치 |
| --- | --- | --- |
| 0 | 정상. 결과 3(재검)이면 모델이 재검으로 판정했습니다 | 서버 결정 기록의 사유를 확인합니다. |
| 1 | 기동, 연결 복구, PLC 하트비트 정체, 이전 요청 정리 중 | 진행 중 부품은 재검입니다. PLC 하트비트 증가와 게이트웨이 서비스 상태를 확인하고 대기 확인을 다시 받습니다. |
| 2 | 대기 확인 없이 새 트리거가 올라왔거나, 게이트웨이 기동 때 트리거가 이미 올라와 있었습니다 | 그 부품은 재검입니다. 트리거를 0으로 내리고 대기 확인을 받은 뒤 올리는지 래더를 확인합니다. |
| 3 | 부품 기한 초과(사진이 오지 않았거나 서버가 늦음, 또는 서버 응답 뒤 정리를 마친 시점에 기한이 지남) | 그 부품은 재검이며 늦은 결과는 나가지 않습니다. 수집기 로그의 `closed without a frame`, 카메라 트리거 배선, 서버 응답 시간, 스풀 디스크 속도를 확인합니다. |
| 4 | 사진 읽기, 인증, 네트워크, 서버 응답 검증 실패, 한 부품에 사진 두 장, 찍힌 시각을 확인할 수 없는 사진, 합격 응답의 부품 번호가 보낸 번호와 다름 | 그 부품은 재검입니다. 점검 명령으로 키, 인증서, 시각을 확인하고 게이트웨이 로그의 원인 문장을 봅니다. |

### 7.2 점검 명령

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
| `camera` | 하드웨어 트리거 카메라의 사진에 카메라 시각(타임스탬프)이 없습니다 | 카메라 설정 도구에서 장치 타임스탬프(청크 데이터의 Timestamp 또는 카메라의 타임스탬프 기능)를 켜거나 `camera.trigger`를 `software`로 바꿉니다. |

### 7.3 PLC가 돌려준 오류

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
| EtherNet/IP 암시적 | `0x0123`, `0x0124`, `0x0127`, `0x0128` | 연결 형식 또는 크기 오류(입력 유니캐스트, 크기 13·2 INT) |

## 8. 시운전 체크리스트

PLC가 읽은 결과와 응답 시간, 장애 시험을 기록하려면 [라인 시운전 기록](commissioning.md)의 준비 절차를 먼저 확인하십시오.

- [ ] 점검 명령의 기본 여덟 항목과 사용하는 선택 항목이 모두 `pass`입니다. `warn`은 사유를 기록하고 품질 담당자와 합의합니다. `skip`이 있으면 그 항목은 확인하지 않은 것입니다.
- [ ] 설비를 멈춘 상태에서 PLC 주소, 워드 수, 바이트 순서를 대조합니다. 트리거에 1을 쓰고 게이트웨이 로그의 `part=1`을 확인합니다.
- [ ] 노출, 이득, 픽셀 형식이 `camera.toml`의 값으로 카메라에 쓰였는지 카메라 도구로 확인합니다.
- [ ] 하드웨어·소프트웨어 트리거 카메라: 수집기를 시작한 뒤 수집기 상태 파일의 `timestamps`가 `true`이고, 다섯 번째 부품부터 `clockVerified`가 `true`이며 `untimed`가 늘지 않는지 확인합니다. 계속 늘면 카메라 타임스탬프 설정과 네트워크 지연을 확인합니다.
- [ ] 알려진 합격·불합격 부품을 한 개씩 흘리고 PLC 결과, 부품 번호, 결정 ID를 서버 결정 기록과 대조합니다.
- [ ] 자유 촬영 카메라: 화면에 밀리초 시계를 띄워 찍고 서버에 남은 사진의 시계와 부품 등록 시각(게이트웨이 로그)을 비교해 노출부터 도착까지의 시간을 잽니다. `settle_s`를 그 최소값보다 크게 둡니다.
- [ ] 카메라 케이블 분리, 서버 인증서 오류, 라인 키 회수, PLC 케이블 분리, 게이트웨이 재시작, PLC 재시작을 각각 해 보고 진행 중 부품이 재검인지 확인합니다.
- [ ] 트리거를 내리지 않고 다음 번호를 올리면 오류 2와 재검인지 확인합니다.
- [ ] 목표 택트로 10분 흘려 처리량과 최대 지연을 재고, 재검이 배출 시점 전에 정해지는지 확인합니다.

## 9. 현장 반나절 점검

개발 서버의 시뮬레이터로 확인하지 못한 것은 실물 PLC의 주소 설정과 스캔 주기, 실물 카메라의 트리거 배선과 시각 정보, 현장 네트워크, 배출기입니다. 카메라 한 대와 PLC 한 대로 다음을 확인합니다.

| 시간 | 확인 |
| --- | --- |
| 0:00~0:30 | 설치와 점검 명령의 모든 항목 |
| 0:30~1:15 | PLC 주소표와 래더의 대기 확인·결과 소비·재검 분기, 하트비트 정체 때 재검 |
| 1:15~2:00 | 카메라 설정 반영, 하드웨어 트리거 한 번에 사진 한 장, 자유 촬영의 노출~도착 시간 |
| 2:00~2:45 | 알려진 부품 20개를 흘려 PLC 결과와 결정 기록 대조 |
| 2:45~3:30 | 케이블 분리, 서비스 재시작, PLC 재시작, 키 회수 때 재검 |
| 3:30~4:00 | 목표 택트 처리량, 최대 지연, 배출 시점과의 여유 |

## 10. 측정값

개발 서버에서 1920×1080 합성 JPEG를 종류별로 100회씩 판독했습니다. 검사 사진에서 직접 읽을 때 추가되는 시간의 중앙값과 95백분위수는 DataMatrix 13.08·15.34 ms, QR 코드 15.88·21.11 ms, Code 128 18.42·23.20 ms였습니다. JPEG 압축 해제를 포함하며 카메라 전송 시간은 제외했습니다. 별도 코드 카메라를 쓰면 검사 사진이 도착하기 전에 끝난 판독 시간은 추가되지 않습니다. 현장에서는 코드가 흐리거나 없는 사진을 포함해 트리거부터 응답까지 직접 재십시오.

개발 서버(24코어, 다른 작업과 공유)의 루프백에서 프로토콜마다 120초 동안 부품을 연속으로 흘린 값입니다. 서버 추론은 즉시 답하는 대역, 카메라는 부품 등록 즉시 사진을 쓰는 대역이므로 실제 라인의 지연은 여기에 카메라와 모델 추론 시간이 더해집니다. 조건: `poll` 0.01초, `watchdog` 0.5초, `deadline` 1초, nice 10.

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
