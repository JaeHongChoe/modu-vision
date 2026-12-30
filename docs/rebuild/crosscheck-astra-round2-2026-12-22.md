# 도우미 승인 수정 2차 교차 검토 · 2026-12-22

> 아래는 고치기 전의 결과입니다. 고친 내용과 남은 한계는 [고친 내용](crosscheck-astra-round2-fixes-2026-12-22.md)에 있습니다.

**현재 상태로는 병합하지 마십시오. 중대 13건과 경미 7건을 재현했습니다.** 두 번째 검사자가 첫 불합격을 일반 판정 변경으로 뒤집으면 검사 집계와 CSV에 합격으로 나타납니다. 판정을 저장하기 직전에 두 사람 확인 비율을 100%에서 0%로 내리면, 앞서 발급한 합격 카드가 두 번째 확인 없이 저장됩니다. 운영 모델 지정도 카드에 놓친 불량 0장으로 보인 뒤 저장 기록에 7장이 남을 수 있습니다. 실제 불량품 출하를 관찰한 것은 아닙니다. 아래 재현은 합성 사진과 시험용 모델을 이용했습니다.

검토 기준은 `ebc9fd1a294da907c29c488e04dac0e0e3a87214`입니다. [직전 검토](review-claude-astra-fix-2026-12-22.md)의 RC-1부터 RC-9까지 코드와 시험을 대조했습니다. 제품 코드는 변경하지 않았습니다. 중대는 불량 통과 가능성, 카드와 다른 실행, 기록 손실·왜곡 또는 보안 약화가 있는 경우입니다. 그 밖의 문제는 경미로 분류했습니다.

재현 시험은 [백엔드](../../backend/tests/test_crosscheck_astra_round2_2026_12_22.py)와 [화면](../../web/src/assistant/RunTimeline.test.ts)에 있습니다. 백엔드는 명시적인 불일치 예외만 엄격한 예상 실패로 처리합니다. 준비 중 오류나 다른 종류의 실패는 그대로 실패합니다. 저장 직전 변경은 승인 후 최종 대조가 끝난 뒤 내부 요청을 보내기 전에 별도 로그인 세션의 요청을 완료시켜 재현했습니다.

## 판정과 두 사람 확인

| 번호 | 등급 | 재현 및 근거 |
| --- | --- | --- |
| R2-20 | 중대 | 첫 검사자가 불합격을 기록했습니다. 가림 상태에서 두 번째 검사자가 확인을 맡고 도우미의 일반 판정 변경(`review_inspection`, `override=true`)으로 합격을 승인하자 검사 집계에 합격 1장, CSV의 현재 판정에 합격이 표시됐습니다. `backend/assistant/decision_preview.py:262-271,308-311`은 첫 판정을 숨기지만 변경은 허용합니다. `backend/api/v2/inspection.py:2260-2288,2372-2378`은 이를 번복으로 저장합니다. 정상 두 사람 확인에서는 `review_queue.py:628-635,688-694`에 따라 불일치로 첫 판정을 취소해야 합니다. 기존 `backend/tests/test_crosscheck_review_guard_2026_12_20.py:92-104`의 일반 API 문제를 도우미에서도 확인했습니다. 사진을 표시할 수 있는 카드에 800ms를 보내 재현했습니다. 사진 없는 동의나 새 판정의 추가 확인 완료를 뜻하지 않습니다. |
| R2-1 | 중대 | 검출 사진의 합격을 승인한 직후 목표 미검률, 두 사람 확인 비율, 첫 판정 가림을 각각 변경했습니다. 세 경우 모두 합격이 기록됐습니다. 특히 100%에서 0%로 바꾸면 두 번째 확인이 남지 않습니다. `backend/api/v2/approval_revision.py:152-154`의 대조는 마지막 조회까지입니다. `backend/assistant/decision_preview.py:322-354`와 `backend/api/v2/inspection.py:2242-2256`은 저장할 때 사진 기록과 검사 시작 시점의 기준만 대조합니다. |
| R2-2 | 중대 | 두 번째 검사자가 첫 판정을 가린 채 불합격을 요청한 뒤 관리자가 목표 미검률을 1%로 변경했습니다. 자동 합격 기준 개정이 올라갔는데도 이의 제기가 기록되어 첫 판정이 취소됐습니다. 이 경로의 결과는 안전한 쪽입니다. `backend/api/v2/approval_revision.py:158-160`의 대조 대상에 판정 기준과 운영 모델이 빠져 있습니다. `backend/api/v2/review_queue.py:688-694`에서 취소와 기록을 처리합니다. |
| R2-3 | 중대 | 같은 검사 카드가 열려 있는 동안 운영 모델을 A에서 B로 바꾸고 다시 A로 지정했습니다. 새 지정 이력 두 건이 추가됐지만 합격이 저장됐습니다. `backend/api/v2/approval_revision.py:152-154`는 현재 번호만 보고, `backend/api/v2/designation.py:775-792`가 남기는 지정 이력은 보지 않습니다. 비교에 사용한 평가만 시험값으로 대체했습니다. |
| R2-4 | 경미 | 이전 모델의 입력 문제로 보류된 검사에서 방금 조회한 개정 값을 두 번 다시 보내도 카드 발급이 거절됐습니다. 일반 판정 API는 같은 값으로 저장합니다. `backend/api/v2/inspection.py:1499-1503,1546,2245`는 DB에 모델 보류가 있으면 개정 계산에 추가하지만 `backend/assistant/decision_preview.py:214-217`은 DB를 넘기지 않습니다. 보류가 남아 있는 동안 새로고침으로 해결되지 않습니다. |
| R2-12 | 중대 | 비율 100%를 0%로 바꾸는 카드를 띄운 뒤 다른 창에서 첫 합격을 저장하면 두 사람 확인 대기가 생깁니다. 기존 카드를 승인하면 사진을 보거나 동의한 사람이 없어도 대기가 사라집니다. `backend/api/v2/approval_revision.py:106-111`은 설정만 대조합니다. `backend/api/v2/decision_records.py:667-688`과 `review_claims.py:127-140`은 현재 비율로 대상을 다시 뽑습니다. `web/src/assistant/settingsApproval.ts:176-194`은 중지와 비율을 알리지만 이미 대기 중인 판정의 해제 범위는 보여 주지 않습니다. 라인 사진과 달리 검사 사진에서 확인했습니다. 동의 기록이 생기는 것은 아닙니다. |
| R2-16 | 경미 | 허용된 불합격 경로의 카드 요약에 내부 동작 이름 `decide`가 나오고 상세에는 `NG`가 표시됩니다. 첫 합격에 대한 이의 제기는 정상 저장됩니다. `backend/assistant/approval_labels.py:72-83,108-118`, `web/src/assistant/describe.ts:382-392`에 두 번째 불합격 표현이 빠졌습니다. |

## 운영 모델과 검사 시작

| 번호 | 등급 | 재현 및 근거 |
| --- | --- | --- |
| R2-5 | 중대 | 지정 사유가 있을 때 평가가 검증 40장에서 시험 120장으로 바뀌어도 불량 수와 놓친 수가 같으면 지정됩니다. 또 최종 대조 직후 놓친 불량을 0장에서 7장으로 바꾸면 7장이 지정 이력에 저장됩니다. 기존 시험의 평가 대역을 사용했고 실제 지정 요청과 이력을 대조했습니다. `backend/assistant/designation_preview.py:13-28,50-60`은 평가 전체가 아닌 표시 문장을 반환합니다. `backend/api/v2/approval_revision.py:35,77`은 평가를 제외하고, `designation.py:738-770`은 저장 전에 다시 읽은 평가를 씁니다. 뒤 사례는 직전 검토에서 이미 밝혔던 빈틈을 재현한 것입니다. |
| R2-6 | 중대 | 신뢰도 기준이 0.25인 검출 모델에서 0.9를 초기화하면 카드에는 0.6, 실제 조회에는 0.25가 나옵니다. 평가 계산만 대체하고 모델 설정과 저장 경로를 사용했습니다. `backend/assistant/approval_values.py:110-113,214-218`은 공통 기본값을 쓰고, `backend/api/v2/localization_gate.py:50-53`과 `verdict.py:66-70`은 모델별로 더 낮은 값을 사용합니다. |
| R2-15 | 중대 | 이상 탐지 결과에서 검증 불량은 놓치지 않았고 시험 불량 1장을 놓쳤습니다. 시험 결과가 ‘검증 결과 · 불량 1장 · 놓친 불량 1장’으로 표시됩니다. `backend/api/v2/designation.py:423-436`이 시험 사진을 선택해도 `backend/assistant/designation_preview.py:26-31`은 첫 결과에 검증이라는 제목을 붙입니다. 평가 집계와 카드 문장 생성 함수를 직접 연결한 시험입니다. |
| R2-17 | 경미 | 같은 표시 이름을 가진 두 모델의 지정 요약이 똑같습니다. 새 모델 번호는 상세에 있지만 이전 모델 번호는 카드에 남지 않습니다. `backend/api/v2/display_names.py:96-105`, `backend/assistant/designation_preview.py:23-25`, `web/src/assistant/RunTimeline.tsx:685-687,720-735`에서 확인했습니다. |
| R2-18 | 중대 | 지정 이력이 없는 이전 프로젝트에서 최신 완료 모델로 폴더 검사를 요청했습니다. 저장된 시험 DB에서 자동 지정 이력과 새 검사의 `trial=false`를 확인했습니다. 카드에는 비운영 검사로 나오지만 접수 중 자동 지정되어 운영 검사로 저장됩니다. `backend/assistant/runtime.py:1526-1531`과 `backend/api/v2/inspection.py:1028-1052`의 순서 차이입니다. `designation.py:291-306,319-337`의 시작 시 이전이 끝난 프로젝트에는 해당하지 않습니다. |
| R2-19 | 중대 | 운영 모델이 아닌 검출 모델로 사전 표시 기준 계산을 요청한 뒤 시험용 모델 파일을 교체했습니다. 같은 번호의 새 파일로 계산이 끝났습니다. `backend/api/v2/approval_revision.py:169-182`은 본문의 단일 `modelId`와 파일 버전을 대조하지 않습니다. `prelabel.py:231-267`은 접수할 때 처음으로 모델 버전을 계산합니다. 시험 파일 직접 교체가 전제이며 일반 화면에서 파일을 교체할 수 있다는 뜻은 아닙니다. |

## 읽기와 사진 목록

| 번호 | 등급 | 재현 및 근거 |
| --- | --- | --- |
| R2-7 | 경미 | 검출 프로젝트에서 도우미가 명시적으로 `get_project`를 한 번 부르면 현장 단위가 0개에서 1개로 늘어납니다. `backend/assistant/runtime.py:1848-1850`의 시작 조회만 읽기 전용 범위로 감싸며, `runtime.py:1002-1010`의 일반 조회에는 그 범위가 없습니다. `backend/api/v2/field_evidence.py:992-1010`이 단위를 등록합니다. |
| R2-8 | 경미 | 결정 기록의 이전 버전에 색인이 하나 없는 상태를 만들었습니다. 판정 카드를 보기만 해도 `decision_time` 색인이 생겼습니다. `backend/assistant/decision_preview.py:302-306`에서 `backend/api/v2/decision_records.py:46-70`의 일반 연결 준비를 직접 호출합니다. 실제 판정 변경은 없었습니다. |
| R2-9 | 경미 | 첫 연결의 표 생성 중 두 번째 연결에서 `no such table: photos`를 재현했습니다. `backend/api/v2/photo_pages.py:9-24,56-65`는 `meta` 존재만 보고 표 생성 완료로 판단합니다. 첫 연결이 `meta`를 만든 뒤 `photos`를 만들기 직전 멈추면 두 번째 연결은 초기 자료를 넣으려다 `photo_pages.py:135-138`에서 없는 표를 비우게 됩니다. 첫 연결을 재개하면 이후 조회는 정상입니다. `routes.py:390-398`은 첫 저장 전에 프로젝트를 등록합니다. 부하는 시간 간격을 늘릴 수 있지만 필수 조건은 아닙니다. 이전 실패 당시의 호출 기록은 없어 같은 원인이었는지는 확정하지 않았습니다. |
| R2-10 | 경미 | 이상 탐지 양품 6장을 가져온 직후 검증 사진 1장 제외를 승인하면 412로 거절됩니다. `backend/assistant/write_preview.py:98-109`와 `backend/api/v2/photo_approval.py:43-66`은 분할 정리 전 행을 읽습니다. `photo_work.py:299-318`은 분할 정리 후의 행을 대조합니다. |
| R2-11 | 중대 | 같은 상태에서 스냅샷을 만들면 사진 6장의 분할이 모두 비어 있습니다. 개발 서버의 시험 DB를 다시 읽어 스냅샷은 6장 모두 미지정, 정리된 목록은 학습 4장·검증 1장·시험 1장임을 확인했습니다. `backend/api/v2/store.py:90-106`의 메모리 사본을 `backend/assistant/write_preview.py:302-309`와 `backend/api/v2/photo_tags.py:927-950`은 쓰지 않습니다. 두 경로가 모두 미완성 분할을 읽어 대조도 통과합니다. |
| R2-13 | 중대 | 제외한 원본 1장만 남은 프로젝트의 삭제 카드가 0장으로 표시됩니다. 제외 목록에 1장이 있음을 확인했습니다. 승인하면 프로젝트 전체 삭제가 완료되고 조회가 404로 끝났습니다. `backend/api/v2/routes.py:241-244,686-690`의 사진 수는 현재 목록만 세고 삭제는 폴더 전체에 적용됩니다. `backend/api/v2/project_removal.py:23-34`, `web/src/assistant/removal.ts:23-36`에도 제외 사진 수가 없습니다. |
| R2-14 | 중대 | 지정 이력이 없는 이전 프로젝트에서 운영 모델 지정 카드를 거절해도 최신 완료 모델의 자동 지정 이력이 남습니다. `backend/assistant/designation_preview.py:50-55`가 읽기 전용 설정을 해제한 뒤 `backend/api/v2/designation.py:640-650,291-315`가 이전 작업을 수행합니다. 최초 평가 기록 외의 쓰기입니다. R2-18과 같은 이전 상태를 전제로 합니다. |

## 이번 수정으로 달라진 부분

`b7b1ccc33..ebc9fd1a2`의 변경 내역을 대조했습니다. 아래는 코드 차이에 따른 귀속이며 이전 커밋에서 같은 시험을 다시 실행하지는 않았습니다.

- RC-5의 `1516260a4`가 지정 미리 보기 요청과 평가 문장을 추가하면서 승인 전 자동 지정(R2-14)과 시험 결과의 검증 표기(R2-15)가 도우미에도 생겼습니다. R2-5는 추가한 평가 대조로도 막지 못한 경우입니다.
- RC-5의 `0cb5cbace`부터 `web/src/assistant/approvalPreview.ts:257-259`가 서버 문장을 우선합니다. 기존 `describe.ts:396-399`의 새 모델 번호가 요약에서 빠졌습니다(R2-17).
- RC-8의 `1dca9eaa7`이 초기화 표시를 모든 기본값으로 넓혔습니다. 검출 모델도 이제 0.6으로 단정합니다(R2-6). 이전 표시에도 실제 모델 기준은 없었습니다.
- R2-9의 표 생성과 R2-20의 일반 판정 저장 코드는 이번에 바뀌지 않았습니다. RC-2의 새 검사는 `backend/assistant/runtime.py:1442-1445`에서 대기열 동작에만 적용됩니다.

## 기존 수정에서 확인한 범위

- **RC-1, RC-2** · `backend/assistant/approval_values.py:241-263`에서 도구의 사진 표시 시간과 사전 표시 작업 시간을 제거하고 `runtime.py:1015-1024`에서 승인 요청의 표시 시간만 다시 붙입니다. `decision_preview.py:158-161,185-195`는 대기열에서 동의·합격을 거절하고 라인 사진의 두 번째 판정도 막습니다. 사진이 없는 대기열 카드에서 불합격과 이의 제기는 허용됩니다. 첫 판정도 불합격이면 두 번째 불합격은 서버에서 동의로 변환됩니다(`review_queue.py:628-636`). 합격으로 바뀌지는 않습니다. 사진이 있는 일반 판정 카드는 사진 로드와 확인 표시가 있어야 승인할 수 있습니다(`web/src/assistant/RunTimeline.tsx:691-695,797-807`). 팀 기본 역할, 프로젝트 관리자, 검사자, 라벨 담당자, 보기 전용의 다섯 경우에 검사 사진 동의가 거절됐습니다. 분류 사진의 독립 라벨을 제출한 뒤에도 도우미 동의는 차단되고 이의 제기는 저장됐습니다. 독립 라벨 제출 경로는 도우미 도구에서 제외됩니다(`backend/assistant/route_policy.py:42-43`).
- **RC-3, RC-7** · `backend/api/v2/approval_revision.py:101-111,169-183`의 폴더 검사, 첨부 검사, 실시간 검사, 모델 지정 네 경로에서 표본 설정 네 항목, 방향 표시, 판정 기준 개정, 운영 모델 번호와 미분류 키를 바꾸면 개정 값이 달라졌습니다. 여섯 작업 유형의 합성 상태로 계산한 결과이며 각 유형의 모든 작업을 실제로 접수한 결과는 아닙니다. `inspection.py:1028-1048`은 프로젝트 잠금 안에서 개정 값을 대조합니다. 첫 판정 가림은 검사 시작 때 고정하는 값에 포함되지 않습니다. 일반 판정·재검 경로의 별도 문제는 위에 적었습니다.
- **RC-4** · `backend/assistant/settings_preview.py:124-152`와 `backend/api/v2/store.py:130-141`이 실제 변경 직전에 다시 대조합니다. 관리자와 별도 계정의 프로젝트 소유자로 지정, 전처리, 모델 메모, 부품 키를 각각 바꿨습니다. 네 건 모두 승인 후 저장 요청이 412로 끝나고 소유자의 변경이 남았습니다. 지정 시 평가 정보와 메모 변경 시험의 모델 상태 확인은 대역을 썼습니다. 같은 계정의 두 세션은 기존 시험에서 별도로 다룹니다.
- **RC-5, RC-8** · 마지막 조회 전에 바뀐 놓친 불량 수는 기존 시험에서 잡습니다. 값 목록에서 일반 프로젝트의 기준 초기화는 기본값으로 보입니다. 평가 집합, 마지막 조회 뒤의 변경, 모델별 기본값까지 보장하지는 않습니다.
- **RC-6, RC-9** · 시작 시 자동 조회와 일반 프로젝트 카드에서는 현장 단위 등록을 건너뜁니다. 이상 탐지 가져오기 직후의 사진 삭제는 `store.preview_state`의 메모리 사본을 거쳐 정상 처리됩니다. 직접 조회, 지정 미리 보기, 제외, 스냅샷의 경로는 별도입니다.
- **창·재전송·재시작** · 설정 카드 전체를 받지 않은 다른 창의 승인은 거절됐습니다. 카드를 받은 창에서 승인한 뒤 두 창의 재전송이 모두 거절됐습니다. 대기 중인 실행과 사건만 별도 시험 DB로 복사해 런타임을 새로 만들었을 때 실행이 `interrupted`로 바뀌고 승인 대기 작업은 없었습니다. 공통 처리 근거는 `backend/assistant/api.py:706-737,781-810`, `backend/assistant/runtime.py:460-482`입니다.

## 범위의 한계

매 작업 유형·역할·도구·창·재시작의 모든 조합을 실행하지는 않았습니다. 실제 서버 프로세스 강제 종료나 여러 서버 프로세스의 동시 쓰기, 실제 카메라와 라인 장비, 실모델 정확도, 대규모 사진 처리량, 외부 모델 제공자, 브라우저 조작, 전체 백엔드 시험은 검증 범위에 넣지 않았습니다. 시험으로 확인한 내용은 저장, 승인, 조회 결과이며 실제 출하나 장비 응답까지 이어진다는 추정은 하지 않았습니다. 개발 서버에서 1분 평균 부하와 GPU 사용 상태를 먼저 확인하고 1분 평균이 40 이하일 때 CPU 시험을 시작했습니다.

## 개발 서버 시험 결과

시험 커밋은 `f731a15660d2f5f08e2a9ed57ec07cce49ccafe8`입니다. 예상 실패는 해당 결함이 재현됐다는 의미입니다. 같은 원인에서 여러 조건을 시험한 R2-1과 R2-5를 각각 한 건씩으로 묶었습니다.

| 범위 | 통과 | 예상 실패 | 건너뜀 | 그 밖의 실패 |
| --- | ---: | ---: | ---: | ---: |
| `backend/tests/test_crosscheck_astra_round2_2026_12_22.py` | 19 | 23 | 0 | 0 |
| `backend/tests/test_review_claude_astra_fix_2026_12_22.py` | 21 | 0 | 0 | 0 |
| 화면 `src/assistant`, `src/screens/help`, `src/manualPhrases.test.ts` 31개 파일 | 558 | 4 | 0 | 0 |

새 파일은 서로 보완하는 두 조건으로 나눠 42건을 한 번씩 실행했습니다. 첫 묶음은 11건 통과와 8건 예상 실패, 나머지는 8건 통과와 15건 예상 실패입니다. 세 묶음 모두 시험 실패가 없었습니다. 실행 명령의 최종 종료 값 1은 끝난 작업 번호를 마지막에 `ps`로 조회했을 때 일치하는 프로세스가 없어 나온 값입니다. 직전 검토에서 파일명을 명시한 백엔드 시험을 실행했습니다. 파일명 없이 묶음별 수만 적힌 17개·13개 파일의 전체 조합은 재현하지 않았습니다.

초안 시험은 15건 통과, 20건 예상 실패, 0건 건너뜀, 4건 실패였습니다. 팀 기본 역할을 직접 지정할 수 있다고 가정했고 보기 전용 계정에 도구가 숨겨지는 처리를 빠뜨렸습니다. 가져오기 두 시험은 시험용 분할을 예상값에 포함하지 않았습니다. 아래 네 건은 준비 절차를 수정한 뒤 위 결과에 포함했습니다. 앞 두 건은 통과했고 뒤 두 건은 각각 R2-11과 R2-10을 재현했습니다.

```text
backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_no_second_agreement_by_role[team]
backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_no_second_agreement_by_role[viewer]
backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_snapshot_after_import
backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_first_exclusion_after_import
```

개발 서버에서 시작한 시험 프로세스는 초안 pytest 한 개, 최종 pytest 세 개, 화면 시험용 npm·Vitest와 그 하위 작업입니다. 시험 및 조회가 끝난 뒤 작업 번호와 작업 폴더를 확인했습니다. 모두 정상 종료되어 강제 종료한 프로세스는 없었습니다. `mvr --drop`으로 이 작업의 개발 서버 사본과 임시 자료를 정리했습니다.

### 백엔드 예상 실패 목록

| 번호 | 시험 식별자 |
| --- | --- |
| R2-1 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_late_policy_cannot_release_photo[blind]` |
| R2-1 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_late_policy_cannot_release_photo[rule]` |
| R2-1 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_late_policy_cannot_release_photo[sampling]` |
| R2-2 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_second_review_after_rule_change` |
| R2-3 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_designation_round_trip_invalidates_decision` |
| R2-4 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_current_rule_is_usable_after_model_hold` |
| R2-5 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_designation_evidence_saved_as_reviewed[after_recheck]` |
| R2-5 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_designation_evidence_saved_as_reviewed[before_recheck]` |
| R2-6 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_reset_with_model_specific_threshold` |
| R2-7 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_get_project_tool_is_read_only` |
| R2-8 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_inspection_card_cannot_migrate_ledger` |
| R2-9 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_first_catalogue_reader_cannot_observe_partial_schema` |
| R2-10 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_first_exclusion_after_import` |
| R2-11 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_snapshot_after_import` |
| R2-12 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_pending_check_created_after_settings_card` |
| R2-13 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_removal_includes_excluded_originals` |
| R2-14 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_declining_designation_cannot_install_a_model` |
| R2-15 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_held_out_split_is_not_called_validation` |
| R2-16 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_blind_rejection_names_the_action` |
| R2-17 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_same_display_names_still_identify_both_models` |
| R2-18 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_legacy_trial_does_not_become_operating_inspection` |
| R2-19 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_prelabel_uses_reviewed_model_version` |
| R2-20 | `backend/tests/test_crosscheck_astra_round2_2026_12_22.py::test_blind_second_override_does_not_pass_rejected_part` |

### 화면 예상 실패 목록

`web/src/assistant/RunTimeline.test.ts`에서 승인 카드의 표시 문구와 승인 가능 여부를 확인했습니다.

| 번호 | 시험 제목 |
| --- | --- |
| R2-16 | 가림 상태의 두 번째 불합격 판정을 승인 전에 한글로 표시한다 |
| R2-12 | 두 사람 확인을 끌 때 이미 대기 중인 판정에 미치는 영향을 알린다 |
| R2-13 | 프로젝트 삭제 요약에서 보관 중인 제외 사진의 삭제 여부도 확인한다 |
| R2-17 | 같은 이름의 운영 모델을 바꾸는 지정 요약에서 모델 번호를 보인다 |
