# 통합 예행 기록 (2026-12-22)

열린 작업 27개를 정한 순서대로 임시 브랜치 `int-rehearsal-1`에 합쳐 보고, 합칠 때 깨지는 곳과 작성자가 미리 고칠 것을 적은 기록이다. 시작점은 `b7b1ccc33`이다. 이 브랜치는 어디에도 합치지 않는다. 진짜 줄기는 각 브랜치의 마지막 상태로 다시 만든다.

규칙은 하나다. 불량이 합격으로 나가면 안 되고, 재검이 늘어나는 것은 받아들인다. 두 브랜치의 뜻이 다르면 합격이 적은 쪽을 택하고 담당자가 정할 일로 적었다.

## 0. 먼저 볼 것

1. **27개가 모두 합쳐진다.** 충돌이 있던 브랜치는 21개, 파일은 215개다. 막히거나 뺀 브랜치는 없다. 해소는 모두 기록했고 다시 쓰인다(7절).
2. **합친 뒤 불량이 합격으로 나갈 수 있는 열린 곳이 하나 있다.** 모델 파일이 바뀐 뒤의 재전송과 사본을 막는 `model_binding.pass_stop`을 부르는 코드가 없다. fx-linehard-1과 fx-verdictout-1이 진짜 통합 전에 넣어야 한다.
3. **합쳐야만 보이는 결함 10가지를 고치고 시험을 두었다**(4.1절). 충돌로는 드러나지 않는다. 두 번째 사람에게 첫 판정이 새는 것이 다섯 가지, 백업에서 새 자료가 빠지는 것이 네 이름이다.
4. **시험이 멈추는 곳이 하나 있었다.** rc-admin-1의 시험 하나가 끝나지 않는다. 고치지 않으면 전체 시험이 거기서 선다.
5. **가장 큰 다시 충돌은 fx-verdictout-1이다.** 예행 뒤에 올린 커밋이 11개 파일에서 충돌하고 정지 조건을 묻는 곳을 하나 더 만든다. 이 브랜치의 마지막 상태를 먼저 정하고 시작한다.
6. **순서는 그대로 둔다.** 바꿀 이유를 찾지 못했다.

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

22시 무렵 확인했다. `충돌`은 예행의 마지막 상태에 그 커밋을 더할 때 다시 충돌하는 파일이다.

| 브랜치 | 새 커밋 | 충돌 |
| --- | --- | --- |
| fx-verdictout-1 | `d4f5e8945` (5개) | 11개. `copy_verdict.py`, `decision_reasons.py`, `decision_records.py`, `home_summary.py`, `inspection.py`, `inspection_contract.py`, `report_tables.py`, `test_crosscheck_resultcounts_2026_12_22.py`, `web/src/api/inspection.ts`, `messages.ts`, `ReviewMode.tsx` |
| rc-line-1 | `6941e225c` (3개) | `docs/manual/line-connection.md` |
| rc-drift-1 | `f866f8452` (1개) | `drift_watch.py`, `watch.py` |
| ft-regionalign-1 | `cd0b0d198` (2개) | `web/src/manualPhrases.test.ts` |
| au-copy-1 | `dfffc8861` (22개) | 7개. `test_drift_watch.py`, `glossary.md`, `reports.md`, `driftWatch.ts`, `fieldNotice.ts`, `messages.ts`, `FirstGuide.tsx` |
| rc-admin-1 `41fdcbd32`, rc-perf-1 `2f522fcad`, ft-lineorig-1 `068bd2570`, ft-adminops-1 `8d3ed3be3` | | 없음 |

fx-verdictout-1의 새 커밋에는 `pass_stops.py`가 생겼다. "저장된 합격을 지금 내보내도 되는가"를 묻는 곳이 fx-linehard-1의 `automatic_pass_stop`과 둘이 되므로, 진짜 통합에서 가장 먼저 정할 일이다(5절).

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

### rc-astra-1

1. `check_second`와 `SECOND`(`decision_preview.py:160`, `:27`)는 rc-guard-1의 `require_own_screen`으로 바뀐다. 도우미는 두 번째 의견을 전혀 받지 않으므로 시험 3개의 기대가 바뀐다. `예행`
2. 합격을 승인하는 시험은 카드를 연 지 0.4초가 지나야 승인된다. 공용 함수 `finish`에서 기다리게 했다. `예행`
3. `designation.designate`(`backend/api/v2/designation.py`)가 미리 보기를 다시 읽으면서 **읽는 사이에 다른 관리자가 운영 모델을 바꾼 것을 놓친다**. `expectedActiveModelId`를 보내지 않은 요청은 409 `designation_changed` 대신 200으로 지정된다. `_reviewed`가 처음 읽은 운영 모델과 마지막에 읽은 것을 비교해 다르면 거절한다. 시험 `test_crosscheck_mutation_2026_12_17.py::test_designation_refuses_when_the_operating_model_changes_during_its_preview`가 자기 브랜치에서도 실패하며, 예행에서 고치지 않았다.
4. 같은 파일의 `test_drift_alerts_are_sent_only_for_the_operating_model`은 자기 브랜치에서도 실패한다. 시험의 상태에 `designationHistory`가 있어야 운영 모델로 인정된다. `예행`
5. `model_version.version`은 rc-perf-1의 `model_binding.fingerprint`와 같은 것을 다시 계산한다.

### rc-explain-1

1. `explanation_access`가 지금의 비율로 물어서 비율을 낮추면 가린 지도가 열렸다. `review_claims.checking`으로 바꿨다. `예행`
2. `_kept_picture`(:141)가 예전 저장소만 읽어 새로 보관한 라인 사진을 찾지 못했다. `kept_line_photos.kept_photo`로 바꿨다. `예행`
3. 비율을 0으로 낮춰도 대기 중인 사진이 있으면 이전 판의 미리 보기 지도는 계속 닫힌다. `test_explanation_access_2026_12_22.py`의 기대를 그렇게 바꿨다. 예상 실패 X5의 표시는 rc-perf-1이 원인을 없앴다. `예행`

### au-manual-a

1. `team_contents`의 목록은 다른 브랜치가 새 파일을 만들 때마다 늘어나야 한다. 빠지면 백업에 들어가지 않는다. 예행에서 빠져 있던 이름은 `server-settings`, `upgrade-comparison.json`, `photo-pixels.sqlite`, `evaluation-sheets`다. 마지막 것이 빠지면 저장한 평가표가 복원한 서버에서 모두 "손상"으로 보인다. 시험 `test_the_list_of_backup_contents_knows_what_other_branches_write`를 가져가고 새 이름이 생길 때 한 줄씩 더한다.
2. `administrator.md:534`, `:535`의 HTTP 409 두 줄은 거짓이 된다. 재전송은 200 재검이다. `예행`
3. `inspection_retention.mark_copy`와 `service_environment`의 예전 함수를 없앴는데 ft-adminops-1과 ft-upgradecmp-1이 부른다. 두 브랜치의 차례에 고친다.

### ft-adminops-1

1. `mark_copy` 호출(`inspection.py:2564`)과 `server_care._unsupported_folders`(:430)를 없앤다. au-manual-a는 기록으로 사본을 찾는다. `예행`
2. 예약 백업 시험(`test_server_care_2026_12_22.py`의 `timer`)은 au-manual-a 뒤에 `MODU_SERVICE_ENV`를 정해 주어야 한다. 정하지 않으면 백업이 거절되어 6개가 실패한다. `예행`
3. `test_a_project_whose_settings_cannot_be_read_refuses_the_whole_restore`는 예행에 넣은 커밋(`d033f155b`)에서 실패한다. 새 커밋 `8d3ed3be3`이 고쳤다.
4. `backup_schedule.rotate`(:273)와 `rotation_order`(:265)는 au-manual-a의 `backup_rotation` 때문에 아무도 부르지 않는 두 번째 사본이다. 지운다.
5. `service_environment._assignments`가 짝을 돌려주게 바뀌어, 백업 시각이 있는 서버의 모든 화면이 `AttributeError`로 멈출 뻔했다. `예행`
6. 담당자가 정할 일: 보관 기간을 정하기 **전에** 만든 사본도 지울지. 이 브랜치의 문구는 지우지 않는다고 했고 au-manual-a의 코드는 기록이 있으면 지운다. 문구를 코드에 맞췄다.

### ft-upgradecmp-1

1. 갱신이 실패했을 때: 이 브랜치의 자동 되돌림과 au-manual-a의 "멈춘 채로 둔다" 가운데 앞을 택했다. 되돌리는 길이 둘(`deploy/upgrade --return`, `deploy/rollback`)이다. 하나로 줄일지 정한다.
2. 비교 도구가 `field_images`만 읽어 새로 보관한 사진을 건너뛰었다. `예행`
3. `upgrade_return._missed`(:366)는 놓친 불량을 자기 방식으로 읽는다. rc-drift-1의 함수를 부른다. `files_digest`(`upgrade_comparison.py:309`)는 네 번째 모델 지문이다.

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
| fx-verdictout-1 | `test_inspection_runs.py::test_legacy_status_counts_track_evidence_and_do_not_read_photo_rows`, `::test_existing_status_database_adds_an_index_for_reject_suspension_once`, `::test_today_groups_returned_copies_and_opens_the_first_reviewable_photo[True]`, `test_inspection_carry.py::test_status_cannot_combine_old_evidence_with_new_completion` | `index_decided`가 `reviewer` 열이 없는 검사 파일에서 멈춘다 |
| fx-verdictout-1 | `test_inspection_runs.py::test_overlapping_review_commits_verify_every_revision_and_keep_both_ledgers_atomic[False]`, `[True]` | 시험의 대기 지점이 `_commit_review`의 새 읽기와 맞지 않는다 |
| fx-verdictout-1 | `test_review_verdict_fixes_2026_12_18.py::test_a_disputed_decision_returns_its_repeats_and_weighs_until_a_person_settles_it`, `::test_precheck_counts_a_repeat_of_a_decision_left_in_dispute` | 다툼이 있는 판정을 이어받은 사진의 사유가 `source_decision_waiting`으로 바뀌었고, 갱신 전 점검이 그 사유를 세지 않는 것으로 보인다 |
| ft-linetime-1 (합친 뒤) | `test_line_timing.py::test_every_reason_of_the_product_is_placed`, `::test_what_rewrites_a_reason_and_what_finds_a_decision_are_placed` | 분류하지 않은 사유 34개(부록 B). 작성자가 정한다 |
| rc-astra-1 | `test_crosscheck_mutation_2026_12_17.py::test_designation_refuses_when_the_operating_model_changes_during_its_preview` | 3절 rc-astra-1의 3 |
| ft-adminops-1 | `test_server_care_2026_12_22.py::test_a_project_whose_settings_cannot_be_read_refuses_the_whole_restore` | 새 커밋 `8d3ed3be3`이 고쳤다 |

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
| 자동 합격 보류 사유 | `field_evidence.HELD_REASONS`, `report_cover.HELD_REASONS` | 둘 다 |
| 촬영을 확인하지 못한 사유 | `line_answers.CAPTURE_UNPROVEN`, 게이트웨이의 같은 값 | 서버와 게이트웨이가 하나씩 |
| 보류나 불합격을 적는 중이라는 표시 | `line_stops`의 알림, `drift_gate`의 `found` | 둘 다. 먼저 읽힌 쪽이 사유를 정한다 |
| 대기 중 판정의 표시 | `review_claims.unconfirmed_passes`, `review_counts.verdict_now` | 첫째만 |

## 6. 시험

**중간 상태다.** 서버의 부하가 저녁 내내 60에서 128이어서 마지막 시험이 아직 끝나지 않았다. 수는 끝난 뒤에 다시 적는다.

- 합친 브랜치들이 바꾼 백엔드 시험 파일 163개를 대상으로 한다. 파일마다 따로 돌린다.
- 예행 수정 전 커밋에서 서버가 끝낸 파일과 Mac에서 돌린 파일의 실패는 모두 원인을 찾았다. 4.3절에 적은 것이 남은 실패다.
- 판정의 모든 순서를 열거하는 `test_verdict_enumeration.py`에서 라인 기록(모형)과 이어받은 사진(실제 경로)은 합친 규칙에서 통과했다. 나머지는 돌리는 중이다.
- 화면의 형 검사, 단위 시험, 문법 검사와 `integrations/tests`는 아직 돌리지 않았다.

## 7. 기록한 해소를 다시 쓰는 방법

충돌한 파일 **215개**의 해소를 저장소 공용 `rr-cache`에 남겼다(같은 충돌을 두 번 만난 파일은 하나로 저장된다). 기록은 파일 단위이며, 파일 안의 충돌이 모두 같을 때만 다시 쓰인다. 작성자의 브랜치가 그 파일의 충돌 구역 근처를 바꿨으면 다시 쓰이지 않는다.

자기 브랜치에서 앞선 줄기를 합칠 때 이렇게 한다. 설정은 바꾸지 않는다.

```sh
git -c rerere.enabled=true -c rerere.autoUpdate=true merge --no-ff <합칠 브랜치>
git -c rerere.enabled=true rerere status      # 여기 남은 파일만 손으로 해소한다
git diff --check && git diff HEAD --stat      # 다시 쓴 해소도 읽어 본다
```

기록을 남긴 뒤 21번의 충돌 있는 합치기를 처음부터 다시 해 보았다. 충돌한 파일 215개가 모두 기록에서 풀렸고 손으로 풀 것은 남지 않았다. 그 가운데 8개는 합치기 커밋의 내용이 아니라 **나중에 바로잡은 내용**으로 다시 기록했다. `drift_watch.py`, `operations_status.py`, `carried.py`, `decision_records.py`, `access.py`, `administrator.md`, `drift-watch.md`, `test_operating_model.py`다. `inspection.py`는 새 fx-verdictout-1과 두 번 세게 되므로 일부러 예전 해소를 두었다.

이 확인은 예행에서 합친 커밋끼리의 결과다. 작성자가 그 뒤에 고친 파일은 2절의 표처럼 다시 충돌할 수 있다.

기록은 충돌한 파일에만 있다. 충돌하지 않았지만 고친 것은 예행 브랜치의 합치기 커밋과 그 뒤의 `Rehearsal …` 커밋에서 옮긴다. `git show --stat <커밋>`으로 파일을 보고 `git cherry-pick -n <커밋>`으로 가져온다.

## 8. 진짜 줄기를 만들 때

1. 순서는 이 기록과 같다. ds-driftgate-1은 넣지 않았다.
2. 생성 파일(`src/renderer/services/generated/apiTypes.ts`, `web/src/api/generated.ts`, `docs/rebuild/assistant-coverage.md`)은 손으로 합치지 않는다. 합칠 때는 앞쪽 것을 두고, 끝에 개발 서버에서 `scripts/generate_api_types.py`, `generate_web_api_types.py`, `generate_assistant_coverage.py`를 한 번 돌린다.
3. 합칠 때마다 `python -c "import backend.team_server"`와 이름 대조를 먼저 한다. 충돌 없이 합쳐진 파일이 없어진 함수를 부르는 일이 가장 많았다.
4. 시험이 멈추면 `-o faulthandler_timeout=240`이 멈춘 곳을 적어 준다.
5. `backend/tests/conftest.py`의 임시 장치는 넣지 않는다.

## 9. 확인하지 않은 것

- 전체 백엔드 시험은 돌리지 않았다. 서버 부하가 30 아래로 내려가지 않았다.
- 브라우저 시험(Playwright)은 돌리지 않았다. `web/e2e-team/label-confirmation.spec.ts:44`는 읽은 코드로 보아 실패한다.
- Windows에서 돌리지 않았다. 게이트웨이 설치 묶음도 실제로 설치해 보지 않았다.
- 실제 자료 폴더의 이전, 백업, 갱신을 하지 않았다. 시험이 만든 폴더에서만 확인했다.
- 2절의 새 커밋은 합치지 않았다. 충돌하는 파일만 셌다.
- 설명서와 화면의 문장은 충돌한 곳과 거짓이 된 것을 찾은 곳만 읽었다. 모든 쪽을 다시 읽지는 않았다.
- 27개 브랜치를 따로 검토하지 않았다. 찾은 결함은 합치면서 부딪힌 것이다.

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
- `test_crosscheck_explain_round2_2026_12_22.py`: `test_dispute_new_decision_and_agreement`
- `test_crosscheck_verdict_round5_2026_12_22.py`: `test_role_change_cannot_supply_second_vote`, `test_undo_against_second_check`
- `test_evaluation_sheets.py`: `test_inspected_photos_reach_the_sheet_only_after_a_person_decides`, `test_the_sheet_reads_real_inspections_of_every_model_kind`
- `test_region_hidden.py`: `test_a_repeated_pass_of_a_person_waits_for_a_person_again`, `test_an_unchanged_region_and_a_person_keep_their_pass`
- `test_review_claude_drift_2026_12_22.py`: `test_the_line_waits_for_the_watch_of_its_own_key_and_so_does_a_resend`
- `test_review_guard_carry_2026_12_22.py`: `test_the_decision_is_carried_once_the_second_person_agreed`
- `test_second_check_draw_2026_12_22.py`: `test_a_drawn_pass_is_still_offered_to_a_second_person_after_the_percentage_is_lowered`, `test_a_pass_waiting_for_its_second_person_is_copied_to_the_review_folder`, `test_a_pass_waiting_for_its_second_person_is_not_repeated_in_a_later_inspection`
- `test_verdict_settlement_2026_12_20.py`: `test_a_photo_disagreement_waits_until_a_manager_settles_it_with_a_reason`
- `test_waiting_pass_outputs_2026_12_22.py`: `test_a_frozen_photo_drawn_afterwards_is_no_verified_truth`, `test_a_waiting_pass_is_no_field_candidate`, `test_figures_count_a_held_pass_that_waits_as_open`, `test_search_pages_do_not_lose_or_repeat_a_waiting_pass`, `test_the_drift_report_reads_a_waiting_pass_as_a_review`, `test_the_evaluation_list_takes_a_decision_only_after_both_people`, `test_the_pass_goes_out_once_when_the_second_person_agrees`
