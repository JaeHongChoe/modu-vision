# 라인 연결

카메라와 PLC를 검사 서버에 연결하는 절차입니다. 라인 PC에서 두 프로그램이 실행됩니다.

- **카메라 수집기**: 카메라에서 부품마다 사진 한 장을 받아 스풀 폴더에 둡니다.
- **PLC 게이트웨이**: PLC와 통신하며, 부품이 들어오면 그 부품의 사진을 라인 키로 검사 서버에 보내고 결과를 PLC에 씁니다.

두 프로그램은 판정을 만들지 않습니다. PLC에 합격이 나가는 경우는 지정한 운영 모델이 바로 그 부품의 사진을 검사하고 합격으로 판정했을 때뿐입니다. 통신 단절, 시간 초과, 사진 없음, 사진 두 장, 알 수 없는 응답은 모두 재검입니다.

이 문서의 절차와 명령은 개발 서버에서 시뮬레이터(PLC, 가짜 GigE 카메라, RTSP 서버)로 확인했습니다. 실물 PLC와 실물 카메라로 확인한 항목은 아직 없습니다. 현장에서 확인할 항목은 [9절](#9-현장-반나절-점검)에 있습니다.

## 1. 지원 범위

| 구분 | 지원 |
| --- | --- |
| 라인 PC | Linux x86_64, glibc 2.34 이상(Ubuntu 22.04, Debian 12, RHEL 9 이상), Python 3.13 |
| PLC | Modbus TCP(게이트웨이가 서버 또는 클라이언트), OPC UA(게이트웨이가 서버, 익명 또는 서명·암호화), MELSEC MC 프로토콜 3E(바이너리, ASCII), LS ELECTRIC XGT FEnet, EtherNet/IP 명시적 메시지(Logix 태그), EtherNet/IP 암시적 I/O(클래스 1, 게이트웨이가 어댑터) |
| 카메라 | GenICam(GigE Vision, USB3 Vision; GenTL 생산자 필요), RTSP, ONVIF(RTSP 주소 조회), UVC(Video4Linux2) |
| 트리거 | 하드웨어, 소프트웨어(GenICam), 자유 촬영(모든 종류) |

게이트웨이와 수집기는 같은 컴퓨터에서 실행해야 합니다. 두 프로그램이 같은 단조 시계로 부품과 사진의 시각을 비교합니다.

## 2. 설치

서비스 계정으로 로그인해 저장소 루트에서 실행합니다. 인터넷이 없는 현장에서는 `constraints-linux-py313.txt`에 적힌 휠 17개를 미리 받아 한 폴더에 두고 그 폴더를 `WHEELS`로 지정합니다. 설치 명령은 해시가 다른 휠을 설치하지 않습니다.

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
install -m 600 integrations/gateway/example.toml "$cfg/site.toml"
install -m 600 integrations/collector/example.toml "$cfg/camera.toml"
install -m 600 /dev/null "$cfg/key.env"
install -m 644 integrations/gateway/modu-line.service integrations/collector/modu-collector.service \
  "$HOME/.config/systemd/user/"
```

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
| `camera.device`, `camera.width`, `camera.height`, `camera.input_format` | UVC 장치 | `/dev/video0` |
| `camera.ffmpeg` | ffmpeg 실행 파일(RTSP·ONVIF·UVC) | `ffmpeg` |
| `camera.settle_s` | 자유 촬영: 부품 등록 뒤 이 시간이 지나 찍힌 사진부터 사용 | 0.2 |
| `camera.stall_s` | 자유 촬영: 이보다 긴 사진 간격은 영상 재동기화로 봄 | 0.5 |
| `camera.retrigger_s` | 소프트웨어 트리거: 사진이 없으면 이 간격으로 다시 실행 | 0.5 |
| `camera.lost_s`, `camera.first_frame_s` | 사진이 이 시간 동안 없으면 카메라를 다시 엶(처음 연결은 `first_frame_s`) | 2, 8 |

부품과 사진은 다음 규칙으로 묶습니다.

- 게이트웨이는 PLC 트리거를 받으면 그 트리거에만 쓰는 번호(토큰)를 스풀 폴더의 `armed.json`에 적고, 그 뒤에 PLC에 `검사 중`을 알립니다.
- **하드웨어 트리거**: PLC는 `검사 중`이 1이 된 것을 본 뒤에 카메라 트리거를 한 번 냅니다. 부품 등록 뒤 처음 찍힌 사진이 그 부품의 사진입니다. 한 부품에 사진이 두 장 오면 재검입니다.
- **소프트웨어 트리거**: 수집기가 부품 등록 뒤 쌓여 있던 사진을 버리고 촬영 명령을 냅니다.
- **자유 촬영**: 부품 등록 뒤 `settle_s`가 지나 찍힌 첫 사진을 씁니다. 찍힌 시각은 카메라 또는 영상 스트림의 시각 정보로 정하므로 네트워크에서 늦게 도착한 사진이 다음 부품에 붙지 않습니다. 수집기가 시작되거나 영상이 끊겼다 이어진 직후(약 3초)에 등록된 부품은 재검입니다.
- 어느 부품에도 맞지 않는 사진은 버립니다. 사진이 없으면 그 부품은 기한 초과로 재검입니다.

RTSP 카메라는 `settle_s`를 카메라의 노출부터 도착까지 걸리는 가장 짧은 시간보다 크게 둡니다. 시운전 때 [8절](#8-시운전-체크리스트)의 방법으로 잽니다. 개발 서버의 루프백 RTSP 서버에서는 0.3초로 부품 30개가 모두 그 부품 등록 뒤 찍힌 사진을 받았습니다.

H.264 영상은 ffmpeg에 들어 있는 FFmpeg 자체 디코더(LGPL)가 풉니다. 시험에는 x264가 없는 LGPL 빌드를 썼습니다.

## 4. PLC 게이트웨이 설정

| 키 | 의미 | 기본값 |
| --- | --- | --- |
| `mode` | `modbus-server`, `modbus-client`, `opcua-server`, `melsec-3e`, `melsec-3e-ascii`, `xgt-fenet`, `ethernet-ip`, `ethernet-ip-io` | 필수 |
| `host`, `port` | 게이트웨이가 서버인 방식(`modbus-server`, `opcua-server`, `ethernet-ip-io`)은 열어 둘 로컬 주소와 포트, 나머지는 PLC 주소와 포트 | 필수 |
| `io_port` | `ethernet-ip-io`의 UDP 포트 | 2222 |
| `inference_url` | `https://SERVER_NAME/api/v2/projects/PROJECT/models/MODEL/infer`(서버 이름, 프로젝트 번호, 모델) | 필수 |
| `certificate` | 검사 서버 인증서를 발급한 CA의 PEM 파일. 비우면 운영 체제 신뢰 저장소 | 없음 |
| `spool` | 수집기와 같은 스풀 폴더. 수집기 대신 사진 경로를 쓰면 `image`(`{trigger}` 포함) | 둘 중 하나 |
| `status_file` | 점검 명령이 읽는 상태 파일 | 없음 |
| `command`, `status` | PLC 쪽 주소(MC, XGT, EtherNet/IP 명시적) | 아래 표 |
| `route` | EtherNet/IP 명시적: 백플레인 경로(포트, 슬롯). 빈 문자열이면 경로 없음 | `"1,0"` |
| `opcua_certificate`, `opcua_key`, `opcua_trust` | 서명·암호화 OPC UA([6.3절](#63-opc-ua)) | 없음 |
| `poll`, `watchdog`, `deadline` | 순회 주기, 하트비트 감시, 부품 기한(초) | 0.05, 2, 7 |
| `keep_frames` | 스풀에 남길 검사한 사진 수 | 200 |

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

| 항목 | 통과 조건 |
| --- | --- |
| `config` | `site.toml`과 `camera.toml`을 읽고 값이 올바름 |
| `key-file` | 키 파일이 있고 서비스 계정만 읽을 수 있으며 `MODU_LINE_KEY`가 있음. 서명·암호화 OPC UA이면 `MODU_LINE_PLC_PASSWORD`도 있어야 하고, `camera.env`가 있으면 그 권한도 같아야 함 |
| `certificate` | 검사 서버 인증서를 CA로 검증했고 이름이 주소와 같으며 30일 넘게 남음 |
| `line-key` | 서버가 라인 키를 받아들임 |
| `clock` | 서버 시각과 5초 안, 시간 동기화(NTP) 켜짐 |
| `plc` | 게이트웨이가 PLC와 연결되어 있고 PLC 하트비트가 움직임. 게이트웨이가 꺼져 있으면 명령 워드를 읽음. PLC가 접속하는 방식(`modbus-server`, `opcua-server`, `ethernet-ip-io`)은 시작 전에 읽을 것이 없으므로 설정, 게이트웨이가 열 포트(TCP, `ethernet-ip-io`는 UDP도), OPC UA 인증서와 신뢰 폴더를 확인해 통과로 표시하고, 연결과 하트비트는 서비스를 시작한 뒤 다시 실행해서 확인한다고 적음 |
| `spool` | 스풀 폴더에 쓸 수 있고 두 설정의 폴더가 같음 |
| `camera` | 수집기가 카메라를 열었음. 수집기가 꺼져 있으면 GenICam 카메라를 찾거나 영상 한 장을 받음 |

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

## 7. 오류 코드별 조치

### 7.1 PLC 상태의 오류 워드

| 오류 | 뜻 | 조치 |
| --- | --- | --- |
| 0 | 정상. 결과 3(재검)이면 모델이 재검으로 판정했습니다 | 서버 결정 기록의 사유를 확인합니다. |
| 1 | 기동, 연결 복구, PLC 하트비트 정체, 이전 요청 정리 중 | 진행 중 부품은 재검입니다. PLC 하트비트 증가와 게이트웨이 서비스 상태를 확인하고 대기 확인을 다시 받습니다. |
| 2 | 대기 확인 없이 새 트리거가 올라왔거나, 게이트웨이 기동 때 트리거가 이미 올라와 있었습니다 | 그 부품은 재검입니다. 트리거를 0으로 내리고 대기 확인을 받은 뒤 올리는지 래더를 확인합니다. |
| 3 | 부품 기한 초과(사진이 오지 않았거나 서버가 늦음) | 그 부품은 재검이며 늦은 결과는 나가지 않습니다. 수집기 로그의 `closed without a frame`, 카메라 트리거 배선, 서버 응답 시간을 확인합니다. |
| 4 | 사진 읽기, 인증, 네트워크, 서버 응답 검증 실패, 한 부품에 사진 두 장 | 그 부품은 재검입니다. 점검 명령으로 키, 인증서, 시각을 확인하고 게이트웨이 로그의 원인 문장을 봅니다. |

### 7.2 점검 명령

| 항목 | 표시 | 조치 |
| --- | --- | --- |
| `config` | 설정 값이 올바르지 않습니다 | 표시된 값을 [3절](#3-카메라-수집기-설정)·[4절](#4-plc-게이트웨이-설정)과 대조합니다. |
| `key-file` | 다른 계정이 읽을 수 있습니다 | `chmod 600 ~/.config/modu-line/key.env ~/.config/modu-line/camera.env` |
| `key-file` | `MODU_LINE_PLC_PASSWORD` 값이 필요합니다 | 서명·암호화 OPC UA를 쓰면 `key.env`에 `MODU_LINE_PLC_PASSWORD=` 한 줄을 넣습니다(게이트웨이는 `key.env`만 읽습니다). |
| `certificate` | 신뢰할 수 없습니다 / 유효 기간이 지났습니다 / 이름이 다릅니다 | `certificate`에 서버 인증서를 발급한 CA 파일을 지정하고, `inference_url`의 이름이 인증서에 있는지 확인합니다. 만료는 서버 관리자에게 알립니다. |
| `line-key` | 라인 키를 거부했습니다 | 키가 폐기되었거나 다른 프로젝트의 키입니다. 새 키를 발급합니다. |
| `line-key` | 경로가 올바르지 않습니다 | `inference_url`이 `/api/v2/projects/PROJECT/models/MODEL/infer` 형식인지 확인합니다. |
| `line-key` | 요청이 너무 많아 잠시 거절했습니다 | 1분 뒤 다시 실행합니다(라인 키는 분당 120회). |
| `clock` | 서버 시각과 차이가 납니다 | `timedatectl`로 시간 동기화를 켭니다. 결정 기록의 시각이 어긋납니다. |
| `plc` | PLC 하트비트가 바뀌지 않습니다 | PLC 프로그램의 하트비트 증가와 명령 주소를 확인합니다. |
| `plc` | PLC가 접속하는지와 하트비트는 확인하지 못했습니다 | 오류가 아닙니다. 게이트웨이가 서버인 방식이라 시작 전에는 연결을 볼 수 없습니다. 서비스를 시작한 뒤 점검 명령을 다시 실행합니다. |
| `plc` | 포트를 이미 사용 중입니다 / 주소가 이 컴퓨터의 주소가 아닙니다 | 다른 프로그램이나 이미 실행 중인 게이트웨이가 포트를 쓰고 있거나 `host`가 틀렸습니다. 게이트웨이가 실행 중이면 `site.toml`에 `status_file`을 지정합니다. |
| `plc` | OPC UA 인증서·개인 키·신뢰 폴더를 읽지 못했습니다 | `opcua_certificate`, `opcua_key`, `opcua_trust`의 경로와 권한, 신뢰 폴더의 PEM 파일을 확인합니다. |
| `plc` | 명령 워드를 읽지 못했습니다 | 주소·포트·설비망, MC 포트 설정, XGT 전용 서비스, EtherNet/IP 경로를 확인합니다. 괄호 안 코드는 아래 표를 봅니다. |
| `spool` | 스풀 폴더가 다릅니다 | `site.toml`과 `camera.toml`의 `spool`을 같게 둡니다. |
| `camera` | 카메라를 열지 못했습니다 / 찾지 못했습니다 | GenTL 생산자 경로, 일련번호, 케이블과 전원, RTSP 주소와 계정을 확인합니다. |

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

- [ ] 점검 명령의 여덟 항목이 모두 `pass`입니다.
- [ ] 설비를 멈춘 상태에서 PLC 주소, 워드 수, 바이트 순서를 대조합니다. 트리거에 1을 쓰고 게이트웨이 로그의 `part=1`을 확인합니다.
- [ ] 노출, 이득, 픽셀 형식이 `camera.toml`의 값으로 카메라에 쓰였는지 카메라 도구로 확인합니다.
- [ ] 알려진 합격·불합격 부품을 한 개씩 흘리고 PLC 결과, 부품 번호, 결정 ID를 서버 결정 기록과 대조합니다.
- [ ] 자유 촬영 카메라: 화면에 밀리초 시계를 띄워 찍고 서버에 남은 사진의 시계와 부품 등록 시각(게이트웨이 로그)을 비교해 노출부터 도착까지의 시간을 잽니다. `settle_s`를 그 최소값보다 크게 둡니다.
- [ ] 카메라 케이블 분리, 서버 인증서 오류, 라인 키 폐기, PLC 케이블 분리, 게이트웨이 재시작, PLC 재시작을 각각 해 보고 진행 중 부품이 재검인지 확인합니다.
- [ ] 트리거를 내리지 않고 다음 번호를 올리면 오류 2와 재검인지 확인합니다.
- [ ] 목표 택트로 10분 흘려 처리량과 최대 지연을 재고, 재검이 배출 시점 전에 정해지는지 확인합니다.

## 9. 현장 반나절 점검

개발 서버의 시뮬레이터로 확인하지 못한 것은 실물 PLC의 주소 설정과 스캔 주기, 실물 카메라의 트리거 배선과 시각 정보, 현장 네트워크, 배출기입니다. 카메라 한 대와 PLC 한 대로 다음을 확인합니다.

| 시간 | 확인 |
| --- | --- |
| 0:00~0:30 | 설치와 점검 명령 여덟 항목 |
| 0:30~1:15 | PLC 주소표와 래더의 대기 확인·결과 소비·재검 분기, 하트비트 정체 때 재검 |
| 1:15~2:00 | 카메라 설정 반영, 하드웨어 트리거 한 번에 사진 한 장, 자유 촬영의 노출~도착 시간 |
| 2:00~2:45 | 알려진 부품 20개를 흘려 PLC 결과와 결정 기록 대조 |
| 2:45~3:30 | 케이블 분리, 서비스 재시작, PLC 재시작, 키 폐기 때 재검 |
| 3:30~4:00 | 목표 택트 처리량, 최대 지연, 배출 시점과의 여유 |

## 10. 측정값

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
