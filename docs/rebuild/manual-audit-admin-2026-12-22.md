# 관리자·라인 담당자 설명서 대조 · 2026-12-22

**판정: 고친 뒤 사용할 수 있습니다. 다만 제품 쪽에 결정이 필요한 항목이 남아 있습니다.** 설명서를 그대로 따르면 라인 키와 설정을 지우거나, MES 알림을 모두 잃거나, 되돌린 서버가 시작하지 않을 수 있는 곳을 찾았습니다.
일곱 쪽에서 틀리거나 빠진 설명을 고쳤습니다(3절). 불량을 합격으로 읽게 하는 잘못된 워드 배치나 기본값은 찾지 못했습니다. 게이트웨이가 꺼지면 PLC에 마지막 합격이 남을 수 있다는 설명이 빠져 있어 추가했습니다.
제품은 고치지 않았습니다. `deploy.md`의 되돌리기 명령, 수동 백업의 비밀 파일 포함, 수동 복사 폴더의 보관 기한은 제품이나 설치 문서에서 고쳐야 합니다(4절).

기준은 `b7b1ccc3`입니다. 코드, 배포 스크립트와 시험을 읽어 대조했습니다. 줄 번호는 고친 뒤 설명서의 번호입니다. "확인"은 코드를 직접 읽은 것이고, 추론한 것은 "추론"이라고 적었습니다.

## 1. 가장 중요한 항목

1. Linux 설치 명령을 다시 실행하면 `site.toml`, `camera.toml`이 예시로 바뀌고 `key.env`가 비워집니다. Linux 업그레이드 절차도 없었습니다. → 고침
2. `docs/deploy.md`의 되돌리기 명령에는 TLS 개인 키를 되돌려 놓는 단계가 없습니다. 백업은 이 키를 뺍니다. → 설명서에 단계 추가, 설치 문서는 목록에 남김
3. 직접 실행한 백업과 업그레이드 전 백업에는 메일 암호와 사내 계정 로그인 비밀 파일이 들어갈 수 있습니다. → 고침, 제품 동작은 목록에 남김
4. MQTT 수신처를 바꾸고 같은 대기열 파일을 쓰면 그 뒤의 알림을 모두 잃습니다. → 고침
5. 게이트웨이 PC가 꺼지면 PLC 메모리에 마지막 합격이 남을 수 있습니다. → 고침
6. 사람이 만든 판정별 복사 폴더는 보관 기한을 정해도 지워지지 않습니다. → 고침, 제품 동작은 목록에 남김
7. 백업 기한 초과 알림은 기본으로 꺼져 있습니다. → 고침, 기본값은 목록에 남김
8. 업그레이드가 실패하면 서비스가 멈춘 채로 남는다는 설명이 관리자용 쪽에 없었습니다. → 고침

## 2. 읽는 법

"고침"은 설명서를 고쳤다는 뜻입니다. "목록"은 설명서 밖의 일이어서 적기만 했다는 뜻입니다.

## 3. 쪽별 대조

### administrator.md

| 줄 | 설명서가 말하던 것 | 사실 | 근거 | 처리 |
| --- | --- | --- | --- | --- |
| 80 | `python -m backend.accounts_cli`를 어디서나 실행 | 설치 폴더에서 `.team-backend/bin/python`으로 실행해야 함 | `deploy/run:5`, `backend/accounts_cli.py` | 고침 |
| 198 | 추가할 수 없는 폴더 목록의 일부 | `/var`, `/var/tmp`, `/mnt`, `/media`, `/opt`와 서비스 계정의 `.ssh`, `.config`, `.gnupg`도 거절 | `backend/api/v2/inspection_folders.py:207-225` | 고침 |
| 198 | 본인 확인 비밀번호를 틀렸을 때의 영향이 없음 | 로그인 실패와 함께 셈 | `inspection_folders.py`의 `reauthenticate` | 고침 |
| 534~538 | 재전송 응답 표에 다섯 응답이 없음 | 409 `source_decision_changed`, `normal_label_changed`, `line_model_mode`, 422 `invalid_key`, 413 `too_large` | `backend/api/v2/line_inference.py:138-163, 549-570` | 고침 |
| 609 | 백업 기한 초과를 메일로 받을 수 있음 | `MODU_BACKUP_MAX_AGE_SECONDS` 기본값 0에서는 알리지 않음 | `backend/api/v2/operations_status.py:561-575` | 고침 |
| 735 | 서비스 설정에 지정한 비밀 파일은 백업에서 빠짐 | 예약 백업에서만 확실함. `deploy/backup`은 서비스 환경 파일을 읽지 않음. `$MV_DATA/secrets`는 언제나 빠짐 | `backend/team_restore.py:30, 704-707`, `deploy/backup`, `deploy/modu-team-backup.service:7`, `deploy/upgrade:82` | 고침 |
| 735 | 개인 키 파일은 빠짐 | 프로젝트와 설치 가중치 폴더, 데이터베이스에 있으면 빼지 않고 백업이 실패함 | `team_restore.py`의 `_private_key` 검사 | 고침 |
| 736, 741 | 성공과 실패를 구분하는 방법이 없음 | "백업 완료 · …", "복원 완료 · …", 실패는 종료 코드 1 | `team_restore.py:1062-1067, 1402-1405` | 고침 |
| 757~759 | 복원 출력 표에 세 줄이 없음 | 사진 해시 일치, 사진 해시 기록 없음, 계정 저장소 없음 | `team_restore.py:1291-1322` | 고침 |
| 766~768 | 환경 파일만 맞추고 시작 | TLS 개인 키를 되돌려 놓아야 함. 같은 서버에서 폴더를 바꾸면 서비스도 다시 등록해야 함 | `backend/team_server.py`의 `--cert`, `--key` 검사, `deploy/install-service:17, 37-57` | 고침 |
| 784~789 | 복사한 사진을 기한 뒤 지움 | 실시간 검사의 `합격`, `불합격`, `재검` 사본만 지움. 직접 복사한 폴더, 종류별 폴더, 설정 전의 사본은 남음 | `backend/api/v2/inspection_retention.py:16-17, 60-64`, `inspection.py:2575, 2670` | 고침 |

### references.md

| 줄 | 설명서가 말하던 것 | 사실 | 근거 | 처리 |
| --- | --- | --- | --- | --- |
| 9 | Node.js 준비 | 24.x만 됨. 두 폴더에 각각 50 GiB 필요 | `deploy/check-prerequisites` | 고침 |
| 92 | 새 사본을 기한 뒤 정리 | 실시간 검사의 사본만 | 위와 같음 | 고침 |
| 142~143 | 백업 유닛 파일을 직접 복사 | `deploy/install-service`가 이미 등록함. 원본을 복사하면 기본 경로로 돌아감 | `deploy/install-service`의 `render` | 고침 |
| 145 | 기한 초과 알림 설정이 없음 | 기본 꺼짐 | `operations_status.py:561` | 고침 |
| 155 | 업그레이드 실패 때의 상태가 없음 | 백업, 설치, 이관에서 실패하면 멈춘 채로 남음. `MV_DEVICE`를 빼면 CPU로 설치 | `deploy/upgrade:70-105`, `deploy/install:6` | 고침 |
| 157~167 | 되돌리기가 한 문장 | 순서, TLS 키, `secrets`, 다시 승인할 항목 | `deploy/upgrade`, `team_restore.py`, `docs/deploy.md` 6절 | 고침 |

### line-connection.md

| 줄 | 설명서가 말하던 것 | 사실 | 근거 | 처리 |
| --- | --- | --- | --- | --- |
| 113 | 설치 명령을 다시 실행해도 되는 것처럼 읽힘 | 설정이 예시로 바뀌고 키 파일이 비워짐 | 같은 쪽 설치 블록의 `install -m 600` 세 줄 | 고침 |
| 134 | Linux 업그레이드와 되돌리기가 없음 | 설정을 두고 프로그램만 바꾸는 순서 추가 | 설치 블록, 두 유닛 파일. 대역 명령으로 파일 단계만 한 번 실행함 | 고침 |
| 215 | 설정을 바꾼 뒤의 재시작이 없음 | 시작할 때 한 번만 읽음 | `integrations/gateway/gateway.py`, `integrations/collector/collector.py` | 고침 |
| 242 | `lost_s`가 모든 방식에 적용 | 하드웨어 트리거에는 적용되지 않음. `_s` 값은 0~10초 | `collector.py`의 `step`, `_validate_camera` | 고침 |
| 251~252 | 처음 다섯 부품이 재검 | 다섯 번째로 일치하는 사진은 받아들이므로 적어도 처음 네 부품 | `collector.py:215-236, 397-445` | 고침 |
| 283~293 | 허용 범위와 `port` 기본값 없음 | 범위를 벗어나면 게이트웨이가 시작하지 않음 | `gateway.py:86-118` | 고침 |
| 295 | 서버 시간 제한이 없음 | 서버는 5초 뒤 재검(`timeout`)으로 답함. PLC는 오류 0, 결과 3을 읽음 | `line_inference.py:494, 604-613` | 고침 |
| 345 | 기존 대기열을 보낸 뒤 수신처를 바꿈 | 대기열 파일도 새로 지정해야 함. 아니면 모든 알림을 잃음 | `integrations/gateway/mqtt_output.py:133-140`, `gateway.py:853` | 고침 |
| 362 | 점검 항목이 언제나 여덟 개 | 선택 항목이 더 있고 `warn`, `skip`은 통과가 아님 | `integrations/gateway/doctor.py`의 `run` | 고침 |
| 402 | 답이 없을 때 PLC가 읽는 값이 없음 | 상황별 응답 번호, 결과, 오류. 꺼지면 마지막 값이 남음 | `gateway.py:560-790`, `integrations/gateway/protocols.py`의 `INITIAL`. 마지막 줄은 추론 | 고침 |
| 541 외 | 키 폐기 | 화면의 말은 회수 | `web/src/messages.ts` | 고침 |

### commissioning.md, limits.md, pilot.md, verification-findings.md

| 쪽과 줄 | 설명서가 말하던 것 | 사실 | 근거 | 처리 |
| --- | --- | --- | --- | --- |
| commissioning 10 | 하트비트 장애를 기한보다 먼저 확인 | `deadline`이 `watchdog` + `poll`의 두 배보다 커야 함 | `integrations/gateway/commission.py:119` | 고침 |
| commissioning 11 | 시운전 주제의 구독만 허용 | 발행도 허용해야 함 | `mqtt_output.py`의 시운전 주제 발행 | 고침 |
| limits 20 | `촬영 이상 의심` 재검 | 화면 문구는 `촬영 이상이 의심됩니다.`로 시작 | `web/src/messages.ts:2877` | 고침 |
| limits 46 | 라인 추론 한도가 없음 | 5초, 요청마다 30초까지 | `line_inference.py:494` | 고침 |
| pilot 70 | 기한 초과 알림의 기본 상태가 없음 | 기본 꺼짐 | `operations_status.py:561` | 고침 |
| verification-findings 전체 | 화면과 서버의 불일치 10건이 남아 있음 | 10건 모두 고쳐짐. 주석 한 줄만 남음 | 그 쪽의 표 | 고침 |

## 4. 제품이나 다른 문서에서 고쳐야 할 것 (목록)

1. **`docs/deploy.md` 514~527줄 되돌리기 명령.** 데이터 폴더를 옮기고 복원하지만 TLS 개인 키를 되돌려 놓지 않습니다. 인증서만 있으면 `deploy/install`도 새 키를 만들지 않습니다(`deploy/install:104`). 서버가 시작하지 않는다는 것은 코드로 추론했고 실행하지 않았습니다. `scripts/acceptance/upgrade_rehearsal.sh`는 원래 인증서 폴더를 그대로 쓰므로 이 경우를 잡지 못합니다.
2. **비밀 파일이 백업에 들어갈 수 있음.** `deploy/backup`과 `deploy/upgrade`가 서비스 환경 파일의 두 변수를 읽도록 고치는 편이 안전합니다.
3. **보관 기한이 직접 복사한 폴더에 적용되지 않음.** 복사 폴더의 이름을 사람이 읽는 형식으로 바꾸면서(커밋 `aa4cbd49e`) 자동 삭제의 이름 형식(`inspection_retention.py:17`)은 그대로 남았습니다. `docs/deploy.md` 362줄은 지운다고 적습니다. 종류별 폴더도 대상이 아닙니다.
4. **백업 기한 초과 알림이 기본으로 꺼짐.** `deploy/install-service`가 만드는 환경 파일에 값을 넣을지 결정이 필요합니다.
5. **MQTT 수신처가 바뀌어도 게이트웨이가 계속 운전함.** PLC 검사를 지키는 선택이지만 알림은 모두 잃습니다. 로그와 점검 명령으로만 알 수 있습니다.
6. **`docs/deploy.md`의 오래된 문장.** 372줄은 저장 평가의 최소 불량 수를 1장까지 낮추고 예외를 둘 수 있다고 하지만 하한은 30장이고 예외는 없습니다. 378줄은 백업에 TLS 키가 들어간다고 적습니다.
7. **수동 백업과 업그레이드 전 백업은 자동으로 지워지지 않음.** 디스크가 찰 수 있습니다. 설명서에는 적었습니다.
8. **점검 명령의 출력은 `폐기`, 화면은 회수**입니다(`doctor.py:280`).
9. `web/src/domain/fieldNotice.ts`의 `basis` 주석이 현장 불량만 센다는 현재 동작과 다릅니다.

## 5. 시험이 지키지 않는 약속

이름으로 찾은 범위의 결과입니다. 다른 이름의 시험이 있을 수 있습니다.

- 직접 실행한 백업에서 비밀 파일이 빠지는지. `backend/tests/test_acceptance_backup.py:66-67`은 시험이 환경 변수를 직접 넣으므로 이 경우를 지나칩니다.
- `docs/deploy.md`의 되돌리기 명령을 적힌 대로 실행하는 시험
- 업그레이드의 설치나 이관이 실패한 뒤 서비스가 멈춘 채로 남는지
- 사람이 만든 복사 폴더의 보관 기한. `test_output_space_and_retention_only_delete_marked_copies`는 `합격` 폴더만 봅니다.
- 이번에 추가한 Linux 업그레이드 명령. 설치, 점검, OPC UA 블록은 `integrations/tests/test_install.py`가 실행합니다.
- 데이터 폴더를 바꾼 뒤 `deploy/install-service`를 다시 실행하는 절차

## 6. 현재 화면과 다른 그림

그림은 다시 만들지 않았습니다. 그림에 보이는 문장을 현재 화면 문구에서 찾아 대조했습니다.

| 그림 | 다른 점 |
| --- | --- |
| `images/decisions.png` | 날짜를 "이 브라우저의 시간대" 기준이라고 안내합니다. 지금은 서버 시간대를 씁니다. 날짜를 잘못 읽을 수 있어 먼저 바꾸는 편이 좋습니다. |
| `images/live.png` | 머리 설명과 같은 사진을 다시 받았을 때의 안내가 현재 문구와 다릅니다. |
| `images/line.png` | 발급한 키 설명과 수신 주소 변경 안내가 현재 문구와 다릅니다. |
| `images/acceleration.png` | 머리 설명이 현재 문구와 다릅니다. |

`images/acceleration-refused.png`와 `images/inspection-pace.png`는 눈으로만 보았고 문구를 하나씩 대조하지 않았습니다.

## 7. 맞는 것으로 확인한 주요 항목

- 로그인 차단 횟수와 시간, 세션 시간, 비밀번호 규칙
- 예약 백업 03시, 놓친 회차 생략, 7개 보존, 새 폴더에만 복원, 복원 뒤 세션 삭제와 경로 재승인
- 명령 2워드와 상태 13워드, 방식별 주소, 오류 0~4, `poll` 0.05초·`watchdog` 2초·`deadline` 7초, 키당 분당 120회, 래더 예제의 8초와 3초
- 메일 알림의 10회 시도와 7일 재시도, 변화 감지 기본값, 가속 허용 오차 0.001과 90%, 검사 5,000장과 4 GiB, 최소 여유 공간, 모델 보관 수 0~1,000
- 목표 미검률의 상한 5%, 현장 불량 97개, GPU 메모리 산식과 두 예시, 처리 시간 측정의 2회·30장·20초

## 8. 실행한 것과 확인하지 않은 것

- 재실행 직전 서버 부하는 41.66으로 기준 40을 조금 넘었습니다. 시험 로그 세 개를 잠시 서버의 `/tmp`에 썼다가 지웠습니다.
- 개발 서버에서 `web/src/manualPhrases.test.ts`, `web/src/screens/help/manualIndex.test.ts`, `web/src/screens/help/manual.test.ts`를 실행했습니다. 처음에는 128건 중 125건 통과, 3건 실패였습니다. 두 건은 새로 넣은 인용 표기 때문이어서 설명서를 고쳤고, 한 건은 5초 제한 시간 초과였습니다. 제한 시간을 40초로 늘려 다시 실행해 7건, 4건, 117건이 모두 통과했습니다. 기본 제한 시간으로는 다시 실행하지 않았습니다.
- `integrations/tests/test_install.py`와 `test_review_commission_2026_12_19.py`는 서버 부하가 40을 넘어 실행하지 않았습니다. 설명서의 휠 수, 점검 항목 이름, 명령 블록 표시, 용어 조건만 같은 방식으로 대조했습니다.
- 백업, 복원, 업그레이드와 되돌리기, 실제 PLC·카메라·MQTT 브로커는 실행하지 않았습니다.
- `limits.md`의 측정값은 다시 재지 않았습니다. 일부만 기록과 대조했습니다. `line-connection.md` 7.3절의 PLC 오류 코드는 일부 상수만 확인했고, 10절의 측정값과 영상 재개 뒤 "약 3초"는 확인하지 않았습니다.
- 사내 계정 로그인, 도우미 공급자, 오프라인 컨테이너 설치(`deploy/offline`)와 Windows 설치의 실제 동작은 확인하지 않았습니다.
- `pilot.md`의 화면 문구는 문구가 있는지만 확인했습니다. 화면의 동작은 열어 보지 않았습니다.

## 9. 이후 제품에서 고친 것

1~7절은 대조할 때의 상태를 그대로 남긴 기록입니다. 4절과 5절의 항목은 같은 날 다음과 같이 처리했습니다.

| 4절 항목 | 처리 | 지키는 시험 |
| --- | --- | --- |
| 1, 6 되돌리기 명령과 오래된 문장 | 되돌리기는 `deploy/rollback` 하나로 합니다. 인증서와 개인 키를 백업 때의 짝으로 되돌리거나 거부합니다. 두 문장도 고쳤습니다. | `backend/tests/test_acceptance_rollback_2026_12_22.py`가 문서의 명령을 그대로 실행하고 실제 서버를 HTTPS로 엽니다. |
| 2 백업의 비밀 파일 | 백업은 제품이 만드는 자료의 목록으로 만들고, 비밀 파일의 위치를 모르면 멈춥니다. 업그레이드 전 백업은 새 버전의 도구가 만듭니다. 복원은 끝에 다시 준비할 항목을 출력합니다. | `backend/tests/test_backup_secrets_by_hand_2026_12_22.py` |
| 3 보관 기한 | 서버가 기록한 사본만 지웁니다. 기록이 없는 이전 사본은 지우지 않고 저장 공간 화면에 출력 폴더별 수를 표시합니다. | `backend/tests/test_copy_retention_2026_12_22.py` |
| 4 기한 초과 알림 | 새 설치에서 26시간으로 켜집니다. 기존 설정은 바꾸지 않고 업그레이드가 끝에 알립니다. | `backend/tests/test_installer_first_day.py`, `backend/tests/test_backup_secrets_by_hand_2026_12_22.py` |
| 5 MQTT 수신처 | 이 작업의 범위가 아닙니다. 게이트웨이 담당자에게 넘겼습니다. | 없음 |
| 7 지워지지 않는 백업 | 저장 공간 화면에 수와 크기를 표시하고 공간이 부족하면 경고합니다. 자동으로 지우지 않습니다. | `backend/tests/test_server_setup.py`, `web/src/screens/admin/BackupCard.test.tsx` |
| 8 `폐기` 표현 | 남아 있습니다. 문장이 `integrations/gateway/doctor.py`에만 있어 게이트웨이 담당자가 고쳐야 합니다. | 없음 |
| 9 주석 | 고쳤습니다. | 해당 없음 |

1절 1번의 설치 명령은 다시 실행해도 기존 설정과 키를 유지합니다. Linux 명령은 `integrations/tests/test_reinstall_2026_12_22.py`가 실행합니다. Windows의 `install.ps1`은 글만 대조했으며 **실제 Windows에서 확인하지 않았습니다.**

5절에서 업그레이드 실패 뒤의 정지 상태, Linux 업그레이드 명령, 데이터 폴더를 바꾼 뒤의 `deploy/install-service` 재실행에도 시험을 추가했습니다. 실제 서버의 업그레이드, 되돌리기와 복원은 실행하지 않았습니다. 시험은 임시 폴더와 대역 설치 도구를 씁니다.

그 뒤 관리자 화면에 예약 백업의 실패 사유, 지금 백업, 보관 개수, 복원 점검, 출력 사본 보관 기한과 업그레이드 준비를 추가했습니다. 위 표의 3번은 화면에서 저장한 기한에도 적용됩니다. 4번의 알림 기한은 설치된 예약의 간격을 따릅니다. 설계와 권한은 [관리자 화면의 서버 관리](admin-server-care-2026-12-22.md)에 있습니다.

같은 날의 독립 검증([배포 교차 검증](crosscheck-deploy-2026-12-22.md))이 위 처리에서 찾은 32개 항목도 고쳤습니다. 표의 처리 내용은 그 뒤의 상태입니다. 항목별 재현 시험은 `backend/tests/test_crosscheck_deploy_2026_12_22.py`와 `integrations/tests/test_crosscheck_reinstall_2026_12_22.py`에 있습니다.

설치·업그레이드·백업·복원의 정적 검토에서 넘겨받은 네 항목은 다음과 같이 처리했습니다.

| 항목 | 처리 | 지키는 시험 |
| --- | --- | --- |
| F-02 되돌리기 | 백업한 뒤에 만든 자료의 수와 보존할 폴더를 알리고 확인을 받습니다. 이전 버전과 실행 환경을 먼저 설치하고, 복원할 수 있을 때만 데이터를 옮깁니다. 마운트한 데이터 폴더는 같은 디스크 안에서 내용을 옮깁니다. | `backend/tests/test_rollback_set_aside_2026_12_22.py` |
| F-09 컨테이너 백업 | 비어 있는 마운트 폴더에 `deploy/restore`로 복원할 수 있습니다. 컨테이너 절차의 문장은 그 문서의 담당자에게 넘겼습니다. | 같은 파일 |
| F-16 문서와 코드 | 업그레이드 예시는 설치된 장치 구성을 읽습니다. 백업이 담는 세션과 담지 않는 실행 환경, 백업이 중단된 뒤 서비스를 다시 시작하는 조건을 적었습니다. | 같은 파일 |
| F-17 감사 기록 한도 | 한도는 그대로 두고 관리자 안내에 한도와 오래 보관하는 방법을 적었습니다. | 해당 없음 |

## 10. 자동 합격을 말하는 문장

이번 버전의 결정은 두 가지입니다. 라인에는 합격을 보내지 않고, 자동 합격은 실시간 검사에만 남깁니다. 설명서에서 폴더 검사, 올린 사진 또는 라인이 자동으로 합격한다고 읽히는 문장과 그 근거 규칙은 다음과 같습니다. 줄 번호는 이 절을 쓴 때의 것입니다.

**이 브랜치의 코드에는 두 번째 결정을 지키는 규칙이 없습니다.** `backend/api/v2/inspection.py`의 804~813행은 저장 평가(`designation.pass_criterion`)와 검사 영역만 확인하고, 실시간 검사인지는 묻지 않습니다. 현장 확인 근거가 모이면 올린 사진과 한 번 검사하는 폴더도 `합격`이 됩니다. `backend/tests/test_inspection_region.py`의 311행은 올린 사진이 `OK`가 되는 것을 확인하는 시험입니다. `rc-drift-1`은 입력마다 200장을 확인할 때까지 미룰 뿐이고, 이 합격을 없애는 `ds-driftgate-1`은 이번 통합에 들어가지 않습니다. 설명서는 이 때문에 "사람이 모두 확인하십시오"라고 적었습니다. 규칙은 `inspection.py`의 담당자가 추가해야 합니다.

| 문장 | 지금 코드에서 | 이번 버전의 결정에서 | 처리 |
| --- | --- | --- | --- |
| `README.md` 제품 개요 "확신하지 못하거나 처리하지 못한 사진은 … 재검으로" | 확신한 사진이 합격으로 나간다고 읽힘 | 틀림 | 고침 |
| `README.md` 작업 흐름 그림 "자동 합격 열림?" | 모든 검사에 참 | 폴더 검사와 라인에는 틀림 | 고침 |
| `README.md:153` "합격은 … 판정했을 때만 PLC에 나갑니다", `:164` 그림의 `합격` | 참 | 틀림. PLC에 합격이 나가지 않음 | `rc-line-1`이 고침. 여기서는 바꾸지 않음 |
| `docs/manual/line-connection.md:8`, `:514`~`:516`, `:519` 라인의 자동 합격과 합격 재전송 | 참(`line_inference.py`) | 틀림 | `rc-line-1`과 `fx-linehard-1`의 몫 |
| `docs/manual/inspector.md:20` "그때 합격이 되고 … 현재 판정으로 답합니다" | 참(두 사람 확인) | 장비가 받는 답은 재검 | `fx-linehard-1`을 병합한 뒤 고쳐야 함 |
| `docs/manual/administrator.md:418`, `:421`, `:524`, `:533`, `:556` 라인 합격 기록 | 참 | 이전 버전이 남긴 기록에만 참 | 남김. 병합 뒤 다시 대조 |
| `docs/manual/drift-watch.md:44` "보류하는 동안에는 폴더 검사, 실시간 검사, 한 장 판정, 라인 판정 모두에서 … 재검" | 참 | 보류하지 않으면 모두 합격할 수 있다고 읽힘 | `rc-drift-1`이 같은 쪽을 고치는 중이라 남김 |
| `docs/manual/reports.md:80`, `:82` 검사 보고서의 예 "자동 합격 141장" | 참 | 실시간 검사의 보고서일 때만 참 | 남김 |
| `docs/manual/auto-pass.md:3`, `docs/manual/limits.md` 1절 5항, `docs/deploy.md:374` 일반 규칙 | 참 | 실시간 검사에만 참 | 범위를 덧붙임 |
| `docs/manual/auto-pass.md:90`, `glossary.md:18`, `inspector.md:82`, `pilot.md:32`, `quality.md:743`, `docs/STATUS.md:36` "자동 합격이 열린 뒤" | 참 | 어느 검사인지 말하지 않음. 실시간 검사에만 참 | 남김 |

`rc-drift-1`의 `docs/manual/drift-watch.md:107`은 한 장 판정이 확인을 마친 뒤 합격으로 답한다고 적습니다. 이 문장도 두 번째 결정과 다릅니다.

## 11. 설치·복원 정적 검토의 17개 항목

`rc-deploy-1`의 `docs/rebuild/review-gemini-deploy-2026-12-22.md`를 이 브랜치의 코드와 대조한 결과입니다. "이 브랜치의 몫이 아님"은 고치지 않았다는 뜻이며, 닫혔다는 뜻이 아닙니다.

| 항목 | 구분 | 내용 |
| --- | --- | --- |
| F-01 업그레이드 중단 | 일부만 닫힘 | 백업이 실패하면 이전 서비스를 다시 시작하고, 백업 도구는 멈추기 전에 확인합니다(`test_refusal_starts_previous_https_installation`, `test_preflight_refuses_before_stop`). 설치나 이전 단계의 실패 뒤 정지, 장치 구성 확인, 시작 뒤의 `/health` 확인은 `ft-upgradecmp-1`의 몫입니다. |
| F-02 되돌리기 | 이 브랜치에서 고침 | `6a0ca1b94`, `b0677d904`. `backend/tests/test_rollback_set_aside_2026_12_22.py`, `backend/tests/test_acceptance_rollback_2026_12_22.py` |
| F-09 컨테이너 백업 | 이 브랜치에서 고침 | `6a0ca1b94`(비어 있는 마운트 폴더에 복원, `test_restore_into_an_empty_mounted_folder`). 문서는 `fx-deploy-1`이 아래 문장으로 바꿉니다. |
| F-16 문서와 코드 | 이 브랜치에서 고침 | `b6bd9fa4b`. `test_the_upgrade_example_reads_the_installed_device`, `test_a_backup_that_is_cut_starts_the_service_again` |
| F-17 감사 기록 한도 | 이 브랜치에서 고침 | `b6bd9fa4b`. 한도는 그대로이고 설명서에 적었습니다. |
| F-06 백업의 신호 처리 | 일부만 닫힘 | `INT`, `TERM`, `HUP`으로 끝난 수동 백업은 서비스를 다시 시작합니다(`test_a_backup_that_is_cut_starts_the_service_again`). `SIGKILL` 뒤의 재시작과 예약 백업이 신호로 끝났을 때의 실패 표시는 이 브랜치의 몫이 아닙니다. |
| F-11 `root` 실행 | 일부만 닫힘 | `deploy/rollback`만 데이터 폴더의 소유자가 아니면 거부합니다. 나머지 명령은 이 브랜치의 몫이 아닙니다. |
| F-03, F-04, F-05, F-07, F-08, F-10, F-12, F-13, F-14, F-15 | 이 브랜치의 몫이 아님 | 고치지 않았습니다. |

### 컨테이너 절차에 쓸 문장

`docs/rebuild/offline-delivery.md`의 61~66행을 대신할 문장입니다. **실제 컨테이너에서는 실행하지 않았습니다.** 비어 있는 마운트 폴더에 복원하는 동작은 시험용 바인드 마운트로만 확인했습니다.

> 서비스를 중지한 뒤 제품의 백업 도구를 컨테이너 안에서 실행합니다. 백업에는 TLS 개인 키, 메일·사내 로그인·도우미의 비밀이 들어가지 않습니다.
>
> ```bash
> docker compose --profile cpu stop
> docker compose --profile cpu run --rm --no-deps -e MODU_SERVICE_ENV=/dev/null \
>   --entrypoint deploy/backup cpu /data/backups/<이름>.tar.gz
> ```
>
> 만든 파일을 볼륨 밖의 다른 디스크로 복사하고 SHA-256을 따로 적어 둡니다. 복원할 때는 서비스를 중지하고 비어 있는 교체 볼륨을 `/data`에 연결합니다. 백업 파일은 볼륨 밖에서 읽기 전용으로 연결하며 UID 10001이 읽을 수 있어야 합니다.
>
> ```bash
> docker compose --profile cpu run --rm --no-deps -e MODU_SERVICE_ENV=/dev/null \
>   -v <백업 폴더>:/restore:ro --entrypoint deploy/restore cpu /restore/<이름>.tar.gz
> ```
>
> 복원이 끝나면 `재설정 필요`에 나온 항목과 TLS 개인 키를 다시 준비한 뒤 서비스를 시작합니다.

컨테이너의 서비스 설정에 비밀 파일 경로가 있으면 `MODU_SERVICE_ENV=/dev/null` 대신 그 설정 파일을 지정해야 합니다. 그래야 그 파일들이 백업에서 빠집니다.

### `deploy/upgrade`에서 바꾼 줄

70~91행(필요한 파일 확인, 새 버전의 도구를 별도 폴더에 풀기, 멈추기 전의 확인, 두 안내), 96행과 `teamctl start` 세 곳의 `9>&-`, 100~111행(새 버전의 도구로 만드는 백업과 실패 뒤의 정리)입니다. 되돌리기는 `deploy/rollback`과 `backend/team_rollback.py`에 따로 있습니다.

## 12. 되풀이해 찍는 부품

`docs/manual/auto-pass.md`의 `현장 확인을 묶는 기준`에 두 문단을 더했습니다. 현장 확인이 사진 한 장을 부품 한 개로 세고 같은 부품인지 알 수 없다는 것과, 되풀이해 찍는 부품의 사진을 운영 검사에 넣지 말라는 것입니다.

**이미 들어간 사진을 근거에서 빼는 기능은 제품에 없습니다.** 근거에서 빠지는 사진은 접수할 때 정해집니다(`field_evidence.assign`의 `excluded`). 나중에 바꾸는 화면이나 API는 찾지 못했습니다. 검사를 삭제해도 결정 기록은 남고, 판정을 되돌리면 그 사진은 확인 대기가 되어 뒤의 확인까지 막습니다. 설명서에는 이 내용을 약속으로 적지 않았습니다.

## 13. 세 번째 보안 검토와 백업 목록

업그레이드 비교 브랜치와 합친 뒤에는 `deploy/rollback`, `backend/team_rollback.py`와 `backups/last-return.json`이 없습니다. 되돌리기는 `deploy/upgrade --return` 하나이고, 사본의 보관 기간이 지난 뒤에는 `--from-backup`으로 업그레이드 전 백업에서 사본을 다시 만들어 같은 길로 되돌립니다(`backend/return_from_backup.py`). 이 문서에서 `deploy/rollback`이라고 쓴 부분은 합치기 전의 기록입니다. 아래의 보호는 모두 새 경로에 있으며, 소유자 확인은 이제 `deploy/upgrade`의 모든 명령에 적용됩니다.

| 항목 | 고친 내용 | 시험 |
| --- | --- | --- |
| SC-au-manual-a-1 | 되돌리기가 백업한 뒤에 바뀐 라인 키, 계정, 역할, 운영 모델, 합격 기준을 동의 전에 이름으로 출력합니다. 서비스를 멈춘 뒤 다시 비교해 새로 바뀐 것이 있으면 한 번 더 묻습니다. 목록은 `backups/last-return.json`에 남깁니다. 비교는 `ft-upgradecmp-1`의 `backend/upgrade_changes.py`를 그대로 가져와 씁니다. | `test_review_security_third_c_au_manual_a_2026_12_23.py`, `test_rollback_set_aside_2026_12_22.py`의 `test_a_key_revoked_after_the_backup_...`, `test_a_key_revoked_while_the_question_was_open_...` |
| SC-au-manual-a-2 | 데이터 폴더가 마운트 지점이면 도구, `state`, `names`, `plan.json`을 설치 체크아웃의 git 폴더에 둡니다. 설치 도구가 쓰는 임시 데이터 폴더만 데이터 폴더 안에 두며, 서비스를 멈춘 뒤 새로 만듭니다. 보존할 폴더의 이름 형식과 백업에서 온 이름이 데이터 폴더 안에 있는지 확인합니다. | `test_review_security_third_c_au_manual_a_mounted_2026_12_23.py`, `test_a_backup_that_names_a_place_outside_...`, `test_a_folder_the_tool_did_not_name_...` |
| 백업 목록 | 코드에 나오는 저장소 이름이 `backend/team_contents.py`의 목록에도, 이유를 적은 `LEFT_OUT`에도 없으면 시험이 실패합니다. | `test_team_contents_names_2026_12_23.py` |

비교하지 않는 것은 실시간 검사의 시작과 중지 상태, 백업에 넣지 않는 비밀 값입니다. 도구가 이 사실을 출력합니다. 백업 목록 시험은 변수로만 만든 이름과 이전 엔진(`backend/engine`)의 폴더 이름을 판단하지 못합니다. 이전 엔진에서는 데이터베이스 파일만 확인합니다.

병합 예행 가지에서 이 시험을 돌리면 다른 가지가 더한 `line-timing.sqlite`, `drift-watch.sqlite`, `photo-pixels.sqlite`, `shown.sqlite`, `evaluation-sheets`, `line-originals`, `line-passes`, `server-settings`, `upgrade-comparison.json`, `deleted-projects.jsonl`이 모두 드러납니다. 백업에 필요 없는 이름도 함께 나오므로 병합할 때 하나씩 분류해야 합니다.

## 14. 이번 판의 판정 규칙 결정과 겹치는 곳

판정 규칙의 결정(C1 합격은 이어받지 않음, C2 되돌리기로 합격이 다시 서지 않음, C3 두 번째 확인은 끄거나 모든 합격에 적용, C4 두 번째 사람이 첫 판정을 모른다고 주장하지 않음, C5 합격의 확인과 게시를 한 번에 처리)이 들어 있는 브랜치를 2026-12-23에 병합했습니다(`98b257cdc`). 그 브랜치가 고친 설명은 그대로 두고, 남아 있던 문장만 고쳤습니다.

| 결정 | 이 브랜치에서 고친 문장 |
| --- | --- |
| C1 | `administrator.md`의 재전송 응답(이어받은 합격은 이전 버전의 응답에만 해당), `line-connection.md`의 HTTP 409 `source_decision_changed` |
| C2 | `administrator.md`의 재전송 응답(앞의 불합격만 다시 서고, 앞의 합격은 다시 서지 않음) |
| C3 | `auto-pass.md`의 표본 비율 네 곳(켜 두면 전부 사람이 확인, `field_evidence.current_controls`의 `percent`), `administrator.md`의 라인 합격 안내(`carried.single_line_passes`), `glossary.md`의 두 사람 확인 |
| C4 | `administrator.md`의 두 사람 확인을 기다리는 판정(첫 판정을 알 수 없다는 문장을 뺌) |

남은 곳: `backend/upgrade_changes.py`와 `backend/api/v2/approval_revision.py`는 이 설정을 아직 `두 사람 확인 비율`과 `첫 판정 가리기`라고 부릅니다. 앞 파일은 업그레이드 비교 브랜치의 파일과 바이트까지 같게 두었고 뒤 파일은 판정 규칙 브랜치의 파일이므로 고치지 않았습니다. `docs/manual/labelling-guide.md`의 독립 표시는 이름표를 다시 그리는 절차이며 판정의 두 번째 확인과 다릅니다.

## 15. 검사 사본의 보관 기한은 정한 뒤의 사본에만 적용

이전에는 보관 기한을 정하거나 줄이면 그 전에 저장한 사본도 다음 점검에서 바로 지웠습니다. 이제 기한이 유효해진 시각을 남기고 그 뒤에 저장한 사본만 지웁니다. 기한을 바꾸거나 껐다가 다시 켜면 그 시각부터 새로 셉니다. 그 전의 사본은 `before_period`로 세어 `검사 사본 정리`에 표시합니다. 확인은 `test_a_period_applies_only_to_copies_written_after_it_was_set`에 있습니다.

2026-12-23에 보관 기한을 화면에서 바꾸는 브랜치와 합쳤습니다. 기한과 시작 시각은 `inspection_retention.rule` 한 곳에서 `server-settings`를 읽으며, 이 브랜치가 `inspection-copies.sqlite`에 두었던 `period` 표는 없앴습니다. 화면은 이미 있는 사본의 수를 보여 주고, 그 수를 확인받은 경우에만 이전 사본에도 기한을 적용합니다. 자세한 내용은 [서버 관리 기록](admin-server-care-2026-12-22.md)의 14절에 있습니다.

## 16. Joining the verdict branch (2026-12-23)

Merged: `112d56bf6` into this branch in `98b257cdc`. Code and tests last changed in `850449de7`, manual text in `cb6e65dfb`; what follows after that is this section.

### Conflicts

| File | Chosen | Rule |
| --- | --- | --- |
| `backend/api/v2/inspection.py`, `copy_watch_results` | the joined step: the verdict is read, the file appears and the copy is noted under the project lock and the ledger write lock. The clean-up record is written last, after the commit and outside the locks. The older code of this branch (drift check at the rename, `changed_before_copy`) is gone | C5 |
| `inspection.py`, `sorted_copy`, `copy_inspection` | the joined publication; the clean-up record follows it. A pass withdrawn in between is recorded where it lies (`_copy_folder`) | C5 |
| `backend/api/v2/live_copies.py`, `_move` | both: the joined move inside a per-verdict copy; `placed` names the path inside that copy, so the clean-up record follows the file | stricter outcome; no rule question |
| `backend/api/v2/server_setup.py` | the imports of both sides | - |
| `web/src/api/generated.ts`, `src/renderer/services/generated/apiTypes.ts` | generated again | - |

One mistake of the merge, found by its run and fixed in `850449de7`: a copy without a receipt from `copy_file` stopped the live inspection (`'NoneType' object has no attribute 'looks_like'`). The product's `copy_file` always returns one; the stand-in of `test_watch_does_not_offer_even_a_transient_pass` does not. Shown on the development server with and without the guard.

No exit was added to the exits table: the clean-up report counts files and names no verdict. `test_every_way_out_has_a_row` passes.

### Tests whose setup or expectation changed

- `test_copy_retention_2026_12_22.py::test_the_hourly_check_reports_what_it_removed_and_left`, `test_crosscheck_deploy_2026_12_22.py::test_first_sweep_reports_count_and_output_without_filenames` and `::test_registered_input_inside_other_output`: the period is set before the copies are written (ruling 4 on retention). The assertions are unchanged.
- New: `test_a_period_applies_only_to_copies_written_after_it_was_set`; the case `per-verdict` of `test_a_copy_the_server_moved_to_review_still_expires`.
- Strict marks: this branch's own tests carry none, so none was removed, relabelled or left.

### Notes addressed to this branch

| Note | State |
| --- | --- |
| What a notice carries | done by the joined branch (`administrator.md`, `결정 통보`) |
| After a restore or a return, withdrawn access is back | done (`administrator.md`, restore step 4) |
| Line keys of a restored backup are held until a manager resumes them | left for the merge turn: the code is in the server-care branch |
| Photos deleted after an upgrade stay in the kept copy for 14 days | left for the merge turn: the code is in the upgrade-comparison branch |
| Ruling 4, a period applies only to later copies | done for the deletion (section 15). The offer to include earlier copies is left to the branch that has the setting screen; after the confirmation it sets `period.since` to 0 |
| Ruling 5, one way back after an upgrade | left for the merge turn, with the upgrade-comparison branch |
| The backup list names every stored file | test is here; the names of the other branches' files are added when they arrive, the test fails until then |
| Rename method, first sentence | done (`references.md`) |
| Rename method, sentence for watched folders | not applicable here: already in `administrator.md` on the performance branch |
| Update notes (D5, D13, D17, D19, D21, score maps) | left for the merge turn: the behaviour is in other branches, and the repository has no page of update notes yet |
| One current verdict at every exit | nothing to change, see above |
| Hidden first verdict in the manual (C4) | the promise is removed; the wording with name and opinion comes with the join's final head |
| Earlier line passes and the closed line route; a changed notice address | left for the join's final head, as the notes say |

Outside this branch: `backend/upgrade_changes.py` and `backend/api/v2/approval_revision.py` still call the setting `두 사람 확인 비율` and `첫 판정 가리기` (C3, C4). An empty `재검` folder that a withdrawal made inside a per-verdict copy is not removed by the clean-up, so that copy's folder stays, without photos.

### Runs

| Lane | Commit | Result |
| --- | --- | --- |
| `mvg` 51199633925, joined test files 1 to 23 | `850449de7` | 630 passed, 4 failed, 31 expected failures, 15 skipped |
| `mvg` 51222038521, joined test files 24 to 44 | `cb6e65dfb` | 694 passed |
| `mvg` 51212211154, this branch's files and the folder files | `850449de7` | 649 passed, 1 failed, 1 expected failure, 3 skipped |
| `mvg web` 51226324210 | `cb6e65dfb` | passed (51210862220 failed before on one manual link of mine) |
| `mvg team` 51220804598, six specs | `cb6e65dfb` | 19 passed, 2 failed, 1 skipped |
| `mvr`, deployment and retention files with the watch test | `850449de7` | 102 passed |
| `mvr`, three security files of the third review | `850449de7` | 10 passed |
| `mvr`, `test_review_security_third_fx_verdictout_1_2026_12_22.py` | `850449de7` | 1 passed, 1 expected failure |

From the joined head; the backend ones fail at `112d56bf6` itself as well (`mvr`): `test_inspection_carry.py::test_worker_carry_block_and_resolution`, `::test_running_inspection_uses_new_target_on_next_photo`, `::test_review_can_confirm_or_overturn_an_automatic_detection_reject`, `test_crosscheck_resultcounts_2026_12_22.py::test_raise_during_read` (its strict mark is out of date). `web/e2e-team/waiting-pass.spec.ts`, "두 사람 확인을 기다리는 합격은 검사 표에서 재검이고, 두 번째 사람이 동의하면 합격이다", is on the coordinator's list of known failures and was not run at `112d56bf6` by me.

Hosted machine only: `test_crosscheck_allowed_folders_2026_12_20.py::TestInstall::test_tls_and_supplied_pair` passed on the development server at `045d8b7d0`, not repeated since. `web/e2e-team/admin-setup.spec.ts`, "관리자: 요약은 서버의 계정·백업·사전 학습 상태와 같고, 구성원은 승인 정보를 읽기만 한다": the lane marks it as caused by its server running with pretrained files switched off; not repeated on the development server.

Not run: the whole backend suite (coordinator's rule), the integration tests (the join changes nothing under `integrations`), and the browser specs with the stand-in backend. `test_integration_seams_2026_12_22.py` is not on this branch.
