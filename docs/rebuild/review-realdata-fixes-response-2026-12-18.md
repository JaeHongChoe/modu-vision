# 독립 검토(R1~R12)에 대한 조치 (2026-12-18)

[독립 검토](review-realdata-fixes-2026-12-18.md)가 올린 발견 R1~R12를 모두 고쳤고, 재현 시험 12개(xfail strict)는 보통의 통과 시험이 되었다. 이 문서는 발견마다 무엇을 어떻게 바꿨는지, 검토자의 제안과 다르게 한 것, 내가 직접 잰 값, 실행 결과를 적는다. 판단 기준은 검토와 같다. **불량 부품은 절대 합격하면 안 되고, 사람이 더 보는 것은 허용한다.**

## 결정 (조정자가 정한 것)

- 검출·분할의 저장 평가 예외도 분류처럼 **전부 없앤다.** 어떤 유형에도 담당자가 근거 없이 자동 합격을 허용하는 선택은 없다. 이전 판이 저장해 둔 예외, 허용 기록, 시작 조건은 서버를 올릴 때 꺼지고 그 수가 운영 현황에 나온다(R2).
- 합격 불변식은 합격이 되는 순간마다 모든 유형(문자 읽기 포함)에서 한 함수가 판단한다. 근거가 바뀌는 모든 때(새 평가, 기준 변경, 모델 변경, 업그레이드, 복원)에 더는 맞지 않는 예외와 관문을 거둔다(R1).
- 저장한 현장 확인과 다시 센 값은 언제나 같아야 한다(R9). 묶음 상한은 기록할 때와 읽을 때 모두 적용하고, 상한이 없던 때 저장한 근거는 올릴 때 다시 센다. 근거가 사라진 관문은 닫고 사진은 사람 확인으로 보내며 그 수를 관리자에게 보인다.
- 목표 미검률은 담당자가 얼마든지 더 엄격하게 할 수 있지만 **기본값(5%)보다 느슨하게는 누구도 정할 수 없다**(R4). 더 느슨하게 저장돼 있던 값은 올릴 때 5%로 되돌리고, 그 값 덕분에만 열려 있던 관문은 닫으며, 관리자에게 알린다.
- 후보 탐색도 같은 사전 학습 확인을 묻고, 서버는 화면이 보내는 값을 받는다(R5).
- 이상 영역 학습의 남은 시간은 내 측정에서 두 배 안으로 맞출 수 없으면 숫자를 내지 않는다(R10).

## 발견별 조치

| # | 조치 | 시험 |
|---|---|---|
| R1 | `pass_invariant.decide`가 `fieldAssignment` 유무와 무관하게 과제 유형으로 판단하고, 문자 읽기를 포함한 모든 유형에서 판정을 내는 순간 호출된다. 저장된 예외는 `designation.pass_criterion`이 무시하고(`held`), `designation.reconcile_pass_policy`가 서버를 올릴 때(`migrate_all`)뿐 아니라 프로젝트를 열 때·복원한 뒤·새 평가를 저장한 뒤·허용 해제 요청 뒤에도 돈다. | `test_a_stored_exception_never_passes_a_text_reading_photo` |
| R2 | 검출·분할의 예외를 없앴다(`exception_policy.refusal`은 언제나 거부, `inspection_region.approval`은 예외·승인 덮어쓰기에 None). 이전 판이 저장한 예외는 올릴 때 해제하고 수를 운영 현황(`exceptionWithdrawal`)에 보인다. 근거가 바뀐 뒤에도 남는 예외라는 문제는 예외 자체가 없으므로 사라졌다. | `test_upgrade_turns_off_a_stored_spatial_exception_and_counts_it`, `test_an_exception_is_refused_in_every_type_whatever_the_evaluation_shows` |
| R3 | 예외가 없으므로 해당 없음. 위치를 찾지 못한 평가는 저장 평가의 기준 미충족으로 계속 보류한다. | `test_an_exception_is_refused_in_every_type_whatever_the_evaluation_shows` |
| R4 | `store.DEFAULT_MISS_RATE_TARGET = .05`. 읽을 때 `min(저장값, .05)`, 만들기와 변경 요청은 `miss_rate_target_too_loose`(422)로 거부한다(권한 확인 뒤에 검사하므로 권한이 없는 사람은 403을 받는다). 올릴 때 `reset_loose_miss_target`이 5%로 되돌리고 `missTargetReset`으로 알리며, 그 값 때문에만 열려 있던 관문은 닫힌다. 화면·도우미의 입력 범위는 0.1~5%. | `test_a_miss_rate_target_looser_than_the_default_is_refused_and_a_stricter_one_is_free`, `test_a_looser_target_stored_earlier_is_never_in_force_is_reset_on_upgrade_and_closes_the_gate` |
| R5 | `Search.confirmations`를 받고, 직접 후보 탐색은 시작 관문(`search_gate`)을 거친다. 관문은 옵션 검증(예: 클래스 가중치) 뒤에 두어 기존의 422가 먼저 나온다. 화면이 보내는 값을 서버가 받는다는 어댑터 시험을 더했다. | `test_the_candidate_search_also_asks_for_the_pretrained_confirmation`, `…accepts_the_confirmation_the_screen_sends`, `adapter.test.ts` |
| R6 | 새로 가져온 사진은 복호한 화소의 해시(`pixelSha256`)도 저장하고 `same_picture`가 화소 해시나 파일 해시가 같으면 같은 사진으로 본다. **한계**: 이전에 가져온 사진은 파일 해시만 있고, 크기를 바꾸거나 다시 압축한 사본은 알아보지 못한다. 닮은 사진을 막지는 않는다. | `test_the_same_pixels_saved_again_under_two_class_names_block_the_training` |
| R7 | `fraction_of`가 `0 < step <= steps`를 진행 중인 에폭으로 센다. 진행은 줄지 않고 속도 기록이 에폭 경계에서 버려지지 않는다. | `test_training_progress_never_goes_backwards_and_keeps_its_pace_across_epochs` |
| R8 | 예외가 없으므로 해당 없음. 거부 문구는 유형과 무관한 하나("자동 합격 예외는 제공하지 않습니다")다. | `test_the_refusal_after_a_second_evaluation_does_not_ask_for_another_evaluation` |
| R9 | 지름길(`refresh`의 "새 묶음은 끝에 붙는다")은 `linkedBundles`가 있을 때 타지 않는다. 올릴 때 저장된 근거를 한 번 다시 세고(`_recount_stored_evidence`, 표 `field_recounts`), 근거가 사라진 관문은 닫으며 `fieldEvidenceRecount`로 수를 보인다. 상한을 켠 채 무작위 열이 저장값과 다시 센 값이 항상 같은지 보는 시험을 더했고, 상한을 끄던 기존 시험은 켠 채로 되돌렸다. | `test_a_capped_group_keeps_the_stored_evidence_equal_to_a_recount`, `test_stored_evidence_equals_a_recount_after_every_step_with_the_cap_on`, `test_upgrade_recounts_stored_evidence_and_closes_a_gate_that_no_longer_holds`, `test_the_administrator_is_shown_how_many_gates_the_upgrade_recount_closed` |
| R10 | 아래 §R10 측정. 이상 영역 프로젝트의 학습은 진행 중에 `basis: "unmeasured"`(숫자 없음), 마지막 단계에 `"finishing"`이다. 화면은 경과 시간과 "남은 시간은 추정하지 않습니다"만 보인다. 시작 전 점검 문구에서 "학습이 시작되면 실제 속도로 다시 계산한다"는 약속도 뺐다. | `test_a_single_pass_training_shows_elapsed_time_and_no_remaining_time` |
| R11 | 조치 보고(`crosscheck-realdata-fixes-2026-12-17.md`)를 최종 동작에 맞췄다: 분류의 예외 서술을 고치고, "전체 실행 뒤 백엔드 코드는 바뀌지 않았다"는 문장이 틀렸음을 적었다. 커밋 `379eb6313`의 제목 `wip fixture`는 아직 올리지 않은 기록이라 고쳐 쓰지 않았다. | 문서 |
| R12 | `journey.spec.ts`의 모순된 단언을 고쳤다. 금지 문장은 결과 머리의 제목과, 접힌 자세히를 뺀 머리 영역 글에만 적용하고, 같은 문장은 `.dense-details` 안에 있어야 한다. 자세히 접힘이 머리 영역 안에 있는 것은 설계이므로 화면은 옮기지 않았다. | `journey.spec.ts` |

## 검토 제안과 다르게 한 것

- **R4**: 검토는 "상한을 낮추거나, 올리는 변경을 기준 완화로 다룬다"를 제안했다. 조정자의 결정대로 상한(5%)을 정하고, 느슨한 값은 아무도 쓸 수 없게 했다. 얼려 둔 분류기 레시피(`engine/frozen_classifier_fit.py`)에 든 `missRateTarget`은 따로 자르지 않았다. 그 값은 학습 때 기록으로 쓰이고 합격 판단은 프로젝트의 자른 값을 읽기 때문이다.
- **R5**: 제안대로 `_start_gate`를 부르는 대신 후보 탐색 전용 `search_gate`를 만들었다. 단일 학습 관문은 사진 수 부족 등을 먼저 보고하는데, 탐색은 그 보고를 `submit`이 하므로 같은 순서를 지키려고 관문을 옵션 검증 뒤에 두었다.
- **R6**: 화소 해시가 없는 이전 사진은 올릴 때 다시 계산하지 않는다(원본 파일 접근이 필요하다).
- **R10**: 제안은 "이전 학습 기록이나 시작 전 범위가 있으면 그것을 쓰라"였다. 아래 측정에서 같은 크기의 학습이 서로 35% 다르고 사진 크기가 다르면 2배 넘게 틀려 기록도 쓸 수 없었다.
- **저장 평가의 "기준 완화"**는 남는다. 저장 평가의 최소 불량 장수를 낮추는 것은 평가에 놓친 불량이 없고 불량이 1장 이상일 때만 되며, 확인 문구와 이력을 요구한다. 현장 확인 조건은 그대로 필요하다. `scratch_initialization`, `no_independent_defect_check` 같은 기본 사유는 영구 보류다.

## R10 직접 측정

방법: 개발 서버의 내 작업 사본에서 실제 이상 영역 학습(`speed: fast`)을 사진 수·크기를 바꿔 세 번 돌리며 `/jobs/{id}`를 1초마다 읽었다(임시 시험, 저장소에 넣지 않음). 각 표본에서 이전 추정기(걸음 진행으로 속도 추정)가 낸 남은 시간을 실제로 남은 시간과 비교했다.

| 사진 수·크기 | 학습 시간 | 표본 수 | 이전 추정기가 숫자를 낸 표본 | 그중 실제의 0.5~2배 안 |
|---|---|---|---|---|
| 12장, 2400×1800 | 28초 | 27 | 6 | 0 |
| 12장, 4000×3000 | 75초 | 74 | 34 | 16 |
| 24장, 2400×1800 | 58초 | 57 | 29 | 18 |

- 숫자를 낸 표본 69개 중 두 배 안에 든 것은 34개(49%)이고, 전체 표본 158개로는 34개(22%)다. 일찍 낸 값은 실제의 0.04~0.27배였다.
- 같은 12장·2400×1800 설정을 두 번 돌렸을 때 24초와 28초, 4000×3000은 55초와 75초로 같은 크기에서도 약 35% 다르다. 크기가 다른 이전 기록(12장 2400×1800의 24초로 4000×3000을 예측)은 실제의 0.37~0.43배였다.
- 그러므로 두 배 이내라는 기준을 지킬 수 없다. **숫자를 내지 않고 경과 시간과 "남은 시간은 추정하지 않습니다"를 보인다.** 새 구현은 세 번 모두 진행 중 표본 전부에서 숫자를 내지 않았다(`unmeasured`/`finishing`).
- 한계: 합성 사진, 한 서버, 세 번이다. 반복 학습형(분류 등)의 추정은 바꾸지 않았다.

## 실행 결과

모두 개발 서버의 내 작업 사본에서 `mvr`로 실행했다. 백엔드 전체는 커밋 `49e4b66f6`에서, 웹 쪽 전부는 `49e4b66f6`에 이 문서만 더한 트리에서 돌렸다(`web/`, `src/`, `backend/`는 같고 웹 쪽 시험에 문서는 관여하지 않는다).

| 실행 | 결과 |
|---|---|
| 백엔드 전체 (`scripts/rebuild/run_backend_tests.sh`, 8조각, 루트 `npm ci` 뒤) | **9295 통과, 64 건너뜀, 0 실패, 0 오류.** 조각별 통과/건너뜀: 930/11, 982/7, 1190/3, 900/6, 2090/7, 939/6, 1224/10, 1040/14. 소요 61분. |
| 같은 실행, 시험 두 개를 고치기 전(`d7880fc4c`) | 9293 통과, 64 건너뜀, **2 실패**. 원인은 모두 시험이었다: ① `test_api_v2.py::test_detection_search_without_candidates_picks_its_own`의 대역이 후보 탐색이 새로 넘기는 `confirmations` 인자를 받지 못했다. ② `test_operating_model.py::test_concurrent_criterion_updates_preserve_history`는 경쟁에서 진 쪽이 이긴 값보다 낮은 최소 장수를 보내면 기준 완화 확인이 필요한데(서버 동작은 맞다) 시험이 그 확인을 붙이지 않았다. 어느 쪽이 이기느냐에 따라 통과하기도 한다. 두 시험을 고쳤고(②는 연달아 8번 통과) 위 전체 실행으로 확인했다. |
| 웹 타입 검사 (`npx tsc --noEmit`) | 종료 0 |
| eslint (`--max-warnings 0 .`) | 종료 0 |
| prettier (`--check .`) | 종료 0 |
| 단위 시험 (`npx vitest run`) | **194 파일, 1893 통과, 0 실패.** 타입 시험 오류 없음. |
| 생성기 (`generate_api_types.py --check`, `generate_web_api_types.py --check`) | 둘 다 종료 0 (커밋된 파일이 최신) |
| 가짜 서버 브라우저 시험 (`npx playwright test`) | **453 통과, 0 실패, 53 건너뜀**(시험 자신의 조건 때문에 건너뜀). |
| 실제 백엔드 브라우저 시험 (`-c playwright.http.config.ts`) | **409 통과, 1 실패, 8 건너뜀**(1.3시간). 실패: `e2e-http/label-drafts.spec.ts:81`(영역 분할 초안을 채택한 뒤 "칠한 종류: 얼룩" 표시를 기다리다 5초가 지남). 이 변경이 건드리지 않은 화면이다. **원인은 확인하지 못했다.** 같은 시험 파일을 따로 돌리면 이 시험은 4번 모두 통과했지만, 같은 파일의 다른 시험(`:12`, 키보드 `f`·`Shift+A`로 초안을 찾아 채택)은 3번 반복에서 2번, 한 번 돌린 것에서 1번 실패했고 6번 연속 반복에서는 모두 통과했다. 기준 커밋 `35a9ceacd`에서는 같은 파일을 4번씩 반복해 16/16 통과였다. 키보드로 조작하는 시험의 시간 의존이라는 것은 추정이고, 이 변경과 관계가 없다고 확인한 것은 아니다(변경 파일 가운데 이 화면과 닿는 곳은 가져오는 사진의 화소 해시를 더한 `duplicate_labels.py`와 `routes.py`의 가져오기뿐이다). |
| 도우미 브라우저 시험 (`-c playwright.assistant.config.ts`) | **41 통과**, 0 실패 |

앞서 `d7880fc4c`에서 돌린 웹 쪽 전체는 버렸다. 그 실행은 내가 다른 작업자도 쓰는 서버 작업 사본 이름으로 돌렸고, 실행 도중 그쪽의 동기화가 사본을 바꿀 수 있었다. 그 실행의 가짜 서버 시험 2 실패(`line.spec.ts:205`, `work-layout.spec.ts:83`)와 실제 백엔드 시험 3 실패(시험이 만든 모델·고정 파일을 찾지 못함)는 이 사본에서 다시 돌렸을 때 나오지 않았다. 그 앞의 진단 실행에서 나온 실제 백엔드 시험 7 실패는 6건이 이 변경이 바꾼 문구·입력 범위를 시험이 따라가지 못한 것, 1건(`trends.spec.ts:96`)이 근거가 허용 상태를 말해도 기준과 어긋난 것으로 보지 않던 화면 결함(`criterionConflict`)이었고, 모두 고쳤다.

브라우저 시험을 백엔드 전체와 따로 돌려야 부하 때문에 생기는 실패를 가려낼 수 있다. 위 웹 쪽 실행은 백엔드 전체가 돌지 않을 때 돌렸다.

## 남은 것

- R6의 한계(위).
- 얼려 둔 분류기 레시피의 `missRateTarget`은 자르지 않았다.
- 해제하거나 되돌린 설정을 되살리는 화면은 없다. 필요하면 새 평가나 현장 확인으로 다시 열린다.
- `wip fixture` 커밋 제목은 그대로다.

# 2차 검토(S1~S6)와 기준 분기 병합에 대한 조치

2차 검토가 올린 S1~S6의 재현 시험(xfail strict) 여섯 개는 모두 보통의 통과 시험이 되었다. 시험 표시만 뺀 것이 아니고, S5는 시험 자체를 고쳤다. 아래는 조치와 새 결정, 병합, 실행 결과다.

## 결정

- 저장 평가의 **최소 불량 장수는 누구도 30장보다 적게 정할 수 없다.** 높이는 것은 자유이고, 30장 이상으로 낮출 때만 `기준 완화` 확인이 필요하다. 30 미만을 저장하려는 요청은 422 `minimum_below_floor`이다. 서버를 올리거나 복원할 때 30 미만으로 저장된 값은 30으로 올리고, 그 기준에서만 열려 있던 자동 합격은 닫으며, 목표 미검률을 되돌릴 때와 같은 알림을 보인다. 읽을 때는 30 미만 값을 30으로 본다. 화면은 입력칸 아래에 이유를 말한다(`30장보다 적게 정할 수 없습니다. 불량 사진 30장보다 적은 평가로는 자동 합격을 열 수 없습니다`).
- label-drafts의 간헐 실패는 제품의 경쟁 조건으로 보고 제품을 고쳤다.

## 발견별 조치

| # | 조치 | 시험 |
|---|---|---|
| S1 | `exceptionWithdrawal.modelId`를 비울 수 있게 했다(운영 모델 없이 해제한 경우). 화면은 모델이 없으면 보류 수를 말하지 않는다. | `test_the_operation_status_answers_after_a_release_is_turned_off_without_an_operating_model`, `test_the_notice_of_a_release_turned_off_without_an_operating_model_names_no_model` |
| S2 | 같은 사진은 파일 해시나 화소 해시 가운데 하나만 같아도 묶는다(`duplicate_labels.same_pictures`, 이어 붙이는 방식). 화소 해시 없이 저장된 사진도 파일이 같으면 잡는다. 서버를 올린 뒤 백그라운드에서 빠진 화소 해시를 채운다(`fill_pixel_hashes`: 기록한 파일 해시와 같은 파일만, 100장씩 저장, 두 번째 실행은 할 일이 없다). 다시 색인과 예제 프로젝트도 화소 해시를 남긴다. | `test_a_copy_of_a_photo_stored_without_a_pixel_hash_still_blocks_the_training`, `test_the_background_fill_gives_a_photo_its_pixel_hash_and_a_second_run_finds_nothing` |
| S3 | `exceptionWithdrawal`, `missTargetReset`, `minimumReset`은 운영 모델이 바뀌어도 남고, 담당자나 서버 관리자가 `위 알림을 확인했습니다`를 눌러 읽었다고 기록할 때까지 보인다(`POST …/operations-status/upgrade-notices/acknowledge`, 접근 이력에 남김). 보류된 합격 후보 수는 그 모델이 아직 운영 모델일 때만 센다. | `test_the_number_of_releases_turned_off_stays_after_another_model_is_designated`, `test_the_notices_of_an_upgrade_stay_until_an_administrator_has_acknowledged_them`, 가짜 서버 `operation.spec.ts` |
| S4 | 되돌림이 느슨한 값을 지우기 전에 저장한 관문을 새 규칙에 맞게 먼저 다시 쓰고(`change_target`), 그 뒤에 값을 지우고 알림을 남긴다. 중간에 끊기면 느슨한 값이 남아 다음 실행이 처음부터 다시 하고, 느슨한 값으로 열린 채 남는 관문은 없다. 두 번 실행해도 같다. 목표와 최솟값이 같은 함수(`_reset_stale_setting`)를 쓴다. | `test_a_target_reset_that_was_interrupted_is_finished_by_the_next_run` |
| S5 | 무작위 걸음이 관문을 먼저 연 채(확인 97건) 시작한다. 이제 걸음이 `audit`·`unsampled` 흐름을 지나간다. | `test_the_recount_property_walk_reaches_an_open_gate`, `test_stored_evidence_equals_a_recount_after_every_step_with_the_cap_on` |
| S6 | 되돌림이 그 전에 자동 합격으로 나간 판정 번호를 `passesBeforeTightening`에 남기고(설정 화면이 보인다), 운영 현황 알림이 그 수(`passedEarlier`)를 말한다. | `test_the_reset_of_a_loose_target_lists_the_decisions_that_passed_under_it` |

## label-drafts 경쟁 조건

원인은 검토자가 쓴 그대로다. 초안을 만들거나 채택한 뒤 패널이 `label-drafts` 조회 전부(현재 사진의 초안, 예시 상태, 엔진, 목록)를 다시 읽고 나서야 `busy`를 풀었고, 그동안 누른 `a`·`Shift+A`는 안내 없이 버려졌다. **고친 것은 제품이다**(`web/src/screens/data/LabelDrafts.tsx`): 동작 뒤에는 이 사진의 초안만 기다리고, 다른 조회는 기다리지 않고 다시 읽게 한다. 초안이 보이는 순간에는 `busy`가 이미 풀려 있으므로 그때 누른 키가 받아들여진다. 시험은 늦은 응답을 심어 결정적으로 재현한다(`label-drafts.spec.ts`의 `초안이 보이는 순간 누른 채택 키는 다른 조회가 늦어도 버려지지 않는다`: 예시 상태와 목록 조회를 3초 늦춘다). 고치기 전 화면에서는 이 시험이 실패하고(박스가 1개로 남음) 고친 뒤에는 통과한다. 키보드 시험 두 개를 `--workers=1`로 60번씩, 모두 120번 돌려 120번 통과했다(고치기 전 같은 규모에서는 5~6번 실패).

## 시험 쪽 변화

최솟값 하한 때문에 30 미만으로 낮추던 시험은 먼저 높인 값(60, 90, 120)에서 30 이상으로 낮추도록 고쳤다(백엔드 시험 파일 5개, 실제 서버 브라우저 시험 4개). 시험이 보던 흐름(완화 확인 문구, 이력, 검사 영역 판 충돌, 보류 중 낮추기 거절)은 그대로다. 최솟값을 1까지 낮춰 놓고 "놓친 불량이 있으면 보류"를 확인하던 두 시험은 최솟값 대신 30장 이상의 평가 사실을 직접 만든다(`test_a_defect_labelled_as_a_normal_class_keeps_the_automatic_pass_closed_even_with_enough_defects`). 새 시험은 하한(`test_the_minimum_for_the_stored_evaluation_is_never_below_30_and_can_be_raised`), 올릴 때의 되돌림과 알림(`test_upgrade_raises_a_stored_minimum_below_the_floor_and_tells_the_administrator`), 단위 시험(`최소 장수는 누구도 30장보다 적게 정할 수 없다`)이다.

## 기준 분기 병합

기준 분기 `rebuild/web-simple`은 `ed1050b21`까지 두 번 병합했다(`e22123650`, `ed1050b21`). 마지막 확인에서 그 뒤로 움직이지 않았다. 충돌과 해결은 병합 커밋 `c26b73c5a`, `4b91e6603`에 있다. 요약: 양쪽을 모두 남겼고, 같은 곳을 바꾼 곳(`inspection.py`, `line_inference.py`, `operations_status.py`, `OperationOverview.tsx`, `messages.operation.ts`, 학습 단계 판단, 진행 시간 문구)은 두 쪽의 기능을 합쳤다. 자동 합격 예외를 허용하던 기준 쪽 시험과 문구는 이 브랜치의 "예외 없음" 결정을 따랐다. 합격 불변식과 기준 분기의 이어받은 판정 규칙은 **둘 다 허용해야 자동 합격**이고 어느 한쪽이 거두면 재검이다(시험: `test_an_automatic_pass_needs_the_carried_decision_rule_and_the_pass_invariant_to_allow_it`, `test_the_line_answer_that_repeats_a_decision_is_taken_back_by_the_invariant_too`).

## 마지막 머리에서 한 번에 돌린 실행 결과

기준 분기는 `ed1050b21`에서 움직이지 않았다. 아래는 모든 시험을 마지막 코드 머리(`d6485dfe7`)에서 한 번에 돌린 결과다. 이 줄 뒤에 더한 것은 이 문서뿐이다.

| 묶음 | 결과 |
|---|---|
| 형식 검사(`tsc`), 규칙 검사(`eslint`), 서식 검사(`prettier`), 두 형식 생성기 `--check` | 모두 통과 |
| 웹 단위 시험(vitest) | 195개 파일, 1922개 통과 |
| 백엔드 8개 묶음 | 통과 9437개, 건너뜀 64개, 예상 실패(RV2-1~8, strict) 8개, 실패 0개 |
| 가짜 서버 브라우저 시험 | 459개 통과, 53개 건너뜀 |
| 실제 서버(HTTP) 브라우저 시험 | 421개 통과, 8개 건너뜀 |
| 비서 브라우저 시험 | 41개 통과 |

병합 뒤 첫 전체 실행(머리 `abe915007`)에서는 백엔드 28개와 실제 서버 브라우저 시험 2개가 실패했고, 원인은 모두 병합한 기준 분기의 시험이 이 브랜치의 결정과 어긋난 것이었다. 제품 코드는 한 곳만 고쳤다.

- 기준 분기가 추가한 시험 가운데 관리자 예외로 모델이 합격하게 만들던 것(`test_crosscheck_paths`, `test_crosscheck_verdict`와 이 도우미를 가져다 쓰는 다른 시험 파일의 시험, 모두 26개): 예외가 거절되는 결정을 따라, 저장 평가로 합격하는 모델을 전제하는 쪽으로 바꿨다(시험 안의 스위치가 실제 예외 경로가 409로 거절되는지도 확인한다).
- 진행률(`progress_estimate.fraction_of`)이 기준 분기가 이미 끝난 반복 수로 바꾼 뒤에도 한 번 더 빼고 있었다: 기준 분기의 뜻으로 되돌리고, 시험을 학습 화면 계산(`routes._training_view`)을 거치게 했다(2개).
- 진짜 모델 시험이 검출·분할에서 사전 학습 확인을 보내지 않았다(위 14개 가운데 일부): 확인을 보내게 했다.
- 실제 서버 시험 1: `open_gate_fixture.py`가 상태의 혼동 행렬만 바꾸고, 기준 분기가 새로 요구하는 모델 쪽 검증 점수와 맞추지 않았다: 점수 파일도 같은 값으로 쓰게 했다.
- 실제 서버 시험 2: 고급 설정에서 학습 화면으로 돌아오면 화면이 조건을 다시 읽는 동안 도우미가 확인 상자를 찾지 못하고 지나갔다: 도우미가 읽기가 끝나기를 기다리게 했다.
