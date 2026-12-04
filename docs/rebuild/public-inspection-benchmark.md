# 공개 산업 검사 사진 평가

## 평가 자료

Amazon이 공개한 Visual Anomaly(VisA)를 2026년 12월 2일 개발 서버에 받았다. 저자는 Yang Zou, Jongheon Jeong, Latha Pemula, Dongqing Zhang, Onkar Dabeer이며, 원 논문은 *SPot-the-Difference Self-Supervised Pre-training for Anomaly Detection and Segmentation* (ECCV 2022)이다. 저자의 데이터 라이선스는 CC BY 4.0으로 상업적 목적의 복제와 변경을 허용한다. 사진이나 변경본을 공유할 때 저자, 출처, 라이선스 링크와 변경 내용을 함께 표시해야 한다. [배포처](https://registry.opendata.aws/visa/) · [데이터 원문 라이선스](https://github.com/amazon-science/spot-diff/blob/2a692ab575001cbde74d402d897a7286086c6199/LICENSE-DATASET) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

MVTec AD와 LOCO AD는 배포자가 명시한 CC BY-NC-SA 4.0의 비상업 조건 때문에 평가에서 제외했다. [MVTec AD 이용 조건](https://www.mvtec.com/research-teaching/datasets/mvtec-ad) · [LOCO AD 이용 조건](https://www.mvtec.com/research-teaching/datasets/mvtec-loco-ad)

서버의 `$MV_DATA/datasets/public/visa`에 원본 아카이브와 추출본, 데이터 라이선스, 공식 분할표 두 개를 보관했다. PCB 4종, 한 사진에 여러 부품이 나오는 품목 4종, 단일 부품 품목 4종으로 총 12종이다. 양품 9,621장과 불량 1,200장이며 불량 마스크 경로를 모두 확인했다. 두 분할표를 각각 읽어 원본 파일의 SHA-256을 계산한 결과 각 표에 고유 사진 10,821장이 있었고 학습·시험 간 바이트 중복은 0장이었다. 같은 부품의 다른 촬영본인지는 이 검사로 알 수 없다.

| 파일 | 확인한 SHA-256 |
|---|---|
| VisA_20220922.tar | 2eb8690c803ab37de0324772964100169ec8ba1fa3f7e94291c9ca673f40f362 |
| split_csv/1cls.csv | a48557e6033318cb90556f706196bc9d247a776a23ea51aecee5a80dd0332995 |
| split_csv/2cls_highshot.csv | c3331eede15f2da8a75b380d4fbfb24f75ee036ec9a25147eca898da6e972f09 |

품목별 원본 수와 중복 검사는 개발 서버에서 재현할 수 있다.

```sh
d="$MV_DATA/datasets/public/visa"
for split in 1cls 2cls_highshot; do
    "$VISION_AI_PYTHON" scripts/rebuild/audit_visa.py "$d" "$d/split_csv/$split.csv"
done
```

## 분류 기본 설정의 독립 시험

공식 2cls_highshot의 각 품목에서 학습 분할의 각 클래스 20%를 시드 42로 검증용으로 떼었다. 시험 사진은 모델 학습과 판정 기준 선택에서 제외했다. 서버의 분류 기본 설정은 사전학습 꺼짐이었고, GetiTune EfficientNet-B0을 GPU에서 5회차, 배치 16으로 학습했다. 내보낸 ONNX를 제품 Classifier로 실행하고 검증에서 정한 양품·불량 기준을 고정했다. F1-max는 사후 비교용으로 시험 점수에서 계산했다.

| 품목 | 시험 양품 / 불량 | 자동 합격한 불량 | 자동 불합격한 양품 | 재검 양품 / 불량 | 이미지 AUROC | 이미지 F1-max |
|---|---:|---:|---:|---:|---:|---:|
| candle | 400 / 40 | 0 | 0 | 253 / 40 | 0.8059 | 0.3721 |
| capsules | 241 / 40 | 0 | 0 | 241 / 40 | 0.6152 | 0.3140 |
| cashew | 200 / 40 | 2 | 0 | 197 / 38 | 0.2383 | 0.2878 |
| chewinggum | 201 / 40 | 0 | 0 | 201 / 40 | 0.4507 | 0.2857 |
| fryum | 200 / 40 | 0 | 0 | 200 / 40 | 0.8709 | 0.5950 |
| macaroni1 | 400 / 40 | 0 | 0 | 400 / 40 | 0.1831 | 0.1667 |
| macaroni2 | 400 / 40 | 0 | 0 | 400 / 40 | 0.6972 | 0.2889 |
| pcb1 | 402 / 40 | 1 | 76 | 7 / 5 | 0.8916 | 0.4815 |
| pcb2 | 400 / 40 | 0 | 0 | 400 / 40 | 0.7559 | 0.6875 |
| pcb3 | 402 / 40 | 0 | 0 | 402 / 40 | 0.5543 | 0.2000 |
| pcb4 | 402 / 40 | 0 | 365 | 37 / 0 | 0.9228 | 0.5714 |
| pipe_fryum | 200 / 40 | 0 | 0 | 200 / 40 | 0.4074 | 0.2857 |

candle의 자동 합격은 양품 147장이었다. 자동 불합격은 0장이었고 불량 40장 전부가 재검으로 갔다. 운영자가 볼 사진은 총 293장(66.6%)이다. 8개 품목에서는 전량 재검이었다. pcb4는 AUROC가 0.9228이었지만 고정 기준에서는 양품 402장 중 365장을 불합격 처리했다.

```sh
taskset -c 12,13 "$VISION_AI_PYTHON" -m scripts.rebuild.visa_classification \
    "$MV_DATA/datasets/public/visa" "$TMPDIR/visa-cls" candle fast \
    --engine "$MV_DATA/envs/engine-cuda/bin/python"
```

실행 전 GPU 사용량을 확인해 빈 장치 한 개만 CUDA_VISIBLE_DEVICES로 지정한다.

## 설정을 고르는 기준

양품 불합격과 재검을 각각 한 번의 사람 개입으로 센다. 검증 사진에서 자동 합격한 불량이 가장 적은 설정을 먼저 고르고, 동률이면 양품 불합격 수와 전체 재검 수의 합이 가장 작은 설정을 고른다. 기존 제품 검색의 우선순위는 미검, 재검, 양품 과검 순이다. 각 후보의 기준과 선택은 검증 자료에서 확정하고 공식 시험은 마지막 비교에 쓴다.

## 이상 탐지 코드와 가중치

Anomalib 2.2.0의 구현은 Apache-2.0이며 기존 Linux 격리 환경을 사용했다. FastFlow의 FrEIA는 MIT이다. PaDiM, FastFlow, Reverse Distillation, STFPM은 동일한 timm ResNet-18을 사용한다. 학습 도중 외부 가중치를 요청하지 않도록 로컬 파일의 SHA-256을 검사한다. [Anomalib 라이선스](https://github.com/open-edge-platform/anomalib/blob/v2.2.0/LICENSE) · [FrEIA 라이선스](https://github.com/vislearn/FrEIA/blob/master/LICENSE)

| 적용 대상 | 가중치 파일 | SHA-256 | 배포자가 명시한 라이선스 |
|---|---|---|---|
| PatchCore 기본 및 ResNet-18 계열 | resnet18.a1.safetensors | 80c49dee3da4822c009c5a7fe591e9223c5a2cfcf95a4067ca4dfb5a7b89c612 | [timm Apache-2.0](https://huggingface.co/timm/resnet18.a1_in1k) |
| PatchCore 및 패치 ResNet-34 | resnet34.a1.safetensors | 829a220f9529d2b1ffdc8719d3273463001e0daf411eaf1916865d9db62c0ed2 | [timm Apache-2.0](https://huggingface.co/timm/resnet34.a1_in1k) |
| Dinomaly | dinov2_vits14_reg4_pretrain.pth | f433177089a681826f849f194ece3bb48f4d63fb38d32fc837e3dc7a4e5641fb | [Meta의 DINOv2 가중치 Apache-2.0](https://github.com/facebookresearch/dinov2#license) |

EfficientAD는 제외했다. Anomalib이 배포하는 small·medium 교사 가중치의 릴리스에서 별도의 가중치 이용 허가를 확인할 수 없었다. 기본 학습기는 추가로 Imagenette 원본 사진을 읽는다. 배포자가 이를 ImageNet의 10개 클래스 부분집합으로 설명하며 사진의 상업적 이용 권한도 확인하지 못했다. 이 두 자료를 내려받거나 학습에 사용하지 않았다. [교사 가중치 릴리스](https://github.com/open-edge-platform/anomalib/releases/tag/efficientad_pretrained_weights) · [Anomalib 학습기](https://github.com/open-edge-platform/anomalib/blob/v2.2.0/src/anomalib/models/image/efficient_ad/lightning_model.py) · [Imagenette 배포처](https://github.com/fastai/imagenette)

별도 생성 사진 8장으로 학습한 뒤 CPU ONNX 출력을 PyTorch와 대조하고, 학습에 쓰지 않은 두 사진의 원좌표 점수 지도가 유한하고 서로 다른지 확인했다. PaDiM, FastFlow, Reverse Distillation, STFPM, Dinomaly 5종이 통과했다. Reverse Distillation은 처음에 손실 함수가 비연속 텐서를 평탄화하는 단계에서 실패했다. 입력 배치를 연속 메모리로 바꾼 뒤 같은 검사를 통과했다. FastFlow는 원래 음수로 표현하는 정상 확률에 1을 더한 후 제품의 타일 최댓값 병합을 적용한다. 이 변환이 없으면 0으로 초기화한 타일 지도에 음수 점수가 반영되지 않는다.

### 기존 탐색과 선택이 달라지는 사례

pcb4 분류 검증 사진 133장에서 두 설정 모두 미검 0장이었다. fast는 재검 11장과 양품 불합격 110장으로 개입이 121번이었다. precise는 재검 12장과 양품 불합격 7장으로 개입이 19번이었다. 기존 탐색은 재검이 한 장 적은 fast를, 개입 합계 기준은 precise를 선택한다. 시험에서도 미검은 모두 0장이었고, 개입은 fast 402번(365+37), precise 92번(37+55)이었다.

[탐색 순위 변경 제안 패치](proposed-search-workload-ranking.patch)는 검사 후보를 검증 미검과 개입 합계 순으로 정렬하고, 두 값이 같으면 후보 순서를 유지한다. 일반 다중 클래스 분류는 기존 오분류 기준을 유지한다. 제안 파일에는 두 경우의 회귀 시험이 들어 있다. 이번 측정에서 실제 제품의 탐색 순위는 그대로 사용했다.

## 공개 PatchCore 결과와 차이를 조사한 방법

IM-IAD 저자의 VisA 표에서 PatchCore의 candle 이미지 AUROC는 0.986, 픽셀 AUROC는 0.995다. 제품 기본 설정은 공식 1cls 시험에서 각각 0.8062와 0.9364였다. 저자들의 표에는 운영 재검 정책이 없다. AUROC에는 제품의 합격 기준이나 재검 보류 규칙이 개입하지 않으므로 이 순위 성능 차이는 기준값만 조정해서 해소할 수 없다. [IM-IAD 저자 결과표](https://github.com/M-3LAB/IM-IAD/tree/be00a93222ca8975bb3ed2e545b3569fded99dae#the-results-of-vanilla-setting-on-visa)

원인을 분리하기 위해 2cls_highshot의 학습 자료에서만 품목별 양품 96장으로 학습하고 다른 양품 48장과 불량 48장의 순위를 비교했다. 통제 실험에서 타일당 후보 특징 수는 원본 특징을 뽑는 횟수다. 제품은 타일마다 2개를 추출하고 최대 8,192개 후보에서 대표 특징을 512개까지 남긴다.

| 입력 / 타일당 특징 수 | candle 히트맵 최고점 / Anomalib 원점수 AUROC | pcb1 히트맵 최고점 / Anomalib 원점수 AUROC |
|---|---:|---:|
| 원본 타일 / 2 | 0.835 / 0.796 | 0.832 / 0.759 |
| 사진 전체를 256×256으로 축소 / 2 | 0.758 / 0.692 | 0.887 / 0.866 |
| 같은 축소 / 32 | 0.868 / 0.862 | 0.835 / 0.822 |

candle에서는 축소 사진의 참조 특징을 더 많이 남기자 AUROC가 0.110 높아졌다. pcb1에서는 타일당 2개를 유지하고 전체 기판을 한 입력에 담았을 때 0.055 높아졌다. 촬영 구도와 참조 특징 밀도가 서로 다른 영향을 준다. 이 두 품목에서는 평활화하기 전 Anomalib 원점수로 바꿔도 개선되지 않았다. 작은 통제 실험의 차이는 전체 공식 시험에서의 개선량으로 해석할 수 없다.

같은 256×256 전체 사진에서 타일당 32개·대표 특징 512개를 유지하고 ResNet-18을 Wide-ResNet-50-2로 교체하자 candle은 0.8681에서 0.9019로, pcb1은 0.8351에서 0.9206으로 높아졌다. 이어 특징 추출을 256개, 대표 특징을 2,048개로 늘렸을 때 각각 0.9271과 0.9401이었다. 두 표본에서 백본과 참조 특징 예산이 성능 차이의 일부를 설명한다. 이 조합은 원인 확인용으로만 실행했다. 사용한 timm 가중치의 SHA-256은 `03b71d65fb2c73bb0de079a1781009f27a782ec481d2f64ab3bde9b1cdec3000`이다. [Wide-ResNet-50-2 모델 카드와 Apache-2.0 라이선스](https://huggingface.co/timm/wide_resnet50_2.racm_in1k/blob/30f73aceaaa1911830a9795b83ab1908dba18719/README.md)

## 판정과 순위 지표 읽기

분류의 고급 후보는 같은 EfficientNet-B0에서 학습 상한을 25회차로 두고, 학습 양품 수를 학습 불량 수로 나눈 값만큼 불량 손실에 가중치를 주었다. 시험 자료로 가중치를 조정하지 않았다. 12개 품목 중 pcb4 한 곳에서 두 탐색 순위의 선택이 달랐다. 고급 후보가 chewinggum, macaroni1, macaroni2, pcb2, pcb3, pipe_fryum에서는 양품과 불량을 전부 불합격으로 보냈다. 재검이 0이어도 양품 과검이 100%이면 자동 검사에 적합하지 않다.

영역 분할은 학습 마스크를 보고 제품이 고른 256 또는 512 입력과 타일 유무를 적용한다. 정상 픽셀은 0, 결함 종류 전체는 1로 합쳤다. 패치는 같은 이진 마스크로 위치를 학습하고, 제품이 내보내는 셀 점수 지도를 원사진 픽셀에 대응시킨다. 영역 분할과 패치의 통계는 2cls_highshot 공식 시험 사진을 모두 포함한다. 분할의 자동 합격 보류에는 학습 자료에서 따로 떼어 둔 확인 사진을 사용한다. 공식 시험의 정답으로 합격 보류를 켜거나 해제하지 않는다.

양품 학습은 공식 1cls 학습 양품의 10%를 양품 점수 보정에 남겼다. 공식 1cls 시험의 모든 양품·불량으로 이미지 AUROC, 이미지 F1-max, 픽셀 AUROC를 계산한다. 제품 운영 판정은 두 조건으로 측정한다.

- **양품만 등록한 상태**에서는 학습에서 뺀 양품으로 90백분위 기준을 정한다. 검증된 불량 사진이 없으므로 기준 미달 사진은 재검이다. 이때 미검 0은 불량을 전부 검출했다는 뜻으로 사용할 수 없다.
- **불량 확인 자료가 있는 상태**에서는 공식 2cls_highshot 학습 명단의 불량을 둘로 나눈다. 절반의 최저 점수로 기준을 정하고 나머지 절반으로 자동 합격 허용 여부를 결정한다. 이 정책을 고정한 뒤 공식 1cls와 2cls_highshot 양쪽에서 시험인 사진만 판정한다. 여기서 사용한 양품 분모는 지도학습의 공식 시험 양품 수보다 작다.

픽셀 AUROC는 원본 크기에서 65,536개 점수 구간으로 누적한다. 같은 구간의 양성·음성 픽셀 쌍을 동점으로 처리하고, 동점 쌍의 비중 절반을 오차 상한으로 함께 저장한다. 패치는 제품 PNG에 기록된 8비트 셀 점수 기준이다. 분류에는 픽셀 예측값이 없다. 불량 40장 중 미검 0장일 때도 독립·동일분포를 가정한 미검률의 단측 95% 상한은 약 7.2%다.

## 같은 방법의 공개 성적

IM-IAD 연구팀의 VisA vanilla 실험은 품목별로 학습한 방법의 성적을 공개했다. 아래 평균은 연구팀이 제시한 12개 품목 이미지 AUROC의 산술평균이다. 제품의 candle에서는 다섯 방법 모두 공개 실험보다 낮았다. 차이는 미검 보류나 재검 정책을 적용하기 전의 연속 점수에서 이미 나타난다. [IM-IAD 연구팀의 품목별 수치](https://github.com/M-3LAB/IM-IAD#the-results-of-vanilla-setting-on-visa)

| 방법 | 공개 12품목 평균 | 공개 candle | 제품 candle |
|---|---:|---:|---:|
| PatchCore 기본 | 0.951 | 0.986 | 0.806 |
| PaDiM | 0.891 | 0.916 | 0.643 |
| FastFlow | 0.822 | 0.928 | 0.817 |
| Reverse Distillation | 0.960 | 0.922 | 0.714 |
| STFPM | 0.833 | 0.905 | 0.478 |

Dinomaly 원 논문의 VisA 다품목 통합 모델은 이미지 AUROC 0.987, 픽셀 AUROC 0.987이었다. 기본 ViT-Base/14를 쓰고 사진을 448로 줄여 가운데 392를 잘랐다. 전체 품목 통합 학습은 10,000 업데이트, 품목별 별도 학습은 품목당 5,000 업데이트였다. 제품은 ViT-Small/14로 품목별 native 타일을 학습하며 업데이트 수가 더 적다. 논문 수치는 단일 품목 candle의 직접 비교 기준으로 사용할 수 없다. [원 논문](https://openaccess.thecvf.com/content/CVPR2025/papers/Guo_Dinomaly_The_Less_Is_More_Philosophy_in_Multi-Class_Unsupervised_Anomaly_CVPR_2025_paper.pdf) · [학습 조건](https://openaccess.thecvf.com/content/CVPR2025/supplemental/Guo_Dinomaly_The_Less_CVPR_2025_supplemental.pdf)

추가로 384px 타일을 요청해 다섯 모델을 각각 다시 학습하고 ONNX로 내보냈다. 원본이 타일보다 작은 256×256 사진 두 장을 제품에 넣었을 때 모든 모델이 원본 크기의 유한한 점수 지도를 반환했다. 각 모델 안에서 두 사진의 결과도 서로 달랐다. Dinomaly는 타일 내부를 ViT 패치 크기 14의 배수인 252×252로 보간한다.

비공개 데이터 A (세라믹 부품) 비교의 원점수 미검과 양품 표시 수는 기존 보고서와 같은 크기의 전체 보정 집합으로 기준을 정했다. 실제 운영 판정의 독립성을 확인하기 위해 보정 불량을 반씩 나눈 추가 시험도 했다. 한쪽으로 기준을 정하고 다른 쪽으로 자동 합격 허용 여부를 결정한 뒤, 남은 시험 사진에서 미검·과검·재검을 셌다. 비공개 데이터 C (출하 검사) PaDiM은 전체 보정 자료로 정한 기준에서 시험 불량 31장 전부를 표시했지만 양품 27장도 전부 표시했다. 운영 정책에서도 58장 전부가 불합격이었다. 픽셀 AUROC 0.9344와 사진 AUROC 0.2031의 차이는 높은 위치 점수만으로 사진 합격 판정을 채택하기 어렵다는 점을 보여 준다. [품목·방식별 시험 결과](public-inspection-results.md)

## 입력 전체가 보일 때 달라지는 점

공식 지도학습용 **학습 분할 내에서만** 양품 96장으로 학습하고, 별도 양품 48장과 불량 48장으로 이미지 AUROC를 계산했다. 같은 사진·모델·반복 수를 두고 원해상도 256 타일과 사진 전체를 256×256으로 줄인 입력을 비교했다. 후자는 가로세로 비율이 바뀔 수 있다. 두 방법은 학습과 추론의 시야, 한 장에서 평가하는 타일 수와 최대 점수 선택 횟수가 함께 바뀐다.

| 방법 | candle 원해상도 타일 → 전체 사진 | pcb1 원해상도 타일 → 전체 사진 |
|---|---:|---:|
| PaDiM | 0.664 → 0.804 | 0.510 → 0.865 |
| FastFlow | 0.803 → 0.932 | 0.714 → 0.863 |
| Reverse Distillation | 0.711 → 0.817 | 0.175 → 0.938 |
| STFPM | 0.462 → 0.734 | 0.476 → 0.936 |
| Dinomaly | 0.764 → 0.750 | 0.767 → 0.892 |

PCB에서는 다섯 방법 모두 전체 사진을 보았을 때 순위 성능이 올랐다. 특히 Reverse Distillation은 타일 점수 최댓값으로는 양품에 더 높은 값을 주는 경우가 많았지만, 전체 사진 입력에서 이 역전이 해소됐다. candle에서는 Dinomaly를 제외한 네 방법에서 올랐다. 이 결과는 입력 범위와 점수 집계가 공개 성적과 차이가 나는 원인 중 하나임을 뒷받침한다. 임계값 선택만으로 AUROC의 차이를 해소할 수 없다. 전체 사진 축소는 현재 제품의 설정에 없으며, 이 실험으로 공식 시험의 후보를 교체하지 않았다.

## 재현 명령

개발 서버의 격리 학습기는 `MODU_ANOMALY_PYTHON`에, 검증한 ResNet-18 파일은 `MODU_ANOMALY_WEIGHTS`에 지정한다. ResNet-34와 DINOv2 가중치도 같은 폴더에 둔다. `engine-cuda`는 프로젝트용 GPU GetiTune 환경이다. 아래는 이미 비어 있음을 확인한 GPU 한 장만 노출한 셸에서 candle과 세라믹 시드 42를 실행하는 예다. 나머지 품목·시드도 각 명령의 마지막 인자로 바꿔 한 번에 하나씩 실행한다.

```sh
d="$MV_DATA/datasets/public/visa"
engine="$MV_DATA/envs/engine-cuda/bin/python"
for preset in fast precise; do
    taskset -c 12,13 "$VISION_AI_PYTHON" -m scripts.rebuild.visa_classification \
        "$d" "$TMPDIR/visa-cls" candle "$preset" --engine "$engine"
done
for model in segnext_t segnext_s patch_resnet18 patch_resnet34; do
    taskset -c 12,13 "$VISION_AI_PYTHON" -m scripts.rebuild.visa_dense \
        "$d" "$TMPDIR/visa-dense" candle "$model" --engine "$engine"
done
for model in patchcore18 patchcore34 padim fastflow reverse_distillation stfpm dinomaly; do
    size=256
    if [ "$model" = patchcore34 ]; then size=384; fi
    taskset -c 12,13 "$VISION_AI_PYTHON" -m scripts.rebuild.visa_anomaly \
        "$d" "$TMPDIR/visa-ad" candle "$model" --size "$size"
done
taskset -c 12,13 "$VISION_AI_PYTHON" -m scripts.rebuild.private_anomaly \
    "$MV_DATA/datasets/private-a" "$TMPDIR/private-anomaly" padim --seed 42
"$VISION_AI_PYTHON" -m scripts.rebuild.report_public_inspection "$TMPDIR" results.md
```

공개 시험의 반복 추론에는 서버에 있던 ONNX Runtime GPU 1.26.0(MIT)의 CUDA 12 실행 공급자를 사용했다. CUDA 런타임·cuBLAS·cuFFT·cuDNN은 기존 서버 캐시의 NVIDIA 라이브러리이며 격리 학습기의 CUDA 13과 다른 프로세스에서 불렀다. 내보내기 직후의 수치 대조는 CPU 공급자로 했다. [ONNX Runtime GPU 패키지와 라이선스](https://pypi.org/project/onnxruntime-gpu/1.26.0/) · [CUDA 라이선스](https://docs.nvidia.com/cuda/eula/index.html) · [cuDNN 라이선스](https://developer.nvidia.com/cudnn-software-license-agreement)

## 공개 시험으로 판단한 제품 기본값

**양품 사진만 있는 프로젝트에는 이상 탐지 방식이 맞다. 자동 출하 기본 모델로 권할 후보는 없었다.** 검증할 불량이 없을 때 제품은 기준 이상을 불합격, 나머지를 재검으로 보낸다. 따라서 시험 미검이 0이어도 양품을 자동 합격시키는 경우는 없다. 운영 작업량은 실제 불량 비율에도 좌우된다.

**사람이 볼 사진의 우선순위를 정하는 용도에는 Dinomaly를 첫 후보로 권한다.** 양품만으로 기준을 고정한 뒤 별도 개발용 라벨로 작업량을 비교했을 때 12품목 합산 개입은 Dinomaly 995번, 기본 PatchCore 1,040번이었다. 공식 시험 양품 962장·불량 1,200장에서 Dinomaly는 미검 0, 양품 과검 98, 전체 재검 1,296으로 1,394번(64.5%)의 개입이 필요했다. 기본 PatchCore는 0, 97, 1,460으로 1,557번(72.0%)이었다. Dinomaly의 품목 평균 이미지·픽셀 AUROC도 각각 0.8576·0.9458로 가장 높았다. 이 권고는 평가 결과이며 제품의 원버튼 선택은 변경하지 않았다.

Dinomaly가 양품을 불합격 처리한 비율은 한 사진에 여러 부품이 나오는 품목 8.1%, 단일 부품 12.5%, PCB 10.9%였다. 공식 시험 비율에서 전체 재검은 각각 62.2%, 43.7%, 70.0%였다. 단일 부품 시험에서도 약 절반에 사람 개입이 필요했다. 불량 보정과 별도 검증까지 거친 조건에서는 같은 모델이 교차 시험 불량 480장 중 5장을 자동 합격시켰다. 양품을 합격시키기 시작하면 미검 0을 전제할 수 없다.

기본 PatchCore의 12품목 평균 이미지 AUROC는 0.7973으로 IM-IAD보다 0.1537 낮았다. PaDiM은 0.3487, Reverse Distillation은 0.3201, STFPM은 0.2375, FastFlow는 0.1006 낮았다. 앞의 통제 실험은 원본 시야, 백본, 특징 예산이 순위 성능에 미치는 영향을 분리해 측정했다. 나머지 열 품목에서도 같은 크기만큼 회복된다고 가정할 수 없다.

합계 기준으로 바꿨을 때 분류 pcb4, 분할 pcb1·pcb4는 기존 기준과 단독 1위가 뒤바뀌었다. 분할 pcb3과 패치 9품목은 합계 기준에서 동률 후보가 늘었다. 동률에서 기본 후보를 먼저 유지하면 이 중 분할 pcb3 및 패치 candle·macaroni2·pcb3·pcb4·pipe_fryum도 선택이 바뀐다. 양품 전용·불량 보정 이상 탐지에서는 품목별 1위 집합이 같았다. 제안 패치는 현재 제품 후보 탐색 코드에만 적용 가능한 별도 파일이며 이 비교를 위해 제품 검색을 바꾸지 않았다. [분모와 품목별 전체 결과](public-inspection-results.md) · [변경 제안](proposed-search-workload-ranking.patch)

## 비공개 데이터 결과의 해석

> 아래 비공개 데이터 A (세라믹 부품) 및 비공개 데이터 C (출하 검사) 수치는 비공개 데이터의 집계 측정값이며, 원본 데이터는 배포하지 않습니다.

비공개 데이터 A에서 본 미검과 과검의 충돌은 공개 품목에서도 반복됐다. VisA에서 단일 부품은 PCB보다 재검 부담이 작았지만, 어떤 촬영 유형에서도 양품 전용 프로젝트가 사람이 볼 사진을 소수로 줄이지 못했다. 반면 비공개 데이터 A의 결함 위치 검출은 특히 어려웠다. 다섯 신모델·세 시드 모두 과거 미검 사례의 결함 13개와 표시가 겹친 횟수가 0이었다. 일반 위치 라벨 569개에서도 한 실행의 최대 겹침은 9개였다. 사진 단위로 잘 맞아도 결함 위치를 찾았다는 보장은 없다. 예를 들어 FastFlow 시드 43은 사진 AUROC 0.9656, 원점수 불량 미검 0/16이었지만 양품 40/60장을 불합격 처리했고 위치 겹침은 9/569였다.

비공개 데이터 A의 학습·검증·시험 사진은 시드별로 [기존 PatchCore 평가](anomaly-real-data.md)와 같은 해시 중복 제거 및 배정을 사용했다. 원점수 기준은 보정 양품 60장·불량 16장에서 정하고, 시험 양품 60장·불량 16장에서 평가했다. 위치 픽셀 AUROC는 별도 위치 라벨 사진 244장의 이진 결함 마스크와 시험 양품의 빈 마스크를 사용했다. 비공개 데이터 C에서는 그룹 분할의 학습 양품 124장, 보정 사진 32장, 시험 양품 27장·불량 31장을 사용했다. 픽셀 지표는 시험 마스크가 확인된 51장에서 계산했다. 공개·비공개 품목은 촬영 조건·불량 비율·정답 정의가 달라 어느 한쪽이 통계적인 이상치인지 판정하지 않았다.

비공개 데이터 C에서는 다섯 모델 모두 양품 27장을 전부 과검했다. 기준을 고정한 뒤 시험 불량 31장 중 FastFlow는 1장, Reverse Distillation은 11장, STFPM은 8장을 합격시켰다. Dinomaly는 미검 보류로 시험 미검이 0장이었지만 양품 불합격 27장과 전체 재검 8장이었다. Dinomaly의 픽셀 AUROC 0.9779도 사진 AUROC 0.3608이나 위 판정 문제를 해결하지 못했다.

## 검증 기록

- 공식 1cls 명단 10,821장의 해시를 대조했고, 불량 마스크 1,200장의 크기와 양성 픽셀을 확인했다. 학습·시험 간 동일 파일은 0개였다.
- 현행 API 타입 두 파일은 각각 `scripts/generate_api_types.py --check`, `scripts/generate_web_api_types.py --check`를 통과했다. 새 모델은 기존 카탈로그·학습·예측·내보내기 경로를 사용한다.
- 전체 백엔드 시험은 커밋 `ba282b5e`의 별도 서버 체크아웃에서 `npm ci` 후 한 번 실행했다. 실행 중 동기화하지 않았다. `CUDA_VISIBLE_DEVICES="" bash scripts/rebuild/run_backend_tests.sh`의 8개 묶음 합계는 **5,559건 통과, 60건 건너뜀, 2건 실패**였다. 별도로 하위 시험 58건이 통과했다. 경과 시간은 616초였다.
- 두 실패는 시험 입력에서 발생했다. 이상 탐지 카탈로그가 7개로 늘었는데 예산 2회의 탐색 시험이 7개를 한꺼번에 전송해 422를 받았다. 후보 두 개를 지정하도록 고쳤다. TIFF 시험은 Pillow가 uint16으로 추론하는 모드를 명시적으로 덮어쓰면서 입력 사진을 만들지 못했다. 자동 추론 후 16비트인지 확인하도록 고쳤다. 변경 후 두 실패와 카탈로그·거부·벤치마크 입력 시험을 합쳐 **18건 통과(51.90초)**였다. 전체 묶음의 기록은 수정 전 실행 결과다.
- 검색 변경 제안은 `git apply --check docs/rebuild/proposed-search-workload-ranking.patch`를 통과했다.
