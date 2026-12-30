# 상용 비전 검사 제품 대비 격차 분석

> **정정 · 2026년 12월 22일.** 이 문서는 12월 12일의 기록입니다. 업그레이드 되돌림과 접근·변경 이력은 부분, 복원·결정 기록 내보내기·보고서는 동등으로 바로잡혔으므로, 아래에서 이 기능들이 앞선다는 서술은 인용하지 마십시오. 유효한 등급은 [시장 비교 재점검](../research/market-recheck-2026-12-21.md) 7절에 있습니다.

2026년 12월 12일 · 제품 코드 기준 `5b6fd65a` · 조사와 문서 작성만 수행했으며 제품 코드는 바꾸지 않았습니다.

## 한 장 요약

**결론.** 모두비전은 검사를 "통제"하는 부분(자동 합격의 통계 근거, 운영 모델 지정 이력, 결정 기록, 업그레이드·복원 절차)에서는 조사한 어느 상용 제품의 공개 자료보다 구체적입니다. 그러나 구매자가 시연 첫 30분에 보는 것과 도입 검토서에 적는 것에서는 뒤처집니다. 큰 사진을 확대해서 라벨링하고 확인하는 기본 조작, 결과를 그래프로 읽는 화면, 카메라와 PLC에 바로 붙는 연결, 실제 제품 사진으로 잰 성능 숫자, 설치본·시험판·가격·지원 체계가 없거나 약합니다. 지금 상태로는 "잘 만든 내부 도구"로 보이며, 판매 가능한 서비스로 보이려면 아래 열 가지를 먼저 메워야 합니다.

**가장 중요한 격차 열 가지** (구매자 영향 순)

1. **실제 제품 사진으로 잰 성능 숫자가 없습니다.** 모든 검사 방식에서 실사진 미검률을 측정한 적이 없고, 검출·분할은 내부 평가에서 위치 적중이 낮았으며 승인된 사전 학습 파일이 없어 시범 범위에서도 빠져 있습니다(`docs/rebuild/service-readiness-audit-4.md`, `docs/manual/limits.md`). 경쟁사는 조건이 불분명한 숫자라도 사례와 함께 제시합니다. 현장 자료와 소유자 결정이 필요합니다.
2. **박스 그리기 화면과 한 장씩 확인 화면에서 사진을 확대할 수 없습니다.** 작은 결함을 그리거나 재검 사진을 판정할 때 확대·이동·밝기 조절이 없습니다(`web/src/screens/data/DetectionEditor.tsx`, `web/src/screens/inspection/ReviewMode.tsx`). 제조 검사 도구에서는 기본 조작입니다. 코드만으로 고칠 수 있습니다.
3. **카메라를 직접 연결하지 못합니다.** 사진은 업로드, 서버 폴더, HTTP 요청으로만 들어옵니다. 경쟁 제품은 GenICam 카메라를 직접 잡거나 카메라 자체가 제품입니다. 하드웨어가 필요합니다.
4. **PLC 연결이 예제 수준입니다.** Modbus TCP와 익명 OPC UA 게이트웨이 예제만 있고 실물 PLC로 시운전한 적이 없습니다. 국내 공장에서 흔한 MELSEC 계열, EtherNet/IP, PROFINET이 없습니다. 하드웨어가 필요합니다.
5. **검사 속도를 보여 주지 못합니다.** 서버 추론은 ONNX Runtime의 CUDA 실행뿐이며 TensorRT·OpenVINO 가속과 엣지 장치 배포가 없습니다. 사진 한 장당 처리 시간은 모델 비교표의 한 칸에만 나오고 장치·사진 크기 조건이 붙지 않으며, 밖에 내놓을 수 있는 숫자가 없습니다. 경쟁사는 밀리초 단위 숫자를 제품 페이지에 내겁니다.
6. **검사할 영역을 지정할 수 없습니다.** 사진에서 검사 영역(ROI)을 정하거나 지그·배경을 제외하는 설정이 새 웹에 없습니다. 여러 모델을 잇는 흐름(위치 맞춤 뒤 검사)도 없습니다.
7. **결과 화면에 그래프가 없습니다.** 점수 분포, 기준값을 옮길 때 놓친 불량과 과검출이 바뀌는 모습, 눌러서 해당 사진을 여는 혼동 행렬, 학습 곡선이 없습니다. 기준값 조절 막대는 이상 영역과 분할에만 있습니다. 화면이 글과 표로만 이루어져 완성도가 낮아 보입니다.
8. **라벨링을 빠르게 해 주는 도구가 약합니다.** 점·박스로 마스크를 제안받는 기능과 사전 박스가 있으나 선택 설치·실험용입니다. 글이나 예시 한 장으로 같은 결함을 한꺼번에 표시하는 기능, 박스를 다각형으로 바꾸는 기능, 라벨러 간 일치 점수가 없습니다.
9. **고객에게 넘길 설치본, 시험판, 가격, 지원 체계가 없습니다.** 고객용 오프라인 묶음은 라이선스 검토 표시 332건으로 막혀 있고, Linux 서버에 저장소를 받아 설치하는 방식뿐이며, 시험판·가격표·교육·기술지원 시간이 정해져 있지 않습니다. 소유자 결정이 필요합니다.
10. **한국어 화면뿐이고 화면 안에 도움말이 없습니다.** 해외 공장과 외국인 작업자, 해외 고객 감사에 대응할 수 없습니다. 설명서는 저장소 문서로만 있고 화면에서 열 수 없습니다. 보고서는 표 중심의 HTML·XLSX이며 한 쪽 요약과 그래프가 없습니다.

**우리가 앞선 것.** 자동 합격을 통계 근거가 쌓일 때까지 보류하고 표본 확인을 유지하는 구조, 운영 모델을 사람이 사유와 함께 지정하고 이력을 남기는 구조, 판정마다 되돌리기 이력이 남는 결정 기록, 요청 키로 중복을 막는 라인 API, 한계를 숨기지 않는 설명서, 브라우저 기반 다중 사용자와 맡기(재검 큐) 기능입니다. 이 장점은 지금 화면에서 글로만 드러나므로 구매자가 알아보기 어렵습니다.

**권고.** 1차는 코드만으로 닫을 수 있는 첫인상 격차(2·7·10번과 처리 시간 표시), 2차는 기능 격차(6·8번과 가속), 3차는 하드웨어와 현장이 필요한 격차(1·3·4번)입니다. 9번의 결정은 1차와 동시에 시작해야 3차가 끝날 때 판매 가능한 형태가 됩니다.

## 조사 방법과 한계

- **우리 제품.** `docs/STATUS.md`, `docs/manual/`, `docs/rebuild/capability-inventory.md`, `docs/rebuild/service-readiness-audit-4.md`, `docs/rebuild/ux-review-2026-12-09.md`, `docs/rebuild/ux-walkthrough-3.md`를 읽고, 이 문서에 적은 "현재"는 `web/src/screens/`와 `backend/`의 코드에서 다시 확인했습니다. 표의 파일 경로가 그 근거입니다. 화면을 실행해 본 것은 아니며 코드와 기존 걷기 기록에 근거합니다.
- **경쟁 제품.** 2026년 12월 12일에 공개 웹 자료(제품 페이지, 온라인 설명서, 릴리스 노트, 가격 페이지, 보도 기사)만 읽었습니다. 계정을 만들지 않았고 소프트웨어를 내려받지 않았으며 우리 정보는 외부에 보내지 않았습니다. 주장마다 문서 끝 [출처](#출처)의 기호를 붙였습니다.
- **주장의 성격.** 온라인 설명서에 절차가 있으면 **문서**, 제품 페이지의 성과 문장이면 **마케팅**으로 구분했습니다. 정확도·속도 숫자는 모두 업체 주장이며 재현 조건이 없습니다.
- **확인하지 못한 것은 "미확인"으로 적었습니다.** Cognex 제품 페이지 두 곳(요청 제한), 뉴로클 한국어 제품 페이지와 4.0 보도 기사(접근 불가), 두산디지털이노베이션 사이트(접근 거부), Zebra 제품 페이지(없는 주소)는 읽지 못했습니다. 뉴로클의 화면 세부(혼동 행렬, 기준값 조절, 보고서 내보내기, 라이선스 방식, 화면 언어)는 공개 페이지에 없어 미확인입니다. 소유자가 기준으로 삼는 제품이므로 실제 화면을 아는 사람의 확인이 필요합니다.
- 앞선 조사 `docs/research/industrial-vendors.md`(12월 4일)는 "모델을 어떻게 잘 만드는가"를 다뤘습니다. 이 문서는 구매 여정 전체를 다루며 그 조사의 결론을 반복하지 않습니다.

분류 기호는 다음과 같습니다. **(a)** 없으면 구매자가 탈락시키는 기본 사양, **(b)** 있으나 경쟁사보다 약함, **(c)** 대등, **(d)** 우리가 앞섬. 개발 규모는 **S** 하루, **M** 며칠, **L** 일주일 이상입니다.

## 조사한 제품

| 묶음 | 제품 | 형태 | 이 비교에서의 의미 |
|---|---|---|---|
| 기준 모델 | Neurocle Neuro-T / Neuro-R / Neuro-T Engine | 설치형 학습 GUI + 런타임 라이브러리 + 현장 재학습 모듈 [N1][N2][N8] | 소유자의 기준. 과제 종류와 흐름이 가장 비슷합니다. |
| 대형 비전 업체 | Cognex VisionPro Deep Learning, In-Sight (edge learning) | 설치형 학습 GUI + C/.NET 런타임, 스마트 카메라 [C1][C6] | 평가 통계 화면과 현장 통신의 기준입니다. |
| | Keyence IV4, VS 시리즈 | AI 내장 센서·스마트 카메라 [K1][K3] | 카메라·조명·통신·지원을 한 상자로 파는 방식입니다. |
| | MVTec Deep Learning Tool, HALCON, MERLIC | 학습 도구 + 라이브러리 + 노코드 비전 [M1][M6] | 평가 보고서, 시험판, 판 구성의 기준입니다. |
| | Zebra Aurora Vision Deep Learning | 학습 편집기 + Studio/Library [Z1][Z3] | 검사 영역, 점수 분포 기준값 조절의 기준입니다. |
| 클라우드형 | LandingAI LandingLens (+ LandingEdge) | 웹 학습 + 엣지 실행기 [L2][L13] | 웹 제품의 평가·비교·역할·가격 공개 방식입니다. |
| | Roboflow | 웹 라벨링·학습·배포 [R1] | 라벨링 보조와 공개 가격의 기준입니다. |
| 라벨링 전문 | Superb AI, Datature, V7 Darwin | 라벨링·검수 플랫폼 [U1][T2][V3] | 검수 단계와 일치 점수의 기준입니다. |
| 서비스형 | Averroes, Instrumental, Elementary | 구독형 검사 서비스(일부 하드웨어 포함) [A1][I1][E1] | 대시보드, 추적성, 보안 인증의 기준입니다. |
| 국내 | Saige SAIGE VISION, 라온피플 NAVI AI PRO, 삼성SDS Nexplant Visual Insight | 설치형 학습 + SDK [S1][S2][P1][D1] | 국내 구매자가 나란히 비교할 제품입니다. |
| 국내(미확인) | LG CNS, 두산디지털이노베이션 | — | LG CNS 영문 홈에는 독립 판매하는 비전 검사 제품이 없었습니다 [G1]. 계열사 구축 사례 보도만 확인했습니다 [G2]. 두산디지털이노베이션은 사이트를 읽지 못했습니다. 두 곳 모두 판매 제품 비교 대상으로는 미확인입니다. |

## 구매 여정별 비교

### 1. 첫 실행과 온보딩

| 경쟁 제품이 하는 것 | 우리 현재 | 격차 | 분류 |
|---|---|---|---|
| MERLIC은 45일 무료 시험판 [M7], MVTec Deep Learning Tool은 약 1년 기한의 무료판 [M5], LandingLens는 월 1,000 크레딧 무료 요금제 [L7], Roboflow는 무료 요금제 [R1]를 둡니다. Keyence는 시험기 무료 대여를 내겁니다 [K1][K5]. 뉴로클은 교육 과정(30·45시간 커리큘럼)을 제품으로 둡니다 [N9]. | 로그인하면 `오늘` 화면에서 `샘플로 시작`(부품 사진 24장)으로 세 번 눌러 첫 결과를 봅니다(`web/src/screens/StartScreen.tsx`, `backend/api/v2/sample_project.py`, `docs/rebuild/ux-review-2026-12-09.md`). 설명서 10종이 있으나 저장소 문서이며 화면에서 여는 링크가 없습니다(관리 화면에 서버 버전 한 줄만 있음, `web/src/screens/admin/AdminScreen.tsx`). | 샘플 동선은 대등합니다. 설치 없이 써 보는 길(시험판·체험 서버)과 화면 안 도움말이 없습니다. | 샘플 동선 (c), 시험판 (a·결정), 화면 내 도움말 (b) |

### 2. 자료 가져오기와 정리

| 경쟁 제품이 하는 것 | 우리 현재 | 격차 | 분류 |
|---|---|---|---|
| MVTec DLT는 폴더 이름으로 자동 라벨, COCO·YOLO 가져오기, 임의 글자 태그와 태그 필터, 정규식 필터가 있는 검토 화면을 제공합니다 [M2][M3]. LandingLens는 메타데이터·태그와 분할을 포함한 스냅샷(버전)을 둡니다 [L7][L8]. 뉴로클은 색 태그와 깃발로 사진과 라벨 세트를 나눕니다 [N3]. Saige는 데이터셋과 메타 정보 관리를 내세웁니다 [S1]. Roboflow는 데이터셋 검색과 분석을 전 요금제에 넣습니다 [R1]. | 폴더 업로드(폴더 이름이 이름표), 끊긴 전송 복구, 중복 사진 찾기, LabelMe·COCO·YOLO 가져오기와 내보내기가 있습니다(`web/src/screens/data/UploadPanel.tsx`, `DuplicatePairs.tsx`, `LabelExchange.tsx`, `backend/api/v2/label_export.py`). 박스 편집기의 사진 필터는 `전체`/`미확인만`뿐입니다(`web/src/messages.editor.ts`). 사진 이름 검색, 태그, LOT·카메라 같은 메타데이터 필드와 필터, 이름 붙인 데이터셋 스냅샷은 화면에 없습니다. 학습 때 사진 묶음은 고정되고 다시 평가 기록이 남습니다(`docs/manual/quick-start.md`). | 가져오기 형식은 대등합니다. 수천 장을 다루는 정리 도구(검색·태그·메타데이터·스냅샷)가 약합니다. | 가져오기 (c), 정리 도구 (b) |

### 3. 라벨링 도구와 속도 보조

| 경쟁 제품이 하는 것 | 우리 현재 | 격차 | 분류 |
|---|---|---|---|
| 뉴로클은 네 가지를 내세웁니다: 예시 사진이나 문장으로 일치하는 대상을 모두 표시하는 Prompt Labeler, 누르거나 끈 영역과 비슷한 곳을 찾아 주는 Smart Selector, 몇 장을 라벨하면 나머지를 추천하는 Auto Labeler, 박스를 다각형으로 바꾸는 Shape Converter. "17배 빠름"과 사례(95분→8분)는 마케팅입니다 [N3][N10]. LandingLens는 SAM 2 기반 Smart Labeling과 학습 모델의 Label Assist(일괄 수락)를 문서화했습니다 [L3][L4]. Roboflow는 Label Assist, Smart Select, Box Prompting, Auto Label을 둡니다 [R2]. Datature IntelliBrush는 긍정·부정 점 누르기와 밝기·대비·채도 조절을 지원합니다 [T1]. V7은 Auto-Annotate와 "비슷한 객체 라벨"을 둡니다 [V1][V2]. Aurora는 2장(권장 10장)부터 Auto Label을 씁니다 [Z1]. | 분류 보드, 박스 편집기(회전 박스 포함), 브러시·다각형 마스크 편집기, 되돌리기·다시 실행, 숫자 키 단축키가 있습니다(`web/src/screens/data/`). 점·박스로 마스크를 제안받는 기능(`AssistEditor.tsx`, `backend/api/v2/smartlabel.py`)과 기존 검출 모델의 사전 박스(`web/src/screens/prelabel/`)가 있으나 선택 설치이고 실험용으로 표시합니다(`docs/manual/limits.md`). **배율을 바꾸는 확대·축소는 마스크 편집기에만 있고 박스 편집기에는 없습니다**(`MaskCanvas.tsx`에만 확대·축소·맞춤 단추가 있고 `DetectionEditor.tsx`에는 확대 코드가 없음). 분류 보드와 결과 화면의 `크게 보기`는 창을 키울 뿐 배율을 바꾸지 못합니다(`web/src/components/PhotoLightbox.tsx`). 밝기·대비 조절은 어느 화면에도 없습니다. 문장·예시 기반 일괄 라벨, 비슷한 영역 찾기, 박스→다각형 변환은 없습니다. | 박스 편집기의 확대 부재는 작은 결함 라벨링을 막는 결함입니다. 속도 보조는 종류와 완성도 모두 뒤처집니다. | 확대·밝기 (a), 속도 보조 (b) |

### 4. 라벨 품질 관리와 여러 사람의 검수

| 경쟁 제품이 하는 것 | 우리 현재 | 격차 | 분류 |
|---|---|---|---|
| LandingLens는 과제마다 두세 명이 라벨하고 일치 점수와 기준값으로 거르는 방식, 그리고 클래스 정의를 맞추는 라벨 북을 문서화했습니다 [L5][L6]. 제품 페이지는 잘못 라벨된 사진의 자동 검출도 적습니다(절차는 미확인) [L1]. Datature는 IoU로 묶어 다수결을 내는 합의와 작업 시간 추적을 둡니다 [T2][T3]. V7은 검수 단계에서 반려 사유(최대 9개)와 되돌려 보내기, 클래스별 IoU 합의를 둡니다 [V3][V4]. Roboflow는 검수 모드와 라벨러 통계를 Enterprise에 둡니다 [R1]. | `오늘`의 `이름표 확인`·`제안 확인`·`전문가 확인` 큐, 맡기와 30분 자동 해제, 검사 사진의 `두 사람 확인`(동의·다른 의견·갈린 사진 목록), 학습 뒤 `먼저 확인할 사진` 순위가 있습니다(`web/src/screens/access/TodayQueue.tsx`, `ReviewAssignment.tsx`, `backend/api/v2/review_queue.py`, `label_queue.py`). 불량 정의서와 두 사람 일치 절차는 설명서에만 있습니다(`docs/manual/labelling-guide.md`). 박스·마스크의 IoU 일치 점수, 반려 사유, 라벨러별 작업량·시간 통계, 화면 안의 불량 정의서는 없습니다. | 검사 판정의 이중 확인은 우리가 강합니다. 라벨 단계의 정량 일치와 작업자 통계가 없습니다. | (b) |

### 5. 학습 경험

| 경쟁 제품이 하는 것 | 우리 현재 | 격차 | 분류 |
|---|---|---|---|
| 뉴로클은 Quick Learning, Transfer Learning, Auto Deep Learning, Quantization, Fast Retraining 다섯 모드를 둡니다 [N4]. Aurora 편집기는 학습 중 학습 정확도·검증 정확도·손실 세 곡선을 보여 주고 반복 수·시간·개선 없는 반복·검증 정확도로 멈춥니다 [Z1][Z2]. MVTec DLT는 진행과 성능을 시각화합니다 [M2]. LandingLens는 기본 Fast Training과 Custom Training(에폭, 모델 크기, 변환, 증강)을 나누고 학습 전 비용을 보여 줍니다 [L9][L10]. 라온피플은 5분 안의 자동 하이퍼파라미터 설정과 한 번 누르는 학습을 내세웁니다(마케팅) [P1]. | `학습 시작` 한 단추, 같은 조건의 실측에 근거한 예상 시간과 남은 시간, 단계 목록(준비→학습 회차→검증), 실패 사유와 고치는 길 안내, 중지 확인이 있습니다(`web/src/screens/TrainScreen.tsx`, `messages.trainingState.ts`). 고급에서 모델 선택, 사전 학습, 분할 비율, 종류별 가중치, 타일, 이어 학습, GPU 메모리 사전 점검, 후보 시험(자동 탐색)을 제공합니다(`web/src/screens/train/SettingsView.tsx`, `SearchPanel.tsx`). 학습 중 손실·검증 곡선은 없습니다(그래프 컴포넌트는 `TrendChart.tsx` 하나이며 변화 감지 화면만 씁니다). | 설정 폭과 실패 안내는 대등하거나 낫습니다. 학습 곡선이 없어 "돌아가고 있다"는 확신을 주지 못합니다. | 기능 (c), 진행 시각화 (b) |

### 6. 모델 평가와 설명

| 경쟁 제품이 하는 것 | 우리 현재 | 격차 | 분류 |
|---|---|---|---|
| Cognex는 Green Classify에 재현율·정밀도·F 점수와 칸을 누르면 해당 사진이 열리는 혼동 행렬을, Red Analyze에 점수 분포·ROC·AUC를 보여 주고, 통계는 학습에 쓰지 않은 사진으로만 계산한다고 적습니다 [C3][C4][C5]. Aurora는 점수 분포 위에서 T1·T2 기준값을 직접 끌어 조절하고 모델 보고서를 만듭니다 [Z1]. MVTec DLT는 눌러 보는 혼동 행렬, 열지도, 사진당 추론 시간 추정, 독립 HTML 보고서, 학습 간 비교를 제공합니다 [M2]. LandingLens는 혼동 행렬 칸에서 사진으로 넘어가고, 기준값을 옮기면 임시 보고서를 만들며, 기준 모델과 후보 모델을 설정까지 나란히 비교합니다 [L11][L12]. Roboflow는 시험 사진을 유사도로 펼쳐 F1로 색칠하는 Vector Analysis와 라벨 오류 의심 사진을 검수 작업으로 보내는 기능을 둡니다 [R3]. Datature는 정답과 예측을 나란히 보는 화면과 확신도가 낮은 사진 목록을 둡니다 [T4]. | 검증 사진과 시험 사진을 구별해 표기하고, 놓친 불량을 맨 앞에 두는 결과 요약과 오판정 사진, 혼동 행렬 표(누를 수 없음)를 보여 줍니다(`web/src/components/ScoreBlock.tsx`, `web/src/screens/result/ReviewView.tsx`). 이상 영역은 점수 띠와 기준값 막대, 열지도 겹침이 있고 분할도 기준값 막대가 있습니다(`AnomalyReview.tsx`, `SegmentationReview.tsx`). 분류·검출에는 점수 분포와 기준값 조절 화면이 없습니다. 모델 비교표는 놓친 불량→과검→재검→한 장 처리 시간→크기 순이며 같은 사진 묶음인지 확인합니다(`web/src/screens/train/ComparisonView.tsx`). 결과가 약할 때의 안내와 다음에 라벨할 사진 순위가 있습니다(`web/src/messages.weak.ts`, `backend/api/v2/label_queue.py`). | 숫자의 정직성(분모, 검증/시험 구분)은 우리가 낫습니다. 그래프와 상호작용(분포, 곡선, 누르는 혼동 행렬, 분류·검출의 기준값 미리보기)이 없어 설득력이 떨어집니다. | 정직성 (d), 시각화·상호작용 (b) |

### 7. 작은 결함·낮은 대비와 고해상도

| 경쟁 제품이 하는 것 | 우리 현재 | 격차 | 분류 |
|---|---|---|---|
| 뉴로클은 고해상도 사진을 패치로 나누는 패치 분류 모델을 미세 결함용으로 둡니다 [N5]. Aurora는 Patch Size(보통 96·128)와 Downsample 지침을 문서화했습니다 [Z2]. Cognex의 Feature Size와 전체 시야 표본 추출은 앞선 조사에 정리했습니다(`docs/research/industrial-vendors.md`). LandingLens는 기본 학습이 640×640으로 줄여 작은 대상을 잃을 수 있다고 경고하고 검출 최대 면적(약 1500×1500)을 둡니다 [L9][L10]. Keyence VS는 25메가픽셀 센서와 광학 줌을 내세웁니다 [K3]. Saige와 뉴로클은 화질 개선 모델을 과제로 둡니다 [S1][N5]. | 겹침 타일 학습·판정(고급 옵션), 원본 패치, 화질 개선·사진 복원이 있습니다(`docs/rebuild/tiled-training.md`, `web/src/screens/train/SettingsView.tsx`, `web/src/screens/enhancement/`). 타일은 비공개 데이터 두 종에서 함께 개선되지 않아 자동 선택이 아닙니다. 한 장씩 확인 화면은 긴 변 2048픽셀로 줄인 그림을 확대 없이 보여 줍니다(`web/src/screens/inspection/ReviewMode.tsx`). 촬영 안내서가 해상도 계산을 다룹니다(`docs/manual/capture-guide.md`). | 알고리즘 선택지는 대등합니다. 실측 품질(비공개 데이터 A의 균열 전량 미검)과 사람이 작은 결함을 확인하는 뷰어가 약합니다. | 선택지 (c), 실측 품질 (a·현장 자료), 확인 뷰어 (a) |

### 8. 소량 사진과 양품만으로 학습

| 경쟁 제품이 하는 것 | 우리 현재 | 격차 | 분류 |
|---|---|---|---|
| 양품만으로 학습하는 모드는 뉴로클 [N5], Cognex Red Analyze [C1], Aurora [Z1], Saige [S1], 라온피플 JUPITER [P1]가 모두 둡니다. LandingLens도 이상 탐지 프로젝트 유형을 둡니다 [L2]. Keyence IV4는 한 장 등록으로 안정 검출을 내세우고 [K1], Cognex In-Sight 2800은 다섯 장부터 학습한다는 보도가 있으며(기사 본문은 읽지 못해 미확인) [C9], Elementary는 60초 안에 모델을 만든다고 하고 [E1], Averroes는 불량 종류당 20~40장을 말합니다 [A1]. 라온피플은 10장 시작·100장 권장을 적습니다 [P1]. 모두 조건 없는 마케팅입니다. Cognex는 Green Classify에 소량 표본 학습 모드를 문서화했습니다 [C2]. | 양품 사진으로 이상 영역 찾기(PatchCore)가 있고 기본값은 `검증될 때까지 보류`입니다. 내부 평가에서 양품만 보정하면 불량 480장 중 90장이 합격해 보류를 기본으로 삼았습니다(`docs/STATUS.md`). 자동 합격은 저장 평가의 불량 30장·놓친 불량 0장과 현장 불량 97묶음이 쌓여야 열립니다(`docs/manual/auto-pass.md`). | 기능은 대등합니다. 경쟁사는 "몇 장이면 된다"를 팔고 우리는 "근거가 쌓일 때까지 사람이 본다"를 팝니다. 원칙은 옳지만 시범 첫 주에 제품이 한 일이 보이지 않습니다. 보류 기간에도 "모델 판단대로였다면 재검이 몇 장 줄었는가"를 운영 화면 맨 위에 보여 줘야 합니다. | 기능 (c), 첫 주의 가치 표시 (b) |

### 9. 배포

| 경쟁 제품이 하는 것 | 우리 현재 | 격차 | 분류 |
|---|---|---|---|
| **런타임.** Neuro-R은 C++·C#·Python API와 CPU·GPU·NPU·임베디드 보드를 지원하고 RTX 4090·512×512 기준 분류 1.7ms, 분할 2.3ms, OCR 7.6ms를 적습니다(업체 수치) [N2][N7]. Cognex는 C·.NET 런타임과 TensorRT 변환을 둡니다 [C1][C2]. Saige SDK는 C/C++·C# DLL입니다 [S2]. LandingLens는 Docker 실행기(Jetson·ARM64 포함, 30 FPS 표기)와 LandingEdge를 둡니다 [L13][L14]. 라온피플은 저사양 CPU 1ms 미만을 주장합니다 [P1]. **카메라.** LandingEdge는 GenICam 카메라, 폴더 감시, POST API를 입력으로 받습니다 [L13]. Aurora는 GenICam·GigE Vision을 지원하고 C++·C# 함수를 제공합니다 [Z3][Z4]. Keyence·Cognex는 카메라가 제품이며 In-Sight 2800은 PC 없이 장치에서 처리합니다 [C8]. Elementary는 기존 카메라에 붙는 상품도 둡니다 [E5]. Roboflow는 자체 호스팅 추론 서버와 Jetson 등 장치 배포를 둡니다 [R4]. **PLC.** In-Sight는 EtherNet/IP·PROFINET·SLMP [C6], Keyence IV4는 EtherNet/IP·PROFINET·EtherCAT·OPC UA·MQTT·FTP [K2], MERLIC은 MELSEC·Modbus·MQTT·OPC UA·REST·Siemens S7 플러그인을 기본 제공하고 TCP 소켓·TwinCAT을 추가 패키지로 둡니다 [M8][M9]. LandingEdge는 Rockwell 컨트롤러와 OPC UA [L15], Aurora는 Modbus TCP·OPC UA·PROFINET(Hilscher) [Z3], Roboflow는 MQTT·OPC UA·PLC 트리거를 제조 추가 상품으로 둡니다 [R1][R5]. | **런타임.** 서버 안에서 ONNX Runtime으로 판정하며 GPU가 있으면 CUDA 실행을 씁니다(`backend/engine/inspection_session.py`). TensorRT·OpenVINO 실행은 새 제품 경로에 없습니다. 모델은 ONNX ZIP 패키지로 내려받고 Python 예제가 들어 있습니다(`web/src/screens/result/PackageScreen.tsx`, `backend/api/v2/package_example.py`). 독립 실행 패키지는 합격 후보를 항상 재검으로 보냅니다(`docs/manual/limits.md`). 사진당 처리 시간은 모델 비교표의 `한 장 처리` 칸에만 나옵니다(`web/src/screens/train/ComparisonView.tsx`, `backend/api/v2/training_options.py`). 장치와 사진 크기 조건이 붙지 않고 모델 목록·패키지 화면·보고서에는 없으며, 제품 소개에 쓸 기준 측정값이 없습니다. **카메라.** 직접 수집 코드가 없습니다(GenICam·GigE 관련 코드 0건). 입력은 업로드, 서버 폴더(폴더 검사·실시간 검사), 라인 HTTP API입니다(`web/src/screens/admin/FoldersPanel.tsx`, `backend/api/v2/watch.py`, `line_inference.py`). **PLC.** Python SDK, C++ 예제, .NET 클라이언트(빌드·실행 미확인), Modbus TCP와 OPC UA(익명) 게이트웨이 예제가 있고 모의 장치로만 시험했습니다(`integrations/`, `docs/rebuild/line-gateway.md`, `docs/STATUS.md`). | 라인에 붙이는 구매자에게는 탈락 사유입니다. 카메라 직접 연결, 국내 주력 PLC 프로토콜, 가속 런타임, 처리 시간 숫자가 모두 없습니다. 폴더·HTTP 연동과 요청 키 멱등성은 문서화가 잘 되어 있습니다. | 카메라 (a·하드웨어), PLC (a·하드웨어), 가속·속도 표기 (a), 엣지 장치 (b), 폴더·HTTP 연동 (c) |

### 10. 운영

| 경쟁 제품이 하는 것 | 우리 현재 | 격차 | 분류 |
|---|---|---|---|
| Instrumental은 운영 대시보드, SPC와 SPC 경보, 일련번호 검색과 100% 추적성을 둡니다 [I1][I2]. Elementary는 수율·처리량 추이, 교대·배치별 원인 추적, 이메일·모바일·HMI 경보, 여러 설비의 원격 갱신을 둡니다 [E1][E2][E3]. 뉴로클은 설비에서 검사와 재학습을 함께 돌리는 방식과 중앙 서버 방식, 설비 전체의 학습 상태 중앙 감시를 둡니다 [N6]. Saige는 모델 감시, 자료 수집, 배포·버전 관리를 MLOps로 묶습니다 [S1]. LandingLens는 배포 예측의 맞음·틀림 표시와 사진을 다시 학습 자료로 보내기, 세 가지 역할, Enterprise의 SAML SSO를 둡니다 [L16][L17][L7]. Superb AI는 온프레미스 권한과 감사 로그를 둡니다 [U2]. Averroes는 영역별 읽기·쓰기 역할과 관리자 행위 기록을 둡니다 [A4]. Keyence VS는 운전 중 모은 사진으로 추가 학습하는 절차를 안내합니다 [K4]. | `운영`의 현황(지금 할 일, 운영 모델과 자동 합격 상태, 입력, 오늘 검사, 변화 감지), 검사, 모델(지정 이력·되돌리기·현장에서 배운 것), 기록이 있습니다(`web/src/screens/operation/`, `web/src/screens/field/`). 변화 감지는 7·30일의 판정 비율, 사람이 뒤집은 비율, 입력 밝기·선명도·크기 변화를 봅니다(`backend/api/v2/drift.py`). 알림은 웹훅만 있으며 이메일·메신저는 없습니다(`backend/webhook_transport.py`). 역할은 관리자와 프로젝트의 담당자·라벨러·검사자·보기 전용입니다(`backend/api/v2/access.py`). 결정 기록은 추가만 되고 되돌리기 이력이 남습니다(`backend/api/v2/decision_records.py`). 라인 요청에 부품 번호(`partId`)를 받습니다(`backend/api/v2/line_inference.py`). 불량 종류별 Pareto, 교대·라인 비교, 부품 번호·LOT 검색 화면, SSO는 없습니다. 서버 한 대에 설치 하나만 지원합니다. | 판정 통제와 감사 이력은 우리가 앞섭니다. 품질 관리자가 매일 보는 추이 화면과 알림 채널, 추적 검색이 약합니다. 여러 설비의 중앙 관리는 없습니다. | 통제·이력 (d), 대시보드·알림·추적 검색 (b), SSO (b), 중앙 관리 (b·만들지 않음) |

### 11. 고객과 감사인을 위한 보고서

| 경쟁 제품이 하는 것 | 우리 현재 | 격차 | 분류 |
|---|---|---|---|
| MVTec DLT는 평가 결과를 독립 HTML 한 쪽으로 내보냅니다 [M2]. Aurora는 사용 중인 모델의 보고서를 만듭니다 [Z1]. Averroes는 "종합 보고 기능"을, Instrumental은 일련번호 단위 기록을 내세웁니다 [A3][I1]. 뉴로클의 보고서 기능은 공개 페이지에 없어 미확인입니다. | 모델 평가와 현장 검사의 HTML·XLSX·CSV 보고서를 서버에서 만들며 판정 변경 이력, 영역 검토, 자동 합격 근거 구분(저장 평가 충족, 서면 예외, 기존 허용)을 담습니다. HTML에는 놓친 불량 사진과 인쇄용 서식이 들어갑니다(`backend/api/v2/report_tables.py`, `report_files.py`, `web/src/screens/result/ReportButton.tsx`). 한 쪽 요약, 그래프, 승인 서명란, 고객사 양식, PDF 직접 저장은 없습니다. | 내용의 엄밀함은 앞서고 형식(요약·그래프·서명)이 뒤처집니다. 감사인은 첫 쪽만 봅니다. | 내용 (d), 형식 (b) |

### 12. 설치, 라이선스, 업그레이드, 지원, 문서

| 경쟁 제품이 하는 것 | 우리 현재 | 격차 | 분류 |
|---|---|---|---|
| Cognex는 보안 동글 [C1], MVTec DLT Professional은 일회 구매 영구 라이선스와 2년 업그레이드(2025년 4월 출시) [M4][M5], MERLIC은 평생 라이선스 두 판과 딥러닝 추가 상품 [M7], Saige는 SDK(단일·다중 GPU)와 Developer(Basic·Standard·Professional) 판, Windows 10·11, 최소 RTX 3060, 평일 10~17시 지원을 공개합니다 [S2]. 라온피플은 학습용 최소 RTX 3060 8GB를 적습니다 [P1]. Averroes는 온프레미스·사설 클라우드·카메라 탑재 배포를 선택지로 두고 [A2], Elementary는 SOC 2 Type II와 가동률 99.9%를 [E6], Instrumental은 연간 침투 시험과 강화 SLA를 내겁니다 [I2][I3]. 뉴로클은 파트너 교육과 기술지원을 두며 [N11] 라이선스 방식과 요구 사양은 미확인입니다. | Linux GPU 서버에 저장소를 받아 `deploy/install`로 설치하고 사용자 서비스로 실행합니다. 백업·예약 백업·복구·업그레이드 사전 점검 명령과 설치 점검이 있고 합성 자료로 업그레이드·복원을 검증했습니다(`deploy/`, `docs/deploy.md`, `docs/rebuild/service-readiness-audit-4.md`). 실제 설치 방식 전체(설치 스크립트, 시스템 서비스, 재부팅)의 업그레이드는 수행한 적이 없습니다. 고객용 오프라인 묶음은 라이선스 검토 표시 332건으로 막혀 있습니다(`docs/STATUS.md`). 검출·분할은 관리자가 사전 학습 파일을 직접 받아 해시와 라이선스 검토를 등록해야 쓸 수 있습니다. Windows 서버와 컨테이너 배포본은 없습니다. 지원 시간, 교육, 판 구성은 정해지지 않았습니다. 설명서는 역할별로 잘 나뉘어 있습니다(`docs/manual/`). | 운영 절차의 문서화는 앞서지만 "받아서 설치하면 되는 제품"이 아직 없습니다. 검출·분할을 쓰려면 고객 관리자가 가중치 라이선스를 직접 검토해야 한다는 점은 구매자가 받아들이기 어렵습니다. | 고객용 설치본 (a·결정), 가중치 승인 (a·결정), 지원·교육 (a·결정), 절차 문서 (d) |

### 13. 언어

| 경쟁 제품이 하는 것 | 우리 현재 | 격차 | 분류 |
|---|---|---|---|
| Keyence는 한국어 사이트와 자료를 운영합니다 [K5]. Superb AI는 한국어·영어·일본어 사이트를 둡니다 [U3]. 뉴로클은 영문 사이트와 40개국 진출을 적습니다 [N8]. 각 제품 화면의 지원 언어 목록은 공개 페이지에서 확인하지 못했습니다(미확인). | 화면 문구는 한국어뿐이며 번역 구조가 없습니다(`web/src/messages.ts` 머리말: "i18n 라이브러리는 쓰지 않는다", 문구 파일 합계 약 6,700줄). 조사 처리(`domain/josa`)가 문구에 섞여 있습니다. 서버 문구도 한국어입니다. | 국내 단일 공장에는 문제가 없습니다. 해외 공장이 있는 고객, 외국인 작업자, 해외 고객 감사에는 탈락 사유입니다. | (a·조건부) |

### 14. 가격, 판 구성, 시험판

| 경쟁 제품이 하는 것 | 우리 현재 | 격차 | 분류 |
|---|---|---|---|
| 가격을 공개하는 곳은 클라우드형뿐입니다. Roboflow는 무료, 월 39달러, Enterprise 맞춤 [R1], LandingLens는 무료(월 1,000 크레딧)와 Enterprise [L7]. 설치형(뉴로클, MVTec, Saige)과 서비스형(Averroes, Instrumental, Elementary)은 모두 문의 방식입니다 [N1][M5][S2][A1][I2][E1]. Cognex와 Aurora의 가격 정책은 해당 페이지를 읽지 못해 미확인입니다. 판 구성은 공개합니다: MVTec DLT의 Free·Professional·OEM [M5], Saige의 SDK·Developer 3단계 [S2], Instrumental의 추가 상품별 연간 라이선스 [I2]. | 저장소는 MIT 공개입니다. 판매 단위(서버당, 라인당, 구독), 판 구성, 시험 조건, 유상 지원 범위가 정해져 있지 않습니다. 시범 운영 안내서가 범위와 약속하지 않는 것을 정리합니다(`docs/manual/pilot.md`). | 가격 비공개는 업계 관행이므로 격차가 아닙니다. 팔 단위와 판 구성이 없는 것이 격차입니다. 공개 소프트웨어이므로 설치·검증·지원·교육을 묶은 서비스 상품으로 정의해야 합니다. | (a·결정) |

### 15. 화면 완성도와 체감 품질

경쟁 제품의 화면은 공개 설명서의 설명으로만 판단했습니다(화면 갈무리는 저장소에 넣지 않았습니다).

| 항목 | 경쟁 제품(설명서 기준) | 우리 현재 | 분류 |
|---|---|---|---|
| 그래프 | Aurora: 학습 곡선 세 개, 점수 분포, 끌어서 정하는 기준값 [Z1]. Cognex: 점수 분포, ROC [C4]. Keyence IV4: 운전 화면에 히스토그램·처리 시간·OK/NG 수 [K2]. | 그래프 컴포넌트 하나(`web/src/components/TrendChart.tsx`), 변화 감지 화면에서만 사용. 그래프 라이브러리 의존성 없음(`web/package.json`). 결과는 큰 숫자와 표, 긴 설명 문장으로 구성됩니다. | (b) |
| 사진 뷰어 | Datature: 밝기·대비·채도 조절 [T1]. 산업용 도구 전반에서 확대·이동은 기본입니다. | 크게 보기 창은 좌우 넘김만 있고 배율을 바꾸지 못합니다(`PhotoLightbox.tsx`). 배율 확대는 마스크 편집기에만 있습니다. 좌표·픽셀 값 표시, 미니맵, 밝기 조절 없음. | (a) |
| 정보 밀도 | 설치형 도구는 한 화면에 목록·뷰어·속성 창을 나란히 둡니다(Cognex의 View Browser와 Database Overview [C3]). | 한 번에 한 가지를 보여 주는 여정형 배치입니다. 초보자에게는 낫지만 숙련자가 수백 장을 훑기에는 느립니다. 기존 검토는 "설명을 줄이고 위계를 색·굵기·여백으로"를 권했습니다(`docs/rebuild/ux-review-2026-12-09.md`). | (b) |
| 빈 상태·불러오기·오류 | 공개 자료로 비교할 수 없음(미확인). | 자료 화면에 스켈레톤(`web/src/screens/data/DataSkeleton.tsx`), 공통 상태 문구와 오류 코드별 문장(`web/src/messages.ts`), 부분 실패 복구가 있습니다. 두 폭·두 테마에서 가로 넘침 0건을 확인했습니다(`docs/rebuild/ux-walkthrough-3.md`). | (c) |
| 문구 | — | 격식체로 통일했으나 화면마다 설명 문장이 깁니다. 두 차례 검토가 모두 "겹친 말"을 지적했습니다. | (b) |

## 격차 순위

구매자 영향이 큰 순서입니다. "필요"는 코드 외에 필요한 것입니다.

### (a) 없으면 탈락하는 것

| 순위 | 격차 | 구매자 영향 | 규모 | 필요 |
|---:|---|---|:---:|---|
| a1 | 실제 제품 사진으로 잰 방식별·불량 종류별 미검률과 과검률 (검출·분할 품질 포함) | 모든 구매 검토의 첫 질문입니다. 숫자가 없으면 시범도 어렵습니다. | L | 현장 자료, 소유자 결정(사전 학습 파일 승인) |
| a2 | 박스 편집기·한 장씩 확인·크게 보기의 확대·이동·밝기·대비 | 시연 중 작은 결함을 보여 줄 수 없습니다. 검사 작업자가 매일 쓰는 화면입니다. | M | — |
| a3 | 카메라 직접 수집 (GenICam·GigE Vision) | 라인 설치 견적에서 별도 수집 PC와 프로그램을 요구하게 됩니다. | L | 하드웨어(카메라) |
| a4 | 실물 PLC 시운전과 프로토콜 확장 (MELSEC, EtherNet/IP, 보안 있는 OPC UA) | 설비 업체가 붙일 수 없으면 채택되지 않습니다. | L | 하드웨어(PLC), 현장 |
| a5 | 사진당 처리 시간의 조건 있는 측정·표시와 가속 실행 (TensorRT 또는 OpenVINO) | 사이클 타임은 라인 도입의 합격 조건입니다. | 표시 확장 S~M, 가속 L | GPU가 정상인 시험 서버 |
| a6 | 검사 영역(ROI)과 제외 마스크 | 지그·배경·날짜 인쇄 등을 빼지 못하면 과검출이 늘고 학습 사진이 더 필요합니다. | L | — |
| a7 | 고객용 설치본 (오프라인 묶음 승인, 컨테이너 또는 설치 패키지, 실제 방식의 업그레이드 예행) | 고객 전산 부서가 저장소 체크아웃 설치를 받아들이지 않습니다. | M | 소유자 결정(라이선스 검토 332건, 가중치 이용 조건) |
| a8 | 판매 단위·판 구성·시험 조건·지원 시간·교육 | 견적서를 쓸 수 없습니다. | S(문서) | 소유자 결정 |
| a9 | 영어 화면 (번역 구조 포함) | 해외 공장·외국인 작업자·해외 감사가 있는 고객에 한해 탈락 사유입니다. | L | 소유자 결정(대상 시장) |

### (b) 경쟁사보다 약한 것

| 순위 | 격차 | 구매자 영향 | 규모 | 필요 |
|---:|---|---|:---:|---|
| b1 | 평가 그래프: 점수 분포, 분류·검출의 기준값 미리보기(놓친 불량·과검출·재검 연동), 누르는 혼동 행렬 | 결과를 믿게 만드는 화면입니다. 시연의 중심입니다. | M | — |
| b2 | 라벨링 속도 보조: 비슷한 영역 찾기, 박스→다각형, 몇 장 라벨 뒤 자동 제안의 기본 동선화 | 라벨링 시간이 도입 비용의 대부분입니다. | M~L | 소유자 결정(제안 모델 가중치) |
| b3 | 운영 대시보드: 일별 수율·재검률 추이, 불량 종류 Pareto, 라인·교대 비교, 부품 번호·LOT 검색 | 품질 관리자가 매일 여는 화면입니다. 서비스형 경쟁사의 핵심입니다. | M | — |
| b4 | 보류 기간의 가치 표시: "모델 판단대로였다면" 재검 절감과 놓친 불량 0 유지 일수 | 시범 첫 주에 제품의 효과가 보입니다. | S~M | — |
| b5 | 보고서 형식: 한 쪽 요약, 그래프, 승인 서명란, 인쇄용 PDF | 고객 감사 대응 문서입니다. | S~M | — |
| b6 | 학습 진행 곡선 (손실·검증 지표) | 학습 중 신뢰감을 줍니다. | S~M | — |
| b7 | 화면 내 도움말과 설명서 열람, 처음 사용자 안내 | 교육 비용과 문의를 줄입니다. | S | — |
| b8 | 알림 채널: 이메일 (웹훅 외) | 무인에 가까운 운영의 전제입니다. | S~M | 수신 서버(현장) |
| b9 | 자료 정리: 이름 검색, 태그, 메타데이터(LOT·카메라·촬영일) 필터, 이름 붙인 스냅샷 | 수천 장 규모에서 필요합니다. | M | — |
| b10 | 라벨 품질: IoU 일치 점수, 반려 사유, 라벨러별 통계, 화면 안 불량 정의서 | 여러 사람이 라벨하는 고객에게 필요합니다. | M | — |
| b11 | 독립 실행 런타임: C++·C# 예제의 빌드 검증, 엣지 장치(Jetson 등) 실행 안내 | 설비 업체가 자기 프로그램에 넣을 때 필요합니다. | M~L | 대상 장치 |
| b12 | 위치 맞춤 뒤 검사하는 2단 흐름, 개수·치수 조건 | 부품 위치가 흔들리는 라인에서 필요합니다. | L | — |
| b13 | SSO(사내 계정 연동) | 대기업 전산 보안 심사 항목입니다. | M | 소유자 결정 |
| b14 | 문자 읽기 품질 (내부 평가에서 전량 재검) | 문자 검사가 목적인 고객에 한합니다. | L | 현장 자료 |
| b15 | 정보 밀도와 문구 길이 (숙련자용 촘촘한 목록·뷰어 배치) | 체감 완성도입니다. | M | — |

### (c) 대등한 것

과제 종류의 폭(분류, 검출, 분할, 이상 영역, 문자 읽기, 회전 박스, 원본 패치, 화질 개선은 뉴로클의 11개 모델 구성과 겹칩니다 [N5]), 폴더·LabelMe·COCO·YOLO 가져오기와 내보내기, 고급 학습 설정과 후보 시험, GPU 메모리 사전 점검, 같은 사진 묶음의 모델 비교, 타일 학습 선택지, 프로젝트 역할, 백업과 복구, 샘플로 시작하는 첫 동선, 폴더·HTTP 연동.

### (d) 우리가 앞선 것

| 항목 | 근거 | 경쟁 자료에서 본 수준 |
|---|---|---|
| 자동 합격을 통계 근거로 열고 표본 확인으로 유지 | `backend/api/v2/sequential_gate.py`, `docs/manual/auto-pass.md` | 미검 보증이나 합격 허용 절차를 조건과 함께 공개한 곳은 없었습니다. Aurora의 T1~T2 불확실 구간이 가장 가깝습니다 [Z1]. |
| 운영 모델을 사람이 사유와 함께 지정, 이력과 되돌리기 | `web/src/screens/operation/DesignateDialog.tsx`, `DesignationHistory.tsx` | 뉴로클·Saige는 배포·버전 관리를 말하나 승인 절차는 공개 자료에 없습니다(미확인) [N6][S1]. |
| 추가만 되는 결정 기록, 판정 되돌리기 이력, 처리 불가 사유 | `backend/api/v2/decision_records.py`, `docs/manual/inspector.md` | Instrumental·Elementary가 추적성을 내세우나 판정 변경 이력의 수준은 미확인입니다 [I1][E3]. |
| 요청 키 멱등성, 모델 변경 중 불합격 유지, 이전 모델 요청 거절(409) | `backend/api/v2/line_inference.py`, 감사 4차 | 공개 자료에서 같은 수준의 계약을 찾지 못했습니다. |
| 검증 사진과 시험 사진의 구분 표기, 분모 표기, 다시 평가 기록 | `web/src/screens/result/`, `docs/manual/quick-start.md` | Cognex가 "학습에 쓰지 않은 사진만"을 명시합니다 [C3]. 그 밖은 미확인입니다. |
| 브라우저 기반 다중 사용자, 재검 큐 맡기, 두 사람 확인 | `web/src/screens/access/TodayQueue.tsx` | Saige는 Windows 프로그램이고 [S2] Cognex는 PC에 동글을 꽂는 설치형입니다 [C1]. 조사한 범위에서 웹 기반은 클라우드형뿐이었습니다. |
| 한계와 미검증 항목을 숨기지 않는 설명서, 촬영·이름표 기준 안내 | `docs/manual/limits.md`, `capture-guide.md`, `labelling-guide.md` | 경쟁사 공개 자료는 성과 문장 위주입니다. |
| 공개 소스(MIT)와 표준 ONNX 패키지로 종속이 없음 | `LICENSE`, `backend/api/v2/packages.py` | 경쟁 제품은 전용 형식과 라이선스(동글 등)입니다 [C1]. |

앞선 항목은 모두 "신뢰"에 관한 것입니다. 지금은 긴 문장으로 설명하고 있어 시연에서 전달되지 않습니다. 1차 개발에서 그래프와 한 쪽 요약으로 보이게 만드는 것이 가장 값싼 차별화입니다.

## 개발 계획 제안

원칙은 그대로입니다. 단순한 사용 경험, 전문적인 산업용 화면, 격식체 한국어, 불량은 놓치지 않고 과검출은 감수, 라이선스가 허용하는 공개 소프트웨어의 채택.

**병렬 작업의 공통 규칙.** 각 작업 묶음은 아래에 적은 화면·모듈만 고칩니다. 새 화면 문구는 `web/src/messages.ts`에 넣지 않고 묶음별 새 파일(`web/src/messages.<영역>.ts`)에 두어 충돌을 피합니다. 새 서버 기능은 `backend/api/v2/`에 새 모듈로 만들고 `store.py`와 `routes.py`의 변경은 등록 한 줄로 제한합니다. 응답 모델을 바꾼 묶음은 타입 생성기 두 개를 돌립니다.

### 1차: 첫인상과 탈락 사유 중 코드만으로 닫히는 것

| 묶음 | 내용 | 닫는 격차 | 고치는 곳 | 규모 |
|---|---|---|---|:---:|
| 1-A 사진 뷰어 | 공통 확대·이동(휠, 끌기, 맞춤, 100%), 밝기·대비 조절, 좌표 표시. 박스 편집기, 한 장씩 확인, 크게 보기에 적용. 한 장씩 확인에는 원본 해상도 조각을 내려 주는 경로 추가. | a2 | 새 `web/src/components/ZoomStage.tsx`, `web/src/styles/` 새 파일, `web/src/screens/data/DetectionEditor.tsx`, `useStageSize.ts`, `web/src/screens/inspection/ReviewMode.tsx`, `web/src/components/PhotoLightbox.tsx`, `PhotoView.tsx`, `backend/api/v2/image_cache.py` | M |
| 1-B 평가 그래프 | 점수 분포, 분류·검출의 기준값 미리보기(놓친 불량·과검출·재검 수 연동, 저장은 기존 프로젝트 설정 경로), 칸을 누르면 사진이 열리는 혼동 행렬. 그래프는 기존 방식대로 직접 그리는 SVG 컴포넌트로 추가. | b1 | 새 `web/src/components/ScoreHistogram.tsx` 등, `web/src/components/ScoreBlock.tsx`, `web/src/screens/result/ReviewView.tsx`, `DenseReading.tsx`, `backend/api/v2/evaluation_jobs.py`, `explanations.py` | M |
| 1-C 학습 진행 | 회차별 손실·검증 지표 곡선, 끝난 학습의 곡선 보관. | b6 | `web/src/screens/TrainScreen.tsx`, `web/src/messages.trainingState.ts`, `backend/api/v2/training_history.py`, `backend/engine/`의 학습 기록 부분 | S~M |
| 1-D 처리 시간 | 지금 비교표에만 있는 `한 장 처리` 측정을 장치·사진 크기와 함께 모델에 기록하고 모델 목록과 패키지 화면에 표시. 기준 장치에서 잰 과제별 측정표를 설명서에 추가. | a5(측정·표시) | `backend/api/v2/training_options.py`, `model_manifests.py`, `web/src/screens/train/ModelsPanel.tsx`, `web/src/screens/result/PackageScreen.tsx`, `docs/manual/limits.md` | S~M |
| 1-E 보고서 형식 | 첫 쪽 요약(대상, 기간, 운영 모델, 놓친 불량, 재검률, 자동 합격 근거), 그래프 두 개, 승인 서명란, 인쇄용 PDF 서식. | b5 | `backend/api/v2/report_files.py`, `report_tables.py`, `reports.py`, `web/src/screens/result/ReportButton.tsx` | S~M |
| 1-F 도움말 | 설명서를 서버가 제공하고 머리글에서 화면별 해당 쪽을 엽니다. 처음 로그인한 사용자에게 역할별 세 줄 안내. | b7 | `web/src/components/JourneyHeader.tsx`, 새 `web/src/screens/help/`, `backend/team_server.py`(정적 제공), `docs/manual/` | S |
| 1-G 운영 추이 | 일별 수율·재검률 추이, 불량 종류 Pareto, 보류 기간의 "모델 판단대로였다면" 요약, 부품 번호·사진 이름 검색. | b3, b4 | `web/src/screens/field/DriftScreen.tsx`, `web/src/components/TrendChart.tsx`, `web/src/screens/operation/OperationOverview.tsx`, `web/src/screens/admin/DecisionsPanel.tsx`, `backend/api/v2/drift.py`, `decision_records.py`, `operations_status.py` | M |

1차와 함께 시작할 소유자 결정: a7(오프라인 묶음과 가중치 이용 조건), a8(판매 단위와 지원 범위), a9(영어 화면의 대상 시장). 결정이 늦으면 3차가 끝나도 팔 수 없습니다.

### 2차: 기능 격차

| 묶음 | 내용 | 닫는 격차 | 고치는 곳 | 규모 |
|---|---|---|---|:---:|
| 2-A 검사 영역 | 프로젝트별 검사 영역과 제외 마스크를 그리고 학습·평가·판정·패키지에 같은 영역을 적용. 영역 밖 결함은 판정에서 제외하지 않고 `재검`으로 보내는 선택지를 기본으로 둡니다(놓침 방지). | a6 | 새 `backend/api/v2/inspection_region.py`, `training_preparation.py`, `inspection.py`, `model_manifests.py`(패키지에는 이 기록으로 전달), 새 `web/src/screens/data/RegionSetup.tsx`, `web/src/screens/access/ProjectSettings.tsx` | L |
| 2-B 라벨링 보조 | 누른 영역과 비슷한 곳 찾기, 박스→다각형 변환, 몇 장 확인 뒤 사전 박스·마스크 제안을 기본 동선으로 승격, 제안 일괄 채택. | b2 | `web/src/screens/data/AssistEditor.tsx`, `web/src/screens/prelabel/`, `backend/api/v2/smartlabel.py`, `prelabel.py`, `region_drafts.py` | M~L |
| 2-C 라벨 품질 | 두 사람 라벨의 IoU 일치 점수, 반려 사유, 라벨러별 작업량, 화면 안 불량 정의서(기준 사진 포함). | b10 | `web/src/screens/access/ReviewAssignment.tsx`, `TodayQueue.tsx`, 새 `web/src/screens/access/DefectBook.tsx`, `backend/api/v2/review_queue.py`, `review_claims.py`, `label_queue.py` | M |
| 2-D 자료 정리 | 이름 검색, 태그, 메타데이터(LOT·카메라·촬영일) 필터, 이름 붙인 스냅샷. | b9 | `web/src/screens/data/ClassificationBoard.tsx`, `EditorStrip.tsx`, `DataScreen.tsx`, `backend/api/v2/photo_pages.py`, 새 `backend/api/v2/photo_tags.py`, `import_files.py` | M |
| 2-E 가속 실행 | ONNX Runtime의 TensorRT·OpenVINO 실행 선택, 결과 동등성 검사(불합격이 합격으로 바뀌면 사용 거절), C++·C# 예제 빌드 검증. | a5(가속), b11 | `backend/engine/inspection_session.py`, `backend/api/v2/packages.py`, `package_example.py`, `integrations/cpp/`, `integrations/dotnet/` | L |
| 2-F 알림과 계정 | 이메일 알림, 사내 계정 연동(OIDC). | b8, b13 | `backend/webhook_transport.py`, `backend/api/v2/operations_status.py`, `web/src/screens/admin/WebhookPanel.tsx`, `backend/team_server.py`의 로그인 경로, `web/src/screens/TeamSession.tsx` | M |
| 2-G 영어 화면 (단독) | 문구 파일을 언어별로 나누고 조사 처리를 한국어 쪽에 가둡니다. 서버 문구는 코드로 보내고 화면이 문장을 고릅니다. **모든 문구 파일을 건드리므로 2차의 다른 묶음이 병합된 뒤 혼자 수행합니다.** | a9 | `web/src/messages*.ts` 전부, `web/src/domain/josa`, `backend/api/v2/errors.py` | L |

2-B는 제안 모델 가중치의 이용 조건 결정이, 2-E는 GPU가 정상 동작하는 시험 서버가 필요합니다. `web/src/screens/data/DataScreen.tsx`는 2-D만 고치며, 2-A와 2-C의 새 화면은 프로젝트 설정과 확인 큐에서 엽니다.

### 3차: 하드웨어와 현장이 필요한 것

| 묶음 | 내용 | 닫는 격차 | 고치는 곳 | 규모 |
|---|---|---|---|:---:|
| 3-A 카메라 수집기 | GenICam 카메라에서 사진을 받아 기존 라인 API나 서버 폴더로 넘기는 독립 프로세스. 제품 서버에는 넣지 않습니다. 공개 구현(GenTL 기반 수집 라이브러리)의 채택을 먼저 검토하며 라이선스는 채택 전에 확인합니다. | a3 | 새 `integrations/camera/`, `docs/rebuild/line-gateway.md` | L |
| 3-B PLC 게이트웨이 확장 | MELSEC 계열(MC 프로토콜), EtherNet/IP, 인증·암호화가 있는 OPC UA. 실물 PLC 시운전 기록. | a4 | `integrations/gateway/protocols.py`, `gateway.py`, `integrations/tests/` | L |
| 3-C 2단 흐름 | 위치 맞춤 모델 뒤 검사 모델을 잇는 고정 2단 흐름과 개수·치수 조건. 자유 흐름도 편집기는 만들지 않습니다. | b12 | 새 `backend/api/v2/staged_inspection.py`, `web/src/screens/train/`의 새 화면, `web/src/screens/inspection/StartView.tsx` | L |
| 3-D 현장 성능 근거 | 시범 현장의 독립 불량 사진으로 방식별·불량 종류별 미검률과 재검률을 측정하고, 결과를 제품 소개 한 쪽과 `docs/STATUS.md`에 집계 숫자로만 싣습니다. 공개 데이터 결과표를 함께 둡니다. | a1, b14 | 제품 코드 없음. `docs/`와 서버의 평가 스크립트 | L |
| 3-E 고객용 설치본 | 승인된 오프라인 묶음 또는 컨테이너 이미지, 실제 설치 방식(설치 스크립트·시스템 서비스·재부팅)의 업그레이드와 복원 예행. | a7 | `deploy/`, `docs/deploy.md` | M |

3-A와 3-B는 카메라와 PLC 실물이, 3-D는 현장 자료와 사전 학습 파일 승인이, 3-E는 1차에 시작한 결정이 필요합니다.

### 만들지 않을 것

| 항목 | 이유 |
|---|---|
| 자체 카메라·조명·컨트롤러 | Keyence, Cognex, Elementary의 영역입니다 [K1][C7][E4]. 우리는 소프트웨어와 연결 표준에 집중하고 촬영은 안내서와 협력 업체로 다룹니다. |
| 자유 흐름도와 규칙 도구 수백 종의 노코드 비전 환경 | MERLIC, Aurora Vision Studio가 수십 년 쌓은 범위입니다 [M6][Z3]. 단순한 경험이라는 방향과 맞지 않습니다. 고정 2단 흐름(3-C)으로 충분한 수요를 먼저 확인합니다. |
| GAN 결함 생성 | 뉴로클과 Saige가 기능으로 두지만 효과 숫자는 공개된 적이 없습니다 [N5][S1]. 평가 오염 위험이 있고 현재의 규칙 기반 합성(학습 전용)으로 충분합니다. |
| 무제한 자동 구조 탐색 | 사진이 적을 때 검증 사진에 과적합합니다. 고정 후보 시험을 유지합니다(`docs/research/industrial-vendors.md`의 결론). |
| "양품 몇 장, 몇 초 만에 자동 합격" | 경쟁사의 주장은 조건이 없습니다 [K1][E1]. 불량을 놓치지 않는다는 원칙과 자동 합격 근거를 무너뜨립니다. 대신 보류 기간의 가치 표시(1-G)로 대응합니다. |
| 클라우드 호스팅과 사용량 과금 | 고객 사진을 밖으로 내보내지 않는 것이 자체 호스팅 제품의 판매 이유입니다. LandingLens와 Roboflow의 영역입니다 [L7][R1]. |
| 범용 라벨링 플랫폼 기능 (영상, 점군, 키포인트, 외주 라벨러 정산) | Superb AI, V7, Datature의 영역입니다 [U2][V1][T5]. 제조 검사 라벨링에 필요한 것(2-B, 2-C)만 만듭니다. |
| 여러 공장을 묶는 중앙 MLOps와 자체 SPC·MES | 서버 한 대에 설치 하나라는 결정(12월 11일)과 맞지 않습니다. MES에는 웹훅과 보고서로 넘깁니다. |
| 동글 방식 라이선스 관리 | 공개 저장소와 맞지 않습니다. 설치·검증·지원 서비스로 판매합니다(소유자 결정 a8). |

## 소유자가 정할 것

1. **검출·분할의 사전 학습 파일 승인과 고객 전달 방식.** 미정이면 검출·분할은 계속 시범 범위 밖이고 a1의 숫자를 만들 수 없습니다.
2. **오프라인 묶음의 라이선스 검토 332건.** 누가 언제까지 검토하는지 정해야 3-E를 시작할 수 있습니다.
3. **판매 단위, 판 구성, 시험 조건, 지원 시간과 교육.** 공개 소프트웨어이므로 무엇을 유상으로 파는지 문장으로 정해야 합니다.
4. **영어 화면의 필요 여부와 시기.** 필요하다면 2-G를 2차 끝에 단독으로 넣습니다. 필요 없다면 a9는 내려놓습니다.
5. **카메라와 PLC 시험 장비.** 3-A·3-B의 대상 기종을 정하고 확보해야 합니다. 국내 수요를 볼 때 MELSEC 계열 PLC와 GigE 카메라 한 대씩이 최소입니다.
6. **시범 현장과 독립 불량 사진.** a1은 코드가 아니라 자료의 문제입니다.
7. **뉴로클 화면의 직접 확인.** 공개 자료에 없는 화면 세부(평가 화면, 보고서, 라이선스, 언어)는 제품을 써 본 사람의 확인이 필요합니다. 이 문서의 해당 칸은 미확인입니다.

## 출처

모두 2026년 12월 12일에 읽었습니다. 정확도·속도·배수 표현은 업체 주장입니다.

**Neurocle**
- [N1] https://www.neuro-cle.com/en/product/neuro-t
- [N2] https://www.neuro-cle.com/en/product/neuro-r
- [N3] https://www.neuro-cle.com/en/feature/labeling
- [N4] https://www.neuro-cle.com/en/feature/training
- [N5] https://www.neuro-cle.com/en/feature/models
- [N6] https://www.neuro-cle.com/en/feature/mlops
- [N7] https://www.neuro-cle.com/en/feature/deployment
- [N8] https://www.neuro-cle.com/en/product/neuro-t-engine
- [N9] https://www.neuro-cle.com/en/product/neuro-edu
- [N10] https://builders.intel.com/ecosystem-engagement/solution-hub/edge-ai-catalog/partner-spotlight/neuro-t-neuro-r-151
- [N11] https://www.neuro-cle.com/en/partner/network

**Cognex**
- [C1] https://docs.cognex.com/DEEP-LEARNING_311/WEB/EN/DEEP-LEARNING/Content/deep-learning-Topics/what-is-vpdl/what-is-vpdl.htm
- [C2] https://docs.cognex.com/deep-learning_400/web/EN/deep-learning/Content/Topics/developer/api-changelog.htm
- [C3] https://docs.cognex.com/DEEP-LEARNING_311/WEB/EN/DEEP-LEARNING/Content/deep-learning-Topics/training-green-hd/interpret-results.htm
- [C4] https://docs.cognex.com/DEEP-LEARNING_311/WEB/EN/DEEP-LEARNING/Content/deep-learning-Topics/training-red-hd/interpret-results.htm
- [C5] https://docs.cognex.com/deep-learning_301/web/EN/deep-learning/Content/deep-learning-Topics/guidelines/optimize-results.htm
- [C6] https://docs.cognex.com/isvidi_150/web/EN/Help_ISViDi/Content/Topics/IndustrialCommunications/comms.htm
- [C7] https://control.com/news/high-powered-vision-controller-at-the-edge-of-production/
- [C8] https://control.com/news/cognex-elevates-machine-vision-with-ai-driven-edge-technology-with-in-sight-2800-detector/
- [C9] https://www.automationworld.com/supplier-news/news/22172114/cognex-corporation-cognex-insight-2800-combines-deep-learning-and-traditional-vision-in-an-easytouse-package (검색 결과 요약으로만 확인, 본문 미확인)

**Keyence**
- [K1] https://www.keyence.com/products/vision/vision-sensor/iv4/
- [K2] https://www.keyence.com/products/sensor/vision-sensor/iv4/specs/
- [K3] https://www.keyence.com/products/vision/vision-sys/vs/
- [K4] https://www.keyence.com/support/user/vision/vs/ai_setting/
- [K5] https://www.keyence.co.kr/products/vision/vision-sensor/iv4/

**MVTec**
- [M1] https://www.mvtec.com/products/deep-learning-tool
- [M2] https://www.mvtec.com/products/deep-learning-tool/labeling
- [M3] https://www.mvtec.com/products/deep-learning-tool/release-notes
- [M4] https://www.mvtec.com/application-areas/press-room/press-releases/article/mvtec-expands-deep-learning-portfolio-with-new-versions-of-its-deep-learning-tool
- [M5] https://www.mvtec.com/products/deep-learning-tool/editions-licensing
- [M6] https://www.mvtec.com/products/merlic
- [M7] https://www.mvtec.com/products/merlic/licensing
- [M8] https://www.mvtec.com/doc/merlic/5.8/manual/en-us/Content/RTE_plugins/Standard_plugins/communication_plugins.html
- [M9] https://www.mvtec.com/doc/merlic/26.03/manual/en-us/Content/Additional_plugins/additional_plugins.html

**Zebra Aurora Vision**
- [Z1] https://docs.adaptive-vision.com/deep_learning/user_interface/DeepLearningTraining.html
- [Z2] https://docs.adaptive-vision.com/5.5/studio/machine_vision_guide/DeepLearning.html
- [Z3] https://docs.adaptive-vision.com/5.5/studio/
- [Z4] https://docs.adaptive-vision.com/deep_learning/

**LandingAI**
- [L1] https://landing.ai/landinglens
- [L2] https://landinglens.docs.landing.ai/project-types.md
- [L3] https://landinglens.docs.landing.ai/segmentation.md
- [L4] https://landinglens.docs.landing.ai/label-assist.md
- [L5] https://landinglens.docs.landing.ai/labeling.md
- [L6] https://landinglens.docs.landing.ai/agreement-based-labeling.md
- [L7] https://landinglens.docs.landing.ai/plans.md
- [L8] https://landinglens.docs.landing.ai/splits.md
- [L9] https://landinglens.docs.landing.ai/custom-training.md
- [L10] https://landinglens.docs.landing.ai/train-models.md
- [L11] https://landinglens.docs.landing.ai/performance-report.md
- [L12] https://landinglens.docs.landing.ai/compare-models.md
- [L13] https://landinglens.docs.landing.ai/deployment-options.md
- [L14] https://landinglens.docs.landing.ai/landingedge/landingedge-specifications-sheet.md
- [L15] https://landinglens.docs.landing.ai/landingedge/plc-workflow.md
- [L16] https://landinglens.docs.landing.ai/historical-data.md
- [L17] https://landinglens.docs.landing.ai/members.md

**Roboflow**
- [R1] https://roboflow.com/pricing
- [R2] https://docs.roboflow.com/annotate/ai-labeling
- [R3] https://docs.roboflow.com/train/evaluate-trained-models
- [R4] https://docs.roboflow.com/deploy
- [R5] https://roboflow.com/industries/manufacturing

**Superb AI, Datature, V7**
- [U1] https://superb-ai.com/en/products/platform
- [U2] https://superb-ai.com/en/pricing
- [U3] https://superb-ai.com/en
- [T1] https://developers.datature.io/docs/intellibrush.md
- [T2] https://developers.datature.io/docs/annotation-consensus.md
- [T3] https://developers.datature.io/docs/performance-tracking.md
- [T4] https://developers.datature.io/docs/advanced-evaluation-for-model-performance.md
- [T5] https://datature.io/pricing
- [V1] https://www.v7darwin.com/
- [V2] https://docs.v7labs.com/docs/auto-annotate.md
- [V3] https://docs.v7labs.com/docs/the-review-stage.md
- [V4] https://docs.v7labs.com/docs/the-consensus-stage.md

**Averroes, Instrumental, Elementary**
- [A1] https://averroes.ai/
- [A2] https://averroes.ai/deployment
- [A3] https://averroes.ai/features/ai-defect-detection
- [A4] https://averroes.ai/security-whitepaper
- [I1] https://instrumental.com/product
- [I2] https://instrumental.com/pricing/
- [I3] https://instrumental.com/security
- [E1] https://www.elementaryml.com/
- [E2] https://www.elementaryml.com/product/visionstream
- [E3] https://www.elementaryml.com/product/platform
- [E4] https://www.elementaryml.com/product/machine-vision-system
- [E5] https://www.elementaryml.com/product/visionlink
- [E6] https://www.elementaryml.com/product/security

**국내**
- [S1] https://saige.ai/en/solution/saige-vision/
- [S2] https://ncloud.com/marketplace/SAIGE_VISION
- [P1] https://laonpeople.com/en/navi-ai-pro-2/
- [D1] https://www.samsungsds.com/en/deeplearning/nexplant-visual-insight.html (2020~2021년 무렵의 자료로 보임)
- [G1] https://www.lgcns.com/en/
- [G2] https://www.lg.co.kr/media/release/22536 (검색 결과 요약으로만 확인)

## 수행 기록

시험은 돌리지 않았습니다. 이 작업은 조사와 문서 작성이며 제품 코드, 시험, 생성 파일을 바꾸지 않았습니다. 개발 서버는 쓰지 않았고 시작한 프로세스가 없습니다. 경쟁 제품의 화면 갈무리는 받지도 저장하지도 않았습니다.

## 1차 1-G

**닫은 것 (b3 일부, b4).** `운영` → `현황`에 최근 14일의 수율·재검률·불합격과 보류 기간 대조 한 줄을 보이는 `운영 추이` 칸을 두고, `운영 추이 보기`에서 7일·30일·90일·1년(주 단위)의 화면을 엽니다.

- 다섯 숫자(검사, 수율, 재검률, 불합격, 확인 대기)와 날마다 쌓은 검사 장수, 수율과 재검률 선 그림. 그림은 기존 방식대로 직접 그린 SVG이며 축 이름과 단위, 마우스와 키보드 읽기를 갖췄습니다. 누르거나 `Enter`를 누르면 그날의 결정 기록이 열리고, 같은 숫자를 표로도 봅니다.
- 불량 종류 Pareto(누적 비율 선과 80% 선, 표, 종류별 불합격 기록으로 이동).
- 자동 합격 보류 기간의 모델 판단 대조. 보류 중 운영 모델이 합격으로 판단해 사람에게 보낸 사진을 사람의 확정과 대조하고, 모델 판단대로였다면 놓쳤을 불량을 사진과 함께 먼저 보입니다. 놓친 불량 0 유지 일수는 "마지막으로 놓쳤을 불량이 나온 날" 또는 "보류 중 첫 판단 이후 N일"로 적습니다. 표본 확인 사진은 넣지 않습니다.
- 결정 기록의 부품 번호(앞부분 일치)·사진 이름(부분 일치) 검색. 라인 판정 요청의 부품 번호를 결정 기록에 남기고 표에 `부품 번호` 열을 더했습니다.

b4의 원래 문구인 "재검 절감"은 쓰지 않았습니다. 이 대조는 판정 기록일 뿐 자동 합격 기준을 바꾸지 않으며, 화면은 이 문장을 늘 함께 보입니다. 권유로 읽힐 낱말은 단위 시험이 막습니다.

**구조.** 결정 기록을 쓸 때 한 줄짜리 사실 행과 15분 단위 합계를 함께 갱신합니다(`backend/api/v2/operation_trends.py`). 이전 판의 기록은 요청이 올 때마다 짧은 쓰기 묶음으로 채우며, 채우는 동안 화면은 진행률을 보이고 검색은 잠시 거절합니다. 날짜는 브라우저 시간대의 0시로 나눕니다.

**측정 (개발 서버, 합성 라인 결정 365만 건 = 하루 1만 건 × 1년, `python -m backend.tests.bench_operation_trends`).** 마지막 코드로 잰 값은 다른 작업이 함께 돌아 부하가 27~35일 때입니다. 운영 추이 응답 7일 19 ms, 30일 31 ms, 90일 74 ms, 1년 247 ms. 검색은 부품 번호 정확 13 ms, 부품 번호 앞부분 101 ms, 흔한 사진 이름 14 ms, 불량 종류 36 ms, 보류 중 놓쳤을 불량 37 ms. 기록 한 건 저장은 운영 추이 갱신을 포함해 97 µs. 이전 기록 채우기는 470초 걸렸고, 그동안 라인 결정 한 건이 쓰기를 기다린 시간은 최대 638 ms, 중앙값 73 ms입니다. 같은 측정을 한가할 때(부하 약 6, 합계 표 구조를 바꾸기 전) 하면 운영 추이 7일 7 ms, 30일 12 ms, 90일 30 ms, 1년 107 ms, 저장 29 µs였습니다. 채우기가 쓰기를 쉬지 않고 이어 잡던 처음 구현은 라인 결정 한 건을 4초 넘게 기다리게 해서, 묶음마다 잠시 쉬어 기다리는 쓰기가 먼저 들어가게 고쳤습니다.

**남은 것.**
- 라인·교대 비교(b3): 결정 기록에 교대 정보가 없고 라인 키 기준 비교 화면이 없습니다.
- LOT 검색(b3): 라인 판정이 보내는 부품 번호만 찾습니다. LOT나 다른 메타데이터는 b9와 함께 다룹니다.
- 어디에도 없는 사진 이름의 부분 일치 검색은 365만 건을 모두 훑어 한가할 때 약 0.6초, 부하가 높을 때 약 1.2초 걸립니다.
- 큰 이전 기록을 처음 채우는 동안(위 측정으로 약 8분) 운영 추이와 검색은 기다려야 하고, 라인 결정 한 건이 최대 0.6초가량 늦어질 수 있습니다. 채우기는 운영 추이 화면이나 운영 현황을 열어 둔 동안에만 진행됩니다.
- 운영 현황의 14일 칸은 그 기간의 대조만 보입니다. 그보다 앞에 놓쳤을 불량이 있었는지는 운영 추이 화면에서 기간을 늘려 확인합니다.

## 1차 1-E and 1-F

**1-E 보고서 형식 (b5)** — 이제 닫힌 것:

- 모델 결과 보고서와 현장 검사 보고서의 HTML 첫 쪽이 서명용 요약입니다(`backend/api/v2/report_cover.py`). 대상, 기간, 운영 모델, 판정 기준, 집계 근거와 핵심 수치 네 개를 담습니다. 모델은 놓친 불량, 재검률, 오탈락, 평가 사진을 보이고, 검사는 확인된 미검, 재검률, 오탈락 정정, 확인 없이 자동 합격을 보입니다. 자동 합격 근거는 적용 규칙, 저장 평가, 현장 확인, 보류 사유로 적습니다.
- 그래프 두 개는 서버가 그리는 SVG입니다. 축 이름과 단위가 있고, 막대마다 설명이 붙어 키보드로 닿습니다. 판정 색 외에 무늬가 있어 흑백 인쇄에서도 구분됩니다. 모델은 정답별 판정 구성과 자동 합격 근거의 충족 정도를 그리고, 검사는 자동·현재 판정의 구성과 사람 확인 결과를 그립니다.
- 첫 쪽 아래에 작성·검토·승인 서명란과 문서 번호가 있습니다. 문서 번호는 모든 쪽 아래에도 인쇄됩니다. 서명란 아래에는 자동 합격 허용이 놓침 없음의 보증이 아니라는 문장이 함께 인쇄됩니다.
- A4 인쇄 서식이 있고, 화면의 `인쇄·PDF로 저장` 단추가 같은 HTML을 새 창에서 인쇄 창으로 엽니다. 시험은 첫 쪽이 A4 한 쪽(여백 제외 186 × 271 mm)에 들어가는지 잽니다. XLSX에는 같은 요약이 첫 시트 `요약`으로 들어갑니다.
- 통과를 쉬워 보이게 하지 않는 규칙도 있습니다. 운영 모델이 아니거나 자동 합격이 중지된 검사는 근거가 충족되어도 `보류`로 적습니다. 독립 정답이 없는 현장 검사는 확인된 미검이 사람이 본 사진에서만 셀 수 있음을 첫 쪽에 적습니다.

**1-F 도움말 (b7)** — 이제 닫힌 것:

- 설명서(`docs/manual`)가 웹 빌드에 함께 묶여 서버의 정적 파일로 나갑니다. 인터넷 없이 열리고, 팀 서버의 보안 정책 아래에서도 열립니다. `team_server.py`는 기존 `/assets` 제공으로 충분해 바꾸지 않았습니다.
- 모든 화면의 머리글에 `도움말` 단추가 있습니다. 단추와 F1은 지금 화면을 설명하는 쪽과 절을 새 탭에서 엽니다. 설명서 화면에는 목차, 이 쪽의 절, 인쇄 단추가 있습니다. 쪽 사이 링크, 절 링크, 그림이 모두 열리는지는 단위 시험이 확인합니다.
- 팀 서버에서 처음 로그인한 사용자에게 역할별 세 줄 안내와 설명서 링크가 한 번 보입니다. 역할은 관리자, 프로젝트 담당자, 팀원, 라벨러, 검사 작업자, 열람자, 프로젝트 없음입니다.
- 새 설명서 쪽 「보고서와 서명」이 추가되었습니다.

**남은 것**

- 서버가 PDF 파일을 직접 만들지는 않습니다. PDF는 브라우저의 인쇄 창에서 `PDF로 저장`으로 만듭니다.
- 전자 서명, 서명 후 문서 잠금, 승인 이력 저장은 없습니다. 서명은 인쇄본에 손으로 합니다.
- 보고서 서식(회사 로고, 문서 양식 번호, 서명란 구성)을 고객별로 바꾸는 설정은 없습니다.
- 첫 쪽의 그래프는 한 시점의 구성입니다. 기간별 추이(주간·월간 보고)는 운영 현황 화면에만 있습니다.
- 처음 안내를 닫았는지는 브라우저마다 기억합니다. 다른 컴퓨터에서 처음 로그인하면 한 번 더 보입니다.
- 설명서 검색과 영어판은 없습니다.

## 1차 1-B

**닫힌 것 (b1).** 분류와 불량 위치 검출 모델의 결과 화면에 `판정 기준과 점수 분포` 카드를 두었습니다. 서버의 새 읽기 경로(`GET /api/v2/projects/{id}/models/{model}/evaluation-charts`, `backend/api/v2/evaluation_charts.py`)가 검증 사진의 점수와 0.00~1.00의 0.01 간격 기준값마다 놓친 불량·과검출·재검 수를 제품의 판정 규칙(`verdict.validation_counts`, `detection_validation_policy`)으로 직접 계산해 돌려줍니다. 화면은 그 수를 그대로 쓰며 웹의 같은 규칙 구현이 서버가 만든 고정 자료의 모든 점에서 일치함을 단위 시험이 확인합니다.

- 직접 그리는 SVG 막대그림: 축 이름과 단위(확신도 %, 사진 수 장), 합격·재검·불합격 구역, 자동 합격 보류 중 표시, 저장된 기준과 고른 기준의 선, 끌 수 있는 손잡이, 마우스 설명, 화살표·Home·End·Enter 키로 칸을 옮겨 사진을 여는 키보드 조작. 분류는 정상·불량 판정을 두 줄로, 검출은 사진별 최고 박스 확신도와 `박스 없음` 칸으로 그립니다. 밝은·어두운 화면, 1366·1920 너비에서 확인했습니다.
- 놓친 불량의 비용: 놓친 불량이 있으면 빨간 칸, `불량 N장이 합격 처리됩니다` 경고, 검증 불량 대비 비율과 그 사진 목록이 숫자 바로 아래에 나옵니다. 네 칸(놓친 불량, 과검출, 재검, 자동 합격 양품)과 실제×판정 표의 칸은 모두 눌러 사진을 엽니다.
- 저장: 기존 프로젝트 설정 경로(`PATCH /projects/{id}`의 `reviewThreshold`, If-Match, 담당자 권한)를 그대로 씁니다. **저장된 기준보다 엄격한 쪽으로만 저장할 수 있고**, 합격이 쉬워지거나 놓친 불량이 늘어나는 값은 미리 보기만 합니다. 학습 때 따로 둔 불량 묶음으로 기준을 정한 분류 모델(`passGate`)과 정상 판정을 모두 재검으로 보내는 상태에서는 저장 단추가 없습니다. 확인 창이 바뀌는 장수를 말하고, 기준을 바꾸면 기존 규칙대로 현장 근거가 새 기준으로 다시 쌓일 때까지 자동 합격이 보류됩니다. 이 묶음은 합격을 쉽게 만드는 경로를 더하지 않았습니다.
- 결과 맨 위 혼동 행렬의 칸을 누르면 그 칸의 사진이 열립니다. 평가 행과 행렬 수가 맞지 않으면 사진을 보이지 않습니다.
- 설명서 `docs/manual/quality.md` 5절에 사용법을 적고 그림 `threshold-preview.png`를 추가했으며, 바뀐 `team-result.png`와 `sample-result.png`를 가짜 어댑터로 다시 찍었습니다.

**남은 것.**

- 지금 학습하는 분류 모델은 모두 학습 때 정한 기준(`passGate`)을 쓰므로 결과 화면에서는 미리 보기만 됩니다. 학습 기준 위에 프로젝트의 더 엄격한 기준을 얹어 저장하려면 `classification_gate.py`의 판정 규칙을 바꿔야 하며, 이는 이 묶음의 범위 밖인 소유자 결정입니다.
- 분할·이상 영역·문자 읽기 모델의 점수 분포와 기준 미리 보기, ROC·정밀도-재현율 곡선, 학습 간 그래프 비교, 기준값별 임시 보고서는 만들지 않았습니다.
- 검출의 기준 저장은 서버가 검출기로 검증 사진을 다시 판정하므로 실제 백엔드 브라우저 시험에서는 미리 보기와 저장 막음만 확인했습니다. 저장 경로 자체는 분류와 같은 PATCH이며 분류의 실제 저장으로 확인했습니다.

**검증 (개발 서버).** 순서대로 실행했습니다. 루트 `npm ci` 통과, 두 타입 생성기의 `--check`는 최신이었습니다(`web/src/api/generated.ts`는 이 묶음에서 다시 생성). 백엔드 전체(`scripts/rebuild/run_backend_tests.sh`)의 첫 실행은 6,790 통과, 63 건너뜀, 3 실패였고, 그중 `test_assistant_tool_disclosure.py::test_tool_areas_reach_every_operation_and_reduce_wire_size`는 새 경로의 도우미 설명이 빠진 실제 실패라 고쳤습니다. 고친 뒤 다시 돌린 전체는 6,789 통과, 63 건너뜀, 4 실패(`test_api_v2.py::test_wrong_photo_keeps_its_photo_after_it_is_moved`, `test_api_v2_segmentation.py::test_engine_journey`, `test_quality_real_data.py::test_detection_exports_recall_checkpoint_and_limited_evaluation`, `test_team_operational_storage.py::test_schedule_warning_tracks_changes_while_prediction_continues`)였습니다. 서버 부하가 30~60이던 때이며, 두 실행에서 실패한 시험 6건을 따로 돌리자 모두 통과했습니다. 웹 타입 검사 통과, 린트는 이 묶음의 시험 파일 서식을 고친 뒤 통과, 단위 시험 77파일 633건 통과(새 `thresholdPreview.test.ts` 15건 포함), 가짜 어댑터 종단 204 통과·34 건너뜀(새 `e2e/evaluation-charts.spec.ts` 8건 포함)이었습니다. 실제 백엔드 종단 전체는 49 통과, 4 건너뜀, 4 실패였습니다. 실패 4건(`journey.spec.ts`의 불량 위치 검출·이상 영역 찾기, `lifecycle.spec.ts`, `oriented.spec.ts`)은 모두 CPU 학습이 시험 제한 시간 안에 끝나지 않은 것이며 결과 화면에 닿기 전이었고, 따로 돌리자 4건 모두 통과했습니다. 새 `e2e-http/evaluation-charts.spec.ts` 2건은 전체 실행에서 통과했습니다. 격리된 CPU 팀 서버 종단은 11 통과·2 건너뜀(화면 캡처, CUDA 예행), 도우미 종단은 5 통과였습니다. 단위 시험과 가짜 어댑터 종단은 마지막 커밋(도우미 설명 두 줄과 시험 파일 서식) 전에 돌렸습니다.

## 2차 2-F: 알림과 계정

**닫은 것.**

- **b8 메일 알림.** 운영 알림(검사 입력 중지, 예약 백업 실패·기한 초과, 저장 공간 부족, 운영 모델 지정 해제)과 현장 판정 변화 감지를 메일로도 보냅니다. 보내는 규칙은 웹훅과 같습니다.
  - 같은 상태가 이어지는 동안 한 번만 보냅니다. 실패하면 간격을 늘려 10회까지 다시 보내고, 그 뒤 7일 동안 1시간마다 다시 접수합니다. 관리자는 운영 현황의 `메일 알림 전송 실패`에서 직접 다시 보낼 수 있습니다.
  - 대기열은 웹훅과 따로 두어, 한쪽 수신처가 막혀도 다른 쪽은 계속 갑니다.
  - 중계 서버(SMTP)는 서비스 환경에서만 정하고, 받을 주소는 프로젝트마다 `관리 → 라인 연동 → 메일 알림`에서 정합니다.
  - 암호화 연결에서는 인증서와 호스트 이름을 항상 확인합니다. 암호는 화면·API·로그에 남지 않으며, 전송은 시간 제한이 있는 별도 프로세스에서 합니다.
  - 메일에는 자동 발송 머리글과 전송 번호가 붙고, 운영 현황 화면 주소가 들어갑니다. 판정 결과는 메일로 보내지 않습니다.
- **b13 사내 계정 로그인.** OpenID Connect의 인증 코드 흐름과 PKCE(S256)를 씁니다. ID 토큰의 서명·발급자·대상·유효 시간·nonce를 모두 확인합니다.
  - 신원 제공자는 사람이 누구인지만 정합니다. 역할은 모두비전의 계정과 프로젝트 설정에 그대로 남고, 서버 관리자는 자동으로 생기지 않습니다.
  - 새 사람은 둘 중 하나로 들어옵니다. 기본값은 본인이 비밀번호로 로그인해 계정 메뉴에서 연결하는 방식입니다. 다른 하나는 처음 온 사내 계정을 승인 대기 계정으로 만들고, 관리자가 승인하면 각 프로젝트의 기본 역할을 주는 방식입니다.
  - 비밀번호 계정은 그대로 동작합니다. 사용자 목록에 로그인 방식이 나오고, 관리자와 본인이 연결을 해제할 수 있습니다.
  - 비밀번호가 없는 계정은 로그인 만료 전 사내 계정으로 다시 로그인해 같은 화면으로 돌아옵니다.

**확인한 범위.** 이 서버에서 띄운 시험용 SMTP 수신기(STARTTLS, 인증 포함)와 시험용 OIDC 공급자만으로 시험했습니다.

- 백엔드 단위 시험: 메일 28개, 사내 계정 20개. 변조한 서명·발급자·대상·만료·nonce, 관리자 주장, 남의 키를 거절하는지 확인합니다.
- 가짜 서버 브라우저 시험, 진짜 백엔드 브라우저 시험(STARTTLS로 실제 메일 수신과 머리글 확인), 팀 서버 브라우저 시험.
- 팀 서버 브라우저 시험의 공급자는 팀 서버와 다른 사이트(127.0.0.1)에 두어 SameSite 쿠키가 실제 배치처럼 동작하게 했습니다. 시나리오는 취소, 승인 대기, 승인 뒤 로그인, 연결, 연결 해제입니다.

**남은 것.**

- 실제 사내 메일 중계 서버와 실제 신원 제공자에서는 아직 시험하지 않았습니다. 현장 설치 때 한 번 확인해야 합니다.
- SAML은 지원하지 않습니다(OIDC만 지원).
- 신원 제공자의 그룹·역할 연동, 계정 자동 회수(SCIM)는 일부러 넣지 않았습니다. 신원 제공자에서 계정을 막아도 이미 로그인한 화면은 로그인 유지 시간이 끝날 때까지 남습니다. 퇴사 처리는 모두비전의 `사용 중지`로 합니다.
- 신원 제공자 쪽 로그아웃 연동(RP-initiated, back-channel)이 없습니다.
- 메일은 일반 텍스트 한 가지입니다. 알림 종류별 구독, 문자·메신저 채널, 메일 반송 추적이 없습니다. `전달함`은 중계 서버가 받았다는 뜻이며 받는 사람에게 닿았다는 뜻은 아닙니다.
- ID 토큰 검증은 서버 환경에 PyJWT가 없어 `cryptography`로 직접 구현했습니다(RS·PS·ES 계열). 유지보수되는 JOSE 라이브러리로 바꿀지는 소유자가 정할 일입니다.

## 1차 1-A

사진 뷰어(격차 a2)를 만들었습니다. 박스 편집기, 크게 보기, 한 장씩 확인이 같은 사진 보기(`web/src/components/ZoomStage.tsx`, 계산은 `web/src/domain/zoom.ts`)를 씁니다.

**이제 격차를 닫는 것**

- 확대·이동: 휠(포인터 아래 픽셀 고정), 트랙패드 집기와 두 손가락 터치, `+` `−` 단계, `0` 맞춤, `Shift+0` 원본 픽셀 100%, 최대 3200%. 크게 보기와 한 장씩 확인은 끌어서, 박스 편집기는 스페이스+끌기나 가운데 단추로 옮깁니다(끌기는 박스 그리기로 남김). 사진 보기를 누른 뒤에는 방향키로도 옮기며, 맞춤 상태의 방향키는 지금처럼 사진을 넘깁니다. 키우면 미니맵이 나옵니다.
- 좌표: 도구 막대에 포인터 아래 원본 픽셀 좌표(`X · Y`)와 원본 크기를 보입니다. 사진은 CSS 변환 배율이 아니라 배율 × 원본 크기의 상자로 그리므로 박스·마스크·테두리가 어느 배율에서나 원본 좌표 그대로입니다. 400%·800%에서 그린 박스가 저장 값과 1 px 안에서 같음을 가짜 어댑터와 진짜 백엔드 시험으로 확인했습니다.
- 밝기·대비(25~300%): 화면의 사진에만 CSS 필터로 적용합니다. 저장된 사진, 학습, 판정에는 닿지 않으며(조정 중 서버에 쓰는 요청 0건을 진짜 백엔드 시험으로 확인), 조정한 동안 `보기 조정 중` 표시와 `원래대로`가 늘 보입니다. 화면별로 다음 사진에도 유지되고 새로 고치면 원래대로입니다.
- 원본 해상도: 박스 편집기와 크게 보기는 긴 변 2048의 미리 보기로 열고, 화면 픽셀보다 크게 키우면 원본 해상도(`/photos/{id}/full.jpg`, 바로 보낼 수 있는 JPEG는 바이트 그대로)를 받아 겹칩니다. 한 장씩 확인은 새 경로 `backend/api/v2/photo_tiles.py`가 원본 해상도 조각 피라미드(1024 px 조각, 단계마다 1/2)를 주고 화면에 보이는 조각만 받습니다. 모델 표시(마스크·열지도)는 조각에 함께 그리고, 박스 테두리는 브라우저가 원본 좌표의 벡터로 그려 배율과 상관없이 2 px입니다.
- 20 MP(5472 × 3648) 실측, 개발 서버의 헤드리스 Chromium(소프트웨어 그리기)에서 매 프레임 휠 한 번으로 맞춤↔최대 배율을 오갔을 때 프레임 간격: 박스 편집기 p50 16.7 ms, p95 16.8 ms(79프레임 중 50 ms 초과 1회), 원본 해상도를 띄운 뒤 p95 16.8 ms. 한 장씩 확인 p50 16.7 ms, p95 33.4 ms, 조각을 띄운 뒤 p95 50 ms. 원본 해상도 JPEG(약 4.6 MB) 받기 444 ms.

**남은 것**

- 픽셀 값(RGB) 표시와 채도 조절은 하지 않았습니다.
- 마스크 편집기는 자체 확대(같은 키)를 그대로 쓰며 밝기·대비가 없습니다. 박스 편집기의 `보조 도구` 화면은 이 뷰어를 쓰지 않습니다. 결과 화면과 분류 사진 칸은 `크게 보기`를 열어야 확대됩니다.
- 크게 보기의 이상 영역 열지도·분할 비교 겹침은 미리 보기 해상도입니다(바탕 사진만 원본 해상도로 바뀝니다).
- 박스 편집기는 원본 해상도를 한 장으로 받습니다. 50 MP를 넘는 사진에는 조각 경로가 더 낫습니다.
- 프레임 측정은 GPU가 없는 헤드리스 브라우저 한 대의 값입니다. 현장 노트북·태블릿 실기기, 실제 터치 화면에서는 재지 않았습니다.

## 2차 2-D

b9(자료 정리)를 닫았습니다. `사진과 이름표` 화면 위의 자료 정리 막대에서 사진 이름 검색, 태그(태그 없음 포함), LOT, 카메라, 촬영일 범위, 빠진 촬영 정보, 가져온 묶음, 스냅샷 비교 조건으로 사진을 좁힙니다. 조건은 화면 주소에 남고, 분류 칸과 검출·분할·문자 읽기의 사진 띠 모두에 적용되며, 학습 준비 상태와 학습 자료에는 영향을 주지 않습니다. 조건에 맞는 사진 전체, 고른 사진, 편집 중인 사진 한 장에 태그와 LOT·카메라·촬영 일시를 한 번에 지정하고, CSV(UTF-8·CP949)로 미리 본 뒤 불러옵니다. 스냅샷은 사진 목록·이름표·박스·나눔·태그·촬영 정보를 이름 붙여 남기고, 지금과 비교해 추가·삭제·이름표 변경·정보만 변경 장수를 보이고 그 사진들로 바로 좁히며, 사진 목록 CSV로 내려받습니다. 카메라와 촬영 일시는 가져올 때 EXIF에서 읽고, 사진 이름에서는 아무 값도 짐작하지 않습니다.

- 서버: 새 `backend/api/v2/photo_tags.py`(검색·집계·일괄 지정·CSV·스냅샷, 권한과 도우미 정책 자체 등록). 합성 사진 2만 장에서 이름 검색 0.02초, 태그·LOT·날짜 조합 0.02초, 집계 0.03초, 조건 전체 일괄 지정 0.1초, 스냅샷 만들기 0.16초, 비교 0.07초(개발 서버, 단위 시험 안에서 측정).
- 화면: `DataScreen.tsx`, `ClassificationBoard.tsx`, `EditorStrip.tsx`와 새 `OrganizeBar`, `PhotoInfoDrawer`, `SnapshotPanel`, `InfoCsvPanel`, 문구는 `messages.organize.ts`. 설명서 `docs/manual/data-organize.md`와 그림 네 장.

남은 것:

- 이 기능 이전에 가져온 사진은 EXIF를 다시 읽지 않습니다. `촬영 정보 없음` 조건으로 찾아 지정하거나 CSV로 채워야 합니다.
- 스냅샷은 기록과 비교용이며, 스냅샷으로 되돌리거나 스냅샷을 학습 입력으로 고르는 기능은 없습니다(모델마다 쓴 사진 묶음은 따로 고정됩니다).
- 태그 조건은 화면에서 한 번에 하나만 고릅니다(서버는 여러 태그의 모두 포함 조건을 받습니다). 태그 이름 바꾸기·합치기 화면은 없습니다.
- 가짜 어댑터에는 가져온 묶음이 없어 그 조건은 진짜 백엔드 시험에서만 확인했습니다.

## 2차 2-C

b10의 네 가지를 제품 안에 넣었습니다.

| 격차 | 이제 있는 것 |
|---|---|
| 두 사람 라벨의 IoU 일치 점수 | 사진과 이름표의 `두 사람 확인`은 먼저 표시를 가린 채 다시 표시합니다(검출은 박스, 분할은 영역, 분류·이상 영역은 이름표). 제출하면 서버가 불량 종류마다 점수를 셉니다: 박스는 IoU 0.1 이상인 쌍을 큰 IoU부터 짝지어 짝지은 IoU의 합 ÷ (먼저 수 + 다시 수 − 짝 수), 영역은 픽셀 IoU, 이름표는 같으면 1. 사진 점수는 가장 낮은 종류이고, 기준(기본 50%, 30~95%)보다 낮거나 한쪽에만 있는 불량이 있으면 기준 미달입니다. 점수와 종류별 칩은 확인자가 결정하는 `내가 맡은 확인` 막대에 나오고, 결과 화면에서 두 표시를 점선·실선으로 겹쳐 봅니다. 먼저 사람이 놓친 불량은 따로 경고하고 반려 사유 `불량 누락`을 미리 고릅니다. 독립 표시 없이 동의할 수 없고, 기준 미달에 동의하려면 의견이 필요합니다. |
| 반려 사유 | 일곱 가지(`불량 누락`, `불량이 아닌 곳 표시`, `불량 종류 다름`, `위치·크기 부정확`, `정의서 기준과 다름`, `사진으로 판단 불가`, `기타`) 가운데 하나 이상을 고릅니다. `기타`는 의견이 필요합니다. 반려한 사진은 확인 전 상태로 돌아가 학습에서 빠지고, 라벨러의 `오늘` 목록 맨 앞에 사유와 함께 다시 나옵니다. 다시 확인하면 목록에서 빠집니다. |
| 라벨러별 작업량 | `이름표 품질` → `사람별 작업량`: 확인한 사진, 최근 7·30·90일, 박스 수, 두 번째 확인, 반려함·반려받음, 받은 평균 점수, 마지막 작업. `일치 점수`에는 종류별 평균 점수, 기준 미달, 먼저 놓침·다시 놓침, 반려 사유별 수, 최근 독립 표시가 있습니다. 담당자와 관리자만 봅니다. |
| 화면 안 불량 정의서 | 불량 종류마다 정의, 판정 기준, 불량 예·양품 예·경계 예 사진(구분마다 6장)을 둡니다. 기준 사진은 프로젝트 사진에서 골라 따로 복사해 보관하므로 원본을 지워도 남습니다. 저장할 때마다 판 번호가 오르고 감사 기록에 남으며, 동시에 고치면 늦은 쪽을 거절합니다. 두 사람 확인 화면 옆에 정의서가 펼쳐지고, 결과에는 제출 때의 판이 기록됩니다. |

새 모듈은 `backend/api/v2/label_quality.py`, `backend/api/v2/defect_book.py`, 화면은 `web/src/screens/access/SecondLabel.tsx`, `LabelCanvas.tsx`, `DefectBook.tsx`, `LabelQuality.tsx`, 문구는 `web/src/messages.labelQuality.ts`입니다. 설명서는 [이름표 기준 안내](../manual/labelling-guide.md)의 1·4·6·7절입니다.

남은 것:

- 반려된 사진을 다시 고치는 편집 화면에는 반려 사유와 반려 전 이름표만 나오고, 확인자가 그린 표시는 겹쳐 보이지 않습니다.
- 작업량은 지금 확인 상태인 사진을 마지막으로 확인한 사람 기준이며, 작업 기록(이벤트)을 따로 쌓지 않습니다. 사진마다 걸린 시간은 세지 않습니다.
- 기준 사진은 프로젝트 사진에서만 고릅니다. 다른 파일을 바로 올리지는 못합니다.
- 분할의 먼저 영역은 비교할 때의 마스크입니다. 회전 박스는 감싸는 축 정렬 박스로 비교합니다.
- 카파 같은 우연 보정 지표, 세 사람 이상의 합의(다수결), 라벨러의 첫 표시 전 교육용 맞추기 시험은 없습니다.
- 잘못 라벨된 사진을 모델로 찾는 기능(LandingLens 제품 페이지의 주장)은 이 작업 범위가 아닙니다.

### 2-C 수행 기록

2026-12-12, 개발 서버(CPU, 다른 작업과 함께 써서 부하 평균이 대체로 25~45). 순서대로 돌렸습니다.

| 단계 | 결과 |
|---|---|
| 루트 `npm ci` | 성공 |
| API 형 생성기 두 개 | 성공, 생성 파일 변경 없음 (모델은 앞 커밋에서 이미 다시 생성) |
| 백엔드 전체 (`scripts/rebuild/run_backend_tests.sh`, 8조각) | 6,824 통과, 14 실패, 63 건너뜀 (4,426초). 실패 14건은 모두 학습·엔진·시간 제한 시험입니다. 따로 다시 돌리면 12건이 통과하고, `test_api_v2_detection.py::test_cpu_journey`와 `test_api_v2_segmentation.py::test_engine_journey` 두 건은 CPU 학습이 제한 시간 안에 끝나지 않아(50세대 중 27세대) 다시 실패했습니다. 이름표 품질·정의서·확인 큐 시험은 모두 통과했습니다. |
| 웹 형 검사, 린트 | 통과 |
| 웹 단위 시험 | 624 통과 (처음에는 설명서 인용 1건 실패 → 인용을 고친 뒤 77 파일 624 통과) |
| 가짜 서버 브라우저 | 199 통과, 34 건너뜀(캡처 전용) |
| 진짜 백엔드 브라우저 전체 | 47 통과, 5 실패, 4 건너뜀 (1.4시간). 실패 중 하나는 이 작업의 정의서 시험으로, 편집 중 다시 불러오면 입력이 사라지고 다른 사람의 수정을 덮어쓸 수 있는 결함을 드러냈습니다. 고친 뒤 다시 통과했습니다. 나머지 넷(`apply.spec.ts:128`, `apply.spec.ts:462`, `contracts.spec.ts:29`, `journey.spec.ts:700`)은 다시 돌리면 셋이 통과하고 `journey.spec.ts:700`은 CPU 학습이 210초 안에 끝나지 않아 다시 실패했습니다. |
| 팀 브라우저 | 12 통과, 2 건너뜀 (새 두 사람 확인 시험 포함) |
| 도우미 브라우저 | 5 통과 |

정의서 결함을 고친 뒤에는 웹 형 검사, 린트, 단위 시험(624), 가짜 서버의 이름표 품질·프로젝트 접근 시험(16)과 진짜 백엔드의 정의서 시험을 다시 돌렸습니다. 고친 뒤 전체 묶음을 처음부터 다시 돌리지는 않았습니다.

## 2차 2-E 가속 실행

**닫은 것 (a5 가속, b11 일부)**

- `운영` → `모델` → `검사 실행 가속`에서 ONNX Runtime의 OpenVINO(CPU, FP32)와 TensorRT(검사 전용 GPU, FP16·INT8 끔)를 고릅니다. 적용 전 동등성 확인이 모델의 평가 사진(시험, 없으면 검증)을 기준 실행과 가속 실행으로 번갈아 판정해 비교합니다. 불합격 → 재검·합격, 재검 → 합격, 모델만으로 합격이 된 사진, 허용 오차(0.001 × max(1, |점수|, |기준값|))를 넘어 합격 쪽으로 움직인 불량 점수, 가속 쪽 처리 실패, 가속 실행이 실제로 쓰이지 않은 실행, 평가 사진 90% 미만 판독 가운데 하나라도 있으면 사용을 거절하고 이유를 보입니다. 엄격해진 판정은 보고만 합니다.
- 적용 기록은 그래프 SHA-256, 실행 프로그램 버전, 장치, 판정 기준 요약을 묶고, 검사 세션은 하나라도 달라지거나 가속 실행이 실패하면 그 사진을 기준 실행으로 판정합니다. 적용 기록은 판정 증거의 실행 지문에 들어갑니다.
- 모델 패키지는 서버의 실행 방식과 확인 요약을 기록하고, `predict.py --check`가 받은 컴퓨터에서 같은 규칙으로 확인해 통과한 뒤에만 `--runtime`이 가속 실행을 씁니다.
- C++·C# 라인 예제의 빌드와 동작 확인 스크립트(`scripts/rebuild/verify_examples.py`): 개발 서버에서 C++(`-Werror`) 빌드와 수신기 응답 10가지, .NET 8 Release 빌드와 `Checks` 실행까지 13단계를 모두 통과했습니다.

**측정 (개발 서버, 합성 사진 1280×960, 생성 스크립트 `scripts/rebuild/measure_acceleration.py`)**

| 과제 | 실행 방식 | 비교 사진 | 판정 변화 | 최대 점수 차 | 한 장 처리 중앙값 (기준 → 가속) | 추론 평균 (기준 → 가속) |
|---|---|---|---|---|---|---|
| 양품/불량 분류 | OpenVINO CPU | 13 | 없음 | 0 | 68.9 → 70.9 ms (0.97배) | 27.1 → 28.4 ms |
| 이상 탐지 | OpenVINO CPU | 24 | 없음 | 0.000001 | 509.7 → 416.0 ms (1.23배) | 59.5 → 25.9 ms |

측정 중 서버 부하(load average)는 15~60이었으므로 시간은 참고값입니다. 분류는 한 장 처리의 대부분이 사진 읽기와 전처리라 이득이 없었고, 이상 탐지는 추론이 약 2.3배 빨라졌습니다.

**측정하지 못한 것과 남은 것**

- TensorRT: pip 배포본이 NVIDIA 독점 이용 조건이라 설치하지 않았습니다. `onnxruntime-gpu`(MIT)의 TensorRT 실행 제공자는 라이브러리가 없어 CPU로 조용히 넘어가며, 제품은 이를 `initialisation_failed`/`runtime_not_used`로 거절합니다. 실제 TensorRT 속도와 동등성은 측정하지 못했습니다.
- CUDA 기준 실행: 개발 서버의 GPU 드라이버에서 CUDA 초기화가 실패(오류 804)해 GPU 기준 실행과 TensorRT를 잴 수 없었습니다. 이 상태의 확인도 `runtime_not_used`로 거절되었습니다.
- 검출·분할의 가속 측정, 실제 사진(비공개 데이터 A/B/C)에서의 동등성, ARM·Jetson 장치 실행은 하지 않았습니다. 엣지 장치 안내는 `integrations/README.md`의 원칙 수준입니다.
- 사용한 구성품: onnxruntime-openvino 1.24.1(MIT, OpenVINO Apache-2.0), onnxruntime-gpu 1.32.0(MIT). 둘 다 개발 폴더의 별도 가상 환경에만 설치했고 제품 의존성에는 넣지 않았습니다.

## 1차 1-C and 1-D

2026년 12월 12일. 1차 묶음 1-C(학습 진행, b6)와 1-D(처리 시간, a5의 측정·표시)의 결과입니다.

**1-C 학습 진행 — b6을 닫습니다.**
- 학습 엔진(GetiTune, 원본 패치, RF-DETR)이 회차마다 평균 학습 손실과 그 회차의 검증 점수, 양품/불량 분류에서는 검증 사진의 놓친 불량·과검출 수를 남깁니다(`backend/engine/getitune_fit.py`, `training_status.py`). 서버는 이 기록을 프로젝트 폴더에 학습마다 보관하고 줄이지 않으므로 학습이 끝나거나 실패·중지해도, 서버를 다시 시작해도 남습니다(`backend/api/v2/training_curves.py`, `GET /projects/{id}/trainings/{run}/curves`). 후보 시험은 후보마다 곡선을 하나씩 주고 고른 후보를 표시합니다.
- 학습 화면은 학습 중에 곡선을 몇 초마다 늘리고, 끝난 학습은 `학습 곡선` 칸에서 학습 기록을 골라 다시 봅니다. 모델 목록의 기록 칸에서도 모델마다 엽니다. 그림은 직접 그린 SVG(`web/src/components/CurveChart.tsx`)이며 축 이름·단위, 범례(색과 선·점 모양), 검증으로 보관한 회차 표시, 마우스와 키보드(화살표·Home·End)로 회차 읽기, 같은 값의 표를 갖춥니다. 밝은·어두운 화면, 1366·1920 너비에서 확인했습니다.
- 실제 엔진에서 드러난 사실: 사진이 적으면 GetiTune이 검증 간격을 늘려 몇 회차마다만 검증합니다. 화면은 검증한 회차끼리 잇고 검증한 회차 수를 알립니다. 빠른 분류와 이상 영역(PatchCore)은 회차 없이 한 번에 맞추므로 곡선 대신 그 사실을 말합니다.
- 남은 것: 검증 손실은 GetiTune이 내지 않아 원본 패치 학습에서만 그립니다. 학습 중 곡선을 보고 멈추는 조건(개선 없는 회차 수 등)은 화면에서 고르지 않습니다.

**1-D 처리 시간 — a5의 측정·표시를 닫고, 가속 실행은 남습니다.**
- 학습이 끝나면 서버가 새 모델의 한 장 처리 시간을 바로 잽니다. 판정 경로 전체(사진 해독부터 판정까지)를 검증·시험 사진 최대 30장으로 재어 중앙값·95%·최소·최대와 함께 장치(CPU 이름과 쓸 수 있는 코어 수, 또는 검사 GPU 이름), 실행 방식, 사진 크기(크기가 섞이면 범위), 모델 입력 크기, 측정 때 부하를 모델 폴더에 남깁니다(`backend/api/v2/model_timing.py`). 모델 비교에서 잰 시간도 같은 조건과 함께 돌려주며, 따로 잰 기록이 없을 때만 모델에 남깁니다. 저장된 평가를 다시 쓰는 비교는 시간을 보이지 않습니다.
- 모델 목록의 `한 장 처리` 칸, 모델 기록, 모델 비교, `모델 패키지` 화면이 시간을 늘 장치·사진 크기와 함께 보이고, 작업 권한이 있으면 `다시 측정`합니다. 장치나 사진 크기가 없는 시간은 보이지 않습니다.
- 설명서 `docs/manual/limits.md` 4절에 기준 장치(개발 서버 CPU)에서 잰 과제별 측정표를 넣었습니다(`scripts/rebuild/measure_model_timing.py`). 양품/불량 분류 37.6 ms, 종류 분류 60.9 ms, 검출 37.0 ms, 분할 316.4 ms, 이상 영역 335.1 ms(CPU 학습 기본값)·846.6 ms(GPU 학습 기본값), 사진 1280×960, 중앙값.
- 남은 것: 검사 GPU의 기준 측정(개발 서버의 검사 실행 환경에 GPU 실행이 없고 GPU 드라이버가 맞지 않았습니다), 부하 없는 장치의 측정, TensorRT·OpenVINO 가속 실행(2-E), 라인 사이클 타임 전체(카메라 저장·전송·대기열)의 측정.

## w1b-layout

작업 화면 배치(처음 쓰는 고객 엔지니어 점검 6번 줄)와 1-A 사진 뷰어의 남은 것 가운데 픽셀 값, 크게 보기의 겹침 해상도, 단축키 목록을 닫았습니다.

**재현 (변경 전, 진짜 백엔드, 개발 서버의 헤드리스 Chromium)**

- 1920×1080: 사진 화면·박스 편집기·한 장씩 확인 모두 본문 폭 1,180 px(화면의 61%). 한 장씩 확인의 사진 칸 788×720 px.
- 1366×768: 박스 편집기의 사진은 y≈380 px부터 시작하고 `이전 사진`·`다음 사진` 줄은 화면 아래에 있었습니다. 한 장씩 확인의 사진 칸(y=259, 높이 538)은 아래 29 px가 화면 밖이었습니다.
- 분류 사진 칸은 85 px 고정이었습니다.

**변경 후 (같은 조건, 진짜 백엔드 시험 `web/e2e-http/work-layout.spec.ts`의 화면에서 잰 값)**

| 화면 | 1920×1080 | 1366×768 |
|---|---|---|
| 본문 폭 | 화면 폭 전체(1,180 px 제한 없음) | 화면 폭 전체 |
| 박스 편집기 사진 칸 | 약 1,314×707 px (예전 상한 620 px) | 약 800×396 px, 이전·다음과 `다음: 학습`이 한 화면 |
| 마스크 편집기 사진 칸 | 약 1,314×644 px | 약 800×322 px, 이전·다음과 `다음: 학습`이 한 화면 |
| 한 장씩 확인 사진 칸 | 약 1,506×778 px (예전 788×720) | 약 952×466 px, 화면 안(예전 538 px 중 29 px가 화면 밖) |

1366×768의 마스크 편집기는 도구 막대가 두 줄이라 사진 칸이 예전(430 px, 이전·다음은 화면 밖)보다 낮습니다. 사진과 이동 단추를 한 화면에 두는 쪽을 택했습니다. 가짜 어댑터처럼 오른쪽 도우미 창(약 390 px)을 연 화면에서는 본문이 남은 폭을 다 쓰며, 1366×768에서 박스 편집기 사진 칸은 약 300 px입니다.

**이제 격차를 닫는 것**

- 넓은 화면: 사진 화면, 박스·마스크 편집기, 한 장씩 확인은 본문 폭 제한(1,180 px)을 풀어 화면 폭을 씁니다(`web/src/styles/workscreen.css`, `main:has(...)`). 편집기와 한 장씩 확인은 화면에 남은 높이를 채웁니다(`web/src/screens/data/useFitHeight.ts`가 화면 높이 − 칸 위치 − 아래 막대 자리를 `--fit-h`로 줌). 편집기의 첫 줄에 `사진 더 넣기`·`보조 도구`·`이전 사진`·`다음 사진`이 함께 놓이고, 사진 띠와 오른쪽 막대는 그 안에서 스크롤합니다. 한 장씩 확인의 `이전`·`다음`(`[` `]`)은 머리 줄로 옮겼습니다.
- 사진 크기: 분류 사진 화면 제목 오른쪽의 `사진 크기`(`작게` 84 px, `보통` 128 px, `크게` 192 px 이상, 화살표 키로 고름)를 브라우저에 기억합니다.
- 픽셀 값: 도구 막대의 좌표 옆에 포인터 아래 원본 픽셀 값(`R G B`, 회색 사진은 `값 N`)을 보입니다. 화면의 줄인 JPEG가 아니라 새 경로 `backend/api/v2/photo_pixels.py`가 주는 원본(EXIF 방향 적용)의 무손실 PNG 블록(256×256)에서 읽으므로 배율과 밝기·대비에 상관없이 저장된 값입니다. 블록은 한 번 받아 브라우저에 둡니다. 프로젝트 사진, 한 장씩 확인의 검사 입력(겹침 그림이 아닌 원본) 모두 됩니다.
- 크게 보기의 겹침 해상도: 이상 영역 열지도는 긴 변 2,560 px로 줄여(최근접 표본) 보내므로 20 MP 사진에서는 한두 픽셀짜리 기준 초과 자리가 사라질 수 있습니다. 새 경로 `backend/api/v2/anomaly_flagged.py`가 저장된 점수 지도(원본 해상도)에서 기준 이상 영역의 경계를 원본 해상도 그대로 두 색 PNG(20 MP에서 한 점이면 수 KB)로 주고, 크게 보기가 열지도 위에 겹칩니다. 200% 이상에서는 열지도·마스크 겹침을 흐리게 번지지 않고 원본 픽셀 칸 그대로 그립니다(`image-rendering: pixelated`).
- 단축키 목록: 모든 작업 화면(사진 화면, 크게 보기, 박스·마스크 편집기, 한 장씩 확인, 그 밖에 편집기 도움말을 쓰는 화면)에서 `?`나 머리글의 `단축키`가 `이 화면`·`사진 보기`·`모든 작업 화면` 세 묶음의 목록을 엽니다(`web/src/components/ShortcutSheet.tsx`). 이전·다음은 모든 화면에서 `[` `]`(한 장씩 확인에 추가), 맞춤 `0`, 100% `Shift+0`입니다. 목록이 열린 동안 키는 아래 화면에 닿지 않습니다.

**남은 것**

- 분할 결과의 예측 마스크 겹침은 여전히 긴 변 2,560 px로 줄인 그림입니다. 원본 좌표의 벡터 상자(찾은·놓친·틀린 영역)는 그대로 원본 해상도입니다. 예측 마스크를 원본 해상도로 저장하려면 평가 엔진(`backend/engine/segmentation_runtime.py`)을 바꿔야 해서 이번 범위에서 뺐습니다.
- 마스크 편집기는 자체 확대를 쓰며 픽셀 값을 보이지 않습니다. 박스 편집기의 `보조 도구` 화면도 이 뷰어가 아닙니다.
- 채도 조절은 하지 않았습니다.
- 가로 1,060 px 이하 화면은 기존 좁은 배치(편집 막대가 사진 아래)를 그대로 씁니다. 현장 노트북·모니터 실기기에서는 재지 않았습니다.

**확인한 것 (개발 서버, 차례로 실행)**

- 백엔드 전체: 6,923 통과, 63 건너뜀, 16 실패. 이 중 10개(`test_project_roles.py::test_schema_project_denials`의 새 픽셀 경로 두 개 × 역할 다섯)는 시험 자료에 경로 인자 `bx`·`by`가 없어서였고 고쳤습니다. 고친 뒤 `test_project_roles.py`와 나머지 실패 6개만 다시 돌려 864 통과, 1 실패(`test_automatic_training.py::test_segmentation_compares_real_masks_with_training_only_paste`, 탐색 작업이 기한 안에 끝나지 않음). 처음 실패한 나머지 5개(`test_quality_real_data.py::test_detection_exports_recall_checkpoint_and_limited_evaluation`, `test_runtime_deadline_identity.py::test_unavailable_original_command_cannot_enroll_observed_child`, `test_team_operational_storage.py::test_schedule_warning_tracks_changes_while_prediction_continues`, `test_training_cancel_before_launch.py::test_durable_cancel_between_read_and_begin_attempt[legacy]`·`[v2]`)는 다시 돌리면 통과했습니다(서버 부하 중 시간 제한). 위 분할 시험은 기준 커밋에서 따로 돌려 보지 않았습니다.
- 웹: 형 검사 통과, 단위 시험 713/713. lint는 ESLint 통과, Prettier만 이 작업이 건드리지 않은 `web/e2e-team/sso.spec.ts` 한 파일에서 실패.
- 가짜 서버 브라우저: 239 통과, 39 건너뜀, 1 실패(`e2e/viewer.spec.ts` "한 장씩 확인 › 검사 사진을 확대·이동하고, 찾은 박스 테두리는 배율과 무관하게 같은 굵기로 원본 좌표에 그린다" — 사진이 화면보다 좁을 때 가로 가운데 맞춤 때문에 휠 기준점이 가로로 움직임). 시험의 휠 기준점을 가로 가운데로 옮긴 뒤 `viewer`·`work-layout` 17/17 통과.
- 진짜 백엔드 브라우저 전체: 51 통과, 4 건너뜀, 10 실패 — `evaluation-figures.spec.ts` 8개와 `journey.spec.ts`의 "불량 위치 검출…", "이상 영역 찾기…"(학습이 결과 화면에 닿기 전 시간 초과). `journey` 두 시험은 따로 돌려 통과(크게 보기 경계 그림 64×64 확인 포함). `evaluation-figures`는 첫 화면의 `최근 프로젝트`(`.recent-open`)를 찾지 못해 실패했으며, 이 브랜치에서 `evaluation-figures`+`work-layout`을 세 번 돌려 5 실패, 0 실패(12 통과), 단독으로 10/10 통과, 기준 커밋에서 10/10 통과였습니다. 모든 최근 프로젝트가 위 `확인할 것` 묶음에 들어가면 최근 목록이 비는 첫 화면 동작(이 작업이 건드리지 않음)과 앞 시험이 만든 프로젝트 상태에 따라 갈리는 것으로 보이나 원인은 확정하지 못했습니다.
- 팀 브라우저(`scripts/team-e2e.sh`): 17 통과, 2 건너뜀. 도우미 브라우저: 5 통과.
- 형 생성기: 백엔드 `--check` 최신, 웹 `generated.ts`는 새 GET 경로 세 개로 다시 만듦.
- 공유 파일은 최소로만 고쳤습니다: `App.tsx`, `DataScreen.tsx`(두 줄, 배치만; `ClassificationBoard.tsx`는 건드리지 않음), `ZoomStage.tsx`, `PhotoLightbox.tsx`, `AnomalyReview.tsx`, `KeyHelp.tsx`, `DetectionEditor.tsx`, `SegmentationEditor.tsx`, `ReviewMode.tsx`, `zoom.css`, `backend/api/v2/__init__.py`(등록 두 줄), `backend/tests/test_project_roles.py`(경로 인자 값), `web/e2e/viewer.spec.ts`, `web/e2e/manual-capture.spec.ts`, `web/e2e-http/journey.spec.ts`, `web/src/api/generated.ts`(생성).
- 확인하지 못한 것: 실제 현장 모니터·노트북, 1,060 px 이하 폭, 20 MP 실제 사진에서의 경계 그림(시험은 64×64 점수 지도).

## w2-assist

2차 2-B 라벨링 보조와, 마스크 편집기·`보조 도구`의 공용 사진 보기(fresh-eyes 2번의 남은 부분)를 만들었습니다.

**이제 격차를 닫는 것**

- 공용 사진 보기: 마스크 편집기와 `보조 도구`가 박스 편집기와 같은 `ZoomStage`를 씁니다(확대·이동·`밝기·대비`·좌표·원본 해상도, 같은 키). 칠하는 캔버스는 원본 크기이고 사진 상자는 배율 × 원본 크기이므로 800%에서 그린 사각형이 원본 픽셀에 1 px 안으로 칠해지고 맞춤으로 돌아와도 같은 픽셀임을 가짜 어댑터 시험으로 확인했습니다. 칠하는 도구일 때는 스페이스+끌기·가운데 단추·`화면 이동` 도구로 옮기며 칠하지 않습니다. `밝기·대비`는 사진에만 걸리고 칠한 색에는 걸리지 않습니다. `보조 도구`를 열고 닫아도 보던 배율과 자리가 이어집니다(`ZoomStage`의 `rememberKey`).
- 비슷한 곳 찾기: 고른 박스(검출)나 누른 칠한 영역(분할)과 같은 모양을 이 사진 또는 다음 10장에서 찾아 초안으로 둡니다. OpenCV 정규화 상호 상관(여러 배율, 90° 회전 선택, 겹침 제거)이며 모델 파일이 없습니다(`backend/engine/similar_regions.py`).
- 박스→영역: 결함을 감싼 박스에서 테두리 다각형 초안을 만듭니다. 관리자가 설치한 SAM 2.1 Hiera Tiny(Apache-2.0, `deploy/install-smartlabel`)가 있으면 그것, 없으면 OpenCV GrabCut입니다. 제품은 가중치를 포함하거나 내려받지 않습니다. 화면의 `찾을 범위`에 엔진과 사용권이 보입니다.
- 확인한 사진으로 만든 초안을 기본 동선으로: 확인한 사진이 3장 이상이면 최근 12장에서 한 장씩 빼고 나머지 라벨로 초안을 만들어 맞는지 시험하고, 초안 정밀도 50% 이상·라벨 재현율 30% 이상일 때만 켭니다. 켜지면 라벨이 없는 확인 전 사진을 열 때 그 사진과 다음 10장의 초안을 자동으로 만들며 시험 결과 숫자를 그대로 보입니다. 확인한 사진이 두 배가 되거나 종류가 바뀌면 다시 시험합니다.
- 일괄 채택: 사진마다 `A`·`Shift+A`·`X`와 초안별 `채택`·`제외`, 여러 사진은 `초안 한꺼번에 확인`(사진별·초안별 선택, 리비전 충돌은 처리하지 않고 알림).
- 정책: 초안은 별도 저장소(`label-drafts.sqlite`)에 두며 이름표가 아닙니다. 채택해도 사진은 확인 전 상태로 남고 `labelDrafts` 기록을 남깁니다. 학습에는 사람이 사진 전체를 보고 확인한 사진만 쓰입니다.
- 새 API는 `backend/api/v2/label_drafts.py` 한 모듈이며 등록은 `__init__.py` 한 줄입니다. 모든 경로는 권한표와 도우미 제외 목록에 이유와 함께 들어갑니다.

**측정**

라벨링 시간: 개발 서버의 실제 백엔드에서 사진 30장을 방법마다 새 프로젝트로 끝까지 라벨링하고 확인했습니다. 사람 대신 Playwright가 누르므로 사람이 하는 동작 수와 기계를 기다린 시간을 따로 셌고, 사람 시간은 KLM 상수(끌기 2.4초, 누르기 1.3초, 키 0.28초, 판단 1.35초)로 어림했습니다(`web/e2e-http/label-timing.spec.ts`). 사진은 합성입니다. 패드는 사진마다 같은 패드 4개(모두 120개), 영역은 사진마다 크기와 자리가 다른 타원 하나입니다. SAM은 CPU입니다. 기준은 `2962bbb9`입니다.

| 방법 | 기준 커밋: 동작(끌기/누르기/키) · 기계 대기 · 어림 합계 | 이 작업 뒤 | 품질 |
|---|---|---|---|
| 패드, 손으로 박스 | 120/30/0 · 116 s · 605 s (20.2 s/장) | 120/30/0 · 123 s · 612 s | 120/120, 잘못된 박스 0 |
| 패드, 보조 도구(SAM 박스) | 120/210/30 · 113 s · 844 s | 120/210/30 · 125 s · 856 s | 120/120 |
| 패드, 비슷한 곳 + 한꺼번에 확인 | 없음 | 3/42/36 · 16 s · 250 s (8.3 s/장) | 120/120, 잘못된 박스 0 |
| 패드, 확인한 사진으로 만든 초안 | 없음 | 12/30/54 · 35 s · 280 s (9.3 s/장, 27장에 초안) | 120/120 |
| 영역, 손으로 다각형 12점 | 0/389/91 · 8 s · 580 s (19.3 s/장) | 0/389/91 · 17 s · 589 s | 평균 IoU 0.961 |
| 영역, 보조 도구(SAM 박스) | 30/149/0 · 77 s · 383 s | 30/149/0 · 105 s · 411 s | 0.956 |
| 영역, 박스를 영역으로(SAM) | 없음 | 30/29/91 · 96 s · 272 s (9.1 s/장) | 0.951 |

같은 방법의 동작 수와 품질은 기준 커밋과 같습니다. 기계 대기는 이 작업 뒤가 8~37% 길었으며, 부하가 20~40인 공유 서버에서 따로 잰 값이라 원인을 나누지 않았습니다. 합성 패드는 비슷한 곳 찾기에 가장 유리한 경우입니다.

실제 사진(비공개 자료는 집계만):

- 비슷한 곳 찾기, 비공개 데이터 B의 결함: 같은 사진 안 재현율 0~1%, 다른 사진 30장에서 3~6%, 사진당 잘못된 초안 59~106개(CPU 약 1.4초/장). SAM 특징 원형 비교도 재현율 1~3%였습니다. 그래서 화면과 설명서에 "같은 모양이 반복되는 대상에 맞음"과 이 숫자를 적었고, 확인한 사진으로 만든 초안의 시험 기준(재현율 30%)에 못 미쳐 이런 자료에서는 자동 초안이 켜지지 않습니다.
- 박스→영역, 비공개 데이터 A의 실제 결함 테두리 60개(점 9개 이상의 다각형, 박스에 4 px 여백): IoU 평균 SAM 2.1 0.444(0.5 이상 25개, 0.7 이상 8개), GrabCut 0.295(0.5 이상 4개), 박스 그대로 0.238. 처리 시간 SAM 1.4초/박스(CPU, 첫 인코딩 포함), GrabCut 0.01초.

**검증**

진짜 백엔드 시험(`web/e2e-http/label-drafts.spec.ts`)이 GrabCut과 SAM 두 환경에서 통과했고, 기존 보조 도구 시험(공용 사진 보기 안)이 SAM으로 박스·점 모두 10/10이었습니다. 1366×768과 1920×1080, 밝은·어두운 화면에서 초안이 있는 검출 편집기, `찾을 범위`, `초안 한꺼번에 확인`, 400%로 키우고 밝기를 올린 마스크 편집기의 영역 초안, 공용 사진 보기 안의 보조 도구를 진짜 백엔드로 찍어 확인했습니다(저장소 밖).

**남은 것**

- 모양이 제각각인 결함의 초안은 학습한 모델의 `사전 박스`에 맡깁니다. 학습 없이 실제 결함을 찾는 방법은 이번 측정에서 쓸 만하지 않았습니다. 사전 박스(`screens/prelabel/`)는 바꾸지 않았습니다.
- 마스크 초안의 사전 박스(학습한 분할 모델의 영역 제안)는 없습니다.
- `초안 한꺼번에 확인`의 사진 칸은 초안만 그리고 이미 있는 라벨은 그리지 않습니다.
- 진행 중인 초안 작업과 시험 결과는 서버 메모리에 있어 다시 시작하면 사라집니다(만든 초안은 남음).
- 사진을 넘기면 마스크 편집기의 도구가 브러시로 돌아갑니다(기준 커밋과 같음). 보조 도구는 채택한 박스를 저장하는 동안 새 박스를 말없이 받지 않습니다(기준 커밋과 같음).
- 사람의 실제 시간은 재지 않았습니다. 위 시간은 스크립트 동작 수와 KLM 어림입니다.

## w2-region

2차 2-A, 검사 영역과 제외 영역(격차 a6)을 만들었습니다. 담당자는 `프로젝트 설정` → `검사 영역`(`/p/{id}/settings/region`)에서 공통 사진 뷰어(`ZoomStage`) 위에 영역을 그립니다.

**변경 전 상태.** 변경 전 코드(`main`)에는 영역을 저장할 곳도, 사진을 가릴 경로도 없었습니다. 학습, 평가, 검사, 라인 판정, 모델 묶음 모두 사진 전체를 모델에 넣었습니다. 지그나 날짜 인쇄 자리에서 나온 불량 후보는 불합격이 되었고, 그 자리를 빼려면 사진을 미리 잘라 다시 올려야 했습니다. 변경 전 백엔드를 따로 띄워 확인하지는 않았고, 코드로 확인했습니다.

**이제 격차를 닫는 것**

- **그리기.** 검사 영역(모델이 판정할 곳)과 제외 영역(그 안에서 뺄 곳)을 그립니다.
  - 사각형 또는 다각형(3~64점)이며, 각각 16곳까지 그릴 수 있습니다.
  - 좌표는 EXIF 방향을 적용한 사진 크기에 대한 0~1 비율로 저장합니다. 해상도가 다른 사진에도 같은 자리에 적용됩니다.
  - 선택 도구로 옮기거나 꼭짓점을 고치고, `Delete`로 지웁니다. 다각형은 `Enter`로 닫고 `Backspace`로 마지막 점을 지우며 `Esc`로 취소합니다.
  - 확대·이동, 밝기·대비는 공통 뷰어를 그대로 씁니다. 사진을 넘기며 영역이 맞는지 확인할 수 있습니다.
- **처리는 두 가지입니다.**
  - `재검으로 보냄`(기본): 모델은 사진 전체를 봅니다. 결정에 쓰인 불량 후보(판정 기준 이상)가 모두 영역 밖에 있으면 NG를 REVIEW로 바꿉니다(이유 `outside_inspection_region`). 영역 밖이라는 이유로 합격이 되는 경로는 없습니다. 일부라도 영역에 걸친 후보는 안으로 봅니다.
  - `가리고 검사하지 않음`: 학습·평가·검사·라인 판정·모델 묶음 모두 모델에 넣기 전에 그 자리를 RGB(128, 128, 128)로 칠합니다. 서면 사유가 필수이고, 저장할 때 확인 창을 한 번 더 띄웁니다. 검출 박스, 이상 영역 표시, 분할 마스크 같은 불량 표시가 가린 곳에 닿으면 저장과 학습을 거절합니다(409 `labels_in_masked_area`, 해당 사진 목록 포함).
  - 재검 제외가 가림 제외보다 앞섭니다. 계산은 서버와 모델 묶음이 함께 쓰는 `backend/api/v2/region_geometry.py`(numpy·Pillow만 사용) 한 곳에 있습니다.
- **판과 운영 모델.**
  - 영역은 판 번호와 변경 이력(최대 100개: 시각, 사람, 내용, 그때의 운영 모델, 메모)을 가집니다. 다른 사람이 먼저 바꿨으면 409 `region_changed`로 덮어쓰지 않습니다.
  - 학습과 다시 평가의 기록(manifest)에는 쓴 영역이 남습니다. 운영 모델 지정 기록에도 그때의 판과 digest가 남습니다.
  - 지정 뒤 영역을 바꾸면 운영 모델이 그 영역으로 평가되었는지 확인합니다. 평가된 digest는 학습 기록과 다시 평가 기록에서 모읍니다. 평가되지 않았으면 자동 합격을 보류합니다. 검사 실행은 OK를 REVIEW(`inspection_region_changed`)로 바꾸고, 라인 판정도 같은 이유로 보류합니다.
  - 화면의 `운영 모델 다시 평가`가 새 영역으로 평가하면 보류가 풀립니다.
  - 폴더 감시는 다음 묶음에서 새 영역으로 다시 고정합니다.
- **모델 묶음.** `metadata.json`에 영역(정규화한 모양, 판, digest, 평가 여부)을 담고 `region_geometry.py`를 함께 넣습니다. `predict.py`는 같은 방식으로 가리고 같은 규칙을 적용합니다. 이상 영역 묶음은 서버와 같은 연결 영역을 구하려고 `opencv-python-headless`를 요구합니다.
- **모델이 보는 사진.** 화면에서 켜면 저장한 영역은 서버가 만든 실제 모델 입력(`/photos/{id}/region-preview.jpg`)을 보이고, 저장 전 초안은 화면이 같은 규칙으로 칠해 보입니다.
- **지원 범위.** 분류(양품/불량, 여러 종류), 검출, 분할, 이상 영역에서 씁니다. 문자 읽기와 사진 복원에는 영역이 없습니다. 분류는 위치가 없으므로 `재검으로 보냄` 영역의 불량도 사진 판정에 그대로 반영되며, 화면이 이를 알립니다.

**확인한 범위.** 모두 개발 서버(CPU)에서 실행했습니다.

- **직접 사용.** 진짜 백엔드에서 양품/불량 분류 프로젝트를 학습해 운영 모델로 지정하고, 화면으로 영역을 그려 저장했습니다. 1366×768과 1920×1080, 밝은 화면과 어두운 화면에서 프로젝트 설정 카드와 검사 영역 화면을 확인했습니다.
  - 검사 영역 하나, 다각형 가림 제외 영역 하나, 사각형 재검 제외 영역 하나를 그렸습니다. 저장할 때 가림 확인 창이 떴고, 판 1과 변경 이력이 남았으며, 자동 합격 보류 안내가 나왔습니다.
  - `모델이 보는 사진`은 서버가 만든 입력에서 가린 삼각형이 회색이었습니다.
  - 보류 중에 4장을 검사하자 4장 모두 REVIEW였습니다. 새 모델은 현장 확인 보류(`field_confirmation`)가 먼저 걸려 이유가 그것으로 나왔습니다. 영역 보류 이유(`inspection_region_changed`)와 영역 밖 이유(`outside_inspection_region`)는 백엔드 시험으로 확인했습니다.
  - `운영 모델 다시 평가` 뒤 보류가 풀렸고, 페이지 오류는 0건이었습니다. 화면 캡처는 저장소 밖에 두었습니다.
  - 시험 사진이 없는 모델(사진 24장)은 다시 평가할 수 없다는 안내와 함께 보류가 유지되었습니다.
- **새 시험.**
  - 백엔드 `backend/tests/test_inspection_region.py` 14건: 기하, EXIF, 규칙, 판·사유·동시 편집, 미리 보기, 불량 표시 충돌, 학습 사본, 검사 연결, 보류, smoke 학습에서 다시 평가까지, 실제 PatchCore 묶음의 `predict.py`와 서버 판정 일치.
  - 단위 `domain/region.test.ts` 7건, `api/fake/region.test.ts` 3건.
  - 가짜 서버 `e2e/region.spec.ts` 3건, 진짜 백엔드 `e2e-http/region.spec.ts` 1건.
- **마지막 순서 실행.**
  - 루트 `npm ci` 통과. 두 타입 생성기를 다시 돌려도 바뀌는 파일이 없었습니다.
  - 백엔드 전체(`scripts/rebuild/run_backend_tests.sh`): 6,940 통과, 63 건너뜀, 6 실패. 실패는 `test_api_v2_detection.py::test_cpu_journey`, `test_api_v2_segmentation.py::test_engine_journey`, `test_assistant_product_journeys.py::test_search_three_and_keep_fewest_misses`, `test_team_operational_storage.py::test_schedule_warning_tracks_changes_while_prediction_continues`, `test_training_cancel_before_launch.py::test_durable_cancel_between_read_and_begin_attempt[legacy]`과 `[v2]`입니다. 서버 부하가 40 안팎일 때였고, 부하가 8로 내려간 뒤 6건만 다시 돌리자 모두 통과했습니다.
  - 웹 타입 검사 통과. 단위 시험 94파일 708건 통과.
  - 린트는 `e2e-team/sso.spec.ts`의 prettier 서식 하나로 실패했습니다. 이 묶음이 건드리지 않은 파일이며 기준 커밋에서도 같습니다.
  - 가짜 서버 종단 233 통과, 39 건너뜀, 1 실패(`viewer.spec.ts` `한 장씩 확인 › 검사 사진을 확대·이동하고, 찾은 박스 테두리는 배율과 무관하게 같은 굵기로 원본 좌표에 그린다`). `viewer.spec.ts`만 다시 돌리자 8건 모두 통과했습니다.
  - 진짜 백엔드 종단 58 통과, 4 건너뜀, 2 실패. 실패는 `evaluation-figures.spec.ts`의 `(binary, light)`(오늘 화면의 최근 프로젝트 칸이 5초 안에 보이지 않음)와 `review-state.spec.ts` `이전 판정을 근거가 같으면 이어받고…`(CPU 학습이 제한 시간 안에 끝나지 않음)입니다. 두 파일만 다시 돌리자 12건 모두 통과했습니다.
  - 팀 서버 종단 17 통과, 2 건너뜀. 도우미 종단 5 통과.
- **고친 다른 파일(최소).** `routes.py`(학습 원본·판정·다시 평가에 영역 연결), `designation.py`(지정 기록에 판 남김), `training_options.py`(같은 영역일 때만 학습 결과 재사용), `packages.py`, `package_example.py`, `line_inference.py`, `decision_reasons.py`, `api/v2/__init__.py`, 도우미 `runtime.py`·`tool_help.py`, 웹 `messages.ts`(재검 이유와 용어집 두 줄), `site.ts`, `siteHttp.ts`, `fake/index.ts`, `fake/site.ts`, `App.tsx`(경로 한 줄), 설명서 `quality.md`·`glossary.md`.

**남은 것**

- 분류 모델은 위치를 내지 않으므로 `재검으로 보냄` 제외 영역이 판정을 바꾸지 못합니다. 분류에서 자리를 빼려면 가려야 합니다.
- 가린 영역은 학습 사진에도 칠해지므로, 가림을 바꾼 뒤에는 다시 학습하는 편이 정확합니다. 다시 평가는 보류를 풀 근거일 뿐 모델이 새 입력에 맞춰 배운 것은 아닙니다.
- 부품 위치가 사진마다 크게 움직이는 라인에는 고정 영역이 맞지 않습니다. 부품을 따라가는 영역(정렬·기준점)은 만들지 않았습니다.
- 개발 계획 표에 적힌 `training_preparation.py`는 고치지 않았습니다. 같은 일을 `model_manifests.freeze`(분류 학습 사진 복사)와 `inspection_region.training_source`(그 밖의 작업의 학습 원본 사본)에서 합니다.
- 다각형의 꼭짓점 추가·삭제(가운데 점 끌기)는 없습니다. 지우고 다시 그립니다.
