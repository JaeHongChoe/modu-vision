# 기여 안내

제품은 Linux x86_64 한 대에서 운영하는 팀 서버입니다. Windows PC에서는 HTTPS로 접속합니다. Windows 서버를 개발할 계획은 없습니다. 라인 PC의 수집기, 게이트웨이와 점검 도구는 Linux와 Windows용입니다. [설치와 운영](docs/deploy.md) · [현재 확인 범위](docs/STATUS.md)

## 1. Linux에서 시작하기

Git, uv에서 찾을 수 있는 Python 3.13, Node.js 24와 npm이 필요합니다. 검사할 저장소 주소나 로컬 사본 경로를 `MV_REPOSITORY`로 지정합니다. 작업할 브랜치가 기본 브랜치와 다르면 복제 후 해당 브랜치로 전환하십시오.

```bash
git clone "$MV_REPOSITORY" newcomer
cd newcomer
```

[README의 개발 검사](README.md#개발-검사)를 위에서부터 실행하십시오. CPU 패키지는 해시로 고정하고 화면 패키지는 `web/`에서 `npm ci`로 설치합니다. 검사가 끝나면 같은 셸에서 가상환경을 유지하고 저장소 루트에서 계속합니다. 이미 이 절차를 마친 사본은 바로 2절로 갑니다.

## 2. 합성 사진으로 CPU 학습 확인하기

```bash
python scripts/cpu_demo.py
```

공통 백엔드의 기존 학습 API로 두 색을 구별하는 모델을 처음부터 학습합니다. 결과에서 `cpu_demo`가 `completed`인지, `evaluated_split`이 `test`인지, `accuracy`와 모델 파일 목록이 있는지 확인합니다. 임시 폴더에만 기록합니다. 팀 로그인, 별도 학습 엔진의 설치와 생산 부품의 품질은 이 데모로 확인할 수 없습니다.

## 3. 집중 검사

```bash
python -m pytest backend/tests/test_service_s6_07.py scripts/tests/test_publication_audit.py -q
```

위 예는 기여 안내의 명령과 버전, CPU 데모, 공개 파일 점검 도구를 검사합니다. [코드 안내](docs/CODE_GUIDE.md)에서 변경한 기능에 해당하는 서버·화면 검사를 찾아 추가로 실행하십시오. 단위 시험과 실제 브라우저 시험, 설치본 시험은 각각 따로 기록합니다.

## 4. 변경과 검토

- 한 변경에서 하나의 문제를 다룹니다. 재현하는 시험을 먼저 만들고 변경 뒤에는 같은 시험과 영향을 받는 시험을 실행합니다.
- 사용자에게 미치는 영향과 이유를 커밋 본문에 씁니다. 저장소를 포크해 작업 브랜치에서 변경한 뒤 원본의 `main`을 대상으로 PR을 열고 [검토 양식](.github/PULL_REQUEST_TEMPLATE.md)을 채웁니다.
- PR을 열거나 갱신하면 [빠른 검사](.github/workflows/ci-fast.yml)가 형식과 코드 규칙, 단위 시험, 소스와 생성 파일을 확인합니다. [선택 규칙](scripts/ci/related_checks.py)에 따라 변경과 관련된 서버·브라우저 시험을 고르고, 라인 코드가 바뀌면 Linux 연결 시험을 실행합니다. 작업당 제한은 25분입니다. 고른 서버 시험이 그 안에 끝나지 않을 만큼 많으면 하나도 시작하지 않고 작업 요약에 그렇게 적습니다. 이때는 전체 검사가 결정합니다.
- 병합 전에는 관리자가 저장소의 작업 브랜치에서 [전체 검사](.github/workflows/ci.yml)를 수동으로 실행합니다. 포크에서 온 PR은 같은 커밋을 원본 저장소의 브랜치로 가져와 실행합니다. 완료 후 [병합 검사](.github/workflows/ci-merge-gate.yml)를 다시 실행하십시오. 이 검사가 통과했다는 것은 PR의 마지막 커밋에서 가장 나중에 시작한 전체 검사가 성공했다는 뜻입니다. 그 실행이 아직 끝나지 않았으면 기다리고, 실패했거나 취소되었으면 통과하지 않습니다. 이때 같은 커밋의 이전 성공은 세지 않으므로 전체 검사를 새로 실행하십시오. 통과해야만 병합되도록 하는 것은 GitHub 저장소의 설정이며, 이 파일들이 정하지 않습니다.
- 전체 검사의 마지막 작업은 각 작업의 시험 결과를 합칩니다. 어느 작업도 본문을 시작하지 않은 시험이 있으면 실패합니다. 일부러 실행하지 않는 시험은 [목록](scripts/ci/skipped-everywhere.txt)에, 실제로 건너뛸 때 나오는 문구 아래에 적으십시오. 작업마다 문구가 다르면 문구를 한 줄씩 모두 적습니다. 매개변수가 다른 두 시험의 이름이 같으면 시험을 모을 때 실패하므로 `ids`로 구별하십시오. 시험 함수를 감싸는 장식에는 `functools.wraps`를 쓰십시오. 없으면 본문이 시작되었는지 알 수 없어 실행되지 않은 것으로 셉니다. 한 번의 시도에서 나온 결과만 합치므로, 일부 작업이 실패했으면 실패한 작업만이 아니라 모든 작업을 다시 실행하십시오.
- `main`에 올리면 전체 검사가 다시 실행됩니다. 서버, 웹, 브라우저, CPU 학습·이상 탐지·영역 제안, Linux와 Windows 라인 연결, 루트 패키지를 검사합니다. 이전 앱의 `legacy-` 작업은 수동으로만 실행합니다.
- 구현, 학습·검사 실행, Windows 실행, 실제 장비, 모델 품질, 라이선스·배포 승인을 구분합니다. 실행하지 않은 항목은 미확인으로 남깁니다.

## 5. 어느 코드를 고칠 것인가

| 위치 | 역할 |
| --- | --- |
| `deploy/` | 설치, 실행, 서비스 등록, 복구와 버전 교체 |
| `backend/` | 팀 서버의 조립과 데이터 관리 |
| `backend/api/v2/` | 프로젝트, 사진, 모델과 검사 API |
| `backend/engine/` | 학습과 작업 원장 |
| `backend/assistant/` | 도우미가 요청한 작업과 승인 |
| `backend/tests/` | 서버 시험 |
| `web/src/` | React 화면, 문구, API 연결과 단위 시험 |
| `web/e2e-team/` | 로그인한 팀 서버에서의 브라우저 시험 |
| `integrations/` | 카메라 수집기, PLC 게이트웨이와 클라이언트 |
| `docs/` | 설명서와 검증 기록 |

## 6. 변경할 때 지킬 것

불량 부품을 합격시켜서는 안 됩니다. 사람이 더 많이 확인하더라도 모르는 값을 0으로 바꾸지 마십시오. 기존 저장 자료를 계속 읽을 수 있게 하고, 변환이 필요하면 백업·대조·되돌리기 방법을 남기십시오. 기존 API·CSV와 새 형식의 차이를 시험하십시오.

- 텍스트 파일은 UTF-8을 명시하고 경로에 공백과 한글이 있는 경우를 시험합니다. [화면 용어](web/src/messages.ts)와 [스타일](web/src/styles/tokens.css)을 따릅니다.
- [서버 시험 설정](backend/conftest.py)은 저장 경로를 분리합니다. 별도 스크립트를 실행할 때도 `VISION_AI_STUDIO_USER_DATA_DIR`, `MODU_FLOW_TEMPLATE_DIR`, `MODU_SPLIT_MANIFEST_DIR`, `MODU_THUMBNAIL_CACHE_DIR`를 전용 임시 폴더 아래로 돌리고 `VISION_RESOURCE_LEASE_DB`를 해제합니다. 직접 시작한 프로세스만 그 핸들로 종료합니다.
- 합성 자료를 씁니다. 고객 자료, 실제 검사 사진, 개인정보, 비밀번호·토큰·키는 코드, 커밋, 시험, 로그와 제보에 넣지 않습니다. 사전 학습 파일을 동봉하거나 자동으로 받는 동작을 추가하지 않습니다. [팀 서버 파일 검토표](docs/team-model-licenses.md)

## 7. 이전 제품 경로와 소스 검사

Electron과 루트의 `npm run dev`, `npm run web`은 더 이상 개발하지 않습니다. 이전 코드의 호환성을 조사할 때는 아래 범위를 구분하십시오.

| 대상 | Python / Node.js / Electron | 근거 |
| --- | --- | --- |
| 이전 데스크톱 앱 | 3.13 / 24 / 44 | [패키지](package.json) · [배포 대상별 조건](docs/release-platform-matrix.md) |

[이전 앱 Linux 소스 검사](.github/workflows/legacy-ci.yml)의 설치 명령은 `python -m pip install --require-hashes --only-binary=:all: -r build/ci/requirements-ubuntu-py313-cpu.lock`입니다. 이 작업은 이전 앱도 검사하므로 1절과 달리 공용 잠금 파일 전체를 설치합니다.

[이전 앱 Windows 소스 검사](.github/workflows/legacy-windows-native.yml)의 CPU 의존성 설치 명령은 `python -m pip install --require-hashes --only-binary=:all: -r build/ci/requirements-windows-py313-cpu.lock`입니다. Windows 라인 PC 검사는 [별도 작업](.github/workflows/line-windows.yml)입니다.

[공통 학습 엔진](backend/engine/training_engine.py)의 모델군은 4개입니다. `classification`, `detection`, `segmentation`, `anomaly`입니다. 팀 서버에서 선택할 수 있는 검사 유형은 [품질 담당자 안내](docs/manual/quality.md)를 확인하십시오.

## 8. 비공개 제보

취약점은 [보안 정책](SECURITY.md), 행동 강령 위반은 [행동 강령](CODE_OF_CONDUCT.md)의 절차를 따릅니다. **비공개 연락 요청** 양식 자체는 공개됩니다. 문제의 종류와 내용은 비공개 채널이 열린 뒤에만 전하십시오.
