# 합격을 누르기 전에 보는 사진

한 장씩 확인에서는 매번 색을 끄고 찾은 곳의 테두리만 보입니다. 테두리와 색을 따로 켤 수 있습니다. `O`는 켜 둔 표시만 숨겼다가 되살립니다. 기준 이상인 곳이 없으면 색을 켤 수 없습니다. 분류 지도 바로 밑에는 불량 위치가 아니라는 설명을 붙였습니다.

색이나 지도를 켜고 합격을 누르면 아직 그림이 오지 않았어도 색부터 끕니다. 가렸던 곳, 일부만 본 사진, 받지 못한 원본, 판정 차이를 한 안내에 모읍니다. 색 없는 사진을 그린 뒤 0.4초가 지나야 다음 누름으로 합격합니다. 불합격은 한 번에 기록합니다. 일반 재검과 라인 확인의 기존 키는 합격 `P`, 불합격 `F`입니다. `A`는 두 사람 확인의 동의 키로 두었습니다. 라인 확인은 원래 모델 표시가 없으며 같은 원본 확인과 기록을 씁니다.

## 개발 서버에서 잰 값

- R121 · 실제 서버와 브라우저, 1920×1080, 장치 배율 2, 맞춤, 1분 부하 4.94. 바탕을 받은 뒤 원본 조각 하나를 늦추고 확정이 열리자마자 눌렀습니다.

|조각 지연 목표|첫 누름|누른 횟수|확정 기록|
|---|---:|---:|---|
|100ms (101ms에 전달)|453ms|1|추가 사유 없음|
|300ms (300ms에 전달)|455ms|1|추가 사유 없음|
|1,000ms|456ms|2 (간격 441ms)|`original`, `loading`|
|확정까지 도착하지 않음|443ms|2 (간격 437ms)|`original`, `loading`|

- S126 · 1분 부하 8.52. 합성 5,000×4,000 RGB 사진(채널마다 평균 135, 표준편차 12인 잡음), JPEG 품질 90, 메모리에서 5회 중앙값입니다. 파일 읽기와 전송은 뺐습니다.

|작업|기존 4:2:0|변경 4:4:4|
|---|---:|---:|
|바탕 복사·긴 변 2,048로 축소·저장|485,879바이트 · 137.47ms|738,273바이트 · 140.73ms|
|원본 크기 조각 20개 자르기·저장|7,091,022바이트 · 71.27ms|14,708,163바이트 · 109.60ms|

한 픽셀의 빨강 값 차이 82가 기존 표시본에서 6, 변경 뒤 66이었습니다. 색을 덜 잃는 대신 조각의 전송량이 늘었습니다. JPEG 압축 손실은 남습니다.

## 어느 그림을 바꿨나

- `git grep '"JPEG"'`에서 `photo_tiles` 바탕·조각, `inspection` 확인용 사진, `inspection_region` 검사 영역, `enhancement` 보정 미리 보기, `routes` 이름표·모델 사진 미리 보기, `defect_book` 새 기준 사진을 바꿨습니다. 기존 기준 사진과 반대 예를 대조할 때만 옛 형식도 만듭니다. `full.jpg`는 원래 원본 그대로 또는 4:4:4입니다. 표시본 캐시 이름을 바꿔 옛 파일은 기존 정리 절차에 맡겼습니다.
- `routes_dataset`, `routes`, `inspection`의 작은 목록 사진, `report_tables`의 표 사진, `dense_patch`와 `patch_inspection`의 모델 결과용 축소 사진은 그대로입니다. 수집기의 입력 사진, 연구·측정·시험 자료도 바꾸지 않았습니다. `original_input`은 형식 목록입니다.
- S22 · 예전 이상 탐지 그림은 읽을 때 기준 아래의 파란색만 걷어 냅니다. 축소해 저장한 분할 그림에서 낮은 점수의 영역과 겹친 곳, 조각 점수를 한 바이트로 저장해 기준 이상인지 모호한 칸은 색을 생략합니다. 테두리와 저장 파일은 유지합니다.

## 확인 범위

수정 전 mvr에서 S126 색·옛 캐시 2건, S22 이상 탐지·조각 색 2건, S235 지도 첫 상태·도착 전 합격 2건, R121 원본을 받는 중 1건이 실패했습니다. 첫 화면에 색이 있다고 본 기존 시험은 S22의 `adopt` 패치 후보, S235의 양쪽 `explanation` 재검 및 `crosscheck-explain-2026-12-20`의 지도 초점·빠른 합격입니다. 이제 표시를 직접 켜고 같은 동작을 확인합니다.

<details>
<summary>수정 전 실패한 시험과 시험 준비 중 고친 항목</summary>

- `backend/tests/test_photo_tiles.py::test_display_colour_and_old_cache`
- `backend/tests/test_photo_tiles.py::test_single_colour_pixel_survives_display_encoding`
- `backend/tests/test_review_paint.py::test_patch_only_paints_threshold_hits`
- `backend/tests/test_review_paint.py::test_existing_anomaly_mask_only_paints_threshold_hits`
- `explanation` 모델이 본 곳 › 재검 화면: 사진마다 처음에는 꺼져 있고, 끄고 켜도 사진 번호와 확정 단추가 그대로다
- `stage-pages` 모델이 본 곳을 요청한 즉시 합격을 누르면 색을 끄고 한 번 더 묻는다
- `stage` 원본 조각이 오는 동안만 받는 중으로 기록한다

실제 서버 시험을 만드는 동안 다음 항목도 실패했습니다. 장치 배율과 조각 지연 시점, 시험용 모델 번호를 바로잡고 두 누름 사이에 창을 바꾸지 않도록 크기별로 나눴습니다.

- `review-photo` 맞춤에서 필요한 원본 조각을 기다리는 동안 첫 합격과 확정 기록
- `review-photo` 고해상도 화면 › 맞춤에서 필요한 원본 조각을 기다리는 동안 첫 합격과 확정 기록
- `review-photo` anomaly 사진은 테두리만 보이고 합격 전 색을 걷으며 불합격은 한 번에 기록한다
- `review-photo` segmentation 사진은 테두리만 보이고 합격 전 색을 걷으며 불합격은 한 번에 기록한다
- `review-photo` patch 사진은 테두리만 보이고 합격 전 색을 걷으며 불합격은 한 번에 기록한다

웹 단위 시험 `src/styles/hygiene.test.ts`의 ‘전역 스타일 위생 › className 문자열이 정의되지 않은 클래스를 쓰지 않는다’도 처음에는 실패했습니다. 색 표시가 포인터 입력을 받지 않게 스타일을 정의했습니다.

</details>

제품 커밋 `47f836933`의 확인 범위입니다. 아래에서 따로 밝힌 경우 외에는 실패와 건너뛴 시험이 없습니다.

- mvr 가짜 서버 355건 통과. `run-page`, `sb-notice`, `low-window`, `same-place`, `review-steady`, `stage-pages`, `lost-connection`, `stage`, `result-notices`, `second-check`, `crosscheck-verdict-second`, `review-photo`, `explanation`, `crosscheck-explain-2026-12-20`, `adopt`, `review-state`, `viewer`, `line`, `crosscheck-review-guard`, `review-dwell`, `review-claude-guard`.
- mvr 실제 서버 56건 통과. `stage-pages`, `line-review`, `line-confirm-click`, `line-keys`, `line-originals`, `review-photo`, `explanation`, `review-state`, `viewer`.
- mvr 팀 서버 6건 통과. `second-check`, `second-check-switch`, `second-check-undo`, `line-review`. 두 사람 확인 시험은 수정하지 않았습니다.
- mvr 웹 형식 검사와 린트 통과, 단위 시험 313개 파일 2,895건 통과. API 형식 생성기 두 개를 실행했고 생성 파일에는 차이가 없었습니다.
- mvr 백엔드 28개 파일에서 271건 통과, 선택 설치인 복원 엔진이 없어 1건 건너뜀, 기존 예상 실패 15건, 새 실패 0건. `test_`로 시작하는 `photo_tiles`, `inspection_tiles`, `photo_pixels`, `review_paint`, `seen_values_2026_12_24`, `anomaly_pixel_handoff`, `evaluation_object_pixel_character`, `inspection_region`, `v2_enhancement`, `label_quality`, `service_image_path_alias`, `service_text_encoding`, `python_compatibility`, `shared_web_review`와 공개 검사에서 제외한 14개 파일입니다.
- mvg 52082978750 · 위 파일 외에 `inspection`·`routes`를 가져오거나 속성을 쓰는 시험과 `photo_tiles`, `seen_values`, `defect_book`, `enhancement`, `inspection_region`을 명시한 시험 247개 파일. 보고 시점에 실행 중이어서 결과는 집계하지 않았습니다.

실제 서버 시험은 합성 사진과 준비한 모델 응답으로 검사 접수, 표시, 확정과 저장을 확인했습니다. 1366×768과 1920×1080에서 작은 흠이 있는 이상 탐지, 기준 이상인 곳이 없는 사진, 영역 분할, 조각 검사, 사유 세 가지 안내, 색 표시 오류를 확인했습니다. 1366×768에서는 지도 설명도 확인했습니다. 사진은 저장소에 넣지 않았습니다. 실제 공장 사진·장비와 모델의 검출 성능은 확인하지 않았습니다. 백엔드 전체 시험은 통합 때 진행합니다.

개발 서버에서 띄운 시험·측정, 브라우저, 웹·API·팀 서버와 로그인 시험 서버는 모두 종료했습니다. 프로세스 목록과 포트를 확인하고 작업 사본과 임시 폴더를 지웠습니다. 호스팅 시험은 계속되며 결과를 기다리는 로컬 명령만 종료했습니다.
