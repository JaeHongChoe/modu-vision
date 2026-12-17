<div align="center">

<img src="assets/logo.png" width="112" height="112" alt="Modu Vision 로고" />

# Modu Vision (모두의 비전)

**제조 현장의 외관 검사를 위한 자체 호스팅 비전 검사 서버**

팀이 사진을 모아 이름표를 붙이고, 검사 모델을 학습하고, 결과를 확인한 뒤, 사람이 지정한 모델로 검사합니다. 사용자는 브라우저로 접속합니다.

[![Linux 전체 회귀](https://github.com/JaeHongChoe/modu-vision/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/JaeHongChoe/modu-vision/actions/workflows/ci.yml)
[![Node.js 24](https://img.shields.io/badge/Node.js-24-339933)](web/package.json)
[![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB)](CONTRIBUTING.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[제품 개요](#제품-개요) · [현재 상태와 한계](#현재-상태와-한계) · [설치와 첫 실행](#설치와-첫-실행) · [작업 흐름](#작업-흐름) · [설치 및 운영 안내](docs/deploy.md) · [사용 설명서](docs/manual/README.md)

</div>

## 제품 개요

모두비전은 Linux 서버 한 대에 설치하는 팀용 검사 도구입니다. 백엔드(Python)가 빌드된 웹 화면과 API를 하나의 HTTPS 주소로 제공하고, 구성원은 브라우저로 접속합니다. 사진, 이름표, 모델, 검사 기록은 서버의 데이터 폴더에 보관합니다.

- **사진에서 모델까지.** 사진을 올리고 이름표(양품·불량, 박스, 마스크)를 붙인 뒤 서버에서 모델을 학습하고 검증·시험 사진으로 결과를 확인합니다.
- **사람이 확인하는 검사.** 사람이 지정한 운영 모델 하나로 폴더 검사, 실시간 검사, 라인 판정을 실행합니다. 모델이 확신하지 못하거나 처리하지 못한 사진은 합격으로 내보내지 않고 재검으로 사람에게 넘깁니다.
- **현장 연결.** 카메라 수집기와 PLC 게이트웨이(`integrations/`)가 라인의 사진을 서버로 보내고 판정을 PLC에 씁니다.
- **기록.** 판정과 사람의 확정은 결정 기록에 남고, 서명 웹훅과 메일로 알릴 수 있습니다.

| 사용자 | 하는 일 | 설명서 |
| --- | --- | --- |
| 서버 관리자 | 서버 설치, 계정과 역할, 서버 폴더, GPU와 사전 학습 파일, 라인 키, 백업·복구·업그레이드 | [관리자](docs/manual/administrator.md) |
| 품질 담당자 | 프로젝트를 만들고 검사 유형과 이름표 기준을 정하고, 학습 결과를 검토하며, 자동 합격 기준을 설정합니다. 운영 모델 지정은 운영 권한이 있는 프로젝트 소유자 또는 서버 관리자가 합니다. | [품질 담당자](docs/manual/quality.md), [자동 합격](docs/manual/auto-pass.md) |
| 검사 작업자 | 재검 대기 사진을 열어 판정하고 필요하면 되돌립니다. | [검사 작업자](docs/manual/inspector.md) |
| 라벨러 | 사진에 이름표, 박스, 마스크를 붙입니다. | [이름표 기준](docs/manual/labelling-guide.md) |

![오늘 화면: 이름표 확인 대기, 이어하기, 새 검사 유형 선택](docs/manual/images/today.png)

## 화면 미리 보기

아래 화면은 제품에 포함된 샘플 프로젝트와 데모 자료로 찍은 것입니다. 실제 현장 자료가 아닙니다.

| | |
| --- | --- |
| **오늘** — 확인할 일과 이어할 프로젝트, 새 검사 시작<br><img src="docs/manual/images/today.png" alt="오늘 화면: 이름표 확인 대기, 이어할 프로젝트, 검사 유형 선택" width="420" /> | **사진과 이름표** — 불량 위치에 박스를 그리고 확인<br><img src="docs/manual/images/boxes.png" alt="사진과 이름표 화면: 부품 사진 위에 불량 박스를 그리는 편집기" width="420" /> |
| **학습** — 서버에서 학습하고 진행 상황과 남은 시간을 표시<br><img src="docs/manual/images/train-running.png" alt="학습 화면: 사진 정리, 장치 준비, 모델 학습, 검증 단계와 남은 시간" width="420" /> | **결과 확인** — 놓치거나 잘못 검출한 사진을 따로 모아 표시<br><img src="docs/manual/images/result-mistakes.png" alt="결과 확인 화면: 놓친 불량과 잘못 검출한 사진 목록" width="420" /> |
| **재검** — 모델이 확신하지 못한 사진을 사람이 합격·불합격으로 확정<br><img src="docs/manual/images/review-needed.png" alt="재검 화면: 모델 판단과 재검 사유, 합격 확정과 불합격 확정 단추" width="420" /> | **운영 추이** — 검사 장수, 확정분 수율, 재검률<br><img src="docs/manual/images/trends.png" alt="운영 추이 화면: 날짜별 검사 장수와 판정, 수율과 재검률 그래프" width="420" /> |

## 현재 상태와 한계

현재 **0.1.0 개발 버전**입니다. 기능 구현과 자동 검사, 실제 데이터와 장비에서의 확인은 구분됩니다. 확인 범위와 근거는 [제품 상태](docs/STATUS.md)와 [가능한 범위와 한계](docs/manual/limits.md)를 따릅니다.

- **실제 카메라와 PLC로 시운전하지 않았습니다.** 라인 연결은 개발 서버의 시뮬레이터(PLC, 가상 GigE 카메라, RTSP 서버)로만 확인했습니다. 실물 PLC, 실제 카메라, 배출기, MES를 통한 시운전은 아직 없습니다.
- **Windows 라인 PC는 아직 지원하지 않습니다.** 카메라 수집기와 PLC 게이트웨이는 Linux x86_64(Python 3.13)용입니다.
- **서버는 Linux(Ubuntu 22.04 x86_64)에서 시험했습니다.** Windows와 macOS에는 서버 설치 경로가 없습니다.
- **화면 문구와 설명서는 한국어만 제공합니다.**
- **자동 출하는 검증하지 않았습니다.** 실제 사이트와 제품의 독립 표본으로 놓친 불량과 재검 처리량, 승인 책임, 통신 실패 시 수동 대체를 확인한 파일럿이 없습니다. 자동 합격은 기본으로 보류됩니다.
- **모델 품질은 자료마다 크게 다릅니다.** 검출·분할 모델 평가에서 불량 재검 95%, 양품 재검 절감 30%, 위치 적중 70%를 모든 시드에서 함께 충족한 설정은 없었습니다. 실제 부품에서 현장 판정에 쓸 수 있는 품질은 부품과 조건마다 따로 확인해야 합니다.
- **실제 GPT 공급자와의 왕복과 자유 요청 품질은 확인하지 않았습니다.** 개인별 ChatGPT 로그인(개인 구독 연결)도 실계정으로 확인하지 않았습니다. 도우미는 모의 공급자로 승인·권한·데이터 경계를 확인했습니다.
- **외부 전달용 오프라인 설치 묶음은 승인되지 않았습니다.** 라이선스 검토가 끝나지 않았습니다. 내부 설치 시험과 외부 전달 승인은 별개입니다.
- **사전 학습 파일은 제품에 포함하지 않고 자동으로 내려받지도 않습니다.** 검출·분할의 사전 학습 파일은 관리자가 서버에 등록합니다. 파일이 없으면 처음부터 학습하며, 그 모델은 자동 합격을 열 수 없습니다.

## 설치와 첫 실행

**준비.** Ubuntu 22.04 x86_64, 전용 일반 계정(root 아님), Git, OpenSSL, curl, tar, flock, systemd 사용자 서비스 관리자, [uv](https://docs.astral.sh/uv/getting-started/installation/), Node.js 24.x(npm 포함), 여유 공간 50 GiB 이상이 필요합니다. 설치 중에는 의존성을 내려받을 네트워크가 필요합니다. 인터넷이 없는 서버는 [오프라인 설치 묶음 안내](docs/rebuild/offline-delivery.md#현장-운영자)를 따릅니다. GPU 학습은 설치할 때 `MV_DEVICE=cuda`를 지정하며 NVIDIA 드라이버가 필요합니다. 지정하지 않으면 CPU 학습 환경이 설치됩니다.

서비스 계정에서 저장소를 받고 `deploy/check-prerequisites`로 준비 상태를 확인한 뒤(아무것도 내려받거나 바꾸지 않습니다) `deploy/install`로 설치합니다. 설치의 마지막 단계에서 첫 관리자 비밀번호를 터미널에 입력합니다. 서버는 `deploy/run`으로 시작하며 HTTPS 인증서와 키가 필요합니다. 이미 TLS를 처리하는 역방향 프록시가 있으면 `--behind-proxy`를 씁니다.

```bash
git clone <저장소 주소> modu-vision
cd modu-vision
export MV_DATA="$HOME/.local/share/modu-team"   # 데이터 폴더
export MV_ADMIN=admin                           # 첫 관리자의 로그인 아이디
deploy/check-prerequisites
deploy/install
deploy/run --host 0.0.0.0 --port 8443 --origin https://<서버 이름>:8443 \
  --cert "$MV_DATA/tls/server.crt" --key "$MV_DATA/tls/server.key"
```

`--origin`은 브라우저가 접속하는 주소와 정확히 같아야 합니다. 서버 이름이 포함된 인증서(SAN)를 `$MV_DATA/tls/`에 준비하는 방법과 시험용 자체 서명 인증서는 [설치 및 운영 안내](docs/deploy.md)의 2절에 있습니다. 상시 운영에는 `deploy/install-service`가 사용자 서비스와 예약 백업을 등록하고 `deploy/teamctl`이 시작·중지·상태를 다룹니다. 설치 뒤 확인 절차는 같은 문서의 7절을 따릅니다.

**첫 로그인.** 브라우저로 서버 주소에 접속해 첫 관리자로 로그인하고, 계정 메뉴의 `관리` → `사용자`에서 구성원 계정을 만듭니다. 구성원은 임시 비밀번호로 처음 로그인할 때 새 비밀번호를 정합니다. 사내 OpenID Connect 로그인은 설정했을 때만 나타납니다. 역할과 프로젝트 접근은 [관리자 안내](docs/manual/administrator.md)를, 처음 10분의 사용법은 [처음 10분](docs/manual/quick-start.md)을 보십시오. 서버에 샘플이 준비되어 있으면 `오늘` 화면의 `샘플로 시작`으로 연습할 수 있습니다. 화면에서 `F1`을 누르면 현재 화면의 도움말이 열립니다.

선택 엔진(이상 영역 찾기, 문자 읽기, 회전 박스, 화질 개선)은 `MV_ENABLE_*` 설정으로 설치하며, 해당 가중치의 이용 조건은 설치 전에 [제품 상태](docs/STATUS.md#가중치-이용-조건)에서 확인해야 합니다. GPU 판정, 선택 엔진, 포트와 로그, 공유 GPU 관리는 [설치 및 운영 안내](docs/deploy.md)에 있습니다.

## 작업 흐름

사진에서 라인 검사까지의 순서입니다. 화면 위의 여정 막대가 같은 순서를 따릅니다.

```mermaid
flowchart LR
  A[사진 올리기] --> B[이름표·박스·마스크]
  B --> C[서버에서 학습]
  C --> D[결과 확인]
  D --> E[사람이 운영 모델 지정]
  E --> F[폴더·실시간·라인 검사]
  F --> G{모델 판정}
  G -->|확실한 불량| H[불합격]
  G -->|불확실·처리 실패| I["재검: 사람이 확정"]
  G -->|양품 후보| J{자동 합격 열림?}
  J -->|"아니요(기본값)"| I
  J -->|예| K[합격 + 표본 확인]
  I --> L[결정 기록]
  H --> L
  K --> L
  I -.->|고친 사진은 다음 학습에 반영| B
```

| 단계 | 화면 | 하는 일 |
| --- | --- | --- |
| 1 | **오늘** | 재검 확인, 이름표 확인, 이어할 프로젝트를 봅니다. `새 검사`에서 검사 유형을 고르고 프로젝트를 만듭니다. |
| 2 | **사진과 이름표** | 폴더 단위로 사진을 올립니다. 이름표, 박스, 마스크를 붙이고 중복 사진과 이름표 불균형을 자동 점검합니다. COCO, YOLO, Pascal VOC, LabelMe 형식의 기존 이름표를 미리 보고 가져올 수 있습니다. |
| 3 | **학습** | `학습 시작`으로 서버에서 학습합니다. 학습 곡선을 보고 중지할 수 있으며, 학습을 시작한 뒤 고친 사진은 다음 학습부터 반영됩니다. |
| 4 | **결과 확인** | 학습할 때 고정한 검증·시험 사진의 결과와 오판정 사진을 봅니다. 새 사진 한 장을 판정해 보고 보고서를 A4로 인쇄하거나 PDF로 저장합니다. |
| 5 | **운영** | 확인 창에서 운영 모델을 지정합니다. `검사`에서 폴더 검사와 실시간 감시를 시작하고, `모델`에서 지정 이력과 모델 패키지(ONNX)를, `기록`에서 결정 기록을 봅니다. |
| 6 | **라인 연결** | 라인 PC의 카메라 수집기와 PLC 게이트웨이가 부품마다 사진을 서버에 보내 판정을 받습니다. |

![운영 현황: 운영 모델, 자동 합격 보류 상태, 입력](docs/manual/images/operate.png)

### 검사 유형과 학습 가능한 모델

| 검사 유형 | 필요한 정답 | 서버 카탈로그의 학습 모델 |
| --- | --- | --- |
| 양품/불량 분류, 종류 분류 | 사진별 이름표 | 빠른 분류(고정 특징), EfficientNet-B0, EfficientNet-B3 |
| 불량 위치 검출 | 불량 박스 | YOLOX-Tiny, YOLOX-S |
| 불량 영역 분할 | 불량 윤곽 마스크 | SegNeXt-T, SegNeXt-S |
| 실험용 | 양품 사진 또는 유형별 정답 | 양품 사진으로 이상 영역 찾기(PatchCore 계열, PaDiM, FastFlow, STFPM, Reverse Distillation, Dinomaly), 원본 패치 모델, 문자 읽기, 회전 박스 검출, 화질 개선·사진 복원 |

두 이름표만 있고 학습 사진이 5,195장 이하이며 엔진과 허용된 ResNet-18 파일이 있으면 분류는 빠른 분류를 기본으로 씁니다. 실험용 유형은 설치에 따라 목록이 다르고 이상 영역 찾기와 회전 박스(RF-DETR)는 CUDA 설치가 필요합니다. 실험용 모델은 자동 합격을 보류하며 사람이 결과를 확인하는 용도입니다. 모델별 입력 조건과 한계는 [품질 담당자 안내](docs/manual/quality.md)와 [한계](docs/manual/limits.md)를, 사전 학습 파일의 출처와 이용 조건은 [제품 상태](docs/STATUS.md#가중치-이용-조건)와 [모델 라이선스 표](docs/model-license-matrix.md)를 보십시오.

### 재검과 판정의 안전장치

- **불확실하면 사람이 봅니다.** 판정은 합격, 불합격, 재검입니다. 처리하지 못한 사진은 합격으로 확정할 수 없고, 판독 중에 운영 모델이 바뀌면 합격 후보는 재검으로 넘어갑니다. 라인에서는 통신 단절, 시간 초과, 사진 없음, 사진 두 장, 알 수 없는 응답이 모두 재검입니다.
- **운영 모델은 사람이 지정합니다.** 저절로 바뀌지 않고, 검증에서 불량을 놓쳤거나 비교할 검증 불량이 없는 모델은 경고와 필수 사유를 거칩니다. 지정 이력은 추가만 됩니다. 지정한 적이 없는 모델로는 실시간 검사와 라인 판정을 시작하지 않습니다.
- **자동 합격은 기본으로 보류됩니다.** 보류 중에는 양품 후보도 사람이 확인합니다. 열리려면 지정 모델과 합격선 단위로 현장에서 확인한 근거가 목표 미검률(기본 5%)을 통계적으로 만족해야 합니다. 놓친 불량이 0건이어도 기본 설정에서는 독립 불량 97묶음이 필요합니다. 저장 평가의 기본 요건은 비교한 불량 30장 이상, 놓친 불량 0장입니다.
- **열린 뒤에도 표본을 확인합니다.** 무작위 표본 확인(기본 5%)을 유지하며, 확인 기한(기본 24시간)을 넘기거나 놓친 불량이 확인되면 다시 보류합니다.
- **독립 실행 패키지는 합격시키지 않습니다.** 서버 없이 쓰도록 내보낸 모델 패키지는 서버 원장을 조회할 수 없어 합격 후보를 항상 재검으로 보냅니다.

기준과 설정은 [자동 합격이 열리기까지](docs/manual/auto-pass.md)와 [검사 작업자 안내](docs/manual/inspector.md)에 있습니다.

## 라인 연결

라인 PC에서 두 프로그램이 실행됩니다. **카메라 수집기**는 부품마다 사진 한 장을 받아 스풀 폴더에 두고, **PLC 게이트웨이**는 PLC와 통신하며 사진을 프로젝트별 라인 키로 서버에 보내고 결과를 PLC에 씁니다. 두 프로그램은 판정하지 않습니다. 합격은 지정한 운영 모델이 그 부품의 사진을 검사해 합격으로 판정했을 때만 PLC에 나갑니다.

```mermaid
flowchart LR
  subgraph LINE["라인 PC"]
    CAM[카메라] --> COL[카메라 수집기]
    COL --> SP[(스풀 폴더)]
    SP --> GW[PLC 게이트웨이]
  end
  PLC[PLC] <-->|트리거·판정 결과| GW
  GW -->|"사진 + 라인 키 (HTTPS)"| SRV["팀 서버: 운영 모델 판정"]
  SRV -->|합격·불합격·재검| GW
  SRV --> BR["브라우저: 재검·기록·추이"]
```

| 구분 | 지원 |
| --- | --- |
| 라인 PC | Linux x86_64, glibc 2.34 이상, Python 3.13 |
| PLC | Modbus TCP, OPC UA, MELSEC MC 3E, LS ELECTRIC XGT FEnet, EtherNet/IP(명시적 메시지와 암시적 I/O) |
| 카메라 | GenICam(GigE Vision, USB3 Vision), RTSP, ONVIF(주소 조회), UVC |

`integrations/`에는 수집기(`collector/`), 게이트웨이(`gateway/`)와 점검 명령, Python SDK(`python/`), .NET 8 클래스 라이브러리(`dotnet/`), C++ 예제(`cpp/`), 시뮬레이터 기반 시험(`tests/`)이 있습니다. 설치, 주소표, 점검 명령, 오류 코드는 [라인 연결 설명서](docs/manual/line-connection.md)와 [integrations/README.md](integrations/README.md)를 따릅니다. 위의 한계대로 실물 장비로 확인한 항목은 없으며, 현장에서 확인할 항목은 설명서의 9절에 있습니다.

## 백업, 복구, 업그레이드

- **백업.** 서버를 멈춘 상태에서 `MV_DATA=<데이터 폴더> deploy/backup <아카이브 파일>`을 실행합니다. 서비스 정지와 재시작을 맡기려면 `--stop-service`를 씁니다. `deploy/install-service`가 매일 예약 백업(`deploy/backup-scheduled`)을 등록하며, 최신 7개를 보존합니다. 시범 운영에는 예약 백업 활성화가 필요하며 `deploy/teamctl check-boot`가 확인합니다.
- **복구.** 같은 버전의 코드를 준비한 서버에서 존재하지 않는 새 데이터 폴더를 지정해 `MV_DATA=<새 폴더> deploy/restore <아카이브 파일>`을 실행합니다. 프로젝트별 사진·이름표·모델·판정 수와 모델 파일 해시를 백업 시점과 대조하고, 불일치가 있으면 오류로 끝납니다. 복원본에서는 실시간 검사가 자동으로 재개되지 않습니다.
- **업그레이드.** 점검 시간을 정하고 라인 입력을 멈춘 뒤 `MV_DATA=<데이터 폴더> deploy/upgrade <체크아웃> <teamctl 경로> <커밋>`을 실행합니다. 서비스를 멈추고 백업한 뒤 대상 커밋을 설치합니다. 실패하면 서비스는 중지된 채 남으며, 되돌리는 순서는 [설치 및 운영 안내](docs/deploy.md)의 6절에 있습니다.
- **제거.** `deploy/uninstall`은 실행 환경만 지우고 데이터 폴더는 남깁니다.

백업 아카이브에는 TLS 키와 도우미 키가 들어 있을 수 있으므로 권한을 제한하고 서버 밖에 사본을 보관하십시오.

## 도우미

팀 로그인으로 접속한 사용자는 머리글의 말풍선 단추로 도우미 패널을 열어, 사진 가져오기, 학습, 검사 등 서버가 지원하는 일부 프로젝트 작업을 말로 요청할 수 있습니다. 도구 호출을 지원하지 않는 연결에서는 설명만 합니다. 도우미는 요청한 사용자의 권한 안에서만 동작하며, 설정 변경, 삭제, 역할 변경, 검사 중지 같은 작업은 대상과 영향을 보여 주는 승인 카드에서 사람이 승인해야 실행됩니다. 사진 파일은 공급자에게 보내지 않으며, 파일명은 관리자가 허용한 경우에만 보냅니다.

서버 관리자가 `관리` → `도우미 설정`에서 공급자를 연결해야 도우미 단추가 나타납니다. 공급자는 회사 API 키로 쓰는 외부 공급자 또는 사내 서버의 OpenAI 호환 모델입니다. 외부 공급자는 요청과 작업 결과의 요약을 외부로 보내므로 사내 규정이 허용할 때만 쓰십시오. 설정은 [관리자 안내의 도우미 공급자](docs/manual/administrator.md#9-도우미-공급자), 사용법은 [품질 담당자 안내의 도우미](docs/manual/quality.md#도우미), 서버 동작은 [서버 도우미 연결](docs/rebuild/assistant-server.md)을 보십시오.

## 저장소 구조

| 경로 | 내용 |
| --- | --- |
| `web/` | 브라우저 화면(React, TypeScript, Vite). 화면 문구는 `web/src/messages*.ts`. [web/README.md](web/README.md) |
| `backend/` | 팀 서버(Python, FastAPI). 진입점 `backend/team_server.py`, API `backend/api/v2/`, 학습·평가 엔진 `backend/engine/`, 시험 `backend/tests/` |
| `deploy/` | 설치, 실행, 서비스 등록, 백업, 복구, 업그레이드 스크립트와 systemd 유닛 |
| `integrations/` | 라인 연결: 카메라 수집기, PLC 게이트웨이, Python·.NET·C++ 클라이언트 |
| `docs/` | 서버 운영 안내 `deploy.md`, 사용 설명서 `manual/`, 설계와 검증 기록 `rebuild/`, 제품 상태 `STATUS.md` |
| `scripts/` | 개발·검증 도구. 서버 시험 스크립트는 `scripts/rebuild/` |
| `research/`, `docs/research/` | 연구 기록과 실험 코드. 서버·웹 제품에 포함되지 않습니다. [연구 요약](docs/research/README.md) |
| `src/`, `build/`, `package.json` | 이전 데스크톱 앱(아래) |

## 개발 검사

변경한 영역의 검사를 먼저 실행합니다. 화면은 Node.js 24, 백엔드는 Python 3.13이 필요합니다(**Python**: 3.13, **Node.js**: 24).

**화면(`web/`).** 기본 실행은 서버 없이 메모리의 가짜 데이터로 화면을 확인합니다.

```bash
cd web
npm ci
npm run typecheck
npm run lint
npm test
npm run build
```

`npm run test:e2e`는 빌드한 화면을 Playwright로 시험하며 Chromium이 필요합니다(`npx playwright install chromium`). `npm run test:e2e:http`는 실제 백엔드를 띄워 걸으며 `MV_E2E_PYTHON`이 필요합니다. 구조와 나머지 명령은 [web/README.md](web/README.md)에 있습니다.

**백엔드(`backend/`).** CI와 같은 CPU 잠금 파일로 환경을 만들고 바꾼 영역의 시험을 실행합니다.

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes --only-binary=:all: -r build/ci/requirements-ubuntu-py313-cpu.lock
python -m pytest backend/tests/test_team_server.py -q
```

전체 백엔드 시험은 여덟 조각으로 나누어 실행합니다. `VISION_AI_PYTHON`과 `TMPDIR`을 지정하고, 루트 Node 패키지를 한 번 설치해야 합니다(`ELECTRON_SKIP_BINARY_DOWNLOAD=1 npm ci`). 설치된 제품을 처음부터 끝까지 확인하는 연기 시험은 운영 서버에서는 실행하지 마십시오.

```bash
bash scripts/rebuild/run_backend_tests.sh
scripts/rebuild/installed_smoke.sh --pretrained <두 사전 학습 파일이 있는 폴더>
```

백엔드 요청·응답 모델을 바꾸면 `python scripts/generate_api_types.py`와 `python scripts/generate_web_api_types.py`로 생성 파일을 갱신합니다. 기준선과 환경은 [백엔드 전체 회귀 기준선](docs/rebuild/test-baseline.md), 설치본 연기 시험은 [설치 및 운영 안내](docs/deploy.md)의 7절, PR 절차와 CI는 [기여 안내](CONTRIBUTING.md)를 보십시오.

## 이전 데스크톱 앱

저장소에는 이전 제품인 데스크톱 스튜디오의 코드가 남아 있습니다. `src/`의 Electron 앱과 `build/`의 패키징 설정, 루트 `package.json`의 `npm run dev`와 `npm run web` 등이 해당합니다. [제품 상태](docs/STATUS.md)는 Electron을 이전 제품 경로로 구분하며, 현재 제품은 위에서 설명한 팀 서버입니다. 이 앱의 설치본 서명·배포와 실제 장비 확인은 이 문서의 범위 밖입니다. 개발 명령은 [기여 안내](CONTRIBUTING.md)와 [Windows 소스 실행 안내](docs/quickstart-windows.md), [로컬 브라우저 안내](docs/local-browser.md)에 남아 있습니다.

## 문서

| 문서 | 내용 |
| --- | --- |
| [사용 설명서](docs/manual/README.md) | 역할별 사용법, 용어집, 촬영·이름표 기준, 보고서 |
| [처음 10분](docs/manual/quick-start.md) | 로그인부터 첫 학습과 결과 읽기까지 |
| [설치 및 운영 안내](docs/deploy.md) | 설치, HTTPS, 서비스, GPU, 백업·복구·업그레이드, 설치 확인 |
| [제품 상태](docs/STATUS.md) | 확인한 범위, 확인하지 않은 항목, 가중치 이용 조건 |
| [가능한 범위와 한계](docs/manual/limits.md) | 실험용 기능과 현장 도입 전 확인 사항 |
| [시범 운영 안내](docs/manual/pilot.md) | 감독 시범의 범위와 약속하지 않는 것 |
| [라인 연결](docs/manual/line-connection.md) | 수집기·게이트웨이 설치와 PLC 연결 |
| [API 계약](docs/rebuild/api-v2.md) | 서버 REST API |
| [모델 라이선스 표](docs/model-license-matrix.md) | 사전 학습·파생 모델과 가중치 배포 조건 |
| [문제 해결](docs/troubleshooting.md) | 오류 재현과 진단 자료 |

## 기여와 라이선스

버그 제보와 변경 제안은 [Issues](https://github.com/JaeHongChoe/modu-vision/issues), 코드 기여는 [기여 안내](CONTRIBUTING.md)를 이용하십시오. 보안 문제 제보 방법은 [SECURITY.md](SECURITY.md)에 있습니다.

프로젝트 코드는 [MIT License](LICENSE)를 따릅니다. 외부 라이브러리와 모델 가중치에는 각각의 조건이 적용됩니다. 사전 학습 모델과 파생 모델의 이용·재배포 조건은 [모델 라이선스 표](docs/model-license-matrix.md)와 [외부 구성 요소 고지](THIRD_PARTY_NOTICES.md)를 확인하십시오.

이전 데스크톱 앱의 다각형 편집에 사용한 Label Studio 유래 코드에는 [Apache-2.0 라이선스](third_party/label-studio/LICENSE)와 [NOTICE](third_party/label-studio/NOTICE)가 적용됩니다. 고정 출처와 변경 범위는 [provenance](third_party/label-studio/provenance.json)에 기록되어 있습니다.
