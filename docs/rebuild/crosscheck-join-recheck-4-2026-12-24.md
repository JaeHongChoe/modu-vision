not fit — 미해결 중대 9건, 경미 2건

검토 대상은 `d07536ddf..1a6145b02`입니다. 기존 검토 파일이 양쪽 이력에 추가돼 병합할 때 대상 파일을 그대로 채택했습니다. 병합 커밋 `c8431671b`의 전체 트리와 `1a6145b02`의 차이는 없습니다.

## 이전 지적과 추가 규칙

| 항목 | 판정 | 확인한 순서와 근거 |
|---|---|---|
| J3-1 | 일부 수정 | 불합격 이력 중 숫자·문자·목록·null은 불합격을 지우지 않습니다. 삭제된 불합격을 끝내는 다음 판정의 차수 검사에는 빈틈이 있습니다(J4-1). |
| J3-2 | 일부 수정 | 한 행 또는 전부 삭제, 의견 변경, 저장한 대조값 삭제 후 재시작하면 불합격을 복구합니다. 실행 중 다음 대조 전까지는 J4-7이 남습니다. |
| J3-3 | 일부 수정 | 마지막 판정의 차수가 문자열 1·01, 실수 1.0, 참, 0, −1, null이면 두 설정에서 재검입니다. 2의 80제곱은 양의 JSON 정수이며 이중 확인을 켜면 해당 차수의 동의가 없어 재검, 끄면 합격입니다. 다른 판정을 뒷받침하는 값과 종류 누락은 J4-1·J4-10·J4-11에 남습니다. |
| J3-4 | 수정 | 탭, 줄 바꿈, 줄 바꿈 없는 공백, 전각 공백은 두 판독기 모두 빈 이름으로 봅니다. U+200B는 두 판독기 모두 공백으로 보지 않습니다. 이중 확인을 켜면 기존 동의의 이름이 달라 재검입니다. |
| J3-5 | 일부 수정 | 키·설정이 빠지거나 설정이 목록·수·null·깨진 JSON 문자열이면 표본 제외와 재검이 일치했습니다. 집계 필수 키와 빈 모델 이름은 J4-4·5에 남습니다. |
| J3-6 | 수정 | 빈 객체, 소유자가 배열·숫자·null인 배정은 다른 사람이 맡을 수 있고 목록·요약은 200입니다. |
| J3-7 | 수정 | 구버전 다운로드 사본이 불합격 폴더에 있던 경우를 다시 확인했습니다. |
| J3-8 | 수정 | 폴더를 모르는 구버전 다운로드 영수증으로 사본을 합격 폴더에 들이지 않습니다. |
| J3-9 | 미수정, 집계 제외 | 오늘 화면의 두 페이지 사이에 프로젝트가 멈추는 경우입니다. 후속 작업 대상으로 엄격한 예상 실패를 유지했습니다. |
| J3-10 | 일부 수정 | 만료된 배정과 잘못된 소유자는 풀립니다. 만료 시각 자체를 계산할 수 없는 경우는 J4-8입니다. |
| J3-11 | 일부 수정 | 작성자가 없는 단일 항목·중간의 숫자·빈 이력은 두 설정에서 원장·사진·보고서·합계·검색 모두 재검입니다. 보관한 검사 원본과 일치하면 이력을 복구하고, 삭제됐거나 나중의 불합격과 다른 옛 검사 파일이면 합격이 되지 않습니다. 읽지 못했다고 표시한 객체와 판정 시각은 J4-2·6에 남습니다. |
| J3-12 | 수정 | 빈 객체와 키·설정이 모두 빠진 객체는 처음에는 재판정 대상입니다. 사람이 다시 판정하면 두 번째 확인 목록과 건수에 한 건이 생기며 동의 후 사라집니다. 불합격도 확인했습니다. 구버전의 정상·철회·미배정 형태를 재시작 전후로 대조했습니다. |
| J3-13 | 일부 수정 | 파일 읽기 불가·폴더 접근 불가·파일 자리에 폴더인 경우, 이전 재검을 원장에서 찾아 새 검사와 라인에 반영합니다. 실제 누락은 조용히 건너뜁니다. 닫힌 폴더의 재검 복귀는 대기 후 처리됩니다. 원장에 저장한 합격이 현재 보류된 경우는 J4-3입니다. |
| J3-14 | 수정 | 원장 행 삭제·손상, 이력 단축, 이전 원장 복원 전후에 사람이 확인한 표시를 대조했습니다. 자동 저장과 사람의 저장 구분은 아래 표에 적었습니다. |
| J3-15 | 일부 수정 | 파일 잠금·사용 중·디스크 가득 참·프로젝트 상태 요약 오류는 일시적인 요약 불가로 표시됩니다. 개별 검사 요약의 오류는 J4-9입니다. |
| J3-16 | 수정 | 파일을 비우지 않고 덮는 순서와 비운 사이 열리는 순서를 분리합니다. 실행 중 같은 파일 덮어쓰기와 쓰기 도중 대조가 끝나는 경우는 J2-5로 집계하지 않았습니다. |
| R7-4 ① | 일부 수정, 원장 손상 시 제한 | 설정을 못 읽거나 첫 작업·대조에서 실패해도 합격 사본이 빠지고 기존 수신자에게 재검을 알립니다. 두 검사에 대한 통지와 반복 실패도 대조했습니다. 원장 자체가 손상되면 주소와 발송 이력도 읽지 못하므로 원장 복구 뒤에 정정합니다. |
| R7-4 ② | 수정 | 한 회 안에 다시 열리면 이동하지 않고, 계속 열리지 않으면 재검으로 옮기고 알립니다. 파일 복구 후 합격이 다시 서는 경우를 확인했습니다. |
| R7-4 ③ | 수정 | 시작 시점과 실행 중의 대조 실패·결정 원장 손상·목록 파일 오류를 나눠 오늘, 프로젝트 목록, 다른 프로젝트의 운영 상태 응답을 확인했습니다. |

## 새로 확인한 차이

위치는 `backend/api/v2/` 기준입니다. 시험은 별도 표기가 없으면 `backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py`의 `test_` 뒤 이름입니다.

| 번호·영향 | 위치 | 순서와 결과 | 최소 수정 | 시험 |
|---|---|---|---|---|
| J4-1 중대 | `carried.py:392–399,451–470`, `opinions.py:133–147` | 같은 사진의 첫 검사를 불합격 후 삭제합니다. 셋째 검사에 다른 사람이 준 합격은 재검입니다. 최초 불합격자가 둘째 검사에 합격을 주면 셋째도 합격입니다. 둘째 원장의 해당 차수만 −1로 바꾸면 둘째는 재검인데 셋째 원장과 사진은 여전히 합격입니다. | 삭제 전후의 의견을 모을 때, 불합격을 끝낼 합격의 서명과 차수를 해당 항목에서 먼저 검증합니다. | `deleted_reject_and_a_later_good_without_a_revision` |
| J4-2 중대 | `decision_records.py:693,915–917,963–976` | 두 사람이 합격한 이력 앞에 `{"event":"unreadable"}`을 둡니다. 원장·사진·판정 검색은 재검입니다. 이중 확인을 켜도 하루 합격은 1입니다. 끄면 검사 합계·추이·사진 합격 필터도 1입니다. | 객체 여부에 더해 파이썬이 읽지 못했다고 표시한 항목을 SQL에서도 제외합니다. | `a_marked_entry_beside_a_readable_decision` |
| J4-3 중대, 자동 합격 경로 | `inspection_evidence.py:195–208` | 이전 합격의 작성자가 비어 원장에서는 재검입니다. 검사 파일 자리에 폴더가 있고 모델이 합격을 주면, 이름을 바꾼 같은 사진과 이전 이름의 다른 사진, 무관한 사진 모두 합격합니다. 앞의 두 장이 재검이어야 합니다. | 원장의 저장값이 합격이어도 현재 보류된 기록인지 확인한 다음 건너뜁니다. | `what_the_ledger_holds_when_the_file_is_closed` |
| J4-4 중대 | `field_evidence.py:444–475`, `decision_records.py:927–933` | 두 사람이 합격한 배정에서 `stream`, `bundle`, `group`, `excluded`, `wouldPass`를 하나씩 뺍니다. 다섯 경우 모두 표본을 셀 수 없는데 이중 확인을 켜거나 꺼도 원장·사진·검색·합계는 합격입니다. | 배정을 읽는 파이썬과 SQL에 집계 필수 키의 존재 조건을 함께 넣습니다. 값이 null일 수 있는 키는 존재 여부를 따로 봅니다. | `missing_value_used_by_the_sample` 5건 |
| J4-5 중대 | `field_evidence.py:410–415,444–458` | 배정의 키가 `[""]`이면 어떤 모델의 표본인지 알 수 없는데 두 설정 모두 합격 1건입니다. | 모델 이름이 공백을 제외하고 한 글자 이상인지를 양쪽에서 확인합니다. | `config_holds_a_model_but_no_key_in_it_names_one` |
| J4-6 중대 | `decision_records.py:936–947,969–970`, `review_claims.py:147–152` | 판정 시각을 해석할 수 없는 문자열로 바꿉니다. 이중 확인을 켜면 시각 대조에서 재검이지만 끄면 빈 문자열만 걸러 합격입니다. | 판정 시각을 해석할 수 있는지 이중 확인과 독립적으로 확인합니다. SQL에서 확실하지 않은 후보는 같은 판독 함수를 통과시킵니다. | `bad_time_with_no_clock_value` |
| J4-7 중대, 대조 시점에 관한 결정 필요 | `carried.py:431–440,451–455,2418,2672–2678` | 삭제한 불합격의 색인 행을 지우거나 의견을 7로 바꿉니다. 원장에 불합격이 있는데 다른 사람의 다음 합격이 그대로 서고, 다시 시작하면 재검입니다. 실제 서버 반복 처리 3회 뒤에도 통지는 합격 한 건이고, 재시작 뒤 재검 정정이 한 번 도착합니다. | 삭제 기록의 색인 변경을 감지하면 합격을 내보내기 전에 원장과 대조합니다. 그때까지 보류합니다. | `deleted_word_before_and_after_a_comparison` 2건, `deleted_reject_after_three_live_rounds` |
| J4-8 경미 | `review_claims.py:89–117` | 배정 시각이 시간대가 있는 최댓값이면 유효 기간을 더할 수 없습니다. 검토 목록·요약·재배정 세 요청 모두 `OverflowError`가 발생합니다. | 만료 시각까지 계산되는지 배정 판독 시 확인하고 계산할 수 없는 배정은 해제합니다. | `a_different_person_takes_a_released_claim[last instant]` |
| J4-9 경미 | `home_summary.py:183–198`, `unstarted.py:52,433–442` | 정상 검사의 요약 계산에서만 `TypeError`를 일으킵니다. 다른 프로젝트와 검사 상세는 열리지만 오늘 화면은 `inspections_unreadable`로 분류하며 복원을 안내합니다. | 파일을 읽지 못했다는 근거가 있는 경우에만 손상으로 분류하고 그 외 요약 오류에는 `project_summary_unavailable`을 씁니다. | `type_error_in_one_inspection_summary` |
| J4-10 중대 | `decision_records.py:943–947,969–971` | 사람의 판정 행에서 동작은 남긴 채 `event`를 지우고 차수를 −1로 바꿉니다. 이중 확인을 켜면 기존 동의가 맞지 않아 재검, 끄면 종류가 없다는 이유로 차수 검사를 건너뛰어 합격입니다. | 예외를 허용할 종류를 명시합니다. 확인할 수 없는 종류에 판정의 차수 검사를 면제하지 않습니다. | `decision_whose_event_is_missing` |
| J4-11 중대 | `decision_records.py:1058–1069`, `opinions.py:166–186,271–277` | 첫 사람은 불합격, 둘째는 합격 의견, 관리자는 합격으로 정산합니다. 이중 확인을 켠 뒤 둘째 의견의 차수만 −1로 바꿔도 합격 1건입니다. | 정산을 뒷받침하는 두 사람의 합격 의견마다 근거 행의 차수를 확인한 뒤 셉니다. | `good_counted_in_a_settlement_has_a_negative_revision` |

### 판정 범위

- R7-4 ①의 ‘모든 수신자에게 즉시 정정’은 원장 자체가 손상되면 성립하지 않습니다. `test_one_project_keeps_no_page_from_everybody`의 원장 손상 두 순서에서는 수신자가 받은 기존 합격이 복구 전까지 남습니다. 작성자 보고서 23절과 `docs/manual/limits.md:35`에 이미 제시한 한계로 새 차이 건수에는 더하지 않았습니다. 이 경우에 한해 담당자가 직접 정정해야 한다는 전제입니다.
- J4-4에서 필수 항목은 `field_evidence._COUNTED`를 기준으로 삼았습니다. 작성자 보고서는 키와 설정이 없어야 사진을 보류하고 다른 항목이 빠지면 집계에서만 뺀다고 구분했습니다. R7-5에는 필수 키가 빠지면 사진도 보류한다고 되어 있습니다.
- J4-5·6은 값의 자료형은 문자열이어도 모델과 판정 시각을 알아낼 수 없는 경우입니다. J4-11의 둘째 의견은 불일치 행에 명시한 합격입니다. 정산을 성립시키는 두 합격 중 하나로 사용하므로 차수 규칙도 적용했습니다.
- J4-7에서 다음 대조 때 복구하고 통지를 정정하는 순서는 지시와 일치합니다. 문제는 대조 전의 합격입니다. 수신자가 그 합격을 이미 사용했다면 나중의 정정으로 되돌릴 수 없습니다. 이전에 합격이 나갈 수 있다고 명시한 이 규칙 자체의 위험으로 분리했습니다.
- J4-3은 자동 합격을 허용한 구성에서 재현했습니다. 라인과 자동 합격이 모두 닫힌 구성에서 이 경로로 합격이 나간다고 판단하지 않았습니다.

## 기존 시험 대조

`git diff bed73a545 1a6145b02 -- backend/tests/test_crosscheck_join_recheck_3_2026_12_23.py`에서 엄격한 예상 실패 표시 10개가 사라졌습니다. 그 외 변경은 J3-9의 사유 한 줄입니다. 이전 문구는 “J3-9 두 쪽 사이에 한 프로젝트가 멈추면 다른 프로젝트 한 개가 빠집니다”입니다. 새 문구는 “병합 뒤의 작은 가지에서 R39~R42와 함께 고칩니다: J3-9 두 쪽 사이에 한 프로젝트가 멈추면 다른 프로젝트 한 개가 빠집니다”입니다. 엄격한 조건·준비·검사문을 그대로 두었으므로 약화는 없습니다.

## 저장과 파일 조회

`backend/api/v2/decision_records.py:214`의 `save`를 호출하는 곳을 아래와 같이 구분했습니다.

| 직접 호출 | 호출한 동작 |
|---|---|
| `decision_records.run_record:397` | `inspection.py:2699`의 사람 판정·정산은 읽지 못한 배정을 확인했다는 표시를 남깁니다. 2760의 영역 응답은 사진 전체의 판정이 아닙니다. 411·942의 검사 마무리·판독 및 `carried.py:1678`의 재검 복귀는 자동 저장입니다. |
| `carried._save:917` | `store_line:1098`은 라인 기록에 대한 사람 응답과 프로그램의 재계산을 `decided`로 구분합니다. `_queue:910`, 이전 이월 종료 1515, 사진 없는 기록 복구 2293, `_reline:2595`는 프로그램이 저장합니다. |
| `carried._records:2233` | 검사 파일과 원장을 대조한 뒤 프로그램이 기록을 다시 씁니다. |
| `line_inference.py:545` | 모델의 첫 답을 프로그램이 저장합니다. |

`store.run_file`이 거짓일 때의 처리를 읽었습니다.

| 호출 위치 | 파일을 열 수 없을 때 |
|---|---|
| `inspection_evidence.py:175` | `does_not_open`에 이유가 있으면 상태를 기록하고 원장에서 이력을 찾습니다. 파일이 실제로 없으면 건너뜁니다. |
| `carried.py:1611` | 삭제된 검사와 달리 열 수 없는 검사는 예외를 올려 반환 대기열에 둡니다. |
| `carried.py:1180,1413,2406,2619`, `decision_records.py:382` | 원본과 비교할 수 없거나 연결되지 않은 상태로 두고 원장의 기록에 의존합니다. |
| `pass_stops.py:240,276` | 해당 합격을 보류합니다. |
| `inspection.py:163,639,1794,1821,1825`, `home_summary.py:180,195`, `operations_status.py:375` | 개별 열기는 503입니다. 재개·목록·감시 목록에서는 건너뛰며 대조 작업이 읽지 못한 검사를 알립니다. |
| `second_check_raise.py:43`, `live_copies.py:210,373,406,588,1038,1061,1224` | 검사별 처리를 못 할 때 원장의 사본 목록으로 대조합니다. 원장까지 읽을 수 없으면 읽을 수 있는 영수증까지만 추적합니다. |

## 시험의 판독 기준

새 시험에서 두 설정의 결과를 비교할 때는 같은 사진의 원래 원장 행을 복원한 뒤 각 조건을 적용했습니다. `views`는 파이썬 판독, SQL `ILLEGIBLE`, SQL `ODD_ASSIGNMENT`와 파이썬의 일치 여부, 판정 원장, 사진, 검사 합격 수, 하루 합격 수, 추이 합격 수, 사진의 현재 합격·재검 필터, 판정 검색의 합격·재검 필터를 순서대로 읽습니다. 값이 달라진 경우 보류만 늘어난 것인지, 실제로 합격이 남았는지를 구분했습니다. 새 시험의 엄격한 예상 실패는 마지막 비교에서 발생한 `Unsafe`에만 적용합니다. 준비 과정과 다른 예외는 실패로 드러납니다.

`3b8020416`의 `field_evidence.py:549–550`은 배정에 `key`, `config`와 집계용 다섯 필드를 모두 썼습니다. 당시 작성 형식을 현재 코드에서 재구성하는 시험과, 실제 저장된 값 일부를 빼고 다시 읽는 시험을 구분했습니다.

J3-16의 `test_older_ledger_rewritten_in_place`는 다른 읽기를 막고 `r+b`로 연 파일에 `pwrite`한 뒤 길이를 맞춥니다. 파일을 먼저 비우지 않으며 덮어쓴 직후와 다음 검사를 마친 뒤에 교체 통지가 없었는지 확인합니다. 표시 없는 `test_older_ledger_rewritten_in_place_while_the_server_opens_it`는 중간에 빈 파일을 열게 해서 교체 통지를 확인한 뒤 최초 불합격, 후속 재검, 재검 폴더를 함께 확인합니다. 중간에 대조까지 끝난 경우는 기존 J2-5의 범위입니다.

## 실행 기록

전체 파일은 아래와 같이 구분합니다.

- 이전 검토 2는 `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py`입니다.
- 이전 검토 3은 `backend/tests/test_crosscheck_join_recheck_3_2026_12_23.py`입니다.
- 이번 검토 4는 `backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py`입니다.
- 함께 실행한 작성자 시험은 `backend/tests/test_unmatched_records_2026_12_23.py`, `backend/tests/test_deleted_reject_2026_12_23.py`, `backend/tests/test_unreadable_files_2026_12_24.py`입니다.

### 개발 서버의 탐색 실행

`mvr`은 별도 실행 번호가 없어 시작 시각(한국 시각, 12월 24일)을 적었습니다. 아래 네 번은 이번 검토 4를 작성하면서 한 프로세스에 `-p no:mv_free_apps`로 일부만 골라 실행했습니다. 준비 단계의 실패도 포함했습니다.

| 실행 | 통과 | 예상 실패 | 실패 | 건너뜀 | 선택 제외 |
|---|---:|---:|---:|---:|---:|
| A 07:34:19 | 0 | 0 | 4 | 0 | 22 |
| B 07:35:49 | 19 | 0 | 14 | 0 | 3 |
| C 07:43:05 | 1 | 0 | 5 | 0 | 33 |
| D 07:45:16 | 3 | 6 | 1 | 0 | 30 |

A의 정산 시험은 합격 의견을 일반 판정으로 찾아 준비에 실패했습니다. B에서 실제 의견을 사용해 J4-11을 확인했습니다. C에서는 순서를 바꾸면 첫 불합격 이후 두 합격이 남지 않아 시작부터 재검이었습니다. D에서 B의 유효한 순서를 다시 썼습니다. C의 손상 행 시험은 시작 전에 버전 변경을 위해 원장을 먼저 열다 실패해 실제 서비스 시작을 먼저 하도록 고쳤습니다. B·C의 두 이력 시험은 원장에 읽지 못하는 항목을 추가한 경우입니다. 알 수 없는 새 의견이 남아 재검이 된 것을 결함으로 세지 않았습니다. D에서는 원장의 마지막 항목만 잃고 검사 파일에 원래 이력이 남은 경우로 나눠 사람의 재판정이 유지됨을 확인했습니다.

### 탐색 중 실패한 시험 식별자

**mvr A**

```text
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_what_the_ledger_holds_when_the_file_is_closed
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_deleted_reject_and_a_later_good_without_a_revision
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_a_marked_entry_beside_a_readable_decision
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_good_counted_in_a_settlement_has_a_negative_revision
```

**mvr B**

```text
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_bad_time_with_no_clock_value
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_missing_value_used_by_the_sample[excluded]
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_one_decision_then_a_rewrite_of_the_history[neither key nor settings]
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_missing_value_used_by_the_sample[stream]
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_one_decision_then_a_rewrite_of_the_history[an empty object]
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_deleted_word_before_and_after_a_comparison[empty]
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_a_different_person_takes_a_released_claim[last instant]
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_missing_value_used_by_the_sample[group]
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_config_holds_a_model_but_no_key_in_it_names_one
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_good_counted_in_a_settlement_has_a_negative_revision
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_type_error_in_one_inspection_summary
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_deleted_word_before_and_after_a_comparison[wrong kind]
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_missing_value_used_by_the_sample[wouldPass]
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_missing_value_used_by_the_sample[bundle]
```

**mvr C**

```text
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_decision_whose_event_is_missing
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_one_decision_then_a_rewrite_of_the_history[an empty object]
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_one_decision_then_a_rewrite_of_the_history[neither key nor settings]
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_good_counted_in_a_settlement_has_a_negative_revision
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_rewrite_from_a_photo_when_the_ledger_row_is_cut_short
```

**mvr D**

```text
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py::test_deleted_reject_after_three_live_rounds
```

### 전체 파일 실행

| 경로·실행 | 범위 | 통과 | 예상 실패 | 실패 | 건너뜀 |
|---|---|---:|---:|---:|---:|
| mvr 07:28:39 | 이전 검토 2 | 29 | 3 | 0 | 0 |
| mvr 07:48:27 | 이전 검토 2 | 29 | 3 | 0 | 0 |
| mvg 51453198949, 3개 프로세스 | 이전 검토 2·3과 작성자 시험 세 파일 | 252 | 4 | 1 | 0 |
| mvr 07:55:07 | 이번 검토 4 | 23 | 17 | 0 | 0 |
| mvg 51457971690, 1개 프로세스 | 이번 검토 4와 아래 시험의 여섯 조건 | 29 | 17 | 0 | 0 |
| mvr 08:03:12 | 원장·검사·목록 파일을 시작 시점과 실행 중에 각각 읽지 못하는 여섯 조건 | 6 | 0 | 0 | 0 |

J3-16의 파일 전체를 세 번 실행했습니다. 개발 서버 두 번과 호스팅 51453198949 한 번으로 각각 29건 통과·3건 예상 실패입니다. J2-5 두 순서와 J2-7만 예상 실패했습니다. 같은 호스팅 실행의 이전 검토 3은 32건 통과·1건 예상 실패(J3-9)입니다. 이번 검토 4는 개발 서버와 호스팅 51457971690에서 각각 23건 통과·17건 예상 실패였습니다. 차이 11건 중 J4-4는 5가지, J4-7은 3가지 조건입니다.

호스팅 51453198949에서 실패한 시험은 한 건입니다.

```text
backend/tests/test_unreadable_files_2026_12_24.py::test_one_project_keeps_no_page_from_everybody[ledger-at a start]
```

`test_unreadable_files_2026_12_24.py:343`에서 사본이 재검 폴더로 가기를 기다리던 중 `test_one_project_stops_no_start_2026_12_23.py:69–70`이 검색 결과 0개를 보고 즉시 실패했습니다. 이 함수는 두 폴더를 한 번에 읽지 않습니다. `live_copies.py:898`에서 파일 이름을 옮기기 전과 후를 걸쳐 읽었을 가능성이 있습니다. 실패한 실행에서 파일의 이후 위치는 기록되지 않았습니다. 호스팅 51457971690과 개발 서버의 별도 재실행(`-p no:mv_free_apps`)에서 이 시험 여섯 조건이 각각 모두 통과했습니다. 파일 손실은 확인되지 않았습니다.

이번 검토에서 시작한 개발 서버 시험 일곱 번과 원장·검사·목록 파일 시험의 별도 재실행 한 번, 호스팅 두 번이 모두 끝났습니다. 따로 중지할 프로세스가 없었고 `mvr --drop`으로 개발 서버의 작업 공간을 정리했습니다. 실행 이후 변경은 이 보고서의 결과 기록뿐입니다.

## 확인하지 않은 범위

이전 검토에서 다룬 전체 분기를 다시 검토하지 않았습니다. 전체 백엔드 시험, 브라우저·웹 빌드, 실제 라인 장비·외부 수신자·고객 사진, 장시간 부하와 전원 차단, 모든 백업 버전에서의 설치 이관은 실행하지 않았습니다. 통지 시험은 발송 경계에서 받은 값을 기록했습니다. 저장 형식은 이전 버전 소스와 시험 데이터로 대조했고 과거 바이너리는 실행하지 않았습니다. 이 컴퓨터에서는 시험이나 빌드를 돌리지 않았습니다.
