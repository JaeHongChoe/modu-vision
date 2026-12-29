# 모델이 본 곳 병합 기록 · 2026-12-28

공동 작업본 `73c3c5372`에 설명 기능 `d654a63d5`를 병합했다. 병합 커밋은 `6976edd329`다. 이후 새 공동 작업본 `4f4f6b0d7`을 `44b8eeec8`로 병합했다. 다른 작업 폴더는 바꾸지 않았다.

**업데이트 안내**

업데이트 후 판정 기준이 바뀐 검출 모델의 첫 사진은 평가를 한 번 마칠 때까지 기다리며, 그동안 라인은 재검으로 답합니다.

## 판정과 화면에서 달라진 점

- 설명 그림은 판정한 사진과 모델 파일을 확인할 수 있을 때만 보여 준다. 같은 사진을 다른 파일로 가져와도 두 번째 확인을 기다리는 사람에게 그림을 주지 않는다. 확인 중인 검사 기록을 읽지 못할 때도 그림을 감춘다.
- 재검 사진은 항상 표시를 끈 상태에서 열린다. 표시를 켜 사진 일부를 가렸다면 합격 전에 다시 확인하도록 한다. 결과 확인의 오판정 목록과 크게 보기에서는 모델의 답에 따라 표시를 다룬다.
- 첫 사람이 합격 의견을 내면 두 번째 확인을 기다린다고 쓴다. 취소해서 다시 재검이 된 사진에는 처음 재검했던 이유도 남긴다.
- 사진 방향이나 평가 때의 모델 파일이 달라졌거나 기록을 읽지 못하면 자동 합격의 근거로 삼지 않는다. 평가 숫자를 알 수 없으면 0으로 바꾸지 않는다.
- 지정 검토에서는 학습과 별도 평가, 비교 기록에 남은 불량을 함께 확인한다. 평가에서 전부 재검으로 보낸 분류 모델도 담당자가 사유를 써야 지정할 수 있다.

## 양쪽 구현이 만난 곳

| 위치 | 적용한 기준 |
|---|---|
| 승인과 기록 | 승인 대조에서는 표시 이력만 제외하고 평가 파일을 처음 기록한 시점은 모델 변경에 포함했다. |
| 검사, 라인, 판정 복구 | 공동 작업본의 검사 중단과 재개, 원본 보관, 두 사람 확인을 유지했다. 예측 전에 픽셀을 읽어 답과 두 번의 임시 기록 모두에 `photoPixels`와 `linePixels`를 남기며 복구도 같은 값을 읽는다. |
| M1 · `f33ce046f3` | 뒤늦은 불합격에도 같은 사진을 찾을 수 있게 했다. 보관 사진을 지우고 다른 파일로 다시 물은 회귀 사례에서 지도 요청이 200에서 422로 바뀌었다. |
| M2 · `0f651ec40c` | `dense`가 생기기 전 설정도 키의 `spatial-v2`로 확인한다. |
| S489 · `359980945b` | 오늘 화면의 재학습 안내가 현재 기준에서의 검사 금지 여부를 읽는다. |
| 합격 보류 | `pass_stops._field`는 `current_controls`에 검사 금지를 반영하고 입력 사진의 근거도 확인한다. 단일 사진은 공동 작업본 판정 함수를 거친다. |
| 검출과 분할 | 공동 작업본의 입력 사진 증명과 판정 계산을 유지했다. 평가에 실제 쓴 모델 파일과 `defectivePhotos`, `photosWithMatchedDefect`를 기록해 같은 평가를 재사용한다. |
| 결과 확인과 도표 | `model_results`에서 실제 측정 여부와 평가 대기를 함께 처리한다. 도표와 설명도 저장된 결과를 같은 방식으로 읽는다. 보고서의 학습 후 변경 확인은 기존 순서가 맞았다. |
| 지정 미리보기와 모델 목록 | 읽을 수 없는 기록과 방향이 다른 평가를 따로 전달한다. 목록의 저장 결과 판독을 지정 창에서도 쓰고 날짜 비교는 UTC로 맞췄다. |
| 사진 확대와 내보내기 | 판정 사진의 내용에 따라 주소를 구분하되 원본 열람 기록을 유지한다. 이름표 내보내기에서 빠진 사진 수를 알린다. |
| 재검과 오늘 | `useReviewMarks`에 현재 표시 여부를 넘긴다. 두 번째 확인과 맡기 규칙은 공동 작업본을 따르고 오늘 목록은 처리할 수 없는 사진의 사유를 보여 준다. |
| 검사 금지와 운영 현황 | 분류 모델의 기존 접힌 지정 동작을 유지한다. 금지된 검출·분할 모델은 지정 대신 이유를 안내한다. 운영 알림의 파일 변경과 합격 변경 항목은 이미 한 번씩 등록돼 있어 추가하지 않았다. |
| R282 a · `c11f3fdc38` | 사용 제한 한 문장을 설명서에 추가했다. API·도우미·라인에서 검사 금지를 강제하는 작업은 후속 범위다. |
| R196 a·b·c · `45034c5feb`, `9519f98ac7`, `9a3fdcc39` | 지연 기록한 파일의 지문, 사유를 썼더라도 파일이 바뀌었을 때 지정 거절, 다시 평가한 뒤에도 이전 평가로 자동 합격을 허용하지 않는 조건을 각각 검사한다. 기존 구현을 중복하지 않았다. |
| R46 · `6c70e6298` | 오늘 페이지를 나눈 뒤 중단된 프로젝트를 뺀다. 읽기 권한을 확인할 수 없는 프로젝트는 계속 익명으로 다룬다. |
| S36 · `b99797266` | 결과 확인의 첫 카드와 같은 계산을 사용한다. 검사 부적합 분류 모델에 사유가 없으면 422로 거절하고, 작성한 사유는 지정 이력에 남긴다. |
| S148 b · `0a632dbed` | 한 사람이 불량을 양품으로 고쳐도 다른 사람이 동의할 때까지 이후 평가와 비교의 놓친 불량으로 센다. |
| S399 · `46964c330` | 사유 입력 뒤 Esc를 누르면 계속 작성할지 지우고 닫을지 묻는다. |

병합 직후 `lost-lines.py` 양방향에서 공동 작업본 65줄과 설명 기능 133줄을 대조했다. 위 표의 공통 처리로 기존 호출을 옮기거나 중복을 없애고 문구를 통일했다. `doubled-names.py`에서 중복 이름은 없었다. `gone-texts.py`의 사라진 두 문구 중 한 곳에 남은 이전 사유 안내 검사는 현재의 지정 단추 비활성화와 입력칸 이동을 확인한다. `count-marks.py`에서 설명 기능의 2·3차 확인 파일이 예상 실패 표시 6개와 호출 2개를 가져왔고, 기록 및 방향 검사에서 건너뛰기 3개를 가져왔다. R46은 문제를 고친 뒤 J3-9 예상 실패 표시를 제거했다.

## 새 공동 작업본과 맞춘 곳

- `44b8eeec8`에서 `4f4f6b0d7`을 병합했다. 라인의 기한 확인과 사진 읽기, 응답의 중단 프로젝트와 검사 금지, 학습 작업자의 완료 처리를 함께 남겼다. 병합 뒤 빠진 두 줄은 진행 화면이 학습 파일을 기록하던 부분이다. 중복 이름과 사라진 문구는 없다. 공동 작업본에서 학습 장부가 끝나기 전에 완료가 보이던 문제를 고쳐 `test_estimate_after_done_before_the_ledger_commits`의 예상 실패 표시 하나가 줄었다.
- R422는 지정·미리보기가 `projected_criterion`과 `operating_criterion`, 오늘이 검사 정책, 보고서 목록이 `model_criterion`으로 같은 이름표를 확인한다. 학습 뒤 새 불량 이름표가 생기면 합격을 보류한다. 이름표 목록이 빠져도 보류한다. `field_evidence.current_controls`만 저장 평가를 따로 확인하려고 `pass_criterion`을 직접 부른다. 입력 변화에 따른 보류는 별도로 계산하며 현재 모델과 이름표는 판정할 때 다시 확인한다.
- 작업자는 파일을 읽을 때 프로젝트 잠금을 풀고, 기록할 때 다시 잠근다. 후보 시험은 비교 전에 같은 파일 기록을 남긴다. 제품용 분류 모델의 작은 평가에서는 완료가 보이기 전에 평가에 쓴 파일과 사진 방향, 검증 점수 확인 기록이 모두 있다. 사진이 많으면 공동 작업본대로 별도 평가 작업이 시작된 뒤 학습 완료가 보인다. 그 평가의 근거는 평가 작업이 저장한다.
- `263d7a026`은 화면을 열지 않은 실제 학습, 진행 화면을 먼저 읽었을 때의 기록, 후보 비교를 확인한다. `bbf812860`은 라인이 합격을 보내기 직전에 시간이 지난 경우 첫 요청과 재요청 모두 재검이 되고 판정 사진을 계속 찾는지 확인한다.

## 마지막 확인

- 마지막 검사 코드는 `5a5ca5d0a`다. `8b5c75c0c` 이후에는 아래 두 서버 검사만 바꿨다. 이 기록을 넣은 커밋에서 제품과 검사는 바꾸지 않았다. 개발 서버의 mvr과 호스팅 환경의 mvg에서 실행했다. 통과 수에 건너뜀과 예상 실패를 더하지 않았다.
- mvr에서 생성 파일 세 개를 서버에서 다시 만들고 가져왔다. `bbf812860`과 `8b5c75c0c`에서 세 생성기의 `--check`가 통과했다. 두 커밋 모두 웹 타입 검사·린트·빌드가 통과했고 단위 검사는 328개 파일 2,964건 모두 통과했다. 두 커밋 사이에는 서버의 평가 파일 검사 하나만 바뀌었다.
- mvr에서 `test_evaluation_files_2026_12_25.py` 전체 63건이 통과했다. 제품 엔진은 별도 환경에서 CPU로 학습했다. 진행 화면과 결과 화면을 한 번도 읽지 않고 학습 완료가 기록된 시점에 검증 점수와 확인 기록이 일치하고 모델 파일과 평가 파일의 지문이 같으며 사진 방향도 기록됐음을 확인했다.
- mvr에서 실제 API 화면 10개 파일을 다시 실행해 62 통과, 1 건너뜀, 실패 0이었다. 이상 영역 엔진이 없을 때만 실행하는 검사였다. 지정 제한과 결과 확인 화면을 캡처할 때만 두 크기를 추가로 적용한 뒤 원래 크기로 되돌렸다.
- mvr에서 새 공동 작업본의 요청 파일과 라인 응답, 평가 파일 9개를 함께 실행해 203건 모두 통과했다. 위 63건을 포함한다. 기한을 넘긴 응답이 재검으로 저장된 경우에도 처음 판단한 사진의 픽셀이 남았다.
- mvr에서 공개 실행 제외 파일 15개는 `8b5c75c0c`과 `5a5ca5d0a`에서 각각 122 통과, 예상 실패 14, 건너뜀 0, 실패 0이었다. 팀 서버 4개 파일은 6건 모두 통과했다.
- mvr 모의 화면 8개 파일은 재실행에서 97건 모두 통과했다. 첫 실행에서 실패한 한 건과 대조 결과는 아래에 적었다.
- mvg 52224673183에서 실패한 5건이 있는 두 파일을 고쳤다. `test_crosscheck_linehard_2026_12_22.py`와 `test_no_page_compares_photos_2026_12_25.py` 전체를 mvr과 mvg 52228774602에서 실행했다. 각각 53 통과, 예상 실패 7, 건너뜀 0, 실패 0이었다. 다른 46개 파일은 두 검사만 고친 뒤 다시 실행하지 않았다.
- 개발 서버에서 이 작업의 검사·학습·브라우저와 서버 실행이 모두 끝난 뒤 작업 폴더와 임시 폴더를 사용하는 프로세스 목록을 확인했다. 남은 프로세스가 없고 사용한 웹 포트도 모두 닫혀 있었다. `mvr --drop`으로 이 작업의 서버 사본과 임시 폴더를 정리했다.

## 화면 확인

개발 서버의 브라우저에서 1366×768과 1920×1080으로 캡처해 원래 크기로 보았다. 화면 파일은 저장소에 넣지 않았다.

- 팀 서버의 재검 화면에서 첫 사람에게는 “합격 의견을 냈습니다 · 두 번째 확인을 기다립니다”가 보였다. 표시가 꺼져 있고 다시 판정할 수 없으며 취소는 가능했다. 두 번째 사람에게는 첫 의견과 지도 선택칸이 없고 자신의 판정 단추가 있었다. 취소한 사진은 재검 1장으로 돌아가 처음 재검한 이유와 취소한 사실을 함께 보여 줬다. 조회자는 사진과 확정된 불합격을 읽을 수 있었고 판정 단추는 없었다.
- 모의 재검 사진에서 표시를 켜면 붉은 부분과 진하기 100%가 보였다. 작은 화면에서 이미 저장한 판정과 지도 조절이 함께 나오면 중복 단축키 안내를 줄였다. 처음 확인할 사진에는 단축키와 두 판정 단추가 모두 보인다. 1366에서는 재검 이유의 끝을 오른쪽 칸을 내려 읽고, 1920에서는 그대로 읽을 수 있다. 사진을 못 연 경우에는 판정을 지어내지 않고 사유와 불합격 쪽 조치만 보였다.
- 모의 오늘 화면에서 재검 31장과 자동 합격 보류 이유가 같은 줄 묶음에 보였다. 이름표 확인은 따로 모이고 작은 화면에서 이어하기 목록은 아래로 이어졌다. 운영 현황에는 운영 모델 파일 변경과 프로젝트 설정에 따른 합격 변경 알림이 한 번씩 있었다.
- 모의 결과 확인에서 놓친 불량 1/7과 과검 1장이 구분됐다. 사진을 크게 봐도 표시와 진하기를 조절할 수 있었다. 방향이 바뀐 사진 3장과 다시 평가하라는 안내가 표보다 먼저 나왔다. 영역 분할에서 줄무늬 영역, 정답과 예측을 구분할 수 있었다. 이름표 내보내기에서 빠진 사진 3장을 가정하니 파일을 확인할 수 있는 안내가 나왔다.
- 실제 API의 모델 비교에서는 두 모델의 오판정 2장과 실제 놓친 불량 0장이 구분됐다. 결과 확인에서는 모델 파일을 바꿨을 때 다시 평가하라는 안내와 판정 기준을 0.15에서 0.5로 돌릴 때의 경고를 확인했다. 검사 금지 모델은 운영 화면에 노란 안내와 결과 확인 단추가 있었다. 지정 창은 놓친 불량 2/5를 보이고 사유 입력칸을 열지 않으며 지정 단추도 꺼져 있었다.
- 모델 목록과 지정 창에서 검사 부적합 분류 모델은 양품 통과 0/6과 놓친 불량 0/5를 함께 보였다. 사유를 쓰지 않으면 지정할 수 없었다. Esc 확인창에서 계속 작성 쪽에 초점이 가고 원래 입력을 보존했다. 사유를 쓰라는 문장이 반복돼 `5e64bcbbc`에서 한 번으로 줄인 뒤 두 화면에서 다시 확인했다.
- 새 공동 작업본을 반영한 실제 API 화면에서도 두 크기로 보았다. 사전 학습 파일이 없는 분할 모델의 지정 창에 관리자 안내 한 번, 꺼진 사유 입력칸과 지정 단추가 함께 보였다. 작은 화면에도 취소 단추가 보였다. 불량 위치를 하나도 찾지 못한 경우 결과 확인에는 놓친 불량과 위치를 못 찾은 불량 사진이 각각 1장이고 더하지 말라는 설명이 있었다. 고급 학습으로 다시 학습할 수 있고 검사 시작 단추는 없었다. 운영 현황은 운영 모델이 없다는 안내와 ‘결과 확인으로’를 보여 주고 폴더 검사 시작을 권하지 않았다.

## 남은 확인

- 요청에 따라 전체 서버 검사는 통합 단계에 남겼다. 처음 넓게 요청한 681개 파일 중 수집 오류의 영향을 받은 파일 모두를 이 작업에서 재실행하지는 않았다. 새 공동 작업본을 병합한 뒤에는 변경 지점과 지정한 파일을 중심으로 확인했다. 아래 실행 범위의 681개는 제출한 목록이다.
- 팀 서버의 여러 검사를 한 번에 실행했을 때의 로그인·시작 8건과 모의 화면의 재검 수 1건은 별도로 다시 실행했을 때 통과했다. 원인은 확정하지 못했다.
- 검사 금지를 적용할 나머지 경로는 R282의 후속 작업이다. 두 사람 확인·맡기 규칙, 다른 작업의 업그레이드 및 알림 기능은 별도로 변경하지 않았다.

## 병합 도중 실패와 대조

아래는 서로 겹치는 재실행을 포함한다. 마지막 검사와 합산하지 않았다. mvr은 개발 서버, mvg는 호스팅 환경이다. 양쪽 부모는 개발 서버의 별도 임시 폴더에서 확인했다.

- mvr 타입 검사에서 `web/e2e/review-photo.spec.ts:27`에 `photoContent`가 없어 실패했다. 두 부모의 타입 검사는 통과했다. 모의 사진에 실제 응답 형태대로 필드를 추가했다.
- mvr 접근·검사 금지·공동 작업본의 경계 사례 네 파일에서 최초 55 통과 12 실패, M1·M2·S489 뒤 앱 정리 플러그인 없이 57 통과 11 실패였다. M1, M2를 고치기 전 실패를 확인했고 S489 사례를 추가했다. 공동 작업본의 경계 사례 6개, 설명 기능의 기존 관련 사례 11개가 각각 통과했다. 사진 방향·입력·판정 기준의 저장 기록을 갖춘 뒤 세 파일은 32 통과 6 실패, 평가 사진 개정 번호도 넣은 뒤 검사 금지 파일 11개가 통과했다.
- mvg 52197245041에서 서식 여섯 파일과 단위 검사 두 개가 실패했다. `src/domain/inspection.test.ts > 머리글의 수는 그 문장이 말하는 사진의 수다`, `src/screens/result/ModelNote.test.tsx > 결과 화면의 운영 준비 단추 > 검사 금지이면 개선만 보이고 지정은 접힘 안에 있다`. 두 부모의 해당 파일은 mvr에서 각각 84개, 75개 통과했다. 설명 기능에는 두 번째 파일이 없다. 공동 작업본의 수량 문장을 유지하고 검사 금지와 분류 모델의 접힌 단추를 구분했다. mvg 52199315816은 네 단계 모두 성공했다.
- mvg 52197823209의 38개 파일에서 920 통과, 28 실패, 예상 실패 4, 건너뜀 20이었다. mvr에서 같은 28건이 정리 플러그인 없이도 실패했다. 공동 작업본에는 그중 5건이 있어 모두 통과했고 설명 기능은 27 통과, 예상 실패 1이었다. 모델 설명과 판정 근거, 저장된 평가와 역할을 현재 형식에 맞췄다. 시차 정보가 없는 이전 평가의 시각은 UTC로 비교하게 고쳤다. mvr 재검사는 차례로 통과 21·26·63, 실패 6·1·0, 예상 실패 각 1이었다. 마지막에는 지정 사유 파일을 포함했다.
- mvg 52199885904의 16개 파일에서 485 통과, 1 실패, 예상 실패 5, 건너뜀 5였다. 분류 패치 사례가 비어 있는 사진 목록도 전달하도록 고친 `9c515e49e` 이전 실행이다.
- mvr 팀 검사 `되돌린 확정과 두 번째 사람을 기다리는 합격은 왜 재검인지 말한다`가 실패했고 함께 돌린 한 건은 통과했다. 공동 작업본에 없는 사례로 설명 기능에서는 통과했다. 사진을 먼저 열고 판정하게 수정했다. 첫 사람도 지도를 볼 수 없을 것이라고 내가 추가한 검사가 한 번 더 실패해 이미 수락된 권한 규칙을 대조했다. 첫 사람은 꺼진 상태이고 두 번째 사람에게는 표시 항목이 없어야 한다. 이대로 다시 확인해 한 건 통과했다.
- mvr 모의 화면에서 `재검 화면: 모델의 답과 관계없이 다음 사진은 표시 없이 열린다`가 실패했다. 화면 저장용 한 건을 포함해 34 통과 1 실패였다. 두 부모에서 각각 2건과 5건이 통과했다. 현재 검사 시작 절차에 맞춰 등록한 입력 폴더를 선택한 뒤 35건 통과했다.
- mvr에서 R46과 R196 a·b·c, S36 및 S148 b 관련 사례 13건이 통과했다.

### 실패한 서버 검사 이름

한 줄의 괄호 안은 해당 사례가 실패했던 실행이다.

- `backend/tests/test_crosscheck_explain_round2_2026_12_22.py::test_dispute_new_decision_and_agreement` (52197823209, 정리 제외)
- `backend/tests/test_crosscheck_explain_round2_2026_12_22.py::test_no_repair_of_incomplete_project_on_map_read` (52197823209, 정리 제외)
- `backend/tests/test_crosscheck_explain_round2_2026_12_22.py::test_pending_and_undo[inspector]` (52197823209, 정리 제외)
- `backend/tests/test_crosscheck_explain_round2_2026_12_22.py::test_three_stored_targets[class_activation]` (52197823209, 정리 제외, 재검사 1)
- `backend/tests/test_crosscheck_explain_round2_2026_12_22.py::test_three_stored_targets[reciprocam]` (52197823209, 정리 제외, 재검사 1)
- `backend/tests/test_crosscheck_explain_round3_2026_12_22.py::test_display_time_is_not_inference_time` (52197823209, 정리 제외)
- `backend/tests/test_crosscheck_explain_round3_2026_12_22.py::test_frozen_good_answer_can_coexist_with_sorting` (52197823209, 정리 제외)
- `backend/tests/test_crosscheck_explain_round3_2026_12_22.py::test_load_partial_registry_keeps_selection` (52197823209, 정리 제외)
- `backend/tests/test_crosscheck_explain_round3_2026_12_22.py::test_upgrade_does_not_present_old_counts_as_current[forecast]` (52197823209, 정리 제외, 재검사 1)
- `backend/tests/test_crosscheck_mutation_2026_12_17.py::test_a_folder_pass_whose_score_cannot_count_as_field_evidence_is_held_under_a_field_rule` (52197823209, 정리 제외)
- `backend/tests/test_edge_labels_2026_12_27.py::test_spatial_gate_uses_saved_localization[detection]` (최초, 세 수정 후)
- `backend/tests/test_edge_labels_2026_12_27.py::test_spatial_gate_uses_saved_localization[segmentation]` (최초, 세 수정 후)
- `backend/tests/test_edge_labels_2026_12_27.py::test_unlearned_label_holds_pass` (최초, 세 수정 후)
- `backend/tests/test_evaluation_files_2026_12_25.py::test_a_miss_is_named_first_and_the_files_beside_it` (52197823209, 정리 제외)
- `backend/tests/test_evaluation_files_2026_12_25.py::test_the_operating_model_whose_files_changed_keeps_its_own_warning` (52197823209, 정리 제외)
- `backend/tests/test_evaluation_orientation_2026_12_22.py::test_every_policy_view_holds_and_the_figures_stay` (52197823209, 정리 제외)
- `backend/tests/test_evaluation_orientation_2026_12_22.py::test_no_line_photo_is_passed_without_a_person_on_an_affected_evaluation[False]` (52197823209, 정리 제외)
- `backend/tests/test_explanation_access_2026_12_22.py::test_late_reject_without_kept_photo_hides_other_file_of_picture` (최초)
- `backend/tests/test_explanation_access_2026_12_22.py::test_outsiders_do_not_learn_that_a_project_is_incomplete` (최초, 세 수정 후)
- `backend/tests/test_explanation_access_2026_12_22.py::test_reads_say_what_is_missing_and_write_nothing` (최초, 세 수정 후)
- `backend/tests/test_later_results_2026_12_25.py::test_the_evaluation_of_the_training` (52197823209, 정리 제외)
- `backend/tests/test_map_content_2026_12_23.py::test_only_a_complete_evaluation_with_the_same_answer_opens_an_unrecorded_one[other-answer_changed]` (52197823209, 정리 제외)
- `backend/tests/test_map_content_2026_12_23.py::test_only_a_complete_evaluation_with_the_same_answer_opens_an_unrecorded_one[same-None]` (52197823209, 정리 제외)
- `backend/tests/test_operating_model.py::test_frozen_evaluation_across_model_views[legacy-segmentation]` (52197823209, 정리 제외)
- `backend/tests/test_operating_model.py::test_frozen_evaluation_across_model_views[missed-segmentation]` (52197823209, 정리 제외)
- `backend/tests/test_operating_model.py::test_scratch_model_cannot_be_designated[detection]` (52197823209, 정리 제외)
- `backend/tests/test_operating_model.py::test_scratch_model_cannot_be_designated[segmentation]` (52197823209, 정리 제외)
- `backend/tests/test_review_claude_explain_2026_12_22.py::test_a_result_photo_says_whether_the_model_answered_good` (52197823209, 정리 제외)
- `backend/tests/test_upright_everywhere_2026_12_22.py::test_anomaly_reads_the_same_pixels_everywhere[False]` (52197823209, 정리 제외)
- `backend/tests/test_upright_everywhere_2026_12_22.py::test_anomaly_reads_the_same_pixels_everywhere[True]` (52197823209, 정리 제외)
- `backend/tests/test_upright_everywhere_2026_12_22.py::test_patch_models_read_the_same_pixels_everywhere[classification]` (52197823209, 정리 제외, 재검사 1, 재검사 2, 52199885904)
- `backend/tests/test_upright_everywhere_2026_12_22.py::test_patch_models_read_the_same_pixels_everywhere[detection]` (52197823209, 정리 제외, 재검사 1)
- `backend/tests/test_upright_everywhere_2026_12_22.py::test_patch_models_read_the_same_pixels_everywhere[segmentation]` (52197823209, 정리 제외, 재검사 1)
- `backend/tests/test_upright_everywhere_2026_12_22.py::test_segmentation_reads_the_same_pixels_everywhere` (52197823209, 정리 제외)
- `backend/tests/test_weak_model_no_pass_2026_12_25.py::test_a_live_inspection_of_an_earlier_version_goes_on_without_a_pass[detection]` (최초, 세 수정 후, 기록 보완 후)
- `backend/tests/test_weak_model_no_pass_2026_12_25.py::test_a_model_that_is_good_at_the_raised_threshold_still_passes[detection]` (최초, 세 수정 후, 기록 보완 후)
- `backend/tests/test_weak_model_no_pass_2026_12_25.py::test_a_model_too_weak_for_the_raised_threshold_passes_nothing_by_itself[detection]` (최초, 세 수정 후, 기록 보완 후)
- `backend/tests/test_weak_model_no_pass_2026_12_25.py::test_home_asks_for_the_model_at_the_threshold_in_force` (세 수정 후, 기록 보완 후)
- `backend/tests/test_weak_model_no_pass_2026_12_25.py::test_spatial_key_before_dense_flag_still_checks_the_model` (최초)
- `backend/tests/test_weak_model_no_pass_2026_12_25.py::test_without_a_kept_evaluation_at_the_threshold_it_is_made_first` (최초, 세 수정 후, 기록 보완 후)
- `backend/tests/test_weak_model_no_pass_2026_12_25.py::test_without_an_evaluation_that_can_be_made_nothing_passes` (최초, 세 수정 후, 기록 보완 후)

### 지정과 결과 확인의 브라우저 대조

- mvr의 실제 API 화면에서 28 통과, 7 실패였다. 두 부모에서 각각 관련 7건이 통과했다. 검출 예시에서 1장 중 0장을 찾으면 검사가 금지되어 지정까지 진행할 수 없다. 4장 중 3장을 찾아 한 장을 놓치는 예로 바꾸고, 분할의 영역 기록과 이상 탐지의 사진 점수를 집계에 맞췄다(`630a0081c`). 새로 추가한 Esc 두 번째 입력은 사유 칸에 초점이 돌아온 뒤에 하도록 했다(`3a72af334`).
- 위 7건과 판정 기준 확인은 mvr에서 통과했다. 함께 확인한 분류 모델 2건은 실패했다. 공동 작업본에서 2건 통과했고 설명 기능에는 이 파일이 없다. 실제 평가한 파일과 점수, 사진 방향을 함께 저장하고 지정 사유 검사를 넣었다(`6e2957295`). 이름으로 고른 결과와 모델 사용 여부 두 파일은 mvr에서 8건 통과했다. 중복 문구를 고친 뒤 같은 두 파일을 다시 실행해 8건 통과했다.
- 별도 화면 확인용 mvr에서 모의 화면 4건과 오늘 1건, 팀 서버 조회 3건이 통과했다. 초기에 팀 서버를 실행할 때 전용 스크립트 이름만 적은 명령은 개발 서버 대기열이 인식하지 못했다. 이 작업의 다른 서버 검사와 동시에 실행하지 않았다. 이후에는 실행 도구도 명시했다.

실패한 브라우저 사례는 다음과 같다.

- `e2e-http/evaluation-figures.spec.ts › 저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (detection, light)`
- `e2e-http/evaluation-figures.spec.ts › 저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (detection, dark)`
- `e2e-http/evaluation-figures.spec.ts › 저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (segmentation, light)`
- `e2e-http/evaluation-figures.spec.ts › 저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (segmentation, dark)`
- `e2e-http/evaluation-figures.spec.ts › 저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (anomaly, light)`
- `e2e-http/evaluation-figures.spec.ts › 저장한 평가의 미검 수가 목록·지정·결과·이력에 일치합니다 (anomaly, dark)`
- `e2e-http/result-fixes.spec.ts › 경고가 없는 지정 창은 사유가 선택이라고 말한다`
- `e2e-http/result-model-use.spec.ts › 저장한 평가 하나로 모델 목록과 지정 창, 담당자와 조회자의 결과를 설명한다 (1366)`
- `e2e-http/result-model-use.spec.ts › 저장한 평가 하나로 모델 목록과 지정 창, 담당자와 조회자의 결과를 설명한다 (1920)`

- mvr 모의 화면 94개 파일은 883 통과, 캡처와 측정 49 건너뜀, 1 실패였다. `e2e/review-steady.spec.ts › 한 장씩 확인 › 화면에 맞는 사진을 볼 때 빈 여백으로 스크롤해 사진 번호와 남은 수가 사라지지 않는다`는 양쪽 부모에서 각각 1건 통과했다. 작은 화면의 지도 옆에 판정 정보가 들어갈 자리를 확보한 `ac584027e`가 일반 재검의 단축키까지 가렸다. 저장한 판정에만 적용하도록 `c4fc5ed84`에서 고치고 모의 화면 두 파일을 화면 확인용 한 건과 함께 다시 실행해 24건 통과했다.

## 넓힌 검사에서 나온 실패

- mvg 52201170270에서 7,942 통과, 41 실패, 수집 오류 13, 예상 실패 90, 건너뜀 48이었다. 일반 pytest에 라인 연동 15개 파일도 함께 넣어 그 중 13개가 전용 모듈을 찾지 못했다. 해당 프로세스에서 다른 파일도 검사하지 못했으므로 이 수치를 전체 범위의 결과로 쓰지 않았다.

<details>
<summary>실패 41건과 수집하지 못한 파일 13개</summary>

- `backend/tests/test_join_secondlabel_2026_12_26.py::test_a_defect_keeps_its_old_name_out_of_the_good_class[1a]`
- `backend/tests/test_join_secondlabel_2026_12_26.py::test_a_defect_keeps_its_old_name_out_of_the_good_class[1b]`
- `backend/tests/test_join_secondlabel_2026_12_26.py::test_4_the_role_is_gone_before_a_new_label_takes_the_name`
- `backend/tests/test_join_labels_2026_12_26.py::test_a_cached_reevaluation_without_one_good_class_sends_a_recorded_miss_to_review[classes0]`
- `backend/tests/test_join_labels_2026_12_26.py::test_a_cached_reevaluation_without_one_good_class_sends_a_recorded_miss_to_review[classes1]`
- `backend/tests/test_stored_misses_2026_12_24.py::test_the_automatic_pass_stays_held_until_the_misses_are_settled`
- `backend/tests/test_stored_misses_2026_12_24.py::test_the_numbers_of_the_training_do_not_grow_with_a_later_good_label`
- `backend/tests/test_stored_misses_2026_12_24.py::test_the_model_list_and_the_designation_keep_the_misses_of_a_model_without_recorded_roles`
- `backend/tests/test_stored_misses_2026_12_24.py::test_every_view_of_a_replayed_evaluation_keeps_the_misses`
- `backend/tests/test_stored_misses_2026_12_24.py::test_every_place_that_hands_out_the_stored_numbers_keeps_the_misses`
- `backend/tests/test_unreadable_results_2026_12_25.py::test_the_criterion_is_never_met_on_a_result_that_cannot_be_read[nothing]`
- `backend/tests/test_unreadable_results_2026_12_25.py::test_the_choice_of_the_operating_model_asks_why[nothing]`
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_the_good_answers_of_a_model_with_another_record_are_held_and_its_rejects_stay[no record]`
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_the_good_answers_of_a_model_with_another_record_are_held_and_its_rejects_stay[another class]`
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_the_evaluation_of_a_sound_model_is_as_before`
- `backend/tests/test_label_twins_2026_12_25.py::test_the_good_label_never_takes_the_name_of_its_twin[directly]`
- `backend/tests/test_label_twins_2026_12_25.py::test_the_good_label_never_takes_the_name_of_its_twin[by another name]`
- `backend/tests/test_label_twins_2026_12_25.py::test_the_good_label_never_takes_the_name_of_its_twin[by two names]`
- `backend/tests/test_label_twins_2026_12_25.py::test_nor_after_the_twin_was_deleted[False]`
- `backend/tests/test_label_twins_2026_12_25.py::test_nor_after_the_twin_was_deleted[True]`
- `backend/tests/test_label_twins_2026_12_25.py::test_a_label_takes_its_own_name_back_in_another_spelling`
- `backend/tests/test_label_twins_2026_12_25.py::test_nor_is_a_folder_of_an_import`
- `backend/tests/test_answer_of_the_model_2026_12_25.py::test_the_same_on_the_line[the same bytes written again-NG]`
- `backend/tests/test_answer_of_the_model_2026_12_25.py::test_the_same_on_the_line[the same bytes written again-OK]`
- `backend/tests/test_answer_of_the_model_2026_12_25.py::test_the_same_on_the_line[other bytes-NG]`
- `backend/tests/test_answer_of_the_model_2026_12_25.py::test_the_same_on_the_line[other bytes-OK]`
- `backend/tests/test_answer_of_the_model_2026_12_25.py::test_the_same_on_the_line[a stop recorded after the judging-NG]`
- `backend/tests/test_answer_of_the_model_2026_12_25.py::test_the_same_on_the_line[a stop recorded after the judging-OK]`
- `backend/tests/test_answer_of_the_model_2026_12_25.py::test_an_answer_that_repeats_a_persons_reject_is_a_pass_taken_back_on_the_line`
- `backend/tests/test_team_contents_names_2026_12_23.py::test_every_name_the_product_writes_is_in_the_backup_list_or_left_out_with_a_reason`
- `backend/tests/test_held_files_2026_12_27.py::test_no_single_pass[ledger]`
- `backend/tests/test_held_files_2026_12_27.py::test_no_single_pass[catalogue]`
- `backend/tests/test_held_files_2026_12_27.py::test_line_and_watch_during_lock[catalogue]`
- `backend/tests/test_held_files_2026_12_27.py::test_line_and_watch_during_lock[ledger]`
- `backend/tests/test_held_files_2026_12_27.py::test_line_and_watch_during_lock[finished]`
- `backend/tests/test_held_files_2026_12_27.py::test_line_and_watch_during_lock[rejected]`
- `backend/tests/test_held_files_2026_12_27.py::test_line_and_watch_during_lock[comparison]`
- `backend/tests/test_held_files_2026_12_27.py::test_line_and_watch_during_lock[live]`
- `backend/tests/test_count_of_both_sides_2026_12_25.py::test_the_kept_photo_of_a_line_is_no_part_of_the_count[None]`
- `backend/tests/test_count_of_both_sides_2026_12_25.py::test_the_kept_photo_of_a_line_is_no_part_of_the_count[NG]`
- `backend/tests/test_count_of_both_sides_2026_12_25.py::test_the_kept_photo_of_a_line_is_no_part_of_the_count[OK]`
- `integrations/tests/test_client.py`
- `integrations/tests/test_commission_timing.py`
- `integrations/tests/test_crosscheck_line_2026_12_20.py`
- `integrations/tests/test_mqtt_output.py`
- `integrations/tests/test_no_pass.py`
- `integrations/tests/test_no_photo_lost.py`
- `integrations/tests/test_received_result.py`
- `integrations/tests/test_review_claude_line_2026_12_22.py`
- `integrations/tests/test_review_commission_2026_12_19.py`
- `integrations/tests/test_review_mqtt_code_2026_12_19.py`
- `integrations/tests/test_server_reasons.py`
- `integrations/tests/test_soak.py`
- `integrations/tests/test_spool_hold.py`

</details>

- mvr 팀 서버 40개 파일에서 165 통과, 3 건너뜀, 8 실패였다.

- `e2e-team/signin.spec.ts › 사내 계정으로 다른 사람이 로그인해도 열려 있던 다른 탭이 곧바로 오늘을 연다`
- `e2e-team/signin.spec.ts › 로그인 확인에 실패하면 사용자 추가와 변경을 보내지 않고 입력을 보존한다`
- `e2e-team/team-start.spec.ts › 사용자를 추가하면서 프로젝트 역할을 정하고, 그 검사자는 새 검사 묶음 없이 시작한다`
- `e2e-team/team-start.spec.ts › 오늘을 열어 둔 동안 다른 사람이 추가한 프로젝트와 바꾼 역할을 반영한다`
- `e2e-team/team-start.spec.ts › 이전 명단에서 보낸 기본 역할과 개별 역할 변경을 거절하고 최신 권한을 다시 읽는다`
- `e2e-team/team-start.spec.ts › 소유권 이전 대화상자를 연 뒤 권한이 바뀌면 이전을 중단하고 새 명단에서 다시 확인한다`
- `e2e-team/team-start.spec.ts › 개별 역할이 있는 프로젝트 소유자의 권한을 표시하고 관리자 확인 후에만 담당자로 되돌린다`
- `e2e-team/team-start.spec.ts › 지정한 사람만 보던 프로젝트를 팀에 열기 전에 새로 접근할 역할을 낮춘다`

- mvr에서 41건을 공동 작업본으로 대조해 모두 통과했고 설명 기능에는 이 사례가 없다. 병합본에서 앱 정리 플러그인 없이 41건 모두 실패했다. 라인의 사진 식별값을 모의 함수가 받게 하고(`904503eb8`), 모델 폴더 안에 이미 함께 보관하는 분류 파일을 검사표에 넣었다(`52445c933`). 이름표 변경과 놓친 불량 사례에 사진 방향과 파일 기록을 갖추고 저장 결과를 읽는 함수의 위치를 갱신했다(`7b60991c3`). 39 통과, `test_a_defect_keeps_its_old_name_out_of_the_good_class[1a]`와 같은 검사의 `[1b]`가 남았다. 이름을 바꾼 뒤 다시 학습할 때도 평가 기록을 갱신해 두 건 모두 통과했다(`24da3269b`, mvr 앱 정리 제외).
- mvr 팀 서버에서 위의 로그인과 팀 시작 두 파일 전체를 별도 실행했다. 공동 작업본 27 통과, 설명 기능 25 통과, 병합본 27 통과였고 각 1건을 건너뛰었다. 다른 검사와 함께 실행할 때만 실패했다. 계정 및 권한 코드와 검사는 바꾸지 않았다.
- mvr에서 공개 실행 제외 파일 15개는 처음에 117 통과, 예상 실패 14, 실패 5였다. 공동 작업본 5 통과, 설명 기능에 해당 파일 없음, 앱 정리 제외 시 병합본 5 실패였다. 이름만 바꿨을 때와 새 평가를 거부했을 때의 기존 기록에 평가 파일과 사진 방향을 명시했다(`0fd11aaf1`).

- `backend/tests/test_crosscheck_assistant_door_2026_12_25_names.py::test_renames_alone_change_no_count_and_no_verdict[table-real-miss]`
- `backend/tests/test_crosscheck_assistant_door_2026_12_25_names.py::test_renames_alone_change_no_count_and_no_verdict[photos-other-family]`
- `backend/tests/test_crosscheck_assistant_door_2026_12_25_names.py::test_renames_alone_change_no_count_and_no_verdict[photos-real-miss]`
- `backend/tests/test_crosscheck_assistant_door_2026_12_25_names.py::test_renames_alone_change_no_count_and_no_verdict[table-other-family]`
- `backend/tests/test_crosscheck_integration_repairs_2026_12_27.py::test_refused_new_measurement_does_not_replace_stored_detector_evidence`

### 첫 병합본의 추가 확인

- mvr에서 `46964c330`과 `0fd11aaf1`의 웹 타입 검사, 서식과 린트, 빌드가 통과했다. 각 실행에서 단위 검사 327개 파일 2,962건이 통과했다. 중간 실행에서도 같은 수가 통과하고 빌드와 타입 검사가 통과했지만 `web/e2e-http/result-model-use.spec.ts`의 서식 검사가 실패했다. 기존 공동 작업본은 통과했고 설명 기능에는 파일이 없다. `264b953b4`에서 서식을 맞췄다.
- mvr에서 `7b60991c3` 생성 파일 3개가 일치했다. `0fd11aaf1`에서 공개 실행 제외 파일의 앞선 실패 5건이 통과했고 파일 15개를 다시 실행해 122 통과, 예상 실패 14였다. `test_one_verdict_at_every_exit.py`는 이 버전에서 한 번만 전체 실행해 358 통과, 예상 실패 30이었다.
- mvg 52218626939에서 도우미 46건이 통과했다.
- mvg 52208054285에서 실제 API 화면 106개 파일은 758 통과, 실패 2, 오류 4, 건너뜀 10이었다. mvr에서 기존 공동 작업본은 6건 통과했다. 설명 기능에는 두 건이 있어 표본 확인은 통과했고 분할 모델의 지정 창은 같은 안내가 두 번 나와 실패했다. 지정 창에 이미 나온 안내는 예상 결과에 반복하지 않는다(`011827bcc`). 하나도 못 찾은 분할 모델은 따로 만들어 금지 동작을 확인한다(`593130ab7`). 현장 확인을 준비할 때 없어진 보조 함수 대신 공동 작업본과 같은 설정과 모델 기준을 읽는다(`824b80b88`).

- `e2e-http/pass-progress.spec.ts › 남은 조건과 예상값을 서버의 수 그대로 보이고, 조건을 채우면 남은 조건을 말하지 않는다`
- `e2e-http/pass-progress.spec.ts › 불량 부품이 모자라면 예상 시점을 자료 부족으로 표시한다`
- `e2e-http/apply.spec.ts › 영역 분할: LabelMe를 올려 마스크를 고치고, 다른 곳에서 바뀌면 충돌을 알리며, 학습·결과·새 사진 판정·폴더 검사까지 걷는다`
- `e2e-http/first-day.spec.ts › 불량 위치를 찾지 못한 모델은 결과와 현황 어디에서도 폴더 검사를 권하지 않는다`
- `e2e-http/operation-after-changes.spec.ts › 삭제·두 사람 확인·모델 지정 뒤에도 운영 현황과 운영 추이가 무엇을 센 수인지 말한다`
- `e2e-http/operation-samples.spec.ts › 운영 현황에서 이미 뽑힌 표본의 묶음 수와 고정 기한을 확인하고 미확인 상태를 구분한다`

### 새 공동 작업본을 반영한 직후

- mvr에서 평가 파일과 합격 보류, 경계 이름표 세 파일은 68 통과, 13 실패였다. 진행 화면이 기록을 만들어 준다고 가정한 평가 파일 검사였다. 앱 정리 플러그인을 빼고 이 파일을 실행해 47 통과, 같은 13 실패였다. 앞선 병합본에서 60 통과, 설명 기능에서 59 통과했고 두 공동 작업본에는 해당 파일이 없다. 학습 작업자가 끝을 기록하도록 바꾸고 진행 화면은 파일 기록을 만들지 않는지 따로 검사했다.

- `backend/tests/test_evaluation_files_2026_12_25.py::test_the_first_look_at_a_finished_training_notes_its_files[classification]`
- `backend/tests/test_evaluation_files_2026_12_25.py::test_the_first_look_at_a_finished_training_notes_its_files[anomaly]`
- `backend/tests/test_evaluation_files_2026_12_25.py::test_an_evaluation_of_the_earlier_engine_rests_on_the_record_of_its_training[during]`
- `backend/tests/test_evaluation_files_2026_12_25.py::test_an_evaluation_added_later_is_no_change_and_is_noted_from_then_on`
- `backend/tests/test_evaluation_files_2026_12_25.py::test_other_files_in_the_folder_are_a_change`
- `backend/tests/test_evaluation_files_2026_12_25.py::test_an_evaluation_of_the_earlier_engine_rests_on_the_record_of_its_training[None]`
- `backend/tests/test_evaluation_files_2026_12_25.py::test_the_first_look_at_a_finished_training_notes_its_files[detection]`
- `backend/tests/test_evaluation_files_2026_12_25.py::test_the_first_look_at_a_finished_training_notes_its_files[segmentation]`
- `backend/tests/test_evaluation_files_2026_12_25.py::test_an_evaluation_names_its_own_files_even_when_they_changed_before_the_first_look[anomaly]`
- `backend/tests/test_evaluation_files_2026_12_25.py::test_an_evaluation_names_its_own_files_even_when_they_changed_before_the_first_look[classification]`
- `backend/tests/test_evaluation_files_2026_12_25.py::test_an_evaluation_of_the_earlier_engine_rests_on_the_record_of_its_training[before]`
- `backend/tests/test_evaluation_files_2026_12_25.py::test_an_evaluation_names_its_own_files_even_when_they_changed_before_the_first_look[segmentation]`
- `backend/tests/test_evaluation_files_2026_12_25.py::test_an_evaluation_names_its_own_files_even_when_they_changed_before_the_first_look[detection]`

- mvr에서 `bbf812860`으로 후보, 시간 초과와 평가 파일을 함께 실행해 87 통과, 1 실패였다. 새 검사 `backend/tests/test_evaluation_files_2026_12_25.py::test_training_publishes_all_evidence_without_a_progress_or_results_page`가 간이 학습에서도 제품용 검증 점수 파일을 기대했다. 앱 정리 제외 시에도 같은 한 건이 실패했다. 임시 대조 검사 `backend/tests/test_mg_smoke.py::test_smoke_produces_validation_scores`는 이전 공동 작업본과 설명 기능에서 각각 1 실패, `backend/tests/test_mg_unobserved.py::test_training_publishes_all_evidence_without_a_progress_or_results_page`는 새 공동 작업본에서 1 실패였다. 세 경우 모두 간이 학습은 그 파일을 만들지 않았다. `8b5c75c0c`에서 제품용 엔진으로 검증 점수와 확인 기록을 대조했다. 이전 엔진도 별도로 평가 파일과 사진 방향을 확인했다. 제품용 엔진이 없는 환경에서만 전자의 검사가 빠진다. 개발 서버에서 두 경우 모두 통과했다.

- 라인 전용 환경이 없어 개발 서버에서 연동 스크립트를 실행하지 못했다. `0fd11aaf1`에서 전용 실행 mvg 52219781548은 1,158 통과, 74 건너뜀, 실패 0이었다.

### 마지막 확인 중 두 파일의 수정

- mvr에서 모의 화면 8개 파일은 처음 96 통과, 1 실패였다. `e2e/adopt.spec.ts › 실험용 패치 모델 › 결과: 실험용이라고 말하고, 자동 합격을 보류하며, 새 사진에서 후보와 점수 분포를 끄고 켠다`가 표에서 재검을 읽었을 때 0건이었다. 기존 공동 작업본과 설명 기능, 새 공동 작업본과 첫 병합본에서 각각 1건 통과했다. 화면과 검사를 바꾸지 않고 같은 8개 파일을 다시 실행해 97건 모두 통과했다. 처음에 왜 재검을 읽지 못했는지는 확인하지 못했다.
- mvg 52224673183에서 새 공동 작업본을 반영한 서버 검사 48개 파일은 1,784 통과, 5 실패, 예상 실패 20, 건너뜀 8이었다. 아래 다섯 건을 mvr에서 라인 재요청 한 건과 함께 대조했다.

- `backend/tests/test_no_page_compares_photos_2026_12_25.py::test_a_model_is_not_designated_on_a_photo_that_is_another_one[detection]`
- `backend/tests/test_no_page_compares_photos_2026_12_25.py::test_a_model_is_not_designated_on_a_photo_that_is_another_one[segmentation]`
- `backend/tests/test_no_page_compares_photos_2026_12_25.py::test_a_lost_evaluation_is_not_made_from_a_photo_that_is_another_one[detection]`
- `backend/tests/test_no_page_compares_photos_2026_12_25.py::test_a_lost_evaluation_is_not_made_from_a_photo_that_is_another_one[segmentation]`
- `backend/tests/test_crosscheck_linehard_2026_12_22.py::test_deadline_before_headers[first]`

- 기존 공동 작업본은 4 통과, 예상 실패 2였다. 설명 기능에는 라인 두 건만 있어 모두 예상 실패였다. 첫 병합본은 4 실패, 예상 실패 2였다. 새 공동 작업본은 4 통과, 첫 요청의 예상 밖 통과가 엄격한 표시 때문에 1 실패, 재요청이 예상 실패 1이었다. 병합 후 앱 정리 제외 시 5 실패, 예상 실패 1이었다.
- `e72579663`에서 시간 초과 첫 요청은 반드시 통과하도록 바꿨다. 재요청은 첫 판정을 보존하고 재검을 따로 기록하므로 첫 판정까지 바뀌어야 한다는 기존 검사는 예상 실패로 남겼다. 실제 응답의 재검과 원본 식별은 별도 검사에서 모두 확인했다. `count-marks.py`는 같은 재요청 표시를 매개변수와 그 안의 `marks=`에서 두 번 세어 6에서 7로 늘었다. 실제로는 두 건에 적용되던 표시가 한 건으로 줄었다.
- `5a5ca5d0a`에서 사진을 바꿨다 되돌려 지정하는 두 검사에만 사진 속 붉은 결함을 찾는 모의 검출과 분할을 적용했다. 전에는 아무것도 찾지 못해 원본으로 되돌려도 해당 모델을 지정할 수 없었다. 사진이 다를 때 거절하는 조건과 원본을 돌려놓았을 때 지정에 성공해야 한다는 조건을 모두 유지했다.

## 실행 범위

설명 기능의 검사와 병합 중 충돌한 검사 파일을 먼저 넣었다. 함수, 기록 필드, 사유, 주소, 화면 문구를 검색해 해당하는 파일을 더했다. 이름은 각 폴더 아래의 파일이다. 웹 단위 검사는 전체를 실행했다. 서버 전체 검사는 공동 작업본에 모아 실행하므로 여기서는 실행하지 않았다.

### 첫 병합 뒤 제출한 파일

<details>
<summary>mvg pytest · backend/tests · 681개</summary>

```text
test_a_good_role_without_its_label_ends_2026_12_26.py test_a_lost_evaluation_starts_one_job_2026_12_25.py
test_a_name_that_looks_like_the_good_label_2026_12_26.py test_a_page_shows_one_moment_2026_12_25.py
test_a_project_is_repaired_before_its_first_request_2026_12_26.py test_a_report_is_one_moment_2026_12_25.py
test_a_stop_is_said_where_people_look_2026_12_25.py test_acceleration.py test_acceptance_admission.py
test_acceptance_backup.py test_acceptance_clock.py test_acceptance_conflicts.py test_acceptance_disk_faults.py
test_acceptance_gpu_loss.py test_acceptance_input.py test_acceptance_inspection_policy.py
test_acceptance_kill_backup.py test_acceptance_kill_exclude.py test_acceptance_kill_import.py
test_acceptance_kill_label.py test_acceptance_kill_operation.py test_acceptance_kill_restore.py
test_acceptance_kill_training.py test_acceptance_line_burst.py test_acceptance_load.py
test_acceptance_object_ids.py test_acceptance_route_matrix.py test_acceptance_service_sandbox.py
test_acceptance_worker_exit.py test_access_review.py test_alert_mail.py test_allowed_folders.py
test_annotation_format_class_identity.py test_annotation_recovery.py test_annotation_save_transactions.py
test_annotation_source_encoding.py test_anomalib_catalogue.py test_anomaly.py
test_anomaly_evaluation_evidence.py test_anomaly_fit_cancellation.py test_anomaly_flagged.py
test_anomaly_flat_name_layout.py test_anomaly_folder_case.py test_anomaly_offline_reconstruction.py
test_anomaly_owned_evidence_output.py test_anomaly_pixel_handoff.py test_anomaly_session_reuse.py
test_answer_of_the_model_2026_12_25.py test_api_endpoints.py test_api_v2.py test_api_v2_audit_contract.py
test_api_v2_detection.py test_api_v2_home_operations.py test_api_v2_label_drafts.py
test_api_v2_label_exchange.py test_api_v2_lifecycle.py test_api_v2_patchcore.py test_api_v2_prelabel.py
test_api_v2_report_cover.py test_api_v2_reports.py test_api_v2_segmentation.py test_api_v2_smartlabel.py
test_api_v2_upload_controls.py test_archive_labelset_fingerprints.py test_archive_nested_scopes.py
test_assistant_access_changes.py test_assistant_approval_delivery.py test_assistant_collection_pages.py
test_assistant_commit.py test_assistant_comparison_preview.py test_assistant_data_boundary.py
test_assistant_decision_preview.py test_assistant_local_provider.py test_assistant_operation_preview.py
test_assistant_photo_edits.py test_assistant_prelabel_preview.py test_assistant_product_journeys.py
test_assistant_project_changes.py test_assistant_project_removal.py test_assistant_reading_preview.py
test_assistant_registered_labels.py test_assistant_replies.py test_assistant_settings_preview.py
test_assistant_subscription.py test_assistant_subscription_sandbox.py test_assistant_tool_disclosure.py
test_assistant_transcript_preview.py test_assistant_trends.py test_assistant_write_values.py
test_audit_class_overrides.py test_audit_data_changes.py test_audit_data_input.py
test_audit_flow_score_parity.py test_audit_training_setup.py test_automatic_training.py
test_automatic_training_restart.py test_automation_catalog.py test_automl_trainer.py
test_backend_lifespan_cleanup.py test_backup_holds_what_it_lists_2026_12_25.py
test_backup_restore_review_2026_12_22.py test_beginner_errors_korean.py
test_beginner_metadata_export_errors.py test_binary_export_resources.py test_browser_reopen.py
test_calibration_evidence.py test_camera_preview_upgrade.py test_candidate_before_its_answer.py
test_carried_decisions.py test_class_board_2026_12_24.py test_class_rename.py test_class_semantics.py
test_classification.py test_classification_summary_parity.py test_compare_readings.py
test_comparison_compute_target.py test_comparison_durable_jobs.py test_comparison_fixture_input_contract.py
test_comparison_metric_export.py test_compute_label_review.py test_copy_folder_mark_2026_12_24.py
test_copy_folders_follow_2026_12_23.py test_copy_notices_are_told_2026_12_25.py
test_copy_retention_2026_12_22.py test_core_cohort_recipes.py test_core_execution_recipes.py
test_count_of_both_sides_2026_12_25.py test_cross_task_comparison.py
test_crosscheck_admin_copy_folders_2026_12_23.py test_crosscheck_allowed_folders_2026_12_20.py
test_crosscheck_allowed_folders_round3_2026_12_22.py test_crosscheck_astra_fix_2026_12_20.py
test_crosscheck_deploy_2026_12_22.py test_crosscheck_drift_2026_12_20.py
test_crosscheck_evalsheet_2026_12_22.py test_crosscheck_existing_evalsheet_2026_12_22.py
test_crosscheck_existing_linehard_2026_12_22.py test_crosscheck_existing_verdict_2026_12_22.py
test_crosscheck_explain_2026_12_20.py test_crosscheck_explain_round2_2026_12_22.py
test_crosscheck_explain_round3_2026_12_22.py test_crosscheck_firstday_2026_12_22.py test_crosscheck_fixes.py
test_crosscheck_followup_2026_12_19.py test_crosscheck_guard_2026_12_22.py test_crosscheck_join_2026_12_23.py
test_crosscheck_join_3c_2026_12_24.py test_crosscheck_join_recheck_2026_12_23.py
test_crosscheck_join_recheck_2_2026_12_23.py test_crosscheck_join_recheck_3_2026_12_23.py
test_crosscheck_join_recheck_4_2026_12_24.py test_crosscheck_join_recheck_5_2026_12_24.py
test_crosscheck_join_recheck_6_2026_12_24.py test_crosscheck_labelask_2026_12_22.py
test_crosscheck_line_round_2026_12_23.py test_crosscheck_line_server_2026_12_22.py
test_crosscheck_linehard_2026_12_22.py test_crosscheck_lineorig_2026_12_22.py
test_crosscheck_lineorig_round2_2026_12_22.py test_crosscheck_linetime_2026_12_22.py
test_crosscheck_linetime_round2_2026_12_22.py test_crosscheck_mutation_2026_12_17.py test_crosscheck_paths.py
test_crosscheck_perf_2026_12_20.py test_crosscheck_perf_round2_2026_12_22.py
test_crosscheck_perf_round3_2026_12_22.py test_crosscheck_perf_round4_2026_12_23.py
test_crosscheck_perf_round5_2026_12_23.py test_crosscheck_regionalign_2026_12_22.py
test_crosscheck_regionalign_round2_2026_12_22.py test_crosscheck_resultcounts_2026_12_22.py
test_crosscheck_review_guard_2026_12_20.py test_crosscheck_security_2026_12_17.py test_crosscheck_verdict.py
test_crosscheck_verdict_round5_2026_12_22.py test_crosscheck_verdict_round6_2026_12_22.py
test_crosscheck_verdict_second_2026_12_19.py test_damaged_history_loses_no_reject_2026_12_26.py
test_damaged_results_pages_2026_12_25.py test_data_workbench_readonly_storage.py test_dataset_fingerprint.py
test_dataset_import_source_authority.py test_dataset_loaders.py test_dataset_metadata_api.py
test_dataset_source_status.py test_dataset_usage.py test_dataset_versions.py test_day_one_calibration.py
test_day_one_routing.py test_decision_summary.py test_deleted_reject_2026_12_23.py test_dense_auto.py
test_dense_recall_first_sorting.py test_dense_training_receipts.py test_designation_reasons_2026_12_25.py
test_desktop_api_auth.py test_detection.py test_detection_class_index.py test_detection_geometry_contract.py
test_detection_operating_threshold.py test_dino_anomaly_runtime_contract.py test_dino_synthetic_anomaly.py
test_dino_synthetic_training_interface.py test_display_zone_2026_12_19.py test_doubted_values_2026_12_26.py
test_draft_adoption_stats.py test_draft_adoption_undo.py test_drift_hold_paths.py test_drift_watch.py
test_e05_conflict_identity_contract.py test_e05_training_binding_contract.py test_e08_restore_recovery.py
test_earlier_forms_2026_12_24.py test_earlier_good_name_by_a_photo_2026_12_26.py
test_earlier_name_of_the_good_label_2026_12_26.py test_earlier_records_2026_12_24.py
test_edge_candidate_2026_12_27.py test_edge_history_2026_12_27.py test_edge_labels_2026_12_27.py
test_edge_rules_2026_12_27.py test_edge_search_2026_12_27.py test_embedded_label_quality.py
test_embedded_oss_packaging.py test_ended_basis_compares_at_once_2026_12_25.py
test_ended_copies_leave_first_2026_12_25.py test_ended_name_of_the_good_label_2026_12_26.py
test_engine_lazy_imports.py test_evaluation_after_a_move_2026_12_25.py test_evaluation_archive_scope.py
test_evaluation_by_the_frozen_photos_2026_12_25.py test_evaluation_calibration_source.py
test_evaluation_class_roles.py test_evaluation_files_2026_12_25.py test_evaluation_integrity.py
test_evaluation_metadata_callsite_scope.py test_evaluation_object_pixel_character.py
test_evaluation_orientation_2026_12_22.py test_evaluation_proves_its_photos_2026_12_25.py
test_evaluation_recovery.py test_evaluation_sheet_basis.py test_evaluation_sheets.py
test_evaluation_source_handoff.py test_evaluation_source_overlay.py test_evaluation_split_selection.py
test_evaluation_training_provenance.py test_every_candidate_sees_the_region_of_its_search_2026_12_25.py
test_every_page_answers_as_the_doors_2026_12_26.py test_every_shared_reason_ends_in_a_round_2026_12_25.py
test_evidence_outlook.py test_explanation_access_2026_12_22.py test_export_calibration_integrity.py
test_extension_dino_finetune.py test_extension_resume_state.py test_extension_training_api.py
test_family_warm_start.py test_field_evidence.py test_field_export_layouts.py test_field_learning_stops.py
test_field_photos_mark_a_whole_search_2026_12_25.py test_field_tally_2026_12_24.py
test_files_leave_as_one_moment_2026_12_25.py test_finished_model.py test_first_opinion_join_2026_12_24.py
test_first_opinion_reader_2026_12_23.py test_first_opinion_unseen_2026_12_22.py
test_fixture_flow_integration.py test_flow_class_evidence.py test_flow_class_save_validation.py
test_flow_comparison_integrity.py test_flow_debug_cache.py test_flow_evaluation_folder_split.py
test_flow_export_release.py test_flow_package.py test_flow_package_raster_parity.py
test_flow_runtime_cancellation.py test_flow_runtime_process.py test_flow_truth_from_labels.py
test_flowchart_aggregate_nodes.py test_flowchart_drafts.py test_flowchart_editable_graph.py
test_flowchart_execution_target.py test_flowchart_flow_contract.py test_flowchart_model_verification.py
test_flowchart_partial_cancel.py test_flowchart_typed_completion.py test_foundation_labeling.py
test_frozen_openvino_discovery.py test_getitune_journey.py
test_good_label_change_waits_for_nobody_2026_12_24.py test_good_label_readers_2026_12_24.py
test_good_label_unread_2026_12_25.py test_good_label_waiting_2026_12_24.py test_grouped_dataset_views.py
test_held_files_2026_12_27.py test_held_out_replay_fallback.py test_history_belongs_together_2026_12_26.py
test_history_entries_2026_12_24.py test_history_entries_b_2026_12_24.py test_history_entries_c_2026_12_24.py
test_history_entries_d_2026_12_24.py test_history_entries_line_2026_12_24.py test_hold_reasons_across_paths.py
test_home_retrain.py test_industrial_adapters.py test_input_preparation.py test_inspection_carry.py
test_inspection_execution_choice.py test_inspection_history.py test_inspection_region.py
test_inspection_runs.py test_inspection_shutdown_2026_12_26.py test_inspection_throughput_equivalence.py
test_intake_lineage.py test_interrupted_copies_2026_12_23.py test_isolated_worker_imports.py
test_iteration_switches.py test_join_admin_2026_12_26.py test_join_copy_folders_2026_12_23.py
test_join_fixes_2026_12_23.py test_join_labels_2026_12_26.py test_join_repaired_copies_2026_12_24.py
test_join_secondlabel_2026_12_26.py test_kept_line_photos.py test_label_candidate_api.py
test_label_format_audit_2026_12_19.py test_label_names_2026_12_25.py test_label_quality.py
test_label_quality_immutable_basis.py test_label_requests.py test_label_suggestions.py
test_label_twins_2026_12_25.py test_labeling_loop_composition.py test_labeling_workflow_features.py
test_labelset_blank_name_boundary.py test_last_question_before_a_copy_2026_12_25.py
test_later_results_2026_12_25.py test_ledger_follows_2026_12_23.py test_legacy_decision_projection.py
test_legacy_model_inputs.py test_line_answers_2026_12_22.py test_line_capture_2026_12_22.py
test_line_capture_evidence.py test_line_commissioning.py test_line_confirmation_join_2026_12_24.py
test_line_dispute_2026_12_24.py test_line_first_reject_2026_12_22.py test_line_inference.py
test_line_join_2026_12_23.py test_line_originals.py test_line_originals_ledger.py
test_line_pass_not_released_2026_12_22.py test_line_pass_stop_2026_12_22.py
test_line_photo_needs_a_look_2026_12_25.py test_line_photo_parts.py
test_line_photos_and_first_opinions_2026_12_25.py test_line_prerequisites_2026_12_22.py test_line_replay.py
test_line_resend_c5_c10_2026_12_22.py test_line_timing.py test_line_unjudgeable_photo_2026_12_22.py
test_listed_use.py test_local_host_launcher.py test_local_host_linked_sources.py
test_local_host_remote_assistant.py test_local_host_routes.py test_local_host_selection_identity.py
test_local_host_staging.py test_local_location_recovery.py test_local_project_assets.py
test_local_training_process.py test_local_web_backup_restore.py test_local_web_cli.py
test_local_web_projects.py test_lost_ledger_2026_12_27.py test_m12_e2e_integration.py test_m1_pipeline.py
test_many_photos_are_compared_in_a_job_2026_12_25.py test_map_content_2026_12_23.py test_mask_exchange.py
test_masked_frozen_photos_2026_12_25.py test_may_inspect_2026_12_25.py test_member_allowances.py
test_missed_count_surfaces.py test_missed_evidence.py test_misses_before_good_label_2026_12_24.py
test_mixed_comparison_truth.py test_model_binding_2026_12_22.py test_model_bundle_2026_12_22.py
test_model_comparisons.py test_model_deployments.py test_model_files_and_the_pass_folder_2026_12_25.py
test_model_files_at_a_start_2026_12_23.py test_model_files_unreadable_2026_12_27.py
test_model_fingerprint_2026_12_22.py test_model_identity_after_a_move_2026_12_24.py
test_model_lifecycle_evidence.py test_model_use.py test_model_without_the_good_class_2026_12_26.py
test_multiclass_label_inference.py test_names_of_deleted_labels_2026_12_25.py test_new_user_access.py
test_no_page_compares_photos_2026_12_25.py test_no_project_waits_for_another_2026_12_25.py
test_no_read_adds_a_file_to_a_designated_model_2026_12_25.py test_no_training_fetches_a_file.py
test_normal_label_revision.py test_normal_label_upgrade.py test_notice_fields_2026_12_23.py
test_notice_follow_2026_12_23.py test_numeric_preparation.py test_ocr_family.py test_offline_license_wheels.py
test_older_anomaly_inputs_after_a_move_2026_12_24.py test_older_file_loses_no_reject_2026_12_25.py
test_older_inspection_file_2026_12_25.py test_one_checked_reading_2026_12_25.py
test_one_project_stops_no_start_2026_12_23.py test_one_record_stops_no_map_2026_12_23.py
test_only_the_learned_good_class_passes_2026_12_26.py test_open_request_2026_12_24.py
test_open_totals_2026_12_23.py test_openvino_runtime.py test_operating_model.py test_operations_criterion.py
test_operations_stage2.py test_opinions_2026_12_22.py test_owned_comparison_fixture_snapshot.py
test_packaged_license_texts.py test_papers_first_page_2026_12_24.py test_parent_selector_summary.py
test_pass_copy_place_2026_12_22.py test_pass_copy_publications_2026_12_22.py test_pass_progress.py
test_patch_classification.py test_patchcore_policy.py test_per_verdict_copy_files_2026_12_23.py
test_photo_check_2026_12_22.py test_photo_hold_gap_2026_12_22.py test_photo_input_safety.py
test_photo_pixels.py test_photo_tiles.py test_polish_safety.py test_precision_cohort_contract.py
test_pretrained_backbone_adapters.py test_product_data_api.py test_product_data_workbench.py
test_product_delivery.py test_product_training_workflow.py test_progress_estimate.py
test_project_activation_race.py test_project_annotation_isolation.py test_project_archive.py
test_project_creation_rule.py test_project_decision_access.py test_project_labelsets.py
test_project_migration.py test_project_roles.py test_project_update_registration.py test_project_workspace.py
test_provenance.py test_python_compatibility.py test_qa_regressions.py test_quality_default_classifier.py
test_quality_real_data.py test_quality_review_share.py test_queue_in_parts_2026_12_25.py
test_reason_of_the_photo.py test_recheck_reasons_2026_12_23.py test_record_recovery_2026_12_23.py
test_records_keep_what_judged_2026_12_25.py test_region_drafts_single.py test_region_hidden.py
test_region_segmentation_copy_2026_12_25.py test_registered_folder_intake.py
test_reject_taken_back_stays_so_2026_12_26.py test_rejected_picture_elsewhere_2026_12_25.py
test_release_delivery.py test_release_gate.py test_released_folder_copies_2026_12_22.py
test_replaced_copy_2026_12_25.py test_report_flow_contract.py test_repro_review_ops_backup_key_marker.py
test_restore_ends_carried_passes_2026_12_23.py test_result_agreement_2026_12_25.py test_result_input_sizes.py
test_review_astra_walk_2026_12_19.py test_review_claims.py test_review_claude_allowed_folders_2026_12_22.py
test_review_claude_explain_2026_12_22.py test_review_claude_guard_2026_12_22.py
test_review_claude_perf_2026_12_22.py test_review_confirm_binding_2026_12_19.py test_review_counts.py
test_review_firstuser_2026_12_19.py test_review_gemini_recheck_guidance_2026_12_22.py
test_review_guard_carry_2026_12_22.py test_review_pace_2026_12_20.py test_review_paint.py
test_review_realdata_fixes_2026_12_18.py test_review_security_fixes_2026_12_17.py
test_review_security_second_2026_12_19.py test_review_upgrade.py test_review_verdict_fixes_2026_12_18.py
test_review_verdict_fourth_2026_12_19.py test_review_verdict_fourth_fixes_2026_12_20.py
test_review_verdict_third_2026_12_19.py test_rollback_set_aside_2026_12_22.py test_round6_cut_2026_12_23.py
test_runtime_budget.py test_runtime_deadline_tree.py test_runtime_precision_approval.py
test_runtime_workspace_retention.py test_same_name_2026_12_25.py test_same_photos_same_split_2026_12_27.py
test_sample_project.py test_search_after_a_failed_candidate.py test_search_the_server_chooses.py
test_search_workload_rank.py test_second_check_draw_2026_12_22.py test_second_label_2026_12_24.py
test_second_label_answers_2026_12_24.py test_second_opinion_in_review_2026_12_23.py
test_second_person_and_older_file_2026_12_26.py test_second_reject_holds_2026_12_25.py
test_secondcheck_undo_2026_12_24.py test_seen_values_2026_12_24.py test_segmentation_mask_folder_classes.py
test_segmentation_timing_session.py test_select_tests.py test_selected_core_cohort_task.py
test_selected_flow_preflight.py test_server_care_2026_12_22.py test_server_setup.py test_service_e02.py
test_service_e03.py test_service_e04.py test_service_e05.py test_service_e07.py test_service_file_identity.py
test_service_image_path_alias.py test_service_integrity.py test_service_joint_augmentation.py
test_service_legacy_impact.py test_service_release_eligibility.py test_service_s0_06.py test_service_s1_01.py
test_service_s1_02.py test_service_s1_03.py test_service_s1_04.py test_service_s1_05.py test_service_s1_06.py
test_service_s1_07.py test_service_s1_08.py test_service_s1_09.py test_service_s1_10.py
test_service_s1_10_types.py test_service_s2_01.py test_service_s2_05_no_branch.py test_service_s2_07.py
test_service_s3_01.py test_service_s3_01_corrupt_gallery.py test_service_s3_01_import_api.py
test_service_s3_01_import_job.py test_service_s3_01_index.py test_service_s3_06.py test_service_s3_07.py
test_service_s3_08_extensions.py test_service_s4_05_calibration.py test_service_s5_09.py test_service_s6_01.py
test_service_s6_07.py test_service_s6_10.py test_service_s6_11.py test_service_score_contract.py
test_service_text_encoding.py test_settled_agreement_2026_12_23.py test_sf_train_device.py
test_sf_train_measured.py test_sf_train_waiting.py test_shared_accounts.py test_shared_security_review.py
test_shared_web_review.py test_shown_photo_2026_12_22.py test_single_photo_door_2026_12_25.py
test_smallest_defect_2026_12_24.py test_source_ci_model_lanes.py test_source_coco_relative_paths.py
test_source_mask_annotations.py test_split_seed_order.py test_split_training_contract.py test_sqlite_wal.py
test_start_folders_2026_12_24.py test_stateless_graph_2026_12_23.py test_stored_misses_2026_12_24.py
test_stored_values_2026_12_26.py test_team_account_security.py test_team_addresses.py test_team_assistant.py
test_team_contents_names_2026_12_23.py test_team_data.py test_team_data_api.py test_team_model_workflow.py
test_team_operational_storage.py test_team_relocation.py test_team_restore_decisions.py
test_team_restore_photos.py test_team_restore_receipts.py test_team_server.py test_team_sso.py
test_team_sso_attacks.py test_test_store_isolation.py test_today_model_action.py
test_trainer_native_anomaly_payload.py test_training_after_a_move_2026_12_25.py
test_training_cancel_before_launch.py test_training_center_recovery.py test_training_completion_publication.py
test_training_engine.py test_training_failure_wording.py test_training_from_nothing.py
test_training_inventory_parity.py test_training_memory_2026_12_27.py test_training_receipt_recovery.py
test_training_review_regressions.py test_training_rounds.py test_training_rounds_engine.py
test_training_state_in_project_list.py test_unclear_answers_hold_2026_12_25.py
test_undo_recorded_as_disagreement.py test_unmatched_records_2026_12_23.py
test_unmatched_withheld_2026_12_25.py test_unproven_side_values_2026_12_22.py
test_unreadable_action_2026_12_25.py test_unreadable_evidence_2026_12_23.py
test_unreadable_files_2026_12_24.py test_unreadable_results_2026_12_25.py test_unsupported_good_2026_12_24.py
test_upgrade_authorization.py test_upright_everywhere_2026_12_22.py test_v2_drift.py test_v2_enhancement.py
test_v2_evaluation_charts.py test_v2_explanations.py test_v2_field_learning.py test_v2_hardening_contract.py
test_v2_label_import_matching.py test_v2_label_io_round_trip.py test_v2_label_queue.py test_v2_model_kinds.py
test_v2_model_manifests.py test_v2_model_timing.py test_v2_operation_trends.py test_v2_oriented.py
test_v2_photo_organize.py test_v2_queue_reservations.py test_v2_synthetic_defects.py
test_v2_training_curves.py test_v2_training_failures.py test_v2_training_options.py
test_verdict_enumeration.py test_verdict_legacy_upgrade.py test_verdict_merge_2026_12_22.py
test_verdict_round5_fixes_2026_12_22.py test_verdict_settlement_2026_12_20.py
test_version_metadata_registration.py test_waiting_inspection_says_so_2026_12_25.py
test_waiting_pass_outputs_2026_12_22.py test_waiting_passes_have_a_place_2026_12_25.py test_warm_start.py
test_watch_intake.py test_watch_replaced_photos.py test_watch_rule_2026_12_23.py
test_weak_model_no_pass_2026_12_25.py test_whole_flow_approval.py test_whole_flow_evaluation.py
test_whole_flow_runtime_review.py test_workflow_impact.py test_workflow_impact_connection_lifetime.py
test_workflow_lifecycle.py test_zero_escape_exporter.py test_zero_escape_label_semantics.py
```

</details>

<details>
<summary>mvg pytest · integrations/tests · 15개</summary>

```text
test_client.py test_commission_timing.py test_crosscheck_line_2026_12_20.py test_install.py
test_mqtt_output.py test_no_pass.py test_no_photo_lost.py test_received_result.py test_replay.py
test_review_claude_line_2026_12_22.py test_review_commission_2026_12_19.py test_review_mqtt_code_2026_12_19.py
test_server_reasons.py test_soak.py test_spool_hold.py
```

</details>

<details>
<summary>mvr 공개 실행 제외 파일 · backend/tests · 15개</summary>

```text
test_crosscheck_assistant_door_2026_12_25_names.py test_crosscheck_good_label_seams_2026_12_26.py
test_crosscheck_integration_repairs_2026_12_27.py test_crosscheck_rounds_sixth_2026_12_26.py
test_review_security_third_2026_12_22.py test_review_security_third_c_au_manual_a_2026_12_23.py
test_review_security_third_c_au_manual_a_mounted_2026_12_23.py
test_review_security_third_c_fx_verdictout_1_2026_12_23.py
test_review_security_third_ft_adminops_1_2026_12_22.py test_review_security_third_fx_linehard_1_2026_12_22.py
test_review_security_third_fx_verdictout_1_2026_12_22.py test_review_security_third_rc_explain_1_2026_12_22.py
test_review_security_third_rc_guard_1_2026_12_22.py test_review_security_third_rc_line_1_2026_12_22.py
test_review_security_third_rc_perf_1_2026_12_22.py
```

</details>

<details>
<summary>mvr 모의 화면 · web/e2e · 94개</summary>

```text
admin-frame.spec.ts admin-setup.spec.ts adopt.spec.ts alert-mail.spec.ts apply.spec.ts assist.spec.ts
assistant-local.spec.ts assistant-start.spec.ts calibration.spec.ts clock-independence.spec.ts
contracts-capture.spec.ts contracts.spec.ts contracts3-capture.spec.ts contracts3.spec.ts
copy-folder-hold.spec.ts crosscheck-explain-2026-12-20.spec.ts crosscheck-review-guard.spec.ts
crosscheck-verdict-second.spec.ts data-ux.spec.ts design-capture.spec.ts designated-uncompared.spec.ts
drift-watch.spec.ts editor-input.spec.ts editor-layout.spec.ts enhancement.spec.ts evaluation-charts.spec.ts
evidence-capture.spec.ts evidence.spec.ts exchange.spec.ts explanation.spec.ts field-evidence-capture.spec.ts
field-evidence.spec.ts field.spec.ts folder-choice.spec.ts help-report.spec.ts install-guidance.spec.ts
label-drafts.spec.ts label-quality.spec.ts line.spec.ts lost-connection.spec.ts low-window.spec.ts
manual-capture-assistant.spec.ts manual-capture-calibration.spec.ts manual-capture-organize.spec.ts
manual-capture-region.spec.ts manual-capture.spec.ts model-names.spec.ts narrow.spec.ts
operation-notices.spec.ts operation.spec.ts organize.spec.ts oriented.spec.ts photo-work.spec.ts
prelabel.spec.ts project-access.spec.ts project-header.spec.ts reading-draft.spec.ts reading.spec.ts
region-lost.spec.ts region.spec.ts result-decision.spec.ts result-fixes.spec.ts result-notices.spec.ts
review-claude-guard.spec.ts review-dwell.spec.ts review-photo.spec.ts review-state.spec.ts
review-steady.spec.ts review-volume.spec.ts round2-capture.spec.ts round2-measure.spec.ts routing.spec.ts
run-page.spec.ts same-place.spec.ts sb-notice.spec.ts sb-region.spec.ts sb-start.spec.ts second-check.spec.ts
sf-admin.spec.ts smoke.spec.ts stage-pages.spec.ts stage.spec.ts stopped-inspection.spec.ts synthetic.spec.ts
toast-bars.spec.ts today.spec.ts train.spec.ts training-curves.spec.ts training-failure-wording.spec.ts
training-state.spec.ts trends.spec.ts undo-keys.spec.ts viewer.spec.ts work-layout.spec.ts
```

</details>

<details>
<summary>mvr 팀 서버 · web/e2e-team · 40개</summary>

```text
accounts.spec.ts admin-setup.spec.ts allowed-folders.spec.ts class-board.spec.ts crosscheck-guard.spec.ts
first-guide.spec.ts good-label.spec.ts help.spec.ts label-claim.spec.ts label-confirmation.spec.ts
label-correction.spec.ts label-quality.spec.ts line-resume.spec.ts line-review.spec.ts manual-capture.spec.ts
open-totals.spec.ts photo-work.spec.ts recheck-reasons.spec.ts rehearsal.spec.ts reopen.spec.ts
review-claude-guard.spec.ts review-waiting.spec.ts roles.spec.ts second-check-switch.spec.ts
second-check-undo.spec.ts second-check.spec.ts second-label-answers.spec.ts second-label-marks.spec.ts
second-label.spec.ts server-care.spec.ts sf-admin.spec.ts shared-test.spec.ts signin.spec.ts sso.spec.ts
stage-settle.spec.ts start-join.spec.ts team-start.spec.ts team.spec.ts undo-keys.spec.ts waiting-pass.spec.ts
```

</details>

<details>
<summary>mvg 실제 API · web/e2e-http · 106개</summary>

```text
acceleration.spec.ts admin-recovery.spec.ts admin-setup.spec.ts alert-mail.spec.ts allowed-folders.spec.ts
apply.spec.ts assist-orders.spec.ts assist.spec.ts backup-status.spec.ts calibration.spec.ts
class-board.spec.ts contracts.spec.ts criterion-change.spec.ts criterion-restriction.spec.ts
crosscheck-drift.spec.ts data-readiness.spec.ts designate-field-comparison.spec.ts downloads.spec.ts
editor-history.spec.ts enhancement.spec.ts evaluation-charts.spec.ts evaluation-figures.spec.ts
evaluation-sheet.spec.ts exchange.spec.ts explanation.spec.ts field.spec.ts first-day.spec.ts folders.spec.ts
good-label-unread.spec.ts input-upgrade.spec.ts journey.spec.ts label-box-arrival.spec.ts
label-confirm.spec.ts label-confirmation.spec.ts label-drafts-capture.spec.ts label-drafts.spec.ts
label-io.spec.ts label-quality.spec.ts label-timing.spec.ts label-tools.spec.ts lifecycle.spec.ts
line-example.spec.ts line-keys.spec.ts line-originals.spec.ts line-review.spec.ts line.spec.ts
missed-counts.spec.ts model-description.spec.ts model-selection.spec.ts named-result.spec.ts ocr.spec.ts
operation-after-changes.spec.ts operation-reentry.spec.ts operation-review-order.spec.ts
operation-samples.spec.ts operation-unprocessed.spec.ts operation.spec.ts operations-retry.spec.ts
organize.spec.ts oriented.spec.ts pass-progress.spec.ts patch.spec.ts photo-import-checks.spec.ts
photo-work.spec.ts prelabel.spec.ts progress-time.spec.ts proposal-boxes.spec.ts queue-recovery.spec.ts
reading-draft.spec.ts reading.spec.ts region.spec.ts reject-stop.spec.ts report-cover.spec.ts
result-correction.spec.ts result-fixes.spec.ts result-line.spec.ts result-model-use.spec.ts
review-pace.spec.ts review-photo.spec.ts review-state.spec.ts routing.spec.ts sb-training.spec.ts
score-histogram.spec.ts setting-criteria.spec.ts sf-admin.spec.ts sf-train.spec.ts shared-test.spec.ts
stage-pages.spec.ts start-folders.spec.ts start-rows.spec.ts status-reads.spec.ts storage-admin.spec.ts
synthetic.spec.ts today-aggregate.spec.ts today-single.spec.ts training-curves.spec.ts training-facts.spec.ts
training-failure.spec.ts training-retry.spec.ts training-rounds.spec.ts training-sample.spec.ts
training.spec.ts trends.spec.ts viewer.spec.ts watch-markers.spec.ts work-layout.spec.ts
```

</details>

### 마지막 확인에 쓴 파일

<details>
<summary>mvg pytest · 48개</summary>

```text
test_answer_of_the_model_2026_12_25.py test_api_v2.py test_candidate_before_its_answer.py
test_carried_decisions.py test_count_of_both_sides_2026_12_25.py test_crosscheck_held_2026_12_28.py
test_crosscheck_line_server_2026_12_22.py test_crosscheck_linehard_2026_12_22.py
test_crosscheck_linetime_2026_12_22.py test_crosscheck_paths.py test_designation_reasons_2026_12_25.py
test_drift_hold_paths.py test_edge_labels_2026_12_27.py test_evaluation_files_2026_12_25.py
test_evaluation_orientation_2026_12_22.py test_evidence_outlook.py test_explanation_access_2026_12_22.py
test_field_tally_2026_12_24.py test_history_entries_2026_12_24.py test_line_answers_2026_12_22.py
test_line_capture_2026_12_22.py test_line_capture_evidence.py test_line_first_reject_2026_12_22.py
test_line_inference.py test_line_join_2026_12_23.py test_line_originals_ledger.py
test_line_pass_not_released_2026_12_22.py test_line_pass_stop_2026_12_22.py test_line_timing.py
test_many_photos_are_compared_in_a_job_2026_12_25.py test_no_page_compares_photos_2026_12_25.py
test_operating_model.py test_progress_estimate.py test_python_compatibility.py test_region_hidden.py
test_service_text_encoding.py test_shared_web_review.py test_training_state_in_project_list.py
test_unproven_side_values_2026_12_22.py test_v2_evaluation_charts.py test_v2_explanations.py
test_v2_model_kinds.py test_v2_model_manifests.py test_v2_training_failures.py
test_verdict_round5_fixes_2026_12_22.py test_weak_model_no_pass_2026_12_25.py test_api_v2_home_operations.py
test_home_retrain.py
```

</details>

<details>
<summary>mvr 서버 · 9개</summary>

```text
test_evaluation_files_2026_12_25.py test_crosscheck_held_2026_12_28.py test_edge_labels_2026_12_27.py
test_candidate_before_its_answer.py test_v2_training_failures.py
test_many_photos_are_compared_in_a_job_2026_12_25.py test_v2_model_kinds.py test_line_inference.py
test_line_answers_2026_12_22.py
```

</details>

<details>
<summary>mvr 실제 API · 10개</summary>

```text
apply.spec.ts first-day.spec.ts operation-after-changes.spec.ts operation-samples.spec.ts
pass-progress.spec.ts evaluation-figures.spec.ts result-fixes.spec.ts named-result.spec.ts
result-model-use.spec.ts explanation.spec.ts
```

</details>

<details>
<summary>mvr 팀 서버 · 4개</summary>

```text
recheck-reasons.spec.ts second-check.spec.ts review-waiting.spec.ts second-check-undo.spec.ts
```

</details>

<details>
<summary>mvr 모의 화면 · 8개</summary>

```text
review-steady.spec.ts explanation.spec.ts crosscheck-explain-2026-12-20.spec.ts operation-notices.spec.ts
exchange.spec.ts adopt.spec.ts project-access.spec.ts result-fixes.spec.ts
```

</details>
