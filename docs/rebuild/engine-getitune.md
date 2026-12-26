# 분류 엔진 운영과 검증

브라우저에서 분류 학습을 요청하면 서버가 사진별 확정 분할, 클래스 순서, 학습 설정을 소유 워커에 넘긴다. 워커는 기존 작업 원장의 접수·장치 예약·취소 파일·종료 확인 절차를 그대로 사용한다. 워커 안에서 별도 Python 프로세스가 GetiTune을 실행한다. 이 자식도 소유 토큰과 프로세스 세션을 상속하므로 서버를 다시 시작해도 원래 감독기가 같은 작업 전체의 종료를 확인할 수 있다. 워커를 두 환경에 걸쳐 실행하는 이유는 기존 버전 검증과 예약 heartbeat가 백엔드 모듈을 사용하기 때문이다.

## 설치

저장소 루트에서 Python 3.13 가상 환경을 새로 만든다. macOS arm64에서는 스파이크의 전체 패키지 버전을 사용한다.

```sh
python3.13 -m venv .engine
.engine/bin/python -m pip install -r spikes/getitune/requirements-macos-arm64-py313.txt
.engine/bin/python -m pip check
export MODU_GETITUNE_PYTHON="$PWD/.engine/bin/python"
```

Linux x86_64 개발 서버에서는 백엔드(Python 3.13, Torch 2.9.1+cpu)와 별도로 CPU·CUDA 엔진을 둔다. 기존 CPU 환경은 그대로 사용했다. 기존 환경에서 추출한 고정 목록으로 임시 환경에 CPU 설치를 재현했다. 137개 패키지 검사 통과, freeze 차이 없음, 2,553,952 KiB였다.

```sh
uv venv --python "$MODU_GETITUNE_PYTHON" "$TMPDIR/engine-cpu-replay"
uv pip install --python "$TMPDIR/engine-cpu-replay" --index https://download.pytorch.org/whl/cpu \
  --index-strategy unsafe-best-match --require-hashes --no-deps -r spikes/getitune/requirements-linux-cpu-py313.txt
uv pip check --python "$TMPDIR/engine-cpu-replay"
uv pip freeze --python "$TMPDIR/engine-cpu-replay" | diff - <(cut -d' ' -f1 spikes/getitune/requirements-linux-cpu-py313.txt)
```

NVIDIA 드라이버 580.178.04에서 nvidia-smi에 표시된 최대 CUDA 버전은 13.0이었다. GetiTune 0.4.0의 cuda extra가 요구하는 torch 2.14.0+cu130, torchvision 0.29.0+cu130을 선택했다. 실제 설치와 확인 명령은 다음과 같다.

```sh
uv venv --python "$MODU_GETITUNE_PYTHON" "$MV_DATA/envs/engine-cuda"
E="$MV_DATA/envs/engine-cuda/bin/python"
uv pip freeze --python "$MODU_GETITUNE_PYTHON" | grep -vE '^(torch|torchvision)==' > "$TMPDIR/engine-common.txt"
uv pip install --python "$E" --index https://download.pytorch.org/whl/cu130 --index-strategy unsafe-best-match \
  'torch==2.14.0+cu130' 'torchvision==0.29.0+cu130'
uv pip install --python "$E" -r "$TMPDIR/engine-common.txt" 'getitune[cuda]==0.4.0'
uv pip check --python "$E"
uv pip freeze --python "$E" > spikes/getitune/requirements-linux-cu130-py313.txt
du -sk "$MV_DATA/envs/engine-cuda"
```

156개 설치 패키지의 의존성 검사가 통과했다. CUDA 환경은 7,217,496 KiB였다. 기존 환경을 덮어쓰지 않고 서버를 시작할 셸에서만 `export MODU_GETITUNE_PYTHON="$MV_DATA/envs/engine-cuda/bin/python"`을 실행한다.

Linux의 두 환경 모두 opencv-python-headless 4.14.0.94 및 PyAV 19.0.2를 사용한다. 설치된 라이브러리의 `avcodec_license()`와 `avcodec_configuration()`을 조회했다. OpenCV의 libavcodec 62는 LGPL 2.1 or later, OpenSSL·libvpx·libdav1d 활성으로 보고했다. PyAV의 libavcodec 63은 LGPL 3 or later로 보고했으며 x264·x265가 활성화되어 두 공유 라이브러리가 실제 동봉되어 있다. FFmpeg 자체 문자열만으로 전체 배포물의 재배포 조건을 확정할 수 없다. CUDA 환경에는 NVIDIA의 CUDA runtime, cuDNN, cuBLAS, NCCL, cuFFT, cuSPARSE, cuSOLVER 등과 Triton이 추가된다. 개별 패키지 버전은 위 freeze 파일에 있다.

서버를 이 환경 변수와 함께 시작한다. 설정이 없으면 학습 요청은 HTTP 503과 설정 변수명을 반환한다. 기존 API는 기존 트레이너를 사용한다. v2 서버 전체에서 기존 제품 프리셋을 쓰려면 `MODU_V2_TRAINING_PROFILE=legacy`를 지정한다. 기존 회귀 시험은 명시적으로 `smoke`를 지정한다. 새 분류 프로젝트의 기본 경로에서는 GetiTune과 EfficientNet-B0을 사용한다.

## 학습과 추론

빠르게 만들기는 최대 5에포크, 정밀하게 만들기는 최대 25에포크다. 빠른 설정은 데이터와 라벨을 고친 뒤 짧게 돌려볼 때, 정밀 설정은 같은 사진을 더 오래 학습하고 검증 F1으로 체크포인트를 고를 때 사용한다. 둘 다 RGB 224×224, FP32, 시드 472, 로더 워커 0개이며 CPU에서 배치 상한 8과 Torch 스레드 4개를 사용한다. CUDA에서는 장치 예약의 가시 범위에서 GPU 하나를 사용하고 배치 상한을 16으로 올린다. macOS에서는 CPU를 사용한다. 에포크 수와 배치 크기가 현장 불량 판별에 적합한지는 실제 사진으로 평가해야 한다.

서버에 해당 모델의 사전 학습 파일이 있으면 그 파일로 시작하고, 없으면 처음부터 학습한다. `MODU_GETITUNE_PRETRAINED=0`은 있는 파일도 쓰지 않게 하고, `1`은 지정하지 않은 것과 같다. 학습은 파일을 내려받지 않는다(2026-12-26). 학습 프로세스는 다른 컴퓨터에 연결하지 않으므로(`backend/engine/stay_offline.py`), 시작한 뒤에 파일이 없어졌거나 파일이 손상되었으면 모델 이름과 함께 그 이유를 알리고 끝난다. 내용이 없는 파일은 없는 파일로 본다. 모델 폴더의 `classifier.onnx`와 `model_meta.json`에는 각각 단일 이미지 그래프와 추론 설정을 저장한다. 설정에는 클래스 순서, 입력 크기, RGB 정규화 평균·표준편차, 레시피, 프리셋, 엔진 버전, 사용 장치, 사전학습 여부와 가중치 출처가 들어간다. 백엔드는 ONNX Runtime CPU로 로짓을 구하고 softmax의 최댓값을 확신도로 쓴다. 시험 분할이 있으면 시험 사진, 없으면 체크포인트를 고른 검증 사진으로 정답 수·혼동 행렬·오답 사진을 계산한다. 판정은 기존 클래스 역할 규칙을 따른다.

GetiTune 코드는 Apache-2.0이다. EfficientNet 가중치 파일의 이용 허락은 미결이다. Linux의 FFmpeg 구성은 위 설치 기록에 있다. macOS 스파이크에서는 OpenCV에 포함된 FFmpeg의 GPL 빌드 문자열을 확인했다. 배포 판단과 상세 인벤토리는 [스파이크](../../spikes/getitune/README.md)에 기록했다.

Linux 실측은 아래에 기록했다. 고객 사진 성능과 분할의 제품 연결은 미검증이다.

### 보관할 회차

양품 이름표가 정해진 분류 프로젝트에서는 `engine/training_rounds.py`의 `kept_round()`가 보관할 회차를 정한다. 불량을 한 장도 찾지 못한 회차와 모든 사진을 불량으로 본 회차를 먼저 제외한다. 불량을 일부만 놓친 회차는 남는다. 남은 회차 가운데 미검이 가장 적은 회차, 그다음 과검출이 가장 적은 회차, 그다음 앞선 회차를 보관한다. 보관한 회차의 `epoch`, `missed`, `rejected`, `defects`, `goods`는 `model_meta.json`의 `checkpoint_selection`과 학습 설정 기록의 `checkpointSelection`에 남는다.

남은 회차가 없으면 `getitune_fit.py`는 모델 파일을 만들지 않고 끝난다. 사전 학습 파일 없이 시작했으면 종료 코드는 23, 사전 학습 파일이나 이전 모델의 가중치에서 시작했으면 24다. 서버는 이 학습을 실패로 기록하고 이유와 다음 행동을 알린다. 23일 때만 파일 설치를 먼저 안내한다. 회차별 수는 학습 작업 폴더의 `local_worker.log`에 남는다. 사전 학습 파일이 없는 설치에서 사진 수십 장을 5회차만 학습하면 이렇게 끝날 수 있다.

제품의 샘플은 예외다. 사전 학습 파일 없이 EfficientNet-B0를 학습하게 되고 사람이 설정을 고르지 않았으면 `api/v2/sample_recipe.py`가 입력 크기 128, 배치 4, 학습률 0.01, 60회차를 넣는다. 모두 고급 학습에서 고를 수 있는 값이며, 고객 프로젝트의 기본값은 바꾸지 않는다.

검증 사진이 모두 불량이면 불량을 한 장도 찾지 못한 회차만 제외한다. 모든 사진을 불량으로 본 회차는 제대로 배운 회차와 구별할 수 없어 남긴다. 검증 사진에 불량이 없으면 제외하지 않는다.

## macOS arm64 CPU 실행 기록

Python 3.13 엔진 가상 환경은 `du -sk .engine` 기준 2,478,788 KiB였다. `.engine/bin/python -m pip check`는 `No broken requirements found.`를 반환했다. 기존 백엔드 가상 환경은 그대로 두고, 테스트 실행에 필요한 OpenTelemetry SDK 1.45.2만 임시 폴더에 설치해 백엔드의 PYTHONPATH에 추가했다. 엔진 인터프리터는 `-I`로 실행한다.

```sh
# 실서버 기동과 격리용 저장소 환경 변수는 api-journey.md의 절차를 사용한다.
export MODU_GETITUNE_PYTHON="$PWD/.engine/bin/python" MODU_GETITUNE_PRETRAINED=0
unset MODU_V2_TRAINING_PROFILE
"$PY" -m pytest backend/tests/test_getitune_journey.py -q
"$PY" scripts/rebuild/journey_smoke.py --v2 "http://127.0.0.1:$port"
```

재시작 시험은 합성 PNG 32장으로 학습을 시작한 다음 학습 진행 상태를 확인하고 서버 프로세스를 강제 종료한다. 새 서버가 같은 원장과 프로젝트를 열어 원래 워커 PID로 완료하는지, 독립 시험 분할의 사진 수와 혼동 행렬 합계가 일치하는지 확인한다. 이어서 새 정밀 학습을 첫 에포크에서 취소하고 종료·예약 해제 후 모델 조회가 409인지 확인한다. 엔진 경로를 주지 않고 실행한 회귀 시험은 16건 통과, 실엔진 시험 1건 건너뜀(49.98초)이었다.

첫 실서버 실행에서는 완료 상태의 장치명이 비어 있었다. 모델 메타데이터를 기존 조회기가 읽는 파일명으로 저장하고 CPU를 기록해 고쳤다. 레거시 회귀 시험에서는 예약 해제 직후 원장 종료 시각이 기록되기 직전의 응답이 관찰됐다. 정상 종료 시각을 함께 보여 주도록 그 짧은 구간은 중지 중으로 유지한다.

다음은 서버에 `--device cpu`를 지정하고 제품 기본 설정으로 실행한 여정 출력 발췌다. 두 분류 문제는 각각 16장과 12장의 합성 PNG를 사용했다. 측정 중 다른 CPU 시험이 함께 실행됐다.

```text
counts {"total": 16, "train": 12, "val": 4, "test": 0, "unlabeled": 0, "labels": {"NG": 8, "OK": 8}}
  training done done epoch 5 elapsed 57.2
times 2026-12-01T04:38:39.462Z 2026-12-01T04:39:36.645Z 57.2 s
results val usedForSelection True 2 / 4 correct
mistakes [('NG-5.png', 'NG', 'OK', 0.5612), ('NG-6.png', 'NG', 'OK', 0.5612)]
prediction OK confidence 0.5612 verdict OK
cancel requested stopping {"requested": true, "exitConfirmed": false, "reservationReleased": false}
  training stopped stopped epoch 1 elapsed 54.3
cancel stopped {"requested": true, "exitConfirmed": true, "reservationReleased": true}
counts {"total": 12, "train": 9, "val": 3, "test": 0, "unlabeled": 0, "labels": {"나사": 4, "너트": 4, "와셔": 4}}
  training done done epoch 5 elapsed 54.6
results 1 / 3 correct stale False
prediction 너트 confidence 0.386 verdict None
PASS 170.36s
```

두 클래스 ONNX는 16,918,626 B, 세 클래스 ONNX는 16,923,846 B였다. 재시작·취소 시험과 엔진 미설정 오류 시험은 130.89초에 2건 모두 통과했다. 백엔드 환경의 Starlette에서 기존 python-multipart 관련 사용 중단 예정 경고 1건이 출력됐다.

## 불량 위치 찾기 엔진

검출 워커는 Apache-2.0 GetiTune 0.4.0의 `yolox_tiny`를 사용한다. 확인한 원본과 COCO 픽셀 박스의 분할을 프로젝트에 보관하고, 격리 환경에서 Datumaro의 XYXY 배열과 클래스 인덱스로 읽는다. 수정 후의 새 학습은 별도 스냅샷을 사용한다. `fast`는 1 epoch, `precise`는 최대 25 epoch이며 batch 4, loader worker 0, FP32다. 빈 종류는 모델에서 제외한다. `MODU_GETITUNE_PRETRAINED=0`이 기본이며 1이면 레시피의 OpenVINO 저장소 가중치를 받는다.

`detector.onnx`는 단일 RGB 사진을 받아 디코딩된 XYXY·점수와 클래스 ID를 낸다. `model_meta.json`에는 엔진 버전, 레시피, 클래스 순서, 사전학습 여부·주소, 장치, 416×416 입력과 정규화 값, 우측·하단 패딩값 114, 점수 하한과 NMS·평가 임계값을 저장한다. ORT 실행기는 비율을 유지한 이미지를 왼쪽 위에 놓고 클래스별 NMS(IoU 0.65)를 수행한다. 패딩 후보를 제거하고 반올림한 실제 폭·높이 각각의 배율을 이용해 원본으로 복원한다. 프로젝트 판정 기준은 업로드 판정 시점에 읽는다.

macOS arm64 CPU의 합성 사진 12장(학습 9장, 검증 3장)에서 한 회차의 작업 원장 시간은 19.7초, 가져오기부터 두 번째 학습 중지 확인까지 39.94초였다. 한 클래스의 ONNX는 20,955,395바이트였다. 검증 사진 3장의 false 5,954개는 이 실험의 모델 평가 임계값에서 집계했다. 이 macOS 시험은 사전학습을 끄고 진행했다. Linux·CUDA 제품 여정은 아래에 기록했다. 고객 사진 성능과 가중치 재배포 권리는 미확인이다. 사전학습을 켠 독립 기술 검증은 [검출 스파이크](../../spikes/getitune/README.md)에 있다.


## Linux 장치 선택과 예약

제품 엔진은 백엔드와 다른 인터프리터를 사용한다. 서버의 `--device auto`와 `--device cuda[:N]`은 해당 엔진의 Torch와 가시 장치를 조회한다. 명시적으로 요청한 CUDA 장치를 쓸 수 없으면 학습 접수 전에 HTTP 503을 돌려준다. 감독기는 백엔드에서 CPU로 실행하고 엔진 자식의 `CUDA_VISIBLE_DEVICES`에는 선택한 카드 하나만 전달한다. 메타데이터의 `device`는 서버 관점의 논리 장치, `training_device`는 Lightning 모듈이 사용한 프로세스 내부 장치다.

예약은 `backend/api/routes_training.py`의 `TrainingJobManager`가 잡는 호스트 전체의 `local-compute/all` 한 건이다. 카드가 두 장이어도 두 번째 작업은 대기한다. 카드별 예약을 도입하려면 이 관리자에서 가시 카드의 고유 식별자를 골라 작업과 함께 저장하고, 예약 저장소·대기열·워커 실행·재시작 복구가 동일한 카드의 예약을 획득하고 해제하도록 바꿔야 한다. 기존 CPU 및 호스트 단독 사용 작업과의 충돌 규칙도 정해야 한다. 이 항목은 후속 제안이다.

## Linux 실서버 시험 재현

```sh
export MODU_GETITUNE_CUDA_PYTHON="$MV_DATA/envs/engine-cuda/bin/python"
"$VISION_AI_PYTHON" -m pytest -qs backend/tests/test_getitune_cuda.py --basetemp="$TMPDIR/pytest-gpu"
CUDA_VISIBLE_DEVICES="" "$VISION_AI_PYTHON" -m pytest -q backend/tests/test_getitune_cuda.py \
  backend/tests/test_api_v2.py backend/tests/test_api_v2_detection.py backend/tests/test_getitune_journey.py \
  --basetemp="$TMPDIR/pytest-cpu"
```

벤치마크는 실제 백엔드를 임시 포트로 띄워 640×640 PNG를 가져오고 검출 상자를 등록한다. 같은 작업 디렉터리를 재사용하면 사진, 이름표와 확정 분할이 보존된다. 표의 시간은 학습 POST 직전부터 완료 상태를 관찰할 때까지이며 워커 기동과 ONNX 내보내기를 포함한다. 완료 후 호출하는 결과 조회와 새 사진 판정 시간은 제외했다. 아래는 200장 분류 예시다. 검출은 별도 디렉터리에서 `detection 200`을 사용한다.

```sh
CUDA_VISIBLE_DEVICES="" "$VISION_AI_PYTHON" -m spikes.getitune.benchmark_v2 "$TMPDIR/c200" cpu classification 200 fast precise
MODU_GETITUNE_PYTHON="$MV_DATA/envs/engine-cuda/bin/python" "$VISION_AI_PYTHON" \
  -m spikes.getitune.benchmark_v2 "$TMPDIR/c200" cuda classification 200 fast precise
```

벤치마크는 `MODU_GETITUNE_PRETRAINED`를 지정하지 않으면 `0`을 넘긴다. 사전 학습 파일을 둔 서버에서 셸에 `MODU_GETITUNE_PRETRAINED=1`을 추가하면 그 파일로 시작해 같은 프로젝트에서 다시 실행한다. 각 행의 모델 메타데이터, 결과 응답, 판정 응답과 시간은 해당 디렉터리의 `results.jsonl`에 쌓인다.

물리 카드 1번만 노출한 별도 서버에서 `--device auto`로 분류 32장을 학습했다. 20.0초 만에 완료했고 모델에는 내부 장치 cuda:0과 가시 카드 1장이 기록됐다.

GPU 실서버 시험에서 분류 및 검출 학습 도중 백엔드를 강제 종료한 뒤 같은 저장소로 재기동해 원래 작업이 완료됐다(2건 통과, 100.95초). 분류에서 독립 시험 분할의 수·혼동행렬 합계와 업로드 판정을 확인했고, 검출에서 클래스별 결과와 박스·판정 응답을 확인했다. 두 백엔드 추론기는 ONNX Runtime의 CPUExecutionProvider를 사용한다. 새 작업 두 개를 겹친 시험에서 첫 학습 배치를 마친 엔진 PID 3350220이 nvidia-smi의 GPU 0에서 2,596 MiB를 사용했다. 두 번째 작업은 queued였다. 첫 작업을 중지한 뒤 예약 해제와 해당 PID의 GPU 메모리 소멸, 두 번째 작업 완료를 확인했다. 장치 불일치 503 검사를 포함해 최종 CUDA 시험 4건 모두 통과했다(168.13초). GPU를 숨긴 회귀 실행은 28건 통과, CUDA 필수 시험 3건 건너뜀(162.93초)이었다.

### 합성 사진 200장 분류

학습 140장·검증 30장·시험 30장. 아래 최대 메모리는 학습 종료 시 PyTorch가 보고한 CUDA allocator 최대 예약량이다. nvidia-smi의 드라이버 전체 사용량과 다를 수 있다.

| 장치 | 설정 | 사전학습 | 학습 요청→완료(초) | 최대 예약(MiB) | 검증 정확도 | 시험 정답 |
|---|---|---|---:|---:|---:|---:|
| CPU | 빠르게 | 끔 | 39.6 | — | 0.50 | 15/30 |
| CUDA | 빠르게 | 끔 | 25.2 | 2086 | 0.50 | 15/30 |
| CPU | 정밀 | 끔 | 163.0 | — | 1.00 | 30/30 |
| CUDA | 정밀 | 끔 | 44.1 | 2086 | 1.00 | 30/30 |
| CUDA | 빠르게 | 켬 | 27.7 | 2086 | 1.00 | 30/30 |
| CUDA | 정밀 | 켬 | 43.4 | 2088 | 1.00 | 30/30 |

사전학습을 끈 같은 분할에서 CPU/CUDA 소요 시간 비율은 빠르게 1.57배, 정밀 3.70배였다. 분류의 첫 사전학습 실행에서 pytorchcv가 GitHub 릴리스의 EfficientNet-B0 가중치를 프로젝트 외부의 시험 캐시에 받아 사용했다. 후속 실행은 캐시를 재사용했다. 측정은 셀별 1회이고 같은 서버에서 일부 CPU 시험이 겹쳤다. 색이 다른 사각형을 찾는 합성 데이터는 학습·변환·추론의 동작과 실행 시간만 보여 준다. 고객 사진의 품질 수치나 가중치 재배포 권리 판단에는 사용할 수 없다.

### 합성 사진 200장 검출

학습 150장·검증 50장, 사진당 정답 상자 1개. 숫자는 내보낸 모델을 백엔드 CPU에서 평가한 결과다.

| 장치 | 설정 | 사전학습 | 학습 요청→완료(초) | 최대 예약(MiB) | 검출 성공 | 미검출 | 오검출 |
|---|---|---|---:|---:|---:|---:|---:|
| CPU | 빠르게 | 끔 | 66.3 | — | 0 | 50 | 177450 |
| CUDA | 빠르게 | 끔 | 46.8 | 714 | 0 | 50 | 177450 |
| CPU | 정밀 | 끔 | 349.0 | — | 50 | 0 | 0 |
| CUDA | 정밀 | 끔 | 100.4 | 728 | 50 | 0 | 0 |
| CUDA | 빠르게 | 켬 | 27.8 | 714 | 50 | 0 | 0 |
| CUDA | 정밀 | 켬 | 114.6 | 716 | 50 | 0 | 0 |

사전학습을 끈 검출의 CPU/CUDA 소요 시간 비율은 빠르게 1.42배, 정밀 3.48배였다. 빠르게 1에포크만 학습한 모델은 두 장치 모두 정답을 하나도 찾지 못했다. 사전학습을 켠 두 실행은 레시피의 yolox_tiny_8x8.pth로 완료했고 캐시에 20,382,386바이트 파일이 남았다. 기본값은 끔이다. 카드 간 분산 학습, 카드별 동시 학습, 고객 사진과 분할 모델의 제품 여정은 시험하지 않았다.

### 합성 사진 1,000장 분류

사전학습을 끄고 동일한 프로젝트와 분할(학습 700·검증 150·시험 150)을 재사용했다. 네 작업의 저장된 split_sha256이 모두 일치했다.

| 장치 | 설정 | 실제 에포크 | 학습 요청→완료(초) | 최대 예약(MiB) | 검증 정확도 | 시험 정답 |
|---|---|---:|---:|---:|---:|---:|
| CPU | 빠르게 | 5 | 183.0 | — | 1.00 | 150/150 |
| CUDA | 빠르게 | 5 | 54.2 | 2086 | 1.00 | 150/150 |
| CPU | 정밀 | 8 | 255.7 | — | 1.00 | 150/150 |
| CUDA | 정밀 | 14 | 95.0 | 2088 | 1.00 | 150/150 |

빠르게의 CPU/CUDA 시간 비율은 3.38배였다. 정밀의 2.69배는 제품 프리셋의 완료 시간 비율이다. 조기 종료 시점이 달라 직접적인 에포크당 속도 비교에는 사용할 수 없다.
