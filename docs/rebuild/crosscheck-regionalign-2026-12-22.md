# 가린 영역의 위치 확인 교차 검토

> **이후 결정(2026-12-22):** 위치 확인은 내보내지 않습니다. 가린 곳이 있는 프로젝트에는 자동 합격이 없습니다([설계](ft-regionalign-1-2026-12-22.md)). 아래의 코드 위치와 시험 이름은 검토 당시의 것입니다. 위치 확인에만 해당하는 시험은 지웠고, 나머지는 재검을 기대하도록 고쳤습니다.

**현재 상태로는 병합하지 마십시오.** 합성 사진에서 무늬 없는 부품을 움직여 불량이 가림 아래에 들어갔는데도 시험용 검출 모델을 연결한 라인은 합격으로 답했습니다. 판정과 기록 사이에 위치 확인을 켠 경우에도 합격이 남았습니다. 부품 자체의 정렬 근거가 없으면 재검하고, 기록 직전에 실제로 적용한 기준이 유효한지 확인해야 합니다.

이 문서는 아래 판을 검토한 기록이며 그 뒤의 수정은 반영하지 않습니다. 고친 내용과 남은 한계는 [위치 확인 설계](ft-regionalign-1-2026-12-22.md)에 있습니다. 시험은 이후 기준 상자 규칙에 맞게 고쳤고 예상 실패 표시는 남아 있지 않습니다.

검토 대상은 `0fd552a77738c4f92675ac398647a0655fd91271`입니다. 아래 Python 파일의 기준 폴더는 `backend/api/v2/`입니다. 재현 시험은 `backend/tests/test_crosscheck_regionalign_2026_12_22.py`에 있습니다. 시험 이름에서 공통 접두어 `test_`를 생략했습니다. 웹 시험은 `web/src/screens/data/RegionPosition.crosscheck.test.tsx`입니다. 제품 코드는 변경하지 않았습니다.

## 합격이 남는 경우

- **중대 · 부품 대신 배경을 확인합니다.** `region_position.py:103–122,205–238,249–261`에서 기준을 시험할 때 사진 전체를 함께 옮깁니다. 실제 비교에서는 여덟 방향별로 어디서든 한 조각만 맞으면 근거가 됩니다. 부품과 무관한 지그만으로도 조건을 만족합니다. `defect_hidden_under_mask_can_pass_on_line`은 256×192 사진에서 65×45 부품을 오른쪽 32화소(긴 변의 12.5%, 허용값의 6.25배) 옮깁니다. 반지름 5화소인 검은 점의 중심은 (112,96)에서 (144,96)으로 갑니다. 이동 전에는 점의 유무에 따라 모델 입력이 달라지고, 이동 후에는 두 PNG의 모든 바이트가 같습니다. 제자리에서만 보이는 불량입니다. 검출 결과가 빈 경우 합격하도록 만든 시험용 모델로 라인까지 확인했습니다.
- **중대 · 확인을 켠 후 발행하는 답에 이전 합격이 남습니다.** `enable_before_publication`에서 기존 가림은 그대로 두고, 10% 옮긴 사진의 예측이 끝난 직후 기준 사진만 등록했습니다. `inspection_region.py:258–268,677–685`는 예측할 때 최신 기준을 읽지만 기록할 때에는 영역 모양과 처리 방식만 대조합니다. `inspection.py:683–692,723–733,790–802`와 `line_inference.py:194,420–439`가 그 사이의 변경을 놓칩니다. 한 장 검사도 예측 뒤 영역 변경을 확인하지 않습니다(`routes.py:2989–3001`). 폴더·업로드·감시·라인·한 장에서 각각 1/1건이 합격이었습니다. 모양이 바뀐 경우의 보류와 구분해야 합니다.
- **중대 · 실제 비교한 판과 사진별 기록이 다릅니다.** `reference_changed_during_prediction`에서 1판 기준과 일치하는 사진을 넣고, 모델 실행 중에 같은 모양의 2판 기준으로 바꾸면 2판 때문에 재검되지만 사진에 표시되는 판은 1입니다. `inspection.py:1960–1987`은 접수 당시 설정에서 적용 판을 만듭니다. 감시 묶음 변경 검사도 위치만 바뀐 경우를 구분하지 않습니다(`inspection_region.py:671–675`). 사진별로 실제 사용한 기준과 허용값을 추적할 수 있어야 합니다.

## 확인 실패와 입력 조건

- **중대 · 기준 설정을 읽지 못하면 판정이 끊깁니다.** `position_metadata_read_failure`는 모델이 이미 합격으로 답한 뒤 위치 확인에 필요한 메타데이터 조회만 실패시킵니다. `inspection_region.py:265,291–311`에서 예외 처리는 조회가 끝난 뒤 시작합니다. 한 장 검사에서는 `routes.py:2989,3014–3016`을 통해 예외가 올라갑니다. 폴더와 라인의 상위 예외 처리는 일반 처리 실패로 남길 수 있지만 위치 미확인 사유는 남지 않습니다.
- **중대 · 원본 크기와 형식을 확인하지 않습니다.** `unconfirmed_input`에서 원본 160×128을 320×256, 6400×5120으로 바꾸거나 8비트 회색조로 바꾸거나 90도 돌려 저장하고 방향 정보로 복원했습니다. `region_position.py:60–68,205–208`은 방향을 적용한 축소 회색조만 봅니다. 가로세로 비율이 달라진 사진은 재검하나 실제 이동을 측정하지 못하고도 이탈 사유를 줍니다(**경미**). 해상도가 달라도 비율이 같으면 비교가 가능하다는 설계와 이번 의뢰에서 지정한 보수적 입력 조건을 구분해야 합니다. 회색조와 방향 정보가 있다는 사실 자체가 부품 이동을 증명하지는 않습니다.
- **중대 · 16비트 한 장 검사는 판정이 없습니다.** `16_bit_input`은 16비트 회색조 PNG를 사용합니다. 기존 원본 정책이 모델과 위치 확인 전에 거부합니다(`photo_format.py:33–42`, `original_input.py:48–57`, `routes.py:3006`). 깊이를 임의로 줄여 추론하는 대신, 검사 입력 거부를 재검으로 기록할지 결정해야 합니다. 기존 정책과 이번 요구가 다른 부분입니다.
- **경미 · 같은 기준 사진으로 복구하지 못합니다.** `resave_missing_reference`에서 파일을 지우고 원래 사진을 다시 지정하면 저장은 성공하지만 기준 사진 조회는 계속 409입니다. `inspection_region.py:385–395`에서 파일을 쓰기 전에 기존 설정을 반환합니다. 실제 판정은 계속 미확인 재검입니다.
- **중대 · 영역 밖에서만 발견한 불량 근거의 처리 사유가 사라집니다.** `outside_rejection_reason`에서 가린 곳 안의 높은 점수 상자는 원래 `outside_inspection_region` 재검입니다(`region_geometry.py:215–216`). 위치가 다르면 `inspection_region.py:317–320`이 이 사유를 덮습니다. 판정은 재검으로 유지됩니다. 영역 처리 뒤에도 불합격인 경우는 이 경로에 들어오지 않습니다.

## 평가와 현장 기록

- **중대 · 위치 때문에 보류한 사진을 기준 조정 화면에서 합격으로 예상합니다.** `calibration_does_not_reroute_position_hold`에서 위치 재검을 사람이 양품으로 확인한 뒤, 양품 점수 0.99, 합격 기준 0.9로 자동 합격을 열어 계산합니다. `calibration.py:148–190,252–278,711–719`는 사유를 버리고 점수만으로 1장 중 1장을 합격으로 계산합니다. 실제로 자동 합격을 발행하는 경로와 별개의 예상값입니다.
- **중대 · 현장 이름표 후보의 불일치가 1건에서 0건으로 줄어듭니다.** `field_candidate_disagreement`에서 자동 합격이 보류된 양품 예측을 사람이 불량으로 판정했습니다. 위치 확인을 켜면 모델의 기존 양품 답이 `positionCheck.modelVerdict`에 남아 있지만 `field_learning.py:127–147,249–250,297–307`은 이를 읽지 않아 불일치가 미확인으로 바뀝니다. 시험 사진 재평가의 놓침 수와 별개의 숫자입니다.
- **중대 · 가속 실행 비교에서 완화 경고가 사라집니다.** `acceleration_warning_survives_position_hold`는 같은 양품 점수에 대해 한쪽은 합격 보류, 다른 쪽은 합격인 답 두 개를 비교합니다. 두 쪽 모두 위치 재검을 거치면 `inspection_region.py:317,327–332`가 양쪽을 모두 기준점에서의 합격으로 복원합니다. `acceleration.py:583–598`의 완화 경고가 1건에서 0건이 됩니다. 비교 함수에 두 답을 직접 넣어 검증했습니다. 실제 장치에서 이 차이가 생기는 빈도는 측정하지 않았습니다.
- **중대 · 모델 비교가 파일이 사라지기 전의 합격을 재사용합니다.** `cached_pass_with_unreadable_reference`에서 같은 비교를 재요청하면 재검 0장, 새로 계산하면 1장입니다. `training_options.py:675–692`의 저장 키는 파일 이름과 허용값을 쓰고 현재 파일을 확인하지 않습니다. 유효한 다른 기준 파일로 바꿔 저장한 경우는 키가 바뀝니다.
- **중대 · 한 평가 안에 서로 다른 기준이 섞입니다.** `mixed_evaluation`은 같은 사진 두 장 중 첫 장 직후 기준을 바꿉니다. `training_options.py:964–974,1000,1022–1023`은 처음 읽은 기준으로 합계를 남기며, 개별 예측은 최신 기준을 읽습니다. 처음 기준으로는 2장 모두 재검이어야 하지만 1장만 위치 재검으로 기록됐습니다. 모델 놓침은 2장 그대로였습니다. `routes.py:3611–3624,3690–3700`의 판 검증은 호출자가 예상 판을 보낸 경우에만 이를 막습니다.
- **중대 · 모델 비교에서 실제 수행한 위치 확인이 미측정으로 나옵니다.** `comparison_position_review`에서 불량 1장에 놓침 1장과 재검 1장이 남지만 위치 재검 수가 빠집니다. 학습 자료는 `inspectionRegionApplied`를 갖습니다(`model_manifests.py:96–101,166–175`). 비교 키와 판정은 현재 영역까지 조회하지만 집계는 `inspectionRegion`만 읽습니다(`training_options.py:646,675,964,1022–1023`).
- **경미 · 추가 재검과 위치 사유가 붙은 재검을 섞습니다.** `no_extra_review_when_already_uncertain`에서 원래도 재검인 낮은 점수 한 장의 추가 재검은 0장이지만 위치 재검은 1장입니다. `training_options.py:1000`은 원래 판정과 무관하게 셉니다. `web/src/messages.region.ts:102–105`는 증가량을 알려 준다고 안내합니다. 사유별 건수와 증가량의 정의를 나누어야 합니다.

## 화면과 설명서

- **중대 · 설정 화면이 이전 판으로 작동 중이라고 표시합니다.** 다른 편집자가 기준 없이 저장하고 현재 화면에서 새로 읽기가 실패하면 이전 데이터와 오류가 함께 남습니다. `web/src/screens/data/RegionCard.tsx:13–15,29–36`은 오류를 확인하지 않습니다. 검사 시작 화면은 오류를 구별합니다(`web/src/screens/inspection/InspectionRegionNotice.tsx:39–53`).
- **중대 · 다른 판에서 측정한 일치를 보여 줍니다.** 영역 1판을 연 채 2판의 허용값 5%로 계산한 응답을 받으면 1판 2% 밑에 일치라고 표시합니다. `web/src/screens/data/RegionPosition.tsx:132–142`는 요청 당시 판을 캐시 키에 넣고 응답의 판과 대조하지 않습니다. `web/src/api/http/regionHttp.ts:18–23` 및 `inspection_region.py:1068–1079,1084–1106`에서 위치 조회는 최신 판을 쓰며 기준 PNG도 주소에 붙인 판을 검사하지 않습니다.
- **중대 · 허용값을 넘으면 재검한다는 문장이 측정 범위를 넘습니다.** `web/src/messages.region.ts:68–69,79,126` 및 `docs/manual/glossary.md:34`에 놓칠 수 있는 조건이 없습니다. 기존 자료에서도 2% 허용값을 조금 넘긴 이동 48장 중 20장이 통과합니다. `docs/manual/quality.md:434–446`은 한계를 적었으나 1.25배 초과를 모두 찾았다는 수치는 사용한 합성 장면에 한정됩니다. `scripts/rebuild/measure_region_position.py:102–121`의 이동 사진은 모두 불량을 넣지 않고 생성합니다. 가림 아래에 불량이 들어간 뒤의 합격 방지율로 읽을 수 없습니다.
- **중대 · 학습 당시 평가에 위치 확인을 적용했다고 표기합니다.** `training_report`에서 학습 시 저장한 영역에 기준만 있으면 `report_cover.py:569–586`과 `report_tables.py:328–345`가 학습 당시 영역에 ‘위치 확인 적용’을 붙입니다. 학습 사진은 `inspection_region.py:829–851`에서 가림만 처리하고 학습 시 평가는 위치 확인을 거치지 않습니다.
- **경미 · 종류 분류용 묶음은 위치 확인 제외 안내가 없습니다.** `sorting_package`에서 가림 적용은 설명하지만 `packages.py:163–171`의 경고 조건이 종류 분류를 제외합니다. 종류 분류에는 합격 판정이 없으며 나머지 검사 모델의 안내는 구분되어 있습니다.

## 기록과 보관 범위

- `inspection_region.py:335–349,380–397,1012–1023`은 256화소 회색조 PNG를 내용별로 두고 사진 번호, 이름, 허용값, 파일 식별자를 저장합니다. 가리기 전 사진이므로 가린 곳도 보입니다. 과거 기준 파일을 바꾸거나 기능을 끌 때 삭제하는 처리는 없습니다. 읽기 권한이 있으면 현재 PNG를 볼 수 있습니다. 응답에 `private, no-store`가 있습니다(`inspection_region.py:45–57,1063–1080`).
- 프로젝트 백업은 `backend/engine/project_archive.py:39–59,182–211,238–244`, 팀 백업은 `backend/team_restore.py:699–766`에서 하위 파일을 포함합니다. 기존 백업은 프로젝트 삭제와 별개입니다. 이름표 내보내기(`label_export.py:71–124`)와 모델 묶음(`packages.py:376–380,404–435`, `inspection_region.py:725–741`)의 파일 구성에 기준 PNG는 없습니다. 학습 입력 기록에는 기준 메타데이터가 포함됩니다(`model_manifests.py:96–101`).
- 도우미의 영역 읽기 도구는 있으나 사진 비교 및 기준 PNG 조회는 제외됩니다(`inspection_region.py:47–57,950–956`, `backend/assistant/runtime.py:149,551–590`). 비교 실패 로그에는 예외와 파일 경로가 남을 수 있습니다. 사진 바이트를 로그에 쓰는 코드는 발견하지 못했습니다(`inspection_region.py:291–298`).
- 사진 삭제 시 `routes.py:1590–1596`, `model_manifests.py:236–258`은 학습 자료 등의 참조가 없는 원본을 정리합니다. 프로젝트 삭제 시 `routes.py:716–725`는 전체 폴더를 지우고 완료 여부를 답합니다. `region_position.py:271–283`의 최근 32개 캐시는 메모리에 남을 수 있으나 비교 때 파일을 다시 검증하므로 캐시만으로 삭제된 기준이 되살아나지 않습니다.

## 합성 사진 측정

허용값은 2%입니다. 시험 파일의 `fixture_photo`와 `MASK`를 사용했습니다. 각 장면에서 난수 시드 11–14로 만든 기준 4장 모두 저장 전 이동 시험을 통과했습니다. 각 기준에서 부품만 오른쪽으로 24, 28, 32, 36, 40, 44화소 옮기고 부품에 검은 점을 넣었습니다. 24화소는 검색 반경 26화소 안입니다. 5개 장면의 32화소 사례는 라인 응답까지 검증하고 나머지는 비교 함수의 상태를 측정했습니다.

| 고정 지그 위 부품 | 이동했는데 일치 | 재검 |
| --- | ---: | ---: |
| 무늬 없는 판 | 24/24 | 0/24 |
| 위쪽에 같은 판 한 개 더 고정 | 24/24 | 0/24 |
| 부품과 그림자 동시 이동 | 24/24 | 0/24 |
| 가림막이 일부를 가리는 판 | 24/24 | 0/24 |
| 16화소 간격 반복 구멍 | 24/24 | 0/24 |

반대 방향도 확인했습니다. 부품은 고정하고 매번 배경의 무늬만 새로 그리면 16/16장이 미확인이었습니다. 대비가 낮은 고정 부품 위로 진한 직사각형과 원 그림자만 9–24화소 이동시키면 16/16장이 이탈이었습니다. 좌우 밝기 기울기를 반대로 바꾸고 잡음만 달리한 16장은 재검 0장이었습니다. 세 장면 모두 기준의 자체 시험을 통과했습니다. 과잉 재검을 허용하는 전제에서 현장 작업량을 판단하기 위한 측정입니다. 이 비율을 실제 부품 모집단에 적용할 근거는 없습니다.

## 라인 시간

개발 서버에서 GPU를 쓰지 않고 OpenCV 스레드를 하나로 제한했습니다. 각 조건의 예열 1회를 제외한 5회 중앙값이며 단위는 ms입니다. `scripts/rebuild/measure_region_position.py`의 `plate()`를 크기별로 확대해 RGB로 저장했습니다. 같은 바이트를 세 조건에 번갈아 넣었으며 순서를 매회 뒤집었습니다. 시작 부하는 37.18–38.29였습니다. `line_inference.infer` 호출부터 기록을 마치고 응답할 때까지 잰 시간입니다. 시험용 검출기는 모델 입력의 파일 검증과 RGB 변환까지 수행하고 빈 검출 결과를 반환했습니다. 네트워크 전송과 실제 신경망 계산은 빠져 있습니다. 기준 저장 시간은 제외했습니다.

| 사진 | 형식 | 가림 없음 | 가림만 | 가림과 위치 확인 | 위치 확인 추가분 | 그중 원본 재읽기 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 640×480 | JPEG | 146.9 | 171.2 | 202.2 | 31.0 | 1.2 |
| 640×480 | PNG | 146.0 | 152.5 | 190.5 | 38.0 | 3.2 |
| 1920×1440 | JPEG | 169.6 | 335.7 | 390.2 | 54.5 | 2.9 |
| 1920×1440 | PNG | 216.7 | 345.4 | 395.2 | 49.8 | 35.1 |
| 4096×3072 | JPEG | 242.1 | 948.5 | 1036.6 | 88.1 | 5.8 |
| 4096×3072 | PNG | 555.6 | 1024.0 | 1210.6 | 186.6 | 154.6 |

추가분은 두 중앙값의 차이입니다. 재읽기는 `grey(data)`를 따로 잰 중앙값이라 빼서 비교 함수의 순수 시간으로 해석할 수 없습니다. 원본 재읽기는 피할 수 있습니다. `region_geometry.py:143–151`에서 방향을 바로잡은 원본을 회색으로 칠하기 직전에 작은 회색조를 만들어 `routes.py:3014–3016`을 거쳐 전달하면 됩니다. 이때 큰 원본 전체를 모델 실행 중 보관할 필요가 없습니다. JPEG은 현재 축소 디코딩(`region_position.py:60–68`)과 픽셀 값이 달라질 수 있어 기준 저장과 검사 양쪽에서 경계값을 다시 확인해야 합니다. 재읽기 외에도 가린 PNG의 인코딩과 모델 입력 디코딩이 남습니다.

## 정상 동작과 확인 범위

- 분류·검출·분할·이상 영역에 대해 판정 결과를 직접 넣었습니다. 검사 안에 분명한 불합격 근거가 있으면 기존 사유가 유지되고, 보류된 사진은 일반 합격 후보와 현장 표본 배정에서 빠집니다(`inspection_region.py:301–324`, `inspection.py:754–780,1336–1354`, `field_evidence.py:424–436`, `line_inference.py:234–240,373–389`). 실제 장부의 판정과 자동 합격을 여는 현장 근거는 별도로 보았습니다. 위치 확인 자체가 불합격이나 재검을 합격으로 바꾼 사례는 발견하지 못했습니다.
- `bad_reference_or_failed_measurement`에서 기준 파일 삭제, 중간 절단, 다른 크기의 파일로 교체, 읽기 권한 오류, OpenCV 비교 예외, 거의 전체 가림은 모두 미확인 재검이었습니다. 거의 전체 가림은 저장 전 거부와 이미 저장된 설정으로 판정하는 경우를 구분했습니다. 기준 없는 기존 영역과 명시적 비활성은 원래 판정을 유지했고, 해당 상태를 새로 불러온 화면은 미작동을 알렸습니다.
- 운영 모델 다시 평가에서는 위치 재검 뒤에도 시험 불량의 놓침이 남았습니다(`training_options.py:743–761,1010–1023`). 다른 기준 또는 허용값으로 바꾸면 기존 위치 재검 수가 사라집니다(`inspection_region.py:588–595`). 앞서 설명한 동시 변경, 비교 캐시, 현장 후보 집계는 별개 경로입니다.
- 고객 사진, 외부 자료, 실제 장비, 실제 GPU 가속, 다중 라인 처리량, 전체 회귀 시험은 사용하거나 실행하지 않았습니다. 폴더·사진 등록·감시·라인·한 장의 동시 변경 시험은 검출 모델을 대체하고 설정 변경 시점을 고정했습니다. 모든 작업 유형과 모든 경로의 조합을 실제 학습 모델로 실행하지는 않았습니다. 도우미는 등록 경로와 응답 필터를 검토했고 외부 제공자와 대화하지 않았습니다. 사람이 이미 내린 판정의 승계와 되돌리기는 코드만 추적했습니다. 전체 백업의 생성·복원과 외부로 전달된 사본의 삭제는 시험하지 않았습니다.

## 개발 서버 실행 기록

제품 기준 커밋은 `0fd552a77738c4f92675ac398647a0655fd91271`, 교차 시험 커밋은 `0b50eaf3901d99302fcbfdcd00072233065a2786`입니다. 기존 시험과 측정은 제품 기준 커밋에서 실행했고 새 웹 시험은 커밋 전 같은 파일, 새 백엔드 최종 시험은 교차 시험 커밋을 사용했습니다. 실행 전에 부하와 GPU 사용률을 확인하고 1분 평균 부하가 40을 넘으면 기다렸습니다.

| 실행 범위 | 통과 | 예상 실패 | 건너뜀 | 예상 밖 실패 |
| --- | ---: | ---: | ---: | ---: |
| `test_region_position.py`와 `test_inspection_region.py` | 116 | 0 | 0 | 0 |
| `test_crosscheck_regionalign_2026_12_22.py` | 11 | 29 | 0 | 0 |
| 웹 `RegionPosition.test.tsx`, `api/fake/region.test.ts`, `api/http/adapter.test.ts` | 51 | 0 | 0 | 0 |
| 웹 `RegionPosition.crosscheck.test.tsx` | 0 | 3 | 0 | 0 |
| 브라우저 `e2e-http/region-position.spec.ts` | 2 | 0 | 0 | 0 |
| 임시 합성 장면 및 라인 측정 | 2 | 0 | 0 | 0 |

예상 실패는 현재 구현이 안전 조건을 만족하지 못해 재현된 사례입니다. 새 백엔드 시험은 지정한 예외만 예상 실패로 인정합니다. 수정 후 통과하면 엄격한 예상 실패 표시도 함께 제거해야 합니다. 웹 타입 검사에서는 오류가 출력되지 않았고 새 웹 파일의 서식 및 린트 검사에도 지적이 없었습니다. 브라우저 빌드의 큰 묶음 경고와 웹 단위 시험의 서버 렌더링 경고가 있었습니다.

실행 준비 중 기본 `python` 명령이 없어 프로젝트 지정 인터프리터를 사용했습니다. 첫 백엔드 시도는 통과 7, 예상 실패 20, 건너뜀 0, 실패 4였습니다. 시험 자료에 빠진 이름표 필드를 보완했습니다. 중간 실행에서 감시 시험의 폴더 등록 오류가 예상 실패로 잘못 분류되어 공용 시험 폴더를 사용하도록 고쳤고, 최종 실행에서는 감시 시험도 실제 합격 응답을 확인했습니다. 첫 시도에서 실패한 시험은 다음 네 건입니다.

```text
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_mixed_evaluation
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_comparison_position_review
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_cached_pass_with_unreadable_reference
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_no_extra_review_when_already_uncertain
```

실행한 대기 셸, 패키지 설치, 브라우저 시험 및 임시 웹·백엔드·학습 프로세스, 웹 단위 시험, Python 시험과 측정, 타입·서식·린트 검사가 종료됐습니다. 작업 폴더와 임시 폴더를 작업 디렉터리로 쓰는 잔여 프로세스는 0개였습니다. 별도로 강제 종료한 프로세스는 없습니다. 임시 측정 파일과 진단 파일은 제거했고 `mvr --drop`으로 개발 서버의 작업 사본과 임시 폴더를 정리했습니다.

### 최종 예상 실패 목록

```text
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_16_bit_input
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_acceleration_warning_survives_position_hold
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_cached_pass_with_unreadable_reference
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_calibration_does_not_reroute_position_hold
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_comparison_position_review
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_defect_hidden_under_mask_can_pass_on_line[occluded]
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_defect_hidden_under_mask_can_pass_on_line[pair]
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_defect_hidden_under_mask_can_pass_on_line[plain]
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_defect_hidden_under_mask_can_pass_on_line[repeat]
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_defect_hidden_under_mask_can_pass_on_line[shadow]
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_enable_before_publication[folder]
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_enable_before_publication[line]
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_enable_before_publication[single]
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_enable_before_publication[upload]
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_enable_before_publication[watch]
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_field_candidate_disagreement
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_mixed_evaluation
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_no_extra_review_when_already_uncertain
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_outside_rejection_reason
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_position_metadata_read_failure
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_reference_changed_during_prediction
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_resave_missing_reference
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_sorting_package
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_training_report
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_unconfirmed_input[aspect]
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_unconfirmed_input[double]
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_unconfirmed_input[grey]
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_unconfirmed_input[large]
backend/tests/test_crosscheck_regionalign_2026_12_22.py::test_unconfirmed_input[orientation]
다른 판에서 얻은 일치 결과를 현재 기준 사진의 결과로 표시하지 않는다
현재 영역을 다시 읽지 못하면 이전 판만으로 작동 중이라고 표시하지 않는다
허용값을 넘는 이동을 전부 재검으로 보낸다고 보장하지 않는다
```
