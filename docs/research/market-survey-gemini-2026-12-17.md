# 제조 외관검사 시장 비교 제품 전수 조사 및 심층 분석

**작성일:** 2026년 12월 17일  
**조사 방법:** 5개 언어(한국어·영어·일본어·중국어·독일어) 공개 자료 독립 웹 조사(열람일: 2026-12-17)  
**출처 신뢰도 표기 규약:**
- `[문서 확인]`: 제조사 공식 매뉴얼, 릴리스 노트, 데이터시트, 공식 API/SDK 문서, 약관 또는 공식 저장소에서 직접 확인된 사실
- `[실연 확인]`: 공개 데모, 유튜브 공식 튜토리얼 영상, 공개 웨비나 또는 서드파티 기술 리뷰에서 실제 동작이 확인된 사항
- `[제조사 주장]`: 제품 소개 페이지, 보도자료, 브로슈어 등 마케팅 문구에 근거하되 독립 문서·수치로 완전 교차 검증되지 않은 주장
- `[미확인]`: 비공개 견적 정책, 폐쇄형 문서 등으로 공개 자료에서 확인이 불가능한 항목

---

## 1. 비교 가능 제품 전수 목록 (총 88개 제품)

본 목록은 제조 현장의 외관·품질 검사에 활용되는 글로벌 비교 제품 **88개**를 8개 범주(노코드/로우코드 딥러닝 검사, 딥러닝 탑재 전통 머신비전, 온디바이스 AI 스마트 카메라·센서, 클라우드·엔터프라이즈 비전, 제조 MLOps·라벨링, 오픈소스 스택, 9대 산업 수직 벤더, 단종·해산·피벗·인수합병 통합 사례)로 분류하여 수록한 결과입니다. 수직·인수 사례 중 일부는 현재 브랜드가 소멸·흡수되었으나 시장 교훈 및 경쟁 구도 파악을 위해 별도 번호로 등재하였습니다.

### 1.1 범주별 분포 요약

| 범주 | 구분 | 수록 수 | 주요 특징 |
|---|---|---:|---|
| 범주 A | 노코드/로우코드 딥러닝 외관검사 소프트웨어 | 32 | 한·일·중·독·미·대만 주력 경쟁군, GUI 기반 학습·런타임 분리 구조 다수 |
| 범주 B | 딥러닝 모듈 탑재 전통 머신비전 스위트 | 11 | 룰 기반 정밀 계측·정렬과 AI 결함 검출을 단일 플로우차트/SDK로 통합 |
| 범주 C | 온디바이스 AI 스마트 카메라 및 비전 센서 | 10 | 광학계·조명·NPU·PLC 통신을 일체화하여 PC 설치를 제거 |
| 범주 D | 클라우드·엔터프라이즈 비전 플랫폼 | 6 | IT/OT 통합 및 Kubernetes 기반 대규모 관리, 반대로 퍼블릭 클라우드 단독 모델은 철수 추세 |
| 범주 E | 제조 MLOps·데이터·라벨링 플랫폼 | 6 | 능동 학습, 임베딩 기반 데이터 큐레이션 및 워크플로 오케스트레이션 강점 |
| 범주 F | 오픈소스 기반 스택 및 오픈코어 플랫폼 | 6 | Apache-2.0/MIT 중심, 자체 호스팅·재배포 라이선스 분기점 형성 |
| 범주 G | 9대 산업별 수직(Vertical) 외관검사 전문 벤더 | 11 | 반도체·디스플레이·이차전지·PCB·자동차·식품·제약·철강·섬유 전용 광학·3D·규제 대응 |
| 범주 H | 단종·해산·피벗·피인수 소멸 제품 | 6 | 클라우드 단독 철수(AWS·Azure), 동종 대기업 피인수(SUALAB·ViDi·DarwinAI 등), 재무 청산(LeapMind) |
| **합계** | **전체 비교 대상** | **88** | **실제 상용·오픈소스·소멸 제품 포괄** |

---

### 1.2 범주 A — 노코드/로우코드 딥러닝 외관검사 소프트웨어 (32개)

| 번호 | 제품명 | 공급사 (국가) | 상태 | 배포 형태 | 대상 사용자 | 지원 과제 유형 | 공개 가격 / 라이선스 모델 | 출처 및 열람일 |
|---:|---|---|---|---|---|---|---|---|
| 1 | **VisionPro Deep Learning** | Cognex (미국) | 운영 중 | Windows PC 클라이언트·서버 / C#·C++ 런타임 SDK | 비전 엔지니어, SI, 품질팀 | 분류(Green), 결함·이상 분할(Red), 위치(Blue Locate), OCR(Blue Read) | 비공개(영업 문의); USB 하드웨어 동글 필수, Base(CPU)/Standard/Advanced 등급별 과금 | [제품 페이지](https://www.cognex.com/en/products/machine-vision-software/visionpro-deep-learning) · [라이선스 문서](https://docs.cognex.com/deep-learning_210/web/EN/deep-learning/Content/deep-learning-Topics/get-started/licenses.htm) (2026-12-17) |
| 2 | **Neuro-T / Neuro-R** | Neurocle (한국) | 운영 중 | Windows/Linux 학습(Neuro-T) + PC/Jetson 임베디드 런타임(Neuro-R) | 비전 비전문가, 공정 엔지니어, SI | 분류, 검출, 분할, OCR, 회전, 이상 분류/분할(Pro), GAN 결함 생성(Pro) | 비공개(대리점 견적); Essential/Pro/Team GPU 수·계정 수 기반 및 런타임 PC/임베디드 분리 | [제품 페이지](https://www.neuro-cle.com/en/product/neuro-t) · [브로슈어 PDF](https://zincode.net/wp-content/uploads/2023/12/Neurocle-Product-Brochure.pdf) (2026-12-17) |
| 3 | **SAIGE VISION** | SAIGE (한국) | 운영 중 | 온프레미스 서버/PC 학습 + C++/C# SDK 배포 | 배터리·전자 제조사 품질/설비팀 | 분류, 검출, 분할, OCR, 양품 이상 탐지, 가상 결함 생성, 화질 개선 | 비공개(맞춤형 RFP/견적); 허용 GPU 수·서버/라인 수·다국어 라이선스 단위 과금 | [공식 솔루션](https://saige.ai/en/solution/saige-vision/) · [공공 클라우드 안내](https://www.gov-ncloud.com/marketplace/SAIGE_VISION) (2026-12-17) |
| 4 | **NAVI AI Pro** | LAON PEOPLE (한국) | 운영 중 | Windows/Linux, 저사양 CPU 고속 추론 지원 | 제조 라인 엔지니어, SI | 분류(MERCURY), 비정형 분할(MARS), 검출·치수(VENUS), 이상 탐지(JUPITER) | 비공개(공정·카메라 수 맞춤 견적); 개발/런타임 분리, 동글/소프트웨어 라이선스 | [제품 페이지](https://laonpeople.com/navi-ai-pro/) · [공식 블로그](https://laonpeople.com/blog/navi-ai-pro%EB%B6%88%EB%9F%89-%EC%9C%A0%ED%98%95%EC%9D%B4-%EB%B0%94%EB%80%8C%EC%96%B4%EB%8F%84-%ED%9D%94%EB%93%A4%EB%A6%AC%EC%A7%80-%EC%95%8A%EB%8A%94-%EC%A0%9C%EC%A1%B0ai-%EB%AA%A8%EB%8D%B8/) (2026-12-17) |
| 5 | **MOAI** | 트윔 (TWIM) (한국) | 운영 중 | PC 소프트웨어 및 T-MEGA 턴키 AI 비전 검사기 | 자동차·2차전지·식품·금속 제조사 | 비정형 표면 불량 검출·분류·전이학습 | 비공개(장비·프로젝트 턴키 견적) | [트윔 사업소개](https://www.twim21.com/kor/business/sub0401.php) · [보도자료](https://www.thelec.kr/news/articleView.html?idxno=18134) (2026-12-17) |
| 6 | **DEEP:FACTORY** | 딥노이드 (DEEPNOID) (한국) | 운영 중 | 온프레미스 서버/장비 탑재형 소프트웨어 | 2차전지·PCB·철강·반도체 검사팀 | 분류, 검출, 분할, 조립 검증 | 비공개(영업 문의/프로젝트 단위) | [제품 페이지](https://www.deepnoid.com/products/industrial/deep-factory) (2026-12-17) |
| 7 | **Inspection.AI** | 인터엑스 (INTERX) (한국) | 운영 중 | 온프레미스·팩토리 에지 AI 플랫폼 | PCB·자동차·석유화학 품질팀 | 표면 결함 검사, 치수 검사, 자기학습(Self-Learning) 재적응 | 비공개(프로젝트 견적) | [제품 페이지](https://interxlab.com/products/dt/inspection.php) (2026-12-17) |
| 8 | **LISA / DAISY** | 아하랩스 (AHHA Labs) (한국) | 전환/고도화 | 온프레미스 비전·AIOps 플랫폼(LISA에서 DAISY 연계) | 2차전지·반도체·자동차 공정팀 | 정상 기반 이상 탐지, 분류·결함 검출 | 비공개(엔터프라이즈 견적) | [아하랩스 발표](https://ahha.ai/2024/03/31/aw-2024-%EC%95%84%ED%95%98%EB%9E%A9%EC%8A%A4-%EC%82%B0%EC%97%85%EC%9A%A9-%EA%B0%9C%EB%B0%9C-%EC%9A%B4%EC%98%81-%ED%94%8C%EB%9E%AB%ED%8F%BC-lisa-%EB%B0%9C%ED%91%9C%ED%95%B4/) · [아하랩스 홈](https://ahha.ai/) (2026-12-17) |
| 9 | **MENOU-TE / MENOU-RN** | MENOU (일본) | 운영 중 | Windows 학습 스튜디오(.NET 기반 GUI) + 라인 런타임 PC | 비전문 현장 작업자, 중견·중소 제조사 내제화 | 분할, 이상 탐지, 검출, 분류, 룰 기반 하이브리드 다단계 연결 | 초기 구축 약 125만 엔~ + 연간 런타임 라이선스 약 60만 엔~/라인(대리점 예시 기준) | [공식 제품](https://menou.co.jp/ai-menou) · [가격 가이드](https://manufacture.it-trend.jp/ai-visual-inspection/menou/) · [대리점 PDF](https://www.daitron.co.jp/products/assets/uploads/MENOU-ff7faf83.pdf) (2026-12-17) |
| 10 | **HACARUS Check / ZERO** | HACARUS (일본) | 운영 중 | 전용 산업용 PC / 협동로봇 턴키 / 엣지 소프트웨어 | 자동차 부품·다이캐스트·전자·화학 현장 | 소량 양품·불량 듀얼 튜닝, 스파스 모델링 XAI, 360도 다면 검사 | PC 소프트웨어 세트 약 198만~600만 엔(세별), 로봇 턴키 1,390만~2,990만 엔 + 연 보수 선택 약 150만 엔 | [공식 사이트](https://check.hacarus.com/ja/) · [가격 정보](https://hacarus.com/ja/press-release/20220801/) · [보도자료](https://hacarus.com/ja/press-release/20250707-news/) (2026-12-17) |
| 11 | **AdaInspector / Cloud** | Adacotech (일본) | 운영 중 | 클라우드 학습(SaaS) + 오프라인 CPU 로컬 추론 | GPU 도입이 어려운 공장·품질관리팀 | AIST HLAC 특징 추출 기반 정상 학습 이상 탐지 | 비공개(개별 견적, PoC 무상 지원 사례 다수) | [제품 페이지](https://adacotech.co.jp/adainspector/) · [대리점 안내](https://www.daitron.co.jp/products/adainspector.html) (2026-12-17) |
| 12 | **ImagePro** | RUTILEA (일본) | 운영 중 | Windows/로컬 노코드·로우코드 IDE | 제조 현장 작업자·SI | 딥러닝 + 룰 기반 드래그앤드롭 외관검사·이상 탐지·분류 | 비공개(견적 문의) | [ITreview 프로필](https://www.itreview.jp/products/imagepro/profile) · [제품 안내](https://imagepro-applied.sfsite.me/) (2026-12-17) |
| 13 | **gLupe** | System Plan (일본) | 운영 중 | 온프레미스 PC / 태블릿 버전 | 다품종 소량 생산 현장 | 최소 1~소량 이미지 기반 외관검사 및 이상 영역 검출 | 비공개(견적 문의) | [제품 뉴스](https://mfrdx.applied-g.com/news/glupe/) · [비교 정보](https://ai-hikaku-navi.jp/company/387.html) (2026-12-17) |
| 14 | **Cendiant Inspect** | Musashi AI (일본·이스라엘) | 운영 중 | 에지 GPU 탑재 검사 머신 + 브라우저 품질 대시보드 | 자동차 기어·샤프트 등 정밀 부품 제조사 | 표면 결함 검출, 이상 탐지, 인스턴스 분할 | 비공개(턴키 장비·구독 문의) | [데이터시트 PDF](https://musashiai.com/wp-content/uploads/2024/10/Cendiant-Inspect-Data-Sheet.pdf) · [제품 소개](https://musashiai.com/products/) (2026-12-17) |
| 15 | **Meister Apps AI 이미지 자동 검사** | Toshiba (일본) | 운영 중 | 온프레미스/기존 검사장치 애드온 소프트웨어 | 소재·전자부품·자동차 제조 라인 | 양품 학습 단독 이상 탐지, 과검출 억제 알고리즘 | 비공개(엔터프라이즈 견적) | [공식 제품](https://www.global.toshiba/jp/products-solutions/manufacturing-ict/apps-maivp.html) · [사례 기사](https://it.impress.co.jp/articles/-/28783) (2026-12-17) |
| 16 | **이미지 검사 AI (Kozuchi)** | Fujitsu (일본) | 운영 중 | 온프레미스/하이브리드 AI 플랫폼 모듈 | 물류·제조 품질 표준화 현장 | 인공 불량 생성 기반 소량 데이터 검사·분류 | 비공개(엔터프라이즈 견적) | [기술 보도](https://iotnews.jp/ai/170972/) · [실증 기사](https://biznews365.jp/digitaltransformation/10070/) (2026-12-17) |
| 17 | **RICOH Visual Inspection** | Ricoh (일본) | 운영 중 | 광학·조명 일체형 장치 + AI 소프트웨어 | 고광택 금속·도장 부품 제조사 | 반사/미세 굴곡 결함 검출(특수 조명·머신러닝 결합) | 비공개(장비·시스템 견적) | [공식 기술](https://jp.ricoh.com/technology/tech/143_AI_driven_digital_platform_for_cable_inspection) · [보도자료](https://jp.ricoh.com/release/2023/1219_1) (2026-12-17) |
| 18 | **PEKAT VISION** | PEKAT VISION / Datalogic (체코·이탈리아) | 2022 인수 후 운영 중 | Windows/Jetson/MX-G2000 엣지, Python·C#·C++ API | 글로벌 공장, Datalogic 하드웨어 고객 | 이상 탐지(무라벨), 객체 검출/분류, 표면 분석, OCR, 스크립트 분기 | 비공개(영업/대리점 견적); 모듈별·런타임/개발용·하드웨어 ID/동글 라이선스 | [소프트웨어 페이지](https://www.pekatvision.com/products/software/) · [인수 발표](https://www.datalogic.com/eng/financial-data/press-releases/datalogic-acquires-pekat-vision-fnd-8048.html) (2026-12-17) |
| 19 | **Maddox AI** | Maddox AI (독일) | 운영 중 | 클라우드/온프레미스 웹 학습 + 에지 원클릭 배포 | 자동차·케이블·금속 제조 품질팀 | 결함 검출, 분류, 이상 탐지, Agentic 원인 분석 | 비공개(엔터프라이즈 B2B 구독/라이선스 견적) | [공식 사이트](https://www.maddox.ai/en/) · [전시 소개](https://sps.mesago.com/nuernberg/en/exhibitor-search.detail.html/maddox-ai-gmbh.html) (2026-12-17) |
| 20 | **DENK Vision AI / DENKnet** | DENKweit (독일) | 운영 중 | 클라우드 Hub 학습 + Docker(Protobuf)/C++ SDK 에지 실행 | 자동화 엔지니어, 기존 카메라 보유 공장 | 15장 소량 학습, 분할, 객체 검출, DENK-OCR | 비공개(엔터프라이즈 견적, Azure 마켓플레이스 등록) | [공식 제품](https://denkweit.com/en/denknet/vision-ai) · [IDS 연동 안내](https://en.ids-imaging.com/denknet.html) (2026-12-17) |
| 21 | **EthonAI Inspector (MAS)** | EthonAI (스위스) | 운영 중 | 엔터프라이즈 온프레미스/클라우드(Siemens 파트너십) | 다공장 전자·정밀 제조사 | 30~50장 정상 기반 인과 AI 이상·PCB 검사 및 근본 원인 분석 | 비공개(엔터프라이즈 계약) | [Siemens 제품 소개](https://www.siemens.com/en-us/products/ethon-industrial-ai-platform/) · [ETH Zurich 기사](https://partnerships.ethz.ch/news-and-events/news/data/2021/11/accessible-ai-for-manufacturing.html) (2026-12-17) |
| 22 | **LandingLens / LandingEdge** | LandingAI (미국) | 운영 중 | 클라우드/VPC 학습 + Windows/Linux/Docker/Jetson 에지 | 품질·자동화 엔지니어, ML 팀 | 분류, 객체 검출, 분할, 이상 탐지 | Free(1 프로젝트, 비상업), Visionary(3 프로젝트, 비상업), Enterprise(맞춤 견적·상업 배포) | [공식 제품](https://landing.ai/landinglens) · [요금 정책 공지](https://community.landing.ai/c/what-s-new/simplified-pricing-plans-model-downloads-and-more) (2026-12-17) |
| 23 | **CorteX / OptiX** | UnitX (미국) | 운영 중 | 소프트웨어 정의 조명(OptiX) + 에지 AI(CorteX) | 전기차 배터리·자동차·반도체·전자 제조 | 고속 2D/2.5D 다중 조명 결함 검출·소량 학습 | 비공개(하드웨어+소프트웨어 통합 견적) | [CorteX 페이지](https://www.unitxlabs.com/cortex/) · [OptiX 페이지](https://www.unitxlabs.com/optix/) (2026-12-17) |
| 24 | **VisionStream / VisionLink** | Elementary (미국) | 운영 중 | 하이브리드 클라우드-에지 카메라·기존 비전 연동 | CPG·자동차·의료기기 공장 | 자기학습형 결함 검출, 조립 검증, OCR | 비공개(구독/턴키 견적) | [VisionLink 보도](https://aithority.com/machine-learning/elementary-launches-vision-link-adding-ai-capabilities-to-existing-industrial-vision-systems/) · [보도자료](https://www.prnewswire.com/news-releases/elementary-launches-ai-that-teaches-itself-to-spot-manufacturing-defects-302484398.html) (2026-12-17) |
| 25 | **Neurala VIA** | Neurala (미국) | 운영 중 | 표준 CPU/에지 PC 온디바이스 실행 | 소량 샘플·GPU 없는 생산 라인 | 평생학습(L-DNN) 기반 양품 단독/소량 이상 탐지 및 분류 | 비공개(라이선스 문의) | [공식 사이트](https://www.neurala.com/) · [출시 보도](https://www.businesswire.com/news/home/20200611005138/en/Neurala-Announces-VIA-Software-to-Help-Manufacturers-Improve-Quality-Inspection-and-Adapt-to-Fluctuating-Consumer-Demand-Workforce-Availability) (2026-12-17) |
| 26 | **SolVision** | Solomon Technology (대만) | 운영 중 | Windows 산업용 PC + NVIDIA GPU (TensorRT 가속) | 비전 비전문가, 로봇 가이던스·AOI 엔지니어 | 1~5장 퓨샷 분할, 검출, 분류, OCR, 계수, 다중 GPU 병렬 추론 | 비공개(PoC 후 노드/런타임·개발용 별도 견적) | [공식 제품](https://www.solomon-3d.com/products/solvision/) · [카탈로그 PDF](https://www.solomon-3d.com/wp-content/uploads/2023_SolVision_Catalog_EN_0515_High.pdf) (2026-12-17) |
| 27 | **AISVision / AISVision 365** | ASUS IoT (대만) | 운영 중 | 온프레미스 툴킷 + 클라우드 네이티브 관리(365) | 스마트 팩토리, 산업용 PC 통합팀 | 결함 검출, 분류, 분할, 다중 현장 모델 배포 | 비공개(영업 견적) | [제품 페이지](https://www.asus.com/networking-iot-servers/aiot-industrial-solutions/ai-software-ai-platforms/aisvision/) · [AISVision 365 보도](https://www.prnewswire.com/apac/news-releases/asus-iot-launches-aisvision-365-302577993.html) (2026-12-17) |
| 28 | **AIDI** | 아추과기 Aqrose (중국) | 운영 중 | Windows PC 스튜디오 + C++/C# SDK 배포 | 3C·패널·반도체·배터리 AOI 엔지니어 | 분할(3px 미세결함), 검출, 분류, 비지도 이상, 위치, OCR, 조립검사 등 8개 모듈 | 비공개(수만 위안대 추정); 모듈별·등급별 USB 동글 라이선스 | [공식 제품](https://cn.aqrose.com/aidi.html) · [기술 소개](https://www.iteschina.com/zh-cn/products/details/22468) (2026-12-17) |
| 29 | **SMore ViMo** | 사모과기 SmartMore (중국) | 운영 중 | 클라우드-에지 통합(ViMo Deeplearning + Studio + IndustryGPT) | 3C·신에너지 대형 제조사 | 자연어 상호작용, AIGC 결함 생성, 분할·검출·OCR | 비공개(대기업 맞춤형 견적) | [공식 제품](https://cn.smartmore.com/products/vimo.html) · [공식 홈](https://cn.smartmore.com/) (2026-12-17) |
| 30 | **Mech-DLK** | 메카만덕 Mech-Mind (중국) | 운영 중 | Windows 스튜디오 + Mech-DLK C++/C# SDK | 자동차·리튬배터리·3C 비전/로봇 통합사 | 고속 위치결정, 객체 검출, 결함 분할, 인스턴스 분할, 분류 | 비공개(견적); SDK/런타임 라이선스 | [공식 매뉴얼](https://docs.mech-mind.net/zh/dlk-software-manual/latest/quick-facts/dlk.html) · [SDK 저장소](https://github.com/MechMindRobotics/mechdlk_sdk/blob/main/README_zh-CN.md) (2026-12-17) |
| 31 | **ManuVision** | 창신기지 AInnovation (중국) | 운영 중 | 산업용 온프레미스·에지 컴퓨터 비전 플랫폼 | 철강·3C·반도체·자동차 제조사 | 표면 결함 검출, 공정 품질 판별, 산업 특화 모델 | 비공개(엔터프라이즈 프로젝트 견적) | [회사 소개](https://www.chuangxin.com/blog/2-d) · [파트너 프로필](https://www.3ds.com/partners/partner-details/200000000459357_AINNOVATION_TECHNOLOGY_GROUP_CO_LTD) (2026-12-17) |
| 32 | **OneView** | Eigen Innovations (캐나다) | 운영 중 | OneView Cloud + OneView Edge (광학·열화상·3D 융합) | 사출성형·용접·압출 등 열공정 제조사 | 열화상+가시광 융합 결함 검출 및 공정 이상 모니터링 | 비공개(구독/엔터프라이즈 견적) | [공식 제품](https://eigen.io/one-view) · [마켓플레이스](https://www.aipartnerships.ai/marketplace/offering/eigen-innovations/) (2026-12-17) |

---

### 1.3 범주 B — 딥러닝 모듈을 탑재한 전통 머신비전 스위트 (11개)

| 번호 | 제품명 | 공급사 (국가) | 상태 | 배포 형태 | 대상 사용자 | 지원 과제 유형 | 공개 가격 / 라이선스 모델 | 출처 및 열람일 |
|---:|---|---|---|---|---|---|---|---|
| 33 | **HALCON + Deep Learning Tool (DLT)** | MVTec (독일) | 운영 중 | Windows/Linux/ARM 임베디드 라이브러리(C++/C#/Python) + DLT 무료/유료 에디션 | 전문 머신비전 개발자, OEM, SI | 룰 기반 2D/3D/계측/바코드 전체 + DL 분류·검출·분할·OCR·Global Context 이상 탐지 | 비공개(대리점 견적); DLT Free 무료, DLT Pro/OEM 영구 라이선스, HALCON Progress(구독)/Steady(영구) + 런타임 동글/CmContainer | [DLT 페이지](https://www.mvtec.com/products/deep-learning-tool) · [HALCON 라이선스](https://www.mvtec.com/products/halcon/editions-licensing) (2026-12-17) |
| 34 | **MERLIC** | MVTec (독일) | 운영 중 | Windows 노코드 스튜디오 + 런타임 (Siemens Industrial Edge 앱 지원) | 비전 비전문 자동화 엔지니어, 장비사 | 이미지 중심 easyTouch 설정, 룰 기반 계측/정렬 + DL 이상·Global Context·분류·검출 | 비공개(대리점 견적); MERLIC 표준 / MERLIC Professional(DL·커스텀 툴 포함) 패키지 분리 | [제품 페이지](https://www.mvtec.com/products/merlic) · [라이선스 안내](https://www.mvtec.com/products/merlic/licensing) (2026-12-17) |
| 35 | **VisionMaster (VM)** | 해강로봇 Hikrobot (중국) | 운영 중 | Windows 플로우차트 스튜디오 + C++/C# SDK | 중국·글로벌 SI, 자동화 설비사 | 140+ 룰 기반 툴(정렬·측정·바코드) + DL 분할·분류·검출·OCR·비지도 이상 | 기본형 동글(VM-6200) 저가 보급(약 1천 위안대 유통 사례), DL 포함 고급 동글(VM-7200) 수천~1만 위안대 이상 | [공식 제품](https://www.hikrobotics.com/cn/machinevision/visionmaster/) · [매뉴얼 PDF](https://www.miiteec.org.cn/ueditor/php/upload/file/20190710/VisionMaster%E7%AE%97%E6%B3%95%E5%B9%B3%E5%8F%B0%E7%94%A8%E6%88%B7%E6%89%8B%E5%86%8CV3.0.2.pdf) (2026-12-17) |
| 36 | **Zebra Aurora Vision Studio + Deep Learning** | Zebra Technologies (미국·폴란드) | 2021 Adaptive Vision 인수 후 운영 중 | Windows 데이터플로우 노코드 스튜디오 + C++/.NET 런타임 | 공장 자동화 엔지니어, SI | 룰 기반 정밀 계측/로봇 가이던스 + DL 분류·특징/결함 검출·이상 탐지·분할·OCR | 비공개(영업/대리점 견적); Studio/Runtime 및 DL 애드온 라이선스 | [DL 브로슈어 PDF](https://www.zebra.com/content/dam/zebra_dam/en/brochure/portfolio/aurora-deep-learning-brochure-letter-en-us.pdf) · [인수·업데이트 기사](https://www.vision-systems.com/software/article/55135856/zebra-technologies-adds-new-deep-learning-tools-to-machine-vision-software-suite) (2026-12-17) |
| 37 | **Matrox MIL X** | Zebra Technologies (미국·캐나다) | 2022 Matrox Imaging 인수 후 운영 중 | Windows/Linux C++/C#/Python SDK + 프레임그래버 결합 | 고성능 검사장비 OEM, 개발자 | 고속 프레임그래버 룰 기반 비전 + Matrox Deep Learning 분류·분할 | 비공개(영업 문의); 개발자/런타임 라이선스 | [인수 보도](https://www.zebra.com/ap/en/about-zebra/newsroom/press-releases/2022/zebra-technologies-completes-acquisition-of-matrox-imaging.html) · [통합 안내](https://integrys.com/2025/08/14/zebra-matrox-imaging-unified-vision-for-industrial-strength-machine-vision/) (2026-12-17) |
| 38 | **Sherlock 8 & Astrocyte** | Teledyne Vision Solutions (미국·캐나다) | 운영 중 | Windows 노코드 Sherlock + Astrocyte DL 학습 GUI | 자동화 설비사, 비전 엔지니어 | 룰 기반 측정·바코드·정렬(Sherlock) + 분류·이상·검출·분할(Astrocyte) | 비공개(대리점 견적); Astrocyte/Sherlock 라이선스 | [Sherlock 페이지](https://www.teledynevisionsolutions.com/en-ca/products/sherlock/) · [DL 솔루션](https://www.teledynevisionsolutions.com/solutions/machine-vision/deep-learning-ai/) (2026-12-17) |
| 39 | **Open eVision Deep Learning Bundle** | Euresys / Allied Vision (벨기에) | 운영 중 (v26.10부터 eVision 명칭 전환) | Windows/Linux C++·C# 라이브러리 + 무료 GUI Studio | OEM, 머신비전 소프트웨어 개발자 | EasyClassify, EasySegment, EasyLocate, EasyDeepOCR + 전통 룰 기반 라이브러리 | 비공개(대리점 견적); 번들·모듈별 동글/런타임 라이선스, 학습 GUI는 무료 동봉 | [Deep Learning 번들](https://www.euresys.com/en/products/bundle/deep-learning-bundle/) · [온라인 문서](https://documentation.euresys.com/Products/OPEN_EVISION/OPEN_EVISION_22_04/ko-kr/Content/03_Using/5_Deep_Learning/1_EasyDeepLearning/Deep_Learning_Studio_and_Additional_Resources.htm) (2026-12-17) |
| 40 | **Vision Builder AI (VBAI)** | Emerson / NI (미국) | 인수 후 운영 중 | Windows/NI 리얼타임 타겟 메뉴 기반 노코드 환경 | 테스트·계측·자동화 엔지니어 | 패턴 매칭, OCR, 캘리퍼 측정, 분류, I/O·PLC 직접 연동 | 비공개(유통/대리점 견적) | [다운로드/문서](https://www.ni.com/en/support/downloads/software-products/download.vision-builder-for-automated-inspection.html) · [시작 가이드](https://www.teledynevisionsolutions.com/support/support-center/application-note/iis/getting-started-with-ni-vision-builder-for-automatic-inspection/) (2026-12-17) |
| 41 | **VisionWARE** | 능운광 Luster LightTech (중국) | 운영 중 | 온프레미스 PC 플랫폼(AI + 룰 하이브리드) | 디스플레이·인쇄·전자 대형 제조사 | 고정밀 정렬·측정 + 딥러닝 결함 검출·분류 | 비공개(장비·프로젝트 견적) | [기술 보도](https://www.lusterinc.com/%E3%80%8Cai%E8%A7%84%E5%88%99%E3%80%8D%E8%B5%8B%E8%83%BD%E8%A7%86%E8%A7%89%E5%88%B6%E9%80%A0%EF%BC%8Cvisionware%E5%BA%95%E5%B1%82%E7%AE%97%E6%B3%95%E5%86%8D%E5%8D%87%E7%BA%A7%EF%BC%81/) · [회사 소개](https://www.lusterinc.com/about-lusterinc/company-profile/about/) (2026-12-17) |
| 42 | **Smart3** | 오프터 OPT Machine Vision (중국) | 운영 중 | Windows 제로코드 드래그앤드롭 비전 플랫폼 | 3C·리튬배터리·자동차 부품 통합사 | 2D·3D 비전·딥러닝 결합 다공정 흐름 구성 | 비공개(영업/대리점 견적) | [공식 제품](https://www.optmv.net/content/details83_36021.html) · [OPT 홈](http://www.optmv.com/) (2026-12-17) |
| 43 | **Common Vision Blox (CVB)** | Stemmer Imaging (독일) | 운영 중 | Windows/Linux 하드웨어 독립 SDK (C++/C#/Python) | 비전 시스템 빌더, OEM | 고속 영상 수집·처리 파이프라인 + 서드파티/내장 DL 추론 통합 | 비공개(개발/런타임 라이선스 견적) | [소프트웨어 페이지](https://www.stemmer-imaging.com/en/products/software) (2026-12-17) |

---

### 1.4 범주 C — 온디바이스 AI 스마트 카메라 및 비전 센서 (10개)

| 번호 | 제품명 | 공급사 (국가) | 상태 | 배포 형태 | 대상 사용자 | 지원 과제 유형 | 공개 가격 / 라이선스 모델 | 출처 및 열람일 |
|---:|---|---|---|---|---|---|---|---|
| 44 | **CV-X Series** | Keyence (일본) | 운영 중 | 전용 다중 카메라 비전 컨트롤러(IP20) + LumiTrax 조명 | 공장 자동화/PLC 엔지니어 | 룰 기반 고정밀 계측·OCR + AI 스크래치/이물 판별(LumiTrax 결합) | 비공개(담당 영업사원 직접 견적 전용, 부가 모듈·전용 케이블 유상) | [CV-X 매뉴얼](https://www.keyence.eu/support/user/cv-x/manual/) · [적용 사례](https://www.keyence.com/products/vision/applications/identification-and-connector-inspection.jsp) (2026-12-17) |
| 45 | **IV4 Series** | Keyence (일본) | 운영 중 | 온디바이스 AI 내장 일체형 스마트 비전 센서 | 초보 현장 작업자, 설비 보전팀 | 기준 이미지 기반 유무 판정, AI Identify, 카운트, 학습 OCR | 비공개(영업사원 견적 전용) | [제품 페이지](https://www.keyence.com/products/vision/vision-sensor/iv4/) · [가격 문의 안내](https://www.keyence.com/products/vision/vision-sensor/iv4/get-pricing/) (2026-12-17) |
| 46 | **In-Sight 2800 / 3800 / SnAPP** | Cognex (미국) | 운영 중 | 온디바이스 엣지 러닝(Edge Learning) 스마트 카메라 | 현장 엔지니어, 생산라인 보전팀 | 몇 장 예제 기반 고속 분류, 조립 검증, OCR, 바코드, 21 CFR Part 11 지원(지원 기종) | 비공개(영업/대리점 견적); 하드웨어 모델·툴 티어별 구매 | [In-Sight 3800](https://www.cognex.com/en/products/2d-machine-vision-systems/in-sight-3800) · [In-Sight 2800](https://www.cognex.com/en/products/2d-machine-vision-systems/in-sight-2800) · [SnAPP 사례](https://sentinel-vision.com/project/in-sight-snapp/) (2026-12-17) |
| 47 | **OV20i / OV80i** | Overview.ai (미국) | 운영 중 | NVIDIA Jetson 내장 일체형 스마트 카메라 + 브라우저 UI + 내장 Node-RED | 비전 비전문 공장 자동화 엔지니어 | 분류, 픽셀 결함 분할(OV80i 미세 결함 <0.1% FOV), PLC 연동 | 공개 단품가: OV10i 약 $4,450, OV20i 약 $9,450, OV80i 약 $13,450~$14,450 (기본 소프트웨어 구독 없음) | [OV20i](https://www.overview.ai/products/ov20i/) · [OV80i](https://www.overview.ai/products/ov80i/) · [가격 가이드](https://hokai.io/hub/tools/overview-ai) (2026-12-17) |
| 48 | **FH Series (AI Fine Matching)** | Omron (일본) | 운영 중 | 전용 FH 비전 컨트롤러 내 AI 탑재(별도 GPU 박스 불필요) | FA·전자·자동차 설비 엔지니어 | 정상 편차 허용 + 미지 결함 검출(과검출 억제), 로봇 비전·계측 | 비공개(대리점 견적) | [제품 페이지](https://industrial.omron.eu/en/products/fh-vision-system) · [US 제품군](https://automation.omron.com/en/us/products/family/FH) (2026-12-17) |
| 49 | **Inspector83x / SICK Nova** | SICK (독일) | 운영 중 | 쿼드코어+온보드 AI 가속기 내장 2D 비전 센서(웹 UI + dStudio 클라우드) | 공장 라인 엔지니어, SI | 온디바이스 예제 티칭(Teach-in) 결함·분류 + Lua 커스텀 툴 확장 | 비공개(영업 견적) | [제품 카탈로그](https://www.sick.com/ae/en/catalog/products/machine-vision-and-identification/machine-vision/inspector83x/c/g584000) · [한국어 안내](https://www.sick.com/kr/ko/catalog/products/machine-vision-and-identification/machine-vision/inspector83x/inspector83x/c/g584000?tab=overview) (2026-12-17) |
| 50 | **IDS NXT ocean / lighthouse** | IDS Imaging (독일) | 운영 중 | 클라우드 학습(lighthouse) + 전용 AI 코어(deep ocean core) 카메라 온보드 추론 | 임베디드 비전 개발자, 중소 제조사 | 분류, 객체 검출(카메라 자체 추론, DENKnet 등 통합 가능) | 비공개(카메라 하드웨어 + lighthouse 클라우드 사용료) | [제품 안내 PDF](https://www.speedsolutiongroup.com/images/image/ids-nxt/IDS_NXT_ocean_EN_2020-05.pdf) · [브로슈어](https://www.photonics.com/Products/IDS-NXT-ocean-AI-for-Vision-Tasks/pr65208) (2026-12-17) |
| 51 | **pylon AI / vTools** | Basler (독일) | 운영 중 | PC·에지 pylon Workbench 내 플러그인 모듈(ONNX 가져오기도 지원) | 카메라 구매 개발자, OEM | 객체 검출, 분류, 시멘틱/인스턴스 분할 + 룰 기반 전처리 결합 | 모듈별 유료 라이선스(Basler 웹샵/대리점 견적) | [pylon AI 문서](https://docs.baslerweb.com/introduction-to-pylon-ai) · [인스턴스 분할 툴](https://www.baslerweb.com/en/shop/pylon-vtool-instance-segmentation/) (2026-12-17) |
| 52 | **VISOR Object AI** | SensoPart (독일) | 운영 중 | 초소형 스마트 비전 센서 내장 AI 분류기 | 조립·부품 유무·선별 라인 작업자 | 표면 반사/변형에 강한 AI 기반 객체 유무·분류 검출 | 비공개(유통사 견적) | [공식 제품](https://www.sensopart.com/en/products/vision-sensors/visor-object/visor-object-ai/) · [파트너 소개](https://www.automationinc.com/sensopart-visor-object-ai) (2026-12-17) |
| 53 | **AITRIOS / IMX500** | Sony Semiconductor (일본) | 운영 중 | 이미지 센서 칩 내부 NPU 직접 추론 + AITRIOS 에지 AI 관리 플랫폼 | IoT·스마트 팩토리·임베디드 개발자 | 센서 레벨 초저지연 추론·분류·객체 검출(카메라 대역폭 절감) | 비공개(엔터프라이즈 플랫폼 과금 + 센서/모듈 단가) | [IMX500 스펙](https://www.aitrios.sony-semicon.com/edge-ai-devices/imx500) · [생태계 소개](https://www.novisign.com/hardware/digital-signs-tv/sony/sony-aitrios/) (2026-12-17) |

---

### 1.5 범주 D — 클라우드·엔터프라이즈 비전 플랫폼 (6개)

| 번호 | 제품명 | 공급사 (국가) | 상태 | 배포 형태 | 대상 사용자 | 지원 과제 유형 | 공개 가격 / 라이선스 모델 | 출처 및 열람일 |
|---:|---|---|---|---|---|---|---|---|
| 54 | **IBM Maximo Visual Inspection (MVI / MVI Edge)** | IBM (미국) | 운영 중 | Red Hat OpenShift(온프레미스/하이브리드) + MVI Edge(RHEL/Ubuntu Docker) | 글로벌 대기업 품질·설비 보전(EAM) 팀 | 분류, 객체 검출, 분할, 이상 탐지, 비디오 액션, MVI Mobile | MAS AppPoints 풀 기반(프리미엄 AI 티어 차감, 엔터프라이즈 계약) | [공식 문서](https://www.ibm.com/docs/en/masv-and-l/cd?topic=a-maximo-visual-inspection) · [MVI Edge 문서](https://www.ibm.com/docs/en/masv-and-l/cd?topic=tools-maximo-visual-inspection-edge) (2026-12-17) |
| 55 | **Google Cloud Visual Inspection AI** | Google Cloud (미국) | 운영 중(Vertex AI·MDE 연계) | 클라우드 학습 + 컨테이너 솔루션 아티팩트(Solution Artifacts) 에지 배포 | 대규모 클라우드·MDE 도입 제조사 | 조립 누락(Assembly), 표면 결함(Cosmetic), 양품 이상(Anomaly) | 솔루션별 카메라 스트림당 월 약 $100 + 학습 노드 시간당 약 $2.00 | [가격 페이지](https://cloud.google.com/products/vision-ai/pricing) · [서비스 약관](https://cloud.google.com/terms/service-terms/index-20240715) (2026-12-17) |
| 56 | **Industrial Edge Visual Inspection Cockpit (VIC)** | Siemens (독일) | 운영 중(2024 Inspekto 인수 포함) | Siemens Industrial Edge 에지 앱 + S7 PLC 폐루프 제어 | 다국적 소비재·자동차 공장(P&G 사례 등) | 시멘틱 세그멘테이션 기반 표면 결함 검출, MVTec/EthonAI 등 파트너 앱 연계 | 비공개(Siemens Industrial Edge 앱 구독/기업 계약) | [공식 문서](https://docs.industrial-operations-x.siemens.cloud/r/en-us/1.1.0/visual-inspection-cockpit-and-engineering-tool/introduction/about-visual-inspection-cockpit-and-engineering-tool) · [VIC 소개](https://www.siemens.com/en-us/company/artificial-intelligence/industrial-ai/visual-inspection-cockpit-edge/) (2026-12-17) |
| 57 | **FactoryTalk Analytics VisionAI** | Rockwell Automation (미국) | 운영 중 | 온프레미스/에지 + Rockwell PLC·MES(FactoryTalk) 직접 통합 | 북미·글로벌 Rockwell 자동화 고객 | 노코드 결함 검출, 분류, 근본 원인 분석, VisionLink 서드파티 카메라 통합 | 비공개(Rockwell 영업/대리점 견적) | [공식 제품](https://www.rockwellautomation.com/en-us/products/software/factorytalk/analytics-visionai.html) · [스펙 PDF](https://literature.rockwellautomation.com/idc/groups/literature/documents/sp/ftalk-sp024_-en-p.pdf) (2026-12-17) |
| 58 | **Baidu EasyDL 工业质检** | 바이두 Baidu (중국) | 운영 중 | 퍼블릭 클라우드·사설 서버·EdgeBoard 하드웨어 배포 | 중국 중소·대형 제조사 엔지니어 | PaddlePaddle 기반 노코드 분류·검출·분할·표면 결함 검사 | 클라우드 호출/학습 종량제 + 사설 서버/EdgeBoard 라이선스 | [공식 문서](https://ai.baidu.com/ai-doc/EASYDL/Ul3ubb1u9) · [Paddle 발표](https://www.paddlepaddle.org.cn/support/news?action=detail&id=2984) (2026-12-17) |
| 59 | **Huawei Cloud ModelArts 工业质检** | 화웨이 Huawei Cloud (중국) | 운영 중 | 클라우드 분산 학습 + 클라우드-에지 협업 배포 | 전자·자동차·철강 대규모 제조사 | 오토러닝 기반 이미지 분류·객체 검출·전수 품질 선별 | 클라우드 종량제 + 엔터프라이즈 엣지 계약 | [솔루션 페이지](https://e.huawei.com/cn/industries/manufacturing/production-and-supply/ai-quality-inspection) · [기술 문서](https://support.huaweicloud.com/hzciq-mnft/hzciq_01.html) (2026-12-17) |

---

### 1.6 범주 E — 제조 MLOps·데이터·라벨링 플랫폼 (6개)

| 번호 | 제품명 | 공급사 (국가) | 상태 | 배포 형태 | 대상 사용자 | 지원 과제 유형 | 공개 가격 / 라이선스 모델 | 출처 및 열람일 |
|---:|---|---|---|---|---|---|---|---|
| 60 | **Roboflow Enterprise (Workflows + Inference)** | Roboflow (미국) | 운영 중 | 클라우드/VPC 학습 + Docker/Jetson/K8s 자체 호스팅 Inference | ML 엔지니어, 스마트팩토리 개발팀 | 검출(YOLO/RF-DETR), 분할, 분류, SAM2·CLIP·OCR·Modbus/OPC UA 워크플로 블록 체이닝 | Core 월 $79~$99~ 수준 / Enterprise 크레딧·사용량 기반 맞춤 견적(VPC·PLC 게이트웨이 포함) | [요금 페이지](https://roboflow.com/pricing) · [엔터프라이즈 블록 문서](https://docs.roboflow.com/workflows/blocks/blocks/enterprise) (2026-12-17) |
| 61 | **Superb Platform (ZERO)** | Superb AI (한국·미국) | 운영 중 | 클라우드·엔터프라이즈 배포 (산업 파운데이션 모델 ZERO) | 제조·물류 비전 ML 팀 | 퓨샷/제로샷 이상 탐지, 합성 결함 생성, OCR·바코드 분류, 데이터 큐레이션 | 비공개(엔터프라이즈 구독/크레딧 견적) | [제조 솔루션](https://superb-ai.com/ko/solutions/manufacturing) · [물류 솔루션](https://superb-ai.com/en/solutions/logistics) (2026-12-17) |
| 62 | **FiftyOne Enterprise** | Voxel51 (미국) | 운영 중 | 오픈소스 코어 + 온프레미스/VPC 엔터프라이즈 서버 | 비전 AI 연구/데이터 큐레이션 팀 | 임베딩 유사도 탐색, 오라벨 자동 탐지, 3D 포인트클라우드·MVTec 이상 평가 | 오픈소스(코어) / Enterprise 유료 견적 | [제조 페이지](https://voxel51.com/industries/manufacturing) · [엔터프라이즈 비교](https://voxel51.com/compare/voxel51-vs-fiftyone) (2026-12-17) |
| 63 | **Encord** | Encord (영국·미국) | 운영 중 | 클라우드·VPC 멀티모달 데이터 개발 플랫폼 | 로보틱스·물리 AI·제조 비전 팀 | 비디오/멀티센서(RGB·Depth·LiDAR) 라벨링, AI 에이전트 큐레이션 | 비공개(엔터프라이즈 구독 견적) | [공식 홈](https://encord.com/) · [3D 워크플로](https://encord.com/webinar/3d-data-workflows/) (2026-12-17) |
| 64 | **Labelbox** | Labelbox (미국) | 운영 중 | 클라우드 엔터프라이즈 데이터 엔진(P&G 등 도입) | 대기업 데이터·MLOps 팀 | 이미지·비디오 어노테이션, 모델 오류 분석, W&B 연동 파인튜닝 루프 | 사용량·시트 기반 상용/엔터프라이즈 요금제 | [P&G 사례](https://labelbox.com/customers/proctor-and-gamble-customer-story/) · [결함 검출 가이드](https://labelbox.com/guides/how-to-build-defect-detection-models-to-improve-visual-quality-inspection/) (2026-12-17) |
| 65 | **Instrumental** | Instrumental (미국) | 운영 중(Siemens 파트너) | 에지 스테이션 + 클라우드 디지털 스레드 분석 플랫폼 | 전자제품 조립·NPI(신제품 도입) 엔지니어 | 생산 전수 광학 기록 + 테스트 데이터 연계 근본 원인 분석 | 비공개(엔터프라이즈 연간 구독) | [공식 사이트](https://instrumental.com/) · [Siemens 소개](https://www.siemens.com/en-us/products/instrumental/) (2026-12-17) |

---

### 1.7 범주 F — 오픈소스 기반 스택 및 오픈코어 플랫폼 (6개)

| 번호 | 제품명 | 공급사/재단 (국가) | 상태 | 배포 형태 | 대상 사용자 | 지원 과제 유형 | 공개 가격 / 라이선스 모델 | 출처 및 열람일 |
|---:|---|---|---|---|---|---|---|---|
| 66 | **Intel Geti™** | Intel / Open Edge Platform (미국) | 오픈소스화(Apache-2.0) + 상용 병행 | 온프레미스 K8s/K3s/Docker/MSIX 서버 + OpenVINO 배포 | 사내 AI 팀, 도메인 전문가(SME), OEM | 분류, 검출, 인스턴스·시멘틱 분할, 이상 탐지(STFPM/PADIM), 태스크 체이닝, 능동 학습 | 코어 소스 Apache-2.0 무료 공개; Intel Geti Pro 상용 1년 기업 지원 계약 병행 | [GitHub 저장소](https://github.com/open-edge-platform/geti) · [공식 문서](https://docs.geti.intel.com/) · [상용 오퍼링](https://a5it.com/product/intel-intel-geti-platform-professional-software-1-year-contract-enterprise/GETISWPROPLUSY1) (2026-12-17) |
| 67 | **Anomalib & OpenVINO Training Extensions (OTX)** | Intel / Open Edge Platform (미국) | 활발히 운영 중 | Python CLI/API 프레임워크 (PyTorch/Lightning + OpenVINO) | 딥러닝 엔지니어, 비전 플랫폼 개발자 | 이상 탐지(PatchCore, PaDiM, EfficientAd 등), 분류·검출·분할 학습 및 IR 변환 | Apache-2.0 (단, 사전학습 백본 가중치별 제3자 조건 별도 확인 필요) | [Anomalib 라이선스](https://github.com/open-edge-platform/anomalib/blob/main/LICENSE) · [OTX 라이선스](https://github.com/openvinotoolkit/training_extensions/blob/develop/LICENSE) (2026-12-17) |
| 68 | **CVAT** | CVAT.ai (미국/글로벌) | 활발히 운영 중 | Docker 자체 호스팅 / SaaS 클라우드 | 라벨링 팀, ML 엔지니어 | 박스, 다각형, 마스크, 3D·비디오 어노테이션, 자동 라벨링 연동 | 코어 MIT 오픈소스; SSO/고급 보안 기능은 유료 Enterprise/클라우드 플랜 | [공식 문서](https://docs.cvat.ai/docs/getting_started/overview/) · [MIT 라이선스](https://github.com/cvat-ai/cvat/blob/develop/LICENSE) (2026-12-17) |
| 69 | **Label Studio** | HumanSignal (미국) | 활발히 운영 중 | Python/Docker 자체 호스팅 / Enterprise | 데이터 사이언스 팀, 라벨링 운영팀 | 다중 모달 어노테이션, ML 백엔드 사전 라벨링 | 오픈소스 코어 무료; RBAC·LDAP/SCIM·합의 관리는 유료 Enterprise | [관리자 가이드](https://labelstud.io/guide/admin_manage) · [Enterprise 기능](https://labelstud.io/guide/enterprise_features) (2026-12-17) |
| 70 | **PaddleOCR / PaddleX** | Baidu (중국) | 활발히 운영 중 | Python 로컬/서버/엣지 파이프라인(v3.x) | OCR·경량 비전 개발자 | 다국어 OCR(PP-OCRv5), 객체 검출, 분할, 분류 로우코드 파이프라인 | Apache-2.0 (오픈소스, 배포 시 가중치 고지 준수) | [PaddleX GitHub](https://github.com/paddlepaddle/paddlex) · [PaddleOCR 문서](http://www.paddleocr.ai/main/en/version3.x/paddleocr_and_paddlex.html) (2026-12-17) |
| 71 | **OpenMMLab (MMDetection 등)** | OpenMMLab (중국) | 유지보수 둔화 | Python 연구·학습 프레임워크 | 연구자, 커스텀 비전 개발자 | 검출, 분할, 회전 검출(MMRotate) | Apache-2.0 (단, 2023년 말 핵심 인물 별세 이후 2024~2025년 릴리스·호환성 정체) | [커뮤니티 논의](https://github.com/open-mmlab/mmdetection/discussions/11815) · [이슈 현황](https://github.com/open-mmlab/mmdetection/issues/12405) (2026-12-17) |

---

### 1.8 범주 G — 9대 산업별 수직(Vertical) 외관검사 전문 벤더 (11개)

| 번호 | 제품명 | 공급사 (국가) | 주력 산업 | 배포 형태 | 지원 과제 및 차별화 기술 | 공개 가격 / 라이선스 모델 | 출처 및 열람일 |
|---:|---|---|---|---|---|---|---|
| 72 | **Kronos / Orbotech AOI** | KLA (미국·이스라엘) | **반도체·첨단패키징·PCB·FPD** | 팹/라인 인라인 대형 검사장비 + AI DefectWise | 3D IC·팬아웃 웨이퍼/기판·디스플레이 고해상도 결함 검사·분류 (2019 Orbotech $3.4B 인수 통합) | 비공개(장비 일체 수억~수십억 원대 B2B 계약) | [Kronos 제품](https://www.kla.com/products/packaging-manufacturing/wafer-inspection-and-metrology-for-advanced-packaging) · [Orbotech 인수](https://ir.kla.com/news-events/press-releases/detail/59/kla-completes-acquisition-of-orbotech-ltd) (2026-12-17) |
| 73 | **Eagle Series** | Camtek (이스라엘) | **반도체·IC 기판** | 웨이퍼·패키징 인라인 2D/3D 검사기 | 범프 3D 계측, 미세 2D 결함 검사 및 AI 분류 | 비공개(장비 납품 견적) | [제품 페이지](https://www.camtek.com/products/eaglet-i/) (2026-12-17) |
| 74 | **Zenith & KSMART** | 고영테크놀러지 (한국) | **PCB / SMT AOI·SPI** | 3D AOI·SPI 장비 + KSMART AI 소프트웨어 | 그림자/반사 제거 3D 솔더 측정 + AI 자동 티칭(KAP)·가성불량 제거(Smart Review) | 비공개(장비+솔루션 B2B 견적) | [Zenith 제품](https://kohyoung.com/kr/zenith/) · [KSMART 보도](https://biz.chosun.com/it-science/ict/2025/03/31/MC54ZKDDG5BARO452DUCDI5MGY/) (2026-12-17) |
| 75 | **vVision & vAI ProVision** | Viscom (독일) | **PCB / 전장 3D AOI·AXI** | 3D 광학/X선 검사기 내장 소프트웨어 | E-CAD 기반 수 분 내 검사 프로그램 자동 생성 및 3D·AI 오검지 저감 | 비공개(장비·옵션 견적) | [vVision](https://www.viscom.com/solutions/software/vvision/) · [vAI](https://www.viscom.com/solutions/software/vai/) (2026-12-17) |
| 76 | **3D AOI & INTELLI-PRO AI** | MIRTEC / Pemtron (한국) | **PCB·반도체·이차전지** | 다중 투영 3D 모아레 AOI 장비 + AI 소프트웨어 | 다방향 프로젝션 3D 형상 + 딥러닝 가성불량 억제(참고: 양사 별개 경쟁사) | 비공개(장비 납품 견적) | [MIRTEC AI](https://www.mirtec.com/en/m/AISolutions.php) · [Pemtron 3D AOI](https://pemtron.com/en/technology/aoi) (2026-12-17) |
| 77 | **HB테크놀러지 AI AOI** | HB테크놀러지 (한국) | **디스플레이·유리기판·이차전지** | 인라인 초미세 광학 검사·리페어 장비 | 0.4µm급 디스플레이·유리기판 미세 결함 검출 + AI 자동 수리 연계 | 비공개(대형 장비 발주) | [제품 페이지](http://www.hbtechnology.co.kr/contents/?addr=10) · [뉴스 보도](https://www.pinpointnews.co.kr/news/articleView.html?idxno=450671) (2026-12-17) |
| 78 | **DIT AI 외관검사 / AVI** | 디아이티 (한국) | **디스플레이·반도체·이차전지·자동차 도장** | 레이저/비전 인라인 검사장비 + 자체 AI 분류 | 차체 흔들림 보정 도장 결함 검사 및 웨이퍼/배터리 AVI | 비공개(장비 납품 견적) | [공식 사이트](http://www.okdit.co.kr/) · [AVI 솔루션](http://www.okdit.co.kr/aoi/solution03.php) (2026-12-17) |
| 79 | **CoPick3D / CleVis** | 클레 CLE Robotics (한국) | **자동차 차체·조립** | 3D 카메라 + 비전 소프트웨어(현대·기아 양산 적용) | 어두운 물체·실러 도포·유리 형상 3D 인식 및 조립 검사 | 비공개(프로젝트/장비 견적) | [공식 사이트](https://clerobotics.com/) · [보도자료](https://zdnet.co.kr/view/?no=20251216234127) (2026-12-17) |
| 80 | **TOMRA LUCAi** | TOMRA Food (노르웨이/글로벌) | **식품 광학 선별** | 고속 광학·초분광 선별기 + 에지 AI 탑재 | 과일·견과류·채소 초당 수천 개 이물·부패·품종 실시간 선별 | 비공개(선별기 장비 일체 견적) | [LUCAi 기술](https://www.tomra.com/food/tomra-food-technology/lucai) · [도입 기사](https://www.foodengineeringmag.com/articles/103257-tomra-introduces-4c-sorter-with-lucai-deep-learning) (2026-12-17) |
| 81 | **Seidenader Inspection / Antares AI-GO** | Körber (독일) / Antares Vision (이탈리아) | **제약·바이오** | 주사제·바이알·블리스터 초고속 인라인 검사기 | 미립자·기포·유리 파편·밀봉 불량 검사, 21 CFR Part 11/GAMP 5 규제 대응(참고: 양사 별개 경쟁사) | 비공개(GMP 밸리데이션 포함 장비 발주) | [Körber 검사](https://www.koerber.com/en/solutions/parenteral-and-solids-processing/inspection) · [Antares AI-GO](https://antaresvisiongroup.com/pressrelease/antares-vision-group-presents-ai-go-the-artificial-intelligence-that-is-revolutionizing-visual-inspection-controls/) (2026-12-17) |
| 82 | **ISRA VISION / Uster Fabriq Vision** | Atlas Copco (독일) / Uster (스위스) | **철강·연속 웹 / 섬유·직물** | 초고속 라인스캔 연속 웹 시스템(Parsytec/EVS 계보) | 열연·냉연 강판·배터리 전극 고속 라인스캔 결함(ISRA) / 직물 실시간 결함 매핑(Uster)(참고: 양사 별개) | 비공개(대형 라인스캔 턴키 계약) | [ISRA VISION](https://www.isravision.com/en-en) · [Uster Fabriq 데이터시트](https://www.uster.com/fileadmin/user_upload/1899-e-USTER_DATENBLATT_EVS_FABRIQ_VISION_final.pdf) (2026-12-17) |

---

### 1.9 범주 H — 단종·해산·피벗·흡수 소멸 사례 (6개 별도 항목 및 시장 통합 요약)

범주 A~G와 별개로, 서비스가 종료되었거나 단독 제품이 피인수·소멸되어 **제품 전략 수립 시 반드시 참고해야 하는 실패·통합 사례 6건**을 별도 번호(83~88번)로 기록합니다.

| 번호 | 제품명 | 원 공급사 (국가) | 최종 상태 및 시점 | 중단·피벗·피인수 사유 및 시장 교훈 | 출처 및 열람일 |
|---:|---|---|---|---|---|
| 83 | **Amazon Lookout for Vision** | AWS (미국) | **서비스 완전 종료** (2024-10 신규 중단 → 2025-10-31 EOL) | 클라우드 종량제 중심 모델이 저지연·보안 폐쇄망·카메라/PLC 직접 연동을 요구하는 공장 현장과 불일치, SageMaker 등 범용 파이프라인으로 전환 | [AWS 종료 공식 문서](https://docs.aws.amazon.com/general/latest/gr/full_shutdown_services.html) · [마이그레이션 분석](https://roboflow.com/blog/aws-lookout-for-vision-migration) (2026-12-17) |
| 84 | **Azure AI Custom Vision** | Microsoft (미국) | **은퇴 공고** (2028-09-25 API·포털 종료 예정) | 단일 목적 범용 비전 PaaS의 수익성·유지비 한계로 Azure ML AutoML 및 통합 Foundry로 강제 이관 | [Microsoft 공식 공지](https://learn.microsoft.com/en-us/azure/ai-services/custom-vision-service/whats-new) · [대체 분석](https://roboflow.com/blog/azure-custom-vision-deprecation) (2026-12-17) |
| 85 | **SuaKIT** | SUALAB (한국) | **피인수·흡수** (2019-10 Cognex 약 $1.95억 인수) | 딥러닝 정밀 검사 기술력을 인정받아 글로벌 1위 비전 기업에 흡수, 단독 브랜드는 VisionPro Deep Learning High Detail 모드로 통합 소멸 | [인수 보도](https://www.vision-systems.com/boards-software/article/14069603/cognex-acquires-sualab) · [금액 확인](https://www.globalcosmeticsnews.com/cognex-acquires-south-korean-ai-startup-sualab-in-195-million-deal/) (2026-12-17) |
| 86 | **LeapMind (DeLTA-Lite / Efficiera)** | LeapMind (일본) | **회사 해산** (2024-07-31 해산 및 청산 절차) | 초저전력 엣지 AI 및 양자화 가속 IP의 상용 수익화 지연과 재무 리스크를 극복하지 못하고 자발적 해산 | [ITmedia 기사](https://monoist.itmedia.co.jp/mn/articles/2407/22/news071.html) (2026-12-17) |
| 87 | **DarwinAI** | DarwinAI (캐나다) | **피인수·비공개화** (2024년 초 Apple 인수) | PCB 제조 품질검사 및 모델 경량화 기술 보유 스타트업이었으나 Apple의 온디바이스 AI 조직으로 흡수되며 산업용 단독 상용 판매 사실상 종료 | [TechCrunch 보도](https://techcrunch.com/2024/03/14/apple-acquires-ai-startup-specializing-in-overlooking-manufacturing-components/) · [SiliconANGLE](https://siliconangle.com/2024/03/14/report-apple-quietly-acquired-ai-powered-quality-assurance-startup-darwinai/) (2026-12-17) |
| 88 | **Scortex / Inspekto / V7 Darwin** | Scortex (프랑스) · Inspekto (독일) · V7 (영국) | **피인수 2건 / 피벗 1건** | ① Scortex는 2022-05 품질관리 기업 TRIGO에 인수(Spark 키트 편입), ② Inspekto는 2024-02 Siemens에 인수(Industrial Edge 통합), ③ V7은 비전 라벨링(`Darwin`)에서 기업 문서·AI 에이전트(`V7 Go`)로 주력 사업 피벗 | [TRIGO-Scortex](https://www.trigo-group.com/scortex/) · [Siemens-Inspekto](https://www.activesilicon.com/news-media/news/siemens-acquires-inspekto/) · [V7 Go](https://openai.com/ko-KR/index/v7/) (2026-12-17) |

### 1.10 인수합병 및 시장 재편 시사점 (범주 A~H 교차 요약)

1. **퍼블릭 클라우드 단독 비전 서비스의 퇴조:** Amazon Lookout for Vision(2025-10 종료)과 Azure Custom Vision(2028-09 종료 예정)이 잇달아 철수하면서, **외관검사 소프트웨어는 반드시 공장 내부(자체 호스팅 서버 또는 에지)에서 추론·카메라·PLC와 직접 결합되어야 생존할 수 있음**이 입증되었습니다.
2. **하드웨어·자동화 거인의 소프트웨어 흡수:** ViDi Systems(Cognex 2017), SUALAB(Cognex 2019), Adaptive Vision(Zebra 2021), Matrox(Zebra 2022), PEKAT VISION(Datalogic 2022), Inspekto(Siemens 2024), EVS(Uster 2018), Orbotech(KLA 2019), ISRA VISION(Atlas Copco 2020)처럼, 독립 AI 비전 소프트웨어는 카메라·센서·PLC·장비 생태계를 보유한 자동화 기업에 인수되어 **광학+제어+AI의 일체화**를 가속하는 추세입니다.
3. **순수 연구형 엣지 IP/라벨링 단독 모델의 한계:** LeapMind(해산)와 V7 Darwin(AI 에이전트 피벗) 사례는, 현장 라인 연동·품질 거버넌스·지속 운영 루프 없이 모델 경량화나 라벨링 UI만으로는 제조 현장의 높은 도입 장벽과 장기 유지보수 매출을 확보하기 어렵다는 점을 시사합니다.

---

## 2. 핵심 경쟁 제품 20종 심층 프로파일링 (1차 출처 기반)

아래 20개 제품은 제조 외관검사 시장에서 우리 제품(자체 호스팅 웹 기반 제조 외관검사 플랫폼)과 직접 비교되거나 구매자가 대안으로 반드시 검토하는 핵심 제품들입니다. 각 제품에 대해 **14개 표준 항목**을 일관되게 분석하며, 모든 사실 주장에 근거 수준(`[문서 확인]`, `[실연 확인]`, `[제조사 주장]`, `[미확인]`)과 열람일(`2026-12-17`)을 명시합니다.

---

### 2.1 Cognex — VisionPro Deep Learning (미국)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` Windows 기반 Cognex Deep Learning Studio에서 이미지 수집·라벨링·워크스페이스 구성·도구 체이닝(`Blue Locate`로 부품 위치/정렬 확정 → `Red Analyze`로 결함/이상 검출 또는 `Green Classify`로 종류 분류, `Blue Read`로 OCR)을 수행한 뒤, 학습된 런타임 워크스페이스(`.vrws`)를 내보내 Cognex VisionPro/Designer 또는 자체 C#(.NET)·C++ 애플리케이션에 탑재해 라인에 투입합니다 ([제품 페이지](https://www.cognex.com/en/products/machine-vision-software/visionpro-deep-learning), [API 안내](https://www.daekhon.co.kr/board/board_business/board_list.asp?scrID=0000000212&pageNum=1&subNum=2&ssubNum=1&s_bd_num=00000002252022000156), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` 딥러닝 스튜디오 내 ROI 마스킹, 영역 브러시/폴리곤 편집 및 `Blue` 툴 기반 부트스트랩 라벨링(소수 모델 예측을 수락·교정하며 데이터셋 확장)을 제공합니다 ([제품 설명](https://www.cnisys.co.kr/products/cognex-visionpro-deep-learning), [기능 개요](https://www.joltek.com/technologies/cognex/deep-learning/visionpro-deep-learning), 열람일: 2026-12-17). 다만 범용 웹 기반 다인 블라인드 합의 점수(IoU 일치도)나 SAM2 프롬프트 분할 내장 여부는 `[미확인]`입니다.
3. **학습 자동화:** `[문서 확인]` `Standard` 및 `Advanced` 라이선스에서 **Parameter Search**(하이퍼파라미터 탐색) 기능을 공식 지원합니다 ([라이선스 문서](https://docs.cognex.com/deep-learning_210/web/EN/deep-learning/Content/deep-learning-Topics/get-started/licenses.htm), 열람일: 2026-12-17). v4.0부터 `Green Classify Standard`에 10장 미만 소수 표본용 **Few Sample 모드**를 추가했습니다 ([v4.0 릴리스 노트](https://docs.cognex.com/deep-learning_400/web/EN/deep-learning/Content/Topics/release-notes/release-notes.htm?TocPath=Release%20Information%7C_____0), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]` `Red Analyze`의 비지도(Unsupervised) 모드가 양품 이미지만 학습하여 변형·이물을 검출하며, 2019년 SUALAB 인수로 통합된 **High Detail 모드**가 복잡한 텍스처의 미세 결함을 분할합니다 ([기술 개요](https://www.joltek.com/technologies/cognex/deep-learning/visionpro-deep-learning), [SUALAB 인수](https://www.vision-systems.com/boards-software/article/14069603/cognex-acquires-sualab), 열람일: 2026-12-17). 논리적 조립 규칙은 `Blue Locate` 레이아웃 매칭과 VisionPro 룰 기반 툴 조합으로 해결합니다.
5. **미세·저대비 불량 및 고해상도 처리:** `[문서 확인]` `Blue Locate`로 부품 기준 좌표(fixture)를 잡아 관심 영역을 정렬·크롭한 뒤 `Red Analyze High Detail`에 입력하는 다단계 파이프라인과 패치/타일 분할 추론을 지원합니다 ([v4.1 릴리스 이력](https://docs.cognex.com/deep-learning_410/web/EN/deep-learning/Content/Topics/release-notes/release-history.htm?TocPath=Release%20Information%7C_____4), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` 혼동 행렬, ROC/정밀도-재현율 곡선, 임계값(Threshold) 조절에 따른 과검·미검 실시간 시뮬레이션, `IGreenView` 및 `Red Analyze` 결함 확률 히트맵 오버레이를 API와 GUI 양쪽에서 제공합니다 ([v4.1 릴리스 이력](https://docs.cognex.com/deep-learning_410/web/EN/deep-learning/Content/Topics/release-notes/release-history.htm?TocPath=Release%20Information%7C_____4), 열람일: 2026-12-17).
7. **배포 대상 및 추론 속도:** `[문서 확인]` Windows 기반 x86 산업용 PC에서 C#/C++ 런타임 SDK 또는 Cognex Designer로 실행하며, TensorRT 변환 가속을 지원합니다. Base 등급은 CPU 추론만 허용하고 Standard(GPU 1개), Advanced(학습 최대 4 GPU, 런타임 최대 2 GPU 및 Client/Server 분산 처리)로 나뉩니다 ([라이선스 문서](https://docs.cognex.com/deep-learning_210/web/EN/deep-learning/Content/deep-learning-Topics/get-started/licenses.htm), [알려진 이슈](https://docs.cognex.com/deep-learning_410/web/EN/deep-learning/Content/Topics/release-notes/known-issues.htm), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]` VisionPro 및 Cognex Designer와 결합해 GigE Vision, CoaXPress, CameraLink 등 모든 산업용 카메라·프레임그래버, 조명 스트로브, 디지털 I/O, EtherNet/IP, PROFINET, Modbus TCP, Mitsubishi/Siemens PLC 통신을 현장 표준으로 지원합니다 ([제품 페이지](https://www.cognex.com/en/products/machine-vision-software/visionpro-deep-learning), 열람일: 2026-12-17).
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]` In-Sight Vision Suite 상위 생태계에서는 설정 드리프트 및 MQTT 기반 이미지 오프로딩·작업 검증을 지원하나 ([작업 검증 문서](https://support.cognex.com/en/help-articles/in-sight-vision-suite-job-validation), 열람일: 2026-12-17), VisionPro Deep Learning 자체에는 브라우저 기반 자동 순차 현장 합격 게이트나 내장 임베딩 드리프트 대시보드보다 엔지니어의 오프라인 워크스페이스 재학습 후 `.vrws` 파일 교체 방식이 주류입니다 (`[제조사 주장]`/`[미확인]`).
10. **감사 추적 및 보고서:** `[문서 확인]` Cognex 생태계는 MQTT/DB 로깅 및 감사 추적을 제공하며, 규제 환경에서는 별도 백서 기반의 로그·검증 구성을 안내합니다 ([21 CFR Part 11 백서](https://www.cognex.com/en/tools-and-resources/whitepapers/21-cfr-part-11-compliance-white-paper), 열람일: 2026-12-17).
11. **검증 및 규제 산업 지원:** `[문서 확인]` 의료기기·제약 분야에서 **FDA 21 CFR Part 11** 및 작업 검증(Job Validation) 대응 기능(In-Sight 8900/Vision Suite 등)과 GAMP 5 준수 지원 문서를 공식 제공합니다 ([21 CFR Part 11 백서](https://www.cognex.com/en/tools-and-resources/whitepapers/21-cfr-part-11-compliance-white-paper), [의료기기 가이드](https://www.cognex.com/en/tools-and-resources/applications-and-solutions-guides/medical-device-solutions-guide), 열람일: 2026-12-17). 다만 통계적 95% 순차 신뢰 상한 기반 자동 합격 게이트는 기본 내장 기능이 아닙니다(`[미확인]`).
12. **다중 사용자 및 권한:** `[문서 확인]` Client/Server 라이선스(Advanced 등급)와 Cognex Designer/Vision Suite의 역할 기반 접근 제어(작업자/엔지니어/관리자)를 지원합니다 ([라이선스 문서](https://docs.cognex.com/deep-learning_210/web/EN/deep-learning/Content/deep-learning-Topics/get-started/licenses.htm), 열람일: 2026-12-17). 웹 표준 OIDC/SAML SSO 직접 내장 여부는 `[미확인]`입니다.
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` Windows 전용 설치, **물리적 USB 보안 동글 필수**(동글 제거 시 즉시 동작 중단·데이터 손실 경고), High Detail 모드는 10~16GB+ VRAM의 고성능 NVIDIA GPU 요구 ([라이선스 문서](https://docs.cognex.com/deep-learning_210/web/EN/deep-learning/Content/deep-learning-Topics/get-started/licenses.htm), [하드웨어 분석](https://datature.io/blog/why-your-machine-vision-system-breaks-every-time-the-line-changes-and-how-to-fix-it), 열람일: 2026-12-17). 한국어·영어·일본어·중국어·독일어 등 다국어 UI 지원(`[문서 확인]`). 가격은 비공개 영업 견적입니다(`[미확인]`).
14. **사용자 불만 사항:** `[문서 확인]`/`[실연 확인]` ① 버전 업그레이드(예: 3.x→4.x) 시 하위 호환이 끊겨 **기존 모델 전면 재학습이 요구되는 경우**, ② USB 동글 분실·파손·VM 패스스루 장애 시 생산 라인 즉시 정지 위험, ③ v4.1 릴리스 노트에 명시된 반복 GUI 학습 시 메모리 누수 이슈 해결 이력 및 최신 RTX 50 시리즈(RTX 5080 등) TensorRT 변환 시 `AccessViolation`/CUDA 메모리 급증 문제, ④ High Detail 모드의 높은 VRAM 요구량과 고가의 라이선스·유지보수 비용이 주된 불만입니다 ([v4.1 알려진 이슈](https://docs.cognex.com/deep-learning_410/web/EN/deep-learning/Content/Topics/release-notes/known-issues.htm), [v4.1 릴리스 노트 PDF](https://cog-p-001.sitecorecontenthub.cloud/api/public/content/ae55d4b3f6ff4175b0e73ecf1d7116dd?v=eec35061), 열람일: 2026-12-17).

---

### 2.2 MVTec — Deep Learning Tool (DLT) + HALCON / MERLIC (독일)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` 독립형 **MVTec Deep Learning Tool(DLT)**에서 이미지 가져오기, 라벨링, 학습, 평가를 수행한 뒤, 학습 모델(`.hdl` 등)을 노코드 비전 소프트웨어 **MERLIC**(이미지 중심 GUI·플로우) 또는 전문가용 **HALCON**(HDevelop 스크립트·C++/C#/Python 라이브러리)으로 내보내 룰 기반 계측·정렬과 결합해 라인에 투입합니다 ([DLT 워크플로](https://www.mvtec.com/products/deep-learning-tool/features-workflows), [MERLIC 문서](https://www.mvtec.com/products/merlic), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` DLT는 분류, 객체 검출, 방향성 검출, 시멘틱 분할, 인스턴스 분할, Deep OCR 어노테이션을 GUI로 제공하며, 사전 라벨링(자동 라벨링 제안) 및 **easyTouch**(MERLIC 내 이미지 위 클릭·드래그로 ROI/파라미터를 직관적으로 설정하는 인터랙션)를 지원합니다 ([DLT 페이지](https://www.mvtec.com/products/deep-learning-tool), [MERLIC 소개](https://www.mvtec.com/application-areas/press-room/press-releases/article/mvtec-merlic-new-features-for-easier-integration-and-use-of-machine-vision), 열람일: 2026-12-17).
3. **학습 자동화:** `[문서 확인]` DLT는 사전 정의된 산업 특화 네트워크 아키텍처, 데이터 증강, 학습/검증/테스트 자동 분할 및 하이퍼파라미터 조정을 코드 없이 GUI에서 제공합니다 ([DLT 워크플로](https://www.mvtec.com/products/deep-learning-tool/features-workflows), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]` 표면 결함(스크래치·오염)용 **Structural Anomaly Detection**뿐 아니라, MVTec이 업계 선도적으로 상용화한 **Global Context Anomaly Detection(전역 문맥 이상 탐지)**을 HALCON과 MERLIC(`Detect Anomalies in the Global Context`)에 내장했습니다. 라벨링 없이 양품 이미지 학습만으로 부품 누락·개수 오류·위치 바뀜·배치 변형 같은 **논리적 이상(Logical Anomaly)**까지 검출합니다 ([Global Context 발표](https://www.mvtec.com/knowledge-base/news/article/global-context-anomaly-detection-in-mvtec-halcon), [이상 탐지 기술](https://www.mvtec.com/knowledge-base/technologies/deep-learning/methods/anomaly-detection), 열람일: 2026-12-17).
5. **미세·저대비 불량 및 고해상도 처리:** `[문서 확인]` HALCON의 수천 개 전통 비전 연산자(서브픽셀 엣지·모폴로지·형상 기반 매칭·표면 3D/포토메트릭 스테레오)로 고해상도/16비트/라인스캔 영상을 전처리·정렬 크롭한 뒤 DL 모델에 연결할 수 있습니다 ([제품 개요](https://www.mvtec.com/products), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` DLT 내 혼동 행렬, 오차 행렬, 오검출·미검출 이미지 필터링, 이상 점수 히트맵 시각화 및 임계값별 성능 평가 차트를 제공합니다 ([DLT 워크플로](https://www.mvtec.com/products/deep-learning-tool/features-workflows), [MERLIC 튜토리얼](https://www.mvtec.com/knowledge-base/videos-tutorials/single-view/deep-learning-anomaly-detection-with-mvtec-merlic), 열람일: 2026-12-17).
7. **배포 대상 및 추론 속도:** `[문서 확인]` Windows, Linux(x86_64/ARM64 임베디드), Siemens Industrial Edge 앱 컨테이너로 배포 가능하며, NVIDIA TensorRT, Intel OpenVINO, OpenGL/CPU 및 NPU 백엔드를 통해 밀리초 단위 실시간 추론을 달성합니다 ([MERLIC 릴리스 노트](https://www.mvtec.com/doc/merlic/5.8/release_notes/release_notes.html), [Siemens Edge 통합](https://www.mvtec.com/knowledge-base/machine-vision-insights/machine-vision-redefined-scalable-solutions-with-siemens-industrial-edge), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]` MERLIC과 HALCON은 **PROFINET, EtherCAT, Modbus TCP, EtherNet/IP, OPC UA**, 디지털 I/O 및 GenICam/GigE/USB3/CoaXPress/CameraLink 전 표준을 기본 플러그인과 드라이버로 지원하며 다중 카메라 동시 처리를 허용합니다 ([MERLIC 프로세스 통합](https://www.mvtec.com/knowledge-base/videos-tutorials/single-view/process-integration-with-mvtec-merlic), [라이선스 유연화](https://www.mvtec.com/products/merlic/licensing), 열람일: 2026-12-17).
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]` 자체 호스팅 웹 대시보드 형태의 자동 현장 드리프트 감지나 원버튼 현장 재학습 루프는 내장되어 있지 않으며, 주로 Siemens Industrial Edge/상위 MES 연동이나 SI가 구축한 커스텀 파이프라인을 통해 모델 파일을 교체합니다 (`[문서 확인]`/`[미확인]`).
10. **감사 추적 및 보고서:** `[문서 확인]` DLT 평가 내보내기 및 HALCON/MERLIC의 커스텀 로깅 훅을 제공하나, 서명용 A4 검사 보고서나 웹 결정 원장은 SI/OEM이 상위 애플리케이션에서 구현하는 구조입니다 ([제약 사례](https://www.mvtec.com/application-areas/success-stories/article/ai-powered-machine-vision-automates-quality-inspection-in-the-pharmaceutical-industry), 열람일: 2026-12-17).
11. **검증 및 규제 산업 지원:** `[문서 확인]` 제약·의료 산업에서 HALCON/MERLIC 기반 시스템이 GAMP 5 Category 4/5 및 21 CFR Part 11 검증 패키지 형태로 납품되나, 전자서명·감사추적 DB 레이어는 통합사/장비사 구현 영역입니다 ([제약 사례](https://www.mvtec.com/application-areas/success-stories/article/ai-powered-machine-vision-automates-quality-inspection-in-the-pharmaceutical-industry), [GAMP 5 가이드](https://ifactoryapp.com/ai-vision-camera/ai-visual-inspection-validation-under-fda-csa-gamp-5), 열람일: 2026-12-17).
12. **다중 사용자 및 권한:** `[문서 확인]` 데스크톱 단일 작업자 중심 소프트웨어(DLT/HDevelop/MERLIC)이므로 중앙 웹 RBAC이나 OIDC/SAML SSO는 기본 제공하지 않습니다.
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` DLT Free(무료·평가용), DLT Professional/OEM(영구 라이선스), HALCON Progress(구독) / Steady(영구) 및 동글/CmContainer 런타임 라이선스, MERLIC / MERLIC Professional 패키지 체계입니다 ([DLT 에디션](https://www.mvtec.com/products/deep-learning-tool/editions-licensing), [HALCON 에디션](https://www.mvtec.com/products/halcon/editions-licensing), 열람일: 2026-12-17). 다국어 지원(영어·독일어·일본어·중국어·한국어 등). 가격은 비공개 대리점 견적입니다(`[미확인]`).
14. **사용자 불만 사항:** `[실연 확인]` Reddit 등 커뮤니티에서 ① 독자 언어(HDevelop)와 딕셔너리 기반 데이터 구조의 높은 학습 곡선, ② Python 래퍼가 네이티브 HDevelop 대비 API 표현력과 최신 연산자 예제가 뒤처지는 점, ③ MERLIC 노코드 블록 범위를 벗어나면 다시 HALCON 코딩으로 내려가야 하는 워크플로 단절이 지적됩니다 ([Reddit 사용자 평가 1](https://www.reddit.com/r/computervision/comments/13k9665/does_anyone_here_have_some_experience_with_mvtec/), [Reddit 사용자 평가 2](https://www.reddit.com/r/computervision/comments/gewkgq/have_someone_used_mvtec_halcon_software_and_its/), [데이터 구조 질문](https://www.reddit.com/r/computervision/comments/8wjq7p/new_to_computer_vision_i_need_some_guidance/), 열람일: 2026-12-17).

---

### 2.3 Keyence — CV-X Series & IV4 Series (일본)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` PC 서버 없이 전용 컨트롤러(CV-X) 또는 센서 일체형(IV4)에 연결된 모니터/PC 설정 유틸리티에서 **촬영 → 기준 이미지 등록 및 3단계(IV4) 또는 아이콘 기반 툴 배치(CV-X) → PLC 입출력 매핑 → 즉시 가동**이 단일 장비 안에서 완결됩니다 ([CV-X 매뉴얼](https://www.keyence.eu/support/user/cv-x/manual/), [IV4 제품](https://www.keyence.com/products/vision/vision-sensor/iv4/), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` IV4는 단 1장의 기준 이미지(Master Image)와 간단한 OK/NG 추가 등록만으로 `AI Identify`, `학습 서치`, `학습 카운트`, `학습 OCR`을 구성하므로 별도 폴리곤·박스 대규모 라벨링이 불필요합니다 ([IV4 유튜브 데모 1](https://www.youtube.com/watch?v=Mpj3cC8z9S0) — 참고: `[실연 확인]`, [제품 페이지](https://www.keyence.com/products/vision/vision-sensor/iv4/), 열람일: 2026-12-17).
3. **학습 자동화:** `[문서 확인]`/`[제조사 주장]` 모델 구조나 하이퍼파라미터를 노출하지 않고 센서·컨트롤러 내부 펌웨어가 자동으로 특징을 학습합니다.
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]`/`[실연 확인]` IV4는 양품 1장 또는 소수 샘플로 부품 유무·자세·불량 여부를 판별하며, CV-X 역시 소량 기준 이미지 기반 스크래치/이물 검사를 지원합니다 ([IV4 데모](https://www.youtube.com/watch?v=1hmx1pOAjBQ), [응용 사례](https://www.keyence.com/products/vision/applications/identification-and-connector-inspection.jsp), 열람일: 2026-12-17).
5. **미세·저대비 불량 및 고해상도 처리:** `[문서 확인]` CV-X의 대표 차별화 기술인 **LumiTrax™**는 다방향 고속 스트로브 조명으로 연속 프레임을 촬영해 표면 형상(요철)과 텍스처(인쇄·반사)를 분리 추출하여, 광택 금속이나 배경 무늬 위의 미세 스크래치를 극명하게 드러냅니다 ([제품 적용](https://www.keyence.com/products/vision/applications/identification-and-connector-inspection.jsp), [LumiTrax 비교](https://averroes.ai/blog/cognex-vs-keyence-vision-systems), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` 툴별 실시간 일치도 점수, OK/NG 경계값 슬라이더, 치수 측정값 및 히스토그램을 컨트롤러 화면에 표시하나, 딥러닝 특유의 대규모 홀드아웃 테스트셋 혼동 행렬이나 통계적 순차 신뢰 상한 게이트는 제공하지 않습니다.
7. **배포 대상 및 추론 속도:** `[문서 확인]` Keyence 전용 하드웨어 컨트롤러(CV-X: 다중 카메라 지원, IP20) 및 온디바이스 스마트 센서(IV4)에 완전히 폐쇄 배포되며 밀리초 단위 확정적(deterministic) 사이클 타임을 보장합니다 ([시스템 가격·스펙 정리](https://www.accio.com/plp/keyence-vision-system-price), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]` **PROFINET(GSDML), EtherNet/IP(EDS), Modbus TCP**, 직렬 통신 및 고속 NPN/PNP 하드웨어 트리거·디지털 I/O와 전용 조명 컨트롤러를 네이티브 내장합니다 ([CV-X 매뉴얼](https://www.keyence.eu/support/user/cv-x/manual/), [IV4 제품](https://www.keyence.com/products/vision/vision-sensor/iv4/), 열람일: 2026-12-17).
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]`/`[실연 확인]` SD카드/FTP를 통한 NG 이미지 저장 및 런타임 통계 확인은 가능하나, 웹 기반 중앙 드리프트 경보·다인 라벨 검수·무중단 모델 롤백/A-B 재생 기능은 미비합니다.
10. **감사 추적 및 보고서:** `[문서 확인]` 작업 변경 로그와 FTP 이미지 기록을 지원하나, 웹 기반 PDF 서명 보고서나 MES 웹훅 재시도 큐는 별도 SCADA/PLC 연동에 의존합니다.
11. **검증 및 규제 산업 지원:** `[제조사 주장]` 의료기기·자동차 산업용 검사 사례는 많으나([의료 산업 페이지](https://www.keyence.com/products/vision/industries/medical-device-manufacturing/)), IV4/CV-X 자체의 21 CFR Part 11 전자서명 내장 인증 여부는 `[미확인]`입니다.
12. **다중 사용자 및 권한:** `[문서 확인]` 컨트롤러 로컬 암호/운영자 모드 잠금을 지원하나 엔터프라이즈 OIDC/SAML SSO 및 다중 프로젝트 RBAC은 지원하지 않습니다.
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` 별도 소프트웨어 라이선스 키보다 전용 하드웨어 일체형 구매 방식이며 **정가 완전 비공개(담당 영업 문의 필수)**입니다 ([가격 문의 페이지](https://www.keyence.com/products/vision/vision-sensor/iv4/get-pricing/), 열람일: 2026-12-17). 한국어·영어·일본어·중국어·독일어 등 글로벌 다국어 UI와 전 세계 영업망을 지원합니다.
14. **사용자 불만 사항:** `[실연 확인]` Reddit `r/PLC` 등 자동화 엔지니어 포럼에서 ① **매뉴얼·자료 다운로드 즉시 영업사원의 공격적 전화·방문 연락**, ② 다중 카메라/LumiTrax 확장 시 급상승하는 **총소유비용(TCO)과 전용 케이블·조명 폐쇄 락인(Lock-in)**, ③ 컨트롤러 세대별 PC 설정 소프트웨어 하위 호환 부재로 노트북에 여러 버전을 공존시켜야 하는 점, ④ EtherNet/IP 대용량 OCR 문자열/다중 툴 결과 전송 시 순환 어셈블리 크기 제한으로 PLC 측 언패킹 로직이 번거로운 점, ⑤ LumiTrax 다중 노출 중 컨베이어 진동 발생 시 잔상 오검출, ⑥ IV4의 복잡한 정밀 계측 한계가 반복 지적됩니다 ([r/PLC 라인업 평가](https://www.reddit.com/r/PLC/comments/1iv6ia5/opinions_on_the_new_keyence_lineup/), [r/PLC CV-X 후기](https://www.reddit.com/r/PLC/comments/8f6gd0/has_anyone_used_the_keyence_cvx400_series_part/), 열람일: 2026-12-17).

---

### 2.4 LandingAI — LandingLens & LandingEdge (미국)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` 브라우저 기반 **LandingLens**에 이미지 업로드 → 팀 합의 라벨링 → 원버튼 클라우드/VPC 학습 및 오류 분석 → ONNX 모델 ZIP 번들 다운로드 또는 **LandingEdge**(Windows/Ubuntu x64 에지 런타임) / Docker 컨테이너 배포 → 카메라·PLC 트리거 연동 순으로 진행됩니다 ([LandingLens 제품](https://landing.ai/landinglens), [요금/다운로드 안내](https://community.landing.ai/c/what-s-new/simplified-pricing-plans-model-downloads-and-more), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` 데이터 중심 AI(Data-centric AI) 철학에 따라 팀 공유 **라벨북(Label Book)**, 결함 정의 합의 검증, 오류 빈도 기반 재라벨링 추천을 제공합니다 ([블로그 리뷰](https://oneaiguide.com/tool/landinglens), [구현 가이드](https://www.phdata.io/blog/data-prep-to-production-object-detection-with-landingai/), 열람일: 2026-12-17).
3. **학습 자동화:** `[문서 확인]` 노코드 GUI로 분류·검출·분할·이상 탐지 모델을 자동 학습하며 데이터 증강 및 분할을 자동 처리합니다 ([제품 페이지](https://landing.ai/landinglens), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]` 소량 결함 환경 대응을 위한 **Visual Prompting** 및 **이상 탐지(Anomaly Detection)**를 지원하여 정상 데이터 기반 이상 영역 히트맵 탐지가 가능합니다 ([이상 탐지 문서 영상](https://landinglens.docs.landing.ai/videos/anomaly-detection-video), 열람일: 2026-12-17).
5. **미세·저대비 불량 및 고해상도 처리:** `[문서 확인]` 패치/타일 기반 분할과 크롭 워크플로(Inspection Points 분리)를 제공하나, 16비트 RAW나 특수 다중 조명 포토메트릭 스테레오 기본 파이프라인은 `[미확인]`입니다 ([워크플로 영상](https://landinglens.docs.landing.ai/videos/landinglens-workflow-2), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` 이미지별 손실(High-loss) 및 오탐/미탐 필터링, 분할 마스크·이상 히트맵 시각화, 임계값 조정을 지원합니다 ([기술 블로그](https://www.phdata.io/blog/data-prep-to-production-object-detection-with-landingai/), 열람일: 2026-12-17).
7. **배포 대상 및 추론 속도:** `[문서 확인]` 클라우드 API, **LandingEdge**(Windows/Ubuntu x64), **Docker 컨테이너**(x86_64 및 NVIDIA Jetson Orin ARM64 지원), ONNX ZIP 내보내기를 지원하며 2024년 개편으로 로컬 Docker/LandingEdge의 별도 라이선스 키 제약을 제거했습니다 ([요금/다운로드 안내](https://community.landing.ai/c/what-s-new/simplified-pricing-plans-model-downloads-and-more), [경쟁 비교](https://roboflow.com/comparison/landingai), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]` LandingEdge가 **GenICam**(제3자 GenTL Producer 필요) 및 **GigE Vision** 카메라와 연동되며, PLC/컨베이어 리젝트 트리거를 지원합니다 ([산업용 카메라 문서](https://landinglens.docs.landing.ai/landingedge/industrial-cameras), [에지 블로그](https://www.phdata.io/blog/what-is-landingai-everything-you-need-to-know/), 열람일: 2026-12-17). 단, 공식 문서상 **단일 카메라는 한 번에 한 앱만 점유 가능하고, GenICam 설정에서 다중 카메라 동시 촬영이 불가하며, 동일 카메라의 여러 검사 포인트 간 프로토콜(GenICam/GigE) 혼용이 금지**됩니다 ([산업용 카메라 문서](https://landinglens.docs.landing.ai/landingedge/industrial-cameras), 열람일: 2026-12-17).
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]` 현장 에지 이미지를 클라우드 LandingLens로 회수해 재라벨링·재학습하는 능동 학습 피드백 루프를 갖추고 있으나, 통계적 순차 신뢰 상한 기반 자동 합격 게이트는 없습니다 ([블로그](https://www.phdata.io/blog/data-prep-to-production-object-detection-with-landingai/), 열람일: 2026-12-17).
10. **감사 추적 및 보고서:** `[문서 확인]` Enterprise 등급에서 로그인·프로젝트 변경 감사 로그를 제공하나, 에지 단말의 세밀한 개별 추론·가중치 변경 추적은 부족하다는 지적이 있습니다 ([보안 문서](https://landing.ai/security-at-landingai), 열람일: 2026-12-17).
11. **검증 및 규제 산업 지원:** `[문서 확인]` SOC 2 및 GDPR 보안 체계를 갖추었으나, 자체적인 21 CFR Part 11/GAMP 5 완제품 인증보다는 고객사 GAMP 5 CSA 프레임워크 내 결합 대상입니다 ([보안 문서](https://docs.landing.ai/ade/ade-security), 열람일: 2026-12-17).
12. **다중 사용자 및 권한:** `[문서 확인]` Enterprise 플랜에서 **SAML 2.0 / OIDC SSO**와 RBAC을 지원합니다 ([보안 문서](https://docs.landing.ai/ade/ade-security), 열람일: 2026-12-17).
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` SaaS 클라우드(Free 1프로젝트·비상업, Visionary 3프로젝트·비상업) 및 Enterprise 맞춤 계약(상업적 모델 배포 권리·VPC/온프레미스 포함)으로 구분됩니다 ([요금 공지](https://community.landing.ai/c/what-s-new/simplified-pricing-plans-model-downloads-and-more), 열람일: 2026-12-17).
14. **사용자 불만 사항:** `[문서 확인]`/`[실연 확인]` ① 무료/비저너리 플랜의 모델은 상업적 운영 배포가 금지되며 상업권·SSO·감사 로그는 비공개 Enterprise에 묶여 있음, ② 딥러닝 내부 손실함수나 하이퍼파라미터 세밀 제어가 추상화되어 고급 ML 엔지니어 자유도가 낮음, ③ 대규모 자동화 파이프라인 연동 시 Python SDK/REST 래퍼 코딩 필요, ④ 최근 회사가 에이전트 기반 문서 추출(ADE) 사업에 상당한 제품 무게중심을 이동하며 제조 비전 특화 깊이(한국어/일본어 로컬 PLC 등)가 제한적인 점, ⑤ GenICam 다중 카메라 동시 촬영 제약이 확인됩니다 ([리뷰 분석](https://www.extend.ai/resources/landingai-review-features-pricing-alternatives), [산업용 카메라 문서](https://landinglens.docs.landing.ai/landingedge/industrial-cameras), 열람일: 2026-12-17).

---

### 2.5 Intel — Geti™ (미국)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` 웹 UI 또는 `Geti SDK`(Python REST 클라이언트)로 이미지·비디오 업로드 → 어노테이션 및 **태스크 체인(Task Chain: 검출→분류/분할 연속 파이프라인)** 구성 → 원버튼/고급 학습 → 자동 OpenVINO 최적화(IR `.xml/.bin`, FP16/INT8) → 경량 배포 패키지(`Deployment.from_folder()`)로 내보내 에지 추론 앱에 임베드합니다 ([공식 문서](https://docs.geti.intel.com/), [GitHub 저장소](https://github.com/open-edge-platform/geti), [SDK 가이드](https://open-edge-platform.github.io/geti-sdk/getting_started.html), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` **내장 능동 학습(Active Learning)**이 핵심 강점입니다. 보조 모델이 자동으로 초안 라벨을 제안하고 불확실도가 높은 이미지를 우선 정렬해 작업자의 라벨링 부담을 줄여줍니다 ([기술 브리프 PDF](https://cdrdv2-public.intel.com/843216/geti-rapidly-develop-computer-vision-models-for-ai-solutions-brief.pdf), [플랫폼 소개](https://www.theairegistry.com/tools/geti), 열람일: 2026-12-17).
3. **학습 자동화:** `[문서 확인]` OpenVINO Training Extensions(OTX) 백엔드가 데이터 분할, 증강, 아키텍처 선택(YOLO, RT-DETR, Mask R-CNN 등) 및 정확도 인식 양자화(Accuracy-aware INT8 Quantization)를 자동 수행합니다 ([데이터시트 PDF](https://www.distec.co.uk/wp-content/uploads/2025/03/Intel-Geti-Datasheeet.pdf), [플랫폼 소개](https://www.theairegistry.com/tools/geti), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]` STFPM, PaDiM 등 OpenVINO/Anomalib 기반 이상 탐지 알고리즘을 내장하여 정상 이미지만으로 결함 탐지가 가능하나, MVTec의 Global Context 논리 이상 탐지 전용 모듈은 별도 제공하지 않습니다 ([데이터시트 PDF](https://www.distec.co.uk/wp-content/uploads/2025/03/Intel-Geti-Datasheeet.pdf), 열람일: 2026-12-17).
5. **미세·저대비 불량 및 고해상도 처리:** `[문서 확인]` **태스크 체인(Task Chain)**(1단계 객체 검출 크롭 → 2단계 세부 분류/분할)을 웹 UI에서 직접 구성할 수 있어 고해상도 영상 내 특정 부품만 잘라 미세 결함을 판별하는 데 유리합니다 ([플랫폼 소개](https://www.theairegistry.com/tools/geti), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` 정확도/mAP/F1, 혼동 행렬, 검증/테스트 지표, 예측 결과 및 히트맵 오버레이 시각화를 제공합니다 ([공식 문서](https://docs.geti.intel.com/), 열람일: 2026-12-17).
7. **배포 대상 및 추론 속도:** `[문서 확인]` Intel CPU, 내장 GPU(iGPU), Intel Arc, Intel NPU 및 NVIDIA CUDA에서 OpenVINO Runtime으로 구동되며, 정확도 손실 제한하에 INT8/FP16 양자화 가속을 제공합니다 ([GitHub 저장소](https://github.com/open-edge-platform/geti), [플랫폼 소개](https://www.theairegistry.com/tools/geti), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]` Geti는 **모델 학습·최적화 플랫폼**이며, GenICam/GigE 카메라 수집기나 Modbus/PROFINET/OPC UA/MELSEC PLC 게이트웨이는 기본 내장하지 않습니다. 현장 설비 연동은 고객사가 OpenVINO Runtime/Geti SDK 배포 폴더를 호출하는 별도 앱을 개발해야 합니다 (`[문서 확인]`, [SDK 가이드](https://open-edge-platform.github.io/geti-sdk/getting_started.html), 열람일: 2026-12-17).
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]`/`[실연 확인]` 재학습용 이미지 재업로드·능동 학습 루프는 뛰어나지만, 생산 라인의 실시간 데이터/개념 드리프트(Data/Concept Drift) 자동 감지와 통계적 순차 자동 합격 게이트, 작업자 재검 대기열, 운영 모델 지정 원장은 기본 내장 기능이 아닙니다 ([드리프트 관리 일반](https://www.sei.cmu.edu/blog/expecting-the-unexpected-monitoring-for-drift-in-ml-systems/), 열람일: 2026-12-17).
10. **감사 추적 및 보고서:** `[문서 확인]`/`[미확인]` 프로젝트 내 모델 버전 관리를 제공하나, 제조 QA 서명용 A4 보고서나 생산 라인 결정 원장/MES 웹훅 아웃박스는 범위 밖입니다.
11. **검증 및 규제 산업 지원:** `[미확인]` 21 CFR Part 11이나 GAMP 5 전용 밸리데이션 패키지 기본 제공은 확인되지 않았습니다.
12. **다중 사용자 및 권한:** `[문서 확인]` 다중 사용자 협업과 RBAC을 지원하나, 엔터프라이즈 IdP(SAML/OIDC) 연동 및 미세 권한 분리 설정은 Kubernetes 환경 구축 시 복잡도가 높다는 지적이 있습니다 ([GitHub 저장소](https://github.com/open-edge-platform/geti), 열람일: 2026-12-17).
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` Open Edge Platform을 통해 코어 소스 코드가 **Apache-2.0 오픈소스**로 공개되었으며 Docker, K3s(20+ 스레드), Kubernetes(48+ 스레드), 64~128GB RAM, 1~2TB 디스크, 16GB+ VRAM GPU를 요구하는 등 **인프라 요구 사양이 매우 무겁습니다** ([데이터시트 PDF](https://www.distec.co.uk/wp-content/uploads/2025/03/Intel-Geti-Datasheeet.pdf), [GitHub 저장소](https://github.com/open-edge-platform/geti), 열람일: 2026-12-17). 상용 지원판(Intel Geti Professional 1년 계약)도 별도 판매됩니다 ([상용 리셀러](https://a5it.com/product/intel-intel-geti-platform-professional-software-1-year-contract-enterprise/GETISWPROPLUSY1), 열람일: 2026-12-17).
14. **사용자 불만 사항:** `[문서 확인]`/`[실연 확인]` ① K3s/Kubernetes 기반 서버의 **막대한 최소 하드웨어 사양(64~128GB RAM, 20~48 스레드, 1~2TB 스토리지)**으로 소규모 공장 도입 부담, ② 카메라/PLC/조명·재검 대기열 등 현장 운영(Operations) 계층의 완전 부재, ③ 프로덕션 드리프트 자동 감시 기능 미비, ④ 다중 GPU/XPU 컨테이너 패스스루 구성 난이도가 단점으로 꼽힙니다 ([데이터시트 PDF](https://www.distec.co.uk/wp-content/uploads/2025/03/Intel-Geti-Datasheeet.pdf), [Reddit 발표 반응](https://www.reddit.com/r/computervision/comments/1kauo4c/announcing_intel_geti_is_available_now/), 열람일: 2026-12-17).

---

### 2.6 PEKAT VISION (Datalogic) (체코 / 이탈리아)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` Windows 또는 Linux 기반 GUI 프로젝트 매니저에서 카메라/폴더 이미지를 수집 → 검사 모듈(`Anomaly Detector`, `Object Detection`, `Surface Analysis`, `OCR` 등) 배치 및 다중 모듈 직렬/분기 체이닝 → GPU 학습 및 검증 → Python/C#/C++ API, TCP/IP 명령, Siemens S7 직접 연동 또는 Datalogic `MX-G2000` 비전 프로세서로 라인 투입합니다 ([소프트웨어 페이지](https://www.pekatvision.com/products/software/), [v3.19 릴리스](https://www.pekatvision.com/pekat-vision-3-19-more-flexibility-better-control-and-new-tools-for-advanced-inspection/), [기능 비교](https://robopipe.io/en/blog/pekat-vision-and-datalogic-alternatives-a-factual-comparison-for-2026), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` 모듈별(박스/표면 영역 마스크/문자) 직관적 GUI 라벨링과, 무라벨 양품 전용 `Anomaly Detector`를 지원합니다 ([기능 페이지](https://www.pekatvision.com/features/), [유튜브 영상](https://www.youtube.com/watch?v=ajmr3txtiNQ), 열람일: 2026-12-17). SAM2 프롬프트 분할이나 블라인드 2인 라벨 합의 일치 점수 내장은 `[미확인]`입니다.
3. **학습 자동화:** `[문서 확인]` 독자 최적화 신경망 아키텍처로 코딩 없이 소수 파라미터만으로 모델 학습이 가능하나, 하이퍼파라미터 대규모 AutoML 스윕 상세 알고리즘은 비공개(`독자 알고리즘`)입니다 ([기능 페이지](https://www.pekatvision.com/features/), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]` `Anomaly Detector`가 라벨링 없는 양품(Good) 이미지 학습만으로 미지 결함을 검출합니다 ([제품 페이지](https://www.pekatvision.com/products/), 열람일: 2026-12-17).
5. **미세·저대비 불량 및 고해상도 처리:** `[문서 확인]` `Surface Analysis / Detection` 모듈로 복잡한 질감·저대비 배경의 스크래치·균열·녹 등을 검출하며, 스크립팅·모듈 분기(`Custom Scripting/Branching`)로 검출 객체 내부만 크롭하여 표면 검사를 수행할 수 있습니다 ([소프트웨어 페이지](https://www.pekatvision.com/products/software/), [v3.19 릴리스](https://www.pekatvision.com/pekat-vision-3-19-more-flexibility-better-control-and-new-tools-for-advanced-inspection/), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` 이상 히트맵, 결함 면적/위치 시각화 및 후처리 스크립트 기반 합부 판정 로직을 지원합니다 ([기능 페이지](https://www.pekatvision.com/features/), 열람일: 2026-12-17).
7. **배포 대상 및 추론 속도:** `[문서 확인]` Windows 10/11, NVIDIA Jetson 임베디드, Datalogic `MX-G2000` 산업용 비전 프로세서(IMPACT 룰 기반 비전과 병행 실행)에 배포하며 GPU(CUDA Compute Capability 7.5/8.6/8.9) 가속을 사용합니다 ([FAQ](https://www.pekatvision.com/customer/faqs/), [하드웨어 안내](https://www.pekatvision.com/products/), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]` Datalogic, Basler, Toshiba 카메라 네이티브 지원 및 범용 **GenICam** 드라이버를 제공합니다. PLC는 **Siemens S7 네이티브 출력**, Modbus, TCP/IP 원격 프로젝트 전환·시작/중지 명령을 지원하며 Python/C#/C++ API를 제공합니다 ([FAQ](https://www.pekatvision.com/customer/faqs/), [v3.19 릴리스](https://www.pekatvision.com/pekat-vision-3-19-more-flexibility-better-control-and-new-tools-for-advanced-inspection/), 열람일: 2026-12-17).
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]` TCP/IP 명령으로 다수 프로젝트·모델을 동적 전환할 수 있고 Project Manager 대시보드에서 다중 라이선스 할당을 관리하지만, 자동 드리프트 경보나 순차 통계 현장 합격 게이트는 기본 내장되어 있지 않습니다 (`[미확인]`).
10. **감사 추적 및 보고서:** `[문서 확인]`/`[미확인]` 런타임 결과 로깅 API는 있으나 서명용 A4 보고서 자동 생성 기능은 공개 문서에서 확인되지 않았습니다.
11. **검증 및 규제 산업 지원:** `[미확인]` 21 CFR Part 11/GAMP 5 기본 내장 인증 여부는 공개 문서에서 확인되지 않았습니다.
12. **다중 사용자 및 권한:** `[문서 확인]` 데스크톱/비전 프로세서 로컬 운영 중심이며, 엔터프라이즈 OIDC/SAML SSO 및 다인 웹 검수 대기열은 지원 범위 밖입니다 (`[미확인]`).
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` 프로젝트 수·크기 소프트웨어 제한은 없으나 **동시 실행 딥러닝 모듈당 GPU VRAM 6GB 이상**(학습 시 12~24GB 권장), i5 이상 CPU, 16GB RAM, 512GB SSD가 필수입니다 ([FAQ](https://www.pekatvision.com/customer/faqs/), [라이선스 정보](https://www.pekatvision.com/customer/faqs/), 열람일: 2026-12-17). 모듈별/개발용/런타임용 하드웨어 ID/동글 라이선스로 판매되며 정가는 비공개 영업 견적입니다 ([리셀러 안내](https://saber1.com/product/pekat-vision-software-premium/), 열람일: 2026-12-17).
14. **사용자 불만 사항:** `[문서 확인]`/`[실연 확인]` ① 모듈/동시 실행 채널당 최소 5~6GB의 높은 GPU VRAM 점유로 저가형 CPU/소형 PC 구동 불가, ② Python/C# 등 별도 호스트 앱 연동 시 메모리·조명 편차 관리 부담, ③ Datalogic 인수(2022년 1,600만 유로) 이후 Datalogic 생태계(MX-G2000, Smart VS EVO) 통합이 가속되며 범용 웹 MLOps 기능은 상대적으로 제한적이라는 평가가 있습니다 ([인수 보도](https://www.datalogic.com/eng/financial-data/press-releases/datalogic-acquires-pekat-vision-fnd-8048.html), [비교 분석](https://robopipe.io/en/blog/pekat-vision-and-datalogic-alternatives-a-factual-comparison-for-2026), 열람일: 2026-12-17).

---

### 2.7 Neurocle — Neuro-T & Neuro-R (한국)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` **Neuro-T**(학습 스튜디오)에 이미지 DB 폴더 등록 → 스마트 라벨링 및 데이터 전처리 → **Auto Deep Learning** 원클릭 학습 → **Flowchart**로 다중 모델(예: 객체 위치→분류/분할/OCR) 순차·조건부 연결 및 **Inference Center** 사전 검증 → 학습 모델을 내보내 **Neuro-R**(런타임 API/라이브러리)로 현장 라인 PC 또는 임베디드 보드에서 추론 실행합니다 ([제품 페이지](https://www.neuro-cle.com/en/product/neuro-t), [브로슈어 PDF](https://zincode.net/wp-content/uploads/2023/12/Neurocle-Product-Brochure.pdf), [대리점 브로슈어 PDF](https://www.jm-vistec.com/wp-content/uploads/2021/10/Brochure_Neuro-TR_EN_JMVS.pdf), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` Auto-labeling 및 스마트 라벨링 도구를 내장해 라벨 작업 시간을 단축합니다 ([제품 브로슈어 PDF](https://www.itsolution.co.kr/data/item/product_16901806822205.pdf), 열람일: 2026-12-17). 다만 블라인드 2인 라벨 일치 점수(IoU) 검증은 `[미확인]`입니다.
3. **학습 자동화:** `[문서 확인]` 핵심 경쟁력인 **Auto Deep Learning** 알고리즘이 데이터 특성을 분석해 모델 구조·하이퍼파라미터·증강 전략을 자동 최적화합니다 ([공식 한국어 페이지](https://www.neuro-cle.com/product/neuro-t), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]` Pro 티어에서 **Anomaly Classification / Anomaly Segmentation**(비지도 정상 단독 학습)과 **GAN 기반 가상 결함 이미지 생성**을 공식 지원해 희귀 불량 데이터를 보강합니다 ([브로슈어 PDF](https://zincode.net/wp-content/uploads/2023/12/Neurocle-Product-Brochure.pdf), [언론 보도](https://www.aitimes.kr/news/articleView.html?idxno=29463), 열람일: 2026-12-17).
5. **미세·저대비 불량 및 고해상도 처리:** `[문서 확인]` 분할(Segmentation), 회전(Rotation), 그리고 Flowchart 기반 다단계 크롭/검출 파이프라인으로 미세 결함과 회전 부품 검사를 처리합니다 ([브로슈어 PDF](https://zincode.net/wp-content/uploads/2023/12/Neurocle-Product-Brochure.pdf), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` Inference Center 및 학습 결과 화면에서 혼동 행렬, 클래스별 정밀도/재현율, 히트맵 및 오분류 이미지 필터링을 제공합니다 ([브로슈어 PDF](https://www.jm-vistec.com/wp-content/uploads/2021/10/Brochure_Neuro-TR_EN_JMVS.pdf), 열람일: 2026-12-17).
7. **배포 대상 및 추론 속도:** `[문서 확인]` Neuro-R은 Windows/Linux x86 PC(NVIDIA GPU 및 **Intel OpenVINO CPU/내장 GPU 가속** 지원)와 임베디드(NVIDIA Jetson 등) 환경에 C++/C# SDK 라이브러리로 배포됩니다 ([브로슈어 PDF](https://zincode.net/wp-content/uploads/2023/12/Neurocle-Product-Brochure.pdf), [대리점 PDF](https://www.jm-vistec.com/wp-content/uploads/2021/10/Brochure_Neuro-TR_EN_JMVS.pdf), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]` Neuro-R은 호스트 비전 프로그램에 임베드되는 런타임 라이브러리/API 형태가 주류이므로, 실제 GigE/USB3 카메라 프레임 수집과 PLC 통신(TCP/IP·Modbus·디지털 I/O 등)은 고객사·SI의 상위 C++/C# 장비 제어 SW에서 연결하는 구조입니다 ([총판 안내](https://www.envision.co.kr/ko/product/detail.asp?iGDS_NO=7149), 열람일: 2026-12-17).
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]` 현장 변경에 대응하는 **Fast Retraining** 메커니즘과 v5.0 이후 엣지 AI·VLM 연동 고도화를 추진하고 있으나 ([제품 브로슈어 PDF](https://www.itsolution.co.kr/data/item/product_16901806822205.pdf), [5.0 출시 뉴스](https://www.neuro-cle.com/en/resource/newsroom/neuro-t-neuro-r-5-0-launch), 열람일: 2026-12-17), 웹 기반 다인 재검 대기열이나 95% 순차 신뢰 상한 자동 합격 게이트는 기본 내장 기능이 아닙니다.
10. **감사 추적 및 보고서:** `[문서 확인]`/`[미확인]` 학습·평가 결과 리포트 내보내기는 지원하나, 현장 판정 원장이나 A4 서명용 현장 검사 보고서는 상위 MES/SI 프로그램 영역입니다.
11. **검증 및 규제 산업 지원:** `[미확인]` 21 CFR Part 11/GAMP 5 기본 내장 인증 여부는 공개 문서에서 확인되지 않았습니다.
12. **다중 사용자 및 권한:** `[문서 확인]` Neuro-T Team/Pro 패키지에서 최대 1~4개 계정/GPU 동시 사용 라이선스를 제공하나, 대기업 표준 OIDC/SAML SSO·AD 직접 연동은 별도 커스텀 구축이 요구되는 경우가 있습니다 ([브로슈어 PDF](https://zincode.net/wp-content/uploads/2023/12/Neurocle-Product-Brochure.pdf), 열람일: 2026-12-17).
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` Neuro-T(Essential/Pro/Team)와 Neuro-R(PC Single/Multi/Unlimited 및 Embedded)로 구분되며, 학습 시 다중 GPU(최대 4GPU)와 대용량 DB용 고속 SSD를 권장합니다. 한국어·영어 등 지원하며 가격은 대리점 비공개 견적입니다 ([브로슈어 PDF](https://zincode.net/wp-content/uploads/2023/12/Neurocle-Product-Brochure.pdf), 열람일: 2026-12-17).
14. **사용자 불만 사항:** `[실연 확인]`/`[제조사 주장]` 노코드 스튜디오 완결성에 초점을 맞춘 구조상 ① 파이토치 코드 수준의 손실함수·백본 내부 직접 수정 자유도 제약, ② 글로벌 공장 표준 SSO/세부 감사 로그 및 실시간 라인 하드웨어(PLC/카메라) 직접 드라이버 내장이 부족해 결국 SI C++/C# 래퍼 개발 공수가 수반된다는 점이 현장 실무자 관점의 제약으로 지적됩니다 ([뉴스룸](https://www.neuro-cle.com/en/resource/newsroom/neuro-t-neuro-r-5-0-launch), 열람일: 2026-12-17).

---

### 2.8 SAIGE — SAIGE VISION (한국)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` 온프레미스 서버/PC 기반 **SAIGE VISION**에서 데이터 수집·전처리·라벨링 → 분류/검출/분할/OCR/이상 탐지 모델 학습 및 가상 결함 생성 보강 → 성능 검증 → **SAIGE VISION SDK**로 모델을 패키징해 생산 설비·라인 제어 소프트웨어에 탑재합니다 ([공식 솔루션](https://saige.ai/en/solution/saige-vision/), [마켓플레이스 안내](https://www.gov-ncloud.com/marketplace/SAIGE_VISION), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` 라벨링·데이터 관리 기능과 통합 MLOps 데이터 버전 관리를 제공하나, SAM2 또는 블라인드 2인 합의 검수 구체 사양은 공개 문서상 `[미확인]`입니다 ([마켓플레이스 안내](https://www.gov-ncloud.com/marketplace/SAIGE_VISION), 열람일: 2026-12-17).
3. **학습 자동화:** `[문서 확인]` GUI 기반 노코드 학습 워크플로, 데이터셋 버전 관리, 모델 학습·비교 파이프라인을 제공합니다 ([마켓플레이스 안내](https://www.gov-ncloud.com/marketplace/SAIGE_VISION), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]` **Anomaly Detection**(정상 이미지 기반 비정형 미지 결함 탐지)과 **Defect Generation**(실제 결함 유사 가상 결함 이미지 생성)을 정식 기능으로 제공하여 희귀 불량 학습 데이터 부족을 보완합니다 ([마켓플레이스 안내](https://www.gov-ncloud.com/marketplace/SAIGE_VISION), 열람일: 2026-12-17).
5. **미세·저대비 불량 및 고해상도 처리:** `[문서 확인]` 픽셀 단위 미세 결함 분할(`Segmentation`)과 저화질 이미지 고품질화(`Image Enhancement`), 그리고 이차전지 롤투롤 고속 라인 등 고해상도 연속 공정 검사 레퍼런스를 보유하고 있습니다 ([공식 VIMS](https://saige.ai/en/solution/saige-vims/), [마켓플레이스 안내](https://www.gov-ncloud.com/marketplace/SAIGE_VISION), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` 픽셀 분할 마스크, 이상 히트맵 및 모델 비교 평가를 제공하나, 통계적 순차 신뢰 상한 기반 자동 합격 게이트 유무는 `[미확인]`입니다.
7. **배포 대상 및 추론 속도:** `[문서 확인]` **SAIGE VISION SDK** 형태로 공장 내 GPU/PC 장비에 온프레미스 배포되어 고속 롤투롤·인라인 택타임을 충족합니다 ([공식 솔루션](https://saige.ai/en/solution/saige-vision/), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]`/`[제조사 주장]` 엔코더 연동, 카메라 트리거 신호 처리, 산업용 PLC 및 설비 인터페이스 연동을 지원하며 대기업 이차전지·디스플레이·PCB·자동차 양산 라인에 적용되어 있습니다 ([마켓플레이스 안내](https://www.gov-ncloud.com/marketplace/SAIGE_VISION), 열람일: 2026-12-17).
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]` 올인원 **MLOps**를 표방해 모델 모니터링, 현장 데이터 수집 및 버전 관리를 통합 지원합니다 ([마켓플레이스 안내](https://www.gov-ncloud.com/marketplace/SAIGE_VISION), 열람일: 2026-12-17).
10. **감사 추적 및 보고서:** `[제조사 주장]`/`[미확인]` MLOps 이력 관리는 갖추었으나 브라우저 인쇄 A4 서명 보고서나 공개 결정 원장 포맷 상세는 확인되지 않았습니다.
11. **검증 및 규제 산업 지원:** `[미확인]` 제약 21 CFR Part 11/GAMP 5 인증 여부는 공개 문서에서 확인되지 않았습니다.
12. **다중 사용자 및 권한:** `[문서 확인]` 해외 공장 전개를 위한 **다국어 라이선스** 및 멀티 사용자 환경을 지원합니다. 다만 폐쇄망 사내 LDAP/AD·SSO 직접 연동은 커스텀 보안 설정이 필요한 경우가 있습니다 ([마켓플레이스 안내](https://www.gov-ncloud.com/marketplace/SAIGE_VISION), 열람일: 2026-12-17).
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` 허용 GPU 개수, 서버/PC 대수, 현장 배포 라인 수 및 다국어 라이선스 단위로 과금되며, 가격은 비공개 RFP/맞춤 견적입니다 ([제품 비교 요약](https://impactflow.kr/product/saige-vision), [마켓플레이스 안내](https://www.gov-ncloud.com/marketplace/SAIGE_VISION), 열람일: 2026-12-17).
14. **사용자 불만 사항:** `[제조사 주장]`/`[미확인]` 조명 변화·설비 마모·로트 변경 등 현장 데이터 드리프트 발생 시 지속적인 재학습·배포 운영 공수가 요구되며, 폐쇄망 대기업 IT 보안/SSO 연동 시 초기 설정 복잡성이 지적됩니다. 공개 사용자 포럼 기반 불만 사례는 제한적입니다(`[미확인]`).

---

### 2.9 LAON PEOPLE — NAVI AI Pro (한국)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` **NAVI AI Pro** 스튜디오에서 데이터 분석(`Data Analyzer`) → 자동/보조 라벨링 → 공정 특화 모델(`MERCURY`·`MARS`·`VENUS`·`JUPITER`) 학습 → `AI Advisor` 가이드 기반 튜닝 및 평가 → CPU/GPU 추론 런타임 배포 및 3클릭 재학습 루프로 운영됩니다 ([제품 페이지](https://laonpeople.com/navi-ai-pro/), [원플로우 페이지](https://www.laonpeople.com/oneflowai/navi/), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` **Data Analyzer**를 통해 학습 전 데이터 이상치·클래스 불균형을 점검하며, **Active Learning** 기반 자동 라벨링(Auto Labeling)으로 라벨링 공수를 줄입니다 ([제품 페이지](https://laonpeople.com/navi-ai-pro/), 열람일: 2026-12-17).
3. **학습 자동화:** `[문서 확인]` 초보자용 간편 모드와 전문가용 세밀 설정 모드를 모두 제공하며, 클릭만으로 파라미터 튜닝과 **지속적 학습(Continual Learning)** 기반 3클릭 재학습을 수행해 전체 재학습 시 발생하는 과적합을 완화합니다 ([공식 블로그](https://laonpeople.com/blog/navi-ai-pro%EB%B6%88%EB%9F%89-%EC%9C%A0%ED%98%95%EC%9D%B4-%EB%B0%94%EB%80%8C%EC%96%B4%EB%8F%84-%ED%9D%94%EB%93%A4%EB%A6%AC%EC%A7%80-%EC%95%8A%EB%8A%94-%EC%A0%9C%EC%A1%B0ai-%EB%AA%A8%EB%8D%B8/), [뉴스 기사](https://www.fajournal.com/news/articleView.html?idxno=21420), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]` **JUPITER** 모듈이 정상(양품) 이미지 데이터만으로 미지 결함을 검출하는 비지도 학습과 **패치 트레인(Patch Train)**을 지원합니다 ([제품 페이지](https://laonpeople.com/navi-ai-pro/), [뉴스 기사](https://www.ddaily.co.kr/page/view/2021032209573363287), 열람일: 2026-12-17).
5. **미세·저대비 불량 및 고해상도 처리:** `[문서 확인]` `MARS`(비정형 영역 분할), `VENUS`(객체 검출 및 치수 측정) 및 패치 학습을 통해 고해상도·라인스캔 환경 대응을 지원합니다 ([제품 페이지](https://laonpeople.com/navi-ai-pro/), [라인스캔 기사](https://www.hellot.net/news/article.html?no=115877), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` 업계 최초 생성형 AI 코치인 **AI Advisor**를 탑재해 학습 결과 해석과 파라미터 조언을 대화형으로 제공합니다 ([제품 페이지](https://laonpeople.com/navi-ai-pro/), 열람일: 2026-12-17).
7. **배포 대상 및 추론 속도:** `[제조사 주장]` 고사양 GPU 없이 **저사양 CPU 환경에서도 1ms 이내 초고속 추론**이 가능한 경량 구조를 강점으로 내세우며, GPU 환경과 자체 하드웨어 라인업도 병행 지원합니다 ([제품 페이지](https://laonpeople.com/navi-ai-pro/), [머신비전 페이지](https://laonpeople.com/machine-vision/), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]`/`[제조사 주장]` GigE, USB3, CoaXPress 등 산업용 카메라와 프레임그래버(자체 보드·카메라 포함) 및 PLC 실시간 입출력 연동을 지원합니다 ([뉴스 기사](https://www.aitimes.kr/news/articleView.html?idxno=16337), [머신비전 페이지](https://laonpeople.com/machine-vision/), 열람일: 2026-12-17).
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]` 신규 불량 유형 유입 시 3클릭 재학습 및 지속 학습 업데이트가 강점이나, 순차 통계 신뢰 상한 기반 자동 합격 게이트는 `[미확인]`입니다 ([공식 블로그](https://laonpeople.com/blog/navi-ai-pro%EB%B6%88%EB%9F%89-%EC%9C%A0%ED%98%95%EC%9D%B4-%EB%B0%94%EB%80%8C%EC%96%B4%EB%8F%84-%ED%9D%94%EB%93%A4%EB%A6%AC%EC%A7%80-%EC%95%8A%EB%8A%94-%EC%A0%9C%EC%A1%B0ai-%EB%AA%A8%EB%8D%B8/), 열람일: 2026-12-17).
10. **감사 추적 및 보고서:** `[미확인]` 서명용 A4 보고서 또는 웹 결정 원장 내장 상세 사양은 공개 자료에서 확인되지 않았습니다.
11. **검증 및 규제 산업 지원:** `[미확인]` 21 CFR Part 11/GAMP 5 인증 여부는 공개 문서상 미확인입니다.
12. **다중 사용자 및 권한:** `[미확인]` 엔터프라이즈 OIDC/SAML SSO 및 2인 블라인드 라벨 검수 기능은 공개 자료상 확인되지 않았습니다.
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` 개발/런타임 분리 및 동글·소프트웨어 라이선스 방식이며 공정·카메라 수에 따라 견적 산정합니다(정가 비공개) ([제품 페이지](https://laonpeople.com/navi-ai-pro/), 열람일: 2026-12-17). 한국어/영어 등 지원.
14. **사용자 불만 사항:** `[실연 확인]`/`[미확인]` 고속 라인에서 대용량·라인스캔 영상 처리 시 PLC 통신 지연(택타임 병목)이나 다양한 서드파티 프레임그래버·카메라와의 동기화·버퍼 호환성 튜닝에 현장 엔지니어링 공수가 투입되는 점이 실무 한계로 언급됩니다 ([라인스캔 관련 기사](https://www.hellot.net/news/article.html?no=115877), 열람일: 2026-12-17).

---

### 2.10 MENOU — MENOU-TE & MENOU-RN (일본)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` 현장 내제화에 특화된 2종 패키지 구성입니다. **MENOU-TE**(학습·평가 스튜디오)에서 촬영 이미지 정리·어노테이션 → 다중 AI 태스크와 룰 기반 검사를 연결하는 **태스크 커넥션(Task Connection)** 플로우 설계 및 학습·검증 → **MENOU-RN**(런타임)에 모델을 넘겨 카메라 촬영·PLC 제어·실시간 양불 판정 및 결과 저장을 수행합니다 ([제품 페이지](https://menou.co.jp/ai-menou), [솔루션 소개](https://www.biprogy.com/solution/service/menou.html), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` 비전문가용 직관적 영역 마스킹·브러시 어노테이션과 학습/평가 분리 관리를 제공하나, SAM2 또는 블라인드 2인 검수 일치 점수는 `[미확인]`입니다 ([안내 페이지](https://menou-te.sfsite.me/), 열람일: 2026-12-17).
3. **학습 자동화:** `[문서 확인]` 코드 없이 GUI에서 10장 수준부터 학습을 시작할 수 있으며 다단계 태스크 파이프라인(예: 부품 위치 검출 → 영역 분할 → 룰 기반 면적 필터링)을 손쉽게 조합합니다 ([비교 가이드](https://manufacture.it-trend.jp/ai-visual-inspection/menou/), [대리점 PDF](https://www.daitron.co.jp/products/assets/uploads/MENOU-ff7faf83.pdf), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]` 10매 내외 소량 이미지 학습과 이상 영역 검출(비지도/준지도) 및 분할을 지원합니다 ([비교 가이드](https://manufacture.it-trend.jp/ai-visual-inspection/menou/), 열람일: 2026-12-17).
5. **미세·저대비 불량 및 고해상도 처리:** `[문서 확인]` 태스크 커넥션으로 대상 영역만 잘라(ROI 크롭) 후속 분할 모델에 넘기는 다단계 처리와 오토포커스·로봇 다면 촬영 패키지를 확장 지원합니다 ([제품 페이지](https://menou.co.jp/ai-menou), [보도자료](https://prtimes.jp/main/html/rd/p/000000043.000058407.html), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` 히트맵 오버레이와 함께 검출 결함의 면적·개수 임계치(룰 기반 후처리)를 조합해 최종 합부 기준을 직관적으로 설명·조정합니다 ([소개 PDF](https://www.sozo-saitama.or.jp/sozowp/wp-content/uploads/2024/05/%E3%82%A2%E3%83%97%E3%83%A9%E3%82%A4%E3%83%89AI%E5%A4%96%E8%A6%B3%E6%A4%9C%E6%9F%BB%E3%82%BD%E3%83%AA%E3%83%A5%E3%83%BC%E3%82%B7%E3%83%A7%E3%83%B3-%E8%B3%87%E6%96%99-%E7%B0%A1%E6%98%93Ver.pdf), 열람일: 2026-12-17).
7. **배포 대상 및 추론 속도:** `[문서 확인]` Windows 기반 PC(.NET/C# WPF 클라이언트 기반)에서 실행되며 실시간 컨베이어/선별기 라인에서 수백 밀리초 수준 택타임을 처리합니다 ([PR Times 사례](https://prtimes.jp/main/html/rd/p/000000011.000058407.html), [채용 공고 기술스택](https://www.workport.co.jp/globalpartners/details/711161366/408620976/), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]` **MENOU-RN**이 코드 작성 없이 화면 설정만으로 산업용 카메라(GigE/USB3), 조명, 디지털 I/O 및 주요 PLC(Modbus, TCP/IP 등)와 직접 통신해 컨베이어·리젝트·로봇을 제어합니다 ([제품 페이지](https://menou.co.jp/ai-menou), [제품 상세](https://mono.ipros.com/product/detail/2000740303/), 열람일: 2026-12-17).
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]` 현장 담당자가 추가 데이터를 수집해 MENOU-TE에서 재학습한 뒤 MENOU-RN에 반영하는 내제화 순환을 강조하나, 자동 통계적 순차 합격 게이트나 임베딩 드리프트 감시 대시보드는 `[미확인]`입니다 ([비교 가이드](https://manufacture.it-trend.jp/ai-visual-inspection/menou/), 열람일: 2026-12-17).
10. **감사 추적 및 보고서:** `[문서 확인]`/`[미확인]` 검사 이미지 및 판정 결과 로깅을 지원하나 21 CFR Part 11 전자서명이나 서명용 A4 보고서 내장 여부는 확인되지 않았습니다.
11. **검증 및 규제 산업 지원:** `[미확인]` 제약 21 CFR Part 11/GAMP 5 인증은 확인되지 않았습니다.
12. **다중 사용자 및 권한:** `[문서 확인]` 단일 Windows PC 내 현장 내제화 워크플로 중심이며, 웹 기반 OIDC/SAML SSO 및 다중 사용자 웹 검수 대기열은 지원하지 않습니다 (`[미확인]`).
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` 공개된 대리점/안내 기준 **초기 구축 약 125만 엔~ + 연간 런타임 라이선스 약 60만 엔~/라인** 수준이며 IT 도입 보조금 대상 사례가 많습니다 ([비용 기사](https://manufacture.it-trend.jp/ai-visual-inspection/article/ai-gaikan-kensa-hiyou/), [대리점 PDF](https://www.daitron.co.jp/products/assets/uploads/MENOU-ff7faf83.pdf), 열람일: 2026-12-17). 학습용 고사양 PC에서는 RTX 4090 등 고성능 GPU 워크스테이션을 권장합니다 ([뉴스](https://mfrdx.applied-g.com/news/menou-te/), 열람일: 2026-12-17). 주 언어는 일본어입니다.
14. **사용자 불만 사항:** `[실연 확인]`/`[문서 확인]` ① 노코드 패키지 특성상 복잡한 특수 PLC 래더 인터럽트·비정형 제어가 필요한 경우 C# 커스텀 확장 한계에 부딪힘, ② "누구나 쉽게 만든다"는 내제화 모델 때문에 초기 담당자 인사이동 시 다단계 태스크 커넥션 설계·라벨 기준이 전수되지 않아 **‘野良AI(방치된 사내 AI)’**화되는 거버넌스 리스크, ③ 고속 라인에서 저사양 PC 도입 시 추론 병목, ④ 결국 카메라·조명 등 광학계 재설계 공수가 빈번하다는 현장 과제가 지적됩니다 ([구축 사례](https://digital-shift.jp/flash_news/FN220314_3), 열람일: 2026-12-17).

---

### 2.11 HACARUS — HACARUS Check / HACARUS Check ZERO (일본)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` 전용 카메라·조명 또는 협동로봇 턴키 스테이션에서 이미지 획득 → **스파스 모델링(Sparse Modeling)** 기반 소량 양품·불량 듀얼 튜닝 학습 → 모델 검증 → 전용 산업용 PC 또는 에지 소프트웨어(`HACARUS Check ZERO`)로 배포해 PLC·로봇과 연동합니다 ([공식 사이트](https://check.hacarus.com/ja/), [플로우 안내](https://check.hacarus.com/ja/aisoftware/flow/), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` 소량 양품 데이터 중심 학습으로 대규모 바운딩 박스/폴리곤 수동 라벨링 부담 자체를 줄이는 설계이나, SAM2 분할이나 2인 블라인드 합의 라벨 검수는 `[미확인]`입니다 ([비교 리뷰](https://manufacture.it-trend.jp/ai-visual-inspection/hacarus-check/), 열람일: 2026-12-17).
3. **학습 자동화:** `[문서 확인]` 딥러닝과 달리 소수 데이터에서 희소 특징(Sparse Features)을 추출해 빠르게 수렴하는 듀얼 튜닝을 제공하며, 단시간 현장 셋업이 가능합니다 ([공식 사이트](https://check.hacarus.com/ja/), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]` 불량품이 거의 없는 현장에서 **소량의 양품 이미지만으로 이상 탐지 모델**을 생성하며, 소수 불량품이 확보된 경우 양품·불량을 함께 튜닝해 정확도를 보강합니다 ([공식 사이트](https://check.hacarus.com/ja/), 열람일: 2026-12-17).
5. **미세·저대비 불량 및 고해상도 처리:** `[문서 확인]` 고해상도 단일 카메라 외에 FANUC CRX, DENSO COBOTTA, Mitsubishi MELFA FR 등 **협동로봇 및 회전 스테이지와 다채널 조명을 결합한 360도 다면 검사**로 음영·난반사 사각지대 결함을 포착합니다 ([협동로봇 제품](https://hacarus.com/ja/services/check/crx/product/), [도입 사례](https://check.hacarus.com/ja/cobotta/casestudies/), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` 스파스 모델링 특성상 판정에 기여한 특징 영역을 시각적으로 드러내는 **설명 가능한 AI(XAI)** 출력을 강조합니다 ([비교 리뷰](https://manufacture.it-trend.jp/ai-visual-inspection/hacarus-check/), 열람일: 2026-12-17).
7. **배포 대상 및 추론 속도:** `[문서 확인]` 사전 세팅된 산업용 PC 또는 소프트웨어 단독 패키지(`HACARUS Check ZERO`), 턴키 로봇 셀 형태로 배포합니다 ([공식 보도자료](https://hacarus.com/ja/press-release/20250707-news/), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]` 복수 카메라·조명 직접 제어, **EtherNet/IP** 등 PLC·주변기기 제어 및 SI용 인테그레이션 키트를 제공합니다 ([파트너 안내](https://check.hacarus.com/ja/partner/), 열람일: 2026-12-17).
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]` 연차 AI 보수 서비스 옵션과 현장 재조정 절차를 제공하나, 웹 기반 자동 드리프트 감시나 순차 통계 현장 합격 게이트는 `[미확인]`입니다 ([보도자료](https://hacarus.com/ja/press-release/20220801/), 열람일: 2026-12-17).
10. **감사 추적 및 보고서:** `[미확인]` 21 CFR Part 11 전자서명이나 서명용 A4 검사 보고서 내장 여부는 공개 자료에서 확인되지 않았습니다.
11. **검증 및 규제 산업 지원:** `[문서 확인]` 다이캐스트(료비), 고무 패킹, 전자 기판 납땜(덴소텐), 화학 소재 등 제조 레퍼런스는 풍부하나, 제약 GMP 특화 인증은 `[미확인]`입니다 ([도입 사례](https://hacarus.com/ja/case-studies/), 열람일: 2026-12-17).
12. **다중 사용자 및 권한:** `[미확인]` 웹 기반 다인 RBAC이나 OIDC/SAML SSO 지원 여부는 공개 자료상 확인되지 않습니다.
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` 일본 내 공개 가격 예시가 매우 명확합니다: **PC 소프트웨어 세트 엔트리 198만 엔~ / 상위 350만~600만 엔(세별), 협동로봇 자동화 패키지 초기 1,390만~2,990만 엔(세별) + 익년 이후 AI 보수 선택 약 150만 엔/년**이며 연차 보수 또는 매절(구매) 선택이 가능합니다. 일본어·영어 지원 ([가격 보도자료](https://hacarus.com/ja/press-release/20220801/), [비교 리뷰](https://manufacture.it-trend.jp/ai-visual-inspection/hacarus-check/), 열람일: 2026-12-17).
14. **사용자 불만 사항:** `[제조사 주장]`/`[미확인]` 소프트웨어 단독 도입 대비 하드웨어·로봇 포함 턴키 도입 비용이 1,000만~3,000만 엔대에 달해 중소 현장 단독 예산으로는 부담이 크며, 범용 웹 MLOps·자체 SSO 기능이 약한 점이 한계입니다. 공개 포럼 불만은 확인되지 않았습니다(`[미확인]`).

---

### 2.12 Adacotech — AdaInspector / AdaInspector Cloud (일본)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` 웹 브라우저 **AdaInspector Cloud**에 정상(양품) 이미지 100~300매를 드래그앤드롭 업로드 → AIST 특허 기술 **HLAC(고차 국소 자기상관) 특징 추출** 모델 자동 학습 및 성능 평가 → 생성된 경량 모델을 다운로드해 공장 현장의 오프라인 일반 CPU PC에서 실시간 추론 실행합니다 ([제품 페이지](https://adacotech.co.jp/adainspector/), [대리점 안내](https://www.daitron.co.jp/products/adainspector.html), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` **무라벨 양품 학습**에 특화되어 있어 박스·마스크 라벨링 도구나 SAM2 보조가 핵심 경로가 아니며, 정상 데이터 묶음 중심 워크플로입니다 ([제품 비교](https://gembajournal.com/products/adacotech-adainspector), 열람일: 2026-12-17).
3. **학습 자동화:** `[문서 확인]` HLAC 수학적 특징 통계 기반이므로 딥러닝처럼 수십 시간 GPU 학습이나 하이퍼파라미터 튜닝 없이 클라우드에서 고속으로 모델이 생성됩니다 ([카탈로그](https://j-aix.or.jp/catalog/service/960/), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]` 불량 샘플 수집이 극히 어려운 현장에서 **100~300장의 정상 이미지만으로** 높은 정확도의 이상 탐지를 구현합니다 ([대리점 안내](https://www.daitron.co.jp/products/adainspector.html), 열람일: 2026-12-17).
5. **미세·저대비 불량 및 고해상도 처리:** `[제조사 주장]`/`[문서 확인]` 형상 변동이 큰 대상이나 정상 범위 편차가 존재하는 표면 결함 탐지에 적합하나, 다중 클래스 결함 분류·OCR·다단계 회전 정렬 크롭 파이프라인은 `[미확인]`입니다 ([제품 페이지](https://adacotech.co.jp/adainspector/), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` 웹 브라우저 상에서 양품/이상 점수 분포와 판정 결과를 검토해 과검/미검 임계값을 빠르게 재검증(PDCA 가속)할 수 있습니다 ([대리점 안내](https://www.daitron.co.jp/products/adainspector.html), 열람일: 2026-12-17).
7. **배포 대상 및 추론 속도:** `[문서 확인]` **고가의 GPU 없이 일반 CPU 기반 오프라인 PC에서도 고속 동작**하는 점이 최대 강점입니다 ([제품 비교](https://gembajournal.com/products/adacotech-adainspector), [업체 비교](https://www.visualinspection-eqp.com/manufacturer/adacotech.html), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]` API 제공 및 대리점(다이토론 등)·SI를 통한 GigE/USB3 카메라·PLC·기존 검사장치 연계 방식이며, 제품 자체에 Modbus/PROFINET/MELSEC 내장 PLC 게이트웨이가 기본 포함되어 있지는 않습니다 ([제품 비교](https://gembajournal.com/products/adacotech-adainspector), 열람일: 2026-12-17).
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]` 클라우드 재학습 PDCA는 빠르나, 현장 라인의 자동 드리프트 감시·통계적 순차 자동 합격 게이트·현장 작업자 재검 대기열은 `[미확인]`입니다.
10. **감사 추적 및 보고서:** `[미확인]` 상세 감사 로그·서명용 A4 보고서 스펙은 개별 영업 문의 사항입니다.
11. **검증 및 규제 산업 지원:** `[미확인]` 21 CFR Part 11/GAMP 5 지원 여부는 공개 자료에서 확인되지 않았습니다.
12. **다중 사용자 및 권한:** `[문서 확인]` AdaInspector Cloud 계정 관리 기능은 제공하나, 세부 역할 RBAC 및 OIDC/SAML SSO 지원 여부는 `[미확인]`입니다 ([영어 대응 발표](https://adacotech.co.jp/news/3378/), 열람일: 2026-12-17).
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` 클라우드 SaaS 학습 + 오프라인 런타임 배포 구조, 초기 PoC 무상 검증 사례가 많으나 정가는 비공개 개별 견적입니다. 일본어 및 영어 UI 지원 ([비교 요약](https://aiagent-navi.com/physical-ai/ai-visual-inspection-comparison/), [영어 대응 기사](https://aismiley.co.jp/ai_news/ai-english-speak-anomaly-detection/), 열람일: 2026-12-17).
14. **사용자 불만 사항:** `[문서 확인]`/`[미확인]` ① 학습 단계가 클라우드(`AdaInspector Cloud`) SaaS에 의존하므로 완전 폐쇄망 사내 자체 호스팅을 요구하는 대기업 보안 정책과 충돌할 수 있음, ② HLAC 이상 탐지 단일 패러다임에 집중되어 다중 결함 분류·OCR·복합 계측 파이프라인 수요에는 별도 툴 병행이 필요, ③ PLC/카메라 연동이 SI 커스텀 의존적이라는 한계가 있습니다.

---

### 2.13 Maddox AI (독일)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` 기존 또는 신규 라인 카메라 영상 수집 → 웹 플랫폼 내 노코드 데이터셋 구축·학습·검증 → **원클릭(One-Click) 에지 배포** → AI 비전 판정과 공정/기계 데이터를 통합한 **Quality Intelligence & Process Agent** 대시보드로 근본 원인 분석까지 연결합니다 ([공식 사이트](https://www.maddox.ai/en/), [전시 소개](https://sps.mesago.com/nuernberg/en/exhibitor-search.detail.html/maddox-ai-gmbh.html), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[제조사 주장]` 직관적 데이터셋 생성·라벨링 도구를 내장하여 비전 비전문가의 준비 시간을 단축합니다 ([공식 사이트](https://www.maddox.ai/en/), 열람일: 2026-12-17). SAM2·블라인드 2인 검수 세부는 `[미확인]`입니다.
3. **학습 자동화:** `[문서 확인]` 노코드/로우코드 자동 학습 및 테스트 파이프라인을 통해 전통 머신비전 대비 최대 10배 빠른 구축을 표방합니다 ([파트너 소개](https://fineeng.eu/maddox-ai-the-ai-quality-platform-to-automate-visual-inspections/), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[제조사 주장]` 정상 변동(빛 반사·제품 편차)과 실제 불량을 구별해 **과검출(Pseudo-scrap) 대폭 감소**에 주력하며 이상 탐지·분류·검출을 제공합니다 ([전시 소개](https://sps.mesago.com/nuernberg/en/exhibitor-search.detail.html/maddox-ai-gmbh.html), 열람일: 2026-12-17).
5. **미세·저대비 불량 및 고해상도 처리:** `[제조사 주장]` 케이블, 자동차 부품, 금속 표면의 반사·조명 변화 환경에서 기존 노후 카메라를 교체하지 않고도 결함을 판별하는 레트로핏(Retrofit) 역량을 강조합니다 ([공식 사이트](https://www.maddox.ai/en/), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` 모델 검증 뷰와 함께, 공정 편차를 감지하고 개선 조치를 제안하는 **Agentic AI 기반 Process Agent** 분석 화면을 제공합니다 ([공식 사이트](https://www.maddox.ai/en/), 열람일: 2026-12-17).
7. **배포 대상 및 추론 속도:** `[문서 확인]` 에지 디바이스 및 온프레미스 서버 원클릭 배포를 지원하나 구체적 ONNX/TensorRT 프레임워크 및 밀리초 수치는 공개 문서상 `[미확인]`입니다 ([공식 사이트](https://www.maddox.ai/en/), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]` 신규 또는 기존 산업용 카메라·PLC 자동화 라인과 연동하며 공정 데이터와 검사 결과를 통합합니다 ([공식 사이트](https://www.maddox.ai/en/), 열람일: 2026-12-17). 세부 지원 PLC 프로토콜 전체 목록은 `[미확인]`입니다.
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]` 실시간 공정 편차 감시, 다중 공장(Multi-plant) 확장 관리, **승인된 인원만 모델을 업데이트·배포할 수 있는 역할 기반 변경 통제**를 제공합니다 ([공식 사이트](https://www.maddox.ai/en/), 열람일: 2026-12-17).
10. **감사 추적 및 보고서:** `[제조사 주장]`/`[미확인]` 중앙 품질 대시보드와 근본 원인 분석 리포트를 제공하나 A4 인쇄 서명 서식 및 웹훅 스펙 세부는 비공개입니다.
11. **검증 및 규제 산업 지원:** `[미확인]` 21 CFR Part 11/GAMP 5 인증 여부는 공개 문서에서 확인되지 않았습니다.
12. **다중 사용자 및 권한:** `[문서 확인]` 모델 배포 권한 분리를 포함한 역할 기반 접근 제어를 지원합니다 ([공식 사이트](https://www.maddox.ai/en/), 열람일: 2026-12-17). OIDC/SAML SSO 지원 세부는 `[미확인]`입니다.
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` 엔터프라이즈 B2B 맞춤형 SaaS/영구 라이선스 및 프로젝트 스코핑 견적(정가 비공개)입니다. 영어·독일어 지원 ([공식 사이트](https://www.maddox.ai/en/), 열람일: 2026-12-17).
14. **사용자 불만 사항:** `[미확인]` 공개 API 문서, 하드웨어 요구 사양, 독립 포럼 사용자 불만 정보가 외부에 거의 공개되어 있지 않아 PoC 전 기술 검증 투명성이 낮다는 점이 한계입니다.

---

### 2.14 DENKweit — DENK Vision AI Hub / DENKnet (독일)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` 기존 생산 라인 카메라 이미지 수집 → **DENK Vision AI Hub**(클라우드/Azure)에서 **DENK 1-Click Tool**로 라벨링 → 독자 범용 비전 모델 **DENKnet** 학습 → **C++ 라이브러리, Docker 컨테이너(Protobuf API), SDK, 오프라인 분석기 또는 IDS NXT 카메라**로 라인 투입합니다 ([제품 페이지](https://denkweit.com/en/denknet/vision-ai), [자동화 페이지](https://denkweit.com/en/industries/automation), [IDS 연동 문서](https://en.ids-imaging.com/newsroom-news-article/items/denk-docs-integration-guide-released.html), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` 지능형 엣지 검출 기반 **DENK 1-Click Annotation Tool**이 클릭 한 번으로 객체 윤곽을 따 주어 데이터 준비 시간을 최대 90% 절감한다고 안내합니다 ([품질관리 페이지](https://denkweit.com/en/ai-applications/quality-control), 열람일: 2026-12-17).
3. **학습 자동화:** `[문서 확인]` 코딩 없이 Hub에서 자동 학습·관리하며 신규 제품 변형(Variants) 추가 시 즉각적인 재학습이 가능합니다 ([자동화 페이지](https://denkweit.com/en/industries/automation), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]`/`[제조사 주장]` 독자 **DENKnet** 백본을 통해 **최소 15장의 이미지**만으로도 높은 성능을 내는 소량 학습을 핵심 차별점으로 내세웁니다 ([Microsoft 마켓플레이스](https://marketplace.microsoft.com/en-mt/product/denkweitgmbh1694519869215.denkweit_visionaihub), 열람일: 2026-12-17).
5. **미세·저대비 불량 및 고해상도 처리:** `[문서 확인]` 특수 조명 박스나 Lab 세팅 없이 일반 공장 조명·기존 카메라 환경에서 작동하며, **DENK-OCR** 모듈로 금속 각인·광택·흐린 문자까지 판독합니다 ([IDS DENKnet 소개](https://en.ids-imaging.com/denknet.html), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` Hub 및 오프라인 분석기에서 분할 마스크·박스 예측·OCR 결과 검증을 지원합니다 ([품질관리 페이지](https://denkweit.com/en/ai-applications/quality-control), 열람일: 2026-12-17).
7. **배포 대상 및 추론 속도:** `[문서 확인]` **Docker 컨테이너(Protobuf API), C++ 네이티브 라이브러리, 소형 산업용 PC 에지, 그리고 IDS NXT 카메라 생태계**로 폭넓게 배포합니다 ([IDS 통합 가이드](https://en.ids-imaging.com/newsroom-news-article/items/denk-docs-integration-guide-released.html), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]` C++/Protobuf API 및 IDS NXT 연동을 통해 기존 카메라·선별 라인·PLC 제어 시스템에 결합하나, 내장 PLC 드라이버(MELSEC/XGT/PROFINET) 직접 번들 여부는 `[미확인]`입니다 ([자동화 페이지](https://denkweit.com/en/industries/automation), 열람일: 2026-12-17).
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]` Hub에서 모델 관리·버전 업데이트를 수행하나, 현장 작업자 재검 대기열·순차 통계 자동 합격 게이트·임베딩 드리프트 자동 감지는 `[미확인]`입니다.
10. **감사 추적 및 보고서:** `[미확인]` 서명용 A4 검사 보고서 또는 결정 원장 스펙은 공개 문서에서 확인되지 않았습니다.
11. **검증 및 규제 산업 지원:** `[미확인]` 21 CFR Part 11/GAMP 5 인증 여부는 공개 문서상 미확인입니다.
12. **다중 사용자 및 권한:** `[문서 확인]` 클라우드 Hub(Azure 기반) 다중 사용자 협업이 가능하나 세밀한 2인 검수·SSO 사양은 `[미확인]`입니다 ([Microsoft 마켓플레이스](https://marketplace.microsoft.com/en-mt/product/denkweitgmbh1694519869215.denkweit_visionaihub), 열람일: 2026-12-17).
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` Azure 마켓플레이스 및 엔터프라이즈 온보딩 계약으로 제공되며 정가 비공개입니다. 독일어·영어 지원 ([Microsoft 마켓플레이스](https://marketplace.microsoft.com/en-mt/product/denkweitgmbh1694519869215.denkweit_visionaihub), 열람일: 2026-12-17).
14. **사용자 불만 사항:** `[미확인]` 공개 포럼 불만은 확인되지 않았으나, 학습 Hub가 클라우드(Azure) 중심이라는 점과 국내(한국/일본) 전용 PLC 프로토콜·한국어 UI 부재가 아시아 현장 도입 시 제약이 될 수 있습니다.

---

### 2.15 Solomon — SolVision (대만)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` Windows 기반 **SolVision** GUI에서 산업용 카메라 이미지 획득 → 1~5장 소수 샘플 라벨링 및 내장 데이터 증강 → 딥러닝 학습 및 혼동 행렬 검증 → **TensorRT** 최적화 및 다중 GPU 병렬 추론 설정 → 내장 TCP/IP·Modbus 또는 20+ 로봇 브랜드 연동 인터페이스를 통해 라인 투입합니다 ([제품 페이지](https://www.solomon-3d.com/products/solvision/), [카탈로그 PDF](https://www.solomon-3d.com/wp-content/uploads/2023_SolVision_Catalog_EN_0515_High.pdf), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` 매뉴얼·제품 페이지 기준 **Auto-Labeling** 및 회전·크기·밝기 내장 **Data Augmentation** 도구를 제공합니다 ([제품 페이지](https://www.solomon-3d.com/products/solvision/), 열람일: 2026-12-17).
3. **학습 자동화:** `[문서 확인]` 비전문가용 노코드 툴킷과 내장 증강·검증 자동화를 지원합니다 ([제품 페이지](https://www.solomon-3d.com/products/solvision/), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]`/`[제조사 주장]` **1~5장의 극소량 샘플 이미지(Few-Shot Learning)**로 새로운 결함이나 객체를 인식하는 빠른 학습 능력을 핵심 강점으로 제시합니다 ([제품 페이지](https://www.solomon-3d.com/products/solvision/), [솔루션 안내](https://vision.solomon.co.th/solvision/), 열람일: 2026-12-17).
5. **미세·저대비 불량 및 고해상도 처리:** `[문서 확인]` 인스턴스 분할, 객체 계수, OCR, 그리고 에지 컴퓨터에서 **다중 GPU 병렬 결함 검출(Parallel Defect Detection)**을 지원해 다수 고해상도 카메라 피드를 동시 처리합니다 ([파트너 소개](https://www.vistechautomation.com/solvision/), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` GUI 내 **혼동 행렬(Confusion Matrix)**, 클래스별 정확도, 인스턴스 분할 마스크 오버레이 시각화를 제공합니다 ([제품 페이지](https://www.solomon-3d.com/products/solvision/), 열람일: 2026-12-17).
7. **배포 대상 및 추론 속도:** `[문서 확인]` Windows 산업용 PC + NVIDIA GPU 환경에서 **NVIDIA TensorRT**를 활용해 밀리초 단위 추론과 다중 GPU 분산 처리를 수행합니다 ([파트너 소개](https://www.vistechautomation.com/solvision/), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]` GigE/USB3/면·라인스캔 산업용 카메라 전반을 지원하며, **TCP/IP 및 Modbus 프로토콜을 추가 비용 없이 기본 내장**합니다. 또한 20개 이상 주요 산업용 로봇 브랜드와의 네이티브 연결 훅을 제공합니다 ([대만 안내](https://solomon-3d.mesvr.tw/products/solvision/), [솔루션 안내](https://vision.solomon.co.th/solvision/), 열람일: 2026-12-17).
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]` 워크스테이션 로컬 실행·프로젝트 전환 중심이며, 웹 기반 드리프트 경보·순차 통계 자동 합격 게이트·현장 작업자 재검 대기열은 `[미확인]`입니다.
10. **감사 추적 및 보고서:** `[미확인]` 서명용 A4 보고서 또는 웹 결정 원장 내장 여부는 공개 문서상 미확인입니다.
11. **검증 및 규제 산업 지원:** `[미확인]` 21 CFR Part 11/GAMP 5 인증은 공개 문서에서 확인되지 않았습니다.
12. **다중 사용자 및 권한:** `[문서 확인]`/`[실연 확인]` PC 워크스테이션 기반 로컬 계정 체계가 주류여서, 공장 IT 부서가 요구하는 중앙 SAML/OIDC SSO 및 통합 감사 추적 구축은 어렵다는 제약이 보고됩니다.
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` NVIDIA GPU 탑재 산업용 PC 필수, 노드/런타임 전용 및 개발용 라이선스 분리, PoC 샘플 평가 후 개별 견적(정가 비공개)입니다. 번체·간체 중국어, 영어, 일본어, 한국어 등 다국어를 지원합니다 ([제품 홈](https://www.solomon-3d.com/products/), [대만 안내](https://solomon-3d.mesvr.tw/products/solvision/), 열람일: 2026-12-17).
14. **사용자 불만 사항:** `[실연 확인]` ① 고가 상용 소프트웨어로 3D/AI 모듈 라이선스 초기 비용이 높아 중소기업 진입 장벽이 존재함, ② 로컬 Windows 계정 위주여서 공장 전체 OT-IT SSO 통합·감사 요구를 충족하기 어려움, ③ 특정 국산/로컬 PLC 프로토콜이나 중국·한국 로컬 MES 연동 자료가 해강(Hikrobot)·아추(Aqrose) 대비 상대적으로 적다는 지적이 있습니다.

---

### 2.16 Aqrose (아추과기 / 阿丘科技) — AIDI (중국)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` Windows 기반 GUI 스튜디오에서 데이터셋 수집 → **8대 AI 모듈**(분할·검출·분류·비지도 분할·비지도 분류·위치결정·OCR·조립 검사) 선택 및 **다중 모듈 직렬/분지 연결(Flow)** → 소수 샘플 라벨링 및 학습·검증 → **C++ / C# SDK**로 모델을 내보내 설비 제어 상위기(호스트 PC)에 임베드해 라인 투입합니다 ([공식 제품 페이지](https://cn.aqrose.com/aidi.html), [제품 상세](https://www.iteschina.com/zh-cn/products/details/22468), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` 8대 모듈 통합 그래픽 어노테이션 도구를 제공하며, 비지도 모듈을 통한 무라벨 영역 검출도 병행합니다 ([기술 소개](https://www.brigtrack.com/products_detail/163), 열람일: 2026-12-17). SAM2 대화형 제안 또는 블라인드 2인 합의 점수는 `[미확인]`입니다.
3. **학습 자동화:** `[문서 확인]` 코딩 없는 그래픽 인터페이스에서 소량 표본 기반 빠른 학습과 점진적 증분 학습(Incremental Learning)을 지원합니다 ([공식 제품 페이지](https://cn.aqrose.com/aidi.html), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]` 클래스당 **20~30장 수준의 소량 샘플(Few-shot)** 학습을 강조하며, 비지도 분할·비지도 분류 모듈이 양품 단독 학습으로 이물·스크래치·오염 같은 미지 결함을 검출합니다 ([공식 제품 페이지](https://cn.aqrose.com/aidi.html), 열람일: 2026-12-17).
5. **미세·저대비 불량 및 고해상도 처리:** `[문서 확인]`/`[제조사 주장]` 분할 모듈이 **최소 3픽셀(3px) 크기의 초미세·저대비 결함**을 포착하도록 설계되어 있으며, 3C·디스플레이 패널·반도체·배터리 셀 검사용 모듈 직렬(위치결정 후 크롭→분할) 파이프라인을 지원합니다 ([공식 제품 페이지](https://cn.aqrose.com/aidi.html), [기술 기사](https://cloud.tencent.com/developer/article/1633298), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` 픽셀 분할 마스크, 이상 점수 히트맵, 정밀도·재현율·결함 면적/개수 후처리 규칙 평가를 제공합니다 ([기술 소개](https://www.brigtrack.com/products_detail/163), 열람일: 2026-12-17).
7. **배포 대상 및 추론 속도:** `[문서 확인]` Windows 기반 GPU 산업용 PC에 C++/C# SDK로 배포되며 고속 인라인 택타임용 경량화 네트워크 추론을 지원합니다 ([제품 상세](https://www.iteschina.com/zh-cn/products/details/22468), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]`/`[실연 확인]` SDK 라이브러리 형태이므로 카메라 드라이버(Hikrobot·Basler 등) 및 PLC/I/O 연동은 고객사의 C++/C# 상위 제어 SW에서 통합하는 것이 일반적입니다.
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]` 증분 학습 기반 현장 업데이트를 지원하나, 중앙 웹 기반 드리프트 대시보드나 순차 통계 현장 합격 게이트는 기본 내장 기능이 아닙니다 (`[미확인]`).
10. **감사 추적 및 보고서:** `[미확인]` 서명용 A4 보고서 또는 웹 결정 원장 기능은 공개 자료상 확인되지 않았습니다.
11. **검증 및 규제 산업 지원:** `[미확인]` 21 CFR Part 11/GAMP 5 인증 여부는 공개 문서에서 확인되지 않았습니다.
12. **다중 사용자 및 권한:** `[실연 확인]` 로컬 산업용 PC 폐쇄 운영 중심이므로 사내 LDAP/AD·OIDC/SAML SSO 및 미세 감사 추적을 MES/SCADA와 연동하려면 별도 커스텀 개발이 필요합니다.
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` Windows 전용, NVIDIA CUDA GPU(VRAM 6~8GB 이상 권장, 고해상도/다중 모듈 직렬 시 상향) 필수, **모듈별·버전별(표준/전문/플래그십) USB 하드웨어 동글 과금** 방식입니다(통상 세트당 수만 위안대 추정, 정가 비공개) ([공식 제품 페이지](https://cn.aqrose.com/aidi.html), 열람일: 2026-12-17). 주 언어는 중국어·영어입니다.
14. **사용자 불만 사항:** `[실연 확인]` ① 고해상도 이미지 처리 및 다중 모듈 직렬 연결 시 GPU VRAM·사양 요구치가 급증해 하드웨어 비용 부담이 큼, ② 강한 반사·복잡한 배경 노이즈·공정 변동이 큰 약결함 환경에서 비지도 모듈 과검 발생 시 튜닝 난이도가 높고, 지도 학습은 정밀 수동 라벨링 의존도가 큼, ③ USB 동글 종속과 기업 IT SSO/감사 로깅 기본 부재가 단점으로 꼽힙니다 ([기술 기사](https://cloud.tencent.com/developer/article/2014353), 열람일: 2026-12-17).

---

### 2.17 Hikrobot (해강로봇 / 海康机器人) — VisionMaster (VM) (중국)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` Windows 기반 **VisionMaster(VM)** 스튜디오에서 **드래그앤드롭 플로우차트(Flowchart)**로 `이미지 소스(카메라/폴더) → 캘리브레이션 → 기하 위치결정 → 룰 기반 측정/바코드 → 딥러닝 모듈(분할·분류·OCR·검출·비지도 이상) → 논리 분기·계산 → PLC/IO 통신 출력` 전체 파이프라인을 노코드로 조립한 뒤 단독 실행하거나, 솔루션을 내보내 **C++/C# SDK**로 커스텀 장비 SW에 임베드합니다 ([공식 제품](https://www.hikrobotics.com/cn/machinevision/visionmaster/), [매뉴얼 PDF](https://www.miiteec.org.cn/ueditor/php/upload/file/20190710/VisionMaster%E7%AE%97%E6%B3%95%E5%B9%B3%E5%8F%B0%E7%94%A8%E6%88%B7%E6%89%8B%E5%86%8CV3.0.2.pdf), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` 딥러닝 모듈 내장 그래픽 라벨링 도구를 제공하나, 웹 기반 2인 블라인드 검수 일치 점수나 SAM2 대화형 제안 상세는 `[미확인]`입니다.
3. **학습 자동화:** `[문서 확인]` 룰 기반 140+ 알고리즘과 함께 딥러닝 분할·분류·검출·OCR·이상 탐지 학습 도구를 그래픽 UI로 통합 제공합니다 ([공식 비교](https://www.hikrobotics.com/cn/machinevision/productcompare/?firstModuleId=27&secondaryModuleId=249), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]` 딥러닝 **비지도 이상 탐지(Unsupervised Anomaly Detection)** 모듈을 포함해 정상 샘플만으로 표면 결함을 검출할 수 있습니다 ([공식 제품](https://www.hikrobotics.com/cn/machinevision/visionmaster/), 열람일: 2026-12-17).
5. **미세·저대비 불량 및 고해상도 처리:** `[문서 확인]` 전통 머신비전의 정밀 위치 보정(형상 매칭·마크 정렬)·서브픽셀 계측으로 ROI를 먼저 정렬한 뒤 딥러닝 모듈에 입력할 수 있으며, Hikrobot 면·라인스캔 고해상도 카메라와 긴밀히 연동됩니다 ([매뉴얼 PDF](https://www.miiteec.org.cn/ueditor/php/upload/file/20190710/VisionMaster%E7%AE%97%E6%B3%95%E5%B9%B3%E5%8F%B0%E7%94%A8%E6%88%B7%E6%89%8B%E5%86%8CV3.0.2.pdf), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` 각 플로우 노드의 실행 시간(ms), 중간 처리 이미지, 치수 수치, 히트맵 및 논리 판정 분기를 실시간 디버깅 창에서 확인합니다 ([매뉴얼 PDF](https://www.miiteec.org.cn/ueditor/php/upload/file/20190710/VisionMaster%E7%AE%97%E6%B3%95%E5%B9%B3%E5%8F%B0%E7%94%A8%E6%88%B7%E6%89%8B%E5%86%8CV3.0.2.pdf), 열람일: 2026-12-17).
7. **배포 대상 및 추론 속도:** `[문서 확인]` Windows PC(일반 CPU에서 룰 기반 실행, DL 모듈 사용 시 NVIDIA CUDA GPU 필수) 및 Hikrobot 스마트 카메라/비전 컨트롤러에서 실행됩니다 ([공식 QA](https://www.hikrobotics.com/cn/machinevision/service/vcollege/QA/?module=%E5%B8%B8%E8%A7%81%E9%97%AE%E7%AD%94), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]` 업계 최상위 현장 연동성을 갖추어 **Siemens, Mitsubishi, Omron 등 주요 PLC 프로토콜, Modbus, TCP/UDP, 직렬, 광절연 IO 보드, 다중 카메라 동시 트리거**를 플로우 노드에서 바로 설정합니다 ([매뉴얼 PDF](https://www.miiteec.org.cn/ueditor/php/upload/file/20190710/VisionMaster%E7%AE%97%E6%B3%95%E5%B9%B3%E5%8F%B0%E7%94%A8%E6%88%B7%E6%89%8B%E5%86%8CV3.0.2.pdf), 열람일: 2026-12-17).
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]` 실행 오류·조작 로그 기록은 지원하나, 통계적 순차 신뢰 상한 자동 합격 게이트나 웹 기반 중앙 드리프트 감시·다인 재검 대기열은 없습니다 ([개발자 포스트](https://blog.csdn.net/weixin_46840707/article/details/125674964), 열람일: 2026-12-17).
10. **감사 추적 및 보고서:** `[문서 확인]` 로컬 사용자 조작 로그·솔루션 변경 로그·오류 로그를 저장합니다 ([개발자 포스트](https://blog.csdn.net/weixin_46840707/article/details/125674964), 열람일: 2026-12-17). 서명용 A4 보고서 내장은 `[미확인]`입니다.
11. **검증 및 규제 산업 지원:** `[미확인]` 21 CFR Part 11/GAMP 5 인증 여부는 공개 문서에서 확인되지 않았습니다.
12. **다중 사용자 및 권한:** `[문서 확인]` 로컬 역할별 권한(작업자/엔지니어/관리자)으로 특정 알고리즘 수정·열람을 잠그고 SDK에서 커스텀 토큰 인증을 구현할 수 있으나, 엔터프라이즈 OIDC/SAML SSO는 기본 미지원입니다 ([기술 컬럼](https://wenku.csdn.net/column/11znneoyxb), 열람일: 2026-12-17).
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` **전용 USB 암호화 동글**(`iMVS-VM-6200` 기초 비전용, `iMVS-VM-7200` 딥러닝/고급 기능용 등)로 라이선스를 판매합니다. 기초 동글은 전자상거래 유통가 기준 약 1천 위안대부터 보급되며, 딥러닝 포함 동글은 수천~1만 위안대 이상입니다 ([상품 검색](https://item.jd.com/10230519401492.html), [쇼핑몰 목록](https://www.taobao.com/list/item/NUxjRVpkTUpPK2VZSDYrTnhiRm9HQT09.htm), 열람일: 2026-12-17). 중국어·영어 UI 제공.
14. **사용자 불만 사항:** `[실연 확인]`/`[문서 확인]` ① **"암호화 동글 미검출" 및 "로컬 License Manager(LM) 통신 오류"**가 방화벽/서비스 중단 시 빈번한 현장 트러블슈팅 요인으로 보고됨, ② 장시간 대용량 이미지·다중 카메라 병렬 처리 시 캐시 미해제로 인한 **메모리 부족(OOM) 또는 간헐적 크래시** 주의, ③ 메이저 버전 간(V3.x→V4.x) 구형 솔루션 호환성 주의, ④ HALCON 대비 극한 저수준 커스텀 수학 연산자 확장 자유도가 플랫폼 프레임워크에 제약되며 비(非)해강 카메라·하드웨어 조합 시 추가 디버깅이 필요하다는 점이 지적됩니다 ([동글 오류 질문](https://blog.csdn.net/m0_51233386/article/details/149810531), [공식 QA](https://www.hikrobotics.com/cn/machinevision/service/vcollege/QA/?module=%E5%B8%B8%E8%A7%81%E9%97%AE%E7%AD%94), 열람일: 2026-12-17).

---

### 2.18 Overview.ai — OV20i & OV80i (미국)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` 일체형 스마트 카메라(`OV20i` 또는 `OV80i`)를 전원과 네트워크에 연결한 뒤 별도 PC 소프트웨어 설치 없이 **웹 브라우저로 카메라에 직접 접속 → 라이브 뷰 촬영·노출 설정 → 노코드 분류/분할 학습 → 내장 Node-RED 플로우로 로직·HMI 대시보드·PLC 프로토콜 매핑 → 즉시 온디바이스 실행**이 완결됩니다 ([제품 개요](https://www.overview.ai/product/), [OV20i](https://www.overview.ai/products/ov20i/), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` 브라우저 내장 직관적 분류/세그멘테이션 라벨링을 제공하나, 다인 블라인드 2인 검수 일치 점수는 `[미확인]`입니다.
3. **학습 자동화:** `[문서 확인]` 비전·ML 지식이 없는 자동화 엔지니어도 카메라 자체 GPU(Jetson Xavier NX 등)에서 곧바로 노코드 학습을 수행합니다 ([OV20i](https://www.overview.ai/products/ov20i/), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]`/`[제조사 주장]` 소량 샘플로 분류·분할 학습을 빠르게 수행하나, MVTec Global Context와 같은 전용 논리 이상 탐지 사양은 `[미확인]`입니다 ([제품 개요](https://www.overview.ai/product/), 열람일: 2026-12-17).
5. **미세·저대비 불량 및 고해상도 처리:** `[문서 확인]` **OV80i**는 8.3MP Sony IMX334(3840×2160) 센서와 C-마운트 렌즈(텔레센트릭 포함) 교체 지원으로 **시야(FOV)의 0.1% 미만 미세 결함**을 검출합니다 ([OV80i](https://www.overview.ai/products/ov80i/), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` 브라우저 화면에서 세그멘테이션 결함 마스크, 신뢰도 점수, Node-RED 기반 커스텀 HMI 결과 대시보드를 실시간 확인합니다 ([OV20i](https://www.overview.ai/products/ov20i/), 열람일: 2026-12-17).
7. **배포 대상 및 추론 속도:** `[문서 확인]` 카메라 온디바이스 배포 전용(`OV20i`: Jetson Xavier NX 21 TOPS·1.6MP IMX296, 온보드 약 30만 장 저장; `OV80i`: 8.3MP 고성능 다중 카메라 연동형)이며 클라우드 의존 없이 에지에서 실행됩니다 ([OV20i](https://www.overview.ai/products/ov20i/), [OV80i](https://www.overview.ai/products/ov80i/), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]` 카메라 내부에 **Node-RED**가 탑재되어 있고 **EtherNet/IP, PROFINET, OPC UA, Modbus TCP, MQTT** 및 디지털 I/O를 별도 게이트웨이 PC 없이 기본 지원합니다 ([제품 개요](https://www.overview.ai/product/), [리뷰](https://hokai.io/hub/tools/overview-ai), 열람일: 2026-12-17).
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]` 카메라 온보드 이미지 저장소(약 30만 장) 및 엔터프라이즈 관리 변형(`OV Spark` 등)을 제공하나, 통계적 95% 순차 신뢰 상한 자동 합격 게이트나 다중 사용자 라벨 검수는 `[미확인]`입니다 ([제품 뉴스](https://www.overview.ai/news/overview-launches-ov10i-ov80i-smart-cameras/), 열람일: 2026-12-17).
10. **감사 추적 및 보고서:** `[미확인]` 서명용 A4 보고서 또는 21 CFR Part 11 감사 추적 기능은 공개 자료에서 확인되지 않았습니다.
11. **검증 및 규제 산업 지원:** `[미확인]` 21 CFR Part 11/GAMP 5 인증 여부는 공개 문서상 미확인입니다.
12. **다중 사용자 및 권한:** `[미확인]` 브라우저 직접 접속형 스마트 카메라이므로 사내 OIDC/SAML SSO 및 세밀한 다인 RBAC은 `[미확인]`입니다.
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` **완전 공개 정가 & 반복 소프트웨어 구독료 없음(One-time Hardware Purchase)**이 업계에서 이례적으로 투명합니다: **OV10i 약 $4,450, OV20i 약 $9,450, OV80i 약 $13,450~$14,450**(렌즈·케이블·브래킷 별도) ([온라인 샵](https://www.overview.ai/shop/), [가격 분석](https://hokai.io/hub/tools/overview-ai), 열람일: 2026-12-17).
14. **사용자 불만 사항:** `[실연 확인]`/`[문서 확인]` ① 기존 고객사의 타사 산업용 카메라(GigE/CoaXPress/라인스캔)나 보유 GPU 서버를 재활용할 수 없고 Overview 전용 카메라 하드웨어 구매가 강제됨, ② 초고속 라인스캔·초고해상도 다중 카메라 대량 배치 시 온카메라 Jetson 연산 한계, ③ 영문 중심 생태계와 한국어·일본어·중국어 로컬 지원 부족이 제약 사항입니다.

---

### 2.19 IBM — Maximo Visual Inspection (MVI) & MVI Edge (미국)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` Red Hat OpenShift 기반 **IBM Maximo Application Suite(MAS)** 내 **MVI** 웹 플랫폼에서 데이터셋 생성 → 라벨링 및 자동 라벨링 → 분류·검출·분할·이상 탐지 모델 학습 → **MVI Edge** 노드(공장 내 RHEL 9/Ubuntu Docker 호스트)로 모델 배포 → MQTT/카메라/RTSP 트리거를 통해 로컬 실시간 추론 후 **Maximo Monitor / Manage**와 연동합니다 ([MVI 개요](https://www.ibm.com/docs/en/masv-and-l/cd?topic=a-maximo-visual-inspection), [MVI Edge 문서](https://www.ibm.com/docs/en/masv-and-l/cd?topic=tools-maximo-visual-inspection-edge), [배포 완료 문서](https://www.ibm.com/docs/en/masv-and-l/cd?topic=inspection-completing-deployment), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` 브라우저 기반 박스·폴리곤 라벨링 및 기존 학습 모델을 활용한 자동 라벨링(Auto-label)과 비디오 프레임 추출 라벨링을 지원합니다 ([MVI 개요](https://www.ibm.com/docs/en/masv-and-l/cd?topic=a-maximo-visual-inspection), 열람일: 2026-12-17).
3. **학습 자동화:** `[문서 확인]` 코딩 없이 사전 구성된 딥러닝 백본과 하이퍼파라미터 기본값, 데이터 증강 옵션을 GUI에서 선택해 학습합니다 ([MVI 개요](https://www.ibm.com/docs/en/masv-and-l/cd?topic=a-maximo-visual-inspection), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]` 이상 탐지(Anomaly Optimized) 모델을 지원하나, 전문 외관검사 벤더 수준의 미세 결함 3px 분할이나 논리 이상(Global Context) 특화 기능 상세는 `[미확인]`입니다.
5. **미세·저대비 불량 및 고해상도 처리:** `[문서 확인]` 고해상도 검출/분할 및 CoreML/TensorRT 내보내기를 지원하나, 특수 광학 포토메트릭 스테레오나 라인스캔 전용 파이프라인은 없습니다 ([MVI 개요](https://www.ibm.com/docs/en/masv-and-l/cd?topic=a-maximo-visual-inspection), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` 정확도·정밀도·재현율·IoU 지표 및 혼동 행렬을 제공하나, 통계적 순차 신뢰 상한 기반 자동 합격 게이트는 없습니다 ([MVI 개요](https://www.ibm.com/docs/en/masv-and-l/cd?topic=a-maximo-visual-inspection), 열람일: 2026-12-17).
7. **배포 대상 및 추론 속도:** `[문서 확인]` OpenShift 중앙 서버, **MVI Edge**(RHEL 9.x Podman / Ubuntu LTS Docker + NVIDIA Container Toolkit), iOS `MVI Mobile`(CoreML) 배포를 지원합니다 ([MVI Edge 문서](https://www.ibm.com/docs/en/masv-and-l/maximo-vi/cd?topic=maximo-visual-inspection-edge), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]` MVI Edge 내부/외부 **MQTT 브로커**(Mosquitto 등)를 통해 PLC 트리거 토픽을 구독해 촬영·추론한 뒤 MQTT 경고 페이로드를 회신하는 아키텍처입니다 ([MQTT 설정 문서](https://www.ibm.com/docs/ko/masv-and-l/maximo-vi/cd?topic=edge-mqtt-configuration), [상호작용 문서](https://www.ibm.com/docs/en/masv-and-l/maximo-vi/cd?topic=overview-interaction-maximo-visual-inspection), 열람일: 2026-12-17). **PROFINET/EtherNet-IP Class 1/MELSEC/XGT 네이티브 PLC 드라이버 및 GenTL 카메라 직접 제어는 미내장**이므로 중간 PLC-MQTT 게이트웨이나 RTSP/IP 카메라가 필요합니다.
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]` **Maximo Monitor**와 연동해 에지 검사 경보 및 자산 설비 상태를 통합 모니터링하고 Maximo Manage 작업 지시(Work Order)를 자동 생성합니다 ([Maximo Monitor 연동](https://www.ibm.com/docs/ko/masv-and-l/maximo-vi/cd?topic=edge-integrating-maximo-monitor), 열람일: 2026-12-17).
10. **감사 추적 및 보고서:** `[문서 확인]` 타임스탬프 감사 추적, 전자서명, 자산·정비 로그 연동 추적성을 갖추고 있습니다 ([G2 리뷰/제품](https://www.g2.com/products/ibm-maximo-application-suite/pricing), 열람일: 2026-12-17).
11. **검증 및 규제 산업 지원:** `[문서 확인]` 제약·의료기기·바이오 산업에서 **FDA 21 CFR Part 11** 전자기록·전자서명 및 불변 감사 추적 요구사항 대응 구조를 제공합니다 ([GAMP 5/규제 설명](https://www.envisionscada.com/21-cfr-part-11), [MAS 아키텍처](https://learn.microsoft.com/ko-kr/azure/architecture/example-scenario/apps/deploy-ibm-maximo-application-suite), 열람일: 2026-12-17).
12. **다중 사용자 및 권한:** `[문서 확인]` MAS 레이어에서 **SAML SSO**(Entra ID, Okta 등) 및 세밀한 RBAC과 토큰 만료 시간(`accessTokenTimeout`, `refreshTokenTimeout`) 제어를 지원합니다 ([인증 문서](https://www.ibm.com/docs/ko/masv-and-l/cd?topic=authentication-configuring-user-sessions), 열람일: 2026-12-17).
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` Red Hat OpenShift + 워커 노드 최소 **60~64GB RAM + NVIDIA CUDA GPU**가 필요하며, MVI Edge는 설치 이미지 약 15GB + 모델당 약 1GB + 검사 이미지 대용량 스토리지를 요구합니다 ([요구사항 문서](https://www.ibm.com/docs/en/masv-and-l/cd?topic=requirements-maximo-visual-inspection), [Edge 계획](https://www.ibm.com/docs/en/masv-and-l/maximo-vi/cd?topic=edge-planning), 열람일: 2026-12-17). 라이선스는 **MAS AppPoints 풀 기반(프리미엄 AI 티어 차감)** 엔터프라이즈 계약이며 정확한 견적은 비공개입니다 ([IBM Maximo 가격](https://www.ibm.com/kr-ko/products/maximo/pricing), [AppPoints 설명](https://brockindustries.io/articles/maximo-apppoints-explained.html), 열람일: 2026-12-17). 한국어 포함 다국어 문서·UI 지원.
14. **사용자 불만 사항:** `[실연 확인]`/`[문서 확인]` ① **Red Hat OpenShift 클러스터 구축·운영의 극심한 인프라 복잡성과 비용** 때문에 단독 외관검사만 원하는 중견/중소 제조사에는 과도함, ② AppPoints 프리미엄 티어 소비 구조의 비용 예측 어려움, ③ 산업용 머신비전 카메라(GenICam/CoaXPress) 및 고속 필드버스 PLC 직접 연동이 취약해 별도 OT 미들웨어(MQTT 브릿지)가 필수인 점이 주된 불만입니다 ([가격 분석](https://facilio.com/blog/ibm-maximo-pricing/), [GPU FAQ](https://www.ibm.com/docs/en/masv-and-l/maximo-vi/cd?topic=troubleshooting-frequently-asked-questions-about-graphics-processing-units), 열람일: 2026-12-17).

---

### 2.20 Roboflow — Roboflow Enterprise (Workflows + Self-Hosted Inference) (미국)

1. **데이터 수집부터 라인 투입까지의 정확한 워크플로:** `[문서 확인]` 웹/API로 이미지·비디오 업로드 → SAM2 등 AI 보조 라벨링 및 버전 관리 → 클라우드/자체 학습(YOLO, RF-DETR 등) → **Roboflow Workflows(브라우저 기반 노코드 블록 그래프 에디터)**에서 `검출 → 크롭 → 분류/분할/OCR/CLIP/커스텀 Python → Modbus TCP/OPC UA/MQTT 액션 블록`까지 하나의 버전화된 그래프로 조립 → **Self-Hosted Inference(Docker/NVIDIA Jetson/Kubernetes)**로 공장 에지에 배포합니다 ([Workflows 블로그](https://roboflow.com/blog/workflows), [제조 통합 스택](https://roboflow.com/blog/the-cv-integration-stack), [엔터프라이즈 블록 문서](https://docs.roboflow.com/workflows/blocks/blocks/enterprise), 열람일: 2026-12-17).
2. **라벨링 보조 기능:** `[문서 확인]` **SAM 2** 기반 스마트 폴리곤, 기존 모델 자동 라벨링, 라벨 품질 검사, 데이터셋 버전 스냅샷 및 활발한 능동 학습 샘플링(엣지 신뢰도 미달 이미지 자동 회수)을 제공합니다 ([제조 현장 인텔리전스](https://roboflow.com/blog/site-intelligence-for-manufacturing), [비교 리뷰](https://autolabelling.com/roboflow/), 열람일: 2026-12-17).
3. **학습 자동화:** `[문서 확인]` 원클릭 학습, 자동 증강 파이프라인 및 `RF-DETR`/YOLO 계열 모델 학습을 지원하나, 심층 하이퍼파라미터·손실함수 코드 수준 제어는 추상화되어 있습니다 ([리뷰](https://www.francisokafor.com/tools/roboflow), 열람일: 2026-12-17).
4. **소량 데이터 및 양품 단독 학습:** `[문서 확인]` SAM2·CLIP 등 파운데이션 모델과 파인튜닝 모델을 Workflows에서 결합해 퓨샷/제로샷 분류·검출을 구성할 수 있으나, 산업용 양품 단독 미세 표면 이상 탐지(예: MVTec Global Context 또는 PatchCore 전용 자동 보정) 중심 플랫폼은 아닙니다 ([Workflows 블로그](https://roboflow.com/blog/workflows), 열람일: 2026-12-17).
5. **미세·저대비 불량 및 고해상도 처리:** `[문서 확인]` Workflows 내 동적 크롭(Dynamic Crop)과 타일링 블록 조합으로 고해상도 이미지 내 세부 영역을 확대 검사할 수 있습니다 ([Workflows 블로그](https://roboflow.com/blog/workflows), 열람일: 2026-12-17).
6. **평가 및 판정 설명:** `[문서 확인]` mAP·정밀도·재현율, 혼동 행렬, 클래스별 성능 및 워크플로 시각 디버깅을 지원하나, **제조 특화 ‘놓친 불량=0’ 기반 95% 순차 신뢰 상한 자동 합격 게이트**는 제공하지 않습니다.
7. **배포 대상 및 추론 속도:** `[문서 확인]` 오픈소스 `Inference` Docker 컨테이너를 통해 Linux x86_64 GPU(NVIDIA TensorRT/ONNX), NVIDIA Jetson ARM64, Kubernetes, CPU에 자체 호스팅 배포합니다 ([리뷰](https://www.francisokafor.com/tools/roboflow), [요금 페이지](https://roboflow.com/pricing), 열람일: 2026-12-17).
8. **라인 연동:** `[문서 확인]` Enterprise 등급에서 **Modbus TCP, OPC UA, EtherNet/IP, MQTT** 블록과 PLC 리젝트 트리거·MES 홀드 액션을 Workflows 내 네이티브 블록으로 지원합니다 ([엔터프라이즈 블록 문서](https://docs.roboflow.com/workflows/blocks/blocks/enterprise), [제조 스택](https://roboflow.com/blog/the-cv-integration-stack), 열람일: 2026-12-17).
9. **운영(모니터링·드리프트·재학습·롤백):** `[문서 확인]` 에지 추론 중 저신뢰/이상 이미지를 클라우드 데이터셋으로 회수하는 데이터 플라이휠(Data Flywheel)과 버전별 워크플로 롤백을 지원합니다 ([제조 현장 인텔리전스](https://roboflow.com/blog/site-intelligence-for-manufacturing), 열람일: 2026-12-17).
10. **감사 추적 및 보고서:** `[문서 확인]` Enterprise 등급에서 감사 로그와 현장 이벤트 기록을 제공하나, 제조 QA 서명용 A4 보고서(확인된 미검 대 미확인 자동 합격 분리)는 기본 기능이 아닙니다 ([제조 AI 에이전트](https://roboflow.com/blog/ai-agents-in-manufacturing), 열람일: 2026-12-17).
11. **검증 및 규제 산업 지원:** `[미확인]` 21 CFR Part 11/GAMP 5 완제품 인증 여부는 공개 문서에서 확인되지 않았습니다.
12. **다중 사용자 및 권한:** `[문서 확인]` **Active Directory/SSO(SAML·OIDC)**, **RBAC**, 감사 로그는 Core 플랜이 아닌 **맞춤형 Enterprise 등급**에서만 제공됩니다 ([요금 페이지](https://roboflow.com/pricing), [CTO 클럽 리뷰](https://thectoclub.com/tools/roboflow-review/), 열람일: 2026-12-17).
13. **설치·라이선스·하드웨어·가격:** `[문서 확인]` Core 플랜은 월 $79~$99~ 수준으로 공개되어 있으나, **Enterprise(자체 호스팅 VPC·Modbus/OPC UA·SSO·RBAC·SAM2 자동화)**는 크레딧/사용량 기반 **맞춤 견적**입니다 ([요금 페이지](https://roboflow.com/pricing), [요율표 PDF](https://media.roboflow.com/roboflow-rate-table.pdf), 열람일: 2026-12-17). 영어 중심 UI.
14. **사용자 불만 사항:** `[문서 확인]`/`[실연 확인]` ① **대규모 스트림·고빈도 추론·대용량 저장 시 크레딧/사용량 기반 요금이 급격히 증가**, ② 산업 현장 필수 기능인 **SSO·RBAC·VPC/오프라인 제어·PLC(OPC UA/Modbus) 커넥터가 모두 고가 Enterprise 티어 뒤에 잠겨 있음**, ③ 학습 루프 추상화로 고급 연구자의 세부 커스터마이징 제약, ④ 완전 폐쇄망(에어갭) 한국/일본 제조 공장에 클라우드 종속 없이 영구 단독 설치하기에는 크레딧·라이선스 구조가 무겁다는 점이 지적됩니다 ([CTO 클럽 리뷰](https://thectoclub.com/tools/roboflow-review/), [비교 리뷰](https://autolabelling.com/roboflow/), [요금 페이지](https://roboflow.com/pricing), 열람일: 2026-12-17).
