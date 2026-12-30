# 비교 제품 조사 (두 번째 독립 조사) — 2026-12-17

이 문서는 산업용 영상 검사 시장에서 우리 제품과 비교할 만한 제품을 넓게 모으고, 그중 20개 제품을 1차 자료로 깊이 살펴본 결과입니다. 우리 제품과의 기능 대조표, 이전 조사와의 비교, 권고는 별도 문서 [market-benchmark-claude-2026-12-17.md](market-benchmark-claude-2026-12-17.md)에 있습니다.

이 조사는 이전 조사 세 건(`docs/rebuild/competitor-gap-2026-12-12.md`, `docs/research/industrial-vendors.md`, `docs/rebuild/sellability-review-2026-12-13.md`)을 읽지 않은 상태에서 작성하였습니다. 이전 조사와의 대조는 기능 대조표를 완성한 뒤 별도 문서에서만 수행하였습니다.

## 1. 조사 방법과 표기

### 1.1 검색과 열람

- 검색어는 일반 용어만 사용하였습니다(예: "no-code deep learning visual inspection software", "外観検査 AI ツール 比較", "工业视觉 深度学习 平台", "KI Sichtprüfung Software", "딥러닝 비전 검사 소프트웨어"). 우리 제품명, 회사명, 사람, 서버 주소 등 비공개 정보는 검색어·주소·양식 어디에도 넣지 않았습니다.
- 체험판 가입, 업체 문의, 자료 요청 양식 제출은 하지 않았습니다. 따라서 로그인 뒤에만 보이는 문서, 가격 견적, 실제 제품 동작은 확인하지 못했습니다.
- 모든 출처는 **2026-12-17에 열람**하였습니다. 아래 표와 본문에서 날짜를 따로 적지 않은 출처는 모두 이 날짜에 읽은 것입니다. 페이지에 게시일이 있는 경우 게시일을 함께 적었습니다.
- 접속이 거부되거나(403·404·410), 보안 확인 화면이 나와 본문을 읽지 못한 출처는 해당 위치에 "열람 실패"로 적고, 검색 결과 요약이나 제3자 자료로만 보완하였습니다.

### 1.2 근거 표기

| 표기 | 뜻 |
|---|---|
| [문서] | 업체의 공식 기술 문서, 설명서, 릴리스 노트, 사양서, 가격표에 적힌 내용 |
| [시연] | 업체가 게시한 단계별 튜토리얼, 시연 영상 목록, 예제 코드처럼 동작 절차가 구체적으로 공개된 내용(직접 실행하지는 않음) |
| [업체 주장] | 제품 소개 페이지, 보도자료, 영업 자료에만 있고 조건이나 측정 방법이 공개되지 않은 내용 |
| [제3자] | 언론, 비교 사이트, 리뷰 사이트, 학술 자료 등 업체 외부 자료 |
| [확인 못함] | 찾아보았으나 공개 자료에서 확인하지 못함 |

수치(속도, 필요한 사진 장수, 정확도 등)는 별도로 적지 않는 한 업체가 밝힌 값이며, 이 조사에서 재현하지 않았습니다.

### 1.3 우리 제품의 범위(대조 기준)

대조는 이 저장소의 코드와 사용 설명서(`docs/manual/`)에서 실제로 확인한 기능만 기준으로 합니다. 요약은 다음과 같습니다. 세부 근거는 기능 대조표 문서에 있습니다.

- 형태: Ubuntu 22.04 x86_64 서버 한 대에 설치하는 자체 호스팅 팀 서버와 브라우저 화면, MIT 사용권. 화면은 한국어만 제공합니다.
- 과제: 분류, 검출(타일 옵션 포함), 분할, 이상 탐지(PatchCore 및 anomalib 계열), 패치 분류, 회전 박스 검출, 문자 읽기, 사진 복원, 합성 불량 미리보기.
- 라벨링: 박스·회전 박스·마스크·다각형 편집, 유사 영역 찾기, 박스→마스크(SAM 2.1, 관리자 설치 시), 검토된 사진으로 자체 시험한 초안, 학습된 검출 모델의 사전 라벨, 두 사람 독립 라벨과 일치 점수, 불량 정의서, 라벨 우선순위 대기열.
- 운영: 운영 모델 지정 이력과 되돌리기, 순차 자동 합격 관문, 재검 대기열, 변화 감지, 현장 학습, 결정 기록, 보고서, 웹훅·메일 알림, 백업·복원·업그레이드.
- 라인: 라인 키와 추론 API(중복 방지 키), Python SDK, C++ 예제, C# 클라이언트(빌드·실행 미확인), 카메라 수집기(GenICam·RTSP·ONVIF·UVC), PLC 게이트웨이(Modbus TCP, OPC UA, MELSEC MC, LS XGT, EtherNet/IP). 실제 PLC·카메라 연결은 확인되지 않았고 모의 장치로만 시험되었습니다(`docs/STATUS.md`).

## 2. 전체 제품 목록 (100개)

분류: **A** 노코드·로우코드 딥러닝 검사 소프트웨어, **B** 스마트 카메라·센서·일체형 장비, **C** 클라우드·개발 플랫폼, **D** 데이터·라벨링·MLOps, **E** 오픈소스 구성 요소, **F** 업종 특화 업체, **G** 인수·흡수되어 독립 제품이 사라진 경우.

"상태" 열의 **종료**는 서비스가 끝났거나 종료가 공지된 경우, **흡수**는 인수 후 다른 제품에 통합된 경우, **미확인**은 2025–2026년 활동을 공개 자료에서 찾지 못한 경우입니다. 가격은 공개된 경우에만 적었습니다. "깊이"에 ★가 있는 제품은 3장에서 심층 조사하였습니다.

### 2.1 A. 노코드·로우코드 딥러닝 검사 소프트웨어

| # | 제품 | 업체(국가) | 배포 형태 | 주 사용자 | 과제 | 가격·사용권 | 상태 | 출처 | 깊이 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | VisionPro Deep Learning (VPDL) | Cognex (미국) | Windows PC 소프트웨어 + USB 동글 | 비전 엔지니어, 시스템 통합 업체 | 분할·이상(Red), 위치(Blue Locate), 분류(Green), 문자(Blue Read) | 동글 종류로 기능·성능 결정, 가격 비공개 | 판매 중, 4.1.0(2025-08-27) | https://docs.cognex.com/DEEP-LEARNING_311/WEB/EN/DEEP-LEARNING/Content/deep-learning-Topics/what-is-vpdl/deep-learning-for-vision.htm | ★ |
| 2 | OneVision | Cognex (미국) | 클라우드 학습·관리 + In-Sight 장치 추론 | 다공장 제조사 | 분류·검출·분할 등 In-Sight 도구 | 비공개 | 2025-06-09 출시 | https://control.com/news/cognex-launches-onevision-cloud-platform-to-accelerate-ai-powered-machine-vision/ | (1번에 포함) |
| 3 | Deep Learning Tool (DLT) | MVTec (독일) | Windows/Linux 데스크톱 | 비전 엔지니어 | 분류, 검출, 분할, 이상(GC-AD), Deep OCR | 무료판(약 1년), Professional(영구), OEM | 판매 중, 26.10 | https://www.mvtec.com/products/deep-learning-tool/editions | ★ |
| 4 | HALCON | MVTec (독일) | 라이브러리(SDK) + HDevelop | 개발자 | 규칙 기반 + 딥러닝 전 영역 | 개발·런타임 사용권, 비공개 | 판매 중, 26.11(2026-11-18) | https://www.mvtec.com/knowledge-base/news/article/halcon-2611-is-available-now | (3번에 포함) |
| 5 | MERLIC | MVTec (독일) | Windows 노코드 앱 + 런타임 | 공정 엔지니어 | 규칙 도구 + 이상·분류·검출 | 사용권, 45일 체험 | 판매 중, 5.x | https://www.mvtec.com/products/merlic/product-information/deep-learning | (3번에 포함) |
| 6 | Neuro-T / Neuro-R | Neurocle (한국) | Windows 학습 + 다중 추론 런타임 | 공정 엔지니어 | 분류, 검출, 회전 검출, 분할, OCR, 이상 등 11종 | 비공개 | 판매 중, 5.0(2026-10, 보도) | https://www.neuro-cle.com/en/product/neuro-t | ★ |
| 7 | SAIGE VISION | 세이지리서치(한국) | Windows 개발 도구 + DLL SDK | 공정·비전 엔지니어 | 분류, 검출, 분할, 이상, 불량 생성 | GPU 단위 SDK 사용권, 가격 문의 | 판매 중 | https://saige.ai/solution/saige-vision/ | ★ |
| 8 | NAVI AI PRO | 라온피플(한국) | Windows 학습·추론 | 공정 엔지니어 | 분류, 검출, 분할, 비지도(JUPITER), OCR | 비공개 | 판매 중 | https://laonpeople.com/navi-ai-pro | ★ |
| 9 | LandingLens | Landing AI (미국) | 클라우드 학습 + Docker·LandingEdge 추론 | 공정 엔지니어 | 분류, 검출, 분할, 이상 | Free $0(월 1,000 크레딧), Enterprise 견적 | 판매 중(회사 초점은 문서 추출로 이동) | https://landinglens.docs.landing.ai/ | ★ |
| 10 | Geti | Intel (미국) | 자체 설치(Docker, Windows MSIX) | 개발자·데이터 과학자 | 분류, 검출, 인스턴스 분할 (3.0에서 이상·의미 분할 제거) | Apache-2.0 소스 | 공개, 3.x | https://github.com/open-edge-platform/geti | ★ |
| 11 | Aurora Vision Studio + Aurora Deep Learning | Zebra (미국, 원 Adaptive Vision·폴란드) | Windows 데이터 흐름 IDE + 런타임 | 비전 엔지니어 | 분할, 점 위치, 분류, 이상 2종, OCR | 딥러닝 추가 사용권, 비공개 | 판매 중 | https://developer.zebra.com/products/machine-vision/aurora-deep-learning | ★ |
| 12 | Aurora Design Assistant / MIL X | Zebra (원 Matrox·캐나다) | 흐름도 IDE + HMI | 비전 엔지니어 | 규칙 + 딥러닝 분류·검출 | 비공개 | 판매 중 | https://www.zebra.com/content/dam/zebra_dam/en/tech-specs/design-assistant-tech-specs-en-us.pdf | (11번에 포함) |
| 13 | Astrocyte / Sherlock | Teledyne DALSA (캐나다) | Windows 학습 + Sapera·Sherlock 런타임 | 비전 엔지니어 | 이상, 분류, 검출, 분할, 회전 박스 | Sherlock AI 런타임 사용권 | 판매 중, 트레이너 1.53(2026-07-30) | https://www.teledynevisionsolutions.com/products/astrocyte-ai/ | ★ |
| 14 | VisionMaster (VM) | Hikrobot (중국) | Windows 알고리즘 플랫폼 + 스마트 카메라·컨트롤러 | 비전 엔지니어 | 분류, 검출, 분할, OCR, 이상 | 동글 + 기능 팩 | 판매 중, VM5.0 | https://www.rfp.wiki/vendors/hikrobot (제3자) | ★ |
| 15 | SMore ViMo | SmartMore (중국·홍콩) | Cloud(데이터) + Deeplearning(학습) + Studio(배포) | 공정 엔지니어 | 분류, 검출, 분할, 이상 | 무료 체험, 가격 비공개 | 판매 중 | https://global.smartmore.com/smore-vimo.html | ★ |
| 16 | AIDI | 아추(Aqrose, 중국) | Windows 노코드 + Ebox 임베디드 | 공정 엔지니어 | 8개 AI 기능(분할, 분류, 검출 등) | 비공개 | 판매 중 | https://pitchhub.36kr.com/project/1679804514161409 | |
| 17 | SciDeepVision / Smart3 | OPT (중국) | Windows | 비전 엔지니어 | 2D·3D 규칙 + 딥러닝 | 비공개 | 판매 중 | https://www.automate.org/vision/news/opt-smart3-vision-software-integrating-2d-3d-vision-and-deep-learning-algorithms | |
| 18 | Mech-DLK | Mech-Mind (중국) | Windows 로컬 학습 | 로봇·비전 엔지니어 | 결함 분할, 분류, 인스턴스 분할 | 비공개 | 판매 중 | https://www.mech-mind.com/products/mech-dlk-deep-learning-software.html | |
| 19 | Maddox AI | Maddox AI (독일) | 소프트웨어 또는 턴키 | 품질 관리자 | 분할, 이상 | 1단계 무료(성과 지표 충족 시 유료), 이후 연간 SaaS | 판매 중 | https://www.maddox.ai | ★ |
| 20 | AI.SEE | elunic (독일) | Control(소프트웨어) + Lens(카메라·조명) + Edge | 품질 관리자 | 표면·용접 | 약 2만–3만 유로(제3자 추정) | 판매 중 | https://www.ki-syndikat.de/tools/elunic-aisee/ | |
| 21 | Neuralyze | Senswork (독일) | 소프트웨어 | 비전 엔지니어 | 품질 검사 | 비공개 | 판매 중 | https://www.automate.org/ai/news/senswork-releases-neuralyze-vision-ai-software-for-industrial-quality-assurance/anc | |
| 22 | 36ZERO Vision | 36ZERO Vision (독일) | 클라우드·엣지, Siemens Xcelerator 판매 | 공정 엔지니어 | 결함 검출 | Professional €6,900.34/년, 3개월 체험 | 판매 중 | https://www.siemens.com/de-de/products/36zero-vision-professional-license/ | |
| 23 | Averroes.ai | Averroes (미국) | 노코드 플랫폼 | 반도체·전자 | 결함 분류 | 비공개 | 판매 중 | https://averroes.ai/ | |
| 24 | LIVIS | Lincode (인도·미국) | 엣지 + 플랫폼 | 제조사 | 결함 검출 | 비공개 | 판매 중 | https://www.ki-syndikat.de/tools/kategorie/qualitaetspruefung/ | |
| 25 | DeepInspect | SwitchOn (인도·미국) | 엣지 | 제조사 | 결함 검출 | 비공개 | 판매 중 | https://builders.intel.com/ecosystem-engagement/solution-hub/edge-ai-catalog/partner-spotlight/deepinspect-154 | |
| 26 | NeuroForge / Inspectra | Mindtrace (영국) | 플랫폼 | 정밀 가공 | 결함 검출 | 비공개 | 판매 중 | https://www.automate.org/ai/news/mindtrace-ai-launches-two-industrial-ai-applications-that-transform-automated-inspection-in-precision-manufacturing/anc | |
| 27 | Matroid | Matroid (미국) | 노코드 검출기 스튜디오 | 제조·보안 | 검출 | 비공개 | 판매 중 | https://www.matroid.com/computer-vision-for-zero-defect-manufacturing/ | |
| 28 | Cogniac | Cogniac (미국) | 노코드 플랫폼 | 제조·물류 | 검출, 분류 | 비공개 | 미확인(2022 이후 활동 자료 적음) | https://blogs.nvidia.com/blog/2022/01/07/startups-ai-gains-traction-for-industrial-inspection | |
| 29 | Deep Inspection / RPipe-Image | Rist(교세라커뮤니케이션시스템 자회사, 일본) | 학습 PC + 런타임 패키지 | 제조사 | 이상, 분류 | 판정당 1엔부터, 3개월 무료 PoC | 판매 중 | https://monoist.itmedia.co.jp/mn/articles/2304/11/news068.html | |
| 30 | MENOU-TE / IN / RN | MENOU (일본) | 노코드 개발 + 도입 서비스 + 라인 런타임 | 공정 엔지니어 | 결함 검출(칠하기 교시) | 무료 체험 | 판매 중 | https://aismiley.co.jp/ai_news/free-trial-image-development-platform-2/ | |
| 31 | Gemini eye | アプライド(Applied, 일본) | Windows 오프라인 | 제조사 | 비지도 이상 | 비공개 | 판매 중 | https://aismiley.co.jp/category_page/visual-inspection/ | |
| 32 | Roxy AI | Roxy (일본) | 소프트웨어 | 제조사 | 결함 검출 | 1개월 무료 | 판매 중 | https://aismiley.co.jp/category_page/visual-inspection/ | |
| 33 | Adacotech | Adacotech (일본) | CPU 소프트웨어 | 제조사 | 이상 | 비공개 | 판매 중 | https://aismiley.co.jp/category_page/visual-inspection/ | |
| 34 | AI Visual Inspection | NEC (일본) | 소프트웨어·서비스 | 대형 제조사 | 단일 클래스 분류(이상) | 비공개 | 2017-06-21부터 판매 | https://jpn.nec.com/manufacture/monozukuri/iot/solution/AI_Visual_Inspection.html | |
| 35 | Preferred Networks Visual Inspection | PFN (일본) | 학습 지원 SW + CPU 이상 판정 SW, 파트너 사용권 | 장비 업체 | 이상, 분류 | 파트너 사용권(2018-12~) | 판매 중으로 보임(종료 공지 없음) | https://pvi.preferred-networks.jp/en/features.html | |
| 36 | Dataguess Inspector | Dataguess (국가 미확인) | 엣지(Luxonis OAK4S 카메라) | 제조사 | 결함 검출 | 비공개 | 판매 중 | https://discuss.luxonis.com/d/6585-dataguess-luxonis-oak-4-s-for-automated-quality-control | |
| 37 | FactoryTalk Analytics VisionAI | Rockwell Automation (미국) | 클라우드 학습(FactoryTalk Hub) + 엣지 추론 | Rockwell 고객사 | 이상, 분류, 존재, OCR | 비공개 | 2024-11 출시, 2026-07-09 VisionStream·VisionLink 추가 | https://www.rockwellautomation.com/en-ie/company/news/press-releases/factorytalk-visionai-adds-ai-inspection-tools.html | ★(Elementary와 함께) |
| 38 | Maximo Visual Inspection (MVI) | IBM (미국) | MAS 서버 학습 + MVI Edge 컨테이너 + iOS 앱 | 설비·품질 조직 | 분류, 검출, 행동 검출, 이상 최적 검출 | MAS 사용권, 비공개 | 판매 중 | https://www.ibm.com/products/maximo/visual-inspection | ★ |
| 39 | 工业视觉智能平台 | Baidu (중국) | 클라우드·사설 배포 | 대형 제조사 | 결함 검출 | 비공개 | 판매 중(2020 개편) | https://www.statista.com/statistics/1258102/china-market-share-of-ai-inspection-companies/ | |
| 40 | 盘古 CV / ModelArts 质检 | Huawei (중국) | 클라우드·사설 | 대형 제조사 | 다결함 단일 모델 | 비공개 | 판매 중 | https://e.huawei.com/cn/industries/manufacturing/production-and-supply/ai-quality-inspection | |
| 41 | PAI 工业质检 방안 | Alibaba Cloud (중국) | 클라우드 | 개발자 | 결함 검출 | 사용량 과금 | 판매 중(구 ET 工业大脑 '见远'은 2018 자료뿐) | https://help.aliyun.com/en/pai/use-cases/industrial-testing-solution | |
| 42 | AInnoGC / 奇智孔明 | AInnovation(创新奇智, 중국) | 플랫폼 + 산업 LLM | 대형 제조사 | 품질 검사 | 비공개 | 판매 중 | https://news.ycwb.com/ikimvkotil/content_54087787.htm | |
| 43 | 비전 검사 솔루션 | LG CNS (한국) | 구축형 | 계열사 | 결함 검출 | 비공개 | 2017 계열사 상용화 | https://www.etnews.com/20200818000160 | |
| 44 | 프롬튼팩 인스펙션 | 코오롱베니트 + Neurocle (한국) | 사전 패키지 | 중견·중소 제조사 | Neurocle 기반 검사 | 비공개 | 2026-04 출시 | https://v.daum.net/v/20260427153504546 | |
| 45 | Superb Platform / ZERO | Superb AI (한국) | 클라우드·사설·VPC·폐쇄망·엣지 | 데이터 팀 | 라벨링, 학습, 영상 기반 모델 | 맞춤 가격 | 판매 중 | https://superb-ai.com/solutions/manufacturing | ★ |
| 46 | Runway | MakinaRocks (한국) | 기업용 MLOps(폐쇄망 사례) | 데이터 팀 | 범용 MLOps + 라벨링 | 비공개 | 판매 중 | https://www.makinarocks.ai/en/use_case_cat/ai-platform/ | |
| 47 | Kitov.ai | Kitov (이스라엘) | 로봇 + 3D + CAD 기반 계획 | 조립 품질 | 다중 센서 검사 | 비공개 | 2.9(2025-07) | https://www.automation.com/article/kitov-ai-version-2-9-automated-inspection | |
| 48 | ReliVision / ReliTrainer | Relimetrics (미국·독일) | 소프트웨어 | 제조사 | 결함 검사 | 비공개 | 미확인(세부 자료 없음) | https://www.cbinsights.com/company/relimetrics/alternatives-competitors | |
| 49 | VIA | Neurala (미국) | 소프트웨어 | 제조사 | 이상, 분류 | 비공개 | 미확인(2025–2026 활동 자료 없음) | https://www.businesswire.com/news/home/20200611005138/en/ | |
| 50 | Deevio | Deevio (독일) | 플랫폼 | 제조사 | 표면 검사 | 비공개 | 미확인 | https://nordic9.com/companies/deevio/ | |
| 51 | Instrumental | Instrumental (미국) | 클라우드 데이터 플랫폼(전자 조립) | 전자 제조 | 이상, 근본 원인 분석 | 비공개, Siemens 재판매 | 판매 중, Siemens Xcelerator 협력사(인수 아님) | https://www.siemens.com/en-gb/ecosystem/instrumental/ | |
| 52 | EagleEye | Qualitas Technologies (인도) | 소프트웨어 + 시스템 | 제조사 | 결함 검출 | 비공개 | 판매 중으로 보임 | https://www.ki-syndikat.de/tools/kategorie/qualitaetspruefung/ | |

### 2.2 B. 스마트 카메라·센서·일체형 장비

| # | 제품 | 업체(국가) | 배포 형태 | 주 사용자 | 과제 | 가격·사용권 | 상태 | 출처 | 깊이 |
|---|---|---|---|---|---|---|---|---|---|
| 53 | VS / VS-G 시리즈 | Keyence (일본) | AI 스마트 카메라 + PC 설정 SW, VS-G 컨트롤러 | 라인 엔지니어 | 불량 학습 AI, 양품 학습 AI, 분할·검출·분류, 규칙 도구 | 비공개(직판) | 판매 중 | https://www.keyence.com/products/vision/vision-sys/vs/index_pr.jsp | ★ |
| 54 | FH 시리즈 (AI Fine Matching 등) | Omron (일본) | 비전 컨트롤러 + 사용권 추가 | 라인 엔지니어 | 양품 학습 이상, 흠집 필터 | 컨트롤러 추가 사용권 | 판매 중 | https://www.ia.omron.com/products/family/3210/feature.html | ★(얕음) |
| 55 | In-Sight 2800 / 3800 / L38 | Cognex (미국) | 스마트 카메라(엣지 학습) | 라인 엔지니어 | 분류(ViDi EL), 3D+AI(L38) | 비공개 | 판매 중 | https://www.automation.com/en-us/products/april-2022/cognex-in-sight-2800-deep-learning-vision | (1번에 포함) |
| 56 | Inspector83x / Nova / dStudio | SICK (독일) | AI 센서 + 클라우드 학습 | 라인 엔지니어 | 이상, 분류 | 비공개 | 2024 출시 | https://www.sick.com/ag/en/sick-inspector83x-delivers-ai-quality-control-out-of-the-box/w/press-2024-inspector83x | |
| 57 | IDS NXT + AI Vision Studio(구 lighthouse) | IDS (독일) | 클라우드 학습(SaaS) + 카메라 추론 | 라인 엔지니어 | 분류, 검출, 이상, ROI별 다중 모델 | 체험 키트 6개월 사용권 | 판매 중 | https://en.ids-imaging.com/ai-vision-studio.html | |
| 58 | pylon AI / vTool | Basler (독일) | PC SDK + Triton 추론(학습 없음) | 개발자 | 외부 모델 추론, 이상 vTool(2026 예정) | 동글 사용권 | 판매 중 | https://www.baslerweb.com/en/shop/pylon-vtool-anomaly-detection/ | |
| 59 | INSPEKTO S70 | Siemens(원 Inspekto, 이스라엘) | 일체형 장치 | 라인 작업자 | 양품 학습 이상 | 비공개 | 2024-02-22 Siemens 인수, 판매 중 | https://www.siemens.com/de-ch/company/artificial-intelligence/industrial-ai/inspekto-ai-inspection/ | ★ |
| 60 | OV10i / OV20i / OV80i | Overview.ai (미국) | 카메라 내 학습·추론 | 라인 엔지니어 | 분류, 분할, OCR(OV80i) | $4,950–$14,450, 정기 비용 없음(업체 주장) | 판매 중 | https://docs.overview.ai/ | ★ |
| 61 | FleX / CorteX / GenX / DeteX | UnitX (미국) | 조명+카메라+AI 시스템, 스마트 카메라 | 대형 제조사 | 분할, 합성 불량 | 비공개 | 판매 중, DeteX 2026-06 | https://www.automate.org/news/unitx-launches-flex-the-world-s-most-accurate-ai-visual-inspection-system-delivering-9x-lower-escape-rates-and-3x-faster-deployment-unitx-labs | |
| 62 | Elementary 플랫폼 / VisionStream | Elementary (미국) | 자체 카메라·컨트롤러 + 클라우드 학습 | 대형 제조사 | 이상, 분류, 존재, OCR, 바코드 | 비공개 | 판매 중, Rockwell 협력 | https://www.elementaryml.com/product/platform | ★ |
| 63 | HACARUS Check | HACARUS (일본) | 협동로봇+조명+카메라 일체형 | 제조사 | 양품 학습 이상(희소 모델링) | 촬상 키트 300만 엔(2021 자료) | 2022-03-25 출시 | https://mono.ipros.com/product/detail/2000686991 | |
| 64 | Musashi AI 검사기 | Musashi AI (일본·이스라엘 합작) | 표준 검사 장비 | 자동차 부품 | 외관 검사 | 비공개 | 19개사 56대(2023-04) | https://monoist.itmedia.co.jp/mn/articles/2304/26/news084.html | |

### 2.3 C. 클라우드·개발 플랫폼

| # | 제품 | 업체(국가) | 배포 형태 | 주 사용자 | 과제 | 가격·사용권 | 상태 | 출처 | 깊이 |
|---|---|---|---|---|---|---|---|---|---|
| 65 | Lookout for Vision | AWS (미국) | 클라우드 + Greengrass 엣지 | 개발자 | 이상, 분할 | 사용량 과금 | **종료**: 2024-10-10 공지, 2025-10-31 종료. 대안으로 SageMaker·Bedrock 안내 | https://aws.amazon.com/blogs/machine-learning/exploring-alternatives-and-seamlessly-migrating-data-from-amazon-lookout-for-vision/ | |
| 66 | Visual Inspection AI | Google Cloud (미국) | 클라우드 + 엣지 | 대형 제조사 | 이상, 검출, 분할 | 사용량 과금 | **미확인**: 2021 출시 이후 종료 공지는 찾지 못함. 같은 계열의 Vertex Explainable AI는 2027-03-16 종료 예정 | https://cloud.google.com/blog/products/ai-machine-learning/improve-manufacturing-quality-control-with-visual-inspection-ai | |
| 67 | Custom Vision | Microsoft Azure (미국) | 클라우드, ONNX 내보내기 | 개발자 | 분류, 검출 | 사용량 과금 | **종료 예정**: 2028-09-25 (2025-10-13 공지). 내보낸 ONNX는 계속 동작 | https://learn.microsoft.com/en-us/azure/ai-services/custom-vision-service/migration-options | |
| 68 | Edge Impulse (FOMO-AD 포함) | Qualcomm(원 Edge Impulse, 미국) | 클라우드 학습 + MCU·엣지 | 임베디드 개발자 | 시각 이상(양품만), 검출 | 기업 요금 | 2025-03 Qualcomm 인수 발표 | https://www.qualcomm.com/news/releases/2025/03/qualcomm-to-bolster-ai-and-iot-capabilities-with-edge-impulse-ac | |
| 69 | TAO Toolkit / DeepStream | NVIDIA (미국) | 학습 도구 + 추론 SDK | 개발자 | 검출, 분할, AOI 워크플로(TAO 7.3) | 무료(NVIDIA 사용권), 일부 기능 폐기 | 판매 중(TF2 미세 조정 등 폐기) | https://docs.nvidia.com/tao/tao-toolkit/7.3.0/text/release_notes.html | |
| 70 | Roboflow | Roboflow (미국) | 클라우드 학습 + 자체 호스팅 Inference | 개발자, 제조 팀 | 분류, 검출, 분할, 키포인트 | Free $0, Core $39/월, Enterprise 맞춤 | 판매 중 | https://roboflow.com/pricing | ★ |
| 71 | Clarifai 시각 검사 | Clarifai (미국) | 클라우드 | 개발자 | 분류, 검출 | 사용량 과금 | 판매 중 | https://www.clarifai.com/solutions/visual-inspection | |

### 2.4 D. 데이터·라벨링·MLOps

| # | 제품 | 업체(국가) | 배포 형태 | 주 사용자 | 과제 | 가격·사용권 | 상태 | 출처 | 깊이 |
|---|---|---|---|---|---|---|---|---|---|
| 72 | Label Studio | HumanSignal(원 Heartex, 미국) | 자체 호스팅 / Enterprise | 라벨링 팀 | 범용 라벨링 | Community Apache-2.0, Enterprise(SSO 등) 유료 | 판매 중 | https://www.cvat.ai/resources/blog/cvat-or-label-studio-which-one-to-choose | |
| 73 | CVAT | CVAT.ai(원 Intel) | 자체 호스팅 / 클라우드 | 라벨링 팀 | 영상·이미지 라벨링 | MIT | 판매 중 | 위와 같음 | |
| 74 | FiftyOne | Voxel51 (미국) | Python 라이브러리 + 앱 | 데이터 과학자 | 데이터 큐레이션, 오류 탐색 | 사용권 미확인(공개판/기업판) | 판매 중 | 위와 같음 | |
| 75 | Encord | Encord (영국) | 클라우드 | 데이터 팀 | 라벨링, 큐레이션, 평가 | 비공개 | 판매 중 | https://encord.com/industry/manufacturing | |
| 76 | Datature Nexus / Vi | Datature (싱가포르) | 클라우드 | 개발자 | 라벨링·학습 | 요금제 | 판매 중 | https://www.datature.io/solutions/manufacturing | |
| 77 | V7 Darwin | V7 (영국) | 클라우드 | 데이터 팀 | 라벨링 | 요금제 | 판매 중 | https://encord.com/industry/manufacturing (비교 언급) | |

### 2.5 E. 오픈소스 구성 요소

| # | 제품 | 운영 주체 | 형태 | 용도 | 사용권 | 상태 | 출처 |
|---|---|---|---|---|---|---|---|
| 78 | Anomalib | Open Edge Platform(Intel) | Python 라이브러리 | 이상 탐지 모델 모음(2.5에 GLASS 추가), OpenVINO 내보내기 | Apache-2.0 | 활발 | https://pypi.org/project/anomalib/ |
| 79 | PaddleX 3.x | Baidu PaddlePaddle | 저코드 파이프라인 33종(산업 이상 포함) | 학습·배포 | Apache-2.0 | 활발 | https://paddlepaddle.github.io/PaddleX/3.0-beta2/en/support_list/pipelines_list.html |
| 80 | getitune(구 OTX) | Open Edge Platform(Intel) | Geti 학습 라이브러리 | 분류·검출·분할 학습 | Apache-2.0 | 활발(우리 제품이 사용) | https://github.com/open-edge-platform/geti |
| 81 | RF-DETR | Roboflow | 검출·분할 모델 | 실시간 검출 | Nano–Large와 분할: Apache-2.0, Atto·Femto·Pico·XL·2XL: PML 1.0 | 활발 | https://roboflow.com/model-licenses/rf-detr |

### 2.6 F. 업종 특화 업체

| # | 제품 | 업체(국가) | 업종 | 내용 | 출처 |
|---|---|---|---|---|---|
| 82 | KAP(AI 자동 프로그래밍), AI 불량 분류 | 고영테크놀러지(한국) | PCB 실장 SPI·AOI | 검사 프로그램 자동 생성(작성 시간 70% 감소, 업체 주장), AI로 과검출 감소 | https://kohyoung.com/en/automated-optical-inspection-technology/ |
| 83 | DeepReview | Mycronic (스웨덴) | PCB 3D AOI | 딥러닝 자동 결함 분류(과검출 제거) | https://www.mycronic.com/product-areas/pcb-assembly/news-and-press-releases/news/the-false-call-killer/ |
| 84 | Opcenter AOI False Call Reduction | Siemens (독일) | PCB | AOI 데이터와 수동 판정 결과로 클라우드에서 과검출 감소 | https://www.siemens.com/lt-lt/products/opcenter/manufacturing-intelligence/aoi-fcr/ |
| 85 | SMARTs(eSL10), DefectWise | KLA (미국) | 반도체 | 딥러닝 결함 검출·분류 | https://semiengineering.com/ai-models-transform-defect-inspection-and-review-but-can-fail-to-scale/ |
| 86 | TrueADC | Onto Innovation (미국) | 반도체 | 딥러닝 자동 결함 분류 | 위와 같음 |
| 87 | 웨이퍼 결함 분류 특허 | Camtek (이스라엘) | 반도체 | 다중 모달 딥러닝 모델의 방향성 그래프(US12020417B2) | https://www.verdict.co.uk/camtek-gets-grant-for-method-for-classifying-semiconductor-wafer-defects-using-deep-learning/ |
| 88 | Canopus AI | Canopus AI (프랑스) → Siemens | 반도체 웨이퍼·마스크 계측 | **흡수**: 2026-01-12 인수 완료, 2026-02-04 발표 | https://news.siemens.com/nl-nl/siemens-acquires-canopus-ai/ |
| 89 | AI 재검 시스템 | Utechzone (대만) | PCB·디스플레이 AOI | AOI + AI 재판정 | https://www.bnext.com.tw/article/51044/utechzone-ai-vrs-ibm-tencent-unimicron |
| 90 | LUCAi | TOMRA (노르웨이) | 식품 선별 | 딥러닝 선별, 이물 사진으로 지속 재학습 | https://www.tomra.com/food/tomra-food-technology/artificial-intelligence |
| 91 | AI-GO | Antares Vision (이탈리아) | 제약·포장 | 클라우드 수집·학습 + 오프라인 엣지, 분류·OCR 노코드(2025-06) | https://www.packagingeurope.com/antares-vision-group-launches-ai-driven-visual-inspection-platform/ |
| 92 | Fabric Vision 2 / Fabriq Assistant | Uster (스위스) | 섬유 | AI 결함 검출, 새 품목 10분 내 설정, 투명한 규칙의 분류(2026-03) | https://www.textileworld.com/textile-world/2026/03/uster-fabric-vision-2-developed-to-assist-fabric-producers-transition-from-manual-to-automated-inspection-with-the-same-staff/ |
| 93 | Smartex | Smartex (포르투갈·영국) | 환편기 직물 | 편직기 부착 결함 검출 | https://jtatm.textiles.ncsu.edu/index.php/JTATM/article/download/20737/9717/75966 |
| 94 | VIRO WSI | VITRONIC (독일) | 자동차 용접 | 3D + AI 용접 비드 검사 | https://www.vitronic.com/en-us/automotive/automated-weld-seam-inspection |

### 2.7 G. 인수·흡수되어 독립 제품이 사라진 경우

| # | 제품 | 원 업체(국가) | 결과 | 이유·경과 | 출처 |
|---|---|---|---|---|---|
| 95 | SuaKIT | 수아랩(SUALAB, 한국) | Cognex 인수(2019-10), VisionPro Deep Learning에 통합 | Cognex가 ViDi와 함께 딥러닝 제품군을 하나로 합침(2021) | https://www.vision-systems.com/boards-software/article/14069603/cognex-acquires-sualab |
| 96 | ViDi Suite | ViDi Systems (스위스) | Cognex 인수(2017-04), VPDL로 통합 | 위와 같음 | 위와 같음 |
| 97 | Adaptive Vision Studio | Adaptive Vision (폴란드) | Zebra 인수, Aurora Vision Studio로 개명 | Zebra 머신 비전 사업 구축(인수 일자는 확인 못함) | https://www.zebra.com/us/en/about-zebra/newsroom/press-releases/2022/zebra-technologies-completes-acquisition-of-matrox-imaging.html |
| 98 | Matrox Imaging(MIL, Design Assistant) | Matrox (캐나다) | Zebra 인수 완료 2022-06-06(약 8.75억 달러), Aurora Design Assistant로 개명 | 위와 같음 | 위와 같음 |
| 99 | Inspekto | Inspekto (이스라엘·독일) | Siemens 인수 2024-02-22 | 산업 자동화 포트폴리오 확장 | https://www.vision-systems.com/factory/manufacturing/article/14305479/siemens-acquires-automated-visual-inspection-startup |
| 100 | Lookout for Vision | AWS | 서비스 종료(65번) | AWS가 범용 SageMaker·Bedrock으로 전환 | 65번 출처 |

### 2.8 목록에 넣지 않은 이름

다음은 검색에서 이름만 확인되었고 제품 내용을 공개 자료에서 거의 찾지 못해 번호를 매기지 않았습니다: MNVISION(https://thevc.kr/mnvision/products), DSTEK Korea AI 비전(https://www.hellot.net/news/article.html?no=110245), 딥아이 DEEP-NDT(비파괴 검사, https://news.tf.co.kr/read/ogmeta/2357841.htm), ISRA VISION 표면 검사, Machvision·Solomon(대만). 반도체 계측 대형 업체(Applied Materials, Hitachi High-Tech 등)는 장비 내장 기능이 대부분이라 제외하였습니다.

### 2.9 시장 정황 (요약)

- 일본 비교 기사에서는 가격대를 소프트웨어 20만–80만 엔, 패키지 100만–500만 엔, 라인 통합 2,000만–3,000만 엔으로 구분합니다 [제3자] https://book.st-hakky.com/industry/visual-inspection-ai-tool-comparison
- 대형 클라우드 3사 중 AWS는 전용 서비스를 끝냈고, Azure는 2028년 종료를 공지했으며, Google은 상태를 확인하지 못했습니다. 범용 클라우드의 전용 검사 서비스가 철수하는 흐름은 자체 호스팅 제품에 유리한 정황입니다 [문서, 65·67번 출처].
- 반대로 Cognex(OneVision), Rockwell(VisionAI), Siemens(Inspekto, 36ZERO 재판매, Instrumental 협력, Canopus 인수)처럼 자동화 대기업이 "클라우드 학습 + 장치 추론 + 자사 PLC 생태계"를 묶는 흐름이 강합니다.
- 제약 업종에서는 EU GMP Annex 22 초안(의견 수렴 2025-10-07까지)이 중요 GMP 용도에 정적·결정적 모델만 허용하고 생성형 모델을 제외하는 방향입니다 [문서] https://health.ec.europa.eu/consultations/stakeholders-consultation-eudralex-volume-4-good-manufacturing-practice-guidelines-chapter-4-annex_en , https://www.raps.org/resource/european-commission-proposes-on-updated-gmp-guidel.html . 주사제 육안 검사의 기계 학습 적용에 대해서는 모델 고정과 검증을 요구하는 PDA 논문(2023)이 있습니다 [제3자] https://pubmed.ncbi.nlm.nih.gov/37321861/

## 3. 심층 조사 20개 제품

### 3.0 선정 기준

우리 제품과의 관련성을 기준으로 골랐습니다: (1) 한국 시장에서 직접 경쟁하는 노코드 딥러닝 도구(Neurocle, SAIGE, 라온피플), (2) 세계 시장의 기준이 되는 비전 업체 제품(Cognex, MVTec, Keyence, Omron, Zebra, Teledyne, Hikrobot, SmartMore), (3) 우리 제품과 같은 "웹 기반·데이터 중심" 형태의 플랫폼(LandingLens, Geti, Roboflow, Superb AI, Maddox AI, IBM MVI), (4) 양품만으로 바로 쓰는 일체형 또는 카메라 내 학습 제품(Siemens Inspekto, Elementary·Rockwell, Overview.ai).

각 제품은 같은 항목 순서로 정리하였습니다: ① 데이터→라인 흐름, ② 라벨링 보조, ③ 학습 자동화, ④ 적은 데이터·양품만 학습, ⑤ 작은·저대비 결함과 고해상도, ⑥ 평가·설명, ⑦ 배포 대상과 속도, ⑧ 라인 연동, ⑨ 운영(모니터링·변화·재학습·버전·되돌리기), ⑩ 감사·보고, ⑪ 검증·규제 업종, ⑫ 다중 사용자·권한, ⑬ 설치, ⑭ 사용권·가격, ⑮ 업그레이드, ⑯ 지원·언어, ⑰ 하드웨어, ⑱ 불만·한계. 공개 자료에서 찾지 못한 항목은 "[확인 못함]"으로 적었습니다.

### 3.1 Cognex VisionPro Deep Learning (VPDL) 및 OneVision

출처: C1 https://docs.cognex.com/DEEP-LEARNING_311/WEB/EN/DEEP-LEARNING/Content/deep-learning-Topics/what-is-vpdl/deep-learning-for-vision.htm (3.1.1, 2023-06-13), C2 https://docs.cognex.com/deep-learning_330/web/EN/deep-learning/Content/deep-learning-Topics/release-notes/release-notes.htm (3.3, 2024-03-27), C3 https://docs.cognex.com/DEEP-LEARNING_311/WEB/EN/DEEP-LEARNING/Content/deep-learning-Topics/faq.htm , C4 https://docs.cognex.com/deep-learning_311/web/EN/deep-learning/Content/deep-learning-Topics/preparation/licenses.htm , C5 https://docs.cognex.com/vpro_0x091700/support/EN/AboutThisRelease.pdf (VisionPro 9.23), C6 https://control.com/news/cognex-launches-onevision-cloud-platform-to-accelerate-ai-powered-machine-vision/ , C7 https://www.rfp.wiki/vendors/cognex

1. **흐름**: 사진 수집 → 라벨 → 도구별 매개변수(특징 크기·패치 크기, 학습 세트, 변형, 표본 밀도) → 학습 → 표시 결과 검토 → 평가. 도구는 Red Analyze(분할·이상), Blue Locate, Green Classify(Focused·High Detail), Blue Read(OCR)이며 여러 도구를 연결합니다 [문서 C1].
2. **라벨링 보조**: 검토에서 "수락"한 표시를 라벨로 바꾸는 기능이 있습니다 [문서 C1]. 자동 라벨 기능은 찾지 못했습니다 [확인 못함].
3. **학습 자동화**: 매개변수 탐색(Parameter Search) 유틸리티, 3.3에서 크기 조정 추가 [문서 C2]. 3.3에서 Epoch Count, Min Epochs 등 다수 매개변수 폐기 [문서 C2].
4. **적은 데이터**: 기본 학습 분할은 무작위 50% [문서 C1]. 최소 장수는 명시되어 있지 않습니다. Red Analyze 비지도 모드로 양품만 학습 가능 [문서 C1].
5. **고해상도·작은 결함**: High Detail 계열은 GPU 전용이며, CPU에서 High Detail Classify는 실패합니다 [문서 C3]. 3.3에서 큰 사진 축소 처리 추가(정확도 저하 가능 명시), 패치 자르기는 폐기 예정 [문서 C2]. VPDL 4.0에서 High Detail 도구가 빠져 Red·Green High Detail을 쓴 작업 공간(.vrws)은 열리지 않습니다 [문서 C5].
6. **평가·설명**: 도구별 재현율·정밀도·F 점수·혼동 행렬. 단일 품질 점수는 없습니다 [문서 C1]. 히트맵은 Red 도구 결과로 제공 [문서 C1].
7. **배포**: 로컬 런타임, 원격 런타임 [문서 C1]. 3.0부터 TensorRT 지원 [제3자 검색 요약]. OneVision은 클라우드에서 학습·관리하고 In-Sight 3800/8900에서 추론하며, 배포 후 클라우드 연결이 필요 없다고 합니다 [업체 주장 C6].
8. **라인 연동**: VisionPro·In-Sight의 기존 I/O·통신 체계를 통해 연동 [제3자]. VPDL 문서 자체에서는 PLC 프로토콜 목록을 찾지 못했습니다 [확인 못함].
9. **운영**: 버전 관리·변화 감지·되돌리기 기능은 VPDL 문서에서 찾지 못했습니다 [확인 못함]. OneVision은 "다공장 관리·통제(govern)"를 표방합니다 [업체 주장 C6].
10. **감사·보고**: [확인 못함].
11. **검증·규제**: [확인 못함].
12. **다중 사용자**: Studio를 여러 개 동시에 띄우는 것은 비정상이며 하나만 쓰라고 안내합니다 [문서 C3]. 즉 데스크톱 단일 사용자 도구입니다.
13. **설치**: Windows, 3.3에서 Windows Server 2022 지원 [문서 C2].
14. **사용권·가격**: Wibu 동글이 학습·런타임 모든 단계에 필요하며 동글 종류가 기능과 성능을 결정합니다 [문서 C4]. 가격 비공개. 런타임 사용권·딥러닝 등급·통합 업체 비용으로 총비용이 커진다는 제3자 평가가 있습니다 [제3자 C7].
15. **업그레이드**: **소수점 버전을 포함한 모든 버전 업데이트 뒤 모든 도구를 다시 학습해야 합니다** [문서 C2]. 새 버전 작업 공간은 이전 버전에서 열 수 없습니다 [문서 C3].
16. **지원·언어**: 다국어 문서(영어 외 언어는 확인 못함). 4.1.0이 2025-08-27 출시되었습니다 [제3자 검색 요약].
17. **하드웨어**: NVIDIA GPU(High Detail 필수) [문서 C3].
18. **불만·한계**: 재학습 강제, 동글 의존, 데스크톱 단일 사용자, 총비용 [문서 C2·C3·C4, 제3자 C7].

### 3.2 MVTec Deep Learning Tool · HALCON · MERLIC

출처: M1 https://www.mvtec.com/products/deep-learning-tool , M2 https://www.mvtec.com/products/deep-learning-tool/editions , M3 https://www.mvtec.com/products/deep-learning-tool/features-workflows , M4 https://www.mvtec.com/products/deep-learning-tool/release-notes , M5 https://www.mvtec.com/knowledge-base/news/article/deep-learning-tool-2610-reuse-datasets-and-evaluate-models-more-flexibly (2026-10-30), M6 https://www.mvtec.com/knowledge-base/news/article/halcon-2611-is-available-now (2026-11-18), M7 https://www.mvtec.com/products/merlic/product-information/deep-learning , M8 https://www.mvtec.com/products/halcon/new-features/halcon-2511 (열람 실패, 검색 요약만)

1. **흐름**: DLT에서 라벨·학습·평가·데이터 관리 후 HALCON 또는 MERLIC으로 내보냅니다 [문서 M1]. MERLIC 5부터 이상 탐지는 MERLIC 안에서 직접 학습합니다 [문서 M7].
2. **라벨링 보조**: 영역을 고르거나 마우스를 올리면 라벨을 제안하는 스마트 라벨링, Deep OCR 자동 주석, 폴더 기반 자동 라벨 [문서 M3].
3. **학습 자동화**: 모든 매개변수 설정 가능, 26.03부터 기본 분류기 MobileNetV4 Medium, 26.10부터 대상 HALCON 버전 선택 [문서 M4]. 하이퍼파라미터 자동 탐색은 찾지 못했습니다 [확인 못함].
4. **적은 데이터**: GC-AD(전역 문맥 이상 탐지)는 사진 단위 양품·이상 표시만 필요, 22.11부터 논리적 이상도 탐지 [문서 M4, 검색 요약 M8]. 분류의 분포 밖(OOD) 탐지는 16장 미만으로 가능 [문서 M4]. HALCON 25.11에 분류 지속 학습(continual learning) 추가 [검색 요약 M8].
5. **고해상도**: [확인 못함](HALCON 일반 기능으로 타일 처리 가능하나 DLT 문서에서 확인 못함).
6. **평가·설명**: 정확도, 클래스 히트맵, 대화형 혼동 행렬, 사진별 추론 시간, HTML 내보내기, 26.10에서 평가 보고서 내보내기, Guided Grad-CAM [문서 M3·M5].
7. **배포**: TensorRT, OpenVINO, Hailo, ONNX Runtime 1.23.2(26.03). Deep OCR INT8 TensorRT 재활성화. 26.10에서 배치별 최소·최대·평균 추론 시간 [문서 M4·M5].
8. **라인 연동**: MERLIC이 USB3 Vision, GigE Vision, GenTL, GenICam 디지털 I/O를 지원하고, OPC UA, MQTT, REST, TCP, Siemens S7, Industrial Edge Databus, MELSEC, Modicon, Beckhoff ADS 플러그인이 있습니다 [문서 M7].
9. **운영**: 지속 학습(분류) [검색 요약 M8]. 운영 중 변화 감지·되돌리기는 찾지 못했습니다 [확인 못함].
10. **감사·보고**: 학습 결과에 표본 ID와 시드를 기록 [문서 M4]. HALCON 26.11에서 EU 사이버 복원력법(CRA) 대응 표방 [업체 주장 M6].
11. **검증·규제**: [확인 못함].
12. **다중 사용자**: MERLIC은 여러 프런트엔드·원격 프런트엔드, 비밀번호 보호 MVApp [문서 M7]. DLT는 데스크톱 도구 [문서 M1].
13. **설치**: Windows·Linux 데스크톱, CUDA 12.8 [문서 M4].
14. **사용권·가격**: DLT Free(약 1년, 재판매 불가), Professional(영구, 재판매 가능, 2년 업그레이드), OEM. 2026-04부터 모든 MVTec 제품을 USB 동글 하나로 [문서 M2]. 가격 비공개.
15. **업그레이드**: 26.10에서 이전 평가는 변환 필요, 26.03에서 AI2 장치 옵션 제거 [문서 M4·M5].
16. **지원·언어**: MERLIC 영어·독일어·중국어·일본어 [문서 M7].
17. **하드웨어**: NVIDIA GPU(학습), 추론은 CPU·GPU·Hailo 등 [문서 M4].
18. **불만·한계**: 기능은 가장 넓지만 개발자 지향(HALCON), 가격 비공개 [제3자 일반 평가, 구체 출처 없음].

### 3.3 Keyence VS 시리즈 (VS-G 포함)

출처: K1 https://www.keyence.com/products/vision/vision-sys/vs/index_pr.jsp , K2 https://www.keyence.com/products/vision/vision-sys/vs/specs/ , K3 https://www.keyence.com/products/vision/vision-sys/vs-g/functions/ , K4 https://www.keyence.com/support/user/vision/vs/ai_setting/

1. **흐름**: PC 설정 소프트웨어로 카메라를 설정하고 AI 도구를 학습해 카메라에서 판정. 렌즈 19종 중 자동 선택 [업체 주장 K1].
2. **라벨링 보조**: 자동 사진 선택(Auto Image Selector), 추가 학습용 사진 수집 [시연 K4, 설정 영상 목록].
3. **학습 자동화**: AI 분할·검출·분류 설정 영상, AI 설정 안내서 [시연 K4]. VS-G는 AI 튜닝 기능 [문서 K3].
4. **적은 데이터**: "수십 장"으로 학습, 일반 PC로 학습 [업체 주장 K1]. 불량 학습 AI와 양품 학습 AI를 함께 제공 [업체 주장 K1].
5. **고해상도**: 25MP AI [업체 주장 K1], 최대 5120×5120(VS-C2500) [문서 K2].
6. **평가·설명**: 결과 목록·표·그래프 [업체 주장 K1]. 상세 평가 지표 공개 자료는 찾지 못했습니다 [확인 못함].
7. **배포·속도**: 카메라 내 추론, 85–48fps(모델별) [문서 K2]. VS-G 컨트롤러는 32코어 AI 엔진, 컨트롤러당 카메라 8대 [문서 K3]. AI 분할·검출 Fine 모드는 VS-AD1 필요 [문서 K3 각주].
8. **라인 연동**: PoE M12, 입력 1·출력 3·전환 2 [문서 K2]. 산업 이더넷 목록은 이 조사에서 확인 못함.
9. **운영**: 분류 AI 추가 학습 [시연 K4]. 저장 3/7GB + microSD 64GB [문서 K2].
10. **감사·보고**: [확인 못함].
11. **검증·규제**: CE, FCC, NRTL, KC, UKCA, IP67 [문서 K2] (장치 인증이며 소프트웨어 검증과는 다름).
12. **다중 사용자**: [확인 못함].
13. **설치**: 카메라 + PC 소프트웨어.
14. **사용권·가격**: 비공개(직판).
15–16. **업그레이드·언어**: [확인 못함]. 직판 현장 지원이 강점으로 알려져 있으나 공개 근거는 찾지 못했습니다.
17. **하드웨어**: 전용 카메라·컨트롤러.
18. **불만·한계**: 하드웨어 종속, 데이터·모델을 다른 시스템으로 옮기기 어려움 [확인 못함, 구조상 추정].

### 3.4 Omron FH 시리즈 (AI 기능) — 얕은 조사

출처: O1 https://www.ia.omron.com/products/family/3210/feature.html , O2 https://www.ia.omron.com/data_pdf/cat/fh_q197-e1_31_2.pdf . 두 페이지 모두 **열람 실패(403)**이므로 아래는 검색 결과 요약에 근거합니다.

- AI Fine Matching: 양품 사진(카탈로그상 100–200장)으로 이상 검출 [업체 주장, 검색 요약].
- AI Scratch Defect Filter: 흠집 강조 필터 [업체 주장].
- Self-learning AI가 학습 사진을 고른다고 소개 [업체 주장].
- FH 컨트롤러에 사용권을 추가하는 방식 [업체 주장].
- 그 밖의 항목(평가, 운영, 권한, 감사, 가격)은 모두 [확인 못함].

### 3.5 Neurocle Neuro-T / Neuro-R

출처: N1 https://www.neuro-cle.com/en/product/neuro-t , N2 https://www.neuro-cle.com/en/product/neuro-r , N3 https://www.neuro-cle.com/en/feature/labeling , N4 https://www.neuro-cle.com/en/feature/training , N5 https://www.neuro-cle.com/en/feature/deployment , N6 https://www.neuro-cle.com/en/feature/mlops , N7 https://vision-systems.com/boards-software/article/14302149/neurocle-releases-updated-deep-learning-software-for-inspection (v4.0, 2023-12), N8 https://builders.intel.com/docs/networkbuilders/no-code-deep-learning-vision-inspection-for-industrial-experts-1773151948.pdf (2026-03)

1. **흐름**: Neuro-T에서 라벨·학습·평가, Neuro-R 런타임으로 배포, Inference Center에서 흐름도 시험 [업체 주장 N5].
2. **라벨링 보조**: VLM 프롬프트 라벨러, 박스→다각형, 스마트 선택, 자동 라벨러(배터리 사진 100장 95분→8분) [업체 주장 N3]. 클릭·키워드 스마트 라벨링 [업체 주장 N7].
3. **학습 자동화**: 딥러닝 구조 자동 선택과 하이퍼파라미터 최적화 [업체 주장 N4].
4. **적은 데이터**: 비지도 이상(양품만), GAN 기반 불량 생성 [업체 주장 N7].
5. **고해상도**: [확인 못함].
6. **평가·설명**: [확인 못함](세부 공개 자료 없음).
7. **배포·속도**: CPU·GPU·NPU·임베디드, C++·C#·Python. RTX 4090 512px 기준 분류 1.7ms, 분할 2.3ms, OCR 7.6ms [업체 주장 N5]. DEEPX DX-M1 NPU 지원 [제3자 검색 요약]. 모델 여러 개를 API 하나로 [업체 주장 N5].
8. **라인 연동**: PLC 프로토콜 목록은 찾지 못했습니다 [확인 못함].
9. **운영**: 장치·중앙 MLOps, 신뢰도 90% 이상 예측을 자동 라벨로 축적 [업체 주장 N6].
10–11. **감사·검증**: [확인 못함].
12. **다중 사용자**: 다중 사용자 데이터 관리 [업체 주장 N6].
13–14. **설치·가격**: Windows, 사용권·가격 비공개. 코오롱베니트와 사전 패키지(2026-04) [제3자].
15. **업그레이드**: 4.0(2023-12)에 자동 선택·키워드 라벨러, 4.1에 박스→다각형 변환(Shape Converter)과 몇 장 라벨 뒤 자동 라벨, 4.4 출시 보도가 있습니다 [제3자] https://vision-systems.com/boards-software/article/55125850/neurocle-releases-updated-inspection-software , https://www.hellot.net/mobile/article.html?no=100420 . **Neuro-T·Neuro-R 5.0(2026-10 보도)**은 회전 객체 검출(시험 모델 총 11종), 학습 시간 최대 79% 단축(업체 주장), Neuro-R의 OpenVINO 통합을 더했습니다 [제3자] https://www.venturesquare.net/en/1124255/ . API·CLI 기반 학습 모듈 Neuro-T Engine을 GTC 2026에서 공개했습니다 [제3자] https://www.hellot.net/mobile/article.html?no=111462 . (참고: 이 항목은 처음 작성 때 v4.0을 최신으로 잘못 적었으며, 이전 조사와 대조하는 과정에서 다시 검색해 바로잡았습니다.)
16–18. [확인 못함].

### 3.6 SAIGE VISION

출처: S1 https://saige.ai/solution/saige-vision/ , S2 https://ncloud.com/marketplace/SAIGE_VISION , S3 https://www.g2.com/products/saige-research/reviews (열람 실패 403)

1. **흐름**: Developer에서 라벨·학습, Windows DLL SDK로 배포 [문서 S1].
2. **라벨링 보조**: Auto Label, Quick Label, Label Tag [업체 주장 S1].
3. **학습 자동화**: 전이 학습, 자동 증강 [업체 주장 S2].
4. **적은 데이터**: 양품만 이상 탐지 [업체 주장], 불량 생성(Defect Generation)은 Professional 등급만 [문서 S1].
5. **고해상도**: 디스플레이 얼룩(mura), 배터리 사례 [업체 주장]. Image Enhancement 기능 [업체 주장].
6. **평가·설명**: [확인 못함].
7. **배포**: Windows DLL, C/C++/C# SDK, SDK 최소 RTX 3060 6GB [문서 S1].
8. **라인 연동**: 엔코더 동기 롤 라인 사례 [업체 주장]. PLC 목록 [확인 못함].
9. **운영**: 모니터링·데이터 수집·배포·버전 관리 [업체 주장 S1].
10–12. [확인 못함].
13. **설치**: Windows 10/11 64비트 [문서 S1].
14. **사용권·가격**: SDK는 GPU 단위(단일·다중 최대 2), Developer 등급 구분, 가격 문의 [문서 S1].
17. **하드웨어**: Developer 최소 RTX 3060 12GB, 권장 RTX 3080–5090 24GB, RAM 16GB [문서 S1].
15·16·18. [확인 못함].

### 3.7 라온피플 NAVI AI PRO

출처: L1 https://laonpeople.com/navi-ai-pro (FAQ 포함), L2 https://www.hellot.net/mobile/article.html?no=106495 (2025-10-23), L3 https://zdnet.co.kr/view/?no=20220527162202 (2022-05-27), L4 https://www.asiae.co.kr/en/article/2021032210085188888

1. **흐름**: 라벨→학습→추론, 2025년 AI 재판정(ADC) 시스템에서 MES·ERP·NAS 연동과 자동 재학습·재배포 [업체 주장 L2].
2. **라벨링 보조**: 학습된 모델로 자동 라벨, 핵심 데이터 자동 선택 [업체 주장 L1]. 데이터 분포·라벨 정확도 시각화 [업체 주장 L2]. 형식 NAVI·VOC·COCO [문서 L1 FAQ].
3. **학습 자동화**: Auto Param(5분 하이퍼파라미터 탐색) [업체 주장 L1].
4. **적은 데이터**: 최소 약 10장, 클래스당 약 100장 권장 [문서 L1 FAQ]. JUPITER 양품 학습(4.0, 2021) [업체 주장 L4].
5. **고해상도**: [확인 못함].
6. **평가·설명**: 생성형 AI "AI Advisor"가 학습 결과를 설명 [업체 주장 L1]. 미검·과검 조건을 전문가가 설정 [업체 주장 L1].
7. **배포**: CPU 추론 1ms 미만 [업체 주장 L1], x86-64 Windows 10 [문서 L1 FAQ]. 다중 카메라 학습 [문서 L1 FAQ].
8. **라인 연동**: MES·ERP·NAS [업체 주장 L2]. PLC 목록 [확인 못함].
9. **운영**: ADAMS 모니터링(2022) [업체 주장 L3], NAS에서 자동 재학습 [업체 주장 L2].
17. **하드웨어**: 학습 RTX 3060 8GB, i5, 16GB, Windows 10 [문서 L1 FAQ].
10–16·18. [확인 못함].

### 3.8 LandingAI LandingLens

출처(모두 https://landinglens.docs.landing.ai/ 하위): LL1 index, LL2 deployment-options, LL3 plans, LL4 landingedge/docker-deploy, LL5 landingedge/landingedge-specifications-sheet, LL6 label-assist, LL7 visual-prompting, LL8 anomaly-detection, LL9 custom-training. 추가 LL10 https://support.landing.ai/plan-changes-2024

1. **흐름**: 업로드→라벨→학습(기본 Fast Train 또는 Custom Training)→검토→배포(클라우드·Docker·LandingEdge) [문서 LL1].
2. **라벨링 보조**: Label Assist는 객체 검출 전용이며 학습된 모델이 필요하고, 상자별·전체 수락 [문서 LL6]. Visual Prompting(베타)은 몇 번의 붓질로 분할, 클래스 2개 이상, 사진 25장 이하, 지표 없음, Docker·Edge 배포 불가 [문서 LL7]. 능동 학습은 찾지 못했습니다 [확인 못함].
3. **학습 자동화**: Custom Training에서 변환·증강·에폭 설정. Fast Train은 학습 사진 1장당 1크레딧 [문서 LL9·LL3].
4. **적은 데이터**: 이상 탐지는 양품만 학습, 개발 세트에 양품 약 50장과 이상 1장 이상(10장 이상 권장), 라벨된 사진 최대 1,000장, 이상 클래스 추가·이름 변경 불가, 이상 탐지용 Python 라이브러리 없음 [문서 LL8].
5. **고해상도**: 검출·분할 최대 36MP, 큰 사진은 Edge·Docker에서만 [문서 LL9]. 타일 처리 [확인 못함].
6. **평가·설명**: 라벨 대 예측 비교 지표. 혼동 행렬·사진별·히트맵 페이지 존재(제목만 확인), 임계값은 API에서 조정 [문서 제목].
7. **배포**: 클라우드 추론은 호출당 과금, 분당 40회. Docker·LandingEdge는 2024년부터 모든 요금제에서 추론 무료, 약 30fps [문서 LL2·LL10]. JetPack 4/5용 Docker는 v2.11.81에서 중단 [문서 LL4].
8. **라인 연동**: LandingEdge가 PLC, GenICam(GenTL), 폴더 감시 지원. Docker는 /images, /status, /ready, /live, Python EdgePredictor [문서 LL4·LL5].
9. **운영**: 데이터셋 스냅샷 무제한 [문서 LL3]. 변화 감지·되돌리기 [확인 못함].
10. **감사**: [확인 못함]. Enterprise에서 Edge·Docker 옵션 숨김 가능 [문서 LL3].
12. **다중 사용자**: 두 요금제 모두 역할, Free는 초대 3명, SAML SSO는 Enterprise만 [문서 LL3].
13. **설치**: Docker(Linux·macOS·Windows, RAM 8GB), LandingEdge(Windows 10/11/Server, Ubuntu 20.04+, RHEL 8+, AVX2), CUDA 5.2–12.1 [문서 LL4·LL5].
14. **가격**: Free $0(월 1,000크레딧, 이월 불가), Enterprise 견적 [문서 LL3].
15. **업그레이드·지속성**: 회사의 공개 초점이 문서 추출(ADE, DPT-2, 2025-09)로 옮겨갔으나 LandingLens는 계속 제공 중 [제3자] https://www.hpcwire.com/aiwire/2025/09/30/landingai-introduces-ade-dpt-2-for-improved-extraction-from-text-tables-and-visual-data/
16–18. 학습은 클라우드 전용이므로 폐쇄망 공장은 학습 단계에서 쓸 수 없습니다(구조상, [문서 LL1]).

### 3.9 Intel Geti

출처: G1 https://github.com/open-edge-platform/geti , G2 https://github.com/open-edge-platform/geti/releases , G3 https://github.com/open-edge-platform/geti/blob/develop/application/docs/install.md , G4 https://docs.geti.intel.com/cloud/guide/release-notes/2.6.0/release-2.6.0.html (제목만 열람)

참고: 우리 제품은 Geti의 학습 라이브러리(getitune)를 엔진으로 사용합니다. Geti는 경쟁 제품이면서 상류 구성 요소입니다.

1. **흐름**: 주석→미세 조정→최적화→배포→추론, 웹 앱 또는 getitune 라이브러리 [문서 G1].
2. **라벨링 보조**: 스마트 주석, SAM 보조 [문서 G1]. Visual Prompting은 2.5.0에서 제거 [문서 G2]. "Capture"가 파이프라인 프레임을 검토용으로 추가 [문서 G2].
3. **학습 자동화**: CPU·GPU·XPU 자동 선택, 기본 GPU_SLOTS=1(한 번에 학습 하나) [문서 G3]. 모델 변형 1,600개 이상 [업체 주장].
4. **적은 데이터**: 10–20장 [업체 주장]. **3.0.0에서 이상 탐지 제거**(Anomalib로 분리) [문서 G2].
5. **고해상도**: 3.1.0에서 모든 검출·인스턴스 분할에 타일, 3.3.1에서 더 큰 입력 크기 [문서 G2].
6. **평가·설명**: 지표 차트 내려받기(3.3.0), 신뢰도 임계값 조정과 최적 임계값(3.2.0), 주석 대 예측 비교. **XAI(설명)는 3.0.0에서 제거** [문서 G2].
7. **배포**: Windows MSIX, Docker(xpu·cuda·cpu), INT8 OpenVINO 내보내기 [문서 G1].
8. **라인 연동**: 파이프라인 입력 USB·IP 카메라·영상, 출력 폴더·MQTT·웹훅, REST [문서 G1]. PLC·GenICam은 찾지 못했습니다 [확인 못함].
9. **운영**: 작업 패널, 모델과 데이터셋 개정 연결, 이전 모델에서 미세 조정, 마이그레이션 실패 시 업그레이드 자동 되돌림 [문서 G3](정정 2026-12-22: 소스 설치 스크립트에만 해당하며 Docker와 Windows 앱은 수동 복원입니다. [둘째 독립 검토](market-recheck-review-2-2026-12-22.md) 2.2절).
10–12. **감사·권한**: **기본 인증·접근 통제 없음, 신뢰된 네트워크 전용**, 3.0.0에서 사용자 관리·API 키 제거 [문서 G3·G2].
13. **설치**: Ubuntu 24 이상 또는 WSL2, 최소 8스레드·16GB RAM·40GB 디스크 [문서 G3].
14. **사용권**: 소스 Apache-2.0, MSIX는 Intel Simplified Software License, 일부 모델은 AGPL(Ultralytics) [문서 G1].
15. **업그레이드**: 3.0.0에서 2.x 모델은 재학습 필요, 의미 분할·키포인트도 제거, CC 7.5 미만 GPU는 패치 필요 [문서 G2].
16. **언어**: 영어, 스페인어, 프랑스어, 포르투갈어, 네덜란드어, 이탈리아어, 러시아어, 폴란드어, 중국어(3.3.0). 한국어 없음 [문서 G2].
18. **한계**: 팀 사용·감사·이상 탐지가 빠져 단독으로는 공장 운영 도구가 되기 어렵습니다(문서 근거로 판단).

### 3.10 Zebra Aurora Vision Studio + Aurora Deep Learning (Design Assistant 포함)

출처: Z1 https://developer.zebra.com/products/machine-vision/aurora-deep-learning , Z2 https://developer.zebra.com/products/machine-vision/aurora-vision-studio , Z3 https://www.zebra.com/us/en/about-zebra/newsroom/press-releases/2024/zebra-technologies-adds-new-deep-learning-tools-to-aurora-machine-vision-software.html , Z4 https://docs.adaptive-vision.com/avl/machine_vision_guide/DeepLearning.html , Z5 https://docs.adaptive-vision.com/current/deep_learning/appendices/DeepLearningInstallation.html , Z6 https://docs.adaptive-vision.com/current/studio/getting_started/Installation.html

1. **흐름**: Vision Studio(데이터 흐름 노코드)에서 도구 구성과 HMI 디자이너, PC 배포 [업체 주장 Z2]. 2024년 객체 검출과 Aurora Imaging Copilot 학습 작업 공간 추가 [업체 주장 Z3].
2. **라벨링 보조**: 사각형·영역·점·특징 표시. 재구성형 이상은 양품·불량 표시만 필요 [문서 Z4]. 보조 라벨링은 찾지 못했습니다 [확인 못함].
3. **학습 자동화**: 반복 수·시간·개선 없음·검증 목표로 정지, 네트워크 깊이 1–5 [문서 Z4].
4. **적은 데이터**: 20–50장 또는 20–30장(자료마다 다름) [업체 주장]. 이상은 결함 없는 사진만 [문서 Z4]. 위치가 정해진 부품용 골든 템플릿(비딥러닝) [문서 Z4]. 검증 비율 약 10% [문서 Z4].
5. **고해상도**: 특징 크기 96–128px가 일반적, 축소 시 세부 손실 [문서 Z4]. 타일 처리 [확인 못함].
6. **평가·설명**: 이상은 클래스·점수·거친 히트맵. 영역 재현율·픽셀 정밀도, 손실 곡선, 혼동 행렬, 최소 점수 임계값 [문서 Z4].
7. **배포**: 64비트 필터만, 사전 적재(preload) [문서 Z4]. 추론은 Linux도 가능하다고 소개 [업체 주장] vs 설치 문서는 Windows [문서 Z6].
8. **라인 연동**: GigE Vision, GenTL, NI I/O, TCP/IP 필터, HMI 디자이너 [문서 Z2]. PLC 프로토콜 [확인 못함].
9–12. **운영·감사·권한**: 변화 감지·버전 관리·감사·역할은 찾지 못했고 HMI 비밀번호 잠금만 확인 [문서 Z2].
13. **설치**: Windows 10/11 64비트, .NET 4.8 [문서 Z6]. 학습 GPU는 CUDA CC 7.5–12.0, 8GB 이상, RAM 16GB, CPU 학습은 느림 [문서 Z5]. GPU 학습은 별도 추가 사용권 [업체 주장].
15. **업그레이드**: **인스턴스 분할과 DetectAnomalies1은 5.3 이하에서만 학습 가능, 이후 버전은 추론만** [문서 Z4].
16. **언어**: 딥러닝 편집기 영어·독일어·일본어·폴란드어·중국어 [문서 Z4].
14·17·18. 가격 비공개. 기능 축소가 버전 업그레이드 위험 요인입니다.

### 3.11 Teledyne DALSA Astrocyte / Sherlock

출처: T1 https://www.teledynevisionsolutions.com/products/astrocyte-ai/ , T2 https://www.teledynevisionsolutions.com/products/astrocyte-sdk/

1. **흐름**: 수집·가져오기→주석→학습→검증→Sapera Processing·Sherlock으로 내보내기 [업체 주장 T1].
2. **라벨링 보조**: 사각형·원·다각형·붓, 사전 학습 모델 자동 주석, 반지도 객체 검출, VOC·COCO·KITTI 가져오기 [업체 주장 T1].
3. **학습 자동화**: 깊이 사전 설정 + 수동, 10분 이내, 다중 GPU, 취소·재개 [업체 주장 T1].
4. **적은 데이터**: 이상은 양품만, 주석 불필요. 이상은 양품·불량 두 상태만이며 불량 종류 구분은 없습니다 [업체 주장 T1].
5. **고해상도**: 원본 해상도 타일(2800×1024 사진의 10px 옹이 사례), 회전 박스 [업체 주장 T1].
6. **평가·설명**: 정확도·재현율·mAP·IoU, 혼동 행렬, 분류 히트맵, 손실 곡선 [업체 주장 T1].
7. **속도**: RTX 4090 / i9 CPU 기준 ms — 이상 9.0/275, 분류 1.2/31.9, 검출 3.0/31.7, 분할 8.9/222 [업체 주장 T2].
8. **라인 연동**: Sapera LT·Spinnaker 수집 [업체 주장], Sherlock 런타임 I/O [확인 못함].
9. **운영**: 공장에서 지속 학습(분류만) [업체 주장 T1].
13·17. **설치·하드웨어**: Windows 10/11, NVIDIA 8GB 이상 CC 6.0, RAM 16GB [업체 주장 T2].
14. Sherlock AI 런타임 사용권 필요, 가격 비공개.
15. 트레이너 1.53(2026-07-30) [문서 T1].
16. **언어**: 영어·중국어·**한국어** [업체 주장 T1].
10–12·18. [확인 못함].

### 3.12 Hikrobot VisionMaster — 얕은 조사(제3자 자료)

출처: H1 https://www.rfp.wiki/vendors/hikrobot (제3자, 2026-08-06 갱신), H2 https://faxiangongchang.com/en/reports/china-machine-vision-sdk-2026 (2026-06-19), H3 https://www.bilibili.com/read/cv18660871/ (VM4.0 튜토리얼, 열람 실패·검색 요약). 공식 페이지는 열람 실패(404).

- VM 안에서 주석→학습, 저대비용 딥러닝 OCR·결함 검출, 이상 히트맵 [제3자 H1].
- 학습은 NVIDIA GPU 전용(VM4.0 튜토리얼) [제3자 H3].
- 산업용 PC, 비전 컨트롤러, 스마트 카메라 [제3자 H1].
- MVS로 GigE·USB3·GenICam, TCP/IP, Modbus, 직렬, UDP, EtherNet/IP [제3자 H1].
- 동글 + 기능 팩, 중간 네 자리~낮은 다섯 자리 달러 [제3자 H1].
- VM5.0에 산업 대형 모델과 엣지 학습 [제3자 H2].
- 역할·감사는 문서화되지 않음, 영어 문서가 중국어보다 늦음, 원산지 심사로 조달이 막힐 수 있음 [제3자 H1].

### 3.13 SmartMore SMore ViMo

출처: SM1 https://global.smartmore.com/smore-vimo.html , SM2 https://global.smartmore.com/productinfo35.html (Cloud), SM3 https://global.smartmore.com/productinfo36.html (Deeplearning), SM4 https://global.smartmore.com/productinfo37.html (Studio), SM5 https://www.itu.int/net/epub/TSB/2025-AI-for-Good-Innovate-for-Impact/files/basic-html/page541.html

1. **흐름**: Cloud(데이터·설계·모델·SDK 묶음), Deeplearning(오프라인 학습, 같은 형식), Studio(끌어 놓기 파이프라인→엣지 런타임·SDK) [업체 주장 SM1–SM4].
2. **라벨링 보조**: AI 보조 라벨, 제외 영역, 라벨 병합, 한 번 클릭 윤곽, 사전 학습 클릭 라벨(70% 이상 효율) [업체 주장 SM2].
3. **학습 자동화**: 한 번 클릭 학습, 시간 예측, 손실 곡선, 조기 정지 [업체 주장 SM3]. ViMo Agent(Industry-GPT)가 알고리즘·매개변수 제안 [업체 주장 SM5].
5. **고해상도**: 1억 화소 알고리즘 [업체 주장].
6. **평가**: 혼동 행렬, 과검·미검 검토, 버전별 지표 비교 [업체 주장].
7. **배포**: 장치별 온라인 속도 측정, 증류·가지치기 [업체 주장].
9·12. **운영·사용자**: 다중 사용자, 프로젝트 격리, 클러스터 작업 배정, 세밀한 버전 관리 [업체 주장].
14. 무료 체험, 가격 비공개.
나머지 항목 [확인 못함].

### 3.14 Siemens INSPEKTO (및 36ZERO Vision)

출처: I1 https://www.siemens.com/de-ch/company/artificial-intelligence/industrial-ai/inspekto-ai-inspection/ , I2 https://www.vision-systems.com/factory/manufacturing/article/14305479/siemens-acquires-automated-visual-inspection-startup (2024-02-20), I3 https://www.siemens.com/de-de/products/36zero-vision-professional-license/

1. **흐름**: 일체형 S70을 설치하고 양품을 보여 주면 학습 [업체 주장 I1].
4. **적은 데이터**: 불량 표본 선택 사항, 양품 최소 20장(I1) 또는 20–30장(I2), 변형을 몇 분 안에 학습 [업체 주장].
8. **라인 연동**: PLC·MES·ERP, TIA Portal 통합, 장치 하나로 여러 라인 [업체 주장 I1]. Industrial Edge [업체 주장].
36ZERO Vision Professional: Siemens Xcelerator 마켓에서 제3자 제품으로 판매, 5–20장, 연 €6,900.34, 3개월 체험 [업체 주장 I3].
나머지 항목(평가, 운영, 감사, 권한, 가격) [확인 못함].

### 3.15 Elementary 및 Rockwell FactoryTalk Analytics VisionAI

출처: E1 https://www.elementaryml.com/product/platform , E2 https://www.elementaryml.com/product/visionstream , E3 https://www.rockwellautomation.com/en-ie/company/news/press-releases/factorytalk-visionai-adds-ai-inspection-tools.html (2026-07-09, 검색 요약; Rockwell 페이지는 열람 실패 403), E4 https://community.intel.com/t5/Blogs/Tech-Innovation/Artificial-Intelligence-AI/Intel-and-Elementary-Partner-to-Deliver-Self-Learning-Quality/post/1704001

1. **흐름**: 표본 부품으로 데이터 수집→자동 학습. VisionStream은 수동 라벨 없이 실제 생산에서 양품을 학습, 5분 안에 모델, 클라우드 학습·현장 추론 [업체 주장 E1·E2].
4. **적은 데이터**: 라벨 없는 양품 학습 [업체 주장 E2].
7. **속도**: 분당 최대 1,000개 [업체 주장 E2].
8. **라인 연동**: Allen-Bradley 포함 주요 PLC, 면·라인 스캔·X선 카메라 [업체 주장 E1]. Rockwell VisionLink는 FTP로 타사 카메라 수용 [업체 주장 E3].
9. **운영**: 레시피를 여러 공장에 공유, 알림, Target Yield 지표 [업체 주장 E1].
10. **감사**: 감사·리콜용 추적 사진 보관 [업체 주장 E1].
13·14. 자체 카메라(Radian)·컨트롤러(Vertex), 가격 비공개.
나머지 [확인 못함]. 클라우드 학습 전제이므로 폐쇄망 학습은 어렵습니다(구조상).

### 3.16 Roboflow

출처: R1 https://roboflow.com/pricing , R2 https://roboflow.com/industries/manufacturing , R3 https://blog.roboflow.com/edge-ai-inference-for-manufacturing/ , R4 https://docs.roboflow.com/llms.txt , R5 https://roboflow.com/model-licenses/rf-detr

1. **흐름**: 클라우드 학습→RF-DETR Nano 내보내기→현장 Inference(오픈소스 자체 호스팅)→PLC 태그 [시연 R3].
2. **라벨링 보조**: Label Assist, Smart Polygon, Box Prompting, Auto Label, SAM3 Smart Select [문서 R4]. 능동 학습 모든 요금제 [문서 R1].
3. **학습 자동화**: 호스팅 학습과 NAS 모든 요금제, 동시에 하나 [문서 R1].
6. **평가**: Model Evaluation [문서 R4].
7. **배포·속도**: Jetson·Raspberry Pi·GPU·클라우드, RF-DETR Nano T4 2.32ms [업체 주장]. 자체 호스팅 Inference 모든 요금제 무료 [문서 R1]. 자체 호스팅 TensorRT는 Enterprise [문서 R1].
8. **라인 연동**: PLC Relay(Allen-Bradley, Modbus TCP, S7), OPC UA 서버, PLC BOOL 트리거 [문서 R4]. MQTT·OPC·PLC 트리거는 Enterprise 제조 추가 기능 [문서 R1].
9. **운영**: Model Monitoring 추가 기능, Vision Events 14일 보관, Enterprise 워크플로 버전 복원, Deployment Manager의 정비 시간대·버전 매니페스트(인터넷 필요), 오프라인 캐시 30일 [문서 R1·R4].
10. **감사**: 감사 로그와 SIEM은 Enterprise, SOC 2 Type 2, HIPAA는 Enterprise [문서 R1].
12. **다중 사용자**: Labeler·Reviewer 역할은 Teams 추가 기능, Enterprise RBAC·AD 동기화·SSO [문서 R1].
13. **설치**: 폐쇄망은 Enterprise 추가 기능 [문서 R1].
14. **가격**: Free $0, Core $39/월, Enterprise 맞춤. Free·Core 데이터는 거부하지 않으면 학습에 사용될 수 있음 [문서 R1].
15–18. [확인 못함]. 제조 기능의 상당수가 Enterprise에 묶여 있습니다.

### 3.17 Overview.ai OV 시리즈

출처: OV1 https://docs.overview.ai/ , OV2 https://docs.overview.ai/docs/ov80i/what-is (경로 요약), OV3 ov20i/what-is, OV4 https://docs.overview.ai/docs/ov20i/connect-to-plc-ethernet-ip-profinet , OV5 https://docs.overview.ai/docs/ov80i/train-a-classifier , OV6 https://docs.overview.ai/docs/ov20i/users-permissions , OV7 https://www.overview.ai/resources/faq/

1. **흐름**: 레시피 = 촬영 설정, 정렬, ROI, 학습, 출력 [문서 OV1]. 촬영 중 라벨 [문서 OV5].
2. **라벨링 보조**: 생성형 AI 불량 생성 [업체 주장].
3. **학습**: 카메라 안에서 Fast 2–5분, Balanced 5–15분, Accurate 15–30분 [문서 OV5].
4. **적은 데이터**: 클래스당 최소 5장, 10–15장 권장 [문서 OV5].
5. **작은 결함**: 시야의 0.5%(OV10/20), 0.1% 미만(OV80) [업체 주장].
6. **평가**: 검증 표, 정확도·손실, 85% 이상이면 사용 가능·95%면 생산 기준이라는 안내 [문서 OV5].
7. **배포**: 카메라 내 추론 [문서]. 바코드는 존재 여부만 [문서 OV1].
8. **라인 연동**: EtherNet/IP(EDS), PROFINET(GSDML), Modbus TCP, Node-RED [문서 OV4]. OPC UA·MQTT [업체 주장].
9. **운영**: 변화 대응 안내, 보조 AI(Haystack)로 변화 감지 [업체 주장]. 레시피 내보내기 백업 [문서], 로그와 Log Analyzer [문서], 로컬 약 7만 5천 장 [업체 주장].
12. **권한**: Engineer·Supervisor·Operator 고정 프로필, **기본값은 꺼짐** [문서 OV6].
14. **가격**: OV10i $4,950, OV20i 약 $9,950, OV80i $14,450, 정기 비용 없음 [업체 주장 OV7]. (목록 표의 $4,450–$13,450은 다른 시점의 자료로 서로 다릅니다.)
16. **언어**: 문서 영어·스페인어·중국어·베트남어·독일어 [문서 OV1].
17. OV10i·OV20i는 Jetson Xavier NX, OV80i는 Orin NX·8.3MP [업체 주장].
10·11·13·15·18. [확인 못함].

### 3.18 Superb AI

출처: SB1 https://superb-ai.com/solutions/manufacturing , SB2 https://superb-ai.com/pricing , SB3 Superb AI 블로그(2025-11-14), SB4 https://docs.superb-ai.com , SB5 https://superb-ai.com/en/products/zero , SB6 https://superb-ai.com/en/products/platform , SB7 https://www.mt.co.kr/en/future/2026/04/07/2026032913191531325

1. **흐름**: 큐레이션→라벨→학습→배포→모니터링 [업체 주장 SB6].
2. **라벨링 보조**: Auto-Label, Custom Auto-Label [문서 SB4]. ZERO는 문자·상자 프롬프트로 학습 없이 검출 [업체 주장 SB5].
4. **적은 데이터**: 양품 100장으로 하루 안에, 불량 데이터 불필요 [업체 주장 SB2] — 다른 자료는 PoC 약 10장 [업체 주장 SB1].
6. **평가**: Model Diagnosis(조각별 필터) [문서 SB4].
7. **배포**: 클라우드·사설·VPC·폐쇄망·엣지, SageMaker [업체 주장]. SDK·CLI·엔드포인트 [문서 SB4]. 중단 없는 모델 교체 [업체 주장].
10. 사설 설치 감사 로그 [업체 주장].
12. 역할·권한 [문서 SB4], MFA·IP 허용 목록 [업체 주장].
14. 맞춤 가격. 일본(도요타, 덴소 텐, 일본제철) 고객 보도 [제3자 SB7].
나머지 [확인 못함].

### 3.19 Maddox AI

출처: MD1 https://www.maddox.ai , MD2 https://www.maddox.ai/produkt/loesungen/software , MD3 https://www.ki-syndikat.de/tools/maddox-ai/ , MD4 https://wileyindustrynews.com/en/products/maddox-ai-quality-assurance-software-maddox-ai (2026-02-19)

1. **흐름**: 데이터셋→학습→평가→배포 플랫폼, 소프트웨어 단독 또는 턴키, 패키지 Self-Service·Retrofit·End-to-End [업체 주장 MD1·MD3].
2. **라벨링 보조**: Smart Select, 데이터 정제, 합성 불량 생성 [업체 주장 MD2].
3. **학습 자동화**: 한 번 클릭 학습 + **학습 전 데이터 점검** [업체 주장 MD2].
4–6. 이상 모델, 픽셀 분할, 시험 세트·지표 [업체 주장], 히트맵 [업체 주장 MD4].
8. OPC UA, MQTT, REST [업체 주장 MD4].
14. **1단계 무료, 성과 지표 충족 시에만 유료, 이후 연간 SaaS로 모델 갱신** [업체 주장 MD1].
11. ISO 27001 [제3자 MD3].
나머지 [확인 못함].

### 3.20 IBM Maximo Visual Inspection (MVI)

출처: IB1 https://www.ibm.com/products/maximo/visual-inspection , IB2 https://www.ibm.com/docs/en/masv-and-l/maximo-vi/continuous-delivery (목차만 열람, 하위 페이지는 내용 없음), IB3 https://mediacenter.ibm.com/id/1_r1y04wrk

1. **흐름**: MVI 서버에서 학습, MVI Edge 컨테이너로 현장 서버 추론, MVI Mobile(iOS), 규칙으로 합격·불합격 판정→Maximo 작업 지시, Maximo Monitor [업체 주장 IB1].
2. **라벨링 보조**: 객체 검출·분류·영상 자동 라벨 [문서 IB2 목차].
3. **모델**: 분류, 검출(Faster R-CNN, YOLOv3, SSD, Detectron2, 이상 최적화), 행동 검출 [문서 IB2 목차].
5. **고해상도**: 고해상도 시나리오 모델 [문서 IB2 목차].
7·8. MVI Edge는 Docker + NVIDIA 툴킷, GigE Vision 카메라, REST, MQTT [문서 IB2 목차].
9. 최신 모델 자동 배포, 보존 기간, 백업 [문서 IB2 목차].
10. 감사 로그 예시 [문서 IB2 목차].
12. 사용자·역할, SSO [문서 IB2 목차].
14. Maximo Application Suite 사용권, 가격 비공개.
참고: 목차 제목으로만 확인한 항목이므로 실제 세부 동작은 [확인 못함]입니다.

## 4. 확인하지 못한 것

- **로그인·견적이 필요한 정보**: 거의 모든 업체의 실제 가격, 사용권 세부 조건, 유지보수 비용. 체험판 가입과 문의를 하지 않았기 때문입니다.
- **열람 실패 출처**: Omron(403), Hikrobot 공식(404), bilibili(보안 확인), Rockwell(403), Elementary /platform 일부(404), IBM 문서 하위 페이지(내용 없음), Polytec의 Neurocle 안내서(410), G2 리뷰(403), Intel PDF(읽기 불가), MVTec HALCON 25.11·이상 탐지 페이지(404), Geti 문서 사이트(제목만). Cognex VPDL 4.2 릴리스 노트 PDF는 내려받았으나 이 환경에 PDF 변환 도구가 없어 본문을 읽지 못했습니다. 따라서 VPDL 4.x의 세부 변경은 검색 요약 이상으로 확인하지 못했습니다.
- **실제 사용자 불만**: 리뷰 사이트(G2 등) 접근이 막혀, 불만은 업체 문서에 드러난 제약(재학습 강제, 기능 제거, 요금제 제한)과 제3자 평가 사이트로만 정리하였습니다.
- **성능 수치**: 모든 속도·장수·정확도 수치는 업체 주장이며 재현하지 않았습니다.
- **상태 미확인 제품**: Google Visual Inspection AI, Neurala VIA, Deevio, Relimetrics, Cogniac의 현재 판매 여부.
- **Adaptive Vision의 Zebra 인수 일자**와 Dataguess의 국가.
- **FiftyOne의 정확한 사용권 구분**(공개판과 기업판).
