# /api/v2: 분류 여정의 첫 실제 구현

**2026-12-01, macOS arm64 실측. 같은 날 웹 HTTP 어댑터의 실서버 실행에서 나온 막힌 점 여섯 가지([web-http-adapter.md](web-http-adapter.md) “막힌 점”)를 고친 판이다. 이어서 이름표 역할·확신 부족 판정·프로젝트 이름 바꾸기와 지우기·가져오기 재전송 방지를 더했다.** 새 웹 프런트가 가짜 어댑터 대신 호출할 백엔드 계약의 첫 구간이다. 분류 프로젝트 하나를 만들고, 폴더째 사진을 올리고, 이름표를 고치고, 학습하고, 틀린 사진을 보고, 새 사진 한 장을 판정하고, 학습을 중지하는 데까지를 `/api/v2` 아래 경로만으로 끝낸다. 기존 경로(`/api/project/*`, `/api/dataset/*`, `/api/training/*` 등)와 기존 renderer는 그대로 동작한다. 같은 서버에서 v2 여정 다음에 기존 여정([api-journey.md](api-journey.md))을 돌려 둘 다 통과했다. 검출 계약은 아래 “불량 위치 찾기”에 있다. 분할 프로젝트는 만들 수 있지만 작업별 호출은 501 `not_available`로 답한다. 검사 실행(inspections) 경로는 이번 범위가 아니다.

코드: [backend/api/v2/](../../backend/api/v2/) (라우트 `routes.py`, 프로젝트별 상태 `store.py`, 오류 형태 `errors.py`, 경로의 프로젝트 해석 `scope.py`). 테스트: [backend/tests/test_api_v2.py](../../backend/tests/test_api_v2.py). 실서버 점검: `scripts/rebuild/journey_smoke.py --v2`.

## 재현

저장소 루트에서 실행한다. 공유 인터프리터에는 고정 의존성 `opentelemetry-sdk`가 빠져 있어서, venv는 건드리지 않고 임시 폴더에 설치해 PYTHONPATH로만 얹는다([api-journey.md](api-journey.md)와 같은 방식).

```sh
PY="${VISION_AI_PYTHON:-.venv/bin/python}"
D=$(mktemp -d)
"$PY" -m pip install --target "$D/deps" opentelemetry-sdk==1.45.2
export PYTHONPATH="$D/deps" CUDA_VISIBLE_DEVICES="" OMP_NUM_THREADS=1

# 1) pytest: 전체 여정·중지·오류·두 프로젝트 교차·후속 수정 (CPU, 약 50초)
"$PY" -m pytest backend/tests/test_api_v2.py -q -p no:cacheprovider

# 2) 실서버: api-journey.md의 서버 기동 절차에 아래 두 가지만 더한다
export MODU_GETITUNE_PYTHON="$PWD/.engine/bin/python"  # 별도 엔진 환경 설치는 engine-getitune.md 참고
#   서버 인수는 --device cpu (이번 변경으로 v2가 이 값을 읽는다)
"$PY" scripts/rebuild/journey_smoke.py --v2 "http://127.0.0.1:$port"
"$PY" scripts/rebuild/journey_smoke.py "http://127.0.0.1:$port"   # 기존 경로 여정도 그대로 통과
```

`MODU_V2_TRAINING_PROFILE=smoke`(pytest에서는 `app.state.v2_training_profile = "smoke"`)는 ResNet-18, 외부 가중치 없음, 64px, batch 4, loader worker 0으로 학습한다. `fast`는 1 epoch, `precise`는 100 epoch이며 후자는 중지 시험에 쓴다. 기본 제품 설정은 GetiTune EfficientNet-B0이다. [엔진 설치, 설정 및 제품 여정 측정](engine-getitune.md)을 참고한다.

## 인증과 프로젝트 범위

- 팀 서버는 HTTPS 세션 쿠키와 쓰기 요청의 CSRF 토큰을 확인한다. 스크립트는 기존 `X-Vision-Token`을 사용할 수 있다. 인증 실패는 401이다. [팀 서버 인증](auth.md)
- 프로젝트 API는 사진·작업·모델 ID와 서버 등록 폴더 이름으로 자원을 참조한다. 관리자는 서버 폴더 등록 API에서 절대경로를 다룬다. `/api/v2/projects/{p}/...`에서는 기존 `ProjectContextMiddleware`가 헤더 대신 경로의 `p`를 해석해 그 요청에만 묶는다(`request.state.scoped_project`와 저장소 contextvar). 클라이언트가 보낸 `X-Vision-Project`·`X-Vision-Context`는 무시하고, 응답의 `X-Vision-Context` 헤더도 v2에서는 보내지 않는다.
- 사진·작업·모델 id는 그 프로젝트의 v2 상태 파일에서만 찾는다. 다른 프로젝트의 id, 모르는 id, 형식이 틀린 id, 기존 데스크톱 프로젝트(v2 상태가 없는 프로젝트)의 id는 모두 404다.

## 계약 (구현 그대로)

```ts
type ID = string
type Task = "classification" | "detection" | "segmentation"
type Screen = "photos" | "train" | "results"
type Split = "train" | "val" | "test"

type Project = {
  classificationMode?: "sorting" | "inspection" | null, // 현재 운영 모델, 미지정이면 최근에 선택한 분류 모델의 검사 방식
  id: ID, name: string, task: Task, createdAt: string,
  variant: string | null,         // 클라이언트가 정한 자유 문자열(예: 좋음/나쁨인지 종류인지). 서버는 해석하지 않는다
  resume: Screen,                 // 학습 완료 모델이 있으면 results, 학습을 시작했으면 train, 아니면 photos
  photoCount: number, labels: string[],   // labels에는 사진 없는 빈 이름표도 들어간다
  latestJob: {id: ID, kind: "training", state: JobState | null} | null,  // 마지막으로 관찰한 상태
  latestModelId: ID | null, coverUrl: string | null,
  normalLabel: string | null,     // 정상(양품)을 뜻하는 이름표. 판정의 OK/NG/REVIEW가 이것을 먼저 쓴다
  legacyNormalLabels?: string[] | null, // 역할을 따로 지정하지 않은 이전 프로젝트에서 사진이 있는 이름표 중 이름으로 구별한 양품. 빈 배열이면 해당 없음. 저장된 모델의 검사 방식은 classificationMode를 따른다.
  reviewThreshold: number,        // 확신도가 이보다 낮으면 REVIEW (기본 0.6, 0~1)
}
type Photo = {id: ID, name: string, thumbnailUrl: string, label: string | null,
              split: Split | null, duplicateOf?: ID}            // duplicateOf: 같은 바이트의 먼저 들어온 사진
type Counts = {total: number, train: number, val: number, test: number, unlabeled: number,
               labels: Record<string, number>}                 // 빈 이름표는 0
type JobState = "queued" | "running" | "stopping" | "stopped" | "done" | "failed"
type JobStage =                     // 엔진이 실제로 아는 것만
  | "waiting"                       // 대기열 (queued)
  | "preparing"                     // 학습: 작업자가 시작됐지만 학습 단계 보고가 아직 없음
  | "training"                      // 학습: 한 단계 이상 보고됨 (epoch/step)
  | "receiving" | "queued" | "indexing"   // 가져오기 본문 수신, 쓰기 대기, 새 파일 검증
  | "finishing"                     // 학습: 모든 회차 끝, 모델 저장 중 / 가져오기: 색인 끝, 연결 대기
  | "stopping" | "stopped" | "done" | "failed"
type Job = {
  id: ID, projectId: ID, kind: "import" | "training", state: JobState,
  stage: JobStage, engineStage: string,         // engineStage: 엔진의 원래 단계 문자열 (참고용)
  createdAt: string | null, startedAt: string | null, finishedAt: string | null,   // 작업 원장의 사건 시각 (ISO, UTC)
  elapsedSeconds: number | null,                // 시작부터 끝(또는 지금)까지, 서버에서 잰 값
  // training만
  epoch?: number, epochs?: number, step?: number, steps?: number, device?: string | null, modelId?: ID,
  cancel?: {requested: boolean, exitConfirmed: boolean, reservationReleased: boolean},
  // import만
  progress?: {done: number, total: number} | null,
  import?: {added: number, skipped: {name: string, reason: "hidden" | "not_image" | "too_large" | "unreadable"}[]},
  error?: string,
}
type Mistake = {photo: Photo | null, name: string, truth: string, prediction: string,
                confidence: number | null, summary: string}
type Evaluation = {modelId: ID, split: "val" | "test", usedForSelection: boolean,
                   correct: number, total: number, mistakes: Mistake[],
                   confusion: {labels: string[], cells: number[][]} | null,
                   evaluatedAt: string | null,
                   stale: boolean}       // true: 학습 뒤 사진이 바뀌어 엔진이 다시 평가하지 않음. 학습 직후 평가를 그대로 보여 준다
// 지정 미리 보기의 classificationMode는 지정할 모델의 검사 방식이다. 이름표를 바꾸거나 모델마다 정상 역할이 다르면
// 현재 운영 모델과 다를 수 있다. sorting은 종류 분류, inspection은 양불 판정이다. null이면 이 값으로 추정하지 않는다.
// 이미 시작한 검사는 각각 접수 때 저장한 mode를 따른다.
type Judgment = {modelId: ID, name: string, prediction: string, confidence: number | null,
                 verdict: "OK" | "NG" | "REVIEW" | null}   // 정상 이름표(기록 또는 이름 규칙)가 있을 때만 채운다
type ProjectDeleted = {deleted: ID, name: string, recoverable: false, complete: boolean,
                       removed: {photos: number, models: number, trainingRuns: number, imports: number, bytes: number},
                       kept: ("job_ledger" | "import_index" | "local_training_journals" | "project_location_registry")[]}
type ApiError = {code: string, message: string}
```

| `/api/v2` 아래 메서드와 경로 | 요청 → 응답 | 서버가 하는 일 |
|---|---|---|
| GET /projects | () → `{items: Project[]}` | 서버 프로젝트 폴더의 v2 프로젝트를 최근 생성순으로 |
| POST /projects | `{name, task?, variant?, normalLabel?, reviewThreshold?}` → 201 Project | 프로젝트 폴더와 v2 상태 생성. 전역 현재 프로젝트로 활성화하지 않음 |
| GET /projects/:p | () → Project | |
| PATCH /projects/:p | `{name?, variant?, normalLabel?, reviewThreshold?, missRateTarget?, targetReviewShare?, fieldSettings?}` → Project | 이름 바꾸기. `variant: null`은 지움. `normalLabel`은 있는 이름표만(대소문자 무시, 없으면 404), `null`은 지움. `normalLabel`을 보낼 때는 이름표를 읽은 때의 설정 번호(`GET /projects/:p`의 `ETag` 또는 `GET /projects/:p/photos/counts`의 `x-mv-settings-revision`)를 `If-Match`로 보내야 한다. 없으면 409 `revision_required`, 그사이 이름표가 생기거나 지워지거나 이름이 바뀌었거나 양품 이름표가 바뀌었으면 409 `policy_changed`이며 저장하지 않는다. 바뀐 값은 누가 언제 무엇에서 무엇으로 바꾸었는지 접근 이력(`accessHistory`, `policy_target_changed`)에 남는다. `reviewThreshold: null`은 기본값으로. 위치 검출 기준을 바꿀 때 새 검증 자료를 만들거나 확인하지 못하면 502 `threshold_evaluation_failed`. 함께 요청한 이름, 판정 기준과 자동 합격 예외는 기존 값으로 유지 |
| DELETE /projects/:p | () → ProjectDeleted | 아래 “프로젝트 지우기”. 학습·가져오기 중 409 |
| POST /projects/:p/imports | multipart `files[]`, `relativePaths[]`(같은 순서, 선택), `label`(선택), 헤더 `Idempotency-Key`(선택) → 202 `Job & {idempotentReplay: boolean}` | 아래 “가져오기” |
| GET /projects/:p/photos | `?cursor&limit(1~500, 기본 100)` → `{items: Photo[], nextCursor: string\|null, counts: Counts, duplicateCount: number}` | 추가된 순서. cursor는 불투명 문자열 |
| GET /projects/:p/photos/:id/thumbnail | `?size(32~1024, 기본 256)` → image/jpeg | ETag, `Cache-Control: private` |
| PATCH /projects/:p/photos/:id | `{label: string\|null}` → `{photo: Photo, counts: Counts}` | 파일을 이름표 폴더 사이로 옮김. id와 split 유지. null은 이름표 해제. 마지막 사진이 빠진 이름표는 빈 이름표로 남는다 |
| DELETE /projects/:p/photos/:id | () → `{deleted: ID[], counts, labels}` | 사진과 파일을 지운다 |
| POST /projects/:p/photos/delete | `{ids: ID[]}` (1~5000) → `{deleted, counts, labels}` | 여러 장 한 번에(중복 정리). id 하나라도 이 프로젝트에 없으면 아무것도 지우지 않고 404 |
| POST /projects/:p/labels | `{name}` → 201 `{labels, counts, normalLabel, reviewThreshold}` | 빈 이름표. 같은 이름(대소문자 무시)이 있으면 409 `label_exists` |
| PATCH /projects/:p/labels?label=:name | `{name}` → `{labels, counts}` | 이름 바꾸기. 사진 id·split 유지. 다른 기존 이름표로 바꾸면 409 `label_exists`(합치지 않는다). 대소문자만 바꾸는 것은 된다 |
| DELETE /projects/:p/labels?label=:name | () → `{labels, counts}` | 빈 이름표만. 사진이 있으면 409 `label_not_empty` |
| POST /projects/:p/training | `{speed?: "fast"\|"precise"}` → 202 Job | 모델·장치·분할은 서버가 정함 |
| GET /projects/:p/jobs/:id | () → Job | 가져오기와 학습 모두 |
| POST /projects/:p/jobs/:id/cancel | () → 202 Job | 아래 “중지” |
| GET /projects/:p/models/:id/results | () → Evaluation | 기존 평가 엔진 결과에서 틀린 사진 선별 |
| POST /projects/:p/models/:id/predict | multipart `file` → Judgment | 사진 한 장 판정. 미리 보기 저장 여부는 아래 설명을 참조 |

오류는 모두 `{code, message}`이다. 상태 코드와 대표 code는 다음과 같다.

| HTTP | code | 언제 |
|---|---|---|
| 404 | `not_found` | 모르는 프로젝트, 다른 프로젝트의 사진·작업·모델 id, 없는 경로 |
| 409 | `training_running`, `import_running` | 학습·가져오기 중에 새 학습, 사진 추가·삭제, 사진 이름표 변경, 이름표 만들기·이름 바꾸기·지우기, 프로젝트 지우기 |
| 409 | `label_exists`, `label_name_used`, `label_not_empty` | 이미 있는 이름표, 다른 이름표가 쓰던 이름, 사진이 남은 이름표 지우기 |
| 409 | `label_source_name_used` | 가져오는 폴더나 이름표 파일, 재색인하는 사진 폴더의 이름이 다른 이름표가 쓰던 이름임. 지금 이름표를 알면 `details.names[].label`에 있다 |
| 409 | `good_label_unread` | 저장된 평가를 다 읽지 않아 양품 이름표 지정을 해제할 수 없음(양품 이름표 지우기 포함). 읽지 못한 모델은 `details.modelIds` |
| 409 | `idempotency_conflict` | 이미 쓴 Idempotency-Key를 다른 사진 묶음에 다시 씀 |
| 409 | `project_open`, `project_outside_root` | 기존 데스크톱 화면이 연 프로젝트, 서버 프로젝트 폴더 밖의 프로젝트 지우기 |
| 409 | `model_stale` | 학습 입력과 당시 평가 기록이 모두 없는 기존 모델의 결과 요청 |
| 409 | `photo_integrity` | 저장된 평가가 없는 모델을 고정된 학습 사진으로 평가할 때 사진이 없거나 해시가 다름. `details.evaluationPhoto`가 사진 이름이고 `details.changed`가 `photo`(고정된 사진) 또는 `original`(보관한 원본)이다. 가린 영역이 있는 학습 입력은 원본의 해시를 확인하고 다시 가려 화소를 비교한다. 평가는 저장하지 않는다 |
| 409 | `model_not_ready`, `job_finished`, `import_not_finished` | 끝나지 않은(또는 중지된) 학습을 모델로 사용, 끝난 작업 중지 |
| 422 | `not_enough_labels`, `not_enough_photos` | 이름표 2개 미만, 사진 2장 미만인 이름표(빈 이름표 포함) |
| 422 | `invalid_request`, `invalid_label`, `invalid_path`, `no_files`, `no_images`, `unreadable` | 잘못된 본문·이름표·상대경로, 사진 없음, 읽을 수 없는 이미지 |
| 413 | `too_large` | 판정용 사진 50MB 초과 |
| 503 | `missed_results_unreadable` | 저장된 평가를 읽지 못해 놓친 불량을 확인하지 못함. 아무것도 저장하지 않는다. 모델은 `details.modelIds` |
| 501 | `not_available` | 분할 프로젝트의 가져오기·사진·학습·결과·판정 |
| 그 외 | 기존 엔진의 상태 코드 그대로 | 엔진의 HTTPException은 상태를 유지한 채 이 형태로 바뀐다 |

### 가져오기

브라우저 폴더 드롭을 그대로 받는다. 각 파일의 상대경로에서 첫 폴더 이름이 이름표가 된다(`OK/a.png` → OK). 상위 폴더를 벗길지는 **가져올 이미지 파일의 경로만으로** 정한다(숨김 파일과 이미지가 아닌 파일은 판단에서 뺀다). 그 경로가 모두 셋 이상의 부분이고 첫 폴더가 하나뿐이면 그 상위 폴더를 벗긴다. 그래서 `dataset/OK/a.png`처럼 상위 폴더째 드롭해도 OK·NG가 이름표가 되고, `dataset/.DS_Store`나 `dataset/memo.txt`가 함께 있어도 마찬가지다(그 파일들은 `skipped`에 남는다). 폴더 없이 놓인 파일은 이름표 없음으로 들어간다. `label` 필드를 주면 모든 파일이 그 이름표로 들어간다(프런트의 “이 이름표에 넣기”). 더 깊은 경로는 이름표 폴더 바로 아래에 파일 이름만 남기고, 이름이 겹치면 `-2`, `-3`을 붙인다. 이름표는 대소문자를 구별하지 않는다(대소문자를 구별하지 않는 디스크에서 폴더가 합쳐지기 때문). 처음 들어온 표기가 남는다.

상대경로는 절대경로, 드라이브 문자, `..`, 빈 부분이 있으면 아무것도 쓰기 전에 422 `invalid_path`로 거절한다. 숨김 파일, 이미지가 아닌 확장자, 50MB 초과, PIL이 읽지 못하는 파일은 건너뛰고 `job.import.skipped`에 이유와 함께 남긴다. 한 장도 없으면 422 `no_images`다.

**재전송 방지.** `Idempotency-Key` 헤더(영문자·숫자·`. _ : -` 1~128자)를 보내면 같은 요청을 다시 보내도 사진이 두 번 들어가지 않는다. 같은 키와 같은 내용(모든 상대경로와 각 파일 내용의 sha256, `label` 필드)이면 처음 요청의 Job을 그대로 돌려준다(`idempotentReplay: true`). 아무것도 쓰지 않는다. 같은 키에 다른 내용이면 409 `idempotency_conflict`다. 키는 프로젝트마다 최근 500개를 v2 상태에 둔다. 처음 요청이 아직 가져오는 중이어도 재전송은 그 Job을 돌려준다. 키 없이 다시 보내면 새 요청이며 사본은 `duplicateOf`로 표시된다. 내용만 보고 자동으로 막지 않는 이유가 있다. 같은 사진을 일부러 다시 넣는 경우와 실수로 다시 보낸 경우를 서버가 구별할 수 없기 때문이다. 그래서 클라이언트가 드롭 한 번마다 키를 하나 만들어 재시도에 그대로 쓴다. 처음 요청이 실패(422 등)했으면 키가 기록되지 않아 같은 키로 다시 시도할 수 있다.

한 프로젝트의 사진 폴더는 웹 서버가 단독으로 쓴다. 요청에 포함된 사진만 검증하고 바이트의 SHA-256을 계산한다. 프로젝트의 `v2/catalog.sqlite`에 사진, 중복 판별용 해시, 분할, 묶음의 작업 영수증, 재전송 키를 한 트랜잭션으로 기록한다. 이전 프로젝트는 첫 접근에서 기존 `state.json`을 읽어 옮긴다. 기존 데스크톱 프로젝트의 가져오기 경로는 그대로 사용할 수 있다.

#### 업로드 진행과 취소

1. 취소 버튼을 제공하려면 먼저 `POST /projects/:p/imports/reserve`로 201 응답의 작업 `id`를 받는다. 기존처럼 예약 없이 올려도 된다.
2. `POST /projects/:p/imports?jobId=<id>`에 multipart를 보낸다. 서버는 앞 묶음의 색인 중에도 다음 묶음의 본문을 받을 수 있다. 같은 프로젝트의 파일 게시와 색인은 직렬화한다.
3. 기존 `GET /projects/:p/jobs/:id`에서 `stage`를 읽는다. `waiting`은 예약, `receiving`은 본문 수신, `queued`는 프로젝트 잠금 대기, `indexing`은 새 파일의 검증·색인이다. 완료한 영수증의 `keptPhotoIds`가 이 요청에서 추가된 사진이다.
4. 중지 버튼은 `POST /projects/:p/jobs/:id/cancel`을 호출한다. 예약만 한 작업은 즉시 중지한다. 수신·대기·색인 중인 작업은 `stopping`을 거쳐 `stopped`가 되고 `keptPhotoIds: []`다. 그전에 완료한 다른 묶음은 유지된다. 파일 게시가 시작되어 커밋된 작업에는 409 `job_finished`가 온다. 브라우저가 사진 수 차이를 계산할 필요가 없다.

완료 영수증과 재전송 키는 재시작 후에도 남는다. 미완료 예약과 취소 상태는 서버 프로세스 안에 보관한다. 재시작 뒤 예약이 404면 새 예약으로 같은 묶음과 재전송 키를 보낸다. 파일 게시 중 프로세스가 종료되면 다음 접근에서 SQLite 영수증과 임시 폴더의 게시 기록을 대조해 미완료 파일을 정리한다.

#### 무결성 확인과 전체 재색인

학습은 가져오기 때 저장한 원본을 사용한다. 외부 프로그램이 사진 폴더에서 파일을 바꾸거나 더하거나 지워도 학습 POST는 그 폴더를 검사하지 않는다. 예전의 동기 409 검사를 없애 접수 후에도 바로 편집할 수 있다. 관리자는 `POST /projects/:p/photos/verify`로 폴더와 색인의 차이를 확인하고 재색인으로 반영한다. 학습 작업자는 보존 원본의 SHA-256을 확인한다. 파일이 없거나 해시가 다르면 웹은 접수 응답 이후 작업 조회에서 `state=failed`, `code=photo_integrity`, `photoIds`를 받아 해당 사진을 안내한다.

관리자 화면과 도우미는 `POST /projects/:p/photos/reindex-preview`로 대상과 변경 수량을 읽는다. `registered`는 현재 등록된 장수로 `unchanged + changed + missing`이다. 재색인 후의 `indexed`는 `unchanged + changed + added`다. `projectName`과 프로젝트 번호, 장수를 대조한 뒤 `revision`을 `X-Modu-Photo-Revision` 헤더로 보내 `POST /projects/:p/photos/reindex`하면 `{indexed}`를 받는다. 프로젝트와 등록 기록 또는 폴더의 경로·내용이 달라지면 412 `photo_index_changed`를 받고 처음부터 다시 확인한다. 기존의 헤더 없는 직접 호출에는 승인 대기 중 변경 대조가 적용되지 않는다.

위치와 바이트가 그대로인 사진은 ID와 검토 기록을 유지한다. 바뀌거나 새로 생긴 사진은 새 ID를 받고 검출 상자를 다시 검토해야 한다. 사라진 사진은 색인에서 빠진다. 서버가 읽지 못하는 이미지나 지원하지 않는 폴더 구조는 먼저 복구해야 한다.

#### 사진 화면에서 사용할 조회와 이동

| 호출 | 응답과 화면 동작 |
|---|---|
| `GET /projects/:p/photos?label=OK&split=train&duplicate=false&limit=60` | 세 필터는 각각 선택 사항이다. `photoId`를 함께 지정하면 다른 필터에도 맞는 해당 사진 한 장만 돌려준다. 번호가 다른 프로젝트의 것이거나 사진을 제외했으면 빈 목록이다. 빈 label 또는 split은 미지정을 뜻한다. 검출에서 label은 상자의 종류다. 추가 시각과 사진 ID 순으로 정렬하며 다음 페이지에는 서버가 준 `nextCursor`를 보낸다. 앞쪽 사진이 지워져도 다음 사진을 건너뛰지 않는다. |
| `GET /projects/:p/photos/counts` | `{counts,duplicateCount}`로 전체 집계만 받는다. 목록 응답도 같은 프로젝트 전체 집계를 준다. 분류·검출은 저장된 집계를 읽는다. 정상 참조 검사는 묶음 변경 후 첫 조회에서 부품별 집계와 분할을 갱신한다. 이때 사진 본문은 읽지 않는다. |
| `GET /projects/:p/photos/:id/preview?size=2048` | 인증된 JPEG. 긴 변을 32~2560px로 제한하고 EXIF 방향을 적용한다. 기본 2048px다. 서버는 최근 8개를 캐시하고 ETag 재검증에 304를 준다. 목록의 `previewUrl,width,height`를 쓴다. 이전 사진은 치수가 null일 수 있다. |
| `POST /projects/:p/photo-organize/assign?prepareUndo=true` | 팀의 프로젝트 담당자·관리자가 `{selection,person}`을 보내며, `person:null`은 맡김을 푼다. 실제로 달라진 사진이 있을 때 응답에 `undoRevision`이 추가된다. 같은 사람이 같은 주소로 `{undoRevision}`만 보내면 그때 변경한 사진을 한 번에 이전 담당자에게 되돌린다. 한 장이라도 다시 맡기거나 제외했거나 이전 담당자가 라벨링 권한을 잃으면 409 `assignment_changed`로 거절한다. 기존 호출은 `prepareUndo`를 생략하며 이전과 같은 응답을 받는다. |
| `POST /projects/:p/photos/move` | 분류·정상 참조 프로젝트에 `{ids,label}`을 한 번 보낸다. null은 이름표 해제다. 전부 이동한 뒤 `{items,counts}`를 받는다. 없는 ID, 허용되지 않는 양품 지정, 파일 이동 오류에는 아무 사진도 옮기지 않는다. 검출의 상자는 기존 사진 주석 저장 경로로 수정한다. |

#### 개발 서버 측정

이미 등록된 64×64 합성 PNG가 있는 분류 프로젝트에 한 묶음을 추가했다. HTTP TestClient의 multipart POST부터 작업 조회의 완료 확인까지 잰 경과 시간이다. 사진 생성·초기 프로젝트 준비 시간은 제외했다. 각 셀은 한 번 측정한 값이며 네트워크 전송 시간은 포함하지 않는다. 이전 코드는 `d20f779a`다.

| 기존 사진 | 추가 묶음 | 이전(초) | 변경 후(초) |
|---:|---:|---:|---:|
| 438 | 1 | 18.310 | 0.102 |
| 438 | 25 | 16.106 | 0.099 |
| 438 | 100 | 31.359 | 0.111 |
| 5,000 | 1 | 200.931 | 0.094 |
| 5,000 | 25 | 230.298 | 0.088 |
| 5,000 | 100 | 218.650 | 0.084 |

같은 서버에서 학습 직전과 동일한 파일 수·SHA-256 검사 함수를 각 크기에서 세 번 실행했다. 438장은 0.0149~0.0153초, 5,000장은 0.1747~0.1814초였다. OS 캐시가 따뜻한 소형 PNG 측정값이다. 실제 고해상도 사진은 전체 바이트 수와 저장장치 읽기 속도에 따라 시간이 달라진다. 재현 명령은 `"$VISION_AI_PYTHON" -m pytest backend/tests/bench_v2_import.py -sq`다.

### 분할

서버가 정한다. 규칙은 `backend/api/v2/splits.py` 한곳에 있고 모든 과제와 두 학습 경로가 같이 쓴다. 학습에 참여하는 사진이 30장 미만이면 학습 75%·검증 25%(시험 없음), 30장 이상이면 70/15/15다. 한 학습에 쓴 사진의 split은 바이트의 SHA-256으로 `frozenTrainingSplits`에 기록하며, 이 기록에는 추가만 하고 값을 바꾸지 않는다. 이름표를 지웠다 다시 붙이거나 사진을 지웠다 다시 올려도 기록된 split으로 돌아간다. 바이트가 같은 사진, `pixelSha256`이 같은 사진, `groupKey`가 같은 사진은 한 split에 둔다. 새 사진은 목표 비율에 모자란 쪽부터 채운다. 학습을 시작할 때 상태가 기록과 다르면 422 `split_record_changed`, 한 부품이나 같은 그림이 두 split에 나뉘어 있으면 422 `split_group_divided`이며, 문장에 해당 사진과 할 일이 들어 있다. 예외는 하나다. 이상 영역에서 양품으로 학습한 사진이 불량으로 바뀌면 검증에 두며 기록은 그대로다. 학습 전 엔진에 넘길 저장 분할 manifest를 쓴다. 그래서 manifest와 폴더가 정확히 같은 집합이어야 한다는 엔진 검사가 항상 맞는다. 시험 분할이 없으면 결과는 체크포인트 선택에도 쓴 검증 분할로 계산되고 `usedForSelection: true`로 표시된다.

`GET training/estimate`, `POST training/preflight`, `GET training/catalogue`의 모델별 `passLineNotice`는 학습할 분류 모델에 합격선을 정할 수 없을 때의 한 문장이고, 정할 수 있거나 양품 이름표가 없으면 null이다. `GET training/estimate`의 `comparisonPassLineNotice`는 자동 비교의 나머지 후보만 그런 모델일 때의 문장이다. `advanced`에 `splitRatios`만(분류는 `seed`까지) 보내면 기본 학습과 같은 모델을 학습한다. 합격선이 없는 모델의 `operatingEvidence.passLine`과 `validationPolicy.passLine`은 `{cause, retrain, advice}`이며 `cause`는 `model_kind` 또는 `training_photos`다(`pass_line.py`).

`GET training/estimate`와 `POST training/preflight`의 `heldOutOutlook`은 첫 학습 전에 알려 주는 시험 불량 수다(`splits.held_out_outlook`). `{defects, minimum, need, changeable, now, enough, notice}`이며 `now`와 `enough`는 `{ratios, trainPhotos, trainDefects, validationDefects, testDefects}`다. `enough`는 검증 비율을 유지하면서 시험 불량이 `minimum`장이 되는 가장 작은 시험 비율(1% 단위)이며, 학습 비율이 시험 비율보다 작아지는 값은 넣지 않는다. `need`는 지금 비율에서 시험 불량이 `minimum`장이 되려면 있어야 하는 전체 불량 사진 수다. 시험 비율이 0이거나 비율을 바꿀 수 없으면 null이다. `enough`는 지금도 충분하거나, 그런 비율이 없거나, 첫 학습이 끝나 비율을 바꿀 수 없으면 null이다. 양품 이름표를 모르면 전체가 null이다. 실제로 사진을 나누는 함수로 계산하므로 묶음까지 반영한 수다. `notice`는 비율이 정해진 뒤 시험 불량이 `minimum`장보다 적을 때 화면에 그대로 보이는 문장이다(`designation.test_defects_missing`). 사진이 30장 이상인 프로젝트에서 `splitRatios`의 시험 비율 0은 422 `invalid_training_option`이고, 이전에 저장한 시험 비율 0은 정하지 않은 것으로 읽는다(`splits.chosen`).

### 학습과 중지

학습 시작 화면은 `GET /projects/:p/training/estimate?speed=fast`로 `{estimatedSeconds,basis}`를 받는다. 같은 서버에 저장된 완료 학습 중 과제·엔진·프로필·장치 설정·실제로 쓰는 장치(`cpu`/`cuda`)·속도·사진 수·사진 크기의 분포·이름표 수가 일치하는 원장 실측 시간의 중앙값이다. `basis.samples`에 각 실행의 초와 현재 프로젝트에서 열 수 있는 작업 ID가 있다. 다른 프로젝트의 ID는 null이다. 표본이 없으면 두 필드 모두 null이다. 진행 화면은 작업의 `stage,elapsedSeconds`를 사용한다. 작업의 `timeEstimate.basis`가 `unmeasured`(이상 영역 학습이 진행 중)이면 남은 시간 수치는 없고 `remainingSeconds`는 null이며 화면은 경과 시간과 "남은 시간은 추정하지 않습니다"만 보인다. 마지막 단계는 `finishing`이다. 이상 영역 학습은 에폭 단위의 진행이 없어 속도나 이전 기록으로 남은 시간을 맞게 말할 수 없기 때문이다.

`GET /projects/:p/training/estimate?measuredTimes=true`의 `measuredTimes`는 같은 과제에서 모델 종류별로 측정한 사진 한 장의 처리 시간입니다. 현재 프로젝트의 기록을 우선하고, 없으면 볼 수 있는 같은 과제의 다른 프로젝트를 최대 100개까지 확인합니다. 측정하지 않은 종류는 생략합니다.

대기 중인 학습의 `trainingsAhead`는 앞선 학습 수이며 `trainingsAheadSeconds`는 그 학습들의 예상 잔여 시간(초)입니다. 확인할 수 없는 값은 각각 `null`입니다. 앞선 학습의 측정 기록이 부족하거나 남은 시간이 반올림하면 0초일 때도 시간은 `null`입니다.


`speed`만 받는다. 기본 제품 설정은 EfficientNet-B0 224×224이며 `fast`는 최대 5에포크, `precise`는 최대 25에포크를 사용한다. 장치는 서버 시작 인수 `--device`(기본 auto)를 `get_device`로 해석한 값이다. 학습은 기존 `start_training` 함수를 직접 호출하고 대기열은 켜 둔다. 다른 프로젝트가 같은 장치를 쓰고 있으면 `queued`가 된다.

단계와 시간: `stage`는 엔진이 보고한 사실로만 정한다. 학습은 대기열(`waiting`), 작업자 시작 후 첫 학습 단계 보고 전(`preparing`), epoch나 step이 보고된 뒤(`training`), 모든 회차가 끝나고 모델을 저장하는 동안(`finishing`) 순서다. 가져오기 단계는 위의 업로드 진행 계약을 따른다. `createdAt`·`startedAt`·`finishedAt`은 작업 원장(job ledger)의 사건 시각이다. `startedAt`은 처음 running이 된 시각, `finishedAt`은 끝 상태가 된 시각이다. 아직 기록이 없으면 null이다(학습 시작 직후 잠깐은 `startedAt`이 null일 수 있다). `elapsedSeconds`는 서버 시계로 잰 값이라 브라우저 시계 차이의 영향을 받지 않는다. 끝난 작업에서는 더 늘지 않는다. 중지된 학습은 작업자 종료와 예약 반환이 확인되어 `stopped`가 된 직후 잠깐 `finishedAt`이 null일 수 있다(원장의 끝 사건이 조금 늦게 기록된다).

중지 계약은 기존 그대로다. cancel은 중지 의도를 기록하고 `stopping`을 돌려준다. 이후 조회에서 작업 ID가 일치하고, 기존 관찰값의 `exit_confirmed`와 `reservation_released`가 모두 참이며, 엔진 상태가 더 이상 running·stopping이 아닐 때만 `stopped`가 된다. 그 전에는 계속 `stopping`이다. `job.cancel`에 세 사실을 따로 담는다. 테스트는 cancel 뒤 관찰한 상태가 `stopping`과 `stopped`뿐이고 되돌아가지 않음을 확인한다. 새 가져오기 작업은 묶음 전체의 게시 여부를 영수증으로 확인한다.

### 결과

기존 `run_or_load_evaluation`을 직접 부른다. `correct/total`은 평가된 분할의 사진 수이고, `split`과 `usedForSelection`은 엔진의 `evaluated_split`과 `selection_overlap`이다. 틀린 사진마다 정답, 예측, 확신도를 엔진 값 그대로 담는다. `summary`는 이 세 값과 분할만으로 만든 문장이다(“정답 NG, 모델 판정 OK (확신도 55%). 검증 사진입니다.”). 조명·흠집 같은 물리적 원인은 엔진에 없으므로 만들지 않는다.

학습 접수의 202 응답은 색인 사본의 `inputReference`를 반환한다. 프로젝트 상세의 `supportsEvaluationPolling`이 참이면 모델 비교, 현장 고정 평가셋 비교, 현재 이름표 재평가는 최대 20초 뒤 202 작업 영수증을 반환할 수 있다. 같은 프로젝트의 `GET /jobs/{id}`를 조회해 `state=done`의 `result`를 표시한다. 제한 시간 안에 끝난 모델·현장 비교는 200, 재평가는 201과 기존 결과를 반환한다.

새 모델의 오답은 학습 당시 사진 ID와 이름표를 사용한다. 편집하거나 지운 사진도 모델의 결과와 보고서에는 평가 당시 상태로 남는다. 화면은 결과에 들어 있는 사진 URL을 그대로 사용한다. 기존 모델의 입력 기록 유무, 비교 가능 여부, 현재 이름표로 추가 평가하는 절차는 [모델 매니페스트 계약](model-manifests.md)에 정리했다.

### 판정

모든 분류 프로젝트에서 분류기의 최상위 이름표와 확신도를 그대로 돌려준다(`backend.engine.trainer.infer`를 서버 장치로, 체크포인트는 이 프로젝트 모델 폴더에서만 찾는다). 업로드한 원본을 프로젝트 사진으로 등록하지 않는다. 전송 중 임시 파일이 생길 수 있다. 웹의 TIFF 판정은 `?explain=true`와 함께 폼 필드 `preview=inline`을 보내며, 표시용 PNG를 응답의 `originalUrl`에 데이터 URL로 받아 서버에 미리 보기 사진을 남기지 않는다. 기존 호출과 같이 `?explain=true`만 보내면 사진과 모델이 참고한 위치의 미리 보기를 모델별 캐시에 보관한다. 모델을 삭제하면 이 캐시도 지운다. 이상 영역과 분할 마스크 등 판정에서 생성한 표시용 파일은 이 설정과 별도로 저장될 수 있다. `verdict` 규칙은 한 곳([backend/api/v2/verdict.py](../../backend/api/v2/verdict.py))에 있다.

1. 정상 클래스: 프로젝트에 기록된 정상 이름표(`normalLabel`, 이름을 바꾸기 전의 이름도 포함, 대소문자 무시)와 같은 모델 클래스다. 기록이 없거나 모델 클래스 중에 없으면, 모델에 기록된 클래스 역할이나 `backend/engine/class_semantics.py`의 이름 규칙(ok, good, normal, pass, 정상, 정상품, 양품, 합격 등)을 쓴다.
2. 정상 클래스가 없으면 `null`이다(이름표가 곧 답: 기록 없는 좋음/나쁨, 나사/너트/와셔).
3. 확신도가 `reviewThreshold`(기본 0.6)보다 낮으면 `REVIEW`다.
4. 그 밖에는 최상위 이름표가 정상 클래스이면 `OK`, 아니면 `NG`다.

기본값 0.6은 두 이름표일 때 거의 반반(0.5)인 판정을 사람이 보게 하는 값이다. 세 개 이상이면 확신도가 더 낮게 나오기 쉬우므로 프로젝트마다 바꿀 수 있다. 0으로 두면 REVIEW는 없다. 시험용 smoke 모델은 확신도가 0.55~0.6이라 기본값에서 REVIEW가 난다(아래 실행 원문).

**이름표 역할.** `normalLabel`은 만들 때 정할 수 있다. 이때는 아직 이름표가 없으므로 이름만 기록하고, 그 이름(대소문자 무시)의 이름표가 들어오면 적용된다. 나중에 바꿀 때는 있는 이름표여야 한다(없으면 404). 정상 이름표의 이름을 바꾸면 역할이 새 이름으로 옮겨진다. 옛 이름도 기억해서, 바꾸기 전에 학습한 모델의 클래스도 정상으로 판정한다. 정상 이름표만이 아니라 모든 이름표의 옛 이름을 기억하며, 저장된 평가는 그 기록으로 읽는다. 그래서 이름을 바꾸는 것만으로는 놓친 불량 수, 불량 수, 판정이 달라지지 않는다. 저장된 평가, 모델, 보관 기록(놓친 불량, 이름표 확인 요청, 제외한 사진, 불량 정의서)이 다른 이름표의 이름으로 아는 이름과 정상 이름표의 옛 이름은 다른 이름표가 가질 수 없다. 이름 바꾸기, 새 이름표, 새 이름표를 만드는 사진 이동과 가져오기와 재색인이 모두 409 `label_name_used`로 거절하며 `details.label`에 그 이름을 적는다. 이름표는 자기 옛 이름으로 돌아갈 수 있고, 지운 이름표는 마지막 이름으로 다시 만들 수 있다. 옛 이름의 기록이 없는 이전 버전의 프로젝트에서는 누구의 이름이었는지 알 수 없으므로 위의 기록에 있는 이름을 모두 거절한다. 어시스턴트의 승인 카드도 같은 규칙을 쓴다. 정상 이름표를 지우면(빈 이름표만 지울 수 있다) 역할도 없어진다. 확인을 기다리는 사진이 있는 이름표는 정상 이름표로 바꿀 때 409 `good_label_waiting`이며 `details`에 `openRequests`(이름표 확인 요청이 열린 사진 수)와 `unsettledMisses`(모델이 놓친 불량으로 남은 사진 수)를 적는다. 제외한 사진도 센다. 열린 요청은 먼저 끝내야 한다. `openRequests`가 0이면 같은 `PATCH`에 `unsettledMisses`를 그 수와 같게 보내 바꿀 수 있고, 그 사이 수가 달라졌으면 새 수로 다시 거절한다. 사람이 확인하는 수이므로 어시스턴트의 도구에는 이 값이 없다. 바꾸면 접근 이력에 `good_label_with_missed_defects`(전후 이름표, 수, 100장까지는 사진 번호)가 남는다. 놓친 불량의 기록은 그대로이며 두 사람이 확정할 때까지 불량으로 센다. 양품 이름표를 처음 정하거나 바꾸면 저장된 모든 모델의 평가를 새 이름표로 다시 읽어, 결과 화면이 놓친 불량으로 세는 사진을 모두 기록한다. 평가는 프로젝트를 잠그기 전에 읽으므로 그동안 저장, 목록, 라인 검사는 기다리지 않는다. 바꾸는 요청은 읽기가 끝난 뒤 응답하며, 새 이름표와 기록은 함께 저장된다. 업데이트한 뒤 첫 시작에서는 시작을 마친 다음에 읽으며, 끝날 때까지 불량을 양품으로 바꾸는 요청은 409 `missed_defects_unread`로 거절한다. 이름표를 돌려주는 모든 응답(Project, 이름표·사진 지우기 응답)에 `normalLabel`과 `reviewThreshold`가 함께 온다.

### 프로젝트 지우기

`DELETE /projects/:p`는 프로젝트를 **영구히** 지운다. 휴지통은 없고 v2로는 되살릴 수 없다(서버 디스크 백업이 있으면 운영자가 그 폴더를 되돌릴 수 있다). 디스크에서 하는 일은 다음 순서다.

1. 학습·가져오기가 진행 중이면 409로 거절한다. 기존 데스크톱 화면이 이 프로젝트를 현재 프로젝트로 열어 두었으면 409 `project_open`이다. 서버 프로젝트 폴더 바로 아래에 있지 않은 프로젝트(기존 데스크톱이 다른 위치에 만든 것)도 409 `project_outside_root`로 지우지 않는다.
2. 프로젝트 폴더를 같은 상위 폴더의 숨김 이름 `.deleted-<id>-<임의>`로 한 번에 옮긴다(원자적 이름 바꾸기). 그래서 반쯤 지워진 프로젝트가 목록에 보이거나 열리는 일이 없다.
3. 그 폴더를 통째로 지운다. 여기에는 `project.json`, 사진(`v2/photos`, `v2/unlabeled`), v2 상태, 학습한 모델·체크포인트·평가 결과(`models/`), 저장 분할(`dataset/splits`), 보고서와 주석 폴더가 모두 들어 있다. 다른 프로젝트의 폴더는 건드리지 않는다.

응답의 `removed`는 지우기 전에 센 사진 수, 완료 모델 수, 학습 실행 수, 가져오기 수, 바이트 수다. 결정 기록을 읽을 수 있으면 두 번째 사람을 기다리던 결정 수 `secondChecks`와 아무도 확정하지 않은 재검 수 `undecided`를 더한다. 두 수는 지금 설정과 지금 판정으로 센다. 두 사람 확인을 켠 프로젝트에서 확인을 마치지 않은 판정은 `secondChecks`에, 저장된 판정은 합격이지만 지금 합격으로 내보내지 않는 기록(`handoutStop`)은 `undecided`에 들어간다. 같은 수를 프로젝트 폴더들 옆의 `deleted-projects.jsonl`에 `{at, project, name, by, photos, models, secondChecks, undecided}` 한 줄로 남긴다(`null`은 읽지 못함). `complete: false`면 숨김 폴더 일부가 남았다는 뜻이다(목록에는 나오지 않는다). 폴더 밖에 남는 것은 `kept`에 적힌 기록뿐이다. 사진이나 모델 파일은 없다.

- `job_ledger`: 작업 원장의 학습·가져오기 작업 행(상태, 시각, 프로젝트 폴더 경로가 담긴 명세)
- `import_index`: 가져오기 색인의 revision 행(상대경로와 파일 해시)
- `local_training_journals`: 사용자 데이터 폴더 `local_jobs/`의 학습 작업 기록 사본
- `project_location_registry`: 프로젝트 id와 폴더 위치 행. 폴더가 없으므로 그 id는 이후 404다

이 기록들을 정리하는 기능은 아직 없다.

## 제안과 달라진 점

| 제안(api-journey.md) | 구현 | 이유 |
|---|---|---|
| `Project.resume`에 `start` 포함 | `photos`·`train`·`results`만 | 이미 만든 프로젝트가 시작 화면으로 돌아갈 일이 없다 |
| 갤러리 ID는 프로젝트의 image_uuid | v2가 준 임의 id(`p_<32hex>`) | 엔진의 image_uuid는 상대경로에서 만들어서 이름표를 바꿔 파일이 옮겨지면 달라진다. 이름표 변경에도 id가 유지되어야 한다 |
| 이름표 변경은 `metadata/class-override` | 파일을 이름표 폴더 사이로 옮김 | override로는 이름표를 “없음”으로 만들 수 없다. 폴더 분류 엔진은 빈 폴더도 클래스로 읽으므로, 실제 폴더 구성이 곧 학습 클래스가 되게 했다. 빈 이름표 폴더는 지운다 |
| PATCH 본문 `{annotation, expectedRevision}` → `{photo, revision}` | `{label}` → `{photo, counts}` | 분류만 구현한다. 사진 단위 revision 비교 대신 프로젝트 잠금으로 쓰기를 직렬화하고, 학습·가져오기 중 변경은 409로 막는다 |
| `PUT /projects/:p/split` | 없음. 서버가 정함 | 과제 조건(서버가 분할 결정). 프런트 화면에도 분할 조작이 없다 |
| import는 ZIP을 만들어 artifacts/uploads→imports/archive | 파일을 프로젝트 사진 폴더에 바로 쓰고 기존 폴더 import 작업으로 색인 | 같은 import 엔진을 쓰면서 ZIP 생성·업로드·압축 해제 단계를 없앴다. 이름표 변경으로 파일을 옮겨야 하므로 사진 폴더를 v2가 소유한다 |
| Idempotency-Key로 import 중복 방지 | 같음(헤더). 같은 키·같은 내용은 처음 Job, 다른 내용은 409 | 키 없이 다시 보내면 사본이 `duplicateOf`로 표시된다 |
| `POST /training {preset, datasetVersion?}` | `{speed: "fast"\|"precise"}` | 엔진에 프리셋이 둘뿐이다. 데이터 버전 선택은 아직 화면에 없다 |
| `Job.state`에 `stopping` | 같음. `job.cancel`에 세 사실을 추가 | 중지 완료 근거를 숨기지 않기 위해 |
| `GET results {split}`, 불일치 시 오류 | split 인자 없음. 엔진이 고른 분할과 선택 겹침 여부를 돌려줌 | 엔진은 test가 있으면 test, 없으면 val로만 평가한다. 분할 선택을 엔진에 넘기려면 평가 캐시 키까지 바꿔야 해서 이번 범위에서 뺐다 |
| `Review.summary` | `Mistake.summary` (사실만) + `confusion` | 엔진에 있는 사실만 쓴다는 조건 |
| `Judgment.confidence: number\|null`, `verdict: OK\|NG\|REVIEW` | `verdict: OK\|NG\|REVIEW\|null`. `modelId`, `name` 추가 | 검사 흐름은 정상 이름표가 없으면 판정 없이 끝나서(502) 분류기 결과를 직접 쓴다. REVIEW는 프로젝트의 확신도 기준으로만 낸다 |
| 오류 `{code, message, jobId?}` | `{code, message}` | jobId가 필요한 오류가 아직 없다 |
| 썸네일 | 새 경로 `GET .../photos/:id/thumbnail` | 기존 thumbnail_url은 쿼리에 절대경로를 담는다 |

## 기존 코드 변경 (새 패키지 밖)

후속 수정은 `backend/api/v2/`, 그 테스트, `journey_smoke.py`, 이 문서만 바꿨다. 아래는 첫 판의 변경이다.


- `backend/main.py`
  - v2 라우터 등록과 v2 오류 처리기 설치(`install_error_handlers`). 오류 처리기는 `/api/v2` 경로에서만 `{code, message}`를 쓰고, 다른 경로에서는 FastAPI 기본 처리기에 그대로 넘긴다.
  - `ProjectContextMiddleware`: v2 프로젝트 경로에서는 헤더 대신 경로의 프로젝트 id를 해석하고, 응답의 `X-Vision-Context`를 생략하며, 모르는 프로젝트를 v2 형태 404로 답한다. 처음에는 별도 미들웨어로 만들었다. 하지만 owned launch 승인 코드(`backend/engine/original_*_request.py`)가 미들웨어 체인을 정확히 검사해서 모르는 고리를 거절했다(`test_original_desktop_auth_denial.py` 13건 실패). 그래서 기존 미들웨어 안에 몇 줄로 넣었다.
  - `ProjectContextMiddleware`·`ProjectStorageScopeMiddleware`: 프로젝트를 명시하지 않는 `/api/v2/projects`(목록·생성)는 프로젝트 해석에서 제외했다. 제외하지 않으면 해석이 없을 때 전역 현재 프로젝트를 정하려고 “Default Project”를 만든다.
  - `run_server`: `--device` 값을 `app.state.device_preference`에 저장한다. 이전에는 이 인수가 어디에도 쓰이지 않았다(api-journey.md: `--device cpu`인데 /health가 mps). v2만 이 값을 읽고, 기존 경로의 동작은 그대로다.
- `backend/api/routes_evaluation.py`: `run_or_load_evaluation`에 `local_device` 키워드를 더했다(기본 None이면 이전과 같이 `get_device()`). **알려진 문제:** 기존 `/api/evaluation/results`는 `device`를 주면 공통 원격 평가로 분기해서 422로 거절한다. 이 동작은 바꾸지 않았다. v2는 `device` 대신 `local_device`로 서버 장치에서 로컬 평가한다.
- `scripts/rebuild/journey_smoke.py`: `--v2` 모드 추가. 인수 없이 실행하면 이전과 같다.

Pydantic 모델을 FastAPI 시그니처(본문·응답 모델)로 쓰지 않아 renderer 생성 타입은 바뀌지 않는다. `python scripts/generate_api_types.py --check` → `API types are current`.

## 두 프로젝트를 섞어 호출할 때

테스트(`test_two_projects_interleave_without_crossing`)는 두 스레드에서 두 프로젝트의 가져오기, 목록, 이름표 변경을 번갈아 실행한다. 각 프로젝트가 자기 이름표만 보고, 한쪽 id가 다른 쪽에서 404이며, 각 `source_dataset_dir`가 자기 사진 폴더이고, 전역 `app.state.current_project`가 처음부터 끝까지 설정되지 않음을 확인한다. v2가 부르는 기존 함수는 `get_current_project(request)`, `active_project_models_dir()`, 저장 분할 경로, 주석 경로를 모두 요청 범위 값(`request.state`와 contextvar)으로 읽는다. 프로젝트 상태 파일은 프로젝트별 잠금으로 쓴다.

프로세스 전역으로 남은 곳은 정확히 다음과 같다.

- 학습 작업 관리자(`training_job_manager`)와 장치 예약은 프로세스 하나에 하나다. 두 프로젝트의 학습은 섞이지 않지만 같은 장치를 차례로 쓴다(뒤의 것은 `queued`). 학습 상태 조회의 프로젝트 소유 확인은 v2 상태 파일로 한다. 기존 `/api/training/status`·`/jobs`는 로컬 모드에서 다른 프로젝트 작업도 돌려준다(`_record_in_request_project`가 계정 없는 요청은 참). v2는 이 함수를 소유 확인에 쓰지 않는다.
- 장치 선택(`--device`, `get_device`)은 서버 전체 설정이다.
- 가져오기 작업 조정자 `app.state.dataset_imports`는 공유되지만 작업과 색인을 프로젝트 키로 나눈다.
- `POST /api/v2/projects`가 지나는 `ProjectMaintenanceMiddleware`는 이 요청에 프로젝트가 없어서 전역 현재 프로젝트가 있으면 그 프로젝트의 유지보수 잠금을 확인한다. 쓰기는 하지 않지만, 그 프로젝트가 마이그레이션 중이면 423이 날 수 있다.
- 기존 renderer가 같은 프로젝트를 열어 둔 경우 v2가 원본 폴더를 연결할 때 전역 `current_project` 사본을 새 값으로 갱신한다. 프로젝트 전환은 하지 않는다.
- 토큰 하나가 모든 프로젝트에 접근한다. 사용자별 프로젝트 권한은 세션 로그인 작업에서 정한다.

## web/src/api/types.ts와의 차이 (프런트 어댑터가 흡수)

서버 계약을 단순하게 유지했으므로 다음은 어댑터에서 바꿔 쓴다.

- 작업 종류: 프런트 `goodbad`·`kinds`는 서버 `classification`, `location`은 `detection`이다. 좋음/나쁨 구분(`Label.tone`)은 서버 데이터가 아니다.
- 프로젝트: `Project.status`·`reached`, `ProjectSummary.statusText`·`badge`는 서버의 `resume`·`latestJob`·`latestModelId`로 어댑터가 만든다. `cover`는 `coverUrl`이다. `markStep`, 예제 프로젝트(`getSampleInfo`, `createSampleProject`)는 서버에 없다.
- 사진: `Photo.file`·`url`은 `name`·`thumbnailUrl`이다. 세션 로그인 전까지 썸네일 요청에도 토큰 헤더가 필요하다. 그래서 `<img src>`로 바로 쓸 수 없고 어댑터가 fetch해 blob URL로 바꿔야 한다.
- 데이터셋: `ClassificationDataset {photos, labels[{id, name, photoIds}], unlabeled}`는 사진 목록의 모든 쪽과 `counts`로 어댑터가 만든다(이름표 id는 이름). `movePhotos(여러 장)`는 사진마다 PATCH한다. `removePhotos`는 `POST …/photos/delete`, `removeDuplicates`는 `duplicateOf`가 있는 사진을 같은 호출로, `addLabel`은 `POST …/labels`다. 빈 이름표는 폴더 없이 v2 상태에만 있다.
- 가져오기: `ImportInput.labelId`는 `label` 필드, 진행률 `onProgress`는 업로드 진행률(브라우저)과 Job 조회다. `ImportResult.added`·`unlabeled`는 `job.import.added`와 `counts.unlabeled`다.
- 학습: `Speed` 세 값(빠르게·보통·꼼꼼하게)은 서버 두 값(`fast`·`precise`)으로 줄인다. `TrainingOptions.imageSize`·`device`는 서버가 정하므로 보내지 않는다. `getTrainingPlan`(예상 시간)은 없다. `TrainingJob`의 숫자 단계는 `Job.stage`(waiting/preparing/training/finishing)에서, `stageFraction`은 `epoch/epochs`(또는 `step/steps`)에서, 경과 시간은 `elapsedSeconds`에서, `trainCount`·`validationCount`는 `counts`에서 만든다. 남은 시간은 서버에 없다. `status: 'cancelled'`는 `stopped`이고, `stopping`이 추가로 있다. `getTrainingJob(jobId)`·`cancelTrainingJob(jobId)`는 프로젝트 id도 필요하다. `watch*`는 조회 반복으로 구현한다.
- 결과: `Results.score`·`headline`·`facts`·`advice`·`metrics`는 화면 문장이므로 어댑터가 `correct/total`, `split`, `usedForSelection`, `confusion`으로 만든다. `WrongPhoto.reason`에는 `summary`를 쓴다. `marks`와 `suspectLabel`은 엔진 근거가 없어 비운다. `resolveWrongPhoto`의 `relabel`은 PATCH다. `similar`·`keep`은 서버에 없다.
- 판정: `JudgeResult.tone`·`verdict`(문장)·`seconds`·`marks`는 `Judgment.prediction`·`confidence`·`verdict`로 만든다. `listTestSamples`는 없다.
- 오류: `ApiError(code, message, details)`의 details에는 가져오기라면 `job.import.skipped`를 쓴다.

## 후속 수정으로 프런트에서 걷어낼 수 있는 것

웹 어댑터(`web/src/api/http/`)와 화면은 이번 작업에서 고치지 않았다. 각 수정으로 없앨 수 있는 우회와 “준비 중” 막음은 다음과 같다.

| 수정 | 걷어낼 수 있는 우회·막음 |
|---|---|
| 1. 판정 (이전 판) | 판정 502(“모델이 한 장의 판정을 돌려주지 않았습니다.”)를 그대로 보여 주던 경로. 판정 매핑(`mapping.ts`의 `judgmentFromServer`)은 `verdict: null`을 받아 이름표만으로 결과를 보이게 바꾼다. (이번 판에서 `REVIEW`가 다시 올 수 있다. 아래 표 참고.) 시험의 `정상/불량` 폴더 고정도 `좋음/나쁨`·세 종류로 넓힐 수 있다 |
| 2. 가져오기 | `mapping.ts`의 `importPaths`(어댑터가 상위 폴더를 먼저 벗기는 판단)와 `index.ts`의 `importPaths(...)` 호출. 원래 상대경로를 그대로 보내면 된다 |
| 3. variant | `taskKindOf`의 이름표 수 짐작과 브라우저에 기억한 `rememberedKind`(`remember(KIND_KEY…)`). 만들 때 `variant`를 보내고 `listProjects`·`getProject`에서 `p.variant`를 읽는다. 기존 프로젝트는 PATCH로 한 번 채울 수 있다 |
| 4. 작업 시간·단계 | `trainingJobFromServer`의 `stage`(대기 1, 그 외 2)와 `elapsedSeconds: null`. `stage`(waiting/preparing/training/finishing)로 네 단계를 그대로 채우고 `elapsedSeconds`로 지난 시간을 보여 줄 수 있다. 남은 시간(`minutesLeft`)은 여전히 서버에 없다 |
| 5. 사진·이름표 | `capabilities.removePhotos`, `removeDuplicates`, `emptyLabels`를 true로. `ClassificationBoard`의 “빼기 · 준비 중”, “이름표 추가는 준비 중이에요”, 틀린 사진 행동의 “· 준비 중” 중 사진 빼기에 해당하는 것. 중복 정리는 `duplicateOf`가 있는 사진 id를 `POST …/photos/delete`로 한 번에 보낸다 |
| 6. 결과 사진 | 어댑터가 처음 본 사진을 기억해 결과의 `photo: null`을 메우던 우회(`index.ts`의 `wrongPhotos` 맵). 결과의 `photo`가 사진 id로 채워진다. `stale: true`면 “학습 뒤 사진이 바뀌었다”를 보일 수 있다 |

## 이번 판에서 프런트가 바꿀 것

| 항목 | 프런트가 할 일 |
|---|---|
| 판정 REVIEW (**먼저 필요**) | `judgmentFromServer`는 지금 `verdict`가 OK가 아니면 모두 ‘불합격’으로 보인다. 기본 기준 0.6이 켜져 있으므로, 정상 이름표가 있는 프로젝트에서 확신이 낮은 판정이 그대로 ‘불합격’으로 보인다. `'REVIEW'`를 `tone: 'recheck'`(types.ts의 `Verdict`에 이미 있다)와 “다시 보기” 문구로 받아야 한다. 기준을 바꾸는 화면이 생기기 전에는 `PATCH /projects/:p {reviewThreshold}`로 조정할 수 있다 |
| 이름표 역할 | 좋음/나쁨 프로젝트를 만들 때 `normalLabel`(예: ‘좋음’)을 보내거나, 나중에 `PATCH /projects/:p {normalLabel}`로 정한다. `Project.normalLabel`로 `Label.tone`(ok/bad)을 채울 수 있다. 그러면 좋음/나쁨 판정이 `verdict: null`(종류처럼 보이던 것) 대신 합격·불합격·다시 보기로 온다. 이름표 이름 바꾸기·지우기 뒤에는 응답의 `normalLabel`을 다시 읽는다 |
| 프로젝트 이름 바꾸기·지우기 | `PATCH /projects/:p {name}`, `DELETE /projects/:p`. 지우기 확인 대화에 “되돌릴 수 없음”과 응답의 `removed`(사진 수·모델 수)를 쓴다. 409 `training_running`·`import_running`이면 먼저 멈추라고 안내한다. `types.ts`의 `Api`에는 아직 `renameProject`·`deleteProject`가 없다 |
| 재전송 방지 | `importPhotos` 한 번(드롭 한 번)마다 키를 만들어(예: `crypto.randomUUID()`) `Idempotency-Key` 헤더로 보내고, 네트워크 오류로 다시 보낼 때 같은 키를 쓴다. `idempotentReplay: true`면 같은 Job을 이어서 조회한다 |

## 네 화면에 아직 빠진 것

- **시작:** 예제 프로젝트, 최근 프로젝트의 정확한 진행 문구. 분할의 실제 흐름. 지운 프로젝트의 원장·색인 기록 정리.
- **사진과 이름표:** 큰 폴더의 업로드 재개, 이름표 합치기. 분할 마스크 저장.
- **만들기:** 남은 시간, 진행 이벤트 스트림(지금은 조회 반복), Linux 제품 환경에서 사전학습 가중치 취득·이용 조건 확인.
- **확인하고 쓰기:** 검증·시험 분할을 골라 보기, 바뀐 사진으로 다시 평가하려면 다시 학습해야 한다(`stale`), REVIEW 기준을 정할 근거(검증 사진의 확신도 분포 미리보기), 시험 사진 목록, 폴더 일괄 검사(inspections)와 결과 저장, 모델 내보내기. 틀린 사진에 작업자 원인 메모를 남기는 저장소.
- **공통:** 서버 재시작 뒤 진행 중이던 v2 가져오기 작업의 표시(엔진은 interrupted로 남기고 v2는 failed로 보인다).

## 실행 원문

### pytest

```text
$ "$PY" -m pytest backend/tests/test_api_v2.py -q -p no:cacheprovider
....................                                                     [100%]
20 passed, 1 warning in 53.08s
```

이번 판으로 세 번 실행해 모두 통과했다(53.1초, 50.2초, 51.7초). 다른 작업자의 학습이 같은 컴퓨터에서 돌고 있어 이전 판보다 느리다. 이번에 더한 시험은 판정 규칙 단위 시험, 기록한 정상 이름표(좋음/나쁨)로 합격·불합격·REVIEW와 이름 바꾸기·지우기 뒤 역할, 기본 기준의 이름 규칙 판정, 재전송 방지, 프로젝트 지우기(학습 중 409, 데스크톱이 연 프로젝트 409, 다른 프로젝트 유지)다. 1 warning은 starlette의 `import multipart` 경고다.

### journey_smoke.py --v2 (별도 프로세스의 실서버, GPU 접근 차단)

이번 판이다. 첫 프로젝트는 `normalLabel: "OK"`로 만들고, 같은 키로 가져오기를 다시 보내 replay를 확인한다. 기본 기준에서 REVIEW, `reviewThreshold: 0`에서 OK/NG를 확인한다. 이어서 세 종류(나사/너트/와셔) 프로젝트를 만든다. 상위 폴더 `부품/` 아래 `.DS_Store`·`memo.txt`를 섞어 가져오고, 빈 이름표를 만들었다 지운 뒤 학습하고 판정한다. 그다음 이름을 바꾸고 프로젝트를 지운다. 같은 서버에서 이어서 실행한 기존 경로 여정(`journey_smoke.py`, 인수 없음)도 `PASS 14.86s`로 끝났다.

```text
GET /health 200 0.028s
POST /api/v2/projects 201 0.006s
POST /api/v2/projects/5994fc4d/imports 202 0.043s
POST /api/v2/projects/5994fc4d/imports 202 0.015s
resend True idempotentReplay True
GET /api/v2/projects/5994fc4d/jobs/3786a227ce424eb1bff97a4f927eec47 200 0.037s
  import running indexing epoch None elapsed 0.1
GET /api/v2/projects/5994fc4d/jobs/3786a227ce424eb1bff97a4f927eec47 200 0.031s
  import done done epoch None elapsed 0.1
GET /api/v2/projects/5994fc4d/photos 200 0.004s
counts {"total": 16, "train": 12, "val": 4, "test": 0, "unlabeled": 0, "labels": {"NG": 8, "OK": 8}}
PATCH /api/v2/projects/5994fc4d/photos/p_31ee1e12c1df4cceb85724a88fd00f8f 200 0.005s
PATCH /api/v2/projects/5994fc4d/photos/p_31ee1e12c1df4cceb85724a88fd00f8f 200 0.005s
thumbnail 200 image/jpeg 693 bytes
POST /api/v2/projects/5994fc4d/training 202 0.053s
GET /api/v2/projects/5994fc4d/jobs/job_1796099842_32b3d1 200 0.018s
  training running preparing epoch 0 elapsed None
GET /api/v2/projects/5994fc4d/jobs/job_1796099842_32b3d1 200 0.014s
  training running preparing epoch 0 elapsed 1.0
GET /api/v2/projects/5994fc4d/jobs/job_1796099842_32b3d1 200 0.009s
  training running preparing epoch 0 elapsed 2.0
GET /api/v2/projects/5994fc4d/jobs/job_1796099842_32b3d1 200 0.008s
  training running preparing epoch 0 elapsed 3.0
GET /api/v2/projects/5994fc4d/jobs/job_1796099842_32b3d1 200 0.010s
  training running finishing epoch 1 elapsed 4.0
GET /api/v2/projects/5994fc4d/jobs/job_1796099842_32b3d1 200 0.013s
  training running finishing epoch 1 elapsed 5.1
GET /api/v2/projects/5994fc4d/jobs/job_1796099842_32b3d1 200 0.253s
  training done done epoch 1 elapsed 5.9
times 2026-12-01T04:37:23.064Z 2026-12-01T04:37:28.946Z 5.9 s
GET /api/v2/projects/5994fc4d/models/job_1796099842_32b3d1/results 200 0.041s
results val usedForSelection True 3 / 4 correct
mistakes [('NG-4.png', 'NG', 'OK', 0.6124)]
GET /api/v2/projects/5994fc4d/photos 200 0.006s
POST /api/v2/projects/5994fc4d/models/job_1796099842_32b3d1/predict 200 0.180s
prediction OK confidence 0.5961 verdict REVIEW
PATCH /api/v2/projects/5994fc4d 200 0.006s
POST /api/v2/projects/5994fc4d/models/job_1796099842_32b3d1/predict 200 0.171s
reviewThreshold 0: prediction OK verdict OK
POST /api/v2/projects/5994fc4d/training 202 0.047s
GET /api/v2/projects/5994fc4d/jobs/job_1796099849_94d3a4 200 0.011s
  training running preparing epoch 0 elapsed None
GET /api/v2/projects/5994fc4d/jobs/job_1796099849_94d3a4 200 0.012s
  training running preparing epoch 0 elapsed 1.0
GET /api/v2/projects/5994fc4d/jobs/job_1796099849_94d3a4 200 0.014s
  training running preparing epoch 0 elapsed 2.0
GET /api/v2/projects/5994fc4d/jobs/job_1796099849_94d3a4 200 0.025s
  training running preparing epoch 0 elapsed 3.1
GET /api/v2/projects/5994fc4d/jobs/job_1796099849_94d3a4 200 0.014s
  training running training epoch 1 elapsed 4.1
POST /api/v2/projects/5994fc4d/training 409 0.010s
POST /api/v2/projects/5994fc4d/jobs/job_1796099849_94d3a4/cancel 202 0.017s
cancel requested stopping {"requested": true, "exitConfirmed": false, "reservationReleased": false}
GET /api/v2/projects/5994fc4d/jobs/job_1796099849_94d3a4 200 0.007s
  training stopping stopping epoch 1 elapsed 4.1
GET /api/v2/projects/5994fc4d/jobs/job_1796099849_94d3a4 200 0.009s
  training stopping stopping epoch 1 elapsed 5.1
GET /api/v2/projects/5994fc4d/jobs/job_1796099849_94d3a4 200 0.009s
  training stopped stopped epoch 1 elapsed 5.7
cancel stopped {"requested": true, "exitConfirmed": true, "reservationReleased": true}
GET /api/v2/projects/5994fc4d/models/job_1796099849_94d3a4/results 409 0.007s
GET /api/v2/projects/00000000/photos 404 0.002s
POST /api/v2/projects 201 0.005s
POST /api/v2/projects/1085f0c1/imports 202 0.033s
skipped [{'name': '.DS_Store', 'reason': 'hidden'}, {'name': 'memo.txt', 'reason': 'not_image'}]
GET /api/v2/projects/1085f0c1/jobs/878d936cda3e4bea91c1be7bf235c76b 200 0.021s
  import running indexing epoch None elapsed 0.0
GET /api/v2/projects/1085f0c1/jobs/878d936cda3e4bea91c1be7bf235c76b 200 0.029s
  import done done epoch None elapsed 0.0
GET /api/v2/projects/1085f0c1/photos 200 0.004s
counts {"total": 12, "train": 9, "val": 3, "test": 0, "unlabeled": 0, "labels": {"나사": 4, "너트": 4, "와셔": 4}}
POST /api/v2/projects/1085f0c1/labels 201 0.004s
DELETE /api/v2/projects/1085f0c1/labels/%EB%B3%BC%ED%8A%B8 200 0.004s
POST /api/v2/projects/1085f0c1/training 202 0.038s
GET /api/v2/projects/1085f0c1/jobs/job_1796099857_3b2753 200 0.009s
  training running preparing epoch 0 elapsed None
GET /api/v2/projects/1085f0c1/jobs/job_1796099857_3b2753 200 0.009s
  training running preparing epoch 0 elapsed 1.0
GET /api/v2/projects/1085f0c1/jobs/job_1796099857_3b2753 200 0.012s
  training running preparing epoch 0 elapsed 2.0
GET /api/v2/projects/1085f0c1/jobs/job_1796099857_3b2753 200 0.007s
  training running preparing epoch 0 elapsed 3.0
GET /api/v2/projects/1085f0c1/jobs/job_1796099857_3b2753 200 0.008s
  training running finishing epoch 1 elapsed 4.0
GET /api/v2/projects/1085f0c1/jobs/job_1796099857_3b2753 200 0.216s
  training done done epoch 1 elapsed 4.9
GET /api/v2/projects/1085f0c1/models/job_1796099857_3b2753/results 200 0.033s
results 1 / 3 correct stale False
POST /api/v2/projects/1085f0c1/models/job_1796099857_3b2753/predict 200 0.161s
prediction 너트 confidence 0.3645 verdict None
PATCH /api/v2/projects/1085f0c1 200 0.005s
DELETE /api/v2/projects/1085f0c1 200 0.019s
deleted {"deleted": "1085f0c1", "name": "부품 종류", "removed": {"photos": 12, "models": 1, "trainingRuns": 1, "imports": 1, "bytes": 224024448}, "recoverable": false, "complete": true, "kept": ["job_ledger", "import_index", "local_training_journals", "project_location_registry"]}
GET /api/v2/projects/1085f0c1 404 0.001s
PASS 20.86s
```

## 불량 위치 찾기

프런트의 `location`은 프로젝트 생성 시 `task: "detection"`을 보낸다. 아래 경로의 기준은 `/api/v2/projects/{p}`이다.

| 화면 동작 | 요청과 응답 |
|---|---|
| 사진 가져오기 | 기존 multipart `POST /imports`와 작업 조회를 쓴다. 폴더명으로 클래스를 만들지 않는다. 각 사진은 `reviewed:false, revision:0, boxes:[]`로 시작한다. COCO·YOLO 주석 폴더 가져오기는 지원하지 않는다. |
| 불량 종류 | 프로젝트의 `labels`가 종류 목록이다. 기존 `POST /labels`, `PATCH /labels/{name}`, `DELETE /labels/{name}`로 관리한다. 이름 변경과 삭제의 기존 경로는 일반 이름의 호환용이며 새 클라이언트는 `?label=`로 이름을 보낸다. 이름 변경 시 박스의 `cls`와 사진 revision도 바뀐다. 박스가 남으면 삭제는 409다. |
| 사진과 박스 | `GET /photos`의 페이지마다 기존 Photo 필드와 `width,height,originalUrl,boxes,reviewed,revision`을 읽는다. 원본과 썸네일은 EXIF 회전을 적용한다. `Box={id,cls,x,y,w,h}`의 원점은 표시한 원본의 왼쪽 위이고 단위는 픽셀이다. 어댑터에서 x·w는 width로, y·h는 height로 나눈 뒤 100을 곱한다. 저장할 때는 역변환한다. |
| 사진 한 장 저장 | `PUT /photos/{id}/annotation` 본문은 `{revision,reviewed,boxes}`이며 전체 박스를 교체한다. 응답은 `{photo,counts}`이다. 결함 없는 사진은 `reviewed:true,boxes:[]`로 보낸다. 409 `revision_conflict`이면 최신 사진을 다시 읽고 편집자가 내용을 확인한다. |
| 준비 상태 | `counts.total,reviewed,boxesPerClass,train,val,ready,code,reason,warnings`를 쓴다. 확인한 사진 10장과 그중 박스 한 개 이상이 필요하다. 학습도 같은 기준으로 422를 반환한다. 확인한 사진에서 15개 미만인 종류의 `warnings:[{cls,count}]`는 안내다. 확인한 박스가 없는 종류는 프로젝트에 남고 모델 클래스 목록에서 빠진다. train·val은 서버가 분할을 정한 뒤 집계된다. |
| 만들기 | `POST /training`에 `speed:"fast"` 또는 `"precise"`를 보낸다. 작업 조회·취소·장치 해제는 분류와 같은 계약이다. 서버가 확인한 사진을 위의 분할 규칙으로 나눈다. 시험 사진이 있으면 결과는 시험 사진으로 잰다. |
| 결과 | `GET /models/{id}/results`는 `modelId,split,usedForSelection,totalPhotos,evaluatedAt,stale,confidenceThreshold,iouThreshold,perClass,mistakes`를 준다. `perClass[name]={found,missed,false}`는 객체 수다. `mistakes[]`의 `photoId,name,width,height,missed[],false[]`로 해당 사진에 표시한다. 두 배열 모두 `{cls,x,y,w,h,confidence}`이며 놓친 정답의 confidence는 null이다. 모델 기준을 넘은 후보를 점수순으로 같은 종류의 남은 정답 중 IoU가 가장 큰 하나와 짝짓는다. IoU 0.5 이상은 found다. |
| 새 사진 확인 | `POST /models/{id}/predict`의 multipart `file`에 사진 한 장을 보낸다. `{modelId,name,width,height,threshold,boxes,verdict}`를 읽는다. 최고 점수가 프로젝트의 reviewThreshold 이상이면 NG, 그 아래에서 max(0.30, threshold−0.20) 이상이면 REVIEW, 나머지는 OK다. boxes는 NG 또는 REVIEW에 해당하는 후보만 담는다. |

실서버에서 `journey_smoke.py --detection`을 실행한 출력 중 측정값이다. 사진은 폭 321~332, 높이 173의 합성 PNG이며 사전학습을 끄고 1회 학습했다.

```text
reviewed 12 boxes {'scratch': 9}
training seconds 19.7
evaluation val {'scratch': {'found': 0, 'missed': 2, 'false': 5954}} photos 3
missed example ('sample-7.png', {'cls': 'scratch', 'x': 75.0, 'y': 43.0, 'w': 44.0, 'h': 20.0, 'confidence': None})
false example ('sample-4.png', {'cls': 'scratch', 'x': 287.4957323074341, 'y': 0.0, 'w': 24.963665008544922, 'h': 12.541987155897045, 'confidence': 0.24998623132705688})
prediction OK boxes 0
cancel stopped {'requested': True, 'exitConfirmed': True, 'reservationReleased': True}
PASS 39.94s
```

## 정상 사진으로 이상 영역 찾기

모든 경로는 기존 프로젝트 인증과 계정 범위를 따른다. 아래 경로의 기준은 `/api/v2/projects/{project_id}`다.

| 화면 | 어댑터 계약 |
|---|---|
| 시작 | 새 카드 **정상 사진으로 이상 영역 찾기**를 고르면 프로젝트 생성 본문의 `task`를 `anomaly`로 보낸다. 양품이 많고 불량 위치 표시가 드문 검사에 쓴다. |
| 사진과 이름표 | 기존 `POST /imports`의 `label=good` 또는 `defect`로 올린다. 폴더 이름 good/ok, defect/ng를 인식한다. 미지정 사진도 보관한다. LabelMe 사진과 JSON을 함께 올리면 위치가 있는 사진은 불량이 된다. 기존 `PATCH /photos/{id}`에서 `label`과 `groupKey`를 각각 지정하거나 null로 지운다. 같은 부품의 다른 촬영은 같은 groupKey를 준다. 원본은 items[].originalUrl을 쓴다. |
| 만들기 | `GET /photos`의 `counts.ready,reason,warnings,train,calibrationGood,defects`를 표시한다. 양품만 참조 모델에 쓰고, 일부 양품은 기준 설정과 시험에 남긴다. 불량은 선택 사항이다. `POST /training`, 작업 조회·취소는 기존 계약을 쓴다. 기본 버튼에는 속도 선택을 표시하지 않는다. 고급을 열면 카탈로그에서 지원하는 타일 크기와 백본을 선택할 수 있다. |
| 확인하고 쓰기 | `GET /models/{id}/results`의 photos[]는 보정(val)·시험(test) 사진의 photoId, name, label, score, verdictAtThreshold, verdict, originalUrl, thumbnailUrl, previewUrl, heatmapUrl, polygons[]를 준다. 폴리곤별 label·score·overlaps를 읽는다. 원본 좌표 비율의 투명 PNG를 사진 위에 맞춰 겹친다. PNG의 긴 변은 최대 2560이다. 파랑·청록은 기준 아래 점수의 차이, 주황·빨강은 기준 이상이다. 투명도는 사진 내 위치 확인용이고 사진 간 비교는 원점수를 쓴다. 원본을 프로젝트에서 삭제하면 originalUrl은 null이다. score가 null이면 처리 실패다. 양품 중 verdictAtThreshold가 OK가 아닌 사진, 불량 중 OK인 사진을 각각 모아 보여 준다. |
| 기준 조절 | `PATCH /`는 프로젝트 자체 경로에 보낸다(끝의 슬래시 생략). 본문 `{"reviewThreshold":0.96}`은 수동 기준, null은 모델 보정값이다. 응답의 validationPolicy와 다시 조회한 results를 쓴다. calibration은 서버가 고른 기준의 보정 집계, calibrationAtThreshold와 independent는 현재 기준에서 자동 OK 보류 전의 양품 수·불량 수·양품 표시·불량 미검·처리 실패다. independentParts는 부품 단위 집계와 단측 95% 미검률 상한을 포함한다. 슬라이더 옆에서 이 사실과 실제 판정을 함께 표시한다. |
| 새 사진 | `POST /models/{id}/predict`에 multipart file을 보낸다. score, verdict, threshold, reason, autoOkOverride, heatmapUrl과 원본 픽셀 좌표의 regions[{x,y,w,h,pixels}]를 읽는다. 실패하면 REVIEW와 processingError를 표시한다. 모델 근거를 읽지 못하면 reason=model_evidence_unavailable, threshold=null이다. PNG는 현재 세션으로 조회하며 스크립트는 인증 헤더를 보낸다. |
| 자동 OK 예외 | reason이 independent_defect_missed, no_independent_defect_check 또는 calibration_defect_missed이면 각각 독립 시험 미검, 독립 실제 불량 점수 없음, 보정 불량 미검을 알린다. 기본은 기준 아래도 REVIEW다. `PUT /models/{id}/auto-ok`의 해제(`enabled: false`)만 받는다. 허용(`enabled: true`)은 **어떤 유형에서도** 409로 거절한다(분류는 `exception_miss_bound_exceeded`, 나머지는 `exception_unavailable`). 시작 방식 `pass_while_unverified`도 같다. 해제는 프로젝트 상세를 읽을 때 받은 `validationPolicy.releaseRevision`을 `If-Match`에 그대로 보내며, 확인 도중 기준·현장 근거·허용 이력이 바뀌거나 버전이 없으면 409 `limitation_changed`가 돌아온다. 이전 버전이 저장한 허용은 읽지 않는다(`autoOkOverride`는 항상 null). |

## 영역 분할 화면 계약

프로젝트 생성 시 `task:"segmentation"`을 보낸다. 경로는 모두 `/api/v2/projects/{project_id}` 기준이며 사진·마스크·오버레이 모두 기존 세션 인증을 쓴다.

| 화면 동작 | 요청과 응답 |
|---|---|
| 결함 종류와 사진 준비 | 기존 labels 생성·이름 변경·삭제 및 imports를 쓴다. 사진과 LabelMe JSON을 같은 상대 폴더로 보내면 polygon·rectangle을 순서대로 채운다. 빈 shapes는 검수한 무결함, JSON 없는 사진은 미검수다. |
| 편집기 열기 | photos 목록의 id, width, height, originalUrl, maskUrl, maskClasses, reviewed, revision을 쓴다. originalUrl은 EXIF 방향을 적용한 원본 크기다. maskUrl의 단일 채널 PNG 픽셀 0은 배경, n은 해당 사진 maskClasses[n−1]이다. 서버 마스크를 축소 저장하지 않는다. |
| 마스크 편집 | PUT /photos/{id}/mask 예시는 아래와 같다. base 생략 또는 empty는 빈 마스크에서 다시 그린다. current는 해당 revision의 PNG 위에 추가한다. 배열 순서대로 덮어쓰며 cls가 null이면 배경으로 지운다. polygon은 점 3개 이상, rectangle은 마주 보는 두 꼭짓점, brush는 점 1개 이상과 원형 끝의 diameter(원본 픽셀, 기본 1)를 받는다. EXIF 적용 원본의 왼쪽 위가 (0,0)이다. |
| 저장·충돌 | 응답 photo에서 revision·maskClasses를 함께 갱신한다. 409 revision_conflict이면 최신 목록과 PNG를 다시 불러온다. 결함 없음은 reviewed:true, base:"empty", strokes:[]로 저장한다. |
| 만들기 | counts의 reviewed, photosPerClass(검수 사진 수), warnings, ready, reason과 기존 training·jobs·cancel을 쓴다. 검수 10장 이상 및 결함 픽셀이 필요하다. 같은 내용의 사진은 같은 분할에 둔다. 각 종류의 학습 사진을 확보한 뒤 별도의 검증·시험 사진이 부족하면 학습 요청은 422다. |
| 결과 | GET /models/{id}/results의 perClass는 독립 시험의 found·missed·false·intersection·union·pixelIoU다. photos[]는 split(val/test), photoId, name, defective, score, verdictAtThreshold, verdict, perClass, missedRegions, falseRegions를 준다. 해당 픽셀이 없는 클래스의 합산 IoU는 null이다. 배경은 결함 집계에서 제외한다. |
| 새 사진 | POST /models/{id}/predict multipart file. 응답의 width·height 크기로 원본 위에 overlayUrl의 투명 PNG를 겹친다. regions[]는 cls, confidence(영역 내 최대 확률), 원본 픽셀 x,y,w,h, area를 준다. threshold와 verdictAtThreshold는 보류 전 판정, verdict는 실제 판정이다. |

```json
{"revision":3,"reviewed":true,"base":"current","strokes":[
  {"kind":"polygon","cls":"Crack","points":[[10,20],[14,18],[31,40]]},
  {"kind":"brush","cls":null,"points":[[12,22],[13,23]],"diameter":3}
]}
```

모델이 결함으로 분류한 연결 영역에 검출과 같은 NG·REVIEW 점수대를 적용한다. 검증 불량 사진이 없거나 검증·시험 불량이 기준 아래로 통과하면 실제 OK를 REVIEW로 보낸다. 프로젝트의 reviewThreshold를 변경하면 모델의 기존 점수로 다시 계산한다. 보류 전후를 구분해 화면에 표시한다.

## 확인하고 쓰기 · 검사 레시피

아래 경로는 모두 `/api/v2/projects/{project_id}` 기준입니다. 모델 선택 후 입력 → 판정 기준 → 결과 저장 순서로 표시합니다. 사진/결과 조회에는 프로젝트 세션 인증을 그대로 사용합니다.

| 메서드·경로 | 계약 |
|---|---|
| GET /inspection-folders | `{input:string[], output:string[]}`. 관리자가 서버 설정 파일에 등록한 이름만 표시합니다. |
| POST /models/{model_id}/inspections/upload | multipart에서 같은 `files` 키로 여러 번 전송합니다. 202 `{id,modelId,mode}`. |
| POST /models/{model_id}/inspections/folder | JSON `{"folder":"라인 1"}`. 등록된 폴더와 하위 폴더의 일반 이미지 파일을 한 번에 최대 5,000장, 합계 4 GiB까지 복사한 뒤 검사합니다. 심볼릭 링크는 건너뜁니다. 응답은 업로드와 같습니다. 하위 폴더나 사진을 읽지 못하거나 복사 중에 사진이 바뀌거나 한도를 넘기면 한 장도 접수하지 않고 중단합니다. 검사 상태는 `failed`, 원인과 조치는 `stopReason`에서 확인합니다. 내용을 읽었지만 사진으로 열 수 없는 파일이나 0바이트 파일은 재검에 남깁니다. |
| GET /inspections | `{items: Run[]}`. 재접속 시 이 목록에서 이어갑니다. |
| GET /inspections/{id} | `Run={id,modelId,mode,classes,state,total,processed,counts,reviewCount}`. 상태는 accepted/running/stopping/completed/aborted/failed입니다. 완료 뒤에도 판정을 확정하면 집계가 바뀝니다. |
| POST /inspections/{id}/cancel | 진행 중인 한 장까지 기록한 후 중지합니다. 이미 끝난 사진은 계속 열람할 수 있습니다. |
| GET /inspections/{id}/photos | 원래 기계 판정 필터 `verdict=OK\|NG\|REVIEW`, 페이지 `after=0&limit=100` (최대 500). `{items,nextCursor}`. 다음 요청의 after에 nextCursor를 넣습니다. 각 행에 정수 id, name, 작업별 predict 필드, decision/reviewer/reviewedAt이 있습니다. 실패 시 REVIEW와 reason을 표시합니다. |
| GET /inspections/{id}/photos/{pid}/image | EXIF 방향을 적용한 JPEG입니다. `size`는 긴 변의 최대 픽셀 수(32~2560, 기본 2048)입니다. `overlay=true`는 검출 박스, 분할 영역 또는 이상·패치 영역을 함께 그립니다. 손상 이미지는 422입니다. |
| POST /inspections/{id}/photos/{pid}/decision | JSON `{"decision":"NG","revision":0,"policyRevision":"<Run.policyRevision>"}`. 분류 모드는 모델의 클래스 이름을 보냅니다. 재검 대기 행을 확정하고 갱신된 행을 반환합니다. 로그인한 사람과 UTC 확정 시각을 기록합니다. 선택 항목 `visibleMs`(0–86,400,000)는 사진이 화면에 나온 뒤 확정까지의 밀리초이며, 같은 트랜잭션에서 판정 이력에 함께 남습니다. 합격(분류 모드에서는 모든 종류)은 두 조건을 모두 만족해야 받으며, 하나라도 아니면 아무것도 기록하지 않습니다. 첫째, 서버가 같은 계정에 사진을 보낸 기록이 있고 보낸 지 0.4초가 지나야 합니다. 아니면 422 `photo_not_shown`입니다. 둘째, 보낸 `visibleMs`가 400 이상이어야 합니다. 400 미만이면 422 `pass_too_fast`입니다. 첫째 조건은 사진이 그 계정에 도착했음을, 둘째 조건은 화면에 나온 시간을 확인하므로 한쪽이 다른 쪽을 대신하지 않습니다. `visibleMs`가 없으면 측정하지 않은 것으로 남기며 그 이유로 거절하지 않습니다. 불합격에는 두 조건을 적용하지 않습니다. 사진을 보낸 것으로 세는 경로는 `…/photos/{pid}/image`(`size` 1024 이상, `modelInput` 제외), `…/photos/{pid}/view/base.jpg`, `…/line-decisions/{id}/photo`입니다. 검사 사진에는 다른 근거가 없습니다. 부품을 직접 확인했다는 `partChecked`나 `note`를 함께 보내면 판정, 사진을 보낸 기록, 프로젝트 설정과 관계없이 422 `part_check_not_for_photos`이고 아무것도 기록하지 않습니다. `…/photos/{pid}/settlement`와 검사 사진 항목의 `POST /review/actions`도 `partChecked`를 같은 코드로 거절합니다(`/review/actions`의 `note`는 의견의 메모이므로 그대로 받습니다). 불합격은 사진을 보낸 기록이 없어도 받습니다. 라인 판정의 `PUT …/line-decisions/{id}/confirmation`은 사진이 있는 기록의 합격을 사진을 보낸 기록으로만 받고, 사진이 없거나 읽을 수 없는 기록의 첫 합격은 `partChecked: true`와 `note`(1–1,000자)로 받습니다. 사진이 있는 기록의 합격에 표시를 보내면 422 `part_check_not_available`입니다. 두 경우 모두 400 미만의 `visibleMs`는 422 `pass_too_fast`입니다. 사진이 없는 기록에서 화면이 보내는 `visibleMs`는 부품 확인 양식이 보인 시간이며, 값이 없는 요청은 시간을 이유로 거절하지 않습니다. 사진이 없는 기록의 두 번째 합격은 표시와 내용을 보내도 422 `photo_not_shown`으로 거절합니다. `GET /review`의 사진 없는 라인 항목에 있는 `secondCheckOn: true`는 프로젝트가 두 사람 확인을 사용한다는 설정이며, 모든 기록과 모든 사람에게 같습니다. 표시로 받은 판정은 판정 이력과 결정 기록의 `partCheck{by,at,note}`에 부품 직접 확인으로 남고, 프로젝트가 이 방법을 끄면 422 `part_check_off`입니다. 두 번째 확인의 합격에는 이 방법을 받지 않습니다. |
| DELETE /inspections/{id}/photos/{pid}/decision | 쿼리 `revision=<decisionRevision>&policyRevision=<Run.policyRevision>`. 확정을 되돌리고 갱신된 행을 반환합니다. 다른 사람의 확정에는 되돌리기가 아니라 다른 의견을 기록합니다. 선택 쿼리 `records=undo\|disagreement`에 행의 `undoRecords`를 보내면, 다른 것을 기록하게 될 때 아무것도 기록하지 않고 409(`undo_records_changed`)를 반환합니다. 생략하면 대조하지 않습니다. 다만 두 사람 확인의 동의를 방금 되돌린 사람이 같은 `revision`으로 다시 보낸 요청은 `records=undo`로 봅니다. |
| GET /inspections/{id}/results.csv | 처리한 사진의 UTF-8 BOM CSV입니다. 첫 열부터 번호, 사진, 모델 분류, 확신도, 점수, 자동 판정, 사유, 수정 판정, 검토자, 검토 시각, 현재 판정, 재검토 사유 순입니다. 해당할 때 검사 구분, 자동 합격 기준과 예외 사유, 두 사람 확인, 구간과 모델 번호·이름, 검출 박스 수 또는 분할 영역 수를 붙입니다. 그 뒤에 해당하는 당시 판정, 첫 확인자의 이름과 의견 표시 여부, 부품 직접 확인, 합격 보류 사유, 판정 당시 검사 영역을 붙입니다. 마지막 열은 시간대를 제목에 적고(예: `검토 시각(Asia/Seoul)`) 열 번째와 같은 시각을 담습니다. 두 번째 사람을 기다리는 합격의 `수정 판정`은 `첫 판정: 합격 · 두 번째 확인 대기`이며 `현재 판정`은 재검입니다. 첫 판정을 가려야 하는 사용자에게는 비워 둡니다. 무작위 표본 확인은 예측값을 가립니다. |
| POST /inspections/{id}/copy | JSON `{"folder":"검사 보관"}`. 완료·중지된 검사에서 현재 판정으로 사진을 복사하고 `{folder,snapshot,copied,regionHeld,restoredHeld,notCopied}`를 반환합니다. `notCopied`는 복사하지 않은 사진 전체의 `{id,name,message}` 목록이며 `message`는 파일 없음, 판정한 뒤 바뀜, 판정한 사진인지 확인할 수 없음, 기록을 읽을 수 없음 가운데 하나입니다. 사진을 내줄 수 없거나 어느 판정도 저장할 수 없는 재검은 복사를 막지 않고 이 목록에 나옵니다. 복사할 사진이 하나도 남지 않으면 409 `photo_changed`로 거절하고 같은 목록을 `details.notCopied`로 보냅니다. `restoredHeld`는 복원한 뒤 사람이 다시 판정하지 않아 `재검` 폴더에 넣은 사진 수입니다. 요청마다 새 하위 폴더를 만들어 기존 사본을 보존합니다. 어시스턴트 실행에는 승인이 필요합니다. |

**검사 모드 (`inspection`)** 정상 이름표가 있는 분류, 검출, 이상 탐지에 적용합니다. 화면에서 OK/NG/REVIEW를 합격/불합격/재검으로 표시합니다. counts는 최종 판정별 수, reviewCount는 사람을 기다리는 재검 수입니다. 두 번째 사람이 아직 확인하지 않은 합격도 reviewCount에 들어가며, 그 장수가 unconfirmedPassCount입니다(없거나 가림 대상이면 null). secondChecks.pending은 불합격까지 센 두 사람 확인 대기 수이므로 reviewCount에 더하지 마십시오. 복사 폴더도 이 세 이름을 사용합니다.

**종류 분류 모드 (`sorting`)** 웹에서 만든 분류 프로젝트와 양품 지정을 직접 해제한 프로젝트에서는 이름만 보고 양품을 추정하지 않습니다. ‘합격’, ‘OK’도 종류명이 될 수 있습니다. 역할을 따로 설정하지 않았던 이전 프로젝트만 모델 역할과 기본 이름 규칙을 따릅니다. 정상 클래스가 없는 분류기의 유효한 예측은 prediction과 confidence를 표시하고 verdict를 비웁니다. 확신도가 프로젝트 기준에 못 미치면 REVIEW와 low_confidence, 처리 실패는 REVIEW와 실패 사유입니다. counts는 종류별 확정 수, reviewCount는 별도의 재검 수입니다. 사람은 재검 사진에 모델 클래스 하나를 지정합니다. 복사는 클래스별 폴더와 재검 폴더를 만듭니다. 실제 클래스 이름이 ‘재검’으로 시작하면 복사 폴더에 ‘재검-’ 접두사를 붙여 재검 대기 폴더와 구별합니다.

작업별 판정 기준은 접수 시점에 고정합니다. 담당자 예외는 어떤 유형에도 없으므로, 저장돼 있던 예외를 근거로 새로 처리한 사진을 합격으로 기록하지 않습니다(문자 읽기 포함). 한 묶음은 최대 5,000장·4 GiB이며 사진당 판독 제한은 50 MiB입니다. 손상·크기 초과는 재검으로 기록합니다. 진행 중인 검사가 있으면 프로젝트 삭제는 409입니다. 단일 서버 프로세스 배포에서 서버 재시작 뒤 검사 목록이나 개별 검사 조회가 재개를 트리거합니다. 사진 단위로 결과를 커밋하며 미처리 사진부터 이어집니다.

사진 업로드, 폴더 검사, 실시간 검사 시작 요청에는 화면에서 확인한 프로젝트의 `ETag`를 `If-Match`로 보낼 수 있습니다. 서버는 검사를 접수할 때 같은 프로젝트 잠금 안에서 모델과 판정 설정의 버전을 대조합니다. 변경 시 409 `inspection_policy_changed`로 거절하며 검사 작업을 만들지 않습니다. 브라우저는 모델과 기준을 다시 불러온 뒤 사용자가 다시 시작할 때만 제출합니다. 머리글이 없는 기존 호출은 경로에서 지정한 모델을 사용합니다.

**폴더 입력 방식** 브라우저의 수동 실행은 현재 폴더 스냅샷을 처리한다. 서버에서 계속 접수하려면 아래 ‘상시 폴더 검사’ API를 사용한다. 감시 설정은 실행 원장에 저장되며 서버 시작 시 파일 잠금을 획득한 작업자가 처리한다.

### 제품 외부에서 모델 사용

`GET /models/{model_id}/package`는 학습이 끝난 제품 엔진의 모델을 ZIP으로 내려줍니다. 브라우저는 다운로드로 처리합니다. 분류·검출·분할 GetiTune 및 이상 탐지 PatchCore의 실제 ONNX, metadata.json, LICENCE.txt, requirements.txt, README.txt, predict.py와 디코딩 모듈을 포함합니다. 메타데이터에는 모델 표시 이름(`modelDisplayName`)과 짧은 모델 번호(`modelNumber`), 클래스 순서, 입력 크기, 정규화, 엔진, 런타임 버전, 분할별 사진 수와 내보낸 순간의 판정 기준이 들어갑니다. README.txt는 받는 사람이 제품 없이 설치·실행·결과 읽기·판정 기준·파일 목록·이용 조건을 알 수 있도록 씁니다. 파일 이름은 `model-<모델 번호>.zip`입니다. 학습 사진과 사진별 작업 이력은 포함하지 않습니다. 학습 자료의 지문은 남기되 서버의 자료 경로와 ONNX 변환 중 기록된 호출 경로는 내보내지 않습니다. 그래프가 없는 이전 체크포인트는 409 graph_unavailable입니다. 기존 데스크톱 체크포인트 내보내기는 ONNX 작성 패키지를 추가해 유지했습니다.

압축을 풀고 `python -m pip install -r requirements.txt`, `python predict.py photo.jpg`를 실행하면 단일 사진 predict의 판정과 작업별 점수·클래스 또는 박스를 JSON으로 받습니다. 패키지는 서버의 현장 확인 기록을 조회할 수 없어 합격 후보도 재검합니다. 자동 불합격 중지 상태에서 내보낸 양품/불량 분류 모델은 `metadata.json`의 `policy.automaticRejectHeld`가 `true`입니다. 기본 실행과 가속 실행 모두 불합격 후보도 `REVIEW`로 보내며 `reason`은 `reject_suspended`입니다. 검사 영역이 있거나 학습 당시와 달라졌다면 `inspectionRegion`에 현재 영역의 별도 평가(`latestEvaluation`)와 자동 합격 보류 사유(`approvalBlockedBy`)를 함께 기록합니다. 서버 기준이나 검사 영역, 자동 판정 상태가 바뀌면 패키지를 다시 내려받아야 합니다. LICENCE.txt와 metadata.json에 학습에 사용된 사전학습 가중치와 이용 허락 확인 상태를 표시합니다. 내보내기 성공은 고객의 상업 이용·재배포 권한을 확정하지 않습니다.

### 고급 학습·탐색·모델 채택

`/projects/{project_id}/training/catalogue`에서 작업별 선택지를 조회한다. 기존 학습 요청의 선택 필드 `advanced`, 실행 예산이 있는 `training/search`(본문의 `confirmations`로 사전학습 확인 등 학습 시작과 같은 확인을 받고, 서버는 화면이 보낸 확인을 그대로 받는다), 같은 사진의 `models/compare`, `models/{model_id}/active` 계약과 화면 표시값은 [고급 학습](training-options.md)에 있다.

분류·검출·분할 프로젝트의 고급 모델로 패치 분류를 선택하면 같은 모델 경로에서 타일 점수, 원본 좌표 후보와 히트맵을 받는다. [학습·판정·패키지 화면 계약](patch-classification.md)


## 웹 UX 점검 후속 계약

아래 제품 경로는 `/api/v2/projects/{project_id}` 기준입니다. `null`은 유효한 값이며 화면에서는 해당 정보가 기록되지 않았거나 아직 계산되지 않았음을 표시합니다. 세션 인증, 쓰기 요청의 CSRF 및 프로젝트 범위 검증은 기존과 같습니다.

### 사진 칸, 판정, 서버 문구 (2차 1–4, 7, 3차 17)

- `GET /photos/counts`의 `{duplicateCount,counts}`와 `GET /photos`의 `{items,nextCursor,duplicateCount,counts}`에 같은 프로젝트 전체 집계가 들어갑니다. `counts.roleCounts`는 이상 탐지에서 `{good:number,defect:number,unlabeled:number}`, 영역 분할에서 `{good:number,defect:number,unreviewed:number}`입니다. 분할의 `good`은 확인을 저장했고 결함 픽셀이 없는 사진입니다. 분할의 종류별 검수 집계는 기존 `photosPerClass`입니다. 한 장에 여러 종류가 있는 경우 각각에 셉니다.
- `GET /photos?role=defect&limit=100`처럼 역할을 고르고 받은 `nextCursor`를 같은 필터에 붙입니다. `role` 값은 각 작업의 `roleCounts` 키이며 잘못된 값은 422 `invalid_role`입니다. 분할의 클래스별 칸에는 `label=<결함 종류>`를 사용합니다. 목록에는 `originalUrl:string`, `previewUrl:string`, `thumbnailUrl:string`, `width:number|null`, `height:number|null`이 있습니다. 이전 사진의 기록된 크기가 없으면 원본을 여는 시점에 브라우저의 이미지 크기를 사용합니다.
- 이상 탐지 `results.photos[]`의 `thumbnailUrl`과 `previewUrl`은 `string|null`입니다. 프로젝트에서 사진을 지우면 두 값 모두 null입니다. `predict` 성공 JSON에 서버 처리 시간 `processingMs:number`가 들어갑니다. 업로드 수신 시간은 제외합니다.
- 오류 본문은 `{code:string,message:string,details?:object}`입니다. 학습 환경 누락의 `details.environmentVariable` 또는 `details.environmentVariables`는 관리자 진단에 사용합니다. 이상 탐지 준비 경고 `warnings:string[]`는 유지하며 대응하는 `warningCodes:string[]`에 `no_defect_validation`을 줍니다. 기준 설정의 `calibration.warningCode`는 `no_valid_defect_scores|null`입니다.

### 검사 실행의 기준과 판정 기록 (3차 9–12)

```ts
type Run = {
  id: string; modelId: string; displayName: string; modelDisplayName: string;
  mode: "inspection" | "sorting"; classes: string[];
  state: "accepted" | "running" | "stopping" | "completed" | "aborted" | "failed";
  total: number; processed: number; counts: Record<string, number>; reviewCount: number;
  // 종류 분류에서 counts.NG 중 처리 불가 사유를 남겨 불합격 마감한 장수. 실제 ‘NG’ 종류 장수는 이 값을 뺀다.
  closedFailureCount?: number | null;
  createdAt: string | null; folder: string | null; uploadedCount: number | null;
  policyRevision: string;
  policy: {
    reviewThreshold: number;
    defectThreshold: number | null;
    normalLabel: string | null;
    automaticPassSuspended: boolean | null;
    modelCreatedAt: string | null;
    autoOkOverride: {modelId: string; enabled: boolean; reason: string; threshold: number;
                     actor: string; at: number} | null;
  } | null;
};
```

`GET /inspections`은 `{items:Run[]}`을 접수 최근순으로 반환합니다. `folder`는 등록 이름입니다. `createdAt`과 `modelCreatedAt`은 UTC ISO 8601입니다. 이전 검사에서 접수 시점의 기준 또는 입력 출처가 기록되지 않았으면 해당 값은 null입니다. `policy.automaticPassSuspended`는 접수 시점 기준입니다. 이후 자동 합격 예외가 철회되면 새 재검 행에 `reason:"automatic_pass_override_revoked"`를 기록합니다.

`GET /inspections/{jid}/photos`에서 양품/불량 분류 행의 `appliedNormalLabel`은 그 사진을 접수한 구간에 적용한 정상 이름표입니다. 한 가지로 확인할 수 없으면 null입니다. 실시간 검사 중 모델이나 정상 이름표를 바꿔도 이전 사진의 기준은 바뀌지 않습니다. 검사 요약의 `policy`는 마지막 구간의 기록입니다. `modelSwitches`의 각 `lastPhotoNumber`까지는 변경 전 기준이 적용됩니다. 변경 사이에 사진을 접수하지 않으면 같은 번호가 이어질 수 있습니다.

`GET /inspections/{jid}/photos`의 각 행에 `decisionRevision:number`, `thumbnailUrl:string`, `previewUrl:string`, `overlayPreviewUrl:string`이 들어갑니다. 후보 상자·영역은 기존 `boxes`, `regions`, `candidates`로 제공하며, 서버가 원본 좌표 비율에 맞춰 축소한 JPEG 오버레이를 별도로 제공합니다. `processingError?:string` 또는 처리 실패 `reason`이 있는 행은 재검이며, 합격으로 확정하면 422 `processing_failed`입니다. 이미지가 열리지 않으면 사진 영역에 오류를 표시하고 재검 행은 보존합니다.

확정과 되돌리기는 `Run.policyRevision` 및 해당 행의 `decisionRevision`을 함께 씁니다. 성공하면 `decisionRevision`이 1 증가합니다. 되돌리기는 합격을 복원하지 않습니다. 되돌린 확정의 앞에 서 있는 불합격이 있으면 그 불합격이 서고, 그 밖에는 재검입니다(`returnedFor: decision_undone`). 앞선 사람의 확정이 없으면 행의 `decision`, `reviewer`, `reviewedAt`은 null이며 기계 판정은 재검으로 돌아갑니다. 다른 확정을 고쳐 쓴 확정을 되돌렸을 때 그 앞의 확정이 불합격이면 원래 `reviewer`, `reviewedAt`과 함께 복원됩니다(이력 항목의 `decision`이 복원된 판정). 합격이면 이력에 의견으로 남고 `recordedVerdict`에만 나옵니다. 변화 감지 때문에 재검으로 돌린 자동 합격은 `needsReview: true`이고 `reasonCode`가 `drift_hold`(보류 중) 또는 `drift_recheck`(보류 전의 합격을 담당자가 보냄)이며 `returnedFor`는 null입니다. 모델의 원래 판정은 `verdict`에 그대로 남습니다. 다른 사람이 내린 불합격을 되돌리는 요청은 판정을 지우지 않고 의견이 갈린 것으로 처리해, 그 불합격은 계속 다른 검사와 라인의 이어받기와 자동 합격을 막습니다. 사람이 불합격으로 판정한 적이 있는 사진은 누가 되돌리든 모델의 자동 합격으로 돌아가지 않습니다. 사람의 판정이 남지 않으면 `needsReview: true`로 재검 대기가 되고, 같은 근거의 새 검사도 그 보류를 이어받습니다. 라인 결정의 확정 되돌리기(`PUT /line-decisions/{id}/confirmation`의 `verdict: null`)도 같은 규칙입니다. 감사 기록은 두 작업 모두 행 ID, 변경 전후 결정, 사용자, UTC 시각과 리비전을 추가합니다. 이전 확정 기록이 있는 행도 처음 되돌릴 때 원래 사용자와 시각을 이관합니다. 409의 `policy_changed`, `revision_conflict`, `already_decided`, `no_decision`은 목록과 실행을 다시 읽고 사용자에게 최신 행으로 확인하도록 안내합니다. ID가 프로젝트에 없으면 404입니다. 구형 확정 요청은 첫 확정까지 호환됩니다.

자동 합격 목표(`missRateTarget` 또는 `targetReviewShare`)와 표본 기준을 함께 편집할 때는 한 번의 프로젝트 PATCH에 `fieldSettings`를 포함합니다. 이때 프로젝트 조회 시 받은 `If-Match`용 ETag와 `GET /review/field-settings`로 읽은 `fieldSettings.expected`가 모두 필요합니다. 다른 프로젝트 변경 항목은 함께 보내지 않습니다. 둘 중 하나라도 바뀌면 409로 두 기준을 모두 유지합니다. 표본만 바꿀 때 화면은 `PUT /review/field-settings`를 사용합니다. 목표 없이 `fieldSettings`만 담은 PATCH도 같은 확인을 거쳐 같은 결과를 저장합니다. 도우미의 승인 카드가 이 형식을 씁니다.

프로젝트의 정상 이름표 또는 검토 기준을 저장할 때는 `GET /projects/{project_id}`의 `ETag`를 `PATCH`의 `If-Match`에 보냅니다. 오래된 정책 저장은 409 `policy_changed`입니다. 자동 합격 허용의 해제는 `If-Match`와 기존 `reason`, `threshold`를 확인하고, 변경 시 409 `limitation_changed`를 반환합니다. `missRateTarget`은 0.001~0.05이며 기본값 0.05보다 느슨한 값은 아무도 저장할 수 없습니다(422 `miss_rate_target_too_loose`). 브라우저의 시작 버튼은 등록 폴더의 한 번 검사를 실행합니다.

### 분할 결과, 라벨, 패키지 (3차 13–16)

- 기본 분할 모델의 `results.photos[]`에 `width:number|null`, `height:number|null`, `maskClasses:string[]|null`, `predictionUrl:string|null`, `foundRegions:Region[]|null`이 들어갑니다. `Region={cls:string,x:number,y:number,w:number,h:number,area:number,confidence:number}`이며 found는 정답과 대응된 예측 영역입니다. 투명 PNG는 긴 변 2560 이하에서 원본 비율을 유지합니다. 원본 좌표 표시는 원래 width/height에 대한 비율을 사용합니다. 이전 학습의 새 필드가 null이면 기존 `missedRegions`, `falseRegions`를 표시합니다. 실험용 패치 모델은 픽셀 단위의 클래스 마스크를 학습하지 않으므로 해당 패치 후보/히트맵 계약을 씁니다.
- 학습 입력 기록(`manifestDigest`)이 있는 모델의 검증·시험 사진은 `GET /models/{model_id}/evidence/photos/{photo_id}/{rendition}`에서 받습니다. `thumbnail`과 `preview`는 당시 사진입니다. 분할의 `mask`는 당시 정답 인덱스 PNG입니다. 픽셀 0은 배경, 1부터는 `results.photos[].truthMaskClasses`의 순서입니다. 예측에 쓰는 `maskClasses`와 순서가 다를 수 있습니다. 검출의 `results.mistakes[].truthBoxes`는 당시 정답 박스입니다. 빈 배열(표시한 불량 없음)과 null(정답 없음)을 구분합니다. 현재 사진의 편집 결과를 섞지 않습니다.
- 개별 라벨은 `GET /photos/{photo_id}/mask`로 원본 좌표의 인덱스 PNG를, `GET /photos/{photo_id}/mask/labelme`로 LabelMe JSON을 받습니다. 사진 응답의 `labelMeUrl`은 JSON 경로입니다. `maskClasses` 순서에서 픽셀 1부터 결함 종류를 해석하고 0은 배경입니다. LabelMe는 `{version,flags,shapes,imagePath,imageData:null,imageWidth,imageHeight}`입니다. 같은 값을 가진 연속 픽셀을 사각형으로 기록합니다. `imagePath`는 서버에 기록된 사진 파일명이며 브라우저에서 함께 보관한 이미지의 파일명과 맞춰야 합니다. 미검수 LabelMe는 409 `mask_unreviewed`입니다. 사각형이 10,000개를 넘으면 422 `labelme_too_complex`가 반환되므로 PNG와 클래스 순서를 함께 저장합니다.
- 인덱스 PNG를 가져오거나 저장했던 마스크를 복원할 때 같은 `PUT /photos/{photo_id}/mask`에 `{revision:number,reviewed:boolean,pngBase64:string,maskClasses:string[]}`를 보냅니다. PNG는 사진과 같은 크기의 L/P 모드로 클래스 인덱스를 담습니다. Base64 문자열 상한은 32 MiB입니다. 응답은 기존 `{photo,counts}`입니다. 획 또는 `base:"current"`와 함께 보낼 수 없습니다. 크기·인덱스·형식 오류는 422 `invalid_mask`, 알 수 없거나 중복된 클래스는 422 `invalid_mask_class`, 오래된 리비전은 409 `revision_conflict`입니다.
- LabelMe 업로드에서 인식한 JSON의 사진 짝 또는 좌표가 잘못되면 422 `invalid_labelme`의 `details:{relativePath:string}`을 표시합니다. 업로드 접수는 묶음 단위의 원자성을 유지합니다. 브라우저는 지적된 파일의 짝을 바로잡거나 그 짝을 제외하고 새 묶음을 보냅니다.
- 기본 분할 모델의 ZIP에는 `model.onnx`와 분할 좌표·정규화·타일 규격을 읽는 `segmentation_geometry.py`가 포함됩니다. `python predict.py photo.jpg`의 JSON은 `{regions:Region[],verdict}`이며, 처리 실패는 `{verdict:"REVIEW",reason:string}`입니다. 그래프와 근거가 있는 모델에서 패키지 버튼을 제공합니다.

### 학습 카탈로그, 시작 전 점검, 모델 목록 (3차 8, 4차 18–23, 5차 24–25)

- `GET /training/catalogue?speed=fast`의 각 `models[]`에 `displayName:string`, `defaults:Record<string,number|string|boolean|number[]|null>`을 추가했습니다. `speed`는 `fast|precise`이며 기본은 fast입니다. `defaults`에는 각 레시피의 설정 키가 들어갑니다. 사진의 모양으로 정하는 분할 해상도·타일, 데이터에 따라 정하는 분할 비율·클래스 가중치처럼 미리 확정할 수 없는 값은 null이며 빈 칸에 “서버가 정함”을 표시합니다. `batchSize`는 요청 기본값이며 실제 학습에서는 학습 샘플 수로 제한할 수 있습니다.
- `POST /training/preflight`는 `POST /training`과 같은 `{speed?,advanced?}`를 받아 `{device:string,status:"cpu"|"not_estimated"|"fits"|"insufficient",memory:{estimatedBytes:number,availableBytes:number,limitBytes:number,fits:boolean}|null}`을 반환합니다. 일반 GetiTune 고급 GPU 학습에는 실제 접수와 같은 추정식과 현재 가용 메모리의 80% 한도를 사용합니다. 기본 분할 GPU 학습에도 메모리 점검을 제공하며 자동 해상도의 최대값 512를 사용합니다. 기본 분류·검출, PatchCore, 패치 모델은 응답의 `memory`가 null입니다. 이 점검은 메모리를 예약하거나 학습 작업을 만들지 않습니다. 옵션 오류는 422 `invalid_training_option`, 가용 메모리 확인 실패는 503 `memory_unknown`입니다. 학습 접수는 설정과 가용 메모리를 다시 확인합니다. 응답에는 `designationBlocker`(승인된 사전 학습 파일 없이 시작하면 운영에 지정할 수 없는 모델이 된다는 알림. 검출·분할에서 `{code:"pretrained_required",message,howToRegister}`)와 `largePhotos`(이상 탐지에서 중앙값 크기, 사진당 조각 수, 학습·검사 예상 시간 범위와 경고)도 들어 있고, `GET /training/estimate`에는 `conflictingDuplicates`(같은 사진이 서로 다른 이름표에 있는 묶음)도 있습니다. `POST /training`은 `designationBlocker`가 있으면 `confirmations:["pretrained_required"]` 없이는 409 `confirmation_required`, 같은 사진이 서로 다른 이름표에 있으면 409 `conflicting_duplicates`(`details.reviewPath`가 중복 사진 화면)로 거절합니다.
- `POST /training/estimate?validationOnly=true`는 같은 본문을 받아 `{estimatedSeconds:number|null,basis:object|null}`을 반환합니다. 고급 설정과 검증 전용 여부까지 동일한 원장 실측 중 완료한 실행으로만 추정합니다. 후보마다 조회하고 모든 후보에게 추정치가 있을 때 합계를 표시합니다. `?automaticRuns=1..4`를 붙이면 그 예산의 자동 학습이 지금 돌릴 후보를 서버가 정하고, 모든 후보에 같은 조건의 기록이 있을 때만 합계와 `basis:{automaticRuns}`(더한 후보 수)를 반환합니다. 이전 기록에 비교 단서가 없거나 일치 표본이 없으면 기존과 같이 두 값이 null입니다.
- `GET /models`는 `{items:Model[],activeModelId:string|null}`입니다. 기존 항목에 아래 필드를 추가했습니다. 결과를 새로 추론하거나 시험을 수행하지 않고 저장된 학습 설정과 평가 기록을 읽습니다. `GET /projects/{project_id}`의 `latestJob`에는 `searchId:string|null`과 `validationOnly:boolean`이 있습니다. 후보를 별도로 표시하며 탐색 모니터는 `latestSearchId`를 사용합니다.

```ts
type MetricSummary = {
  total: number | null;
  correct?: number | null; failed?: number | null; wrong?: number | null;
  missed?: number | null; falseRejects?: number | null; review?: number | null;
};
type Model = {
  id: string; model: string | null; speed: "fast" | "precise" | null;
  createdAt: number; splitDigest: string | null; warmStart: boolean;
  name: string | null; note: string | null;
  trainingOptions: Record<string, unknown> | null;
  splitCounts: {train:number; val:number; test:number} | null;
  searchId: string | null; validationOnly: boolean;
  metrics: {val: MetricSummary | null; test: MetricSummary | null};
};
```

- `POST /models/compare`의 최상위 및 `models[]`에 `photoIdsHash:string`을 추가했습니다. 정렬한 사진 ID 문자열 배열을 공백 없이 JSON으로 직렬화한 UTF-8의 SHA-256입니다. 최상위 `total`은 비교 대상 사진 수, 각 모델의 `total`은 실제 평가 행 수입니다. `split:"val"|"test"`, 해시와 분모가 모두 같은 경우에 비교 지표를 같은 사진 집합의 수치로 표시합니다.
- `PATCH /models/{model_id}`는 `{name?:string|null,note?:string|null}`을 받아 `{id:string,name:string|null,note:string|null}`을 돌려줍니다. 이름 120자·메모 2,000자, 비우려면 null 또는 빈 문자열입니다. 완료한 프로젝트 모델만 변경할 수 있습니다. 모델 삭제는 활성 모델, 탐색 원장, 시작된 검사·패키지와 이어 학습의 참조 수명주기를 먼저 정해야 하므로 목록에서 삭제를 제공하지 않습니다.

### 도우미 (2차 5–6)

새 제품 요청은 같은 OpenAPI 도구 카탈로그에서 읽습니다. `training_preflight`, `candidate_training_estimate`, `describe_model`, `undo_inspection`, `mask_labelme`가 추가됩니다. 이벤트의 `timestamp:number`는 유닉스 초입니다. `approval.tool:string`은 도구 ID이며 `decision.approved:boolean`은 사용자 응답입니다. 이전에 저장한 이벤트에는 새 값이 없을 수 있습니다. 공급자 지시문은 합니다체 및 화면의 양품·불량, 합격·불합격·재검, 학습·검증·시험, 확신도 용어를 사용합니다.

`GET /api/v2/assistant/settings`의 `X-Modu-Assistant-Settings-Revision` 응답 머리글은 관리자가 확인한 공급자·키·사진 파일명 전송·실행 한도·도구 지원 상태를 나타냅니다. 키 자체는 반환하지 않습니다. 관리 화면은 설정 저장(`PUT`), 키 삭제(`DELETE`), 연결 시험(`POST /api/v2/assistant/settings/test`) 때 이 값을 같은 이름의 요청 머리글로 보냅니다. 다르면 처리 전에 412를 반환합니다. 시험 도중 설정이 바뀌면 409를 반환하고 그 결과를 새 설정에 기록하지 않습니다. 성공한 응답에는 처리 직후의 값이 있습니다. 서버를 다시 시작하면 설정을 다시 읽어야 합니다. 머리글을 생략하는 기존 직접 호출은 변경 전 대조를 받지 못합니다.

`PUT /api/v2/assistant/settings`에서 사내 모델의 `local_url`을 바꿀 때 저장된 키를 새 주소에 계속 보내려면 최신 `X-Modu-Assistant-Settings-Revision`과 함께 `reuse_local_key: true`를 보내야 합니다. 확인은 해당 요청에만 유효합니다. 새 `local_key`를 입력하거나 기존 키를 먼저 지울 수도 있습니다. 키가 있는데 새 주소와 키 사용 여부를 대조하지 못하면 422(`assistant_local_key_confirm`)를 반환합니다. 확인 값이 오래되었으면 412를 반환합니다.

`GET /api/v2/assistant/usage`는 토큰 수를 확인하지 못한 실행(`missingRuns`), 서버 추정치를 포함한 실행(`estimatedRuns`), 추정 여부가 남지 않은 이전 실행(`legacyRuns`)을 따로 셉니다. 미확인 실행은 실행 횟수에만 포함합니다. 모두 미확인이면 합계의 0이 실제 사용량을 의미하지 않습니다. 개별 이벤트의 `usageSource`는 각각 `missing`, `estimated`, `legacy`, 공급자가 보고한 수는 `reported`입니다. 연결 시험에서 추정한 값이 있으면 `tokensEstimated`가 참입니다.

사내 모델 연결 시험은 일반 답변을 읽을 수 없으면 `assistant_local_format`을 반환합니다. 두 번째 요청에서 지정한 도구를 한 번 호출하고 인수가 요청과 일치할 때만 `toolCalling`이 참입니다. `models`는 선택 가능한 이름을 중복 없이 최대 50개 표시합니다. 목록에 지정한 모델이 있으면 표시할 이름에 포함합니다. 생략한 이름이 있으면 `modelsTotal`에 전체 개수를 돌려줍니다. 빈 목록은 `[]`, 목록을 확인하지 못한 경우는 `null`입니다.

관리자만 볼 수 있는 도우미 설정 응답에서 `stored_key_status`, `environment_key_status`, `local_key_status`는 각각 저장한 회사 API 키와 서버 환경 변수의 회사 키, 사내 모델 키의 상태입니다. `missing`은 없음, `invalid`는 형식 오류, `present`는 형식에 맞는 키가 있음을 나타냅니다. 연결 성공 여부는 따로 시험합니다. 앞뒤 공백, 제어 문자, ASCII 범위 밖의 문자가 있는 키는 저장하지 않습니다. 빈 문자열을 보내면 기존 키를 유지합니다.

`DELETE /api/v2/assistant/settings/key`는 관리자와 유효한 CSRF 토큰을 요구합니다. `provider=openai`(기본값)는 저장한 회사 키를 지우고, `provider=local`은 저장한 사내 모델 키를 지웁니다. `{configured:boolean}`은 지운 뒤 해당 공급자의 설정 여부입니다. 회사 키를 지워도 서버 환경 변수에 형식에 맞는 회사 키가 남아 있으면 true입니다. 개인 구독 연결과 다른 공급자의 키는 유지됩니다.

### 1차 요청의 기존 경로

여러 장 이동에는 `POST /photos/move`, 쪽 나누기에는 `GET /photos?label=&cursor=&limit=`, 원본에는 `originalUrl`을 씁니다. 가져오기와 취소는 위의 “업로드 진행과 취소” 계약의 예약 ID·진행·취소 영수증을 사용합니다. 묶음마다 전체 폴더 재색인을 요청할 필요가 없으므로 일반 업로드 화면에서는 전체 재색인 요청을 호출하지 않습니다.

감사 문서의 샘플 프로젝트와 COCO·YOLO 폴더 가져오기는 이 계약에서 추가하지 않았습니다. 샘플에 포함할 데이터와 작업을 정하기 전까지 새 프로젝트 만들기를 제공합니다. COCO·YOLO의 클래스 및 원본 좌표 변환을 검증하기 전까지 주석 있는 파일에는 지원하는 LabelMe 짝 규칙을 안내합니다.

## 확인하고 쓰기 · 사전 박스

공통 접두사는 `/api/v2/projects/{project_id}`이다. 불량 위치 찾기 프로젝트에서 완료된 GetiTune YOLOX 모델을 선택한다.

| 화면 동작 | API |
|---|---|
| 예산 확인 | `GET /models/{model_id}/prelabel-calibration`. `status`는 `not_calibrated`, `insufficient_validation`, `ready`다. `insufficient_validation`이면 `photosNeeded`가 지금 분할 비율에서 검증 사진이 `minimumPhotos`장이 되는 데 필요한 확인한 사진 수다. `POST /prelabel-jobs`에 `{modelId}`를 보내 보정 작업을 접수한다. |
| 사전 박스 만들기 | `POST /prelabel-jobs`에 `{modelId,budget,photoIds?}`. budget은 1, 3, 5, 10 중 하나다. photoIds를 생략하면 확인하지 않았고 사람 박스가 없는 사진을 선택한다. 선택한 사진에는 기존 라벨이 있어도 된다. 두 요청 모두 202와 작업 `id`를 반환한다. |
| 진행 및 중지 | `GET /jobs/{id}`에 `kind:"prelabel",state,stage,completedPhotos,totalPhotos,modelId,budget,calibration,photoIds,error,cancellation`이 있다. 프로젝트 조회의 `latestPrelabelJobId`로 다시 열 수 있다. `POST /jobs/{id}/cancel`은 202다. 처리 중 취소는 현재 추론이 끝나면 stopped가 된다. 서버 재시작에서 취소 요청은 stopped, 그 외 미완료 작업은 failed로 정리한다. 완료 작업의 결과는 유지한다. |
| 사진별 박스와 이력 | `GET /photos/{photo_id}/prelabel`은 `{photo,batch,history,events,warnings}`를 반환한다. 기본은 가장 최근 완료 배치다. `?jobId=…`로 이전 배치와 이벤트를 조회한다. 결과가 없으면 batch는 null이다. 제안이 0개인 배치도 확인 대기 상태다. |
| 사진 검수 | `POST /photos/{photo_id}/prelabel/{job_id}/review`에 `{action,operationId,photoVersion,revision,proposalId?,certainty?,box?,activeMs?}`. 응답은 `{photo,batch,warnings}`이다. |

예산표의 `budgets[]`는 `budget,threshold,falsePerPhoto,pointingRecall,iou50Recall,medianProposals,p90Proposals,truncatedPhotos`를 담는다. threshold가 null이면 표시할 제안이 없다. 검증 사진이 20장 미만이거나 결함 사진이 5장 미만이면 표 대신 표본 부족과 실제·최소 장수를 표시한다. 학습 사진과 바이트가 같은 검증 사진은 제외한다. 정확한 고유 점수에서 같은 점수의 후보를 함께 처리해 관측 오검 평균을 예산 이하로 맞춘다. 위치 적중은 클래스 구분 없이 양의 교집합과 IoU 0.1 이상, 예측 면적 절반 이상 포함, 예측 중심 포함 중 하나를 사용한다. IoU 0.5 재현율은 점수순 일대일 매칭이다. p90은 최근접 순위다. 후보 상한에 걸린 사진 수를 함께 표시한다. 예산은 검증 표본의 관측 평균이며 새 사진의 오검 수는 달라질 수 있다. 작업의 calibration은 모델 파일 해시, 검증 명단 및 사진 해시, 보정 일시, 정책 버전과 예산표를 보관한다.

batch는 `jobId,photoId,photoVersion,modelId,modelVersion,calibrationId,budget,threshold,certainThreshold,createdAt,confirmedAt,confirmedBy,truncated,proposals,warnings,counters`를 담는다. 각 proposal은 원본 픽셀 기준 `{id,cls,x,y,w,h,score,certainty,status}`이다. 예산 1의 점수 기준 이상은 `certain`(우선), 나머지는 `ambiguous`(추가)다. 이 값은 검수 순서를 정한다. status는 `pending,accepted,edited,rejected`이며 결정 후에는 `decidedBy,decidedAt`, 채택 시 `labelId`가 붙는다. 기존 photo.boxes에는 사람 라벨만 표시하며 `boxAuthors[boxId]`로 사전 박스 검수에서 기록한 작성자와 시간을 읽는다.

- `shown`은 화면에 제안 전체가 표시됐을 때 보낸다. `certainty`는 proposalId와 새 certainty가 필요하다.
- `accept`와 `reject`에는 proposalId를 보낸다. `edit_accept`에는 proposalId와 편집한 Box를 보낸다. 서버는 채택 라벨 ID에 proposalId를 쓴다. `add`에는 새 ID가 포함된 Box만 보낸다.
- `confirm`으로 빈 사진을 포함한 사진 검수를 완료한다. 대기 제안이 남아 있으면 409 `proposals_pending`이다. 사전 박스 배치가 있는 사진의 일반 박스 저장은 `reviewed:false`로 보낸다. `true`이면 409 `prelabel_confirmation_required`다. 박스 채택, 수정 또는 수동 추가 뒤에는 다시 확인한다. 이전 버전으로 편집하면서 확인 여부와 검수 이력이 어긋난 경우 학습 전에 409 `incomplete_prelabel_review`와 함께 다시 확인할 사진 번호를 알려 준다. 다시 생성한 배치는 기존 라벨을 보존하고 별도의 확인 상태를 가진다. 이전 배치는 이력으로 읽는다.
- 최신 photo의 revision과 원본 바이트의 SHA-256인 photoVersion을 보낸다. 409 `prelabel_stale`이면 최신 사진과 배치를 다시 읽는다. 이미 결정된 제안의 새 동작은 409 `proposal_decided`다. 전송 재시도에는 원래 본문과 operationId를 그대로 사용한다. 같은 작업은 한 번 기록되며 다른 본문이나 작업자의 ID 재사용은 409 `operation_conflict`다.
- counters는 `shown,accepted,edited,rejected,added,activeMs`다. accepted는 수정 후 채택을 포함한다. activeMs는 클라이언트가 이번 동작까지의 활성 검수 시간을 밀리초로 보내며 서버가 합산한다. 대기 시간은 제외한다.
- `large_box`는 면적이 70% 이상인 박스의 ID와 면적 비율이다. 실제 긴 띠 결함의 경계도 함께 확인한다. `duplicate_across_splits`는 동일한 원본 해시가 서로 다른 분할에 있는 경우다. `possible_missing_label`은 해당 사진·원본 해시·등록된 부품을 학습에서 제외했다는 기록이 있는 서로 다른 모델이 IoU 0.5 이상으로 일치한 후보에만 표시한다. 두 모델의 ID·파일 해시·점수 기준·후보 박스와 IoU를 반환한다.
- 보정을 시작하지 않은 모델은 생성 시 409 `calibration_required`, 검증 표본이 부족한 모델은 409 `insufficient_validation`이다. 선택 가능한 사진이 없으면 422 `no_prelabel_photos`, 지원하는 아티팩트가 없으면 422 `unsupported_detector`다.

기본 검출 분할은 바이트 또는 등록된 부품이 같은 사진을 함께 배정한다. 별도로 둘 수 있는 검증 사진이 없으면 학습은 422 `no_detection_validation`을 반환한다. 기본 검출 학습(빈 고급 설정 포함)은 `backend/engine/dense_auto.py`의 자동 설정을 쓴다. 학습 박스 짧은 변의 하위 10백분위가 입력에서 8픽셀 이상이고 4픽셀 미만 박스가 4% 미만인 첫 입력을 416, 640(CUDA), 640 입력의 1024·768·640픽셀 조각(CUDA, 사진당 64조각 이하) 순서로 고른다. 640과 YOLOX-S는 배치 4의 학습 추정치가 GPU 가용 메모리의 80% 안에 들 때만 고른다. YOLOX-S는 관리자가 승인한 사전 학습 파일이 있을 때만 쓴다. 학습 길이는 CUDA에서 3,000단계(30~150에포크)와 검증 재현율 대기 15회, CPU에서 기존 250단계다. 선택과 근거는 모델의 `automaticSetting`과 `trainingOptions.inputSizePolicy`에 기록한다. 측정은 [수백 장 기본 학습](detection-quality-defaults.md)에 있다.

### 비공개 데이터 B (부품 검출) 검증

(비공개 데이터이며 배포하지 않습니다.) 667장을 부품 단위로 묶고 GPU 한 장에서 기본 `POST /training {}`을 실행했다. 학습 박스 1,627개 중 7.01%의 짧은 변이 416 입력에서 4픽셀 미만이었다. 모델 기록은 `inputSize:640`, `reason:"small_boxes"`였다. 학습 부품과 분리된 검증 195장·정답 박스 849개에서 보정하고 선택 사진의 생성 작업도 실행했다.

| 오검 예산 3 재현 | 실제 오검/사진 | 위치 적중 | IoU 0.5 | 제안 중앙값 / p90 |
|---|---:|---:|---:|---:|
| 기본 버튼에서 새로 학습한 모델의 검증 | 3.000 | 0.581 | 0.347 | 3 / 35 |
| 기존 Tiny 640의 4-fold 보류 예측으로 보정 로직 재실행 | 3.000 | 0.578 | 0.308 | 5 / 16 |

새 모델의 검증 사진은 체크포인트 선택과 보정에 사용했다. 보류 부품 교차검증의 기준값은 [비공개 데이터 B 실측](detection-real-data.md)의 정확 점수 순회 결과와 일치했다. 활성 검수 시간과 현장 라벨 품질은 이 실행에서 측정하지 않았다. 검증 스크립트는 `spikes.private_b_detection.prelabel_api_probe`다.

패치 모델의 새 평가 사진과 예측은 원본 픽셀 좌표의 `candidates[{x,y,width,height,area,peakScore}]`와 `heatmapUrl`을 제공한다. 주소는 해당 모델의 사진에 색을 입힌 JPEG이며 처리 실패 시 null이다. 이전에 저장한 평가에는 후보 기록이 없을 수 있다. 검사 사진 목록은 후보와 `overlayPreviewUrl`을 제공하고 타일 배열, 밀집 점수 PNG, 인라인 겹침 사진을 제외한다. 패치 검사 사진의 `heatmapUrl`은 검사 겹침 사진 주소다. 프로젝트의 `latestModelId`는 완료한 직접 학습과 탐색에서 선택된 모델 가운데 최근 학습을 가리킨다. 모든 후보는 모델 목록과 탐색 기록에서 조회할 수 있다.

함께 쓰기에서 판정 권한이 있는 사람이 `GET /projects/{project_id}/inspections/{jid}`로 검사 상태를 읽으면 `reviewClaims`에 현재 재검 또는 다시 확인을 맡은 사진 번호별로 `mine`(본인) 또는 `other`(다른 사람)가 담깁니다. 만료되면 항목이 사라집니다. 판정과 되돌리기는 저장할 때 다시 검사합니다.

한 장씩 확인하는 중에 다른 사람이 확정하거나 되돌린 사진은 `GET /inspections/{jid}/photos?changedAfter=N` 또는 `/rows`에서 읽습니다. N은 직전 검사 상태의 `decisionVersion`입니다. 이 번호는 확정·되돌리기와 처리 완료로 닫은 기록마다 1씩 늘어납니다. 그 뒤 판정했거나 닫은 기록이 있는 사진의 최신 상태를 사진 번호 순으로 한 장씩만 반환합니다. `nextCursor`가 있으면 같은 N에 `after`로 이어 읽습니다. 판정별 조건이나 불량 가능성 정렬과 함께 사용하지 않습니다.

검사 사진은 `evidenceHash`, `decisionSourceRun`, `needsReview`, `regionDecisions[]`을 반환한다. 사람들의 의견이 갈린 사진의 `returnedFor`는 두 사람 확인을 켰는지, 어디에서 의견을 기록했는지와 관계없이 `opinions_differ`이며, 이전에 저장한 기록도 읽을 때 이 이유로 옮긴다. `differenceOwn`은 묻는 사람 본인의 의견 때문일 때만 true다. `passRecords`가 `disagreement`이면 묻는 사람의 합격은 확정이 아니라 다른 의견으로 기록된다. `secondReviewer`는 두 사람이 확인한 합격에 동의한 사람이며 담당자와 관리자에게만 준다. `copyFolder`는 합격 사진의 사본이 합격 폴더가 아닌 폴더에 있다는 알림이 열려 있을 때 그 폴더 이름이다. 영역 순서는 candidates, regions, boxes 중 먼저 있는 배열과 같다. 영역의 `confirm`은 그 사진에 대한 답한 사람의 불량 의견이다. 그 사람이 같은 영역을 `dismiss`하고 남은 확인이 없을 때, 또는 다른 사람의 양품 의견과 담당자의 양품 정리가 있을 때까지 사진은 합격이 아니며 `returnedFor`는 `region_defect`다. 다른 사람의 `dismiss`는 앞사람의 확인을 지우지 않는다. 이때 영역의 `defectStands`가 참이고, 남아 있는 확인이 요청한 사람의 것이면 `ownDefect`가 참이다. 영역의 답은 사진 판정과 같이 복사본과 같은 사진의 다른 기록에 반영된다. 영역에는 `evidenceHash`, `decision: null | "confirm" | "dismiss"`, `sourceRun`이 있다. 직접 판정의 출처는 null이다. `PUT …/inspections/{jid}/photos/{pid}/regions/{index}/decision`에는 0부터 시작하는 위치와 본문 `{evidenceHash,decision}`을 보낸다. 선택 항목 `expectedDecision`에 화면이 보여 준 답(`confirm`, `dismiss`, 아직 없으면 null)을 함께 보내면, 지금의 답이 그것과 다를 때 아무것도 기록하지 않고 409 `region_answer_changed`와 `details.decision`(지금의 답)을 반환한다. 같은 사람이 같은 답을 다시 보내면 한 번만 기록한다. 첫 의견을 보지 못하는 사람에게는 대조하지 않으며, 생략하면 대조하지 않는다. 증거가 달라지면 409다. 사진의 직접 판정은 이전 검사에서 가져온 판정을 바꿀 수 있다. 사진 불합격 또는 명시적으로 확인한 영역의 근거가 달라지면 재검토가 필요하다. 검사 상태의 `needsReviewCount`가 1 이상이면 추론 완료 후에도 `state:"needs_review"`이며, 사진 단위로 다시 판정해야 복사할 수 있다. 그중 사진을 표시할 수 없거나 분류 검사의 결과를 읽을 수 없어 아무도 판정할 수 없는 수는 `undecidableReviewCount`이며, 없으면 필드도 없다. 검사가 끝난 뒤에만 센다. 이 사진만 남으면 `state`는 `completed`이고 복사는 진행되며, 복사의 응답이 `notCopied`에 이름과 이유를 적는다. 모델 판정과 원본 점수는 그대로 보존한다.

이어받기는 자동 합격 보류 중에도 같다. 사진 내용 해시, 모델, 합격선, 판정 기준이 모두 같을 때만 사람이 이미 내린 판정을 이어받고, 하나라도 다르면 위와 같이 재검토를 요구한다. 이어받은 사진의 `decision`, `reviewer`, `reviewedAt`은 원래 판정자와 시각이며 `decisionSourceRun`은 원래 검사다. 결정 원장(`GET /decisions`)과 라인 결정의 `carriedDecision`은 `{sourceRun, decision, reviewer, reviewedAt}`이고, 직접 판정이면 null이다. 이어받은 판정은 새 현장 근거가 아니다. 그 근거 단위는 원래 판정 때 이미 세었거나 제외했으므로, 현장 집계와 재계산 명령은 반복 검사가 있어도 없을 때와 같은 수를 낸다. 무작위 표본(`fieldAssignment.stream:"audit"`)으로 뽑힌 사진은 이전 판정이 있어도 사람이 다시 보며, 그 판정은 이번 검사의 결정 기록에 따로 남는다.

`GET /api/v2/server/gpus` returns `{devices,settings}`. Each device reports physical index, UUID, logical CUDA index (null when hidden), name, totalMiB, freeMiB, heldBy (one entry per reservation, with an empty string in place of any job ID outside the caller’s project access or this installation), heldByProjects (project IDs for visible jobs only) and externalProcess (observed foreign compute process). Administrator `PUT /api/v2/server/gpus/settings` accepts `{allowedGpuIndices:number[]|null,maxConcurrentJobs:number}`. Null enables all visible devices. An empty list pauses GPU admissions. Editors can send the previously read values as compact JSON `[allowedGpuIndices,maxConcurrentJobs]` in `X-Modu-Gpu-Previous`. The server compares them under the write lock and returns 409 `gpu_settings_changed` if they differ. The saved cap is 1–64. The response from both `GET` and `PUT /api/v2/server/gpus/settings`, and the inventory’s nested `settings`, includes `gpuCount` and `defaultConcurrency`. Both are the number of physical devices reported by the server. When no cap is saved, `maxConcurrentJobs` equals that default, including zero on a server without GPUs. Each GPU admits one training job. A job waits for enough free bytes and a permitted, idle device. Its queued job view includes `waitReason` (no_free_gpu, insufficient_gpu_memory, gpu_concurrency_limit or gpu_inventory_unavailable). Settings apply on the next claim. CPU inference runs independently of the training queue. When the operator designates a CUDA device for patch inference, training leaves that device available. A pinned training device and CUDA visibility further restrict eligible devices. Restart and cancellation use the existing fenced attempt lifecycle.

웹 API 타입은 `python scripts/generate_web_api_types.py`로 서버 OpenAPI에서 생성한다. 변경 뒤 `python scripts/generate_api_types.py --check`와 `python scripts/generate_web_api_types.py --check`를 모두 실행한다. 생성 파일 `web/src/api/generated.ts`는 경로·쿼리·본문·상태 코드별 응답을 제공한다. v2와 도우미의 성공 응답에 JSON 스키마 또는 파일 형식 선언이 빠지면 생성이 실패한다. 메타데이터로 기존 응답을 선언하는 경로에서는 이전 기록 및 모델별 추가 필드도 원래 JSON으로 반환한다.

패치 후보, 분할 영역, 이상 영역의 `geometryScoreHash`는 영역 내부의 실제 형상과 원본 점수에 대한 SHA-256이다. 경계 상자, 면적, 최대 점수가 같아도 내부 형상이 달라지면 재사용하지 않는다.

재검토 차단 사진은 reviewCount와 재검 목록(`?verdict=REVIEW`)에 포함한다. 원래 자동 판정 필드는 바꾸지 않는다.

웹의 `PatchResultPhoto`에는 candidates와 heatmapUrl, `PatchCandidate`에는 geometryScoreHash가 추가로 필요하다. 픽셀 해시가 같으면 이름이 달라져도 같은 사진으로 본다. 픽셀 변경이나 읽기 오류는 동일 프로젝트 안의 파일명으로 이전 불합격을 찾아 재검토로 보낸다. 파일명과 픽셀이 모두 변경되면 이전 사진과 연결할 수 없다. 사진별 근거 해시가 없는 예전 불합격도 같은 이름의 사진에 자동 이관하지 않고 재검토를 요청한다.

예전 패치 결과는 모델의 분할 기록과 프로젝트 분할이 같고 현재 원본 파일의 해시가 등록 당시와 일치할 때 복구한다. 같은 모델로 다시 얻은 사진 점수와 판정도 저장된 값과 같아야 후보와 겹침 사진을 추가한다. 원본을 검증할 수 없으면 당시 점수와 판정만 유지한다.

팀 서버의 `--device cuda`는 허용 GPU 풀을 사용한다. 장치 번호가 명시된 `cuda:N` 설정만 한 장치에 고정한다. 웹 타입 생성 대상에는 팀 서버가 제공하는 `/api/v2/assistant/*` 경로도 포함되며 multipart 사진은 브라우저 Blob이다.

### 외부 이름표 교환

프로젝트 경로에서 `POST /label-imports`에 multipart `files` 및 같은 순서의 `relativePaths`를 보냅니다. 쿼리 `options`는 JSON 문자열입니다. `POST /label-imports/folder`는 동일한 옵션을 JSON 본문으로 받고 `folder`에 서버 입력 폴더 등록 이름을 받습니다. 파일 경로는 상대 경로이며 등록 폴더 아래 링크는 건너뜁니다.

옵션은 `{format, reviewed, reviewEmpty?, duplicatePolicy?, replaceExisting?, replaceConfirmed?, leaveOutFaulty?, firstCornerAtHead?, mapping?, previewToken?, jobId?, folder?}`입니다. 형식은 `coco | yolo | voc | folders | labelme | dota | yolo_obb`입니다. `mapping`의 키는 원래 이름표, 값은 새 이름표이며 여러 이름을 같은 값으로 합칠 수 있습니다. `null`은 건너뜁니다. COCO는 폴리곤과 압축·비압축 RLE, YOLO는 `classes.txt` 또는 `data.yaml`의 이름과 박스·폴리곤을 읽습니다. 분류의 여러 이름표는 매핑으로 하나를 선택해야 합니다. 폴더의 이름표만 있는 검출·영역 표시 사진은 `importedImageLabels`에 이름을 보존하고 영역 검토를 기다립니다. 미검토 분류 이름은 `pendingLabel`에 표시되며 기존 사진 이름표 변경으로 채택할 수 있습니다. 프로젝트에 종류가 있으면 프로젝트에 없는 이름은 `newLabels`에 담고, `mapping`에 답이 있기 전에는 적용을 422 `label_names`로 거절합니다. 같은 이름으로 답하면 새 종류이고(`{"scratch":"scratch"}`), 있는 종류의 이름으로 답하면 그 종류와 합칩니다. `projectLabels`는 프로젝트의 종류입니다. YOLO 이름표 파일에 읽을 수 없는 줄이 있으면 미리보기의 `faultyLines[{file, line, reason}]`(처음 50개, `line:0`은 파일 전체), `faultyTotal`, `faultyFiles`로 모두 알리고 적용은 422 `invalid_labels`로 거절합니다. `leaveOutFaulty:true`이면 그 파일과 그 사진을 빼고 나머지를 가져옵니다.

이름표는 앞뒤 공백을 제거한 1~100자의 텍스트이며 한글, 공백, 괄호, `/`, `+`, `#`를 허용합니다. 제어 문자나 허용 길이를 벗어난 이름은 422 `invalid_label`과 `details.label`을 반환합니다.

검출과 분할에서 `reviewed:true`는 실제 표시가 있고 누락이 없는 사진만 확인합니다. 표시가 비어 있는 기록(`emptyRecords`)은 불량이 없음을 별도로 확인한 뒤 `reviewEmpty:true`와 `reviewed:true`를 함께 보낸 경우에만 확인합니다. 기본값은 `reviewEmpty:false`입니다. 기록이 없거나 표시를 건너뛴 사진(`omittedPhotos`), 모든 표시가 사진 밖에 있거나 일부 표시가 제외된 사진은 미확인입니다. `matchedPhotos`는 원본 기록과 짝이 맞는 사진 수이며, `reviewedPhotos`는 가져온 뒤 확인 상태가 되는 사진 수입니다. 표시가 없는 사진의 수는 `photosWithoutMarks`입니다. 이 제품의 내보내기는 불량 없음으로 확인한 사진에 `confirmedEmpty:true`를 적으며, 그 기록만 `reviewed:true`에서 따로 확인하지 않아도 불량 없음 확인을 되살립니다(`confirmedEmpty`). 다른 도구의 빈 기록은 확인으로 읽지 않습니다. 내보낼 때 미확인이었던 이름표(`sourceUnconfirmed`)는 `reviewed:true`여도 미확인입니다. 표시가 없고 내보낼 때 미확인이었던 사진(`unconfirmedEmpty`)은 `reviewEmpty:true`여도 미확인이며 `emptyRecords`에 넣지 않습니다.

`duplicatePolicy`의 기본값은 `"attach"`입니다(2026-12-24 전에는 `"add"`). 프로젝트에 이미 있는 사진에는 복사본을 만들지 않고 이름표를 넣으며, 없는 사진은 새로 추가합니다. `"skip"`은 이미 있는 사진과 입력 안에서 겹치는 사진을 모두 뺍니다. `"add"`는 같은 사진을 하나 더 추가합니다. 같은 사진은 파일 바이트의 해시가 같거나 디코딩한 픽셀의 해시와 크기가 같은 사진입니다. 저장된 원본에 회전 정보(EXIF)가 있으면 픽셀로는 짝짓지 않습니다. 이름은 보지 않습니다. 입력 안에서 같은 사진이 겹치면 이름표가 모두 같을 때 첫 장만 남기고, 다르면 모두 뺍니다(`repeatedPhotos`). `photos`, `matchedPhotos`, `sourceLabelsPerClass`는 중복을 포함한 입력 기준이며 `eligiblePhotos`, `eligibleMatches`, `reviewedPhotos`, `labelsPerClass`는 적용 대상 기준입니다. `sourceFingerprint`는 입력 경로와 내용이 달라지면 바뀝니다.

`"attach"`에서 `existingPhotos`는 이미 있는 사진, `attachedPhotos`는 이름표를 넣을 사진, `newPhotos`는 새로 추가할 사진의 수입니다. 이미 이름표가 있는 사진은 확인 여부와 관계없이 그대로 두고 `keptConfirmed`와 `keptUnconfirmed`에 적습니다. `replaceExisting:true`이면 미확인 이름표를 파일의 것으로 바꾸고, `replaceConfirmed:true`를 함께 보내야 확인한 이름표도 바꿉니다(`replacedPhotos`, `replacedConfirmed`). 바꾸면 지금 있는 표시를 모두 지우고 파일의 표시만 남깁니다. 다른 도구의 표시 없는 기록은 `reviewEmpty`와 바꾸기 선택을 모두 보내도 있는 표시를 지우지 않습니다. 이 제품의 `confirmedEmpty` 기록만 `reviewed:true`와 바꾸기 선택이 함께 있을 때 표시를 지우고 불량 없음으로 저장하며, 그 사진을 `clearedPhotos`에 적습니다(`replacedPhotos`에도 들어갑니다). 답을 기다리는 이름(`pendingLabel`, `importedImageLabels`)과 두 번째 확인에서 되돌린 사진도 이름표가 있는 사진으로 보고 그대로 둡니다. 담당자·관리자 외에는 자신이 등록한 사진에만 넣습니다. 다른 사람의 검토(`claimed`), 전문가 확인(`expert`), 자동 제안(`proposal`), 고정 평가 사진(`holdout`), 확인을 기다리는 이름표 요청(`label_request`)은 까닭과 함께 `protectedPhotos`에 적고 건드리지 않습니다. 분류, 검출, 분할에서 모델이 놓친 불량이 없어지거나 기록된 위치에서 벗어나는 이름표도 `reviewed` 값과 바꾸기 선택에 관계없이 `missed_defect`로 적고 건드리지 않습니다. 사진 한 장을 저장할 때의 409 `label_confirmation_required`와 같은 규칙이며, 가져오기는 확인 요청을 만들거나 닫지 않습니다. 적용할 때 조건을 다시 확인하며 하나라도 바뀌면 전체 적용을 거부합니다. 기존 사진의 번호를 유지하고 편집 판본을 올립니다. 작업의 `import.added`와 `keptPhotoIds`는 새로 추가한 사진만 셉니다. 새 사진을 저장한 뒤 이미 있는 사진의 이름표를 저장하지 못하면 500 `label_import_incomplete`와 `details{added, attached, remaining}`를 반환하고, 작업의 `error`에 같은 문장을, `import.skipped`에 저장하지 못한 사진을 `reason:"labels_not_stored"`로 적습니다. 같은 자료로 미리보기부터 다시 실행하면 사진을 다시 추가하지 않고 나머지 이름표를 저장합니다. 분류의 등록 폴더는 `GET /label-imports/folders`가 `{items:[{name, subfolders, photos, more}]}`로 바로 아래 폴더의 수를 알려 줍니다. 링크는 따라가지 않으며 읽을 수 없는 폴더의 `subfolders`는 null입니다.

미리보기 응답은 `{job:null, preview:{previewToken, photos, matchedPhotos, eligiblePhotos, eligibleMatches, canAttach, sourceLabelsPerClass, sourceFingerprint, reviewedPhotos, emptyRecords, omittedPhotos, labelsPerClass, unmatchedFiles, boxesClipped, clippedFiles, boxesDropped, boxesOutsideImage, emptyLabels, duplicatePhotos, classCollisions, pairedBy, changedPhotos, ambiguousPhotos, confirmedEmpty, photosWithoutMarks, sourceUnconfirmed, unconfirmedEmpty, authorsKept, existingPhotos, newPhotos, attachedPhotos, keptConfirmed, keptUnconfirmed, replacedPhotos, replacedConfirmed, clearedPhotos, protectedPhotos, repeatedPhotos, projectLabels, newLabels, faultyLines, faultyTotal, faultyFiles}}`입니다. 이 제품의 내보내기에 든 `photos.json`(또는 COCO의 사진 기록)이 함께 오면 내보낸 이름과 원래 이름, 파일 해시로 짝을 찾고 `pairedBy{exportedName, originalName, content, project}`로 수를 알립니다. `project`는 사진 없이 이름표만 보냈을 때 프로젝트의 사진과 찾은 짝입니다. 해시가 다르면 이름이 같아도 짝짓지 않습니다(`changedPhotos`). 가져온 박스에는 `origin:"import"`, `importedBy`, `importedAt`, `importId`가, 사진에는 `importOrigin`이 남습니다. 박스의 `createdBy`는 파일이 적은 작성자의 계정이 이 서버에 있을 때만 채우며 가져온 사람으로 채우지 않습니다. 업로드 미리보기 뒤 `POST /label-imports/apply`에 같은 옵션과 `previewToken`을 JSON으로 보내면 올려 둔 파일을 적용합니다. 파일은 프로젝트와 요청자에 묶이며 마지막 동일 미리보기부터 30분간 유효합니다. 프로젝트당 임시 업로드 총량은 256 MiB입니다. 성공한 적용은 해당 임시 파일을 정리하고, 다음 임시 저장이나 적용 시 도래한 만료를 정리합니다. 토큰이 만료되거나 해당 요청자의 임시 자료가 없으면 409 `preview_expired`입니다. 기존 multipart 재전송 및 등록 폴더의 두 단계 호출도 지원합니다.

일부가 사진 밖에 있는 도형은 사진 경계에서 잘라 가져와 요청한 사진 확인 상태를 유지합니다. 잘라 낸 도형 수와 파일 목록은 각각 `boxesClipped`, `clippedFiles`입니다. 완전히 벗어나거나 유효한 면적이 없는 도형은 제외하고, 해당 도형 수와 파일 목록은 `boxesDropped`, `boxesOutsideImage`로 반환합니다. 제외가 발생한 사진은 확인을 기다립니다. 중복 사진은 미리보기에 표시됩니다. 자료, 옵션 또는 프로젝트가 달라지면 409 `preview_changed`입니다. 취소하려면 먼저 `POST /imports/reserve`에서 `jobId`를 받고 적용 요청에 지정한 뒤 기존 작업 취소를 호출합니다. 커밋이 시작된 뒤에는 완료됩니다.

`GET /label-exports/{coco|yolo}`는 이름표 ZIP을 반환합니다. `photos.json`이 원래 사진 이름 및 ID와 교환용 경로를 연결합니다. 분류 COCO는 사진 수준의 category annotation을, 분류 YOLO는 `photos.json`의 `classId`와 YOLO 클래스 목록으로 연결합니다. 영역 표시의 COCO RLE는 픽셀을 보존하며 YOLO는 외곽 폴리곤을 근사하여 내부 구멍을 채웁니다. 사람이 승인하지 않은 현장 이름표 후보는 `reviewed`가 참이 아닌 사진으로만 기록하며 annotation과 `classId`를 넣지 않습니다. 이 ZIP은 원본 사진의 이름만 적으므로, 검출과 분할에서 방향 정보가 정상이 아니거나 읽을 수 없는 사진은 제외합니다. 제외한 수는 `X-Photos-Left-Out` 머리글에, 이름은 `제외한 사진.txt`에 있습니다.

### 모델·검사 보관과 디스크

`DELETE /models/{model_id}`는 관리자 경로이며 `{id,deletedAt}`을 반환합니다. 활성 모델, 진행 중인 프로젝트 작업, 보관되지 않은 검사 참조는 각각 409 `model_active`, `model_job_active`, `model_inspection_reference`입니다. 모델 폴더의 가중치와 패키지 산출물, 모델 전용 마스크·한 장 판정 사진과 표시용 캐시를 정리합니다. 파일 정리가 남았거나 확인되지 않은 모델은 `GET /models`의 `pendingCleanup`에 모델 번호와 삭제 시각의 쌍으로 반환합니다. 이 모델은 선택 목록에 넣지 않습니다. 삭제한 모델의 `GET /models/{model_id}/results`에는 `cleanupPending`이 있습니다. `GET /trainings`는 삭제한 모델의 학습 기록에 `modelId: null`과 원래 번호 `deletedModelId`를 반환합니다. 이후 결과 경로는 저장한 결과 요약과 `deletedAt`을 반환하고 추론과 패키지 경로는 410 `model_deleted`입니다.

`GET|POST /inspections/{jid}/archive`는 `{id,archivedAt,deletedAt,cleanupPending}`입니다. 완료된 검사만 관리자가 보관할 수 있고 보관 중에도 조회할 수 있습니다. `DELETE /inspections/{jid}`는 보관된 검사 파일을 지우며 같은 응답을 반환합니다. 진행 중은 `inspection_active`, 보관 전 삭제는 `inspection_not_archived`입니다. 고정 평가에 넣은 사진이 있는 검사는 409 `inspection_in_holdout`(`details.count`)으로 거절합니다. 삭제하지 않은 모델의 현장 근거에 필요한 재검이나 두 사람 확인이 남은 검사는 409 `inspection_evidence_pending`으로 삭제를 거절합니다. 검사 목록은 보관 후에도 현장 근거에 필요한 재검이 남은 경우 `pendingFieldReview`를 참으로 돌려줍니다. 두 사람 확인은 별도의 검토 목록에서 읽습니다. 예전 버전에서 이미 삭제한 검사의 미확인 기록이 집계를 막으면 `fieldEvidence.deletedReview`와 예상량의 `field.deletedReview`가 참입니다. 첫 화면의 현장 알림은 원본을 삭제했으면 `deletedRun`으로 표시합니다. 모델과 검사 삭제는 먼저 삭제 일시와 요약을 기록한 뒤 파일을 지웁니다. 검사 삭제 기록을 남긴 때부터 상세·사진·판정 요청은 404입니다. 파일 정리가 중단되면 `cleanupPending: true`입니다. 폴더 권한과 남은 파일을 확인한 뒤 같은 `DELETE`를 다시 요청하면 기존 삭제 시각을 유지하며 정리를 마칩니다. 운영의 결정 기록, 이미 만든 보고서와 별도 복사본은 남습니다. 관리자 `GET /artifact-audit?after=0`는 `{items,cursor}`이며 변경 종류와 시각, 작업자, 대상 ID를 보존합니다.

모델과 검사의 파일 정리 재시도는 `DELETE`에 `cleanupOf` 질의 값으로 원래 `deletedAt` 문자열을 그대로 보냅니다. 복구 등으로 대상이 달라졌거나 삭제 기록이 없으면 409 `deletion_changed`로 거절합니다. 값을 생략하면 기존 삭제 동작을 따릅니다.

`GET /inspections`의 목록 행에는 `archivedAt`, `deletedAt`, `cleanupPending`이 있습니다. 기본 `archive=available`은 보관 전과 보관된 검사를 함께 반환합니다. `active`는 보관 전, `archived`는 보관했고 검사 파일이 남은 기록, `deleted`는 삭제 기록만 반환합니다. `all`은 세 상태를 모두 반환합니다. `modelId`를 지정하면 해당 모델로 제한합니다.

`GET /disk-usage` 및 관리자 `GET /server/disk-usage`는 `{bytes:{photos,models,runs,caches},totalBytes,freeBytes,minimumFreeBytes}`를 반환합니다. 서버 합계는 v2 프로젝트와 공유 썸네일 캐시를 집계하며 파일 바이트를 기준으로 같은 inode를 한 번 셉니다. 서버 응답의 `unavailableProjects`는 프로젝트 정보를 읽을 수 없어 집계에서 제외한 프로젝트 수입니다. 이 값이 양수이면 파일 크기는 확인된 항목의 소계입니다. 저장 볼륨의 전체·여유 용량은 운영체제 값입니다. 공간 부족 시 작업 접수는 507 `disk_nearly_full`과 `details:{freeBytes,minimumFreeBytes}`를 반환합니다.

관리자 `GET|PUT /retention`은 `{keepRecentModels:number|null}`입니다. 기본값 null에서는 자동 삭제하지 않습니다. 편집 시 `X-Modu-Retention-Previous`에 조회 당시의 보관 개수 또는 `null`을 보내면 서버는 저장 직전에 이전 값을 비교해 달라졌을 때 409 `retention_changed`를 반환합니다. 정수 설정은 다음 일반 학습을 접수할 때 활성 모델과 최근 N개, 현재 학습의 초기 가중치 및 보관 전 검사에서 참조 중인 모델을 보존합니다.

### 모델 결과·현장 검사 보고서

`POST /models/{model_id}/reports`와 `POST /inspections/{jid}/reports`는 본문 없이 보고서 작업을 접수하고 202를 반환합니다. `GET /report-jobs/{job_id}`에서 같은 응답 형식으로 상태를 조회합니다. 응답은 `{id,state,kind,targetId,createdAt,downloadUrls,error}`입니다. `kind`는 `model | inspection`, `state`는 `accepted | running | completed | failed | interrupted`입니다. 완료 시 `downloadUrls`에 `html`, `xlsx`가 채워집니다. 나머지 상태에서는 `downloadUrls`가 null입니다. 모델 보고서는 `csv`도 제공합니다. 각 파일은 `GET /report-jobs/{job_id}/{html|xlsx|csv}`에서 첨부 파일로 내려받습니다. 두 사람 확인을 켜고 첫 판정을 가리는 설정에서 두 번째로 판정할 수 있는 사람은, 그 보고서에 드는 사진 가운데 자신이 판정할 사진이 남아 있으면 보고서를 만들거나 받을 수 없습니다(403 `report_photos_open`). 아무도 판정하지 않은 사진과 다른 사람이 먼저 판정한 사진의 응답은 같습니다. 상태 조회도 끝난 작업에서는 같은 응답이며, 작성 중에 그런 사진이 생기면 발행하지 않습니다. 두 번째 확인을 맡고 있는 담당자는 그 확인을 마칠 때까지 받을 수 없습니다(403 `blind_second_check`). 읽을 수 없는 판정 기록이 있으면 403 `decision_unreadable`입니다.

실행 중인 검사에는 409 `inspection_active`, 생성 슬롯이 사용 중이면 409 `report_busy`, 완료 전 파일 요청에는 409 `report_not_ready`를 반환합니다. 모델을 삭제한 뒤에는 보관한 요약 범위로 보고서를 작성합니다. 이전 기록에 없는 검토자나 판정 집계는 빈 값으로 표시합니다.

한국어 HTML은 인쇄용 스타일과 가능한 미검 사진의 썸네일을 내장합니다. XLSX는 같은 표를 제공합니다. 모델 보고서는 시험 사진과 모델 선택에도 사용한 검증 사진을 구분합니다. 보고서에 표시하는 운영 판정에는 보고서 생성 시점의 기준을 적용합니다. 현장 보고서는 검사 접수 시 저장된 기준, 사진별 자동·현재 판정 및 변경 이력을 포함합니다. 현장 미검·오탈락 집계는 기록된 판정 정정에 근거합니다. 만들어진 보고서는 프로젝트에 별도 스냅샷으로 보관됩니다.

양품 이름표가 없는 종류 분류 모델은 합격과 불합격을 판정하지 않습니다. 분류 방식을 확인할 수 있는 이 모델의 평가 집계 CSV에는 `집계 구분`, `평가 사진`, `맞게 분류`, `다르게 분류`, `재검 예상`, `자동 분류 예상`, `자동 분류 중 오류`, `재검 기준`이 순서대로 들어갑니다. 재검 예상은 보고서를 만들 때의 재검 기준보다 확신도가 낮은 사진 수입니다. 자동 분류 중 오류는 나머지 사진 중 모델 분류가 정답과 다른 장수이며 자동 분류 대상이 없으면 빈칸입니다. 평가 사진별 예측 기록이 부족하면 예상 장수는 빈칸입니다. 폴더 검사 보고서는 접수 때의 분류 방식과 재검 기준을 사용하며 자동 분류, 사람 확정, 재검 대기, 처리 실패 후 불합격 마감, 미처리를 구분합니다.

### 상시 폴더 검사

`POST /projects/{p}/models/{m}/inspections/watch`는 등록된 입력 폴더에서 감시를 시작하고 202와 기존 실행 영수증을 반환한다. 예시 본문은
`{"folder":"camera","publication":"settled","quietSeconds":5,"maxAttempts":3,"temporaryPattern":"*.tmp*","copyTo":"sorted"}`이다.
`copyTo`는 생략할 수 있으며 입력과 겹치지 않는 판정별 복사 폴더(등록한 서버 폴더)다. 결과는 원본을 보존하여 합격·불합격·재검 하위 폴더로 복사한다.
상태 조회의 `watch`는 접수 설정이며 `queueLength`는 안정화·재시도 또는 추론을 기다리는 파일 수다. `marker` 방식의 `waitingForMarker`는 같은 폴더에 유효한 완료 표시가 없어 아직 접수하지 않은 파일 수다. `queueLength`에는 포함하지 않는다. 폴더를 끝까지 확인하지 못했거나 이전 버전이라면 값이 없거나 `null`이다. 이미 처리한 파일은 그대로 두고 완료 표시만 제거해도 다시 세지 않는다. 사본을 확보한 사진은 그 뒤 완료 표시를 거두어도 `queueLength`에 남고 그대로 판정한다. 일시 정지 중에는 폴더를 다시 읽지 않아 대기 수에 새 파일이 반영되지 않는다. `POST /inspections/{id}/watch/pause`와 `…/resume`으로 일시 정지·재개하며 기존 `…/cancel`로 종료한다. `rename`과 `marker` 방식은 게시된 사진을 처음 확인할 때 실행 폴더의 `.spool`에 확보하고(`rename`은 하드 링크, 링크할 수 없거나 `marker`이면 복사), 확보한 사진은 이름이 다시 쓰이거나 폴더에서 없어져도 모두 검사한다. `settled` 방식은 안정화 시간이 지난 뒤 같은 폴더에 복사본으로 확보한다. `replacedPhotos`는 확보하지 못한 채 바뀌거나 없어진 사진이다. `count`는 전체 장수, `recent`는 최근 다섯 장의 `name`, `receivedAt`(처음 확인, 모르면 `null`), `replacedAt`, `removed`(폴더에서 없어짐), `cause`(`too_large, no_space, read_failed, rewritten, changed` 또는 `null`)다. `changed`는 확보한 사본의 내용이 확보할 때의 해시와 달라 판정하지 않은 사진이다. 이 사진은 `total`과 `processed`에 들어가고 이유 `replaced_before_inspection`, `removed_before_inspection` 또는 `secured_copy_changed`의 재검으로 남지만 검사한 것은 아니며 판정할 수 없다(`…/decision`은 422 `no_picture`). `POST /inspections/{id}/photos/{pid}/handled` `{note}`(1~500자)로만 닫는다. 응답 행의 `handled`는 `{note, by, at}`이고 `decision`은 `null`이다. 재검 대기에서만 빠지고 총계와 `counts`는 그대로다. 닫은 기록의 현재 상태는 `HANDLED`(처리 완료)다. 상태 조회의 `handledCount`가 그 수이고 `GET …/photos?verdict=HANDLED&current=true`가 그 목록이다. 재검·합격·불합격의 현재 목록에는 나오지 않으며, 판정 조건 없는 목록과 원래 판정으로 거른 목록에는 그대로 나온다. 사진이 있는 기록은 422 `picture_exists`, 이미 닫은 기록은 409 `already_handled`다. 폴더를 확인하는 사이에 바뀐 사진은 셀 수 없으므로 하한이다. `settled` 방식에서는 한 번의 확인에서 완성된 사진이던 파일이 확보 전에 다른 내용으로 바뀌면 센다. 완성 여부는 파일 자체로 안다(BMP·WebP는 머리글의 길이, TIFF는 첫 디렉터리의 조각, PNG·JPEG는 끝 표시. 마지막 4 KiB가 모두 0이면 알 수 없다). 완성 여부를 알 수 없던 파일은 `watchProgress.lostUnknown`에 센다. 이전 버전에서 만든 검사는 다시 확인하기 전까지 `null`이다.

**접수는 판정을 기다리지 않는다.** 폴더 확인과 사본 확보는 판정과 따로 1초마다 진행하고, 해시와 처음 확인한 시각을 검사 폴더의 `intake.sqlite`에 남긴다. 완성된 파일은 늦어도 `quietSeconds + 2 × (1초 + 폴더를 한 번 확인하는 시간)` 안에 확보한다. 폴더를 한 번 확인하는 시간에는 그때 새로 들어온 사진을 복사하는 시간이 들어간다. 일시 정지한 동안과, 복원하거나 폴더의 볼륨이 바뀐 뒤 첫 확인이 끝나기 전에는 이 한도가 적용되지 않는다. 판정은 확보한 사본을 먼저 들어온 순서로 8장씩 가져가며, 서버를 다시 켜도 같은 내용을 두 번 판정하지 않는다. 사본의 이름과 해시는 사본을 만들기 전에 `intake.sqlite`에 적는다. 그래서 어느 단계에서 서버가 멈추고 그 사이 원본이 없어져도, 내용이 해시와 같은 사본은 다음 확인에서 이어받는다. 판정 직전에 사본의 해시를 다시 계산한다. 다르면 판정하지 않고 이유 `secured_copy_changed`의 재검으로 남기며, 달라진 파일은 기록하지 않고 `사진번호.changed`(이미 있으면 `-2`, `-3`…)로 옮겨 둔다. 옮기지 못해도 결과는 같다. 저장된 해시가 없으면 판정하지 않고 이유 `kept_photo_unused`의 재검으로 남긴다. 올리기·폴더·실시간 검사는 모두 판정할 때 읽은 내용의 SHA-256을 결과에 적는다. 저장된 파일이 그 내용과 다르면 이미지, 큰 보기, 화소 요청은 409 `photo_changed`이고, 판정별 복사와 보고서의 작은 그림에도 쓰지 않는다. 해시를 적는 버전에서 판정했는데 해시가 없는 사진도 같다. 해시를 적기 전 버전에서 판정한 올리기·폴더 검사의 사진은 전과 같이 보인다. 방식 `settled`로 받은 사진은 저장이 끝났다는 신호가 없으므로 모델의 판단만으로 합격이 되지 않으며 이유는 `no_completion_signal`이다. **서버는 자기가 쓴 사본이고 다른 정상 사본이나 저장된 판정이 있음을 확인했을 때만 사본을 지운다.** 그 밖의 파일은 남기고 `watchProgress.keptCopies`에 센다. 새로 발견한 파일은 읽거나 복사하기 전에 접수 행부터 저장한다. 같은 내용의 사진이 판정을 기다리고 있으면 앞 사진의 파일을 해시로 확인한 뒤에만 건너뜀으로 기록하고 사본을 지운다. 앞 사진의 파일이 달라졌으면 앞 사진을 유실로 기록하고 새 사진을 검사한다. 검사 파일과 접수 파일 가운데 하나가 더 오래된 사본으로 돌아와도 접수 번호로 대조해 사진마다 한 번씩 센다. 검사가 모르는 사진은 폴더에 있으면 판정하고 없으면 이름과 시각을 남겨 유실로 센다. 실행 중에 서버 시계가 뒤로 가도 기다린 시간은 줄지 않는다. 서버를 켤 때 저장된 시각이 현재보다 미래이면 현재로 본다.

`watchProgress`는 감시가 얼마나 뒤처졌는지 알린다. 검사 상태 조회와 `GET /projects/{p}/operations-status`의 `watches[]`에 같은 항목으로 들어간다. 폴더를 감시하지 않는 검사와 라인에는 없다.

| 항목 | 뜻 |
|---|---|
| `seen` | 지금까지 폴더에 게시된 내용의 수. 같은 이름이라도 내용이 바뀌면 다시 센다. 이전 버전이 세지 않았으면 `null` |
| `unsecured` | 발견했으나 서버가 아직 자기 사본을 확보하지 못한 사진 수 |
| `unjudged` | 사본을 확보했으나 아직 판정하지 않은 사진 수 |
| `oldestWaitingAt` | 위 두 단계에서 가장 오래 기다린 사진을 처음 확인한 시각. 기다리는 사진이 없으면 `null` |
| `lastLookAt` | 폴더 전체를 마지막으로 끝까지 확인한 시각. 서버를 켠 뒤 첫 확인 전이면 `null` |
| `receivedPerMinute`, `finishedPerMinute` | 최근 5분 이내에 1분당 들어온 수와 끝낸 수(판정과 중복 확인). 관찰한 시간이 30초 미만이면 `null` |
| `lost` | 사본을 확보하기 전에 내용이 바뀌거나 없어진 사진과, 확보한 사본의 내용이 달라져 판정하지 않은 사진 수. 이름과 시각은 `replacedPhotos`에 있다 |
| `lostUnknown` | 사본을 확보하기 전에 내용이 바뀌었으나, 저장 중이었는지 다른 사진으로 덮어썼는지 알 수 없는 파일 수. `lost`에 넣지 않으며 `settled` 방식에서만 0보다 크다. 이전 버전에서 시작해 세지 않았으면 `null` |
| `keptCopies` | 어느 사진의 사본인지 확인할 수 없어 삭제하지 않고 남긴 파일 수(검사 폴더의 `.spool`). 관리자가 파일을 옮기면 다음 시작에서 뺀다. 세지 않았으면 `null` |
| `uncopied` | 판정했으나 결과 폴더에 복사하지 못한 사진. `count`는 전체 장수, `recent[]`는 최근 20장의 `id`와 `name`이다. 보관한 파일이 없거나 판정한 사진과 다르거나, 판정 기록을 읽을 수 없는 사진이다. 결과 목록에는 그대로 있다. 없으면 `null` |
| `behindLimitSeconds` | 지연으로 보는 기준(초). 프로젝트 설정이며 기본값은 300 |
| `behind` | 실행 중이고 가장 오래 기다린 사진이 기준보다 오래되었는지. 일시 정지하거나 중지된 감시는 `false` |
| `lateSince`, `lateSeconds` | 마지막 알림 확인 뒤 기준보다 오래 기다린 사진 가운데 가장 오래 기다린 사진을 처음 확인한 시각과 기다린 시간(초). 그 사이 판정이 끝난 사진도 들어간다. 없으면 `null` |

`seen`이 있으면 언제나 `seen = 끝낸 수 + unsecured + unjudged + lost`다. 끝낸 수는 `processed - replacedPhotos.count + duplicateFrames.skipped`다. 기준은 `PUT /projects/{p}/operations-status/watch-limit` `{seconds, expected?}`로 바꾼다(60~86,400초). 프로젝트 담당자와 서버 관리자만 바꿀 수 있고 이력에 `watch_limit_changed`로 남는다. `expected`가 현재 값과 다르면 409 `watch_limit_changed`다. 현재 값은 `operations-status`의 `watchBehindLimitSeconds`에도 있다.

가장 오래 기다린 사진이 기준을 넘으면 웹훅과 메일로 `watch_behind`(폴더 감시 지연)를 한 번 보낸다. 기준을 넘겨 기다린 사진이 확인 사이에 판정되어도 다음 확인에서 한 번 보낸다. 가장 오래 기다린 시간이 기준의 절반 아래로 내려가면 상태가 끝나고(정확히 절반이면 끝나지 않는다), 다시 넘으면 새로 보낸다. 오류로 멈춘 감시도 `watches[]`에 `state` `stopped`로 남고, 가지고 있는 사진을 `unsecured`와 `unjudged`로 센다. 받을 곳을 등록하지 않았으면 화면의 `behind`로만 알 수 있다.

감시를 중지할 때 접수했지만 아직 검사하지 못한 사진은 이유 `stopped_before_inspection`의 재검으로 남는다. 확보한 사진이 있어 사람이 판정할 수 있고 총계, 목록, 결정 기록에 들어간다. 확보한 사진이 없으면 이유는 `stopped_without_copy`이고 위와 같이 처리 완료로만 닫는다. 중지한 검사는 다시 시작하지 않는다. `settled` 방식에서 아직 안정화를 기다리는 파일은 접수 전이므로 기록하지 않고 폴더에 그대로 둔다. 다만 처음 확인한 뒤 안정화 전에 다른 파일로 바뀌거나 없어진 사진은 `replacedPhotos`에 남는다. 서버를 종료할 때는 중지로 보지 않으며 다시 켜면 이어서 검사한다. 중지는 접수한 사진이 모두 총계에 들어간 뒤에만 끝난다. 확보한 사진이 있는데 권한이나 입출력 오류로 읽지 못하면 실행 중에도 중지 중에도 다시 시도한다. 처음 실패한 때부터 60초 동안 읽지 못했거나, 중지할 때 읽었지만 검사 사진으로 쓰지 못하면(예: 저장 공간 부족) 이유 `kept_photo_unused`의 재검으로 남기고 위와 같이 처리 완료로만 닫는다. 확보한 파일은 지우지 않고 응답 행의 `keptFile`에 그 이름을 남기며, 검사를 삭제할 때 함께 지운다. `replacedPhotos`에는 넣지 않는다. 기록 자체를 쓸 수 없으면 `state`가 `stopping`에 머물며 10초마다, 그리고 서버를 다시 켤 때 이어서 시도한다. 작업의 잠금 파일이나 검사 설정을 읽지 못한 동안에도 중지를 끝내지 않는다. 접수·사진·결정 기록의 수를 대조해 모두 맞을 때만 끝낸다. 실행 중인 실시간 검사를 다시 시작할 때 같은 문제가 생기면 끝내지 않고 10초마다 다시 시도하며, 그동안 `state`는 `failed`, `stopReason`은 그 이유다.

모든 입력은 디렉터리 탐색으로 발견한다. settled는 크기와 변경 시간이 일정한 뒤 사진 전체를 디코딩한다. 실패하면 다음 대기 기간 후 재시도하고 마지막 실패는 재검이다. 사진은 한 파일에 한 장씩, 채널당 8비트 흑백 또는 RGB로 저장한다. 저장 중간에도 사진이 열리는 형식은 쓰기가 잠시 멈추면 완성 전에 읽힐 수 있다. 생산자가 협조할 수 있는 현장은 rename 또는 marker를 사용한다. rename은 생산자가 임시 파일을 완성한 뒤 원자적으로 이름을 바꾼다는 운영 계약이다. 감시기는 임시 이름 패턴을 제외하고 최종 이름에 동일한 안정화·디코딩 검사를 한다. marker는 사진과 같은 디렉터리의 `사진이름.ready` 또는 묶음의 `.batch.ready`가 사진 이상으로 최신일 때 접수한다. NAS 및 재시작 후에도 같은 규칙이 적용된다.

같은 이름에 새 사진이 왔는지는 내용으로 정한다. `사진이름.ready`가 없어졌다가 다시 나타나거나 파일의 상태 변경 시각만 달라지면 크기와 수정 시각이 같아도 바이트를 읽어 접수한 내용과 비교한다. 같으면 새 사진이 아니다(권한만 바꾼 경우를 포함한다). 다르거나 접수한 내용을 모르면 새 사진으로 접수한다. `.batch.ready`가 없어졌다가 다시 나타나거나 새로 만들어지면 그 폴더에서 이미 접수한 사진을 시각과 관계없이 모두 한 번 읽어 비교한다(묶음마다 폴더를 한 번 읽는 비용이 든다. 묶음마다 폴더를 비우면 줄어든다). 완료 표시가 그대로 있는 동안에는 다시 읽지 않는다. 완료 표시가 다시 나타났는데 파일을 읽을 수 없으면 별도의 접수로 기다린다. 그 뒤 읽은 내용이 접수한 사진과 같으면 끝내고, 다르면 새 사진으로 검사한다. 끝까지 읽지 못하면 이유 `unreadable`, 그 전에 파일이 없어지면 이유 `removed_before_inspection`(`cause: read_failed`)의 재검으로 남아 총계에 들어간다. 폴더를 끝까지 확인한 결과 이미 접수한 사진이 보이지 않으면 그 사실을 저장하고, 다시 나타나면 완료 표시의 속성이 그대로여도 내용을 비교한다. 하위 폴더를 읽지 못한 경우는 비어 있는 것으로 보지 않는다. 완료 표시가 그대로인데 상태 변경 시각만 달라진 파일도 읽을 수 없으면 별도의 접수로 기다린다(권한만 바뀐 경우 제외).

**규칙.** 폴더를 끝까지 확인할 때 본 사진은 모두 다음 중 정확히 하나로 끝난다. 판정한 기록, 대기 행, 이유가 있는 미검사 기록(바뀜, 없어짐, 읽지 못함, 크기 초과, 중지). 이미 접수한 것과 내용이 같은 파일은 같은 사진이며 새 기록을 만들지 않는다(다른 파일이면 `건너뜀`에 남는다). 중지는 대기 행이 없고 총계가 접수한 사진 수와 같을 때만 끝난다. rename과 marker에서는 이름을 바꾸거나 완료 표시를 붙인 때부터 사진으로 보며, settled에서는 안정화 시간이 지난 뒤부터다. settled에서 안정화 시간 안에 내용이 늘어난 같은 파일은 아직 저장 중인 파일로 본다. 다른 파일로 바뀌었거나, 작아졌거나, 안정화 시간이 지난 뒤에 바뀌었으면 앞의 내용은 잃은 사진으로 센다. 이름만 바꾼 파일은 잃은 사진이 아니다. 이 규칙은 `watch.scan`의 설명과 같고 `backend/tests/test_watch_rule_2026_12_23.py`가 생성한 순서로 확인한다. 규칙 밖에 남는 것은 두 번의 확인 사이에 들어왔다 사라지거나 바뀐 파일, rename에서 제자리에 다시 쓴 파일, 읽지 못하는 동안 권한과 내용이 함께 바뀐 파일이다.

rename 방식에서 폴더에 넣은 파일을 제자리에서 다시 쓰는 것은 계약 밖이다. 확보한 사본이 같은 파일이므로 앞 사진의 내용이 함께 바뀌고 앞 사진은 기록 없이 사라진다.

### 생산 라인 단일 사진

팀 HTTPS 서버에서 관리자가 `POST /projects/{p}/inference-keys`에 `{name,monitor}`를 보내면 `{id,key}`를 한 번 반환한다. `name`은 필수이고 `monitor`는 기본값이 false인 사진 도착 감시 설정이다. 이름과 감시 설정은 `PUT /projects/{p}/inference-keys/{id}`에서 같은 본문으로 수정한다. 중지된 라인은 운영 모델을 확인한 뒤 `POST /projects/{p}/inference-keys/{id}/resume`으로 재개한다. 현재 모델로 다음 사진을 받을 수 있으면 오류를 해제하고 사진 도착 감시 시간을 새로 시작한다. 기존 판정과 마지막 사진 도착 시각은 보존한다. 회수는 `DELETE /projects/{p}/inference-keys/{id}`다. 발급·회수·인증은 서버 감사 DB에 기록한다. 키당 분당 120회이며 지정된 프로젝트의 단일 사진 추론에만 쓴다. 쿠키와 CSRF 헤더는 필요 없다.

관리자 `GET /projects/{p}/inference-keys`의 `items`에는 `id, createdBy, createdAt, scope, lastUsedAt, useCount, revoked`가 있다. 현재 범위는 `line_inference`이며 마지막 사용 시각과 누적 횟수는 인증을 통과한 호출에서 집계한다. 사용 전에는 `lastUsedAt`이 null이다. 키 원문은 발급 응답에만 있다.

```sh
curl --fail-with-body -H "Authorization: Bearer $LINE_KEY" -F file=@photo.jpg \
  "$SERVER/api/v2/projects/$PROJECT/models/$MODEL/infer?timeoutSeconds=5"
```

```python
import os
from pathlib import Path
from modu_line import Client

line = Client(os.environ["INFER_URL"], os.environ["LINE_KEY"],
              certificate="/etc/modu/site-ca.pem", timeout=8, retries=1)
decision = line.inspect_file(Path("part-417.jpg"), request_id="batch7-part417")
print(decision.verdict, decision.reasons, decision.decision_id)
```

라인이 요청을 다시 보내거나 재시작하더라도 동일한 검사 건에는 최초 요청 번호와 같은 사진을 사용하십시오. SDK는 한 호출의 자동 재시도에 같은 요청 번호를 사용합니다. 설치와 오류 처리 방법은 [라인 PC SDK](line-gateway.md#라인-pc-sdk)를 따릅니다.

URL의 모델 자리에 `operating`을 사용하면 서버가 현재 운영 모델로 판정합니다. 이전 운영 모델을 명시하면 서버는 현재 운영 모델을 적은 한국어 메시지와 `model_not_designated`(HTTP 409)를 반환하며 판정 또는 요청 키를 기록하지 않습니다. 오류 세부의 `activeModelId`와 `activeModelDisplayName`으로 현재 모델을 다시 확인한 뒤 같은 요청 키와 사진으로 재전송하십시오. 이미 확정한 요청 키에는 기존 중복 처리 규칙이 적용됩니다.

응답은 decisionId, time, project, source, name, photoHash, modelId, modelVersion, policyVersion, policy, verdict, reasons, regions, partId를 포함한다. 추론 응답(첫 응답과 재전송, `LineAnswer`)에는 사람의 판정 이력(`overrideHistory`)이 없다. 뒤에 난 판정은 `verdict`와 `reasons`에 나타난다. 판정한 사람의 계정 이름, 시각, 메모, 사진을 본 시간, 이견 정리 사유는 라인에 보내지 않는다. `carriedDecision`과 `sourceDecisionChanged`, `changedAfterFirstReply.changedAt`은 늘 null이고 `regionDecisions`는 빈 목록이다. 라인 기록의 웹훅 통보도 같은 모양이다. 보내는 항목은 한 목록(`decision_records.for_line`)이 정하므로 기록에 새로 생긴 항목은 목록에 넣기 전까지 나가지 않는다. 확정과 정리의 응답(`LineDecision`), 결정 목록과 파일에는 이력이 그대로 있다. 그 이력의 각 항목에는 그 행동을 적은 `act`가 있을 수 있으며 `act.sampleUnreadable`이 true이면 판정할 때 그 사진의 현장 표본 배정 기록을 읽을 수 없었다는 뜻이다. 이 판정으로 재검은 끝나고 그 사진은 현장 증거에 넣지 않는다. `partId`는 서버가 그 요청 키로 저장한 부품 번호이며 처음 응답과 재전송의 응답에 똑같이 담긴다(검사 유형과 현장 표본 기준에 무관, `partId` 쿼리 없이 보낸 요청은 null). 호출한 쪽은 이 값이 보낸 번호와 같을 때만 합격을 쓴다. verdict는 합격·불합격·재검이다. 엔진 오류·시간 초과·사용 중·정책 미확인은 재검으로 처리한다. 전송 실패나 인증 실패로 결정 응답이 없으면 라인은 재검으로 보낸다. 추론 제한은 0초 초과 30초 이하이며 응답 기한 후 실행 중인 엔진은 종료될 때까지 슬롯을 점유한다. 단일 사진 추론은 한 번에 한 요청을 실행한다. 최근 두 프로젝트의 런타임을 보관하며 같은 프로젝트에서 모델을 바꾸면 교체한다. CPU 검사는 학습 대기열과 독립적이다. ONNX GPU 검사는 관리자가 MODU_PATCH_ORT_DEVICE=cuda:0처럼 지정하며 학습 스케줄러는 이 논리 장치를 배정 대상에서 제외한다. CUDA 실행 제공자의 메모리 할당 한도는 세션당 2 GiB이다.

합격 응답을 제어기에 전하지 못한 장비는 같은 라인 키로 `POST /projects/{p}/line-answers/not-delivered`에 `{requestKey,decisionId,reason}`을 보낸다. `requestKey`는 처음 요청의 `Idempotency-Key`, `decisionId`는 그 응답의 값, `reason`은 `plc_not_accepted`·`deadline_passed`·`restart`·`capture_unproven` 가운데 하나다. 저장된 합격은 사유 `not_delivered`의 재검이 되고 기록의 `notDelivered{reason,at,reasons}`에 남는다. 사람이 확정한 합격도 같으며 이력은 유지한다. 불합격과 재검은 그대로다. 이 경로는 합격을 만들지 않고 반복해도 결과가 같다. 응답은 200 `{decisionId,verdict,reasons}`다. 모르는 요청 키는 404 `not_found`, 맞지 않는 `decisionId`는 409 `decision_mismatch`, 다른 라인 키의 요청은 409 `idempotency_conflict`, 기록이 사라졌으면 409 `decision_record_missing`, 아직 정해지지 않은 요청은 503 `decision_pending`이다. 사유가 `capture_unproven`이면 기록의 판정과 관계없이 기록과 요청 키에 `capture: "unproven"`을 남기므로 그 뒤에 사람이 합격으로 확정해도 합격이 아니다. 그 밖에 형식이나 사유가 다르면 422, 라인 키가 없거나 다르면 401이다.

추론 요청의 선택 쿼리 `capture`는 사진이 이 부품의 촬영임을 장비가 증명할 수 있는지를 말한다. 게이트웨이는 `unproven`을 보낸다. 항목이 있으면 값과 관계없이(`proven`, 빈 값 포함) 합격으로 답하지 않는다. 합격이 될 요청은 `verdict` 재검, `reasons` `["capture_unproven"]`, `capture` `"unproven"`으로 저장하고 답하며 시운전과 사람의 판정을 이어받은 합격도 같다. `modelVerdict`와 `fieldAssignment.wouldPass`는 모델의 답 그대로이고 `fieldAssignment.passWithheld`가 true다. 요청 키와 함께 지문 옆의 별도 열에 저장하며, 한 번 저장한 값은 지워지지 않는다. 거절되거나 기록에 실패하거나 아직 답하지 않은 요청이 말한 것도 같다. 값이 늘어난 재전송은 다른 요청(409)이 아니다. 재전송에만 있으면 저장된 합격을 재검으로 바꾸고, 처음 요청에만 있어도 그 뒤의 재전송은 합격이 아니다. 사람이 합격으로 확정해도 `verdict`는 재검, `reasons`는 `["capture_unproven"]`이다. 이 규칙은 `verdicts.line`에 있어 모든 출구가 같다. 그 의견은 원장에 그대로 남고, 제품 밖으로 나가는 값(확정·정리·추론 응답, 결정 목록과 검색, JSONL, CSV의 판정 변경 이력, 웹훅 본문)은 합격으로 읽히지 않게 바꾼다(`decision_records.as_sent`): `humanVerdict`를 넣지 않고, `overrideHistory` 항목과 그 안의 `act`, `lineSecondCheck`에서 `decision`·`verdict`의 `OK`는 `opinion: "OK"`, `previous`의 `OK`는 `previousOpinion: "OK"`가 된다. 사람의 불합격은 그대로 `decision: "NG"`다. 확정 요청의 `partChecked`와 `note`를 받고서 말없이 버리지 않는다. 사진이 없거나 읽을 수 없는 기록의 `OK`에 둘 다 있을 때만 저장한다. 사진이 있는 기록의 `OK`나 되돌리기에 보내면 촬영 증명 여부와 관계없이 422 `part_check_not_available`이며 원장은 바뀌지 않는다. `NG`에 보내면 불합격을 저장하고 저장하지 않은 항목의 이름을 응답의 `notStored`(없으면 빈 목록)에 적는다. 유리한 현장 근거, 기준 보정, 다른 기록의 판정에는 쓰지 않으며, 추이의 `confirmedPass`, 변화 감지의 `reviewed`·`failToPass`, 불합격 표본의 번복 수에도 더하지 않는다. 사람의 불합격은 불합격이다. 항목이 없는 요청의 동작은 바뀌지 않는다.

**이번 버전의 추론 경로는 어떤 응답에도 합격을 담지 않는다.** 합격이 될 응답은 HTTP 200의 `verdict` 재검, `reasons` `["line_pass_not_released"]`이다. 첫 응답, 재전송, 이전 판정을 이어받은 응답, 사람이 합격으로 확정한 기록의 재전송이 모두 같다. 새 사진의 기록은 `modelVerdict`와 점수를 그대로 둔 재검이며 재검 목록에서 사람을 기다린다. 사람이 확정한 합격은 원장, 목록, 파일, 집계, 통보에서 합격이고 라인의 응답만 다르다. 스위치는 상수 `line_answers.PASS_RELEASED` 하나이며 설정, 환경 변수, 요청 항목, 저장값으로 바꿀 수 없다. 출구는 `line_inference.handed_out`이다. 시운전 응답에는 적용하지 않는다. 아래 두 문단의 합격 경로는 이 상수가 참일 때의 동작이다.

사진(`file`)이 두 장 이상인 추론 요청은 422 `several_photos`, 같은 쿼리 항목의 값이 서로 다른 요청은 422 `repeated_parameter`이며 기록을 남기지 않는다. 파일 이름이 비어 있으면 요청 키를 이름으로 쓴다. 프로젝트 설정을 읽지 못하면 새 사진은 재검(`stop_unconfirmed`, 모델의 불합격은 불합격)으로 기록하고 답하며, 저장된 합격의 재전송도 오류가 아니라 재검이다. 요청 키 하나는 언제나 판정 하나를 가리킨다. 답 없이 끝난 요청의 키는 같은 판정 번호로 다시 판정한다.

합격은 응답을 내보낸 뒤에 확정한다. 그 전의 기록은 `verdict` 재검, `reasons` `["not_delivered"]`, `answerState` `unconfirmed`다. 기한(`remainingMs`) 안에 내보내면 합격과 `confirmed`, 아니면 재검과 `not_delivered`가 된다. 통보는 확정한 뒤에 한 번 보내며, 확정되지 않은 기록의 통보는 60초 뒤 재검으로 보낸다. 판정 목록, 내려받기, 통보, 사람의 판정에 대한 응답(`PUT /line-decisions/{id}/confirmation`, `/settlement`)의 `verdict`는 지금의 판정이다. 같은 사진의 불합격이나 엇갈린 판정, 답한 뒤에 생긴 중지(기준, 이름표, 영역, 운영 모델, 변화 감지 보류, 현장 확인에 따른 중지), 읽을 수 없는 값이 있으면 모델의 합격은 재검이며 `handoutStop{code,message}`에 이유가, `recordedVerdict`에 당시 판정이 있다.

저장된 합격을 지금 내보내도 되는지는 `pass_stops.CONDITIONS` 하나가 정한다. 첫 응답과 재전송은 `line_inference.automatic_pass_stop(project, state, record)`로, 다른 출구는 `pass_stops.Stops`로 같은 목록을 묻는다. `record`는 원장의 기록 전체이며 접수 때 저장한 값(도착 시각, `lineKey`, 모델)과 번호를 여기서만 읽는다. 값이 기록에 없으면 `stop_unconfirmed`, 지금 읽지 못하면 `pass_unconfirmed`다. 돌려주는 값은 없음(None) 또는 사유 코드 하나다. 재전송은 그 사유의 재검을 HTTP 200으로 답한다(`line_answers.keep_refusal`). 부품에 관한 사실이면 자동 합격이던 기록을 재검으로 바꾸고, 답한 뒤에 생긴 중지이면 저장된 판정을 그대로 두고 `passStopped{reason,at,reasons,revision}`를 곁에 적으며 재검 통보를 대기열에 넣는다. 그 뒤에는 사람이 확정한 합격도 모든 출구에서 재검이다. 사람이 그 뒤에 합격으로 확정하기 전까지 같은 사유로 답한다. 같은 키의 재전송에 남는 409는 `idempotency_conflict`, `decision_record_missing`과 양품 이름표를 지정하지 않은 프로젝트의 `line_model_mode`다. 운영 모델이 아닌 모델을 지정한 새 요청은 계속 409 `model_not_designated`다.

라인 시운전은 같은 라인 키로 `POST /projects/{p}/line-commissioning`에 `{run,seconds}`(실행 번호는 16자리 16진수, 0~300초, 0은 닫기)를 보내 시운전 기간을 연다. 기간은 프로젝트마다 하나이며 다른 실행이나 다른 키의 기간이 살아 있으면 409 `commissioning_busy`다. 응답은 `{run,open,expiresAt}`다. 추론 요청에 `commissioningRun`을 붙이면 기간이 열려 있을 때 서버가 그 순간 운영과 같은 결정을 감사 표본 없이 계산하고, 결정을 시운전 기록(`mes.commissioning_decisions`)에만 남긴다. 요청 키 기록, 사진 이력, 현장 증거, 검토 대기열, 통계, 변화 감시, 내보내기에는 들어가지 않는다. 응답에는 `commissioningRun`이 같은 값으로 담기며, 기간이 없으면 `재검`·`commissioning_closed`로 답한다. 열린 기간은 `GET /projects/{p}/operations-status`의 `lineCommissioning{keyName,openedAt,expiresAt}`로 보인다.

점수가 유효한 라인 사진을 재검으로 보낼 때는 현장 표본 기준이 없어도 원본을 저장한다. `GET /review`의 `kind=line`에서 확인할 수 있다. 표본에 배정하지 않은 사진은 현장 표본 수에 포함하지 않는다. 시간 초과, 판정 실패 등으로 점수를 얻지 못한 사진은 별도로 재검한다. 보관된 라인 사진은 조회·판정 시 결정 기록과 대조하며, 원본이 없으면 404, 해시가 다르면 409다. 사람이 확정하거나 되돌려도 같은 요청 번호로 장비가 다시 받는 최초 응답은 바뀌지 않는다.

### MES 결정 기록과 통보

운영 알림 수신기는 프로젝트와 `X-Modu-Delivery-Id`의 조합으로 재전송을 중복 제거하십시오.

`GET /projects/{p}/operation-day`는 현재 서버 시간대와 날짜(`timeZone`, `day`), 현재 시각과 오늘·내일의 시작 시각(`now`, `start`, `end`, UTC)을 반환한다. `오늘 검사`는 이 두 경계를, 운영 추이와 변화 감지는 같은 서버 시간대를 쓴다. 기록의 날짜 검색은 해당 시간대의 시작일 0시와 종료일 다음 날 0시를 UTC로 변환해 보낸다. API에 시간대 없이 날짜만 보내는 기존 조회는 UTC 0시를 유지한다.

`GET /projects/{p}/decision-summary?start=2026-12-01&end=2026-12-02`는 결정 기록의 시작 포함·끝 제외 범위를 한 번에 집계한다. 두 경계를 모두 보낸다. 현지 시각의 하루가 길어지는 날을 포함해 최대 25시간을 조회할 수 있다. `inspected`는 비운영 검사를 제외한 `passed`(합격), `failed`(불합격), `waiting`(재검), `sorted`(종류 분류)의 합이다. `confirmed`는 그중 이번 검사에서 사람이 직접 확정한 수다. 되돌리거나 근거가 바뀌어 재검이 된 판정과 이전 검사에서 이어받기만 한 판정은 제외한다. `trial`은 제외한 시험 검사 수다. `lineLast`는 마지막 라인 접수 시각이며 없으면 null이다. `lastByWatch`에는 실시간 검사 번호별 마지막 판정 시각이 담긴다. `unreadable`은 판정 이력을 해석할 수 없는 검사 사진의 결정 번호(최대 100건)다. 그 기록의 합격은 `waiting`에 세고, 검토 목록이 사유 `record_unmatched`로 다시 판정을 요청한다. 범위 안에서 출처·시각·모델·라인 기록의 이력·시험 여부 등 집계에 필요한 항목을 확인할 수 없는 기록은 어느 수에도 넣지 않고 `uncounted`에 건수를, `uncountedRecords`에 결정 번호(최대 100건)를 담는다. 이때 나머지 수는 하한이다.

`GET /projects/{p}/decisions?start=2026-12-01T00:00:00Z&end=2026-12-02T00:00:00Z&limit=100`은 시작 포함·끝 제외 UTC 시간 범위를 결정 시각·ID 순서로 조회한다. 기본은 오래된 기록부터이며 `newestFirst=true`를 보내면 최신 기록부터 역순으로 조회한다. 정렬 순서를 바꾸면 첫 쪽부터 다시 조회한다. JSON은 `{items,nextCursor}`이며 다음 호출에 `after={nextCursor}`를 추가한다. `format=csv`는 UTF-8 BOM CSV, `format=jsonl`은 한 줄 한 결정이며 다음 쪽은 응답 헤더 X-Next-Cursor로 전달한다. 최대 1,000건이다. `start`와 `end`에 `YYYY-MM-DD`를 보내면 해당 날짜의 UTC 자정을 사용한다. 예를 들어 12월 1일 하루는 `start=2026-12-01&end=2026-12-02`로 조회한다. 시각을 보낼 때는 초와 시간대를 포함한 ISO 8601 형식으로 보낸다. JSON, CSV, JSONL에 기존 `reasons:string[]`와 같은 순서의 `reasonDetails:{code:string,message:string}[]`가 추가된다. 검사 사진의 `reasonCode`와 `reasonMessage`가 같은 코드와 한국어 문구를 제공한다. 결정의 원본 시각과 ID는 작업자 확정·되돌림 후에도 유지한다. watch 기록의 publication은 접수 모드, discovery는 scan이다. 해시를 확보하지 못한 읽기 실패는 photoHash가 null이다. 결정 목록과 검색에서 `sorting: true`는 검사 당시의 종류 분류를 뜻한다. `overrideHistory`는 수정 순서다. `event: undo`는 확정 되돌림, `closureReason`이 있는 결정은 처리 불가 사진의 불합격 마감이다. 그 밖의 종류 분류 결정은 `decision`이 `NG`나 `OK`여도 종류 이름이다.

결정 목록과 검색의 `secondCheck`는 현재 판정에 적용되는 두 사람 확인 상태입니다. `pending`(대기), `agreed`(동의), `disagreed`(다른 의견), `unmatched`(대조 불가) 중 하나이며 해당 사항이 없으면 비어 있습니다. CSV에서는 `두 사람 확인` 열에 표시하고, 바로 뒤 `첫 확인자의 이름과 의견 표시 여부` 열에 두 번째 의견을 저장할 때까지 그 계정에 표시했는지를 적습니다. 이전 판정에 대한 의견과 시각은 검사 보고서의 두 사람 확인 이력을 참조하십시오.

결정 목록과 검색의 JSON·CSV·JSONL은 무작위 표본 확인(`fieldAssignment.stream=audit`)이 끝나기 전에는 예측 이름표, 점수, 합격 후보 여부와 후보 위치를 가립니다. 해당하는 두 사람 확인은 같은 판정 차수에 두 번째 사람이 동의해야 끝납니다. 가린 값은 없거나 비어 있으므로 0이나 검출 없음으로 세지 마십시오. 원장과 이미 보낸 통보는 바뀌지 않습니다. `GET /decision-search`의 `verdict`는 목록에 표시되는 판정으로 거릅니다. 두 사람 확인을 기다리는 합격은 `재검`으로 찾습니다.

지금 내보내지 않는 합격은 결정 목록과 검색(JSON, CSV, JSONL), `GET /inspections/{id}/photos`, 검사 결과 CSV, 새 보고서에서 재검입니다. 결정 기록의 `verdict`는 `재검`이고 `reasons`와 `reasonDetails`에 이유가 있습니다. 검사 사진은 `verdict`와 사람이 답한 `decision`이 `REVIEW`이고 `reasonCode`와 `reasonMessage`에 이유가 있습니다. `handoutStop`은 같은 이유 `{code,message}`이며 막힘이 없으면 null입니다. 두 번째 사람을 기다리는 합격은 `handoutStop` 없이 `secondCheck: "pending"`으로 구별합니다.

`recordedVerdict`는 그때 답한 판정(결정 기록은 `합격`, 검사 사진은 `OK`)이며 현재 판정과 다를 때만 있습니다. CSV의 열 제목은 `당시 판정`입니다. 이력이므로 부품을 내보내는 기준으로 쓰지 마십시오. 첫 판정을 가려야 하는 사용자에게는 보내지 않습니다. 되돌리기, 이어받은 합격의 종료, 같은 사진의 불합격처럼 기록 스스로 재검이 된 합격에도 있습니다. 이때 `handoutStop`은 없고 이유는 사진의 `returnedFor`와 `reasonMessage`, 결정 기록의 `reasons`(`changed_evidence` 다음의 코드)와 `reasonDetails`에 있습니다. 검사 요약의 수량, `GET /decision-search`의 `verdict` 거르기, 하루 집계, 추이와 확인할 일 목록은 저장된 판정으로 세므로, 답한 뒤에 막힌 합격을 아직 합격으로 셉니다.

모델이 재검으로 보낸 검사 사진의 확정을 되돌리면 그 사진은 다시 모델의 재검이 되고 이유도 모델의 것입니다. 이때만 `undoneToRecheck`가 `true`입니다. 첫 판정을 가려야 하는 사용자에게 가린 판정이 있는 사진은 이 값 없이 평소의 재검으로 옵니다. `decisionRevision`의 크기로 되돌린 사진인지 추정하지 마십시오.

이미 발행한 보고서의 상태에는 `issuedAt`(발행 시각, UTC)이 있고 파일 응답에는 `X-Issued-At`이 있습니다. 그 안의 현재 판정은 발행할 때의 판정입니다. 지금의 판정이 필요하면 보고서를 새로 만드십시오.

삭제한 검사의 결정 기록도 그대로 남는다. 목록과 JSON 줄 파일은 그 기록에 `inspectionDeleted: true`를 적고, CSV는 ‘삭제한 검사’ 열에 적는다. 그 밖의 기록에는 이 키가 없다.

`GET /projects/{p}/decision-search`도 `format=csv`와 `format=jsonl`을 지원한다. 검색 조건과 기간, 최신순을 그대로 적용하며 한 번에 최대 200건이다. 다음 쪽은 X-Next-Cursor 값을 `after`에 넣고 기간과 검색 조건을 유지한다. 결정 목록과 검색이 반환하는 CSV와 JSON 줄 파일의 X-Record-Count 응답 헤더는 해당 파일의 결정 건수다. 결정 목록과 검색 CSV의 끝에서 두 번째 열은 `부품 번호`다. 자동으로 붙인 모델 이름의 생성 시각도 X-Modu-Timezone에 맞춘다. CSV의 `시각`과 `모델 생성 시각` 열 제목은 그 표시 시간대를 괄호에 적는다(예: `시각(Asia/Seoul)`). 요청에 시간대가 없으면 설치 시간대(`MV_TIMEZONE`, 없으면 서버 시계)다. JSON과 JSON 줄은 UTC ISO 8601 그대로다.

서버 관리자나 프로젝트 담당자가 `PUT /projects/{p}/decision-webhook`에 HTTPS 수신 주소를 `url`로 보내면 `{enabled:true,secret}`를 반환합니다. `url`이 null이면 통보를 끕니다. 설정을 저장하면 이전 암호와 최근 전송 시도 기록, 대기 중인 결정·수정과 시험 통보를 지웁니다. 아직 전송하지 못한 운영 알림은 남아 다음 수신 주소로 전달될 수 있습니다. 도우미로 주소만 바꾸면 기존 서명 암호를 유지합니다.

수신 서버는 `X-Modu-Timestamp`와 `X-Modu-Delivery-Id`를 각각 ASCII로 읽고 두 값과 JSON 원문 바이트를 마침표(.)로 연결합니다. 서명 암호로 HMAC-SHA256을 계산해 16진 문자열을 `X-Modu-Signature-V2`와 비교합니다. 기존 `X-Modu-Signature`는 JSON 원문 바이트만 서명하므로 시각과 전송 번호를 확인할 수 없습니다. 수신 시각의 허용 범위와 중복 여부를 확인하고 결정·수정 통보에서는 `decisionId`마다 `noticeRevision`이 가장 큰 통보만 따르십시오. [수신 확인과 재전송 기준](../manual/administrator.md#통보웹훅)을 따르십시오.

같은 권한으로 `GET /projects/{p}/decision-webhook`을 호출하면 `{enabled,configuredBy,url,pendingCount,failedCount,attempts}`를 반환합니다. `attempts`에는 최근 시도부터 최대 20건의 `deliveryId, type, attemptedAt, attempt, status, error`가 있습니다. `type`은 `decision`(결정·수정), `test`(시험 통보) 또는 운영 알림의 종류입니다. 이전에 종류를 기록하지 않았거나 종류를 알 수 없으면 null입니다. 전송 본문에는 이 구분을 추가하지 않습니다. HTTP 응답이 없으면 `status`는 null이고 `error`는 시간 초과, 연결 또는 주소 확인의 실패 사유입니다. 2xx 이외의 응답은 `http_error`입니다. 보내지 않고 대기열에서 내린 결정 통보도 `status` null로 남습니다. `superseded`는 같은 `decisionId`의 더 새 통보로 대신한 것이고, `record_missing`은 결정 기록이 없어 합격으로 통보할 근거가 없는 것입니다. `restored_pass_held`는 복원한 뒤 사람이 다시 판정하지 않아 보류한 합격입니다.

결정·수정 통보의 본문은 보내는 순간의 결정 기록으로 만들며 재시도할 때도 다시 만듭니다. `verdict`는 결정 목록과 같습니다. 두 사람 확인을 기다리는 합격은 `verdict: "재검"`, `reasons: ["second_check_pending"]`, `humanVerdict: null`이고 첫 사람의 판정은 `overrideHistory`에 누구의 것인지 없이 남습니다. 두 번째 사람이 동의하면 새 전송 번호로 `합격`을 한 번 보냅니다. 업그레이드 뒤 기록을 대조하는 동안에는 결정 통보를 보내지 않고 대기열에 둡니다. 본문의 `noticeRevision`은 같은 `decisionId`의 통보 순서를 정하는 정수입니다. 나중 통보일수록 크고 연속하지 않습니다. 내용이 같은 재시도는 같은 `noticeRevision`과 같은 전송 번호를 쓰고, 내용이 달라진 재시도는 더 큰 `noticeRevision`과 새 전송 번호를 씁니다. 이전 전송 번호는 전송 기록에 `superseded`로 남습니다. 서버는 시도할 때마다 대기 중인 통보의 번호를 최신 번호와 대조해 이전 통보를 버리고 전송 기록에 `superseded`로 남깁니다. 전송 중에는 프로젝트를 잠그지 않으므로 그 사이의 정정은 더 큰 번호의 통보로 이어집니다.

**통보에는 사람에 관한 항목이 없습니다.** 계정 이름, 메모와 정리 사유, 사진을 본 시간은 어떤 통보에도 싣지 않습니다. 누가 판정했는지는 결정 목록에서 확인하십시오. 통보는 아래에 적은 항목으로만 만들며(`backend/api/v2/notice_body.py`), 해당하지 않는 항목은 본문에 없습니다.

| 통보 | 싣는 항목 |
|---|---|
| 결정·수정(`type` 없음) | `decisionId`, `noticeRevision`, `time`, `receivedAt`, `project`, `source`, `runId`, `rowId`, `name`, `partId`, `approximatePart`, `photoHash`, `modelId`, `modelVersion`, `modelDisplayName`, `policyVersion`, `verdict`, `initialVerdict`, `humanVerdict`, `modelVerdict`, `modelWouldPass`, `reasons`, `prediction`, `score`, `defectScore`, `regions`, `inputStats`, `alignment`, `upright`, `sorting`, `trial`, `publication`, `discovery`, `decisionSourceRun` |
| └ `reasonDetails[]` | `code`, `message` |
| └ `overrideHistory[]` | `revision`, `event`, `decision`, `previous`, `opinion`, `secondCheck`, `at` |
| └ `regionDecisions[]` | `evidenceHash`, `decision`, `reviewedAt`, `sourceRun`, `sourcePhotoId` |
| └ `carriedDecision` | `sourceRun`, `decision`, `reviewedAt` |
| └ `sourceDecisionChanged` | `reason`, `at`, `carriedDecision` |
| └ `lineKey` | `id` |
| └ `policy` | `threshold`, `effectiveThreshold`, `reviewThreshold`, `normalLabel`, `modelCreatedAt`, `automaticPassSuspended`, `reason`, `passCriterion{rule,reason,minimumDefects,ruleRevision}` |
| └ `fieldAssignment` | `stream`, `sampled`, `percent`, `wouldPass`, `automaticPass`, `suspended`, `reason`, `assignedAt`, `auditDeadline` |
| `test` | `type`, `project`, `time` |
| `input_stopped` | `type`, `time`, `project`, `message`, `inputType`, `inputId`, `modelId`, `lastPhotoAt`, `expectedIntervalSeconds` |
| `watch_behind` | `type`, `time`, `project`, `message`, `inputType`, `inputId`, `modelId`, `oldestWaitingAt`, `waiting`, `lost`, `limitSeconds` |
| `frozen_camera` | `type`, `time`, `project`, `message`, `inputType`, `inputId`, `modelId`, `consecutive` |
| `designation_removed`, `model_files_changed`, `backup_failed`, `backup_overdue`, `low_disk_space`, `inspection_on_cpu`, `certificate_ending`, `daily_rejections` | `type`, `time`, `project`, `message` |
| `drift_alert` | `type`, `project`, `day`, `timeZone`, `modelId`, `metric`, `value`, `threshold`, `evidence` |
| `drift_watch` | `type`, `time`, `project`, `message`, `eventId`, `modelId`, `state`, `level`, `photos` |
| `reject_suspended` | `type`, `time`, `project`, `message`, `modelId`, `decisionId`, `samples`, `overturned`, `overturnLower95`, `pendingAtStop`, `limit` |
| `pass_copy_missing` | `type`, `time`, `project`, `message`, `runId`, `photoId`, `name`, `folder`, `reason`, `file`, `folderChanged`, `folderUnconfirmed`, `folderReleased` |
| `passes_changed` | `type`, `time`, `project`, `message`, `change`, `cause`(`upgrade`·`setting`), `ended`, `standing`, `lines`, `notices`, `list` |
| `line_pass_withdrawn` | `type`, `time`, `project`, `message`, `decisionId`, `name`, `partId`, `reason` |
| `field_gate_opened`, `field_gate_closed`, `field_pass_miss` | `type`, `time`, `modelId`, `decisionId`, `runId`, `rowId`, `lineDecisionId`, `goodOnlyUnverified`, `goodOnlyFirstMiss`, `gate`, `previousGate`, `history`, `message` |

마지막으로 보낸 통보는 현재 판정과 같습니다. 합격으로 통보한 기록이 어떤 이유로든 합격이 아니게 되면 현재 판정을 담은 정정 통보를 한 번 보내고, 기다리던 합격이 확정되면 합격 통보를 한 번 보냅니다. 두 통보 모두 `noticeRevision`이 앞선 통보보다 큽니다. 두 사람 확인 설정처럼 많은 기록에 영향을 주는 변경에서는 기록마다 한 건씩 보내고, 메일 수신자에게는 건수와 목록을 담은 알림 한 통만 보냅니다. 새 버전의 첫 시작에서 바뀐 기록은 기록별로 통보하지 않고 `passes_changed` 한 건으로 알립니다. `ended`는 재검으로 바뀐 합격 수, `standing`은 합격으로 확정된 수이며, `list`의 `GET /projects/{p}/decision-search?change=…`에서 목록을 확인합니다.

프로젝트 파일이나 설정을 읽을 수 없어 합격이 지금도 서는지 대조하지 못하면 그 통보는 보류합니다. 보내지도 고치지도 않으며 전송 실패와 같은 간격으로 다시 확인합니다. 서버를 시작할 때 설정을 읽지 못했거나 실행하는 동안 1분 간격으로 두 번 이어서 읽지 못했으면 보류를 끝내고 `재검`(이유 `pass_unconfirmed`)으로 보내며, 앞서 합격으로 보낸 기록도 `재검`으로 정정해 보냅니다. 설정을 다시 읽으면 합격인 기록을 합격으로 다시 보냅니다. `GET /projects/{p}/operations-status`의 `heldNotices`가 `{count,reason:"project_unreadable",message}`로 알려 주고, `GET /server/admin-summary`의 `alerts.heldNotices`는 목록에 나오지 않는 프로젝트 폴더까지 셉니다. 불합격과 재검 통보는 대조할 합격이 없으므로 보류하지 않습니다.

합격으로 통보한 기록을 결정 기록에서 더 읽을 수 없으면 `재검`(이유 `record_damaged`)으로 한 번 정정해 보냅니다. 대기열에 있는 통보나 메일 자체를 읽을 수 없으면 원래 내용을 서버에 보관하고 대기열에서 뺀 뒤 다음 통보를 이어서 보냅니다. 그 통보가 어느 결정에 관한 것인지 확인되고 결정 기록을 읽을 수 있으면 현재 판정을 새 통보로 보내고, 최근 전송 시도의 `error`는 `notice_rewritten`입니다. 그렇지 않으면 `error`는 `notice_unreadable`이고 `GET /projects/{p}/operations-status`의 `unreadNotices`가 `{count,items:[{deliveryId,channel,type,decisionId,foundAt}]}`로 알립니다. `channel`은 `webhook` 또는 `mail`이며, `type`과 `decisionId`는 확인할 수 없으면 null입니다. 담당자나 서버 관리자가 `POST /projects/{p}/operations-status/upgrade-notices/acknowledge`로 확인하면 목록에서 빠집니다. 저장된 메일 받을 주소를 읽을 수 없으면 전송 시도의 `error`는 `recipients_unreadable`이고, 운영 알림은 주소를 다시 저장할 때까지 재전송 대상으로 남습니다.

`POST /projects/{p}/decision-webhook/test`는 서명 본문 `{type:"test",project,time}`을 보내도록 접수하고 202와 `{deliveryId}`를 반환합니다. 통보를 껐다면 409 `webhook_disabled`입니다. 결정·수정과 시험 통보는 2초부터 최대 1시간까지 간격을 늘려 재시도합니다. 운영 알림은 한 차례에 최대 10회 시도합니다. 첫 실패부터 7일 동안 한 시간 간격으로 다시 접수할 수 있습니다. 새 회차에는 같은 전송 번호로 시도 횟수를 1부터 다시 셉니다. 실패 목록에서 수동으로 재전송을 요청하는 권한은 서버 관리자에게 있습니다.

### 운영 알림 전송 상태

프로젝트 읽기 권한으로 다음 두 경로에서 상태를 확인합니다. 수신 주소, 서명 암호, 메일 본문은 이 목록에 포함되지 않습니다.

| 경로 | 전송 실패 | 재전송 대기 |
| --- | --- | --- |
| `GET /projects/{p}/operations-status` | 웹훅 `failedAlerts` | `retryingAlerts` |
| `GET /projects/{p}/alert-mail/failures` | 메일 `failed` | `retrying` |

재전송 대기 목록에는 실패 이력이 있는 운영 알림만 들어갑니다. 판정·수정과 시험 전송은 제외합니다. 각 항목의 `deliveryId`는 전송 번호, `type`은 알림 종류(미확인 시 null), `attempts`는 이번 차례의 시도 횟수입니다. 다시 접수한 직후에는 0입니다. 메일의 `partial`이 true이면 중계 서버가 이미 일부 주소를 수락했습니다.

웹훅 통보를 끈 채 보류하거나 전송에 실패한 알림이 있으면 `webhookBlocked`가 true입니다. 이때 `retryingAlerts`는 비어 있고 `heldAlerts`에 첫 시도 전까지 포함한 보류 목록이 표시됩니다. 전송 실패 목록은 그대로 남습니다. 수신 주소를 설정하기 전에 서버 관리자가 `POST /projects/{p}/operations-status/alerts/{deliveryId}/retry`로 다시 전송을 요청하면 409 `webhook_disabled`를 반환합니다.

백업에는 수신 주소와 서명 암호를 넣지 않고 수신 주소가 있었다는 사실만 남깁니다. 수신 주소가 있던 프로젝트를 복원하면 `GET /projects/{p}/decision-webhook`이 `enabled:false`와 `reentryRequired:true`를 반환하고, 운영 현황의 `receiverReentry`(`message`, `heldCount`)가 이를 알립니다. 이 상태에서는 결정·수정 통보와 운영 알림을 전송 대기열에 원래 시각 그대로 보관하고 보내지 않습니다. 수신 주소를 저장하면 보관한 통보를 접수한 순서대로 그 주소로 보냅니다. 같은 `decisionId`의 통보가 여럿이면 마지막 것만 보냅니다. `url`에 null을 보내면 통보를 끝낸 것으로 기록합니다(접근 기록의 `notifications_ended_after_restore`). 이때는 통보를 끌 때와 같이 결정·수정과 시험 통보를 지웁니다. 복원 뒤의 새 전송 번호는 원래 서버가 백업 뒤에 쓴 번호와 겹치지 않도록 크게 건너뜁니다. 번호가 이어지지 않는 것은 통보가 빠진 것이 아닙니다. 복원하면 합격이 아니라고 알린 기록과 합격이 아닌 채로 보관한 통보를 더 큰 `noticeRevision`으로 다시 보냅니다. 합격이라고 알린 기록은 다시 보내지 않습니다. 합격인 채로 보관한 통보는 원래의 전송 번호와 `noticeRevision`으로 보내므로, 원래 서버에서 더 새로운 통보를 받은 수신 서버는 이를 따르지 않습니다. 이 예외는 `decisionId`, `photoHash`, `modelId`가 같은 합격과 종류까지 같은 분류 결과(`분류 · …`)에만 적용하며, 그 밖의 항목은 보낼 때의 기록으로 다시 쓰므로 다를 수 있습니다. 그 외의 통보는 새 전송 번호와 더 큰 `noticeRevision`으로 보냅니다. 다만 백업에 있던 사진을 새로 합격이나 분류 결과로 통보하는 것은 사람이 복원한 서버에서 다시 판정한 뒤에만 합니다. 서버는 어느 종류가 부품을 통과시키는지 알 수 없으므로 분류 결과를 합격과 같이 다룹니다. 그 전에는 설정을 바꾸거나 서버를 다시 시작해도 보내지 않고 새 `noticeRevision`도 주지 않으며, `GET /projects/{p}/operations-status`의 `restoredPasses`가 `{count,reason:"restored_pass_held",message,items:[{decisionId,name}]}`로 알립니다(`items`는 최대 20건). 사람이 판정하거나 기록이 더는 그렇게 읽히지 않으면 목록에서 빠집니다. 되돌리기, 이견, 영역 답변과 다른 기록에서 이어받은 판정은 다시 판정한 것으로 보지 않습니다. 복원한 뒤에 만든 기록에는 적용하지 않습니다. 다만 복원한 뒤 프로젝트가 입력 폴더에서 처음 검사를 시작할 때 이미 들어 있던 파일에서 접수한 사진에는 적용합니다. 그때 폴더에서 찾은 가장 늦은 변경 시각(`st_ctime`)을 저장해 두고, 뒤에 접수하는 파일과 같은 폴더의 다음 검사에서 그 시각까지의 파일을 구분합니다. 서버의 시각과는 비교하지 않습니다. 직접 올린 사진과 라인 요청에는 적용하지 않습니다. 이 사진의 사본도 같은 규칙을 따릅니다. 새로 만드는 판정별 사본은 `합격`이나 종류 폴더 대신 `재검` 폴더에 넣고, 백업할 때 `합격` 폴더에 있던 사본은 그대로 둡니다. 통보 주소가 없는 프로젝트의 `restoredPasses`는 사본만 보류한다고 알립니다. 복원한 뒤 다시 시작한 실시간 검사에 새로 들어온 사진의 번호, 첫 전송 번호와 새 `noticeRevision`은 복원할 때의 서버 시각(밀리초)과 백업의 마지막 번호 가운데 큰 값보다 48시간 이상 뒤의 값에서 시작하는 13자리 수입니다. 사진이나 통보가 빠진 것이 아닙니다. 전송 번호의 시작 값은 통보 주소가 없던 프로젝트에도 저장하므로 나중에 주소를 등록해도 같은 번호를 다시 쓰지 않습니다. 합격인 채로 보관했으나 저장된 내용을 읽을 수 없는 통보는 다시 보내지 않고 운영 현황의 읽을 수 없는 통보 목록에 표시합니다.

메일 응답의 `blocked`가 `relay`이면 주소를 저장했으나 중계 설정이 없거나 잘못된 상태입니다. `recipients`이면 실패한 알림이 남아 있고 현재 메일 알림은 꺼져 있습니다. 그 외에는 null입니다. 서버 관리자가 `POST /projects/{p}/alert-mail/failures/{deliveryId}/retry`로 다시 보내기를 요청하면 해당 오류가 있을 때 각각 409 `mail_unavailable`, 409 `mail_disabled`를 반환하고 실패 항목을 유지합니다. 202는 접수만 확인합니다.

서버 관리자의 `GET /server/admin-summary`에서 `alerts.failedAlerts`와 `alerts.retryingAlerts`는 각 경로의 실패 건수와 재전송 대기 건수를 각각 합산한 값입니다. `alerts.heldAlerts`는 웹훅 전송 보류 건수로, 실패와 재전송 대기 건수에서 제외합니다. `alerts.blockedMailProjects`는 중계 설정을 확인해야 하는 프로젝트 수입니다. `alerts.copyFolders`는 서버 관리자가 확인하거나 다시 등록할 때까지 사본을 새로 넣지 않는 판정별 복사 폴더의 이름, `alerts.copyNotices`는 운영 현황의 사본 알림에 남은 그 밖의 건수, `alerts.stoppedProjects`는 시작하지 못했거나 읽을 수 없는 검사가 있는 프로젝트 수입니다. 전송 실패, 재전송 대기, 중계 설정 문제가 함께 있어도 `affectedProjects`에는 한 번만 포함됩니다.

### 저장 공간 알림과 출력 사본

`GET /projects/{p}/operations-status`의 `storageIssues`와 서버 관리자의 `GET /server/admin-summary`는 다음 세 가지도 알리며, 설정한 웹훅과 메일로 한 번씩 보냅니다. `copies_confirm`은 기한이 지난 사본의 정리가 관리자의 확인을 기다리는 상태이고 `copyQuestions[{name,count,total}]`에 출력 폴더별 장수가 있습니다. `copies_not_written`은 출력 폴더에 사본을 쓰지 못한 상태이며 `copiesWaiting`에 출력 폴더의 이름, 까닭 `cause`(`full` 또는 `unavailable`)와 기다리는 장수가 있습니다. 사본을 모두 저장하면 없어집니다. `backups_unreadable`은 남길 백업 가운데 끝까지 읽을 수 있는 것이 없어 이전 백업을 지우지 않는 상태입니다. 백업 목록의 `withoutRecord`와 `damaged`는 `{name,folder,bytes}`의 목록으로, 각각 성공한 기록이 없는 파일과 끝까지 읽을 수 없는 파일입니다. 둘 다 보관 개수에 넣지 않습니다. 팀을 쓰지 않는 설치에서는 사본 정리의 확인 요청에 `password`를 넣지 않습니다.

### 운영 모델의 자동 불합격 중지

`GET /projects/{p}/operations-status`의 `passCopyIssues`는 실시간 검사 사본과 판정별 복사로 만든 파일 가운데 합격을 거뒀으나 `합격` 폴더에서 찾지 못했거나(`missing`) 현재 판정의 폴더로 아직 옮기지 못한(`waiting`) 것, 폴더의 등록이 해제되어 서버가 옮길 수 없는(`released`) 것, 이전 버전이 폴더 번호를 기록하지 않아 넣었던 폴더인지 가려낼 수 없는(`unconfirmed`) 것, 합격이지만 공개가 끝났는지 알 수 없는(`unclear`) 것, 서버를 시작할 때 폴더를 확인하다가 합격 기록 없이 `합격` 폴더에서 찾은(`found`) 것, 합격 사진의 사본이 다른 폴더에 있는(`elsewhere`) 것, 등록한 폴더 대신 연결된 폴더의 `합격` 폴더에 이름은 같고 내용이 다른 파일이 있는(`foreign`) 것, 합격이 아닌 사진의 사본 이름으로 `합격` 폴더에 있던 파일의 내용이 판정한 사진과 다른(`replaced`) 것, 기록에 없는 사본이 `합격` 폴더에 있는(`unlisted`) 것, 아직 비교하지 못한(`notCompared`) 것이 있을 때만 반환합니다. `notCompared`는 `{since,folders:[{folder,reason}],inspections}`입니다. `reason`은 응답 없음(`no_answer`), 관리자의 확인 전(`unconfirmed`), 확인 파일 없음(`missing`), 다른 폴더(`other`)이고 `inspections`는 사본의 기록을 읽지 못한 검사 수입니다. 읽거나 비교하지 못한 것은 1분마다 다시 묻고 끝날 때까지 여기에 남습니다.

- `inPassFolder`는 합격이 취소된 사진의 사본 중 아직 합격 폴더에 남아 있을 수 있는 건수입니다. 직접 꺼내야 하는 사본(`released`, `unconfirmed`, `place`가 합격인 `found`)과 서버가 다시 옮길 사본(`waiting` 중 `inPassFolder`가 참인 행)을 셉니다. 이탈을 확인했으면 이동 결과를 기록하는 중이라도 세지 않습니다. 위치가 불확실하면 `place`는 null입니다.
- `warnsPhoto`는 사진과 검사에 사본 경고를 남기는 행 수입니다. 위 사본에 합격 폴더에 있었을 수 있으나 찾지 못한 사본(`missing`)을 더합니다. 담당자가 조치를 기록한 사본은 두 수에서 빠집니다. 두 필드는 목록 전체에서는 건수이고 각 행에서는 그 수에 들어가는지 나타내는 불리언입니다. 사진과 연결되지 않은 `unlisted`와 `noted`는 두 필드 모두 거짓입니다.
- `missing`은 담당자가 확인 내용을 기록하지 않은 미발견 건수이고 `acknowledged`는 기록한 건수입니다. `items`는 한 쪽에 최대 20건입니다. 먼저 `inPassFolder`가 참인 행 중 직접 꺼내야 하는 사본, 그다음 서버가 옮길 사본, 그다음 나머지 `warnsPhoto`가 참인 행, 마지막으로 경고가 없는 행을 보여 줍니다. 각 묶음 안에서는 확인할 행과 발견 기록, 재검·불합격으로 옮길 대기 행, 합격으로 옮기거나 목적지가 없는 대기 행 순입니다. 같은 순위에서는 최근 것이 먼저입니다. 더 있으면 `next`가 다음 쪽의 `offset`이며, `GET /projects/{p}/operations-status/pass-copies?offset=N`이 같은 형식으로 다음 쪽을 반환합니다. `waiting` 항목의 `place`는 사본이 지금 있는 폴더(모르면 null), `target`은 옮길 폴더입니다. `합격` 폴더로 옮기지 못하면 `cause`가 까닭입니다. `name_taken`은 이름이 같고 내용이 다른 파일이 있음, `other_file`은 파일이 판정한 사진과 다름, `not_comparable`은 사진의 내용이 기록에 없음입니다. `unlisted` 항목은 `run`이 빈 문자열이고 `photoId`가 0이며 `file`이 복사 폴더 아래의 위치입니다. `found`와 `elsewhere`, `foreign`, `replaced`, `unlisted` 항목은 `finding`에 번호가 있고 `file`이 `파일이 있는 폴더/파일 이름`(판정별 복사로 만든 파일은 앞에 복사한 폴더)입니다. `found`의 `place`는 옮긴 폴더, `at`은 옮긴 시각이며, `place`가 `합격`이면 아직 옮기지 못했고 null이면 옮기기 전에 없어졌습니다. `elsewhere`의 `place`는 사본이 있는 폴더, `target`은 `합격`이며, 사람이 다시 합격으로 확정할 때까지 서버가 옮기지 않습니다. `replaced`의 `place`는 서버가 그 파일을 옮긴 폴더이고 `other`는 `합격` 폴더에서의 이름입니다. 서버는 이 파일을 지우지 않고 `합격` 폴더로 되돌리지 않으며, 판정한 사진의 사본은 찾지 못한 것으로 기록합니다. 다른 항목의 `other`는 이름이 같고 내용이 달라 함께 남긴 다른 파일의 이름입니다. `publication`은 한 사진의 여러 사본 가운데 하나를 가리킵니다. 실시간 검사의 사본은 빈 문자열이고 판정별 복사로 만든 파일은 복사한 폴더의 이름입니다. `file`은 합격 폴더에 있는 사본의 파일 이름이고, 판정별 복사로 만든 파일은 복사할 때마다 합격 폴더가 따로 있으므로 `복사한 폴더/합격/파일 이름`입니다. `path`는 사람이 확인할 폴더의 서버 경로입니다. `path`는 프로젝트 담당자와 서버 관리자에게만 반환하고 그 밖에는 null입니다. `released`가 된 사본은 같은 폴더를 다시 등록하면 서버가 옮깁니다. 사본은 넣었던 폴더에서만 찾습니다. 복사 폴더와 그 안의 합격 폴더를 번호로 대조합니다. 어느 하나라도 그 자리에 다른 폴더가 연결되어 있으면 `waiting`으로 남고 항목의 `folderChanged`가 true이며, 그런 장수는 `passCopyIssues.folderChanged`입니다. 이때도 `pass_copy_missing` 알림을 `folderChanged:true`와 함께 한 번 보냅니다. `unconfirmed`가 된 사본의 알림에는 `folderUnconfirmed:true`도 있습니다. `unclear`는 거둔 합격이 아니므로 알림을 보내지 않습니다. `settingsUnreadSince`는 프로젝트 설정을 읽지 못하기 시작한 시각이며, 서버를 시작할 때 읽지 못했거나 1분 간격으로 두 번 이어서 읽지 못했을 때부터 다시 읽을 때까지 있습니다. 그동안 합격의 사본은 모두 `재검` 폴더에 있고(이유 `pass_unconfirmed`), 어떤 파일도 `합격` 폴더에 넣지 않으며, 사람의 불합격은 바로 옮깁니다. 앞서 합격으로 통보한 기록도 `재검`으로 정정해 통보합니다. 설정을 다시 읽으면 합격인 사본이 돌아가고 합격을 다시 통보합니다. `stopped`는 서버가 시작하지 못했거나(`project_not_started`) 설정을 읽을 수 없는(`project_settings_unreadable`) 프로젝트의 `{projectId,name,since,reason,message,inspections}`이며, 그동안 이 응답의 다른 값은 `passCopyIssues` 말고는 비어 있고 프로젝트의 다른 경로는 같은 문장과 코드로 503을 반환합니다. 다른 프로젝트는 그대로 시작하고 응답합니다. 검사 파일 하나를 읽을 수 없으면 `reason`이 `inspections_unreadable`이고 `inspections`에 검사 번호가 있으며 나머지 값과 경로는 그대로입니다. 서버는 5초마다 다시 읽어 보고, 읽을 수 있으면 다시 시작하지 않아도 이어서 실행합니다. 실행 중에 `project.json`이나 판정 기록 파일을 읽을 수 없게 되거나 대조가 두 번 이어서 실패한 프로젝트도 `project_not_started`입니다. 판정 기록 파일을 읽을 수 없는 동안에는 `message`가 통보받은 곳에 정정을 보낼 수 없다는 문장으로 바뀌고 `since`가 그때부터의 시각이며, `passCopyIssues`에는 검사에 남은 영수증으로 찾았으나 옮기지 못한 파일이 들어갑니다. 검사 파일이 있는데 열리지 않으면(권한, 같은 이름의 폴더, 입출력 오류) 한 번 더 열어 본 뒤 `inspections_unreadable`로 세고, 잠겨 있거나 디스크가 가득 찬 동안에는 세지 않고 기다립니다. 읽을 수 없는 파일 때문에 답할 수 없는 요청은 503 `record_file_unreadable`을 반환합니다. `POST /projects/{p}/operations-status/pass-copies/acknowledge`는 본문 `{items:[{run,photoId,publication?,finding?}],note,removed?}`(항목 1~100건, `note` 1~500자, 공백만 있으면 422 `note_required`)로 `waiting`이 아닌 사본에 확인 내용을 기록하고 `{acknowledged,at}`을 반환합니다. `publication`을 생략하면 그 사진의 기록하지 않은 사본이 하나일 때만 기록하고, 둘 이상이면 409 `pass_copy_changed`입니다. 프로젝트 담당자와 서버 관리자만 호출할 수 있고 그 밖의 역할은 403 `forbidden`입니다. `finding`이 있는 항목은 그 번호를 함께 보내야 합니다. `released`와 `unconfirmed` 사본, `place`가 `합격`인 `found` 사본은 합격 폴더에서 꺼냈다는 `removed:true`가 있어야 하며 없으면 422 `copy_removal_required`입니다. 이때 접근 이력의 항목에 `removedCopies[{run,photoId,file,folder,path}]`도 남습니다. 항목 가운데 하나라도 `waiting`이거나 이미 기록했으면 아무것도 기록하지 않고 409 `pass_copy_changed`를 반환합니다. 기록한 사람, 시각, 내용은 사본의 기록과 프로젝트 접근 이력의 `pass_copy_acknowledged` 항목에 남습니다. `upgradedPassCopies`는 업데이트 단계가 저장된 합격을 재검으로 되돌리면서 처리한 이전 버전의 사본 수(`moved`, `missing`, `waiting`)와 마지막 시각 `at`이며, 그런 사본이 없으면 null입니다. 사본을 옮기는 일은 요청과 프로젝트 잠금 밖에서 하고 이동 하나에 20초의 제한을 둡니다. 넘기면 `waiting`으로 남기고 1분마다 다시 시도합니다.

같은 응답의 `pendingInheritedReturns`는 근거가 바뀌어 재검으로 되돌려야 하지만 해당 검사가 사용 중이라 아직 그 검사 파일에 반영하지 못한 이어받은 판정의 수입니다(없으면 null). 결정 기록과 집계에는 판정을 저장한 거래에서 이미 재검으로 반영되어 있습니다. 판정 요청은 이어받은 사진을 모두 한 거래에서 재검으로 표시한 뒤 바로 응답하고, 검사 파일의 수정은 서버가 뒤이어 합니다. 반영을 마치기 전에 그 검사를 읽거나 쓰는 요청은 503 `decision_change_pending`을 받으며, 그 검사 상태(`GET /inspections/{id}`)의 `counts`는 아직 고치지 못한 사진을 `REVIEW`로 셉니다. `withdrawnLinePasses`는 사람의 판정을 이어받아 합격으로 답했다가 그 판정이 바뀌어 재검으로 바꾼 라인 판정 가운데 아직 확정되지 않은 것입니다. 사람이 판정했더라도 두 번째 확인을 기다리거나 의견이 갈려 재검으로 남은 기록은 같은 항목으로 계속 나오며, 합격이나 불합격으로 확정되면 빠집니다. 사진이 그 부품의 것인지 증명되지 않아(`capture_unproven`) 사람이 합격으로 판정해도 재검으로 남는 기록도 더 물을 판정이 없으므로 마지막 판정과 함께 빠집니다(`count`, 최근 20건의 `items[{decisionId,name,partId,reason,at,reviewable}]`, 없으면 null). 그 결정 기록에는 `sourceDecisionChanged{reason,at,carriedDecision}`가 들어가고 `verdict`는 `재검`, `reasons`는 `[reason]`입니다. `reason`은 `source_decision_changed`, `conflicting_decisions`, `unverified_source`(이전 버전의 기록에서 원래 사진을 하나로 정하지 못함), `drift_recheck`(변화 감지가 자동 합격을 보류하기 전의 합격을 담당자가 다시 확인하도록 보냄) 가운데 하나입니다. `upgradedLinePasses{tracked,withdrawn,unverified,at}`는 업데이트 때 이전 버전의 이어받은 라인 합격을 대조한 결과입니다(대상이 없었으면 null). `singlePersonLinePasses{count,at,items[{decisionId,name,partId,reviewer,at}]}`는 라인 사진에 두 사람 확인을 적용하기 전에 대상 비율에 들었는데도 한 사람의 판정으로 합격이 된 라인 기록을 업데이트 뒤 첫 시작에서 한 번 찾은 결과입니다(최근 20건, 없으면 null). 이 기록들은 바꾸지 않습니다. 자동 합격으로 답한 라인 결정도 같은 요청 키의 재전송에서 사람의 판정과 어긋난 것이 드러나면 같은 방식으로 `재검`이 됩니다. 운영 알림 유형 `line_pass_withdrawn`(본문 `type,time,project,decisionId,name,partId,reason,message`, 업데이트 때 확인하지 못한 기록은 `decisionId` 없이 `count`가 든 한 건)을 웹훅과 메일로 한 번 보내며, 실패하면 다른 운영 알림과 같은 방식으로 다시 보냅니다. 판정을 저장하려는데 검사 기록이나 결정 기록의 잠금을 얻지 못하면 500이 아니라 503 `decision_store_busy`로 거절하고 아무것도 저장하지 않습니다.

이견 정리(`POST /inspections/{jid}/photos/{pid}/settlement`, `PUT /line-decisions/{decision_id}/settlement`)의 양품은 정리한 담당자의 양품 의견이다. 불량 의견이 남아 있으면 응답은 저장된 상태 그대로 재검이며 이유는 `settlement_open`이다(사진은 `returnedFor`, 라인 기록은 `reasons`). 이때 사진의 `disputedDecision`과 `disputedOpinion`은 `NG`와 `OK`다. 불합격 정리는 전과 같다. 첫 답이 `불합격`인 라인 기록은 어떤 행위 뒤에도 `verdict`가 `불합격`이고 `humanVerdict`는 `OK`가 되지 않는다. 행위자를 알 수 없는 항목은 누구의 의견도 거두지 못한다. 이어받은 불합격은 원래 판정한 사람의 불량 의견이며, 그 사람이 이 검사나 원래 검사에서 거두면 끝난다. 규칙 전체는 `backend/api/v2/verdicts.py`의 1~13번에 있다.

이견을 정리할 수 있는 조건은 양품과 불량 의견이 함께 서 있거나 미해결 이견이 있는 것이며, 두 의견의 순서와 관계없다. 정리한 뒤에도 의견과 이견은 남는다. 검사 사진과 이견 목록은 관리자와 담당자에게 `settlement`를 준다. 형식은 `{canSettle,toSettle,last:{decision,reason,by,at,disputedSince}|null}`이다. `canSettle`은 저장할 수 있는지, `toSettle`은 아직 정리하지 않은 의견이나 이견이 있어 화면이 물어야 하는지, `last.disputedSince`는 마지막 정리 뒤에 다른 의견이 나왔는지다. 다른 사람의 답을 아직 볼 수 없는 사람에게는 `null`이다. 두 번째 사람의 동의에는 `afterRevision`(그때 사진의 마지막 판정 번호)과 `afterRegion`(마지막 영역 답 번호)을 저장하며, 이력에서의 자리는 시각이 아니라 이 값으로 정한다.

서버를 시작할 때 프로젝트마다 이전 검사 기록이 결정 원장과 맞는지 확인하고, 맞지 않는 검사는 다시 읽습니다(업그레이드나 복구 뒤의 첫 시작에는 모든 검사를 다시 읽습니다). 프로젝트 하나의 확인이 3초 안에 끝나면 서비스는 그 뒤에 요청을 받습니다. 더 걸리면 서비스는 기다리지 않고 시작하고, 그 프로젝트의 모든 요청은 확인이 끝날 때까지 503 `upgrade_check_running`을 받습니다(`details{done,total}`은 다시 읽은 검사 수와 전체 수). 라인 판정 요청과 도우미의 판정 승인도 같습니다. 오늘 요약(`includeOtherProjects=true`)은 그런 다른 프로젝트를 `unavailable`에 `upgrade_check_running`으로 싣습니다. 확인 중에도 답하는 요청은 `GET /projects/{p}/start-check` 하나이며 `{running, done, total}`을 반환합니다(확인 중이 아니면 `running: false`, 나머지는 null). 그 프로젝트의 실시간 검사와 멈췄던 검사는 확인이 끝난 뒤에 이어집니다. 웹 화면은 503을 받으면 머리글에 진행 정도를 보이고 2초마다 이 경로를 읽어, 끝나면 모든 조회를 다시 읽습니다. 이 확인이 중단되거나 실패하면 그 프로젝트의 다음 요청이 확인을 다시 하고, 끝내지 못하면 503 `upgrade_check_failed`를 받습니다.

시작할 때의 확인이 중단되었거나 실패했거나, 검사 기록이 색인과 어긋난 것을 나중에 발견하면 그 프로젝트의 다음 요청이 확인을 다시 시작합니다. 확인은 프로젝트마다 별도 스레드 하나에서만 실행하므로 다른 프로젝트와 라인의 요청은 그동안에도 답을 받습니다. 요청은 확인을 시작한 때부터 최대 3초 기다리고, 그때까지 끝나지 않으면 503 `upgrade_check_running`을 받습니다. 확인이 실패하면 503 `upgrade_check_failed`를 받으며, 5초 동안은 요청이 와도 다시 확인하지 않습니다.

`GET /projects/{p}/operations-status`의 `activeRejectStop`은 현재 운영 모델의 불합격 표본 판정으로 자동 불합격이 중지된 경우에만 반환합니다. 나머지는 null입니다. `modelId`와 `suspendedAt`이 `GET /projects/{p}/reject-safety`의 중지 항목과 정확히 일치하는지 확인합니다. 전자의 `samples`와 `overturned`는 중지 당시 표본 수와 그중 양품 수이고 후자의 두 값은 마지막 기준 맞춤 이후 현재까지의 집계입니다. 중지 시각이 없거나 당시 수량이 불명확하면 해당 값은 null입니다.

`GET /server/admin-summary`의 `alerts.suspendedRejectProjects`는 이 중지가 유지되는 프로젝트 수입니다. 메일과 웹훅 전송 결과와 관계없이 집계합니다. 중지가 아닌 기준 맞춤 설정으로 자동 불합격을 멈춘 경우와 운영 모델이 아닌 모델의 중지는 제외합니다.

### UX 감사 6차와 7차 후속

| 감사 항목 | 서버 계약 |
|---|---|
| 6차 1–25 | 어조, 오류 코드, 역할별 사진 수, 사진 URL과 판정 시간, 모델 목록 및 비교 분모, 정책과 판정 이력, 섬네일, 사전 점검, 후보 표시와 시간 어림, 카탈로그 이름·기본값은 기존 계약대로 제공한다. 도우미 사건 및 키 삭제와 마스크 PNG 업로드·역할별 페이지는 서버에서 사용할 수 있다. 이어쓰기와 모델 삭제·검사 감시는 아래 신규 계약에도 포함된다. |
| 6차 대조 1–4 | 패치 결과의 후보·히트맵, 검사 목록의 경량 행, 후보 전용 모델을 건너뛰는 `latestModelId`를 유지한다. 패치 새 사진의 색칠된 JPEG는 분할 마스크 PNG와 형식이 다르다. |
| 6차 대조 5–8 | 기존 호출을 위해 정책 `If-Match`는 선택이다. 브라우저는 ETag를 보내는 것이 맞다. 일반 모델과 후보의 측정값은 기록에 있는 값만 반환한다. 검사 판정 리비전과 LabelMe 변환 한도는 기존 계약으로 유지한다. |
| 7-1 사전 박스 | 보정·작업·검수 응답을 선언했다. 사전 박스 검수에서는 서버와 브라우저 모두 모든 제안을 채택하거나 제외한 뒤 별도 확인을 받는다. |
| 7-2 이름표 교환 | 같은 업로드의 미리보기와 적용, 프로젝트·옵션·요청자 범위, 만료, 취소, ZIP을 위 경로에 제공한다. 미리보기에서 다중 분류 라벨에 대한 안내와 적용 시 거절을 유지한다. |
| 7-3 수명주기·보고서 | 삭제·보관·디스크·보고서 스키마와 검사 목록 보관 필터를 제공한다. 삭제한 모델은 모델 선택 목록에서 빠지고 저장한 결과 요약은 모델 ID로 조회한다. 프로젝트별 사용량은 프로젝트 경로에서 읽는다. 전 프로젝트 상세의 일괄 디스크 순회는 추가하지 않았다. 서버 합계와 사용자가 열어 본 프로젝트의 크기를 별도로 계산하면 한 요청의 작업량을 줄일 수 있다. |
| 7-4 감시·키·통보 | 감시 상태, 결정 조회·CSV·JSONL, 관리자 키 목록, 통보 상태·시도를 선언했다. 통보 시험은 실제 결정 기록을 생성하지 않는다. |
| 7-5 문자 읽기 | GetiTune은 기존 `engine_unavailable`, 문자 읽기는 `ocr_engine_unavailable`, PatchCore 계열은 `anomaly_engine_unavailable`, 실험용 패치는 `patch_engine_unavailable`을 반환한다. OCR 리더·제안·전사·추가 학습 응답과 모델 목록의 `automatic,parent,recognizer`를 선언했다. 리더 생성 전 편집은 아래 사용자별 서버 초안 API를 사용할 수 있다. |
| 7-6 GPU와 이어받은 판정 | 관리자 `GET /api/v2/server/queue`는 설치의 스케줄러 원장에 있는 v2 작업의 `id,projectId,projectName,kind,state,gpuIndex,waitReason,position`을 반환한다. 대기 순서는 우선순위와 현재 점유에 따른 스케줄러의 조회 시점 순서다. 응답의 `orderRevision`은 작업 상태가 바뀌면 달라진다. 여러 쪽의 값이 다르면 합치지 말고 첫 쪽부터 다시 읽는다. 배정 전 GPU와 대기 외 순번은 null이다. GPU의 기존 `heldBy`와 함께 `heldByProjects`는 작업 ID를 프로젝트 ID에 연결한다. 기계 판정과 이어받은 운영자 판정의 계약을 유지한다. |

샘플 프로젝트 묶음과 프로젝트 전체 마스크 PNG 일괄 ZIP은 추가하지 않았다. 샘플 제공 범위는 제품 결정이 필요하고 전체 마스크는 기존 COCO RLE로 픽셀을 보존하여 교환할 수 있다.

RF-DETR 회전 검출기의 실행 환경이 없으면 `rfdetr_engine_unavailable`을 반환한다. 합성 미리보기의 JSON 응답과 PNG 제공 경로도 생성 타입에 포함한다. 이 검출기의 `designationBlocker`는 자체 사전 학습 파일의 해시와 승인 기록으로 정한다. 검출·분할 학습과 후보 시험의 409 `confirmation_required`는 `details.designationBlocker`에 같은 알림을 싣는다.

### 개발 서버 측정

단일 GPU(24 GB급) 서버에서 생성한 1024×768 JPEG 12장을 모델별로 검사했다. 감시 처리량에는 폴더 기록·안정화(0.1초)·판정 저장이 포함된다. 지연 시간은 서버 내부 HTTPS 테스트 클라이언트의 키 인증 요청부터 응답까지이며 첫 호출을 제외한 11회에서 계산했다. 실제 카메라나 공장 네트워크의 지연은 별도 측정이 필요하다.

| 모델 | 감시 사진/초 | 단일 사진 p50 (ms) | p95 (ms) |
|---|---:|---:|---:|
| 분류 | 7.68 | 48.7 | 59.8 |
| 검출 | 6.27 | 51.6 | 68.3 |
| 분할 | 3.08 | 109.5 | 142.8 |
| PatchCore | 2.61 | 233.7 | 285.5 |
| 패치 분류 | 4.96 | 115.6 | 120.6 |

측정 스크립트는 `python -m scripts.benchmark_line_inspection <프로젝트별 ONNX 파일들> --work <새 임시 디렉터리>`이다. 개발 서버의 기본 백엔드에는 CPU 실행 제공자만 있어 측정할 때 CUDA 실행 제공자와 CUDA 12 라이브러리를 로드했다. 물리 GPU 1만 노출하고 MODU_PATCH_ORT_DEVICE=cuda:0으로 설정했다. 검사 사진은 생성 데이터이며 모델 정확도를 측정하지 않았다.

### UX 감사 8차·9차 후속

| 항목 | 서버 계약과 화면 적용 |
|---|---|
| 검사·복원·문자 읽기 모델 구분 | `GET /models`는 프로젝트의 과제에 해당하는 모델만 반환한다. 분류·검출·분할·이상 영역은 `inspection`, 사진 복원은 `restoration`, 문자 읽기는 `ocr`다. 각 행에 `kind`가 있다. 검사 프로젝트 안의 사진 쌍 복원 모델은 `GET /models?kind=restoration`으로 가져온다. 이 보조 목록의 `activeModelId`는 null이다. 프로젝트의 `latestJob`·`latestModelId`·`activeModelId`는 과제에 맞는 기록만 가리킨다. 이미 받은 복원 작업 ID는 기존 `GET /jobs/{id}`로 계속 조회할 수 있고 `modelKind: "restoration"`을 반환한다. |
| 모델 ID 검증 | 검사 판정·감시·라인 API·사전 박스·이어 학습·비교·검사 모델 보고서·패키지에서 종류가 맞지 않으면 422 `unsupported_model`이다. 문자 읽기 모델은 문자 읽기 프로젝트의 읽기·전사·비교·패키지·일괄 읽기에 쓴다. 같은 프로젝트 복원 모델은 `enhancement/preview`와 검사 전처리 레시피에 선택할 수 있다. 결과 조회·이름 변경·삭제는 복원 모델을 포함한 관리 경로다. 사진 복원 프로젝트의 판정·패키지는 복원 용도로 제공한다. 라인 API에서 등록되지 않은 모델 ID는 기존대로 `not_found` 사유의 재검을 기록한다. |
| 검사 영향 확인의 사진 | 감사 응답의 `validation.changes`와 `test.changes`에 바뀐 사진마다 `photoId, before, after, defective`가 온다. 기존 집계를 그대로 쓴다. 새로 놓친 불량은 `defective && before !== "OK" && after === "OK"`, 해소된 미검은 그 역이다. 사진의 원본은 기존 `/photos/{photoId}/original` 경로에서 연다. |
| 검사 영향 확인의 실행 | 동기 `POST /models/{id}/enhancement/audit`를 유지한다. 감사는 한 레시피와 동일한 동결 사진 집합을 끝까지 대조한다. 백그라운드 작업으로 옮기려면 요청 종료 후에도 모델 및 검증 사진을 보호하고 취소·재시작 때 결과를 어떻게 보존할지 정의해야 한다. 화면에는 응답을 기다리는 상태를 보이고 중복 제출을 막는다. 화면을 닫아도 서버 처리가 취소됐다고 표시하지 않는다. |
| 사진 쌍 학습 진행 | `GET /jobs/{id}`의 `epoch`는 작업자가 마친 회차 수, `epochs`는 예정 회차 수다. 회차가 모두 끝나면 `finishing`에서 모델 저장과 평가를 마친다. `createdAt, startedAt, finishedAt, elapsedSeconds`는 서버 기록이다. 이전 작업에서 기록되지 않은 회차와 시각은 null일 수 있다. |
| 사진 쌍 학습 접수·초안 | `POST /enhancement/training`과 `POST /training`의 `restoration`은 같은 작업을 접수한다. 화면은 첫 경로와 선택적인 `POST /training/preflight`를 쓴다. 사전 점검은 장면·입력을 검증하고 `device: "cpu", status: "cpu", memory: null, epochs`를 준다. 사진 쌍의 미접수 초안은 브라우저에서 보관한다. OCR 영역은 아래 사용자별 서버 초안 API로 저장할 수 있다. |
| 요청·확정 레시피와 복원 결과 타입 | 요청에는 `EnhancementRecipe`의 방법별 입력만 보낸다. 설정·미리보기·감사·판정·모델 기록의 결과는 `ResolvedEnhancementRecipe`이며 `version`, 실제 배율과 해당하는 그래프·가중치 정보가 포함된다. 확정 응답을 다시 쓰려면 방법별 입력을 골라 새 요청을 만든다. `restorationMetrics`는 검증·시험의 `before/after` 지표, `restorationPhotos`는 각 사진의 지표와 `highPhotoId, lowPhotoId, highName, lowName`이다. 이전 학습에서 저장하지 않은 이름은 사진 ID로 조회한다. |
| 화질 개선 카탈로그 | `exclusiveMinimums`에 잡음 제거와 선명화의 `strength`가 들어 있으므로 범위의 0을 제외한다. 평탄장 교정 `parameterLengths.referenceGrid`는 9이며 각 칸의 범위는 1~255다. 측정값이 필요해 기본 격자는 제공하지 않는다. 사진 쌍 복원의 `parameterScope: "training"`은 범위와 기본값이 레시피가 아닌 학습 설정이라는 뜻이다. |
| 회전 박스 | 새 평가의 `mistakes[].missed[]`에는 회전 좌표를 기록한 정답의 `rotated`를 포함한다. 이미 저장된 평가에 없는 각도는 외접 상자로 그린다. 모델 결과 및 비교 행의 `orientedMetrics`를 생성 타입에서 읽는다. `alignment`는 수평 축 정렬이고 `upright`는 방향 사용 프로젝트에만 나올 수 있다. `direction_unverified`에서는 정방향 자동 보정을 제공하지 않는다. |
| 합성 기록과 원본 경계 | `GET /models`와 `GET /models/{id}/results`의 `synthesisCounts`는 저장한 생성 학습 집계다. 결과의 `synthesis`를 선언하고 카탈로그 JSON Schema의 항목에 크기·명암·흐림·방향·관심 영역 수치 범위를 명시한다. 두 끝의 순서와 관심 영역 면적은 서버가 검증한다. 합성은 별도 미리보기 또는 학습 작업 자료로만 관리한다. 사진·이름표 집계, 실제 분할, 평가와 원본 내보내기의 입력은 등록된 실사진이다. 일반 및 이름표 가져오기, 재색인, 일괄 검사·감시, 라인 API는 PNG의 합성·보정 출처 표식을 확인한다. 라인 API는 대기열이 꽉 찬 경우에도 해당 파일의 결정 기록을 남기기 전에 거절한다. 일반 가져오기는 해당 파일을 건너뛰고, 이름표 가져오기와 한 번 실행하는 검사 묶음은 422, 감시에서는 파일을 기록·복사하지 않는다. 외부 재인코딩으로 표식이 지워진 파일은 서버가 출처를 보장할 수 없다. |
| 스키마 선언 | 검사 상태와 목록에 `createdAt, folder, uploadedCount, classes`를 선언한다. 이전 검사에서 모르는 값은 null 또는 빈 클래스 목록이다. 디스크의 `photos, models, runs, caches`는 필수다. 프로젝트 과제·작업 종류·작업 상태 및 서버 대기열의 활성 상태는 생성 타입에서 읽는다. 대기열의 `kind`는 v2 외의 작업도 남아 있는 설치 원장에서 읽는 문자열이므로 화면은 모르는 값을 그대로 표시한다. 기존 키를 다시 회수하면 계속 성공한다. |
| 기본 분할 GPU 예약 | 마스크의 결함 폭에 따라 SegNeXt-T는 256 또는 512 입력을 고른다. 이전 대기열은 미지정 입력을 1024로 가정하여 배치 4에서 약 48.9 GiB를 예약하려 했다. 기본 접수와 사전 점검은 실제 레시피의 상한 512를 사용하여 약 13.7 GiB를 추정한다. 자동 해상도 선택은 유지된다. |

기본 분할 실서버 확인에서는 24 GB급 GPU 한 장에 생성 이미지 20장을 가져온 뒤 옵션 없이 기본 학습을 접수했다. 사전 점검은 `fits`였고 SegNeXt-T가 512×512·배치 4에서 8회차를 마쳤다(작업 경과 18.8초). 결과 API 조회까지 확인했다. 이 시험은 학습 접수와 완료를 확인한다.

### 프로젝트 접근과 검토 대기열

`/api/session/users`에서 관리자는 ASCII `username`과 선택적인 문자열 `display_name`으로 계정을 만들 수 있습니다. 기존 계정과 표시 이름을 생략한 새 계정은 로그인 아이디를 표시 이름으로 사용합니다. `PATCH /api/session/users/{id}`는 `display_name`과 `disabled` 중 하나 이상을 받습니다. 표시 이름은 앞뒤 공백을 제외한 1~80자로 제어 문자를 허용하지 않습니다. `GET /api/session/people`은 로그인한 화면이 이력의 로그인 아이디를 표시 이름에 연결할 수 있도록 이름표를 반환합니다. 계정 오류는 `{code,message,details}`를 반환합니다. 예를 들면 `invalid_username`, `username_taken`, `invalid_display_name`, `unknown_user`, `last_administrator`가 있습니다.

프로젝트의 기본 접근 설정은 팀 전체(`team`)이며 기존 멤버 권한을 유지한다. 지정한 사람만(`assigned`)에서는 명시적 역할이 있거나 등록된 생성자만 프로젝트를 본다. 생성자는 프로젝트 소유자가 되어 담당자 권한과 운영 모델 지정 권한을 얻는다. 서버 관리자는 `PUT /projects/{p}/access/owner`로 소유권을 이전할 수 있다. 새 프로젝트의 팀 전체 기본 역할은 보기 전용이다. 서버 관리자는 모든 프로젝트에 접근한다. 담당자(`manager`)는 프로젝트 삭제와 역할 부여를 포함한 프로젝트 관리를 맡는다. 키 발급·회수, 통보 설정·시험, 보존 정책 변경은 서버 관리자 권한이다. 라벨러(`labeller`)는 사진·라벨과 제안을 편집하고 검사자(`inspector`)는 검사 판정을 검토한다. 보기 전용(`viewer`)은 조회한다.

다음 경로는 모두 `/api/v2/projects/{project_id}` 기준이다.

- `GET /access?preview=assigned`는 현재 mode, users, 변경 시 권한을 잃는 사용자 ID losingAccess, history를 반환한다. `PUT /access`에는 mode와 미리 본 losingAccess를 보내며 대상이 달라지면 409다. `PUT /access/assignment`에는 userId와 role을 보낸다. null은 명시적 역할을 해제한다. 프로젝트 소유자에게 역할을 보내면 409 `owner_role`이다. 이전 버전이 소유자에게 남긴 역할은 서버 관리자만 해제할 수 있다(그 밖의 사람은 403). `POST /api/session/users`의 `projectRoles`도 새 아이디가 소유자로 기록된 프로젝트에는 409 `owner_role`이며 계정을 만들지 않는다.
- `GET /review`는 현재 사용자 역할에 맞는 items와 종류별 counts를 돌려준다. `POST /review/actions`에 item과 action(claim, release)을 보내 맡거나 반납한다. 다른 사람이 맡았으면 409다. `POST /review/flag`에 photoId와 reason을 보내 담당자에게 검토를 요청한다. 담당자는 맡은 항목에 resolve와 note를 보낸다.
- 검사 사진에 대한 두 사람 확인에는 현재 확정한 사람 판정의 최신 리비전만 포함한다. 되돌리기 전 항목에는 동의하거나 다른 의견을 남길 수 없다. `GET /review`의 `sorting: true`인 두 사람 확인에서 `decision`은 종류명이며 `OK`와 `NG`도 합격·불합격을 뜻하지 않는다.
- `PUT /review/settings`의 secondCheckPercent(0–100, 기본 0)는 사진·검사 결정에 대한 2인 확인 표본 비율이다. 원결정자는 자신의 표본을 맡을 수 없다. 두 번째 검토자는 맡은 뒤 agree 또는 disagree와 note를 보내며 담당자는 `GET /review/disagreements`에서 결과를 본다. 이 목록은 의견이 갈린 시각 순이고 사진 한 장은 한 번만 나오며, 담당자가 이견을 정리하거나 검사를 삭제하면 빠진다. secondCheckBlind(기본 true, 보내지 않으면 그대로)가 켜져 있으면 합격·불합격 검사 사진의 두 번째 확인 항목은 `decision` 없이 `blind:true`로 오며, 검토자는 `action:"decide"`와 `verdict`("OK"/"NG")를 보낸다. 서버는 앞선 판정과 같으면 agree, 다르면 disagree로 기록한다. 이때 agree·disagree는 409 `blind_second_check`다. 두 번째 확인에도 `visibleMs`를 보낼 수 있다. 합격이 되는 판정은 서버가 그 계정에 사진을 보낸 지 0.4초가 지나지 않았으면 422 `photo_not_shown`, 보낸 `visibleMs`가 400 미만이면 422 `pass_too_fast`이며, 부품 직접 확인으로 대신할 수 없다. 설정을 바꾸면 접근 이력에 `second_check_blind`로 남는다. 모든 사람과 모든 출구는 저장된 현재 판정과 같은 수를 받는다. 사람의 불합격은 바로 `불합격`이고, 두 번째 사람을 기다리는 합격은 `재검`이다. 기다리는 사진이 있다는 이유로 거절하는 집계나 파일은 없다. `secondCheckBlind`가 true이면 그 기록에 두 번째 의견을 낼 수 있는 사람에게 첫 확인자가 한 말만 보내지 않는다. 이름, 의견, 시각, 메모, 이력 항목, `recordedVerdict`, 첫 의견이 기다린다는 표시(`secondCheck`)가 해당한다. 받지 않는 사람은 두 부류이며 `access.blind_reader` 한 곳에서 정한다. 첫째, 담당자·관리자가 아니면서 검사 사진을 판정하는 계정(팀 구성원과 검사자)이다. 이 계정에는 기다리는 사진이 일반 재검이고, 기다리는 수(`unconfirmedPassCount`, `secondChecks`, `secondChecksPending`)와 `awaitingSecond` 목록(403)을 주지 않는다. 기다리는 합격은 `GET /review`에 `kind=inspection`으로 나온다. 기다리는 불합격은 이미 불합격이며, `confirmsReject:true`인 `kind=second` 항목으로 나온다. 사진과 결정 기록의 `decision`은 `NG`이지만 판정한 사람, 시각, 메모, 이력은 보내지 않는다. 둘째, 두 번째 확인을 맡고 있는 담당자·관리자이다. 맡기 전과 마친 뒤, 해제한 뒤에는 모두 받는다. 보기 전용과 라벨러에게는 모두 보낸다. 첫 확인자는 자기 의견과 표시를 그대로 받는다. `blind:true` 항목과 `decide`는 담당자와 관리자, 그리고 불합격을 확인하는 검사자가 쓴다. 검사자는 기다리는 합격을 처음 판정하는 사진과 같은 요청(`POST …/photos/{pid}/decision`, 라인은 `PUT …/confirmation`)으로 판정한다. 서버가 두 번째 의견으로 기록해 같은 판정이면 동의, 다르면 다른 의견으로 처리하고, 응답은 저장한 뒤의 기록이다. 이 계정이 기다리는 합격을 되돌리려고 하면(`DELETE …/decision`) 판정하지 않은 사진과 같이 409 `no_decision`이고 아무것도 바꾸지 않는다. 기다리는 불합격의 되돌리기는 다른 의견으로 저장하고 사진은 재검이 된다. 받지 않는 두 부류에게는 그런 기록이 남아 있는 동안 보고서를 만들거나 내려주지 않는다(403 `blind_second_check`). 읽을 수 없는 결정 기록이 있으면 검사 사진을 판정하는 계정에 403 `decision_unreadable`로 답한다. 첫째 부류의 계정이 자기 목록에 없는 `second/inspection/…` 번호로 보낸 `POST /review/actions`는 합격이 기다리든 아니든, 그런 사진이 없든 모든 action에서 같은 404 `not_found`다. `decisionRevision`은 모든 사람에게 같은 번호이므로 그 사진에 저장된 일이 있다는 사실은 알 수 있다. 의견을 저장할 때 `firstOpinionHidden`(true/false)을 함께 저장한다. 뜻은 "이 계정에 이름과 의견을 표시하지 않았다"(name and opinion were not displayed to this account)이며, 그 사람이 첫 의견을 몰랐다는 뜻이 아니다. 첫 의견이 저장된 때부터 자기 의견을 저장할 때까지 계속 첫째 부류의 계정이었고, 그동안 설정이 바뀌지 않았으며, 그 사람 앞에 다른 사람의 말이 더 없을 때만 true다. 담당자와 관리자의 의견은 false다. 검사 사진의 행과 결정 기록은 이 값을 `secondOpinionBasis`(`hidden`, `readable`, 저장하기 전의 의견은 `unknown`)로 싣고, 결과 CSV와 결정 CSV, 검사 보고서의 두 사람 확인 이력은 `첫 확인자의 이름과 의견 표시 여부` 열에 `표시하지 않음`, `표시했거나 확인할 수 없음`, `기록 없음`으로 적는다. 첫 판정이 필요한 재검 수는 `reviewCount - unconfirmedPassCount`이다. `GET /home`의 `awaitingReviewCount`와 `trialReviewCount`는 재검 전체를 센다. partCheckAllowed(기본 true, 보내지 않으면 그대로)를 끄면 라인 기록의 첫 합격에서도 `partChecked`를 받지 않으며(검사 사진에서는 설정과 관계없이 받지 않는다), 바꾸면 접근 이력에 `part_check_allowed`로 남는다. `GET /review/settings/raise?percent=`는 설정을 바꾸기 전에 판정, 파일, 통보의 건수를 알려 준다. 삭제한 검사의 기록도 세고 이미 가져간 파일은 세지 않는다. 출력 폴더가 답하지 않으면 `passFolder`는 `null`이며 건수를 모른다는 뜻이다.
- 오판정 사진의 이름표 확인 요청은 `/projects/{p}/label-requests`를 쓴다. `POST`에 `{photos:[{photoId,revision}](1–200),proposal:{kind:label|no_defect|revise,label?},reason}`을 보내면 201과 `items`를 돌려주며 이름표는 바꾸지 않는다. `GET ?state=open|decided|all&photoId&limit&offset`은 확인 대기부터 최근 순으로 `items,unreadable,total,totals`를(`unreadable`은 이 쪽에서 해석할 수 없는 요청 `[{id,photoId,photoName}]`이고 `total`에 들어 있다. 이름표를 바꾸지 않고 확정할 수 없으며 다른 요청을 막지 않는다), `GET /photo/{photo_id}`는 지금 이름표·고를 수 있는 제안·마지막 요청을, `GET /{id}`는 요청할 때의 원래 기록 전체(`originalRecord`)를 돌려준다. `POST /{id}/withdraw`는 요청한 사람이나 담당자가 취소한다.
- 확인은 `GET /review`의 `kind: correction` 항목(`id: correction/{요청 id}`)을 맡은 뒤 `POST /review/actions`에 agree 또는 disagree(note 두 글자 이상)를 보낸다. 요청한 사람에게는 이 항목이 나오지 않는다. 두 사람 확인과 같은 규칙(`review_claims.may_confirm`)을 쓴다. 불량을 양품으로 확정하면서 사진을 100%로 본 적이 없으면 `reducedScale`(0–100, 확정할 때의 배율을 내린 값. 100은 원본 해상도의 사진을 받지 못한 경우)을 함께 보낸다. 요청의 `reducedScale`로 돌려주고 사진의 이름표 이력에도 남긴다. null이면 100%로 보았거나 화면이 배율을 보내지 않은 확정이다. 요청이 열려 있는 동안 그 사진의 이름표나 표시를 바꾸는 저장(사진 한 장, 일괄 이동, 이름표 없음, 박스·마스크, 초안·제안 채택, 두 사람 확인의 반려와 표시 추가)은 누가 보내도 409 `label_request_open`이며 `details`에 `photoIds`와 `requestIds`를 적는다. `revise` 요청을 맡은 사람의 표시 저장만 받는다. 이름표의 이름 변경과 제외한 사진의 복원은 요청을 닫지 않는다.
- 저장된 평가에서 모델이 찾지 못한 불량 사진을 양품으로 바꾸는 저장(사진 한 장, 일괄 이동, 박스·마스크, 사전 박스 검수, 이상 영역 이름표)은 409 `label_confirmation_required`로 거절하고 `details.photoIds`에 해당 사진을 적는다. 일괄 요청은 한 장도 바꾸지 않는다. 기록된 위치에서 박스나 영역이 벗어나는 확정 저장(겹침 50% 미만)도 같은 code로 거절한다. `revise` 요청이 열려 있는 동안의 저장은 허용하되 확정 전에는 쓰지 않는다.
- 놓친 불량 기록(`backend/api/v2/missed_evidence.py`, `v2/catalog.sqlite`의 `missed_defects`·`missed_truths`)은 추가만 되며 표가 수정과 삭제를 거절한다. 학습 결과, 다시 평가, 모델 비교, 검출의 기준 변경 결과에서 불량을 합격으로 본 사진마다 원본 해시와 픽셀 해시, 그때의 정답(이름표, 박스, 마스크), 모델, 평가, 기준을 남긴다. 사진은 번호가 아니라 내용으로 찾는다. 서로 다른 두 사람이 양품으로 확정하면 그 합의를 같은 표에 추가하고 기록을 닫는다.
- 닫히지 않은 기록이 있는 사진은 다시 평가, 모델 비교, 새 학습의 입력 기록, 이름표 내보내기에서 기록된 정답을 쓴다. 지금 이름표가 양품 역할이어도 양품의 예로 쓰지 않는다: 합성 불량의 원본으로 고를 수 없고, 자동 합격 예상의 불량 사진 수에 들어가며, 자동 탐색의 계획에서 빠진다(`missed_evidence.good_example`). 고정한 입력의 사진에 `recordedMiss:{count,reason,present?,carried?,unreadable?,unknown?}`가 붙고 역할과 관계없이 불량이다. `reason`은 `removed`(제외·삭제), `unlabelled`(이름표 없음), `good`(지금 이름표는 양품), `moved`(표시가 벗어남), null(지금 이름표도 불량)이다.
- 모델에 저장된 평가의 수(`evaluationFacts`, 모델 목록, 지정 전 확인, 자동 합격 기준, 결과 보고서)는 지금 양품 이름표로 읽는다. 그 모델이 그 평가에서 놓쳤고 아직 닫히지 않은 사진은 이름표가 양품 역할이 되어도 불량과 놓친 불량에 들어가고 과검출에는 들어가지 않는다(`missed_evidence.keep_misses`). 결과의 `mistakes[].kind`도 같은 규칙을 따른다.
- 다시 평가한 결과의 `recordedMisses:{total,unreadable,photos:[{id,name,reason,unreadable}],unreadModels}`는 이렇게 센 사진이다. 원본이나 기록된 정답을 읽을 수 없는 사진(`unreadable`)은 제외가 아니라 놓침으로 센다. `unreadModels`는 저장된 결과의 일부를 해석할 수 없어 놓친 불량이 더 있을 수 있는 모델 수다(없으면 이 값 전의 결과). null이면 이 기능 전의 결과다. 모델 목록의 `recordedMissesLeftOut`은 학습할 때 프로젝트에 없거나 이름표가 양품 역할이거나 기록된 표시를 읽을 수 없어서, 학습에 쓰지 않고 첫 결과에도 들어가지 않은 기록 수다.
- 가져오기 결과의 `import.recordedDefects`는 놓친 기록과 내용이 같아 양품 대신 기록된 불량 정답으로 받은 사진 수다. 사진 재색인이 그런 사진을 양품으로 등록하게 되면 409 `label_confirmation_required`다. 닫히지 않은 기록이나 요청이 쓰는 이름표를 지우면 409 `label_in_record`다.
- 분류 결과의 `mistakes[].kind`(`missed|falseAlarm|other`)는 학습 당시의 양품 이름표로 정한다. 양품을 정하지 않은 모델에는 없다.
- 이전 편집기의 쓰기 경로(`/api/annotations`, `/api/dataset`, `/api/class-rename`, `/api/label-candidates`, `/api/label-suggestions`, `/api/project/{update,labelsets,retention,compatibility}`)는 웹 프로젝트에 대해 409로 거절한다. 읽기와 다른 폴더로 복사하는 백업(`/api/dataset/operations/`)은 그대로다.
- 다시 평가한 결과의 `labelChanges`는 같은 모델의 앞선 결과와 비교한 `{since,compared,changed,toGood,toDefect,renamed,people:[{changedBy,confirmedBy,count}],openRequests,returned}`다. `returned`는 앞선 결과에 없어 학습 기록과 비교한 사진 수다. 이름표의 이름을 바꿔도 두 사람의 확정 기록은 남는다. 바꾼 사람이 기록되지 않은 예전 변경은 이름 변경이 아니라 `changedBy:null`인 변경으로 센다. null이면 기록하지 않은 이전 결과이며 0이 아니다. 확인 대기인 `revise` 요청의 사진은 고친 표시를 저장했어도 요청할 때의 원래 표시로 채점한다.
- `GET /review-pace?start&end`(담당자·관리자, 시작 포함·끝 제외, 최대 400일)는 사람별 `decisions`, `underOneSecond`(표시 1초 미만), `unmeasured`(`visibleMs` 없음)를 돌려준다. 되돌리기와 서버의 자동 기록은 세지 않는다. 다른 역할은 403이다.

### 현장 사진 재학습

- `GET /projects/{p}/decisions?reviewedOnly=true`는 폴더·실시간 검사에서 직접 판정한 사진만 최근 판정부터 돌려준다. 마지막 판정을 되돌린 사진은 제외한다. `GET /projects/{p}/photos?fieldPending=true`는 이름표를 기다리는 제안만 돌려준다. 두 조건은 페이지를 나누기 전에 적용한다. `reviewedOnly=true`인 JSON 응답의 `reservedHoldout`은 사진 해시가 이미 고정한 평가 사진과 일치하는지 알려 준다. `reservedTraining`은 같은 해시의 사진이 프로젝트에 있거나 과거 학습 분할에 포함되었는지 나타낸다. 해시를 확인할 수 없으면 두 값 모두 null이다.
- `POST /projects/{p}/field/candidates`는 {decisionId, decisionRevision, flagged?}를 받는다. 검사 시 불합격·재검이면서 사람이 판정했거나 사람이 검토 중 표시한 원본이어야 한다. SHA-256이 같은 사진은 기존 photoId를 돌려준다. proposedLabel과 provenance에 원본 실행, 판정, 판정자, 전송자를 담는다. `pendingReview`는 이 제안이 사진의 확인 대기 목록에 있는지 알려 준다. 이미 이름표가 있거나 주석을 확인한 사진은 그대로 두고 제안 이력만 보관한다. 새 사진은 미확정 상태이며 작업별 기존 이름표·주석 확인 경로를 사용한다. 각 제안의 `trial`은 시험 검사인지, `sorting`은 합격·불합격 판정 없이 종류만 분류했는지 나타낸다. 사진 목록에서는 `pendingTrial`, `pendingSorting`으로 읽는다. 예전 제안의 출처를 확인하지 못하면 두 값은 null이다.
- `GET /projects/{p}/field`는 activeModelId, since(학습 시작 Unix 시각), byDecision, byAgreement, confirmed, suggestRetraining, reasons를 제공한다. 고정한 평가 사진이 있으면 `holdout`에서 고정한 시각 `frozenAt`, 전체 수 `count`, 시험 검사 수 `trial`, 출처나 판정이 불분명한 수 `unverified`, 확인한 판정별 수 `byDecision`을 읽는다. 후보 사진은 같은 사진을 여러 번 전송해도 마지막 제안만 센다. 종류 이름에는 ‘분류 · ’를 붙인다. 재검으로 보류한 사진은 보류 전 모델 판정이 있을 때만 사람의 판정과 비교한다. 시험 검사는 `trial`에 별도로 집계하며 검사 출처를 확인하지 못한 사진은 `unverifiedCount`로만 센다. 운영 모델 학습 후 이름표를 확인한 현장 사진이 10장 이상이면 재학습을 제안한다.
- 후보로 보낼 때는 `overrideHistory`의 마지막 `revision`을 `decisionRevision`으로, 평가 사진을 고정할 때는 각 `decisionId`와 그 판을 짝지은 `decisionRevisions`로 보낸다. 팀 사용자나 판정 이력이 두 번 이상인 사진은 판을 생략하면 409 `revision_required`, 판이 달라지면 409 `revision_conflict`다. `details.staleDecisionId`를 확인하고 해당 사진을 다시 읽는다. 후보가 바뀌면 검토 중인 사진의 판도 바뀐다.
- `POST /projects/{p}/field/holdout`에 decisionIds와 decisionRevisions를 보내 사람 판정과 사진 해시를 고정한다. 기존 프로젝트 사진이나 학습 분할 이력과 겹치거나 종류만 분류했거나 처리에 실패한 사진은 거절한다. 목록을 고정할 때 서버가 다시 확인한다. 사용할 수 없는 항목은 사유와 `details.staleDecisionId`로 구분한다. 읽을 수 없는 판정 기록이 있으면 409 `record_damaged`이며 같은 칸이 그 기록의 판정 번호다. 두 사람 확인을 기다리는 판정은 합격과 불합격 모두 409 `second_check_pending`이다. 지금 재검인 합격(`pass_stops`, 예: 다른 검사에서 같은 사진이 불합격으로 판정됨)은 검사 사진이면 409 `pass_stopped`, 라인 사진이면 409 `line_not_confirmed`다. 이름표 후보로 보낼 때도 같으며, 모델이 합격으로 판정한 사진을 `flagged`로 보낼 때에도 적용한다. 두 요청 모두 프로젝트 잠금 안에서 다시 확인한다. 고정한 기록은 고쳐 쓰지 않는다. 합격으로 고정한 사진의 정답은 지금의 판정을 따른다. 합격이면 합격, 사람이 불합격으로 판정했으면 불합격이고, 재검이거나 두 사람 확인을 기다리거나 모델만 불합격으로 판정한 기록이면 `holdout.unverified`로 세며 그동안 비교는 409 `invalid_holdout`이다. `holdout.waiting`은 그 사진마다 `decisionId`, `name`, `run`, `photoId`, `inspection`, `reason`, `message`, `openable`을 준다. 라인 사진은 `run`이 null이고, 두 번째 사람이 될 수 있는 조회자에게는 앞선 의견이 있다는 사실을 알리지 않는다. 기록을 읽을 수 없는 사진도 여기에 들어가며 다른 사진의 답은 그대로다. 불합격으로 고정한 사진은 나중에 합격이 되어도 불합격이다. `holdout.changedSinceFreeze`와 비교 결과의 `changedSinceFreeze`는 합격으로 고정했지만 지금 불합격으로 세는 수다. 저장한 비교 결과는 모든 정답이 지금도 같을 때만 다시 돌려주거나 운영 모델 지정에 쓴다. 달라졌으면 비교를 다시 실행하고, 지정은 409 `field_comparison_required`다. 비교하는 동안 정답이 바뀌면 409 `holdout_changed`이며 결과를 저장하지 않는다. 이 평가 원본은 학습 폴더 밖에 보관하며 같은 사진을 다시 가져올 수 없다. 평가셋 고정 후 후보를 학습하고 `POST /projects/{p}/field/compare/{model_id}`로 두 모델의 사진별 예측과 정답 수를 확인한다. 비교 결과에서 `items[].name`은 고정할 때의 파일 이름이다. `modelVerdicts`는 보류 전 모델 판정, `predictions`는 재검 보류를 반영한 결과다. `facts`는 판정한 불량·양품, 놓친 불량과 그중 보류한 수, 과검출, 재검, 판정 불가와 시험 검사 수를 모델별로 제공한다. 판정 가능한 불량 또는 양품이 없으면 각각 `missed` 또는 `overcalls`는 null이다. 직접 고른 평가 사진이므로 자동 합격 근거에는 포함하지 않는다. 현장 후보를 학습한 모델로 교체하려면 현재 운영 모델과 비교한 뒤 사용자가 기존 지정 경로를 호출한다. 지정 검토와 이력의 `candidateField`에 새 모델의 비교 결과를 남긴다. 고정한 사진에서 놓친 불량이 있으면 지정 사유가 필요하다.

### 현장 변화 관찰

프로젝트의 `GET /drift?days=7`은 활성 모델과 서버 시간대(`timeZone`), 해당 시간대의 일자별 수량, 최종 판정 분포, 모델 재검률, 사람이 확정한 사진의 번복률과 방향별 개수, 점수의 최솟값·중앙값·최댓값 및 표본 수를 반환한다. `inputs`의 brightness는 128픽셀 축소 회색조 평균, sharpness는 같은 영상의 가장자리를 제외한 에지 응답 분산, pixels는 원본 픽셀 수다. 학습 시작 시 train 사진에서 같은 방법으로 구한 평균과 비교한다. 과거 모델의 학습 기준이나 판정 근거가 없으면 해당 값은 null이다.

담당자가 `PUT /drift/thresholds`로 기본값을 바꿀 수 있다. reviewRate 0.20은 전체 모델 판정의 20%, passToFailRate 0.02는 사람이 확인한 모델 합격 중 불합격 2%, inputRelativeChange 0.25는 학습 평균 대비 일평균 편차 25%를 넘으면 알린다(분모 하한 1). alerts 항목에는 metric, value, threshold, evidence가 있다. evidence에는 decisionId, photoHash, imageUrl이 있으며 원본 미보관 라인 입력은 URL이 null이다. 도우미 도구 drift_report와 구성된 웹훅의 drift_alert로 확인한다. 웹훅은 모델·일자·지표당 한 번 전달 대기열에 넣는다.

검사자가 자동 합격·불합격을 번복할 때 기존 사진 decision POST에 override=true, revision, policyRevision을 함께 보낸다. 변경은 기존 이력에 남고 처리 실패 사진의 합격 제한은 계속 적용된다.

검토 대기열의 items에는 id, kind, claimedBy와 이동에 필요한 photoId 또는 run이 있다. kind는 photo, proposal, inspection, blocked, expert, second 중 하나다. second 항목은 source, firstReviewer, decision을 포함하며 첫 검토자에게는 표시하지 않는다. counts는 항목이 있는 종류별 수다. 이미 맡은 사람과 다른 사용자가 같은 항목을 요청하면 409다.

현장 변화의 days 각 항목은 day, volume, verdictMix, reviewRate, reviewed, overrideRate, passToFailRate, passToFail, failToPass, scores, inputs, alerts, status를 제공한다. scores는 count, min, median, max이고 inputs는 지표별 mean, trainingMean, relativeChange다. 기준 초과를 확인하면 status는 alert, 필요한 근거가 빠졌으면 unknown, 모든 기준을 평가해 범위 안이면 within_thresholds다. 이미지가 보관된 당시 주소는 보관 기한 뒤에는 열리지 않을 수 있다.

### 시작 화면 요약

`GET /api/v2/home`은 `{items:HomeProject[],uncounted,stoppedProjects}`를 반환한다. `uncounted`는 집계하는 동안 두 사람 확인 설정이 계속 바뀌어 이번에 세지 못한 프로젝트의 `projectId`와 `name`이다. `items`와 `stoppedProjects`에는 없지만 쪽의 자리는 차지하므로, 다음 쪽의 `offset`을 정할 때 `items`와 함께 센다. `stoppedProjects`는 시작하지 못했거나 설정을 읽을 수 없어 `items`에서 빠진 프로젝트와 읽을 수 없는 검사가 있는 프로젝트의 `stopped`(운영 현황과 같은 모양)다. 역할을 확인할 수 없는 사용자에게는 `projectId`와 `name`이 null이다. 요약을 읽다가 실패한 프로젝트도 `items`에서 빠져 `stoppedProjects`에 들어가고 다음 프로젝트가 그 자리를 채운다. 시작하지 못했거나 설정을 읽을 수 없는 것이 아니면 `reason`은 `project_summary_unavailable`이다. 파일이 사용 중이거나 디스크가 찼거나 서버의 오류로 이번 요약만 읽지 못했다는 뜻이며 복원을 안내하지 않는다. 다음 요청이 다시 읽고 원인은 서버 로그에 남는다. 기록을 대조하는 중인 프로젝트가 있으면 이전과 같이 503과 진행 상황을 반환한다. 프로젝트 목록과 같은 접근 설정과 사용자 역할을 적용한다. 팀 전체가 기본이며 지정한 사람만으로 전환하면 해당 프로젝트 역할이 있는 사용자와 서버 관리자에게만 표시한다.

```ts
type HomeProject = {
  projectId: string; name: string;
  stage: "photos" | "labels" | "model" | "inspection";
  nextAction: "add_photos" | "label_photos" | "train_model" | "start_inspection"
    | "open_inspection" | "review_inspection";
  latestRun: {id:string; displayName:string; modelId:string; modelDisplayName:string;
              state:string; createdAt:string|null} | null;
  reviewRunId: string | null;
  reviewCount: number; needsReviewCount: number; awaitingReviewCount: number;
  watchBehind: {count:number; inputId:string; inputName:string|null; waiting:number; oldestWaitingAt:string;
                receivedPerMinute:number|null; finishedPerMinute:number|null} | null;
};
```

`watchBehind`는 실행 중인 폴더 감시의 판정이 밀렸을 때만 값이 있다. 기준은 `watchProgress.behind`와 같다. `count`는 밀린 감시의 수이고 나머지는 그중 가장 오래 기다린 사진이 있는 감시의 값이다. `inputId`는 검사 번호, `inputName`은 등록한 폴더의 이름(경로 아님), `waiting`은 `unsecured + unjudged`다. 두 속도는 `watchProgress`와 같은 조건에서 null이다. 프로젝트를 볼 수 있는 모든 사람에게 준다. 입력 중단을 확인하려고 이미 읽은 감시 상태에서 만들며 따로 읽는 파일이 없다.

보관하거나 삭제한 검사는 집계에서 제외한다. 일반 재검과 재검토 필요를 각각 세고 두 수를 `awaitingReviewCount`로 제공한다. `reviewRunId`는 확인할 사진이 남은 검사 중 가장 최근 실행이다. 모델이 아직 없는 프로젝트는 사진 등록 여부와 이름표 진행 상태를 보고 다음 작업을 정한다. 카탈로그와 검사 DB의 집계만 읽으며 원본 사진이나 결과 이미지를 열지 않는다.

### 서버 폴더 등록

등록과 허용 경로 변경은 관리자의 로그인 세션에서만 가능합니다. 프로세스 키만 보낸 요청은 거절합니다. 거절된 변경도 `refused`로 사용자와 시각, 요청 종류와 사유를 기록합니다. 로그인하지 않은 요청의 거절은 1분에 한 건만 기록하고, 그사이 기록하지 않은 건수는 다음 기록의 `unrecordedBefore`에 남깁니다. 허용과 등록의 변경 기록은 거절 기록과 따로 보관하므로 거절이 많아도 지워지지 않습니다.

관리자는 `GET /api/v2/server/inspection-folders`에서 `{roots:string[],items:RegisteredFolder[],orderRevision:string}`를 조회한다. `orderRevision`은 등록 변경 이력과 허용 경로를 반영하며 마지막 쪽이 비어 있어도 제공한다. 경로의 일시적 연결 상태는 이 값에 포함하지 않는다. 관리 화면은 각 쪽의 `orderRevision`이 다르거나 ID가 중복되면 첫 쪽부터 한 번만 다시 읽는다. 다시 불일치하면 부분 목록을 쓰지 않고 관리자에게 다시 읽도록 안내한다. 항목은 `{id,name,input,output,outputName,outputMark,issues,revision}`이다. `outputMark`는 복사 폴더에 있는 확인 파일(`modu-vision-folder.txt`)의 상태로 `confirmed`, `unconfirmed`(이전 버전의 등록), `missing`(파일 없음), `other`(다른 폴더) 또는 null(열지 못함)이다. `confirmed`가 아니면 새 사본을 넣지 않으며 검사 시작과 판정별 복사는 409 `copy_folder_unconfirmed`, `copy_folder_missing`, `copy_folder_other`다. 이미 실행 중인 실시간 검사는 판정을 계속하고 사본을 미룬다. 새 사본을 넣는 이동이 3초 안에 끝나지 않으면 판정별 복사는 503 `copy_folder_no_answer`다. `outputName`은 복사 폴더의 표시 이름이다. 관리 화면은 이름 변경과 등록 해제 시 마지막으로 확인한 등록의 `revision`을 `X-Modu-Folder-Revision`으로 보낸다. 다른 곳에서 등록을 변경했으면 409 `folder_changed`를 반환한다. 경로의 일시적인 연결 단절은 등록 변경으로 보지 않는다. `input`과 `output` 값은 서버 경로 또는 null이다. `issues`는 `input`과 `output`의 경로 문제, `name`과 `outputName`의 이름 문제를 한국어로 나타낸다. 한 등록에 문제가 여러 개일 수 있다. 이름은 현재 쪽 밖의 등록과도 대조한다.

- `POST /api/v2/server/inspection-folders`는 `{name,input,output?,outputName?}`를 받아 201과 등록 항목을 반환한다.
- `PATCH /api/v2/server/inspection-folders/{id}`는 `{name,outputName?}`을 받아 같은 ID의 이름을 바꾼다.
- `POST /api/v2/server/inspection-folders/{id}/confirm-output`은 복사 폴더의 경로에 연결된 것이 등록한 폴더라는 관리자의 확인이다. 본문은 없고 `X-Modu-Folder-Revision`을 함께 보낸다. 서버는 폴더에 확인 파일이 없으면 기록된 번호(없으면 새 번호)로 넣고 등록 항목을 반환한다. 다른 번호의 확인 파일이 있으면 409 `copy_folder_other`, 쓸 수 없으면 422 `folder_unavailable`이다. 감사 기록에 `confirm`으로 남는다.
- `DELETE /api/v2/server/inspection-folders/{id}`는 등록을 해제하고 204를 반환한다. 실제 폴더와 파일은 유지한다. 합격을 거둔 사진의 사본이 이 폴더의 합격 폴더에 남아 있을 수 있으면 409 `withdrawn_copies_remain`이고 `details`는 `{count,items:[{project,projectId,run,photoId,file,name,folder,at}],copies}`다. `at`은 합격을 거둔 시각이다. 프로젝트의 사본 기록을 읽지 못하면 남은 사본이 없다고 보지 않고 503 `withdrawn_copies_unreadable`로 거절한다.
- `POST /api/v2/server/inspection-folders/{id}/release`는 `{password,statement,copies}`를 받아 사본이 남아 있어도 등록을 해제하고 204를 반환한다. `password`의 확인과 오류는 아래 경로 추가와 같다. `statement`는 사본을 꺼내거나 확인한 내용(1~1,000자, 글자나 숫자가 없으면 422 `statement_required`)이고 `copies`는 위 거절의 `details.copies`다. 그 사이 남은 사본의 목록이 바뀌었으면 같은 `details`와 함께 409 `withdrawn_copies_changed`다. 감사 기록의 `remove` 항목에 `statement`와 남은 파일 목록 `withdrawnCopies`를 남긴다. 해제한 사본은 각 프로젝트의 `passCopyIssues`에 `released`로 계속 표시된다.
- 실시간 검사가 접수 또는 실행 중이거나 일시 정지 또는 종료 처리 중이면 입력과 복사 출력 모두 이름 변경과 해제가 409 `folder_in_use`로 거절된다. 등록 이름이 겹치면 409 `folder_name_taken`, 판정별 복사 폴더의 표시 이름이 겹치면 409 `folder_output_name_taken`이다. 복사 이름을 비워 두면 `<등록 이름> · 판정별 복사 폴더`로 대조한다. 한글 결합 방식이나 공백 종류만 다른 이름도 중복으로 본다. 새로 등록하거나 바꾸는 이름에 연속 공백이나 보이지 않는 문자가 있으면 422 `invalid_folder_name`이다. 기존 등록은 자동으로 바꾸지 않는다. 도우미는 구별할 수 없는 이름의 폴더 작업을 승인 대상으로 제시하지 않는다.
- 응답의 `roots`는 등록할 수 있는 경로 전체(설치 설정 다음에 관리자가 추가한 경로)이고, `allowedFolders`는 그 각각의 `{id,path,fixed,pending,addedBy,addedAt,writable,issue}`와 승인 대기 항목을 포함한다. `pending:true`인 경로는 `roots`에서 제외한다. 재시작과 같은 데이터 폴더의 업그레이드(`backend.team_restore migrate`)는 허용을 유지하고, 복원, 데이터 폴더의 복사나 이동, 다른 폴더의 등록부는 모두 `pending`으로 바꾼다. `grantsReview`는 마지막 확인의 `{at,result,kept,waiting}`이고 확인한 적이 없으면 null이다. `result`는 `kept`(유지), `moved`(복원이나 위치 변경), `copied`(복사본이나 다른 폴더의 등록부), `unrecorded`(데이터 폴더를 기록하지 않던 이전 버전)다. 설치 설정(`MODU_INSPECTION_ROOTS`)의 경로는 `fixed:true`, `id:null`이다. `writable`은 서비스 계정이 쓸 수도 있는지(판정별 복사 폴더), `issue`는 지금 열 수 없는 까닭이다.
- 응답의 `changeable`은 이 접속이 등록과 허용 경로를 바꿀 수 있는지를 나타낸다. 관리자 계정으로 로그인하지 않았으면 `false`이고 변경 요청은 403이다. 사용 중이어서 거부한 응답의 `details.inspections` 항목은 `watch`, `importing`, `copying`, `checking`으로 작업 종류를 구별한다. `checking`은 목록 조회, 등록 확인, 도우미 미리보기가 폴더를 여는 중이라는 뜻이다. 이름 변경과 해제는 이런 확인만 남았으면 끝나기를 2초까지 기다린다.
- `POST /api/v2/server/inspection-folders/roots`는 `{path,password,orderRevision,pendingId?}`를 받아 201과 `AllowedFolder`를 반환한다. 서버를 다시 시작하지 않고 다음 요청부터 적용된다. 관리자만 호출할 수 있고, 로그인한 관리자는 `password`에 비밀번호를 다시 보낸다(없으면 403 `reauthentication_required`, 틀리면 403 `reauthentication_failed`, 여러 번 틀리면 429 `rate_limited`; 틀린 입력은 로그인 잠금 횟수에 포함). 비밀번호는 경로보다 먼저 확인한다. 목록 조회 시 받은 `orderRevision`이 없거나 바뀌었으면 409 `folder_list_changed`를 반환한다. 재승인할 때는 해당 항목의 `id`를 `pendingId`로 함께 보낸다. 심볼릭 링크는 실제 경로로 바꿔 `path`에 저장한다. 비밀번호를 확인한 뒤에도 저장하는 순간 계정이 사용 중지되었거나 세션이 끝났으면 401 `unauthorized`다. 폴더 등록과 `release`도 같다. 서버에 없는 폴더, 폴더가 아닌 경로, 읽을 수 없는 폴더는 422(`folder_missing`, `not_a_folder`, `folder_permission`), 운영체제 폴더이거나 그것을 포함하면 422 `allowed_folder_system`, `/home`·`/tmp`·`/var`·`/mnt`·`/media`·`/opt`·`/srv` 자체는 422 `allowed_folder_too_broad`, 데이터 폴더·설치 폴더·서비스 계정의 `.ssh`·`.config`·`.gnupg`와 겹치면 422 `allowed_folder_protected`, 이미 허용한 경로 안이면 409 `allowed_folder_covered`, 이미 허용한 경로를 포함하면 409 `allowed_folder_widens`다(`details.allowedFolder`).
- 복원하거나 데이터 폴더를 옮기면 실행 중이던 실시간 검사는 멈춥니다. 검사 상태는 `failed`이고 `stopReason`이 그 까닭을 말합니다. 폴더를 다시 승인한 뒤 `POST /projects/{p}/inspections/{jid}/watch/resume`으로 사람이 다시 시작하며, 승인하기 전에는 409 `watch_folder_unapproved`입니다. 서버가 스스로 다시 시작하지 않습니다. `POST /projects/{p}/inspections/{jid}/cancel`은 그 검사를 끝냅니다.
- `DELETE /api/v2/server/inspection-folders/roots/{id}`는 관리자가 추가한 경로의 허용을 해제하고 204를 반환한다. 설치 설정의 경로는 404다. 그 경로 안에 등록 폴더가 있으면 409 `allowed_folder_in_use`이고 `details`는 `{folders:string[],inspections:{project,watch,folders,importing?}[]}`(접수·실행 중인 실시간 검사·폴더 검사·이름표 가져오기)다.
- 추가와 해제는 감사 기록에 `allow_root`·`remove_root`로 사용자, 시각, 경로와 함께 남는다. 도우미는 두 작업을 도구로 받지 않는다.
- 등록 폴더의 경로는 등록할 수 있는 경로 아래의 기존 절대경로를 사용한다. 모든 사용(등록, 폴더 검사, 실시간 검사의 매 점검, 결과 복사, 서버 폴더에서 가져오기)은 같은 확인을 거치며, 경로의 모든 단계를 심볼릭 링크를 따르지 않고 연다. 등록 폴더 아래에 제품의 데이터 폴더나 설치 폴더, 서비스 계정의 설정 폴더(그 안의 폴더 포함)가 마운트되어 있으면 읽는 중에 422 `folder_holds_product_data`로 거절한다. 여러 단계를 거친 마운트도 폴더 번호로 확인한다. 경로 앞뒤에 공백이 있으면 422 `ambiguous_folder_path`다. 실제 이름이 공백으로 끝나면 뒤에 `/`를 붙인다. 경로의 제어 문자, 상위 폴더 이동, 심볼릭 링크, 읽을 수 없는 입력, 쓸 수 없는 출력과 서로 포함하는 입력·출력은 422다.
- `MODU_INSPECTION_FOLDERS`의 기존 이름은 최초 조회 또는 사용 시 이관한다. 별도 이름으로 등록된 예전 출력은 `input:null`로 유지된다. 이관·추가·이름 변경·해제를 시각, 사용자, 이전 값과 새 값과 함께 설치 데이터의 `inspection-folders.sqlite`에 기록한다.
- 프로젝트의 기존 `GET /projects/{p}/inspection-folders`는 입력·출력 이름 목록만 반환한다. 검사 요청은 이전과 같이 이름을 보낸다. 같은 등록에 입력·출력이 있으면 감시 요청의 `folder`와 `copyTo`에 그 이름을 둘 다 보낼 수 있다. 지금 새 사본을 넣지 않는 복사 폴더가 있을 때만 `outputHolds`에 `{이름: 까닭}`을 더한다. 까닭은 `unconfirmed`, `missing`, `other`(위 `outputMark`와 같다)와 2초 안에 열지 못한 `no_answer`다. 오늘 요약(`GET /home`)의 `copyFolderHold`는 같은 까닭(앞의 셋) 때문에 그 프로젝트의 사본이 기다릴 때 담당자와 관리자에게만 주고 그 밖에는 null이다.

### 실행과 모델 표시 이름

실행 접수·목록·상태 응답의 `displayName`은 검사 방식, 폴더 이름이 있으면 그 이름, 접수 시각을 포함한다. `modelDisplayName`은 해당 모델의 표시 이름이다. 모델 목록의 `displayName`은 사용자가 붙인 이름을 우선하며 기본값은 레시피의 표시 이름과 UTC 학습 시각이다. 모델 결과 및 결정 기록의 `modelDisplayName`도 화면 표시용이다. 라우팅과 저장 참조에는 기존 ID를 쓴다.

### 문자 읽기 영역 초안

`GET /api/v2/projects/{p}/ocr/region-draft`는 현재 사용자의 `{draft,revision,expiresAt}`를 반환한다. 초안이 없거나 만료되면 세 값이 모두 null이다. 다른 사용자나 프로젝트의 초안은 열 수 없다.

`PUT` 본문은 `{revision,draft}`다. 새 초안은 `revision:null`, 수정은 직전 응답의 리비전을 보낸다. 초안은 `{referencePhotoId,regions,calibration,detector,recognizer,enhanced,automatic}`를 저장한다. 영역은 `{id,box,rule}`이며 `box`는 참조 사진의 네 픽셀 좌표 또는 null이다. 참조 사진과 영역을 선택하기 전에도 저장할 수 있다. 규칙의 빈 입력은 생략하거나 null로 보낸다. 성공 시 새 리비전과 저장 시점부터 30일 뒤의 UTC 만료 시각을 반환한다. 만료된 초안은 해당 프로젝트 초안 API에서 정리된다.

`DELETE ?revision=<revision>`으로 현재 리비전의 초안을 지우면 204다. 현재와 다른 리비전의 저장·삭제는 409 `revision_conflict`다. 수정에는 프로젝트의 읽기 전용 역할보다 높은 권한이 필요하다.

### 검토 담당자와 두 사람 확인 설정

- `GET /projects/{p}/review`의 항목과 `POST /projects/{p}/review/actions` 결과는 `claimedBy`와 UTC ISO 8601 `claimedAt`을 반환한다. 맡은 사람이 없으면 둘 다 null이다. 기본 목록은 미배정 항목과 본인이 맡은 항목이다. 담당자와 관리자는 `?includeClaimed=true`로 다른 사람이 맡은 항목도 볼 수 있다. 다른 역할의 해당 조회는 403이다.
- 이 목록에 `summary=true`를 붙이면 종류, 두 사람 확인의 대상(검사·사진), 시험 운영 여부로 묶는다. `items`는 묶음마다 먼저 열 항목을 한 건씩 담는다. 본인이 맡은 항목, 반려된 항목, 나머지 순으로 고르며 같은 순위에서는 원래 순서를 따른다. `group.total`은 해당 묶음 전체 수, `mine`은 본인이 맡은 수, `rejected`와 `firstRejection`은 반려 수와 첫 반려 정보다. 모두 검사에 속한 사진이면 먼저 열 검사의 해당 장수를 `runCount`에 담는다. `kind=blocked` 항목은 검사가 아는 이유가 `changed_evidence`보다 자세하면 그 코드와 문장을 `reason`, `reasonText`에 담고(`carried_pass_ended`, `decision_undone` 등), 요약의 `group.sameReason`은 그 이유가 묶음 전체의 이유인지 알려 준다. 요약의 `counts`는 읽을 수 있는 전체 항목을 종류별로 센다. `limit`과 `offset`은 요약에서는 묶음에 적용한다. `kind`로 한 종류만 조회할 수 있다. 요약에 `focus`로 특정 항목 식별자(예를 들어 `line/` 뒤에 결정 번호)를 보내면 볼 수 있는 해당 항목이 아직 대기 중일 때만 그 묶음의 대표로 받는다. 응답의 `id`가 요청한 값과 다르면 해당 사진을 판정하면 안 된다. 사람들의 의견이 갈린 사진은 `disputed:true`와 `reason:"opinions_differ"`로 오고 요약에서 따로 묶인다. 의견을 낸 본인에게는 이 항목을 주지 않는다. 불합격의 두 번째 확인은 `confirmsReject:true`이며 `rejects=true`는 이것만, `rejects=false`는 이것을 뺀 항목만 준다. `without`에 항목 식별자를 최대 20개 보내면 목록과 수에서 뺀다(답을 저장하는 중인 항목). 이 세 매개변수는 `includeOtherProjects=true`와 함께 쓸 수 없다. 담당자와 관리자의 `claimedOnly=true`는 다른 사람이 맡은 항목을 포함해 배정된 항목만 조회하며 다른 역할은 403이다.
- 담당자와 관리자는 `{item,action:"takeover",note?}`로 다른 사람의 유효한 배정을 자신의 이름으로 바꾼다. 프로젝트 접근 이력에 `review_takeover`, 변경자, 항목, 이전 담당자와 배정 시각, 메모를 기록한다. 다른 역할은 403, 유효한 다른 담당자가 없으면 409다.
- 넘겨받기와 해제에는 목록의 `claimedBy`와 `claimedAt`을 그대로 넣은 `expectedClaim` 객체를 함께 보낸다. 라인 재검의 확정도 같은 객체를 받는다. 확정·다른 의견·이견 정리를 저장하면 그 사람이 그 기록에 맡아 둔 배정은 함께 끝난다. 그래서 라인 재검의 되돌리기에는 배정이 필요 없다. 맡은 사람이 없거나 본인이 맡고 있으면 받고, 다른 사람이 맡고 있으면 409 `claimed`다. 이미 끝난 본인 배정을 `expectedClaim`에 넣은 되돌리기도 넣지 않은 요청과 같이 처리한다. 본인 배정만 확인할 때는 `expectedClaim`에 문자열 `mine`을 보낸다. 시각이나 사람이 다르거나 배정이 끝났으면 409 `review_claim_changed`다. 이전 클라이언트가 이 필드를 생략하면 기존 권한과 배정 검사는 그대로 적용되지만 과거 배정과의 비교는 하지 않는다.
- 배정은 맡은 시각부터 30분 후 자동 해제된 것으로 처리한다. 동일한 사람이 `claim`을 반복해도 시각은 연장되지 않는다. 이전 버전에 기록된 시각 없는 배정은 만료된 것으로 처리한다. 목록과 사진·검사 변경 권한에 같은 규칙을 적용한다.
- 담당자와 관리자의 `GET /projects/{p}/review/settings`와 `PUT`은 현재 `{secondCheckPercent}`를 반환한다. 초기값은 0이다.

### 샘플 프로젝트

- `GET /capabilities` returns `{sampleProject: boolean}`. The server advertises the sample when the bundled photographs and a configured GetiTune executable are present.
- `POST /sample-project` takes no body and returns the regular project response. It creates or returns the caller’s private classification project named **샘플 · 부품 외관 분류**. The caller is the project manager. A repeat request returns the same project, including after renaming. Use the ordinary project deletion route to remove it. The next request can create a fresh project.
- `POST /projects` and `POST /sample-project` answer 403 `project_creation_not_allowed` on a team server when every project the caller can see (sample projects aside) gives them only the inspector, labeller or viewer role. Administrators, the process token, a single-user install, and a member who sees no project yet are not limited (`docs/rebuild/auth.md`, 프로젝트 만들기).
- The bundle contains 12 OK and 12 NG generated PNGs. Regenerate it with `python scripts/generate_sample_project.py`. The project starts without a model. Use the ordinary fast training route when the operator presses **학습 시작**. On the development server, the default GetiTune CPU training request reached a saved model in 34.98 seconds.

### 스마트 라벨링 엔진 오류

`POST /projects/{p}/photos/{photoId}/smart-proposal`은 유효한 프롬프트에서 영역이 나오지 않으면 422 `no_proposal`을 반환한다. 프롬프트 검증 오류는 422 `invalid_prompt`이다. 엔진 시작·통신·추론 실패와 비유한 출력은 503 `smartlabel_unavailable`이다. 이 경우 기존 제안과 저장 마스크를 보존한다. [엔진 설치와 수정 내용](smart-label.md#새-프로세스-시작과-오류-응답)

### 웹 UX 감사 12차 후속

| 감사 항목 | 계약과 화면 처리 |
|---|---|
| 12-4.1 사용 모델의 편집 건수 | 프로젝트 상세와 사진 변경 응답의 `inputChanges`에는 진행 중 학습과 실제 결과 화면의 모델을 포함한다. `active: true`는 명시 지정 모델 또는 지정이 없을 때의 `latestModelId`다. `activeModelId` 자체는 명시 지정만 나타낸다. 기록이 없는 모델에는 편집 건수를 표시할 수 없다. |
| 12-4.2–3 샘플 | 프로젝트의 `sample`은 서버가 기록한 샘플 표지다. 이름을 바꿔도 유지된다. 기존 `capabilities.sampleProject`는 boolean이며, 샘플을 제공할 때 `sampleProjectDetails: {photos, labels}`도 보낸다. `labels`는 이름표별 장수다. 현재 프로젝트의 사진 수는 프로젝트 응답을 사용한다. |
| 12-4.4–5 맡은 확인 | `GET /review` 행의 `photoName`과 `runDisplayName`은 사진 및 검사 기록의 표시 이름이다. `GET /review`와 `POST /review/actions`의 `claimExpiresAt`은 서버의 UTC 자동 해제 시각이며 유효한 맡음이 없으면 null이다. 오래된 응답이나 삭제된 기록에 이름이 없으면 사진·검사 ID를 쓴다. |
| 12-4.6 구성원 허용량 | `GET /server/member-allowances`는 로그인한 호출자의 `{uploads, jobs}`를 준다. uploads는 `{windowSeconds, bytes:{limit,used}, files:{limit,used}}`, jobs는 `{limit,used}`다. 관리자 및 로컬 프로세스 토큰은 둘 다 null이다. 남은 양은 조회 시점의 `max(0, limit-used)`다. 429 `upload_quota`의 details에는 같은 업로드 집계와 기존 `retryAfterSeconds`가 있으며, `job_quota`의 details에는 작업 집계가 있다. 동시 요청이 있으므로 최종 접수 여부는 각 응답을 따른다. |
| 12-4.7 원본 옮기기 | 관리자 `GET /server/original-transfers?limit=100&offset=0`의 `items`에 `{projectId,projectName,originalTransfer}`가 온다. 진행 형태는 프로젝트별 `GET /retention`과 같다. 조회는 이전을 시작하지 않는다. |
| 12-4.8 사진 이름 | 원본 확인 실패 작업에는 기존 `photoIds`와 함께 `failedPhotos: [{id,name}]`를 기록한다. 재평가에는 기존 사유표 `exclusions`와 함께 동결 시험 사진의 `excludedPhotos: [{id,name}]`가 온다. 과거 작업에서는 기존 ID를 표시한다. |
| 12-4.9 통보 주소 | 422의 `destination_not_allowed`는 사내 수신처 허용 목록, `destination_forbidden`은 서버 자체 주소나 금지 대역, `destination_unresolved`는 이름 확인 실패다. 형식·프로토콜 오류는 `invalid_url`이다. 최근 전송 시도의 `error`에도 동일한 사유 코드가 기록된다. 이전 기록에 남은 문장은 그대로 표시할 수 있다. |
| 12-4.10 재평가 가능 여부 | `GET /models`의 `canReevaluate`는 학습 당시 시험 사진이 기록된 재평가 지원 모델에 true다. 현재 이름표로 채점할 수 있는 실제 장수와 제외 이유는 재평가 결과에서 확인한다. |
| 12-4.11 이어 학습 접수 | 이전 모델과 명시 입력 크기의 불일치는 접수 때 422 `invalid_options`다. 클래스 순서, 데이터에 따라 선택되는 크기·타일, 엔진 버전 및 체크포인트 호환성은 준비된 자료와 엔진 계약을 기준으로 판단한다. 접수 전에 전체 자료 준비를 반복하면 대형 프로젝트에서도 202를 빠르게 보내는 계약이 깨진다. 설정 화면은 사전 점검 및 422 이유를 표시하고, 접수 뒤에는 실패 작업의 이유와 설정으로 돌아가는 경로를 보인다. |
| 12-4.12 지금 기준의 집계 | 저장된 결과는 동결 시험 사진과 당시 판정 정책의 기록이다. 지금 기준의 서버 집계는 분류·검출·분할·이상 영역마다 정답과 재검 정의를 합의하고 같은 점수를 재판정할 수 있을 때 추가한다. 화면의 현재 기준 미리보기는 점수가 있는 사진의 범위로 표시하고, 저장 결과 및 다시 평가 기록과 구분한다. |
| 12-4.13 비교 대기 순번 | 비교는 프로세스 내 여러 작업자가 동시에 수행하며 순번의 출처가 되는 설치 공용 입장 원장이 없다. 화면은 `waiting`에서 대기, `evaluating`에서 채점 중을 표시하고 완료까지 폴링한다. |

### 이전 감사에서 남은 요청

| 항목 | 계약과 화면 처리 |
|---|---|
| 시작 화면 요약 | `GET /home`의 기존 `reviewRunId`에 대응하는 `reviewRun`을 `latestRun`과 같은 모양으로 준다. 두 검사의 `reviewCount`는 각각 해당 검사에서 확인할 사진 수다. 프로젝트 전체에서 확인할 사진 수는 `awaitingReviewCount`로 구별한다. 프로젝트 `task`와 `coverUrl`도 제공한다. |
| 서버 폴더 변경 이력 | 등록 해제 감사는 운영 기록에 남는다. 설치 경로와 이전 등록 정보를 일반 프로젝트 응답에 넣으면 접근 범위가 달라진다. 등록 화면에서는 현재 폴더 목록을 다시 읽고, 과거 기록이 필요한 경우 설치 관리자가 운영 기록에서 확인한다. |
| 변화 감지 | `passReviewed`는 해당 날짜의 사람이 확인한 모델 합격 수다. 기간 전체 합격 → 불합격률은 `sum(passToFail) / sum(passReviewed)`이며 분모가 0이면 값이 없다. 날짜와 경보는 서버 시간대의 매일 0시부터 다음 날 0시 직전까지를 기준으로 한다. 브라우저 시간대를 바꿔도 집계와 경보 날짜는 같다. 전체 번복률은 관측값으로 보여 주고 별도 허용선은 표시하지 않는다. |
| 현장 학습·두 사람 확인 | `byDecisionAgreement`는 판정마다 `agree, disagree, unknown`을 센다. 기존 두 주변합도 유지한다. 새 이의 제기의 사진·검사 참조와 첫 판단은 해당 행의 `photoId, run, decision`에서 읽고, 두 번째 검토자의 `action, note`는 의견으로 표시한다. 이전 이력은 참조가 없을 수 있다. 두 사람 확인 비율과 다른 사람의 맡음 상태는 기존 `/review/settings`와 관리자·담당자용 `includeClaimed`를 사용한다. |
| 사진 목록·편집 | 분류의 `originalUrl, width, height`를 기존 사진 행에 포함한다. 분류 이름표는 `label`, 이동은 `POST /photos/move` 계약을 쓴다. 선택 항목의 마스크는 현재 전체 PNG로 교체할 수 있고, OCR 영역은 `/ocr/region-draft`를 쓴다. 검출의 확인 여부와 위치 기반 쪽은 안정적인 서버 순서와 필터 추가가 필요하다. 현재는 커서로 이어 받고 확인 여부는 불러온 행에서 표시한다. 사전 박스는 사진별 최신 배치를 기준으로 검토하며 전체 제안의 정확한 미처리 집계를 표시하지 않는다. |
| 가져오기·중단 | 현재 묶음은 원자적으로 접수하지만 브라우저 연결을 끊으면 이미 접수됐을 수 있다. 같은 요청 키로 상태를 재확인하고 사진 목록을 새로 읽는다. 가져오기 완료 시점까지 색인을 유예하는 세션은 중단 시 사진의 공개·정리 규칙이 필요해 제공하지 않는다. 기존 묶음 접수와 진행 상태를 사용한다. |
| 검사·모델 결과의 추가 증거 | 문자별 오기 위치는 확정 전사와 비교한 정렬 기록이 있어야 한다. 화면은 현재 가진 문자별 확신도와 독립 시험의 집계만 표시한다. 분할·이상 영역·검출 결과의 오판정은 저장된 예측과 정답의 비교 종류로 설명한다. 상세 후보와 점수 지도는 예측 또는 검사 증거 화면에서 쓰고, 목록에는 기존 경량 미리보기 주소를 표시한다. 검사 정책의 모델 표시 이름·학습 시각은 실행 및 정책 응답에서 기록된 값을 쓰고 이전 기록에 없으면 모델 목록을 참조한다. |
| 도우미 승인 사진 이름 | 승인 카드의 ID는 실행 대상으로 검증된 값이다. 파일 이름은 브라우저가 프로젝트 사진 목록에서 가져온다. 공급자용 기록에 파일 이름을 추가하지 않는다. 삭제 후에는 남은 승인 ID로 이력을 표시한다. |
| 교환·복원 | 프로젝트 전체 마스크 PNG ZIP은 픽셀을 보존하는 기존 COCO RLE 내보내기를 사용한다. 복원 영향 확인은 위의 동기 감사 계약을 따른다. |

### 최소 불량 사진 수를 바꿀 때 확인한 기준

`GET /projects/{project_id}/operations-status`의 `passCriterion`에서 `regionRevision`과 `ruleRevision`을 읽습니다. `PUT /projects/{project_id}/pass-criterion`에서 최소 불량 사진 수를 낮출 때 확인한 두 값을 각각 `expectedRegionRevision`, `expectedRuleRevision`으로 보냅니다. 항목을 생략하면 판 0을 확인한 것으로 처리합니다. 이전 판을 보낸 경우 HTTP 409와 `region_changed` 또는 `policy_changed`를 반환합니다. 현재 운영 모델과 변경 사유를 확인하는 절차도 유지합니다. 최솟값 상향에는 위의 두 판 번호가 필요하지 않습니다.

`passCriterion.certification`은 `{met, cohort, reason, notice, basis}`다. 저장 평가가 자동 합격 근거인지는 이 값 하나로 정하며(`designation.certification`) 재검 예상량의 `stored.certification`, 지정 확인 창, 보고서 표지도 같은 값을 쓴다. 모델 선택에 쓰지 않은 시험 사진만 근거가 되고, `reason`은 `reevaluated`, `no_evaluation`, `validation_only`, `other_criterion`, `missed`, `too_few` 중 하나다. 이 값은 현재 판정 기준에 대한 것이다. 현재 기준이 학습 때 측정한 기준과 다르면 `facts.criterion`이 `{measured, inUse, counted}`이고, `counted`가 참이면 같은 시험 사진으로 다시 계산한 수이며 `basis`에 그 사실을 적는다. 검출은 현재 기준의 측정 결과가 없는 동안 `counted`가 거짓이고 `other_criterion`이다. `notice`는 화면에 그대로 보이는 문장이다. `facts.selectionMissed`는 모델 선택에 쓴 검증 사진에서 놓친 불량 수로, 0이 아니면 기준을 충족하지 않는다. `facts.heldOutDefects`는 시험 사진에 불량이 없어 `facts`가 검증 사진의 수일 때 시험 불량 수다.

화면에서 확인한 조건을 변경 요청과 연결하려면 `passCriterion.approvalRevision`을 따옴표까지 그대로 `If-Match` 헤더로 보내십시오. 서버는 저장 전에 운영 모델의 지정 이력과 현재 판정 기준, 최솟값, 저장 평가를 다시 확인합니다. 조건을 바꿨다가 되돌린 경우도 구분합니다. 최솟값을 내릴 때는 프로젝트 상세의 `validationPolicy.releaseRevision`이 있으면 본문의 `expectedReleaseRevision`으로 함께 보내십시오. 현장 확인 수와 목표도 대조합니다. 조건이 다르면 변경을 기록하지 않고 HTTP 409와 `criterion_changed`를 반환합니다. 최신 상태를 확인하고 다시 입력하십시오.

`GET /projects/{project_id}/designations`의 `passCriterionHistory`에는 이전 버전이 기록한 허용 항목(`allowException`, `approvalBasis`)이 그대로 남습니다. 판정 기준값이나 현장 집계를 알 수 없는 항목은 현재 값으로 대체하지 마십시오. 업데이트하면서 해제한 허용은 `origin`이 `upgrade`입니다.

**담당자 예외는 어떤 유형에도 없습니다**(분류, 검출, 영역 분할, 이상 영역, 문자 읽기, 사진 복원, 실험용 모델). `pass-criterion`의 `allowException: true`와 `PUT /projects/{id}/models/{id}/auto-ok`의 `enabled: true`는 HTTP 409로 거절합니다. 분류는 `exception_miss_bound_exceeded`, 나머지는 `exception_unavailable`입니다. `allowException: false`(해제)만 받습니다. 결정: 불량은 절대 합격시키지 않고, 사람이 더 확인하는 것은 허용합니다. `passCriterion.rule`은 `held` 또는 `stored_evaluation`이고 `exceptionEnabled`는 항상 false입니다(`manager_exception`, `legacy_allowance`는 이력의 옛 기록에만 남습니다). `passCriterion.exceptionAvailable`이 false이면 `exceptionNotice`를 보이고 선택란을 보이지 않습니다. 저장 평가의 최솟값을 낮추는 변경(`기준 완화`)만 남아 있으며 이때도 현장 확인 조건은 그대로 필요합니다. **최솟값은 누구도 30장보다 낮게 정할 수 없습니다**(`pass-criterion`의 `minimumDefects`가 30 미만이면 HTTP 422 `minimum_below_floor`. 높이는 것은 자유이고, 30장 이상으로 낮출 때만 `기준 완화` 확인이 필요합니다). 이전 버전이 30 미만으로 저장한 값은 읽을 때 30으로 보고, 서버를 올리거나 복원할 때 30으로 올려 저장합니다. reason이 `miss_bound_exceeded`인 결과는 현장 확인 근거나 목표를 충족하는 새 평가로만 열리고, 서버가 폴더·실시간·라인 검사와 문자 읽기를 포함한 모든 판정 지점에서 같은 함수(`pass_invariant.decide`)로 이를 지킵니다.

이전 버전이 저장한 허용(예외, 허용 기록, `pass_while_unverified` 시작 조건)은 서버를 올릴 때뿐 아니라 프로젝트를 열거나 복원할 때, 새 평가를 저장할 때, 기준을 바꿀 때 해제합니다(`origin: upgrade`). 운영 현황의 `exceptionWithdrawal.releasesWithdrawn`이 해제한 수를 알립니다. 5%보다 느슨하게 저장돼 있던 `missRateTarget`은 읽는 쪽에서도 5%로 제한하고, 서버를 올리거나 복원할 때 5%로 되돌려 저장하며 그 목표에서만 열려 있던 현장 근거 관문을 닫고 `missTargetReset`(`at`, `previousTarget`, `target`, `message`)으로 알립니다. 서버를 올릴 때 저장된 현장 확인 집계를 기록에서 다시 세어 근거가 맞지 않는 관문을 닫고 `fieldEvidenceRecount`(`at`, `units`, `gatesClosed`, `message`)로 알립니다. 저장된 집계와 다시 센 값은 언제나 같아야 하며, 묶음 한 개는 최대 5장입니다.

목표를 되돌리는 일과 최솟값을 올리는 일(`minimumReset`: `at`, `previousMinimum`, `minimum`, `message`, `passedEarlier`)은 같은 방식으로 합니다. 저장한 관문을 새 규칙에 맞게 먼저 다시 쓰고, 그 뒤에 저장된 값을 지우고 알림을 남기므로 중간에 끊겨도 느슨한 값이 남아 다음 실행이 처음부터 다시 하며, 느슨한 값으로 열린 채 남는 관문은 없습니다. 두 번 실행해도 같습니다. 되돌리기 전에 자동 합격으로 나간 판정 번호는 프로젝트의 `passesBeforeTightening`(담당자에게만)에 남고, 알림의 `passedEarlier`가 그 수를 알립니다. `exceptionWithdrawal`, `missTargetReset`, `minimumReset`은 운영 모델이 바뀌어도(`exceptionWithdrawal.modelId`는 해제한 때의 운영 모델이며 없을 수 있습니다) 담당자가 읽었다고 기록할 때까지 운영 현황에 남습니다. `POST /projects/{p}/operations-status/upgrade-notices/acknowledge`(본문 없음, 담당자와 서버 관리자만, 그 밖의 역할은 403 `forbidden`)가 세 알림을 지우고 `{acknowledged: 지운 알림 수}`를 반환하며 `upgrade_notices_acknowledged`를 접근 이력에 남깁니다.

같은 사진 판별(`duplicate_labels`)은 파일 해시나 화소 해시가 같으면 같은 사진으로 봅니다. 화소 해시 없이 저장된 사진(이전 버전, 다시 색인, 예제 프로젝트)도 파일 해시로 알아보며, 서버를 올린 뒤 백그라운드에서 그 사진의 화소 해시를 채웁니다(`fill_pixel_hashes`. 기록한 파일 해시와 파일이 달라졌으면 건드리지 않습니다).

판정 기준, 자동 합격 목표 또는 양품만으로 학습한 모델의 시작 조건을 바꾸거나 첫날 기준 맞춤을 적용·복원하면 같은 저장 단계에서 판을 올립니다. 검사 중 기준이 바뀌면 이미 접수한 사진은 자동 합격시키지 않습니다. 라인 요청의 이전 합격을 같은 키로 다시 요청하면 HTTP 200의 재검과 사유 `pass_rule_changed`를 반환하고 기록도 재검으로 바꿉니다. 새 기준을 확인한 뒤 새 요청 키로 사진을 보내십시오.

### 모델별 자동 합격 근거와 재검 순서

분류·이상 영역의 `GET /projects/{project_id}/models/{model_id}/results`는 요청한 모델의 `operatingEvidence`에 현재 프로젝트 목표를 적용한다. 화면은 `modelId`, `status`(held/open/no_evidence/manager_release/unverified_pass), `reason`, `missRateTarget`, `independentDefects`, `independentMisses`, `caught`, `missRateUpper95`, `additionalZeroMissDefectsNeeded`를 사용한다. `threshold`, `targetReviewShare`, `onlyGoodCalibration`, `autoOkOverride`, `validationReviewRanking`은 해당 정책에 기록된 경우 제공한다. 이전 모델에 근거가 없으면 상태는 `no_evidence`이며 검증 수치를 추정하지 않는다. 동결된 학습 평가와 현재 운영 근거를 별도로 반환한다.

검사 사진의 `GET /projects/{project_id}/inspections/{jid}/rows`와 기존 `/photos`는 `order=defect`에서 점수가 없는 사진을 먼저 반환한 후 `defectScore` 내림차순, 사진 번호 오름차순으로 반환한다. 다음 요청은 같은 필터와 정렬에서 `after=nextCursor`를 사용한다. 기본 정렬은 사진 번호순이다. 분류의 양품 예측은 1에서 확신도를 빼고 불량 예측은 확신도를 쓴다. 이상 영역은 이상 점수를 쓴다. 처리 오류와 적용할 수 없는 작업의 점수는 null이다.

검사 요약의 `automaticPassHeld`는 검사 당시 자동 합격 보류 여부이고 `heldGoodReviewCount`는 이로 인해 재검한 사진 수다. 이전 판정을 이어받은 사진은 사람에게 다시 가지 않으므로 세지 않는다. 작업자의 이후 확정은 이 수를 바꾸지 않는다. 정책 기록이 없는 이전 검사는 확인할 수 없는 값을 null로 표시한다.

프로젝트 PATCH의 `targetReviewShare`와 `missRateTarget`은 담당자 또는 서버 관리자 권한을 확인한다. 값 변경은 `policy_target_changed`에 이전 값과 새 값을 남긴다. 검토 배정은 같은 권한으로 `POST /review/actions`의 `action=release`를 보내 다른 구성원의 배정을 해제한다. `review_release`는 이전 소유자와 맡은 시각을 기록한다. 다른 검토자가 해제하면 HTTP 403과 `claim_release_forbidden`을 반환한다.

### 현장 검증과 무작위 확인

모델 결과의 `operatingEvidence`는 `validationDefects, validationMisses`와 `fieldEvidence`의 `caught, missed, confirmedGood, approximateUnits`를 별도로 제공한다. 화면은 결합 상한 `missRateUpper95`, 추가 필요량 `additionalZeroMissDefectsNeeded`, 검증 여부 `verified`, 보류 재개 사유 `closedAgainReason`을 함께 표시한다. 표본 영역은 `auditBundles, auditCaught, auditMissed, auditGood, auditPending, auditUpper95`를 사용한다. 상한에 실제 반영된 적중은 `auditEligibleCaught`로 읽는다. `unsampledConfirmations, unsampledGood, unsampledDefects`는 개방 이후 표본 외 확인 수와 양품·불량 내역, `lastChange`는 마지막 확인 변경 시각이다. 홈의 지정 모델은 `automaticPassHeld`와 `latestFieldNotice`를 제공한다. 양품만 보정한 모델의 `status=open, verified=false`는 ‘불량 미검증 · 합격 허용’으로 표시한다.

프로젝트의 `GET /review/field-settings`에서 표본 비율 하한 `fieldAuditPercent`와 시작 설정 `goodOnlyStartingMode`를 읽고 담당자가 같은 경로에 PUT한다. 저장된 값이 없으면 `hold_until_verified`를 적용한다. 담당자가 `pass_while_unverified`를 명시적으로 선택하면 변경 이력을 남긴다. 라인 요청에서는 같은 부품 사진마다 동일한 `partId` 쿼리를 보낸다. 생략하면 `approximatePart=true`이며 요청 키는 부품 번호로 쓰지 않는다. 업로드와 폴더 요청에서는 같은 부품 사진에 같은 `bundleId`를 보낸다. 라인·업로드는 쿼리, 폴더 검사는 본문에 넣는다. 라인 검토 대기열의 `kind=line`은 `id`로 결정 번호를, `at`으로 접수 시각을 알려 준다. 부품 번호를 받은 경우에는 `partId`도 함께 준다. `originalUrl`로 사진을 열고 `PUT /line-decisions/{id}/confirmation`에 `revision`과 `verdict`(OK, NG 또는 되돌림 null)를 전달한다. 이미 변경된 판정은 409다. 응답의 `revision`은 다음 요청에 보낼 번호다. 번호는 모든 사람에게 같다. 두 번째 의견을 낼 수 있는 계정에는 기다리는 라인 기록이 이력 없이 일반 재검으로 나오며, 이력의 길이가 아니라 대기열의 `revision`을 보낸다. 라인의 불합격은 바로 확정되므로 기다리는 라인 기록은 합격뿐이다. 이 계정이 기다리는 합격을 되돌리려고 하면 409 `revision_conflict`이고 아무것도 바꾸지 않는다. 프로젝트의 `secondCheckPercent`는 라인 사진에도 같은 표본 함수(`line/{decisionId}/{revision}`)로 적용한다. 대상으로 뽑힌 합격은 응답과 기록의 `verdict`가 `재검`, `reasons`가 `[second_check_pending]`이고 이력 항목에 `secondCheck: pending`이 들어가며, 기록의 `lineSecondCheck{state,decision,first,revision,at}`에 대상 여부를 남긴다(이후 비율을 바꿔도 그대로다). 첫 판정자에게는 대기열에 그 항목을 보이지 않는다. 다른 사람이 같은 경로에 OK를 보내면 `합격`(`secondCheck: agreed`, `firstReviewer`)이 되고, NG를 보내면 이력에 `event: disagreement`(`opinion`, `secondCheck: disagreed`)가 남고 기록은 `재검`·`conflicting_decisions`로 사람의 확정을 기다린다. 같은 사람이 대기 중인 합격을 다시 보내면 409 `second_check_same_person`이다. NG는 표본과 무관하게 즉시 확정한다. 결정 목록과 CSV의 `secondCheck`(`두 사람 확인` 열)는 라인 기록에도 이 상태를 싣는다. 라인 기록을 사람이 확정할 수 있는지는 확정 경로, 대기열, 도우미가 한 함수(`line_inference.confirmation_basis`)로 정한다. 보관한 사진이 있으면(`fieldImageAvailable: true`) 사진을 근거로 확정하고, 확정할 때 보관한 바이트가 기록의 `photoHash`와 같고 열리는지 다시 확인한다. 보관한 사진을 읽을 수 없게 된 기록(없어졌거나, 기록의 `photoHash`와 다르거나, 열리지 않는 사진)은 막다른 기록이 아니다. 사진 경로는 404 또는 409로 거절하지만 확정 경로, 대기열, 도우미는 그 기록을 사진을 보관하지 않은 기록과 똑같이 다룬다(`line_inference.decision_basis`). 대기열에서는 사진 없는 묶음에 `photoAvailable: false`와 함께 `photoUnreadable: true`로 나오고 `lineWithoutPhoto`로 세며, NG는 한 번에 확정하고 OK에는 `partChecked`와 `note`가 필요하다. 이렇게 사진 없이 내린 판정의 이력 항목에는 `photoUnreadable: true`가 남는다. 사진 없는 묶음의 항목은 그 기록을 보낸 라인 키를 `lineSender{id,name}`(키 번호와 그때의 장비 이름)로 싣는다. 라인 요청을 받을 때 기록의 `lineKey{id,name}`에 저장하며, 저장하기 전의 기록에는 이 필드가 없다. 사진은 보관하지 않았지만 `fieldAssignment`가 있거나 이어받은 합격을 거둔 기록(`sourceDecisionChanged`)은 부품을 근거로 확정한다. 둘 다 아니면 404다. 사진 없는 기록 가운데 `재검`인 것은 대기열의 `kind=line` 항목으로 사진 있는 기록 뒤에 나오며 `originalUrl` 없이 `photoAvailable: false`, `automaticResult`(라인에 자동으로 답한 `합격`·`불합격`·`재검`), `reason`, `reasonText`를 싣고, `counts`에서는 `line`이 아니라 `lineWithoutPhoto`로 센다(요약에서도 별도 묶음이다). 재검이 아닌 자동 판정은 대기열에 나오지 않는다. 이 기록의 NG는 다른 기록과 같이 한 번에 확정한다. 합격이 아닌 기록을 OK로 확정하려면 본문에 `partChecked: true`와 비어 있지 않은 `note`(1,000자 이하)가 있어야 하며 없으면 422 `part_check_required`다(이미 합격으로 답한 기록을 합격으로 확정할 때에는 요구하지 않는다). 이 합격에도 두 사람 확인을 같은 방식으로 적용한다. 확인 내용은 이력 항목의 `partChecked`, `note`에 남고 결정 목록의 `partCheck{by,at,note}`와 CSV의 `partCheck`(`부품 직접 확인` 열)로 보인다. 도우미의 `confirm_line` 승인은 같은 함수를 쓰되 사진 없는 기록과 사진을 읽을 수 없는 기록의 합격은 제안하지 않고(불합격과 조회만 가능), 두 사람 확인을 기다리는 기록에는 첫 판정자의 불합격·되돌리기만 받는다. 도우미의 승인은 승인한 사람의 판정으로 기록되므로 두 사람 확인 대상이면 그 합격도 다른 사람이 확인할 때까지 `재검`이다. 결정 원장의 `fieldAssignment`는 당시 합격 여부, 묶음, 표본 시드와 검토 경로를 보존한다. 웹훅의 `field_pass_miss`는 개방 유지 시에도 전달된다. [계산 예와 표본 한계](field-evidence.md)

라인 사진의 원본은 첫 답이 `재검`이나 `불합격`이면 `v2/line-originals/<photoHash>`에, `합격`이면 `v2/line-passes/<photoHash>`에 받은 그대로 보관한다. 사람이 다시 봐야 하게 된 합격 사진은 앞의 폴더로 옮긴다. 백업은 폴더가 아니라 그 순간의 결정을 따르며, 모든 결정이 자동 합격인 사진만 뺀다. 넣어야 할 사진의 파일이 없으면 백업·복원 기록의 `warnings[]{kind: line_photos_missing, project, count, decisions}`에 남는다(`count: null`은 확인하지 못함, `decisions`는 앞의 100건). 결정을 커밋한 뒤 별도 스레드가 저장하므로 실패해도 응답과 기록은 같다. `fieldImageAvailable`은 저장을 맡겼다는 뜻이며 파일이 실제로 있는지는 확정 경로와 대기열이 다시 확인한다. `GET /line-originals/{decisionId}`는 `state`(`kept`, `not_kept`, `removed`, `hash_only`)와 `reason`, `message`를 준다. `kept`에 `reason`(`damaged`, `changed`)이 있으면 파일은 있으나 보여 줄 수 없고 사진 경로는 409다. 대기열의 사진 없는 항목은 같은 문장을 `originalNote`로 싣는다. `GET /line-originals`는 사용량, 한도, 사람을 기다리는 수(`null`은 측정하지 못함), 최근 24시간의 보관 대상 수와 이유별 실패 수, `level`(`ok`, `near`, `filling`, `full`, `disk_low`)을 준다. 바깥 값은 재검·불합격 사진이고 `passes`에 합격 사진의 같은 값이 있다. `limitBytes`는 둘을 합한 한도, `passes.limitBytes`는 그중 합격 사진이 쓸 수 있는 크기다. `missingPhotos`는 색인에는 있으나 파일이 없는 수다. `undecidedSoon{days, rejected, unscored}`는 사람이 확정하지 않은 자동 불합격과 점수 없는 재검 가운데 앞으로 `days`일 안에 기간이 끝나는 장수이고 `null`은 측정하지 못함이다. `undecidedRemoved[]{kind, cause, count}`는 최근 30일 동안 그런 사진을 삭제한 수다(`kind`: `rejected`, `unscored`, `cause`: `expired`, `space`). `check{at, ledgerRead, off, heldPhotos, unknownPhotos, unknownBytes}`는 마지막 정리의 결과이며 `ledgerRead: false`이면 결정 원장을 읽지 못해 아무 사진도 삭제하지 않았다는 뜻이다. 그 까닭이 읽을 수 없는 기록이면 `off{project, records, decisions, message}`에 프로젝트 이름, 건수, 앞의 결정 번호 다섯 건까지, 이유와 할 일이 있고, 아니면 `null`이다. 공간을 확보하려다 그런 기록을 만나도 같은 값을 바로 남긴다. `null`은 아직 정리하지 않은 상태다. `PUT /line-originals/settings`(관리자)는 `days`·`passDays`(1–3,650), `gigabytes`·`passGigabytes`(1–100,000 또는 기본값 `null`), `passes`(합격 사진 보관 여부), 편집을 시작할 때의 값 `expected`를 받으며 다르면 409 `retention_changed`다. `GET /field/line-photos?after=&limit=`은 사람이 확정한 라인 기록을 최근 판정부터 `decision`, `originalAvailable`, `originalReason`, `holdoutReason`(고정 평가에 넣을 수 없는 이유, 넣을 수 있으면 `null`)으로 준다. `after`가 이 목록에 있는 기록이 아니면 이유를 나누지 않고 422 `invalid_cursor`다. 부품 번호 없이 받은 라인 사진을 `POST /field/holdout`으로 보내면 409 `part_unnumbered`다. 학습과 평가의 겹침은 같은 파일, 같은 그림(`pixelSha256`), 그 파일을 받은 모든 부품 번호로 확인한다. `POST /field/candidates`와 `POST /field/holdout`은 라인 결정도 받는다. 확정되지 않은 결정은 미판정, 되돌림, 두 사람 확인 대기, 의견 불일치, 지금 재검으로 읽는 합격(`handoutStop`)을 구별하지 않고 모두 409 `line_not_confirmed`이며 본문도 같다. 원본이 없거나 해시와 다르면 409 `original_unavailable`이다. 같은 부품 번호의 사진이 고정 평가에 있으면 409 `reserved_holdout`, 프로젝트 사진에 있으면 평가 고정이 409 `invalid_holdout`, 둘 다 있으면 학습 시작이 409 `holdout_overlap`이다. 후보로 처음 가져온 사진은 부품 번호를 `groupKey`로 받는다. [설계 기록](ft-lineorig-1-2026-12-22.md)

홈의 `latestFieldNotice`와 웹훅은 현장 판정으로 자동 합격이 처음 열리거나 다시 열릴 때 `field_gate_opened`를 보낸다. 보류 전환은 `field_gate_closed`, 확인된 미검은 `field_pass_miss`다. 미검으로 보류된 경우에는 미검 알림의 `gate.reviewAllNormal`이 true다. 표본 밖에서 자동 합격한 사진이 나중에 불량으로 확인되면 이미 보류 중이어도 `field_pass_miss`를 보낸다. 자동 합격을 열지 않는 버전에서는 이전 버전이 저장한 `field_gate_opened`를 홈에 싣지 않는다. 전송을 기다리던 통보는 `history: true`와 `message`를 붙여 지난 기록임을 밝히고, `gate`에는 지금의 보류(`automatic_pass_not_offered`)를 싣는다. 세 종류 모두 `additionalZeroMissDefectsNeeded`는 null이다. `previousGate`와 `gate`는 변경 전후의 판단이다. 검사 사진은 `runId`와 문자열 `rowId`로 열고, 라인 결정은 `lineDecisionId`로 참조한다. 저장된 라인 사진은 `GET /projects/{project_id}/line-decisions/{lineDecisionId}/photo`에서 연다. `goodOnlyUnverified`는 알림 직전에 양품만 보정한 모델이 미검증 합격을 허용했음을 나타낸다. 첫 미검은 `goodOnlyFirstMiss`가 true다. 이 필드들이 추가되기 전에 저장된 알림은 값이 null일 수 있다.

### 검출·분할의 사전학습 기록과 검증 재현율

`GET /models` 각 항목과 `GET /models/{model_id}/results`는 검출·분할 모델에 저장된 `pretrainedWeights: {used, reason}`을 제공한다. 사전학습 사용 시 `reason`은 null이다. 승인 파일 부재는 `file_missing`, 파일 검증 실패는 `hash_mismatch`, 설정 또는 레시피에서 외부 가중치를 사용하지 않으면 `disabled`다. 사용 여부만 기록된 이전 모델은 사유가 null이며, 사용 여부도 알 수 없으면 객체가 없거나 null이다. 이후 서버의 가중치 캐시를 바꾸어도 완료 모델의 기록은 바뀌지 않는다. 분할 결과의 `trainingOptions`에도 저장된 학습 설정이 있다.

`validationRecall.photo`와 `validationRecall.object`는 각각 `{hit, total, rate}`를 제공한다. 이름은 그대로지만 시험 사진이 있으면 시험 사진에서, 없으면 검증 사진에서 잰 값이다. `photo`는 불량 사진 중 정답 위치를 한 개 이상 찾은 비율이다. `object`는 전체 정답 박스 또는 영역 중 찾은 비율이다. 검출은 평가기와 같은 클래스, IoU 0.5 이상, 평가 확신도 문턱을 사용한다. 분할은 같은 클래스의 연결 영역을 IoU 0.1 이상으로 일대일 매칭한다. 분모가 0이면 `rate`는 null이다. 검출의 예전 평가에 사진 적중 수가 없으면 `photo`는 null이다. 패치 모델은 별도 평가 계약을 사용한다. 검출에서 박스 상한에 걸린 평가의 완전성은 기존 `countsComplete`를 확인한다.

현장 설정의 `fieldPendingHours`는 1~168시간, 기본 24시간이다. 부분 호환을 위해 이 필드를 생략한 PUT은 기존 기한을 유지한다. 확인 기한이 지난 표본은 `overdue_audit`, 입력 출처 미확인은 `unverifiable_inputs`로 보류한다. 현장 개방에 쓰는 `independentDefects`는 동결 이후 확인한 불량만 센다. `registeredUnits`와 `verifiedOpenedUnits`는 이 프로젝트의 등록 단위 수와 검증으로 한 번이라도 열린 단위 수다. 운영 근거 `status=open`은 통계적 개방이며 담당자 예외는 `manager_release` 또는 `unverified_pass`다. 목표 강화 후 프로젝트 상세의 담당자용 `passesBeforeTightening`은 이전 자동 합격 결정 번호를 담는다.

홈의 `passAuthority`는 `verified`, `manager_release`, `unverified_pass`로 허용 근거를 구분한다. 관리자 홈의 `latestFieldNotice.type`이 `overdue_audit`면 기한을 넘긴 표본을 확인해야 하며, `good_only_default_held`는 저장된 시작 설정이 없는 프로젝트에서 새 기본값을 적용한다는 안내다. 라인 결정과 검사 원장의 `fieldAssignment`에도 당시 허용 근거와 서버가 정한 표본 기한(유닉스 초)을 보존한다.

### 검사 실행 가속

가속 실행은 측정에만 쓴다. 폴더·실시간·라인·한 장 판정은 모두 기준 실행이 하며, 이를 바꾸는 설정이나 파일은 없다. 어느 정도의 점수 차이까지 안전한지를 실제 가속 장치에서 정한 규칙이 생기기 전에는 적용하지 않는다.

모델별 경로 `/projects/{project_id}/models/{model_id}/acceleration` 아래에 둔다. `GET`은 지원 여부(`supported`, `unsupportedReason`=`unsupported_task`·`no_onnx_graph`), 평가 사진 수와 분할(`evaluationPhotos`, `split`=`test`·`val`), 기준 실행과 장치(`referenceRuntime`=`cpu`·`cuda`, `referenceDevice`), 실행 방식별 설치 상태(`runtimes[].available`, `reason`=`not_installed`·`no_inspection_gpu`), 이전 버전이 남긴 적용 기록(`earlierApproval.runtime, checkId, appliedAt, appliedBy, reason`=`measurement_only`, 없으면 `null`), 진행 중인 확인(`running`), 최근 확인 10건(`checks`)과 이전 버전의 적용 이력(`events`)을 돌려준다. `sessionReuse`는 폴더·실시간 검사가 세션을 이어 쓰는지로 `state`는 `reused, differs, not_shown, insufficient, unchecked, checking, always_fresh`, `photos`와 `differing`은 비교한 평가 사진과 결과가 달랐던 사진 수, `defects`와 `goods`는 그중 불량과 양품 수다. 이어 쓰려면 두 조건이 모두 필요하다. 첫째, 모델 폴더의 모든 ONNX 그래프가 분기와 반복 안까지 `backend/engine/stateless_graph.py`의 표준 연산 목록에 있는 연산만 쓰고(연산자 집합 11 이상, 파일에 정의한 함수와 다른 도메인 없음), 목록에 있는 엔진이 실행해야 한다. 만족하지 않으면 `not_shown`이고 `refused`에 연산 이름(연산의 문제가 아니면 `graph` 또는 `engine`)이 들어간다. 이 규칙은 ONNX Runtime·드라이버·GPU 커널의 결함과 GPU 연산의 반올림 차이를 볼 수 없다. 연산 이름만 확인하므로 모델의 유효성 검사가 아니다. 연산자 집합의 상한, 자료형과 값 범위, ScatterND의 중복 색인, 결과가 정해지지 않은 Cast는 확인하지 않는다. 전처리·후처리 코드와 라이브러리가 그대로라는 보증도 없다. 규칙 번호는 사람이 올리고, 확인한 환경에는 실행기 버전과 장치만 들어간다. 둘째, 평가 사진 비교에서 결과가 모두 같아야 한다. 구조로 확인하지 못한 모델도 비교하며 실제 차이가 있으면 `differs`가 앞선다. 열어서 판정한 사진만 세며 불량과 양품이 한 장 이상씩 있어야 한다. 최대 100장이고 불량부터 고른다. 비교한 사진의 내용이 바뀌거나 사진이 없어지면 `insufficient`가 되고 그 뒤에 모델을 여는 검사는 사진마다 세션을 새로 연다. 이미 실행 중인 검사는 사진마다 근거가 철회되었는지(다른 결과나 거절된 연산의 기록) 확인해 다음 사진부터 새 세션을 쓴다. 평가 사진이 바뀌거나 없어진 사실은 모델을 다시 열 때(새 검사, 재시작, 다른 모델 지정, 모델 파일 변경) 안다. 읽기 권한이면 볼 수 있다.

`POST /checks` `{runtime: "tensorrt"|"openvino"}`는 운영 권한으로 동등성 확인을 시작하고 202와 보고서를 돌려준다. 서버 전체에서 하나만 돌며, 진행 중이면 409 `acceleration_check_busy`다. 보고서 `GET /checks/{id}`의 `state`는 `running, passed, refused, failed, cancelled`다. `counts`는 `compared, same, stricter, lenient, modelLenient, labelChanged, regionCountChanged, acceleratedFailed, scoreShiftExceeded`, `maxPassShift`는 합격 쪽으로 움직인 가장 큰 불량 점수 차이, `tolerance`는 0.001이다. 허용 오차는 `tolerance × max(1, |기준 점수|, |기준값|)`로 적용한다. 거절 사유 `reasons`는 `lenient_verdict`(모델만으로 합격이 된 사진 포함), `score_shift, accelerated_failed, runtime_not_used, photos_unavailable`(읽은 평가 사진 90% 미만), `no_evaluation_photos` 또는 설치·초기화 코드(`not_installed, no_inspection_gpu, initialisation_failed`)다. 엄격해진 판정, 이름표·영역 수 변화는 보고만 한다. 라인 판정이 새 세션의 첫 판정을 쓰므로 불량부터 최대 100장은 두 실행을 새로 열어 첫 판정끼리도 비교하고, 두 비교 중 나쁜 쪽으로 센다. `passed`는 이 사진들에서 거절 사유가 없었다는 뜻이며 적용 허가가 아니다. `examples`는 사진별 기준·가속 판정과 불량 점수(최대 30건, 엄격해진 사진은 모두), `reference`·`accelerated`는 한 장 처리 중앙값·95번째 백분위·추론 평균·첫 사진 준비 시간(ms), `speedup`은 중앙값 배수다. `current`는 확인 뒤 모델 파일, 실행 프로그램 버전, 장치, 판정 기준이 그대로인지 나타낸다. `POST /checks/{id}/cancel`로 멈춘다.

`PUT {runtime: null}`은 관리 권한으로 이전 버전의 적용 기록(모델 폴더의 `acceleration.json`)을 지운다. 이 파일은 판정과 판정 증거의 실행 지문(`runtime_identity`)에 영향을 주지 않는다. `runtime`에 실행 방식을 넣으면 항상 409 `measurement_only`다.

운영 모델을 지정하면 엔진이 읽을 수 있는 모델 파일 전체의 SHA-256을 프로젝트 기록(`modelFiles`)에 남긴다. 검사는 파일을 한 번 읽어 이 값과 대조한 바이트로 모델을 연다. 다르면 사진을 판정하지 않고 이유 `model_files_changed`의 재검으로 남기며, 같은 모델이라도 다시 지정할 때까지 이어진다. `GET /operations-status`의 `storageIssues`에 `model_files_changed`, `modelFilesChangedAt`에 처음 확인한 시각이 들어간다. `GET /models/{model_id}/designation-preview`는 `warning: "model_files_changed"`와 `reasonRequired: true`를 돌려주고 `alreadyDesignated`는 `false`다. 다시 지정한 이력 항목에는 바이트가 달라진 경우 `filesChanged: true`가 있다. 모델 파일을 읽을 수 없으면 지정은 409 `model_files_unreadable`로 거절하고 아무것도 남기지 않는다.

**한 번에 읽는 묶음.** 모델 파일, 판정 기준, 위치 판정이 읽는 평가 결과(`anomaly-results.json`, `segmentation-results.json`, `detection_evaluation.json` 등)는 검사 묶음이나 요청을 시작할 때 한 번만 함께 읽고, 끝날 때까지 다시 찾지 않는다. 처음 쓰는 모델을 기록한 뒤에는 저장된 값을 다시 읽어 연 모델과 비교하며, 다르면 저장된 값을 따른다. 세 번 안에 맞지 않으면 이유 `model_files_unconfirmed`의 재검이다. 사진마다 판정하기 전과 결과를 저장하기 전에 기록된 중지를 확인한다. 한 장 판정 `POST /models/{id}/predict`도 같은 질문을 하며, 중지된 모델이면 200과 `{verdict:"REVIEW", reason:"model_files_changed", prediction:null, confidence:null}`을 돌려준다. ONNX 파일이 없는 이전 분류 모델은 체크포인트의 바이트를 같은 방식으로 한 번 읽어 고정한다.

평가 결과는 지정할 때 모델과 함께 고정된다. 검출 모델의 평가가 없으면 지정할 때 만든 뒤에 해시를 계산한다. 지정한 모델을 제품에서 다시 평가해도 그 파일은 바뀌지 않고, 다른 검출 기준값의 건수는 프로젝트 기록(`modelFiles.thresholdEvaluation`)에 따로 둔다. 이 건수는 시험 사진과 검증 사진 중 불량 위치를 덜 찾은 쪽이다. 자동 합격의 저장 평가 근거로 쓰는 다른 기준값의 측정 결과는 모델 폴더의 `detection_evaluation_override.json`에 있고, 프로젝트 기록(`modelFiles.measurement`)의 해시와 같을 때만 근거가 된다. 지정하기 전에 잰 결과는 지정할 때 함께 기록한다. 파일이 다른 방법으로 바뀌면 모델 파일이 바뀐 것과 같아 다시 지정할 때까지 판정하지 않는다.

이상 영역 지도를 사진 번호로 그릴 때는 평가할 때 남긴 점수의 해시(`scoresDigest`)와 비교한다. 다르거나 읽을 수 없으면 409 `score_map_changed`와 “지도를 표시할 수 없습니다.”로 답하고 그림을 보내지 않는다. 해시가 없는 이전 평가는 처음 읽을 때 최고 점수를 확인하고 해시를 적어 둔다.

**모델 파일이 바뀌었는지 묻는 함수.** 서버 코드에서 이 질문의 답은 `backend/api/v2/model_binding.py`에만 둔다.

| 질문 | 부를 함수 | 비용 |
|---|---|---|
| 운영 모델이 지정한 그대로인가(판정할 때) | `load(project, model_id)`. 다르면 `Changed`(409)를 내고 프로젝트에 남긴다. | 부를 때마다 모델 파일 전체를 읽는다. |
| 같은 질문(화면에 보일 때) | `changed_at(state)`. 처음 확인한 시각이나 `None`을 돌려준다. | 파일을 읽지 않는다. |
| 전에 적어 둔 모델과 같은가 | 적을 때 `fingerprint(project, model_id)`, 물을 때 `matches(project, model_id, noted)` | 처음과 파일이 바뀐 뒤에만 읽는다. 그 밖에는 폴더 목록과 파일마다 속성만 확인한다. 바뀐 지 5초가 지나지 않은 파일과 Windows에서는 매번 읽는다. |
| 운영 모델이 전에 낸 합격을 지금 내보내도 되는가 | `pass_stop(state, record, current)`. `current`는 내보내기 직전에 얻은 `fingerprint(project, state["activeModelId"])`다. 내보내도 되면 `None`, 아니면 재검 사유 코드 하나를 돌려준다. | 함수는 파일을 읽지 않는다. `current`를 얻는 비용만 든다. |

네 함수는 같은 해시를 쓴다. `fingerprint`는 모델 파일이 없거나 파일 또는 그 파일까지 가는 모델 폴더 안의 폴더가 바로 가기이거나 읽는 동안 파일이 바뀌면 `None`이다. `matches`는 어느 한쪽이라도 모르면 `False`이므로 교체 중인 모델은 같은 모델로 답하지 않는다. 두 함수는 기록을 남기지 않는다. 프로젝트 없이 폴더만 있으면 `backend/engine/model_files.py`의 `fingerprint(folder)`를 쓴다. 이 파일은 표준 라이브러리만으로 불러올 수 있다. 부르는 쪽은 이유를 모두 `model_binding.REASON`(`model_files_changed`)으로 적고 문장은 각자 상황에 맞춘다. 승인한 뒤 바뀐 요청은 412, 지정한 뒤 바뀐 모델은 409다. `fingerprint`로는 사진을 합격시키지 않는다. 판정은 `load`가 돌려준 바이트로만 한다.

`pass_stop`은 `pass_stops.CONDITIONS`의 `model_files` 한 곳에서만 부르며, 저장된 합격이 나가거나 표시되는 모든 곳이 그 목록을 묻는다. 막힌 합격의 현재 판정은 `재검`이고 그때의 판정은 `recordedVerdict`에 있다. 라인의 첫 응답과 재전송도 같은 목록을 묻는다. 비교하는 값은 판정할 때 저장한 `modelId`, `modelFingerprint`, `designationRevision`이다(라인은 결정 기록, 검사 사진은 결과와 결정 기록의 `passBasis`). 나중 값으로 채우지 않는다. 사유는 다음과 같다. 사람이 내린 합격에는 묻지 않는다. 다만 라인이 같은 요청을 다시 보내 그 합격을 받으려 할 때는 묻는다(`Condition.to_line`). 모델이 판정하지 못한 사진(시간 초과 등)에는 `modelFingerprint`가 없으므로, 이때는 `designationRevision`과 그 지정에 기록된 파일로 비교한다.

| 사유 | 뜻 |
|---|---|
| `model_not_designated` | 지금 운영 모델이 아니다. |
| `model_files_changed` | 판정한 파일과 지금 파일 또는 지정 기록이 다르다. 한 번 바뀐 것이 확인되면 파일이 돌아와도 다시 지정할 때까지 이 사유다. |
| `model_files_unconfirmed` | 기록에 값이 없거나(이전 버전의 기록) 지금 모델 파일을 읽을 수 없다. |
| `redesignation_confirmation_required` | 파일은 같지만 그 뒤에 다시 지정했다. |

`current`는 `pass_stops.Stops` 하나에서 한 번 얻는다. 실시간 사본은 파일을 옮기기 직전에 새로 묻고, 판정별 복사는 공개하기 직전에 모델 파일이 그사이 바뀌었는지 확인해 바뀌었으면 다시 묻는다.

모델 패키지의 `metadata.json`에는 `acceleration: {serverRuntime, serverCheck: null, localCheckRequired: true, tolerance}`가 들어간다. 패키지의 `predict.py --check <runtime> <폴더>`는 같은 규칙(사진 10장 이상, 완화 0장, 합격 쪽 점수 이동 허용 오차 이하, 기준 실행과 가속 실행의 처리 실패 각 0장)으로 받은 컴퓨터에서 비교하고 통과하면 `runtime-check.json`에 그래프·metadata SHA-256, ONNX Runtime 버전과 실행 제공자, 장치 종류를 기록한다. `--runtime <runtime>`은 이 기록이 일치할 때만 가속 실행을 쓰며 결과에 `runtime`, 대체했으면 `runtimeFallback`(`not_installed, not_checked, check_outdated, run_failed, unsupported_task`)을 붙인다. 가속 실행이 낸 판정 JSON에는 운영 모델이라도 `trial: true`와 `trialNotice`(비운영 검사 · 현장 판정 아님)가 붙는다. 비교 보고서와 `runtime-check.json`은 판정이 아니며 `notice`(비교 측정 기록 · 현장 판정 아님)로 밝힌다.

분류 모델의 `GET /projects/{project_id}/models/{model_id}/results`는 저장된 평가가 검사와 같은 그림을 쟀다고 할 수 없을 때만 `evaluationOrientation: {status, photos, unread, canReevaluate, training?}`를 더한다. `status`가 `affected`이면 방향 정보가 정상이 아닌 평가 사진이 `photos`장 있고, `unknown`이면 `unread`장을 확인하지 못했다. 이 상태에서는 `stored_pass_facts`가 저장 평가를 없는 것으로 다루고, 판정 기준을 읽는 응답은 `stored_evaluation_required`와 `reviewAllNormal: true`를 준다. 저장된 수치는 바꾸지 않는다. 방향은 서버 시작, 프로젝트 열기와 복원, 이전 모델의 평가 뒤에 확인을 예약하고(`evaluation_orientation.schedule`), 스레드 하나가 뒤에서 사진을 읽어 모델마다 한 번 확인한 답을 작업 기록의 `evaluationOrientation`에 남긴다. 시작도 요청도 이 확인을 기다리거나 사진을 읽지 않는다. 답이 없는 동안에는 `status: "unknown"`에 `checking: true`가 붙고 모델은 아무 사진도 합격시키지 않는다. 읽은 결과는 프로젝트의 모든 모델이 확정될 때까지 사진 파일별로 `v2/photo-orientation.jsonl`에 두므로, 서버를 멈췄다 시작하거나 사진이 빠져 있어도 읽은 사진을 다시 읽지 않는다. 새 평가와 `POST /models/{id}/evaluations`의 기록에는 `readUpright: true`가 들어가며, 부분 평가가 아닌 새 기록이 있으면 평가 부분의 `status`가 `unaffected`가 되고, `training`이 없으면 `evaluationOrientation`이 없어진다. `training: {status, photos, unread}`는 학습 사진을 저장된 방향 그대로 읽은 모델(`빠른 분류`와 이전 torch 엔진)에만 있고 새로 학습할 때까지 남는다. 새 학습의 입력은 바로 선 사진이며, 학습 입력 기록과 모델에 `inputPixels: "upright"`가 들어간다. 다시 평가한 기록은 지금까지와 같이 저장 평가 기준에 쓰지 않는다.

근거로 인정하는 것은 학습할 때 기록한 SHA-256과 내용이 같은 평가 사진과 학습 사진, 그리고 그 원본으로 만든 학습용 사본뿐이다. 사본은 가린 영역을 적용한 학습이나 `inputPixels: "upright"`인 학습에만 있으며, 원본에서 다시 만든 그림과 화소를 비교한다(`inspection_region.placed`). 수치를 보이는 응답은 모두 `evaluation_orientation.required`에 묻고, 답이 있으면 저장된 수치를 현재 값으로 주지 않는다. 답의 모양은 `status`(`affected` 또는 `unknown`), `photos`, `unread`, `canReevaluate`에 `evaluatedAt`과 `reevaluatedAt`(나중의 완전한 재평가)을 더한 것이다. 학습 사진만 해당하는 모델의 수치는 검사 성능을 나타내므로 `required`에는 답이 없고, 자동 합격은 `stands`가 막는다. 그 이유는 `evaluation_orientation.training`이 답한다. `results`의 `evaluationRequired`는 `required`의 답이며, 다시 평가해 `evaluationOrientation`의 평가 부분이 없어진 뒤에도 남는다.

| 응답 | 근거가 없을 때 |
| --- | --- |
| `GET /models/{id}/designation-preview` | `warning: "evaluation_not_upright"`, `candidateReevaluation`과 `currentReevaluation`. 해당 모델의 건수는 없다. 학습 사진이 이유이면 `candidateTrainingOrientation`과 `currentTrainingOrientation` |
| `GET /models/{id}/routing-forecast` | `evaluationOrientation`. `evaluation`, `daily`, `stored`에서 나온 값은 없다. 학습 사진이 이유이면 `trainingOrientation`이 있고 `stored`는 없으며 `fastest`는 비어 있다 |
| `GET /models/{id}/evaluation-charts` | `previewUnavailable: "evaluation_not_upright"`, `evaluationOrientation`, `preview: null` |
| `GET /models` | 항목의 `evaluationRequired`. `metrics`에는 `total`만 있다 |
| 모델 보고서 | 첫 표에 `다시 평가 필요`와 이유. 저장된 수치는 `이전 평가 기록 · 현재 검사 성능 아님` 표에만 둔다 |

### 평가가 읽은 모델 파일

저장 평가는 그 평가가 읽은 모델 파일에만 쓴다. 묻는 곳은 `model_binding.evaluation_files` 하나이고, 비교 표, 지정 창과 지정, 자동 합격의 근거(`designation.stored_pass_facts`)가 이 답을 쓴다. 답이 `same`이 아니면 자동 합격의 근거가 없다.

`GET /models/{id}/designation-preview`의 `candidateEvaluationFiles`와 `GET /models/{id}/results`의 `evaluationFiles`는 지금의 파일로 한 평가임을 확인했으면 없다. `status`는 `other`(다른 파일의 평가), `unrecorded`(기록 없음), `noted`(이전 버전의 모델: 이 버전을 처음 시작할 때의 파일을 기록했고 평가할 때의 파일은 모른다)이다. `reevaluatedAt`은 지금 파일로 한 완전한 재평가의 시각이다. `other`와 `unrecorded`는 `reevaluatedAt`이 없으면 다른 경고가 없을 때 `warning: "evaluation_other_files"`, `"evaluation_files_unrecorded"`가 되고 사유가 필요하다. 창을 연 뒤에 파일이 바뀌었으면 지정을 409 `designation_changed`로 거절한다.

### 지정할 모델이 놓친 불량

`designation.known_misses`가 지정 창이 보이는 놓친 불량을 모두 세고, 하나라도 있으면 사유가 필요하다. 학습 뒤에 저장한 결과(`evaluations`의 다시 평가, `comparisonScores`의 모델 비교)는 `later_results.misses`가 지금의 이름표와 검사 영역으로 다시 센다. 가장 새것만이 아니라 모든 결과를 읽고, 놓친 불량이 있으면 종류마다 가장 많은 결과 하나를 `candidateLaterResults`에 준다. 그 뒤에 양품으로 바로잡은 사진은 세지 않는다. 다른 검사 영역으로 한 결과는 읽지 않는다. 사진이나 입력 기록이 없으면 기록된 대로 센다.

### 검사할 수 없는 모델

`localization_gate.inspection_refusal`이 "이 모델로 검사할 수 있는가"의 답 하나다. 검출·분할 모델의 저장된 평가만 보고 `{reason, message}` 또는 null을 돌려준다. `few_located`(검증에 표시한 불량 위치의 10% 이하만 찾음), `few_photos`(불량 사진 가운데 위치를 하나라도 찾은 사진이 70% 미만), `box_limit`(박스 한도를 넘어 재지 못함)이다. 같은 답이 `GET /models/{id}/results`, `GET /models`의 각 항목, `GET /models/{id}/designation-preview`에 `inspectionRefusal`로 나온다. 결과 확인, 폴더 검사와 실시간 검사의 시작 화면, 첫 화면의 다음 할 일이 이 답을 쓴다.

`PUT /models/{id}/active`는 이 답이 있으면 사유와 관계없이 409 `model_may_not_inspect`로 거절한다(`details.reason`). 이전 운영 모델로 되돌리는 요청도 같다. 승인된 사전 학습 파일이 없으면 `pretrained_required`가 먼저다. 이미 운영 중인 모델의 지정은 거두지 않는다. 모델 목록은 저장된 파일만 읽으므로, 지금의 판정 기준으로 저장한 평가가 없으면 null이다. 검사 접수 API는 이 답을 묻지 않는다.

자동 합격의 문(`localization_gate.policy`)도 이 답을 묻는다. 지금의 판정 기준에서 답이 있거나 그 기준의 평가를 만들 수 없으면 사유는 `insufficient_localization`이고, 현장 근거로 풀리지 않는다. 검출은 그 기준으로 한 평가를 읽고, 분할은 저장된 평가에서 확신도가 기준 이상인 영역만 찾은 것으로 센다(`located_at`, `validationRecall`도 같다). 이전 버전에서 시작한 검사와 남긴 기록의 설정에도 이 답을 다시 묻는다(`with_refusal`).

`POST /models/{id}/predict`는 폴더 검사와 같은 문을 지난다. 모델이 합격으로 본 사진이 저장 평가 기준이나 검사 영역에서 보류되면 REVIEW이고 `reason`이 `pass_candidate_held`, `inspection_region_changed`, `trial_run`(운영 모델이 아님) 가운데 하나다. 문자 읽기와 화질 개선은 부품을 합격시키지 않으므로 해당하지 않는다.

### 모델이 본 곳과 사진의 내용

지도는 답을 낼 때 기록한 모델 파일로만 만든다. 검사는 `load`가 돌려준 `digest`를 사진 기록의 `mapModel`에, 평가와 재평가는 `modelFiles`에 남긴다. 조회할 때 `matches`로 비교하며 다르면 `reasonCode: "model_files_changed"`, 기록이 없으면 `"unrecorded"`다. 저장 평가에 기록이 없거나 파일이 바뀌었으면, 지금 파일로 잰 완전한 재평가가 같은 영역에서 같은 답을 낸 사진만 지도를 만들고 답이 다르면 `"answer_changed"`다.

지도, 바탕 그림, 확대 조각, 화소 블록은 만든 사진의 SHA-256을 `X-Photo-Content` 머리글에 싣고, 설명과 보기 응답에는 `photoContent`가 있다. 주소에 `?content=<sha256>`을 붙이면 그 내용일 때만 답하고 아니면 409 `photo_changed`다. 붙이지 않은 주소는 `no-cache`로 답한다. 화면은 사진과 지도의 `photoContent`가 다르면 겹치지 않는다.
