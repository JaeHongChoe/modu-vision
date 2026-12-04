# GetiTune 학습·ONNX 스파이크

## 이미지 분류

**판정은 조건부 채택.** GetiTune 0.4.0의 EfficientNet-B0으로 macOS arm64 CPU에서 학습, 체크포인트 저장, ONNX 내보내기, ONNX Runtime 추론까지 완료했다. 작업자가 분할된 데이터셋과 모델 설정을 넘기면 분류 학습 루프와 내보내기를 위임할 수 있다. 제품 전환은 **Linux 배포 이미지의 GPL/LGPL 구성 검토, 고객 데이터 평가, 작업 취소·복구 검증**을 통과한 뒤 진행한다. 이번 macOS 설치본에는 GPL로 빌드된 FFmpeg가 포함됐다.

## 재현

Apple M3 Pro, macOS 27.2.1 (26B131), Python 3.13.7, pip 25.2. GetiTune 0.4.0 기본 패키지에서 PyTorch 2.15.0, torchvision 0.29.2, Lightning 2.6.6, ONNX Runtime 1.26.0이 설치됐다. 추가 extra 없이 설치했고 학습 장치를 CPU로 지정했다. [GetiTune 0.4.0 배포 및 API](https://pypi.org/project/getitune/0.4.0/)

```sh
cd spikes/getitune
mkdir -p .tmp
python3.13 -m venv .venv
TMPDIR="$PWD/.tmp" /usr/bin/time -p .venv/bin/python -m pip install 'getitune==0.4.0' onnxruntime > install.log 2>&1
.venv/bin/python -m pip check
.venv/bin/python -m pip freeze --all
du -sk .venv

# 위 install 명령 대신 같은 macOS arm64 환경의 확인된 버전으로 설치
TMPDIR="$PWD/.tmp" .venv/bin/python -m pip install -r requirements-macos-arm64-py313.txt

# runs/ 아래의 이름은 실행마다 새로 지정
PRETRAINED_WEIGHTS_CACHE_DIR="$PWD/.cache/scratch-weights" TMPDIR="$PWD/.tmp" \
    /usr/bin/time -p .venv/bin/python -u smoke.py scratch-final > scratch-final.log 2>&1
TMPDIR="$PWD/.tmp" /usr/bin/time -p .venv/bin/python -u smoke.py pretrained-final --pretrained > pretrained-final.log 2>&1
```

`smoke.py`의 한 번 실행으로 합성 RGB PNG 48장(학습 32, 검증 8, 최종 시험 8)을 생성하고 두 클래스를 학습한다. 시드 472, 224×224, 배치 8, 3에포크, FP32, Torch 스레드 4개, 데이터 로더 워커 0개로 실행했다. Datumaro experimental 형식의 `metadata.json`, `data.parquet`, `images/`를 만들고 샘플마다 학습·검증·시험 분할과 라벨을 기록했다. 클래스 인덱스는 `[red, blue]`로 검증했다. 분할마다 별개의 이미지를 생성했다.

## 측정 결과

설치에 102.25초가 걸렸고 `pip check`는 `No broken requirements found.`를 반환했다. `du -sk .venv`는 **2,472,120 KiB (약 2.36 GiB)**였다. 합성 Datumaro 데이터셋은 약 5,960 KiB였다. 아래 두 실행은 동시에 돌렸고 사전학습 실행의 가중치는 앞선 다운로드가 채운 캐시에서 읽었다.

| 항목 | 무작위 초기화 | 사전학습 |
| --- | ---: | ---: |
| 설정 및 데이터 생성 | 3.55초 | 3.91초 |
| 학습 | 22.91초 | 22.40초 |
| GetiTune 예측 | 1.29초 | 1.29초 |
| ONNX 내보내기 | 10.38초 | 10.55초 |
| ORT 세션 생성 및 8장 비교 | 2.16초 | 3.31초 |
| 전체 경과 시간(초기 import 포함) | 50.73초 | 50.90초 |
| 최우수 체크포인트 | 32,452,545 B | 32,452,609 B |
| ONNX | 16,941,273 B | 16,941,273 B |
| 검증 정확도 / F1 | 0.50 / 0.333 | 1.00 / 1.00 |
| 보류 이미지 정답 | 4/8 | 8/8 |
| GetiTune과 ORT 클래스 일치 | 8/8 | 8/8 |
| 최대 로짓 절대 오차 | 2.61e-08 | 3.34e-06 |
| 최대 확률 절대 오차 | 5.96e-08 | 7.15e-07 |

무작위 초기화 모델은 보류 8장을 모두 `blue`로 분류했다. 사전학습 모델은 이 합성 데이터에서 색상으로 두 클래스를 구분했다. 실험은 호출과 변환 계약의 검증이며 현장 불량 사진에서의 성능은 미측정이다.

`pretrained-final.log` 발췌

```text
train_epoch=1 global_step=4
train_epoch=2 global_step=8
validation_epoch=3 global_step=12
train_epoch=3 global_step=12
`Trainer.fit` stopped: `max_epochs=3` reached.
ONNX input='image' [1, 3, 224, 224] tensor(float) output='linear' providers=['CPUExecutionProvider']
testing-red-00.png truth=red torch=red ort=red torch_prob=[0.9148529767990112, 0.08514702320098877] ort_prob=[0.9148528575897217, 0.08514711260795593]
testing-blue-00.png truth=blue torch=blue ort=blue torch_prob=[0.05259892717003822, 0.9474010467529297] ort_prob=[0.052598606795072556, 0.9474013447761536]
agreement=8/8 accuracy=8/8 max_abs_logit_error=3.34e-06 max_abs_probability_error=7.15e-07
```

`scratch-final.log` 발췌

```text
setup_s=3.55 pretrained=False torch=2.15.0
testing-red-00.png truth=red torch=blue ort=blue torch_prob=[0.49338793754577637, 0.5066120624542236] ort_prob=[0.49338793754577637, 0.5066120624542236]
agreement=8/8 accuracy=4/8 max_abs_logit_error=2.61e-08 max_abs_probability_error=5.96e-08
```

## 학습 작업자 연동

| 단계 | 호출과 계약 |
| --- | --- |
| 데이터 | 작업자가 프로젝트 데이터 버전과 확정 분할을 Datumaro로 내보낸다. `getitune.engine.create_engine(model="efficientnet_b0", task="MULTI_CLASS_CLS", data=dataset_dir, work_dir=job_dir, device="cpu", **overrides)`로 초기화한다. `data`에 `DataModule` 인스턴스를 넘기는 방법도 소스에서 확인했다. 이 실행은 데이터셋 경로 방식을 사용했다. `model.init_args.pretrained`와 `data.train_subset.batch_size` 등의 점 구분 키는 CLI 파서에 전달된다. |
| 학습 및 진행 | `engine.train(max_epochs=…, precision="32-true", callbacks=[…])`은 동기 호출이다. Lightning `Callback`의 `on_train_epoch_end`에서 `trainer.current_epoch`, `max_epochs`, `global_step`을 읽고, 검증 시점에는 `trainer.callback_metrics`를 기존 작업 상태에 기록할 수 있다. 이 스크립트는 에포크와 스텝을 출력한다. GetiTune이 검증 주기를 조정할 수 있어서 검증 결과가 매 에포크에 생기지는 않는다. |
| 취소 | 워커의 취소 이벤트를 Lightning `on_train_batch_end`에서 확인하여 `trainer.should_stop = True`로 협력 중단시키는 연동이 가능하다. 검증 주기와 최소 스텝·에포크 조건에 따라 종료 시점이 달라질 수 있다. 기존 워커 관리자가 작업 소유권을 확인한 프로세스만 대상으로 종료를 관리하고, 취소 요청 상태에서는 `train`이 반환해도 내보내기·모델 등록을 건너뛰어야 한다. 첫 검증 전 취소 시 유효한 best checkpoint가 없을 수 있다. 취소와 재개는 소스 확인 범위다. |
| 체크포인트 | 학습 후 `Path(engine.checkpoint)`가 best 경로다. 여기서는 `checkpoints/epoch_002.ckpt`가 선택됐고 작업 디렉터리에 `last.ckpt`와 `best_checkpoint.pt` 복사본이 생겼다. `resume=True, checkpoint=...`는 Lightning의 전체 학습 상태 재개 경로이고, 일반 `checkpoint=...`는 가중치 초기화 경로다. 재개 후 결과는 미검증이다. |
| ONNX | 같은 체크포인트를 `engine.predict(checkpoint=...)`와 `engine.export(checkpoint=..., export_format=ExportFormat.ONNX)`에 명시한다. 내보낸 `image`는 FP32 NCHW 고정 배치 1과 224×224를 받고 `linear`는 클래스 로짓을 반환한다. opset은 20이었다. RGB를 [0, 1]로 스케일하고 레시피의 평균과 표준편차로 정규화한다. 클래스 확률이 필요하면 로짓에 softmax를 적용한다. 파일의 `model_info label_info`에 클래스 순서가 들어 있다. |

실행 엔진은 `onnxruntime.InferenceSession(..., providers=["CPUExecutionProvider"])`로 직접 열었다. 스크립트는 원본 PNG에서 독립적으로 만든 ORT 입력을 GetiTune 쪽 입력 텐서와 비교하고, `forward_for_tracing`과 ONNX의 로짓, `predict`와 ONNX softmax의 확률, 최종 클래스를 모두 비교한다. 학습 작업자 연동 지점은 `backend/api/routes_training.py`의 작업 상태와 소유 프로세스 관리 경계다.

## 사전학습 가중치

기본 레시피의 EfficientNet-B0 생성자는 사전학습을 사용한다. `PytorchcvWeightsLoader`가 `pytorchcv`의 모델 저장소를 통해 ImageNet-1K용 가중치를 GitHub에서 받았다. 압축 해제된 파일은 **21,394,242 B**, SHA-1은 `0e3861300b8f1d1d0fb1bd15f0e06bba1ad6309b`로 모델 저장소의 기록과 일치했다. 프로젝트 루트 코드는 MIT이고 릴리스 페이지에는 가중치 자체에 대해 별도 명시된 라이선스가 없었다. 배포 전 가중치 권리를 확인해야 한다. 꺼진 상태에서는 별도 빈 캐시 경로로 실험했고 해당 디렉터리와 가중치 파일이 생성되지 않은 채 학습 및 내보내기가 완료됐다. [릴리스](https://github.com/osmr/imgclsmob/releases/tag/v0.0.364) · [가중치 다운로드](https://github.com/osmr/imgclsmob/releases/download/v0.0.364/efficientnet_b0-0752-0e386130.pth.zip) · [저장소 코드 라이선스](https://github.com/osmr/imgclsmob/blob/master/LICENSE)

## 설치 구성과 라이선스

설치된 139개 Python 배포판의 정확한 버전과 라이선스는 [LICENSES.md](LICENSES.md) 및 [버전 목록](requirements-macos-arm64-py313.txt)에 있다. Python 배포판의 선언에서 AGPL/GPL/LGPL/비상업 전용 패키지는 확인되지 않았고 `ultralytics`와 `ultralytics-thop`는 목록에 없었다. GetiTune 휠에는 DINOv3 등 미사용 모델의 레시피와 구현도 포함된다. 이 실행에서 사용한 백본은 EfficientNet-B0이며 확인된 외부 가중치 다운로드는 위 한 건이었다.

| 설치 위치 | 확인한 GPL/LGPL 항목 |
| --- | --- |
| `opencv-python-headless` 4.14.0.94 | `cv2/.dylibs/libavcodec.61.19.101.dylib`의 빌드 문자열에 `--enable-gpl --enable-version3`이 있고 라이선스 문자열은 **GPL version 3 or later**다. x264는 GPL-2.0-or-later, x265는 GPL-2.0 또는 상용 조건으로 제공된다. 이 휠에는 libbluray, aribb24, fribidi, glib, gnutls, gmp, graphite2, idn2, intl, mp3lame, nettle/hogweed, soxr, ssh, tasn1, unistring, vidstab 등 추가 라이브러리가 들어 있다. GPL/LGPL 또는 복수 라이선스 검토 대상은 아래에 적었다. |
| `av` 19.0.2 | 번들 FFmpeg의 `libavcodec.63.1.102.dylib`는 **LGPL version 3 or later**로 표시된다. 동일 휠에 `libx264.165.dylib`, `libx265.217.dylib`가 있다. 코덱의 배포 권리는 별도 확인이 필요하다. |
| `scipy` 1.18.1 | `scipy/.dylibs`의 `libgcc_s`, `libgfortran`은 GPL-3.0-or-later 및 GCC Runtime Library Exception 적용, `libquadmath`는 LGPL-2.1-or-later. NumPy의 동봉 고지에도 같은 항목이 있으나 이 macOS NumPy 설치본에는 해당 dylib가 확인되지 않았다. |
| `shapely` 2.2.0 | `shapely/.dylibs/libgeos*`가 포함됐고 `LICENSE_GEOS`에서 LGPL-2.1을 확인했다. |
| `setuptools` 84.2.1 | `setuptools/_vendor/autocommand-2.2.2.dist-info/METADATA`는 LGPLv3로 표시한다. |
| `openvino` 2026.4.1 | 동봉된 범용 제3자 고지에 GCC 예외와 liburing(LGPL-2.1 또는 MIT, OpenVINO는 MIT 선택)이 있다. 이 두 항목은 현재 macOS wheel에서 별도 dylib로 확인되지 않았다. |
| `matplotlib`, `pillow`, `opencv-python-headless` | 포함된 FreeType의 선택지는 FTL 또는 GPL-2.0-or-later다. Matplotlib은 동봉 고지의 `ft2font`, Pillow와 OpenCV는 각각 `.dylibs/libfreetype.6.dylib`에서 확인했다. |

OpenCV 바이너리의 추가 확인 대상은 GPL 계열인 Rubber Band, LGPL 계열인 libbluray·aribb24·FriBidi·GLib·GnuTLS·gettext(`libintl`)·LAME·SoXR·libssh·libtasn1·vid.stab, GPL/LGPL 또는 다른 선택지가 있는 GMP·Graphite2·libidn2·Nettle/Hogweed·libunistring이다. Python 메타데이터와 확인 가능한 네이티브 파일을 조사했다. 정적 링크 및 모든 제3자 구성 요소를 확인하는 배포용 SBOM은 대상 Linux 이미지에서 별도로 검증해야 한다. [FFmpeg 라이선스](https://ffmpeg.org/legal.html) · [PyAV 휠](https://pypi.org/project/av/19.0.2/) · [x264](https://www.videolan.org/developers/x264.html) · [x265](https://www.videolan.org/developers/x265.html)

실제 휠의 빌드를 확인한 명령과 결과

```sh
strings .venv/lib/python3.13/site-packages/cv2/.dylibs/libavcodec.*.dylib | grep 'libavcodec license:'
# libavcodec license: GPL version 3 or later
strings .venv/lib/python3.13/site-packages/av/.dylibs/libavcodec.*.dylib | grep 'libavcodec license:'
# libavcodec license: LGPL version 3 or later
```

## 실행 중 확인한 문제

- 첫 콜드 실행에서 Matplotlib 폰트 캐시 생성과 네이티브 모듈 로딩 때문에 엔진 진입이 느렸다. 첫 실패 실행의 전체 경과는 92.88초였다. macOS의 Torch subprocess redirect 미지원 경고, Torch JIT와 RF-DETR API의 사용 중단 예정 경고는 최종 실행에도 나타났다.
- `enable_progress_bar=False`는 GetiTune이 추가하는 `RichProgressBar`와 충돌했다. 다음 시도의 `logger=False`도 `LearningRateMonitor` 때문에 실패했다. 스크립트는 기본 진행 표시와 CSV/TensorBoard 로거를 사용한다. `train(callbacks=…)`는 레시피의 콜백 목록을 덮어쓰므로 `engine.trainer_params`에서 읽은 콜백에 진행 콜백을 추가해 전달했다.
- 소규모 데이터라 데이터 로더 워커 수와 로깅 간격에 관한 경고가 나왔다. `AdaptiveTrainScheduling`이 검증 간격을 1에서 3으로 바꿔 이 실행에서는 3번째 에포크에만 검증했다. 작업 진행은 학습 에포크 콜백으로 확인했다.
- 0.4.0 분류 레시피의 Normalize는 `GPUAugmentationCallback`으로 검증과 시험에 적용되지만 `predict` 훅에는 적용되지 않는다. 스크립트에 동일한 정규화를 하는 예측 콜백을 전달했다. 처음 비교에서 `predict`의 softmax 확률과 ONNX 로짓을 직접 대조해 실패했다. 최종 비교에서는 로짓과 확률을 각각 같은 단계의 값으로 검증했다.
- Torch 내보내기 과정에서 `exported_model.onnx.data`도 생겼다. GetiTune이 다시 저장한 최종 ONNX의 initializer에는 외부 데이터 참조가 없었고, 두 실행에서 각각 ONNX 파일만 별도 경로에 복사해 ORT 추론을 확인했다. 배포할 때는 최종 그래프의 외부 파일 참조를 확인하고 필요한 파일을 함께 등록해야 한다.

## 남은 검증

- 실제 배포 Linux 서버에서 CPU와 CUDA의 버전 고정, 설치 크기, 네이티브 라이선스 및 ONNX 추론. macOS MPS도 이번 범위 밖이다.
- 분류 고객 사진의 LOT·촬영 그룹 기반 분할과 정확도·미검출·과검출, 보류 이미지의 리사이즈와 비정방형 입력 처리, 기존 검사 패키지 입출력 호환.
- 워커 통합 환경에서 취소·실패·재개, 체크포인트 게시와 자원 회수.

## 검출·의미 분할 재현 환경

같은 [버전 목록](requirements-macos-arm64-py313.txt)으로 별도 가상 환경을 구성했다. Apple M3 Pro, macOS 27.2.1 (26B131), Python 3.13.5에서 GetiTune 0.4.0, Torch 2.15.0, ONNX Runtime 1.26.0을 사용했다. `pip check`가 통과했고 `pip freeze --all`은 버전 목록과 일치했다. 추가 패키지와 extras 없이 실행했다. 휠 메타데이터에서 GetiTune은 Apache-2.0이며, `ultralytics`는 설치하지 않은 선택 extra다. `rfdetr==1.8.0`은 분류 때와 같은 기본 의존성이다. OpenCV 번들 FFmpeg 등은 두 과제에 대해서도 Linux 배포 이미지에서 라이선스 확인이 필요하다.

두 스크립트는 시드 472로 RGB PNG를 각 48장 생성한다. 학습 32장, 검증 8장, 보류 8장으로 나눴으며 보류 이미지는 학습·검증에 등장하지 않는다. 한 장에 색상과 모양이 다른 결함 1개 또는 2개가 있다. CPU FP32, 기본 입력 크기, 학습·검증 배치 4, 예측 배치 1, Torch 스레드 4개, 로더 워커 0개, 3에포크를 사용했다. 검증은 `AdaptiveTrainScheduling`이 조정한 2번째 에포크에 수행하므로 베스트 파일명은 0부터 세는 `epoch_001.ckpt`다. 초기 검출 실행은 문자열로 반환된 `engine.checkpoint`에서 `.name`을 바로 읽어 실패했다. 공용 스크립트는 경로를 `Path`로 변환한 뒤 같은 체크포인트를 예측과 내보내기에 명시한다. 각 명령의 실행 이름은 `runs/` 아래에 새로 만들어야 한다.

학습 작업자는 분류와 같은 동기 `engine.train` 호출을 사용한다. 레시피 콜백에 Lightning 콜백을 추가해 에포크·스텝을 기록하고, 검증 때 과제별 지표를 작업 상태에 반영할 수 있다. 기존 작업자가 소유한 프로세스에서 배치 사이에 취소를 확인해 `trainer.should_stop`을 설정하는 방식은 두 과제에도 적용 가능하다. 취소 상태에서는 반환된 체크포인트가 있어도 내보내기와 등록을 건너뛰고 프로세스 종료와 자원 회수를 확인해야 한다. 이 스파이크에서 취소·재개와 작업 등록은 미검증이다.

두 스크립트 모두 PNG에서 ORT 입력을 별도로 만들고 GetiTune 예측 입력과 비교한다. 분류와 동일하게 0.4.0 예측 훅에는 레시피의 정규화를 명시적으로 추가했다. ORT에는 RGB를 NCHW FP32로 바꾸고 255로 나눈 뒤 평균 `[0.485, 0.456, 0.406]`을 빼고 표준편차 `[0.229, 0.224, 0.225]`로 나눈 값을 넣는다. 메타데이터의 `input_dtype`은 `u8`로 기록되지만 그래프의 실제 입력은 `tensor(float)`다. 클래스 순서는 `model_info label_info`에 들어 있다. 내보낸 ONNX만 별도 디렉터리에 복사해 ONNX checker와 ORT CPU 세션으로 연다.

```sh
cd spikes/getitune
mkdir -p .tmp
python3.13 -m venv .venv
TMPDIR="$PWD/.tmp" .venv/bin/python -m pip install -r requirements-macos-arm64-py313.txt
.venv/bin/python -m pip check
diff -u requirements-macos-arm64-py313.txt <(.venv/bin/python -m pip freeze --all)
```

측정한 사전학습 실행은 앞서 다운로드한 파일을 캐시에서 읽었다. 두 무작위 초기화 실행에는 각각 별도의 빈 캐시 경로를 지정했고 해당 디렉터리와 가중치 파일이 생성되지 않았다. 전체 경과는 `/usr/bin/time -p`의 `real`이며 초기 import를 포함한다. 같은 명령을 새 실행 이름으로 한 번 더 돌려 박스·픽셀 일치와 ONNX 크기를 재현했다. 재실행 전체 경과는 검출 무작위 초기화 45.77초와 사전학습 60.96초, 분할 무작위 초기화 192.97초와 사전학습 343.84초였다. 다른 학습 프로세스와 실행 시간이 일부 겹쳐 이 기기의 단독 처리량 측정으로 쓰기 어렵다.

## 객체 검출 — YOLOX-Tiny

**판정은 기술 검증 통과.** YOLOX-Tiny의 사전학습을 켠 실행에서 보류 8장의 최종 박스 12개가 GetiTune과 ORT에서 일치했다. 이 실행에서 NMS가 최종 점수 기준을 넘은 후보 60개를 12개로 줄였다. 무작위 초기화도 끝까지 실행됐으나 정답 결함은 찾지 못했다. YOLOX 경로가 동작해 RF-DETR Nano는 실행 대상에서 제외했다. 현장 검출 품질, 비정방형 입력, Linux CPU·CUDA, 배포할 사전학습 파일의 이용 조건은 확인이 필요하다.

```sh
cd spikes/getitune
PRETRAINED_WEIGHTS_CACHE_DIR="$PWD/.cache/det-scratch" TMPDIR="$PWD/.tmp" \
    /usr/bin/time -p .venv/bin/python -u smoke_detection.py det-scratch-parity > det-scratch-parity.log 2>&1
PRETRAINED_WEIGHTS_CACHE_DIR="$PWD/.cache/det-pretrained" TMPDIR="$PWD/.tmp" \
    /usr/bin/time -p .venv/bin/python -u smoke_detection.py det-pretrained-parity --pretrained > det-pretrained-parity.log 2>&1
```

| 항목 | 무작위 초기화 | 사전학습 |
| --- | ---: | ---: |
| 준비 / 학습 | 3.57초 / 19.45초 | 5.26초 / 19.45초 |
| GetiTune 예측 / ONNX 내보내기 | 1.57초 / 5.03초 | 1.91초 / 7.25초 |
| ORT 세션 및 8장 비교 / 전체 | 3.35초 / 48.72초 | 1.55초 / 46.54초 |
| 베스트 체크포인트 | 40,579,263 B | 40,579,263 B |
| 단일 ONNX | 20,976,960 B | 20,976,975 B |
| 일치한 최종 박스 수 | 28,392 | 12 |
| 정답과 같은 클래스에서 IoU ≥ 0.5 | 0/12 | 11/12 |

무작위 초기화 모델은 confidence threshold 0.1에서 모든 그리드 후보를 반환했다. 그 결과 위 박스 일치는 변환 재현성을 확인하며, 검출 정확도는 같은 클래스·IoU 기준의 별도 행에서 확인할 수 있다.

`det-pretrained-parity.log` 발췌

```text
validation_epoch=2 global_step=16
train_epoch=3 global_step=24
export_s=7.25 onnx_bytes=20976975 opsets=[('', 18)] graph_nms=False
ONNX input=[('image', [1, 3, 416, 416], 'tensor(float)')]
ONNX output=[('boxes', [1, 3549, 5], 'tensor(float)'), ('labels', [1, 3549], 'tensor(int64)')]
score_floor=0.01 nms_iou=0.65 prediction_threshold=0.8500000000000001
matched_boxes=12 above_threshold_before_nms=60 truth_recall_at_iou_0.5=11/12 max_box_error_px=3.81e-05 max_score_error=5.36e-07 max_raw_box_error_px=0.00467 max_raw_score_error=4.2e-06 below_floor_label_diffs=2125
```

검출 비교는 클래스별로 박스를 1대1로 짝지어 좌표와 점수를 확인한다. 초기 실행에서 거의 같은 점수로 반환되는 후보들의 순서가 달랐고 최종 결과를 행 순서대로 비교하는 검증이 실패했다. 사전학습 실행에서는 전체 후보 좌표에 적용한 초기 허용 오차 0.002 px도 넘었다. 최종 비교에서 전체 후보의 절대 허용 오차는 0.05 px, NMS와 점수 필터를 통과한 최종 박스의 절대 허용 오차는 0.002 px로 뒀다(상대 허용 오차 각각 1e-5). 사전학습 실행의 전체 그리드에서 점수 하한 미만인 후보의 클래스 ID가 2,125개 달랐다. 하한을 통과한 후보와 최종 박스의 클래스는 일치했다.

`create_engine(model="yolox_tiny", task="DETECTION", …)`에 Datumaro experimental 데이터셋 디렉터리를 넘긴다. 샘플당 RGB 이미지, `float32 [N,4]` XYXY 픽셀 좌표, 같은 순서의 객체별 `uint16 [N]` 클래스 ID와 분할을 기록한다. 이 실행의 클래스 인덱스는 0 `pit`, 1 `scratch`다. 작업 진행에 사용할 검증 지표는 `val/map`이다.

기본 사전학습 파일은 OpenVINO 저장소의 `yolox_tiny_8x8.pth`다. 다운로드한 파일은 20,382,386 B, SHA-256은 `4ff3b67e005a6356a5794f5fbc42b133e077aa30ddcb0449b2153cfd953a0030`이다. 로더가 80클래스 분류 헤드와 이번 2클래스 헤드의 크기 차이를 알린 뒤 학습을 진행했다. OpenVINO는 원본 YOLOX 모델과 Geti FP16 IR을 Apache-2.0으로 표시한다. 그 고지에서 이 URL의 PyTorch 파일을 직접 특정하는 별도 문구는 확인하지 못했다. [레시피 가중치](https://storage.openvinotoolkit.org/repositories/openvino_training_extensions/models/object_detection/v2/yolox_tiny_8x8.pth) · [Open Model Zoo 라이선스](https://github.com/openvinotoolkit/open_model_zoo/blob/master/models/public/yolox-tiny/README.md#legal-information) · [Geti FP16 IR 모델 카드](https://huggingface.co/OpenVINO/yolox_tiny-fp16-ov)

### 검출 런타임 계약

1. GetiTune은 안티앨리어싱을 적용한 bilinear 리사이즈로 비율을 유지해 416×416 안에 넣고 우측과 하단을 픽셀값 114(정규화 전 [0, 1] 스케일에서는 114/255)로 채운다. 후보 좌표를 원본으로 되돌릴 때는 반올림한 리사이즈 크기에서 계산한 x·y 배율로 각각 나눈다. 이번 시험은 원본이 416×416이라 배율은 1이다. 비정방형 보류 이미지의 리사이즈, 복원, 이미지 경계에서의 표시 및 클리핑은 미검증이다.
2. 기본 `export_nms=False` 그래프는 8·16·32 보폭의 그리드 회귀를 XYXY 픽셀 좌표로 디코딩한다. 그래프 내부에서 `sigmoid(objectness) × sigmoid(class)`를 계산하고 가장 높은 클래스 점수와 ID를 선택한다. `boxes`의 마지막 축은 `[x1,y1,x2,y2,score]`이며 `labels`는 후보별 정수 클래스 ID다. 런타임은 이 값을 바로 사용한다. 확인된 ONNX는 배치 1 고정이다.
3. `engine.predict`와 맞추려면 후보 점수가 0.01 이상인 것만 사용하고 점수 내림차순으로 클래스별 greedy NMS를 수행한다. IoU가 0.65보다 큰 같은 클래스의 후순위 박스를 제거한다. 이후 검증에서 정한 confidence threshold를 **초과**한 박스만 반환한다. threshold가 0이면 이 마지막 필터를 생략한다. 스크립트는 엔진에서 유효 threshold를 읽는다. 별도 워커가 그래프를 등록할 때는 실제 적용한 점수 및 NMS 기준을 산출물 설정에 기록한다. 기본 export 메타데이터의 일반 `iou_threshold=0.5`는 YOLOX PyTorch 헤드가 사용하는 0.65와 다르다. 0.4.0의 YOLOX 헤드 PyTorch NMS 경로는 설정에 있는 `max_per_img=100`을 적용하지 않는다.

## 의미 분할 — SegNeXt-Tiny

**판정은 기술 검증 통과.** 두 초기화 모두 CPU 학습, ONNX 내보내기와 ORT 추론을 완료했다. 보류 8장 각각에서 GetiTune과 ORT의 모든 픽셀이 일치했다. 무작위 초기화 모델은 두 결함을 일부 분할했다. 사전학습 모델은 3에포크 실행에서 보류 이미지의 모든 픽셀을 배경으로 예측했다. 현장 분할 품질과 사전학습의 효과는 별도의 평가가 필요하다.

```sh
cd spikes/getitune
PRETRAINED_WEIGHTS_CACHE_DIR="$PWD/.cache/seg-scratch" TMPDIR="$PWD/.tmp" \
    /usr/bin/time -p .venv/bin/python -u smoke_segmentation.py seg-scratch-verified > seg-scratch-verified.log 2>&1
PRETRAINED_WEIGHTS_CACHE_DIR="$PWD/.cache/seg-pretrained" TMPDIR="$PWD/.tmp" \
    /usr/bin/time -p .venv/bin/python -u smoke_segmentation.py seg-pretrained-verified --pretrained > seg-pretrained-verified.log 2>&1
```

| 항목 | 무작위 초기화 | 사전학습 |
| --- | ---: | ---: |
| 준비 / 학습 | 5.25초 / 249.10초 | 6.02초 / 243.91초 |
| GetiTune 예측 / ONNX 내보내기 | 4.28초 / 3.97초 | 5.40초 / 5.06초 |
| ORT 세션 및 8장 비교 / 전체 | 5.37초 / 277.39초 | 5.40초 / 275.51초 |
| 베스트 체크포인트 | 51,332,883 B | 51,332,883 B |
| 단일 ONNX | 18,632,610 B | 18,609,926 B |
| ORT·GetiTune 일치 픽셀 | 2,097,152/2,097,152 | 2,097,152/2,097,152 |
| 정답 마스크 IoU (pit / scratch) | 0.1917 / 0.0792 | 0 / 0 |

`seg-scratch-verified.log` 발췌

```text
validation_epoch=2 global_step=16
train_epoch=3 global_step=24
export_s=3.97 onnx_bytes=18632610 opsets=[('', 20)] graph_nms=False
ONNX input=[('image', [1, 3, 512, 512], 'tensor(float)')]
ONNX output=[('softmax_1', [1, 3, 512, 512], 'tensor(float)')]
testing-03.png pixel_agreement=262144/262144 predicted_pixels=[259045, 2800, 299]
pixel_agreement=2097152/2097152 max_probability_error=1.19e-06 truth_IoU={'background': 0.9606, 'pit': 0.1917, 'scratch': 0.0792}
```

`seg-pretrained-verified.log` 발췌

```text
testing-03.png pixel_agreement=262144/262144 predicted_pixels=[262144, 0, 0]
pixel_agreement=2097152/2097152 max_probability_error=6.91e-06 truth_IoU={'background': 0.9516, 'pit': 0.0, 'scratch': 0.0}
```

`create_engine(model="segnext_t", task="SEMANTIC_SEGMENTATION", …)`에 Datumaro experimental 데이터셋 디렉터리를 넘긴다. 샘플당 RGB 이미지와 `uint8 [1,H,W]` 정수 마스크를 같은 분할로 기록한다. `MaskCategories`에는 0 `background`, 1 `pit`, 2 `scratch`를 순서대로 넣는다. 레시피의 무시 값은 255이며 이번 마스크에는 쓰지 않았다. 작업 진행에 사용할 검증 지표는 `val/Dice`다.

기본 사전학습 파일은 OpenMMLab의 MSCAN-T 백본 `mscan_t_20230227-119e8c9f.pth`다. 다운로드한 파일은 50,432,382 B, SHA-256은 `119e8c9f4479cb5ed7906c26adc3c9fe722d5c5fff63651549669bff941d11c4`이다. 백본 로더가 분류용 `head.weight`와 `head.bias`를 건너뛰었다. MMSegmentation은 SegNeXt 모델 컬렉션을 Apache-2.0으로 표기하고, 레시피에서 이 백본 파일을 참조한다. 컬렉션이 가중치 항목으로 직접 명시하는 파일은 ADE20K로 학습한 전체 분할 모델이며, 백본 파일에 대한 별도 라이선스 고지는 확인하지 못했다. [MMSegmentation 모델 목록](https://github.com/open-mmlab/mmsegmentation/blob/main/configs/segnext/metafile.yaml) · [백본 URL을 쓰는 설정](https://github.com/open-mmlab/mmsegmentation/blob/main/configs/segnext/segnext_mscan-t_1xb16-adamw-160k_ade20k-512x512.py) · [레시피 가중치](https://download.openmmlab.com/mmsegmentation/v0.5/pretrain/segnext/mscan_t_20230227-119e8c9f.pth)

### 분할 런타임 계약

레시피는 RGB를 안티앨리어싱을 적용한 bilinear 방식으로 512×512에 맞춘다. ONNX는 입력 해상도로 bilinear 보간(`align_corners=True`)한 로짓에 softmax를 적용한 값을 FP32 `[1,3,512,512]`로 반환한다. 런타임은 클래스 축에 `argmax`를 적용해 클래스 ID 마스크를 얻는다. 정수 마스크를 원본 해상도로 되돌릴 때 클래스 ID를 보존하려면 nearest-neighbor를 사용한다. 이번 시험의 원본과 입력 크기는 512×512로 같았다. 비정방형 원본 복원, 255 무시 영역의 학습·평가 왕복, 현장 데이터에서의 경계와 작은 결함 성능, Linux CPU·CUDA는 미검증이다.
