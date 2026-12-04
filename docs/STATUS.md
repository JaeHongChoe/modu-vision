# 모두비전 제품 상태

2026년 12월 3일 · `rebuild/web-simple` 기준 `8e3ef82e`

모두비전은 팀이 사진으로 검사 모델을 만들고 사람이 현장 판정을 확인하는 자체 호스팅 도구입니다. Linux의 Python 서버에 브라우저로 접속합니다. 새 제품의 설치 경로는 `deploy/install`과 `deploy/run`이며 Electron은 이전 제품 경로입니다. 세 가지 기본 검사는 사진 전체의 **양품/불량 분류**, 박스로 찾는 **불량 위치 검출**, 윤곽을 칠하는 **결함 영역 분할**입니다. 서버는 GetiTune 등 오픈소스 엔진을 사용합니다. [설치와 운영](deploy.md) · [첫 사용](manual/quick-start.md)

## 처음 맡은 사람이 하는 일

| 화면 | 하는 일 | 확인 근거 |
|---|---|---|
| 시작 (`오늘`) | 담당자 현장 알림, `재검 확인`, `이름표 확인`, `이어하기`(자동 합격 보류/허용 표시·`더보기` 메뉴), `새 검사`(`샘플로 시작` 포함)를 엽니다. 관리자 메뉴는 `계정 메뉴 → 관리 → 사용자`이며 로그인 아이디와 표시 이름을 따로 관리합니다. | 실제 HTTPS 로그인·역할·프로젝트 생성, 홈 요약 교정 `4730b698`, 표시 이름 추가 `8e3ef82e`(`backend/tests/test_team_server.py`). |
| 사진과 이름표 | 사진·폴더를 올리고 분류 이름표, 박스, 마스크를 검수합니다. 기존 이름표를 미리 보고 적용하며 고객 이름표 문자열(한글·기호 등)을 경로와 분리해 보관하고, 경계를 벗어난 박스·다각형은 잘라 가져오거나 제외 대상을 미리보기에 표시합니다. | YOLO 12장 가져오기·분할 편집, 중복·상태 교정 `c9212d26`, 고객 이름표·박스 자르기 `8e3ef82e`(`backend/tests/test_api_v2_label_exchange.py`). |
| 학습 | 첫 모델은 `학습 시작`으로 접수합니다. 검출·분할은 승인된 사전 학습 파일이 없으면 학습 전에 경고를 띄웁니다. 고급 학습에서 설정을 고르며 시작 뒤 편집은 다음 학습에 반영됩니다. 중지는 작업자 종료와 장치 반납까지 확인합니다. | `5e00b31e`의 CPU 전체 백엔드 6,427 통과(`run_backend_tests.sh`), 여섯 과제의 준비 중 중지 시험 `a9855329`, 사전 학습 경고·인벤토리 시험 `3873ff8c`·`6b563482`. [검출·분할 기본값](rebuild/detection-segmentation-defaults.md#요약-2026-12-03-마감) |
| 확인하고 쓰기 | 고정된 검증·시험 결과와 오판정 사진, 축약된 `자동 합격` 카드를 보고 새 사진, 일회성 폴더, 실시간 감시로 검사합니다. 사람이 판정을 확정·되돌리며, 보류 중에도 같은 근거의 이전 사람 판정을 이어받습니다. 지원 모델은 ONNX ZIP으로 전달할 수 있습니다. | `5e00b31e`의 실제 백엔드 브라우저 시험 `test:e2e:http` 36 통과(검출 이어받기 `review-state.spec.ts` 포함), `e2e/field-evidence.spec.ts` 4 통과, 도우미 ONNX ZIP 시험. [도우미 여정](rebuild/assistant-qualification.md#시험-자료와-범위) |

관리에는 사용자, 감시 폴더, GPU(검출·분할 사전 학습 파일 상태 포함), 라인 연동과 결정 기록이 있습니다. 프로젝트 설정에서 자동 합격 기준, 접근 권한과 확인 작업을 관리합니다. 추가 작업에는 사전 박스, SAM 마스크 제안, 이상 영역·원본 패치, OCR, 회전 검출, 합성 결함, 화질 개선이 있습니다. 화면·API 동작과 현장 품질은 각각 확인합니다. [관리자 안내](manual/administrator.md) · [자동 합격이 열리기까지](manual/auto-pass.md) · [기능별 한계](manual/limits.md) · [API 계약](rebuild/api-v2.md)

## 자동 합격의 기준과 실제 작업량

**불량을 합격시키는 일은 허용할 수 없고 추가 재검은 감수합니다.** 새 양불 분류, 불량을 검증한 이상 영역, 검출·분할 모델은 지정 모델과 고정 합격선별로 `따로 확인한 불량`의 단측 95% 상한을 계산합니다. 기본 `목표 미검률`은 5%이며 놓친 불량이 0건이면 59묶음에서 처음 자동 합격이 열립니다. 같은 부품의 여러 컷은 한 묶음으로 세며, 보류 중 현장에서 확인한 불량이 들어온 순서대로 근거에 쌓입니다. 보류 중에도 사진·모델·합격선·판정 기준이 모두 같으면 이전 사람 판정을 이어받습니다(`171ceae2`, `backend/tests/test_inspection_carry.py`). 열린 뒤에도 기본 5%(또는 `두 사람 확인` 비율 중 큰 값)의 무작위 `표본 확인`을 유지하고, 표본이나 현장에서 놓친 불량이 확인되면 자동 합격을 다시 닫고 홈 알림과 웹훅에 기록합니다(`9a564ab3`, `backend/tests/test_field_evidence.py`). [현장 확인 기준](rebuild/field-evidence.md) · [자동 합격이 열리기까지](manual/auto-pass.md)

- **양불 분류 기본값.** 두 이름표가 실제 학습 분할에 있고 학습 사진이 최대 5,195장이며 엔진과 허용된 ResNet-18 파일이 있으면 동결 특징의 `빠른 분류`를 씁니다. 이어 학습과 위치 설명은 미지원입니다. 그 밖의 경우 기존 미세조정을 사용합니다. VisA 품목별 독립 시험에서 평균 이미지 AUROC는 기존 0.6543에서 0.9679로 올랐습니다. 최종 정책은 양품 3,848장·불량 480장에서 미검 0, 양품 과검 30, 재검 3,984장이었습니다. 같은 공개 데이터의 **12품목 통합 프로젝트** 실험에서는 보류(12·30묶음) 때 미검 0·재검 3,955장, 허용(60·120묶음) 때 **미검 6/480**·재검 2,655장이었습니다. 5% 심사 통과는 무미검 보증이 아닙니다. [분류 심사와 5,195장 검증](rebuild/quality-defaults.md)
- **현장 확인과 표본 확인 재생.** VisA 12품목 단일 모델 재생에서는 검증 0/12에서 시작해 411번째 사람 확인에서 자동 합격이 열렸고, 이후 무작위 표본 188묶음 중 불량 26묶음에서 1개를 놓쳐 최종 1/85(상한 5.46%)로 다시 보류됐습니다. 품목별 모델은 모든 시험 사진을 확인해도 열리지 않았습니다(최대 52묶음). [품목별 재생과 양품 전용 설정](rebuild/field-evidence.md)
- **검출·분할 기본값과 초기화.** 검출(YOLOX-Tiny)과 분할(SegNeXt-T)은 서버에 둔 승인 사전 학습 파일(SHA-256 대조, 번들·자동 다운로드 없음)로 시작하고, 파일이 없으면 학습 전 경고와 함께 처음부터 학습하며 그 모델은 자동으로 합격을 열 수 없습니다. 처음부터 학습한 YOLOX가 모든 위치에 같은 점수를 내던 학습 결함(헤드 사전확률 0, 학습률 2e-9까지 감소)을 고쳤습니다(`d976dc6d`, `backend/tests/test_yolox_scratch_start.py`). 오검 폭주는 사라졌지만 위치 적중은 그대로 낮습니다(검증 10칸 합계 처음부터 8/59장, 사전 학습 22/59장). 분할은 세라믹 검증에서 두 초기화가 비슷했고 VisA 검증에서는 MSCAN-T 사전 학습이 0을 냈습니다. 모든 수치는 모델 선택에 쓴 검증 사진 기준이며 독립 시험은 열지 않았습니다. [검출·분할 기본값과 측정](rebuild/detection-segmentation-defaults.md#요약-2026-12-03-마감)
- **이상 영역 기본값.** PatchCore는 장치와 사진 크기에 따라 전체 사진·타일·결합을 선택합니다. 조건을 만족하는 새 GPU 전체 사진 512픽셀 Wide-ResNet-50-2 모델은 특징 예산을 확대합니다. VisA 공식 1클래스의 5시드 대조에서 평균 AUROC 0.9369→0.9434, 같은 candle 사진의 CPU 경과 시간 291→410ms, 추가 메모리 306→622MiB였습니다. 별도 독립 교차 시험에서 양품만 보정하면 불량 480장 중 90장이 합격했습니다. 양품만 시작 기본값은 `미검증 상태에서 합격 허용`이며 첫 놓친 불량이 확인되면 보류로 전환됩니다. 불량 근거를 넣은 품목별 정책에서는 미검 0·양품 과검 8·재검 607장이었고, 그 대기열의 상위 25%만 보면 불량 97장이 남습니다. [공개 평가](rebuild/public-inspection-results.md) · [기본 설정](rebuild/quality-defaults.md) · [예산과 재검 수율](rebuild/quality-followup.md)
- **비공개 데이터 C (출하 검사)의 실패.** (비공개 데이터이며 배포하지 않습니다.) 독립 시험 양품 27장·불량 31장 전부 재검이었고 이미지 AUROC 0.1840, 앞 15장에 불량 4장이었습니다. 지도 재생에서 마스크가 있는 불량 24장 모두 최고점이 결함 밖에 있었습니다. 같은 모델에서 전체 사진 점수만 쓰면 원래 시험 AUROC는 0.6033, 양품 다섯 그룹 비교에서는 0.5368이었습니다. 동일 조건의 신규 표본 근거가 필요합니다. 비공개 데이터 A (세라믹 부품) 분할에서도 별도 시험 결함 22개를 모두 놓쳤습니다. [비공개 데이터 C 원인 재생](rebuild/quality-followup.md#비공개-데이터-c의-조건) · [독립 표본 수](rebuild/quality-defaults.md#비공개-데이터-c의-독립-표본-수) · [비공개 데이터 A 분할](rebuild/segmentation-real-data.md)

## 어디까지 검증했나

| 근거 | 확인 범위와 남은 경계 |
|---|---|
| **독립 팀 인수 및 복원 시험** | 생성 사진으로 신규 설치·로그인·세 과제·작업자·라인 SDK를 확인했습니다. 경로 변경 복원 오류를 수정했고(`a459edd6`), 별도 시험에서 한글·공백 포함 새 경로 복원(6.72초)과 새 프로세스의 세 과제 열기·분류 재판정·결정 기록·예약 해제를 확인했습니다(사진 18장, 이름표 4개, 분류 모델 1개, 판정 1건 일치). 현장 데이터·다른 물리 호스트·TLS·GPU 추론은 범위 밖이며 현장 인수 판단은 보류입니다. [복원 시험과 범위](rebuild/team-relocation.md) |
| **백엔드와 웹 회귀** | `5e00b31e`(`110e6c8b`) 기준 CPU 전체 백엔드 `scripts/rebuild/run_backend_tests.sh` **6,427 통과·62 건너뜀·0 실패**, 두 타입 생성기 `--check` 통과, `web/` 타입·린트·단위 **516 통과**·빌드, 가짜 브라우저 **161 통과·28 건너뜀**, 실제 백엔드 `test:e2e:http` **36 통과·4 건너뜀·0 실패**(검출 이어받기 `review-state.spec.ts` 포함). 이후 병합된 `9a564ab3`(홈 열림 알림·가중치 결과·검증 재현율)과 `8e3ef82e`(표시 이름·고객 이름표·박스 자르기)는 각 단위·계약 시험(`test_field_evidence.py`, `test_dense_training_receipts.py`, `test_team_server.py`, `test_api_v2_label_exchange.py`)을 포함합니다. [검출·분할 검증](rebuild/detection-segmentation-defaults.md#요약-2026-12-03-마감) |
| **보안·배포** | 12월 3일까지 기록된 보안 점검의 권한·한도·수신기·잠금 의존성·복원 검증과 후속 750 통과·17 건너뜀(`3b60e9f8`). 오프라인 CPU·CUDA 설치 및 네트워크 차단 제품 설치 단계의 OCI 빌드를 확인했습니다. 보안 잔여 권고와 고객 배포 차단은 각각의 기록을 따릅니다. [보안 검토](rebuild/security-review.md) · [오프라인 시험](rebuild/offline-delivery.md#개발-서버-검증-기록) |
| **라인·도우미** | Python SDK 재시도·멱등성, C++ 예제, Modbus TCP·OPC UA 모의 장치와 5,000장 검사·재시작 근거가 있습니다. 도우미는 임시 팀 서버에서 모의 공급자와 승인·권한·데이터 경계를 확인했습니다. [라인 시험](rebuild/line-gateway.md) · [부하·복구](rebuild/backend-reliability-scale.md) · [도우미 검증](rebuild/assistant-qualification.md) |

2차 UX 검토의 주요 지적(자동 합격 카드 축약 710→120 px, 일하는 화면의 보류 한 줄, `오늘`의 재검/이름표 분리, `프로젝트 설정`으로 목표·먼저 허용 이동, 좁은 화면의 도우미 닫힘, 가짜 어댑터의 보류 반영)은 `c6d5980a`와 `c8f8850d`에서 반영했습니다.

## 아직 실행하거나 승인하지 않은 항목

- **실제 GPT 공급자** 왕복 및 자유 요청 품질, **개인별 ChatGPT 로그인**과 실계정 연결. [회사 공급자 재생](rebuild/assistant-qualification.md#회사-공급자로-재생) · [개인 로그인 실험](rebuild/assistant-chatgpt-login.md)
- **C# 클라이언트 빌드·실행**, **실물 PLC** 및 실제 카메라·배출기·MES를 통한 시운전. [라인 인수](rebuild/line-gateway.md)
- **고객용 오프라인 묶음**의 배포. SBOM의 라이선스 검토 표시 **332건(패키지 이름 기준 70개)**이 승인 문턱을 막고 있습니다. 내부 설치 시험과 고객 전달 승인은 별개입니다. [차단 항목](rebuild/offline-delivery.md#이번-빌드에서-차단한-항목)
- **사전학습 가중치 이용 결정**. 파일·파생 모델·재배포 고지의 허용 범위를 책임자가 승인해야 합니다. [가중치 이용 조건](#가중치-이용-조건)
- **자동 출하 파일럿**. 실제 사이트·제품의 독립 표본에서 놓친 불량과 재검 처리량, 승인 책임, 통신 실패 시 수동 대체까지 확인할 근거가 남았습니다.
- **검출·분할 300·1,000장 및 독립 시험 개봉**. 현재 수치는 50·100장 검증 기준이며 VisA 사전 학습 분할의 0 결과 원인과 낮은 학습률 후보 측정이 남았습니다. [검출·분할 기본값](rebuild/detection-segmentation-defaults.md#요약-2026-12-03-마감)

## 가중치 이용 조건

게시자가 제공한 파일·코드의 표기를 기록했습니다. 저장소의 코드 라이선스, 원 학습 데이터의 권리, 변환·추가 학습 모델 전달 및 배포 이미지의 의무는 각각 검토 대상입니다.

| 파일 | 게시자 | 확인한 표기 | 운영 책임자가 확인할 사항 |
|---|---|---|---|
| `efficientnet_b0-0752-0e386130.pth.zip` | OSMR/pytorchcv | 저장소 MIT | 릴리스 파일 및 파생 가중치 권리의 직접 고지 없음 |
| `efficientnet_b3_rwightman-b3899882.pth` | PyTorch/torchvision, Ross Wightman | torchvision 코드 BSD-3-Clause | 해당 가중치의 직접 고지와 파생·재배포 범위 확인 |
| [yolox_tiny_8x8.pth](https://storage.openvinotoolkit.org/repositories/openvino_training_extensions/models/object_detection/v2/yolox_tiny_8x8.pth) | OpenVINO | 원본 YOLOX·별도 FP16 IR Apache-2.0 | SHA-256 `4ff3b67e005a6356a5794f5fbc42b133e077aa30ddcb0449b2153cfd953a0030`. 검출 기본값의 초기화. 운영자가 직접 설치하며 번들·자동 다운로드하지 않는다. 학습 직전 해시를 대조하고 관리 > GPU에 상태를 표시한다. 해당 PyTorch 파일의 직접 재배포 고지 미확인, 소유자 결정 대기 |
| `yolox_s_8x8_300e_coco_20211121_095711-4592a793.pth` | OpenMMLab | 코드 Apache-2.0 | 해당 파일·파생물과 재배포 조건 |
| [mscan_t_20230227-119e8c9f.pth](https://download.openmmlab.com/mmsegmentation/v0.5/pretrain/segnext/mscan_t_20230227-119e8c9f.pth) | OpenMMLab | SegNeXt 컬렉션 Apache-2.0, 50,432,382바이트 검증 | SHA-256 `119e8c9f4479cb5ed7906c26adc3c9fe722d5c5fff63651549669bff941d11c4`. 분할 기본값의 초기화. 설치·해시 대조·상태 표시는 YOLOX-Tiny와 같다. VisA 검증에서는 처음부터 학습보다 낮았다. 백본 파일의 직접 재배포 고지 미확인, 소유자 결정 대기 |
| SegNeXt-S 레시피 MSCAN-S 백본 | OpenMMLab | SegNeXt 컬렉션 Apache-2.0 | 실제 다운로드 파일·해시와 백본 자체의 고지 확인 |
| `resnet18.a1.safetensors` | timm/Hugging Face | 모델 카드 Apache-2.0 | 배포 고지와 원 학습 자료 관련 권리 범위 |
| `resnet34.a1.safetensors` | timm/Hugging Face | 모델 카드 Apache-2.0 | 배포 고지와 원 학습 자료 관련 권리 범위 |
| `vit_small_patch14_reg4_dinov2.lvd142m.safetensors` | timm, Meta DINOv2 | Apache-2.0 | 변환 배포본의 고지 및 파생물 전달 |
| `vit_base_patch14_reg4_dinov2.lvd142m.safetensors` | timm, Meta DINOv2 | Apache-2.0 | 변환 배포본의 고지 및 파생물 전달 |
| `det.onnx` | PaddlePaddle | 모델 카드 Apache-2.0 | 모바일 검출기 고지를 ZIP과 설치 저장소에 유지 |
| `rec.onnx` | PaddlePaddle | 모델 카드 Apache-2.0 | 한국어 인식기 파생 ONNX의 고지 |
| `rec.yml` | PaddlePaddle | 같은 배포 저장소 Apache-2.0 | 한국어 사전 동봉 범위와 고지 |
| `server_det.onnx` | PaddlePaddle | 모델 카드 Apache-2.0 | 서버 검출기 고지를 ZIP과 설치 저장소에 유지 |
| `server_rec.onnx` | PaddlePaddle | 모델 카드 Apache-2.0 | 서버 인식기 배포 고지 |
| `server_rec.yml` | PaddlePaddle | 같은 배포 저장소 Apache-2.0 | 서버 사전 동봉 범위와 고지 |
| `LibreRFDETRn-obb.pt` | LibreYOLO | CC BY 4.0 | 기반 가중치 계보, LICENSE·NOTICE·변환/추가 학습 표기를 포함한 고객 전달 방식 |
| `RealESRNet_x4plus.safetensors` 및 로컬 변환 `RealESRNet.onnx` | Kornia, 원 제작 Xintao Wang | BSD-3-Clause | 저작권·고지 승계와 그래프·패키지 배송 조건 |

미탑재 LibreRTDETRv2s-obb의 DOTA 자료 제한과 현재 LibreYOLO의 학습 거절은 별도 검토 결과입니다. Linux 배포물의 FFmpeg·PyAV/OpenCV와 CUDA 구성 요소의 조건도 가중치 검토와 별개로 남아 있습니다. [GetiTune 및 패키지 실사](../spikes/getitune/README.md) · [PatchCore](rebuild/anomaly-real-data.md#구현과-재현) · [패치](rebuild/patch-classification.md#코드와-가중치-이용-조건) · [OCR](rebuild/ocr.md) · [회전 검출](rebuild/oriented-detection.md) · [화질 개선](rebuild/image-enhancement.md)
