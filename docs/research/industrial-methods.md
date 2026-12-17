# 산업용 시각 검사 제품의 격차 해소를 위한 연구 문헌 및 오픈소스 생태계 조사

본 보고서는 오픈소스(MIT) 자체 호스팅 산업용 시각 검사 제품인 `modu-vision`이 상용 머신비전 제품과의 성능 격차를 줄이기 위해 활용할 수 있는 최신 연구 문헌과 오픈소스 생태계를 조사한 결과입니다.

**제품 맥락 및 제약 조건**:
- **현재 기준선**: 분류(고정 ResNet-18 + 선형 헤드, VisA 평균 이미지 AUROC 0.97), 이상 탐지(Wide-ResNet-50-2 512px [PatchCore](https://arxiv.org/abs/2106.08265), VisA 평균 이미지 AUROC 0.943 / 논문·후속 벤치마크 보고치 0.951), 검출(YOLOX-Tiny) 및 세그멘테이션(SegNeXt-T)은 50~100장 소량 라벨에서 저조하며 리사이즈 후 수 픽셀 크기 결함에 취약함.
- **정책**: 미검출(False Negative)은 허용 불가하며, 추가 인력 검토(과검출)는 허용 가능함.
- **제약**: 기본 탑재 코드·가중치는 허용적 라이선스(Apache-2.0, MIT, BSD; 데이터는 CC-BY 허용)만 사용(AGPL·비상업 가중치·DINOv3 제외, DINOv2는 Apache-2.0 허용), 단일 일반 GPU 또는 CPU 동작, 수 분 내 학습, 원버튼(one-button) 경험.

---

## 1. 산업 영상용 사전학습 백본 및 데이터셋 라이선스

### 1.1 허용적 라이선스 백본의 전이 성능
산업 이상 탐지·분할에서 점수 산출 알고리즘 자체보다 **사전학습 특징 추출기(백본)와 중간 계층 선택**이 성능을 좌우한다는 점이 체계적으로 입증되었습니다([Heckler et al., CVPRW 2023](https://openaccess.thecvf.com/content/CVPR2023W/VAND/html/Heckler_Exploring_the_Importance_of_Pretrained_Feature_Extractors_for_Unsupervised_Anomaly_Detection_CVPRW_2023_paper.html)).

| 백본 계열 | 라이선스 (코드/가중치) | 산업 결함 전이 특성 및 근거 | 출처 |
| :--- | :--- | :--- | :--- |
| **DINOv2** (ViT-S/B/L/g, Registers 포함) | **Apache-2.0** | 자기지도 패치 표현이 조밀(dense)하여 소량·이상 탐지·검출·분할 전반에서 현재 최상위 기준선. Registers 버전은 배경 아티팩트 토큰을 완화([Darcet et al., ICLR 2024](https://arxiv.org/abs/2309.16588)). | [facebookresearch/dinov2](https://github.com/facebookresearch/dinov2/blob/main/LICENSE), [arXiv:2304.07193](https://arxiv.org/abs/2304.07193) |
| **ConvNeXt / ConvNeXt-V2** | **MIT** | 순수 CNN 계층 구조로 고해상도 지역 텍스처 보존과 CPU/엣지 추론에 유리. 패치 기반 이상 탐지 백본으로 널리 활용. | [facebookresearch/ConvNeXt](https://github.com/facebookresearch/ConvNeXt/blob/main/LICENSE), [arXiv:2201.03545](https://arxiv.org/abs/2201.03545) |
| **CLIP / OpenCLIP** | **MIT** | 텍스트 기반 제로샷(WinCLIP 등)에 필수이나, 조밀한 미세 결함 위치 추정에서는 DINOv2 대비 열세. | [openai/CLIP](https://github.com/openai/CLIP/blob/main/LICENSE), [mlfoundations/open_clip](https://github.com/mlfoundations/open_clip/blob/main/LICENSE) |
| **SigLIP / SigLIP 2** | **Apache-2.0** | 시그모이드 손실 기반 VLM 인코더. SigLIP 2는 지역화(localization)와 조밀 특징을 강화([Tschannen et al., 2025](https://arxiv.org/abs/2502.14786)). 산업 결함 직접 비교 근거는 아직 제한적. | [arXiv:2303.15343](https://arxiv.org/abs/2303.15343), [arXiv:2502.14786](https://arxiv.org/abs/2502.14786) |
| **EVA-02** | **MIT** (가중치별 확인 필요) | MIM + CLIP 증류 기반 ViT. 고해상도 검출/분할 백본으로 강하나, 산업 이상 탐지 공개 비교에서는 DINOv2 대비 채택이 적음. | [baaivision/EVA](https://github.com/baaivision/EVA/blob/main/LICENSE), [arXiv:2303.11331](https://arxiv.org/abs/2303.11331) |

**산업 데이터 전용 자기지도 사전학습(SSL) 백본 현황**: 범용적으로 검증되고 허용적 라이선스로 공개된 산업 결함 전용 사전학습 가중치는 사실상 부재합니다. 현장 정상 이미지로 직접 SSL 사전학습을 수행하는 도구로는 **LightlySSL**(MIT)이 존재하나([lightly-ai/lightly](https://github.com/lightly-ai/lightly/blob/master/LICENSE)), 수천 장 이상의 데이터와 수 시간 이상의 학습이 필요해 본 제품의 '수 분 내 원버튼 학습' 제약과는 맞지 않습니다. 따라서 현 시점 최선의 기본 백본은 **DINOv2 (ViT-S/14 또는 ViT-B/14, Registers 버전)**입니다.

### 1.2 주요 산업 결함 데이터셋의 상업적 이용 가능 여부
벤치마크 데이터셋 다수가 비상업(NC) 조항을 포함하므로, 상용 제품 내 데모·사전학습·배포에 사용할 때는 라이선스를 엄격히 구분해야 합니다.

| 데이터셋 | 라이선스 | 상업적 이용 | 출처 |
| :--- | :--- | :--- | :--- |
| **VisA** | **CC BY 4.0** | **가능** (출처 표기 필요) | [amazon-science/spot-diff](https://github.com/amazon-science/spot-diff) |
| **BTAD** | **CC BY-SA 4.0** | 조건부 가능 (동일조건변경허락 주의) | [BTech Anomaly Detection](https://avires.dimi.uniud.it/papers/btad/btad.zip) |
| **MVTec AD / LOCO** | CC BY-NC-SA 4.0 | **불가** (별도 상업 계약 필요) | [MVTec AD](https://www.mvtec.com/company/research/datasets/mvtec-ad), [MVTec LOCO](https://www.mvtec.com/company/research/datasets/mvtec-loco) |
| **Real-IAD** | CC BY-NC-SA 4.0 | **불가** (연구 목적 한정) | [Real-IAD (CVPR 2024)](https://arxiv.org/abs/2403.12580) |
| **KolektorSDD2** | CC BY-NC-SA 4.0 | **불가** (저자 별도 서면 계약 필요) | [ViCoS Lab KSDD2](https://www.vicos.si/resources/kolektorsdd2/) |
| **MPDD** | 전용 학술 동의서 (NC) | **불가** (비상업 연구·경진대회 한정) | [stepanje/MPDD](https://github.com/stepanje/MPDD) |
| **DAGM 2007** | 경진대회 학술 배포 | 불명확/제한적 (상업 재배포 주의) | [HCI Heidelberg DAGM](https://hci.iwr.uni-heidelberg.de/content/weakly-supervised-learning-industrial-optical-inspection) |
| **NEU-DET** | 명시적 오픈 라이선스 없음 | **불명확** (학술 인용 관행, 상업 위험) | [NEU Surface Defect](http://faculty.neu.edu.cn/songkechen/zh_CN/zdylm/263270/list/) |
| **GC10-DET** | 명시적 오픈 라이선스 없음 | **불명확** (논문 인용 조건 학술 공개) | [lvxiaoming2019/GC10-DET](https://github.com/lvxiaoming2019/GC10-DET-Metallic-Surface-Defect-Datasets) |
| **Severstal** | Kaggle 대회 약관 | **불가/제한적** (대회·비상업 연구 한정) | [Kaggle Severstal](https://www.kaggle.com/c/severstal-steel-defect-detection/rules) |
| **Magnetic Tile** | 명시적 오픈 라이선스 없음 | **불명확** (학술 공개, 상업 위험) | [abin24/Magnetic-tile-defect-datasets](https://github.com/abin24/Magnetic-tile-defect-datasets.) |

---

## 2. 이상 탐지(Anomaly Detection) 최신 동향

### 2.1 주요 비지도/다중클래스 이상 탐지 모델 비교
현재 `modu-vision`의 PatchCore(Wide-ResNet-50-2, VisA 0.943) 대비, **DINOv2 기반 재구성·프로토타입·패치 최근접 이웃 계열**이 VisA에서 0.97~0.99 수준으로 큰 폭의 도약을 이루었습니다.

| 모델 | 학회/연도 | 코드 라이선스 | MVTec AD (I-AUROC) | VisA (I-AUROC) | Real-IAD (I-AUROC) | 추론 요구사항 및 CPU 현실성 | 출처 |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- | :--- |
| **Dinomaly** | CVPR 2025 | **Apache-2.0** | 99.6% (ViT-B) / 99.8% (ViT-L) | 98.7% (B) / 98.9% (L) | 89.3% (B) / 90.1% (L) | DINOv2 인코더 + 경량 디코더 1회 순전파. ViT-S/B는 ONNX CPU에서 수백 ms 수준으로 현실적. | [guojiajeremy/Dinomaly](https://github.com/guojiajeremy/Dinomaly), [arXiv:2405.14325](https://arxiv.org/abs/2405.14325) |
| **INP-Former** | CVPR 2025 | **MIT** | 99.7% | 98.9% | 90.5% | 단일 이미지 내 정상 프로토타입 추출. GPU 빠름, CPU는 ViT 크기에 따라 중간. | [luow23/INP-Former](https://github.com/luow23/INP-Former), [arXiv:2503.02424](https://arxiv.org/abs/2503.02424) |
| **AnomalyDINO** | WACV 2025 | Apache-2.0 (저장소 라이선스 확인) | 99.3%(448) / 99.5%(672), 1-shot 96.6% | 97.2%(448) / 97.6%(672), 1-shot 87.4% | 보고 제한적 | **학습 불필요(training-free)**. DINOv2-S + k-NN. 소량 정상(1~16장)에서 메모리 뱅크가 작아 **CPU 실행에 매우 현실적**. | [dammsi/AnomalyDINO](https://github.com/dammsi/AnomalyDINO), [arXiv:2405.14529](https://arxiv.org/abs/2405.14529) |
| **EfficientAD** | WACV 2024 | Anomalib Apache-2.0 (**MVTec 특허 주의**) | ~99.1% | ~98.1% | — | 경량 PDN + AE. GPU 2~4.5 ms, OpenVINO CPU 매우 빠름. 단, **MVTec 특허 적용 대상**으로 상용 제품 기본 탑재 시 법무 검토 필수([Anomalib Issue](https://github.com/open-edge-platform/anomalib/issues/2013)). | [arXiv:2303.14535](https://arxiv.org/abs/2303.14535), [anomalib](https://github.com/open-edge-platform/anomalib) |
| **SimpleNet** | CVPR 2023 | **MIT** (커뮤니티 포크) | 99.6% | ~97.0% | — | 백본 + 어댑터 + 판별기. GPU >70 FPS, CPU도 경량 백본 시 실용적. | [DonaldRR/SimpleNet](https://github.com/DonaldRR/SimpleNet), [arXiv:2303.15140](https://arxiv.org/abs/2303.15140) |
| **GLASS** | ECCV 2024 | 명시적 라이선스 없음 | 99.9% | 98.8% | — | 전역/지역 결함 합성 + 판별기. 학습 비용이 다소 높으나 추론은 CNN 기반이라 빠름. | [cqylunlun/GLASS](https://github.com/cqylunlun/GLASS), [arXiv:2407.09359](https://arxiv.org/abs/2407.09359) |
| **RealNet** | CVPR 2024 | 명시적 라이선스 없음 | 99.6% | 97.8% | — | 확산 모델 합성(SDAS) 기반 학습이 무거워 수 분 내 학습 제약에 불리. | [cnulab/RealNet](https://github.com/cnulab/RealNet), [arXiv:2403.05897](https://arxiv.org/abs/2403.05897) |
| **MambaAD** | NeurIPS 2024 | 명시적 라이선스 없음 | 다중클래스 SOTA권 | 다중클래스 SOTA권 | 다중클래스 SOTA권 | CUDA 커스텀 Mamba 커널 의존성이 커 CPU/일반 배포에 불리. | [lewandofskee/MambaAD](https://github.com/lewandofskee/MambaAD), [arXiv:2404.06564](https://arxiv.org/abs/2404.06564) |
| **MSFlow** | TNNLS 2024 | 명시적 라이선스 없음 | 99.7% | — | — | 다중 스케일 정규화 흐름(Normalizing Flow). 메모리/연산량 보통. | [cool-xuan/msflow](https://github.com/cool-xuan/msflow), [arXiv:2308.15300](https://arxiv.org/abs/2308.15300) |
| **UniAD** | NeurIPS 2022 | 명시적 라이선스 없음 | 96.5% (다중클래스) | — | — | 다중클래스 통합 모델의 초기 기준선. Dinomaly·INP-Former에 성능 열세. | [zhiyuanyou/UniAD](https://github.com/zhiyuanyou/UniAD), [arXiv:2206.03687](https://arxiv.org/abs/2206.03687) |

### 2.2 제로샷(Zero-Shot) 및 소량(Few-Shot) 이상 탐지
- **WinCLIP**([CVPR 2023, arXiv:2303.14814](https://arxiv.org/abs/2303.14814), 비공식 MIT 구현 다수): 제로샷 MVTec 91.8%, **VisA 78.1%**.
- **AnomalyCLIP**([ICLR 2024, arXiv:2310.18961](https://arxiv.org/abs/2310.18961), CC BY-NC-ND 4.0 등 비상업 성격), **AnomalyGPT**([AAAI 2024, arXiv:2308.15366](https://arxiv.org/abs/2308.15366), 연구용), **PromptAD**([CVPR 2024, arXiv:2404.05231](https://arxiv.org/abs/2404.05231), 학술 공개), **APRIL-GAN**([CVPRW 2023, arXiv:2305.17382](https://arxiv.org/abs/2305.17382), 학술 공개), **AdaCLIP**([ECCV 2024, arXiv:2407.15795](https://arxiv.org/abs/2407.15795), 학술 공개): 모두 보조 이상 데이터셋 학습 또는 비상업 라이선스 의존성이 큽니다.
- **실무 결론**: 순수 제로샷 VLM의 VisA 78~85% 수준은 '미검출 불가' 제조 라인에 부적합합니다. 반면 **AnomalyDINO**(DINOv2-S + k-NN, 학습 0초)는 정상 이미지 4~16장만으로 VisA 92.5~94.8%, 전체 정상 사용 시 97.6%를 달성하여([arXiv:2405.14529](https://arxiv.org/abs/2405.14529)), 소량·CPU 환경에서 훨씬 실용적입니다.

### 2.3 논리적 이상(Logical Anomalies) — 별도 범주
부품 누락·개수 오류·배열 오류처럼 **국소 패치는 정상이나 전체 구조가 잘못된 결함**은 PatchCore 같은 국소 패치 방식이 본질적으로 실패합니다([MVTec LOCO AD, IJCV 2022](https://www.mvtec.com/company/research/datasets/mvtec-loco)).
- **MVTec LOCO Image AUROC**: GCAD 83.4%(논리 86.0 / 구조 80.7), **EfficientAD-M 90.7%**(논리 86.8 / 구조 94.7, 특허 주의), **ComAD 90.1%**(논리 89.4, 부품 클러스터링·히스토그램 기반), **PSAD 94.9%**(논리 98.1, 단 소량 부품 분할 라벨 필요)([arXiv:2403.11576](https://arxiv.org/abs/2403.11576), [arXiv:2402.07647](https://arxiv.org/abs/2402.07647)).
- **제품 시사점**: 구조적 결함(스크래치·오염)은 Dinomaly/AnomalyDINO로 해결하고, 논리적 결함(부품 개수·위치·조립 누락)은 **객체 검출(부품 카운팅/배치 규칙)** 또는 **전역 토큰 기반 Dinomaly**로 분리 대응해야 합니다.

---

## 3. 소량 라벨(50~300장) 객체 검출 및 세그멘테이션

### 3.1 허용적 라이선스 검출기 및 산업 벤치마크
| 모델 | 코드/가중치 라이선스 | 핵심 특징 및 성능 근거 | 출처 |
| :--- | :--- | :--- | :--- |
| **RF-DETR** | **Apache-2.0** (Nano/Small/Medium/Large 및 Instance Seg). *주의: `rfdetr[plus]`(XL/2XL 등)는 Roboflow Platform Model License 1.0* | **DINOv2 백본** 기반 실시간 DETR. 100개 도메인(제조 포함) 소량·도메인 전이 벤치마크 **RF100-VL**에서 Nano AP50 84.1(mAP 57.1), Small 85.9(59.6), Medium 86.6(60.6)으로 기존 CNN 대비 도메인 적응력이 탁월. | [roboflow/rf-detr](https://github.com/roboflow/rf-detr), [arXiv:2511.09554](https://arxiv.org/abs/2511.09554) |
| **D-FINE** | **Apache-2.0** | 회귀를 미세 분포 정제로 재정의한 실시간 DETR. 경량·고정밀 검출에서 YOLOX 대비 큰 우위. | [Peterande/D-FINE](https://github.com/Peterande/D-FINE), [arXiv:2410.13842](https://arxiv.org/abs/2410.13842) |
| **DEIM** | **Apache-2.0** (*주의: DEIMv2의 DINOv3 백본 변형은 제외*) | Dense O2O 매칭으로 DETR 수렴 속도를 대폭 단축(소량·단시간 학습에 유리). | [ShihuaHuang95/DEIM](https://github.com/ShihuaHuang95/DEIM), [arXiv:2412.04234](https://arxiv.org/abs/2412.04234) |
| **RT-DETRv2** | **Apache-2.0** (원본 `lyuwenyu/RT-DETR` 기준; Ultralytics 래퍼는 AGPL 제외) | 안정적인 실시간 Transformer 검출기([arXiv:2407.17140](https://arxiv.org/abs/2407.17140)). 전역 주의(attention) 특성상 저대비 철강 표면 결함(NEU-DET·GC10-DET 파생 연구)에서 YOLOX 대비 안정적인 검출 성능을 보이나, 50~100장 조건의 표준화 공개 벤치마크는 부족함. | [lyuwenyu/RT-DETR](https://github.com/lyuwenyu/RT-DETR), [arXiv:2407.17140](https://arxiv.org/abs/2407.17140) |
| **YOLOX** | **Apache-2.0** | 앵커 프리 CNN, CPU/엣지 매우 빠름. 단, 소량(50~100장) 및 저대비 텍스처 결함에서는 DINOv2/DETR 계열 대비 열세. | [Megvii-BaseDetection/YOLOX](https://github.com/Megvii-BaseDetection/YOLOX), [arXiv:2107.08430](https://arxiv.org/abs/2107.08430) |
| **Grounding DINO** | **Apache-2.0** | 오픈 보캐블러리 검출기. 추론이 느리고 산업 특수 결함 명칭에 제로샷 한계가 있어 **오프라인 사전 라벨링 보조 전용**으로 적합. | [IDEA-Research/GroundingDINO](https://github.com/IDEA-Research/GroundingDINO), [arXiv:2303.05499](https://arxiv.org/abs/2303.05499) |

*근거 한계 명시*: NEU-DET·GC10-DET·Severstal(전체 1,800~12,000장)에서의 논문 수치는 풍부하나, **동일 조건에서 정확히 50~100장만 사용한 산업 결함 검출 모델 간 직접(head-to-head) 공개 벤치마크 근거는 얇습니다**. 다만 RF100-VL(소량·신규 도메인 포함)에서 DINOv2 백본의 RF-DETR이 CNN 검출기보다 일관되게 우수한 전이 성능을 보입니다([arXiv:2511.09554](https://arxiv.org/abs/2511.09554)).

### 3.2 50~300장 미세조정(Fine-tuning) 전략
1. **LP-FT (Linear Probing then Fine-Tuning)**([Kumar et al., ICLR 2022, arXiv:2202.10054](https://arxiv.org/abs/2202.10054)): 무작위 초기화된 헤드와 백본을 처음부터 동시에 학습하면 사전학습 특징이 왜곡되어 분포 외(OOD) 일반화가 붕괴합니다. 50~300장에서는 백본 고정(또는 매우 낮은 학습률, 예: 헤드의 1/10)으로 헤드를 먼저 수렴시킨 뒤 상위 블록만 미세조정해야 합니다.
2. **Copy-Paste 증강**([Ghiasi et al., CVPR 2021, arXiv:2012.07177](https://arxiv.org/abs/2012.07177)): 실제 결함 마스크/크롭을 정상 이미지의 유효 영역에 붙여넣는 단순 증강이 희귀 클래스·소량 데이터에서 mAP를 일관되게 높입니다.
3. **소형 결함에서의 Mosaic 한계**: 4장을 축소 합성하는 Mosaic은 이미 작은 결함(수 픽셀)을 1~2픽셀 미만으로 소실시킵니다. 고해상도·소형 결함에서는 **Mosaic을 비활성화하거나 스케일 축소를 제한**하고, 학습 후반부에는 반드시 꺼야 합니다([YOLOX, arXiv:2107.08430](https://arxiv.org/abs/2107.08430)).

### 3.3 고해상도·소형 결함을 위한 타일링(SAHI) 및 타일 학습
- **SAHI (Slicing Aided Hyper Inference)**([Akyon et al., ICIP 2022, arXiv:2202.06934](https://arxiv.org/abs/2202.06934), **MIT**, [obss/sahi](https://github.com/obss/sahi)): 고해상도 원본을 겹치는(overlap 20~25%) 타일로 분할해 추론 후 NMS/NMM으로 병합합니다.
- **핵심**: 추론 시 SAHI만 적용해도 소형 객체 재현율이 크게 오르지만, **학습 데이터도 동일한 타일 크기(결함 포함 타일 + 정상 하드 네거티브 타일)로 잘라 학습(Tiled Training)**해야 스케일 불일치가 사라집니다([arXiv:2202.06934](https://arxiv.org/abs/2202.06934)). 현재 `modu-vision`이 리사이즈 후 수 픽셀 결함을 놓치는 문제의 가장 직접적인 해법입니다.

### 3.4 DINOv2 기반 세그멘테이션 헤드 및 SAM 2의 역할
- **DINOv2 + 경량 분할 헤드**: DINOv2는 백본을 완전 고정한 채 마지막 4개 층 패치 토큰에 선형 헤드만 붙여도 ADE20K 53.0 mIoU(ViT-g, 다중 스케일)를 기록할 만큼 공간 표현력이 뛰어납니다([arXiv:2304.07193](https://arxiv.org/abs/2304.07193)). 50~100장에서는 전체 가중치를 학습하는 SegNeXt-T 대신 **고정 DINOv2(ViT-S/B) + 경량 FPN/선형 디코더(또는 RF-DETR-Seg Apache-2.0)**가 과적합을 극적으로 줄입니다.
- **SAM / SAM 2**([arXiv:2408.00714](https://arxiv.org/abs/2408.00714), **Apache-2.0**, [facebookresearch/sam2](https://github.com/facebookresearch/sam2/blob/main/LICENSE)):
  - **라벨링 보조(권장)**: 클릭 1~2회 또는 박스 지정만으로 정밀 마스크를 생성해 폴리곤 라벨링 시간을 수 배 단축합니다.
  - **직접 추론 모델(비권장)**: 프롬프트 없이 미세·저대비 산업 결함을 제로샷으로 찾아내는 성능은 낮으며, 추론 비용도 큽니다. 어댑터 미세조정 없이는 실시간 검사 추론기로 부적합합니다.

---

## 4. 합성 결함(Synthetic Defects)과 현실적 근거

| 계열 | 대표 기법 | 라이선스/비용 | 근거 요약 | 출처 |
| :--- | :--- | :--- | :--- | :--- |
| **패치 합성 / 블렌딩** | CutPaste, NSA(Poisson Blending) | 단순 알고리즘(자체 구현 용이), CPU 즉시 생성 | 정상 이미지에 패치를 오려 붙이고 포아송 블렌딩으로 경계를 완화. 자기지도 **이상 탐지**에서 강력한 효과 입증(NSA: MVTec 97.2% I-AUROC). | [CutPaste](https://arxiv.org/abs/2104.04015), [NSA](https://arxiv.org/abs/2109.15222) |
| **텍스처/특징 공간 합성** | DRAEM, GLASS | DRAEM(명시적 라이선스 확인 필요), GLASS(학술 공개) | 외부 텍스처(DTD) + 펄린 노이즈(DRAEM) 또는 특징·영상 이중 합성(GLASS, MVTec 99.9%). **이상 탐지**에서 매우 효과적. | [DRAEM](https://arxiv.org/abs/2108.07610), [GLASS](https://arxiv.org/abs/2407.09359) |
| **확산(Diffusion) 기반 생성** | AnomalyDiffusion, DefectDiffu, DualAnoDiff, AnoGen | 대다수 학술 공개(허용적 라이선스 부재), GPU 학습·생성 비용 큼 | 소량 실제 결함으로 고충실도 결함+마스크 쌍 생성. 논문상 하위 분할/검출 지표 개선 보고. | [AnomalyDiffusion](https://arxiv.org/abs/2312.05767), [DefectDiffu](https://arxiv.org/abs/2408.00372), [DualAnoDiff](https://arxiv.org/abs/2408.13509), [AnoGen](https://arxiv.org/abs/2505.09263) |

**지도학습 검출기 개선에 대한 솔직한 평가**:
- 합성 결함은 **비지도 이상 탐지**에서는 명백한 표준 기술로 자리 잡았습니다.
- 그러나 **지도학습 객체 검출기(50~300장 현장 데이터)**에서는 근거가 엇갈립니다. 확산 모델 기반 생성은 (1) 생성 모델 자체가 소량 결함에 과적합하거나 미세 결함-마스크 정렬이 어긋날 위험이 있고, (2) 단일 GPU에서 수 분 내 원버튼 학습이라는 제품 제약을 초과하며, (3) 생성 특유의 아티팩트에 검출기가 과적합하는 도메인 갭이 보고됩니다.
- 반면 **실제 결함 크롭을 정상 배경에 합성하는 Copy-Paste + 포아송 블렌딩**은 GPU 학습이 필요 없고 라이선스 문제가 없으며, 50~300장 지도학습 검출기에서 가장 안전하고 검증된 합성 전략입니다([Ghiasi et al., CVPR 2021](https://arxiv.org/abs/2012.07177); [NSA, ECCV 2022](https://arxiv.org/abs/2109.15222)).

---

## 5. 측정 가능한 효과가 있는 데이터 중심(Data-Centric) 실무

1. **라벨 노이즈 탐지(Confident Learning)**:
   - 교차검증(Out-of-fold) 예측 확률과 클래스별 신뢰 임계값으로 오라벨링 후보를 자동 추출하는 **Confident Learning**([Northcutt et al., JAIR 2021, arXiv:1911.00068](https://arxiv.org/abs/1911.00068))은 소량 데이터(특히 정상으로 잘못 라벨된 불량 1~2장)의 치명적 손상을 막는 데 매우 효과적입니다.
   - **라이선스 경고**: 공식 파이썬 패키지 `cleanlab`은 **AGPL-3.0**입니다([cleanlab/cleanlab](https://github.com/cleanlab/cleanlab/blob/master/LICENSE)). 따라서 MIT 제품인 `modu-vision`은 패키지를 의존성으로 추가할 수 없으며, 핵심 수식(OOF 예측 확률 기반 self-confidence 순위 및 confident joint 행렬, 수십 줄 규모)을 **MIT로 직접 구현**해야 합니다.
2. **능동 학습(Active Learning)**:
   - 불확실성(엔트로피·마진) 및 다양성(Coreset/임베딩 클러스터링) 샘플링으로 인력 라벨링 비용을 절감합니다([Geifman & El-Yaniv, 2017](https://arxiv.org/abs/1705.08500)).
   - 단, 산업 현장처럼 정상 비율이 99% 이상인 극심한 불균형 환경에서는 단순 불확실성 샘플링이 반복적인 정상 배경만 질의할 수 있습니다. **이상 탐지 점수 상위(의심 불량) + 분류기 경계(불확실) 혼합 질의**가 실무적으로 효과적입니다.
3. **일관된 라벨링 가이드라인**:
   - 소형 결함에서 작업자마다 박스 크기·경계 포함 여부·미세 흠집 허용 기준이 다르면 50~300장 모델의 mAP와 재현율이 급락합니다. UI 단계에서 '결함 최소 크기 기준, 인접 결함 병합/분리 규칙, 예시 갤러리'를 고정 제공하는 것이 모델 교체만큼 큰 효과를 냅니다.
4. **클래스 불균형 처리**:
   - 검출/분할에서는 Focal Loss([Lin et al., ICCV 2017, arXiv:1708.02002](https://arxiv.org/abs/1708.02002))와 타일 학습 시 **결함 타일:정상 타일 비율 제어(예: 1:1~1:3, 하드 네거티브 포함)**가 필수입니다.
5. **로트(Lot)·부품 단위 검증 설계**:
   - 같은 부품의 연속 프레임이나 동일 로트·조명 조건의 이미지를 무작위 분할(random split)하면 데이터 누수(leakage)로 검증 성능이 과대평가됩니다. 반드시 **부품 ID·로트·촬영 일자 기준 그룹 분할(GroupKFold)**을 강제해야 현장 일반화 성능을 신뢰할 수 있습니다.

---

## 6. 미검출(Missed Defect)에 대한 통계적 보장과 검토 라우팅

'미검출 불가, 추가 인력 검토 허용' 정책을 통계적으로 구현하는 핵심 도구는 **등각 예측(Conformal Prediction)**, **등각 위험 제어(Conformal Risk Control, CRC)**, **선택적 예측(Selective Prediction)**입니다.

- **선택적 예측(3-way 라우팅)**([Geifman & El-Yaniv, NIPS 2017, arXiv:1705.08500](https://arxiv.org/abs/1705.08500)): 단일 임계값(양품/불량) 대신 **자동 통과(Pass) / 인력 검토(Review) / 자동 불량(Fail)**의 이중 임계값을 둡니다. 단순 소프트맥스·이상 점수 임계값만으로도 강력한 위험-커버리지(risk-coverage) 기준선이 됩니다.
- **등각 위험 제어(CRC)**([Angelopoulos et al., ICLR 2024, arXiv:2208.02814](https://arxiv.org/abs/2208.02814)): 단조 감소하는 유계 손실(예: 미검출률 FNR $\in [0, 1]$)에 대해, 별도 보정(calibration) 데이터 $n$개로 임계값 $\hat{\lambda} = \inf\{\lambda : \frac{n}{n+1}\hat{R}_n(\lambda) + \frac{1}{n+1} \le \alpha\}$를 선택하면 분포 가정 없이 $\mathbb{E}[\text{FNR}] \le \alpha$를 유한 표본에서 보장합니다.
- **객체 검출 확장(Conformal Object Detection)**: 박스 신뢰도 임계값 또는 박스 마진을 CRC로 보정하여 이미지당 미검출률(FNR)을 제어할 수 있습니다([Andéol et al., 2023](https://hal.science/hal-04065159), [Angelopoulos et al., 2024](https://arxiv.org/abs/2208.02814)).

### 필수 표본 크기(현실적 제약)
미검출률(FNR) 보장은 전체 이미지 수가 아니라 **보정 집합 내 실제 불량 이미지 수($n_{\text{def}}$)**에 의해 결정됩니다.

| 목표 미검출률 상한 ($\alpha$) | CRC 기댓값 보장 최소 $n_{\text{def}}$ ($\hat{R}_n=0$ 가정, $\lceil 1/\alpha - 1 \rceil$) | 고확률(95%, $\delta=0.05$) 단측 상한 최소 $n_{\text{def}}$ ($\lceil \ln\delta / \ln(1-\alpha) \rceil$) |
| :---: | :---: | :---: |
| **5% ($\alpha=0.05$)** | **19장** | **59장** |
| **1% ($\alpha=0.01$)** | **99장** | **299장** |
| **0.5% ($\alpha=0.005$)** | **199장** | **598장** |

**실무 해석**: 총 50~300장(불량 25~150장) 초기 단계에서는 $\alpha=1\%$의 95% 신뢰도 보장이 수학적으로 불가능합니다. 따라서 제품은 (1) 초기에는 3-way 검토 라우팅을 보수적으로 설정하고 현재 보정 불량 표본 수 기준의 **정직한 신뢰 상한(예: Clopper-Pearson 상한)**을 UI에 표시하며, (2) 운영 중 인력 검토로 확인된 불량이 누적됨에 따라 보정 집합을 확장해 자동 통과율(coverage)을 점진적으로 높이는 설계가 타당합니다.

---

## 7. 자동 설정(Automatic Configuration)

- **Successive Halving / Hyperband / ASHA**([Li et al., JMLR 2018, arXiv:1603.06560](https://arxiv.org/abs/1603.06560); [ASHA, arXiv:1810.05934](https://arxiv.org/abs/1810.05934)): 초기 에폭 성능이 낮은 후보를 조기 중단해 탐색 비용을 줄입니다.
- **소량 검증 집합에서의 실패 모드**:
  1. **검증 집합 과적합 및 선택 편향**([Cawley & Talbot, JMLR 2010](https://jmlr.org/papers/v11/cawley10a.html)): 검증 불량이 10~30장뿐인 환경에서 넓은 하이퍼파라미터 공간을 탐색하면, 통계적 우연으로 해당 검증 셋에만 맞춘 설정이 선택되어 실제 현장 성능이 오히려 하락합니다.
  2. **초기 에폭 순위 노이즈**: DETR/ViT 계열은 CNN보다 초반 에폭 수렴이 느려, Successive Halving이 우수한 설정을 조기에 탈락시킬 위험이 있습니다.
  3. **시간 제약 위반**: 원버튼 수 분 학습에서 수십 개 조합을 탐색할 수 없습니다.
- **권장 설계**: 자유 탐색(open HPO) 대신 **데이터 메타데이터 기반 결정적 규칙**(원본 해상도, 평균 결함 픽셀 크기 → 타일 크기 자동 결정; 라벨 수 → 백본 고정/LP-FT 결정; GPU/CPU → 모델 크기 결정) + **사전 검증된 2~3개 고정 레시피**(예: 빠른 기준선 / 고정밀 타일링) 중 소규모 비교만 허용하는 것이 안전합니다.

---

## 8. 파운데이션 모델 활용 경로

1. **교사(Teacher) 모델을 활용한 사전 라벨링 및 지식 증류**:
   - **Grounding DINO(Apache-2.0) + SAM 2(Apache-2.0)** 파이프라인은 텍스트·예시 프롬프트로 초기 박스/마스크 초안을 자동 생성하여 작업자의 검수·수정만으로 50~300장 데이터셋을 빠르게 구축하게 돕습니다([arXiv:2303.05499](https://arxiv.org/abs/2303.05499), [arXiv:2408.00714](https://arxiv.org/abs/2408.00714)).
   - 대형 비전-언어 모델(예: Apache-2.0 계열 Qwen2.5-VL 등)을 오프라인 교사로 써서 의사 라벨(pseudo-label)을 생성하고 이를 소형 RF-DETR/D-FINE으로 증류하는 경로는 유망하나, 제조 도메인 미세 결함에 대한 제로샷 교사 정확도 검증 근거는 아직 얇아 **반드시 인간 검수(Human-in-the-loop)**를 거쳐야 합니다.
2. **인컨텍스트 세그멘테이션(In-Context Segmentation)**:
   - **SegGPT**([ICCV 2023, arXiv:2304.03284](https://arxiv.org/abs/2304.03284), **MIT**, [baaivision/Painter](https://github.com/baaivision/Painter/blob/main/LICENSE)): 1장 이상의 예시 마스크로 새 이미지의 유사 결함을 분할. 라이선스가 가장 깔끔함.
   - **Matcher**([ICLR 2024, arXiv:2305.13310](https://arxiv.org/abs/2305.13310), [UX-Decoder/Matcher](https://github.com/UX-Decoder/Matcher)): **학술용 BSD-2, 상업적 이용 시 저자 별도 협의 필요** → 기본 탑재 불가.
   - **PerSAM**([ICLR 2024, arXiv:2305.03048](https://arxiv.org/abs/2305.03048), [ZrrSkywalker/Personalize-SAM](https://github.com/ZrrSkywalker/Personalize-SAM)): SAM 기반 원샷 개인화 분할.
   - **현실적 평가**: 인컨텍스트 분할은 라벨 1~5장 초기 탐색이나 라벨링 초안 생성에는 흥미로우나, 50~300장이 확보된 상태에서는 DINOv2+경량 헤드 또는 RF-DETR-Seg 미세조정 대비 정밀도·추론 속도·안정성 근거가 부족합니다.

---

## 9. 우선순위 상위 10개 개선안 (50~300장, 고해상도·소형 결함 기준)

| 순위 | 개선안 | 기대 효과 (근거) | 라이선스 | 연산 비용 | 개발 공수 | 주요 리스크 |
| :---: | :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **고해상도 타일 학습 + SAHI 겹침 추론 기본화** | 수 픽셀 결함 소실 문제를 근본 해결. 소형 객체 재현율 대폭 향상([SAHI, arXiv:2202.06934](https://arxiv.org/abs/2202.06934)). | **MIT** (또는 자체 구현) | 추론 시 타일 수만큼 선형 증가 (배치 처리로 완화) | 중 (타일 생성·NMS 병합·UI 연동) | 타일 경계 결함 중복/분절, 추론 지연 증가 |
| **2** | **검출기 기본값을 RF-DETR(N/S/M) 또는 D-FINE/DEIM으로 교체** | DINOv2 기반 RF-DETR은 RF100-VL AP50 84.1~86.6으로 소량 도메인 전이에서 CNN 대비 큰 우위([arXiv:2511.09554](https://arxiv.org/abs/2511.09554)). | **Apache-2.0** (`rfdetr[plus]` 제외) | 단일 GPU 수 분 학습, 실시간 추론 | 중 (학습/내보내기 파이프라인 교체) | CPU 전용 환경에서는 YOLOX 대비 느림 |
| **3** | **이상 탐지를 DINOv2 기반 Dinomaly / AnomalyDINO로 업그레이드** | VisA I-AUROC 0.943(PatchCore) → 0.976(AnomalyDINO) ~ 0.987(Dinomaly)([arXiv:2405.14325](https://arxiv.org/abs/2405.14325), [arXiv:2405.14529](https://arxiv.org/abs/2405.14529)). AnomalyDINO는 학습 0초·CPU 가능. | **Apache-2.0** (Dinomaly, DINOv2) / 자체 구현(AnomalyDINO) | GPU 수 분(Dinomaly) 또는 수 초(AnomalyDINO) | 중 | 논리적 이상은 여전히 취약 |
| **4** | **3-way 검토 라우팅 + CRC/Clopper-Pearson 미검출률 상한 표시** | 미검출 불가 정책을 통계적으로 지원하고 불량 표본 수에 맞는 정직한 보장을 제공([CRC, arXiv:2208.02814](https://arxiv.org/abs/2208.02814); [arXiv:1705.08500](https://arxiv.org/abs/1705.08500)). | 자체 구현 (**MIT**) | 무시 가능 (후처리) | 하~중 | 초기 불량 표본 부족 시 검토량(Review 비율) 과다 |
| **5** | **세그멘테이션을 고정 DINOv2 + 경량 디코더(또는 RF-DETR-Seg)로 교체** | 50~100장에서 SegNeXt-T 과적합 붕괴를 방지. 고정 DINOv2 패치 표현의 높은 공간 분할력([arXiv:2304.07193](https://arxiv.org/abs/2304.07193)). | **Apache-2.0** | 단일 GPU 수 분 학습 | 중 | 패치 크기(14px)로 인한 극미세 경계 해상도 한계 → 타일링 병행 필요 |
| **6** | **LP-FT 미세조정 + 소형 결함용 Copy-Paste(포아송 블렌딩) & Mosaic 제한** | 특징 왜곡 방지([Kumar et al., 2022](https://arxiv.org/abs/2202.10054)) 및 희귀 결함 데이터 증폭([Ghiasi et al., 2021](https://arxiv.org/abs/2012.07177)). | 자체 구현 (**MIT**) | 낮음 (CPU 증강) | 하~중 | 부자연스러운 배경 위치 합성 시 오검출 유발 → 정상 ROI 마스크 제한 필요 |
| **7** | **SAM 2 인터랙티브 라벨링 보조(클릭/박스 → 마스크)** | 폴리곤 라벨링 공수 수 배 단축 및 마스크 경계 일관성 향상([SAM 2, arXiv:2408.00714](https://arxiv.org/abs/2408.00714)). | **Apache-2.0** | GPU 권장(소형 Hiera-Tiny는 CPU 가능) | 중 (웹 라벨러 연동) | 저대비 결함에서는 수동 보정 필요 |
| **8** | **부품/로트 기반 그룹 검증 분할 + 자체 구현 Confident Learning 노이즈 탐지** | 검증 누수 차단 및 치명적 오라벨링(불량→정상) 조기 발견([Northcutt et al., 2021](https://arxiv.org/abs/1911.00068)). | 자체 구현 (**MIT**, `cleanlab` AGPL 배제) | 낮음 (K-fold OOF) | 하~중 | 사용자가 로트/부품 메타데이터를 입력하지 않을 경우 시간 기반 추정 필요 |
| **9** | **분류 백본을 ResNet-18에서 DINOv2-S/B + LP-FT로 교체** | VisA 0.97 기준선에서 미세·저대비 결함 및 도메인 변화 대응력 추가 개선([arXiv:2304.07193](https://arxiv.org/abs/2304.07193)). | **Apache-2.0** | GPU 수 초~수 분, CPU ONNX 가능 | 하 | 단순 텍스처에서는 ResNet-18 대비 속도 손실 → CPU 경량 옵션 유지 |
| **10** | **메타데이터 기반 결정적 프리셋 선택(2~3개 고정 레시피) + 이상점수 연동 능동 학습** | 소량 검증 과적합 방지([Cawley & Talbot, 2010](https://jmlr.org/papers/v11/cawley10a.html)) 및 현장 운영 중 고가치 불량 우선 라벨링. | 자체 구현 (**MIT**) | 낮음 | 중 | 규칙이 극단적 도메인에 맞지 않을 때 수동 오버라이드 경로 필요 |

---

## 10. 매력적으로 들리지만 근거가 부족하거나 권장하지 않는 항목

1. **원버튼 제품 내 확산(Diffusion) 기반 합성 결함 생성기 탑재**: AnomalyDiffusion·DefectDiffu 등은 학습·생성 비용이 크고 대부분 허용적 라이선스가 없으며, 50~300장 실제 제조 검출기에서 단순 Copy-Paste 대비 일관된 실전 이득을 입증한 독립 근거가 부족합니다.
2. **제로샷 VLM / CLIP 기반 이상 탐지(WinCLIP 등)의 생산 라인 직접 투입**: VisA 제로샷 78%대 성능은 미검출 불가 정책과 양립할 수 없습니다. 정상 사진 4~16장만 확보해도 AnomalyDINO가 훨씬 정확하고 빠릅니다.
3. **소량 검증 집합(불량 10~30장)에서의 자동 하이퍼파라미터 탐색(Open AutoML/HPO)**: 검증 집합 과적합과 선택 편향으로 인해 오히려 일반화 성능을 해칩니다([Cawley & Talbot, 2010](https://jmlr.org/papers/v11/cawley10a.html)).
4. **SAM 2를 프롬프트 없는 실시간 결함 추론기로 직접 사용**: 라벨링 보조 도구로는 탁월하나, 미세·저대비 산업 결함의 자동 추론기로는 정밀도와 속도 모두 부적합합니다.
5. **라이선스·특허 함정이 있는 구성요소의 기본 탑재**: `cleanlab`(AGPL-3.0), Ultralytics 래퍼(AGPL-3.0), `rfdetr[plus]`(Roboflow Platform Model License 1.0), `Matcher`(상업 별도 계약), **EfficientAD**(코드 Apache-2.0이나 MVTec 특허 적용)는 법무 검토 없이 MIT 제품 기본값으로 포함해서는 안 됩니다.
6. **50~100장 데이터에서의 대형 백본 전체 미세조정(Full Fine-Tuning) 및 고강도 Mosaic 유지**: 사전학습 특징 왜곡([Kumar et al., 2022](https://arxiv.org/abs/2202.10054))과 소형 결함 픽셀 소실을 유발합니다.
7. **소량 표본에서의 "미검출률 1% 미만 보장" 과장 표기**: 보정 불량 표본이 99~299장 미만인 상태에서 1% 보장을 주장하는 것은 통계적으로 성립하지 않습니다([Angelopoulos et al., 2024](https://arxiv.org/abs/2208.02814)).
