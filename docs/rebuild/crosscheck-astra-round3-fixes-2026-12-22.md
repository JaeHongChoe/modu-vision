# 도우미 승인 카드 3차 교차 검토에서 고친 내용 · 2026-12-22

[3차 교차 검토](crosscheck-astra-round3-2026-12-22.md)의 R3-1부터 R3-21까지 고친 내용과 남은 한계입니다. 스물한 건을 하나씩 막지 않고 규칙 네 가지로 고쳤습니다. 규칙마다 장치가 하나, 같은 종류를 모두 확인하는 시험이 하나 있습니다.

1. **미리 보기, 도구의 조회, 반려한 카드는 아무것도 바꾸지 않습니다.** 예외는 없습니다.
2. **승인한 카드는 저장하는 거래 안에서 다시 대조합니다.**
3. **두 번째 확인은 검토 화면에서 합니다.** 도우미는 그 사진의 판정을 기록하지 않고, 첫 판정을 어디에서도 알리지 않습니다.
4. **카드는 저장한 뒤의 결과를 적습니다.** 그 결과는 저장할 때 결정하는 함수에서 가져옵니다.

## 규칙마다 둔 장치와 시험

| 규칙 | 장치 | 같은 종류를 모두 확인하는 시험 |
| --- | --- | --- |
| 1 | `read_form.py`. 도우미가 하는 요청은 승인한 호출 하나를 빼고 모두 읽기입니다. 읽는 동안 저장소는 읽기 전용으로 열립니다. 이전 형식은 임시 사본에서 읽고, 그럴 수 없으면 프로젝트를 먼저 열라고 알립니다(409 `project_open_required`). | `test_assistant_reads_change_nothing_2026_12_22.py` |
| 2 | 저장 함수의 잠금 안에서 부르는 대조 함수(`decision_records.check_before_save`, `store.check_before_update`, `prelabel.reviewed_targets`, `project_removal.reviewed_removal`)와 지정 거래 안의 재계산 | `test_assistant_cards_match_writes_2026_12_22.py`의 삭제 시험과 3차 재현 시험 |
| 3 | `decision_preview.py`의 거절 한 곳. 가림 판단은 `rc-guard-1`의 `access.py`와 `line_revision.py`를 그대로 옮겼습니다. | `test_assistant_second_check_2026_12_22.py` |
| 4 | 저장할 때 쓰는 판정 함수가 만든 결과(`outcome`)와 지금 기록의 판정(`standing`)을 서버가 카드에 따로 넣습니다. | `test_assistant_cards_match_writes_2026_12_22.py`의 라인 기록과 사진 표 |

도구 목록은 제품의 도구 등록부에서 읽습니다(`assistant_every_tool.py`). 새 도구를 추가하면 시험이 자동으로 부르고, 승인 도구가 카드까지 가지 못하면 실패합니다.

## 지적별 결과

| 번호 | 바뀐 동작 | 위치 | 시험 |
| --- | --- | --- | --- |
| R3-1 | 두 번째 확인 대상 사진에는 어떤 판정 카드도 내지 않습니다. 첫 판정을 한 사람은 자기 판정을 되돌리거나 불합격으로 바꿀 수 있습니다. | `decision_preview.py` | `test_second_reject_is_not_an_agreement` |
| R3-2 | 두 번째 확인을 맡은 사람에게는 역할과 관계없이 첫 판정과 그에 따라 움직이는 건수를 가립니다. | `access.py`, `inspection.py`, `runtime.py` | `test_manager_second_region_card_does_not_disclose`, `test_blind_second_provider_cannot_infer_from_singleton` |
| R3-3 | 결정 기록의 잠금 안에서 배정을 다시 봅니다. 다른 사람이 맡았으면 412로 거절합니다. | `decision_records.py`, `decision_preview.py` | `test_claim_taken_during_dispatch` |
| R3-4 | 보관 카드는 검사 파일을 읽기 전용으로 읽습니다. | `inspection_counts.py` | `test_declined_archive_does_not_upgrade_run` |
| R3-5 | 읽는 동안에는 중단된 접수 폴더를 정리하지 않습니다. | `inspection.py` | `test_missing_run_does_not_recover_other_staging` |
| R3-6 | 승인 대조를 통과하기 전에는 분할을 저장하지 않습니다. | `routes._approved_state`, `store.py` | `test_rejected_write_does_not_finish_partitions` |
| R3-7 | 모델 기본값이 바뀌었으면 초기화를 412로 거절합니다. | `settings_preview.py`, `store.py` | `test_threshold_file_changes_after_final_read` |
| R3-8 | **예상 실패로 남깁니다.** 크기와 수정 시각을 그대로 둔 채 바꾼 모델은 병합할 때 `rc-perf-1`의 내용 지문으로 닫습니다. | | `test_identical_stat_different_model` |
| R3-9 | **예상 실패로 남깁니다.** 같은 이유입니다. 다만 아래 답을 확인하십시오. 지금의 지문만으로는 닫히지 않습니다. | | `test_prelabel_validation_manifest_changes` |
| R3-10 | 사전 표시 대상 사진의 요약값을 작업을 만드는 잠금 안에서 대조합니다. | `prelabel.py` | `test_prelabel_expands_after_approval` |
| R3-11 | 현장 고정 평가의 비교를 지정 거래 안에서 다시 읽습니다. | `designation.py`, `drift_reference.py` | `test_field_comparison_changes_inside_designation` |
| R3-12 | 기다리는 확인은 결정 기록에서 한 번만 셉니다. 설정 카드는 기다리는 건수, 새로 뽑힐 건수, 라인 기록, 원본이 없는 건수를 나눠 적습니다. | `settings_preview.py`, `decision_records.py` | `test_waiting_count_does_not_drop_unreadable_photo` |
| R3-13 | 삭제 카드의 목록은 삭제가 훑는 목록에서 나옵니다. 학습 자료로 보관한 원본도 셉니다. | `project_removal.py` | `test_removal_counts_training_originals` |
| R3-14 | 번호는 여섯 자리 이상이며, 같은 프로젝트의 다른 모델과 구별될 때까지 늘립니다. | `display_names.py` | `test_colliding_model_numbers` |
| R3-15 | 조회는 이전 가져오기의 임시 자료를 지우지 않고 원본 이전을 시작하지 않습니다. | `routes._project`, `import_files.py`, `moves.py`, `original_transfer.py` | `test_explicit_read_does_not_recover_project` |
| R3-16 | 일반 검사자의 조회도 사진 색인을 만들지 않습니다. | `api.py`, `photo_pages.py`, `legacy_inputs.py` | `test_member_read_does_not_create_catalogue_index` |
| R3-17 | 도우미의 되돌리기는 화면의 되돌리기와 같은 경우에 받습니다. | `decision_preview.py` | `test_undo_after_two_decisions` |
| R3-18 | 두 번째 확인을 기다릴 기록은 합격으로 적지 않고 재검으로 남는다고 적습니다. | `decision_preview.py`, `decisionApproval.ts` | `test_line_pass_card_reports_pending` |
| R3-19 | 검토 동작의 이름은 `approval_labels.py`에서만 가져옵니다. | `approval_labels.py`, `describe.ts` | `RunTimeline.test.ts` |
| R3-20 | 카드를 만든 뒤 프로젝트의 파일이나 기록이 하나라도 바뀌면 삭제하지 않습니다. | `project_removal.py` | `test_new_photo_tag_between_last_read_and_write` |
| R3-21 | 카드는 지정할 때 고정할 평가를 계산해 보여 주기만 합니다. 고정은 지정 거래 안에서 하고 카드와 대조합니다. | `designation.py`, `designation_preview.py` | `test_declining_first_designation_does_not_freeze_results` |

서버 쪽 제품 변경은 `eb9544305`, 화면과 설명서는 `725aa7e86`, 시험은 `c4afea917`에 있습니다. 화면의 형식 오류와 남은 문구 시험은 `6ff816569`에서 바로잡았습니다. R3-21과 이어지는 이전 분류 엔진의 조회는 `b5c94b7f5`입니다. 시험은 모두 `test_crosscheck_astra_round3_2026_12_22.py`에 있으며, R3-19의 화면 쪽만 `RunTimeline.test.ts`에 있습니다.

### 진행 중에 추가된 두 가지

- **실물 촬영을 증명하지 못한 라인 기록(`capture`가 있는 기록).** 수정 전 동작에서 재현했습니다. 사진이 남아 있으면 도우미가 합격 카드를 냈습니다. 이제 합격과 실물 확인 진술은 사진 유무와 관계없이 “실물을 확인한 사람이 직접 기록해야 합니다.”로 거절합니다. 불합격 제안은 그대로입니다.
- **먼저 불합격으로 답한 기록의 합격 요청.** 카드는 저장한 뒤 그 부품의 판정과 그 사람의 의견을 따로 적습니다. 두 값 모두 서버가 보냅니다. 되돌리기와 이의 제기도 같은 방식입니다.

### 시험을 만들면서 찾아 함께 고친 쓰기

규칙 1의 시험이 검토에 없던 쓰기를 찾았습니다. 학습 예상 시간과 가속 상태, 라인 키, 이름표 임시 저장, GPU 설정은 첫 조회에서 저장소를 만들었습니다. 이름표 미리 보기는 프로젝트 폴더에 임시 파일을 만들었습니다. 내려받기 도구는 읽기 범위 밖에서 실행됐습니다. 서버 전체 주소(`/api/v2/server` 등)는 기본 프로젝트를 만들었습니다. 마지막 항목은 `scope.py`에서 고쳤으므로 화면의 요청에도 적용됩니다.

운영 추이와 결정 검색은 화면에서 추이를 연 적이 있어야 집계표가 생깁니다. 읽기 전용으로 바꾼 뒤 도우미의 추이 조회가 409로 끝났고, 관련 시험이 이를 찾았습니다. 이제 읽는 동안에는 임시 사본에서 집계합니다(`operation_trends.prepared`). 20초 안에 끝나지 않으면 수치를 내지 않고, 운영 현황을 열어 정리를 마치라고 안내합니다.

이전 분류 엔진으로 방금 학습한 모델은 화면이 결과를 한 번 연 뒤에야 도우미가 결과를 읽을 수 있었습니다. 이 엔진은 평가하면서 파일을 저장하기 때문입니다. 저장하지 않고 답하는 방식(`run_or_load_evaluation(keep=False)`)을 더했습니다. 평가 파일과 기록은 화면의 조회나 승인한 지정이 남깁니다.

## 3차 보안 검토의 S3-3

도우미가 설정 카드를 만들 때 사용자의 말을 정규식으로 다시 대조합니다. 공백을 허용하는 자리가 이어져 있어 비용이 공백 길이의 제곱으로 늘었습니다. 이제 대조하기 전에 이어진 공백을 한 칸이나 줄바꿈 하나로 줄입니다(`project_creation.plain`). 줄바꿈은 문장을 나누므로 남깁니다.

따옴표 대조에는 길이 상한을 두지 않았습니다. 상한보다 긴 인용문 안의 말이 지시로 읽힐 수 있기 때문입니다. 대신 마지막 닫는 따옴표 뒤에서는 인용문을 찾지 않으므로 비용이 길이에 비례합니다.

같은 문제가 비율, 양품 이름표, 팀 공유 대조와 `comparison_preview.requests_validation`에도 있어 함께 고쳤습니다. 개발자 장비에서 4,000자 한 건의 대조는 726밀리초에서 0.1밀리초로 줄었고, 시도한 모든 형태가 3밀리초를 넘지 않았습니다. 이전 코드와 새 코드를 무작위 문장으로 30만 번 비교했으며 답이 달라진 경우는 없었습니다. `test_one_assistant_message_does_not_hold_the_server_loop`의 예상 실패 표시만 지웠습니다. S3-1과 S3-2의 표시는 그대로입니다.

## 통합 예행에서 받은 다섯 가지

통합 예행 기록(`JaeHongChoe/int-rehearsal-1`)의 이 브랜치 항목에 대한 답입니다.

1. **두 번째 의견의 거절.** 이 브랜치에는 이미 `check_second`가 없고 `require_own_screen`이 있습니다. 다만 거절하는 문장과 `SECOND`는 이번 규칙 3의 한 문장입니다. 병합할 때 `rc-guard-1`의 함수로 맞춥니다. 뒤에 나온 두 결정, 곧 라인에서 온 기록에는 도우미가 어떤 제안도 하지 않는다는 결정(P4)과, 첫 의견이 가려진 계정에는 그 사진을 판정하지 않은 사진으로 다룬다는 결정(G9)은 **아직 넣지 않았습니다.** 지금은 라인 기록의 불합격 제안과 되돌리기 카드가 나옵니다.
2. **합격 카드의 0.4초.** 병합한 뒤에만 나타납니다. 병합할 때 시험의 공용 함수에 넣습니다.
3. **읽는 사이에 바뀐 운영 모델.** 고쳤습니다(`f7de23e56`). 첫 평가가 기록되면 미리 보기를 다시 읽는데, 두 번째 읽기가 다른 관리자의 변경을 처음 상태로 받아들였습니다. 이제 읽을 때마다 처음 읽은 운영 모델과 비교하고, 다르면 409 `designation_changed`로 거절합니다. 양품 이름표와 검사 영역에도 같은 틈이 있어 함께 막았습니다. 시험은 `test_designation_refuses_when_the_operating_model_changes_during_its_preview`와 새로 더한 `test_designation_refuses_when_a_setting_changes_between_two_readings_of_its_preview`(두 경우)입니다.
4. **추이 알림 시험.** 시험의 상태에 `designationHistory`를 더했습니다. 예행에서 고친 내용과 같습니다.
5. **`model_version.version`과 `model_binding.fingerprint`.** 병합할 때 하나로 합칩니다. `rc-perf-1`의 지문을 남기는 편이 맞습니다. R3-8이 그 지문으로 닫히기 때문입니다. R3-9를 닫으려면 지문에 `getitune-input.json`을 더해야 합니다.

## 바꾼 이전 시험

조건을 없앤 시험은 없습니다. 규칙이 달라진 곳만 새 규칙을 확인하도록 바꿨습니다.

| 시험 | 바꾼 내용과 이유 |
| --- | --- |
| 3차 `test_late_round_trip_on_second_opinion` | 두 번째 의견 카드를 전제로 했습니다. 거절을 먼저 확인하고, 같은 도구의 담당 해제로 같은 왕복 변경을 확인합니다. |
| 2차 `test_second_review_after_rule_change` | 위와 같습니다. |
| 2차 `test_blind_rejection_names_the_action` | 거절 문구에 내부 이름이 없는지 보고, 담당 해제 카드의 동작 이름을 확인합니다. 두 번째 불합격 카드는 이제 없으므로 그 카드의 ‘불합격’ 표기는 확인할 수 없습니다. |
| 2차 `test_label_after_independent_submission` | 도우미의 거절을 확인하고, 의견이 다르다는 기록은 화면의 요청으로 남깁니다. |
| 2차 `test_inspection_card_cannot_migrate_ledger` | 색인을 카드용 연결로 찾았습니다. 그 연결은 이제 임시 사본에서 색인을 채우므로 저장된 파일을 직접 봅니다. |
| `test_review_claude_astra_round2_2026_12_22.py`의 `test_waiting_photo_is_changed_by_its_first_person_or_the_second_check_only` | 거절 문구를 정해진 한 문장으로 확인합니다. |
| `test_assistant_project_removal.py`의 `test_project_removal_shows_archived_runs_and_delivery_counts_before_approval` | 카드에 새로 생긴 학습 원본 수(0)를 더했습니다. |
| `test_assistant_decision_preview.py`의 `test_sorting_label_ok_is_not_an_accept_and_a_failed_photo_never_passes` | 손으로 만든 검사 파일에 실제 파일이 항상 가진 `evidence` 표와 색인을 더했습니다. |
| `test_crosscheck_mutation_2026_12_17.py`의 `test_drift_alerts_are_sent_only_for_the_operating_model` | 지정 기록이 있어야 운영 모델로 인정하므로 상태에 빈 `designationHistory`를 더했습니다. |
| `RunTimeline.test.ts`의 두 번째 불합격 판정 | 승인 카드의 ‘불합격’ 대신, 검토 화면으로 안내하고 승인을 막는지 확인합니다. |
| `inspection.test.ts`의 재검 확정 한 줄 | 새 문구 “사진에 대한 의견을 기록했습니다.”와 저장한 뒤의 판정을 확인합니다. |
| `announce.test.ts`의 삭제 요약 두 곳 | 카드에 새로 생긴 학습 원본 수(0)를 더했습니다. |
| `manualPhrases.test.ts` | 설명서가 새로 인용한 서버 문구 두 개와 그 파일을 목록에 더했습니다. |
| `test_crosscheck_paths.py`의 `test_an_assistant_approval_is_that_persons_decision_and_never_the_second_persons` | `rc-guard-1`의 줄과 같게 했습니다. |

## 세 가지 질문에 대한 답

1. **화면의 조회 경로도 같은 정리를 합니까(R3-15)?** 그렇습니다. `routes._project`가 프로젝트 경로의 모든 요청에서 `import_files.recover`, `moves.recover`, `original_transfer.start`를 부릅니다. 화면의 GET 요청도 이전 가져오기의 임시 자료를 지우고 원본 이전을 시작합니다. 이 경로는 바꾸지 않았습니다. 도우미가 읽는 동안에만 부르지 않습니다.
2. **화면의 판정 요청에도 배정을 다시 보지 않는 틈이 있습니까(R3-3)?** 있습니다. 배정은 `access.enforce`에서 한 번만 봅니다. `inspection._commit_review`는 잠금 안에서 다시 보지 않습니다. 확인한 시점의 `fx-verdict-6`과 `rc-guard-1`에도 이 대조가 없습니다. 도우미의 승인만 `decision_records.check_before_save`로 막았고, 공용 경로는 이 확인 함수 말고는 바꾸지 않았습니다.
3. **보정에 쓰는 `getitune-input.json`이 `rc-perf-1`의 지문에 들어 있습니까(R3-9)?** 들어 있지 않습니다. `model_files.py`의 `SETTINGS`와 `WEIGHTS`에 이 파일이 없고, 그 브랜치의 `prelabel.py`는 파일을 직접 읽습니다. **R3-9를 닫으려면 지문에 이 파일을 더해야 합니다.**

`fx-evalsplit-1`에 전할 내용: 거절된 설정이 분할을 저장하던 원인은 `store.py`의 `read_state`가 읽는 중에 분할을 확정하는 것입니다. `transaction`은 이제 임시 사본에서 분할을 정리하고 변경과 함께 저장합니다. 승인 대조는 그보다 먼저 합니다. `read_state` 자체는 그대로이므로 화면의 조회는 여전히 분할을 확정합니다. 두 브랜치는 충돌 없이 합쳐집니다.

## 시험이 볼 수 없는 것

**규칙 1의 시험(파일 대조)**

- 16MiB 이상인 파일은 내용 대신 크기와 수정 시각만 봅니다.
- 서버 프로세스의 임시 폴더는 보지 않습니다. 이름표 미리 보기의 임시 파일이 그곳에 있습니다.
- 두 번의 목록 사이에 생겼다가 지워진 파일, 접근 시각, 외부로 보낸 요청은 보지 못합니다.
- 일반 사용자의 대화는 시작할 때 서버의 작업 대장에 자리를 하나 잡습니다. 시험은 이 쓰기만 따로 확인하고 허용합니다.
- 한 검출 프로젝트로 시험하므로, 문자 읽기나 이상 탐지 프로젝트에서만 열리는 카드와 시험 환경에 엔진이 없는 카드는 열지 못합니다. 그 도구와 이유는 시험의 `NO_CARD`에 있습니다. 일부 조회 도구는 자료가 없어 404나 422로 끝납니다.
- 원본 이전을 하는 작업 스레드는 멈추고 시험합니다. 그 스레드가 스스로 하는 쓰기는 대상이 아닙니다.

**규칙 3의 시험(첫 판정 비교)**

- 첫 판정이 합격일 때와 불합격일 때의 답을 비교합니다. 번호, 요약값, 시각은 지우고 비교하므로 그 안에 담긴 차이는 보지 못합니다. 응답 시간의 차이도 보지 않습니다.
- 검사 사진 한 장과 도구당 한두 가지 인수만 씁니다. 라인 기록의 두 번째 확인은 별도 시험이 봅니다.

## 실행한 시험

서버 쪽 시험은 모두 개발자 장비(`mvl`)에서 이름을 지정해 실행했습니다. 표의 앞 여섯 줄은 `b5c94b7f5`와 같은 제품 코드의 결과입니다.

| 시험 | 결과 |
| --- | --- |
| 3차 재현 시험 | 31건 통과, 2건 예상 실패(R3-8, R3-9) |
| 2차 재현 시험 | 42건 통과 |
| 직접 만든 검토 시험 두 파일 | `fix` 21건 통과. `round2` 15건 통과, 1건 예상 실패(두 사람 확인 비율을 낮출 때의 추첨 규칙. 판정 정리 브랜치와 병합할 때 닫힘) |
| 규칙별 시험 세 파일 | 규칙 1은 15건, 규칙 3은 6건, 규칙 2와 4는 26건 통과 |
| 운영 모델과 고의 결함 시험 | 155건 통과 |
| 지정, 검사 영역, 추이, 보관, 역할과 관련된 시험 | 1,342건 통과, 7건 건너뜀. 144건 통과, 6건 건너뜀 |
| 3차 보안 검토 파일과 관련 파일 네 개 | 102건 통과, 1건 건너뜀, 3건 예상 실패(S3-1 두 건, S3-2) |
| 평가 시험(`test_evaluation*`) | 248건 통과(운영 모델 시험 포함) |
| 화면 전체의 형식 검사, 문법 검사, 단위 시험, 빌드(`6ff816569`, GitHub Actions `mvg` 실행 51118490170) | 모두 통과. 단위 시험 2,029건 통과 |
| 서버 API 형식 생성기 두 개의 대조(개발 서버 `mvr`) | 커밋된 파일과 같음 |
| 리눅스에서 다시 실행한 열 파일(`6ff816569`, `mvg` 실행 51119326357): 재현 시험 두 파일, 직접 만든 검토 시험 두 파일, 규칙별 시험 세 파일, 3차 보안 검토, 고의 결함, 도우미 | 266건 통과, 6건 예상 실패, 1건 건너뜀, 실패 없음 |

장치를 껐을 때 시험이 실패하는지도 확인했습니다. 가림을 끄면 규칙 3의 시험이 `decisions` 도구의 차이로 실패합니다. 실물 촬영 거절을 끄면 그 시험이 실패합니다.

개발자 장비에서 `test_same_class_across_korean_folder_spellings…`(두 경우)와 `test_inspection_upload_limit_counts_photo_bytes…`가 실패합니다. 같은 장비에서 병합 전 커밋 `a88e7b84b`도 같은 세 건이 실패합니다. 이번 변경 때문이 아닙니다.

**실행하지 않은 것:** 백엔드 전체 시험, 브라우저 시험, 실제 언어 모델을 쓴 대화, GPU 추론.

## 바뀐 줄 수(`a88e7b84b` 대비)

| 파일 | 추가 | 삭제 |
| --- | --- | --- |
| `inspection.py` | 23 | 5 |
| `decision_records.py` | 98 | 22 |
| `designation.py` | 57 | 25 |
| `store.py` | 28 | 6 |
| `prelabel.py` | 39 | 10 |
| `display_names.py` | 18 | 3 |
| `review_queue.py` | 0 | 0 |

## 다른 브랜치와의 충돌

`6ff816569`를 각 브랜치의 머리와 합쳐 보았습니다(`git merge-tree`, 저장하지 않음).

| 브랜치 | 충돌한 파일 |
| --- | --- |
| `rc-guard-1`(`6f7f64cd5`) | `access.py`, `decision_records.py`, `inspection.py`, `operation_trends.py`, `decision_preview.py`, `administrator.md` |
| `fx-verdict-6`(`9e123be01`) | `access.py`, `decision_records.py`, `inspection_counts.py`, `operation_trends.py`, `decision_preview.py`, `runtime.py`, `administrator.md`, `decisionApproval.ts`, `describe.ts` |
| `rc-perf-1`(`b068b9be8`) | `acceleration.py`, `designation.py`, `inspection_counts.py`, `line_keys.py`, `routes.py`, `getitune_detection.py` |
| `fx-evalsplit-1`(`c8d1131f8`) | 없음 |
