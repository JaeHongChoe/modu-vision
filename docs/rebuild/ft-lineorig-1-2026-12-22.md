# 라인 사진 원본 보관과 재학습 연결 · 2026년 12월 22일

시장 비교 재점검의 68번(현장 사진으로 재학습)에서 라인 사진이 빠져 있던 문제와, 두 번째 재점검의 152번(회수할 때 합격 사진을 되짚어 볼 수 없음)을 다룹니다. 기준은 `b7b1ccc33`입니다.

## 1. 바꾸기 전의 상태

코드로 확인한 결과입니다. "라인은 원본을 보관하지 않는다"는 지적은 일부만 맞았습니다. 점수를 계산한 재검은 이미 받은 그대로 보관하고 있었으나, 결정 원장(`v2/line-decisions.sqlite`의 `field_images`) 안에 기간과 한도 없이 쌓였고 재학습에는 쓸 수 없었습니다.

| 라인에 답한 결과 | 보관하던 것 | 위치 | 기간 | 라인 재검 화면 |
|---|---|---|---|---|
| 자동 합격 | 해시 | 결정 기록 | 계속 | 나오지 않음 |
| 사람의 판정을 이어받은 합격 | 받은 바이트 | 결정 원장 | 제한 없음 | 합격을 거두면 사진과 함께 나옴 |
| 자동 불합격 | 해시 | 결정 기록 | 계속 | 나오지 않음 |
| 재검: 점수가 기준에 못 미침, 합격 후보 보류, 표본 확인, 불합격 표본 확인, 불합격 중지 | 받은 바이트 | 결정 원장 | 제한 없음 | 사진. 모델 판단은 가림 |
| 재검: 변화 감지 보류 | 받은 바이트 | 결정 원장 | 제한 없음 | 사진. 모델 판단은 가림 |
| 재검: 다른 사진을 판정하는 중(`inference_busy`) | 해시 | 결정 기록 | 계속 | 나오지 않고 확정할 수 없음 |
| 재검: 시간 초과(`timeout`) | 해시 | 결정 기록 | 계속 | 나오지 않고 확정할 수 없음 |
| 재검: 판정 오류, 모델 없음 | 해시 | 결정 기록 | 계속 | 나오지 않고 확정할 수 없음 |
| 재검: 크기 한도 초과, 지원하지 않는 형식 | 없음 | — | — | 나오지 않고 확정할 수 없음 |
| 두 사람 확인 대상 | 받은 바이트(먼저 재검이었던 기록이므로) | 결정 원장 | 제한 없음 | 두 번째 사람에게도 같은 사진 |
| 시운전 요청 | 기록만 | 시운전 기록 | 계속 | 나오지 않음 |

미리 보기는 어느 경우에도 따로 저장하지 않고 요청할 때 만듭니다.

## 2. 하는 일

- 첫 답이 `재검`이나 `불합격`인 라인 사진을 `v2/line-originals/<해시>`에 받은 그대로 보관합니다. 저장하기 전에 기록한 해시와 대조하고 다시 압축하지 않습니다.
- 첫 답이 `합격`인 라인 사진을 `v2/line-passes/<해시>`에 짧은 기간(기본 7일) 보관합니다. 규칙은 같습니다. 합격을 거두거나 사람이 확정하면 앞의 폴더로 옮깁니다.
- 결정 기록의 상세에서 라인 사진을 봅니다. 사진이 없으면 같은 자리에 이유가 나옵니다.
- 사람이 확정한 라인 사진을 `현장에서 배운 것`에서 골라 이름표 후보로 보내거나 평가 사진으로 고정합니다. 이후의 규칙(제안 상태, 이름표 확인, 학습 자료와 평가 사진의 겹침 거절)은 폴더 사진과 같은 코드입니다.
- 프로젝트마다 두 종류의 기간과 한도를 정하고 합격 사진 보관을 끌 수 있습니다. 재검·불합격 사진이 한도의 80%를 넘으면 알립니다. 화면은 종류마다 보관량, 가장 오래된 사진, 최근 24시간에 보관하지 못한 수와 이유를 보입니다.
- 재검·불합격 사진과, 합격 폴더에 있더라도 자동 합격이 아닌 기록의 사진은 백업에 포함됩니다. 두 종류 모두 저장 공간 화면에서 `라인 사진`으로 세며, 프로젝트를 삭제하면 함께 지워집니다.

## 3. 하지 않는 일

- 라인에 보내는 판정, 확정·되돌리기·두 사람 확인의 규칙을 바꾸지 않습니다. `verdicts.py`와 `decision_records.py`를 수정하지 않았습니다. `carried.py`에서는 사진을 저장하고 읽는 호출만 바꿨습니다.
- 자동으로 학습에 넣지 않습니다.
- 자동 합격을 위한 새 표본 추출을 만들지 않았습니다. 기존 표본 비율로 뽑힌 합격 후보는 라인에 재검으로 답하므로 첫 번째 규칙으로 보관됩니다. 합격으로 답한 사진은 뽑히지 않은 사진이며, 재학습용이 아니라 되짚어 보기 위해 보관합니다.
- 합격 사진을 재학습에 보내는 새 길을 만들지 않았습니다. 사람이 확정한 기록의 사진만 기존 길로 후보가 됩니다.
- 자동 합격 그대로인 사진을 백업에 넣지 않습니다. 디스크가 고장 나면 합격 사진은 없어집니다.
- 불합격 사진을 확정하는 화면을 새로 만들지 않았습니다. 볼 수는 있지만 사람이 확정하지 않은 불합격은 재학습에 쓸 수 없습니다.
- 점수를 계산하지 못한 재검(바쁨·시간 초과·오류)을 화면에서 확정할 수 있게 하지 않았습니다. 그러려면 확정 규칙을 바꿔야 합니다.
- 이전 버전이 결정 원장에 저장한 사진을 옮기지 않습니다. 계속 볼 수 있고 재학습에도 쓸 수 있지만 기간과 한도를 적용하지 않습니다. 합격은 더 이어받지 않으므로(12절) 이어받은 합격의 사진이 새로 생기지 않습니다.

## 4. 결정과 이유

| 결정 | 이유 |
|---|---|
| 원장이 아니라 파일로 보관 | 예약 백업은 원장 전체를 복사하고 압축합니다. 사진을 원장에 넣으면 백업 시간이 사진 양에 비례해 늘고, 지운 공간도 돌아오지 않습니다. |
| 결정을 저장한 뒤 별도 스레드 하나가 저장 | 디스크가 느리거나 가득 차도 응답이 기다리지 않습니다. 저장 중인 사진은 메모리에서 읽으므로 바로 재검 화면을 열어도 보입니다. |
| 메모리에서 기다리는 사진은 최대 128 MiB, 32,768건 | 디스크가 멈췄을 때 서버의 메모리를 보호합니다. 거절한 기록은 대기열에 넣지 않고 메모리에 10,000건까지 두었다가 색인이 응답하면 적습니다. 넘으면 `저장이 밀려 원본을 보관하지 못했습니다`로 남깁니다. |
| 보관하지 못한 재검도 재검 목록에 남김 | 사진 없는 기록의 기존 양식으로 판정합니다. 합격하려면 부품을 직접 확인했다고 적어야 합니다. |
| 사진 형식으로 시작하지 않는 파일은 보관하지 않음 | 사진이 아니며, 비밀 키 형식의 내용이 들어 있으면 백업이 거절됩니다. 사진 형식이지만 열 수 없는 파일은 받은 그대로 보관하고 열 수 없다고 안내합니다. |
| 합격 사진을 다른 폴더에 보관 | 백업이 폴더 하나만 건너뛰면 되고, 양이 많은 쪽을 따로 세고 지울 수 있습니다. |
| 합격 사진은 백업에서 제외 | 예약 백업은 서비스를 멈추고 자료를 압축합니다. 하루 수십 GB의 사진을 넣으면 라인 서버가 멈추는 시간이 길어지고 디스크를 8배로 씁니다. `backend/team_restore.py`의 `_archive_tree`가 모든 결정이 자동 합격인 파일만 뺍니다. 복원한 서버의 기록에는 그 이유가 나옵니다. |
| 한도는 두 종류를 합해 하나, 합격 사진은 그중 3/4까지 | 설정이 하나여야 디스크를 넘지 않는다고 말할 수 있습니다. 사람을 기다리는 사진이 늘면 합격 사진이 자리를 내줍니다. |
| 합격 사진은 디스크의 1/5이 비어 있을 때만 보관 | 여러 프로젝트가 같은 디스크를 쓰거나 다른 자료가 많아도 기본 설치가 디스크를 채우지 않습니다. |
| 바쁨·시간 초과·오류로 끝난 재검은 합격 사진과 같이 두지 않고 재검·불합격 쪽에 보관 | 점수가 없는 부품이라 다시 볼 이유가 더 크고 수가 적습니다. 합격 사진 보관을 꺼도 남습니다. |
| 삭제 순서: 합격 사진 → 사람이 확정한 사진 → 확정하지 않은 불합격 → 점수를 계산하지 못한 재검 | 합격 사진, 확정한 사진의 순서는 지시를 따르고, 나머지는 다시 볼 가능성이 낮은 것부터 지웁니다. |
| 화면에서 확정할 수 있는 재검은 삭제하지 않음 | 사람을 기다리는 사진은 공간 때문에 지우지 않습니다. 기간이 지나도 남깁니다. |
| 디스크 여유가 최소 여유의 두 배보다 적으면 보관하지 않음 | 최소 여유 아래에서는 사람의 판정 저장도 멈춥니다. 사진이 그 공간을 먼저 쓰지 않게 합니다. |
| 설정은 서버 관리자만 변경 | 디스크는 여러 프로젝트가 같이 씁니다. 줄이는 변경은 다시 확인하고 변경 이력을 남깁니다. |

**확인이 필요한 해석.** 점수를 계산하지 못한 재검은 화면에서 확정할 수 없어 "기다림"이 끝나지 않습니다. 삭제하지 않으면 한도를 영구히 채우므로, 가장 늦게 지우되 기간과 한도를 적용했습니다.

## 5. 기본값의 계산

| 항목 | 값 | 근거 |
|---|---:|---|
| 사진 한 장 | 3 MB | 500만 화소 PNG의 어림값. JPEG이면 약 1 MB |
| 하루 부품 | 11,520장 | 5초마다 1장, 16시간 |
| 재검·불합격 비율 | 약 10% | 기본 표본 비율 5%와 불합격·낮은 확신도 5%를 가정 |
| 재검·불합격 사진 | 하루 약 3.5 GB, 30일에 약 104 GB | 1,152장 × 3 MB |
| 합격 사진 | 하루 약 31 GB, 7일에 약 218 GB | 10,368장 × 3 MB |

기본값은 재검·불합격 30일, 합격 7일, 한도는 둘을 합해 200 GiB와 디스크의 1/20 중 작은 값, 합격 사진은 그중 3/4까지입니다. 재검·불합격 사진이 한도의 1/4 이하일 때 기본 한도에서 되짚어 볼 수 있는 기간은 다음과 같습니다.

| 서버 디스크 | 한도 | 합격 사진 몫 | 3 MB 사진 | 1 MB 사진 |
|---:|---:|---:|---:|---:|
| 1 TB | 46.6 GiB | 34.9 GiB | 약 1.2일 | 약 3.6일 |
| 2 TB | 93.1 GiB | 69.8 GiB | 약 2.4일 | 7일 |
| 4 TB | 186.3 GiB | 139.7 GiB | 약 4.8일 | 7일 |

- 디스크를 채울 수 없는 이유: 한 프로젝트가 가장 많이 쓰는 경우는 한도 전체가 재검·불합격 사진일 때입니다. 백업까지 8배이면 디스크의 40%입니다. 합격 사진은 백업에 없으므로 가장 많아도 디스크의 3.75%입니다. 프로젝트가 여럿이면 합계가 커지므로, 여유가 1/5보다 적으면 합격 사진을, 최소 여유의 두 배보다 적으면 모든 사진을 보관하지 않습니다.
- 7일을 지키지 못하는 설치가 많습니다. 그래서 화면은 설정한 기간과 함께 가장 오래된 사진의 시각, 기간 전에 삭제한 수를 보입니다.
- 자동 합격을 보류하면 모든 사진이 재검이므로 하루 약 35 GB입니다. 확정이 밀리면 1 TB 디스크의 기본 한도는 약 1.4일에 차고, 그동안 합격 사진은 모두 밀려납니다.

사진 크기, 주기와 비율은 현장에서 재지 않은 가정입니다.

## 6. 라인 판정 코드의 연결 지점

`backend/api/v2/line_inference.py`에서 바뀐 곳은 다음과 같습니다.

- `record_line`: 원장에 사진을 넣던 두 줄을 빼고, 트랜잭션이 끝난 뒤 `line_originals.keep(project, item, data)`를 한 번 부릅니다.
- `_review_bytes`와 `unreadable_photos`: 원장의 표 대신 보관 사진을 읽는 공용 함수를 부릅니다([10절](#10-보관-사진을-읽는-함수)).
- `line_review_photo`: 재검이 아닌 기록의 보관한 사진도 엽니다.
- `_photo_fault`: `verify()` 다음에 끝까지 풀어 봅니다(세 줄). `verify()`는 중간에서 끊긴 JPEG을 통과시킵니다.

확정, 되돌리기, 두 사람 확인의 코드는 바꾸지 않았습니다.

## 7. 확인하지 못한 것

- 실제 라인의 사진 크기와 속도, 며칠 동안의 연속 운전에서 저장 스레드가 밀리는 정도.
- Windows 서버와 네트워크 드라이브에서의 저장.
- 서버가 저장 도중 꺼지면 최대 128 MiB의 사진이 없을 수 있습니다. 재검·불합격 기록에는 `원본을 보관한 내역이 없습니다`로, 합격 기록에는 해시만 남은 이유의 하나로 나옵니다. 이 수는 `최근 24시간`에 세지 못합니다. 이름을 바꾼 뒤 색인에 적기 전에 꺼진 파일은 다음 정리에서 찾아 결정의 규칙을 적용합니다.

## 8. 남은 일

- 변화 감지의 근거 사진은 라인 사진을 아직 `원본을 보관하지 않은 사진`으로 적습니다. 다른 작업에서 그 화면을 고치는 중이라 두었습니다.
- 불합격 사진을 사람이 확정하는 화면이 있으면 과검 사진을 재학습에 쓸 수 있습니다.
- 이전 버전이 원장에 쌓은 사진을 파일로 옮기면 원장과 백업이 작아집니다.

## 9. 독립 점검에 대한 답

[독립 점검](crosscheck-lineorig-2026-12-22.md)의 18건을 모두 고쳤습니다. 예상 실패로 둔 시험은 없습니다. 점검의 시험은 예상 실패 표시만 지웠습니다. 시험 이름은 `test_crosscheck_lineorig_2026_12_22.py`의 것이고, 새 경계 시험은 `test_line_originals_ledger.py`에 있습니다.

| 번호 | 바꾼 것 | 커밋 | 시험 |
|---|---|---|---|
| A1 | 요청이 잡는 잠금은 대기열 잠금 하나이며, 그 안에서 파일 시스템에 접근하지 않습니다. 프로젝트 경로는 한 번만 확인합니다. | `222113f30` | `test_slow_writer_path_does_not_block_next_answer` |
| A2 | 대기 작업 수에도 상한을 두고, 거절은 대기열에 넣지 않습니다. | `222113f30` | `test_stalled_writer_bounds_queued_work` |
| D1, D2, D6 | 아래 삭제 절차 | `222113f30` | `test_undo_during_sweep`, `test_pending_duplicate_survives_index_failure`, `test_absent_ledger_during_cleanup` |
| D3, D4 | 시작할 때와 1시간마다 폴더와 색인을 양쪽으로 대조합니다. | `222113f30` | `test_exit_after_rename`, `test_interrupted_delete_then_restart` |
| D5 | 거절 기록은 보관 기간까지, 프로젝트마다 최근 20,000건만 둡니다. 넘은 것은 시간별 수로 셉니다. | `222113f30` | `test_shared_disk_reserve_includes_refusal_index` |
| B1, B3, B5 | 백업은 결정을 따르고, 없는 사진의 수와 결정 번호를 알립니다. 비교 도구는 해시를 먼저 대조합니다. | `c07ef0396` | `test_backup_before_promotion`, `test_replay_refuses_substitution`, `test_backup_reports_missing_review_original` |
| B2, B4 | 재검 목록이 상세와 같은 이유를 싣습니다. 열 수 없는 사진은 `kept`에 이유 `damaged`를 붙이고 409로 안내합니다. | `222113f30` | `test_backup_reason_in_review_queue`, `test_truncated_photo` |
| L1–L4 | 잠금 안에서 판정을 다시 읽고, 부품으로 겹침을 막고, 미확정 결정을 한 가지로 거절하고, 내용으로 형식을 정합니다. | `752df015f` | `test_undo_during_candidate_send`, `test_same_part_two_views`(2건), `test_blind_candidate_does_not_identify_first_pass`, `test_extensionless_photo` |
| W1 | 합격 보관을 꺼도 남은 장수를 적습니다. | `f3c0d9723` | `LineOriginals.crosscheck.test.tsx` |

**삭제 절차.** 2차 점검 뒤에 바꿨습니다. 색인은 후보만 고르고, 삭제를 허락하는 것은 원장뿐입니다. 프로젝트 잠금은 어느 단계에서도 잡지 않습니다. 삭제할 사진을 50장씩 나누어 다음 순서로 확인합니다.

1. 원장을 처음부터 끝까지 읽어 그 해시를 가리키는 라인 결정을 모두 찾습니다. 색인에 빠진 결정이 있으면 색인을 고칩니다.
2. 모든 결정이 끝났고 각자의 기간이 지났을 때만 진행합니다. 기다리는 결정, 원장에 없는 결정, 다른 사진을 가리키는 결정이 하나라도 있으면 남깁니다.
3. 파일의 이름을 `.<해시>.leaving`으로 바꿉니다. **이 순간이 삭제의 기준입니다.** 누군가 읽고 있는 사진은 이번 정리에서 건드리지 않습니다.
4. 1을 시작한 뒤 원장에 쓰인 것이 있는지 묻고, 있으면 그 결정들을 다시 읽습니다. 삭제할 수 없게 된 사진은 이름을 되돌립니다. 3보다 먼저 저장된 판정은 이때 반드시 보입니다.
5. 확정하지 않은 사진의 종류와 원인을 세어 적고, 색인에 적은 뒤 파일을 지웁니다.

이름을 바꾼 채 서버가 꺼지면 다음 정리가 먼저 이름을 되돌리고 1부터 다시 합니다.

**공간이 부족할 때의 삭제**는 이전에 정한 순서대로 기간 전에도 지웁니다. 확인 절차는 같고 기간만 보지 않습니다. 기다리는 사진은 지우지 않습니다.

**비용.** 개발용 컴퓨터에서 합성 원장으로 쟀습니다. 다른 작업이 같이 돌아 부하(1분 평균)는 약 5.5였습니다. 결정 200,000건(283 MB)인 원장을 처음부터 끝까지 읽는 데 0.47초, 사진 100,000장의 보관 여부를 묻는 데 1.68초였고, 백업이 사진의 해시를 다시 계산하는 속도는 초당 2.7 GB였습니다. 이 조건에서 한 번 잰 값이며 다른 서버의 시간을 말하지 않습니다.

**남은 것**

- 두 번째 확인자가 보는 재검 목록의 항목에는 `revision`이 있습니다. 사람의 불합격은 바로 확정되므로, `재검`이면서 `revision`이 1인 라인 항목은 첫 의견이 합격이라는 뜻이 됩니다. 이름표 후보의 거절에서는 막았지만 목록 자체의 이 단서는 두 사람 확인의 규칙에 속해 바꾸지 않았습니다.
- 부품 번호를 보내지 않은 사진은 파일과 그림으로만 겹침을 확인합니다. 그래서 고정 평가에는 넣지 않습니다. 번호를 잘못 보낸 사진과 번호 없이 다시 찍은 사진은 구별하지 못합니다.
- 분류 학습의 기본 분할(`store.assign_splits`)도 같은 부품 키의 사진을 한쪽에 둡니다. 한 이름표의 사진이 모두 한 부품이면 학습에 넣으므로 그 이름표는 검증 사진이 없습니다. 이미 나눈 사진은 옮기지 않습니다.
- 라인 키를 가진 장비가 비밀 키 형식의 내용을 정상 사진의 뒤에 붙여 보내면 그 사진은 보관되고 백업이 거절됩니다. 이전부터 있던 동작이며 이번에 바꾸지 않았습니다.

### 2차 점검에 대한 답

[2차 점검](crosscheck-lineorig-round2-2026-12-22.md)의 항목과 바꾼 내용입니다. 점검의 시험은 `test_crosscheck_lineorig_round2_2026_12_22.py`에 있으며, L-2, L-3, L-4의 시험 5건만 예상 실패로 남아 있습니다. 판정 보호를 맡은 다른 변경에서 고칩니다.

| 번호 | 바꾼 것 |
|---|---|
| A-1–A-3 | 보관 폴더의 경로 확인, 사진 읽기, 정리가 프로젝트 잠금과 라인 응답 안에서 일어나지 않습니다. |
| A-4 | (12절의 C1 뒤로는 이 경로가 없고 응답은 `재검`입니다.) 당시의 답: 응답은 평소의 시간 안에 `합격`으로 나갑니다. 사진은 다른 라인 사진처럼 별도 스레드가 파일로 저장하고, 저장하지 못하면 기록에 이유가 남습니다. 재검으로 보내는 쪽을 고르지 않은 것은 판정의 근거가 사람의 확정이며 사진 저장이 아니기 때문입니다. |
| A-5 | 멈춘 저장 스레드를 다음 요청이 다시 시작합니다. |
| D-1 | 설계대로 둡니다. 확정할 수 없는 기록의 사진을 남기면 한도를 영구히 채웁니다. 설명서에 같은 뜻을 적고, 곧 삭제할 장수와 삭제한 장수를 종류와 원인별로 화면에 보입니다. |
| D-2, D-3 | 위 삭제 절차 |
| D-4 | 해시가 맞는 원본은 덮어쓰지 않습니다. 해시가 맞지 않는 파일은 원본을 대신하지 못합니다. |
| D-5 | 명시적인 삭제이므로 막지 않습니다. 확인 화면에 두 번째 확인을 기다리는 결정 수와 확정하지 않은 재검 수를 보이고, 같은 수를 프로젝트 밖의 `deleted-projects.jsonl`에 남깁니다. |
| D-6–D-13 | 합격 폴더만 있어도 세고, 있는 파일만 공간으로 계산하고, 알 수 없는 파일을 한도에 넣고, 이번 실패를 이전 만료보다 먼저 알리고, 보류한 사진은 기간 전에도 세고, 보관을 꺼도 24시간의 실패를 남기고, 폴더가 아니라 결정으로 종류를 정하고, 읽는 중인 사진은 삭제하지 않습니다. |
| B-1–B-5 | 백업에 넣을 사진은 결정으로 정합니다. 파일과 색인이 모두 없거나 내용이 바뀐 사진도 백업과 복원이 알립니다. 목록과 상세는 같은 상태를 답합니다. |
| L-1 | 목록의 기준으로 준 기록에도 목록과 같은 조건을 적용합니다. 확정하지 않은 기록, 없는 기록은 첫 의견과 관계없이 같은 422입니다. |
| L-5, L-6 | 사진마다 받은 모든 부품 번호를 원장에서 모으고 후보와 평가 목록에 남깁니다. 다시 보내도 줄지 않습니다. |
| L-7 | 같은 그림을 다시 저장한 파일은 같은 부품으로 봅니다. 번호 없는 라인 사진은 고정 평가에 넣지 않습니다. |
| L-8 | 파일 이름의 확장자가 내용과 다르면 내용에 맞춥니다. |
| W-1, W-2 | 보관을 꺼도 실패 수와 이유를 보입니다. 원장을 읽지 못한 동안에는 삭제 시각을 약속하지 않습니다. |

이 확인은 한 부품이 학습과 평가 양쪽에 들어갈 가능성을 줄이지만 완전히 막지는 못합니다.

## 10. 보관 사진을 읽는 함수

라인 사진은 파일, 저장을 기다리는 메모리, 원장의 `field_images` 표 가운데 한 곳에 있습니다. 표에는 이전 버전의 사진만 있고 새로 쓰는 코드는 없습니다. 한 곳만 읽는 코드는 보관한 사진을 없는 것으로 처리합니다. 읽는 코드는 모두 `backend/kept_line_photos.py`를 부릅니다. 이름은 바꾸지 않습니다.

| 함수 | 답 |
|---|---|
| `which_kept(db, digests)` | 보관한 것만 담은 `{digest: Kept(size, mark)}`. 사진을 읽지 않습니다. 한 장은 `digest in which_kept(db, [digest])`로 묻습니다. 문자열 하나를 넘기면 `TypeError`입니다. |
| `all_kept(db)` | 보관한 모든 사진의 해시 |
| `kept_photo(db, digest)` | 해시가 맞는 바이트. 없거나 내용이 바뀌었으면 `None` |
| `unverified_photo(db, digest)` | 지금 저장된 바이트. 해시를 확인하지 않습니다. 바뀐 사진과 없는 사진을 나누어 안내하는 곳만 씁니다. |
| `kept_picture(db, digest)` | 사진이 보여 주는 그림의 식별자(`pixel_identity`). `None`은 대조할 수 없다는 뜻이며 다른 그림이라는 뜻이 아닙니다. |
| `is_kept_soon(db, digest)` | 프로젝트 잠금을 쥔 코드가 한 장을 물을 때 씁니다. 폴더가 1초 안에 답하지 않으면 `False`입니다. |
| `photo_states(db, digests)` | `kept`, `being_written`, `in_ledger`, `deleted`, `missing`, `not_kept`, `unknown` 가운데 하나 |

- `db`는 원장을 연 연결입니다. `mes`로 붙인 연결과 원장을 바로 연 읽기 전용 연결을 모두 받습니다.
- 같은 그림을 다시 저장하면 해시가 다릅니다. 같은 그림인지 묻는 곳은 해시로 거르지 말고 후보의 `kept_picture`를 대조해야 합니다. 대조할 수 없는 사진은 같은 그림일 수 있는 것으로 다룹니다.
- `mark`는 파일이 다시 쓰이면 바뀝니다. 재검 목록은 이 값이 같을 때만 다시 읽지 않습니다. 원장의 표에 있는 사진은 크기로만 구분합니다.
- `not_kept`에는 기간이 지난 합격 사진도 들어갑니다. 색인의 행을 함께 지우기 때문입니다.
- `kept_picture`를 빼면 표준 라이브러리만 씁니다. 업그레이드 도구는 새 버전에서 복사한 파일로 이전 버전 위에서 돌기 때문입니다.
- `fieldImageAvailable`은 사람이 사진으로 판정하는 기록인지를 뜻합니다. 파일을 쓰기 전에 결정과 함께 적으므로 지금 열 수 있다는 뜻이 아닙니다. 자동 합격, 자동 불합격, 추론하지 못한 재검은 사진이 있어도 이 값이 없습니다. 거둔 합격의 목록(`carried.waiting`)은 이 값과 보관 여부를 함께 봅니다.

`test_kept_line_photos.py`는 파일로 보관한 사진을 없다고 답하면 실패합니다. 같은 파일의 시험은 `backend`, `deploy`, `scripts`의 파이썬 코드에서 이 표의 이름을 쓰는 함수를 찾습니다. 허용한 함수는 없습니다.

**잠금과 사진 읽기.** 라인의 응답은 프로젝트 잠금을 기다립니다. 그래서 라인 사진은 잠금을 잡기 전에 `line_inference.looked_at(project, decision_id)`로 읽고 대조하며, 잠금 안에서는 그 결과만 씁니다. 잠금 안에서 처음 필요해진 사진은 읽지 않고 `아직 확인하지 못함`으로 다룹니다. 이 답은 합격 쪽으로 기울지 않습니다.

**변경 이력과 복원.** 보관 설정의 변경은 `artifactAudit`에, 두 사람 확인 비율의 변경은 `accessHistory`에 남습니다. 둘은 프로젝트 `catalog.sqlite`의 같은 상태 기록 안에 있으므로 이 파일을 통째로 되돌리면 함께 돌아옵니다. `artifactAudit`은 `artifactAuditOffset`과 함께 되돌려야 합니다. 일부만 골라 되돌리는 도구는 세 값을 모두 되돌리거나 모두 두어야 합니다.

### 같은 사진을 읽는 다른 변경이 바꿀 호출

아직 합치지 않은 변경이 사진을 직접 읽는 곳과 그 자리에 넣을 호출입니다. `from backend.kept_line_photos import …`로 가져옵니다.

| 읽는 곳 | 바꿀 호출 |
|---|---|
| `explanation_access.py`의 같은 사진 확인 | `if digest == file or _kept_picture(db, digest) == content:`로 묻고 `"field_images" in tables` 조건을 뺍니다. |
| `explanation_access.py`의 `_kept_picture` | `data = kept_photo(db, digest)`; `if data is None: return None`. 해시 확인은 필요 없습니다. 기다리는 기록의 사진을 대조할 수 없으면 지도를 숨깁니다. |
| `evaluation_newness.py`의 보관 여부 | `set(which_kept(db, digests))` |
| `evaluation_newness.py`의 원본 읽기 | `{d: data for d in digests if (data := kept_photo(db, d)) is not None}`. 같은 사진인지는 `kept_picture`로 대조합니다. |
| `operation_trends.py`에서 `evidence_url`을 부르는 곳 | `evidence_url(project_id, item, db)`. `db`는 원장을 붙인 연결입니다. |
| `upgrade_comparison.py`의 `photo_bytes` | `return kept_photo(db, key)` |
| `upgrade_comparison.py`의 `judged` | `elif which_kept(db, [digest]):` |
| `deploy/upgrade`의 `tool_files` | `kept_line_photos.py`를 더하고, 도구는 `from kept_line_photos import …`를 먼저, 없으면 `from backend.kept_line_photos import …`를 씁니다. |
| `carried.py`의 `keep_line_word` | `pixels = kept_picture(db, item["photoHash"])`; `if pixels: line_pixels(db, item, pixels)`. 접수할 때 저장한 값이 있으면 다시 읽지 않습니다. |

## 11. 통합할 때 볼 것

### 통합 지도에서 지금과 다른 문장

- C3의 "옛 사진과 사람의 판정을 이어받은 합격 사진만 남깁니다": 이제 이어받은 합격의 사진도 파일입니다. 원장의 표에는 이전 버전의 사진만 있습니다.
- C3의 `line_originals.read`와 D14의 `line_inference.py:705`: 두 함수는 없어졌습니다. `backend/kept_line_photos.py`를 부릅니다(10절).
- C3의 `carried.py:396`: 이 브랜치에는 없는 `keep_line_word`입니다. 그 코드가 있는 브랜치에서 바꿉니다.
- D13의 "모두 `access.audit`이나 `append_audit`을 씀": 이 브랜치의 보관 설정 변경은 `artifactAudit`에 적습니다.

### 여러 브랜치가 고치는 파일에서 바꾼 줄

| 파일 | 바꾼 곳의 시작 줄 |
|---|---|
| `backend/api/v2/line_inference.py` | 3, 20, 320, 360, 485–494, 680, 708(잠금 전에 사진을 읽는 함수), 757–805, 937, 958 |
| `backend/api/v2/carried.py` | 42, 455, 460, 511, 1472–1479 |
| `backend/api/v2/review_queue.py` | 654 |
| `backend/api/v2/label_quality.py` | 354, 358 |
| `backend/api/v2/routes.py` | 718, 725 |
| `backend/api/v2/store.py` / `anomaly.py` | 395 / 21 |
| `backend/api/v2/project_removal.py` | 5, 13, 19, 33–96, 139 |
| `backend/assistant/decision_preview.py` | 9, 131, 268, 278 |
| `backend/team_restore.py` | 23, 702–721, 780, 788, 933, 967–1000 |

### 합칠 때 지켜야 하는 것

- 사진 표를 직접 읽는 함수가 새로 들어오면 `test_kept_line_photos.py`가 그 이름을 대며 실패합니다.
- `rc-perf-1`의 재검 목록은 사진이 바뀌었는지를 `Kept.mark`로 알 수 있습니다. 원장의 표에 있는 사진은 크기로만 구분하므로 그 브랜치의 쓰기 번호를 함께 가져와야 합니다.
- 고정 평가에서 부품 번호를 요구하는 문장은 `ft-evalsheet-1`의 `unnumbered_parts.py`가 들어오면 그쪽을 따릅니다. 지금은 `field_learning.UNNUMBERED` 하나입니다.
- `fieldImageAvailable`이 비어 있는데 사진이 파일로 있는 경우: 거둔 합격에는 남아 있지 않습니다. 자동 합격, 자동 불합격, 점수 없는 재검에는 설계대로 없습니다.
- L-2, L-3, L-4의 시험 5건은 12절에서 정리했습니다.

### 알고 남긴 것

- 폴더·실시간 검사의 사진을 고정 평가에 넣거나 도우미가 판정을 미리 볼 때, 그 검사 사진은 여전히 잠금 안에서 읽습니다. 라인 사진이 아니며 이전과 같습니다.
- 접수할 때 그림을 적지 못한 라인 기록(이전 버전의 기록, 풀 수 없는 사진)을 사람이 판정하면 `keep_line_word`가 그 사진을 잠금 안에서 한 번 읽습니다. 이전 버전의 사진은 원장에 있고, 새 기록은 접수할 때 그림을 적으므로 읽지 않습니다.
- 후보나 평가로 고르지 않은 라인 사진의 그림 식별자는 저장하지 않습니다. 같은 그림의 다른 파일이 받은 번호는 그 파일을 고를 때 알게 됩니다.

### 시험한 것

`mvl`은 개발용 컴퓨터, `mvr`은 개발 서버, `mvg`는 GitHub Actions입니다. 전체 백엔드 시험은 돌리지 않았습니다.

| 어디 | 무엇 | 결과 |
|---|---|---|
| `mvg` 51118505244 (`7132e618c`) | 보관·복원·판정·학습 27개 파일 | 통과 682, 실패 2, 예상 실패 6, 건너뜀 3. 실패 2건은 설치·복원 스크립트를 실행하는 시험이며 `mvr`에서는 통과했습니다. |
| `mvr` | 같은 범위의 22개 파일을 셋으로 나눔 | 192 통과 / 145 통과, 예상 실패 1 / 250 통과, 예상 실패 5, 실패 2. 하나는 부하 90대에서 실제 학습이 600초를 넘긴 것이고, 하나는 시험의 준비가 빠진 것이라 `2651e008a`에서 고쳤습니다. |
| `mvl` | 바꾼 코드의 이름이 나오는 나머지 파일 2,722건 | 통과 2,694, 실패 10, 예상 실패 3, 건너뜀 15. 실패 4건은 이 브랜치의 것이라 고친 뒤 통과했고, 6건은 macOS에서만 실패하며 리눅스에서 통과했습니다. |
| `mvg` 51160269763 (`5041df091`) | `test_crosscheck_paths.py`, 실제 CPU 학습 포함 | 통과 38, 건너뜀 1 |
| `mvg` 51131819471 (`2651e008a`) | 웹 형식·린트·단위 시험·빌드 | 통과. 같은 웹 파일로 `mvr`에서 단위 시험 2,035건 통과 |
| `mvg` 51150149070, 51154650745 | 가짜 자료 브라우저 시험 | 통과 11, 통과 25 |
| `mvg` 51162618482 | `line-originals`, `review-state` (실제 백엔드) | 통과 7 |
| `mvr` | 라인 재검·확정, 저장 공간, 현장 사진, 프로젝트 삭제 승인 (실제 백엔드) | 통과 29와 2. `review-state` 4건은 학습이 시작되지 않아 멈췄고 위의 `mvg`에서 통과했습니다. |

돌리지 않은 것: 전체 백엔드 시험, `web/e2e-team`, Windows, 실제 라인.

## 12. 판정 규칙 브랜치와 합친 것 · 2026년 12월 23일

`eb22b4286`을 합쳤습니다. 규칙의 이름은 `verdictout-report-2026-12-23.md`의 것입니다.

### 충돌한 파일

| 파일 | 고른 것 | 근거 |
|---|---|---|
| `carried.py` | 양쪽의 import. `keep_line_photo`는 다시 넣지 않고 `keep_line_word`가 `kept_picture`를 부름 | 10절의 약속. 원장의 표만 읽으면 파일로 보관한 사진의 그림을 모름 |
| `field_learning.py` | 이 브랜치의 고정 절차에, 합친 쪽의 두 사람 확인 검사를 더함 | 더 엄격한 쪽을 모두 유지 |
| `line_inference.py` | 접수할 때 그림을 적는 줄과, 결정 뒤에 사진을 넘기는 줄을 모두 유지 | 서로 다른 일 |
| `operation_trends.py` | 기다리는 합격을 뺀 수(합친 쪽), 원장을 넘기는 `evidence_url`(이 브랜치) | 더 엄격한 수, 10절 |
| `review_queue.py` | 양쪽의 import | 서로 다른 일 |
| `apiTypes.ts`, `generated.ts` | 합친 쪽을 두고 다시 생성 | 생성 파일 |

### 규칙에 맞춘 것

| 규칙 | 바꾼 것 |
|---|---|
| C1 | 라인이 합격을 이어받지 않으므로 이어받은 합격을 위한 보관 규칙은 이전 버전의 기록에만 남습니다. 그 기록은 업데이트 뒤 재검이 되어 사람이 확정할 때까지 사진을 지우지 않습니다. |
| C3 | 프로젝트 삭제가 세는 두 번째 확인 대기는 비율을 직접 계산하지 않고 `decision_records.needs_second_check`에 묻습니다. 이전 버전의 1~99는 모든 합격으로 읽습니다. |
| C4 | 첫 의견을 알 수 없다는 문장을 `api-v2.md`와 코드의 주석에서 지웠습니다. |
| 한 가지 현재 판정 | 삭제가 세는 재검에 `pass_stops`가 막은 합격을 더했습니다. 사람이 합격으로 확정한 라인 사진이라도 `pass_stops`가 막으면 이름표 후보와 고정 평가에 쓰지 않습니다. 출구 표에 `project_removal._open_work`와 `field_learning._line_record` 두 줄을 더했습니다. `GET /field/line-photos`는 `decision_response`를 거치므로 따로 줄이 없습니다. |
| 두 사람 확인 | 고정한 뒤 판정이 다시 두 번째 사람을 기다리는 라인 사진은 고정 평가의 `unverified`로 셉니다. 확인 설정을 끈 뒤에도 그 기록이 기다리는 동안은 같습니다. |

새 알림 종류와 새 합격 중지 조건은 없으므로 `notice_body.ALERTS`와 `pass_stops.CONDITIONS`는 바꾸지 않았습니다.

### 기대가 바뀐 시험

| 시험 | 전 | 지금 | 근거 |
|---|---|---|---|
| `test_crosscheck_lineorig_round2_2026_12_22.py::test_storage_barrier[carried]` | 응답 `합격` | 응답 `재검`. 저장이 멈춰도 응답이 기다리지 않는다는 확인은 그대로 | C1 |
| `test_one_verdict_at_every_exit.py::test_every_way_out_has_a_row` | | 두 줄 추가 | 출구 표의 규칙 |

`test_kept_line_photos.py::test_a_pass_taken_back_can_be_decided_on_its_photo`는 대역 함수의 인수만 바꿨습니다.

`web/e2e-http/line_review_fixture.py`는 사진을 판정한 모델을 프로젝트에 등록합니다. 모델이 하나도 없는 프로젝트는 설정을 잃은 것으로 읽어 모든 합격을 재검으로 보입니다(`pass_stops.settings_kept`, 합친 쪽의 `0923b99a9`부터 판정에도 적용). 기대는 바꾸지 않았습니다. `fx-linehard-1`의 `c0b177683`과 같은 줄입니다.

예상 실패 표시: `test_blind_filtered_count` 3건은 통과하므로 지웠습니다. `test_blind_summary`와 `test_blind_empty_reason`은 아직 실패하므로 `Part B (C4):`로 이름을 바꿨습니다. 이 배포는 두 번째 사람이 첫 판정을 모른다고 말하지 않습니다.

### 이후의 차례에 남긴 것

- **막힌 자동 합격의 사진.** 화면과 파일은 재검으로 말하지만 사진은 첫 답을 따라 합격 사진으로 보관합니다. 기본 7일이고, 공간이 부족하면 먼저 지우며, 백업에 넣지 않습니다. 재검 목록에도 아직 나오지 않습니다. 재검 목록이 막힌 합격을 담게 될 때 `line_originals._word`도 같은 조건을 받아야 합니다. 자동 합격이 닫힌 동안 모든 자동 합격이 여기에 들어가면 기다리는 사진이 한도를 채울 수 있으므로, 그때 한도를 함께 정해야 합니다.
- **부품을 증명하지 못한 사진**(`verdicts.capture_unproven`). 이 필드를 적는 코드는 아직 없습니다. 들어오면 그 부품 번호로는 학습과 평가의 겹침을 확인할 수 없으므로 고정 평가에서 빼야 합니다.
- 라인 재검이 두 번째 확인 없이 남는 뒤의 표시(부품 확인 설계 2.9의 28, 38, 43번)는 그 기능과 함께 바꿉니다.

### 보안 점검의 두 관찰에 대한 답

- **시작한 뒤 첫 재검 목록.** 사진으로 확정할 수 있는 라인 재검의 사진을 모두 한 번씩 읽어 해시를 대조하고 끝까지 풀어 봅니다. 그 뒤에는 파일이 다시 쓰이지 않는 한 읽지 않습니다. 프로젝트 잠금은 쥐지 않으므로 라인의 응답은 기다리지 않습니다. 한 장에 1.6 MB JPEG은 약 12 ms, 14.5 MB PNG는 약 70 ms입니다(2448×2048 합성 사진, 개발용 컴퓨터, 부하 13~17에서 12회의 중앙값, 디스크에서 읽는 시간은 제외). 밀린 사진이 1,000장이면 첫 목록이 각각 약 12초와 70초 늦습니다. 읽을 수 없는 사진은 부를 때마다 다시 읽습니다. 없는 사진은 파일이 있는지만 봅니다. `rc-perf-1`의 재검 목록이 들어오면 `Kept.mark`로 이 확인을 나누어 할 수 있습니다.
- **기다리는 사진만으로 한도가 찬 경우.** 기다리는 사진은 지우지 않습니다. 새 사진을 저장하지 않고 그 기록에 `limit_reached`를 남기며, 24시간의 실패 수와 `full` 표시가 저장 공간과 운영 현황에 나옵니다. 사진이 없는 재검도 목록에 남고, 합격하려면 부품을 직접 확인했다고 적어야 합니다. 라인에 보내는 답은 바뀌지 않으므로 접수를 거절하지는 않습니다. 사람이 확정한 사진과 합격 사진은 이때 먼저 지워집니다.

### 합친 뒤에 돌린 시험

| 어디 | 커밋 | 무엇 | 결과 |
|---|---|---|---|
| `mvg` 51186416034 | `cb60f6908` | 백엔드 67개 파일, 한 프로세스 | 제한 시간 120분에 끊겨 결과가 없습니다. 아래에서 나누어 다시 돌렸습니다. |
| `mvg` 51209542198 | `095cdc487` | 이 브랜치의 시험, 출구 표, 판정 시험 28개 파일 | 통과 920, 실패 4, 예상 실패 30, 건너뜀 3 |
| `mvg` 51216674422 | `095cdc487` | 충돌한 파일을 읽는 나머지 시험 39개 파일 | 통과 1,054, 실패 7, 예상 실패 3, 건너뜀 12 |
| `mvr` | `650ebdd72` | `test_review_security_third*` 2개 파일 | 통과 6, 예상 실패 1 |
| `mvg web` 51223400056 | `8471272dc` | 형식·정적 검사, 단위 시험, 빌드 | 통과 |
| `mvg http` 51223994148 | `8471272dc` | 브라우저 `line-originals`, `line-review`, `storage-admin` | 통과 12, 실패 2. `line-review`의 두 건은 위의 모델 등록으로 고쳤습니다. |
| `mvg http` 51225919623 | `0f833bfb6` | 고친 뒤 `line-review`, `line-confirm-click` | 통과 5 |
| `mvg team` 51224759724 | `8471272dc` | 팀 서버 브라우저 `line-review`, `second-check`, `waiting-pass` | 통과 4, 실패 1. `waiting-pass.spec.ts` 138·158행이며 합친 쪽에서 온 실패로 알려진 것입니다. |

첫 묶음의 실패 4건은 `eb22b4286`만 꺼내 같은 컴퓨터(`mvl`)에서 돌려도 실패합니다. 이 브랜치에서 고치지 않았습니다.

- `test_crosscheck_verdict_round6_2026_12_22.py::test_concurrent_settings_and_decision`, `::test_settlement_and_dispute_same_revision`: 두 요청을 동시에 보내므로 돌릴 때마다 결과가 다릅니다. 두 커밋 모두에서 통과한 적도 실패한 적도 있습니다.
- `test_crosscheck_paths.py::test_upgrade_that_returns_a_stale_repeat_takes_its_copy_out_of_the_pass_folder_once`: 이전 버전이 만든 합격 사본을 기다리다 시간이 끝납니다.
- `test_review_verdict_fixes_2026_12_18.py::test_the_upgrade_follows_withdraws_or_marks_unverified_each_line_pass_of_an_earlier_version`: 준비 단계에서 이전 버전의 합격이 이미 재검입니다.

둘째 묶음의 실패 7건도 고치지 않았습니다. 다섯 건은 합친 쪽에서 온 실패로 알려진 것입니다.

- `test_raise_during_read`
- `test_inspection_carry.py`의 `test_worker_carry_block_and_resolution`, `test_running_inspection_uses_new_target_on_next_photo`, `test_review_can_confirm_or_overturn_an_automatic_detection_reject`
- `test_inspection_runs.py::test_grouped_rejection_returns_every_copy_before_the_next_stale_pass_can_commit`

나머지 두 건은 `test_inspection_runs.py::test_overlapping_review_commits_verify_every_revision_and_keep_both_ledgers_atomic`의 두 경우입니다. 이 시험과 시험이 부르는 `inspection.py`, `photo_pages.py`, `review_claims.py`, `decision_records.py`는 `eb22b4286`과 같습니다. 합친 쪽에서 직접 돌려 보지는 않았습니다.

## 13. 재검인 합격은 이름표 후보도 평가의 정답도 아닙니다 · 2026년 12월 23일

검사 사진의 합격은 다른 모든 출구에서 재검이어도 이름표 후보 `OK`로 보내거나 고정 평가의 정답 `OK`로 고정할 수 있었습니다. 같은 사진이 다른 검사에서 불합격이 된 경우가 그 예입니다. 그런 정답은 불량을 찾은 모델을 틀렸다고 하고 놓친 모델을 맞았다고 합니다. 라인 사진은 12절에서 이미 막았습니다.

| 어디 | 바꾼 것 |
|---|---|
| `field_learning._require_pass` | 두 출구가 함께 쓰는 한 가지 물음입니다. 기록의 판정, `decision_records.pass_held`, `pass_stops.Stops.reason`이 모두 합격이라고 할 때만 통과합니다. 이유의 목록을 따로 두지 않습니다. 검사 사진은 409 `pass_stopped`, 라인 사진은 전과 같이 409 `line_not_confirmed`입니다. |
| `record`, `_line_record` | 기록을 읽을 때 묻습니다. |
| `_require_unchanged` | 프로젝트 잠금 안에서 다시 묻습니다. 후보로 보낼 때와 라인 사진을 고정할 때 부릅니다. 검사 사진을 고정할 때는 잠금 안에서 `record`를 다시 부르므로 거기에서 묻습니다. |
| `_unsettled_truth`(14절에서 `_present_truths`가 됨) | 합격으로 고정한 사진의 기록이 지금 합격이 아니면 두 사람 확인을 기다리는 사진과 같이 셉니다. 고정 목록에서는 빼지 않고, 다시 합격이 되면 정답으로 돌아옵니다. |

- **모델의 합격.** `검토 대상으로 표시`해 보내면 모델의 합격도 `OK`를 제안하므로 같은 물음을 받습니다. 멈춘 모델 합격은 원래 검사에서 사람이 확정한 뒤 보낼 수 있습니다.
- **두 사람 확인을 기다리는 판정**은 전과 같이 `second_check_pending`입니다.
- **불합격, 종류만 분류한 기록, 시험 검사**의 동작은 바꾸지 않았습니다. 불합격으로 고정한 사진이 나중에 합격으로 바뀌면 정답은 불합격으로 남습니다.
- **비교.** 기다리는 사진이 한 장이라도 있으면 비교 전체를 거절하는 것이 전부터의 동작이며, 멈춘 정답도 같습니다. 그 사진만 빼고 비교하지는 않습니다. 다른 검사의 불합격이 옳을 때의 길은 14절에서 정했습니다.
- **비용.** 고정한 사진마다 기록 한 줄과 같은 그림의 판정을 읽습니다. 최대 500장이며 라인의 응답이 쓰는 잠금은 쥐지 않습니다.

출구 표에는 `photo_example`(이름표 후보), `photo_truth`(고정하는 순간), `kept_truth`(고정한 뒤)를 더했습니다. `WAYS_OUT`의 `field_learning._line_record`는 `field_learning._require_pass`가 되었고 `field_learning._unsettled_truth`가 늘었습니다. 잠금 직전에 시작한 멈춤은 `test_field_learning_stops.py`가 확인합니다.

기대가 바뀐 기존 시험은 없습니다. `test_v2_field_learning.py`의 `test_proposals_and_holdouts_are_bound_to_the_displayed_review`와 `test_trial_proposals_keep_their_origin_and_compare_before_a_pass_hold`는 손으로 쓴 기록에 판정이 없어서, 실제 기록처럼 `verdict`와 `humanVerdict`를 적었습니다. 앞의 시험은 프로젝트에 모델도 등록합니다.

| 어디 | 커밋 | 무엇 | 결과 |
|---|---|---|---|
| `mvr` | 커밋 전 | 새 시험, 현장 사진 재학습, 라인 사진 보관 2개 파일 | 통과 88, 실패 2(위의 두 고정 자료) |
| `mvr` | 커밋 전 | 출구 표, 현장 사진 재학습 | 통과 228, 실패 1(새 시험의 보조 함수가 없는 칸을 읽음), 예상 실패 24 |
| `mvr` | `aab2c0278`의 시험, `286f59dd8`의 `field_learning.py` | `test_field_learning_stops.py` | 실패 8, 통과 4. 고치기 전에는 멈춘 합격이 후보와 정답이 됩니다 |
| `mvg` 51236100779 | `aab2c0278` | 이 모듈과 두 출구를 읽는 16개 파일 | 통과 615, 실패 0, 예상 실패 26, 건너뜀 0 |

## 14. 고정한 합격은 지금의 판정으로 셉니다 · 2026년 12월 23일

13절의 규칙만으로는 합격으로 고정한 사진이 정말 불량이었을 때 비교를 다시 할 길이 없었습니다. 고정 목록은 그대로 두고, 사진을 빼지 않으며, 두 번째 고정 목록도 만들지 않습니다.

| 고정할 때 | 지금 읽히는 판정 | 정답 |
|---|---|---|
| 합격 | 합격 | 합격 |
| 합격 | 사람이 정한 불합격 | 불합격. 두 모델이 모두 찾아야 하는 불량입니다 |
| 합격 | 재검(기다림, 멈춤, 의견이 다름), 두 사람 확인 전 | 없음. 비교 전체를 거절합니다 |
| 합격 | 모델만 말한 불합격 | 없음. 아래에 이유를 적었습니다 |
| 불합격 | 무엇이든 | 불합격. 두 사람 확인을 기다리는 동안에만 없음 |

- **저장한 것은 고쳐 쓰지 않습니다.** `field_learning._present_truths`가 읽을 때마다 셉니다. 사진을 다시 합격으로 확정하면 정답도 다시 합격입니다. 라인 사진도 같습니다.
- **모델만 말한 불합격.** 모델이 불합격이라고 한 사진을 사람이 합격으로 고정한 뒤 그 판정을 되돌리면 기록은 모델의 불합격으로 읽힙니다. 이때 사람의 결정은 없습니다. 모델의 말을 정답으로 쓰면 그 모델을 자기 답으로 채점하게 되므로 결정을 기다리는 사진으로 셉니다.
- **저장한 비교 결과.** `field_learning.comparison_stands`가 모든 정답이 지금도 같은지 묻습니다. 다르면 두 모델을 다시 실행합니다. 비교하는 동안 판정이 바뀌면 저장하지 않고 409 `holdout_changed`입니다.
- **운영 모델 지정.** `designation._preview`는 맞지 않는 결과를 비교하지 않은 것과 같이 다룹니다(`candidateField` 없음, `fieldComparisonRequired`). `designate`는 거래 안에서 다시 묻고 409 `field_comparison_required`로 거절합니다. 지정 이력의 `candidateField`는 그날의 값으로 남습니다. 운영 모델이 없는 프로젝트에서는 비교할 상대가 없으므로 미리보기가 전과 같이 묻지 않습니다.
- **수.** 고정 평가의 요약과 비교 결과에 `changedSinceFreeze`가 늘었습니다. 합격으로 고정했지만 지금 불합격으로 세는 사진의 수입니다. 화면은 0보다 클 때만 한 문장으로 보입니다. 409 `invalid_holdout`은 결정을 기다리는 사진의 수를 말합니다.
- **두 사람 확인.** `send_candidate`는 잠금 전에만 두 사람 확인을 물었습니다. 그 사이에 설정이 켜지면 한 사람의 합격이 후보가 되었습니다. `_require_second_person`을 잠금 안에서도 부릅니다.

기대가 바뀐 시험은 다음과 같습니다.

| 시험 | 전 | 지금 | 이유 |
|---|---|---|---|
| `test_field_learning_stops.py`의 `test_a_frozen_pass_that_its_person_rejects_is_no_truth` | 재검(정답 아님) | 불합격 정답. 이름은 `test_a_frozen_pass_rejected_later_is_a_defect_every_model_has_to_catch` | 위의 규칙 |
| 출구 표의 `kept_truth` | 합격 또는 재검 | 불합격도 읽고 `changedSinceFreeze`를 함께 확인 | 위의 규칙 |

출구 표의 `test_a_frozen_pass_is_a_truth_only_while_it_is_one`은 `test_a_frozen_pass_is_worth_what_its_record_reads_now`가 되었고 상태 `rejected after the freeze`가 늘었습니다. `WAYS_OUT`의 `field_learning._unsettled_truth`는 `field_learning._present_truths`가 되었습니다.

**통합할 때 볼 것.** `designation.py`에서 `_preview`의 `comparison_stands` 조건(671~677행)과 `designate`의 거래 안 확인(752~754행, 770~777행. 행 번호는 15절의 변경 뒤의 것입니다)은 이 파일의 주변 줄을 바꾸는 다른 브랜치와 합친 뒤에도 둘 다 남아야 합니다.

| 어디 | 커밋 | 무엇 | 결과 |
|---|---|---|---|
| `mvr` | `cc1fc634f`의 코드와 시험(커밋 전) | `test_field_learning_stops.py`, `test_v2_field_learning.py`, `test_operating_model.py` | 통과 128, 실패 0 |
| `mvr` | 같음 | 두 타입 생성기와 각각의 `--check` | 최신 |
| `mvr` | `cc1fc634f` | 출구 표 `test_one_verdict_at_every_exit.py` | 통과 216, 실패 0, 예상 실패 24(전부터 적힌 것) |
| `mvr` | 새 시험, `6268b6a1b`의 `field_learning.py`와 `designation.py` | `test_field_learning_stops.py` | 실패 11, 통과 11. 잠금 전에 켠 두 사람 확인과 지정 직전의 불합격이 모두 200으로 지나갑니다. 일부는 새 칸 `changedSinceFreeze`가 없어서 실패합니다 |
| `mvg web` 51242567936 | `857407b20` | 타입 검사, 린트, 단위 시험, 빌드 | 성공. 206개 파일, 시험 2,047건 통과 |
| `mvg pytest` 51243011028 | `857407b20` | 이 모듈들을 읽는 26개 파일(출구 표 제외) | 통과 545, 실패 0, 예상 실패 2, 건너뜀 9(학습 엔진이나 가중치가 없는 기계) |

브라우저 시험과 전체 백엔드 시험은 실행하지 않았습니다.

## 15. 판정 규칙 브랜치의 마지막 수리와 합친 것 · 2026년 12월 23일

`JaeHongChoe/fx-verdictout-1`의 `3b8020416`을 합쳤습니다. 합친 커밋은 `75e549a44`입니다. 부모는 `bf28d597d`와 `3b8020416`입니다. 이 브랜치가 다음 통합에 내는 것은 그 뒤의 커밋을 포함한 마지막 커밋입니다.

### 충돌한 곳

| 파일 | 판정 규칙 브랜치 | 이 브랜치 | 남긴 것과 이유 |
|---|---|---|---|
| `carried.py` 가져오기 | `record_recovery` | `kept_line_photos`의 세 함수 | 둘 다 |
| `carried.py` `keep_line_word` | 라인 사진을 판정 기록에서 직접 읽고, 이어서 `record_recovery.answered`를 부름 | 라인 사진을 `kept_picture`로만 읽음 | 읽는 함수는 이 브랜치의 것 하나입니다. `answered`와 손상된 기록을 그대로 두는 아래의 답은 판정 규칙 브랜치의 자리에 그대로 있습니다 |
| `field_learning.py` 고정 사진의 정답 | 원장을 `decision_records.reading`으로 읽음 | 두 사람 확인만 묻던 함수를 `_present_truths`로 바꿈 | `_present_truths`가 `reading`으로 읽습니다 |
| `review_queue.py` 가져오기 | `live_copies` | `line_originals` | 둘 다 |
| `review_queue.py` `_act` | `asked`를 기억하고, 맡기와 놓기에서 항목을 `second_item`으로 바꿈 | 잠금을 `line_inference.without_photos()`로 감쌈 | 판정 규칙 브랜치의 문장이 이 브랜치의 `with` 안에 순서대로 있습니다. `second_item`은 검사 사진만 읽으므로 라인 사진을 묻지 않습니다 |
| `decision_preview.py` 가져오기 | `pass_stops` | `line_inference` | 둘 다 |
| `test_one_verdict_at_every_exit.py` 가져오기 | `live_copies` | `project_removal` | 둘 다 |
| `line_review_fixture.py` | 학습 작업을 없을 때만 넣고, 원장의 사진을 직접 고쳐 손상을 만듦 | 손상을 `line_photos.damage`로 만듦 | 작업은 없을 때만 넣고, 손상은 `damage`로 만듭니다. 새 사진은 원장에 없습니다 |
| `OperationOverview.tsx` | `StoppedNotice` | `LineOriginalsNotice` | 둘 다 보입니다 |
| 생성한 타입 두 파일 | | | 개발 서버에서 다시 만들었습니다 |

### 이번에 더한 것

1. **지정 직전에 다시 한 비교.** `designation.designate`는 잠금 안에서 저장된 비교의 수가 미리보기의 `candidateField`와 같은지도 묻습니다. 그 사이 사진을 다시 판정하고 비교까지 다시 했다면, 새 결과는 맞지만 사람이 본 것은 이전의 수입니다. 409 `field_comparison_required`로 거절합니다.
2. **기다리는 고정 사진의 이름.** `GET /field`의 `holdout.waiting`이 사진마다 이름, 검사, 이유, 정하는 자리를 줍니다. 이유는 판정 목록과 같은 문장입니다(`decision_records.decision_response`). 두 번째 사람일 수 있는 사람에게는 기다린다는 것만 말합니다. 화면은 장수와 사진마다 그 자리로 가는 버튼을 보입니다. 비교를 거절하는 문장도 이 목록을 가리킵니다.
3. **고정 사진이 있는 검사는 삭제하지 않습니다.** `DELETE /inspections/{run}`은 아무것도 지우기 전에 409 `inspection_in_holdout`과 장수로 거절합니다. 프로젝트 전체의 삭제는 그대로입니다. 검사 사진 한 장만 지우는 기능은 제품에 없습니다. 라인 사진은 보관 기간이 지나 지워져도 고정한 사본이 남고, 부품을 확인해 판정할 수 있으므로 막지 않습니다. 이전 버전에서 이미 검사를 지운 사진은 `inspection_deleted`로 이름을 말합니다.
4. **출구 표의 호스트 실행.** 아래 표에 실행 번호가 있습니다.
5. **`rc-perf-1`과 시험 삼아 합친 결과.** 아래에 있습니다.

판정 규칙 브랜치의 규칙을 이 브랜치의 코드에 맞춘 것은 다음과 같습니다.

- **읽을 수 없는 기록 한 건.** 고정 사진의 기록이 없거나 읽을 수 없으면 그 사진만 `record_missing`으로 기다리고, 요약과 라인 사진 목록은 답합니다. 라인 사진을 후보, 고정 평가, 분할에 넣는 일은 읽을 수 없는 기록이 하나라도 있으면 409 `record_damaged`와 판정 번호로 거절합니다. 그 기록이 같은 부품의 다른 사진일 수 있기 때문입니다.
- **지우는 일.** 이 절의 커밋에서 보관 기간의 정리(`line_originals.sweep`)는 `record_recovery`의 "읽을 수 없는 기록"을 묻지 않았고, 지우지 말아야 할 사진을 지우는 두 경우가 있었습니다. 아래에 잰 것이 있으며, 16절에서 고쳤습니다.
- **시작할 때 프로젝트마다 도는 일.** 정리의 첫 회전은 프로젝트마다 나누어 막혀 있었습니다. 로그가 이제 프로젝트 폴더의 이름을 말합니다. 실제로 시작한 서버와 두 프로젝트로 시험합니다.
- **읽을 수 없는 판정 이력의 합격**은 두 사람 확인이 꺼져 있어도 켜져 있어도 `pass_stopped`이며 후보나 고정 평가가 되지 않습니다.
- **저장된 근거의 칸.** 이 브랜치의 코드는 사진의 근거를 `inspection.carry.read`와 `.get`으로만 읽습니다. 색인으로 읽는 곳은 `line_inference.evaluate`가 같은 요청에서 방금 만든 근거뿐입니다.
- **다시 평가.** 이 브랜치의 문장 가운데 업그레이드 뒤의 해결책으로 다시 평가를 권하는 것은 없습니다.

### 손상된 기록과 사진의 정리: `04075251b`에서 잰 것 (16절에서 고침)

사람을 기다리는 라인 기록 한 건의 글을 여러 방법으로 손상시키고 실제 정리를 400일 뒤의 시각으로 돌려 보았습니다. 개발 서버에서 `04075251b`의 코드로 22가지를 돌렸습니다. 결과 파일은 그 서버의 `/tmp/ft-lineorig-1/probe-sweep.txt`입니다. 손상이 없으면 이 사진은 기한 없이 남습니다.

| 손상 | 정리의 색인이 있을 때 | 정리의 색인도 잃었을 때 |
|---|---|---|
| A. 칸 이름 `verdict`, `source`, `fieldImageAvailable` 안의 한 바이트가 UTF-8이 아님 | **지움** | **지움** |
| B. 객체가 아닌 JSON 값, 또는 칸 이름 `photoHash`의 손상 | 남음 | **지움** |
| 끝의 쉼표, 파일 이름 안의 UTF-8이 아닌 바이트 | 남음. 적힌 판정을 따릅니다 | 남음 |
| 판정 값 안의 UTF-8이 아닌 바이트 | 정리 전체가 멈추고 `ledgerRead`가 `false` | 같음 |
| 중간에서 잘린 글 | 원장의 색인이 쓰기를 거절해 재지 못함 | 같음 |

- **A의 이유.** 칸을 읽지 못하면 `_word`는 판정이 없는 기록을 불합격으로, 판정할 근거가 없는 기록을 채점하지 못한 요청으로 읽습니다. 둘 다 기간이 지나면 지울 수 있는 사진입니다. 공간이 모자랄 때의 `_make_room`도 같은 함수를 씁니다(읽어서 확인했고 돌려 보지 않았습니다).
- **B의 이유.** 사진을 가리키는 기록이 없어 주인 없는 파일로 지웁니다. 백업에는 정리의 색인이 들어가므로 보통의 복원에서는 이 경우가 되지 않습니다(`team_restore._archive_tree`를 읽어서 확인했습니다).
- **드러나지 않습니다.** 지운 경우 모두 상태의 `ledgerRead`가 `true`입니다.
- **잃는 것.** 판정은 바뀌지 않고 합격이 나가지도 않습니다. 재검할 사람이 볼 사진이 없어지므로 부품을 직접 확인해야 합니다. 다음 시작이 그 기록을 다른 자리에 옮기기 전에 정리가 돌아야 생깁니다.

판정 규칙 브랜치의 마지막 커밋과 합칠 때 고칩니다. UTF-8이 아닌 글을 알아보는 `record_recovery.as_text`가 그 커밋과 함께 오기 때문입니다.

1. `_word`는 판정이 세 단어 가운데 하나가 아니거나 `source`가 `api`가 아니면 `UNKNOWN`입니다. 그 사진은 남습니다.
2. `sweep`, `_remove`, `_make_room`은 `UNREADABLE`을 한 번 묻고, 읽을 수 없는 줄이 있는 프로젝트에서는 아무것도 지우지 않습니다. 상태의 `ledgerRead`가 `false`입니다. 다음 시작도 바꾸지 못하는 줄이 있으면 정리는 계속 꺼져 있고, 저장소가 가득 차면 새 사진을 받지 않아 그 기록이 재검으로 남습니다. 지운 사진은 되돌릴 수 없으므로 이쪽이 안전합니다.
3. 상태와 관리자 화면은 어느 프로젝트의 정리가 왜 꺼져 있고 무엇을 해야 하는지(백업에서 그 줄을 복원) 말합니다.
4. A와 B, 그리고 남는 경우를 시험으로 붙잡습니다.

### 기대나 방법이 바뀐 시험

| 시험 | 전 | 지금 | 규칙 |
|---|---|---|---|
| `test_field_learning_stops.py`의 `decide`, 출구 표의 `rejected` | 이미 정한 사진에 `override=True`로 다시 판정 | `as_on_screen`: 먼저 되돌리고, 화면이 보내는 때에만 `override=True` | 판정 시험은 그 상태의 화면이 보내는 것을 보냅니다. 확인하는 결과는 그대로입니다 |
| `test_v2_field_learning.py`의 `test_proposals_and_holdouts_are_bound_to_the_displayed_review` | 손으로 만든 검사 파일에 `run` 표가 없고 `decisions`의 칸이 모자람 | 제품과 같은 표와 줄을 넣음. 확인은 그대로 | 읽을 수 없는 검사의 합격은 모든 출구에서 재검입니다 |

고정한 사진을 되돌리지 않고 한 요청으로 다시 판정하는 경우는 화면이 보내지 않지만 서버는 받습니다. `as_on_screen`으로 바꾸면서 빠졌던 이 경우를 두 시험이 다시 붙잡습니다. 출구 표의 상태 `rejected directly after the freeze`와 `test_a_frozen_photo_decided_over_a_standing_decision_is_worth_the_new_one`입니다. `override`가 없으면 409 `already_decided`, 이전 판이면 409 `revision_conflict`이고 아무것도 바뀌지 않습니다. 지금의 판으로 보내면 200이고, 기록에는 되돌리기 없이 합격 다음에 불합격이 남으며, 고정한 정답은 불합격이 됩니다.

약해진 확인은 없고, 새로 붙인 표시도 없습니다.

- **뗀 표시 두 건.** `test_crosscheck_lineorig_round2_2026_12_22.py`의 `test_blind_summary`와 `test_blind_empty_reason`(`Part B (C4)`)이 통과합니다. 판정 규칙 브랜치가 첫 사람의 의견이 두 번째 사람에게 드러나던 두 곳을 닫았습니다. 확인은 그대로이고 엄격한 표시만 뗐습니다.
- **남은 표시.** 출구 표의 예상 실패 24건은 전부터 적힌 것이며 이 브랜치의 것이 아닙니다.

### `rc-perf-1`과 합칠 때의 `line_inference.py`

`git merge-tree`로 이 브랜치와 `rc-perf-1`의 `630eaf83d`(판정 규칙 브랜치의 `3b8020416`을 이미 포함)를 합쳐 보았습니다. 생성한 파일을 빼면 충돌은 `line_inference.py`의 여섯 곳과 출구 표의 가져오기뿐입니다. 그 뒤의 `17b1544a4`는 시험 두 파일만 바꿔서 충돌하는 곳이 같습니다. 아래의 해결을 이 브랜치 밖의 시험용 커밋에서만 돌렸고, `rc-perf-1`의 것은 이 브랜치에 하나도 넣지 않았습니다.

두 표시는 같은 물음(한 번 읽어 확인한 사진을 다시 읽어야 하는가)에 답하지만 사진이 있는 곳이 다릅니다. `Kept.mark`는 원장 옆의 파일이 다시 쓰였는지를 파일의 번호와 시각으로 압니다. 원장 안의 사진에는 크기밖에 없어서, 같은 크기로 바뀐 사진을 놓칩니다. `mark_image_writes`는 원장이 쓰기마다 번호를 새로 주므로 바로 그 경우를 압니다. 그래서 **파일은 `Kept.mark`, 원장 안의 사진은 원장의 쓰기 번호**입니다. 원장 안의 사진은 이전 버전이 넣은 것뿐이며, 새 사진은 이 브랜치부터 파일로 갑니다.

| 곳 | 남는 표시 | 이유 |
|---|---|---|
| 가져오기 | | 둘 다. `line_originals`와 `model_binding` |
| `record_line`에서 재검 사진을 남기는 곳 | 없음 | 원장에 사진을 쓰지 않습니다. `item["fieldImageAvailable"] = True` 한 줄이며 `mark_image_writes`를 부르지 않습니다 |
| `_readable`의 설명 | 둘 다 | 열쇠의 셋째 값은 마지막 쓰기의 표시입니다 |
| `_ledger` 다음의 함수들 | 둘 다 | `looked_at`, `without_photos`, `check_photo`는 그대로 둡니다. **`mark_image_writes`는 `backend/kept_line_photos.py`로 옮기고** `line_inference`가 가져옵니다. 원장의 사진 표를 이름으로 부르는 코드는 그 파일에만 있어야 하며, `test_only_the_reader_reads_the_table_of_photos`가 다른 곳의 것을 거절합니다. `rc-perf-1`의 시험이 부르는 `line_inference.mark_image_writes`도 그대로 있습니다 |
| `unreadable_photos`의 설명 | 둘 다 | |
| `unreadable_photos`의 본문 | 파일은 `Kept.mark`, 원장 안의 사진은 쓰기 번호 | 번호를 얻지 못하면(원장이 바쁘거나 읽기 전용) 그 사진은 매번 읽습니다. 엄격한 쪽입니다 |

`rc-perf-1`의 `has_images`와 `counted`는 `which_kept`가 대신하므로 없어집니다. 충돌 표시 밖에 남는 `counted = has_images`부터 `except`까지의 여섯 줄도 아래로 바꿔야 합니다. 그대로 두면 이름이 없어 오류가 납니다.

```python
    if _looked.get() is not None:
        return {digest for digest in digests if _looked.get().get(digest) is not None}
    ledger = _ledger(db)
    kept = which_kept(db, digests)
    stored, writes = {digest for digest, photo in kept.items() if photo.mark[0] == "ledger"}, {}
    if stored:
        try:
            mark_image_writes(db)
            writes = dict(db.execute("select digest,n from mes.field_image_writes where digest in "
                                     "(select value from json_each(?))", (json.dumps(list(stored)),)).fetchall())
        except sqlite3.OperationalError:
            pass  # the ledger is busy or read-only: those are read this time
    bad = set()
    for digest in digests:
        if digest not in kept:
            bad.add(digest)
            continue
        # A photo of the ledger without a number says nothing about its bytes: it is read every time.
        mark = writes.get(digest) if digest in stored else kept[digest].mark
        key = (ledger, digest, mark) if mark is not None else None
        with _readable_guard:
            if key in _readable:
                continue
        data = kept_photo(db, digest)
        if _photo_fault(data, digest):
            bad.add(digest)
        elif key:
            with _readable_guard:
                _readable.add(key)
    return bad
```

나머지 다섯 곳은 다음과 같습니다.

```python
from backend.kept_line_photos import kept_photo, mark_image_writes, unverified_photo, which_kept
from . import calibration, decision_records, designation, drift_watch, field_evidence, inspection, inspection_region, line_commissioning, line_keys, line_originals, model_binding, pass_invariant, review_claims, routes, store, verdicts

            item["fieldImageAvailable"] = True  # line_originals.keep, below, once the decision is committed

_readable = set()  # (ledger file, digest, mark of its last write) of the kept photos this process has read and decoded once

# after _ledger: _looked, looked_at, without_photos and check_photo as here; no mark_image_writes in this file

    queue. A photo that was read once is read again only after another write of it: a file beside the ledger tells
    by its own mark, a photo in the ledger by the number the ledger gives each write of it (a replaced photo can
    have the same length). One that fails is read every time.
```

`backend/kept_line_photos.py`에는 `photo_states` 앞에 `rc-perf-1`의 `mark_image_writes`를 글자 그대로 넣고, 두 설명을 맞춥니다.

```python
# in the docstring of the module
read-only. Nothing is written except by ``mark_image_writes``, and every statement is read to its end, so the ledger can be detached afterwards.

# in Kept
    # Another one after the file was written again: what was read under this mark still holds. For a photo in the
    # ledger only its size; whoever remembers one of those asks ``mark_image_writes``.
```

출구 표의 가져오기는 `live_copies`, `model_binding`, `opinions`, `pass_stops`, `project_removal`을 모두 둡니다.

### 돌린 시험

코드의 마지막 커밋은 `7f4354208`입니다. 그 뒤의 커밋은 이 문서만 바꿉니다. 개발 서버의 결과 파일은 그 서버의 `/tmp/ft-lineorig-1/`에 있습니다.

| 어디 | 커밋 | 무엇 | 결과 | 결과 파일 |
|---|---|---|---|---|
| `mvg pytest` 51318319009 | `4747d8e52` | **출구 표**와 관련 시험 21개 파일 | 통과 1,190, 실패 0, 예상 실패 34, 건너뜀 3 | |
| `mvg web` 51328111040 | `7f4354208` | 타입 검사, 린트, 단위 시험, 빌드 | 성공. 210개 파일, 시험 2,062건 통과 | |
| `mvg team` 51330070395 | `7f4354208` | `waiting-pass`, `second-check`, `review-claude-guard`, `line-review`, `line-resume` | 통과 8, 실패 0 | |
| 개발 서버 | `2dc23b20a` | 라인 사진과 보관의 여섯 파일, `test_verdict_merge`, `test_round6_cut` | 통과 208, 실패 0 | `2dc23b20a-ledger.txt`, `-kept.txt`, `-round2.txt` |
| 개발 서버 | `7f4354208` | 판정 규칙 브랜치의 나머지 17개 파일 | 통과 662, 실패 0, 예상 실패 2, 건너뜀 12 | `7f4354208-join1.txt`, `-join2.txt`, `-join3.txt` |
| 개발 서버 | `c51e1a52b` | 삭제와 보관함, 손상된 기록, 시작 | 통과 149와 하위 시험 53, 실패 0 | `c51e1a52b-life.txt`, `-waiting.txt` |
| 개발 서버 | 시험용 합치기 | `rc-perf-1`의 두 시험 파일, 사진을 읽는 시험 두 파일 | 통과 69와 74, 실패 0, 예상 실패 5(그 브랜치의 표시) | `trial2-perf.txt`, `trial2-kept.txt` |
| 개발 서버, CPU | `e4b3a2eca`(코드는 `7f4354208`과 같음) | 실제 백엔드의 브라우저 시험 10개: `review-state`, `apply`, `viewer`, `line-review`, `line`, `line-originals`, `line-confirm-click`, `field`, `designate-field-comparison`, `lifecycle` | 통과 24, 실패 0 | `e4b3a2eca-http.txt` |

돌리다가 고친 것과 결과가 없는 실행은 다음과 같습니다.

- `c51e1a52b-learn.txt`의 실패 한 건은 위에 적은 손으로 만든 검사 파일입니다. `4747d8e52`에서 고쳤고 51318319009에 들어 있습니다.
- `2dc23b20a`의 `mvg web`은 실패했습니다. 현장 화면이 `WaitingTruths`를 가져오지 않았습니다. `7f4354208`에서 고쳤습니다.
- `trial-kept-first.txt`의 실패 한 건은 `mark_image_writes`가 사진 읽는 파일 밖에 있던 첫 해결입니다. 위의 해결은 고친 것입니다.
- `mvg pytest` 51306145719(합친 커밋 `75e549a44`)는 51분 뒤에 호스트 기계가 꺼져 결과가 없습니다. 같은 파일을 둘로 나누어 위의 실행으로 돌렸습니다.

- `mvg http`는 세 번(51326445433, 51328693418, 51331566750) 모두 시험을 시작하기 전에 선택 엔진의 가중치 파일을 내려받다가 끝났습니다. 그래서 개발 서버에서 돌렸습니다.

전체 백엔드 시험, `web/e2e` 전체, Windows, GPU에서의 시험은 실행하지 않았습니다.

## 16. 판정 규칙 브랜치의 마지막 커밋과 합친 것 · 2026년 12월 24일

`JaeHongChoe/fx-verdictout-1`의 `d07536ddf`를 합쳤습니다. 합친 커밋은 `be9632f41`이고 부모는 `5c11e87ab`와 `d07536ddf`입니다. 수리와 시험은 그 뒤의 커밋에 있습니다.

### 충돌한 곳과 표시 없이 어긋난 곳

| 곳 | 남긴 것 |
|---|---|
| `operation_trends.py` 가져오기 | 둘 다(`which_kept`와 `field_evidence`) |
| `administrator.md` 검사 삭제의 4번 | 두 문장 모두. 고정 평가의 사진이 있으면 삭제하지 않는다는 문장이 앞에, 사람의 불합격은 삭제해도 남는다는 문장이 뒤에 있습니다 |
| `line_originals._ledger` (충돌 없음) | 원장을 따로 여는 연결입니다. `record_recovery.as_text`를 부릅니다. 부르지 않으면 `UNREADABLE`이 쓰는 함수가 없어 `GET /field/line-photos`가 실패합니다 |
| `field_learning._sent_parts` (충돌 없음) | 색인은 손상되기 전에 적은 기록을 가리킬 수 있습니다. 목록은 그런 기록을 건너뛰고, 후보, 고정 평가, 분할은 409 `record_damaged`와 판정 번호로 거절합니다 |
| `field_learning._part` (충돌 없음) | 읽을 수 없는 표본 배정(`field_evidence.assigned`가 빈 값을 주는 것)은 부품 번호 없이 온 사진과 다릅니다. 목록은 답하고, 결정에 쓰는 곳은 409 `record_damaged`로 거절합니다 |

### 삭제한 검사의 불합격 (J2-1)

규칙은 판정 규칙 브랜치의 코드가 지킵니다. 이 브랜치의 출구는 `pass_stops`를 묻기 때문에 따로 바꾼 코드가 없습니다. `test_field_learning_stops.py`의 두 시험이 붙잡는 것은 다음과 같습니다. 고정한 합격과 같은 사진을 다른 사람이 다른 검사에서 불합격으로 판정하고 그 검사를 삭제해도, 고정한 사진은 계속 기다리고 비교는 거절됩니다. 삭제한 검사에서 불합격이던 사진을 새 검사에서 합격으로 판정해도 이름표 후보나 고정 평가가 되지 않습니다. 다른 사람의 합격은 이것을 끝내지 못하고, 불합격을 준 사람이 그 사진을 합격으로 판정하면 다시 합격입니다. 검사 삭제의 순서는 고정 평가의 거절, 남은 확인의 거절, 불합격의 보관(`carried.keep_words`), 삭제입니다.

### 손상된 기록과 사진의 정리

1. `_word`는 `source`가 `api`가 아니거나 판정이 `재검`, `합격`, `불합격`이 아니면 `UNKNOWN`입니다. 그 사진은 남고 `heldPhotos`에 셉니다. 어디에서 왔는지 말하지 않는 기록도 사진을 가리키는 기록으로 셉니다. 정리의 색인을 잃어도 같습니다.
2. `sweep`, `_remove`, `_make_room`은 지우기 전에 원장 전체에 읽을 수 없는 기록이 있는지 한 번 묻습니다(`_require_readable`). 있으면 그 프로젝트에서는 아무 사진도 지우지 않습니다. 원장은 2,000줄씩 나누어 읽습니다. 한 줄이 약 1.9 KB인 100,000줄에서 이 물음은 0.13초, 가장 긴 한 걸음은 9 ms였습니다(개발용 Mac의 CPU, 같은 SQL만 잰 값).
3. 상태의 `check.ledgerRead`는 `false`이고 `check.off`가 프로젝트 이름, 건수, 앞의 결정 번호 다섯 건까지, 이유와 할 일을 말합니다. 공간을 확보하려다 알게 된 때에도 바로 남깁니다. 관리 화면의 `라인 사진 보관`이 같은 문장을 보입니다.

15절의 A와 B는 이제 지우지 않습니다. C 가운데 끝의 쉼표와 파일 이름 안의 바이트는 전에는 그 기록의 판정을 따라 정리를 계속했지만, 이제 정리가 멈춥니다.

대가는 정한 대로입니다. 그런 프로젝트에서는 사진이 계속 쌓이고, 한도에 도달하면 새 사진을 보관하지 못해 새 재검이 사진 없이 남습니다. UTF-8이 아닌 글은 서버가 실행 중에도, 나머지는 다음 시작에서 판정 규칙 브랜치의 `set_aside`가 라인에 보낸 답으로 다시 씁니다. 다시 쓸 수 없는 기록이 남으면 정리는 꺼진 채입니다. 백업에도 없는 기록을 사람이 정리하는 길은 뒤의 일입니다(R25 옆의 줄).

남는 한계는 다음과 같습니다.

- 정리의 색인을 잃은 데 더해, 읽을 수는 있으나 사진을 가리키지 않는 기록(칸 이름 `photoHash`의 한 글자가 다른 글자로 바뀐 것, 또는 라인에 보낸 답도 없어 `set_aside`가 사진 없이 다시 쓴 것)의 사진은 주인 없는 파일입니다. 두 보관 기간 중 긴 기간이 지나면 지웁니다. 색인이 있으면 남습니다.
- 칸 이름 `fieldImageAvailable`의 한 글자가 다른 글자로 바뀌고 다른 근거도 없는 재검은 채점하지 못한 요청과 구별할 수 없어, 기간이 지나면 지웁니다.
- 백업(`left_out`)은 읽을 수 없는 기록이 있어도 자동 합격의 사진을 뺍니다. 그 기록과 자동 합격이 같은 파일을 쓰는 때에는 그 사진도 빠집니다.

### 기대나 방법이 바뀐 시험

- `line_photos.record_pass`는 합격을 만들기 전에 `carried.ensure`를 부릅니다. 마지막 커밋부터 아직 대조하지 않은 프로젝트의 라인 합격은 503으로 거절되며, 제품의 요청도 먼저 대조합니다. 이 도우미를 쓰는 시험의 확인은 그대로입니다.
- 규칙 J2-1로 바뀔 것으로 본 두 시험은 바뀌지 않았고, 판정 규칙 브랜치의 마지막 커밋 그대로입니다. 그 브랜치의 보고서가 이유를 적습니다. `test_carried_decisions.py:361`은 파일 이름만 같은 다른 사진의 시험이고, `test_record_recovery_2026_12_23.py:425`는 어느 사진의 것인지 알 수 없는 불합격의 시험입니다. 그런 불합격은 검사를 삭제하면 끝납니다.
- 약해진 확인은 없고, 새로 붙이거나 뗀 표시도 없습니다.

### 돌린 시험

제품 코드의 마지막 커밋은 `dc1ee4e30`이고, 시험의 마지막 커밋은 `58a4aab84`입니다. 그 뒤의 커밋은 이 문서만 바꿉니다. 시험은 모두 호스트 기계에서 돌렸습니다. 개발 서버에서는 두 타입 생성기만 돌렸습니다.

| 어디 | 커밋 | 무엇 | 결과 |
|---|---|---|---|
| `mvg pytest` 51387420677 | `dc1ee4e30` | 정리, 라인 사진, 학습, 추이, 복구, 삭제와 판정 규칙 브랜치가 바꾼 시험의 21개 파일 | 통과 693, 실패 4, 예상 실패 2, 건너뜀 0 |
| `mvg pytest` 51392615939 | `9a42b472d` | 앞의 실패가 있던 세 파일과 바뀐 도우미를 쓰는 파일을 포함한 8개 파일 | 통과 279, 실패 1 |
| `mvg pytest` 51394982155 | `58a4aab84` | **출구 표**, `test_field_learning_stops.py`와 관련 시험, 모두 18개 파일 | 통과 1,163, 실패 0, 예상 실패 34, 건너뜀 3 |
| `mvg web` 51402945702 | `58a4aab84` | 타입 검사, 린트, 단위 시험, 빌드 | 성공 |
| `mvg http` 51403710064 | `58a4aab84` | 실제 백엔드의 브라우저 시험 11개 파일 | 통과 38, 실패 1(알려진 실패) |
| `mvg team` 51410396208 | `f889d2887` | `waiting-pass`, `second-check`, `review-claude-guard`, `line-review`, `line-resume` | 통과 8, 실패 0 |

- 첫 실행의 실패 네 건은 시험의 준비가 제품의 순서와 달랐던 것이고 `9a42b472d`에서 고쳤습니다. 둘째 실행의 실패 한 건은 삭제하기 전의 이유를 잘못 기대한 것이고 `58a4aab84`에서 고쳤습니다. 두 번 모두 제품 코드는 바꾸지 않았습니다.
- `mvg http`의 실패는 `trends.spec.ts`의 110번째 줄에서 시작하는 시험입니다. 첫 오류는 시험의 대역에서 난 `Route is already handled`이고, 다른 브랜치에서 고친 알려진 실패입니다. 여기에서는 고치지 않았습니다. 그래서 이 시험이 그 뒤에 확인하는 것은 이 커밋에서 확인하지 못했습니다.

전체 백엔드 시험, `web/e2e` 전체, 개발 서버의 시험, Windows, GPU에서의 시험은 실행하지 않았습니다.

## 17. 판정 규칙 브랜치의 고친 커밋과 합친 것 · 2026년 12월 24일

`JaeHongChoe/fx-verdictout-1`의 `81e258836`을 합쳤습니다. 합친 커밋은 `1bbc2b568`이고 부모는 `246223e77`과 `81e258836`입니다. 이 브랜치의 수리와 시험은 그 뒤의 커밋에 있습니다.

### 충돌한 곳

| 곳 | 남긴 것 |
|---|---|
| `carried.py`, `review_queue.py`, `test_v2_operation_trends.py`의 가져오기 | 둘 다 |
| `field_learning.py`의 가져오기 | 이 브랜치의 것. 그 브랜치가 뺀 `review_claims`는 이 브랜치도 쓰지 않습니다 |
| `field_learning._present_truths` | 이 브랜치의 함수. 그 브랜치의 `_unsettled_truth`는 이 함수로 바뀌어 있습니다. 그 브랜치가 고친 규칙(두 사람 확인을 끈 때에도 기록이 뒷받침하지 않는 판정은 세지 않는다)은 `_reads`가 `decision_records.show_verdict`로 묻기 때문에 이미 지켜지며, 설명에 적었습니다 |

두 생성 파일은 자동으로 합쳐진 것과 생성기가 만든 것이 같습니다.

### 사람의 합격을 쓰는 이 브랜치의 자리

이 브랜치는 판정 이력의 항목이나 표본 배정을 쓰지 않으며, 새 칸도 더하지 않습니다. 사람의 합격을 세거나 보내거나 보이는 자리는 다음과 같습니다.

| 자리 | 전 | 지금 |
|---|---|---|
| `line_originals._word` (정리, 공간 확보, `기다리는 사진`의 수, 백업) | 저장한 말만 읽었습니다. 이력이 뒷받침하지 않는 사람의 합격은 `사람이 확정함`, 표본 배정이 손상된 자동 합격은 `합격`으로 보아 기간이나 공간 때문에 사진을 지웠습니다. 모든 화면은 그 기록을 재검으로 보입니다 | 사람을 기다리는 사진입니다. 누군가 다시 판정할 때까지 지우지 않고 백업에 넣습니다. `history_entries.UNSUPPORTED_GOOD`과 `field_evidence.ODD_ASSIGNMENT`를 묻습니다(`_held_sql`) |
| `line_originals.lost` (백업과 복원의 안내) | 표본 배정이 손상된 자동 합격은 살피지 않았습니다 | 살핍니다 |
| `GET /field/line-photos` | 이력이 뒷받침하지 않는 합격도 확정된 사진으로 나왔습니다(판정은 재검으로 보임) | 나오지 않습니다. `라인 재검`의 목록이 그 사진을 묻습니다 |
| `project_removal._open_work` (삭제하기 전의 건수) | 이력을 읽을 수 없는 검사 사진의 합격을 두 번째 사람을 기다리는 것으로 셌습니다 | 확정하지 않은 재검으로 셉니다. `awaits_second`와 `unmatched`를 따로 묻습니다 |
| 이름표 후보, 고정 평가, 비교, 운영 모델의 지정 | `show_verdict`와 `pass_stops`로 묻습니다 | 같습니다. 시험을 더했습니다 |

라인 기록의 합격에서 표본 배정만 손상된 것은 `GET /field/line-photos`에 재검으로 남아 있고, 후보와 고정 평가로 보낼 수 없습니다. 재검 목록이 그 기록을 묻지 않는 것은 판정 규칙 브랜치의 R81입니다.

비용은 다음과 같습니다(개발용 Mac의 CPU, 메모리 안의 20,000건으로 재어 100,000건으로 환산). 한 줄이 약 2 KB인 저장된 합격 100,000건을 읽을 때 자동 합격은 0.24초에서 1.33초, 사람의 합격은 0.27초에서 2.89초가 됩니다. 1시간마다 하는 정리와 백업에서만 읽으며, 한 번에 2,000건까지 읽습니다. 확정된 라인 사진의 목록은 사람의 합격 100,000건에서 1.4초가 더 걸립니다.

### 남는 한계

16절의 네 가지는 그대로입니다. 하나를 더 적습니다. 부품 번호 없이 표본의 묶음으로만 부품을 아는 기록에서 표본 배정이 손상되고 사람이 그 사진을 다시 판정하면, 판정 규칙 브랜치의 `store_line`이 손상된 배정을 기록에서 뺍니다. 그 뒤에는 부품 번호 없이 받은 사진과 같아서, 고정 평가에는 넣을 수 없고 이름표 후보로는 보낼 수 있습니다. 전에도 같았습니다.

### 준비만 바뀐 시험

`test_v2_field_learning.py`의 `test_proposals_and_holdouts_are_bound_to_the_displayed_review`와 `test_trial_proposals_keep_their_origin_and_compare_before_a_pass_hold`는 손으로 적은 사람의 합격에 이력이 없었습니다. 모든 버전이 적는 이력을 넣었습니다. 앞의 시험은 검사 파일의 판정 시각에도 시간대를 붙였습니다. 대조할 때 원장의 기록을 그 파일에서 다시 쓰기 때문입니다. 확인은 그대로입니다.

### 돌린 시험

시험은 개발 서버(CPU)와 hosted 실행에서만 돌렸습니다.

| 곳 | 커밋 | 무엇 | 결과 |
|---|---|---|---|
| 개발 서버 | `1bbc2b568` | 두 생성기 | 합친 파일과 같음 |
| hosted 백엔드 51515154592 | `610cc5268` | 양쪽이 바꾼 시험과 라인 사진, 현장 학습의 시험. 파일 16개 | 759개 통과, 2개 실패, 예상한 실패 27개, 건너뜀 3개 |
| hosted 백엔드 51522223587 | `93f2b7507` | 합격의 근거, 두 번째 확인, 이력, 복원의 시험. 파일 27개 | 1,095개 통과, 1개 실패, 예상한 실패 33개 |
| 개발 서버 | `79989645c`와 같은 내용 | 준비를 고친 두 시험 | 2개 통과 |
| hosted 백엔드 51527808886 | `93f2b7507` | 이력, 폴더, 수명 주기, 알림, 드리프트의 시험. 파일 26개 | 1,061개 통과, 실패 없음, 예상한 실패 2개, 건너뜀 2개 |
| hosted web 51539051321 | `79989645c` | 형식 검사, lint, 단위 시험, 빌드 | 성공 |
| hosted 백엔드 51540074563 | `79989645c` | `test_v2_field_learning.py`, `test_field_learning_stops.py` | 56개 통과 |
| hosted team 51542151441 | `79989645c` | 파일 5개 | 8개 통과 |
| hosted http 51543727980 | `79989645c` | 파일 13개 | 45개 통과 |
| hosted assistant 51549027743 | `79989645c` | 파일 5개 전부 | 43개 통과 |

실패는 모두 위의 두 시험입니다. 첫 실행에서 둘 다, 둘째 실행에서 앞의 시험이 준비 때문에 실패했고, 고친 뒤 51540074563에서 통과했습니다. 큰 백엔드 실행 셋은 마지막 커밋보다 앞의 커밋에서 돌렸습니다. `610cc5268` 뒤의 커밋은 `test_v2_field_learning.py`와 문서만 바꿉니다.

돌리지 않은 것은 백엔드 전체, `web/e2e` 전체, Windows, GPU를 쓰는 시험입니다.

## 18. 묶음 브랜치와 합친 것 · 2026년 12월 25일

`JaeHongChoe/int-20261222-b2`의 `d70dc04fe`를 합쳤습니다. 합친 커밋은 `7934968c2`이고 부모는 `f5142f3b2`와 `d70dc04fe`입니다. 시작할 때 그 브랜치의 끝도 `d70dc04fe`였습니다. 합친 커밋 뒤의 `ac2821967`은 동작을 두 곳 바꾸고, `9fd006926`은 설명서만, `ae04dfd34`는 시험만 바꿉니다.

### 충돌한 파일

| 파일 | 남긴 것 |
|---|---|
| `backend/api/v2/line_inference.py` (9곳) | 묶음의 요청 경로 전부(`_too_late`, 보관한 불합격, `line_flights.evaluating`, `NotDelivered`, `_reads_differently`, `carries and stored is item`). 그 위에 이 브랜치의 것: 결정을 커밋한 뒤의 `line_originals.keep`, `looked_at`, `without_photos`, `check_photo`, 사진을 읽는 `unverified_photo`, `which_kept`로 다시 쓴 `unreadable_photos` |
| `backend/api/v2/carried.py` | 묶음의 `record_line_copy`와 `keep_line_photo`의 이름, 인자, 돌려주는 값. 사진은 원장의 표 대신 `line_originals.keep_for_review`로 넘깁니다. `keep_line_photo`를 부르는 묶음의 자리 여섯 곳은 그대로입니다 |
| `backend/api/v2/review_queue.py`, `backend/team_restore.py`, `backend/tests/test_crosscheck_paths.py`, `web/src/screens/admin/DecisionsPanel.tsx` | 가져오기만 겹쳤습니다. 둘 다 |
| `backend/tests/test_one_verdict_at_every_exit.py` | 가져오기는 둘 다. `WAYS_OUT`은 묶음의 31줄과 이 브랜치의 3줄. 끝에 더한 시험은 묶음의 것 다음에 이 브랜치의 것 |
| `docs/manual/administrator.md` | 묶음의 4단계와 그 앞의 이 브랜치 문장(고정한 사진이 있는 검사는 삭제할 수 없음) |
| `docs/manual/inspector.md` | 묶음의 글과 이 브랜치의 한 문장(보관하지 못한 이유가 `원본 보관`에 나옴) |
| `src/renderer/services/generated/apiTypes.ts`, `web/src/api/generated.ts` | 생성기가 만든 것. `docs/rebuild/assistant-coverage.md`도 같습니다 |

`field_learning.py`는 충돌하지 않았습니다. `_present_truths`가 남고 `_unsettled_truth`는 없습니다. `backend/assistant/runtime.py`는 묶음과 같은 파일입니다.

### 보관한 사진이 다시 쓰였는지

답하는 곳은 사진마다 하나이고, 그 사진을 가진 저장소입니다. `which_kept`가 어느 저장소인지 말합니다.

| 사진이 있는 곳 | 표시 |
|---|---|
| 원장 옆의 파일, 또는 파일로 가는 중인 메모리 | `Kept.mark` (파일 번호, 고친 시각, 바뀐 시각, 크기) |
| 원장의 `mes.field_images` (이전 버전이 보관한 사진) | `mes.field_image_writes`의 수. `mark_image_writes`와 트리거는 rc-perf-1의 것 그대로이며 `backend/kept_line_photos.py`로 옮겼습니다 |

`_readable`의 키는 원장, 해시, 표시, 크기입니다. 표시가 없는 사진과 읽지 못한 사진은 매번 읽습니다. 새 사진은 원장의 표에 쓰지 않습니다. 라인 요청은 사진을 읽는 동안 프로젝트의 잠금을 기다리지 않습니다(`looked_at`). `watch.py`는 묶음과 같은 파일입니다.

### 합친 뒤에 바꾼 동작 (`ac2821967`)

| 곳 | 전 | 지금 |
|---|---|---|
| `line_originals._held_sql` | 판정한 모델 파일이나 지정 회차가 기록에 없는 이전 버전의 자동 합격은 `합격` 사진이었습니다. 모든 화면은 `MODEL_FILES` 때문에 재검으로 보입니다 | 사람을 기다리는 사진입니다. 지우지 않고 백업에 넣습니다 |
| `line_originals._make_room` | 프로젝트 설정을 읽지 못하면 사진을 보관하지 않았습니다. 묶음은 그때 라인에 재검으로 답하고 사진을 보관한다고 적습니다 | 재검 사진은 디스크에 자리가 있으면 보관합니다. 한도를 모르므로 다른 사진을 지우지 않습니다. 합격 사진은 전처럼 보관하지 않습니다 |

### 뒷받침하지 않는 합격의 사진 (`610cc5268`)

묶음의 조건 목록에 `MODEL_FILES`가 있는 채로 확인했습니다. `modelFingerprint`나 `designationRevision`이 없는 모델의 합격은 그 조건이 `model_files_unconfirmed`로 멈춥니다. 정리한 뒤에도 사진이 남고, 백업에 들어가고, `GET /field/line-photos`에 나오지 않습니다. 색인을 잃은 경우도 같습니다. 두 값을 모두 적은 합격의 사진은 전처럼 기간이 지나면 삭제합니다. 시험은 `test_line_originals_ledger.py`의 `test_a_pass_that_does_not_name_its_model_files_keeps_its_photo_and_is_no_decided_photo`입니다.

### 하나씩만 있는지

양쪽이 바꾼 파이썬 파일과 합치면서 손댄 파일 29개를 `ast`로 훑었습니다. 두 번 정의된 이름은 `test_review_verdict_fixes_2026_12_18.py`의 가져오기 `decision_records`와 `store`뿐이며, 두 부모에 모두 있던 것입니다. 표는 따로 보았습니다. `decision_reasons.MESSAGES` 91개, `WAYS_OUT` 34개, `NOT_ASKED` 19개, `pass_stops.CONDITIONS` 19개에 겹치는 키가 없습니다. `WAYS_OUT`에서 묶음보다 많은 3줄이 이 브랜치의 것이고, 나머지 표는 묶음과 같습니다.

예상한 실패의 표시는 19개로 묶음과 같습니다. 더하거나 뺀 것은 없습니다.

### 바뀐 시험

기대값이 바뀐 시험은 이 브랜치의 하나이며 조정자가 정했습니다. `test_line_photo_parts.py`의 `test_two_files_of_one_picture_with_two_answers_are_not_frozen`은 `conflicting_truth` 대신 `line_not_confirmed`를 기대합니다. 묶음의 `b99a11fe9`가 `rejected_elsewhere`를 라인 기록에도 묻게 했으므로, 같은 사진이 불합격인 동안 그 합격은 모든 화면에서 재검입니다. 어느 쪽이든 고정하지 않습니다. 잠금 안에서 두 답을 견주는 확인은 새 시험 `test_two_answers_for_one_picture_are_compared_under_the_lock_as_well`이 그 조건을 뺀 채로 부릅니다. `GET /field/line-photos`는 그 기록을 재검과 이유 `conflicting_decisions`로 돌려주고, 화면은 재검인 기록을 고르는 목록에 넣지 않습니다(`operationToday.directConfirmation`). 고정할 수 있는 합격으로 보이는 곳은 없습니다.

준비만 바뀐 시험은 다음과 같습니다. 확인은 그대로입니다.

| 시험 | 준비 |
|---|---|
| 묶음의 `test_unproven_side_values_2026_12_22.py`, `test_a_statement_is_still_stored_when_no_photo_can_be_shown` | 원장의 표를 지우던 것을 보관한 파일을 지우는 것으로 |
| 묶음의 `test_crosscheck_existing_linehard_2026_12_22.py`, `test_unreadable_after_scoring_requires_statement` | 같음. 파일이 없으면 준비가 실패합니다 |
| `line_photos.record_pass`와 `web/e2e-http/line_originals_fixture.py` | 묶음의 `record_line` 인자, 합격이 적는 모델 파일. 이번 버전은 라인에 합격을 내보내지 않으므로 그 기록 하나에만 `PASS_RELEASED`를 켭니다 |
| `test_crosscheck_lineorig_2026_12_22.py`의 두 시험 | `line_passes` |
| `test_field_learning_stops.py`의 `frozen_with_a_candidate` | 지정할 모델의 파일 |
| `test_line_originals.py`의 `test_a_file_without_a_hash_is_not_kept` | 부품 번호. 묶음은 나중에 찾을 수 없는 요청의 너무 큰 사진을 기록 없이 거절합니다 |

### 확인할 사람이 먼저 읽을 곳

1. `line_inference.unreadable_photos`와 `kept_line_photos.mark_image_writes`: 표시가 저장소마다 하나인지.
2. `carried.keep_line_photo`와 `line_originals.keep_for_review`: 결정의 거래 안에서 사진을 메모리에 넘기고, 디스크는 기다리지 않습니다. 거래가 되돌려지면 어느 판정의 사진인지 알 수 없는 파일로 남고, 두 보관 기간 중 긴 기간이 지나면 삭제합니다.
3. `line_originals._held_sql`과 `_make_room`: 합친 뒤에 바꾼 동작.

### 알아 둘 것

- **이번 버전에서는 거의 모든 라인 사진이 사람을 기다립니다.** 라인에 합격을 내보내지 않으므로(`line_pass_not_released`) 합격 후보의 사진도 재검 사진으로 보관하고, 사람이 확정할 때까지 지우지 않습니다. 5초마다 16시간 받고 사진이 3 MB이면 하루 약 35 GB이고, 1 TB 디스크의 기본 한도(50 GB)는 약 1.5일분입니다. 한도가 차면 새 재검은 사진 없이 남습니다. 관리자 안내에 적었습니다. 업데이트 안내에도 필요합니다.
- 모델 파일을 적지 않은 합격은 `라인 재검` 목록이 묻지 않습니다. 멈춤은 기록을 다시 쓰지 않기 때문입니다. 그 사진은 누군가 결정 기록에서 다시 판정할 때까지 남습니다.
- 접수 때의 값(`Intake`)이 없는 이전 버전의 합격도 묶음의 `line_basis`가 `stop_unconfirmed`로 멈춥니다. 모델 파일을 적은 기록이 접수 때의 값만 없는 경우의 사진은 `합격` 사진으로 세어 기간이 지나면 지웁니다. 결정에 든 조건은 `MODEL_FILES`이므로 넓히지 않았습니다.

### 돌린 시험

| 곳 | 커밋 | 무엇 | 결과 |
|---|---|---|---|
| 개발 서버(CPU) | 커밋하기 전의 합친 내용 | 라인 사진, 현장 학습, rc-perf-1과 fx-linehard-1의 시험. 파일 17개. `/tmp/ft-lineorig-1/t10a-*.txt` | 522개 통과, 14개 실패, 예상한 실패 2개. 실패는 모두 시험의 준비였습니다 |
| 개발 서버(CPU) | 같은 내용, 준비를 고친 뒤 | 앞에서 실패한 시험. `t10b-*.txt` | 16개 통과 |
| 개발 서버(CPU) | `9fd006926` | `test_one_verdict_at_every_exit.py` 전부. `t10c-1.txt` | 337개 통과, 예상한 실패 29개 |
| 개발 서버(CPU) | `9fd006926` | hosted에서 돌리지 않는 시험 파일 5개와 `test_line_originals_ledger.py`. `t10c-2.txt`, `t10c-3.txt` | 96개 통과, 예상한 실패 2개 |
| 개발 서버(CPU) | `ae04dfd34`와 같은 내용 | `test_line_photo_parts.py`에서 바꾼 시험과 새 시험. `t10d-1.txt` | 3개 통과 |
| 개발 서버 | `ae04dfd34` | 생성기 셋. `t10-gen4.txt` | 커밋한 파일과 같음 |
| hosted 백엔드 51632828884 | `9fd006926` | 이 변경이 닿는 시험. 파일 78개 | 2,775개 통과, 1개 실패, 예상한 실패 45개, 건너뜀 3개. 실패는 위에서 기대값을 정한 시험입니다 |
| hosted web 51643906035 | `9fd006926` | 형식 검사, lint, 단위 시험, 빌드 | 성공 |
| hosted http 51644951954 | `ae04dfd34` | 파일 13개 | 46개 통과 |
| hosted team 51648977106 | `ae04dfd34` | 파일 5개 | 8개 통과 |
| hosted assistant 51650590792 | `ae04dfd34` | 전부 | 46개 통과 |

`9fd006926` 뒤의 커밋은 `test_line_photo_parts.py`와 이 문서만 바꿉니다.

돌리지 않은 것은 백엔드 전체, `web/e2e`, Windows, GPU를 쓰는 시험입니다. 이전 버전이 만든 실제 설치에서 올리는 것도 확인하지 못했습니다. 이전 버전의 기록은 시험에서 필드를 비워 흉내 냈습니다.

## 19. 묶음 브랜치와 두 번째로 합친 것 · 2026년 12월 25일

`JaeHongChoe/int-20261222-b2`의 `f40b00bf7`을 합쳤습니다. 합친 커밋은 `55fae48d0`이고 부모는 `33257ae64`와 `f40b00bf7`입니다. 뒤의 `cd4f1cc87`은 시험의 계산 하나만 바꿉니다. 합친 뒤에 제품의 동작을 바꾼 커밋은 없습니다.

### 충돌한 파일

| 파일 | 남긴 것 | 이 브랜치에서 옮긴 것 |
|---|---|---|
| `backend/api/v2/carried.py` | 3d의 글 전부 (`line_word`의 `disputed`, `_order_kept`, `keep_line_word(…, acted)`, `verdicts.line_history`, `enter_differences`) | 다섯 자리. `kept_line_photos`의 가져오기, `keep_line_word`의 `kept_picture`, `keep_line_photo`의 `keep_for_review`, `_mark_return`의 `is_kept_soon`, `waiting`의 `which_kept` |
| `backend/api/v2/__init__.py` | 묶음의 `line_response` 라우터 | 그다음 줄에 `line_originals` 라우터 |
| `web/src/api/types.ts`, `web/src/api/http/index.ts`, `web/src/api/fake/index.ts` | 묶음의 `lineResponse` | 그다음에 `lineOriginals` |
| `src/renderer/services/generated/apiTypes.ts`, `web/src/api/generated.ts`, `docs/rebuild/assistant-coverage.md` | 생성기가 만든 것 | 손으로 고치지 않았습니다. 적용 범위 표는 296개 중 도구 179개입니다 |

`carried.py`에서 글이 겹친 곳은 가져오기 한 줄이고, 나머지 네 자리는 git이 합친 결과를 읽어 확인했습니다. 충돌 없이 합쳐진 파일 가운데 양쪽이 바꾼 `access.py`, `line_inference.py`, `operation_trends.py`, `routes.py`, `route_policy.py`, `team_restore.py`, `manual.ts`, `OperationOverview.tsx`, `administrator.md`도 읽었습니다.

### `carried.VERSION`

묶음의 9를 그대로 둡니다. 색인에 담는 내용이 묶음과 다르지 않기 때문입니다. `kept_picture`는 원장에 보관한 사진에서 묶음과 같은 `pixel_identity`를 냅니다. 다른 경우는 둘입니다. 저장된 내용이 기록의 해시와 맞지 않거나 사진이 너무 커서 풀 수 없으면 `kept_picture`는 아무것도 적지 않습니다. 이런 사진에는 번호를 올려도 달라지는 것이 없습니다. 한 번 적은 줄은 다시 비교할 때 지우지 않습니다(`line_pixels`는 `insert or ignore`).

### 보관한 사진에 대한 첫 번째 합치기의 결정

그대로입니다. 묶음의 새 코드에는 `field_images`, `fieldImageAvailable`, `kept_line_photos`, `keep_line_photo`를 새로 쓰는 곳이 없습니다. `record_line`에 붙은 `line_timing.settles`는 사유만 읽습니다. 사진은 전과 같이 결정을 커밋한 뒤에 넘깁니다.

### 바꾼 시험

기대값은 바꾸지 않았습니다. `test_one_verdict_at_every_exit.py`에서 이 브랜치가 더한 계산 `removal_count` 하나를 고쳤습니다. 3d가 더한 세 상태는 검사 사진과 함께 재검인 라인 기록도 만듭니다. 프로젝트를 삭제할 때의 건수는 둘을 모두 세어 2이며, 이것이 맞습니다. 묶음은 `day_count`에서 그 기록을 `line_waits`로 뺐고 `removal_count`도 이제 같은 값을 뺍니다. 전에는 남은 재검이 둘이면 `합격`으로 읽는 계산이기도 했습니다. 지금은 하나보다 많으면 시험이 실패합니다.

`count-marks.py`로 센 표시는 합치기 전후가 같습니다. 이 브랜치가 바꾼 시험 파일에 호출 2개, 건너뜀 1개, 예상한 실패 5개이며 묶음과 비교해 더하거나 뺀 것이 없습니다. 출구 시험의 예상한 실패가 29개에서 31개가 된 것은 묶음이 더한 상태 때문입니다.

두 번 정의된 이름은 `lifecycle.py`의 `ADMISSION_PATHS`와 `test_review_verdict_fixes_2026_12_18.py`의 가져오기 둘뿐이며, 두 부모에 모두 있던 것입니다. 묶음, 합친 것의 순서로 `MESSAGES` 91·91, `WAYS_OUT` 31·34, `NOT_ASKED` 19·19, `CONDITIONS` 19·19, `STATES` 43·43입니다.

### 화면

라인 검토 화면은 이번 합치기로 바뀌지 않습니다. 운영 현황에는 이 브랜치의 사진 보관 알림과 묶음의 `라인 응답 시간 보기`가 처음으로 함께 나옵니다. 운영 현황(알림이 있을 때와 없을 때)과 라인 응답 시간 화면을 가짜 서버로 1366×768과 1920×1080에서 밝은 화면과 어두운 화면으로 찍었습니다. 가로로 넘치는 곳은 없습니다. 이 가운데 네 장을 눈으로 확인했습니다. 화면은 저장소 밖의 `shots/ft-lineorig-1/turn10b/`에 있습니다.

### 확인할 사람이 먼저 읽을 곳

1. `carried.keep_line_word`와 `_mark_return`: 3d의 글 안에 놓인 이 브랜치의 줄.
2. `test_one_verdict_at_every_exit.py`의 `removal_count`.
3. 18절의 `확인할 사람이 먼저 읽을 곳`은 그대로 유효합니다.

### 돌린 시험

서버의 결과는 개발 서버의 `/tmp/ft-lineorig-1/`에 있습니다. 모두 CPU입니다.

| 곳 | 커밋 | 무엇 | 결과 |
|---|---|---|---|
| 개발 서버 | `55fae48d0` | `test_one_verdict_at_every_exit.py` 전부. `t11-exits.txt` | 353개 통과, 3개 실패, 예상한 실패 31개. 실패는 위의 `removal_count`입니다 |
| 개발 서버 | `cd4f1cc87` | 같은 파일의 프로젝트 삭제와 출구 목록 시험. `t11-exits-again.txt` | 45개 통과. 앞에서 실패한 3개를 포함합니다 |
| 개발 서버 | `55fae48d0` | 이 브랜치의 시험 파일 6개. `t11-own.txt` | 245개 통과 |
| 개발 서버 | `55fae48d0` | `test_carried_decisions.py`. `t11-carried.txt` | 9개 통과 |
| 개발 서버 | `55fae48d0` | `test_earlier_records`, `test_earlier_forms`, `test_field_tally`. `t11-earlier.txt` | 339개 통과 |
| 개발 서버 | `55fae48d0` | 라인 응답 시간의 시험 파일 4개. `t11-timing.txt` | 149개 통과 |
| 개발 서버 | `55fae48d0` | hosted에서 돌리지 않는 시험 파일 5개. `t11-held.txt` | 17개 통과, 예상한 실패 2개 |
| 개발 서버 | `55fae48d0` | `integrations/tests`. `t11-line.txt` | 돌지 못했습니다. 서버의 환경에 `pymodbus`, `asyncua`, `zxingcpp`가 없어 파일 11개를 읽는 중에 멈췄습니다. 아래의 hosted로 대신합니다 |
| 개발 서버 | `55fae48d0` | 생성기 셋 | 합친 커밋의 파일을 만들었습니다 |
| hosted 백엔드 51668994078 | `55fae48d0` | 이 변경이 닿는 시험. 파일 81개(출구 시험은 서버에서만) | 2,756개 통과, 실패 없음, 예상한 실패 23개, 건너뜀 10개 |
| hosted 라인 51682144574 | `cd4f1cc87` | Linux의 `integrations/tests` | 570개 통과, 실패 없음, 건너뜀 47개 |
| hosted web 51685055348 | `cd4f1cc87` | 형식 검사, lint, 단위 시험, 빌드 | 성공 |
| hosted http 51686523418 | `cd4f1cc87` | 라인과 운영 화면의 파일 8개 | 35개 통과, 실패 없음 |

돌리지 않은 것은 백엔드 전체, `web/e2e`, `web/e2e-team`, `web/e2e-assistant`, Windows의 라인 시험, GPU를 쓰는 시험입니다. Windows에서 한 번 실패한 `test_two_frames_for_one_part_is_recheck[opcua-server]`는 Linux 실행에서 실패하지 않았습니다.

## 20. 묶음 전체 시험에서 나온 두 가지 · 2026년 12월 25일

`7beb5f96e`에서 묶음 전체를 돌린 결과(hosted 51692462304)에 실패가 둘 있었습니다. 제품은 바꾸지 않았고 시험 파일 하나만 고쳤습니다. 커밋은 `eeb8d74b6`과 `5e38490bc`입니다.

### 사진이 있다고 적힌 라인 기록의 판정이 422로 거절됩니다

원인은 시험의 전제입니다. 이 브랜치부터 합격한 부품의 사진도 보관하므로 시험의 준비가 넘긴 사진이 `line-passes`에 남습니다. 기록에 `fieldImageAvailable`을 적으면 그 말이 맞습니다. 읽을 수 있는 사진이 있으면 사람은 사진으로 판정하며, 저장할 곳이 없는 부품 확인은 `part_check_not_available`(이 기록에는 부품 직접 확인을 남길 수 없습니다. 판정은 바뀌지 않았습니다.)로 거절합니다. 이 규칙은 이 브랜치보다 먼저 있었습니다(`e0306e2d6`). 부품 확인을 빼고 보내면 200입니다. 파일을 지우면 시험의 요청이 그대로 200입니다.

| 시험 | 바꾼 것 | 이유 |
|---|---|---|
| `test_unmatched_records_2026_12_23.py::test_a_damaged_assignment_of_a_line_record_goes_with_a_persons_decision_only[a kept photo]` | 판정하기 직전에 사진 파일을 지우고, 기록이 여전히 사진이 있다고 적으며 파일이 없는지 확인합니다. 판정에 `photoUnreadable`, `partChecked`, `note`가 저장되는지도 확인합니다. 있던 기대값은 그대로입니다 | 이 브랜치부터 준비가 넘긴 사진을 보관하므로 기록의 말이 맞게 됩니다 |
| 같은 파일의 `test_a_damaged_assignment_of_a_line_record_with_its_photo_is_decided_on_the_photo` | 새 시험입니다. 사진이 온전하면 부품 확인은 422이고 아무것도 바뀌지 않습니다. 부품 확인이 없는 요청은 200이고 `photoUnreadable`을 적지 않습니다 | 앞의 시험이 우연히 확인하던 상태를 따로 확인합니다 |

두 시험은 디스크의 여유 공간도 고정합니다(`room`, `5e38490bc`). 합격한 부품의 사진은 디스크의 5분의 1이 넘게 비어 있을 때만 보관합니다. 개발 서버의 디스크가 80% 차 있어, `eeb8d74b6`을 그곳에서 돌리면 지울 사진이 없어 두 시험이 실패했습니다(통과 120, 실패 2). hosted에서는 통과했습니다.

보관한 파일의 내용이 기록의 사진과 다른 경우는 `test_crosscheck_paths.py::test_the_route_the_queue_and_the_assistant_agree_on_every_kind_of_line_record`의 `kept photo is another photo`가 이미 확인합니다. 부품 확인을 요구하고, 받으면 저장합니다.

### 복원하는 중의 전원 차단: 150번 가운데 143번

이 브랜치가 원인이 아닙니다. 150은 200번 가운데 복원이 끝나기 전에 끊은 횟수입니다. 116번은 쓰는 순간에 끊으므로 언제나 셉니다. 84번은 0에서 복원 시간의 1.1배 사이의 아무 때나 끊는데, 그 복원 시간은 시험이 시작할 때 한 번 잰 값입니다. 그 한 번이 느리면 복원이 끝난 뒤에 끊는 횟수가 늘어납니다.

| 잰 것 (개발 서버, CPU) | 이 브랜치가 없는 `f40b00bf7` | `7beb5f96e` |
|---|---|---|
| 시험의 설치를 복원하는 시간. 번갈아 15번 | 중앙값 434 ms (404~793) | 중앙값 472 ms (406~896) |
| 그 가운데 `lost_line_photos` | 없음 | 0.1~0.3 ms |
| 시작할 때 재는 값. 번갈아 6번 | 0.41~0.47초 | 0.39~0.49초 |
| 시험 전체를 동시에 한 번씩 | 191번, 시작할 때 0.467초 | 148번(실패), 시작할 때 1.117초 |
| 끊은 횟수에서 거꾸로 셈한 복원 시간 | 0.46초 | 0.47초 |

어긋난 것은 시작할 때 한 번 잰 값뿐입니다. 끊은 뒤의 상태가 규칙을 어긴 경우는 두 실행 모두 없습니다. 시험이 서버의 속도에 기대는 문제는 F13으로 넘어갔습니다.

큰 설치에서는 복원이 길어집니다. 사람을 기다리는 사진 10,000장(한 장에 200 KB, 모두 2 GB)이 있을 때 복원 15.3~17.3초 가운데 2.5~2.8초가 이 사진을 다시 읽는 시간입니다. 한 장에 약 0.26 ms, 1초에 약 0.8 GB입니다. 백업은 사진을 두 번 읽지 않습니다(68.6초 가운데 0.7초).

`docs/deploy.md`에 넣을 문장으로 제안합니다. "복원은 재검·불합격이거나 사람이 판정한 라인 기록의 사진을 다시 읽어 검사 당시의 사진인지 확인합니다. 개발 서버에서는 보관한 라인 사진 1 GB마다 복원이 약 1.3초 길어졌습니다. 200 KB 사진으로 잰 값이며, 더 큰 사진의 시간은 이 속도로 계산한 것입니다."

## 21. 라인 브랜치와 합친 것 · 2026년 12월 25일

`JaeHongChoe/rc-line-1`의 `fba2f1c9e`를 합쳤습니다. 양쪽이 바꾼 파일은 넷입니다. 글이 충돌한 것은 `field_learning.py` 하나이고, `line_inference.py`, `test_one_verdict_at_every_exit.py`, `manual.test.ts`는 git이 합친 결과를 읽었습니다.

### `backend/api/v2/field_learning.py`

기록을 읽는 순서는 이렇습니다. 먼저 `record_recovery.readable`로 읽고, 읽을 수 없는 기록을 거절하고, 부품의 사진임이 증명되지 않은 기록(`capture_unproven`)을 라인 브랜치의 문장으로 거절하고, 그다음에 라인 사진의 나머지를 확인합니다.

증명되지 않은 사진을 거절하는 일은 `_require_proven` 한 곳에서 합니다. `record()`와 `_require_unchanged()`가 부릅니다. 뒤의 것은 프로젝트의 잠금 안에서 방금 읽은 기록으로 묻습니다. 불합격인 기록은 이 표시가 붙어도 판정과 이력이 바뀌지 않으므로, 전에는 사진을 읽은 뒤에 붙은 표시를 아무도 보지 못했습니다. 합격과 불합격 모두 `capture_unproven`으로 답합니다.

확정한 라인 사진의 목록(`GET /field/line-photos`)도 같은 문장을 이유로 줍니다. 원본은 있지만 `originalAvailable`은 거짓입니다. 화면은 이미 이 두 값으로 고를 수 없는 사진과 이유를 보여 주므로 웹은 바꾸지 않았습니다.

### 바꾼 시험

| 시험 | 바꾼 것 | 이유 |
|---|---|---|
| `test_line_capture_evidence.py::test_an_unproven_photo_is_no_learning_candidate` | 프로젝트 자리에 빈 객체 대신 실제 프로젝트를 쓰고, 사진 두 장을 라인으로 보내 사람이 판정합니다. 앞의 절반(`capture_unproven`)은 그대로입니다. 온전한 기록에 기대하는 값은 `original_unavailable`에서 재검이면 `line_not_confirmed`, 확정한 불합격이면 보관한 원본을 돌려주는 것으로 바꿨습니다 | 이 브랜치부터 원본을 보관합니다. 조정자가 정했습니다(M1) |

새 시험은 같은 파일에 있습니다. `test_a_photo_found_unproven_while_it_is_sent_is_refused_under_the_lock`은 기록을 읽은 뒤 잠금을 얻기 전에 표시가 붙는 경우를 합격과 불합격, 이름표 후보와 고정 평가의 네 가지로 확인합니다(M2). `test_the_list_names_why_an_unproven_photo_cannot_be_sent`는 목록의 이유를 확인합니다.

### 표시가 붙기 전에 고정한 사진

고정한 평가 사진에서 빼지 않습니다. 불합격으로 고정한 사진은 불합격으로 계속 셉니다. 합격으로 고정한 사진은 기록이 더는 합격이 아니므로 세지 않고 이유와 함께 사람의 판정을 기다립니다.

`docs/manual/limits.md`에 넣을 문장으로 제안합니다. "고정 평가에 넣은 뒤에 부품의 사진임을 증명할 수 없다고 알려진 라인 사진은 평가에서 빠지지 않습니다. 불합격으로 고정한 사진은 불합격으로 계속 세고, 합격으로 고정한 사진은 사람이 다시 판정할 때까지 세지 않습니다."

업데이트 안내에 넣을 문장으로 제안합니다. "이 버전은 라인에 합격을 내보내지 않으므로, 모델이 합격으로 판정한 부품을 포함해 불합격으로 답하지 않은 모든 라인 사진이 사람의 재검을 기다립니다. 재검할 사람과 사진을 보관할 디스크를 미리 준비하십시오."

알아 둘 것이 하나 있습니다. `kept_picture`는 프로젝트의 잠금 안에서 디스크를 시간 제한 없이 읽습니다. 사진의 그림 값을 적기 전에 저장된 기록에서만 그렇습니다. 이번에는 바꾸지 않았고 뒤의 줄로 남깁니다.


## 22. 성공이라고 끝난 백업은 복원됩니다 (R243) · 2026년 12월 25일

### 원인

`test_a_moved_server_has_the_operating_model_it_had[today-another folder]`를 매번 새로 학습한 서버에서 32번 돌렸습니다. 2번 실패했고 두 번 모두 다른 파일은 하나입니다.

| 회 | 파일 | 백업 파일 안 | 명세 | 쓴 시각 |
|---|---|---|---|---|
| 1 | `timing.json` | 없음 | `1bf65129e41d` | 복사를 시작하고 6.8초 뒤, 끝나기 6.4초 전 |
| 2 | `timing.json` | 없음 | `141a10a703c6` | 복사를 시작하고 5.9초 뒤, 끝나기 8.0초 전 |

쓴 것은 학습이 끝난 모델의 판정 시간을 재는 스레드 `model-timing_0`입니다. 서버를 닫은 뒤에도 남아 있습니다. 백업은 모델 폴더를 복사한 다음 명세를 만들려고 폴더를 한 번 더 읽었으므로, 그 사이에 생긴 파일이 명세에만 들어갔습니다. `_archive_tree`가 파일을 빠뜨린 것이 아닙니다. 이 틈은 이 브랜치 전에도 있었습니다.

실제 설치에서는 백업 전에 서비스를 멈추므로 이 스레드는 없습니다. 서버와 따로 도는 학습이 남아 있으면 같은 일이 생깁니다.

### 바꾼 것 (`backend/team_restore.py`)

- 명세의 `model_files`, `weights`와 프로젝트별 `hashes`는 백업 파일에 들어간 바이트의 해시입니다. 복사하면서 셈합니다. 복사한 뒤에 다시 읽지 않습니다.
- 복사하는 동안 크기, 시각, 파일 자체가 바뀌거나 파일이 없어지면 1초 쉬고 다시 복사합니다. 모두 세 번입니다. 같은 이름이 여러 번 들어가면 복원은 마지막 것을 씁니다. 그래도 바뀌면 백업은 실패로 끝나고 파일의 경로가 기록과 출력에 남습니다. 모델만이 아니라 그대로 복사하는 모든 파일에 적용합니다.
- 제품이 모델 폴더와 `weights`에 쓰는 중인 임시 이름은 백업 파일에도 명세에도 넣지 않습니다. 규칙은 `_in_flight` 하나입니다.
- `restore`의 비교는 바꾸지 않았습니다. 임시 파일이 들어 있는 이전 백업도 복원됩니다.

종류마다 규칙은 하나입니다.

| 종류 | 백업 파일 | 명세 |
|---|---|---|
| 모델 폴더와 `weights`의 파일 | 그대로. 바뀌면 다시 복사 | 복사하면서 셈한 해시 |
| 그 안의 하드 링크와 심볼릭 링크 | 링크 그대로 | 링크가 가리키는 파일을 복사하면서 셈한 해시. 그 파일이 백업에 없으면 실패 |
| 쓰는 중인 임시 이름 (`*.tmp`, `*.tmp_<번호>_<번호>`, `bound-checkpoint-*.pt`, `tmp` 뒤 여덟 글자, `heatmaps`의 확장자 없는 32자리) | 넣지 않음 | 넣지 않음 |
| 결정 기록 저장소 | 비밀 항목을 지운 사본 | 그 사본의 해시(`decision_files`) |
| 도우미와 허용 폴더 저장소 | 비밀 항목을 지운 사본 | 넣지 않음 |
| 라인 사진 | 자동 합격 그대로인 것은 제외, 나머지는 그대로 | 넣지 않음. 복사하면서 셈한 해시가 이름과 다르면 경고 |
| 프로젝트의 사진과 원본 | 그대로. 바뀌면 다시 복사 | `photoInventory`. 복사하기 전에 읽은 값이며 전과 같음 |
| 그 밖의 파일 (`state`, 계정, 썸네일 등) | 그대로. 바뀌면 다시 복사 | 넣지 않음. 계정은 따로 요약(`accounts`) |
| 비밀 파일과 개인 키 | 넣지 않음 | `withheld`에 경로 |

`tmp` 뒤 여덟 글자는 폴더에도 적용합니다. 회전 상자 학습(`rfdetr_fit`)이 모델 폴더 옆에 만드는 작업 폴더는 사진을 절대 경로로 링크하므로, 전에는 이 폴더가 있으면 백업이 `링크가 데이터 폴더 밖을 가리킵니다`로 실패했습니다.

### 모델이 끝난 뒤 그 폴더에 쓰는 것

| 쓰는 곳 | 파일 | 언제 | 모델의 식별값에 드는가 |
|---|---|---|---|
| 학습의 끝 (`_write_job_receipt`, `persist_model_binding`, `getitune_adapter`) | `job_receipt.json`, `best_model.pt`, `model_meta.json`, `validation_scores.json`, `status.json`, `local_job.json` | 학습이 끝날 때. 접수증이 없으면 다음 서버 시작 때 한 번 더 | `best_model.pt`, `model_meta.json`, `validation_scores.json`은 듦 |
| 판정 시간 측정 (`model_timing._write`) | `timing.json` | 끝난 학습의 상태를 처음 읽을 때 접수되어 배경에서. 사람이 측정을 누를 때와 모델 비교가 끝날 때. 모델을 불러오는 것만으로는 쓰지 않음 | 들지 않음 |
| 평가 (`_atomic_write_json`) | `eval_results.json` | 학습의 끝과 사람이 평가할 때 | 들지 않음 |
| 첫 사용 (`model_binding._finish`) | `anomaly-results.json`, `segmentation-results.json`, `detection_evaluation.json` | 아래 | 듦 |
| 결과 화면 (`patch_family.results`, `save_overlay`) | `patch-results.json`, `heatmaps/`, `patch-heatmaps/` | 화면을 열거나 사진을 판정할 때 | 들지 않음 |
| 가속 | `.acceleration-cache/` | 처음 불러올 때 | 들지 않음 |
| 학습 곡선, 전달 꾸러미의 확인 | 곡선 기록, `CHECK` 파일 | 학습 상태를 읽을 때, 꾸러미를 만들 때 | 들지 않음 |

불러오기가 식별값에 드는 파일을 쓸 수 있는지에 대해 읽은 것입니다. 코드를 읽었고 돌려 보지는 않았습니다. 고치는 일은 R245입니다.

1. `model_binding.load`(258행), `identity`(196행), `finish_evaluation`(105행)은 `_finish`를 불러, 저장된 평가가 없는 모델의 평가 파일을 만듭니다.
2. 식별값이 아직 적히지 않은 모델에만 그렇게 하며, 적기 직전입니다. `training_options.finish_evidence`(1290행)는 파일이 있으면 돌아가므로 있는 평가를 바꾸지 않습니다. 식별값이 적힌 모델의 파일을 불러오기가 바꾸지는 않습니다.
3. 식별값이 적혔는지 묻지 않는 길이 하나 있습니다. `routes._anomaly_data`(3289행), `segmentation.model_root`(390행), 비교(`training_options` 952행)가 부르는 `finish_evidence`입니다. 운영 모델의 평가 파일을 잃었고 `validation-only.json`이 남아 있으면 화면을 여는 것만으로 파일이 다시 생깁니다.
4. 같은 바이트면 식별값이 같아 잃은 것을 알 수 없고, 다른 바이트면 다음 불러오기가 바뀐 모델로 멈춥니다. 다른 파일을 지정한 모델로 받아들이는 길은 찾지 못했습니다.
5. `timing.json`은 식별값에 들지 않습니다.

### 시험

`backend/tests/test_backup_holds_what_it_lists_2026_12_25.py`가 새 파일입니다. 백업한 뒤에는 언제나 명세를 백업 파일의 내용과 직접 대조하고 복원까지 합니다. 한 번 바뀌는 파일, 줄어드는 파일, 계속 바뀌거나 없어지는 파일, 복사한 뒤에 생긴 파일(실패한 경우와 같음), 링크, 비슷한 이름, 이전 백업, 쉬지 않고 쓰는 스레드 옆의 백업 25번입니다. 마지막 시험은 hosted에서 처음 돌린 날 이 변경의 틈을 하나 찾았습니다. 파일의 종류를 두 번 물었고 그 사이에 파일이 없어지면 경로를 적은 설명 없이 `FileNotFoundError`로 끝났습니다. 이제 한 번만 묻고, 없어진 파일은 다시 기다린 뒤 이름을 적습니다. 임시 이름은 손으로 적지 않고 제품의 쓰는 함수에서 받습니다.

`test_a_moved_server_has_the_operating_model_it_had`의 네 경우를 hosted에서 되풀이했습니다. 한 번마다 새로 학습합니다. 백업까지 간 280번은 모두 복원했습니다(바꾸기 전에는 32번 가운데 2번 거절).

| hosted 실행 | 커밋 | 결과 |
|---|---|---|
| 51707209271 | `eeb8d74b6` 위의 이 변경, 첫 형태 | 200번 가운데 95번 통과. 105번은 제가 만든 반복 시험이 디스크를 채워 시작하지 못했습니다. 쉬지 않고 쓰는 스레드의 시험이 위의 틈을 찾았습니다 |
| 51716503097 | `43bb96c2a` | 200번 가운데 185번 통과. 15번은 백업 전에 시험의 준비에서 멈췄습니다. 쉬지 않고 쓰는 스레드의 시험(백업 25번)은 열두 번 모두 통과 |

15번은 제품이 아니라 시험의 준비입니다. 준비가 서버의 폴더를 묶는 동안, 닫은 서버의 스레드가 `.v2-training-times.sqlite`의 쓰기를 마치며 저널을 지웠습니다. `test_model_identity_after_a_move_2026_12_24.py`의 `installation`은 처음에 그런 때 다시 묶었고(열 번까지), 이제는 그 스레드가 끝나기를 기다립니다(28절). 기대값은 바꾸지 않았습니다.

백업에 걸리는 시간은 늘지 않았습니다. 모델 파일 2 GB가 있는 설치를 개발 서버(CPU)에서 번갈아 세 번씩 백업했습니다. 전에는 36.8, 41.3, 38.1초이고 바꾼 뒤에는 39.9, 39.4, 35.3초입니다. 복원은 6.6초입니다(`t12/size.txt`).

### 남는 것

- 한 학습의 여러 파일은 서로 다른 순간에 복사됩니다. 파일마다 온전하지만 함께 한 순간의 것은 아닙니다. 끝나지 않은 학습에만 해당합니다.
- 백업하는 동안 폴더가 통째로 없어지면 백업은 실패하고 경로가 남지만, 다시 시도하지는 않습니다.
- 결정 기록 저장소가 아닌 SQLite 파일은 바이트 그대로 복사합니다. 쓰는 중이던 저널은 저널 파일과 함께 들어갑니다.

설명서의 백업 쪽에 넣을 문장으로 제안합니다. "학습이 진행되는 동안 백업하면 `백업하는 동안 파일이 계속 바뀌거나 없어졌습니다`로 실패할 수 있습니다. 함께 표시된 경로의 학습이 끝난 뒤 다시 백업하십시오. 실패한 백업은 복원에 쓸 수 없습니다."

## 23. 결정의 표가 없는 결정 기록 저장소 (R251) · 2026년 12월 25일

저장소 파일을 만들고 처음 커밋하기 전에 멈춘 서버에는 표가 없는 `line-decisions.sqlite`가 남습니다. 제품은 이 파일을 빈 저장소로 열지만 백업은 `no such table: decisions`로 끝났습니다.

| 저장소 | 백업과 복원 | 백업 파일에 드는 것 |
|---|---|---|
| 0바이트 | 판정 0건. 한 줄을 알림 | 비밀 항목을 지운 사본을 만드는 같은 길을 따르므로 표가 없는 빈 데이터베이스(4096바이트) |
| 표가 하나도 없음 | 판정 0건. 한 줄을 알림 | 비밀 항목을 지운 사본 |
| 다른 표만 있음 | 판정 0건. 한 줄을 알림 | 비밀 항목을 지운 사본. 웹훅의 비밀은 여기서도 빠짐 |
| SQLite로 읽을 수 없음 | 전처럼 실패. 이제 프로젝트 번호를 알림 | 백업이 만들어지지 않음 |

알리는 줄은 `결정 기록 없음 · 프로젝트 <번호> · <셋 가운데 무엇> …`이며 백업과 복원이 각각 한 번 표준 출력에 씁니다. 명령으로 돌리면 화면에, 서비스에서 돌면 서비스 로그에 남습니다. 기록의 `warnings`에는 넣지 않습니다. 0바이트 저장소는 백업에서 빈 데이터베이스가 되므로 복원은 `표가 하나도 없습니다`로 알립니다.

바꾼 곳은 `inventory`, `_decision_times`, `lost_line_photos`입니다. 마지막 것은 표가 없는 저장소를 `확인하지 못함`으로 경고했습니다. 사진이 필요한 기록이 없으므로 건너뜁니다.

이런 프로젝트가 있을 때 제품이 하는 일도 보았습니다. 이번에는 바꾸지 않았습니다. 서버는 시작할 때 표를 만듭니다(75개, 약 700 KB). 프로젝트의 읽는 주소 55개는 저장소가 온전한 서버와 같은 상태 코드로 답합니다. 로그에는 아무것도 남지 않습니다. 따라서 기록을 잃어 빈 파일이 된 저장소도 시작한 뒤에는 새 저장소와 구별되지 않습니다.

시험은 `backend/tests/test_ledger_without_records_2026_12_25.py`입니다. 사진이 있는 프로젝트 옆의 세 저장소를 백업하고, 다른 프로젝트에 기록이 두 건 있는 채로 복원하며, 읽을 수 없는 저장소는 프로젝트 번호로 거절합니다.

## 24. 사진 확인 규칙 브랜치와 합친 것 · 2026년 12월 25일

`JaeHongChoe/rc-guard-1`의 `fee6101e9`를 합쳤습니다. 글이 충돌한 파일은 여덟입니다. 규칙은 하나입니다. 두 부모 가운데 하나라도 거절하는 합격은 거절합니다.

| 파일 | 남긴 것 | 이 브랜치에서 옮긴 것 |
|---|---|---|
| `carried.py`의 `waiting` | 그쪽의 조건 하나로 건수와 줄을 모두 셉니다 (`withdrawn`, 또는 재검인 `settled`) | 줄에 `photoHash`를 읽고, 다시 볼 수 있는지는 `which_kept`로 답합니다 |
| `field_learning.py`의 이름표 후보 | 첫 확인자의 의견을 모르는 사람에게는 아무도 판정하지 않은 사진처럼 보냅니다. 403 `blind_second_check`는 없어졌습니다 | 두 번째 확인을 기다리는 합격의 거절은 `_require_second_person` 한 곳. 잠금 안의 비교는 가리기 전에 읽은 기록으로 합니다 |
| `field_learning.py`의 고정 평가 | 기다리는 판정이 있는지 모르는 사람에게 주는 두 답 | 같은 자리에 넣었습니다. 라인 사진을 잠금 전에 읽는 것, 부품 번호와 그림 비교는 그대로입니다 |
| `review_queue.py`의 `_act` | `require_listed`가 맡기를 보기 전에 묻습니다 | 라인 사진은 잠금 안에서 찾지 않습니다(`without_photos`) |
| `line_inference.py` | 가져오기 줄만 충돌했습니다 | 두 쪽의 이름 모두 |
| 시험 파일 셋 | 가져오기 줄만 충돌했습니다. 양쪽의 경우를 모두 남겼습니다 | |
| `inspector.md` | 그쪽의 문단과 제목 순서 | `원본 보관`의 이유를 적은 문장 하나 |

이름표 후보를 합칠 때 주의할 곳이 하나 있었습니다. 그쪽은 기록에서 의견을 지운 사본을 씁니다. 그 사본을 잠금 안에서 지금의 기록과 비교하면 언제나 달라 `revision_conflict`가 되고, 그 답이 다른 사람의 판정이 있음을 알립니다. 그래서 처음 읽은 기록을 따로 두고 비교합니다.

합격은 세 길(`inspection.change_decision`, `review_queue.second_opinion`, `line_inference.confirm_line`)에서 두 조건을 모두 묻습니다. `shown.require` 옆에 `refuse_hasty_pass`가 각각 한 번 있습니다.

### `PUT /line-decisions/{id}/confirmation`의 거절 순서에서 이 브랜치의 답이 있는 자리

그쪽 표의 번호를 그대로 씁니다. 순서는 바뀌지 않았습니다.

| 자리 | 답 | 언제 |
|---|---|---|
| 6 | `part_check_not_available` | 되돌리기에 부품 확인이나 내용이 함께 옴 |
| 7과 8 사이 | `decision_basis` | 거절이 아니라 근거를 정하는 곳. 사진은 잠금 전에 읽었습니다(`looked_at`). 읽을 수 없으면 근거가 사진에서 부품으로 바뀝니다 |
| 8 | `part_check_not_available` | 사진을 볼 수 있는데 부품 확인이 옴. 또는 아무도 요구하지 않은 불완전한 부품 확인 |
| 9 | `photo_not_shown` | 보관한 사진이 이 사람에게 보내지지 않음 |
| 10, 11 | `photo_not_shown`, `part_check_off` | 두 번째 사람의 부품 확인. 부품 확인을 받지 않는 프로젝트 |
| 15 | `part_check_required` | 사진이 없거나 읽을 수 없고 부품 확인도 없음. 읽을 수 없을 때의 문장은 따로 있음 |

근거를 8보다 먼저 정하므로, 사진을 본 뒤에 그 사진이 손상되거나 없어지면 앞서 본 것은 합격의 근거가 되지 않습니다. 부품을 직접 확인했다고 적어야 합니다. 그 기록이 두 번째 사람을 기다리면 부품 확인으로도 합격이 되지 않습니다.

### 시험

기대값은 바꾸지 않았습니다. `test_unmatched_records_2026_12_23.py::test_a_damaged_assignment_of_a_line_record_with_its_photo_is_decided_on_the_photo`(20절의 새 시험)는 합격하기 전에 사진을 엽니다(`look_line`).

같은 이유로 `test_line_confirmation_join_2026_12_24.py::test_the_second_person_has_no_statement_in_place_of_a_photo_that_was_lost`의 준비도 바꿨습니다. 사진은 이제 결정 기록 저장소의 표가 아니라 파일에 있으므로, 표의 바이트를 바꾸던 줄이 파일을 바꿉니다(`line_photos.damage`).

새 시험은 `test_line_photo_needs_a_look_2026_12_25.py`입니다. 보관한 사진은 보낸 뒤에만 합격하고(메모리에 있을 때와 디스크에 있을 때), 본 뒤에 사진이 손상되거나 없어지면 부품 확인이 필요하며, 읽을 수 없는 사진을 열어 본 것은 사진이 돌아온 뒤에도 세지 않습니다. 불합격은 어느 것도 필요하지 않습니다.

### 확인자가 남긴 네 가지

합친 커밋 `f78b632ae`에 네 가지가 모두 요구한 대로 있었습니다. 1번에서는 새 시험이 남은 틈을 하나 찾아 따로 고쳤습니다(표 아래). 아홉 번 줄을 하나씩 빼고 해당 시험을 돌렸고 아홉 번 모두 실패했습니다(개발 서버, CPU, `without/out.txt`).

| 자리 | 있는 것 | 빼면 실패하는 시험 |
|---|---|---|
| 1. 이름표 후보 | 기다리는 합격을 모르는 사람에게는 아무도 판정하지 않은 사진처럼 보냅니다. 403은 없습니다 | 새 시험 `test_a_waiting_pass_is_sent_as_an_example_like_a_photo_nobody_decided`. 잠금 안에서 처음 읽은 기록으로 비교하는 줄도 같은 시험이 지킵니다 |
| 2. 고정 평가 | 가린 판정을 묻는 줄. 부품의 사진임이 증명되지 않은 사진의 거절은 따로 있으며 이 질문을 대신하지 않습니다 | `test_open_totals_2026_12_23.py::test_a_photo_that_waits_unseen_is_refused_by_name_for_the_comparison_set`, `test_line_capture_evidence.py::test_a_photo_found_unproven_while_it_is_sent_is_refused_under_the_lock` |
| 3. `carried.waiting` | 그쪽의 조건으로 건수와 줄을 세고, 줄의 `photoHash`를 `which_kept`에 묻습니다 | `test_line_confirmation_join_2026_12_24.py::test_a_pass_that_was_taken_back_stays_listed_until_the_record_is_decided_for_good`, `test_kept_line_photos.py::test_a_pass_taken_back_can_be_decided_on_its_photo` |
| 4. `require_listed` | `without_photos()` 안, 잠금 안 | 새 시험 `test_a_second_check_named_by_its_number_is_unknown_whether_or_not_a_pass_waits`, `test_no_photo_of_the_line_is_read_when_an_item_is_taken` |

1번의 틈은 `fee6101e9`에도 있습니다. 기다리는 합격을 두 번째 사람이 후보로 보내면 답의 `provenance`에서 `decision`이 비어 있었습니다. 아무도 판정하지 않은 사진은 `REVIEW`입니다. 그래서 빈 값이 누군가 판정했음을 알렸습니다. `_withheld`는 이제 사람의 이름이 적힌 줄만 가립니다. 이름이 없는 줄은 보낼 때 이미 아무도 판정하지 않은 사진처럼 적혔습니다. 이름이 적힌 줄은 25절에서 바꿨습니다.

2번에서 부품의 사진임이 증명되지 않은 사진은 가린 판정보다 먼저 거절됩니다. `record()`가 기록을 읽을 때 묻기 때문입니다. 이 답은 판정이 있는지와 상관없이 같으므로 기다리는 합격을 알리지 않습니다. 새 시험은 `test_line_photos_and_first_opinions_2026_12_25.py`에 있습니다.

## 25. 후보의 기록은 기다리는 의견이 없을 때처럼 읽힙니다 (R273) · 2026년 12월 25일

두 번째 사람에게는 사진의 후보 기록(`provenance`)이, 기다리는 의견이 아직 없을 때와 같게 보여야 합니다. 바꾼 곳은 `field_learning.py`의 `send_candidate`와 `_withheld`, 새 함수 `_undecided`와 `_tells`입니다.

| 줄 | 읽히는 값 |
|---|---|
| 기다리는 의견 자체를 보낸 줄(판정한 사람과 시각이 같음). 기록을 읽을 수 없으면 사람의 이름이 적힌 모든 줄 | 이 사람이 그 사진을 직접 보낼 때 적히는 값. 사람과 시각은 비고, 판정은 `REVIEW`(불합격 의견이면 `NG`), `flagged`는 참 |
| 그 밖의 모든 줄. 되돌린 이전 판정도 여기에 듦 | 저장된 그대로. 새 합격이 기다리는 동안에도 바뀌지 않음 |

`_undecided` 하나가 보낼 때와 읽을 때의 값을 모두 정합니다. 모델이 불합격이라 한 사진을 사람이 합격으로 바꿨고 그 합격이 기다리면 `modelDecision`도 비웁니다. 보낼 때 이미 그렇게 적혔고, 이전 줄에 `NG`가 남아 있으면 지금의 재검과 어긋나 누군가 바꿨음을 알리기 때문입니다.

줄을 가린 뒤 바로 앞줄과 같아지면 한 줄로 보입니다. 같은 사람이 바뀐 것 없이 다시 보내면 줄이 늘지 않는 것이 `send_candidate`의 규칙입니다. 두 줄이 남으면 그 사이에 판정이 있었음을 알립니다.

### 바뀐 기대값

| 시험 | 전 | 뒤 | 근거 |
|---|---|---|---|
| `test_first_opinion_reader_2026_12_23.py::test_a_record_that_cannot_be_read_counts_as_one_that_waits_and_stops_no_page` | 사람, 시각, 판정이 모두 비어 있음 | 아무도 판정하지 않은 사진의 줄과 같음 | R273 |

### 시험

`test_line_photos_and_first_opinions_2026_12_25.py`에 더했습니다. 답 전체를 같은 때에 아무도 판정하지 않은 사진의 답과 비교합니다.

- 합격을 보낸 뒤에 두 사람 확인을 켠 경우. 보낸 사람이 관리자일 때와 읽는 사람 자신일 때
- 모델의 불합격을 바꾼 합격이 기다리는 경우. 이전 줄이 읽는 사람이 직접 보낸 줄과 같음
- 모델이 불합격이라 한 사진을 두 번째 사람이 보낸 답. 아무도 판정하지 않았을 때와 합격이 기다릴 때를 비교합니다. 다른 값은 지금의 판정에서 나오는 `decision`과 `proposedLabel`(`NG`와 `REVIEW`), `modelDecision`(`NG`와 빈 값)입니다
- 두 사람의 합격을 보내고 되돌린 뒤 새 합격이 기다리는 경우. 새 합격 전, 기다리는 동안, 확정된 뒤에 이전 줄이 같음

읽을 수 없는 기록은 위의 바뀐 시험이 `_withheld`를 직접 불러 확인합니다. API로는 이 자리에 이르지 못합니다. 읽을 수 없는 기록이 있으면 후보 보내기가 먼저 거절됩니다.

### 이 기록이 보이는 곳과 아직 알리는 두 곳 (코드를 읽어 확인, 바꾸지 않음)

알리는 두 곳은 `limits.md`의 두 사람 확인에 적었습니다. 고치는 일은 R274로 다음 판에 남습니다. 한 사람의 합격을 후보로 보낸 뒤에 확인을 켠 때에만 해당합니다.

| 자리 | 보이는 것 | 알리는지 |
|---|---|---|
| 현장 사진 화면의 보낸 뒤 안내 | `provenance`의 마지막 줄 하나, 곧 읽는 사람이 보낸 줄. 이전 줄은 API의 답에만 있음 | 아니요 |
| 같은 화면 위쪽의 건수(`GET /field`의 `byDecision`, `byAgreement`) | 저장된 마지막 줄로 셉니다. 읽는 사람에 따라 바뀌지 않음 | 예. 합격을 보낸 뒤 확인을 켜면 `합격 1장`과 `모델과 일치 1장`이 그대로 남음 |
| 같은 자리의 확인한 사진 수(`confirmed`) | 이름표를 확인한 사람으로 셉니다. 후보의 줄을 쓰지 않음 | 아니요 |
| 같은 화면의 후보 확인, `GET /photos`의 `pendingLabel` | 보낼 때의 판정. `제안한 판정: 합격` | 예. 그 합격이 기다려도 다시 보낼 때까지 그대로임 |

## 26. 라인 브랜치의 마지막 커밋과 합친 것 · 2026년 12월 25일

`JaeHongChoe/rc-line-1`의 `d07d3f67f`를 합쳤습니다. 21절의 `fba2f1c9e` 뒤에 커밋이 둘 있습니다. `cdb8f6e8c`는 게이트웨이가 도는 동안 스레드 하나가 기록을 저장하게 합니다. `d07d3f67f`는 고장 시험에서 부품 하나에 3초를 주고, 시험 셋이 시간 대신 조건을 기다리게 합니다. 충돌은 없었습니다. 바뀐 파일 여섯은 모두 `integrations`에 있고 그쪽과 글자까지 같습니다. 이 브랜치에서 바꾼 기대값은 없습니다.

## 27. 20절부터 돌린 시험 · 2026년 12월 25일

모두 CPU입니다. 개발 서버의 출력은 그 서버의 `/tmp/ft-lineorig-1/` 아래에 있습니다. 이 Mac에서는 시험을 돌리지 않았습니다.

| 곳 | 커밋 | 무엇 | 통과 | 실패 | 예상된 실패 | 건너뜀 |
|---|---|---|---|---|---|---|
| hosted 51704964516 | `eeb8d74b6` | `test_unmatched_records` | 122 | 0 | 0 | 0 |
| 개발 서버 `t12` | `eeb8d74b6` | 같은 파일 | 120 | 2 (디스크. `5e38490bc`에서 고침) | 0 | 0 |
| hosted 51712565962 | `d302f8973` | 라인 브랜치와 합친 뒤의 18개 파일. 출구 시험 전체 포함 | 1082 | 0 | 32 | 3 |
| 개발 서버 `t13` | `eeb8d74b6` 위의 22절과 23절 | 백업, 기록 저장소, 확인증, 라인 사진 | 378 | 0 | 0 | 0 |
| 개발 서버 `t14` | `d302f8973` | 라인 사진, 학습, 라인. 서버에서만 돌리는 `test_review_security_third_rc_line_1` 포함 | 733 | 0 | 2 | 0 |
| hosted 51716503097 | `43bb96c2a` | 22절의 되풀이와 백업 시험 | 415 | 0 (준비에서 멈춤 15, 22절) | 0 | 6 |
| 개발 서버 `t16` | `f78b632ae`의 내용 | 확인 규칙 브랜치의 목록, 학습, 백업, 사진 | 791 | 1 (준비. `17784f418`에서 고침) | 5 | 0 |
| 개발 서버 `without` | `f06134938` | 24절의 줄을 하나씩 뺀 아홉 번 | | 아홉 번 모두 실패해야 하며 모두 실패 | | |
| 개발 서버 `look3` | `b1bd3fdc3` | 합치는 자리의 시험 넷 | 41 | 1 (24절의 1번에서 찾은 틈. `2439464c7`에서 고침) | 0 | 0 |
| 개발 서버 `look3` | `b1bd3fdc3` | `test_review_security_third*` 전체 | 23 | 0 | 3 | 0 |
| 개발 서버 `look3` | `b1bd3fdc3` | 22절과 23절의 새 시험 | 52 | 0 | 0 | 0 |
| 개발 서버 `t17` | `e66fa06a8` | 25절이 닿는 파일 여덟 | 223 | 1 (준비. `ffe7a9ed1`에서 고침) | 0 | 0 |
| 개발 서버 `t18` | `ffe7a9ed1` | `test_line_photos_and_first_opinions` | 8 | 0 | 0 | 0 |
| hosted 51735214350 | `575929cb2` | 웹의 형 검사, 린트, 단위 시험, 빌드 | 통과 | | | |
| hosted 51736020344 | `575929cb2` | 판정에 관한 34개 파일. 출구 시험 전체와 `test_unmatched_records` 포함 | 1817 | 0 | 53 | 0 |
| 개발 서버 `t20` | `575929cb2` | 바뀐 것을 읽는 나머지 79개 파일 | 3605 | 0 | 46 | 15 |
| 개발 서버 `t19` | `575929cb2` | `integrations/tests` 전체 | 994 | 4 (아래) | 0 | 61 |
| hosted 51747879795 | `575929cb2` | `integrations/tests` 전체 | 998 | 0 | 0 | 61 |
| hosted 51752716697 | `99840ef56` | `web/e2e-http`의 라인과 저장 공간 여덟 파일(실제 백엔드) | 42 | 0 | 0 | 0 |

개발 서버의 `t14`에서 출구 시험(`test_one_verdict_at_every_exit.py`) 전체는 3000초 안에 끝나지 않았습니다. 그래서 hosted에서 돌렸습니다.

`t19`의 네 실패는 `test_crosscheck_line_2026_12_20.py`의 `test_latest_for_part_after_wrong_echo`(두 경우), `test_two_different_codes_same_octets`, `test_late_answer_and_old_spool_do_not_pass`입니다. 이 시험들은 저장을 포함해 부품 하나에 0.5초를 줍니다. 그때 서버의 부하는 24였습니다. 따로 다시 돌렸을 때는 하나가 통과하고 셋이 실패했습니다(`t21`). 같은 커밋을 hosted에서 돌리면 넷 모두 통과합니다. `integrations` 폴더는 라인 브랜치의 `d07d3f67f`와 글자까지 같습니다. 부하 때문으로 봅니다.

hosted 51724783464는 149개 파일을 80분 돌리다 결과 없이 끝났습니다. 제가 이어서 건 실행이 취소했습니다. 그 파일들은 `t16`, `t17`, `look3`, 51736020344, `t20`에 나누어 다시 돌렸습니다.

### 본 화면

라인 재검 화면을 1366x768과 1920x1080에서 밝은 화면과 어두운 화면으로 찍었습니다. 보관한 사진(처음, 합격을 한 번 누른 뒤, 저장한 뒤, 되돌린 뒤), 본 뒤에 없어진 사진(거절, `최신 상태 확인`을 누른 뒤), 사진이 없는 기록(처음, 합격을 한 번 누른 뒤, 저장한 뒤), 대기 목록입니다. 가로로 넘치는 화면은 없습니다. 그림은 저장소 밖 `shots/ft-lineorig-1/turn11/`에 있습니다. 두 사람 확인을 켠 프로젝트에서 관리자가 본 화면입니다. 두 번째 사람의 화면은 아래에 있습니다.

- 본 뒤에 사진이 없어지면 합격은 거절되고 두 단추가 꺼집니다. 부품을 직접 확인하라는 안내가 나오지만 표시할 칸은 `최신 상태 확인`을 누른 뒤에 나옵니다.
- 사진이 있다가 없어진 기록도 제목은 `사진이 보관되지 않은 기록입니다`입니다. 아래 `원본 보관` 줄이 `보관한 원본 파일을 찾을 수 없습니다`라고 구별합니다.

### 두 번째 사람이 본 화면

개발 서버(CPU)에서 `49763e77e`로 팀 서버를 띄우고 확인자 계정으로 보았습니다. 같은 기록을 가진 프로젝트를 둘 만들었습니다. 하나는 관리자의 합격이 셋 기다리고, 하나는 아무도 판정하지 않았습니다. 화면의 글을 시각과 결정 번호만 빼고 비교했습니다. 1366x768과 1920x1080에서 다섯 상태가 모두 같고 가로로 넘치는 화면은 없습니다.

그림은 저장소 밖 `shots/ft-lineorig-1/turn12/`에 있습니다. 이름은 `second-<프로젝트>-<상태>-<너비>-<light|dark>.png`이고, 프로젝트는 `waits`(합격이 기다림)와 `nobody`(판정 없음)입니다.

| 상태 | 화면 | 두 프로젝트 |
|---|---|---|
| `kept`, `kept-armed` | 보관한 사진. 처음과 합격을 한 번 누른 뒤 | 글이 같음 |
| `lost` | 첫 합격 뒤에 없어진 사진 | 글이 같음 |
| `none` | 사진이 없는 기록 | 글이 같음 |
| `list` | 대기 목록. 네 장, 같은 차례 | 글이 같음 |
| `kept-pass` | 보관한 사진을 합격으로 저장한 뒤 | 다름. `합격으로 확정했습니다`와 `다른 사람이 확인할 때까지 재검으로 남습니다` |
| `lost-pass`, `none-pass` | 부품을 직접 확인했다고 적고 합격을 누른 뒤 | 다름. 거절과 저장 |

판정을 낸 뒤에는 결과가 다르므로 앞선 합격이 있었는지 알 수 있습니다. 사진을 보고 낸 합격은 이미 저장된 뒤입니다. 사진이 없는 기록은 다릅니다. 거절하는 문장이 두 번째 확인임을 알리고, 그 뒤에도 불합격이나 재검을 고를 수 있습니다. 이 점은 새로 찾은 것이 아닙니다. `test_review_security_third_rc_guard_1_2026_12_22.py`의 예상된 실패(X10)가 같은 자리입니다.

거절된 뒤에는 문장이 `불합격으로 확정하거나`라고 하지만 불합격 단추도 꺼져 있습니다. `최신 상태 확인`을 누른 뒤에 고를 수 있으며, 1366x768에서는 그 단추가 오른쪽 칸의 아래로 반쯤 가려집니다. 바꾸지 않았습니다.

### 개발 서버에 남긴 것

`tmp/ft-lineorig-1`에 있던 49 GB는 모두 이 브랜치의 시험이 남긴 임시 폴더였고 전부 지웠습니다. 디스크 사용은 82%에서 78%로 내려갔습니다. 남긴 것은 둘입니다. `/tmp/ft-lineorig-1`의 시험 출력과 그림은 이 보고서가 이름을 적었으므로 확인할 사람을 위해 남깁니다(13 MB). 작업 사본 `work/ft-lineorig-1`은 묶음과 마지막으로 합친 뒤의 시험에 쓰고, 그 뒤에 `mvr --drop`으로 지웁니다. 돌고 있는 프로세스는 없습니다.

## 28. 묶음과 마지막으로 합친 것과 돌린 시험 · 2026년 12월 25일

묶음의 `8254e4cf9`를 `1e44a54e2`에서 합쳤습니다. 트리는 `6683fd2ca040`입니다. 생성기 셋은 아무것도 바꾸지 않았습니다. 예상된 실패와 건너뛰는 표시는 묶음과 견주어 하나도 움직이지 않았습니다. `ea3264d1d`와 견주면 묶음이 가져온 세 파일에서 19개가 늘었습니다. `test_evidence_outlook.py` 12개(호출 1, 예상된 실패 11), `test_photo_hold_gap_2026_12_22.py`의 예상된 실패 6개, `test_replaced_copy_2026_12_25.py`의 건너뜀 1개입니다.

모두 `1e44a54e2`에서 CPU로 돌렸습니다.

| 곳 | 무엇 | 통과 | 실패 | 예상된 실패 | 건너뜀 |
|---|---|---|---|---|---|
| hosted 51756960098 | `integrations/tests` 전체 | 998 | 0 | 0 | 61 |
| hosted 51761665368 | `web/e2e-http`의 라인과 저장 공간 여덟 파일(실제 백엔드) | 42 | 0 | 0 | 0 |
| hosted 51763037830 | 웹의 형 검사, 린트, 단위 시험, 빌드 | 통과 | | | |
| hosted 51764710116 | `test_one_verdict_at_every_exit.py` 전체 | 357 | 0 | 30 | 0 |
| 개발 서버 `t22` | 판정에 관한 파일과 합친 것을 읽는 파일 141개. 서버에서만 돌리는 `test_review_security_third*` 포함 | 4522 | 2 (아래) | 61 | 0 |
| 개발 서버 `t24` | `t22`의 다섯째 묶음 끝의 여섯 파일 | 44 | 0 | 0 | 0 |

`t22`의 두 실패는 `test_open_totals_2026_12_23.py`의 `test_a_copy_has_the_folders_everybody_reads`(inspector, viewer)입니다. 묶음에서 이미 알려진 것이고(`sorted_copy()`를 `opened` 없이 부름) 이 브랜치에서 고치지 않았습니다. 파일 141개를 일곱으로 나누어 함께 돌렸는데, `p5`는 제가 준 6300초를 넘겨 673개 가운데 672개까지 돌고 끝났습니다. 그래서 끝의 여섯 파일을 `t24`에서 다시 돌렸습니다. `t22`의 수에는 그 672개까지 들어 있습니다.

### 옮긴 서버의 시험이 준비에서 멈춘 까닭

hosted 51762747492에서 `test_model_identity_after_a_move_2026_12_24.py`의 열두 경우가 준비에서 멈췄습니다. 닫은 서버의 폴더를 지우는 동안 `v2`에 파일이 다시 생겼습니다.

쓰는 스레드는 `model-timing_0`입니다. 학습이 끝난 작업을 처음 읽을 때 `model_timing.after_training`이 사진 한 장의 처리 시간을 재는 일을 이 스레드에 맡깁니다. 서버를 닫은 뒤 여섯 번 살폈고(`t23`), 남아 있던 스레드는 늘 이것 하나였습니다. 3.3초에서 4.2초를 더 일했습니다. 쓰는 것은 셋입니다.

- 학습 시간의 줄. `projects/.v2-training-times.sqlite`
- 그 작업의 `durationRecorded`. `v2/catalog.sqlite`에 적으며, 그동안 `v2`에 저널이 생겼다가 없어집니다. 처음 읽을 때 작업의 끝난 시각이 아직 없었으면 이 스레드가 적습니다
- 잰 시간. `models/<작업>/timing.json`

`installation`은 이제 서버를 닫은 뒤 이 스레드에 빈 일을 하나 맡기고 그것이 끝나기를 기다립니다. 스레드가 하나이므로 앞의 일이 끝나야 차례가 옵니다. 열 번까지 다시 묶던 것은 없앴습니다. 기대값은 바꾸지 않았습니다. hosted 51770860913에서 새로 학습한 서버로 200번 되풀이했고 200번 모두 통과했습니다. 같은 실행에서 이 파일은 15개가 통과하고 3개를 건너뛰었습니다. 그 셋은 따로 설치한 엔진이 필요하며 개발 서버에서 돌렸습니다(`t26`, 18개 모두 통과).

### 실제 서비스가 그 스레드의 쓰기 가운데에서 끝날 때

끝날 수 있습니다. 서비스를 멈출 때 이 스레드를 기다리지 않습니다. uvicorn이 정리한 뒤 받은 SIGTERM을 다시 올리므로 프로세스는 그 신호로 끝납니다. 실제 uvicorn 프로세스에서 제품의 쓰는 함수 셋을 이 스레드로 쉬지 않고 부르며 120번 멈췄습니다(`t25`). 제품 전체를 띄운 것은 아닙니다.

| 멈춘 뒤 남은 것 | 120번 가운데 | 다음에 읽은 것 |
|---|---|---|
| `catalog.sqlite`의 저널 | 43 | 마지막으로 확정된 내용이나 그다음 내용. `integrity_check` 정상 |
| `.v2-training-times.sqlite`의 저널 | 53 | 같음 |
| `timing.json`의 임시 파일 | 20 | 온전한 `timing.json` |

확정된 기록은 한 번도 없어지지 않았습니다. 되돌려진 학습 시간은 그 작업을 다음에 읽을 때 다시 적습니다. 한 가지는 다릅니다. 이것은 코드를 읽어 안 것이고 재지 않았습니다. `timing.json`을 쓰기 전에 멈추면 자동으로 다시 재지 않습니다. 모델 화면에는 처리 시간이 없고, 사람이 측정을 누르거나 모델을 비교하면 생깁니다. 남은 임시 파일은 모델의 신원과 백업에 들어가지 않습니다. 판정은 어느 쪽에도 기대지 않습니다. 처리 시간이 없는 모델은 평소에도 있는 상태이므로 서버를 다시 시작할 때 다시 재지 않기로 정했습니다. 제품은 바꾸지 않았습니다.

작업 사본과 `tmp/ft-lineorig-1`은 이 시험들 뒤에 개발 서버에서 지웠습니다. `/tmp/ft-lineorig-1`의 출력은 남겼고, `t23`과 `t25`에는 재는 데 쓴 스크립트도 있습니다. 돌고 있는 프로세스는 없습니다.
