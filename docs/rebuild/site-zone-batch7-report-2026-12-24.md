# The installation's time zone: batch 7 of the time-basis plan (rows S3 and S322)

2026-12-24, worker fx-sitezone-1, on `972d20487` (`JaeHongChoe/ft-upgradecmp-1`).

**An installation can no longer end without a time zone.** The installer asks at a terminal, takes the machine's zone without one, and stops when the machine only says UTC. The daily backup runs at 03:00 of that zone. Existing sites are completed at their next upgrade when somebody sits at a terminal; otherwise the upgrade goes on and says at its end what to do.

Not proven: the complete container image was not built (see "Container").

## Commits

| Commit | Content |
|---|---|
| `b502fcfab` | `deploy/site-zone`, the installer, the upgrade, the offline start, compose, Dockerfile, tests |
| `51122bc63` | `docs/deploy.md`, `docs/manual/administrator.md` |
| the commits of this file | this report |

## What decides the zone

One new script, `deploy/site-zone`, is used by the installer, the upgrade and the offline start. It holds the only check of a name. The order is:

1. the value in the service environment file, which is never changed;
2. `MV_TIMEZONE`, where `UTC` is accepted;
3. the answer at the terminal (`MV_YES=1` counts as no terminal, as in `deploy/install`);
4. the machine's zone, read as the server reads it (`TZ`, then `/etc/localtime`), when it is not UTC;
5. otherwise exit status 2, before anything is written.

- `deploy/install-service` also refuses an unknown name that already stands in the environment file. Before, it went on silently.
- `deploy/upgrade` asks before the service stops. It accepts a given `MV_TIMEZONE` without a terminal too.
- `deploy/upgrade` never ran `install-service`, so an existing site would have kept its old timer. The upgrade now adds the zone to the timer line itself, only when that line is exactly the installer's own `*-*-* 03:00:00`. A time that somebody chose stays.
- `backend/backup_schedule.py` needed no change: it reads both forms. New tests hold this.
- systemd does not load a timer that names a zone it does not know. When the machine has no data for the zone, the timer keeps the server's clock and the installer says so.

## Sentences a person reads

| Place | Sentence |
|---|---|
| question (`deploy/site-zone`) | 현장 시간대를 입력하십시오. 화면, 보고서와 날짜별 집계가 이 시간대를 따릅니다. [Asia/Seoul] |
| unknown name (`deploy/site-zone`) | 알 수 없는 시간대 이름입니다: … (예: Asia/Seoul) |
| unknown name in the file (`deploy/site-zone`) | 서비스 환경 파일의 MV_TIMEZONE을 고친 뒤 다시 실행하십시오: … |
| input ended (`deploy/site-zone`) | 현장 시간대를 입력하지 않아 멈췄습니다. |
| stop (`deploy/site-zone`) | 현장 시간대가 정해지지 않아 멈췄습니다. 이 서버의 시계가 UTC이거나 시간대 이름을 알 수 없어 현장 시간대를 대신할 수 없습니다. / 화면, 보고서와 날짜별 집계가 따를 시간대를 MV_TIMEZONE에 지정하고 다시 실행하십시오. 예: MV_TIMEZONE=Asia/Seoul / 현장에서 UTC를 쓰면 MV_TIMEZONE=UTC로 지정하십시오. |
| new environment file (`install-service`) | 화면, 보고서와 날짜별 집계는 현장 시간대(Asia/Seoul)를 따릅니다(MV_TIMEZONE). |
| completed file (`install-service`, `upgrade`) | 서비스 환경 파일에 비어 있던 현장 시간대를 적었습니다: MV_TIMEZONE=Asia/Seoul |
| no zone data on the machine (`install-service`) | 주의: 이 서버에 시간대 자료(tzdata)가 없거나 … 항목이 없어 예약 백업은 서버 시계 기준 03시에 실행합니다. tzdata 패키지를 설치하거나 Asia/Seoul 형식의 이름을 지정한 뒤 다시 실행하십시오. |
| timer moved (`upgrade`, end) | 매일 예약 백업을 현장 시간대(Asia/Seoul) 03시에 실행합니다. 백업하는 동안 서비스가 멈춥니다. |
| timer not moved (`upgrade`, end) | 예약 백업의 시각을 현장 시간대로 바꾸지 못했습니다. systemctl --user list-timers modu-team-backup.timer로 다음 실행 시각을 확인하십시오. |
| still empty (`upgrade`, end) | 현장 시간대가 정해지지 않아 서버 시계의 시간대(UTC)로 표시하고 있습니다. 서비스 환경 파일에 MV_TIMEZONE을 적고 서비스를 다시 시작하십시오. |
| `deploy/offline/start` | 현장 시간대는 Asia/Seoul입니다. 시작할 때마다 묻지 않게 하려면 이 값을 MV_TIMEZONE에 지정하십시오. |
| `compose.yaml` | 현장 시간대를 지정하십시오. 예: MV_TIMEZONE=Asia/Seoul |

The sentence "still empty" names the machine's real zone in the brackets, so it stays true on a machine that is not in UTC.

Documents: `docs/deploy.md` 290-298 (what the value means, the question, existing sites, a later change, the container), 404 (backup at 03:00 of the site) and 413 (a zone name after a time of one's own). `docs/manual/administrator.md` 264 (a later change) and 759 (backup).

## systemd

Read only, on the development server (Ubuntu 22.04.4, systemd 249.11-0ubuntu3.23, clock in UTC):

```
$ systemd-analyze calendar --iterations=3 '*-*-* 03:00:00 Asia/Seoul'
Normalized form: *-*-* 03:00:00 Asia/Seoul
    Next elapse: Thu 2026-12-24 18:00:00 UTC
       Iter. #2: Fri 2026-12-25 18:00:00 UTC
       Iter. #3: Sat 2026-12-26 18:00:00 UTC
$ systemd-analyze calendar '*-*-* 03:00:00 Asia/Seoull'
Failed to parse calendar specification '*-*-* 03:00:00 Asia/Seoull': Invalid argument
```

- Ubuntu 22.04 has systemd 249 and Ubuntu 24.04 has 255 (255.4-1ubuntu8.18, from the package page). Zone names in calendar expressions exist since systemd 235 (its NEWS file).
- `test_server_care_systemd_2026_12_22.py` runs the rendered timer under a real user manager: the next run is 03:00 in Seoul, and after the line changes and `daemon-reload` the next run follows, which is what the upgrade relies on.

## Container

- `compose.yaml` refuses every `docker compose` command without `MV_TIMEZONE` and passes the value. `start` requires it as well. `--init-only` does not.
- The Dockerfile installs `tzdata`. The backend's own packages do not contain it.
- Shown once, on a hosted machine with a test that is not in the branch (run 51457382502): the Dockerfile up to `/data`, plus a standalone Python 3.13 installed with uv, gives `2026-12-24T03:00:00+09:00` for `zoneinfo.ZoneInfo("Asia/Seoul")`. The same layer without `tzdata` ends with `ZoneInfoNotFoundError`, so the package is needed.
- **Unproven:** the complete image. It needs the offline bundle. I found none in the project's work folders on the development server and did not build one. The product's own `.team-backend` Python inside the image and a start of the finished container were therefore not seen.

## Tests

| Lane | What | Result |
|---|---|---|
| `mvg` run 51457382502 (code commit, plus the one-off image test) | the installer, sandbox, allowed folders, restore review, server care and systemd files, and the new file | 199 passed, 1 failed, 1 expected failure, 0 skipped |
| `mvg` run 51459677428 (`51122bc63`) | 16 files: the new one, every file about the upgrade and the return, server care, systemd, installer, documents, display zone | 420 passed, 1 failed, 1 expected failure, 0 skipped |
| `mvg` run 51464416707 (one process, with this report) | allowed folders and the new file | 61 passed, 1 failed, 1 expected failure, 0 skipped |
| `mvr` | systemd, sandbox and the new file | 30 passed |
| `mvr` | `test_crosscheck_allowed_folders_2026_12_20.py` | 36 passed, 1 expected failure |
| `mvr` | `npx vitest run src/screens/help` (the manual inside the product) | 134 passed |

The two failures appear on hosted machines only. Both tests pass on the development server with this branch, and both failed in hosted runs of other branches before:

- `backend/tests/test_acceptance_service_sandbox.py::test_a_service_started_with_the_rendered_sandbox_writes_its_data_folder_and_nothing_else` (run 51457382502; 11 earlier runs). The unit can write outside the data folder there. fx-deploy-1 changes this restriction and this test.
- `backend/tests/test_crosscheck_allowed_folders_2026_12_20.py::TestInstall::test_tls_and_supplied_pair` (runs 51459677428 and 51464416707, passed in 51457382502; 26 earlier runs of other branches). `deploy/install`, which this branch does not change, ends with 1. The likely cause is a host name longer than the 64 characters a certificate's common name may have; the output of the script is not in the log, so this was not confirmed. fx-deploy-1 and ft-winclient-1 both shorten that name.

New: `backend/tests/test_site_zone_installation_2026_12_24.py` (installer, upgrade, container; the terminal cases run at a real pseudo-terminal). Extended: `test_server_care_2026_12_22.py`, `test_server_care_systemd_2026_12_22.py`. `test_installer_first_day.py` and `test_acceptance_service_sandbox.py` now give a zone; `test_crosscheck_allowed_folders_2026_12_20.py` uses the fixture of the first and needed no change.

The whole backend suite was not run. No page was changed, so no screen was looked at.

## At the merge

Hunks, with line numbers of this branch:

- `deploy/install-service`: 67-76 (the zone, before anything is written), the old check removed at 116, 134 (the line that names the zone), 143-146 (completes an empty value), 158 (the timer line of `render`).
- `deploy/upgrade`: 367-379 (asks), 496-508 (timer and sentence). Two places, because the question must come before the service stops and the sentence at the end.
- `docs/deploy.md`: 290-298, 404, 413. `docs/manual/administrator.md`: 264-265 (a new paragraph; the paragraph above it is changed by au-copy-1 and was left alone), 759.

`git merge-tree --write-tree --name-only HEAD JaeHongChoe/fx-deploy-1` names 14 files: `backend/api/routes_annotation.py`, `backend/api/routes_flowchart.py`, `backend/api/routes_report.py`, `backend/compare_readings.py`, `backend/engine/exporter.py`, `backend/team_restore.py`, `backend/tests/test_acceptance_service_sandbox.py`, `backend/tests/test_installer_first_day.py`, `deploy/install-service`, `deploy/restore`, `docs/deploy.md`, `docs/rebuild/assistant-coverage.md`, `src/renderer/services/generated/apiTypes.ts`, `web/src/api/generated.ts`.

The same with `JaeHongChoe/ft-winclient-1` names 7: `backend/api/v2/__init__.py`, `backend/api/v2/access.py`, `backend/api/v2/alert_retries.py`, `deploy/install-service`, `docs/rebuild/assistant-coverage.md`, `src/renderer/services/generated/apiTypes.ts`, `web/src/api/generated.ts`.

In the installer, `docs/deploy.md`, `administrator.md` and the two test files the number of conflicts is the same with my base alone. One of them grew:

- **`install-service`, fx-deploy-1, the lines after "서비스 환경 파일을 만들었습니다".** Keep the line about 26 hours, take fx-deploy-1's `cuda*`, keep my line with `$zone`, and drop the block `if [[ -z $zone ]]`.

What the merge has to add:

- **`scripts/acceptance/installed_service.sh` of fx-deploy-1, line 26**, runs `install-service` without a terminal and without a zone. On a machine in UTC it will stop. Put `MV_TIMEZONE=Asia/Seoul` before the command. `scripts/ci/windows-client/linux_server.sh` of ft-winclient-1 gives it already.
- **`docs/rebuild/offline-delivery.md`** is changed by fx-deploy-1, so I did not touch it. After `export MV_DATA=/srv/vision/team` it needs `export MV_TIMEZONE=Asia/Seoul`, and in "컨테이너 설치", after the sentence about `MV_ORIGIN`: "`MV_TIMEZONE`에는 현장 시간대를 지정합니다(예: `Asia/Seoul`). Compose 파일과 같은 폴더의 `.env`에 적으십시오. 값이 없으면 `docker compose` 명령이 실행되지 않습니다."
- `docs/deploy.md` 290 says that the date and time on the pages follow the zone. That is true with batch 1, so the two branches belong together.

## Sentences for the update notes

- 설치할 때 현장 시간대를 묻습니다. 화면, 보고서와 날짜별 집계가 이 시간대를 따릅니다. 터미널 없이 설치하는 서버의 시계가 UTC이면 `MV_TIMEZONE=Asia/Seoul`처럼 지정해야 설치가 진행됩니다.
- 현장 시간대가 비어 있는 서버를 터미널에서 업그레이드하면 서비스를 멈추기 전에 현장 시간대를 묻습니다. 터미널 없이 업그레이드하면 값을 비워 둔 채 진행하고 끝에 안내를 출력합니다.
- 매일 예약 백업을 서버 시계가 아니라 현장 시간대의 03시에 실행합니다. 서버 시계가 UTC인 한국 현장에서는 서비스가 멈추는 시각이 낮 12시에서 새벽 3시로 바뀝니다. 직접 정한 예약 시각은 바뀌지 않습니다.
- 컨테이너로 설치한 현장은 새 Compose 파일을 쓰기 전에 `.env`에 `MV_TIMEZONE=Asia/Seoul`을 적으십시오. 값이 없으면 `docker compose` 명령이 실행되지 않습니다.

## Left for later

- A zone changed in the environment file moves the pages at the next start, but not the timer. The documents say to run `install-service` again. The notice of a change and its audit record belong to batch 4.
- An upgrade does not check an unknown name that already stands in the environment file. The notice of batch 1 covers it.
- `deploy/run` started by hand, without the service, still takes the clock of the machine when `MV_TIMEZONE` is not set.
- `deploy/offline/start` does not store the answer.
- The manual still says "서버 시간대" in the other paragraphs (`administrator.md` 262, 266 and others), as the pages do. Batch 2 changes both.
