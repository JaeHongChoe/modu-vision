# 모두비전 팀 서버 운영 안내

모두비전은 Ubuntu 22.04 x86_64 서버에서 실행하며, 사용자는 브라우저에서 하나의 HTTPS 주소로 접속합니다. 백엔드가 빌드된 웹 화면과 API를 같은 출처에서 제공합니다. 관리자와 구성원은 팀 프로젝트를 함께 사용합니다. 사용자 관리와 GPU 허용 범위 변경에는 서버 관리자 권한이 필요합니다. 프로젝트 삭제는 서버 관리자와 해당 프로젝트 담당자가 할 수 있습니다.

## 1. 설치 및 첫 관리자 생성

서비스용 일반 계정에 Git, OpenSSL, uv, Node.js 24와 npm을 준비하십시오. 설치할 커밋을 확인하고 전용 체크아웃에서 다음을 실행하십시오. 설치할 때 잠금 파일의 패키지 및 Node 의존성을 받을 수 있어야 합니다. 기본 CPU 학습은 인터넷과 사전학습 가중치를 요구하지 않습니다.

```bash
cd ~/modu-vision
git rev-parse HEAD
export MV_DATA="$HOME/.local/share/modu-team"
export MV_ADMIN=admin
deploy/install
```

최초 설치에서만 12자 이상의 관리자 비밀번호를 터미널에 입력하십시오. 비밀번호는 명령 인수, 환경 변수, 배포 파일, 이력이나 로그에 남기지 마십시오. 설치의 마지막 단계(`backend.team_server init`)가 비밀번호를 한 번만 묻습니다. 원격 접속을 `ssh -t`로 열면 터미널이 있으므로 그대로 입력하면 됩니다. 설치기는 Python 3.13 백엔드와 GetiTune 환경을 별도로 구성하고 웹을 HTTP API 및 팀 로그인 모드로 빌드합니다. 같은 데이터의 계정 DB에 계정이 있으면 관리자 생성 절차가 생략됩니다.

**터미널이 없는 원격 설치**(자동화 도구, `ssh -T`, CI 등)에서는 입력창이 없어 `Can not control echo on the terminal` 경고가 나옵니다. 이 경고는 정상이며, 입력은 표준 입력에서 한 줄을 읽습니다. 설치 서버에서 권한 600의 임시 파일에 비밀번호 한 줄만 담아 표준 입력으로 연결하고, 설치가 끝나면 파일을 바로 지우십시오. 파일은 홈 디렉터리의 비공개 위치에 두고 `$MV_DATA`나 체크아웃 안에는 두지 마십시오. 비밀번호를 `echo`나 명령 인수로 넘기면 셸 이력과 프로세스 목록에 남으므로 쓰지 마십시오.

```bash
umask 077
install -m 600 /dev/null "$HOME/.mv-admin-pw"
cat > "$HOME/.mv-admin-pw"        # 비밀번호 한 줄을 붙여 넣고 Ctrl+D (또는 안전한 비밀 저장소에서 파일로 내려받기)
deploy/install < "$HOME/.mv-admin-pw"
shred -u "$HOME/.mv-admin-pw" || rm -f -- "$HOME/.mv-admin-pw"
```

설치 점검 스크립트(7절)가 쓰는 `admin-password` 파일은 이 설치가 만들지 않습니다. 필요하면 시험 관리자 비밀번호로 따로 만드십시오.

### GPU와 선택 엔진을 포함한 설치

기본 설치는 CPU 백엔드, GetiTune, 웹 화면을 구성합니다. NVIDIA 드라이버의 CUDA 13.0 지원 여부와 사용 가능한 카드는 `nvidia-smi`로 확인하십시오. CPU에서 CUDA로 전환할 때는 새 체크아웃을 사용하십시오. 아래 한 번의 명령으로 전체 선택 구성을 설치할 수 있습니다. 필요한 항목만 남겨 실행할 수도 있습니다. 최초 실행 전에 [가중치 이용 조건](STATUS.md#가중치-이용-조건)을 검토하십시오.

```bash
export MV_DATA=/srv/vision/team
export MV_DEVICE=cuda
export MV_ENABLE_ANOMALY=1
export MV_ENABLE_OCR=1 MV_ENABLE_OCR_SERVER=1 MV_ENABLE_OCR_TRAIN=1
export MV_ENABLE_RFDETR_OBB=1 MV_ENABLE_ENHANCEMENT=1
deploy/install
deploy/install-optional verify
(cd "$MV_DATA/weights/realesrnet" && sha256sum -c RealESRNet.onnx.sha256)
```

| 스위치 | 설치 파일 및 시연 서버 디스크 규모 | 카탈로그에서 확인할 항목 | 장치 |
|---|---|---|---|
| 기본 / `MV_DEVICE=cuda` | 시연 CUDA 구성의 `.team-backend` 5.4 GiB, `.team-engine` 7.1 GiB 및 `web/dist` | 분류 EfficientNet-B0/B3, 수평 YOLOX-Tiny/S, SegNeXt-T/S, 회전 YOLOX-Tiny | CPU 또는 CUDA 학습, 기본 CPU ONNX 판정 |
| `MV_ENABLE_ANOMALY=1` | `.team-anomaly` 약 7.4 GiB, ResNet-18/34 및 DINOv2 ViT-S/B 약 545 MiB | 이상 탐지 PatchCore 2종과 분류·검출·분할의 패치 4종에서 `engineAvailable`, `pretrainedAvailable`, `trainable` | 설치는 CUDA 환경. PatchCore 실험에서 256px RGB ResNet-18 텐서 최고 58.5 MiB, ResNet-34 80 MiB. 드라이버와 전체 VRAM, 패치 배치의 최대치는 별도 측정 필요 |
| `MV_ENABLE_OCR=1` | `weights/ppocr-v5-ko/`의 `det.onnx`, `rec.onnx`, `rec.yml` 약 18 MiB | 문자 읽기 모바일 인식기 `detectors.mobile` | 기본 CPU ONNX |
| `MV_ENABLE_OCR_SERVER=1` | 같은 경로의 `server_det.onnx`, `server_rec.onnx`, `server_rec.yml` 약 166 MiB | 서버 인식기의 `engineAvailable`, `detectors.server`. 두 세트를 설치하면 각 인식기의 모바일·서버 검출기가 모두 표시됨 | 기본 CPU ONNX |
| `MV_ENABLE_OCR_TRAIN=1` | `.team-ocr-train` 약 1.7 GiB | 문자 읽기 모바일 인식기의 `trainable`. 고정 영역 모바일 인식기만 추가 학습 | CPU |
| `MV_ENABLE_RFDETR_OBB=1` | `.team-rfdetr-obb` 약 7.2 GiB, `weights/rfdetr/` 약 116 MiB | 검출의 `rfdetr_nano_obb` 및 `pretrainedAvailable` | CUDA 13 환경, API에서 메모리 예상량 미측정. 사용할 GPU에서 배치·입력 크기별로 실측 |
| `MV_ENABLE_ENHANCEMENT=1` | `.team-enhancement` 약 1.7 GiB, `weights/realesrnet/` 약 128 MiB | 화질 개선 `restoration`의 `trainable`, `realesrnet`의 `pretrainedAvailable` | 기본 CPU 학습 환경과 ONNX 미리보기 |

빈 서버에서는 격리 Python 환경, 패키지 다운로드 캐시, 웹 빌드 및 모델 임시 파일을 위해 프로젝트 데이터·백업과 별도로 **최소 50 GiB의 초기 여유 공간**을 계획하십시오. 이 값은 운영 계획용이며 실제 디스크 접수 기준은 프로젝트 사전 점검에 따릅니다. UV의 캐시와 환경이 같은 파일시스템에 있으면 파일을 공유할 수 있으므로 환경별 `du` 수치의 합과 실제 증가량은 다릅니다. 학습용 일반 CUDA GPU 메모리 어림은 2 GiB에 배치 × 입력 한 변² × 7,000바이트(분할 12,000바이트)를 더한 값이며 가용량의 80%와 비교합니다. 패치의 45MP ViT-B 약지도 특징 임시 파일은 위치 없는 불량 한 장당 약 1.23 GiB의 실측 사례가 있습니다. [일반 엔진 실측](rebuild/engine-getitune.md) · [이상 탐지 실측](rebuild/anomaly-real-data.md) · [패치 실측](rebuild/patch-classification.md)

다운로드 URL과 SHA-256의 전체 목록은 [선택 가중치 명세](../deploy/optional-weights.tsv)에 있습니다. 설치기는 해당 해시와 일치하는 기존 파일을 재사용하고, 다운로드를 검증한 후 원자적으로 게시합니다. RF-DETR과 RealESRNet의 게시 고지를 함께 보관합니다. RealESRNet ONNX는 고정된 Kornia 소스에서 로컬 변환하고 생성한 그래프의 해시를 함께 저장합니다. OCR 사전과 네트워크, PatchCore·패치 및 RF-DETR 가중치는 사용 시에도 런타임에서 해시를 검사합니다.

`deploy/run`은 기본 경로에 구성된 선택 엔진을 자동 설정합니다. 호환 환경을 별도 관리하는 경우 `MODU_ANOMALY_PYTHON`, `MODU_ANOMALY_WEIGHTS`, `MODU_OCR_WEIGHTS`, `MODU_OCR_TRAIN_PYTHON`, `MODU_RFDETR_OBB_PYTHON`, `MODU_RFDETR_OBB_WEIGHTS`, `MODU_ENHANCEMENT_PYTHON`, `MODU_REALESRNET_ONNX`, `MODU_REALESRNET_ONNX_SHA256`을 절대 경로와 실제 해시로 지정하십시오. 패치 가중치는 `MODU_ANOMALY_WEIGHTS`가 가리키는 파일과 같은 폴더에 배치합니다. OCR CUDA 추론은 호환 CUDA/cuDNN 및 ONNX Runtime GPU가 있는 경우에 `MODU_OCR_PROVIDER=CUDAExecutionProvider`로 선택합니다. 패치 및 화질 개선 GPU 추론은 호환 ORT에서 `MODU_PATCH_ORT_DEVICE=cuda:0`으로 선택합니다.

관리자로 로그인하고 각 과제의 `GET /api/v2/projects/{id}/training/catalogue`를 확인하십시오. 기본 GetiTune 사전학습은 꺼져 있으므로 해당 행의 `pretrainedAvailable=false`는 정상입니다. 기본 CPU/CUDA 학습은 사전학습 가중치 없이 가능합니다. `MODU_GETITUNE_PRETRAINED=1`은 별도 승인 후 활성화하며 자세한 가중치 출처는 [엔진 설치 기록](rebuild/engine-getitune.md)을 따릅니다. OCR 서버 인식기는 기본 판독만 지원하므로 `trainable=false`가 정상입니다. 카탈로그는 파일 존재 여부를 주로 확인하므로 해시 확인 후 실제 작업도 실행하십시오.

선택 엔진을 제거하려면 서비스를 중지하고 해당 스위치와 실행 환경의 경로 재정의를 제거한 후 아래에서 해당 항목만 선택하십시오. 설치를 지워도 저장 모델과 프로젝트는 유지됩니다. 이전 OCR 리더와 새 RealESRNet 전처리는 설치 파일을 계속 참조하므로 그 모델을 사용 중이라면 해당 가중치를 보존하십시오. 제거 후 서비스 재시작과 카탈로그 재확인을 수행하십시오.

```bash
# PatchCore와 패치
rm -rf -- .team-anomaly
rm -f -- "$MV_DATA/weights/"{resnet18.a1.safetensors,resnet34.a1.safetensors,vit_small_patch14_reg4_dinov2.lvd142m.safetensors,vit_base_patch14_reg4_dinov2.lvd142m.safetensors}
# 모바일 또는 서버 OCR 파일, 추가 학습 환경
rm -f -- "$MV_DATA/weights/ppocr-v5-ko/"{det.onnx,rec.onnx,rec.yml}
rm -f -- "$MV_DATA/weights/ppocr-v5-ko/"{server_det.onnx,server_rec.onnx,server_rec.yml}
rm -rf -- .team-ocr-train
# RF-DETR, 화질 개선
rm -rf -- .team-rfdetr-obb "$MV_DATA/weights/rfdetr"
rm -rf -- .team-enhancement "$MV_DATA/weights/realesrnet"
```

## 2. HTTPS 및 브라우저 접속

팀 PC에서 해석되는 이름을 정하고 해당 이름이 SAN에 포함된 서버 인증서를 발급받으십시오. IP 주소로 접속할 경우 인증서의 SAN에 해당 IP도 넣으십시오. 클라이언트가 신뢰하는 사내 CA 또는 공인 CA 체인을 사용하고, 서버 개인 키는 서비스 계정만 읽게 하십시오. 사내 CA를 설치할 경우 IT 관리 절차에 따라 신뢰 루트와 지문을 배포하십시오. 인증서 만료 전에 교체하고 서비스를 재시작하십시오.

```bash
install -d -m 700 "$MV_DATA/tls"
deploy/run --host 0.0.0.0 --port 8443 --origin https://vision.factory:8443 \
  --cert "$MV_DATA/tls/server.crt" --key "$MV_DATA/tls/server.key"
```

시험에서만 localhost SAN을 가진 자체 서명 인증서를 사용할 수 있습니다. 루프백으로 바인딩하고, `curl --cacert "$MV_DATA/tls/server.crt" https://localhost:8443/`처럼 시험 인증서를 지정하십시오. 운영 브라우저에서는 경고 없이 공식 주소로 접속하는지 확인하십시오.

```bash
umask 077
install -d -m 700 "$MV_DATA/tls"
openssl req -x509 -newkey rsa:3072 -nodes -days 30 -subj '/CN=localhost' \
  -addext 'subjectAltName=DNS:localhost,IP:127.0.0.1' \
  -keyout "$MV_DATA/tls/server.key" -out "$MV_DATA/tls/server.crt"
deploy/run --host 127.0.0.1 --port 8443 --origin https://localhost:8443 \
  --cert "$MV_DATA/tls/server.crt" --key "$MV_DATA/tls/server.key"
```

### 내부 시연 예시

사무실에서 접근하는 내부 시연에는 접근을 허용한 사내망에서 1년짜리 자체 서명 인증서를 사용할 수 있습니다. 아래 주소는 시연 서버 예시입니다. 인증서의 SHA-256 지문을 별도 경로로 대조한 후 공개 인증서 `server.crt`를 시연 PC에 설치하여 신뢰를 설정하십시오. 개인 키는 서버에 보관하십시오.

```bash
umask 077
install -d -m 700 "$MV_DATA/tls"
openssl req -x509 -newkey rsa:3072 -nodes -days 365 -subj '/CN=vision.example.internal' \
  -addext 'subjectAltName=DNS:vision.example.internal' \
  -keyout "$MV_DATA/tls/server.key" -out "$MV_DATA/tls/server.crt"
openssl x509 -in "$MV_DATA/tls/server.crt" -noout -fingerprint -sha256
deploy/run --host 0.0.0.0 --port 8443 --origin https://vision.example.internal:8443 \
  --cert "$MV_DATA/tls/server.crt" --key "$MV_DATA/tls/server.key"
# 시연 PC에서 공개 인증서를 지정하여 접속을 확인합니다.
curl --cacert server.crt https://vision.example.internal:8443/
```

### 기존 TLS 역방향 프록시

이미 TLS를 처리하는 같은 서버의 역방향 프록시가 있다면 `deploy/run --behind-proxy --port 18765 --origin https://vision.factory`로 실행하십시오. 앱은 루프백으로 바인딩되며 프록시가 웹과 API 전체를 전달합니다. 프록시에는 업로드 길이 상한(서버 최대 256 MiB)과 원본 Host, HTTPS 스킴을 전달하는 설정이 필요합니다. 다음은 Nginx의 HTTPS 가상 호스트 안에 둘 예입니다.

```nginx
location / {
    client_max_body_size 256m;
    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-Proto https;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_pass http://127.0.0.1:18765;
}
```

실제 접속하는 주소와 포트를 `--origin`에 정확히 지정하십시오. 로그인은 HTTPS 세션 쿠키를 사용하며 쓰기에는 HTTPS Origin과 CSRF 토큰을 검사합니다. 운영 프록시에 프로세스 토큰을 주입하거나 Vite 개발 서버를 붙이지 마십시오. 방화벽에서 팀이 사용하는 TLS 포트를 허용하십시오.

### 사내 MES 웹훅 수신처

설치 관리자가 서비스 환경에 `MODU_WEBHOOK_ALLOWLIST=192.0.2.19/32`처럼 수신 호스트 하나를 지정하고 서비스를 재시작하십시오. 호스트명이나 CIDR을 쉼표로 구분할 수 있습니다. 기본값에서는 공인 목적지만 허용합니다. 서버 자체·루프백·링크 로컬·멀티캐스트 주소는 허용 목록에 넣어도 항상 거절합니다. 관리 → 라인 연동의 저장 화면은 이 구별을 그대로 보여 줍니다: 서버 자신이거나 금지 대역(허용 목록으로도 못 씀), 사내망 주소(허용 목록 등록 필요), 이름을 찾을 수 없음, 그리고 HTTPS·사용자 정보 형식 오류가 서로 다른 문장으로 나옵니다. 수신 인증서의 호스트명과 신뢰 체인도 확인하십시오.

업그레이드는 기존 주소 중 새 정책에 걸리는 프로젝트와 호스트를 표시합니다. 운영 서비스와 같은 환경에서 `.team-backend/bin/python -m backend.webhook_transport "$MV_DATA"`로 다시 점검할 수 있습니다. 설치 허용 목록을 고치면 기존 대기열을 이어서 전송합니다. [보안 검토 및 수신 서명 검증](rebuild/security-review.md)


최초 관리자로 로그인하고 **계정 메뉴 → 관리 → 사용자**에서 구성원 계정을 추가하십시오. 임시 비밀번호는 별도 보안 채널로 전달하십시오. 비밀번호 재설정과 사용 중지는 해당 사용자의 세션을 폐기합니다. 세션 수명은 8시간입니다. [인증 계약](rebuild/auth.md)

## 3. 사용자 서비스 및 로그

서비스용 환경 설정은 `~/.config/modu-team/env`에 두고 권한을 600으로 설정하십시오. 아래 항목은 절대 경로를 사용하십시오. 유닛의 `WorkingDirectory`, `ExecStart`, `ExecStopPost` 및 HTTPS 주소·인증서 경로도 현재 설치에 맞추십시오.

```ini
MV_DATA=/srv/vision/team
MV_DEVICE=cuda
MODU_INSPECTION_FOLDERS=/srv/vision/team/inspection-folders.json
```

```bash
mkdir -p ~/.config/systemd/user
cp deploy/modu-team.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now modu-team
systemctl --user status modu-team
systemctl --user stop modu-team
systemctl --user start modu-team
systemctl --user restart modu-team
journalctl --user -u modu-team -n 100 --no-pager
```

한 데이터 디렉터리에 한 서비스 프로세스와 한 Uvicorn 워커를 사용하십시오. 사용자 서비스 관리자 상태는 `systemctl --user is-system-running`으로 확인하십시오. 로그아웃 후에도 필요한 서버는 `loginctl show-user "$USER" -p Linger`로 설정을 확인하고, 필요 시 시스템 관리자에게 linger 활성화를 요청하십시오.

### 한 서버에 설치 두 개를 둘 때

설치 두 개를 구분하는 값은 아래와 같고, 하나라도 겹치면 서로의 데이터나 서비스를 건드립니다. 한 체크아웃에 `MV_DATA`만 바꿔 두 번 설치하지 마십시오.

| 구분할 것 | 어디서 바꾸는가 |
| --- | --- |
| 체크아웃 | 설치마다 별도 디렉터리(`~/modu-vision-a`, `~/modu-vision-b`). 실행 환경(`.team-*`)과 웹 빌드가 체크아웃 안에 만들어집니다. |
| 데이터 | 설치 전에 `MV_DATA`를 설치마다 다르게 지정. 계정·프로젝트·모델·인증서·가중치가 모두 이 아래에 있습니다. |
| 서비스 이름 | `deploy/modu-team.service`를 `~/.config/systemd/user/modu-team-b.service`처럼 다른 이름으로 복사해 `WorkingDirectory`, `ExecStart`의 경로와 포트·`--origin`·인증서·키 경로를 고칩니다. `systemctl --user`와 `journalctl --user -u`에도 새 이름을 씁니다. |
| 환경 설정 파일 | 유닛의 `EnvironmentFile` 경로(기본 `~/.config/modu-team/env`)를 `~/.config/modu-team-b/env`처럼 따로 두고 `MV_DATA`, `MODU_INSPECTION_ROOTS`, `MODU_INSPECTION_FOLDERS`를 그 설치의 값으로 지정합니다. |
| 포트와 주소 | `--port`, `--origin`을 다르게. 브라우저가 쓰는 주소와 `--origin`이 정확히 같아야 로그인이 됩니다. 인증서의 SAN에 그 이름이 있어야 합니다. |
| 서버 폴더 | 한 폴더를 두 설치가 함께 감시하지 않게, 설치마다 입력·출력 경로를 분리합니다. |
| GPU | 설치마다 장치 예약 기록이 `$MV_DATA/state/resource_leases.sqlite3`로 따로라서 서로의 학습을 알지 못합니다. 관리 → GPU의 `고른 GPU만 사용`으로 설치마다 다른 물리 GPU를 지정하십시오. |
| 업그레이드·백업 | `deploy/upgrade`의 `CHECKOUT`, `TEAMCTL`과 백업 아카이브 경로를 설치마다 따로 지정합니다. |

시험 설치를 운영 설치와 같은 서버에 둘 때도 같은 규칙을 씁니다. 시험이 끝나면 서비스를 끄고(`systemctl --user disable --now`) 유닛 파일과 `MV_DATA`, 체크아웃을 지웁니다.

새 데이터 경로를 사용하면 기존 셸의 `VISION_RESOURCE_LEASE_DB` 설정을 해제하십시오. 기본 장치 예약 DB는 `$MV_DATA/state/resource_leases.sqlite3`입니다.

서비스 로그는 journald의 회전 및 보존 정책을 따릅니다. `journalctl --disk-usage`로 사용량을 확인하고 보존 기간이 운영 요건에 맞는지 시스템 관리자와 확인하십시오. 계정·프로젝트 감사 기록 및 학습 워커 파일은 앱 데이터와 함께 보존합니다. 로그에 쿠키·비밀번호·인증 헤더·요청 본문을 추가하지 마십시오.

서비스는 진행 중인 HTTP 연결의 정리를 최대 5초 기다린 뒤 학습 취소를 요청하고 최대 60초 기다립니다. systemd는 이후 같은 cgroup에 남은 프로세스를 정리합니다. 백업 전 서비스가 멈췄으며 로그에 `Training and server processes exited.`가 있는지 확인하십시오. 재시작 후에는 프로젝트의 작업 기록과 모델을 확인하십시오. 이미 완료된 모델은 계속 사용할 수 있습니다. 개별 학습의 중지는 요청 접수와 종료 확인의 두 단계입니다. 준비 중에 요청했어도 작업자 종료와 장치 예약 해제가 모두 확인될 때까지 학습 화면은 중지 중으로 표시합니다.

## 4. 공유 GPU 관리

```bash
nvidia-smi --query-gpu=index,uuid,name,memory.used,memory.free --format=csv
nvidia-smi --query-compute-apps=gpu_uuid,pid,process_name,used_memory --format=csv
```

관리 → GPU 화면의 장치는 서버 장비의 물리 GPU이며 `nvidia-smi`의 순서와 같습니다. 서비스에 `CUDA_VISIBLE_DEVICES`가 비어 있거나 GPU가 없는 서비스(CPU 설치)는 물리 GPU를 모두 조회해도 서버 프로그램에는 한 장도 보이지 않으며 `logicalIndex`가 null입니다. 이 경우 화면은 "학습에 쓸 수 없음"과 안내 문장을 보여 주며 학습은 CPU로 돕니다. 장치를 열려면 서비스 환경 설정에서 `CUDA_VISIBLE_DEVICES`에 장치 UUID를 지정하고 서비스를 재시작하십시오.

장치 할당 정책 및 작업 스케줄러가 있으면 해당 규정을 우선 적용하십시오. 서비스에서 볼 수 있는 GPU를 `CUDA_VISIBLE_DEVICES`로 제한할 경우 UUID를 사용하고, API의 `index`(물리 번호)와 `logicalIndex`(프로세스 내부 번호)를 함께 확인하십시오. `GET /api/v2/server/gpus`의 `heldBy`는 모두비전 작업 ID이며 `externalProcess`는 관측된 외부 컴퓨팅 프로세스입니다. 공유 서버에서 별도 스케줄러를 대체하는 예약은 아니므로, 관리자와 물리 GPU 사용 범위를 미리 합의하십시오.

GPU 설정 화면이 없는 빌드에서는 관리자 로그인 상태로 같은 출처의 브라우저 개발자 도구에서 다음을 실행할 수 있습니다. `[0]`은 사용이 승인된 물리 GPU 번호로 변경하십시오. `null`은 보이는 장치 전체, `[]`는 새 GPU 학습 접수의 일시 중지입니다. 변경은 다음 예약에 적용됩니다.

```js
const csrf = document.cookie.split('; ').find((c) => c.startsWith('__Host-mv-csrf='));
const result = await fetch('/api/v2/server/gpus/settings', {
  method: 'PUT',
  headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf.split('=')[1] },
  body: JSON.stringify({ allowedGpuIndices: [0], maxConcurrentJobs: 1 }),
});
console.log(result.status, await result.json());
```

학습이 대기할 때는 작업의 `waitReason`과 GPU 인벤토리, 메모리, 외부 프로세스, 동시 실행 상한을 확인하십시오. 다른 사용자의 프로세스를 종료하지 마십시오. CUDA 패치 판정 전용 장치를 지정했다면 학습 풀에서는 해당 장치가 제외됩니다. [GPU API 계약](rebuild/api-v2.md)

## 5. 서버 폴더 검사 및 도우미

설치 시 `MODU_INSPECTION_ROOTS=/srv/vision/incoming:/srv/vision/sorted`처럼 허용할 기존 폴더의 절대경로를 콜론으로 구분해 지정하십시오. 서비스 계정에 입력의 읽기 권한과 출력의 읽기·쓰기 권한을 부여하십시오. 출력은 입력 트리 밖에 두십시오. 환경 변수 설정을 적용하려면 서비스를 재시작합니다. 관리자는 **계정 메뉴 → 관리 → 감시 폴더**에서 등록할 수 있습니다. 자동화에는 [서버 폴더 API](rebuild/api-v2.md#서버-폴더-등록)를 사용합니다.

기존 설치의 `MODU_INSPECTION_FOLDERS`에서 아래 형식의 UTF-8 파일을 처음 사용할 때 이름을 유지하여 이관합니다. 그 뒤 변경은 **관리 → 감시 폴더** 또는 관리자 API에서 합니다. 허용 루트를 지정하지 않은 기존 설치는 이관된 실제 경로를 계속 사용할 수 있습니다. 신규 등록을 열려면 허용 루트를 설정하십시오. 이관한 등록과 감사 기록은 프로젝트 상위 데이터 폴더의 `inspection-folders.sqlite`에 저장되므로 백업에 포함하십시오.

```json
{"input":{"라인 1":"/srv/vision/incoming/line1"},"output":{"검사 보관":"/srv/vision/sorted"}}
```

검사 화면에서 한 번 검사하거나 등록 폴더를 감시할 수 있습니다. 장비가 파일을 완성한 뒤 원자적으로 이름을 바꾸는 게시 방식을 우선 검증하십시오. 라인 통합은 프로젝트별 추론 키와 서명 웹훅을 사용합니다. 검사 스냅샷과 결과는 프로젝트의 `v2/inspections/<id>/`에 저장됩니다. 운영자가 별도로 복사한 출력은 프로젝트 삭제 후에도 남습니다.

외부 도우미 연결이 승인된 경우에만 관리자 설정에서 회사 API 키를 저장하거나 `MODU_ASSISTANT_OPENAI_API_KEY`를 서비스 환경에 공급하십시오. 키와 실행 이력이 있는 백업을 비공개로 관리하십시오. 비용 상한과 파일명 전송 설정을 확인하며 요청에 기밀을 입력하지 마십시오. [도우미 서버 운영](rebuild/assistant-server.md)

### 검사 기본값과 판정 근거

새 양품/불량 분류에서 서버 엔진과 허용된 가중치가 준비됐고 실제 학습에 두 이름표가 모두 있으며 5,195장 이하이면 빠른 분류를 사용합니다. 이상 영역은 PatchCore가 기본이며, 선택하는 백본·입력 방식·특징 예산은 장치와 사진에 따라 달라집니다. 모델 기록에서 실제 설정을 확인하십시오.

프로젝트 설정의 기본 목표 미검률은 5%입니다. 새 양불 분류, 불량을 검증한 이상 영역, 검출·분할의 자동 합격은 따로 확인한 불량의 미검률 상한이 목표 이내일 때 열립니다. 놓친 불량이 0건이라면 동일 부품의 여러 컷을 한 묶음으로 세어 최소 59묶음이 필요합니다. 보류 중에는 양품 후보도 재검으로 전달되며 현장에서 확인한 불량이 근거로 쌓입니다. 자동 합격이 열린 뒤에도 기본 5%(또는 `두 사람 확인` 비율 중 큰 값)의 무작위 표본 확인을 유지하고, 놓친 불량이 확인되면 자동 합격을 다시 닫고 홈 알림과 웹훅에 기록합니다. 양품만으로 학습하는 이상 영역의 기본 확인 비율은 10%(다음 학습부터 적용)이며, 기본 시작 설정은 `미검증 상태에서 합격 허용`입니다. 현장에서는 제품·LOT 조건에 맞는 별도 판정 근거를 확보하십시오. [자동 합격이 열리기까지](manual/auto-pass.md) · [측정값](rebuild/quality-defaults.md)

## 6. 백업·복구·업그레이드

`MV_DATA`의 `projects`에 원본, 주석, 검사, 모델이 있으며 `accounts`에 계정·세션, `state`에 작업 원장과 장치 상태가 있습니다. `thumbs`, `splits`, `flows`, `assistant` 등도 함께 보존하십시오. TLS 키, 비공개 가중치나 도우미 키를 포함할 수 있으므로 아카이브의 권한을 제한하고 암호화된 보관 위치를 사용하십시오. 데이터 외부의 검사 입력·출력, 유닛, 환경 파일은 별도 백업 대상입니다.

```bash
systemctl --user stop modu-team
systemctl --user show modu-team -p ActiveState -p Result
archive="$HOME/modu-team-$(date +%Y%m%d-%H%M%S).tar.gz"
MV_DATA=/srv/vision/team deploy/backup "$archive"
systemctl --user start modu-team
```

복원할 서버에 같은 버전의 코드와 Python 실행 환경을 준비하십시오. 전용 서비스가 중지된 상태에서 백업 파일을 옮기고, 서비스 계정으로 **아직 존재하지 않는 새 데이터 폴더**를 지정합니다. 스크립트는 검증 실패 시 생성한 폴더를 정리합니다. 이전 설치와 백업 파일은 별도로 보관하십시오.

```bash
MV_DATA=/srv/new-disk/team deploy/restore "$archive"
```

복원이 끝나면 검증 요약이 출력됩니다. 각 줄의 뜻은 다음과 같습니다.

- `<프로젝트 ID> 일치 · 사진 N · 이름표 M · 모델 K · 판정 P · 모델 해시 H개`: 프로젝트별 수량과 모델 파일 SHA-256이 백업 시점과 일치합니다.
- `작업 중단 처리 · <작업 번호>`: 백업 당시 진행 중이던 학습 작업을 중단 상태로 기록했습니다.
- `장치 예약 해제 · N건`: 복원본의 GPU 장치 예약을 모두 해제했습니다.
- `재확인 필요 · <폴더 이름> · <경로>`: 외부 검사·감시 폴더가 새 경로에 없습니다. 해당 경로를 마운트하거나 관리 화면에서 수정하십시오.
- 불일치(`SHA-256 불일치` 또는 항목 `불일치`)가 있으면 오류로 종료하고 새로 만든 복원 폴더를 정리합니다.

서비스 환경 파일의 `MV_DATA`, 인증서, 허용 폴더, 가중치 경로 재정의 및 실행 파일 위치를 새 서버에 맞춘 뒤 시작하고 실제 계정으로 로그인해 사진과 판정 기록을 확인하십시오.

이전 수동 tar 및 업그레이드 tar는 원래 프로젝트 명세에서 경로를 읽어 이관합니다. 비교 명세가 없는 구형 백업은 현재 읽을 수 있는 수량을 표시하며 운영자가 원본 기록과 대조해야 합니다. 새 백업에서는 `backups`, `tmp`, 최초 관리자 비밀번호 파일을 제외합니다. [저장 위치와 개발 서버 복원 시험](rebuild/team-relocation.md)

업그레이드 전에는 서비스 중지, 백업 및 현재 커밋 기록을 완료하십시오. 다음 커밋의 별도 체크아웃에서 같은 `MV_DATA`와 엔진 선택으로 `deploy/install`을 실행하십시오. 설치가 끝나면 유닛의 실행 경로와 작업자 종료 검사 경로를 새 체크아웃으로 바꾸고 `systemctl --user daemon-reload` 후 시작하십시오. 로그인, GPU 설정, 기존 프로젝트와 모델의 판정을 확인하십시오. 문제가 있으면 서비스를 중지한 후 이전 코드와 업그레이드 전 백업을 함께 복원하십시오.

전용 체크아웃을 제자리에서 업데이트하는 내부 시연에서는 `deploy/upgrade CHECKOUT TEAMCTL COMMIT`을 사용할 수 있습니다. 실행 전에 `MV_DATA`, `MV_DEVICE`, 해당 선택 스위치를 설정하십시오. 도구 경로가 셸 초기화에 의존하는 시연 서버는 `MV_INSTALL_ENV`에 서버 환경 스크립트의 절대 경로를 지정하십시오. 스크립트를 읽을 수 없거나 uv·Node.js 24·npm이 실행되지 않으면 서비스 중지 전에 실패합니다. `TEAMCTL`은 소유 서비스의 `start`와 `stop`을 실행하는 스크립트이며, 중지 명령은 프로세스가 끝날 때까지 기다려야 합니다. 시연 서버에서는 이 도구를 체크아웃 외부에 복사해 `teamctl upgrade COMMIT`으로 호출합니다.

```bash
MV_DATA=/srv/vision/team MV_DEVICE=cuda MV_ENABLE_ANOMALY=1 \
  deploy/upgrade /srv/vision/work /srv/vision/team/teamctl 새_커밋_SHA
```

도구는 기존 커밋과 대상 커밋을 확인하고, 필요한 경우 체크아웃의 `origin`을 가져옵니다. 서비스를 중지한 다음 계정·세션, 예약과 작업 원장, 프로젝트와 모델, 인증서 및 설정을 검증된 아카이브로 `$MV_DATA/backups`에 저장합니다. 기존 백업, `tmp` 작업 파일, 최초 관리자 비밀번호가 담긴 `admin-password`는 이 아카이브에서 제외됩니다. 계정 DB는 보존되며 비밀번호 파일은 원래 위치에 남습니다. 설치 오류가 나면 서비스를 중지 상태로 유지합니다. 이관을 되돌릴 때는 원래 커밋과 이관 전 백업을 함께 사용하십시오. 이전 버전 코드로 되돌릴 경우에는 원래 위치에 기존 형식대로 압축을 풀어 이전 버전의 경로 규칙을 유지하십시오. 백업 보존과 디스크 여유 공간을 정기적으로 확인하십시오.

프로젝트별 디스크 사용량은 다음과 같이 확인할 수 있습니다. 디렉터리 이름 끝의 ID를 프로젝트와 대조하십시오. 공용 캐시·썸네일·외부 검사 사본은 프로젝트별 수치에 포함되지 않으므로 따로 확인하십시오.

```bash
find "$MV_DATA/projects" -mindepth 1 -maxdepth 1 -type d -exec du -sh -- {} + | sort -h
du -sh -- "$MV_DATA"
df -h -- "$MV_DATA"
```

서비스를 제거할 경우 `systemctl --user disable --now modu-team`으로 중지하고 설치한 유닛을 제거한 뒤 `daemon-reload`를 실행하십시오. 데이터와 키는 복구 가능 여부를 확인한 뒤 별도로 관리하십시오.

## 7. 설치 확인

브라우저로 최초 관리자 로그인, 구성원 추가, 생성한 시험 사진의 분류 학습·검사 결과 확인, 로그아웃을 실행하십시오. 사용자 서비스 재시작 후 기존 프로젝트, 모델 결과 및 GPU 설정을 확인하십시오. 합성 사진 시험은 제품의 동작과 설치 상태를 확인하는 절차입니다.

설치 점검용 Chromium 스크립트는 `web/e2e-team/rehearsal.spec.ts`에 있습니다. 전용 시험 설치에서만 실행하십시오. 스크립트는 시험용 관리자, 물리 GPU 선택, 등록 폴더 및 시작·중지·재시작 명령이 설정된 임시 서버를 사용하며, 시험 프로젝트와 계정을 남기고 학습 중 서비스를 재시작합니다.

준비할 것은 아래와 같고, 첫 설치가 만들어 주는 것은 없습니다.

1. **자격 증명.** `$MV_DATA/admin-password`(권한 600)에 관리자 비밀번호 한 줄을 직접 만드십시오. 시험 관리자 비밀번호를 쓰고, 운영 설치에는 두지 마십시오. 시험이 끝나면 지웁니다. 업그레이드 아카이브는 이 파일을 제외합니다.
2. **입력 폴더.** `$MV_DATA/incoming`을 만들고 관리 → 감시 폴더에서 이름 `시험 입력`으로 등록합니다. 허용 경로(`MODU_INSPECTION_ROOTS`)에 이 폴더가 들어 있어야 합니다.
3. **재시작 명령.** `$MV_DATA/teamctl`을 실행 가능하게 만들고 `teamctl restart`가 서비스를 다시 시작한 뒤 돌아오게 하십시오(예: `systemctl --user restart modu-team`을 부르는 두 줄 스크립트).
4. **브라우저.** 스크립트는 Playwright의 Chromium을 씁니다. `deploy/install`의 웹 패키지 설치(`npm ci`)는 브라우저 실행 파일을 받지 않으므로, 시험을 실행할 계정에서 한 번 `cd web && npx playwright install chromium`을 실행하십시오. 인터넷이 필요하며 `~/.cache/ms-playwright`에 수백 MiB가 쌓입니다. 시스템 라이브러리가 없으면 `npx playwright install-deps chromium`이 필요하고 이는 시스템 관리자 권한이 있어야 합니다. 인터넷이 막힌 서버는 다른 서버에서 받은 캐시 디렉터리를 복사해 `PLAYWRIGHT_BROWSERS_PATH`로 지정하십시오. 시험용 인증서를 쓰는 서버의 HTTPS 오류는 스크립트 설정이 무시하며 다른 용도에는 쓰지 않습니다.

```bash
cd web
MV_TEAM_URL=https://localhost:8443 MV_TEAM_GPU_INDEX=0 \
  MV_TEAM_REHEARSAL_DIR="$MV_DATA" \
  npx playwright test -c playwright.team.config.ts rehearsal.spec.ts
```

`MV_TEAM_GPU_INDEX`는 사용이 승인된 물리 GPU 번호입니다. 설치된 GPU가 없는 CPU 서비스에서는 GPU 부분의 확인이 의미가 없으므로 이 스크립트로 GPU 학습을 시험하지 마십시오.

### 관리자 API 설치 시험

분할 생성 사진 시험은 시연 GPU 메모리 접수 범위에 맞춰 입력 256·배치 2로 실행합니다. 시험 데이터 경로에 `admin-password`와 신뢰할 인증서 `tls/server.crt`가 이미 있는 시연 설치에서 실행합니다. 스크립트는 생성 사진으로 임시 프로젝트를 만들고 판정 이후 그 프로젝트만 삭제합니다. 비밀번호는 TLS 로그인 요청 안에서만 사용합니다. 출력에는 의도적으로 낮은 에포크의 결과가 표시되므로 품질 판정에는 [실사진 기록](STATUS.md#자동-합격의-기준과-실제-작업량)을 사용하십시오.

```bash
.team-backend/bin/python -m scripts.rebuild.team_demo_smoke https://vision.example.internal:8443 "$MV_DATA"
```

## 검출·분할 사전학습 가중치

서버 관리의 GPU 화면에서 YOLOX-Tiny와 SegNeXt-T 파일별 설치 여부와 해시 일치 여부를 확인할 수 있습니다. 운영자가 사용 승인을 받은 파일을 `PRETRAINED_WEIGHTS_CACHE_DIR`로 지정한 디렉터리에 설치하십시오. 두 파일 이름과 SHA-256은 [가중치 이용 조건](STATUS.md#가중치-이용-조건)에 있습니다. 서버 실행 환경에서 `MODU_GETITUNE_PRETRAINED=0`을 지정하면 설치한 파일도 사용하지 않습니다. 모델 기록의 초기화 방식과 해시로 실제 사용 여부를 확인하십시오.
