not fit — 병합 전 수정할 항목은 J5-1, J5-4, J5-5, J5-6, J5-7, J5-8, J5-9입니다.

# 다섯 번째 판정 통합 검토

중대 4건을 확인했습니다. J5-1에서는 복구 코드가 기록한 불합격이 다른 사람의 일반 합격 요청 한 번으로 끝납니다. J5-8에서는 재검인 사진을 확인한 양품으로 셉니다. J5-2·3은 수동으로 원장을 바꿔야 나타나며 지정된 후속 범위로 분리했습니다. 경미 5건에는 생성 시험의 누락 3건이 포함됩니다. 아래의 시험은 모두 `backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py`에 있습니다. 짧게 쓴 모듈 경로는 `backend/api/v2/`, 시험 경로는 `backend/tests/` 기준입니다. 예상 실패는 마지막 결과 비교의 `Unsafe`에만 엄격히 적용했습니다.

|번호·등급|도달 조건·시점|위치|재현한 순서와 실제 결과|최소 수정과 시험 이름|
|---|---|---|---|---|
|J5-1 중대|제품이 직접 기록, 병합 전| `record_recovery.py:174–198`, `history_entries.py:132–148`, `verdicts.py:546–553` |라인 첫 응답은 합격입니다. 한 사람이 불합격으로 변경합니다. 원장 손상을 모의하고 사진 색인을 남겨 재시작합니다. 복구가 직접 쓴 작성자 null, event=decision, 결정 NG인 행을 of_line이 거절합니다. 목록과 재전송은 아직 불합격이지만 다른 사람의 일반 합격 요청은 200이고 원장이 합격으로 바뀝니다. 사진을 모르는 경우와 달리 불합격이 명시적으로 남아 있습니다.|복구가 일반 라인 형식으로 불합격을 쓰게 하고 이미 저장한 이 형식도 작성자 미상의 불합격으로 계속 인정하여 관리자 정산을 기다립니다. `test_line_reject_written_by_recovery`|
|J5-2 중대|수동 값 필요, 후속| `carried.py:578–608` |첫 사진은 불합격, 파일 이름과 내용이 다른 둘째 사진은 합격입니다. 둘째 원장 행만 지우고 색인은 남깁니다. 둘째 사진을 첫 파일 이름으로 다시 검사하면 같은 이름의 기존 불합격을 찾지 못합니다. 모델 합격 조건에서 그 사진과 무관한 대조 사진 모두 합격했습니다.|행 없음과 불합격을 분리해 행을 못 찾은 후속 합격은 이름 대조에서 제외합니다. `test_a_later_record_missing_from_the_ledger`, `test_same_name_after_an_earlier_good_is_held`|
|J5-3 중대|수동 값 필요, 후속| `history_entries.py:202–211,248–267`, `decision_records.py:1051` |이중 확인을 끄고 첫 합격의 차수를 2로 바꿉니다. 원장 전체 행에 lastEntryOnly를 true로 쓰면 파이썬만 허용합니다. 원장·사진·추이·판정 검색은 합격 1, 검사 합계·하루·사진 합격 필터는 0입니다.|마지막 항목만 가져오는 호출에서만 함수 인수로 알리고, 전체 원장 JSON의 해당 키는 무시합니다. `test_a_full_record_with_a_summary_flag`|
|J5-4 경미|수동 값 필요, 생성 시험 명시 범위라 병합 전| `field_evidence.py:453–487,861` |두 사람의 합격 뒤 배정의 approximate만 빈 배열로 바꾸고 이중 확인을 끕니다. 배정 검사를 통과한 뒤 재집계에서 불리언과 배열의 연산으로 TypeError가 납니다.|선택 키가 있으면 불리언인지 파이썬과 SQL에서 확인하고 잘못된 배정은 집계에서 제외합니다. `test_assignment_recount_on_a_change_of_settings`|
|J5-5 경미|제품이 직접 기록, 병합 전| `field_evidence.py:653–657`, `decision_records.py:284`, `test_history_entries_2026_12_24.py:219–247` |두 사람의 합격 한 건에서 approximate, automaticPass, newBundle, passAuthority, photoScore, reason, reentryEvidence, rejected가 생성 목록에 없습니다. 별도 경로의 sampled와 withdrawn도 빠졌습니다.|실제 배정 키 집합부터 대조하고 10키와 불합격 표본·철회 사례를 추가해 표본 재집계까지 확인합니다. `test_assignment_keys_the_product_writes`|
|J5-6 경미|제품이 직접 기록, 병합 전| `line_inference.py:1069–1077`, `test_history_entries_line_2026_12_24.py:19–23` |검토 시간 700을 넣어 판정하면 저장된 visibleMs가 생성 목록에 없습니다. 철회 뒤 남는 restored도 목록에 없습니다.|두 키의 있는 경우와 없는 경우를 표에 넣고 표시용 정보가 판정을 바꾸지 않는지 확인합니다. `test_line_keys_the_product_writes`|
|J5-7 경미|제품이 직접 기록, 병합 전| `line_inference.py:969–983,1096–1117`, `test_history_entries_line_2026_12_24.py:54–62` |한 사람이 불합격, 다른 사람이 합격, 관리자 정산으로 실제 라인에는 disagree와 settle이 생깁니다. 생성 반복문은 decide·undo·agree만 만듭니다.|두 동작을 포함한 순서를 양쪽 설정에서 변형하고 복구 이력도 포함합니다. `test_line_kinds_the_generated_cases_reach`|
|J5-8 중대|수동 값 필요, 생성 시험 명시 범위라 병합 전| `field_reviews.py:79–102`, `field_evidence.py:500–514,848–875` |집계 대상인 두 사람의 합격 1건에서 마지막 차수를 −1로 바꾸고 이중 확인을 끕니다. 원장·사진은 재검입니다. 이력 존재와 humanVerdict만 본 저장 집계와 독립 재계산 모두 confirmedGood이 1입니다.|전체 행의 판독 결과를 집계 입력에 함께 넘기고 읽지 못한 합격은 유리한 증거에서 빼며 불합격은 남깁니다. `test_what_a_recount_takes_for_a_confirmed_good`|
|J5-9 경미|제품이 직접 기록, 병합 전| `history_entries.py:29–31,108–127`, `decision_records.py:435–454` |12월 19일 한 버전의 사진 불합격과 다른 사람의 철회를 재구성합니다. 검사에는 event=undo와 act.kind=disagree, via=undo가 함께 남습니다. 업그레이드하고 최초 작성자가 다시 합격을 주면 최신 결정은 OK인데 과거 한 항목 때문에 원장·사진·집계가 계속 재검입니다.|이전 형식만 via와 대상까지 확인해 불일치로 읽습니다. 불합격을 본인이 철회한 것으로 간주하지 않습니다. `test_photo_undo_as_a_disagreement_before_the_name_changed`|

‘제품이 직접 기록’은 문제의 행을 실제 저장 경로가 작성함을 뜻합니다. J5-1의 손상과 J5-9의 과거 버전은 시험에서 재현했습니다. J5-2에는 모델 합격 대역과 예외 설정, J5-8에는 정상 집계 대상이 되도록 제외 입력 조회 대역을 사용했습니다. J5-2와 J5-3은 각각 행 삭제와 원장 최상위 표시가 필요합니다. 생성 시험이 열거하는 이력 항목·배정 키 밖입니다. J5-4와 J5-8의 빈 배열과 음수 차수는 생성 시험이 모든 키와 화면에서 확인한다고 한 값입니다.

## 직전 검토의 수정 범위

기준은 `1a6145b02..35a2aed79`입니다. 검토 브랜치 병합 `c00139feb`은 뒤 커밋과 트리가 같습니다. `e66437c84`의 네 번째 시험과 대조했습니다. `test_white_space_and_revision`에서 2⁸⁰은 이중 확인을 끄면 허용하던 값에서 양쪽 다 보류하는 값으로 바뀌었습니다. 사진 한 장의 첫 항목에 그 차수를 쓸 수 없으므로 더 엄격하며 타당합니다. U+200B는 그대로 공백 밖입니다. 그 밖에는 예상 실패 표시 해제, 매개변수 `last instant`에서 같은 문자열을 감싼 표시 제거, 남은 표시의 R 번호와 주석뿐입니다. 준비와 판정 기준의 다른 변경은 없습니다.

|항목|판정|다시 본 동작|
|---|---|---|
|J4-1|기존 사례 수정, 일부 남음|음수 차수인 후속 합격은 삭제된 검사의 불합격을 끝내지 못합니다. 원장 행 자체가 없을 때의 이름 대조는 J5-2입니다.|
|J4-2|수정|읽지 못한 항목도 등록 함수로 판독하여 검사·하루·추이·필터에서 합격을 빼며, 별도의 요약 표시는 J5-3입니다.|
|J4-3|수정|검사 파일이 열리지 않을 때 원장이 보류한 합격은 같은 사진과 같은 이름을 보류합니다. 무관한 사진은 유지합니다.|
|J4-4|수정|첫 버전부터 쓴 다섯 키를 하나씩 빼면 배정과 합격이 함께 제외됩니다. 다른 집계 키는 J5-4입니다.|
|J4-5|수정|배정 키 안에 모형 이름이 비면 두 설정 모두 보류합니다.|
|J4-6|수정|시간대가 붙은 시각만 해석합니다. 비어 있지 않은 임의의 문구는 보류합니다.|
|J4-7|정한 한계 R91|실행 중 삭제 의견 색인을 직접 바꾼 세 경우는 대조 전까지 남습니다. 이번 결론에서 제외했습니다.|
|J4-8|수정|배정 만료 시각을 계산할 수 없으면 다른 사람이 맡을 수 있습니다.|
|J4-9|후속 R82|검사 요약 계산 오류의 복원 안내는 표시를 유지했습니다.|
|J4-10|수정|종류가 사라진 사진 이력도 차수와 작성자·시각 검사를 거칩니다.|
|J4-11|수정|정산을 받치는 다른 사람의 음수 차수 의견은 이중 확인에서 빠집니다.|
|J4-W|수정|닫힌 폴더와 없는 검사 경로를 구별합니다. 네 번째 시험의 검토 목록과 누락 사례가 통과했습니다.|
|J4-A|저장 수정|사람이 판정한 라인 기록에서 사진이 보관되지 않아도 배정을 남깁니다. 재전송에 관한 R85는 별도입니다.|

`7839debc0`의 정산은 직후 결정이 비어도 실제 정산 동작에 합격이 적혀 있어야 합니다. 다른 사람의 불합격 의견이 유효한 동안에는 재시작해도 재검이었습니다. 첫 사람이 다시 합격 의견을 낸 뒤에야 합격으로 바뀌었습니다. `c901e3cb3`에서 라인의 첫 합격과 동의 각각의 작성자와 시각을 하나씩 null로 바꿨습니다. 네 번 모두 원장과 라인 재계산은 재검이었습니다. 이 두 순서에서는 새 합격을 찾지 못했습니다. 복구가 쓰는 불합격의 종류는 별개입니다.

## 생성 시험이 확인하는 범위

### 입력과 비교 대상

- 13개 값은 키 생략, null, 빈 문자열, 공백 한 칸, 0, −1, 1.0, true, 문자열 1, 빈 배열, 빈 객체, 2⁸⁰, 문자열 `no time`입니다. 한 번에 한 키를 바꾸며 원래와 JSON이 같으면 원래의 합격을 요구합니다. false, 서로 다른 두 정상 판정값, 같은 이름을 다르게 표기하는 조합, 시간대 없는 정상 모양의 시각은 이 표에 없습니다.
- 사진 이력 12키와 동작 10키에 대해 정산 3곳, 본인 변경 4곳, 반복 철회 3곳, 다른 검사 1곳을 모두 100·0에서 검사합니다. 22 × 13 × 11 × 2 = 6,292회입니다. 배정은 17키 × 13 × 2 = 442회입니다. 하나의 배정을 바꿉니다. 종류에 따라 변형하는 위치가 다릅니다. 사진 원장의 보통 판정·철회·불일치·정산·반복·복귀 동작을 포함합니다. 판독기가 읽는 과거 동작 `legacy`, 분류의 실제 범주, 영역 답변, 복구가 만드는 익명 항목을 따로 생성하지 않습니다. `decision_records.ACT_FIELDS`와 복귀의 reason은 입력표에 있습니다. 원장에 복사하지 않는 검사 내부 seq·confirms는 다른 자료입니다.
- 사진의 `views`는 파이썬과 SQL의 판독 결과, 배정 판독 일치, 원장 목록, 사진 첫 행, 검사 합계, 하루와 추이, 사진·판정 검색의 합격과 재검을 비교합니다. 보고서, CSV·JSONL, 통지, 복사 폴더, 검토 대기 목록, 설정 변경에 따른 표본 재집계는 이 호출에 없습니다. 배정은 `assignments`가 내놓는 수만 더 확인합니다.
- `pages`는 정상과 끝에 숫자 7을 붙인 두 응답에서 원장과 사진 판정만 직접 지정하고, 나머지 수는 그 실행 결과를 기준으로 삼습니다. 처음부터 틀린 집계도 같은 값으로 반복되면 통과할 수 있습니다. 다른 검사 사례는 근거 행을 바꾸면서 셋째 검사만 조회합니다. 근거 행의 파이썬 판독 결과은 확인하나 그 행의 SQL 판독까지 비교하지 않습니다. `beside.setdefault`는 첫 대체 집계값을 실행 중 채택합니다. 두 검사 각각의 기대값과 프로젝트 합을 독립적으로 고정하는 편이 낫습니다.
- 라인은 키 14+8개 × 13 × (3+4+3) = 2,860회입니다. 다시 판정과 불합격 철회는 0, 동의만 100입니다. 원장과 `carried.derive_line` 두 값만 비교합니다. 실제 재전송과 검색·집계는 묻지 않습니다. 마지막 직접 판정보다 앞이면 `WAITS` 밖의 잘못된 값도 전부 허용합니다. 이미 판정을 새로 내렸다는 이유가 불합격에도 항상 성립하지는 않습니다. J5-1의 복구 행을 이 순서에 보태야 합니다.
- 차수 시험은 원장의 정수와 연속성, 검사별 최대 차수와 개수를 묻습니다. `source == "api"`이면 원장 전체 판독을 건너뜁니다. 라인의 정산과 불일치도 순서 확인에는 있지만 13값 대입에는 없습니다. 두 시험의 통과가 모든 저장 경로의 판독을 뜻하지 않습니다.

### 의도적으로 허용하는 값과 근거

아래의 ‘문구’는 문자열 1과 `no time` 두 값입니다. ‘생략’은 키 자체가 없는 경우입니다. 표 밖의 값은 원래 값과 같거나 위의 라인 과거 항목 예외가 있을 때만 통과 대상으로 삼습니다.

|대상|허용값|근거 판단|
|---|---|---|
|사진 previous·decision|null|동작 전이나 직후에 유효한 판정이 없을 수 있습니다. 합격 자체는 decision이 필요합니다. 정산 직후 보류는 동작의 명시적 합격으로 확인합니다.|
|사진 actor·at|null, actor는 문구도 허용|복구 시 모르는 값은 비워 둡니다. 합격을 지지할 자리에서는 비울 수 없습니다. 문구는 가능한 이름이지만 기존 동의의 상대가 달라지면 보류합니다.|
|사진 act·closureReason·visibleMs·stands·reason|각각 생략. closureReason은 불합격에 문구, visibleMs는 0·2⁸⁰, stands는 판정·정산에 true, reason은 null·문구|과거 판정과 선택 필드에 맞습니다. 검토 시간 상한을 검증한 결과는 아닙니다. 정산 사유가 실제로 기록됐는지까지는 보장하지 않습니다.|
|사진 act 내부|target·verdict·via·opinion·sorting·unverified·repeatEnded·sampleUnreadable·reason 생략. decide·disagree·settle의 verdict, return의 reason은 필요. unverified·repeatEnded·sampleUnreadable은 true도 가능하며 reason은 문구도 가능|대상이 없는 철회는 해제 근거가 아니며 불일치의 명시적 합격 의견 없이는 두 번째 합격이 아닙니다. 미확인은 정산 지지와 삭제 불합격 해제에서 제외합니다. 표시값의 형식과 사실 여부는 구분해야 합니다.|
|배정 group·bundle·linkedBundles|group은 null·빈 문자열·공백·문구, bundle은 문구, linkedBundles는 생략·빈 배열|단위 없음, 임의 이름, 연결이 없는 초기 자료에 맞습니다.|
|배정 assignedAt·receivedAt·auditDeadline|생략 또는 0·−1·1.0·2⁸⁰, auditDeadline은 null도 허용|버전 차이와 감사 대상 밖의 기한 없음은 타당합니다. 숫자임만 확인하므로 기한으로 사용 가능함은 증명하지 않습니다.|
|배정 scope·visual·seed·draw·suspended·percent|13개 전부|이미 내린 사람 판정의 근거에서 빼는 것과 다음 사진에 안전하게 재사용하는 것은 다릅니다. `_linkable`은 seed와 percent 일부만 따로 확인하며 음수·참값도 숫자 조건에 들어갑니다. 여섯 값을 모두 다시 검증한다는 근거는 부족합니다.|
|라인 event·previous·decision·actor·act|event 생략·null, previous·decision null, actor 문구, act 생략|일반 판정은 종류가 없고 과거 동작도 없었습니다. decide·agree는 동작과 결정이 같아야 합니다. 정산에는 동작이 필요합니다. 작성자나 시각이 비면 합격을 지지하지 못합니다.|
|라인 opinion·secondCheck·firstReviewer·reason·partChecked·photoUnreadable·note|모두 생략. opinion은 null, firstReviewer와 reason은 null·문구, partChecked와 photoUnreadable은 true, note는 빈 문자열·공백·문구|선택 정보 및 표시 필드입니다. 실제 동의의 근거는 별도입니다. 불일치와 정산을 변형하지 않으므로 그 자리까지 같은 이유를 적용할 수 없습니다.|
|라인 act 내부|target은 생략·null, via 생략, pending·confirms·sampleUnreadable은 생략·true, held는 생략·null·빈 객체|대상 없는 철회가 불합격을 끝내지 않고 본인 여부가 보존돼야 합니다. 마지막 판정의 pending이 true이면 단독 합격을 보류합니다. 빈 과거 보류 정보로 합격을 복구하지 않는 점은 타당합니다.|

이중 확인 켜짐에서 작성자 변경으로 동의가 맞지 않는 본인 변경·반복 철회, 정산의 두 번째 의견에서 작성자·시각·동작·opinion이 빠지거나 정산자가 미확인인 경우에는 읽을 수 있어도 보류합니다. 다른 검사에 남은 불합격을 끝낼 때는 설정과 무관하게 본인 이름과 검증된 직접 동작이 필요합니다. 라인 불합격과 철회 두 자리의 작성자 변형 및 철회 대상 생략·null은 새 합격보다 우선해 보류합니다.

## 단일 판독기 밖의 읽기

백엔드 실행 코드 전체에서 `overrideHistory`, `decision_actions`, 검사 decisions 테이블의 읽기와 쓰기, event·act·revision·actor·at 참조를 검색하고 검색 결과의 호출부와 응답을 쓰는 화면을 대조했습니다. **직접 읽는 곳이 남습니다.** 모든 직접 읽기가 합격의 근거가 되지는 않습니다.

|위치|읽는 값과 판정에 미치는 범위|
|---|---|
|`history_entries.py:104–179,202–267`, `opinions.py:257–277`, `decision_records.py:911–1054`|사진 판정·의견·정산은 항목 검사 후 읽습니다. 읽지 못한 불합격은 보수적으로 남깁니다. SQL은 이력 전체를 등록 함수에 넘깁니다. 요약 표시의 차이는 J5-3입니다.|
|`carried.py:382–415,578–608,1014–1018,1113–1114,1294,1397–1401`|삭제 시 보존할 불합격을 찾고, 과거 동작의 유무로 경계를 두며, 마지막 동작 종류와 차수를 배정 보존·설정 변경에 씁니다. 불합격을 끝낼 때는 보통 whole과 unsupported를 묻지만 행 누락은 J5-2입니다.|
|`verdicts.py:530–579,613–639`, `line_inference.py:318–361,925–1010,1046–1110`|라인 과거 경계의 차수와 행을 먼저 읽습니다. 일반 동작은 of_line 뒤에 해석합니다. 판독 실패 시의 불합격 보존 조건은 J5-1입니다. 재계산 뒤 서명 확인을 거치며, 응답 이력과 되돌릴 항목·다음 차수도 직접 읽습니다.|
|`inspection.py`, `photo_history.py:141–205`, `review_claims.py:135–199`|검사 자체의 행과 별도 동작을 읽고 fold로 재계산합니다. 이중 확인은 해당 행과 별도 동의의 차수·대상·작성자·시각을 직접 비교합니다. 원장 읽기와 별개인 작성 경로입니다.|
|`record_recovery.py:361–442,579,644–646,696`, `decision_records.py:359,435–466`|복구는 양쪽 이력의 차수와 내용을 비교하고 후보의 번호·사진·시각을 정리해 검사합니다. 마지막 동작과 마감 사유도 읽습니다. 검사에서 원장을 만들 때 원행과 동작을 결합합니다. 이 경계에서 J5-9가 나타납니다.|
|`decision_records.py:676–695,847–849,1108–1118,1187,1251–1274,1485–1490`, `review_queue.py:216–282,437–487`|요약 SQL이 마지막 종류와 현재 항목을 찾고 판독 결과를 함께 씁니다. 정정 목록 정렬, 이견·대기 선택, 작성자 가림, 사유·메모와 검토 시간은 직접 읽습니다.|
|`field_evidence.py:309–312,500–514,726–738,861–875,1098,1227`, `field_reviews.py:79–102`|시간 문자열, 이력 유무와 humanVerdict로 표본을 계산합니다. 판정 이력을 읽을 수 있는지 확인하지 않는 사례는 J5-8입니다.|
|`calibration.py:177–198,233`, `field_learning.py:131`|보정 후보는 마지막 차수·시각·결론을 읽고 needs_second_check도 묻습니다. 학습 전송은 마지막 항목과 마감 사유를 확인합니다.|
|`notice_body.py`, `preview_repair.py`, `assistant/decision_preview.py`, `assistant/runtime.py`, `team_upgrade_precheck.py`|내보낼 항목 선택, 이력 복사·변경 비교, 미리보기·노출 제한, 이전 자료의 형식 확인입니다. 이 경로에서 독립적으로 합격을 만든 사례는 확인하지 못했습니다.|
|`operationToday.ts`, `DecisionsPanel.tsx`, `FieldScreen.tsx`, `LineReview.tsx`|서버가 준 판정 위에서 직접 확인 여부, 작성자·시각, 분류 선택과 다음 요청 차수를 계산합니다. 화면의 시험용 응답은 제품 저장 경로에서 제외했습니다.|

## 과거 버전이 남긴 자료

12월 1일 이후 `git log -p`로 inspection, inspection_evidence, photo_history, carried, decision_records, field_evidence, review_queue, verdicts, line_inference, preview_repair, record_recovery의 쓰기 변경을 추적하고 12월 17일 공개본 `888996cf5`와 대조했습니다.

- 12월 1일 `5044365c3`부터 사진은 pid, 정수 차수, 종류, 전후 결정, 작성자, 시각을 썼습니다. 검사 안 첫 판정은 1, 다음은 현재 차수에 1을 더합니다. 반복에 행이 필요하면 먼저 1번 행을 둡니다. 12월 3일 `bb1ba3cd8`의 라인은 사진 번호와 일반 판정 event 없이 길이에 1을 더했습니다. 공개본의 원장 사진은 검사 행을 그대로 읽었습니다. 동일한 SELECT 결과로 원장을 구성했을 때 정상 합격입니다. `test_verdict_enumeration`이 보관한 사진 5형식과 라인 5형식도 읽었습니다. 의도적으로 깨진 라인 한 가지를 제외하고 형식 판독을 통과했습니다. 이는 모두가 현재 합격이라는 뜻은 아닙니다.
- 시간대 없는 시각, 문자·소수 차수, 사진 번호 누락, 로그인하지 않은 요청이 빈 이름을 직접 쓰는 정상 경로는 찾지 못했습니다. 시각은 UTC 오프셋을 붙이며 기본 작성자나 서버 이름이 있습니다. 복구에서 모르는 값은 null입니다. 라인의 일반 판정에 event나 pid가 없고 이전 사진·라인에 act가 없는 것은 실제 형식입니다.
- 12월 18일 `5e9dd1ffd`와 `d915819bf` 전후의 철회와 이중 확인을 확인했습니다. 19일 `5b70b5e1f`에서 다른 사람의 철회는 두 저장소에 undo와 disagree로 갈라졌고 `7e21e2b8e`가 이름을 바꿨습니다. 라인은 그 조합을 허용하고 사진은 거절합니다. **J5-9**입니다. 20일 `2b330aca5`부터 정산이 있고 사진 검사 파일에 동작이 있어도 22일 `ed5946357` 전에는 원장에 동작이 없을 수 있습니다. 이때 정산 후 두 번째 합격을 증명할 수 없으면 100에서 재검, 0에서 합격이었습니다. 현 규칙에 맞습니다. 23일 `17fa023ab` 이후 라인 복구의 특수 불합격은 **J5-1**입니다.
- 표본은 첫 버전부터 key·config와 bundle·group·stream·excluded·wouldPass가 있었습니다. 초기 숫자 추첨과 이후 16진수, 4일부터의 연결·배정 시각, 9일부터의 수신 시각, 12일 `722cbf97c` 전후의 불합격 표본을 대조했습니다. held·audit·unsampled·rejected 외에 과거에 쓴 뒤 현재 거절하는 stream 이름은 찾지 못했습니다. 초기 선택 키가 없어도 해당 버전을 읽을 수 있습니다.
- `08c11d1bb`의 부분 배정·앞 두 항목 없는 3번·전후 값 누락, `77392a9c5`의 임의 시각과 필수 번호·작성자·종류 누락, 브라우저 시험의 부분 배정, `6908f1151`의 이전 결정 누락·부분 배정·승인 카드의 임의 시각을 확인했습니다. 변경 전의 불완전한 조합을 그대로 쓰던 정상 저장 경로는 찾지 못했습니다. 동작만 생략한 옛 자료와 구별했습니다. 불완전한 정산을 보류하도록 한 기대값은 더 엄격합니다. 정상 공개본 전체가 일괄 재검이 된다는 근거는 없습니다.

## 10만 건 조회 비용

작성자 보고에는 메모리 10만 건에서 이력 0·1·3개 순으로 종전 1.10·3.05·3.32초, 현재 1.35·2.19·3.20초로 적혀 있습니다. 검토한 변경에는 같은 입력으로 두 버전을 비교하는 성능 시험이 없습니다. 수치는 보고돼 있으나 그 전후 차이를 그대로 재현한 것으로 보지 않았습니다.

`test_query_on_one_hundred_thousand_rows`에서 SQLite 메모리 DB에 같은 크기의 사진 행을 단계마다 10만 건 넣고 등록 함수와 `ILLEGIBLE`을 사용해 읽지 못한 수를 셌습니다. 개발 서버 단일 프로세스의 마지막 실행에서 이력 0·1·3개가 각각 **0.257·0.845·1.351초**였고 잘못 읽힌 행은 모두 0개였습니다. 입력과 등록 시간은 뺐습니다. 짧은 합성 원장으로 한 조건만 측정했으므로 전체 요약 쿼리나 실제 페이지 응답 시간과 직접 비교할 수 없습니다.

## 실행 기록

제품 `35a2aed79`, 병합 `c00139feb`, 새 시험 `d6d6cdda6`입니다. 12월 24일 한국 시각입니다. mvr은 별도 실행 번호를 출력하지 않아 호출 시작 시각으로 구분했습니다. 최종 실행의 오류는 모두 0건입니다.

|경로와 실행 구분|파일 또는 범위|통과|예상 실패|실패|건너뜀|
|---|---|---:|---:|---:|---:|
|mvr 10:27:36|`test_crosscheck_join_recheck_4_2026_12_24.py`|36|4|0|0|
|mvr 10:34:06|`test_history_entries_2026_12_24.py`|10|0|0|0|
|mvr 10:41:55|`test_history_entries_b_2026_12_24.py`|8|0|0|0|
|mvr 10:46:24|`test_history_entries_c_2026_12_24.py`|8|0|0|0|
|mvr 10:52:13|`test_history_entries_line_2026_12_24.py`|3|0|0|0|
|mvr 10:55:07|`test_crosscheck_join_recheck_5_2026_12_24.py`|7|10|0|0|
|mvr 위 여섯 파일 합계|4차의 R91 세 건과 R82 한 건, 5차의 아홉 항목 열 건|72|14|0|0|
|mvg 51484864806, 스냅숏 `48f5a30b4`|같은 여섯 파일 한 번|72|14|0|0|
|mvr 10:56:23 추가|`backend/tests/test_unreadable_files_2026_12_24.py::test_an_inspection_that_does_not_open_keeps_no_list_from_anybody`|3|0|0|0|
|mvr 10:57:31 추가|`backend/tests/test_unmatched_records_2026_12_23.py::test_a_damaged_assignment_of_a_line_record_goes_with_a_persons_decision_only`|3|0|0|0|

초기 탐색은 최종 집계에서 제외했습니다. mvr 10:33:38에 병렬 옵션을 해석기가 받지 않아 수집 전에 종료했습니다. 이후 각 파일을 한 프로세스씩 순서대로 실행했습니다. 새 시험 작성 중 두 번은 `-p no:mv_free_apps`로 실행했습니다. 첫 회는 10:32:31에 5건 통과, 7건 실패, 예상 실패와 건너뜀은 0건입니다. 두 번째는 10:40:34에 7건 통과, 예상 실패 7건, 실패 3건, 건너뜀 0건입니다. 아래는 그 순서대로 실제 차이가 난 시험입니다. 최종 실행에서 같은 차이가 예상 실패로 확인됐습니다.

```text
backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py::test_assignment_keys_the_product_writes
backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py::test_line_kinds_the_generated_cases_reach
backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py::test_line_keys_the_product_writes
backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py::test_a_later_record_missing_from_the_ledger
backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py::test_a_full_record_with_a_summary_flag
backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py::test_assignment_recount_on_a_change_of_settings
backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py::test_line_reject_written_by_recovery
backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py::test_photo_undo_as_a_disagreement_before_the_name_changed
backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py::test_what_a_recount_takes_for_a_confirmed_good
backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py::test_same_name_after_an_earlier_good_is_held
```

## 확인하지 않은 범위

전체 백엔드, 브라우저·빌드, 실제 장비, 외부 통지 수신기와 개인 자료로는 실행하지 않았습니다. 구버전 실행 파일을 따로 띄우거나 실제 백업 전체를 변환하지 않았습니다. 저장 코드·보관된 시험 자료와 해당 형식으로 재구성한 이력으로 확인했습니다. 모델을 훈련하지 않았고 10만 건의 디스크 지연·동시 부하는 재지 않았습니다. 제품 코드와 기존 시험은 변경하지 않았습니다. 로컬 시험은 없었습니다. 시작한 개발 서버 시험과 호스팅 실행이 모두 종료됐고 별도로 띄운 상주 프로세스는 없습니다. 개발 서버의 검토용 사본은 `mvr --drop`으로 정리했습니다.
