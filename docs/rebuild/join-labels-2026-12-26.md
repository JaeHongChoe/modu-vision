# 이름표 네 작업을 합친 결과 · 2026-12-26

처음 기준은 `221e94787`이고 마지막에 `2439bcaae`까지 합쳤다. 분류에서 양품의 옛 이름을 불량이 다시 쓰면 그 이름으로 합격할 수 없다. 학습 때 놓친 불량은 사진을 지우거나 이름표를 바꿔도 비교에 남는다. 줄인 사진에서 불량 없음을 한 번 누르면 다시 묻는다. 질문이 나온 지 1초가 지난 뒤 별도로 누른 답은 유효하다.

## 합친 순서와 충돌

|순서|받은 끝|병합|결정|
|---|---|---|---|
|이름표 확인 요청|665c57706|de31598c0|아래 여덟 파일을 처리했다.|
|이름표 가져오기와 내보내기|24f9bb8bd|6f7deda8b|실제 충돌은 웹의 generated.ts 한 파일이다. 기존 불량을 덮어쓸 수 없는 시험은 이 작업의 기댓값을 썼다.|
|분류와 되돌리기|0fdf5cb0d|d4fb223ea|두 형식 파일만 충돌했다.|
|박스와 영역 편집|c9156d160|71e4bb697|충돌이 없었다. 사전 박스 작업도 이 안에 있다.|
|공통 기준 갱신|2439bcaae|10553588b|양품 지정 해제와 모델 비교를 아래와 같이 합쳤다.|

- `automatic_training.py`는 고정한 자료의 `APPLIED`를 읽는다. 옮겨 둔 놓침 사진을 뺀 다음 시험용 사진이 없으면 검증용을 쓴다.
- `routes.py`는 탐색에서 다시 학습할 때 놓침을 먼저 분리하고 `inspection_region.training_state`로 그때의 영역을 복원한다. 새 학습은 `trainable` 뒤에 분할한다. 두 경로 모두 `freeze` 직전에 놓침을 기록에 다시 넣는다. 실제 학습 폴더에는 넣지 않는다.
- `review_queue.py`는 양쪽의 가져올 모듈을 보존했다. 기존 확인 대상자 조건과 판정 처리는 기준 쪽을 그대로 두고, 열린 이름표 요청을 목록에 넣고 처리하는 부분만 합쳤다.
- `tool_help.py`의 `review_action`은 기준 쪽 설명을 유지하고 요청과 목록 두 도구를 더했다. 자동 병합된 `runtime.py`에서도 이름표 대신 확정과 두 번째 사람 대신 판정이 각각 거절된다.
- `api-v2.md`는 기준의 두 사람 설정 설명에 요청·놓침·이름표 변경 기록 설명을 이어 붙였다.
- 나머지 세 파일 `assistant-coverage.md`, `apiTypes.ts`, `generated.ts`는 개발 서버의 생성 결과를 사용했다.

## 마지막 기준 변경

`2439bcaae`를 받아 세 곳의 충돌을 다음과 같이 처리했다.

- `photo_pages.replace`에서 프로젝트와 상태를 `insert_jobs`에 넘겨 놓친 불량을 기록한다. 이어 `write_metadata`에 `first`를 넘겨 처음 옮기는 자료인지 구별한다. 처음이 아니면 학습한 프로젝트에서 목록에도 사진에도 남지 않은 양품의 지정을 끝낸다.
- `routes._reevaluate`는 현재 이름표와 다시 평가할 사진의 이름표를 모두 담고 양품을 다시 지정해야 하는지도 담는다. 모델의 양품이 맞지 않으면 순위를 매기지 않는다. 놓침 수와 사진, 읽지 못한 수를 남기고 원래 학습 자료도 다시 읽는다.
- `training_options._score`는 두 경로 모두 학습 시점의 이름표로 비교한다. 저장한 답은 `_good_role`의 `one`과 `own`을 쓴다. 양품을 다시 물었거나 양품 종류가 하나가 아니면 사람에게 보낸다. 모델이 배운 양품이 아니어도 자동 합격하지 않는다. 옛 이름이 양품 자리를 차지할 수 있는지 살필 때만 넓게 비교하며 지금도 양품인지 판단하는 비교는 그대로다.

기존 사진의 이름표를 바꾸거나 떼는 경로는 모두 `write_metadata`에 이른다. `store.transaction`은 성공하면 `store.write_state`를 부르고 이 함수가 `photo_pages.replace`를 부른다.

|경로|저장까지 거치는 곳|
|---|---|
|이름표 가져오기|기존 사진에 붙일 때 `label_pairing.attach`와 분류의 `_relabel`에서 `write_state`를 쓴다. 새 사진만 추가하는 `photo_pages.append`는 기존 이름표에서 사진을 빼지 않는다.|
|분류 이동과 되돌리기|이동은 `moves.apply`, 되돌리기는 `label_undo`에서 각각 `write_state`를 부른다. 지정이 끝난 뒤 이름표만 되돌려도 양품이 되지 않는다.|
|이름표 요청|확정은 `field_reviews.transaction`, 철회는 `store.transaction`을 거친다.|
|사전 박스 채택|`prelabel`에서 `photo_pages.replace`를 직접 부른다.|
|이름 변경과 삭제|이름 변경은 `_commit_photos`를 거쳐, 삭제는 직접 `write_state`를 부른다. 양품 지정이 끝나는 조건은 새 기준을 따랐다.|

## 이름표가 들어오는 곳

|경로|양품의 옛 이름을 처리하는 곳과 시험|
|---|---|
|새 이름, 이름 변경, 일반 가져오기, 사진 한 장, 여러 장, 폴더 다시 읽기|기준의 `label_taken`과 `label_by_photo`를 유지했다. `test_earlier_good_name_by_a_photo_2026_12_26.py`의 여섯 경로는 Fine을 정상으로 바꾸고 Fine과 FINE을 불량으로 붙인다. 업로드·폴더·실시간·한 장에서 모델의 답을 확인한다.|
|도우미가 사진 정리|기존 정리 경로와 승인 전 미리보기 조건을 유지했다.|
|이름표 파일로 새 사진 추가, 기존 사진에 붙이기|새 사진은 `_import`, 기존 사진은 `label_pairing._relabel`이 이름을 등록한다. `test_exchange_expires_an_earlier_name_when_it_becomes_a_defect`가 두 표기와 네 판정 경로를 확인한다. 미리보기에서 모르는 종류는 연결을 정해야 한다. 같은 사진에는 기본값으로 이름표를 붙일 수 있고 이미 있는 사진 수와 붙인 수를 구분한다.|
|가져온 제안 채택|확인 전 `pendingLabel`은 분류의 정답이 아니다. 위 시험의 pending은 그 이름이 제안인 동안 옛 이름을 유지하고 사람이 채택할 때 끝나는지 확인한다. 박스·영역 제안은 분류의 양품을 지정할 수 없다.|
|분류 화면의 이동과 되돌리기|이동은 `moves.apply`, 되돌리기는 `label_undo`에서 사진 이름을 확인한다. 이름을 바꾼 뒤에는 현재 이름을 따른다. 지운 이름은 되돌릴 수 없고 변경된 사진 목록에 든다. `test_a_board_undo_cannot_reinstate_the_old_good_role`, `test_a_deleted_good_label_is_not_an_undo_target`이 확인한다.|
|확인 요청, 확정, 철회|없는 종류는 요청 단계에서 거절한다. 확정 직전에도 종류가 남았는지 확인한 뒤 `store.move_photo`를 쓴다. 분류 요청을 철회하면 원래 이름 그대로다. 표시 복원은 박스와 영역의 수정 요청에만 있다. `test_a_request_can_only_use_a_label_in_the_catalogue_and_never_restores_an_alias` 두 경우와 기존 표시 복원 시험이 확인한다.|
|놓친 불량의 복사본|가져온 이름을 기록된 불량으로 교체한 뒤에도 새 이름이면 `label_taken`을 부른다. `test_new_copy_which_gets_a_recorded_defect_label_expires_the_good_alias`가 두 표기를 다룬다.|

### 함께 고친 부분

- `529125678`에서 두 번째 기준값으로 평가하는 시험에 프로젝트 정보와 실제 평가 저장 메서드를 갖춘 검출기를 썼다. 첫 놓침이 지워지지 않는다는 검사는 유지했다.
- `f87690788`에서 서버 폴더를 연 채로 `run`이 끝난 직후에 폴더를 기록한다. 프로젝트 잠금은 풀렸고 폴더 사용권은 남아 있다. 두 번째 저장이 실패해도 사진을 추가했다면 기록하고, 오류를 돌려줄 때 사용권을 정리한다. `test_start_folders_2026_12_24.py`에서 두 번째 저장 실패와 재시도, 동시에 시작하는 검사와 잠금 순서를 확인했다. 기준의 `record_import`는 이미 작업 조회를 포함한 바깥 try에서 파일·데이터베이스 오류를 기록한다. 등록부가 30초 넘게 잠겨 있으면 기록하지 못할 수 있다.
- `d2fa64ed8`에서 이름 변경만 거절하던 코드를 없앴다. 바뀐 시험은 이름 변경 성공, 양품 이름 목록, 불량 여부, 양품 재확인 번호를 검사한다. 양품 OK를 정상으로 바꾸고 NG를 OK로 바꿔도 놓친 불량이 그대로다. 반대로 NG를 흠집으로 바꾼 뒤 양품이 NG를 쓰고 사진을 지워도 놓침은 흠집이다. 두 경우는 `test_missed_evidence.py` 끝에 있다.
- 같은 변경에서 저장된 예측을 현재 이름표로 다시 평가할 때도 양품이 있는 프로젝트에서 양품 클래스가 0개 또는 2개면 재검으로 남긴다. `test_join_labels_2026_12_26.py`는 이 두 경우와 검사용 영역을 고정한 자료에서 시험 몫에 놓침만 있는 경우를 다룬다.
- 학습 기록 안의 바뀐 결과는 카탈로그 저장과 같은 트랜잭션에서 읽는다. 저장된 결과와 외부 평가 파일이 그대로면 재검사를 건너뛰며 원본이 있으면 다시 복사하지 않는다. 30초는 다른 쓰기 작업이 잠금을 기다리는 시간이다. 오래된 자료를 처음 읽을 때 여러 원본의 복사가 이를 넘지 않는다고 보장하지 않는다. 도우미 카드는 옛 카탈로그를 메모리에 구성할 때도 원본을 복사하거나 놓침을 저장하지 않는다. 미리보기 시험은 원본 보존을 호출하면 실패하도록 했다.
- `94f092a87`은 되돌리기 때 사진이 가져오는 이름을 확인한다. 확대 화면의 되돌리기 동작은 사진 번호와 변경 번호로 구분한다.
- `b90e60389`와 `831021b57`은 두 편집기에서 `values(1)`을 직접 읽는다. 원본 미수신 표시가 없고 실제로 100% 이상에서 본 면적이 있어야 한다. 앞 사진에서 이어진 확대 화면의 일부만 보았다면 다시 묻는다. 배율은 도구 막대와 같이 내린다. 원본을 늦춘 상태에서 100%로 맞추고 눌러도 질문이 뜨는지 두 창 크기에서 확인한다. 사진 표시 0.4초, 질문 표시 1초와 별도 누름을 구분한다. 팀 시험의 삭제 뒤 누름은 0.5초를 기다리고 바뀐 사진 직후의 누름 시험은 화면이 열린 뒤 50밀리초로 맞췄다.

## 관리 화면에서 구분할 저장 위치

새 영구 파일이나 최상위 폴더는 없다. 다음 여섯 표를 프로젝트의 기존 `v2/catalog.sqlite`에 필요할 때 만든다.

|새 표|무엇을 두는가|
|---|---|
|`label_requests`|사진별 요청 내용과 제안, 바꾸기 전 표시, 처리 상태와 이력을 둔다. 사진으로 찾는 색인은 `label_requests_photo`다.|
|`missed_truths`|놓쳤을 때의 이름표와 표시를 내용의 해시별로 한 번 보관한다.|
|`missed_defects`|놓친 사진과 결과의 출처, 모델, 당시 정답과 나중에 합의한 변경을 순서대로 덧붙인다. 위 두 표의 `_update`, `_delete` 트리거가 수정과 삭제를 막는다.|
|`missed_scans`|읽은 결과의 식별값과 다시 살펴볼 필요를 작업별로 둔다.|
|`label_order`|분류 칸이 나올 차례와 이름을 둔다.|
|`label_undo`|옮긴 사람과 시각, 사진과 수정 번호, 원래 파일 이름·종류·확인 상태를 둔다. 다음 이동 때 24시간이 지난 행을 정리한다.|

기존 위치에서 달라진 내용도 적는다.

- `meta`에 열린 요청의 참조와 이름 변경 순서를, `photos`에 사진별 정정 내역·가져온 제안·표시 정보를, `jobs`에 학습에서 빠진 놓침 수와 비교 기록·가져오기 결과를 둔다.
- `v2/originals/<해시 첫 두 자리>/<해시>`에 놓친 사진의 원본을 남긴다. 살아 있는 기록이 가리키는 원본은 정리 대상에서 뺀다.
- `v2/manifests/<해시>/manifest.json`이 비교용 놓침과 원본을 읽을 수 있는지 기록한다. 그 아래 학습용 `photos/`와 `photos/.class-names.json`은 비교만 할 사진을 학습에 넣지 않는다.
- `v2/photos/<종류 폴더>/`와 `v2/unlabeled/` 사이에서 사진을 옮기거나 되돌린다. `v2/pending-move.tmp`에 쓴 뒤 `v2/pending-move.json`으로 바꿔 중단된 이동을 복구한다.
- `v2/label-staging/<키>/`에는 업로드한 자료를 번호 파일로 보관한다. `paths.json`은 원래 경로 목록이고 `review-<키>`는 확인한 미리보기의 표식이다. 완성 전에는 임시 폴더의 `files/`에 쓴다.
- 내보내는 압축 파일 안의 `photos.json`은 사진 해시와 빈 표시의 확인 여부, 표시한 사람과 시각을 보존한다. 기존 검출 결과 `detection_evaluation.json`, `detection_evaluation_override.json`은 덮어쓰기 전에 읽어 놓침을 기록한다.
- 브라우저에서 사람과 프로젝트를 구별해 `mv-box-keep:`에 사진별 박스 복구 내용, `mv-box-gone:`에 정리 시점의 기준, `mv-label-box-shape:`에 박스 모양, `mv-label-brush-size:`에 브러시 크기를 둔다.

## 화면을 직접 본 결과

개발 서버의 임시 팀 프로젝트에서 만든 시험 사진을 사용했다. 1366×768과 1920×1080에서 원래 크기로 확인했다. 화면 파일은 저장소 밖에 뒀다.

- 빈 분류 화면은 두 크기 모두 폴더 예시와 두 가져오기 단추가 한 화면에 든다. 사진을 채우면 두 종류와 미분류가 6장씩, 전체 18장 중 학습 가능 12장이다. 작은 창에서 둘째 칸 아래는 내려 봐야 한다. 양품 설정과 다음 단계 단추는 따로 보인다.
- 가져오기 창은 네 형식과 확인 전·확인 후의 차이를 보여 준다. 처음에는 확인 전이 선택되고 파일을 고르기 전까지 미리보기가 꺼져 있다.
- 박스와 영역 모두 6장 중 첫 사진이 크게 보인다. 확인 전 표시와 불량 없음 단추가 보이고, 작은 창에서는 영역 도구가 두 줄이 되며 아래쪽 안내는 내려서 읽는다. 큰 창에서는 두 편집기 모두 확인 0/6과 초안 상태도 보인다.
- 요청 목록은 변경 확인 1건과 일반 확인 6건을 구별한다. 합계 7건과 요청 이유, 맡고 확인하는 단추가 두 창 모두 겹치지 않는다.

## 자동으로 합쳐진 파일을 읽은 범위

각 병합에서 공통 조상과 두 부모를 비교한 뒤, 양쪽이 바꾼 경로와 자동 병합이 표시된 경로를 모았다. 충돌 파일을 뺀 다음 아래 각 파일을 병합 결과에서 처음부터 끝까지 읽어 두 부모의 줄과 대조하는 스크립트를 썼다. 직접 읽은 부분은 호출과 저장 경로, 양쪽이 바꾼 함수와 주변 조건, 화면 연결과 시험이다. 생성 파일을 포함해 모든 줄을 눈으로 다시 읽었다는 뜻은 아니다.

**1차, 41개**

- `backend/api/v2/`의 `__init__.py` `access.py` `approval_revision.py` `designation.py` `detection.py` `inspection_region.py` `model_manifests.py` `patch_family.py` `photo_pages.py` `prelabel.py` `response_models.py` `review_claims.py` `segmentation.py` `store.py` `training_options.py`
- `backend/assistant/`의 `approval_labels.py` `route_policy.py` `runtime.py`
- `backend/engine/`의 `getitune_detection.py`
- `backend/`의 `main.py` `team_restore.py`
- `backend/tests/`의 `test_crosscheck_review_guard_2026_12_20.py`
- `docs/manual/`의 `quality.md`
- `web/e2e-http/`의 `journey.spec.ts`
- `web/e2e/`의 `review-steady.spec.ts`
- `web/src/api/fake/`의 `index.ts`
- `web/src/api/`의 `hooks.ts`
- `web/src/api/http/`의 `adapter.test.ts` `evaluationHttp.ts` `index.ts` `mapping.ts` `serverTypes.ts` `siteHttp.ts`
- `web/src/api/`의 `projectAccess.ts` `types.ts`
- `web/src/`의 `messages.access.ts` `messages.review.ts`
- `web/src/screens/access/`의 `ProjectRoute.tsx` `TodayQueue.tsx`
- `web/src/screens/result/`의 `AnomalyReview.tsx`
- `web/src/styles/`의 `access.css`

**2차, 10개**

- `backend/api/v2/`의 `access.py` `label_exchange.py` `review_claims.py` `review_queue.py` `routes.py`
- `backend/assistant/`의 `approval_labels.py`
- `backend/tests/`의 `test_api_v2_label_exchange.py`
- `docs/rebuild/`의 `api-v2.md`
- `src/renderer/services/generated/`의 `apiTypes.ts`
- `web/src/api/http/`의 `siteHttp.ts`

**3차, 8개**

- `backend/api/v2/`의 `__init__.py` `photo_pages.py` `routes.py`
- `web/src/api/http/`의 `index.ts` `mapping.ts` `serverTypes.ts`
- `web/src/api/`의 `types.ts`
- `web/src/styles/`의 `data.css`

**4차, 13개**

- `backend/api/v2/`의 `detection.py`
- `src/renderer/services/generated/`의 `apiTypes.ts`
- `web/e2e-http/`의 `journey.spec.ts`
- `web/e2e/`의 `adopt.spec.ts` `apply.spec.ts`
- `web/src/api/`의 `generated.ts` `hooks.ts`
- `web/src/api/http/`의 `index.ts`
- `web/src/api/`의 `types.ts`
- `web/src/screens/`의 `StartScreen.tsx`
- `web/src/screens/access/`의 `ReviewAssignment.tsx`
- `web/src/screens/data/`의 `DetectionEditor.tsx` `SegmentationEditor.tsx`

**공통 기준 갱신, 16개**

- `backend/api/v2/`의 `access.py` `designation.py` `inspection_region.py` `review_claims.py` `review_queue.py` `store.py`
- `docs/manual/quality.md` `docs/rebuild/api-v2.md` `src/renderer/services/generated/apiTypes.ts`
- `web/e2e/adopt.spec.ts` `web/src/api/fake/index.ts` `web/src/api/generated.ts` `web/src/api/http/index.ts` `web/src/messages.review.ts`
- `web/src/screens/access/`의 `ProjectRoute.tsx`와 `ReviewAssignment.tsx`

마지막 병합에서 두 사람이 판정하는 처리는 새 기준 그대로다. 판정 되돌리기와 이름표 변경 요청은 목록에서 서로 다른 항목이고, 담당자가 확정할 때에도 따로 처리한다. 이름표 확인 요청이 있을 때 편집 사진과 담당자가 일치하는지 검사하는 조건과, 두 번째 판정의 순서를 검사하는 조건이 함께 남았다.

특히 원본을 보존하는 시점, 표시를 고치는 중인 사진의 고정 정답, 기존 판정 권한, 도우미 요청 거절, 서버 응답에서 화면까지의 요청 수와 종류 순서, 확대 화면 단추의 `aim`과 `onAction`, 저장 거절 후 다시 열린 사진의 시간을 따라갔다. 앞 사진에서 누른 단축키가 다음 사진에 적용되지 않도록 한 조건도 확인했다.

## 다음 병합에서 할 일

- `fx-secondlabel-1`과 함께 내보낸다. 이미 있는 사진에 확인한 이름표를 가져와도 가져온 사람의 확인 건수로 세지 않는다는 안내는 S193의 집계와 함께 성립한다. `label_quality.py`, 모델 보고서와 `report_tables.py`, 세 곳의 `needs_label` 작업 종류를 확인한다. 열려 있는 요청을 `label_undo`의 `refuse_open`과 `smartlabel.infer`의 잠금 안에서 막는다. `marksHeld`, C, Shift+N, 확인 단추와 캔버스 누름, 저장 후 `putSaved`를 함께 살린다. S286·S355를 여기서 처리하지 않았다.
- `fx-lowwindow-1`에서 `QUESTION_READ_MS`를 옮기면 가져오는 곳과 시험도 바꾼다.
- `fx-stagepages-1`이 확대 화면을 바꿀 때 필요한 배율과 실제 본 면적을 확인한다. 원본을 기다리는 경우와 일부만 보이며 열린 사진의 시험을 유지한다.
- `rc-astra-1`의 AD9 예상 실패와 두 판정 거절 조건을 함께 확인한다. 일부만 가져온 오류의 `label_import_incomplete`, 도우미 이력과 설명을 함께 이으며 거절된 카드의 승인 단추는 비활성으로 남긴다.
- `rc-explain-1`에서 이름표와 놓친 불량에 관한 안내 문구를 맞춘다.
- `ds-simple-1`에서 큰 이동의 되돌리기 막대와 양품 확인 질문이 겹치지 않는지 1366×768에서 본다.
- `fx-sitetime-1`에서 `useBoxEdits.ts`의 `clockText`와 양쪽 가져오기를 남긴다. 편집기 변경과 겹치면 세 곳의 `renewed`, `statesRef`를 통한 `setStatus`, `statusFor`의 `reverse()`를 지킨다.
- 다음 사진 목록을 쉬지 않고 다시 요청하는 S350, 보조 엔진의 쓰기 대기 R156과 실제 장치에서 버린 박스 수 확인은 별도 작업이다.

## 실행 기록

개발 서버의 `mvr`에서 한 번에 한 묶음, 최대 네 프로세스로 실행했다. 첫 실행은 한 프로세스였고, 이후 개발 중의 반복 시험은 `MV_TEST_ONE_API_DESCRIPTION=1`로 같은 프로세스에서 API 설명을 재사용했다. 전체 검증은 통합 때 따로 한다. 아래 파일 목록은 `backend/tests/test_`와 `.py`를 생략했다. 결과를 합산하면 재실행이 중복된다.

1. 1차 병합 뒤 `mvr`은 통과 415, 건너뜀 0, 실패 3이었다. 먼저 시도한 `-n`은 설치되어 있지 않아 수집 전에 끝났다. 실행 파일은 v2_model_manifests, inspection_region, assistant_photo_edits, assistant_job_preview, assistant_operation_preview, api_v2_label_exchange, label_requests, missed_evidence, crosscheck_labelask_2026_12_22, crosscheck_review_guard_2026_12_20, earlier_good_name_by_a_photo_2026_12_26, api_v2, acceptance_object_ids였다.

```text
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_second_cutoff_does_not_erase_the_first_miss
backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_defect_label_that_takes_an_earlier_name_of_the_good_label_is_no_good_label[renamed-Fine]
backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_defect_label_that_takes_an_earlier_name_of_the_good_label_is_no_good_label[renamed-FINE]
```

2. 위 세 건과 새 사례를 `mvr`에서 `-p no:mv_free_apps`로 다시 실행했다. 처음 실패한 세 건은 수정 후 통과했다. 전체 통과 18, 건너뜀 0, 실패 3이었다. 실패는 새 시험에서 시험용 사진을 고정하지 않아 검증용으로 남은 경우와, 양품에서 떼지 않은 다른 옛 이름까지 사라진다고 예상한 경우다. 자료를 먼저 고정하고 관련 없는 옛 이름은 남긴 뒤 다음 묶음에서 다시 확인했다.

```text
backend/tests/test_join_labels_2026_12_26.py::test_a_frozen_region_survives_when_the_only_test_photo_is_a_carried_miss
backend/tests/test_join_labels_2026_12_26.py::test_a_request_can_only_use_a_label_in_the_catalogue_and_never_restores_an_alias[False]
backend/tests/test_join_labels_2026_12_26.py::test_a_request_can_only_use_a_label_in_the_catalogue_and_never_restores_an_alias[True]
```

3. 2차 병합과 수정 뒤 `mvr`은 통과 476(86, 120, 108, 162), 건너뜀 0, 실패 0이었다. 실행 파일은 api_v2_label_exchange, v2_label_import_duplicates, v2_label_import_matching, assistant_job_preview, v2_label_io_round_trip, assistant_photo_edits, assistant_operation_preview, start_folders_2026_12_24, assistant_data_boundary, crosscheck_labelask_2026_12_22, join_labels_2026_12_26, label_requests, missed_evidence, crosscheck_review_guard_2026_12_20, v2_model_manifests였다.
4. 3차 병합과 수정 뒤 `mvr`은 통과 274(82, 88, 44, 60), 건너뜀 0, 실패 0이었다. 실행 파일은 class_board_2026_12_24, api_v2_label_exchange, assistant_operation_preview, join_labels_2026_12_26, assistant_photo_edits, assistant_job_preview, v2_model_manifests, crosscheck_review_guard_2026_12_20, label_requests, v2_label_import_duplicates였다.
5. 4차 병합과 수정 뒤 `mvr`은 통과 280(86, 60, 23, 111), 건너뜀 1, 예상 실패 3, 그 밖의 실패 0이었다. 실행 파일은 model_without_the_good_class_2026_12_26, assistant_job_preview, api_v2_label_drafts, earlier_good_name_by_a_photo_2026_12_26, api_v2_smartlabel, join_labels_2026_12_26, review_security_third*, team_assistant, allowed_folders, api_v2_prelabel, assistant_photo_edits였다. 이 중 공개 실행에서 뺀 7개 파일은 통과 23, 예상 실패 3이었다.
6. `mvr`에서 `generate_api_types.py`, `generate_web_api_types.py`, `generate_assistant_coverage.py`로 다시 만든 결과에 차이가 없었다. 세 가지 `--check`도 모두 통과했다.
7. `mvr`에서 `count-marks.py`로 기준부터 바뀐 시험을 살폈다. 파이썬의 예상 실패나 건너뜀 표시는 늘거나 줄지 않았다. 웹 표시는 `assist` 1개, `journey` 2개, `label-timing` 1개로 기준과 같았다. 별도 환경 변수가 없을 때만 빠지는 웹 파일은 7개였다.

### 웹과 화면 시험

- `mvg web 51882014124`는 형식 검사에서 `label-confirm.spec.ts`와 `useReducedPhoto.tsx`의 줄바꿈 때문에 멈췄다. 개발 서버에서 정리한 뒤 `mvg web 51883077976`에서 타입, 린트, 단위 시험, 빌드가 모두 통과했다. 이 실행의 출력에는 단위 시험 수가 없다.
- `mvr`의 `e2e-http/label-confirm.spec.ts`는 통과 49, 건너뜀 0, 실패 0이었다. 원본을 늦춘 경우도 두 창 크기 모두 통과했다.
- `mvr`의 임시 팀 화면 시험 두 번은 각각 통과 1, 건너뜀 0, 실패 0이었다. 두 편집기 모두 사진을 못 받았을 때 가운데에 다시 불러오는 단추와 설명이 보였고, 불량 없음 단추는 두 창 크기에서 모두 비활성이었다.
- `mvg team 51883484520`은 통과 7, 건너뜀 0, 실패 1이었다. `label-correction.spec.ts`의 **박스 고치기 요청: 다른 사람이 편집기에서 고쳐 확정하고, 혼자서는 놓친 불량의 박스를 모두 지울 수 없다**에서 초점만 간 박스를 지우려 했다. `cf6db15c7`에서 직접 고르고 지우도록 했다. 같은 다섯 파일 `label-correction`, `class-board`, `label-confirmation`, `label-claim`, `label-quality`를 다시 돌린 `mvg team 51884670166`은 통과 8, 건너뜀 0, 실패 0이었다.
- `mvg browser 51884091077`은 통과 129, 건너뜀 0, 실패 1이었다. `apply.spec.ts`의 **불량 없음으로 저장하고, 저장하지 않은 변경은 사진을 옮길 때 저장한다**에서 시험용 그림을 원본 크기로 보지 못했다. `e6de448d7`은 첫 누름에 확인 수가 그대로인지 검사하고 질문을 읽은 뒤 다시 누른다.
- 같은 15개 파일 `adopt`, `apply`, `assist`, `data-ux`, `editor-history`, `editor-input`, `editor-layout`, `exchange`, `label-confirmation`, `label-drafts`, `label-quality`, `oriented`, `prelabel`, `relabel-good`, `review-steady`를 다시 실행한 `mvg browser 51886402279`는 통과 130, 건너뜀 0, 실패 0이었다. 분류 칸 전용 시험은 실제 서버와 팀 화면에 있다.
- `mvg assistant 51885334065`는 통과 46, 건너뜀 0, 실패 0이었다.

### 실제 서버와 연결한 화면

`mvr`에서 journey, result-correction, label-confirmation, oriented, prelabel, exchange, label-io, class-board, proposal-boxes, label-box-arrival, editor-history, label-tools, assist, assist-orders, label-drafts, label-quality, label-timing, missed-counts, data-readiness, photo-import-checks, photo-work의 21개 파일을 실행했다. 통과 262, 건너뜀 4, 실패 7이었다. 건너뛴 네 건은 실제 보조 도구를 쓰는 `assist.spec.ts`다. 다음은 처음 실패한 시험 제목이다.

```text
class-board.spec.ts:418:5 › 1920x1080 › 이어 갈 사진이 없어 머문 마지막 사진의 이름표는 다른 숫자 키로 바뀌지 않는다
editor-history.spec.ts:305:3 › detection 편집기의 현재 사진은 검수 완료와 다른 표시를 쓴다
label-box-arrival.spec.ts:353:3 › 1366x768 › 박스: 불러오는 사진 위에서는 십자 표시가 아니고, 끈 것을 받지 않은 이유를 확인할 때까지 다른 사진에서도 말한다
label-box-arrival.spec.ts:399:3 › 1366x768 › 편집 칸을 접은 때에도 사진 위의 알림은 단추만 누름을 받는다
label-box-arrival.spec.ts:353:3 › 1920x1080 › 박스: 불러오는 사진 위에서는 십자 표시가 아니고, 끈 것을 받지 않은 이유를 확인할 때까지 다른 사진에서도 말한다
label-box-arrival.spec.ts:399:3 › 1920x1080 › 편집 칸을 접은 때에도 사진 위의 알림은 단추만 누름을 받는다
prelabel.spec.ts:21:1 › 사전 박스: 예산 계산, 만들기, 편집기에서 채택·제외·확인을 서버에 남긴다
```

- 분류는 마지막 사진을 떠났다가 돌아올 때의 마지막 입력에서 서버가 이전 이름표를 돌려줬다. 저장이 끝났는지 서버만 보고 바로 키를 누른 시험이다. 같은 사례는 바꾸지 않고도 두 창에서 통과했다. `b722c67b0`에서 다음 사진으로 돌아가기 전에 화면의 완료 문구까지 기다리도록 했다. 저장 중 키를 누르는 시험은 따로 있다.
- `bd941b8ab`에서 검수 완료 표시는 작은 사진이 나온 시각 대신 편집 사진에서 본 면적이 생긴 뒤 검사한다.
- `ec62cfd5d`에서 박스 알림을 사진 위에 억지로 올리던 임시 스타일을 뺐다. 기존 공용 알림과 `data-keep-clear`가 사진과 거절 문장을 피한다. 네 시험은 알림 밑에 사진이 있어야 한다는 조건을 바꿔, 사진을 가리지 않는지, 그릴 수 있는지, 알림의 단추가 작동하는지를 본다. 두 창에서 직접 보니 편집 칸이 열릴 때는 옆에, 접으면 사진 위쪽의 도구 막대 일부를 잠시 덮는 자리에 뜬다. 사진과 거절 이유, 그 확인 단추는 가리지 않았다.
- 이 세 파일에서 두 창 크기를 포함해 관련 사례를 다시 실행한 `mvr`은 통과 8, 건너뜀 0, 실패 0이었다. 분류의 완료 문구를 기다리도록 바꾸기 전이다.
- 사전 박스는 채택한 박스의 크기를 바꾼 직후 제외가 반영되지 않았다. `ed2b455a0`은 저장 응답과 편집기가 다시 읽은 사전 박스 목록의 수정 번호가 같은지 확인하고, 저장 완료가 보인 뒤 R을 누른다.
- 수정 뒤 `mvr`에서 사전 박스 시험은 통과 1, 건너뜀 0, 실패 0이었다. 분류 마지막 사진 시험을 두 창에서 각각 10번 실행한 결과는 통과 20, 건너뜀 0, 실패 0이었다.
- `label-confirm.spec.ts`의 `mvg http` 실행 51886893591, 51887654483, 51888589703, 51889429333, 51890374087은 각각 통과 49, 건너뜀 0, 실패 0이었다.

### 마지막 기준을 합친 뒤

- 기준을 바꾸기 직전 추가로 시작한 `mvr` 99개 파일 실행은 중단됐다. 끝난 결과로 세지 않았고 반복하지 않았다.
- `mvr`에서 세 파일을 다시 만들었고 자동 병합 결과와 차이가 없었다. `generate_api_types.py`, `generate_web_api_types.py`, `generate_assistant_coverage.py`의 `--check`가 모두 통과했다.
- `9a49205d4`의 `test_comparison_counts_a_carried_miss_equally_from_saved_and_fresh_answers`는 시험 사진 50장을 두 모델에 똑같이 준다. 한 모델은 평가에 저장한 답을 쓰고 다른 모델은 다시 답한다. 현재 이름표만 보면 양품인 한 장에 놓친 불량 기록을 붙였다. 두 모델 모두 바로 그 사진을 놓쳤는지, 놓침과 오답이 각각 1건인지, 불필요한 불합격과 재검이 모두 0건인지 확인한다.
- `mvr` 11개 파일에서 통과 277, 건너뜀 0, 실패 2였다. 첫 묶음 join_labels_2026_12_26, class_board_2026_12_24는 통과 28, 실패 2였다. 두 번째 묶음 a_good_role_without_its_label_ends_2026_12_26, every_page_answers_as_the_doors_2026_12_26은 37건, 세 번째 api_v2_label_exchange, v2_label_import_duplicates, v2_label_import_matching, v2_label_io_round_trip은 98건, 네 번째 missed_evidence, missed_count_surfaces, v2_training_options는 114건이 모두 통과했다. 새로 넣은 두 모델 비교도 통과했다.
- 다음 두 시험만 `mvr`에서 `-p no:mv_free_apps`로 다시 실행했다. 통과 0, 건너뜀 0, 실패 2로 앞과 같았다.

```text
backend/tests/test_join_labels_2026_12_26.py::test_a_cached_comparison_without_one_good_class_sends_a_recorded_miss_to_review[classes0]
backend/tests/test_join_labels_2026_12_26.py::test_a_cached_comparison_without_one_good_class_sends_a_recorded_miss_to_review[classes1]
```

- 두 시험은 오늘의 이름표와 모델의 옛 답을 주면서 학습 당시의 이름표만 쓰는 비교를 호출했다. 새 기준은 비교할 때 `verdict.OF_TRAINING`을 설정하므로 이 조건으로는 현재 이름표를 확인하지 않는다. `8c2bfca3e`에서 `routes._reevaluate`와 같은 호출로 고쳤다. 재검 조건은 유지하고, 양품이 0개 또는 2개라면 놓침 수와 사진별 놓침 여부가 미정이고 모델의 양품이 맞지 않는다는 표시가 있는지도 검사한다. 제품 코드는 바꾸지 않았다.
- 수정 뒤 `mvr`에서 `test_join_labels_2026_12_26.py` 전체를 다시 실행해 통과 18, 건너뜀 0, 실패 0이었다. 앞 실행과 겹치는 16건을 빼면 이번 11개 파일의 279건은 모두 한 번 이상 통과했다. 최종 수정은 시험 코드에만 있다.
- `8c2bfca3e`에서 `mvg web`을 한 번 시작했다. 제출한 사본은 `bfd4ef430`이며 보고 시점에는 결과가 나오지 않았다.
- 마지막 공통 기준과의 시험 파일 차이에도 파이썬의 예상 실패 표시 변경은 없다. 새 팀 시험 네 파일은 팀 실행 환경이 있을 때만 동작한다.

## 확인하지 않은 범위와 정리

- 전체 백엔드 시험은 통합할 때 별도로 한다. 실제 장치나 현장 자료를 사용한 검증은 하지 않았다. 오래된 자료에서 남겨야 하는 원본이 많을 때 처음 기록하는 데 걸리는 시간과 잠금 대기는 재지 않았다.
- 관리 작업에서 추가될 `test_team_contents_names_2026_12_23.py`는 이 기준에 없다. 필요한 저장 위치는 위에 따로 적었다.
- 공통 기준이 바뀐 뒤에는 지정된 파일과 생성 결과, 웹 검사만 대상으로 삼았다. 두 사람의 판정과 관련된 웹 파일도 바뀌었으며, 앞서 확인한 브라우저 시험과 두 크기의 화면, 예상 실패 개수, 비공개 검사 파일의 결과는 네 작업을 합친 뒤 마지막 기준을 받기 전의 것이다. `label-confirm.spec.ts`만 따로 실행한 횟수는 5회다.
- 개발 서버에서 이 작업 폴더와 임시 폴더의 프로세스를 확인했다. 시험, 화면을 띄운 서버와 브라우저는 모두 끝나고 확인용 셸만 남았다. 확인이 끝난 뒤 `mvr --drop`으로 작업 사본과 임시 자료를 정리했다.

## 재검토 뒤 고친 세 곳

`94a58eb25`까지 앞당긴 뒤 아래 세 곳을 고쳤다. 앞서 결과를 기다리던 `mvg web 51897543940`은 타입·린트·단위 시험·빌드가 모두 통과했다.

- **두 번째 확인**(`8b20b3bf9`). 목록에 내놓을 때도 답을 셀 때와 같은 `may_confirm` 기준을 적용했다. 첫 이름이 공백, 본인 이름 뒤 공백, 숫자일 때는 4장 모두 나오지 않았다. 다른 사람의 보통 이름일 때만 4장 모두 나왔다.
- **놓친 불량의 이름**(`00b861216`). 놓침과 그 정답, 두 사람이 합의한 표시, 요청할 때의 원본에 당시 이름 변경 횟수를 남긴다. 그 뒤의 변경만 따라간다. OK를 GOOD으로, NG를 OK로 바꾼 뒤 놓친 사진에서 OK를 다시 NG로 고쳤다. 삭제한 사진을 GOOD으로 다시 올려도 NG로 남고 놓친 불량으로 센다. 횟수가 없는 옛 기록에서 양품으로 이어지면 복사본은 미분류로 받고 기록 자체의 이름을 지우지 못하게 한다. 이름을 다시 쓴 분류·박스·영역과 요청 원본·합의한 표시를 확인했다. 세 이름으로 놓치기 전 두 단계, 놓친 뒤 네 단계까지 이름 변경·추가·삭제·양품 지정을 조합해 양품을 복사본에 돌려주는 경우가 없는지도 검사했다.
- **편집기 배율**(`047ddf19f`). 앞 사진의 100%가 이어져 일부만 보인 사진에서 전체 보기로 줄이면 배율이 바뀐 사실만 기억한다. 그때 바로 원본을 보았다고 세지 않는다. 직접 100%로 돌아가 원본이 보이면 더 묻지 않는다. 두 편집기의 시험은 두 창 크기에서 물음이 사라져도 아직 저장되지 않은 것까지 본다.
- `mvr`은 통과 188, 건너뜀 0, 예상 실패 0, 실패 0이었다. `test_join_labels_2026_12_26.py`와 `test_missed_count_surfaces.py` 합계 36건, `test_missed_evidence.py` 57건, `test_label_requests.py` 53건, `test_crosscheck_labelask_2026_12_22.py` 42건이다.
- **오늘**은 개발 서버의 임시 팀 프로젝트에서 시험 사진과 대역 모델을 쓰고 검사 파일이 잠긴 상황을 재현했다. 첫 시도는 웹 의존 파일이 없어 빌드에서 끝났다. 설치 뒤 임시 화면 시험은 `mvr` 통과 1, 건너뜀 0, 실패 0이었다. 1366×768과 1920×1080 모두 위쪽 이름표 변경 확인 1건에 이유와 맡고 확인 시작 단추가 보였다. 바로 아래 이어하기의 같은 프로젝트에 저장 대기와 비운영 검사 표시가 나란히 보였다. 화면을 내릴 필요가 없었고 글자와 단추가 겹치지 않았다.
- `mvg http 51900244867`은 통과 48, 건너뜀 0, 실패 3이었다. 다음은 `label-confirm.spec.ts`에서 실패한 세 건이다. 개발 서버에서 화면이 알린 값을 기록하며 해당 네 건을 다시 본 `mvr`은 통과 2, 건너뜀 0, 실패 2였다. 아래 두 번째와 세 번째가 실패했다.

```text
1366x768 › 검출: 처음부터 일부만 보인 사진을 줄였다가 100%로 돌아오면 물음이 끝난다
1366x768 › 영역 g: 줄여 본 사진의 불량 없음은 한 번 더 묻고, 되돌린 획은 불량 없음 확인을 남긴다
1920x1080 › 검출: 처음부터 일부만 보인 사진을 줄였다가 100%로 돌아오면 물음이 끝난다
```

- `4f3bcb9a9`에서 두 단추로 배율을 바꾼 직후에도 화면의 값을 읽는다. 빨리 줄였다가 같은 배율과 면적으로 돌아오면 화면이 같은 값을 다시 알리지 않아 물음이 남았다. 영역 시험은 이어진 100%에서 다음 획이 작은 창 밖으로 나가므로 그리기 전에 다시 사진을 맞췄다. 원본이 늦는 시험까지 포함해 `mvr`에서 두 창 크기 통과 6, 건너뜀 0, 실패 0이었다.
- `mvg http 51901617161`로 `label-confirm.spec.ts` 전체를 다시 실행해 통과 51, 건너뜀 0, 예상 실패 0, 실패 0이었다. `4f3bcb9a9`의 `mvg web`은 사본 `fa05c5045`를 제출했고 보고 시점에 결과를 기다리고 있다.
- 첫 자료 읽기를 여러 번에 나누는 R391은 이번에 손대지 않았다. 전체 백엔드 시험은 통합할 때 한다. 개발 서버의 시험과 브라우저가 모두 끝나 확인용 셸만 남은 것을 확인하고 `mvr --drop`으로 작업 사본과 임시 자료를 정리했다.

- 도우미 적용 범위 표에는 등록 폴더 조회가 있었지만 도구 목록을 대조하는 시험은 앞서 실행한 묶음에 없었다. `label_import_folders`의 제목과 한 단계 아래의 종류별 폴더 수를 읽는 방법, 읽을 수 없을 때의 `null` 뜻을 추가했다. 도구 목록의 크기 기준은 그대로다.
- 첫 병합에서는 양품의 옛 이름으로 바꾸기를 막았고, 허용하도록 고친 뒤에는 `test_api_v2.py`를 다시 돌리지 않아 거부를 기대하는 시험이 남았다. 이제 나쁨을 좋음으로 바꾸면 200을 받고 좋음이 양품의 옛 이름에서 빠지는지 확인한다. `mvr`에서 API와 도구 목록 시험은 통과 35, 기존 예상 실패 1, 도우미 작업 시험은 통과 22였다. 건너뜀과 그 밖의 실패는 없었다. 시험 종료를 확인하고 `mvr --drop`으로 정리했다.
- 앞선 실제 서버 시험에는 `region`과 `apply`가 빠졌다. 이전 평가를 여는 시험은 놓친 불량을 한 번에 정상으로 바꾸지 않고 긁힘으로 바꾼다. 분류 시험은 `apply`가 남긴 깨진 사진을 읽지 않도록 별도 폴더를 등록하고 실패해도 등록과 폴더를 지운다. `apply`, `class-board`, `region`을 함께 실행한 `mvg http 51907633802`는 결과를 기다리고 있다.
