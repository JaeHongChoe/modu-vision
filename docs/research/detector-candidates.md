# 검출·분할 교체 후보: 출처 확인과 CPU 통합

2026-12-04. 이 문서는 공개 저장소를 직접 받아 확인한 사실과, GPU가 없는 개발 기기에서 CPU로 실행한 측정만 적는다. 읽기만 한 수치에는 "게시"를 붙인다. 가중치는 배포물에 넣지 않았고, 자동으로 받지 않는다. 운영자가 해시를 맞춘 파일을 둔다.

비교 어댑터는 `spikes/detector_candidates/`다. 라이선스는 저장소 루트의 MIT다. SAHI 코드는 가져오지 않았다. 타일 생성과 상자 병합은 이 모듈에 새로 썼다.

## 1. 출처에서 확인한 라이선스

세 저장소의 GitHub API `license.spdx_id`는 2026-12-04에 모두 `Apache-2.0`이었다. 각 `LICENSE` 파일의 첫 줄은 같다.

> Apache License
> Version 2.0, January 2004
> http://www.apache.org/licenses/

| 저장소 | 기본 브랜치 | 코드 라이선스 | 가중치에서 더 좁은 조건 |
|---|---|---|---|
| [roboflow/rf-detr](https://github.com/roboflow/rf-detr) | `develop` | Apache-2.0 | Nano·Small·Medium·Large 검출과 모든 RF-DETR-Seg는 Apache-2.0. Atto·Femto·Pico·XL·2XL 검출은 `rfdetr[plus]`의 Roboflow Platform Model License 1.0이라 이 비교에서 뺀다. |
| [Peterande/D-FINE](https://github.com/Peterande/D-FINE) | `master` | Apache-2.0 | README: Objects365로 학습하거나 사전학습한 체크포인트(`*_obj365`, `*_obj2coco`)는 Objects365 조건을 받을 수 있어 D-FINE 라이선스만으로 상용 사용이 가능하다고 보지 말 것. |
| [lyuwenyu/RT-DETR](https://github.com/lyuwenyu/RT-DETR) | `main` | Apache-2.0 | 원 저장소만 쓴다. Ultralytics 포장은 AGPL-3.0이라 제외한다. |

RF-DETR README의 라이선스 표는 패키지, Nano·Small·Medium·Large 검출, 모든 RF-DETR-Seg를 Apache 2.0으로 적고, "closed-source, commercial products, including self-hosted deployments"에 쓸 수 있다고 적는다. 설치한 `rfdetr` 1.13.0의 패키지 메타데이터 `License`도 `Apache License 2.0`이다.

### 학습 데이터가 가중치에 남기는 조건

COCO 주석 조건은 [cocodataset.org/dataset/termsofuse.htm](https://cocodataset.org/dataset/termsofuse.htm)에서 2026-12-04에 받았다.

> The annotations in this dataset along with this website belong to the COCO Consortium and are licensed under a Creative Commons Attribution 4.0 License. The COCO Consortium does not own the copyright of the images. Use of the images must abide by the Flickr Terms of Use.

Objects365 조건은 [objects365.org/download.html](https://www.objects365.org/download.html)에서 같은 날 받았다.

> The Objects365 dataset is available for the academic purpose only. … You will NOT distribute the above images.

주석은 CC BY 4.0이지만, 데이터셋 전체는 학술 목적으로만 열린다. 따라서 Objects365로 학습한 가중치와, 그 가중치로 COCO를 미세조정한 파일은 제품 초기화 파일로 쓰지 않는다. COCO만으로 학습한 파일은 주석 licence가 CC BY 4.0이고 이미지는 Flickr 조건이다. 파생 가중치의 재배포를 COCO가 별도로 금지한다는 문장은 이 페이지에 없다. 재배포자는 파일 해시, 출처 URL, Apache-2.0 고지, COCO 출처 표시를 남긴다.

DINOv2 원 가중치(RF-DETR 백본)는 [facebookresearch/dinov2](https://github.com/facebookresearch/dinov2) README 660행에서 확인했다.

> DINOv2 code and model weights are released under the Apache License 2.0.

같은 README는 X-Ray DINO와 Cell-DINO를 비상업 라이선스로 따로 적는다. RF-DETR이 쓰는 것은 그 변형이 아니다. DINOv3는 이 제품의 기존 결정대로 쓰지 않는다.

HGNetv2(D-FINE)와 PResNet-vd(RT-DETRv2)의 백본 코드가 있는 PaddleDetection은 Apache-2.0이다. 두 백본은 ImageNet 사전학습이다. ImageNet 이미지 자체의 재배포 조건은 이 조사에서 가중치 파일에 대한 별도 고지로 확인하지 못했다.

### 재배포자가 알아야 하는 것

- 제품은 가중치를 묶거나 자동으로 받지 않는다. 운영자가 파일을 두고 SHA-256을 맞춘다. 게시자가 SHA-256을 준 파일은 없다. RF-DETR만 MD5를 코드에 넣었다.
- `rfdetr[plus]`를 설치하지 않는다. PML 1.0 모델이 따라온다.
- D-FINE과 RT-DETRv2의 `*_obj365`, `*_obj2coco`, `*_objects365*` 파일은 학술 전용 계보다. 비교 실험에도 COCO 파일만 쓴다.
- RF-DETR 공식 COCO 가중치의 클래스 슬롯은 희소 COCO id다. 마지막 슬롯을 배경으로 두면 클래스 90이 배경이 된다. 미세조정 체크포인트는 보통 마지막 슬롯이 배경이다. ONNX 문서가 이 차이를 경고한다.
- `num_classes == 3`이면 로짓 폭과 상자 폭이 모두 4다. 출력은 이름이 아니라 순서로 고르면 바뀐다.
- D-FINE 게시 내보내기 스크립트는 추적 입력을 배치 32로 고정한다. 그 그래프는 배치 1 추론에서 상자 오차가 수백 픽셀까지 났다. 배치 1로 다시 내보내면 같은 입력에서 0.007픽셀 이하다.
- RT-DETRv2 설정은 `PResNet.pretrained: True`라 내보내기 중 ImageNet 백본을 받는다. 체크포인트만 쓸 때는 이 값을 끈다.
- 세 가족 모두 변형 주의(deformable attention)를 `GridSample`로 내보낸다. RT-DETRv2의 `discrete_sampling`(`*_dsp`)만 `index_select`로 바꿔 CPU에서 `GridSample`을 피한다. 이번 CPU 측정에서 그 차이가 지연의 전부는 아니었다.

## 2. 가중치, 입력 크기, 게시 정확도

지연의 하드웨어는 게시자 표 그대로다. 이 기기로 재현하지 않았다.

### RF-DETR

백본은 DINOv2 ViT다. 검출 Nano·Small·Medium의 패치 크기는 16, 분할은 12다. `ModelConfig.freeze_encoder`(기본 False)가 백본 인코더의 `requires_grad`를 끈다. `TrainConfig.lr_encoder`(기본 1.5e-4)와 `lr_vit_layer_decay`(기본 0.8)로 백본 학습률을 낮춘다. "고정 후 일부 해제"라는 이름의 단계는 없다. 어댑터가 두 단계로 나눈다.

ONNX는 opset 17, 동적 배치는 선택이다. 입력 이름은 `input`, 출력 이름은 `dets`(정규화 cxcywh)와 `labels`(로짓)다. 입력은 ImageNet 평균·표준편차로 정규화한다.

| 파일 | URL | MD5 | 학습 데이터 | 입력 | 게시 정확도 | 게시 지연 |
|---|---|---|---|---|---|---|
| rf-detr-nano | https://repo.roboflow.com/rfdetr/nano_coco/checkpoint_best_regular.pth | `fb6504cce7fbdc783f7a46991f07639f` | COCO 검출 | 384 | AP50 67.6, AP 48.4. RF100-VL AP50 85.0, AP 57.7 | 2.3 ms, NVIDIA T4, TensorRT FP16, 배치 1 |
| rf-detr-small | https://repo.roboflow.com/rfdetr/small_coco/checkpoint_best_regular.pth | `fb37061c1af7bace359c91b723a8d5c1` | COCO 검출 | 512 | AP50 72.1, AP 53.0. RF100-VL AP50 86.7, AP 60.2 | 3.5 ms, 같은 T4 |
| rf-detr-medium | https://repo.roboflow.com/rfdetr/medium_coco/checkpoint_best_regular.pth | `7223f764a87b863f02eb8d52bf0ce2ee` | COCO 검출 | 576 | AP50 73.6, AP 54.7. RF100-VL AP50 87.4, AP 61.2 | 4.4 ms, 같은 T4 |
| rf-detr-seg-nano | https://repo.roboflow.com/rfdetr/rf-detr-seg-n-ft.pth | `9995497791d0ff1664a1d9ddee9cfd20` | COCO 인스턴스 분할 | 312 | 마스크 AP50 63.0, AP 40.3 | 3.4 ms, 같은 T4 |
| rf-detr-seg-small | https://repo.roboflow.com/rfdetr/rf-detr-seg-s-ft.pth | `0a2a3006381d0c42853907e700eadd08` | COCO 인스턴스 분할 | 384 | 마스크 AP50 66.2, AP 43.1 | 4.4 ms, 같은 T4 |
| rf-detr-seg-medium | https://repo.roboflow.com/rfdetr/rf-detr-seg-m-ft.pth | `a49af1562c3719227ad43d0ca53b4c7a` | COCO 인스턴스 분할 | 432 | 마스크 AP50 68.4, AP 45.3 | 5.9 ms, 같은 T4 |

`rf-detr-base-o365.pth`(`d93f4921ccbb0f0a2e4364bed290892b`)는 Objects365 계보라 제품 초기화에서 뺀다. 매개변수는 검출 Nano 30.5M, Small 32.1M, Medium 33.7M, 분할 Nano 33.6M이다. 정확도와 지연은 README 표이며, COCO 수치는 게시자가 pycocotools와 val2017 5,000장으로 다시 잰 값이라고 적는다.

설치 발자국(`pip install rfdetr`, Python 3.10 이상): `torch`·`torchvision` BSD-3-Clause, `supervision` MIT, `pydantic` MIT, `numpy` BSD, `pillow`. ONNX 추가는 `onnx` Apache-2.0, `onnxruntime` MIT. 학습 추가는 `peft`·`pytorch_lightning` Apache-2.0. `rfdetr[plus]`는 넣지 않는다.

### D-FINE

백본은 ImageNet 사전학습 HGNetv2다. 고정 백본 플래그는 없다. COCO 설정의 AdamW가 `^(?=.*backbone)(?!.*norm|bn).*$` 그룹에 더 낮은 학습률을 준다. 그 값을 0으로 두면 고정이다. 입력 크기는 설정으로 바꾼다. README의 320 예시가 데이터 로더 `Resize`와 `eval_spatial_size`를 함께 바꾸라고 적는다.

ONNX 스크립트 `tools/deployment/export_onnx.py`는 opset 16, 동적 배치, 입력 `images`와 `orig_target_sizes`, 출력 `labels`·`boxes`·`scores`다. 게시 스크립트는 추적 배치를 32로 하드코딩한다.

| 파일 | URL | 게시 해시 | 학습 데이터 | 입력 | 게시 AP | 게시 지연 |
|---|---|---|---|---|---|---|
| dfine_n_coco | https://github.com/Peterande/storage/releases/download/dfinev1.0/dfine_n_coco.pth | 없음 | COCO | 640 | 42.8 | 2.12 ms, T4 한 장, TensorRT 10.4.0, FP16, 배치 1 |
| dfine_s_coco | https://github.com/Peterande/storage/releases/download/dfinev1.0/dfine_s_coco.pth | 없음. 이 조사가 받은 파일의 SHA-256은 `48a6c8cc43eb57186843f752e2e8461ddd3326e0d3c575e71e6e960844683e89`이며 Hugging Face 업로드 포인터와 같다. | COCO | 640 | 48.5 | 3.49 ms, 같은 프로토콜 |
| dfine_m_coco | https://github.com/Peterande/storage/releases/download/dfinev1.0/dfine_m_coco.pth | 없음 | COCO | 640 | 52.3 | 5.62 ms, 같은 프로토콜 |

`dfine_s_obj2coco`(COCO AP 50.7)와 `dfine_m_obj2coco`(55.1)는 Objects365 사전학습 뒤 COCO 미세조정이다. 게시자는 미세조정에 권하면서, 단순한 범주에서는 과적합할 수 있다고 적는다. 학술 전용 계보이므로 제품 파일로 쓰지 않는다. 매개변수는 N 4M, S 10M, M 19M이다.

설치는 pip 패키지가 없다. 저장소를 클론한다. `torch`·`torchvision` BSD-3-Clause, `faster-coco-eval` Apache-2.0, PyYAML MIT, tensorboard Apache-2.0, scipy BSD, `transformers` Apache-2.0, `loguru` MIT, `calflops` MIT. 내보내기는 `onnx`와 `onnxscript`가 필요하다.

논문(arXiv:2410.13842)은 D-FINE-L 기준 에포크당 29분, 메모리 8,552 MB를 RTX 4090 네 장에서 적는다. A100이나 24 GB 한 장의 미세조정 시간은 논문에 없다.

### RT-DETRv2

원 저장소 `rtdetrv2_pytorch`만 쓴다. 백본은 ResNet-vd다. 고정 플래그는 없고, 미세조정은 `tools/train.py -t 체크포인트`다. 포함 YAML의 `freeze_at`은 -1(끄기)이다. 백본 학습률 0이 고정에 해당한다.

`tools/export_onnx.py`는 opset 16, 동적 배치, 입력 `images`·`orig_target_sizes`, 출력 `labels`·`boxes`·`scores`다. 모델 동물 `grid_sampling`과 `discrete_sampling`을 구분한다. 이산 샘플링은 `index_select`라 TensorRT 8.4 이하와 CPU ONNX Runtime에서 `GridSample`을 피한다.

| 파일 | URL | 게시 해시 | 학습 데이터 | 입력 | 게시 정확도 | 게시 속도 |
|---|---|---|---|---|---|---|
| rtdetrv2_r18vd_120e_coco_rerun_48.1 (S) | https://github.com/lyuwenyu/storage/releases/download/v0.2/rtdetrv2_r18vd_120e_coco_rerun_48.1.pth | 없음 | COCO | 640 | AP 48.1, AP50 65.1 | 217 FPS, T4 한 장, TensorRT 8.5.1 이상, FP16, 배치 1 |
| rtdetrv2_r18vd_dsp_3x_coco (S, 이산) | https://github.com/lyuwenyu/storage/releases/download/v0.1/rtdetrv2_r18vd_dsp_3x_coco.pth | 없음 | COCO | 640 | AP 47.4, AP50 64.8 | 장치 의존. `GridSample` 없음 |
| rtdetrv2_r34vd_120e_coco_ema (M*) | https://github.com/lyuwenyu/storage/releases/download/v0.1/rtdetrv2_r34vd_120e_coco_ema.pth | 없음 | COCO | 640 | AP 49.9, AP50 67.5 | 161 FPS, 같은 T4 |
| rtdetrv2_r50vd_m_7x_coco_ema (M) | https://github.com/lyuwenyu/storage/releases/download/v0.1/rtdetrv2_r50vd_m_7x_coco_ema.pth | 없음 | COCO | 640 | AP 51.9, AP50 69.9 | 145 FPS, 같은 T4 |

주석 처리된 `*_objects365*` URL은 README에 있으나 학술 전용 계보이므로 쓰지 않는다. 매개변수는 S 20M, M* 31M, M 36M이다.

설치는 `rtdetrv2_pytorch/requirements.txt`다. `torch`·`torchvision`, `faster-coco-eval`, PyYAML, tensorboard, scipy, `pycocotools` BSD-2-Clause, `onnx`. 그 파일은 `onnxruntime-gpu`를 적는다. CPU 측정은 MIT인 `onnxruntime`을 설치했다.

## 3. CPU에서 실행한 것

기기: Apple M3 Pro, 11코어, 18 GB, macOS. 격리 가상환경 `/tmp`의 Python 3.13. `torch` 2.15.0 CPU, `torchvision` 0.29.2, `rfdetr` 1.13.0, `onnx` 1.23.2, `onnxruntime` 1.32.0, `onnxscript` 0.7.2. CUDA는 없다. D-FINE `956d170`, RT-DETR `0e359ab`를 클론했다. 이미지는 공개 샘플 세 장(800×600, 960×640, 1024×768)이다. 가중치는 운영자 캐시와 같은 역할의 임시 디렉터리에 받았고 저장소에 넣지 않았다.

받은 파일의 SHA-256과, 게시 해시가 있을 때의 대조:

| 파일 | 바이트 | SHA-256 | 게시 해시 대조 |
|---|---:|---|---|
| rf-detr-nano.pth | 366,287,238 | `d8d6b9ee57d4d0ed2b1f305163624712a0532cb7bce0c747317984fc5457440d` | MD5 `fb6504cce7fbdc783f7a46991f07639f` 일치. 로더도 일치 로그를 남겼다. |
| rf-detr-small.pth | 386,045,550 | `d81979a9213a2109345158ce9232668df4c1ae52e9b8db3f2ec0a8cbad959b33` | MD5 `fb37061c1af7bace359c91b723a8d5c1` 일치. |
| dfine_n_coco.pth | 15,489,558 | `41973938d2784d38a9836990d805b8392855ebf611aba55f0f7add90e110744c` | 게시 해시 없음. |
| dfine_s_coco.pth | 41,841,422 | `48a6c8cc43eb57186843f752e2e8461ddd3326e0d3c575e71e6e960844683e89` | 게시 SHA-256 없음. Hugging Face 포인터와 같다. |
| rtdetrv2_r18vd_dsp_3x_coco.pth | 322,955,487 | `d0277cb38d464af55849b9d08c84754bf79f4775b5d53b77372461f5ad072970` | 게시 해시 없음. |
| rtdetrv2_r34vd_120e_coco_ema.pth | 126,311,046 | `ff617569a0b78adb857b3e7aefe10186e4222cdbf9661135ee0eb864c3fdb03e` | 게시 해시 없음. |

Medium과 R50은 받지 않았다. 두 작은 크기만 내보내도록 과제가 한정한다.

### 내보내기

| 후보 | 결과 |
|---|---|
| RF-DETR Nano, 384와 1024 | 성공. opset 17. 그래프에 `GridSample`이 있다. 입력은 고정 크기다. 384 그래프에 1024를 넣으면 ONNX Runtime이 `INVALID_ARGUMENT`로 거부한다. 1024는 별도 내보내기다. |
| RF-DETR Small, 512와 1024 | 성공. 같은 방식. |
| D-FINE-N, 게시 스크립트 | 파일은 쓰였고 `onnx.checker`는 통과했다. 추적 배치가 32로 고정돼 배치 1 상자 오차가 최대 325픽셀이었다. 점수 차이는 1e-6이다. 이 그래프는 쓰지 않는다. |
| D-FINE-N·S, 배치 1로 다시 내보냄 | 성공. opset 16, 입력 640 고정. 같은 텐서에서 원 모델과 로짓 차 0.0003, 상자 차 0.00002(후처리 전). 후처리 포함 그래프는 입력에 따라 상자 차가 0.002에서 495픽셀까지 벌어진다. 세 시드 중 하나는 0.005픽셀, 둘은 수백 픽셀이다. 원인 후보는 후처리의 상위 300개 선택이 추적 중 상수로 굳는 것이다. GPU 비교 전에 후처리 없는 그래프에 제품 디코더를 붙이는 쪽을 권한다. |
| D-FINE 1024 | 실패. `hybrid_encoder.py`의 위치 임베딩이 640 학습 크기(길이 400)에 고정돼 `tensor a (1024) must match tensor b (400)`로 죽는다. 타일 추론은 640 그래프를 겹친 창에 반복한다. |
| RT-DETRv2-S 이산, R34 | 성공. opset 16, 동적 배치, `Resize`만 있고 `GridSample`은 없다. 설정 기본값이 ImageNet 백본을 받으려 해 인증서 오류로 한 번 실패했고, `pretrained: False`로 체크포인트만 로드해 성공했다. 후처리 포함 상자 오차는 D-FINE과 같은 패턴이다(시드에 따라 0.002 또는 479·549픽셀). |

### 지연과 메모리

세 장의 평균, 워밍업 1회 뒤 2회(1024는 1회). ONNX Runtime CPU, 배치 1. 시간은 전처리·후처리를 뺀 세션 실행이다. RSS는 세션을 만들고 한 장 실행한 프로세스의 최대 상주 메모리다.

| 그래프 | 입력 | 장당 | 최대 RSS |
|---|---:|---:|---:|
| RF-DETR Nano | 384 | 0.086초 | 218 MB |
| RF-DETR Nano | 1024 | 1.34초 | 875 MB |
| RF-DETR Small | 512 | 0.148초 | 264 MB |
| RF-DETR Small | 1024 | 0.98초 | 879 MB |
| D-FINE-N | 640 | 0.031초 | 133 MB |
| D-FINE-S | 640 | 0.081초 | 204 MB |
| RT-DETRv2-S 이산 | 640 | 0.169초 | 236 MB |
| RT-DETRv2-M* (R34) | 640 | 0.256초 | 275 MB |

D-FINE-N으로 1400×1000 사진을 640 창 네 장(겹침 있음)에 넣으면 0.116초였다. 1024 정사각 한 장에 겹침 25%(256픽셀)를 주면 창은 네 개다. Nano를 1024로 직접 내보내면 1.34초, 384 창을 타일로 돌리면 창 수만큼 0.086초가 더해진다. 이 기기에서 384 타일이 1024 한 장보다 빠르다. 1024 그래프는 위치 임베딩을 그 크기로 다시 추적한 것이라 640 학습 가중치의 정확도를 유지한다고 말하지 않는다.

프레임워크와 내보내기 그래프의 원 출력:

- RF-DETR Nano, 세 장, 384: 상자 최대 절대차 0.00028, 로짓 최대 절대차 0.00056.
- D-FINE-N, 후처리 전: 로짓 0.00029, 상자 0.000021.
- D-FINE-N과 RT-DETRv2, 후처리 포함: 위 표의 실패 패턴. 같다는 판정을 내리지 않는다.

RF-DETR `predict()`는 같은 Nano에서 장당 0.33초였다. 패키지가 추론 최적화가 아니라고 경고했다. 비교는 ONNX 세션으로 한다.

## 4. GPU 비교가 쓸 어댑터

`spikes/detector_candidates/`는 제품 학습 옵션의 일부만 받는다.

- 라벨 저장소 `annotations_{train,val,test}.json`과 `images/<split>/`를 읽는다. 상자는 COCO `[x, y, w, h]`, 클래스 id는 1부터다. RF-DETR은 COCO JSON(`train/valid/test`), D-FINE와 RT-DETRv2는 YOLO txt로 쓴다.
- 옵션: 사진 예산, 에포크 또는 스텝 예산, 입력 크기, 타일 켜기·크기·겹침, 고정 백본 워밍업 에포크, 해제 범위(`head`·`last_stage`·`all`), 복사-붙여넣기. 모자이크는 기본 꺼짐이며 True면 거부한다.
- 타일 학습: 결함이 25% 이상 남은 창을 모두 두고, 결함이 없는 창은 기울기 에너지가 큰 순으로 결함 창의 3분의 1까지 둔다.
- 타일 추론: 창 상자를 사진 좌표로 옮긴 뒤 클래스별 NMS로 합친다.
- 복사-붙여넣기: 결함 크롭을 양품 사진에 붙인다. 부품 마스크가 있으면 마스크 안만 허용한다.
- 일정: 워밍업 동안 백본 학습률 0, 이후 해제 범위에 따라 0·1e-5·1e-4. RF-DETR은 `freeze_encoder`와 `lr_encoder`로, 나머지 둘은 YAML 백본 그룹 학습률로 적는다.
- 결과 계약: 사진 적중(불량 사진 중 같은 클래스 IoU 0.5 이상이 하나 이상), 객체 재현율(일대일), 오검 상자 수.
- `train.smoke`는 넘파이 선형 머리로 두 이터레이션만 돈다. GPU 트레이너를 호출하지 않는다. `train.gpu_command`가 GPU 작업자가 실행할 명령을 만든다.

CPU 시험 `spikes/detector_candidates/tests/test_adapter.py`는 가중치와 네트워크 없이 9건 통과했다. 저장소 변환, 타일, 병합, 복사-붙여넣기의 마스크 제한, 결과 계약, 모자이크 거부, 스모크 이터레이션을 본다.

## 5. GPU 작업자를 위한 비교 계획

먼저 돌릴 둘은 **RF-DETR Nano**와 **D-FINE-N의 COCO 가중치**다.

RF-DETR Nano는 DINOv2 백본과 RF100-VL 소량 도메인 수치(AP50 85.0)가 있고, 고정 인코더가 코드로 지원되며, 이번 CPU 내보내기에서 원 출력 차가 0.0006 이하였다. D-FINE-N은 4M으로 가장 작고 COCO AP 42.8이며, ImageNet 백본이라 DINOv2와 다른 가설을 검사한다. Objects365 파일은 넣지 않는다. RT-DETRv2-S 이산는 세 번째로 둔다. COCO AP는 48.1 대 47.4로 0.7 낮지만 CPU에서 `GridSample`이 없다. 첫 두 칸이 모두 기준 YOLOX-Tiny(검증 불량 59장 중 22장)를 넘지 못하면 세 번째를 연다.

각 칸은 시드 41·42·43, 사진 50·100, 타일 끔·켬이다. 타일은 1024, 겹침 256. 입력은 RF-DETR 384, D-FINE 640을 유지한다. D-FINE를 1024로 바꾸지 않는다. 이번 내보내기가 위치 임베딩에서 실패했다. 에포크는 20, 고정 워밍업 2, 해제는 `last_stage`. 모자이크는 끈다. 복사-붙여넣기는 켠다. 배치 4. 가중치는 운영자가 둔 파일만 쓰고, 위 SHA-256과 RF-DETR MD5를 맞춘다.

게시 수치로 추정한 24 GB 한 장 시간. 재지 않았다.

- RF-DETR Nano: 게시 학습 문서가 COCO128(128장)을 L4에서 에포크당 약 3초로 적는다. 50장·20에포크는 그 비율로 1분 안쪽, 100장도 수 분이다. 타일은 창 수만큼 늘린다. 결함 창과 하드 네거티브를 사진당 4개로 보면 4배, 10분 안쪽이다.
- D-FINE-N: 논문의 L 모델이 4090 네 장에서 COCO(118k장) 에포크당 29분이다. N은 4M 대 L 31M이고 50장은 118k의 0.04%다. 한 장에서 칸당 수 분으로 보는 것이 맞다. 이 추정은 자리수 확인용이며 합격 기준이 아니다.

GPU 작업자 명령의 형태:

```sh
export DETECTOR_WEIGHTS_DIR=/path/to/operator/cache
python -m spikes.detector_candidates.train \
  --family rf-detr --size nano \
  --store /path/to/label-store --work /path/to/cell \
  --epochs 20 --photo-budget 50 --input-size 384 \
  --tile-size 1024 --tile-overlap 256 \
  --frozen-warmup 2 --unfreeze last_stage --seed 41
```

이 모듈의 `gpu_command`가 가족별 실제 인자를 만든다. RF-DETR은 `RFDETRNano(freeze_encoder=...)` 후 `train(dataset_dir, epochs, lr_encoder)`. D-FINE는 클론한 저장소에서 `torchrun --nproc_per_node=1 train.py -c configs/dfine/dfine_hgnetv2_n_coco.yml -t $DETECTOR_WEIGHTS_DIR/dfine_n_coco.pth --use-amp --seed 41`이고, 데이터 경로와 백본 학습률은 어댑터가 쓴 YAML을 가리킨다.

위험:

- D-FINE·RT-DETRv2의 게시 후처리 ONNX는 입력에 따라 상자가 어긋난다. 비교 평가는 프레임워크 출력이 아니라, 후처리 전 그래프에 이 모듈의 디코더를 붙인 결과로 한다.
- RF-DETR 1024 그래프는 내보내기만 확인했다. 640·384로 학습한 가중치의 정확도가 그 크기에서 유지되는지는 측정하지 않았다. 학습 입력과 추론 입력을 같게 둔다.
- RF100-VL 수치는 제조 50장 조건이 아니다. 기존 YOLOX-Tiny의 22/59를 넘는다는 보장이 없다.
- 복사-붙여넣기는 부품 마스크가 없으면 사진 전체에 붙는다. 마스크가 없는 자료는 그 사실을 칸 기록에 남긴다.
- 한 칸이 30분을 넘기면 에포크를 늘린 효과가 아니라 설정 오류로 보고 멈춘다. 논문·문서의 소량 학습 시간과 자리가 다르다.

## 6. 실행과 읽기의 경계

실행했다: 세 `LICENSE`와 README, RF-DETR `model_weights.py`·`config.py`·ONNX 문서, D-FINE·RT-DETRv2 내보내기 스크립트와 설정, COCO·Objects365 조건 페이지, DINOv2 README, PaddleDetection 라이선스 API. 격리 환경 설치, 위 여섯 가중치의 다운로드와 해시, 여덟 그래프 내보내기, 세 장 CPU 추론, 어댑터 시험 9건, 넘파이 스모크 2이터레이션.

읽기만 했다: COCO·RF100-VL 정확도, T4 지연, RF-DETR CPU 쿡북의 335.9 ms(EPYC, ONNX Runtime 1.22.1, Small), D-FINE 논문의 4090 네 장 29분, RF-DETR 문서의 COCO128 에포크당 약 3초. 24 GB 한 장의 미세조정 시간은 이 자리수 추정 외에 측정하지 않았다.
