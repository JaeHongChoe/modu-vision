# 가린 영역과 기준 상자 2차 교차 검토

> **이후 결정(2026-12-22):** 위치 확인은 내보내지 않습니다. 가린 곳이 있는 프로젝트에는 자동 합격이 없습니다([설계](ft-regionalign-1-2026-12-22.md)). 아래의 코드 위치와 시험 이름은 검토 당시의 것입니다. 위치 확인에만 해당하는 시험은 지웠고, 나머지는 재검을 기대하도록 고쳤습니다.

**병합하지 마십시오.** 기존 5개 장면은 모두 재검으로 바뀌었습니다. 그러나 다른 구멍을 찾거나 구멍을 중심으로 부품이 확대·회전한 새 합성 장면에서 불량이 완전히 숨은 사진 8장 모두 라인이 합격으로 답했습니다. 프로젝트에 실제로 표시한 10×10화소 불량도 허용값 안에서 사라졌습니다. 기준 변경 뒤 같은 요청 키로 다시 받은 합격 4건과 누락된 16비트 재검 기록도 병합 전에 해결해야 합니다.

검토 대상은 `bc5400b1cfac86a393d1282aa0cea60fc32a7423`입니다. [설계와 1차 측정](ft-regionalign-1-2026-12-22.md), [첫 교차 검토](crosscheck-regionalign-2026-12-22.md), 위치 확인에 관한 결정 1~13과 이를 보완한 가림 규칙 14를 대조했습니다. 아래 Python 구현의 기준 경로는 `backend/api/v2/`입니다. 시험 이름에서는 `test_`를 생략했습니다. 제품 코드는 변경하지 않았습니다.

## 새로 재현한 문제

### 중대 1. 다른 특징을 기준 상자로 인정해 불량이 사라진 사진이 합격합니다

`region_position.py:148–174,186–195`는 원래 자리에서 긴 변의 약 20% 안에 있는 가장 비슷한 상자 하나를 찾습니다. 그 밖에 있는 진짜 특징과 물체 전체의 위치는 확인하지 않습니다. `inspection_region.py:448–457`은 일치하면 합격을 보류하지 않습니다.

`hidden_flaw`는 512×320 회색조 영상에 중심 (112,124), 반지름 10인 구멍을 그리고 44×44 상자를 저장 전 검사에 통과시킵니다. 6×6 결함을 넣은 원본과 뺀 원본을 쌍으로 만들었습니다. 8쌍 모두 제자리에서 모델 입력 PNG가 달랐고, 이동한 뒤에는 **원본이 서로 다른데도 가림 후 PNG는 바이트 단위로 같았습니다.** 빈 검출을 합격으로 보는 시험용 검출기를 붙인 라인에서 재검은 **0/8**이었습니다. 실제 검출기의 정확도를 재는 시험은 아닙니다.

| 시험 인자 | 가려진 경위 | 라인 합격 |
|---|---|---:|
| `neighbor`, `elsewhere` | 120화소 옮겨 진짜 구멍이 검색 범위 밖에 있습니다. 이웃 판 또는 새로 화면에 들어온 다른 구멍이 원래 자리에 보입니다. | 2/2 |
| `partial` | 64화소 옮긴 진짜 구멍의 일부를 가리고 옛 자리에 비슷한 구멍이 보입니다. | 1/1 |
| `reflection` | 옛 자리에 밝고 대비가 낮은 구멍 모양이 남습니다. 반사의 국소 명암 효과만 그렸습니다. | 1/1 |
| `other_type` | 윤곽이 다른 부품에 같은 구멍이 있습니다. | 1/1 |
| `jig` | 고정 지그의 구멍을 부품이라고 확인했습니다. 작성자가 밝힌 오지정 한계입니다. | 1/1 |
| `rotation` | 구멍 둘레로 5° 회전해 떨어진 결함의 세로 위치가 달라집니다. 작성자가 밝힌 한계입니다. | 1/1 |
| `scale` | 원본 해상도는 같고 구멍을 중심으로 부품만 8% 확대했습니다. 상자에서 먼 점이 가림 밑으로 들어갑니다. | 1/1 |

이 중 한 가지라도 허용되는 환경이면 상자 하나의 이동량으로 가림 경계의 위치를 보장할 수 없습니다. 회전·배율을 독립적으로 확인하거나 가림을 줄여 결함이 숨지 않는 범위를 입증할 때까지 해당 합격을 보류해야 합니다.

### 중대 2. 허용값 안에서 실제로 등록한 크기의 불량 전체가 숨습니다

`region_position.py:59–61,155,173`, `inspection_region.py:107–109,644`의 1·2·3·5%는 긴 변에 곱하는 값입니다. 가림 폭이나 이름표의 최소 결함 폭은 반영하지 않습니다. `inspection_region.py:1291–1295`는 저장할 때 현재 겹치는지만 봅니다.

`label_hidden_inside_tolerance`는 기존 시험 `test_inspection_region.py:190–204`와 같은 10×10화소 상자를 1024×640 사진에 실제 등록했습니다. 가림은 x=748부터입니다. 불량은 x=734~743, y=360~369로 저장 허용됐습니다. 오른쪽 18화소(1.758%, 기본 허용 20.48화소) 옮기면 x=752~761이 모두 가림 안에 있습니다. 가림 전후의 입력 차이 소실을 확인했고 라인은 합격이었습니다. 이 수치는 시험 프로젝트의 실제 등록 예입니다. 현장의 최소 불량 크기는 모릅니다. 2%를 유지하라는 결정과 합격 안전 조건이 충돌하므로 최소한 가림 경계 여유를 별도로 검증해야 합니다.

### 중대 3. 비슷한 두 후보의 거리를 허용값만큼 무시합니다

`region_position.py:119–124,165,225`는 두 번째 극대점이 허용 거리보다 멀 때만 후보로 봅니다. `close_twins_at_inspection`은 긴 변 512, 허용값 5%(25.6화소), 폭 16인 상자에서 24화소 떨어진 두 구멍을 일치로 받아들입니다. 두 구멍은 겹치지 않으며 모양과 명암이 같습니다. 64화소 떨어진 두 후보는 미확인 재검입니다. `twins_refused_by_save_motion_probe`에서 24화소 간격은 저장 시 자체 이동 시험으로 거절했지만 `close_twins_at_save`의 12화소 간격은 두 번째 위치의 상관이 0.9723으로 거절 기준 0.8을 넘는데도 저장 검사를 통과했습니다. 명시된 ‘두 후보는 미확인’ 규칙에 거리 예외가 없습니다.

### 중대 4. 같은 키로 다시 요청하면 이전 합격을 돌려줍니다

`line_inference.py:244–264,280–335,487–490,552–591`은 최초 응답과 최신 장부를 읽고 사람의 결정 변경, 양품 기준, 운영 모델 등은 대조합니다. 현재 영역의 식별값과 `positionCheck.key`는 대조하지 않습니다. `resend_after_change`에서 API로 ① 상자 삭제 ② 기준 사진과 상자 변경 ③ 허용값 5%에서 2%로 축소 ④ 전체 사진에 처음 가림 추가를 각각 저장했습니다. 같은 바이트를 새 키로 보내면 4/4 재검인데 이전 키로 다시 보내면 4/4 이전 판정 번호로 합격입니다. 최초 응답 보관과 현재 합격의 재발행은 구분해야 합니다.

### 중대 5. 기준 상자를 없앤 뒤에도 새 복사본이 합격 폴더로 갑니다

`copy_after_anchor_removal`은 사진 등록 검사에서 상자가 일치해 합격한 뒤 상자만 삭제합니다. 같은 원본의 새 예측은 재검입니다. 그 뒤에 실행한 결과 복사에서는 사진 1장이 ‘합격’ 폴더에 담겼습니다. `inspection.py:2530–2542,2620–2637,2648–2664`는 완료한 검사의 저장 판정과 재검토 상태만 봅니다. `inspection.py:2437–2450,2500–2525`의 CSV도 과거 판정을 현재 판정으로 적고 당시의 위치 기준은 담지 않습니다. 과거 기록은 보존하되 새 복사 시점에 현재 기준과 다르다는 경고나 보류가 필요합니다.

### 중대 6. 설정을 읽지 못한 시점에 따라 판정이 사라지거나 합격이 유지됩니다

- `direct_settings_read`에서 첫 설정 조회만 실패하면 `routes.py:3016–3018` → `inspection_region.py:250–267`에서 예외가 나고 답이 없습니다. 1차 시험은 이미 영역을 받은 `finish`에서 시작합니다.
- `single_new_mask_unreadable_at_publication`은 전체 사진의 합격 직후 가림을 추가하고 마지막 조회만 실패시킵니다. `inspection_region.py:533–544`에서 이전 결과에 영역이 없으면 보류하지 않고 합격을 유지합니다.
- `incomplete_settings`는 저장된 위치 정보에서 허용값 하나가 누락된 경우입니다. `inspection_region.py:290–292,441–455`는 비교 예외를 처리한 다음 같은 키를 다시 읽어 `KeyError`로 판정을 잃습니다. 정상 저장 화면에서 생성한 상태는 아니며 손상된 설정에 대한 시험입니다.

### 중대 7. 요청 키가 있는 16비트 원본의 재검 기록이 없습니다

`line_inference.py:545–560,616–644`는 요청 키 예약 전에 원본을 확인합니다. `original_input.py:46–57`의 거절이 발생하면 키가 있고 예약 전이라는 이유로 다시 예외를 내보내 기록 단계로 가지 않습니다. `keyed_depth_http`는 실제 HTTP 응답을, `keyed_deep_input`은 지정한 시험 모델에서 같은 키로 두 번 보낸 결과와 저장소를 확인합니다.

- 라인은 HTTP 422와 `unsupported_depth`, “사진의 밝기 범위를 확인한 뒤 학습과 검사에 같은 기준으로 변환한 8비트 사진을 사용하십시오.”를 받습니다. 판정과 판정 번호가 없습니다. 재전송해도 같습니다.
- 검토자의 결정 기록은 0건으로 남고 재검할 행이나 사진이 없습니다. 요청 키 예약도 0건입니다. 키가 없을 때와 등록·폴더·감시에서는 같은 이유로 재검이 남습니다. 한 장의 422 거절은 결정 6과 맞습니다. 라인 담당 작업에서 고치기로 한 항목입니다.

### 중대 8. 비교할 때 이전 가림의 결과를 쓰고 서로 다른 기준으로 순위를 허용합니다

- `mask_change_invalidates_comparison`은 기준 사진, 상자, 허용값을 유지한 채 가리는 곳만 바꿉니다. 처음에는 (130,70)을 가리고 나중에는 노출합니다. 이 픽셀에 따라 검출하는 시험 모델에서 저장 점수로는 놓침 1건, 새로 계산하면 0건입니다. `training_options.py:651–697`와 `inspection_region.py:330–355`의 키에 영역 모양과 처리 방식이 빠집니다. 재검 수와 합격의 유효성이 함께 달라질 수 있습니다.
- `mixed_comparison`은 같은 판정 함수를 쓰는 모델 두 개에 같은 원본을 넣고 첫 모델 채점 직후 기준을 바꿉니다. 위치 재검이 각각 1장, 0장인데 순위가 허용됩니다. `training_options.py:639–646,687–704,723–730,970–980`은 모델별로 기준을 읽고 사진과 이름표로 순위 허용 여부를 정합니다.

### 중대 9. 허용값을 넓혀도 기준 미리보기에서 과거 재검을 실적으로 셉니다

`preview_stale_credit`은 3.5% 이동한 사진이 2%에서 재검이고 5%에서 합격임을 먼저 확인합니다. 사람이 불량으로 확인한 양품 예측(0.99)을 이전 재검 기록으로 넣고 합격 기준 0.9로 계산하면 실제 새 기준에서 합격할 불량이 1장인데 예상 불량 합격은 0장입니다. `calibration.py:113–132,155–187,257–276`은 가림 도형만 대조하고 옛 위치 사유를 그대로 인정합니다. 재측정할 수 없는 옛 기록이 현재 기준의 안전성을 높여서는 안 됩니다.

### 중대 10. ‘완전히 숨은 불량’의 분모와 실제 모델 입력이 다릅니다

`scripts/rebuild/measure_region_position.py:86–104,106–136,144–188`의 난수 순서를 유지해 1%를 먼저 실행하고 2% 표본에서 불량 유무만 바꿨습니다. 무늬나 밝기를 바꾸는 난수도 복제했습니다. 생성기는 JPEG 저장 **전** 전체 차이의 5%까지 가림 밖에 남아도 인정합니다. JPEG 저장 **후**에는 가림 밖 차이를 확인하지 않습니다. `generator_checks_final_pixels`는 그린 판의 구멍 조건 80장 중 21장에서 이 차이를 재현합니다. 전체 집계는 같은 방식으로 19개 장면을 계측했습니다.

| 기본값 2%, 표본 12종·판 3종·카메라 3종 | 허용값 안 0.5·0.75·0.9배 | 허용값 밖 1.1·1.25·1.5·2·3·5·8배 |
|---|---:|---:|
| 작성자 기준 재검 / 전체, 재현 결과 | 0/432 | 1,008/1,008 |
| 제자리에서 이미 일부 차이 픽셀이 가림과 겹침 | 216 | 73 |
| 옮긴 뒤 압축 전 가림 밖에 차이 픽셀이 남음 | 102 | 8 |
| 같은 조건으로 JPEG 압축 뒤 가림 밖에 차이 픽셀이 남음 | 339 | 316 |
| 세 문제 모두 없는 쌍에서 재검 / 전체 | **0/52** | **669/669** |
| 위 세 그룹에 포함되지 않은 클램프 장면의 이동 재검 / 전체 | 14/24 | 45/56 |

세 가지 차이 집계는 서로 겹칩니다. 한 화소 차이도 세었습니다. 미세한 압축 흔적을 모델이 실제 불량으로 판독한다는 뜻은 아닙니다. 세 그룹에서 제자리 재검 0/288과 이동 재검 수는 맞지만, 설명서 `docs/manual/quality.md:460–466`과 `docs/rebuild/ft-regionalign-1-2026-12-22.md:56`의 ‘완전히 들어가게’라는 표현은 표본 전체에 맞지 않습니다. 작성자도 클램프를 별도 한계로 적었습니다. 그 조건에서 생성한 **결함 포함** 이동 80장까지 합친 값은 안쪽 14/456, 바깥쪽 1,053/1,064입니다. 별도의 직선 방향 미끄러짐 시험은 8/80 재검이었습니다. 모든 합성 시험을 일반 현장 확률로 해석할 수 없습니다.

### 중대 11. 원본 비트 수가 달라도 일치로 처리합니다

`palette_bit_depth`는 같은 그림을 팔레트 PNG로 저장하고 헤더의 비트 수가 각각 8과 2인지 확인합니다. `region_position.py:91–96`은 16비트 거절 대상과 1비트 모드 외에는 일괄 8로 적습니다. 두 파일 모두 색 방식이 P이므로 8비트 기준에서 2비트가 통과합니다. 결정 5의 원본 조건 위반입니다. 16비트 입력은 기존 정책대로 거절했습니다.

### 경미 12. 도우미가 상자 없는 가림과 전체 사진을 구별하지 못합니다

`backend/assistant/tool_help.py:233`은 검사 영역과 변경 이력을 읽는다고 안내합니다. `backend/assistant/runtime.py:551–870,1194–1196`의 전달 필터는 영역 본문과 위치 정보를 제외합니다. `assistant_can_distinguish_no_anchor`에서 전체 사진, 상자 없는 가림, 상자 있는 가림의 API 응답을 각각 통과시키면 모두 `{"history":[]}`만 남았습니다. 사진, 이름, 좌표를 내보내지 않고도 가림 여부와 위치 확인 가능 여부는 알려 줄 수 있습니다. 도우미로 검사 자체를 시작하면 기존 검사 경로를 사용합니다. 기준 파일·위치 조회·영역 변경은 도우미 도구에서 제외됩니다(`inspection_region.py:52–62`).

### 경미 13. 기준 파일이 없어도 작동 중이며 허용값 안의 이동은 보이지 않습니다

- `missing_reference_while_screen_reports_active`에서 기준 파일을 지우면 영역 설정 조회는 계속 상자 정보를 내주고, 사진 위치 조회는 `cause=reference`를 반환합니다. 실제 검사에서는 재검입니다. `web/src/screens/data/RegionPosition.tsx:88–94,134–138,189–201`은 ‘작동 중’과 ‘위치를 확인할 수 없어 재검으로 보냅니다.’를 함께 보여 줍니다. 파일을 다시 저장할 필요가 있는지 알기 어렵습니다.
- `web/src/messages.region.ts:118–130`에서 `status=ok`이면 어긋남 1.8%도 ‘기준 위치와 맞습니다.’로만 표시합니다. 허용 한계와 실제 이동을 구별할 수 없습니다. 검사 상세의 측정값 표시는 별개입니다. 두 화면 동작은 `web/src/screens/data/RegionPosition.crosscheck.test.tsx`에 예상 실패로 남겼습니다.

### 경미 14. 장부와 검사 결과 CSV에서 일부 재검 사유가 사라집니다

- `held_pass_reasons_survive`에서 모델이 임계점에서는 합격했으나 이미 보류한 사진에 위치 미확인 사유가 더해졌습니다. `inspection_region.py:370–375,468–476,547–550,573–576`은 `unverified_empty_detection`과 `miss_bound_exceeded`를 남기지 않습니다. 내부의 이전 답은 장부를 만들 때 제거되고 장부에는 두 경우 모두 `region_unconfirmed`만 남았습니다. 합격 후보 해제와 별개로 보류 경위는 남겨야 합니다.
- `export_lists_both_reasons`에서 사진 조회에는 `outside_inspection_region`과 `region_misaligned`가 함께 있습니다. 검사 결과 CSV에는 첫 번째 문구만 있습니다. `inspection.py:2421–2432,2506–2514`가 대표 사유만 기록합니다. 두 사례 모두 최종 판정은 재검입니다.

## 현장 작업과 확인된 동작

- 사용자는 제자리 사진을 열고 가릴 영역과 사유를 정합니다. 가림을 선택할 때 상자가 없으면 합격 후보를 모두 재검한다는 한 문장과 그리기 버튼이 나타납니다. 고유한 부품 모양을 끌어서 감싸고 부품과 함께 움직인다는 확인란을 선택한 뒤 허용값을 고르고 저장합니다. 상자의 각 변은 축소 사진에서 16~170화소여야 합니다. 반복 무늬, 가림과의 겹침, 평탄한 영역 등은 다시 그려야 합니다. 상자 없이 저장하면 기존 가림 프로젝트처럼 합격 후보 전부가 `region_unconfirmed / no_anchor` 재검입니다. 가리지 않는 기본 방식에서는 상자가 필요 없습니다.
- `RegionSetup.tsx:467–532,1159–1167`과 `AnchorMissing.tsx:14–47`에서 선택 안내와 통계를 확인했습니다. 안내의 분모는 최초 해당 기록 이후의 결정 수입니다. 단일 예측처럼 장부가 없는 경로는 포함되지 않습니다. 못 찾았을 때는 ‘기준 상자의 모양을 찾지 못해 재검으로 보냅니다.’, 두 후보일 때는 ‘기준 상자와 비슷한 모양이 두 곳 이상이어서 재검으로 보냅니다.’가 나옵니다.
- 독립적으로 그린 제자리 판에 조건별 16단계를 적용했습니다(`stationary_part_workload`). 흐림 표준편차 0.25~4에서 6/16, 밝기 배율 0.1~1.6에서 3/16, 구멍을 1~16화소 너비로 가릴 때 15/16, 잡음 표준편차 2~32에서 4/16이 미확인이었습니다. 합계 28/64가 재검입니다. 원래 실험보다 강한 변화가 포함돼 있으며 실제 작업량 추정치는 아닙니다. 고정 배경에서 단순 이동·흐린 이동·노출 변경 이동·멀리 떨어진 두 후보 4건은 모두 재검입니다.
- 1차의 판, 두 판, 그림자, 일부 차폐, 반복 구멍을 시드 11~14와 이동량 24~44화소(4화소 간격)로 다시 만들었습니다. 각 24/24, 합계 **120/120**이 미확인이었습니다. 32화소 사례의 라인 재검은 5/5입니다. 같은 조건의 회색조 32×20, 512×320, 6144×3840 사진에서 제자리 3건은 합격, 이동 3건은 재검이었습니다.
- `aligned_then_changed`에서 처음 합격한 뒤 기준 사진·상자 교체, 허용값 변경, 상자 삭제를 넣었습니다. 등록·폴더·감시·라인·한 장 모두 **15/15** 기준 변경 재검입니다. 과거 양식으로 상자와 원본 정보 없이 만든 프로젝트를 실제 프로젝트 백업으로 저장하고 새 폴더에 복원했습니다. `pre_anchor_project_backup`은 미확인 재검이었습니다. 현재 코드를 사용해 만든 구형 구조이며 과거 배포본 자체의 백업은 아닙니다.
- 예측 시 `inspection_region.py:448–457`의 `positionCheck`가 판, 기준 파일 내용 식별값, 좌표, 허용값, 이동량, 상태를 담습니다. 검사 사진의 결과와 `decision_records.py:363–372` 장부, 라인 `line_inference.py:239–241,482–490`의 결정 본문과 재전송 사본에 남습니다. 라인의 공개 응답 모델에는 상세 객체가 없습니다. 결정 기록 JSONL은 장부 행을 내보내지만 CSV 열에는 이 객체가 없습니다(`decision_records.py:786–797`). 비교용 `training_options.py:768–797`은 사진별 모델 답과 최종 판정을 남기고 위치는 모델별 합계와 식별값으로 따로 보관합니다.
- 학습 전 가림, 이전 모델 재평가, 평가 뒤 허용값 변경 시 위치 수 숨김, JPEG 경계, 원본 한 번 디코딩, 기준 삭제·복구, 기준 사진 없는 패키지를 관련 시험으로 확인했습니다. 사람 판정의 승계는 `inspection_evidence.py:57–66`의 사진·정책·응답 비교와 기존 승계 회귀 시험을 확인했습니다. 사람이 이미 확인한 합격을 자동 합격으로 세지 않았습니다.

## 1차 지적 재판정

| 지적 | 상태 | 확인한 근거 |
|---|---|---|
| 배경이 같으면 합격 | 일부 해소 | 기존 5장면과 새 장면을 구분해야 합니다. 상자 안의 특징이 같은 부품의 것인지 확인하지 못합니다. |
| 검사 중 위치 확인을 켜도 합격 | 일부 해소 | `inspection_region.py:518–564`, `inspection.py:747`, `line_inference.py:367`. 최초 기록과 재전송의 처리가 다릅니다. |
| 실제 사용한 판과 사진별 판이 다름 | 해소 | `reference_changed_during_prediction`은 실제 비교한 1판과 기준 변경 재검을 함께 확인합니다. `inspection_region.py:448–457,983–992`. |
| 설정 조회 오류로 판정 중단 | 일부 해소 | `Check.of` 안의 읽기 실패는 보류합니다. 최초 조회와 마지막 조회에는 빈틈이 있습니다. |
| 원본 조건 미확인과 비율 불일치 오표기 | 일부 해소 | `unconfirmed_input`의 크기·비율·회색조·회전 정보 차이는 미확인입니다. 팔레트 비트 수는 구분하지 못합니다. |
| 16비트 한 장 검사 | 해소 | 결정 6에 따라 한 장은 422로 거부합니다. 키가 있는 라인의 기록 누락은 별도 미해결입니다. |
| 사라진 파일을 같은 사진으로 복구하지 못함 | 해소 | `resave_missing_reference`, `inspection_region.py:674–677`에서 판 유지 시에도 파일을 복원합니다. |
| 영역 밖 불량 사유 소실 | 일부 해소 | `outside_rejection_reason`, `inspection_region.py:460–497`에서 두 사유를 보존합니다. CSV에는 위치 사유가 빠집니다. |
| 기준 미리보기에서 위치 재검을 합격으로 예상 | 일부 해소 | 같은 기준의 재검은 유지합니다. 옛 기준의 재검까지 현재 기준으로 인정합니다. |
| 현장 후보 불일치 축소 | 해소 | `field_candidate_disagreement`, `field_learning.py:142–149`에서 위치 보류 전 모델 답을 복원합니다. |
| 가속 비교 완화 경고 소실 | 해소 | `acceleration_warning_survives_position_hold`에서 보류와 합격의 차이를 다시 셉니다. 실제 가속 장치 시험은 제외했습니다. |
| 사라진 기준 파일의 비교 점수 재사용 | 일부 해소 | `cached_pass_with_unreadable_reference`는 해소됐습니다. 가린 도형만 바꾸면 캐시가 남습니다. |
| 한 평가에서 기준 혼용 | 일부 해소 | `mixed_evaluation`의 한 모델 안에서는 고정합니다. 두 모델을 한 번에 비교할 때는 각각 다시 읽습니다. |
| 모델 비교의 위치 재검 수 누락 | 해소 | `comparison_position_review`, `comparison_without_an_anchor_counts_every_pass_as_a_recheck`, `training_options.py:1007–1032`. |
| 추가 재검과 사유가 붙은 재검 혼용 | 해소 | `no_extra_review_when_already_uncertain`에서 각각 0장과 1장입니다. 추가 수는 다른 보류가 있어도 모델이 합격으로 본 장수입니다. |
| 조회 실패 후에도 작동 중 | 일부 해소 | 설정 갱신 실패는 구별합니다. 기준 파일 자체를 읽지 못했을 때는 여전히 작동 중으로 표시합니다. |
| 다른 판의 일치 표시 | 해소 | `RegionPosition.tsx:181–205`와 `inspection_region.py:1338–1341,1384–1397,1412–1417`에서 판을 대조합니다. |
| 이동 검출 보장과 측정 범위 | 일부 해소 | 설명서에 회전과 클램프 한계를 적었습니다. 가림 뒤 실제 입력이 같은지 확인하지 않은 채 완전히 숨었다고 설명합니다. |
| 학습 당시 평가에 위치 확인 적용 표기 | 해소 | `training_report`, `report_cover.py:569–586`에서 학습 당시 기준과 재평가를 구별합니다. |
| 종류 분류 패키지의 제외 안내 누락 | 해소 | `sorting_package`, `packages.py:163–171`에서 위치 확인 제외를 안내합니다. |
| 이전 기준 파일 잔류 | 해소 | `inspection_region.py:605–620,1318`에서 교체·해제 뒤 정리합니다. 이미 만든 백업은 별도입니다. |

## 규칙 14로 바꾼 기존 시험

`6dadab282..bc5400b1c`의 차이를 셌습니다. **16 + 5 + 1 = 22건**이며 마지막 한 건은 매개변수 없는 재평가 시험입니다. 문구 한 건은 별도입니다. 표의 첫 여덟 줄은 각각 가림만 저장한 경우와 사진만 있고 상자가 없는 경우를 모두 뜻합니다. 파일은 `backend/tests/test_region_position.py:252–265,320–369,573–609,727–804`입니다.

| 종전 입력 | 건수 | 보호 범위 변화 |
|---|---:|---|
| 분류 합격 | 2 | 기존 합격 허용을 폐기하고 미확인 재검으로 바꿨습니다. |
| 분류 합격 보류 | 2 | 재검을 유지합니다. 합격 후보 해제는 확인하지만 종전 점수와 예측 이름 보존은 직접 검증하지 않습니다. |
| 종류 분류 | 2 | 판정 없음에서 재검으로 바뀝니다. 분류 폴더로 바로 보내던 동작도 달라집니다. |
| 검출 합격 | 2 | 빈 검출 합격을 막습니다. 빈 목록과 임계값 자체가 그대로인지 확인하던 검증은 빠졌습니다. |
| 검출 합격 보류 | 2 | 기존 미검증 사유가 위치 사유로 바뀝니다. 기존 후보 해제를 확인합니다. |
| 분할 합격 | 2 | 미확인 재검입니다. 분할 결과 전체 보존 검증은 빠졌습니다. |
| 이상 영역 합격 | 2 | 미확인 재검입니다. 기존 이상 점수 전체 보존 검증은 빠졌습니다. |
| 이상 영역 합격 보류 | 2 | 재검을 유지하고 보류 후보를 해제합니다. 기존 점수와 보류 사유의 보존은 직접 확인하지 않습니다. |
| 사진 등록·폴더·감시·라인·한 장의 이동 사진 | 각 1 | 5개 경로 모두 합격에서 재검으로 바뀝니다. 한 장 외에는 기록·사유·합격 후보 제외도 확인합니다. 라인은 요청 키가 없는 경우입니다. |
| 다시 평가 | 1 | 상자 없이 위치 수가 비어 있어야 한다는 검증을 합격 후보 전부 보류로 교체했습니다. `assert extra`도 지워 이동한 합격 후보가 0개여도 통과합니다. |
| 보고서 제목 | 별도 1 | `test_api_v2_report_cover.py:460–464`에서 기존 판·가림·평가 전을 유지하고 ‘기준 상자 없음’을 추가했습니다. |

예전 16건은 결과 전체가 같고 위치 확인을 위해 사진이나 기준을 읽지 않는지도 검사했습니다. 새 시험은 판정과 근거 중심입니다. 2차 시험 `without_anchor_does_not_open_a_reference_or_measure`로 불필요한 확인이 없는지 별도로 검사했습니다. 1차의 `enable_before_publication`은 지금은 처음부터 상자 없이 재검입니다. 기록 직전 검증이 빠져도 통과할 수 있어 처음에는 합격하는 시험을 추가했습니다.

표본·시연 생성 경로인 `sample_project.py`, `backend/engine/demo_dataset.py`, `scripts/generate_sample_project.py`, `scripts/cpu_demo.py`, `scripts/rebuild/seed_demo.py`, `web/src/api/fake/sampleData.ts`와 `sampleReport.ts`에서 이 규칙에 의존하는 가림 설정은 0건이었습니다. 운영 중인 시연 서비스나 기존 사용자의 프로젝트는 조회하지 않았습니다.


## 실행 기록과 검증 범위

개발 서버의 CPU에서만 실행했습니다. 제품 기준 커밋은 `bc5400b1c`, 추가 시험은 `85472bac2`와 `09eae805e`입니다. 같은 시험을 다시 실행한 수를 더하지 않았습니다.

| 범위 | 통과 | 예상 실패 | 건너뜀 | 예상 밖 실패 |
|---|---:|---:|---:|---:|
| 제품 기준 백엔드 57개 파일 | 1,283 | 0 | 1 | 0 |
| 위에서 영역·위치·1차 교차 시험만 별도로 재실행 | 197 | 0 | 0 | 0 |
| 2차 교차 시험 | 28 | 30 | 0 | 0 |
| 제품 기준 웹 단위 202개 파일 | 2,037 | 0 | 0 | 0 |
| 시험 추가 뒤 웹 단위 202개 파일 | 2,037 | 2 | 0 | 0 |
| 실제 백엔드 브라우저 | 36 | 0 | 0 | 0 |
| 모의 데이터 브라우저 | 5 | 0 | 0 | 0 |

- 작성자 문서와 두 결정문에는 백엔드 730건 통과·2건 건너뜀의 전체 파일 목록이 없습니다. 해당 수와 같은 범위인지는 확인할 수 없습니다. 제품 기준에서 아래 패턴을 확장해 중복과 일치하지 않는 경로를 제외했습니다. 별도 재실행은 `test_region_position.py`, `test_inspection_region.py`, `test_crosscheck_regionalign_2026_12_22.py`입니다. 유일한 건너뜀은 `backend/tests/test_acceleration.py::test_real_openvino_runtime_on_the_trained_model`이며 OpenVINO 실행 공급자가 없었습니다.
- 웹 전체는 `npm test -- --maxWorkers=6`에서 1,561건보다 476건 많았습니다. 기존 예상 실패는 없었습니다. 브라우저는 `e2e-http/region-position.spec.ts` 2건, `region.spec.ts` 5건, `calibration.spec.ts` 16건으로 합계 23건이며 `evaluation-figures.spec.ts` 12건과 `line.spec.ts` 1건을 추가로 확인했습니다. 별도 `e2e/region.spec.ts` 5건도 통과했습니다. 외부 통보 시험은 브라우저 시험이 개발 서버에 띄운 수신기를 사용했습니다.
- 2차 시험의 첫 실행은 27건 통과, 24건 예상 실패, 3건 실패였습니다. 24화소 간격은 저장 시 거절되는 정상 동작으로 확인해 통과 시험으로 남기고 12화소 간격을 별도로 시험했습니다. 팔레트 길이에 맞춰 자동으로 낮아진 비트 수와 첫 요청 전에는 존재하지 않는 예약 테이블을 시험에서 처리했습니다. 웹 서식 지적 한 건은 빈 줄을 정리한 뒤 Prettier와 ESLint로 다시 확인했습니다. 웹 서버 렌더링 경고가 있었습니다.

```text
backend/tests/test_{*inspect*,*region*,*line_*,*evaluat*,*training_options*,*calibration*,acceleration,field_evidence,v2_field_learning,api_v2_report*,flow_package,api_v2,day_one*,*routing*,*decision_record*,*model_compar*}.py
```

초기 실패 3건의 정확한 이름입니다.

```text
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_close_twins_at_save
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_palette_bit_depth
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_keyed_deep_input
```

최종 예상 실패는 안전 조건을 위반했을 때만 발생하는 `Violation`을 지정한 엄격한 예상 실패와 웹의 `it.fails`입니다. 해당 조건을 만족하도록 제품을 수정한 뒤에는 예상 실패 표시를 제거해야 합니다.

```text
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_assistant_can_distinguish_no_anchor
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_close_twins_at_inspection
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_close_twins_at_save
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_copy_after_anchor_removal
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_direct_settings_read
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_export_lists_both_reasons
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_generator_checks_final_pixels
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_held_pass_reasons_survive[miss_bound_exceeded]
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_held_pass_reasons_survive[unverified_empty_detection]
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_hidden_flaw[elsewhere]
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_hidden_flaw[jig]
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_hidden_flaw[neighbor]
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_hidden_flaw[other_type]
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_hidden_flaw[partial]
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_hidden_flaw[reflection]
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_hidden_flaw[rotation]
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_hidden_flaw[scale]
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_incomplete_settings
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_keyed_deep_input
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_keyed_depth_http
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_label_hidden_inside_tolerance
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_mask_change_invalidates_comparison
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_mixed_comparison
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_palette_bit_depth
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_preview_stale_credit
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_resend_after_change[add_mask]
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_resend_after_change[reference]
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_resend_after_change[remove]
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_resend_after_change[tolerance]
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py::test_single_new_mask_unreadable_at_publication
기준 사진을 읽지 못한다는 응답과 작동 중 안내를 함께 표시하지 않는다
허용값 안에서 이동한 사진도 실제 이동 거리와 함께 안내한다
```

현장 사진, 실제 라인 장비, 실제 반사 광학계, GPU 가속과 동시 처리량, 외부 도우미 대화, 과거 배포본의 팀 전체 백업 복원, 전체 백엔드 및 전체 브라우저 시험은 실행하지 않았습니다. 실험 장면의 라인은 시험용 검출기를 연결한 판정 함수이며, 16비트 거절은 HTTP와 함수 양쪽에서 확인했습니다. 기존 성능표의 처리 시간은 다시 측정하지 않았습니다. 기본값 2% 유지와 가림 경계 안전성 입증을 어떻게 양립시킬지, 과거 검사 결과 복사 시 어떤 방식으로 현재 기준과의 차이를 알릴지 결정이 필요합니다.

개발 서버에서 실행한 대기 셸, 의존성 설치, Python 시험과 합성 측정 작업, 웹 단위·서식·린트 시험, 브라우저 및 시험용 웹·백엔드·학습·수신기 프로세스는 모두 종료됐습니다. 다른 사용자의 프로세스에는 접근하지 않도록 소유자 기준으로 좁혀 확인한 결과 작업 폴더 또는 임시 폴더를 작업 디렉터리로 쓰는 잔여 프로세스는 0개였습니다. 강제 종료한 프로세스는 없습니다. 임시 계측 코드를 제거하고 `mvr --drop`으로 서버 사본과 임시 폴더를 정리했습니다.
