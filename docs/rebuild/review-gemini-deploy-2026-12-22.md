# 설치·업그레이드·백업·복원 독립 정적 검토 보고서 (2026-12-22)
**판정: 조건부 보류 (출하 전 조치 필요 — 치명 2건, 높음 6건, 중간 6건, 낮음 3건, 총 17건)**
백업·복원의 원자적 임시 폴더 준비와 핵심 파일 SHA-256 대조는 견고하나, 업그레이드 중단 시 서비스 영구 정지 및 환경 유실, 문서화된 롤백 절차의 업그레이드 이후 데이터 유실·마운트 경로 실패, 백업 신호 처리 누락과 동일 디스크 용량 고갈, 복원 후 판정 통보·사전 학습 승인·실시간 검사 단절로 인해 관리자가 인지하지 못한 채 데이터가 누락되거나 공장 검사 서버가 멈출 수 있습니다.

---

- **검토 대상 브랜치/기준 커밋**: `JaeHongChoe/rc-deploy-1` (`JaeHongChoe/int-20261221` 기반, 제품 코드 변경 없음)
- **검토 범위**: `deploy/*`, `deploy/offline/*`, `deploy/*.service`, `deploy/*.timer`, `backend/team_restore.py`, `backend/team_server.py`, `backend/team_upgrade_precheck.py`, `backend/webhook_transport.py`, `backend/api/v2/designation.py`, `backend/api/v2/decision_records.py`, `backend/api/v2/carried.py`, `backend/api/v2/inspection.py`, `backend/api/v2/operations_status.py`, `backend/api/v2/inspection_retention.py`, `backend/api/v2/line_keys.py`, `backend/api/v2/inspection_folders.py`, `backend/api/v2/lifecycle.py`, `backend/api/v2/access.py`, `backend/engine/shared_accounts.py`, `backend/engine/training_recipes.py`, `backend/main.py`, 관련 시험 파일 및 매뉴얼(`docs/deploy.md`, `docs/manual/administrator.md`, `docs/manual/references.md`, `docs/rebuild/offline-delivery.md`).
- **검토 방식**: 명령 한 줄씩의 실행 흐름·중단 시점(전원 차단, 디스크 가득 참, 잘못된 인수, 공백·한글 경로, 중복 실행, `root` 실행, 구·신버전 교차)을 기준으로 한 독립 정적 검토. 운영·시연 서버 및 실제 데이터에는 어떤 스크립트도 실행하지 않았습니다.

---

## 1. 심각도 순 발견 사항 및 데이터 유실·손상·서버 중단 경로

아래 요약표는 사진, 이름표, 모델, 판정 기록, 감사 기록, 설정, 계정, 서버 가동 상태를 잃거나 손상시키거나 멈출 수 있는 모든 경로를 심각도 순으로 정리한 것입니다.

| 번호 | 심각도 | 영향 대상 | 핵심 파일:줄 | 관리자 경고 여부 | 문서화된 백업으로 복구 가능 여부 |
| --- | --- | --- | --- | --- | --- |
| F-01 | 치명 | 가동 상태(서버 전면 중단), 실행 환경·설정(CUDA→CPU 강등, 선택 엔진 버전 불일치) | `deploy/upgrade:69-100`, `deploy/install:57-100`, `deploy/install-runtime:91-109`, `backend/webhook_transport.py:141` | 중도 종료 코드만 출력(환경 강등·기동 직후 추락·선택 엔진 불일치 무경고) | 부분 가능(백업 완료 후 데이터만 복구; `.team-*`·`web/dist` 미포함) |
| F-02 | 치명 | 사진, 이름표, 모델, 판정 기록, 감사 기록, 설정, 계정(업그레이드 이후 변경분 전체) | `docs/deploy.md:512-527`, `deploy/restore:8` | 없음(데이터 유실·마운트 실패·실행 순서 오류 미기재) | 불가(문서화된 백업 복원 자체가 업그레이드 이후 기록을 배제함) |
| F-03 | 높음 | 설정(웹훅 주소·서명 암호), 판정 통보 기록(MES 미전송) | `backend/team_restore.py:34,675-698`, `backend/api/v2/decision_records.py:152`, `backend/api/v2/operations_status.py:463` | 복원 콘솔 문구만 출력(`outbox` 공백 시 웹 UI 경고 없음) | 불가(백업마다 삭제되며 미적재 통보는 원장에 남지 않음) |
| F-04 | 높음 | 설정(`activeModelId` 및 자동 합격 상태), 검출·분할 가동 상태 | `docs/deploy.md:616`, `backend/api/v2/designation.py:319-349,1263-1276`, `backend/engine/training_recipes.py:38-40` | 백업·복원 중 무경고(첫 기동 후 409 오류·알림으로만 인지) | 조건부(외부 캐시·승인 재구성 후 다시 복원해야 복구) |
| F-05 | 높음 | 가동 상태(`507 disk_nearly_full`), 단일 디스크 고장 시 원본·백업 전체 | `deploy/backup-scheduled:4,12-32`, `deploy/upgrade:79,88`, `backend/team_server.py:169,205,317,510,552` | 여유 공간 부족 후에만 경고(백업 전 사전 점검 없음) | 별도 디스크·서버로 복사한 사본이 있을 때만 가능 |
| F-06 | 높음 | 가동 상태(`modu-team.service` 영구 중지), 예약 백업 실패 무경고 | `deploy/backup:24`, `deploy/backup-scheduled:4-18`, `deploy/modu-team-backup.service:1-10`, `deploy/install-service:109-121`, `backend/api/v2/operations_status.py:561` | 없음(`backup_failed`·`backup_overdue` 모두 침묵) | 해당 없음(서버 정지·백업 노후화 방치) |
| F-07 | 높음 | 판정 기록(이어받은 판정의 재검 전환 누락, 라인 합격 검증 누락) | `backend/api/v2/inspection.py:520-536`, `backend/api/v2/carried.py:1388-1415` | UI 경고 없음(잠금 오류는 로그 추적만 기록) | 원본 `run.sqlite`·원장은 보존되므로 재기동으로 재색인 가능 |
| F-08 | 높음 | 가동 상태(재부팅 후 미기동, 복원·경로 이동 후 실시간 검사 영구 정지·폴더 승인 초기화) | `deploy/install-service:164-168`, `backend/team_server.py:693`, `backend/team_restore.py:407,426-451`, `backend/api/v2/inspection.py:233-241`, `backend/api/v2/operations_status.py:333-337` | `install-service` 종료 코드 0(`|| true`), 경로 이동 초기화 무경고 | 불가(`linger`·유닛 미포함, 복원 시 매번 초기화) |
| F-09 | 중간 | 계정·비밀 설정(TLS 개인 키·도우미 키·세션 유출), 백업 무결성 | `docs/rebuild/offline-delivery.md:61-66` | 없음 | 원시 `tar`는 무결성 검증 없이 손상·WAL 상태를 그대로 저장 |
| F-10 | 중간 | 설치 무결성·라이선스 정책(`ultralytics` 계열·`opencv-python` 설치, 해시 미고정 Git) | `deploy/install-optional:51-57`, `deploy/install:57,78-81`, `build/ci/requirements-ubuntu-py313-cpu.lock:1085,1887,1894`, `deploy/optional-weights.tsv:1-15` | 없음(내려받기 안내가 `github.com`·`huggingface.co` 누락) | 해당 없음(체크아웃 가상환경) |
| F-11 | 중간 | 가동 상태·백업(`root:root` `0600`/`0700` 소유권 오염으로 `EACCES`) | `deploy/check-prerequisites:28` 대비 `deploy/install`, `deploy/upgrade`, `deploy/backup`, `deploy/backup-scheduled`, `deploy/restore`, `deploy/install-service`, `deploy/install-runtime` | 없음(사후 비루트 서비스 실행 시 실패) | 수동 `chown` 복구 필요 |
| F-12 | 중간 | 감사 기록, 표시 이름, 작업 원장, 도우미 대화 기록, `run.sqlite` 무결성·위변조 검출 | `backend/team_restore.py:459-515,812-829,1223-1307` | `비교하지 않은 항목` 출력(`run.sqlite`의 판정 영향은 미언급) | 외부에 기록한 `archiveSha256` 수동 대조 필요 |
| F-13 | 중간 | 가동 상태(공백 경로 샌드박스 오류, 정규식 메타문자 체크아웃의 유닛 오삭제·잔류) | `deploy/install-service:68-78,141-150`, `deploy/uninstall:32-63` | 실패 전 무경고 | `--purge-data` 미실행 시 `$MV_DATA` 보존 |
| F-14 | 중간 | 판정·계정 정책 무결성(신버전 백업의 구버전 무경고 복원), 오프라인 베어메탈 업그레이드 불가 | `backend/team_restore.py:906,1251`, `deploy/offline/install:1-74`, `deploy/upgrade:20-40,91-92`, `docs/rebuild/offline-delivery.md:54-66` | 없음 | 원본 백업 보존 |
| F-15 | 낮음 | 체크아웃 실행 환경(`.team-*`, `web/node_modules`, `web/dist`, `realesrnet`) | `deploy/install:28`, `deploy/install-optional:1-98`, `deploy/install-runtime:1-204`, `deploy/check-other-installation:43` | 없음 | `$MV_DATA` 프로젝트 데이터 안전, 직렬 재실행으로 복구 |
| F-16 | 낮음 | 관리자 운영 판단(백업 포함 항목·`--stop-service` 보장·업그레이드 장치 예시 불일치) | `docs/deploy.md:378,388,482`, `docs/manual/administrator.md:728` | 오인 유발 문서 | 해당 없음 |
| F-17 | 낮음 | 감사 기록(고정 행 수·기간 상한 초과 시 자동 삭제) | `backend/api/v2/line_keys.py:93,104`, `backend/engine/shared_accounts.py:562,566`, `backend/api/v2/inspection_folders.py:395`, `backend/api/v2/lifecycle.py:222-227`, `backend/api/v2/access.py:324` | 없음 | 절삭 이전 백업을 7일 회전 밖에 보관한 경우만 가능 |

### `[F-01 | 치명]` 업그레이드(`deploy/upgrade`) 중단 시 서비스 영구 정지, 반쯤 이관된 환경 방치 및 서비스 환경 파일 미반영
- **관리자 경험**: 업그레이드 도중 네트워크 단절, 디스크 부족, 사진 1건 손상, 터미널 입력 취소, 또는 구형 SQLite 테이블 누락이 발생하면 스크립트가 비정상 종료하고 공장 검사 서버는 `inactive` 상태로 계속 멈춰 있습니다. 반대로 `deploy/upgrade`를 GPU·선택 엔진 환경 변수 없이 실행하면 오류가 나지 않는데도 `.team-engine`이 CPU PyTorch로 조용히 강등되고, 기존 선택 엔진(`.team-anomaly`, `.team-rfdetr-obb`, `.team-ocr-train`, `.team-enhancement`)은 구버전으로 남아 신버전 코드와 섞여 동작합니다.
- **근거 및 단계별 경로**:
  1. `deploy/upgrade:69-74`: `"$controller" stop`으로 서비스를 중지한 뒤 두 번째 `precheck` 실패 시에만 `"$controller" start`를 호출합니다.
  2. `deploy/upgrade:76-77`: `trap 'rm -rf -- "$stage"' EXIT`는 임시 백업 폴더만 지우며 서비스 재기동이나 `HEAD` 복구를 수행하지 않습니다. 따라서 업그레이드 전 백업(`:79-88`, 예: `ENOSPC` 또는 `OriginalIntegrityError`), `git checkout --detach "$next"`(`:91`), `MV_DATA="$data" deploy/install`(`:92`), `team_restore migrate`(`:93-95`), `webhook_transport`(`:96-98`) 중 어디서든 실패하면 `set -e`로 중단되어 서비스가 꺼진 채 남습니다.
  3. `deploy/install:64-72`: 대화형 터미널에서 `MV_YES=1` 없이 `deploy/upgrade`를 실행하고 `.installed-options`가 없거나 달라진 경우, **서비스가 중지된 상태에서** `read -r -p` 대기 상태에 걸립니다. 운영자가 `n`을 입력하거나 SSH가 끊어지면 새 커밋 체크아웃과 구형 가상환경, 정지된 서비스가 그대로 방치됩니다.
  4. `deploy/upgrade:44-49`, `deploy/install:6-19`: 어느 스크립트도 `$HOME/.config/modu-team/env`를 읽지 않습니다. 특히 `docs/deploy.md:482`의 복사·붙여넣기 예시가 `export MV_DEVICE=cpu`로 되어 있어 그대로 실행하면 `deploy/install:87-91`이 `.team-engine`을 CPU용(`deploy/engine-cpu.txt`)으로 덮어씁니다. 기존 선택 엔진 가상환경은 삭제되지 않으므로 `deploy/run:20-41`이 구버전 가상환경 경로를 계속 내보내 버전 불일치가 발생합니다. 또한 `precheck`(`deploy/upgrade:62-66`, `backend/team_upgrade_precheck.py:317,343`)는 사용자 지정 `PRETRAINED_WEIGHTS_CACHE_DIR`을 모른 채 종료 코드 `3`으로 운영 모델 지정 해제를 오판할 수 있으며, `webhook_transport`(`deploy/upgrade:96-98`)도 `MODU_WEBHOOK_ALLOWLIST`를 모른 채 사내 MES 수신처를 거부 대상으로 출력합니다.
  5. `deploy/install-runtime:91-94,106-109`, `deploy/install:100`: 교체 패키지를 받기 **전에** `onnxruntime*`를 제거(`uninstall`)하고, `npm ci && npm run build`는 빌드 전에 `web/node_modules`와 `web/dist`를 덮어씁니다. 여기서 네트워크 오류나 디스크 고갈이 나면 `backend/team_server.py:634`(`StaticFiles(directory=dist / 'assets')`) 기동 자체가 실패해 수동 재기동도 불가능합니다.
  6. `backend/webhook_transport.py:141`: `list_refused()`가 모든 `projects/*/v2/line-decisions.sqlite`에 대해 `hook` 테이블 존재 확인이나 `sqlite3.Error` 처리 없이 `select url from hook`을 실행합니다. 구형 또는 손상된 파일 하나가 있으면 `deploy/upgrade:97`에서 `"$controller" start`(`:99`) 직전에 업그레이드가 중단됩니다.
  7. `deploy/upgrade:99-100`, `deploy/modu-team.service:6`: 서비스 유닛이 `Type=simple`이므로 `systemctl --user start`는 Uvicorn이 포트를 열기 전에 즉시 `0`을 반환합니다. `deploy/upgrade`는 `/health` 확인 없이 `"Team service started at $next."`를 출력하고 종료하므로, 직후 기동이 추락해도 업그레이드 성공으로 보입니다.
- **백업 복구**: 백업(`:79-88`)이 완료된 뒤에 실패했다면 `$MV_DATA` 백업은 남아 있지만, 깨진 `.team-*`·`web/dist`·`web/node_modules`는 백업 대상 밖이므로 백업만으로 복구되지 않습니다.

### `[F-02 | 치명]` 문서화된 업그레이드 롤백 절차(`docs/deploy.md:512-527`)의 데이터 유실·마운트 실패·순서 오류
- **관리자 경험**: 업그레이드 후 문제가 생겨 매뉴얼의 되돌리기 명령을 그대로 붙여 넣으면, (1) 업그레이드 이후 새로 수집·수정·판정한 모든 데이터가 운영 서버에서 사라지고(웹훅·도우미 키·폴더 승인까지 초기화), (2) `$MV_DATA`가 별도 디스크 마운트 지점이면 `mv`가 실패해 중단되며, (3) `deploy/install` 실패 직후라면 `.team-backend`가 깨져 있어 `$MV_DATA`를 옆으로 옮긴 직후 `deploy/restore`가 실패합니다.
- **근거**: `docs/deploy.md:512-527`은 `mv -- "$MV_DATA" "$saved"` → `deploy/restore "$saved/backups/$MV_BACKUP_NAME"` → `git checkout --detach "$MV_PREVIOUS"` → `deploy/install` → `deploy/teamctl start` 순서를 안내합니다.
  - **업그레이드 이후 데이터 전면 유실**: 이전 백업을 복원하므로 업그레이드 시점부터 롤백 시점 사이의 사진, 이름표, 모델, 판정 기록, 감사 기록, 계정·설정 변경분이 모두 `$saved` 안에 갇히며 병합 도구가 없습니다. 매뉴얼은 "따로 대조하십시오"라고만 적고 백업으로 인한 웹훅·비밀 키 소실은 경고하지 않습니다.
  - **전용 마운트 지점 실패**: `/srv/vision/team`이 별도 파티션·RAID 마운트 지점이면 `mv`가 `Device or resource busy`로 실패하거나 루트(`/`) 파일시스템으로 전체 복사를 시도해 OS 파티션을 채웁니다.
  - **명령 순서 오류**: `deploy/restore:8`은 `.team-backend/bin/python`을 호출합니다. `deploy/install` 도중 실패한 상태에서 롤백하면 `git checkout "$MV_PREVIOUS" && deploy/install`이 실행되기 **전에** `deploy/restore`를 먼저 호출하므로 `$MV_DATA`를 이미 이동시킨 뒤 실패합니다.
- **백업 복구**: 불가. 문서화된 백업 자체가 이전 시점 스냅샷이므로 롤백 이후 사라진 신규 기록은 `$saved`를 수동 추출해 대조해야만 찾을 수 있습니다.

### `[F-03 | 높음]` 백업 시 웹훅 주소와 서명 암호 동시 삭제로 인한 복원 후 판정 통보 영구 누락
- **관리자 경험**: 복원 직후 서비스를 재기동하면 `outbox`에 대기 건이 없을 경우 운영 현황 화면에 웹훅 차단 경고가 표시되지 않습니다. 관리자가 프로젝트마다 웹훅 주소를 다시 입력하고 새 서명 암호를 MES 수신기에 반영하기 전까지 발생한 모든 라인·실시간 검사 판정 통보가 `outbox`에조차 들어가지 않고 사라집니다.
- **근거**:
  - `backend/team_restore.py:34,675-698`: `_scrubbed_copy`가 모든 `line-decisions.sqlite`에서 `delete from hook`과 `delete from hook_actor`를 실행해 서명 암호뿐 아니라 **수신 URL까지** 지웁니다.
  - `backend/api/v2/decision_records.py:152,174,1033`: `insert into mes.outbox(body) select ? where exists(select 1 from mes.hook)` 조건 때문에 `hook` 행이 없는 동안 새 판정·알림 통보는 원장에 적재되지 않습니다.
  - `backend/api/v2/operations_status.py:463`: `result["webhookBlocked"] = bool(result["failedAlerts"] or result["heldAlerts"])`이므로 백업 시점에 대기·실패 건이 0건이었다면 복원 후에도 웹 UI가 경고를 띄우지 않습니다.
- **백업 복구**: 불가. 모든 정상 백업에서 `hook`이 삭제되며, 재설정 전에 미적재된 판정 통보는 복원할 수 없습니다.

### `[F-04 | 높음]` 외부 `PRETRAINED_WEIGHTS_CACHE_DIR` 사용 서버 복원 시 검출·분할 운영 모델 자동 지정 해제
- **관리자 경험**: 백업과 복원은 아무 오류나 경고 없이 성공하지만, 복원된 새 서버를 처음 기동하는 순간 검출·분할 프로젝트의 운영 모델 지정이 해제되어(`activeModelId = None`) 라인 판정이 `409 model_not_designated`로 거부되고 실시간 검사가 멈춥니다.
- **근거**:
  - `docs/deploy.md:616`: `PRETRAINED_WEIGHTS_CACHE_DIR`을 `$MV_DATA` 밖으로 두는 구성을 허용합니다.
  - `backend/team_restore.py:871-944`: 데이터 폴더 밖 경로와 `$HOME/.config/modu-team/env`는 백업하지 않으며 경고하지 않습니다.
  - `backend/engine/training_recipes.py:38-40`, `backend/api/v2/designation.py:319-349,1263-1276`: 첫 기동 시 `designation.migrate_all`이 `--ack-pretrained-removal` 같은 확인 절차 없이 `undesignate_unapproved(project)`를 호출합니다. 기본 경로 `$MV_DATA/state/getitune-weights`에 `<sha256>.approval.json`이 없으면 `catalog.sqlite`의 `activeModelId`를 `None`으로 바꾸고 자동 합격 예외를 지우며 `designationRemoval`을 기록합니다.
- **백업 복구**: 조건부 가능. 외부 `PRETRAINED_WEIGHTS_CACHE_DIR`과 승인 파일을 먼저 복원·등록한 뒤 백업을 다시 복원하면 지정 상태가 유지됩니다. 이미 첫 기동이 끝난 폴더는 프로젝트별로 운영 모델을 다시 지정해야 합니다.

### `[F-05 | 높음]` 예약 백업·업그레이드 백업의 동일 디스크 적치로 인한 디스크 고갈(`507`) 및 동시 소실 위험
- **관리자 경험**: 운영이 길어지면 `$MV_DATA`와 같은 디스크에 예약 백업 7개와 회전되지 않는 업그레이드 백업이 누적됩니다. 8번째 예약 백업을 쓰는 순간 디스크가 가득 차 백업이 실패할 뿐 아니라 운영 서버까지 `507 disk_nearly_full` 상태로 사진 가져오기·학습·검사·로그인을 전면 거부하며, 디스크 고장 시 원본과 백업을 한꺼번에 잃습니다.
- **근거**:
  - `deploy/backup-scheduled:4,12-32`: 새 백업(`.tar.gz`)을 `$MV_DATA/backups/scheduled/`에 완성한 **뒤에야** 오래된 파일을 지우므로 최대 `원본 1 + 백업 (keep+1)`배(기본 9배 근접) 공간이 같은 디스크에 필요합니다. 또한 `:26`의 정규식은 예약 타임스탬프 이름만 지우므로 `deploy/upgrade:79,88`이 `$data/backups/`에 남기는 업그레이드 백업은 영구 누적됩니다.
  - `backend/team_server.py:169,205,317,510,552`: 저장 공간 부족 시 계정·로그인(`SQLITE_FULL`)까지 `507`을 반환합니다. 사전 여유 공간 검사는 없습니다.
- **백업 복구**: 관리자가 별도 매체·서버로 복사해 둔 사본(`docs/deploy.md:394`)이 있는 경우에만 가능합니다.

### `[F-06 | 높음]` `deploy/backup --stop-service`와 `deploy/backup-scheduled`의 신호 처리 결함 및 백업 지연 경고 기본 비활성
- **관리자 경험**: 수동 `deploy/backup --stop-service` 중 `Ctrl+C`(`SIGINT`)를 누르거나 예약 백업이 OOM·`SIGKILL`로 종료되면 공장 검사 서버가 다시 켜지지 않고 정지 상태로 남습니다. 또한 예약 백업이 `SIGTERM`/`SIGINT`/`SIGKILL` 또는 초기 인자·디렉터리 오류로 실패하면 `last-scheduled-failure` 파일이 갱신되지 않으며, 백업 완료 기한 검사도 기본값이 `0`(비활성)이므로 관리자는 며칠씩 백업이 멈춰 있어도 어떤 알림도 받지 못합니다.
- **근거**:
  - `deploy/backup:24`: `trap 'deploy/teamctl start || exit 1' EXIT`만 등록해 `INT`/`TERM`/`HUP` 신호를 잡지 않습니다. `deploy/modu-team-backup.service:1-10`에는 `ExecStopPost=` 서비스 재기동 보장이 없어 강제 종료 시 `modu-team.service`가 꺼진 채 남습니다. `docs/deploy.md:388`의 "원래 실행 중이던 서비스는 작업이 실패해도 재시작을 시도합니다"라는 안내와 불일치합니다.
  - `deploy/backup-scheduled:4-18`: `trap 'touch -- "$failure"' ERR`는 `ERR` 트랩이 설치된 `:15` 이전 오류(`:4-13`)와 `SIGTERM`/`SIGINT`/`SIGHUP`/`SIGKILL`에서 실행되지 않습니다.
  - `deploy/install-service:109-121`, `backend/api/v2/operations_status.py:561`: 환경 파일 생성 시 `MODU_BACKUP_MAX_AGE_SECONDS`를 적지 않으며 기본값이 `0`(기한 검사 끔)이므로 `backup_overdue` 알림이 기본으로 꺼져 있습니다.
- **백업 복구**: 해당 없음(실패를 알지 못한 채 오래된 백업과 정지된 서비스가 방치됩니다).

### `[F-07 | 높음]` 첫 기동 파생 판정 재구축(`carried.rebuild`)의 라인 전용 프로젝트 누락 및 일시 잠긴 `run.sqlite`의 불합격 근거 삭제
- **관리자 경험**: 업그레이드·복원 후 첫 기동에서 (1) 폴더 검사를 한 번도 쓰지 않은 라인 API 전용 프로젝트는 라인 합격 검증·이어받은 판정 정합성 검사를 아예 건너뛰며, (2) 다른 검사 영수증(`run.sqlite`) 하나가 일시 잠금이나 I/O 오류로 읽히지 않으면 그 안의 사람 불합격(`NG`) 기록이 색인에서 삭제되어 동일 픽셀의 다른 이어받은 합격(`OK`) 판정이 `재검`으로 돌아가지 않고 합격으로 남을 수 있습니다.
- **근거**:
  - `backend/api/v2/inspection.py:520-523`: `v2/inspections` 폴더가 없는 프로젝트는 `recover_watches` 루프에서 `continue`로 건너뛰어 `carried.start_check(project)`가 호출되지 않습니다.
  - `backend/api/v2/carried.py:1395-1415`: `_reread`가 예외를 내면 `:1399`에서 `gone.add(root.name)`을 수행하고, `_recheck`가 `:1413-1414`에서 해당 `run`의 `mes.photo_decisions`와 `mes.photo_disputes` 행을 삭제합니다.
- **백업 복구**: 원본 `run.sqlite`와 원장은 백업에 남아 있으므로 원인 해소 후 서버를 재기동해 재색인하면 바로잡힙니다. 다만 그사이 출하된 실물 부품은 자동으로 회수할 수 없습니다.

### `[F-08 | 높음]` 부팅 자동 시작 실패 무시(`check-boot || true`)와 복원·데이터 경로 이동 시 실시간 검사 영구 정지·폴더 승인 초기화
- **관리자 경험**: (1) 새 서버에서 시스템 관리자가 `loginctl enable-linger`를 켜지 않은 채 `deploy/install-service`를 실행해도 종료 코드 `0`으로 끝나지만, 첫 재부팅이나 정전 복구 뒤 서버와 예약 백업이 전혀 올라오지 않습니다. (2) 백업 복원 때뿐 아니라 `$MV_DATA` 폴더를 다른 경로로 옮긴 뒤 서버를 시작하기만 해도 모든 `실시간 검사`가 재개 불가(`canResume=False`) 상태로 영구 정지되고, UI에서 승인한 서버 폴더 루트가 모두 `승인 대기`로 잠겨 비밀번호로 다시 승인해야 합니다.
- **근거**:
  - `deploy/install-service:164-168`: `deploy/teamctl check-boot || true`로 종료 코드 `1`을 삼킵니다.
  - `backend/team_server.py:693`: 데이터 경로 변경 감지 시 `migrate(data, previous, restore=True)`를 호출해 일반 경로 이동에도 복원 초기화 경로를 태웁니다.
  - `backend/team_restore.py:407,426-451`: `roots.pending=1` 설정, `leases` 삭제, 활성 작업(`실시간 검사` 포함)을 `interrupted`로 전환합니다.
  - `backend/api/v2/inspection.py:233-241`: `launch()`는 `state not in ("accepted", "running", "stopping")`이면 즉시 반환하므로 `interrupted` 감시는 다시 시작되지 않습니다.
  - `backend/api/v2/operations_status.py:333-337`: `watch_state = "stopped"`, `canResume=bool(error)`로 반환되어 오류가 없는 `interrupted` 감시는 화면에서 재개 버튼조차 활성화되지 않습니다.
- **백업 복구**: 불가(`linger`와 유닛 파일은 백업 밖이며, 복원 동작 자체가 매번 초기화를 수행합니다).

### `[F-09 | 중간]` 오프라인 컨테이너 백업·복원 매뉴얼의 원시 `tar` 절차로 인한 비밀·세션 유출 및 검증 우회
- **관리자 경험**: 컨테이너 매뉴얼대로 `tar -C /data -cf - .`로 백업하면 `deploy/backup`의 비밀 정보 제거(TLS 개인 키, 도우미 키, 개인 구독 토큰, 웹훅 서명 암호, 활성 세션 해시)와 사진·모델·판정 SHA-256 검증, `backups/` 제외, 복원 시 `carry_runs`·세션·작업 정리가 모두 생략됩니다.
- **근거**: `docs/rebuild/offline-delivery.md:61-66` 대 `backend/team_restore.py:30-49,555-587,675-769,812-829,1223-1307`.
- **백업 복구**: 원시 `tar`는 손상 여부나 SQLite 일관성 문제를 복원 시점에 검출하지 못합니다.

### `[F-10 | 중간]` 온라인 화질 개선 설치(`MV_ENABLE_ENHANCEMENT=1`) 시 금지 패키지(`ultralytics` 계열) 설치 및 해시 미고정 Git 내려받기
- **관리자 경험**: 온라인 설치 시 화질 개선 옵션을 켜면 라이선스 정책상 제외해야 할 `ultralytics==8.4.41`, `ultralytics-thop==2.2.2`, `opencv-python==4.12.0.88`이 `.team-enhancement`에 함께 설치되며, 해시 확인과 `--no-deps` 없이 GitHub 커밋에서 `kornia`를 직접 내려받아 설치합니다. 또한 설치 안내 문구는 `github.com`과 `huggingface.co` 접속 사실을 알리지 않습니다.
- **근거**: `deploy/install-optional:51-57`에는 `deploy/install:78-81` 및 `deploy/install-optional:39-41`의 `awk` 필터가 빠져 있습니다. `build/ci/requirements-ubuntu-py313-cpu.lock:1085,1887,1894`에 `opencv-python`, `ultralytics`, `ultralytics-thop`이 들어 있으며, `deploy/install:57`은 PyPI·`download.pytorch.org`·npm만 안내하고 `deploy/optional-weights.tsv:1-15`의 `huggingface.co`와 `install-optional:56`의 `github.com`을 누락합니다.
- **백업 복구**: 해당 없음(체크아웃 가상환경 오염).

### `[F-11 | 중간]` `root`(`sudo`) 실행 차단 부재로 인한 소유권 오염
- **관리자 경험**: 관리자가 습관적으로 `sudo deploy/backup`, `sudo deploy/restore`, `sudo deploy/install`, `sudo deploy/upgrade`를 실행하면 `umask 077`과 함께 `root:root` `0600`/`0700` 파일·폴더가 생성되어, 이후 일반 서비스 계정으로 도는 `modu-team.service`와 `modu-team-backup.service`가 `EACCES`로 실패합니다.
- **근거**: `id -u == 0` 차단은 `deploy/check-prerequisites:28`에만 있으며, `deploy/install`, `deploy/upgrade`, `deploy/backup`, `deploy/backup-scheduled`, `deploy/restore`, `deploy/install-service`, `deploy/install-runtime`에는 없습니다.
- **백업 복구**: `chown`으로 소유권을 수동 복구해야 합니다.

### `[F-12 | 중간]` 백업 아카이브 서명·외부 해시 대조 부재 및 `run.sqlite`·감사 기록 미검증
- **관리자 경험**: `deploy/restore`는 외부 기대 SHA-256 인수를 받지 않고 아카이브 내부의 `.team-backup.json`만 신뢰하므로, 아카이브를 수정할 수 있는 공격자는 기준 파일도 함께 바꿀 수 있습니다. 정상 백업에서도 감사 기록, 표시 이름, 작업 원장, 도우미 대화 기록, 그리고 첫 기동 시 `carried.rebuild`가 판정 유지·철회에 사용하는 `projects/*/v2/inspections/*/run.sqlite`가 SHA-256 검증 대상에 빠져 있습니다.
- **근거**: `backend/team_restore.py:459-515,812-829,1223-1307`, `docs/manual/administrator.md:728`. 단일 사용자용 `backend/engine/data_restore_job.py:98-106`은 `expected_archive_sha256`을 강제하는 반면 팀 CLI 복원은 그렇지 않습니다. `team_restore.py:1301`의 `비교하지 않은 항목` 안내도 `run.sqlite`의 판정 영향은 설명하지 않습니다.
- **백업 복구**: 관리자가 별도 보관한 `archiveSha256`과 `last-restore.json`을 수동 대조해야 합니다.

### `[F-13 | 중간]` 공백 또는 정규식 메타문자 경로에서 `deploy/install-service` 및 `deploy/uninstall` 오동작
- **관리자 경험**: 한글 UTF-8 경로는 정상 처리되지만, `MODU_INSPECTION_ROOTS` 경로 안에 공백이 있으면 `ReadWritePaths=`가 잘못된 따옴표 위치로 기록되고, `$HOME`/`$XDG_CONFIG_HOME`에 공백이 있으면 `EnvironmentFile=`이 따옴표 없이 기록되어 서비스가 실패합니다. 체크아웃 경로에 `[1]` 같은 정규식 메타문자가 있으면 `deploy/uninstall`이 유닛을 인식하지 못해 삭제하지 못하고, 경로가 다른 체크아웃의 `ReadWritePaths=` 접두어와 같으면 다른 설치의 서비스를 중지·삭제합니다.
- **근거**: `deploy/install-service:61`은 앞뒤 공백만 차단하고 내부 공백은 허용합니다. `deploy/install-service:68-78`은 `word "-$allowed"`로 `"-/경로 공백"`을 생성해 systemd의 `-` 접두 구문을 깨뜨리며, `:141-150`은 `EnvironmentFile=$config/env`를 따옴표 없이 씁니다. `deploy/uninstall:34`는 `grep -Fq` 대신 정규식 `grep -q -- "$root/" "$units/$1"`을 유닛 파일 전체에 적용합니다.
- **백업 복구**: `--purge-data`를 확인 입력하지 않는 한 `$MV_DATA`는 유지됩니다.

### `[F-14 | 중간]` 매니페스트 `version=1` 고정으로 인한 신→구버전 무경고 복원 및 오프라인 베어메탈 업그레이드 경로 부재
- **관리자 경험**: 백업 매니페스트 `version`이 릴리스마다 `1`로 고정되어 있어 상위 버전 백업을 하위 버전 서버에 복원해도 아무 경고 없이 통과하며, 신버전이 추가한 계정 제한(`sso_accounts.password_login=0`)·판정 추적 테이블(`line_copies`)·강화된 정책 필드가 구버전 코드에서 무시될 수 있습니다. 또한 인터넷 없는 베어메탈 오프라인 설치본은 `.git`과 온라인 레지스트리가 없어 `deploy/upgrade`를 쓸 수 없으며 `docs/rebuild/offline-delivery.md`에는 컨테이너 업그레이드 절차만 있습니다.
- **근거**: `backend/team_restore.py:906,1251`, `deploy/offline/install:1-74`, `deploy/upgrade:20-40,91-92`, `docs/rebuild/offline-delivery.md:54-66`.
- **백업 복구**: 원본 백업 파일 자체는 유지됩니다.

### `[F-15 | 낮음]` 설치 스크립트 동시 실행 잠금(`flock`) 부재
- **관리자 경험**: `deploy/install`, `deploy/install-optional`, `deploy/install-runtime`을 실수로 두 번 동시에 실행하면 상호 배제 잠금이 없어 `.team-*`, `web/node_modules`, `web/dist`, `$MV_DATA/weights/realesrnet`이 동시에 덮어쓰여 손상됩니다.
- **근거**: `deploy/install:28`, `deploy/check-other-installation:43`은 `/proc/net/unix`의 실행 중 서버 소켓만 검사하며, 설치 프로세스 간 `flock`이 없습니다.
- **백업 복구**: `$MV_DATA` 프로젝트 데이터는 영향받지 않으며 직렬 재실행으로 복구됩니다.

### `[F-16 | 낮음]` 매뉴얼과 코드 간 백업 내용·신호 보장·업그레이드 명령 불일치
- **관리자 경험**: 관리자가 `docs/deploy.md`만 보고 판단하면 (1) 새 백업에 TLS 키·도우미 키가 포함될 수 있다고 오해하고, (2) `--stop-service`가 어떤 실패에서도 서비스를 재기동한다고 과신하며, (3) `export MV_DEVICE=cpu` 예시를 그대로 복사해 GPU 설치를 CPU로 강등시킬 위험이 있습니다. 반대로 `docs/manual/administrator.md:728`은 웹훅 URL과 서명 암호 제외 및 서명 부재를 정확히 적었지만, `.tar.gz` 안에 `accounts.sqlite`의 `sessions`·`sso_pending` 행이 남아 복원 시점에야 삭제된다는 점과 `state/runtime-install.json`은 담기지만 `.team-*` 실행 환경은 담기지 않는다는 점은 적지 않습니다.
- **근거**: `docs/deploy.md:378,388,482`, `docs/manual/administrator.md:728`, `backend/team_restore.py:569-584`.
- **백업 복구**: 해당 없음.

### `[F-17 | 낮음]` 감사 기록 테이블 고정 상한 자동 절삭
- **관리자 경험**: 운영 기간이 길어지거나 요청이 많아지면 별도 경고 없이 오래된 감사 기록이 자동 삭제됩니다.
- **근거**: `line-keys.sqlite` `audit`(90일 / 10만 건, `backend/api/v2/line_keys.py:93,104`), `accounts.sqlite` `audit`·`permission_audit`(10만 건, `backend/engine/shared_accounts.py:562,566`), `inspection-folders.sqlite` `audit`(10만 건, `backend/api/v2/inspection_folders.py:395`), `catalog.sqlite` `artifactAudit` 및 접근 감사(1만 건, `backend/api/v2/lifecycle.py:222-227`, `backend/api/v2/access.py:324`).
- **백업 복구**: 절삭 이전에 촬영해 7일 회전 밖에 따로 보관한 백업에서만 이전 행을 확인할 수 있습니다.

---

## 2. 백업이 실제로 담는 것과 제외·초기화하는 것 (코드 대 매뉴얼 대조표)

### 이전 검토에서 지적된 3가지 항목 확인 결과
1. **TLS 개인 키**: **백업에 없음(확인 완료).** `backend/team_restore.py:629-663,759-766`이 `projects/`·`weights/` 밖의 비-SQLite 파일에서 PEM 개인 키 블록 시작·종료 표시(JSON 이스케이프 줄바꿈 포함)를 검사해 제외합니다. 단, `$MV_DATA/tls/server.crt`는 개인 키가 아니므로 백업에 **포함**되며, `--cert`/`--key`가 `$MV_DATA` 밖에 있으면 둘 다 미포함입니다. `docs/manual/administrator.md:728`은 제외 사실을 정확히 적었으나 `docs/deploy.md:378`은 "TLS 키, 비공개 가중치나 도우미 키를 포함할 수 있으므로"라고 남아 있어 오해를 부릅니다.
2. **도우미 키**: **백업에 없음(확인 완료).** `backend/team_restore.py:31-33,675-698`이 `assistant/assistant.sqlite`의 `settings.secret=NULL`, `delete from local_secret`을 `PRAGMA secure_delete=on` 및 `VACUUM INTO`로 정리해 아카이브에 넣습니다. `assistant/assistant-subscriptions`의 개인 구독 갱신 토큰도 `:725-728`에서 제외되고 복원 시 `:555-566`에서 삭제됩니다. `MODU_ASSISTANT_OPENAI_API_KEY` 환경 변수도 `$MV_DATA` 밖입니다. 다만 `local_url`, `local_model`, `local_ca`, 대화 이력, 업로드 파일은 **포함**됩니다.
3. **메일 비밀번호**: **백업에 없음(확인 완료).** `MODU_SMTP_PASSWORD_FILE`은 `$MV_DATA` 안에 두더라도 `SECRET_FILE_ENV`(`backend/team_restore.py:30,742-745`)에 의해 제외됩니다. 같은 방식으로 `MODU_OIDC_CLIENT_SECRET_FILE`도 제외되며 환경 파일의 `MODU_SMTP_*`·`MODU_OIDC_*` 값도 백업 밖입니다. 다만 수신자 주소가 담긴 `line-decisions.sqlite`의 `mail_route`, `mail_outbox`, `mail_failed` 테이블은 **포함**됩니다.

### 전체 항목 대조표

| 항목 / 경로 | 실제 `deploy/backup` 아카이브 내용 (코드 근거) | `deploy/restore` 직후 상태 | 매뉴얼 기재 (`docs/deploy.md`, `administrator.md`, `offline-delivery.md`) | 복원 서버에서의 조용한 영향 |
| --- | --- | --- | --- | --- |
| 프로젝트 원본 사진·주석·이름표·분할·버전(`projects/*`, `splits/`, `flows/`, `thumbs/`) | 포함(`team_restore.py:699-769`), 사진 목록·원본 SHA-256 기록 | 경로 재결합 후 SHA-256 검증 | 포함(`deploy.md:378`, `administrator.md:728`) | 정상 유지 |
| 학습 모델(`projects/*/models/*`) | 포함, 전체 파일 SHA-256 기록 | SHA-256 검증 후 경로 재결합 | 포함 | 정상 유지 |
| 설치 선택 가중치(`$MV_DATA/weights/*`) | 포함(`weights()`, SHA-256 기록) | SHA-256 검증 | 포함(`administrator.md:728`) | 단, `.team-*` 실행 환경이 없으면 가중치만 남고 실행 불가 |
| 검출·분할 사전 학습 캐시·승인 파일 | 기본 `$MV_DATA/state/getitune-weights`면 포함; 외부 `PRETRAINED_WEIGHTS_CACHE_DIR`이면 **미포함** | 외부 경로 미복원 | 외부 가중치 별도 보관 안내(`administrator.md:728`) | 외부 경로 미복원 시 첫 기동에서 운영 모델 자동 지정 해제(`F-04`) |
| 결정 기록 원장(`projects/*/v2/line-decisions.sqlite`) | `hook`·`hook_actor` **삭제된** 정리본 포함(`team_restore.py:34,675-698`); `outbox`·`failed_alerts`·`mail_route`·`mail_outbox`·`mail_failed` 포함 | 정리본 SHA-256 검증 후 `carry_runs` 삭제(`:587-600`) | 주소·서명 암호 제외(`administrator.md:728`) | `outbox` 공백 시 UI 경고 없이 신규 웹훅 통보 누락(`F-03`) |
| 개별 검사 영수증(`projects/*/v2/inspections/*/run.sqlite`) | 포함(단, SHA-256 검증 목록에 없음) | 경로 재결합, 첫 기동 시 `carried.rebuild`가 재판독 | 프로젝트 검사 포함(`deploy.md:378`) | 손상·변조 시에도 복원 통과 가능(`F-12`) |
| 라인 키(`projects/*/v2/line-keys.sqlite`) | 포함(해시·감사 기록; 평문 키는 애초에 미저장) | 유지 | 별도 세부 미기재 | 기존 라인 키 그대로 동작 |
| 계정·권한(`accounts/accounts.sqlite`) | 계정·비밀번호 해시·역할·SSO 연결 포함; **`sessions`·`oidc_pending`·`sso_pending`·`login_failures`·`failures`도 `.tar.gz` 안에 포함** | `account_summary` SHA-256 검증 후 세션·진행 중 로그인·실패 기록 삭제(`:569-584`) | 계정·세션 포함(`deploy.md:378`, `administrator.md:728`) | 아카이브 유출 시 복원 전까지 `sso_pending` nonce/verifier 등 잔존; 복원 후 전원 재로그인 필요 |
| 최초 관리자 비밀번호 파일(`admin-password`) | 제외(`SKIP`, `:46`) | 없음 | 제외(`administrator.md:728`) | 정상 |
| TLS 인증서·개인 키(`tls/server.crt`, `tls/server.key`) | `$MV_DATA` 내부 `server.crt`는 포함, **`server.key`(PEM 개인 키)는 제외**(`:629-663,759-766`) | `server.key` 없음(`재설정 필요` 출력) | `administrator.md:728` 제외 / `deploy.md:378` 포함 가능 오기 | 키를 되돌려 놓지 않으면 서비스 기동 실패 |
| 도우미 DB·개인 구독(`assistant/`) | 대화 이력·업로드·`local_url`/`local_model`/`local_ca` 포함; `settings.secret`·`local_secret`·`assistant-subscriptions/` **제외** | 구형 백업의 `assistant-subscriptions/`도 삭제(`:555-566`) | 제외(`administrator.md:728`) | 키·개인 구독 재연결 전까지 외부·사내 LLM 호출 불가 |
| 비밀 폴더·비밀 파일(`secrets/`, `MODU_SMTP_PASSWORD_FILE`, `MODU_OIDC_CLIENT_SECRET_FILE`) | 제외(`:30,718,742-745`) | 없음 | 제외(`administrator.md:728`) | 메일 알림·OIDC 로그인 비활성/오류 |
| 서버 폴더 등록(`inspection-folders.sqlite`) | 폴더 정의·감사 포함 | 모든 `roots.pending=1` 설정(`:407`) | `승인 대기` 안내(`deploy.md:458`) | 비밀번호 재승인 전 폴더 검사·감시·가져오기 차단 |
| 작업 원장·장치 예약(`state/jobs/ledger.sqlite3`, `state/local_jobs/*`, `state/resource_leases.sqlite3`) | 포함(단, SHA-256 검증 목록에 없음) | 진행 중 작업 `interrupted`/`failed`, `leases` 전체 삭제(`:426-451`) | 작업 중단·예약 해제 안내(`deploy.md:455-456`) | `실시간 검사`가 `canResume=False`로 영구 중지(`F-08`) |
| 가속 런타임 기록(`state/runtime-install.json`) | **포함** | 그대로 복원 | 미기재 | 새 서버에 TensorRT·OpenVINO·GPU 미설치여도 기록만 남음 |
| 이전 백업·상태(`backups/`, `tmp/`) | 제외(`SKIP`, `:46`) | `last-restore.json`만 생성 | 제외(`administrator.md:728`) | 복원 서버에서 이전 백업 이력·실패 마커 초기화 |
| 체크아웃 실행 환경(`.team-anomaly`, `.team-rfdetr-obb`, `.team-ocr-train`, `.team-enhancement`, TensorRT/OpenVINO, SmartLabel) | **미포함**(`$MV_DATA` 외부) | 새 서버 설치 상태에 의존 | 같은 버전 환경 준비 언급(`deploy.md:446`), 선택 옵션 누락 | 선택 엔진·가속 환경이 조용히 비활성화되거나 CPU로 강등 |
| 서비스 환경 파일(`$HOME/.config/modu-team/env`), systemd 유닛, `linger`, 사용자 CA 인증서, 외부 입출력 폴더, `journald` 로그 | **미포함**(`$MV_DATA` 외부) | 새 서버에서 수동 재작성 필요 | 별도 백업 대상(`deploy.md:378`, `administrator.md:728`) | `MV_TIMEZONE`, `MODU_INSPECTION_ROOTS`, `MODU_WEBHOOK_ALLOWLIST`, `MODU_SMTP_*`, `MODU_OIDC_*`, `MODU_BACKUP_MAX_AGE_SECONDS`, `MODU_INSPECTION_COPY_RETENTION_DAYS`, `CUDA_VISIBLE_DEVICES` 누락 |
| 컨테이너 원시 `tar` 백업(`offline-delivery.md:61-66`) | `/data` 전체 무차별 포함(비밀 키·세션·`backups/` 포함) | 무검증·무정리 해제 | TLS 비밀키·계정·세션 포함 명시(`offline-delivery.md:66`) | 비밀 유출·손상 미검출·`backups/` 재귀 비대화(`F-09`) |

---

## 3. 복원 검증: 새 서버 복원 시 자체 점검·판정 이력 검증·버전 간 호환성

### 1) 새 서버 복원 시 자체 점검 통과 여부
- **자동 통과하는 점검**: `deploy/restore` 내부 점검(아카이브 멤버·링크 탈출 검사 `check_members`, `filter="data"`, 열린 파일 디스크립터 `st_size`/`st_ctime_ns` 변경 감지, `model_files`·`decision_files`·`account_summary`·`photoInventory`·`weights` SHA-256 일치, `WITHOUT ROWID` 포함 SQLite 경로 재결합, `.team-restore-incomplete` 제거)과 기동 후 `/health`, `/api/v2/projects/{id}/photos/verify`, `/api/v2/server/backups`(`lastRestore`), `scripts/rebuild/recompute_field_evidence.py`는 정상 백업에서 통과합니다.
- **수동 재구성이 없으면 실패하거나 조용히 저하되는 점검**:
  - `deploy/teamctl check-boot`: 시스템 관리자가 `loginctl enable-linger`를 활성화하고 타이머를 켜지 않으면 실패합니다(`install-service:164-168`의 `|| true`가 실패를 숨김).
  - 선택 엔진·가속 환경: 새 서버에서 `deploy/install`을 원래와 동일한 `MV_DEVICE`·`MV_ENABLE_*` 및 `deploy/install-runtime tensorrt|openvino` 없이 실행하면 `$MV_DATA/weights`의 파일 검증(`deploy/install-optional verify`)과 `state/runtime-install.json`은 남아 있는 채 실제 실행 환경만 빠집니다.
  - 검출·분할 운영 모델: 원본 서버가 외부 `PRETRAINED_WEIGHTS_CACHE_DIR`을 사용했다면 첫 기동 시 운영 모델 지정이 해제됩니다(`F-04`).
  - 운영 기능: UI 승인 폴더는 `pending=1`로 막히고, `실시간 검사`는 `canResume=False`로 정지되며, 웹훅은 재설정 전까지 유실됩니다(`F-03`, `F-08`). `MV_TIMEZONE`이 비어 있으면 OS 시간대(보통 UTC)로 표시·내보내기가 바뀝니다.

### 2) 판정 이력 무결성 및 검증 가능성
- **검증되는 부분**: `projects/*/v2/line-decisions.sqlite`의 정리본 SHA-256, 총 판정 건수, `at == body.time` 시각 일치 여부(`_decision_times`, `team_restore.py:1005-1028`), 첫 기동 시 `carried.rebuild`의 파생 상태 재계산, `/decisions`(CSV/JSONL) 및 `/decision-summary` 조회는 구현되어 있습니다.
- **검증 공백 3가지**:
  1. `.team-backup.json`이 서명 없는 `.tar.gz` 안에 들어 있고 `deploy/restore`가 외부 `expected_archive_sha256`을 받지 않아, 아카이브와 내부 기준을 함께 바꾼 위변조는 수동 외부 해시 대조 없이는 검출되지 않습니다(`F-12`).
  2. `projects/*/v2/inspections/*/run.sqlite`와 감사 테이블은 복원 SHA-256 대조 대상에 없지만, 첫 기동 시 `carried.rebuild`는 `run.sqlite`를 진실의 원천으로 삼아 `line-decisions.sqlite`의 판정을 유지하거나 철회합니다(`F-12`).
  3. 라인 전용 프로젝트 누락과 일시 잠긴 `run.sqlite`의 불합격 근거 삭제 결함(`F-07`)이 존재합니다.

### 3) 구버전 백업 → 신버전 복원(및 역방향) 동작
- **구버전 → 신버전**:
  - `.team-backup.json`이 없는 구형 tar는 `restore_legacy()`(`team_restore.py:1070`)가 처리하며 `verified=False`와 수량·해시 미검증 경고를 출력합니다.
  - `accounts`·`snapshot_at`·`photoInventory`가 없는 초기 v1 백업은 해당 항목 비교를 생략하고 경고를 출력합니다.
  - `project.json`에 `schema_version`이 없으면 정규화하며 `.migrations/*/receipt.json`에 원본을 남깁니다.
  - 첫 기동 시 `designation.migrate_all`이 `designationHistory`를 생성하고, `_upgrade_normal_label`(`designation.py:253-286`)이 양품 이름표가 모호한 분류 프로젝트에 `normalLabelRequired=True`를 걸어 라인 검사와 자동 합격을 멈춥니다. `reconcile_pass_policy`(`:1251-1260`)는 이전 예외 허용을 회수하고 기본값보다 느슨한 `missRateTarget` 및 `30` 미만 `autoPassMinimumDefects`를 되돌리며 `passesBeforeTightening`을 남깁니다. `undesignate_unapproved`(`:1263-1276`)는 승인 파일이 없는 검출·분할 운영 모델을 사전 동의 절차 없이 지정 해제합니다. `carried.rebuild`는 근거가 깨진 이어받은 합격 및 검증 불가 라인 합격을 `재검`으로 전환합니다.
- **신버전 → 구버전**: `MANIFEST` `version`과 `project.json` `schema_version`이 모두 `1`로 고정되어 있으므로, `deploy/restore`(`team_restore.py:1251`)는 상위 버전 백업을 구버전 서버에 **무경고**로 복원하며 신버전 테이블·필드를 조용히 무시합니다(`F-14`).

---

## 4. 업그레이드 단계별 실패 상태 및 자동 복귀(롤백) 요건

| 단계 | 코드 위치 | 실패 시 서비스·데이터·체크아웃 상태 | 자동 복귀(롤백)가 되돌려야 할 대상 |
| --- | --- | --- | --- |
| U0. 사전 점검 | `deploy/upgrade:5-67` | 서비스 **정상 가동**, 코드·데이터 변경 없음 | 되돌릴 항목 없음(`upgrade.lock`만 해제) |
| U1. 서비스 중지·2차 사전 점검 | `deploy/upgrade:69-74` | 2차 `precheck` 실패 시 `"$controller" start` 시도(단, `/health` 미확인) | 재기동 후 `/health` 응답·`revision` 확인 필요 |
| U2. 업그레이드 전 백업 | `deploy/upgrade:76-89` | **서비스 정지 상태**로 중단(코드·데이터 미변경; `ENOSPC` 또는 사진 손상 1건으로 발생 가능) | `$stage` 정리 + `"$controller" start` + `/health` 확인 |
| U3. 코드 체크아웃 | `deploy/upgrade:91` | **서비스 정지**, 체크아웃만 `$next`로 이동(`.team-*`·`web/dist`는 `$previous`) | `git checkout --detach "$previous"` + `"$controller" start` + `/health` 확인 |
| U4. 제자리 설치(`deploy/install`) | `deploy/upgrade:92`, `deploy/install:64-100`, `deploy/install-runtime:91-109` | **서비스 정지**, `.team-*`·`web/node_modules`·`web/dist`·`$data/weights`·`runtime-install.json`이 반쯤 교체되어 **수동 기동도 불가**; TTY 대기 또는 `MV_DEVICE=cpu` 강등 위험 | `git checkout`만으로는 불가. 별도 폴더에 새 환경을 만든 뒤 원자 교체(블루/그린)하거나, 오프라인 휠 캐시로 `$previous` 재설치 및 `$data/weights`·`runtime-install.json` 복원 후 기동 |
| U5. 경로 이관(`team_restore migrate`) | `deploy/upgrade:93-95` | **서비스 정지**, `.team-data-root.json`이 다를 경우 `$data` 내 JSON/SQLite가 반쯤 재결합됨 | U2 백업으로 `$data`를 되돌리되 **백업이 제외한 로컬 비밀 항목을 보존·재주입**한 뒤 체크아웃·환경 교체 복원 및 기동 |
| U6. 웹훅 주소 점검(`webhook_transport`) | `deploy/upgrade:96-98`, `backend/webhook_transport.py:141` | **서비스 정지**, `hook` 테이블 누락·잠금 시 `:99` 기동 직전에 중단 | 점검 오류를 기동 차단 사유와 분리하거나 U5 전체 롤백 수행 |
| U7. 기동 및 첫 기동 제자리 이관 | `deploy/upgrade:99-100`, `backend/main.py:321-339`, `designation.py:319-349` | `Type=simple`이라 즉시 성공 출력; 이후 Uvicorn 추락 시 재기동 루프 진입, `accounts.sqlite`·`catalog.sqlite`·`line-decisions.sqlite`·`run.sqlite`가 이미 제자리 변경됨 | `/health`(`revision == $next`) 제한 시간 폴링 후 실패 시 서비스 중지 → 보존된 로컬 비밀을 합친 사전 백업으로 `$data` 복원 → `$previous` 코드·환경 교체 → 재기동 |

> **자동 복귀 설계의 핵심 제약**: `deploy/backup`은 TLS 개인 키(`server.key`), `secrets/`, `admin-password`, `assistant/assistant-subscriptions/`, `assistant.sqlite` 도우미 키, `line-decisions.sqlite`의 웹훅 URL·서명 암호, `backups/`를 의도적으로 제외합니다. 따라서 자동 롤백은 단순히 `deploy/restore "$archive"`를 호출할 수 없으며, 중지 직전의 로컬 비밀 파일·웹훅 행·도우미 키·`backups/`·폴더 승인 상태를 따로 스냅샷(또는 동일 볼륨 하드링크/원자 스왑 디렉터리)으로 보존해 되살려야 합니다.

---

## 5. 자동화 테스트 검증 범위 대 매뉴얼 전용 경로 대조

### 자동화 테스트가 회귀를 잡는 경로
| 영역 | 확인된 테스트 / 예행 스크립트 | 검증 범위 |
| --- | --- | --- |
| 팀 백업·복원·강제 종료·잠금 대기·경로 이동 | `backend/tests/test_acceptance_backup.py`, `test_acceptance_kill_backup.py`, `test_acceptance_kill_restore.py`, `test_backup_lock_wait_2026_12_19.py`, `test_repro_review_ops_backup_key_marker.py`, `test_team_restore_decisions.py`, `test_team_restore_photos.py`, `test_team_restore_receipts.py`, `test_team_relocation.py`, `web/e2e-http/backup-status.spec.ts` | 백업·복원 기본 왕복, 비밀 제거·개인 키 마커 차단, 종료 중 잠금 대기, 사진·모델·판정·계정 해시 검증, 중단된 복원 마커 정리, 경로 이동 |
| 설치·선택 구성·오프라인 묶음·유닛 샌드박스 | `backend/tests/test_installer_first_day.py`, `test_optional_installation.py`, `test_offline_bundle.py`, `test_acceptance_service_unit.py`, `test_acceptance_service_sandbox.py`, `test_server_setup.py`, `scripts/acceptance/service.sh`, `scripts/rebuild/installed_smoke.sh` | 첫날 설치, 가중치 검증, 오프라인 wheel 필터(`deploy/offline/wheels.py`), systemd 유닛 샌드박스, 연기 시험 |
| 업그레이드·구버전 이관 | `backend/tests/test_review_upgrade.py`, `test_upgrade_authorization.py`, `test_verdict_legacy_upgrade.py`, `test_normal_label_upgrade.py`, `test_project_migration.py`, `scripts/acceptance/upgrade_rehearsal.sh`, `web/e2e-team/rehearsal.spec.ts`, `web/e2e-http/upgrade-check.spec.ts`, `web/e2e-http/input-upgrade.spec.ts` | 정상 CPU 업그레이드 예행, 권한 검사, 구버전 양품 이름표·판정 이관, 매니페스트 마이그레이션 및 영수증 복구 |
| 단일 사용자 프로젝트 백업·복원 | `backend/tests/test_e08_backup_recovery.py`, `test_e08_restore_recovery.py`, `test_local_web_backup_restore.py` | WAL 변경 감지, `expected_archive_sha256` 검증, 스테이징 중단 복구, 구형 스키마 정규화 및 미지원 스키마(99) 거절 |

### 자동화 테스트가 전혀 없는 경로 (매뉴얼 전용 또는 매뉴얼과 불일치)
1. `deploy/upgrade:69` 이후 단계별 실패(백업 실패, `deploy/install` 실패, `migrate` 실패, `webhook_transport`의 `hook` 누락 실패, 기동 직후 추락) 및 서비스 복구.
2. `docs/deploy.md:512-527`의 되돌리기 명령 블록(어떤 테스트·예행 스크립트도 실행하지 않음).
3. `MV_DEVICE=cuda`, `MV_ENABLE_*=1`, 외부 `PRETRAINED_WEIGHTS_CACHE_DIR`, `MODU_WEBHOOK_ALLOWLIST`를 사용하는 설치본의 `deploy/upgrade`(`scripts/acceptance/upgrade_rehearsal.sh`는 기본 CPU 경로 기준).
4. `deploy/backup --stop-service` 및 `deploy/backup-scheduled`에 대한 `SIGINT`/`SIGTERM`/`SIGKILL` 전달(`test_acceptance_kill_backup.py`는 `backend.team_restore backup`을 직접 호출함).
5. `deploy/backup-scheduled`, `deploy/upgrade`, `deploy/install` 중 디스크 가득 참(`ENOSPC`)과 미회전 업그레이드 백업 누적.
6. `root`(`UID 0`)로 `deploy/install`, `deploy/upgrade`, `deploy/backup`, `deploy/restore` 실행 시 차단·권한 보호.
7. `MODU_INSPECTION_ROOTS`·`$HOME` 내부 공백(`deploy/install-service`), 정규식 메타문자 체크아웃 경로(`deploy/uninstall`), 한글 경로의 `deploy/*` 종단 간 실행.
8. 온라인 `MV_ENABLE_ENHANCEMENT=1 deploy/install`(`test_optional_installation.py`는 `verify`를, `test_offline_bundle.py`는 오프라인 필터를 검사해 `deploy/install-optional:53`의 `ultralytics` 누락이 통과됨).
9. 사전 `team_restore migrate` 없이 `$MV_DATA`를 옮긴 뒤 서버 기동(`backend/team_server.py:693`의 `restore=True` 부작용), 외부 `PRETRAINED_WEIGHTS_CACHE_DIR` 환경에서의 새 서버 복원, 복원 후 `실시간 검사` 재개 불가 상태.
10. 신버전 백업의 구버전 서버 복원, 오프라인 베어메탈 업그레이드, 컨테이너 원시 `tar` 백업·복원(`docs/rebuild/offline-delivery.md:54-66`).

---

## 6. 검토 결과 견고함이 확인된 항목

1. **원자적 복원 준비 및 탈출 방지**: 복원 대상 상위 폴더 `flock`, inode(`st_ino`)와 경로 해시를 결합한 `.team-restore-incomplete` 마커, `tarfile` `filter="data"` 및 `check_members`의 절대경로·`..`·장치 파일·외부 링크 차단, 열린 파일 디스크립터의 `st_size`/`st_ctime_ns` TOCTOU 확인, 미완료 폴더의 서버 기동 거부(`backend/team_restore.py:1119-1250`, `backend/team_server.py:377-378`).
2. **원자적 백업 스테이징 및 미확인 기록**: `.staging-<hash>.json` 사전 기록, `fsync` 후 `os.link` 비덮어쓰기 게시, 상위 디렉터리 `fsync`, 작업 시작 전 `history.json`의 `unconfirmed` 선기록(`backend/team_restore.py:772-795,871-944`).
3. **SQLite 비밀 제거 및 개인 키 스캐닝**: 메모리 DB `.backup()` + rollback journal + `PRAGMA secure_delete=on` + `VACUUM INTO`로 WAL·freelist 잔존 제거, 고아 `-wal/-shm/-journal` 건너뛰기, 하드링크·심볼릭 링크 우회 점검(`_check_protected_links`), JSON 이스케이프 줄바꿈까지 감지하는 스트리밍 PEM 개인 키 검사(`backend/team_restore.py:629-769,833-868`).
4. **핵심 데이터 SHA-256 검증 및 `WITHOUT ROWID` 재결합**: 원본 사진(`team_photo_inventory.inspect`), 모델 파일, 설치 가중치, 정리된 `line-decisions.sqlite`, `account_summary`의 해시 대조와 `WITHOUT ROWID` 테이블 기본 키 기반 경로 재결합(`backend/team_restore.py:230-285,459-555,812-829`).
5. **복원 시 세션·구독 자격 초기화 및 무변경 사전 점검**: `_end_sign_ins`, `_drop_subscriptions`(`backend/team_restore.py:555-584`)로 구 세션과 개인 구독 토큰 잔존을 차단하며, 서비스 중지 전 표준 라이브러리 기반 `team_upgrade_precheck.py`로 읽기 전용 점검을 수행(`deploy/upgrade:62-67`).
6. **systemd 샌드박스 및 출력 사본 보존 기한 안전장치**: `NoNewPrivileges=yes`, `ProtectSystem=strict`, `PrivateTmp=yes`, `UMask=0077`(`deploy/modu-team.service:16-26`) 및 `inspection_retention.py:37-56`의 사용자 확장 속성(`user.modu_inspection_copied_at`)·파일 소유 UID 대조.
7. **단일 사용자 프로젝트 백업·복원·마이그레이션 보호**: `DataBackupJobs`·`DataRestoreJobs`·`project_archive.py`·`project_migration.py`의 WAL 변경 감지, `expected_archive_sha256` 검증, `.migrations/*/receipt.json` 원본 보존.

---

## 7. 정적 검토의 한계 및 미검증 항목

1. **운영·시연 서버 및 실제 데이터 미실행**: 검토 지침에 따라 실행 중인 팀 시연 서버, 데이터 폴더, 개발 서버 체크아웃 및 비공개 데이터 A/B/C에 대해 어떤 스크립트나 테스트도 실행하지 않았습니다.
2. **외부 레지스트리 및 물리 GPU/가속기 동작 미검증**: PyPI, `download.pytorch.org`, `github.com`, `huggingface.co`, npm의 실제 응답과 물리 NVIDIA GPU 드라이버·CUDA 13·TensorRT·OpenVINO 호환성 및 `deploy/compare-readings` 수치 동등성은 정적 검토로 확인할 수 없었습니다.
3. **물리 전원 차단·네트워크 파일시스템 의미론 미검증**: 스토리지 컨트롤러 쓰기 캐시, 실제 전원 차단 시점의 `fsync` 영속성, NFS/SMB 외부 검사 폴더의 `flock`·`xattr` 동작은 실기 장애 시험이 필요합니다.
4. **사내 OIDC·SMTP 연동 미검증**: 복원 후 사내 인증 제공자(OIDC IdP)와 SMTP 서버의 TLS 인증서 체인·비밀 파일 교체 절차는 실환경 연동 시험을 수행하지 않았습니다.
5. **브라우저 실제 렌더링 미검증**: 관리·저장 공간·업그레이드 화면은 소스 코드·메시지 용어집·E2E 명세로만 대조했으며, 실제 브라우저 화면 조작은 수행하지 않았습니다.
