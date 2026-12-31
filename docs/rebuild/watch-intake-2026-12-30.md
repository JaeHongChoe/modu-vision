# 폴더 감시의 접수와 판정 분리 · 2026년 12월 30일
R691a, R691b, R692. 서버 쪽입니다. 화면(R691c)은 `cf94d4521c`의 계약으로 만들어져 합쳐졌습니다. 그 뒤 바뀐 계약은 하나입니다: 운영 알림의 `type`에 `watch_behind`가 더해졌습니다(필드 추가나 삭제는 없음).

## 지금 지켜지는 것
- **접수는 판정을 기다리지 않습니다.** 폴더 확인은 판정과 다른 스레드에서 1초마다 하고, 완성된 사진을 자체 사본, 해시, 처음 확인한 시각과 함께 검사 폴더의 `intake.sqlite`에 남깁니다. 모델이 멈추거나 프로젝트와 장부가 잠겨 있어도 계속됩니다.
- **확보 한도는 `quietSeconds + 2 × (1초 + 폴더를 한 번 확인하는 시간)`입니다.** 시험은 모델, 프로젝트 잠금, 두 장부를 모두 붙잡은 채 사진 25장으로 확인합니다.
- **내용마다 한 장입니다.** 확보한 뒤 이름이 다시 쓰이면 둘 다 판정합니다. 확보하기 전에 바뀌거나 없어진 사진은 이름과 시각을 남기고 잃은 사진으로 셉니다. 언제 읽어도 `본 수 = 끝낸 수 + 중복 + 대기 + 잃은 수`입니다.
- **판정은 먼저 들어온 순서로 8장씩 가져갑니다.** 밀린 사진도 같은 검사를 거칩니다. 다시 켜면 이어서 하며 같은 내용을 두 번 판정하지 않습니다. 이전 `run.sqlite`를 되돌려 놓으면 기록에 없는 사진을 폴더에서 다시 접수합니다.
- **지연 알림의 기본 기준은 300초입니다**(프로젝트마다 60~86,400초). 가장 오래 기다린 사진이 기준을 넘으면 웹훅과 메일로 `watch_behind`를 한 번 보냅니다. 기준의 절반 아래로 내려가야 끝납니다.

## 예행 20분
개발 서버, 프로세서 3개, 시작 때 부하 35, 공용 순번 밖에서 실행, 라인 요청 없음(이번 판에서 닫힘). 폴더 2개에 3초마다 1장, 폴더마다 이름 100개를 60초 뒤 다시 썼습니다.

| | 들어옴 | 확보 | 판정 | 잃음 | 두 번 판정 | 확보까지 중앙값 / 95% / 최장 | 가장 오래 기다림 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 폴더 1 | 400 | 400 | 400 | 0 | 0 | 0.83 / 1.44 / 6.41초 | 6초 |
| 폴더 2 | 400 | 400 | 400 | 0 | 0 | 0.86 / 1.51 / 3.51초 | 1초 |

판정이 속도(폴더마다 분당 20장)를 따라가 300초 기준을 넘지 않았으므로 지연 알림은 나갈 일이 없었고 나가지 않았습니다. 알림의 시작, 한 번만 보냄, 끝, 다시 시작은 `test_watch_intake_2026_12_30.py`가 확인합니다. 응답 하나가 503 `record_file_in_use`였습니다.
**고객에게 알릴 것:** 들어오는 속도가 판정 속도보다 빠르면 사진은 잃지 않지만 대기가 계속 늘고 디스크를 씁니다. 화면의 분당 들어온 수와 끝낸 수를 비교하고, 판정하지 않은 부품은 합격으로 내보내지 않아야 합니다.

## 많은 파일이 한꺼번에 들어온 경우
3,000장을 한꺼번에 넣으면 모두 확보하는 데 107초(초당 약 28장, 부하 20~37)였고 한 번의 확인이 53초까지 걸렸습니다. 그만큼 한도가 늘며, 5초를 넘는 확인은 로그에 남습니다. 그동안 상태 조회 439회는 거절 없이 최장 0.07초였습니다. 끝낸 이름이 14,000개인 폴더의 확인은 중앙값 0.32초입니다.

## 오늘 요약의 `watchBehind`
`GET /home`이 입력 중단을 확인하려고 이미 읽은 감시 상태에서 만들며 따로 여는 파일과 잠금이 없습니다. 프로젝트 50개에 밀린 감시가 하나씩 있을 때 합계 0.27ms입니다(개발 서버, 부하 28~43, 7회 중앙값). 이때 응답 전체는 1.5~1.7초였고, 그 시간은 이 항목이 생기기 전부터 있던 검사 상태 조회입니다.

## 남은 것
- 두 번의 확인 사이에 덮어쓰거나 지운 파일, 지운 뒤 같은 파일 번호로 다시 만든 파일은 서버가 알 수 없습니다. 보내는 쪽이 사진마다 다른 이름을 쓰는 것이 확실합니다.
- 일시 정지 중에는 폴더를 보지 않습니다. 복원하거나 폴더의 볼륨이 바뀐 뒤의 첫 확인은 판정 담당이 하므로 그때까지 한도가 적용되지 않습니다.
- 새 알림 주소를 등록하면 이미 보낸 지연 알림이 한 번 더 갈 수 있습니다. `decision_records.configure`의 기존 동작이며 바꾸지 않았습니다.
- 기준 `23fd300615`에서도 실패했고 마지막 호스팅 실행에서는 실패하지 않은 사례(원인을 찾지 않음): `test_crosscheck_drift_round2_2026_12_22.py::test_assistant_copy_across_approval`, `test_copy_folders_follow_2026_12_23.py::test_a_reject_of_the_same_photo_elsewhere_takes_the_file_out[watch]`. 브라우저의 `evaluation-figures`와 `operation`(지정, 후보 검토) 사례는 기준과 `665c5aa4f8`에서 모두 실패했고, 그 뒤에는 다시 돌리지 않았습니다.

## 확인
- 마지막 코드 `9f0316b003`, 호스팅: 백엔드 173개 파일 7,495 통과, 예상된 실패 48, 건너뜀 9(52686702650), 웹(52685944516), 팀 13(52695111620). `1c35fd461d`, 호스팅: 브라우저 `watch-markers`, `watch-progress`, `operation-unprocessed`, `operations-retry` 29 통과(52684233645). `1c35fd461d`, 개발 서버(부하 23~88): 생성기 3개 최신, 호스팅이 거절하는 8개와 감시 파일 3개 191 통과, 예상된 실패 9. 두 커밋 사이에 서버 코드는 같습니다. 예행은 `3870f340c2`입니다.
- 하다가 찾아 고친 것: 멈춘 감시의 화면을 열어 두면 폴더를 고치고 다시 시작해도 한 번 더 멈췄습니다(`3870f340c2`, 시험 추가).
- 인자를 바꾼 함수의 대역을 `backend/tests`, `tests`, `integrations/tests`에서 찾았습니다: `_watch_source`(`crosscheck_held`, `storage_waits`), `admit_stopped`(`stop_numbers`), `scan`(`restored_passes`, `watch_intake`, `watch_rule_2026_12_23`), `watch_sources`(`operations_stage2`). 모두 위 호스팅 실행에 있습니다.
- 전체 백엔드 묶음(`run_backend_tests.sh`)은 돌리지 않았습니다.

# 교차 검증 Z1~Z25의 수정 · 2026년 12월 30일
독자의 기록은 `crosscheck-watchintake-2026-12-30.md`입니다. 독자의 사례는 모두 통과하며 예상 실패 표시가 남아 있지 않습니다.

## 규칙
1. **발견한 사진은 읽거나 복사하기 전에 행부터 저장합니다**(Z21). 이름을 새로 차지한 사진과 앞 사진의 유실도 한 번에 저장합니다. 사본도 이름을 먼저 적고 만들며, 멈춘 뒤에는 해시를 확인하고 이어받습니다(Z2, Z15).
2. **사본을 지울지는 `watch._let_go` 한 곳에서 정합니다**(Z16~Z20, Z25). 서버가 쓴 사본이고 다른 정상 사본이나 저장된 판정이 있을 때만 지웁니다. 나머지는 남기고 `keptCopies`로 셉니다. 시작 정리(`clean_spool`)도 해시로 확인된 것만 지우고, 폴더는 검사가 끝났을 때만 없앱니다. 같은 내용의 사진은 앞 사진의 파일을 해시로 확인한 뒤에만 건너뜁니다.
3. **확인할 근거가 없으면 판정하지 않습니다**(Z7, Z22, Z24). 해시가 다르면 `secured_copy_changed`(유실), 해시가 없으면 `kept_photo_unused`입니다. 다른 바이트의 해시는 장부에 들어가지 않습니다.
4. **판정 옆의 사진은 판정한 바이트입니다**(Z23). 이미지, 큰 보기, 조각, 화소 요청이 모두 파일을 확보 해시와 비교하고 다르면 409로 거절합니다.
5. **대기는 숨지 않습니다**(Z3, Z5, Z9~Z11, Z13). 한 실행 안의 시간은 뒤로 가지 않는 시계로 잽니다. 처음 확인한 시각은 판정할 때까지 그대로입니다. 기준을 넘긴 대기는 이미 끝났어도 다음 확인이 알립니다. 오류로 멈춘 감시의 사진도 화면에 셉니다.
6. **수는 한 시점의 것입니다**(Z4, Z6). 두 파일을 읽는 사이 넘어간 사진은 번호로 맞춥니다. 사진 파일은 쓰기 예약 밖에서 씁니다(Z8). 일시 정지 전의 오류는 복구 뒤 버립니다(Z12). 예행은 처리 오류를 따로 세고 바이트를 장부와 대조하며, 유실이나 오류가 있으면 0으로 끝나지 않습니다(Z14).

## Z1: 확보하기 전에 덮어쓴 완성 사진
완성 여부는 파일 자체로 압니다. BMP·WebP는 머리글의 길이, TIFF는 첫 디렉터리의 조각, PNG·JPEG는 끝 표시를 보고, 마지막 4 KiB가 모두 0이면 모른다고 합니다. 완성된 사진이 다음 확인에서 다른 내용이면 유실로 셉니다. 1600×1200 합성 사진 두 장면을 다섯 형식으로 64 KiB씩 쓰면서 중간 상태를 모두 확인했습니다.

| 쓰는 방법 | 중간 상태 | 0 확인이 없을 때 완성으로 오인 | 지금 오인 |
|---|---|---|---|
| 앞에서부터 늘어남 | 476 | 0 | 0 |
| 전체 크기를 먼저 잡고 앞에서부터 채움 | 476 | 362 | 0 |
| 전체 크기를 먼저 잡고 끝에서부터 채움 | 476 | 0 | 0 |
| 첫 조각 뒤 끝에서부터 채움 | 466 | 466 | 294 |

- 평범하게 쓰는 장비에서는 유실 수가 늘지 않습니다. 마지막 줄처럼 쓰거나, 크기를 줄이지 않고 앞 사진 위에 덮어쓰는 장비는 확인할 때마다 한 장씩 많이 셀 수 있습니다.
- **알 수 없는 경우는 0으로 세지 않습니다.** 윗부분이 검은 BMP, 아랫부분이 검은 TIFF, 끝 표시 뒤에 바이트가 있는 JPEG와 PNG, 길이를 적지 않은 BMP가 확보 전에 바뀌면 `lostUnknown`에 세고, 화면이 `이름 바꾸기`와 `완료 표시`를 알립니다. 전체 크기를 먼저 잡는 장비는 저장 중에 확인되면 이 수가 늘어납니다. 서버가 두 경우를 구별할 수 없기 때문입니다.
- 저장을 마친 사진을 제자리에서 고치는 프로그램은 유실 한 장으로 셉니다. 뒤에 덧붙이기만 하면 세지 않습니다.
- 비용: 개발 서버(부하 21~23, 4회 중앙값, 두 번의 확인을 합한 한 장당 시간). 완성으로 보인 새 파일만 한 번 더 읽습니다.

| 사진 | 확인 없음 | 확인 있음 | 확보 속도 |
|---|---|---|---|
| 5.0 MB | 72.1 ms | 72.5 ms | 분당 832 → 827장 |
| 25.1 MB | 118.7 ms | 123.0 ms | 분당 505 → 488장 |

차이는 같은 조건을 되풀이했을 때의 흔들림(67~75 ms, 113~135 ms)보다 작습니다. 파일은 서버의 디스크에 막 쓴 것이므로, 네트워크 폴더에서는 한 번 더 읽는 시간이 그대로 더해질 수 있습니다. 네트워크 폴더에서는 재지 않았습니다.

## 바뀐 계약
- `WatchProgress`에 `lostUnknown`, `keptCopies`, `lateSince`, `lateSeconds`(모두 없을 수 있음). `replacedPhotos.recent[].cause`에 `changed`. 이유 코드 `secured_copy_changed`. 사진 요청의 409 `photo_changed`는 `content` 없이 물어도 나올 수 있습니다.
- `intake.sqlite`: `arrivals`에 `keeping`, `ticket`, `whole`, `ends`, `unknown`, `intake`에 `given`, `unknown`, 표 `watch_kept`. `run.sqlite`: 표 `watch_waits`. 열 때 스스로 더해지며 이전 파일을 그대로 읽습니다.
- 다른 작업과 겹칠 수 있는 파일에서 손댄 함수: `inspection.py`의 `pending_rows`, `_watched_rows`, `work`, `record_stopped`, `watch_control`, `inspection_image`. `operations_status.py`의 `behind_notices`, `queue_alerts`, 새 `_queue`. `decision_records.py`의 `derive`(조건 하나). 새 `image_cache.judged`를 `photo_tiles.py`와 `photo_pixels.py`가 부릅니다. `decision_reasons.py`와 `pass_stops.py`에는 코드 하나씩입니다.

## 독자가 다시 볼 것
- **`test_withdrawn_marker`의 기대를 바꿨습니다.** Z5 행은 두 동작을 모두 허용했고 사례는 접수 전으로 되돌리는 쪽이었습니다. 정해진 규칙은 확보한 사진이 그 상태로 남아 판정되는 것입니다(표시 대기 0, 대기열 1, 처음 시각 유지). 같은 까닭으로 `test_watch_intake.py`와 `test_watch_replaced_photos.py`의 완료 표시 회수 사례도 바꿨습니다.
- 규칙 2 때문에 `test_watch_replaced_photos.py`의 두 사례를 바꿨습니다. 아무도 모르는 파일과, 너무 커서 쓰지 못한 사본은 이제 남습니다.
- `test_watch_rule_2026_12_23.py`는 `기본` 방식에서 확보 전에 바뀐 파일의 대기 시각을 처음 확인한 시각으로도 찾습니다. 한 행은 사진 하나에만 씁니다.
- 중단 시험은 이제 서버가 원본을 읽었는데 행이 없으면 실패하고, 멈출 때 있던 온전한 사본이 다음 시작에서 모두 없어지면 실패합니다. Z25는 두 사진이 함께 대기열에 있는 순서로 확인합니다. G에 적힌 빠진 사례(Z3~Z6, Z8~Z14)를 `test_watch_intake_2026_12_30.py`에 더했습니다.

## 스스로 찾은 것
- **W1, 고치지 않음.** 판정 뒤에 검사 파일이 바뀌면, 판정별 복사(`copy_watch_results`)와 결과 내보내기는 바뀐 파일을 그 판정의 폴더에 넣습니다. 화면의 사진과 달리 확보 해시와 비교하지 않습니다. 코드를 읽고 찾았고 사례는 만들지 않았습니다. 이 작업의 범위 밖입니다.
- **W2, 고치지 않음.** 올리기와 폴더 검사는 확보 해시를 따로 두지 않아 Z23의 거절이 적용되지 않습니다.
- **W3, 고침.** 이전 파일에서 옮긴 대기 사진의 번호가 접수 번호보다 앞서 본 수를 하나 많게 셌습니다(`watch_journal._agree`).
- **W4, 남음.** 서버 시계가 앞으로 뛰면 대기 시간이 그만큼 길게 보입니다. 알림이 이르게 나올 수 있으나 늦지는 않습니다.
- **W5, 남음.** 기준을 넘긴 사진이 있는 감시를 사람이 중지하면, 중지 전 마지막 5초 안에 넘긴 대기는 알리지 않을 수 있습니다.
- **W6, 남음.** 이미 끝낸 이름에 크기와 시각이 같은 파일이 다시 오면 같은 사진인지 먼저 읽어 비교합니다. 그 사이에 서버가 멈추고 파일도 떠나면 그 파일을 새로 본 기록은 없습니다.
- **W7, 남음.** 서버가 사본을 쓰는 중에 꺼지면 쓰다 만 파일이 남아 `keptCopies`에 하나로 셉니다. 손상된 사본과 구별할 근거가 없어 지우지 않습니다.
- **W8, 고침.** Z23의 확인은 사진을 보여 줄 때마다 검사 파일을 읽어, 다른 쓰기가 그 파일을 잡고 있으면 사진도 기다렸고, 확보 해시 열이 없는 파일에서는 오류가 났습니다. 이제 목록을 읽을 때 판정이 끝난 사진의 확보 해시를 함께 기억합니다(`photo_tiles.recorded_digest`). `remember_predictions`는 열린 검사 파일을 함께 받습니다. 넓은 시험에서 찾았습니다.

## 확인
마지막 코드는 `3cca734d6c`입니다. 전체 백엔드 묶음(`run_backend_tests.sh`)은 돌리지 않았습니다.

- **호스팅, 백엔드 200개 파일**(`3cca734d6c`, 52755640747): 9,639 통과, 실패 3, 예상된 실패 81, 건너뜀 25.
  - 둘은 기준 `a7eee0911d`에서도 같은 까닭으로 실패합니다(개발 서버에서 확인): `test_long_status.py::test_status_reads_the_watch_after_a_commit`(시험의 파일에 `arrivals` 표가 없음), `test_one_verdict_at_every_exit.py::test_every_way_out_has_a_row`(`held_now.model_stops`의 행이 없음).
  - 하나는 `test_watch_intake_2026_12_30.py::test_a_watch_that_is_behind_is_told_once_without_a_page_and_again_after_it_caught_up`입니다. 검사 상태 조회가 한 번 503을 답했습니다. 개발 서버에서 32번(프로세스 4개, 부하 23~29) 되풀이해 모두 통과했습니다. 호스팅에서 프로세스 하나로 그 파일 전체를 다시 돌린 실행도 78개 모두 통과했습니다(52782257214). 원인은 밝히지 못했습니다. 위 첫 예행에서도 503이 한 번 있었습니다.
- **호스팅, 화면:** 웹 형식·문법·단위 시험·빌드 통과(`972b08ecfc`, 52728997292, 그 뒤 웹 변경 없음). 실제 서버와 브라우저 8개 파일 46 통과, 실패 1(`3cca734d6c`, 52773535752), 팀 `watch-limit` 1 통과(52777887251). 실패한 `page-numbers`의 N1은 기준에 있는 `ea497243ef`가 바꾼 문구를 시험이 따르지 않은 것입니다.
- **개발 서버:** 호스팅이 거절하는 8개 파일 160 통과, 예상된 실패 9(`3cca734d6c`, 부하 25~44). 감시 파일 2개 125 통과, 사진을 보여 주는 코드를 이름으로 쓰는 28개 파일 2,228 통과, 예상된 실패 7, 사진 조각·접수 속도·드문 판정 272 통과(부하 16~25). `test_model_files_unreadable_2026_12_27.py`의 `test_neighbour_and_replacement`는 기준에서도 실행마다 다른 경우가 실패합니다(기준 3개, 이 가지 1개). 생성기 3개는 `23552eb189`에서 최신이었고, 그 뒤 요청·응답 모델은 바뀌지 않았습니다.
- **기대를 바꾼 시험 하나 더:** `test_inspection_throughput_equivalence.py`는 처음 본 사진 6장에 저장 6번을 기대했습니다. 규칙 1 때문에 읽기 전에 행을 먼저 저장하므로 12번입니다.
- **수정을 하나씩 뺀 확인**(개발 서버, 부하 14~21, 수정이 모두 있을 때는 통과). 처음에는 사본 보관을 빼도 아무 사례도 실패하지 않아 `test_a_queued_copy_with_other_bytes_is_recorded_as_lost_and_stays`를 더했습니다.

| 뺀 수정 | 실패한 내 사례 |
|---|---|
| 읽기 전에 행을 저장(Z21) | 3개 중 2 |
| 증명되지 않은 사본 보관(Z16~Z18) | 2개 중 2 |
| 시작할 때의 정리(Z19) | 4개 중 1 |
| 확보 해시가 없는 사진(Z22) | 4개 중 4 |
| 판정 옆의 사진(Z23) | 2개 중 2 |
| 함께 기다리는 같은 사진(Z25) | 2개 중 2 |
| 덮어쓴 완성 사진(Z1) | 2개 중 2 |
| 알 수 없는 사진(Z1) | 10개 중 10 |

Z20과 Z24, 그리고 Z3~Z14는 이렇게 하나씩 빼 보지 않았습니다. 독자의 사례가 확인합니다.

**예행 20분**(`972b08ecfc`, 개발 서버, 부하 19~31, 공용 순번 밖, 폴더 2개에 3초마다 1장, 이름 100개를 다시 씀). 그 뒤에 바뀐 서버 코드는 사진 표시(W8)뿐입니다.

| | 들어옴 | 확보 | 판정 | 잃음 | 두 번 판정 | 알 수 없음 / 보관한 사본 | 확보까지 중앙값 / 95% / 최장 | 가장 오래 기다림 |
|---|---|---|---|---|---|---|---|---|
| 폴더 1 | 400 | 400 | 400 | 0 | 0 | 0 / 0 | 0.80 / 1.41 / 2.13초 | 2초 |
| 폴더 2 | 400 | 400 | 400 | 0 | 0 | 0 / 0 | 0.82 / 1.56 / 1.99초 | 1초 |

장부와 다른 바이트로 판정한 사진과 처리 오류는 0입니다. 예행의 관찰자가 검사 파일을 한 번 열지 못했습니다. 첫 확인이 파일이 생기기 전이었던 것으로 보이나 시각이 남지 않아 확인하지 못했습니다. 서비스의 오류는 아닙니다.

- **인자를 바꾼 함수의 대역:** `secure`, `_drop`, `admit_portion`, `_admit`, `_read_secured`, `snapshot`, `scan`, `scan_folder`, `digest_now`의 대역을 찾았고, 그 파일은 모두 위에서 돌렸습니다(`crosscheck_perf_round2`, `crosscheck_watchintake`, `watch_intake`, `watch_intake_2026_12_30`, `watch_replaced_photos`, `watch_rule`). `remember_predictions`의 대역은 없습니다.
- **본 화면:** 운영 현황과 검사 화면의 `알 수 없음`, `보관한 사본`, `멈춘 감시` 알림을 1366×768과 1920×1080에서 보았습니다.

# 두 번째 검토 Z26~Z42의 수정 · 2026년 12월 31일
독자의 기록은 `crosscheck-watchintake-2026-12-30.md`의 "두 번째 검토"입니다. Z30의 세 사례를 뺀 모든 표시를 지웠습니다.

## 찾은 것마다 한 줄
- **Z26, Z27, Z38.** 판정과 함께 나가는 사진은 `image_cache.judged_bytes` 한 함수가 내줍니다. 판정할 때 남긴 해시와 같은 바이트이거나 거절입니다. 감시의 복사, 업로드와 폴더 한 번 검사의 복사와 내보내기, 보고서의 작은 사진이 모두 씁니다. 세 검사 모두 모델에 들어간 바이트의 해시를 `inspection_evidence.record_digest`에서 남깁니다. 만들지 못한 복사는 결과의 `notCopied`에 이름과 까닭으로 나오고, 감시에서는 지금의 복사 실패처럼 감시가 멈춰 알립니다. `live_copies.py`에서는 `_digests`의 조건 하나만 바꿨습니다.
- **Z28.** `photo_tiles._identity`: 기억한 내용은 지금의 기록 파일에만 속합니다.
- **Z29.** `photo_tiles.recorded_digest`: 해시를 남기는 판에서 판정했는데 해시가 없으면 사진도 복사도 없습니다(409).
- **Z30.** `기본`으로 받은 사진은 스스로 합격하지 않습니다. 조건은 `pass_stops`의 `completion_signal`, 까닭은 `no_completion_signal`(`watch.without_signal`)입니다. 감시를 시작하는 화면과 합격 안내에 한 문장씩 넣었습니다.
- **Z31, Z36.** `watch._ensure_publications`: 두 열과 기다리는 행의 번호를 한 번에 저장합니다.
- **Z32, Z40.** `watch_journal._agree`: 두 파일을 열 때 번호로 맞춥니다. 검사 파일이 모르는 사진은 다시 기다리거나 이름과 시각이 있는 유실이 되고, 둘 다 아는 사진은 한 번만 셉니다.
- **Z33.** 새 이름으로 알아본 같은 파일은 처음 확인한 시각을 그대로 가집니다(`watch.py`).
- **Z34.** 끝낸 이름에 다른 내용이 보이면 읽거나 비교하기 전에 그 관찰을 저장합니다(`arrivals.returned`).
- **Z35.** 쓰기나 닫기 오류 뒤의 사본은 이름과 해시로 확인해 이어받거나 보관합니다(`watch_intake.secure`, `watch._keep`).
- **Z37.** 예행은 대조할 장부가 없으면 실패합니다(`watch_rehearsal.py`).
- **Z39.** 보관 폴더가 없는 것이 확인되면 `keptCopies`는 0입니다(`watch.clean_spool`).
- **Z41.** 한 실행 안에서 지난 시간은 단조 시계로 잽니다(`watch._Clock`).
- **Z42.** 기록된 기준 초과는 감시가 먼저 끝났어도 한 번 알립니다(`operations_status._watch_source`).
- **G.** `test_watch_rule_2026_12_23.py`는 앞선 행이 바로 그 파일이고 크기가 줄지 않았는지 다시 확인합니다.
- **자라는 파일의 첫 시각(호스팅에서 찾음).** 쓰는 쪽이 파일을 처음부터 다시 쓰면 먼저 비웁니다. 그 순간을 본 확인은 크기가 줄었다는 이유로 다른 사진으로 여겨 유실 하나를 더 세고 시각을 새로 적었습니다(`watch._gone_before_secured`). 이제 완성된 사진이 아니었다면 시각을 그대로 두고 `lostUnknown`으로 셉니다. 완성된 사진이 비워지면 전처럼 유실입니다.
  - 조용한 시간을 기다리는 파일: 같은 일이 한 길 더 있었습니다. 확인 간격이 조용한 시간보다 길면 계속 자란 파일도 다른 사진으로 여겼습니다. 앞부분이 그대로면 이제 같은 파일입니다. 남는 한계: 확인 간격이 그렇게 길고, 바로 그 확인이 비워진 순간을 만나면 여전히 다른 사진으로 셉니다.
  - 완료 표시를 기다리는 파일: 표시가 없던 파일에는 시각이 없습니다. 표시를 거둔 동안에도 첫 시각은 그대로입니다. 사본을 만들지 못한 사진은 표시가 다시 생기면 같은 사진인지 알 수 없으므로, 앞 사진은 자기 첫 시각과 함께 유실로 적고 새 사진의 시각을 새로 적습니다. 기존 규칙이며 바꾸지 않았습니다.
- **알 수 없음으로 센 정상 사진(R788, 호스팅에서 찾음).** 잘못은 시험이 아니라 제품에 있었습니다. 폴더 확인이 파일의 크기를 읽은 뒤 내용을 읽기 직전에 쓰는 쪽이 이어 쓰면, 서버는 앞부분의 특징(`ends`)을 남기지 않았습니다. 다음 확인은 그 파일이 자랐다는 것을 증명하지 못해 `lostUnknown`을 1 늘렸고, 사진은 끝까지 저장된 뒤 정상으로 판정됐습니다. 이제 같은 파일이 더 커진 경우에는 그때 있던 부분의 특징을 남깁니다(`watch_intake.whole_digest`). 크기를 읽은 때와 내용을 읽은 때 사이에 더 큰 다른 사진이 같은 파일에 덮어쓰였다면 알아볼 수 없습니다. 두 확인 사이에 덮어쓴 사진과 같습니다.
  - `lostUnknown` 1의 뜻: 다섯 사진 가운데 쓰는 도중에 확인을 만난 한 장이며, 그다음 확인에서 셌습니다. 어느 형식이었는지는 호스팅 기록에 남지 않았습니다.
  - R784와 원인이 같지 않습니다. 둘 다 쓰는 도중의 파일을 다른 사진으로 여긴 것이지만, R784는 비워진 순간의 크기 비교(`_gone_before_secured`)이고 R788은 읽지 못한 앞부분(`whole_digest`)입니다.

## 쉬는 프로젝트와 감시(`9655fc8228`과 합침)
- `queue_alerts`는 감시가 하나라도 있으면, 끝났지만 알리지 않은 기준 초과가 있을 때도, 다음 회차에 다시 묻게 합니다. 알린 뒤에는 쉽니다. 프로젝트 파일이 바뀌지 않아도 시간만으로 지연 알림이 나갑니다.
- 폴더를 보는 일은 감시마다 따로 도는 확인(`watch_looks`)이 하며 `at_rest`를 묻지 않습니다. 사진 도착, 완료 표시, 조용한 시간은 여기에서 알아봅니다.
- 사례 네 개가 프로젝트 파일이 바뀌지 않는 동안을 확인합니다(`test_watch_intake_2026_12_31.py`): 사진 도착과 조용한 시간의 끝(`기본`, `완료 표시`), 거둔 완료 표시, 오래된 첫 시각의 알림.

## A에서 물은 것
- 확보한 사본은 사진을 검사에 넘긴 저장 직후, 판정하기 전에 지웁니다(`_admit_superseded`). 따라서 원본이 바뀌면 돌아갈 사본이 없고, 답은 거절입니다.
- Z28은 함수 하나입니다. 비용은 요청마다 파일 상태 확인 두 번, 저장이 있은 뒤 첫 사진에서 검사 파일 읽기 한 번, 방금 쓴 파일에서 최대 20 ms의 기다림입니다.
- Z29에서 두 경우를 가르는 사실: 업로드와 폴더 검사는 검사 설정의 `recordsPhotoDigests`, 감시는 `snapshots`의 `digest` 열입니다.

## B: Z30의 세 사례가 확인해야 할 것
- `test_head_and_tail_with_empty_middle`: 중간 상태가 넘어갈 수는 있으나 그 판정은 `REVIEW`와 `no_completion_signal`이고 `OK`가 아니다.
- `test_while_middle_is_still_empty`: `part`를 판정했더라도 그 사진의 판정과 복사가 합격이 아니다.
- `test_head_and_tail_completed_before_quiet`: 유실 수가 아니라, 완성된 파일이 판정되고 합격이 아닌 것. 유실로 한 번 더 세는 것은 이 규칙이 막지 않습니다.

내 사례는 `test_watch_intake_2026_12_31.py`에 있습니다.

## C: `_let_go` 없이 사본을 지우는 곳
| 곳 | 그곳에서 증명하는 것 |
|---|---|
| `clean_spool` | 서버가 지은 이름이고, 해시가 같은 바이트가 다른 곳에 있거나 판정됨(`_stands`) |
| `_keep`, `secure` | 원본이 그 이름에 그대로 있음 |
| `_admit_superseded`와 `receive`의 만들어 낸 파일 | 모델 입력이 아니며 원본 사본이 따로 있음 |
| `receive`에서 같은 내용으로 본 사본 | **고침.** 앞 사진의 바이트가 있거나 판정됐음을 확인한 뒤에만 지움(`_held`) |
| `queue`, `_admit` 뒤의 사본 | **고침.** 바이트를 넘겨받았을 때만 지움 |
| `_admit`의 번호 파일 | 바이트가 대기열이나 사본 폴더에 있음. 접수 기록 없이 부르는 길은 제품에 없음(`watch_looks.py`) |

격리는 지우지 않고 옮깁니다.

## D에서 물은 것
- 예약 백업(`deploy/backup-scheduled`)은 서비스를 멈추고 복사하므로 두 파일은 같은 시점의 것입니다. 섞인 상태는 실행 중에 만드는 프로젝트 백업(`backend/engine/project_archive.py`의 `_create_archive`)에서 생깁니다. 파일을 하나씩 차례로 복사합니다.
- 그 백업은 이름 순서라 이미 `intake.sqlite`를 `run.sqlite`보다 먼저 복사합니다. 바꾸지 않고 시험으로 고정했습니다.
- 남는 한계: 두 복사 사이에 들어와 아직 폴더에 있는 사진은 되돌린 뒤 다시 발견되어 중복으로 셉니다.

## 확인
모든 백엔드 시험은 개발 서버에서 네 프로세스로 돌렸습니다. 부하는 다른 작업이 함께 돈 1분 평균입니다.

| 무엇 | 결과 | 부하 |
|---|---|---|
| 합친 코드, 51개 파일(두 독자의 파일, 감시, 처리량, 저장소 검사, 네 가지 가드 등) | 2,519 통과. 실패는 아래 표의 기존 실패와, 이후 고친 시험 준비 | 28 |
| R788 수정 뒤 51개 파일(감시, 규칙, 판정 회차, 업그레이드 등) | 2,013 통과, 실패 18회. 3회는 기존 실패 하나, 나머지는 시험 준비이며 모두 고침 | 25~31 |
| 고친 준비와 아직 돌리지 않은 실시간 감시 39개 파일 | 2,583 통과, 실패 5(한 시험의 두 경우). 시험 준비이며 고침 | 16~25 |
| 저장소 검사 / `test_one_verdict_at_every_exit`(혼자) / `crosscheck_existing_verdictout` | 20 통과 / 435 통과, 실패 0 / 3 통과 | 8~23 |
| 시험용 서비스(`plant`)를 쓰는 모든 파일 | 1,941 통과, 실패 13회. 2회는 시험 준비 하나이며 고침, 나머지는 기존 실패 | 30 |
| 마지막 수정 뒤 `older_file_loses_no_reject`, `older_inspection_file` 두 번 | 69 통과, 69 통과 | 20~30 |
| R784 사례: 옛 조건과 0.4초 지연 / 고친 뒤 지연 있음 / 없음 | 3번 중 3번 실패 / 20번 중 20번 통과 / 20번 중 20번 통과 | 24~31 |
| R788 사례: 옛 동작과 0.1초 지연 / 고친 뒤 지연 있음 / 없음 | 3번 중 1번 실패 / 20번 중 20번 통과 / 20번 중 20번 통과 | 24~30 |
| 자동 합격 조건 화면(`pass-progress.spec.ts`, 진짜 서버) | 3 통과 | 20 |
| 호스팅 웹 검사(형식, 타입, 단위 시험, 빌드) | 성공(실행 52878317361, 커밋 `247c88b6f4`). 그 뒤 웹은 바뀌지 않음 | - |

"네 가지 가드"는 `test_acceptance_guards_2026_12_30`, `test_install_guards`, `test_site_time_guard`, `test_migration_guard_writer_ownership`로 이해했습니다.

**20분 예행(마지막 제품 수정 `2e58baab69`, 줄 밖에서 따로 돌림, 부하 약 30).** 그 뒤의 커밋은 시험과 이 문서뿐입니다.

| | 보냄 | 이름 다시 씀 | 확보 | 판정 | 유실 | 알 수 없음 | 두 번 판정 | 확보까지 중앙값 / 95% / 최대 |
|---|---|---|---|---|---|---|---|---|
| 감시 1 | 400 | 100 | 400 | 400 | 0 | 0 | 0 | 0.81 / 1.38 / 1.92초 |
| 감시 2 | 400 | 100 | 400 | 400 | 0 | 0 | 0 | 0.85 / 1.62 / 1.90초 |

기준 초과 0회, 가장 긴 기다림 2초입니다. 서버 기록에 오류가 하나 있습니다. `operation_trends`가 결정 장부를 열다가 `unable to open database file`을 한 번 만났습니다. 감시의 길이 아니며, 원인은 조사하지 않았습니다.

**남은 실패(이 작업의 것이 아님)**
- `test_pass_copy_place_2026_12_22.py::test_a_move_that_outlasts_its_request_is_shown_as_waiting_until_it_is_on_record`: `home-under-load-2026-12-30.md`의 기존 목록에 있습니다.
- `test_join_copy_folders_2026_12_23.py::test_a_file_the_look_moves_replaces_no_other_file`, `test_a_stop_is_said_where_people_look…::test_a_model_whose_files_changed_is_not_shown_as_operating`: 고치지 않은 `9655fc8228`에서도 실패합니다.
- `test_every_test_has_a_lane_2026_12_30.py::test_every_test_runs_in_some_lane`: 합치면서 들어온 `test_crosscheck_late_ninth_2026_12_31.py`가 어느 줄에도 없습니다.
- `test_unreadable_files_2026_12_24.py::test_a_locked_inspection_file_is_no_damaged_project`: 기존 목록에 없는 이름입니다. 고치지 않은 `9655fc8228`에서 10번 중 2번, 이 작업에서 10번 중 1번 같은 확인에서 실패합니다(부하 20~30).
- 작업에 적힌 기존 실패와 위 문서의 목록에 있는 나머지입니다.

**바꾼 시험 준비.** 어느 확인도 느슨하게 하지 않았습니다.
- 합격하는 길이 주제인 감시는 이제 `rename`으로 받고 한 번에 이름을 붙입니다(`publish`): `test_crosscheck_paths`, `copy_folders_follow`, `join_copy_folders`, `crosscheck_allowed_folders_round2`, `round3`, `restored_passes`, `weak_model_no_pass`, `older_inspection_file`, `names_of_deleted_labels`, `held_files`, `model_without_the_good_class`, `earlier_good_name_by_a_photo`, `every_shared_reason_ends_in_a_round`, `review_passcore`, `crosscheck_merge_return`, `operations_stage2`, `region_hidden`, `hold_reasons_across_paths`.
- `older_inspection_file`, `older_file_loses_no_reject`: 새 사진이 옛 번호를 받아야 하는 네 시험은 검사 파일과 함께 접수 파일도 그때의 것으로 되돌립니다. 검사 파일만 되돌리면 접수 파일이 그 사이의 사진을 알고 있어, 그 사진들이 번호를 갖고 유실로 남습니다(Z32).
- `one_project_stops_no_start`의 시험용 멈춤(`restarted`): 실제 멈춤은 프로세스를 끝내지만 시험에서는 사본을 옮기는 스레드(`pass-copy`)가 남습니다. 그 스레드가 저장하는 동안 시험이 `run.sqlite`를 바꿔 넣어 파일이 깨졌습니다. 이제 스레드가 쉴 때까지 기다립니다. 고치기 전 24번 중 9번, 고치지 않은 `9655fc8228`에서 16번 중 2번 깨졌고, 고친 뒤 16번 중 0번입니다.
- `damaged_history`: 판정한 뒤 저장 파일이 바뀐 사진은 복사되지 않는 것이 맞으므로(규칙 A) `notCopied`에 있고 복사본이 없음을 확인합니다.
- `crosscheck_perf_round3::test_stop_during_quiet_period`: 기록이 사본보다 먼저 저장되므로 사본이 생길 때까지 기다립니다.

**바뀐 함수의 대역.** `copy_file`, `_digests`, `_watch_source`, `status`, `snapshot`, `secure`, `scan`을 바꿔 끼우는 시험을 찾아 돌렸습니다: `acceptance_inspection_ids`, `alert_mail`, `complete_counts`, `crosscheck_deploy`, `crosscheck_drift`(회차 포함), `crosscheck_existing_verdictout`, `crosscheck_join`(재검 포함), `crosscheck_longlocks`, `crosscheck_paths`, `crosscheck_perf_round2`, `crosscheck_resultcounts`, `crosscheck_verdict_round5`, `round6`, `crosscheck_watchintake`, `day_input_reads`, `inspection_runs`, `one_verdict`, `operations_stage2`, `region_hidden`, `release_lock_line`, `review_claude_drift`, `server_setup`, `storage_waits`, `unreadable_files`, `watch_intake`, `watch_replaced_photos`.

**화면.** 감시 시작, 복사 결과, 자동 합격 조건을 1366과 1920 너비에서 보았습니다. 새 문장은 모두 잘리지 않습니다.

**끝낸 것.** 내가 시작한 프로세스는 모두 끝났거나 번호로 멈췄고, 서버의 작업 폴더는 지웠습니다.

**돌리지 않은 것.** 백엔드 전체 묶음(`run_backend_tests.sh`)과 호스팅 백엔드 시험은 돌리지 않았습니다.

규칙 C, D, E는 모두 `watch.py`를 바꾸므로 커밋 하나(`01ca647590`)에 함께 있습니다.

# 네 번째 수정 R806, R807 · 2026년 12월 31일
합친 코드 `7eaebbeef7` 위의 작업입니다. 제품 수정은 `d1dd272aad`, 시험은 `test_damaged_values_in_a_watch_2026_12_31.py`입니다.

## R806: 읽을 수 없는 저장값 하나는 쪽도 회차도 끝내지 않는다
원인은 `photo_tiles._recorded_digests`가 저장된 `reason`을 그대로 `inspection.failed`에 넘긴 것입니다. 이제 저장값은 `stored_values`로 읽습니다(`text`, `sha256`, `count`, `moment`를 더했고, `photoDigest`는 사진 기록의 검사 항목이 되었습니다). 읽을 수 없는 값은 합격의 근거가 되지 않습니다.

**이 작업의 세 차례 수정이 더한 줄 가운데 저장값을 쓰는 곳**

| 곳 | 쓰던 값 | 잘못된 값일 때 전 → 지금 |
|---|---|---|
| `photo_tiles._recorded_digests` | `reason`, `processingError`, `photoDigest`, `snapshots.digest` | 결과 쪽 500 → 해시가 없는 까닭이 되지 못함. 해시가 아닌 값은 "어느 파일도 그 사진이 아님"(409) |
| 같은 함수의 `recordsPhotoDigests` | 검사 설정의 표시 | 0, 빈 글이면 "남기지 않는 판"으로 읽음 → 없거나 `false`일 때만 그렇게 읽음 |
| `photo_tiles.display_item` | 기억해 둔 결과 전체 | 처음 읽을 때와 달리 값을 고르지 않음 → 같은 방법으로 읽음 |
| `live_copies._digests` | 두 해시 | 해시가 아닌 값과 대조해 복사본을 못 알아봄 → 저장된 파일의 해시로 알아봄 |
| `decision_records.derive` | `photoHash`, `photoDigest` | 그대로 새 기록에 씀 → 글이 아니면 쓰지 않음 |
| `inspection.copy_watch_results` | `photoDigest` | **감시가 멈춤** → 그 사진만 복사하지 않고 감시는 계속함(서버 기록에 남음). 파일이 정말 바뀐 사진은 규칙 A대로 멈춰 알림 |
| `inspection.sorted_copy` | 같음 | "파일이 바뀌었다"고 말함 → `notCopied`와 폴더 이름에 읽을 수 없는 기록으로 나옴 |
| `inspection.record_stopped`, `work` | `receivedAt` | 계산에서 끝남 → 시각이 없는 사진으로 읽음 |
| `watch.without_signal`, `pass_stops._signal` | `publication`, `withoutSignal` | 모르는 방식을 **완료 신호가 있는 것으로 읽음** → 신호가 없는 것으로 읽어 합격하지 않음 |
| `watch.waiting_counts`, `replaced_photos`, `watch_progress.finished`, `longest`, `reported` | 처음 본 시각, 기다린 길이 | 상태 쪽이 끝남 → 나이에서만 빠지고 장수에는 남음 |
| `watch_journal.snapshot` | `seen`, `given`, `unknown` | 상태 쪽이 끝남 → "세지 않음"(null), 다음 시작에서 다시 셈 |
| `watch_journal._agree` | 표(`ticket`, `key`)의 번호 | 감시가 시작하지 못함 → 번호가 아닌 것은 이전 버전의 이름으로 읽음 |
| 접수 줄을 읽는 `watch`의 비교 전부(`_gone_before_secured`, `_another_photo`, `_cannot_tell`, `_take_up`, `_scan`) | `signature`, `keeping`, `due`, `seen`, `unread`, `attempts`, `done` | 폴더 확인이 끝남 → 시작할 때 `watch._readable`이 그 값만 비움. 사진은 장수에 남고, 파일은 바이트로 다시 대조하며, 이름을 잃은 사본은 사람이 볼 것으로 남음 |
| `watch.replaced_photos`, `clean_spool`, `_needless_after` | 결과의 `reason`, `keptFile` | JSON이 아닌 결과에서 끝남 → 말하지 않은 것으로 읽음 |

**사례.** 값의 종류(목록, 숫자, null, 모르는 단어)마다, 여섯 항목(`reason`, `processingError`, `verdict`, `name`, `photoDigest`, `receivedAt`)을 결과 쪽, 감시 회차, 복사 회차에서 봅니다. 접수 줄의 잘못된 값 33가지는 두 방식(`settled`, `rename`)과 두 상태(기다림, 끝남)에서 봅니다. 복사 회차에서 감시가 멈추던 것은 이 사례가 찾았습니다.

**그대로 둔 것 두 가지**
- `reason`의 모르는 단어는 제품 전체에서 읽을 수 있는 글로 봅니다(`stored_values.photo`). 그런 단어가 있는 `OK` 기록은 이전처럼 합격입니다. 이 작업에서 바꾸지 않았습니다. 판단이 필요하면 알려 주십시오.
- 접수 줄의 값은 감시가 시작할 때 살핍니다. 돌고 있는 감시의 접수 파일이 그 사이에 손상된 경우는 다음 시작까지 다루지 않습니다.

## R807: `no_completion_signal`의 자리
재검이며 합격이 아닙니다. 모델은 이 사진을 판정했고 합격 후보로 보았으므로, 사람이 확인해야 하는 이웃(`model_files_unconfirmed`, `pass_candidate_held`)과 같이 세고 잽니다.
- `backend/line_timing.py`의 `JUDGED_REASONS`(시험은 그대로), `backend/upgrade_comparison.py`의 `TOLD`
- 라인 게이트웨이: `integrations/gateway/commission.py`의 `REASONS`
- 설명서: `line-connection.md` 6.4의 사유 표, `administrator.md`의 사유 코드 설명
- 이미 있던 곳: `decision_reasons.MESSAGES`, `pass_stops.REASONS`(한 기록), 웹의 `messages.ts`
- 넣지 않은 곳: `held_now.MODEL_PAGE`(모델 하나를 고치면 풀리는 사유만), 웹의 `heldReason.SAID`(문장을 숨기는 목록이라 넣으면 까닭이 보이지 않음)

이 사유는 `기본`으로 받은 실시간 검사의 사진에만 붙습니다. 라인 요청에는 붙지 않는다고 설명서에 적었습니다.

## R812: 출시 잠금이 마지막 조건이다
`pass_stops.CONDITIONS`에서 `completion_signal`을 `release` 앞, `rejected_elsewhere` 뒤로 옮겼습니다. 가드(`test_release_lock_exits.py`)는 합친 코드의 것 그대로입니다.

순서만 바꾸면 이전 판이 남긴 합격에서 두 답이 갈라집니다. 검사를 여는 쪽(사진 목록, 보고서)은 감시 설정을 읽어 `no_completion_signal`을 말하고, 판정 기록만 읽는 쪽(알림, 결정 목록, 장수)은 기록에 그 항목이 없어 `automatic_pass_not_offered`를 말합니다. 그래서 접수 방식을 묻는 함수를 하나로 했습니다(`pass_stops._signal`, `_way_of_intake`). 기록에 답이 없으면 그 검사의 감시 설정에 묻고, 한 검사에 한 번만 엽니다. 검사가 없으면 신호가 없는 것으로 봅니다. 장수와 목록(`held_now`), 날짜별 변화(`drift_days`)도 같은 함수를 씁니다. 다섯 번째 수정의 Z52 가운데 이 부분을 먼저 넣은 것입니다.

새로 판정하는 사진은 이 순서와 관계가 없습니다. 판정할 때 이미 재검으로 기록하기 때문입니다. 잠금이 닫혀 있으면 그 까닭은 `pass_candidate_held`(잠금의 문장)이고, 열려 있으면 `no_completion_signal`입니다.

**잠금이 닫혀 있을 때, 신호 없는 감시가 이전 판에서 받은 합격이 곳마다 말하는 것.** 개발 서버에서 같은 사례를 두 순서로 돌려 읽었습니다(부하 약 23). 판정은 모든 곳에서 두 순서 모두 재검입니다.

| 곳 | 조건이 잠금 뒤에 있을 때 | 지금 |
|---|---|---|
| 알림 | `automatic_pass_not_offered` | `no_completion_signal` |
| 분류 폴더 | `재검` 폴더(까닭을 쓰지 않음) | `재검` 폴더 |
| 결정 목록 | `automatic_pass_not_offered` | `no_completion_signal` |
| 사진 목록 | `automatic_pass_not_offered` | `no_completion_signal` |
| 보고서 | 잠금의 문장 | `no_completion_signal`의 문장 |

- 사람이 보는 문장은 "이번 버전은 자동 합격을 열지 않습니다"에서 "사진이 들어오는 방식이 '기본'이어서 저장이 끝난 파일인지 확인할 수 없습니다"로 바뀝니다. 뒤의 문장은 사람이 고칠 수 있는 일입니다.
- 세는 까닭(`held_now`)도 `no_completion_signal`이며, 위의 목록과 같습니다.
- 잠금이 열려 있으면 어느 순서에서도 `no_completion_signal`입니다. `이름 바꾸기`로 받은 사진은 전과 같습니다. 닫혀 있으면 잠금의 까닭, 열려 있으면 합격입니다.
- 까닭을 놓는 표는 R807 그대로입니다. 순서가 바뀌어도 새로 넣거나 뺄 까닭이 없습니다.

사례: `test_completion_signal_before_the_lock_2026_12_31.py`.

## 호스팅 전체 실행에서 빨갰던 이전 사례 21건
기준은 합친 코드 `7eaebbeef7`이고, 같은 서버에서 나란히 돌렸습니다.

| 사례 | 수 | 기준에서 | 결정 |
|---|---|---|---|
| `test_release_lock_exits…lock_is_the_last_condition…` | 1 | 빨강 | R812로 제품을 고침. 시험은 바꾸지 않음 |
| `test_review_verdict_third…rv3_5…` | 1 | 빨강 | **준비를 바꿈.** 사례의 주제는 백업 중의 불합격이므로 감시를 `rename`으로 받음 |
| `test_upgrade_opinions_corpus…return_agrees…` | 11 | 빨강 | **준비를 바꿈.** 준비 자료의 기록이 다른 파일의 해시를 갖고 있었음. 자료의 파일 해시를 넣고, 그 판에 없던 표시를 뺌 |
| `test_crosscheck_explain_round3…photo_cache_after_restore` | 3 | 빨강 | **기대값을 바꿈, 조정자의 허락(Z26).** 바뀐 파일은 409 `photo_changed`로 거절됨. 되돌린 뒤 다시 보이는 확인은 그대로이고, 거절도 남지 않음을 뜻함. 세 주소의 답은 같은 형식임 |
| `test_long_copy…move_waits_for_snapshot_digest` | 1 | **초록** | **준비를 바꿈.** 이 수정이 해시가 아닌 값을 읽지 않으므로 진짜 해시를 넣음 |
| `test_rollback_set_aside…starts_the_service_again` | 3 | 빨강 | 손대지 않음. 기록에 `stop`이 없음 |
| `test_upgrade_changes…every_table_and_store…` | 1 | 빨강 | 손대지 않음. 다른 작업의 표 `trend_waiting_changes`가 목록에 없음 |

## R814: 말뭉치 사례 11건이 `photo_changed`로 거절된 까닭
시험 준비의 문제이며 제품은 바꾸지 않았습니다.
1. **저장값.** 검사 설정의 `recordsPhotoDigests`입니다. 이 판은 사진마다 해시를 남긴다는 뜻으로 이 표시를 적습니다. 도우미 `_put_in_run`은 이 판이 만든 검사에 이전 판의 `photos` 줄을 덮어씁니다. 그 줄의 결과에는 `photoDigest`가 없고, 표시는 그대로 남습니다. 그래서 `photo_tiles._recorded_digests`는 해시가 있어야 하는데 없는 사진으로 읽습니다. 옛 파일의 해시가 옮겨 온 것은 아닙니다.
2. **증명.** 기준 `7eaebbeef7`에서 도우미가 이 표시만 빼게 하면 11건이 모두 통과합니다(개발 서버, 부하 약 30).
3. **수정.** 도우미가 표시를 빼고, 판정 기록의 `photoHash`에 자료 파일의 해시를 넣습니다. 뒤의 것은 이 수정에는 필요하지 않지만, 사진과 기록이 같은 파일을 가리키게 합니다. 확인하는 줄은 바꾸지 않았습니다.
4. **같은 도우미를 쓰는 곳.** `test_crosscheck_upgrade_merge_2026_12_28.py` 하나입니다. 기준과 이 작업에서 모두 27건 통과로, 같은 문제가 없습니다.
5. **이전 판의 실제 기록.** 그 판의 검사 설정에는 표시가 없으므로 이 까닭으로 거절되지 않습니다.

