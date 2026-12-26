# 이름표 확인 요청 교차 검토 · 2026-12-22

**병합하지 마십시오.** 중대 결함 10건과 경미한 결함 4건을 확인했습니다. 한 사람이 모델이 찾지 못한 불량을 양품으로 만들거나 다음 평가에서 뺄 수 있습니다. 요청이 열린 상태에서 고친 불량 위치도 확정 전에 평가와 내보내기에 쓰입니다. 기존 결과가 남더라도 다음 평가에서 불량이 사라지면 안전 조건을 충족하지 못합니다.

검토 대상은 `3a32898f6147dd16a6afdd56e5fe42bd9e8febef`입니다. 설계 기록 `docs/rebuild/ft-labelask-1-2026-12-22.md`, 설명서 `labelling-guide.md` 및 `quality.md`의 변경 부분과 작성자 시험을 먼저 읽었습니다. 제품 코드는 변경하지 않았습니다. 아래 파일은 별도 경로가 없으면 `backend/api/v2/` 기준입니다. 시험 이름은 `backend/tests/test_crosscheck_labelask_2026_12_22.py`의 함수명입니다.

## 확인한 결함

### A · major · 현재 양품 설정이 과거의 오분류를 바꿉니다

- 원래 정답은 NG, 예측은 OK입니다. 양품 이름을 바꾸는 것만으로는 보호가 유지됩니다. 하지만 예전 이름 OK로 새 종류를 만들면 기존 별칭이 없어집니다. 그 뒤 같은 사진을 새 양품 이름으로 바로 저장할 수 있습니다. 다른 종류를 새 양품으로 지정한 뒤 그쪽으로 옮겨도 같습니다.
- 양품 지정을 해제하고 사진을 OK로 옮긴 뒤 다시 OK를 양품으로 지정할 수도 있습니다. 대기 중 NG 자체를 양품으로 지정하면 이름표 문자열은 그대로여도 다시 평가한 자료에서는 양품입니다. 이때 바뀐 이름표 수는 0입니다.
- `label_requests.py:143–150,185–197,620–628`, `routes.py:626–635,1591–1604,3640–3645`, `store.py:244–252,282–287`. 설정 변경이 자동 합격 예외를 해제하는 것과 개별 사진의 근거 보존은 별개입니다.
- `test_role_does_not_turn_a_pending_defect_good`, `test_recorded_miss_survives_class_changes`.

### B · major · 미지정·제외·삭제로 시험 대상에서 빠집니다

단건과 일괄 이름표 지우기, 사진 제외, 단건과 일괄 삭제를 각각 실행했습니다. 원래 시험 목록에는 사진이 남습니다. 다시 평가할 때는 현재 사진이나 이름표가 없으면 제외하므로 한 사람이 분모를 줄입니다. 제외된 수를 적는 것만으로는 두 사람 확인을 대신할 수 없습니다. `label_requests.py:218–232`, `routes.py:1383–1406,1498–1517,1549–1570,3622–3639,3665–3676`, `photo_work.py:317–349`. `test_miss_stays_in_the_denominator`.

### C · major · 같은 원본을 양품으로 다시 등록할 수 있습니다

삭제한 사진의 바이트를 그대로 사용했습니다. 일반 가져오기와 이름표 교환의 폴더 방식 모두 새 사진 번호로 양품을 등록합니다. 삭제 기록에는 원본의 해시가 남아 있지만 놓침을 찾을 때는 사진 번호만 씁니다. `store.py:303–307`, `routes.py:1077–1111`, `label_exchange.py:582–591,937–966`, `label_requests.py:176–184`. `test_reimport_preserves_miss_by_content`, `test_reindex_preserves_missed_content`.

### D · major · 검출 기준을 두 번 바꾸면 앞선 놓침이 없어집니다

기본 기준 0.5에서 놓침이 없고 0.9에서 놓쳤다가 0.7에서 다시 찾는 검출 결과를 사용했습니다. 실제 저장 함수를 두 번 호출하면 두 번째 결과가 첫 번째 파일을 덮습니다. 이후 마지막 박스를 지우고 확인 완료로 저장할 수 있습니다. 추론은 대역을 썼습니다. `backend/engine/getitune_detection.py:75–95`, `routes.py:523–540,2709–2716`, `label_requests.py:156–166,185–199`. `test_second_cutoff_does_not_erase_the_first_miss`.

### E · major · 모델 비교에만 저장된 놓침을 읽지 않습니다

같은 시험 목록으로 두 모델의 비교 결과를 저장하고 양품으로 바로 변경했습니다. 사진별 놓침이 `comparisonScores`에 있지만 저장 전 검사 대상은 기본 결과, 검출 파일, 다시 평가한 기록뿐입니다. `training_options.py:672–685,1055–1068`, `label_requests.py:185–208`. `test_saved_comparison_is_also_evidence`.

### F · major · 박스와 마스크를 미확인 상태로 비우면 평가에서 빠집니다

마지막 표시를 지우고 확인 완료로 저장할 때는 거절합니다. 같은 편집을 미확인으로 저장하면 해당 사진은 다시 평가할 때 미지정으로 빠집니다. 학습도 확인한 사진만 고릅니다. `routes.py:3112–3135,3631–3639`, `segmentation.py:211–230,342`, `detection.py:216`. `test_empty_draft_preserves_evaluation_truth`.

### G · major · 위치를 바꾼 순간 확인 전 표시가 정답이 됩니다

검출 박스 또는 분할 영역의 왼쪽 좌표를 10에서 110으로 옮겼습니다. 두 영역은 겹치지 않습니다. 표시가 하나라도 남으면 혼자 직접 저장할 수 있습니다. ‘불량 표시 고치기’를 맡은 사람이 같은 편집을 하면 요청은 확인 대기인데 다시 평가한 입력, 학습용 고정 자료, COCO 내보내기 모두 새 위치를 사용합니다. 원래 영역에서 놓친 근거가 사라집니다. 확인 대기 장수와 함께 ‘원래 이름표로 평가’라고 설명하는 화면도 이 경우에는 사실과 다릅니다.

`label_requests.py:152–153,277–282,565–573,644–645`, `routes.py:2144,3112–3135,3635–3649`, `segmentation.py:207–228`, `model_manifests.py:95–103`, `label_export.py:31–45,128–132`, `web/src/messages.labelRequests.ts:104`, `web/src/screens/result/ModelRecord.tsx:290`. `test_missed_region_remains_until_agreement`.

### H · major · 확정 뒤 이름만 바꿔도 두 사람의 기록이 직접 저장으로 바뀝니다

확정 뒤 다시 평가하기 전에 양품 이름을 변경했습니다. 사진에는 요청·확정 기록이 남아 있지만 이름 변경으로 판 번호가 올라가므로 평가 요약에는 확정자가 혼자 직접 저장했다고 나옵니다. `routes.py:1653–1658`, `label_requests.py:585–590,634–639`. `test_rename_after_agreement_preserves_both_people`.

### I · minor · 무효 요청이 대기 목록에 남습니다

요청 후 다른 불량 종류로 바꾸면 무효 건수는 1, 대기 건수는 0입니다. 그런데 대기로 조회하면 1건, 종료로 조회하면 0건입니다. 무효로 계산한 행을 그대로 대기 목록에 넣습니다. `label_requests.py:315–325,436–458`. `test_outdated_request_is_not_in_open_page`.

### J · major · 제외한 사진을 복원하고 확정하면 변경 이력이 빠집니다

한 번 제외한 채 평가하고 복원한 뒤 두 사람이 불량을 양품으로 변경했습니다. 다음 평가에는 그 사진이 들어가지만 직전 평가와 공통인 사진만 비교하므로 변경 방향과 두 사람이 빠집니다. 공통 사진의 비교 분모는 유지하되 다시 포함된 사진의 변경 근거를 별도로 보여야 합니다. `photo_work.py:358–386`, `label_requests.py:610–623,640–645`. `test_restored_and_confirmed_is_accounted_for`.

### K · major · 과거에 확인자 기록이 없으면 실제 변경도 이름 변경으로 셉니다

이전 자료에서 저장한 사람과 시각이 모두 비어 있는 NG → OK 변경을 재현했습니다. 이름표 자체가 바뀌었는데 두 기록이 모두 없다는 이유로 단순 이름 변경으로 분류합니다. 과거 기록의 출처를 모르는 경우에는 변경 방향과 확인자 미상을 구분해야 합니다. `model_manifests.py:219–225`, `label_requests.py:623–633`. `test_legacy_defect_to_good_is_not_a_cosmetic_rename`.

### L · minor · 양품 이름을 바꾸면 결과 화면에서 놓침 묶음이 바뀝니다

원래 OK로 예측한 오분류가 양품 이름을 ‘양품’으로 바꾼 뒤 기타 오류로 표시됩니다. 서버는 이전 별칭으로 여전히 놓침을 인식합니다. 화면은 현재 이름 한 개만 비교합니다. `web/src/domain/wrong.ts:8–14`, `web/src/screens/result/ReviewView.tsx:136–159,526,603,759`, `web/src/api/http/mapping.ts:483–519`. 화면 시험은 `web/src/domain/crosscheckLabelAsk.test.ts`, 서버 대조는 `test_alias_rename_alone_keeps_the_historical_miss`입니다.

### M · minor · 확인 요청 501번째부터 목록과 사진 상태가 누락됩니다

서버는 최대 500건씩 다음 쪽을 읽을 수 있습니다. 이력 화면은 500건에서 ‘더 보기’를 없애고 사진별 상태도 첫 500건만 조회합니다. 대기 중인 501번째 사진에 다시 요청하는 단추가 나옵니다. 서버의 중복 요청 거절은 유지됩니다. `paging.py:10–11`, `label_requests.py:442–458`, `web/src/api/labelRequests.ts:23–24`, `web/src/screens/access/LabelRequestList.tsx:18–23,96–101`, `web/src/screens/access/LabelRequest.tsx:75–85,146–156,244–248`. 화면 시험은 `web/src/screens/access/crosscheckLabelAsk.test.tsx`, 서버 대조는 `test_history_can_fetch_the_501st_record_by_offset`입니다.

## 변경 경로별 검토 범위

경로 앞의 `/api/v2/projects/{project_id}`는 생략했습니다. ‘읽음’은 구현을 따라간 범위입니다. 개별 동작을 실행했다는 뜻은 ‘실행’으로만 표시했습니다.

| 화면과 경로 | 확인한 범위 |
| --- | --- |
| 결과의 오판정, 사진과 이름표의 단건·선택·끌기·단축키, 직접 API | `PATCH /photos/{photo_id}`, `POST /photos/move`에서 `routes.py:1369–1462,1483–1518`로 이어집니다. 분류와 이상 영역의 즉시 양품 저장 거절, 일반 변경과 A·B를 실행했습니다. 화면 호출부는 `ClassificationBoard.tsx:434–485,645,727,825,935`, `ReviewView.tsx:754–784`를 읽었습니다. |
| 종류·양품 지정·모델 선택 | 프로젝트 PATCH, `/labels` 생성·이름 변경·삭제, 이전 경로 `/labels/{label}`, `PUT /models/{model_id}/active`, 모델 삭제를 읽었습니다. 같은 이름으로 합치는 변경과 사용 중인 종류 삭제의 거절, 별칭, 설정 변경, 운영 모델만 교체한 상태를 실행했습니다. 별도 종류 병합 API는 확인하지 못했습니다. 모델 삭제는 `lifecycle.py:428–466`에서 기존 작업에 삭제 시각과 요약을 추가합니다. |
| 사진 가져오기·교환·중복 | `/imports/reserve`, `/imports`, `/label-imports`, `/label-imports/folder`, `/label-imports/apply`를 읽었습니다. 일반 등록·교환 재등록, 기존 검출 사진에 덮어 붙이기를 실행했습니다. `label_exchange.py:643–689`는 붙이기 대상을 미확인 초기 상태로 제한합니다. 기존 요청은 `photo_duplicates.py`의 중복 정리 검사 대상이지만 일반 삭제에는 같은 조건이 없습니다. |
| 삭제·제외·복원·재색인 | `DELETE /photos/{photo_id}`, `POST /photos/delete`, `/photos/exclude`, `/photos/restore`, `/photos/reindex-preview`, `/photos/reindex`를 실행했습니다. `/photos/excluded/delete`는 구현만 읽었습니다. B·C·J와 연결됩니다. 외부에서 원본을 양품 폴더로 옮긴 뒤 재색인할 때도 새 번호를 부여합니다. `routes.py:3548–3589`. |
| 표시·사전 박스·초안 | `PUT /photos/{photo_id}/annotation`, `/mask`, `POST /photos/{photo_id}/prelabel/{job_id}/review`를 실행했습니다. 빈 사전 박스 확인에도 `prelabel.py:703–712`가 적용됩니다. `/photos/{photo_id}/smart-proposal/{proposal_id}`와 `/label-drafts/decide`는 표시 채택 후 미확인으로 저장합니다. `smartlabel.py:241–304`, `label_drafts.py:933–985`를 읽었습니다. 제안 생성 모델은 실행하지 않았습니다. |
| 검토·현장 후보 | `/label-requests`, `/review/actions`의 요청·맡기·확정·유지·취소를 실행했습니다. 독립 표시 `/review/label-check`와 반려는 `label_quality.py:390–464`, 현장 후보·고정 평가 목록은 `field_learning.py:234–289,342–367`을 읽었습니다. 현장 후보는 확정 이름표가 없을 때 제안만 기록합니다. |
| 분할·사진 정리·스냅숏 | 학습·후보 탐색 시 `routes.py:2041–2068`, `training_options.py:1128–1197`, `detection.py:150–188`을 읽었습니다. 현재 분할을 바꿔도 원래 시험 목록은 유지되는지 실행했습니다. `photo-organize/assign, apply, csv`는 담당·그룹·메타데이터를, `/snapshots` 생성·삭제는 별도 목록을 다룹니다. `photo_work.py:185`, `photo_tags.py:669,750,926,964`. |
| 도우미 | 사진 편집, 일괄 이동, 빈 박스, 확인 요청 승인 카드 및 검토 동작 구분을 작성자 시험으로 실행했습니다. `backend/assistant/photo_edits.py:180–199,223–264`, `approval_revision.py:39–45,138–142`를 읽었습니다. 도우미가 승인받은 변경도 같은 API의 저장 규칙을 따릅니다. |
| 구형 편집기·이름표 묶음·프로젝트 복원 | `backend/api/routes_annotation.py:386,423,763,785`의 저장·일괄·삭제·복원, `routes_dataset.py:589,770,796,1546`의 가져오기·분할·종류 지정, `routes_dataset_metadata.py:108,120,155`, `routes_dataset_versions.py:324,499`, `routes_project.py:535,585–608,649–660`의 설정·묶음 추가/활성화·백업·복원, `routes_dataset_imports.py:71,102,204,302,378`의 반영·복원을 경로 수준에서 읽었습니다. 이 경로들이 새 카탈로그에 같은 변경을 재현하는지는 미검증입니다. 별도의 v2 프로젝트 복제·이름표 묶음 삭제/복원 경로는 찾지 못했습니다. |

## 확인한 정상 동작과 한계

- 요청만 하면 원본이 유지됩니다. 같은 사진의 요청 중복, 취소한 요청 재사용, 이름표를 고친 뒤 이전 요청으로 확정하는 동작은 허용되지 않았습니다. 다른 모델이 운영 모델이 되어도 보존된 기존 오분류는 계속 검사합니다. 확인 사유와 당시 기록은 `label_requests.py:245–266,412–418`에서 요청과 함께 저장됩니다. 단순 확인 요청과 표시를 직접 고치는 요청은 G처럼 다릅니다.
- `label_requests.py:28–31,328–333,529–553`, `access.py:187–195`, `review_queue.py:23–25,415–420,657–698`을 읽었습니다. 목록·상세·사진별 상태는 프로젝트 읽기 권한, 요청·취소는 검토 권한이 필요합니다. 취소는 본인이나 담당자·관리자로 한정됩니다. 확인 목록은 이름표 작업 권한을 요구합니다. 관리자·담당자·일반 팀원·이름표 작업자·검사 담당자·열람자에 대해 작성자 시험과 새 역할 시험을 대조했습니다. 두 프로젝트의 정상 목록도 구분했습니다.
- 확인자는 현재 표시와 제안, 요청한 사람, 사유, 놓침 여부와 평가 당시 정답을 봅니다. 이 항목에는 모델의 확신도나 별도 검사 판정 필드가 없습니다. 제안과 놓침 표시로 양품 예측을 추론할 수 있으므로 독립 판독용으로 볼 수 없습니다. 검사 두 번째 확인은 별도 종류이며 `review_queue.py:529–544`가 앞선 판정을 숨깁니다. 기존 검사 독립 확인 회귀 시험 범위를 넘어 동일한 실물의 두 업무를 연결하는 검증은 하지 않았습니다.
- `review_claims.py:34–37`은 요청자와 현재 사용자 이름을 비교합니다. `backend/team_server.py:103–107`, `backend/engine/shared_accounts.py:132,614–642`에서 표시 이름 변경과 비활성화는 로그인 이름을 바꾸거나 해제하지 않습니다. 사용자 한 명 설치, 요청자 본인과 다른 사용자의 동작은 작성자 시험으로 확인했습니다. 계정·세션 악용, 다른 사람 행세나 취약점 탐색은 수행하지 않았습니다. 한 사람이 여러 계정을 쓰는 상황은 판별하지 못합니다.
- 다시 평가할 때 원래 시험 분할과 원본 해시를 대조하고 새 결과를 추가합니다. 기존 평가와 학습 자료가 유지되는지, 확인 전 일반 분류 요청의 COCO 내보내기와 시험 분할이 유지되는지 확인했습니다. `designation.py:904–917`은 다시 평가한 숫자만으로 자동 합격 근거를 인정하지 않습니다. 실제 설비에서 자동으로 합격했다는 결론은 내리지 않았습니다.
- 모델 결과와 보고서는 `routes.py:2667–2761`, `classification_assessment.py:119–147`, `reports.py:83–100`, `report_tables.py:418–470`을 읽었습니다. 결과에 훈련 당시 정답과 지금 편집할 이름표를 구분하며 당시 자료와 현재 판정 기준을 함께 사용합니다. HTML·엑셀·CSV 파일을 직접 모두 생성해 값과 화면을 대조하지는 않았습니다.
- 이전 자료는 확인자·시각이 없는 변경을 합성했습니다. 요청 도중 시작 시점의 마이그레이션을 반복하고 카탈로그 복원 경로 재기록 함수도 실행했습니다. 이전 실행 파일과 새 실행 파일을 교대로 구동하거나 전체 백업을 다른 설치에 복원하지 않았습니다. 한 번도 평가되지 않은 사진과 기록이 전혀 없는 결과는 이 검토로 판별할 수 없습니다.

## 시험 기록

개발 서버에서 부하와 GPU 현황을 먼저 확인하고 1분 부하가 40 이하일 때 시작했습니다. CPU를 사용했습니다. 원본 시험과 새 시험의 결과는 합산하지 않았습니다.

| 실행 대상 | 기준 커밋 | 통과 | 건너뜀 | 예상 실패 | 실패 |
| --- | --- | ---: | ---: | ---: | ---: |
| 작성자가 명시한 분야의 백엔드 회귀 시험 | `3a32898f6` | 1,739 | 7 | 2 | 0 |
| 새 백엔드 파일 전체 | `8e37db1cb` | 14 | 0 | 28 | 0 |
| 웹 단위 전체 203개 파일 | `8e37db1cb` | 2,026 | 0 | 3 | 1 |

독립 백엔드 시험은 마지막 근거 검증에서 발생하는 `LostEvidence`만 `strict=True`로 예상 실패 처리했습니다. A 4건, B 5건, C 3건, D 1건, E 1건, F 2건, G 8건, H·I·J·K 각 1건입니다. L·M은 각각 1건, 2건의 웹 `it.fails`로 재현했습니다. 서버에서 이름 변경 직후 놓침 보호가 유지되는지, 501번째 이력이 실제로 반환되는지도 별도로 확인했습니다. 독립 시험은 합성 원본, 고정한 오판정, 실제 저장·조회와 평가 자료 생성 코드를 사용했습니다. 새 시험에서 모델을 다시 학습하지 않았고 평가 입력 검증에는 추론을 대체했습니다. 12장 중 1장을 뺀 B는 평가 입력이 11장으로 줄어듭니다. 이 수치는 실제 모델의 성능이나 자동 합격률이 아닙니다.

**N · minor · 웹 단위 시험 실패.** `web/src/styles/hygiene.test.ts > 전역 스타일 위생 > className 문자열이 정의되지 않은 클래스를 쓰지 않는다`가 실패했습니다. `web/src/screens/access/LabelRequest.tsx:280`의 `ask-label`이 CSS에 정의되지 않아 `web/src/styles/hygiene.test.ts:128–133`의 기존 검사에 걸립니다. 기존 검사를 예상 실패로 바꾸지 않았습니다. 이 문제로 실제 판정이 바뀌는 현상은 확인하지 못했습니다. 추가한 웹 파일 두 개의 ESLint와 Prettier 검사는 통과했습니다.

최초 독립 시험 `c60ca1676`은 12 통과, 27 예상 실패, 2 실패, 건너뜀 0이었습니다. 다음 두 시험의 준비 오류를 고쳤습니다.

- `backend/tests/test_crosscheck_labelask_2026_12_22.py::test_published_project_role_contract[team]`에서 새 프로젝트의 기본 역할이 열람자여서 팀원 시험을 잘못 구성했습니다. 기본 역할과 실제 반환 역할을 명시했습니다.
- `backend/tests/test_crosscheck_labelask_2026_12_22.py::test_legacy_defect_to_good_is_not_a_cosmetic_rename`에서 예전 자료를 구성할 때 파일 이동 기록을 여는 절차를 빠뜨렸습니다. 이동 기록을 열고 다시 실행해 K를 재현했습니다.

`bd1ebcd5a`에서 위 두 시험을 고치고 501번째 이력 조회 시험을 추가했습니다. `8e37db1cb`에서 새 웹 시험의 타입 가져오기 린트 오류를 고쳤습니다. 처음과 최종 웹 단위 시험의 실패 제목과 건수는 동일합니다.

### 백엔드 회귀 시험 목록

설계 기록에 파일명 대신 묶음 이름만 있는 경우 해당 분야 파일을 골랐습니다. 전체 백엔드 묶음은 실행하지 않았습니다. 다음은 `backend/tests/` 아래에서 실행한 파일과 한 건의 지정 시험입니다.

```text
test_label_requests.py
test_crosscheck_review_guard_2026_12_20.py
test_label_quality.py
test_review_claims.py
test_v2_model_manifests.py
test_assistant_photo_edits.py
test_assistant_codex_tools.py
test_assistant_route_metadata.py
test_assistant_write_values.py
test_assistant_tool_disclosure.py
test_assistant_collection_pages.py
test_project_roles.py
test_api_v2_segmentation.py
test_api_v2_detection.py
test_api_v2_photo_duplicates.py
test_error_catalog.py
test_team_server.py
test_team_assistant.py
test_assistant_decision_preview.py
test_assistant_data_boundary.py
test_api_v2_prelabel.py
test_inspection_region.py
test_mask_exchange.py
test_v2_photo_organize.py
test_review_security_fixes_2026_12_17.py
test_review_pace_2026_12_20.py
test_field_evidence.py
test_v2_hardening_contract.py
test_product_data_workbench.py
test_team_smoke_catalogue.py
test_assistant_product_journeys.py
test_api_v2.py::test_wrong_photo_keeps_its_photo_after_it_is_moved
```

### 브라우저와 정리

`8e37db1cb136b8697671c3354e710cb17600befd`에서 아래 36건 모두 통과했습니다. 건너뜀과 실패는 모두 0건입니다.

| 환경 | 통과 | 시험 범위 |
| --- | ---: | --- |
| 가짜 자료 | 32 | `web/e2e/`의 `label-confirmation.spec.ts`, `label-quality.spec.ts`, `review-steady.spec.ts`, `result-decision.spec.ts`, `second-check.spec.ts` |
| 한 사람 서버 | 3 | `web/e2e-http/`의 `label-confirmation.spec.ts`, `result-correction.spec.ts`, `journey.spec.ts` 중 양품/불량 분류 한 건 |
| 격리한 팀 서버 | 1 | `web/e2e-team/label-confirmation.spec.ts` |

시험 서버만 사용했습니다. 가짜 자료는 임시 설정으로 같은 프로세스에서 웹 미리 보기를 열고 닫았습니다. 한 사람 서버는 종료 대상이 해당 프로세스 번호 하나가 되도록 시험 시작 파일의 임시 사본을 사용했습니다. 팀 서버는 저장소의 격리 실행 스크립트를 사용했습니다. 첫 브라우저 명령에서 가짜 자료 32건이 끝난 뒤 셸 인용 오류가 있어 한 사람·팀 서버 시험은 별도 명령으로 실행했습니다. 브라우저 전체 묶음, 실제 언어 모델의 도구 선택, 실제 설비 검사는 진행하지 않았습니다.

개발 서버에서 시작한 부하 확인용 셸과 대기 명령, pytest와 학습 하위 작업, npm·Vitest·ESLint·Prettier, Vite·Playwright·브라우저, 시험 백엔드와 로컬 수신기, 팀 서버와 시험용 인증 서버의 종료를 확인했습니다. 처음 잘못된 인터프리터 이름으로 시작한 대기 셸은 해당 프로세스 번호로 종료하고 하위 대기 명령이 끝난 뒤 다시 시작했습니다. 마지막에 작업 폴더를 사용하는 남은 프로세스는 0개였으며 `mvr --drop`으로 개발 서버의 검사 사본과 임시 폴더를 정리했습니다.

## 다시 판단할 조건

양품 역할·이전 이름·모델·판정 기준이 바뀌어도 평가 당시의 불량 근거를 보존해야 합니다. 사진 제외나 동일 원본의 새 번호 등록, 위치 편집에도 같은 확인 조건이 필요합니다. 확인 전 편집은 학습·평가·내보내기에서 분리하고 다시 들어온 사진과 이름 변경 뒤에도 변경한 두 사람을 추적할 수 있어야 합니다. 예전 자료에서 확인자를 모를 때는 그 사실을 표시해야 합니다. 수정 뒤 재현 시험의 예상 실패 표시를 걷어 내고 미검증 범위와 함께 재검토하십시오.
