# 분류 모델을 만들고 새 사진을 판정하기까지

**2026-12-01, macOS arm64 실측.** Python 서버 하나를 띄운 뒤 별도 HTTP 클라이언트에서 프로젝트 생성, PNG 16장 업로드, 이름표 확인, 12/4 분할, CPU 학습과 평가, 별도로 올린 새 PNG 판정, 두 번째 학습 중지를 실행했다. WebSocket, Electron, Node, 서버 폴더 선택은 쓰지 않았다. 마지막 절에 시간과 응답을 남겼다. Linux 서버의 진입점을 macOS에서 실행한 결과이며 Linux 배포와 브라우저 UI는 이번 검사 범위 밖이다.

## 재현

아래 명령에서 서버와 같은 소스의 `journey_smoke.py`에 `--v2`를 붙이면 사진 한 장을 판정할 때 라인 연동과 자동 합격의 허용 여부가 표시됩니다. 자동 합격이 닫힌 버전에서는 양품 예측(`OK`)의 신뢰도가 0.6 이상이어도 판정은 재검(`REVIEW`)이며 사유는 `pass_candidate_held`입니다. 합격 후보는 사람이 확인합니다. 라인 연동의 허용 여부는 이 판정에 영향을 주지 않습니다.

다음은 저장소 루트에서 실행한다. Python 3.13과 백엔드 의존성이 필요하다. Linux CPU 설치 목록은 `build/ci/requirements-ubuntu-py313-cpu.lock`에 있다. 이번에 지정받은 인터프리터는 첫 시작 때 `ModuleNotFoundError: No module named 'opentelemetry'`로 종료했다. 아래 임시 설치로 저장소의 고정 버전을 보충했다. 설치가 완전한 환경에서는 해당 두 줄을 생략할 수 있다.

```sh
PY="${VISION_AI_PYTHON:-.venv/bin/python}"
D=$(mktemp -d)
export VISION_AI_STUDIO_USER_DATA_DIR="$D/data" MODU_FLOW_TEMPLATE_DIR="$D/flow"
export MODU_SPLIT_MANIFEST_DIR="$D/splits" MODU_THUMBNAIL_CACHE_DIR="$D/thumb"
unset VISION_RESOURCE_LEASE_DB
export VISION_AI_STUDIO_API_TOKEN=$(openssl rand -hex 32)
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
"$PY" -m pip install --target "$D/deps" opentelemetry-sdk==1.45.2
export PYTHONPATH="$D/deps"
export CUDA_VISIBLE_DEVICES=""
# macOS에서는 GPU 접근을 실제로 차단한 채 같은 서버를 실행한다.
if [ "$(uname -s)" = Darwin ]; then
  sandbox-exec -p '(version 1)(allow default)(deny iokit-open)' "$PY" -m backend.main --project-dir "$D/projects" --device cpu --port 0 >"$D/server.log" 2>&1 &
else
  "$PY" -m backend.main --project-dir "$D/projects" --device cpu --port 0 >"$D/server.log" 2>&1 &
fi
server_pid=$!
# server.log에 Application startup complete. 출력 후 같은 셸에서 실행
port=$(sed -n 's/^VISION_AI_STUDIO_PORT=//p' "$D/server.log")
"$PY" scripts/rebuild/journey_smoke.py "http://127.0.0.1:$port"
kill -TERM "$server_pid"
wait "$server_pid"
```

`backend.main`은 loopback HTTP를 열고 `VISION_AI_STUDIO_PORT`를 출력한다. 로컬 모드에서 계정 로그인 없이 서버와 클라이언트가 같은 프로세스 토큰을 쓴다. 토큰을 지정하지 않으면 서버가 임의 생성한다. 새 브라우저 프런트에는 이 토큰을 배포하지 않고, 사용자 세션을 검사하는 서버 측 어댑터가 내부 호출을 맡는 구성이 필요하다. 한 프로세스의 현재 프로젝트에 의존하는 핸들러도 있으므로 두 사용자 요청을 단순히 한 로컬 토큰으로 중계하는 방식의 격리는 검증되지 않았다.

기존 웹 제품 경로는 다르다. `scripts/local-web.cjs`가 renderer와 네이티브 helper를 빌드하고 `backend.web`이 로컬 웹 앱을 구동한다. 최초에는 터미널에서 관리자 계정을 만든다. 바인딩은 127.0.0.1, 브라우저 Origin은 정확한 HTTPS localhost 포트이며 인증서·키가 필요하다. 쿠키 로그인은 `POST /api/accounts/login`에서 username, password, transport="cookie"를 보내고 Secure·HttpOnly·SameSite=Strict 쿠키와 CSRF 값을 받는다. 쓰기 시 쿠키와 `X-Vision-CSRF`가 필요하다. 로컬 폴더 선택과 OS 보안 저장소는 Electron helper를 쓴다. 이 웹 실행기는 HTTP로 LAN에 서비스하는 진입점이 아니다. 이번 실행은 웹 제품의 인증 경계를 바꾸지 않았다. [기존 웹 실행 설명](../local-browser.md)

## 실제 요청 계약

표에서 T는 `X-Vision-Token`, P는 T에 `X-Vision-Project: <생성 응답 id>`를 더한 것이다. C는 P와 `X-Vision-Context: <GET /api/context 응답의 project_context를 JSON 직렬화>`다. C는 모든 선택 이후 호출에 일관되게 보낸 계약이다. 개별 로컬 라우트가 헤더 생략도 허용하는지까지 검증한 결과는 아니다. JSON 본문에는 application/json을 썼다.

| 화면 | 메서드와 경로 | 문맥 | 보낸 필드 또는 조건 | 읽을 응답 |
|---|---|---|---|---|
| 시작 | GET /health | 공개, 실측 T | 없음 | device가 cpu인지 확인 |
| 시작 | POST /api/project/create | T | name. task 기본값 classification | id, name, task |
| 시작 | GET /api/context | P | 없음 | project_context |
| 사진 | POST /api/artifacts/uploads | C | kind="source", ZIP의 sha256, size_bytes | upload.id, offset |
| 사진 | PUT /api/artifacts/uploads/{id}?offset=0 | C | application/octet-stream, ZIP 바이트. 4 MiB 이상은 청크로 반복 | upload.offset |
| 사진 | POST /api/artifacts/uploads/{id}/complete | C | 없음 | artifact_ref의 id, revision, sha256 |
| 사진 | POST /api/dataset/imports/archive | C | artifact=artifact_ref, task | job_id |
| 사진 | GET /api/dataset/imports/{job_id} | C | completed까지 조회 | state, source.root, 실패 시 result |
| 사진 | PUT /api/project/update | C | source_dataset_dir=source.root | 프로젝트의 원본 폴더 |
| 사진 | POST /api/dataset/split | C | folder_path, task, train_ratio=0.75, seed=42 | split.train, val, test |
| 사진 | GET /api/dataset/images | C | 쿼리 folder_path, task | items의 file_path, file_name, label, split, thumbnail_url |
| 만들기 | POST /api/training/start | C | dataset_path, task, preset="fast", device="cpu", 아래 config_overrides | job_id, status |
| 만들기 | GET /api/training/status | C | 쿼리 job_id | status, current_epoch, total_epochs, error |
| 확인 | GET /api/evaluation/results | C | 쿼리 job_id, source_dataset_path | metrics.evaluated_split, selection_overlap, confusion_matrix, test_predictions의 file_path, ground_truth, predicted_class, confidence, is_correct |
| 확인 | 위 업로드 시작부터 import 완료 조회까지 반복 | C | 학습 후 별도로 생성한 단일 사진 ZIP | 새 source.root. 프로젝트의 학습 원본은 유지 |
| 확인 | GET /api/flowchart/templates/single-segmentation | C | 쿼리 inspection_task=classification, job_id | 모델이 연결된 pipeline 그래프 |
| 확인 | POST /api/flowchart/run | C | pipeline, image_path, image_id, execution_target="local", device="cpu" | crops[].predicted_class, final_verdict, execution_device |
| 중지 | 위 학습 시작과 상태 조회 반복 | C | 100 epoch로 시작, 한 epoch 이상 진행한 뒤 | 실행 중인 두 번째 job_id |
| 중지 | POST /api/training/stop | C | job_id | 중지 요청 접수. 다시 status 조회 |
| 중지 | GET /api/training/jobs | C | jobs에서 해당 job_id 선택 | observation.cancel의 acknowledged_at, exit_confirmed, reservation_released, complete |

모델은 torchvision 0.24.1의 ResNet-18이다. 빠른 분류 프리셋에서 1 epoch, 64×64, batch 4, loader worker 0, pretrained=false로 실행했다. 저장 메타데이터는 cpu 및 head_only를 기록했다. 외부 가중치가 필요 없고 클래스별 색 분포를 일부러 같게 만들어 틀린 사진 조회를 시험했다. 실측은 짧은 기능 검증 설정 한 가지이며 백본·배치별 속도 순위를 측정하지 않았다. 이 분류 엔진은 Ultralytics와 DINOv3를 호출하지 않는다. 전체 requirements에는 아직 ultralytics가 있다. torchvision 코드는 BSD-3-Clause이며 재배포 시 고지 조건이 있다. [해당 버전의 라이선스](https://raw.githubusercontent.com/pytorch/vision/v0.24.1/LICENSE)

## 화면으로 노출하기 어려운 점

- 서버 인수 `--device cpu`만으로 시작하자 /health에 mps가 나왔다. 로컬 평가에 device=cpu를 보내자 422와 “공통 시험 이미지 묶음으로 평가하려면 원격에서 학습을 끝내고 확인된 모델이 필요합니다.”가 돌아왔다. routes_evaluation의 run_or_load_evaluation은 device가 있으면 공통 원격 평가로 분기한다. 성공 실행은 OS에서 GPU 접근을 차단하고 해당 쿼리를 생략했다. 제품에서 로컬 평가 장치를 지정하려면 로컬 분기에서도 장치 선택을 받아야 한다.
- ZIP 안의 OK/와 NG/가 그대로 이름표가 된다. 하나의 폴더 드롭으로 여러 파일과 상대경로를 받아 이름표를 만드는 HTTP 계약은 확인하지 못했다. 브라우저가 ZIP을 만들거나 서버가 다중 파일을 받아 기존 import로 넘겨야 한다. 원본 등록, import revision의 accept, 프로젝트의 source_dataset_dir 갱신도 서로 다른 작업이다. 실측 경로는 원본 갱신 후 학습이 만든 버전을 사용했다.
- 평가 응답 이름은 test_predictions이지만 test가 비면 val을 읽는다. 이번에는 반환한 모든 사진 경로를 갤러리의 val 4장과 대조했다. test가 있으면 이 경로는 test를 우선한다. 별도 val 조회를 항상 보장하려면 평가 split 선택을 엔진에 전달하고 캐시 키에도 포함해야 한다. validation은 체크포인트 선택에 쓰였으므로 별도 시험 성적으로 표시할 수 없다.
- 오답에 대해 “실제 NG, 예측 OK”는 바로 말할 수 있다. 흠집·조명 같은 물리적 원인은 이 결과로 판별할 수 없다. 모델의 예측과 작업자의 원인 메모를 분리해야 한다.
- 사진 한 장 판정에도 파일을 프로젝트가 소유한 경로로 만들고 학습 당시 원본과 모델을 다시 결합해야 한다. 템플릿 URL은 분류도 single-segmentation을 쓴다. 모델 클래스, OK/NG/REVIEW 판정, 확신도는 각각 다른 값이다.
- 폴더 검사 엔진과 이력은 있다. 기존 /api/inspections/runs 계약은 저장된 그래프와 버전·모델 출처, 원본 폴더 및 사진 목록을 받아 실행 기록을 만들고, execute로 각 행을 실행한 뒤 finish로 닫는다. 목업의 “입력 폴더 → 판정 기준 → 결과 저장”을 한 번 접수해 폴더 열거부터 결과 저장까지 끝내는 단순 계약은 이 경로에 없다. 서버 폴더 등록 권한, 결과 저장소와 덮어쓰기 정책은 제품에서 정해야 한다.
- 학습의 HTTP 200은 시작 접수다. stop 성공도 종료 증명이 아니다. 중지 완료 표시는 작업 ID가 일치하고 exit_confirmed와 reservation_released가 모두 참일 때만 가능하다. 기존 renderer의 선택 변경 세대 검사도 서버 인증과 다른 역할이다. 화면 전환 뒤 이전 요청의 결과가 새 프로젝트를 덮지 않도록 새 어댑터도 응답의 프로젝트·작업 ID를 대조해야 한다.

## 검출·분할로 넓힐 때

아래는 코드 확인 범위이며 실행하지 않았다. 업로드·프로젝트·작업 조회는 공유할 수 있다. 검출은 클래스별 사진 수에 더해 사진 안의 객체마다 이름과 원본 좌표 박스가 필요하다. /api/annotations/save가 주석을 저장한다. routes_dataset의 split은 평면 LabelMe 구성이 아닌 일반 검출 자료를 422로 거절하므로 해당 로더가 읽는 원본 train/val 구조를 보존해야 한다. torchvision Faster R-CNN MobileNet V3 FPN 경로가 있으며 YOLO 선택은 별도 어댑터로 간다. 평가 응답의 object_evidence로 누락·과검과 원본 좌표를 표시할 수 있다.

분할은 폴리곤 또는 클래스별 픽셀 마스크의 이미지 대응, 마스크 크기와 클래스 인덱스가 필요하다. 평면 LabelMe 분할은 가능하지만 일반 paired image/mask의 재분할은 422다. UNet과 torchvision DeepLabV3 경로가 있다. 평가 결과는 pixel_evidence의 정답·예측 마스크, 좌표 변환, 클래스별 픽셀 오류를 제공한다. 한 장 단위 정오표만으로는 작은 결함의 누락이나 경계 오차를 표현할 수 없다. [분할 라우트](../../backend/api/routes_dataset.py) · [세 작업 평가 구현](../../backend/api/routes_evaluation.py)

## 제안하는 /api/v2 계약

아래는 프런트 어댑터의 구현 제안이며 현재 서버에 설치된 라우트는 아니다. 인증된 동일 출처 세션을 전제로 한다. 서버가 매 요청마다 세션의 프로젝트 권한을 확인하고 :p 아래에서만 사진·작업·모델 ID를 해석한다. 갤러리 ID는 프로젝트의 image_uuid로 연결하고 체크포인트는 검증한 학습 영수증으로 찾는다. 절대경로, 프로세스 토큰, 활성 그래프와 현재 프로젝트 포인터를 브라우저 상태로 보내지 않는다.

```ts
type ID = string
type Task = "classification" | "detection" | "segmentation"
type Screen = "start" | "photos" | "train" | "results"
type Project = {id: ID, name: string, task: Task, resume: Screen}
type Split = {train: number, val: number, test: number}
type Photo = {id: ID, name: string, thumbnailUrl: string, label: string|null,
              split: "train"|"val"|"test"|null}
type Job = {id: ID, projectId: ID, state: "queued"|"running"|"stopping"|"stopped"|"done"|"failed",
            stage: string, epoch?: number, epochs?: number, modelId?: ID, error?: string}
type Review = {photo: Photo, truth: string, prediction: string, confidence: number, summary: string}
type Evaluation = {modelId: ID, split: "val"|"test", usedForSelection: boolean,
                   correct: number, total: number, mistakes: Review[]}
type Judgment = {prediction: string, confidence: number|null, verdict: "OK"|"NG"|"REVIEW"}
type Box = {label: string, xyxy: [number,number,number,number]}
type Annotation = {task:"classification",label:string|null} |
                  {task:"detection",boxes:Box[]} | {task:"segmentation",maskId:ID}
```

| /api/v2 아래 메서드와 경로 | 요청 → 응답 | 서버가 맡을 일 |
|---|---|---|
| GET /projects | () → Project[] | project/list, 저장 프로젝트·작업 영수증에서 재개 화면 결정 |
| POST /projects | {name,task} → Project | project/create와 문맥 결합 |
| POST /projects/:p/imports | multipart(files[],relativePaths[]) → Job | 안전한 상대경로만 받아 ZIP 구성, artifacts/uploads와 imports/archive, 완료 후 revision accept와 원본 연결. 재전송은 Idempotency-Key로 중복 방지 |
| GET /projects/:p/photos | {cursor?,limit?} → {items:Photo[],nextCursor:string|null,counts:Split} | dataset/images와 metadata 인덱스. 중복 조회는 metadata/duplicates |
| PATCH /projects/:p/photos/:id | {annotation:Annotation,expectedRevision:number} → {photo:Photo,revision:number} | 분류 metadata/class-override, 검출 annotations/save, 분할 마스크 연결. 갱신 전 revision 비교를 원자적으로 처리하는 얇은 쓰기 경계 추가 |
| PUT /projects/:p/split | {train:number,val:number,seed:number} → Split | dataset/split. 합계와 지원 레이아웃 검사, 버전 확정 |
| POST /projects/:p/training | {preset:"fast",datasetVersion?:ID} → Job | 확인된 학습 원본과 장치를 결합해 training/start, 접수 키 보존 |
| GET /projects/:p/jobs/:id | () → Job | import 상태, training/status·jobs, 검사 실행 이력을 종류별로 읽는다. 완료 시 modelId를 정확한 체크포인트에 결합 |
| POST /projects/:p/jobs/:id/cancel | () → Job | 학습 stop 또는 imports/:id/cancel. 종료와 자원 반환 전에는 stopping |
| GET /projects/:p/models/:id/results | {split:"val"|"test"} → Evaluation | evaluation/results에서 분할·원본 ID 대조, 오답 선별. 요청 분할과 실제 평가 분할 불일치 시 명시적 오류 |
| POST /projects/:p/models/:id/predict | multipart(file) → Judgment | 프로젝트 임시 이미지에 제한을 적용하고 검증된 모델로 flowchart/run. 업로드 처리와 템플릿 결합을 서버에서 처리 |
| POST /projects/:p/inspections | {modelId:ID,inputFolderId:ID,threshold:number,outputFolderId:ID} → Job | 등록된 서버 폴더를 열거하고 버전 고정, inspections/runs → 행별 execute → finish. 집계·결과 저장은 새 작업자가 담당 |
| GET /projects/:p/inspections/:id | () → {job:Job,ok:number,ng:number,review:number,resultUrl:string|null} | inspections/runs/:id 및 export. 결과 파일은 권한 검사 후 다운로드 |

폴더 ID는 운영자가 허용한 서버 경로에 부여한다. 오류는 HTTP 상태와 {code,message,jobId?}로 전달한다. 잘못된 라벨·지원하지 않는 분할은 422, 변경 충돌은 409로 구분한다. 최근 프로젝트 재개와 서버 폴더 일괄 검사는 이 실행에서 검증하지 않았다.

## 실행 원문

별도 프로세스에서 아래 스크립트가 남긴 표준출력이다. 각 행의 시간은 해당 HTTP 왕복이며 마지막 PASS는 상태 조회 사이 대기를 포함한 전체 시간이다.

```text
GET /health 200 0.016s
POST /api/project/create 200 0.014s
GET /api/context 200 0.005s
POST /api/artifacts/uploads 200 0.048s
PUT /api/artifacts/uploads/bbf40665a54b4366abf1173fe84ab48f?offset=0 200 0.051s
POST /api/artifacts/uploads/bbf40665a54b4366abf1173fe84ab48f/complete 200 0.020s
POST /api/dataset/imports/archive 200 0.030s
GET /api/dataset/imports/56d8fea0c5114dab8d4bd0aa94351c7b 200 0.038s
GET /api/dataset/imports/56d8fea0c5114dab8d4bd0aa94351c7b 200 0.020s
PUT /api/project/update 200 0.012s
POST /api/dataset/split 200 0.008s
GET /api/dataset/images?folder_path=%2Fprivate%2Fvar%2Ffolders%2Fqr%2F0bv7k88d4d5_xgnf7ftxkhbm0000gn%2FT%2Ftmp.40IwPIwSFU%2Fprojects2%2Fjourney-d9fa7c97%2Fdataset_imports%2F0bfa2f33f9e2b680d2dd7bebe8a026649767b1f9c0c2cfdb34b0a285cd1b9c63&task=classification 200 0.039s
split {'train': 12, 'val': 4, 'test': 0}
POST /api/training/start 200 0.045s
GET /api/training/status?job_id=job_1796093730_701c7b 200 0.046s
  running epoch 0
GET /api/training/status?job_id=job_1796093730_701c7b 200 0.036s
  running epoch 0
GET /api/training/status?job_id=job_1796093730_701c7b 200 0.013s
  running epoch 0
GET /api/training/status?job_id=job_1796093730_701c7b 200 0.013s
  running epoch 0
GET /api/training/status?job_id=job_1796093730_701c7b 200 0.009s
  running epoch 1
GET /api/training/status?job_id=job_1796093730_701c7b 200 0.033s
  completed epoch 1
GET /api/evaluation/results?job_id=job_1796093730_701c7b&source_dataset_path=%2Fprivate%2Fvar%2Ffolders%2Fqr%2F0bv7k88d4d5_xgnf7ftxkhbm0000gn%2FT%2Ftmp.40IwPIwSFU%2Fprojects2%2Fjourney-d9fa7c97%2Fdataset_imports%2F0bfa2f33f9e2b680d2dd7bebe8a026649767b1f9c0c2cfdb34b0a285cd1b9c63 200 0.269s
validation 2 / 4 correct
validation errors [('OK-3.png', 'OK', 'NG'), ('OK-6.png', 'OK', 'NG')]
POST /api/artifacts/uploads 200 0.015s
PUT /api/artifacts/uploads/eefaae6242364cdeaca35ca594c7dc06?offset=0 200 0.009s
POST /api/artifacts/uploads/eefaae6242364cdeaca35ca594c7dc06/complete 200 0.018s
POST /api/dataset/imports/archive 200 0.044s
GET /api/dataset/imports/65e78ebdb85c4347b675cb4cf6429498 200 0.029s
GET /api/dataset/imports/65e78ebdb85c4347b675cb4cf6429498 200 0.059s
GET /api/flowchart/templates/single-segmentation?inspection_task=classification&job_id=job_1796093730_701c7b 200 0.007s
POST /api/flowchart/run 200 0.226s
prediction NG verdict NG device cpu
POST /api/training/start 200 0.066s
GET /api/training/status?job_id=job_1796093742_aabe1c 200 0.034s
  running epoch 0
GET /api/training/status?job_id=job_1796093742_aabe1c 200 0.014s
  running epoch 0
GET /api/training/status?job_id=job_1796093742_aabe1c 200 0.007s
  running epoch 0
GET /api/training/status?job_id=job_1796093742_aabe1c 200 0.014s
  running epoch 2
POST /api/training/stop 200 0.017s
GET /api/training/status?job_id=job_1796093742_aabe1c 200 0.006s
  aborted epoch 2
GET /api/training/jobs 200 0.015s
cancel {"requested_at": 1796093748.657801, "acknowledged_at": 1796093748.703816, "signals": ["cooperative"], "exit_confirmed": true, "exit_code": 0, "reservation_released": true, "stage": "released", "complete": true}
PASS 21.52s
```
