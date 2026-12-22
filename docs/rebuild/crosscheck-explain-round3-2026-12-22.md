# 분류 근거 지도와 사진 방향 3차 독립 검토 · 2026-12-22

**지금은 병합하지 마십시오.** 두 번째 사람에게 가려야 할 지도가 다른 주소와 화면 캐시에 남습니다. 검사한 원본을 복원해도 이전 사진 위에 원본의 지도가 겹칠 수 있습니다. 방향을 적용하지 않은 구버전 평가가 사진을 다시 읽지 않아도 유효해지는 경로도 있습니다. 처리량 브랜치를 합치는 것만으로 해결되지 않습니다.

중대 12건, 경미 6건입니다. R10의 네 경로는 한 건으로 묶었습니다. R5는 요청자에게 보이는 시간의 범위, R7은 가속 실행의 확인 누락, R14는 알려진 초기화 문제입니다.

검토 대상 커밋은 `59317d6bf8ca1e9aa7acc745b0244cca1146f1a9`입니다. 아래 줄 번호는 이 커밋 기준입니다. 제품 코드는 변경하지 않았습니다. 합성 사진과 작은 분류기를 사용했습니다. 백엔드 재현은 `backend/tests/test_crosscheck_explain_round3_2026_12_22.py`, 화면 재현은 `web/src/components/HeatmapOverlay.round3.test.tsx`에 있습니다. 준비 과정에서 난 예외는 예상 실패로 인정하지 않습니다. 화면은 평소에는 `it.fails`, 백엔드에서 부를 때는 일반 단언으로 실행해 실패 이유까지 확인합니다.

## 조치 결과

2026-12-23에 한 번 고쳤습니다. 검토자의 시험은 표시만 지웠습니다. 예외는 R7의 전제 한 줄입니다. 가속을 더는 적용하지 않으므로 `가속 실행을 한 번 열었다`를 `한 번도 열지 않았다`로 바꾸었고 마지막 단언은 그대로입니다. 남은 표시는 이 버전의 범위 밖이거나 다음 단계(두 번째 확인자에게 첫 판정을 숨기는 일)에 속합니다.

| 지적 | 결과 | 내용 |
| --- | --- | --- |
| R1, R2 | 닫음 | 보내기 직전에 사진 파일을 다시 읽습니다. 바탕 그림, 확대 조각, 화소 블록의 키와 응답에 사진 내용의 SHA-256이 있고, 화면은 내용이 다른 사진과 지도를 겹치지 않습니다. |
| R3, R4 | 닫음 | 평가가 기록한 모델 파일로만 지도를 만들고, 다르면 `model_files_changed`로 다시 평가를 권합니다. 한 장 판정의 미리 보기는 판정에 쓴 모델과 영역으로 그립니다. |
| R5 | 닫음 | `processingMs`는 판정까지의 시간입니다. |
| R6 | 표시 유지 | `Part B (C4)`. 이 버전은 첫 판정을 숨긴다고 말하지 않습니다. |
| R7 | 닫음 | 가속은 측정만 합니다. 시험은 파일을 바꾼 뒤 다시 열어도 가속 실행을 쓰지 않는지 확인합니다. |
| R8 | 닫음 | 평가 사진마다 학습할 때 기록한 해시와 비교합니다. 다르거나 기록이 없으면 확인하지 못한 사진입니다. |
| R9 | 닫음 | 새로 계산한 평가만 `readUpright`를 가집니다. |
| R10 | 닫음 | 지정 창, 예상량, 보고서 첫 표, 기준별 그림이 `evaluation_orientation.required` 하나에 묻습니다. |
| R11 | 표시 유지 | 예전 로컬 실행에서만 닿는 주소입니다. 팀 서버는 이 주소를 전달하지 않습니다. |
| R12 | 현재 내보내기는 닫음, 구형 학습기는 표시 유지 | 원본 이름만 적는 내보내기에서 방향 정보가 있는 사진을 빼고 장수와 이유를 알립니다. 구형 학습기는 예전 로컬 실행에서만 닿습니다. |
| R13 | 닫음 | 조회는 기본 목록 파일을 만들지 않습니다. |
| R14 | 표시 유지 | 이미 고지한 한계입니다. |
| R15, R18 | 닫음 | 표시를 끄면 요청을 취소하고 받은 그림을 버립니다. |
| R16 | 닫음 | 저장한 사진은 저장할 때의 답을 따릅니다. |
| R17 | 표시 유지 | 예전 로컬 실행에서만 만들 수 있는 예제입니다. |

실제 서버 브라우저 시험의 방향 관련 여섯 실패는 시험 자료를 고쳐 없앴습니다. 합성 평가도 실제 평가와 같은 기록(`readUpright`, 점수 확인서, 모델 파일)을 가집니다.

## 2차 지적 재판정

| 번호 | 판정 | 범위 |
| --- | --- | --- |
| X1 | 닫힘 | 계산을 시작한 뒤 첫 판정을 저장하거나 권한을 회수하면 서버가 PNG를 보내기 직전에 다시 검사합니다. 사진 파일 교체는 X4에서 다룹니다. |
| X2 | 부분 해결 | 첫 사람 예외 및 새 한 장 판정 허용은 결정대로 평가했습니다. 정상 색인에서는 가리고 새 제출은 기록합니다. 화소 식별값이 없는 복원 기록은 R6에 해당합니다. |
| X3 | 부분 해결 | 검사 기록은 모델과 연결됩니다. 평가와 한 장 판정에서 다른 모델의 지도가 나옵니다(R3·R4). |
| X4 | 부분 해결 | 요청 전 교체는 거절하지만 도중 교체와 복원 뒤의 사진 캐시는 R1·R2에 해당합니다. |
| X5 | 열림 | 검토 버전에서 크기와 시각을 맞춘 교체가 통합니다. 실행 중 재개방은 R7에 해당합니다. |
| X6 | 닫힘 | 확인 완료 뒤 같은 주소를 다시 열면 새로 묻습니다. 계속 열어 둔 다른 탭의 즉시 동기화는 검증하지 않았습니다. |
| X7 | 부분 해결 | 구독 해제는 취소됩니다. 같은 행에서 스위치만 끄면 요청이 남습니다(R18). |
| X8 | 닫힘 | 상태와 그림 전송에 각각 시간 제한이 있습니다. |
| X9 | 닫힘 | 갱신 실패가 확정되면 상태와 그림을 함께 숨깁니다. 갱신 중은 X11에 포함합니다. |
| X10 | 부분 해결 | 지도 조회는 설정을 쓰지 않습니다. 예전 목록 조회는 여전히 기본 파일을 만듭니다(R13). 열기 때 초기화는 별건입니다(R14). |
| X11 | 부분 해결 | 판정 번호가 바뀌면 새로 묻습니다. 중복 행의 번호가 그대로면 이전 그림이 다시 나옵니다(R15). |

## 근거 지도

- **R1 · 중대 · 응답 직전의 원본 교체**. `test_replace_photo_while_encoding`에서 PNG를 만들 때 64×64 사진을 80×32로 교체합니다. 해당 응답은 성공하고 바로 다음 요청에만 `photo_changed`가 나옵니다. `backend/api/v2/explanations.py:357-364,394-399`에서 두 번째 검사도 처음 읽은 바이트를 사용합니다.
- **R2 · 중대 · 복원 후 다른 사진 위에 겹치는 지도**. `test_photo_cache_after_restore`는 교체한 80×32 사진을 표시하고 원본을 복원합니다. 교체 중에는 지도를 거절하지만 복원한 뒤에는 정사각형 지도와 가로로 긴 사진을 함께 반환합니다. 일반 이미지, 확대용 기본 그림, 첫 타일 모두 해당합니다. `backend/api/v2/inspection.py:2050-2053`, `backend/api/v2/photo_tiles.py:123-130,190-191,226-227`은 사진 내용이 바뀌어도 같은 키를 사용합니다. 브라우저 캐시 없이 서버 응답에서 확인했습니다.
- **R3 · 중대 · 평가 후 모델 교체**. `test_evaluation_model_is_bound`에서 방향을 적용한 평가 결과를 그대로 두고 같은 번호에 다른 사분면을 보는 그래프를 저장하면 같은 평가 주소에서 HTTP 200으로 다른 PNG를 반환합니다. `backend/api/v2/explanations.py:296-313,372-378`은 원본 해시와 열람 조건은 대조하지만 평가 당시 모델 파일과 대조하지 않습니다. `208-215`의 캐시 키는 지금 읽은 모델과 일치하는 그림을 찾습니다.
- **R4 · 중대 · 한 장 판정 직후 모델 또는 검사 영역 변경**. `test_single_preview_uses_predicted_input`에서 실제 점수 계산 직후 다른 그래프를 저장하거나 왼쪽 절반만 보는 가림 영역을 지정합니다. 판정 답은 같은데 색을 입힌 미리 보기가 달라집니다. `backend/api/v2/routes.py:2999-3008,3034-3035`, `backend/api/v2/explanations.py:469-480`에서 미리 보기는 모델과 영역을 새로 읽습니다. 두 변경은 각각 독립적으로 재현했습니다.
- **R5 · 경미 · 한 장 판정의 처리 시간에 포함된 그림 생성 시간** `test_display_time_is_not_inference_time`은 점수 계산을 그대로 두고 미리 보기 동안에만 시험 시계를 2초 옮깁니다. `backend/api/v2/routes.py:2998-3021`의 `processingMs`는 0에서 2,000으로 늘어납니다. 요청자가 받는 전체 처리 시간입니다. 다른 사람에게 이 시간이 저장·공개되거나 재검 노출 시간이 달라진 근거는 없습니다.
- **R6 · 중대 · 화소 식별값이 없는 첫 판정**. `test_pending_without_indexed_pixels_after_rebuild`는 첫 판정이 있는 행에서 `pixels`만 빠진 복원 상태를 만들고 전체 색인을 다시 만듭니다. 그 행 자체는 다른 사람에게 계속 가려집니다. 같은 파일의 중복 검사 행과 평가, 한 장 판정의 기존 주소는 이 조건을 놓쳐 세 곳에서 모두 HTTP 200이 나왔습니다. `backend/api/v2/carried.py:314-327`은 식별값이 비어 있는 채로 색인에 넣고 `backend/api/v2/explanation_access.py:113-125,160-164`는 검사 기록을 화소 값으로만 찾습니다. 동일 파일의 해시가 기록에 남아 있습니다(`backend/api/v2/decision_records.py:319-325,362`). 모든 구버전 검사가 이 상태라는 뜻은 아닙니다.
- **R7 · 경미 · 같은 초에 가속 실행을 다시 열 때 다른 그래프를 실행합니다.** `test_reopen_acceleration_same_second`에서 동등성 기록이 있는 그래프로 한 번 실행하고 가속 실행만 닫습니다. 같은 초 안에 그래프를 바꾼 뒤 같은 입력으로 실행하면 다른 출력이 나옵니다. `backend/engine/inspection_session.py:315-339,361-376,382-385`는 적용 기록의 파일 정보와 정수 초만으로 확인 결과를 재사용하고 다시 열 때 그래프를 대조하지 않습니다. 가속 제공자는 CPU 대역으로 실행했습니다. 가속을 다시 열 때 다른 모델로 판정되는 것까지 확인했습니다. 이 절차에서 별도 지도를 조회하지 않았으므로 지도까지 다르다고 단정하지 않습니다.
- **R15 · 중대 · 가림 응답이 오기 전의 이전 그림**. 다른 행의 첫 판정으로 이 행도 가려져야 하지만 이 행의 번호는 그대로입니다. 같은 행에서 지도를 껐다 켜면 새 요청이 끝나기 전 이전 PNG가 표시됩니다. `second_check` 응답이 오면 그제야 사라집니다. `web/src/components/HeatmapOverlay.tsx:150-162`의 구독이 남아 있고, `web/src/screens/inspection/ReviewMode.tsx:396-399`가 대기 중인 이전 성공 응답도 사용합니다.
- **R16 · 중대 · 종류 분류로 바꾼 프로젝트의 과거 양품 답**. `test_frozen_good_answer_can_coexist_with_sorting`에서 양품 이름표를 해제하면 프로젝트는 종류 분류이고, 저장한 오판정 사진은 여전히 `answeredGood=true`입니다. `web/src/screens/result/ReviewView.tsx:106-108,295-296,559-566,629`, `web/src/domain/explanation.ts:15-16`에서 종류 분류 조건을 먼저 적용하므로 크게 보기는 기본으로 켜지고 목록에서도 제외되지 않습니다. 현재 이름표로 검사하는 새 사진과 구분해야 합니다.
- **R18 · 경미 · 표시를 꺼도 남는 요청** 같은 행에서 표시를 꺼도 구독자는 남습니다. 진행 중인 요청은 취소 신호를 받지 않습니다. `web/src/components/HeatmapOverlay.tsx:150-161`, `web/src/api/http/explanationHttp.ts:66-80`의 직렬 처리 때문에 다음 사진이 기다릴 수 있습니다. 화면을 떠나 구독 자체를 끊는 경우와 다릅니다.

## 설치된 프로젝트의 평가

`test_upgrade_does_not_present_old_counts_as_current`의 입력은 시험 사진 34장 중 불량 31장, 저장된 오판정 0장, 방향이 다른 사진 2장입니다. 일반 업그레이드에서는 자동 합격 기준이 보류되고 결과 화면에 방향이 다른 장수와 다시 평가 단추가 나옵니다(`backend/api/v2/designation.py:915-922`, `web/src/screens/result/ResultScreen.tsx:218-230`). 다시 평가를 완료하면 안내는 사라집니다. 별도로 저장된 재평가가 있는 모델에서는 기존 기준이 계속 자동 합격을 막습니다. 다시 평가한 뒤 자동 합격까지 열어야 하는지는 별도 정책 결정입니다. 아래 문제는 원래 수치를 기록으로 보존하는 행위와 구분했습니다.

- **R8 · 중대 · 복원한 평가 사진의 내용 확인 누락**. `test_unrelated_frozen_file_at_upgrade`에서 돌아간 원본은 그대로 두고 학습용 사본 한 장만 정상 방향의 다른 사진으로 바꿉니다. `backend/api/v2/evaluation_orientation.py:139-161,172-181`은 첫 번째로 읽을 수 있는 파일의 머리 정보만 확인해 정상으로 기록합니다. 가림이 없는 사진인데도 원본 해시와 대조하지 않습니다. `stored_evaluation` 기준이 열립니다. 이 시험은 기준을 확인했고 실제 생산 사진이 합격한 것은 아닙니다.
- **R9 · 중대 · 구버전 캐시에 방향 확인 표시 부여**. `test_cached_stored_orientation_does_not_gain_a_receipt`는 구형 분류 엔진에서 입력 폴더와 체크포인트가 그대로인 버전 2 캐시를 준비합니다. 방향 정보가 있는 사진을 재평가하지 않고 `readUpright=true`로 저장합니다. `backend/api/routes_evaluation.py:79,1233-1262`의 캐시 버전은 방향 변경 전과 같고 `backend/api/v2/routes.py:2607-2637`은 기존 캐시와 새 계산을 구분하지 않습니다. 파일 위치 탐색과 장치 선택만 대역으로 두고 실제 캐시 판독과 기록을 거쳤습니다. 모델 파일은 캐시 대조용 빈 파일입니다. 재계산으로 넘어가는 경우를 따로 감지하며 실제 모델 추론은 실행하지 않았습니다. 기록 후 기준은 `stored_evaluation`입니다.
- **R10 · 중대 · 방향이 다른 평가를 지금의 판단 근거로 집계**. 자동 합격은 보류되지만 다음 네 곳의 사용자는 그 이유를 알 수 없거나 과거 수치를 현재의 예측으로 받습니다.

| 시험 분기 | 관찰 | 근거 |
| --- | --- | --- |
| designation | 불량 비교 자료가 없을 때와 달리 불량 31장, 놓친 불량 0장으로 집계해 사유와 경고가 모두 빠집니다. 지정 미리 보기까지 확인했습니다. | `backend/api/v2/designation.py:545-574,679-692,707-715` |
| forecast | 재검량 예측의 저장 기준은 미충족인데 과거 34장으로 하루 예상량을 냅니다. | `backend/api/v2/routing_forecast.py:247-258,279-301` |
| report | 보고서 첫 표에서 방향에 관한 설명 없이 놓친 불량 0장으로 집계합니다. | `backend/api/v2/report_tables.py:221-247,411-433,456-474` |
| charts | 기준 미리 보기에서 자동 합격 보류를 알리지만 101개 기준에 구버전 시험 결과를 적용하고 방향 상태를 전달하지 않습니다. 이 사례의 검증 사진은 정상 방향입니다. | `backend/api/v2/evaluation_charts.py:166-176,192-205,304-322` |

운영 추이는 검사·라인 판정 기록을 집계합니다(`backend/api/v2/operation_trends.py:465-498`). `test_trends_do_not_turn_evaluation_into_inspections`에서는 저장 평가만 있는 프로젝트의 추이가 비어 있습니다. 과거에 실제로 확정된 검사 이력의 소급 변경을 요구하지 않았습니다.

## 사진 방향과 저장된 좌표

- **R11 · 경미 · 구형 작은 사진**. 방향 6을 붙인 48×96 원본은 96×48로 보여야 합니다. `test_original_thumbnail_is_upright`에서 `backend/api/routes_dataset.py:1382-1389,1465-1472`가 방향을 적용하지 않고 JPEG로 저장합니다. 보고서 작은 사진은 `backend/api/v2/report_tables.py:52-65`에서 바로 세웁니다.
- **R12 · 중대 · 내보낸 박스와 구형 검출 학습 입력**. `test_saved_box_reaches_the_same_defect`는 방향 6 사진에서 화면에 저장한 검은 결함의 박스를 COCO로 내보내고 같은 원본 파일을 연결합니다. `backend/api/v2/label_export.py:80-90,106-116`의 좌표는 바로 세운 사진 기준입니다. `backend/engine/dataset_loaders.py:341-369,700-706,740-764`는 저장된 방향으로 읽고 박스 좌표를 그대로 적용합니다. 이에 따라 검은 결함과 박스가 떨어집니다. 구형 학습기로 원본과 좌표를 함께 넘길 때의 문제입니다. 현재 검출 학습 전용 사본은 방향을 바로잡습니다(`backend/api/v2/detection.py:236-241`). 외부 주석과 함께 방향이 있는 사진을 새로 가져오는 경로는 거절합니다(`backend/api/v2/label_exchange.py:711-720`).
- **R17 · 중대 · 구형 내보내기 예제의 방향 차이**. `test_exported_client_reads_the_same_defect`에서 XMP에 방향 6을 저장한 PNG를 사용합니다. 구형 분류 학습 입력은 바로 세워 검은 부분을 보지만, 실제 생성된 예제의 전처리 결과에서는 같은 위치가 밝습니다. 해당 영역이 어두우면 불량이라는 시험 규칙의 답이 달라집니다. `backend/engine/exporter.py:371-405`의 이미지 읽기와 `backend/engine/dataset_loaders.py:366-369,577`의 차이입니다. 현재 패키지의 일반 분류 예제는 `backend/api/v2/package_example.py:115-124`에서 방향을 적용합니다.

## 라벨 세트 파일이 없는 경우

- **R13 · 경미 · 예전 목록 조회에서 기본 목록 생성**. `test_legacy_list_is_read_only`는 예전 프로젝트 화면에서 두 번째 묶음을 선택하고 파일을 누락시킨 뒤 목록을 조회합니다. `backend/api/routes_project.py:504-516,595-598`이 이미 선택한 프로젝트를 사용하면서 `backend/engine/project_labelsets.py:52-66`을 생성 가능 상태로 호출합니다. HTTP 200과 함께 기본 목록이 생기면 다음 읽기에서 누락 상태를 감지하기 어렵습니다.
- **R14 · 경미 · 불완전한 프로젝트를 열 때의 선택 초기화** `test_load_partial_registry_keeps_selection`에서 지도 조회는 409를 반환하지만 시작·열기 때 쓰는 로더를 호출하면 `project.json`의 주석 폴더가 기본값으로 바뀝니다(`backend/api/routes_project.py:246-255,283-289`). 기존 묶음의 이름·선택·복사 출처는 목록과 함께 사라지며, 별도 폴더의 주석 파일은 그대로 남습니다. 이미 고지된 한계입니다.

- `cdf2ff504`의 `backend/api/routes_project.py:195-198`은 기본 주석 폴더와 프로젝트 파일을 만듭니다. 별도 묶음 기능은 그 뒤 `4367f8ba0`에 들어왔습니다. 그래서 구버전 기본 묶음 프로젝트나 그 백업에는 원래 목록 파일이 없을 수 있습니다.
- 현재 일반 생성은 목록을 먼저 저장합니다(`backend/api/routes_project.py:477-478`, `backend/api/v2/routes.py:392-393`). 새 묶음을 만들고 선택할 때 임시 파일을 쓴 다음 기존 목록을 교체합니다(`backend/engine/project_labelsets.py:20-32,101,110-118`). 프로젝트 백업은 파일 목록을 순회합니다(`backend/engine/project_archive.py:177-205`). 정상 선택이나 완전한 백업이 비기본 묶음의 목록만 없애는 경로는 찾지 못했습니다. 부분 복원이나 수동 누락은 별도 조건입니다.

## 확인 범위와 한계

- 폴더 검사와 실시간 감시는 모델을 여는 시점이 다르지만 보관한 바이트를 같은 판정 함수로 넘깁니다(`backend/api/v2/inspection.py:619-642,677-693`). 라인도 같은 함수를 거치며 보관 사진을 바로 세워 보여 줍니다(`backend/api/v2/line_inference.py:194,956`). 한 장 판정과 공통인 함수가 검사 영역을 적용하고 일반 분류에서 사진 방향을 적용합니다(`backend/api/v2/routes.py:2999,3034-3035,3071-3074`). 좌우·상하 반전과 대각선 반전 네 가지에 대해 합성 검사 지도도 대조했습니다. 기존에 그린 분할 마스크나 영역이 이번 변경으로 잘못 돌아간 현행 경로는 확인하지 못했습니다. R12는 구형 학습기와의 좌표 호환 문제입니다.
- `backend/api/v2/explanations.py:355-364,394-399`에서 검사 당시 모델 기록이 없는 경우에는 새 지도가 나오지 않습니다. 이전 검사에는 재검사가 필요하다는 제한이 맞습니다. 서버의 권한 재검사와 화면에 이미 받은 그림의 수명은 별개입니다. 지도를 본 사람을 따로 기록하거나 그 사람이 두 번째 확인자가 되는 것을 막지는 않습니다. 새 한 장 제출을 기록하는 예외와 다시 만들 수 있는 그림 캐시를 제외하고 정상 지도 조회가 판정 기록이나 다른 사람의 검토 시간을 바꾼 사례는 찾지 못했습니다.

- `59317d6bf`의 첫 시험 대역은 폴더가 없는 프로젝트에서 방향 확인을 통과하도록 지정합니다. `backend/tests/test_quality_review_share.py:96`에서 다른 모델의 운영 근거를 섞지 않는 조건은 그대로입니다. 실제 폴더에서 방향 판정과 운영 정책의 결합은 별도 업그레이드 시험으로 검증합니다. 두 번째 대역은 `backend/tests/test_training_inventory_parity.py:86`에서 새 키워드 인자를 받습니다. 읽지 못한 학습 입력의 권한 오류를 밖으로 전달하는 조건은 유지합니다. 대역 자체는 올바른 방향 인자를 넘기는지 검증하지 않습니다.
- 실제 카메라, 실물 라인, 가속 장치, 현장 정확도, 운영 데이터, 사용자 행동과 시선은 측정하지 않았습니다. 파일 교체는 격리된 시험 폴더에서 재현했습니다. 모델 번호를 제품 화면에서 재사용할 수 있다는 뜻은 아닙니다.

## 실행 기록

시험 커밋은 `50501d6f91d9b918f377dfa9ddd0158cade5ec69`입니다. 개발 서버의 CPU로 실행했습니다. 로컬의 가벼운 시험은 자리를 얻지 못해 종료 코드 75로 끝났으며 실행된 시험은 없습니다.

- 전체 백엔드 시험은 자리를 기다리던 명령을 중단해 실행하지 않았습니다. 지시에 따라 변경 모듈을 참조하는 시험을 별도로 실행했습니다. 작성자가 `13c245281`에서 기록한 통과 10,231건, 예상 실패 31건, 건너뜀 64건, 실패 2건은 재현한 수치가 아닙니다. 그때 실패한 두 시험은 `backend/tests/test_quality_review_share.py::test_live_operating_evidence_is_scoped_to_requested_model`, `backend/tests/test_training_inventory_parity.py::test_unreadable_eligible_image_does_not_silently_disappear`입니다.
- 재현 시험 초안은 통과 8건, 예상 실패 23건, 건너뜀 0건, 실패 1건이었습니다. `backend/tests/test_crosscheck_explain_round3_2026_12_22.py::test_saved_box_reaches_the_same_defect`의 합성 사진 정보에 필수 필드 `label`을 빠뜨렸습니다. 이를 추가한 뒤 파일 전체를 다시 실행했습니다.
- X5는 `d1eefd12f`에서 바뀐 해시 함수만 시험 프로세스에 적용해 따로 대조했습니다. `backend/tests/test_crosscheck_explain_round2_2026_12_22.py::test_acceleration_rechecks_the_graph`는 예상 실패 표시를 무시하고 통과했습니다. 같은 변경을 둔 채 R7은 여전히 출력이 `[1, 0]`에서 `[0, 0]`으로 바뀌어 예상 실패했습니다. 두 브랜치 전체를 병합하지 않았습니다.
- 회귀 범위는 `b7b1ccc33..59317d6bf`에서 바뀐 백엔드 제품 모듈 22개의 파일 이름에서 확장자를 뺀 단어를 본문에 포함한 `backend/tests/test_*.py`와 변경된 시험, `test_v2_explanations.py`의 합집합입니다. 3차 시험을 따로 실행하고 기존 363개 파일을 네 묶음으로 나눴습니다.

| 시험 | 통과 | 예상 실패 | 건너뜀 | 일반 실패 |
| --- | ---: | ---: | ---: | ---: |
| 3차 백엔드 재현 | 8 | 24 | 0 | 0 |
| 3차 웹 단위 시험 단독 | 1 | 3 | 0 | 0 |
| 처리량 변경 대조 X5·R7 | 1 | 1 | 0 | 0 |
| 백엔드 회귀 363개 파일 첫 실행 | 7,489 | 29 | 34 | 5 |
| 웹 단위 시험 205개 파일 전체 | 2,035 | 3 | 0 | 0 |
| 모의 브라우저 10개 파일, 재시도 통과 1건 포함 | 70 | 0 | 0 | 0 |
| 실제 서버 브라우저 9개 파일 첫 실행 | 22 | 0 | 0 | 11 |

웹 단위 시험에는 3차 화면 시험이 포함됩니다. 3건은 백엔드의 화면 검증과 같은 문제이므로 더하지 않습니다. 웹 타입 검사에서 오류가 없었으며 추가한 웹 시험 파일의 문법·서식 검사를 통과했습니다.

백엔드 회귀 첫 실행에는 아래 파일들이 포함됩니다. 아래 표의 건너뜀과 일반 실패는 모두 0입니다. 2차 시험의 예상 실패는 결정에 따라 허용한 `test_pending_same_photo[resubmit]`과 이 브랜치에 남은 `test_acceleration_rechecks_the_graph`입니다.

| 파일 | 통과 | 예상 실패 |
| --- | ---: | ---: |
| `test_crosscheck_explain_2026_12_20.py` | 24 | 0 |
| `test_crosscheck_explain_round2_2026_12_22.py` | 24 | 2 |
| `test_review_claude_explain_2026_12_22.py` | 21 | 0 |
| `test_v2_explanations.py` | 14 | 0 |
| `test_explanation_access_2026_12_22.py` | 15 | 0 |
| `test_upright_everywhere_2026_12_22.py` | 13 | 0 |
| `test_evaluation_orientation_2026_12_22.py` | 48 | 0 |
| `test_v2_evaluation_charts.py` | 20 | 0 |
| `test_missed_count_surfaces.py` | 14 | 0 |
| `test_operating_model.py` | 92 | 0 |
| `test_polish_safety.py` | 14 | 0 |
| `test_quality_review_share.py` | 9 | 0 |
| `test_training_inventory_parity.py` | 6 | 0 |

첫 실행의 실패 5건 모두 `backend/tests/test_api_v2.py:91`에서 학습 작업을 기다리다 시간이 초과됐습니다. 이 결과는 제품 결함으로 집계하지 않았습니다.

- `backend/tests/test_crosscheck_paths.py::test_real_model_passes_nothing_by_itself_and_repeats_only_a_standing_decision[detection-boxes-True]` 901초
- `backend/tests/test_crosscheck_paths.py::test_real_model_passes_nothing_by_itself_and_repeats_only_a_standing_decision[segmentation-masks-True]` 686초
- `backend/tests/test_automatic_training.py::test_budget_from_training_endpoint[4]` 2,278초
- `backend/tests/test_automatic_training.py::test_segmentation_compares_real_masks_with_training_only_paste` 1,200초
- `backend/tests/test_api_v2_segmentation.py::test_engine_journey` 180초

모의 브라우저 시험은 `copy-result`, `crosscheck-explain-2026-12-20`, `crosscheck-review-guard`, `evaluation-charts`, `explanation`, `result-decision`, `review-dwell`, `review-state`, `review-steady`, `review-volume`을 실행했습니다. 69건은 바로 통과했습니다. `e2e/review-state.spec.ts:86`의 `학습이 장치를 기다리면 이유를 말하고 관리자에게 서버 GPU로 가는 길을 준다`는 첫 시도에서 링크를 5초 안에 찾지 못했고 재시도에서 통과했습니다.

실제 서버에 연결한 브라우저 시험에서는 `explanation`, `line-review`, `operation-review-order`, `operation-reentry`, `result-correction`이 통과했습니다. 근거 지도를 켜고 꺼도 검사 기록은 같았습니다. 나머지 네 파일에서 다음 11건이 각 한 번의 재시도 후에도 실패했습니다.

### 방향 확인 기록이 없는 분류 평가 6건

- `e2e-http/evaluation-charts.spec.ts:51`의 `분류: 서버가 계산한 분포·놓친 불량을 보여 주고, 엄격한 기준만 서버에 저장하며, 혼동 행렬 칸이 실제 사진을 연다`에서 61행의 `adjustable`이 거짓입니다.
- `e2e-http/evaluation-charts.spec.ts:288`의 `두 모델의 판정이 모두 같아도 오분류한 불량을 열고 전체 사진으로 돌아간다`에서 305행의 비교 경고가 5초 뒤에도 2개가 아닌 0개였습니다.
- `e2e-http/evaluation-figures.spec.ts:91`의 다음 네 경우는 모두 238행에서 운영 현황의 `passCriterion.facts`가 `null`이었습니다.
  - `저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (binary, light)`
  - `저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (binary, dark)`
  - `저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (classes, light)`
  - `저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (classes, dark)`

`web/e2e-http/evaluation_charts_fixture.py:72-83,107-124`와 `web/e2e-http/evaluation_fixture.py:94-115`는 비어 있는 모델 파일과 합성 점수·평가를 실행 중에 만들며, 바로 세워 읽었다는 기록이나 시작 시 확인 결과가 없습니다. 따라서 `backend/api/v2/evaluation_orientation.py:75-97`에서 이 평가를 쓸 수 없습니다. 기준 변경이 잠기고(`backend/api/v2/evaluation_charts.py:166-190,220-223`) 운영 현황의 자동 합격 근거가 없는 것은 새 규칙에 맞습니다. 두 모델 비교도 기존 점수를 다시 쓰지 못합니다(`backend/api/v2/training_options.py:675-686,904-909`). 이 시험의 빈 모델은 다시 판정할 수 없습니다. 이 여섯 실패가 정상 방향 확인을 마친 프로젝트에서도 생긴다는 증거는 없습니다. 새 평가와 구버전 미확인 평가를 시험 자료에서 구분해야 합니다.

### 재검 화면 5건

`web/e2e-http/site-helpers.ts:271-288`의 학습 대기 중 재시도에서도 600초가 지났습니다. 첫 항목의 첫 시도는 시험 자체의 제한인 900초를 넘겼습니다. 키보드 조작 또는 판정 기록 기능의 결함으로 세지 않았습니다.

- `e2e-http/review-pace.spec.ts:14`의 `사람 속도(1초에 한 장)로 100장을 확정하면 확정 보호에 막히지 않고 100건이 모두 저장된다`
- `e2e-http/review-state.spec.ts:143`의 `이전 판정을 근거가 같으면 이어받고, 사진이 바뀌면 재검토를 요구하며, 다시 판정해야 끝난다`
- `e2e-http/review-state.spec.ts:439`의 `재검 100장이 넘는 검사에서 키보드로 빠르게 확정해도 남은 수가 멈추지 않고, 확정 한 건마다 목록을 다시 읽지 않는다`
- `e2e-http/review-state.spec.ts:576`의 `같은 사진 두 장을 키보드로 연달아 확정하면 이전 근거로 보낸 합격은 거절하고 오늘에서 다시 연다`
- `e2e-http/review-state.spec.ts:727`의 `원래 검사에서 판정이 바뀌거나 같은 사진의 판정이 서로 달라지면, 이어받은 사진이 재검으로 돌아오고 화면이 이유를 말한다`
