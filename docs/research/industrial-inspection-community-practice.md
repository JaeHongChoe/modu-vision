# 제조 비전검사 실무와 오픈소스 커뮤니티가 사전학습 모델 위에 더하는 로직

2026-12-06 조사. 이 문서는 제조 비전검사 현장 실무자·장비 포럼·오픈소스 라이브러리(`anomalib`, `PatchCore`, `AnomalyDINO`, `Dinomaly`, `SAHI`, `Geti`, `Ultralytics`) 유지보수자 및 산학 공장 실증 문헌이 범용 사전학습 백본 위에 실제로 어떤 앞·뒤 로직을 더해 고객별 검사 성능을 끌어올리는지 원문 URL·날짜를 직접 열어 대조한 보고서다.

공개 원문에는 같은 백본에서 입력·라벨·판정 방법을 바꾼 사례가 있다. 현장 미검과 양품 경보를 함께 제시한 자료는 일부다. 실무자와 공급사가 범용 가중치 앞뒤에 실제로 추가하는 핵심 로직은 ① 카메라·조명 고정과 해상도 보존 정렬·비대칭 마스킹(전처리), ② 원본 해상도 타일링과 메모리·경계 사각지대 제어(배율), ③ 어려운 양품(Hard OK) 편입·참조 메모리 뱅크 오염 정화·다중 LOT 배분(데이터·학습), ④ 픽셀 점수→사진 판정 분리·아키텍처별 문턱 교정·시간순 드리프트 검증·3분류 라우팅(후처리·판정)의 네 층으로 모인다.

---

## 1. 조사 범위, 열리지 않은 채널, 증거 등급 구분 및 과제별 희소성

### 1.1 직접 열어 대조한 공개 채널 및 언어 범위

| 분야 | 직접 열람·대조한 채널 | 언어·저자 성격 |
|---|---|---|
| 이상탐지 오픈소스 | `open-edge-platform/anomalib`(구 `openvinotoolkit/anomalib`), `dammsi/AnomalyDINO`, `guojiajeremy/Dinomaly`, `amazon-science/patchcore-inspection` | 영어·중국어 이슈/디스커션(원저자·유지보수자 공식 답변 및 현장 사용자 로그) |
| 검출·분할 오픈소스 | `obss/sahi`, `open-edge-platform/geti`(본 제품 검출·분할 계보의 OTX/GetiTune 포함), `ultralytics/ultralytics`, `TheoViel/kaggle_severstal`, `vicoslab/mixed-segdec-net-comind2021`, `TencentYoutuResearch/AnomalyDetection-SoftPatch` | 영어(유지보수자 설명, PR 벤치마크, 경진대회·논문 원저자 코드) |
| 장비·머신비전 포럼 및 공식 워크플로 | NVIDIA Developer Forums(TAO/Visual ChangeNet/DeepStream), NVIDIA TAO 공식 문서, NI Community(Machine Vision), OpenCV Forum | 영어(장비·통합 실무자 질문과 모더레이터·베테랑 엔지니어 답변) |
| 다국어 실무 블로그·공장/팹 실증 | 일본어 Qiita·Zenn, 한국어 공급사/연구소 블로그(`saige.ai`, `lgresearch.ai`), 독일 Siemens AG SMT 양산 실증, 미국 IBM Albany 300mm 웨이퍼 팹 실증, 유럽 반도체 와이어본딩 AOI 실증, 슬로베니아 ViCoS Lab, 강판 DINOv2 메모리 뱅크 정화 실증 | 한국어·일본어·영어·독일/유럽·미국·중국/대만 실무자 및 산업 연구자 |

### 1.2 열리지 않은 채널 및 우회 없이 중단한 항목

접근 차단·인증벽·WAF 챌린지가 발생한 채널에는 우회나 재시도를 하지 않았으며, 검색 색인 스니펫만으로 원문을 추론해 근거표에 넣지 않았다.

- **`www.reddit.com` (`r/computervision`, `r/PLC` 개별 스레드)**: Gemini의 직접 요청은 HTTP 403이었다. 종합 검토에서는 2021년 5월 13일 [r/PLC 실무자 대화](https://www.reddit.com/r/PLC/comments/nbi81u/defect_passed_the_inspection_from_machine_vision/)를 별도로 열었다. 한 작성자는 새 창을 통해 들어온 아침 햇빛으로 검사기가 15분간 모든 부품을 거부했다고 보고했다. 다른 작성자는 타임스탬프가 있는 원래 판정 사진을 저장해 재현한다고 설명했다. 개선율과 원시 건수는 공개되지 않았다.
- **`www.plctalk.net`, `control.com/forums/`**: 직접 요청 시 `HTTP 403` 차단(제외).
- **`x.com` (예: `x.com/fcakyon`) 및 `www.linkedin.com` (`posts/`, `pulse/`)**: 직접 요청 시 각각 `HTTP 502`·`HTTP 404`/인증 게이트로 원문 대조 불가(제외).
- **`support.cognex.com` (`deep-learning_410` 세부 문서)**: `HTTP 429` 차단(기존 문서 [industrial-vendors.md](industrial-vendors.md)와 동일 상태 확인).
- **`dacon.io` 코드 공유 상세 및 `www.mdpi.com` (2026 SMT 재판정 논문)**: 각각 `HTTP 202` 빈 본문(JS WAF)·`HTTP 403` 차단, `pubmed.ncbi.nlm.nih.gov` 일부 페이지는 쿠키 필수(`HTTP 203`)로 본문 확인 불가(제외).
- **`tomomi-research.com/download` 34쪽 백서 PDF**: 다운로드 자체가 이메일 등록 폼 뒤에 있어 직접 열람하지 않았다. 웹 카탈로그 페이지(HTTP 200)에서 문서 존재만 확인하고, 본문의 `n=128` 실측 수치는 해당 백서를 직접 분석해 출처·한계를 명시한 Zenn 글에서 2차 분석임을 구분 표기했다.

### 1.3 단순 홍보 · 2차 인용 · 이해관계 게시와 독립 증거의 구분

- **독립 1차 증거로 채택한 것**: ① 원저자·유지보수자의 설계 의도·실패 모드 직접 답변(`dammsi`, `guojiajeremy`, `fcakyon`, `samet-akcay`, `djdameln`, `blaz-r`, `alexriedel1`, `kprokofi`, `Morganh`), ② 실무자의 실제 오류·수치 보고(`shashb27`, `nischal100github`, `eugene123tw`, `Dragonvalley14`, `JustinCase24`), ③ 데이터 분할·시드·백본·예산을 공개 통제한 실험(`arXiv:2506.14521v1`, `arXiv:2608.22082v2`, `arXiv:2605.12430v1`, `arXiv:2403.14233v1`, `arXiv:2104.06064v3`, `arXiv:2506.03345`).
- **단순 홍보·목표치·이해관계 게시·2차 분석으로 분리한 것**:
  - [세이지 블로그(AOI 과검률 15~30%를 3%로)](https://saige.ai/blog/aoi-overkill-reduction/) (`2026-08-20` 게시 / `2026-10-26` 갱신): 룰 기반 AOI 뒤에 딥러닝 재판정기를 붙이는 2단계 구조 설명은 현장 관행과 일치하나, `과검률 15~30% → 3%`, `자동 필터율 80%`, `미검 0.2%`는 본문이 스스로 **"세이지 PoC 목표 기준"**이라 명시하고 타사 웹 글(iFactory·Jidoka·YourPCB·Overview.ai)을 재인용한 값이므로 실측 증거가 아닌 **벤더 목표치**로 분리했다.
  - [anomalib Discussion #3711](https://github.com/open-edge-platform/anomalib/discussions/3711) (`2026-11-17` 답변): `humzagk`가 제시한 섬유 결함 타일링·직물별 분리 학습 조언은 실무와 부합하나, 댓글 하단에 본인 합성 결함 서비스(Visynex) 홍보 링크를 달고 이해관계를 직접 고지하므로 이해관계 게시로 표기했다.
  - [Zenn `jodycraft` 글](https://zenn.dev/jodycraft/articles/inspection-ai-input-false-alarm-tradeoff) (`2026-11-13`): 저자가 서두에 밝히듯 TOMOMI RESEARCH의 단일 부품(`n=128`) 리포트를 자기 재현 실험 없이 해석하고 불량률 `1%` 인력 공수를 수식으로 시산한 **2차 운영 분석**이다.
  - 국내외 단순 논문 리뷰·요약 글([LG AI Research PatchCore/ReConPatch 블로그](https://www.lgresearch.ai/blog/view?seq=401) 등)은 원 논문·코드 외 추가 현장 수치가 없어 개념 맥락으로만 참고하고 핵심 근거표의 독립 실험과 섞지 않았다.

### 1.4 과제별 공개 근거의 밀도와 희소성

| 과제 | 공개 근거의 밀도 | 실제로 비어 있거나 희소한 영역 |
|---|---|---|
| **이상탐지** | **높음** (오픈소스 이슈, 오염 정화, 문턱 실패 수치 풍부) | 다만 공개 수치 상당수가 이미지 `AUROC`에 머물고, 운영 문턱에서의 **양품 재검률·미검률·시간순 LOT 드리프트** 원시 건수를 함께 공개한 현장 사례는 드물다. |
| **객체 검출** | **중간~높음** (타일 병합, 아키텍처별 신뢰도 스케일, 배경 이미지 규칙 구체적) | `YOLOX`와 `RF-DETR` 등을 **동일 제조 소량(50~100장) 결함 사진 + 동일 보정 양품 경보율**에서 직접 대조한 공개 현장 실증은 여전히 희소하다. |
| **분할** | **중간** (Severstal 경진대회, 2단계 게이트, 혼합 지도, 20MP 타일 프로파일링 풍부) | 실제 공장 인라인 배포 후 **수개월간 LOT 변동에 따른 픽셀 미검·양품 재검 추이**를 공개한 1차 실무 보고는 거의 없고, 대부분 빈 마스크·OOM·경계 패딩 디버깅에 머문다. |
| **분류** | **가장 희소(현장 이미지 백본 기준)** | 현장에서는 AOI 1차 알람 뒤 가성불량 필터(AI 재판정기)로 가장 널리 쓰이지만, 불량 정의와 수율이 고객 영업비밀이라 **동일 이미지 백본에 특정 로직을 얹기 전후의 현장 미검·양품 경보 원시 건수를 공개한 1차 엔지니어 글이 가장 드물다**. `IBM Albany SEM`은 11종 결함 간 분류 정확도만 공개해 정상 대비 과검·미검이 빠졌고, `Siemens SMT`는 원시 이미지 CNN이 아니라 **AOI 장비가 추출한 77개 납땜 치수 피처(표 형식)** 위에서 실험해 이미지 백본과 직접 동일시할 수 없다. |

---

## 2. 실무자와 커뮤니티가 사전학습 모델 위에 더하는 4대 로직

### 2.1 조명 · 정렬 · 기준 이미지

#### (1) 카메라 노출·플리커 잠금과 인접 기준 패치 비교 (검출·분할 전단)
- **출처**: [ultralytics Discussion #27149](https://github.com/orgs/ultralytics/discussions/27149) (`2026-11-11`~`2026-12-01`, 질문자 `Dragonvalley14`, 답변자 `Ahsan221B`·`vachan18`·`nihatgaribli`).
- **증상**: 선박 기관실 오일 누유 감시(`15~25 FPS` RTSP 스트림, 벌크헤드 고정 카메라)에서 기관 진동, 작업자 통행 시 카메라 자동노출(AE) 변동, LED 플리커, 어두운 그림자와 낡은 기름때가 신규 누유와 유사한 색상·질감으로 나타나 고정 ROI 분할·배경차분 파이프라인이 다수 오경보를 일으켰다.
- **비교·변경 로직**:
  1. 사람 검출 + `ByteTrack` 추적으로 작업자가 ROI와 겹치는 동안 누유 판정을 일시 정지하는 상태 게이트 추가.
  2. 카메라 **자동노출(AE)·자동게인(AGC)·AWB를 끄고 전원 주파수의 정수배로 셔터 고정**(`50Hz` 지역 `10ms`, `60Hz` 지역 `8.3ms` — LED 플리커 제거).
  3. 진동 보정을 위해 ROI 단위로 느리게 갱신되는 기준 프레임에 **ECC 또는 위상 상관 정합**을 선행한 뒤, 밝기 차가 아닌 **색도(정규화 RGB/Hue-Saturation)**와 **경사 크기 NCC·LBP 질감 상관**을 비교하고, 동일 표면의 인접 참조 패치 대비 상대 변화량을 계산한다.
- **한계**: 실제 선박/엔진룸 환경의 구현·트러블슈팅 조언이며, 변경 전후 오검률 정량 수치는 공개되지 않았다.

#### (2) 촬영 해상도 축소 금지·기준 업샘플 정합 및 정반사 광학 설계 (전처리·정렬)
- **출처**: [NI Machine Vision Forum #3185942](https://forums.ni.com/t5/Machine-Vision/Checker-Board-Pixel-Check/td-p/3185942) (`2015-09-01` 게시·`2024-12-02` 갱신, `JustinCase24`), [OpenCV Forum #3314](https://forum.opencv.org/t/how-do-i-inspect-the-pin-bend-of-a-connector/3314) (`2021-05-12`~`05-13`, `philip`·`crackwitz`), [OpenCV Forum #13759](https://forum.opencv.org/t/using-opencv-to-detect-unpolished-area-of-metalic-element/13759) (`2023-07-04`, `Dewo21`·`crackwitz`).
- **증상**: 소형 디스플레이(`160×102` 격자)를 `928×595`로 촬영한 뒤 격자 크기로 다운샘플링해 역체커보드 기준과 차분하자, 보간 방식이나 이진화 문턱을 어떻게 바꿔도 리샘플링 위상 불일치로 화면 전체에 위양성(FP)이 쏟아졌다. 커넥터 핀 휨과 곡면 금속 미연마 검사에서도 일반 확산 조명 1장 차영상은 반사 변동으로 실패했다.
- **개선·실패 조건**: 원본 촬영 영상을 기준 해상도로 줄이지 않고 **기준 템플릿을 촬영 해상도로 업샘플해 골든 템플릿 매칭**을 수행하자 인위 결함 4개가 즉시 분리되었다(`#3185942`). 커넥터 핀은 평평한 핀 끝단 정반사가 카메라로 들어가도록 조명을 배치한 뒤 예상 ROI 내부 밝은 점의 좌표 편차를 쟀고(`#3314`), 곡면 금속은 다각도 조명/카메라 다중 촬영 없이 단일 영상 후처리만으로는 대비를 복구할 수 없다고 지적됐다(`#13759`).

#### (3) 동일 AI 엔진에서 입력 표현 교체(2D 반사광 vs 다방향 3D 법선)와 불량률 역전 (이상탐지)
- **출처**: [Zenn `jodycraft`](https://zenn.dev/jodycraft/articles/inspection-ai-input-false-alarm-tradeoff) (`2026-11-13`, [TOMOMI RESEARCH 카탈로그/백서 안내](https://www.tomomi-research.com/download) `n=128` 원 수치 기반 2차 운영 분석).
- **비교 조건 및 인과 통제 범위**: 동일 부품 128개(양품 35개, 불량 93개: `BU_30` 30, `DE_15` 15, `RO_33` 33, `SC_15` 15)에서 이상탐지 모델(`E3 ENGINE`)과 하이퍼파라미터를 완전 고정하고 **입력만 2D 카메라(`LIVE`)에서 다방향 조명 법선 복원(`3D Surface`)으로 바꿨다**. 단, 각 조건의 판정 문턱은 F1 최대화로 따로 잡았으므로(`LIVE 0.336`, `3D 0.227`) 동일 문턱 비교는 아니다.
- **공개 수치 및 실패 조건**:
  - **개선**: ROC-AUC `0.935 → 0.970`, 양품·불량 점수 중첩 폭 `0.37 → 0.06`(-84%), F1-max 오경보율 **`34.3%(12/35) → 17.1%(6/35)`** 반감. LIVE에서 내주 가장자리 반사 때문에 `0.71`까지 튀던 양품이 3D에서는 `0.26`으로 내려왔고, 양품 점수 표준편차가 `0.075 → 0.035`로 절반 이하가 되었다.
  - **실패 조건 ① (형상 변화 없는 결함 미검)**: 요철이 거의 없는 변색·초미세 스크래치 4건이 3D에서 탈락해 **미검이 `0/93(0%) → 4/93(4.3%)`로 증가**했다(4건 중 3건은 문턱 대비 `0.007` 차이로 탈락했고, LIVE에서는 4건 모두 `0.36~0.42`로 검출).
  - **실패 조건 ② (현장 불량률 1%에서의 3분류 인력 역전)**: 자동 판정 오판정 0건을 강제하는 3분류(`OK / Human_Check / NG`, `t_lo ≤ min(NG)`, `t_hi ≥ max(OK)`) 기준 재검 비율은 테스트셋(불량률 73%)에서 `LIVE 82.0% → 3D 32.8%`로 줄어 보였으나, `3D`의 양품 재검 진입률(`h_OK=68.6%`, `LIVE=34.3%`)이 높아 **현장 불량률 1%에 대입하면 사람이 확인할 물량이 `34.9% → 68.1%`(1일 1,000개 기준 349개 → 681개)로 약 2배 증가**한다. 원 보고서와 2차 분석 모두 `2D+3D` 채널 병용을 결론으로 제시한다.

#### (4) 골든 기준 쌍 비교(`Visual ChangeNet`)와 현장 배포·데이터 한계 (분류·분할)
- **출처**: [NVIDIA TAO `DEFT for AOI`](https://docs.nvidia.com/tao/tao-toolkit/latest/text/reference_workflows/deft/aoi.html), [Visual ChangeNet-Classify 문서](https://docs.nvidia.com/tao/tao-toolkit/latest/text/cv_finetuning/pytorch/visual_changenet/visual_changenet_classify.html), [NVIDIA Forum #339231](https://forums.developer.nvidia.com/t/nvidia-tao-pcb-dataset-for-running-optical-inspection-model/339231) (`2025-07-16`~`08-12`), [#307145](https://forums.developer.nvidia.com/t/help-required-for-visual-changenet-segmentation-model/307145) (`2024-09-18`), [#291631](https://forums.developer.nvidia.com/t/how-to-run-tao-visual-changenet-segmentation-mvtec-model-on-deepstream/291631) (`2024-05-02`).
- **메커니즘과 현장 한계**: 정렬된 골든 양품과 검사 이미지를 쌍(multiple reference images 포함)으로 입력하고, 검증 지표로 단순 정확도 대신 **`val_far`(불량 재현율 100%를 만족하는 첫 문턱에서의 양품 오경보율 %)**을 로깅한다. 폐쇄 루프(`DEFT`)는 오분류 근본원인 분석(RCA) → 합성 결함 생성 → 생산 풀에서 유사 실사진 마이닝 순으로 반복하며, 백본은 `C-RADIOv2-B`(미세조정) 또는 `DINOv3`(동결)를 사용한다. 그러나 **실제 장벽**도 구체적으로 확인된다:
  - `#339231`에서 NVIDIA 모더레이터(`Morganh`)가 튜토리얼 `OpticalInspection.ipynb`의 PCB 데이터셋이 사내 비공개임을 확인해, 공급사 블로그 수치의 외부 재현이 불가능하다.
  - `DEFT` 문서 자체도 `C-RADIOv2-B` 기본 설정이 48GB GPU에서 OOM을 일으켜 `batch_size ≤ 16`(24GB `≤ 8`)을 강제하고, `pretrained_backbone_path`가 비거나 잘못되면 조용히 성능이 무너진다고 경고한다.
  - `#307145`·`#291631`에서는 Triton/DeepStream 배포 시 골든-검사 쌍을 `nvdspreprocess`로 패킹하는 과정과 다중 출력 텐서(`[2,256,256]`, `[2,16,16]`)에서 점수·마스크를 복원하는 후처리 코드 부재가 반복 보고됐다.

#### (5) 참조 이미지 비마스킹 + 검사 이미지 단독 마스킹의 비대칭 설계 (이상탐지 — 동일 DINOv2 백본)
- **출처**: [dammsi/AnomalyDINO Issue #7](https://github.com/dammsi/AnomalyDINO/issues/7) (`2025-11-28`~`12-17`) 및 [Issue #10](https://github.com/dammsi/AnomalyDINO/issues/10) (`2026-04-29`~`05-07`).
- **증상과 변경 근거**: 코드 리뷰어가 참조 이미지는 `mask_ref_images and masking`일 때만 마스킹하고 테스트 이미지는 `masking`만 켜져도 마스킹하는 불일치를 지적하자, 원저자 `dammsi`는 **의도된 비대칭 설계**라고 답했다. 참조 이미지까지 마스킹할 때 마스크가 조금만 침식(erode)되어도 부품 경계 패치가 메모리 뱅크 $M$에서 빠져, 검사 이미지의 정상 외곽 패치가 최근접 이웃을 찾지 못하고 고리 모양 위양성(FP)을 낸다. 반대로 **참조 뱅크에는 전체 패치를 모두 넣고 검사 이미지에만 전경 마스크를 씌우면 배경 오검은 막으면서 경계 과검을 피할 수 있다**.
- `#10`에서는 VisA 재현 시 `preprocess=agnostic`(마스킹+회전 활성) 등 전처리 정합이 어긋나면 이미지 `AUROC`는 논문과 비슷해 보여도 **실운용 지표인 `F1-max`와 `AP`가 먼저 크게 떨어짐**을 확인했다.

#### (6) 장비 오버레이 크롭 제거 + 웨이퍼 분리 + DINOv2 미세조정/의사라벨 (분류 — 동일 DINOv2 백본)
- **출처**: [Huang et al., IBM Research Albany, `arXiv:2506.03345`](https://arxiv.org/abs/2506.03345) (`2025-06-03`, SEMI ASMC 2025).
- **증상과 전처리·적응 비교**: 300mm 웨이퍼 SEM 결함(2개 공정 레이어, 11개 결함 유형, `>7,400`장)에서 원본(`680×680`, `480×480`)에 포함된 장비 주석·오버레이가 지름길 학습을 유발해 **`340×340` 중심 크롭으로 주석을 제거**한 뒤 `224×224`로 입력하고, 동일 웨이퍼 이미지가 학습·시험에 함께 들어가지 않도록 **웨이퍼 단위 분리**를 적용했다.
- **동일 DINOv2 백본 내 수치**: `CLS + 평탄화 패치 토큰` 가우시안 가중 k-NN(무학습)으로 분류 정확도 90% 이상을 넘기려면 클래스당 **50장(Layer 1)·100장(Layer 2)**이 필요했으나, AdamW + 코사인 웜업 미세조정 시 **5장(Layer 1)·15장(Layer 2)**으로 90%를 넘었고, 클래스당 15장 기준 미라벨 SEM 데이터 의사라벨(pseudo-labeling) 추가 시 **`+2~6%p`** 향상되었다.
- **한계**: 11개 결함 종간 분류 정확도만 보고되었고, 정상 웨이퍼 대비 미검률·양품 경보율 표는 PDF 본문에 포함되지 않았다.

---

### 2.2 작은 결함과 배율

#### (1) 20MP 타일 학습의 디코딩·RLE 메모리 병목 해소와 앞단 타일 분류기 (검출·인스턴스 분할)
- **출처**: [open-edge-platform/geti PR #7994](https://github.com/open-edge-platform/geti/pull/7994) (`2026-11-26`~`11-27`, `kprokofi`) 및 [PR #1891](https://github.com/open-edge-platform/geti/pull/1891) (`2023-03-15`~`04-13`, `eugene123tw`).
- **증상**: `5000×4000`(20MP) 고해상도 이미지에 타일링을 켜면 객체 검출은 `~2 tiles/s`(에포크당 `~4.7시간`)로 멈춘 것처럼 느려졌고, 인스턴스 분할은 전체 해상도 밀집 마스크 병합 과정에서 RAM 고갈(OOM)로 중단됐다. 원인은 매 타일마다 PNG 전체를 재디코딩하고 `PIL.Image.getexif()`까지 PNG 전체 디코딩(`~0.4s/장` 추가)을 유발했기 때문이다.
- **비교·변경 및 수치**:
  - PNG 청크 헤더 워킹 + 이미지별 디코딩 캐시(`ImageGroupedSampler`) + `numpy`/Arrow 기반 폴리곤 클리핑 + **타일별 COCO RLE 점진 병합**으로 개선한 결과(RTX 3090·36 CPU 코어): 객체 검출 타일 fetch `920ms → 27ms/tile`, 색인 생성 `96~158s → 7s`, 인스턴스 분할 병합 추가 메모리 `+2.9GB → +64~294MB`.
  - 동일 모델 30에포크에서 **타일(`768px`, overlap `0.25`) vs 비타일**을 직접 비교한 `blue_berry` 데이터셋 mAP는 **`0.708 vs 0.563`**(피크 RAM `8.3GB vs 23.3GB`)으로 소형 객체 검출 성능과 메모리 효율이 동시에 개선되었다.
  - 앞단 **Tile Classifier(`#1891`)**: 빈 타일이 압도적인 미세 결함 검사에서 경량 타일 분류기로 결함이 있을 법한 타일만 검출기로 넘겨 추론 부하를 줄였다. 이때 EfficientNet 기반 분류기는 낮은 학습률에서 조기 종료되는 문제가 있어 **LR 패칭 유지가 `5%` 정확도 격차**를 냈다고 작성자가 실험 결과를 보고했다.

#### (2) 통합 타일 단일 모델 vs 위치별 개별 모델 앙상블(`TiledEnsemble`)과 설정·해상도 함정 (이상탐지)
- **출처**: [anomalib Discussion #1131](https://github.com/open-edge-platform/anomalib/discussions/1131) (`2023-06-15`~`08-23`), [PR #1226](https://github.com/open-edge-platform/anomalib/pull/1226), [Issue #1401](https://github.com/open-edge-platform/anomalib/issues/1401) (`2023-10-11`), [patchcore-inspection Issue #76](https://github.com/amazon-science/patchcore-inspection/issues/76) (`2023-06-06`~`2024-06-17`).
- **증상 및 실패 조건**:
  - `8000×2000` 같은 장폭 공정 영상에서 모든 타일을 하나의 모델로 몰아 학습하면, PaDiM·PatchCore의 위치 고정(locally-aware) 이점이 약화되고(`#1131`) 심지어 YAML에서 `tiling.apply: true`만 켜고 `TilerConfigurationCallback`을 등록하지 않아 타일링 자체가 미적용된 채 성능이 안 나오는 사례가 발생한다(`#1401`).
  - 반대로 타일 위치마다 별도 모델을 학습하는 `TiledEnsemble`은 VisA `pcb1`(`1024×1024`, 16개 `256×256` 타일)에서 인메모리 저장(`MemoryEnsemblePredictions`)과 축소 저장(`DownscaledEnsemblePredictions`) 모두 **RAM·가상메모리를 고갈시켜 실패**했고, 타일 예측을 디스크에 저장하는 `FileSystemEnsemblePredictions`만 완주했다. 타일 경계 불연속은 겹침 영역에 가우시안 스무딩(`SmoothJoins`)을 걸어 완화한다(`#1131`).
  - 학습 시 패치 해상도와 다른 입력 크기로 추론하면 코드 오류 없이 조용히 이상탐지 성능이 무너진다(`patchcore-inspection#76`).

#### (3) 특징 맵 패딩(`pad_maps`)으로 인한 이미지 외곽 결함 미검 사각지대 (이상탐지)
- **출처**: [anomalib Issue #2009](https://github.com/open-edge-platform/anomalib/issues/2009) (`2024-04-18`~`04-26`, `jiamfeng`, 메인테이너 `alexriedel1`).
- **증상과 트레이드오프**: EfficientAD 기본 설정 `(padding=False, pad_maps=True)`는 `56×56` 출력 특징 맵 테두리에 4픽셀 패딩을 덧대는데, `alexriedel1`이 스크린샷으로 지적했듯 **이미지 상단·우측 모서리 경계에 있는 실제 결함을 모델이 통째로 놓친다(미검)**. 반대로 `(padding=True, pad_maps=False)`로 바꾸면 합성곱 레이어 패딩으로 유효 크기가 `256→259`로 변하며 이상 점수가 넓게 번져 과검·불일치가 악화된다. 실무에서는 관심 부품 바깥에 최소한의 여백(margin)을 확보해 크롭하는 것이 안전하다.

#### (4) 미세 구조에서의 CNN 디코더 과평활화 vs 동결 DINOv2 패치 검색 (분할 — 동일 8시간 예산 비교)
- **출처**: [Figueira et al., `AOI-SSL`, `arXiv:2605.12430v1`](https://arxiv.org/html/2605.12430v1) (`2026-05-12`, CVPR 2026 AI4RWC).
- **비교 조건**: 와이어본딩 반도체 AOI 4개 클래스(`Epoxy`, `Wire`, `Wedge`, `Ball`), RTX 2080 8시간 고정 학습 예산.
- **개선 수치 및 실패 조건**:
  - 미세 본딩점인 `Wedge` 클래스에서 지도학습 `ResNet18+U-Net++`는 **과평활화(over-smoothing)**로 `IoU 9.2%`(`mIoU 52.4%`, `86.9 crops/s`)에 머물렀으나, 학습 없는 **동결 DINOv2 ViT-S 패치 검색은 `Wedge IoU 45.8%`(`mIoU 47.8%`, `90.9 crops/s`)**를 기록했다.
  - 동일 디바이스 레이아웃(참조 42장, 평가 24장)에서는 MAE 사전학습 패치 검색이 **`mIoU 71.5%`(`Wedge 78.7%`) vs 미세조정 `ResNet18+U-Net++` `47.5%`(`Wedge 3.4%`)**로 앞섰다.
  - **실패 조건**: 면적이 크고 외곽 형상 변동이 큰 `Epoxy` 클래스는 소규모 패치 뱅크가 경계 변동을 덮지 못해 패치 검색(`38.4~43.4%`)이 미세조정 모델(`FasterViT-0+UPerNet` `79.3%`)에 크게 뒤졌다. 또한 ViT 미세조정 시 **Cosine Annealing + Layer-wise LR Decay(LLRD)**를 둘 다 켜야 `53.7% mIoU`를 얻으며 하나라도 빠지면 `19.6~33.7%`로 붕괴했다(`Table 1`).

---

### 2.3 어려운 양품 · 미검 라벨

#### (1) 정상 메모리 뱅크 소량 오염에 의한 탐욕적 코어셋 붕괴와 `DT20`·`LOF` 정화 (이상탐지 — 동일 백본 통제)
- **출처 1**: [Kalantary & Khoramdel, `arXiv:2608.22082v2`](https://arxiv.org/html/2608.22082v2) (`2026-08-25`, CC BY 4.0) — **동일 DINOv2 백본(`AnomalyDINO` 패치 메모리 구조) + 동일 51,200패치 최종 예산** 통제 실험.
  - **증상**: 현장 미검증 양품 8장을 추가(실제 결함 패치 `9.46%` 혼입)하면 Severstal AUPRC가 깨끗한 8장(`0.1030`)보다 낮은 `0.0950`으로 떨어진다. 통제 오염 실험에서는 깨끗한 뱅크에 **단 `0.5%`의 이상 패치만 섞어도 AUPRC가 `0.1030 → 0.0759`로 급락**했다.
  - **비교·변경(`DT20`)**: 확인된 깨끗한 소량 시드(2장 또는 4장)를 기준으로, 추가 미검증 사진 패치 중 **시드와의 최근접 거리가 가장 먼 상위 20%를 제거**한 뒤 남은 패치와 시드를 합쳐 코어셋을 추출한다.
  - **수치 및 실패 조건**: `DT20`은 이상 패치의 `78.1%`를 걸러 잔류 오염을 `2.59%`로 낮췄고, 동일 51,200패치 예산에서 `0.1084`(2+8), `0.1140`(4+8)으로 무작위 20% 제거(`0.0952`)와 무정화 확장(`0.0950`)을 모두 이겼다(보류 5개 폴드 쌍 전부 우위, 평균 `+0.0142` AUPRC). **한계**: 절삭 정밀도가 `0.369`라 정상 중 드문 질감 패치도 함께 버려지며, 검증된 깨끗한 8장(`Clean-8`)을 확보할 수 있으면 보류 폴드에서는 `DT20(2+8)`보다 여전히 높다.
- **출처 2**: [Jiang et al., `SoftPatch`, `arXiv:2403.14233v1`](https://arxiv.org/html/2403.14233v1) (`2024-03-21`, NeurIPS 2022, 동일 `WideResNet50` 백본) 및 [dammsi/AnomalyDINO Issue #3](https://github.com/dammsi/AnomalyDINO/issues/3) (`2025-12-17`).
  - **메커니즘·수치**: 정상 학습셋에 10% 불량(테스트 미중복 overlap)이 섞이면 PatchCore의 **탐욕적 코어셋이 거리 최댓값(이상 패치)을 우선 선택**하므로 MVTec 평균 이미지 AUROC가 **`0.683`**(픽셀 `0.654`)으로 붕괴한다. 코어셋만 무작위 1%(`PatchCore-random`)로 바꿔도 `0.896`으로 방어되며, 패치별 LOF 이상치 점수(`K=6, τ=0.15`)로 노이즈 패치를 제거·가중하는 `SoftPatch-LOF`는 **`0.982`**(픽셀 `0.969`, 추론 시간 `15.61s vs 15.88s`)를 회복했다. 특히 공개 데이터셋 **BTAD-02의 공식 정상 학습 폴더 안에 실제 미세 스크래치가 섞여 있음을 실물 확인**해, 추가 오염을 넣지 않은 원본 BTAD-02에서도 PatchCore `0.871 → 0.934`로 상승했다. `AnomalyDINO#3`에서도 `dammsi`는 미검이 나올 때 놓친 불량 패치와 가장 가까운 $M$ 안의 정상 라벨 패치를 역추적해 제거하라고 권고했다.

#### (2) "1 LOT 100장보다 10 LOT × 10장"과 과잉 정상 학습의 미검 역설 (이상탐지)
- **출처**: [Qiita `kotai2003`](https://qiita.com/kotai2003/items/e20feb828ef2eaeecc88) (`2026-07-31`) 및 [anomalib Discussion #1462](https://github.com/open-edge-platform/anomalib/discussions/1462) (`2023-11-06`~`11-08`).
- **요지**: 단일 로트·단일 시간대 양품 100장은 로트 편차·조명 열화·공구 마모를 포함하지 못해 양산 투입 즉시 과검 폭풍을 낳고, 반대로 Student-Teacher 계열(EfficientAD 등)은 정상 사진만 무작정 늘리면 학생 모델이 이상 영역까지 과도하게 모방해 미검이 늘어날 수 있다. 또한 `anomalib` 사용자가 현장 미검(작은 스크래치)을 `bad` 폴더에 넣으면 모델이 배워줄 것이라 오해하지만, 비지도 모델에서 `bad` 폴더는 오직 평가·문턱용으로만 쓰인다는 점이 `#1462`에서 확인된다.

#### (3) 빈 라벨(`.txt`) 어려운 양품 배경 투입 (검출)
- **출처**: [ultralytics Discussion #27149](https://github.com/orgs/ultralytics/discussions/27149) (`2026-11-15`, `vachan18`) 및 [industrial-base-model-transfer.md](industrial-base-model-transfer.md)(LandingLens 오류 버킷 가이드).
- **내용**: 금속 정반사·그림자·기름 자국 등 실제 현장에서 반복적으로 오검을 유발하는 정상 장면을 **박스 0개(빈 라벨 파일) 배경 이미지로 전체 학습의 1~10% 명시 편입**해 배경 손실 페널티를 학습시키는 것이 문턱만 높이는 것보다 미검 손실을 줄이는 데 직접적이다.

#### (4) 대량 이미지 약지도 + 극소량 정밀 마스크 혼합 지도와 거리변환 경계 가중 (분할 — 동일 구조 절제)
- **출처**: [Božič, Tabernik, Skočaj, `Mixed-SegDecNet`, `arXiv:2104.06064v3`](https://arxiv.org/html/2104.06064v3) (`2021-04-20`, *Computers in Industry* 2021; 코드 라이선스 `CC BY-NC-SA 4.0`).
- **핵심 로직 및 수치**: 픽셀 분할 헤드 뒤에 사진 판정(decision) 헤드를 결합하고, 세 가지 안정화 로직 — ① 동적 손실 균형, ② 초기 분할 특징 흔들림이 판정 헤드를 망가뜨리지 않도록 하는 그래디언트 흐름 조정, ③ 픽셀 마스크 경계의 주석 불확실성을 줄이는 **거리변환(distance transform) 가중치**(미세 결함은 `7×7` 또는 `15×15` 팽창 병행) — 를 적용했다.
  - **소량 픽셀 마스크 효과**: KolektorSDD(불량 33장)에서 픽셀 마스크 `0장`(이미지 양불만) `AP 93.4%(FP 4, FN 5)` → **픽셀 마스크 단 5장 추가 시 `99.1%`** → 33장 `100%(0+0)`. KolektorSDD2(3,000+장)는 `0장` `73.3%` → **16장 `83.2%`** → 전체 `95.4%`. Severstal에서는 **정밀 마스크 50장 + 이미지 라벨 250장(`AP 94.2%`)**이 이미지 라벨만 10배 모은 `3,000장`(`94.1%`)을 앞섰다.
  - **절제 및 실패 조건(`Table 4`)**: 완전지도(DAGM / KolektorSDD / Severstal `1,000+1,000` 부분집합)에서 3개 로직 모두 비활성 시 `FP+FN`이 각각 `1010+45`, `0+1`, `108+121`이던 것이 모두 활성 시 `0+0(AP 100%)`, `0+0(AP 100%)`, `59+40(AP 98.74%)`로 개선됐다. 단, 픽셀 마스크가 0장인 순수 약지도에서는 동적 손실 균형을 켜면 DAGM AP가 `74.05% → 61.49%`(`FP+FN 438+248 → 1947+127`)로 악화되므로 **반드시 꺼야 한다**.

---

### 2.4 추론 후 판정

#### (1) 타일 병합에서 `IoU-NMS` 대신 `IOS-GreedyNMM`과 중첩 결함 실패 조건 (검출)
- **출처**: [obss/sahi Discussion #625](https://github.com/obss/sahi/discussions/625) (`2022-04-05`~`2025-02-15`), [#1086](https://github.com/obss/sahi/discussions/1086) (`2024-10-18`), [#1148](https://github.com/obss/sahi/discussions/1148) (`2025-05-05`), [#613](https://github.com/obss/sahi/discussions/613) (`2022-08-16`~`2024-01-31`).
- **핵심 대조**: SAHI 원저자 `fcakyon`은 학술 `mAP@50` 평가에서는 거짓 양성 박스가 많아도 점수가 오르므로 `conf=0.01 + IoU + NMS`를 쓰지만, **실무에서는 `NMS`가 타일 경계 분할 박스를 중복·오검으로 남기기 때문에 `높은 신뢰도(0.3~0.5) + IOS(Intersection over Smaller) + GreedyNMM`(합집합 병합)을 기본으로 사용한다**고 밝혔다(`#1086`, `#1148`).
- **실패 조건**: `NMM`과 `IOS`는 마스크가 아닌 **바운딩 박스 좌표 기준**으로 계산되므로(`#625`), 동일 클래스의 작은 결함이 큰 결함 박스 안에 겹치면 `NMM`이 두 결함을 하나로 합쳐 개수·위치를 망가뜨린다(`#613`). 이를 피하려고 타일 3장 + 전체 프레임 1장 하이브리드 추론에서 `NMS + IOS`로 전환하면, 타일에서 높은 점수로 잡힌 결함 일부가 전체 프레임의 큰 결함 박스를 오히려 삭제해 버리는 역효과가 발생한다(`#613`).

#### (2) 검출 아키텍처 간 신뢰도 대역 단절과 검증 평균 문턱 붕괴 (검출)
- **출처**: [open-edge-platform/geti Issue #7620](https://github.com/open-edge-platform/geti/issues/7620) (`2026-09-19`~`09-25`, `shashb27`) 및 [Issue #4506](https://github.com/open-edge-platform/geti/issues/4506) (`2025-08-06`, `eugene123tw`).
- **실측 수치**: 동일 약 30프레임 데이터셋에서 `YOLOX-Tiny`의 진양성은 **`0.85~0.97`**(실운용 문턱 `~0.5`)에 몰렸으나, **`RF-DETR-M`의 진양성은 `0.18~0.44`였고 완전 빈 프레임에서도 `0.17~0.25`의 유령 박스**를 반환해 진양성과 위양성 대역이 겹쳤다(`#7620`). Geti v3.2.0은 예측 API에 모델별 `confidence_threshold` 인자를 추가해 대응했다. 또한 `#4506`에서는 10회 검증 에포크의 최적 문턱이 `[0.175, 0.1, 0.075, 0.075, 0.275, 0.2, 0.175, 0.675, 0.125, 0.45]`(평균 `0.234`, 표준편차 `0.193`, 변동계수 `CV 82%`)로 요동칠 때 **단순 평균을 적용하면 `0.675` 이상치 때문에 시험 검출 점수가 `0%`로 추락**해, `CV` 구간별로 평균(`CV<0.15`)·중앙값(`CV<0.35`)·보수 하한(`0.05`)으로 전환하는 방어 로직이 제안되었다.

#### (3) 선행 분류기 게이팅, 분할 손실 역전, `MEBin` 및 히트맵 정규화 함정 (분할·이상탐지)
- **출처**: [TheoViel/kaggle_severstal](https://github.com/TheoViel/kaggle_severstal), [Insaf Ashrapov 블로그](https://diyago.github.io/2019/11/20/kaggle-severstal.html) (`2019-11-20`), [anomalib PR #3116](https://github.com/open-edge-platform/anomalib/pull/3116) (`2025-11-14`~`2026-01-27`), [Dinomaly Issue #3](https://github.com/guojiajeremy/Dinomaly/issues/3) (`2024-06-16`).
- **내용 및 실패 조건**:
  - Severstal(무결함 이미지에 1픽셀만 예측해도 Dice `0`) 상위권 해법들은 앞단에 `ResNet34` 등 **독립 이미지 분류 게이트**를 둬 양성 판정일 때만 분할 모델을 통과시켰다(`TheoViel` Private Dice `0.90354`). 단, 31위 팀(`diyago`, 분류 평균 `F1 95.1%+`)의 기록에 따르면 단독 분할에서는 `Lovász` 손실이 위양성 마스크를 억제해 압도적이었으나, **앞단 분류기 게이트를 붙이자 `BCE+Dice` 분할기가 오히려 더 높은 최종 점수**를 냈고, 연결 성분 소면적 제거 후처리는 추가 개선이 없었다(실패 사례 명시).
  - 이상탐지에서는 이미지별 `[0, 1]` min-max 정규화가 모든 정상 이미지까지 붉은 결함처럼 보이게 만드는 착시(`Dinomaly#3`, `guojiajeremy`)를 피해야 하며, 문턱을 스윕할 때 연결 성분 개수가 안정적으로 유지되는 구간으로 이진화하는 **`MEBin` 후처리(`anomalib#3116`, AnomalyNCD CVPR 2025 기반; MVTec `PatchCore` p-acc `96.12%`, `PaDiM` `96.33%`)**가 고정 단일 문턱 대안으로 병합됐다.

#### (4) 요구사항 인지형 사전 문턱(`cV`), 시간순 드리프트 붕괴, 최소 표본 59장 규칙 (분류·이상탐지·전 과제)
- **출처 1**: [Pfab & Rothering, Siemens AG, `arXiv:2506.14521v1`](https://arxiv.org/html/2506.14521v1) (`2025-06-17`, IEEE COMPSAC 2025).
  - **조건과 수치(10시드 평균±표준편차)**: 실제 SMT 공장의 AOI 가성불량 재판정 데이터(77개 피처, 가성불량 99% 극심 불균형, 현장 목표 유출률 $S_{target} \le 1\%$, 목표 수동재검 절감률 $V_{target} \ge 40\%$).
  - 무작위 테스트셋에서 더미 분류기(`DC 1`)가 정확도 `99.2%`를 기록했고, `AUC 0.909`로 1위·사후 최적 문턱 절감률(`V@S`) `0.925`인 `XGBoost 2`도 교차검증에서 **사전 고정한 문턱을 테스트셋에 적용하는 지표 `cV`에서는 `0.160 ± 0.324`로 실패**했다. 테스트셋 평균 기준을 통과한 유일한 두 모델(`BRFC 2 cV=0.423±0.396`, `RFC 2 cV=0.611±0.416`)조차 **시간순으로 나눈 이후 5개 양산 구간(evaluation slices 1~5)에 적용하자 유출률이 첫 구간부터 `7.3%→5.3%→8.6%→9.4%→9.3%`(`BRFC 2`), `10.2%~15.0%`(`RFC 2`)로 치솟아 목표(`≤1%`)의 5~15배를 초과**했다. 무작위 k-폴드 검증은 시간 드리프트를 가린다는 직접 증거다.
- **출처 2**: [Qiita `kotai2003`](https://qiita.com/kotai2003/items/e20feb828ef2eaeecc88) (`2026-07-31`), [Qiita `ai_inspection_labo`](https://qiita.com/ai_inspection_labo/items/2d229001dc2e8bf2698d) (`2026-08-19`), [anomalib Discussion #2642](https://github.com/open-edge-platform/anomalib/discussions/2642) (`2026-04-21`), [Issue #1029](https://github.com/open-edge-platform/anomalib/issues/1029) (`2023-04-24`).
  - **수치**: `4080×3072`에서 `96×96`으로 자른 저해상도 데이터에 `PatchCore`(4,500 정상 학습, 별도 224 불량·516 정상 보정)로 100% 재현율을 강제하자 **양품 516장 중 266장(51.6%)이 과검**되었다(`#2642`). 또한 `kotai2003`은 이항분포 95% 신뢰수준에서 `FPR ≤ 5%`를 보증하려면 학습과 독립된 별도 양품 **최소 59장**, `FNR ≤ 5%`를 보증하려면 별도 불량 **최소 59장**이 필요하며, 불량률 `0.1%` 공정 5,000개 파일럿에서 미검 0건(불량 기대 5개)은 통계적으로 **미검률 `≤ 45%`**(불량 2개면 `≤ 78%`)만 보증한다고 지적했다. 이 하한선은 현재 저장소 [pass_cutoff.py](../../backend/engine/pass_cutoff.py)의 베타 분포 단측 상한 계산식과 동일한 통계 원리다.

---

## 3. 기존 실험과의 대조 및 재현 가능한 우선 비교 3개

소켓 40장과 커넥터 600장은 앞선 시험에서 결과를 이미 확인했다. 이 자료의 재분석은 후향 비교로 기록하며, 채택 판단은 추가로 확보한 미사용 촬영 세션에서 한다.

[industrial-base-model-transfer.md](industrial-base-model-transfer.md)와 [anomaly-dinov2.md](../rebuild/anomaly-dinov2.md)의 실측 결과는 **"백본 자체보다 학습·보정·판정·타일/참조 구성의 결함이 더 큰 병목"**이었음을 보여 준다.

| 기존 내부 실험 병목 (`industrial-base-model-transfer.md`) | 커뮤니티·현장 근거와의 접점 | 기존 초안(19~23행)에서 보강·구체화할 점 |
|---|---|---|
| **분할 (소켓 하우징 `SegNeXt-T`)**: 35장 전부 마스크 내부 전경 확률 > 외부였으나 [segmentation_geometry.py](../../backend/engine/segmentation_geometry.py) `argmax(0)`가 빈 마스크(`score=0`)를 내어 시험 불량 `20/20` 미검; 512 크롭 학습은 양품 `20/20` 오판정 및 `p95 0.055s → 2.63s`. | `Mixed-SegDecNet`의 분할+판정 분리 및 거리 가중, `Severstal`의 이미지 게이트+분할 분리, `anomalib#3116`의 안정 성분 이진화(`MEBin`). | 기존 초안 1번("전경 확률 지도 판정")에 **재학습 없는 `background_cutoff`·상위 분위수·면적이상 연결성분 점수 vs 학습 50장 동결 확률 위 경량 3~5차원 판정 헤드** 비교를 추가해, 크롭 비용(`2.63s`) 없이 사진 미검과 위치 적중을 분리 평가한다. |
| **검출 (`YOLOX-Tiny` 커넥터·카울커버)**: 산업 6,000장 사전학습 후 고정 문턱(0.6/0.4)에서 미검은 줄었으나 양품 경보가 `33.7→63.7`, `63.0→85.3`으로 폭증. 양품 경보 목표(`10/100`, `40/400`)로 문턱을 고정하자 커넥터 별도 촬영일 미검 `82%+`, 카울커버는 `81.82% → 93.94%`로 악화. | `ultralytics#27149`(고점수 오검 배경을 빈 박스로 1~10% 투입), `geti#7620`·`#4506`(모델별 신뢰도 대역 단절 및 CV 기반 문턱), `sahi#1086`·`#613`(`IOS-GreedyNMM`과 중첩 부작용), `Siemens 2506.14521v1`(시간/촬영일 분리 `cV`). | 기존 초안 3번("고점수 양품·미검 불량 선별 검수")에 **빈 라벨(어려운 양품) 100장 + 놓친 불량 100장 = 총 300장 동일 라벨 예산**을 못 박고, **타일 추론 시 `IoU-NMS` vs `IOS-GreedyNMM`** 및 **보정 양품 59장 이상 기준(`cV`형 사전 고정 문턱)**을 결합한다. |
| **이상탐지 (`PatchCore` vs `DINOv2` 최근접·`Dinomaly`)**: VisA `pcb1~4`에서 최근접(`0.7398~0.8472`)이 `PatchCore`(`0.9290~0.9891`)에 크게 밀리고, 양품 보정 불량 합격률이 `17.3~33.2%`, 비공개 데이터 C에서는 미학습 5개 LOT에서 순위가 역전됨. | `DT20(arXiv:2608.22082v2)`와 `SoftPatch`(BTAD-02 내재 오염 발견, 탐욕적 코어셋 붕괴), `AnomalyDINO#7`(참조 비마스킹+검사 마스킹), `Qiita kotai2003`(10 LOT 분산). | 기존 초안 2번("고정 구도 양품 참조")에 **① 뱅크 정화(`DT20`/`LOF`), ② [fixture_pose.py](../../backend/engine/fixture_pose.py) 정렬 게이트+참조 비마스킹/검사 ROI 마스킹, ③ 단일 LOT vs 다중 LOT 균등 추출**을 각각 단일 요인으로 분리 추가한다. |

아래 3개 비교는 대규모 GPU 사전학습 없이 현재 저장소 코드(`backend/engine/`)와 보유 체크포인트·데이터셋만으로 바로 재현할 수 있다.

### 우선 비교 1 (분할 · 판정 분리): VIADUCT 소켓 하우징 동결 체크포인트에서의 `argmax` vs 연속 전경 확률 · 경량 판정 헤드

- **고정 조건**: `followup-seg-train`의 기존 `SegNeXt-T` ONNX 2종(기본 초기값, 용접 전이), 기존 학습 50장, 보정 자료, 이전에 평가한 8세션 확인 자료 40장(후향 비교용)(불량 20·양품 20). **동일 백본·동일 가중치 통제**.
- **비교군**:
  1. **기준선(`A`)**: 현행 [segmentation_geometry.py](../../backend/engine/segmentation_geometry.py) `run_mask()` (`probabilities.argmax(0)`) + [segmentation_runtime.py](../../backend/engine/segmentation_runtime.py) `compare()` 연결성분 최고점.
  2. **재학습 없는 연속 확률·성분 스코어(`B`)**: `run_mask(..., background_cutoff=...)` 스윕 및 연속 전경 확률(`1 - P(background)`)의 상위 `0.1%`·`1%` 평균과 최소 면적(`area ≥ 5px`)·안정 성분(`MEBin`류) 조합.
  3. **동결 확률 위 경량 판정 헤드(`C`, `SegDec`형)**: 재학습 없이 학습 50장의 전경 확률 통계(최댓값, 상위 0.1% 평균, `background_cutoff`별 최대 연결성분 면적·개수)만으로 3~5차원 로지스틱 판정 헤드 학습.
- **검증·채택 기준**: 보정 양품 기준 동일 양품 오판정 상한(`≤ 2/20`)에서 시험 불량 미검(`/20`), 연결성분 위치 적중(`IoU ≥ 0.1`, 작은 결함 `/15`), ONNX CPU `p95` 지연(`0.055~0.104s` 대비 `+10%` 이내)을 측정한다. 사진 미검만 줄고 작은 결함 적중이 `0/15` 그대로이면, 픽셀 마스크 오버레이 없이 "재검 라우팅 신호"로만 제한 채택한다.

### 우선 비교 2 (검출 · 어려운 양품 배경 · 타일 병합): AI Hub 578 커넥터·카울커버 동일 300장 예산 표적 선별 및 `IOS-GreedyNMM`

- **고정 조건**: 기본 `YOLOX-Tiny` 초기값([training_recipes.py](../../backend/engine/training_recipes.py) `4ff3b67e...`), 동일한 총 라벨 예산 **300장**(3시드), 보정 양품 400장 목표 경보 `≤ 40/400`으로 사전 고정한 문턱, 별도 촬영일 10개 그룹 시험 600장(불량 300·양품 300)은 선별과 문턱 보정에서 완전 제외.
- **비교군**:
  1. **기준선(`A`)**: 기존 300장 무작위 라벨 묶음(이미 [industrial-base-model-transfer.md](industrial-base-model-transfer.md)에 `미검 247~270 / 300`, `양품 경보 27~40 / 300` 기록 보유).
  2. **어려운 양품 + 미검 불량 표적 묶음(`B`)**: 100장 기본 모델로 **학습 후보 풀(시험 촬영일·보정셋 제외)**을 추론해 최고 박스 점수가 높은 **어려운 양품(검수 후 빈 박스 확정) 100장** + 놓친 **미검 불량 100장**을 기존 100장에 합쳐 총 300장으로 동일 예산 학습.
  3. **타일 병합 규칙 분리(`C`)**: 카울커버/타일 추론에서 모델 가중치는 고정한 채 병합 로직만 `IoU-NMS` vs `IOS-GreedyNMM(match=0.5, 0.7)` 대조(후속으로 `rf-detr-nano` 비교 시에는 `geti#7620` 근거에 따라 0.5 고정 문턱을 쓰지 않고 모델별 보정 양품 유령 박스 분위수로 문턱을 개별 교정).
- **검증·채택 기준**: 별도 촬영일 10개 그룹에서 ① 사전 고정 문턱의 실제 양품 경보율과 목표(`10%`) 대비 드리프트 폭(`Siemens cV` 개념 적용), ② 불량 미검 수(`/300`)·위치 적중 수, ③ 대·소 결함 인접 시 `NMM` 과병합/억제 오류 건수, ④ 촬영 그룹 부트스트랩 95% 신뢰구간과 `p95` 추론 시간.

### 우선 비교 3 (이상탐지 · 뱅크 정화 · 정렬 게이트 · LOT 분산): 동결 백본 위 참조 메모리 구성 3단 분리

- **고정 조건**: 현행 `Wide-ResNet-50-2 PatchCore`([patchcore_runtime.py](../../backend/engine/patchcore_runtime.py))와 `DINOv2 ViT-S/14 reg4` 최근접([dino_neighbours.py](../../backend/engine/dino_neighbours.py), 동일 뱅크 상한 `3,072` 패치), BTAD(내재 오염이 보고된 02 포함)·VisA `pcb1~4`·비공개 데이터 B/C의 기존 분할. **GPU 학습 없이 단일 요인씩 독립 변경**.
- **비교군**:
  1. **뱅크 정화(`3-A`)**: 무정화 코어셋/균등 추출 vs 깨끗한 시드 4장 거리 상위 20% 패치 절삭(`DT20`) 및 패치 LOF(`K=6, τ=0.15`) 제거 후 동일 `3,072` 패치 뱅크 구성(원본 분할 및 2~5% 통제 오염 풀 양쪽에서 측정).
  2. **정렬 게이트 + 비대칭 마스킹(`3-B`)**: 고정 구도 부품(VisA `pcb1~4`, 비공개 데이터 B)에서 현행 `DinoNeighbours.foreground()` 단독 vs [fixture_pose.py](../../backend/engine/fixture_pose.py) `locate_fixture()`로 기준 좌표 정렬(`status == "review"`는 이상탐지 전 재검 분기) + **참조 뱅크는 전체 패치 보존, 검사 영상만 유효 ROI 마스킹**.
  3. **LOT 분산(`3-C`)**: 비공개 데이터 C에서 동일 양품 학습 장수(예: 32장)를 단일 LOT 집중 추출 vs 다수 LOT 균등 추출로 구성했을 때, 미학습 5개 양품 LOT의 재검률 및 보정 문턱 오차 비교(보정 양품 59장 미만 분할은 통계적 상한 미보증으로 병기).
- **검증·채택 기준**: 양품 보정 문턱 고정 시 ① 불량 합격률(미검률), ② 미학습 LOT 양품 재검률, ③ 부품 외곽 5px 이내 경계 결함 미검 수 vs 경계 양품 과검 수, ④ `locate_fixture` `REVIEW` 비율과 4스레드 CPU ONNX 경과 `ms/장`(기존 PatchCore 399ms 대비 2배 이하).

---

## 4. 원문별 근거표 (직접 열어 대조한 1차 자료·실증 목록)

| # | 출처·채널 (직접 확인 URL) | 날짜 | 작성자·성격 (증거 등급) | 과제 | 현장 증상 및 비교·변경 로직 | 개선·실패 조건 | 공개 수치 및 측정·인과 한계 |
|---|---|---|---|---|---|---|---|
| 1 | [anomalib Discussion #1131](https://github.com/open-edge-platform/anomalib/discussions/1131) | 2023-06-15 ~ 08-23 | `blaz-r`, `djdameln`, `samet-akcay`, `willjoy` (원개발자·기여자) | 이상탐지 | 고해상도 축소 소실 및 단일 타일 모델의 위치 고정성 붕괴 → 위치별 개별 모델 `TiledEnsemble` + 경계 `SmoothJoins` | `FileSystemEnsemblePredictions`만 OOM 회피; 인메모리·축소 저장은 RAM/페이지 메모리 고갈 | VisA `pcb1` `1024×1024`(16개 `256×256` 타일) 기준 OOM 보고. 현장 미검률 미공개 |
| 2 | [anomalib Issue #1401](https://github.com/open-edge-platform/anomalib/issues/1401) | 2023-10-11 ~ 11-13 | `1094558673` & `blaz-r` (실무자·기여자) | 이상탐지 | `8000×2000` 장폭 영상에서 타일링 켜도 비타일보다 개선 없음 → `TilerConfigurationCallback` 누락 규명 | 콜백 미등록 시 YAML 설정만으로 타일링이 작동하지 않음 | 정량 지표 미공개(설정 함정 실증) |
| 3 | [anomalib Issue #2009](https://github.com/open-edge-platform/anomalib/issues/2009) | 2024-04-18 ~ 04-26 | `jiamfeng` & `alexriedel1` (사용자·메인테이너) | 이상탐지 | EfficientAD `(padding=False, pad_maps=True)`에서 이미지 외곽 경계 결함 전량 미검 | `(padding=True, pad_maps=False)`로 바꾸면 `256→259` 크기 변화로 이상 맵 전체 번짐 | 출력 맵 `56×56`(4px 패딩) vs `64×64`. 스크린샷 기반 정성 확인 |
| 4 | [anomalib Discussion #2642](https://github.com/open-edge-platform/anomalib/discussions/2642) | 2025-04-04, 2026-04-21 | `mohamed-s7` & `nischal100github` (실무자) | 이상탐지 | PaDiM/PatchCore F1 문턱 대신 `Recall=1` 강제 시 대량 과검 → 배경 마스크, 저해상도 리사이즈 우회, 정상 수 분포 조정 | `96×96` 크롭(`4080×3072` 원판)에 `Recall=1` 강제 시 정상 절반 이상 오검 | PaDiM 문턱 `88.8→77.8`; PatchCore `wide_resnet_50_2`(4,500 정상 학습, 문턱 조정용 불량 224·정상 516) `100% recall`에서 **과검 `266/516(51.6%)`** |
| 5 | [anomalib Discussion #1462](https://github.com/open-edge-platform/anomalib/discussions/1462) | 2023-11-06 ~ 11-08 | `pirnerjonas`, `abc-125`, `blaz-r` (실무자·기여자) | 이상탐지 | 위치별 PaDiM이 미검한 작은 스크래치를 `bad` 폴더에 추가해 개선하려 함 → `bad`는 학습에 미반영됨을 확인 | 정상 폴더에서 놓친 오류 사례와 유사한 오염 제거 + 타일 크기 확대(`256→512`)만 유효 | 정량 비교 미공개(아키텍처 오해 규명) |
| 6 | [anomalib Issue #1029](https://github.com/open-edge-platform/anomalib/issues/1029) | 2023-04-24 ~ 2024-09-11 | `samet-akcay` 외 (원저자·메인테이너) | 이상탐지 | `F1AdaptiveThreshold`가 검증 불량 샘플을 필수로 요구하는 문제 → Perlin 노이즈 합성 불량 또는 정상 점수 `mean+kσ` 제안 | `F1` 기준이 클래스 불균형에 취약하고 모델·데이터셋마다 점수 범위가 비bounded | 설계 명세(정량 벤치마크 미포함) |
| 7 | [anomalib PR #3116](https://github.com/open-edge-platform/anomalib/pull/3116) | 2025-11-14 ~ 2026-01-27 | `jwhuang-U` & `rajeshgangireddy` (PR 작성·메인테이너) | 이상탐지 | 고정 문턱 이진화의 과검/미검 동시 발생 → 연결 성분 수가 안정적인 문턱 구간을 찾는 `MEBin` 후처리 통합 | AnomalyNCD(CVPR 2025) 기반 후처리; 메인 브랜치 병합 완료 | MVTec `PatchCore` p-acc `96.12%`, `PaDiM` p-acc `96.33%` (동일 모델 후처리) |
| 8 | [anomalib Discussion #3711](https://github.com/open-edge-platform/anomalib/discussions/3711) | 2026-08-06, 2026-11-17 | `GL-LXQ` & `humzagk` (이해관계 고지 실무 조언) | 이상탐지 | 직물(천) 표면 미세 결함(실 끊어짐·구멍·오염)에 `Dinomaly` 적용 → 원해상도 타일링·직물/색상별 모델 분리·실결함 문턱 설정 조언 | 혼합 직물 학습 시 정상 분포 확장으로 미세 결함 은닉; 합성 결함은 검증용 사용 금지 | 수치 없음(Visynex 홍보 링크 포함으로 이해관계 구분) |
| 9 | [anomalib Discussion #526](https://github.com/open-edge-platform/anomalib/discussions/526) | 2022-08-11 ~ 2026-12-02 | `amal-r1`, `abc-125`, `anomalibbot` (실무자·기여자) | 이상탐지 | 대형 부품 PatchCore 위치 추정이 점 결함 주변까지 넓게 번짐 | 패치 점수 업샘플 + 가우시안 블러 구조 탓; 고해상도/타일 앙상블·EfficientAD 대안 제시 | 정량 수치 없음 |
| 10 | [dammsi/AnomalyDINO #7](https://github.com/dammsi/AnomalyDINO/issues/7) | 2025-11-28, 2025-12-17 | `1999swallowthemoon` & `dammsi` (논문 원저자) | 이상탐지 | 참조·검사 전경 마스킹 비대칭 의문 → 참조 비마스킹 + 검사 단독 마스킹 유지 | 참조 마스크 침식 시 외곽 경계 패치가 $M$에서 누락되어 검사 이미지 외곽 고리형 FP 폭증 | **동일 DINOv2 백본** 시각화 대조(수치 표 미포함) |
| 11 | [dammsi/AnomalyDINO #3](https://github.com/dammsi/AnomalyDINO/issues/3) | 2025-04-10, 2025-12-17 | `soo-s` & `dammsi` (논문 원저자) | 이상탐지 | 과검은 정상 풀 추가 가능하나 **미검 NG** 대응이 막막함 → 미검 패치의 $M$ 내 최근접 정상 패치 역조회로 오염 제거 + 문턱 하향 | $M$이 오염된 경우 최근접 거리 모델 특성상 정상 추가만으로는 미검 복구 불가 | 개념·유지보수 처방(수치 미포함) |
| 12 | [dammsi/AnomalyDINO #10](https://github.com/dammsi/AnomalyDINO/issues/10) | 2026-04-29 ~ 05-07 | `Jianahaha` & `dammsi` (원저자 재현 대조) | 이상탐지 | VisA에서 AUROC만 맞고 `F1-max`·`AP` 급락 → `preprocess=agnostic`(마스킹+회전) 및 데이터 전처리 불일치 교정 | AUROC만 보면 전처리 오류가 은폐되고 운영 지표(F1/AP)에서 드러남 | **동일 DINOv2 ViT-S/14 448px** 3시드 재현 확인 |
| 13 | [guojiajeremy/Dinomaly #3](https://github.com/guojiajeremy/Dinomaly/issues/3) | 2024-06-14 ~ 2026-01-21 | `ljl86092297` & `guojiajeremy` (논문 원저자) | 이상탐지 | 정상 사진 히트맵이 붉게 나옴 → 이미지별 min-max `[0,1]` 정규화 때문임을 원저자 해명 | 정상 사진 시각화만 보고 오판정으로 오인하거나 개별 정규화 맵으로 판정 시 과검 | `zhongxiaj`가 절대 점수 문턱 이하 정상 마스킹 제안(수치 미공개) |
| 14 | [patchcore-inspection #76](https://github.com/amazon-science/patchcore-inspection/issues/76) | 2023-06-06 ~ 2024-06-17 | `viggykrish` 외 (실제 테스트 사용자) | 이상탐지 | 학습·추론 해상도(`--imagesize`) 불일치 시 에러 없이 실행되나 실제 실험에서 성능 저하 | 패치 수용영역과 메모리 뱅크 스케일 불일치 | 정량 수치 미공개 |
| 15 | [obss/sahi #625](https://github.com/obss/sahi/discussions/625), [#1086](https://github.com/obss/sahi/discussions/1086), [#1148](https://github.com/obss/sahi/discussions/1148), [#613](https://github.com/obss/sahi/discussions/613) | 2022-04-05 ~ 2025-05-05 | `fcakyon` (SAHI 원저자) & 실무자(`junghyun-avikus` 외) | 검출 | 학술 `mAP@50`(`conf=0.01+IoU+NMS`) 대비 실전 `conf 0.3~0.5 + IOS + GreedyNMM` 병합 비교 | 동일 클래스 대·소 객체 중첩 시 `NMM`이 하나로 오병합(`#613`); 타일+전체 프레임에서 `NMS+IOS`는 큰 객체 삭제 | 설계·운영 원칙(수치 벤치마크 미포함) |
| 16 | [open-edge-platform/geti PR #7994](https://github.com/open-edge-platform/geti/pull/7994) | 2026-11-26 ~ 11-27 | `kprokofi` (Geti 메인테이너 프로파일링) | 검출·인스턴스 분할 | 20MP(`5000×4000`) 타일 학습 시 디코딩·EXIF·밀집 마스크 RAM OOM → 디코드 캐시·청크 파싱·RLE 점진 병합·타일(`768/0.25`) vs 비타일 | 비타일 시 소형 객체 누락 및 피크 RAM `23.3GB`; 20MP 1에포크 IS `62분`·`9.7GB` RAM 유지 | **동일 모델 30에포크** `blue_berry` mAP `0.708 vs 0.563`(RAM `8.3 vs 23.3GB`); fetch `920→27ms`, 병합 메모리 `+2.9GB→+64~294MB` |
| 17 | [open-edge-platform/geti PR #1891](https://github.com/open-edge-platform/geti/pull/1891) | 2023-03-15 ~ 04-13 | `eugene123tw` (Geti 개발자) | 검출(앞단 분류) | 미세 결함 대다수 빈 타일 연산 과다 → 앞단 경량 `Tile Classifier` 추가 및 LR 패칭 비교 | 낮은 학습률에서 조기 종료 발생 | Vitens Coliform EfficientNet LR 패칭 시 **`5%` 정확도 격차** 보고 |
| 18 | [open-edge-platform/geti #7620](https://github.com/open-edge-platform/geti/issues/7620) & [#4506](https://github.com/open-edge-platform/geti/issues/4506) | 2025-08-06 ~ 2026-09-25 | `shashb27`, `leoll2`, `eugene123tw` (사용자·개발자) | 검출 | 동일 30프레임에서 `YOLOX-Tiny` vs `RF-DETR-M` 신뢰도 대역 단절 및 10회 검증 문턱 단순 평균 붕괴 | RF-DETR-M 진양성(`0.18~0.44`)·빈 프레임 유령(`0.17~0.25`) 중첩; 문턱 CV `82%` 평균 시 **검출 `0%`** | `YOLOX-Tiny TP 0.85~0.97` vs `RF-DETR-M TP 0.18~0.44`; v3.2.0 `confidence_threshold` API 추가 |
| 19 | [ultralytics Discussion #27149](https://github.com/orgs/ultralytics/discussions/27149) | 2026-11-11 ~ 12-01 | `Dragonvalley14`, `Ahsan221B`, `vachan18`, `nihatgaribli` (현장·커뮤니티) | 검출·분할 | 선박 기관실(`15~25 FPS`) 진동·그림자·플리커·작업자 오검 → `ByteTrack` 정지, AE/플리커 셔터 고정(`8.3/10ms`), ECC 정합, 색도·인접 패치, 1~10% 배경 빈 라벨 | 자동노출(AE) 활성 시 작업자 진입만으로도 ROI 밝기 급변해 오검 | 전후 오검률 정량 수치 미공개 |
| 20 | [NVIDIA TAO DEFT AOI](https://docs.nvidia.com/tao/tao-toolkit/latest/text/reference_workflows/deft/aoi.html), [Forum #339231](https://forums.developer.nvidia.com/t/nvidia-tao-pcb-dataset-for-running-optical-inspection-model/339231), [#307145](https://forums.developer.nvidia.com/t/help-required-for-visual-changenet-segmentation-model/307145) | 2024-09-18 ~ 2025-08-12 | NVIDIA 공식 문서·모더레이터 `Morganh`·사용자 `gshiva5` | 분류·분할(골든 쌍) | 골든-검사 쌍 비교, `val_far`(재현율 100% 기준 오경보율), RCA→합성→마이닝 폐쇄 루프 | 48GB GPU OOM(`batch≤16`), 경로 누락 시 무경고 하락, Triton/DeepStream 쌍 패킹·후처리 부재, PCB 데이터 비공개 | 튜토리얼 수치는 비공개 사내 데이터라 외부 재현 불가(`#339231`) |
| 21 | [NI Forum #3185942](https://forums.ni.com/t5/Machine-Vision/Checker-Board-Pixel-Check/td-p/3185942), [OpenCV #3314](https://forum.opencv.org/t/how-do-i-inspect-the-pin-bend-of-a-connector/3314), [#13759](https://forum.opencv.org/t/using-opencv-to-detect-unpolished-area-of-metalic-element/13759) | 2021-05-12 ~ 2024-12-02 | `JustinCase24`, `philip`, `Dewo21`, `crackwitz` | 정렬·광학 전처리 | `928×595`→`160×102` 축소 차분 시 전 화면 FP → 기준 템플릿 업샘플 정합; 핀 정반사 각도·다각도 촬영 | 다운샘플 차영상은 문턱·보간 무관하게 실패; 단일 조명 금속 반사는 후처리로 복구 불가 | 의도 결함 4건 즉시 검출(`#3185942`); 대규모 수치 표 없음 |
| 22 | [Zenn `jodycraft`](https://zenn.dev/jodycraft/articles/inspection-ai-input-false-alarm-tradeoff) (`n=128` [TOMOMI](https://www.tomomi-research.com/download) 기반) | 2026-11-13 | `jodycraft` (**2차 운영 시산** — 원 리포트 인용) | 이상탐지(입력 물리량) | 동일 AI(`E3 ENGINE`)·`n=128`(양품 35·불량 93)에서 `LIVE` 2D → 다방향 조명 `3D Surface` | 요철 없는 변색·얕은 긁힘 **미검 `0→4/93(4.3%)`**; 3분류 기준 1% 불량률 시 **인력 재검 `34.9%→68.1%` 약 2배 증가** | ROC-AUC `0.935→0.970`, FP `34.3%→17.1%` (단, 문턱 각 조건 F1-max 개별 선택 `0.336 vs 0.227`; 2차 계산) |
| 23 | [Qiita `kotai2003`](https://qiita.com/kotai2003/items/e20feb828ef2eaeecc88) & [Qiita `ai_inspection_labo`](https://qiita.com/ai_inspection_labo/items/2d229001dc2e8bf2698d) | 2026-07-31, 2026-08-19 | 일본 현장 엔지니어 실무 글 | 이상탐지·전 과제 | PoC "20장 성공" 후 양산 과검 폭풍; `3σ`/`100% Recall`/`F1-max` 문턱, `10 LOT×10` 분산, 59장 통계 하한 | 불량 5건·미검 0건 파일럿은 `FNR≤45%`만 보증; Student-Teacher 과잉 정상 학습 시 미검 증가 | `FPR/FNR≤5%`(95% 신뢰) 최소 별도 **59장**; PatchCore 1/10/20/50장 AUROC `83.4/93.6/95.8/97.5%` |
| 24 | [세이지 블로그](https://saige.ai/blog/aoi-overkill-reduction/) | 2026-08-20 (갱신 10-26) | 세이지리서치 (**홍보·목표 기준** + 2차 인용) | 분류(2단계 AI 필터) | 룰 기반 AOI 후보 뒤 2단계 AI 재판정기 구조 설명 | 룰 재튜닝만으로는 과검↓=미검↑ 딜레마 탈출 불가 | `과검 15~30%→3%`, `자동 필터 80%`, `미검 0.2%` — **PoC 목표치이며 실측 통제 실험 아님** |
| 25 | [TheoViel/kaggle_severstal](https://github.com/TheoViel/kaggle_severstal) & [Insaf Ashrapov 블로그](https://diyago.github.io/2019/11/20/kaggle-severstal.html) | 2019-10 ~ 11-20 | 경진대회 상위권 팀(40위 / 31위) | 분할 | `ResNet34` 분류기 선행 게이트 + 7종 분할 앙상블; `Lovász` 단독 vs 게이트 결합 `BCE+Dice` 비교 | 분류기 게이트가 있으면 `Lovász`보다 `BCE+Dice` 우위; 연결 성분 소면적 제거 무효과 | `TheoViel` Private Dice `0.90354`; `diyago` 분류 F1 `95.1%+`(클래스 문턱 불안정 보고) |
| 26 | [Božič et al. `arXiv:2104.06064v3`](https://arxiv.org/html/2104.06064v3) | 2021-04-20 | ViCoS Lab 원논문 (*Computers in Industry*, `CC BY-NC-SA 4.0`) | 분할+판정(`Mixed-SegDecNet`) | 분할+판정 2단계, 동적 손실 균형, 그래디언트 조정, 거리변환 가중치 및 소량 마스크 혼합 | **실패 조건**: 픽셀 마스크 0장 순수 약지도에서 동적 손실 균형을 켜면 DAGM AP `74.05%→61.49%`로 악화 | **동일 구조 절제**: KolektorSDD 5장 추가 AP `93.4%→99.1%`, Severstal 50+250 `94.2% > 3,000약지도 94.1%`, Table 4 전 조합 절제 |
| 27 | [Jiang et al. `SoftPatch`, `arXiv:2403.14233v1`](https://arxiv.org/html/2403.14233v1) | 2024-03-21 | Tencent Youtu·SUSTech (NeurIPS 2022) | 이상탐지(오염 정화) | 정상 폴더 10% 불량 혼입 시 탐욕적 코어셋 붕괴 → 패치 LOF(`K=6, τ=0.15`) 제거·밀도 가중 | 탐욕적 코어셋이 이상 패치를 집중 채택; BTAD-02 원본에도 실제 스크래치 오염 확인 | **동일 WideResNet50**: MVTec 10% overlap I-AUROC `0.683`(PatchCore)→`0.896`(무작위)→**`0.982`**(`SoftPatch-LOF`), 추론 `15.61s vs 15.88s`, BTAD-02 `0.871→0.934` |
| 28 | [Kalantary & Khoramdel `arXiv:2608.22082v2`](https://arxiv.org/html/2608.22082v2) | 2026-08-25 | Padua·Vienna 대학 (`CC BY 4.0`) | 이상탐지(뱅크 정화) | 미검증 참조 추가 시 9.46% 이상 패치로 성능 하락 → 깨끗한 시드 기준 상위 20% 거리 절삭 `DT20` | 0.5% 오염만으로 AUPRC `0.1030→0.0759` 붕괴; 절삭 정밀도 `0.369`; 검증된 `Clean-8` 확보 시 `DT20(2+8)`보다 우수 | **동일 DINOv2·51,200패치 통제**: Severstal AUPRC `0.0950`(무정화)→`0.1084`(2+8), `0.1140`(4+8), 보류 5쌍 평균 `+0.0142` |
| 29 | [Pfab & Rothering `arXiv:2506.14521v1`](https://arxiv.org/html/2506.14521v1) | 2025-06-17 | Siemens AG·Helsinki Univ. (IEEE COMPSAC 2025) | 분류(SMT 가성불량 재판정) | 99% 가성불량 SMT AOI 77개 치수 피처에서 요구사항 지표(`cV`, `S≤1%`, `V≥40%`) vs 일반 지표(`AUC`, `Acc`) 및 시간순 5구간 평가 | 무작위 검증 통과 모델(`BRFC 2`, `RFC 2`)도 시간순 양산 5구간 첫 구간부터 유출률 `5.3~15.0%`로 실패(비이미지 표 피처 백본 한계 명시) | 10시드 평균: `XGBoost 2` `V@S=0.925` vs `cV=0.160±0.324`; `BRFC 2 cV=0.423`, `RFC 2 cV=0.611`; 시간 슬라이스 유출 `7.3~9.4%`·`10.2~15.0%` |
| 30 | [Huang et al. `arXiv:2506.03345`](https://arxiv.org/abs/2506.03345) | 2025-06-03 | IBM Research Albany (SEMI ASMC 2025) | 분류(웨이퍼 SEM) | `680×680`/`480×480` → `340×340` 장비 주석 크롭 제거 + 웨이퍼 단위 분리; **동결 DINOv2 k-NN vs 미세조정 vs 의사라벨** | 정상 대비 미검·양품 경보율 미공개(결함 11종 간 정확도만 보고) | `>7,400`장·11클래스: 90%+ 도달 장수 k-NN `50/100장` → 미세조정 `5/15장` + 의사라벨 `+2~6%p` |
| 31 | [Figueira et al. `AOI-SSL`, `arXiv:2605.12430v1`](https://arxiv.org/html/2605.12430v1) | 2026-05-12 | Eindhoven 등 산업 AOI 연구진 (CVPR 2026 AI4RWC) | 분할(와이어본딩) | 동결 DINOv2 패치 검색 vs `AOI-MAE` 사전학습·패치 검색 vs `ResNet18+U-Net++`; `Cosine+LLRD` 스케줄 절제 | **실패 조건**: 불규칙 대형 `Epoxy`에서 패치 검색(`38.4~43.4%`)이 `FasterViT-0+UPerNet`(`79.3%`)에 패배; `Cosine/LLRD` 하나 누락 시 `53.7%→19.6~33.7%` | RTX 2080 8h 예산: `Wedge IoU` CNN `9.2%`(단일 `3.4%`) vs DINOv2 검색 `45.8%`(`90.9 crops/s`), 단일 디바이스 MAE 검색 `71.5%`(`Wedge 78.7%`) vs CNN `47.5%` |
