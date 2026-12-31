# 늦은 요청과 이름표의 뜻: 두 번째 검토의 열네 건 · 2026-12-30

검토: `crosscheck-late-2026-12-30.md`. 검토자의 경우는 `backend/tests/test_crosscheck_late_2026_12_30.py`(기대하는 값은 그대로이고 실패 표시만 뗐습니다), 이웃한 경우는 `backend/tests/test_late_requests_second_2026_12_30.py`에 있습니다.

## 고친 것

| 번호 | 잘못된 것 | 지금 서버가 하는 일 | 정한 곳 |
|---|---|---|---|
| Q1 | 학습한 불량과 글자가 같은 다른 이름표를 학습한 것으로 보았습니다. | 바로 그 이름표를 학습한 모델만 압니다. 이름을 바꾼 기록은 따라갑니다. | `classification_gate.unlearned_defect` |
| Q9 | 보관한 차이 수가 정정하기 전의 것인지 몰랐습니다. | 수에 저장 번호를 붙입니다. 모르는 사진 쓰기가 있거나 번호가 다르면 전체를 다시 셉니다. 번호만으로는 모자랐습니다(아래 Q41). | `input_answers.py` (`photo_writes`) |
| Q3 | 판정과 평가가 양품의 다른 표기에 다르게 답했습니다. | 한 함수가 둘에 답합니다. 두 표기가 모두 이름표이거나 이름표였으면 양품으로 정한 표기만 양품입니다. | `label_names.called_good` |
| Q2 | 옮길 곳의 양품 여부 확인이 판정과 달랐습니다. | 같은 함수를 씁니다. 가져오기와 도우미 카드도 같습니다. | `routes.check_destination`, `check_import_roles`, `photo_edits.bind_destination` |
| Q4 | 삭제 기록을 쓰지 못했거나 잘렸으면 지운 프로젝트의 번호로 201을 답했습니다. | 폴더를 지우기 **전에** 프로젝트 등록부에 요청 번호를 남깁니다. 남길 수 없으면 503 `storage_unavailable`이고 아무것도 지우지 않습니다. 잘린 줄은 삭제로 봅니다. | `project_removal.made_and_deleted`, `ContextRegistry.request_deleted` |
| Q5, Q6 | 기준 사진의 요청 번호를 한 종류에서만, 종류를 확인한 뒤에 찾았습니다. | 정의서 전체에서 가장 먼저 찾습니다. 종류나 사진이 없어진 뒤에도 같은 답이나 410입니다. | `defect_book.add_defect_reference` |
| Q7 | 이전 버전의 사람 없는 가져오기 번호가 다른 사람에게 답했습니다. | 그 가져오기의 사진(제외한 사진 포함)에 적힌 사람에게만 답합니다. 다른 사람이면 새 가져오기이고, 알 수 없으면 409 `import_sender_unknown`입니다. | `routes._sent_by` |
| Q8 | 번호 500개가 지나면 같은 사진을 다시 가져왔습니다. | 새 500개는 설정에, 나머지는 사진 목록의 표 `import_receipts`에 두고 지우지 않습니다. | `routes._import_receipt` |
| Q10 | 삭제한 모델의 평가를 다시 답했습니다. | 410 `request_item_deleted`. 재평가와 세 가지 비교가 모두 같습니다. | `evaluation_jobs.require_models` |
| Q11 | 새 검사가 더해진 뒤의 미사용 사진 비교가 409였습니다. | 판 번호가 다르면 다른 물음입니다. | `compare_unseen` |
| Q12 | 실패한 비교를 진행 중으로 답했습니다. | 실패와 까닭을 답합니다. 서버 재시작으로 끊긴 것도 같습니다. | `evaluation_jobs.previous` |
| Q16 | `*_test.py`가 어느 작업에서도 돌지 않았습니다. | 두 형식을 모두 찾습니다. `integrations/tests`와 `run_backend_tests.sh`도 같습니다. | `related_checks._pytest_files` |
| Q17 | 보통의 `import`로 가져온 엔진 조건을 따라가지 않았습니다. | 점으로 쓴 이름, 상대 경로, `*`, `pytest_plugins`, 모듈의 속성으로 쓴 표시, 파일 전체의 skip을 따라갑니다. 지금 파일들의 작업 배정은 바뀌지 않았습니다. | `suite.skips` |

## Q1과 F8의 결정

- F8(2026-12-28)은 이 보류를 틀린 보류라고 했습니다. Q1(2026-12-30)은 이 보류가 없으면 불량을 놓친다고 했습니다.
- 자료에 한 글의 두 표기가 있으면 한 종류인지 두 종류인지 제품은 알 수 없습니다.
- 그래서 합격을 보류합니다. 필요 없는 보류는 재검을 늘리고, 반대는 불량을 놓칩니다.

**보류를 끝내는 길은 둘입니다.** (가) 사진을 학습한 이름표로 옮기면 학습 없이 바로 끝납니다. (나) 한쪽의 이름을 바꾸고 다시 학습합니다. 보류 중의 학습은 422 `ambiguous_label`입니다. (가) 뒤에 사진이 없는 둘째 이름표가 목록에 남으면 학습은 여전히 422이고, 그 이름표를 삭제하면 시작됩니다. 서버의 문장이 이를 말합니다.

**새 자료에는 이 상태가 생기지 않습니다.** 이름표 지정과 옮기기, 폴더 가져오기, 다시 읽기는 있는 표기로 모으고, 이름표 만들기는 409 `label_exists`입니다.

## 화면에서 할 일

- **F8 상태의 문장.** 지금은 “학습에 없던 불량 이름표가 붙은 사진이 있어 자동 합격을 보류합니다.”와 “새 불량 사진을 포함해 다시 학습하십시오.”(`web/src/messages.evidence.ts`)입니다. 사람이 그대로 학습하면 422로 거절되고 그때에야 해결 방법을 봅니다. 보류를 보일 때 이미 해결 방법을 말해야 합니다.
- **읽을 수 있는 값.** 보류의 답에는 두 표기를 알리는 전용 값이 없습니다. 프로젝트 답의 `labels`에 NFC와 소문자로 바꾸면 같은 이름이 둘 있으면 이 상태입니다.
- `web/src/messages.ts`의 `ambiguous_label` 문장에는 사진이 없는 쪽을 삭제하라는 말이 없습니다. 서버의 문장: “같게 보이는 이름표가 있습니다. 사진과 이름표에서 한쪽의 이름을 바꾸거나, 사진이 없는 쪽을 삭제하십시오.”
- **Q12의 답(202 `EvaluationPending`).** `{id, projectId, kind, state: "running" | "failed", stage: "waiting" | "evaluating" | "failed", code?, error?, modelId?, progress?, idempotentReplay?}`. `state`가 `failed`이면 `code`와 `error`가 있습니다. 비교와 재평가 화면(`evaluationHttp.ts`)은 작업을 한 번 더 조회해 같은 실패를 보이므로 고치지 않아도 됩니다.
- **새 오류 부호.** `import_sender_unknown`(409, 사진 가져오기). 화면에 따로 정한 문장이 없으면 서버의 문장을 보입니다.

## 옆에서 살핀 곳

- **고친 곳:** `check_import_roles`, `photo_edits.bind_destination`(Q2), 삭제할 수 없을 때의 거절(Q4), `reevaluate`의 저장된 보고서(Q10), `run_backend_tests.sh`(Q16).
- **그대로 둔 곳(더 엄격한 쪽으로 답함):** `label_requests`의 같게 보이는 이름 묶기, `missed_evidence`의 `same_label`과 이전 양품 이름, `later_results._right_then`.
- **그대로 둔 곳(표시만 다름):** 두 불량 표기 사이의 이동은 `model_manifests`가 변경으로 세지 않아 종류별 수만 다를 수 있습니다. 세 번째 표기가 있을 때의 `training_options.classification_comparison`도 같습니다. `routes._class_folder_conflict`와 `designation`의 이전 역할 확인은 글자가 같으면 같은 이름으로 봅니다.
- **그대로 둔 곳(자료를 바꾸지 않음):** `smartlabel`은 사진마다 마지막 제안의 요청 번호만 압니다. 늦게 온 이전 요청은 제안을 다시 계산합니다.

## 하지 않은 것과 한계

- Q8: 이전 버전이 이미 버린 번호는 알 수 없습니다. 그 요청이 다시 오면 새 가져오기입니다. 표는 가져오기 한 번에 한 줄씩 늘어납니다.
- Q4: 이전 버전에서 지웠고 기록 줄이 아예 없는 프로젝트는 알 수 없습니다.
- Q12: 20초 안에 실패한 비교는 접수증이 없어 다시 보내면 새로 계산합니다. 전과 같습니다.

## 실행한 시험

전체 시험은 실행하지 않았습니다. 고친 모듈을 가져오는 시험 파일의 넓은 목록(534개)은 `late-requests-second-2026-12-30.tests.txt`에 있고, 합칠 때 실행합니다.

- **개발 서버, 마지막 제품 커밋 `f57e8cdc23`:** 395건 통과, 예상한 실패 6건. 새 시험 91건, 검토자의 경우와 공개 사본에 넣지 않는 파일이 들어 있습니다.
- **GitHub의 시험 기계, `f57e8cdc23`:** 파일 68개, 1,905건 통과, 예상한 실패 11건, 건너뜀 57건, 실패 1건(아래).
- **GitHub의 시험 기계, `0fb80c5fcb`:** 6,038건 통과, 예상한 실패 17건, 건너뜀 34건, 실패 4건. 그 가운데 3건은 Q10의 첫 수정이 기록에 없는 모델까지 삭제된 것으로 본 잘못이고, 1건은 시험이 흉내 낸 요청에 `models`가 없던 것입니다. 둘 다 `f57e8cdc23`에서 고쳤고 다시 실행했습니다.
- **남은 실패 1건은 고치기 전 코드에서도 납니다.** `test_assistant_reads_change_nothing_2026_12_22::test_no_tool_moves_a_log_that_was_left_beside_a_store`는 앞선 시험의 순서에 따라 실패합니다. 순서 6번에서는 두 코드가 모두 실패했고, 이 시험만 따로 돌리면 두 코드가 16번씩 모두 통과했습니다. 같은 파일의 `test_no_preview_read_or_refused_card_changes_a_file`도 여섯 순서 가운데 하나에서 실패했습니다(고친 코드는 3번 순서의 `clean-member`, 고치기 전 코드는 5번 순서의 `interrupted_import_and_transfer-admin`). 까닭은 찾지 않았습니다.
- **화면:** 형 검사 오류 없음, `src/api`, `src/domain`, `src/screens/help`의 단위 시험 1,944건 통과. 브라우저 시험은 실행하지 않았습니다.
- **실행하지 못한 것:** `integrations/tests`의 `test_client.py`와 `test_review_claude_line_2026_12_22.py`는 개발 서버에 `pymodbus`가 없어 시작되지 않습니다. `test_replay.py` 2건은 통과합니다.
- **고치기 전 코드(`1127efab2a`)에서의 실패:** 새 시험 91건 가운데 80건이 실패했습니다. 23건은 새 함수, 인자, 표, 트리거가 없어서 실패한 것이고, 57건이 이전 동작을 보입니다. 마지막 줄의 예:

```
Q1   AssertionError: assert None == 'label_added_after_training'
Q3   AssertionError: assert set() == {'정상'}
Q5   AssertionError: assert (404, 'not_found') == (410, 'request_item_deleted')
Q9   AssertionError: assert '02a221b1…' == {'change': 'labels', 'photos': 1}
Q12  AssertionError: assert ('running', 'waiting') == ('failed', 'failed')
Q17  AssertionError: assert ('backend/tests/test_sample.py' in []) is True
```

기존 시험은 다섯 파일을 고쳤고, 기대하는 값은 F8(`test_crosscheck_held_2026_12_28`)만 바뀌었습니다. `test_earlier_good_name_by_a_photo_2026_12_26`은 이전 버전을 흉내 낼 때 `apart`도 끄고, `test_good_label_readers_2026_12_24`의 목록에 `is_good`을 더했고, `test_one_press_one_thing_2026_12_29`의 흉내 낸 요청에 `models`와 `revision`을 더했습니다. `test_label_save_form_2026_12_29`의 확인값도 새로 계산했습니다.

## 네 번째 검토 뒤에 고친 것: Q41, Q42, Q43과 되돌리기 안내

검토: `crosscheck-late-2026-12-30.md`의 “Fourth reading”. 검토자의 경우는 `backend/tests/test_crosscheck_late_fourth_2026_12_30.py`입니다. 네 경우의 실패 표시만 뗐고 기대하는 값은 그대로입니다.

| 번호 | 잘못된 것 | 지금 하는 일 | 정한 곳 |
|---|---|---|---|
| Q41 | 저장 번호가 같으면 다른 사진들로 센 차이 수도 받아들였습니다. 정정한 사진이 있는데 합격이 나올 수 있었습니다. | 저장할 때마다 모든 사진의 내용으로 확인값을 냅니다. 지금 사진에서 `photo_changes`를 되돌린 내용이 보관한 답의 것과 다르면 전체를 다시 비교합니다. | `input_answers._proven`, `_photos_digests` |
| Q42 | `conftest.py`의 준비 함수만 엔진을 요구하는 시험이 엔진 작업에 들어가지 않았습니다. | 시험 파일의 폴더와 그 위 폴더의 `conftest.py`를 따라갑니다. 인자, `usefixtures`, `getfixturevalue`, `autouse`, `name=`, 다른 준비 함수를 거친 것도 봅니다. | `suite.skips` |
| Q43 | 상대 경로로 가져온 도우미 파일이 바뀌면 그 시험을 고르지 않았습니다. | 상대 경로를 온전한 이름으로 바꾸어 비교합니다. | `related_checks._relative_imports` |
| — | `run_backend_tests.sh`가 하위 폴더의 시험을 빠뜨리고 두 형식에 모두 맞는 파일을 두 번 돌렸습니다. | GitHub의 시험과 같은 함수로 파일을 찾습니다. 찾지 못하면 시작하지 않습니다. | `run_backend_tests.sh` |
| — | 되돌린 뒤 가져오기가 같은 번호로 다시 실행될 수 있다고 말하지 않았습니다. | 가져오기 작업이 없어지는 되돌리기의 안내에 그 문장이 있습니다. 종류마다 어떤 문장이 붙는지 한 시험이 모두 확인합니다. | `upgrade_return.loss_text` |

**Q41에서 함께 내용으로 바꾼 것**

- 놓침 기록: 마지막 번호와 줄 수 대신 줄의 내용입니다. 앞부분이 그대로이고 줄이 더해졌을 때만 이어서 셉니다.
- 설정에 있는 독립 근거(`evidenceUnits`): 지난 저장이 낸 것과 내용이 같을 때만 이어서 씁니다. 전에는 확인하지 않았습니다.
- 사진 묶음(`parts`, 이상 탐지): 바뀐 사진의 수 대신 묶음을 쓴 때의 사진 확인값입니다.
- 서버 시작 뒤의 준비(`prepare`): 사진 목록 파일의 시각과 번호에 더해 사진 확인값도 같아야 저장합니다.
- 이전 형식의 답은 받아들이지 않습니다(`FORM` 4). 업그레이드 뒤 첫 저장이나 시작 뒤의 준비가 한 번 전체를 비교합니다.

**걸리는 시간.** 저장마다 사진 목록을 한 번 더 읽습니다. 개발 서버(부하 24)에서 사진 100,000장, 다섯 번의 가운데 값입니다: 분류 0.21초, 검출 0.19초, 분할 0.22초, 사진마다 마스크가 10,000자이면 0.88초. 이상 탐지에서 목록 전체를 쓰는 저장은 이 읽기를 두세 번 합니다. 저장 전체의 시간은 다시 재지 않았습니다.

**같은 모양을 찾은 결과**

이 작업에서 고친 파일에서 번호, 수, 시각을 “그대로”의 증거로 쓰는 곳입니다. 판정을 정하는 곳은 위에서 고쳤습니다. 아래는 그대로 두었습니다.

| 곳 | 비교하는 것 | 그대로 둔 까닭 |
|---|---|---|
| `input_answers.edits`, `sums`, `photo_rows.note` | 저장 번호와 `stateRevision`. 답이 기준 답과 같은 사진의 것인지는 확인값으로 봅니다. | 화면의 변경 목록과 상자 수입니다. 판정은 읽지 않습니다. 다음 저장이 사진을 내용으로 확인합니다. |
| `photo_rows.reading` | 목록 파일의 표시, 다르면 `stateRevision` | 읽는 중에 바뀐 목록을 알아내는 데만 씁니다. 판정의 근거는 저장할 때 내용으로 다시 비교합니다. |
| `store.catalogue_mark` | 파일 번호, 크기, 시각, SQLite의 저장 수 | 한 요청 안에서 읽은 것을 다시 쓰는 데 씁니다. |
| `inspection_region._normal_changed`, `search_jobs._role_changed` | `normalRevision`, 이어서 양품 이름 | 번호가 다르면 보류합니다. 번호가 같아도 이름을 비교합니다. |
| `inspection_region.approval` | `passRuleRevision`과 검사 영역의 확인값 | 승인과 번호는 설정의 한 줄에 함께 있고, 기준을 바꾸는 저장이 승인을 지웁니다. 합격 기준의 내용은 비교하지 않습니다. |
| `inspection_region.check_approval` | 승인하는 사람이 본 영역의 판 번호 | 승인 자체는 영역의 확인값으로 다시 봅니다. |
| `inspection_region._verified_region` | 기록 파일의 시각과 크기 | 파일 이름이 내용의 확인값이고 처음 읽을 때 확인합니다. 다시 쓰는 것은 그때 확인한 내용입니다. |
| `evaluation_jobs.asked_now` | 사진의 `revision`, 파일 확인값, 이름표, 부품 키 | 같은 요청이 다시 왔는지 봅니다. 상자와 영역은 `revision`으로만 봅니다. 판정을 정하지 않습니다. |
| `evaluation_jobs._failure_marks`, `unseen_comparison.stamp` | 파일의 시각과 크기 | 실패한 계산을 다시 할지, 비교 화면의 사진이 그대로인지 봅니다. |
| `training_options.split_digest` | 파일 확인값, 이름표, 부품 키, `revision` | 같은 분할로 학습했는지 봅니다. 상자와 영역은 `revision`으로만 봅니다. |
| `field_learning.record`, `_line_record`, `photo_edits`의 사진 판 번호 | 사람이 본 판 번호 | 두 사람이 겹쳐 쓰는 것을 막습니다. |

**남은 한계**

- 제품을 거치지 않고 사진 표를 직접 고치면 다음 저장 때 알아냅니다. 그때까지 설정의 답은 그대로입니다.
- `parts` 표의 줄 자체는 확인하지 않습니다. 사진이 그대로인데 이 표만 바뀌면 알지 못합니다.
- 바뀐 `conftest.py`가 그 아래의 시험을 모두 고르지는 않았습니다. 아래 Q51에서 고쳤습니다.

**실행한 시험 (개발 서버, `eb0ca8ff88`: 이 수정에 공동 브랜치 `6c7b8e26c4`를 합친 것)**

- 610건 통과, 8건 건너뜀, 2건 실패. 건너뛴 8건은 같은 내용을 되풀이하는 조합입니다.
- 실패 1: `test_upgrade_changes_2026_12_23::test_every_table_and_store_of_the_product_is_placed`. 판정 기록의 새 표 `notice_pass_due`가 `upgrade_changes.LEFT`에 없습니다. 이 수정 전부터 있던 실패이고 고치지 않았습니다.
- 실패 2: `test_source_ci_model_lanes::test_public_collection_excludes_existing_authentic_weight_qualifications`. 개발 서버의 작업 폴더에 `@playwright/test`가 없어 목록을 만들지 못합니다.
- **고치기 전 코드(`e40e63c8ea`의 다섯 파일)에서:** 검토자의 네 경우와 새 경우 34건이 실패합니다. 그 가운데 4건은 새 함수가 없어서 실패한 것입니다. 고르지 않아야 하는 경우들은 두 코드에서 모두 통과합니다. `test_evidence_in_the_settings…[detection]`은 이전 코드에서도 통과하므로 그 수정을 보이는 것은 `[classification]`뿐입니다.
- **실행하지 않은 것:** 전체 시험, GitHub의 시험 기계, 브라우저 시험, 저장 전체의 시간. `run_backend_tests.sh`는 가짜 파이썬으로 파일 목록만 확인했고, 이전 스크립트에서의 실패는 확인하지 않았습니다.

## 다섯 번째 검토 뒤에 고친 것: Q50, Q51, Q52와 빈 묶음

검토: `crosscheck-late-2026-12-30.md`의 “Fifth reading”. 검토자의 경우는 `backend/tests/test_crosscheck_late_fifth_2026_12_30.py`입니다. 세 경우의 실패 표시만 뗐고 기대하는 값은 그대로입니다.

| 번호 | 잘못된 것 | 지금 하는 일 | 정한 곳 |
|---|---|---|---|
| Q50 | `conftest.py`가 다른 파일에서 가져온 `autouse` 준비 함수의 엔진 요구를 보지 못했습니다. | 가져온 이름을 끝까지 따라가 그 장식을 봅니다. `이름 = fixture(autouse=…)(함수)`, `import *`, `name=`으로 다른 이름을 받은 준비 함수, `conftest.py`의 `pytest_…` 함수도 봅니다. | `suite._origin`, `_for_all`, `_named` |
| Q50 | 어느 작업에서도 실행되지 않는 시험이 있어도 알 수 없었습니다. | 그런 시험이 하나라도 있으면 실패하는 시험이 있습니다. 아래에 적었습니다. | `scripts/ci/nowhere.py` |
| Q51 | 바뀐 `conftest.py`나 그것이 가져오는 도우미가 시험을 고르지 않았습니다. | 시험 파일이 읽는 파일을 몇 단계든 따라갑니다. 위 폴더의 `conftest.py`와 `__init__.py`, `pytest_plugins`도 봅니다. | `related_checks._consumers` |
| Q51 | 맞는 시험을 찾지 못한 변경은 조용히 지나갔습니다. | `backend/`, `scripts/`, `deploy/`, `build/` 아래의 변경에 맞는 시험이 없으면 모든 시험을 고르고 까닭을 적습니다. `.md` 파일과 삭제된 시험 파일은 빼놓습니다. | `related_checks.select_pytest` |
| Q52 | 업그레이드 뒤 첫 시작에서 사진 100장마다 목록 전체를 다시 읽고 저장했습니다. | 100장마다 그 사진의 줄만 씁니다. 목록 전체의 확인은 끝에 한 번 합니다. | `duplicate_labels.fill_pixel_hashes` |
| — | 시험 파일이 여덟 개보다 적으면 `run_backend_tests.sh`의 빈 묶음이 모든 시험을 돌렸습니다. | 묶음의 수가 파일의 수를 넘지 않습니다. | `run_backend_tests.sh` |

**어느 작업에서도 실행되지 않는 시험을 찾는 방법**

- 시험을 실행하지 않고 pytest로 모으기만 합니다. 엔진 변수가 하나도 없는 상태입니다. pytest가 시험마다 건너뛰는 표시, 쓰는 준비 함수, `conftest.py`의 함수를 알려 줍니다. 소스를 읽어 작업을 고르는 `suite.discover`가 어떤 방법을 놓쳐도 여기서 드러납니다.
- 표시 때문에 건너뛰는 시험은 그 파일이 들어 있는 작업의 변수를 주고 다시 모읍니다. 거기서도 건너뛰면 알립니다.
- 건너뛸 수 있는 함수가 작업의 변수를 말하면 그 파일이 그 작업에 있어야 합니다.
- 일부러 어느 작업에서도 돌리지 않는 것은 까닭, 준비 함수, 변수의 이름으로 `nowhere.py`의 표에 어디서 도는지와 함께 적었습니다. 표에 없는 새것은 실패합니다. 표의 “by hand” 항목은 자동으로는 돌지 않습니다.
- **드는 시간:** 개발 서버에서 프로세스 둘로 163초입니다. 건너뛰는 말이 있는 파일을 거치는 시험 파일만 모읍니다. 리눅스에서만 돕니다.
- **보지 못하는 것:** 시험 본문이나 표시 없이, 변수를 말하지 않고 건너뛰는 시험(기계에 없는 도구 등)입니다. 빠른 확인은 이 시험을 늘 고르지는 않습니다. 전체 시험이 돌립니다.

**Q52: 무엇을 언제 확인하는가**

- 100장마다: 파일 확인값이 기록과 같은 사진에만 픽셀 확인값을 씁니다. 바뀐 줄은 `photo_changes`에 남으므로 사이에 온 다른 저장도 그 사진을 비교합니다.
- 끝에 한 번: 학습 입력과의 비교, 독립 근거, 부품 묶음, 중복 수를 목록 전체로 확인하는 저장입니다.
- 같은 그림이 두 번 있는 것이 드러나면 끝까지 기다리지 않고 바로 그 저장을 합니다. 합격의 근거가 없어질 수 있기 때문입니다. 이런 저장이 여러 번 필요하면 전체 시간의 약 20분의 1을 넘지 않게 띄웁니다.
- 첫 확인값을 쓰기 전에 설정에 표시를 남기고 전체 저장이 지웁니다. 중간에 꺼지면 다음 시작이 표시를 보고, 채울 사진이 없어도 전체 확인을 합니다.
- 재면서 찾은 것: 채우는 동안 이름표를 바꾼 사진은 파일이 옮겨져 확인값 없이 다음 시작까지 남았습니다. 이제 새 위치에서 읽습니다.

**재어 본 시간.** 개발 서버, 분류, 모델 하나, 확인값이 없는 64×64 사진입니다. 다른 일도 도는 서버에서 한 번씩 잰 값입니다(`bench_pixel_fill_2026_12_30`).

| 사진 | 코드 | 시간 | 전체 저장 | 읽은 양 |
|---|---|---|---|---|
| 100,000장 | 이전 | 약 39분(추정) | 약 1,000번(추정) | 약 290 GiB(추정) |
| 100,000장 | 지금 | 88초 | 1번 | 1.24 GiB |
| 100,000장, 사람이 함께 씀 | 지금 | 157초 | 1번 | 사람의 요청과 나눌 수 없음 |
| 20,000장, 사람이 함께 씀 | 이전 | 96초 | 201번 | 〃 |
| 20,000장, 사람이 함께 씀 | 지금 | 24초 | 1번 | 〃 |

이전 코드의 100,000장은 끝까지 돌리지 않았습니다. 처음 1,200장이 28.4초, 3.51 GiB였고 여기에 비례해서 셈했습니다. 큰 사진은 그림을 푸는 시간이 두 코드에 똑같이 더해집니다.

사람이 1초마다 목록을 열고 이름표를 하나 바꾸었습니다(100,000장, 가운데 값과 가장 긴 값). 지금: 목록 0.2초와 1.4초, 이름표 1.3초와 4.7초. 이전: 목록 0.6초와 0.8초, 이름표 4.0초와 5.4초(각 6번). 이름표의 시간에는 목록을 한 번 더 여는 시간이 들어 있습니다.

**그동안 화면에서 보이는 것**

- 사진 목록과 이름표 바꾸기는 그대로 쓸 수 있습니다. 진행을 알리는 표시는 없습니다.
- 그림은 같고 파일이 다른 중복의 표시와 수, 그 때문에 줄어드는 평가 근거는 전체 저장 뒤에 바뀝니다. 새로 찾은 첫 중복은 그 100장 뒤에 바로 보입니다. 이어서 찾은 것은 다음 전체 저장까지 늦어질 수 있습니다. 그때까지 평가 근거는 업그레이드 전과 같습니다. 이전에는 100장마다 바뀌었습니다.
- 끝의 전체 저장 동안에는 다른 저장이 기다립니다.

**남은 한계**

- 제품 파일이 도우미를 거쳐서만 시험에 쓰이면 그 시험은 고르지 않습니다. 다른 시험이 그 제품 파일을 직접 말하면 자리를 찾은 것으로 봅니다.
- 모든 시험을 고르는 변경은 빠른 확인(`ci-fast.yml`)의 25분 안에 끝나지 않습니다. `seconds.json`으로 셈하면 네 묶음에 프로세스 셋씩으로 약 104분입니다. 조용히 지나가지 않고 시간 초과로 실패합니다. 작업 파일은 이 작업의 범위 밖이라 고치지 않았습니다.

**실행한 시험 (개발 서버, `963a089f90`: 이 수정에 공동 브랜치 `e702f46855`를 합친 것)**

- 954건 통과, 5건 건너뜀, 1건 실패. 합치면서 고친 것은 없습니다. 건너뛴 5건은 같은 내용을 되풀이하는 조합입니다.
- 실패: `test_source_ci_model_lanes::test_public_collection_excludes_existing_authentic_weight_qualifications`. 전과 같이 개발 서버에 `@playwright/test`가 없어 목록을 만들지 못합니다.
- 합치기 전의 한 실행에서 `test_queue_scale_2026_12_29`의 `/review?summary=true&includeOtherProjects=true` 경우가 한 번 실패했습니다. 화면이 기록이 바쁘다고 답했고, 그 실행의 로그에는 `carried._recheck`가 판정 기록을 3.7초 잡고 있었다는 줄이 있습니다. 앞의 한 번과 뒤의 두 번은 통과했습니다. 이 수정이 닿지 않는 곳이라 더 살펴보지 않았습니다.
- **고치기 전 코드(`bd541284c0`의 `duplicate_labels.py`, `suite.py`, `related_checks.py`)에서:** 검토자의 네 경우와 새 경우 18건이 실패합니다. 18건 가운데 6건은 새 함수나 값이 없어서 실패한 것이라 이전의 잘못을 보이는 증거는 아닙니다.
- **실행하지 않은 것:** 전체 시험, GitHub의 시험 기계, 브라우저 시험, 이전 코드의 100,000장 전체. 이전 `run_backend_tests.sh`에서 빈 묶음의 경우가 실패하는지도 확인하지 않았습니다. 지금 스크립트는 가짜 파이썬으로만 돌렸습니다.

## 여섯 번째 검토 뒤에 고친 것: Q53, Q54, Q55, Q56과 합친 결과

검토: `crosscheck-late-2026-12-30.md`의 “Sixth reading”. 검토자의 경우는 `backend/tests/test_crosscheck_late_sixth_2026_12_30.py`입니다. 네 경우의 실패 표시만 뗐고 그 밖에는 바꾸지 않았습니다.

| 번호 | 잘못된 것 | 지금 하는 일 | 정한 곳 |
|---|---|---|---|
| Q53 | 본문 첫머리에서 늘 건너뛰는 시험을 보지 못했습니다. | 조건 없이 부르는 `skip`, `skipTest`, `SkipTest`를 구문에서 찾습니다. 조건이 붙은 것은 합친 결과가 알립니다. | `nowhere._closed`, `scripts/ci/outcomes.py` |
| Q54 | 괄호 없는 `@pytest.mark.skip`이 글자 거르기에서 빠졌습니다. | `skip`이라는 글자가 있는 파일은 모두 모읍니다. | `nowhere.nowhere` |
| Q55 | 사진이 다른 이름표로 옮겨지는 중이면 두 번 읽어도 옛 위치만 보았습니다. | 옮기는 저장이 끝난 뒤에 프로젝트 잠금 안에서 위치와 파일을 함께 읽습니다. 몇 번을 옮겨도 같습니다. 옛 위치에 다른 사진이 들어온 때와, 회전 정보가 있는 이전 사진도 같은 방법으로 읽습니다. | `duplicate_labels._content` |
| Q56 | 엔진이 있어야 열리는 파일에서 늘 건너뛰는 시험을 보지 못했습니다. | 엔진이 있을 때 드러난 시험을 하나씩 확인합니다. | `nowhere.nowhere` |

**시험이 어디선가 실행된다는 증거**

- 전체 검사(`ci.yml`)의 작업마다 시험 결과를 JUnit XML로 남깁니다. 서버 여덟 묶음, 엔진 세 묶음, 이상 탐지, 영역 제안, Linux 라인, Windows 라인입니다. 올리는 것은 이 파일뿐이고 7일 뒤에 없어집니다.
- 마지막 작업 “every test ran in some lane”이 결과를 합칩니다. 통과, 실패, 예상한 실패가 한 작업에라도 있으면 실행된 것입니다. `run=False`인 예상한 실패는 실행되지 않은 것으로 셉니다.
- 다음 가운데 하나라도 있으면 실패합니다: 모든 작업이 건너뛴 시험, 결과 파일이 모자라는 작업, 어느 작업도 시험을 모으지 못한 파일, 사실이 아닌 목록의 줄.
- 일부러 돌리지 않는 시험은 `scripts/ci/skipped-everywhere.txt`에 까닭과 함께 한 줄씩 있습니다. 지금 110건입니다. 실행되기 시작했거나 없어진 시험의 줄이 남아 있어도 실패합니다. 서버 시험의 줄은 한 시험이 이 기계에서도 실제로 돌려 확인합니다. 라인 시험의 줄은 거기서는 이름이 있는지만 봅니다.
- `scripts/ci/nowhere.py`는 빠른 첫 확인으로 남았고, 그 답에 합친 결과가 증거라고 적습니다.

**합친 결과를 읽는 방법**

1. 작업 “every test ran in some lane”의 기록 끝이나 작업 요약을 봅니다. 마지막 줄이 “Every test ran in at least one lane or is on the list.”이면 됩니다.
2. “Results are missing”이 있으면 그 작업부터 고칩니다. 아래의 답이 틀릴 수 있습니다.
3. “Skipped in every lane”의 줄은 시험 이름과 건너뛴 까닭입니다. 어느 작업이 돌리게 하거나, 이름을 그대로 목록에 옮기고 까닭을 적습니다.
4. “are not true”의 줄은 목록에서 뺍니다.

파일로도 돌릴 수 있습니다: `python -m scripts.ci.outcomes 폴더`. 폴더 안에는 받은 결과가 `outcomes-backend-1`과 같은 이름의 폴더로 있어야 합니다.

**빠른 검사가 돌릴 수 없을 만큼 많은 선택**

- 고른 서버 시험이 한 묶음에 18분(`suite.FAST_MINUTES`, `seconds.json`의 초로 셈함)을 넘으면 하나도 시작하지 않습니다. 작업 요약에 전체 검사가 결정한다고 적고 끝납니다. 25분에서 설치에 드는 시간을 뺀 값으로 정했습니다.
- 예: `store.py`가 바뀌면 475개 파일에 약 74분, `routes.py`는 약 19분이라 시작하지 않습니다. `duplicate_labels.py`는 약 5분이라 돌립니다.
- 그런 커밋은 같은 커밋에서 전체 검사가 성공해야 병합 검사를 통과합니다. 전체 검사가 없거나, 다른 커밋의 것이거나, 도는 중이거나, 실패·취소·건너뜀이면 통과하지 못하는 것을 한 시험이 확인합니다. GitHub에서 병합 검사를 필수로 정해 둔 설정은 저장소 파일이 아니라서 확인하지 못했습니다.
- 이전 앱의 수동 검사는 마지막으로 통과한 빠른 검사부터 바뀐 것만 봅니다. 시작하지 않은 검사를 통과로 세지 않도록 `related_checks.passed_fast_heads`를 고쳤습니다. 최근 10건만 봅니다(전에는 50건). 그 안에 없으면 `main`부터 비교하므로 더 고릅니다.

**건너뛰던 다섯 조합.** `test_a_fixture_of_a_conftest_is_followed`에서 돌리지 않을 다섯 조합은 이제 만들지 않습니다. 검토자의 `test_five_omitted_combinations`가 그 다섯을 돌립니다.

**남은 한계**

- 목록은 12월 23일의 GitHub 결과와 개발 서버의 결과로 만들었습니다. 엔진 작업에서도 건너뛰는 시험은 일부만 기록이 있어, 첫 합친 결과에서 더하거나 뺄 줄이 나올 수 있습니다.
- 본문에서 `pytest.xfail()`을 바로 부르는 시험은 예상한 실패로 셉니다. 결과 파일로는 구별할 수 없습니다.
- 회전 정보를 찾을 때, 옮겨진 사진의 옛 이름을 그사이 다른 사진이 쓰면 그 사진의 정보를 읽습니다. 픽셀 확인값을 채울 때는 파일 확인값으로 알아냅니다.
- 화면 시험(브라우저, vitest)은 합치지 않습니다.

**실행한 시험 (개발 서버)**

- `a1e84ea476`(공동 브랜치 `01bca85c4a`를 합친 것)에서 1,358건 통과, 3건 실패, 건너뜀 없음.
- 실패 1: 목록의 두 줄이 그사이 이름이 바뀐 라인 시험을 가리켰습니다. 목록을 고친 `b4bede1a09`에서 그 파일과 검토자의 여섯 번째 파일을 다시 돌려 30건이 모두 통과했습니다.
- 실패 2: `test_label_save_form_2026_12_29::test_a_function_that_kept_answers_rest_on_does_not_change_unnoticed`. 공동 브랜치에서 `store.ListedProject`와 `store.v2_dir`가 바뀌었는데 확인값이 그대로입니다. 두 파일은 공동 브랜치와 같고, 뜻이 바뀌었는지는 그 변경을 한 사람이 정해야 하므로 고치지 않았습니다.
- 실패 3: 전부터 있던 `test_source_ci_model_lanes`의 한 건(`@playwright/test`가 서버에 없음).
- **고치기 전 코드(`01bca85c4a`의 `duplicate_labels.py`, `nowhere.py`)에서:** 검토자의 네 경우와 새 경우 다섯 건이 실패합니다. 다섯 건 가운데 `test_the_name_that_a_moved_photo_left_can_be_another_photos`는 새 함수가 없어서 실패한 것입니다.
- 합치는 프로그램은 12월 23일의 GitHub 결과 파일 13,512건도 읽었습니다. 없어진 파일의 15건을 빼고 모두 알아보았습니다.
- **실행하지 않은 것:** 전체 시험, 바뀐 작업 파일(`ci.yml`, `ci-fast.yml`)의 GitHub 실행, Windows, 엔진 작업, 브라우저 시험.

## 일곱 번째 검토 뒤에 고친 것: Q58부터 Q62까지와 증거의 규칙

검토: `crosscheck-late-2026-12-30.md`의 “Seventh reading”. 검토자의 경우는 `backend/tests/test_crosscheck_late_seventh_2026_12_30.py`입니다. 위의 여섯 번째 부분 가운데 결과 파일(JUnit XML), 목록의 까닭, 다시 실행한 작업에 관한 내용은 이 부분이 대신합니다.

**규칙.** “모든 시험이 어디선가 실행되었다”는 시험 하나하나, 매개변수까지 나눈 경우 하나하나의 **본문**에 관한 말입니다. 본문이 시작된 것을 보이지 못하면 실행되지 않은 것으로 셉니다.

| 번호 | 잘못된 것 | 지금 하는 일 | 정한 곳 |
|---|---|---|---|
| Q58 | 모은 뒤에 뺀 경우는 결과 파일에 없어서 보이지 않았습니다. | 빼기 전에 모은 이름을 매개변수까지 모두 적고, 그 이름과 견줍니다. | `scripts/ci/record.py`, `outcomes.collected` |
| Q59 | 준비 단계의 예상한 실패를 실행된 것으로 셌습니다. | 시험 함수의 코드가 시작되었는지를 파이썬이 직접 알립니다(`sys.monitoring`). 준비 단계의 실패, 본문을 부르지 않는 장식도 실행되지 않은 것입니다. 본문 안의 예상한 실패는 실행된 것입니다. | `record.Record` |
| Q60 | 목록의 까닭을 아무도 확인하지 않았습니다. | 대괄호 안에 실제로 건너뛸 때 나오는 문구를 적고, 다르면 실패합니다. GPU를 숨기는 시험은 목록에서 뺐고 엔진 작업이 돌립니다. | `outcomes.join`, `skipped-everywhere.txt`, `suite.discover` |
| Q61 | 시험이 하나도 없는 결과 파일을 받아들였습니다. | 파일마다 시험의 결과가 있어야 합니다. 없으면 “Results are missing”입니다. | `outcomes.report` |
| Q62 | 옮겨진 사진의 옛 이름을 다른 사진이 쓰면 그 사진의 회전 정보를 읽었습니다. | 프로젝트 잠금 안에서 그 사진의 지금 위치를 읽고 거기 있는 파일의 회전 정보를 봅니다. 회전이 있으면 파일 확인값도 확인합니다. | `duplicate_labels._upright_hashes` |

**함께 정한 것**

- **시도:** 기록에 GitHub의 시도 번호가 있습니다. 합치는 작업의 시도보다 오래된 기록이 하나라도 있으면 실패합니다. 그래서 실패한 작업만 다시 실행하면 합친 결과는 통과하지 못합니다. 모든 작업을 다시 실행해야 합니다.
- **병합 검사:** 같은 커밋에서 가장 최근에 끝난 전체 검사가 결정합니다. 다시 시작한 실행은 다시 시작한 때로 셉니다. 취소한 실행은 끝난 것이 아니므로 건너뜁니다.
- **올리는 것:** 시험 이름, 결과, 본문이 시작되었는지, 건너뛴 까닭과 시도 번호뿐입니다. JUnit XML은 만들지 않습니다. 까닭은 첫 줄의 200자까지이고, 절대 경로가 나오면 거기서 끊고, 컴퓨터 이름은 지웁니다. 다른 것이 파일에 들어가면 `test_a_record_holds_four_fields_and_nothing_else`가 실패합니다.
- **공개하지 않는 파일의 예외:** `nowhere.py`에는 공개된 파일만 있습니다. 공개하지 않는 시험 파일의 예외는 그 파일 옆의 `test_<이름>.nowhere.json`에 있고, 같은 이름 규칙으로 함께 빠집니다. 없는 시험이나 없는 준비 함수를 가리키면 오류입니다.
- **병합을 막는 것:** 병합 검사는 결과를 보일 뿐입니다. 이를 필수로 하는 것은 저장소의 설정이고 소유자가 정합니다. 작업 파일만으로는 병합이 막힌다고 말할 수 없습니다. `CONTRIBUTING.md`와 빠른 검사의 문구를 그렇게 고쳤습니다.

**합친 결과가 실패하는 때**

1. 결과 파일이 모자라거나, 시험이 없거나, 이전 시도의 것일 때.
2. 어느 작업도 시험을 모으지 못한 파일이 있을 때.
3. 어느 작업도 본문을 시작하지 않은 시험이 목록에 없을 때. 본문 안에서 건너뛴 것도 실행되지 않은 것입니다.
4. 목록의 시험이 실행되었거나, 없어졌거나, 다른 문구로 건너뛸 때.

**증명하지 못하는 것**

- 본문이 시작되었다는 것은 끝까지 갔거나 옳은 것을 확인했다는 뜻이 아닙니다. 본문에서 바로 부른 `pytest.xfail()`도 실행된 것으로 셉니다.
- 처음부터 모이지 않은 시험은 모릅니다. 파일은 하나도 모이지 않으면 알리지만, 조건문 안에서만 정의되는 시험이나 줄어든 매개변수는 알지 못합니다.
- 까닭은 건너뛸 때의 문구와 견줄 뿐입니다. 그 문구가 옳은지, 손으로 돌린다고 적은 시험을 정말 돌렸는지는 확인하지 않습니다.
- 까닭과 매개변수 이름은 시험이 쓰는 글입니다. 경로와 컴퓨터 이름 말고는 걸러 내지 않으므로 거기에 비밀을 적으면 올라갑니다.
- Q62: 제품 밖에서 바꾼 파일에 회전 정보가 없으면 확인값을 다시 셈하지 않고 “회전 없음”으로 받아들입니다. 모든 파일을 다시 읽어야 알 수 있습니다.
- 목록의 라인 시험 문구는 소스와 12월 23일의 GitHub 결과에서 옮겼습니다. 엔진 작업의 문구는 개발 서버에서 엔진 자리에 다른 파이썬을 넣어 얻었습니다. 첫 실행에서 고칠 줄이 나올 수 있습니다.
- 화면 시험(브라우저, vitest)은 합치지 않습니다.

**검토자의 파일에서 바꾼 것.** 여섯 실패 표시를 뗐습니다. 도우미 `run`이 새 기록을 `outcomes` 폴더에 쓰고 JUnit XML은 따로 둡니다. 그 XML을 보는 두 경우에 `xml = root / "junit.xml"` 한 줄씩을 넣었습니다. `test_real_fast_selection`의 마지막 확인은 반대로 바꾸었습니다. 나중의 실패 옆에 있는 성공을 받아들이던 이전 규칙을 적은 줄이고, 이제는 가장 최근 실행이 결정하기 때문입니다.

**재어 본 시간 (Q62).** 개발 서버, 확인값이 있는 64×64 사진 10,000장: 회전 정보를 보는 데 이전 0.1초, 지금 3.2초입니다. 100,000장이면 약 32초로 추정합니다. 프로젝트마다 한 번이고, 잠금은 사진 한 장마다 잡았다 놓습니다.

**실행한 시험 (개발 서버)**

- `2b0ce8c7d3`(공동 브랜치 `847b6f0b92`와 검토자의 `d54929d662`를 합친 것)에서 790건 통과, 4건 실패, 3건 건너뜀, 예상한 실패 없음. 건너뛴 3건은 GPU가 필요한 `test_getitune_cuda`의 경우입니다.
- 실패 1: 새 경우 `test_a_record_of_an_earlier_attempt_is_told`의 준비가 틀렸습니다. 고친 `f5916dc3e6`에서 그 파일의 34건이 모두 통과했습니다.
- 그 수정으로 시험이 시도 번호를 읽게 되어 `test_every_test_runs_in_some_lane`이 한 번 실패했습니다. 그 변수를 `nowhere.ORDINARY`에 적었고, 이 줄이 있는 커밋에서 그 파일의 18건이 모두 통과했습니다.
- 실패 2: `test_upgrade_first_start_2026_12_23::test_no_file_leaves_an_output_folder_before_the_new_release_starts`. 세 번 모두 실패했고, `duplicate_labels.py`를 공동 브랜치의 것으로 되돌려도 실패합니다. 이 수정의 제품 코드는 그 파일뿐이므로 공동 브랜치에 이미 있던 것입니다. 고치지 않았습니다.
- 실패 3: `test_label_save_form_2026_12_29`의 한 건. 여섯 번째 때와 같습니다.
- 실패 4: `test_source_ci_model_lanes`의 한 건(`@playwright/test`가 서버에 없음). 전과 같습니다.
- **고치기 전 코드에서:** 병합 검사의 이전 규칙은 새 경우 가운데 나중의 실행이 실패한 다섯 조합을 모두 통과시켰습니다. 시도, 기록의 내용, 예외 파일의 경우는 새 기능을 보는 것이라 이전 코드에서 돌리지 않았습니다.
- **실행하지 않은 것:** 전체 시험, 바뀐 `ci.yml`의 GitHub 실행, Windows에서의 기록, 실제 엔진 작업, 브라우저 시험.

## 여덟 번째 검토 뒤에 고친 것: Q63부터 Q67까지

검토: `crosscheck-late-2026-12-30.md`의 “Eighth reading”. 검토자의 경우는 `backend/tests/test_crosscheck_late_eighth_2026_12_31.py`이고, 실패 표시만 뗐습니다. 위의 일곱 번째 부분에서 취소한 실행을 건너뛴다는 것과 까닭을 " / "로 이어 견준다는 것은 이 부분이 대신합니다. 고친 커밋은 `03e7c3b8de`입니다.

| 정한 것 | 지키는 곳 | 하는 일 |
|---|---|---|
| **1. 이름은 하나뿐이다 (Q63)** | `record.refuse_doubled`를 `backend/conftest.py`와 `integrations/tests/conftest.py`가 부릅니다. `record.Record`, `outcomes.report` | 매개변수가 다른 두 시험의 이름이 같으면 시험을 모을 때 끝내고 둘을 말합니다. 기록에도 `doubled`로 남아 합친 결과가 실패합니다. 다른 작업의 통과나 목록으로 덮을 수 없습니다. 같은 시험을 두 번 고른 것은 한 시험입니다. |
| **2. 시작은 시험 자신의 본문만 말한다 (Q64)** | `record.body` | 시험의 `def`에서 나온 코드인지를 이름의 전체 경로와 파일로 확인합니다. 가져온 시험은 정의한 곳까지, 물려받은 시험은 그 클래스까지 따라갑니다. 찾지 못하면 `entered="unknown"`이고 “its own function cannot be identified”로 알립니다. 감싼 함수가 실제로 본문을 불렀더라도 같습니다. |
| **3. 가장 나중에 시작한 실행이 결정한다 (Q66)** | `related_checks.gate_decision` | 끝나지 않았으면 기다리고, 취소와 실패는 거절합니다. 이전 성공은 세지 않습니다. 문장은 `Waiting`, `Refused`, `Passed` 가운데 하나로 시작하고 실행 번호, 시도, 시작한 때, 까닭을 적습니다. |
| **4. 절대 경로는 한 부분도 나가지 않는다 (Q65)** | `record.public`: 기록의 까닭, pytest의 출력(`record.Public`), 묶음의 기록(`suite.run`) | 경로에는 어떤 글자든 올 수 있어 끝을 알 수 없으므로, 경로가 시작하는 곳에서 그 줄을 끊습니다. 빈칸, 한글, `/`와 `\`, 드라이브, 공유 폴더, `file:`을 시험합니다. |
| **5. 까닭은 하나씩 견준다 (Q67)** | `outcomes.known`, `outcomes.join`, `skipped-everywhere.txt` | 대괄호 한 줄이 까닭 하나입니다. 작업마다 다르면 줄을 나란히 적습니다. 이어 붙인 한 문장은 두 까닭을 대신하지 못합니다. |

**다음 GitHub 실행에서 확인할 것**

1. 어느 작업에도 “two collected tests have one name”이 없고, 마지막 작업에 “Two collected tests have one name, so neither is proven”이 없습니다.
2. 마지막 작업의 작업별 줄에 `not provable`이라는 수가 없고 “its own function cannot be identified”가 없습니다.
3. 같은 커밋에서 병합 검사를 돌리면 실행 중에는 “Waiting: run …, attempt …, started …, is the newest full regression on …, and it is not finished”, 성공한 뒤에는 “Passed: run …, and it succeeded”가 나옵니다.
4. 파이썬 시험 단계와 마지막 작업의 출력, 받은 `outcomes-*` 파일에서 `/home/runner`, `/opt/hostedtoolcache`, `D:\a\`를 찾으면 없습니다. 경로가 있던 자리에는 `<path>`가 있습니다. GitHub가 단계의 머리에 적는 명령과 환경은 시험의 출력이 아니어서 그대로 나옵니다.
5. 마지막 작업에 “109 on the list of what no lane runs”와 “Every test ran in at least one lane or is on the list.”가 있고 “it says”로 시작하는 까닭이 없습니다.

**규칙 3을 실제로 쓸 수 있는가.** 쓸 수 없다고 볼 근거를 찾지 못했습니다. 지난주에 몇 번 기다리거나 거절했을지는 셈하지 못했습니다. 이 기계에 있는 실행 목록은 12월 29일 20:55부터 30일 16:57(UTC)까지의 282건뿐이고 어느 작업 파일의 실행인지 적혀 있지 않습니다. 비용은 분명합니다. 성공한 커밋에서 전체 검사를 다시 시작하면 그것이 끝날 때까지 병합 검사가 통과하지 않고, 취소하면 새로 한 번 돌려야 합니다.

**실제 시험에 미치는 영향.** 서버 시험 약 27,800건을 모두 모아 보았습니다. 이름이 같은 두 시험도, 본문을 찾지 못하는 시험도 없었습니다. 라인 시험은 개발 서버에 필요한 패키지가 없어 275건만 모였습니다. 나머지는 GitHub 실행이 보입니다.

**남은 한계**

- 시험의 이름은 공개된 소스에 적힌 그대로 둡니다. 약 500건의 매개변수에 `/login`, `/old/place/v2/`처럼 경로로 보이는 글이 있습니다. 실행한 기계의 폴더가 이름에 들어 있으면 그 부분은 지우고 짧은 확인값을 붙입니다.
- 제품 서버의 주소(`/api/…`)와 `http` 주소는 경로로 보지 않고 남깁니다. 그 밖의 `/…`는 주소라도 끊으므로 실패 기록에서 줄의 뒷부분이 없어질 수 있습니다. 자세한 것은 개발 서버에서 다시 돌려 봅니다.
- 글자에 바로 붙은 경로(`폴더/home/…`)는 상대 경로와 구별되지 않습니다. 이 실행의 작업 폴더, 홈, 임시 폴더, 파이썬 폴더는 그렇게 붙어 있어도 찾습니다.
- 시험 단계가 아닌 것(설치, 화면 시험, Windows 서비스 스크립트)의 출력과, 라인 시험에서 pytest를 거치지 않고 오류 출력에 바로 쓴 글은 거르지 않습니다.
- 조건문 안에서만 정의되는 시험처럼 처음부터 모이지 않은 것은 여전히 모릅니다.

**실행한 시험 (개발 서버)**

- `ef9748ddf0`에서 572건 통과, 실패·예상한 실패·건너뜀 없음. 검토자의 여섯 파일(처음, 넷째부터 여덟째까지)과 이 보고서의 시험 파일, 저장소 점검을 포함합니다.
- 그 앞의 실행에서 새 경우 하나가 실패했습니다. 실패 기록에 소스 줄이 그대로 나오는데 그 줄에 찾는 폴더 이름이 적혀 있었습니다. 경우를 고쳤습니다. `test_source_ci_model_lanes`의 한 건(`@playwright/test`가 서버에 없음)은 전과 같이 실패합니다.
- 그 뒤에 바꾼 것은 작업 파일 세 개(`ci-fast.yml`, `line-windows.yml`, 병합 검사의 주석), 그것을 보는 경우 하나와 이 문서입니다.
- 바꾼 기대: 취소했거나 실행 중인 새 실행 옆의 이전 성공을 받아들이던 두 경우와, 같은 것을 적은 `test_source_ci_model_lanes`의 한 줄.
- **실행하지 않은 것:** 전체 시험, 바뀐 작업 파일의 GitHub 실행, Windows, 엔진 작업, 브라우저 시험.

**규칙 4를 다듬은 것** (위의 4번 줄과, 다음 실행에서 `<path>`만 보인다는 설명을 이 부분이 대신합니다)

- 바뀐 것: 이 실행의 폴더는 맡은 일의 이름 `<work>`, `<home>`, `<tmp>`, `<python>`으로 바꾸고 그 뒤를 계속 씁니다. 가장 긴 폴더부터 찾습니다. `..`로 그 폴더를 벗어나는 경로와 그 밖의 절대 경로는 전처럼 거기서 줄을 끊습니다. 기록, 합친 결과, pytest의 출력이 같은 `record.public`을 씁니다.
- GitHub의 줄은 이제 이렇게 보입니다: `assert [('drift', '<tmp>/t/second')] == [('copy', '<tmp>/t/second'), 3]`. 전에는 `assert [('drift', '<path>`에서 끝났습니다. Windows 작업의 시험 폴더(`C:\ProgramData\…`)는 이 넷에 들지 않아 여전히 끊깁니다.
- 수: 개발 서버의 `99314f0b21`에서 정해진 여섯 파일 378건 통과, 실패·건너뜀·예상한 실패 없음. 그 뒤에는 이 줄만 더했습니다. GitHub와 Windows에서는 아직 돌리지 않았습니다.

## 아홉 번째 검토 뒤에 고친 것: Q68부터 Q75까지

검토: `crosscheck-late-2026-12-30.md`의 “Ninth reading”. 검토자의 경우는 `backend/tests/test_crosscheck_late_ninth_2026_12_31.py`이고, 고쳐서 통과한 표시 아홉 개만 뗐습니다. 하나(Q71의 경로)는 남습니다. 고친 커밋은 `40015cd3bb`입니다.

| 정한 것 | 지키는 곳 | 하는 일 |
|---|---|---|
| **1. 이름은 모을 때 한 번 정한다 (Q75)** | `record.Record.names` | 시험을 모을 때 공개 이름을 정해 두고 그 시험의 모든 줄에 그대로 씁니다. 시험이 도는 동안 바꾼 폴더, 기계 이름, 계정은 이름에 영향을 주지 않습니다. |
| **2. 매개변수의 경계를 남긴다 (Q68)** | 기록의 새 칸 `ids`, `outcomes.ambiguous` | 기록에 매개변수 이름의 목록이 들어갑니다. 한 이름이 두 작업에서 다른 목록을 뜻하면 어느 쪽도 인정하지 않고, “One name stands for different parameters in two lanes” 아래에 이름과 두 목록과 작업을 적습니다. 목록 파일로 덮을 수 없습니다. |
| **3. 돌린 함수는 모은 파일의 것이어야 한다 (Q69)** | `record.body`, `record._imported` | 파일 이름이 아니라 전체 경로를 견줍니다. 예외는 하나입니다. 모은 파일에 그 이름의 `def`가 없고, `from … import …`가 바로 그 함수를 그 이름으로 가져온 경우입니다. 나머지는 `unknown`입니다. 다른 파일의 클래스에서 물려받은 시험도 그렇습니다. |
| **4. 역할 이름 뒤의 `..` (Q72)** | `record._roles` | 뒤의 어디에든 `..` 칸이 있으면 빈칸이 있어도 역할 이름 자리에서 줄을 끊습니다. |
| **5. 계정과 기계 이름 (Q70)** | `record._nobody` | 온전한 낱말일 때 `<user>`와 `<host>`로 바꿉니다. 역할 이름 뒤, 실패 기록, 건너뛴 까닭에서도 같습니다. 세 글자보다 짧은 이름은 그대로 둡니다. |
| **6. 매개변수 이름은 소스의 글이다 (Q71)** | `record._stable` | 기계 이름은 `<host>`로 바꿉니다. 모을 때 거절하는 것은 켜지 않았습니다(아래의 수). |
| **7. 병합 검사 (Q73, Q74)** | `related_checks.full_regression_runs`, `gate_decision` | 한 쪽(50건)이 가득 차면 다음 쪽을 읽습니다. `HISTORY_PAGES`(10쪽, 500건)까지 가득 차면 그 까닭으로 거절합니다. 시작한 때를 모르는 실행은 `created`라고 적습니다. |
| **8. pytest의 바탕 폴더** | `record.BASES` | `--basetemp`로 준 폴더와 그것이 가리키는 폴더만 `<tmp>`입니다. 그 위의 폴더와 옆의 폴더는 전처럼 `<path>`에서 끊깁니다. |
| **빠른 확인** | `nowhere._given` | 같은 시험 파일이 스스로 정하는 변수는 작업에 요구하는 것으로 보지 않습니다. 두 방법 가운데 이쪽이 작고, 다음 파일에도 다시 적을 것이 없습니다. 파일이 정하지 않는 변수는 전처럼 알립니다. |

**The recorder protects the account name and the host name of the run and the folders of the run. It does not promise anything for other values that a test prints.** 기록 도구는 이 실행의 계정 이름, 기계 이름, 폴더만 지킵니다. 시험이 출력하는 다른 값에 대해서는 아무것도 약속하지 않습니다.

매개변수 이름 안의 계정은 바꾸지 않습니다. GitHub의 계정은 작업마다 다르고(`runner`처럼 흔한 낱말입니다), 바꾸면 한 시험의 이름이 작업마다 달라집니다. 지금 모이는 이름에는 하나도 없습니다.

**규칙 6의 수.** 역할 이름으로 바꾼 뒤에도 절대 경로로 읽히는 이름은 서버 시험 28,102건 가운데 602건, 파일 48개입니다. 열 건보다 많으므로 거절을 켜지 않았습니다. 기계 이름이 든 것은 0건, 라인 시험 275건 가운데서는 0건입니다. 목록을 읽어 보니 제품의 주소(`/login`), 지어낸 경로, 경로로 잘못 읽힌 줄바꿈과 글자 표기였고, 개발 서버의 실제 폴더는 찾지 못했습니다. 그래서 환경에서 읽은 바깥 경로를 이름에 넣는 시험은 여전히 그 경로를 공개합니다. 검토자의 `test_runtime_parameter_in_record_and_summary`가 이것을 보이며 표시를 그대로 둡니다. 파일별 수(`test_`와 `.py`는 뺌): `acceptance_guards_2026_12_30` 255, `joined_outcomes_2026_12_30` 90, `held_passes_answers_2026_12_30` 41, `crosscheck_guard_2026_12_22` 29, `late_requests_second_2026_12_30` 22, `local_web_app` 17, `v2_hardening_contract` 14, `evaluation_after_a_move_2026_12_25` 12, `label_format_audit_2026_12_19` 10, `pass_line_for_several_kinds_2026_12_29` 8, `queue_scale_2026_12_29` 7, `crosscheck_comparison_2026_12_30` 6, `v2_model_kinds` 6, `backup_while_writing_2026_12_24` 6, `journey_notices_2026_12_30` 6, `review_claude_allowed_folders_2026_12_22` 5, `one_damaged_record_2026_12_29` 4, `crosscheck_life_2026_12_30` 4, `operations_criterion` 4, `release_lock_records` 3, `review_claude_astra_fix_2026_12_22` 3, `numeric_preparation` 3, `assistant_local_provider` 3, `release_gate` 3, `team_restore_receipts` 3, `assistant_commit` 3, `held_numbers_2026_12_30` 3, `acceptance_outbound` 3, `label_twins_2026_12_25` 2, `acceptance_service_sandbox` 2, `label_names_2026_12_25` 2, `evaluation_training_provenance` 2, `stateless_graph_2026_12_23` 2, `scale_acceptance` 2, `source_coco_relative_paths` 2, `training_memory_2026_12_27` 2, `factory_security` 1, `service_s3_01_archive` 1, `flow_batch_cli` 1, `studio_cli` 1, `acceptance_input` 1, `evaluation_recovery` 1, `v2_training_failures` 1, `repository_checks` 1, `server_certificate` 1, `visa_benchmark_inputs` 1, 공개하지 않는 파일 2개에 3.

**규칙 3의 수.** 바꾼 뒤 서버 시험 28,102건 가운데 `unknown`은 0건입니다. 다른 파일에서 정의한 함수를 돌리는 것은 14건이고 모두 `test_service_integrity.py`가 이름으로 가져온 것입니다. 이 14건은 모두 통과했고 본문에 들어간 것으로 기록되었습니다.

**다음 GitHub 실행에서 확인할 것**

1. Q75: 마지막 작업의 “Not run in any lane…” 아래에 `backend/tests/test_joined_outcomes_2026_12_30.py::test_a_folder_of_this_run_becomes_its_role_and_the_line_goes_on[`로 시작하는 줄이 없습니다. 전에는 `[collected, and then deselected or never started]`가 여섯 줄, `[passed before its body]`가 여섯 줄이었습니다. 끝줄은 “Every test ran in at least one lane or is on the list.”입니다.
2. “One name stands for different parameters in two lanes”가 없습니다.
3. 작업별 줄에 `not provable`과 `ambiguous`가 없습니다.
4. Windows 작업의 시험 폴더가 `<tmp>\…`로 보이고 `ProgramData`는 보이지 않습니다. 단계의 머리에 적히는 명령은 예외입니다.

### 병합한 커밋의 GitHub 실행이 보인 목록

모든 작업이 결과를 남긴 첫 실행이 어느 작업도 돌리지 않는 시험 40건을 말했습니다. 목록 파일에는 아무것도 더하지 않았습니다.

| 시험 | 고친 것 |
|---|---|
| `test_published_evaluations.py` 23건 | 여덟 `backend` 작업이 pytest 앞에서 `scripts/acceptance/published_version`에 적힌 커밋 하나만 받습니다. 받지 못하면 그 단계가 실패하므로 조용히 건너뛰지 않습니다. 로그인하지 않은 새 저장소에서 그 커밋 하나를 받을 수 있는 것을 확인했습니다. |
| `test_assistant_approval_door_2026_12_24.py` 11건 | 돌 수 없는 조합을 만들지 않습니다. 없어진 이름은 11건이고 나머지 이름은 글자까지 같습니다. |
| `test_acceptance_old_python_2026_12_30.py` 3건 | 같은 작업에 Python 3.10을 두는 단계 하나를 더했습니다. 시험이 쓰는 파이썬은 3.13 그대로입니다. 어느 조각이 이 파일을 맡는지는 파일 무게에 따라 바뀌므로 여덟 조각 모두에 있습니다. |
| `test_compare_readings.py` 3건 | 이 작업의 일이 아닙니다. 다른 가지에서 고칩니다. |

두 단계가 빠지거나 실패를 삼키게 바뀌면 `test_the_backend_lane_has_what_its_tests_would_skip_for`가 실패합니다. GitHub에서는 아직 돌리지 않았습니다. 다음 실행의 “Not run in any lane…” 아래에 이 세 파일이 없어야 합니다.

### 실행한 시험 (개발 서버)

- `a151a337ac`: 623건 통과, 예상한 실패 1건(위의 Q71 경로), 실패 1건. 검토자의 일곱 파일, 이 보고서의 시험 파일 둘, 네 가지 지킴이 시험, 모든 시험에 작업이 있는지, 저장소 점검, `test_service_integrity`를 포함합니다. 실패는 전과 같은 `test_source_ci_model_lanes`의 한 건(`@playwright/test`가 서버에 없음)입니다. 이 실행의 기록을 합치면 풀리지 않은 이름이 0건입니다. Q75의 열두 이름도 없습니다.
- GitHub 목록을 고친 뒤: 336건 통과, 실패와 건너뜀 없음. 위의 세 파일 가운데 앞의 23건과 뒤의 3건도 모두 돌았습니다.
- 되돌려 보기: 고친 것 열셋을 하나씩 되돌리면 모두 실패합니다. 검토자의 경우가 없는 것은 `test_the_base_folder_of_pytest…`(바탕 폴더), `test_the_gate_reads_the_whole_history…`(읽는 한도), `test_a_file_of_the_same_name_elsewhere…`(가져온 시험), `test_every_test_runs_in_some_lane`(빠른 확인)이 잡습니다.
- 모으기: 서버 시험 28,102건이 이름 거절 없이 끝까지 모였습니다.
- **실행하지 않은 것:** 전체 시험, 바뀐 작업 파일의 GitHub 실행, Windows, 엔진 작업, 브라우저 시험. 라인 시험은 `pymodbus`가 개발 서버에 없어 275건만 모였고 돌리지 않았습니다.

### What these checks do not prove

The record says that the code of a test started, not that it checked anything. The recorder cannot see through a wrapper that hides its test: such a test is `unknown`, also when the wrapper did call it. It does not know two parameters apart that have the same ids and other values. It protects the account name, the host name and the folders of the run, and no other value that a test prints or puts into a parameter id. An outside path in an id stays, and so does the rest of a neighbouring folder whose name continues a folder of the run after a space. Steps that are not Python tests are outside of it: installing, browser tests, service scripts, and the head that GitHub prints above each step. The direct integration commands on Windows have no second filter, so what a test writes past pytest is public there as it is. A further reading checks the repairs and the hosted run. A new synthetic class is added to this list, unless it shows a real test of this repository credited wrongly or real machine text in public output.

The list still excuses 109 tests, which no hosted lane runs. By what they lack:

| What they lack | Tests |
|---|---:|
| A line device, a simulator of one, or the cross-check environment for the protocols (GenTL 11, video stream 11, `pymcprotocol` 7, `pyXGTClient` 3, `pylogix` 2, `ab_server` 2, `pycomm3` 1, the environment itself 1) | 38 |
| A Codex installation, the development server, wheels or a company key (Codex 5 + 2 + 1, development server 5, pinned installation 4, `MODU_WHEELS` 2, key 1) | 20 |
| Weights or an optional engine (SAM2 and Grounding DINO 4, OpenVINO 4 + 2 + 1 + 1, DINOv3 2 + 2 + 1, OCR 2 + 1, YOLO 1 + 1, ResNet18 1, SAM cold start 1, restoration 1, oriented boxes 1) | 26 |
| Photos or a package of a real site | 11 |
| A GPU (CUDA 3 + 1, Metal 1) | 5 |
| Another system (macOS files 2 + 1 + 1, Windows file sharing 2, a file system that ignores letter case 1) | 7 |
| An hour each: a full disk | 2 |
