# 산업용 비전 상용 제품이 모델을 잘 만드는 방식

조사일: 2026-12-04. 코드 변경은 없다. 사실 문장마다 출처를 붙였다. 주장의 성격은 세 가지로 구분한다. **문서화된 메커니즘**은 매뉴얼, 특허, 논문, 공식 릴리스 노트에 절차나 구성이 적힌 경우다. **마케팅**은 제품 페이지의 성과 문장으로, 재현 절차가 없다. **추론**은 공개 자료만으로 이은 판단이다. 업체가 숫자를 공개하지 않으면 숫자를 만들지 않았다.

대상은 modu-vision이다. 분류, 검출, 분할, 이상 탐지, OCR을 스스로 호스팅하는 검사 제품이고, 일반 사전학습 가중치(ImageNet, COCO 계열)의 ResNet-18, Wide-ResNet-50 PatchCore, YOLOX-Tiny, SegNeXt-T를 쓴다. 라벨 사진 50장에서 100장일 때 검출과 분할이 약하고, 고해상도 사진의 작은 결함을 놓친다. 이 보고서는 상용 제품이 그 차이를 무엇으로 설명하는지, 공개 자료가 어디까지 받치는지 정리한다.

## 읽는 법

품질 차이는 한 가지 비밀 모델로 설명되지 않는다. 공개 자료가 반복해서 보여주는 것은 네 층이다. 첫째, 정상 사진만으로 학습하는 이상 탐지와, 결함 위치를 고정하는 광학·지그다. 둘째, 고해상도를 타일이나 패치, 관심 영역으로 나눠 작은 결함이 특징 맵에서 사라지지 않게 하는 처리다. 셋째, 라벨 정의와 검토 루프다. 넷째, 현장 엔지니어와 조명·카메라 납품이다. 자동 아키텍처 탐색은 뉴로클 특허에 절차가 있으나, 산업 영상으로 백본을 직접 학습했다는 공개 근거는 대부분 없다.

## 1. 뉴로클 (Neuro-T, Neuro-R)

공식 사이트는 neuro-cle.com이다. Neuro-T는 검사 모델을 만드는 GUI 학습 소프트웨어이고, Neuro-R은 그 모델을 장치 영상과 비디오에 실시간으로 적용하는 런타임 라이브러리다. Neuro-T Engine은 현장 재학습과 MLOps용 학습 모듈이다. 출처: https://www.neuro-cle.com/en/product/neuro-t , https://www.neuro-cle.com/en/product/neuro-r , https://www.neuro-cle.com/en/

### 모델 종류

제품 페이지는 “10가지 딥러닝 모델”을 지원한다고 적는다. 개별 이름의 공식 목록은 이 페이지에 없다. 같은 페이지가 이름 붙여 적은 기능은 합성 결함 생성기(GAN), 비지도 모델, 여러 모델을 연결하는 플로차트, 배포 전 검토용 Inference Center다. 고객 사례 제목은 반도체 공정의 “micro defects”와 타이어 내부 미세 결함을 말한다. 그 사례는 성과 인용이지 측정 조건이 아니다. 출처: https://www.neuro-cle.com/en/product/neuro-t , https://www.neuro-cle.com/en/

### Auto Deep Learning이 실제로 하는 일

제품 문장은 “모델 아키텍처와 하이퍼파라미터를 자동으로 고른다”이다. 이것은 마케팅이다. 절차는 뉴로클의 등록 특허 KR102271736B1과 대응 미국 출원 US20230297830A1에 있다. 문서화된 메커니즘은 다음과 같다.

1. 성능에 영향을 주는 파라미터의 조합을 제1 파라미터 집합으로 미리 등록한다. 파라미터에는 네트워크 함수의 종류, 옵티마이저, 학습률, 데이터 증강이 포함될 수 있다.
2. 등록 전에 후보 조합을 만들고, 제1 데이터셋으로 교차검증한다. 검증 점수의 평균과 표준편차로 기준선을 넘는 조합만 남긴다. 다른 제2 데이터셋으로 이 과정을 반복할 수 있다.
3. 사용자가 학습 조건을 넣으면, 그 조건(학습 환경, 추론 속도, 탐색 범위)에 맞춰 등록된 집합을 정렬하고 상위 비율만 제2 집합으로 고른다.
4. 그 집합과 사용자의 입력 데이터로 모델을 학습하고, 재현율, 정밀도, 정확도 또는 그 조합의 검증 점수를 계산한 뒤 응용 모델을 하나 고른다.

특허는 이 사전 등록이 탐색 범위와 시간을 줄인다고 적는다. 탐색이 몇 시간 걸리는지, 후보가 몇 개인지, 검증 집합이 작을 때 과적합을 어떻게 막는지, 산업 영상으로 백본을 몇 장 학습했는지는 적지 않는다. ImageNet 대비 이득 수치도 없다. 출처: https://patents.google.com/patent/US20230297830A1/en , https://patents.google.com/patent/KR102271736B1/en

### 여덟 가지 질문에 대한 정리

1. **사전학습.** 자체 산업 백본의 데이터 규모, 라이선스, ImageNet 대비 이득은 공개되지 않았다. 특허의 “네트워크 함수 종류”는 후보 아키텍처를 고르는 절차이지, 산업 영상 사전학습의 증거가 아니다. 추론: 성능의 공개 근거는 사전학습 데이터보다 탐색 절차와 생성 모델 쪽에 있다.
2. **소량 데이터.** “5장에서 20장”이라는 공식 수치는 찾지 못했다. 데이터 부족은 GAN 결함 생성기와 비지도 모델로 다룬다고 적는다. 마케팅이며, 생성 이미지가 검출 재현율을 얼마나 올리는지 수치는 없다. 출처: https://www.neuro-cle.com/en/product/neuro-t
3. **고해상도와 작은 결함.** 제품 페이지는 미세 결함 검출 사례를 인용한다. 타일, 다중 스케일, 라인 스캔 처리의 공식 설명은 이 조사에서 확인하지 못했다. 마케팅이다.
4. **자동 탐색.** 위 특허가 메커니즘이다. 소량 검증 집합에 대한 가드(중첩 검증, 별도 테스트 고정)는 특허에 없다.
5. **합성 데이터.** GAN 결함 생성기가 제품 기능으로 명시된다. 도움이 된다는 정량 근거는 공개 페이지에 없다.
6. **라벨.** “완전 자동화된 AI 보조 라벨 도구”와 다중 사용자 데이터 관리가 적혀 있다. 라벨 정의서, 불일치 측정, 골든 샘플 관리의 절차는 없다. 마케팅이다. 출처: https://www.neuro-cle.com/en/product/neuro-t
7. **배포.** Neuro-R은 CPU, GPU, NPU, 임베디드 보드에서 실시간 추론한다고 적는다. 미검 보증, 불확실성 라우팅, 드리프트 임계의 공식 문장은 확인하지 못했다. 출처: https://www.neuro-cle.com/en/product/neuro-r
8. **서비스.** 홈페이지는 제조 현장 경험과 하드웨어 파트너 협업을 경쟁력으로 적는다. 어떤 조정을 소프트웨어가 하고 어떤 조정을 사람이 하는지는 공개되지 않았다. 추론: 사례에 나오는 반도체·타이어 미세 결함은 소프트웨어만의 결과로 분리할 수 없다. 출처: https://www.neuro-cle.com/en/

## 2. Cognex VisionPro Deep Learning (구 ViDi, 구 SuaKIT)

Cognex 도움말은 도구 아키텍처를 두 계열로 나눈다. Focused는 사용자가 크기와 밀도를 정한 영역 샘플러로 유용한 픽셀만 본다. High Detail과 High Detail Quick은 뷰 전체를 균등하게 샘플한다. 도움말은 High Detail이 더 정확하고 더 느리며, Focused는 중요한 디테일이 화면 전체에 있으면 정보를 놓칠 수 있다고 적는다. High Detail은 검증 손실을 보고, Focused는 검증 손실을 모니터링하지 않는다. 학습 집합과 테스트 집합은 둘 다 있다. 출처: https://docs.cognex.com/deep-learning_332/web/EN/deep-learning/Content/deep-learning-Topics/tools/tool-architectures.htm

도구 이름은 Blue Locate, Blue Read, Red Analyze, Green Classify다. Red Analyze 비지도 모드는 정상 변동을 포함한 양품으로 학습하고, 지도 모드는 결함 영역을 그린다. Green Classify의 Few Sample 모드는 클래스당 이미지가 매우 적을 때를 위한 별도 모드로 문서화되어 있다. 도움말 버전마다 최소 장수가 달라 보이므로, 이 보고서는 “클래스당 1장” 같은 2차 요약을 사실로 단정하지 않는다. 1차 페이지를 이 조사에서 직접 열지는 못했다(지원 사이트가 429를 반환했다). 출처: https://support.cognex.com/docs/deep-learning_410/web/EN/deep-learning/Content/Topics/tools/green-few-shot-mode-parameters.htm

Red Analyze Focused의 Feature Size는 기대 결함 크기(픽셀)다. 작을수록 작은 특징을 보지만 처리 시간이 늘고, 대략 15픽셀 미만은 성능이 나쁜 경우가 많다는 설명은 개요 문서에 있다. 이 조사는 해당 HTML을 429 때문에 직접 저장하지 못했다. 성격은 문서화된 메커니즘으로 두되, 수치의 1차 확인은 미완이다. 출처: https://docs.cognex.com/deep-learning_330/web/EN/deep-learning/Content/deep-learning-Topics/overview/feature-size.htm

Parameter Search는 별도 유틸리티로, 학습·처리 파라미터 조합을 격자 탐색한다. Manual은 조합을 열거하고, Auto는 High Detail 도구에서 검증 손실로 가지치기한다. High Detail은 학습 중 검증 손실이 가장 좋은 체크포인트를 고른다. 문서가 소량 검증 집합 자체에 탐색이 과적합하는 문제를 다룬다는 1차 문장은 확인하지 못했다. 출처: https://docs.cognex.com/deep-learning_320/web/EN/deep-learning/Content/deep-learning-Topics/training-param-search/parameter-search.htm

산업 영상 백본의 장수, ImageNet 대비 이득, 합성 결함의 정량 효과, 미검 보증은 확인한 문서에 없다. SuaKIT은 2019년 Cognex가 인수한 한국 제품이고, High Detail 계열의 전체 뷰 샘플링이 그 계통으로 문서화되어 있다. 인수 보도 자체를 이 조사에서 1차 저장하지는 않았다. 서비스는 교육 과정과 영업 엔지니어가 별도다. 소프트웨어가 하는 일은 도구 연쇄, 샘플러, 검증 분할이고, 조명과 카메라 선정은 제품 문서가 이미지 품질 조건으로 요구한다.

## 3. MVTec HALCON, MERLIC, 이상 탐지

### 사전학습

`read_dl_model` 문서는 HALCON이 분류와 의미론적 분할용 사전학습 신경망을 제공하고, “큰 이미지 데이터셋으로 사전학습되었다”고 적는다. 이상 탐지에는 초기 모델을 제공한다. 모델 파일은 `$HALCONROOT/dl/`에 있다. 확인한 이름에는 `pretrained_dl_classifier_compact.hdl`, `enhanced`, ResNet-18, ResNet-50, MobileNetV2, MobileNetV4 small/medium/large, `pretrained_dl_segmentation_compact.hdl`, `enhanced`, 검출용 `pretrained_dl_detection_rectangle1_*`, `rectangle2_*`, `initial_dl_anomaly_medium.hdl`, `initial_dl_anomaly_large.hdl`, `pretrained_dl_anomaly_global_context.hdl`, Deep OCR 검출·인식 모델이 있다. 분류기는 보통 `real` 영상을 기대한다. 출처: https://www.mvtec.com/doc/halcon/2611/en/read_dl_model.html

지식 베이스는 더 구체적으로 “산업 용도에 최적화되었고 수십만 장의 예제 영상으로 학습되었다”고 적는다. ImageNet 대비 이득 수치는 없다. 데이터 구성, 라이선스 고지(어떤 공개 데이터셋인지)는 이 문장에 없다. 상용 사용은 HALCON 상용 라이선스 범위의 문제이고, 가중치를 퍼미시브 오픈소스로 분리해 쓸 수 있다는 문장은 없다. 출처: https://www.mvtec.com/knowledge-base/technologies/deep-learning/workflow

HALCON 25.11 릴리스 노트는 두 가지를 추가한다. Continual Learning – Classification은 클래스당 적은 수의 영상으로 모델을 만들고, 클래스를 더하거나 고칠 때 치명적 망각을 피한다고 적는다. 기반은 “산업 시나리오에 최적화된 MVTec 사전학습 모델”이다. 장수와 ImageNet 대비 수치는 없다. Deep OCR 인식 모델은 “MVTec이 산업 영상 데이터로 사전학습”했고, 임베디드에서 최대 50배 빠른 추론을 말하며 정확도 저하가 없다고 한다. 50배는 속도 주장이다. MobileNetV4도 “MVTec이 사전학습”했다고 적는다. 출처: https://www.mvtec.com/products/halcon/documentation/release-notes-2511-0

### 이상 탐지와 Global Context

지식 베이스는 이상 탐지가 결함 라벨 없이 무결함 영상만으로 학습하고, 학습 영상 수가 적으며, 학습과 프로토타입이 초에서 분 단위라고 적는다. 정확한 최소 장수는 이 페이지에 없다. Global Context Anomaly Detection은 영상 전체의 논리적 내용을 보아, 빠진 부품, 변형, 잘못된 위치를 찾는다. 출처: https://www.mvtec.com/knowledge-base/technologies/deep-learning/methods/anomaly-detection

HALCON 22.05 릴리스 노트는 이 기능을 구조적 이상(스크래치, 오염)과 논리적 이상(없는 물체)을 함께 찾는 추가 방법으로 적는다. 연산자로 `normalize_dl_gc_anomaly_features`, `normalize_dl_gc_anomaly_scores`가 있다. 출처: https://www.mvtec.com/products/halcon/documentation/release-notes-2205-0

같은 저자군(Bergmann, Batzner, Fauser, Sattlegger, Steger, MVTec)의 논문 “Beyond Dents and Scratches”는 지역 분기와 전역 분기를 둔 알고리즘을 제안하고, 논리적 제약이 깨진 이상을 담은 산업 검사 데이터셋을 기여한다. 논문 PDF는 Springer 페이월 때문에 이 조사에서 전문을 저장하지 못했다. 초록은 Semantic Scholar에 있다. 성격은 문서화된 메커니즘(논문)과 제품 기능(HALCON)이 같은 조직에서 연결된다는 추론이다. 제품 가중치가 논문 구현과 같은지는 확인하지 못했다. 출처: https://www.semanticscholar.org/paper/Beyond-Dents-and-Scratches%3A-Logical-Constraints-in-Bergmann-Batzner/e26851c89afcfb1a0fe00292590c9f6e830c4ec0 , https://doi.org/10.1007/s11263-022-01578-9

공개 벤치마크 MVTec AD, AD 2(8개 시나리오, 8,000장 이상의 고해상도 영상), 3D-AD는 평가 데이터셋이다. HALCON 사전학습 데이터와 같다고 적혀 있지 않다. 출처: https://www.mvtec.com/knowledge-base/technologies/deep-learning/methods/anomaly-detection

### 라벨, 배포, 서비스

Deep Learning Tool은 검출, 분류, 분할 라벨을 만들고 HALCON으로 넘긴다. 워크플로는 “응용과 같은 조건에서 촬영”하고 “모든 물체를 일관되게 라벨한 뒤 품질을 검토”하라고 적는다. 출처: https://www.mvtec.com/knowledge-base/technologies/deep-learning/workflow

MERLIC은 프로그래머가 아닌 사용자도 딥러닝 결함 검출 도구를 쓰게 한다고 적는다. 서비스 메뉴에는 Free Application Evaluation, Feasibility Study, Your Project, MVTec Academy가 있다. 소프트웨어와 유료 타당성 조사가 분리되어 있다. 미검 보증 문장은 확인하지 못했다. 출처: https://www.mvtec.com/knowledge-base/technologies/deep-learning/methods/anomaly-detection

## 4. Keyence VS 시리즈

VS 시리즈는 스마트 카메라다. 공식 페이지는 광학 줌으로 클릭 한 번에 영상을 만들고, AI 도구와 규칙 도구를 같은 영상에 쓴다고 적는다. 두 기술로 “자체 KEYENCE 알고리즘의 25메가픽셀 고정밀 AI 검사”와 운영 효율을 말한다. 사전학습 장수, ImageNet 대비 이득, 탐색 절차, 합성 결함, 미검 보증은 이 페이지에 없다. 25메가픽셀은 센서 해상도 주장이며, 타일링 알고리즘의 설명이 아니다. 출처: https://www.keyence.com/products/vision/vision-sys/vs/

AI 설정 지원 페이지는 Segmentation, Detection, Classification의 기본 설정 영상, 추가 학습, 영상 저장으로 추가 학습 영상을 모으는 절차를 안내한다. 가이드북은 다운로드로만 제공되어 본문을 확인하지 못했다. 출처: https://www.keyence.com/support/user/vision/vs/ai_setting/

추론: Keyence의 공개된 차별점은 모델 구조보다 조명·줌·규칙 도구와 AI를 한 장치에서 맞추고, 운전 중 영상을 모아 추가 학습하는 루프다. “수십 장” 같은 수치는 카탈로그 2차 요약에만 보여 여기서는 사실로 쓰지 않는다.

## 5. Zebra Aurora Vision (구 Adaptive Vision)

공식 가이드는 이상 탐지, 특징 검출(분할), 물체 분류, 물체 위치, 문자 인식을 사용자 학습 영상으로 만든다고 적는다. 이상 탐지는 무결함 샘플만으로 정상 외형을 배우고, 불량 샘플을 조금 더하면 허용 변동의 임계를 잡기 쉽다고 한다. 출력은 정상/불량, 점수, 히트맵이다. 산업 백본 장수와 ImageNet 대비 이득은 없다. 출처: https://docs.adaptive-vision.com/5.5/studio/machine_vision_guide/DeepLearning.html

학습 편집기 문서는 이상 점수의 T1(양품 최대 점수)과 T2(불량 최소 점수)를 계산하고, 그 사이를 “Low quality”로 둔다. 이 구간의 결과는 불확실하다고 적는다. 이것은 문서화된 배포 가드다. 학습 중단은 반복 수, 시간, 개선 없는 반복, 검증 정확도로 걸 수 있고, 손실이 더 좋아져도 과적합이 시작됐을 수 있다고 경고한다. 증강과 전처리는 응용별로 고른다. Detect Features의 Patch Size는 특징 지름보다 크고 영상 전체보다 작은 창이다. Detect Anomalies 1의 Feature Size는 그 크기보다 작은, 학습에 없던 패턴을 걸러낸다고 적는다. 고해상도 타일링 절차와 합성 결함, 자동 NAS는 이 페이지에 없다. 권장 장수는 “여러 장” 수준이지 고정 숫자가 아니다. 출처: https://docs.adaptive-vision.com/deep_learning/user_interface/DeepLearningTraining.html , https://docs.adaptive-vision.com/5.5/studio/machine_vision_guide/DeepLearning.html

## 6. Landing AI (LandingLens, 도메인 LVM)

LandingLens 제품 페이지는 노코드 학습, 라벨 북으로 클래스 정의를 맞추기, 잘못 라벨된 영상을 자동 검출, 여러 사람이 합의하며 라벨하기, 배포 환경의 새 데이터로 재학습하는 연속 학습을 적는다. 소량 데이터에서 데이터 중심 AI가 도움이 된다고 하나, 장수와 이득 수치는 없다. 출처: https://landing.ai/landinglens

Visual Prompting 문서는 영상의 작은 영역만 라벨하고, 클래스는 두 개 이상이며, 예측을 보고 라벨을 고친 뒤 다시 실행하라고 적는다. LandingEdge와 Docker에는 배포하지 못한다고 적는다. “1장에서 20장”은 이 조사에서 연 페이지의 본문 문장으로 확인하지 못했다. 색인은 “작은 영역을 정확히 라벨하라”이다. 출처: https://landinglens.docs.landing.ai/visual-prompting

도메인 LVM은 Andrew Ng의 The Batch 글이 1차 설명에 가깝다. 인터넷 사진과 다른 산업 영상(병리, 반도체 웨이퍼, 같은 조명 아래의 부품)에서는 일반 LVM이 약한 특징을 배운다. Landing AI 실험(Mark Sabini, Abdelhamid Bouzid, Bastian Renjifo)에서 도메인 LVM은 약 10만 장의 비라벨 영상으로 만들 수 있고, 더 많으면 더 좋을 수 있다. 소량 라벨로 지도 학습할 때 일반 LVM 대비 약 10%에서 30%의 라벨만으로 비슷한 성능을 냈다고 적는다. 36%에서 52% 오류 감소는 이 글의 본문에 없고, 2차 요약에만 보여 여기서는 쓰지 않는다. 10만 장은 고객 비라벨 아카이브이지, 누구나 받는 가중치가 아니다. 상용 재배포 라이선스는 적혀 있지 않다. 출처: https://www.deeplearning.ai/the-batch/making-large-vision-models-work-for-business/

## 7. 한국 업체

### 세이지 (SAIGE VISION)

기능으로 분류, 검출(박스), 분할, OCR, 정상 영상만 쓰는 이미지 이상 탐지, 결함 생성, 저품질 영상 개선을 적는다. 라벨 도구로 Auto Label, Quick Label, Label Tag를 든다. MLOps로 모니터링, 데이터 수집, 배포, 버전 관리를 적는다. “경쟁사 대비 1.25배 높은 결함 검출 정확도”는 조건 없는 마케팅이다. 도메인 맞춤 알고리즘으로 정확도와 속도를 최적화한다고 하나, 데이터 규모와 ImageNet 대비 수치는 없다. 연구 페이지는 있으나 이 조사에서 논문 PDF의 실험 수치를 대조하지 못했다. 출처: https://saige.ai/en/solution/saige-vision/

### 라온피플 NAVI AI Pro

제품 페이지는 학습 전 이상치와 불균형 필터, 생성형 AI Advisor, 3클릭 재학습, 공정별 모델(MERCURY 양불·분류, MARS 비정형 영역, VENUS 물체 검출, 문장이 잘린 추가 모델)을 적는다. Auto Param은 5분 안에 하이퍼파라미터를 정한다고 한다. 무엇을 탐색하는지는 없다. FAQ는 클래스당 10장으로 시작할 수 있으나 안정적 성능을 위해 약 100장을 권한다고 적는다. PCB 사례의 미검률 0.001%는 조건이 없어 마케팅이다. CPU 추론 1ms 미만, 학습은 GPU 필요. 산업 백본 장수와 합성 결함의 정량 효과는 없다. 출처: https://laonpeople.com/en/navi-ai-pro-2/

### 삼성SDS Nexplant Visual Insight

공장 영상용 분석 플랫폼으로, 불량 추출 정확도 평균 98%, 불량 유출 330ppm 이하를 마케팅 수치로 적는다. 측정 데이터와 결함 정의는 없다. 문서화된 기능은 Visual Search, Auto Tagging, 영상 정제, 데이터셋 구성, 수집 데이터에 맞는 모델 추천과 학습 모델 비교, Collect-Clean-Train-Deploy-Detect/Classify-Review 순환이다. 표면 검사는 고해상도 영상의 실시간 분석을 말하나 타일 알고리즘은 없다. 학습 서버 예시는 GPU V100 두 장, 메모리 128GB다. 출처: https://www.samsungsds.com/en/deeplearning/nexplant-visual-insight.html

### LG, SK, 딥노이드, 마키나락스, VAZIL

LG와 SK가 자체 검사 모델의 사전학습 규모나 소량 학습 절차를 공개한 1차 문서는 이 조사에서 찾지 못했다. 뉴로클은 두 회사를 고객으로 적는다. 출처: https://www.neuro-cle.com/en/product/neuro-t

딥노이드의 산업 제품명은 DEEP:FACTORY로 검색되나, 공개 페이지에서 여덟 질문의 메커니즘을 확인하지 못했다. 의료 제품 DEEP:NEURO와 혼동하면 안 된다. 마키나락스 영문 홈은 산업 검사 모델의 학습 절차를 적지 않았다. VAZIL은 회사 소개 수준의 2차 자료만 있어, 비전 검사 소프트웨어의 메커니즘을 사실로 쓰지 않는다.

## 8. 그 밖의 중요 업체

### Elementary

비전 시스템(조명, 카메라, 컨트롤러)과 QualityOS, VisionStream을 함께 판다. VisionStream은 라인의 실제 부품을 보고 60초 안에 “양품”을 배우며, 라벨과 비전 전문가가 필요 없다고 한다. 최대 99.9% 정확도, 분당 1,000개, 기존 AI 대비 배포 80배, 연간 10억 개 이상 검사는 조건 없는 마케팅이다. 문서화된 흐름은 라이브 캡처, 에지에서 모델 생성, 클라우드 추적이다. 합성 결함이 아니라 생산 영상을 쓴다고 명시한다. 소프트웨어와 광학 납품이 분리되지 않는다. 출처: https://www.elementaryml.com/

### Instrumental

전자 제조의 영상·시험·공정 신호를 시리얼 번호로 잇는다. Discover AI는 결함 예시 없이 이상 영역을 순위화하고, 피드백으로 학습한다고 제품 설명이 요약된다. 지원 문서가 고객 로그인 뒤에 있어, 장수와 알고리즘은 확인하지 못했다. 공개 요약의 “5대에서 30대”는 2차 검색 요약이라 사실로 단정하지 않는다. 추론: 차별점은 모델보다 유닛 단위 추적과 사람 피드백 루프다. 제품 페이지는 403이라 직접 저장하지 못했다.

### Robovision Indurion

플랫폼 문서는 2D/3D 라벨, 주석자 간 차이를 분석해 하나의 정답을 고정하고 불변 학습 데이터셋에 잠그는 절차를 적는다. 사전학습 모델에서 시작하거나 처음부터 만들 수 있다. 사용자가 허용 불확실성을 정하면 클래스별 신뢰 임계를 만들고, 저신뢰 샘플을 다음 라벨 라운드로 보낸다. 현장에 배포된 에이전트도 이상치와 저신뢰 샘플을 되돌린다. 한 번도 못 본 결함은 몇 장의 예시로 라벨해야 인식한다고 적는다. “몇 장”의 숫자는 없다. 고객 데이터로 다른 고객 모델을 학습하지 않는다고 적는다. 산업 백본 장수와 합성 결함 효과는 없다. 출처: https://robovision.ai/platform/how-it-works

### Mech-Mind

3D 비전과 로봇 피킹이 중심이다. 2D 미세 결함 검사의 학습 절차를 이 조사에서 1차 확인하지 못했다. 여기서는 깊이 다루지 않는다.

Roboflow는 일반 비전 학습·배포 도구에 가깝고, 제조 전용 백본이나 미검 보증을 공개 주장하지 않아 제외했다. Voxel51은 데이터 도구이지 검사 벤더가 아니다.

## 9. 여덟 질문의 가로 비교

숫자가 없으면 “없음”이다. 성격은 그 칸에서 가장 강한 근거의 종류다.

| 질문 | 공개된 메커니즘 | 숫자 | 성격 |
| --- | --- | --- | --- |
| 산업 영상 사전학습 | MVTec: 수십만 예제 영상, 25.11 OCR·MobileNetV4·연속학습은 산업 시나리오 사전학습이라고 명시. Landing AI: 고객 도메인 비라벨 약 10만 장으로 LVM, 라벨은 일반 LVM의 10–30%. | MVTec ImageNet 대비 이득 없음. 뉴로클·Cognex·Keyence·Zebra·세이지·라온피플 장수 없음 | MVTec·Landing은 문서. 나머지는 없음 |
| 소량 학습 | 이상 탐지는 양품만(MVTec, Zebra, 세이지, 뉴로클 비지도). MVTec 연속학습은 클래스당 적은 수. Cognex Green Few Sample은 별도 모드. 라온피플은 10장 시작, 100장 권장. Landing Visual Prompting은 작은 영역 라벨 후 반복 | “5–20장으로 검출 성공”의 조건 있는 1차 수치 없음 | 문서와 마케팅이 섞임 |
| 고해상도·작은 결함 | Cognex: Feature Size 샘플러와 전체 뷰 High Detail. Zebra: Patch Size, Feature Size. Keyence: 25MP 센서와 광학 줌. 뉴로클·세이지는 미세 결함 사례 문장 | 타일 크기, 겹침, 최소 결함 픽셀의 재현 절차는 확인한 1차 문서에 없음 | Cognex·Zebra는 문서. 나머지는 마케팅 또는 하드웨어 |
| 자동 탐색 | 뉴로클 특허: 사전 등록 조합, 교차검증, 속도·환경 조건, 재현율·정밀도·정확도로 1개 선택. Cognex Parameter Search: 격자 또는 High Detail 검증 손실. 라온피플 Auto Param 5분. 삼성SDS 모델 추천 | 뉴로클 탐색 시간 없음. 소량 검증 과적합 가드는 특허와 Cognex 확인 문서에 없음 | 특허·도움말은 문서. 5분은 마케팅에 가깝다 |
| 합성 결함 | 뉴로클 GAN, 세이지 Defect Generation이 제품 기능. Elementary는 생산 영상을 쓰고 연출 결함을 쓰지 않는다고 명시 | 재현율 이득 수치 없음 | 기능 존재는 문서, 효과는 마케팅 |
| 라벨 품질 | Landing 라벨 북·오라벨 검출·합의. Robovision 정답 잠금과 주석자 차이. MVTec은 일관 라벨 후 검토. 뉴로클·세이지·라온피플·삼성SDS는 자동 라벨을 기능으로 적음 | 불일치율 감소 수치 없음 | 절차가 있는 곳은 문서, 버튼 이름은 마케팅 |
| 배포 가드 | Zebra T1–T2 불확실 구간. Robovision 클래스별 신뢰 임계와 저신뢰 회수. Landing·삼성SDS·뉴로클 Engine은 재학습 루프를 말함 | 미검 보증은 없음. 라온피플 0.001%, 삼성SDS 330ppm, Elementary 99.9%는 조건 없는 마케팅 | 임계 설계만 문서 |
| 서비스와 광학 | Keyence·Elementary는 카메라·조명을 제품으로 판다. MVTec은 무료 응용 평가와 유료 타당성 조사. 뉴로클은 하드웨어 파트너. Cognex는 교육과 현장 지원이 별도 상품 | 인건비가 정확도에 기여하는 비율 없음 | 서비스 존재는 문서, 기여분은 추론 |

## 10. 품질 차이를 가장 그럴듯하게 설명하는 열 가지

순위는 라벨 사진 50장에서 300장, 고해상도, 작은 결함이라는 modu-vision의 측정된 약점에 대한 기대 효과다. 효과 크기의 숫자는 만들지 않았다. 재현은 퍼미시브 라이선스(Apache-2.0, MIT, BSD)만 적는다. HALCON, Cognex, 뉴로클 가중치와 코드는 재배포할 수 없다.

1. **정상 사진만 쓰는 이상 탐지를 기본 경로로 둔다.** 결함 사진이 50장 미만이면 검출·분할은 클래스당 예시가 부족하다. MVTec, Zebra, 세이지, 뉴로클이 이 경로를 제품의 한 축으로 둔다. 재현: PatchCore, PaDiM은 이미 퍼미시브 구현이 있다(anomalib는 Apache-2.0). 작업량은 평가 분할과 임계 UI다. 수 일에서 2주. 효과는 결함이 “정상에서의 이탈”일 때로 제한된다. 빠진 부품 같은 논리 이상은 전역 분기가 더 필요하다.

2. **촬영을 고정한다.** Keyence와 Elementary는 줌, 조명, 카메라를 모델과 같이 판다. MVTec 워크플로는 응용과 같은 조건으로 찍으라고 한다. 같은 50장이라도 조명과 위치가 흔들리면 일반 백본의 미세 결함 신호가 배경 변화에 묻힌다. 재현: 소프트웨어만으로는 안 된다. 작업은 촬영 규격(거리, 노출, 조명 각도, 지그)을 제품 절차로 넣는 것이다. 광학 구매는 라이선스 문제가 아니다. 문서와 캡처 체크리스트는 1주, 현장 실험은 고객 장비가 있어야 한다.

3. **고해상도를 패치로 나눈다.** Cognex Feature Size와 Zebra Patch Size는 작은 결함을 네트워크 입력 스케일에 맞추는 문서화된 메커니즘이다. 일반 검출기가 고해상도를 한 번에 640픽셀 전후로 줄이면 작은 결함은 픽셀 이하가 된다. 재현: 겹치는 타일 추론과 박스 병합은 자체 코드로 가능하다. SAHI류 구현은 AGPL이 있으니 그 코드를 복사하지 않고, 슬라이딩 윈도우와 NMS를 직접 작성한다. 2주에서 4주. 타일 크기와 겹침은 고객 영상으로 정해야 하며, 정답 숫자를 이 보고서에서 줄 수 없다.

4. **관심 영역과 규칙 도구를 딥러닝 앞에 둔다.** Cognex는 Blue Locate로 자세를 잡고 Red Analyze를 건다. Keyence는 규칙 도구와 AI를 같은 영상에 쓴다. 검사 영역이 줄어들면 50장의 라벨이 그 영역에 집중된다. 재현: 기존 고전 비전(퍼미시브 OpenCV, Apache-2.0)으로 위치 보정 후 모델을 돌린다. 1주에서 3주. 위치 보정이 흔들리면 이득이 없다.

5. **라벨 정의서와 검토를 모델 학습보다 앞에 둔다.** Landing 라벨 북, Robovision의 정답 잠금, MVTec의 일관 라벨 검토가 같은 말을 한다. 50장에서 경계가 흔들리면 분할은 구조적으로 상한이 낮다. 재현: 클래스 정의, 예시 양품·불량, 두 사람 라벨 비교를 제품 흐름에 넣는다. 모델 코드는 필요 없다. 1주에서 2주.

6. **불확실 구간을 만들고 사람에게 넘긴다.** Zebra의 T1–T2, Robovision의 클래스별 신뢰 임계는 미검을 소프트웨어 보증 대신 운영 절차로 바꾼다. 상용 제품도 미검 보증을 조건과 함께 공개하지 않는다. 재현: 점수 히스토그램과 보류 큐는 자체 코드다. 3일에서 2주. 임계는 고객 검증 집합으로만 정한다.

7. **양품이 많으면 패치 분포 모델을 쓰고, 결함 클래스가 필요하면 그다음에 검출을 쓴다.** 50장 검출의 약함은 아키텍처 이름보다 과제 선택에 가깝다. 재현은 1번과 같다. 작업은 기본 과제 추천 규칙이다. 수 일.

8. **증강은 기하·조명에 한정하고, 합성 결함은 평가로만 다룬다.** 뉴로클과 세이지는 GAN 결함 생성을 기능으로 판다. 이득 수치는 없다. Elementary는 연출 결함 대신 생산 영상을 강조한다. 재현: Albumentations는 MIT다. 기하 증강은 1주. 결함 붙여넣기는 자체 구현이 가능하나, 검증 집합에 합성 영상을 넣으면 점수가 낙관적으로 변한다. 합성은 학습에만 쓰고 평가는 실제 결함만 쓰는 분리가 먼저다. 2주에서 4주. 효과는 미검증이다.

9. **소량 검증 집합으로 아키텍처를 고르지 않는다.** 뉴로클 특허의 탐색은 미리 검증된 조합을 쓰고, 사용자 데이터에서는 상위 비율만 다시 학습한다. 50장에서 검증이 10장이면, 그 10장에 맞춘 탐색은 테스트 점수를 속인다. Cognex High Detail은 검증 손실로 체크포인트를 고르지만, 탐색 횟수가 늘면 같은 문제가 생긴다. 재현: 고정된 소수 레시피(입력 크기, 에폭, 증강)만 제공하고, 선택 지표는 한 번만 본다. 자동 NAS를 넣지 않는 편이 맞다. 작업량은 레시피 정리 수 일. 퍼미시브 탐색 라이브러리를 붙여도 데이터 규모가 받치지 않는다.

10. **도메인 사전학습은 고객 비라벨이 10만 장 근처일 때만 검토한다.** Landing AI는 그 규모와 10–30% 라벨 절감을 실험으로 적는다. MVTec은 수십만 장 산업 예제라고 하나 가중치는 자사 라이선스 안이다. 50장에서 300장만 있는 팀의 기대 효과는 위 아홉 가지보다 낮다. 재현: 퍼미시브 자기지도 학습(예를 들어 DINOv2 계열의 Apache-2.0 구현)으로 고객 비라벨을 미세조정한다. 데이터 수집, GPU, 평가가 수 주에서 수 개월이다. ImageNet 대비 이득은 고객 데이터로 측정하기 전에는 알 수 없다. 공개 산업 가중치를 퍼미시브로 받아 쓸 경로는 이 조사에서 확인하지 못했다.

## 11. 결론

상용 제품이 제조 전용 모델이라서 50장에서도 검출과 분할이 잘 된다는 주장은, 확인한 1차 자료로는 성립하지 않는다. 공개된 사실은 더 구체적이다. 소량에서는 이상 탐지와 과제 축소가 기본이고, 작은 결함은 해상도를 유지하는 샘플러와 광학이 담당하며, 자동 탐색은 사전 등록된 소수 조합이지 무제한 탐색이 아니다. 미세 결함의 고객 인용과 99.9%, 0.001%, 330ppm 같은 문장은 조건이 없어 설계 근거로 쓸 수 없다.

modu-vision이 합법적으로 바로 재현할 수 있는 것은 이상 탐지 기본 경로, 타일 추론, 관심 영역, 라벨 정의와 검토, 불확실 보류, 고정 레시피다. 산업 사전학습 가중치를 벤더처럼 보유하는 일은 고객 비라벨이 쌓인 뒤의 과제다. 뉴로클 Auto Deep Learning의 공개된 실체는 산업 데이터로 학습된 비밀 백본이 아니라, 네트워크 종류·옵티마이저·학습률·증강 조합을 미리 걸러 두고 사용자 조건으로 하나를 고르는 절차다.
