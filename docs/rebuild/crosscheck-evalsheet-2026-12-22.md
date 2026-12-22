# 병합하지 마십시오

검토 대상은 `026944c94367e8a07d14c384874ff6ff92244b3b`의 품목 평가표입니다. 라인에서 보류한 합격 후보를 사람이 불량으로 확정해도 놓침이 0개로 표시됩니다. 기간을 좁히면 같은 부품이 둘이 되거나 학습에 쓴 부품이 새 근거가 되어 ‘확대 보류’가 ‘확대 가능’으로 바뀝니다. 두 사람 확인 중에도 첫 판정을 유추할 수 있습니다. 제품 코드는 바꾸지 않았습니다.

아래 파일명은 서버의 경우 `backend/api/v2/`, 화면의 경우 `web/src/` 기준입니다. 재현 시험은 `backend/tests/test_crosscheck_evalsheet_2026_12_22.py`와 `screens/operation/SheetFigures.test.tsx`에 있습니다. 서버 시험은 기대한 값과 실제 값의 차이만 엄격한 실패 예상으로 지정했습니다. 준비 중 오류나 예상 밖 통과는 시험 실패입니다.

## 중대 결함

|번호|재현 결과와 영향|근거 및 시험|
|---|---|---|
|1|위치 검출과 영역 분할에서 검출 영역이 없는 라인 사진을 자동 합격 보류 상태로 검사했습니다. 현장 근거의 `wouldPass`는 참이고 사람이 불량으로 확정했지만 평가표는 불량 1개 중 놓침 0개로 셉니다. 폴더 검사와 달리 라인에서는 보류한 결과가 `REVIEW`이면 `modelWouldPass=false`가 먼저 기록됩니다. 이 값이 영역으로 계산한 합격 후보보다 우선합니다. 자동 합격이 실제로 열렸다는 뜻은 아닙니다.| `routes.py:3067–3087`, `segmentation.py:429–453`, `line_inference.py:236–239,381–388`, `field_evidence.py:424–428`, `operation_trends.py:93–110`, `evaluation_sheets.py:425–427,715`. `test_line_spatial_candidate[detection]`, `[segmentation]`|
|2|판정 당시에는 재검이었던 불량도 현재 기준으로 통과할 수 있습니다. 양품 예측 점수 0.999, 이전 합격 기준 0.9999, 현재 0.998에서 지난 불량을 놓침으로 세지 않고 새 불량 97개로 확대 가능합니다. 과거에 이미 합격 후보였던 기록만 현재 기준으로 다시 봅니다.| `evaluation_sheets.py:430–452,574–577`. `test_newly_passed_known_defect`|
|3|같은 부품의 다른 사진을 기간 안에서 잡았을 때 기간 밖 미검은 보류 사유로만 남고, 안에서는 그 부품까지 잡은 것으로 계산해 근거 충족이 참입니다. 같은 파일의 두 기록이 서로 다른 합격 후보 값을 가지면 기간 안에서 잡은 사진의 키가 기간 밖 미검까지 지웁니다. 후자는 합성 원장에 두 결과를 직접 넣은 경우입니다.| `evaluation_sheets.py:566–579,586–598`. `test_part_missed_outside_period_is_not_a_catch`, `test_missed_repeat_cannot_be_filtered_out`|
|4|라인 합격 후보에 대해 첫 사람이 합격, 두 번째 사람이 불합격을 주었거나 첫 사람이 불합격을 취소하면 확인 대기로 돌아갑니다. 전체 기간에서는 보류합니다. 이 한 건을 기간 밖으로 보내면 미확정 1장만 적고 확대 가능합니다. 불합격 의견은 이력에 남습니다. 의견을 확정 불량으로 단정할 수 없으므로 미해결 위험으로 따로 보류해야 합니다.| `line_inference.py:819–831,848–854`, `verdicts.py:329–356`, `evaluation_sheets.py:373–395,572–579,622–629,649`. `test_unresolved_risk_outside_period[dispute]`, `[undo]`|
|5|학습 사진과 다른 각도의 사진이 같은 번호일 때 학습 사진의 검사 기록만 기간 밖으로 보내면 다른 각도가 새 부품이 됩니다. 또 같은 사진을 두 번호로 검사한 기록 중 첫 기록만 제외하면 남은 두 번호가 다른 부품으로 갈라집니다. 각각 96개가 97개로 늘어 확대 가능합니다. 연결 관계를 선택한 기간 안에서만 만듭니다.| `evaluation_sheets.py:544–555,664–686,704–712`. `test_training_alias_outside_period`, `test_same_photo_under_two_numbers`|
|6|기준 고정 전에 검사한 하위 폴더의 다른 사진이 고정 뒤 같은 폴더 이름으로 들어오면 새 부품으로 셉니다. 고정 전 목록에는 라인의 `partId`만 넣습니다. 폴더는 `fieldAssignment.group`에만 번호가 있습니다.| `inspection.py:757–769`, `decision_records.py:356–369`, `evaluation_sheets.py:413–422,669,684–686`. `test_second_view_of_an_old_folder`|
|7|번호가 있는 양품 사진과 시각적으로 비슷한 번호 없는 불량 사진이 같은 묶음에 들어가면 담당자 확인 없이 불량 사진이 번호를 얻습니다. 확실한 불량 96개와 이 사진으로 번호 있는 불량 97개, 번호 없는 불량 0장, 확대 가능이 됩니다. 같은 묶음에 번호가 하나라도 있으면 전체가 번호 있는 부품이 됩니다.| `field_evidence.py:465–480`, `evaluation_sheets.py:582–593`. `test_visual_neighbour_is_not_a_part_number`|
|8|기준 고정 전에 라인에서 보관한 원본과 같은 화소를 다른 파일 형식으로 제출해도 새 근거입니다. 이전 쪽은 검사 폴더의 화소 값만 읽고 라인 보관 사진은 읽지 않습니다. 새 사진 쪽은 대조 1장으로 표시됩니다.| `evaluation_newness.py:73–96,125–150`. `test_earlier_line_image_saved_again`|
|9|원본을 보관하지 않은 라인 사진의 화소가 서버 메모리에만 있으면 같은 원장과 같은 사진 목록에서 학습 사진 복사본을 제외하다가 메모리가 비면 다시 셉니다. 보류가 확대 가능으로 바뀌며 대조 장수도 달라집니다. 메모리는 프로젝트 간에 공유되고 재시작이나 용량 초과로 비워집니다. 변경 감사 기록은 없습니다.| `evaluation_newness.py:29–50,130–147`, `evaluation_sheets.py:637–651`. `test_cold_cache_does_not_revive_known_training_copy`|
|10|반복되는 트리거 7을 다른 날 두 부품에 사용하면 놓침 2장이 놓친 부품 1개가 됩니다. 고정 전에 7을 한 번 쓴 경우에는 이후 사진도 집계에서 빠지고 미검이면 집계 밖 1장으로만 남습니다. 반대로 같은 부품에 다른 트리거를 붙이면 서로 다른 번호로 인정할 수 있습니다. 현재 원장만으로 실제 부품 수를 복원할 수 없습니다.| `docs/manual/line-connection.md:228,302`, `line_inference.py:639–642`, `evaluation_sheets.py:418–422,455–462,669,685`, `field_evidence.py:591–612`. `test_reused_trigger`, `test_reused_trigger_before_fix_is_filtered_even_with_statement`|
|11|학습 사진으로 분류되면 사람이 아직 확인하지 않아도 확인 전 0장으로 표시됩니다. 실제 확인 대기는 1장인데도 불량 97개가 있으면 확대 가능합니다. 제외 이유를 먼저 결정해 미확정 상태가 보류 계산에서 빠집니다.| `evaluation_sheets.py:622–629,676–690`. `test_training_photo_still_waits_for_a_person`|
|12|양품 이름표를 바꿨다가 되돌리거나 검사 영역을 바꿨다가 전체로 되돌리고 그 사이에 검사하지 않으면 예전 기준 버전과 불량 97개가 그대로 돌아옵니다. 기준 변경의 이력이나 판 번호는 고정 시각에 반영되지 않습니다.| `store.py:222–235`, `inspection_region.py:805–820`, `evaluation_sheets.py:272–284,332–337,529–544`. `test_criterion_round_trip[role]`, `[region]`|
|13|담당자 확인으로 96개에서 97개가 된 시점에 백업한 뒤 확인을 철회하고 미검 1개를 기록했습니다. 예전 백업을 새 위치에 복원하면 당시 저장한 평가표뿐 아니라 현재 미리 보기도 확인이 유효하고 확대 가능으로 돌아갑니다. 백업 이후 사건은 보관본 안에서 복원할 수 없습니다. 서버 복원 영수증은 남지만 평가표는 복원 후 재확인을 요구하지 않습니다.| `backend/team_restore.py:587–602,1270–1274,1325`, `unnumbered_parts.py:44–47`, `evaluation_sheets.py:519–531,591,622–634`. `test_restore_of_older_backup`|
|14|판정을 가린 라인 확인을 100%로 설정하고 재검 한 건에 첫 판정만 바꾸면 보기 전용 사용자의 목록 요청이 합격일 때 403, 불합격일 때 200입니다. 합격만 두 번째 확인을 기다리므로 거절 여부로 첫 답을 알 수 있습니다. 일반 보기 전용 역할에는 원래 읽기 권한이 있습니다. 이 문제는 독립 확인을 위한 판정 가림에 해당합니다.| `access.py:95–104,185–193`, `line_inference.py:855–864`, `decision_records.py:707–729`, `evaluation_sheets.py:787–809`. `test_blind_refusal_is_independent_of_first_answer`|
|15|성공한 목록과 저장본을 캐시에 둔 뒤 두 사람 확인 때문에 재조회가 거절되어도 두 화면은 이전 결론을 계속 그립니다. 오류와 기존 데이터가 함께 있을 때 데이터가 있는지만 확인합니다. 미리 보기 본문은 오류를 따로 확인합니다.| `screens/operation/EvaluationSheets.tsx:68–88,93–104,121–126,150`. 화면 시험 ‘두 사람 확인으로 재조회가 거절되면 목록의 이전 결론을 숨긴다’, ‘두 사람 확인으로 재조회가 거절되면 저장한 평가표의 이전 결론을 숨긴다’|

## 경미한 결함

|번호|재현 결과와 영향|근거 및 시험|
|---|---|---|
|16|교대당 한도를 1장에서 500장으로 바꾸면 이전 보류 미리 보기의 요청으로 확대 가능한 표를 저장할 수 있습니다. 서버가 확인하는 구간은 저장 요청을 받은 뒤부터 쓰기 직전까지입니다. 실제 저장본에는 새 한도가 적힙니다.| `evaluation_sheets.py:260–267,829–855`, `screens/operation/EvaluationSheets.tsx:191–200`. `test_capacity_changed_between_preview_and_save`|
|17|미리 볼 때 확인이 없었고 저장 전에 확인 후 철회했다면 확인 시각이 양쪽 모두 null로 비교되어 저장됩니다. 철회 시각은 설정에 남아 있습니다. 이 경우 적용되는 근거 수는 동일합니다.| `unnumbered_parts.py:44–47`, `evaluation_sheets.py:837–839,854–855`. `test_statement_aba_on_save`|
|18|목표 4.96%를 화면은 5%, HTML과 XLSX는 5.0%로 표시합니다. 판정 계산에는 원래 목표가 적용됩니다.| `messages.evaluation.ts:199–200`, `report_evaluation.py:68–71,182`. `test_report_preserves_target`, 화면 시험 ‘목표 미검률 4.96%를 5%로 완화하여 표시하지 않는다’|
|19|유일한 미검이 기간 밖에 있으면 보고서에 장수와 보류 사유만 남습니다. HTML과 XLSX 모두 사진 이름이 없어 원인을 찾기 어렵습니다. 설명서는 두 파일에 이름이 있다고 안내합니다.| `evaluation_sheets.py:571–579,661`, `report_evaluation.py:204–212`, `docs/manual/evaluation-sheet.md` 6절. `test_report_identifies_miss_outside_period`|

## 확인과 철회가 바꾸는 수

번호로 확인한 불량 부품 96개, 번호 없이 잡은 불량 1장과 놓친 불량 1장, 양품 20장을 그대로 두었습니다. 각 사진은 서로 다르고 연결되지 않습니다. 목표는 5%입니다. 상한은 화면과 같이 소수점 첫째 자리까지 올렸습니다.

|상태|근거로 센 부품|놓친 부품|번호 없는 사진 반영 표시|95% 상한|추가 필요|근거 충족과 결론|
|---|---:|---:|---|---:|---:|---|
|확인 없음|97|1|아니요|6.5%|30|미충족, 보류|
|확인|98|1|예|6.5%|29|미충족, 보류|
|철회|97|1|아니요|6.5%|30|미충족, 보류|
|재확인|98|1|예|6.5%|29|미충족, 보류|

- 번호가 없어도 놓친 한 장은 분자와 분모에 들어갑니다. 실제 상한은 약 6.4826%와 6.4188%로 다릅니다. 번호로 확인한 수 96개, 번호 없는 불량 2장, 다 센 수 98개, 불량 사진 98장, 미검 사진 1장, 집계 밖 미검 0장, 필요 부품 97개는 그대로입니다. 사진 구분, 첫 재검, 확인 대기, 재검률, 시간, 화소 대조, 교대 한도, 모델과 기준도 그대로입니다. 저장할 때마다 표 번호, 작성 시각과 선택 종료 시각은 새로 정해집니다.
- 미검이 없고 번호 있는 부품 96개와 번호 없는 불량 1장뿐이면 96개에서 97개로 넘어갈 때 상한이 5.1%에서 5.0%로, 추가 필요가 1개에서 0개로 바뀝니다. 다른 조건도 맞으면 평가표 결론은 바뀝니다. 이 설정 자체는 자동 합격을 허가하지 않습니다.
- 확인은 촬영일 경계가 없습니다. 철회 중 찍은 사진과 과거 사진도 재확인하면 다시 셉니다. 매번 원장에서 새로 계산하므로 단순 반복으로 수가 누적되지 않습니다. 확인과 철회에는 계정, 시각, 이전 값, 현재 값이 남고 철회 시각은 설정에서 조회할 수 있습니다. 저장본은 유효한 확인만 복사하므로 확인 전과 철회 후 모두 `statement=null`입니다. 같은 값으로 재요청하면 시각을 유지합니다. 감사 이력은 최근 1만 건입니다. 예전 백업을 복원하거나 메모리의 화소 정보가 사라지는 경우는 위 9번과 13번을 보십시오.
- 구현은 `unnumbered_parts.py:40–64`, `evaluation_sheets.py:586–598,645–660,835–859,888–895`, `access.py:320–324`, `sequential_gate.py:8–23`에 있습니다. 검증은 `test_compare_and_set_and_restatement`입니다.

## 자동 합격과의 차이

`field_evidence.py:591–612,703–816,1015–1062`와 `evaluation_sheets.py:525–526,544–598`을 대조했습니다. 두 계산은 학습·검증 등에서 제외할 파일 해시와 번호, 묶음 연결 함수, 목표, 상한과 필요 수 계산식을 공유합니다. 함수에 주는 사진과 단위가 다릅니다.

- 자동 합격은 같은 기준의 표본을 접수 순서로 묶고 앞의 미확인 표본 뒤에 있는 유리한 근거를 보류합니다. 표본 밖 확인, 제외한 묶음, 이상으로 보류한 묶음은 그대로 잡은 수에 넣지 않습니다. 적격 표본에서 확인한 불량은 번호가 없거나 라인의 묶음 번호만 있어도 한 묶음으로 인정하며 `approximateUnits`만 표시합니다. 평가표는 기간 안의 확정 사진을 보며 담당자 확인이 없으면 번호 없는 유리한 근거를 빼고, 확인이 있으면 비슷한 사진도 서로 다른 화소라면 한 장씩 셉니다. 7번처럼 번호 있는 사진과 연결된 경우는 예외입니다.
- 자동 합격은 화소가 같아도 파일 해시와 번호가 달라서 학습 제외 목록과 맞지 않으면 새 묶음으로 받아들일 수 있습니다. 시각적 유사성으로 현장 사진끼리 묶일 수는 있습니다. 평가표는 별도로 고정 비교 사진의 해시를 넣고 대조 가능한 학습·검증·시험·고정 비교 사진 및 고정 전 검사 화소와 대조합니다. 새 사진끼리도 화소가 같으면 한 장으로 묶습니다. 대조가 불가능하면 장수만 표시하고 계속 셉니다.
- `test_gate_credits_loose_and_pixel_copy`는 번호 없는 불량과 학습 사진을 다른 형식으로 저장한 불량을 하나씩 넣습니다. 자동 합격의 잡은 수는 2개, 평가표는 확인 전 0개, 확인 후 1개입니다. 1번처럼 라인에서는 합격 후보 판독까지 다릅니다. `standing(state)`를 연결할 때에는 집계 저장값과 이미 열린 자동 합격도 확인 변경에 맞춰 재평가하고, 확인 철회가 미검을 없애지 않는지 별도로 검증해야 합니다.

## 정상 동작과 검토 범위

- 같은 `expectedAt`으로 동시에 확인한 두 요청 중 하나만 성공하고 다른 하나는 409입니다. 보기 전용 사용자의 변경은 403입니다. 일반 사용자의 읽기와 관리 권한은 다릅니다. 실제 가림 대기가 있는 경우 목록, 미리 보기, 개별 조회, 보고서 생성과 파일 내려받기는 본문 대신 같은 가림 오류를 줍니다. 14번은 가림 조건 자체의 차이입니다.
- 0장과 한 장, 96개와 97개, 1,500개 이상 사례를 확인했습니다. 100,001건은 원장을 읽은 뒤의 입력만 대체해 상한 초과 거절을 확인했습니다. 운영 모델이 바뀐 뒤 이전 요청의 저장은 거절됩니다. 저장본은 후속 판정이나 설정 변경에 영향을 받지 않고 내용이 달라진 파일은 열지 않습니다.
- 평가표는 HTML과 XLSX만 만듭니다. 두 파일에서 집계 안 미검의 사진 이름을 확인했습니다. CSV는 모델 보고서용이며 평가표 작업의 내려받기 목록에 없고 직접 요청하면 404입니다. `reports.py:61–69,92–101,170–179`, `test_csv_is_not_a_sheet_format`을 참조하십시오.
- 합성 사진과 합성 원장, 예측기 대역을 사용했습니다. 라인 시험은 모델 평가와 원장 저장 함수를 직접 호출하고 사람 확인과 평가표 조회는 API로 수행했습니다. 실제 생산 자료, 학습한 모델, 실물 장비, 인쇄물, 다른 브라우저, 전체 서버 시험, 복원한 서비스의 실제 재기동과 이미 열린 자동 합격의 회수는 검증하지 않았습니다. 함께 병합된 다른 두 작업의 기능은 검토 대상에서 제외했습니다.

## 실행 결과

작성자의 수치를 모두 재현했습니다. 검토 대상 원본으로 실행한 결과와 검토용 시험을 추가한 결과를 분리했습니다.

|범위|통과|실패 예상대로 실패|건너뜀|예상 밖 실패|
|---|---:|---:|---:|---:|
|원본 서버 9개 파일|1,454|0|0|0|
|원본 Chromium, 평가표 5건과 보고서 표지 2건|7|0|0|0|
|원본 웹 단위 시험 204개 파일|2,057|0|0|1|
|교차 검토 서버 시험 최종본|5|23|0|0|
|교차 검토 추가 후 화면 시험 파일 전체|12|3|0|0|

서버 9개 파일은 `test_evaluation_sheets.py`, `test_acceptance_route_matrix.py`, `test_project_roles.py`, `test_assistant_route_metadata.py`, `test_review_security_fixes_2026_12_17.py`, `test_api_v2_reports.py`, `test_api_v2_report_cover.py`, `test_assistant_tool_disclosure.py`, `test_review_counts.py`입니다. 화면 시험은 기존 10건과 새 대조군 2건이 통과했습니다. 추가 후 웹 전체는 다시 실행하지 않았습니다. 타입 검사와 해당 시험 파일의 ESLint 및 Prettier 검사에서 오류가 보고되지 않았습니다.

원본의 유일한 실패는 `src/styles/hygiene.test.ts > 전역 스타일 위생 > className 문자열이 정의되지 않은 클래스를 쓰지 않는다`입니다. `screens/help/FirstGuide.tsx:104`에서 조건 비교에 쓰는 `adminFirst`까지 클래스 이름으로 읽습니다. `styles/hygiene.test.ts:50–67,128–133`과 해당 줄의 변경 이력을 대조했습니다. 이 줄은 함께 병합된 `ds-simple-1`의 `b72d24c5b`에서 추가되었습니다.

첫 명령은 실행 파일이 준비되지 않아 시험 전에 끝났습니다. 이후 개발 서버에서 프로젝트 지정 인터프리터와 작업 사본에 설치한 의존성을 사용했습니다. 교차 검토 시험을 처음 실행했을 때는 아래 세 서버 시험에서 대역의 모델 생성 시각과 백업용 파일이 누락되었습니다. 화면 대조군도 보고서 기능을 제공할 시험용 API가 빠졌습니다. 시험 준비만 보완해 다시 실행했습니다. 아래 서버 세 건은 최종 실행에서 의도한 수치 차이까지 도달했고 화면 대조군은 통과했습니다.

```text
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_line_spatial_candidate[detection]
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_line_spatial_candidate[segmentation]
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_restore_of_older_backup
src/screens/operation/SheetFigures.test.tsx > 품목 평가표 독립 교차 검토 > 조회할 수 있는 저장한 평가표에서는 결론이 보인다
```

### 최종 실행에서 예상대로 실패한 시험

```text
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_blind_refusal_is_independent_of_first_answer
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_capacity_changed_between_preview_and_save
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_cold_cache_does_not_revive_known_training_copy
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_criterion_round_trip[region]
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_criterion_round_trip[role]
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_earlier_line_image_saved_again
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_line_spatial_candidate[detection]
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_line_spatial_candidate[segmentation]
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_missed_repeat_cannot_be_filtered_out
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_newly_passed_known_defect
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_part_missed_outside_period_is_not_a_catch
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_report_identifies_miss_outside_period
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_report_preserves_target
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_restore_of_older_backup
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_reused_trigger
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_same_photo_under_two_numbers
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_second_view_of_an_old_folder
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_statement_aba_on_save
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_training_alias_outside_period
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_training_photo_still_waits_for_a_person
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_unresolved_risk_outside_period[dispute]
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_unresolved_risk_outside_period[undo]
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_visual_neighbour_is_not_a_part_number
src/screens/operation/SheetFigures.test.tsx > 품목 평가표 독립 교차 검토 > 목표 미검률 4.96%를 5%로 완화하여 표시하지 않는다
src/screens/operation/SheetFigures.test.tsx > 품목 평가표 독립 교차 검토 > 두 사람 확인으로 재조회가 거절되면 목록의 이전 결론을 숨긴다
src/screens/operation/SheetFigures.test.tsx > 품목 평가표 독립 교차 검토 > 두 사람 확인으로 재조회가 거절되면 저장한 평가표의 이전 결론을 숨긴다
```

### 정리

개발 서버에서 실행한 셸 세 개와 의존성 설치, pytest, Playwright와 그 시험용 서버·브라우저, Vitest, ESLint, Prettier, TypeScript 검사가 종료되었습니다. 실행 셸의 PID 세 개와 이 작업 사본을 사용하는 프로세스 목록을 대조한 결과 남은 프로세스는 0개였습니다. 별도로 종료할 프로세스는 없었습니다. `mvr --drop`으로 개발 서버의 작업 사본과 임시 폴더를 삭제했습니다.
