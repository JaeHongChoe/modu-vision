# 서버가 시작할 때 판정 검색 색인 채우기 (R411)

제품 변경은 `6595a6549`, 동시 실행 시험을 보완한 커밋은 `46bb8103b`입니다. 서버를 시작하면 검색 화면을 열지 않아도 별도 스레드가 프로젝트마다 한 번에 최대 2천 건씩 처리합니다. 저장을 마치고 프로젝트 잠금을 푼 뒤 120밀리초를 쉽니다. 합격 사진을 회수하는 작업과는 별도로 돕니다. 화면도 같은 트랜잭션 안에서 진행 위치를 다시 확인하므로 같은 판정을 두 번 더하지 않습니다. 표와 버전, 화면의 4초 작업 한도와 응답은 그대로입니다.

한 바퀴를 마치고 5초가 지났으면 폴더를 다시 살핍니다. 작업을 끝낸 원장은 다른 파일로 교체되지 않으면 다시 열지 않습니다. 링크, 프로젝트 표시나 원장이 없는 폴더, 복원·삭제 중인 숨김 폴더, 시작을 보류했거나 비교 중인 프로젝트는 건너뜁니다. 이동·삭제와 같은 프로젝트 잠금을 사용합니다. 오류는 처음 한 번 기록하고 5초부터 최대 5분까지 재시도 간격을 두 배씩 늘립니다. 종료 때는 진행 중인 한 번의 처리가 끝날 때까지 기다린 뒤 다음 시작에서 `trend_ready.last` 다음 행부터 잇습니다.

## 개발 서버 측정

`mvr`로 공유 개발 서버에서 측정했습니다. 시험 대기열 밖에서 한 프로세스로 실행했고 1분 부하는 6.77~7.90이었습니다. 합성 라인 판정 10만 건인 프로젝트 하나와 2천 건씩인 프로젝트 20개의 빈 색인을 복사해 비교했습니다. 다른 스레드는 큰 프로젝트에 50밀리초 간격으로 `record_line`을 호출했습니다. 직전 저장이 늦으면 끝나는 즉시 다음 건을 보냈습니다. 대기는 호출부터 저장을 마치고 돌아올 때까지입니다.

| 방식 | 21개 완료 | 최장 쓰기 트랜잭션 | 최장 라인 저장 | 라인 저장 수 |
|---|---:|---:|---:|---:|
| 기존 화면의 `prepare` 순차 호출 | 16.48초 | 151ms | 259ms | 246 |
| 서버의 별도 스레드 | 19.31초 | 153ms | 189ms | 309 |

각 방식 1회, 트랜잭션 각 91회입니다. 쓰기 잠금을 얻은 때부터 커밋이 끝날 때까지 쟀습니다. 모든 원장에서 판정 수와 색인 행 수가 같았습니다. 초기 구현은 잠금이 바쁘면 즉시 건너뛰었고 180초 안에 완료하지 못했습니다. 프로젝트 잠금을 최대 20ms 기다리며 미완료 목록을 따로 순회하도록 바꾼 뒤의 결과입니다.

같은 자료로 앱을 만들기 시작해 시험 클라이언트가 `/health` 응답을 받을 때까지, 새 스레드만 끄면 2.99초와 2.77초, 켜면 3.06초와 3.01초였습니다. 끔·켬·켬·끔 순서로 확인했습니다. 프로세스 시작과 네트워크 시간은 제외했습니다.

## 시험

I12의 기존 클라이언트는 서버 시작 절차를 실행하지 않았습니다. 실제로 시작한 뒤 검색 전에 작업 목록에 재검이 표시될 때까지 기다리도록 바꾸고 예상 실패 표시를 없앴습니다. 별도 시험은 어떤 조회 화면도 열지 않고 색인이 완성된 뒤 작업 목록을 처음 읽습니다.

`46bb8103b`에서 개발 서버의 `mvr`로 실행했습니다. 새 시험 8건과 I12는 함께 돌려도 9건 모두 통과했습니다. 아래 표는 중복 재실행을 제외한 결과입니다.

| 범위 | 통과 | 건너뜀 | 예상 실패 | 실패 |
|---|---:|---:|---:|---:|
| 지정 41파일 | 1,020 | 7 | 23 | 3 |
| `backend.main`을 언급한 추가 155파일 | 3,073 | 15 | 6 | 5 |
| 합계 | 4,093 | 22 | 29 | 8 |

41파일은 새 시험, 통합 교차검사, 디스크 오류(`-k`로 네 묶음), S1-09, 이름에 `trend`·`review_queue`·`operations`가 든 시험, 문자 인코딩, 파이썬 호환성, `background(`·`threading.enumerate`·`operation_trends`를 쓰는 시험과 공개 시험에서 제외한 파일입니다. 디스크 오류는 11건 통과, 확장 모드가 필요한 2건은 건너뛰었습니다.

**재실행해도 남은 실패는 1건입니다.** `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_queue_uses_the_first_text_reason`은 `pass_candidate_held`를 기대했지만 `stored_unreadable`을 받았습니다. 기준 커밋 `5eada2c58`의 두 제품 파일로 되돌려 확인한 때도 같았습니다(22건 통과, 1건 실패). 이 시험은 서버 시작 절차를 실행하지 않습니다.

아래 실패 목록은 모두 `backend/tests/` 아래입니다. 폴더 감시 시작이 409를 반환한 경우는 실행 순서에 따라 달랐습니다. 첫 두 건은 최종 묶음에서, 다음 두 건은 `-p no:mv_free_apps` 재실행에서, 마지막 한 건은 이전 묶음에서 실패했습니다. 따로 실행하면 5건 모두 통과했습니다. 플러그인을 뺀 재실행은 위 사유 불일치를 포함해 42건 통과, 3건 실패입니다.

```
test_operations_stage2.py::test_current_controls_at_publication[none-OK-\ud569\uaca9-watch]
test_operations_stage2.py::test_current_controls_at_publication[model-NG-\ubd88\ud569\uaca9-watch]
test_operations_stage2.py::test_current_controls_at_publication[rule-OK-\uc7ac\uac80-watch]
test_operations_stage2.py::test_current_controls_at_publication[model-OK-\uc7ac\uac80-watch]
test_hold_reasons_across_paths.py::test_a_model_pass_is_held_with_the_same_reason_on_every_path[True-True-\uc7ac\uac80-pass_candidate_held-watch]
```

서버 작업 폴더에 빠져 있던 기존 의존성을 `npm ci`로 설치하고 중단 신호 시험은 포그라운드에서 실행했습니다. 다음 5건을 포함한 32건이 기본 설정과 플러그인을 뺀 설정에서 각각 전부 통과했습니다.

```
test_service_s1_01.py::test_renderer_request_captures_explicit_context_before_async_port_resolution
test_service_s1_01.py::test_renderer_socket_rebinds_only_committed_context_and_ignores_old_frames
test_service_s1_01.py::test_renderer_discovery_candidates_commit_only_after_ui_acceptance
test_service_s1_01.py::test_renderer_fixture_loads_real_trace_dependency_and_shared_api_instance
test_rollback_set_aside_2026_12_22.py::test_a_backup_that_is_cut_starts_the_service_again[INT]
```

개발 과정에서 `test_index_fill_2026_12_27.py::test_recheck_after_start_without_search`는 수정 전 진행 기록이 없어 실패했습니다. 수정 직후에는 시험용 과거 기록까지 있어 마지막 행 번호가 1이 아닌 196이었습니다. 완료 표시를 확인하도록 고쳤습니다. `test_index_fill_2026_12_27.py::test_concurrent_page_matches_fresh_index`는 시험이 프로젝트 잠금을 잡은 채 화면을 기다려 실패했습니다. 화면의 진입 검사가 끝난 뒤 두 연결이 함께 색인을 채우도록 고쳤습니다.

전체 백엔드 시험, 실제 설비와 고객 자료, 브라우저 화면, 백만 건 이상은 확인하지 않았습니다. 화면과 요청·응답 형식은 바꾸지 않았습니다. 최초 측정에서 제한 시간을 넘긴 프로세스만 해당 번호로 종료했습니다. 나머지 측정과 시험은 모두 종료했고 서버의 작업 폴더와 임시 폴더에서 실행 중인 프로세스가 없음을 확인했습니다.
