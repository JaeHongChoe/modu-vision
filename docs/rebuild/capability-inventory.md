# 네 화면에서 되살릴 학습 기능

비교 기준은 구판 `archive/pre-rebuild-20261201`과 새 웹 통합 커밋 `0606a531`이다. 가장 먼저 되살릴 기능은 독립 시험 분할, 오답 확인, 분할 마스크 학습이다. 같은 자료로 다시 평가할 수 있어야 백본 변경이나 자동 탐색에 드는 비용을 판단할 수 있다.

## 모델별 대응

아래 구판 경로는 해당 태그의 `backend/engine/` 기준이다. 모델 목록은 `model_catalog.py`와 실제 생성 함수, 화면은 `src/renderer/components/training/`, 진입점은 `backend/api/routes_training.py` 및 계열별 라우트에서 확인했다. **웹**은 실제 HTTP 어댑터, **잔존**은 새 웹 밖의 구현, **삭제 번호**는 [삭제 지도](backend-removal-map.md)의 단계다. 번호가 있는 계획도 실행 여부는 현재 트리와 대조했다. 복원 기간은 담당 엔지니어 한 명이 기존 데이터 형식과 워커를 재사용할 때의 개발·통합 추정치다. 현장 자료 수집과 품질 승인은 별도다.

|계열과 구판 모델|기능과 확인된 한계|현재 상태와 복원 제안|
|---|---|---|
|분류 · DINOv3 ViT-S/B, ResNet18, ConvNeXt-Tiny, EfficientNet-B0 (`classification/model.py`, `model_backbones.py`)|사진별 종류 또는 OK/NG. 과거 ConvNeXt 시험 8장 정확도 0.25. 다른 두 후보의 이진 비교에서는 모두 정상 2장을 과검했다.|웹 EfficientNet-B0, 구판 선택지는 잔존. 만들기 고급에서 허용한 레시피별 클래스 순서·입력 정규화와 ONNX 재판정을 확인해 공개, 1~2주.|
|검출 · YOLO26n/s, Faster R-CNN MobileNetV3-Large-FPN 또는 ResNet50-FPN-v2 (`detection/model.py`)|축 정렬 상자, 클래스, 점수, NMS. 기존 학습 MobileNet의 ONNX reshape 실패와 출력 불일치가 기록됨.|웹 YOLOX-Tiny 416, 구판 모델 잔존. 다른 YOLOX 크기 또는 RT-DETR 후보부터 실제 상자 좌표·패딩·ORT 동등성을 검사, 1~3주.|
|영역 분할 · DINOv3 S/B, U-Net light/full, DeepLabV3 ResNet50/MobileNetV3 (`segmentation/model.py`)|픽셀별 클래스, 마스크·LabelMe 다각형 학습, 영역 지표. 모델 카탈로그보다 생성 함수 선택지가 넓다.|잔존. 사진과 이름표에 마스크 편집·저장, 만들기에 semantic 레시피, 확인에 원본 해상도 오버레이와 클래스별 IoU. 배경 ID 및 빈 마스크 왕복 포함 3~5주.|
|이상탐지 · PaDiM, PatchCore, DINO synthetic ViT-S/B/L (`anomaly/`, `anomaly_split.py`)|정상 특징 통계/메모리 재적합, 또는 정상 패치에 합성 결함을 넣어 학습. 이미지 점수와 위치 맵, 정상 보정. 픽셀 품질 평가는 독립 정답 마스크 필요.|잔존, 18단계는 선택 계획. 전용 레시피 없음. 기존 통계 적합기·맵·임계값 근거를 고급 검사 방식으로 연결, 2~4주.|
|패치 분류 · 분류와 같은 5종 (`patch_classification.py`, `patch_preparation.py`)|좌표·원본 해시를 묶어 패치 생성, 원본 기준 분할. DINO-S 고정 인코더, 시험 패치 12개 정확도 0.1667.|13·14 삭제. 구판 준비기와 좌표 재조합을 이식하고 분류 레시피를 내부에 사용. 겹치는 패치의 누수·경계 점수 검증, 3~5주.|
|OCR · CTC (`ocr.py`, `ocr_recipe.py`)|문자열 정답으로 단일 행 학습, 수평 영역 제안·여러 줄 순서·문자열 규칙. 손그림 시험 2장 CER/WER 0, 앞선 후보는 100%.|8·14 삭제. 문자집합·미등록 문자 처리와 줄 분리 계약을 이식. 산업 글꼴·반사 현장 평가 포함 전 개발 3~5주.|
|회전 검출 · rotated_detector, 로컬 YOLO OBB (`rotated_detection.py`, `yolo_obb_adapter.py`)|단일 회전 상자 및 다중 슬롯 모델, polygon 기준 평가. 합성 mAP50 0.03337, mAP50:95 0.006562.|9·14 삭제, 라벨 기하 잔존. 로컬 회귀기·회전 주석 이식, 각도·정점 순서·다중 객체 시험. 3~5주, OBB 가중치 별도 승인.|
|정방향 보정 · small_cnn_angle_v1 (`rotation.py`)|사람의 정방향 각도로 학습, 회전 후 후속 OCR 등에 전달. 합성 시험 4장 원형 MAE 9.9344°. 고정 90° 변환과 별개.|10·14 삭제. 각도 라벨과 워프·역좌표를 플로우 고급에 이식, 2~3주.|
|화질 개선 · paired enhancement (`enhancement.py`)|입력과 목표 사진 쌍으로 보정, 분류 전처리 연결. 합성 시험 2쌍 PSNR 26.14, SSIM 0.328.|11·14 삭제. 원본·목표 짝 검증, 개선 전후 최종 미검/과검 비교, 2~4주.|
|결함 GAN · 생성기/판별기 (`defect_gan.py`, `gan_adoption_comparison.py`)|실제 결함 crop으로 생성, 사람 검토 후 train에 채택, 실제 시험군으로 채택 효과 비교. 생성 이미지 자체를 독립 정답으로 쓰면 품질이 부풀려진다.|12·14 삭제. 생성·선별·출처·학습 전용 버전을 이식, 3~5주. 채택 전후 독립 평가가 선행 조건.|

측정값은 구판 `docs/verification/2026-10-04-remaining-integration-evidence.md`와 `docs/ocr-recognition-recipe.md`에 기록된 특정 실행이다. OCR은 준비·학습·평가·패키지 기록 연결까지 확인된 사례가 있고 분류·패치의 과거 기록 중에는 평가 연결이 빠진 사례도 있다(`docs/verification/model-lifecycle-evidence.md`). 구판 카탈로그 10개 모두 `quality_approved=False`. [현재 수용 기록](../STATUS.md)에도 현장 수용 완료는 0건이다.

### 실제 원본을 사용한 구판 10계열 공통 시험

구판 `docs/implementation-ledger/P08-training-engine.md`와 `P08-real-input-manifest.json`에는 실제 CPU 학습·평가·REST 재조회까지 10계열 모두 완료한 기록이 있다. 원본 88 JPEG·83 LabelMe 중 사진 6장의 64×64 crop 12개를 썼다. 정상은 결함 사진의 배경, OCR 문자는 고정 A, 정방향은 항등 회전으로 대체한 기능 시험이었다. 9개 적용 계열은 패키지로 crop을 실행했고 GAN은 생성 후보를 냈다.

|측정 대상|저장된 값과 의미|
|---|---|
|분류·검출·분할·패치|검증 loss 각각 0.5141, 15.2865, 0.9819, 0.6997. 손실 정의가 달라 모델 간 정확도 순위를 정할 수 없다.|
|이상탐지|이미지 AUROC 1.0. 독립된 현장 정상 사진을 넣은 평가가 필요하다.|
|회전 정렬·OCR|각도 MAE 142.11°, ±10° 이내 0%. OCR CER 3.0(300%), 완전 일치 0%. 다른 합성 자료의 좋은 점수와 함께 읽어야 한다.|
|회전 검출|평균 oriented IoU 0.5627, 평균 각도 오차 0.8613°. 다중 객체 AP와 별도다.|
|화질 개선|PSNR 25.16 → 24.55 dB, MSE 0.00305 → 0.00351. 해당 시험에서 개선 후 오차가 커졌다.|
|결함 GAN|RGB 통계 MMD 1.4952. 실제 결함의 재현성이나 생성 자료 채택 효과는 별도 비교가 필요하다.|

구판 기본 fast는 12 epoch·256px·batch 16·LR 0.001·patience 4, precision은 30 epoch·512px·batch 8·LR 0.0005·patience 8이었다(`trainer.py`). 자동 탐색은 수동 카탈로그보다 좁았다. 분류/분할은 DINO S/B, 검출은 YOLO26n/s, 이상은 DINO 합성의 패치 256/384 후보를 사용했다. LR·weight decay·배치·입력 크기·증강(none/photometric/industrial) 등 적용 가능한 차원만 열었다. `specialist_automated_trials.py`는 OCR small_cnn_bigru_ctc의 폭 64/128, 각도 CNN 폭 8/16/32, 고정 슬롯 회전 검출, rgb_residual_cnn, dcgan_defect_crop의 base channels 8/16을 등록했다. 다중 줄 OCR과 네이티브 OBB는 직접 작업대에서 실행해야 했다. `docs/pilot-model-matrix.md`에 기록된 별도 회전 CLI 합성 시험(16장, 20 epoch)의 MAE는 1.851°다.

## 사진에서 검사 배포까지

구판 근거의 파일명은 별도 표기가 없으면 같은 태그의 `backend/engine`에 있다. ‘잔존’ 행은 해당 코드를 제품 서비스로 노출하는 작업량을 적었다. 공통적으로 프로젝트·버전·사용자 권한을 v2에서 검사하고 작업 결과는 같은 네 화면에 돌아오게 한다.

|기능 · 구판 근거|제품에서 하던 일|현재 범위 → 복원 위치·일정·주요 위험|
|---|---|---|
|입력·준비 · `dataset_import_job.py`, `annotation_formats.py`, `input_preparation.py`, `numeric_preparation.py`|폴더·LabelMe·COCO·YOLO 가져오기, 미리보기·충돌 처리, ROI·90도 회전·밝기·대비·크기·제한 수치식 전처리.|웹은 파일·폴더 업로드, 이름표·검출 상자. 잔존 변환기를 사진 화면 고급에 연결, 2주. 가져오기 중단·재시도, 형상 좌표 대응 확인. DICOM 전용 입력은 3단계 삭제, 필요 시 디코더 및 배포 라이선스 별도 검토 후 이식.|
|버전·분할 · `heldout_splits.py`, `dataset_fingerprint.py`, `capture_groups.py`, 구판 API `routes_dataset_versions.py`|원본·라벨셋·split 스냅샷, train/val/test 비율, 동일 원본/그룹 분리, 비교 시 공통 시험군 고정.|웹 자동 분할·변경 후 과거 결과 표시. 비율·그룹·고정 버전 목록 및 선택은 잔존. 사진 화면에서 LOT/원본 그룹과 독립 시험 수를 확인, 2주.|
|라벨·초안 · `labeling_ai.py`, `foundation_labeling.py`, `label_candidate_providers.py`, `mask_exchange.py`|사용자 라벨에서 특징 분류기를 맞추고 재학습하는 검토 전용 보조 모델(`feature_labeling_jobs.py`), 학습 모델 제안·점수 필터, SAM2 점/박스, Grounding DINO 문구, 템플릿·VLM 후보, OpenCV 선택, 배치 검토·채택/거절·되돌리기, 마스크 교환.|수동 분류·검출 웹, 후보와 마스크는 잔존. 사진 화면에서 출처 있는 초안 레이어와 검토 큐를 먼저 제공, 2~4주. 가중치 SHA·사용권과 오프라인 설치 확인. 실제 Crack/Bow 12장에서 문구 TP 0/FP 18/FN 49, 정답 보조 클릭 SAM2 평균 IoU 0.2788. 구판 `docs/qa/2026-10-24-real-image-foundation-diagnostic.md`.|
|라벨 품질 · `annotation_quality.py`, `classification_label_quality.py`, `team_data.py`|gold 정답·일치도·분류 확률 기반 재검토 순위, 사람 검수·지침·작업 분배.|잔존. 사진 화면 검토함, 운영자와 검수자 권한 및 버전 충돌 방지 2~4주. 추천만으로 정답 변경 금지.|
|프리셋·수동 설정 · 구판 `backend/api/routes_training.py`, `trainer.py`, `model_backbones.py`|fast/precision, epoch 1~500, batch 1~128, LR, 크기 64~1024, patience, 장치·AMP·seed·사전학습 체크포인트, DINO head/partial/full과 해제 블록, 패치 크기/stride/개수.|웹 빠르게·꼼꼼하게만. 분류 5/25, 검출 1/25 epoch. 나머지는 잔존 또는 삭제 계열 전용. 만들기 고급에서 레시피별 유효 범위와 GPU 메모리 점검, 1~2주.|
|불균형·증강 · `classification/loss.py`, `augmentations.py`, `segmentation/losses.py`|train 빈도 역수 가중 CE, label smoothing 0.1, 분할용 손실, industrial crop/좌우·상하 반전/회전/광도 변환과 마스크·박스 동기화.|잔존, 현 웹 수동 조정 없음. 고급에 클래스별 train 수·손실/증강 미리보기, 레시피가 적용한 값 저장, 1~2주. 방향성 결함과 희소 클래스 성능 확인.|
|탐색 · `automated_trials.py`, `search_strategy.py`, `core_model_trials.py`|quick/search/fast_retrain, 결정적 후보 또는 Optuna 5 TPE ask/tell, val_loss 또는 지연 포함 목적, 후보별 기록·승자. 검증된 pruning 없음.|코어 잔존, 특수 runner 14·원격 15 삭제. 고급에서 예산·시험 횟수·고정 split·중지·승자 이유 표시, 2~4주. 최종 test를 탐색에서 제외.|
|이어 학습 · `warm_start.py`, `training_resume.py`, `specialized_warm_start.py`|이전 모델 가중치 초기화와 optimizer·scheduler·AMP·RNG·early stopping 상태 복원 분리. 통계 모델은 재적합. CUDA 정확 복원 구성 시험과 전 제품 지원 구별.|코어 잔존, 특수 14 삭제. 모델 버전·클래스 순서·입력 해시와 엔진 버전이 맞을 때만 지원, 2~3주. ONNX 추론 파일 외에 학습 체크포인트 필요.|
|실행 자원 · `local_training_worker.py`, `job_store.py`, `distributed_training.py`, 구판 `backend/remote/coordinator.py`|CPU/CUDA·지원 Mac MPS, 예약·우선순위·시간 제한·대기열, SSH 선택/전송·원격 관측·분산 학습. 원격 AutoDL은 단일 CPU/CUDA 워커.|웹 서버 로컬 작업 접수·상태·취소, 자원 상세 잔존. SSH·DDP 15 삭제. 고급 장치/예약 2주, 외부 워커 재도입 4~8주. 인증·원본 전송·단절 후 소유권·VRAM 해제 확인.|
|평가 · `evaluation_history.py`, `comparison_jobs.py`, `zero_escape_analyzer.py`, `classification/gradcam.py`, 구판 API `routes_evaluation.py`|혼동 행렬, 오답·미검/과검 사진, Grad-CAM·이상 맵·분할 오버레이, 공통 정답의 모델 비교, 임계값별 미검/과검·무미검 탐색, 평가 이력·보고서.|웹 분류 오답·검출 found/missed/false, 결과 API의 분류 혼동 행렬. 임계값 쓰기는 project PATCH에 있음. 맵·비교·보정 미리보기·보고서 잔존. 확인 화면 고급에 분모와 stale 표시, 2~4주.|
|검사 흐름 · `flowchart_engine.py`, `flow_operators.py`, `flow_partial_runs.py`, `geometry_measurement.py`, `inspection_service.py`|다단 모델/전처리/ROI/측정/판정 노드, 조건·필수 객체 수, 부분 실행·디버그·전체 평가, 단건/배치 검사와 결과 검토.|웹 모델 한 장 판정. 그래프·배치 핵심 잔존, 장치·서비스 7 삭제. 확인 화면의 폴더 일괄 작업부터 2~3주, 고급 그래프·좌표 원복·판정 재현 3~5주.|
|내보내기 · `exporter.py`, `flow_package.py`, `openvino_runtime.py`, `native_sdk.py`|ONNX/TorchScript와 추론 코드·클래스·임계값, 플로우 실행 패키지와 결과 비교, OpenVINO 최적화 및 대상 런타임 검증. 계열·정밀도 조합마다 제한.|웹 내부 ORT 모델, 다운로드·패키지는 잔존. 고급에서 라이선스 명세와 새 프로세스 재추론까지 2~4주. 관리 업데이트·런타임 팩·네이티브 SDK는 4~6 삭제, 각각 대상 OS 재검증 필요.|
|협업·운영 · `shared_accounts.py`, `team_data.py`, `shared_scheduler.py`, `model_deployments.py`|공유 프로젝트·역할, 검수 이력·작업 큐, 모델 채택/배포 이력. 외부 Geti 플랫폼 연동은 별도 제품 통합.|계정·팀 코드는 잔존(17은 계획), 새 웹 개발 프록시는 사용자 구분 없음. 팀 권한을 먼저 v2로 연결 2~4주. 외부 Geti 플랫폼은 1 삭제, 연동 복구 시 서버 호환·관리권한 별도. GPT 2 삭제는 [도우미 설계](assistant-design.md) 참조.|

## 서버 설치본과 라이선스

개발 서버의 `$MODU_GETITUNE_PYTHON`에서 `importlib.metadata.distribution("getitune")`의 버전과 `getitune/recipe/**/*.yaml`, `getitune.types.task.TaskType`을 읽었다. 0.4.0 CPU 설치본의 enum은 MULTI_CLASS_CLS, MULTI_LABEL_CLS, DETECTION, INSTANCE_SEGMENTATION, SEMANTIC_SEGMENTATION, KEYPOINT_DETECTION 여섯 개다. 레시피 파일 존재까지 확인했고 이 조사에서 모델을 실행하지 않았다.

|설치된 작업|레시피에서 확인한 선택지|
|---|---|
|단일/복수 라벨 분류|ConvNeXtV2 atto/base/large, DINOv2, DINOv3 ConvNeXt·ViT, EfficientNet B0/B3/V2, MobileNetV3-Large, timm generic, ViT B16/tiny, YOLO26 분류|
|축 정렬 검출|ATSS·SSD MobileNetV2, DEIM/D-FINE·DEIMv2, EdgeCrafter, RF-DETR, RT-DETR/v2, YOLO11/12/26, YOLOX tiny/s/l/x. 일부 tile 변형|
|인스턴스 분할|EoMT, Mask2Former Swin, Mask R-CNN EfficientNet/ResNet/Swin, RF-DETR-seg, RTMDet-inst, YOLO11/26-seg|
|시맨틱 분할|DINOv2, LiteHRNet 18/s/x, SegFormer-B0, SegNeXt b/s/t, YOLO26-sem. 일부 tile 변형|
|키포인트|RTMPose-Tiny. 구판 회전 상자·정방향 회귀와 출력 정의가 다름.|

각 계열에는 openvino_model 설정도 있다. 특수 6계열과 이상탐지에는 직접 대응하는 학습 레시피가 없다. GetiTune 코드의 Apache-2.0만으로 종속 패키지·체크포인트·학습 데이터의 고객 배포권을 판단할 수 없다. 허용 목록에 코드·버전·모델 출처·가중치 해시·라이선스·배포 방법을 등록한다. 특히 구판 Ultralytics 경로의 AGPL/상용 조건, DINOv3 가중치 별도 조건, Linux OpenCV/FFmpeg 구성, 오프라인 반입 권한을 검토한다. 자체 구현 이식도 해당 태그의 third_party 고지와 런타임 종속성을 승계한다. [엔진 기록](engine-getitune.md)

## 복원 순서 제안

1. **같은 결과를 다시 볼 수 있게 한다.** 사용자별 접근, 확정 라벨·독립 split·데이터 버전과 작업 원장을 고정한다. 세 번째 기본 작업인 마스크 분할을 연결하고 세 작업 모두 새 사진 한 장을 판정한다.
2. **틀린 이유를 찾고 고친다.** 클래스별 지표, 미검·과검, 임계값 미리보기, 초안/검토 큐, 팀 검수와 맵을 제공한다. 현장 담당자가 이전 모델과 같은 LOT로 평가한다.
3. **더 좋은 후보를 적은 비용으로 찾는다.** 백본·증강·불균형·warm start·예산 있는 HPO·장치 예약을 고급에 묶는다. 원격 실행은 로컬 취소와 재시작을 검증한 뒤 추가한다.
4. **검사를 반복 운용한다.** ROI·폴더 일괄·플로우 평가와 패키지 재추론을 연결한 뒤 이상탐지·패치부터 수요별 특수 계열을 올린다. OCR·회전·개선·GAN은 각각의 정답과 품질 측정이 준비된 순서로 복원한다. 각 단계의 새 API는 도우미와 수동 UI가 동시에 사용한다.
