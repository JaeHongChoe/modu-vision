# 모두비전 팀 서버 운영 안내

Ubuntu 22.04 x86_64 서버의 전용 계정으로 설치하고 팀에 HTTPS 접속 주소를 알리십시오. 사용자 관리와 GPU 허용 범위 변경에는 서버 관리자 권한이 필요합니다. 프로젝트 삭제는 서버 관리자와 해당 프로젝트 담당자가 할 수 있습니다.

## 1. 설치 및 첫 관리자 생성

**인터넷이 없는 서버**에서는 [오프라인 설치 묶음의 현장 운영자 안내](rebuild/offline-delivery.md#현장-운영자)를 따르십시오. 배포 담당자에게서 승인된 묶음과 별도 경로로 전달받은 SHA-256을 대조한 뒤 묶음 안의 `install`을 실행합니다. 현장 서버에는 uv, Node.js, npm을 따로 설치하지 않아도 됩니다. 아래 절차는 인터넷에 연결된 서버에서 소스로 설치할 때 사용합니다.

### 사전 준비

- Ubuntu 22.04 x86_64의 전용 일반 계정과 Git, OpenSSL, curl, tar, flock, awk, sha256sum, systemd 사용자 서비스 관리자를 준비하십시오. 관리자에게 제공받은 저장소 URL과 배포 커밋을 확인하십시오.
- [uv 설치 안내](https://docs.astral.sh/uv/getting-started/installation/)의 사용자 설치 절차를 따라 설치하고 `uv --version`을 실행하십시오. 설치기는 uv로 Python 3.13을 준비합니다.
- [Node.js 다운로드](https://nodejs.org/en/download)에서 Linux x64용 24.x와 함께 제공되는 npm을 계정에 설치하고 `node --version` 및 `npm --version`을 실행하십시오. 설치와 업그레이드를 실행하는 셸에서 두 도구와 uv가 모두 PATH에 있어야 합니다.
- 데이터 폴더는 파일 시각을 2초 이하의 단위로 기록하는 파일 시스템에 두어야 합니다.
- 설치 중에는 잠금 파일의 패키지와 웹 의존성을 내려받을 네트워크가 필요합니다. 기본 CPU 학습은 설치 후 인터넷 연결과 사전 학습 파일을 요구하지 않습니다.
- 체크아웃 뒤 서비스 계정에서 `deploy/check-prerequisites`를 실행하십시오. 운영체제, 계정, 위 도구와 버전, 체크아웃과 데이터 폴더의 여유 공간(50 GiB 이상), systemd 사용자 서비스 관리자와 linger, GPU, 패키지 저장소 연결을 확인하고 고칠 항목을 `실패`로 보입니다. 아무것도 내려받거나 바꾸지 않습니다.

### 체크아웃과 설치

공급받은 주소와 배포 커밋을 각각 `MV_REPOSITORY`, `MV_RELEASE`에 설정하십시오. 아래 예시의 관리자 아이디와 접속 주소를 바꾸십시오. GPU·선택 엔진을 설치한다면 사전 점검 뒤 [GPU와 선택 엔진을 포함한 설치](#gpu와-선택-엔진을-포함한-설치)로 가십시오.

```bash
git clone "$MV_REPOSITORY" "$HOME/modu-vision"
cd "$HOME/modu-vision"
git checkout --detach "$MV_RELEASE"
git rev-parse HEAD
export MV_DATA="$HOME/.local/share/modu-team"
export MV_ADMIN=admin
export MV_ADDRESSES="vision.example.internal 192.0.2.10"
deploy/check-prerequisites
```

`MV_ADDRESSES`에는 사용자가 브라우저에 입력할 서버의 주소를 모두 적습니다. 서버 이름과 IP 주소를 `https://`와 포트 없이 빈칸이나 쉼표로 나눕니다. 서비스 등록 때 `--origin`에 넣은 주소에서만 로그인할 수 있습니다. 지정하지 않으면 터미널에서 실행한 처음 설치가 묻습니다. 알림 메일과 사내 계정 로그인의 링크에는 첫 주소를 쓰며, 다른 주소를 쓰려면 `MV_LINK_ADDRESS`에 적습니다. `deploy/check-prerequisites`가 받은 주소와 링크에 쓸 주소를 보여 줍니다. 설치가 끝나면 이 주소로 서비스를 등록하는 명령을 출력합니다. 주소는 나중에도 더하거나 바꿀 수 있습니다. [접속 주소를 더하거나 바꾸기](#접속-주소를-더하거나-바꾸기)

사전 점검의 실패 항목을 고친 뒤 기본 CPU 학습 환경을 설치하려면 다음 명령을 실행합니다.

```bash
deploy/install
```

최초 설치에서는 터미널에서 첫 관리자 비밀번호를 두 번 입력합니다. 두 입력이 같아야 계정이 만들어집니다. 비밀번호는 12자 이상이며 같은 글자의 반복, `1234`·`abcd`·`qwerty` 같은 연속, 관리자 로그인 아이디가 들어간 것, 저장소에 들어 있는 흔한 비밀번호 목록(`backend/common_passwords.txt`)에 있거나 그 단어에 숫자·기호만 붙인 것은 거절합니다. 거절되면 까닭을 보이고 다시 묻습니다(세 번까지). 설치하는 관리자가 직접 정한 비밀번호이므로 첫 로그인 때 바꾸라고 요구하지 않습니다. 비밀번호는 명령 인수, 환경 변수, 배포 파일, 이력이나 로그에 남기지 마십시오. 설치의 마지막 단계(`backend.team_server init`)에서 비밀번호를 입력합니다. 원격 접속을 `ssh -t`로 열면 터미널이 있으므로 그대로 입력하면 됩니다. 설치기는 Python 3.13 백엔드와 GetiTune 환경을 별도로 구성하고 웹을 HTTP API 및 팀 로그인 모드로 빌드합니다. 같은 데이터의 계정 DB에 계정이 있으면 관리자 생성 절차가 생략됩니다.

**터미널이 없는 원격 설치**(자동화 도구, `ssh -T`, CI 등)에서는 첫 관리자 비밀번호를 표준 입력에서 한 줄만 읽습니다. 터미널의 확인 입력을 생략하므로 입력값을 미리 확인하십시오. 설치 서버에서 권한 600의 임시 파일에 비밀번호 한 줄만 담아 표준 입력으로 연결하고, 설치가 끝나면 파일을 바로 지우십시오. 파일은 홈 디렉터리의 비공개 위치에 두고 `$MV_DATA`나 체크아웃 안에는 두지 마십시오. 비밀번호를 `echo`나 명령 인수로 넘기면 셸 이력과 프로세스 목록에 남으므로 쓰지 마십시오.

```bash
umask 077
install -m 600 /dev/null "$HOME/.mv-admin-pw"
cat > "$HOME/.mv-admin-pw"        # 비밀번호 한 줄을 붙여 넣고 Ctrl+D (또는 안전한 비밀 저장소에서 파일로 내려받기)
deploy/install < "$HOME/.mv-admin-pw"
shred -u "$HOME/.mv-admin-pw" || rm -f -- "$HOME/.mv-admin-pw"
```

설치 점검 스크립트(7절)가 쓰는 `admin-password` 파일은 이 설치가 만들지 않습니다. 필요하면 시험 관리자 비밀번호로 따로 만드십시오.

**내려받기 예고.** 처음 설치하거나 학습 장치와 선택 기능 구성을 바꾸어 다시 설치할 때는 내려받기 전에 받을 환경과 설치 후 크기, 예상 시간을 출력합니다. CPU 기본 구성은 서버 실행 환경 약 1.7 GiB, 학습 엔진 약 2.5 GiB, 웹 화면 패키지 약 0.2 GiB로 합계 약 4.4 GiB이고, `MV_DEVICE=cuda`는 각각 5.4 GiB와 6.9 GiB입니다. 선택 엔진(`MV_ENABLE_*`)을 켜면 그 크기를 더합니다. 내려받는 양은 압축 패키지라 설치 크기보다 적습니다(전체 선택 묶음 실측: 설치 약 27 GiB에 패키지 6.6 GiB). 예고의 시간은 100 Mbps 회선에서 설치 크기의 4분의 1부터 전부를 받는 범위이며, 이어서 설치에 몇 분이 더 걸립니다. 이미 받은 패키지(uv 캐시)는 다시 받지 않습니다. 터미널에서 실행하면 계속할지 묻습니다(Enter는 계속, `n`은 아무것도 받지 않고 멈춤). 묻지 않게 하려면 `MV_YES=1`을 지정하십시오. 터미널이 없으면 묻지 않습니다. 마지막으로 설치를 마친 구성과 같으면 안내와 확인을 생략합니다.

**같은 서버의 다른 설치.** 설치는 내려받기 전에 같은 서버의 다른 설치를 확인합니다(`deploy/check-other-installation`). 같은 데이터 폴더(`MV_DATA`)를 쓰는 서버가 실행 중이면 멈추고, 먼저 서버를 멈추거나(`systemctl --user stop modu-team`, 업그레이드는 `deploy/upgrade`가 멈춤) 다른 `MV_DATA`를 지정하라고 안내합니다. 다른 데이터 폴더의 설치가 실행 중이면 `[another_installation]` 경고와 함께 바꿀 것(다른 `MV_DATA`, 다른 `--port`와 `--origin`의 포트, 상시 서비스는 계정마다 하나)을 보이고 계속합니다. 이 계정에 다른 체크아웃의 서비스가 이미 등록되어 있으면 알립니다. [서버당 설치 하나](#서버당-설치-하나)

**HTTPS 인증서.** 서버는 인증서 없이 시작하지 않습니다. 설치 끝에 `$MV_DATA/tls/server.crt`가 없으면, 터미널에서 실행한 처음 설치는 시험·시연용 자체 서명 인증서를 지금 만들지 묻습니다. 자동 설치에서는 `MV_TLS=self-signed`를 지정하면 같은 일을 합니다. 인증서에는 `MV_ADDRESSES`의 이름과 IP 주소가 모두 들어갑니다(지정하지 않으면 서버 이름). 지정하지 않으면 인증서를 준비하는 방법만 출력합니다. 이미 있는 인증서는 바꾸지 않습니다. 이전 판의 자체 서명 인증서만 예외입니다([이전 판의 자체 서명 인증서](#이전-판의-자체-서명-인증서)). 운영 인증서와 바꾸는 방법은 [2절](#2-https-및-브라우저-접속)을 따르십시오.

### GPU와 선택 엔진을 포함한 설치

기본 설치는 CPU 백엔드, GetiTune, 웹 화면을 구성합니다. GPU 목록을 확인할 서버에서는 서비스 계정으로 `nvidia-smi`가 오류 없이 실행되는지 먼저 확인하십시오. 도구와 드라이버 라이브러리를 별도 경로에 설치했다면 해당 설치에서 요구하는 `PATH`와 `LD_LIBRARY_PATH`를 3절의 사용자 서비스 환경 파일에도 지정하십시오. 사용자 서비스는 로그인 셸의 초기화 스크립트를 읽지 않습니다. NVIDIA 드라이버의 CUDA 13.0 지원 여부와 사용 가능한 카드는 `nvidia-smi`로 확인하십시오. CPU에서 CUDA로 전환할 때는 새 체크아웃을 사용하십시오. 아래 한 번의 명령으로 전체 선택 구성을 설치할 수 있습니다. 필요한 항목만 남겨 실행할 수도 있습니다. 최초 실행 전에 [가중치 이용 조건](STATUS.md#가중치-이용-조건)을 검토하십시오.

```bash
# 앞에서 지정한 MV_DATA를 그대로 씁니다.
export MV_DEVICE=cuda
export MV_ENABLE_ANOMALY=1
export MV_ENABLE_OCR=1 MV_ENABLE_OCR_SERVER=1 MV_ENABLE_OCR_TRAIN=1
export MV_ENABLE_RFDETR_OBB=1 MV_ENABLE_ENHANCEMENT=1
deploy/install
deploy/install-optional verify-selected
if [ "${MV_ENABLE_ENHANCEMENT:-0}" = 1 ]; then
    (cd "$MV_DATA/weights/realesrnet" && sha256sum -c RealESRNet.onnx.sha256)
fi
```

일부 엔진만 설치하는 경우에는 필요한 설정만 남기고, 설치할 때와 같은 셸에서 `deploy/install-optional verify-selected`로 확인하십시오. 새 셸에서는 자료 경로와 선택한 엔진의 설정을 다시 지정합니다. 예를 들어 이상 영역 찾기만 설치했다면 `MV_ENABLE_ANOMALY=1 deploy/install-optional verify-selected`로 파일 네 개를 확인합니다. 모든 선택 파일을 갖춘 서버에서는 `deploy/install-optional verify`로 명세 전체를 확인할 수 있습니다. 두 명령 모두 파일을 내려받거나 바꾸지 않습니다.

| 스위치 | 설치 파일 및 시연 서버 디스크 규모 | 카탈로그에서 확인할 항목 | 장치 |
|---|---|---|---|
| 기본 / `MV_DEVICE=cuda` | 시연 CUDA 구성의 `.team-backend` 5.4 GiB, `.team-engine` 6.9 GiB 및 `web/dist` | 분류 EfficientNet-B0/B3, 수평 YOLOX-Tiny/S, SegNeXt-T/S, 회전 YOLOX-Tiny | CPU 또는 CUDA 학습. 검사 판정은 GPU가 실제로 동작하면 GPU, 아니면 CPU(아래 "검사 판정 장치") |
| `MV_ENABLE_ANOMALY=1` | `.team-anomaly`와 ResNet-18/34 및 DINOv2 ViT-S/B 합계 약 7.8 GiB | 이상 탐지 PatchCore 2종과 분류·검출·분할의 패치 4종에서 `engineAvailable`, `pretrainedAvailable`, `trainable` | 설치는 CUDA 환경. PatchCore 실험에서 256px RGB ResNet-18 텐서 최고 58.5 MiB, ResNet-34 80 MiB. 드라이버와 전체 VRAM, 패치 배치의 최대치는 별도 측정 필요 |
| `MV_ENABLE_OCR=1` | `weights/ppocr-v5-ko/`의 `det.onnx`, `rec.onnx`, `rec.yml` 약 18 MiB | 문자 읽기 모바일 인식기 `detectors.mobile` | 기본 CPU ONNX |
| `MV_ENABLE_OCR_SERVER=1` | 같은 경로의 `server_det.onnx`, `server_rec.onnx`, `server_rec.yml` 약 166 MiB | 서버 인식기의 `engineAvailable`, `detectors.server`. 두 세트를 설치하면 각 인식기의 모바일·서버 검출기가 모두 표시됨 | 기본 CPU ONNX |
| `MV_ENABLE_OCR_TRAIN=1` | `.team-ocr-train` 약 1.7 GiB | 문자 읽기 모바일 인식기의 `trainable`. 고정 영역 모바일 인식기만 추가 학습 | CPU |
| `MV_ENABLE_RFDETR_OBB=1` | `.team-rfdetr-obb` 약 7.2 GiB, `weights/rfdetr/` 약 116 MiB | 검출의 `rfdetr_nano_obb` 및 `pretrainedAvailable` | CUDA 13 환경, API에서 메모리 예상량 미측정. 사용할 GPU에서 배치·입력 크기별로 실측 |
| `MV_ENABLE_ENHANCEMENT=1` | `.team-enhancement`와 `weights/realesrnet/` 합계 약 1.8 GiB | 화질 개선 `restoration`의 `trainable`, `realesrnet`의 `pretrainedAvailable` | 기본 CPU 학습 환경과 ONNX 미리보기 |

빈 서버에서는 격리 Python 환경, 패키지 다운로드 캐시, 웹 빌드 및 모델 임시 파일을 위해 프로젝트 데이터·백업과 별도로 **최소 50 GiB의 초기 여유 공간**을 계획하십시오. 이 값은 운영 계획용이며 실제 디스크 접수 기준은 프로젝트 사전 점검에 따릅니다. UV의 캐시와 환경이 같은 파일시스템에 있으면 파일을 공유할 수 있으므로 환경별 `du` 수치의 합과 실제 증가량은 다릅니다. 학습용 일반 CUDA GPU 메모리 어림은 2 GiB에 배치 × 입력 한 변² × 7,000바이트(분할 12,000바이트)를 더한 값이며 가용량의 80%와 비교합니다. 패치의 45MP ViT-B 약지도 특징 임시 파일은 위치 없는 불량 한 장당 약 1.23 GiB의 실측 사례가 있습니다. [일반 엔진 실측](rebuild/engine-getitune.md) · [이상 탐지 실측](rebuild/anomaly-real-data.md) · [패치 실측](rebuild/patch-classification.md)

기본 설치에는 사전 학습 파일이 없습니다. 관리자가 위의 선택 항목을 켜면 설치기가 해당 파일을 Hugging Face에서 받습니다. 사용 전에 게시자의 고지와 사용 조건을 확인하십시오. 제품에 기록된 가중치별 출처와 사용권은 다음과 같습니다.

| 선택한 설치 | 게시처와 파일 | 가중치 사용권 |
|---|---|---|
| `MV_ENABLE_ANOMALY` | timm의 ResNet-18·34 및 DINOv2 ViT-S·B 파일 4개 | Apache-2.0 |
| `MV_ENABLE_OCR`, `MV_ENABLE_OCR_SERVER` | PaddlePaddle의 PP-OCRv5 모바일·서버 검출 및 인식 파일 | Apache-2.0 |
| `MV_ENABLE_RFDETR_OBB` | LibreYOLO의 `LibreRFDETRn-obb.pt` | CC BY 4.0 |
| `MV_ENABLE_ENHANCEMENT` | Kornia의 `RealESRNet_x4plus.safetensors` | BSD-3-Clause |
| 별도 명령 `deploy/install-smartlabel` | akiyamanx가 SAM 2.1 Hiera Tiny를 ONNX로 변환해 공개한 `sam2.1_hiera_tiny.encoder.onnx`와 `sam2.1_hiera_tiny.decoder.onnx` | Apache-2.0 |

[초안용 설치 명령](../deploy/install-smartlabel)은 기본 설치에서 실행하지 않습니다. 별도로 실행하면 지정된 판의 두 파일을 받고 각 파일의 SHA-256을 확인합니다. 나머지 선택 파일의 다운로드 URL과 SHA-256의 전체 목록은 [선택 가중치 명세](../deploy/optional-weights.tsv)에 있습니다. 설치기는 해당 해시와 일치하는 기존 파일을 재사용하고, 다운로드를 검증한 후 원자적으로 게시합니다. RF-DETR과 RealESRNet의 게시 고지를 함께 보관합니다. RealESRNet ONNX는 고정된 Kornia 소스에서 로컬 변환하고 생성한 그래프의 해시를 함께 저장합니다. OCR 사전과 네트워크, PatchCore·패치 및 RF-DETR 가중치는 사용 시에도 런타임에서 해시를 검사합니다.

`deploy/run`은 기본 경로에 구성된 선택 엔진을 자동 설정합니다. 호환 환경을 별도 관리하는 경우 `MODU_ANOMALY_PYTHON`, `MODU_ANOMALY_WEIGHTS`, `MODU_OCR_WEIGHTS`, `MODU_OCR_TRAIN_PYTHON`, `MODU_RFDETR_OBB_PYTHON`, `MODU_RFDETR_OBB_WEIGHTS`, `MODU_ENHANCEMENT_PYTHON`, `MODU_REALESRNET_ONNX`, `MODU_REALESRNET_ONNX_SHA256`을 절대 경로와 실제 해시로 지정하십시오. 패치 가중치는 `MODU_ANOMALY_WEIGHTS`가 가리키는 파일과 같은 폴더에 배치합니다. OCR CUDA 추론은 호환 CUDA/cuDNN 및 ONNX Runtime GPU가 있는 경우에 `MODU_OCR_PROVIDER=CUDAExecutionProvider`로 선택합니다. 패치 및 화질 개선 GPU 추론은 호환 ORT에서 `MODU_PATCH_ORT_DEVICE=cuda:0`으로 선택합니다.

관리자로 로그인하고 각 과제의 `GET /api/v2/projects/{id}/training/catalogue`를 확인하십시오. 검출·분할의 사전 학습 파일은 제품에 들어 있지 않으므로, 관리자가 아래 "검출·분할 사전학습 가중치" 절차로 승인하기 전에는 해당 행의 `pretrainedAvailable=false`가 정상입니다. 분류도 사전 학습 파일이 있으면 사용합니다. 분류는 이름표 수와 관계없이 `MV_ENABLE_ANOMALY=1`로 설치하는 ResNet-18 파일로 빠른 분류 모델을 학습합니다. 이 파일이 없거나 학습 사진이 5,195장보다 많으면 `PRETRAINED_WEIGHTS_CACHE_DIR`의 `efficientnet_b0-0752-0e386130.pth`로 분류 경량형을 학습하며, 이 파일은 제품에 들어 있지 않으므로 [이용 조건](STATUS.md#가중치-이용-조건)을 먼저 확인하십시오. 이 파일이 없으면 사진이 5,195장보다 많아도 빠른 분류를 학습합니다. 두 파일이 모두 없고 분류 정밀형의 파일(`TORCH_HOME`의 `hub/checkpoints/efficientnet_b3_rwightman-b3899882.pth`)만 있으면 분류 정밀형을 그 파일로 학습합니다. 세 파일이 모두 없으면 분류 경량형을 처음부터 학습하고, 그렇게 만든 모델에는 합격 기준이 없습니다. 검출·분할 모델을 운영 모델로 지정하려면 승인된 사전 학습 파일에서 시작한 학습이 필요합니다. `MODU_GETITUNE_PRETRAINED=0`을 지정하면 승인한 파일도 쓰지 않습니다. 다른 값은 지정하지 않은 것과 같으며, 파일이 있는지는 서버가 모델마다 확인합니다. 학습은 파일을 내려받지 않습니다. OCR 서버 인식기는 기본 판독만 지원하므로 `trainable=false`가 정상입니다. 카탈로그는 파일 존재 여부를 주로 확인하므로 해시 확인 후 실제 작업도 실행하십시오.

이상 영역 찾기의 학습 환경이나 가중치가 없거나 가중치 파일의 해시가 다르면(빈 파일과 손상된 파일 포함) 새 프로젝트 화면에서 이 유형을 선택할 수 없으며 관리자에게 설치를 요청하도록 안내합니다. `MV_ENABLE_ANOMALY=1`은 `MV_DEVICE=cuda`에서만 설치되므로 CPU 서버에서는 양품/불량 분류를 사용하십시오. 이미 만든 이상 영역 프로젝트는 그대로 열리지만, 학습 화면이 이유를 보이고 학습 시작은 503 `anomaly_engine_unavailable`로 거절합니다.

**이상 영역 찾기에 Wide ResNet-50-2를 쓸 때**는 관리자가 사용 조건을 확인한 파일을 따로 준비하십시오. `deploy/register-pretrained`와 `deploy/install-optional verify-selected`의 대상에 이 파일은 없습니다. `MV_ENABLE_ANOMALY=1`로 설치한 뒤 서비스 계정으로 다음 명령을 실행합니다. `source_file`에 준비한 파일의 경로를 지정하십시오. 해시가 일치하고 대상 파일이 없을 때만 복사합니다.

```bash
target="$MV_DATA/weights/wide_resnet50_2.racm_in1k.safetensors"
digest=03b71d65fb2c73bb0de079a1781009f27a782ec481d2f64ab3bde9b1cdec3000
printf '%s  %s\n' "$digest" "$source_file" | sha256sum -c - &&
  test ! -e "$target" && test ! -L "$target" && install -m 600 -- "$source_file" "$target"
```

`MODU_ANOMALY_WEIGHTS`를 별도로 지정했다면 그 파일과 같은 폴더에 둡니다. 기본 설치에서는 `resnet18.a1.safetensors`도 그대로 두십시오. 학습 설정을 다시 열어 파일을 확인합니다. PatchCore의 자동 선택은 CUDA 학습 시 이 파일이 있고 GPU 여유 메모리가 6 GiB 이상이면 이 모델을 씁니다.

문자 읽기는 모바일 인식 파일을 설치하면 고정 영역 리더를 만들 수 있습니다. 추가 학습 환경은 판독문으로 모바일 인식기를 다시 학습할 때만 필요합니다. 인식 파일이 없으면 새 프로젝트 화면에서 문자 읽기를 선택할 수 없으며 관리자에게 설치를 요청하도록 안내합니다.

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

### 검사 판정 장치(GPU)

`deploy/install`은 설치 마지막에 `deploy/install-runtime auto`를 실행해 검사 판정에 쓸 ONNX Runtime을 고릅니다. `nvidia-smi`가 GPU를 보여 주는 서버에서는 GPU용 ONNX Runtime 1.26.0과 이것이 쓰는 NVIDIA CUDA 12·cuDNN 9 실행 라이브러리를 PyPI에서 받아 설치하고(제품에 포함하지 않으며, 설치기가 사용 조건 주소를 먼저 보여 줍니다), 작은 시험 모델을 GPU와 CPU에서 각각 실행해 결과가 같은지 확인합니다. 서비스가 시작할 때(`deploy/run`)도 같은 시험을 다시 하고 결과를 한 줄로 남깁니다.

```text
검사 판정은 GPU 1(장치 이름)에서 실행합니다. 서버 프로세스의 CUDA 번호는 0입니다.
GPU용 ONNX Runtime이 CUDA를 열지 못해 검사 판정은 CPU에서 실행합니다. 까닭: ...
```

시험이 통과하지 않으면 판정은 CPU에서 실행하고, 까닭과 조치를 서비스 로그와 `운영 → 모델 → 검사 실행 가속` 화면에 같은 문장으로 보입니다. GPU가 없는 서버, `MV_INSPECTION_DEVICE=cpu`를 지정한 설치, `CUDA_VISIBLE_DEVICES`가 비어 있는 서비스는 CPU로 판정합니다. 판정 장치는 학습과 같은 GPU를 함께 씁니다(서비스에 보이는 마지막 GPU). 검사 전용 GPU로 쓰려면 서비스 환경 파일에 `MODU_PATCH_ORT_DEVICE=cuda:<번호>`와 `MODU_PATCH_ORT_SHARED=0`을 지정하십시오. 그 GPU는 학습에서 빠집니다.

예시에서 장비의 GPU 1만 서버에 허용하면 서버 내부의 CUDA 번호는 0입니다. **관리 → GPU**에서 장비 번호와 CUDA 번호를 함께 확인하십시오. `MODU_PATCH_ORT_DEVICE=cuda:<번호>`에는 CUDA 번호를 씁니다.

판정 장치가 바뀌면(GPU↔CPU, 다른 GPU) 판정 근거의 실행 환경이 달라진 것으로 보고, 바뀌기 전에 사람이 확인한 판정을 새 판정에 이어받지 않습니다. 같은 사진도 다시 확인 대상이 될 수 있습니다. 같은 사진으로 학습하더라도 CPU 서버와 GPU 서버에서 만든 모델과 판정은 달라질 수 있습니다.

### 다른 GPU에서

장치나 드라이버를 바꾼 뒤에는 검사에 투입하기 전에 같은 모델과 사진으로 CPU와 GPU를 대조하십시오. 시작할 때 하는 장치 점검만으로 실제 모델의 판정이 같은지 알 수 없습니다.

1. 운영 설치와 분리한 시험 서버에서 저장소의 [GPU 시험 묶음](../scripts/rebuild/gpu_set.sh)을 실행합니다. [준비할 파일과 환경](rebuild/gpu-lane-2026-12-29.md)에 따라 오프라인 패키지 캐시와 사전 학습 파일을 준비하십시오. 시험 전용 빈 폴더와 결과 폴더, 사전 학습 파일 폴더의 절대 경로를 각각 `GPU_SET_ROOT`, `GPU_LANE_OUT`, `GPU_SET_PRETRAINED`로 내보내십시오. 기본 CPU 번호 4~7을 쓸 수 없으면 `NUMERIC_CORES`에 사용할 연속 네 번호의 범위를 지정합니다. 저장소 최상위 폴더에서 실행합니다.

   ```bash
   export GPU_SET_SECRET="$(openssl rand -hex 24)"
   ulimit -c 0
   bash scripts/rebuild/gpu_set.sh install photos train judge compare train-cpu same-verdicts
   ```

   `judge`와 `compare`는 GPU와 CPU의 판정을 대조합니다. `same-verdicts`는 두 장치에서 학습한 모델을 종류마다 합성 사진 3,000장으로 대조합니다. `FAIL`이나 오류가 나오면 `GPU_LANE_OUT`에서 해당 단계의 기록을 확인하십시오.
2. 모델마다 판정이 다르거나 판정 기준의 반대편으로 넘어간 사진이 0장인지 확인하십시오. 점수 차이의 기준은 GPU, 드라이버, 실행 라이브러리가 기준을 잰 환경과 모두 같을 때만 적용합니다.
3. 한 장이라도 판정이 다르거나 비교를 마치지 못했다면 해당 GPU로 검사하지 마십시오. 합성 사진에서 통과한 경우에도 실제 부품 사진으로 판정 기준 부근과 놓친 불량을 확인한 뒤 사용하십시오.

`deploy/install-runtime`으로 설치 상태를 보고 바꿀 수 있습니다. 서비스 계정으로 체크아웃에서 실행하고, 바꾼 뒤에는 `deploy/teamctl restart`로 서비스를 다시 시작하십시오.

| 명령 | 하는 일 | 사용 조건 |
|---|---|---|
| `deploy/install-runtime status` | 설치된 실행 프로그램과 마지막 판정 장치 시험 결과 | — |
| `deploy/install-runtime gpu` | GPU용 ONNX Runtime과 CUDA 12 실행 라이브러리 설치 후 시험 | ONNX Runtime MIT, NVIDIA CUDA EULA·cuDNN SLA (설치기가 주소를 보임) |
| `deploy/install-runtime cpu` | CPU용 ONNX Runtime으로 되돌림 | MIT |
| `deploy/install-runtime tensorrt` | 가속 실행 TensorRT 10.16 (약 6 GiB). GPU 판정 설치에서만 | NVIDIA TensorRT SLA. 설치기가 조건을 보이고 `동의` 입력 또는 `--accept-licence`를 요구합니다 |
| `deploy/install-runtime openvino` | 가속 실행 OpenVINO (CPU 판정 설치에서만. GPU용 ONNX Runtime과 함께 설치할 수 없음) | ONNX Runtime MIT, OpenVINO Apache-2.0 |
| `deploy/install-runtime remove tensorrt` / `remove openvino` | 선택 실행 프로그램 제거 | — |

설치와 제거, 동의한 계정과 시각은 `$MV_DATA/state/runtime-install.json`에 남습니다. 인터넷이 없는 서버는 같은 잠금 파일(`deploy/backend-ort-gpu.lock`, `deploy/runtime-tensorrt.lock`, `deploy/runtime-openvino.lock`)의 파일을 다른 컴퓨터에서 받아 옮긴 뒤 `deploy/install-runtime gpu --wheels <폴더>`처럼 지정합니다. 해시가 잠금 파일과 같아야 설치됩니다. 오프라인 설치 묶음(`deploy/offline`)은 이 파일들을 포함하지 않으므로 기본으로 CPU에서 판정합니다. [라이선스 결정](rebuild/licence-decisions.md)

### 관리자 비밀번호를 잊은 경우

다른 서버 관리자가 있으면 `관리` → `사용자 관리`에서 임시 비밀번호를 요청하십시오. 로그인할 수 있는 관리자가 없을 때는 서버의 데이터 폴더를 읽고 쓸 수 있는 서비스 계정으로 복구합니다.

1. 작업 중인 검사를 마치고 팀 서버를 중지합니다. 백업도 끝난 뒤 진행하십시오.
2. 서버 터미널에서 설치 폴더로 이동합니다. `MV_DATA`는 기존 데이터 폴더로, `MV_ADMIN`은 재설정할 관리자의 로그인 아이디로 지정합니다.
3. 아래 명령을 실행하고 임시 비밀번호를 두 번 직접 입력합니다. 명령 인수나 파일로는 비밀번호를 받지 않습니다.

```bash
.team-backend/bin/python -m backend.team_server reset-admin-password \
  --data "$MV_DATA" --admin "$MV_ADMIN"
```

4. 서버를 다시 시작합니다. 관리자는 임시 비밀번호로 로그인한 뒤 새 비밀번호를 정합니다.

사용 중이고 비밀번호 로그인을 허용한 관리자만 재설정할 수 있습니다. 해당 관리자의 기존 세션이 모두 종료되고 기기 표시가 무효가 됩니다. 계정과 브라우저별 로그인 실패 횟수를 초기화하고 차단을 해제합니다. 다른 계정에는 영향이 없습니다.

권한 감사 기록 `account.password.local`에 시각, 실행한 운영체제 사용자 번호와 대상 계정 번호가 남습니다. 실패 횟수를 초기화하면 초기화한 범위 수와 로그인 아이디, 실행 위치(`local`)도 남습니다. 비밀번호와 기기 표시는 기록하지 않습니다.

### 구성원 계정

최초 관리자로 로그인하고 **계정 메뉴 → 관리 → 사용자 관리**에서 구성원 계정을 추가하십시오. 관리자가 정한 비밀번호는 임시 비밀번호이며, 구성원은 처음 로그인할 때 새 비밀번호를 정해야 다른 화면을 쓸 수 있습니다. 임시 비밀번호는 별도 보안 채널로 전달하십시오. 비밀번호 재설정과 사용 중지는 해당 사용자의 세션을 폐기합니다. 지금의 비밀번호 기준이 생기기 전에 만든 계정이 기준에 맞지 않는 비밀번호로 로그인하면, 서버가 그 계정을 임시 비밀번호 상태로 바꾸고 새 비밀번호를 정하게 합니다. 업그레이드 뒤 이런 구성원이 첫 로그인에서 비밀번호 변경 화면을 보는 것은 정상입니다. 세션의 유휴·최대 한도는 아래 절을 따릅니다. [인증 계약](rebuild/auth.md)

### 로그인 유지 시간

로그인은 화면을 쓰는 동안 연장되고, 쓰지 않으면 끝납니다. 기본값은 마지막 사용 뒤 8시간(유휴 한도), 로그인한 때부터 최대 12시간(최대 한도)입니다. 버튼을 누르거나 입력하는 등 화면을 쓰는 동안, 그리고 저장·판정처럼 서버의 내용을 바꾸는 요청이 있을 때 유휴 한도가 다시 시작됩니다. 화면이 스스로 하는 주기적 조회는 사용으로 치지 않습니다. 최대 한도는 연장되지 않으며, 끝나기 10분 전에 비밀번호를 다시 입력하면 같은 화면에서 새 로그인으로 이어 씁니다.

두 값은 서비스 환경 파일(`~/.config/modu-team/env`)에서 시간 단위로 정합니다. 바꾼 뒤 서비스를 다시 시작하면 새 로그인부터 적용됩니다. 0.25 ≤ 유휴 한도 ≤ 최대 한도 ≤ 168을 벗어나면 서버가 시작하지 않습니다. 2교대 현장에서는 최대 한도를 한 근무 시간보다 조금 길게 두십시오.

```bash
MODU_SESSION_IDLE_HOURS=8
MODU_SESSION_MAX_HOURS=12
```

### 사내 계정 로그인 (OpenID Connect)

회사의 신원 제공자(OpenID Connect를 지원하는 사내 계정 서버)로 로그인하게 하려면, 신원 제공자에 이 서버를 기밀 클라이언트(confidential client)로 등록하고 서비스 환경 파일에 아래 값을 넣은 뒤 서비스를 다시 시작하십시오. `MODU_OIDC_ISSUER`가 없으면 지금처럼 비밀번호 로그인만 있습니다.

- 신원 제공자에 등록할 리디렉션 주소: `<링크 주소>/api/session/sso/callback`. `--link-origin`으로 지정한 주소를 씁니다. 생략하면 첫 번째 `--origin` 주소를 씁니다.
- 허용할 흐름: 인증 코드(authorization code)와 PKCE(S256). 클라이언트 인증은 `client_secret_basic`입니다.
- 범위(scope): 기본 `openid profile email`

```ini
MODU_OIDC_ISSUER=https://<신원 제공자의 발급자 주소>
MODU_OIDC_CLIENT_ID=<등록한 클라이언트 아이디>
MODU_OIDC_CLIENT_SECRET_FILE=/absolute/path/to/oidc-client-secret
MODU_OIDC_NAME=사내 계정
MODU_OIDC_NEW_ACCOUNTS=link
# 선택: 신원 제공자 인증서가 사내 인증 기관에서 발급되었으면
MODU_OIDC_CA_FILE=/absolute/path/to/company-ca.pem
```

- `MODU_OIDC_ISSUER`는 신원 제공자의 검색 문서(`/.well-known/openid-configuration`)에 나오는 `issuer`와 글자 하나까지 같아야 하고 `https`여야 합니다.
- 클라이언트 암호는 환경 파일에 직접 쓰지 말고 서비스 계정만 읽을 수 있는 파일(`chmod 600`)에 두고 그 경로를 `MODU_OIDC_CLIENT_SECRET_FILE`에 지정하십시오.
- `MODU_OIDC_NAME`은 로그인 단추에 `사내 계정으로 로그인`처럼 나오는 이름입니다(40자 이내).
- `MODU_OIDC_NEW_ACCOUNTS=link`(기본)이면 구성원이 비밀번호로 로그인한 뒤 계정 메뉴에서 사내 계정을 연결해야 사내 계정으로 들어올 수 있습니다. `approve`이면 처음 온 사내 계정이 사용 중지된 팀원 계정(승인 대기)으로 만들어지고, 관리자가 사용자 관리에서 승인해야 들어올 수 있습니다. 어느 쪽이든 서버 관리자는 자동으로 생기지 않으며, 신원 제공자가 보낸 그룹·역할 정보는 쓰지 않습니다.
- `MODU_OIDC_USERNAME_CLAIM`(기본 `preferred_username`)은 승인 대기 계정의 로그인 아이디로 쓸 값입니다. 영문자, 숫자, `_ . @ -`의 3~80자가 아니면 `sso-`로 시작하는 고정 아이디를 씁니다. `email`로 지정하면 신원 제공자가 `email_verified: true`를 함께 보낸 주소만 아이디로 쓰고, 확인되지 않은 주소는 고정 아이디로 바꿉니다. 이 값은 아이디를 정할 뿐이며, 이름이나 메일 주소가 같다는 이유로 기존 계정에 연결하는 일은 없습니다(대소문자만 다른 아이디도 같은 아이디로 보고 신청을 받지 않습니다).
- 값이 잘못되면(예: `http` 주소, 클라이언트 아이디 없음) 서비스가 시작하지 않고 이유를 로그에 남깁니다. 신원 제공자에 연결하지 못하는 동안에도 비밀번호 로그인은 그대로 됩니다.

서버는 ID 토큰의 서명(신원 제공자가 공개한 키), 발급자, 대상(`aud`가 여럿이거나 `azp`가 있으면 `azp`도), 유효 시간, 일회용 값(nonce)을 모두 확인합니다. 서명 방식은 RS256·RS384·RS512, PS256·PS384·PS512, ES256·ES384·ES512만 받으며(RSA 키는 2048비트 이상), 공유 암호 방식(HS256 등)과 서명 없는 토큰은 거절합니다. 신원 제공자가 알린 PKCE 방식 목록에 S256이 없으면 로그인을 시작하지 않습니다. 서버 시계가 2분 넘게 틀리면 로그인이 거절되므로 시간 동기화(NTP)를 켜 두십시오. 기존 계정에 사내 계정을 연결할 때는 그 계정의 비밀번호를 다시 묻고, 연결은 시작한 로그인 상태에서만 끝납니다. 사용 방법은 [관리자 안내](manual/administrator.md#사내-계정-로그인)를 따르십시오.

## 2. HTTPS 및 브라우저 접속

팀 PC에서 해석되는 이름을 정하고 해당 이름이 SAN에 포함된 서버 인증서를 발급받으십시오. IP 주소로 접속할 경우 인증서의 SAN에 해당 IP도 넣으십시오. 클라이언트가 신뢰하는 사내 CA 또는 공인 CA 체인을 사용하고, 서버 개인 키는 서비스 계정만 읽게 하십시오. 사내 CA를 설치할 경우 IT 관리 절차에 따라 신뢰 루트와 지문을 배포하십시오. 인증서 만료 전에 교체하고 서비스를 재시작하십시오.

```bash
install -d -m 700 "$MV_DATA/tls"
deploy/run --host 0.0.0.0 --port 8443 --origin https://vision.factory:8443 \
  --cert "$MV_DATA/tls/server.crt" --key "$MV_DATA/tls/server.key"
```

아래 시험 예는 학습과 검사 판정을 모두 CPU에서 실행합니다. `MV_DEVICE=cpu`만 지정하면 검사 판정에서 GPU를 쓸 수 있으므로 `CUDA_VISIBLE_DEVICES=`와 `MV_INSPECTION_DEVICE=cpu`를 함께 지정합니다. 시험에서만 localhost SAN을 가진 자체 서명 인증서를 사용할 수 있습니다. 루프백으로 바인딩하고, `curl --cacert "$MV_DATA/tls/server.crt" https://localhost:8443/`처럼 시험 인증서를 지정하십시오. 운영 브라우저에서는 경고 없이 공식 주소로 접속하는지 확인하십시오.

```bash
# 설치 때 인증서를 만들었으면 다음 한 줄은 건너뜁니다.
deploy/self-signed-cert --name localhost --days 30
CUDA_VISIBLE_DEVICES= MV_INSPECTION_DEVICE=cpu MV_DEVICE=cpu \
  deploy/run --host 127.0.0.1 --port 8443 --origin https://localhost:8443 \
  --cert "$MV_DATA/tls/server.crt" --key "$MV_DATA/tls/server.key"
```

### 자체 서명 인증서 바로 만들기

인증서가 아직 없는 시범·시연 서버는 `deploy/self-signed-cert --name vision.example.internal --name 192.0.2.10`으로 `$MV_DATA/tls/server.crt`와 `server.key`(권한 600)를 만들 수 있습니다. 사용자가 입력하는 주소마다 `--name`을 적습니다. 인증서의 이름(SAN)에는 지정한 이름과 IP 주소, `localhost`, `127.0.0.1`이 들어가고 유효 기간은 기본 365일(`--days`)입니다. 상시 서비스를 등록할 때 `deploy/install-service --self-signed`를 쓰면 모든 `--origin`의 이름으로 같은 인증서를 만듭니다.

이 인증서는 서버 자신의 이름만 증명하며 다른 인증서에 서명할 수 없습니다(`CA:FALSE`, 서버 인증 전용). 이 인증서를 신뢰한 PC가 신뢰하는 것은 이 서버의 주소뿐입니다.

자체 서명 인증서는 어느 인증 기관도 보증하지 않으므로 브라우저가 "안전하지 않음" 경고를 보입니다. 경고를 없애려면 팀 PC마다 공개 인증서 `server.crt`를 신뢰하도록 설치해야 하고, 그 전에 출력된 SHA-256 지문을 별도 경로로 대조하십시오. Windows PC의 절차는 [Windows PC에서 접속하기](manual/windows-clients.md#3-인증서)에 있습니다. 운영 전에는 사내 인증 기관이나 공인 인증 기관에서 접속 주소가 들어간 인증서를 받아 같은 경로의 두 파일을 덮어쓰고(개인 키는 권한 600) `systemctl --user restart modu-team`으로 다시 시작하십시오.

만료 30일 전부터 관리 요약과 운영 알림이 만료일을 알립니다. 업그레이드는 만료일이 가까운 인증서를 새로 만들지 않습니다. 만료되기 전에 같은 이름으로 새로 만들려면 `deploy/self-signed-cert --renew`를 실행하고 서비스를 다시 시작합니다. 이 명령으로 만든 인증서만 바꾸며, 이전 인증서는 `server.crt.<시각>`으로 남기고 이전 개인 키는 삭제합니다. 새 인증서는 PC마다 다시 신뢰하게 해야 합니다.

### 이전 판의 자체 서명 인증서

이전 판의 `deploy/self-signed-cert`가 만든 인증서는 다른 사이트의 인증서에도 서명할 수 있었습니다. 이 인증서를 신뢰한 PC는 서버의 개인 키로 서명한 모든 사이트를 신뢰합니다. 업그레이드는 이 인증서를 같은 이름의 새 인증서로 바꿉니다. 업그레이드 사전 점검이 서비스를 멈추기 전에 `자체 서명 인증서 교체 예정`이라고 알립니다. 업그레이드가 끝나면 이전 인증서를 신뢰하던 모든 PC와 라인 PC에서 다음 두 가지를 진행하십시오.

1. 새 `server.crt`를 신뢰하도록 설치합니다. 라인 PC는 `certificate`에 적은 파일도 바꿉니다.
2. 이전 인증서를 제거합니다. 설치 출력에 Windows PC에서 실행할 제거 명령이 나옵니다. 출력을 놓쳤으면 `openssl x509 -in "$HOME/.local/share/modu-team/tls/server.crt.<시각>" -noout -fingerprint -sha1`로 이전 인증서의 지문을 확인하십시오.

직접 만들었거나 발급받은 인증서는 바꾸지 않습니다. 그 인증서가 다른 인증서에 서명할 수 있으면 설치가 경고합니다.

### 내부 시연 예시

사무실에서 접근하는 내부 시연에는 접근을 허용한 사내망에서 1년짜리 자체 서명 인증서를 사용할 수 있습니다. 아래 주소는 시연 서버 예시입니다. 인증서의 SHA-256 지문을 별도 경로로 대조한 후 공개 인증서 `server.crt`를 시연 PC에 설치하여 신뢰를 설정하십시오. 개인 키는 서버에 보관하십시오.

```bash
deploy/self-signed-cert --name vision.example.internal --name 192.0.2.10
deploy/run --host 0.0.0.0 --port 8443 --origin https://vision.example.internal:8443 \
  --origin https://192.0.2.10:8443 \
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

`X-Forwarded-For $remote_addr` 줄은 빼지 마십시오. 서버는 로그인 시도의 1분 한도를 이 주소로 세고 차단 기록에 남깁니다. 이 머리글이 없는 요청은 모두 한 주소로 세어 1분 한도를 모든 사용자가 함께 쓰게 되며, 관리 요약과 설치 점검(`deploy/check-installation`)에 `proxy_client_address` 경고가 하루 동안 나옵니다. 클라이언트가 보낸 `X-Forwarded-For`를 그대로 넘기거나 덧붙이지 말고 위 예처럼 프록시가 본 주소(`$remote_addr`)로 덮어쓰십시오. 그대로 넘기면 접속한 사람이 자기 주소를 마음대로 정할 수 있습니다. 서버는 루프백에서 온 머리글만 믿습니다.

실제 접속하는 주소와 포트를 `--origin`에 정확히 지정하십시오. 로그인은 HTTPS 세션 쿠키를 사용하며 쓰기에는 HTTPS Origin과 CSRF 토큰을 검사합니다. 운영 프록시에 프로세스 토큰을 주입하거나 Vite 개발 서버를 붙이지 마십시오. 방화벽에서 팀이 사용하는 TLS 포트를 허용하십시오.

### 사내 MES 웹훅 수신처

설치 관리자가 서비스 환경에 `MODU_WEBHOOK_ALLOWLIST=192.0.2.19/32`처럼 수신 호스트 하나를 지정하고 서비스를 재시작하십시오. 호스트명이나 CIDR을 쉼표로 구분할 수 있습니다. 기본값에서는 공인 목적지만 허용합니다. 서버 자체·루프백·링크 로컬·멀티캐스트 주소는 허용 목록에 넣어도 항상 거절합니다. 관리 → 통보 설정의 저장 화면은 이 구별을 그대로 보여 줍니다: 서버 자신이거나 금지 대역(허용 목록으로도 못 씀), 사내망 주소(허용 목록 등록 필요), 이름을 찾을 수 없음, 그리고 HTTPS·사용자 정보 형식 오류가 서로 다른 문장으로 나옵니다. 수신 인증서의 호스트명과 신뢰 체인도 확인하십시오.

업그레이드는 기존 주소 중 새 정책에 걸리는 프로젝트와 호스트를 표시합니다. 운영 서비스와 같은 환경에서 `.team-backend/bin/python -m backend.webhook_transport "$MV_DATA"`로 다시 점검할 수 있습니다. 설치 허용 목록을 고치면 기존 대기열을 이어서 전송합니다. [보안 검토 및 수신 서명 검증](rebuild/security-review.md)

## 3. 사용자 서비스 및 로그

2절에서 직접 실행한 서버는 먼저 `Ctrl+C`로 멈추십시오. 접속 주소와 인증서 경로를 실제 값으로 바꾸고 같은 계정과 `MV_DATA`로 등록합니다.

`deploy/install-service`가 이 절의 등록을 한 번에 합니다. 이 체크아웃과 `MV_DATA`의 실제 경로로 서비스 파일(`modu-team.service`, 예약 백업 `modu-team-backup.service`·`.timer`)을 `~/.config/systemd/user`에 쓰고, 서비스 환경 파일이 없으면 아래 값으로 만든 뒤(권한 600) 서비스와 예약 백업을 켭니다. 서비스가 실행되고 포트에 연결될 때까지 최대 2분을 기다리며, 서비스가 시작하지 못하면 서비스 기록의 마지막 다섯 줄을 보이고 오류로 끝납니다. 2분 안에 응답하지 않았다는 주의가 나오면 서비스 로그와 7절의 HTTPS 응답을 확인하십시오. 도구는 이어서 `deploy/teamctl check-boot`로 부팅 설정을 확인합니다. 재부팅한 뒤 자동으로 시작되지 않는 설정이면 그 사실을 출력하고 종료 코드 3으로 끝납니다. 등록과 시작은 이미 마친 상태입니다. 팀 PC에 공개할 때는 접속 주소를 함께 지정하십시오.

```bash
deploy/install-service --host 0.0.0.0 --port 8443 --origin https://vision.example.internal:8443 \
  --origin https://192.0.2.10:8443 --cert /absolute/path/to/server.crt --key /absolute/path/to/server.key
```

한글이나 공백이 있는 경로는 셸에서 따옴표로 묶으십시오. 재등록할 때 기존 환경 파일의 `MV_DATA`와 지정한 데이터 폴더가 다르면 등록을 중단합니다. 먼저 기존 서버의 데이터를 백업하고 사용할 데이터 폴더와 가중치 저장 위치, 인증서 경로를 대조하십시오. `MODU_INSPECTION_ROOTS`를 명시하면 서비스 환경 파일과 쓰기 허용 목록을 함께 갱신합니다. 지정하지 않으면 기존 값을 유지합니다. 고정 경로를 모두 해제하려면 빈 값으로 지정하십시오.

`--no-start`를 주면 파일만 쓰고 켜지 않습니다. 인증서가 없으면 멈추고 `--cert`·`--key` 또는 `--self-signed`(2절 [자체 서명 인증서](#자체-서명-인증서-바로-만들기))를 안내합니다. 아무것도 쓰기 전에 세 가지를 확인합니다. `--port`를 이 서버의 다른 프로그램이 쓰고 있으면 멈추고 빈 포트를 고르라고 안내합니다(`--port`와 `--origin`의 포트를 함께 바꿉니다). 이 계정에 다른 체크아웃의 서비스가 등록되어 있으면 서비스 이름(`modu-team`)이 같아 덮어쓰게 되므로 멈춥니다. 그 설치를 그만 쓰기로 했으면 그 체크아웃에서 `deploy/uninstall`을 실행하거나, 이 체크아웃으로 바꾼다는 뜻으로 `--replace`를 붙이십시오. `MV_DEVICE=cuda`이면 `nvidia-smi`가 알린 GPU의 UUID를 서비스 환경 파일에 적으며, GPU 목록을 받지 못하면 받은 내용을 보이고 멈춥니다. 이미 있는 환경 파일의 `CUDA_VISIBLE_DEVICES`가 비어 있거나 GPU 목록이 아닐 때도 멈추고 고칠 줄을 안내합니다. `deploy/run`도 시작하기 전에 `--port`가 비어 있는지 확인합니다.

`~/.config/modu-team/env`는 서비스 계정만 읽고 쓰도록 권한을 600으로 유지하십시오. 아래는 CPU 구성의 예입니다. 파일을 통째로 바꾸지 말고 필요한 값만 고치십시오. `$HOME` 같은 셸 변수 대신 실제 절대 경로를 적습니다.

```ini
MV_DATA=/absolute/path/to/team-data
MV_DEVICE=cpu
MV_TIMEZONE=Asia/Seoul
CUDA_VISIBLE_DEVICES=
PRETRAINED_WEIGHTS_CACHE_DIR=/absolute/path/to/team-data/state/getitune-weights
MODU_INSPECTION_COPY_RETENTION_DAYS=0
```

`MV_TIMEZONE`은 현장 시간대의 IANA 이름입니다. 서버는 시각을 UTC로 저장하고, 화면의 날짜와 시각, 날짜 경계, 결정 기록·검사 결과 CSV와 현장 검사 보고서의 시각을 이 시간대로 바꿔 표시합니다. 내보낸 파일의 열 제목(예: `검토 시각(Asia/Seoul)`)과 보고서 머리 표의 시각 표시 시간대 행에 시간대 이름을 적습니다. 검사 결과 CSV는 기존 `검토 시각` 열을 그대로 두고 마지막 열에 같은 시각을 시간대가 있는 제목으로 한 번 더 싣습니다. 비워 두면 서버 시계의 시간대를 씁니다. 임대·가상 서버의 시계는 대개 UTC이므로 비워 두면 한국 시각 09시에 날짜가 바뀝니다.

`deploy/install-service`는 터미널에서 실행하면 현장 시간대를 묻고 환경 파일에 적습니다. 대괄호 안의 값은 이 서버의 시간대이며, 서버 시계가 UTC이면 `Asia/Seoul`입니다. Enter를 누르면 그 값을 씁니다. 묻지 않게 하려면 `MV_TIMEZONE=Asia/Seoul deploy/install-service …`처럼 지정하십시오. 터미널 없이 실행하고 값도 지정하지 않으면 서버의 시간대를 쓰며, 서버 시계가 UTC이면 아무것도 쓰지 않고 멈춥니다. 현장에서 UTC를 쓰면 `MV_TIMEZONE=UTC`로 지정하십시오. 알 수 없는 이름은 받지 않습니다. 환경 파일에 이미 적힌 값은 바꾸지 않습니다. `MV_YES=1`을 지정하면 터미널에서도 묻지 않으며, 터미널 없이 실행한 것과 같은 규칙을 따릅니다. 서비스 환경 파일에 알 수 없는 이름이 적혀 있으면 서비스는 그 값을 쓰지 않고 서버 시계의 시간대로 시작합니다. 이름을 고친 뒤 서비스를 다시 시작하십시오. 이 상태에서 `deploy/install-service`를 실행하면 그 이름을 알리고 멈춥니다.

환경 파일의 값이 비어 있는 기존 설치는 `deploy/install-service`를 다시 실행하거나 터미널에서 업그레이드할 때 같은 질문에 답해 채웁니다. 업그레이드는 서비스를 멈추기 전에 묻습니다. 터미널 없이 업그레이드하면 멈추지 않고 값을 비워 둔 채 진행하며, 끝에 현장 시간대가 정해지지 않았다는 안내를 출력합니다.

**현장 시간대를 나중에 바꾸려면** 서비스 환경 파일의 `MV_TIMEZONE`을 고치고 서비스를 다시 시작하십시오. 이전 기록의 시각과 날짜별 집계도 새 시간대로 다시 나누므로, 바꾸기 전에 출력하거나 적어 둔 날짜별 합계와 다를 수 있습니다. 이미 내려받은 보고서와 파일은 바뀌지 않습니다. 예약 백업 시각도 새 시간대의 03시로 옮기려면 서비스를 멈추고 처음 등록할 때와 같은 옵션으로 `deploy/install-service`를 다시 실행하십시오.

컨테이너와 오프라인 묶음에는 서비스 환경 파일이 없습니다. Compose 파일과 같은 폴더의 `.env`에 `MV_TIMEZONE=Asia/Seoul`을 적으십시오. 값이 없으면 `docker compose` 명령이 이 설정의 이름을 알리고 끝납니다. `deploy/offline/start`를 직접 실행하면 `deploy/install-service`와 같은 규칙으로 묻거나 멈춥니다. 답은 저장하지 않으므로 상시 운영에서는 `MV_TIMEZONE`을 지정하십시오.

서버는 이미 해제한 메모리를 스레드마다 계속 차지하지 않도록 `MALLOC_ARENA_MAX=2`로 시작합니다. `deploy/run`이 이 값을 정하고 사용자 서비스, 오프라인 묶음, Compose가 모두 이 명령으로 서버를 시작하므로 설치 방식에 따른 차이가 없으며, 업데이트한 설치도 서비스를 다시 등록할 필요 없이 새 버전으로 시작할 때 적용됩니다. 학습처럼 끝나면 메모리를 모두 돌려주는 별도 작업에는 전달하지 않습니다. 서비스 환경 파일이나 Compose의 `.env`에 `MALLOC_ARENA_MAX`를 직접 지정하면 서버와 작업 모두 그 값을 씁니다.

등록 뒤에는 상태와 로그를 확인하십시오. 서버를 다시 시작할 때만 검사와 학습을 마치고 `deploy/teamctl restart`를 실행합니다.

```bash
deploy/teamctl status
deploy/teamctl check-boot
journalctl --user -u modu-team -n 100 --no-pager
```

한 데이터 디렉터리에 한 서비스 프로세스와 한 Uvicorn 워커를 사용하십시오. 사용자 서비스 관리자 상태는 `systemctl --user is-system-running`으로 확인하십시오. 서비스를 등록해도 linger가 꺼져 있으면 사용자 관리자는 일반적으로 첫 로그인 때 시작합니다. 로그인 전부터 검사하려면 시스템 관리자가 서비스 계정 이름으로 `sudo loginctl enable-linger <서비스계정>`을 실행해야 합니다. 서비스 계정에서 `loginctl show-user "$USER" -p Linger`로 설정을 확인하고, `Linger=yes`인지 확인하십시오. 예약 백업도 사용자 서비스 관리자가 동작하는 동안 실행됩니다.

### 접속 주소를 더하거나 바꾸기

서버는 `--origin`에 적은 주소에서 온 로그인과 변경 요청만 받습니다. 주소는 `--origin`을 되풀이하여 여러 개를 적으며, 첫 주소는 알림 메일의 링크, 사내 계정 로그인의 돌아오는 주소와 도우미에도 씁니다. 다른 주소를 쓰려면 `--link-origin`에 `--origin` 가운데 하나를 적습니다. 사내 DNS에 서버 이름이 없는 PC가 있으면 IP 주소를 쓰십시오. 다시 설치하지 않고 다음 순서로 바꿉니다.

1. 진행 중인 검사와 학습이 없을 때 서비스를 멈춥니다: `systemctl --user stop modu-team`
2. 계속 쓸 주소와 새 주소를 **모두** 적어 다시 등록합니다. 서비스가 새 설정으로 시작됩니다.

   ```bash
   deploy/install-service --host 0.0.0.0 --port 8443 --self-signed \
     --origin https://vision.example.internal:8443 --origin https://192.0.2.10:8443
   ```

3. `--self-signed`를 붙이면 `deploy/self-signed-cert`로 만든 인증서에 새 주소가 없을 때 모든 주소가 들어간 새 인증서로 바꿉니다. 이때 PC마다 새 인증서를 신뢰하도록 다시 설치하고 이전 인증서를 제거하십시오. 발급받은 인증서는 바꾸지 않습니다. 주소가 빠져 있으면 경고가 나오므로, 그 주소가 들어간 인증서를 발급받아 교체하십시오.

이전에 `--cert`와 `--key`를 지정했다면 다시 등록할 때도 함께 지정하십시오.

### 쓰기 제한

서비스를 시작한 뒤 `관리` → `요약`의 `저장 공간`에서 서비스 등록 당시의 쓰기 제한 시험 결과를 확인합니다. 설정을 바꿨다면 서비스를 다시 등록하고 재시작한 뒤 결과를 확인하십시오.

등록한 서비스는 데이터 폴더, `MODU_INSPECTION_ROOTS`로 지정한 검사 폴더, 데이터 폴더 밖에 둔 `PRETRAINED_WEIGHTS_CACHE_DIR`에만 쓸 수 있습니다. 나머지 경로는 이 체크아웃과 서비스 계정의 홈 폴더까지 읽기 전용입니다. 유닛의 `PrivateUsers=yes`, `ProtectSystem=strict`, `ProtectHome=read-only`, `ReadWritePaths`가 함께 있어야 성립하므로 한 줄도 빼지 마십시오. 사용자 서비스에서는 `PrivateUsers=yes`가 없으면 systemd 249가 나머지 설정을 알리지 않고 무시하고, `ProtectHome`이 없으면 `/home`이 쓰기 가능으로 남습니다.

| 확인한 시스템 | 서비스 시작 | 쓰기 제한 |
| --- | --- | --- |
| Ubuntu 22.04, systemd 249 (지원 시스템) | 시작됨 | 적용됨 |
| Ubuntu 24.04, systemd 255, 설치 직후의 기본값(`kernel.apparmor_restrict_unprivileged_userns=1`) | 시작됨 | **적용되지 않음** |
| Ubuntu 24.04, systemd 255, `kernel.apparmor_restrict_unprivileged_userns=0` | 시작됨 | 적용됨 |

Ubuntu 24.04의 기본값에서는 일반 계정이 사용자 네임스페이스를 쓸 수 없어 `PrivateUsers`, `ProtectSystem`, `ProtectHome`, `ReadWritePaths`, `PrivateTmp`, `ProtectKernelTunables`, `ProtectControlGroups`가 아무 효과 없이 무시됩니다. 이때 서비스는 서비스 계정이 쓸 수 있는 모든 폴더에 쓸 수 있습니다. `NoNewPrivileges`, `RestrictSUIDSGID`, `LockPersonality`, `RestrictRealtime`은 세 경우에 모두 적용됩니다. 유닛에 `ProtectKernelModules`처럼 권한(capability)을 내려놓는 설정을 더하면 이 기본값에서는 서비스가 상태 218로 끝나 시작되지 않으므로 줄을 더하지 마십시오. 쓰기 제한이 필요하면 시스템 관리자가 `kernel.apparmor_restrict_unprivileged_userns=0`을 `/etc/sysctl.d`에 적고 적용한 뒤 `deploy/install-service`를 다시 실행하고 서비스를 다시 시작하십시오. 이 값은 서버 전체의 모든 계정에 사용자 네임스페이스를 허용하므로 다른 계정이 함께 쓰는 서버에서는 관리자가 먼저 판단해야 합니다.

위 표는 GitHub Actions의 Ubuntu 가상 서버에 `deploy/install`과 `deploy/install-service`로 설치한 서비스를 실제로 시작하고, 실행 중인 서비스의 위치에서 데이터 폴더, 홈 폴더 아래의 다른 폴더, `/srv` 아래의 폴더에 파일을 써 보고 확인한 결과입니다. 배포 파일이 바뀔 때마다 `.github/workflows/installed-service.yml`이 다시 확인합니다. 이 가상 서버는 위 설정값을 바꾸지 않은 상태이지만 새로 설치한 Ubuntu와 같지는 않으며, 다른 시스템에서는 확인하지 않았습니다. 현장 서버의 상태는 등록할 때 나오는 아래 문장으로 확인하십시오. `deploy/install-service`가 등록할 때마다 같은 설정의 시험 서비스를 잠시 시작해 데이터 폴더 밖에 실제로 써 보고 결과를 알립니다.

- `쓰기 제한 확인`: 제한이 적용됩니다.
- `systemd가 쓰기 제한을 적용하지 않습니다`: 서비스는 동작하지만 데이터 폴더 밖에도 쓸 수 있습니다. Ubuntu 24.04의 기본값이 이 경우입니다. 위 표와 설명에 따라 조치하십시오.
- `제한 없이 등록했습니다`: 제한을 켜면 서비스가 시작되지 않는 서버입니다. 일반 계정의 사용자 네임스페이스를 막아 둔 서버에서 생깁니다. 검사가 멈추지 않도록 제한을 뺀 서비스를 등록합니다. 시스템 관리자와 원인을 해결한 뒤 `deploy/install-service`를 다시 실행하십시오.
- `확인하지 못했습니다`: 사용자 서비스 관리자에 연결되지 않은 터미널입니다. 서비스 계정으로 직접 로그인해 다시 실행하십시오.

이전 버전에서 등록한 서비스에는 이 제한이 없습니다. 업그레이드는 등록된 서비스 파일을 바꾸지 않으므로 업그레이드한 뒤 처음 등록할 때와 같은 인수로 `deploy/install-service`를 한 번 다시 실행하고 서비스를 다시 시작하십시오. 그 전에 관리 화면의 서버 폴더에서 판정별 복사에 쓰는 폴더를 확인하십시오. 화면에서 추가한 출력 폴더는 제한이 적용되면 읽기만 할 수 있으므로 `MODU_INSPECTION_ROOTS`에 함께 지정해야 복사가 이어집니다.

체크아웃, 데이터 폴더, 인증서, 검사 폴더는 `/tmp`와 `/var/tmp`에 둘 수 없습니다. 쓰기 제한이 적용된 서비스에는 별도의 빈 임시 폴더가 보이고(`PrivateTmp=yes`) 재부팅하면 내용이 지워질 수 있어 등록을 거절합니다.

### 서버당 설치 하나

서버 한 대에는 검사 서버 설치 하나를 운영하십시오. 여러 설치가 한 서버에서 GPU를 공유하는 구성은 지원하지 않습니다. 설치 점검과 서비스 시작 시 같은 서버에서 실행 중인 다른 설치를 감지하면 `another_installation` 경고가 나옵니다. 같은 네트워크 이름공간에서 현재 버전이 공개한 실행 상태만 확인할 수 있습니다.

설치(`deploy/install`)도 내려받기 전에 같은 확인을 합니다. 서비스 설정이나 이 설치 폴더의 `.team-backend/.installed-data`에 기록된 경로에서 계정이 보이지 않으면 설치를 멈춥니다. 먼저 데이터 디스크의 연결과 마운트 상태를 확인하십시오. 기존 자료를 쓰지 않고 그 경로에 새로 설치할 때만 `deploy/install --new-installation`을 실행하십시오. 같은 데이터 폴더를 쓰는 서버가 실행 중이면 설치를 멈추고, 다른 데이터 폴더의 설치가 실행 중이면 바꿀 것(데이터 폴더, 포트, 서비스 계정)을 보입니다. `deploy/install-service`는 포트가 이미 쓰이고 있거나 이 계정에 다른 체크아웃의 서비스가 있으면 아무것도 쓰지 않고 멈춥니다(3절).

경고가 나오면 기존 서비스를 임의로 중지하지 마십시오. 관리자에게 운영할 설치를 확인하고 다른 설치가 종료될 때까지 학습을 시작하지 마십시오. 격리 예행은 아래 설치 확인 절차에 따라 별도 데이터와 포트를 사용하십시오. 예행이 끝나면 예행 서버와 그 학습 작업만 종료하고 주 설치에서 학습을 시작하십시오.

새 데이터 경로를 사용하면 기존 셸의 `VISION_RESOURCE_LEASE_DB` 설정을 해제하십시오. 기본 장치 예약 DB는 `$MV_DATA/state/resource_leases.sqlite3`입니다.

서비스 로그는 journald의 회전 및 보존 정책을 따릅니다. `journalctl --disk-usage`로 사용량을 확인하고 보존 기간이 운영 요건에 맞는지 시스템 관리자와 확인하십시오. 계정·프로젝트 감사 기록 및 학습 워커 파일은 앱 데이터와 함께 보존합니다. 로그에 쿠키·비밀번호·인증 헤더·요청 본문을 추가하지 마십시오.

서비스는 진행 중인 HTTP 연결의 정리를 최대 5초 기다린 뒤 학습 취소를 요청하고 최대 60초 기다립니다. systemd는 이후 같은 cgroup에 남은 프로세스를 정리합니다. 백업 전 서비스가 멈췄으며 로그에 `Training and server processes exited.`가 있는지 확인하십시오. 재시작 후에는 프로젝트의 작업 기록과 모델을 확인하십시오. 이미 완료된 모델은 계속 사용할 수 있습니다. 개별 학습의 중지는 요청 접수와 종료 확인의 두 단계입니다. 준비 중에 요청했어도 작업자 종료와 장치 예약 해제가 모두 확인될 때까지 학습 화면은 중지 중으로 표시합니다.

## 4. 공유 GPU 관리

```bash
nvidia-smi --query-gpu=index,uuid,name,memory.used,memory.free --format=csv
nvidia-smi --query-compute-apps=gpu_uuid,pid,process_name,used_memory --format=csv
```

관리 → GPU 화면의 장치는 서버 장비의 물리 GPU이며 `nvidia-smi`의 순서와 같습니다. 서비스에 `CUDA_VISIBLE_DEVICES`가 비어 있거나 GPU가 없는 서비스(CPU 설치)는 물리 GPU를 모두 조회해도 서버 프로그램에는 한 장도 보이지 않으며 `logicalIndex`가 null입니다. 이 경우 화면은 "학습에 쓸 수 없음"과 안내 문장을 보여 줍니다. 학습은 `MV_DEVICE=cpu`인 설치에서는 CPU로 돌고, `MV_DEVICE=cuda`인 설치에서는 시작하지 않습니다. 장치를 열려면 서비스 환경 설정에서 `CUDA_VISIBLE_DEVICES`에 장치 UUID를 지정하고 서비스를 재시작하십시오.

CUDA 설치에서는 환경 파일의 `MV_DEVICE`를 `cuda`로 지정하고, CPU 예제에서 빈 값으로 둔 `CUDA_VISIBLE_DEVICES`에 현장에서 허용한 장치 UUID를 넣으십시오. 장치 할당 정책 및 작업 스케줄러가 있으면 해당 규정을 우선 적용하십시오. 서비스에서 볼 수 있는 GPU를 `CUDA_VISIBLE_DEVICES`로 제한할 경우 UUID를 사용하고, API의 `index`(물리 번호)와 `logicalIndex`(프로세스 내부 번호)를 함께 확인하십시오. `GET /api/v2/server/gpus`의 `heldBy`는 모두비전 작업 ID이며 `externalProcess`는 관측된 외부 컴퓨팅 프로세스입니다. 공유 서버에서 별도 스케줄러를 대체하는 예약은 아니므로, 관리자와 물리 GPU 사용 범위를 미리 합의하십시오.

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

현재 서버 폴더에는 Linux 절대 경로를 사용합니다. 네트워크 공유 폴더는 서버에 먼저 마운트한 뒤 마운트한 위치를 지정하십시오. Windows 드라이브 경로와 UNC 경로는 지원하지 않습니다.

등록과 허용 목록은 관리자가 본인 계정으로 로그인한 세션에서만 변경할 수 있습니다. 프로세스 API 키와 라인 키로는 변경할 수 없습니다. 경로를 추가하기 전에 목록이 바뀌면 요청을 거절합니다. 목록을 새로 읽고 변경 내용을 대조한 뒤 다시 진행하십시오.

서버가 읽을 수 있는 경로(등록할 수 있는 경로)는 두 가지로 정합니다. 관리자는 **관리 → 서버 폴더 → 등록할 수 있는 경로**에서 서버를 다시 시작하지 않고 경로를 추가하거나 해제할 수 있습니다. 바뀐 내용은 다음 요청부터 폴더 등록, 폴더 검사, 실시간 검사, 서버 폴더에서 가져오기에 함께 적용되고, 실행 중인 검사는 멈추지 않습니다. 경로를 추가할 때마다 본인 비밀번호를 다시 입력해야 합니다(틀린 입력은 로그인 잠금 횟수에 포함). 서버는 절대 경로, 서버에 있는 폴더, 서비스 계정의 읽기 권한을 확인하고, 심볼릭 링크는 실제 경로로 바꿔 저장한 뒤 사용할 때마다 경로를 링크 없이 다시 엽니다. 운영체제 폴더(`/etc`, `/usr` 등)나 그것을 포함하는 경로(`/`, `/var`), 여러 용도로 쓰는 최상위 폴더(`/home`, `/tmp`, `/mnt`, `/srv` 등) 자체, 제품의 데이터 폴더·설치 폴더·서비스 계정의 설정 폴더와 겹치는 경로, 이미 허용한 경로 안의 경로와 이미 허용한 경로를 포함해 범위를 넓히는 경로는 거절합니다. 해제는 그 경로 안에 등록 폴더가 있으면 거절하고, 등록 폴더와 대기 중이거나 실행 중인 폴더 검사·실시간 검사·이름표 가져오기의 프로젝트를 표시합니다. 해당 작업이 끝날 때까지 등록을 해제하거나 이름을 변경할 수 없습니다. 추가와 해제는 사용자와 시각, 경로와 함께 `inspection-folders.sqlite`의 감사 기록에 남습니다. 거절한 요청도 사용자 또는 인증 상태, 시각과 사유를 기록합니다. 도우미는 경로를 추가하거나 해제할 수 없습니다.

설치 설정으로 고정하려면 설치 시 `MODU_INSPECTION_ROOTS=/srv/vision/incoming:/srv/vision/sorted`처럼 허용할 기존 폴더의 절대경로를 콜론으로 구분해 지정하십시오. 이 경로는 화면에 `설치 설정`으로 보이며 화면에서 해제할 수 없습니다. 서비스 계정에 입력의 읽기 권한과 출력의 읽기·쓰기 권한을 부여하십시오. 사용자 서비스는 데이터 폴더 밖을 읽기 전용으로 엽니다(3절 [쓰기 제한](#쓰기-제한)). `deploy/install-service`를 실행할 때 지정한 허용 루트는 쓰기 허용 경로(`ReadWritePaths`)에 함께 기록됩니다. 화면에서 추가한 경로는 바로 읽을 수 있지만, 상시 서비스에서는 쓰기가 막혀 있으므로 화면에 `읽기만 가능`으로 보이고 입력 폴더로만 쓸 수 있습니다. 그 경로를 판정별 복사 폴더로도 쓰려면 `systemctl --user edit modu-team`에 `[Service]`와 `ReadWritePaths=/srv/vision/sorted`처럼 적고 서비스를 재시작하십시오(설치 후 추가한 출력 폴더도 같습니다). 출력은 입력 트리 밖에 두십시오. 환경 변수 설정을 적용하려면 서비스를 재시작합니다. 관리자는 **계정 메뉴 → 관리 → 서버 폴더**에서 등록할 수 있습니다. 요청 형식은 [서버 폴더 API](rebuild/api-v2.md#서버-폴더-등록)를 참고하십시오.

기존 설치의 `MODU_INSPECTION_FOLDERS`에서 아래 형식의 UTF-8 파일을 처음 사용할 때 이름을 유지하여 이관합니다. 그 뒤 변경은 **관리 → 서버 폴더** 또는 관리자 API에서 합니다. 이관한 판정별 복사 폴더는 관리자가 **관리 → 서버 폴더**의 **복사 폴더 확인**으로 한 번 확인해야 사본을 넣습니다. 확인하기 전에 공유 폴더가 연결되어 있는지 보십시오. 이관한 등록도 현재 허용 목록 안에서만 사용할 수 있습니다. 목록이 비어 있으면 어떤 등록 폴더도 열 수 없습니다. 기존 등록의 상위 폴더를 추가해 범위를 넓힐 수 없습니다. 고정 경로가 데이터 폴더나 운영체제 보호 위치와 겹치면 서버 시작을 중단합니다. 화면에서 추가한 경로의 하위 폴더만 고정하면 더 넓은 경로는 승인 대기로 바뀝니다. 이관한 등록과 감사 기록은 프로젝트 상위 데이터 폴더의 `inspection-folders.sqlite`에 저장되므로 백업에 포함하십시오.

```json
{"input":{"라인 1":"/srv/vision/incoming/line1"},"output":{"검사 보관":"/srv/vision/sorted"}}
```

검사 화면에서 한 번 검사하거나 등록 폴더를 감시할 수 있습니다. 장비가 파일을 완성한 뒤 원자적으로 이름을 바꾸는 게시 방식을 우선 검증하십시오. 라인 통합은 프로젝트별 추론 키와 서명 웹훅을 사용합니다. 검사 스냅샷과 결과는 프로젝트의 `v2/inspections/<id>/`에 저장됩니다. 운영자가 복사한 결과는 프로젝트 삭제 후에도 남습니다. **관리 → 저장 공간 → 출력 사본 보관 기한**에서 일수를 저장하거나 `MODU_INSPECTION_COPY_RETENTION_DAYS`를 양의 정수로 지정하면, 그 설정을 적용한 뒤 서버가 저장하면서 기록한 감시 및 검사 출력 사본을 지정 일수 후 삭제합니다. 그 전에 기록한 사본은 화면에서 관리자가 사본 수를 확인하고 포함한 때에만 삭제합니다. 환경 변수로 지정한 일수는 그 값으로 처음 시작한 시각부터 적용하며, 이 시각은 데이터 폴더의 `server-settings`에 남습니다. 화면에서 저장한 값이 우선하며 다시 시작하지 않아도 적용됩니다. 설정이나 적용 시각을 읽을 수 없으면 아무 사본도 지우지 않습니다. 기본값 `0`은 자동 삭제를 끕니다. 서비스가 시작할 때와 한 시간마다 등록된 출력 폴더를 점검합니다. 기록은 데이터 폴더의 `inspection-copies.sqlite`에 있습니다. 파일의 위치, 크기, 수정 시각, 파일 번호와 내용 해시가 기록과 모두 같고 서비스 계정의 파일일 때만 지웁니다. 한 번의 점검이 출력 폴더에 기록된 사본의 절반을 넘고 20장 이상인 사본을 지우게 되거나, 마지막 점검 뒤로 서버 시각이 보관 기한만큼 지나 절반을 넘게 지우게 되면 하나도 지우지 않고 관리자가 화면에서 장수와 서버 날짜를 확인할 때까지 기다립니다. 기록이 없는 사본(이전 버전이 만든 사본, 서버가 저장하거나 옮기는 도중에 멈춰 기록하지 못한 사본 포함), 원본·판정 기록, 사람이 옮기거나 바꾼 사본, 등록한 입력 폴더 안의 파일과 등록을 해제한 출력은 지우지 않으므로 관리자가 관리하십시오. 출력 폴더별 결과는 **관리 → 저장 공간 → 검사 사본 정리**에 표시됩니다. 입력 폴더와 출력 폴더는 다른 등록과도 서로 포함할 수 없습니다.

외부 도우미 연결이 승인된 경우에만 관리자 설정에서 회사 API 키를 저장하거나 `MODU_ASSISTANT_OPENAI_API_KEY`를 서비스 환경에 공급하십시오. 키와 실행 이력이 있는 백업을 비공개로 관리하십시오. 비용 상한과 파일명 전송 설정을 확인하며 요청에 기밀을 입력하지 마십시오. [도우미 서버 운영](rebuild/assistant-server.md)

인터넷이 없는 현장에서는 관리자 설정의 `사내 설치 모델`에 사내 모델 서버의 OpenAI 호환 주소를 지정합니다. 서버는 그 주소의 모든 IP 주소가 허용 네트워크 안에 있을 때만 연결합니다. 기본 허용 네트워크는 사설 주소와 루프백입니다. 좁히거나 넓히려면 `MODU_ASSISTANT_LOCAL_NETWORKS=10.20.0.0/16,192.168.5.0/24`처럼 쉼표로 구분한 CIDR을 서비스 환경에 지정하고 서비스를 재시작하십시오. 이 값을 지정하면 기본 목록을 대신합니다. 값이 올바르지 않으면 어떤 주소에도 연결하지 않습니다. [사내 설치 모델 연결](rebuild/assistant-server.md#사내-설치-모델-openai-호환-주소)

### 검사 기본값과 판정 근거

새 분류에서 서버 엔진과 허용된 가중치가 준비됐고 실제 학습에 모든 이름표의 사진이 있으면 빠른 분류를 사용합니다. 학습 사진이 5,195장보다 많고 분류 경량형의 사전 학습 파일이 있으면 분류 경량형을 사용합니다. 빠른 분류를 쓸 수 없을 때는 사전 학습 파일이 있는 모델을 분류 경량형, 분류 정밀형의 순서로 사용합니다. 합격 기준은 빠른 분류만 정하며 불량 종류의 수와는 관계없습니다. 다른 두 모델에는 합격 기준이 없습니다. 이상 영역은 PatchCore가 기본이며, 선택하는 백본·입력 방식·특징 예산은 장치와 사진에 따라 달라집니다. 모델 기록에서 실제 설정을 확인하십시오.

지정 모델의 저장 평가에서 비교 불량 30장 이상과 미검 0장이 기본 요건입니다. 운영 모델 지정 담당자는 사유를 남겨 프로젝트 최솟값을 30장 이상의 범위에서 바꿀 수 있습니다. 30장보다 적게 정하거나 기준에 미달한 모델을 예외로 허용할 수는 없습니다. 이전 운영 모델을 지목한 라인 요청은 판정 없이 409를 반환합니다. `operating` 경로는 현재 모델을 사용합니다. 판독 중의 모델 변경은 불합격을 유지하고 합격 후보를 재검으로 보냅니다.

이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다. 프로젝트 설정의 기본 놓친 불량 비율 목표는 5%입니다. 현장 확인은 지정 모델 하나와 고정 판정 기준 하나를 단위로 세며, 막은 불량은 앞선 확인을 마친 뒤 순서대로 더하고 놓친 불량은 즉시 반영합니다. 불합격 후보의 기본 5%(또는 `두 사람 확인` 비율 중 큰 값)를 무작위 표본으로 확인하고, 확인 기한(기본 24시간, `fieldPendingHours` 1~168시간)을 넘기거나 놓친 불량이 확인되면 홈 알림과 웹훅에 기록합니다. 목표를 강화하면 진행 중인 검사의 남은 사진에도 즉시 적용합니다. 양품만으로 학습하는 이상 영역의 기본 확인 비율은 10%(다음 학습부터 적용)입니다. 독립 실행용으로 새로 내보낸 모델 패키지는 서버 원장을 조회할 수 없어 합격 후보를 항상 재검으로 보냅니다. 원장 집계와 판정 대조·복구에는 `python scripts/rebuild/recompute_field_evidence.py <프로젝트/v2>`(`--repair`)를 사용하십시오. 현장에서는 제품·LOT 조건에 맞는 별도 판정 근거를 확보하십시오. [자동 합격과 사람 확인](manual/auto-pass.md) · [현장 확인 기준](rebuild/field-evidence.md) · [측정값](rebuild/quality-defaults.md)

## 6. 백업·복구·업그레이드

`MV_DATA`의 `projects`에 원본, 주석, 검사, 모델이 있으며 `accounts`에 계정·세션, `state`에 작업 원장과 장치 상태가 있습니다. `thumbs`, `splits`, `flows`, `assistant` 등도 함께 보존하십시오. 아카이브에는 계정 정보, 사진과 비공개 가중치가 있으므로 권한을 제한하고 암호화된 보관 위치를 사용하십시오. 데이터 폴더를 직접 복사한 파일이나 이전 버전의 백업에는 TLS 개인 키와 도우미 키가 들어 있을 수 있습니다. 현재 `deploy/backup`으로 만드는 아카이브에는 제품이 만드는 자료로 정해 둔 항목(`backend/team_contents.py`)만 넣습니다. 그 밖의 파일은 건너뛰고 끝에 수와 이름을 출력하며 백업 기록에 수를 남깁니다. TLS 개인 키를 비롯한 개인 키 파일(PEM, DER), 저장한 도우미 키, 판정 통보 주소와 서명 암호, `secrets` 폴더, 서비스 환경 파일, 그 파일에 지정한 메일 암호와 사내 계정 클라이언트 암호 파일은 아카이브에 넣지 않습니다. 서비스 환경 파일을 찾거나 해석할 수 없어 비밀 파일의 위치를 알 수 없으면 백업을 만들지 않고 실패로 끝냅니다. 다른 위치의 환경 파일은 `MODU_SERVICE_ENV`로 지정하고, 환경 파일을 쓰지 않는 설치에서만 `MODU_SERVICE_ENV=/dev/null`을 지정하십시오. 아카이브에는 로그인 세션과 진행 중이던 사내 계정 로그인 기록이 들어 있으며 복원할 때 지웁니다. 체크아웃의 실행 환경(`.team-*`)과 `web/dist`는 들어 있지 않으므로 복원할 서버에 같은 선택 구성으로 다시 설치합니다. 복원은 끝에 다시 준비할 항목을 출력합니다. 이 항목과 데이터 외부의 검사 입력·출력, 유닛, 환경 파일은 별도 백업 대상입니다.

설치 때 지정한 `MV_DATA`를 내보내고 진행 중인 검사와 학습을 마치십시오.

```bash
systemctl --user stop modu-team
systemctl --user show modu-team -p ActiveState -p Result
archive="$HOME/modu-team-$(date +%Y%m%d-%H%M%S).tar.gz"
deploy/backup "$archive"
systemctl --user start modu-team
```

서버와 백업은 같은 데이터 디렉터리의 잠금을 사용합니다. 멈춘 서버는 종료를 마친 뒤에 잠금을 놓으므로, 서버를 멈춘 직후에 시작한 백업은 "팀 서버가 종료되는 중이면 끝날 때까지 기다립니다"를 출력하고 최대 30초(`MV_BACKUP_LOCK_WAIT`, 0~600초) 기다립니다. 그 안에 잠금이 풀리지 않으면(서버가 실행 중이거나 다른 백업·복원이 실행 중이면) 기본 백업은 오류로 종료합니다. 이때는 `deploy/teamctl status`로 서비스가 완전히 멈춘 것을 확인한 뒤 다시 실행하십시오. 정지와 재시작을 맡기려면 `MV_TEAM_UNIT`에 그 데이터와 연결된 사용자 유닛을 지정하고 `deploy/backup --stop-service "$archive"`를 실행하십시오. 기본 유닛은 `modu-team.service`입니다. 압축이 끝날 때까지 서비스가 중지되며, 원래 실행 중이던 서비스는 백업이 실패하거나 `Ctrl+C`와 종료 신호로 중단되어도 다시 시작합니다. 백업 명령이 강제 종료(`SIGKILL`, 메모리 부족)되거나 서버 전원이 꺼지면 다시 시작하지 않으므로 `deploy/teamctl status`로 확인하고 멈춰 있으면 `deploy/teamctl start`로 시작하십시오. 이 정지 구간 동안 설치 데이터 및 SQLite를 함께 읽습니다. 중지 시 취소된 작업은 마지막으로 저장된 상태까지만 포함됩니다. 아카이브를 모두 쓴 뒤에 최종 파일 이름으로 게시하고 `$MV_DATA/backups/last-success.json`에 완료 시각을 기록합니다. 관리자 화면의 저장 공간에 그 시각과 서비스 계정의 백업 타이머 상태를 표시합니다. 다른 애플리케이션, 구형 서버, 수동 스크립트에서 같은 데이터에 쓰는 작업도 사전에 끝내십시오. 직접 실행한 백업이 강제로 종료되면(SIGKILL) 서비스가 중지된 채 남을 수 있습니다. 이때는 `deploy/teamctl start`로 시작하십시오. 이 정지 구간 동안 설치 데이터 및 SQLite를 함께 읽습니다. 중지 시 취소된 작업은 마지막으로 저장된 상태까지만 포함됩니다. 아카이브를 모두 쓴 뒤에 최종 파일 이름으로 게시하고 `$MV_DATA/backups/last-success.json`에 완료 시각을 기록합니다. 관리자 화면의 저장 공간에 그 시각과 서비스 계정의 백업 타이머 상태를 표시합니다. 다른 애플리케이션, 구형 서버, 수동 스크립트에서 같은 데이터에 쓰는 작업도 사전에 끝내십시오.

데이터 폴더를 복사하거나 다시 놓을 때는 먼저 `systemctl --user stop modu-team-backup.timer`로 예약을 멈추십시오. `systemctl --user status modu-team-backup.service`에서 예약 백업이 끝나 비활성 상태인지 확인하고, 직접 시작한 백업도 실행한 터미널에서 끝났는지 확인한 뒤 `deploy/teamctl stop`으로 서비스를 중지하십시오. 중지 명령이 성공한 뒤에만 첫 파일을 복사하십시오. 마지막 파일까지 원본과 대조한 다음 `deploy/teamctl start`로 서비스를 시작하고 `systemctl --user start modu-team-backup.timer`로 예약을 다시 켜십시오.

백업 때문에 `deploy/teamctl stop`이 거절되면 다음 안내를 따르십시오.

> 백업이 진행 중입니다. 예약 백업이거나 deploy/backup --stop-service로 직접 시작한 백업일 수 있습니다. 백업이 끝나면 서비스가 다시 시작됩니다. 예약 백업은 systemctl --user status modu-team-backup.service로, 직접 시작한 백업은 실행한 터미널에서 종료 여부를 확인하십시오. 백업이 끝날 때까지 기다린 뒤 deploy/teamctl stop을 다시 실행하십시오.

기록된 데이터 위치와 현재 위치가 다르면 백업이 중단됩니다. 복사한 폴더를 새 위치에서 사용할 때만 원본을 따로 보관하고 서비스를 중지한 상태에서 `MV_DATA`에 새 데이터 폴더를 지정하십시오. 설치 폴더에서 `.team-backend/bin/python -m backend.team_restore migrate "$MV_DATA"`를 실행한 뒤 다시 백업하십시오. 화면에서 허용한 서버 경로는 이때 `승인 대기`가 되며, 관리자가 **관리 → 서버 폴더**에서 비밀번호로 다시 승인해야 합니다. 백업 파일을 직접 풀어 쓴 데이터도 같습니다. 원래 폴더를 백업하려면 `MV_DATA`를 원래 위치로 바로잡으십시오.

### 예약 백업

시범 운영에는 활성화된 백업 타이머가 필요합니다. `deploy/teamctl check-boot`는 백업 타이머가 활성화되지 않았으면 `backup_schedule_disabled` 실패와 종료 코드 1을 반환합니다. 프로젝트 운영 현황에는 예약이 활성화될 때까지 경고가 표시되며 검사는 계속할 수 있습니다.

`deploy/install-service`가 타이머를 실제 설치 경로에 맞춰 등록하고 켭니다. `deploy/`의 원본 유닛 파일은 직접 복사하지 마십시오. 기본 예약은 현장 시간대(`MV_TIMEZONE`) 기준 매일 03시에 서비스를 중지해 백업하고 다시 시작합니다. 현장 시간대를 정하지 않은 채 업그레이드했거나 이 서버의 시간대 자료(tzdata)에 그 시간대가 없으면 서버 시계의 03시에 실행합니다. 설치와 업그레이드는 끝에 systemd가 알려 준 다음 실행 시각을 출력하고, 타이머가 꺼져 있거나 읽히지 않으면 경고합니다. 일광 절약 시간제로 03시가 없는 날(예: `Europe/Helsinki`의 봄철 전환일)에는 그날 백업을 건너뜁니다. 서버가 꺼져 있었던 시간의 백업은 건너뜁니다. 성공한 예약 백업은 `$MV_DATA/backups/scheduled`에서 성공한 순서로 최근 7개만 보존합니다. 순서는 파일 이름이 아니라 성공 기록을 따르므로 서버 시각이 바뀌어도 마지막에 성공한 백업은 지우지 않습니다. 관리자가 **관리 → 저장 공간 → 보관 개수**에서 개수를 바꿀 수 있습니다. 환경 파일의 `MV_BACKUP_KEEP`로도 지정할 수 있으며 화면에서 저장한 값이 우선합니다. 같은 화면의 **지금 백업**은 이 타이머가 시작하는 서비스를 바로 시작합니다. 제품에는 다른 예약 기능이 없습니다. `deploy/upgrade`가 만든 업그레이드 전 백업은 예약 백업이 성공할 때마다 최신 3개를 남깁니다. 두 개수 모두 성공 기록이 있고 기록한 크기로 열리는 백업만 셉니다. 완성되지 않았거나 손상된 파일은 세지 않으며, 공간이 부족해 먼저 지울 때도 같습니다. 지우기 전에는 남길 백업 하나를 끝까지 읽어 확인하고, 온전한 백업이 없으면 하나도 지우지 않습니다. 성공 기록이 없는 파일은 지우지 않고 **관리 → 저장 공간**에 이름과 크기를 표시합니다. 끝까지 읽을 수 없던 파일의 이름은 같은 폴더의 `damaged.json`에 남깁니다. 성공 기록은 `$MV_DATA/backups/scheduled/successes.json`에 이어서 남깁니다. 수동 백업은 지우지 않습니다. 데이터와 같은 디스크에 둔 백업은 그 디스크가 고장 나면 데이터와 함께 사라지므로 다른 디스크나 서버에도 사본을 보관하십시오.

```bash
systemctl --user enable --now modu-team-backup.timer
deploy/teamctl check-boot
systemctl --user list-timers modu-team-backup.timer
journalctl --user -u modu-team-backup.service -n 30 --no-pager
```

타이머가 없으면 서비스를 멈추고 처음 등록할 때와 같은 옵션으로 `deploy/install-service`를 다시 실행하십시오. **관리 → 저장 공간**이 이 서버의 값을 넣은 명령을 보여 줍니다. 예약 시각은 `systemctl --user edit modu-team-backup.timer`로 바꿉니다. `[Timer]` 아래에 빈 `OnCalendar=`를 먼저 적고 다음 줄에 새 시각을 적으십시오. 시각 뒤에 시간대 이름을 붙이십시오(예: `OnCalendar=*-*-* 04:30:00 Asia/Seoul`). 붙이지 않으면 서버 시계를 따릅니다.

백업을 시작하기 전에 보관 개수와 여유 공간을 확인합니다. 보관 개수를 읽을 수 없거나, 직전 백업의 크기만큼 쓴 뒤 서버에 필요한 최소 여유 공간이 남지 않으면 서비스를 멈추지 않고 실패로 기록합니다. 첫 백업은 데이터 폴더의 크기로 계산합니다. 백업 폴더가 데이터와 다른 볼륨에 있으면 그 볼륨에는 백업이 들어갈 공간만 있으면 됩니다. 백업하는 동안 최소 여유 공간까지 줄어들면 백업을 중단하고 만들던 파일을 지웁니다. 실패 사유는 `$MV_DATA/backups/last-scheduled-failure`와 저장 공간 화면에 남습니다.

### 운영 현황 알림

실시간 검사에서 같은 내용의 사진이 3장 연속 들어오면 `type`이 `frozen_camera`인 운영 알림을 한 번 보냅니다. `inputId`는 실시간 검사 번호이고 `consecutive`는 알림을 발생시킨 연속 장수 3입니다. 파일 이름과 사진은 보내지 않습니다. 같은 내용으로 건너뛴 파일은 결정 기록에 `건너뜀`과 `duplicate_content`로 남으며 판정 통보를 보내지 않습니다.

운영 알림은 회차당 최대 10회 전송합니다. 회차가 실패하면 한 시간 뒤 같은 전송 번호와 정제된 본문으로 다시 접수하며 첫 실패 후 7일 동안 반복합니다. 첫 실패 시각을 기록하지 않았던 기존 알림은 보존된 실패 시각부터 계산합니다. 기한이 끝난 알림은 실패 목록에 남고 서버 관리자는 수동으로 재전송할 수 있습니다. 수신기는 프로젝트와 `X-Modu-Delivery-Id`의 조합으로 중복을 제거해야 합니다.

**관리 → 통보 설정**에서 프로젝트를 고르고 **통보 주소 (웹훅)**에 HTTPS 수신 주소를 설정한 뒤 시험 전송을 실행하십시오. 필요한 사내 수신 주소는 설치 관리자가 서비스 환경 파일의 `MODU_WEBHOOK_ALLOWLIST`에 등록하십시오. 수신기는 서명을 확인하고 처리할 수 있을 때 HTTP 2xx로 응답합니다. 결정·수정 통보는 `decisionId`마다 `noticeRevision`이 가장 큰 것만 따르고 그보다 작은 것은 무시해야 합니다. 서비스는 같은 이상 상태가 이어지는 동안 알림을 한 번 접수합니다. 실패한 전송은 같은 전송 번호로 지연을 늘리며 최대 10회 시도합니다. **운영 현황**에서 검사 입력과 저장 공간 경고를 확인하고 통보 화면에서 전송 시도 결과를 확인하십시오. 10회 모두 실패한 운영 알림은 관리자가 운영 현황에서 같은 전송 번호로 다시 요청할 수 있습니다. [관리자 안내](manual/administrator.md#5-결정-기록과-웹훅)

`deploy/install-service`는 새 서비스 환경 파일에 `MODU_BACKUP_MAX_AGE_SECONDS=93600`을 적습니다. 하루 한 번 백업에 두 시간의 여유를 둔 값이며, 첫 백업 전에는 설치한 때부터 셉니다. 값이 `93600`이면 설치된 예약의 가장 긴 간격에 두 시간을 더해 적용하므로 예약 주기를 바꿔도 이 값을 바꾸지 않아도 됩니다. 다른 값은 그대로 적용합니다. 값이 없으면 예약 간격의 두 배에 두 시간을 더한 시간을 적용합니다(예약을 읽을 수 없으면 50시간). `0`이면 완료 기한을 검사하지 않습니다. 기존 환경 파일은 바꾸지 않습니다. 알림이 꺼진 설치를 업그레이드하면 `deploy/upgrade`가 끝에 그 사실과 켜는 방법을 출력합니다. 예약 백업 실패, 기한 초과, 데이터 디스크 여유 공간 부족과 실시간 검사·라인 입력 정지를 설정한 프로젝트 수신 주소로 전송합니다. 서비스를 재시작하여 설정을 적용하십시오.

### 메일 알림 중계 서버

운영 알림을 메일로도 보내려면 사내 메일 중계 서버(SMTP)를 서비스 환경 파일에 지정하고 서비스를 다시 시작하십시오. 받을 주소는 프로젝트마다 **관리 → 통보 설정 → 메일 알림**에서 정합니다. 중계 서버를 지정하지 않으면 메일 알림을 켤 수 없습니다.

```ini
MODU_SMTP_HOST=<중계 서버 이름>
MODU_SMTP_PORT=587
MODU_SMTP_SECURITY=starttls
MODU_SMTP_FROM=<보내는 주소>
# 선택: 중계 서버가 인증을 요구하면
MODU_SMTP_USERNAME=<중계 서버 계정>
MODU_SMTP_PASSWORD_FILE=/absolute/path/to/smtp-password
# 선택: 중계 서버 인증서가 사내 인증 기관에서 발급되었으면
MODU_SMTP_CA_FILE=/absolute/path/to/company-ca.pem
```

- `MODU_SMTP_SECURITY`는 `starttls`(기본, 포트 587), `tls`(포트 465), `none`(포트 25) 중 하나입니다. 암호화 연결에서는 인증서와 호스트 이름을 항상 확인합니다. `none`은 공장 내부망의 전용 중계 서버에서만 쓰십시오. `none`에서는 계정 인증을 쓸 수 없습니다.
- 암호는 서비스 계정만 읽을 수 있는 파일(`chmod 600`)에 두십시오. 서버는 보낼 때만 이 파일을 읽고, 화면·API·로그에 암호를 남기지 않습니다.
- 값이 잘못되면 서비스는 그대로 시작하고, 메일 알림 카드에 `서비스 환경의 메일 설정을 확인해야 합니다.`와 이유가 나옵니다.
- 전송은 별도 프로세스에서 20초 안에 끝나야 하며, 실패하면 웹훅과 같은 규칙으로 다시 보냅니다(최대 10회, 이후 7일 동안 1시간마다, 관리자의 수동 재전송). 메일 대기열은 웹훅 대기열과 따로 있어 한쪽이 막혀도 다른 쪽은 계속 갑니다.
- 메일 본문의 화면 주소는 `--link-origin`으로 지정한 주소를 씁니다. 생략하면 첫 번째 `--origin` 주소를 씁니다. 메일에는 `Auto-Submitted: auto-generated`와 `X-Modu-Delivery-Id` 머리글이 붙습니다. 자동 회신 규칙이 이 메일에 답하지 않게 하십시오.

### 복구

복원할 서버에 같은 버전의 코드와 Python 실행 환경을 준비하십시오. 전용 서비스를 중지한 뒤 백업 파일을 옮기고, 서비스 계정으로 **아직 존재하지 않는 새 데이터 폴더**나 **비어 있는 마운트 폴더**를 지정합니다. 서비스 설정이나 설치 기록에 있는 경로라면 디스크와 경로를 확인하고 그곳에 새로 복원할 때만 `deploy/restore --new-installation`을 사용하십시오. 스크립트는 검증 실패 시 생성한 폴더를 정리합니다. 이전 설치와 백업 파일은 별도로 보관하십시오.

복원하기 전에 서버의 시각을 맞추십시오. 복원 뒤의 통보는 이 시각을 기준으로 번호를 정하므로, 시각이 크게 늦으면 수신 서버가 복원한 서버의 불합격을 이전 통보로 보고 따르지 않을 수 있습니다. 서버의 시각이 백업을 만든 시각보다 이르면 복원은 아무것도 바꾸지 않고 두 시각을 표시한 뒤 멈춥니다. 백업을 만든 시각이 잘못 기록된 것을 확인했을 때만 `deploy/restore --ack-earlier-clock "$archive"`로 계속하십시오.

백업 파일 경로를 `archive`에, 백업할 때 출력한 SHA-256을 `expected_sha256`에 지정하십시오. 아래 예시 경로는 아직 없는 복원 경로로 바꿉니다.

```bash
MV_DATA=/srv/new-disk/team deploy/restore "$archive" "$expected_sha256"
```

`expected_sha256`에는 백업할 때 `deploy/backup`이 출력한 값을 넣습니다. **관리 → 저장 공간**의 `마지막 백업의 SHA-256`에서도 확인할 수 있습니다. 이 값을 지정하면 다른 파일이나 바뀐 파일은 복원하지 않습니다. 생략할 수 있지만, 백업 파일을 고칠 수 있는 사람은 파일 안의 비교 기준도 고칠 수 있으므로 백업 파일과 다른 곳에 적어 둔 값을 지정하십시오. 백업에는 만든 제품의 버전과 커밋이 들어 있으며, 그보다 이전 버전에서는 두 버전을 알리고 복원하지 않습니다.

복원이 끝나면 검증 요약이 출력됩니다. 각 줄의 뜻은 다음과 같습니다.

- `<프로젝트 ID> 일치 · 사진 N · 이름표 M · 모델 K · 판정 P · 모델 해시 H개`: 프로젝트별 수량과 모델 파일 SHA-256이 백업 시점과 일치합니다.
- `작업 중단 처리 · <작업 번호>`: 백업에 진행 중으로 기록된 감시, 검사, 학습 작업을 중단 처리했습니다.
- `장치 예약 해제 · N건`: 복원본의 GPU 장치 예약을 모두 해제했습니다.
- `재확인 필요 · <폴더 이름> · <경로>`는 복원한 등록 정보입니다. 복원 중에는 해당 폴더를 열지 않으므로 실제 위치와 대조하십시오.
- `승인 대기`로 표시된 복원 경로는 사용할 수 없습니다. 대상 서버의 마운트 위치와 설치 설정을 확인한 뒤 관리자가 **관리 → 서버 폴더**에서 해당 경로의 **다시 승인**을 누르고 본인 비밀번호를 다시 입력해 승인하십시오. 설치 설정의 고정 경로는 대상 서버의 설정을 따릅니다.
- `접근 권한 확인`은 백업 시각 뒤에 회수한 라인 키, 사용 중지한 계정, 변경한 비밀번호와 회수한 역할이 백업할 때의 상태로 되돌아왔다는 안내입니다. 이어서 다시 쓸 수 있는 라인 키(이름, 프로젝트, 발급 시각)와 계정별 역할이 나옵니다. 외부 접속과 라인 입력을 차단하고 복원 명령의 마지막 안내에 따라 서버에서만 접속할 수 있도록 임시로 실행하십시오. 관리 화면에서 키와 역할을 다시 회수하고 계정 중지와 비밀번호 변경을 다시 적용한 뒤 임시 서버를 종료하고 서비스를 시작하십시오.
- `비교한 항목`에는 검사 기록(`run.sqlite`), 감사 기록, 설정과 작업 원장의 저장소 수가 나옵니다. 백업은 데이터 폴더의 모든 SQLite 저장소의 해시를 기록하고 복원은 경로를 바꾸기 전에 대조합니다.

- `확인 필요 · 이 백업은 <시각>의 기록입니다`: 그 뒤에 내린 판정은 불합격을 포함해 복원한 서버에 없습니다. 판정 통보나 라인 응답을 받는 시스템에 그 뒤의 판정이 남아 있으면 그 판정이 더 새로운 것입니다. 그때부터 판정한 부품은 그 시스템의 기록으로 확인하십시오. 이 서버의 시각도 함께 표시합니다.
- 백업 뒤에 원래 서버가 판정한 부품(복원한 뒤에 판정한 부품 포함)의 판정은 수신 시스템의 기록을 따르십시오. 이 서버에서 합격으로 나와도 그 시스템의 불합격은 그대로 유효합니다. 입력 폴더는 다음 순서로 준비하십시오.
  1. 원래 서버의 검사를 끝냅니다.
  2. 입력 폴더를 새 장비로 옮길 때는 이 서버에서 그 폴더의 검사를 처음 시작하기 전에 복사를 마칩니다. 입력 폴더가 있는 볼륨(디스크, 공유 폴더)도 처음 시작하기 전에 연결합니다.
  3. 백업 뒤에 원래 서버가 판정한 부품의 사진을 입력 폴더 밖의 다른 폴더로 옮깁니다.
  4. 검사를 시작합니다.
- 복원한 뒤 프로젝트가 입력 폴더에서 처음 검사를 시작할 때 이미 들어 있던 사진은 모두 사람의 확인을 기다립니다. 불합격과 재검은 평소처럼 통보하고, 합격이나 분류 결과는 통보하지 않고 사람이 판정할 때까지 `운영 → 현황`에 표시합니다. 원래 서버가 판정한 적이 없는 새 사진도 그때 폴더에 있으면 함께 기다립니다. 폴더마다 한 번이며, 검사를 시작한 뒤에 들어온 사진은 평소처럼 판정하고 통보합니다. 검사를 시작한 뒤에 복사하거나 이름을 바꾸거나 권한을 바꾼 사진 파일은 새 사진으로 봅니다. 직접 올린 사진과 라인에서 보낸 사진은 구분할 수 없으므로 백업 뒤에 판정한 부품의 사진을 다시 올리거나 다시 보내지 마십시오.
- 복원할 때 재검·불합격 사진과 사람이 판정한 라인 사진을 다시 읽어 검사 당시의 파일과 대조합니다. 보관량이 클수록 복원 시간이 길어지므로 실제 백업으로 예행하십시오.
- 백업에 있던 사진은 사람이 복원한 서버에서 다시 판정하기 전에는 새 합격이나 새 분류 결과로 통보하지 않습니다. 백업에서 기다리던 합격과 분류 결과의 통보만 원래의 전송 번호와 수정 번호로 보내고, 그 밖에 합격이나 분류 결과로 읽히는 사진은 `운영 → 현황`의 `복원 뒤 합격을 보류했습니다`에 이름과 판정 번호로 표시합니다. 이 사진을 새로 복사하면 판정별 복사에서도 `합격`이나 종류 폴더 대신 `재검` 폴더에 넣습니다. 백업할 때 이미 `합격` 폴더에 있던 사본은 그대로 둡니다. 백업 뒤에 다시 판정한 부품은 이 서버에 불합격이나 재검으로 나와도 수신 서버에는 합격으로 남아 있을 수 있습니다.
- `재확인 필요 · 프로젝트 <폴더 이름> · 읽을 수 없는 결정 기록 N건 · <판정 번호>`: 백업에 손상된 결정 기록이 있었습니다. 복원은 멈추지 않습니다. 서버를 처음 시작할 때 손상된 원문을 따로 보관하고, 검사 기록이 남아 있으면 그 기록에서 판정을 다시 만들며, 없으면 `재검`으로 둡니다. 다른 기록은 바뀌지 않습니다. 표시된 판정을 화면에서 확인하십시오.
- 불일치(`SHA-256 불일치` 또는 항목 `불일치`)가 있으면 오류로 종료하고 새로 만든 복원 폴더를 정리합니다.

서비스 환경 파일의 `MV_DATA`, 인증서, 허용 폴더, 가중치 경로 재정의 및 실행 파일 위치를 새 서버에 맞춘 뒤 시작하고 실제 계정으로 로그인해 사진과 판정 기록을 확인하십시오. 복원본에서는 이전 실시간 검사가 자동으로 재개되지 않습니다. 장비 입력을 다시 열기 전에 `관리 → 서버 폴더`에서 등록 경로를 확인한 뒤, 각 프로젝트의 `운영 → 검사 → 실시간 검사 시작하기`에서 운영 모델, 입력 폴더, 도착 방식, 판정별 복사 폴더를 다시 지정하고 시험 사진 한 장을 처리하십시오. 입력 폴더에 남아 있던 파일의 재검사 여부를 먼저 확인하십시오.

이전 수동 tar 및 업그레이드 tar는 원래 프로젝트 명세에서 경로를 읽어 이관합니다. 비교 명세가 없는 구형 백업은 현재 읽을 수 있는 수량을 표시하며 운영자가 원본 기록과 대조해야 합니다. 새 백업에서는 `backups`, `tmp`, 최초 관리자 비밀번호 파일을 제외합니다. 백업을 만든 파일시스템은 하드 링크를 지원해야 합니다. 다른 종류의 파일시스템을 쓰는 보관 위치에는 완료된 아카이브를 복사하십시오. [저장 위치와 개발 서버 복원 시험](rebuild/team-relocation.md)

### 저장된 사진 다시 판독하기

릴리스 뒤 판독이 달라졌는지 확인하려면 최신 데이터를 백업하고 현재 설치 체크아웃에서 다음 명령을 실행하십시오. 프로젝트 ID와 재판독할 모델 ID를 지정하십시오. 백업에 그 모델 파일이 있어야 합니다. 검사 자료를 복원할 수 있는 만큼 여유가 있는 비공개 임시 위치를 `TMPDIR`로 지정하십시오.

```bash
deploy/compare-readings "$PROJECT_ID" "$archive" --model "$MODEL_ID" > comparison.jsonl
```

출력에는 달라진 판독값과 재판독할 수 없었던 사진이 한 줄씩 기록됩니다. 마지막 줄은 비교·변경·재판독 불가 건수입니다. 이전 버전에서 만든 백업이면 복원한 사본의 기록을 먼저 현재 규칙으로 확인한 뒤 판독하므로, 다른 기록에서 이어받은 합격은 `recordedDecision`에 합격으로 나오지 않습니다. 이 확인이 실패하거나 15분 동안 진행되지 않으면 안내를 출력하고 종료 코드 1로 끝나며, 사진을 재판독 불가로 세지 않습니다. 기존 운영 판정과 재판독 결과를 함께 대조할 수 있으며, 실시간 검사와 라인에서 이미 적용한 운영 조건이나 사람 확정은 재현하지 않습니다. 원본을 보관하지 않은 라인 사진은 재판독 불가로 표시됩니다. 백업을 별도 임시 위치에 복원해 작업하므로 운영 기록은 그대로 유지됩니다. 결과 파일에는 사진 이름과 문자 판독값이 포함될 수 있으므로 백업과 같은 권한으로 보호하십시오.

### 업그레이드와 되돌리기

이번 버전은 라인 연동을 제공하지 않습니다. 라인 기록이 있는 설치는 이번 버전으로 올릴 수 없으며, 업그레이드 전 점검에서 프로젝트와 건수를 알리고 멈춥니다. 이때 대상 버전으로 전환하거나 자료를 변환하지 않습니다.

이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다. 자동 합격을 사용하던 프로젝트에서는 사람이 확인할 사진이 늘어납니다. 업그레이드하기 전에 확인할 인원을 정하십시오.

이전 버전이 자동으로 합격시킨 사진은 목록, 파일, 보고서와 집계에서 재검으로 표시됩니다. 당시의 판정은 이력에 남습니다. 이미 발행한 보고서는 발행 당시의 기록입니다.

이전 버전이 자동으로 합격시킨 사진의 사본은 업데이트한 뒤 처음 시작할 때 합격 폴더에서 재검 폴더로 옮겨집니다. 통보를 받는 곳에는 바뀐 건수를 한 번에 알립니다. 합격 폴더의 파일을 출하에 사용한다면, 업데이트하기 전에 아직 출하하지 않은 부품을 먼저 확인하십시오.

이전 버전에서 백업을 복원한 경우에는 출하 전에 수신처 기록과 판정 이력을 대조하십시오. 백업을 만든 뒤 보낸 합격은 복원한 장부에 남지 않아 서버가 정정 대상을 놓칠 수 있습니다. 2026년 12월 4일판에서 통보 주소를 지우거나 바꾼 뒤 전송을 시도하지 않고 12월 17일판 이상에서 백업하면 주소와 등록자 정보도 빠집니다. 이 백업을 복원하고 주소를 다시 등록하기 전에 업데이트하면 서버는 예전에 수신처가 있었는지 알 수 없습니다.

통보 주소를 바꾼 경우와 지웠다가 새로 등록한 경우 모두 아직 수신을 확인하지 못한 정정 통보는 새 주소로 보냅니다. 개발 서버에서 업데이트 직후 정정 통보가 1,000건이면 약 5~6분에 모두 전달됐고, 10만 건이면 처음 7분에 371~614건이 전달됐으며, 사람이 새로 내린 판정은 이 통보가 모두 끝날 때까지 기다리지 않습니다.

이전 버전으로 되돌리면 이전 버전의 규칙이 적용됩니다. 자동 합격을 사용하던 프로젝트에서는 자동 합격이 다시 열립니다.

업그레이드 도구는 승인 파일 사용을 확인할 수 없는 검출·분할 운영 모델의 프로젝트와 모델 번호를 미리 출력합니다. 목록을 확인하고 지정 해제에 동의하면 `deploy/upgrade --ack-pretrained-removal` 뒤에 기존 인수를 그대로 붙여 다시 실행하십시오. 업그레이드 뒤 해당 모델의 지정만 해제되며 모델과 판정 기록은 보존됩니다. 운영 현황과 웹훅에서 해제 사유를 확인하십시오.

도구는 서비스를 멈추기 전에 검사 폴더 설정도 확인합니다. 새 버전이 시작을 거부하는 `MODU_INSPECTION_ROOTS` 경로가 있으면 경로를 표시하고 중단합니다. 허용한 경로 밖에 있어 업그레이드 후 열 수 없는 등록 폴더는 이름을 표시하고 계속하므로, 라인을 다시 시작하기 전에 **관리 → 서버 폴더**에서 필요한 경로를 추가하십시오.

관리자가 화면에서 허용한 경로는 같은 데이터 폴더를 그대로 업그레이드하면 유지됩니다. 서버는 등록부에 데이터 폴더의 경로와 폴더 번호를 함께 기록해 두고, 업그레이드할 때와 서비스를 시작할 때 대조합니다. 기록과 다르면 허용 경로를 모두 `승인 대기`로 바꿉니다. 업그레이드 도구는 마지막에 `허용 경로 · 유지 N개 · 승인 대기 N개`를 출력하며 같은 수량이 **관리 → 서버 폴더**에도 표시됩니다.

| 상황 | 화면에서 허용한 경로 |
|---|---|
| 서비스 재시작, 같은 데이터 폴더의 업그레이드 | 유지 |
| 데이터 폴더를 기록하지 않던 이전 버전에서 처음 업그레이드 | 승인 대기 |
| 백업에서 복원, 데이터 폴더의 위치 변경 | 승인 대기 |
| 데이터 폴더를 복사해 사용(원래 위치에 다시 둔 경우 포함) | 승인 대기 |
| 다른 데이터 폴더의 `inspection-folders.sqlite`를 가져온 경우 | 승인 대기 |

승인 대기가 있으면 라인을 다시 시작하기 전에 **관리 → 서버 폴더**에서 경로를 확인하고 비밀번호로 다시 승인하십시오. 승인하기 전에는 그 경로를 쓰는 실시간 검사가 멈춰 있습니다. `MODU_INSPECTION_ROOTS`로 정한 경로에는 해당하지 않습니다. 같은 데이터 폴더의 옛 `inspection-folders.sqlite`를 손으로 덮어쓰면 서버가 알아보지 못할 수 있으므로 복원에는 `deploy/restore`만 사용하십시오.

**업그레이드하기 전에 알아 둘 제한**

- 저장 평가가 어느 모델 파일로 한 것인지 기록하지 않던 버전의 모델은, 저장 평가가 지금의 파일로 한 것인지 프로그램이 증명할 수 없습니다. 업그레이드 뒤 처음 시작할 때 끝난 모델의 파일을 한 번 읽어 기록하고 그 뒤에 바뀐 파일은 모두 찾아냅니다. 모델이 많거나 크면 처음 시작만 그만큼 오래 걸립니다. 업그레이드하기 전에 모델 폴더를 손으로 바꾼 적이 있으면 그 모델은 다시 학습하십시오.
- 이전 버전은 합격선이 없는 모델이 자동 합격을 보류하는 동안 불합격 후보를 표본으로 뽑지 않았습니다. 업그레이드한 뒤에는 이 모델의 불합격 후보도 `표본 확인 비율 (%)`(기본 5%)만큼 재검으로 보내므로 사람이 확인할 사진이 늘 수 있습니다. 결과 화면의 `사람이 확인할 양`과 95% 범위에도 이 비율이 들어가 같은 모델과 사진인데도 업그레이드 전과 다를 수 있습니다. 저장한 평가와 이미 내린 판정은 바뀌지 않습니다.
- 데이터 폴더를 기록하지 않던 버전에서 처음 업그레이드하면 화면에서 허용한 경로가 한 번 모두 `승인 대기`가 됩니다. 비밀번호로 다시 승인할 관리자가 있을 때 업그레이드하십시오. 다음 업그레이드부터는 유지됩니다.
- 해제한 경로가 되살아나지 않게 하려면 `inspection-folders.sqlite`의 내용을 옛 파일의 내용으로 바꾸지 마십시오. 같은 파일에 옛 내용을 덮어쓰면 서버는 바뀐 사실을 알 수 없습니다. 이미 덮어썼으면 **관리 → 서버 폴더**에서 허용 경로를 하나씩 확인하고 쓰지 않는 경로는 허용을 해제하십시오.
- 폴더 번호의 사용 횟수를 알려 주지 않는 파일 시스템에서는 폴더 번호만 비교합니다. 데이터 폴더를 지우고 같은 위치에 복사본을 두었을 때 번호가 우연히 같으면 허용이 유지될 수 있습니다. 데이터 폴더를 복사본으로 바꾸었으면 `backend.team_restore migrate`의 출력과 관계없이 허용 경로를 직접 확인하십시오.
- 판정별 복사 폴더가 디스크 확정을 지원하지 않는 네트워크 폴더이면, 정전 뒤에 `재검` 폴더로 옮긴 사본이 `합격` 폴더에 다시 나타날 수 있습니다. 파일 서버가 정전되었으면 다음 공정을 다시 시작하기 전에 운영 현황에서 합격을 거둔 사진을 확인하고 `합격` 폴더에 그 파일이 없는지 확인하십시오.
- 사본을 넣은 폴더의 번호를 기록하지 않던 버전에서 만든 합격 사본은, 나중에 합격을 거둘 때 서버가 원래 폴더인지 가려내지 못합니다. 이런 사본은 운영 현황에 `사본을 넣었던 폴더인지 알 수 없음`으로 표시되고 사람이 확인한 내용을 기록해야 합니다. 업그레이드 뒤 처음 시작할 때, 예전에 옮겼거나 없다고 기록한 사본도 어느 사본에 대한 기록인지 알 수 없으면 한 번 다시 찾습니다. 그때 다시 알릴 수 있으며 그 뒤에는 되풀이하지 않습니다.

1. 점검 시간을 정하고 라인 입력을 멈춥니다. 학습을 완료하거나 중지하고, 운영 모델과 실시간 검사 설정을 기록합니다. 타이머를 쓴다면 작업 동안 `systemctl --user stop modu-team-backup.timer`로 멈춥니다. `관리 → GPU`의 **실행 중인 서버 버전**과 `git rev-parse HEAD`를 확인합니다. 상태 확인 주소 `/health`의 `revision`은 시작 시 실행한 커밋입니다.
2. 작업 디렉터리에 사용자 변경이 없는지 확인합니다. 공급받은 새 커밋 SHA를 `MV_RELEASE`에 설정하고 서비스 계정으로 실행합니다. 학습 장치와 선택 구성은 지정하지 않습니다. 도구가 설치 기록, 설치된 엔진과 서비스 환경 파일에서 읽어 그대로 설치합니다. 도구 경로를 따로 준비하는 설치는 `MV_INSTALL_ENV`에 신뢰할 수 있는 셸 환경 스크립트를 지정할 수 있습니다.

   ```bash
   cd "$HOME/modu-vision"
   export MV_DATA="$HOME/.local/share/modu-team"
   export MV_TEAM_UNIT=modu-team.service
   git fetch origin
   ```

   업그레이드는 항상 새 버전의 도구로 실행합니다. 이전 버전의 도구에는 아래의 판정 대조와 자동 되돌리기가 없을 수 있고, 새 버전에서 백업에 넣지 않는 비밀 자료가 백업에 남을 수 있습니다. 아래 명령은 새 버전의 도구를 설치 체크아웃 밖에 꺼내 실행하고, 도구가 실패하면 그 종료 코드로 끝납니다.

   ```bash
   (
     upgrade_tool=$(mktemp) || exit
     trap 'rm -f -- "$upgrade_tool"' EXIT
     git show "${MV_RELEASE}:deploy/upgrade" > "$upgrade_tool" &&
       bash "$upgrade_tool" "$PWD" "$PWD/deploy/teamctl" "$MV_RELEASE"
   )
   ```

   기존 체크아웃에 `deploy/teamctl`이 없으면 새 커밋에서 해당 파일을 설치 체크아웃 밖에 꺼내 실행 권한을 부여하고, 위 명령의 두 번째 인수로 그 파일의 절대 경로를 넘기십시오.

   ```bash
   git show "${MV_RELEASE}:deploy/teamctl" > "$MV_DATA/teamctl"
   chmod 700 "$MV_DATA/teamctl"
   ```

3. 도구는 다음 순서로 진행합니다. 출력한 이전 커밋과 검증된 백업 경로를 보관하십시오.
   1. 서비스를 멈추기 전에 설치할 구성, 새 버전의 백업 명령으로 이 설치를 백업할 수 있는지, 백업과 되돌리기용 사본을 둘 공간, 대조할 사진이 있는지 확인합니다. 서비스 환경 파일을 읽을 수 없거나 비밀 파일의 위치를 알 수 없는 경우를 포함해 하나라도 맞지 않으면 아무것도 바꾸지 않고 끝냅니다. 이전 버전이 만든 검사 출력 사본의 수도 출력 폴더별로 출력합니다. 이 사본은 자동으로 지우지 않습니다. 서비스를 멈춘 뒤에는 아무것도 묻지 않습니다.
   2. 서비스를 멈추고 새 버전의 백업 명령으로 백업한 뒤, **이전 버전의 코드로** 대조할 사진을 판정해 답을 기록합니다.
   3. 이전 코드, 실행 환경과 데이터의 사본을 두고 새 버전을 설치하고 데이터를 이관합니다.
   4. **새 버전의 코드로** 같은 사진을 판정해 대조합니다. 이때까지 서비스는 멈춰 있으므로 라인 입력은 열리지 않습니다.
   5. 막을 항목이 없으면 새 버전을 시작하고 `/health`가 새 커밋을 `revision`으로 답하는지 확인합니다. `새 버전으로 팀 서비스를 시작했습니다`가 나오면 끝난 것입니다. 정한 시간 안에 새 커밋을 답하지 않으면 되돌립니다.

   대조가 전환을 막거나 3~5단계에서 실패하면 도구가 이전 코드와 데이터로 함께 되돌리고 이전 버전을 시작합니다. 2단계까지 실패하면 바꾼 것이 없으므로 이전 버전을 그대로 다시 시작합니다. 백업이 실패하면 만들던 파일을 먼저 지웁니다. 어느 경우든 응답을 확인한 뒤 실행 중인 버전의 커밋을 출력합니다. 판정 통보 주소를 확인하는 단계만은 실패해도 알리고 계속합니다. 전환과 판정에 필요하지 않은 안내이기 때문입니다.

   **설치 구성.** 도구는 멈추기 전에 `새 버전을 설치할 구성`을 출력합니다. 설치 기록, 설치된 엔진과 서비스 환경 파일에서 읽습니다. GPU용 구성이나 이미 설치한 선택 엔진을 빼는 `MV_DEVICE=cpu`, `MV_ENABLE_…=0`이 셸에 지정되어 있으면 시작하지 않습니다. 구성을 줄이려면 업그레이드를 마친 뒤 따로 바꾸십시오. 사전 학습 파일 위치(`PRETRAINED_WEIGHTS_CACHE_DIR`), 통보 허용 목록(`MODU_WEBHOOK_ALLOWLIST`), 검사 장치 설정은 셸이 아니라 서비스의 값을 씁니다. 새 버전의 설치기가 이 구성을 그대로 설치하지 않으면 되돌립니다.
4. 업그레이드 뒤 처음 시작할 때는 프로젝트별로 판정 기록을 대조합니다. 한 프로젝트의 확인이 1.5초 안에 끝나지 않으면 서버는 그 확인을 기다리지 않고 시작합니다. 확인 중인 프로젝트의 검사와 판정에는 `503`(`upgrade_check_running`)으로 답합니다. 이 동안 라인 요청도 같은 응답을 받으며 Python SDK는 재시도한 뒤 그 부품을 재검(`server_unavailable`)으로 처리합니다. 화면의 확인 안내가 사라지면 실시간 검사와 중단됐던 검사가 이어지는지 확인하십시오. 진행 상황은 `GET /api/v2/projects/{프로젝트 번호}/start-check`에서도 확인할 수 있습니다. 백업 복원 뒤에도 기록을 확인합니다. 실제 중단 시간은 운영 데이터 사본으로 업그레이드를 예행해 서비스 중지부터 검사 재개까지 재십시오.
5. 장비 입력을 열기 전에 운영 현황에서 기록에 없는 합격 사본을 확인하십시오. 이전 버전이 판정별 복사 위치를 기록하지 않은 경우 서버는 판정이 바뀌어도 사본을 옮기지 못합니다. 해당 폴더의 합격 사본을 직접 재검 폴더로 옮기고 부품을 다시 확인하십시오. 사람이 복사 폴더의 이름을 바꿨다면 운영 현황에 나오지 않을 수 있으므로 그 폴더도 확인하십시오.
6. `/health`, 관리자 로그인, 프로젝트와 운영 모델, 라인 판정, 실시간 검사 재개를 확인한 뒤 장비 입력과 예약 백업을 다시 엽니다. 업그레이드 확인 안내가 표시된 프로젝트는 안내가 사라진 뒤에 확인하십시오.

개발 서버에서는 `bash scripts/acceptance/upgrade_rehearsal.sh`로 설치·업그레이드·복원을 반복 검증할 수 있습니다. 개발 전용 사용자 서비스 관리자와 비공개 임시 디렉터리(`TMPDIR`)를 사용하십시오. 이 시험은 합성 사진으로 분류·검출·분할의 판정, 기록, CSV, 예측을 비교하고 이상 탐지 프로젝트의 사진 보존을 확인합니다.

#### 업그레이드 전후 판정 대조

전처리, 라이브러리나 기본값이 바뀌면 같은 사진의 판정도 바뀔 수 있습니다. 도구는 운영 모델마다 이 설치의 사진을 두 버전으로 판정해 대조합니다.

- **대조할 사진.** `관리 → 저장 공간 → 업그레이드 전후 판정 대조`에서 고정한 검사의 사진 전체입니다. 고정하지 않았으면 운영 모델마다 최근 판정한 사진 100장과, 그 밖의 불합격·재검 사진을 최근 순으로 100장까지 씁니다. 원본이 남아 있는 사진만 해당합니다. 운영 모델로 판정한 사진이 없으면 다른 모델로 판정한 사진, 그것도 없으면 프로젝트에 등록한 사진을 씁니다. 읽을 수 없는 판정 기록은 제외하고 그 수와 기록 번호를 출력합니다. 보고서와 승인 기록에도 남습니다. 프로젝트 설정을 읽을 수 없으면 그 폴더 이름을 `이전 버전의 답을 기록하지 못함`의 원인으로 보고하고 전환을 막습니다. `MV_COMPARE_PHOTOS`에 10~5000을 지정하면 두 수를 모두 그 값으로 바꿉니다. 사진이 많을수록 서비스가 멈춘 시간이 길어집니다.
- **대조하는 내용.** 점수, 적용 중인 기준에 따른 모델의 판정, 사진 자체에서 나온 사유입니다. 변화 감지 등 자동 합격 보류와 사람의 판정은 넣지 않습니다. 업그레이드 뒤 모든 입력이 보류되면 실제로는 대조한 것이 없는데 통과한 것처럼 보이기 때문입니다. 두 번째 사람의 확인을 기다리는 합격도 합격의 근거로 쓰지 않습니다. 사진 수에 적은 당시 판정은 기록할 때의 판정이며, 지금의 판정 보류나 두 번째 확인을 기다리는지는 반영하지 않습니다.

새 버전은 사진을 판정하기 전에 그 프로젝트의 이전 기록을 새 규칙으로 확인합니다. 다른 기록에서 이어받은 합격은 이때 재검이 되고, 사진의 전후 대조는 확인이 끝난 뒤에 시작합니다. 확인이 실패하거나 15분 동안 진행되지 않으면 끝내지 못한 대조로 보고 전환을 막습니다. 되돌리면 확인으로 바뀐 기록도 업그레이드 전으로 돌아갑니다. 출력 폴더의 사본을 바뀐 판정의 폴더로 옮기는 일은 새 버전을 시작할 때까지 미루므로, 대조가 막혀 되돌아간 설치의 출력 폴더는 바뀌지 않습니다. 새 버전이 `합격` 폴더에서 뺀 사본은 되돌려도 옮긴 폴더에 남습니다. `합격` 폴더에 있는 사본은 되돌린 데이터로 다시 판단하며, 그 규칙은 [이전 버전으로 되돌리기](#이전-버전으로-되돌리기)에 있습니다.

| 결과 | 처리 |
| --- | --- |
| 불합격·재검이던 사진이 합격으로 바뀜. 자동 합격 보류 때문에 `재검`으로 나오더라도 모델이 합격 후보로 보면 해당함 | 전환 차단 |
| 저장 평가에 따른 자동 합격 보류가 새 버전에서 풀리거나, 자동 합격을 허용하는지 확인하지 못함(이전 버전에 이 확인 기능이 없던 경우는 제외) | 전환 차단 |
| 이전 버전만 모델 판정을 내린 사진(대조 도구가 모르는 사유로 보류하고 모델의 답을 알리지 않은 사진 포함), 대조한 사진이 90% 미만, 대조할 사진이 없는 운영 모델, 읽을 수 없는 기준 자료나 판정 기록, 끝내지 못한 대조 | 전환 차단 |
| 합격이던 사진이 재검·불합격으로 바뀜, 불합격과 재검 사이의 변화, 이전 버전의 판정이 없고 새 버전은 재검·불합격으로 판정함 | 장수를 보고하고 계속 |
| 판정은 같고 점수만 움직임 | 장수와 가장 큰 차이를 보고하고 계속 |

보고서는 `$MV_DATA/backups/upgrades`에 최근 20건을 보관하며 같은 화면에서 읽을 수 있습니다. 두 버전 모두 판정하지 못한 사진은 따로 세고, 90% 기준에 반영합니다. 막히면 종료 코드는 4입니다.

막힌 결과를 확인하고도 전환하려면 관리자가 화면에서 `이 결과를 승인하고 전환 허용…`을 누르거나 서버에서 다음 명령을 실행합니다. 두 방법 모두 본인 비밀번호와 10자 이상의 사유가 필요하며, 승인한 사람과 사유가 보고서와 계정 감사 기록에 남습니다. 승인한 뒤 업그레이드를 다시 실행하십시오. 이전 보고서도 승인할 수 있습니다. 승인은 같은 버전과 그 보고서의 항목에만 적용됩니다. 차단 항목이나 읽지 못한 기록이 새로 생기거나 같은 프로젝트와 모델에서 대조한 사진 수가 줄거나 대조하지 못한 사진 수가 늘면 전환을 다시 막습니다.

이전 버전의 관리 화면에서 승인한 기록에는 대조한 사진 수가 없습니다. 읽지 못한 기록이나 대조하지 못한 사진이 있으면 이 승인을 적용할 수 없습니다. 설치 폴더에서 `MV_DATA`를 데이터 폴더로 지정하고 새 보고서를 확인한 뒤 서버 터미널에서 업그레이드 도구가 출력한 명령을 실행하십시오. 다음 명령의 `보고서번호`는 방금 전환을 막은 새 보고서의 번호입니다.

승인으로 확인되지 않는 것이 둘 있습니다. 읽을 수 없어 제외한 판정 기록은 대조하지 않았으므로 승인해도 확인한 것이 아닙니다. 승인은 보고서와 승인 화면에 표시한 기록 번호와 건수에만 적용됩니다. 보고서에서는 기록을 내용이 아닌 번호로 구분하므로, 다음 대조에서 같은 번호의 다른 기록을 읽지 못하더라도 건수가 늘지 않으면 기존 승인이 그대로 적용됩니다. `이전 버전의 답을 기록하지 못함`이나 `새 버전에서 대조를 마치지 못함`을 승인하면 **대조 없이 전환합니다.** 다시 실행할 때도 대조하지 못하면 원인이 된 프로젝트뿐 아니라 어느 프로젝트도 대조하지 않으며, 사진이 합격으로 바뀌어도 알리거나 막지 않습니다. 보고서에 적힌 원인을 먼저 해결하고 다시 실행하십시오.

```bash
bash <(git show "${MV_RELEASE}:deploy/upgrade") --approve-comparison "$PWD" 보고서번호
```

#### 자동으로 되돌리기와 그 한계

도구는 전환 직전에 이전 데이터의 사본을 `$MV_DATA/.before-upgrade`에, 실행 환경과 화면 파일의 사본과 되돌리기용 도구를 설치 체크아웃의 `.team-previous`에 둡니다. 도구와 기록의 해시도 설치 체크아웃에 두며, 되돌리거나 사본을 지우기 전에 대조합니다. 서비스가 쓸 수 있는 데이터 폴더의 파일이 바뀌었으면 아무것도 실행하거나 지우지 않고 알립니다. 사진과 모델처럼 한 번 쓰고 고치지 않는 파일은 하드 링크로 두어 공간을 더 쓰지 않고, 데이터베이스와 나머지 파일은 실제로 복사합니다. 백업에는 TLS 개인 키, `secrets` 폴더, 도우미 키, 판정 통보 주소와 서명 암호가 들어 있지 않으므로 사본이 있는 동안에는 백업을 복원하지 않고 이 사본으로 되돌립니다. 그래서 이 항목들과 메일 암호, 폴더 승인도 그대로이며 따로 다시 넣을 것이 없습니다.

되돌릴 때 새 버전의 데이터는 지우지 않고 `MV_DATA`와 같은 상위 폴더의 `.after-upgrade-<시각>`이 붙은 폴더로 옮깁니다. 데이터 폴더가 따로 마운트한 디스크여도 되돌릴 수 있습니다. 폴더 자체는 옮기지 않고 안의 항목만 같은 디스크에서 바꾸며, 새 버전의 데이터는 `backups` 안에 둡니다. `backups`도 따로 마운트했으면 데이터 폴더 안에 둡니다. 도구가 옮긴 폴더의 경로를 출력합니다. 이 폴더는 이후의 백업에 들어가지 않습니다. 파일 시스템의 `lost+found`는 건드리지 않습니다. 데이터를 바꾸는 동안에는 데이터 폴더에 복원 중단 표시(`.team-restore-incomplete`)를 두므로, 중간에 멈춰도 두 버전의 데이터가 섞인 상태로 서비스가 시작되지 않습니다. 되돌리기가 끝났다고 기록되기 전에는 이 표시가 없어도 서비스를 시작하지 않고 이어서 할 명령을 알립니다.

자동으로 되돌리는 것은 **새 버전의 시작을 확인할 때까지**입니다. 그 뒤에 새 버전이 부품을 판정하면 되돌릴 때 그 기록이 사라지므로, 되돌릴지는 사람이 정합니다. 시작을 확인하기 전이라도 새 버전이 이미 기록을 남겼거나 권한과 판정 설정을 바꾸었으면 자동으로 되돌리지 않고 목록과 명령을 출력합니다. 새 버전을 시작하기 전에도 되돌리기용 사본과 운영 데이터를 먼저 비교합니다. 사본을 만든 뒤에 남은 기록이 있으면 아무 버전도 시작하지 않고 목록과 명령을 출력합니다. 남은 기록은 없고 권한이나 판정 설정만 다르면, 아직 끝나지 않은 업그레이드가 스스로 되돌릴 때는 멈추지 않습니다. 업그레이드가 바꾼 설정과 구분할 수 없으므로 되돌린 뒤 취소된 변경을 목록으로 알립니다. 담당자가 되돌리는 명령을 실행할 때는 권한과 설정의 변경도 먼저 보여 주고 확인을 받습니다.

되돌릴 데이터의 판정 기록 파일(`v2/line-decisions.sqlite`)은 데이터를 바꾸기 전에 엽니다. 한 부분이라도 읽을 수 없으면 그 파일로는 어느 합격도 확인할 수 없는 것으로 보고, 그 프로젝트의 사본을 모두 `합격` 폴더에서 `재검` 폴더로 옮깁니다. 다른 프로젝트의 합격은 그대로 둡니다. 처리는 멈춘 시점에 따라 다릅니다.

| 시점 | 파일의 일부가 손상됨 | 파일을 열 수 없음, 파일이 없음, 판정 기록의 수가 사본을 만들 때보다 적음 |
|---|---|---|
| 새 버전을 시작하기 전(자동) | 되돌리고 사본을 `재검`으로 옮깁니다. | 되돌리고 사본을 `재검`으로 옮깁니다. |
| 새 버전의 시작을 확인하기 전(자동) | 새 버전을 다시 시작하고 목록과 명령을 출력합니다. **새 버전이 시작하지 않으면 실행 중인 버전이 없습니다.** | 새 버전을 다시 시작하고 백업으로 되돌리는 두 명령을 출력합니다. **새 버전이 시작하지 않으면 실행 중인 버전이 없습니다.** |
| 시작을 확인한 뒤(담당자의 명령) | 옮길 사본을 먼저 보여 주고, 확인을 받은 뒤 되돌립니다. | 서비스를 멈추기 전에 파일의 경로를 알리고 끝냅니다. 출력된 두 명령(`--discard-previous`, `--return --from-backup`)을 차례로 실행하십시오. |

실행 중인 버전이 없으면 출력의 마지막 줄이 그렇게 알립니다. 새 버전이 어떤 판정을 남겼는지 확인할 수 없어 도구가 스스로 되돌리지 않은 상태이므로, 그동안 라인은 모든 부품을 재검으로 보내고 담당자가 출력된 명령으로 되돌려야 합니다.

손상된 파일로 되돌렸으면 출력의 마지막 줄에 복원하라고 적습니다. 자동으로 되돌린 경우에도 새 버전의 데이터 폴더를 지우지 않습니다. 읽을 수 있는 판정 기록이 그 안에만 있을 수 있기 때문이며, 마지막 줄에 이 폴더의 경로도 적습니다. **라인 입력을 열기 전에** 백업이나 이 폴더에서 파일을 복원하십시오. `.after-upgrade-`가 붙은 폴더는 프로그램이 스스로 지우지 않으므로, 손상된 파일을 복원하고 필요한 판정의 대조까지 마친 뒤에 담당자가 직접 지우십시오.

다음은 자동으로 되돌릴 수 없습니다.

- 데이터 폴더와 설치 체크아웃 밖에 있는 것: 서비스 환경 파일과 systemd 유닛, 운영체제 패키지와 GPU 드라이버, 외부 검사 입출력 폴더, 데이터 폴더에서 바로 가기로 연결한 위치. 도구가 바꾸지 않거나 사본을 두지 않는 자료입니다.
- 이미 밖으로 나간 것: 전송한 통보와 메일, 장비에 보낸 응답.
- 서비스가 멈춘 동안 라인이 보낸 요청. 서버가 받지 못했으므로 현장에서 재검으로 처리한 기록과 대조하십시오.
- 멈추면서 중단된 학습과 검사. 이전 버전에서 다시 시작하십시오.
- 업그레이드 도중의 정전이나 강제 종료(`SIGKILL`). 도구 자체가 끝나므로 스스로 되돌리지 못합니다. 대조를 마치기 전이었다면 서버를 다시 켜도 새 버전은 시작하지 않고 서비스 로그에 되돌리는 명령을 남깁니다. 그 명령을 실행하십시오. 되돌리기용 사본을 만든 뒤에 남은 기록이나 바뀐 권한과 판정 설정이 있으면 목록과 건수를 먼저 보여 주고, 확인을 받은 뒤에만 되돌립니다. 버전을 바꾸기 직전에 끝났다면 이전 버전이 아무 안내 없이 다시 시작할 수 있습니다. 이때는 다음 업그레이드가 멈춘 업그레이드가 있다고 알리고 명령을 출력합니다. 그 명령은 데이터를 바꾸지 않습니다. 멈춘 업그레이드의 기록과 사본만 정리하며, 그 사이에 남은 판정은 그대로 있습니다. 앞선 버전의 도구로 시작했다가 끝나지 않은 업그레이드라면 `.team-previous/tools/upgrade`를 직접 실행하지 마십시오. 그 도구는 사본을 만든 뒤에 남은 기록을 보여 주지 않고 되돌립니다. 출력된 명령대로 지금 실행한 버전의 `deploy/upgrade --return`을 쓰십시오.
- `web/node_modules`. 화면은 만들어 둔 파일로 되돌리므로 서비스에는 영향이 없습니다.

데이터 폴더 안의 하위 폴더가 다른 디스크에 있거나 따로 마운트되어 있으면 되돌릴 수 없으므로 업그레이드를 시작하지 않습니다. `backups`만은 다른 디스크여도 됩니다. 끝나지 않은 업그레이드가 있을 때도 먼저 되돌리라고 안내하고 시작하지 않습니다.

#### 이전 버전으로 되돌리기

되돌리는 명령은 하나입니다. 업그레이드가 끝난 뒤 언제든, 도중에 멈춘 되돌리기를 이어서 할 때도 같은 명령을 씁니다. 서비스 계정으로 설치 체크아웃에서 `MV_DATA`와 `MV_TEAM_UNIT`(필요하면 `MV_INSTALL_ENV`)을 업그레이드할 때와 같게 지정하고 실행하십시오. `관리 → 업그레이드 준비`가 이 서버의 값을 넣은 명령을 보여 줍니다.

```bash
deploy/upgrade --return "$PWD" "$PWD/deploy/teamctl"
```

되돌리면 사라질 기록이 있으면 도구는 아무것도 바꾸지 않고 건수, 전체 목록 파일과 다음에 실행할 명령을 출력합니다(종료 코드 3). 목록의 맨 앞에는 출력 폴더의 `합격`에 있지만 되돌린 판정으로는 합격이 아닌 사본이 있습니다. 사본의 이름은 사진 이름과 다르므로 파일 경로로 적습니다. 도구는 서비스를 멈춘 뒤 데이터를 바꾸기 전에 이 사본을 되돌린 판정의 폴더로 옮기고, 되돌린 데이터가 모르는 사본은 `재검` 폴더로 옮깁니다. 되돌린 데이터에 합격으로 남아 있어도 다음 사본은 이유마다 장수를 따로 적고 `재검` 폴더로 옮깁니다.

- 두 사람 확인을 켠 상태에서 한 사람만 합격으로 판정한 사진
- 두 번째 사람이 첫 번째 사람의 판정에 동의하지 않은 사진
- 다른 검사의 합격을 이어받은 사진
- 불량이라는 사람의 의견이 유효한 사진
- 판정을 취소했거나 이전 기록만으로 합격을 확인할 수 없어 다시 검사해야 하는 사진
- 업그레이드 이후에 만들어져 이전 버전의 기록에 없는 사본
- 이전 버전의 기록으로는 `합격` 폴더에 둘 사본이 아닌 사본. 이전 버전이 `재검`이나 `불합격` 폴더에 두었거나 그 폴더로 옮기려던 사본이며, 기록에 있는 폴더로 옮깁니다.

판정에 관한 다섯 가지 이유는 이전 버전이 직접 `합격` 폴더에 넣은 사본에도 똑같이 적용합니다. 두 사람이 확인한 합격, 담당자가 이견을 정리한 합격과 모델의 합격은 그대로 두지만, 불량이라는 의견이 유효하면 이 합격도 `재검`으로 옮깁니다. 영역을 불량으로 확인한 것과 다른 사람의 불합격 판정에 동의한 것도 불량이라는 의견이며, 의견은 말한 사람이 거두거나 그 뒤에 다른 두 사람이 양품으로 확인할 때까지 유효합니다. 담당자의 정리는 그 두 사람 가운데 한 사람의 확인으로만 셉니다. 이전 데이터에 사람이 합격으로 판정한 기록은 있는데 설정 기록이 없으면 두 사람 확인을 켰는지 읽을 수 없는 것으로 봅니다. 2026-12-22까지의 버전에는 확인을 기다리는 합격이나 불량이라는 의견이 있는 합격도 합격으로 표시하는 버전이 있으므로, 그런 버전으로 되돌리면 화면에는 합격이지만 파일은 `재검` 폴더에 있는 사진이 생기고 목록에 그 장수를 적습니다.

업그레이드 이후에 만들어진 사본은 나중에 그 사진을 불합격으로 판정해도 이전 버전이 옮기지 못하므로, 되돌린 데이터에서 온전한 합격이어도 `재검` 폴더로 옮깁니다. 되돌린 뒤 출력의 끝에 프로젝트별 장수와 목록 파일의 경로를 적습니다. 목록은 설치 체크아웃의 `.upgrade-returns` 폴더에 있고 이름이 `-copies.txt`로 끝나며, 한 줄에 프로젝트, 사본이 있던 경로와 옮긴 곳을 적습니다. 해당 부품은 다시 검사하십시오. `불합격`과 `재검` 폴더의 사본은 이전 버전의 기록에 없어도 그대로 둡니다.

사본을 옮기는 동안 서비스는 멈춰 있습니다. 개발 서버에서 잰 시간으로는 업그레이드 이후에 만들어진 사본 1,000장마다 약 2분 더 멈춥니다. 도구는 옮기기 전에 장수와 걸리는 시간을 한 줄로 알리고, 끝날 때까지 다른 내용을 출력하지 않습니다.

사본을 옮길 때 이름이 같은 파일을 덮어쓰지 않습니다. `합격` 폴더에서 뺀 파일의 내용이 판정한 사진과 다르면 다른 이름으로 보관하고 목록에 새 위치를 적습니다. 출력 폴더가 연결되어 있지 않거나 응답하지 않아 옮기지 못하는 사본은 까닭을 붙여 먼저 적으므로 **라인 입력을 열기 전에 직접 빼십시오.** 이미 `합격` 폴더에 없는 사본도 따로 적으므로 해당 부품을 찾아 확인하십시오. 백업으로 되돌릴 때와 업그레이드가 실패해 자동으로 되돌릴 때도 같으며, 자동으로 되돌릴 때는 옮기지 못한 사본이 있어도 멈추지 않습니다. 화면에는 50개까지 출력하고 전체는 목록 파일에 있습니다.

**되돌린 뒤 `합격` 폴더에 남은 사본.** 합격 기준이 바뀌었거나 합격 당시의 기준을 확인할 수 없는 경우, 모델이 놓친 불량을 확인했거나 같은 사진이 다른 기록에서 불합격인 경우에는 이전 버전은 합격으로 기록된 사진도 화면에 재검으로 표시합니다. 되돌리는 도구는 이런 사본을 가려내지 않습니다.

- 사본을 다시 확인하는 버전으로 되돌리면, 그 버전이 시작한 뒤 `합격` 폴더의 사본을 기록과 대조해 차례로 뺍니다. 확인이 끝날 때까지는 화면에 재검으로 표시된 사진의 사본이 `합격` 폴더에 남아 있을 수 있으므로, 그동안 `합격` 폴더만 보고 부품을 넘기지 마십시오. 개발 서버에서 잰 시간은 뺄 사본 1,000장에 약 4분입니다. 어느 사본을 뺄지는 되돌린 버전이 확인해야 알 수 있으므로, 도구는 다시 확인할 사본의 장수와 그 사본을 모두 뺄 때 걸리는 최대 시간을 적습니다. 이전 버전이 업그레이드 전에 옮기려던 사본이 있으면 그 버전이 이를 먼저 처리하므로, 그 장수와 시간도 더해 적습니다.
- 사본을 다시 확인하지 않는 버전으로 되돌리면 이 사본은 `합격` 폴더에 계속 남습니다. 화면에 재검으로 표시된 사진의 사본이 `합격` 폴더에 있으면 직접 빼십시오. 파일 이름을 화면의 사진과 대조하는 일을 마칠 때까지는 프로젝트의 `합격` 폴더 전체를 `재검`으로 취급하십시오.

도구는 되돌아갈 버전이 어느 쪽인지 확인해 목록과 출력의 끝에 적습니다. 확인할 수 없으면 두 가지를 모두 적습니다.

이어서 새 버전에서 **사람이 불합격으로 판정한 기록**을 이름으로 적습니다. 이전 데이터에는 같은 부품이 합격으로 남아 있을 수 있으므로 되돌린 뒤 라인 입력을 열기 전에 다시 불합격으로 판정하십시오. 그다음에는 새 판정, 기존 판정에 사람이 남긴 확인, 재검 목록에서 남긴 확인(두 번째 사람의 동의 등), **놓침으로 확인한 불량**, **자동 판정 보류**, 사진·이름표·부품 키·작업의 변경이 들어 있습니다. 놓침은 불량이라는 사람의 의견이 지금도 유효하고 모델은 합격으로 볼 사진이며, 목록의 판정은 기록할 때의 `당시 판정`입니다. 새 버전이 처음 시작하면서 스스로 재검으로 바꾼 기록은 세지 않습니다.

되돌리면 취소되는 **권한과 판정 설정의 변경**도 지금 값과 되돌린 뒤의 값을 함께 적습니다. 라인 키의 폐기, 계정 중지와 비밀번호 변경, 구성원과 역할, 허용한 서버 폴더, 통보 주소와 메일 수신자, 도우미 설정, 프로젝트의 운영 모델·자동 합격 기준·두 사람 확인·자동 합격 보류·검사 영역과 그 밖의 설정, 화면에서 저장한 검사 출력 사본 보관 기한과 예약 백업 보관 개수, 학습에 허용한 GPU와 동시 학습 수가 해당합니다. 모델 파일이 바뀌어 자동 합격을 보류했거나, 불합격 기록을 사진과 연결하지 못하거나 검사 기록을 읽지 못해 합격을 보류했다면 되돌린 뒤 풀리는 보류도 적습니다. 도구가 읽지 못하거나 모르는 항목은 프로젝트와 기록 번호를 붙여 `비교하지 못함`으로 적습니다. 읽지 못한 기록이 하나 있어도 나머지는 계속 비교합니다. 이런 항목이 하나라도 있으면 언제나 묻습니다. 다만 이전 기록만 읽을 수 없어 새 버전이 검사 기록에서 다시 만든 판정은 그 뒤에 사람이 판정하지 않았으면 잃는 것이 없으므로 묻지 않고 목록에만 적습니다. 놓침과 보류가 빠지면 자동 합격의 근거가 실제보다 좋게 계산되므로, 되돌린 뒤 같은 놓침을 다시 기록하고 보류했던 모델은 자동 합격을 다시 멈추십시오.

목록을 확인한 사람이 출력된 명령(`--accept-loss`)을 실행하면 되돌립니다. 서비스를 멈춘 뒤 다시 비교하며, 그 사이 기록이나 설정이 바뀌었으면 되돌리지 않고 새 목록으로 다시 묻습니다. 도중에 멈춘 되돌리기를 이어서 할 때도 같습니다. 처음 확인한 목록에 없는 기록이 있으면 그 기록만 목록으로 보여 주고, 확인을 받은 뒤에 이어서 합니다. 앞선 버전의 도구가 시작한 되돌리기는 무엇을 물었는지 적지 않으므로, 이어서 할 때 되돌리면 사라질 기록을 모두 다시 보여 줍니다. 새 버전의 데이터는 `.after-upgrade-`가 붙은 폴더에 남습니다. 되돌린 데이터와 합치는 도구는 없으므로 필요한 판정은 현장 기록과 직접 대조하고, 대조를 마칠 때까지 이 폴더를 지우지 마십시오.

**불합격 기록이 `.after-upgrade-` 폴더에만 있을 때.** 앞선 버전의 도구로 이어서 되돌렸거나 목록 파일을 잃었다면, 목록에 없는 불합격이 이 폴더에만 남아 있을 수 있습니다. 라인 입력을 열기 전에 다음 순서로 찾아 다시 판정하십시오.

1. 라인 입력을 닫아 둡니다. 도구가 마지막에 출력한 폴더를 `aside`에 지정합니다. 판정 기록은 프로젝트마다 `projects/프로젝트_ID/v2/line-decisions.sqlite`에 있습니다.
2. 다음 명령은 사람이 불합격으로 판정한 기록 가운데 되돌린 데이터에는 불합격으로 남아 있지 않은 것을 적습니다. 두 데이터를 읽기만 합니다.

   ```bash
   aside=되돌리기가_출력한_폴더
   .team-backend/bin/python - "$aside" "$MV_DATA" <<'PY'
   from contextlib import closing
   import json, sqlite3, sys
   from pathlib import Path

   def rejects(ledger):
       found = {}
       if ledger.is_file():
           with closing(sqlite3.connect(ledger.resolve().as_uri() + "?mode=ro", uri=True)) as db:
               for key, body in db.execute("select id, body from decisions"):
                   try:
                       body = json.loads(body)
                   except ValueError:
                       print(f"읽을 수 없는 기록 · {ledger} · {key}")
                       continue
                   if body.get("humanVerdict") == "NG":
                       found[key] = body.get("name") or ""
       return found

   aside, live = map(Path, sys.argv[1:])
   for ledger in sorted(aside.glob("projects/*/v2/line-decisions.sqlite")):
       known = rejects(live / ledger.relative_to(aside))
       for key, name in sorted(rejects(ledger).items()):
           if key not in known:
               inspection, _, photo = key.rpartition("-")
               print(f"프로젝트 {ledger.parts[-3]} · 검사 {inspection} · 사진 번호 {photo} · {name}")
   PY
   ```

3. 출력된 줄마다 현장 기록과 그 뒤의 처리(출하, 재작업)를 대조합니다. 그 부품이 이미 합격으로 넘어갔다면 부품부터 찾으십시오.
4. 서비스가 실행 중인 이전 버전의 화면에서 그 프로젝트의 검사와 사진 번호를 열어 다시 `불합격`으로 판정합니다. 데이터베이스 파일을 직접 고치거나 복사하지 마십시오. 화면에서 판정해야 통보와 판정별 사본도 함께 바뀝니다. 되돌린 데이터에 그 검사가 없으면 부품을 다시 검사하십시오.
5. 2단계의 명령을 다시 실행해 출력이 없는지 확인한 뒤 라인 입력을 엽니다. 다시 검사한 부품은 번호가 달라 계속 출력되므로 직접 대조하십시오.

이 순서는 지금 유효한 불합격을 되살립니다. 처음 판정한 시각과 사람의 기록까지 되살리지는 않으므로 이 폴더를 보관하십시오.

되돌린 뒤에는 같은 목록을 다시 할 일로 출력하고 설치 체크아웃의 `.upgrade-returns` 폴더에 파일로 남깁니다. `합격` 폴더에서 뺀 사본은 옮긴 곳과 함께, 빼지 못한 사본은 까닭과 함께 적습니다. 빼지 못했거나 `합격` 폴더에 없는 사본이 있으면 라인 입력을 열기 전에 할 일을 출력의 마지막 줄에 다시 적습니다. 되돌리면 폐기한 라인 키가 다시 통하고 해제한 운영 모델이 다시 자동 합격을 줄 수 있으므로, **라인 입력을 열기 전에** 이 파일의 항목을 다시 처리하십시오. 모든 사용자는 다시 로그인해야 합니다. 검사 출력 사본은 `관리 → 저장 공간`에서 보관 기한을 다시 저장할 때까지 기한으로 지우지 않습니다. 이 확인을 모르는 이전 버전으로 되돌리면 그 버전의 규칙을 따르므로, 라인 입력을 열기 전에 보관 기한을 확인하십시오.

사본은 새 버전의 시작을 확인한 뒤 14일이 지나면 지웁니다. 데이터 폴더의 사본은 예약 백업을 쓰지 않아도 서비스가 한 시간마다 확인해 지웁니다. 서비스는 설치 체크아웃에 쓸 수 없으므로 `.team-previous`의 이전 실행 환경은 다음 예약 백업이나 다음 업그레이드가 지웁니다. 서비스 환경 파일의 `MV_KEEP_PREVIOUS_DAYS`로 기간을 바꿀 수 있습니다. 사본이 있는 동안에는 삭제한 사진의 디스크 공간이 바로 늘지 않습니다. 먼저 지우려면 `deploy/upgrade --discard-previous "$PWD"`를 실행하십시오. 서버의 첫 시작이 오래 걸리는 설치는 응답을 기다리는 시간(초)을 `MV_UPGRADE_START_WAIT`로 늘릴 수 있습니다. 기본값은 300초이며, 그동안 서버 프로세스가 살아 있으면 최대 30분까지 더 기다립니다. `0`이면 기다리지 않으며, 시작했다고 알리지 않고 시작을 요청했다고만 출력합니다.

되돌리기 전에 `합격` 폴더를 사용하는 작업을 멈추십시오. 되돌릴 판정과 사본 위치가 다르거나 복사한 폴더를 확인할 수 없으면 도구가 출력한 목록을 읽으십시오. 옮기지 못한 사본은 원본과 되돌린 판정 기록을 대조해 직접 정리하십시오. 확인을 마치기 전에는 사본으로 출하를 결정하지 마십시오.

**사본의 보관 기간이 지났을 때.** 같은 명령이 업그레이드 전 백업의 목록과 각 백업으로 되돌리는 명령을 출력하고 끝납니다(종료 코드 1). 그 명령은 `--from-backup 백업_파일_이름`이 붙은 같은 명령입니다. 서비스를 멈추지 않고 백업에서 사본을 다시 만든 뒤, 되돌리면 사라질 목록과 다음에 실행할 명령을 출력합니다(종료 코드 3). 그 뒤는 위와 같습니다. 사본을 만들기 전에 다음을 확인하며, 하나라도 맞지 않으면 아무것도 바꾸지 않습니다.

- 백업 파일을 끝까지 읽을 수 있고 백업을 풀 공간이 있어야 합니다. 백업에 기록된 수량과 해시를 복원할 때와 같이 대조합니다.
- 되돌아갈 버전은 백업이 정합니다. 백업한 데이터를 쓰던 제품이 되돌아갈 버전보다 새로우면 복원할 때와 같이 거부합니다. 이전 버전의 실행 환경은 사본에 없으므로 되돌릴 때 새로 설치합니다. `uv`, Node.js와 인터넷 연결 또는 오프라인 묶음이 필요하고 그만큼 오래 멈춥니다.
- HTTPS 인증서와 개인 키는 백업할 때의 짝으로 되돌립니다. 백업에는 개인 키가 없으므로 지금 데이터 폴더에서 가져옵니다. **백업한 뒤 인증서를 바꿨으면** 이전 개인 키가 없어 거부합니다. 백업할 때 쓰던 개인 키를 안내된 위치에 다시 두거나, 지금 쓰는 인증서와 개인 키를 함께 유지하려면 `--from-backup 백업_파일_이름` 뒤에 `--keep-current-certificate`를 붙여 실행하십시오. 데이터 폴더 밖에 둔 인증서와 개인 키는 바꾸지 않습니다.

이 명령은 설치 체크아웃의 `.team-backend/bin/python`으로 실행합니다. 이 파일이 없거나 실행되지 않으면 서비스를 멈추고 지금 체크아웃된 버전의 실행 환경을 먼저 다시 설치한 뒤, 서비스를 시작하지 말고 `--from-backup` 명령을 실행하십시오. `MV_DEVICE`와 선택 구성(`MV_ENABLE_…`)은 이 설치와 같은 값이어야 합니다. 설치할 때의 선택은 `.team-backend/.installed-options` 파일에 있으므로 아래 명령은 폴더를 지우기 전에 이 파일을 읽어 그대로 다시 설치합니다. 파일이 없으면 폴더를 지우지 않고 멈춥니다. 그때는 설치할 때 지정한 장치(`cpu` 또는 `cuda`)와 선택 구성을 확인해 직접 지정하십시오. `.team-backend`에는 설치한 프로그램과 설치 옵션, 데이터 폴더 경로가 있습니다. 폴더를 지우면 이전 경로 기록도 사라지므로 다시 설치하기 전에 데이터 디스크와 `MV_DATA`를 확인하십시오. `deploy/install-runtime tensorrt`나 `deploy/install-runtime openvino`로 추가한 가속 실행 환경도 이 폴더에 있어 함께 지워지며 `deploy/install`은 다시 설치하지 않습니다. 쓰던 설치라면 다시 설치한 뒤 같은 명령을 한 번 더 실행하십시오.

먼저 실행 환경을 확인합니다.

```bash
.team-backend/bin/python -c 'import backend.team_restore' && echo "실행 환경 정상"
```

첫 명령이 **실패한 경우에만** 다음 명령을 실행하십시오. 설치 옵션을 읽고 기존 서버 실행 환경을 지운 뒤 다시 설치합니다.

```bash
deploy/teamctl stop &&
IFS=: read -r device anomaly obb ocr_train enhancement ocr ocr_server < .team-backend/.installed-options &&
echo "학습 장치 $device · 선택 구성 $anomaly $obb $ocr_train $enhancement $ocr $ocr_server" &&
rm -rf .team-backend &&
MV_DATA="$MV_DATA" MV_DEVICE="$device" MV_ENABLE_ANOMALY="$anomaly" MV_ENABLE_RFDETR_OBB="$obb" \
    MV_ENABLE_OCR_TRAIN="$ocr_train" MV_ENABLE_ENHANCEMENT="$enhancement" MV_ENABLE_OCR="$ocr" \
    MV_ENABLE_OCR_SERVER="$ocr_server" deploy/install
```

메일 암호와 사내 계정 클라이언트 암호 파일, `secrets` 폴더도 지금 데이터 폴더에서 가져옵니다. 도우미 키와 판정 통보 주소는 어느 백업에도 없으므로 되돌린 뒤 화면에서 다시 저장하고, `승인 대기` 경로를 다시 승인하고, 위 복구 절차에 따라 실시간 검사를 다시 시작하십시오. 도구가 할 일을 되돌리기 전과 후에 출력합니다.

**중간에 멈췄을 때.** 멈춘 되돌리기를 이어서 하기 전에 목록을 보여 줄 때는 서비스를 멈추지 않으므로, 실행 중인 버전을 적지 않고 되돌리기가 아직 끝나지 않았다는 것과 끝날 때까지 라인 입력을 열지 말라는 안내만 적습니다. 새 버전이 고쳐 쓴 파일이 있으면 업그레이드 전 백업에 그 파일이 모두 있는지 서비스를 멈추기 전에 확인합니다. 이전에 쓰던 브랜치가 없거나 다른 작업 폴더에서 쓰이고 있으면 이전 커밋으로 되돌리고, 브랜치로 바꾸는 명령을 출력합니다. 서비스를 멈춘 뒤 코드와 데이터를 바꾸기 전에 멈추면 새 버전을 다시 시작합니다. 바꾸기 시작한 뒤에 멈추면 멈춘 이유와 다시 실행할 명령을 출력합니다. 이때는 서비스를 시작하지 말고 원인을 고친 뒤 그 명령을 실행하십시오. 이미 되돌린 부분은 그대로 두고 이어서 합니다. 어느 경우든 마지막 줄에 실행 중인 버전을 적고, 없거나 확인하지 못했으면 라인이 모든 부품을 재검으로 보내야 한다고 적습니다.

프로젝트별 디스크 사용량은 다음과 같이 확인할 수 있습니다. 디렉터리 이름 끝의 ID를 프로젝트와 대조하십시오. 공용 캐시·썸네일·외부 검사 사본은 프로젝트별 수치에 포함되지 않으므로 따로 확인하십시오.

```bash
find "$MV_DATA/projects" -mindepth 1 -maxdepth 1 -type d -exec du -sh -- {} + | sort -h
du -sh -- "$MV_DATA"
df -h -- "$MV_DATA"
```

#### 확인할 수 없는 되돌리기용 사본

업그레이드나 되돌리기가 `되돌리기용 사본이 있지만 이 도구로는 확인할 수 없습니다`를 출력하고 끝나면 `$MV_DATA/.before-upgrade`에 사본이 있지만, 사본을 만들 때 적는 확인 정보(`.team-previous/seal.json`)가 없는 것입니다. 배포하지 않은 중간 버전의 도구가 만든 사본이거나 확인 정보가 지워진 경우입니다. 도구는 확인할 수 없는 프로그램을 실행하지 않으며 아무것도 바꾸지 않습니다. 사본에 들어 있는 `tools/upgrade`도 직접 실행하지 마십시오. 그 도구는 사본을 만든 뒤에 남은 불합격을 보여 주지 않고 운영 데이터에서 뺄 수 있습니다.

1. 라인 입력을 닫고 지금 상태를 확인합니다. 마지막 명령은 해당하는 파일이 없으면 오류를 출력합니다.

   ```bash
   git rev-parse HEAD
   git status --porcelain
   deploy/teamctl is-active
   grep -Eo '"(phase|previous|next|keptAt)": "[^"]*"' "$MV_DATA/.before-upgrade/return.json"
   ls -ld "$MV_DATA"/.after-upgrade-* "$MV_DATA/.team-restore-incomplete"
   ```

2. 다음 두 경우에는 운영 데이터가 가장 새로운 기록이며 옮겨지지 않았습니다. 3단계로 진행하십시오. 하나라도 다르거나 확실하지 않으면 4단계로 진행하십시오.
   - **바꾸기 전에 멈춘 업그레이드.** `phase`가 `switching`이고, 설치된 커밋이 `previous`와 같고, `git status`의 출력이 없습니다. `.team-restore-incomplete`가 없고, `keptAt` 뒤에 만들어진 `.after-upgrade-` 폴더도 없습니다.
   - **끝난 업그레이드.** `phase`가 `opened`이고, 설치된 커밋이 `next`와 같고, `git status`의 출력이 없습니다. `.team-restore-incomplete`가 없고, `keptAt` 뒤에 만들어진 `.after-upgrade-` 폴더도 없습니다.
3. 운영 데이터는 그대로 두고 사본만 데이터 폴더 밖으로 옮깁니다. 먼저 6절의 방법으로 지금 데이터를 백업하십시오. 사본은 지우지 않습니다.

   ```bash
   aside="$(dirname "$MV_DATA")/before-upgrade-$(date +%Y%m%d-%H%M%S)"
   deploy/teamctl stop &&
   mkdir -m 700 -- "$aside" &&
   mv -- "$MV_DATA/.before-upgrade" "$aside/" &&
   { [ ! -e .team-previous ] || mv -- .team-previous "$aside/"; } &&
   deploy/teamctl start
   ```

   `/health`의 `revision`이 설치된 커밋과 같은지, 멈춘 뒤에 남긴 판정(특히 불합격)이 화면에 그대로 있는지 확인하십시오. 그다음 업그레이드를 다시 실행하거나 라인 입력을 엽니다. 끝난 업그레이드를 되돌려야 하면 `--return`이 업그레이드 전 백업으로 되돌리는 명령을 출력합니다. 업그레이드를 마치고 기록을 대조할 때까지 옮긴 폴더를 지우지 마십시오.
4. 코드나 데이터의 일부가 이미 바뀌었을 수 있습니다. `deploy/teamctl stop`으로 서비스를 멈추고 다시 시작하지 마십시오. 라인은 모든 부품을 재검으로 보내십시오.
   1. 데이터 폴더와 설치 체크아웃의 `.team-previous`를 `cp -a`로 다른 디스크에 통째로 복사합니다. 이후 작업에서 원래 폴더와 이 복사본을 고치거나 지우지 마십시오.
   2. `previous`의 버전을 새 체크아웃에 준비하고, `$MV_DATA/backups`의 업그레이드 전 백업을 [복구](#복구) 절차로 **새 데이터 폴더**에 복원합니다.
   3. 백업 뒤의 불합격은 원래 데이터 폴더, `.before-upgrade/data`와 `.after-upgrade-` 폴더에 나뉘어 있을 수 있습니다. 위의 “불합격 기록이 `.after-upgrade-` 폴더에만 있을 때”의 명령에서 `aside`를 각 폴더로, `MV_DATA`를 새 데이터 폴더로 지정해 폴더마다 실행하십시오.
   4. 출력된 불합격을 같은 절의 순서대로 새 서비스에서 다시 판정하고, 현장 기록과 대조한 뒤에만 라인 입력을 엽니다.

### 제거

먼저 6절의 수동 백업을 만들고 백업 파일을 서버 밖으로 옮기십시오. 그 뒤 체크아웃에서 `deploy/uninstall`을 실행하면 이 체크아웃을 실행하는 사용자 서비스와 예약 백업 타이머를 멈추고 등록을 지운 뒤, 실행 환경(`.team-*`), 웹 빌드와 웹 패키지를 지웁니다. 데이터 폴더(프로젝트, 모델, 판정 기록, 계정, 인증서, 백업)와 서비스 환경 파일, 체크아웃 폴더는 남기고 그 사실을 출력합니다. 데이터까지 지우려면 `deploy/uninstall --purge-data`를 실행하고, 확인을 위해 데이터 폴더 경로를 그대로 입력하십시오. 같은 데이터 폴더를 쓰는 서버가 아직 실행 중이면 아무것도 지우지 않고 멈춥니다. linger를 켰다면 시스템 관리자가 `sudo loginctl disable-linger <서비스계정>`으로 끕니다.

## 7. 설치 확인

서비스 계정에서 체크아웃 버전, 서비스 실행 상태와 HTTPS 상태 주소를 확인하십시오. 다음은 기본 localhost 시험 설치의 명령입니다.

```bash
git rev-parse HEAD
deploy/teamctl is-active
deploy/teamctl check-boot
curl --fail --cacert "$MV_DATA/tls/server.crt" https://localhost:8443/health
curl --fail --cacert "$MV_DATA/tls/server.crt" -o /dev/null https://localhost:8443/
df -h -- "$MV_DATA"
```

`check-boot`는 유닛 영구 활성화를 확인할 수 없으면 `boot_unit_disabled`, 로그인 전 사용자 관리자 시작을 확인할 수 없으면 `boot_linger_unconfirmed` 경고를 출력하고 종료 코드 1을 반환합니다.

브라우저로 최초 관리자 로그인, 구성원 추가와 그 구성원의 첫 로그인(임시 비밀번호를 새 비밀번호로 바꾸는 화면이 먼저 나옵니다), 생성한 시험 사진의 분류 학습·검사 결과 확인, 로그아웃을 실행하십시오. 사용자 서비스 재시작 후 기존 프로젝트, 모델 결과 및 GPU 설정을 확인하십시오. 합성 사진 시험은 제품의 동작과 설치 상태를 확인하는 절차입니다.

설치 점검용 Chromium 스크립트는 `web/e2e-team/rehearsal.spec.ts`에 있습니다. 전용 시험 설치에서만 실행하십시오. 스크립트는 시험용 관리자, 물리 GPU 선택, 등록 폴더 및 시작·중지·재시작 명령이 설정된 임시 서버를 사용하며, 시험 프로젝트와 계정을 남기고 학습 중 서비스를 재시작합니다.

예행 설치와 학습 작업을 모두 종료한 뒤 주 설치의 학습을 시작하십시오. 서버 한 대에 검사 서버 설치 하나를 운영하며 여러 설치의 GPU 공유는 지원하지 않습니다. 설치 점검과 서비스 시작은 다른 실행 중 설치를 감지할 수 있으면 경고합니다. 같은 네트워크 이름공간에서 현재 버전이 공개한 상태를 사용합니다.

시험 설치에는 1절의 CUDA 구성과 `MV_ENABLE_ANOMALY=1`이 필요합니다. 이상 탐지와 패치 모델의 카탈로그에는 이 선택 엔진 및 승인된 가중치가 필요합니다. 전용 체크아웃에서 운영 설치와 다른 절대 경로로 `MV_DATA`를 지정하십시오. 예행에서 설치기가 구성한 엔진과 가중치를 쓰려면 실행 환경에서 기존 `MODU_ANOMALY_PYTHON` 및 `MODU_ANOMALY_WEIGHTS` 경로 재정의를 해제하십시오. 이미 계정이 있는 시험 데이터를 사용할 때에는 그 서비스를 먼저 중지하고 6절에 따라 백업하십시오.

준비할 것은 아래와 같고, 첫 설치가 만들어 주는 것은 없습니다.

1. **자격 증명.** `$MV_DATA/admin-password`(권한 600)에 관리자 비밀번호 한 줄을 직접 만드십시오. 시험 관리자 비밀번호를 쓰고, 운영 설치에는 두지 마십시오. 시험이 끝나면 지웁니다. 업그레이드 아카이브는 이 파일을 제외합니다.
2. **입력 폴더.** 데이터 폴더와 같은 상위 경로에 시험용 입력 폴더 `${MV_DATA}-incoming`을 만들고 관리 → 서버 폴더에서 이름 `시험 입력`으로 등록합니다. 허용 경로(`MODU_INSPECTION_ROOTS`)에 이 폴더가 들어 있어야 합니다.
3. **재시작 명령.** 시험 유닛을 쓰는 경우 `install -m 700 deploy/teamctl "$MV_DATA/teamctl"`로 예제를 복사하고 스크립트를 실행하는 셸에 시험 유닛 이름을 `MV_TEAM_UNIT`으로 지정하십시오. 사용자 유닛 없이 실행하는 경우에는 `$MV_DATA/teamctl`을 시험 프로세스 전용 실행 파일로 준비하십시오. 브라우저 시험은 이 파일의 `restart`를 호출합니다. 이 명령은 자신이 시작한 시험 프로세스에 SIGTERM을 보내 종료를 기다리고, 기존 HTTPS 주소와 같은 실행 환경으로 다시 시작해야 합니다.
4. **브라우저.** 스크립트는 Playwright의 Chromium을 씁니다. `deploy/install`의 웹 패키지 설치(`npm ci`)는 브라우저 실행 파일을 받지 않으므로, 시험을 실행할 계정에서 한 번 `cd web && npx playwright install chromium`을 실행하십시오. 인터넷이 필요하며 `~/.cache/ms-playwright`에 수백 MiB가 쌓입니다. 시스템 라이브러리가 없으면 `npx playwright install-deps chromium`이 필요하고 이는 시스템 관리자 권한이 있어야 합니다. 인터넷이 막힌 서버는 다른 서버에서 받은 캐시 디렉터리를 복사해 `PLAYWRIGHT_BROWSERS_PATH`로 지정하십시오. 시험용 인증서를 쓰는 서버의 HTTPS 오류는 스크립트 설정이 무시하며 다른 용도에는 쓰지 않습니다.

2절의 localhost 예제를 사용하되 기존 서비스와 다른 빈 포트를 고르십시오. `--host 127.0.0.1`을 유지하고 `--port`, `--origin`, `MV_TEAM_URL`의 포트를 일치시키십시오. 시험 서버 실행 환경에서 `nvidia-smi`로 승인된 유휴 GPU의 물리 번호와 UUID를 확인하십시오. 선택한 장치 한 장의 UUID를 `CUDA_VISIBLE_DEVICES`에 설정하고, 체크아웃에서 아래 명령이 `True 1`을 출력하는지 확인하십시오. 이 환경으로 시험 서버를 시작하고 재시작할 때도 같은 설정을 적용하십시오.

```bash
.team-engine/bin/python -c 'import torch; print(torch.cuda.is_available(), torch.cuda.device_count())'
```

예를 들어 시험 포트가 18454이고 승인된 물리 GPU 번호가 0인 경우 아래와 같이 실행하십시오.

```bash
cd web
MV_TEAM_URL=https://localhost:18454 MV_TEAM_GPU_INDEX=0 \
  MV_TEAM_REHEARSAL_DIR="$MV_DATA" \
  npx playwright test -c playwright.team.config.ts rehearsal.spec.ts
```

스크립트가 만든 구성원은 첫 로그인에서 임시 비밀번호를 바꾼 뒤 진행합니다. 최초 관리자는 설치에서 직접 정한 비밀번호이므로 `admin-password`로 바로 로그인합니다. 계정 보안 확인(`accounts.spec.ts`: 약한 비밀번호 거절, 임시 비밀번호 변경, 계정 메뉴의 비밀번호 변경, 로그인이 끝난 뒤 저장되지 않은 작업 알림과 같은 화면 복귀)은 같은 설정에 `MV_TEAM_TEST_PASSWORD`(시험 관리자 비밀번호)를 주고 `accounts.spec.ts`로 실행합니다. 시험 계정이 남으므로 전용 시험 설치에서만 실행하십시오.

`MV_TEAM_GPU_INDEX`는 사용이 승인된 물리 GPU 번호입니다. 설치된 GPU가 없는 CPU 서비스에서는 GPU 부분의 확인이 의미가 없으므로 이 스크립트로 GPU 학습을 시험하지 마십시오.

사용자 유닛 없이 시험했다면 시험 프로세스와 학습 작업의 종료를 확인한 뒤 6절의 수동 백업과 새 폴더 복원을 실행하십시오. `check-boot`는 시험용 유닛 이름으로 실행하십시오. 유닛을 등록하지 않은 경우 `boot_unit_disabled`가 예상되며, 계정의 linger가 꺼져 있으면 `boot_linger_unconfirmed`도 출력됩니다.

### 설치본 연기 시험

개발 서버에서 문서의 설치 명령이 만든 제품을 처음부터 끝까지 확인하는 시험입니다. 병합 조건이며([시험 순서](rebuild/test-baseline.md)), 운영 서버에서는 실행하지 마십시오. 아래 검출·분할 사전 학습 파일 두 개를 둔 폴더 경로를 `weights_dir`에 지정하십시오.

```bash
scripts/rebuild/installed_smoke.sh --pretrained "$weights_dir"
```

작업 트리(커밋하지 않은 변경 포함)를 새 폴더에 복사해 `deploy/install`로 설치하고(관리자 비밀번호는 임의로 만든 권한 600 파일에서 표준 입력으로), 서비스 환경처럼 개발 환경 변수가 없는 상태로 `deploy/run`을 루프백의 빈 포트와 자체 데이터 폴더로 시작합니다. 양품/불량, 종류 분류, 검출, 분할, 이상 탐지마다 사진 가져오기 → 짧은 학습 → 평가 → 운영 모델 지정 → 검사 → 현장 보고서를 진행하고, 검출·분할은 관리자 화면과 같은 경로로 사전 학습 파일을 올려 승인한 뒤 그 파일에서 학습이 시작되었는지 확인합니다. GPU 서버에서는 판정이 GPU에서 실행되는지도 확인합니다. 끝나면 서비스를 멈추고 남은 학습 프로세스가 없는지 본 뒤 폴더를 지웁니다. 하나라도 실패하면 종료 코드가 1이고 폴더를 남깁니다. `--device cpu`는 CPU 설치를, `--only goodbad,detection`은 일부 방식만, `--keep`은 폴더 보존을, `--measure-folder <사진 폴더>`는 그 사진의 서버 폴더 검사 시간 측정을 더합니다. 설치에 약 1분, 다섯 방식에 GPU 서버에서 약 5분이 걸립니다.

### 관리자 API 설치 시험

분할 생성 사진 시험은 시연 GPU 메모리 접수 범위에 맞춰 입력 256·배치 2로 실행합니다. 시험 데이터 경로에 `admin-password`와 신뢰할 인증서 `tls/server.crt`가 이미 있는 시연 설치에서 실행합니다. 스크립트는 생성 사진으로 임시 프로젝트를 만들고 판정 이후 그 프로젝트만 삭제합니다. 비밀번호는 TLS 로그인 요청 안에서만 사용합니다. 출력에는 의도적으로 낮은 에포크의 결과가 표시되므로 품질 판정에는 [실사진 기록](STATUS.md#자동-합격의-기준과-실제-작업량)을 사용하십시오.

```bash
.team-backend/bin/python -m scripts.rebuild.team_demo_smoke https://vision.example.internal:8443 "$MV_DATA"
```

## 검출·분할 사전학습 가중치

검출·분할 사전 학습 파일은 제품에 들어 있지 않으며, 관리자의 승인 기록이 없으면 학습에 쓰지 않습니다. 서버 관리자는 검토한 파일의 전체 SHA-256과 라이선스·승인 근거를 기록하십시오. `deploy/register-pretrained <SHA-256> --licence-note "<라이선스 및 승인 근거>"`는 설치 파일의 해시를 대조한 뒤 승인 기록을 저장합니다. DINOv3 파일은 소유자의 DINOv3 라이선스 검토가 끝난 뒤에만 등록할 수 있습니다. 그 전까지 검출과 분할은 시범 운영 범위에서 제외합니다. 이 설치 명령은 아래 지원 레시피의 파일을 등록합니다.

기본 설치 위치는 `$MV_DATA/state/getitune-weights`입니다. 별도 위치를 사용하면 서비스 환경 파일의 `PRETRAINED_WEIGHTS_CACHE_DIR`에 절대 경로를 지정하고 서비스를 재시작하십시오. 파일은 제품에 포함되지 않으며 서버가 자동으로 받지 않습니다. 관리자가 아래 공식 배포처에서 직접 받고, 배포 안내와 사용 조건을 읽은 뒤 등록합니다. `관리 → 사전 학습 파일` 화면도 같은 주소와 조건, 받는 명령을 SHA-256 옆에 보입니다.

| 용도 · 파일 | 공식 배포처(받는 주소) | 배포 안내 · 사용 조건 | SHA-256 |
|---|---|---|---|
| 불량 위치 검출 · `yolox_tiny_8x8.pth` (YOLOX-Tiny, COCO 학습) | OpenVINO Training Extensions 저장소: `https://storage.openvinotoolkit.org/repositories/openvino_training_extensions/models/object_detection/v2/yolox_tiny_8x8.pth` | [OpenVINO Training Extensions](https://github.com/open-edge-platform/training_extensions) · 원본 YOLOX 코드 [Apache-2.0](https://github.com/Megvii-BaseDetection/YOLOX/blob/main/LICENSE). 이 파일 자체의 이용 허락은 게시되지 않았습니다 | `4ff3b67e005a6356a5794f5fbc42b133e077aa30ddcb0449b2153cfd953a0030` |
| 불량 영역 분할 · `mscan_t_20230227-119e8c9f.pth` (SegNeXt-T 백본, ImageNet-1K 학습) | OpenMMLab 다운로드 서버: `https://download.openmmlab.com/mmsegmentation/v0.5/pretrain/segnext/mscan_t_20230227-119e8c9f.pth` | [MMSegmentation SegNeXt](https://github.com/open-mmlab/mmsegmentation/tree/main/projects/segnext) · [Apache-2.0](https://github.com/open-mmlab/mmsegmentation/blob/main/LICENSE). 백본 파일 자체의 이용 허락은 따로 게시되지 않았습니다 | `119e8c9f4479cb5ed7906c26adc3c9fe722d5c5fff63651549669bff941d11c4` |

두 파일 모두 학습 데이터(COCO, ImageNet-1K)의 이용 조건이 함께 따라올 수 있으므로 상업 현장에 쓰기 전에 법률 검토가 필요합니다. 인터넷이 되는 컴퓨터에서 받아 해시를 확인하고 서버의 설치 위치로 옮긴 뒤 등록하십시오.

```bash
curl -fL -o yolox_tiny_8x8.pth https://storage.openvinotoolkit.org/repositories/openvino_training_extensions/models/object_detection/v2/yolox_tiny_8x8.pth
curl -fL -o mscan_t_20230227-119e8c9f.pth https://download.openmmlab.com/mmsegmentation/v0.5/pretrain/segnext/mscan_t_20230227-119e8c9f.pth
sha256sum -c - <<'EOF'
4ff3b67e005a6356a5794f5fbc42b133e077aa30ddcb0449b2153cfd953a0030  yolox_tiny_8x8.pth
119e8c9f4479cb5ed7906c26adc3c9fe722d5c5fff63651549669bff941d11c4  mscan_t_20230227-119e8c9f.pth
EOF
dest="${PRETRAINED_WEIGHTS_CACHE_DIR:-$MV_DATA/state/getitune-weights}"
install -d -m 700 "$dest"
install -m 600 yolox_tiny_8x8.pth mscan_t_20230227-119e8c9f.pth "$dest/"
deploy/register-pretrained 4ff3b67e005a6356a5794f5fbc42b133e077aa30ddcb0449b2153cfd953a0030 --licence-note "<라이선스 및 승인 근거>"
deploy/register-pretrained 119e8c9f4479cb5ed7906c26adc3c9fe722d5c5fff63651549669bff941d11c4 --licence-note "<라이선스 및 승인 근거>"
```

선택 엔진의 RF-DETR 회전 박스 가중치(`$MV_DATA/weights/rfdetr/LibreRFDETRn-obb.pt`)도 같은 규칙을 따릅니다. 승인 기록이 없거나 파일의 해시가 다르면 운영에 지정할 수 없는 모델임을 확인한 뒤에만 학습을 시작할 수 있습니다. 이 파일은 서버에서 지정한 위치에 설치하십시오. [이용 조건](STATUS.md#가중치-이용-조건)을 검토한 뒤 `관리 → 사전 학습 파일` 화면이나 아래 명령으로 등록하십시오. 승인한 뒤에는 이미 학습한 모델도 다시 학습하지 않고 지정할 수 있습니다. 다만 모델 기록에 `initialWeightsSha256`이 없는 이전 버전의 회전 박스 모델은 다시 학습해야 합니다. 파일을 다른 위치에 두었다면 서비스와 같은 `MODU_RFDETR_OBB_WEIGHTS`를 지정하고 명령을 실행하십시오.

```bash
deploy/register-pretrained 3d259462916d07ec32c0c777eae8f48986497df625e8830070e80ab4fb1bccf2 --licence-note "<라이선스 및 승인 근거>"
```

서버 관리자는 `관리 → 사전 학습 파일`에서 파일을 브라우저로 올리고(8 MB씩 나누어 보내며 끊기면 이어 올림) 라이선스·승인 근거를 적어 승인할 수도 있습니다. 서버는 전체 SHA-256이 승인 대상과 같을 때만 설치합니다. 위처럼 설치 폴더에 직접 복사한 파일은 같은 화면의 `서버에 직접 복사한 파일 승인`이나 위 등록 명령으로 승인합니다. 화면에 `불량 위치 검출용 · YOLOX-Tiny`와 `영역 분할용 · SegNeXt-T (MSCAN-T)`가 `승인됨`으로 표시되는지 확인하십시오. 운영자가 사용 승인을 받은 파일을 `PRETRAINED_WEIGHTS_CACHE_DIR`로 지정한 디렉터리에 설치하십시오. 두 파일 이름과 SHA-256은 [가중치 이용 조건](STATUS.md#가중치-이용-조건)에 있습니다. 서버 실행 환경에서 `MODU_GETITUNE_PRETRAINED=0`을 지정하면 설치한 파일도 사용하지 않습니다. 모델 기록의 초기화 방식과 해시로 실제 사용 여부를 확인하십시오.
