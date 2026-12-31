# 병합 교차 확인: 평가 이음새와 복원 이음새 (2026-12-29)

**판정: 중대 결함 5건(F1~F4, F7)과 보통 결함 3건(F5, F6, F8), 경미 결함 1건(F9)을 고친 뒤에 쓸 수 있습니다.**

기준 커밋은 `fd77c788b4`(평가 이음새 `44af4bc973`와 복원 이음새 `fd77c788b4` 병합 트리)입니다. 제품 코드와 기존 시험은 바꾸지 않았습니다.
결함 재현 시험은 `backend/tests/test_crosscheck_seams_2026_12_29.py`에 엄격한 실패 예상(`pytest.mark.xfail(strict=True)`)으로 두었습니다.

## 발견 사항

| 번호 | 심각도 | 위치 (`file:line`) | 재현 상태 | 지금 일어나는 일 | 일어나야 하는 일 | 확인 방법 |
| --- | --- | --- | --- | --- | --- | --- |
| F1 | 중대 | `backend/api/v2/evaluation_orientation.py:145-149, 228-230` (`live_copies.py:1669-1673`, `notice_follow.py:314-316`) | 운영 분류 모델이 이미 방향 검사를 마쳐 `status="unknown"`(또는 `training.status="unknown"`)으로 영구 보류되었으나 기존 `합격` 사본과 통보가 남아 있는 상태에서, 프로젝트의 다른 모델 검사·재검사 등으로 `checking(project)`이 참이 됩니다. | `_found_turned`가 `status == "affected"`만 결함으로 보아 `unknown` 기록을 미검사로 취급합니다. `but_for_the_check()` 안에서 `stands()`가 `True`를 돌려주어 `live_copies._now`가 `None`을 반환하고 `notice_follow._ended`가 차이를 버리므로, 확인 불가로 보류된 합격 사본과 통보가 검사 동안 그대로 `합격`으로 남습니다. | 이미 검사를 마쳐 `unknown`으로 기록된 모델은 `but_for_the_check()` 안에서도 `stands()`가 `False`를 반환해, 사본을 `재검`으로 빼고 수신처에 `재검`을 즉시 알려야 합니다. | `test_f1_already_examined_unknown_orientation_is_not_supposed_upright` |
| F2 | 중대 | `backend/api/v2/restored_passes.py:163-165` (`live_copies.py:1290`, `copy_verdict.py:34`) | 백업 전 한 사람의 `합격` 사본이 `합격` 폴더에 있어 `mes.restored_copies`에 기록됩니다. 복원 뒤 두 사람 확인을 `100%`로 올려 사본을 `재검`으로 뺀 다음, 사람의 재판정 없이 다시 `0%`로 내립니다. | 통보와 운영 현황은 보류를 유지하지만(`held_names == ["first.png"]`), 사본이 `합격` 폴더를 떠날 때 `mes.restored_copies`가 지워지지 않아 `holds_copy()`가 계속 `False`를 반환합니다. `live_copies`가 사본을 `재검`에서 `합격`으로 되돌려 놓습니다. | 백업 시점에 있던 사본이 복원 뒤 한 번 `합격` 폴더를 떠났으면, 이 서버에서 사람이 다시 판정하기 전에는 `합격` 폴더로 되돌아가지 않아야 합니다. | `test_f2_restored_pass_copy_that_left_pass_folder_does_not_reenter_without_a_person` |
| F3 | 중대 | `backend/api/v2/evaluation_orientation.py:135` (`training_options.py:1851`, `routes.py:3266`, `designation.py:949`, `model_use.py:235`) | `best_model.pt` 분류 모델(`classifier.onnx` 없음, 학습 사진은 정방향)에 `evaluation`(정방향 `val` 7장, `readUpright` 없음)과 `frozenResults`(회전 사진이 든 `test` 34장, `readUpright` 없음)가 함께 있습니다. | `SOURCES = ("evaluation", "frozenResults", "resultSummary")` 순서 때문에 방향 검사는 `evaluation`만 읽고 `unaffected`로 저장합니다. 반면 `training_options._saved_results`·`routes.model_results`·`designation.classification_training`·`model_use.listed`는 `frozenResults`를 먼저 읽으므로(또한 `model_use.py:235`는 `resultSummary`를 빼고 읽음), 회전된 `frozenResults`로 자동 합격이 열립니다. | `evaluation_orientation`도 합격을 여는 쪽과 같은 저장 평가(`frozenResults` 우선)를 검사해 `affected`로 막고 `stands() == False`, `rule == "held"`가 되어야 합니다. | `test_f3_orientation_checks_the_stored_evaluation_that_opens_the_pass` |
| F4 | 중대 | `backend/api/v2/evaluation_orientation.py:380, 438` | (1) `readUpright=True`인 분류 모델의 고정 기록에 정방향 `val` 7장이 있으나 `validation_scores.json`에 12행(5장 초과)이 있습니다. (2) `frozen_classifier`의 고정 기록에 정방향 `train` 6장이 있으나 `splitCounts.train`이 11(5장 초과)입니다. | `cohort`가 비어 있지 않다는 이유만으로 380행과 438행이 초과 5장을 무시하고 `unread = 0`, `status = "unaffected"`를 기록합니다. `stands()`가 `True`가 되고 자동 합격이 열립니다. | `evaluation_orientation.py:374`와 같이 `cohort`를 넘는 5장을 `unread`에 더해 `status = "unknown"`으로 두고 `stands() == False`, `rule == "held"`로 보류해야 합니다. | `test_f4_photos_beyond_validation_or_training_part_are_unknown_and_hold` |
| F5 | 보통 | `backend/api/v2/routes.py:3313, 3361, 3375` (`web/src/domain/segmentation.ts:43-49, 224-264`) | `threshold=0.5`로 저장된 분할 모델에 검증 불량 `score=0.65`(0.5에서 `falsePasses=0`), 시험 불량 전부 `score=0.95`(`missed=0`)가 있고, `reviewThreshold`를 `0.9`(재검 하한 `0.70`)로 올립니다. | `routes.py:3361`에서 `counted = counted_at(...)`를 계산하지만 3375행은 원래 `result["passEvidence"]`(`falsePasses: 0`)를 돌려줍니다. 화면의 `countedAt`도 `passEvidence`를 갱신하지 않아 `suspensionOf`가 `independentMissed`로 잘못 안내합니다. | `GET /models/{id}/results`가 `counted_at`의 `passEvidence`(`falsePasses >= 1`)를 반환해 `stored_pass_facts["selectionMissed"]` 및 화면 안내와 일치해야 합니다. | `test_f5_segmentation_results_route_updates_pass_evidence_at_criterion_in_use` |
| F6 | 보통 | `backend/api/v2/report_tables.py:221, 576` | 불량 30장이 `0.95`, 10장이 `0.80`인 분할 모델(`threshold=0.5`)의 `reviewThreshold`를 `0.9`로 올린 뒤 모델 결과 보고서를 만듭니다. | 요약 표(`위치를 찾지 못한 불량 사진: 10`)와 종류별 표(`찾지 못한 수: 10`)는 `counted_at`을 쓰지만, `rows_for_model`이 사진별 표의 `찾지 못한 위치 수`(`missedObjects`)를 저장 당시 `len(row["missedRegions"])`로 채워 합계가 `0`으로 나옵니다. | 사진별 표의 `찾지 못한 위치 수`도 현재 기준(`counted_at`)으로 계산해 합계가 `10`이 되어 세 표가 일치해야 합니다. | `test_f6_segmentation_model_report_photo_rows_count_missed_locations_at_criterion_in_use` |
| F7 | 중대 | `backend/restore_notices.py:205, 228` | 백업할 때 프로젝트는 있으나 판정이나 통보 주소 등록이 없어 `v2/line-decisions.sqlite`가 아직 없습니다. 백업 뒤 원래 서버에서 주소를 등록하고 `1, 2, 3`을 보낸 다음, 복원한 서버에 주소를 등록하고 불합격을 판정합니다. | `_mark_restored`와 `_renumber_notices`가 `not path.is_file()`인 프로젝트를 건너뛰어 `restored_numbers`·`restored_revision`을 남기지 않습니다. 복원 서버가 전송 번호 `1`을 다시 써 중복을 버리는 수신 시스템이 불합격 통보를 버립니다. | 백업 시점에 있는 모든 프로젝트에 `restored_numbers`(`outbox`, `mail_outbox`)와 `restored_revision`을 `ahead(0)` 이상으로 저장해 번호가 겹치지 않아야 합니다. | `test_f7_project_without_ledger_file_at_backup_never_reuses_delivery_numbers_after_restore` |
| F8 | 보통 | `backend/upgrade_changes.py:322-334` | `upgrade_return.mark` 뒤 (1) `STORES`에 없는 하위 폴더(`sso/tokens.sqlite`)에 새 DB가 생기거나, (2) `STORES` 폴더의 모르는 DB(`extra.sqlite`)에 WAL 모드로 체크포인트 없이 행이 추가됩니다(`extra.sqlite-wal`). | `_unknown_stores`가 `STORES`의 8개 고정 폴더만 비재귀로 보고 `-wal` 없이 `filecmp.cmp`만 하므로 두 DB 모두 `비교하지 못함`에 나오지 않습니다. 되돌리기 때 이름 없이 덮이거나 사라집니다. | 목록 밖 하위 폴더의 DB와 `-wal`에 변경이 남은 모르는 DB도 `kind == "unread"`(`비교하지 못함`)로 이름을 알려야 합니다. | `test_f8_upgrade_changes_names_unknown_store_in_subfolder_or_with_wal_writes` |
| F9 | 경미 | `backend/api/v2/record_recovery.py:761-771` | `mes.decisions`에 12자리 건너뜀 키(`run-skip-900000000000`, `run-skip-900000000001`)와 복원 뒤의 13자리 키(`run-skip-1770000000000`)가 함께 있을 때 `free_skip(db, "run", 1_770_000_000_000)`을 부릅니다. | `skip_key`가 12자리로만 0을 채우고 `free_skip`이 SQL 글자 순서 `max(id)`를 써서 `'900000000000' > '1770000000000'`이 됩니다. 반환값이 `900_000_000_001`로 뒤로 가 기존 키와 부딪힙니다. | `free_number`처럼 숫자 값으로 비교해 `1_770_000_000_001` 이상을 돌려주어야 합니다. | `test_f9_free_skip_does_not_go_backwards_on_13_digit_restored_numbers` |

## 질문별 확인

### A. 검사 중 `합격` 폴더에 남거나 나가는 합격 (`but_for_the_check()`)

- **따라간 경로**: `evaluation_orientation.but_for_the_check()` / `supposing()` → `evaluation_orientation.stands()` → `live_copies._now()` / `_compare()` / `_asked_again()` / `_compare_passes()` / `_ended_together()` → `pass_stops.Stops` → `notice_follow._beside()` / `_ended()`.
- **새 합격 유입 여부**: 배치·실시간·라인의 새 판정, 수동 판정별 복사(`POST /inspections/{id}/copy`), CSV, 보고서, `합격` 폴더로 넣는 이동(`live_copies._settle_file`)은 `but_for_the_check()`를 부르지 않습니다. `live_copies._now()`는 문맥 밖 `verdict_now()`도 `PASS`일 때만 `PASS`를 반환하며, `notice_follow._ended()`는 `not passes`(`재검`)만 큐에 넣으므로 가정만으로 새 합격이 폴더·통보·CSV·라인 응답에 들어가지 않습니다.
- **오류·취소·스레드·중복 사진**: `finally: _but_for_the_check.reset(token)`으로 예외 뒤 문맥 변수가 남지 않으며, 새 스레드는 기본값 `False`를 읽습니다. 실패·취소(`idle(drop=True)`)·미시작 상태에서는 `checking(project)`가 `False`라 `stands()`도 `False`입니다. 두 검사가 공유한 사진은 `but` 문맥과 `take_back`(`_same_picture`) 모두에서 `rejected_elsewhere`를 그대로 거칩니다. 첫 시작(`notice_follow.CHANGES` 미완료) 동안 `_beside`가 대기하는 것은 `test_three_model_passes_wait_for_orientation_at_upgrade`와 주석에 적힌 의도된 동작입니다.
- **결함**: 이미 검사를 마쳐 `status="unknown"`으로 보류된 평가·학습 기록이 `checking(project)` 동안 통과로 가정되는 문제는 **F1**입니다.

### B. 복원 뒤 보류한 합격 (`restored_passes.holds_copy`)

- **따라간 경로**: `restored_passes.holds_copy()` → `copy_verdict.copy_verdict()` / `live_copies.verdict_now()` / `notice_follow._held_without_address()` / `decision_records.queue_notice()`·`_claim()` / `line_inference.handed_out()`·`confirm_line()` / `restored_passes.listed()`.
- **유지된 점**: 사람의 확인·불합격을 되돌리면 `verdicts.py` 규칙 4·6(`decision_undone`)에 따라 자동·이전 합격으로 돌아가지 않습니다. 같은 백업을 두 번 복원하면 `restore_notices.mark()`가 `restored_records`·`restored_folders`·`restored_copies`를 새로 채웁니다. 주소를 나중에 등록해도 `_held_without_address`가 기록한 `held=1`과 `notice_told(verdict='재검', sure=0)`가 남아 사람 판정 전에는 `합격` 통보가 나가지 않습니다. 이 배포본에서 라인 응답은 `line_answers.PASS_RELEASED == False`로 `합격`을 내보내지 않습니다. 손상된 장부 행은 `_differing`에서 `passes = False`가 되어 보류를 풀고(`let_go`) `재검`(`record_damaged`)을 알립니다. 화면이 기존 판정 문구를 유지하는 것은 `restored_passes.py:24, 162`의 의도된 동작입니다.
- **결함**: 한 번 `합격` 폴더를 떠난 백업 사본이 `mes.restored_copies` 때문에 사람 판정 없이 다시 `합격` 폴더로 들어가는 문제는 **F2**입니다.

### C. 모델을 대표하는 저장 평가 (`evaluation_orientation.evaluation_of`)

- **따라간 경로**: `evaluation_orientation.SOURCES` / `evaluation_of()` / `_examine()`과 세 키(`evaluation`, `frozenResults`, `resultSummary`)의 모든 참조(`training_options.py:1832, 1851`, `routes.py:3238, 3266`, `designation.py:949`, `model_use.py:235`, `stored_results.py:406-412`, `classification_assessment.py:77`, `missed_evidence.py:208, 1144`).
- **유지된 점**: `stored_results.check()`가 `frozenResults`·`evaluation`·`resultSummary` 세 키를 모두 검사해 하나라도 손상되면 `entry.damaged`에 넣고, `evaluation_orientation.stands()`와 `designation.stored_pass_facts()`가 모두 보류합니다.
- **결함**: 방향 검사와 합격·결과 경로가 서로 다른 키를 우선해 읽는 문제는 **F3**, 비어 있지 않은 `val`·`train` 부분 집합 밖의 초과 사진을 `unread = 0`으로 넘기는 문제는 **F4**입니다.

### D. 현재 기준에서의 영역 분할 집계 (`localization_gate.counted_at`, `web/src/domain/segmentation.ts`)

- **따라간 경로**: `localization_gate.counted_at()` / `located_at()` → `designation.stored_pass_facts()` / `_preview_photo_counts()` → `training_options.recorded_test_evidence()` → `routes.model_results()` → `report_tables.model_rows()` / `rows_for_model()` / `make_model()` → `model_use.from_evaluation()`(`listed_use._dense()`) → `routing_forecast` → `web/src/domain/segmentation.ts`(`countedAt`, `suspensionOf`).
- **유지된 점**: `designation.stored_pass_facts`, `_preview_photo_counts`, `recorded_test_evidence`, `routing_forecast`, `localization_gate.inspection_refusal`·`policy`(`test`·`val` 모두), `model_use`(`model_rows`)가 현재 기준 `review_threshold`로 다시 셉니다. 불량 없는 사진(`defective=False`, `targets=0`), 결함 종류 없는 마스크(`segmentation.readiness`·`require_classes`가 학습 전 거부), 가린 영역(`inspection_region.HIDDEN_REASON`)은 자동 합격을 열지 않습니다.
- **결함**: 결과 응답이 `counted_at`의 `passEvidence`를 버려 `falsePasses`가 옛 기준으로 남는 문제는 **F5**, 보고서 사진별 표의 `찾지 못한 위치 수`가 옛 `missedRegions`를 쓰는 문제는 **F6**입니다.

### E. 복원 뒤의 번호 (`restore_notices.ahead`)

- **따라간 경로**: `restore_notices.ahead()` / `_mark_restored()` / `_renumber_notices()` / `count_on()` → `decision_records._new_revision()` / `queue_notice()` → `watch._new_photo()` / `_frame()` → `record_recovery.free_number()` / `free_skip()` / `skip_key()` → `report_workbook.py` / `UnjudgedPhotos.tsx`.
- **유지된 점**: `ahead(highest, share)`는 시각이 1년 앞설 때도 13자리(JS 정확 정수 범위 안)를 유지하고, 두 번째 복원에서도 `max(now, highest) + AHEAD + max(0, now - START) // share`로 항상 더 커집니다. 백업 시각보다 이른 시계는 복원이 거절하고, 실제 시각보다 뒤처진 시계나 더 이른 두 번째 복원은 `docs/manual/limits.md` 37번에 적혀 있습니다. 엑셀 보고서는 `>= 10**11`에 `numFmtId="1"`과 너비 `18` 이상을 쓰고, `UnjudgedPhotos.tsx`는 13자리 번호를 `<ul>` 글자로 표시합니다. SQLite 시퀀스·사진 번호·건너뜀 번호·수정 번호는 프로세스 메모리 대신 쓰기 트랜잭션 안에서 읽습니다.
- **결함**: 백업 때 장부 파일이 없는 프로젝트가 번호 바닥을 받지 못해 전송 번호 `1`을 다시 쓰는 문제는 **F7**, `free_skip`이 13자리 번호에서 글자 순서로 비교해 뒤로 가는 문제는 **F9**입니다.

### F. 업데이트 되돌리기 (`upgrade_changes.LEFT`, `STORES`, `TOP`)

- **따라간 경로**: `upgrade_changes.LEFT` / `STORES` / `_unknown_tables()` / `_unknown_stores()` / `_settings()` → `upgrade_return._broken()` / `_catalogue()` / `_damaged_text()` → `team_restore.settle()` → `team_photo_inventory._catalogue()`.
- **유지된 점**: `LEFT` 저장소 안의 모르는 표는 내용이 다르면 `비교하지 못함`에 나옵니다(양쪽이 같은 표는 `restore-seams-2026-12-29.md`에 적힌 의도된 생략). 데이터 폴더 바로 아래의 손상된 `line-decisions.sqlite`(`restore_notices.TOP`)는 `refuse=False`로 이름만 알리고 되돌리기를 막지 않습니다(R474). 한 프로젝트의 표 없는 `v2/catalog.sqlite`는 `upgrade_changes._settings`·`upgrade_return._catalogue`·`team_restore.settle`·`team_photo_inventory._catalogue`에서 막아 `settle`·`losses`·`compare`가 다른 프로젝트를 멈추지 않습니다(`team_photo_inventory`는 R74 b대로 프로젝트 이름을 담은 `ValueError`를 냅니다).
- **결함**: `STORES` 밖 하위 폴더의 DB와 WAL에만 쓰인 모르는 DB가 비교에서 빠지는 문제는 **F8**입니다.

## 확인하지 않은 것

- 백엔드 전체 시험, 호스팅 실행(`mvg`), 브라우저·화면 시험(`web/`), GPU, 실제 Linux `deploy/upgrade --return`·`deploy/install-service` 셸 실행은 과제 범위 밖이라 실행하지 않았습니다.
- F5의 화면 쪽(`web/src/domain/segmentation.ts`의 `countedAt`·`suspensionOf`)은 코드 읽기로 확인했고 서버 경로(`GET /models/{id}/results`)만 pytest로 실행했습니다.
- 이미 보고서에 적힌 한계(`docs/manual/limits.md` 37번 등)와 이 트리에서 제품 코드가 묻지 않는 `backend/release_gate.py`는 다시 보고하지 않았습니다.

## 실행 (개발 서버, `mvr`)

모두 개발 서버에서 `mvr`로 1프로세스(`../../envs/backend/bin/python -m pytest`, `python` 명령 없음 및 `pytest-xdist` 미설치)로 실행했습니다.

- **`--runxfail` 실행 (`440f15b450`, 시작 load 39.37, 가용 메모리 94 GB)**: `backend/tests/test_crosscheck_seams_2026_12_29.py` — **11 failed, 0 passed, 0 skipped** (108.95초). 11건 모두 위에 적은 제품 결함 단정(F1~F9)에서 실패했습니다.
  - F1: `orientation.stands(project, MODEL)`이 `but_for_the_check()` 안에서 `True`
  - F2: `places(live, "first.png")`가 `['재검']` 대신 `['합격']`
  - F3: `orientation.stands(project, MODEL)`이 `True`
  - F4 `[validation_scores]`·`[training_photos]`: `('unaffected', 0) != ('unknown', 5)`
  - F5: `shown["passEvidence"]["falsePasses"] == 0`
  - F6: `사진별 결과` 표의 `찾지 못한 위치 수` 합계가 `10` 대신 `0`
  - F7: `before [1, 1, 2, 3]`과 `after [1]`이 전송 번호 `1`에서 충돌
  - F8 `[unknown_subfolder]`·`[wal_writes]`: `upgrade_changes.compare` 결과에 `unread` 항목 없음
  - F9: `free_skip` 반환값이 `900000000002`
  - 첫 `--runxfail` 실행(`09efef0188`, 시작 load 32.52, 가용 메모리 101 GB)에서는 8건이 제품 단정에서, 3건(F1의 `kept_results_only` 전제, F6의 `Table.title`→`Table.name`, F8 `wal_writes`의 백업 사본 복사)이 시험 준비 오류로 실패해 `440f15b450`에서 시험 준비만 고친 뒤 위와 같이 다시 실행했습니다.
- **일반 실행 (`440f15b450`, 시작 load 34.59, 가용 메모리 95 GB)**: 새 파일과 이웃 4개 파일(총 153건) — **142 passed, 11 xfailed, 0 skipped, 0 failed** (981.68초).
  - `backend/tests/test_crosscheck_merge_return_2026_12_29.py`: 3 passed
  - `backend/tests/test_upgrade_changes_2026_12_23.py`: 100 passed
  - `backend/tests/test_restore_seams_2026_12_29.py`: 17 passed
  - `backend/tests/test_evaluation_seams_2026_12_29.py`: 22 passed
  - `backend/tests/test_crosscheck_seams_2026_12_29.py`: 11 xfailed (`strict=True`)
- **실행하지 않은 것**: 백엔드 전체 시험(`scripts/rebuild/run_backend_tests.sh`), 호스팅 실행(`mvg`), 웹·브라우저 시험, GPU 실행은 수행하지 않았습니다.
- **정리**: 이 작업에서 시작한 백그라운드 서버 프로세스는 없으며, 완료 뒤 개발 서버 작업 사본은 `mvr --drop`으로 정리했습니다.
