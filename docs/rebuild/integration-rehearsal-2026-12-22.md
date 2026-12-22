# 통합 예행 기록 (2026-12-22)

열린 작업 27개를 정한 순서대로 임시 브랜치 `int-rehearsal-1`에 합쳐 보고, 합칠 때 깨지는 곳과 작성자가 미리 고칠 것을 적은 기록이다. 시작점은 `b7b1ccc33`이다. 이 브랜치는 어디에도 합치지 않는다. 진짜 줄기는 각 브랜치의 마지막 상태로 다시 만든다.

규칙은 하나다. 불량이 합격으로 나가면 안 되고, 재검이 늘어나는 것은 받아들인다. 두 브랜치의 뜻이 다르면 합격이 적은 쪽을 택하고 담당자가 정할 일로 적었다.

## 0. 먼저 볼 것

1. **27개가 모두 합쳐지지만, 합친 화면 묶음은 형 검사를 통과하지 못한다.** 충돌이 있던 브랜치는 21개, 파일은 215개다. 막히거나 뺀 브랜치는 없다. 화면의 실패와 고칠 브랜치는 10.5절에 있다. 중간 기록은 이 실패를 알지 못한 채 쓴 것이다.
2. **기록한 해소를 그대로 재생하면 안 된다.** 독립 검토가 중대 8건과 경미 2건을 찾았다. 병합마다 무엇을 바로잡고 어떤 시험을 가져올지는 10.1절의 표에 있다.
3. **합친 뒤 불량이 합격으로 나갈 수 있는 곳이 열려 있다.** 모델 파일이 바뀐 뒤의 재전송과 사본, 보류나 가림 뒤의 통보, 재전송에서 처음 알린 촬영 미확인이다. 합격을 내보내도 되는지를 `pass_stops` 한 곳에서 묻고 모든 출구가 그것을 부르게 하면 함께 닫힌다(10.1, 10.3절).
4. **합쳐야만 보이는 결함 10가지를 고치고 시험을 두었다**(4.1절). 충돌로는 드러나지 않는다. 두 번째 사람에게 첫 판정이 새는 것이 다섯 가지, 백업에서 새 자료가 빠지는 것이 네 이름이다. 그 가운데 시험의 힘이 모자랐던 두 가지는 10.4절에 적었다.
5. **시험이 멈추는 곳이 하나 있었다.** rc-admin-1의 시험 하나가 끝나지 않는다. 고치지 않으면 전체 시험이 거기서 선다.
6. **브랜치가 예행 뒤에 많이 바뀌었다.** 지금의 마지막 커밋으로 다시 합치면 충돌 파일이 284개이고 그 가운데 92개만 기록을 그대로 쓴다(10.2절).
7. **순서는 그대로 둔다.** 바꿀 이유를 찾지 못했다.

## 1. 합친 순서와 상태

상태는 `충돌 없음`과 `해소`다. 막히거나 뺀 브랜치는 없다. `파일/곳`은 충돌한 파일 수와 충돌 구역 수이며 파일 목록은 부록 A에 있다. 합친 뒤 작성자가 더 올린 커밋은 이 예행에 들어 있지 않다(2절).

| 순서 | 브랜치와 합친 커밋 | 상태 | 파일/곳 | 열린 일 |
| --- | --- | --- | --- | --- |
| 1 | fx-verdict-6 `7a85efc65` | 충돌 없음 | 0/0 | 합칠 것 없음. 새 fx-verdictout-1에 이미 들어 있다 |
| 2 | fx-verdictout-1 `ed5946357` | 충돌 없음 | 0/0 | 모델 파일 조건, 예전 검사 파일의 `reviewer` 열 |
| 3 | fx-linehard-1 `a3b21670e` | 해소 | 1/1 | `model_binding.pass_stop`을 묻지 않음 |
| 4 | rc-line-1 `ab860c5b5` | 해소 | 4/9 | 없음(새 커밋이 시험을 맞춤) |
| 5 | ds-capturebind-1 `7b5539e4c` | 충돌 없음 | 0/0 | 없음 |
| 6 | rc-drift-1 `6961ff349` | 해소 | 14/42 | 운영 모델이 없을 때의 `KeyError`, 의견을 따로 읽음 |
| 7 | ft-regionalign-1 `3449078d3` | 해소 | 4/13 | 없음 |
| 8 | rc-admin-1 `b211a494d` | 해소 | 5/13 | `StagedCopy`를 부르는 곳이 없음 |
| 9 | rc-perf-1 `910447682` | 해소 | 17/29 | `pass_stop`을 부르는 곳이 없음 |
| 10 | ft-lineorig-1 `fc4183960` | 해소 | 9/21 | 없음 |
| 11 | ft-linetime-1 `c79317f14` | 해소 | 10/18 | 분류하지 않은 사유 34개(시험 2개 실패) |
| 12 | rc-guard-1 `f8dba4026` | 해소 | 22/39 | 라인 사진이 대기 중이면 요약이 닫히는 것의 결정 |
| 13 | rc-astra-1 `c7cc045b7` | 해소 | 10/12 | 지정하는 사이에 바뀐 운영 모델을 놓침 |
| 14 | rc-explain-1 `59317d6bf` | 해소 | 5/8 | 없음 |
| 15 | au-manual-a `784363f97` | 해소 | 10/23 | 백업 목록을 늘 맞춰야 함 |
| 16 | ft-adminops-1 `d033f155b` | 해소 | 22/41 | 보관 기간 전 사본의 결정, 안 쓰는 순환 코드 |
| 17 | ft-upgradecmp-1 `d7cd1b7ff` | 해소 | 19/37 | 되돌리는 길 둘, 놓친 불량을 따로 읽음 |
| 18 | ft-evalsheet-1 `d1d45a2ec` | 해소 | 9/16 | 의견을 따로 읽음, 라인 사진 대기 때 닫히는 것 |
| 19 | ft-resultcounts-1 `8f6f4d178` | 해소 | 7/10 | `FILL_REVISION`, 부르는 곳 없는 `verdict_now` |
| 20 | ft-labelask-1 `a30b2e500` | 해소 | 9/12 | 화면 시험 1곳이 409를 받음 |
| 21 | ds-simple-1 `3c4e95ae4` | 해소 | 4/4 | 없음 |
| 22 | au-copy-1 `f16cecd12` | 해소 | 25/40 | 새 문장을 한 번 더 훑기 |
| 23 | au-manual-b `ca80c9f8f` | 해소 | 8/10 | 5절 표 다시 만들기 |
| 24 | iv-burden-1 `fefffacf1` | 충돌 없음 | 0/0 | 없음 |
| 25 | ds-photohold-1 `7b181bf15` | 충돌 없음 | 0/0 | 없음 |
| 26 | ft-burdenguide-1 `a1691f4de` | 충돌 없음 | 0/0 | 없음 |
| 27 | fx-flaky-2 `ffe17192a` | 해소 | 1/1 | 없음 |

시험 결과는 단계별이 아니라 마지막 상태에서 센 것을 6절에 적었다. 단계 사이에 돌린 시험은 원인을 좁히는 데만 썼다.

## 2. 예행 뒤에 작성자가 더 올린 커밋

2026-12-23 02시 무렵의 각 브랜치 마지막 커밋을 `b7b1ccc33`부터 같은 순서로 다시 합쳐 본 결과다. `충돌`은 그때 충돌한 파일 수이고, `손`은 7절의 기록으로 풀리지 않은 파일 수다. 파일 이름과 다루는 방법은 10.2절에 있다.

| 브랜치 | 예행에서 합친 커밋 | 확인한 마지막 커밋 | 새 커밋 | 충돌 | 손 |
| --- | --- | --- | --- | --- | --- |
| fx-verdict-6 | `7a85efc65` | `9e123be01` | 9 | 0 | 0 |
| fx-verdictout-1 | `ed5946357` | `2fdcb69fe` | 37 | 0 | 0 |
| fx-linehard-1 | `a3b21670e` | `7b85150ba` | 20 | 7 | 7 |
| rc-line-1 | `ab860c5b5` | `e15666285` | 11 | 6 | 5 |
| ds-capturebind-1 | `7b5539e4c` | `11a4daee8` | 2 | 0 | 0 |
| rc-drift-1 | `6961ff349` | `97319d99c` | 4 | 17 | 11 |
| ft-regionalign-1 | `3449078d3` | `cd0b0d198` | 2 | 5 | 4 |
| rc-admin-1 | `b211a494d` | `0f9d71073` | 13 | 8 | 6 |
| rc-perf-1 | `910447682` | `382e2ab8c` | 13 | 21 | 13 |
| ft-lineorig-1 | `fc4183960` | `7132e618c` | 6 | 11 | 9 |
| ft-linetime-1 | `c79317f14` | `c79317f14` | 0 | 10 | 4 |
| rc-guard-1 | `f8dba4026` | `6f7f64cd5` | 7 | 30 | 21 |
| rc-astra-1 | `c7cc045b7` | `b5c94b7f5` | 11 | 24 | 22 |
| rc-explain-1 | `59317d6bf` | `59317d6bf` | 0 | 5 | 3 |
| au-manual-a | `784363f97` | `5ec75199e` | 10 | 11 | 7 |
| ft-adminops-1 | `d033f155b` | `05d6e5c07` | 5 | 24 | 13 |
| ft-upgradecmp-1 | `d7cd1b7ff` | `f0c04e227` | 1 | 20 | 11 |
| ft-evalsheet-1 | `d1d45a2ec` | `d1d45a2ec` | 0 | 10 | 6 |
| ft-resultcounts-1 | `8f6f4d178` | `8f6f4d178` | 0 | 10 | 9 |
| ft-labelask-1 | `a30b2e500` | `8bda764ef` | 1 | 10 | 2 |
| ds-simple-1 | `3c4e95ae4` | `178f277cc` | 1 | 6 | 2 |
| au-copy-1 | `f16cecd12` | `70ad9440d` | 24 | 40 | 25 |
| au-manual-b | `ca80c9f8f` | `ca80c9f8f` | 0 | 8 | 4 |
| iv-burden-1 | `fefffacf1` | `66107ae6b` | 7 | 0 | 0 |
| ds-photohold-1 | `7b181bf15` | `4412747bc` | 2 | 0 | 0 |
| ft-burdenguide-1 | `a1691f4de` | `c39a98bb1` | 6 | 0 | 0 |
| fx-flaky-2 | `ffe17192a` | `58a588555` | 1 | 1 | 0 |

확인한 뒤에도 커밋이 더 올라온 브랜치: fx-verdictout-1 `4ed4af5ba`, fx-linehard-1 `2de91aee5`, rc-perf-1 `b068b9be8`, rc-astra-1 `6ff816569`, ft-resultcounts-1 `0b4f923fc`, ft-labelask-1 `bd5bda9ee`, ds-simple-1 `c0ff9dd8e`, au-copy-1 `7b22f13e4`. 이 커밋들은 보지 않았다. 줄기를 만들기 직전에 모의를 다시 돌린다.

새 fx-verdictout-1에는 `pass_stops.py`가 있다. 합격을 지금 내보내도 되는지는 여기에서만 묻기로 정해졌다(담당자 결정). fx-linehard-1의 `automatic_pass_stop`은 그 조건으로 옮긴다(10.1절).

## 3. 작성자별로 할 일

위에서부터 급하다. 줄 번호는 따로 적지 않으면 그 브랜치의 현재 마지막 커밋 기준이다. `예행` 표시는 예행에서 이미 해 둔 것이라 그 커밋을 보고 옮기면 된다는 뜻이다.

### fx-verdictout-1

1. `copy_verdict`와 `pass_stops`의 조건에 모델 파일이 그대로인지 묻는 조건을 넣을 자리를 둔다. rc-perf-1의 `model_binding.pass_stop`(`backend/api/v2/model_binding.py:72`)을 부르는 제품 코드가 합친 뒤에도 하나도 없다. 모델 파일이 바뀐 뒤에도 예전 합격이 합격 폴더로 복사된다.
2. `pass_stops.Stops`와 fx-linehard-1의 `line_inference.automatic_pass_stop`이 같은 질문에 따로 답한다. 라인 기록은 `automatic_pass_stop`을 부르고 자기 조건을 다시 쓰지 않는다.
3. `inspection_counts.index_decided`(`backend/api/v2/inspection_counts.py:45`)는 `reviewer` 열이 없는 예전 검사 파일에서 `no such column: reviewer`로 멈춘다. 자기 브랜치에서도 `test_inspection_runs.py`의 두 시험이 실패한다. 열이 있는지 먼저 확인한다(원칙 G).
4. 자기 브랜치만으로도 실패하는 시험: `test_inspection_runs.py` 6개, `test_review_verdict_fixes_2026_12_18.py` 2개(4.3절). 같은 사진 판정 둘이 겹치는 시험은 `_commit_review` 안에서 `store.metadata`를 읽게 되어 시험의 대기 지점과 맞지 않는다.
5. `project_removal._open_work`(:59)와 `team_upgrade_precheck.py:292`는 지금의 비율이 0이면 두 사람 확인 대기를 세지 않는다. 한 번 추첨한 사진은 비율을 낮춰도 대기다. `review_claims.checking`으로 묻는다.
6. `inspection.py:2415`의 문장이 아직 `재검 대기`다. au-copy-1의 이름은 `확인 대기`다.
7. 담당자가 정할 일: 다툼을 정리하는 합격이 검사 사진에서는 사진을 연 기록을 요구하고 라인 사진에서는 요구하지 않는다.

뒤에서 해 주는 일: 결정 통보(`_answered`)는 fx-linehard-1이 자기 차례에 `automatic_pass_stop`으로 바꾼다. 다만 폴더 검사와 실시간 검사의 통보는 변화 감지와 검사 영역의 정지를 묻지 않는다. 새 커밋의 `pass_stops`가 이것을 덮는지 확인한다.

### fx-linehard-1

1. `automatic_pass_stop`(`backend/api/v2/line_inference.py:534`) 또는 `_own_pass_held`(:479)에서 `model_binding.pass_stop`을 묻는다. 시험은 `test_integration_seams_2026_12_22.py::test_a_resend_asks_whether_the_model_files_are_still_those_of_the_pass`(지금은 예상 실패)다. rc-perf-1보다 먼저 합치므로 rc-perf-1 차례에 넣어도 된다.
2. `show_standing_pass`(:579)가 읽기 오류를 삼킨다. 알 수 없을 때 목록이 합격으로 보인다(원칙 F).
3. 사람이 합격으로 판정한 촬영 미확인 기록: 재전송은 재검인데 장부의 판정은 합격이다. fx-verdictout-1의 새 커밋이 같은 방향으로 고쳤으므로 문장과 시험을 맞춘다.
4. 이어받을 `decisionId`가 없는 기록에서 `line_answers.take`(`line_answers.py:312`)가 `KeyError`로 멈춘다. 예전 시험 여러 개가 이 때문에 실패한다.
5. 촬영 정보가 없는 요청, 큰 파일, 16비트 사진의 거절 시험과 시운전 시험 3개가 자기 브랜치에서 실패한다(4.3절). `test_assistant_decision_preview.py`의 라인 승인 시험에는 `modelVerdict`가 필요하다. `예행`
6. 같은 키의 재전송을 이제 HTTP 200 재검으로 답한다. 다른 브랜치의 시험과 설명서가 409를 기다리던 곳은 예행에서 고쳤다. `test_crosscheck_mutation_2026_12_17.py::test_a_replayed_line_pass_of_a_model_no_longer_designated_is_refused`는 자기 브랜치에서도 실패하므로 자기 브랜치에서 고친다.
7. `keep_line_photo` 호출은 ft-lineorig-1의 `line_originals`로, 보류를 시험하는 코드는 `drift_watch.evaluate_inputs`와 `place`로 옮긴다. 두 브랜치의 차례에 고치면 된다. `test_line_prerequisites_2026_12_22.py`의 `drift_reaches_the_hold`는 비교 기준을 덮어쓰지 않아야 한다. 덮어쓰면 그것만으로 자동 합격이 보류된다. `예행`
8. `test_crosscheck_verdict_round5_2026_12_22.py::test_old_named_part_replay`는 예전 판을 흉내 낼 때 `_pass_refused`도 꺼야 한다. `예행`
9. 보류를 적는 동안의 답이 두 곳에서 정해진다. rc-drift-1의 저장소가 먼저 알면 사유가 `drift_calculation_failed`, `line_stops`가 먼저 알면 `stop_unconfirmed`다. 둘 다 재검이라 안전하지만, 앞의 문장은 "계산하지 못했다"여서 사실과 다르다. 어느 사유를 보일지 rc-drift-1과 정한다.
10. **정해졌다.** 확인한 미검이 있어 자동 합격이 닫히면, 예행의 `show_standing_pass`는 그 모델의 지난 자동 합격을 모두 장부 목록에서 재검으로 보였고(시험에서 63건) 확인 목록에는 넣지 않았다. 정지는 기록을 고치지 않고 이유를 옆에 적는다는 결정에 따라 새 fx-linehard-1(`7b85150ba`)이 고쳤다. 줄기에서는 새 규칙을 쓴다.
11. `test_verdict_enumeration.py::test_real_stack_every_sequence_on_a_line_record`가 10번 때문에 자기 브랜치에서도 실패한다. 예행은 목록의 첫 답(`changedAfterFirstReply.firstVerdict`)을 저장된 판정과 비교하고, 재전송은 `current_answer`만이 아니라 제품처럼 `_pass_refused`까지 묻게 고쳤다. `예행`

### rc-line-1

1. `test_crosscheck_line_server_2026_12_22.py`는 fx-linehard-1의 시험과 여섯 곳에서 충돌한다. 응답이 409에서 200 재검으로 바뀐 것이 이유다. 새 커밋 `8e80ab1fc`가 이미 맞췄다.
2. `CAPTURE_UNPROVEN`이 fx-linehard-1의 `line_answers`와 두 벌이다. 서버 쪽은 `line_answers`의 것만 쓴다.
3. 게이트웨이가 `handshake.py`를 같은 폴더에서 읽고, 판정을 받은 뒤 `frames.folder`와 `frames.acknowledged`를 쓴다. rc-drift-1의 시험용 카메라에는 둘 다 없었다. `예행`

### ds-capturebind-1, iv-burden-1, ds-photohold-1, ft-burdenguide-1, fx-verdict-6

충돌이 없다. iv-burden-1이 저장을 그만둔 `trainingMissBudget`을 `classification_gate.py:114`가 아직 나열하지만 동작에는 영향이 없다. ds-photohold-1의 시험 하나는 양품 이름표를 정할 때 읽은 번호를 함께 보내야 한다(ds-simple-1). `예행`

### rc-drift-1

1. `drift_watch.beginning`(`backend/api/v2/drift_watch.py:439`)의 `begun["seq"]`는 운영 모델이 없는 프로젝트에서 `KeyError`로 멈춘다. 저장된 시작 정보가 없으면 모델 번호 `None`끼리 같다고 보기 때문이다. 그 프로젝트는 확인할 때마다 "Drift watch unavailable"을 남긴다. `begun.get("seq")`로 바꾼다. 자기 브랜치에도 있는 결함이다.
2. `ledger_schema`(:489)가 부른 쪽의 거래를 연 채로 돌려준다. 다음에 거래를 시작하는 코드가 멈춘다. `예행`(`06c5dca23`)
3. 사람의 의견을 `field_evidence._stated`(:693)와 `defect_stands`(:742)로 따로 읽는다. 원칙 A에 따라 `opinions.py`의 함수를 부른다.
4. 재전송 거절(409)은 200 재검이 되고, 보류 중 `판정별 폴더로 복사`는 거절이 아니라 `재검` 폴더로 간다. 설명서 `drift-watch.md`의 두 문장과 시험을 맞췄다. `예행`
5. `HELD_REASONS`가 `field_evidence.py:34`와 `report_cover.py:21`에 두 벌이다. 다른 브랜치가 사유를 더할 때 한쪽만 늘어난다.
6. `test_drift_intake.py`의 재전송 시험 5개를 200 재검에 맞췄다. `예행`
7. `pass_progress.conditions`(`backend/api/v2/pass_progress.py:178`)의 변화 감지 줄은 보류만 묻는다. 비교 기준이 없거나 모으는 중인 것도 `drift_watch.unwatched(…, ANY_INPUT)`으로 묻는다. 묻지 않으면 표에는 충족인데 합격은 보류다. `예행`
8. 담당자가 정할 일: 이미 끝난 보류 중에 접수한 사진을 사람이 합격으로 판정했을 때 합격으로 둘지.

### ft-regionalign-1

1. `drift_watch.overlaps` 호출 네 곳(`inspection.py:494`, `:746`, `line_inference.py:367`, `:591`)은 rc-drift-1이 없앤 함수다. 접수 때 저장한 값으로 묻는 새 함수로 바꾼다. `예행`
2. 가린 곳 조건을 `copy_verdict.CONDITIONS`에 넣는다. 복사는 자기 조건을 따로 두지 않는다. `예행`
3. `inspection_region_hidden`을 두 `HELD_REASONS`에 모두 넣는다. 설정을 읽지 못하면 재검이다. `예행`

### rc-admin-1

1. `test_crosscheck_allowed_folders_round2_2026_12_22.py::test_restart_after_publish_before_recheck`는 합친 뒤 **실패하지 않고 끝없이 멈춘다**. 사본 이름을 정하는 함수가 프로젝트 잠금 안에서 불리게 되었는데 시험이 그 안에서 판정을 보내기 때문이다. 전체 시험을 돌리면 여기서 선다. 끼어드는 지점을 `copy_records.Output.wrote`로 옮겼다. 같은 파일의 `test_retention_holds_destination`은 ft-adminops-1이 정리 작업을 서버 시작 때 이미 돌리므로 다시 시작시키는 방법을 바꿨다. `test_copy_receipts_2026_12_22.py`의 게시 직전 시험 2개는 없어진 `inspection._stopped_before_publication` 대신 `watch_copy_label`에 끼어든다. `예행`
2. 합격 사본의 예고와 영수는 rc-drift-1의 잠금 안에서 해야 해서 `inspection.copy_watch_results`에 풀어 썼다. 그래서 이 브랜치가 `live_copies`로 옮긴 `StagedCopy`, `record_copy`, `finish_earlier_attempt`를 부르는 코드가 없다. `StagedCopy.publish`가 rc-drift-1의 `drift_gate.commit`을 받게 하고 예행의 풀어 쓴 코드를 그것으로 바꾼다. 느린 사본 쓰기는 지금처럼 잠금 밖에 둔다.
3. 쓴 사본의 기록이 두 벌이다(`live_copies`의 예고와 영수, au-manual-a의 `copy_records`). 앞은 합격을 거두어들이는 데, 뒤는 보관 기간이 지난 사본을 지우는 데 쓴다.

### rc-perf-1

1. `model_binding.pass_stop`을 아무도 부르지 않는다. fx-linehard-1과 fx-verdictout-1이 부를 때까지 이 보호는 재전송과 복사에 없다.
2. 멈춘 검사를 찾는 자기 코드는 버리고 앞 브랜치의 것을 쓴다. 측정 스크립트의 `administrator`와 `register_folder`도 두 벌이었다. `예행`
3. `test_crosscheck_perf_round2_2026_12_22.py`의 예상 실패 표시 C5, C10은 fx-linehard-1이 원인을 없앴다. `예행`
4. `watch_superseded`가 새 모델의 `driftSeen`을 함께 넘겨야 한다. `예행`

### ft-lineorig-1

1. `line_answers`의 사진 보관 호출 네 곳, `carried.py`의 직접 읽기, `evidence_url`의 인자 세 개를 새 저장소에 맞췄다. `예행`
2. 뒤에 오는 rc-explain-1, ft-upgradecmp-1, ft-evalsheet-1과 앞의 rc-guard-1이 여전히 `field_images`를 직접 읽거나 쓴다. 각 차례에 `kept_line_photos`로 바꾼다.
3. `test_verdict_enumeration.py`의 라인 모형은 원장이 없으므로 `carried.is_kept_soon`을 대신해 주어야 한다. `test_crosscheck_lineorig_2026_12_22.py`의 두 시험은 두 번째 사람에게 보인 번호(rc-guard-1)를 읽어 보내야 한다. `예행`
4. `test_review_verdict_fixes_2026_12_18.py`의 두 시험(이전 판의 라인 합격)은 `field_images` 표가 없어 자기 브랜치에서도 실패한다. `test_crosscheck_existing_linehard_2026_12_22.py::test_unreadable_after_scoring_requires_statement`도 같은 이유다. `예행`
5. `test_line_originals_ledger.py::test_every_decision_that_is_not_final_is_refused_in_the_same_words`도 두 번째 사람에게 보인 번호를 보내야 한다. `test_line_capture_evidence.py::test_an_unproven_photo_is_no_learning_candidate[재검]`은 거절 코드가 `original_unavailable`에서 `line_not_confirmed`로 바뀐다. 둘 다 거절하므로 뜻은 같다. `예행`

### ft-linetime-1

1. 합친 제품이 쓰는 사유 34개가 시간 기록의 분류표에 없다. `test_line_timing.py::test_every_reason_of_the_product_is_placed`와 `::test_what_rewrites_a_reason_and_what_finds_a_decision_are_placed`가 실패한다. 분류는 작성자가 정할 일이라 고치지 않았다. 목록은 부록 B에 있다.
2. 보류 중의 재전송이 409가 아니라 200 재검이다. 시험 3개를 맞췄다. `예행`
3. `/line-response`의 값은 시각에 따라 바뀐다. 두 프로젝트의 응답을 비교하는 rc-guard-1의 시험에서는 뺐다.

### rc-guard-1

1. 두 번째 사람에게 첫 판정을 가리는 규칙이 합친 뒤 세 곳에서 새었다. 예행에서 고쳤고 시험이 있다(4.1절의 1~3).
   - `access.FIELD_FIGURES`(`backend/api/v2/access.py:167`)에 rc-drift-1의 `caughtParts`, `missedRecords`, `missedRecordsOfOtherRules`, `missUnknownRecords`를 더한다.
   - `decision_records.without_hidden`(:797)은 삭제한 검사의 대기 중 합격을 두 번 센다.
   - `reviewCount`는 fx-verdictout-1의 새 커밋이 고쳤다. 그 커밋과 합칠 때 예행의 수정(`inspection.status`의 `review_count += len(hidden)`)을 **함께 넣지 않는다**. 두 번 센다.
2. `access.second_checks`(:152)는 fx-verdict-6의 `review_claims.checking`을 부르게 한다. `blind_reader`는 `access`와 ft-resultcounts-1의 `review_claims`에 두 벌이다.
3. 사진을 연 뒤에만 합격할 수 있으므로 다른 모든 브랜치의 합격 시험이 `photo_shown.look`을 먼저 불러야 한다. 예행은 `backend/tests/conftest.py`의 임시 장치로 넘겼다. 진짜 통합에는 넣지 않는다. 고칠 시험은 부록 C에 있다.
4. `photo_shown.keep_line_photo`가 예전 `field_images`에 쓴다. ft-lineorig-1의 저장소로 바꾼다.
5. 담당자가 정할 일: 라인 사진이 하나라도 판정 전이면 현장 확인 요약이 관리자가 아닌 사람에게 403이다. 라인이 도는 프로젝트에서는 사실상 늘 닫힌다. ft-evalsheet-1의 평가표도 같은 문을 쓴다.
6. 예상 실패 표시 3개(G5, G5b)는 앞 브랜치가 원인을 없앴다. `예행`
7. 두 번째 사람에게는 판정 기록의 이력을 통째로 비워 보낸다(`decision_records.py:887`). `test_review_pace_2026_12_20.py::test_blind_reader_and_manager_get_different_views`가 이력의 첫 줄을 읽던 것을 빈 이력으로 맞췄다. `예행`

### rc-astra-1

1. `check_second`와 `SECOND`(`decision_preview.py:160`, `:27`)는 rc-guard-1의 `require_own_screen`으로 바뀐다. 도우미는 두 번째 의견을 전혀 받지 않으므로 시험 3개의 기대가 바뀐다. `예행`
2. 합격을 승인하는 시험은 카드를 연 지 0.4초가 지나야 승인된다. 공용 함수 `finish`에서 기다리게 했다. `예행`
3. `designation.designate`(`backend/api/v2/designation.py`)가 미리 보기를 다시 읽으면서 **읽는 사이에 다른 관리자가 운영 모델을 바꾼 것을 놓친다**. `expectedActiveModelId`를 보내지 않은 요청은 409 `designation_changed` 대신 200으로 지정된다. `_reviewed`가 처음 읽은 운영 모델과 마지막에 읽은 것을 비교해 다르면 거절한다. 시험 `test_crosscheck_mutation_2026_12_17.py::test_designation_refuses_when_the_operating_model_changes_during_its_preview`가 자기 브랜치에서도 실패하며, 예행에서 고치지 않았다.
4. 같은 파일의 `test_drift_alerts_are_sent_only_for_the_operating_model`은 자기 브랜치에서도 실패한다. 시험의 상태에 `designationHistory`가 있어야 운영 모델로 인정된다. `예행`
5. `model_version.version`은 rc-perf-1의 `model_binding.fingerprint`와 같은 것을 다시 계산한다.
6. `test_review_claude_astra_round2_2026_12_22.py::test_lowering_the_percentage_keeps_the_decisions_the_card_said_keep_waiting`의 예상 실패 표시는 fx-verdict-6이 원인을 없앴다. 표시에 적힌 대로 지운다. `예행`

### rc-explain-1

1. `explanation_access`가 지금의 비율로 물어서 비율을 낮추면 가린 지도가 열렸다. `review_claims.checking`으로 바꿨다. `예행`
2. `_kept_picture`(:141)가 예전 저장소만 읽어 새로 보관한 라인 사진을 찾지 못했다. `kept_line_photos.kept_photo`로 바꿨다. `예행`
3. 비율을 0으로 낮춰도 대기 중인 사진이 있으면 이전 판의 미리 보기 지도는 계속 닫힌다. `test_explanation_access_2026_12_22.py`의 기대를 그렇게 바꿨다. 예상 실패 X5의 표시는 rc-perf-1이 원인을 없앴다. `예행`

### au-manual-a

1. `team_contents`의 목록은 다른 브랜치가 새 파일을 만들 때마다 늘어나야 한다. 빠지면 백업에 들어가지 않는다. 예행에서 빠져 있던 이름은 `server-settings`, `upgrade-comparison.json`, `photo-pixels.sqlite`, `evaluation-sheets`다. 마지막 것이 빠지면 저장한 평가표가 복원한 서버에서 모두 "손상"으로 보인다. 시험 `test_the_list_of_backup_contents_knows_what_other_branches_write`를 가져가고 새 이름이 생길 때 한 줄씩 더한다.
2. `administrator.md:534`, `:535`의 HTTP 409 두 줄은 거짓이 된다. 재전송은 200 재검이다. `예행`
3. `inspection_retention.mark_copy`와 `service_environment`의 예전 함수를 없앴는데 ft-adminops-1과 ft-upgradecmp-1이 부른다. 두 브랜치의 차례에 고친다.
4. rc-admin-1이 폴더를 등록하는 순간에 관리자 계정인지 다시 묻는다(`inspection_folders.still_administrator`). 계정 없이 등록하는 시험 `test_copy_retention_2026_12_22.py::test_overlapping_registrations_are_refused_in_both_directions`와 `test_crosscheck_deploy_2026_12_22.py::test_registered_input_inside_other_output[now]`는 그 물음을 대신해 주어야 한다. `예행`

### ft-adminops-1

1. `mark_copy` 호출(`inspection.py:2564`)과 `server_care._unsupported_folders`(:430)를 없앤다. au-manual-a는 기록으로 사본을 찾는다. `예행`
2. 예약 백업 시험(`test_server_care_2026_12_22.py`의 `timer`)은 au-manual-a 뒤에 `MODU_SERVICE_ENV`를 정해 주어야 한다. 정하지 않으면 백업이 거절되어 6개가 실패한다. `예행`
3. `test_a_project_whose_settings_cannot_be_read_refuses_the_whole_restore`는 예행에 넣은 커밋(`d033f155b`)에서 실패한다. 새 커밋 `8d3ed3be3`이 고쳤다.
4. `backup_schedule.rotate`(:273)와 `rotation_order`(:265)는 au-manual-a의 `backup_rotation` 때문에 아무도 부르지 않는 두 번째 사본이다. 지운다.
5. `service_environment._assignments`가 짝을 돌려주게 바뀌어, 백업 시각이 있는 서버의 모든 화면이 `AttributeError`로 멈출 뻔했다. `예행`
6. 담당자가 정할 일: 보관 기간을 정하기 **전에** 만든 사본도 지울지. 이 브랜치의 문구는 지우지 않는다고 했고 au-manual-a의 코드는 기록이 있으면 지운다. 문구를 코드에 맞췄다.
7. 예약 백업 폴더에 au-manual-a의 순서 기록 `order.json`이 함께 놓인다. `test_server_care_systemd_2026_12_22.py::test_two_requests_on_the_screen_make_one_backup_and_the_service_comes_back`은 `*.tar.gz`만 세어야 한다. `예행`

### ft-upgradecmp-1

1. 갱신이 실패했을 때: 이 브랜치의 자동 되돌림과 au-manual-a의 "멈춘 채로 둔다" 가운데 앞을 택했다. 되돌리는 길이 둘(`deploy/upgrade --return`, `deploy/rollback`)이다. 하나로 줄일지 정한다.
2. `docs/deploy.md`의 업그레이드 명령은 새 도구를 꺼내지 못해도 다음 줄로 넘어가 **빈 도구를 실행하고 성공으로 끝난다**. au-manual-a의 문서는 실패하면 그 종료 코드로 끝났다. `&&`로 이었다. au-manual-a의 시험이 찾는 문단도 바꿨다. `예행`
3. 비교 도구가 `field_images`만 읽어 새로 보관한 사진을 건너뛰었다. `예행`
4. `upgrade_return._missed`(:366)는 놓친 불량을 자기 방식으로 읽는다. rc-drift-1의 함수를 부른다. `files_digest`(`upgrade_comparison.py:309`)는 네 번째 모델 지문이다.

### ft-evalsheet-1

1. `opinions_held`(`evaluation_records.py:148`)와 `overruled`는 사람의 의견을 따로 읽는다. `opinions.py`를 부른다.
2. `require_unmasked_summary`(`evaluation_sheets.py:410`)는 없어졌다. `require_settled_photos(lines=True)`로 바꿨는데, 라인 사진이 판정 전이면 평가표도 닫힌다. `lines=False`가 뜻이었다면 rc-guard-1과 정한다.
3. 예측 화면에 더한 `progress`가 가린 숫자를 드러냈다. 함께 가렸다. `예행`

### ft-resultcounts-1

1. `operation_trends.FILL_REVISION`(:296)은 8이고 fx-verdictout-1은 9다. 진짜 통합에서는 둘보다 큰 수로 올린다. 같으면 예전 집계를 다시 세지 않는다.
2. 예상 실패 C1, C2, C8, C10은 앞 브랜치가 원인을 없애 표시를 뗐다. C1 가운데 "검사의 확인할 장수"만 남았고 fx-verdictout-1의 새 커밋이 고친다. `test_disagreement_and_settlement`는 다툼을 관리자가 정리하는 순서로 바꿨다. `예행`
3. `review_counts.verdict_now`(:40)와 그 `awaiting` 인자를 부르는 제품 코드가 없다. 대기는 `review_claims.unconfirmed_passes`가 정한다.

### ft-labelask-1

1. `web/e2e-team/label-confirmation.spec.ts:44`는 읽은 번호 없이 `normalLabel`을 바꾼다. ds-simple-1 뒤에는 409다. 예행에서 고치지 않았다.
2. `labelRenames`가 승인 대조의 항목 이름에 없어 `그 밖의 설정`으로 보인다.

### ds-simple-1

1. 뒤에 합친 브랜치의 시험 4곳이 번호 없이 양품 이름표를 바꿨다. `test_api_v2.save_good_label`로 옮겼다. `예행`

### au-copy-1

1. 다른 브랜치가 그동안 새로 쓴 문장에 `재검 대기`, `모자라`, `열 수 없`(허용의 뜻)이 다시 들어왔다. 모든 브랜치가 합쳐진 뒤 한 번 더 훑어야 한다. 순서상 마지막에 두는 것이 맞다.

### au-manual-b

1. 충돌 없이 합쳐졌지만 거짓이 된 문장이 7곳 있었다. 검사자 안내의 표와 이어받음과 복사 폴더, 자동 합격의 라인 예외, 용어집의 두 사람 확인, 품질의 비율, 변화 감지의 "막지 않습니다"다. `예행`
2. 5절의 표는 합친 제품을 보고 다시 만든다.

### fx-flaky-2

`web/e2e-http/trends.spec.ts`의 가져오기 한 줄만 충돌했다.

## 4. 합쳐야만 보이는 결함

### 4.1 예행에서 고친 것과 시험

| 번호 | 결함 | 만나는 브랜치 | 시험 |
| --- | --- | --- | --- |
| 1 | 두 번째 사람에게 보이는 확인할 장수가 첫 판정이 합격이면 0, 불합격이면 1이었다. 첫 화면의 다음 작업도 달라졌다 | fx-verdictout-1, rc-guard-1 | `test_review_claude_guard_2026_12_22.py::test_no_read_route_tells_the_second_person_which_verdict_is_hidden`, `::test_no_read_route_tells_it_for_a_live_inspection` |
| 2 | 삭제한 검사의 장수에서 대기 중 합격이 두 번 세어져 첫 판정이 드러났다 | fx-verdictout-1, rc-guard-1 | `test_first_opinion_unseen_2026_12_22.py::test_a_deleted_inspection_keeps_the_first_opinion_hidden` |
| 3 | 놓친 불량 기록 수가 첫 불합격을 드러냈다 | rc-drift-1, rc-guard-1 | `test_review_claude_guard_2026_12_22.py::test_no_read_route_tells_that_a_miss_was_charged` |
| 4 | 비율을 낮추면 가린 지도가 열렸다 | rc-guard-1, rc-explain-1 | `test_integration_seams_2026_12_22.py::test_a_map_stays_withheld_after_the_percentage_is_lowered` |
| 5 | 예측 화면의 진행 숫자가 가린 숫자를 드러냈다 | rc-guard-1, ft-evalsheet-1 | `…::test_the_progress_beside_the_forecast_is_hidden_with_the_field_figures` |
| 6 | 새 저장 파일 3개와 평가표 폴더가 백업 목록에 없어 복원하면 사라졌다 | au-manual-a와 ft-adminops-1, ft-upgradecmp-1, ft-evalsheet-1 | `…::test_the_list_of_backup_contents_knows_what_other_branches_write`, `test_crosscheck_evalsheet_2026_12_22.py::test_restore_of_older_backup` |
| 7 | 백업 시각이 있는 서버에서 설정을 읽다가 멈췄다 | au-manual-a, ft-adminops-1 | `…::test_the_backup_timer_reads_a_unit_with_an_environment_file` |
| 8 | 설명 지도와 갱신 비교가 새 저장소의 라인 사진을 찾지 못했다 | ft-lineorig-1과 rc-explain-1, ft-upgradecmp-1 | 각 브랜치의 기존 시험 |
| 9 | 되돌림이 자료를 옮긴 뒤에 설정 파일을 물어 멈췄다 | au-manual-a, ft-upgradecmp-1 | 각 브랜치의 기존 시험 |
| 10 | 자동 합격까지 남은 조건 표가 변화 감지를 `충족`으로 보이면서 실제로는 비교 기준이 없거나 모으는 중이라 모든 합격을 보류했다 | rc-drift-1, 요약의 `pass_progress` | `test_pass_progress.py::test_a_held_model_never_lists_every_condition_as_met` |

### 4.2 아직 열려 있는 것

- 모델 파일이 바뀐 뒤의 재전송과 복사를 막는 `model_binding.pass_stop`이 불리지 않는다. 예상 실패 시험 하나가 fx-linehard-1을 기다린다. **진짜 통합 전에 닫아야 한다.**
- `designation.designate`가 미리 보기를 다시 읽는 사이에 다른 관리자가 운영 모델을 바꾼 것을 놓친다(rc-astra-1). 확인 번호를 보내는 화면의 요청은 영향이 없고, 번호 없이 보내는 API 요청만 해당한다. 실패하는 시험이 이미 있다.
- 보류를 적는 동안의 사유가 사실과 다른 문장으로 보일 수 있다(3절 fx-linehard-1의 9). 판정은 재검이다.
- 담당자가 정할 일은 3절의 각 브랜치에 "담당자가 정할 일"로 적었다. 모두 다섯 가지다. 다툼을 정리하는 합격에 사진을 연 기록이 필요한지, 끝난 보류 중에 접수한 사진의 합격, 라인 사진이 대기 중일 때 닫히는 요약, 보관 기간을 정하기 전의 사본, 갱신을 되돌리는 길이다.

### 4.3 한 브랜치만으로도 실패하는 시험

예행이 만든 것이 아니며 고치지 않았다.

| 브랜치 | 시험 | 원인 |
| --- | --- | --- |
| fx-linehard-1 | `test_operations_stage2.py::test_model_change_before_line_publication_holds_non_field_pass`, `::test_model_change_during_line_inference_keeps_a_reject`, `::test_line_publication_checks_the_current_stored_evaluation_minimum`, `::test_current_controls_at_publication[none-OK-합격-line]`, `test_day_one_routing.py::test_role_change_between_prediction_and_publication_holds_folder_and_line`, `test_inspection_carry.py::test_the_line_answer_that_repeats_a_decision_is_taken_back_by_the_invariant_too` | 시험이 만든 기록에 `decisionId`가 없어 `line_answers.take`가 `KeyError`로 멈춘다 |
| fx-linehard-1 | `test_line_unjudgeable_photo_2026_12_22.py::test_a_request_that_names_no_part_and_no_request_key_stays_a_plain_refusal[16-bit-422]`, `[oversized-413]`, `test_line_commissioning.py::test_commissioning_requests_stay_out_of_production` | 이 브랜치만으로도 실패하는 것까지 확인했고 원인은 보지 않았다 |
| fx-verdictout-1 | `test_inspection_runs.py::test_legacy_status_counts_track_evidence_and_do_not_read_photo_rows`, `::test_existing_status_database_adds_an_index_for_reject_suspension_once`, `test_inspection_carry.py::test_status_cannot_combine_old_evidence_with_new_completion` | `index_decided`가 `reviewer` 열이 없는 검사 파일에서 멈춘다 |
| fx-verdict-6 | `test_inspection_runs.py::test_today_groups_returned_copies_and_opens_the_first_reviewable_photo[True]` | 비율을 올리면 확인을 기다리는 합격을 이어받은 사진이 바로 돌아온다. 원하는 규칙이고 시험이 예전 순서를 기다린다. 새 커밋이 시험을 고쳤다 |
| fx-verdict-6 | `test_inspection_runs.py::test_overlapping_review_commits_verify_every_revision_and_keep_both_ledgers_atomic[False]`, `[True]` | 확인할 때마다 프로젝트 설정을 읽어 시험의 대기 지점과 맞지 않는다. `2cba03e13`이 이어받은 판정일 때만 읽게 고쳤다. fx-linehard-1에는 예전 줄이 남아 있다 |
| fx-verdictout-1 | `test_review_verdict_fixes_2026_12_18.py::test_a_disputed_decision_returns_its_repeats_and_weighs_until_a_person_settles_it`, `::test_precheck_counts_a_repeat_of_a_decision_left_in_dispute` | 다툼이 있는 판정을 이어받은 사진의 사유가 `source_decision_waiting`으로 바뀌었고, 갱신 전 점검이 그 사유를 세지 않는 것으로 보인다 |
| ft-linetime-1 (합친 뒤) | `test_line_timing.py::test_every_reason_of_the_product_is_placed`, `::test_what_rewrites_a_reason_and_what_finds_a_decision_are_placed` | 분류하지 않은 사유 34개(부록 B). 작성자가 정한다 |
| rc-astra-1 | `test_crosscheck_mutation_2026_12_17.py::test_designation_refuses_when_the_operating_model_changes_during_its_preview` | 3절 rc-astra-1의 3 |
| ft-adminops-1 | `test_server_care_2026_12_22.py::test_a_project_whose_settings_cannot_be_read_refuses_the_whole_restore` | 새 커밋 `8d3ed3be3`이 고쳤다 |

이 표의 `reviewer` 열, `today` 시험, 겹치는 확인 두 건의 원인은 첫 전체 시험의 분류(10.7절)에 따라 바로잡았다. 중간 기록에서는 셋을 모두 fx-verdictout-1의 것으로 적었다.

## 5. 합친 뒤에도 두 벌인 것

| 뜻 | 있는 곳 | 실제로 불리는 것 |
| --- | --- | --- |
| 저장된 합격을 지금 내보내도 되는가 | `line_inference.automatic_pass_stop`, `copy_verdict.CONDITIONS`, fx-verdictout-1 새 커밋의 `pass_stops.Stops` | 라인 응답과 통보는 첫째, 사본은 둘째. 셋째는 예행에 없다 |
| 사람의 의견이 불량으로 서 있는가 | `opinions.py`, `field_evidence._stated`/`defect_stands`, `evaluation_records.opinions_held`/`overruled` | 셋 모두 자기 화면에서 불린다 |
| 두 사람 확인을 하는 프로젝트인가 | `review_claims.checking`, `access.second_checks` | 둘째가 첫째를 부른다 |
| 첫 판정을 가릴 사람 | `access.blind_reader(project, state, actor)`, `review_claims.blind_reader(request, state)` | 둘 다. 요청에 저장한 같은 값을 읽는다 |
| 모델 파일의 지문 | `model_binding.fingerprint`, `model_version.version`, `explanations.model_record`, `upgrade_comparison.files_digest` | 넷 모두. 서로 비교하지는 않는다 |
| 쓴 사본의 기록 | `live_copies`의 예고와 영수, `copy_records` | 둘 다(쓰임이 다르다) |
| 실시간 사본의 게시와 영수 | `inspection.copy_watch_results` 안의 코드, `live_copies.StagedCopy`/`record_copy`/`finish_earlier_attempt` | 첫째만 |
| 백업 순환 | `backend.backup_rotation`, `backup_schedule.rotate`/`rotation_order` | 첫째만 |
| 갱신을 되돌리는 길 | `deploy/upgrade --return`, `deploy/rollback` | 둘 다 |
| 내보내지 않는 이유의 열 이름 | 새 fx-verdictout-1의 `pass_stops.HEADING`(`지금 합격으로 내보내지 않는 이유`), ft-regionalign-1의 `report_cover.STOP_COLUMN`(`지금은 합격으로 내보내지 않는 이유`) | 예행에는 둘째만. 줄기에서는 둘이 함께 들어온다 |
| 자동 합격 보류 사유 | `field_evidence.HELD_REASONS`, `report_cover.HELD_REASONS` | 둘 다 |
| 촬영을 확인하지 못한 사유 | `line_answers.CAPTURE_UNPROVEN`, 게이트웨이의 같은 값 | 서버와 게이트웨이가 하나씩 |
| 보류나 불합격을 적는 중이라는 표시 | `line_stops`의 알림, `drift_gate`의 `found` | 둘 다. 먼저 읽힌 쪽이 사유를 정한다 |
| 대기 중 판정의 표시 | `review_claims.unconfirmed_passes`, `review_counts.verdict_now` | 첫째만 |

## 6. 시험

결과는 세 곳에서 나왔다. 어느 수가 어디 것인지 따로 적는다.

| 어디 | 커밋 | 범위 | 결과 |
| --- | --- | --- | --- |
| 개발 서버 | `046870a48` | 합친 브랜치들이 바꾼 백엔드 시험 파일. 65개를 시작했을 때 담당자의 승인을 받아 멈추었다 | 끝난 파일 61개: 1,627개 통과, 28개 실패, 5개 건너뜀, 12개 예상 실패. 실패가 없는 파일 49개 |
| GitHub의 분할 시험(4코어, GPU·격리된 학습 실행기·서버의 모델 파일 없음) | `30de03781` | 백엔드 전체 | 12,686개 가운데 12,448개 통과, 67개 실패, 오류 10개, 예상 실패 31개, 건너뜀 130개. 바뀐 시험 파일 158개는 모두 여기에서 돌았다 |
| GitHub의 같은 시험 | `b7b1ccc33`(시작점) | 백엔드 전체와 브라우저 시험 | 10,752개 가운데 10,546개 통과, 8개 실패, 예상 실패 29개, 건너뜀 169개 |
| 개발 서버 | `d6f7e04a4` | 화면 전체 | 10.5절 |
| 개발 서버 | `d6f7e04a4` | `test_rehearsal_corrections_2026_12_23.py` | 4개 통과, 2개 예상 실패 |
| 개발 서버 | `dcd973a87` | 합친 규칙에 맞춘 시험과 앞에서 실패한 시험. 파일 8개는 전부, `test_crosscheck_deploy_2026_12_22.py`는 1개, `test_verdict_enumeration.py`는 라인 기록 2개 | 121개 모두 통과 |
| GitHub(고른 파일만) | `d6f7e04a4` | 서버가 멈춘 뒤 바뀐 시험 파일, 끊긴 파일 네 개, 시간을 넘긴 파일. 모두 20개 | 490개 통과, 5개 실패, 오류 1개, 예상 실패 2개, 10개 건너뜀. 실패는 갱신 도구의 기다림 1개(아래 바로잡음), 이상 영역 엔진이 없는 기계 3개, ft-adminops-1의 새 커밋이 고친 것 1개다. 오류 1개는 이 기계에서 서비스 권한을 줄일 수 없어서 난 것이다 |

- **멈출 때 끊긴 파일은 네 개다**: `test_automatic_training.py`, `test_crosscheck_labelask_2026_12_22.py`, `test_crosscheck_lineorig_round2_2026_12_22.py`, `test_crosscheck_linetime_2026_12_22.py`. 담당자에게 처음에 한 개라고 적은 것은 틀렸다.
- 서버의 실패 28개는 모두 원인을 찾았다. 합친 규칙에 맞추어 고친 시험(`a3f4f6729`까지), 자기 브랜치에서도 실패하는 것(4.3절), 부하가 100을 넘을 때 시간을 넘긴 것으로 나뉜다. 시간을 넘긴 것은 `test_assistant_product_journeys.py` 2개와 `test_crosscheck_paths.py`의 `test_real_model_passes_nothing_by_itself…[segmentation-masks-True]`다.
- **바로잡음.** `test_crosscheck_deploy_2026_12_22.py::test_upgrade_receipt_matches_real_archive`를 처음에 서버 부하 탓으로 적은 것은 틀렸다. ft-upgradecmp-1의 `deploy/upgrade`가 서비스의 대답을 300초까지 기다리는데, 이 시험의 대역은 서비스를 시작하지 않는다. 한가한 기계에서도 실패한다. `MV_UPGRADE_START_WAIT=0`을 넣은 두 시험(`test_upgrade_receipt_matches_real_archive`, `test_the_upgrade_tool_keeps_them_and_prints_the_numbers`)은 예행(`dcd973a87`)에서 개발 서버로 돌려 통과했다(각각 19초).
- GitHub에서 실패한 77개는 다른 작업자가 나누었다(`docs/rebuild/ci-first-runs-2026-12-23.md`, 브랜치 `JaeHongChoe/ci-triage-1`의 `ac5200310`): 병합 43개, 기계 31개, 불안정 1개, 지울 표시 1개, 예행에만 있는 것 1개. 병합 탓인 것에 대한 답은 10.7절에 있다.
- `KeyError: 'id'`로 끝나는 시험은 이상 영역 프로젝트를 만든다. ds-simple-1부터 이 프로젝트에는 설치된 엔진이 필요하므로 Mac과 GitHub에서 실패하고 개발 서버에서는 통과한다(10.7절의 병합 21).
- 브라우저 시험은 `30de03781`에서 하나도 시작되지 않았다. 형 검사가 먼저 실패하기 때문이다(10.5절).
- `integrations/tests`는 GitHub의 Linux에서 16개가 실패했다. 원인은 위 문서의 2.3절에 있다. 예행에서 따로 돌리지 않았다.

## 7. 기록한 해소를 다시 쓰는 방법

충돌한 파일 **215개**의 해소를 저장소 공용 `rr-cache`에 남겼다(같은 충돌을 두 번 만난 파일은 하나로 저장된다). 기록은 파일 단위이며, 파일 안의 충돌이 모두 같을 때만 다시 쓰인다. 작성자의 브랜치가 그 파일의 충돌 구역 근처를 바꿨으면 다시 쓰이지 않는다.

자기 브랜치에서 앞선 줄기를 합칠 때 이렇게 한다. 설정은 바꾸지 않는다.

```sh
git -c rerere.enabled=true -c rerere.autoUpdate=true merge --no-ff <합칠 브랜치>
git -c rerere.enabled=true rerere status      # 여기 남은 파일만 손으로 해소한다
git diff --check && git diff HEAD --stat      # 다시 쓴 해소도 읽어 본다
```

기록을 남긴 뒤 21번의 충돌 있는 합치기를 처음부터 다시 해 보았다. 충돌한 파일 215개가 모두 기록에서 풀렸고 손으로 풀 것은 남지 않았다. 그 가운데 12개는 합치기 커밋의 내용이 아니라 **나중에 바로잡은 내용**으로 기록했다. `drift_watch.py`, `operations_status.py`, `carried.py`, `decision_records.py`, `access.py`, `drift-watch.md`, `administrator.md`, `web/src/api/projectAccess.ts`, `test_operating_model.py`, `test_crosscheck_paths.py`, `test_verdict_enumeration.py`, `test_review_pace_2026_12_20.py`다. `docs/deploy.md`의 나중 수정은 기록에 넣지 못했다(git이 이 파일의 기억된 해소를 지우지 못한다). 재생하면 합치기 커밋의 내용이 나오므로 예행의 마지막 상태에서 가져온다. `inspection.py`는 새 fx-verdictout-1과 두 번 세게 되므로 일부러 예전 해소를 두었다.

이 확인은 예행에서 합친 커밋끼리의 결과다. 작성자가 그 뒤에 고친 파일은 2절의 표처럼 다시 충돌할 수 있다.

기록은 충돌한 파일에만 있다. 충돌하지 않았지만 고친 것은 예행 브랜치의 합치기 커밋과 그 뒤의 `Rehearsal …` 커밋에서 옮긴다. `git show --stat <커밋>`으로 파일을 보고 `git cherry-pick -n <커밋>`으로 가져온다.

## 8. 진짜 줄기를 만들 때

1. 순서는 이 기록과 같다. ds-driftgate-1은 넣지 않았다.
2. 생성 파일(`src/renderer/services/generated/apiTypes.ts`, `web/src/api/generated.ts`, `docs/rebuild/assistant-coverage.md`)은 손으로 합치지 않는다. 합칠 때는 앞쪽 것을 두고, 화면 확인을 하기 전에 `scripts/generate_api_types.py`, `generate_web_api_types.py`, `generate_assistant_coverage.py`를 돌려 그 병합의 이음매 커밋에 넣는다. 예행에서는 끝에 한 번만 돌렸는데, 그러면 병합마다 하는 형 검사가 예전 형으로 돈다.
3. 합칠 때마다 `python -c "import backend.team_server"`와 이름 대조를 먼저 한다. 충돌 없이 합쳐진 파일이 없어진 함수를 부르는 일이 가장 많았다.
4. 병합마다 10.1절의 이음매 커밋을 끝내고 10.5절의 화면 확인이 통과한 뒤에 다음 브랜치를 합친다.
5. 시험이 멈추면 `-o faulthandler_timeout=240`이 멈춘 곳을 적어 준다.
6. `backend/tests/conftest.py`의 임시 장치는 넣지 않는다.

## 9. 확인하지 않은 것

- 전체 백엔드 시험을 개발 서버에서 돌리지 않았다. GitHub의 분할 시험이 대신한다(6절).
- 브라우저 시험(Playwright)은 형 검사가 먼저 실패해 시작되지 않았다. `web/e2e-team/label-confirmation.spec.ts:44`는 읽은 코드로 보아 실패한다.
- 10.3절에서 코드로 확인했다고 적은 것은 새 브랜치에서 돌려 보지 않았다.
- 10.1절의 이음매 가운데 임시로라도 만들어 본 것은 GPT 6, 7, 9, 10뿐이다. 나머지는 계획이다.
- Windows에서 돌리지 않았다. 게이트웨이 설치 묶음도 실제로 설치해 보지 않았다.
- 실제 자료 폴더의 이전, 백업, 갱신을 하지 않았다. 시험이 만든 폴더에서만 확인했다.
- 2절의 새 커밋은 예행 브랜치에 합치지 않았다. 별도 저장소에서 합쳐 충돌만 보았고, 그 결과로 시험을 돌리지 않았다.
- 설명서와 화면의 문장은 충돌한 곳과 거짓이 된 것을 찾은 곳만 읽었다. 모든 쪽을 다시 읽지는 않았다.
- 27개 브랜치를 따로 검토하지 않았다. 찾은 결함은 합치면서 부딪힌 것이다.

## 10. 재사용 전 바로잡을 것 (Corrections before replay)

2026-12-23에 독립 검토(`review-gpt-integration-rehearsal-2026-12-23.md`, 중대 8건과 경미 2건, 아래에서 `GPT 1`~`GPT 10`)와 첫 전체 시험의 결과를 받아 더했다. **7절의 기록을 그대로 재생하는 것만으로 줄기를 만들지 않는다.** 예행 브랜치의 제품 코드는 내 해소가 떨어뜨린 가져오기 한 줄(웹 2) 말고는 고치지 않았다. 수리는 줄기에서 한다.

### 10.1 병합 순서별 표

**이 표는 판정 규칙을 줄이기 전의 브랜치로 만들었다.** 6, 7, 12, 13, 14, 18, 19번의 일부는 10.6절에 적은 대로 빠지거나 바뀐다.

각 병합 커밋 바로 뒤에 이음매 커밋을 따로 둔다. 그 병합에 적힌 시험은 엄격한 예상 실패 표시를 단 채 가져와 이음매 커밋에서 표시만 지운다. 기대값은 바꾸지 않는다. 다음 브랜치는 그 시험이 통과한 뒤에 합친다. `표`는 `test_one_verdict_at_every_exit.py`의 표다.

마지막 칸은 충돌한 파일의 기록을 쓸 수 있는지를 `그대로 / 다시 쓴 뒤 수정 / 손으로 / 다시 만든다`의 파일 수로 적었다. 파일 이름은 10.2에 있다.

| 순서 | 브랜치와 확인한 커밋 | 이음매 커밋에서 닫을 것 | 가져올 시험 | 읽을 작성자 | 해소 기록 |
| --- | --- | --- | --- | --- | --- |
| 1 | fx-verdict-6 `9e123be01` | 새 fx-verdictout-1에 들어 있어 따로 합칠 것이 없다. 설명서 시험의 문장(웹 10)은 새 커밋이 고쳤다 | - | fx-verdictout-1 | 0 / 0 / 0 / 0 |
| 2 | fx-verdictout-1 `2fdcb69fe` | 통보·사본·목록·내려받기는 이미 `pass_stops.Stops`에 묻는다. 뒤의 병합이 조건을 더할 자리만 확인한다 | `test_one_verdict_at_every_exit.py`(표) | fx-verdictout-1 | 0 / 0 / 0 / 0 |
| 3 | fx-linehard-1 `7b85150ba` | `inspection.py`에서 `carried.copy_reason`의 `state`는 판정 정리 브랜치 쪽(이어받을 때만 읽는 함수)을 남기고 `test_inspection_runs.py`를 돌린다. GPT 8. 라인 정지 조건(`automatic_pass_stop`의 내용)을 `pass_stops.CONDITIONS`의 라인 항목으로 옮기고, 첫 응답·재전송·통보·목록·검색·내려받기가 같은 `Stops.reason`을 부른다. 촬영 미확인은 부품의 조건으로 넣는다. `show_standing_pass`와 `handoutStop`을 하나로 한다 | (1) `test_search_filters_by_the_verdict_it_displays`: 기대값은 한 글자도 바꾸지 않고 원인만 바꾼다. (2) 새 시험 `test_a_stopped_pass_is_found_under_its_stored_verdict_on_every_page`. 두 시험의 내용과 원인을 바꾼 이유는 10.3의 `지적 8의 시험`에 있다. (3) 준비 단계의 `line_passes`는 준비일 뿐 기대값의 변경이 아니다. (4) 표에 라인 응답·재전송 열 | fx-linehard-1, fx-verdictout-1 | 0 / 0 / 7 / 0 |
| 4 | rc-line-1 `e15666285` | GPT 5. 요청 키와 원장에 함께 적는 것은 새 fx-linehard-1이 했다. 유리한 근거가 줄고 놓친 불량은 남는지 확인한다. 설명서 시험의 절 이름과 시험 이름(웹 8, 9)은 새 커밋이 고쳤다 | `test_unproven_on_retry_revokes_favourable_evidence` | rc-line-1, fx-linehard-1 | 1 / 0 / 5 / 0 |
| 5 | ds-capturebind-1 `11a4daee8` | 없음 | - | - | 0 / 0 / 0 / 0 |
| 6 | rc-drift-1 `97319d99c` | GPT 3, 7, 9. `change_watch` 조건이 `overlaps` 대신 기록의 `intake`로 묻고(`closed_since_intake`), 접수 기록이 없으면 정지다. `held_waiting`은 `_apply`가 `held_ok`에 넣은 행만 옮긴다. `_keep_opinion`과 `defect_stands`가 `checked_entry`를 함께 쓴다. 예행 4.1의 10 | `test_watch_notice_after_hold`, `test_waiting_pass_with_standing_miss_is_not_subtracted_twice`, `test_rehearsal_corrections_2026_12_23.py::test_an_agreement_with_a_revived_decision_is_kept_with_that_decision`, `test_pass_progress.py::test_a_held_model_never_lists_every_condition_as_met`, 표에 `접수 뒤 보류`·`기준 없음` 행 | rc-drift-1, fx-verdictout-1, fx-verdict-6 | 3 / 1 / 11 / 2 |
| 7 | ft-regionalign-1 `cd0b0d198` | GPT 4와 Gemini 1, 2(10.3절). 검사 영역 조건에 가린 곳(`inspection_region.outlived_record`)을 넣는다. 설정을 읽지 못하면 정지다. 영역 조건을 **앞선 판정을 이어받은 라인 기록**에도 묻는다. 부를 곳은 작성자의 설계 기록(`a2ae2742d`)을 따른다. 되돌리기는 C2가 닫는다. 내보내지 않는 이유의 열 이름을 `pass_stops.HEADING` 하나로 맞춘다(지금 두 문장이다: `지금 합격으로…`, `지금은 합격으로…`). `web/src/messages.inspect.ts`의 줄 모양(웹 5), 설명서 문구(웹 7) | `test_run_notice_after_mask`, 작성자가 표시해 둔 시험 14건(10.3절), 표에 `가린 곳` 행과 `되돌리기` 열 | ft-regionalign-1, fx-verdictout-1 | 1 / 0 / 4 / 0 |
| 8 | rc-admin-1 `0f9d71073` | 사본 게시 직전에 `Stops.photo`를 다시 묻는지, `copy_watch_results`와 `StagedCopy`가 한 벌이 되는지 본다. 멈추는 시험(3절) | 표의 실시간 사본 열, `test_crosscheck_allowed_folders_round2_2026_12_22.py` | rc-admin-1, fx-verdictout-1 | 2 / 0 / 5 / 1 |
| 9 | rc-perf-1 `382e2ab8c` | GPT 1, 2. `pass_stops`에 비워 둔 자리에 `model_files` 조건을 넣고 `model_binding.pass_stop`을 부른다. 판정 때의 지문을 사진의 `basis`와 라인 기록에 남기고, 지문이 없으면 정지다. **어느 브랜치도 이 호출을 쓴 적이 없다** | `test_latched_model_change_stops_resend`(준비 단계에서 `line_passes`를 쓴다. 기대값의 변경이 아니다), `test_latched_model_change_stops_sorted_copy`, `test_integration_seams_2026_12_22.py::test_a_resend_asks_whether_the_model_files_are_still_those_of_the_pass`, 표에 `모델 파일 바뀜`·`지문 없음` 행 | rc-perf-1, fx-linehard-1, fx-verdictout-1 | 8 / 0 / 10 / 3 |
| 10 | ft-lineorig-1 `7132e618c` | 사진 보관 호출을 새 저장소로 옮긴다(3절). `web/src/screens/admin/restoreFacts.test.ts`, `LineReview.tsx`의 줄 모양(웹 5) | `test_kept_line_photos.py` | ft-lineorig-1, fx-linehard-1 | 2 / 0 / 7 / 2 |
| 11 | ft-linetime-1 `c79317f14` | 분류하지 않은 사유 34개 | `test_line_timing.py` 2개 | ft-linetime-1 | 6 / 0 / 1 / 3 |
| 12 | rc-guard-1 `6f7f64cd5` | 예행 4.1의 1, 2, 3. GPT 8을 가린 사람의 검색에서 다시 확인한다. `web/src/api/projectAccess.ts`에 빠진 `LineDecision` 가져오기(웹 2), `fake/access.ts`와 `LineReview.tsx`의 줄 모양(웹 5) | 4.1의 1~3의 시험, 검색 시험을 가린 사람으로도 | rc-guard-1, fx-verdictout-1, rc-drift-1 | 8 / 1 / 19 / 2 |
| 13 | rc-astra-1 `b5c94b7f5` | 지정하는 사이에 바뀐 운영 모델(4.2절) | `test_crosscheck_mutation_2026_12_17.py::test_designation_refuses_when_the_operating_model_changes_during_its_preview` | rc-astra-1 | 2 / 0 / 22 / 0 |
| 14 | rc-explain-1 `59317d6bf` | 예행 4.1의 4, 8(지도). 새 저장소의 사진을 찾는 시험을 함께 넣는다 | `test_a_map_stays_withheld_after_the_percentage_is_lowered`, `test_rehearsal_corrections_2026_12_23.py::test_a_waiting_line_photo_kept_beside_the_ledger_hides_the_map` | rc-explain-1, ft-lineorig-1 | 2 / 0 / 3 / 0 |
| 15 | au-manual-a `5ec75199e` | 예행 4.1의 6 | `test_the_list_of_backup_contents_knows_what_other_branches_write` | au-manual-a | 4 / 0 / 7 / 0 |
| 16 | ft-adminops-1 `05d6e5c07` | 예행 4.1의 6, 7. `server-care.spec.ts`의 줄 모양(웹 5) | `test_the_backup_timer_reads_a_unit_with_an_environment_file` | ft-adminops-1, au-manual-a | 11 / 0 / 10 / 3 |
| 17 | ft-upgradecmp-1 `f0c04e227` | GPT 10. `exclude`가 `secret_files`의 두 목록에서 데이터 폴더 안의 경로를 모두 낸다. 예행 4.1의 6, 8(비교), 9 | `test_rehearsal_corrections_2026_12_23.py`의 복원 시험 3개 | ft-upgradecmp-1, au-manual-a, ft-adminops-1 | 7 / 0 / 11 / 2 |
| 18 | ft-evalsheet-1 `d1d45a2ec` | 예행 4.1의 5, 6 | `test_the_progress_beside_the_forecast_is_hidden_with_the_field_figures`, `test_crosscheck_evalsheet_2026_12_22.py::test_restore_of_older_backup` | ft-evalsheet-1, rc-guard-1 | 4 / 0 / 3 / 3 |
| 19 | ft-resultcounts-1 `8f6f4d178` | GPT 6. `check_settings`에 `percent_trail`(변경 이력과 이력이 불완전한 시작)을 넣는다 | `test_percentage_round_trip_during_status_keeps_new_first_pass_hidden` | ft-resultcounts-1, fx-verdictout-1, rc-guard-1 | 1 / 0 / 9 / 0 |
| 20 | ft-labelask-1 `8bda764ef` | `ModelRecord.tsx`의 줄 모양(웹 5). 새 커밋이 고쳤다 | - | ft-labelask-1 | 6 / 0 / 2 / 2 |
| 21 | ds-simple-1 `178f277cc` | 형 오류 3곳(웹 1, 3). 새 커밋이 고쳤다 | - | ds-simple-1 | 4 / 0 / 2 / 0 |
| 22 | au-copy-1 `70ad9440d` | 열 이름을 `사용한 시험 사진`으로 바꾸면서 `labelling-guide.md:133`은 옛 이름이 남는다(웹 6) | `web/src/manualPhrases.test.ts` | au-copy-1, ft-labelask-1 | 15 / 0 / 25 / 0 |
| 23 | au-manual-b `ca80c9f8f` | 없음. 5절 표를 다시 만든다 | - | au-manual-b | 4 / 0 / 4 / 0 |
| 24 | iv-burden-1 `66107ae6b` | 없음 | - | - | 0 / 0 / 0 / 0 |
| 25 | ds-photohold-1 `4412747bc` | 없음 | - | - | 0 / 0 / 0 / 0 |
| 26 | ft-burdenguide-1 `c39a98bb1` | 없음 | - | - | 0 / 0 / 0 / 0 |
| 27 | fx-flaky-2 `58a588555` | 없음 | - | - | 1 / 0 / 0 / 0 |

`GPT 1, 2`의 호출은 누가 지운 것이 아니라 처음부터 쓰인 적이 없다. 그래서 rc-perf-1 차례에 새로 쓴다.

### 10.2 해소 기록을 써도 되는 파일

짐작이 아니라 재 본 결과다. 2026-12-23 02시 무렵의 각 브랜치 마지막 커밋을 `b7b1ccc33`부터 같은 순서로, 기록의 사본만 쓰는 별도 저장소에서 합쳐 보았다. 충돌은 284개 파일이고 그 가운데 100개가 기록에서 풀렸다. 풀리지 않은 184개는 양쪽 줄을 모두 남기는 임시 방법으로 넘겼으므로, 뒤쪽 순서일수록 실제와 조금 다를 수 있다. 브랜치가 더 바뀌면 `그대로`는 줄어든다. 기록이 다시 쓰였다는 것은 충돌 구역이 같다는 뜻일 뿐이다. `그대로`인 파일도 병합 결과를 읽는다.

`inspection.py`는 모든 순서에서 손으로 푼다. 예행의 해소에서는 `review_count += len(hidden)`이 `hidden -= waiting`보다 앞에 와야 하고, 새 fx-verdictout-1에는 같은 더하기가 이미 있다. 가린 사진 한 장은 정확히 한 번만 더한다.

**3. fx-linehard-1**

- 손으로: `decision_reasons.py`, `decision_records.py`, `inspection.py`, `operation_trends.py`, `review_queue.py`, `web:messages.line.ts`, `web:screens/inspection/LineReview.tsx`

**4. rc-line-1**

- 그대로: `field_learning.py`
- 손으로: `field_evidence.py`, `test_crosscheck_line_server_2026_12_22.py`, `commissioning.md`, `line-connection.md`, `integrations/tests/test_soak.py`

**6. rc-drift-1**

- 그대로: `operations_status.py`, `integrations/README.md`, `web:messages.operation.ts`
- 다시 쓴 뒤 수정: `field_reviews.py`
- 손으로: `calibration.py`, `decision_records.py`, `drift.py`, `drift_watch.py`, `field_evidence.py`, `inspection.py`, `line_inference.py`, `operation_trends.py`, `test_crosscheck_verdict_second_2026_12_19.py`, `administrator.md`, `line-connection.md`
- 다시 만든다: `src/renderer/services/generated/apiTypes.ts`, `web:api/generated.ts`

**7. ft-regionalign-1**

- 그대로: `routes.py`
- 손으로: `inspection.py`, `line_inference.py`, `operation_trends.py`, `report_tables.py`

**8. rc-admin-1**

- 그대로: `inspection_folders.py`, `watch.py`
- 손으로: `inspection.py`, `live_copies.py`, `backend/assistant/tool_help.py`, `test_crosscheck_paths.py`, `web:manualPhrases.test.ts`
- 다시 만든다: `src/renderer/services/generated/apiTypes.ts`

**9. rc-perf-1**

- 그대로: `access.py`, `designation.py`, `operations_status.py`, `scripts/rebuild/measure_inspection_throughput.py`, `web:api/fake/index.ts`, `web:api/hooks.ts`, `web:api/http/index.ts`, `web:api/types.ts`
- 손으로: `decision_reasons.py`, `decision_records.py`, `inspection.py`, `inspection_contract.py`, `inspection_counts.py`, `line_inference.py`, `watch.py`, `line-connection.md`, `web:api/fake/inspection.ts`, `web:api/inspection.ts`
- 다시 만든다: `docs/rebuild/assistant-coverage.md`, `src/renderer/services/generated/apiTypes.ts`, `web:api/generated.ts`

**10. ft-lineorig-1**

- 그대로: `backend/main.py`, `backend/team_restore.py`
- 손으로: `carried.py`, `field_learning.py`, `line_inference.py`, `operation_trends.py`, `review_queue.py`, `test_crosscheck_paths.py`, `inspector.md`
- 다시 만든다: `src/renderer/services/generated/apiTypes.ts`, `web:api/generated.ts`

**11. ft-linetime-1**

- 그대로: `__init__.py`, `backend/team_server.py`, `limits.md`, `web:api/fake/index.ts`, `web:api/http/index.ts`, `web:api/types.ts`
- 손으로: `line_inference.py`
- 다시 만든다: `docs/rebuild/assistant-coverage.md`, `src/renderer/services/generated/apiTypes.ts`, `web:api/generated.ts`

**12. rc-guard-1**

- 그대로: `access.py`, `test_crosscheck_followup_2026_12_19.py`, `test_crosscheck_paths.py`, `test_review_pace_2026_12_20.py`, `web/e2e-team/review-claude-guard.spec.ts`, `web:messages.review.ts`, `web:messages.ts`, `web:screens/inspection/ReviewMode.tsx`
- 다시 쓴 뒤 수정: `web:api/projectAccess.ts`
- 손으로: `decision_records.py`, `drift.py`, `field_learning.py`, `home_summary.py`, `inspection.py`, `inspection_contract.py`, `inspection_counts.py`, `inspection_evidence.py`, `line_inference.py`, `live_copies.py`, `operation_trends.py`, `operations_status.py`, `review_claims.py`, `review_queue.py`, `backend/assistant/decision_preview.py`, `test_verdict_enumeration.py`, `administrator.md`, `inspector.md`, `web:api/inspection.ts`
- 다시 만든다: `src/renderer/services/generated/apiTypes.ts`, `web:api/generated.ts`

**13. rc-astra-1**

- 그대로: `photo_pages.py`, `store.py`
- 손으로: `acceleration.py`, `access.py`, `decision_records.py`, `designation.py`, `field_evidence.py`, `inspection.py`, `inspection_counts.py`, `line_keys.py`, `operation_trends.py`, `project_removal.py`, `routes.py`, `backend/assistant/decision_preview.py`, `backend/assistant/runtime.py`, `backend/engine/getitune_detection.py`, `test_assistant_project_removal.py`, `administrator.md`, `quality.md`, `web:assistant/RunTimeline.test.ts`, `web:assistant/announce.test.ts`, `web:assistant/decisionApproval.ts`, `web:assistant/describe.ts`, `web:assistant/removal.ts`

**14. rc-explain-1**

- 그대로: `training_options.py`, `auto-pass.md`
- 손으로: `designation.py`, `inspection.py`, `routes.py`

**15. au-manual-a**

- 그대로: `inspection_folders.py`, `limits.md`, `web:screens/admin/BackupCard.tsx`, `web:screens/admin/StoragePanel.tsx`
- 손으로: `inspection.py`, `inspection_retention.py`, `live_copies.py`, `server_setup.py`, `backend/team_restore.py`, `commissioning.md`, `line-connection.md`

**16. ft-adminops-1**

- 그대로: `access.py`, `operations_status.py`, `backend/assistant/route_policy.py`, `backend/main.py`, `web:api/fake/setup.ts`, `web:api/http/setupHttp.ts`, `web:api/setup.ts`, `web:api/setupHooks.ts`, `web:screens/admin/StoragePanel.tsx`, `web:screens/help/manual.test.ts`, `web:screens/help/manual.ts`
- 손으로: `inspection_retention.py`, `server_setup.py`, `backend/service_environment.py`, `backend/team_restore.py`, `deploy/backup-scheduled`, `docs/deploy.md`, `administrator.md`, `references.md`, `docs/rebuild/manual-audit-admin-2026-12-22.md`, `web:messages.adminSetup.ts`
- 다시 만든다: `docs/rebuild/assistant-coverage.md`, `src/renderer/services/generated/apiTypes.ts`, `web:api/generated.ts`

**17. ft-upgradecmp-1**

- 그대로: `__init__.py`, `backend/assistant/route_policy.py`, `web:api/fake/setup.ts`, `web:api/http/setupHttp.ts`, `web:api/setup.ts`, `web:api/setupHooks.ts`, `web:screens/admin/StoragePanel.tsx`
- 손으로: `access.py`, `backend/main.py`, `backend/service_environment.py`, `backend/team_restore.py`, `test_acceptance_rollback_2026_12_22.py`, `test_backup_secrets_by_hand_2026_12_22.py`, `deploy/backup-scheduled`, `deploy/upgrade`, `docs/deploy.md`, `administrator.md`, `references.md`
- 다시 만든다: `src/renderer/services/generated/apiTypes.ts`, `web:api/generated.ts`

**18. ft-evalsheet-1**

- 그대로: `__init__.py`, `routing_forecast.py`, `README.md`, `web:screens/operation/OperationScreen.tsx`
- 손으로: `line_inference.py`, `operation_trends.py`, `report_tables.py`
- 다시 만든다: `docs/rebuild/assistant-coverage.md`, `src/renderer/services/generated/apiTypes.ts`, `web:api/generated.ts`

**19. ft-resultcounts-1**

- 그대로: `field_evidence.py`
- 손으로: `home_summary.py`, `inspection.py`, `operation_trends.py`, `report_tables.py`, `test_crosscheck_resultcounts_2026_12_22.py`, `inspector.md`, `quality.md`, `web:messages.ts`, `web:screens/inspection/ReviewMode.tsx`

**20. ft-labelask-1**

- 그대로: `designation.py`, `response_models.py`, `routes.py`, `training_options.py`, `backend/assistant/tool_help.py`, `web:screens/result/ReviewView.tsx`
- 손으로: `review_queue.py`, `docs/rebuild/api-v2.md`
- 다시 만든다: `src/renderer/services/generated/apiTypes.ts`, `web:api/generated.ts`

**21. ds-simple-1**

- 그대로: `test_api_v2_audit_contract.py`, `test_crosscheck_verdict.py`, `test_day_one_routing.py`, `test_operating_model.py`
- 손으로: `durations.py`, `routes.py`

**22. au-copy-1**

- 그대로: `quick-start.md`, `reports.md`, `web/e2e-http/apply.spec.ts`, `web/e2e-http/lifecycle.spec.ts`, `web/e2e-http/line.spec.ts`, `web/e2e-http/operation.spec.ts`, `web/e2e-http/storage-refusal.spec.ts`, `web/e2e-team/line-review.spec.ts`, `web/e2e-team/team.spec.ts`, `web/e2e/drift-watch.spec.ts`, `web:domain/resumeStep.test.ts`, `web:messages.access.ts`, `web:messages.home.ts`, `web:messages.review.ts`, `web:screens/result/JudgmentPhoto.test.tsx`
- 손으로: `report_cover.py`, `report_sample.py`, `report_sorting.py`, `test_api_v2_report_cover.py`, `test_api_v2_reports.py`, `test_drift_watch.py`, `administrator.md`, `auto-pass.md`, `glossary.md`, `inspector.md`, `quality.md`, `web/e2e-http/operation-review-order.spec.ts`, `web/e2e-http/operation-samples.spec.ts`, `web:api/fake/inspection.ts`, `web:api/fake/sampleReport.ts`, `web:assistant/RunTimeline.test.ts`, `web:assistant/inspection.test.ts`, `web:domain/driftWatch.ts`, `web:domain/fieldNotice.ts`, `web:messages.assistantLocal.ts`, `web:messages.evidence.ts`, `web:messages.operation.ts`, `web:messages.ts`, `web:screens/help/FirstGuide.tsx`, `web:screens/help/manual.test.ts`

**23. au-manual-b**

- 그대로: `drift-watch.md`, `glossary.md`, `quick-start.md`, `where-the-model-looked.md`
- 손으로: `auto-pass.md`, `inspector.md`, `quality.md`, `reports.md`

**27. fx-flaky-2**

- 그대로: `web/e2e-http/trends.spec.ts`

### 10.3 독립 검토의 지적을 지금 코드에서 다시 본 결과

| 지적 | 지금의 상태 | 고치는 곳 |
| --- | --- | --- |
| 1, 2 모델 파일이 바뀐 뒤의 재전송과 사본 | 열려 있다. 새 `pass_stops.CONDITIONS`에 자리가 주석으로만 있다 | rc-perf-1 뒤의 이음매 커밋 |
| 3 보류 뒤의 실시간 검사 통보 | 새 fx-verdictout-1의 통보는 `Stops`에 묻는다. 그 조건이 부르는 `drift_watch.overlaps`를 rc-drift-1이 없앴으므로 합치면 다시 열린다 | rc-drift-1 뒤 |
| 4 가린 뒤의 폴더 검사 통보 | 새 fx-verdictout-1은 통보를 **보내는 순간**(`_deliver_one` → `_published`)에 `Stops`에 묻고, 검사 사진은 판정 때의 영역과 지금의 영역을 비교한다. 가리기 전에 쌓인 통보도 여기에서 걸린다(코드로 확인했고 돌려 보지는 않았다). 가린 곳 자체를 묻는 조건은 아직 없다 | ft-regionalign-1 뒤 |
| 5 재전송에서 처음 알린 촬영 미확인 | 새 fx-linehard-1이 요청 키와 원장에 함께 적는다. 검출 실적이 다시 세어지는지는 합친 뒤에만 확인할 수 있다 | rc-line-1 뒤 |
| 6 비율이 0, 100, 0으로 돌아온 경우 | 열려 있다. 고치는 방법을 확인했다 | ft-resultcounts-1 뒤 |
| 7 확인한 합격이 −1 | 열려 있다. 고치는 방법을 확인했다 | rc-drift-1 뒤 |
| 8 검색과 표시의 판정 | 새 fx-verdictout-1과 fx-linehard-1은 정지된 합격을 목록에서 합격으로 두고 이유를 옆에 적는다. 검색도 같다. 시험의 원인만 바꾼다(아래 `지적 8의 시험`) | fx-linehard-1 뒤 |
| 9 되살아난 판정의 동의 | 열려 있다. 고치는 방법을 확인했다 | rc-drift-1 뒤 |
| 10 데이터 폴더 안의 서비스 환경 파일 | 열려 있다. 고치는 방법을 확인했다 | ft-upgradecmp-1 뒤 |

**ft-regionalign-1의 독립 검토(`review-gemini-region-hidden-2026-12-22.md`, `f72e56586`)가 더한 출구 두 가지.** `cd0b0d198`에서 찾은 것을 fx-verdictout-1(`4ed4af5ba`)의 코드에서 다시 읽었다. 돌려 보지는 않았다.

| 지적 | 코드에서 본 상태 | 줄기에서 할 일 |
| --- | --- | --- |
| Gemini 1. 되돌리기가 이어받은 합격을 되살리고 통보를 새로 쌓는다 | 되돌리기는 같은 사진의 불합격과 두 번째 사람만 묻고(`line_inference.restore_held`와 사진 쪽의 같은 자리) `pass_stops`를 부르지 않는다. 이어받은 합격은 지나간다 | C2(10.6절)가 규칙에서 닫는다. 되돌리면 재검이다. 아래 시험의 되돌리기 네 건은 재검을 기대한다 |
| Gemini 2. 가리기 전에 쌓인 통보와 같은 키의 라인 재전송 | 통보는 보내는 순간(`_published`)에 `Stops`에 묻는다. 검사 사진과 라인의 모델 합격은 걸린다. **앞선 판정을 이어받은 라인 기록은 열려 있다.** 이 기록에 묻는 조건은 변화 감지 하나뿐이다 | 영역 조건을 라인 기록에도 묻는다. 이전 판이 저장한 이어받은 합격 때문에 C1 뒤에도 필요하다 |

작성자의 새 커밋(`a2ae2742d`)이 바꿀 조건과 부를 곳을 설계 기록의 `합칠 때 넣을 물음`에 적었다. `pass_stops._region`을 `outlived_record`(라인)와 `outlived`(사진)로 바꾸고 `_of(LINE, PHOTO, by=(OWN, REPEATED))`에 묻는다. 작성자는 두 브랜치와 임시로 합쳐 기다리는 시험이 통과하는 것을 보았다고 적었다. 예행에서 확인하지는 않았다. 줄기의 이음매 커밋은 그 글을 따르고 다음 시험의 표시를 지운다: `test_region_hidden.py`의 `test_a_list_names_the_stop_beside_an_outlived_pass` 4건, `test_an_undo_sends_no_repeated_pass_out_again` 4건, `test_a_notice_that_waited_brings_no_earlier_pass` 2건, `test_crosscheck_regionalign_round2_2026_12_22.py::test_resend_after_change` 4건(`line_passes`가 필요하다). 그 글은 되돌린 기록이 합격으로 돌아오고 이유가 옆에 붙는다고 적었는데, 이 부분은 C2보다 먼저 쓴 것이라 재검으로 바뀐다.

6, 7, 9, 10의 수정은 예행의 마지막 상태에 임시로 얹어 확인했다. 네 시험이 표시 없이 통과했고, 관련 시험 파일 5개에서 161개가 통과하고 1개가 실패했다. 실패한 `test_missed_evidence.py::test_a_lower_cut_off_adds_misses_and_a_higher_one_keeps_them`은 수정 없이도 Mac과 GitHub에서 실패하고 개발 서버에서는 통과하는 시험이다(6절). 모두 Mac에서 돌렸다. 수정은 예행 브랜치에 넣지 않고 로컬 참조 `refs/rehearsal/seam-6-7-9-10`에 두었다.

지금의 fx-linehard-1은 라인 응답에 합격을 싣지 않는다(`line_answers.PASS_RELEASED`). 지적 1과 8의 시험은 준비 단계에서 합격을 받아야 하므로 그 브랜치의 `line_passes` 장치를 쓴다. 이것은 시험의 준비이고 기대값을 바꾼 것이 아니다(담당자 확인).

**지적 8의 시험(담당자 결정, 2026-12-23).** 지적의 핵심은 검색이 목록에 보이는 판정으로 거르고, 그것을 페이지를 자르기 전에 한다는 것이다. 정지가 어떤 판정으로 보이는지는 검토한 커밋보다 뒤에 정해졌다. 정지는 기록을 저장된 판정에 두고 이유를 옆에 적는다(`handoutStop`). 검토의 시험은 정지를 원인으로 쓰므로 그대로는 이 결정과 맞지 않는다. 그래서 줄기에서는 시험 두 개로 나눈다.

1. `test_search_filters_by_the_verdict_it_displays`: 기대값은 그대로 둔다. 원인을 보이는 판정이 실제로 바뀌는 것으로 바꾼다. 같은 사진이 다른 곳에서 불합격이 되었거나 촬영을 확인하지 못한 경우다.
2. `test_a_stopped_pass_is_found_under_its_stored_verdict_on_every_page`: 정지된 기록이 목록, 파일, 검색에서 모두 합격으로 나오고 `handoutStop`이 붙으며, 재검으로 검색하면 나오지 않는다. 조건에 맞는 행을 한 페이지보다 많이 만들어, 마지막이 아닌 어느 페이지도 짧지 않고 빠지거나 두 번 나오는 행이 없음을 함께 확인한다. 지적의 뒤쪽 절반이 페이지를 자른 뒤에 보류를 적용한다는 것이었기 때문이다.

### 10.4 힘이 없던 시험

- **4.1절 8번(설명 지도).** 사진을 새 저장소에만 둔 시험 두 경우를 `test_rehearsal_corrections_2026_12_23.py::test_a_waiting_line_photo_kept_beside_the_ledger_hides_the_map`에 넣었다. 수정을 빼면 다른 형식으로 저장한 같은 사진(`other_file`)은 실패한다. **같은 파일(`same_file`)은 수정을 빼도 통과한다.** 파일의 지문만으로 알아보므로 사진을 읽을 일이 없기 때문이다. 이 경우로는 수정을 증명할 수 없다.
- **4.1절 9번(되돌림의 순서).** 준비 화면의 두 시험은 서버에서 통과하지만 문장만 비교하므로 순서를 증명하지 못한다. 복원 명령을 실제로 실행하는 시험을 넣었다. 서비스 중지, 시작, 압축 풀기만 대역이다. 위치를 묻는 줄을 폴더를 옮긴 뒤로 보내면 명령이 멈추고 비밀 파일이 돌아오지 않는다. 시험 `test_the_restore_command_would_lose_it_when_it_asked_after_the_move`가 그것을 함께 고정한다. 개발 서버(Linux)에서 `d6f7e04a4`로 돌려 확인했다. 파일 전체는 4개 통과, 예상 실패 2개(지적 9와 10)다.
- **4.1절 6번과 10번.** 검토가 이름별로 따로 재지 않은 부분은 그대로 남아 있다.

### 10.5 화면 묶음이 합친 뒤 형 검사를 통과하지 못했다

`30de03781`의 `web/`에서 형 검사, 문법 검사(줄 모양), 단위 시험이 실패했고 묶음을 만들지 못했다. `web/`과 `docs/manual/`은 그 뒤로 바뀌지 않았다. 개발 서버에서 예행의 마지막 상태를 다시 돌려 같은 결과를 얻었다: 형 오류 5곳, 줄 모양 6개 파일, 단위 시험 2,192개 통과와 5개 실패, 예상 실패 2개. `eslint`는 통과한다. 단위 시험 실패 5개 가운데 하나(`설명서 안의 쪽 링크와 절 링크, 그림이 모두 열린다`)는 부하가 큰 서버에서 5초 제한을 넘긴 것이고 결함이 아니다.

어느 병합이 가져왔는지는 27개 병합과 브랜치의 마지막 커밋을 하나씩 돌려 정했다. 이름이 필요한 커밋 12개와 오늘 새로 올라온 브랜치 커밋 10개는 시간 제한을 늘려 형 검사, 줄 모양 6개 파일, 설명서 시험 두 파일(124개)을 다시 돌렸다. 시작점은 모두 통과한다. `지금의 상태`는 그 결과다. 새 브랜치 커밋에서 나머지 화면 시험은 돌리지 않았다.

03시 40분 무렵의 마지막 커밋 19개를 한 번 더 돌렸다. 이번에는 줄 모양을 `web/` 전체에서 보았다. 17개는 모두 통과한다. 나머지 둘은 이렇다.

- **rc-guard-1(`09ff94ad8`)은 자기 브랜치에서 실패한다.** `DecisionsPanel.tsx(467, 540)`의 `secondOpinionBasis`가 생성한 형식에 없다(형식을 다시 만들지 않은 것으로 보인다). `administrator.md`가 인용한 `두 번째 의견 제출 조건`이 제품 문구에 없다. 줄 모양은 `e2e-team/crosscheck-guard.spec.ts`, `e2e-team/second-check.spec.ts`, `src/api/photoViewHooks.ts`, `src/api/projectAccess.ts`, `src/assistant/RunTimeline.test.ts`에서 틀린다. 그 차례가 되기 전에 작성자가 고친다.
- fx-linehard-1(`a9f0f9675`)에는 5b와 10이 남아 있다. 옛 fx-verdict-6을 담고 있기 때문이다. 합칠 때 판정 정리 브랜치 쪽을 남기면 없어진다.

| 번호 | 실패 | 들어온 병합 | 고칠 브랜치 | 지금의 상태 |
| --- | --- | --- | --- | --- |
| 1 | 형 오류 `src/api/fake/index.ts(1692)` `removeDuplicates` | ds-simple-1 (`7c0ac221a`) | ds-simple-1. 자기 브랜치(`3c4e95ae4`)에서도 같다 | 고쳤다(`c0ff9dd8e`) |
| 2 | 형 오류 `src/api/projectAccess.ts(186, 357)` `LineDecision` 가져오기 빠짐 | rc-guard-1 (`d444b5b49`) | 예행의 해소가 틀렸다. fx-verdict-6과 rc-guard-1의 가져오기 가운데 하나를 떨어뜨렸다. 줄기에서 이 파일의 기록은 다시 쓴 뒤 바로잡는다 | 두 브랜치 모두 혼자서는 통과한다. 예행과 기록을 바로잡았다(`2980a1149`) |
| 3 | 형 오류 `src/screens/data/ClassificationBoard.tsx(1056, 1082)` | ds-simple-1 (`7c0ac221a`) | ds-simple-1. 자기 브랜치에서도 같다 | 고쳤다(`c0ff9dd8e`) |
| 4 | `npm run build` | 1~3의 결과 | 1~3 | 1~3을 고치면 함께 풀린다 |
| 5a | 줄 모양 `e2e-team/server-care.spec.ts` | ft-adminops-1 (`3db0d1589`) | ft-adminops-1. 자기 브랜치에서도 같다 | 고쳤다(`b1bb6260d`) |
| 5b | 줄 모양 `src/api/fake/access.ts`, `src/messages.inspect.ts` | fx-verdict-6 (`cae110c81`) | fx-verdict-6. 자기 브랜치에서도 같다 | 고쳤다(fx-verdictout-1 `59674d8dc`) |
| 5c | 줄 모양 `src/screens/admin/restoreFacts.test.ts` | ft-lineorig-1 (`c7c99deb5`) | ft-lineorig-1. 자기 브랜치에서도 같다 | 고쳤다(`7132e618c`) |
| 5d | 줄 모양 `src/screens/inspection/LineReview.tsx` | rc-guard-1 (`d444b5b49`) | rc-guard-1. 자기 브랜치에서도 같다 | 고쳤다(`e4925311e`) |
| 5e | 줄 모양 `src/screens/result/ModelRecord.tsx` | ft-labelask-1 (`8e4f324ea`) | ft-labelask-1. 자기 브랜치에서도 같다 | 고쳤다(`bd5bda9ee`) |
| 6 | `manualPhrases.test.ts`: `labelling-guide.md`의 `쓴 시험 사진` | au-copy-1 (`c310a473b`) | au-copy-1이 열 이름을 `사용한 시험 사진`으로 바꾸었고, 문장은 ft-labelask-1이 썼다. 합쳐야만 보인다. 뒤에 합치는 au-copy-1의 이음매에서 고친다 | **합치면 다시 난다.** 새 ft-labelask-1과 au-copy-1을 읽어 확인했다 |
| 7 | `manualPhrases.test.ts`: `quality.md`의 `지금은 합격으로 내보내지 않는 이유` | ft-regionalign-1 (`a84d8b238`) | ft-regionalign-1. 서버가 쓰는 열 이름을 시험의 목록에 적지 않았다 | 고쳤다(`c6da23708`) |
| 8 | `manual.test.ts`: `라인 PC 안내와 관리자 설명서가 같은 설치 절과 점검 절을 연다` | rc-line-1 (`8fd7874a4`) | rc-line-1. `line-gateway.md`의 절 이름이 `PLC 주소표`에서 `PLC 주소와 신호 순서`로 바뀌었는데 시험이 옛 이름으로 자른다 | 고쳤다(`6e5056597`) |
| 9 | `manual.test.ts`: `모의 PLC와 카메라를 시작하는 명령과 실행을 건너뛴 경우를 구별한다` | rc-line-1 (`8fd7874a4`) | rc-line-1. 시험 `test_every_part_gets_a_frame_made_after_it_was_armed`의 이름이 `test_steady_stream_serves_every_part_and_passes_none`으로 바뀌었다 | 고쳤다(`6e5056597`) |
| 10 | `manual.test.ts`: `검사 사진의 두 사람 확인과 이름표 작업을 구별하고 …` | fx-verdict-6 (`cae110c81`) | fx-verdict-6. 관리자 설명서에서 문장 하나가 빠졌다 | 고쳤다(fx-verdictout-1 `59674d8dc`) |

**예행이 이것을 보지 못한 이유.** 화면 시험을 마지막에 한 번 돌리기로 미뤄 두었고, 서버 차례가 백엔드 시험에 묶여 끝내 돌리지 못한 채 중간 기록을 냈다. 중간 기록의 6절에는 돌리지 않았다고 적었지만, 0절에는 27개가 모두 합쳐진다고만 적어 화면도 된다고 읽힐 수 있었다. 병합마다 한 확인은 백엔드를 불러올 수 있는지와 이름 대조였고 화면 쪽에는 같은 확인이 없었다. 설명서는 화면 시험이 읽는 자료인데 설명서만 바뀐 병합을 화면과 관계없다고 보았다.

**생성한 형식은 병합마다 다시 만든다.** 예행은 끝에 한 번만 만들었다. 그래서 ft-linetime-1(`cbf45b9b8`)부터 마지막 병합까지 모든 병합 커밋에서 형 검사가 실패하고, 그 병합에서 생긴 형 오류가 그 속에 묻힌다. 줄기에서 병합마다 형 검사를 하려면 `generate_web_api_types.py`를 먼저 돌려야 한다.

줄기에서는 `web/`, `docs/manual/`, 그리고 화면 시험이 읽는 `docs/rebuild/line-gateway.md`와 `integrations/tests/`를 건드린 병합마다 다음을 돌린다. 하나라도 실패하면 그 병합은 끝난 것이 아니다.

```sh
cd web && npm ci && npm run typecheck && npm run lint && npm test
```

그 병합이 건드린 화면의 브라우저 시험도 돌린다. 형 검사가 실패하면 브라우저 시험은 시작되지 않으므로 형 검사를 먼저 본다.

### 10.6 이번 판에서 줄인 판정 규칙이 닿는 곳

판정 정리 브랜치의 여섯 번째 검토 뒤에 담당자가 규칙을 줄였다(2026-12-23). fx-verdict-6이 만든다.

- **C1.** 합격은 한 기록에서 다른 기록으로 이어받지 않는다. 불합격만 이어받는다.
- **C2.** 되돌리기는 기록을 재검으로 돌린다. 합격을 되살리지 않는다.
- **C3.** 두 번째 확인은 끄거나, 모든 합격에 한다. 비율, 추첨, 비율의 이력이 없다. 합격이 나가는 순간에 묻는다.
- **C4.** 두 번째 사람이 앞선 판정을 모른다고 제품이 말하지 않는다. 가린 확인은 나중에 근거 규칙 B부와 함께 넣는다.

아래는 예행의 마지막 상태(`d6f7e04a4`)에서 이 규칙이 닿는 제품 코드다. 이름을 찾아 함수까지 모은 것이고, 함수마다 고칠 양을 재지는 않았다. `backend/api/v2/`는 생략했다.

| 규칙 | 서버의 파일과 함수 | 화면과 도우미 |
| --- | --- | --- |
| C1 | `carried.py` `copy_reason`, `record_line_copy`, `derive_line`, `store_line`, `settle_line`, `withdraw`, `adopt_lines`, `return_to_review`, `_mark_return`, `_first_answer`. `line_inference.py` `evaluate`, `current_answer`, `still_carried`, `_held_since`, `_own_pass`, `_pass_refused`, `show_standing_pass`, `_record_line`, `_infer`. `line_answers.py` `not_passed`, `finish`, `withdraw`, `recover`. `inspection.py` `photo_view`, `change_decision`. `verdicts.py` `line_base`, `line`. `decision_records.py` `derive`, `current_check`, `unconfirmed_pass`, `decision_response`, `_published`. `inspection_region.py` `outlived_record`. `drift_watch.py` `earlier_passes`, `recheck`. `field_evidence.py` `_direct`, `_counts_as_evidence`, `prior_field_inputs`. `line_originals.py` `group_of`, `lost`. `operation_trends.py` `repeated_decision` | `web/src/domain/inspection.ts` `carriedDecisionOf`. `domain/operationToday.ts`. `screens/inspection/CarryPanel.tsx`. `api/fake/inspection.ts`. `messages.line.ts`. `assistant/decision_preview.py` `_line_after`, `_inspection_after` |
| C2 | `verdicts.py` `photo`, `_base_photo`, `line_events`, `line`. `inspection.py` `attach_undo_records`, `undo_target`, `photo_action`, `change_decision`, `review_region`. `line_inference.py` `line_action`, `restore_held`, `undo_records`, `after_undo`, `confirm_line`, `settle_line`. `carried.py` `keep_line_base`, `derive_line`. `pass_recall.py` `send_back` | `assistant/decision_preview.py` `_line_after`, `_from_line`(되돌린 뒤의 판정을 미리 보인다). `api/fake/inspection.ts` |
| C3 | `review_claims.py` `second_key`, `percent_trail`, `draw_percent`, `checking`, `inspection_check_outcome`, `check_settings`. `review_queue.py` `Settings`, `RaisePreview`, `entries`, `review_settings`, `review_settings_raise`. `second_check_raise.py` `preview`. `line_inference.py` `line_action`, `restore_held`, `confirm_line`. `inspection.py` `freeze_policy`. `field_reviews.py` `_version`. `field_evidence.py` `current_controls`. `calibration.py` `proposal`. `carried.py` `single_line_passes`. `routing_forecast.py` `forecast`. `project_removal.py` `_open_work`. `routes.py` `_release_revision`. `approval_revision.py`. `backend/team_upgrade_precheck.py` `single_person_line_passes` | `screens/access/ProjectSettings.tsx`(비율 입력). `api/projectAccess.ts`, `api/fake/access.ts`. `assistant/settingsApproval.ts`. `assistant/settings_preview.py` `preview_settings`, `approval_labels.py`, `approval_values.py`, `runtime.py` |
| C4 | `access.py` `enforce`, `review_reader`, `blind_reader`, `second_person_reader`. `review_claims.py` `blind_reader`. `review_queue.py` `_read_queue`. `decision_records.py` `require_settled_photos`, `decision_response`, `review_pace`. `inspection.py` `watch_control`, `_status_at_one_moment`, `attach_second_checks`, `inspection_results`, `inspection_csv`. `home_summary.py` `summarize`. `operation_trends.py` `search_decisions`. `operations_status.py` `operations_status`. `evaluation_sheets.py` `_reader`. `field_learning.py` `send_candidate`. `report_tables.py` `blind_sample`는 두 번째 사람이 아니라 표본 확인에서 모델 판단을 가리는 것이라 다르다 | `screens/access/ProjectSettings.tsx`의 `secondCheckBlind`, `ReviewAssignment.tsx`, `SecondInspectionCheck.tsx`, `ProjectRoute.tsx`. `messages.access.ts`의 `앞선 판정을 가리고 확인`과 그 설명. `domain/reviewOpinion.ts`. `api/fake/access.ts` |

설명서는 `administrator.md`와 `auto-pass.md`에 관련 문장이 가장 많고 `inspector.md`, `quality.md`, `drift-watch.md`, `glossary.md`, `line-connection.md`, `references.md`에도 있다.

**10.1절의 표가 달라지는 곳.** 새 fx-verdict-6이 나오기 전의 짐작이다. 그 커밋을 보고 확정한다.

| 항목 | 달라지는 것 |
| --- | --- |
| GPT 1, 2, 3, 4, 5, 7, 8, 10 | 그대로 필요하다. 7은 두 번째 확인을 켠 프로젝트에서 여전히 생긴다. 8의 두 시험도 그대로지만 가린 사람의 검색은 C4로 빠진다 |
| GPT 6(비율이 0, 100, 0으로 돌아온 경우) | 비율과 이력이 없어지고 가림을 약속하지 않으므로 고칠 대상이 사라진다. 켜고 끄는 사이에 읽은 화면이 섞이는지는 남는다 |
| GPT 9(되살아난 판정의 동의) | C2로 되돌리기가 판정을 되살리지 않으므로 새로 생기지 않는다. 이전 판에 저장된 이력에는 있을 수 있다 |
| Gemini 1(되돌리기가 합격을 되살린다) | C2가 규칙 자체에서 닫는다. 되돌리기를 `pass_stops`의 출구로 넣는 일은 필요 없다. 네 자리의 시험은 둔다. 기대값은 모두 재검이다 |
| Gemini 2(이어받은 라인 합격) | C1 뒤로 새 기록은 생기지 않는다. **이전 판이 저장한 이어받은 합격과 아직 보내지 않은 통보는 남는다.** `pass_stops`가 이런 기록의 합격을 언제나 정지로 답하는지 시험한다 |
| 예행 4.1의 1, 2, 3, 5 | 첫 판정이 드러나지 않게 한 것이다. C4로 약속이 없어졌다. 코드를 둘지는 rc-guard-1과 담당자가 정한다. 2의 두 번 세기는 가림과 관계없이 틀린 수이므로 남긴다 |
| 예행 4.1의 4(비율을 낮추면 열리는 지도) | C3, C4로 전제가 사라진다 |
| `pass_stops`의 `second_person` | 지금은 검사 사진에서 사람이 준 합격에만 묻는다. C3은 모든 합격이고 나가는 순간이므로 라인 기록까지 묻는 대상을 넓힌다. 모델이 스스로 준 합격이 `모든 합격`에 드는지는 새 fx-verdict-6의 정의를 따른다 |

R-T1에 따라 대상이 사라진 시험도 그냥 빼지 않는다. 그 장면에 더는 이를 수 없음을 보이거나, 담당자가 빼기로 한 이유를 표에 적는다. 10.2절의 파일 수도 fx-verdict-6이 바뀌면 다시 센다.

### 10.7 첫 전체 시험의 분류(`ci-first-runs-2026-12-23.md`, `ac5200310`)의 5절에 대한 답

그 문서의 5절은 병합마다 가져올 커밋과 이음매 커밋에 넣을 것을 적은 표다. 줄기에서는 그 표를 10.1절과 함께 쓴다. 가져올 커밋은 담당자가 차례마다 말하는 것을 쓴다. `닫혔다`는 말은 코드로 읽은 것이므로 병합할 때마다 그 병합에 적힌 시험 파일을 줄기에서 돌린다. 줄마다의 답은 아래와 같다.

| 병합 | 답 | 이유와 더할 것 |
| --- | --- | --- |
| 1 fx-verdict-6, 2 fx-verdictout-1 | 다르게 본다 | M1, M3, M4가 닫힌 것은 맞다. 그러나 `59674d8dc`에는 fx-verdict-6의 지금 마지막 커밋이 없고, 그 브랜치는 C1~C4(10.6절)로 다시 바뀌고 있다. 새 커밋을 받은 뒤 시작한다. M2의 시험 3개는 비율을 올리는 장면이므로 C3 뒤에 다시 정한다 |
| 3 fx-linehard-1 | 그대로, 더할 것 있음 | `inspection.py`에서 `carried.copy_reason`에 넘기는 `state`를 함수로 두는 fx-verdict-6 쪽을 남긴다(이어받은 판정일 때만 읽는다). 병합 뒤 `test_inspection_runs.py`를 돌린다. 이음매에는 10.1절의 GPT 8이 더 있다 |
| 4 rc-line-1 | 그대로 | `test_soak.py`는 손으로 합친다: fx-linehard-1의 실제 기록을 쓰는 시험에 rc-line-1의 `proven`과 `trigger="hardware"`를 더한다. `test_replay.py`는 fx-linehard-1의 것이다. GPT 5를 더한다 |
| 5 ds-capturebind-1 | 그대로 | 없음 |
| 6 rc-drift-1 | 다르게 본다 | M10, F1, 인코딩은 닫혔다. 그러나 이음매에 넣을 것이 있다: GPT 3과 7(10.1절). GPT 9는 C2로 새로 생기지 않는다 |
| 9 rc-perf-1 | 다르게 본다 | 인코딩은 닫혔다. 그러나 GPT 1과 2의 호출을 여기에서 쓴다(R-T3) |
| 10 ft-lineorig-1 | 그대로 | `a3f4f6729`의 시험을 쓴다. 사진 보관 호출을 옮기는 일(3절)과, 판정 보호 브랜치가 들어오면 지울 예상 실패 표시 5건이 더 있다(그 브랜치의 설계 기록 11절) |
| 11 ft-linetime-1 | 그대로, 더할 것 있음 | 뒤의 병합만이 아니라 **이음매 커밋도 사유를 더한다**(`model_files`, 가린 곳, 되돌리기). 이음매 커밋 뒤에도 `test_line_timing.py`를 돌린다 |
| 12 rc-guard-1 | 다르게 본다 | M15와 M16은 두 번째 사람에게 보이는 판 번호와 빈 이력이다. 둘 다 앞선 판정을 가리는 규칙에서 나오므로 C4 뒤의 rc-guard-1이 무엇을 보이는지에 따라 정한다. 보이지 않는 것을 새로 만들지 않는다 |
| 13 rc-astra-1 | 다르게 본다 | X1의 시험은 비율을 낮추는 장면이다. 비율이 남아 있으면 표시를 지우고, C3으로 비율이 없어지면 시험을 켜고 끄는 장면으로 바꾸거나 이유를 적고 뺀다 |
| 15 au-manual-a | 그대로, 더할 것 있음 | M18의 시험은 `a3f4f6729`, 인코딩은 `team_rollback.py:285`. 이 브랜치가 더하는 백업 목록 시험은 **뒤의 모든 병합에서** 새 저장소의 이름을 적어 통과시킨다. 조용히 빼서 통과시키지 않는다(보안 검토 3차 C) |
| 16 ft-adminops-1 | 다르게 본다 | 분류에서 나온 것은 닫혔다. 예행 4.1의 6(백업 목록)과 7(백업 시각)이 이 이음매에 남는다 |
| 17 ft-upgradecmp-1 | 그대로 | `MV_UPGRADE_START_WAIT=0`을 넣은 두 시험(`test_upgrade_receipt_matches_real_archive`, `test_the_upgrade_tool_keeps_them_and_prints_the_numbers`)은 예행(`dcd973a87`)에서 개발 서버로 돌려 통과했다(각각 19초). GPT 10, 예행 4.1의 6, 8, 9를 더한다 |
| 18 ft-evalsheet-1 | 그대로 | 평가표 폴더를 백업 목록에 적는다(예행 4.1의 6). `photo_identity.py`는 `94809b767`의 것이다 |
| 19 ft-resultcounts-1 | 그대로 | GPT 6은 C3으로 대상이 사라진다(10.6절) |
| 20 ft-labelask-1 | 그대로 | 없음 |
| 21 ds-simple-1 | 그대로 | 19건에 `anomaly_engine_installed()`를 쓴다. 갱신 시험 9건은 `upgrade_site.py`의 별도 프로세스에서 도므로 거기에도 적고, 아무도 돌려 보지 않았으므로 이 병합에서 돌린다 |

5절에 없는 병합 가운데 이음매가 있는 것은 7(ft-regionalign-1), 8(rc-admin-1), 14(rc-explain-1), 22(au-copy-1)다(10.1절). au-copy-1과 rc-guard-1을 합칠 때 두 번째 사람에게 진행 상황을 감추는 일은 하지 않는다. C4로 이번 판은 가림을 약속하지 않는다. B부에서 다시 본다.

## 부록 A. 충돌한 파일

괄호 안은 그 파일의 충돌 구역 수다.

- `fx-linehard-1`: `backend/api/v2/decision_records.py`(1)
- `rc-line-1`: `backend/api/v2/field_evidence.py`(1), `backend/api/v2/field_learning.py`(1), `backend/tests/test_crosscheck_line_server_2026_12_22.py`(6), `docs/manual/line-connection.md`(1)
- `rc-drift-1`: `backend/api/v2/decision_records.py`(4), `backend/api/v2/drift_watch.py`(3), `backend/api/v2/field_evidence.py`(4), `backend/api/v2/field_reviews.py`(2), `backend/api/v2/inspection.py`(7), `backend/api/v2/line_inference.py`(9), `backend/api/v2/operation_trends.py`(1), `backend/api/v2/operations_status.py`(2), `docs/manual/administrator.md`(1), `docs/manual/line-connection.md`(2), `integrations/README.md`(1), `src/renderer/services/generated/apiTypes.ts`(2), `web/src/api/generated.ts`(2), `web/src/messages.operation.ts`(2)
- `ft-regionalign-1`: `backend/api/v2/inspection.py`(10), `backend/api/v2/line_inference.py`(1), `backend/api/v2/operation_trends.py`(1), `backend/api/v2/routes.py`(1)
- `rc-admin-1`: `backend/api/v2/inspection.py`(9), `backend/api/v2/inspection_folders.py`(1), `backend/api/v2/watch.py`(1), `backend/tests/test_crosscheck_paths.py`(1), `web/src/manualPhrases.test.ts`(1)
- `rc-perf-1`: `backend/api/v2/access.py`(1), `backend/api/v2/decision_reasons.py`(1), `backend/api/v2/decision_records.py`(1), `backend/api/v2/designation.py`(1), `backend/api/v2/inspection.py`(1), `backend/api/v2/line_inference.py`(9), `backend/api/v2/operations_status.py`(2), `backend/api/v2/watch.py`(2), `docs/manual/line-connection.md`(1), `docs/rebuild/assistant-coverage.md`(3), `scripts/rebuild/measure_inspection_throughput.py`(1), `src/renderer/services/generated/apiTypes.ts`(1), `web/src/api/fake/index.ts`(1), `web/src/api/fake/inspection.ts`(1), `web/src/api/hooks.ts`(1), `web/src/api/http/index.ts`(1), `web/src/api/types.ts`(1)
- `ft-lineorig-1`: `backend/api/v2/carried.py`(1), `backend/api/v2/field_learning.py`(2), `backend/api/v2/line_inference.py`(9), `backend/api/v2/operation_trends.py`(2), `backend/api/v2/review_queue.py`(1), `backend/main.py`(1), `backend/team_restore.py`(1), `src/renderer/services/generated/apiTypes.ts`(2), `web/src/api/generated.ts`(2)
- `ft-linetime-1`: `backend/api/v2/__init__.py`(1), `backend/api/v2/line_inference.py`(2), `backend/team_server.py`(1), `docs/manual/limits.md`(1), `docs/rebuild/assistant-coverage.md`(3), `src/renderer/services/generated/apiTypes.ts`(2), `web/src/api/fake/index.ts`(2), `web/src/api/generated.ts`(2), `web/src/api/http/index.ts`(2), `web/src/api/types.ts`(2)
- `rc-guard-1`: `backend/api/v2/access.py`(1), `backend/api/v2/decision_records.py`(5), `backend/api/v2/inspection.py`(3), `backend/api/v2/inspection_contract.py`(1), `backend/api/v2/line_inference.py`(2), `backend/api/v2/operation_trends.py`(2), `backend/api/v2/review_queue.py`(5), `backend/assistant/decision_preview.py`(4), `backend/tests/test_crosscheck_followup_2026_12_19.py`(1), `backend/tests/test_crosscheck_paths.py`(1), `backend/tests/test_review_pace_2026_12_20.py`(1), `backend/tests/test_verdict_enumeration.py`(2), `docs/manual/administrator.md`(1), `docs/manual/inspector.md`(1), `src/renderer/services/generated/apiTypes.ts`(1), `web/e2e-team/review-claude-guard.spec.ts`(1), `web/src/api/generated.ts`(1), `web/src/api/inspection.ts`(1), `web/src/api/projectAccess.ts`(2), `web/src/messages.review.ts`(1), `web/src/messages.ts`(1), `web/src/screens/inspection/ReviewMode.tsx`(1)
- `rc-astra-1`: `backend/api/v2/designation.py`(1), `backend/api/v2/field_evidence.py`(1), `backend/api/v2/photo_pages.py`(1), `backend/api/v2/project_removal.py`(2), `backend/api/v2/store.py`(1), `backend/assistant/decision_preview.py`(2), `backend/assistant/runtime.py`(1), `backend/assistant/tool_help.py`(1), `backend/tests/test_assistant_project_removal.py`(1), `docs/manual/administrator.md`(1)
- `rc-explain-1`: `backend/api/v2/designation.py`(1), `backend/api/v2/inspection.py`(4), `backend/api/v2/routes.py`(1), `backend/api/v2/training_options.py`(1), `docs/manual/auto-pass.md`(1)
- `au-manual-a`: `backend/api/v2/inspection.py`(7), `backend/api/v2/inspection_folders.py`(1), `backend/api/v2/inspection_retention.py`(1), `backend/api/v2/live_copies.py`(2), `backend/team_restore.py`(6), `docs/manual/commissioning.md`(1), `docs/manual/limits.md`(1), `docs/manual/line-connection.md`(2), `web/src/screens/admin/BackupCard.tsx`(1), `web/src/screens/admin/StoragePanel.tsx`(1)
- `ft-adminops-1`: `backend/api/v2/access.py`(1), `backend/api/v2/inspection_retention.py`(4), `backend/api/v2/operations_status.py`(1), `backend/api/v2/server_setup.py`(1), `backend/assistant/route_policy.py`(1), `backend/main.py`(1), `backend/team_restore.py`(1), `deploy/backup-scheduled`(1), `docs/deploy.md`(2), `docs/manual/administrator.md`(2), `docs/manual/references.md`(1), `docs/rebuild/assistant-coverage.md`(3), `docs/rebuild/manual-audit-admin-2026-12-22.md`(1), `src/renderer/services/generated/apiTypes.ts`(4), `web/src/api/fake/setup.ts`(1), `web/src/api/generated.ts`(4), `web/src/api/http/setupHttp.ts`(2), `web/src/api/setup.ts`(4), `web/src/api/setupHooks.ts`(2), `web/src/screens/admin/StoragePanel.tsx`(2), `web/src/screens/help/manual.test.ts`(1), `web/src/screens/help/manual.ts`(1)
- `ft-upgradecmp-1`: `backend/api/v2/__init__.py`(1), `backend/api/v2/access.py`(1), `backend/assistant/route_policy.py`(1), `backend/service_environment.py`(1), `backend/team_restore.py`(1), `backend/tests/test_acceptance_rollback_2026_12_22.py`(1), `backend/tests/test_backup_secrets_by_hand_2026_12_22.py`(1), `deploy/backup-scheduled`(1), `deploy/upgrade`(3), `docs/deploy.md`(3), `docs/manual/administrator.md`(1), `docs/manual/references.md`(1), `src/renderer/services/generated/apiTypes.ts`(4), `web/src/api/fake/setup.ts`(2), `web/src/api/generated.ts`(3), `web/src/api/http/setupHttp.ts`(2), `web/src/api/setup.ts`(4), `web/src/api/setupHooks.ts`(4), `web/src/screens/admin/StoragePanel.tsx`(2)
- `ft-evalsheet-1`: `backend/api/v2/__init__.py`(1), `backend/api/v2/line_inference.py`(2), `backend/api/v2/operation_trends.py`(1), `backend/api/v2/routing_forecast.py`(1), `docs/manual/README.md`(1), `docs/rebuild/assistant-coverage.md`(2), `src/renderer/services/generated/apiTypes.ts`(3), `web/src/api/generated.ts`(4), `web/src/screens/operation/OperationScreen.tsx`(1)
- `ft-resultcounts-1`: `backend/api/v2/field_evidence.py`(1), `backend/api/v2/operation_trends.py`(2), `backend/api/v2/report_tables.py`(1), `docs/manual/inspector.md`(2), `src/renderer/services/generated/apiTypes.ts`(1), `web/src/api/generated.ts`(1), `web/src/messages.ts`(2)
- `ft-labelask-1`: `backend/api/v2/designation.py`(1), `backend/api/v2/response_models.py`(1), `backend/api/v2/review_queue.py`(3), `backend/api/v2/routes.py`(1), `backend/api/v2/training_options.py`(1), `backend/assistant/tool_help.py`(1), `src/renderer/services/generated/apiTypes.ts`(2), `web/src/api/generated.ts`(1), `web/src/screens/result/ReviewView.tsx`(1)
- `ds-simple-1`: `backend/tests/test_api_v2_audit_contract.py`(1), `backend/tests/test_crosscheck_verdict.py`(1), `backend/tests/test_day_one_routing.py`(1), `backend/tests/test_operating_model.py`(1)
- `au-copy-1`: `docs/manual/administrator.md`(3), `docs/manual/auto-pass.md`(2), `docs/manual/glossary.md`(1), `docs/manual/inspector.md`(3), `docs/manual/quick-start.md`(1), `docs/manual/reports.md`(1), `web/e2e-http/apply.spec.ts`(1), `web/e2e-http/lifecycle.spec.ts`(1), `web/e2e-http/line.spec.ts`(1), `web/e2e-http/operation-samples.spec.ts`(1), `web/e2e-http/operation.spec.ts`(1), `web/e2e-http/storage-refusal.spec.ts`(1), `web/e2e-team/line-review.spec.ts`(1), `web/e2e-team/team.spec.ts`(1), `web/e2e/drift-watch.spec.ts`(1), `web/src/assistant/inspection.test.ts`(1), `web/src/domain/resumeStep.test.ts`(1), `web/src/messages.access.ts`(1), `web/src/messages.assistantLocal.ts`(1), `web/src/messages.evidence.ts`(2), `web/src/messages.home.ts`(2), `web/src/messages.operation.ts`(3), `web/src/messages.review.ts`(1), `web/src/messages.ts`(6), `web/src/screens/result/JudgmentPhoto.test.tsx`(2)
- `au-manual-b`: `docs/manual/auto-pass.md`(1), `docs/manual/drift-watch.md`(1), `docs/manual/glossary.md`(1), `docs/manual/inspector.md`(3), `docs/manual/quality.md`(1), `docs/manual/quick-start.md`(1), `docs/manual/reports.md`(1), `docs/manual/where-the-model-looked.md`(1)
- `fx-flaky-2`: `web/e2e-http/trends.spec.ts`(1)

## 부록 B. 시간 기록의 분류표에 없는 사유

`capture_unproven`, `commissioning_closed`, `derived_image`, `drift_calculation_failed`, `drift_collecting`, `drift_no_reference`, `drift_recheck`, `duplicate_content`, `engine_error`, `inference_busy`, `inspection_region_hidden`, `inspection_region_unreadable`, `invalid_request_key`, `legacy_model_inputs`, `model_evidence_unavailable`, `model_files_changed`, `model_files_unconfirmed`, `model_not_designated`, `no_photo`, `no_verdict`, `not_delivered`, `photo_incomplete`, `processing_failed`, `removed_before_inspection`, `replaced_before_inspection`, `same_photo_other_part`, `source_decision_waiting`, `stop_unconfirmed`, `synthetic`, `timeout`, `too_large`, `training_history_unavailable`, `unreadable`, `unsupported_format`

## 부록 C. 사진을 열지 않고 합격으로 판정하는 시험

- `test_crosscheck_astra_round2_2026_12_22.py`: `test_current_rule_is_usable_after_model_hold`, `test_late_policy_cannot_release_photo`
- `test_crosscheck_existing_linehard_2026_12_22.py`: `test_unreadable_after_scoring_requires_statement`
- `test_crosscheck_explain_round2_2026_12_22.py`: `test_dispute_new_decision_and_agreement`
- `test_crosscheck_verdict_round5_2026_12_22.py`: `test_role_change_cannot_supply_second_vote`, `test_undo_against_second_check`
- `test_evaluation_sheets.py`: `test_inspected_photos_reach_the_sheet_only_after_a_person_decides`, `test_the_sheet_reads_real_inspections_of_every_model_kind`
- `test_opinions_2026_12_22.py`: `test_the_record_of_a_photo_keeps_what_each_person_meant`
- `test_region_hidden.py`: `test_a_repeated_pass_of_a_person_waits_for_a_person_again`, `test_an_unchanged_region_and_a_person_keep_their_pass`
- `test_review_claude_drift_2026_12_22.py`: `test_the_line_waits_for_the_watch_of_its_own_key_and_so_does_a_resend`
- `test_review_guard_carry_2026_12_22.py`: `test_the_decision_is_carried_once_the_second_person_agreed`
- `test_second_check_draw_2026_12_22.py`: `test_a_drawn_pass_is_still_offered_to_a_second_person_after_the_percentage_is_lowered`, `test_a_pass_waiting_for_its_second_person_is_copied_to_the_review_folder`, `test_a_pass_waiting_for_its_second_person_is_not_repeated_in_a_later_inspection`
- `test_verdict_settlement_2026_12_20.py`: `test_a_photo_disagreement_waits_until_a_manager_settles_it_with_a_reason`
- `test_waiting_pass_outputs_2026_12_22.py`: `test_a_frozen_photo_drawn_afterwards_is_no_verified_truth`, `test_a_waiting_pass_is_no_field_candidate`, `test_figures_count_a_held_pass_that_waits_as_open`, `test_search_pages_do_not_lose_or_repeat_a_waiting_pass`, `test_the_drift_report_reads_a_waiting_pass_as_a_review`, `test_the_evaluation_list_takes_a_decision_only_after_both_people`, `test_the_pass_goes_out_once_when_the_second_person_agrees`
