**통합의 기반으로 쓰기에 적합하지 않습니다.**

# 판정과 출력 합류 검토 · 2026-12-23

최종 검토 기준은 `eb22b4286`입니다. `cf2375e84`에서 처음 검토하고 이후 변경을 합쳐 재확인했습니다. 라인과 자동 합격을 닫아도, 두 사람 확인을 켠 상태에서 관리자 한 명의 합격으로 정리가 끝나는 경우가 있습니다. 중대 14건과 경미 1건을 확인했습니다. 이 중 J6과 J6b는 라인을 연 경우에만 해당합니다. 먼저 두 사람 확인을 적용할 때 빠지는 경우(J1·2·5), 원장과 검사 파일을 대조할 때 사라지는 불합격(J4·9·11·14), 확인 뒤 공개까지 판정이 바뀌는 경우(J3·8·12·13)를 고쳐야 합니다.

제품 위치는 `backend/api/v2/` 기준입니다. 각 행의 시험은 `backend/tests/test_crosscheck_join_2026_12_23.py`에 있습니다. 마지막 결과 비교에서 지정한 예외가 생길 때만 예상 실패로 인정합니다. 요청 실패, 준비 오류, 시간 초과는 그대로 실패합니다.

| 번호와 심각도 | 파일과 행 | 순서와 확인한 차이 | 최소 수정 |
|---|---|---|---|
| J5 중대 | `decision_records.py:766–781`, `review_claims.py:269–283` | 두 사람 확인을 켭니다. 관리자가 불합격을 내리고 다른 사람이 되돌리기를 누르면 이견이 됩니다. 같은 관리자가 합격으로 정리합니다. 합격을 말한 사람은 한 명인데 원장과 사진이 모두 합격입니다. `test_one_good_in_settlement` | 정리라는 이유만으로 확인을 면제하지 말고, 정리 시점에 유효한 두 명의 합격이 없으면 재검으로 두십시오. |
| J1 중대 | `access.py:114–118`, `inspection.py:1898–1906,2589–2591` | 확인이 꺼졌을 때 첫 합격 요청의 접근 검사를 마칩니다. 판정 저장 전에 관리자가 확인을 켭니다. 저장 응답만 OK이고 직후 사진은 REVIEW와 pending입니다. `test_switch_before_first_decision` | 변경 거래 안에서 읽은 설정을 응답의 두 사람 확인에도 쓰십시오. 영역 변경에도 같은 처리가 필요합니다. |
| J2 중대 | `review_claims.py:102–110` | 두 사람이 각자 합격을 입력한 뒤 저장된 둘째 의견에서 verdict만 빠진 상태로 복원합니다. agree 표시와 첫 판정만으로 원장이 합격입니다. `test_absent_second_verdict` | 직접 고른 둘째 판정이 없으면 대조 불가로 처리하십시오. 앞 판정을 보고 명시적으로 동의하는 방식도 저장할 때 동의한 값을 적으십시오. |
| J4 중대 | `carried.py:1740–1758,1786–1804` | 합격 때 검사 파일을 보관하고 불합격으로 정정합니다. 원장은 최신이고 검사 파일만 보관본인 상태에서 첫 비교를 합니다. 불합격과 변경 이력 두 건이 합격과 이력 한 건으로 바뀝니다. `test_older_receipt_against_new_reject` | 원장 이력이 더 길거나 갈라지면 뒤의 불합격을 보존하고 대조가 끝날 때까지 재검으로 두십시오. |
| J9 중대 | `carried.py:1643–1658,1880–1886` | 불합격 후 원장 행만 빠지고 검사 파일과 색인은 남아 있습니다. 같은 버전으로 다시 시작하면 사진은 불합격인데 원장 목록에 이 기록이 없습니다. `test_gap_in_ledger_itself` | 색인에서 원장으로도 대조하고 빠진 검사를 다시 읽으십시오. |
| J10 중대 | `carried.py:1213–1226,1648–1656,1927–1953` | 이전 판에서 이어받은 합격의 검사 파일과 photo_copies 행만 빠진 상태로 복원합니다. 업그레이드와 재시작 뒤에도 원장에 저장된 값은 합격입니다. 목록은 재검인데 일일 추이는 원본을 포함해 합격 2건을 셉니다. `test_lost_receipt_during_conversion` | 원장의 출처 표시로도 대상을 찾고, 검사 파일이 없어도 원장과 집계를 먼저 재검으로 바꾸고 한 번만 세십시오. |
| J11 중대 | `carried.py:454–475,1643–1656`, `pass_stops.py:318–334` | 같은 사진을 두 이름으로 검사한 뒤 첫 검사에서 불합격을 내립니다. 첫 검사 근거에서 화소 식별값만 빠진 채 다시 대조합니다. 두 번째 검사에 합격을 입력하면 사진과 원장 모두 합격입니다. `test_lost_pixels_on_the_reject` | 불합격 쪽 식별값도 원본에서 복구하고, 연결을 확인하지 못하면 대조를 끝내지 마십시오. |
| J14 중대 | `carried.py:1643–1658,1879–1886` | 같은 사진에 첫 검사 불합격과 둘째 검사 합격이 있어 둘째는 재검입니다. 첫 검사 원장 행의 마지막 필드 뒤에 쉼표가 있고 그 불합격 색인이 빠진 상태로 시작합니다. 첫 사진은 불합격인데 둘째 사진은 합격으로 바뀝니다. `test_unreadable_without_reject_index` | 유효하지 않은 행도 기본 키에서 검사 번호를 얻어 다시 읽으십시오. 원본도 확인되지 않으면 합격을 보류하십시오. |
| J3 중대 | `decision_records.py:1557–1565,1606–1633` | 발송할 합격을 읽은 다음 발송 번호를 확정하기 전에 두 사람 확인을 켭니다. 사진은 재검인데 합격 알림 한 건이 나갑니다. `test_raise_before_claim` | 발송을 결정하는 거래 안에서 설정 차수와 현재 판정을 다시 확인하십시오. |
| J13 중대 | `decision_records.py:1625–1633,1645–1657` | 발송 번호를 받은 뒤 본문을 만들기 전에 본인이 합격을 철회합니다. 아직 전송 호출은 한 번도 없었습니다. 이후 합격, 재검 순으로 전달됩니다. `test_undo_before_transport` | 발송 번호를 예약하는 시점과 실제 전송을 시작하는 시점을 구분하고, 전송 시작 때 최신 번호인지 확인하는 동안 변경을 직렬화하십시오. |
| J8 중대 | `inspection.py:3064–3067`, `live_copies.py:144–150` | 판정별 복사 폴더 이름 변경 직후 저장 완료 전에 입출력 오류를 냅니다. 다시 시작해 불합격으로 정정하고 전수 대조해도 합격 폴더에 한 장이 남습니다. `test_restart_between_rename_and_receipt` | 공개할 파일 목록을 먼저 확정 저장하고, 재시작 때 공개가 끝났는지 대조하십시오. |
| J12 중대 | `reports.py:63–64,93–107`, `report_tables.py:681–687` | 합격 보고서 작성 중 HTML을 쓴 뒤 XLSX 쓰기를 멈춥니다. 불합격을 저장하고 보고서가 아직 작성 중임을 확인합니다. 발급을 마치면 새 HTML의 현재 판정은 합격입니다. `test_reject_before_report_issue` | 발급 직전에 검사·원장·설정 차수를 대조하고 바뀌었으면 다시 작성하십시오. 이미 발급된 파일은 유지하십시오. |
| J7 중대 | `second_check_raise.py:71–76,96–100` | 판정별 복사 후 확인을 켜서 재검 폴더로 옮기고 확인을 끕니다. 다시 켜기 전 미리 보기는 합격 파일 한 장을 셉니다. 실제 합격 폴더는 비었고 재검 폴더에 한 장입니다. `test_raise_preview_after_a_move` | 이미 옮겼거나 없어졌다고 기록한 사본은 미리 보기에서 빼십시오. |
| J6 중대 · 라인 | `line_inference.py:985–995`, `decision_records.py:769,819–827`, `pass_stops.py:341–343` | 확인이 꺼진 상태에서 라인 기록을 한 사람이 불합격 후 합격으로 정정합니다. 확인을 켜도 원장과 같은 요청의 새 응답 모두 합격입니다. `test_line_single_good_after_raise` | 첫 응답은 보존하고 새 조회와 재전송은 현재 설정으로 확인하십시오. |
| J6b 경미 · 라인 | `line_inference.py:985–995`, `verdicts.py:674–682` | 확인을 켠 상태에서 한 사람이 불합격 후 합격으로 정정하고 확인을 끕니다. 원장과 재전송은 계속 둘째 사람을 기다립니다. `test_line_wait_after_switch_off` | 다른 중지 사유가 없으면 현재 설정에 따라 대기를 해제하십시오. |

## 아홉 항목의 확인 범위

1. **C1과 읽기 경로.** 이전 판과 같은 저장 상태를 만든 뒤 비교 전에는 `not_repeated`, 비교 후에는 `carried_pass_ended`에 따라 사진과 원장이 재검인지 확인했습니다. 남는 차이는 대조 대상 자체가 빠지거나 이전 자료로 바뀌는 J4·9·10·11·14과 아래 다섯 집계 열입니다.
2. **C2와 되돌리기.** 사진과 라인의 직접 판정, 합의, 이견, 다른 사람의 되돌리기, 관리자 정리와 그 철회, 영역 확인 철회(사진), 이전 `held`를 대조했습니다. 합격을 되살리는 단독 철회는 확인하지 못했습니다. 라인 대기 예외는 아래에 구분했습니다.
3. **C3과 두 사람 확인.** 입력 전후, 첫째와 둘째 사이, 복사 중, 대기 중 설정 변경과 두 계정의 판정 관계를 확인했습니다. J1·2·5·6·6b·7입니다. 정상 복사 후 확인을 켜면 합격 파일이 재검으로 이동했습니다.
4. **C5와 동시 요청.** 같은 차수의 불합격과 철회는 200과 409로 갈렸고, 동의와 불합격을 함께 보내면 마지막 사진이 불합격이었습니다. 복사 준비 후 다른 검사에서 같은 사진을 불합격으로 정하자 복사가 409로 거절됐습니다. 알림, 폴더 저장, 보고서 발급은 J3·8·12·13입니다.
5. **첫 시작.** 버전 5에서 6으로 넘어가는 도중 중단, 두 프로세스 재시작, 삭제한 원본 검사, 목록 DB 부재, 대조 중 요청을 확인했습니다. 대조가 끝나도 원장과 검사 파일이 다를 수 있는 조건은 J4·9·10·11·14입니다.
6. **현재 판정.** 원장 목록·검색·내보내기, 사진 목록·행, CSV와 JSONL, 서명 표와 표지, 발급본, 도우미의 사진·기록과 승인 카드, 변경 응답을 대조했습니다. J1·3·12·13처럼 판정 결정과 출력 사이에 다른 요청이 끼어들면 결과가 다릅니다. 이미 발급한 파일이 그대로인 것은 기대한 동작입니다.
7. **한 검사 안의 수.** 25장 중 불합격 3장, 합격 대기 4장, 나머지 18장에서 합격·불합격·재검은 0·3·22였습니다. 첫 불합격에 다른 사람이 합격 의견을 내면 0·2·23이 되고 보관 후에도 같았습니다. 카드·탭·행·CSV·서명 표를 대조했습니다. 분류의 OK 한 장은 카드·사진·탭에 한 장이고 CSV에 ‘분류 · OK’로 나왔습니다.
8. **바뀐 기대값.** 원보고서 7절 두 표의 순서대로 아래에서 판단했습니다. 판정이 엄격해진 행과 시험의 주제가 달라진 행을 구분했습니다.
9. **남은 예상 실패.** 다섯 집계 열, 라인 답변 두 곳, 현장 근거 두 곳, C4 네 건, 결과 집계 표시 15개, 대기 시간 한 건을 아래에서 구분했습니다. 이 표시 자체에서 라인과 자동 합격을 닫은 배포판의 새 합격 경로를 찾지는 못했습니다. J5는 이 두 기능을 모두 쓰지 않아도 생깁니다.

### 읽는 곳과 첫 시작

- `verdicts.photo`의 직접 독자는 `photo_history.History.derive`입니다. `fold`는 판정 안과 `History.standing`에서 이력을 정리합니다. `opinions.with_agreements` 안의 `_last_stood`가 이전 의견의 순서를 구합니다. 이력과 의견만으로 현재 합격을 발행하는 출구는 찾지 못했습니다.
- `verdicts.line`은 `carried.derive_line`, `decision_records._line_says_otherwise`와 `_stands_now`, `line_inference.current_answer`, `line_action`, `after_undo`, `settle_line`, `pass_stops.ended`에서 사용됩니다. 마지막 함수는 이전 합격 표시용입니다. 현재 응답과 같은 요청의 재전송은 구분했습니다. 이전 판이 남긴 라인 합격은 비교 전후 모두 재검이고 원래 합격은 `recordedVerdict`에 남습니다.
- 저장된 판정의 직접 독자 중 `inspection.status`, `decision_records.decision_summary`, `operation_trends`, 검색·탭 필터와 확인 목록은 저장값을 집계합니다. 같은 구판 자료를 비교하기 전에는 원장의 합격이 집계에 포함될 수 있습니다. 정상 전환 후에는 그 합격이 빠집니다. J10은 완료 뒤에도 저장값이 바뀌지 않는 별개 문제입니다. `decision_response`, `current_verdicts`, `copy_verdict`, 알림의 `_published`, `report_tables`, 도우미의 `standing_verdicts`와 `decision_preview`는 준비 여부 또는 현재 중지 사유를 거칩니다.
- 프로젝트 조회, 홈 요약, 검토 목록의 준비 검사를 추적했습니다. 첫 `_reread`를 멈추면 프로젝트·검토·검사·원장 조회, 업로드와 판정 변경이 503 `upgrade_check_running`으로 거절됩니다. 진행 조회는 0/3을 읽습니다. `ensure`는 `end_carried_passes`, `index_gaps`, `rebuild` 뒤 준비 완료를 표시하고 나서 `flush`를 호출합니다. 마지막 처리 직전에 대기 행 한 건을 남겨 두고 추이를 요청해도 완료 후보다 많은 합격은 관찰하지 못했습니다.
- 원본 검사를 보관 후 삭제하고 전환한 두 건은 모두 재검이었고 목록 DB를 치운 뒤 다시 시작해도 유지됐습니다. 이는 삭제가 완료된 상태입니다. 대조 중간에 삭제가 끝나는 모든 순서, 실제 저장 장치 손상, 백업 묶음 전체의 가져오기 화면은 시험하지 않았습니다. J4는 검사 DB의 SQLite 백업만 과거로 돌렸고 J2·9·10·11·14는 표에 적은 대로 일부 값이 빠지거나 형식이 다른 저장 상태를 만들었습니다.

### 되돌리기와 두 사람 확인

- 사진에 여전히 유효한 불합격이 있으면 불합격이고, 되살아날 합격은 재검에 `decision_undone`입니다. 기존 `held`의 불합격과 충돌한 사진은 `conflicting_decisions`였습니다. 최초 라인 응답이 불합격이면 이력을 바꿔도 그 응답은 불합격으로 남습니다. 그 밖에 합격이 되살아날 라인은 재검입니다. 과거 합격을 확인할 수 있는 경우에만 사진의 `saidPass`와 원장의 `ended` 경로로 당시 판정을 구분합니다. 구판 `held`를 넣은 두 기록의 원장은 모두 현재 재검, `recordedVerdict` 합격이었습니다. 대기 중인 첫 합격에는 `handoutStop` 대신 `secondCheck=pending`이 있습니다. 라인에는 별도 영역 철회 요청이 없습니다.
- 라인에서 같은 사람이 대기 합격을 불합격으로 바꾸고 철회하면 변경 응답은 `second_check_pending`, 재시작 후 재전송도 재검입니다. 다른 사람이 새로 합격을 내면 합격이 되고 그 동의를 철회하면 재검입니다. 철회만으로 통과하지는 않습니다. 다만 불합격 이전의 합격 의견을 다시 쓰므로 둘째 의견이 잘못되면 첫 사람이 다시 확인하지 않은 부품이 나갈 수 있습니다. 라인을 열기 전 사진과 같이 첫 판정도 다시 받는 편이 C2에 맞습니다.
- 공백만 다른 이름은 동일인입니다. 대소문자가 다르면 `two_people`은 다르게 보며 계정 저장소도 계정명을 구분합니다. 대소문자는 함수 비교만 했습니다. 표시 이름 변경 뒤 같은 계정의 두 번째 판정은 정상 처리됐습니다. 배정 뒤 계정 사용을 중지하거나 프로젝트에서 제외하면 제출이 거절됐습니다. 계정명 자체 변경과 계정 삭제는 해당 요청이 없어 시험하지 않았습니다. 서로 다른 판정과 저장된 동의의 판정 불일치는 대조했습니다. J2는 직접 고른 두 번째 판정이 저장 자료에서 사라진 경우입니다.

## 7절 기대값 검토

첫 표의 행 순서입니다. 두 표가 같은 시험을 다룰 때는 합류 뒤의 최종 코드로 판단했습니다.

1. 사진 이견 정리. 한 사람의 합격만으로 반대 의견이 없어지지 않으므로 `settlement_open`이 더 엄격합니다. 첫 표의 ‘철회 후 합격’은 두 번째 표와 C2에 따라 재검으로 바뀌었습니다.
2. 라인 이견 정리. 사진과 같은 이유로 더 엄격합니다. 정리 이력과 현재 답변을 분리했습니다.
3. 사용 중지된 사람의 불합격. 답할 수 없는 상태가 철회로 바뀌지 않으므로 정리 대기가 맞습니다.
4. 다른 사람의 불합격 철회. 동일인의 두 합격이 두 사람 몫이 될 수 없으므로 추가 확인이 더 엄격합니다.
5. 색인과 검사 불일치. 다시 읽는 횟수는 판정 강도와 별개입니다. 다음 요청 전에 대조하는 쪽이 C5에 맞습니다.
6. 백업 중 불합격. 유효한 불합격만 다음 검사에 적용하는 쪽이 더 엄격합니다. C1입니다. 반대 순서의 복원은 J4입니다.
7. 모델 합격 위의 이견. 구분 가능한 다른 사람의 합격 전까지 재검이 더 엄격합니다. 이견 정리와 C3에 맞습니다.
8. 라인 불합격 후 이견. 정리 대기는 더 엄격합니다. 초기 `test_crosscheck_paths.py:1193–1195`의 철회 직후 합격 기대는 C2와 달랐습니다. 최종 기준에서는 새 진술을 받도록 고쳤습니다.
9. 충돌한 사진의 최초 검사. 당사자의 합격도 다른 곳의 같은 사진 불합격에 멈추므로 더 엄격합니다. C1의 전파 금지와 별도로 동일 사진 대조가 필요합니다.
10. 전환 직전 합격 수. 확인 전 0이 더 엄격하며 C1에 맞습니다. 전환 뒤 합계와 한 번만 센 값도 확인해야 합니다.
11. 일일 요약. 확인되지 않은 합격 하나를 대기로 옮긴 값이 더 엄격합니다. C3입니다.
12. `test_blind_repeat`. 예상 실패 표시를 제거하고 비교를 유지했습니다. 시험은 더 엄격해졌습니다. C4가 가림을 보장한다는 근거로 쓸 수는 없습니다.
13. `test_disagreement_and_settlement`. 일반 판정으로 이견이 끝나지 않는 조건은 더 엄격합니다. 관리자의 정리로 바꾸며 원래의 둘째 동의 집계 검사가 빠졌습니다. C3의 같은 판정 두 건을 따로 검증하지 않습니다.
14. 품질 알림 재시도. 종류별 본문 검사는 더 구체적이지만 판정 강도는 같습니다. 발송 시점의 현재 판정은 이 시험으로 검증되지 않습니다.
15. 판정 열거. 한 관리자의 합격만으로 남의 불합격이 끝나지 않도록 한 기준은 더 엄격합니다. 이견이 없는 것으로 정리되는 J5까지 검증하지는 않습니다.

두 번째 표의 행 순서입니다.

1. 사람의 합격 뒤 영역 확인 철회. 재검과 `decision_undone`이 더 엄격합니다. C2와 영역 규칙에 맞습니다.
2. 사진 여덟 경우와 라인 철회. 중간 조건에 관계없이 이전 합격을 복원하지 않는 C2가 더 엄격합니다.
3. `NOT_ASKED`. 이전에 이어받은 합격은 첫 조건에서 모두 멈추므로 C1에 맞습니다. 뒤 조건의 개별 판정은 다른 종류의 합격에서 계속 확인합니다.
4. 다른 검사의 불합격과 영역 철회. 두 값 모두 재검이고 철회 이유가 앞섭니다. 강도는 같고 C2의 직접 사유가 맞습니다.
5. 네 번째 검사. 남는 판정이 불합격뿐이므로 재검보다 엄격한 C1의 불합격 적용이 맞습니다.
6. 반복 검사 오판 정정. 첫 판정으로 바뀐 차수는 C1에 맞습니다. 강도 비교 대상이 바뀌어 구판의 반복 이력 정정을 이 시험만으로는 검증하지 않습니다.
7. 사진과 라인 이견. 철회 후 합격을 다시 진술하도록 한 쪽이 더 엄격하며 C2에 맞습니다.
8. 승인 카드 두 건. 철회 후 재검을 보여 주는 쪽이 더 엄격하며 실제 변경과 C2에 맞습니다.

### 기존 교차 검토에서 남은 공백

- 비교한 교차 검토 시험 파일에서 통째로 사라진 시험은 찾지 못했습니다. `test_reversed_pass_is_not_carried_into_later_inspections`, `test_latest_human_reject_is_not_replaced_by_an_earlier_pass`, `test_copy_of_newly_drawn_pass` 등은 새 검사에 이어받은 합격이 없어서 예전 전환 과정을 거치지 않습니다. `earlier_runs`와 `test_interrupted_decision_rolls_back_and_upgrade_resumes`가 구판 전환을 따로 확인합니다. 두 사람 확인을 끈 뒤 다시 켜는 기대값과 도우미 철회 후 재검은 각각 C3·C2에 맞습니다.
- R6-10 `test_missing_ledger_entry`는 이후 검사가 합격을 이어받지 않는지만 확인합니다. 빠진 기록 자체는 J9에서 확인했습니다. R6-11 `test_partial_backup_without_source_or_index`와 5차 `test_partial_restore_without_source_receipt`는 이제 `three_runs`에서 처음부터 복사된 합격이 없습니다. 구판 상태에서 원본 파일이 없는 조합 전부를 대신하는 시험은 찾지 못했습니다. J10은 이어받은 쪽 파일과 색인이 없는 조합입니다.
- R6-20 `test_undo_to_folder_settlement`는 초기 기준에서 타인의 불합격에 같은 사람이 합격과 정리를 한 뒤 합격 1을 전제했습니다. 마지막 조건도 두 곳 모두 합격인 경우를 허용했으나 추가 변경으로 두 기대값이 수정됐습니다. `test_the_undo_of_a_settlement_brings_back_the_reject_never_a_pass`는 첫 합격과 정리 요청자가 같고 정리 직후 실제 합격을 확인하지 않습니다. 이번 `test_undo_completed_photo_settlement`와 `test_undo_completed_line_settlement`에서는 확인을 끄고 정리 직후 합격을 확인한 뒤 철회했습니다.
- `test_the_assistant_reads_out_the_verdict_that_stands`는 입력을 이미 현재 판정으로 맞춥니다. 전체 조회 경로는 `test_every_exit_says_the_same`이 보완합니다. `test_a_repeated_reject_is_the_word_of_its_author_until_they_take_it_back[here]`의 마지막 합격 수 1과 사진 재검의 차이는 알려진 집계 범위입니다.

## 남은 엄격한 예상 실패 표시

- `open, locks series:`는 `summary_count`, `day_count`, `search_filter`, `pass_filter`, `to_confirm`의 다섯 열입니다. 저장값을 그대로 읽는 설명이 맞습니다. 여러 상태에 반복 적용되므로 시험 수가 다섯이라는 뜻은 아닙니다. 같은 사진의 다른 불합격 때문에 보류된 사람의 합격도 포함될 수 있어 자동 합격만 닫는 것으로 이 차이가 없어지지는 않습니다.
- `fx-linehard-1 at its turn` 두 행은 뒤에 생긴 조건을 라인 새 응답과 재전송에 반영하지 못합니다. `rc-line-1` 두 행은 첫 응답이 불합격인 라인 기록을 현장 근거 집계에서 어떻게 세는지 다룹니다. 라인과 자동 합격을 닫은 배포에서는 이들 경로로 합격을 내지 않습니다. 저장된 과거 라인 기록에 관한 수 차이는 남을 수 있습니다.
- `Part B (C4):`는 R6-22·27·29·30입니다. 각각 같은 이름의 다른 사진 사유, 관리 담당 화면, 라인 이력, 반복 검사의 첫 의견 표시입니다. 모두 가림 범위이고 이번 판정 차이에 포함하지 않았습니다.
- `SB-fx-verdictout-1-2`는 출력이 지연될 때 다른 작업이 기다리는 문제입니다. 소스만 검토했으며 현재 합격이 잘못 바뀌는 비교는 없습니다. 이 파일은 호스팅 실행에 넣지 않았습니다.

### 추가 검토한 변경

- `839bfa712`의 `decision_response`는 표시용으로 이력 항목을 바꾸기 전에 `ended`를 판단합니다. 당시 판정의 근거가 보존되며 현재 판정은 바꾸지 않습니다. `index_gaps`는 JSON을 읽지 못할 때 대조에서 행을 제외합니다. 검사 두 건에서 같은 사진에 각각 불합격과 합격을 내면 두 번째는 재검입니다. 불합격 행에 끝 쉼표가 있더라도 사진 색인이 남으면 재검입니다. 색인도 빠지면 J14가 됩니다. SQLite가 내용을 읽을 수 있지만 `json_valid`는 0인 행입니다. 구판 형식으로 JSON 색인이 없고 마지막 괄호가 빠진 행에서는 합격을 관찰하지 못했습니다.
- `7a3900c1a`의 R6-14는 비교를 유지한 채 예상 실패 표시만 제거해 더 엄격합니다. R6-20의 정리 전제와 마지막 비교는 이제 두 출구 모두 합격이 아님을 요구하므로 더 엄격합니다. 정리가 실제 합격이 된 뒤의 철회는 이번 신규 시험에서 따로 확인합니다. R6-25는 이름을 확정하는 잠금 안에서 요청을 끼워 넣던 위치를 파일 쓰기 직후로 옮겼습니다. 공개 직전의 판정과 그때의 파일을 계속 대조하므로 C5에 맞습니다. 열거 시험의 철회 직후 재검과 새 진술 후 합격은 C2에 맞습니다. 일일 합계에서 원본 합격 한 건을 뺀 것은 대상 검사 하나를 비교하기 위한 보정입니다.
- `eb22b4286`이 합친 `141e49779`는 감시 복사 직전 기존 저장을 끝내고 해당 복사 예약만 취소합니다. J8의 판정별 폴더 공개와는 다른 코드입니다. 빈 목록의 첫 차수를 유지하고 이후 저장 때부터 비교·증가하는 변경은 기존 목록의 오래된 저장 거절을 유지합니다. 이전 목록 이관·모델 지정 자료의 차수 보정은 시험 준비 변경입니다. 미리 보기와 설정 변경 시험에서 100만 쓴 것은 C3에 맞습니다.
- 감시, 복사, 복원 시험에서 다음 검사에 합격이 없고 불합격만 이어지는 기대값은 C1에 맞습니다. 구판 합격 사본 이동 시험은 있지만 아래와 같이 자료 준비에서 멈췄습니다. 라인 철회 후 재검을 거쳐 두 사람의 새 답변을 받는 수정은 C2에 맞습니다. 반면 `test_crosscheck_paths.py:1264–1269`는 0과 100으로 첫 판정을 각각 만든 뒤 설정을 바꿔도 라인 재전송이 이전 결과를 유지하도록 요구합니다. 현재 설정을 따르는 같은 파일의 한 사람 합격 목록과도 다른 기준이며 J6·J6b입니다. 웹 시험이 일반 이견의 두 의견을 사진 행에서 확인하는 변경은 그 요청의 저장 위치와 맞습니다. 웹 시험은 실행하지 않았습니다.

### 결과 집계 파일의 표시 15개

`test_crosscheck_resultcounts_2026_12_22.py`의 표시 15개는 C3 두 매개변수를 합쳐 실행 항목 16개입니다. 아래 C 번호는 이 파일의 번호입니다. 이 브랜치에는 `pass_progress`와 `review_counts`가 없어 `needs_progress`인 11개 함수(12개 항목)는 실행을 건너뜁니다. 이들의 차이는 비교 코드가 묻는 내용이며 이 브랜치의 실측 결과에 넣지 않았습니다.

1. C3은 자동 합격 철회 뒤 최초 재검 수와 표지의 무확인 합격 수 두 건입니다. 자동 합격을 닫으면 신규 경로가 없고 과거 기록의 수에는 관련됩니다.
2. C4는 처리 전 사진을 합격과 대기로 중복 집계하는지 묻습니다. 사람이 판정하는 배포에도 적용 가능한 집계 차이입니다.
3. C5의 학습 사진 포함 부품은 현장 근거와 예상 속도의 분모 차이입니다.
4. C6의 평가 갱신은 같은 응답의 요약과 진행 조건에 서로 다른 놓침 수가 나오는지 묻습니다.
5. C7은 첫날 기록이 있는데도 경과 일수가 0인 경우입니다. 표시 차이입니다.
6. C8은 현장 놓침 수로 첫 의견이 드러나는지 묻습니다. 합격 경로가 아니며 이번 가림 범위 밖입니다.
7. C10은 삭제 전 재검 한 건과 삭제 목록의 불합격 한 건이 다른지 묻습니다. 일반 검사자의 보관 화면 자료는 재검 1, 삭제 목록은 불합격 1로 실제 달랐습니다. 목록 수는 다르지만 시험의 기준은 가림이며 잘못된 합격은 아닙니다.
8. C11의 재지정 후 근거 부족은 미측정을 놓침 0으로 표시하는 차이입니다.
9. C6의 설정 변경 중 조회는 사람의 합격 뒤 확인을 켜고 불합격으로 바꿀 때 차수·수·확인 상태가 어느 시점과도 맞지 않는지 묻습니다. 현재 기준에서 비교가 통과하여 예상 실패 표시가 틀립니다. 이 순서에서는 수 차이를 재현하지 못했습니다.
10. C11의 저장 평가 없음은 조건의 미측정과 요약의 0이 다른지 묻습니다.
11. C5의 재지정 전 접수는 근거와 예상 속도가 다른 날짜를 기준으로 세는지 묻습니다.
12. C12는 합격선을 되돌렸을 때 지난 기준의 현장 불합격 수가 표시되는지 묻습니다.
13. C13은 보고서의 ‘확인 대기’ 열 이름 검사입니다. ‘현재 재검’의 숫자가 잘못됐음을 보이지는 않습니다.
14. C9는 같은 차수의 서로 다른 사진 응답을 검사 전체 수와 맞출 공통 번호가 있는지 묻습니다. 조회 수 1과 0은 순서에 맞습니다. 이 시험만으로 화면의 수가 틀렸다고 단정할 수 없습니다.
15. C14는 정답 미상의 재검을 양품 수에 넣는지 묻습니다. 평가 수 문제이며 부품 판정은 재검입니다.

어느 표시도 그 자체로 사람이 낸 불합격을 합격으로 바꾸지 않습니다. 집계 모듈 합류 시 C4·5·6·7·11·12·14의 수와 미측정 표시는 두 기능을 닫아도 다시 확인해야 합니다.

## 실행과 범위

합성 사진과 시험용 추론 결과를 사용했습니다. 사진·라인 변경과 조회는 실제 요청을 보냈고 알림은 시험 안에서 본문을 받았습니다. 복사 파일과 보고서 HTML은 생성된 결과를 읽었습니다. 동시 요청은 특정 지점에서 기다리도록 해 순서를 고정하거나 같은 시각에 시작했습니다. 가능한 모든 순서를 열거하지는 않았습니다.

### mvl 한 프로세스

각 실행의 수는 따로 적었습니다. 적지 않은 결과 종류는 0입니다. 준비 중 실행은 같은 시험을 반복하므로 합산하지 않았습니다.

- 최초 두 건은 예상 실패 2건입니다. 준비 중 19건에 예상 실패 처리를 끄고 실행한 결과는 통과 6, 건너뜀 1, 실패 12입니다. 실제 비교 값은 J1–J9와 J11–J13에 해당합니다.
- `a1e37f13c`에서 `-p no:mv_free_apps`로 통과 9, 건너뜀 1, 예상 실패 13, 실패 1입니다. 라인 변경 응답에 없는 `lineSecondCheck`를 읽은 시험 준비 오류였습니다. 변경 응답의 사유와 조회한 원장의 `secondCheck`를 나눠 확인하도록 수정했습니다.
- 수정 뒤 통과 10, 건너뜀 1, 예상 실패 14였습니다. 같은 플러그인을 끄고 라인 철회·J10·J6b만 다시 실행해 통과 1, 예상 실패 2, 선택 제외 22였습니다. 두 정리 철회와 두 답변 사이 설정 변경은 통과 3, 선택 제외 25입니다.
- 추가 변경 전 신규 파일은 **통과 13, 건너뜀 1, 예상 실패 14, 실패 0**입니다. 별도 프로세스를 띄우는 중단·재시작 시험은 호스팅에서만 실행했습니다. J10·J6b의 비교 값을 보려고 예상 실패 처리를 끈 실행에서는 실패 2, 선택 제외 26입니다.
- 초기 기준에서 경로 3건, 결과 집계 3건, R6-20 한 건을 `-p no:mv_free_apps`로 실행해 통과 5, 실패 2입니다. 라인 철회 후 실제 재검을 합격으로 기대한 경우와 R6-20의 정리 직후 실제 합격 수 0을 1로 기대한 경우입니다. 제품 쪽이 더 엄격합니다. 기존 시험은 수정하지 않았습니다.

- `eb22b4286`에서 원장 형식 세 건의 첫 확인은 통과 1, 실패 2, 선택 제외 28이었습니다. 괄호가 빠진 행은 구판 자료를 만들기 전에 남아 있던 현장 근거 색인이 저장을 거절한 준비 오류였습니다. 구판처럼 JSON 기반 색인이 없는 상태에서 시험하도록 고쳤습니다. 나머지 한 건은 J14의 실제 차이입니다. 플러그인을 끈 재실행은 통과 2, 예상 실패 1, 선택 제외 28입니다.
- 최종 신규 파일 `a6cbb2bb2`와 같은 내용으로 **통과 15, 건너뜀 1, 예상 실패 15, 실패 0**입니다. 결과 집계 파일 전체는 **통과 22, 건너뜀 12, 예상 실패 3, 실패 1**입니다. C6 설정 변경 중 조회가 통과해 남아 있는 엄격한 예상 실패 표시와 달랐습니다.
- 추가 변경 뒤 결과 집계의 실행 가능한 표시 4건, R6-14·20·25, 라인 철회 한 건에 예상 실패 처리와 플러그인을 끄고 통과 5, 실패 3이었습니다. 실패는 결과 집계의 C10·13·9입니다. 기존 라인 철회와 R6-20은 이제 통과합니다.

### mvg 호스팅

- 초기 기준의 `a1e37f13c` 실행 51175400946은 40분 뒤에도 진행 중이었습니다. 최신 기준으로 아래 대상 전체를 다시 실행하면서 앞 실행은 취소로 끝났습니다. 제공된 시험 수가 없어 0건 통과나 제품 실패로 세지 않았습니다.
- 두 번째 실행에는 아래 목록의 처음 13줄을 그대로 포함하고, 결과 집계 파일부터 아래의 경로 시험과 열거 시험까지 추가했습니다.

```text
backend/tests/test_crosscheck_join_2026_12_23.py
backend/tests/test_one_verdict_at_every_exit.py
backend/tests/test_crosscheck_verdict_round6_2026_12_22.py
backend/tests/test_round6_cut_2026_12_23.py
backend/tests/test_waiting_pass_outputs_2026_12_22.py
backend/tests/test_crosscheck_existing_verdictout_2026_12_22.py
backend/tests/test_carried_decisions.py
backend/tests/test_verdict_settlement_2026_12_20.py
backend/tests/test_crosscheck_followup_2026_12_19.py
backend/tests/test_review_verdict_fourth_fixes_2026_12_20.py
backend/tests/test_review_verdict_fixes_2026_12_18.py::test_a_reject_made_while_a_backup_runs_still_holds_after_the_restore
backend/tests/test_crosscheck_verdict_round5_2026_12_22.py::test_draw_before_copy_publication
backend/tests/test_crosscheck_verdict_round5_2026_12_22.py::test_disabled_reviewer_reject_manager_settlement_and_undo
backend/tests/test_crosscheck_resultcounts_2026_12_22.py
backend/tests/test_crosscheck_paths.py::test_a_line_reject_takes_effect_at_once_and_a_disagreement_waits_for_a_person
backend/tests/test_crosscheck_paths.py::test_an_undo_never_turns_a_waiting_line_pass_into_a_pass
backend/tests/test_crosscheck_paths.py::test_disagreement_with_a_reject_does_not_restore_the_models_automatic_pass
backend/tests/test_crosscheck_paths.py::test_the_list_of_one_persons_line_passes_follows_the_present_setting
backend/tests/test_crosscheck_paths.py::test_restore_brings_back_decisions_with_their_repeats_and_the_index_keeps_working
backend/tests/test_crosscheck_paths.py::test_upgrade_that_returns_a_stale_repeat_takes_its_copy_out_of_the_pass_folder_once
backend/tests/test_crosscheck_paths.py::test_live_copy_leaves_the_pass_folder_in_the_same_operation_as_the_pass
backend/tests/test_verdict_enumeration.py::test_a_repeated_reject_is_the_word_of_the_person_who_gave_it
```

`mvg` 실행 **51183554106**은 `a6cbb2bb2`에서 **통과 317, 실패 3, 오류 0, 예상 실패 46, 건너뜀 12**였습니다. 신규 파일은 통과 16, 예상 실패 15, 실패 0, 건너뜀 0입니다. 별도 프로세스가 첫 검사 재대조 직후 종료 코드 31로 멈추고, 같은 자료를 두 프로세스가 함께 다시 열었습니다. 둘 다 정상 종료했으며 전환 수는 두 건으로 유지됐습니다.

실패한 세 항목은 기존 시험입니다.

1. `backend/tests/test_crosscheck_verdict_round6_2026_12_22.py::test_settlement_and_dispute_same_revision` 680행. 불합격을 내린 다른 사람이 남아 있는데 같은 관리자의 합격과 정리 두 요청 중 정리가 200이면 합격을 기대합니다. 실제 합격 수는 0입니다. 200은 정리 요청을 저장했다는 뜻이고 이견이 끝났다는 뜻은 아닙니다. 이 순서에서는 어느 요청이 먼저여도 합격 0을 기대해야 합니다. J5는 **불합격 작성자 본인**이 정리한 다른 순서입니다.
2. `backend/tests/test_crosscheck_resultcounts_2026_12_22.py::test_raise_during_read` 327행. 비교는 통과했고 엄격한 예상 실패 표시 때문에 실패로 집계됐습니다. 표시만 제거하면 됩니다.
3. `backend/tests/test_crosscheck_paths.py::test_upgrade_that_returns_a_stale_repeat_takes_its_copy_out_of_the_pass_folder_once` 428행. 업그레이드 전에 합격 폴더에 구판 사본을 준비하지 못해 대기가 끝났습니다. 시험은 `carried.carries_pass`만 바꾸고 `inspection.watch_copy_label` → `copy_verdict.copy_verdict` → `pass_stops._repeated`의 별도 재검 처리를 남겼습니다. 구판 저장 파일과 사본을 함께 준비해야 전환 뒤 이동 여부를 시험할 수 있습니다. 이 시험이 검증하려던 구판 감시 사본 이동은 미확인입니다.

세 항목을 `mvl -p no:mv_free_apps`로 다시 확인한 결과는 통과 1, 실패 2, 예상 실패 0, 건너뜀 0입니다. 동시 요청 시험만 통과했습니다. 이 시험은 두 요청 중 먼저 저장되는 쪽에 따라 기대하는 수가 달라집니다. 호스팅과 다른 결과를 플러그인 영향으로 판단할 근거는 없습니다.

### 로컬에서 실패로 출력된 시험 이름

위의 준비 중 실행, 예상 실패 처리를 끈 확인, 초기 기준의 기존 시험과 엄격한 예상 밖 통과를 포함합니다. 같은 이름은 한 번만 적었습니다.

```text
backend/tests/test_crosscheck_join_2026_12_23.py::test_line_waiting_pass_after_undo
backend/tests/test_crosscheck_paths.py::test_upgrade_that_returns_a_stale_repeat_takes_its_copy_out_of_the_pass_folder_once
backend/tests/test_crosscheck_join_2026_12_23.py::test_switch_before_first_decision
backend/tests/test_crosscheck_join_2026_12_23.py::test_absent_second_verdict
backend/tests/test_crosscheck_join_2026_12_23.py::test_raise_before_claim
backend/tests/test_crosscheck_join_2026_12_23.py::test_older_receipt_against_new_reject
backend/tests/test_crosscheck_join_2026_12_23.py::test_one_good_in_settlement
backend/tests/test_crosscheck_join_2026_12_23.py::test_line_single_good_after_raise
backend/tests/test_crosscheck_join_2026_12_23.py::test_raise_preview_after_a_move
backend/tests/test_crosscheck_join_2026_12_23.py::test_restart_between_rename_and_receipt
backend/tests/test_crosscheck_join_2026_12_23.py::test_gap_in_ledger_itself
backend/tests/test_crosscheck_join_2026_12_23.py::test_lost_pixels_on_the_reject
backend/tests/test_crosscheck_join_2026_12_23.py::test_reject_before_report_issue
backend/tests/test_crosscheck_join_2026_12_23.py::test_undo_before_transport
backend/tests/test_crosscheck_paths.py::test_a_line_reject_takes_effect_at_once_and_a_disagreement_waits_for_a_person
backend/tests/test_crosscheck_verdict_round6_2026_12_22.py::test_undo_to_folder_settlement
backend/tests/test_crosscheck_join_2026_12_23.py::test_lost_receipt_during_conversion
backend/tests/test_crosscheck_join_2026_12_23.py::test_line_wait_after_switch_off
backend/tests/test_crosscheck_join_2026_12_23.py::test_truncated_ledger_on_start
backend/tests/test_crosscheck_join_2026_12_23.py::test_unreadable_without_reject_index
backend/tests/test_crosscheck_resultcounts_2026_12_22.py::test_blind_archived_summary
backend/tests/test_crosscheck_resultcounts_2026_12_22.py::test_report_waiting_label
backend/tests/test_crosscheck_resultcounts_2026_12_22.py::test_decision_acknowledgements_can_be_ordered_against_summary
backend/tests/test_crosscheck_resultcounts_2026_12_22.py::test_raise_during_read
```

## 미실행과 정리

전체 백엔드, 개발 서버 실행, 학습, GPU, 외부 알림 전송, 웹 단위 시험과 브라우저는 실행하지 않았습니다. 화면과 표시는 API 응답과 생성 파일 기준으로 확인했습니다. 분류 프로젝트의 서명 보고서, 모든 철회 조합과 출구의 전체 교차표, 실제 배포 잠금을 건 통합본은 확인하지 않았습니다. 라인과 자동 합격의 영향은 두 기능이 닫힌다는 전제로 구분했습니다. 제품과 기존 시험은 수정하지 않았습니다.

시작한 로컬 시험과 호스팅 대기 명령의 종료를 확인했습니다. 시험용 자식 프로세스도 모두 끝났습니다. 개발 서버에 만든 작업 폴더나 실행 중인 프로세스가 없어 서버 정리 명령은 쓰지 않았습니다.

## 저장 자료 다섯 건 (J4, J9, J10, J11, J14)

적용한 원칙은 하나입니다. **합격은 지금 확인할 수 있는 자료로만 나갑니다. 없거나 읽을 수 없거나 원장보다 오래되었거나 사진과 연결할 수 없는 기록은 그 사진에 불합격이 남아 있는 것으로 보고, 합격을 재검으로 둡니다. 불합격은 오래된 자료로 바꾸지 않습니다.** 위 표의 다섯 시험은 예상 실패 표시만 지웠고 판정문은 그대로입니다.

원장, 검사 파일, 색인의 차이를 판단하는 코드는 새 파일 `backend/api/v2/record_recovery.py`에 모았습니다. `carried.ensure`가 시작할 때마다 부르며, 색인 판을 올려(합류 뒤 8) 첫 시작에서 모든 검사를 한 번 다시 읽습니다.

| 번호 | 커밋 | 시험 | 달라진 점 |
|---|---|---|---|
| J4 | `17fa023ab` | `test_older_receipt_against_new_reject` | 검사 파일에 없는 원장의 이력을 검사 파일에 이어 붙인 뒤 판정을 다시 계산합니다. 뒤의 불합격은 이력 전체와 함께 불합격으로 남습니다. 원장에만 있던 합격은 이어 붙여도 합격으로 두지 않고 재검(`record_behind`)입니다. 이력이 서로 갈라지면 어느 쪽의 불합격이든 남습니다. |
| J9 | `17fa023ab` | `test_gap_in_ledger_itself` | 색인이나 추이에는 있는데 원장에 없는 사진의 검사를 다시 읽어 원장에 복구합니다. 추이의 날짜와 수는 바뀌지 않습니다. |
| J10 | `f1fd1de44` | `test_lost_receipt_during_conversion` | 이어받은 합격을 원장의 출처 표시로도 찾습니다. 검사 파일을 읽기 전에 원장과 집계를 먼저 재검으로 바꾸고 한 번만 셉니다. |
| J11 | `17fa023ab` | `test_lost_pixels_on_the_reject` | 불합격 사진의 화소 식별값을 원본에서, 원본이 없으면 원장에서 복구합니다. 둘 다 없으면 연결할 수 없는 불합격으로 남기고 프로젝트의 합격을 모두 보류합니다(`unlinked_reject`). |
| J14 | `17fa023ab` | `test_unreadable_without_reject_index` | 읽을 수 없는 행은 원문을 따로 보관하고 그 자리에 재검을 둔 뒤, 기본 키의 검사 번호로 원본을 다시 읽어 씁니다. `839bfa712`의 건너뛰기를 대신합니다. 한 행이 손상되어도 프로젝트는 열립니다. |

**J4를 읽은 방법.** 판정문은 ‘두 기록을 맞출 때까지 재검’입니다. 원장의 이력을 검사 파일에 이어 붙이는 것이 곧 맞추는 일이므로, 그 자리에서 맞춰지는 불합격은 재검이 아니라 불합격으로 남깁니다. 맞춘 결과가 합격이거나 마지막 판정을 확인할 수 없을 때만 재검입니다.

### 사람에게 보이는 것과 할 수 있는 일

| 상태 | 화면의 판정과 사유 코드 | 문장의 요지 | 해결 |
|---|---|---|---|
| 검사 파일이 원장보다 오래되었고 마지막 판정이 합격이거나 확인되지 않음 | 재검 `record_behind` | 두 기록이 서로 달라 합격으로 두지 않음 | 판정 이력을 보고 그 사진을 다시 판정합니다. |
| 서버가 도는 동안 오래된 파일로 바뀜 | 재검 `record_behind`. 판정을 저장하면 503 `records_differ` | 다시 대조하므로 잠시 뒤 최신 판정을 확인 | 자동으로 다시 대조합니다. 끝나면 판정합니다. |
| 검사 파일이 없거나 읽을 수 없음 | 재검 `inspection_unavailable` | 검사 파일이 없거나 읽을 수 없음 | 부품을 새로 검사하거나 백업을 복원합니다. 복원하고 다시 시작하면 합격이 돌아옵니다. |
| 원장 행이 손상되었고 원본도 없음 | 재검 `record_damaged` | 당시 판정을 확인할 수 없음 | 부품을 새로 검사하거나 백업을 복원합니다. 라인 기록은 부품을 확인하고 다시 판정할 수 있습니다. 라인 기록의 다른 자료가 하나도 없으면 손상된 행을 그대로 두고 불확실한 기록으로 세며, 운영 현황이 백업 복원을 안내합니다. |
| 불합격을 사진과 연결할 수 없음 | 다른 합격이 모두 재검 `unlinked_reject` | 운영 현황에서 해당 기록과 해결 방법을 확인 | 운영 현황이 기록마다 검사 번호, 사진 번호, 이름과 할 일을 보여 줍니다. 그 사진을 다시 판정하거나, 원본을 복원하거나, 검사를 보관 후 삭제하면 풀립니다. |

새 중지 사유는 `pass_stops.CONDITIONS`의 세 항목(`inspection_there`, `ledger_agrees`, `unlinked_reject`)입니다. 출구에는 조건을 따로 두지 않았습니다. 운영 현황 응답에 `unlinkedRejects`를 더했습니다.

### 더한 시험

`backend/tests/test_record_recovery_2026_12_23.py`의 47건입니다. 다섯 건마다 합격 쪽의 같은 손상, 두 대조 사이에 생긴 손상, 한 사진의 기록 두 곳 손상, 중단 뒤 재개를 넣었습니다.

- **J4** 오래된 파일의 합격 쪽, 서로 갈라진 이력, 서버가 도는 동안의 교체, 원장 행까지 손상(색인이 있을 때와 없을 때), 불합격의 흔적이 모두 사라진 경우, 중단.
- **J9** 합격 행이 빠진 경우, 행과 색인 또는 행과 추이가 함께 빠진 경우, 원장 전체가 과거로 돌아간 경우, 중단.
- **J10** 이어받은 불합격은 그대로인지, 두 시작 사이에 파일이 사라졌다 돌아온 경우, 파일과 원장 행이 함께 손상된 경우, 중단 뒤 파일이 돌아온 경우.
- **J11** 합격 쪽의 식별값이 빠진 경우, 원본이 없고 원장만 아는 경우, 아무 데서도 찾을 수 없는 경우와 그 해결 세 가지(다시 판정, 원본 복원, 검사 삭제), 서버가 도는 동안 빠진 경우, 중단.
- **J14** 합격 행의 손상, 같은 사진의 두 행 손상, 서버가 도는 동안의 손상, 검사 파일도 없는 경우, 중단, 라인 기록의 손상 다섯 가지.

`test_one_verdict_at_every_exit.py`의 표에는 세 상태를 더해 모든 출구를 대조했습니다.

`test_notice_follow_2026_12_23.py`의 조건 표에도 네 행을 더해, 이미 합격을 알린 기록에 새 사유가 생기면 정정 알림이 한 번 나가는지 확인했습니다.

만드는 중에 찾은 결함은 세 가지이며 모두 고쳤습니다(`b83237737`, `a9189efc6`).

- 영역 확인으로 불량이 된 사진에서 이전 버전의 파일처럼 답의 순서가 빠지면, 색인이 더 새롭다고 보고 작성자 없는 불합격을 더했습니다. 검사 파일이 이미 같은 불량을 말하면 더하지 않도록 고치고 시험을 더했습니다(`test_j4_a_region_confirmed_as_a_defect_adds_no_reject_of_nobody`).
- 읽을 수 없는 행이 하나 있으면 결정 기록 목록 전체가 열리지 않았습니다. 이제 그 행만 목록에서 빠지고 운영 현황이 알립니다.
- 검사 파일을 잠시 읽을 수 없는 첫 시작에서, 사람의 판정과 관계없이 재검인 사진에도 철회된 판정의 무게를 더했습니다. 반대로 불량으로 확인한 영역과 끝나지 않은 정리는 색인이 함께 빠지면 무게를 잃을 수 있었습니다. 이제 원장에 적힌 재검 사유를 기준으로 삼아 검사 파일을 읽을 때와 같은 무게를 줍니다(`test_real_stack_every_sequence_after_an_earlier_versions_history`, `test_the_ledger_alone_gives_a_photo_the_weight_its_inspection_gave_it`).

### 바뀐 기대값

판정에 대한 기대값은 바꾸지 않았습니다. 준비 자료 한 곳만 고쳤습니다. `test_waiting_pass_outputs_2026_12_22.py`의 `test_webhook_retry_after_reject`는 검사 파일 없이 만든 합격 기록이 발송되기를 기대했습니다. 검사 파일이 없는 합격은 이제 나가지 않으므로, 읽을 수 있는 검사 파일을 준비 단계에 넣었습니다. 판정문은 그대로입니다.

`test_one_verdict_at_every_exit.py`의 `WAYS_OUT` 표에는 합류 브랜치가 더한 함수의 행이 없어 `test_every_way_out_has_a_row`가 `93d4e3f95`에서 이미 실패했습니다. `decision_records._still_newest`, `notice_follow._differing`, `notice_follow.expected`의 행을 더하고, `report_tables.make_inspection`의 행을 실제로 확인하는 함수인 `report_tables._standing`으로 바꾸었습니다. 판정문은 그대로입니다.

### 합류 브랜치와 만난 곳

`93d4e3f95`를 이 브랜치에 합쳤습니다. 충돌은 두 파일입니다. `carried.py`에서는 양쪽이 색인 판을 각각 다른 이유로 7로 올렸으므로 8로 정했습니다. 7로 두면 한쪽에서 이미 대조한 프로젝트가 다른 쪽의 대조를 건너뜁니다. `operations_status.py`에서는 양쪽이 더한 항목을 모두 남겼습니다. 새 조건 때문에 첫 시작에서 바뀐 기록은 합류 브랜치의 기존 항목 `carried-passes-end-2026-12`의 한 건 알림에 함께 들어갑니다. 같은 배포에 들어가는 변경이므로 항목을 새로 만들지 않았습니다.

### 실행한 확인

모두 개발 서버에서 `a9189efc6`으로 실행했습니다. 그 뒤의 커밋은 이 문서뿐입니다. 전체 백엔드 시험은 실행하지 않았습니다. 바꾼 모듈을 다루는 시험 파일 88개만 실행했습니다.

- **백엔드:** 통과 2,345, 건너뜀 14, 예상 실패 38, 실패 12, 준비 단계 오류 1.
- **다섯 건:** `test_crosscheck_join_2026_12_23.py` 통과 25, 예상 실패 6(J1, J2, J5, J6, J6b, J7). `test_record_recovery_2026_12_23.py` 통과 47.
- **웹:** 형식 검사, 타입 검사, 단위 시험 2,032건 통과. `review-state.spec.ts`는 직전 커밋에서 통과했고, 그 뒤 화면 코드는 줄바꿈만 바뀌었습니다. 운영 현황 화면은 1366x768과 1920x1080에서 확인했습니다.

실패 12건은 모두 `93d4e3f95`만으로도 같은 이유로 실패합니다. 이 브랜치에서는 고치지 않았습니다.

- `test_crosscheck_verdict_round6_2026_12_22.py`: `test_unrelated_frame_with_same_name`, `test_blind_review_count`, `test_queue_order_claims_and_history_under_both_first_votes`, `test_line_undo_names_the_blind_decision[NG]`, `test_other_undo_names_the_blind_decision[NG]`, `test_repeat_of_newly_drawn_reject`
- `test_verdict_enumeration.py`: `test_real_stack_every_sequence_on_a_photo_that_repeats_a_persons_pass`, `test_real_stack_every_sequence_on_an_inspected_photo_the_model_passed`
- `test_one_verdict_at_every_exit.py`: `test_a_notice_waits_while_its_pass_cannot_be_compared_with_the_project[no settings]`, `[both]`
- `test_round6_cut_2026_12_23.py`: `test_history_and_photo_name_the_same_word_after_an_undo[NG-OK-불합격]`
- `test_decision_store_creation.py`: `test_an_older_store_gains_the_tables_a_newer_version_adds`

`test_verdict_enumeration.py`의 두 시험은 앞부분의 이전 기대값에서 멈춥니다. 그 뒤를 확인하려고 그 기대값 한 줄만 뺀 임시 사본을 실행했고 둘 다 통과했습니다. 사본은 저장하지 않았습니다.

오류 1건은 `test_assistant_project_removal.py::test_no_project_removal_after_a_concurrent_change[waiting-photo]`입니다. 새 프로젝트를 만드는 준비 단계에서 `no such table: photos`가 한 번 났습니다. 같은 난수 순서로 한 번, `mv_free_apps`를 끄고 한 번, 새 순서로 한 번 다시 실행했으며 매번 14건이 모두 통과했습니다. 이 브랜치가 바꾼 코드를 지나지 않는 경로이지만 원인은 찾지 못했습니다.

### 확인하지 못한 것과 남은 결정

- 검사 파일도 없고 원장 행도 읽을 수 없는 불합격은 백업 복원으로만 풀립니다. 검사 삭제에는 읽을 수 있는 검사 파일이 필요하기 때문입니다. 관리자가 사유를 적고 이런 기록을 닫는 기능을 둘지는 결정이 필요합니다.
- 손상된 라인 기록을 사람이 다시 불합격으로 판정하면 사진을 알 수 없으므로 보류가 이어집니다. 양품으로 판정하거나 백업을 복원해야 풀립니다.
- 원장 행, 색인, 추이가 한 사진에서 모두 빠지고 검사 파일의 변경 표시는 그대로면 시작 때 발견하지 못합니다. 원장 전체를 과거로 되돌린 경우는 변경 표시가 달라 복구됩니다.
- 사진 번호를 매기기 전의 검사 파일에는 기존 이름 규칙만 적용됩니다.
- 연결 재시도와 손상된 행의 복구는 다음 시작 때 이루어집니다. 그 사이에는 합격이 재검으로 표시됩니다.
- `scripts`의 업그레이드 사전 점검은 이어받은 합격을 자체 방식으로 세며, 이번에 바꾸지 않았습니다.
- 실제 저장 장치의 손상은 시험하지 않았고, 행을 잘라 내거나 파일을 바꿔 같은 상태를 만들었습니다.

## 사본 폴더 (J8과 화면 점검의 지적)

### 규칙

판정별 복사 폴더는 출구입니다. 양불 검사의 사본은 실시간 검사가 복사한 것이든 판정별 복사로 만든 것이든 현재 판정의 폴더에 있습니다.

- 불합격이 확정된 사진은 `불합격`, 지금 합격인 사진은 `합격`(두 사람 확인을 켰으면 두 번째 사람이 확인한 뒤), 그 밖에는 `재검` 폴더에 있습니다.
- 판정이 바뀌는 거래 안에서 옮길 파일을 원장에 적고, 저장 직후 같은 요청에서 옮깁니다. 적는 것은 파일뿐이고 옮길 곳은 옮기는 순간의 기록에서 읽습니다. 그래서 중간에 판정이 또 바뀌거나 서버가 멈춰도 마지막 판정의 폴더로 갑니다.
- `합격` 폴더로 넣는 이름 바꾸기는 프로젝트 잠금과 두 저장소의 쓰기 잠금 안에서 판정을 다시 읽고 합니다(C5, 최대 3초). 꺼내는 이동은 잠금 없이 합니다.
- 두 사람 확인을 켜고 끄는 일은 양쪽 방향으로 같은 길을 씁니다(`second_check_raise.follow`).

### 저장한 목록 하나

복사한 파일의 기록은 원장의 `copy_files` 하나입니다. 파일마다 검사, 사진, 복사 폴더, 이름, 지금 있는 판정 폴더, 공개를 확인했는지를 둡니다.

합류 갈래의 6c5c3898b에도 같은 목적의 메모가 있었습니다. 그 메모는 합격 폴더에 들어가는 파일만, 검사 파일의 `export_copies`, 원장의 `export_copy_started`, 실시간 검사의 확인 전 `copiedLabel` 세 곳에 적습니다. 새 규칙에는 모든 폴더의 파일, 지금 있는 폴더, 삭제한 검사의 파일이 필요합니다. 메모를 넓히면 쓰는 곳과 읽는 곳을 모두 고쳐야 하고, 목록으로 바꾸면 읽는 곳 네 군데(거두기, 켜기 전 건수, 시작할 때의 비교, 시작할 때의 대조)만 바뀌므로 목록으로 바꾸었습니다. `export_copy_started`는 목록에서 읽는 보기(view)로 남겼습니다. `export_copies`와 `copiedLabel`은 이전 버전 사본의 영수증으로 읽습니다. `copiedLabel`은 실시간 검사가 복사를 마친 표시라 계속 쓰고, `export_copies`에는 새로 쓰지 않습니다. 공개하지 않은 복사를 정리할 때 빈 표가 생길 수 있습니다. 메모의 시험 7개는 고치지 않고 통과합니다.

그 코드의 동작 중 바뀐 것은 하나입니다. 시작할 때의 비교(`unfinished`)를 요청 스레드가 아니라 옮기는 스레드에서 합니다. 응답하지 않는 폴더가 시작을 붙잡는 시간이 20초에서 5초로 줄어듭니다.

시작할 때 하는 일은 다음 순서입니다.

1. 공개를 확인하지 못한 줄을 실제 폴더와 비교합니다. 있으면 보통 사본이 되고, 없으면 처음부터 없던 것으로 지웁니다. 폴더가 응답하지 않으면 1분마다 다시 봅니다.
2. 목록 전체를 원장의 현재 판정과 한 번 비교해 다른 폴더에 있는 파일을 대기줄에 넣습니다. 프로젝트 설정을 읽지 못하면 옮기지 않습니다.
3. 대기줄의 파일을 옮깁니다.

사람이 판정하지 않은 모델 합격은 기록 밖의 조건(변화 감지의 보류, 기준 변경 등)으로 멈춥니다. 이런 파일은 1분마다 비교하며, 비교에 쓰는 시간은 전체의 20분의 1을 넘지 않습니다.

### 옮기지 못한 때

판정은 바로 저장되고, 운영 현황은 파일이 지금 있는 폴더와 옮길 폴더를 표시합니다. `불합격` 폴더에만 쓸 수 없거나 그 폴더를 열 수 없으면 파일은 우선 `합격`에서 `재검`으로 나옵니다. 재검으로 가는 파일도 `불합격` 폴더의 상태와 관계없이 `합격`에서 나옵니다. 폴더에 다시 쓸 수 있게 되면 1분 주기의 처리(`carried.follow_up` → `live_copies.retry_waiting`)가 옮깁니다. `합격` 폴더에서 이미 가져간 파일의 판정이 나중에 바뀌면 전과 같이 부품을 확인하라고 알립니다. 다른 폴더에서 없어진 파일은 알리지 않고 다시 만들지도 않습니다.

### 불변식과 시험

`test_copy_folders_follow_2026_12_23.py`는 실제 감시 폴더와 실제 파일로 다음을 매 단계 뒤에 비교합니다. "합격 폴더에는 지금 합격인 기록의 파일만 있다. 불합격 기록의 파일은 불합격 폴더에만 있다. 복사한 사진은 정확히 한 폴더에 있다." 판정은 시험 대상 함수가 아니라 사진 목록과 결정 기록에서 읽습니다.

- 합격, 불합격, 되돌리기, 다시 판정하기의 차례. 실시간 검사의 사본, 판정별 복사, 한 사진의 두 사본.
- 두 사람 확인: 첫 사람, 두 번째 사람, 다른 의견, 담당자의 정리. 합격이 기다리는 동안 켜고 끄기.
- 켜기 전 건수와 실제로 나간 파일 수가 같음. 합격이 들어온 뒤와 나간 뒤에도 비교합니다.
- 다른 검사에서 같은 사진을 불합격으로 판정(C1). 삭제한 검사의 파일.
- 이동의 다섯 단계마다 서버가 멈춘 뒤 다시 시작(여섯 가지 판정 변경), 멈춘 뒤 판정이 또 바뀜, 설정 저장 직후와 동의 저장 직전의 멈춤, 복사 공개 앞뒤의 멈춤.
- 쓸 수 없는 폴더, 연결이 끊긴 폴더, 가져간 파일, 이전 버전의 사본, 모델 합격의 보류.
- 합격 폴더로 들어가는 동안 들어온 불합격이 기다림(C5).

출구 표에는 `followed_copy`를 더했습니다. 이미 있는 파일을 `합격`과 `재검`에서 각각 시작해, 표의 모든 상태에서 다른 출구와 같은 답이 나오는지 봅니다. `live_copies.verdict_now`와 `live_copies.compare`가 이 줄을 씁니다.

### 화면 순회의 여정 4 (F1)

`JaeHongChoe/vw-join-1`의 순회(845be7c19)를 이 갈래의 015b7aa78 위에 임시로 풀어 개발 서버에서 준비, 여정 4, 대조만 실행했습니다. 3개 통과, `differences.tsv`와 `danger.tsv`는 비었습니다. 견준 자리 35곳과 장수 56개가 모두 같습니다. 복사 폴더와 마지막 통보는 아래 모든 걸음에서, 검사 결과 목록·장수·CSV는 순회가 읽는 걸음(`v4-undone`, `v4-off-while-waiting`, `v4-on-again`, 끝)에서 견줍니다.

| 걸음 | 바뀌는 것 | 있어야 할 폴더 | 순회가 본 것 |
|---|---|---|---|
| `v4-new` | 모델이 판정함 | 재검(모델이 불합격으로 본 사진은 불합격) | 같음 |
| `v4-confirmed` | 한 사람이 합격, 불합격을 확정 | 합격, 불합격 | 같음 |
| `v4-turned-on` | 두 번째 확인을 켬 | 재검 | 같음 |
| `v4-waiting`, `v4-waits` | 첫 사람의 합격이 기다림 | 재검 | 같음 |
| `v4-agreed` | 두 번째 사람이 동의 | 합격 | 같음 |
| `v4-undone` | 되돌림 | 재검 | 같음 |
| `v4-off-while-waiting` | 기다리는 동안 끔 | 합격 | 같음 |
| `v4-on-again` | 다시 켬 | 재검 | 같음 |

`v4-confirmed`의 불합격은 모델이 이미 불합격으로 본 사진입니다. 재검에서 불합격으로 옮기는 경우는 `test_copy_folders_follow_2026_12_23.py`가 봅니다. 자동 합격이 있는 운영(`v4-flow`)에서는 사람이 확정하지 않은 모델 합격 8장이 `합격` 폴더에 있습니다. 순회는 이것을 자동 합격 잠금의 점검표에 적고 차이로 세지 않습니다.

### 바뀐 기대값

J8 `test_restart_between_rename_and_receipt`는 표시만 지웠습니다. J7 `test_raise_preview_after_a_move`는 표시를 지우고 준비만 바꾸었으며 단언은 그대로입니다.

```
이전 (percent(api, base, 100) 뒤)
    live_copies.settle(project, retry=True, wait=None)
    percent(api, base, 0)
    assert len(list(copies.folder.glob("*/재검/*"))) == 1

이후
    live_copies.settle(project, retry=True, wait=None)
    pass_folder, = copies.folder.glob("*/합격")
    pass_folder.rmdir()
    pass_folder.write_bytes(b"")
    percent(api, base, 0)
    live_copies.settle(project, retry=True, wait=None)
    assert len(list(copies.folder.glob("*/재검/*"))) == 1
```

확인을 끄면 파일이 `합격`으로 돌아가므로, 이 시험이 원하는 "재검에 남은 파일"은 `합격` 폴더에 쓸 수 없을 때만 생깁니다. 단언 뒤에는 요청받은 두 가지를 더했습니다. 그동안 담당자에게 한 장을 옮기지 못했다고 알리는 것과, 다시 쓸 수 있으면 `retry_waiting`이 `합격`으로 옮기는 것입니다.

아래 기대값은 "불합격은 `불합격` 폴더에, 사본은 양쪽 방향으로 따라감"에 따라 바꾸었습니다.

| 시험 | 이전 | 이후 |
|---|---|---|
| `test_crosscheck_paths.py::test_live_copy_leaves_the_pass_folder_in_the_same_operation_as_the_pass` (199, 204행) | 불합격 뒤 `재검` | `불합격` |
| `::test_a_copy_whose_folder_cannot_be_reached_waits_and_leaves_when_it_can` (307–308행) | `재검` | `불합격`. 파일이 나타난 뒤 이동의 기록이 끝나기를 기다립니다. 현황의 단언은 그대로입니다 |
| `::test_a_copy_made_by_an_earlier_version_is_found_by_its_name` (328, 334, 335행) | 재검으로 복사한 파일은 합격 뒤에도 그대로, 불합격 뒤 `재검` | 합격 뒤 `합격`, 불합격 뒤 `불합격`. 이전 버전의 흉내에 목록이 없던 것을 더했습니다 |
| `::test_a_region_decision_takes_an_earlier_versions_copy_of_a_rejected_photo_out_of_the_pass_folder` (489행) | `재검` | `불합격` |
| `::test_upgrade_that_returns_a_stale_repeat_takes_its_copy_out_of_the_pass_folder_once` (438–441행) | 준비만 | 단언은 그대로입니다. 이전 버전에는 목록과 이동이 없었으므로 준비에서 끕니다 |
| `test_review_verdict_fixes_2026_12_18.py::test_a_stop_between_the_move_and_its_record_does_not_report_the_copy_missing` (321행) | `재검` | `불합격` |
| `::test_a_move_that_runs_out_of_time_is_recorded_as_waiting_and_finished_by_the_retry` (690행) | `재검` | `불합격` |
| `::test_a_pass_withdrawn_by_the_upgrade_input_check_leaves_the_pass_folder` (382행) | 준비만 | 이전 버전에는 목록이 없었습니다 |
| `test_round6_cut_2026_12_23.py::test_exported_pass_file_is_counted_and_moved_to_recheck[reject]` (109–110행) | `재검` | `불합격`. 다른 두 경우는 `재검`이며 폴더 이름도 비교합니다 |
| `test_crosscheck_verdict_round6_2026_12_22.py::test_same_watch_repeated_pixels[NG]` (697행) | `재검` | `불합격` |
| `test_crosscheck_drift_2026_12_20.py::test_real_live_hold_mid_run` (377행, 지금 377–379행) | 변화 감지의 보류가 걸린 뒤에도 앞서 복사한 모델 합격은 `합격` | 보류 중에는 두 사진 모두 `재검`. 사진 목록의 현재 판정도 재검인지 봅니다 |
| `web/e2e/line.spec.ts`의 실시간 검사 시작 시험 | 폴더 설명을 보지 않음 | 확정한 사진이 가는 폴더의 문장을 봅니다(더한 단언) |
| `web/e2e/review-state.spec.ts`의 사본 알림 두 시험 | 합격 폴더에서 옮기지 못함 | 현재 판정의 폴더로 옮기지 못함, 지금 있는 폴더와 옮길 폴더. 없어진 사본을 모두 기록하면 제목도 바뀝니다 |

`test_one_verdict_at_every_exit.py`에는 출구와 줄을 더하기만 했습니다.

### 바뀐 문장

- 실시간 검사 시작 화면: `고르면 원본은 그대로 두고 합격·불합격·재검 하위 폴더로 복사합니다. 재검 사진을 사람이 합격이나 불합격으로 확정하면 사본도 그 판정의 폴더로 옮기고, 합격이 취소되면 재검 폴더로 되돌립니다. 두 번째 사람의 확인을 기다리는 사진은 재검 폴더에 둡니다. 관리자가 등록한 판정별 복사 폴더만 고를 수 있습니다.`
- 끝난 검사의 판정별 복사(화면 순회의 J10): `검사가 끝나거나 중지된 뒤, 현재 판정대로 사진을 합격·불합격·재검 폴더로 복사합니다. 요청마다 새 하위 폴더를 만들고, 나중에 판정이 바뀌면 사본도 현재 판정의 폴더로 옮깁니다.` 도우미의 복사 승인 문장도 같은 뜻으로 고쳤습니다.
- 운영 현황: 옮기지 못한 사본의 문장과 제목, 지금 있는 폴더와 옮길 폴더.
- 사용 설명서: [검사 작업자 안내](../manual/inspector.md)의 판정별 복사 4번, [관리자 안내](../manual/administrator.md)의 실시간 검사 3번, `두 사람 확인`, `판정이 바뀌면 사본도 옮깁니다`, 응답하지 않는 폴더.

### 실행한 것

코드의 마지막 커밋은 015b7aa78이고, 그 뒤에는 이 보고서만 고쳤습니다. 아래는 개발 서버에서 그 커밋으로 실행한 결과입니다. 백엔드 전체 시험은 실행하지 않았습니다. 바꾼 모듈과 닿는 시험 파일 36개를 실행했습니다.

| 실행 | 결과 |
|---|---|
| 백엔드 시험 파일 36개 | 통과 1,029, 예상 실패 38, 실패 10 |
| 그 가운데 `test_copy_folders_follow_2026_12_23.py` | 통과 82 |
| 그 가운데 `test_interrupted_copies_2026_12_23.py`(고치지 않음) | 통과 7 |
| 그 가운데 출구 표 `test_one_verdict_at_every_exit.py` | 통과 156, 예상 실패 24, 실패 3 |
| 그 가운데 보안 점검 파일 2개 | 통과 6, 예상 실패 1(`SB-fx-verdictout-1-2`, 그대로) |
| 웹 형 검사, 린트, 단위 시험 | 오류 0, 통과 2,029 |
| `web/e2e`의 `review-state`, `line`, `copy-result`와 임시 캡처 2개 | 통과 19, 실패 1 |
| 화면 순회의 준비, 여정 4, 대조 | 통과 3 |

실패 11개는 모두 합류 갈래에서 온 것입니다. 93d4e3f95만 풀어 같은 서버에서 실행해도 실패합니다. 고치지 않았습니다.

- `test_crosscheck_verdict_round6_2026_12_22.py`: `test_other_undo_names_the_blind_decision[NG]`, `test_line_undo_names_the_blind_decision[NG]`, `test_unrelated_frame_with_same_name`, `test_repeat_of_newly_drawn_reject`, `test_blind_review_count`, `test_queue_order_claims_and_history_under_both_first_votes`. 앞선 판정을 가려도 현재 판정은 모두에게 같다는 규칙(2cb8909cf) 전의 기대값으로 보입니다.
- `test_round6_cut_2026_12_23.py::test_history_and_photo_name_the_same_word_after_an_undo[NG-OK-불합격]`.
- `test_one_verdict_at_every_exit.py`: `test_a_notice_waits_while_its_pass_cannot_be_compared_with_the_project[no settings]`와 `[both]`, `test_every_way_out_has_a_row`. 마지막 시험에 없는 줄은 `notice_follow`, `report_tables`, `decision_records`의 함수이고 사본의 함수는 모두 줄이 있습니다.
- `web/e2e/line.spec.ts`의 `결정 기록: yyyy-mm-dd 기간, 이유는 한국어, 쪽 이동과 내려받기`.

`test_inspection_runs.py::test_overlapping_review_commits_verify_every_revision_and_keep_both_ledgers_atomic`은 242a56d4b까지 이 갈래에서만 실패했습니다. 옮기기를 부르는 쪽이 잠금을 쥐고 있는지 묻는 코드가 시험이 바꿔 끼운 잠금을 받아들이지 못했기 때문이며, 015b7aa78에서 고쳤습니다. 시험은 고치지 않았습니다.

화면은 1366x768과 1920x1080에서 실시간 검사 시작, 끝난 검사의 판정별 복사, 운영 현황의 두 가지 알림을 보았습니다.

### 커밋과 합류 갈래와 만난 파일

| 고친 것 | 커밋 |
|---|---|
| 사본이 현재 판정을 양쪽 방향으로 따라감, 공개 전에 적는 목록(J8), 켜기 전 건수(J7) | 7463c7aba |
| 합류 갈래 c45530ad3 합치기, 복사한 파일의 기록을 하나로 | 59b809483 |
| 두 번째 사람의 동의로 파일이 옮겨짐, 대기줄 하나, 화면과 설명서의 문장 | bde5c5f61 |
| 합류 갈래 93d4e3f95 합치기 | 232b6eb30 |
| `불합격` 폴더를 쓰거나 열 수 없어도 `합격`에서 나옴 | e0088652f, 242a56d4b |
| 시작 화면의 문장, 잠금 확인 | 015b7aa78 |

지운 표시는 J7과 J8 두 개입니다. `test_crosscheck_join_2026_12_23.py`에 남은 예상 실패 10개와 출구 표의 24개, 라운드 6의 2개는 사본과 관계없는 발견이라 그대로 두었습니다.

합류 갈래(93d4e3f95)와 이 갈래가 모두 고친 파일은 다음 15개입니다.

- `backend/api/v2`: `carried.py`, `inspection.py`, `live_copies.py`, `operations_status.py`, `review_queue.py`, `second_check_raise.py`
- `backend/tests`: `test_crosscheck_join_2026_12_23.py`, `test_crosscheck_paths.py`, `test_crosscheck_verdict_round6_2026_12_22.py`, `test_one_verdict_at_every_exit.py`
- `docs/manual`: `administrator.md`, `inspector.md`
- 웹: `src/renderer/services/generated/apiTypes.ts`, `web/src/api/generated.ts`, `web/src/messages.operation.ts`

### 보이지 못한 것

- 이미 `재검`이나 `불합격` 폴더에서 치운 파일은 판정이 바뀌어도 다시 만들지 않습니다. 원본은 검사에 남아 있으므로 판정별 복사를 다시 하면 됩니다.
- 파일이 새 폴더에 나타난 때와 이동을 기록한 때 사이에 짧은 틈이 있습니다. 그 사이 운영 현황은 그 파일을 옮기는 중으로 셉니다.
- 네트워크 폴더에서 이름 바꾸기가 3초를 넘기면 `합격`으로 넣는 이동은 잠금을 놓고 기록에 남깁니다. 늦게 끝난 이름 바꾸기는 다음 비교가 찾아 현재 판정의 폴더로 옮깁니다. 실제 네트워크 공유와 전원 차단에서는 시험하지 않았고, 멈춤은 코드의 각 단계에서 끊는 방법으로 흉내 냈습니다.
- 프로젝트 전체를 멈추는 조건이 걸리면 모델이 합격으로 판정한 사본이 한꺼번에 `재검`으로 갑니다. 사본이 아주 많을 때 걸리는 시간은 재지 않았습니다.
- 프로젝트 설정을 읽지 못하는 동안에는 파일을 한꺼번에 옮기지 않습니다. 그동안 `합격` 폴더에는 다시 확인하지 못한 모델 합격이 남을 수 있습니다.
- 두 사람 확인을 끄는 확인 창은 `합격` 폴더로 돌아갈 파일 수를 말하지 않습니다. 이 문장은 합류 갈래의 것이라 고치지 않았고, 사용 설명서에만 적었습니다.

### rc-admin-1이 받을 때

b598a09d6은 J8과 같은 틈을 `export_copies`에 먼저 적는 방법으로 닫습니다. 이 갈래는 그 커밋을 합치거나 옮겨 오지 않았고, 다시 고칠 일이 적도록 기록의 모양을 맞추었습니다. 대기줄은 `mes.live_copy_returns` 표 하나이고 키는 `(run, pid, publication)`입니다. 판정별 복사의 줄은 복사한 폴더 이름을 `publication`과 `snapshot`에 적습니다. `export_copy_returns`는 없애고 있던 줄을 옮깁니다(`_one_queue`). 아래는 그 갈래의 코드와 시험을 읽고 적은 것이며, 합친 상태로 실행하지는 않았습니다.

| rc-admin-1의 것 | 이제 쓰는 것 |
|---|---|
| `main.export_copies`에 쓰기, `exported`, `never_exported` | 이름을 바꾸기 전 `live_copies.plan(ledger, run, folder, files, snapshot=, stage=)`, 같은 거래 끝에 `published`, 오류 뒤 `abandon` |
| `export_copies`의 `registration`, `output`, `passFolder` 열 | `mes.copy_files`에 같은 이름의 열로 더하고 `plan`이 받습니다. `_carry_out`이 대기줄과 이 목록을 함께 읽으므로 `_move`가 그대로 받습니다 |
| `snapshots`의 `copiedStage`, `copiedOutput`, `copiedPassFolder`, `copiedPublication`과 `plan`, `planned`, `unplan` | `mes.copy_files`의 `stage`와 `published=0`. 실시간 검사는 `inspection._publish_watch_copy`가 적습니다 |
| `finish_earlier_attempt`, `_settle_plan` | `live_copies.left_by_a_stop`, `found_again`, 시작할 때의 `unfinished` |
| `in_pass_folder(project, db, run, pids)`, `exports_in_pass_folder`, `_left` | `live_copies.in_pass_folder(db, root, pids)`. 두 종류의 사본을 함께 센 파일 수입니다 |
| `_queue`, `_queue_watched`, `_exports`, `waiting`, `take_back(stopped=)` | `live_copies.take_back`. 판정은 `pass_stops`에 묻습니다 |
| `not_withdrawn` | `carried._returns`의 질의 |
| `_table`, `_per_publication` | `schema`, `_one_queue`. 그 갈래의 나머지 열은 `_QUEUE`에 더하면 됩니다 |

폴더의 신원 확인(`identity`, `_original`, `_whereabouts`), 등록 해제(`RELEASED`, `left_in`, `listed`), 장치에 내려쓰기의 오류 처리(`_flush`)와 `UNCLEAR`는 이 갈래에 없습니다. 그 갈래의 코드가 남고, 넣을 자리는 `_move`에서 `_places`를 부르기 전과 `_into`입니다. 이제 파일은 `합격`에서만 나오는 것이 아니라 세 폴더 사이를 옮기므로, 확인은 원래의 `합격` 폴더 하나가 아니라 복사 폴더 전체에 대해 해야 합니다. 이름이 없는 `publication`은 실시간 검사의 사본입니다. 한 사진의 파일은 다시 복사하지 않고 옮기므로 보통 한 줄입니다. 공개 여부를 끝내 알 수 없어 다시 복사하는 경우를 남기려면 그때만 이름을 붙이십시오.

그대로 통과해야 하는 시험은 다음과 같습니다.

- `test_per_verdict_copy_files`: `test_an_error_of_the_publication_leaves_no_pass_file_that_nobody_knows_of`, `test_a_withdrawn_file_of_a_per_verdict_copy_holds_the_registration`, `test_a_copy_whose_whole_folder_is_gone_is_reported_missing`, `test_another_folder_in_its_place_is_not_the_copy_gone`. 이 파일의 `in_exports`는 `exports_in_pass_folder`를 부르므로 그 이름의 얇은 함수를 남기거나 도우미만 고칩니다.
- `test_pass_copy_publications`: `test_the_record_of_an_earlier_version_is_kept_with_its_rows`(이전 표의 줄을 그대로 옮김).
- `test_released_folder_copies`: 해제와 기록에 관한 시험 전부. 다시 등록하는 시험 하나는 아래에 있습니다.

불합격으로 바꾼 뒤 파일을 `재검`에서 찾는 시험은 규칙에 따라 `불합격`에서 찾아야 합니다.

- `test_per_verdict_copy_files`: `test_both_copies_leave_and_are_not_counted_any_more`, `test_a_copy_without_its_folders_on_record_is_moved_and_left_to_a_person`
- `test_pass_copy_place`: `test_a_retry_while_the_earlier_move_is_still_ending_does_not_finish_it`
- `test_released_folder_copies`: `test_registering_the_same_folder_again_takes_the_copy_out`
- `test_crosscheck_allowed_folders_round2`: `test_double_rename_without_reuse`, `test_moved_means_the_pass_entry_is_gone`, `test_symlink_is_not_proof_of_a_move`
- `test_review_claude_allowed_folders`: `test_a_withdrawn_pass_is_taken_out_when_the_folder_answers_again`, `test_a_withdrawn_pass_is_taken_out_of_a_renamed_folder`, `test_a_withdrawn_pass_is_taken_out_after_the_share_comes_back`

`copiedStage`, `StagedCopy`, `plan`의 인자를 직접 쓰는 시험(`test_copy_receipts`, `test_pass_copy_place`와 `test_pass_copy_publications`의 계획 시험)은 준비를 새 기록에 맞춰야 합니다.
