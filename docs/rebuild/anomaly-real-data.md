# 정상 참조 이상 탐지의 비공개 데이터 A (세라믹 부품) 평가

> 이 문서는 비공개 데이터 A (세라믹 부품)의 집계 측정 기록이며, 원본 데이터는 비공개로 배포하지 않습니다.

단일 GPU 서버에서 시험했다. **현재 모델을 자동 출하 판정에 쓰기에는 미검이 많다.** 양품으로 학습한 모델이 독립 불량 16장을 모두 표시한 분할에서도 별도 위치 라벨 사진 244장 중 185장은 기준을 넘지 않았다. 기준을 넘은 사진에서도 표시 영역이 실제 결함과 겹치는지는 별도 확인이 필요했다.

## 원본 사진 단위 시험

분류 폴더의 양품 406장·불량 32장에서 파일 내용 중복을 제거하고 불량과 내용이 같은 파일을 양품 후보에서 제외했다. 남은 양품 397장 중 277장으로 특징 메모리 뱅크를 만들고 60장은 보정, 60장은 시험에 썼다. 불량은 보정·시험 각 16장으로 나눴다. 사진을 먼저 분할하고 타일로 잘랐다. 현장 부품 ID가 없어 같은 부품의 다른 촬영까지 분리됐는지는 확인할 수 없다. 제품 API는 SHA-256 또는 사용자가 입력한 부품 키로 연결된 사진 전체를 같은 분할에 둔다.

보정 불량 최저 점수를 기준으로 정하고 같은 점수도 표시했다. 아래 미검은 자동 OK 보류를 적용하기 **전** 기준 미달 불량 수다. 분할 43에서는 API가 미검 사실을 알게 되면 기본 설정에서 모든 기준 미달 사진을 REVIEW로 보낸다. 수동 재검량과 모델 성능을 구별해야 한다.

| 분할 시드 | 기준 | 보정 불량 미검 / 16 | 보정 양품 표시 / 60 | 독립 불량 미검 / 16 | 독립 양품 표시 / 60 | 별도 위치 사진 미검 / 244 | 표시와 겹친 결함 / 569 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 41 | 0.959360 | 0 | 47 | 0 | 42 | 124 | 4 |
| 42 | 0.960120 | 0 | 24 | 0 | 28 | 185 | 2 |
| 43 | 0.960571 | 0 | 29 | 1 | 26 | 174 | 1 |

기존 전체 사진 분류는 세 분할·두 설정의 여섯 번 중 세 번에 독립 불량 5장에서 각각 1·1·2장을 통과시켰다. 이번 기본 설정의 독립 양품 표시는 43.3~70.0%였다. 기존 분류에서 미검이 없던 실행의 양품 과검은 8.2~47.5%였다. 두 실험의 학습·시험 사진과 분모가 달라 성능 순위를 매길 수 없다. 불량 16건이 서로 독립인 경우에도 관측 미검 0건의 단측 95% 이항 상한은 약 17.1%다. 세 번의 시험에는 같은 사진이 반복되므로 48개 독립 사례로 합산할 수 없다. [기존 실사진 시험](quality-real-data.md)

## 위치와 과거 미검 사례

위치 폴더의 좌표 라벨 사진 244장에는 결함 A 388개와 결함 B 181개가 있었다. 각 다각형 안에 기준 이상 픽셀이 하나라도 있으면 겹침으로 셌다. 같은 표시가 여러 결함과 겹칠 수 있고 넓은 표시도 유리한 기준이다. 라벨 없는 36장은 위치 평가에서 제외했다.

별도 과거 미검 사례 7건 중 좌표가 있는 3장(결함 13개)에서 시드 41·42·43 모두 **13개 중 겹침 0개**였다. 원점수 기준 통과 집계는 시드 41에서 7/7 표시, 시드 42에서 2/7 표시(5 미검), 시드 43에서 6/7 표시(1 미검)였다.

## 한 번에 한 설정을 바꾼 결과

시드 42의 원본 사진 배정과 특징 샘플링 시드를 고정했다. 각 행은 양품으로 다시 학습하고 같은 보정 사진으로 기준을 다시 계산했다. 타일이 달라지면 특징 수와 샘플링 위치도 달라진다.

| 설정 | 시험 미검 / 16 | 양품 표시 / 60 | 위치 사진 미검 / 244 | 겹침 / 569 | 과거 미검 / 7 | GPU 초/장 | GPU 텐서 최대 MiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| 256px, 겹침 32px, ResNet-18, RGB | 0 | 28 | 185 | 2 | 5 | 0.097 | 58.5 |
| 타일 384px | 0 | 60 | 86 | 16 | 0 | 0.080 | 61.0 |
| 겹침 64px | 0 | 47 | 131 | 7 | 0 | 0.108 | 58.5 |
| 회색조를 RGB 3채널로 복제 | 0 | 47 | 78 | 27 | 1 | 0.094 | 58.5 |
| ResNet-34 | 1 | 23 | 174 | 4 | 7 | 0.115 | 80.0 |

기본 모델의 특징 추출·뱅크 구성은 21.3~24.2초였다. 시드 42에서 같은 학습 뱅크를 ONNX로 내보내 CPU 4스레드로 시험 양품 10장의 사진 점수를 다시 계산했다. 평균 0.675초/장, GPU 점수와의 최대 절대 차이는 0.00000883이었다. GPU 시간은 시험 양품 60장과 불량 16장의 읽기·타일 처리·원좌표 점수 계산 평균이다. 장치 메모리는 Torch가 실제 할당한 텐서의 최고치이며 드라이버와 호스트 RAM은 포함하지 않는다. 별도 CPU 프로세스에서 277장으로 만든 뱅크의 ONNX(12,725,938바이트)를 적재하는 데 0.022초가 걸렸다. 10장 처리 후 최대 RSS는 190.0 MiB였고 세션 생성 전에는 50.0 MiB였다. 같은 10장에서 CPU 추론, 영역 집계, 약한 신호도 보이는 투명 PNG 인코딩까지 포함하면 평균 0.975초/장, 프로세스 최대 RSS는 243.6 MiB였다. 제품의 단건 판정은 캐시된 ONNX Runtime CPU 세션을 이용한다. 기준 근처에서는 작은 수치 차이로 판정이 바뀔 수 있어 제품 보정과 판정 양쪽에 같은 ONNX 경로를 쓴다.

별도 실사진 API 여정에서는 양품 24장과 불량 10장(4장은 LabelMe JSON 포함)을 가져왔다. GPU에서 양품 17장으로 학습했다. 보정은 불량 5장 미검 0, 양품 4장 표시 4였고, 독립 시험은 불량 5장 미검 2, 양품 3장 표시 3이었다. 위치 5개 중 1개가 표시와 겹쳤다. 별도 과거 사례 한 장의 HTTP predict는 0.585초, NG와 영역 3개를 반환했고 인증한 클라이언트가 PNG를 조회했다. 이 소규모 여정의 수치는 위 비교표와 별도다.

## 구현과 재현

Anomalib 2.2.0 PatchCore가 timm ResNet-18의 layer2·layer3 특징과 최근접 참조 패치 거리를 계산한다. 양품의 모든 타일에서 특징을 얻고 타일당 2개를 추출한 뒤 최대 8,192개 후보에서 최대 512개의 대표 특징을 선택한다. 좌우·상하 끝까지 원해상도 타일로 덮고 작은 사진 가장자리를 복제 패딩한다. 영역 지도는 겹치는 원본 픽셀에서 최댓값을 취한다. 원본 점수 s를 s/(1+s)로 변환하므로 사진 사이의 순서가 유지된다. 불량 점수가 없는 보정에서는 유효 양품 점수의 하위 보간 없는 90백분위를 사용하고 실제 불량 검증 여부를 표시한다. 유효 점수가 하나도 없으면 기준은 0이다.

학습 인터프리터는 `$MV_DATA/envs/anomalib/bin/python`이다. Linux Python 3.13.18, torch 2.14.0+cu130, timm 1.0.29를 사용했다. 기존 CUDA 엔진의 패키지를 별도 환경에 복제한 후 Anomalib를 설치했고 uv pip check에서 165개 패키지의 의존성이 맞았다. 아래 잠금 파일은 측정에 사용한 전체 환경이다. GPU Torch와 torchvision은 cu130 휠 인덱스가 필요하다. 가중치는 서버에 별도로 준비하며 적재 시 SHA-256을 검사한다. [환경 버전](../../backend/engine/anomalib-linux-cu130.lock)

별도 빈 환경에서도 아래 순서로 재설치해 freeze 차이 0줄, pip check 통과, PatchcoreModel import를 확인했다. 운영 서버 기동 환경에 MODU_ANOMALY_PYTHON과 MODU_ANOMALY_WEIGHTS를 지정한다. 엔진은 가중치를 자동 다운로드하지 않는다.

```sh
ENV_DIR="$MV_DATA/envs/anomalib"  # 새 서버의 빈 설치 경로
uv venv --python "$MODU_GETITUNE_PYTHON" "$ENV_DIR"
uv pip install --python "$ENV_DIR" --no-deps --index-url https://download.pytorch.org/whl/cu130 \
  'torch==2.14.0+cu130' 'torchvision==0.29.0+cu130'
uv pip install --python "$ENV_DIR" -r backend/engine/anomalib-linux-cu130.lock
uv pip check --python "$ENV_DIR"
```

Anomalib 코드와 timm 백본 코드는 Apache-2.0이다. timm이 공개한 ImageNet-1k A1 ResNet-18 및 비교용 ResNet-34 가중치의 모델 카드에도 Apache-2.0이 명시되어 있다. 이 기록은 사용한 모델과 코드에 대한 것으로 비공개 사진이나 ImageNet 데이터 배포에 관한 허가를 포함하지 않는다. [Anomalib](https://github.com/open-edge-platform/anomalib/blob/main/LICENSE) · [timm](https://github.com/huggingface/pytorch-image-models/blob/main/LICENSE) · [ResNet-18 가중치](https://huggingface.co/timm/resnet18.a1_in1k) · [ResNet-34 가중치](https://huggingface.co/timm/resnet34.a1_in1k)

```sh
export MODU_ANOMALY_PYTHON="$MV_DATA/envs/anomalib/bin/python"
export MODU_ANOMALY_WEIGHTS="$MV_DATA/weights/resnet18.a1.safetensors"
export CUDA_VISIBLE_DEVICES=0 OMP_NUM_THREADS=4
"$MODU_ANOMALY_PYTHON" backend/engine/patchcore_benchmark.py \
  "$MV_DATA/datasets/private-a" --seed 42 --cpu
```

분할 비교는 --seed 41, 43으로 반복한다. 설정 비교는 --seed 42에서 각각 --size 384, --overlap 64, --grayscale, --backbone resnet34를 지정한다. 마지막 경우에만 가중치 경로를 resnet34.a1.safetensors로 바꾼다. 고객 사진과 점수맵은 서버에 둔다.

## 현장 판정의 한계

기준을 낮추면 표시가 늘어나지만 균열 위치와 일치한다는 보장은 없다. 이번 시험은 실제 부품 ID·촬영 순서·독립 후속 LOT를 확보하지 못했다. 후속 라인 검증에서는 같은 부품의 여러 면을 묶고, 부품별 미검과 양품 재검량, 균열별 겹침과 표시 면적을 함께 기록해야 한다. 독립 시험에 없는 결함이나 다른 제조 조건의 결함도 평가 대상으로 추가해야 한다. API는 프로젝트에 등록한 시험 불량을 기준으로 자동 OK를 보류하므로 별도 실험에서 찾은 미검 사례를 운영 검증 세트에 포함해야 한다.

기존 분류와 박스 검출에 같은 예외 정책을 적용하려면 독립 시험의 사진별 점수와 부품 키를 모델 데이터 계약에 추가해야 한다. 이번 자동 OK 보류·예외 설정은 정상 참조 작업에 적용했다. [화면·API 계약](api-v2.md)


## 검증 기록

개발 서버에서 CUDA를 숨긴 아래 회귀 묶음은 140건 통과, 4건 건너뜀(359.39초)이었다. GetiTune GPU 전용 시험 3건과 외부 회사 API 키·명시적 실시간 설정이 필요한 도우미 시험 1건을 건너뛰었다. CUDA 실사진 실험은 위의 별도 한 장치 실행이다.

```sh
CUDA_VISIBLE_DEVICES="" "$VISION_AI_PYTHON" -m pytest -q -rs --basetemp="$TMPDIR/pytest-acceptance" \
  backend/tests/test_anomaly*.py backend/tests/test_local_training_process.py \
  backend/tests/test_training_status_observation.py backend/tests/test_api_v2*.py \
  backend/tests/test_patchcore_policy.py backend/tests/test_assistant_route_metadata.py \
  backend/tests/test_team_assistant.py backend/tests/test_team_server.py \
  backend/tests/test_getitune_journey.py backend/tests/test_quality_real_data.py backend/tests/test_getitune_cuda.py
```

모델 근거 파일을 읽지 못하는 경우와 원본 좌표·약한 신호 표시를 추가한 최종 상태에서는 `test_api_v2_patchcore.py test_patchcore_policy.py` 9건이 36.90초에 통과했다. 도우미 확장과 기존 오류 응답을 포함한 별도 확인은 11건 통과였다. 실제 엔진 여정은 양품만 있는 생성 사진에서 학습 중 데몬 재시작, 결과 조회, 기준 변경, 예외 적용, 손상 사진 REVIEW, 재학습 요청·취소 뒤 예외 해제를 확인했다.

검증 초기에 기본 브랜치에서도 재현된 작업 소유권 테스트 3건이 실패했다. 학습 원장이 복구 인덱스보다 먼저 보여 재시작이 소유자를 찾지 못하거나, 이미 종료된 자식에게 시작 신호를 보내다 실패 상태가 잘못 기록됐다. 인덱스 게시 순서와 종료 확인을 수정하고 기존 소유권·중단 상태 시험 11건을 통과했다. 작업자 생성 직전 서버를 강제 종료한 경우는 중단 완료 상태로 표시하며 작업자 소유권이 게시된 뒤에는 같은 작업을 이어서 조회한다.
