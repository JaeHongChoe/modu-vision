# 도우미 브랜치에 합쳐진 기준의 수리 회차를 합친 기록 (2026-12-23)

`rc-astra-1`(`adac3b960`)에 합쳐진 기준의 새 머리 `3b8020416`을 병합 커밋 `25e68148f`로 합쳤습니다. 규칙은 [판정 정리 보고서](verdictout-report-2026-12-23.md)의 9–12, 16, 17, 19, 20절과 `553f8f880..3b8020416`의 커밋 설명을 따랐습니다. 합쳐진 쪽이 만든 틀은 그대로 두고 이 브랜치의 변경을 그 안에 넣었습니다. [앞선 병합 기록](crosscheck-astra-join-verdictout-2026-12-23.md)에서 이 문서와 다른 내용은 이 문서가 대신합니다.

## 핵심 파일 네 개의 충돌

| 파일, 자리 | 이 브랜치가 한 것 | 합쳐진 쪽이 한 것 | 남긴 것과 규칙 |
| --- | --- | --- | --- |
| `decision_records.py` 1, 불러오는 이름 | `read_form` | `record_recovery` | 둘 다 |
| `decision_records.py` 2, `attach` | 도우미가 읽는 동안에는 원장을 읽기 전용으로 붙임 | 바뀐 원장만 정리(`_sure`, `_shape(db, path)`) | 읽는 동안이면 먼저 읽기 전용으로 붙이고 끝냅니다. 그 밖에는 합쳐진 쪽의 순서 그대로입니다. 이름이 겹친 이 브랜치의 `_shape()`는 `_kept_names()`로 바꿨습니다. |
| `decision_records.py` 3, 두 사람 확인 | `second_check_counts` | `settled_check`, `settled_goods` | 둘 다. 건수는 합쳐진 쪽의 `current_check`로 셉니다(J5). |
| `decision_records.py` 4와 5, 문서를 거절하는 함수와 그 조회 | `require_settled_photos`: 기다리는 판정이 있으면 집계와 보고서 13개 경로를 거절 | `require_unmasked_document`: 보고서 세 경로만 거절하고, 읽을 수 없는 기록이 있어도 거절 | 합쳐진 쪽. 현재 판정과 건수는 누구에게나 같습니다(08:14 결정, 12절). |
| `field_evidence.py` 1, `apply`의 대기 건수 | 미리 보기에서는 쓰지 않음 | 같은 뜻의 조건(`previewing.get()`) | 합쳐진 쪽의 조건. 미리 보기에서 현장 확인 기록을 맞추지 않는 이 브랜치의 조건도 같은 표현으로 남겼습니다. |
| `field_evidence.py` 2, 등록한 검사 단위의 건수 | 등록하면 될 건수를 계산해 말함 | 미리 보기에서는 등록하지 않음 | 등록은 합쳐진 쪽 조건대로 하고, 건수는 이 브랜치의 계산으로 말합니다. 등록한 뒤의 값과 같습니다. |
| `inspection.py` 1, 불러오는 이름 | `model_version` | `unstarted` | 둘 다 |
| `inspection.py` 2, `attach_second_checks` | 첫 판정, 그 사유와 영역의 답을 비움 | 이름, 시각, 앞선 의견, 정리 기록과 기다린다는 표시를 비우고 지금 판정은 그대로 보임 | 합쳐진 쪽. 영역의 답도 의견이므로 다른 사람이 답한 영역만 비웁니다(`unanswered_regions(regions, reader)`). 지금 판정과 사유를 비우던 이 브랜치의 부분은 없앴습니다. |
| `review_queue.py` 1, 설정을 저장한 뒤 | 켤 때만 후속 작업을 부르고 승인 대조를 내려놓음(`store.after_approval`) | 켤 때와 끌 때 모두 부르고, 실패하면 의도를 기록에 남김. 승인 대조는 `second_check_raise.follow` 안에서 내려놓음 | 합쳐진 쪽. 같은 장치가 둘이 되므로 `store.after_approval`을 지웠습니다. 켜는 승인과 끄는 승인 모두 `follow` 안에서 대조를 내려놓습니다. |

충돌로 표시되지 않은 곳: 자동 병합이 `require_unmasked_document` 앞에 이 브랜치의 옛 준비 여섯 줄을 남겨 지웠습니다. 이 함수는 합쳐진 쪽과 글자까지 같습니다.

## 그 밖의 충돌

| 파일 | 남긴 것 |
| --- | --- |
| `access.py` | 합쳐진 쪽의 틀. 집계를 거절하던 이 브랜치의 함수(`require_settled_photos` 호출, `hides_field_figures`, `require_open_regions` 등)와 `review_reader`, `blind_reader` 사본을 지웠습니다. 도우미의 라인 카드가 묻는 `second_person_reader`만 남았고, 조건은 합쳐진 쪽의 `blind_reader`와 같습니다. |
| `inspection_counts.py` | 합쳐진 쪽의 `held`를 이 브랜치의 `shape`가 함께 돌려줍니다. |
| `operation_trends.py` | 이 브랜치의 `prepared` 안에서 합쳐진 쪽의 `decision_records.reading`을 씁니다. 읽는 사람이 원장을 만들지 않습니다. |
| `assistant/api.py` | 합쳐진 쪽의 `unstarted.settings`와 예외 처리 안에서 이 브랜치의 읽기 범위를 엽니다. |
| `assistant/decision_preview.py` | 아래 절 |
| `test_crosscheck_review_guard_2026_12_20.py` | 합쳐진 쪽 그대로. 409를 받아들이던 여섯 줄을 지웠습니다. |
| `administrator.md` | 합쳐진 쪽 문단에 승인 카드의 건수 설명을 넣었습니다. |
| `messages.assistantLocal.ts` | 되돌리기 문장은 합쳐진 쪽, `saved` 문장은 이 브랜치 |
| `generated.ts` | 합쳐진 쪽을 받고 개발 서버에서 다시 만들었습니다. 결과가 합쳐진 쪽과 같습니다. `assistant-coverage.md`는 다시 만들자 14줄이 바뀌었습니다. |

### 두 번째 확인을 기다리는 사진의 카드

- 기다린다는 사실을 보지 않는 사람(앞선 판정을 가린 프로젝트의 검사자): 기다리는 합격은 보통 재검입니다. 카드도 아무도 판정하지 않은 사진의 카드와 같고, 승인하면 서버가 그 사람의 두 번째 의견으로 기록합니다(12절, `review_queue.second_in_review`). 거절하면 먼저 판정한 사람이 있다는 뜻이 됩니다. 첫 불합격은 누구에게나 불합격이므로 카드에도 불합격으로 나옵니다. 이름은 없습니다. 합쳐진 쪽이 카드에 넣던 `blind` 표시는 화면이 읽지 않고 응답에서 첫 사람이 있다는 것을 알리므로 넣지 않습니다.
- 기다린다는 사실을 보는 사람(담당자, 관리자, 가림을 끈 프로젝트의 모든 사람): 지금처럼 409로 거절하고 검토 화면으로 안내합니다(R3-1).
- 라인 기록: 가림이 켜져 있으면 검사자에게는 재검 중인 모든 라인 사진에 같은 거절이 나옵니다. 바꾸지 않았습니다.

**결정(2026-12-24).** 두 사람 확인을 켠 동안 합격 카드는 “두 사람이 합격으로 확인한 사진만 합격이 됩니다.”라고 말하고, 기록한 뒤의 판정을 미리 말하지 않습니다. 이 문장은 누가 먼저 확인했는지와 관계없이 맞고, 그 사실을 알리지도 않습니다. 승인한 뒤에는 기록된 판정을 표시합니다. 서버도 카드에 `outcome` 대신 `needsTwoPeople`만 보냅니다. 두 값이 함께 오거나 둘 다 없으면 화면은 승인을 막습니다.

예외는 하나입니다. 장비가 스스로 합격으로 답한 라인 기록은 한 사람이 확인해도 합격 그대로이므로(J6), 카드는 “기록한 뒤에도 합격 상태입니다.”라고 말합니다. 이 카드는 라인 경로와 자동 합격이 모두 열려 있을 때만 나올 수 있으며, 첫 후보에서는 둘 다 닫혀 있습니다. J6를 그대로 둘지는 자동 합격 계획에서 정하고 카드는 그 결정을 따릅니다.

장비가 불합격으로 답한 라인 기록은 한 사람의 합격으로 바뀌지 않습니다. 이 카드도 위의 문장을 쓰며, 지금 판정이 불합격이라는 줄은 그대로 있습니다. 전에는 기록한 뒤에도 불합격이라고 말했습니다.

시험: `test_with_the_check_on_one_card_alone_tells_a_pass`(두 카드), `test_a_pass_through_the_assistant_stands_on_two_people`(카드를 끝까지 승인), `RunTimeline.test.ts`.

**남은 차이.** 앞사람이 합격으로 확인한 사진을 검사자가 불합격으로 승인하면, 카드는 불합격이라고 말하지만 두 의견이 갈려 기록은 재검이 됩니다. 앞선 머리와 합쳐진 쪽에도 있던 차이이며 바꾸지 않았습니다. 사실대로 말하면 먼저 확인한 사람이 있다는 것이 드러납니다. 어느 쪽도 합격은 아닙니다.

### 병합하면서 찾은 카드의 결함 두 가지

**저장하지 않은 합격.** 합쳐진 쪽의 새 조건 `ledger_agrees`는 원장의 기록도 합격인지 봅니다. 카드는 아직 저장하지 않은 합격에 대해 묻기 때문에 원장에는 그 기록이 없고, 두 사람 확인을 끈 프로젝트에서도 카드가 “재검으로 남는다”고 답했습니다. 저장한 결과는 합격이었습니다. `test_photo_card_tells_the_verdict_that_the_photo_will_have`의 두 경우가 찾았습니다. `pass_stops.Stops.photo`에 `proposed`를 더해, 저장할 때 함께 쓰이는 그 기록 한 가지만 묻지 않습니다. 검사와 원장이 어긋난 경우와 나머지 조건은 그대로 묻습니다. 저장된 합격을 읽는 곳은 바뀌지 않습니다.

**비운영 검사에서 기다리는 합격.** 운영 모델이 아닌 모델로 검사한 사진에서는 합격 조건을 묻지 않으므로, 두 번째 사람을 기다릴 합격인데도 카드의 결과가 합격이었습니다. 목록은 재검으로 보입니다. 이제 기다리는 합격의 결과는 언제나 재검입니다. 새로 쓴 `test_an_inspector_is_told_the_verdict_and_not_that_somebody_was_first`가 찾았습니다. 앞선 머리에도 있던 결함입니다.

## 시험이 찾은 결함 두 가지

**잠금 파일 때문에 거절된 프로젝트 삭제 승인.** 삭제 카드는 프로젝트의 파일 목록을 요약해 두고, 승인할 때 그대로인지 비교합니다. 통보 회차는 처음 도는 때에 빈 `alert-delivery.lock`을 만듭니다. 카드를 만든 뒤에 만들어지면 아무도 바꾸지 않은 프로젝트의 승인이 412로 거절되었습니다. 여유가 적은 실행 환경에서 `test_no_project_removal_after_a_concurrent_change`의 두 경우와 `test_only_confirmed_removal_returns_a_minimal_receipt`의 두 경우가 때때로 실패한 이유입니다. 바뀐 항목을 적는 임시 시험으로 확인했고 그 시험은 지웠습니다. 이제 이름이 `.lock`으로 끝나고 크기가 1바이트 이하인 파일은 비교하지 않습니다(Windows에서는 1바이트입니다). 내용이 있으면 이름과 관계없이 비교합니다. 새 시험: `test_a_lock_that_the_server_makes_meanwhile_does_not_refuse_the_removal`. 같은 파일의 두 단언에는 실패할 때 보일 내용만 더했습니다.

**판정 기록이 없는 프로젝트의 추이.** 합쳐진 쪽의 `reading`은 기록이 없는 프로젝트에 빈 사본을 주고, 이 브랜치의 사본은 쓰기를 막습니다. 그래서 추이 화면과 기록 검색이 409로 답했습니다. 병합하면서 이 브랜치가 만든 결함입니다. `operation_trends.prepared`가 그런 프로젝트의 집계를 저장하지 않는 사본에서 끝냅니다. 원장은 만들지 않습니다. `test_quiet_ledger…::test_a_project_that_nobody_decided_in_has_no_ledger`와 `test_v2_operation_trends…::test_open_line_reviews_are_all_dates_excluding_trials_and_resolved_records`가 찾았습니다.

## 되돌려 보낸 판정의 세 가지

1. **영역 카드의 문구 시험.** `RunTimeline.test.ts`에 `expect(html).toContain('사진과 표시된 영역');`를 되돌려 놓았습니다. 앞선 회차에서 지우고 적지 않은 것이 잘못이었습니다. 제품의 문구는 바뀐 적이 없습니다.
2. **현재 판정과 건수는 누구에게나 같습니다(08:14 결정).** `access.py`와 `decision_records.py`는 합쳐진 쪽입니다. 기대가 따라 바뀐 시험은 아래 표에 있습니다. `/home`의 `awaitingReviewCount`, `reviewCount`와 `unconfirmedPassCount`를 이 머리에서 다시 읽었습니다. 앞의 두 값은 누구에게나 기다리는 합격을 포함하고, `unconfirmedPassCount`는 그 일부이며 두 번째로 확인할 수 있는 검사자에게는 없습니다. 도우미는 이 값을 더하거나 빼지 않고 그대로 넘기며, 도움말(`tool_help.py`)은 합쳐진 문장으로 같은 내용을 말합니다.
3. **켜기와 끄기 모두의 후속 작업.** 합쳐진 쪽의 `second_check_raise.follow`가 자기 안에서 승인 대조를 내려놓으므로 두 방향 모두 412로 끝나지 않습니다. 이 브랜치의 `store.after_approval`은 지웠습니다.

`S3-1` 두 건과 `S3-2`의 담당은 `rc-admin-1`입니다. 그 브랜치가 표시를 이미 지웠고 이 브랜치보다 먼저 합쳐지므로, 여기서 표시를 고치면 충돌만 생깁니다. 표시는 그대로 두었고 병합 차례에 없어집니다.

## 기대가 바뀐 시험

| 시험 | 이전 | 지금 | 규칙 |
| --- | --- | --- | --- |
| 3차 `test_blind_second_provider_cannot_infer_from_singleton` | 기다리는 불합격이 집계에서 드러나면 실패 | 집계는 첫 판정을 한 사람의 화면과 같은 `NG` 1장이고, 이름은 없습니다. | 08:14 |
| `test_assistant_second_check…::test_no_tool_tells_the_first_verdict_to_whoever_holds_the_second_check` 두 경우 | 첫 합격과 첫 불합격의 답이 모든 도구에서 같음 | 아래 두 시험으로 나눴습니다. | 08:14, 12절 |
| 같은 파일 `test_an_inspector_is_told_the_verdict_and_not_that_somebody_was_first` | 없음 | 모든 도구의 답이 첫 합격이 있는 사진과 아무도 판정하지 않은 사진에서 같습니다. 변경 번호는 비교에서 뺍니다. 남는 차이는 두 도구뿐이며 시험이 이름으로 적습니다. 확인할 일 목록의 항목 종류와 건수(`review_queue`, `rc-guard-1`과 합칠 때 한 곳이 됩니다)와, 기다리는 의견이 있을 때의 보고서 거절(`download_report`, 합쳐진 쪽의 규칙)입니다. 첫 불합격은 불합격이고 건수는 담당자와 같으며, 판정한 시각은 어느 답에도 없습니다. | 08:14, 12절 |
| 같은 파일 `test_a_manager_gives_the_second_opinion_on_the_review_screen` | 위 시험의 한 부분 | 담당자에게는 모든 판정 도구가 같은 안내로 거절합니다. 기록은 바뀌지 않습니다. | R3-1 |
| 같은 파일 `test_one_damaged_record_does_not_stop_the_card_of_the_setting` | 없음 | 읽을 수 없는 기록 세 가지가 있어도 설정 카드의 건수가 그대로입니다. | 기록 하나가 나머지를 막지 않음 |
| `test_crosscheck_review_guard…::test_second_reviewer_cannot_read_first_verdict[assistant]` | 409도 받아들임 | 합쳐진 쪽 그대로: 카드의 지금 판정이 불합격이고 이름이 없습니다. | 12절 |
| 6차 `test_blind_assignee_with_management_access` | 이 브랜치의 넓은 가림으로 통과 | 합쳐진 쪽 그대로이며 엄격한 예상 실패 표시(R6-27)가 돌아왔습니다. `rc-guard-1`의 `blind_reader`가 닫습니다. | G9 |
| `test_assistant_trends…::test_a_reading_counts_earlier_records_without_storing_the_index` | 서버의 첫 대조(`carried.compare`)가 끝난 뒤 원장의 내용을 비교 | 통보를 위한 첫 대조(`notice_follow.first_start`)도 끝난 뒤 비교합니다. 단언은 그대로입니다. | 합쳐진 쪽의 새 회차. 읽기가 쓴 것이 아님 |

화면이 보내지 않는 `override=True`를 보내는 이 브랜치의 시험은 `test_blind_second_override_does_not_pass_rejected_part`(R2-20) 하나입니다. 화면을 거치지 않은 요청이 합격을 만들지 못하는지 보는 시험이므로 그대로 둡니다. 화면과 같은 요청은 `test_assistant_second_check…`가 보냅니다.

## 남은 표시

- R3-8, R3-9(`test_crosscheck_astra_round3…`): 담당은 `rc-perf-1`의 내용 지문입니다. 병합 차례에 닫습니다.
- S3-1 두 건, S3-2: 담당은 `rc-admin-1`입니다.
- 라인 출구의 `AT_ITS_TURN` 두 건, R6-27, 합쳐진 시험의 나머지 표시: 합쳐진 쪽의 것이며 바꾸지 않았습니다.

## 모든 브랜치의 규칙

- **(a)** 위에 적었습니다.
- **(b)** `second_check_counts`가 모든 판정 기록을 읽습니다. 읽을 수 없는 기록은 기록 번호를 로그에 남기고 건너뜁니다. 그런 기록은 어느 설정에서도 합격이 아닙니다.
- **(c)** 이 브랜치가 더한 코드는 저장된 근거(`evidence.details`)의 키를 번호나 이름으로 바로 읽지 않습니다. 시험을 더할 자리가 없습니다.
- **(d)** 사진과 라인 기록의 카드는 `pass_stops`에 묻습니다. 해석할 수 없는 기록은 합쳐진 `current_check`와 `inspection_check_outcomes`가 재검으로 답합니다.
- **(e)** 이 브랜치가 시작할 때 프로젝트마다 하는 일은 이전 지정의 기록(`designation.migrate_all`) 하나이고, 프로젝트마다 예외를 따로 잡아 폴더 이름을 로그에 남깁니다. 끝내지 못한 프로젝트는 운영 모델이 없는 것으로 읽혀 그 검사가 비운영 검사가 됩니다. 실시간 검사와 라인 판정은 시작되지 않습니다.
- **(f)** 이 브랜치의 문구에는 업그레이드 뒤의 해결 방법으로 다시 평가하라고 권하는 문장이 없습니다.

## 추가 목록(ADDITIONS)의 이 브랜치 줄

| 줄 | 답 |
| --- | --- |
| 42 | 의견 읽기(`opinions.py`)는 이 브랜치에 사본이 없습니다. `blind_reader` 사본은 이번에 지웠습니다. 모델 지문(`model_version.version`)은 `rc-perf-1`이 들어온 병합 차례에 바꿉니다. |
| 56 | V12 시험 두 건은 병합 차례에. 사진을 연 기록을 요구하는 브랜치가 아직 바탕에 없습니다. |
| 131 | 병합 차례에. 가속을 측정 전용으로 바꾼 커밋이 이 머리에 없습니다. |
| 144 | 했습니다. 카드의 지금 판정은 `pass_stops`에 묻습니다. |
| 283 | 남은 표시와 이유는 위에 있습니다. |
| 311, 312 | 병합 차례에. 고정 장치와 `durations.py`, `routes.py`의 상대 쪽이 아직 바탕에 없습니다. |
| 339 | 건수만 적은 줄입니다. |
| 439 | 했습니다(위의 표). |
| 458 | 했습니다(영역 카드, 앞선 병합). |
| 459 | `au-manual-b`의 일입니다. |
| 668 | 했습니다(되돌려 보낸 판정 2). |
| 687, 695 | 했습니다(되돌려 보낸 판정 세 가지). |
| 755, 806, 817, 829, 853, 861, 873, 888, 947 | 바탕을 합치는 사람이나 검토자의 줄입니다. 853의 조건 `created(db)`는 이 브랜치에 그대로 있습니다. |
| 19:14의 두 결정 | 첫 불합격을 숨기지 않는 것과 보고서를 거절하는 것 모두 이 머리의 동작과 같습니다. |
| 19:36, 19:49 | 합쳐진 쪽 저자가 고치는 중입니다. 새 머리가 정해지면 차이를 합칩니다. |

## 실행 결과

이 문서를 뺀 코드의 머리는 `a5638a974`입니다. 모두 고른 파일만 실행했습니다.

| 곳 | 대상 | 머리 | 결과 |
| --- | --- | --- | --- |
| 외부 실행 51337396653 | 이 브랜치의 시험 18개 파일(`test_one_verdict_at_every_exit.py` 포함), `test_quiet_ledger…`, `test_v2_operation_trends.py` | `a5638a974` | 통과 750, 실패 0, 예상 실패 33, 건너뜀 4 |
| 외부 실행 51325471829 | 병합이 고친 파일을 다루는 합쳐진 쪽의 시험 40개 파일 | `fde7f1b65` | 통과 1519, 실패 2, 예상 실패 5, 건너뜀 12. 실패 2건은 위의 추이 결함이며, 두 파일은 `a5638a974`에서 모두 통과했습니다. 나머지 38개 파일은 다시 실행하지 않았습니다. |
| 외부 실행 51348028738 | 웹 형식 검사, 린트, 단위 시험, 빌드 | `a5638a974` | 성공 |
| 외부 실행 51348548869 | `e2e-team`: `second-check`, `waiting-pass`, `review-claude-guard`, `line-review` | `a5638a974` | 통과 6, 실패 0 |
| 외부 실행 51350073142 | `e2e-http`: `review-state`, `apply`, `viewer`, `line-review`, `line`, `assist`, `trends`, `operation`, `operation-review-order`, `result-correction`, `organize` | `a5638a974` | 통과 43, 실패 0, 건너뜀 4(`assist.spec.ts`의 전용 엔진이 필요한 경우) |
| 개발 서버 `thirteenth-1.txt` | `test_assistant_project_removal.py`, `test_assistant_trends.py` | `a5638a974` | 통과 21 |
| 개발 서버 `thirteenth-2.txt` | `test_quiet_ledger…`, `test_assistant_reads_change_nothing…` | `a5638a974` | 통과 22 |
| 개발 서버 `twelfth-2.txt` | `test_v2_operation_trends.py` | `a5638a974`와 같은 `operation_trends.py` | 통과 53 |
| 개발 서버 `second-2.txt` | 2차와 3차 시험 | `28d611bc3` | 통과 73, 예상 실패 2 |
| 개발 서버 `fourteenth-1.txt` | `test_review_security_third*` 세 파일(외부 실행이 받지 않음) | `a5638a974` | 통과 7, 예상 실패 4 |
| 개발 서버 `fourteenth-2.txt` | `test_second_opinion*` | `a5638a974` | 통과 11 |
| 개발 서버 `generators-2.txt` | 생성 파일 세 가지의 `--check` | `a5638a974` | 모두 최신 |

개발 서버의 파일은 `/tmp/rc-astra-1/`에 있습니다. 같은 폴더의 다른 파일은 고치는 동안의 실행이며, 실패가 적힌 것(`second-1`, `third-1`, `fourth-1`, `fifth-1`, `fifth-2`, `sixth-1`, `twelfth-1`)은 위의 결함과 새 시험의 잘못이고 모두 고쳤습니다. 외부 실행 51308937011은 58개 파일을 한 번에 돌리다 실행 환경이 멈춰 결과가 없습니다. 51318891216(`4e8d71c39`, 통과 682, 실패 5)과 51334624591(임시 시험, 통과 36, 실패 7)의 실패는 카드의 결함과 잠금 파일입니다.

**실행하지 않은 것.** 백엔드 전체 시험, 브라우저 전체 시험, 실제 언어 모델을 쓰는 도우미, GPU 학습, Windows 설치본.

## 합쳐진 기준의 마지막 머리(`d07536ddf`)

병합 커밋은 `389101bfc`입니다. 세 파일이 충돌했습니다.

| 파일 | 남긴 것 |
| --- | --- |
| `decision_records.py`, `attach_preview` | 이 브랜치의 틀(읽기 전용, 사본). 합쳐진 쪽의 `record_recovery.as_text`를 맨 앞에서 부르므로 파일을 그대로 읽을 때, 원장이 없을 때, 사본을 채우기 전 모두에 적용됩니다. 읽을 수 없는 기록은 사본에서 `null`로 둡니다. 그대로 옮기면 중간에서 끊긴 기록 하나가 색인을 만들지 못하게 합니다. 어느 쪽도 원장 파일을 바꾸지 않습니다. |
| `pass_stops.py`, `Stops.photo` | 합쳐진 쪽의 `field_evidence.assigned(item).get("config")`와 이 브랜치의 `proposed` |
| `operation_trends.py` | 불러오는 이름 둘 다 |

`second_check_counts`는 `current_check`를 거쳐 합쳐진 쪽의 `legible`을 묻습니다. 서명이 없는 합격을 세지 않는지 `test_one_damaged_record_does_not_stop_the_card_of_the_setting`에 더했습니다. 손상된 바이트는 `test_one_damaged_byte_in_the_ledger_ends_no_card`가 봅니다.

사용 설명서의 `inspector.md`(검사 사진의 두 사람 확인)와 `quality.md`(도우미의 판정 카드 1번과 6번)를 실제 동작에 맞췄습니다.

기대가 바뀐 시험: `test_line_card_tells_the_verdict_that_the_record_will_have`, `test_photo_card_tells_the_verdict_that_the_photo_will_have`, `test_an_inspector_is_told_the_verdict_and_not_that_somebody_was_first`, `test_the_approval_card_says_what_the_server_does`와 `RunTimeline.test.ts`의 두 시험. 두 사람 확인을 켠 합격 카드의 `재검(두 사람 확인 대기)` 대신 문장이 있고 `outcome`이 없는지 봅니다(2026-12-24 결정).

## 두 번째 확인 브랜치(`b4e72033c`)와 되돌리기 카드 (2026-12-24)

병합 커밋은 `3f164955e`(부모 `c8881ed24`, `b4e72033c`)입니다. `rc-guard-1`(`d2cfe0b3a`)도 이 병합으로 들어옵니다. 규칙은 [두 번째 확인 보고서](secondcheck-report-2026-12-24.md)를 따랐습니다. 아래에서 “합친 쪽”은 `b4e72033c`입니다.

### 충돌한 여섯 파일

| 파일, 자리 | 남긴 것 | 이유 |
| --- | --- | --- |
| `access.py` | 합친 쪽의 묶음 전체(`plain_reader`, `blind_reader`, `unaware`, `holds_second_check`, `require_own_answer_first` 등), 이 브랜치의 `second_checks(state)` | 가리는 규칙은 한 곳에만 있어야 합니다. `second_checks`는 확인을 끈 뒤에도 기다리는 라인 기록을 봅니다. |
| `access.py`, `second_person_reader` | **양쪽과 다름.** 이름과 쓰임은 이 브랜치, 조건은 합친 쪽의 `blind_reader(project, state, actor)` | 사본이던 조건을 지웠습니다. 두 번째 확인을 맡은 담당자도 이제 가려지므로 전보다 엄격합니다. |
| `decision_records.py` 1 | 이 브랜치의 `second_check_counts`, 합친 쪽의 `opinion_basis` | 서로 다른 함수 |
| `decision_records.py` 2 | 합친 쪽 | `unanswered_regions`는 같고 `part_check`, `photo_part_checks`가 더 있습니다. |
| `inspection.py`, 불러오는 이름 | **양쪽과 다름.** `read_form`(이 브랜치)과 `shown`(합친 쪽) 둘 다 | 둘 다 쓰임 |
| `inspection.py`, `attach_second_checks` | **양쪽과 다름.** 이 브랜치의 틀에 합친 쪽의 `row.pop("partCheck", None)` | 부품 확인 표시만 남으면 누군가 먼저 확인했다는 것이 드러납니다. |
| `decision_preview.py`, 상수 | 이 브랜치의 거절 문구와 `needsTwoPeople`, 합친 쪽의 `PART_STATEMENT` | 서로 다른 값 |
| `decision_preview.py`, `_from_line` | 이 브랜치의 틀에 합친 쪽의 `current` | 라인 기록의 지금 판정을 합친 쪽이 읽는 대로 읽습니다. |
| `decision_preview.py`, `_from_inspection` | **양쪽과 다름.** 가리는 방법은 합친 쪽의 `plain`(이 브랜치의 `_hidden`과 `unsaid`는 지움), 합격 카드의 문장과 `outcome`은 이 브랜치 | 가림은 합친 쪽의 규칙이고, 합격 카드가 결과를 미리 말하지 않는 것은 2026-12-24 결정입니다. |
| `decision_preview.py`, `decision_preview()` | **양쪽과 다름.** 합친 쪽의 순서와 `is_pass` 안에 이 브랜치의 `_refuse_second_opinion`, `standing`, `claimed_by_other` | 기다리는 합격은 그 사실을 모르는 사람에게 보통 재검 카드이고, 기다리는 불합격은 409로 거절합니다. |
| `administrator.md`, `quality.md` | **양쪽과 다름.** 합친 쪽의 문단에 승인 카드의 건수를 말하는 이 브랜치의 문장 | 두 문장 모두 지금 동작과 맞습니다. |

병합 커밋에서 양쪽 부모와 다른 줄은 `access.py` 1곳, `inspection.py` 2곳, `decision_preview.py` 2곳(위의 두 함수), 설명서 두 문단과 아래의 `project_removal.py` 2곳(불러오는 이름, `RECORDS`)입니다. `git show --cc 3f164955e`로 볼 수 있습니다. 그 명령이 함께 보이는 `approval_revision.py`, `settings_preview.py`, `inspector.md`, `settingsApproval.ts`, `manualPhrases.test.ts`에는 양쪽의 줄이 나란히 있을 뿐 새로 쓴 줄이 없습니다.

`project_removal.py`는 충돌하지 않았지만 고쳤습니다. 합친 쪽은 어느 계정에 사진을 보냈는지를 프로젝트 폴더의 파일(`shown.FILE`)에 적습니다. 삭제 카드를 띄운 동안 누가 사진 한 장을 열면 이 파일이 생기거나 바뀌어 승인이 거절됩니다. 사람의 기록이 아니므로 비교에서 뺐습니다. 시험: `test_a_photo_that_somebody_opens_meanwhile_does_not_refuse_the_removal`.

합친 쪽의 규칙은 약해지지 않았습니다. 이 브랜치의 도우미가 더 엄격해진 곳은 두 가지입니다. 검사자는 기다리는 불합격에 대한 카드를 받지 못합니다. 고르기 검사의 기다리는 사진에서도 카드 대신 검토 화면으로 안내합니다(이 검사에서는 기다린다는 사실을 누구나 봅니다).

### R49: 카드의 말과 서버의 기록

되돌리기는 세 가지입니다. 카드는 `review.takesBack`과 `review.recordedAs`로 구별합니다.

| 되돌리는 것 | `takesBack` | `recordedAs` | 카드의 첫 줄 |
| --- | --- | --- | --- |
| 두 번째 사람 본인의 동의 | `agreement` | `undo` | 본인의 동의 되돌리기 · 합격 → 재검(두 사람 확인 대기). 먼저 확정한 판정이 불합격이면 불합격 상태가 유지됩니다. |
| 의견이 갈린 사진에 남긴 본인의 의견 | `opinion` | `undo` | 본인의 의견 되돌리기 · 재검 → 불합격, 또는 재검 상태가 유지됩니다. |
| 다른 사람의 판정 | 없음 | `disagreement` | 전과 같음(다른 의견으로 기록) |

- **(a) 카드**(`decision_preview.py`): `_agreement_back`이 되돌리기 경로와 같은 물음(`review_queue.own_agreement`)으로 본인의 동의인지 확인합니다. 의견이 갈린 사진은 확정된 판정이 없어 전에는 카드를 만들지 못하고 412로 끝났습니다. 이제 본인의 의견이면 카드가 나옵니다. 첫 판정이 합격이었으면 되돌려도 합격으로 돌아가지 않는다고 승인 전에 말합니다(`verdicts.py` 규칙 6).
- **(b) 답**(`runtime.py`): 결과에 `tookBack`이 있고, 화면은 본인의 동의나 의견을 되돌렸다고 말합니다. 지금 판정은 저장된 값을 읽어 표시합니다.
- **(c) 요청**(`runtime.py`, `tool_help.py`): 승인한 요청의 `records`는 모델이 무엇을 썼든 카드의 `recordedAs`로 바꿔 보냅니다. 그사이 상태가 바뀌어 그 말이 맞지 않으면 아무것도 기록하지 않고 거절합니다. 도움말에 `records`의 뜻과, 적지 않아도 카드의 말이 간다는 것을 적었습니다.

아무도 판정하지 않은 사진과, 기다린다는 사실을 모르는 사람이 보는 기다리는 합격에는 전처럼 되돌릴 것이 없다고 답합니다(412). 두 답의 문구가 같습니다.

**`au-copy-1`과 합칠 때 볼 줄.** `decisionApproval.ts` 세 곳: `regionChange` 앞의 새 함수 `ownAnswer`, `undo_inspection` 가지의 조건과 `if (own) … else if (!human)` 열두 줄, `최초 판정` 줄의 조건 하나(`!review.takesBack`). `describe.ts` 한 곳: `case 'undo_inspection'`의 첫 여덟 줄. `messages.assistantLocal.ts` 한 곳: `disagreementNote` 뒤의 새 키 `ownUndo`. `disagreement`와 `disagreementNote`는 바꾸지 않았습니다. 다른 줄을 옮기거나 고쳐 쓰지 않았습니다.

사용 설명서의 되돌리기 카드에 대한 문장은 모두 지금도 맞아 고치지 않았습니다.

### 시험

새 파일 `test_assistant_undo_second_answer_2026_12_24.py`(21건)는 세 가지 되돌리기를 카드, 승인, 기록까지 갑니다. 첫 확인자의 의견을 표시하는 경우와 표시하지 않는 경우, 모델이 `records`를 적지 않은 경우와 반대로 적은 경우를 모두 봅니다.

| 되돌리는 것 | 확인하는 것 |
| --- | --- |
| 동의(합격, 불합격) | 카드의 말 `undo`가 그대로 전송되고, 기록에 다른 의견이 없으며, 사진은 다시 두 번째 확인을 기다립니다. |
| 불합격에 대한 다른 의견 | 불합격이 다시 섭니다. |
| 합격에 대한 다른 의견 | 사진은 재검이고 사유는 `decision_undone`입니다. 카드가 승인 전에 같은 결과를 말합니다. |
| 카드를 띄운 동안 다른 창에서 같은 동의를 되돌림 | 거절하고 기록하지 않습니다. |
| 동의를 되돌린 뒤 확인을 끄고 다시 되돌리기 | 카드가 다른 의견이라고 말하고 `disagreement`로 기록됩니다. |
| 되돌릴 것이 없는 사진 | 카드가 없고, 먼저 확인한 사람의 이름도 나오지 않습니다. |

화면의 문장은 `RunTimeline.test.ts`와 `inspection.test.ts`가 봅니다. 카드의 말과 `takesBack`이 맞지 않으면 승인할 수 없습니다.

**바뀐 시험.** 합친 쪽에만 있던 시험은 하나도 바꾸지 않았습니다. 이 브랜치의 시험은 다음을 바꿨습니다.

| 시험 | 바뀐 것 | 이유 |
| --- | --- | --- |
| `test_review_claude_astra_fix_2026_12_22.py`의 `finish` | 합격 카드를 승인하기 전에 사진을 열고 카드를 0.4초 넘게 봅니다. | 합친 쪽의 규칙: 보지 않은 사진은 합격으로 기록하지 않습니다. 단언은 그대로입니다. |
| 같은 파일의 `second_check` | 첫 의견을 표시하지 않는 경우 두 번째 사람의 역할이 담당자입니다. | 그 설정의 검사자에게는 두 번째 확인이라는 항목이 이제 없습니다. 단언은 그대로입니다. |
| `test_assistant_cards_match_writes…`의 라인 카드, `test_assistant_second_check…`의 `decide_first` | 합격 전에 사진을 엽니다. | 위와 같음 |
| `test_an_inspector_is_told_the_verdict_and_not_that_somebody_was_first` | 남는 차이가 두 도구에서 `download_report` 하나로 줄었고, 항목의 종류도 비교합니다. | 확인할 일 목록이 기다리는 합격을 보통 재검으로 적습니다. 더 엄격합니다. |
| `test_two_approved_settings_race` | 설정의 답에 `partCheckAllowed`가 있습니다. | 합친 쪽의 새 설정 |

### 화면에서 본 것

개발 서버에서 임시 팀 서버를 띄우고 CPU로 작은 모델을 학습한 뒤, 관리자가 먼저 판정하고 검사자가 두 번째로 답한 사진 네 장을 도우미로 되돌렸습니다. 언어 모델의 자리에는 시험용 공급자가 있습니다. 1366x768과 1920x1080에서 카드의 처음과 끝, 승인한 뒤를 캡처 24장으로 보았습니다. 캡처는 저장소 밖에 있습니다.

| 사진 | 카드의 첫 줄 | 기록된 판정 |
| --- | --- | --- |
| 합격에 동의, 첫 의견 표시 | 본인의 동의 되돌리기 · 합격 → 재검(두 사람 확인 대기) | 재검, 대기. 이력은 첫 판정 한 줄 |
| 합격에 동의, 첫 의견 표시 안 함, 모델이 `records=disagreement`로 적음 | 위와 같음 | 위와 같음 |
| 불합격에 다른 의견, 모델이 `records=disagreement`로 적음 | 본인의 의견 되돌리기 · 재검 → 불합격 | 불합격. 이력에 되돌리기 한 줄 |
| 합격에 다른 의견, 첫 의견 표시 안 함 | 본인의 의견 되돌리기 · 재검 상태가 유지됩니다. | 재검(`decision_undone`) |

네 장 모두 카드의 말과 기록, 승인 뒤의 문장, 표의 판정이 같았습니다. 문장은 두 크기에서 잘리지 않고 가로 스크롤도 없습니다. 확인란을 선택하기 전에는 승인할 수 없습니다. 1366x768에서는 카드가 패널보다 길어 사진과 승인 단추를 볼 때 앞부분이 위로 넘어갑니다. `승인 내용 처음 보기`로 돌아갈 수 있으며 다른 판정 카드도 같습니다. 질문은 전처럼 `재검 사진 확정 되돌리기 작업을 승인하시겠습니까?`이고, 본인의 동의나 의견이라는 말은 그 아래 줄에 있습니다.

### 남은 것

- **학습 직후의 시작 승인이 한 번 거절됩니다(이 브랜치의 결함, 고치지 않음).** `test_assistant_product_journeys.py::test_build_from_folder_report_misses_and_download_package`가 실패합니다. `c8881ed24`에서도 같고 `b4e72033c`에서는 통과하므로 이번 병합에서 생긴 것이 아닙니다. 앞선 회차의 실행에는 이 파일이 없었습니다. 승인 카드를 만드는 읽기는 작업의 상태를 저장하지 않으므로(`routes.py:2464`) 카드의 번호는 `last_state: running`으로 만들어집니다. 승인한 뒤에 `done`이 저장되어 실시간 검사 시작이 409(`inspection_policy_changed`)로 끝납니다. 잘못 기록되거나 시작되는 것은 없습니다. 고칠 곳은 `routes.py`나 `approval_revision.py`이며 이번 범위 밖입니다.
- 앞선 사람이 합격으로 확인한 사진을 검사자가 도우미로 불합격 처리하면 카드는 불합격이라고 말하고 기록은 재검이 됩니다. 다음 절에서 그 카드에 안내 한 줄을 더했습니다.

이 회차의 실행 결과는 다음 병합의 결과와 함께 문서 끝에 있습니다.
