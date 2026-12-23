# 분류 근거 지도 독립 검토 · 2026-12-20

**판정은 병합 보류입니다.** 지도 조회만으로 예전 검사의 다른 사진이 재검으로 돌아갔습니다. 접수 후 작업자가 없는 검사에서는 조회가 검사 작업을 시작했습니다. 결과 화면에서는 학습 때 가린 영역을 다시 보거나 사진 방향을 다르게 처리해, 저장된 답과 반대인 클래스의 지도가 나왔습니다.

검토 범위는 `478a4aa2d..25e16842f`입니다. 줄 번호는 검토한 소스 기준입니다. 제품 코드는 변경하지 않았습니다. 판정·점수·재검 순서·자동 합격·접근에 영향을 줄 수 있으면 중대, 그 밖은 경미로 분류했습니다. 아래 E 번호는 `backend/tests/test_crosscheck_explain_2026_12_20.py`의 엄격한 예상 실패 사유와, W 번호는 `web/e2e/crosscheck-explain-2026-12-20.spec.ts`의 예상 실패 사유와 대응합니다.

## 중대

| 번호 | 재현과 영향 | 코드 근거 |
| --- | --- | --- |
| E1 | 구버전 검사에서 2번 사진을 합격으로 기록하고 구형 입력 검사 전 상태를 재현했습니다. 1번의 지도 상태만 조회해도 2번의 16비트 입력을 발견해 재검 필요 건수가 0에서 1로 바뀝니다. 예전 입력을 보류하는 안전 조치는 유지하고 검사 복구와 지도 읽기를 분리해야 합니다. | `backend/api/v2/explanations.py:208–214`, `photo_tiles.py:93–103`, `inspection_counts.py:83–112,202–238,255–262` |
| E2 | 접수 직후 작업자가 종료된 상황을 만들었습니다. 아직 결과가 없는 사진의 지도를 요청하자 사진을 확인하기 전에 검사 작업자가 시작되어 판정을 기록했습니다. 이미 접수된 검사에 대한 공통 복구 동작입니다. 지도가 판정값을 산출했다는 의미는 없습니다. | `backend/api/v2/explanations.py:208–210`, `inspection.py:1277–1281,229–241,567–590,663–681` |
| W3 · 기존 동작 | 불량 쪽 재검 사진에서 P를 눌러 합격 대기를 확인하고 곧바로 다시 누르면 400밀리초 안에도 다음 사진으로 넘어갑니다. 지도 켬 6.4밀리초, 끔 10밀리초였습니다. 기준 버전에도 시간 검사는 없었습니다. 자동 반복 키와 연속 클릭을 일부 거르는 조건만 있습니다. 지도 추가로 생긴 회귀로 집계하지 않았습니다. | `web/src/screens/inspection/ReviewMode.tsx:448–461,479–497,529,934–937`, 기준 버전 같은 파일 441,471,483,924행 |

## 경미

아래 표의 API 파일은 `backend/api/v2/`, 엔진 파일은 `backend/engine/` 아래에 있습니다.

| 번호 | 재현과 영향 | 코드 근거 |
| --- | --- | --- |
| E3 | 제한을 100밀리초로 두고 추론 직후 350밀리초 걸리는 작업을 넣었습니다. 약 351밀리초 뒤에야 시간 초과를 반환했습니다. 타이머는 추론 중단 표지만 설정합니다. 그래프 준비, 배열 연산과 타이머 밖의 사진 읽기·PNG 생성은 멈추지 않습니다. | `class_activation.py:103–130`, `explanations.py:128–141` |
| E4 | 3000×2000 JPEG 3건을 동시에 요청하고 첫 디코딩 결과를 잠시 붙들자 완전히 풀린 원본이 2장 이상 동시에 존재했습니다. 원본 읽기·마스킹·방향 보정이 단일 계산 슬롯보다 앞섭니다. 특징값 1,677만 개 제한도 추론 결과를 받은 뒤 적용되며 클래스별 중간 배열은 세지 않습니다. | `explanations.py:128–133,227–235`, `class_activation.py:104–108`, `linear_head_map.py:135–158,203–212` |
| E5 | 지원하지 않는 그래프에 서로 다른 사진 8장을 넣고 가비지 수집 후에도 8장이 전부 남았습니다. 같은 예외 객체를 저장하고 거듭 던지면서 호출 프레임이 연결됩니다. 그래프 두 개 제한만으로는 사진 수를 제한할 수 없습니다. | `linear_head_map.py:215–239`, `class_activation.py:111–125` |
| E6 | 지도 한 장을 캐시한 뒤 해당 모델의 정리 대상 파일은 0개였습니다. PNG 바이트를 단일 해시의 jpg 이름으로 저장하므로 두 해시를 가진 png만 찾는 정리 작업에 걸리지 않습니다. 용량·개수 제한도 없습니다. 1,024개 제한은 실패 사유에만 적용됩니다. | `explanations.py:113–125,141`, `image_cache.py:11–30`, `lifecycle.py:248–280` |
| E7 | 캐시 쓰기에 디스크 오류를 주입하면 상태 조회가 HTTP 500을 반환합니다. | `explanations.py:140–146`, `image_cache.py:17–29` |
| E8 | 모델 파일을 남기고 설정 파일만 제거하면 검사 지도 상태 조회가 HTTP 500을 반환합니다. | `getitune_runtime.py:13–30`, `explanations.py:221–227` |
| E9 | 지도 계산 직후 캐시 저장 전에 같은 식별자의 가중치를 교체했습니다. 다음 요청도 HTTP 200으로 옛 지도를 받았습니다. 키에 모델 파일 내용이 없습니다. 다른 식별자로 정상 전환하는 경우와 구분해야 합니다. | `explanations.py:156–157,179,234–235`, `linear_head_map.py:219–228` |
| E10 | 삭제 기록이 반영되고 파일 정리가 끝나지 않은 모델의 검사 지도는 계속 사용 가능했습니다. 결과 조회의 삭제 확인을 검사 지도 경로에서는 거치지 않습니다. 같은 프로젝트의 읽기 권한으로 확인했습니다. | `explanations.py:221–226`, `routes.py:2494–2501` |
| E11 | 별도 설명 그래프를 한 번 실행했을 때 판정 실행 집계가 0회에서 1회로 늘었습니다. 가속 화면에 판정 횟수로 표시됩니다. | `getitune_runtime.py:38–47`, `inspection_session.py:345–380`, `acceleration.py:832–843`, `web/src/messages.acceleration.ts:84–85` |
| E12 | 80×40 사진으로 확인했습니다. 오른쪽 절반을 가린 평가에서는 NG, 원본으로 다시 계산한 지도는 OK였습니다. EXIF 방향 3에서는 평가가 OK, 지도가 NG였습니다. 평가 때는 저장된 배열을 그대로 읽고 지도만 회전했습니다. 결과 경로는 원본으로 최상위 클래스를 다시 고릅니다. | `model_manifests.py:137–147`, `inspection_region.py:619–637`, `getitune_runtime.py:87–96`, `explanations.py:130–132,168–179,189`, `linear_head_map.py:207–212` |
| E13 | 자동 학습 후보의 비교가 끝나 시험 사진 1장을 평가한 상태에서도 지도 대상에 그 사진이 없습니다. 후보 학습 목록에는 검증까지만 들어갑니다. 평가가 끝난 경우에 한해 별도로 기록한 시험 사진과 연결해야 합니다. | `getitune_adapter.py:110–114`, `routes.py:2524–2538`, `automatic_training.py:108–126`, `explanations.py:80–105` |
| E14 | 이미 지도가 있는 평가 사진의 원본을 제거하면 상태 조회가 사유를 담은 HTTP 200 대신 404를 반환합니다. 캐시된 그림은 노출되지 않았습니다. | `explanations.py:168–190` |
| E15 | 측정은 3×3 평활화 후 가장 진한 칸을 고릅니다. 값 255인 한 칸보다 값 100인 아홉 칸이 이겨 적중 여부가 바뀌었습니다. | `backend/tests/explanation_synthetic.py:34–58`, `scripts/rebuild/measure_explanation_maps.py:92`, `docs/manual/where-the-model-looked.md:43–51` |
| E16 | 모델이 OK로 본 불량 사진도 측정은 NG 지도를 요청합니다. 독립 예제에서 화면 기준 적중은 0/1, 스크립트 적중은 1/1이었습니다. | `scripts/rebuild/measure_explanation_maps.py:75–95`, `explanations.py:189,235,246` |
| E17 | 시험용 공용 스레드를 2개로 제한하고 지도 계산 슬롯을 점유했습니다. 두 지도 요청이 슬롯을 기다리는 동안 검사 상태 요청이 400밀리초 안에 끝나지 않았고 슬롯 해제 후 성공했습니다. 공용 요청 처리 지연을 재현했습니다. 검사 추론 자체의 CPU 고갈은 확인하지 못했습니다. | `explanations.py:238–248`, `class_activation.py:104–106` |
| E18 | 엔진에서 완료된 작업의 카탈로그가 실행 중인 경우, 존재하지 않는 결과 사진의 지도를 조회해도 작업 상태가 완료로 기록됩니다. 시험에서는 엔진의 완료 응답을 모사했습니다. | `explanations.py:161–167`, `routes.py:2494–2501,2397–2418` |
| W1 | 목록에서 사진은 가운데를 잘라 채우고 지도는 전체를 맞춥니다. 정사각형 칸에 가로로 긴 사진을 넣으면 서로 다른 영역이 겹칩니다. 지도 배경색도 불투명해 근거가 없는 곳까지 흐려집니다. Chromium 계산값은 사진 cover, 지도 contain, 배경 RGB(241, 242, 245)였습니다. | `web/src/components/PhotoView.tsx:168–180`, `web/src/screens/result/ReviewView.tsx:683–689`, `web/src/styles/result.css:559–567,1546–1563` |
| W2 | 두 사람 확인에서 지도 조절과 지도 그림이 모두 나타났습니다. 표본 확인과 구형 입력은 가리지만 두 사람 확인 여부는 검사하지 않습니다. 설명서와 다릅니다. 기존 두 사람 확인 자체는 첫 판정을 보여 주므로 독립 검토가 필요한 업무 범위를 정해야 합니다. | `web/src/screens/access/ProjectRoute.tsx:697–711`, `web/src/screens/inspection/ReviewMode.tsx:363–378,1072–1080`, `docs/manual/where-the-model-looked.md:15–17` |

## 계산과 표시가 일치하는 범위

- 빠른 분류의 선형 단계는 평균 풀링 값을 기여도에 따라 나누고 최대 풀링 값은 첫 최댓값 칸에 돌려줍니다. 해상도가 다른 층을 합쳐도 합이 보존됩니다. 별도 합성 모델에서 클래스별 합에 편향을 더해 원본 추론 세션의 로짓과 대조했습니다. 평균·최대 풀링을 함께 쓰는 기존 시험도 통과했습니다. 코드의 허용 오차는 상대 0.001과 최대 로짓 절댓값 또는 1 중 큰 값의 0.002배입니다.
- **정확한 합은 내부 로짓 분해에만 해당합니다.** 화면에는 다른 클래스들의 가중 기여도를 뺀 뒤 양수 부분을 사진마다 0~255로 정규화해 보여 줍니다. 점수나 확률의 합으로 읽을 수 없습니다. 트랜스포머도 252×252로 다시 줄인 뒤 18×18 패치에 평균·최대 풀링을 모두 적용합니다. 단일 벡터와 모든 패치의 내적만으로 설명하면 최대 풀링의 선택 조건이 빠집니다. 근거는 `backend/engine/linear_head_map.py:109–178,207–212`, `frozen_features.py:33–41`입니다.
- 경량형은 별도 설명 그래프의 해당 클래스 출력을 최소·최대로 정규화합니다. 고정 파일과 같은 입력에서 반복한 빠른 분류의 격자·PNG는 같았습니다. 동점은 첫 칸을 고릅니다. 파일 교체 시에는 E9가 적용됩니다. 다른 실행 장치 간 동일성은 평가하지 않았습니다.
- 검사 사진은 실제 예측 이름과 사진별 검사 시점의 설정을 읽습니다. 일반 분류 입력은 가로·세로를 지정된 크기로 직접 조정하며 별도의 잘라내기·여백 추가가 없습니다. 원본 방향 보정 후 비율을 복원하며, 확대 화면에서는 같은 확대·이동 영역에 그림을 넣습니다. 목록과 평가 입력의 예외는 W1·E12에 있습니다. 근거는 `backend/api/v2/inspection.py:258–263,1901–1910`, `explanations.py:219–235`, `routes.py:2994–3002,3032–3036`, `backend/engine/getitune_portable.py:73–84`, `class_activation.py:51–60,76–85,133–144`, `web/src/styles/zoom.css:225–246`입니다.
- 정상 종료된 현재 형식의 검사에서는 성공·캐시 재사용·시간 초과 전후의 순서, 전체 행, 판정 기준 버전, 건수, 저장된 사진·근거 행이 모두 같았습니다. 검사 루프에서 지도를 계산하던 구간은 제거됐습니다. 지도 값을 자동 합격 조건에 넣거나 재검 순위를 다시 매기는 경로는 찾지 못했습니다. 지도 조절에 초점이 있을 때 F는 무시되고 사진으로 돌아가면 기록됩니다. 목록 기본 꺼짐과 확대 기본 켜짐도 확인했습니다.
- 프로젝트 권한을 회수한 상태를 모사해 별도 계정으로 캐시가 채워진 결과·검사 상태 및 그림 주소 4개를 요청했습니다. 모두 404였습니다. 검사 원본 삭제 후에는 사유가 `unreadable`이고 그림 요청은 422였습니다. 결과·검사 캐시는 프로젝트 식별자를 포함하며 읽기 확인을 거칩니다. 접근 우회는 재현되지 않았습니다. 근거는 `backend/api/v2/access.py:67–88`, `explanations.py:32,160–179,203–235`입니다.

## 개발 서버 CPU 측정

학습 96장, 검증 24장, 시험은 합성 불량 100장씩입니다. 시험 난수 시드는 5000~5099입니다. CPU 스레드 환경 변수는 OMP 2, OpenBLAS 1, MKL 2로 두고 GPU를 숨겼습니다. 경량형은 사전 학습 없이 20회 학습했습니다. DINOv2-S의 가중치 이용 허락은 Apache-2.0입니다. DINOv3는 사용하지 않았습니다.

```sh
python scripts/rebuild/measure_explanation_maps.py --work "$TMPDIR/maps" --families resnet18,dinov2_s,efficientnet_b0
```

| 모델 | NG 판정 | 지도 없음 | 스크립트 적중 | 평활화 전 최댓값 적중 | 우연 | 지도·판정 중앙값 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ResNet-18 | 99/100 | 0/100 | 99/100 | 95/100 | 4.1% | 19.6·5.4밀리초 |
| DINOv2-S | 100/100 | 0/100 | 41/100 | 36/100 | 6.3% | 68.5·24.4밀리초 |
| EfficientNet-B0 | 100/100 | 0/100 | 98/100 | 85/100 | 17.7% | 8.0·4.0밀리초 |

설명서의 세 비율은 스크립트로 재현됐습니다. 같은 저장 모델, 같은 NG 대상과 한 칸 여유를 유지하고 별도 프로세스에서 `_smooth`만 항등 함수로 바꾼 값이 평활화 전 열입니다. 평활화가 고른 칸의 원래 값이 실제 최댓값보다 낮았던 사진은 각각 61장, 61장, 55장이었습니다. 이 열도 PNG 확대 후의 픽셀 적중률이나 현장 검증 결과로 해석할 수 없습니다. ResNet-18의 미검출 1장도 NG 지도로 측정했으므로 실제 화면의 전체 적중률은 확정할 수 없습니다.

모서리 표식으로 구분하도록 학습한 대조 모델에서는 60장 중 표식 60장, 불량 위치 0장에 최고점이 있었습니다. 별도 모델에서 가중치가 0인 사분면의 픽셀만 바꾸어도 지도는 같았고 해당 사분면의 기여도는 0이었습니다. 이 결과로 모든 모델에서 옅은 영역을 무시한다고 단정할 수는 없습니다.

## 기존 시험에서 빠진 조건

| 시험 | 없어도 통과하는 조건 |
| --- | --- |
| `test_inspection_map_is_on_request_and_never_changes_the_run` | 종료된 검사만 사용합니다. 비교 도우미는 이름별 판정·사유·사람의 결정을 사전에 넣어 반환합니다. 순서, 확신도와 불량 점수 보존을 제거해도 통과할 수 있습니다. `backend/tests/test_v2_explanations.py:268–294`, `test_crosscheck_verdict.py:91–92` |
| `test_time_and_slot_bounds_fall_back_to_a_reason` | 가짜 연산이 중단 표지를 스스로 확인합니다. 반환 시각 제한, 디코딩 동시 실행 제한이 없어도 통과합니다. 같은 파일 207–227행입니다. |
| `test_explanation_requires_model_owned_by_project` | 없는 모델을 조회하므로 실제 다른 계정의 권한 검사를 생략해도 모델 조회에서 404가 납니다. 같은 파일 230–239행입니다. |
| `test_map_adds_up_to_the_logits_and_is_deterministic` | 같은 객체와 한 장만 반복합니다. 파일 교체 후 캐시 무효화, 방향·마스크 처리, 결과 화면의 클래스 확인이 빠져도 통과합니다. 같은 파일 131–146행입니다. |
| `web/e2e/explanation.spec.ts:22–101`, `web/e2e-http/explanation.spec.ts:12–25,90–155` | 지도가 있는지 또는 사유가 있는지 확인합니다. 사진 자르기와 지도 정렬, 두 사람 확인에서 숨김, 빠른 재입력 방지가 없어도 통과합니다. HTTP 시험은 오판정이 없으면 확대 보기를 건너뜁니다. |

## 실행 기록

검토한 제품은 `25e16842fae23e5b71fe05694981f0073c120af5`, 검증한 시험 커밋은 `cf7ea5c9d129e44e92b1d660f028166285be2f59`입니다. 아래 수치는 최종 실행 기준이며 예상 실패를 일반 통과에 더하지 않았습니다.

| 개발 서버 실행 범위 | 통과 | 예상 실패 | 건너뜀 | 예상 밖 실패 |
| --- | ---: | ---: | ---: | ---: |
| 신규 백엔드 시험 | 4 | 19 | 0 | 0 |
| `backend/tests/test_v2_explanations.py` | 11 | 0 | 0 | 0 |
| 신규 Chromium 시험 | 1 | 4 | 0 | 0 |
| 기존 모의 화면 시험 | 2 | 0 | 0 | 0 |
| 기존 실제 HTTP 화면 시험 | 1 | 0 | 0 | 0 |

백엔드 두 파일을 함께 실행한 결과는 15건 통과, 엄격한 예상 실패 19건, 68.68초입니다. 모의 화면 시험은 서버에서 서식을 맞춘 파일로 실행 후 그대로 가져와 커밋했습니다. 브라우저 도구는 예상 실패를 포함해 7건 성공으로 집계했습니다. 실제 HTTP 시험은 별도 실행했습니다. 개발 중 구버전 색인을 지운 뒤 그 색인을 요구한 조회, 대칭인 방향 시험의 예상 밖 통과, 정상 종료 상태 하나를 누락한 시험 조건을 고쳐 다시 실행했습니다. 전체 회귀 시험, GPU, 실사진, 운영 환경 부하 시험은 실행하지 않았습니다.

개발 서버에서 시작한 측정·학습·추론, 백엔드 시험, 의존성 설치와 빌드, 브라우저와 미리보기, 시험용 HTTP 서버·수신기는 모두 종료됐습니다. 이전 실행 셸 목록과 작업 폴더에서 실행 중인 프로세스를 다시 확인한 결과 잔여 0개였습니다. 전용 체크아웃과 임시 폴더를 `mvr --drop`으로 제거했습니다.

### 엄격한 예상 실패 목록

```text
E1 backend/tests/test_crosscheck_explain_2026_12_20.py::test_no_hold_writes_on_legacy_run
E2 backend/tests/test_crosscheck_explain_2026_12_20.py::test_map_does_not_launch_inspection
E3 backend/tests/test_crosscheck_explain_2026_12_20.py::test_non_interruptible_step_respects_deadline
E4 backend/tests/test_crosscheck_explain_2026_12_20.py::test_single_map_slot_includes_image_decode
E5 backend/tests/test_crosscheck_explain_2026_12_20.py::test_unsupported_cache_releases_images
E6 backend/tests/test_crosscheck_explain_2026_12_20.py::test_cache_is_reclaimable
E7 backend/tests/test_crosscheck_explain_2026_12_20.py::test_cache_write_failure_is_plain_reason
E8 backend/tests/test_crosscheck_explain_2026_12_20.py::test_deleted_metadata_is_plain_reason
E9 backend/tests/test_crosscheck_explain_2026_12_20.py::test_inflight_swap_cannot_publish_old_map
E10 backend/tests/test_crosscheck_explain_2026_12_20.py::test_model_tombstone_blocks_cached_map
E11 backend/tests/test_crosscheck_explain_2026_12_20.py::test_cam_does_not_record_inspection_runtime
E12 backend/tests/test_crosscheck_explain_2026_12_20.py::test_result_explains_saved_pixels_and_class[mask]
E12 backend/tests/test_crosscheck_explain_2026_12_20.py::test_result_explains_saved_pixels_and_class[rotation]
E13 backend/tests/test_crosscheck_explain_2026_12_20.py::test_completed_automatic_evaluation_has_maps
E14 backend/tests/test_crosscheck_explain_2026_12_20.py::test_deleted_result_photo_has_reason
E15 backend/tests/test_crosscheck_explain_2026_12_20.py::test_pointing_game_uses_actual_peak
E16 backend/tests/test_crosscheck_explain_2026_12_20.py::test_measurement_follows_predicted_label
E17 backend/tests/test_crosscheck_explain_2026_12_20.py::test_waiting_for_maps_leaves_inspection_capacity
E18 backend/tests/test_crosscheck_explain_2026_12_20.py::test_result_get_preserves_job_record
W1 오판정 목록에서 지도와 사진의 잘림과 투명도가 일치합니다
W2 두 사람 확인에서 모델이 본 곳을 표시하지 않습니다
W3 빠른 합격 재입력은 400밀리초 동안 기록되지 않습니다 (지도 켬)
W3 빠른 합격 재입력은 400밀리초 동안 기록되지 않습니다 (지도 끔)
```
