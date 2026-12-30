# 도우미 승인 카드 병합 교차 확인
> **조치 (12월 29일).** 1번, 3번, 4번은 고쳤고 이 문서의 시험이 그 수리를 확인합니다. 2번은 서버의 자료 폴더에서 사람이 직접 파일을 바꾼 경우이고 6번은 내용이 같은 로그를 합치는 경우이므로 알려진 한계로 남깁니다. 5번은 제품이 시각을 UTC로만 저장하므로 제품 안에서는 생기지 않습니다. 7번은 운영 화면의 수리에 넣었습니다. 아래 본문은 고치기 전 상태에 대한 기록입니다.

**판정은 현 상태로 합류 불가입니다.**
검사 삭제와 사진 이름표 변경 카드를 승인한 뒤 보류 중이던 라인 기록이 합격으로 바뀌었습니다. 삭제 카드가 가리킨 자리에 나중에 놓은 다른 파일까지 지워졌습니다.

## 재현한 문제

경로는 저장소 기준입니다. 함수 이름으로 표시한 시험은 모두 `backend/tests/test_crosscheck_assistant_merge_2026_12_29.py`에 있습니다. 합격은 자동 합격이 열린 상태에서 시험했습니다. 외부 모델에 연결하지 않았습니다.

|번호|심각도|위치|시작 상태와 순서|실제 결과|기대 결과|근거|
|---|---|---|---|---|---|---|
|1|MAJOR|`backend/api/v2/pass_releases.py:292`, `backend/assistant/operation_preview.py:176`|라인 합격 후 다른 검사에서 파일 이름만 같은 다른 사진을 불합격 처리합니다. 라인은 재검입니다. 보관한 검사를 카드로 삭제합니다.|다른 라인 기록을 예측에서 빼고 카드를 발급합니다. 승인 후 목록이 합격입니다.|새 합격을 세고 검사 화면으로 안내해야 합니다.|`test_line_pass_held_by_file_name`|
|2|MAJOR|`backend/api/v2/approval_revision.py:176`, `backend/api/v2/moves.py:135`, `backend/api/v2/photo_work.py:515`|삭제 카드가 열린 뒤 원본을 치우고 같은 경로에 다른 PNG를 놓은 뒤 승인합니다. 목록은 그대로 둡니다.|세 경로 모두 완료로 끝나고 새 파일과 원래 행이 사라집니다.|변경을 알리고 새 파일과 행을 남겨야 합니다.|`test_delete_after_file_replacement` 세 가지|
|3|MAJOR|`backend/assistant/runtime.py:1617`, `backend/api/v2/designation.py:1689`|학습 뒤 생긴 불량 이름표를 가진 사진이 한 장입니다. 이 사진을 카드에서 기존 불량 이름표로 되돌립니다.|보류된 라인 기록이 목록과 같은 요청의 재전송 모두에서 합격이 됩니다.|합격이 돌아오는 변경은 카드 없이 해당 화면으로 안내해야 합니다.|`test_last_new_defect_photo` 두 가지|
|5|MEDIUM|`backend/api/v2/decision_records.py:913,1078`|같은 불합격 시각을 UTC와 한국 시각으로 각각 저장했습니다. 한국 시각 밤 11시 55분입니다.|전체 2건 중 하루 집계와 날짜 지정 목록에는 1건만 남고 누락은 0건입니다.|같은 순간의 기록 두 건이 같은 날에 들어가야 합니다.|`test_day_end_with_offset`|
|7|MEDIUM|`web/src/screens/operation/OperationOverview.tsx:1578`, `web/src/messages.operation.ts:1395`|모델 번호가 손상된 라인 불합격 1건만 있는 날입니다.|불합격 1건을 재검으로 셌다고 안내합니다. 링크가 여는 검사 요청은 404입니다.|집계대로 불합격으로 설명하고 라인 기록을 가리켜야 합니다.|E의 집계와 링크 요청, 화면 코드|
|4|MINOR|`backend/assistant/approval_values.py:62`, `backend/api/v2/field_learning.py:478`|사람이 판정한 사진을 판정 버전 없이 학습 후보로 보내거나 평가용으로 고정하도록 요청합니다.|두 카드 모두 승인 후 409로 실패하고 화면을 새로 고치라고 합니다.|버전이 필요한 요청은 카드 발급 전에 확인해야 합니다.|`test_field_card_without_revision` 두 가지|
|6|MINOR|`backend/api/v2/pass_releases.py:119`|원장에만 쓰기 로그가 남아 있습니다. 판정 취소 카드를 요청합니다.|승인 전에 원장 해시와 수정 시각이 바뀌며 로그가 사라집니다.|질문만으로 원장이나 로그가 바뀌지 않아야 합니다.|`test_preview_with_ledger_log_only`|

## A. 승인한 내용과 실제 작업

기준은 `820227a8ed`입니다. `catalogue.operation_coverage → route_policy.classify`가 쓰기를 분류합니다. `APPROVAL_FIELDS`에 직접 있는 75개와 `photo_work`, `photo_tags`가 실행 중에 넣는 2개를 셌습니다. `tool_help`가 공급자에게 다른 이름을 주는 경우에도 내부 함수 이름을 적었습니다. 승인 후보로 등록했지만 화면으로만 안내하는 경우도 포함했습니다. 두 사람 확인과 역할 판정은 의뢰 범위에서 뺐습니다.

모든 행에 공통으로 `Runtime.action`은 이름표 별칭을 한 번 풀고 실제 적용할 값과 기본값을 정리합니다. 실행 번호, 함수, 인자, 관련 상태 버전, 대상, 표시 값의 SHA-256을 묶습니다. `Delivery`는 보낸 카드와 저장한 사건, 카드를 받은 세션을 대조하고 `record_decision`은 승인을 기록한 뒤 한 번만 깨웁니다. 프로젝트 작업이면 이름과 버전, 추가로 보여 준 내용도 다시 읽습니다. 재색인은 목록을 저장 직전에 비교합니다. `ReviewedWrite.check`는 전송 직전 값과 카드를 대조합니다. 아래 ‘다시 확인’은 이 절차에 더해 보는 대상입니다. 이 표는 코드 경로를 정리한 것이며 모든 조합을 실행했다는 뜻은 아닙니다.

- ‘사진·이름표’는 `approval_revision.parts`의 두 묶음입니다. ‘선택 행’은 그중 대상 사진 본문과 이름표 목록입니다. ‘사진 집합’은 `photo_approval`이 따로 비교하는 대상입니다.
- ‘학습 조건’은 사진·이름표, 선택한 모델 및 운영 모델의 작업 기록, 기준과 기타 설정입니다. 읽을 때 생기는 `evaluation`, `frozenResults`, `comparisonScores`, `durationRecorded`는 작업 기록에서 뺍니다. 새 평가 목록 `evaluations`는 남습니다. ‘시작 조건’에는 현장 표본 설정도 들어갑니다. ‘파일 버전’은 대상 모델 폴더 바로 아래 지정한 파일의 이름·크기·수정 시각·아이노드입니다.
- ‘판정’은 `JUDGED_BY`의 기준·영역·운영 지정 이력 등과 해당 원장 행 전체의 해시입니다. 변경 직전에 `guard_save`가 행, 규칙, 원본을 다시 확인하고 `pass_releases.checked`가 새 합격을 검사합니다. 라인 판정 취소는 원본을 보지 않습니다. ‘검사 상태’는 보관 기록과 `operation_preview._run`이 읽는 식별 정보·정책·진행 상태입니다. 종료한 검사에는 수량과 판정 이력 행 수도 들어갑니다.
- ‘현장’은 사진·이름표·재검·현장 설정 묶음입니다. ‘작업’은 그 작업 기록과 운영 모델 번호입니다. ‘요청’은 위 공통 대조만 뜻합니다. 별도 버전이 있는 경우 함께 적었습니다.

|함수|카드에서 확인하는 내용|승인에 묶이는 값|다시 확인|실제 처리|
|---|---|---|---|---|
|field_settings|표본 비율·기한 전후|해당 설정·분류 방식|현재 값과 예상 값|표본 설정 변경|
|confirm_line|라인 사진·부품·이전 답·결과|판정·이력 수|기록과 판정 근거·새 합격|불합격 또는 철회|
|set_access|공유 전후|접근 설정·구성원|구성원 목록|공유 변경|
|assign_role|대상과 변경값|접근 설정·구성원|구성원 목록|배정 변경|
|configure|통보 설정|접근 설정·기존 통보 해시|기존 설정|통보 변경|
|send_candidate|결정 번호와 옵션|현장·입력한 판정 버전|판정 버전과 원본|학습 후보로 복사|
|freeze_holdout|결정 번호 목록|현장·입력한 버전들|각 판정과 원본|평가 사진 고정|
|compare_field|모델 번호|학습 조건|모델·고정 자료|현장 비교 저장|
|drift_thresholds|변화 기준 전후|설정·버전|생략값 유지·완화 여부|기준 변경|
|review_settings|확인 설정 전후|해당 설정·대기 수|대기 수|설정 변경, 세부 동작 제외|
|flag_expert|직접 입력 안내|없음|사진 번호|화면 이동만|
|review_action|항목과 동작|현장·판정 조건|항목 상태|일반 항목 처리, 두 사람 확인 제외|
|ask_label_confirmation|사유 입력 안내|없음|대상 사진과 제안|화면 이동만|
|reindex_photos|추가·변경·누락 수|사진·이름표와 목록 버전|폴더·목록|재색인|
|delete_project|이름·사진·모델·검사·미처리 수|전체 상태·목록·원장 해시|이동 직전까지 원장과 파일 목록|프로젝트 제거|
|delete_model|모델 번호|작업|사용 여부와 작업|모델 삭제|
|delete_inspection|보관한 검사와 수량|검사 상태|종료·보관·보류·새 합격|검사 파일 삭제, 원장 보존|
|delete_photo|사진 번호·이름|선택 행|목록의 파일명|목록과 파일 삭제|
|delete_photos|여러 번호·이름|선택 행|목록의 파일명·중복 확인 조건|여러 장 삭제|
|patch_photo|사진·이름표 전후 또는 묶음|선택 행·사진 버전|목록과 정정 필요 여부|사진 정보 변경|
|bulk_move|사진별 이전 이름표와 새 이름표|선택 행·각 버전|대상별 이름표·정정 필요 여부|일괄 이동|
|put_annotation|사진·박스·확인값|선택 행·버전|사진과 박스|표시 저장|
|delete_label|빈 이름표·양품 지정 여부|사진·이름표|사용 중인 사진|이름표 제거|
|cancel_job|작업·상태|작업·시작 정보|진행 여부|중지 요청|
|start_watch|모델·입출력 폴더·대기 시간|시작 조건·파일 버전·폴더 등록|운영 지정·폴더 사용 여부|감시 시작|
|watch_control|감시 검사·정지 또는 재개|검사 상태|진행 상태|일시 정지·재개|
|revoke_inference_key|라인 이름과 상태|접근 설정·키 버전|폐기 여부|키 폐기|
|cancel_inspection|진행 중 검사|검사 상태|진행 여부|중지 요청|
|copy_inspection|검사·건수·출력 폴더|검사 상태·폴더 등록|재검·현재 판정·폴더|판정별 복사|
|anomaly_auto_ok|예외 해제 또는 직접 안내|학습 조건|허용 요청 거절|철회만 가능|
|patch_project|변경 항목과 전후, 재설정 값|이름·해당 설정·관련 모델|기준 완화·기본값·현재 설정|바뀌는 항목만 저장|
|activate_model|운영 지정 안내|없음|모델 이름|모델 화면으로 이동|
|start_training|학습 인자|학습 조건|입력과 학습 설정|학습 접수|
|search_models|후보와 탐색 범위|학습 조건|후보 설정|탐색 접수|
|start_prelabel|모델·대상·한도|학습 조건·파일 버전·대상|대상과 모델 파일|사전 표시 작업 접수|
|review_prelabel|제안·수정값·처리 방식|선택 행·사진 버전·제안 번호|제안과 사진|표시·수락·거절 기록|
|create_reader|기준·보정 사진·판독 규칙|대상 사진·운영 리더|대상과 지정 가능 여부|리더 생성|
|fine_tune|모델·조정값|학습 조건|모델과 학습 자료|추가 학습|
|paired_training|사진 쌍과 복원 조건|학습 조건|학습 입력|복원 학습|
|start_embeddings|계산 대상|사진·이름표|준비 상태|특징 계산|
|cancel_embeddings|계산 작업|현장·작업 번호|진행 상태|계산 중지|
|audit_enhancement|모델·전처리 값|학습 조건|모델과 전처리|영향 평가|
|compare_models|모델들·평가 분할|학습 조건·비교 정보|공통 평가 사진|비교 결과 저장|
|measure_model_timing|모델 번호|작업|모델|시간 측정|
|reevaluate|모델 번호|학습 조건|모델·현재 평가 입력|새 평가 추가|
|inspect_folder|모델·폴더·비운영 여부|시작 조건·파일 버전·폴더 등록|모델과 등록 폴더|폴더 검사|
|inspect_uploaded|모델·첨부 이름과 수|시작 조건·파일 버전·첨부 해시|첨부 원문과 세션|업로드 검사|
|set_gpu_settings|서버 장치와 동시 작업 수|장치 목록·기존 설정|장치와 현재 설정|서버 설정 변경|
|set_retention|보관 수 전후|기존 보관 수|직전 값|보관 설정 변경|
|archive_inspection|종료한 검사와 건수|검사 상태|종료 및 판정 수|보관 표시|
|review_region|영역 위치·기존 답·새 답|판정·영역 해시|영역·기준·새 합격|확인 또는 해제|
|review_inspection|사진·이전 판정·예상 결과|판정·행과 정책 버전|원본·현재 판정·새 합격|불합격 또는 종류 저장|
|undo_inspection|사진·되돌린 결과|판정·행과 정책 버전|이력·철회 내용·새 합격|철회 기록|
|delete_region_draft|판독 영역 초안|접근 설정·초안 버전|현재 초안|초안 삭제|
|import_labels_folder|폴더·형식·적용 수|사진·이름표·등록 버전·미리보기 값|폴더와 적용 대상|미리보기 또는 반영|
|import_staged_labels|준비한 자료와 적용 옵션|사진·이름표·미리보기 값|준비 자료|표시 반영|
|rename_label|이름 전후와 영향 수|사진·이름표|기존 이름과 평가에 쓰인 이름|이름 변경|
|accept|사진과 전사 원문|선택 행·전사 내용|보여 준 원문|전사 수락|
|exclude_photos|대상 수와 이름표|사진 집합|선택 결과|학습·평가에서 제외|
|restore_photos|되돌릴 수와 이름표|제외 행|제외 목록|복원|
|apply_photo_info|대상과 태그·촬영 정보|사진 집합|선택과 기존 값|정보 저장|
|assign_photos|사진과 담당자|사진 집합·배정 이력|선택·기존 배정|배정 또는 철회|
|create_label|새 이름|사진·이름표|겹치는 이름|이름표 생성|
|create_project|이름·과제·초기 설정|요청|생성 조건|새 프로젝트|
|create_snapshot|이름과 메모|사진·이름표·사진 집합|목록|스냅샷 생성|
|describe_model|모델 번호와 설명 전후|작업|이름·메모|설명 저장|
|set_recipe|전처리 전후|학습 조건|현재 전처리|다음 작업용 설정 저장|
|create_inspection_report|검사 번호|검사 보관 기록|보고서 대상|검사 보고서 생성|
|create_model_report|모델 번호|작업|모델|모델 보고서 생성|
|create_smart_proposal|사진과 입력 표시|선택 행|사진|미확정 제안 생성|
|propagate_smart_prompt|기준과 대상|사진·이름표|대상 목록|제안 전파|
|generate_synthetic_preview|사진과 불량 종류|사진·이름표|입력|합성 미리보기 저장|
|put_region_draft|판독 영역과 설정|접근 설정·초안 버전|기존 초안|초안 저장|
|reserve_import|파일 수·경로|사진·이름표|입력 경로|가져오기 예약|
|import_photos|첨부 이름·수·이름표|사진·이름표·첨부 해시|첨부 원문과 세션|가져오기 접수|
|purge_excluded|제외 사진 이름·수|제외 행|제외 목록|기록과 파일 영구 삭제|
|delete_snapshot|이름·장수|접근 설정·번호|번호·이름·장수|스냅샷만 삭제|

**무엇이 달라졌는지 확인한 방법**

1. `test_carried_decisions.py:364`가 확인하는 동명이면서 화소가 다른 불합격을 만들었습니다. 라인 모델의 자체 합격은 `pass_stops._rejected`가 파일명까지 확인합니다. `pass_releases._pictures → _asked`는 화소와 행 번호만 모아 이 기록을 놓칩니다. `test_pass_releases_2026_12_25.py::test_an_act_that_lets_other_photos_pass_has_no_card`는 같은 화소를 쓰므로 이 경우를 포함하지 않습니다. 같은 검사에서 판정만 되돌렸을 때는 재검이 유지되어 결함에 넣지 않았습니다.
2. `test_assistant_deletions.py::test_single_photo_approval_stops_if_the_label_changed`는 목록의 변경을 확인합니다. `test_assistant_photo_edits.py`의 파일 변경은 재색인 때입니다. 이번에는 새 파일을 등록하지 않았습니다. 승인한 행의 파일명과 저장된 해시는 그대로라 실제 바뀐 파일이 삭제됩니다. 단건·일괄 삭제는 `routes._delete_photos → moves._finish_delete`, 제외 사진 영구 삭제는 `photo_work.purge_excluded`에서 확인했습니다.
3. `test_edge_labels_2026_12_27.py::test_unlearned_label_holds_pass`는 새 불량 이름표를 쓰는 사진이 없어지면 합격이 돌아오는 동작을 기대합니다. `own_page.py:3`과 R148은 그 결과를 만드는 승인을 도우미가 받지 않게 합니다. `patch_photo`와 `bulk_move`는 사진의 이름표를 확인해도 기존 라인 판정까지 묻지 않습니다. 학습과 예측, 현장 증거는 기존 시험의 대역을 쓰고 저장, 판정 정책, 카드, 라인 재전송은 제품 경로를 거쳤습니다. 같은 사진을 삭제하거나 제외했을 때는 이 합격 전환을 보지 못했습니다.


4. `assistant_every_tool.py`도 버전을 생략한 `send_candidate`, `freeze_holdout`을 요청합니다. 카드를 반려하므로 승인 이후를 보지 않습니다. 같은 인자로 원래 경로에 요청하면 처음부터 `revision_required`입니다. 도우미에서 승인한 뒤에는 “화면을 새로 고쳐 사진을 다시 연 뒤 저장하십시오.”로 끝납니다. 사진을 다시 열어도 요청에 버전이 없으면 그대로 실패합니다.

**정상 거절도 확인했습니다.** 사진 이름표, 프로젝트 이름, 선택한 모델의 새 평가 기록, 판정 기준 버전, 검사 영역 버전, 같은 관리자의 추가 판정이 바뀌면 각각 변경을 알리고 이전 카드를 실행하지 않았습니다. 새 평가는 같은 작업의 `evaluations`에 결과 한 건을 더하고 기준과 영역 버전은 시험 상태에서 한 번 올렸습니다. 진행 중인 실시간 검사를 다른 요청으로 중단한 뒤의 취소 승인, 이미 보관한 검사에 대한 보관 승인도 거절했습니다. 중복 승인, 다시 로그인, 재시작과 시간 제한은 F에 적었습니다. 전체 함수에 이 변경을 하나씩 모두 넣어 본 것은 아닙니다.

## B. 묻기만 했을 때 바뀌는 파일

개발 서버의 임시 프로젝트에서 `Everything.arguments → EveryTool.run → Runtime.action`을 사용했습니다. 관리자 한 계정으로 쓰기 도구 77개 중 별도 검토 대상인 `review_action`을 뺀 76개를 상태별로 요청했습니다. 설정 카드도 모두 거절했습니다. 실제 두 사람 확인은 켜지 않았습니다. 대역은 검출 모델과 응답 공급자입니다. 검사 전송 스레드를 끝낸 뒤 요청 직전과 각 호출이 끝날 때마다 시험용 자료 폴더, 사용자 자료 폴더와 등록한 입출력 폴더의 일반 파일을 비교했습니다. 새 파일과 사라진 파일, SHA-256, 바이트 수, 수정 시각을 확인했습니다. 대화가 쌓이는 `assistant.sqlite*`만 제외했습니다. 공유 메모리 파일도 세었습니다. 호출 중에 생겼다가 돌아오는 중간 쓰기까지 감시하지는 않았습니다.

- 사진 색인과 고정 결과가 없는 이전 상태, 검사·원장·목록을 각각 복원한 상태, 평가 결과를 대기시킨 상태는 각각 카드 54개, 거절 22개였습니다. 세 상태 모두 변경된 파일과 500 응답이 없었습니다. 복원은 SQLite 백업과 시작 시 대조를 거쳤습니다. 평가 대기는 같은 모델로 등록한 작업이 결과를 기다리는 상태입니다.
- 원장의 다른 행에 잘못된 바이트가 남은 상태에서 두 차례 모두 `reserve_import` 차례에 원장 파일 차이를 남겼습니다. 카드가 직접 쓴 것인지 확인하지 못해 이 관측만으로 결함으로 세지 않았습니다.
- 중단한 쓰기의 로그를 원장에만 남겼을 때 `review_region` 차례에 원장, 로그, 공유 메모리 파일이 달라졌습니다. `test_assistant_reads_change_nothing_2026_12_22.py::test_no_tool_moves_a_log_that_was_left_beside_a_store`는 저장소마다 로그를 함께 둡니다. `pass_releases._leave_logs`는 연결한 **모든** 파일 옆에 로그가 있을 때만 종료 시 합치기를 막습니다. 되돌리기로 결정 내용은 보존해도 파일은 달라집니다.

`read_form.collecting`이 처음 읽을 때 계산한 값을 모으고 `photo_pages.records → as_recorded`가 같은 조회에 반영합니다. 원장이 오래됐으면 `decision_records`가 `unsealed` 구간에서 임시 복사본의 누락된 표를 만듭니다. `pass_releases.trial`은 쓰기 연결로 실제 처리를 시도한 뒤 취소합니다. 검사와 원장에 함께 연결하는 이 경로는 읽기 전용 복사와 다릅니다. 등록부 전체의 모든 카드와 원래 화면의 표시값을 일대일로 비교하지는 못했습니다. 문자 판독 전용 도구, 설치되지 않은 엔진, 진행 중인 작업이나 지정 모델 등이 필요한 거절은 해당 조건의 실제 카드 검증에서 제외됩니다.


빈 프로젝트는 카드 26개, 거절 50개, 500 응답 0개였습니다. 비어 있어 성립하지 않는 사진·작업 번호도 포함했습니다. 첫 조회에서 `migration_admission.lock`이 바뀌었고 각 카드 차례에서는 차이가 없었습니다. 6번은 배경 전송을 끝내고 판정 취소 카드 한 장만 따로 요청해 확인했습니다. 개발 서버 Python 3.13에서 원장 크기는 같았고 해시와 수정 시각이 달라졌습니다. 원장 옆 쓰기 로그는 없어졌습니다. 판정 자체가 사라졌다는 증거는 없습니다.

## C. 승인하면 돌아오는 합격

`decision_preview._refuse_release`가 검사 판정과 영역의 실제 처리 함수를 `asking` 안에서 부릅니다. 검사 삭제는 `operation_preview._run → lifecycle.deletion_releases → _keep_words`입니다. `pass_releases.checked → released`가 저장을 되돌리기 전후로 `Stops(lasting=True)`를 묻습니다. 서버가 실제 승인에 응할 때는 `refusing`으로 다시 거칩니다. 처음부터 대상에서 빠진 1번은 두 번째 질문에도 걸리지 않습니다.

무작위 비교는 순서가 같은 6건의 다른 검사에 같은 화소를 넣고 어떤 검사에서 사람이 합격을 줬는지 바꿨습니다. 원래 불합격 판정과 새 합격이 부딪히는 상태입니다. 난수 시작값은 `20261229`입니다. 64가지 중 36개를 뽑아 판정 취소, 검사 삭제, 검출 영역 확인 해제에 각각 적용했습니다. `_counted`에 넘어간 판정 번호 집합과 반환한 총수를 기록했습니다. 별도 사본에 화면 요청을 보낸 뒤 `GET /decisions`의 합격 번호 집합에서 처리 전 합격을 뺐습니다. 이 시험의 영역 확인 해제는 검사 영역 설정 변경과 구별됩니다.

숫자를 돌려주는 `pass_releases` 호출이 없는 작업도 있습니다. 새 판정 기준은 `api.check_pass_rule → line_passes_return`에서 가능 여부만 확인합니다. 검사 영역 변경은 별도 설정 경로입니다. 운영 모델 지정과 이전 모델로 돌아가기는 `own_page.designation`에서 직접 처리하도록 안내합니다. 이 네 경우의 장수 예측과 실제 변경을 각각 대조할 수 없었습니다. 새 불량 이름표 보류를 없애는 경우와 사진 삭제는 A의 한 장 사례로 확인했습니다. 예측이 없다는 사실을 ‘0장’으로 세지 않았습니다.


**개발 서버에서 108개 상태 모두 일치했습니다.** 세 작업 각각 36개 상태에서 새 합격 116건씩, 총 348건을 대조했습니다. 번호 차이, 수량 차이와 판단 불가 응답은 각각 0건입니다. 동일한 화소의 조합을 시험했으므로 같은 파일명에 화소가 다른 1번, 학습 이후의 새 불량을 없애는 3번을 포함하지 않습니다. 처음에 복사 중 원장 대조가 겹쳐 실패한 시도는 제외했습니다. 전송을 끝내고 백그라운드 작업이 끝나기를 기다린 뒤 사본마다 시작 대조를 거쳐 다시 실행했습니다.

## D. 보류 이유가 여럿일 때

일반 조회의 `Stops._first`는 순서대로 처음 걸린 이유를 알려 줍니다. 승인 예측은 저절로 끝날 수 있는 이유를 보관했다가 더 오래 가는 이유가 있으면 그것을 택합니다. 모델 파일, 원장과 검사 대조, 쓰기 대기의 일시적 실패가 남은 합격은 `UNSURE`로 막습니다. `kept`는 근거가 같을 때의 재사용입니다. `proposed`는 아직 저장하지 않은 판정입니다. 설정 변경 가능성을 볼 때 `leaving`에서 개별 기록의 보류 조건을 제외하는 것은 설정만으로 열릴 가능성을 보수적으로 묻기 위해서입니다.

라인 자체 합격에 검사 영역 버전, 기준 버전, 다른 운영 모델을 여섯 순서로 겹쳤습니다. `/decisions`와 CSV는 여섯 번 모두 재검이며 화면용 코드가 `pass_rule_changed`였습니다. 기준 버전은 실제로 달라졌습니다. 같은 판정 시각 구간의 하루 집계는 합격 2건, 대기 0건으로 남았습니다. 이 차이는 `verdictout-report-2026-12-23.md:1336`의 S154에 이미 기록된 저장 판정 기준 집계입니다. `screen-operation-2-2026-12-27.md`의 S154도 나중에 재검으로 돌아간 자동 합격을 처음 합격으로 센다고 명시합니다. 이번 병합에서 새로 생긴 결함으로 세지 않았습니다. 오늘의 합격 수만으로 지금 내보낼 수 있는 수량을 알 수 없습니다.

변화 감지 보류와 학습 뒤 생긴 불량 이름표를 양쪽 순서로 걸었습니다. 두 순서 모두 `inspection`의 업로드·폴더·실시간 검사, `routes`의 한 장 예측과 `line_inference`의 새 라인 요청이 재검으로 끝났습니다. 사유는 실제로 남아 있는 `label_added_after_training`이었습니다. `copy_inspection → sorted_copy`와 실시간 감시의 자동 복사도 양쪽 순서에서 모두 재검 폴더에만 한 장씩 생겼습니다. 모든 보류 사유의 조합과 복사 도중에 보류가 바뀌는 경우까지 확인하지는 않았습니다.

## E. 기록의 수와 안내

- **7번 재현 순서**. 관리자 한 명의 양불 프로젝트에 라인 불합격 기록 한 건을 둡니다. `test_decision_summary.py::test_a_damaged_record_of_the_day_is_named_and_keeps_the_others_from_nobody[model-type]`처럼 모델 번호만 빈 배열로 손상시키고 판정 번호는 하이픈 없는 32자리로 둡니다. 해당 날짜로 `GET /api/v2/projects/{id}/decision-summary`를 요청하면 검사 1건, 불합격 1건, 재검 0건, 누락 0건이며 `unreadable`에 같은 번호가 나옵니다. 화면용 코드 `OperationOverview.tsx:1578`은 “판정 이력을 해석할 수 없는 사진 1장을 재검으로 셌습니다”를 표시하고 번호를 검사 번호로 써서 검사 화면으로 연결합니다. 그 링크의 `GET /api/v2/projects/{id}/inspections/{번호}`는 404였습니다. 불합격을 지키는 집계가 기존 시험의 기대값입니다. 문구와 링크는 코드로 확인했고 요청은 실제 시험용 서버로 보냈습니다.
- `operations-status`에서 처음에는 `unmatchedPasses`가 없었습니다. 한 장을 합격 처리하고 원장의 마지막 이력만 숫자로 바꾸면 한 건이 됐습니다. 검사·사진·판정 번호가 일치했고 검사를 다시 열면 200이었습니다. 두 사람 확인은 끈 상태였습니다.
- 이전 판에서 이어받은 합격 2건을 업데이트 대조로 돌려보냈습니다. `returnedInheritedDecisions`는 두 건의 검사와 사진 이름을 보냈습니다. 하나를 보관 후 삭제하자 누적 수는 2건, 항목은 1건이고 삭제한 검사 조회는 404였습니다. `carried.returned`의 수는 업데이트 당시의 수이며 삭제한 검사는 연결하지 않습니다. `RecordNotices.ReturnedNotice`는 그 차이를 검사 목록으로 안내합니다. 그곳에는 삭제한 검사의 요약만 남으므로 사진을 다시 확인할 수 있다고 해석하면 안 됩니다.

- **5번의 범위**. `test_decision_summary.py::test_last_request_uses_the_instant_not_fractional_precision_or_offset`는 서로 다른 시간대 표기를 허용합니다. 이번에는 같은 순간을 `2026-12-05T14:55:00+00:00`, `2026-12-05T23:55:00+09:00`로 저장했습니다. 하루 구간은 12월 5일 한국 시각 자정부터 다음 자정 직전까지입니다. 두 시각 모두 구간 안이지만 UTC 문자열과 비교하는 SQL에서 뒤 기록이 먼저 빠졌습니다. 현재 서버가 새로 기록하는 UTC 시각만 있는 원장에서는 이 문제를 확인하지 못했습니다. 다른 시간대가 남은 원장을 시험했습니다.
- `uncounted`와 `unreadable`을 구분하는 손상 15가지, 삭제·보관·라인의 목록과 JSONL·CSV 대조 한 가지가 통과했습니다. 삭제한 검사에만 CSV의 ‘삭제한 검사’ 열에 ‘삭제한 검사의 기록’이 들어갔습니다.
- `no_pass_reason`은 합격 기준을 정하지 못하는 세 경우 모두 검사 결과와 판정 검색에서 같은 사유를 전달했습니다. `comparisonScores`는 두 번째 모델의 준비·평가 사진·다른 분할·채점 오류 네 가지 거절에서 남지 않았습니다. 평가가 불량으로 아는 이름을 양품이 가져가는 요청은 거절됐습니다. 세 시험의 대역과 한계는 G에 적었습니다.
- 화면은 브라우저로 열지 않았습니다. 시험용 HTTP 요청과 화면 코드의 연결을 대조했습니다. `RunTimeline`의 승인 단추, `approvalPreview`의 값 검사, `ownPageLink`의 이동, `removalPreview`의 수량, `RecordNotices`의 항목과 링크를 중심으로 읽었습니다. 등록부와 병합 변경분을 따라 읽었으며, 분량이 큰 `runtime.py`, `api.py`와 도우미 화면 전체를 한 줄씩 검토하지는 못했습니다. 화면 동작에 관한 설명은 코드로만 확인했습니다. 역할별 접근과 두 사람 확인은 범위에서 제외했습니다.

## F. 중단한 대화와 다시 보낸 승인

`FakeProvider`가 결과 없음, 빈 최종 문장, 닫지 않은 JSON의 해석 오류, 등록되지 않은 함수, 목록 형태의 잘못된 인자, 도중에 끊긴 읽기 예외를 돌려주게 했습니다. 여섯 번 모두 실패 상태로 끝났고 매번 같은 프로젝트에서 다음 메시지는 완료됐습니다. 빈 답의 안내는 “모델의 질문이나 답변을 읽을 수 없어 중단했습니다. 작업 기록을 확인한 뒤 다시 요청하십시오.”였고 나머지는 “요청을 수행할 수 없어 중단했습니다.”였습니다. 실제 외부 응답이나 네트워크 스트림은 쓰지 않았습니다. 읽기 예외와 불완전한 JSON은 공급자 경계에서 재현했습니다.

`Runtime.pause`가 요청마다 새 번호를 발급합니다. `api.pending → Delivery.authorize → Runtime.event`가 성공한 뒤에만 실행을 깨웁니다. 재시작할 때는 `Runtime.__init__`이 진행 중이던 작업을 중단으로 끝내며 다시 보내지 않습니다. 서버 기본 대기 한도는 1,800초, 설정 상한은 14,400초입니다. 24시간을 실제로 기다리지는 않았습니다.

시간 한도를 3초로 줄이자 실행이 한도 도달로 끝나고 이전 승인 요청은 404였습니다. JSON이 아닌 일반 문자열, 결과의 앞부분만 있는 튜플, 사진 번호가 정수인 요청도 각각 실패한 뒤 다음 메시지가 완료됐습니다. 마지막 경우에는 사진 목록을 다시 확인하라고 안내했습니다.

로그아웃한 상태에서는 승인할 수 없었습니다. 같은 사람이 다시 로그인한 뒤 이전 승인 요청을 바로 보내면 409, 사건 목록에서 카드를 다시 받은 뒤 보내면 200이었습니다. 실행은 “요청을 수행할 수 없어 중단했습니다.”로 끝났고 두 사진이 남아 있었습니다. 새 메시지에는 다시 응답했습니다. 이 일반 문구만으로는 원래 세션이 끝난 사실을 알기 어렵습니다.

이름 변경 승인 요청을 두 번 보내면 200, 409 순으로 응답했고 승인 사건은 하나였습니다. 제품의 이름 저장이 끝나고 결과를 기록하기 직전에 대화 DB를 복제해 새 `Runtime`을 만들었습니다. 사본의 상태는 `interrupted`, 문구는 “서버가 재시작되었습니다. 접수된 작업의 결과를 확인하십시오.”였습니다. 실제 프로세스 강제 종료, 저장 중간의 정전, 외부 공급자와의 연결은 시험하지 않았습니다.

같은 관리자 계정의 다른 세션은 카드를 다시 받기 전에는 409였고, 받은 뒤에 승인하면 한 번만 변경됐습니다. 대기 중인 카드를 재시작 뒤에 보내는 기존 시험도 통과했습니다. 탭 사이에서 같은 순간에 누르는 경쟁은 따로 만들지 않았습니다.

## G. 병합 뒤 시험이 확인하지 않게 된 것

`git show --remerge-diff --format= ccb902f4ed -- backend web/src`의 수동 병합부와 `ccb902f4ed..820227a8ed`의 23개 커밋에서 바뀐 기대값을 추적했습니다. 아래는 시험을 읽은 결과입니다. 시험 범위가 줄었다는 사실만으로 제품 결함 수에 넣지 않았습니다.

- `fdca1506b3`의 `test_batch_join_2026_12_25.py::test_a_card_measures_the_operating_detector_and_keeps_nothing`은 측정값을 직접 만들어 `note_measurement`에 넘깁니다. 파일 대조도 항상 참입니다. 읽을 때 안 쓰는지와 저장 내용 일부는 보지만 측정 경로를 통과한 값과 미리보기의 기준 0.7, 미검 1개가 같은지는 더 이상 보지 않습니다.
- `820227a8ed`의 `test_first_card_after_training_2026_12_24.py::first_card`는 대기·진행 중에 더해 완료도 받습니다. 먼저 끝난 경우에는 학습 종료 기록이 쓰이기 직전에 만든 카드라는 전제가 사라집니다.
- 같은 커밋의 `test_crosscheck_assistant_door_2026_12_25.py::test_renaming_labels_preserves_the_operating_models_miss`에서 유일하게 엄격한 예상 실패 R186이 사라졌습니다. `label_names.refuse_other`가 평가에 쓰인 다른 이름을 가져가는 것을 막습니다. 양품 이름 변경이 409로 거절되고 처음 수와 이름이 그대로인지 확인합니다. 앞 두 번의 이름 변경은 거절되어도 다음으로 넘어갑니다. 예전 중간 상태인 미검 1/70과 네 번째 변경은 거치지 않습니다. 수리 없이 지운 예상 실패는 찾지 못했습니다.
- `1d44368675`의 `test_decision_summary.py`는 문법이 틀린 JSON 문자열을 잘못된 바이트로 교체했습니다. `test_pass_releases_2026_12_25.py::test_a_stop_that_lasts_is_named_before_one_that_ends`는 두 불합격 뒤에 합격을 줍니다. 예전 순서는 뒤의 불합격이 저장된 합격 자체를 재검으로 바꾸므로 같은 조건이 아닙니다. `test_assistant_after_the_join_2026_12_29.py`는 검색에 파일 이름을 넣었습니다. 빈 검색은 거치지 않습니다.
- `1c0642dfaa`에서 여러 대역이 `require_files`를 받아도 모델 종류만 확인합니다. `e4d4b7ef50`의 S492는 `run_policy`에 이유를 넣어 문장 전달을 봅니다. 실제 모델에서 그 이유가 생기는지는 다루지 않습니다. `545370f65a`의 R183은 `_score`를 대체해 비교 도중 거절됐을 때 앞 점수의 저장 여부를 봅니다. 실제 채점 함수 안에서의 쓰기는 이 시험으로 확인되지 않습니다.
- `00f8f4ea80`의 저장 직전 시험은 먼저 묻는 함수를 일부러 건너뜁니다. 뒤의 거절을 따로 보는 시험입니다. `a54fc01e45`의 잔여 로그 시험은 모든 저장소에 함께 로그를 두며 다시 만드는 공유 메모리 파일은 비교하지 않습니다. `1d44368675`의 `test_weak_model_no_pass_2026_12_25.py`와 `820227a8ed`의 `test_evaluation_sheet_basis.py`는 현재 버전에서 완화를 422로 거부하는지 본 다음 과거 상태를 만들 때만 `check_pass_rule`을 생략합니다. `test_damaged_results_pages_2026_12_25.py`도 분류 0.4의 기대값을 200에서 422로 바꿨습니다.
- 의도한 계약 변경도 구분했습니다. `8c774a9c75`, `52d3ad5fc2`는 하루 전체 거절 대신 빠진 수와 번호를 확인합니다. `fffff23585`와 `820227a8ed`는 AD-15에 맞춰 이름표 확인 요청에 카드와 저장 사유를 기대하지 않습니다. `820227a8ed`의 `test_crosscheck_astra_round2_2026_12_22.py`는 프로젝트를 먼저 열며 같은 커밋의 3차 시험은 첫 조회에서 운영 지정 이관을 기대합니다. 첫 조회까지 포함해 읽기 전용인지는 이 시험들이 보장하지 않습니다.

## 개발 서버 실행 내역과 한계

공유 개발 서버에서 `mvr`로 한 번에 한 실행, pytest 한 프로세스만 사용했습니다. 아래는 모두 합성 자료입니다. 같은 사례를 여러 번 실행했으므로 수를 합산하지 않았습니다. 전체 백엔드 묶음은 통합 시 실행하는 범위라 생략했습니다. 브라우저, GPU, 외부 공급자, 호스팅 실행은 사용하지 않았습니다. 제품 코드와 기존 시험에는 변경이 없습니다.

- 첫 탐색은 시작 부하 27.29에서 `--runxfail`로 7건 통과, 12건 실패, 건너뜀 0건이었습니다. 파일 복사 중 원장 대조와 빈 프로젝트 준비가 겹친 실패가 포함됐습니다. 아래 목록에서 판정 취소와 새 이름표 사진 삭제·제외 세 사례는 예상한 합격 전환이 없어서 결함에서 뺐습니다. 실패한 탐색용 시험 이름은 마지막 파일과 다를 수 있습니다.
- 두 번째 탐색은 시작 부하 22.95에서 `--runxfail -p no:mv_free_apps`로 45건 통과, 10건 실패, 건너뜀 0건이었습니다. 첫 실행과 겹치는 5건의 제품 실패는 동일했습니다. 준비 절차를 고친 비교와 빈 프로젝트 시험은 통과했습니다. 이때 기존 시험 7개 파일에서 28건, 새 파일의 탐색용 시험에서 17건이 통과했습니다. 탐색이 끝난 뒤 새 파일에는 제품 문제를 재현하는 엄격한 예상 실패만 남겼습니다.
- 이 두 실행 외에 명령 이름 `python`을 찾지 못한 시도와 병렬 실행 옵션 `-n`을 받지 못한 시도는 시험을 한 건도 시작하지 못했습니다. 개발 서버 환경의 인터프리터로 병렬 옵션 없이 실행했습니다.

**기존 시험을 고른 범위**. 아래 이름에 속하는 매개변수는 전부 실행했습니다.

```text
backend/tests/test_assistant_approval_delivery.py::test_a_card_shown_before_a_restart_cannot_be_approved_after_it
backend/tests/test_assistant_approval_delivery.py::test_another_session_must_receive_this_whole_card_before_approving
backend/tests/test_assistant_operation_preview.py::test_completed_by_another_user_is_a_change_after_approval
backend/tests/test_assistant_deletions.py::test_single_photo_approval_stops_if_the_label_changed
backend/tests/test_assistant_after_the_join_2026_12_29.py::test_the_assistant_says_why_a_model_never_passes
backend/tests/test_evaluation_identity_2026_12_29.py::test_a_refused_comparison_stores_nothing
backend/tests/test_crosscheck_assistant_door_2026_12_25.py::test_renaming_labels_preserves_the_operating_models_miss
backend/tests/test_decision_summary.py::test_the_files_say_which_decisions_are_of_a_deleted_inspection
backend/tests/test_decision_summary.py::test_a_damaged_record_of_the_day_is_named_and_keeps_the_others_from_nobody
backend/tests/test_decision_summary.py::test_a_row_of_the_day_that_is_no_record_is_named_too
```

**첫 탐색에서 실패한 전체 이름**

```text
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_line_pass_held_by_file_name[undo_inspection]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_last_new_defect_photo[delete_photo]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_line_pass_held_by_file_name[delete_inspection]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_delete_after_file_replacement[purge_excluded]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_last_new_defect_photo[exclude_photos]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_probe_counts[delete_inspection]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_delete_after_file_replacement[delete_photo]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_probe_files[fresh]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_delete_after_file_replacement[delete_photos]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_probe_counts[undo_inspection]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_probe_counts[review_region]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_last_new_defect_photo[patch_photo]
```

**두 번째 탐색에서 실패한 전체 이름**

```text
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_day_end_with_offset
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_preview_with_ledger_log_only
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_delete_after_file_replacement[purge_excluded]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_delete_after_file_replacement[delete_photos]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_field_card_without_revision[freeze_holdout]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_field_card_without_revision[send_candidate]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_delete_after_file_replacement[delete_photo]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_last_new_defect_photo[bulk_move]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_last_new_defect_photo[patch_photo]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_line_pass_held_by_file_name[delete_inspection]
```

**최종 시험 파일**

`mvr`에서 시작 부하 35.80일 때 기본 실행은 통과 0건, 예상 실패 10건, 일반 실패 0건, 건너뜀 0건이었습니다. 시작 부하 23.11일 때 같은 파일을 `--runxfail`로 실행해 통과 0건, 실패 10건, 건너뜀 0건을 확인했습니다. 모두 준비 단계가 끝나고 제품의 결과를 비교하는 `Finding`에서 실패했습니다. 아래는 두 실행의 공통 시험 이름입니다.

```text
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_field_card_without_revision[send_candidate]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_delete_after_file_replacement[delete_photo]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_field_card_without_revision[freeze_holdout]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_day_end_with_offset
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_delete_after_file_replacement[delete_photos]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_preview_with_ledger_log_only
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_delete_after_file_replacement[purge_excluded]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_last_new_defect_photo[patch_photo]
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_line_pass_held_by_file_name
backend/tests/test_crosscheck_assistant_merge_2026_12_29.py::test_last_new_defect_photo[bulk_move]
```

두 실행을 마친 뒤 개발 서버의 이 작업 폴더에서 실행 중인 프로세스를 확인했습니다. 확인용 셸만 남아 있었고 셸도 종료됐습니다. 직접 띄운 별도 서버, 자식 작업 또는 종료할 프로세스가 없었습니다. `mvr --drop`으로 이 작업의 개발 서버 사본과 임시 영역을 정리했습니다.
