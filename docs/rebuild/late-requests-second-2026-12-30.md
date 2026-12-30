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
- 바뀐 `conftest.py`가 그 아래의 시험을 모두 고르지는 않습니다. 이름이나 경로로 가리키는 시험만 고릅니다.

**실행한 시험 (개발 서버, `eb0ca8ff88`: 이 수정에 공동 브랜치 `6c7b8e26c4`를 합친 것)**

- 610건 통과, 8건 건너뜀, 2건 실패. 건너뛴 8건은 같은 내용을 되풀이하는 조합입니다.
- 실패 1: `test_upgrade_changes_2026_12_23::test_every_table_and_store_of_the_product_is_placed`. 판정 기록의 새 표 `notice_pass_due`가 `upgrade_changes.LEFT`에 없습니다. 이 수정 전부터 있던 실패이고 고치지 않았습니다.
- 실패 2: `test_source_ci_model_lanes::test_public_collection_excludes_existing_authentic_weight_qualifications`. 개발 서버의 작업 폴더에 `@playwright/test`가 없어 목록을 만들지 못합니다.
- **고치기 전 코드(`e40e63c8ea`의 다섯 파일)에서:** 검토자의 네 경우와 새 경우 34건이 실패합니다. 그 가운데 4건은 새 함수가 없어서 실패한 것입니다. 고르지 않아야 하는 경우들은 두 코드에서 모두 통과합니다. `test_evidence_in_the_settings…[detection]`은 이전 코드에서도 통과하므로 그 수정을 보이는 것은 `[classification]`뿐입니다.
- **실행하지 않은 것:** 전체 시험, GitHub의 시험 기계, 브라우저 시험, 저장 전체의 시간. `run_backend_tests.sh`는 가짜 파이썬으로 파일 목록만 확인했고, 이전 스크립트에서의 실패는 확인하지 않았습니다.
