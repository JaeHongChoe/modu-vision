# 라인 수정분 교차 점검 · 2026-12-23

**판정은 통합 보류입니다.** 서버가 게이트웨이의 촬영 미확인 요청에 합격을 답합니다. 불합격을 이미 받은 게이트웨이도 재시작 뒤 같은 부품에 재검을 쓸 수 있습니다. 재전송 응답과 웹훅에는 사람의 판정 이력이 실립니다. 시운전과 양산이 바뀌는 순간에 늦게 저장한 사진도 분리되지 않습니다.

검사한 제품은 `6e50565970744a30294b25a392211cd53505c407`입니다. 별도 서버 수정분은 합치지 않았습니다. R1~R3은 이 커밋에서 관찰한 **통합 선결 조건**입니다. 해당 코드가 이번 게이트웨이 작업으로 회귀했다는 뜻은 아닙니다. 아래 시험은 모의 카메라·PLC, 합성 사진, 대역 모델, 실제 HTTP 응답 모델과 저장소, 프로세스 안의 통신 대역을 썼습니다. 제품과 기존 시험은 고치지 않았습니다.

## 1. 재현한 결함

시험 이름 앞에 R1~R3은 `backend/tests/test_crosscheck_line_round_2026_12_23.py::`, R4~R10은 `integrations/tests/test_crosscheck_line_round_2026_12_23.py::`를 붙입니다. 모두 `xfail(strict=True, raises=Finding)`입니다. 준비 실패나 예기치 않은 예외는 일반 실패가 됩니다.

| 번호·심각도 | 관찰과 근거 | 시험 |
|---|---|---|
| R1 중대 | 게이트웨이와 같은 `capture=unproven`으로 합격 후보를 보냈습니다. 첫 답, 같은 키, 서버 인스턴스 식별자를 바꾼 뒤의 같은 키가 모두 합격입니다. 별도의 재검 건에 사람이 OK를 확정해도 재전송과 웹훅이 합격입니다. `backend/api/v2/line_inference.py:301–337,492–498,565–589` | `test_no_pass_on_wire[first/replay/restart]`, `test_a_person_cannot_release_a_line_pass[replay/notice]` |
| R2 중대 | 같은 요청의 원장에서 `source=api`와 결정 ID는 남지만 `capture`가 없습니다. `line_inference.py:492–498,533–538,480`은 이 필드를 받거나 기록하지 않습니다. 미확인 사진을 제외하는 함수에 필요한 사실이 기록 전에 사라집니다. | `test_line_photo_keeps_its_origin` |
| R3 중대 | 재검을 사람이 NG로 확정했습니다. 같은 키로 받은 HTTP 본문과 웹훅 전송 함수에 실제로 넘긴 본문에 판정 이력이 있습니다. 두 경로 모두 불합격 자체는 유지합니다. `line_inference.py:69,332–337,923–936`, `decision_records.py:150–152,1143–1175` | `test_confirmation_stays_on_server[replay/notice]` |
| R4 중대 | 부품 7의 불합격 워드를 쓰려는 순간 연결을 끊었습니다. 수신 원장에는 보낸 값 [2]와 미수신 상태가 있습니다. PLC가 같은 발생을 유지한 채 새 게이트웨이가 원장을 열면 오류 2, 결과 3, 빈 결정 ID를 씁니다. `integrations/gateway/gateway.py:1121–1126,1355,1440–1455,1595–1602`에서 복구에 쓰는 불합격은 메모리에만 있습니다. | `test_restart_before_plc_write` |
| R5 중대 | 첫 부품 시간 초과 → 둘째 불합격 2 → 첫째의 늦은 불합격 → 둘째 요청을 그대로 두고 통신 재연결. 두 번째 부품이 재검 3으로 바뀝니다. `gateway.py:1335–1365`는 현재 부품 확인 전에 마지막 불합격 한 칸을 덮어씁니다. | `test_late_first_reject_cannot_displace_second` |
| R6 중대 | 서버가 불합격을 답하고 사진을 inspected로 옮긴 후 중복 표시 파일을 읽을 수 없게 했습니다. PLC와 통지가 모두 재검이 됩니다. `gateway.py:1003–1012,1426–1437`에서 결과를 반환하기 전에 파일 조회가 실패합니다. | `test_spool_read_after_reject` |
| R7 중대 | 디스크 쓰기를 잠시 막고 통지 대기열을 채운 뒤 불합격을 제출했습니다. 쓰기를 풀어도 불합격은 없고 누락 수만 1 늘었습니다. 한도만 10,000에서 1로 줄였습니다. `integrations/gateway/mqtt_output.py:324–362` | `test_full_queue_keeps_reject` |
| R8 중대 | 같은 부품·발생의 재검과 불합격이 모두 저장된 뒤 발행을 시작해도 재검이 먼저 나갑니다. `mqtt_output.py:377–398`의 발행 순서는 저장 순번뿐입니다. 불합격을 알기 전에 이미 내보낸 재검은 이 시험의 대상이 아닙니다. | `test_reject_goes_first` |
| R9 중대 | 부품 8의 유일한 사진에 서버가 503을 답했습니다. 같은 PLC 요청을 유지한 채 서버가 복구되어 재시도에서 불합격이 나왔습니다. 같은 발생 토큰과 트리거 8이 있는데도 불합격 통지는 부품 번호가 비어 있고 PLC는 3입니다. `gateway.py:521–528,904–907,1223–1231`에서 원래 부품이 있던 재시도도 소속 불명 사진으로 처리합니다. 출처를 전혀 모르는 사진에 번호를 추정해서 붙여서는 안 됩니다. | `test_server_returns_while_same_part_is_held` |
| R10 중대 | 수집기가 앞 모드에서 받은 촬영 요청으로 전환 뒤 사진을 따로 저장하면 새 모드로 전송됩니다. 양산→시운전, 시운전→양산 모두 재현했습니다. 시운전 표시 파일이 깨져도 대기 사진이 양산으로 전송됩니다. `integrations/collector/collector.py:209–216`, `gateway.py:798–825,878–889`는 폴더의 시작 시점만으로 출처를 정합니다. | `test_late_photo_keeps_its_run[False/True]`, `test_damaged_marker_does_not_promote_trial_photo` |

통합 전에 서버의 첫 답과 재전송, 통지에서 합격을 차단하고 사람에 관한 필드를 제거해야 합니다. 게이트웨이는 부품·세션·발생과 결정 ID별로 불합격을 보존하고, 쓰기·재연결·발행 시 같은 부품의 앞선 재검보다 우선해야 합니다. 사진은 쓰는 시점에 원래 실행을 함께 남기고 읽을 때 확인해야 합니다. 출처가 불분명하면 분리해 두어야 합니다.

## 2. 처음 등록한 시험과 대조

`124a2a51c`의 23곳과 `7abf963db`에서 추가한 X1 한 곳의 엄격한 예상 실패 표시를 모두 지웠습니다. 원본은 `integrations/tests/test_crosscheck_line_2026_12_22.py`입니다. 이름이 같은 함수의 단언, 호출한 도우미, 서버 대역과 PLC 예제까지 대조했습니다.

| 항목 | 원래 관찰의 유지 여부 |
|---|---|
| X1 | 종료한 부품의 사진이 다음 토큰에 생기지 않는지 그대로 확인합니다. 실제 게이트웨이 사례의 결과 1 금지와 사진 해시 조건도 그대로입니다. 다만 지금은 모의 서버가 먼저 합격을 재검으로 바꿉니다. |
| X2 | 재시작과 오래된 응답 두 경우 모두 다음 사진이 생기지 않아야 합니다. 실패 진단에 쓰는 카운터 이름만 바뀌었습니다. |
| X3 | 디스크 부족, 읽기 전용, 쓰기 중 모두 첫 사진 승인 금지 그대로입니다. |
| X4 | **허용 결과를 넓혔습니다.** 빠른 카메라 시계 한 경우만 응답 대신 시간 초과와 서버 기록 0건을 허용합니다. 파일을 미리 격리하는 정책과 맞지만 실제 PLC 재검을 관찰하지 않고 시험이 직접 재검을 대입합니다. 나머지 두 경우는 응답을 요구합니다. |
| X5 | 자유 촬영·코드 카메라의 합격 금지와 안정 시간 미설정 거절, 점검 명령 단언은 같습니다. 합격 금지의 서버 대역은 X1과 같습니다. |
| X6 | 13워드 대신 전체 18워드를 읽습니다. 기한 전 합격 게시와 기한 후 첫 읽기의 배출 금지는 같습니다. 시험용 촬영 증거가 있습니다. |
| X7 | 재시작 뒤 이전 상태 거절, 두 번 읽는 사이 3→5→3에서 합격 금지를 유지합니다. 새 모의 PLC가 세션·발생도 올리므로 옛 2워드 장비와 같지는 않습니다. |
| X8 | **번호 소거를 번호 유지로 바꿨습니다.** 단계 3·받은 결과 1을 추가로 요구합니다. 다음 스캔 배출 0은 같습니다. |
| X9 | 단계 3 없이 재기동하거나 다음 번호로 바꿨을 때 마지막 통지가 합격이면 안 됩니다. 원래도 빈 통지를 허용했습니다. |
| X10 | 쓰기 실패·중복·기한 경과의 불합격 통지와 결정 ID 요구는 같습니다. 새 프로세스의 PLC 복구나 통지 순서는 보지 않습니다. |
| X11 | 결정 ID를 끝까지 보던 부분을 5~12로 제한했습니다. 추가 5워드는 ID가 아니므로 관찰 범위가 같습니다. |
| X12 | 다른 모델에 대한 합격 금지 문장은 같습니다. 이제 촬영 미확인이 모델 대조보다 먼저 작동합니다. 이 시험으로 모델 대조 자체의 회귀를 구별할 수 없습니다. |
| X13 | 늦게 읽은 한 코드와 통지 부품 번호 일치를 유지합니다. |
| X14 | 수신처 변경 때 누락 수와 대기 건수 동일·내용 변경 두 조건을 유지합니다. |
| X15 | 재접속 뒤 발행한 것에 합격이 없는지 봅니다. 원래도 첫 비합격에서 관찰을 중단합니다. 정정만 남는다는 주장은 이 시험이 보장하지 않습니다. |
| X16 | 응답을 둘로 나눌 때 전체 호출 제한을 그대로 봅니다. |
| X22 | 503 뒤 보관 수 0에서도 유일한 사진의 바이트가 남는지 같습니다. 재시도 후 부품 연결은 R9입니다. |
| X23 | 철회 전 전송 0건, 종료 뒤 서버 합격 없음은 같습니다. 종료 후 요청 자체가 없어야 한다는 단언은 없습니다. 서버 대역이 재검으로 바뀌어 오류를 가릴 수 있습니다. |
| SB-rc-line-1-1 | `80e121616`의 한글·공백 두 사례에서 엄격한 표시만 사라지고 같은 요청 키 정규식과 사진 한 장을 요구합니다. 혼합 이름과 긴 이름을 추가했습니다. |
| 받은 결과 7·프로그램 번호 8 | 설계 검토 `aa66d9873`의 D1은 문서입니다. 두 워드 시험은 `7c6fa65f7`에서 처음부터 일반 시험으로 들어왔습니다. **`b247831ee`의 `test_everything_else_is_unknown`은 정확히 한 행에서 다음 부품·재시작·프로그램 변경 때 추가 행 하나를 허용하도록 완화했습니다.** 첫 행의 미확인 사유와 서버 미통보는 유지됩니다. 추가 행의 내용은 이 시험에서 대조하지 않습니다. |

`integrations/tests/linesim.py:255`는 미확인 사진을 자체적으로 재검으로 답합니다. 검사 대상의 실제 서버와 다른 점입니다. `passed()`는 촬영·응답 근거를 갖춘 시험 대역으로 바뀌었습니다. 합격이 먼저 게시되어야 하는 X6·X7·X9·X11 등에서 그 조건은 여전히 실행됩니다.

## 3. PLC 주소와 수신 확인

16비트 명령 9워드, 상태 18워드입니다. 명령 7은 받은 결과(0 없음, 1 합격, 2 불합격, 3 재검), 명령 8은 프로그램 번호(0 미등록, 예제는 양산 1·시험 2)입니다. 받은 결과와 프로그램 번호를 시작·완료 표시 안에서 함께 갱신합니다. 응답의 상태 2가 결과이고 5~12는 결정 ID, 13~15는 세션·발생·단계, 16~17은 표시입니다.

| 방식 | 명령 | 상태 |
|---|---|---|
| Modbus 클라이언트 | HR 0~8 | HR 9~26 |
| Modbus 서버 | HR 0~8 | IR 0~17 |
| MC 이진·ASCII | D100~108 | D109~126 |
| XGT | %DB200~217 | %DB218~253 |
| EtherNet/IP 명시적 | ModuCommand INT[9] | ModuStatus INT[18] |
| EtherNet/IP 암시적 | 조립체 150, 18바이트 | 조립체 100, 36바이트 |
| OPC UA | Command UInt16[9] | Status UInt16[18] |

- `line_platform.py:16–17`이 폭을 정의합니다. `protocols.py`, `families.py:19–23`, 각 통신 구현, `linesim.py`, 점검 명령이 여는 실제 통신 경로와 설명서 6.1~6.2절이 위 값에 맞습니다. 정지 상태에서 점검 명령은 부품과 하트비트만 표시합니다(`doctor.py:446–461`). 실행 중에는 상태 파일과 수신 원장을 확인합니다. 통신 성공이 PLC 배선을 검증하지는 않습니다.
- **전체 정의가 한 곳에 모여 있지는 않습니다.** 필드 순서와 값은 `handshake.py:49–79`, `gateway.py:1118–1129`, 모의 PLC, 설명서 ST, `commission.st:101–131`에 각각 있습니다. 시운전은 별도 2/24워드로 HR·D 1000/1002, %DB2000/2004, TestRequest/TestReadback을 사용합니다. `commission_io.py:14–24`와 시운전 설명서 표가 일치합니다. `commission.py:233–242,318–324`는 받은 결과를 비교하고 프로그램 번호는 보고서에 기록만 합니다. 정해진 시험 번호인지 자동 검증하지 않습니다.
- **구형 PLC를 그대로 쓰면 안 됩니다.** 2워드만 바꾸고 나머지가 0이면 새 세션·발생·단계가 없어 검사가 시작되지 않습니다. 이전 HR 2, D102, %DB204에서 읽던 결과 블록은 새 명령과 겹쳐 이전 값이 남거나 새 상태의 일부만 보입니다. 별도 입력 영역은 앞부분만 읽거나 크기가 달라 연결이 거부될 수 있습니다. 7워드 중간판도 HR 7, D107, %DB214가 새 명령 7과 겹칩니다. 옛 상태가 남은 모든 조합이 안전하다는 보장은 없습니다. 구형 시험은 뒤 7워드가 0인 경우만 넣습니다. 설명서 6.2절대로 정지 후 양쪽을 함께 바꾸고 27워드를 초기화해야 합니다.
- 잘못된 수신값 1은 게이트웨이가 보낸 합격과 구분합니다. 불합격에 대한 수신 3은 자체 기한 만료일 수 있어 건수만 경고합니다. 수신값을 모르는 경우와 저장한 경우를 구분하며, 차이 보고 서버 경로는 이 커밋에 없습니다. 설명서 예제에는 결과 워드 1을 **입력하면** 배출 1을 결정하는 분기가 있습니다(538행). 이 버전의 게이트웨이가 그 상태를 만들어 냈다는 증거는 없습니다.

## 4. 확인된 보호 범위와 한계

- `gateway.py:973–977,990–1028`에서 현재 촬영 근거는 항상 없으며, SDK도 미확인 합격을 먼저 내립니다. 구형 서버의 합격 응답과 재시도, 기한 후 상태, 재시작 전 MQTT 대기열을 확인했습니다. 제품 게이트웨이가 직접 PLC 또는 MQTT에 합격을 새로 쓰는 경로는 찾지 못했습니다. 첫 HTTP 응답과 서버 웹훅은 R1입니다. 정렬 복사는 `backend/api/v2/inspection.py:2636–2658`에서 검사 실행의 사진과 분류 계획을 이용합니다. 라인 원장 자체를 곧바로 정렬 복사하는 경로는 찾지 못했습니다. 실제 정렬 폴더는 만들지 않았습니다.
- 촬영 미확인 값이 이미 있는 기록의 현장 근거 제외, 놓친 불량 유지, 학습·기준값 제외는 해당 함수에서 확인했습니다. HTTP에서 그 값이 저장되기까지는 R2가 남습니다. 서버 재시작은 요청을 처리하는 인스턴스 식별자를 교체했으며 운영 프로세스의 전원을 끄지는 않았습니다.
- 양산 원장은 `mes.decisions`의 `source=api`와 라인 키, 시운전은 `mes.commissioning_decisions`에 실행 번호 열과 `commissioningRun`을 남깁니다(`line_inference.py:474–480`, `line_commissioning.py:85–93`). 같은 형태의 모든 행에 명시적인 양산 여부가 있지는 않습니다. 이전 기록은 출처를 나타내는 열과 원래 표를 보존해야 합니다. `capture` 유무만으로 양산 여부를 판별할 수 없습니다.
- MQTT는 저장한 channel·run으로 보낼 주제를 고르며 수신 원장에도 run이 있습니다. 반면 수집기가 따로 쓴 사진에는 실행 번호가 없고 새 요청은 전송 시점의 클라이언트를 따릅니다. `held/`로 옮기는 정상 시작 절차는 기존 대기 사진에만 적용됩니다. 시운전이 끝날 때 미검사 사진도 `inspected/`로 이동하므로 폴더 이름으로 검사 완료나 양산 여부를 추론할 수도 없습니다.

## 5. 작성자가 추가로 고친 네 항목

| 항목 | 확인 결과 |
|---|---|
| 양산·시운전 분리 | 시작 때 대기 사진을 분리하는 동작을 다룹니다. 늦은 쓰기와 표식 손상은 R10입니다. |
| 점검 명령 두 옵션 | 각 명령을 별도 프로세스로 실제 호출합니다. `--send-again`은 거절 기록 삭제와 사진 보존까지, `--received-checked`는 처리 건수와 경고 해제까지 봅니다. |
| Linux 파일 이름 길이 | 한글 80자에 숫자와 확장자를 붙이고, 시작과 폐기 경로 모두에서 보내고 난 파일의 바이트 수를 확인합니다. |
| 웹 설명서 검사 두 곳 | `web/src/screens/help/manual.test.ts:427,1472`의 문자열을 전후로 바꿔 같은 분할·포함 조건을 파일 내용과 대조했습니다. 옛 제목은 뒤쪽의 pip install까지 포함해 실패하며, 옛 RTSP 이름은 코드·문서 양쪽에 없습니다. 바뀐 제목과 이름은 두 조건을 만족합니다. 웹 화면 변경은 없으며 Vitest를 직접 실행한 결과는 아닙니다. |

## 6. 보호 동작을 제거한 시험

저장소 밖에 검사 대상 커밋의 파일을 풀었습니다. 한 함수씩 원본을 먼저 돌리고 해당 보호만 없앤 뒤 같은 선택으로 다시 실행하고 원상 복구했습니다. 모두 mvl 단일 프로세스입니다. 함수 15개, 원본 43건 통과, 변형 시 23건 통과·20건 실패입니다. 양쪽 모두 엄격한 예상 실패와 건너뜀은 0입니다. 각 행에서 적어도 한 사례는 의도한 관찰 지점에서 실패했습니다.

| 시험 함수 | 제거한 보호 | 원본 통과 | 변형 통과 / 실패 |
|---|---|---:|---:|
| test_a_photo_file_never_passes_a_part | 촬영 근거가 없을 때 게이트웨이가 합격을 재검으로 내림 | 9 | 6 / 3 |
| test_photo_path_mode_reuses_an_old_photo | 등록 전부터 있던 파일 격리 | 1 | 0 / 1 |
| test_manual_ladder_interpreter_follows_every_result | 설명서 ST의 불합격 배출 | 1 | 0 / 1 |
| test_sample_ladder_starts_every_part_as_a_recheck | 매 스캔 배출 초기화 | 1 | 0 / 1 |
| test_ladder_scan_immediately_after_handoff | 같은 초기화를 실제 예제 실행에서 확인 | 1 | 0 / 1 |
| test_a_pass_is_returned_only_for_the_part_the_server_names | SDK의 모델·기준 누락 확인 | 1 | 0 / 1 |
| test_the_gateway_writes_a_pass_only_for_the_part_the_answer_names | 게이트웨이의 응답 부품 대조 | 1 | 0 / 1 |
| test_only_a_new_occurrence_starts_a_part | 새 발생 조건 | 6 | 3 / 3 |
| test_only_the_received_result_says_what_the_plc_took | 불합격을 재검으로 받았을 때의 계수 | 15 | 14 / 1 |
| test_a_count_nobody_took_is_not_zero | 거절 상태 항목 | 1 | 0 / 1 |
| test_a_crash_while_the_server_judges_leaves_the_photo_for_the_next_run | 파일 이름·내용 해시 요청 키 | 1 | 0 / 1 |
| test_photos_of_production_and_of_a_commissioning_run_never_mix | 시작 시 모드 분리 | 1 | 0 / 1 |
| test_a_photo_named_as_long_as_a_folder_can_hold_stops_nothing | 파일 이름 바이트 수 제한 | 1 | 0 / 1 |
| test_the_command_acknowledges_a_different_received_result | 수신 차이 확인 명령 실행 | 1 | 0 / 1 |
| test_what_the_server_refused_fails_until_it_is_sent_again | 재전송 명령 실행 | 2 | 0 / 2 |

**경미한 시험 공백**도 확인했습니다. 별도 사본에서 SDK의 다른 모델 거절과 게이트웨이의 중단 신호 전달을 각각 없앤 상태로 `test_wrong_model_echo`와 `test_closed_while_frame_read_is_pending`을 돌렸습니다. mvl에서 2건 모두 통과했습니다(예상 실패·실패·건너뜀 0, 미선택 39, `-p no:mv_free_apps`). X12는 촬영 미확인이 먼저 작동하고 X23은 서버가 합격을 답하지 않으면 잘못 보낸 요청도 놓칠 수 있습니다. 모델 대조는 촬영 변수 없이 SDK에서 직접 확인하고 중단은 서버 요청 수를 끝까지 대조해야 합니다.

### 보호를 없앤 사본에서 실패한 정확한 시험 ID

```text
integrations/tests/test_review_claude_line_2026_12_22.py::test_a_photo_file_never_passes_a_part[now-\ud569\uaca9]
integrations/tests/test_review_claude_line_2026_12_22.py::test_a_photo_file_never_passes_a_part[an hour ago-\ud569\uaca9]
integrations/tests/test_review_claude_line_2026_12_22.py::test_a_photo_file_never_passes_a_part[in an hour-\ud569\uaca9]
integrations/tests/test_review_claude_line_2026_12_22.py::test_photo_path_mode_reuses_an_old_photo
integrations/tests/test_review_claude_line_2026_12_22.py::test_manual_ladder_interpreter_follows_every_result
integrations/tests/test_review_claude_line_2026_12_22.py::test_sample_ladder_starts_every_part_as_a_recheck
integrations/tests/test_crosscheck_line_2026_12_22.py::test_ladder_scan_immediately_after_handoff
integrations/tests/test_client.py::test_a_pass_is_returned_only_for_the_part_the_server_names
integrations/tests/test_client.py::test_the_gateway_writes_a_pass_only_for_the_part_the_answer_names
integrations/tests/test_handshake.py::test_only_a_new_occurrence_starts_a_part[4-9-False]
integrations/tests/test_handshake.py::test_only_a_new_occurrence_starts_a_part[4-8-False]
integrations/tests/test_handshake.py::test_only_a_new_occurrence_starts_a_part[4-0-False]
integrations/tests/test_handshake.py::test_only_the_received_result_says_what_the_plc_took[own timer-\ubd88\ud569\uaca9]
integrations/tests/test_no_pass.py::test_a_count_nobody_took_is_not_zero
integrations/tests/test_no_photo_lost.py::test_a_crash_while_the_server_judges_leaves_the_photo_for_the_next_run
integrations/tests/test_no_photo_lost.py::test_photos_of_production_and_of_a_commissioning_run_never_mix
integrations/tests/test_no_photo_lost.py::test_a_photo_named_as_long_as_a_folder_can_hold_stops_nothing
integrations/tests/test_doctor.py::test_the_command_acknowledges_a_different_received_result
integrations/tests/test_doctor.py::test_what_the_server_refused_fails_until_it_is_sent_again[spool]
integrations/tests/test_doctor.py::test_what_the_server_refused_fails_until_it_is_sent_again[image]
```

## 7. 실행 기록

검사 대상 커밋 `6e5056597`에 시험만 더한 커밋은 `fe9e11c8e`입니다. 다음 표의 수는 재실행을 합치지 않았습니다. 6절의 사본 시험은 별도입니다.

| 실행 위치와 범위 | 통과 | 엄격한 예상 실패 | 실패 | 건너뜀 |
|---|---:|---:|---:|---:|
| mvl · 기존 라인 교차 점검 12월 22일 파일 | 41 | 0 | 0 | 0 |
| mvl · 기존 test_no_photo_lost.py 단독 | 34 | 0 | 0 | 0 |
| mvl · 기존 SB-rc-line-1-1 파일 | 5 | 0 | 0 | 0 |
| mvl · 새 게이트웨이 파일 | 0 | 9 | 0 | 0 |
| mvl · 새 서버 파일 | 0 | 8 | 0 | 0 |
| mvl · 새 서버 파일을 `-p no:mv_free_apps`로 재실행 | 0 | 8 | 0 | 0 |
| mvr · 아래 목록을 한 프로세스로 실행 | 270 | 17 | 1 | 0 |
| mvr · test_no_photo_lost.py 단독, `-p no:mv_free_apps` | 34 | 0 | 0 | 0 |
| mvr · test_no_photo_lost.py 단독, 기본 설정 | 34 | 0 | 0 | 0 |

개발 서버에서 실패한 ID는 `integrations/tests/test_no_photo_lost.py::test_a_photo_the_server_never_got_is_kept_and_inspected_later`입니다. 서버 복구 뒤 원래 시험이 5초 안에 불합격을 받지 못했습니다. 로컬과 개발 서버에서 파일 단독 실행은 모두 통과했습니다. 최초 시간 초과의 원인은 확정하지 못했습니다. 플러그인 차이나 제품 결함으로 세지 않았습니다. R9는 재시도 결과를 실제로 받은 뒤 부품 번호와 PLC 값을 확인하므로 이 시간 초과와 별개입니다.

로컬은 매번 단일 프로세스, 한 파일만 실행했습니다. 첫 라인 수집은 pymodbus가 없어 중단되어 임시 폴더에 의존성을 준비했습니다. 서버 시험을 작성하던 중에는 대역 응답에 검토용 사진을 보관할 조건이 없어 확정 경로에서 404를 받았습니다(통과 0, 엄격한 예상 실패 4, 실패 2, 건너뜀 0). 해당 두 ID는 `backend/tests/test_crosscheck_line_round_2026_12_23.py::test_confirmation_stays_on_server[replay]`와 `backend/tests/test_crosscheck_line_round_2026_12_23.py::test_confirmation_stays_on_server[notice]`입니다. 유효 점수가 있는 재검 사진으로 준비한 최종 시험은 위 두 실행의 결과가 같습니다. 개발 서버 최초 실행은 전용 가상 환경이 없어 수집 전에 종료했습니다. 저장소의 해시 고정 목록으로 이 작업 공간의 임시 환경을 만든 뒤 재실행했습니다.

개발 서버에서 선택한 파일과 함수는 다음과 같습니다. 같은 이름의 게이트웨이·서버 시험 파일은 `--import-mode=importlib`로 구분했습니다.

```text
integrations/tests/test_crosscheck_line_round_2026_12_23.py
integrations/tests/test_crosscheck_line_2026_12_22.py
integrations/tests/test_received_result.py
integrations/tests/test_handshake.py
integrations/tests/test_no_photo_lost.py
integrations/tests/test_no_pass.py::test_a_count_nobody_took_is_not_zero
integrations/tests/test_no_pass.py::test_a_plc_program_of_the_version_before_never_starts_a_part
integrations/tests/test_no_pass.py::test_one_decision_reaches_the_plc_the_state_file_and_the_notification
integrations/tests/test_no_pass.py::test_stored_passes_are_set_aside_and_the_rejects_beside_them_are_sent
integrations/tests/test_client.py::test_a_pass_is_returned_only_for_the_part_the_server_names
integrations/tests/test_client.py::test_the_gateway_writes_a_pass_only_for_the_part_the_answer_names
integrations/tests/test_doctor.py::test_the_command_acknowledges_a_different_received_result
integrations/tests/test_doctor.py::test_what_the_server_refused_fails_until_it_is_sent_again
integrations/tests/test_commission.py::test_a_good_reference_part_is_a_recheck_whatever_the_camera
integrations/tests/test_review_claude_line_2026_12_22.py::test_a_photo_file_never_passes_a_part
integrations/tests/test_review_claude_line_2026_12_22.py::test_photo_path_mode_reuses_an_old_photo
integrations/tests/test_review_claude_line_2026_12_22.py::test_manual_ladder_interpreter_follows_every_result
integrations/tests/test_review_claude_line_2026_12_22.py::test_sample_ladder_starts_every_part_as_a_recheck
backend/tests/test_crosscheck_line_round_2026_12_23.py
backend/tests/test_review_security_third_rc_line_1_2026_12_22.py
backend/tests/test_line_capture_evidence.py
backend/tests/test_line_commissioning.py
```

## 8. 실행하지 않은 범위와 정리

- 백엔드 전체, 통합 시험 전체, 브라우저·웹 빌드, 실제 모델 학습과 앞서 시간 초과한 학습 사례, 다른 브랜치의 GigE 두 사례, 설치·서비스 시험, 실물 장비와 배출기는 실행하지 않았습니다. 서버의 다른 수정 브랜치나 통합 후 결과도 판단하지 않았습니다. 화면은 변경하지 않았습니다.
- 이 작업에서 시작한 mvl·mvr·pytest, 점검 명령 자식 프로세스, 시험용 HTTP 서버, 임시 환경 설치 및 사본 시험 실행기는 모두 종료했습니다. 개발 서버 작업 폴더와 임시 폴더에 남은 시험 프로세스가 없음을 확인했습니다. `mvr --drop`으로 서버 사본과 임시 환경을 정리했고 로컬 사본도 삭제했습니다.

## 그 밖의 관찰

- 지정한 일곱 항목 밖에서 별도로 보고할 결함은 없습니다.
