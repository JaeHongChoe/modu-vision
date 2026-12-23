# 화면 문구 독립 검토 · 2026-12-22

**아래 항목을 고친 뒤 병합하십시오.** 오늘 화면에서 과거의 자동 합격 허용을 지금도 유효한 것처럼 읽을 수 있습니다. 새 평가와 현장 확인 중 하나만 끝나면 자동 합격을 허용한다는 서버 안내도 틀립니다. 자동 합격 여부를 결정하는 서버 로직은 이번 수정 대상에서 제외합니다.

검토 대상은 `f16cecd128133b5989a76acafc3d98421f8f10ef`입니다. `b7b1ccc33..f87b40c27`과 `90f1978a9..f16cecd12`를 따로 비교해 중간에 합친 결과 집계와 첫 안내 변경을 뺐습니다. 아래 줄 번호는 검토 대상 기준입니다. 제품과 기존 시험은 수정하지 않았습니다.

## 중대

### 1. 오늘의 과거 알림이 현재 허용을 단정합니다

- `evidence.notice.missStillOpen` · `web/src/messages.evidence.ts:288`의 “놓칠 수 있는 비율이 아직 목표 이내여서 자동 합격은 허용 상태입니다.”
- 현장 부품 200개 중 1개를 놓치면 상한은 5% 이내이지만 1%를 넘습니다. 목표를 5%에서 1%로 강화해도 근거를 묶는 키는 같습니다. `backend/api/v2/field_evidence.py:181–208,843–855,968–975`는 목표 변경 때 정책을 갱신하고, 알림에는 판정 당시의 상태를 저장합니다. `home_summary.py:213–228`은 현재 보류와 마지막 알림을 따로 읽습니다. `web/src/api/homeHooks.ts:194–203`, `domain/fieldNotice.ts:73–85`, `screens/StartScreen.tsx:422–430`에서 과거 알림은 현재 보류와 관계없이 나옵니다. 기록 시각이 붙어도 현재형의 뜻이 바뀌지 않습니다.
- 제안 문구는 “놓친 불량 1개가 확인되었습니다. 당시에는 놓칠 수 있는 비율이 목표 이내여서 자동 합격을 유지했습니다. 해당 부품과 현재 자동 합격 상태를 확인하십시오.”입니다. 같은 이유로 `missWhileHeld`의 “계속 보류 중입니다”도 “당시 보류를 유지했습니다”로 적습니다.

### 2. 서버가 자동 합격을 허용할 조건을 잘못 알립니다

- `exception_policy.GENERAL` · `backend/api/v2/exception_policy.py:26–28,38–55`의 “목표를 충족하는 새 평가나 현장 표본 확인이 끝나면 자동 합격을 허용합니다.”
- 검출 유형에서 예외를 요구하면 이 안내가 나옵니다. 같은 폴더 검사 정책에서 저장 평가를 통과해도 현장 불량이 0개면 보류합니다. 현장 불량 200개를 모두 막아도 저장 평가가 보류이면 허용하지 않습니다. 변화 감지 등 별도 보류도 있습니다. `backend/api/v2/field_evidence.py:330–359`, `designation.py:1285–1291`, `inspection.py:762–778`을 대조했습니다.
- 제안 문구는 “자동 합격 예외는 허용하지 않습니다. 결과 확인에서 저장 평가와 현장 확인 기준을 모두 충족했는지, 다른 보류 사유가 남았는지 확인하십시오. 허용 전에는 합격 후보를 모두 사람이 확인합니다.”입니다.

### 3. 놓친 불량 0개를 일반 허용의 필수 조건으로 설명합니다

- `calibration.rules` · `web/src/messages.calibration.ts:166`의 “놓친 불량 없이 확정한 불량 부품이 쌓여야 허용”, `evidence.settings.mode.hold_until_verified.cost` · `messages.evidence.ts:424`의 “놓친 불량 없이 불량 부품 97개를 확인해야 자동 합격을 허용합니다”.
- `screens/access/ProjectSettings.tsx:679`의 97개는 처음부터 한 개도 놓치지 않았다고 가정한 값입니다. `backend/api/v2/sequential_gate.py:8–22`, `field_evidence.py:239–263,330–359`에서 표본 1개를 놓쳐도 199개를 막으면 목표 5%를 충족할 수 있습니다. 재지정 직후에는 별도 조건이 있습니다(`field_evidence.py:363–364`).
- 제안 문구는 “기준 맞춤만으로 자동 합격을 허용하지 않습니다. 현장에서 놓칠 수 있는 비율의 95% 신뢰 상한이 목표 이내여야 합니다.”와 “목표 5%에서 하나도 놓치지 않는다면 현장 불량 부품 97개가 필요합니다. 다른 보류 조건이 남아 있으면 계속 사람이 확인합니다.”입니다.

### 4. 도우미가 사내망 밖으로 나가지 않는다고 보장합니다

- `assistantLocal.panelLocalNote`, `providerLocalHelp` · `web/src/messages.assistantLocal.ts:631,768`의 “허용 네트워크가 기본 설정(사설 주소와 이 서버 자신)이면 사내망 밖으로 나가지 않습니다.”와 “기본값은 사설 주소와 이 서버 자신”. `docs/manual/administrator.md:882`도 같은 보장입니다.
- `backend/assistant/local_provider.py:29–37,78–92`는 기본값에 공유 주소 범위도 포함합니다. 주소 범위로만 검사하므로 상대 조직을 알 수 없습니다. 외부 통신 없이 코드를 확인했습니다.
- 제안 문구는 “요청과 작업 결과는 지정한 모델 서버로 보냅니다. 기본 허용 범위에는 사설 주소, 공유 주소와 이 서버가 포함됩니다. 전송 전에 관리자가 허용한 범위와 모델 서버의 운영 주체를 확인하십시오.”입니다.

### 5. 이전 정책에서 근거 부족을 허용으로 읽거나 보류 사유를 숨깁니다

- `evidence.summary.open`, `summary.goodOnly` · `web/src/messages.evidence.ts:61,67–70`의 “현장에서 확인한 불량 부품 7개를 근거로 놓칠 수 있는 비율(95% 신뢰)이 목표 이내입니다”와 “양품 사진만으로 기준을 정해 … 점수가 높은 사진은 사람이 확인합니다.”
- `web/src/api/passEvidence.ts:272–294`에서 전수 확인이 참이고 사유가 null이면 `incompleteOpenPolicy`입니다. `domain/passEvidence.ts:21–31`은 이를 보지 않아 상한 60%, 목표 5%도 허용입니다. 또 양품만으로 시작했고 `verified`가 없으면 명시된 `drift_hold`보다 `goodOnly`가 먼저입니다. `screens/result/PassEvidence.tsx:57–72`에서 확인할 수 있습니다. 둘 다 변환기가 받는 이전·불완전 응답으로 재현했습니다. 현재 서버가 정상 동작 중 이 조합을 내보낸다는 증거는 없습니다.
- 제안 문구는 “자동 합격 허용 여부를 확인할 수 없습니다. 합격 후보를 모두 확인하고 현재 기준을 다시 불러오십시오.”입니다. 명시된 보류 사유가 있으면 해당 안내를 우선해야 합니다.

### 6. 알 수 없는 놓친 수와 허용 수를 0으로 표시합니다

- `evidence.notice.openedBasis` · `web/src/messages.evidence.ts:293–297`의 “불량 부품 100개, 놓친 것 없음”, `field.unitsValue` · 같은 파일 225–226행의 “3개 등록 · 그중 현장 검증으로 허용 0개”.
- `web/src/domain/fieldNotice.ts:108–116`은 불량 수만 있는 예전 알림에서 누락한 놓친 수에 0을 넣습니다. `api/passEvidence.ts:256–259`도 등록 수가 있으면 허용 수 null을 0으로 바꿉니다. `backend/api/v2/response_models.py:550–556`에서 두 수는 각각 선택 사항입니다. `screens/result/PassEvidence.tsx:350–353`에서 그대로 보입니다. 현재의 완전한 응답에서는 관찰되지 않는 경계 사례입니다.
- 제안 문구는 “불량 부품 100개 · 놓친 불량 미측정”과 “3개 등록 · 현장 검증으로 허용한 수 확인 불가”입니다.

### 7. 점수 변화의 방향을 단정합니다

- `driftWatch.measure.score` · `web/src/messages.drift.ts:64–65`의 “양품 쪽으로 이동했습니다.”
- `backend/api/v2/drift_watch.py:73–88`에서 분포가 달라졌어도 두 중앙값이 같으면 방향은 아래입니다. 기준 198장과 최근 200장의 중앙값이 모두 0.5인 경우도 분포 차이가 감지됩니다. `web/src/domain/driftWatch.ts:34–42`는 방향만 전달합니다.
- 제안 문구는 “최근 사진 200장의 모델 점수 분포가 평가 때와 달라졌습니다. 중앙값은 같습니다.”입니다. 실제로 달라졌을 때만 중앙값의 방향을 덧붙입니다.

### 8. 실시간 검사 시작 시점을 실제보다 앞당겨 말합니다

- `line.entry.lead` · `web/src/messages.line.ts:334`의 “새 사진이 들어오면 바로 판정합니다.” `screens/inspection/StartView.tsx:401`에 나옵니다.
- `backend/api/v2/watch.py:19–23,153–169`는 완료 표시를 기다리는 방식이 있고, 새 파일을 발견한 뒤 기본 5초 동안 변경이 없어야 다음 단계로 넘어갑니다. 완료 표시가 없으면 기다리는 시간이 정해져 있지 않습니다.
- 제안 문구는 “서버가 입력 폴더를 감시합니다. 설정한 파일 저장 완료 조건을 충족한 새 사진부터 판정합니다.”입니다.

### 9. 시험 제목에 남은 단위 확인이 빠졌습니다

- `web/src/domain/nextStep.test.ts:193–197`의 “현장 적용의 놓친 수는 검출 곳, 그 밖 개이고 조사가 맞는다”는 `applyBar.missedShort(2, …)`의 ‘2곳’만 확인합니다. `7578ffe14`에서 미사용 `missedLead`의 ‘곳을’과 ‘개를’ 단언을 지운 뒤 기본 단위가 틀려도 통과합니다. 현재 문구(`web/src/messages.review.ts:197`)에는 그 조사 자체가 없습니다.
- 제안 제목은 “검출은 곳, 단위를 지정하지 않으면 개로 표시합니다”입니다. 검토 시험에 “평가 사진에서 놓친 불량이 3개 있습니다.”를 별도로 확인하는 정상 단언을 넣었습니다. 원 시험에 기본 단위 검사가 빠진 것도 예상 실패로 기록했습니다.

## 경미

| 위치와 문구 | 대조 결과 | 제안 |
| --- | --- | --- |
| `overview.todo.deleted` · `web/src/messages.operation.ts:449–455` “삭제한 검사의 확인 대기 최소 3장”. `trends.deletedPending`, `partial.deleted` · `messages.trends.ts:18,68–69` “확인 대기 중 3장은 삭제한 검사의 기록입니다”, “미확정 기록 중 최소 3장은 삭제한 검사에 속합니다” | `backend/api/v2/operation_trends.py:415–424,485–493`은 삭제한 검사 기록을 집계합니다. `web/src/screens/operation/OperationOverview.tsx:1204–1211`은 이를 지금 할 일에 표시합니다. 더 확정할 수 없다는 설명은 남았지만 수의 시점이 없습니다. `StartView.tsx:485`는 시점을 명시합니다. | “삭제 당시 확인 대기 최소 3장 · 삭제한 운영 검사 전체”와 “이 기간의 기록 중 삭제 당시 확인 대기였던 사진은 3장입니다.” 부분 집계에는 ‘최소’를 유지합니다. |
| `home.review.count` · `messages.home.ts:28`, `overview.todo.review` · `messages.operation.ts:395`, `runStart.startTitle` · `messages.review.ts:168` 모두 “재검 2장” | `web/src/api/homeHooks.ts:204–214`, `screens/StartScreen.tsx:509,566`, `screens/operation/inspectionWork.ts:36–39`, `OperationOverview.tsx:1003`, `screens/inspection/RunView.tsx:414,519,545`에서 같은 확인 대기 수입니다. 처음 재검과 혼동됩니다. | “확인 대기 2장”. 검사별로 처음 재검 수를 아는 경우 “처음 재검 5장 중 확인 대기 2장”으로 적습니다. 같은 단추의 읽기용 이름도 맞춥니다. |
| `inspection.runLead.attention`, `attentionWithSecond`, `abortedAttention`, `copyPendingWarn` · `messages.ts:2763–2774,3059`, `stoppedRun.queued`, `attentionAllProcessed` · `messages.inspect.ts:152–158`의 “재검 2장을 사람이 모두 확인해야”, “재검 2장은 아직 확인되지 않았습니다”, “재검 2장은 확정 전이어서” 등 | `RunView.tsx:193–202,1166–1167`은 매번 `run.reviewCount`를 넘깁니다. ‘자동 검사 완료’와 ‘확정 완료’를 구분한 뜻은 맞습니다. | “확인 대기 2장을 한 장씩 판정하십시오.”, “확인 대기 2장이 남았습니다.”, “확인 대기 2장은 재검 폴더로 복사됩니다.” 중지 시 미처리 파일의 재검사 안내와 두 사람 확인 조건은 유지합니다. |
| `inspection_cover` 재검률 설명 · `backend/api/v2/report_cover.py:1025`, `report_sample.py:71` “자동 판정 재검 35장 / 처리 190장 · 확인 대기 4장” | `report_tables.py:839`의 같은 분자는 ‘처음 재검’입니다. `review_counts.py:38–45`의 장수와 분모는 맞습니다. | “처음 재검 35장 / 판정한 사진 190장 · 확인 대기 4장” |
| 설명서의 현장 검사 보고서 예시 · `docs/manual/reports.md:83,86` “나머지는 미처리 4장입니다.” | `backend/api/v2/report_sample.py:58–71,94–96`에서 35장 중 22장은 합격, 9장은 불합격으로 확정했습니다. 4장은 재검 판정이 있습니다. `docs/manual/glossary.md:17,23`의 미처리는 판정이 없는 사진입니다. | “처음 재검 35장 중 31장을 확정했고 나머지는 확인 대기 4장입니다.” |
| `already_decided` · `backend/api/v2/inspection.py:2264` “재검 대기 중인 사진만 확정할 수 있습니다.” | 일반 확정 요청이 이미 확정된 사진 등에 닿으면 직접 API 호출자에게 HTTP 409의 message로 돌아갑니다(`errors.py:87`). 웹은 `web/src/screens/inspection/useDecisions.ts:71–75`에서 자체 문구를 선택합니다. `messages.ts:222–223`도 새 용어입니다. | “확인 대기 중인 사진만 확정할 수 있습니다. 최신 판정을 확인하십시오.” |
| `decision_reasons.MESSAGES.box_limit` · `backend/api/v2/decision_reasons.py:42,73–84` “찾은 상자가 너무 많아 재검으로 보냈습니다.” | `web/src/messages.ts:7,2894`는 같은 사유에서 ‘박스’를 씁니다. | “찾은 박스가 너무 많아 재검으로 보냈습니다.” |
| `organize.snapshot.manageOnly` · `messages.organize.ts:221` “스냅샷 삭제는 프로젝트 담당자만 할 수 있습니다.” | `backend/api/v2/photo_tags.py:964–972,1012`는 관리 권한을 요구하며 `access.py:191,209–210`에서 서버 관리자에게도 부여합니다. 권한 없는 이용자에게 `web/src/screens/data/SnapshotPanel.tsx:161–162`가 안내합니다. | “스냅샷은 프로젝트 담당자나 서버 관리자가 삭제할 수 있습니다.” |
| 기존 캡처 절차 `ia-2-home-review` · `web/scripts/capture-screens.ts:505`는 제목 “재검 대기”를 기다립니다. | `web/src/screens/StartScreen.tsx:558`의 `home.review.title`은 “재검 확인”입니다. 제품 화면에는 노출되지 않는 예전 선택자입니다. | 제목 “재검 확인”을 기다립니다. 해당 캡처는 실행하지 않았습니다. |

세 가지 옛 표현을 공백 변형까지 검색했습니다. 웹의 사용자 문구, 도우미, 서버 보고서와 내보내기, 설명서 본문, README에서는 위 409 응답 외에 발견하지 못했습니다. 코드 주석, 과거 연구 문서, 화면 캡처 스크립트까지 모두 없어졌다는 뜻은 아닙니다. 특히 단독 ‘재검 N장’이 아직 남아서 세 표현을 일괄 치환한 것만으로는 용어집의 목표에 이르지 못했습니다.

## 동작과 일치하거나 범위가 좁아진 문구

| 대상 | 판정과 근거 |
| --- | --- |
| 평가와 정확도 | `applyBar.cleanLead`는 `web/src/screens/result/ApplyBar.tsx:75–98`에서 미검 0일 때만 쓰고 현장 재확인을 요구합니다. `result2`의 미측정은 `DecisionStrip.tsx:295–305`의 분모 0과 맞습니다. `anomaly.missCaught/missMissed`는 `AnomalyReview.tsx:188–205,244`, `domain/anomaly.ts:232–240`에서 부품 수와 상한을 확인하고 선택합니다. `evalCharts`의 한도 초과 경고와 허용 가정은 `ThresholdPreview.tsx:309–312,449–457`과 맞습니다. `drafts.similarNote`는 평가 자료의 출처를 ‘내부 평가’로 줄여 이전보다 모호합니다. 수치는 `docs/rebuild/competitor-gap-2026-12-12.md:687`의 다른 사진 30장, 재현율 3~6%와 부합합니다. 원자료 재측정은 하지 않았습니다. |
| 자동 합격 | 정상 응답에서 `summary.open`은 95% 신뢰 상한과 놓칠 가능성을 모두 밝힙니다. `evidence.progress`의 ‘하나도 놓치지 않으면’은 추가량을 계산하는 가정입니다. 저장 평가를 전제로 씁니다(`PassEvidence.tsx:129–143,172–185`). 재지정, 기한 초과, 통계에서 제외한 불량과 표본의 불량을 구별한 문구는 `field_evidence.py:239–263,363–380`과 맞습니다. 목표 변경은 `inspection.py:752–778`에서 이후 판정에 반영됩니다. 표본은 `field_evidence.py:208–210,502–545,559–584`에서 두 비율 중 큰 값과 같은 부품의 기존 배정을 따릅니다. `routing.daily/dailyExample`는 ‘현재 기준’으로 범위를 좁혔으며 산출식은 `review_counts.py:48–86`과 맞습니다. |
| 예외 삭제와 안전 안내 | 서버는 `exception_policy.py:38–55,65–84`에서 예외를 거절하고 과거 설정을 철회합니다. 설정에서 사유별 조치가 일반 안내로 줄어든 점은 이전보다 모호합니다. `ProjectSettings.tsx:721`은 결과 확인으로 안내하고 `PassEvidence.tsx:125–144,209–224`, `domain/nextStep.ts:43–50`에 보류 이유와 조치가 남습니다. 불량 근거가 부족하면 사람이 계속 확인한다는 뜻이 유지됩니다. 도우미의 `anomaly_auto_ok`는 과거 이력만 읽는 도구가 아닙니다. `backend/assistant/route_policy.py:105,203`, `runtime.py:134,350`, `tool_help.py:114`에서 여전히 제안할 수 있지만 승인으로 예외가 생기지는 않습니다. |
| 두 사람 확인과 라인 | `decisionReturned`, `undoHint`, `undone`은 `inspection.py:2171–2220`, `useDecisions.ts:236–242`의 앞선 판정 복원, 재검 복귀, 자동 판정 복귀를 구분합니다. 라인 합격의 두 번째 확인 전 응답은 `verdicts.py:329–345`에서 재검이며 `decision_reasons.py:65`에 이유가 남습니다. 일반 검사에서 확인 대기가 0이어도 두 번째 확인이 남을 수 있습니다. `docs/manual/reports.md:69`에 명시되어 있습니다. `carry.marker/rowCarried`는 `inspection.py:830–835`의 판정 이어받기와 맞습니다. |
| 변화 감지와 근거 지도 | `driftWatch.headline.normal`은 감지되지 않았다는 범위에 한정합니다. `drift_watch.py:35–37,73–110,242–260`, `drift_measures.py:122`의 창 200장, 최소 100장, 가운데 98%를 대조했습니다. 일별 화면은 `drift.py:133–170`, `DriftScreen.tsx:39–42,294–295`에서 현재 판정과 합격↔불합격 변경만 따로 표시합니다. `messages.explanation.ts`의 근거 지도 문구는 이번 변경 대상이 아니며 `explanations.py:138–217`의 표시용 계산과 부합합니다. 종류 분류의 영역 표시와 근거 지도는 다른 기능입니다. |
| 감시, 복원, 백업과 삭제 | `line.watch.folderNote`의 원본 유지, 하위 폴더, 중복과 연속 3장은 `watch.py:58–75,143–205`와 맞습니다. `messages.admin.ts:174–176`의 등록 경로 해제는 `inspection_folders.py:626–630,655–673`에서 사용 중이면 거절하고 실제 폴더를 삭제하지 않습니다. 스냅샷 삭제는 `photo_tags.py:964–972`에서 기록만 지웁니다. `pretrained.rule/paused`는 `backend/pretrained_registry.py:284–310,336–346`과 `web/src/screens/admin/PretrainedPanel.tsx:298–336`의 재계산, 임시 파일 정리 결과와 중단 상태 구분에 부합합니다. 관리 요약 갱신은 `web/src/api/setupHooks.ts:52`의 30초입니다. 백업 성공이나 삭제 자료 복구를 보장하는 변경은 없었습니다. |
| 다른 측정과 조립 문장 | `messages.timing.ts`의 측정은 `model_timing.py:266–310`의 사전 읽기, 준비 판정 제외와 맞습니다. `ocr_learning.py:414–437`은 시험 사진과 전사를 대조합니다. 복원 결과의 PSNR과 검사 정확도를 구분했습니다. `assistant/inspectionProgress.ts:31–98,211–220`은 미처리, 확인 대기와 재검토 필요의 중복을 구분합니다. ‘사진 1장과 확인 대기 2장이’, ‘파일 1개와 확인 대기 2장이’, 스냅샷 이름 뒤 을/를, ‘저장 평가 기준(…0장)을’의 조사와 장·개·건을 대조했습니다. 바뀐 문구에서 반말, 사과문, 내부 구현만 설명하고 조치를 없앤 문장은 발견하지 못했습니다. |

## 시험 변경과 검토 범위

- 앞 구간 시험·명세 파일 50개와 뒤 구간 39개의 변경을 비교했습니다. 두 구간에 걸친 파일은 중복입니다. 옛 이름과 새 이름 중 하나만 보이면 통과하도록 바꾼 확인은 발견하지 못했습니다. `web/src/assistant/inspection.test.ts`의 `/^(재검|확인 대기)/`는 두 이름을 모두 **수집**해 결과를 정확히 ‘확인 대기 2장’ 한 줄과 대조합니다. `web/e2e-http/lifecycle.spec.ts:262–264`는 ‘삭제 당시’가 있는 장수를 요구하고 수식어 없는 ‘확인 대기’도 금지합니다. 과거 두 이름이 새 이름과 함께 노출되는 경우까지 금지하지는 않습니다.
- 느슨해진 곳은 `web/e2e/manual-capture.spec.ts:218`의 제목 대기입니다. ‘검사를 마쳤’으로 시작하거나 ‘다시 판정할 사진이 있습니다’로 끝나면 진행합니다. 기존 제목과 재검토 상태 양쪽을 받습니다. 뒤의 222행에서 9번 사진의 재검토 안내 전체를 확인합니다. `e2e-http/watch-markers.spec.ts:377,403`은 ‘감시 중지’를 빼려고 ‘감시 중’ 뒤에 ‘지’가 없는지 봅니다. `e2e-http/operation.spec.ts:163`의 첫 일치, `e2e-assistant/journey.spec.ts`의 마지막 질문, `e2e/organize.spec.ts`의 마지막 삭제 단추, `e2e/adopt.spec.ts` 등의 숫자·부분 문자열 검색은 기존 방식입니다.
- 완전히 삭제된 시험은 `web/src/api/http/adapter.test.ts`의 ‘나중에 프로젝트를 다시 읽어도 허용을 요청한 창에서 확인한 근거만 보낸다’, `domain/nextStep.test.ts`의 ‘담당자가 먼저 허용한 모델은 보류 한 줄을 두지 않는다’, `screens/result/PassEvidence.test.ts`의 ‘자동 합격 예외를 허용하지 않는 이유와 해결 경로를 설정에도 표시한다’입니다. 앞의 두 시험은 없어진 요청과 상태에 대한 것입니다. 세 번째의 사유별 안내 검사는 설정에서 사라졌고 결과 화면의 중지 사유 검사는 남았습니다.
- `api/fake/evidence.test.ts`, `api/passEvidence.test.ts`, `domain/passEvidence.test.ts`, `domain/nextStep.test.ts`, `screens/result/PassEvidence.test.ts`에서 과거 허용 객체, 허용 주체와 지정 모델 일치, 미검증 허용 이름, 사유별 거절 문구 관련 단언을 제거하거나 보류 우선 확인으로 바꿨습니다. `assistant/projectChanges.test.ts`도 조기 허용 해제 대신 새 목표의 적용 대상을 검사합니다. `e2e/contracts3.spec.ts`와 `e2e/evidence.spec.ts`는 ‘먼저 허용’ 단추가 없다는 검사를 유지하고 모든 유형에 예외가 없다는 문장을 확인합니다. 실제 사유별 해결책이 설정에 나오는지는 더 이상 검증하지 않습니다.
- `web/src/manualPhrases.test.ts:183–213,221–260,289–307`은 한국어 역따옴표 인용을 파일 전체에서 찾고 일부 자리표시를 인정합니다. 다른 화면에 같은 말이 있거나 설명 문장 자체가 틀리면 잡지 못합니다. 4장 예시는 인용 밖입니다. 기존 `review-needed.png`, `report-cover-inspection.png` 두 장에서 확인 대기와 주의 문구가 잘리지 않는 것을 확인했습니다. 좁은 폭을 새로 촬영하지 않았습니다.
- `web/src/messages*.ts` 시험 제외 51개에서 문구 변경 두 구간의 한글 추가 줄을 모두 읽었습니다. 네 묶음에서 한글을 포함해 새로 쓴 줄은 66, 68, 62, 23입니다. 마지막 묶음은 두 커밋을 합친 차이입니다. 각 커밋을 따로 세면 24와 1입니다. 처음부터 네 묶음 끝까지 차이는 218줄로 원 보고와 같습니다. 빈 줄과 코드 줄이 포함된 파일 전체 줄 수와는 다릅니다.
- 전문을 읽은 파일은 `messages.drift.ts`, `messages.explanation.ts`, `messages.report.ts`, `messages.timing.ts`입니다. 나머지 47개는 `messages.ts`와 `messages.{acceleration,access,admin,adminSetup,assist,assistantLocal,calibration,compare,counts,editor,editorFrame,enhancement,evalcharts,evidence,field,format,help,home,input,inspect,install,labelQuality,lifecycle,line,notify,operation,organize,photowork,progress,reading,record,region,result2,review,rotated,routing,site,startChecks,synthetic,team,trainingCurves,trainingState,trends,viewer,weak,workscreen}.ts`입니다. 변경된 문장, 해당 키를 읽는 화면과 응답, 같은 수의 다른 이름, 금지어·구어체·조사·숫자와 측정 불가 표현을 검색해 표본 대조했습니다. 변경되지 않은 파일에서 검색 결과가 없으면 전문을 읽지 않았습니다.
- `web/src/assistant/operationApproval.ts:85–123`의 확인 대기는 삭제 **승인 전** 대상입니다. 이미 삭제된 검사의 합계와 구분했습니다. 문자 읽기의 영역 중지는 `backend/api/v2/ocr_family.py:289–301`, `backend/engine/ocr_calibration.py:39–47`의 별도 확인과 맞습니다. 가속 실행 사진은 `backend/api/v2/acceleration.py:488–496`에서 시험을 먼저 쓰고 없으면 검증을 씁니다. 학습·장비·복구 동작을 실제로 수행해 재측정하지 않았습니다.

## 실행 결과와 정리

개발 서버에서 검토 대상에 재현 시험만 추가한 `f8888a866`으로 실행했습니다. 이후 커밋은 보고서만 추가합니다. 표의 웹 전체에는 그 아래 세부 행이 포함됩니다. 예상 실패는 재현한 문구 차이이며 수정과 함께 표시를 제거할 대상입니다.

| 실행 | 통과 | 예상 실패 | 건너뜀 | 실패 |
| --- | ---: | ---: | ---: | ---: |
| 웹 단위 전체 최종 재실행 | 2,044 | 28 | 0 | 1 |
| 그중 기존 시험 | 2,043 | 0 | 0 | 1 |
| 그중 `src/crosscheckCopy20261222.test.ts` | 1 | 28 | 0 | 0 |
| 그중 `src/manualPhrases.test.ts` | 7 | 0 | 0 | 0 |
| 그중 `src/screens/help/manual.test.ts` | 117 | 0 | 0 | 0 |
| `backend/tests/test_crosscheck_copy_2026_12_22.py` | 2 | 4 | 0 | 0 |
| 가짜 서버 브라우저 전체 | 494 | 0 | 53 | 0 |
| 팀 서버 브라우저 전체 | 77 | 0 | 2 | 0 |
| 도우미 브라우저 전체 | 43 | 0 | 0 | 0 |

- 모든 웹 전체 실행에서 실패한 시험은 `src/styles/hygiene.test.ts > 전역 스타일 위생 > className 문자열이 정의되지 않은 클래스를 쓰지 않는다`입니다. `web/src/styles/hygiene.test.ts:41–68,128–133`은 조건식 안의 문자열도 수집합니다. `web/src/screens/help/FirstGuide.tsx:104`의 `adminFirst`는 역할 비교값이고 실제 클래스는 `btn` 또는 `btn primary`입니다. 해당 줄의 도입 커밋은 `git blame`으로 확인한 `b72d24c5b`입니다. 합쳐진 첫 안내 작업에서 들어왔습니다.
- 첫 웹 전체 실행은 검토 시험 25건을 포함해 2,044건 통과, 24건 예상 실패, 건너뜀 0건, 실패 1건이었습니다. 검토 시험 4건을 더한 뒤 4개 작업자로 실행했을 때 2,043건 통과, 28건 예상 실패, 건너뜀 0건, 실패 2건이었습니다. 추가 실패는 `src/screens/help/manual.test.ts > 화면 안의 사용 설명서 > 설명서 안의 쪽 링크와 절 링크, 그림이 모두 열린다`의 5초 시간 초과입니다. 같은 코드와 제한 시간을 유지하고 작업자 2개로 다시 실행한 결과가 표의 첫 행입니다. 링크가 깨졌다는 단언 실패는 없었습니다.
- 서버의 엄격한 예상 실패 4건은 `backend/tests/test_crosscheck_copy_2026_12_22.py::test_already_decided_names_pending_review`, `backend/tests/test_crosscheck_copy_2026_12_22.py::test_box_limit_names_boxes`, `backend/tests/test_crosscheck_copy_2026_12_22.py::test_inspection_cover_names_initial_review`, `backend/tests/test_crosscheck_copy_2026_12_22.py::test_exception_refusal_does_not_promise_release_after_one_check`입니다. 문구 차이 전용 예외만 예상 실패로 처리했습니다.
- 처음 가짜 서버 실행은 웹 패키지 설치 전이라, 처음 서버 단위 실행은 기본 Python 명령을 찾지 못해 각각 시험 전에 끝났습니다. 잠금 파일로 의존성을 설치하고 지정된 인터프리터로 실행했습니다. 로컬 경량 실행은 600초 안에 자리가 나지 않아 75로 끝났으며 로컬에서 실행된 시험은 없습니다.
- 브라우저 세 묶음과 웹의 기존 단위 시험 수는 작성자와 같습니다. 실제 서버 브라우저 묶음, 설치 확인, 서버 전체 시험은 실행하지 않았습니다. `e2e-http/trends.spec.ts:110`의 ‘운영 추이: 화면의 숫자가 서버의 결정 기록 집계와 같고, 결정 기록을 사진 이름으로 찾는다’가 시작 커밋에서도 간헐적으로 실패한다는 내용은 별도 담당 범위로 재현 여부를 판단하지 않았습니다.
- 각 실행을 순서대로 마쳤습니다. 패키지 설치, 단위 시험 작업자, 브라우저와 미리 보기 서버, 임시 팀 서버와 로그인 모의 서버, 도우미 시험 서버와 모의 공급자, 로컬 대기 명령이 모두 종료됐습니다. 작업 폴더와 임시 폴더에 남은 프로세스 0개, 시험 포트의 수신 대기 0개를 확인했습니다. 수동 종료할 프로세스는 없었으며 `mvr --drop`으로 서버 작업 폴더와 임시 폴더를 제거했습니다.
