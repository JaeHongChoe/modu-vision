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

- **학습 직후의 시작 승인이 한 번 거절됩니다(이 브랜치의 결함. 이 회차에서는 고치지 않았고, 문서 끝의 R170 절에서 고쳤습니다).** `test_assistant_product_journeys.py::test_build_from_folder_report_misses_and_download_package`가 실패합니다. `c8881ed24`에서도 같고 `b4e72033c`에서는 통과하므로 이번 병합에서 생긴 것이 아닙니다. 앞선 회차의 실행에는 이 파일이 없었습니다. 승인 카드를 만드는 읽기는 작업의 상태를 저장하지 않으므로(`routes.py:2464`) 카드의 번호는 `last_state: running`으로 만들어집니다. 승인한 뒤에 `done`이 저장되어 실시간 검사 시작이 409(`inspection_policy_changed`)로 끝납니다. 잘못 기록되거나 시작되는 것은 없습니다. 고칠 곳은 `routes.py`나 `approval_revision.py`이며 이번 범위 밖입니다.
- 앞선 사람이 합격으로 확인한 사진을 검사자가 도우미로 불합격 처리하면 카드는 불합격이라고 말하고 기록은 재검이 됩니다. 다음 절에서 그 카드에 안내 한 줄을 더했습니다.

이 회차의 실행 결과는 다음 병합의 결과와 함께 문서 끝에 있습니다.

## 판정 규칙 브랜치의 고친 머리(`81e258836`) (2026-12-24)

병합 커밋은 `c9627b9b2`(부모 `83cf87183`, `81e258836`)입니다. `d07536ddf`는 `81e258836`의 조상입니다. 규칙은 [판정 보고서](verdictout-report-2026-12-23.md) 23절을 따랐습니다. 합쳐진 쪽의 블록을 두고 이 브랜치의 줄을 그 안에 넣었습니다.

### 충돌한 세 파일

| 파일, 자리 | 남긴 것 |
| --- | --- |
| `decision_records.py`, 불러오는 이름 | `history_entries`(합쳐진 쪽)와 `read_form`(이 브랜치) 둘 다 |
| `decision_records.py`, `decision_response` | 합쳐진 쪽의 `shown_history(row.get("overrideHistory"))`. 프로젝트의 상태를 읽는 줄은 이 브랜치의 것 하나(답 전체에 한 번)만 남겼습니다. 합쳐진 쪽은 기록마다 필요할 때 읽습니다. |
| `inspection.py`, `change_decision` | 합쳐진 쪽의 `sampleUnreadable` 두 줄 뒤에 이 브랜치의 `history.append` |
| `review_queue.py`, 불러오는 이름 | `shown`, `unstarted`, `SAMPLE_UNREADABLE` 모두 |
| `review_queue.py`, 라인 기록의 사유 | 기다리는 기록은 이 브랜치의 첫 사유, 합격으로 저장된 기록은 합쳐진 쪽의 `LEGACY_HELD`, 나머지는 저장된 첫 사유 |

### 양쪽 부모와 다른 줄

`git show --cc c9627b9b2`로 볼 수 있습니다. 그 명령은 파일 29개를 보이지만 새로 쓴 줄은 다음뿐입니다. 나머지는 양쪽의 줄이 나란히 있습니다.

| 파일 | 줄 | 이유 |
| --- | --- | --- |
| `decision_records.py` | 불러오는 이름 한 줄 | 위의 충돌 |
| `decision_records.py`, `second_check_counts` | `store.file_there(…)` | 닫힌 폴더에서 `Path.is_file`은 예외를 냅니다. 설정 카드의 건수가 그 때문에 끝나지 않아야 합니다. |
| `history_entries.py`, `OPTIONAL` | `partChecked`, `note` | `rc-guard-1`의 `3352e2280`부터 `8e5b61092`까지는 검사 사진의 합격에도 부품을 직접 확인했다는 기록을 받았고, `derive`가 그것을 이력에 옮깁니다. 목록에 없으면 그 합격이 읽을 수 없는 기록이 됩니다. |
| `history_entries.py`, `LINE_OPTIONAL` | `firstOpinionHidden` | 라인 기록의 두 번째 의견에 저장하는 값(참 또는 거짓) |
| `test_history_entries_2026_12_24.py`, `test_history_entries_line_2026_12_24.py` | 위 세 키를 목록과 허용하는 값에 더함 | 생성 시험이 새 키를 요구합니다. 사진의 두 키는 옛 버전만 썼으므로 `NOT_WALKED`에 있습니다. 단언은 그대로입니다. |

생성 파일 세 개(`apiTypes.ts`, `generated.ts`, `assistant-coverage.md`)는 개발 서버에서 생성기로 다시 만들었습니다. 결과는 자동으로 합쳐진 내용과 같았습니다.

### 모든 브랜치의 규칙

| 규칙 | 이 브랜치 |
| --- | --- |
| 이력의 한 줄은 `history_entries`만 읽습니다. | 이 브랜치의 코드에는 두 번째 판단이 없습니다. `opinion_basis`와 `part_check`는 보일 내용만 고르고 유효한지는 말하지 않습니다. |
| 쓰는 줄은 온전해야 합니다. | 라인 카드의 미리보기는 라인 경로의 `line_action`이 만든 줄을 사본에 붙입니다. 번호는 자리, 시각은 시간대까지 있습니다. 이 브랜치가 새로 저장하는 줄은 없습니다. |
| `store_line`의 `decided` | 이 브랜치가 더한 호출은 없습니다. 라인 화면의 두 호출은 사람의 판정입니다. |
| 사람의 합격은 `supports_good`으로 묻습니다. | 이 브랜치가 더한 셈은 `second_check_counts`(`current_check`를 거침)와 `holds_second_check`(기다리는지만 봄)입니다. 사람의 합격을 세거나 내보내는 새 곳은 없습니다. |
| `needs_second_check`는 뺄지를 묻는 말입니다. | 쓰임을 바꾸지 않았습니다. |
| 배정과 배정의 설정 | 새 키를 쓰지 않습니다. |
| `test_crosscheck_paths.py`의 반복 작업을 멈추는 줄 | 남아 있습니다. |

### 이 브랜치의 세 가지

1. **설명서 두 문장.** `inspector.md`(검사 사진의 두 사람 확인)와 `quality.md`(도우미의 판정 카드 6번)는 합친 뒤의 코드와 맞습니다. 앞선 의견을 가린 검사자에게 카드가 나오고, 승인하면 두 번째 의견으로 기록되며, 판정과 건수는 누구에게나 같습니다. 고치지 않았습니다.
2. **두 사람의 합격.** `test_a_pass_through_the_assistant_stands_on_two_people`이 카드를 끝까지 승인합니다. 첫 사람이 합격을 내고 검사자가 승인하면 서로 다른 두 사람의 합격이 되고, 첫 사람이 승인하면 재검으로 남습니다.
3. **`record_recovery.as_text`.** `attach_preview`의 맨 앞에서 정하므로 사본을 채우기 전에도 적용됩니다. `test_one_damaged_byte_in_the_ledger_ends_no_card`가 봅니다.

### 불합격 카드의 안내

앞선 의견을 볼 수 없는 사람의 불합격 카드에 `다른 사람의 합격이 두 번째 확인을 기다리는 사진이면 불합격 대신 재검이 됩니다.`를 더했습니다. 서버가 `reviewIfPassWaits`를 보냅니다. 기록한 뒤 판정(`outcome`)은 그대로입니다.

- 두 사람 확인을 켠 동안 `access.plain_reader`인 사람의 검사 사진 불합격 카드에 언제나 나옵니다. 먼저 확인한 사람이 있는지는 보지 않습니다.
- 문장은 “이미 합격으로 확인한”이 아니라 “두 번째 확인을 기다리는”이라고 말합니다. 두 사람이 이미 합격으로 확인한 사진을 불합격으로 바꾸면 재검이 아니라 불합격이 되기 때문입니다.
- 처리하지 못한 사진의 마감과 종류를 나누는 검사에는 합격이 없으므로 나오지 않습니다. 라인 기록에도 나오지 않습니다. 이 사람에게는 재검인 라인 기록의 카드를 전부터 거절하므로, 기다리는 합격에 불합격을 낼 수 없습니다.
- 화면은 불합격이 아닌 판정과 함께 오거나 참이 아닌 값이 오면 승인을 막습니다.
- `test_an_inspector_is_told_the_verdict_and_not_that_somebody_was_first`가 아무도 판정하지 않은 사진과 기다리는 사진의 카드를 합격과 불합격에서 대조합니다. 사진 이름과 기록 번호 말고는 같습니다.

### 합친 뒤에 찾은 결함 두 가지

합쳐진 쪽의 생성 시험(`test_every_value_in_every_entry_of_a_line_record`)이 찾았고 `23b3eb90f`에서 고쳤습니다. 라인 기록 한 줄의 값이 손상되면 그 프로젝트의 결정 목록 전체가 500으로 끝났습니다. “손상된 기록 하나가 다른 기록의 목록을 막지 않는다”는 합쳐진 쪽의 규칙에 어긋납니다.

| 자리 | 손상된 값 | 온 곳 |
| --- | --- | --- |
| `decision_records.part_check` | `restored`가 객체가 아님 | `rc-guard-1` |
| `review_claims.basis_of` | `firstOpinionHidden`이 참이나 거짓이 아님(목록 등). 숫자 1을 참으로 읽던 것도 고쳤습니다. | `fx-secondcheck-1` |

### 바뀐 시험

합쳐진 쪽의 시험은 `fx-secondcheck-1`과 `rc-guard-1`의 규칙이 없는 상태에서 쓰였습니다. 아래는 모두 **준비만** 고쳤고(preparation only) 기대하는 값은 바꾸지 않았습니다.

| 시험 | 준비에서 바뀐 것 |
| --- | --- |
| `test_history_entries_2026_12_24.py`의 `second_says`(`contradicted` 두 건과 번호 시험이 씀) | 검사자가 `second/` 번호 대신 본인의 목록에 있는 번호로 사진을 맡아 판정합니다. 그 목록에는 두 번째 확인이라는 항목이 없습니다. |
| `test_crosscheck_join_recheck_3…`의 `test_empty_claim_can_be_taken_again`, `test_another_value_where_a_claim_names_the_owner` | 위와 같음 |
| `test_crosscheck_join_recheck_4…`의 `test_a_different_person_takes_a_released_claim`(6건) | 위와 같음 |
| 같은 파일의 `test_one_decision_then_a_rewrite_of_the_history`(2건) | `second`라는 종류를 검사자가 아니라 담당자의 목록에 묻습니다. 검사자의 목록에는 `inspection`으로 나온다는 단언을 더했습니다. |
| `test_history_entries_line…`의 `tell`과 `act_on`, `recheck_5`의 `test_agreement_without_a_time_on_a_line`, `recheck_6`의 `test_who_stands_behind_the_new_good_after_a_start[100]` | 라인 기록의 사진을 보관하고, 합격 전에 사진을 엽니다. 두 번째 사람은 사진을 보고만 동의할 수 있습니다. |

### 실행 결과

병합의 마지막 코드 머리는 `23b3eb90f`입니다. 아래의 결과는 그 머리의 것이며, 그 뒤의 코드와 결과는 다음 절(AD 회차)에 있습니다. 고른 파일만 실행했습니다. 넓은 묶음은 `c8881ed24`에서 실행한 백엔드 시험 파일에 합쳐진 쪽이 바꾸거나 더한 파일을 넣은 175개이며, 외부 실행이 받지 않는 `test_review_security_third*` 네 파일은 서버에서만 실행했습니다.

| 곳 | 대상 | 머리 | 결과 |
| --- | --- | --- | --- |
| 개발 서버 `m1-1`~`m1-6` | 양쪽이 고친 파일, 새 시험, 지시가 이름을 든 파일(29개) | `69bedb4bf`의 코드 | 통과 1,270, 실패 25, 예상 실패 63. 실패는 위의 결함 두 가지와 준비 단계이며 모두 고쳤습니다. |
| 개발 서버 `m2-1`~`m2-6` | 그 실패를 다루는 시험 | `23b3eb90f` | 통과 83, 실패 0, 예상 실패 20 |
| 개발 서버 `m5-1`~`m5-6` | 고친 시험 파일 전체와 도우미의 두 파일(10개) | `23b3eb90f` | 통과 193, 실패 0, 예상 실패 24 |
| 외부 실행 51517492295 | 넓은 묶음 1/5(35개) | `ebff228a2` | 통과 854, 실패 2, 예상 실패 46, 건너뜀 16. 실패 2건은 `23b3eb90f`에서 고쳤고 `m5`에서 통과했습니다. |
| 외부 실행 51532270522 | 넓은 묶음 2/5(35개) | `23b3eb90f` | 통과 965, 실패 0, 예상 실패 31, 건너뜀 2 |
| 개발 서버 `m4-1`~`m4-6` | 넓은 묶음 3/5(35개) | `23b3eb90f` | 통과 840, 실패 0, 예상 실패 16, 건너뜀 12 |
| 개발 서버 `m3-1`~`m3-6` | 넓은 묶음 4/5와 5/5(70개), `test_review_security_third*`(4개) | `23b3eb90f` | 통과 1,979, 실패 2, 예상 실패 16, 건너뜀 12 |
| 외부 실행 51549331286 | 나머지 파일(32개) | `23b3eb90f` | 통과 566, 실패 0, 예상 실패 6, 건너뜀 13 |
| 외부 실행 51516663710 | 웹 형식 검사, 린트, 단위 시험, 빌드 | `69bedb4bf`(그 뒤로 웹 파일은 바뀌지 않음) | 성공 |
| 외부 실행 51540348529 | `e2e-team`: `second-check`, `waiting-pass`, `review-claude-guard`, `line-review`, `second-check-undo` | `23b3eb90f` | 통과 7, 실패 0 |
| 외부 실행 51543054568 | `e2e-http` 12개 파일(`c8881ed24`와 같은 11개와 `today-single`) | `23b3eb90f` | 통과 45, 실패 1, 건너뜀 4 |
| 외부 실행 51547724260 | `e2e-assistant` 전체(도우미 패널, 실제 팀 서버) | `23b3eb90f` | 통과 43, 실패 0, 건너뜀 0 |
| 개발 서버 | 생성 파일 세 개의 `--check` | `23b3eb90f` | 모두 최신 |

**남은 실패 세 건**

| 시험 | 누구의 것인가 |
| --- | --- |
| `test_assistant_product_journeys.py::test_build_from_folder_report_misses_and_download_package` | **이 브랜치의 결함.** 앞 절의 “남은 것”에 적었습니다. `c8881ed24`에서도 실패합니다. 고치지 않았습니다. AD 회차에서 이 시험은 지나가지만 결함은 남아 있습니다(다음 절). |
| `test_source_ci_model_lanes.py::test_public_collection_excludes_existing_authentic_weight_qualifications` | 개발 서버의 환경. 작업 사본에 `node_modules`가 없어 `npx playwright`가 끝나지 않습니다. |
| `trends.spec.ts`의 운영 추이(`Route is already handled`) | 시험의 알려진 결함입니다. 고친 것은 `ft-resultcounts-1`에 있습니다. 화면의 숫자가 비어 있다는 뒤의 오류는 시험이 이미 끝난 뒤의 것입니다. |

**앞 회차(되돌리기 카드, R49)의 실행**

| 곳 | 대상 | 머리 | 결과 |
| --- | --- | --- | --- |
| 개발 서버 `s0-1`~`s0-6` | 도우미 시험 46개 파일 | `5c3b8f048` | 통과 924, 실패 1(위의 여정), 예상 실패 2, 건너뜀 15 |
| 개발 서버 `s1-1`~`s1-6` | 두 번째 확인과 고친 파일을 다루는 59개 파일 | `5c3b8f048` | 통과 1,537, 실패 5(모두 서버에 `node_modules`가 없는 환경), 예상 실패 51, 건너뜀 12 |
| 개발 서버 `s2-3`, `s2-4`, `s2-6` | 나머지 파일의 절반 | `65bf9db33` | 통과 765, 실패 0, 예상 실패 1 |
| 개발 서버 `s2-1`, `s2-2`, `s2-5` | 나머지 파일의 다른 절반 | `65bf9db33` | 끝나기 전에 제가 멈췄습니다(그때까지 통과 504, 실패 0). 같은 파일은 병합 뒤에 끝까지 실행했습니다. |
| 외부 실행 51512623130 | 웹 형식 검사, 린트, 단위 시험, 빌드 | `65bf9db33` | 성공 |

개발 서버의 출력은 그 서버의 `/tmp/rc-astra-1/`에 있습니다. 외부 실행 51505133803(161개 파일을 한 번에)은 40분 뒤 실행 환경이 멈춰 결과가 없고, 51513067408은 병합 뒤의 실행을 위해 제가 취소했습니다.

**실행하지 않은 것.** 백엔드 전체 시험, `e2e`, `e2e-team`, `e2e-http`의 나머지, 실제 언어 모델을 쓰는 도우미, GPU 학습, Windows 설치본. 새 불합격 카드의 문장은 단위 시험으로만 보았고 실제 화면을 캡처하지 않았습니다.

## AD 회차: 승인 카드라는 두 번째 문 (2026-12-24)

[비교 보고서](assistant-approval-door-2026-12-24.md)의 AD-1부터 AD-11까지와 순위 2의 0.4초 줄을 다룹니다. 결정 R148에 따라 **합격이 되게 하는 일은 그 화면에서만 합니다.** 도우미는 카드 대신 문장으로 끝내고 그 화면으로 연결합니다. 제품 커밋은 `e0fc2a72f`, `71f7ad1c3`, `7f5235f62`, `2a80a3e56`이고 시험만 바꾼 커밋은 `e36bd448d`, `10fb18154`, `1a4f9db12`, `6638861f8`입니다.

### 기대가 바뀐 시험

검토하는 사람이 먼저 읽는 목록입니다. “준비”는 단언을 바꾸지 않고 준비 단계만 바꾼 것입니다.

| 시험 | 앞 | 지금 | 근거 |
| --- | --- | --- | --- |
| `test_assistant_approval_door_2026_12_24.py` AD-1, AD-2 | 합격 카드가 앞선 불합격과 모델이 표시한 자리를 말해야 함(예상 실패) | 승인 요청이 만들어지지 않고 사진 이름과 자리를 담은 문장으로 끝남 | R148-1, 4 |
| 같은 파일 AD-4(지정), AD-8 | 지정 카드가 사유의 출처와 두 모델의 수치를 말해야 함(예상 실패) | 승인 요청이 없고 모델 이름과 자리를 담은 문장으로 끝남 | R148-2, 4 |
| 같은 파일 AD-4(사유), AD-5, AD-7 | 예상 실패 | 같은 요구를 표시 없이 통과 | AD-4, AD-5, AD-7 |
| 같은 파일 AD-6 | 예상 실패 | 그대로. 뒤의 회차에서 닫았습니다(“실제 화면을 돌아본 뒤”의 W2). | 지시 |
| `test_crosscheck_astra_round2…`의 `decision()`을 쓰는 시험 | 합격 카드로 확인 | 불합격 카드로 확인. 단언은 같음 | R148-1 |
| 같은 파일, 늦게 바뀐 판정 기준 | 옛 합격 카드의 승인이 거절됨 | 옛 카드로 답할 수 없음(`…cannot_be_answered_by_an_older_card`) | R148-1 |
| 같은 파일 `test_designation_evidence_saved_as_reviewed`(2건), `test_held_out_split_is_not_called_validation`, 다른 소유자 시험의 `activate_model` 항목 | 지정 카드의 내용 | 없앰. 카드가 없습니다. | R148-2 |
| 같은 파일, 지정 카드를 거절 | 거절하면 지정되지 않음 | 요청만으로 지정되지 않음(`test_asking_for_a_designation_cannot_install_a_model`) | R148-2 |
| 같은 파일, 이름이 같은 두 모델 | 카드가 번호를 보임 | 문장이 번호를 말함(`test_a_shared_display_name_still_identifies_the_model`) | R148-2 |
| `test_crosscheck_astra_round3…`의 `test_field_comparison_changes_inside_designation`, `test_colliding_model_numbers`, `test_line_pass_card_reports_pending` | 지정 카드와 라인 합격 카드의 내용 | 없앰 | R148-1, 2 |
| 같은 파일, 기다리는 사진 수 | 두 사람 확인을 끄는 카드의 건수 | “사진 1장”을 담은 문장 | R148-1(효과로 판단) |
| 같은 파일, 첫 지정을 거절 | 카드를 거절해도 결과가 굳지 않음 | 요청만으로 결과가 굳지 않음 | R148-2 |
| `test_review_claude_astra_round2…` 확인 끄기 | 카드로 끔 | 문장으로 끝나고, 화면의 경로로만 꺼짐(`test_the_page_alone_turns_the_check_off_over_a_waiting_pass`) | R148-1(효과로 판단) |
| 같은 파일 `test_same_counts_from_other_photos…`(2건) | 그 카드의 건수가 같은 다른 사진 | 없앰 | R148-1 |
| 같은 파일, 기다리는 사진 | 합격 카드 두 번 | 첫 합격은 화면에서, 카드는 불합격 | R148-1 |
| `test_review_claude_astra_fix…`의 `test_late_designation_is_not_replaced`, `test_activation_card_shows…` | 지정 카드 | 없앰 | R148-2 |
| 같은 파일, 기준이 바뀐 뒤의 판정 | 합격 카드 | 불합격 카드 | R148-1 |
| `test_assistant_decision_preview.py` 화면 시간, 불합격 위의 합격, 맡은 사진 | 합격 카드 | 화면의 합격 위의 불합격 카드, 문장, 불합격 카드 | R148-1 |
| `test_crosscheck_paths.py` 라인 네 경우의 합격 | 카드나 저마다의 거절 | 모두 `own_page.line_pass`. 보관한 사진이 있는 합격 칸의 기대는 (예, 예, 아니요) | R148-1 |
| `test_review_claude_guard…`의 `test_assistant_pass_needs_the_time_the_card_was_open`(2건) | 합격 카드를 연 시간이 없으면 거절 | `…has_no_card_whatever_time_the_model_names`: 카드가 없고 기록도 없음 | R148-1 |
| `test_v2_evaluation_charts.py`의 `test_web_fixture_is_the_servers_answer` | 모델을 넣은 뒤 기준을 0.77로 저장 | 준비: 모델을 넣기 전에 저장. 비교하는 값은 같음 | AD-7 |
| `test_assistant_photo_edits.py`의 `test_label_save_uses_every_revision_the_assistant_read` | 카드에 사진 번호가 없음 | `bulk_move`의 카드에 사진 번호가 있음, `patch_photo`는 그대로 없음 | AD-5 |
| `test_crosscheck_join_recheck_2…`의 `test_assistant_approval_moves_both_copies` | 확인을 켜고 끄는 일을 모두 카드로 | 켜는 일은 카드, 끄는 일은 문장 뒤에 화면의 경로로. 파일의 단언은 같음 | R148-1(효과로 판단) |
| `test_waiting_pass_outputs…`, `test_assistant_second_check…`, `test_assistant_cards_match_writes…`의 합격 | 합격 카드의 문장 | 문장으로 끝남 | R148-1 |
| `test_assistant_cards_match_writes…`의 `test_with_the_check_on_one_card_alone_tells_a_pass` | 확인이 켜진 동안 한 카드만 합격을 말함 | 없앰. 합격을 말하는 카드가 없습니다. | R148-1 |
| 같은 파일 `test_a_pass_through_the_assistant_stands_on_two_people` | 카드의 합격이 두 번째 의견이 됨 | `test_a_reject_through_the_assistant_is_the_second_opinion_on_a_waiting_pass` | R148-1 |
| `test_assistant_reads_change_nothing…` | 카드가 없는 도구의 목록 | `activate_model`을 더함 | R148-2 |
| `test_assistant_product_journeys.py` | 카드로 지정 | 질문으로 기다리는 동안 화면의 경로로 지정하고, 찾기 여정은 지정 문장으로 끝남. 질문은 경로 호출로 세지 않음 | R148-2 |
| `test_assistant_project_changes.py` | 느슨한 기준의 카드 뒤에 서버가 거절 | 카드 전에 거절 | AD-7 |
| `test_api_v2.py` 되돌리기 | 느슨한 기본값으로 되돌리면 200 | 422 | AD-7 |
| `test_quality_real_data.py` | 학습에서 정한 기준이 없는 모델에 0.99를 저장 | 0.99는 422(그때 쓰이는 기준이 1), 준비는 1로 저장. 뒤의 단언과 되돌리기는 그대로 | AD-7 |
| `test_one_verdict_at_every_exit.py` 재검이 된 합격 | 합격 카드가 그 상태를 말함 | 합격은 문장, 같은 상태를 불합격 카드가 말함. 합격이 나가는 함수의 목록에 `line_passes_return`을 더함(내보내지 않고 묻기만 함) | R148-1 |
| `test_second_opinion_in_review…` 카드 비교 `[OK]` | 두 사진의 합격 카드가 같음 | 두 사진의 문장이 같음 | R148-1 |
| `test_crosscheck_review_guard…` 도우미 | 합격 카드에 먼저 판정한 사람이 없음 | 문장과 되돌리기 카드에 그 사람이 없음 | R148-1 |
| `test_operating_model.py`, `test_operations_stage2.py`, `test_review_claude_astra_fix…` | 기준을 느슨하게 준비 | 준비: 엄격하게 준비 | AD-7 |
| `web/src/assistant/approvalDoor.test.ts` | AD-3, AD-10은 `it.fails`, AD-7은 카드의 말 | AD-3과 AD-10은 표시 없이 통과. AD-7은 카드가 없어 없앰. AD-9는 그대로 `it.fails` | 지시 |
| `web/src/assistant/RunTimeline.test.ts` | 승인 단추를 `disabled`로 찾음 | 속성 이름을 정확히 찾음(`aria-disabled`와 구분). 요구는 같음 | 0.4초 |
| `web/e2e/crosscheck-review-guard.spec.ts`, `guard-approval.tsx` | 불합격에서 합격으로 가는 카드 | 합격에서 불합격으로 가는 카드. 사진 없는 카드의 시험을 더함 | R148-1, 0.4초 |
| `web/e2e-assistant/journey.spec.ts`의 `approveWrite`, `approveTraining`, 키보드 승인 | 카드가 보이면 바로 누름 | 준비: 단추까지 스크롤한 뒤 누르고, 키보드 승인은 단추가 켜진 것을 확인한 뒤 누름. 단언은 같음 | 0.4초 |
| `web/e2e-team/review-claude-guard.spec.ts`, `scripts/rebuild/journey_smoke.py` | 기준을 나중에 느슨하게 바꿈 | 준비: 만들 때 정함. 여정은 느슨한 값에 422를 기대 | AD-7 |

### 줄마다 한 일

| 줄 | 한 일 | 자리 |
| --- | --- | --- |
| AD-1, AD-2, AD-11 | 사람의 합격은 사진에도 라인 기록에도 카드가 없습니다. 문장이 사진이나 라인 기록의 이름을 말하고 검토 화면의 그 사진, 라인 재검의 그 기록으로 연결합니다. | `backend/assistant/own_page.py:26`, `backend/assistant/own_page.py:31`, `backend/assistant/decision_preview.py:229`, `backend/assistant/decision_preview.py:344` |
| 효과가 같은 다른 경우 | 확인을 끄는 일, 모르는 불합격이 있는 검사의 삭제, 보류한 라인 합격을 되돌리는 설정 | `backend/assistant/settings_preview.py:156`, `backend/assistant/operation_preview.py:162`, `backend/api/v2/pass_stops.py:438`, `backend/assistant/api.py:591` |
| AD-4(지정), AD-8 | `activate_model`은 카드가 없습니다. 문장이 모델의 이름과 번호를 말하고 운영의 모델 화면으로 연결합니다. `create_reader`는 그대로입니다. | `backend/assistant/own_page.py:38`, `backend/assistant/runtime.py:1514` |
| `anomaly_auto_ok` | 허용은 카드가 없고 결과 화면으로 연결합니다. 거두는 일은 카드로 남습니다. | `backend/assistant/own_page.py:43`, `backend/assistant/runtime.py:1514` |
| AD-3 | 남은 박스가 없는 확인은 불량 없음이라고 말합니다. | `web/src/assistant/classChange.ts:65` |
| AD-4(사유) | 사유와 메모는 요청이나 답에 그대로 있어야 합니다. 도구와 항목의 표 하나로 다섯 곳을 정합니다. 없으면 422로 끝나고 다시 적어 달라고 말합니다. | `backend/assistant/project_creation.py:150`, `backend/assistant/project_creation.py:160`, `backend/assistant/runtime.py:1807` |
| AD-5 | `bulk_move`의 카드가 사진의 이름과 축소 사진을 `delete_photos`처럼 보입니다. | `backend/assistant/photo_edits.py:304`, `web/src/assistant/approvalPreview.ts:401` |
| AD-6, AD-9 | 이 회차에서는 만들지 않았습니다. AD-6은 W2에서 닫았고 AD-9의 표시는 남아 있습니다. | `fx-labelio-1` |
| AD-7 | 분류와 검출의 느슨한 기준과 되돌리기를 서버가 누구에게나 거절합니다. 이상 탐지와 영역 분할은 도우미만 거절하고 결과 화면으로 연결합니다. | `backend/api/v2/verdict.py:78`, `backend/api/v2/routes.py:546`, `backend/api/v2/routes.py:560`, `backend/assistant/runtime.py:1595` |
| AD-10 | 양품 이름표를 바꾸는 카드가 다른 모든 종류는 불량이 되고 진행 중인 검사를 확인해야 한다고 말합니다. | `web/src/assistant/projectChanges.ts:59` |
| 0.4초 | 사진이 없는 카드도 나온 뒤 0.4초 동안의 누름을 받지 않고 사진 카드와 같은 문장으로 까닭을 말합니다. | `web/src/assistant/RunTimeline.tsx:697` |
| 도구 설명 | 합격, 지정, 예외 허용은 도우미가 하지 않는다고 모델에게 말합니다. | `backend/assistant/tool_help.py:92`, `backend/assistant/tool_help.py:115`, `backend/assistant/tool_help.py:138`, `backend/assistant/tool_help.py:184` |

**효과로 판단한 다른 경우.** 다음 세 가지도 검사한 부품을 합격으로 만들므로 카드가 없습니다.

- 두 번째 확인을 기다리는 사진이 있을 때 두 사람 확인을 끄는 일
- 어느 사진의 것인지 모르는 불합격이 있는 검사를 삭제하는 일
- 보류한 라인 합격을 다시 합격으로 만드는 프로젝트 설정(더 엄격한 기준, 업그레이드 뒤 양품 이름표 확인). 사진은 설정을 번호로 대조하므로 이렇게 돌아오지 않습니다.

`undo_inspection`과 `review_region`은 이 머리에서 합격을 되돌릴 수 없습니다. 그래도 되돌리기의 결과가 합격이면 카드를 만들지 않는 줄이 있습니다. 사람이 내는 합격은 첫 의견이든 이미 합격인 사진의 확인이든 모두 카드가 없습니다. 종류를 나누는 검사와 처리하지 못한 사진의 마감에는 합격이 없으므로 카드가 남습니다.

새 평가, 평가 사진의 이름표 정정, 현장 근거가 보류를 여는 것은 판정이 아니라 근거이므로 카드를 그대로 두었습니다.

### 판정 기준을 쓰는 화면과 경로

| 작업 | 화면 | 경로 | 서버가 거절하는 것 | 도우미 |
| --- | --- | --- | --- | --- |
| 분류 | 결과의 기준 미리보기(`ThresholdPreview.tsx`) | `PATCH /projects/{id}` | 지금보다 느슨한 값, 느슨한 기본값으로 되돌리기, 학습에서 정한 기준보다 느슨한 값 | 엄격한 값만 카드 |
| 검출 | 같음 | 같음 | 지금보다 느슨한 값과 되돌리기 | 엄격한 값만 카드 |
| 이상 탐지 | 이상 결과(`AnomalyReview.tsx`): 양쪽 모두, 다시 묻지 않음 | 같음 | 없음 | 엄격한 값만 카드, 느슨하면 결과 화면으로 |
| 영역 분할 | 영역 결과(`SegmentationReview.tsx`): 양쪽 모두, 넓히거나 놓친 불량이 있으면 다시 물음 | 같음 | 없음 | 엄격한 값만 카드, 느슨하면 결과 화면으로 |
| 모든 작업 | 프로젝트 만들기 | `POST /projects` | 없음(아직 결과가 없음) | 요청에 적은 값만 |
| 모든 작업 | 기준 보정 화면 | 보정 적용 경로 | 그 경로의 규칙 | 도구 없음 |
| 모든 작업 | 운영의 합격 기준(`CriterionEditor.tsx`): 필요한 불량 표본 수만 | `/pass-criterion`, `/operations-status/pass-criterion` | 기준값은 쓰지 않음 | 도구 없음 |

저장한 값이 없으면 그때 쓰이는 기본값과 비교합니다. 느슨한지는 `verdict.looser_threshold` 하나가 정하고 서버, 카드, 시험이 함께 씁니다. 이상 탐지 화면이 다시 묻지 않는 것은 지시에 따라 그대로 두었습니다.

### 없앤 코드와 남긴 코드

없앤 것: `backend/assistant/designation_preview.py` 전체와 그것을 부르던 줄, 합격 카드에만 쓰던 미리보기 줄.

남긴 것(필요 없는지 확실하지 않거나 두 번째 잠금):

- `backend/api/v2/designation.py`의 `EVIDENCE_HEADER`와 `UNRECORDED_HEADER`: 이제 보내는 곳이 없습니다. 경로의 약속이어서 남겼습니다.
- `approval_values._PRECONDITIONS["activate_model"]`, `pass_stops.photo(…, proposed=)`: 카드가 쓰지 않습니다.
- `decision_preview.is_pass`: 두 번째 잠금으로 씁니다.
- 웹의 옛 합격 카드와 지정 카드: 지난 실행의 기록을 보이는 데 씁니다.

### 이 브랜치의 결함 한 건: 보이던 시험이 이제 지나갑니다

(그 뒤에 고쳤습니다. 문서 끝의 R170 절을 보십시오. 아래는 AD 회차의 상태입니다.)

“남은 것”에 적은 결함(학습이 막 끝난 뒤의 첫 카드가 `inspection_policy_changed`로 한 번 거절됨)은 고치지 않았습니다. 그것을 보이던 `test_build_from_folder_report_misses_and_download_package`는 이제 지정을 화면의 경로로 하므로, 그 쓰기가 먼저 작업의 상태를 저장하고 시험이 지나갑니다. 결함이 없어진 것이 아니며, 지금 그것을 보이는 시험은 없습니다. 원인은 미리보기로 읽을 때 작업의 상태를 저장하지 않는 것입니다(`routes.py`의 작업 조회).

### 병합할 때의 함정

`require_own_screen`(이 브랜치와 `rc-guard-1`)과 `decides_label_request`(`ft-labelask-1`과 이름표 브랜치)는 `sensitive_target`의 같은 자리에서 거절합니다. 두 줄 모두 남아야 합니다. `test_the_second_persons_word_is_refused_in_the_function_that_prepares_a_card`는 그 함수에서 `require_own_screen`이 없어지면 실패합니다. 함수의 코드를 읽는 단언과 실제 실행이 함께 있습니다.

### 화면에서 본 것

개발 서버에서 실제 팀 서버와 빌드한 화면으로 학습, 지정, 검사까지 만든 뒤 도우미 패널을 연 채 1366×768과 1920×1080에서 보았습니다. 언어 모델은 정해진 호출을 내는 대역입니다. 화면 밖으로 잘린 글이나 가로 넘침, 페이지 오류는 없었습니다.

| 경우 | 본 것 |
| --- | --- |
| 합격 요청 | “사진 ‘…’의 합격은 도우미에서 기록하지 않습니다. 검토 화면에서 사진을 확인한 뒤 직접 확정하십시오.” 연결을 누르면 한 장씩 확인에서 그 사진이 열립니다. 승인 카드는 없습니다. |
| 지정 요청 | 모델의 이름과 번호가 있는 문장. 연결을 누르면 운영의 모델 화면이 열립니다. |
| 예외 허용 요청 | 모델의 이름과 번호가 있는 문장. 연결을 누르면 결과 화면이 열립니다. |
| 느슨한 기준 요청 | 서버의 거절 문장. 경로에 직접 보낸 느슨한 값과 되돌리기도 422입니다. |
| 사진 없는 카드(이름표 만들기) | 나온 순간에 누르면 기록되지 않고 단추 아래에 까닭이 나옵니다. 단추는 0.43초 뒤에 열렸고, 다시 누르면 실행됩니다. |
| 사람이 적지 않은 사유 | “직접 적은 사유가 필요합니다. 기록할 사유나 메모를 요청에 그대로 적어 다시 요청하십시오.” (W2 뒤로는 이 문장이 나오지 않습니다.) |
| 이름표를 한꺼번에 바꾸는 카드 | 사진의 이름과 축소 사진, 앞뒤의 이름표(사진 1장으로 확인. 여러 장은 단위 시험) |

처음 만든 화면에서는 이른 누름의 안내가 단추 위에 있었습니다. 다음 누름을 시작할 때 안내가 지워지면서 단추가 올라가 그 누름을 잃었습니다. `crosscheck-review-guard.spec.ts`의 새 시험이 찾았고, 안내를 단추 아래에 두고 카드를 결정할 때까지 남겨 고쳤습니다(`7f5235f62`).

### 실행 결과

코드의 마지막 머리는 `6638861f8`입니다. 백엔드 제품 코드는 `2a80a3e56`, 웹 제품 코드는 `7f5235f62`, 백엔드 시험은 `1a4f9db12`가 마지막입니다. `6638861f8`은 `e2e-assistant/journey.spec.ts` 한 파일만 바꾸었습니다.

| 곳 | 대상 | 머리 | 결과 |
| --- | --- | --- | --- |
| 외부 실행 51567166551 | 도우미의 백엔드 시험 전체와 이번에 바꾼 백엔드 시험, 한 번에 57개 파일 | `1a4f9db12` | 통과 1,511, 실패 0, 예상 실패 33, 건너뜀 26 |
| 개발 서버 `a4-1`~`a4-6` | 외부 실행이 건너뛰는 학습 엔진의 여정과 마지막에 고친 파일(6개) | `1a4f9db12` | 통과 151, 실패 0, 예상 실패 3 |
| 개발 서버 | `test_review_security_third_fx_verdictout_1_2026_12_22.py`, `test_review_security_third_c_fx_verdictout_1_2026_12_23.py` | `1a4f9db12` | 통과 6, 실패 0, 예상 실패 1 |
| 개발 서버 | 생성 파일 세 개의 `--check` | `1a4f9db12` | 모두 최신 |
| 외부 실행 51584827633 | `e2e-assistant` 전체(이 회차의 두 번째 실행) | `6638861f8` | 통과 43, 실패 0, 건너뜀 0 |
| 외부 실행 51582197674 | `e2e`에서 도우미 패널에 닿는 10개 파일 | `dec08108a` | 통과 87, 실패 0, 건너뜀 1 |
| 외부 실행 51586262879 | 웹 형식 검사, 린트, 단위 시험, 빌드 | `6638861f8` | 성공 |
| 외부 실행 51582793526 | 위와 같음 | `dec08108a` | 성공 |
| 외부 실행 51565918741 | `e2e-team`: `review-claude-guard`, `second-check-undo`, `line-review`, `roles` | `10fb18154` | 통과 14, 실패 0 |

**고치기 전의 실행**

| 곳 | 대상 | 머리 | 결과 |
| --- | --- | --- | --- |
| 개발 서버 `a2-1`~`a2-6` | 처음에 바꾼 시험 17개 파일 | `e0fc2a72f`의 코드 | 실패 11. 여섯 건은 제품의 문장에서 나온 결함 두 가지(기다리는 합격을 아는 담당자, 확인되지 않은 라인 사진)이고 `2a80a3e56`에서 고쳤습니다. 한 건은 함께 쓰는 서버의 GPU 여유 메모리가 두 번 읽는 사이에 바뀐 환경 문제이며, 나머지는 시험의 준비와 기대였습니다. |
| 외부 실행 51558361760 | 그 가운데 3개 파일 | `7f5235f62` | 통과 59, 실패 8(위와 같은 원인), 예상 실패 1, 건너뜀 2 |
| 외부 실행 51559702066 | 고친 파일 8개 | `2a80a3e56` | 통과 368, 실패 2(합격 카드를 기대한 시험, `10fb18154`에서 고침), 예상 실패 28, 건너뜀 2 |
| 개발 서버 `a3-1`~`a3-6` | 바뀐 도구를 다루는 나머지 55개 파일 | `2a80a3e56` | 통과 2,722, 실패 3(시험의 준비와 기대, `10fb18154`와 `1a4f9db12`에서 고침), 예상 실패 54, 건너뜀 14 |
| 외부 실행 51555770380 | 웹 | `e0fc2a72f` | 형식 1건과 단위 시험 2건 실패. `71f7ad1c3`에서 고침 |
| 외부 실행 51556443330, 51564273466 | 웹 | `71f7ad1c3`, `10fb18154` | 성공 |
| 외부 실행 51556946982 | `e2e` 10개 파일 | `71f7ad1c3` | 통과 85, 실패 2(승인 단추가 움직이는 결함과 시험의 준비, `7f5235f62`에서 고침), 건너뜀 1 |
| 외부 실행 51579781254 | `e2e-assistant` 전체(이 회차의 첫 번째 실행) | `dec08108a` | 통과 42, 실패 0, 오류 1. 아래에 적은 시험의 준비이며 알려진 두 시험의 결함이 아닙니다. |
| 개발 서버 | 그 시험 하나, 고치기 전과 뒤 | `dec08108a`, `6638861f8` | 고치기 전에는 같은 곳에서 시간 초과, 고친 뒤에는 통과 1 |
| 외부 실행 51557751369 | `e2e` 5개 파일 | `7f5235f62` | 통과 35, 실패 0, 건너뜀 1 |

**`e2e-assistant`의 오류 1건.** 긴 여정의 시험이 사진 16장의 이름을 펼친 뒤 승인 단추를 누르는 곳에서 멈췄습니다. 새 규칙에서 단추는 그 줄이 화면에 나온 뒤 0.4초가 지나야 켜지는데, 펼친 목록이 단추를 패널 아래로 밀어 두었고 Playwright의 `click`은 켜지기를 먼저 기다린 뒤에 스크롤합니다. 사람은 단추까지 스크롤해야 누를 수 있으므로 제품은 바꾸지 않았습니다. 시험이 단추까지 스크롤한 뒤 누르게 했습니다(`6638861f8`).

**실행하지 않은 것.** 백엔드 전체 시험, `e2e`와 `e2e-team`의 나머지, `mvg http`(이번에 바꾼 것에 닿는 파일이 없습니다. 기준을 저장하는 `apply.spec.ts`는 영역 분할이라 규칙이 그대로입니다), 실제 언어 모델을 쓰는 도우미, `journey_smoke.py`(두 줄을 고쳤지만 실행하지 않음), 라인 기록의 합격 문장과 느슨한 라인 설정의 문장을 실제 화면에서 보는 일(단위 시험으로만 확인).

## 학습이 막 끝난 뒤의 첫 승인(R170) (2026-12-24)

앞 절들의 “남은 것”에 적은 결함을 고쳤습니다. 커밋은 `014f4d2f1`이고, 제품 코드는 `backend/api/v2/approval_revision.py` 한 파일의 11줄입니다. 지정의 규칙은 건드리지 않았습니다.

**원인.** 학습이 끝났다는 사실(`last_state`)은 작업을 보통으로 조회할 때 저장됩니다. 도우미의 읽기는 아무것도 저장하지 않으므로 학습 직후의 카드는 학습 중인 기록으로 만들어집니다. 승인한 호출은 보통의 쓰기여서 모델을 확인하는 줄(`inspection.py:1128`)에서 먼저 그 기록을 마치고, 그다음에 카드의 번호와 대조합니다. 자기가 저장한 값 때문에 스스로를 거절한 것입니다. 시험을 쓰다가 같은 결함이 `reevaluate`에도 있음을 찾았습니다(412, “모델과 작업 기록 항목이 바뀌어”).

**고친 방법.** 지시의 두 번째 방법(대조에서 작업 조회만이 마치는 부분을 빼는 것)입니다. 모델을 쓰는 도구의 대조에서, 고른 모델의 학습이 `queued`나 `running`으로 저장되어 있으면 `done`으로 봅니다(`approval_revision.py`의 `_ended`). 읽기는 여전히 아무것도 저장하지 않습니다.

**대조가 지키는 것은 그대로입니다.** 이 도구들은 학습이 끝나지 않은 모델을 경로에서 스스로 거절합니다(`model_not_ready` 등). 실패, 중지, 중지하는 중, 삭제, 모델의 다른 기록, 판정 기준, 운영 모델의 변경은 전처럼 다른 번호가 됩니다. `cancel_job`처럼 작업 자체를 다루는 도구와 프로젝트 삭제는 학습 중과 완료를 전처럼 구별합니다. 달라지는 경우는 하나이고 그 도구도 하나입니다. 이 도구들 가운데 정말 학습 중일 때 카드를 만들 수 있는 것은 `reevaluate`뿐입니다. 그 카드를 학습이 끝난 뒤에 승인하면 이제 거절하지 않고 카드에 적힌 그 모델을 다시 평가합니다.

첫 번째 방법(승인 경로가 대조 전에 기록을 마치는 것)은 쓰지 않았습니다. 카드의 번호는 이미 학습 중인 기록으로 만들어졌으므로 그것만으로는 거절이 남습니다.

**새 시험**, `test_first_card_after_training_2026_12_24.py`. 카드와 승인 사이에 화면의 경로를 부르지 않고, 저장된 기록이 아직 학습 중인 것을 먼저 확인합니다. 여정 시험은 그대로입니다.

| 시험 | `da1661e31`의 제품 코드 | 지금 |
| --- | --- | --- |
| 학습 직후의 첫 카드를 한 번 승인: `inspect_uploaded`, `reevaluate` | 실패(409, 412) | 통과 |
| 학습의 끝만 빼고 나머지 변경은 다른 번호: 도구 네 가지 | 실패 | 통과 |
| 카드와 승인 사이에 목표 미검률을 바꾸면 412이고 검사가 없음 | 통과 | 통과 |
| `cancel_job`은 학습 중과 완료를 구별 | 통과 | 통과 |

카드와 승인 사이에 운영 모델을 바꾸면 거절하는 `test_operating_model.py::test_inspection_start_rechecks_the_settings_seen_before_upload`는 쓰인 그대로 통과합니다. 기대가 바뀐 시험은 없습니다.

**고치지 않은 이웃한 경우(코드를 읽어 찾았고 실행해 보지 않음).** 둘 다 잘못 기록하거나 시작하지 않으며, 다시 요청하면 됩니다.

- `compare_models`는 저장된 상태가 `done`이 아니면 카드를 만들지 않습니다(`comparison_preview.py`의 `preview_comparison`). 학습 직후 아무도 작업을 조회하지 않았으면 방금 끝난 모델의 비교가 “비교할 수 없음”(422)으로 끝날 수 있습니다.
- 자동 합격 기준을 바꾸는 `patch_project`와, 모델 하나를 다루는 `describe_model`, `delete_model` 같은 도구는 카드와 승인 사이에 열려 있던 화면이 학습의 끝을 저장하면 412로 한 번 거절될 수 있습니다. 승인한 호출 자체는 대조 전에 그 기록을 마치지 않습니다.

### 실행 결과

| 곳 | 대상 | 머리 | 결과 |
| --- | --- | --- | --- |
| 개발 서버 `r170-red` | 새 시험 | `da1661e31`의 제품 코드 | 통과 2, 실패 6(기대한 실패) |
| 개발 서버 `r170-green` | 새 시험과 `test_operating_model.py` | `014f4d2f1`의 제품 코드 | 통과 99, 실패 1. 실패는 새 시험이 검사의 끝난 상태를 `done`으로 잘못 적은 것이며(`completed`가 맞음) 커밋 전에 고쳤습니다. |
| 개발 서버 `r170-engine` | 새 시험과 `test_assistant_product_journeys.py`(학습 엔진을 쓰는 여정, 외부 실행은 건너뜀) | `014f4d2f1` | 통과 30, 실패 0 |
| 외부 실행 51593602990 | 승인 경로의 백엔드 시험, 한 번에 61개 파일(도우미 시험 전체와 승인 번호를 다루는 파일) | `014f4d2f1` | 통과 1,230, 실패 0, 예상 실패 34, 건너뜀 27 |
| 외부 실행 51600251484 | `e2e-assistant` 전체 | `014f4d2f1` | 통과 43, 실패 0, 건너뜀 0 |

**실행하지 않은 것.** 백엔드 전체 시험, 웹과 그 밖의 브라우저 시험(웹 파일은 바뀌지 않음), 실제 언어 모델을 쓰는 도우미.

## 승인 뒤에 생기는 합격과 쉬워지는 설정(AD-12, AD-13, AD-14) (2026-12-25)

다른 계열의 확인이 `e495d9f26`에서 찾은 일곱 경우 가운데 여섯을 다룹니다. 재현 커밋은 바꾸지 않고 가져왔고(`6d58a752b`), 결정마다 커밋이 하나입니다. 경우 1(이름표 변경)은 R186이며 이 브랜치의 일이 아니어서 예상 실패로 남기고 이유에 번호를 적었습니다.

**설명서에 쓸 한 문장.** “도우미는 어떤 사진이나 라인 기록이 새로 합격이 되거나 합격이 쉬워지는 일에는 승인 카드를 만들지 않고, 그 일을 직접 할 수 있는 화면으로 연결합니다.”

### AD-12: 다른 사진이나 라인 기록이 합격이 되는 일

사람의 불합격은 같은 사진의 합격을 모두 멈춥니다. 그 불합격을 되돌리거나, 영역의 답을 바꾸거나, 그 검사를 삭제하면 다른 검사의 합격이 풀립니다. 카드는 처리하는 사진만 보았습니다.

**묻는 방법.** 새 모듈 `backend/api/v2/pass_releases.py`의 함수 하나입니다. 경로가 실제로 하는 쓰기를 트랜잭션 안에서 해 보고 되돌리면서, 합격을 멈추는 조건의 목록(`pass_stops.Stops`)에 전과 후를 묻습니다. 기록 하나를 읽는 법은 알림이 쓰는 것과 같은 함수(`notice_follow._passes`)입니다. 무엇이 합격을 멈추는지에 대한 규칙은 이 모듈에 없습니다. 어떤 기록에 물을지만 고릅니다: 처리하는 기록, 같은 사진의 기록, 사진을 알 수 없는 기록, 현장 근거가 달라져 문이 열린 모델의 합격, 사진을 알 수 없는 불합격이 없어질 때는 모든 합격.

**언제 묻는가.** 카드를 만들 때, 승인한 뒤 카드의 내용을 다시 볼 때, 저장하는 트랜잭션 안에서 묻습니다. 마지막 물음이 있어서 그사이에 다른 사람이 합격으로 판정해도 놓치지 않습니다. 하나라도 있으면 아무것도 저장하지 않고 처리하는 사진이나 기록의 화면으로 연결하는 문장으로 끝납니다. 예: “이 판정을 되돌리면 지금 합격이 아닌 다른 검사 1건의 사진 1장이 합격이 됩니다. 도우미에서는 되돌리지 않습니다. 검토 화면에서 내용을 확인한 뒤 직접 처리하십시오.”

**화면에서 쓰는 방법(S386).** `pass_releases.asking()` 안에서 경로의 함수를 부르면 저장하지 않고 수만 답합니다. 삭제는 `lifecycle.deletion_releases`입니다. 이때 쓰는 연결은 커밋이 막혀 있습니다. 문구의 수는 `pass_releases.told`입니다. 화면은 이번에 바꾸지 않았고, 화면에서 하는 같은 일도 전과 같습니다.

승인 카드를 만드는 도구를 모두 보았습니다.

| 도구 | 다른 합격을 풀 수 있는가 | 카드 | 시험 |
| --- | --- | --- | --- |
| `undo_inspection` | 예. 같은 사진의 불합격, 확인한 미검, 두 번째 사람으로 한 동의가 없어집니다. | 물어보고 거절 | `test_pass_releases…`의 네 시험, 경우 2 |
| `review_region` | 예. 불량으로 확인한 영역이 불량 의견입니다. | 물어보고 거절 | 위와 같음, 경우 3 |
| `delete_inspection` | 예. 같은 사람이 나중에 합격으로 판정했으면 삭제한 검사의 불합격이 더는 멈추지 않습니다. 사진을 알 수 없는 불합격은 앞 회차의 문장이 먼저입니다. | 물어보고 거절 | 위와 같음, 경우 4 |
| `confirm_line` | 같은 사진의 합격은 풀지 않습니다. 불합격을 되돌린 라인 기록은 사람을 기다리고, 기다리는 기록도 같은 사진을 계속 멈춥니다(`carried.line_word`). 모델이 놓친 것으로 센 불합격이면 현장 근거가 달라져 그 모델의 합격이 풀릴 수 있습니다. | 물어보고, 풀리는 것이 있을 때만 거절 | `test_a_line_reject_that_is_taken_back…`, `test_a_line_reject_that_kept_the_model_back…` |
| `review_inspection`(불합격, 분류) | 불합격은 의견을 없애지 않지만 현장 근거를 바꿉니다. | 물어보고 거절 | `test_what_was_found_in_the_field…`가 근거를 봅니다. |
| `archive_inspection` | 아니요. 보관한 검사의 판정은 계속 셉니다. 삭제만 다릅니다. | 전과 같음 | `test_archiving_takes_no_reject_away` |
| `review_action` | 아니요. 맡기와 놓기, 전문가 답변뿐입니다. 두 번째 확인의 답은 카드가 없습니다. | 전과 같음 | `test_the_second_persons_word_is_refused…` |
| `patch_photo`, `bulk_move`, `put_annotation`, `review_prelabel`, `accept`, `import_labels_folder`, `import_staged_labels`, `apply_photo_info`, `assign_photos`, `delete_region_draft`, `put_region_draft` | 아니요. 저장 평가는 평가할 때의 이름표와 답을 그대로 가지고 있습니다(`designation.stored_pass_facts`). 지금 이름표를 읽지 않습니다. | 전과 같음 | `test_no_change_of_a_photo…`(`patch_photo`, `bulk_move`) |
| `delete_photo`, `delete_photos`, `exclude_photos`, `restore_photos`, `reindex_photos` | 아니요. 위와 같은 까닭이며 검사한 사진이 아니라 학습용 사진을 다룹니다. | 전과 같음 | `test_no_change_of_a_photo…`(`delete_photo`, `exclude_photos`) |
| `reevaluate` | 아니요. 다시 평가한 모델은 저장 평가로 합격을 주지 않습니다(`stored_pass_facts`가 근거 없음으로 답함). | 전과 같음 | 코드로 확인 |
| `delete_model` | 아니요. 운영 모델은 삭제할 수 없고, 운영 모델이 아닌 모델의 합격은 이미 멈춰 있습니다. | 전과 같음 | 코드로 확인 |
| `rename_label` | 아니요. 저장된 평가나 모델이 아는 이름은 다른 이름표가 가져가지 못합니다(R186, 공동 작업본에서 해결). | 그런 이름이면 거절 | 경우 1(보통 시험) |
| `delete_label` | 사진이 없는 이름표만 지웁니다. 양품 이름표를 지우면 양품이 없는 상태가 되어 합격이 멈춥니다. | 전과 같음 | 코드로 확인 |
| `patch_project`, `review_settings`, `field_settings`, `drift_thresholds` | AD-13, AD-14 | 아래 | 아래 |
| `activate_model`, `anomaly_auto_ok` | 앞 회차의 결정(R148) | 카드 없음 | 승인 카드 시험 |
| 검사와 학습의 시작·중지·복사, 보고서, 설명, 계정, 키, 연결, 보존, GPU, 추천 분할과 합성 미리보기, 나머지 도구 | 아니요. 저장된 판정을 다시 쓰지 않습니다. 복사와 새 검사는 그때의 합격을 다시 묻습니다. | 전과 같음 | 해당 없음 |

일괄로 판정을 바꾸거나 되돌리는 도구, 삭제한 검사를 되살리는 도구는 도우미에 없습니다.

### AD-13: 기본값으로 되돌릴 때의 값

되돌리면 쓰이는 값을 저장된 값 없이 계산하는 함수가 하나입니다(`routes.default_review_threshold`). 거절하는 판단, 카드, 프로젝트의 답(`defaultReviewThreshold`)이 모두 이것을 씁니다. 전에는 이상 탐지의 기본값이 저장된 값에 따라 달라져, 합격이 쉬워지는 되돌리기를 알아보지 못했습니다.

- 카드는 두 값을 적습니다: “재검 기준값 · 0.9 → 기본값(0.8)”.
- 합격이 쉬워지는 되돌리기는 값을 직접 적은 것과 똑같이 거절합니다. 기본값을 알 수 없으면 쉬워지는 것으로 봅니다.
- **화면이 값을 얻는 곳.** 이상 탐지의 결과 화면은 저장하기 전에 단추에 값을 적으며(“자동 값으로 되돌리기(0.8)”) 프로젝트의 `defaultReviewThreshold`를 씁니다. 분류와 검출의 결과 화면은 기준 미리보기의 `selectedThreshold`를 쓰고, 두 값이 같음을 `test_v2_evaluation_charts.py`가 봅니다. 분할의 결과 화면에는 되돌리는 단추가 없고, 프로젝트 설정 화면은 재검 기준값을 보이지 않습니다.
- 시험: `test_a_reset_names_the_value_that_will_be_in_force`(작업 네 가지), `test_a_reset_to_a_value_that_nobody_knows_has_no_card`, 경우 5.

### AD-14: 합격 규칙이 읽는 프로젝트 설정

규칙은 하나입니다. 카드에서는 쉬워지는 방향을 화면으로 연결하는 문장으로 거절하고, 엄격해지는 방향은 카드가 남습니다. 표는 제품의 `settings_preview.EASIER`이고 시험이 표의 모든 줄을 요구합니다. 시험은 따로 적지 않으면 `test_a_card_moves_a_setting_only_to_where_a_pass_is_harder`이며, 현장 설정은 `field_settings`와 `patch_project` 안의 두 길을 모두 봅니다.

| 설정 | 합격이 쉬워지는 방향 | 카드 | 연결하는 화면 |
| --- | --- | --- | --- |
| `missRateTarget` | 올림 | 거절(경우 6) | 프로젝트 설정 |
| `targetReviewShare` | 내림 | 거절 | 프로젝트 설정 |
| `secondCheckPercent` | 내림 | 거절. 기다리는 합격이 있으면 그 수를 말합니다. | 프로젝트 설정 |
| `secondCheckBlind` | 켬에서 끔 | 거절 | 프로젝트 설정 |
| `partCheckAllowed` | 끔에서 켬 | 거절 | 프로젝트 설정 |
| `fieldAuditPercent` | 내림 | 거절 | 프로젝트 설정 |
| `fieldPendingHours` | 늘림 | 거절 | 프로젝트 설정 |
| `reviewRate`, `passToFailRate`, `inputRelativeChange` | 올림 | 거절 | 변화 감지 |
| `normalLabel` | 다른 이름표로 바꿈, 잃어버린 양품 이름표를 다시 정함, 운영 모델이나 저장 평가가 있는데 처음 정함 | 거절. 지우는 것과, 아무 결과도 없을 때 처음 정하는 것은 카드가 남습니다(`test_a_good_label_is_named_by_a_card_only_before_there_is_a_result`). | 사진과 이름표 |
| `reviewThreshold` | 작업마다 다름 | 거절(앞 회차의 AD-7과 이번의 AD-13) | 결과 |
| `goodOnlyStartingMode` | 먼저 허용 | 서버가 누구에게나 거절합니다. 합격을 여는 값이 아닙니다. | 해당 없음 |
| 검사 영역, 저장 평가의 최소 불량 수, 변화 감지의 감시와 보류 해제, 보정 | 여러 가지 | 도우미에 도구가 없습니다. | 해당 없음 |

**화면의 이름이 지시와 다른 두 곳.** 양품 이름표를 정하는 칸은 프로젝트 설정이 아니라 사진과 이름표 화면에 있고, 변화 감지의 기준은 변화 감지 화면에 있습니다. 문장이 없는 칸으로 보내지 않도록 그 화면을 말합니다.

**경우 7.** 동작을 바꾸지 않았습니다. 예상 실패의 표시를 없애고, 분할과 이상 탐지에서 일반 변경은 저장되고 같은 값의 카드는 거절된다는 설계 그대로의 시험으로 두었습니다. 관리자가 일반 설정으로 기준을 완화할 수 있어야 하는지는 정해지지 않은 질문입니다.

### 규칙과 함께 기대가 바뀐 시험

카드로 합격이 쉬워지는 방향을 승인하던 준비만 바꾸었습니다. 따로 적지 않으면 AD-14 커밋에 있습니다.

| 시험 | 전 | 지금 |
| --- | --- | --- |
| `assistant_every_tool.py` | 변화 감지의 `passToFailRate` .1을 카드로 저장 | 더 엄격한 .01 |
| `test_assistant_project_changes.py`, `web/e2e-assistant/journey.spec.ts` | 확인으로 보낼 양품 비율을 내림 | 올림 |
| `test_assistant_settings_preview.py` | 두 사람 확인을 끄는 카드 | 켜는 카드 |
| `test_crosscheck_astra_fix_2026_12_20.py` | 기본값보다 엄격한 목표를 되돌리는 카드 | 기본값과 같거나 느슨한 목표를 되돌리는 카드 |
| `test_crosscheck_astra_round2_2026_12_22.py`, `test_crosscheck_astra_round3_2026_12_22.py`, `test_review_claude_astra_round2_2026_12_22.py` | 두 사람 확인을 끄거나 의견 가리기를 끄는 카드 | 켜는 카드. 다른 설정으로 같은 경쟁 상황을 만듭니다. |
| `test_assistant_approval_door_2026_12_24.py` | 기다리는 합격이 없으면 두 사람 확인을 끄는 카드, 양품 이름표를 처음 정하는 카드 | 거절. 결과가 없을 때의 이름표만 카드가 남습니다. |
| `test_one_verdict_at_every_exit.py`(AD-12) | 합격을 묻는 곳의 목록 | `pass_releases.released` 한 줄을 더함 |

### 알아 둘 것

- 원장이 이전 버전의 모양이면 위 네 가지 일에는 카드 대신 프로젝트를 먼저 열라는 문장이 나옵니다. 색인만 없는 것은 묻는 데 지장이 없습니다. 이전 버전의 검사 기록은 읽을 때와 같은 단계로 트랜잭션 안에서 정리해 묻고 되돌립니다.
- 물음은 합격으로 적힌 기록을 모두 훑습니다. 현장 근거의 문이 열리는 경우에만 한 번 더 훑습니다. 큰 원장에서 걸리는 시간은 재지 않았습니다.
- 라인 기록의 불합격을 되돌려 현장 근거가 달라지는 경우는 물음의 결과를 대신 넣은 시험으로 문장과 거절을 보았고, 근거가 달라지는 쪽은 검사 사진으로 보았습니다. 둘을 한 번에 지나는 시험은 없습니다.
- 화면을 보다가 찾았고 고치지 않은 것: “비율”처럼 조회로 읽는 낱말이 있고 바꾸는 말이 “낮추십시오”나 “높이십시오”뿐인 요청은 조회 요청으로 분류되어 “조회 요청이라 바꾸지 않았습니다”로 끝납니다(`backend/assistant/intent.py`의 `_CHANGE`에 두 낱말이 없었습니다). W8에서 고쳤습니다.

## 실제 화면을 돌아본 뒤(W1~W8) (After the live walk, 2026-12-25)

한 사람이 `e495d9f26`을 실제 서버에서 돌아보며 찾은 것 가운데 여덟 가지입니다. 결정마다 커밋이 하나입니다. AD-12부터 AD-14까지와 함께 `e495d9f26`부터의 변경 하나로 확인받습니다.

**설명서에 쓸 세 문장.** “화면에서 사람이 적어야 하는 사유는 도우미가 대신 적지 않습니다. 그런 일은 카드 없이 그 화면으로 연결합니다.” “도우미의 카드로 승인한 판정은 이름 옆에 ‘(도우미 승인)’이 붙습니다.” “프로젝트 소유자에게는 개별 역할을 지정할 수 없습니다. 소유자의 역할을 바꾸려면 서버 관리자가 소유권을 먼저 이전합니다.”

### W1: 도우미 안에서 누른 키

**방법은 하나이고 지시의 판단이 맞았습니다.** `web/src/assistant/activity.ts`의 `keepKeys`가 `body`에서 도우미의 키를 멈추므로 `window`와 `document`에서 뒤에 듣는 화면은 받지 못합니다. 먼저(capture) 듣는 곳만 `inPanel`로 묻습니다. 초점은 `web/src/assistant/keepFocus.ts` 하나가 지킵니다. 초점을 가진 것이 사라지면 요청 칸으로 옮기고, 실행 중이라 요청 칸이 없으면 패널 자체에 두었다가 칸이 생기면 옮깁니다. 승인 단추로는 옮기지 않습니다.

지시가 적은 수와 다른 점이 있습니다. 먼저 듣는 곳은 셋이 아니라 도우미 자신을 빼고 다섯입니다. 아래의 넷은 일부러 도우미의 키도 듣게 두었습니다.

| 듣는 곳 | 일 | 순서 | 도우미의 키 |
| --- | --- | --- | --- |
| `assistant/activity.ts` | 일하는 중인지 | 먼저 | `inPanel`로 물음 |
| `assistant/activity.ts` `keepKeys` | 이 방법 자체 | 뒤 | `inPanel`로 물음 |
| `components/ShortcutSheet.tsx` | 단축키 안내 | 먼저 | `inPanel`로 물음 |
| `screens/inspection/SettlePanel.tsx` | Z로 되돌리기 | 먼저 | `inPanel`로 물음 |
| `screens/AccountSecurity.tsx` | 자리 비움 시간 | 먼저 | **들음.** 도우미에서 일하는 사람도 로그인한 채로 둡니다. |
| `screens/help/HelpButton.tsx` | F1 | 먼저 | **들음.** 도움말을 열 뿐입니다. |
| `screens/inspection/useConfirmGate.ts` (`keyup`) | 누르고 있는 키 | 먼저 | **들음.** 화면에서 누르고 도우미에서 뗀 키도 뗀 것입니다. |
| `components/ZoomStage.tsx` (`keyup`) | 누르고 있는 키 | 뒤 | **들음.** 위와 같습니다. |
| `components/ZoomStage.tsx` | 사진 옮기기 | 뒤 | 닿지 않음 |
| `screens/inspection/ReviewMode.tsx` | 한 장씩 확인 | 뒤 | 닿지 않음 |
| `screens/inspection/LineReview.tsx` | 라인 재검 | 뒤 | 닿지 않음 |
| `screens/access/SecondInspectionCheck.tsx` | 두 번째 확인 | 뒤 | 닿지 않음 |
| `screens/access/SecondLabel.tsx` | 두 번째 이름표 | 뒤 | 닿지 않음 |
| `screens/prelabel/useProposalReview.ts` | 제안 검토 | 뒤 | 닿지 않음 |
| `screens/reading/ReadingData.tsx` | 읽기 자료 | 뒤 | 닿지 않음 |
| `screens/data/ClassificationBoard.tsx` | 분류판 | 뒤 | 닿지 않음 |
| `screens/data/DetectionEditor.tsx`, `MaskCanvas.tsx`, `RegionSetup.tsx`, `SegmentationEditor.tsx` | 박스, 마스크, 검사 영역 편집 | 뒤 | 닿지 않음 |
| `screens/data/LabelDrafts.tsx` | 이름표 초안 | 뒤 | 닿지 않음 |

`web/src/assistant/activity.test.ts`가 이 표를 가지고 있고, 표에 없는 곳이 생기면 실패합니다. 네 판정 화면은 `web/e2e-assistant/keys.spec.ts`가 실제 서버에서, 나머지 화면과 패널 자신의 키는 `web/e2e/assistant-keys.spec.ts`가 봅니다. 패널을 ✕로 닫을 때의 초점은 바꾸지 않았습니다.

### W2, AD-15: 사람이 적어야 하는 사유

양품으로 바꾸는 사진(한 장이든 여러 장이든) 가운데 모델이 놓친 불량이 있으면 카드가 없습니다. 서버가 언제나 묻고, 화면의 문장과 그 사진을 분류판에서 선택해 여는 연결로 끝납니다(코드 `assistant_missed_defect`). 이것으로 AD-6도 닫혔습니다.

카드에 사람이 채우는 칸을 더하지 않았습니다. 화면이 사유를 요구하는 일은 모두 카드가 없는 쪽을 골랐습니다. 그 화면에는 칸, 경고, 사진을 크게 보는 자리가 함께 있습니다.

| 일 | 화면이 요구하는 글 | 도우미 |
| --- | --- | --- |
| `patch_photo`, `bulk_move`: 모델이 놓친 불량을 양품으로 | 바꾸는 사유 | 카드 없음. 사진과 이름표 화면의 그 사진으로 |
| `patch_photo`, `bulk_move`: 그 밖의 이름표 | 없음 | 카드. 모델이 낸 사유는 호출에서 빼며 저장하지 않습니다. |
| `flag_expert` | 확인이 필요한 이유 | 카드 없음. 그 사진으로 |
| `ask_label_confirmation`(병합 회차에서 더함) | 요청 사유 | 카드 없음. 놓친 불량을 양품으로 바꾸는 요청은 사진과 이름표 화면의 그 사진으로, 그 밖에는 결과 확인 화면으로. 요청할 수 없는 사진이면 그 까닭을 말합니다. |
| `review_inspection`: 처리하지 못한 사진의 마감 | 처리 불가 사유 | 카드 없음. 검토 화면의 그 사진으로 |
| `review_inspection`, `confirm_line`: 의견이 다른 사진의 판정 | 없음. 최종 결정(정리)만 요구하며 도우미에 그 도구가 없습니다. | 카드(W5) |
| `confirm_line`: 부품을 직접 확인했다는 기록 | 확인한 내용 | 카드 없음 |
| `review_action`: 동의, 다른 의견, 전문가 답변의 확정 | 의견에 따라 다름 | 카드 없음(앞 회차) |
| `review_action`: 맡기, 놓기 | 없음(메모는 선택) | 카드. 메모는 빼고 저장합니다. |
| `activate_model` | 지정 사유 | 카드 없음(앞 회차) |
| `anomaly_auto_ok`: 허용 | 직접 적는 확인 | 카드 없음(앞 회차) |
| `start_training`, `search_models`: 확인한 제한 | 글이 아니라 화면에서 표시하는 확인 칸 | 카드. 정해진 코드 하나이며 카드에 “확인한 제한”으로 보입니다. 이 회차에서 바꾸지 않았습니다. |
| `describe_model`, `create_snapshot` | 없음 | 카드. 설명이 곧 저장할 내용이고 카드에 그대로 보입니다. |
| 최종 결정(정리), 보정, 변화 감지의 보류 해제, 합격 기준의 표본 수, 합격 복사 | 화면마다 있음 | 도구 없음(`route_policy.py`의 제외 목록) |

### W3부터 W8까지

- **W3.** 카드로 승인한 판정의 원장에 `viaAssistant`가 남고, 결과 목록, 이력, 보고서의 표(화면과 표 파일)에서 이름 옆에 “(도우미 승인)”이 붙습니다. 없는 기록은 아무 말도 하지 않으며 저장된 기록을 다시 쓰지 않습니다. 기록을 되살리는 길(`record_recovery.py`)도 이 표시를 지킵니다. 한 장씩 확인의 “판정됨” 줄은 바꾸지 않았습니다.
- **W4.** 두 카드에서 눈에 보이는 것이 모두 같습니다. 서로 다른 값은 사진의 번호와 이름(다른 사진이므로), 그리고 보이지 않는 `revision`, `override`, 기록의 대조값(`recordDigest`)입니다. 보이지 않는 값은 브라우저가 받는 자료에는 있습니다. 그 밖에 두 카드에서 다른 값은 없습니다.
- **W5.** 의견이 다른 사진과 라인 기록의 카드가 화면의 문장을 말합니다. 최종 결정을 맡은 담당자와 관리자에게는 두 의견을, 다른 사람에게는 다시 확인하러 돌아왔다는 사실만 말합니다. 화면이 다른 사람에게 의견을 말하지 않기 때문입니다. 화면은 이 판정에 사유를 요구하지 않으므로 카드가 남습니다.
- **W6.** 라인 기록의 카드를 없애지 않고 세 사실을 더했습니다. 필요한 값이 이미 기록에 있어 이쪽이 작습니다. 부품 번호, 라인에 답한 판정, 이미 보낸 답은 바뀌지 않는다는 문장입니다. 답을 알 수 없으면 알 수 없다고 말합니다. 이 값이 없는 옛 카드는 승인할 수 없습니다.
- **W7.** 서버가 소유자에게 개별 역할을 지정하지 않습니다(409 `owner_role`). 소유권 이전은 전과 같습니다. 이미 있는 역할은 서버 관리자만 없앱니다(병합 회차에서 바뀜). **이 변경 전에 낮아진 소유자**는 설정 화면의 그 줄에 개별 역할의 이름이 그대로 보입니다. 서버 관리자에게만 “개별 역할 해제” 단추가 있고, 누르면 소유자의 권한이 돌아옵니다. 소유자 자신은 스스로 되돌릴 수 없으며 관리자에게 요청해야 합니다.
- **W8.** (1) 합격인지를 값이 모두 있는지보다 먼저 묻습니다. (2) 사람이 바뀌면 기억한 요청을 잊고, 그 사람의 기다리는 카드를 엽니다. (3) 여덟 낱말이 바꾸는 말이 되었습니다. (4) 운영 중인 모델의 삭제는 카드 대신 화면의 문장입니다. (5) ‘검사 구분’의 변경을 도구에서 뺐습니다. 프로젝트를 만들 때만 정합니다. 값이 그대로인 카드는 “현재 설정과 같습니다.”라고 하며 부수 효과를 말하지 않습니다. 병합 회차에서 고쳤습니다: 저장된 값과 같은 값은 카드에 올리지 않고, 같은 값뿐이면 카드가 없습니다. 이 일을 하던 서버의 한 줄(`reviewed is None`)은 없앴습니다. 맨 끝의 “묶음과의 병합”에 있습니다.

### 병합하는 사람이 지킬 줄

| 줄 | 까닭 |
| --- | --- |
| `web/src/screens/inspection/SettlePanel.tsx:65`의 `inPanel(e) \|\|`와 그 import | 네 판정 화면에서 바꾼 유일한 줄입니다. 이 화면은 먼저 듣습니다. 화면을 다시 쓰면서 키를 먼저 듣게 하면 같은 물음을 넣어야 하고, 표의 시험이 그것을 봅니다. |
| `backend/api/v2/inspection.py`의 `meta.update(shown.by_assistant(request))` | W3, 사진의 판정을 기록하는 한 곳 |
| `backend/api/v2/line_inference.py`의 `event.update(shown.by_assistant(request))` | W3, 라인 기록의 판정을 기록하는 한 곳 |
| `backend/api/v2/inspection.py`의 `settlement_of`, `came_back` | W5를 위해 있던 코드를 옮겼습니다. 화면과 카드가 같은 함수를 부르며 동작은 그대로입니다. |
| `backend/api/v2/routes.py`의 `changed_settings`와 `runtime.py`에서 이것을 부르는 곳 | W8. 저장된 값과 같은 값은 카드에 올리지 않습니다(병합 회차에서 바뀜). |
| `AccountSecurity.tsx`, `HelpButton.tsx`의 먼저 듣는 줄, `ZoomStage.tsx`가 만드는 `KeyboardEvent` | W1. 심사가 더한 세 곳이며 `activity.test.ts`가 이름으로 봅니다. |
| `backend/assistant/runtime.py`와 `photo_edits.py`의 W2 거절 | `fx-secondlabel-1`은 같은 경우에 카드의 문장을 더합니다. 합칠 때 거절이 남아야 합니다. |

### 기대가 바뀐 시험

| 시험 | 전 | 지금 |
| --- | --- | --- |
| `test_assistant_approval_door_2026_12_24.py`(W2) | AD-6은 예상 실패. 사람이 요청에 적은 사유는 놓친 불량의 카드와 전문가 확인의 카드에 쓰임 | 어떤 사유가 있어도 카드가 없고 그 사진으로 연결. 예상 실패를 없앰. 승인 도구의 모든 사유 칸에 답이 있는지 보는 시험을 더함 |
| `test_crosscheck_review_guard_2026_12_20.py`(W2) | 놓친 불량의 카드가 사유를 요구함 | 카드가 없음. 화면의 경로가 사유를 요구하는 단언은 같음 |
| `test_assistant_decision_preview.py`(W2, W8) | 처리하지 못한 사진의 마감 카드. 번호가 빠진 합격은 422 | 카드가 없음. 번호가 빠진 경우는 불합격으로 확인하고, 합격은 자기 문장으로 끝남 |
| `test_assistant_reads_change_nothing_2026_12_22.py`(W2) | 카드가 없는 도구의 목록 | `flag_expert`를 더함 |
| `test_project_roles.py`, `test_assistant_access_changes.py`(W7) | 소유자에게 개별 역할을 지정해 준비함 | 준비: 이전 버전이 남긴 상태를 직접 저장. 관리자의 역할을 보는 시험은 소유권을 먼저 넘김. 단언은 같음 |
| `web/src/assistant/RunTimeline.test.ts`, `inspection.test.ts`(W6, W8) | “48시간 → 48시간”. 라인 카드에 부품과 답이 없음 | “48시간 · 현재 설정과 같습니다.” 라인 카드의 준비 자료에 두 값을 더함 |
| `test_assistant_undo_second_answer_2026_12_24.py`(AD-12) | 되돌리기 함수가 불린 횟수 | 저장한 횟수. 무엇이 합격이 되는지 묻느라 썼다가 되돌리는 부름은, 카드를 만들 때든 승인한 뒤든 세지 않음 |
| `test_assistant_photo_edits.py`(W2) | 요청에 사유가 있으면 놓친 불량의 카드가 나옴 | 사유가 있든 없든 카드가 없고 이름표가 그대로임 |
| `approval_values.py`의 목록(W4) | 판정 카드에 기본값을 보이는 칸이 있다고 적음 | 그 칸(`override`)을 카드에서 뺐으므로 줄을 지움. `test_assistant_write_values.py`가 이 목록을 봄 |

### 실행이 찾아 고친 결함

넓은 묶음을 돌리기 전에는 드러나지 않았던, 이 두 회차의 코드가 만든 결함 네 가지입니다. 모두 해당 커밋 안에서 고쳤습니다.

| 결함 | 영향 | 커밋 |
| --- | --- | --- |
| 알림이 쓰는 함수의 이름을 바꾸면서 같은 파일의 다른 두 곳을 고치지 않음 | 합격으로 들은 수신처가 그 합격이 끝났다는 정정을 받지 못함 | AD-12 |
| 이전 버전 모양의 검사 기록에는 묻지 않고 거절함 | 그런 검사의 사진에 불합격 카드가 만들어지지 않음 | AD-12 |
| 옮긴 코드에 없는 변수를 한 줄이 계속 씀 | 의견을 정리한 사진을 담당자가 열거나 정리하면 서버 오류 | W5 |
| 요청에 `scope`가 있다고 가정함 | 서버 밖에서 만든 요청 객체를 쓰는 시험만 실패 | W3 |

### 실행 결과

“서버”는 개발 서버, “호스팅”은 GitHub의 실행기입니다. 이 Mac에서는 아무 시험도 돌리지 않았습니다. 제품 코드의 마지막 머리는 `5f9c20b4a`, 시험까지의 마지막 머리는 `95b8b79cf`입니다. 그 뒤로는 이 문서만 바뀌었습니다. 고친 것을 결정마다의 커밋에 합치면서 번호가 바뀌었으므로, 표의 번호는 그때 돌린 내용의 번호입니다.

| 곳 | 무엇 | 머리 | 결과 |
| --- | --- | --- | --- |
| 호스팅 51663747695 | 백엔드 73개 파일(도우미 파일의 뒤 절반, 앞 절반의 실패를 고친 세 파일, 목록에 빠졌던 세 파일) | `12f20032a` | 3,041 통과, 2 실패, 60 예상 실패, 16 건너뜀. 실패 둘은 새로 쓴 시험 하나가 응답의 칸 이름을 잘못 적은 것(`code` → `reason`)이며 고친 뒤 서버에서 2 통과 |
| 호스팅 51653608778 | 백엔드 67개 파일(앞 절반) | `41ab49125` | 1,687 통과, 13 실패, 40 예상 실패, 35 건너뜀. 13개는 모두 바뀐 규칙의 옛 기대(위의 표)이며 고친 뒤 51663747695과 서버에서 통과 |
| 서버 | 넘겨주기 목록과 고친 파일: 공개본에서 뺀 파일, `test_after_live_walk_…`, `test_assistant_route_metadata`, `test_assistant_tool_disclosure` | `12f20032a` | 37 통과, 1 예상 실패 |
| 서버 | `test_assistant_approval_door_…`, `test_first_card_after_training_…`, `test_assistant_write_values` | `12f20032a` | 102 통과, 11 건너뜀 |
| 서버 | `test_assistant_cards_match_writes_…`, `test_assistant_reads_change_nothing_…`, `test_assistant_photo_edits`, `test_assistant_undo_second_answer_…` | `12f20032a` | 88 통과, 2 실패(위와 같은 둘, 고친 뒤 2 통과) |
| 서버 | 판정 이력 다섯 파일 / 판정 카드, 이견 정리, `test_after_live_walk_…` | `41ab49125` | 56 통과, 2 예상 실패 / 80 통과 |
| 서버 | 화면 단위 시험 전부(212개 파일) | `12f20032a` | 2,101 통과, 1 실패, 1 예상 실패. 실패는 새 시험의 준비 자료이며 고친 뒤 도우미 폴더 455 통과, 1 예상 실패 |
| 서버 | `keys.spec.ts`(네 판정 화면) / `assistant-keys.spec.ts` | `12f20032a` | 1 통과 / 8 통과. `keys.spec.ts`는 목록의 순서를 정한 뒤 여덟 번 되풀이해 8 통과 |
| 서버 | 형식, 타입, 린트 | `5f9c20b4a`와 고친 `keys.spec.ts` | 모두 0건 |
| 호스팅 51677334135 | `mvg assistant` | `5f9c20b4a` | 43 통과, 1 실패(`keys.spec.ts`의 마지막 단언, 아래의 결함) |
| 호스팅 51684256421 | `mvg assistant`(도우미 화면 전부, 고친 `keys.spec.ts` 포함) | `95b8b79cf` | 44 통과, 실패 없음 |
| 호스팅 51678643425 | `mvg web`(타입, 린트, 단위 시험, 빌드) | `5f9c20b4a` | 통과. 단위 시험 2,102 통과, 1 예상 실패 |

`12f20032a`와 `5f9c20b4a`의 차이는 시험 세 파일과 `AnomalyReview.tsx`의 줄바꿈뿐입니다. `41ab49125`와의 차이는 거기에 `approval_values.py`의 목록 한 줄, 값이 그대로인 카드의 경고 문장(`RunTimeline.tsx`), 시험 두 파일이 더해집니다.

고치기 전의 실행도 적습니다. 호스팅 51624201226(102개 파일)은 실행기의 시간 제한으로 끊겼습니다(3,066 통과, 19 실패). 세 과정 가운데 하나가 실패를 이어 내다가 멈추었고, 결함을 고친 뒤로는 다시 나타나지 않았지만 멈춘 까닭을 증명하지는 못했습니다. 호스팅 51646702291(45개 파일)은 1,427 통과, 65 실패이며 위의 결함 두 가지와 시험의 준비 자료 때문입니다.

### 화면에서 본 것

서버에서 진짜 서버와 화면을 띄우고 정해진 답을 하는 가짜 모델로 1366×768과 1920×1080에서 보았습니다. 화면 오류와 옆으로 넘치는 곳은 없었습니다.

- W1: 돌아본 사람의 세 순서를 그대로 되풀이했습니다. 요청을 Enter로 보낸 뒤의 P와 F, 거절 단추 위의 P, 도우미 멈추기 위의 Esc에서 네 사진의 판정이 모두 비어 있고 화면이 닫히지 않았습니다. 키보드로 거절하면 초점이 요청 칸으로 갑니다.
- W2: 놓친 불량 한 장과 두 장, 전문가 확인, 처리하지 못한 사진의 마감이 각각 문장과 연결로 끝납니다. 연결을 누르면 분류판에서 그 두 장이 선택됩니다. 놓친 불량의 기록은 시험용으로 저장한 것입니다.
- W3: 목록과 결정 기록에 “admin (도우미 승인)”이 보이고, 화면에서 내린 판정에는 없습니다.
- W4: 합격이 기다리는 사진과 아무 의견도 없는 사진의 카드가 사진의 이름과 번호 말고는 같습니다.
- W5: 검사자에게는 의견이 갈렸다는 말만, 관리자에게는 두 의견이 보입니다.
- W6: 사진이 있는 기록과 없는 기록의 카드에 부품 번호, 라인에 답한 판정, 이미 보낸 응답은 바뀌지 않는다는 문장이 보입니다.
- W7: 관리자와 소유자의 설정 화면, 이전 버전에서 낮아진 소유자의 줄과 “개별 역할 해제” 확인 창을 보았습니다.
- W8: 합격 요청, 운영 모델의 삭제, 같은 값, 낮추는 요청, 높이는 카드, 사람을 바꾼 뒤의 패널을 보았습니다.

돌아보다가 하나를 더 고쳤습니다. 값이 그대로인 카드가 “실행 뒤에는 되돌리기 어려울 수 있습니다”라고 하던 것을 없앴습니다(W8).

### 이 회차 전부터 있던 결함 하나(고치지 않음)

검사의 하나뿐인 재검 사진에서 이견을 정리하면, 1초쯤 뒤 확인 화면이 잠깐 닫혔다가 다시 만들어질 때가 있습니다. 그 뒤에는 “방금 한 정리”를 잊어 `Z`가 아무 일도 하지 않습니다. 잘못 기록되는 것은 없고, 되돌리기 단추는 그대로 있습니다.

- **까닭.** 정리하면 사진이 재검 목록에서 불합격 목록으로 옮겨 갑니다. 두 목록은 따로 읽으므로(`useRunRows.ts`), 재검 목록이 먼저 답하면 사진이 어느 목록에도 없는 순간이 있습니다. `ReviewMode`를 다시 만들면 `SettlePanel.tsx`의 `fresh`가 사라집니다.
- **본 것.** 서버에서 여덟 번 되풀이했습니다. 재검 목록이 먼저 답한 네 번에는 모두 다시 만들어졌고, 불합격 목록이 먼저 답한 네 번에는 그대로였습니다. 불합격 목록의 답을 일부러 늦춘 두 번에는 나타나지 않았으므로, 고치는 사람이 순서를 한 번 더 확인해야 합니다. 사진이 여러 장인 검사에서는 보지 않았습니다.
- **이 회차에서 한 것.** 호스팅 51677334135에서 `keys.spec.ts`의 마지막 단언이 이 때문에 실패했습니다. 시험은 도우미의 키를 보는 것이므로 재검 목록의 답을 불합격 목록 뒤에 받게 했고, 단언은 그대로입니다. 화면은 확인 화면을 맡은 사람의 일로 남깁니다.

### 하지 않은 것

- 진짜 언어 모델로 시험하지 않았습니다. 도구 설명을 바꾼 효과(예: 소유자에게 역할을 지정하려 하지 않는 것)는 보지 못했고, 서버의 거절만 확인했습니다.
- 백엔드 전체, `mvg http`, `mvg team`, `mvg browser`는 돌리지 않았습니다. 두 회차가 닿은 파일을 골라 돌렸습니다.
- 소유자에게 지정해 둔 개별 역할을 자동으로 없애지 않았습니다. 관리자가 설정 화면에서 해제합니다.
- 패널을 ✕로 닫을 때의 초점, 돌아본 세 보고서의 다른 지적은 이 회차의 범위 밖입니다.
- 서버에서 띄운 과정은 모두 끝났고, 화면을 보려고 만든 임시 폴더는 지웠습니다.
- 위의 결함(정리한 뒤의 `Z`)을 누가 고칠지만 정하면 됩니다. 그 밖에 결정이 필요한 것은 없습니다.


## 묶음과의 병합 (2026-12-25)

묶음의 머리 `7fe50fea4`를 이 브랜치의 머리 `9efd35dc7`에 병합했습니다. 갈라진 자리는 `81e258836`입니다. 이 브랜치는 285개, 묶음은 683개 파일을 바꾸었고 100개가 겹쳤습니다. 36개는 충돌을 풀었고 64개는 저절로 합쳐졌습니다. 묶음의 판정 규칙은 그대로 두고 이 브랜치의 일을 그 위에 놓았습니다.

### 두 설계가 한 함수에서 만난 곳

| 파일과 자리 | 만난 것 | 이렇게 풀었습니다 | 보여 주는 시험 |
| --- | --- | --- | --- |
| `opinions.py` `with_agreements`, `_answers` | 묶음: 이전 버전이 저장한 두 번째 의견을 정확한 모양으로만 알아봄(`trial`). 이 브랜치: 되돌린 두 번째 의견도 역사로 읽음 | 되돌린 의견을 먼저, 지금 의견을 나중에 내고 둘 다 묶음의 물음을 거칩니다. 모든 부르는 곳이 `trial`을 넘깁니다. | `test_secondcheck_undo_2026_12_24`, `test_earlier_records_2026_12_24` |
| `inspection.py` `attach_earlier`, `settlement_of` | 묶음의 이전 버전 의견과 이 브랜치의 `ownEarlierVerdict`, 화면과 카드가 함께 쓰는 정리 함수 | 둘 다 둡니다. 정리 함수도 `trial`을 넘깁니다. | `test_earlier_records_2026_12_24`, `test_after_live_walk_2026_12_25` |
| `line_inference.py` `confirm_line` | **부품을 직접 확인했다는 표시.** 묶음: 볼 사진이 없는 기록에서만 받음(사진이 있으면 422 `part_check_not_available`). 이 브랜치: 사진이 있는 기록의 첫 합격에서도 근거였음 | 묶음의 규칙을 따릅니다. 그 위에 이 브랜치의 네 가지가 남습니다: 사진이 있으면 서버가 그 계정에 보낸 사진만 근거, 두 번째 사람은 표시로 합격할 수 없음(G3, R209), 프로젝트가 표시를 끌 수 있음, 카드로 승인했다는 기록 | `test_unproven_side_values_2026_12_22`, `test_shown_photo_2026_12_22`, `test_crosscheck_followup_2026_12_19` |
| `shown.py` | 위의 규칙 때문에 근거를 묻는 한 함수가 두 가지를 묻고 있었음 | `require`는 보낸 사진, `require_part`는 표시만 묻습니다. | 위와 같음 |
| `line_inference.py` `confirm_line`의 바깥, `line_stops` | 묶음: 불합격과 되돌리기를 먼저 알리고 저장. 이 브랜치: 카드가 저장하지 않고 물어봄(`pass_releases.trial`) | 알림은 경로에 그대로 두고, 물음은 그 안에서 되돌립니다. | `test_batch_join_2026_12_25`, `test_crosscheck_assistant_door_2026_12_25`(공개본에서 뺀 파일) |
| `pass_stops.py` `Stops`, `line_passes_return` | 묶음: 저장 중인 알림이 있으면 합격을 멈춤, 멈춤의 조건이 늘어남. 이 브랜치: 승인하면 무엇이 합격이 되는지 물음 | 저장하는 동안만 있는 알림은 "앞으로 합격이 되는가"를 물을 때 세지 않습니다(`lasting`). 그러지 않으면 되돌리기가 스스로 알린 멈춤 때문에 카드가 아무것도 합격이 되지 않는다고 말합니다. 라인 합격이 돌아오는지는 한 기록의 조건을 빼고 묻습니다. 알 수 없으면 "합격이 된다"고 답해 사람이 화면에서 합니다. | `test_batch_join_2026_12_25` |
| `decision_records.py` | 묶음의 `_sample_shown`, `_held_now`와 이 브랜치의 첫 의견 가림 | 둘 다 둡니다. 묶음의 새 칸 `changedAfterFirstReply`도 첫 의견을 드러내므로 가리는 목록에 넣었습니다. | `test_one_verdict_at_every_exit`, `test_first_opinion_reader_2026_12_23` |
| `designation.py` `designate`, `model_binding.py` | 묶음: 모델 파일의 신원을 지정에 묶고, 비어 있는 평가를 그때 마저 저장. 이 브랜치: 카드가 본 근거를 잠근 뒤 다시 읽어 비교 | 평가를 마저 저장하는 일을 처음 읽기 앞으로 옮겼습니다. 그러지 않으면 자기 자신이 저장한 것을 "바뀐 근거"로 보고 412로 거절합니다. | `test_model_binding_2026_12_22`, `test_first_card_after_training_2026_12_24` |
| `getitune_detection.py` `saved_evaluation` | 묶음: 신원을 확인하고 저장(`finish`). 이 브랜치: 읽는 동안 저장하지 않음(`keep`) | `keep`을 없애고 `read_form`이 답합니다. 읽는 동안에는 저장하지 않습니다. | `test_assistant_reads_change_nothing_2026_12_22`, `test_model_binding_2026_12_22` |
| `photo_pages.py`, `legacy_inputs.py` | 묶음: 목록의 갱신을 프로젝트 잠금 없이 함. 이 브랜치: 도우미의 읽기는 아무것도 만들지 않음 | 읽는 동안에는 끝나지 않은 목록을 임시 사본에서만 마저 만듭니다. 판정과 쓰기는 묶음의 길을 갑니다. | `test_photo_catalogue_creation`, `test_review_claude_astra_round2_2026_12_22` |
| `line_keys.py` | 묶음의 오류 기록 칸과 이 브랜치의 읽기 전용 열기 | 칸이 없는 옛 저장소는 읽을 때 임시 사본에서 칸을 만듭니다. | `test_assistant_reads_change_nothing_2026_12_22` |
| `line_response.py`, `line_timing.py` | 묶음의 새 읽기 경로가 기록 파일을 쓰기로 엶(첫 읽기에서 "멈춘 적이 있음"을 적음). 이 브랜치: 도우미의 읽기는 아무것도 바꾸지 않음 | 도우미가 읽을 때에는 파일을 쓰기로 열지 않고, 적었을 내용을 답에만 넣습니다(`quiet`). 서버가 연 파일은 읽기 전용으로 엽니다. 아무도 열지 않은 파일은 임시 폴더의 사본으로 읽습니다. 보통의 연결은 마지막으로 닫을 때 남은 로그(`-wal`)를 파일에 합치기 때문입니다. 화면과 서버의 기록은 묶음 그대로입니다. | `test_assistant_reads_change_nothing_2026_12_22`, `test_line_timing`의 `test_a_quiet_read_…` 다섯 경우 |
| `inspection_counts.py` | 묶음의 `handled` 집계와 이 브랜치의 모양 확인 | 모양은 여덟 부분으로, 완료는 아홉 부분으로 봅니다. | `test_inspection_runs`, `test_assistant_reads_change_nothing_2026_12_22` |
| `field_evidence.py` | 묶음: 보인 개수를 저장하지 않고 말함. 이 브랜치: 미리보기에서 저장을 막음 | 묶음의 것을 씁니다. 개수를 저장하지 않으므로 그 자리의 막음은 뺐고, 미리보기 때 `ensure_current`를 부르지 않는 조건 하나만 남습니다. | `test_field_evidence`, `test_assistant_reads_change_nothing_2026_12_22` |
| `inspection_contract.py`, `web/src/domain/inspection.ts`, `ReviewMode.tsx` | 묶음의 `partCheck`, `handled`와 이 브랜치의 `viaAssistant` | 모두 둡니다. "처리 완료"가 이름보다 먼저입니다. | `web/src/domain/inspection.test.ts`, `web/e2e/second-check.spec.ts` |
| `AnomalyReview.tsx` | 묶음: 되돌리기 앞에 확인 창을 두고, 되돌린 값을 화면에서 계산. 이 브랜치: 서버가 말한 기본값을 단추에 적음(AD-13) | 확인 창, 그 단추, 되돌리는 단추가 한 값을 씁니다. 서버가 말한 값이 먼저이고, 없으면 묶음의 계산입니다. | `result-fixes.spec.ts`, `web/src/domain/anomalyLooser.test.ts` |
| `review_claims.py` `EARLIER_ANSWERS`와 두 번째 의견의 `firstOpinionHidden` | 묶음: 이전 버전의 답을 열쇠의 목록이 정확히 같을 때만 알아봄. 이 브랜치: 두 번째 의견마다 `firstOpinionHidden`을 저장함 | 두 형식을 그대로 둡니다. 새 열쇠가 있는 답은 이전 형식이 아니며, 이 열쇠만 있고 자기 판정이 없는 답은 전처럼 동의로 세지 않습니다. | `test_earlier_forms_2026_12_24`, `test_crosscheck_join_3c_2026_12_24` |
| `carried.py`, `review_queue.py`, `routes.py`, `acceleration.py`, `tool_help.py`, `client.ts`, `api/inspection.ts`, `ProjectSettings.tsx`, `messages*.ts`, `manualPhrases.test.ts`, 설명서 두 장 | 같은 자리에 나란히 더한 줄 | 양쪽을 모두 둡니다. 설명서는 두 쪽의 문장을 모두 지닙니다. | 아래의 실행 전체 |

생성 파일 둘(`web/src/api/generated.ts`, `apiTypes.ts`)과 `assistant-coverage.md`는 개발 서버에서 생성기로 다시 만들었습니다.

### 저절로 합쳐진 64개

양쪽이 같은 함수를 바꾼 것은 `access.py`(`enforce`, `assign_role`), `approval_revision.py`(`scope`), `pass_stops.py`, `report_tables.py`(`make_inspection`), `review_claims.py`(`agreed_by`), `runtime.py`, `fake/index.ts`, `http/index.ts`, `projectAccess.ts`, `LineReview.tsx`, `useDecisions.ts`입니다. 이들은 합친 내용을 읽어 확인했습니다.

| 파일 | 덮는 시험 |
| --- | --- |
| `access.py`, `approval_revision.py` | `test_project_roles`, `test_access_review`, `test_assistant_approval_door_2026_12_24` |
| `history_entries.py`, `record_recovery.py` | `test_history_entries_2026_12_24`, `test_record_recovery_2026_12_23` |
| `label_exchange.py` | `test_api_v2_label_exchange`, `test_copy_folders_follow_2026_12_23` |
| `operation_trends.py`, `report_tables.py`, `response_models.py` | `test_v2_operation_trends`, `trends.spec.ts`, `test_one_verdict_at_every_exit` |
| `pass_stops.py`, `review_claims.py` | `test_batch_join_2026_12_25`, `test_review_claims`, `test_verdict_enumeration` |
| `assistant/operation_preview.py`, `assistant/runtime.py` | `test_assistant_decision_preview`, `test_assistant_write_values`, `mvg assistant` |
| `test_*.py` 27개 | 자기 자신(모두 돌렸습니다) |
| `docs/manual/quality.md`, `api-v2.md`, `review-security-third-2026-12-22.md` | `web/src/manualPhrases.test.ts`(설명서), 나머지는 읽어 확인 |
| `web/e2e*`의 일곱 명세 | 자기 자신(`mvg browser`, `mvg http`) |
| `api/fake/index.ts`, `api/fake/inspection.ts` | `web/e2e/second-check.spec.ts`, `web/e2e/adopt.spec.ts` |
| `api/http/index.ts`, `serverTypes.ts`, `types.ts`, `projectAccess.ts` | `mvg web`의 타입과 단위 시험, `web/e2e/project-access.spec.ts` |
| `domain/reviewOpinion.ts`, `messages.access.ts`, `messages.inspect.ts`, `messages.routing.ts` | `mvg web`의 단위 시험 |
| `ProjectRoute.tsx`, `DecisionsPanel.tsx`, `LineReview.tsx`, `useDecisions.ts` | `project-access.spec.ts`, `review-state.spec.ts`, `line-review.spec.ts`, `second-check.spec.ts`, `keys.spec.ts` |
| `apply.css`, `assistant.css` | 화면을 두 크기로 봄 |

### 기대가 바뀐 시험

| 시험 | 전 | 지금 | 따르는 결정 |
| --- | --- | --- | --- |
| 묶음의 `test_crosscheck_followup_2026_12_19.py::test_a_record_whose_kept_photo_cannot_be_read_…` | 두 번째 사람도 부품 확인 표시와 내용으로 합격시킴 | 두 번째 사람의 합격은 422(`photo_not_shown`)이고 기록은 재검 | G3(2026-12-22), R209. 재검 쪽으로 바뀜 |
| 묶음의 `test_crosscheck_paths.py`, 사진이 없는 기록의 두 사람 확인 | 위와 같음 | 위와 같음 | G3, R209. 재검 쪽으로 바뀜 |
| 이 브랜치의 W7을 만난 `web/e2e-team/team-start.spec.ts` “개별 역할이 있는 프로젝트 소유자의 권한을 표시하고…” | 소유자로 만든 뒤 지정 경로로 검사자 역할을 줌(200) | 그 경로가 409 `owner_role`로 거절하고 역할이 그대로인지 봄. 개별 역할이 있는 소유자는 이전 버전이 저장한 모양 그대로 자료에 써서 만듦(`owner_role_fixture.py`). 나머지 단언은 같음 | W7. 더 엄격한 쪽 |
| `test_crosscheck_join_recheck_4_2026_12_24.py`의 `views`(이력 시험 네 파일과 재확인 시험이 함께 씀) | 합격이 **오늘**의 합계에 있음 | 합격이 프로젝트의 첫 기록부터 24시간의 합계에 있음 | 시험의 잘못. 호스팅 51686000514의 `[settled-2-0]`은 자정(UTC)을 지나며 돌았고, 제품은 어제의 합격을 오늘로 세지 않았습니다. 판정을 읽는 단언은 같음 |
| `test_service_s1_03.py::test_a_live_older_app_sharing_the_reservation_db_is_respected_without_migration` | (기대는 그대로) 예약 저장소를 열어도 표가 늘지 않음 | 같은 단언이 다시 지나갑니다. | 이 브랜치의 결함(`eb9544305`). 읽기가 저장하지 않게 하려고 `gpu_settings` 표를 저장소를 열 때 만들었습니다. 이제 처음 저장하는 거래가 만들고, 표가 없으면 저장된 설정이 없는 것으로 읽습니다. |
| `test_gpu_pool.py`, `test_team_assistant.py` | 표가 언제나 있다고 보고 직접 읽고 씀 | `gpu_pool.settings`와 `save_settings`로 물음. 두 관리자가 함께 처음 저장하면 한 사람은 409인 시험을 더함 | 위와 같음 |
| `test_access_review.py::test_an_owner_with_an_individual_role_keeps_it_after_transfer` | 소유자에게 역할 셋을 차례로 지정하고(200), 이전 뒤에도 그 역할이 남는지 봄 | 세 시험으로 나눔. (1) 소유자 자신, 다른 담당자, 서버 관리자의 지정이 모두 409와 소유권 이전을 말하는 문장이고 아무것도 바뀌지 않음. (2) 이전 버전이 남긴 역할은 그대로 보이고 관리자가 해제하면 담당자로 돌아옴. `roleAfterTransfer`는 해제 전에는 그 역할, 뒤에는 기본 역할. (3) 이전하면 이전 소유자는 남아 있던 역할이나 기본 역할을 받고, 새 소유자의 개별 역할은 없어짐 | W7(R194). 더 엄격한 쪽 |
| `test_access_review.py::test_same_role_with_a_different_transfer_outcome_needs_a_fresh_review` | 소유자에게 담당자 역할을 지정하면 앞서 읽은 명단으로는 이전할 수 없음(412) | 관리자가 남아 있던 담당자 역할을 해제하는 변경으로 같은 412를 봄. 새로 읽은 명단으로는 이전됨. 검토 값의 `roleAfterTransfer`는 계속 쓰임(예제 프로젝트는 지금도 소유자에게 담당자 역할을 저장함) | W7. 같은 것을 지킴 |
| 묶음의 `test_crosscheck_join_2026_12_23.py::test_line_waiting_pass_after_undo` | 두 번째 사람이 부품 확인 표시를 붙여 합격시킴 | 시험이 기록의 사진을 남기고, 두 번째 사람이 그 사진을 받아 본 뒤 표시 없이 합격시킴. 판정을 보는 단언은 같음 | G3, R209 |
| 묶음의 `test_line_answers_2026_12_22.py`(`vote`), `test_history_entries_line_2026_12_24.py`(`act_on`), `test_crosscheck_join_recheck_6_2026_12_24.py`(`answer`) | 사진을 받지 않고 합격을 보냄 | 합격을 보내기 전에 그 사람의 계정으로 사진을 받음. 사진이 있는 기록에는 표시를 붙이지 않음(묶음의 `part_check_not_available`). 단언은 같음 | 묶음의 부품 확인 규칙과 보낸 사진의 규칙. 준비만 바뀜 |
| 이 브랜치의 라인 기록 두 가지(`assistant_every_tool.py`, `test_assistant_cards_match_writes_2026_12_22.py`) | 모델의 판정이 없는 기록 | 모델의 판정을 넣음. 묶음의 `confirmation_basis`는 모델의 판정이 없는 기록을 사진으로 확인할 기록으로 보지 않음. 단언은 같음 | 묶음의 규칙. 준비만 바뀜 |
| `test_after_live_walk_2026_12_25.py::test_a_card_that_names_the_value_in_force_changes_nothing` | 값이 그대로인 카드를 승인하면 조기 허용이 남음 | 카드가 없음. `test_a_card_leaves_the_settings_as_the_page_does`의 일곱 경우가 승인한 뒤의 저장된 상태를 화면이 저장한 뒤의 상태와 비교하고, `test_a_save_of_the_target_in_force_ends_the_early_release`가 경로의 규칙을 봄 | 심사의 요구 1(W8). 더 엄격한 쪽 |
| `test_assistant_reads_change_nothing_2026_12_22.py`의 대조(`assistant_every_tool.py`의 `READ_MARKS`) | 모든 파일의 모든 바이트 | 이름이 `-shm`으로 끝나는 파일의 100~119번째 바이트만 뺌. 나머지 바이트, `-wal`, 자료 파일은 전과 같이 모두 대조함. `test_only_the_read_marks_of_an_index_are_left_out`이 다른 바이트의 변경은 계속 잡히는 것을 봄 | 이 자리는 SQLite가 읽는 이의 위치를 적는 색인의 칸이며 저장된 내용이 아니고, 다음에 열 때 색인을 새로 만듦(조정자의 결정, 2026-12-25) |
| 같은 시험의 준비 자료 | 저장된 기준값이 없음 | 기본값과 같은 수를 기준값으로 저장해 둠 | W8. 값이 같으면 카드가 없으므로, 기본값으로 되돌리는 호출이 저장된 값을 바꾸어야 함. 호출과 단언은 같음 |
| 묶음의 `test_line_dispute_2026_12_24.py::test_a_record_that_only_waits_…`, `::test_the_first_start_reads_the_order_…`(두 번째 사람을 기다린 두 경우) | 첫 합격을 기다리는 라인 기록에서 두 번째 검사자의 되돌리기가 이의로 남음 | 되돌리기를 첫 의견을 볼 수 있는 담당자가 함. 단언은 그대로임. 듣지 못한 검사자의 되돌리기가 미확정 기록과 같은 409이고 아무것도 저장하지 않으며, 같은 사람의 불합격은 이의로 남는 것을 `test_first_opinion_unseen_2026_12_22.py::test_a_line_record_answers_an_undo_as_undecided_…`이 봄 | 가린 첫 의견의 규칙(`d55c62e1b`, 조정자의 확인 2026-12-25). 듣지 못한 사람의 되돌리기를 받으면 누군가 이미 정했다는 것을 알려 주게 됨 |
| 이 브랜치의 `test_assistant_approval_door_2026_12_24.py::test_naming_the_normal_label_has_no_card_and_brings_no_held_pass_back`(이전 이름 `test_a_setting_that_brings_held_line_passes_back_has_no_card`) | 화면에서 양품 이름표를 지정하면 전에 멈춘 라인 합격이 합격으로 돌아옴 | 돌아오지 않고 재검과 `normal_label_changed`로 남음. 카드가 없는 것은 그대로임 | 묶음의 `line_basis`(판정할 때의 번호와 지금의 번호를 비교함). 재검 쪽으로 바뀜 |
| `test_crosscheck_guard_2026_12_22.py::test_line_statement[True]`와 `test_review_security_third_rc_guard_1_2026_12_22.py`의 `[photo]`(이 브랜치가 가져온 `rc-guard-1`의 시험) | 예상 실패(X10): 부품 확인 표시의 답으로 다른 사람의 합격을 알 수 있음 | 사진이 남은 기록에서는 더 알 수 없으므로 보통의 시험. 사진이 없는 기록은 예상 실패로 남음 | G3, R209, 묶음의 부품 확인 규칙. 더 엄격한 쪽 |
| `test_region_hidden.py`, `test_watch_replaced_photos.py`, `test_crosscheck_line_round_2026_12_23.py`, `test_unproven_side_values_2026_12_22.py`(묶음) | 사진을 받은 지 0.4초가 되기 전에, 또는 받지 않고 합격을 보냄 | 합격을 보내기 전에 사진을 열어 봄(`photo_shown.py`). 단언은 같음 | G3. 준비만 바뀜 |
| 이 브랜치의 `test_crosscheck_astra_round2_2026_12_22.py`, `test_crosscheck_astra_round3_2026_12_22.py`의 운영 모델 왕복, `test_review_claude_guard_2026_12_22.py::test_line_pass_over_a_first_reject_still_waits`, `test_batch_join_2026_12_25.py` | 파일이 없는 모델을 지정함. 라인이 합격으로 답하는 것을 전제함 | 지정할 모델에 파일을 둠. 라인 합격 경로의 시험이라는 표식(`line_passes`)과 묶음의 준비 자료(`reviewers`)를 씀. 단언은 같음 | 묶음의 규칙(지정은 모델 파일을 기록함, 라인 합격은 아직 내보내지 않음). 준비만 바뀜 |
| 묶음의 `test_earlier_forms_2026_12_24.py`와 `test_crosscheck_join_3c_2026_12_24.py`의 `SINCE`(뒤의 버전이 두 번째 답에 더한 열쇠) | 넷 | `firstOpinionHidden`을 더해 다섯. 이전 형식(`EARLIER_ANSWERS`)과 그것을 읽는 규칙은 그대로이고, 이 열쇠를 가진 답은 이전 형식이 아님 | G1의 표시. 시험이 이전 버전의 답을 만들 때 이 열쇠도 뺌 |
| 이 브랜치의 도우미 `take`(`test_crosscheck_join_recheck_2_2026_12_23.py`) | 두 번째 사람의 목록에는 언제나 보통의 재검 | 첫 합격이면 보통의 재검, 첫 불합격이면 두 사람 확인의 줄. 두 경우를 모두 단언함 | 불합격은 누구에게나 바로 보임(2026-12-23). 시험의 잘못 |
| 묶음의 `test_crosscheck_verdict_round6_2026_12_22.py::test_revival_over_rejection[line-True]` | 두 번째 사람이 사진이 남은 기록에 부품 확인 표시를 붙임 | 사진을 열고 표시 없이 합격시킴. 단언은 같음 | 묶음의 부품 확인 규칙. 준비만 바뀜 |
| 묶음의 `test_crosscheck_astra_fix_2026_12_20.py::test_reset_shows_the_value_actually_saved[missRateTarget-…]` | 저장된 값이 기본값과 같은 목표 미검률을 초기화하는 카드가 있음 | 카드가 없고 “현재 설정과 같습니다.”로 끝나며 값은 그대로임. 재검 비율의 경우는 전과 같이 카드의 값과 저장된 값을 비교함 | W8, 심사의 요구 1. 더 엄격한 쪽 |
| 이 브랜치의 `test_shown_photo_2026_12_22.py::test_r32_no_statement_…[photo-kept]`(세 경우) | 예상 실패(R32): 한 번 판정한 사람이 다른 사람의 합격 뒤에 부품 확인 표시로 합격시킬 수 있음 | 사진이 남은 기록에서는 422로 거절되고 이력이 늘지 않으므로 보통의 시험. 표시를 보는 단언을 다음 판정보다 앞에 둠(전에는 다음 판정이 더한 이력 때문에 언제나 실패했음). 사진이 없는 기록의 세 경우는 예상 실패로 남음 | 묶음의 `part_check_not_available`. 더 엄격한 쪽 |
| `web/src/assistant/RunTimeline.test.ts`, `projectChanges.test.ts`, `timeline.test.ts` | 값이 그대로인 카드의 문장. 현장 확인만 바꾸는 카드는 없음 | 값이 그대로면 카드 대신 “현재 설정과 같습니다.” 현장 확인만 바꾸는 카드가 있음. 조기 허용이 해제되는 변경은 카드가 그렇게 말함 | 위와 같음 |
| `web/e2e/assistant-keys.spec.ts` “두 사람 확인의 이름표” | 누르는 키의 끝이 `0`이라 그림이 제자리로 돌아옴 | 끝이 `+` | 심사의 지적 6. 더 엄격한 쪽 |
| `web/e2e/review-claude-guard.spec.ts`(이 브랜치가 가져온 `rc-guard-1`의 명세) | 서버 폴더를 고르면 첫 폴더가 이미 선택됨 | 폴더를 직접 고름 | 묶음의 시작 화면(S184). 그 브랜치의 병합 안내에 이 줄이 이미 적혀 있음 |

### W1~W8의 물음이 필요한 일곱째 자리가 있는가

- **W1(패널 안의 키).** 묶음에는 창이나 문서에서 키를 듣는 새 자리가 없습니다. 찾은 21곳이 모두 표에 있습니다. `ZoomStage.tsx`의 `onSliderKey`는 키를 다시 만들지만 자기 그림에만 보내므로 물음이 필요 없습니다. `movedUnder.ts`는 패널을 이미 뺍니다.
- **지켜야 할 줄은 여섯이 아니라 아홉입니다.** `AccountSecurity.tsx`와 `HelpButton.tsx`가 먼저 듣는 것, `ZoomStage.tsx`가 만드는 `KeyboardEvent`가 더 있습니다. 병합한 머리에 모두 남아 있고 `activity.test.ts`가 셋을 이름으로 봅니다.
- **W3(도우미 표시).** 판정을 기록하는 곳은 묶음에서도 둘(`change_decision`, `confirm_line`)입니다. 위치에 대한 답(`review_region`)이 셋째였고 이제 표시를 남깁니다. `close_handled`는 판정이 아니며 도구가 없습니다. `line_answer_not_delivered`는 설비의 경로이고, `carried.enter_differences`는 서버가 시작할 때의 일입니다.
- 묶음의 새 읽기 경로 가운데 첫 사람의 의견을 말하는 것은 없습니다.
- (2026-12-29에 바로잡음) 이 자리에는 라인 기록을 되돌린 뒤의 답이 `stop_unconfirmed`인데 목록은 곧 합격으로 보일 수 있다고 적었습니다. 확인자가 그렇게 되는 경로를 찾지 못했으므로 그 문장을 거둡니다. 합격이 되는지 확인할 수 없는 되돌리기는 이제 화면으로 보냅니다(`passes_unconfirmed`, R307).

### 첫 의견을 듣지 못한 사람의 되돌리기

- **화면.** 라인 기록 화면은 방금 스스로 저장한 뒤에만 되돌리기를 보입니다(`LineReview.tsx`의 `canUndo`). 한 장씩 확인은 받은 줄에 판정이 있을 때만 되돌리며(`useDecisions.ts`의 `undo`), 이 검사자가 받는 줄에는 판정이 없습니다. 409로만 끝나는 되돌리기 단추는 찾지 못했습니다(읽어서 확인).
- **기다리는 합격.** 되돌리기를 이의로 받는 곳이 없습니다. 라인 경로(409 `revision_conflict`)와 사진 경로(409 `no_decision`)는 미확정일 때의 답이고, `/review/actions`는 404, 도우미는 카드를 만들지 않습니다.
- **기다리는 불합격은 다릅니다.** 불합격은 누구에게나 바로 보이므로 가리지 않습니다. 그래서 사진 경로의 되돌리기(`DELETE …/decision`)와 `confirm_line`은 다른 사람의 불합격에 대한 되돌리기를 이의로 남기고, 라인 기록의 카드는 승인 전에 그렇게 말합니다. 시험은 `test_taking_back_a_reject_of_somebody_else_is_the_second_opinion_…`입니다.

### 심사의 여섯 지적을 고친 것

1. **W8, 저장된 값과 같은 값.** 카드를 만들기 전에 저장된 설정과 같은 값을 뺍니다(`routes.changed_settings`). 남는 값이 없으면 카드 없이 “현재 설정과 같습니다.”로 끝납니다. `reviewed is None`은 없앴으므로 화면과 카드에 규칙이 하나입니다. 비교는 보이는 값이 아니라 저장된 값과 합니다.
   화면은 **바뀐 것만** 보냅니다. 현장 확인의 설정만 바꾸면 `PUT /review/field-settings`만, 이름만 바꾸면 이름만 보내며 둘 다 조기 허용을 건드리지 않습니다. 목표 미검률, 재검 비율, 판정 기준, 양품 이름표, 시작 방식을 바꾸면 화면도 조기 허용을 해제하고, 카드도 해제하며 “담당자의 조기 허용을 해제합니다.”라고 말합니다.

   | 요청 | 카드 | 승인한 뒤의 조기 허용 | 화면이 저장한 뒤 |
   | --- | --- | --- | --- |
   | 지금과 같은 목표만 | 없음 | 남음 | 보낼 것이 없음 |
   | 같은 목표와 더 엄격한 현장 확인 | 현장 확인만 | 남음 | 남음 |
   | 같은 목표와 새 이름 | 이름만 | 남음 | 남음 |
   | 이전 버전이 저장한 20퍼센트에서 5퍼센트로 | “20% → 5%” | 해제 | 해제 |

2. **W6.** 카드와 화면의 목록이 “답을 알 수 없음”을 먼저 묻습니다. 답을 모르는 손상된 기록을 합격으로 답했다고 말하지 않습니다.
3. **W7.** 새 계정을 만들며 역할을 줄 때(`reserve_roles`)에도 소유자이면 409 `owner_role`입니다.
4. **W7.** 남아 있는 소유자의 개별 역할은 서버 관리자만 없앱니다. 담당자에게는 카드가 없고 경로는 403입니다. 남은 역할이 없으면 전처럼 200입니다.
5. **W3.** 카드로 한 위치 확인에 표시가 남습니다. 원장(`GET /decisions`의 `regionDecisions[].viaAssistant`), 저장된 이력, 보고서의 위치 표에서 읽을 수 있습니다. 사진 목록의 위치에는 표시가 나오지 않으며, 그 화면은 만들지 않았습니다.
6. 없애도 실패하는 시험이 없던 네 규칙에 시험을 하나씩 두었습니다: 되살린 기록의 표시, 첫 의견과 함께 가리는 표시, 손상된 검사 파일을 지울 때의 합격, 키 목록의 끝.

`/review`가 의견이 다른 라인 기록의 두 의견을 검사자에게도 보내는 것(R248)은 지시대로 바꾸지 않았습니다.

### 자정에 실패한 `[settled-2-0]`

원인은 시험입니다. 시험이 도는 동안 자정(UTC)이 지나면 “오늘”의 합계가 1에서 0이 됩니다. 이 경우를 20번 되풀이했고 아홉 값 모두에서 네 비교가 한 번도 다르지 않았습니다. 시각을 자정 앞으로 옮긴 실행에서는 아홉 값 모두에서 화면 비교 하나만 달랐고, 다른 값은 “오늘”의 합계(1이 아니라 0)뿐이었습니다. 읽을 수 있는지, 첫 의견, 개수의 세 비교는 같았습니다.

### 화면에서 본 것 (병합한 머리)

개발 서버에서 진짜 서버와 대역 모델로 W1부터 W8까지 1366×768과 1920×1080으로 다시 보았습니다. 화면 오류는 없었고 창보다 넓은 화면도 없었습니다.

- W1: 패널의 단추에서 누른 `P`, `F`, `Esc`가 한 장씩 확인에 닿지 않았고, 사진과 판정이 그대로였습니다. 키보드로 거절하면 초점이 요청란으로 갑니다.
- W2: 놓친 불량, 전문가 확인, 처리하지 못한 사진의 마감은 카드 대신 화면으로 가는 문장이고, 링크를 누르면 그 사진 두 장이 선택됩니다.
- W3: 결과 목록에서 카드로 한 불합격에만 “admin (도우미 승인)”이 붙습니다.
- W4: 두 카드의 글은 사진의 이름과 번호만 다릅니다.
- W5, W6: 두 의견은 담당자의 카드에만 나오고, 라인 카드에 부품 번호와 라인에 답한 판정이 나옵니다.
- W7: 소유자에게 역할을 지정하는 요청은 거절되고, 남아 있던 역할은 관리자 화면에서 해제할 수 있습니다. 담당자의 화면은 보지 않았습니다(시험이 봅니다).
- W8: 같은 값은 카드 없이 “현재 설정과 같습니다. 바꿀 값이 없어 저장하지 않았습니다.”, 같은 값과 새 이름은 이름만 있는 카드, 비율을 높이는 카드는 “담당자의 조기 허용을 해제합니다.”를 말합니다. 이 문장은 지금 조기 허용이 없어도 나옵니다.

### 앞으로 올 브랜치가 만날 곳

- `line_inference.py`의 `confirm_line`, `_told_a_person`과 import: 부품 확인과 보낸 사진의 두 물음이 여기에서 만났습니다. `rc-guard-1`의 R209 함수가 들어오면 `shown.require_part`가 물러납니다.
- `ReviewMode.tsx`: `partCheck`와 `handled`의 줄, `shown(…, ask)`, `checkGuard`, `SettlePanel`에 넘기는 `asks`.
- `field_evidence.py`: 단위를 세는 부분(약 1345줄). 묶음의 것을 그대로 썼습니다. 이 브랜치가 더한 것은 `apply`에서 `field_reviews.ensure_current`를 미리보기 때 부르지 않는 조건 하나입니다.
- `pass_stops.py`의 `line_passes_return`과 `lasting`: 멈춤의 조건을 더하는 브랜치는 저장하는 동안만 있는 조건인지 정해야 합니다.

### 실행 결과 (병합한 머리)

호스팅(이 브랜치의 전용 실행):

| 실행 | 커밋 | 내용 | 결과 |
| --- | --- | --- | --- |
| 51705405663 | `a4cd2775e` | web | 통과 |
| 51716672476 | `d5998c27d` | assistant | 47 통과, 0 실패 |
| 51708099658 | `2bc683d85` | browser | 686 통과, 1 실패, 53 건너뜀. 실패는 알려진 `training-state.spec.ts:182`(S347) |
| 51710766202 | `85c133726` | http, 명세 24개 | 125 통과, 0 실패 |
| 51714963991 | `12c1602ca` | team, 폴더 전체 | 103 통과, 0 실패, 3 건너뜀 |
| 51742809377 | `6084735e1` | 고친 백엔드 시험 파일 12개 | 533 통과, 0 실패, 38 예상 실패, 11 건너뜀 |
| 51744896538 | `eaea58195` | **백엔드 전체 한 번**(여덟 부분, 프로세스 24개를 끝까지 읽음) | 14,456 통과, 1 실패, 0 오류, 112 예상 실패, 141 건너뜀. 실패는 알려진 `test_acceptance_service_sandbox.py`의 서비스 격리 경우. 공개하지 않는 시험 파일은 이 실행에 없고 서버에서 돌았음 |

개발 서버:

- 백엔드 시험 파일 229개(두 회차의 파일, 병합이 만난 파일, 공개하지 않는 파일)를 여덟으로 나누어 한 번(`d5998c27d`): 7,325 통과, 73 실패, 5 준비 오류, 28 건너뜀, 115 예상 실패. 공개하지 않는 도우미 문의 파일은 모두 통과했습니다.
- 실패와 오류 78건은 모두 시험의 준비나 기대가 두 쪽의 규칙이 만난 곳에 맞지 않은 것이었고, 제품 코드는 바꾸지 않았습니다. 고친 내용은 위 표의 줄입니다. 고친 파일은 호스팅 51731585088(322 통과, 2 실패), 51742809377, 서버에서 다시 돌렸습니다. 두 실패는 병합 때 더한 `test_batch_join_2026_12_25.py`가 합격을 하나로 센 것이고, 고친 뒤에 모두 통과했습니다(229개 전체를 서버에서 다시 돌리지는 않았습니다).
- 공개하지 않는 `test_review_security_third_rc_guard_1_2026_12_22.py`와 `test_shown_photo_2026_12_22.py`의 고친 경우: 4 통과, 4 예상 실패.
- 실제 서버의 `team-start.spec.ts` 8 통과. 화면의 W1~W8은 두 크기에서 통과(위).
- `test_assistant_second_check_2026_12_22.py`의 `[pass]` 한 경우가 한 번 실패했습니다. 두 번 읽는 사이에 다른 사람의 작업으로 공용 GPU의 상태(`server_gpus`)가 바뀌었기 때문이며, 앞선 실행과 229개 실행에서는 통과했습니다.
- 생성 파일 둘은 서버에서 생성기로 다시 만들었고 검사가 모두 통과했습니다.

### 하지 않은 것

- Mac에서는 시험을 하나도 돌리지 않았습니다.
- 호스팅의 web, http, team, browser 실행은 마지막 커밋보다 앞의 커밋에서 돌았습니다. browser의 커밋 뒤에 바뀐 제품 파일은 `backend/line_timing.py` 하나이고, http, team, assistant는 그 변경 뒤에 돌았습니다. 그 뒤의 커밋은 백엔드 시험과 이 문서뿐이며, 백엔드 전체를 돌린 `eaea58195` 뒤의 커밋은 이 문서뿐입니다.
- 사진이 없는 라인 기록에서 한 번 판정한 사람이 다른 사람의 합격 뒤에 부품 확인 표시를 쓰는 것(R32)과, 그 표시의 답이 다른 사람의 합격을 드러내는 것(X10)은 예상 실패로 남아 있습니다.
- `/review`가 두 의견을 검사자에게 보내는 것(R248)은 바꾸지 않았습니다.
- `rc-guard-1`의 R209 함수로 바꾸는 것은 두 번째 병합의 일입니다.
- 담당자의 권한 화면(W7)은 눈으로 보지 않았습니다.
