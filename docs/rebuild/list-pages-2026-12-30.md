# 확인할 일 목록과 두 사람 확인 · 2026-12-30

마지막 시험 대상은 294a77d12f를 병합한 뒤 홈 요약 재시도를 고친 84aaaa24f2다. [병합 뒤 결과와 남은 확인](#294a77d12f-병합과-lp1-재확인)에 LP1과 서버 검토자 시험의 예상 실패 표시를 구분해 적었다.

## 모델 전체의 합격을 보류할 때 기존 화면이 하는 말

오늘의 `HeldLine`은 프로젝트별로 ‘자동 합격 보류’와 결과 확인 링크를 표시한다. 재검 묶음은 종류와 장수, 내가 맡은 수, 처음 열 검사를 표시한다. ‘다시 확인’은 첫 사진의 사유까지 표시하지만 모델 전체의 보류는 이 사진 목록에 없었다. 운영 현황의 ‘지금 할 일’은 검사별 재검 수와 시작 단추, 라인과 두 사람 확인을 따로 둔다. 여섯 사유 모두 해당 사유로 보류한 합격 수를 따로 알 수 없었다.

| 사유 | 별도로 볼 수 있던 내용 | 목록에 없던 안내 |
|---|---|---|
| 운영 모델 변경 | 운영 현황에서 현재 운영 모델과 지정 이력 확인 | 이전 모델의 합격 수와 모델 지정 화면 |
| 판정 기준 또는 자동 합격 목표 변경 | 결과 확인의 판정 기준, 운영 현황의 자동 합격 기준 | 변경 뒤 보류 수와 기준 확인 경로 |
| 검사 영역 변경·가림 | 결과 확인의 이전 검사 영역 표시와 평가 여부 | 영향받는 합격 수와 검사 영역 확인 경로 |
| 양품 이름표 누락·변경 | 결과 확인에서 현재 이름표와 학습 때 이름표가 다르면 안내 | 보류 수와 양품 이름표 확인 경로 |
| 운영 모델 파일 변경·확인 불가 | 운영 현황에 파일 문제와 자동 판정 중지 안내 | 보류 수와 파일 확인 경로 |
| 평가가 기준 미달 | 결과 확인에서 현재 평가와 합격 근거 확인 | 보류 수와 평가 확인 경로 |

## Y9, Y11, R744

불합격의 다음 사진은 미리 받은 이미지를 쓸 수 있지만 순서는 누른 뒤 이 사진과 저장 중인 사진을 제외하고 다시 읽는다. 저장과 다음 장 열기는 계속 겹쳐 진행한다. 마지막 장이면 전송 결과를 기다린 뒤 한 번 더 조회한다.

전문가 답 저장 성공 뒤 프로젝트의 확인 목록, 이름표 품질, 질문을 각각 갱신하고 응답을 기다리지 않고 안내와 오늘 이동을 실행한다. 오늘의 목록은 별도 키다. 열린 맡기는 30초 안에 답이 없으면 ‘이 사진을 누가 맡았는지 확인하지 못했습니다.’와 다시 시도 단추를 보인다. 이 제한은 화면의 대기를 끝낸다. 이미 보낸 HTTP 요청은 취소하지 않는다.

기존 여정은 누른 뒤 2초 내 이동하지 못하면 다시 누르기부터 했다. 2초 뒤 이동에 성공해 단추가 사라지면 다음 차례부터 주소를 검사할 수 없었다. 이제 먼저 도착했는지 확인하고, 남은 단추만 누른다. 서버가 답을 저장한 뒤 재조회가 늦어지고 이 재시도가 겹치면 두 환경의 실패를 모두 설명할 수 있다. 답 쓰기 자체의 잠금 대기나 화면 준비 지연도 가능하다. 두 실행의 추적이 없어 같은 원인이라고 단정할 수 없다.

## 대기 상한이 남은 호출

`api/http/client.ts`의 공통 요청은 변경하지 않았다. 주기 조회 간격은 요청 시간 제한이 아니다.

| 호출 | 응답이 끝나지 않을 때 |
|---|---|
| 프로젝트 목록과 홈 요약, 오늘의 review 요약 | 첫 화면은 불러오는 안내가 남는다. 새 확인 목록을 받기 전에 이전 화면의 맡기 단추를 다시 열지 않는다. 이미 열린 화면에서 갱신 중이면 이전 목록이 남을 수 있다. |
| 질문을 가리킨 review focus, 끝난 맡기의 focus와 다음 두 건 | 지정한 질문으로 초점을 옮기지 못하거나 종료 사유와 다음 건이 나타나지 않는다. |
| 이름표 품질, 사진 질문 | 품질 화면은 조회 중이거나 이전 값이 남는다. 사진은 받은 질문만 보여 주며 첫 응답이 없으면 질문 목록이 비어 보인다. 둘 다 저장된 전문가 답의 이동을 막지 않는다. |
| 맡기·해제·전문가 답 쓰기, 일반 이름표 확정 뒤 자료·결과 갱신 | 쓰기 중 단추가 잠긴다. 성공 응답이 오기 전에는 저장됐다고 알리지 않는다. 병합 뒤 일반 확정도 후속 조회를 기다리지 않는다. |
| 운영 현황의 두 사람 확인·라인 요약, 라인 목록 쪽 읽기 | 첫 조회 중 안내가 남고 해당 시작 단추나 다음 쪽이 열리지 않는다. |
| 한 장씩 확인의 이견 정리 후 다음 묶음·맡기 만료 시각, 검사 사진과 판정 변경분 | 다음 건이나 만료 시각이 나타나지 않는다. 사진을 기다리거나 기존 판정이 남는다. |
| 두 번째 확인의 남은 수, 미리 읽기, 다음 목록·맡기, 판정 저장, 되돌리기 전 검사와 행 읽기·삭제·다시 맡기 | 남은 수나 미리 받을 사진이 없을 수 있다. 저장 후 다음 목록이나 맡기가 지연되면 여는 중에 머문다. 불합격 저장 중에는 다음 사진에서 저장 중으로 표시할 수 있다. 되돌리는 동안 확정은 잠긴다. |

## 준비 중

검색은 HTTP 오류에 담긴 서버 문장을 표시한다. 결정 검색은 수동 재시도, 보류 기록은 주기 조회도 한다. 확인할 일에서는 `records_preparing`만 중립적인 상태로 알리고 5초 뒤 같은 조건으로 다시 읽는다. 다음 장은 이미 저장한 답을 다시 보내지 않는다. 다른 거절은 원래의 오류와 수동 재시도를 유지한다.

## 연결을 끊어 확인한 범위

- `second-check.spec.ts`의 ‘두 사람 확인: 검사 사진을 단축키로 한 장씩 이어서 확인하고, 다 보면 오늘로 돌아간다’에서 마지막 확정 뒤 이전 사진으로 가면 마침 칸이 사라지고 그 사진의 확정 단추가 꺼져 있어야 한다. 다음으로 돌아오면 마침 칸이 다시 나타난다. `endsHere`에서 `&& endsOn(opened, decided)`를 지우면 이전 사진에도 마침 칸이 하나 남았다. 병합 전의 다른 등가 조건으로 바꾼 실험은 아니다.
- `undo-keys.spec.ts`의 ‘되돌리기와 이전 다음에 누른 키는 보고 있는 사진에만 닿는다’에서 한 장만 답한 다른 검사를 먼저 맡았다. 답 뒤 ‘다른 검사의 No. 4 · 동의로 기록했습니다’ 전체를 기대한 곳에 ‘No. 4 · 동의로 기록했습니다’만 나왔다. 번호는 첫 사진에서 읽는다.
- `waiting-pass.spec.ts`의 ‘두 사람 확인을 기다리는 합격은 검사 표에서 재검이고, 두 번째 사람이 동의하면 합격이다’에서 서로 다른 검사의 1번 두 장 사이에 답 저장을 보류했다. ‘다른 검사의 No. 1 · 답을 저장하는 중입니다’ 대신 ‘No. 1 · 답을 저장하는 중입니다’가 나왔다. 저장 뒤에도 검사 구분을 확인한다.
- mvg team 52703959987에서 두 연결을 빼고 2통과, 2실패, 1오류, 0건너뜀. 위 순서로 첫 시험이 마침 칸을 검출했다. 둘째 시험은 새로 만든 지역 변수와 함수가 같은 이름이라 오류가 났고 셋째는 이전 단계의 불합격도 대기 중인데 추가한 두 검사만 가정해 실패했다. 시험 준비를 수정했다.
- mvg team 52705949895에서 `answeredNo` 두 곳을 `I.rowNo(lastPhoto.id)`로 바꾼 채 위 둘째와 셋째 파일을 다시 돌려 0통과, 2실패, 0오류, 0건너뜀. 두 시험 모두 위 문장 차이로 실패했다. 두 연결을 복원한 mvr team에서 세 파일 전체 5통과, 0실패, 0건너뜀이다.
- 같은 mvr team에서 합성 사진을 쓰는 팀 서버에 준비 중 503 응답을 한 번씩 넣었다. 오늘과 운영 현황의 ‘지금 할 일’은 자동으로 다시 읽었다. 두 번째 확인은 사진 번호가 그대로였고, 저장한 동의는 한 번만 전송한 채 다음 장을 열었다. 1366×768과 1920×1080에서 세 준비 안내와 운영 현황의 통신 오류를 각각 원래 크기로 봤다. 오늘에는 빈 목록이라는 말이 없고, 두 번째 확인은 열었던 사진 옆에 두 줄로 안내했다. 운영 현황은 실제 통신 오류 때만 붉은 글자와 다시 시도 단추를 보였다. 겹치거나 잘린 문구는 없었다.

## 실행 기록

- mvr에서 첫 서식 명령은 파일 목록의 위치를 잘못 넘겨 실행되지 않았다. 파일을 명시해 다시 정리했다. 타입 검사 통과. 전체 lint는 변경하지 않은 `src/crosscheckDraftsThird.test.tsx:276`의 `consistent-type-imports` 오류 1건에서 멈췄다.
- mvr 첫 전체 웹 단위 시험은 3,683통과, 13예상 실패, 1실패, 0건너뜀이다. `src/crosscheckListread.test.tsx`의 ‘한 장씩 확인에서 이견 정리 뒤 준비 중이면 같은 목록을 다시 읽고 다른 오류는 반복하지 않는다’에서 대역이 대기 중인 변경 요청이 없다는 상태를 주지 않아 렌더링이 실패하고 조회 정리 중 취소 오류도 났다. 대역의 초기 상태를 고쳤다. Y9, Y11, 세 조회를 함께 보류하고 저장 안내와 이동을 확인한 시험, 30초 제한 시험은 첫 실행부터 통과했다.
- mvr 두 번째 전체 웹 단위 시험도 3,683통과, 13예상 실패, 1실패, 0건너뜀이다. 같은 시험에서 서버 렌더링을 새로 붙일 때 초기 읽기를 다시 시작해 준비 안내가 빈 값이었다. 이미 열었던 목록의 갱신을 재현하도록 초기 자료와 `refetchOnMount: false`를 주고 조회 완료 뒤 검사했다. mvr에서 `src/crosscheckListread.test.tsx` 전체 6통과, 0실패, 0건너뜀. 서버 렌더링의 `useLayoutEffect` 경고는 남았다.

## 모델 보류와 사진 수

첫 병합 df7537e08f에는 62e3061af7까지의 서버 변경이 들어갔다. 생성된 `ReviewQueueView.modelStops`를 오늘과 확인 목록에서 그대로 받는다. 응답에 이 필드가 없는 경우와 준비 중에는 줄을 표시하지 않는다.

- 오늘은 원래 읽던 프로젝트 중 응답에 사진 배열이 있고 조회 실패로 표시되지 않은 프로젝트에 한해 이름과 사유별로 한 줄을 둔다. ‘합격 N장 보류’는 삭제한 검사와 비운영 검사를 제외한 해당 사유의 모델 단독 합격 기록 수다. 재검 목록의 장수와 맡기 단추는 계속 사진 묶음에만 있다. 프로젝트별 자동 합격 가능 여부와 모델 파일 이상에 대한 기존 경고에는 사진 수를 더하지 않는다.
- 운영 현황의 ‘지금 할 일’은 현재 프로젝트만 같은 기준으로 표시한다. 검사별 재검 합계에는 모델 보류가 들어갈 수 있지만 모든 사유가 항상 그 합계에 들어가지는 않는다. 그래서 두 번째 확인 요약에 이 프로젝트의 보류가 있으면 종류를 지정하지 않은 요약을 한 번 더 읽는다. 마지막 응답에서 보류와 사진을 함께 표시한다. 재검 수는 이 사용자가 열 수 있는 `inspection`과 `blocked` 묶음의 장수다. 라인과 두 번째 확인은 따로 표시한다. 검사와 검토 권한이 있으면 이 요약을 읽되, 두 번째 확인을 따로 열 수 있는 역할은 그대로다. 이 두 조회도 공통 대기 상한은 없으며 첫 응답을 받지 못하면 목록을 불러오는 안내가 남는다.
- 운영 모델 변경과 파일 문제는 운영 모델로, 판정 기준은 설정의 자동 합격 기준으로, 양품 이름표 두 사유는 기존 설정의 양품 이름표 링크와 같은 자료 화면으로 보낸다. 영역 문제는 검사 영역으로, 평가 미달과 학습 후 이름표 추가는 결과의 자동 합격 근거로 보낸다. 새 사유는 장수와 담당자에게 확인하라는 문장만 표시한다.
- 팀 시험의 일반 서버에는 자동 합격이 닫혀 있다. `settled_model_fixture`는 후보를 낼 모델과 평가를 넣지만 모델 단독 합격을 기록하지 않는다. 별도 시험 서버의 자료 경로는 팀 시험에 전달되지 않는다. `serve_opened.write_data`가 지원하는 평가 대역은 프로젝트 폴더 바로 위에 시험 표시가 있어야 하는데 팀 서버는 한 단계 안쪽에 있다. 팀 시험은 실제 프로젝트를 만들고 확인 목록만 대역으로 바꿨다. 모델을 바꾼 뒤 실제 서버가 사진을 제외하는지는 별도의 서버 시험으로 확인한다.

## 한 장씩 확인

본인이 동의한 사진을 다시 열 때 ‘이 판정에 동의했습니다 · 이름’ 바로 뒤에 다음 문장이 이어졌다. 이름이 있든 없든 마침표를 붙였다. `SecondCheckNotice.test.tsx`에서 두 경우를 묻고 `waiting-pass.spec.ts`에서 동의한 사람이 합격 사진을 다시 열어 이름 뒤의 마침표까지 확인한다.

## 병합 이후 확인

- mvg assistant 52707703302는 서버 병합 전에 7fac29d69f에서 시작한 `journey.spec.ts` 전체이며 27통과, 0실패, 0오류, 0건너뜀이다. ‘질문을 끝내 달라고 하면’도 통과했다.
- mvr에서 병합 후 두 API 생성기의 `--check` 통과. 이어진 서버 시험은 작업 세션이 중단되어 결과가 없었다. 재개할 때 서버 작업 폴더에 확인용 셸만 남아 있었다. 화면과 시험을 반영한 작업본에서 mvr 타입 검사, 변경 파일 ESLint, 웹 단위 시험 `projectAccess.test.ts`와 `crosscheckListread.test.tsx` 14통과, 0실패, 0건너뜀이다. 서버 렌더링 경고가 남았다.

## LP1 · 사진 자체에 별도 사유가 생긴 뒤 두 번 센 합격

62e3061af7에는 모델 보류와 별도로 사람에게 사진 확인을 맡기는 조건이 있다. `held_now.model_stops`는 모델 단독 합격을 사유별로 세고, `Held.model`은 불합격을 어느 사진에도 연결할 수 없을 때 그 장수를 사진 목록에 남긴다. 두 숫자에 같은 사진이 있는지 화면은 알 수 없다.

팀 서버 시험에서 합격 네 장을 기록하고 운영 모델을 바꿨다. 모델을 바꾼 직후 (모델 보류, 사진 재검)은 (4, 0)이었다. 어느 사진에도 연결할 수 없는 불합격을 넣자 (4, 4)가 됐다. 결정에 따르면 사진에 할 일이 있는 동안은 (0, 4)여야 한다. 오늘과 ‘지금 할 일’은 받은 장수만 표시한다. 개별 조치가 필요한 사진을 화면에서 빼면 맡을 수 없는 일이 생긴다.

- mvr 임시 시험 `test_combined` 0통과, 1실패, 0건너뜀. mvr `-p no:mv_free_apps`의 `test_combined`도 0통과, 1실패, 0건너뜀이다. 두 번째에는 오늘도 (4, 4)였다. 임시 파일은 삭제했다.
- 같은 조건을 `tests/e2e/test_list_pages.py`에 옮겼다. 팀 서버의 실제 확인 목록과 오늘 응답을 사용하고 추론 결과와 과거의 자동 합격 조건은 기존 서버 시험과 같은 대역이다.

## 화면과 실행 기록 추가

- mvr team 787dd60ee5에서 `second-check.spec.ts`, `second-check-undo.spec.ts`, `undo-keys.spec.ts`, `waiting-pass.spec.ts` 전체 7통과, 0실패, 0건너뜀. 1366×768과 1920×1080에서 오늘, 운영 현황의 지금 할 일, 동의 뒤 다시 연 한 장씩 확인을 원래 크기로 봤다. 오늘은 두 프로젝트의 보류 3장과 4장 옆에 각 이름과 링크가 보였고, 확인할 사진은 첫 프로젝트의 2장뿐이었다. 지금 할 일은 해당 프로젝트의 3장과 재검 2장만 표시했다. 두 링크로 운영 모델을 열었다. 대역은 학습 모델이 없는 빈 프로젝트를 쓰므로 운영 현황 상단에 학습 안내가 함께 있다. 오늘 대역에서 앞선 시험의 무관한 프로젝트를 생략하면 부분 조회 실패도 보였다. 대역이 이 프로젝트를 빈 묶음으로 돌려주도록 수정했다.
- LP2 · 한 장씩 확인의 동의 안내와 이름 뒤 마침표는 두 크기에서 모두 읽혔다. 1366×768에서 오른쪽 위 설명 영역의 ‘새 창에서 사진 보기’ 링크가 아래 판정 영역의 경계에 걸려 일부만 보였다. 1920×1080에서는 전부 보였다. 설명 영역 배치는 이번 변경 범위 밖이다.
- mvr f53e90f167에서 두 생성기의 `--check`, 변경한 웹 파일의 Prettier, 타입 검사 통과. 전체 ESLint는 위와 같은 변경 밖 파일 한 곳에서 실패했다. 웹 단위 시험 전체 400개 파일에서 3,686통과, 13예상 실패, 0일반 실패, 0건너뜀이다.
- mvr ca025ee63에서 `tests/e2e/test_list_pages.py::test_held_pass_has_one_place[review]`, `tests/e2e/test_list_pages.py::test_held_pass_has_one_place[today]` 두 경우 모두 LP1의 (4, 4)만 허용하는 엄격한 예상 실패다. 0통과, 2예상 실패, 0일반 실패, 0건너뜀.

## 서버 병합본에서 더 확인한 범위

- mvr ca025ee637에서 변경한 웹 파일의 ESLint 통과. `second-check.spec.ts` 전체는 4통과, 0실패, 0건너뜀이다. 마지막 화면에서 두 크기 모두 오늘의 부분 조회 실패 문장이 사라지고 프로젝트 이름, 장수, 원인과 링크가 한 줄에 들어갔다. 운영 현황에서도 한 줄이며 그 아래 ‘재검 2장’과 ‘이 목록에서 직접 확인할 수 있는 사진만 셉니다.’가 보인다.
- mvr 4c85a99d56에서 `backend/tests/test_queue_model_stops_2026_12_30.py`, `test_list_waits_2026_12_30.py`, `test_sums_while_the_index_is_filled_2026_12_30.py`, `test_v2_operation_trends.py` 155통과, 15실패, 0건너뜀이다. 실패는 모두 세 번째 파일에서 나왔다. 모델 공통 사유 11건은 이 병합본의 `to_confirm` 시험 함수가 사진 목록만 확인해 사유별 보류를 놓쳤다. 나머지 네 건은 원인 불명 불합격과 색인 채우기, 자동 합격 허용 상태, 큰 원장의 준비 중 거절이다. 이후 서버 작업의 `list-waits-2026-12-30.md`와 3fdc1cbfe0에서 해당 함수와 조건이 바뀐 것을 확인했다. 이 실행에는 이후 서버 변경이 없다.

### 실패한 시험 번호

- `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_a_later_release_that_opens_the_pass_says_no_more_either[a person's pass, a reject nobody can link to its photo]`
- `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_no_sum_says_pass_where_the_photo_does_not[the evaluation no longer allows it]`
- `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_no_sum_says_pass_where_the_photo_does_not[another good label]`
- `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_a_later_release_that_opens_the_pass_says_no_more_either[the model's pass]`
- `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_no_sum_says_pass_where_the_photo_does_not[another inspection region]`
- `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_no_sum_says_pass_where_the_photo_does_not[another operating model]`
- `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_no_sum_says_pass_where_the_photo_does_not[a change of the model files on record]`
- `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_no_sum_says_pass_where_the_photo_does_not[a person's pass, a reject nobody can link to its photo]`
- `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_a_large_ledger_gives_no_work_list_before_its_records_are_counted`
- `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_no_sum_says_pass_where_the_photo_does_not[other model files]`
- `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_no_sum_says_pass_where_the_photo_does_not[no model files kept]`
- `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_no_sum_says_pass_where_the_photo_does_not[judged with the same place hidden, by an earlier version]`
- `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_no_sum_says_pass_where_the_photo_does_not[no good label]`
- `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_no_sum_says_pass_where_the_photo_does_not[something is hidden from the model now]`
- `backend/tests/test_sums_while_the_index_is_filled_2026_12_30.py::test_no_sum_says_pass_where_the_photo_does_not[another pass criterion]`

mvr에서 위 15건만 `-p no:mv_free_apps`로 다시 실행했다. 같은 15건이 실패했고 0통과, 0건너뜀이다.

## 추가 회귀 시험

- mvr 4c85a99d56에서 이 브랜치에 있는 공개 실행 제외 보안 시험 파일 14개를 실행했다. 41통과, 2예상 실패, 0일반 실패, 0건너뜀이다.
- mvg team 52710207693, 58f294d1fc에서 90통과, 0실패, 0오류, 0건너뜀이다. 팀 서버에서 실행한 21개 파일은 `class-board.spec.ts`, `confirmed-pass.spec.ts`, `crosscheck-guard.spec.ts`, `label-claim.spec.ts`, `label-confirmation.spec.ts`, `label-correction.spec.ts`, `label-quality.spec.ts`, `line-resume.spec.ts`, `line-review.spec.ts`, `open-totals.spec.ts`, `photo-work.spec.ts`, `review-pages.spec.ts`, `review-waiting.spec.ts`, `roles.spec.ts`, `second-check-undo.spec.ts`, `second-check.spec.ts`, `second-label-answers.spec.ts`, `second-label-marks.spec.ts`, `second-label.spec.ts`, `undo-keys.spec.ts`, `waiting-pass.spec.ts`이다.
- mvg browser 52716711533, 15c0172014에서 418통과, 0실패, 0오류, 27건너뜀이다. 대역 서버에서 실행한 24개 파일은 `assistant-keys.spec.ts`, `contracts-capture.spec.ts`, `contracts.spec.ts`, `crosscheck-explain-2026-12-20.spec.ts`, `design-capture.spec.ts`, `evidence.spec.ts`, `label-quality.spec.ts`, `low-window.spec.ts`, `manual-capture.spec.ts`, `operation-notices.spec.ts`, `operation.spec.ts`, `pass-state.spec.ts`, `phone-width.spec.ts`, `project-access.spec.ts`, `review-state.spec.ts`, `review-walk.spec.ts`, `run-page.spec.ts`, `same-place.spec.ts`, `second-check.spec.ts`, `stage-pages.spec.ts`, `stage.spec.ts`, `today.spec.ts`, `two-person-pages.spec.ts`, `undo-keys.spec.ts`이다.
- mvr HTTP 15c0172014에서 64통과, 1실패, 1건너뜀이다. `web/e2e-http/` 아래 큰 목록 시험, `routing.spec.ts`, `operation.spec.ts`, `operation-review-order.spec.ts`, `operation-samples.spec.ts`, `operation-unprocessed.spec.ts`, `today-aggregate.spec.ts`, `today-single.spec.ts`, `start-rows.spec.ts`, `line-review.spec.ts`, `line.spec.ts`, `photo-work.spec.ts`, `label-confirmation.spec.ts`, `site-time.spec.ts`, `watch-progress.spec.ts`를 실행했다. `[opened-part] › A1 자동 합격을 연 서버에서도 판정 근거가 없는 한 장을 요약에서 합격으로 세지 않는다 @opened`는 앞선 시험이 만든 라인 기록을 자료 준비 도구가 열 수 없어 화면에 들어가기 전에 멈췄다. B1은 현장 자정을 넘기는 시계가 없는 서버여서 건너뛰었다.
- LP3 · 같은 15c0172014에서 큰 목록 시험만 새 자료 폴더로 mvr HTTP에서 다시 실행했다. 6통과, 0실패, 1건너뜀이다. 앞선 A1도 통과했다. 라인 기록이 남은 폴더에서 자료 준비가 실패하는 조합은 시험 담당자가 확인할 부분이다.

## 병합 전 실행 범위

- mvg HTTP 52718076361, 15c0172014에서 `alert-mail.spec.ts`, `calibration.spec.ts`, `line-example.spec.ts`, `region.spec.ts`, `training-facts.spec.ts`, `watch-markers.spec.ts` 실행했다. 52통과, 0실패, 0오류, 0건너뜀이다.
- 공통 사유 코드 11개를 사용하는 기존 시험을 넓게 검색한 결과 백엔드 108개와 연동 1개 파일이 있었다. 목록은 통합 담당자에게 전달했다. 이 작업에서는 사유를 화면에 표시하는 부분을 변경했고 서버 모듈과 코드 정의는 변경하지 않았다. 전체 백엔드와 연동 전체는 실행하지 않았다. 병합 후 LP1과 두 생성기의 결과는 아래에 기록했다.
- 개발 서버에서 시작한 pytest, 생성기, 타입 검사, ESLint, Prettier, Vitest, 빌드와 브라우저, 시험 서버와 하위 작업은 끝났다. 작업 폴더와 임시 폴더를 쓰는 프로세스를 나열하니 확인용 셸만 있었고 사용한 포트에 대기 중인 서버는 없었다. `mvr --drop`으로 작업 폴더와 임시 자료를 지웠다. 화면 캡처는 저장소 밖에만 두었다.
- 로컬에서 실행한 mvg 결과 대기 프로세스는 이 작업의 로그를 연 PID를 확인해 종료했다. 호스팅 작업은 취소하지 않았다.

## 294a77d12f 병합과 LP1 재확인

809b5012e0에 294a77d12f를 합친 커밋은 51554d2e50이다. 충돌이 난 두 곳에서 다음 내용을 함께 남겼다.

- `ReviewAssignment`는 전문가 답과 일반 확정 모두 저장 성공을 먼저 알리고, 바뀐 목록을 각각 다시 읽으면서 오늘로 이동한다. 이전의 30초 맡기 조회 상한과 준비 중 재시도도 유지했다.
- `OperationOverview`는 학습 권한에 맞는 안내와 목록 준비 중 안내를 함께 사용한다. 라인 판정 저장 뒤 바로 되돌릴 수 있게 한 변경과 질문 단추 재시도는 자동으로 병합됐다.

### 서버의 다섯 변경과 페이지

| 커밋 | 화면에 미치는 영향 |
|---|---|
| c62a6c466b | 원장 읽기가 엇갈리는 여섯 경우를 확인하는 시험이다. 응답 변경은 없다. |
| b521caccde | `modelStops[].count`와 사진 묶음의 `group.total`에 같은 합격이 중복되지 않는다. 사진별 할 일이 있으면 사진 쪽에만 센다. 두 페이지는 받은 숫자를 그대로 표시한다. |
| deeadb2867 | R749에서 원장 조회 뒤 검사 파일을 기다릴 시간이 남는다. R750에서 읽지 못한 프로젝트는 기존 `stoppedProjects`와 `project_summary_unavailable`로 표시한다. 역할 확인이 되지 않아 어느 프로젝트인지 밝힐 수 없으면 홈 요약도 503 `records_preparing`을 준다. |
| 201d4e6ee4 | 확인 요약의 모델 검사를 출구별 시험에 등록했다. 응답 변경은 없다. |
| 2a94abd955 | 저장 평가를 다시 열고 원장 시각에 따라 순서를 확인하는 시험이다. 응답 변경은 없다. |

**LP4**. 오늘의 확인 목록과 별개로 읽는 홈 요약은 준비 중 거절도 일반 오류로 표시했다. d8e2bf9d8d부터 홈 요약도 같은 문장과 5초 재시도를 쓴다. 두 곳이 동시에 준비 중일 때 안내를 한 번만 표시한다. 홈 요약을 기다리는 동안 예전 합격 상태로 안내하지 않으며, 읽을 수 있는 확인 목록은 그대로 둔다. 일반 조회 오류는 기존 안내를 유지한다.

### LP1

`tests/e2e/test_list_pages.py::test_held_pass_has_one_place[review]`와 `tests/e2e/test_list_pages.py::test_held_pass_has_one_place[today]`에서 실제 팀 서버의 확인 요약을 읽었다. 두 응답 모두 운영 모델 교체 뒤 (모델 조치, 사진 확인)은 (4, 0), 사진과 연결할 수 없는 불합격을 넣은 뒤 (0, 4)였다. 두 번 모두 합계는 4장이다.

- mvr 51554d2e50에서 `--runxfail`로 2통과, 0실패, 0건너뜀을 확인했다.
- 그 뒤 75a2f0df33에서 두 예상 실패 표시와 중복만 잡는 임시 예외를 지웠다. 같은 두 시험을 mvr에서 일반 실행해 2통과, 0실패, 0건너뜀이다.

### 다음 결정에 대한 코드 확인

- 오늘은 `modelStops`가 없으면 사진 묶음만 표시한다. 운영 현황은 검사별 재검 수와 첫 사진을 사용하고 두 사람 확인과 라인을 따로 둔다. 두 화면 모두 사유별 줄이 없어도 동작한다. 현재 LP1 시험은 과거 합격을 만든 뒤 출시 설정으로 닫는다. 출시판에서 사유별 줄을 없애면 교체 직후에도 (0, 4)가 되므로, 기존 (4, 0) 검증은 자동 합격을 연 경우로 옮겨야 한다.
- 홈은 `uncounted`의 프로젝트 이름과 미확인 안내를 표시한다. 오늘은 `unavailable`에 있는 프로젝트 이름을 표시하고 다른 프로젝트의 일은 계속 보여 준다. 이 표시에 준비 중이라는 별도 구분이 없으면 현재는 ‘일부 프로젝트의 할 일을 불러오지 못했습니다.’와 다시 시도 단추가 나온다. 두 결정에 맞춘 선행 변경은 하지 않았다.

### 병합 뒤 실행

- mvr d8e2bf9d8d에서 두 API 생성기 `--check`, TypeScript, ESLint와 Prettier 통과. 웹 단위 시험은 405개 파일 3,782통과, 10예상 실패, 0일반 실패, 0건너뜀이다. 이 중 `crosscheckListread.test.tsx` 7건과 `decisionTold.test.tsx` 2건이 통과했다.
- mvr team d8e2bf9d8d에서 `second-check-undo.spec.ts`, `second-check.spec.ts`, `team-start.spec.ts`, `undo-keys.spec.ts`, `waiting-pass.spec.ts` 전체 13통과, 2실패, 0건너뜀이다. 감시 지연 안내가 같은 홈 요약을 먼저 요청하면 별도의 조회 설정으로 재시도가 빠졌다. 84aaaa24f2에서 두 곳이 같은 훅을 쓰도록 했다. 실패한 두 시험은 다음과 같다.
  - `[team] › e2e-team/second-check.spec.ts:86:1 › 두 사람 확인: 검사 사진을 단축키로 한 장씩 이어서 확인하고, 다 보면 오늘로 돌아간다`에서 홈과 목록이 함께 준비 중일 때 오류 경고가 남았다.
  - `[team] › e2e-team/second-check.spec.ts:1250:1 › 모델 변경으로 보류한 합격은 오늘과 지금 할 일에 한 줄만 표시하고 사진 수에서 뺀다`에서 홈만 준비 중일 때 준비 안내가 나타나지 않았다.
- mvr team 84aaaa24f2에서 위 다섯 파일과 `watch-limit.spec.ts` 16통과, 0실패, 0건너뜀이다. 앞선 두 시험도 통과했다. 합성 사진을 쓰는 팀 서버에서 홈과 목록의 준비 중 응답만 대역으로 주고, 오늘을 1366×768과 1920×1080 원래 크기로 확인했다. 두 곳 모두 준비 중이면 안내 한 줄과 이어하기 진행 문장이 나왔다. 홈만 준비 중이면 보류 3장과 4장, 각 프로젝트의 링크, 재검 2장과 확인 시작 단추가 보였다. 자동 합격 상태는 미확인으로 남았다. 두 크기 모두 준비 문장이 잘리거나 오류 경고와 겹치지 않았다.
- mvr 84aaaa24f2에서 두 API 생성기 `--check`, TypeScript, ESLint, Prettier 모두 통과. 웹 단위 시험은 405개 파일 3,782통과, 10예상 실패, 0일반 실패, 0건너뜀이다. 서버 렌더링 경고는 남았다.
- mvr 84aaaa24f2에서 공개 실행에서 빠지는 보안 시험 14개 파일과 LP1 두 건을 함께 실행해 43통과, 2예상 실패, 0일반 실패, 0건너뜀이다.
- mvg pytest 52736631056, ea86d46cd0에서 730통과, 15예상 실패, 0일반 실패, 0오류, 0건너뜀이다. `backend/tests/`의 `test_queue_model_stops_2026_12_30.py`, `test_list_waits_2026_12_30.py`, `test_sums_while_the_index_is_filled_2026_12_30.py`, `test_v2_operation_trends.py`, `test_one_answer_one_moment_2026_12_30.py`, `test_one_verdict_at_every_exit.py`, `test_release_lock_exits.py`를 실행했다. 병합 전 색인 채우기 시험의 일반 실패 15건은 재현되지 않았다.
- mvr HTTP 84aaaa24f2에서 `web/e2e-http/`의 `routing.spec.ts`, `photo-work.spec.ts`, `today-single.spec.ts`, `watch-progress.spec.ts`, `today-aggregate.spec.ts`, `operation-review-order.spec.ts`, `operation-samples.spec.ts`, `operation-unprocessed.spec.ts`, `start-rows.spec.ts`, `line-review.spec.ts`, `label-confirmation.spec.ts`, `operation.spec.ts`, `line.spec.ts`, `site-time.spec.ts` 전체 59통과, 0실패, 0건너뜀이다.
- mvr HTTP 84aaaa24f2에서 공개 실행에서 빠지는 큰 목록 시험을 새 자료 폴더로 따로 실행해 6통과, 0실패, 1건너뜀이다. A1은 통과했다. 현장 자정을 넘기는 시계가 필요한 B1은 건너뛰었다.
- mvg assistant 52742495703, 84aaaa24f2에서 `journey.spec.ts` 전체 27통과, 0실패, 0오류, 0건너뜀이다. 질문을 끝내는 경우도 통과했다.
- mvr HTTP 84aaaa24f2에서 홈 요약을 직접 읽는 `evaluation-figures.spec.ts`도 따로 실행해 18통과, 0실패, 0건너뜀이다.
- mvr 84aaaa24f2에서 서버 검토자의 `backend/tests/test_crosscheck_listwaits_2026_12_30.py` 전체 49통과, 7예상 실패, 2실패, 0건너뜀이다. 두 실패는 LP1 검사가 **통과해서** 엄격한 예상 실패 표시와 어긋난 경우다. 두 건을 `-p no:mv_free_apps`로 다시 실행해도 0통과, 2실패(같은 엄격한 예상 밖 통과), 0건너뜀이다. 이 브랜치에서는 페이지 시험의 표시만 걷었다. 서버 검토자 파일의 표시는 통합할 때 확인해야 한다.
  - `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_a_pass_with_a_second_cause_stands_in_one_place[False]`
  - `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_a_pass_with_a_second_cause_stands_in_one_place[True]`
- mvr HTTP 84aaaa24f2에서 검토자가 문서에 적은 현장 시계를 시험 서버에 붙이고 큰 목록 시험 전체를 다시 실행했다. B1을 포함해 7통과, 0실패, 0건너뜀이다.
- mvr 브라우저 84aaaa24f2에서 앞의 mvg browser 52716711533과 같은 대역 서버 24개 파일을 빌드한 화면으로 실행했다. 418통과, 0실패, 27건너뜀이다.
- mvg team 52744643369, 84aaaa24f2에서 세 작업 중 하나가 13통과, 0실패, 0오류, 0건너뜀이고 두 작업은 대기 중이다. 전체 결과는 아직 없다. 실행 목록은 `class-board.spec.ts`, `confirmed-pass.spec.ts`, `crosscheck-guard.spec.ts`, `label-claim.spec.ts`, `label-confirmation.spec.ts`, `label-correction.spec.ts`, `label-quality.spec.ts`, `line-resume.spec.ts`, `line-review.spec.ts`, `open-totals.spec.ts`, `photo-work.spec.ts`, `review-pages.spec.ts`, `review-waiting.spec.ts`, `roles.spec.ts`, `second-label-answers.spec.ts`, `second-label-marks.spec.ts`, `second-label.spec.ts`, `crosscheck-decision-fifth.spec.ts`이다.

### 이번 병합에서 실행하지 않은 범위와 정리

- 백엔드 전체와 연동 전체는 실행하지 않았다. 앞선 mvg HTTP 52718076361의 별도 여섯 파일과 브라우저 연결 제거 실험은 이번 병합에서 반복하지 않았다.
- 개발 서버에서 시작한 pytest, 생성기, npm, TypeScript, ESLint, Prettier, Vitest, 빌드, 브라우저, 시험 서버와 현장 시계 실행은 모두 끝났다. 작업 폴더와 임시 폴더를 쓰는 프로세스를 나열해 확인용 셸만 남았고 사용한 포트에는 대기 중인 서버가 없음을 확인했다. `mvr --drop`으로 작업 폴더와 임시 자료를 정리했다. 캡처는 저장소 밖에 뒀다. 진행 중인 호스팅 실행은 유지하고 이 작업의 로그를 연 로컬 대기 프로세스만 번호를 확인해 종료했다.

## 두 번째 제출

기준은 공동 작업의 41c4c96def와 검토자의 d176b4cce4다. 두 커밋을 순서대로 병합했고 모두 빨리 감기로 끝났다. 시험 대상은 1e8b1c2e0a다. 이전 제출 때 대기 중이던 mvg team 52744643369는 84통과, 0실패, 0오류, 0건너뜀으로 끝났다.

### Y17 · 같은 검사에 남은 일반 재검과 이전 합격

서버는 이전 합격도 사람이 확인해야 하는 출시판에서 일반 재검 1장과 이전 합격 4장을 별개의 묶음으로 준다. 오늘은 한 줄로 합치면서 첫 묶음만 읽었다. 이제 `domain/waitingCount.ts`의 `countWaiting`이 각 대표 사진의 `group.total`을 합친다. 상세 사진만 주는 응답은 한 장씩 센다. 앞뒤 순서를 바꿔도 재검은 5장이다. 별도 ‘다시 확인’ 한 장을 포함하는 거르기 단추에는 전체 6, 재검 5, 다시 확인 1이 표시된다.

먼저 열 검사의 장수는 그 검사에 속한다고 확인한 부분만 합친다. 다른 검사가 대표인 묶음이 여러 검사에 걸치면 그 안에 첫 검사의 사진이 몇 장인지 알 수 없어 부분 장수 안내를 생략한다. 사진을 여는 순서와 맡은 사람의 권한은 바꾸지 않았다.

결과 화면 작업의 d72350fd67에서 `domain/reviewCount.ts`를 먼저 확인했다. 이 파일은 평가에서 이미 집계한 `review`, `modelReview`, `recordedReview`, `heldPasses`를 구분해 문장과 비율을 만든다. 확인 목록의 묶음을 합치는 함수는 없었다. 새 함수는 화면과 무관하게 묶음이나 이미 집계한 수를 받고 수치만 반환한다. 결과 화면에서도 같은 목록을 보여 줄 때 가져다 쓸 수 있다. 평가 사진 수와 현재 남은 확인 장수는 서로 다른 시점의 수다.

### Y13 · 미집계와 0장

홈을 한 쪽씩 읽을 때 같은 프로젝트가 다시 나오면 뒤쪽 상태로 바꾼다. 앞에서 0장을 받았어도 뒤에서 미집계면 장수와 시작 단추를 만들지 않는다. 반대로 뒤쪽에 실제 수가 오면 미집계 표시를 지운다. 같은 응답에 두 상태가 있으면 미집계를 우선한다. 이 규칙은 저장해 둔 홈 응답에도 적용한다. 다시 읽다 실패해도 마지막 미집계는 새 응답이 올 때까지 남는다. 개인별 목록에서 읽지 못한 프로젝트의 수를 홈의 이전 합계로 채우지 않는다.

### 장수가 나오는 곳

| 표시 위치 | 서버가 준 범위와 필드 | 확인한 사례 |
|---|---|---|
| 오늘의 재검·불합격 두 번째 확인·이름표 줄, 줄의 정렬 | 확인 요약의 `items`, `otherProjects`에서 프로젝트와 종류, 비운영 여부, 사진 유무, 이견을 나눈 뒤 `group.total` | 서버 `test_today_separates_ordinary_and_earlier_pass_groups`, 웹 Y17, `second-check.spec.ts`의 모델 변경 사례 |
| 오늘의 전체·종류별 단추, 일부만 읽은 단추 | 위 묶음 중 불러온 항목만 같은 방식으로 합산. `unavailable`은 제외 | `crosscheckListread.test.tsx`의 ‘오늘의 줄과 전체·종류 단추’, `today-aggregate.spec.ts` |
| 내가 맡은 수와 반려된 수, 먼저 여는 검사의 수 | `group.mine`, `group.rejected`, `group.runCount`와 `run`. 상세 사진은 `claimedBy`, `rejection`, `run` | `waitingCount.test.ts`의 대표·상세 혼합, `SecondInspectionCheck.test.ts`의 먼저 여는 검사 |
| 개인별 목록을 기다릴 때의 검사 요약, 첫 화면의 프로젝트별 재검 카드와 시작 단추 | 홈 `awaitingReviewCount`, `trialReviewCount`, `reviewRun.reviewCount` 또는 같은 검사인 `latestRun.reviewCount`. 홈이 없는 경우 검사별 `reviewCount` | 웹 Y13, `siteFolders.test.ts`의 양방향 교체, 홈 재조회 실패와 미확인 목록 대역, `waitingCount.test.ts`의 홈 카드 |
| 운영 현황의 지금 할 일, 시작 단추, 자동 합격 안내에서 같은 재검 수 | 검사별 `reviewCount`, `trial`, `unconfirmedPassCount`, `othersRejectCount`. 다른 사람이 맡은 사진도 포함 | `inspection.test.ts`의 현장·비운영·두 번째 확인 대기, `operation-review-order.spec.ts` |
| 운영 현황에 모델 조치가 있는 경우 직접 확인할 수 있는 수 | 같은 확인 요약 중 `inspection`과 `blocked`의 `group.total`. 사유별 `modelStops[].count`는 별도 보류 수 | `second-check.spec.ts`의 보류 3장과 재검 5장 |
| 두 사람 확인의 남은 수, 운영 현황의 합격·불합격 두 번째 확인과 비운영 수 | `second` 중 `source=inspection`의 `group.total`. `confirmsReject`, `trial`로 구분 | `SecondInspectionCheck.test.ts`의 두 묶음 157장, `second-check.spec.ts`의 단축키 여정 |
| 운영 현황과 라인 확인의 개인별 대기, 사진 없는 기록 | `line` 묶음의 `group.total`, `photoAvailable=false`는 별도 건수. 전체 라인 기록은 추이의 `openLineReviews` | `line-review.spec.ts`의 라인 재검 2장 |
| 이견 정리 뒤 남은 사진, 맡은 요청의 순서 | `blocked` 중 `disputed` 묶음 전체, 요청은 `focus`로 지정한 사진이 속한 묶음의 `group.total` | `reviewPages.test.tsx`의 S87, `review-pages.spec.ts`의 S217, `waitingCount.test.ts`의 대표 사진 |

검사 수, 프로젝트 수, 이미 저장한 판정 수와 원본을 보관하지 않은 기록 수는 남은 사진 수와 구분한다. 서버에 별도 합계 필드를 더할 필요는 없다. 현재 `counts`로 종류별 합계를 대조할 수 있고 사용자가 선택한 범위와 비운영·이견 여부는 묶음에서 알아야 한다. 먼저 여는 검사의 장수를 모든 경우에 보여 주려면 묶음별로 각 검사의 몫을 알아야 한다. 이번에는 서버 파일을 변경하지 않았다.

### 실행 기록

- mvr d176b4cce4에서 검토자의 `backend/tests/test_crosscheck_listread_2026_12_30.py` 전체 28통과, 5예상 실패, 0일반 실패, 0건너뜀이다. Y17 서버 대조는 처음부터 일반 시험이었다.
- mvr에서 수정 뒤 기존 표시를 둔 웹 시험 4개 파일은 129통과, 1예상 실패, 2실패, 0건너뜀이었다. 두 실패는 `src/crosscheckListread.test.tsx`의 ‘Y13 이후 쪽에서 미집계로 바뀐 프로젝트에 앞쪽의 0장을 쓰지 않는다’와 ‘Y17 오늘 같은 검사의 일반 재검 한 장과 이전 합격 네 장을 모두 센다’가 예상과 달리 통과한 결과다. 검증문을 그대로 두고 두 표시만 걷었다. 새 시험을 포함한 5개 파일은 135통과, 1예상 실패, 0일반 실패, 0건너뜀이다.
- mvr 1e8b1c2e0a와 같은 작업본에서 전체 웹 단위 시험 407개 파일 3,810통과, 10예상 실패, 0일반 실패, 0건너뜀이다. TypeScript, ESLint, Prettier가 통과했다. 웹 Y18은 이번 두 건의 범위 밖이어서 예상 실패 표시를 유지했다.
- mvr 1e8b1c2e0a에서 `web/e2e` 전체를 한 번에 세 작업씩 네 부분으로 나누어 차례로 실행했다.

| 부분 | 통과 | 건너뜀 | 실패 |
|---|---:|---:|---:|
| 1/4 | 272 | 11 | 2 |
| 2/4 | 236 | 38 | 0 |
| 3/4 | 274 | 5 | 0 |
| 4/4 | 279 | 0 | 0 |
| 합계 | 1,061 | 54 | 2 |

두 실패 모두 `web/e2e/crosscheck-review-guard.spec.ts`에서 나왔다.

1. `[chromium] › e2e/crosscheck-review-guard.spec.ts:22:1 › 도우미가 합격을 불합격으로 바꿀 때에도 사진을 400 ms 확인한다` — ‘승인하고 실행’을 누르려다 제한 시간에 닿았다.
2. `[chromium] › e2e/crosscheck-review-guard.spec.ts:53:1 › 사진이 없는 승인 카드도 나온 뒤 400 ms 동안의 누름은 받지 않고 그 까닭을 말한다` — 같은 단추에서 `aria-disabled="true"`가 사라지지 않았다.

`RunTimeline.tsx`의 `useReadEnd`는 카드 위에 `.ap-body`가 없으면 글 끝을 확인하기 전에 돌아간다. 이 시험의 `guard-approval.tsx`에는 그 요소가 없다. d72350fd67에서는 시험 화면에 해당 요소를 넣었다. 이번 제출에 그 변경을 가져오지는 않았다.

- mvr 1e8b1c2e0a에서 팀 시험 `second-check.spec.ts`는 4통과, 0실패, 0건너뜀이다. 팀 서버의 실제 프로젝트에 확인 요약만 대역으로 넣었다. 오늘과 운영 현황의 지금 할 일을 각각 1366×768, 1920×1080 원본 크기로 확인했다. 오늘에는 ‘5장 · 맡은 사람 없음’ 한 줄이 보인다. 지금 할 일에는 ‘재검 5장’이 보인다. 보류 3장과 다른 프로젝트의 보류 4장은 별도 줄에 있고, 장수나 링크가 시작 단추와 겹치지 않는다.
- 같은 두 크기에서 오늘의 기록 준비 상태에는 자동 재확인 안내가, 지금 할 일의 조회 실패 상태에는 실패 문장과 ‘다시 시도’가 보였다. 두 곳 모두 이전 장수나 0장 표시가 없었다. 캡처는 저장소 밖에 두었다.
- mvr 1e8b1c2e0a에서 공개 실행에서 제외한 서버 시험은 41통과, 2예상 실패, 0일반 실패, 0건너뜀이다.
- mvr 1e8b1c2e0a에서 위 승인 카드 시험 파일만 한 작업으로 다시 실행해도 2통과, 위 두 건이 같은 이유로 2실패, 0건너뜀이다.
- mvr HTTP 1e8b1c2e0a에서 공개 실행에서 제외한 큰 목록 시험은 검토자가 지정한 현장 시계를 붙여 7통과, 0실패, 0건너뜀이다.
- mvg pytest 52761545079, 1e8b1c2e0a에서 집계 필드를 참조하는 서버 시험 23개 파일은 2,064통과, 47예상 실패, 0일반 실패, 0오류, 0건너뜀이다. 다음은 `backend/tests` 아래에서 실행한 파일이다.

  - `test_acceptance_guards_2026_12_30.py`
  - `test_crosscheck_assistant_merge_2026_12_29.py`
  - `test_crosscheck_heldjoin_2026_12_30.py`
  - `test_crosscheck_life_2026_12_30.py`
  - `test_crosscheck_listread_2026_12_30.py`
  - `test_crosscheck_listwaits_2026_12_30.py`
  - `test_day_one_routing.py`
  - `test_decision_summary.py`
  - `test_held_passes_answers_2026_12_30.py`
  - `test_inspection_runs.py`
  - `test_list_waits_2026_12_30.py`
  - `test_model_without_the_good_class_2026_12_26.py`
  - `test_one_answer_one_moment_2026_12_30.py`
  - `test_one_verdict_at_every_exit.py`
  - `test_open_totals_2026_12_23.py`
  - `test_operating_model.py`
  - `test_queue_model_stops_2026_12_30.py`
  - `test_release_lock_exits.py`
  - `test_review_counts.py`
  - `test_start_page_time_2026_12_30.py`
  - `test_stored_misses_2026_12_24.py`
  - `test_sums_while_the_index_is_filled_2026_12_30.py`
  - `test_unmatched_records_2026_12_23.py`

### LP2 · 집계한 수를 숨길 때 조회 실패 안내의 위치

- mvr HTTP 1e8b1c2e0a에서 `operation.spec.ts`, `operation-samples.spec.ts`, `operation-unprocessed.spec.ts`, `operation-review-order.spec.ts`, `line.spec.ts`, `today-single.spec.ts`, `today-aggregate.spec.ts`는 13통과, 1실패, 0건너뜀이다.
- 실패한 시험은 `[chromium] › e2e-http/today-single.spec.ts:48:1 › 혼자 쓰는 설치의 재검 확인은 맡지 않고 바로 시작한다`이다. ‘프로젝트 한 곳을 늦게 읽거나 읽지 못하면 일부만 읽은 사실과 다시 시도를 알린다’ 단계에서 확인 목록 요청 전체가 끊겼다. 앞서 받은 장수를 숨기는 과정에서 ‘재검 확인’ 영역까지 없애 그 안에서 안내와 다시 시도를 찾을 수 없었다.
- 8783cacc3c에서 검사 요약을 받았으면 영역과 안내는 그대로 두고, 장수를 표시할 수 있는 프로젝트가 있을 때만 수를 적는다. 예전 5장과 0장을 모두 표시하지 않으면서 안내를 찾을 수 있는지 단위 시험에 추가했다. mvr HTTP에서 `today-single.spec.ts`와 `today-aggregate.spec.ts` 전체를 다시 실행해 6통과, 0실패, 0건너뜀이다. 두 검사의 합과 먼저 여는 검사의 수를 비교하는 단계도 통과했다.
- mvr 8783cacc3c에서 TypeScript, ESLint, Prettier를 다시 통과했다. 전체 웹 단위 시험은 407개 파일 3,810통과, 10예상 실패, 0일반 실패, 0건너뜀이다.
- mvr 브라우저 8783cacc3c에서 영역 이름이나 표시 문장을 찾는 대역 시험 `evidence-capture.spec.ts`, `evidence.spec.ts`, `pass-state.spec.ts`, `round2-capture.spec.ts`, `today.spec.ts` 전체를 다시 실행해 40통과, 9건너뜀, 0실패다. 위 네 부분의 전체 합계는 이 추가 수정 전의 결과다.
- mvr HTTP 8783cacc3c에서 `start-rows.spec.ts` 전체는 3통과, 0실패, 0건너뜀이다.
- mvr 팀 시험 8783cacc3c에서 `confirmed-pass.spec.ts`, `second-check.spec.ts`, `line-review.spec.ts` 전체는 6통과, 0실패, 0건너뜀이다.
- mvr 8783cacc3c에서 공개 실행에서 제외한 시험도 다시 실행했다. 서버 시험 41통과, 2예상 실패, 0일반 실패, 0건너뜀이다. 현장 시계를 붙인 HTTP 큰 목록 시험은 7통과, 0실패, 0건너뜀이다.

### 남은 확인과 정리

- mvg team 52775077678, 1e8b1c2e0a에서 `line-review.spec.ts`, `roles.spec.ts`, `review-pages.spec.ts`, `label-claim.spec.ts` 실행이 제출 시점에 진행 중이다. 호스팅 결과는 아직 집계하지 않았다. 승인 카드 시험 두 건은 시험 화면 수정이 합쳐진 뒤 다시 확인해야 한다.
- 백엔드 전체와 연동 전체는 실행하지 않았다. 마지막 수정은 오늘의 재검 영역과 안내에 한정했다. 그 뒤 대역 시험의 나머지 파일과 운영 현황·라인의 HTTP 시험, 호스팅 서버 시험은 반복하지 않았다.
- 개발 서버에서 시작한 pytest, npm, TypeScript, ESLint, Prettier, Vitest, 빌드, 브라우저와 시험 서버, 현장 시계 실행은 모두 끝났다. 작업 폴더와 임시 폴더를 사용하는 프로세스를 나열해 확인용 셸만 남았고 사용한 포트에 대기 중인 서버가 없음을 확인했다. `mvr --drop`으로 작업 폴더와 임시 자료를 지웠다. 호스팅 실행은 유지하고, 해당 로그를 쓴 로컬 대기 프로세스만 번호를 확인해 종료했다.

## 세 번째 제출 · 2026-12-31

공동 작업 e785aa0061에 이어 화면 검토 d8f068f036, 서버 검토 89c6e58921을 순서대로 병합했다. 병합 결과는 c9533734b5다.

### 항목별 변경

| 항목 | 커밋 | 전 | 후 |
|---|---|---|---|
| LG3 | 78f681c92d | 자동 합격을 연 판에서 모델 조치가 있으면 검사자가 맡을 수 있는 두 번째 확인 4장이 재검 1장 옆에서 빠졌다. 모두 빠지면 설명도 없었다. | 재검 1장과 두 사람 확인 4장을 각각 표시한다. 두 번째 확인은 해당 묶음의 첫 사진을 맡아 연다. 관리 권한을 새로 주지 않는다. 첫 의견을 숨겨 서버에서 일반 재검으로 준 사진은 그대로 재검에만 든다. 다른 사람이 맡은 사진은 열 수 없다고 안내하고, 열 묶음이 없으면 직접 확인할 수 있는 재검 사진이 없다고 밝힌다. |
| LG4 | 78f681c92d | 이견 정리 후 조회에 실패하면 다음 사진 안내가 비거나 이전 응답을 쓸 수 있었다. | ‘의견이 갈린 사진이 몇 장 남았는지 확인하지 못했습니다.’와 ‘다시 시도’를 표시한다. 재조회가 성공할 때까지 이전 사진을 여는 단추가 없다. 준비 중이면 자동 재확인한다. |
| LG5 | 78f681c92d | 확인 목록 조회가 전부 실패해도 검사 요약을 먼저 받았으면 ‘일부 프로젝트’라고 했다. | 읽은 프로젝트가 없으면 ‘재검과 이름표 확인 목록을 불러오지 못했습니다.’라고 한다. LP2의 재검 확인 영역과 다시 시도는 남고 장수는 없다. 일부를 읽은 때에만 ‘일부 프로젝트’라고 한다. |
| LG6 | 78f681c92d | 500개씩 읽는 사이 앞에서 한 곳이 빠지면 두 쪽 어디에도 없는 프로젝트는 미집계에서도 빠졌다. | `getHome`이 합친 최종 응답을 `useHome`이 별도로 읽은 프로젝트 목록과 대조한다. 집계, 미집계, 중단 안내 모두에 없는 곳은 이름과 ‘남은 확인 장수와 자동 합격 상태를 확인하지 못했습니다. 자동으로 다시 확인합니다.’를 표시한다. 새 집계가 오면 수로 돌아간다. 두 목록에서 모두 사라진 프로젝트는 이 대조만으로 찾을 수 없다. |
| LG7 | 78f681c92d | 거르기 단추가 ‘재검 1,002,806’처럼 수만 표시했다. | `countWaiting`으로 센 수에 사진은 ‘장’, 이름표 요청은 ‘건’을 붙인다. |
| LG8 | 이 문서 | 확인 수를 표시하는 곳 가운데 아래 항목이 표에서 빠졌다. | 위치, 근거 필드, 계산 함수와 관련 시험을 보완했다. 이 항목은 문서 수정이다. |
| LR10 | 70d41a5b1c, 78f681c92d | 운영 모델 파일이 판정 당시와 같은지 확인할 수 없다는 안내가 한 장씩 볼 때만 나왔다. | 출시판의 확인 목록에 `modelWarnings`로 프로젝트별 사유를 보낸다. 오늘과 운영 현황은 사진 위에서 한 번만 ‘운영 모델 파일이 판정 당시와 같은지 확인할 수 없습니다. 이전에 자동으로 합격한 사진을 한 장씩 확인하십시오.’라고 한다. 이 안내에는 별도 장수가 없고 모든 사진이 확인 목록에 남는다. |
| LR11 | 70d41a5b1c, 78f681c92d | 준비 중인 프로젝트도 조회 실패로 묶고 30초 뒤 다시 읽었다. | 오늘은 `unavailable` 안의 `records_preparing`을 구분한다. 프로젝트 이름과 ‘이전 결정 기록을 정리하는 중입니다. 잠시 후 자동으로 다시 확인합니다.’를 표시한다. 해당 프로젝트가 있는 동안 5초 간격으로 확인 목록을 다시 읽는다. 다른 프로젝트의 목록과 선택한 종류를 유지하며 준비 중인 곳에는 장수나 실패 경고를 붙이지 않는다. |
| R763 | 70d41a5b1c | 출시판에서도 `modelStops`가 있다고 가정해 문장과 사진을 대조하기 전에 시험이 끝났다. | 출시판에서 필드가 없고 검색과 확인 목록의 사진 번호가 정확히 같은지 확인한다. 자동 합격을 열면 이 사례에서 파일을 확인할 수 없는 한 장만 사유 한 줄에 들어가고 같은 사진은 목록에서 빠진다. 문구 변경 전후의 사진 집합과 출시 안내가 먼저 오는 문장도 대조한다. |

LR10에서 파일 확인은 판정 조건이 같은 묶음의 대표 기록을 읽을 때 함께 한다. 같은 프로젝트 안에서 파일을 한 번만 대조하도록 기존 확인 절차를 쓴다. 이미 별도 사유로 막힌 묶음은 기존 순서를 따른다. 홈 요약이나 프로젝트 자체의 응답 형식은 바꾸지 않았다. 담당자가 수리하는 LG1, LG2, Y18의 조회 시점과 표시, LR7–LR9, LR12, Y12, Y14–Y16의 구현과 예상 실패 표시는 건드리지 않았다.

### LG8 · 두 번째 제출의 장수 표에 추가할 곳

| 표시 위치 | 수를 주는 함수와 필드 | 관련 사례 또는 확인 범위 |
|---|---|---|
| 자동 합격 기준 카드 | `PassCriterionCard.tsx`의 `HeldCriterion`에서 `inspectionWork`로 정한 검사들의 `reviewCount`를 `reviewQueue` → `countWaiting`으로 합친다. | `inspection.test.ts`의 검사 묶음. LG1의 조회 시점은 별도 작업이다. |
| 검사 화면 머리글·요약·거르기 | `RunView.tsx`의 `Run`은 `openReviewCount`로 `reviewCount`에서 `unconfirmedPassCount`와 `othersRejectCount`를 뺀다. `Summary`와 `Results`는 원래 `reviewCount`를 쓰고 불합격을 포함하는 항목만 `counts.NG`를 더한다. | `inspection.test.ts`와 화면 코드 대조 |
| 검사 표와 역할별 검사 목록 | `RunsTable`은 `reviewCount`를 그대로 표시한다. `ProjectRoute.tsx`의 `Rows`도 같은 값을 쓰며 불합격 포함 항목에만 `counts.NG`를 더한다. | `RunsTable.tsx`, `ProjectRoute.tsx` 코드 대조 |
| 한 장씩 확인의 남은 사진 | `ReviewMode`가 `reviewTally`로 현재 재검인 행을 세고, 아직 읽을 행이 있으면 `remainingReview`가 `reviewCount`와 저장 중인 판정을 대조한다. 불합격 확인 중에는 `rejectsLeft`의 본인 몫과 타인 몫도 더한다. 모르는 수는 비운다. | `reviewTally.test.tsx` |
| 다음 검사 단추 | `ReviewNext.tsx`의 `nextRun`은 `reviewCount - unconfirmedPassCount`가 양수인 같은 운영 구분의 가장 오래된 검사를 고른다. `othersRejectCount`는 빼지 않아 본인이 마칠 수 없는 검사도 고를 수 있다. | `reviewWalk.test.tsx`의 다음 검사. 이 차이는 이번에 고치지 않았다. |
| 운영 현황의 오늘 검사 | `useToday`에서 `decisionSummary.waiting`을 받아 `TodayFigures`가 표시한다. 집계 경로가 없는 서버에서는 `todayCounts`로 세고 일부만 알 때는 하한임을 밝힌다. | `operationToday.test.ts` |
| 삭제한 검사 대기와 다른 사람의 두 번째 확인 | 운영 현황의 `Todo`가 추이의 `openDeletedReviews`, 현장 근거의 `secondChecksPending`과 `deletedSecondChecks`를 해당 권한과 조건에서 표시한다. | `OperationOverview.tsx` 코드 대조 |
| 읽지 못해 뺀 사진 | `LeftOutNote`가 `leftOut[projectId].photos`와 `inspections`를 표시한다. 확인할 수 있는 수와 별개다. | `HeldElsewhere.test.tsx` |
| 도우미의 확인 대기 | `inspectionSnapshot`과 `retiredRun`에서 각각 `reviewCount`가 유효하고 `processed` 이내인지 확인한다. `inspectionText`와 `operationChanges`의 안내에 쓴다. | `inspectionProgress.crosscheck.test.ts`, `operationApproval.ts` 코드 대조 |

### 세 번째 실행 기록

모두 개발 서버에서 `mvr`로 실행했다. 먼저 서버 변경 70d41a5b1c에서 검토자 사례와 R763을 포함한 다음 여섯 파일이 220개 통과, 10개 예상 실패, 건너뜀과 일반 실패 0개였다. `test_crosscheck_listread_2026_12_30.py`, `test_crosscheck_listwaits_2026_12_30.py`, `test_list_waits_2026_12_30.py`, `test_queue_model_stops_2026_12_30.py`, `test_sums_while_the_index_is_filled_2026_12_30.py`, `test_upgrade_report_words_2026_12_30.py`.

예상 실패 표시를 지우기 전에는 다음 두 사례가 성공하여 엄격한 예상 실패 검사가 두 건을 실패로 보고했다. 이때 나머지 네 건은 통과했다.

- `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_the_one_cause_of_many_photos_is_said_somewhere_above_the_photo`
- `backend/tests/test_crosscheck_listwaits_2026_12_30.py::test_today_says_that_a_project_is_being_prepared`

처음 웹 검사는 의존성이 없어 시작하지 못했다. 개발 서버에서 `npm ci` 후 다시 실행했다. 화면 시험에서도 표시를 지우기 전 33개 통과, 1개 예상 실패 외에 다음 다섯 건이 성공해 엄격한 예상 실패 검사가 실패로 보고했다. 이들 일곱 건에서만 표시를 지웠다.

- LG3 모델 조치가 있어도 검사자가 볼 수 있는 두 번째 확인 네 장을 빼지 않는다
- LG4 이견 정리 뒤 남은 장수를 읽지 못하면 그 사실을 말한다
- LG5 모든 프로젝트를 읽지 못했으면 일부라고 하지 않는다
- LG6 홈 요약에 아예 없는 프로젝트를 읽지 못한 프로젝트로 표시한다
- LG7 종류 단추의 장수에 단위가 있다

이하 코드 78f681c92d에서 확인했다.

- `mvr` 두 API 형식 생성기 재검사, Prettier, TypeScript, ESLint 모두 통과. 웹 단위 시험 전체 408개 파일 3,828개 통과, 10개 예상 실패, 건너뜀과 일반 실패 0개. `crosscheckListpages.test.tsx`는 기존 14개와 추가 4개 모두 통과했다.
- `mvr` 모의 서버의 `list-preparing.spec.ts`, `crosscheck-listpages.spec.ts`, `today.spec.ts`, `second-check.spec.ts`에서 21개 통과, 6개 예상 실패, 건너뜀과 일반 실패 0개. Playwright 합계 27개에 예상 실패도 들어간다. 검토자의 10건 가운데 4건은 통과했고 아래 3건은 ‘확인 목록 1366’과 ‘확인 목록 1920’에서 각각 예상대로 실패했다.
  - LG1 운영 현황에 다시 들어와 검사 목록을 읽는 동안 이전의 0장으로 할 일이 없다고 하지 않는다
  - LG2 브라우저가 오프라인이라고 알려도 응답하는 서버의 재검을 운영 현황에 보인다
  - LG2 열어 둔 운영 현황은 브라우저가 오프라인이라고 알려도 재검 장수를 다시 읽는다
- 모의 화면을 1366×768과 1920×1080에서 원래 크기로 보았다. 오늘에서 기록 준비 안내와 모델 파일 안내가 각 프로젝트 위에 한 번씩 나오고, 일부를 읽지 못한 경우 긴 프로젝트 이름과 ‘재검 1,002,806장’이 잘리지 않았다. 운영 현황의 지금 할 일에는 재검 1장과 두 사람 확인 4장 옆에 각각 시작 단추가 보였다. 이견 정리 실패와 회복, 한 곳도 못 읽은 경우와 빈 묶음은 단위 시험으로 확인했다.

`mvr`에서 `held_now`, `review_queue`, `modelStops`, `records_preparing`을 참조하는 나머지 서버 시험 45개 파일을 네 번으로 나누었다. 한 번에 최대 네 프로세스로 실행했다. 이 네 번은 반복 확인용으로 `MV_TEST_ONE_API_DESCRIPTION=1`, `MV_TEST_NO_FSYNC=1`을 썼다. 매번 API 설명을 생성하고 쓰기 완료를 확인하는 출시 검증은 별도다. 1~3차는 78f681c92d, 4차는 LP1 시험만 고친 e58b2053ab다.

| mvr | 통과 | 예상 실패 | 실패 | 건너뜀 |
|---|---:|---:|---:|---:|
| 1차 | 367 | 31 | 0 | 0 |
| 2차 | 296 | 1 | 1 | 0 |
| 3차 | 2,417 | 15 | 1 | 0 |
| 4차 | 734 | 0 | 4 | 0 |

- 1차 · `test_assistant_collection_pages.py`, `test_assistant_product_journeys.py`, `test_crosscheck_closed_release_2026_12_30.py`, `test_crosscheck_days_2026_12_30.py`, `test_crosscheck_guard_2026_12_22.py`, `test_crosscheck_heldjoin_2026_12_30.py`, `test_crosscheck_join_recheck_5_2026_12_24.py`, `test_crosscheck_lineorig_2026_12_22.py`, `test_crosscheck_mutation_2026_12_17.py`, `test_crosscheck_rounds_sixth_2026_12_26.py`, `test_crosscheck_verdict_round6_2026_12_22.py`, `test_data_workbench_readonly_storage.py`
- 2차 · `test_drift_and_cards_2026_12_29.py`, `test_drift_days.py`, `test_held_line_sample_2026_12_29.py`, `test_held_numbers_2026_12_30.py`, `test_inspection_history.py`, `test_inspection_runs.py`, `test_label_quality.py`, `test_line_good_rests_2026_12_29.py`, `test_line_join_2026_12_23.py`, `test_line_originals.py`, `test_lock_order_2026_12_29.py`, `test_one_answer_one_moment_2026_12_30.py`
- 3차 · `test_one_verdict_at_every_exit.py`, `test_opinions_2026_12_22.py`, `test_people_differ_2026_12_29.py`, `test_product_data_workbench.py`, `test_project_roles.py`, `test_queue_scale_2026_12_29.py`, `test_recheck_reasons_2026_12_23.py`, `test_release_lock_exits.py`, `test_release_lock_line.py`, `test_reports_of_open_photos_2026_12_30.py`, `test_review_list_grows_2026_12_30.py`, `test_review_pace_2026_12_20.py`
- 4차 · `test_second_person_rows_2026_12_29.py`, `test_secondcheck_undo_2026_12_24.py`, `test_two_person_pages_2026_12_29.py`, `test_unreadable_action_2026_12_25.py`, `test_unreadable_files_2026_12_24.py`, `test_v2_operation_trends.py`, `test_v2_photo_organize.py`, `test_verdict_enumeration.py`, `test_waiting_passes_have_a_place_2026_12_25.py`

다음 두 건은 처음 실패했고, 같은 반복 확인 설정에서 `-p no:mv_free_apps`로 한 건씩 재실행하고 기본 플러그인을 켜서 둘을 같이 실행했다. 결과 차이와 시험 번호를 전달했다. 실행 순서와 부하도 달라서 플러그인이 원인이라고 판단할 수 없다.

- `backend/tests/test_lock_order_2026_12_29.py::test_every_project_page_during_commits`는 개발 서버 부하 25.60에서 확인 목록이 200을 반환했지만 2.608초 걸려 2초를 넘겼다. 잠금 순서 위반과 503은 없었다. 플러그인을 끄고 1통과, 다시 켜고 두 건 모두 통과했다. 132개 요청 중 최대 시간은 각각 부하 26.21에서 1.274초, 부하 35.82에서 1.775초였다.
- `backend/tests/test_review_list_grows_2026_12_30.py::test_a_role_that_was_taken_away_is_not_remembered`는 역할을 지운 직후 `access.visible`이 참이었다. 플러그인을 끄고도 1실패, 다시 켠 두 건에서는 통과했다. 반복 확인용 옵션을 모두 빼고 이 한 건을 다시 실행해도 통과했다. 이 시험은 목록을 요청하지 않고 접근 권한을 직접 확인한다. 접근 권한 코드는 수정하지 않았다.

LP1 시험 e58b2053ab는 앞서 ‘출시판에서 사유별 줄을 없애면’이라고 남긴 변경을 반영했다. `tests/e2e/test_list_pages.py::test_held_pass_has_one_place[review]`와 `tests/e2e/test_list_pages.py::test_held_pass_has_one_place[today]`에서 출시판은 모델 교체 직후와 불합격을 연결하지 못한 뒤 모두 (0, 4)이며 `modelStops`가 없다. 자동 합격을 열었을 때는 기존 (4, 0)과 (0, 4)를 모두 요구한다.

- `mvr` e58b2053ab에서 LP1 두 건과 공개 실행에서 제외되는 보안 시험 14개 파일을 함께 실행해 43개 통과, 2개 예상 실패, 일반 실패와 건너뜀 0개였다.

4차의 다음 네 건은 `mvr`에서 반복 확인용 옵션을 빼고 `-p no:mv_free_apps`로 다시 실행해도 0통과, 4실패, 0건너뜀이었다. 재실행 시작 시 개발 서버 부하 32.31, 남은 공간 323GB로 5분의 1보다 많았다. 첫 사례는 운영 현황의 중단 안내와 홈의 중단 안내가 일치하지 않았다. 나머지 세 사례는 처음에 합격 폴더에 있던 사진이 검사 파일을 열지 못한 첫 회에 이미 재검으로 옮겨졌다. 기록에는 검사 파일을 열 수 없다는 오류가 있었다.

- `backend/tests/test_unreadable_files_2026_12_24.py::test_one_project_keeps_no_page_from_everybody[inspection-at a start]`
- `backend/tests/test_unreadable_files_2026_12_24.py::test_an_inspection_file_that_does_not_open_is_waited_for_one_round[a_folder]`
- `backend/tests/test_unreadable_files_2026_12_24.py::test_an_inspection_file_that_does_not_open_is_waited_for_one_round[no_right]`
- `backend/tests/test_unreadable_files_2026_12_24.py::test_an_inspection_file_that_does_not_open_is_waited_for_one_round[closed_place]`

같은 네 건을 비교하려고 이번에 바꾼 서버 모듈 두 개를 병합 직후 c9533734b5의 내용으로 잠시 되돌렸다. `mvr` 기본 설정에서 0통과, 4실패, 0건너뜀이며 실패한 단언도 모두 같았다. 개발 서버 시작 부하 34.77, 남은 공간 319GB였다. 이 네 건은 변경 전에도 재현되었다. 두 모듈을 e58b2053ab로 복원하고 차이가 없는지 확인했다.

- `mvr` e58b2053ab HTTP 브라우저 시험 14개 통과, 실패와 건너뜀 0개. `today-single.spec.ts`, `today-aggregate.spec.ts`, `start-rows.spec.ts`, `operation-review-order.spec.ts`, `routing.spec.ts`, `upgrade-check.spec.ts`를 실행했다.
- `mvr` e58b2053ab 팀 서버 브라우저 시험 18개 통과, 실패와 건너뜀 0개. `second-check.spec.ts`, `review-pages.spec.ts`, `line-review.spec.ts`, `roles.spec.ts`를 실행했다.

서버 시험은 위 여섯 파일, 네 묶음, LP1과 비공개 실행분을 합쳐 `mvr` 4,077통과, 59예상 실패, 6실패, 0건너뜀이었다. 표시를 지우기 전의 실행과 재실행은 이 합계에서 뺐다. 여섯 건 가운데 두 건은 재실행에서 통과했고 네 건은 변경 전 서버에서도 실패했다. 이견 정리 실패와 빈 상태는 이번에 따로 촬영하지 않았다. 전체 백엔드, 전체 브라우저, 도우미 브라우저, 외부 연동 시험과 호스팅 실행은 하지 않았다. 전체 백엔드는 통합 단계에서 실행한다.

개발 서버에서 시작한 pytest, 웹 검사와 빌드, Playwright, HTTP·팀 서버와 시험용 인증 서버가 모두 끝났다. 작업 폴더와 임시 폴더의 프로세스를 나열했을 때 확인용 셸만 남았고 지정한 웹 포트에 열린 서버는 없었다. `mvr --drop`으로 작업 폴더와 임시 폴더를 삭제했다. 화면 캡처는 저장소 밖에 두었다.
