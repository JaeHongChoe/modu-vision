# 폴더 감시 접수 교차 검증 · 2026-12-30
**승인 보류.** 확인한 사진이 유실 집계에서 빠지고, 재시작 중 새 사본이 삭제될 수 있습니다. MAJOR 9건, MEDIUM 5건, MINOR 1건입니다.
검토 기준 `f2572c36f39e159a4efc64e14400e321a67415e6`. 기존 동작과 이번 변경을 함께 검토했습니다. 위치는 별도 표기 없으면 `backend/api/v2/`, 사례는 새 시험 파일의 `test_` 뒤 이름입니다.

| 번호 | 심각도 | 위치 | 입력 | 실제 | 필요한 동작 | 재현 |
|---|---|---|---|---|---|---|
| Z1 | MAJOR | watch.py:291–296,1069–1096 | 기본 방식, 완성 BMP 두 장을 각각 관찰. 같은 파일·크기, 수정 시각 차 1초. 다음 확인은 1초 또는 10초 뒤, 안정 시간 5초 | 두 번째만 남고 본 수 1, 유실 0 | 앞 사진을 확보하거나 교체 가능성을 유실로 남겨야 함 | same_size_in_place_overwrite |
| Z2 | MAJOR | inspection.py:489–492, watch_looks.py:41, watch.py:392–406 | 재시작 정리가 보존 목록을 읽고 디렉터리를 열기 전 새 스레드가 사본을 확정, 카메라는 원본 제거 | 정리가 새 사본을 삭제, 대기열에서 읽지 못해 교체 오류로 재검 | 이미 확보한 사진을 원래 바이트로 검사해야 함 | new_look_during_cleanup |
| Z3 | MAJOR | watch.py:842,1090,1106, watch_progress.py:119 | 첫 확인 직후 시계 1시간 후퇴, 301초 경과 | 기한이 미래에 남아 미확보 1, 지연 거짓 | 안정 시간 뒤 확보하고 지연을 알려야 함 | clock_back_after_observation |
| Z4 | MEDIUM | watch_journal.py:117–123, watch.py:200–211, inspection.py:2662,2776–2780 | 접수 조회 뒤 검사 조회 전 미확보 한 장이 이관됨 | 본 수 1, 미확보 1, 미판정 1로 대기 2. 첫 조회 뒤 새로 발견·이관되면 본 수 0에 미판정 1 | 같은 시점 한 장만 집계 | read_straddles_admission |
| Z5 | MAJOR | watch.py:1008–1016, watch_journal.py:117–120, watch_progress.py:119 | 완료 표시로 사본 확보 뒤 표시만 회수하고 301초 유지 | 미판정 1인데 가장 오래 기다린 시각 없음, 지연 거짓, 큐 0. 완료 표시 대기도 1 | 이미 확보한 사진의 대기 시간을 유지하거나 접수 전으로 구분해야 함 | withdrawn_marker |
| Z6 | MEDIUM | watch.py:861–864,1131–1135, watch_progress.py:71–75 | 안정화 중 파일명만 한 번 변경 | 본 수는 1로 돌아오지만 속도 계산은 +1 두 번만 반영 | 접수 속도도 한 장에 해당해야 함 | rename_rate |
| Z7 | MAJOR | inspection.py:1399–1429,1634, decision_records.py:657–659, watch.py:604–605 | A 이관 직후 서버 검사 파일을 B로 교체, A 다시 게시 | A 해시로 중복을 거르면서 B 바이트를 추론하고 장부에 B 해시 기록. A는 판정되지 않음 | 추론 전 확보 해시를 확인하고 불일치 시 오류로 격리 | inspection_file_replaced |
| Z8 | MEDIUM | watch.py:583–594,609, inspection.py:2337 | 검사 파일 쓰기 중 다른 연결로 일시 정지와 같은 쓰기 예약 | 사진 전체를 쓸 때까지 검사 DB 쓰기 예약 불가 | 느린 쓰기 동안 제어가 기다리지 않아야 함 | run_writer_during_copy |
| Z9 | MAJOR | watch.py:1077–1091, watch_progress.py:119 | 기본 방식, 같은 파일이 4초마다 커짐, 304초 경과, 입력 중단 기준 1시간 | 한 장을 계속 미확보로 세지만 처음 확인 시각이 매번 현재로 바뀌어 알림 없음 | 안정화 기한과 최초 확인 시각을 분리해야 함 | growing_age |
| Z10 | MINOR | operations_status.py:1011, docs/rebuild/api-v2.md:801 | 지연 뒤 다음 사진 나이가 정확히 150초 | 활성 표시 삭제, 다시 300초 넘으면 또 보냄 | 150초 미만에서만 해제 | half_is_not_below |
| Z11 | MAJOR | decision_records.py:3219–3237, operations_status.py:1003–1013 | 지연 기준 300초, 입력 중단 1시간. 299초와 304초에 점검, 302초에 판정 | 두 차례 모두 알림 후보 0, 초과 이력 없음 | 초과 시점에 기록하거나 점검 사이 초과도 알려야 함 | between_checks |
| Z12 | MEDIUM | watch_looks.py:58–69,165–167, inspection.py:507–510,2354–2361 | 추론 중 폴더 교체 오류를 보조 스레드가 보관. 추론이 끝나기 전 일시 정지·원복·재개 | 실행 스레드가 정지 구간을 못 보고 과거 오류를 다시 던져 중지됨 | 복구된 폴더를 한 번 재개하면 계속 검사해야 함 | pause_repair_resume_during_prediction |
| Z13 | MAJOR | web/src/screens/operation/WatchDelay.tsx:76–89,248–252,267, web/src/screens/inspection/WatchPanel.tsx:112 | 중지 감시에 미확보 1, 다른 감시는 대기 0 | 운영 감시 진행 합계에서 제외되어 ‘기다리는 사진 없음’. 중지된 검사 진행도 숨김, 관리 패널은 — | 중지 감시의 마지막 대기를 구별해 표시해야 함 | stopped_progress_filter (API와 소스 조건 대조) |
| Z14 | MEDIUM | scripts/acceptance/watch_rehearsal.py:53–58,78–88,146 | 원래 해시로 snapshots 행은 남았으나 검사 파일을 잃어 processingError 재검 | secured 1, judged 1, lost 0, neither 0, 중복 판정 0. 성공 조건 충족 | 실제 판정과 처리 오류를 분리하고 추론 바이트·장부까지 대조 | rehearsal_processing_error |
| Z15 | MAJOR | watch.py:299–309,392–406,868–883, inspection.py:492 | 사본이 온전히 쓰였으나 큐 삽입 직전 중단, 그 사이 원본 제거 | 재시작 정리가 유일한 사본 삭제. 다음 확인에서 삭제 유실 1, 판정 0 | 복구할 수 있도록 사본과 접수 행을 미리 연결해야 함 | restart_before_queue_insert |

## A. 유실과 중복
폴더 확인 → arrivals 확정 → 사본 작성 → 대기열과 done 동시 확정 → 검사 파일과 arrival 키 확정 → 대기열 삭제 순입니다. 사본만 쓰고 중단하면 원본에 의존합니다. 검사 파일만 남은 번호는 건너뜁니다(watch.py:546–562). 키가 있으면 다시 넘기지 않습니다(432–435). 판정 전 중단은 재추론할 수 있고 결과와 장부를 확정하면 대기에서 빠집니다(inspection.py:502–503,1628–1641). 동일 바이트 두 장은 검사 한 장과 중복 한 장입니다.

새 사례는 양쪽 DB를 닫고 다시 열어 첫 확인, 확보, 이관 삭제 직전·직후를 검사합니다. 검사 사본을 일부 쓴 뒤 공간 부족을 주입하고 원본 없이 재개하는 경우와 합성 BMP 3,000장의 대기열·실제 사본 해시 집합도 비교합니다. 안정 시간 내 추가 기록과 완전 교체는 구분할 수 없는 경우가 있습니다. Z1은 두 사진을 각각 관찰했고 파일 번호가 그대로인 경우입니다. 수정 시각 차만 비교하므로 다음 확인이 안정 시간보다 늦어도 두 수정 시각이 가까우면 구별하지 못합니다. 기본 방식에서 쓰는 중이라고 가정하는 기존 한계입니다(watch.py:760–766, docs/manual/administrator.md:473). 이름 바꾸기 방식도 최종 파일을 제자리에서 다시 쓰면 하드 링크가 같은 바이트를 가리키므로 장비 쪽 약속이 필요합니다(같은 매뉴얼 464행). 단순 이름 변경은 파일 번호로 상쇄하며 원본 삭제와 다른 파일로 교체는 유실로 남깁니다.

개발 서버에서 합성 3,000장의 발송·대기열·실제 사본 해시 집합은 재시작 뒤에도 일치했습니다. 모의 추론 뒤 장부 기록 직후 커밋 전에 DB 사용 중 오류를 주면 같은 사진을 두 번 추론했고, 커밋 직후에 주면 한 번 추론했습니다. 두 경우 모두 서로 다른 사진 두 장에 최종 장부 두 행만 남았습니다. 강제 종료와 달리 예외가 롤백을 거쳤습니다.

## B. 집계
이미 대기열에 있던 키는 이관 뒤에도 한 번만 셉니다. 미확보 행에는 같은 보호가 없습니다(Z4). 반대로 유실은 장부에 옮기기 전에도 lost에 포함되어 replacedPhotos.count보다 먼저 오릅니다. queueLength는 대기열의 미기록 유실까지 포함하고 회수된 표시를 제외합니다. 지연 카드의 대기는 unsecured + unjudged입니다. 속도는 메모리에서 30초 후부터 최장 5분을 봅니다.

## C. 병렬 접수와 판정
원본을 다른 파일로 교체해도 확정된 독립 사본은 유지됩니다. 대기열 사본을 바꾸면 해시 불일치로 재검합니다. 검사 파일은 쓰고 커밋한 뒤 읽습니다. 그 후의 교체는 Z7입니다. 입력 폴더가 아닌 서버 내부의 번호 파일 손상을 가정한 시험입니다. 실제 합격 출하는 확인하지 않았습니다.

목록 잠금은 폴더 확인과 사본 작성 중 유지하고 이관 전에 풉니다(watch_looks.py:139–148, watch.py:782–789). 이관은 큐를 메모리에 읽고 검사 DB에 쓰며 장부를 조회하고 중복이면 함께 기록한 뒤 커밋하고 접수 행을 지웁니다. 판정은 프로젝트·드리프트 제어 뒤 장부를 연결해 두 DB에 쓰기 예약합니다(decision_records.py:527–530,567–572). 장부를 읽으면서 검사 파일을 기다리는 역순은 찾지 못했습니다. Z8은 쓰기 경합입니다. 정지 요청도 전역 잠금을 잡은 채 검사 DB를 기다립니다.

## D. 지연 알림
실행 중인 감시의 최초 확인 시각과 서버 현재 시각을 비교합니다. 300초 초과가 기본이며 실제 파일 기록 시각이나 마지막 판정부터 세지 않습니다. 긴 정지 뒤 새로 발견한 사진은 0초에서 시작합니다. 정지 전 대기는 재개 때 정지 시간까지 더합니다. 일시 정지는 두 입력 알림을 끄고 오류 중지는 input_stopped로 알립니다. 하위 폴더 순회 누락은 watch_incomplete, 검사 DB 자체를 못 읽으면 해당 감시를 알림 점검에서 빼고 기존 활성 표시는 유지합니다(operations_status.py:553–561,982–984,1157–1163).

수신처가 없으면 화면에만 나옵니다. 입력 중단 기준도 기본 300초이므로 Z5·Z9·Z11처럼 지연 알림이 빠져도 다른 입력이 없으면 별도의 중단 알림이 올 수 있습니다. 입력 중단 기준을 더 길게 설정하거나 다른 사진을 계속 받으면 그 보호도 없습니다. 전송 거절은 채널별 재시도 대상입니다(10회, 시간 단위 재시도, 자동 7일 창, decision_records.py:48–53,3187–3201, alert_mail.py:94–112). 활성 중 채널별 한 번이며, 해제는 내부 기록 삭제로 끝나고 복구 통지는 없습니다. 일시 정지도 활성 표시를 지우므로 재개 후 다시 알릴 수 있습니다. 웹훅은 종류·시각·프로젝트·입력 유형과 ID·모델 ID·가장 오래된 시각·대기·유실·기준·고정 문구입니다. 메일은 프로젝트명과 등록한 폴더 별칭도 보입니다. 실제 경로나 사진명 필드는 없습니다(notice_body.py:44, alert_mail.py:91,248–262).

## E. 중지와 복구
3870f340c2는 새 스레드를 시작하기 전 오류와 정지 여부를 동기화합니다. 중지 화면 조회가 만든 새 작업자는 잘못된 폴더를 확인하지 않습니다. 이미 추론 중인 작업자는 다음 회차에 정지 상태를 직접 봐야 이전 오류를 지웁니다. Z12는 그 사이에 정지와 재개를 모두 마친 경우입니다.

## F. 화면
실행·일시 정지는 응답의 두 대기 수를 더하고, 지연은 서버의 behind로 결정합니다. 속도 미측정, 유실 수와 재촬영, 최근 유실 이름, 지연 중 분리 보관을 안내합니다. Z5에서는 미판정 1과 가장 오래 기다린 사진 ‘없음’이 함께 표시됩니다. Z13은 감시 진행 카드에 한정합니다. 다른 미처리 검사 목록은 queueLength를 사용할 수 있습니다. 오류 중지 시 사유와 재개 안내는 남습니다.

열람자는 진행과 기준, 변경 권한 안내를 보고 검사 링크와 상세를 열 수 있습니다. 기준 저장과 감시 조작은 manage 조건으로 숨깁니다(WatchDelay.tsx:165–212, OperationOverview.tsx:678–779, RunView.tsx:327,343–345,488–504). 서버도 기준 저장 시 역할을 확인합니다(operations_status.py:720–725). 지정된 네 브라우저 명세를 읽었습니다. 실제 지연, 일부 응답 대체, 표시 대기, 503 재조회, 팀원의 기준 변경 거부를 다루며 중지와 실행의 대기 합계는 확인하지 않습니다.

## G. 예행과 기존 시험
발송은 해시별 마지막 시각, 확보는 대기열 또는 snapshots에 해시가 처음 보인 시각입니다. 발송한 해시의 결과 행 두 개는 judgedTwice가 잡지만 같은 행 재추론, 장부만 중복, 다른 해시의 추가 행은 잡지 못합니다. 동일 바이트 발송은 사전에서 합쳐집니다. 이 예행 생성기는 일련번호를 픽셀에 넣습니다. lost는 replacedPhotos.count만 복사하며 누락과 유실은 개별 대응 없이 뺍니다. 유실을 명시해도 neither와 judgedTwice가 0이면 종료 코드는 0입니다. 보고된 800장의 실제 유실이나 중복을 단정할 근거는 없습니다.

작성자 시험 `test_watch_intake_2026_12_30.py`와 대조했습니다. 176–230행은 이름 교체·더 짧은 덮어쓰기·느린 쓰기·이름 변경 총계만 확인해 Z1·Z6·Z9를 놓칩니다. 231–267행은 재시작과 이관 후 삭제 실패를 다루지만 Z2의 정리 경합, Z15의 큐 삽입 전 중단과 Z7의 검사 파일 교체는 없습니다. 115–175행의 합계 검사는 Z4에 우연히 실패할 수 있고 Z8의 쓰기 중 정지 경합을 만들지 않습니다. 282–322행은 정지 중 한 회차 이상 기다려 Z12를 놓칩니다. 349–429행은 정상 시계, 299·301·500·200초와 빈 큐를 보며 Z3·Z5·Z10·Z11을 강제하지 않습니다. Z13 화면 필터와 Z14 예행 계산은 대상 밖입니다.

## 검증 범위와 한계
개발 서버 mvr에서 `ea4f2168f7`의 `backend/tests/test_crosscheck_watchintake_2026_12_30.py` 전체를 단일 프로세스로 실행했습니다(시작 부하 32.96). 통과 10, 엄격한 예상 실패 17(Z1과 Z4 각 두 경우), 실패·건너뜀·예상 밖 통과 0입니다. 첫 호출은 python 명령이 없어 pytest 시작 전에 끝났고 프로젝트가 지정한 인터프리터로 실행했습니다.

같은 코드에서 작성자의 `backend/tests/test_watch_intake_2026_12_30.py`도 mvr로 따로 실행했습니다(시작 부하 31.73). 통과 17, 실패·예상 실패·건너뜀 0입니다. 두 pytest 프로세스는 차례로 정상 종료했습니다. 별도로 시작한 서버·리스너는 없으며 작업 폴더와 임시 폴더를 사용하는 잔여 프로세스가 없음을 확인하고 `mvr --drop`으로 정리했습니다.

실제 전원 차단, 파일시스템 강제 고갈, NAS 시간 정밀도, 전체 장비와 실제 모델, 3,000장 전량 추론 및 소요 시간, 20분 예행, 외부 전송 및 실제 수신 거부, 브라우저 렌더링과 전체 백엔드 묶음은 실행하지 않았습니다. 화면은 코드와 명세를 대조했습니다.

## 사본 관련 수정 세 건의 우선 재검토 · b58b1d8c6e

검토한 변경은 `b58b1d8c6e^1..b58b1d8c6e`(작성자 `2495082030`)입니다. 기존 세 재현 조건과 그 옆의 예외를 구분했습니다. 나머지 번호와 접수 전체의 승인은 이번 판단에서 제외했습니다.

- **Z15, 기존 조건 해소.** 기본 방식에서 완성된 사본을 쓰고 큐에 넣기 전에 중단한 경우를 승인합니다. 이제 사본 이름과 해시를 먼저 확정하고 다음 확인 또는 종료 처리에서 복구합니다(watch.py:306–355,627,942,970–978). 최초 확인 자체를 잃는 Z21과 이전 버전 사본 Z19는 남습니다.
- **Z2, 기존 조건 해소.** 시작 정리와 새 큐 확정이 겹쳐도 이름이 등록된 사본을 보존하는 수정은 승인합니다. 먼저 목록을 만들고 접수 DB를 쓰기 예약한 뒤 세 곳의 이름과 검사 결과의 보존 파일을 확인합니다(watch.py:445–460). 정리 전반은 Z16·Z17·Z19 때문에 승인하지 않습니다.
- **Z7, 기존 조건 해소.** 해시가 있는 검사 파일을 추론 직전 바꾸면 교체본은 추론과 장부에서 제외되고 나중에 다시 들어온 원래 바이트는 검사됩니다. 이 조건은 승인합니다. 해시 부재, 판정 뒤 열람, 격리 실패, 한 번에 이관한 중복까지 포함한 보장은 Z22–Z25 때문에 승인하지 않습니다.

### 중단 지점과 다음 시작

1. 파일을 발견한 시점과 첫 DB 확정 사이에 원본마저 사라지면 복구할 행이 없습니다. 특히 완료 표시는 원본 전체를 읽은 뒤에야 첫 기록을 시도합니다. 이름 바꾸기는 링크 시도 전에 기록합니다(watch_intake.py:65–87).
2. `keeping`만 있고 사본이 없거나 일부만 쓰였으면 정상 사본으로 사용하지 않습니다. 기본 방식에서 원본이 남으면 다시 확보하고 없으면 `removed_before_inspection` 재검 한 건, 유실 한 장입니다. 열지 못하는 오류는 즉시 삭제로 단정하지 않습니다. 완전한 사본이면 원본이 없어도 기본 방식은 큐로, 다른 방식은 안정화 대기로 돌립니다. DB를 다시 열어 원본 유무와 0바이트 작성 전·일부 작성 후 네 조합을 확인합니다.
3. 큐 확정부터 검사 DB 확정 전까지는 큐에 사본이 남습니다. 번호 파일 쓰기 직후 중단하면 번호 파일 하나가 행 없이 남을 수 있습니다. 기존 번호를 건너뛰고 큐에서 다시 이관하여 검사 한 건이 됩니다(watch.py:648–660,686–694). 검사 DB 확정 뒤 큐 삭제 전에는 같은 키로 재이관을 막습니다. 다만 재검 결과가 사본을 보존하라고 한 경우도 지웁니다(Z17).
4. 번호 파일은 추론과 감시 종료 모두 snapshots.digest와 대조합니다(inspection.py:502–503,1017–1042,1403,1636–1647). 파일이 없거나 달라 격리되면 `secured_copy_changed` 재검과 유실로 기록하고 중복 검색에서 해당 해시를 뺍니다. 추론이 읽은 메모리 바이트로 판정을 기록합니다. 커밋 전 재시도는 재추론할 수 있지만 정상 커밋 뒤에는 대기에서 빠집니다.

### 업데이트와 복원

- 기존 `intake.sqlite`의 arrivals에 nullable keeping과 인덱스를 추가합니다. 이전 대기 행과 큐는 기존 `.spool` 위치 그대로 사용합니다. 더 오래된 단일 DB는 watch_journal.py:48–73에서 공통 열을 복사합니다. 이전 버전이 이름을 확정하지 못한 사본은 자동 연결되지 않습니다. 원본 없이 삭제될 수 있어 업데이트 전 확인이 필요합니다.
- SHA-256은 기본 방식의 안정화 확인 및 직접 복사 때 원본 바이트에서 구합니다(watch_intake.py:85,109). 하드 링크는 첫 확인에 해시가 없고 장치·파일 번호·크기·수정 시각으로 확인한 뒤 읽을 때 구합니다(watch.py:358–379). 복원·이동 시 다시 승인한 입력 폴더의 번호를 갱신해도 대기 중인 링크의 번호는 그대로입니다(inspection.py:2296–2318,2353–2357). 해시가 있는 독립 사본은 파일 번호가 바뀌어도 읽습니다. 검사 사진 조회는 별도의 현재 내용 확인을 사용합니다(Z23).

### 새로 확인한 경계

각 행의 마지막 항목은 같은 시험 파일 안의 `test_` 뒤 이름입니다. Z19·Z20은 제품 내부 저장소에 이미 있던 파일에 한정됩니다.

| 번호 | 심각도 | 영향 대상 | 위치 | 입력과 실제 결과 | 필요한 동작 | 재현 |
|---|---|---|---|---|---|---|
| Z16 | MAJOR | 재시작 직후 완료 표시·이름 바꾸기 방식으로 전송하는 장비 | watch_intake.py:65–91, watch.py:459–460 | 보조 스레드가 폴더를 만들고 첫 행을 쓰기 전에 시작 정리가 빈 폴더를 제거. 복사 또는 링크 실패 후 원본 제거 시 유실 | 진행 중인 저장 위치 보존 또는 즉시 다시 만들고 확보 | cleanup_between_mkdir_and_note |
| Z17 | MAJOR | 일시적인 읽기 장애 뒤 보존 사본을 열어야 하는 검사자 | watch.py:409–413,524–526,536–538 | 읽기 실패 60초 뒤 keptFile 결과 확정 직후 중단. 시작 정리는 보존하지만 큐 재처리가 유일한 사본을 삭제 | 결과에 명시한 사본 유지 | replay_kept_file_after_commit |
| Z18 | MAJOR | 이름 바꾸기 방식에서 확보 직후 데이터를 복원·이동한 곳 | watch.py:363–364,1019–1026,1219–1225 | 원본이 떠난 뒤 같은 바이트의 링크 사본을 새 파일 번호로 복사하면 바뀐 파일로 보고 삭제. 다음 확인에서 유실 | 확인 불가 시 수동 대조용 사본 보존 | move_pending_rename_to_new_inode |
| Z19 | MAJOR | 직전 버전 중단 뒤 업데이트하거나 사본 폴더에 파일을 둔 관리자 | watch.py:445–458 | 이전 버전의 큐 삽입 전 완성 사본과 제품이 쓰지 않은 일반 파일도 참조가 없으면 삭제 | 소유·회수 여부를 확인할 수 없는 파일은 보존 | unclaimed_file_on_upgrade |
| Z20 | MEDIUM | 기존 격리 자료를 보관하는 관리자 | watch.py:492–494 | 번호.changed가 있으면 다음 격리로 덮어씀 | 기존 파일을 보존하는 이름 사용 | prior_quarantine_survives |
| Z21 | MAJOR | 완료 표시 방식에서 읽기 직후 원본이 떠나는 장비 | watch_intake.py:81–87, watch.py:1182–1198 | 전체 읽기와 해시 계산이 끝난 직후 첫 기록 전 중단. 원본까지 제거하면 본 수·유실 모두 0 | 표시 확인 후 원본 읽기 전 접수 기록 | stop_after_read_before_marker_copy_note |
| Z22 | MAJOR | 복원·손상 등으로 대기 행의 해시가 비어 있는 감시 | inspection.py:502–503,1403, watch.py:489–495 | 대기 행 해시를 NULL로 만들고 번호 파일 교체 시 교체본 추론 | 감시의 검증 근거가 없으면 판정 보류 | unverified_pending_watch_photo |
| Z23 | MEDIUM | 판정 뒤 검사 사진을 다시 여는 사람 | inspection.py:3821–3828, image_cache.py:37–51 | 판정 뒤 파일 교체. 이전 해시를 지정하면 409지만 일반 이미지 요청은 같은 번호로 새 사진을 반환 | 원판정과 사진 불일치 표시 또는 거절 | display_after_replacement |
| Z24 | MAJOR | 손상 사본을 격리할 수 없는 저장 장치의 운영자 | watch.py:492–494, inspection.py:1452–1459,1636, decision_records.py:683–688 | 격리 이동 실패 시 일반 처리 오류. 교체 사진 해시를 장부에 남기고 원본 재전송을 중복으로 제외 | 이동 결과와 무관하게 불일치와 유실을 기록하고 원본 재검 허용 | cannot_move_bad_copy |
| Z25 | MAJOR | 같은 사진을 두 번 전송해 한 번에 이관하는 장비 | watch.py:602–603,702–703, inspection.py:558–576,1636–1637 | 첫 번호 파일이 손상됐는데 두 번째 정상 사본을 먼저 중복으로 삭제. 이후 첫 사진도 유실 처리되어 추론 0회 | 유효한 원본 확인까지 두 번째 사본 보존 | two_pending_copies_before_first_digest_check |

### 회귀 검출력

`6acfb436d5..b58b1d8c6e`에서 기존 교차 시험 파일의 차이는 Z2·Z7·Z15의 xfail 표시 세 줄 삭제뿐이었습니다. 사례의 입력과 단언은 모두 그대로입니다. 개발 서버 mvr에서 작업 사본의 watch.py·watch_intake.py·inspection.py만 첫 부모 `3b9deb924a` 내용으로 임시 교체하고 다음 세 사례만 함께 돌렸습니다(시작 부하 22.78). 통과 0, 건너뜀 0, 의도한 실패 3입니다. 직후 세 모듈을 원복하고 Git 차이가 없음을 확인했습니다.

- `backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_new_look_during_cleanup`에서 확보 해시 대신 NULL이 남았습니다.
- `backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_inspection_file_replaced`에서 교체본 추론 한 번, 원본 재발송 건너뜀이 남았습니다.
- `backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_restart_before_queue_insert`에서 확보 해시 대신 NULL이 남았습니다.

작성자 중단 시험은 중단 뒤 arrivals에 남은 행 수를 분모로 삼으므로 Z21은 행 자체가 없는 0 대 0으로 통과합니다. 재시작 정리 후 남은 파일만 비교하므로 재시작 자체가 지운 사본도 구별하지 못합니다. 작성자의 교체 시험은 첫 유실을 확인한 뒤에 두 번째 사진을 보내므로 Z25와 순서가 다릅니다.

### 이번 검증의 범위와 실행 결과

- 새 버전에서 사본을 쓰기 직전에 멈추면 첫 행이 이미 있습니다. 그보다 앞서 멈춰도 원본과 표시가 남으면 다시 찾을 수 있습니다. 사본만 있고 그 이름을 아는 행이 없으면 정리는 파일 내용을 대조하지 않습니다. Z19의 구버전 예에서는 앞서 관찰한 원본이 사라져 `removed_before_inspection`이 남지만, 관찰 행조차 없는 파일에는 유실 사유도 남지 않습니다. 카메라 폴더에서 원본을 제거한 주체는 시험의 송신자입니다. Z19·Z20의 삭제와 덮어쓰기는 검사 저장소 안에서 일어납니다.
- 복원은 team_restore.py:512–522에서 실행 중인 작업을 중단 처리합니다. 재개 시 폴더를 재확인한 뒤에도 검사 파일과 해시를 대조하는 경로는 같습니다. 같은 바이트를 새 파일 번호로 복사한 뒤 DB를 다시 열어 이관 전 독립 사본과 링크의 차이를 확인했습니다. Z22는 대기 중인 해시가 없어진 경우를 인위적으로 만들었습니다. 정상 업데이트가 해시를 지운다는 근거는 없습니다. Z23은 내용 해시를 지정하지 않은 조회에 한정됩니다.
- 개발 서버 mvr에서 수정본으로 교차 시험 파일 전체를 실행했습니다(시작 1분 부하 23.60). 기존 세 사례를 포함해 21건 통과, 엄격한 예상 실패 26건입니다. 기존 미결 14건에 Z16–Z25의 12건이 더해졌습니다. 새로 추가한 나머지 8건은 통과했습니다. 작성자 파일 `backend/tests/test_watch_intake_2026_12_30.py`는 21건 통과(시작 부하 기록 미확보), `backend/tests/test_watch_intake.py`는 41건 통과(22.52)입니다.
- 같은 mvr에서 `backend/tests/test_opened_server.py` 4건(23.40), `backend/tests/test_service_text_encoding.py` 5건(19.08), `backend/tests/test_release_gate.py` 59건(18.43)이 통과했습니다. 괄호는 시작 1분 부하입니다. **수정본 여섯 파일 합계는 통과 151건, 엄격한 예상 실패 26건, 실패·건너뜀·예상 밖 통과 각 0건**입니다. 앞의 수정 제거 시험 3건은 별도입니다.
- 수정 제거 시험과 여섯 파일을 각각 단일 pytest로 차례대로 실행했습니다. 일곱 프로세스가 모두 종료됐으며 테스트 서버를 포함해 작업·임시 폴더에서 남은 프로세스가 없음을 확인하고 `mvr --drop`으로 정리했습니다. 실제 전원 차단, 운영 데이터의 백업·복원과 장치 간 이동, 실제 카메라·모델, 브라우저, 전체 백엔드 묶음은 실행하지 않았습니다. 전체 접수 판단과 다른 수정의 재검토는 다음 차례입니다.

## 두 번째 검토
**승인 보류.** A 사진을 보고 합격을 확정한 뒤 파일을 B로 바꾸면 감시 중 복사와 종료 후 내보내기 모두 B를 합격 폴더에 넣습니다. 올리기·일회 폴더 검사도 같은 결과입니다.
기준은 `bff34a1aed`입니다. 원 사례 Z1–Z25는 종결합니다. 다른 입력에서 MAJOR 9건, MEDIUM 8건을 확인했습니다.

### 원래 사례와 단언

아래 시험은 `backend/tests/test_crosscheck_watchintake_2026_12_30.py`의 `test_` 뒤 이름입니다. 기존 예상 실패 표시를 뗀 같은 파일로 개발 서버 mvr에서 수정 전 `a7eee0911d`(시작 1분 부하 29.06, `-p no:mv_free_apps`)은 21 통과·26 실패, 수정 후 `bff34a1aed`(21.64)은 47 통과였습니다. 두 경우 건너뜀 0입니다. Z2·7·15는 전자에도 수정이 들어 있어 위의 `3b9deb924a` 실패와 `b58b1d8c6e` 통과를 대조했습니다.

| 번호 | 기존 조건 | 사례 |
|---|---|---|
| Z1 | 종결 | same_size_in_place_overwrite[1], [10] |
| Z2 | 종결 | new_look_during_cleanup |
| Z3 | 종결 | clock_back_after_observation |
| Z4 | 종결 | read_straddles_admission[True], [False] |
| Z5 | 종결(계약 변경) | withdrawn_marker |
| Z6 | 종결 | rename_rate |
| Z7 | 종결 | inspection_file_replaced |
| Z8 | 종결 | run_writer_during_copy |
| Z9 | 종결 | growing_age |
| Z10 | 종결 | half_is_not_below |
| Z11 | 종결 | between_checks |
| Z12 | 종결 | pause_repair_resume_during_prediction |
| Z13 | 종결 | stopped_progress_filter[60] (응답과 소스 조건) |
| Z14 | 종결 | rehearsal_processing_error |
| Z15 | 종결 | restart_before_queue_insert |
| Z16 | 종결 | cleanup_between_mkdir_and_note[marker], [rename] |
| Z17 | 종결 | replay_kept_file_after_commit |
| Z18 | 종결 | move_pending_rename_to_new_inode |
| Z19 | 종결 | unclaimed_file_on_upgrade[True], [False] |
| Z20 | 종결 | prior_quarantine_survives |
| Z21 | 종결 | stop_after_read_before_marker_copy_note |
| Z22 | 종결 | unverified_pending_watch_photo |
| Z23 | 종결 | display_after_replacement |
| Z24 | 종결 | cannot_move_bad_copy |
| Z25 | 종결 | two_pending_copies_before_first_digest_check |

- 첫 독자 파일은 Z5 외에 단언을 그대로 두었습니다. Z5는 표시 대기 0, 큐 1, 미판정 1, 지연 참과 최초 시각 10000을 모두 요구합니다. `test_watch_intake.py:131`, `test_watch_replaced_photos.py:168`도 회수 뒤 이미 확보한 한 장의 이관과 표시 복귀 뒤 중복 방지를 확인합니다. 이관만으로 추론 성공까지 증명하지는 않습니다.
- `test_watch_replaced_photos.py:327–346,860–864`는 모르는 파일의 이름과 보관 행, 직접 제거한 뒤 빈 폴더 정리, 교체된 과대 사본의 잔류를 확인합니다. 예전의 무조건 삭제 기대는 폐기했습니다. 종료 처리가 직접 지울 수 있는 사본을 골라 지우는지는 빈 폴더만으로 확인할 수 없습니다.
- `test_watch_rule_2026_12_23.py:293–317`은 **약해졌습니다**. 기본 방식의 누락을 같은 이름의 더 이른 미사용 행 하나로 대신합니다. 꺼낸 행을 다시 쓰지 않는 장점은 있지만, 그때부터 계속 쓰던 동일 사진인지, 전혀 다른 과거 미완성 사진인지 확인하지 않습니다. `of`의 직접 시간 일치는 여전히 전체 목록에서 찾습니다.
- `test_inspection_throughput_equivalence.py:337–350`의 커밋은 12→12→18회로 정확히 제한합니다. 관찰 전후 각 1회씩이며 다른 연결에서 보이는 여섯 행, 순서·시각·해시와 이관당 1회는 유지합니다. 작성자 날짜 파일은 필드·중단 전 읽기·마지막 온전한 사본 검사를 더했습니다.

### 신규 발견

위치는 별도 표시가 없으면 `backend/api/v2/` 아래입니다. 사례는 `backend/tests/test_crosscheck_watchintake_second_2026_12_31.py`의 `test_` 뒤 이름입니다. 복원 시험은 접수와 검사 DB를 서로 다른 시점으로 되돌린 조건과 같은 시점의 재시작을 구분합니다.

| 번호 | 심각도 | 위치 | 입력과 실제 결과 | 필요한 동작 | 사례 |
|---|---|---|---|---|---|
| Z26 | MAJOR | inspection.py:748–770,5083–5094,5145–5150 | 감시에서 A를 보고 합격 확정 후 서버 번호 파일을 B로 바꿈. 실시간과 종료 후 복사 모두 합격 폴더에 B 한 장 | 검증한 A만 내주고 없으면 복사를 거절하고 알려야 함 | only_judged_bytes_in_pass[watch-True], [watch-False] |
| Z27 | MAJOR | inspection.py:475,1420,5083–5094, image_cache.py:59–63 | 올리기·일회 폴더 검사에서 같은 교체. 사진 5종 모두 200, 내보낸 합격 폴더도 B | 판정한 바이트의 해시로 모든 표시·사본을 검증 | batch_views[upload], [folder], only_judged_bytes_in_pass[upload-False], [folder-False] |
| Z28 | MEDIUM | photo_tiles.py:86–99,128–140 | 목록에서 A를 읽고 같은 DB 파일에 B 행을 복원. 번호 파일은 A인데 기억한 A로 통과 | 현재 행 B와 대조해 409 | restore_into_open_database |
| Z29 | MEDIUM | photo_tiles.py:112–117, image_cache.py:59–63 | 이미 판정한 감시의 snapshots 행 삭제 또는 digest만 NULL, 목록 재조회 뒤 번호 파일 교체. 정상 판정이면 대조 없이 새 파일 허용 | 감시 판정의 근거가 없으면 표시 거절 | missing_watch_evidence |
| Z30 | MAJOR | watch_intake.py:59–71,116–128,184–208, watch.py:1508–1513 | BMP 앞뒤 64 KiB만 채우고 가운데를 0으로 둔 채 안정화 시간 경과. 정상 해시로 확보해 추론 입력이 됨 | 완료 신호가 없는 장비의 긴 쓰기 중단을 합격 근거로 삼지 않아야 함 | head_and_tail_with_empty_middle, while_middle_is_still_empty, head_and_tail_completed_before_quiet |
| Z31 | MEDIUM | watch_journal.py:40–45,99–101, watch.py:305–311,374 | 이전 버전 미확보 행을 갱신하고, 접수 조회와 검사 조회 사이에 이관. ticket이 NULL이라 본 수 1에 미확보 1과 미판정 1 | 이관 전 기존 대기 행에도 같은 번호 부여 | upgrade_during_handoff |
| Z32 | MAJOR | watch_journal.py:90–98 | 접수에는 이관 완료, 검사 DB만 이관 전으로 복원. 원본이 떠나면 완료 행을 지워 본 수와 유실 모두 0. 남은 번호 파일도 행과 연결되지 않음 | 사진을 복구하거나 최소한 대조 불가·유실로 남겨야 함 | older_run_without_camera_file |
| Z33 | MAJOR | watch.py:1456,1533–1536 | 기본 방식, 같은 파일을 4초마다 76번 이름 변경. 304초 뒤 미확보 1인데 최초 시각을 계속 새로 써서 지연 거짓 | 이름을 따라 최초 시각을 넘겨야 함 | renamed_each_look |
| Z34 | MAJOR | watch.py:1407–1423,1485 | 완료한 이름에 같은 크기·수정 시각의 다른 BMP. 새 해시를 읽은 직후 중단, 원본 회수. 이전 사진만 본 수에 남고 유실 0 | 대조 전 관찰 기록을 남기고 재시작 때 미확인을 알려야 함 | stop_after_comparison |
| Z35 | MAJOR | watch.py:416–428 | 기본 방식에서 사본을 모두 쓴 직후 원본이 떠나고 쓰기 종료 오류 발생. 유일한 정상 사본을 삭제해 재시작 때 유실 처리 | 이름·해시로 검증해 이어받아야 함 | close_error_with_source_gone |
| Z36 | MEDIUM | watch_journal.py:40–44,132–135 | arrivals에 ticket을 추가한 커밋 뒤 intake.given 추가 전 조회. 없는 열을 읽어 OperationalError | 한 트랜잭션에서 갱신하거나 각 열을 따로 확인 | snapshot_between_migration_commits |
| Z37 | MEDIUM | scripts/acceptance/watch_rehearsal.py:80–81,124–126 | 발송·결과·번호 파일은 일치하지만 장부 파일이 없으면 비교값 None도 성공(0) | 대조 불가는 실패로 처리 | rehearsal_requires_ledger |
| Z38 | MEDIUM | report_tables.py:62–76,1074–1077 | 자동 합격을 불합격으로 정정한 행의 축소 사진 생성기에 교체된 번호 파일 전달. 교체본의 JPEG가 나옴 | 해당 행의 근거를 대조해 축소 사진을 생략하거나 원판정 사진만 표시 | miss_report_thumbnail |
| Z39 | MEDIUM | watch.py:596–598,621–624 | 보관 사본을 꺼내고 빈 .spool까지 제거하면 재시작 뒤에도 보관 1 | 폴더가 없음을 확인하면 남은 수 0 | empty_kept_after_manual_retrieval |
| Z40 | MEDIUM | watch_journal.py:95–101, watch.py:751–756 | 반대로 접수만 큐 삽입 전으로 복원. 검사에 이미 들어간 ticket을 다시 세어 본 수 2, 미판정 1. 다시 넘기지는 않음 | 같은 ticket은 한 번만 집계 | older_intake_before_queue |
| Z41 | MAJOR | watch.py:57–70,1173,1208–1210, watch_progress.py:152–155, inspection.py:1656 | 이관 후 추론이 길어져 보조 스레드만 폴더를 읽을 때 시계가 1시간 후퇴. 301초 뒤에도 미판정 1, 지연 거짓 | 검사 파일에 아직 반영하지 못한 시간도 조회와 알림에 포함 | clock_back_with_worker_in_prediction |
| Z42 | MAJOR | operations_status.py:577–581,1184–1206, inspection.py:1018–1045 | 301초 대기 기록을 남긴 직후 사람이 종료. 304초 점검에서 종료된 감시가 빠져 알림 없음 | 종료된 감시도 전달하지 않은 초과 기록을 한 번 알려야 함 | manual_stop_before_next_notice |

### W1–W8의 판단

- **W1 · 반려(Z26).** 개발 서버의 임시 입력·출력 폴더와 실제 API를 사용했습니다. 모의 추론은 A만 받아 재검을 냈고, 화면용 사진을 열고 사람이 합격으로 확정한 상태를 확인했습니다. 실시간 시험은 출력만 보류했다가 파일 교체 뒤 원래 복사 함수를 실행했습니다. 두 경우 모두 실제 목적지의 바이트가 B였습니다. `copy_file`(inspection.py:4929–4954)이 저장하는 값은 그때 읽은 B의 해시입니다. `live_copies.py:623–642`의 복구용 집합도 현재 파일과 확보 해시를 모두 허용합니다. 재확인하는 판정과 사본의 내용이 일치해야 합니다. 확보본에서 판정한 A를 재현해 내보내고, 게시할 임시 파일의 해시도 해당 판정과 대조해야 합니다. 대조할 수 없으면 합격 게시를 막고 관리자에게 알려야 합니다. 현재 이관 직후 큐 사본을 지우므로 번호 파일까지 바뀌면 별도 정상본이 보장되지 않습니다.
- **W2 · 반려(Z27).** 두 방식 모두 별도의 감시용 확보 해시가 없습니다. 장부의 `photoHash`와 분류 검사의 `evidence.photoContent`(inspection.py:1495–1500)는 있을 수 있습니다. 화면과 판정별 결과 폴더는 이 값으로 보호하지 않습니다. 올리기와 일회 폴더는 실시간 자동 복사 대상이 아니며, 사용자가 요청한 판정별 복사 자체가 사진을 내보내는 경로입니다. Z38은 그 밖의 보고서 축소 사진으로, 생성 함수까지 확인했습니다.
- **W3 · 일부 동의.** `test_ticket_floor_after_restoring_earlier_counter`에서 이관한 번호보다 작은 given은 다시 열 때 올라갑니다. 구버전 미확보 행에 ticket이 없는 Z31과 양쪽 파일의 시점이 다른 Z32·40까지 막지는 않습니다.
- **W4 · 조건부 허용.** 앞으로 뛴 시각을 실제 경과로 보아 일찍 지연을 알립니다. 재검·확인이 늘어나는 쪽입니다. 뒤로 뛸 때 추론이 길어지면 반대로 지연을 놓칩니다(Z41). 추론을 마치면 보정할 수 있지만 그전에는 알리지 않습니다.
- **W5 · 반려(Z42).** 사람이 종료하면 다음 점검에서 빠집니다. 점검 간격은 5초지만 점검 자체가 늦으면 공백이 더 깁니다. 종료 처리 중 미판정 사진을 재검으로 남겨도(inspection.py:1018–1045) 초과 사실을 전달하지 못합니다. 직접 합격을 만들지는 않지만 보류할 대상을 놓칠 수 있습니다.
- **W6 · 반려(Z34).** 원래 이름의 새 내용까지 읽고도 흔적이 없어집니다. 직접 합격 판정은 없지만 부품을 검사·재검에서 모두 놓치는 방향입니다.
- **W7 · 허용.** 불완전한 사본도 확인 대상으로 보존합니다. 검사한 정상본 수와 혼동하지 않아야 합니다. 재검이 늘어나는 방향입니다. 20바이트에서 중단하고 원본이 떠난 시험에서 유실 1, 보관 1, 추론 대기 0이었습니다.
- **W8 · 반려(Z28·29).** 키는 경로·장치·파일 번호·사진 번호입니다. 번호 파일만 바꾸면 목록을 읽은 뒤에도 다섯 곳 모두 409를 답합니다. 검사 DB의 파일 번호가 바뀌면 다시 읽습니다. 같은 파일에 SQLite 백업을 덮으면 다음 목록 조회나 캐시 축출 전까지 옛 해시가 쓰입니다. 실제 판정 행이 정상 사용 중 바뀐다는 증거는 없습니다. 별도로 판정 뒤 해시가 사라지면 새로 읽어도 거절이 보장되지 않습니다.

### 여섯 규칙의 적용 위치

1. **읽기 전 저장**. 새 이름은 `watch.py:1468–1506`에서 최초 행을 저장한 뒤 끝을 읽거나 확보합니다. 교체가 확실하면 앞 사진의 큐와 새 행을 함께 저장합니다. `watch_intake.py:155,174`의 링크·직접 복사와 `watch.py:420–425`의 안정화 후 쓰기도 먼저 이름을 기록합니다. 단, 재사용 이름의 접두부·내용 비교(1361–1364,1418,1444–1450)는 새 기록보다 먼저입니다.
2. **사본 삭제**. `_let_go`는 유일한 결정 지점이 아닙니다. 아래 행 번호는 별도 표시가 없으면 `watch.py`입니다.
   - 호출합니다. 중단된 확보 재처리(465), 이관 확정 뒤 남은 큐 재처리(755), 일반·종료 이관(837), 대기 사본 변경(1295), 링크·복사 시도 뒤 남은 이름과 성장 전 사본(1497,1499)입니다. 531–548행에서 불필요하다고 전달받거나 링크 수가 2 이상이면 삭제합니다. 그 밖에는 보관 행을 남깁니다. 읽을 수 없어 결과에 직접 이름을 남긴 사본(519–523,722–729)은 삭제 대상에서 빠집니다.
   - 호출하지 않습니다. 시작(`inspection.py:492`)과 종료(1069)의 `clean_spool`은 586–626행에서 목록·진행 중 이름·보관 행·결과 이름을 제외하고 32자리 소문자 16진 이름과 해시, `_stands`로 직접 삭제합니다. 파일 이름만으로 작성자가 입증되지는 않습니다. 종료 때만 빈 폴더를 지웁니다. 종료 중 `admit_stopped`(848–870)는 일반 이관과 같은 경로입니다.
   - 직접 삭제합니다. 쓰기 오류(427, `watch_intake.py:177–180`의 원본 속성 일치 시), 파생 파일(795), `receive.discard`(1258–1263)의 표시 복귀 중복·파생 파일·큐 사본 교체·단일 DB 이관(1272,1286,1320,1334)입니다. 링크는 `_unlink`(574–583), 나머지는 `_discard`(526–528)입니다. 번호 파일 쓰기 실패·일시 정지(932,939)는 확정 전 번호만 반납하며 사본 큐는 남습니다. 675–692행의 격리는 이동입니다.
3. **추론과 종료**. `inspection.py:502–503,1420,1653–1658`과 `1018–1043`은 확보 해시로 같은 메모리 바이트를 검증합니다. 차이는 유실, 해시 부재는 확인 불가입니다. 격리 이동 실패도 추론을 허용하지 않습니다. `decision_records.py:735–740`은 이 경우 번호 파일을 다시 해시하지 않습니다. 대기 중 같은 내용은 `watch.py:703–717,810`에서 앞 파일부터 검사합니다.
4. **사진을 내주는 곳**. 일반·겹쳐 보기·모델 입력(`inspection.py:3832–3859`), 큰 보기 정보·기본 그림·조각(`photo_tiles.py:250–255,265–279,287–316`), 화소(`photo_pixels.py:133–141`)는 모두 `image_cache.judged`(55–63)를 거칩니다. 새로 그릴 때 `read_as`가 읽은 바이트를 다시 확인합니다. 크기만 읽는 `_size(path)`는 확인 뒤 경로를 다시 엽니다. 목록·추세의 그림 주소도 일반 이미지로 갑니다. 분류 설명 지도는 원본을 내주지 않고 별도 화소·모델 근거를 봅니다(`explanations.py:388–409,481–492`). 현장 학습 원본은 장부 해시를 대조합니다(`field_learning.py:596–602`). 실시간 판정별 사본·결과 폴더·보고서 축소 사진에는 같은 보호가 없습니다. 결과 CSV(`inspection.py:4662–4665`)에는 사진 파일이 없습니다.
5. **대기**. `watch.py:29–87`은 실제로는 벽시계가 뒤로 간 차이만 접수·검사 파일에서 각각 뺍니다. 재시작 당시 미래인 시각은 현재로 맞춥니다. `watch_progress.py:111–157`은 읽어서 본 초과와 종료 시 기록한 최장 대기를 합칩니다. `operations_status.py:1023–1042,1177–1206`은 끝난 초과도 전송 대상으로 삼고 절반 미만에서 해제합니다. `WatchDelay.tsx:117–128,283–306`은 중지 대기를 포함합니다. 종료된 작업은 `operations_status.py:577–581`에서 빠집니다.
6. **집계와 제어**. `inspection.py:2690–2702`와 `operations_status.py:581–592`는 접수를 먼저 읽고 검사 DB의 한 시점에서 대조합니다. `watch.py:265–315`는 이미 넘어간 번호를 대기에서 빼고 늦게 생긴 번호를 본 수에 더합니다. 1533–1536행은 이름 변경의 속도 중복을 상쇄합니다. 928–941행은 번호 파일을 쓰고 나서 쓰기 예약을 잡습니다. `watch_looks.py:53–65,163–177`과 `watch_journal.py:105–116`은 정지·재개 전 오류를 구분합니다. 예행은 처리 오류·미발송·중복·유실과 장부 차이를 검사합니다(`scripts/acceptance/watch_rehearsal.py:76–126`).

### 쓰는 중인 사진과 갱신

- **Z1과 Z30.** 작성자가 센 294/466은 파일을 쓰는 도중의 관찰 횟수입니다. 판정 건수가 아닙니다. `watch_intake.py:59–71,116–128,184–208`에서 구한 해시는 다음 확인에서 **이전 내용의 유실을 셀 때** 씁니다. 앞뒤를 먼저 쓴 BMP를 안정 시간 안에 채우면 본 수 2, 유실 1, 미판정 1로 과다 집계하고 완성본만 검사에 넘깁니다. 반대로 중간에 안정 시간보다 길게 멈추면 `watch.py:1512–1513`은 길이와 시각이 안정된 중간본을 확보합니다. 실제 모의 추론에도 가운데가 빈 바이트가 들어갑니다. 정상 해시가 있어도 결함이 있는 부분이 아직 기록되지 않았을 수 있습니다. 합격 또는 실제 출하까지 시험하지 않았습니다. 이 장비는 임시 이름에서 완성 뒤 이름을 바꾸거나 완료 표시를 쓰고, 게시 뒤에는 고치지 않아야 합니다(`docs/manual/administrator.md:464,473`).
- **기존 파일.** 단일 검사 DB에서 분리할 때 `watch_journal.py:53–81`은 공통 열을 옮기고 키 없는 큐에는 키를 붙입니다. 분리된 구버전 파일은 열 때 새 열과 보관 표를 더하고 키와 건수를 다시 계산합니다(40–47,84–102). `watch_progress.py:117–140`은 60초를 넘겨 끝난 대기가 생길 때만 검사 파일에 표를 만들고 최장 기록을 유지합니다. 구버전에서 끝난 대기 시간은 소급할 수 없습니다. 구형 열만 둔 표시 방식의 사본과 큐를 각각 원본 없이 열고 다시 열어 한 장씩만 이관되고 301초가 유지되는지 검사했습니다(`test_upgrade_and_reopen`). 기존 `test_upgrade_intake_without_keeping`도 별도로 있습니다. 갱신 도중 읽기와 구형 미확보 행은 Z36·31입니다.
- **복원.** `backend/team_restore.py:519–526,1228,1284–1297,1384–1424`의 SQLite 파일별 검사만으로 두 파일이 같은 사진까지 기록했는지는 알 수 없습니다. 두 파일 중 하나만 과거로 돌린 Z32·40은 시점 차가 있을 때의 결과입니다. 정상 백업 도구가 그 조합을 만든다는 증거는 없습니다. 둘 다 과거라면 그 뒤에만 들어왔다가 떠난 사진을 두 DB만으로 발견할 수 없습니다. 당시 파일과 발송 장부가 별도로 필요합니다.

### 상태 조회가 503을 답할 때

`inspection.py:3023–3035,2690,2888–2895`에서 검사·접수·프로젝트·판정 장부를 읽습니다. 두 사람 확인 설정이 세 번 연속 달라지면 `settings_changing`, 판정 변경을 반영 중이면 `decision_change_pending`(224행, `carried.py:2398`), 프로젝트를 여는 단계에서는 `upgrade_check_running`·`upgrade_check_failed`도 가능합니다(`routes.py:194`, `carried.py:2792–2824`). SQLite 사용 중·잠김은 `record_file_in_use`와 재시도 헤더 5초, 열 수 없거나 손상된 기록은 `record_file_unreadable`이 될 수 있습니다(`errors.py:41,112,135–139`, `unstarted.py:758`, `record_wait.py:17,105`). `test_watch_status_busy_then_available`에서 접수 조회에 잠김 오류를 주자 실제 GET이 503과 해당 헤더를, 제거하자 200을 답했습니다. 작성자의 두 번은 응답 본문이 없어 원인을 특정할 수 없습니다.

사례의 `live.shown()`은 실패 응답에 바로 예외를 냅니다. 반면 검사 화면은 처음부터 실패하면 오류와 다시 시도를, 앞서 읽은 적이 있으면 그 내용과 오류 안내·다시 시도를 보입니다(`web/src/screens/inspection/RunView.tsx:139–154`, `keepRead.ts:14–24`, `RunReadError.tsx:16–55`). 자동 조회는 5초, 10초, 이후 30초 간격이고 성공하면 진행 중 1초, 그 밖에는 10초로 돌아갑니다(`web/src/api/hooks.ts:1196–1204`, `inspectionPolling.ts:5,20–27`). 운영 현황의 알림 점검은 따로 읽을 수 없는 감시만 빼고 기존 활성 알림을 유지합니다(`operations_status.py:548–566,1184–1193`).

### 실행과 한계

모두 개발 서버 mvr에서 한 번에 pytest 한 프로세스로 실행했습니다. 괄호는 시작 1분 부하입니다. 최종 두 파일은 **56 통과, 엄격한 예상 실패 24, 실패·예상 밖 통과·건너뜀 각 0**입니다. 첫 독자 파일은 47 통과(21.64), 두 번째 파일은 9 통과·예상 실패 24(31.30)입니다.

- 첫 독자 파일을 과거 코드로 실행한 첫 준비에서는 Git 내보내기에서 공통 디스크 대역이 빠져 파일 전체 47건이 준비 오류였습니다(본문 실행 0). 대역 폴더를 포함해 다시 실행한 수정 전후 결과는 첫 표 위에 있습니다.
- 두 번째 파일 초안(23.00)은 통과 4·엄격한 예상 실패 12·실패 4(예상 밖 통과 1 포함)였습니다. 합격 폴더 네 조건에서 모의 모델의 학습 이력을 빠뜨렸고 감시 종료를 완료로 잘못 기다렸습니다. 학습 이력이 없으면 합격을 보류합니다(`pass_stops.py:1085–1097`). 시험 준비와 종료 조건을 바로잡고 `-p no:mv_free_apps --runxfail`로 중간본(28.97)을 돌려 통과 7·의도한 실패 21을 확인했습니다. 같은 조건에서 플러그인 차이를 비교한 실행은 아닙니다. 건너뜀은 모두 0입니다.

- **한 번에 한 가지 수정만 뺀 대조**(23.44, `-p no:mv_free_apps`). 새 시험 파일에 실행 중에만 쓰는 pytest 훅을 잠시 두고 각 사례에서 함수 한 곳 또는 읽은 화면 소스 한 곳만 메모리에서 되돌린 다음 복구했습니다. Z3은 시각 보정, Z4는 이관된 대기 제외와 늦은 번호 가산을 각각, Z5는 확보한 사본 우선 처리, Z6은 속도 차감, Z7은 추론 전 대조, Z8은 쓰기 예약 순서, Z9는 최초 시각 유지, Z10은 경계 포함, Z11은 끝난 지연 반영, Z12는 정지 회차 구별, Z13은 중지 포함, Z14는 처리 오류 제외, Z20은 격리 이름 충돌 방지, Z24는 장부의 교체본 해시 제외를 뺐습니다. 15건 모두 해당 단언에서 실패했습니다(통과·건너뜀 0). Z13은 이전 필터 문구만 되살린 시험입니다. Z24에서 원본은 다시 판정했지만 장부에 교체본 해시가 남았습니다. 제품 파일·기존 시험·스크립트에는 쓰지 않았습니다. 임시 훅을 지운 뒤 앞서 실행한 두 번째 파일과 일치함을 확인했습니다.

<details>
<summary>수정 전과 시험 초안의 실패 목록</summary>

수정 전 26건

```text
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_same_size_in_place_overwrite[1]
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_same_size_in_place_overwrite[10]
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_clock_back_after_observation
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_read_straddles_admission[True]
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_read_straddles_admission[False]
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_withdrawn_marker
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_rename_rate
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_run_writer_during_copy
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_growing_age
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_half_is_not_below
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_between_checks
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_pause_repair_resume_during_prediction
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_stopped_progress_filter[60]
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_rehearsal_processing_error
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_cleanup_between_mkdir_and_note[marker]
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_cleanup_between_mkdir_and_note[rename]
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_replay_kept_file_after_commit
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_move_pending_rename_to_new_inode
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_unclaimed_file_on_upgrade[True]
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_unclaimed_file_on_upgrade[False]
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_prior_quarantine_survives
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_stop_after_read_before_marker_copy_note
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_unverified_pending_watch_photo
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_display_after_replacement
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_cannot_move_bad_copy
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_two_pending_copies_before_first_digest_check
```

한 가지 수정만 뺀 실행의 의도한 실패 15건

```text
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_clock_back_after_observation
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_read_straddles_admission[True]
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_read_straddles_admission[False]
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_withdrawn_marker
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_rename_rate
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_run_writer_during_copy
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_inspection_file_replaced
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_growing_age
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_half_is_not_below
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_between_checks
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_pause_repair_resume_during_prediction
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_stopped_progress_filter[60]
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_rehearsal_processing_error
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_prior_quarantine_survives
backend/tests/test_crosscheck_watchintake_2026_12_30.py::test_cannot_move_bad_copy
```

초안 실패 4건은 아래 네 `test_only_judged_bytes_in_pass`입니다. `watch-True`가 엄격한 예상 밖 통과였습니다. 중간본의 의도한 실패 21건은 다음과 같습니다.

```text
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_batch_views[upload]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_only_judged_bytes_in_pass[watch-False]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_empty_kept_after_manual_retrieval
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_renamed_each_look
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_only_judged_bytes_in_pass[watch-True]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_only_judged_bytes_in_pass[folder-False]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_only_judged_bytes_in_pass[upload-False]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_older_run_without_camera_file
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_stop_after_comparison
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_batch_views[folder]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_restore_into_open_database
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_snapshot_between_migration_commits
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_miss_report_thumbnail
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_head_and_tail_with_empty_middle
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_close_error_with_source_gone
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_upgrade_during_handoff
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_older_intake_before_queue
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_rehearsal_requires_ledger
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_missing_watch_evidence[delete from snapshots]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_missing_watch_evidence[update snapshots set digest=null]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_while_middle_is_still_empty
```

</details>

### 확인하지 않은 것

- 전체 백엔드 묶음, 작성자의 별도 파일 재실행, 브라우저와 실제 알림 수신처, 실제 모델·장비·네트워크 폴더, 운영 설치의 갱신·백업 복원, 실제 전원 차단은 제외했습니다. 화면은 소스만 읽었습니다. 시간·중단·저장 오류와 DB 교체는 합성 입력 또는 주입한 조건입니다. 시계 후퇴 때의 정체는 검사 작업자가 이관 후 더 진행하지 않는 순서로, 종료 직전 알림은 저장한 초과 기록과 종료 상태로 재현했습니다.
- 실행한 pytest 일곱 개(과거 코드 준비 오류와 재실행, 첫 독자 파일, 새 파일 초안·중간·최종, 수정별 대조)는 모두 종료했습니다. 작업·임시 폴더에서 실행 중인 프로세스를 조회해 확인용 셸만 남았고 이 셸도 끝났습니다. `mvr --drop`으로 두 폴더를 정리했습니다.

## 세 번째 검토

**승인 보류.** 판정과 다른 사진이 나가고, 잠금을 열면 구형 기본 사진이 사람 확인 없이 합격할 수 있으며, 인계 중 유실과 알리지 않는 대기 초과가 남습니다.

검토한 커밋은 `b18990837c`입니다. 작성본 `189f440869`을 합친 `738791454e`의 첫 부모 `d3600af3a7`과 대조했습니다. 새 문제는 Z43~Z60 중 MAJOR 14건, MEDIUM 4건입니다. **Z26~Z42는 원래 재현 입력에서 모두 종결**했습니다. Z30은 새 기준 B를 적용했습니다. 수정 전 실패 27건이 합친 코드에서 모두 통과했습니다. 사례는 `backend/tests/test_crosscheck_watchintake_second_2026_12_31.py`의 `test_` 뒤 이름입니다.

| 번호 | 원래 사례 | 판정 근거 |
|---|---|---|
| Z26 | only_judged_bytes_in_pass[watch-True], [watch-False] | 감시 중과 종료 후 교체본 게시 거절 |
| Z27 | batch_views, only_judged_bytes_in_pass[upload-False], [folder-False] | 올리기·일회 폴더 모두 5가지 표시와 복사 거절 |
| Z28 | restore_into_open_database | 같은 DB 파일로 복원한 뒤 새 해시 적용 |
| Z29 | missing_watch_evidence | 정상 판정에 감시 근거가 없으면 거절 |
| Z30 | head_and_tail_with_empty_middle, while_middle_is_still_empty, head_and_tail_completed_before_quiet | 변경된 기준 B. 뒷부분 참조 |
| Z31 | upgrade_during_handoff | 구형 대기 행도 한 번만 집계 |
| Z32 | older_run_without_camera_file | 사라진 한 장도 이관·유실 합계에 남김 |
| Z33 | renamed_each_look | 첫 시각을 새 이름으로 이관 |
| Z34 | stop_after_comparison | 완료 행 비교 중 중단해도 다음 유실 기록 |
| Z35 | close_error_with_source_gone | 원본이 떠나면 온전한 사본 복구 |
| Z36 | snapshot_between_migration_commits | ticket이 있으면 given도 있음 |
| Z37 | rehearsal_requires_ledger | 장부가 없으면 실패 |
| Z38 | miss_report_thumbnail | 검사 파일이 있을 때 교체본 생략 |
| Z39 | empty_kept_after_manual_retrieval | 보관 폴더가 없으면 0 |
| Z40 | older_intake_before_queue | 이관된 번호를 다시 세지 않음 |
| Z41 | clock_back_with_worker_in_prediction | 시계 후퇴분을 추론 중에도 반영 |
| Z42 | manual_stop_before_next_notice | 종료된 작업의 초과도 알림 후보에 포함 |

첫 교차 시험 파일은 달라진 줄이 없습니다. 두 번째 파일은 표시를 제외하면 388–391행이 379–382행으로 옮겨지며 `pytest.param`이 각각 `("watch", True)`, `("watch", False)`, `("upload", False)`, `("folder", False)`가 됐습니다. 값·순서·단언은 같습니다. Z30의 세 표시는 작성자가 그대로 두었고, 이번에 세 사례를 바꿨습니다.

### 바뀐 시험 준비

아래는 `backend/tests/test_`와 날짜·확장자를 생략한 파일 이름과 변경 위치입니다. 공통으로 **기본 방식의 안정 시간, 제자리 쓰기와 합격의 관계를 더는 증명하지 않습니다.** 다음 각 항목의 본래 목적에는 완료 후 이름을 바꾼 입력으로도 같은 단언을 합니다.

- `crosscheck_paths:51–85`의 watching은 합격 보류·철회와 사본 이동, `copy_folders_follow:51–54,1341–1343`은 판정 변경·장부 교체 뒤 이동, `crosscheck_allowed_folders_round2:217–228,641–670,702–711`은 허용 폴더·게시 중단·다른 장치, `crosscheck_allowed_folders_round3:222–224`는 검사 두 건의 같은 입력 이름을 확인합니다.
- `join_copy_folders:136,159,528–532`는 게시 기록 복구와 다른 프로젝트의 시작, `every_shared_reason_ends_in_a_round:320,337`은 점검 사이 판정 변경과 중단, `review_passcore:90,96`은 합격 근거를 확인합니다. 공통 준비를 가져오는 시험도 기본값 변경을 따릅니다.
- `weak_model_no_pass:229,238,243`은 약한 모델, `names_of_deleted_labels:110,114`는 삭제한 이름표, `held_files:57–60,307–339`는 보류 파일과 잠금, `model_without_the_good_class:222,226`은 양품 클래스 변경, `earlier_good_name_by_a_photo:121–124`는 이전 양품 이름을 확인합니다. 신호가 있어도 막히는지 보므로 이 보류 원인은 더 잘 구별됩니다.
- `operations_stage2:993`은 판정 확정 시점 제어, `region_hidden:167`은 가려진 영역, `hold_reasons_across_paths:77`은 경로별 보류 사유, `crosscheck_merge_return:79`는 복원 뒤 합격 폴더와 번호를 봅니다. 이 네 곳은 요청에 방식을 더한 것이며 쓰기 도중의 동작은 보증하지 않습니다.
- `restored_passes:455,504–505,581–585,621–626,736`은 복원 직후 이미 있던 파일·뒤에 온 파일과 볼륨 변경, `older_inspection_file:114,131`은 옛 검사 파일을 사용한 뒤 번호와 판정을 봅니다. 단, 후자 283행의 다른 사진 조건 및 `older_file_loses_no_reject:196,237,424`는 이제 접수 파일도 돌립니다. 번호 재사용 검사는 유지하지만 **검사 파일만 과거인 조합의 검출력은 잃었습니다**.
- 별도로 `damaged_history_loses_no_reject:413`은 교체 파일의 복사 거절을 확인합니다. `one_project_stops_no_start:42–54,100`은 사본 스레드가 쉬기를, `crosscheck_perf_round3:573–574`는 확보될 때까지 기다려 이전의 경합 시점은 검사하지 않습니다. `one_verdict_at_every_exit:2510–2511`은 본인 모델의 사진 합격에만 새 조건을 묻습니다. 435건 통과만으로 구형 장부에 같은 조건이 적용된다고 볼 수 없습니다.

공통 준비의 영향도 구분했습니다. `watching`에서 `start()`를 부르면 이제 완료 신호가 있습니다. 직접 요청하는 Z30은 그 기본 인수를 쓰지 않습니다. 다음은 그 준비를 가져오는 기존 파일들이며, 각 묶음에서 유지되는 검증 범위입니다. 가져오기만 하고 감시를 시작하지 않는 경우에는 동작 차이가 없습니다.

- `a_stop_is_said_where_people_look`, `crosscheck_drift`, `crosscheck_drift_merge`, `crosscheck_drift_round2`, `crosscheck_drift_round3`, `drift_at_size`, `review_claude_drift`는 입력 변화와 중지 사유를 봅니다.
- `copy_folder_mark`, `held_files`, `interrupted_copies`, `released_folder_copies`, `waiting_pass_outputs`, `crosscheck_longlocks_third`, `round6_cut`, `upgrade_first_start`는 사본 위치·중단·복구를 봅니다. 예전 `crosscheck_paths:288–311`은 원본이 사라진 경우 합격 폴더에서 사라진 사본으로 세지 않는지만 봅니다. 이 시험이 통과해도 복사하지 못한 사진을 알려 준다는 보장은 없습니다.
- `crosscheck_existing_verdictout`, `crosscheck_join`, `crosscheck_verdict_round5`, `crosscheck_verdict_round6`, `review_security_third_fx_verdictout_1`, `review_verdict_fixes`, `second_check_draw`, `verdict_merge`, `verdict_round5_fixes`는 판정의 표시·철회·두 사람 확인을 봅니다. 어느 묶음도 완료 신호가 없을 때의 자동 합격 제한을 대신 검증하지 않습니다.
- `field_tally:416`은 새 사유를 집계 목록에 넣었습니다. `notice_follow:250`은 새 조건의 시험 목록이 비어 있습니다. 처음부터 합격이 없다는 전제는 구형 판정의 재평가에는 맞지 않습니다(Z52).

<details>
<summary>방식 지정 또는 게시 함수가 직접 바뀐 18개 파일과 사례·준비 함수</summary>

- `test_copy_folders_follow_2026_12_23.py` — `Floor.copied`, `test_a_watch_that_runs_while_the_ledger_goes_passes_no_rejected_picture`
- `test_crosscheck_allowed_folders_round2_2026_12_22.py` — `line`, `deliver`, `test_restart_after_publish_before_recheck`, `_watch_on_two_devices`
- `test_crosscheck_allowed_folders_round3_2026_12_22.py` — `test_same_input_name_two_inspections`
- `test_crosscheck_merge_return_2026_12_29.py` — `sorting`
- `test_crosscheck_paths.py` — `publish`, `watching.start`, `watching.drop`
- `test_earlier_good_name_by_a_photo_2026_12_26.py` — `Site.answers.live`
- `test_every_shared_reason_ends_in_a_round_2026_12_25.py` — `test_a_pass_that_a_person_gave_since_the_comparison_leaves_as_well`, `test_a_round_that_breaks_off_forgets_no_pass_that_entered`
- `test_held_files_2026_12_27.py` — `test_no_single_pass`, `test_line_and_watch_during_lock`
- `test_hold_reasons_across_paths.py` — `_inspect`
- `test_join_copy_folders_2026_12_23.py` — `test_a_planned_pass_that_is_nowhere_is_not_copied_again`, `test_another_planned_file_that_is_nowhere_is_copied_again`, `test_a_project_whose_folders_cannot_be_compared_stops_no_other_at_a_start`
- `test_model_without_the_good_class_2026_12_26.py` — `test_a_live_inspection_goes_on_with_a_person_after_the_change`, `test_a_live_inspection_goes_on_with_a_person_after_the_change.photo`
- `test_names_of_deleted_labels_2026_12_25.py` — `Site.answers.live`
- `test_older_inspection_file_2026_12_25.py` — `Older.live`, `Older.drop`
- `test_operations_stage2.py` — `test_current_controls_at_publication`
- `test_region_hidden.py` — `inspect`
- `test_restored_passes_2026_12_24.py` — `Live.arrives`, `live`, `test_what_lies_in_the_folder_at_the_first_look_waits_for_a_person_and_what_arrives_later_does_not`, `test_each_folder_is_held_once_and_in_every_later_inspection_of_it`, `test_a_volume_exchanged_under_a_running_watch_is_a_new_folder`
- `test_review_passcore_2026_12_29.py` — `Plant.live`
- `test_weak_model_no_pass_2026_12_25.py` — `Doors.folder`, `Doors.watch`, `Doors.arrives`

`Doors.folder`는 일회 검사를 시작하기 전에 쓰기를 마치므로 게시 방법만 바뀌었습니다. 완료 신호를 기다리는 감시로 바뀐 것은 아닙니다.

</details>

### 규칙별 판정

- **A 일부만 충족.** `inspection_evidence.py:28–30`, `inspection.py:1072,1588`에서 입력 해시를 남깁니다. 일반 사진과 표시용 그림(`inspection.py:3905–3914`), 확대·타일(`photo_tiles.py:296–298,325–341,372–373`), 픽셀(`photo_pixels.py:138–139`)은 `judged`로 확인하고 해당 내용으로 읽습니다. 감시 중·종료 시 복사(`inspection.py:635,775–788`), 검사별 복사·내보내기(`5139–5154`), 검사 보고서 작은 사진(`report_tables.py:62–77,1083`)은 `judged_bytes`를 씁니다. 공통 비교는 `image_cache.py:55–76`입니다. CSV는 사진을 싣지 않습니다. 재배치, 설명 그림, 기록 파일이 없는 보고서에는 이 비교를 벗어나는 길이 있습니다.
  - 감시의 `snapshots.digest` 열과 업로드·일회 검사의 `run.spec.recordsPhotoDigests`는 **검사를 만든 시점**의 표지입니다(`inspection.py:1987`, `photo_tiles.py:165–193`). 판정한 버전을 입증하지는 않습니다. 갱신 전 시작한 검사의 남은 사진, 손상된 설정, 실패한 행을 구분해야 합니다. 두 해시가 다르면 일반 사진은 거절하지만, 장부의 `photoHash`는 그 비교에 넣지 않습니다. 표지 없는 옛 검사의 호환 동작만으로는 지금의 파일이 당시의 사진인지 모릅니다.
- **B 새 판정과 대기 행은 충족, 구형 합격 재평가는 미충족.** `watch.py:217–220`은 감시의 방식 생략도 기본으로 봅니다. `inspection.py:1150–1151,1644`에서 새 모델 합격을 보류하며, `pass_stops.py:151,351–355,859–861,916–917`에서 현재 판정을 확인합니다. 두 잠금 상태 각각에서 빈 중간 부분 그대로, 그것을 한 번 판정한 뒤 완성, 안정 시간 전 완성을 구분했습니다. 실제 추론에 들어간 순서는 각각 중간본, 중간본 뒤 완성본, 완성본 하나입니다. 모두 `REVIEW`, `no_completion_signal`, 사람 판정 없음, 합격 0, 재검 폴더만 확인합니다. 마지막 경우 유실 집계 자체는 단언하지 않습니다. `test_restart_with_a_waiting_default_photo` 네 경우는 대기열에서 작업자를 멈추고 재시작했으며 두 경우는 갱신 전 열 구성으로 되돌렸습니다. 이미 사람이 확인한 같은 사진의 판정 승계는 모델 단독 합격에서 제외했습니다.
- **C 미충족.** 완료 행은 `watch.py:1564–1569`에서 먼저 저장합니다. 미완료 행은 `1508–1510,1594–1602`의 비교가 먼저입니다. `_let_go`는 다른 링크가 남았거나 불필요하다고 넘겨받은 사본을 지우고 나머지를 기록합니다(`612–628`). 호출자의 증명이 관건입니다.
  - `clean_spool:695–727`은 접수·대기·보관 목록을 피한 뒤 다른 번호 파일의 해시 또는 판정 행을 확인합니다(`_stands:657–663`). 32자리 16진수는 이름 형식만 증명합니다. 작성 주체나 행의 유효성까지 증명하지 않습니다. 없는 폴더는 상위 검사 폴더가 보일 때만 0으로 고칩니다.
  - `_keep:493–508`, `watch_intake.secure:190–203`은 경로 속성만 봅니다(Z47). `_admit_superseded:891–901`, `receive:1428–1435`의 파생물은 검사 입력이 아니므로 제외할 수 있습니다. 원본이 아직 남았는지는 다시 확인하지 않습니다.
  - `receive:1400–1419`는 같은 내용이면 `_held`에 묻는데, 대기열 이름만으로 충분하다고 봅니다(Z49). `_unlink:674–682`는 링크 또는 이미 불필요하다고 판단한 경우입니다. `_take_up:546`, `_needless_after:826–836`, `857–861,942–943,1465–1481,1648–1654`에서는 접수·인계 결과, 따로 보관한 이름, 남은 링크로 처리합니다. `_admit:1060–1073`의 번호 파일 삭제는 쓰기 실패·일시 정지 때입니다. 제품의 `watch_looks` 경로에는 대기 사본이 남습니다. 이 결론은 인계 직후 백업을 복원해도 두 사본이 남는다는 뜻은 아닙니다(Z50).
- **D 열 이관은 충족, 백업은 미충족.** `watch.py:276–306`은 두 열과 `done!=1`인 대기 행의 번호를 한 트랜잭션에서 만듭니다. `watch_journal.py:78–125`는 이미 인계·중복 처리한 번호를 대조하고 검사 쪽에 없는 번호는 다시 대기시키거나 유실로 돌립니다. 번호가 있는 혼합 상태는 Z31·32·36·40의 범위에서 맞습니다. 실행 중 프로젝트 백업의 정렬 순서는 접수 파일이 먼저입니다. 파일 목록과 각 파일을 담는 시점은 다릅니다. Z50은 실제 보관·복원 함수, Z57은 첫 발견 전 접수 파일과 인계 후 검사 파일의 조합입니다. 서비스를 멈추는 예약 백업과 구별해야 합니다.
- **E 일부만 충족.** 이름 변경(`watch.py:1696–1704`), 큰 시계 후퇴(`30–61,95–106`), 종료 직전까지 기록된 초과(`operations_status.py:569–605,717–722,1219–1244`)는 적용됩니다. 종료된 감시는 알림 회차에만 포함되고 처리 후 지웁니다. 작은 후퇴 누적, 같은 내용의 새 사진이 이전 대기를 끝낼 때, 긴 간격으로 비우기를 볼 때는 각각 Z51·56·58이 남습니다.
- **F 충족.** `scripts/acceptance/watch_rehearsal.py:123–126`의 유일한 비교 변경은 `unlikeTheRecord != 0`입니다. 장부 없음도 실패합니다. 약해진 비교는 없습니다. `78–121`의 세 값은 확보 해시·번호 파일·장부 해시입니다. 결과의 새 `photoDigest`까지 대조하지는 않으며 지연 횟수는 기록만 합니다. 보관 폴더가 없는 경우는 Z39와 작성자의 상위 폴더 부재 사례를 구분했습니다.
- **G 요청한 조건 복구.** `test_watch_rule_2026_12_23.py:154–168,314–327`에서 앞 기록을 대신 쓸 때 같은 이름·관찰 구간·장치·파일 번호와 크기 비감소를 확인하고 한 번만 씁니다. 다만 같은 이름으로 다시 쓰면 앞 버전을 전부 미완성으로 표시합니다. 같은 파일에 같은 크기로 다른 완성 사진을 덮어쓴 경우 앞 사진의 대기 한 건만으로도 뒤 사진의 누락을 놓칠 수 있습니다. 같은 파일임과 같은 내용임은 별개입니다.

### 새로 확인한 문제

위치는 별도 표기가 없으면 `backend/api/v2`입니다. 사례는 `backend/tests/test_crosscheck_watchintake_third_2026_12_31.py`의 각 번호로 찾을 수 있습니다. 준비 오류까지 예상 실패로 처리하지 않도록 마지막 단언에서만 전용 예외를 냅니다.

| 번호 | 등급 | 위치 | 입력과 실제 결과 | 필요한 동작 |
|---|---|---|---|---|
| Z43 | MAJOR | inspection.py:3539,3557–3563, photo_tiles.py:108–135,197–205 | 목록이 A를 읽기 시작한 뒤 DB 교체 또는 WAL 저장으로 현재 행이 B가 됨. 두 번 잰 파일 상태는 모두 새것이지만 열린 트랜잭션은 A임. 새 연결은 B를 읽는데 그림 비교는 A를 허용 | 현재 파일 상태에 옛 트랜잭션의 해시를 연결하지 말고 409 |
| Z44 | MAJOR | report_tables.py:62–77,1083 | 누락 사례의 번호 파일을 B로 바꾸면 작은 사진을 생략하다가 검사 DB를 치우면 B로 JPEG를 만듦 | 검사 행에서 온 경로라면 근거가 없을 때에도 생략 |
| Z45 | MEDIUM | inspection.py:775–778,5139–5143,5160–5166,5245–5246 | 업로드 판정 뒤 번호 파일 삭제. 409 `copy_originals_missing`에 사진 이름 없음. 일부만 누락되면 그 이름은 `notCopied`에서 빠짐. 감시도 누락된 파일을 건너뜀 | 복사하지 않은 각 사진의 이름·사유를 제공 |
| Z46 | MEDIUM | photo_tiles.py:175–189 | 결과의 `photoDigest`가 비어 있지 않은 배열이면 집합을 만들 때 TypeError. 사유 값이 깨진 경우와 별개임 | 잘못된 해시 한 건을 409로 거절하고 나머지 조회 유지 |
| Z47 | MAJOR | watch.py:493–508, watch_intake.py:64–68,190–203 | A를 다 쓴 직후 닫기 오류. 같은 파일에 크기·수정 시각이 같은 B가 들어오면 기본·완료 표시 모두 A의 유일한 사본 삭제 | 원본 A가 남았다는 내용 확인 전 보관 |
| Z48 | MAJOR | watch.py:478–484,1594–1602 | 안정화 대기 A를 B로 덮어쓰고 B의 해시를 읽은 지점에서 중단. 다음 시작 전에 파일이 떠나면 본 수와 유실이 각각 1 | 관찰한 두 완성 사진을 먼저 기록하고 두 건 모두 유실로 표시 |
| Z49 | MAJOR | watch.py:638–644,1409–1419 | 대기 사본 소실 후 완료 표시 복귀. 첫 비교 불가로 같은 바이트를 다시 확보했지만 큐에 이름이 있어 새 사본 삭제. 원본도 떠나면 검사할 해시가 하나도 없음 | 이전 대기 사본이 실제로 유효한지 확인하거나 새 사본 인계 |
| Z50 | MAJOR | backend/engine/project_archive.py:39–55,178–230,858, watch_journal.py:112–121 | 프로젝트 백업에서 파일 목록 확정·접수 파일 복사 뒤 검사로 인계. 카메라 원본 제거. 복원하면 본 수 1, 확보 해시가 있으나 번호 파일과 대기 사본 모두 없음 | 동일 시점의 행과 바이트를 복원하거나 불완전한 백업임을 알려야 함 |
| Z51 | MAJOR | watch.py:30–61, watch_progress.py:149–156 | 매번 단조 시계 4초, 벽시계 1초 전진을 80회 반복. 실제 대기 320초를 80초로 보고 미판정 1에 지연 없음 | 매번 5초 미만의 차이도 누적해 300초 초과를 알림 |
| Z52 | MAJOR | pass_stops.py:268–275,328–334,859–861,916–917, live_copies.py:1304–1341 | 기본 방식에서 예전 모델 단독 합격을 재현. 장부의 기존 `passBasis`에 `withoutSignal`이 없으면 잠금 해제 뒤 사진 목록은 재검이지만 집계·출력의 보류 사유는 모두 없고 사본의 현재 판정은 합격 | 구형 근거에도 원래 감시 방식을 적용. 완료 신호를 확인하지 못한 기본 사진은 재검 |
| Z53 | MAJOR | inspection.py:1987, photo_tiles.py:165–193 | 현행 업로드·일회 검사에서 설정의 표지와 결과 해시가 함께 사라졌으나 장부 해시는 A. 저장 파일 B의 그림과 복사 모두 200, 실제 B가 나감 | 남은 판정 근거를 대조해 거절. 표지 부재만으로 옛 사진으로 판정하지 않음 |
| Z54 | MAJOR | photo_tiles.py:186–194, inspection.py:2456–2459 | 현행 표지와 판정이 남은 행에서 결과 해시가 없고 처리 오류가 기재됨. 다른 사진으로 바꿔도 그림·복사 모두 200 | 처리 오류가 판정 근거를 대신하지 않도록 409. 이 사례의 판정은 재검 |
| Z55 | MAJOR | live_copies.py:636–665,3129,3154,3201–3221 | 두 해시가 충돌하거나 둘 다 없는 감시 사진. 화면과 `judged_bytes`는 409인데 합격 폴더 이동 검사 `_unfit`은 확보 해시 하나 또는 현재 파일과만 같으면 허용 | 이동에서도 같은 거절을 적용. 다른 이동 조건까지 통과해 파일이 이동했다고 주장하는 사례는 아님 |
| Z56 | MAJOR | watch.py:809–823,917, watch_progress.py:120–134 | 앞 번호 파일이 교체되고 305초째에 원래 내용의 다른 파일을 인계. 앞 건은 유실 1로 끝내지만 초과 시간 기록이 없어 다음 알림 회차가 놓침 | 유실로 대기를 끝내는 트랜잭션에도 최초 시각부터의 초과를 남김 |
| Z57 | MEDIUM | watch_journal.py:86–124, watch.py:1084–1100 | 최초 발견 전 접수 파일과 인계 뒤 검사 파일 복원. 카메라에 그대로 둔 한 장을 다시 세어 본 수 2, 중복 1. 검사 행은 1 | 같은 게시를 본 수 1, 중복 0으로 유지하거나 불확실성을 표시 |
| Z58 | MAJOR | watch.py:463–473,1597–1607 | 같은 미완성 파일을 점점 더 길게 다시 쓰며 6초 간격으로 비운 순간과 늘어난 순간을 번갈아 관찰. 312초에 본 수 27, 유실 26, 지연 없음 | 한 장의 첫 시각을 유지해 지연을 알리고 미완성 상태를 확정 유실로 반복 집계하지 않음 |
| Z59 | MAJOR | explanations.py:400–410,420–441, explanation_access.py:307–316 | 분류 설명 그림이 B를 입력으로 읽고 바로 원본 A가 돌아옴. 두 번의 재확인은 A를 확인하므로 둘 다 통과하지만 그림을 만들 입력은 B | 판정한 해시와 실제로 그림을 그릴 바이트를 비교하고 다르면 설명 제공 거절 |
| Z60 | MEDIUM | inspection.py:812–819,5145–5162, web/src/messages.inspect.ts:234–238 | 업로드 파일 A는 그대로인데 결과 해시만 소실. 안전하게 거절하지만 파일이 바뀌었다고 단정 | 판정 당시의 내용과 같은지 확인할 수 없다고 안내 |

### R784·R788과 안내 문구

- **R784** — `test_watch_intake_2026_12_30.py:670–684`는 매번 파일을 비우고 40~68바이트를 다시 씁니다. 비운 순간을 관찰하면 크기 감소를 다른 사진으로 처리하던 코드가 두 번째 첫 시각을 만들 수 있습니다. `watch.py:463–491` 및 작성자의 새 파일 281–296,322–359행은 짧은 간격의 0·40바이트, 완성 후 비우기, 긴 간격의 성장, 표시 회수를 구별합니다. 긴 간격과 비우기를 합치면 Z58입니다.
- **R788** — 같은 옛 파일 880–897행은 다섯 형식을 네 번에 나누어 한 스트림에 씁니다. 목록을 읽고 본문을 열기 전에 커지면 이전 길이까지의 특징을 얻지 못해 다음 회차에 한 장을 알 수 없음으로 세던 경로와 일치합니다. `watch_intake.py:121–156`은 이제 같은 장치·파일 번호에서 크기가 늘면 이전 길이를 기준으로 특징을 남깁니다. 새 사례 299–316행은 BMP 60→70바이트와 다른 50바이트입니다. 더 긴 다른 사진으로 교체하거나 첫 16바이트 일부와 이전 끝 4,096바이트를 유지한 채 중간을 바꾸는 경우까지 식별하지는 못합니다.
- 둘 다 관찰한 실패를 설명할 수 있습니다. 작성자의 지연 삽입 전후 결과도 그 설명을 뒷받침합니다. 원래 실패의 관찰 시점과 R788의 해당 형식은 기록으로 확정하지 못했습니다.
- 새 문장은 존댓말과 용어가 일관됩니다. `web/src/messages.folders.ts:55–56`, `screens/inspection/WatchStartView.tsx:287–290`, `screens/result/PassProgress.tsx:88`, `messages.ts:3174–3175`, `decision_reasons.py:69`, `docs/manual/administrator.md:473`의 기본 방식 설명은 새 모델 단독 판정에 맞습니다. 시작 화면은 분류 전용일 때 이 설명을 숨깁니다. 옛 판정까지 같은 보장은 Z52가 막습니다.
- `web/src/screens/inspection/RunView.tsx:1380–1386,1467–1480`은 실제 미복사 수에서 변경분을 따로 빼서 중복 계산하지 않습니다. 변경분만 있어도 ‘복사를 마쳤습니다’ 아래 경고가 붙습니다. `messages.inspect.ts:234–238`과 `inspection.py:815–819`는 이름 세 개까지만 표시합니다. 일부 성공이면 변경 목록 전체가 API에는 있지만 전부 거절하거나 감시가 멈출 때는 네 번째 이후 이름을 알 수 없습니다. `docs/manual/administrator.md:509`의 판정 사진만 복사하고 이름을 표시한다는 보장은 Z45·53·54·55에 맞춰 보완해야 합니다.

### 실행과 범위

개발 서버 `mvr`에서 다른 작업과 함께 한 번에 pytest 한 프로세스씩 실행했습니다. 부하는 시작 시 1분 평균입니다. 2차·3차는 두 교차 시험 파일, 작성본은 `backend/tests/test_watch_intake_2026_12_31.py`입니다. 선택 해제는 건너뜀과 구분했습니다. 같은 사례의 반복 실행은 합산하지 않았습니다.

| 실행 | 부하 | 통과 | 실패 | 예상 실패 | 건너뜀 | 선택 해제 |
|---|---:|---:|---:|---:|---:|---:|
| 합친 코드, Z30 첫 초안 | 16.79 | 4 | 2 | 0 | 0 | 30 |
| Z30 대기 조건 수정 후, 플러그인 끔 | 18.18 | 6 | 0 | 0 | 0 | 30 |
| 수정 전 코드와 같은 2차 시험 | 21.67 | 9 | 27 | 0 | 0 | 0 |
| 3차 Z43~54 초안과 재시작, 표시 무시 | 26.77 | 4 | 15 | 0 | 0 | 0 |
| 3차 Z55~58 초안, 표시 무시 | 23.13 | 0 | 5 | 0 | 0 | 19 |
| 3차 Z43·52·58 보강, 표시 무시 | 22.69 | 0 | 5 | 0 | 0 | 20 |
| 합친 코드, 2차·3차(Z58까지)·작성본 | 22.62 | 67 | 0 | 21 | 0 | 0 |
| 합친 코드, 최종 3차 전체, 플러그인 끔 | 27.15 | 4 | 0 | 23 | 0 | 0 |

첫 Z30 시험은 추론 진입 뒤 유실 행만 먼저 읽고 실제 판정 저장을 기다리지 않아 두 번 실패했습니다. 오류 행을 제외한 판정이 보일 때까지 기다리게 했습니다. 수정 전 대조는 `d3600af3a7`의 제품과 예행 스크립트에 같은 시험·공통 준비를 얹어 실행했습니다. 구버전의 Z30은 잠겨 있을 때 `pass_candidate_held`, 열었을 때 `OK`였습니다. 표시 무시 실행은 `--runxfail -p no:mv_free_apps`로 최종 단언에 도달하는지 확인한 것입니다.

<details>
<summary>수정 전 대조·초안·표시 무시 실행의 실패별 pytest 식별자</summary>

```text
첫 Z30
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_head_and_tail_completed_before_quiet[closed]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_head_and_tail_completed_before_quiet[open]

수정 전 대조
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_batch_views[folder]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_batch_views[upload]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_clock_back_with_worker_in_prediction
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_close_error_with_source_gone
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_empty_kept_after_manual_retrieval
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_head_and_tail_completed_before_quiet[closed]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_head_and_tail_completed_before_quiet[open]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_head_and_tail_with_empty_middle[closed]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_head_and_tail_with_empty_middle[open]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_manual_stop_before_next_notice
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_miss_report_thumbnail
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_missing_watch_evidence[delete from snapshots]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_missing_watch_evidence[update snapshots set digest=null]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_older_intake_before_queue
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_older_run_without_camera_file
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_only_judged_bytes_in_pass[folder-False]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_only_judged_bytes_in_pass[upload-False]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_only_judged_bytes_in_pass[watch-False]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_only_judged_bytes_in_pass[watch-True]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_rehearsal_requires_ledger
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_renamed_each_look
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_restore_into_open_database
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_snapshot_between_migration_commits
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_stop_after_comparison
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_upgrade_during_handoff
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_while_middle_is_still_empty[closed]
backend/tests/test_crosscheck_watchintake_second_2026_12_31.py::test_while_middle_is_still_empty[open]

Z43~54 초안
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z43_list_started_before_restore
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z44_report_after_record_file_disappears
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z45_missing_copy_is_named
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z46_unreadable_digest_refuses_one_picture
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z47_last_copy_after_close_error[marker]
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z47_last_copy_after_close_error[settled]
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z48_cut_during_pending_comparison
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z49_returned_marker_and_missing_queue_file
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z50_real_archive_during_handoff
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z51_slow_clock_never_reports_a_delay
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z52_old_basis_at_reevaluation[closed]
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z52_old_basis_at_reevaluation[open]
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z53_missing_mark_and_result_digest[folder]
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z53_missing_mark_and_result_digest[upload]
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z54_no_digest_for_processing_error

Z55~58 초안
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z55_pass_move_does_not_share_the_refusal[False]
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z55_pass_move_does_not_share_the_refusal[True]
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z56_twin_gives_up_a_wait_between_notice_checks
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z57_camera_still_has_the_one_handed_over_since_intake_backup
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z58_emptied_between_long_looks

Z43·52·58 보강
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z43_list_started_before_restore[swap]
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z43_list_started_before_restore[wal]
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z52_old_basis_at_reevaluation[closed]
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z52_old_basis_at_reevaluation[open]
backend/tests/test_crosscheck_watchintake_third_2026_12_31.py::test_z58_emptied_between_long_looks
```

</details>

최종 파일별로는 2차 36건, 작성본 27건이 통과했고, 3차는 4건 통과, 23건 예상 실패입니다. 세 파일을 중복 없이 세면 **67건 통과, 0건 실패, 23건 예상 실패, 0건 건너뜀**입니다. 두 차례에 걸친 결과입니다. 예상 실패는 새 문제 18건의 입력별 재현이며 예상 밖 통과는 없습니다.

### 확인하지 않은 범위

백엔드 전체, 1차 시험 파일, 변경 준비를 쓰는 다른 시험 전체, 통합·브라우저·웹 검사, 장시간 예행, 실제 카메라·네트워크 저장 장치와 현장 모델은 실행하지 않았습니다. 페이지와 설명서는 코드와 문구만 읽었습니다. R784·R788의 옛 지연 실험은 재실행하지 않았습니다. 별도 수정 중인 판정 사유 자료형과 라인 사유 배치, 다른 작업의 장부 시작 순서는 제외했습니다. 손상·경합은 합성 사진, SQLite 행·파일 교체, 시계와 중단 시점 제어로 재현했습니다. Z50은 최소 프로젝트에서 실제 압축·복원을 거쳤고, Z52는 과거 버전이 쓰던 형태의 근거로 현재 판정을 요청했습니다. Z55는 이동 허용 검사, Z59는 설명을 그리는 함수에 전달할 입력과 두 번의 재확인까지입니다. 실제 불량 판정률을 측정한 결과는 아닙니다.

실행한 pytest는 모두 종료됐습니다. 수정 전 대조용 임시 트리를 지웠고 작업 폴더와 임시 폴더를 쓰는 프로세스를 확인했을 때 조회용 셸만 남아 있었습니다. 별도 서버나 상주 작업은 시작하지 않았고, `mvr --drop`으로 개발 서버 작업 폴더와 임시 폴더를 정리했습니다.

## 네 번째 검토

**서명하지 않습니다.** Z61·65·66·77은 잠금을 열었을 때 신호 없는 사진을 합격으로 세거나 내보낼 수 있고, Z67·68은 손상된 행에서 OK를 읽으며, Z75는 사진을 여는 도중 예외로 끝나고 Z76은 불합격을 지웁니다.
출하 잠금이 닫힌 상태에서 새 기본 사진이 모델 단독으로 합격 폴더에 간 예는 찾지 못했습니다. Z67·68은 사진 판독 단계, Z65는 신호 판별 단계에서 확인한 위험입니다.
그 밖의 MAJOR는 Z69–72·78(대기 누락·감시 중단), MEDIUM은 Z62–64·73·74·79·80입니다.

검토 대상은 `aac829ed1a`(네 번째 수정 `1d1c6beadc`를 합친 코드)입니다. 다섯 번째 수정은 포함하지 않았습니다. 아래 경로에서 별도 표기가 없는 제품 파일은 `backend/api/v2/` 아래에 있습니다.

### R812와 R807 · 합격이 나가는 곳

`backend/release_gate.py:16,29–31`의 출하값은 닫힘입니다. `pass_stops.py:322–341,861–897,952–958`에서 다른 곳의 불합격 → 완료 신호 → 출시 잠금 순입니다. 신호는 사진의 모델 단독 합격에, 잠금은 사진과 라인의 모델 단독 합격에만 묻습니다. 사람의 판정과 가져온 판정에는 둘 다 묻지 않습니다. 뒤에 있는 라인 제공 여부는 사진에 적용되지 않습니다.

표는 별도 보류와 사람의 판정이 없고 설정과 기록이 온전한 경우입니다. **신호**는 재검 `no_completion_signal`, **잠금**은 재검 `automatic_pass_not_offered`입니다. 이전 판의 모델 합격에 `withoutSignal`이 없으면 검사 설정을 읽습니다. 신호가 없을 때 이전 순서에서 잠금으로 보였던 사유가 업데이트 뒤 신호로 바뀝니다. 이전 판정 자체를 고쳐 쓰지는 않습니다.

| 경로와 확인한 곳 | 기본 · 닫힘 / 열림 | 이름 바꾸기 · 닫힘 / 열림 |
|---|---|---|
| 새 사진, 다시 시작한 대기 사진 · `inspection.py:1133–1164,1657,2501–2509`, `pass_invariant.py:26–49` | 신호 또는 먼저 붙은 `pass_candidate_held`(Z63) / 신호 | `pass_candidate_held` / 합격 |
| 이전 합격의 알림과 발송 직전 재확인 · `decision_records.py:3208–3209,3291,3347` | 신호 / 신호 | 잠금 / 합격 |
| 결정 목록 · `decision_records.py:2194–2197,2242–2254` | 신호 / 신호 | 잠금 / 합격 |
| 사진 목록과 결과 파일 · `inspection.py:3421–3434,3497–3500,4892–4906` | 신호 / 신호 | 잠금 / 합격 |
| 보고서 · `report_tables.py:967–1007,1144–1148` | 신호 / 신호 | 잠금 / 합격 |
| 감시 중, 종료 뒤 분류 복사와 이동 재확인 · `inspection.py:730–774,805,5091–5154`, `copy_verdict.py:51`, `live_copies.py:1310–1344,3492` | 재검 / 재검 | 재검 / 합격 |
| 장수, 필터, 날짜별 변화 · `held_now.py:194–212,238–280,289–314,380–418`, `decision_records.py:1349–1350`, `drift_days.py:285–300` | 재검 / 재검. 대표 기록이 다르면 Z61 | 재검 / 합격. 색인이 준비되지 않으면 보류 |
| 삭제한 검사의 목록 · `inspection.py:3054`, `held_now.py:318–332` | 재검 / 옛 합격 수가 남음(Z77) | 재검 / 저장한 장수 |
| 재시작·업데이트·복원 · `inspection.py:350–365,774,871–876`, `pass_stops.py:879–900`, `live_copies.py:1338–1344` | 원본 확인과 대조 후 위와 같음. Z65·Z66 예외 | 대조·복원 보류도 통과해야 합격 |
| 이전 판으로 되돌리기 · `backend/upgrade_return.py:1271,1325`, 이전 판의 `inspection.values`, `sorted_copy` | 기존 합격 사본의 회수 여부를 정함(1480–1509행). 사람의 이력 없는 모델 합격은 돌아간 판의 규칙을 따르며 새 합격 파일을 만들지는 않음 | 같음 |

작성자의 `test_completion_signal_before_the_lock_2026_12_31.py:15–59`는 두 방식과 두 잠금 상태에서 알림·분류 폴더·결정·사진·보고서를 실제로 대조합니다. 폴더에는 사유가 없습니다. `sums`의 판정은 기대값을 넣고 사유만 `Held.of`에서 읽으므로 실제 장수와 모든 필터의 일치를 증명하지는 않습니다. `Held.inside`는 잠금이 닫혀 있으면 기본 보류로 `rest`를 넣고, 결정 요약과 날짜별 집계도 이미 보류됐으면 신호를 생략할 수 있습니다. 여기서 세는 재검 한 장과 사용자에게 표시하는 사유를 구별했습니다.

`backend/line_timing.py:64`는 사유를 판정 완료에, `backend/upgrade_comparison.py:78`은 알린 사유에 넣습니다. `integrations/gateway/commission.py:79–80`의 재검과 사람 확인 안내는 맞습니다. `docs/manual/administrator.md:658`, `docs/manual/line-connection.md:773`의 존댓말과 직접 라인 요청 제외도 맞습니다. 다만 ‘기본으로 받은 사진’이라고 단정하기는 어렵습니다. 방식이 손상되거나 원본 설정이 사라져도 같은 코드가 나옵니다(`watch.py:247–253`, `pass_stops.py:881–894`). `decision_reasons.py:69`도 같습니다. ‘완료 신호를 확인할 수 없는 사진’이 정확합니다.

`backend/tests/test_line_timing.py::test_an_inference_that_outlives_its_deadline_is_measured_to_its_end`(817–828행)는 0.1초 제한 뒤 0.4초 더 기다렸다가 추론을 풀고 50ms씩 100번 읽습니다. 늦게 끝난 점유 시간은 `line_timing.py:650–691`에서 별도 이벤트로 보내고 341행에서 갱신합니다. 바뀐 한 줄의 전후 차이는 사유 집합 원소 하나입니다. 이 시험은 폴더 감시를 통하지 않습니다. 두 변경에서 갱신 지연으로 가는 경로를 찾지 못했습니다. 기존 실패의 원인을 부하로 확정하지 않았습니다.

### R806 · 손상된 저장값

| 입력과 경로 | 읽은 결과와 한계 |
|---|---|
| 사진의 `reason, processingError, verdict, photoDigest, receivedAt, name`에 목록·객체·숫자·null·모르는 단어 | `stored_values.py:376–424`, `inspection.py:2532–2553`에서 형식이 틀리면 `stored_unreadable`로 읽고 남아 있는 불합격은 보존합니다. 숫자 시각, 선택 항목의 null, 이름과 사유·오류의 낯선 글은 통과합니다. 작성자의 `sound`(22–26행)는 이 경우를 실패로 보지 않으며 객체는 행렬에 없습니다. 불합격과 다섯 종류를 교차한 30건 및 Z67·68·76으로 따로 확인했습니다. |
| 원본·작은 사진·기억한 사진 | `photo_tiles.py:158–196,222–239`에서 두 해시를 각각 대조하고 글이 아닌 사유·오류는 해시 누락의 근거로 쓰지 않습니다. 해시가 아닌 값, 불일치는 거절합니다. null일 때 감시는 `snapshots.digest`가 남을 수 있습니다. 현재 일괄 검사는 Z68, JSON 자체를 읽지 못하면 Z75입니다. |
| 판정 기록과 사본 | `decision_records.py:804,897`은 이전 `photoHash`에 글 검사만 하고 `publication` 키를 직접 읽습니다. `live_copies.py:640–665`는 잘못된 두 해시를 버린 뒤 현재 파일로 사본을 찾을 수 있습니다(앞의 Z55). `inspection.py:784–790,821,5166–5186`에서 감시 중은 Z62, 종료 뒤 일괄 보류를 통과한 일부 누락은 `notCopied`와 `display_names.py:191–200`의 장수로 나옵니다. 전부 읽을 수 없으면 409와 기록을 읽지 못했다는 문장입니다. |
| 접수 방식과 기록의 `withoutSignal` | `watch.py:247–253`에서 정상 설정의 `publication`이 목록·객체·숫자·null·잘못된 글이면 모두 신호 없음입니다. `pass_stops.py:872–876`은 불리언이 아니면 검사에 묻습니다. 설정 전체가 null·빈 객체면 Z66입니다. |
| 기다림·중지·감시 회차 | `inspection.py:1080–1099,1595`에서 행의 시각은 `moment`로 검사합니다. `watch.py:112–153`은 재시작 때 서명·시각·시도 횟수·완료 표시 등을 정리합니다. `watch_journal.py:148–173`에서 세 장수는 정수 범위를, `watch_progress.py:124–169`에서 시간은 달력 범위를 확인합니다. 집계 순서·일부 필드·실행 중 쓰는 원값은 Z69–74·78입니다. |

### 기존 시험의 변경

- `test_crosscheck_explain_round3_2026_12_22.py:56–61`은 파일을 바꾼 동안의 성공을 세 주소에서 409와 `photo_changed` 확인으로 바꿨습니다. Z26의 새 계약에 맞고 복원 뒤 성공 확인도 남습니다.
- `test_long_copy.py:3,13–20`은 임의의 글을 파일과 다른 유효한 SHA-256으로 바꿨습니다. 잠금 중 기다렸다가 스냅숏 해시를 얻는 조건은 같습니다.
- `test_review_verdict_third_2026_12_19.py:248–253`은 실제 이름 바꾸기로 넣습니다. 백업 중 불합격이 합격 폴더에서 빠진다는 검증은 유지되고 기본 방식은 이 사례에서 빠졌습니다.
- `test_upgrade_opinions_corpus.py:4,116–117,125`는 해시 모듈, 설명, 준비 사진으로 `ledger.photoHash` 교체, `recordsPhotoDigests` 삭제입니다. 판정·복사 단언은 같고 이전 기록과 현재 설정이 섞인 상태, 장부와 파일의 불일치는 더 이상 다루지 않습니다. ‘이름과 번호만 바꾼다’는 도우미 설명은 낡았습니다. 11건은 12월 22일 자료 두 종류입니다.
- `test_watch_intake_2026_12_30.py:16–19,33–46`은 **약해졌습니다**. 상태 조회 503이라는 설명과 달리 모든 `reached`의 HTTP 오류 중 코드가 `record_file_in_use` 또는 `upgrade_check_running`이면 주소와 상태 번호를 확인하지 않고 제한 시간 안에 다시 묻습니다. 즉시 실패하던 다른 응답도 사라질 수 있습니다. 네 번째 수정의 변경 설명 표에는 이 항목이 없습니다.
- 별도로 `test_crosscheck_watchintake_third_2026_12_31.py`는 Z46·Z52의 표시만 뺐습니다.

### Z61–Z64와 추가 발견

사례 이름은 `backend/tests/test_crosscheck_watchintake_fourth_2027_01_01.py`의 `test_z번호_`로 시작합니다. 재현 준비와 대조가 끝난 뒤 마지막 단언의 실패만 예정된 실패로 받습니다.

| 번호 · 등급 | 위치 | 입력 → 관찰 결과와 필요한 동작 |
|---|---|---|
| Z61 MAJOR | `held_now.py:194–212,388–418`, `waiting_records.py:143–166,313–314` | 이전 두 검사의 모델·입력·설정·시작 시각이 같고 첫 검사는 이름 바꾸기, 다음은 기본입니다. 도착 시각을 뺀 근거가 같아 첫 검사 한 건이 둘을 대표합니다. 닫힘은 둘째 사유도 잠금, 열림은 둘째가 보류 목록에서 빠집니다. 신호를 모르면 검사별로 물어야 합니다. 시작 시각까지 같아야 하는 좁은 조건입니다. |
| Z62 MEDIUM | `inspection.py:683–690,784–790`, `live_copies.py:809`, `operations_status.py:600` | 판정 직후 결과 해시가 목록으로 손상되면 감시는 계속되지만 파일이 어느 폴더에도 없고 `copied=1`입니다. 복사 대기와 상태 경고도 없습니다. 서버 로그 밖에도 해당 사진과 미복사 사유를 남겨야 합니다. 판정 행은 남습니다. |
| Z63 MEDIUM | `pass_invariant.py:26–49`, `inspection.py:1133–1164,2501–2509`, `field_evidence.py:506–508` | 닫힌 잠금에서 배정 근거 없이 먼저 재검으로 바뀐 합격 후보는 `hold_pass`를 건너뛰어 `pass_candidate_held`가 남습니다. 같은 기본 방식의 이전 합격은 신호입니다. 새 후보도 신호를 먼저 밝혀야 합니다. 이미 보류되지 않은 OK까지 항상 이렇지는 않습니다. |
| Z64 MEDIUM | `carried.py:2820–2851` | 대조 성공 직후 다음 대조가 필요해지면 실패 기록도 진행 정보도 없는데 503 `upgrade_check_failed`가 나옵니다. 재시도 가능한 `upgrade_check_running`이어야 합니다. 성공과 다음 변경의 순서를 제어했습니다. |
| Z65 MAJOR | `pass_stops.py:883–900` | 이전의 이름 바꾸기 설정을 읽고 같은 경로·아이노드·크기·수정 시각으로 기본 설정을 되쓰면 새 조회도 신호가 있다고 봅니다. 파일 내용이 달라졌으므로 신호 보류여야 합니다. 메타데이터를 보존한 덮어쓰기이며 제품 복원기가 항상 이 상태를 만든다는 뜻은 아닙니다. |
| Z66 MAJOR | `watch.py:247–253`, `stored_values.py:275`, `pass_stops.py:872–895` | 장부가 감시라고 말하는 이전 합격에서 검사 설정의 `watch`가 null 또는 빈 객체입니다. 일반 검사처럼 읽어 닫힘은 잠금만, 열림은 복사 판정에 합격을 줍니다. 방식을 확인하지 못하면 재검이어야 합니다. |
| Z67 MAJOR | `stored_values.py:118,376–412`, `inspection.py:2532–2553` | OK에 모르는 사유 또는 도착 시각 -1, 10¹³을 넣으면 사진 판독기가 OK를 유지합니다. 알려지지 않은 사유와 달력 범위 밖 시각은 읽을 수 없는 기록으로 보류해야 합니다. 출하 잠금을 통과했다는 관측은 아닙니다. |
| Z68 MAJOR | `stored_values.py:386–392`, `photo_tiles.py:170–193` | 해시를 기록하는 업로드의 `photoDigest=null`은 사진 요청에서 409인데 같은 행의 판독 결과는 OK입니다. 현재 판의 필수 해시 누락도 재검으로 읽어야 합니다. |
| Z69 MAJOR | `watch.py:395–403`, `watch_progress.py:155–164` | 미판정 2장의 시각이 -1과 정상값이면 SQL 최솟값 하나만 검사해 정상 사진의 300초 초과까지 사라집니다. 유효 시각 중 최솟값이어야 합니다. |
| Z70 MAJOR | `watch_progress.py:124–146` | 끝난 900초 대기의 시작이 글이거나 초가 10³⁰⁰이면 뒤의 정상 400초 대기가 기록되지 않습니다. 잘못된 쌍은 다음 정상 초과에 자리를 내줘야 합니다. 작성자 사례는 새 길이가 더 깁니다. |
| Z71 MAJOR | `watch_journal.py:123–126`, `watch.py:474–478` | 접수 번호가 최대 64비트 정수이면 재시작을 통과하고 다음 +1이 실수가 되어 표 번호 생성이 끝납니다. 표의 번호 범위를 확인하고 남은 표에서 복구해야 합니다. |
| Z72 MAJOR | `watch.py:117–118,555–581` | 중단된 복사의 `keeping`에서 파일명과 해시는 맞고 마지막 연결 표시만 목록·객체이면 시작 검사를 통과해 SQLite 바인딩에서 감시 회차가 끝납니다. 세 항목을 모두 검사하고 확보한 파일을 살려야 합니다. |
| Z73 MEDIUM | `watch.py:1242–1248`, `watch_journal.py:165–169`, `inspection.py:2882–2883` | 표시 대기 장수가 ‘[]’, ‘{}’, ‘wrong’, -1이면 상태에 그 값이 그대로 들어갑니다. 셀 수 없음을 null로 보여야 합니다. |
| Z74 MEDIUM | `watch_journal.py:40–44,118–125`, `watch.py:131` | 기다리는 한 장의 `done=null`은 재시작 때 집계에서 먼저 빠진 뒤 대기로 복구됩니다. 첫 상태에서 확보 전 1장, 본 사진 0장입니다. 복구 후 세어야 합니다. |
| Z75 MAJOR | `photo_tiles.py:222–234`, `inspection.py:734,2532–2535,3739–3745` | 유효한 감시 사본과 해시 옆에 JSON이 깨진 결과를 두면 사진 읽기와 복사 폴더 계산에서 JSON 해석 예외가 납니다. 그 사진만 읽을 수 없다고 보류해야 합니다. 이전 형태의 최소 검사 파일에서 두 함수를 호출했습니다. |
| Z76 MAJOR | `inspection.py:2472–2476,2546–2552`, `inspection_counts.py:280–289` | 판정과 기준 판정이 모두 NG일 때 모르는 오류 단어 하나가 들어오면 재검으로 바뀝니다. 읽을 수 있는 불합격은 남겨야 합니다. |
| Z77 MAJOR | `held_now.py:318–332`, `inspection.py:3054` | 삭제 당시 기본 감시의 모델 합격 1장만 남은 요약은 잠금이 열리면 이전 합격 1장을 돌려줍니다. 원본이 사라져 같은 기록의 신호를 확인할 수 없으면 목록도 재검으로 세어야 합니다. |
| Z78 MAJOR | `watch.py:128,1391–1392,1701` | 실행 중 대기 행의 `due`가 null이면 다음 시각 비교에서 예외가 납니다. 시작 때와 같이 해당 행만 시각을 다시 잡아야 합니다. 작성자가 밝힌 실행 중 손상의 실제 예입니다. |
| Z79 MEDIUM | `decision_records.py:897`, `watch.py:247–253` | 폴더 등은 남고 `publication`만 없어진 감시는 완료 신호 검사에서 보류하지만 기록을 다시 만들 때 키 오류로 끝납니다. 재검 기록을 만들 수 있어야 합니다. |
| Z80 MEDIUM | `decision_records.py:804–809`, `stored_values.py:104–111` | 이전 `photoHash`가 ‘wrong’이면 유효한 결과 해시보다 그 글을 먼저 골라 새 기록도 틀립니다. 이전 해시도 같은 형식 검사를 거쳐야 합니다. |

### R814 · 공개판 기록과 되돌리기

12월 4일 `1eb724fa74`와 17일 `9613fe3bc0`의 `inspection.py`는 업로드·폴더에서 `_stage_photos`(444행, 863행)와 결과 저장(374행, 737행)을 거칩니다. 두 판 모두 `recordsPhotoDigests`와 `photoDigest`를 쓰지 않습니다. 감시 사진에는 당시에 이미 별도 해시가 있었습니다(`watch.py:31,110` 및 `32,158`). 따라서 일괄 검사는 표시가 없어서, 정상 감시는 확보한 해시가 맞아서 열립니다. 감시 사본 자체가 바뀐 경우까지 409가 없다는 보장은 아닙니다. 반대로 예전 일괄 검사는 현재 파일과 판정한 파일이 같은지 증명할 수 없습니다.

`test_published_photo_and_copies`는 각 공개 커밋에서 입력·판독·복사 함수를 꺼내 합성 사진을 접수합니다. 같은 재검 예측을 당시 방식으로 저장하고 현재 시험용 검사에 그 행과 감시 해시를 넣어 사진 목록, JPEG 미리보기와 판정 원본, 분류 복사, 감시 중 복사를 확인합니다. 되돌리기는 같은 행을 공개판 함수로 읽어 복사 폴더와 바이트를 대조하는 범위입니다. 이전 서버를 기동하거나 설치판 전체를 교체한 결과는 아닙니다. 복사의 주변 모듈과 프로젝트·장부는 현재 시험 환경을 썼습니다. 사람의 합격과 불합격 이력 대조는 앞의 12월 22일 말뭉치 실행입니다.

### 개발 서버 확인과 한계

모두 `mvr`에서 한 번에 한 실행으로 진행했습니다. 시작 직전에 부하가 40을 넘으면 pytest를 시작하지 않게 했습니다.

| 실행 · 시작 부하 | 통과 | 실패 | 예정된 실패 | 건너뜀 |
|---|---:|---:|---:|---:|
| 작성자 R812·R806 두 파일, 업그레이드 말뭉치, 세 번째 검토 · 35.92 | 179 | 1 | 20 | 0 |
| 네 번째 검토 첫 실행 · 35.72 | 35 | 6 | 32 | 0 |
| 미리보기 단언을 바로잡은 네 번째 검토 전체와 첫 묶음의 실패 한 건, `-p no:mv_free_apps` · 35.36 | 41 | 1 | 32 | 0 |
| 작성자의 실패 한 건만 다시 실행해 409 본문 확인 · 29.13 | 0 | 1 | 0 | 0 |

첫 묶음은 다음 네 파일입니다. 세 번째 검토의 Z46과 Z52는 표시 없이 통과했습니다.

- `backend/tests/test_completion_signal_before_the_lock_2026_12_31.py`
- `backend/tests/test_damaged_values_in_a_watch_2026_12_31.py`
- `backend/tests/test_upgrade_opinions_corpus.py`
- `backend/tests/test_crosscheck_watchintake_third_2026_12_31.py`

세 실행에서 같은 곳에서 실패한 사례는 `backend/tests/test_damaged_values_in_a_watch_2026_12_31.py::test_the_copy_round_takes_no_damaged_record_for_a_pass_and_copies_its_neighbours`입니다. 감시 종료 후 206행 분류 복사의 응답이 409였습니다. 첫 두 실행의 `raise_for_status`에서는 세부 코드가 출력되지 않았습니다. 단독 실행의 응답은 **409 `needs_review`**, “재검토가 필요한 사진을 확인하십시오.”였습니다. 플러그인을 끈 실행에서도 같은 사례가 같은 행에서 409를 받았습니다. 작성자가 보고한 조회 503과는 다른 지점입니다. 새 파일만 보면 통과 41건, 실패 0건, 예정된 실패 32건(Z61–80), 건너뜀 0건입니다. 두 공개판의 세 경로는 모두 통과했습니다.

**R806의 종료 뒤 분류 복사는 확인을 마치지 못했습니다.** 작성자 사례는 합격이던 행들을 직접 고친 다음 양옆 사진이 실시간 합격 폴더에 나타나면 감시를 취소합니다. 손상된 결과를 발견하면 `inspection.py:737` → `carried.py:2473–2510,2526–2566,2639–2658`에서 다시 대조합니다. 외부 변경을 다시 읽을 때에도 `carried.py:3075–3084`가 장부에 합격으로 남은 손상 행을 찾습니다. `photo_history.py:389,481–487`은 읽을 수 없는 합격에 `needsReview`를 붙입니다. 하나라도 있으면 `inspection.py:4968–4969,5099–5100`이 묶음 전체를 거절합니다. 이는 정상 이웃도 복사하지 않는 보수적 응답입니다. 두 검사 중 어느 줄에서 먼저 걸렸는지까지는 확인하지 못했습니다. 대조가 끝난 뒤에도 이때 일부 복사를 허용할지, 재검토를 먼저 요구할지 정해야 합니다. 기존 시험 206–210행이 기대하는 개별 누락 목록에 도달하지 못했습니다.

새 파일의 첫 실행은 JPEG를 돌려주는 화면용 응답(`inspection.py:3898–3932`)과 입력 BMP 파일을 그대로 비교한 검토자의 오류였습니다. 화면은 해당 BMP를 같은 크기로 그린 JPEG와, 판정 원본과 실제 복사본은 BMP 바이트와 비교하도록 고쳤습니다. 실패한 여섯 사례는 다음과 같습니다.

- `backend/tests/test_crosscheck_watchintake_fourth_2027_01_01.py::test_published_photo_and_copies[folder-04]`
- `backend/tests/test_crosscheck_watchintake_fourth_2027_01_01.py::test_published_photo_and_copies[folder-17]`
- `backend/tests/test_crosscheck_watchintake_fourth_2027_01_01.py::test_published_photo_and_copies[upload-04]`
- `backend/tests/test_crosscheck_watchintake_fourth_2027_01_01.py::test_published_photo_and_copies[upload-17]`
- `backend/tests/test_crosscheck_watchintake_fourth_2027_01_01.py::test_published_photo_and_copies[watch-04]`
- `backend/tests/test_crosscheck_watchintake_fourth_2027_01_01.py::test_published_photo_and_copies[watch-17]`

백엔드 전체, 알려진 다른 작업의 실패, 웹·브라우저·게이트웨이 실행, 실제 카메라와 현장 모델, 설치·복원·되돌리기 전체는 실행하지 않았습니다. 라인 시간 측정과 위의 변경된 이전 시험 중 말뭉치 이외 네 파일은 코드를 읽었습니다. 제품 파일은 바꾸지 않았습니다.

시작한 pytest 네 실행과 단독 실행의 디버거는 모두 종료했습니다. 작업·임시 폴더를 쓰는 프로세스를 조회했을 때 조회용 셸 한 개만 남아 있었고 별도 상주 작업은 없었습니다. `mvr --drop`으로 개발 서버의 두 폴더를 정리했습니다.
