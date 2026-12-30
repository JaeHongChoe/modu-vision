<div align="center">

<img src="assets/logo.png" width="112" height="112" alt="Modu Vision 로고" />

# Modu Vision (모두의 비전)

**제조 현장의 외관 검사를 위한 자체 호스팅 비전 검사 서버**

팀이 사진을 모아 이름표를 붙이고, 검사 모델을 학습하고, 결과를 확인한 뒤, 사람이 지정한 모델로 검사합니다. 사용자는 브라우저로 접속합니다.

[![전체 회귀](https://github.com/JaeHongChoe/modu-vision/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/JaeHongChoe/modu-vision/actions/workflows/ci.yml)
[![Node.js 24](https://img.shields.io/badge/Node.js-24-339933)](web/package.json)
[![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB)](CONTRIBUTING.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[제품 개요](#제품-개요) · [현재 상태와 한계](#현재-상태와-한계) · [설치와 첫 실행](#설치와-첫-실행) · [작업 흐름](#작업-흐름) · [설치 및 운영 안내](docs/deploy.md) · [사용 설명서](docs/manual/README.md)

</div>

## 제품 개요

모두비전은 공장의 Linux x86_64 서버 한 대에 설치합니다. Windows PC에서는 브라우저로 서버의 HTTPS 주소에 접속합니다. Windows 서버는 제공하지 않으며 개발 계획도 없습니다.

**불량 부품을 합격시켜서는 안 됩니다. 사람이 더 많이 재검하는 것은 감수합니다.** 사진과 판정을 함께 검토하고 생산 조건이 바뀌면 별도 표본으로 다시 확인하십시오.

| 하려는 일 | 안내 |
| --- | --- |
| 사진에 이름표를 붙이고 박스나 마스크 그리기 | [이름표 기준](docs/manual/labelling-guide.md) |
| 모델 학습, 오판정 확인과 운영 모델 지정 | [품질 담당자 안내](docs/manual/quality.md) |
| 검사 사진의 재검과 판정 수정 | [검사 작업자 안내](docs/manual/inspector.md) |
| 서버 폴더, 계정, 백업과 복원 관리 | [관리자 안내](docs/manual/administrator.md) |

![오늘 화면: 이름표 확인 대기, 이어하기, 새 검사 유형 선택](docs/manual/images/today.png)

## 화면 미리 보기

아래 화면은 제품에 포함된 샘플 프로젝트와 데모 자료로 찍은 것입니다. 실제 현장 자료가 아닙니다.

|                                                                                                                                                                                                           |                                                                                                                                                                                        |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **오늘** — 확인할 일과 이어할 프로젝트, 새 검사 시작<br><img src="docs/manual/images/today.png" alt="오늘 화면: 이름표 확인 대기, 이어할 프로젝트, 검사 유형 선택" width="420" />                         | **사진과 이름표** — 불량 위치에 박스를 그리고 확인<br><img src="docs/manual/images/boxes.png" alt="사진과 이름표 화면: 부품 사진 위에 불량 박스를 그리는 편집기" width="420" />        |
| **학습** — 서버에서 학습하고 진행 상황과 남은 시간을 표시<br><img src="docs/manual/images/train-running.png" alt="학습 화면: 사진 정리, 장치 준비, 모델 학습, 검증 단계와 남은 시간" width="420" />       | **결과 확인** — 놓치거나 잘못 검출한 사진을 따로 모아 표시<br><img src="docs/manual/images/result-mistakes.png" alt="결과 확인 화면: 놓친 불량과 잘못 검출한 사진 목록" width="420" /> |
| **재검** — 사람에게 넘긴 사진을 합격·불합격으로 확정<br><img src="docs/manual/images/review-needed.png" alt="재검 화면: 모델 판단과 재검 사유, 합격 확정과 불합격 확정 단추" width="420" /> | **운영 추이** — 검사 장수, 확정분 수율, 재검률<br><img src="docs/manual/images/trends.png" alt="운영 추이 화면: 날짜별 검사 장수와 판정, 수율과 재검률 그래프" width="420" />          |

## 현재 상태와 한계

개발 중인 버전입니다. [제품 상태](docs/STATUS.md)에서 확인 근거와 출시 전 남은 일을, [가능한 범위와 한계](docs/manual/limits.md)에서 현장 인수 조건을 확인하십시오.

- 자동 출하에 필요한 품질은 검증하지 않았습니다. [실사진 평가](docs/rebuild/quality-real-data.md)에서는 검증 시 놓치지 않은 모델도 따로 둔 시험 사진에서 불량을 놓쳤습니다.
- 라인 연결은 모의 장치로 시험했습니다. 실물 카메라, PLC, 배출기, MES와 현장 Windows PC에서 시운전하지 않았습니다.
- [오프라인 설치 묶음](docs/rebuild/offline-delivery.md)의 외부 배포는 [라이선스 검토](docs/rebuild/licence-decisions.md)가 남았습니다.
- **사전 학습 파일은 제품에 포함하지 않으며 기본 설치와 학습은 파일을 내려받지 않습니다.** 관리자가 [선택 엔진을 설치](docs/deploy.md#gpu와-선택-엔진을-포함한-설치)하면 선택한 가중치를 배포처에서 받아 해시를 확인합니다. 검출·분할의 사전 학습 파일은 관리자가 서버에 등록합니다. 파일이 없으면 처음부터 학습하며, 그 모델은 운영 모델로 지정할 수 없습니다.

## 설치와 첫 실행

Ubuntu 22.04와 24.04 x86_64에서 [설치한 서비스](docs/deploy.md)를 시험했습니다. 24.04의 기본 설정에서는 서비스의 폴더 쓰기 제한이 적용되지 않습니다. 전용 일반 계정, Git, OpenSSL, curl, tar, flock, systemd 사용자 서비스 관리자, uv, Node.js 24와 npm, 여유 공간 50 GiB 이상, 패키지 저장소 연결을 준비하십시오. [준비 사항](docs/deploy.md)에서 상세 조건을 확인하십시오.

서비스 계정에서 저장소 주소(`MV_REPOSITORY`), 첫 관리자 로그인 아이디(`MV_ADMIN`), PC에서 쓸 서버 이름 하나(`MV_ADDRESSES`)를 환경 변수로 지정합니다. `deploy/check-prerequisites`에서 실패한 항목을 고친 뒤 `deploy/install`을 실행합니다. 처음 설치할 때 관리자 비밀번호를 입력합니다.

```bash
git clone "$MV_REPOSITORY" modu-vision
cd modu-vision
export MV_DATA="$HOME/.local/share/modu-team"
deploy/check-prerequisites
deploy/install
```

[HTTPS 설정](docs/deploy.md#2-https-및-브라우저-접속)에 따라 서버 이름이 인증서에 들어 있는지 확인하고 인증서와 개인 키를 아래 위치에 준비합니다. `deploy/run`으로 시작합니다.

```bash
deploy/run --host "$MV_ADDRESSES" --port 8443 --origin "https://$MV_ADDRESSES:8443" \
  --cert "$MV_DATA/tls/server.crt" --key "$MV_DATA/tls/server.key"
```

Windows PC에서 `--origin`과 같은 주소를 열고 로그인합니다. `관리` → `사용자`에서 구성원 계정을 만듭니다. [처음 10분](docs/manual/quick-start.md)에 따라 첫 프로젝트를 시작하십시오.
상시 운영에는 설치 마지막에 안내한 `deploy/install-service` 명령을 사용합니다. 여러 주소, 현장 시간대, GPU, 선택 엔진과 서비스 관리는 [설치 및 운영 안내](docs/deploy.md)를 따르십시오.

## 작업 흐름

| 화면 | 하는 일 |
| --- | --- |
| 오늘 | 이어서 할 프로젝트나 재검할 사진을 찾습니다. |
| 사진과 이름표 | 사진을 올리고 이름표와 불량 위치를 확인합니다. |
| 학습 | 사진을 나누고 서버에서 학습합니다. 시작 후 고친 이름표는 다음 학습에 반영합니다. |
| 결과 확인 | 검증·시험 사진에서 놓친 불량과 과검을 확인하고 운영 모델을 지정합니다. |
| 운영 | 폴더를 한 번 검사하거나 실시간 검사를 시작합니다. 재검 사진을 확정하고 결정 기록과 보고서를 확인합니다. |

![운영 현황: 운영 모델, 자동 합격 보류 상태, 입력](docs/manual/images/operate.png)

올린 사진과 일회성 폴더 검사 결과는 사람이 모두 확인합니다. [이번 버전은 자동 합격을 열지 않습니다.](docs/manual/auto-pass.md) 합격 후보는 사람이 확인합니다. 판정별 복사 폴더는 장치의 자동 반출 신호로 쓰지 마십시오.

이번 버전은 라인 연동을 제공하지 않습니다. 서버는 라인 요청을 모두 거절하며(HTTP 403), 라인 PC의 프로그램은 이를 재검으로 처리합니다. [라인 연결 도구](integrations/README.md)는 Linux 또는 Windows 라인 PC에서 씁니다. 수집기가 사진을 저장하고 게이트웨이가 서버에 판정을 요청합니다. [점검과 시운전](docs/manual/line-connection.md)

[도우미](docs/manual/quality.md#도우미)를 연결하면 프로젝트 작업을 요청할 수 있습니다. 외부 전송 범위와 승인할 내용을 먼저 확인하십시오.

## 백업과 복원

서비스를 정지하고 `deploy/backup`으로 백업합니다. 파일과 해시를 따로 보관하고 `deploy/restore`로 새 경로에 복원해 대조하십시오. 버전 교체와 되돌리기에는 새 기록이 사라질 수 있습니다. `deploy/upgrade`를 쓰기 전에 [운영 안내 6절](docs/deploy.md#6-백업복구업그레이드)을 읽으십시오.

## 개발 검사

Linux에서 **Python**: 3.13, **Node.js**: 24를 사용합니다. Git, uv와 해당 Python 및 npm을 준비하고 새로 받은 저장소 루트에서 Bash로 실행하십시오. 팀 서버의 CPU 환경에서는 공용 잠금 파일에서 이전 앱 전용 패키지 두 개를 제외합니다.

```bash
"$(uv python find 3.13)" -m venv .venv
source .venv/bin/activate
awk '/^[^[:space:]#]/ {omit = ($0 ~ /^(ultralytics|ultralytics-thop)==/)} omit == 0' build/ci/requirements-ubuntu-py313-cpu.lock > "$VIRTUAL_ENV/team-cpu.lock"
python -m pip install --require-hashes --only-binary=:all: -r "$VIRTUAL_ENV/team-cpu.lock"
python -m pytest backend/tests/test_team_server.py -q
cd web
npm ci
npm run typecheck
npm run lint
npm test -- --maxWorkers=4
npm run build
cd ..
```

설치된 서비스와 학습 엔진은 별도로 확인합니다. [기여 안내](CONTRIBUTING.md) · [코드와 브라우저 시험](docs/CODE_GUIDE.md) · [전체 문서](docs/README.md)

## 이전 제품 경로

루트의 `npm run dev`와 `npm run web`은 `src/`의 이전 데스크톱 화면을 실행합니다. Electron 앱과 이 로컬 브라우저 경로는 더 이상 개발하지 않습니다. 팀 서버는 `web/`, `backend/`, `integrations/`, `deploy/`에서 개발합니다.

[이전 앱의 수동 Linux 소스 검사](.github/workflows/legacy-ci.yml)는 이전 앱까지 검사하므로 전체 잠금 파일을 씁니다(`python -m pip install --require-hashes --only-binary=:all: -r build/ci/requirements-ubuntu-py313-cpu.lock`).

## 기여와 라이선스

버그 제보와 변경 제안은 [Issues](https://github.com/JaeHongChoe/modu-vision/issues), 코드 기여는 [기여 안내](CONTRIBUTING.md)를 이용하십시오. 보안 문제 제보 방법은 [SECURITY.md](SECURITY.md)에 있습니다.

프로젝트 코드는 [MIT License](LICENSE)를 따릅니다. 외부 라이브러리와 모델 가중치에는 각각의 조건이 적용됩니다. 사전 학습 모델과 파생 모델의 이용·재배포 조건은 [팀 서버 파일 검토표](docs/team-model-licenses.md)와 [외부 구성 요소 고지](THIRD_PARTY_NOTICES.md)를 확인하십시오.

이전 데스크톱 앱의 다각형 편집에 사용한 Label Studio 유래 코드에는 [Apache-2.0 라이선스](third_party/label-studio/LICENSE)와 [NOTICE](third_party/label-studio/NOTICE)가 적용됩니다. 고정 출처와 변경 범위는 [provenance](third_party/label-studio/provenance.json)에 기록되어 있습니다.
