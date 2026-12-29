# 모두비전 오프라인 설치와 인수

개발 서버에서 릴리스 커밋으로 묶음을 준비하고, 고객 서버에는 검사 자료와 분리된 매체로 전달합니다. 설치 도구는 Ubuntu x86_64에서 네트워크를 사용하지 않고 내장 CPython 3.13 환경을 구성합니다. 브라우저에는 묶음에 포함한 웹 빌드를 제공합니다. 프로젝트·계정·TLS 키를 담는 데이터 디렉터리는 설치 경로와 분리합니다.

## 배포 담당자

`deploy/offline`이 들어 있는 배포 커밋에서 실행합니다. 개발 서버에서는 지정된 출력 디렉터리를 사용합니다. 준비 단계는 공식 레지스트리와 소스에 접속합니다.

```bash
deploy/offline/build HEAD "$MV_DATA/offline-bundles" \
  --prove --weights anomaly --weights ocr --weights ocr-server \
  --weights rfdetr --weights enhancement
```

기본 묶음은 백엔드와 GetiTune 엔진의 CPU·CUDA 13.0 환경, Anomalib·OCR 학습·RF-DETR 환경의 wheel을 포함합니다. `--cpu-only`는 CUDA·Anomalib·RF-DETR 환경을 제외합니다. 가중치는 선택한 것만 내려받습니다. OCR 학습에는 모바일 OCR 묶음이 필요합니다. 화질 개선 옵션은 `deploy/enhancement.txt`에 해시로 고정한 Kornia 배포본으로 환경을 만들고 설치 중 RealESRNet을 ONNX로 변환합니다. GetiTune은 사전학습 없이 구성합니다. 데스크톱 공용 잠금 파일의 Ultralytics 계열 배포본과 DINOv3 가중치는 포함하지 않습니다.

`--prove`는 설치별로 사용자 및 네트워크 네임스페이스를 만들고 외부 IP 접속이 거절되는지 확인합니다. CPU 시험은 같은 네임스페이스의 루프백만 활성화해 관리자 초기화, TLS 응답과 SIGTERM 종료를 확인합니다. Docker가 사용자에게 열려 있으면 CPU와 GPU의 OCI 빌드를 시도합니다. 라이선스 판정에 걸린 결과와 기술 검증용 디렉터리는 고객용으로 발행하지 않습니다. SBOM 보고서와 빌드 로그를 내부 검토에 사용합니다.

배포 승인 후에는 완성한 `tar.gz`의 SHA-256을 신뢰할 수 있는 별도 경로로 고객에게 전달합니다. 묶음에 기록된 해시는 무결성을 검사합니다. 공급자를 확인하는 기준은 별도로 받은 아카이브 해시입니다.

## 현장 운영자

Ubuntu 기본 Bash·Python 3 및 glibc 외에 `libgl1`, `libglib2.0-0`, `libgomp1`을 설치한 표준 이미지가 필요합니다. Python 패키지 레지스트리, npm, 시스템 Python 3.13은 현장 설치에 필요하지 않습니다. CPU 장치에서 CUDA 전용 설치 옵션을 주거나, 추출 뒤 파일이 추가·삭제·변경되거나, 대상 디렉터리가 이미 존재하면 설치를 거절합니다. 새 버전은 별도의 빈 버전 경로에 설치하십시오.

```bash
sha256sum modu-vision-*.tar.gz
tar --same-permissions -xzf modu-vision-COMMIT-SELECTION.tar.gz
export MV_DATA=/srv/vision/team
export MV_TIMEZONE=Asia/Seoul
./modu-vision/install /srv/vision/versions/COMMIT cpu --ocr-training
/srv/vision/versions/COMMIT/deploy/offline/start --host 0.0.0.0 \
  --origin https://vision.factory:8443 \
  --cert "$MV_DATA/tls/server.crt" --key "$MV_DATA/tls/server.key"
```

CUDA를 선택할 때 두 번째 인자는 `cuda`입니다. 선택한 묶음에서 `--anomaly`, `--rfdetr`, `--ocr-training`, `--enhancement`를 필요한 경우 추가합니다. 새 설치는 터미널에서 첫 관리자 비밀번호를 두 번 입력받습니다. 비밀번호를 잊으면 [관리자 비밀번호 복구](../deploy.md#관리자-비밀번호를-잊은-경우) 절차를 따르십시오. 자동으로 설치 폴더만 생성하려면 `--no-init`로 실행하고, 설치 폴더에서 별도로 `deploy/offline/start --init-only`를 실행합니다. 초기화 전에 기존 가중치와 다른 파일을 발견하면 해당 경로를 표시하고 중단합니다. 배포된 가중치의 변경은 승인과 백업을 거쳐 수행하십시오. 외부 API를 사용하는 도우미 연결은 폐쇄망에서 사용할 수 없습니다.

브라우저에서 인증서가 승인된 주소를 열고 관리자 로그인, 프로젝트 생성, 사진 한 장 열기, 선택한 모델의 판정과 학습을 확인합니다. 시운전과 기존 데이터 검증은 [팀 서버 설치 안내](../deploy.md)를 따릅니다.

### 이미 운영 중인 서비스 교체와 복귀

일반 설치 계정의 사용자 서비스 예입니다. 기존 설치와 데이터, 풀어 놓은 묶음, 아직 없는 새 설치 경로, 보관 폴더를 각각 지정하십시오. 보관 폴더는 데이터와 두 설치 경로 밖에 두고 권한을 제한하십시오. 명령마다 성공을 확인하고 실패하면 다음 단계로 넘어가지 마십시오.

1. 라인 입력과 실시간 검사, 학습을 끝내고 진행 중인 백업이 끝날 때까지 기다리십시오. 아래 경로와 시간대는 현장 값으로 바꾸십시오. 기존 설치에 있던 인증서와 키가 다른 경로에 있으면 따로 보관하고 등록할 때 그 경로를 쓰십시오.

```bash
old=/srv/vision/versions/OLD
new=/srv/vision/versions/NEW
bundle=/srv/vision/modu-vision
keep=/srv/vision/before-update
export MV_DATA=/srv/vision/team MV_TIMEZONE=Asia/Seoul
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
config="${XDG_CONFIG_HOME:-$HOME/.config}/modu-team/env"
umask 077
mkdir "$keep"
systemctl --user stop modu-team-backup.timer
systemctl --user is-active modu-team-backup.service
```

2. 백업 서비스가 `inactive`이면 서버를 멈추고 자료를 보관하십시오. 외부 출력 폴더의 합격 사본은 백업에 포함되지 않으므로 따로 보관하십시오.

```bash
systemctl --user disable --now modu-team-backup.timer modu-team.service
"$old/deploy/backup" "$keep/before.tar.gz"
sha256sum "$keep/before.tar.gz" > "$keep/before.sha"
cp -a "$config" "$MV_DATA/tls" "$keep/"
mv "$units"/modu-team{.service,-backup.service,-backup.timer} "$keep/"
systemctl --user daemon-reload
```

3. 같은 `MV_DATA`와 환경 파일을 사용해 새 경로에 설치하고 등록하십시오. 장치와 옵션, 주소·포트는 기존 등록값에 맞추십시오. 비밀번호를 새로 만들라는 안내가 나오면 멈추고 데이터 경로를 확인하십시오.

```bash
"$bundle/install" "$new" cpu
cd "$new"
deploy/install-service --host 0.0.0.0 --port 8443 --origin https://vision.factory:8443 \
  --cert "$MV_DATA/tls/server.crt" --key "$MV_DATA/tls/server.key"
systemctl --user is-active modu-team.service modu-team-backup.timer
```

4. 기존 계정으로 로그인해 운영 모델 번호와 놓친 불량 수, 최근 검사 사진·판정·사본, 통보와 백업 일정을 대조하십시오. 자동 합격 보류 사유를 확인하십시오. 이전 버전이 복사 위치를 기록하지 않은 합격 사본은 판정이 바뀌어도 서버가 옮기지 못합니다. 운영 현황에 나온 폴더와 직접 이름을 바꾼 폴더에서 해당 사본을 재검 폴더로 옮기고 부품을 다시 확인하십시오. 이상이 없으면 이전 설치를 운영 경로에서 빼고 라인 입력을 여십시오. 복귀 기간에는 실행 환경까지 보관하고 기간이 끝난 뒤에만 이전 설치를 삭제하십시오.

```bash
mv "$old" "$keep/retired"
```

**복귀할 때** 라인을 멈추고 새 불합격과 평가표를 별도로 남기십시오. 아래는 4단계까지 마쳤을 때의 예입니다. 이전 설치를 옮기지 않았다면 첫 번째 `mv`는 생략하십시오. 새 자료는 다른 곳에 보존하고 이전 설치의 복원 명령으로 교체 전 자료를 원래 경로에 되살립니다.

```bash
systemctl --user disable --now modu-team-backup.timer modu-team.service
"$new/deploy/backup" "$keep/after.tar.gz"
sha256sum -c "$keep/before.sha"
mv "$keep/retired" "$old"
mv "$MV_DATA" "$keep/after-data"
"$old/deploy/restore" "$keep/before.tar.gz"
mkdir -p "$MV_DATA/tls"
cp -a "$keep/tls/." "$MV_DATA/tls/"
cp -a "$keep/env" "$config"
cp -a "$keep"/modu-team{.service,-backup.service,-backup.timer} "$units/"
systemctl --user daemon-reload
systemctl --user enable --now modu-team.service modu-team-backup.timer
```

다시 로그인해 판정 통보 주소와 도우미 키를 재등록하고 예약 백업을 확인하십시오. 교체 뒤에 남긴 불합격을 다시 반영하고 출력 폴더에서 해당 합격 사본을 치운 뒤 라인을 여십시오.

## 컨테이너 설치

추출한 묶음의 루트에서 이미지를 만듭니다. 이 준비 호스트에서 Ubuntu 기반 이미지와 OS 패키지를 받습니다. 번들로부터 제품을 설치하는 BuildKit 단계에는 네트워크가 차단됩니다. 현장으로 옮길 때는 승인된 이미지의 tar와 SHA-256, Compose 파일, SBOM·고지를 함께 보냅니다. 현장에서는 `docker load -i`와 사전에 설치한 Docker Compose를 사용합니다. Compose 파일을 운영 디렉터리에 `compose.yaml`로 두고 그 경로에서 아래 명령을 실행합니다.

```bash
docker buildx build --platform linux/amd64 --load \
  -f checkout/deploy/offline/Dockerfile --build-arg DEVICE=cpu -t modu-vision:cpu .
docker buildx build --platform linux/amd64 --load \
  -f checkout/deploy/offline/Dockerfile --build-arg DEVICE=cuda \
  --build-arg 'OPTIONS=--anomaly --rfdetr' -t modu-vision:cuda .
docker save -o modu-vision-cpu.tar modu-vision:cpu
docker save -o modu-vision-cuda.tar modu-vision:cuda
```

Compose는 한 데이터 볼륨을 공유합니다. CPU와 GPU 프로필 중 하나만 실행하십시오. 최초에는 `docker compose --profile cpu run --rm cpu --init-only`로 관리자 계정을 만들고, 공급한 인증서와 키를 볼륨의 `tls/server.crt`와 `tls/server.key`에 둡니다. 앱은 UID/GID 10001로 읽고 씁니다. `MV_ORIGIN`에는 실제 브라우저 HTTPS 주소를, `MV_PORT`에는 외부 포트를 지정합니다. `MV_TIMEZONE`에는 현장 시간대를 지정합니다(예: `Asia/Seoul`). Compose 파일과 같은 폴더의 `.env`에 적으십시오. 값이 없으면 `docker compose` 명령이 실행되지 않습니다. GPU 프로필에서는 `MV_GPU_ID`를 승인된 장치 UUID로 지정합니다.

`docker compose --profile cpu up -d`로 시작하고 `docker compose --profile cpu ps`에서 상태를 확인합니다. 컨테이너 상태 검사는 루프백에서 HTTPS와 웹 응답을 확인합니다. 사용자 브라우저에서 인증서 이름과 체인을 추가 확인합니다. `docker compose --profile cpu stop`은 SIGTERM을 전달합니다. 서버는 HTTP 정리를 최대 5초 기다린 뒤 학습 취소를 요청하고 최대 60초 정리합니다. Compose 종료 유예는 90초입니다. 작업 완료 이전의 중단 상태와 재시도는 작업 기록에서 확인하십시오.

### 컨테이너의 백업

백업과 복원에는 컨테이너 안의 `deploy/backup`과 `deploy/restore`를 사용합니다. 데이터 볼륨을 `tar`로 직접 묶은 파일은 백업으로 쓰지 마십시오. 그 파일에는 TLS 개인 키, 로그인 세션, 통보 서명 암호가 들어 있고 사진·모델·판정의 수량과 해시를 비교할 기준이 없습니다.

업그레이드하기 전에 현재 이미지 태그와 Compose 프로젝트 이름을 적어 두고, 서비스를 멈춘 뒤 백업합니다. `docker compose --profile cpu ps -a`에서 종료 상태가 137이거나 로그에 정상 정리가 확인되지 않으면 작업과 데이터 상태를 먼저 확인하십시오. 컨테이너에는 서비스 관리자가 없으므로 `--stop-service`를 붙이지 않습니다. GPU 구성에서는 `cpu`를 모두 `gpu`로 바꿉니다.

```bash
docker compose --profile cpu stop
docker compose --profile cpu run --rm --no-deps -T --entrypoint deploy/backup cpu /data/backups/before-upgrade.tar.gz
docker compose --profile cpu run --rm --no-deps -T --entrypoint cat cpu /data/backups/before-upgrade.tar.gz > before-upgrade.tar.gz
docker compose --profile cpu run --rm --no-deps -T --entrypoint sha256sum cpu /data/backups/before-upgrade.tar.gz
sha256sum before-upgrade.tar.gz
```

마지막 두 줄의 값이 같아야 합니다. 백업 파일에는 계정과 판정 기록이 들어 있으므로 접근을 제한하고 다른 저장 장치에 보관하십시오. TLS 개인 키, 도우미 키, 판정 통보 주소와 서명 암호는 백업에 들어가지 않습니다. 개인 키는 따로 보관하십시오. 외부 등록 검사 폴더도 별도 백업 대상입니다.

같은 프로젝트·볼륨과 `/data` 경로를 유지하고 `MV_CPU_IMAGE` 또는 `MV_GPU_IMAGE`를 새 태그로 바꿔 시작합니다. 신규 이미지에서 로그인·사진·기존 판정을 확인합니다.

### 컨테이너의 복원

복원은 비어 있는 새 볼륨에만 할 수 있습니다. 새 Compose 프로젝트 이름을 지정하면 새 볼륨이 만들어지고 원래 볼륨은 그대로 남습니다. 백업한 이미지와 같은 이미지 태그를 지정하십시오. 비어 있는 볼륨에 복원하는 기능은 이 절차가 들어 있는 배포본의 이미지부터 있습니다.

```bash
docker compose --profile cpu stop
docker compose -p modu-restored --profile cpu run --rm --no-deps -T --entrypoint bash cpu -c 'cat > /tmp/backup.tar.gz && deploy/restore /tmp/backup.tar.gz' < before-upgrade.tar.gz
docker compose -p modu-restored --profile cpu run --rm --no-deps -T --entrypoint bash cpu -c 'umask 077; mkdir -p /data/tls; cat > /data/tls/server.key' < server.key
docker compose -p modu-restored --profile cpu up -d
```

두 번째 명령이 "복원 완료"를 표시한 뒤에 다음 명령을 실행합니다. "복원 보류"를 표시하면 사전 학습 가중치의 승인 기록이 백업에 없다는 뜻입니다. 표시한 모델을 확인하고 지정 해제를 받아들이려면 `deploy/restore --ack-pretrained-removal /tmp/backup.tar.gz`로 바꿔 다시 실행하십시오. `server.key`는 따로 보관한 원래 개인 키입니다.

시작한 뒤에는 다음을 처리합니다.

- 복원 명령이 표시한 백업 시각을 확인합니다. 그 뒤에 내린 판정은 불합격을 포함해 복원한 서버에 없습니다. 판정 통보나 라인 응답을 받는 시스템에 그 뒤의 판정이 남아 있으면 그 판정이 더 새로운 것이므로, 그때부터 판정한 부품은 그 시스템의 기록으로 확인합니다. 입력 폴더를 새 장비로 옮길 때는 그 폴더의 검사를 처음 시작하기 전에 입력 폴더가 있는 볼륨을 연결하고 복사를 마치고, 그 부품의 사진을 입력 폴더 밖으로 옮긴 뒤 시작합니다. 처음 시작할 때 폴더에 이미 들어 있던 사진은 모두 사람의 확인을 기다립니다. 그 뒤에 복사하거나 이름을 바꿔 넣은 사진 파일, 직접 올린 사진, 라인에서 보낸 사진은 새 사진으로 보고 판정과 통보를 하므로, 그 부품의 사진을 다시 넣거나 올리거나 보내지 않습니다.
- 모든 사람이 다시 로그인합니다.
- 운영 현황에 "판정 통보 수신 주소가 복원되지 않았습니다. 주소와 서명 암호를 다시 등록해 주십시오."가 표시된 프로젝트는 통보 주소를 다시 등록합니다. 그때까지 새 통보는 보내지 않고 보관하며, 등록하면 차례로 보냅니다. 복원 뒤에는 전송 번호가 크게 건너뜁니다. 번호가 이어지지 않는 것은 통보가 빠진 것이 아닙니다.
- 관리 → 서버 폴더에서 검사 폴더를 다시 승인하고, 중지된 실시간 검사를 검사 화면에서 다시 시작합니다.

이후의 모든 명령에 `-p modu-restored`를 붙이거나 `COMPOSE_PROJECT_NAME=modu-restored`를 설정합니다. 복원한 서버를 확인하기 전에는 원래 볼륨을 지우지 마십시오.

## 인수 기준과 라이선스

`SBOM.json`은 실제 가상환경에서 읽은 Python 배포 이름·버전·라이선스, wheel 해시, 프로젝트/레지스트리 출처와 Node 설치 자료를 기록합니다. 선택 가중치마다 파일 해시와 게시자의 모델 카드 또는 라이선스를 기록합니다. `notices/WEIGHTS.md`에 [상태 문서의 가중치 표](../STATUS.md#가중치-이용-조건)를 동봉합니다. 구매자에게 전달할 때에는 `notices/NOTICE`, 제품 LICENSE, Python·Node·도구의 LICENSE/NOTICE, 각 모델의 고지와 LibreRFDETR의 LICENSE 및 NOTICE를 보존합니다. 이미지의 Ubuntu·OS 패키지 고지는 이미지 내부에 보존합니다.

허용 목록에 없는 식별자, 메타데이터 미확인, PyAV 및 OpenCV wheel의 네이티브 FFmpeg, GUI OpenCV의 Qt, CUDA 구성 요소는 검토 대상으로 처리됩니다. FFmpeg는 실제 빌드의 LGPL/GPL 구성과 해당 소스 제공 방식, CUDA는 구성요소 별 재배포 목록과 고지를 확인해야 합니다. OpenCV 게시자는 wheel의 FFmpeg에 LGPL 2.1, Linux GUI wheel의 Qt에 LGPL 3을 고지합니다. FFmpeg 소스 배포 조건은 최종 빌드의 구성으로 확인합니다. [FFmpeg 이용 조건](https://ffmpeg.org/legal.html) · [OpenCV wheel 고지](https://github.com/opencv/opencv-python#licensing) · [PyAV 설치 자료](https://pyav.basswood.io/docs/19.0/overview/installation.html) · [CUDA 13.0 EULA](https://docs.nvidia.com/cuda/archive/13.0.0/eula/index.html)

## 플랫폼과 자원

| 플랫폼 | CPU | CUDA |
|---|---|---|
| Ubuntu 22.04 x86_64 | 네트워크 차단 설치와 HTTPS 기동·정상 종료 확인 | CUDA 13.0 환경의 네트워크 차단 설치 확인. 실제 GPU 학습은 별도 시험 |
| Ubuntu 24.04 x86_64 | 미시험 | 미시험 |
| CUDA 12.x와 R580 미만 | CPU 설치 가능 여부는 CUDA와 독립 | 지원 대상 제외 |

CUDA 13.x의 드라이버 계열 최소 조건은 R580입니다. 패키지에는 CUDA 13.0 PyTorch와 별도 버전의 NVIDIA 라이브러리가 함께 있어 실제 사용 경로의 호환성을 확인해야 합니다. 현장 GPU 드라이버·Container Toolkit은 OS 준비 항목입니다. [CUDA 호환성](https://docs.nvidia.com/deploy/cuda-compatibility/latest/minor-version-compatibility.html)

설치 디스크에는 압축본, 풀어 놓은 묶음, 설치 경로와 임시 wheel 압축 풀기 공간이 동시에 필요합니다. 설치 RAM과 학습 RAM은 별개입니다. 현장 학습 메모리는 이미지 해상도, 배치, 엔진, 동시 작업에 따라 달라지며 대표 데이터로 확인합니다. 운영 중에는 프로젝트·모델·보고서와 백업을 위한 별도 여유 공간을 확보하십시오.

아래는 설치 파일과 별개로 계획할 운영 자원입니다. 데이터·배치에 따른 최소 RAM/VRAM은 현장 표본 시험에서 확인합니다. 일반 CUDA 학습은 기존 운영 안내의 학습 접수 메모리 식으로 초기 배치를 정합니다. [운영 용량 기준](../deploy.md#gpu와-선택-엔진을-포함한-설치)

| 옵션 | 주된 추가 자원 |
|---|---|
| CPU 기본 | GPU 불필요. CPU 메모리는 입력 해상도와 동시 요청으로 정합니다. |
| CUDA 기본 | NVIDIA GPU 및 해당 드라이버. 분류·검출과 분할의 메모리 접수 기준은 다릅니다. |
| Anomalib·패치 | 선택 가중치 약 545 MiB. 45MP ViT-B 실험에서는 결함 한 장당 약 1.23 GiB의 특징 임시 파일을 관측했습니다. |
| OCR 모바일 / 서버 | 모델 파일 약 18 MiB / 166 MiB. 기본 판독은 CPU입니다. 두 모델이나 작업을 동시에 실행하는 조건은 미측정입니다. |
| OCR 학습 | 별도 CPU 환경. 글자 크기와 배치별 학습 RAM의 최소치는 미측정입니다. |
| RF-DETR | 가중치 약 116 MiB와 별도 CUDA 환경. 배치·해상도별 VRAM 최소치는 미측정입니다. |
| 화질 개선 | 원본·변환 그래프 약 128 MiB와 별도 CPU 환경. 변환과 실제 고해상도 처리의 RAM은 별도로 확인합니다. |

### 개발 서버 검증 기록

2026-12-02, Ubuntu 22.04.4 x86_64에서 `deploy/offline/build … --prove`를 실행했습니다. 설치 두 차례를 `03474c83`과 `048bf3ea`에서 검증했습니다. 아래 표는 마지막 실행의 수치입니다. 새 사용자·네트워크 네임스페이스 안에서 `1.1.1.1:443` 연결이 `ENETUNREACH`로 거절됐습니다. CPU 기본·OCR 학습·화질 개선을 함께 설치하고 원본 가중치를 ONNX로 변환했습니다. 루프백 HTTPS로 받은 응답과 묶음의 웹 파일이 일치했고, 최초 관리자 초기화와 SIGTERM 후 서버 수명주기 종료를 확인했습니다. 선택한 가중치·설정·고지 파일 15개의 해시와 게시자 표기를 확인했습니다.

| 구성 | 설치 시간 / 최대 RSS | 설치된 Python 환경 디스크 |
|---|---:|---|
| CPU 기본 + OCR 학습 + 화질 개선 | 59.64초 / 826,680 KiB | 백엔드 1.7 GiB, 엔진 2.5 GiB, OCR 학습 1.7 GiB, 화질 개선 1.7 GiB |
| CUDA 기본 + Anomalib + RF-DETR | 82.88초 / 240,028 KiB | 백엔드 5.4 GiB, 엔진 6.9 GiB, Anomalib 7.3 GiB, RF-DETR 7.1 GiB |

위 시간은 wheel을 미리 받은 뒤 묶음 무결성 검사부터 설치와 ONNX 변환까지 측정한 값입니다. 관리자 입력과 서비스 시운전 시간은 제외합니다. 최대 RSS는 설치 프로세스에서 관측된 값입니다. 전체 선택 묶음은 wheelhouse 6.6 GiB, 웹 Node 의존성 172 MiB, 가중치·고지 905 MiB였습니다. 압축본과 전체 묶음을 함께 보관할 경우 초기 작업 공간은 CPU 구성 30 GiB, CUDA 전체 구성 50 GiB부터 계획합니다. 이 값은 데이터와 백업을 제외한 운영 계획치입니다.

첫 실행에서는 CPU 구성 98.34초, CUDA 구성 149.31초가 걸렸습니다. 공용 개발 서버의 부하를 포함한 관측 범위입니다.

### 이번 빌드에서 차단한 항목

`048bf3ea`의 SBOM에는 설치 대상별로 집계한 구성 요소 1,355건과 가중치·설정·고지 파일 15개가 기록됐습니다. 라이선스 검토 항목은 332건이며 패키지 이름 기준 70개입니다. 같은 배포본을 여러 환경에 설치하거나 한 배포본에 검토 사유가 둘이면 각각 기록됩니다. 전체 목록은 `SBOM-048bf3ea8375.3DD0E3v4.json`의 `policy_flags`에 있습니다.

| 분류 | 건수 | 실측에서 검토할 배포본 |
|---|---:|---|
| 영상 네이티브 라이브러리 | 18 | PyAV `av 19.0.2`에 포함된 FFmpeg와 `opencv-python 4.12.0.88 / 4.14.0.94 / 5.1.0.95`, `opencv-python-headless 4.12.0.88 / 4.14.0.94`의 FFmpeg 및 GUI wheel의 Qt |
| CUDA 구성 | 69 | CUDA bindings·pathfinder·toolkit, cuBLAS, CUPTI, NVRTC, CUDA runtime, cuDNN, cuFFT, cuFile, cuRAND, cuSOLVER, cuSPARSE, cuSPARSELt, NCCL, nvJitLink, NVSHMEM, NVTX |
| 허용 목록 및 메타데이터 | 245 | 패키지 선언이 허용 목록 밖이거나 버전·변형을 확정할 수 없는 건. certifi, PyTorch/torchvision의 선언 및 npm 런타임에 포함된 패키지가 포함됩니다. |

설치 환경의 SBOM에서 Ultralytics 계열 또는 DINOv3 배포본이 검출되지 않았습니다. 이번 묶음에 대한 고객용 아카이브 발행은 라이선스 게이트가 차단했습니다.

### 백엔드 회귀

개발 서버 전용 체크아웃 `f03c9381`에서 루트의 `ELECTRON_SKIP_BINARY_DOWNLOAD=1 npm ci`와 웹의 `npm ci`를 실행했습니다. 이후 체크아웃을 동기화하지 않고 `scripts/rebuild/run_backend_tests.sh`로 CPU 전용 8개 샤드를 한 차례 실행했습니다. 전체 5,596건 중 5,513건 통과, 실패 16건, 준비 단계 오류 7건, 건너뜀 60건이었습니다. 실행은 2,967초에 종료 코드 1을 반환했습니다. 준비 오류 7건은 학습 수신증 복구 시험에서 선행 작업이 `completed`에 도달하지 못한 경우입니다. 오프라인 무결성·허용 목록·옵션 거절의 별도 시험 15건은 모두 통과했습니다.

개발 서버의 `data/offline-bundles/full-suite.w0vDeNbS`에 샤드별 로그와 JUnit XML을 보관했습니다.

### 컨테이너 빌드

개발 서버의 Docker 29.1.4와 Compose 5.0.1에서 Compose 설정 검사를 통과했습니다. 같은 묶음에서 BuildKit의 제품 설치 단계에 `--network=none`을 적용했고 CPU·CUDA OCI 내보내기가 모두 완료됐습니다. CPU는 OCR 학습·화질 개선을 포함해 414.95초와 3.3 GiB, CUDA는 Anomalib·RF-DETR·화질 개선을 포함해 1,206.80초와 15 GiB였습니다. 이 시간에는 이미지 내보내기가 포함됩니다. 컨테이너에서 실제 GPU 학습, 활성 작업의 종료, 데이터 백업·복원은 현장 인수 시험 항목입니다. 운영자의 고객 배포 승인 전에는 검증용 OCI 파일을 보관하지 않고 로그를 남깁니다.

`qualification-complete.log`에 설치·라이선스·이미지 내보내기 결과가 있습니다. 빌더는 라이선스 정책에 따라 종료 코드 1을 반환했습니다.
