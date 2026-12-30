# 모두비전 시장 비교 재점검 독립 검토 (2026-12-22) — 판정: 등급 재산정은 대체로 신뢰할 수 있으나(45개 점검 중 40개 일치), 개발 순위 10건은 그대로 집행하면 안 됩니다.
재점검 문서(market-recheck-2026-12-21.md)가 스스로 선언한 등급 기준과 증거 규칙에 따라 통합 커밋(b7b1ccc33)의 코드·설명서를 대조한 결과, 표본 45개(변경 18개 전수 + 시드 20261222 무작위 추출 유지 27개) 가운데 40개는 등급이 타당하고 5개(68·77·98·170·173번)는 등급이 틀렸습니다.
이번 주 개발 예산에서 이미 구현된 1순위(100% 표본 확인 유지)와 실물 보류 중 효용이 낮은 6순위(시운전 웹 조회)는 제외하고, 누락된 라인 API 원본 보관·재학습 연결(68번), 기한 내 추론 대기열 및 SQLite 확정 묶기(121번), 결과 확인 화면의 재검 수 통일 및 자동 합격 진척 표시를 앞세워야 합니다.

## 1. 등급 판정 방법과 증거 규칙 (원문 인용 및 표본 추출)

어떠한 등급도 판단하기 전에, 검토 대상인 [시장 비교 재점검 문서](market-recheck-2026-12-21.md) 2절(36–42행)이 스스로 선언한 등급 정의와 증거 규칙을 원문 그대로 인용합니다.

> [원표 1.1절](market-benchmark-claude-2026-12-17.md#11-우리-제품의-상태-판정)과 당시 표의 적용 사례를 따랐습니다. **없음**은 코드와 설명서 모두에서 찾지 못했거나 코드만 남고 현재 화면과 설명서 어디에서도 제공하지 않는 경우입니다. 범위가 좁거나 모의 장치에서만 시험했거나 별도 관리자 설치가 필요하거나 알려진 제약이 크면 **부분**입니다. 비교 제품의 일반 수준이면 **동등**, 공개 문서에서 대응 기능을 찾지 못했거나 우리 절차가 더 엄격하면 잠정 **앞섬**입니다. 경쟁 제품의 미확인은 부재를 뜻하지 않습니다.
>
> 웹에서 쓰는 기능은 조작 화면과 제품 내 도움말도 근거로 삼았습니다. 라인 PC 수집기·게이트웨이, 연동 예제, 서버 설치·운영은 원래 실행하는 환경의 프로그램과 함께 제공하는 안내로 확인했습니다. 사용 조건과 소스 공개는 원표처럼 `LICENSE`와 `README.md`를 적용했습니다. 설명서에 세부 조작법이 빠진 항목은 따로 정리했습니다.
>
> - 대조 경로는 `web/src/App.tsx:245–309`의 화면, `web/src/screens/admin/AdminScreen.tsx:125–173`의 관리 메뉴, `web/src/messages.help.ts:9–25`의 설명서 목록에서 시작했습니다. 변경 이력과 관련 코드·설명서 본문을 읽었습니다. 원표와 같은 번호로 7절에 실행 경로와 근거를 적었습니다.
> - [제품 상태](../STATUS.md) 61–65행과 과업 조건에 따라 실물 PLC·카메라·MES, C# 클라이언트 빌드, 실제 도우미 공급자, 고객용 오프라인 묶음은 미확인으로 유지합니다. 현행 62행에는 .NET 8 빌드·Checks 기록 링크가 추가돼 있습니다. 이번에 해당 빌드를 확인하지 않았습니다.
> - 이번 조사는 정적 검토입니다. 시험·빌드·브라우저 실행, 화면 캡처, 개발 서버 접속을 하지 않았습니다. 아래 수치는 해당 문서에 기록된 판본의 결과이며, 통합판의 별도 검증 결과는 포함하지 않습니다.

위 기준이 따르는 [원표 1.1절](market-benchmark-claude-2026-12-17.md#11-우리-제품의-상태-판정)은 이전 세대의 미연결 코드(`backend/api/routes_*.py` 등)를 인정하지 않으며, “앞섬”은 어디까지나 공개 문서 기준의 잠정 판단임을 명시하고 있습니다. 본 검토는 위 규칙 자체를 바꾸지 않고, 재점검 문서가 **스스로 세운 규칙을 45개 표본에 일관되게 적용했는지** 대조했습니다.

### 점검 범위와 재현 가능한 무작위 추출

- 전체 176개 항목의 집계 대조 결과(원표 `b553302d6` 대비): 상향 4개(`65, 134, 135, 166`), 유지 158개, 하향 14개(`15, 24, 35, 41, 51, 62, 63, 98, 121, 136, 138, 156, 157, 176`). 1절 요약표의 상태별 합계(앞섬 35→28, 동등 83→80, 부분 28→42, 없음 30→26)는 7절 행 데이터와 정확히 일치합니다.
- **등급 변경 항목 18개 전수 점검**: `15, 24, 35, 41, 51, 62, 63, 65, 98, 121, 134, 135, 136, 138, 156, 157, 166, 176`.
- **등급 유지 항목 27개 무작위 추출 점검**: 오름차순으로 정렬한 유지 항목 158개 번호 목록에서 Python 3.13 표준 라이브러리의 `random.Random(20261222).sample(unchanged, 27)`로 비복원 추출했습니다.

```python
import random
changed = {15, 24, 35, 41, 51, 62, 63, 65, 98, 121, 134, 135, 136, 138, 156, 157, 166, 176}
unchanged = [i for i in range(1, 177) if i not in changed]
drawn = sorted(random.Random(20261222).sample(unchanged, 27))
```

- 추출된 유지 항목 번호(27개): `12, 26, 27, 28, 33, 43, 45, 46, 47, 49, 54, 61, 67, 68, 77, 90, 96, 108, 119, 132, 133, 141, 147, 148, 154, 170, 173`.
- **기준 커밋 차이 메모**: 재점검 문서는 `8a7c9bd98`을 대조했으나, 현행 통합 분기 HEAD(`b7b1ccc33`)에는 그 뒤 병합된 `5612e5867`과 `11915e893`이 포함되어 있습니다. 이 두 커밋은 재점검 문서 2절의 ‘설명서 보완 목록’ 7건을 이미 반영했고 `docs/manual/quality.md`와 `docs/manual/limits.md`의 행 번호를 일부 이동시켰습니다. 아래 본 검토의 모든 `파일:행` 근거는 `b7b1ccc33` 기준입니다.

## 2. 등급 불일치 표 (45개 점검 중 5개 불일치)

| 항목 | 문서의 등급 | 검토 등급 | 근거 (파일·행 및 규칙 대조) |
| --- | :---: | :---: | --- |
| 68번 · 현장 사진으로 재학습(사람 확인 후) *(유지 추출)* | 동등 | **부분** | `backend/api/v2/field_learning.py:203–204`에서 `if d["source"] == "api": raise ApiV2Error(409, "original_unavailable", "라인 API는 원본을 보관하지 않습니다.")`로 라인 HTTP API·PLC 게이트웨이·수집기를 거친 생산 판정 전량을 현장 재학습 후보(`send_candidate`, `:234–238`)와 고정 평가 사진(`freeze`, `:31–34`)에서 원천 배제합니다. `docs/manual/administrator.md:338`도 `"라인 API가 받은 사진은 이 목록에 나오지 않습니다."`라고 명시합니다. 제안된 이름표 검토 역시 분류에서만 열리며(`:340`), 검출·분할은 원본을 따로 찾아 다시 그려야 합니다(`:341`). 주력 라인 연동 경로 전체가 재학습 고리에서 빠져 있으므로 문서 자체의 기준(“범위가 좁거나 … 알려진 제약이 크면 **부분**”)에 따라 `부분`입니다. |
| 77번 · 작은 결함 검출 정확도 관문(위치 정확도) *(유지 추출)* | 앞섬 | **부분** | 7.4절(`작은 결함·고해상도`) 아래 ‘작은 결함 검출 정확도 관문’이라는 이름과 달리, 실제 관문 코드인 `backend/api/v2/localization_gate.py:32–36,38–58`(`sufficient_localization`: `return found > total * .1`)과 `web/src/screens/result/DenseReading.tsx:10–34`, `docs/manual/auto-pass.md:85`는 불량의 크기(작은 불량 여부)를 전혀 구분하거나 측정하지 않습니다. 전체 검증 불량 위치 중 10% 초과(`> 10%`, 즉 89%를 놓쳐도 통과) 여부와 사전 학습 파일 SHA-256 일치(`:46–49`)만 보는 최소 하한 조건일 뿐입니다. `docs/manual/limits.md:8`과 `docs/STATUS.md:9,39,42`도 큰 사진의 작은 불량에서 500장 학습 뒤에도 시험 불량 사진의 8~17%가 합격했고 비공개 데이터 A 분할에서 불량 22개를 모두 놓쳤다고 기록합니다. 작은 불량 전용 관문이 아닌 10% 하한을 `앞섬`으로 올린 것은 과대평가이며 `부분`이 맞습니다. |
| 98번 · 운영 모델 지정 이력·되돌리기 *(변경: 앞섬→동등)* | 동등 | **앞섬** | 재점검 문서의 하향 근거(`"되돌리기는 Roboflow 등에도 있으며 이 항목 자체에서 더 강한 복구 보장은 확인되지 않습니다"`) 두 문장이 모두 사실과 다릅니다. 첫째, 원표(`docs/research/market-benchmark-claude-2026-12-17.md:149`) 98번 행에서 Roboflow(`RF`, 16번째 비교 열)는 `●`가 아니라 **`○¹⁹`**(워크플로 버전 복원은 Enterprise 전용이라 일반 사용 불가; 공식 요금표 확인)이고 `●`는 17번째 열인 Overview.ai(`OV`)입니다(41번과 같은 열 오독). 둘째, Overview.ai는 사용자 권한 자체가 기본 꺼짐(`docs.overview.ai`)인 반면, 우리 제품은 `backend/api/v2/designation.py:176–182,191–229,245–250`, `web/src/screens/operation/DesignationHistory.tsx:21–41`, `docs/manual/administrator.md:380–382`, `docs/manual/auto-pass.md:65–76`에서 수정·삭제 불가 추가 전용 이력(`origin="rollback"`), 관리자·운영 권한 소유자 제한, 경고 시 사유 필수·동시성 대조, 이전 모델 재지정 시 확인 보류(`reentry_at`)와 되돌림 이전 멱등 요청의 합격 재전송 차단(`backend/api/v2/line_inference.py:581–585`, HTTP 409)을 강제합니다. 문서 자신의 기준(“우리 절차가 더 엄격하면 잠정 **앞섬**”)과 97번(`앞섬` 유지)과의 일관성에 비추어 `앞섬`이 맞습니다. |
| 170번 · 업그레이드 사전 점검·실패 시 되돌림 *(유지 추출)* | 동등 | **부분** | `deploy/upgrade:2,63–100`를 보면 중지 전후 사전 점검(`precheck`, `:68,72–75`)과 직전 백업 생성(`:80–89`)은 수행하지만, `:91` 이후(`git checkout --detach "$next"`, `deploy/install`, `backend.team_restore migrate "$data"`, `backend.webhook_transport "$data"`, `"$controller" start`) 어느 단계에서 실패하더라도 `set -euo pipefail`로 즉시 멈출 뿐 **자동 되돌림 코드가 전혀 없습니다**. `docs/deploy.md:506,512–525`와 `docs/manual/references.md:150–152`도 실패 시 서비스가 중지 상태로 남으며 관리자가 수동으로 폴더 이동·`deploy/restore`·이전 커밋 체크아웃·`deploy/install`을 실행하고 백업에서 빠진 TLS 개인 키·도우미 키·메일 암호를 다시 넣어야 한다고 적습니다. 반면 원표(`market-benchmark-claude-2026-12-17.md:238`)의 유일한 `●` 비교 제품인 Intel Geti(`market-survey-claude-2026-12-17.md:360`)는 마이그레이션 실패 시 자동 되돌림을 제공하고 Overview.ai(`.ovupdate`)도 부팅 실패 시 1분 내 자동 복귀를 지원합니다. ‘실패 시 되돌림’이 수동 셸 복구에 머무르므로 `부분`입니다. |
| 173번 · 가격 공개 *(유지 추출)* | 앞섬 | **동등** | `LICENSE:5–9`와 `README.md:251`은 프로젝트 소스 코드가 MIT 무상 조건이라는 사실만 밝히며, 외부 사전 학습 가중치의 이용 조건과 설치·검증·현장 지원 비용은 공개되어 있지 않습니다(`docs/STATUS.md:63–64`, 재점검 문서 61행·173행도 인정). 설령 2절 기준처럼 ‘프로젝트 코드의 무상 공개 범위’만 보더라도 원표(`market-benchmark-claude-2026-12-17.md:241`)에서 Intel Geti(`GT: ●`, Apache-2.0 무상 공개), LandingLens(`LL: ●`, Free $0·요금표 공개), Roboflow(`RF: ●`, Free $0·Core $39/월 요금표 공개)가 모두 공식 문서로 확인(`●`)되어 있습니다. 156·157번을 “경쟁 제품에도 대응 기능이 있고 우위를 입증할 근거가 부족”하다는 이유로 `앞섬 → 동등`으로 내린 같은 규칙을 적용하면 173번도 `동등`이어야 합니다. |

### 예산과 구매 판단에 가장 큰 영향을 미치는 불일치 3건

1. **68번(현장 사진으로 재학습: `동등 → 부분`)**: 라인 API·PLC 게이트웨이·수집기를 통해 들어오는 주력 생산 사진이 `409 original_unavailable`로 재학습·고정 평가 대상에서 완전히 차단되어 있어, 재점검 문서가 제시한 개발 순위(10건)가 이 핵심 공백을 통째로 놓치게 만든 직접 원인입니다.
2. **77번(작은 결함 검출 정확도 관문: `앞섬 → 부분`)**: 실제 구현은 크기 구분 없는 전체 위치 재현율 10% 초과 하한일 뿐인데 `앞섬`으로 표기되어, 구매자가 ‘작은 불량 품질 보증 장치’로 오인할 위험이 큽니다.
3. **170번(업그레이드 사전 점검·실패 시 되돌림: `동등 → 부분`)**: 자동 되돌림이 없고 실패 시 서비스 중지·수동 복구(TLS·메일·도우미 키 재입력 포함)가 필요하므로, 공장 현장 운영 위험을 과소평가한 등급입니다.

## 3. 점검 결과 타당성이 확인된 사항

### 3.1 등급이 맞는 것으로 확인한 40개 항목 (변경 17개 + 유지 추출 23개)

| 번호 | 기능명 | 구분 | 등급 (12-21) | 확인한 근거 (`b7b1ccc33` 기준 `파일:행`) | 확인 요약 |
| ---: | --- | :---: | :---: | --- | --- |
| 12 | GenICam(GigE·USB3 Vision) 카메라 수집 | 유지(추출) | 부분 | `integrations/collector/sources.py:57–90`, `docs/manual/line-connection.md:10,18,66` | GenTL `.cti` 별도 설치가 필요하며 실물 카메라는 미확인입니다. |
| 15 | 사진·결과 보존 기한과 자동 정리 | 변경 | 부분 | `backend/api/v2/inspection_retention.py:21–35,37–58`, `docs/manual/administrator.md:764–774` | `MODU_INSPECTION_COPY_RETENTION_DAYS`와 POSIX `xattr` 기반 출력 사본 및 구형 모델만 정리하며 원본 사진·결정 기록은 계속 보관합니다. |
| 24 | 유사 영역 찾기 | 변경 | 부분 | `web/src/screens/data/LabelDrafts.tsx:260–282`, `backend/api/v2/label_drafts.py:8`, `docs/manual/quality.md:145`, `docs/manual/limits.md:18` | OpenCV 정규화 교차상관 기반의 반복 무늬 전용이며 비공개 데이터 B 타 사진 불량 검출률이 6% 이하였습니다. |
| 26 | 학습한 검출 모델로 사전 라벨 | 유지(추출) | 동등 | `web/src/screens/prelabel/PrelabelPanel.tsx:22–70`, `backend/api/v2/prelabel.py:33–90`, `docs/manual/quality.md:213–219` | 학습된 검출 모델의 사전 박스 제안과 검수 절차를 제공합니다. |
| 27 | 사전 라벨 품질 관문 | 유지(추출) | 앞섬 | `backend/api/v2/label_drafts.py:58–64`, `backend/api/v2/prelabel.py:28,66–87`, `web/src/screens/data/LabelDrafts.tsx:84`, `docs/manual/quality.md:147,215–216` | 초안 자체 시험(정밀도 50%·재현율 30%)과 검증 사진당 오검출 예산(1·3·5·10개) 보정을 제공합니다. |
| 28 | 문자 프롬프트·영상 언어 모델로 학습 없이 라벨 | 유지(추출) | 없음 | `backend/api/v2/label_drafts.py:7–12`, `web/src/screens/data/LabelDrafts.tsx:84`, `docs/manual/quality.md:145–148` | 문자 지시 기반 무학습 라벨 기능은 없습니다. |
| 33 | 라벨 작업 배정과 오늘 할 일 | 유지(추출) | 동등 | `web/src/screens/access/TodayQueue.tsx:69`, `web/src/screens/access/ReviewAssignment.tsx:30`, `docs/manual/labelling-guide.md:64–66` | 두 사람 확인·반려 항목을 `오늘` 화면 대기열에 배정합니다. |
| 35 | 의심 라벨 찾기(라벨 품질 점검) | 변경 | 부분 | `backend/api/v2/label_quality.py:1–6,61–91`, `web/src/screens/access/LabelQuality.tsx:124–165`, `docs/manual/labelling-guide.md:72–100` | 두 사람의 독립 표시 일치 점수와 중복 이름표 충돌만 찾으며 전체 사진의 단일 오라벨 자동 선별은 없습니다. |
| 41 | 라벨 기준 안내서(촬영·라벨 규칙 문서) | 변경 | 동등 | `web/src/messages.help.ts:19–20`, `docs/manual/capture-guide.md:7–60`, `docs/manual/labelling-guide.md:35–63` | 촬영·이름표 안내서는 충실합니다. *(단, 재점검 문서는 원표 17열 `OV: ●`를 16열 `Roboflow`로 오독했으나 Overview.ai 및 `capture-guide.md:42`가 인용한 Cognex 공식 문서에도 대응 안내가 있어 `동등` 등급 자체는 타당합니다.)* |
| 43 | 에폭·배치·학습률·시드 등 고급 설정 | 유지(추출) | 동등 | `web/src/domain/training.ts:200–213`, `web/src/messages.ts:3385–3400,3425–3428`, `docs/manual/quality.md:693–702`, `docs/manual/glossary.md:74–75` | 최대 회차·사진 수·학습률·무작위 시작값을 설정합니다. |
| 45 | 조기 정지 | 유지(추출) | 동등 | `web/src/messages.ts:3389–3391`, `web/src/domain/training.ts:208`, `docs/manual/quality.md:701` | `개선 없이 기다릴 회차`에 따른 조기 정지를 제공합니다. |
| 46 | 모델 후보 자동 탐색 | 유지(추출) | 부분 | `web/src/screens/train/SearchPanel.tsx:55–85`, `docs/manual/quality.md:453,709` | 지정된 후보 설정을 예산 안에서 순차 비교하며 재시작 후 이어서 학습합니다. |
| 47 | 학습 곡선 실시간 표시 | 유지(추출) | 동등 | `web/src/screens/train/TrainingCurves.tsx:103–130`, `backend/api/v2/training_curves.py:41–42`, `docs/manual/quality.md:439,460` | 회차별 손실과 검증 지표 곡선을 표시합니다. |
| 49 | 실패 사유를 사람 말로 안내 | 유지(추출) | 동등 | `web/src/screens/train/StartChecks.tsx:6–29`, `web/src/messages.ts:104–120`, `docs/manual/quality.md:443–446` | 중복 충돌·사전 학습 미승인 등 차단·실패 사유와 다음 조치를 안내합니다. |
| 51 | 이전 모델에서 이어 학습 | 변경 | 부분 | `backend/api/v2/training_options.py:136–139,272,289,358,447,462`, `web/src/screens/train/SettingsView.tsx:384–392`, `docs/manual/quality.md:242,436` | 양불 분류 기본값인 `빠른 분류`, 이상 영역, 원본 패치, 문자 읽기, 회전 박스, 합성 불량 학습이 이어 학습을 지원하지 않습니다. |
| 54 | 사전 학습 가중치 해시 검증·관리자 등록·자동 내려받기 금지 | 유지(추출) | 앞섬 | `web/src/screens/admin/PretrainedPanel.tsx:28–38`, `docs/manual/administrator.md:782–790` | 전체 SHA-256 대조, 승인 근거 필수 기록, 번들·자동 다운로드 금지를 강제합니다. |
| 61 | 논리적 이상(배치·구성 이상) 탐지 | 유지(추출) | 없음 | `backend/engine/anomalib_recipes.py:25–61`, `web/src/screens/result/AnomalyReview.tsx:58`, `docs/manual/limits.md:20` | 조립·배치 관계를 검증하는 전용 과제는 없습니다. |
| 62 | 패치 분류 | 변경 | 부분 | `web/src/screens/result/PatchReview.tsx:38`, `backend/api/v2/patch_family.py:19–35`, `web/src/messages.ts:2869–2870`, `docs/manual/limits.md:21,42` | 실험용 모델로 자동 합격이 상시 보류되며 GPU 메모리 사전 점검과 이어 학습을 지원하지 않습니다. |
| 63 | 회전 박스 검출 | 변경 | 부분 | `web/src/screens/result/OrientedViews.tsx:21`, `backend/api/v2/oriented_family.py:22–40`, `docs/manual/limits.md:23`, `docs/STATUS.md:84` | 실험용 회전 검출·단일 박스 잘라내기 범위이며 선택 환경·가중치 조건과 실부품 방향 검증이 남았습니다. |
| 65 | 바코드·2D 코드 읽기 | 변경 | 부분 | `integrations/collector/part_code.py:48–75`, `web/src/screens/admin/DecisionsPanel.tsx:454–458`, `docs/manual/line-connection.md:226–242` | 라인 수집기에서 DataMatrix·QR·Code 128을 판독하고 실패 시 합격을 보류합니다. 웹·폴더 검사 미지원 및 실물 인쇄물 미검증입니다. |
| 67 | 분포 밖(처음 보는 종류) 사진 경고 | 유지(추출) | 부분 | `backend/api/v2/anomaly.py:284–310`, `web/src/messages.ts:2877–2878`, `docs/manual/limits.md:20` | 이상 영역 모델에서만 극단 점수·단색 프레임을 `suspected_capture_fault`로 한 장 단위 분리합니다. 다른 과제에는 단일 사진 분포 밖 판별이 없습니다. |
| 90 | 평가 보고서 내보내기 | 유지(추출) | 동등 | `web/src/screens/result/ReportButton.tsx:35–59`, `docs/manual/reports.md:14–25` | HTML·XLSX·브라우저 인쇄 PDF·집계 CSV 내보내기를 제공합니다. |
| 96 | 검증 결과의 판단 기준 안내 | 유지(추출) | 동등 | `web/src/screens/result/DenseReading.tsx:10–45`, `docs/manual/quality.md:532–554` | `판단 요약` 3칸과 위치 재현율 10% 이하·미승인 학습 모델의 검사 금지 경고를 제공합니다. |
| 108 | 검사 영역·제외 영역 지정과 이력 | 유지(추출) | 동등 | `web/src/screens/data/RegionSetup.tsx:77–105`, `docs/manual/quality.md:413–432` | 사각형·다각형 검사 영역과 제외 영역, 가림 사유, 변경 이력을 관리하고 변경 후 재평가 전 자동 합격을 보류합니다. |
| 119 | 여러 공장·라인 중앙 관리 | 유지(추출) | 없음 | `web/src/screens/operation/OperationOverview.tsx:91`, `docs/manual/administrator.md:228–234,778` | 단일 서버·단일 프로젝트 단위 현황만 제공하며 다공장·다서버 중앙 관리는 없습니다. |
| 121 | HTTP 추론 API | 변경 | 부분 | `backend/api/v2/line_inference.py:28–29,598–609`, `web/src/screens/admin/LineKeysPanel.tsx:850`, `docs/manual/line-connection.md:363` | `max_workers=1`과 비차단 세마포어로 동시 요청이 즉시 `inference_busy` 재검이 됩니다. |
| 132 | PROFINET | 유지(추출) | 없음 | `integrations/gateway/protocols.py:76–113`, `docs/manual/line-connection.md:17,247` | PROFINET 장치 모드와 GSDML을 지원하지 않습니다. |
| 133 | Siemens S7 | 유지(추출) | 없음 | `integrations/gateway/protocols.py:76–113`, `docs/manual/line-connection.md:17,247` | Siemens S7 통신을 지원하지 않습니다. |
| 134 | MQTT | 변경 | 부분 | `integrations/gateway/mqtt_output.py:84–125`, `docs/manual/line-connection.md:286–308`, `web/src/messages.help.ts:22` | TLS·QoS 1·PUBACK 대기열·지연/누락 표시·시운전 주제 분리를 구현했으나 모의 브로커 검증만 있고 실제 MES 수신은 미확인입니다. |
| 135 | 디지털 I/O·하드웨어 트리거·엔코더 | 변경 | 부분 | `integrations/collector/sources.py:380–387`, `docs/manual/line-connection.md:19,214–216`, `web/src/messages.help.ts:22` | GenICam 카메라 하드웨어 트리거와 5장 카메라 시각 확인을 지원하나 범용 디지털 I/O·엔코더는 없고 실물 미확인입니다. |
| 136 | 연결 실패·시간 초과 시 재검으로 안전 처리 | 변경 | 부분 | `integrations/python/modu_line/__init__.py:106–139`, `backend/api/v2/line_inference.py:610–629`, `docs/manual/line-connection.md:8,356–361` | 서버·SDK·게이트웨이가 실패·기한 초과·부품 번호 불일치를 재검으로 닫지만 모의 PLC 범위이며 실물 배선·배출 검증은 없습니다. |
| 138 | TensorRT·OpenVINO 가속과 판정 동등성 확인 | 변경 | 부분 | `web/src/screens/operation/AccelerationInstall.tsx:13`, `web/src/screens/operation/AccelerationScreen.tsx:43`, `docs/manual/administrator.md:445–470`, `docs/manual/limits.md:32` | 판정 완화 거절 검사는 엄격하나 TensorRT·OpenVINO의 별도 관리자 설치가 필요하고 동등성 확인이 평가 사진으로 한정됩니다. |
| 141 | NPU·임베디드 가속기 | 유지(추출) | 없음 | `web/src/screens/operation/AccelerationScreen.tsx:43`, `docs/manual/administrator.md:458` | NPU 및 임베디드 전용 가속 대상을 지원하지 않습니다. |
| 147 | 위치 보정(정렬) 후 검사 | 유지(추출) | 없음 | `backend/api/v2/oriented_family.py:22–40`, `docs/manual/limits.md:23`, `docs/manual/quality.md:415` | 기준 사진 정합에 따른 검사 전 위치 보정·영역 추종이 없습니다. |
| 148 | 접근·변경 이력(기준·정의서·지정·키) | 유지(추출) | 부분 | `web/src/screens/operation/DesignationHistory.tsx:21`, `docs/manual/administrator.md:153–154,167,363–368`, `docs/manual/auto-pass.md:133` | 기능별 변경·지정·접근 이력은 따로 있으나 제품 전체를 묶는 단일 감사 로그는 없습니다. |
| 154 | 보안 인증(SOC 2, ISO 27001) | 유지(추출) | 없음 | `web/src/screens/admin/AdminSummary.tsx:35`, `README.md:50`, `docs/manual/administrator.md:628` | SOC 2·ISO 27001 인증 근거가 없습니다. |
| 156 | 여러 사람이 한 서버에서 동시에 작업 | 변경 | 동등 | `web/src/screens/access/ReviewAssignment.tsx:30`, `docs/manual/labelling-guide.md:64`, `README.md:22` | 웹 기반 다중 사용자 협업은 LandingLens·Roboflow·Superb AI·IBM MVI 등과 동등 수준입니다. |
| 157 | 역할 7종 | 변경 | 동등 | `web/src/screens/access/ProjectSettings.tsx:77–93`, `backend/api/v2/access.py:76–105`, `docs/manual/administrator.md:169–181` | 7종 역할 구분은 명확하나 다수 경쟁 제품의 역할 기반 권한과 동등 수준입니다. |
| 166 | Windows 설치 | 변경 | 부분 | `integrations/windows/install.ps1:135–165`, `docs/manual/line-connection.md:25–90`, `README.md:53–54` | Windows 10/11 x64 라인 PC용 수집기·게이트웨이 서비스 설치가 추가됐으나 실기 미검증이며 검사 서버는 Linux 전용입니다. |
| 176 | 제품 안 설명서(F1)·AI 도우미(승인 카드) | 변경 | 부분 | `web/src/messages.help.ts:8–35`, `web/src/assistant/RunTimeline.tsx:820–833`, `docs/manual/quality.md:246–264`, `docs/STATUS.md:61` | F1 설명서 17종과 승인 카드는 있으나 실제 언어 모델 공급자 왕복과 자유 요청 품질이 미확인입니다. |

**본문 간 교차 확인 메모 2건**:
- 재점검 문서 2절 ‘설명서 보완 목록’ 7건(`5, 44, 45, 60, 71, 94, 95번`)과 3절의 `quality.md` 위치 설명 충돌 지적은 현행 분기(`b7b1ccc33`)에 병합된 `5612e5867`·`11915e893`에서 이미 반영되었습니다(`docs/manual/quality.md:198–212,436,554–595,691–708`, `docs/manual/limits.md:36–43`). 추가 문서 보완 예산을 배정할 필요가 없습니다.
- 재점검 문서 5절 권고 9번(`코드 판독과 판정 연결`)은 `완료`로 적혀 있으나 7절 65번은 `부분`입니다. 웹·폴더·실시간 감시에서는 코드를 읽지 못하고 라인 수집기에서도 실물 인쇄 검증이 남아 있으므로 7절의 `부분`이 맞으며 5절은 ‘모의 라인 범위 완료’로 제한해 읽어야 합니다.

### 3.2 타 제품 공개 문서 대조 결과 (개발 순위가 기댄 주장)

일반 검색어로만 공개 공식 문서를 조회했으며, 계정 생성·로그인·업체 문의·양식 제출은 하지 않았습니다. 모든 확인일은 **2026-12-22**입니다.

| 업체·제품 | 재점검 문서·순위에서의 주장 | 공식 공개 주소 | 확인일 | 대조 결과 |
| --- | --- | --- | :---: | --- |
| Cognex VisionPro Deep Learning | 순위 10번: 업데이트 뒤 재학습 요구 및 High Detail 폐기 위험 | https://docs.cognex.com/deep-learning_400/web/EN/deep-learning/Content/Topics/release-notes/release-notes.htm | 2026-12-22 | **확인됨.** 3.3.0 이후 소수점 업데이트를 포함한 버전 갱신 뒤 도구 재학습 요구와 4.0 전환 시 기존 High Detail 구조 도구의 Standard Accurate 매핑·재학습 요구가 공식 릴리스 노트에 있습니다. |
| Intel Geti | 순위 10번, 170·173번, 8절 12월 신규 발표 여부 | https://github.com/open-edge-platform/geti/releases · https://docs.openedgeplatform.intel.com/dev/OEP-articles/release-notes.html | 2026-12-22 | **확인됨(맥락 보완).** Apache-2.0 무상 공개와 Geti 3.0.0의 경량 엣지 전환에 따른 이상 탐지 분리(Anomalib Studio)·XAI 미포함·다중 사용자 인증 및 API 키 제거가 확인됩니다. 2026-12-10자 Open Edge Platform 2026.3 릴리스(ConvNeXt V2·RT 모델 및 배포 개선)는 12월 17일 이전 발표이므로 “12월 18~21일 신규 발표 없음” 결론은 유지됩니다. |
| Zebra Aurora Deep Learning | 순위 10번(5.3 이후 학습 중단), 8절 열람 오류 보완 | https://docs.adaptive-vision.com/5.7/studio/user_interface/DeepLearningTraining.html | 2026-12-22 | **확인됨.** 재점검 문서 8절은 2024년 보도자료 본문을 열지 못했으나, 공식 기술 문서에서 5.4 이후 학습 엔진 교체로 Instance Segmentation과 구형 Detect Anomalies 학습이 5.3 이하로 제한됨을 확인했습니다. |
| MVTec HALCON · DLT · MERLIC | 순위 4번(배치별 시간), 순위 6·7번(MQTT·S7), 순위 8번(OOD) | https://www.mvtec.com/doc/halcon/2605/en/fit_dl_out_of_distribution.html · https://www.mvtec.com/products/deep-learning-tool/release-notes · https://www.mvtec.com/doc/merlic/5.7/manual/en-us/Content/RTE_plugins/Standard_plugins/communication_plugins.html · https://www.mvtec.com/doc/merlic/5.8/release_notes/release_notes.html | 2026-12-22 | **확인됨.** 분류 OOD 점수·임계값(`fit_dl_out_of_distribution`), DLT 평가 화면의 배치별 추론 시간(최소·최대·평균·표준편차), MERLIC 내장 MQTT·SIMATIC S7·OPC UA 통신 플러그인이 모두 확인됩니다. |
| Roboflow | 순위 3·9번(검토 모드), 6·7번(MQTT·PLC), 8번(모니터링), 41·98번 검증 | https://roboflow.com/pricing · https://docs.roboflow.com/platform/billing-and-plans · https://docs.roboflow.com/reference/changelog/changelog | 2026-12-22 | **요금제 구분 확인 및 열 오독 적발.** Free($0)·Core($39/월) 가격 공개와 별개로 워크플로 버전 복원(98번), MQTT·OPC·PLC 트리거(134·135번), 감사 로그·SIEM, 폐쇄망 배포가 Enterprise·추가 기능임이 확인됩니다. 재점검 문서가 98번 하향 근거로 Roboflow를 든 것은 원표 `○¹⁹`와 공식 문서를 모두 어긴 오독입니다. |
| LandingAI LandingLens · LandingEdge | 순위 4번(추론 한도), 순위 5·6번(Windows·GenICam·PLC·폴더 감시) | https://landinglens.docs.landing.ai/landingedge/landingedge-overview · https://landinglens.docs.landing.ai/landingedge/plc-workflow · https://landinglens.docs.landing.ai/landinglens-release-notes | 2026-12-22 | **대부분 확인됨(출처 주의).** Windows 기반 LandingEdge의 GenICam(GenTL)·PLC 트리거/결과 전송·폴더 감시와 로컬 추론이 확인됩니다. 다만 공개 검색에서 나오는 분당 요청 한도 문서(`docs.landing.ai/ade/ade-rate-limits`)는 문서 추출 API 기준이므로 시각 검사 클라우드 한도와 구분해야 합니다. |
| Overview.ai OV20i · OV80i | 41·98·157번 비교 열 `OV`, 순위 6·7·10번 | https://docs.overview.ai/docs/guides/ov80i/flow-editor/troubleshooting/ · https://docs.overview.ai/docs/ov80i/logging-in-browser-compatibility/ · https://docs.overview.ai/zh-CN/docs/ov80i/connect-to-plc-ethernet-ip-profinet | 2026-12-22 | **확인됨.** 배포 레시피 버전 이력 및 되돌리기, `.ovupdate` 부팅 실패 시 자동 복귀, 사용자 권한 기본 비활성(익명 관리자 접근), EtherNet/IP(EDS)·PROFINET(GSDML) 연동이 확인됩니다. |
| Siemens Inspekto S70 | 순위 1·2번(소량 학습 주장 대비 검증표), PROFINET | https://cache.industry.siemens.com/dl/files/467/109977467/att_1308447/v1/109977467_SiemensInspekto_ProfinetIntegration_DOC_V10_en.pdf | 2026-12-22 | **확인됨.** 평균 양품 20장 학습 주장과 PROFINET 통합 문서가 확인됩니다. |
| Elementary | 순위 7번(바코드·추적·PLC) | https://www.elementaryml.com/product/platform · https://www.elementaryml.com/solutions/label-verification | 2026-12-22 | **확인됨.** 바코드/QR 판독·추적 기록과 PLC 배출 신호 연동 소개가 확인됩니다. |
| Maddox AI | 순위 2번(성과 지표 기반 시범) | https://www.maddox.ai/en/ | 2026-12-22 | **확인됨.** KPI를 합의하고 생산 검증 뒤 과금하는 시범 구조 주장이 확인됩니다. |
| Neurocle 5.0 | 원표 미확인(VLM 프롬프트 라벨러)·회전 검출·OpenVINO | https://www.neuro-cle.com/en/resource/newsroom/neuro-t-neuro-r-5-0-launch | 2026-12-22 | **확인됨(원표 보완).** 5.0 출시 공지에서 회전 객체 검출·OpenVINO 최적화뿐 아니라 원표가 미확인으로 남겼던 VLM 기반 프롬프트 라벨러 발표도 공식 뉴스룸에서 확인됩니다. |
| SAIGE VISION | 순위 5번(Windows SDK 배포) | https://saige.ai/en/solution/saige-vision/ | 2026-12-22 | **확인됨.** Windows 10/11 64비트 SDK 배포가 확인됩니다. |

공개 문서 전체에서 우리 제품의 ‘순차 통계 자동 합격 관문(독립 불량 부품 97개 무놓침, 95% 신뢰 상한) + 상시 5% 무작위 표본 감사’(99·100번)와 같은 절차를 확인한 비교 제품은 없었습니다. 따라서 시범 운영의 차별 축을 보수적 품질 통제에 둔 전제 자체는 유효합니다.

### 3.3 개발 순위 10건 비판적 검토 (증거 기반 조정 권고)

#### 이번 주 예산에서 빼거나 범위를 고쳐야 할 항목

1. **1순위 `감독 시범 전량 확인 고정` (규모 M) — 제외 권고.** `backend/api/v2/field_evidence.py:210`(`percent=max(state.get("fieldAuditPercent", DEFAULT_AUDIT_PERCENT), state.get("secondCheckPercent", 0))`)과 `docs/manual/auto-pass.md:202,207`에 따라 프로젝트 설정의 `표본 확인 비율 (%)`은 이미 1~100% 정수로 영구 상태(`state`)에 저장됩니다. 따라서 100%로 한 번 저장하면 서버 재시작과 운영 모델 교체 뒤에도 이미 그대로 유지됩니다(`backend/api/v2/line_inference.py:379`도 매 판정마다 `state`를 다시 읽음). 또한 감독 시범 초기에는 저장 평가(불량 30장 이상·놓친 불량 0장)와 현장 불량 부품 97개가 모이기 전까지 자동 합격이 원천 보류되며, 모델을 바꾸면 현장 근거가 0개부터 다시 시작됩니다(`auto-pass.md:79–85`). 6절이 지목한 모듈명(`PassSettings`, `field_settings`)도 부정확합니다(`web/src/screens/operation/PassSettings.tsx:22–64`는 여러 종류 분류 안내 접힘이며 `field_settings.py`는 저장소에 없음). 이미 동작하는 기능에 잠금 껍데기를 덧씌우는 데 1순위 예산을 쓸 이유가 없습니다.
2. **6순위 `시운전 기록 조회` (규모 M) — 제외 권고.** 실물 PLC·카메라 구매가 보류된 상태(4절 2번)이며, `integrations/gateway/commission.py`는 이미 라인 PC에서 통신 방식·PLC 읽기 워드 대조·응답 시간(중앙값·95백분위·최대)·파일 해시·미시험 항목을 담은 A4 인쇄용 `commission.html`·`commission.md`를 생성합니다(`docs/manual/commissioning.md:59,67,80–86`). 서버에는 `web/src/screens/operation/OperationOverview.tsx:691–700`의 진행 배너가 이미 있고 `backend/api/v2/line_commissioning.py:43–46,80–85`의 `mes.commissioning_decisions`에는 애초에 PLC 프로토콜이나 워드 대조 결과가 들어오지 않습니다. 실물 없는 시점에 읽기 전용 웹 뷰어를 새로 만드는 것은 효용이 낮습니다.
3. **4순위 `라인 처리 시간과 과부하` (규모 M) — ‘단일 작업자 유지’ 조건 수정 필요.** 바쁨·기한 초과를 성공 처리량과 분리해 재는 계측 자체는 필요하지만, 6절처럼 단일 작업자를 유지한 채 숫자만 띄워서는 출처 2~4개에서 요청의 25~90%가 추론 없이 `재검`으로 떨어지는 문제(`docs/rebuild/inspection-throughput-2026-12-19.md:138`, 4절 6번)가 해결되지 않습니다.

#### 구매자가 10건보다 위에 둘 누락된 핵심 과제

1. **라인 API(`source == "api"`) 원본 사진 선택 보관 및 현장 재학습·고정 평가 연결(`68·113번` 공백 해소).** `backend/api/v2/field_learning.py:203–204`가 라인 API 판정을 모두 `409 original_unavailable`로 거절하고, `backend/api/v2/line_inference.py:375,464–470`은 점수 계산 전에 `inference_busy`·`timeout`으로 끝난 요청의 사진조차 남기지 않습니다. 이 상태에서는 라인으로 들어온 재검 부품을 화면에서 눈으로 확인할 수도(3순위가 수기 대조로 우회하려 한 근본 원인), 현장 오판 사진을 모델 개선·고정 평가(최대 500장)에 투입할 수도 없습니다. 용량·보존 한도 안의 원본 보관과 재학습 연결이 수기 인수인계표보다 우선합니다.
2. **라인 HTTP 추론의 기한 내 유한 대기열(`timeoutSeconds` 내 대기)과 사진당 다중 SQLite 확정(`FULL`) 단일 트랜잭션 묶기(`121번` 및 4절 6번 해소).** `backend/api/v2/line_inference.py:28–29,598`의 `_slot.acquire(blocking=False)`는 앞선 요청과 0.01초만 겹쳐도 남은 `timeoutSeconds`(기본 5초)를 쓰지 않고 즉시 `inference_busy` 재검으로 돌려보냅니다. 또 `docs/rebuild/inspection-throughput-2026-12-19.md:133,139` 실측에서 사진 한 장 시간의 75~90%는 추론이 아니라 사진당 여러 번 일어나는 SQLite `synchronous=FULL` 확정(1회 45~160 ms; 구매자 평가 실시간 감시 분당 약 14장, `buyer-evaluation-2026-12-19.md:63`)이었습니다. `crosscheck-perf-2026-12-20.md` 8·9번이 지적한 병행 버그도 비차단 즉시 실패 대신 요청 기한 내 유한 대기, 실행 중 라인 재개 시각 갱신 보호, 단일 트랜잭션 확정으로 안전하게 해소할 수 있습니다.
3. **`결과 확인` 화면의 재검 수 분모 통일 및 자동 합격 개방(현장 불량 부품 97개) 진척·개방 후 예상 재검량 표시(구매자 평가 2·3순위 미해소분).** 실제 설치·조작 평가인 `docs/rebuild/buyer-evaluation-2026-12-19.md:15,59,138–139`에서 정식 구매 거절 1순위 사유는 “인력이 줄지 않음(955/1,000장 사람 확인)”이었고 숫자 신뢰 점수 최저 단계는 `결과 읽기`(2/5점, 한 화면에 다른 분모의 재검 수 `63·64·29·30` 혼재)였습니다. 12월 19~21일 사이 구매자 평가의 1·4·7·8·9·11순위는 반영됐으나 2순위(재검 수 단일 정의)와 3순위(97개 중 현재 진척·예상 기간·개방 후 재검률)는 남았고 이번 10건에서도 빠졌습니다. 2순위 독립 평가표와 묶어야 시범 계약의 설득력이 생깁니다.
4. *(조건부 선결 — 검출·분할 시범 포함 시)* **사전 학습 가중치 사용권 확정 또는 허용 라이선스 가중치 교체**(`docs/STATUS.md:64`, 구매자 평가 6순위). 분류 시범만 한다면 미룰 수 있으나, 검출·분할을 포함하려면 코드 개발보다 소유자의 사용권 결정이 먼저입니다.

#### 나머지 순위 항목(2·3·5·7·8·9·10순위) 평가

- **유지 타당**: 2순위(품목별 독립 평가표 — 위 재검 수 통일·자동 합격 진척과 결합 권장), 5순위(Windows 라인 PC 설치·복구 일괄 점검 — 실제 Windows 10/11 시험기 확보 전제), 7순위(부품 번호별 서버 판정·PLC·MQTT 대조), 8순위(단일 사진 촬영 이상·분포 밖 재검 — 현재 `anomaly.py:293`에만 있는 검사를 분류·검출·분할로 확장), 9순위(오판정에서 원래 이름표 보존 및 타인 검토 배정), 10순위(업그레이드 전후 동일 사진 판정 대조 — 170번에서 확인한 자동 되돌림 부재와 맞물려 필수 안전망).
- **조건부 유지**: 3순위(재검 인수인계)는 위 ‘라인 API 원본 보관’과 함께 설계해야 사진 없는 수기 대조에 머물지 않습니다.

## 4. 점검하지 않았거나 확인하지 못한 항목

1. **표본 밖 유지 항목 131개**: 전체 176개 중 변경 18개 전수와 `seed=20261222` 무작위 추출 유지 27개를 제외한 나머지 유지 항목 131개는 코드·설명서를 직접 대조하지 않았습니다.
2. **정적 검토로 미실행한 범위**: 과업 조건에 따라 백엔드·웹·브라우저 자동 시험, 빌드, 개발 서버 접속, CPU·GPU 추론 시간 재측정, Windows 10/11 실기 서비스 설치, `.NET 8` 클라이언트 빌드, 실제 언어 모델 공급자 왕복, 실물 PLC·카메라·배출기·MES 시운전은 실행하지 않았습니다(시험 실행 0건).
3. **경쟁사 공개 자료에서 확인하지 못한 범위**:
   - 계정 생성·로그인·업체 문의·양식 제출 없이 일반 검색으로 열람 가능한 공개 자료만 확인했습니다. Cognex, MVTec, Keyence, Omron, Neurocle, SAIGE, 라온피플, Zebra, Teledyne, Roboflow Enterprise, LandingLens Enterprise, IBM MVI 등의 비공개 견적 가격과 계약 조건은 확인하지 못했습니다.
   - 접근 오류나 포털 제한이 있는 개별 주소(재점검 문서 8절 묶음 5의 Zebra 2024 보도자료 원문, 회원·양식 뒤의 Keyence·Omron 세부 매뉴얼, Hikrobot 일부 영문 하위 문서)는 우회하지 않았고 대체 가능한 공식 기술 문서로만 검증했습니다.
   - 비교 제품 20개의 실제 설치 성능(현장 사이클 타임, 소량 학습 주장의 실제 미검률, 다중 GPU 확장성)과 공개 변경 기록 없는 비공개 패치는 확인하지 못했습니다.
