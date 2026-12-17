# 회전 박스 검출과 부품 축 정렬

**단어 하나를 잘라 찍은 실제 사진에서는 RF-DETR Nano가 회전 IoU 0.5로 시험 단어 51개를 모두 찾았다(사진당 오검출 3개 예산).** 영수증 전체와 여러 단어가 있는 원본 사진에서는 대부분의 단어를 놓쳤다. 단색 배경의 단일 부품 축 정렬은 기존 YOLOX 방식이 더 정확했다. 두 모델 모두 작업자 검토용이며 실제 부품 피킹과 360° 정방향 크롭은 검증되지 않았다.

## RF-DETR Nano 회전 박스

위치 검출 프로젝트의 학습 카탈로그에 `rfdetr_nano_obb`를 추가했다. 검수된 모든 양성 박스에 회전 라벨이 있어야 한다. 버전이 고정된 LibreYOLO 학습기가 별도 프로세스에서 네 꼭짓점 라벨과 기존 학습·검증 분할을 사용한다. 입력은 384×384, 기본값은 8에포크와 배치 4다. 검증 mAP50-95가 가장 높은 체크포인트를 ONNX로 내보낸다. 기존 모델의 이어 학습과 임의 입력 크기는 지원하지 않는다. 설치는 [서버 배포 안내](../deploy.md)를 참조한다.

서버와 내보낸 패키지는 같은 ONNX Runtime 디코더를 사용한다. 정사각형 학습 좌표의 네 꼭짓점을 원본 해상도로 되돌린 뒤 최소 면적 사각형을 다시 구한다. 후보의 점수는 검출 확신도이며 각도 오차를 보정한 확률은 아니다. 잘린 박스의 축 확신도는 0이다. 방향 라벨이 있으면 별도 머리 점수를 긴 축에 투영한다. 방향 예측이나 낮은 점수로 상자의 위치를 바꾸지 않는다. 단일 부품 축 정렬과 방향 재검 정책은 기존 모델과 같다.

### 코드·초기 가중치·검증 자료의 출처

| 파일 또는 구성요소 | 확인한 이용 조건 |
|---|---|
| LibreYOLO 1.8.0 wheel의 `LICENSE`, `THIRD_PARTY_NOTICES.txt` | 2026-11-15 배포. wheel SHA-256은 `3dc504a437527ac5f6fb3ba7f242d266495fe38a5948f3fdd22c2e4eefbdf2bd`다. 기본 코드 MIT. RF-DETR 포트는 Roboflow의 Apache-2.0 코드에서 파생했다. GPU 학습의 torch-hungarian 0.1.0rc0도 Apache-2.0이다. 현재 서버 PyTorch 2.14.0+cu130, torchvision 0.29.0+cu130, transformers 5.24.1에서 학습과 내보내기를 실행했다. [배포본](https://pypi.org/project/libreyolo/1.8.0/) |
| `LibreRFDETRn-obb.pt` | 리비전 `98f79153b6fe4b17d997af88729c6f4113d0afd7`, SHA-256 `3d259462916d07ec32c0c777eae8f48986497df625e8830070e80ab4fb1bccf2`. 배포자는 RF-DETR/LW-DETR 기반 가중치에 CC BY 4.0 UAV 차량 사진으로 추가 학습했으며 DOTA는 쓰지 않았다고 명시한다. 이 파일은 CC BY 4.0이고 출처·수정 내역을 표시해야 한다. 배포자는 개발용 실험 가중치로 분류한다. [모델 카드](https://huggingface.co/LibreYOLO/LibreRFDETRn-obb/blob/98f79153b6fe4b17d997af88729c6f4113d0afd7/README.md) · [LICENSE](https://huggingface.co/LibreYOLO/LibreRFDETRn-obb/blob/98f79153b6fe4b17d997af88729c6f4113d0afd7/LICENSE) · [NOTICE](https://huggingface.co/LibreYOLO/LibreRFDETRn-obb/blob/98f79153b6fe4b17d997af88729c6f4113d0afd7/NOTICE) |
| 검토한 대안 | RTMDet-R과 Oriented R-CNN은 같은 MMRotate/MMCV 계열이다. Python 3.13에서 요구 범위 `mmcv>=2.0.0rc4,<2.1`의 바이너리 설치 해석이 실패했고 cu130/torch2.14 공식 인덱스는 404였다. GetiTune 설치본에 회전 검출 레시피가 없었다. LibreRTDETRv2s-obb는 서버에서 로드되지만 LibreYOLO 1.8.0이 OBB 학습을 명시적으로 거부한다. 가중치의 게시 조건은 Apache-2.0이나 원 학습 자료 DOTA의 제한과 관련한 상용 이용 문제는 미확인으로 남겼다. 제품 학습에는 사용하지 않았다. [RT-DETRv2 카드](https://huggingface.co/LibreYOLO/LibreRTDETRv2s-obb) |
| 외부 시험 자료 | DOTA는 이미지와 주석 모두 학술 전용, HRSC2016은 사진을 과학 연구로 한정한다. 두 데이터셋을 내려받거나 평가하지 않았다. TextOCR 공식 검증 주석(CC BY 4.0)과 Open Images 사진 중 메타데이터가 CC BY 2.0이고 회전이 0인 ID를 정렬해 첫 24장을 사용했다. 저자·원본 URL·허락은 서버 `attribution.json`에 보관했다. [DOTA](https://captain-whu.github.io/DOTA/dataset.html) · [HRSC2016](https://www.kaggle.com/datasets/guofeng/hrsc2016) · [TextOCR](https://textvqa.org/textocr/dataset/) · [Open Images](https://storage.googleapis.com/openimages/web/factsfigures_v7.html) |

### 같은 사진을 세 모델에 입력한 결과

재현율은 **클래스가 같고 회전 IoU ≥0.5인 일대일 대응** 기준이다. 중복·위치만 맞은 후보도 오검출에 넣어 사진당 1·3·5개 예산을 각각 적용했다. 표는 CPU ONNX 시험 곡선이며 운영 기준에서의 성능과 구분한다. 각도는 기존 문서와 같은 위치 적중 기준, 사진당 오검출 3개에서 대응된 축의 중앙값이다. 시간은 CPU 4스레드 및 단일 GPU에서 세션을 재사용하고 각 경로를 예열한 뒤 입력 디코딩·전처리·추론·후처리를 측정했다.

| 시험 자료 | 모델 | 회전 재현율 FP≤1 / ≤3 / ≤5 | 각도 중앙값 | CPU / GPU ms |
|---|---|---:|---:|---:|
| 단일 합성 32장 | 축 평행 | .156 / .156 / .156 | 27.25° | 14.7 / 3.0 |
| | 기존 회전 | 1 / 1 / 1 | 0.35° | 14.9 / 3.3 |
| | RF-DETR | .938 / .938 / .938 | 2.05° | 103.9 / 4.9 |
| 혼잡 합성 24장 | 축 평행 | .154 / .250 / .346 | 26.83° | 23.2 / 7.1 |
| | 기존 회전 | .346 / .462 / .615 | 2.27° | 43.2 / 15.4 |
| | RF-DETR | 1 / 1 / 1 | 2.08° | 108.3 / 5.4 |
| COCO-Text 단어 크롭 51장 | 축 평행 | 0 / 0 / 0 | 2.55° | 34.5 / 22.7 |
| | 기존 회전 | 0 / 0 / 0 | 8.61° | 47.6 / 30.9 |
| | RF-DETR | .980 / 1 / 1 | 2.43° | 100.9 / 5.9 |
| CORD 전체 영수증 32장, 710단어 | 축 평행 | 0 / 0 / 0 | 0.00° | 54.2 / 44.9 |
| | 기존 회전 | 0 / 0 / 0 | 5.38° | 66.5 / 53.1 |
| | RF-DETR | 0 / .004 / .030 | 3.37° | 115.8 / 35.1 |
| TextOCR 전체 사진 24장, 1,512단어 | 축 평행 | 0 / 0 / 0 | 1.42° | 32.2 / 25.5 |
| | 기존 회전 | 0 / 0 / 0 | 4.22° | 40.8 / 30.5 |
| | RF-DETR | .002 / .005 / .005 | 2.81° | 113.9 / 11.7 |

RF-DETR은 기존 분할에 합성 15에포크, COCO-Text 8에포크로 학습했다. 초기 가중치와 입력 해상도가 기존 모델과 달라 구조 변경만의 효과를 추정할 수 없다. CORD와 TextOCR는 COCO-Text 크롭 학습 모델을 그대로 적용했다. PyTorch와 CPU ONNX가 COCO-Text 시험 사진 첫 12장의 점수 0.1 이상 후보 16개에서 같은 클래스를 냈다. 박스 간 최소 회전 IoU는 0.999958, 최대 점수 차이는 0.000047이었다.

### 머리·꼬리와 정방향 크롭

단일 합성 부품에서 학습한 RF-DETR로 후보를 먼저 찾고, 별도 학습 사진 160장의 방향 라벨로 기존 머리 점수 회귀를 적합했다. 시험은 검출 점수 ≥0.5, 회전 IoU ≥0.5로 대응하고 머리 점수 절댓값 ≥0.8을 적용했다. 끝이 뾰족한 부품 80개 중 69개를 찾았고 정방향 후보 9개 중 1개가 뒤집혔다. 대칭 부품은 80개 중 70개를 찾았지만 후보 3개 중 1개가 임의로 지정된 방향과 반대였다. TextOCR의 읽기 방향이 있는 사각형에 대해서는 사진 12장으로 머리 회귀를 적합하고 나머지 12장으로 평가했다. 시험 방향 정답 695개 중 위치·점수 기준을 동시에 통과한 사례가 없어 실제 글자의 반전율을 추정할 수 없었다. `upright`는 재검이고 `aligned-crop?mode=upright`는 409다.

시험용 체크포인트·ONNX·원시 지표는 개발 서버 `data/quality-runs/rfdetr-obb-20261202`에 있다. `spikes.oriented.rfdetr_trial`, `rfdetr_parity`, `rfdetr_measure`, `rfdetr_direction`, `textocr`로 훈련·디코더 대조·시험을 재현한다.

### 서버 회귀 검증

루트와 web 디렉터리에서 각각 `npm ci` 후 두 타입 생성기와 `--check`를 실행하고 결과 파일을 회수했다. 두 파일의 내용은 같았다. CPU 전용 체크아웃에서 `bash scripts/rebuild/run_backend_tests.sh`를 한 번 실행했으며 실행 중 동기화하지 않았다. SSH 연결이 끊겨 각 샤드의 완료 로그와 JUnit XML 8개를 판독했다. 전체 5,506개 중 5,449개 통과, 57개 건너뜀, 실패·오류 0개였다. 이 실행은 마지막 방향 점수 연결 및 확장된 경로 시험보다 앞선 스냅샷이다.

최종 코드에서 `pytest backend/tests/test_v2_oriented.py -q`는 86.18초에 20개 모두 통과했다. RF-DETR 전용 환경만 설정하고 CPU 학습, 사전 점검, 결과, 회전 후보와 머리 점수, 사전 박스 생성, 검사 업로드, 폴더 감시, 인증 키 라인 추론, ZIP 안의 독립 Python 결과와 정방향 PNG 거절을 확인했다. 이 경로 시험의 단일 에포크 모델은 기본 검사 기준에서 빈 후보를 반환해, 좌표 전달 검증에만 프로젝트 점수 기준 0.01을 사용했다. 품질 표의 수치와는 별도다. 초기 시험에서 데스크톱 학습과 팀 서버의 서로 다른 작업 원장을 연결해 라인 검증이 실패했다. 최종 시험은 같은 팀 프로젝트에서 학습부터 라인 호출까지 수행한다. GPU 사전 점검은 네이티브 엔진의 장치를 확인하며 메모리 예상량은 미측정으로 표시한다.

## 기존 YOLOX 방식의 구현과 검증 기록

## 네 화면에서 사용하는 계약

1. **오늘**에서 **불량 위치 검출** 프로젝트를 만든다. `POST /api/v2/projects`의 `directionEnabled`는 기본값이 false다. 프로젝트 PATCH로 나중에 바꿀 수 있다. 켜면 상자마다 긴 축 양 끝 중 어느 쪽이 머리인지 화살표로 지정한다. 모르는 경우 비워 둔다.
2. **사진과 이름표**의 기존 annotation 조회·저장에서 원본 픽셀 기준 `boxes[].rotated`를 사용한다. 예를 들어 `{"cx":150,"cy":100,"width":80,"height":12,"angle":30,"direction":false}`이다. x축은 오른쪽, y축은 아래쪽, 각도는 오른쪽 수평에서 시계 방향이며 범위는 `[-90, 90)`다. width는 긴 변이다. direction=true는 해당 각도의 끝이 머리, false는 반대편, 누락 또는 null은 미지정이다. 상자 자체에 180° 차이는 없다. 기존 x/y/w/h는 외접 사각형이다. 원·정사각형·거의 정사각형(변의 비 ≤1.05)의 축은 불안정하다. 긴 막대처럼 양 끝이 같은 물체는 축을 정렬해도 머리를 정할 수 없다.
3. **학습**의 고급 설정에서 실험용 회전 박스 검출(`oriented_yolox_tiny`)을 선택한다. 이 모델은 사전 학습을 지원하지 않아 운영 모델로 지정할 수 없다. `training/preflight`, `training`, 수동 후보 `training/search`에 `advanced.model`로 전달한다. 검수한 양성 박스에는 회전 이름표가 있어야 한다. 검증·탐색은 기존 사진 분할을 사용한다. 입력 크기, 에포크, 배치, 밝기 증강은 YOLOX 위치 검출기에 적용된다. 회전 헤드는 학습 사진의 상자를 자르고 밝기 분포, 종횡비, 이차 모멘트로 두 배 각도의 코사인·사인과 단변/장변 비를 회귀한다. 방향이 지정된 상자만 추가 머리 방향 출력에 기여한다.
4. **결과 확인**의 모델 results는 기존 검출 보고서와 `orientedMetrics`를 제공한다. 비교 시 holdout 결과는 검사 정책의 점수 하한을 통과한 후보 기준이다. predict의 각 후보에는 `rotated`와 `axisConfidence`가 들어간다. 축 확신도는 회귀 벡터의 길이를 1에서 자른 값이며 보정된 확률이 아니다. 기존 검출 합격/불합격/재검과 별도로 `alignment`가 축 정렬 여부를 표시한다. 검출 후보가 정확히 하나이고 검출·축 확신도가 둘 다 max(0.5, 검사 기준) 이상이며 긴 변이 짧은 변의 1.05배를 넘을 때만 `ALIGNED`다. 후보가 없거나 여러 개이거나 후보 수가 한도를 넘으면 `REVIEW`와 `one_part_required`가 돌아온다. `truncated`는 표시할 박스 수의 한도를 넘었다는 뜻이다. 같은 부품에 여러 박스가 겹칠 수 있으므로 후보 수를 부품 수로 해석하지 않는다. 후보가 하나라도 확신도나 변의 비가 기준에 못 미치면 `REVIEW`와 `ambiguous_axis`가 돌아온다.
5. 방향 있음 프로젝트도 축 정렬은 사용할 수 있다. 방향 라벨로 학습한 모델은 부호가 있는 `headScore`를 반환하지만, 실제 부품에서 머리·꼬리 오판율을 검증하지 못해 별도 `upright` 결과는 재검이다. **360° 정방향 자동 보정은 미승인**이다. 화살표 라벨이 달린 실제 부품의 독립 시험과 점수 보정이 남았다.
6. 단일 사진을 `POST /api/v2/projects/{project_id}/models/{model_id}/aligned-crop?mode=axis`에 multipart `file`로 보내면 수평으로 정렬한 원본 해상도 PNG를 받는다. 응답 헤더는 X-Axis-Angle, X-Axis-Confidence다. 재검이면 409와 사유를 돌려준다. `mode=upright`는 승인된 정방향 결과가 필요하다. 검사 실행·폴더 감시·라인 추론·판정 기록은 같은 후보 좌표를 사용한다. 패키지에는 탐지·회전 ONNX, 메타데이터, 공용 후처리와 예제가 들어간다. `python predict.py photo.png aligned.png`는 축 정렬 성공 시 지정한 PNG를 쓴다.

### 라벨 교환과 사전 박스

기존 label-imports 미리보기·적용 절차로 DOTA(`dota`), 정규화된 네 꼭짓점 YOLO(`yolo_obb`), COCO(`coco`), 네 꼭짓점 LabelMe(`labelme`)를 읽는다. COCO 확장 bbox의 5개 값은 중심 x/y, 폭, 높이, 시계 방향 각도다. COCO 다각형과 RLE 객체 마스크는 최소 면적 상자로 변환한다. 축에 평행한 네 숫자 bbox만으로 내부 물체의 기울기를 복원할 수 없다. 외부 DOTA/YOLO 파일은 **첫 꼭짓점이 머리 쪽이라는 작성 규약을 확인한 경우에만** 방향 있음 프로젝트에서 `firstCornerAtHead=true`를 준다. 점 순서만으로 시각적 머리를 결정하지 않는다.

`GET …/photos/{photo_id}/rotated-boxes`는 저장된 LabelMe 폴리곤과 마스크의 연결 성분별 최소 면적 상자를 미리 보여 준다. 위치 검출 프로젝트의 annotation 저장은 기존 revision 검사를 거친다. `GET …/label-exports/{format}`은 원본을 대응시킬 매니페스트와 이름표를 ZIP으로 반환한다. COCO는 표준 bbox와 4점 segmentation을 함께 기록하고, 방향의 미지정/정/반 구분은 photos.json에 보존한다. 파일을 다시 가져올 때 방향을 보존하려면 이 파일도 포함한다.

기존 prelabel-jobs에서 검증 점수로 사진당 오검출 예산을 정한다. 검출 ONNX와 회전 ONNX 양쪽의 해시가 모델 버전에 반영된다. 작업자가 회전 제안을 채택하거나 편집한 뒤 검수를 확정한다. 빈 검출의 자동 합격에는 기존 검출 재현율 우선 정책이 적용된다.

## 엔진과 이용 허락

서버 Python 3.13.18의 GetiTune 0.4.0 설치 파일에서 회전 검출 레시피를 찾지 못했다. RTMDet는 인스턴스 분할용이었다. MMRotate의 RTMDet-R은 1.0.0rc1에 포함돼 있으나 1.x는 정식 배포 전 단계다. 안정판 0.3.4는 2023년 2월, MMDetection 3.3.0은 2024년 1월에 배포됐다. MMRotate/MMDetection 코드는 Apache-2.0이다. 서버의 고정 환경은 백엔드 Torch 2.9.1+cpu, 엔진 Torch 2.14.0+cpu 또는 2.14.0+cu130이다. 격리 엔진에서 MMRotate 1.0.0rc1과 MMCV 2.0.0rc4 이상 2.1 미만의 바이너리 설치를 해석했으나 호환 wheel이 없었다. cu130/torch2.14 공식 wheel 인덱스도 404였다. 소스 빌드나 구형 CUDA 환경 운영은 검증하지 않았다. [MMRotate 릴리스](https://github.com/open-mmlab/mmrotate/releases) · [MMCV 설치](https://github.com/open-mmlab/mmcv#installation) · [MMDetection 라이선스](https://github.com/open-mmlab/mmdetection/blob/main/LICENSE)

| 대상 | 사용 조건과 실제 선택 |
|---|---|
| 탐지 엔진 코드 | GetiTune의 YOLOX-tiny, Apache-2.0. [Geti 라이선스](https://github.com/open-edge-platform/geti/blob/develop/LICENSE) · [YOLOX 라이선스](https://github.com/Megvii-BaseDetection/YOLOX/blob/main/LICENSE) |
| 회전 헤드와 후처리 | 이 저장소의 구현이다. 배포 패키지는 NumPy, Pillow, ONNX Runtime을 사용한다. |
| 학습 시작 가중치 | 위치 검출기는 무작위 초기화, 회전 헤드는 학습 데이터에서 회귀 계수를 추정한다. 외부 체크포인트와 이전 모델 초기화는 제공하지 않는다. 외부 파일 복제 허가가 필요한 가중치가 포함되지 않는다. |
| 공개 학습·시험 자료 | COCO-Text v2 단어 폴리곤은 Cornell Tech SE(3) 그룹의 CC BY 4.0이다. Flickr 사진은 원작자별로 CC BY 2.0인 자료만 사용했고 출처와 라이선스를 서버 manifest에 보존했다. [주석 약관](https://bgshih.github.io/cocotext/) · [COCO 사진 약관](https://cocodataset.org/dataset/termsofuse.htm) |
| 외부 시험 자료 | CORD v2의 NAVER Clova 영수증 사진과 단어별 quad를 사용했다. 배포자 표기는 CC BY 4.0이며 출처 표시를 전제로 내부 평가와 크롭이 가능하다. [데이터와 라이선스](https://huggingface.co/datasets/naver-clova-ix/cord-v2) · [CORD 주석 규격](https://github.com/clovaai/cord) |

## 시험 결과

비교군은 같은 사진, 같은 학습 분할, 같은 YOLOX 체크포인트와 NMS 후보를 사용했다. 축에 평행한 박스는 긴 변을 기준으로 0° 또는 −90°다. 회전 모델은 후보마다 회전·종횡비·외접 크기를 다시 계산한다. NMS에서 먼저 지워진 겹친 부품은 회전 헤드가 복원할 수 없다.

클래스가 같고 예측 중심이 회전 정답 내부에 있거나 회전 IoU가 0.1 이상이면 위치 적중 후보다. 높은 점수 순으로 정답 하나에 예측 하나만 대응시키며 중복은 오검이다. IoU 0.5 재현율은 별도로 대응시킨다. 시험 분할에서 동점 점수를 함께 순회해 오검 예산 이내인 지점을 비교했다. **아래 값은 시험 곡선상의 위치**이며 배포 임계값을 고정한 현장 재현율은 따로 측정해야 한다. 각도 오차는 위치가 맞고 정답 축이 정의된 쌍에 대해 180° 주기로 잰다.

| 시험 자료와 방식 | 위치 재현율 FP≤1 / ≤3 | 회전 IoU≥0.5 재현율 FP≤3 | 적중 쌍 평균 IoU | 각도 오차 중앙값 / P90 | CPU ms/장 |
|---|---:|---:|---:|---:|---:|
| 합성 · 축 평행 | .596 / .788 | .346 | .456 | 26.8° / 43.2° | 19.9 |
| 합성 · 회전 | .596 / .788 | .538 | .488 | 2.3° / 5.9° | 25.2 |
| COCO-Text · 축 평행 | .118 / .667 | .000 | .022 | 2.6° / 13.9° | 31.9 |
| COCO-Text · 회전 | .118 / .667 | .000 | .014 | 8.6° / 24.8° | 42.9 |
| CORD · 축 평행 | .001 / .018 | .000 | .210 | 0.0° / 1.7° | 56.7 |
| CORD · 회전 | .001 / .017 | .000 | .262 | 5.4° / 15.8° | 64.3 |

- 합성은 192×192 사진 156장이다. 고정 시드로 긴 부품·가느다란 결함을 −90°~90°에 배치했다. 빈 사진과 1·2·4·5개가 든 사진을 포함한다. 108장 학습, 24장 검증, 24장 시험이며 시험 정답은 52개다. FP≤3에서 양쪽 모두 41개를 가리켰다. 생성 장면은 규칙적인 격자와 단색 배경이다.
- 제품 기본 검사 기준 0.6을 그대로 사용하면 위 혼잡 합성 24장과 COCO-Text 51장은 전부 축 정렬 재검이었다. 위치 재현율 표만으로 보정 사진을 받을 비율을 판단할 수 없다.
- 사진당 부품이 하나인 전용 프로젝트를 별도로 시험했다. 시드 915, 원본 128×128, 부품 중심·장단변·각도를 바꿔 학습 112장·검증 32장·시험 32장을 만들고 55에포크 상한으로 학습했다. 같은 기본 기준에서 시험 32장 모두 수평 크롭을 생성했다. 축 오차 중앙값은 **0.35°**, P90은 **0.82°**였다. 이 결과는 단색 배경의 단일 부품에 한정된다. 재현 시 `spikes.oriented.single_part generate`, 동일 엔진 학습, `spikes.oriented.single_part measure` 순으로 실행한다.
- COCO-Text는 실제 사진 256장에서 단어 하나씩을 자르고 폴리곤의 최소 면적 상자를 구했다. 154장 학습, 51장 검증, 51장 시험이다. FP≤3에서 양쪽 모두 34개를 가리켰지만 회전 IoU≥0.5로 찾은 단어는 0개다. 중심이 맞아도 부품 경계가 맞는다는 뜻은 아니다.
- CORD는 공식 시험 분할 첫 영수증 32장 전체, 주석 710개다. COCO-Text 크롭으로 학습한 모델을 추가 학습 없이 적용했다. FP≤3에서 축 평행 13개, 회전 12개만 적중했다. 평균 IoU와 각도는 이 소수의 쌍에만 해당한다. 원본 parquet SHA-256은 `51c65f1788faff392abe2a0b55b023eb23e9be551c509138eaa3a832514224e7`이다.
- 방향 헤드만 따로 시험했다. 학습 160장·시험 80장의 정답 외접 상자를 입력으로 줬다. 한 끝이 좁아지는 합성 부품에서는 머리 79/80개를 맞혔고 절대 점수 0.8 이상인 54개에서는 반전 오류가 없었다. 같은 조건의 양끝 대칭 부품에서는 28/80개만 맞혔고 점수 0.8 이상은 0개였다. 실측 부품에서 탐지 오차가 섞일 때도 이 기준이 유지되는지 확인할 방향 정답이 없다. `spikes.oriented.head_trial`로 재현한다.
- 비공개 데이터 B (부품 검출, 비공개·미배포) 라벨의 비어 있지 않은 행 2,476개가 모두 클래스와 정규화된 축 평행 bbox(5열)였다. 대각선 결함의 회전각이나 마스크가 없어 각도 평가에서 제외했다.
- 추론 시간은 CPU ONNX Runtime 4스레드, 세션을 재사용한 단일 사진 기준이다. 파일 읽기·전처리·NMS·회전 헤드 후처리를 포함하며 HTTP 왕복과 결과 PNG 작성은 제외했다. 후보마다 수행하는 크롭 전처리와 밀집 장면의 축 평행 NMS가 병목이다.

## 설치와 재현

팀 서버의 기존 격리 GetiTune 환경과 백엔드를 사용한다. Linux CPU 환경을 새로 설치할 때는 [엔진 설치](engine-getitune.md)의 고정 목록을 적용한다. 백엔드 프로세스에 `MODU_GETITUNE_PYTHON`을 설정하면 기존 소유 워커가 별도 프로세스에서 위치·각도 모델을 학습한다. 패키지 사용자는 추출한 폴더에서 `python -m pip install -r requirements.txt` 후 예제를 실행한다.

```sh
export CUDA_VISIBLE_DEVICES=""
mkdir -p "$TMPDIR/synthetic" "$TMPDIR/public" "$TMPDIR/cord"
"$VISION_AI_PYTHON" -m spikes.oriented.synthetic "$TMPDIR/synthetic"
"$VISION_AI_PYTHON" -m spikes.oriented.public "$MV_DATA/datasets/ocr-cocotext-eval" "$TMPDIR/public"
for split in synthetic public; do
  "$MODU_GETITUNE_PYTHON" -I backend/engine/getitune_fit.py "$TMPDIR/$split/getitune-input.json"
  "$VISION_AI_PYTHON" -m spikes.oriented.measure "$TMPDIR/$split"
done
"$MODU_GETITUNE_PYTHON" -m spikes.oriented.cord "$MV_DATA/datasets/cord-v2-oriented/test.parquet" "$TMPDIR/cord"
cp "$TMPDIR/public/"{orientation.onnx,detector.onnx,model_meta.json} "$TMPDIR/cord"
"$VISION_AI_PYTHON" -m spikes.oriented.measure "$TMPDIR/cord"
```

합성은 최대 15에포크, COCO-Text는 최대 8에포크, 배치 8, 입력 320×320으로 비교했다. 원본 공개 사진과 출처 목록은 개발 서버의 데이터 폴더에만 보관한다.

## 서버 검증 기록

Ubuntu 서버의 전용 체크아웃에서 루트와 web에 각각 npm ci를 수행했다. CPU 전용 전체 시험은 체크아웃을 동기화하지 않고 한 차례 실행했다.

| 검증 | 결과 |
|---|---|
| `bash scripts/rebuild/run_backend_tests.sh` | 480초, 5,445 통과 · 57 건너뜀 · 1 실패. 기존 검출 검색 시험이 일반 모델 두 개를 조회하는 경로에 회전 후보까지 포함되어 실행 예산 2를 초과했다. 일반 레시피 목록과 프로젝트별 회전 후보 선택을 수정했다. |
| `pytest backend/tests/test_v2_training_options.py backend/tests/test_v2_oriented.py -q` | 수정 후 실패했던 사례를 포함해 50개 통과, 261.90초. 전체 시험을 반복하지 않았다. |
| 회전·라벨 교환·검출·사전 박스 시험 4개 파일 | 34개 통과, 87.64초. 별도 실제 워커 여정에서 학습과 저장된 ONNX 결과, 검사 실행, 패키지 결과를 대조했다. |
| PNG 호환성 | 단일 부품 시험에서 학습한 모델 파일을 서버의 시험 전용 모델 슬롯에 넣어 이미지 경로를 별도 검증했다. 144번 사진에서 API는 200과 67×13 PNG, 각도 −59.12°, 확신도 0.893을 반환했다. 독립 패키지 출력 PNG가 바이트 단위로 일치했다. 방향 있음으로 전환한 뒤 정방향 요청은 409와 direction_unverified였다. |
| 생성 타입 | 백엔드와 웹 두 생성기를 실행하고 두 파일을 회수했다. 저장된 타입의 `--check`를 수행했다. |

측정 가중치, 시험 분할, 원시 결과와 전체 시험 로그는 서버의 `data/quality-runs/oriented-fb12a884`에 보존했다. 고객 사진은 포함하지 않는다. CORD 원본은 `data/datasets/cord-v2-oriented/test.parquet`에 있다.
