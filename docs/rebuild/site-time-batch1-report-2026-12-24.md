# Report: one source of the installation's time zone, batch 1 (branch `fx-sitetime-1`, 2026-12-24)

The batch was examined at `1262688ac` and sent back with seven small points. Section 11 is the second round; sections 2, 3, 7 and 8 are corrected.

**Do not merge this branch alone.** With batch 1 and without batch 7, a site whose host clock is UTC and whose setting `MV_TIMEZONE` is empty would show UTC on every page, where its people read their own time in the browser until now. Merge it together with `fx-sitezone-1`, which writes the setting at the installation and the upgrade. The notice for administrators (section 4) says what is missing, but it does not repair the times.

Base: `d07536ddf`. Plan: `design-time-basis-2026-12-24.md` on `ds-timebasis-1` (batch 1, rows S3 and S340). The tree has no `AGENTS.md`; the rules of the dispatch were followed.

## 1. What changed

One instant has one clock. The server takes it from `backend/site_time.py`, the web from `web/src/domain/siteTime.ts`; the zone is the one of the installation (`MV_TIMEZONE`), whichever zone the host or the browser has. Of the eight functions of `format.ts` no caller changed.

| Commit | Subject |
| --- | --- |
| `28760e246` | One place decides the clock of the installation, and an unknown zone is reported |
| `29097c604` | Papers and names take their time from the shared function |
| `d6d31b13f` | Every answer of the account server names the zone of the installation |
| `4c1ce30fe` | Programs and administrators read the clock of the server and what is wrong with its setting |
| `d398bea86` | The clock route is registered |
| `397995f17` | The generated types know the clock of the server |
| `6fab925c9` | Every page shows the time of the installation, whichever browser shows it |
| `3a904ce42` | The zone is known before a page is drawn, and a wrong or missing setting is said in the header |
| `bea17b8ef` | The account answers tell the browser the zone |
| `93fa0c6fd` | The administration summary names the zone of its times |
| `0ea44e9d1` | The backup card names the zone of its times |
| `550e4e450` | The webhook table names the zone of its times |
| `b138c5c4c` | The hour a drawing was saved is that of the installation |
| `ab0a0b9a6` | The day of the demonstration begins at the midnight of its zone |
| `959464ef5` | No new place may format a time on a clock of its own |
| `5c8c35d58` | The lint of the web reads the rule about clocks |
| `804f55105` | One instant has one clock on papers, files, names and account answers |
| `e15e370a1` | The browser tests run on a server that has a zone |
| `31ddddae1` | The drift page of the demonstration names the zone of its site |
| `8b323c443` | The backup summary names the zone of the installation |
| `0a9fa2343` | Three clocks at once: the host in UTC, the site in Seoul and the browser in New York |
| `726fa3e01` | The demonstration has the days of its site, whichever browser shows it |
| `fd6b06547` | The rule about clocks passes its own lint |
| `b210437f9` | The browser test names each place of batch 2 on the start page |
| `7ceca0ced` | The day with two midnights is one that every edition of the zone data knows |
| `c61f19ce0` | The next backup of the demonstration is at three o'clock of its site |

## 2. Functions and who calls them

**Server, `backend/site_time.py`** (standard library only, so that a restore may use it before `backend.api`):

| Function | Answer | Called by |
| --- | --- | --- |
| `zone()`, `zone_name()` | the zone and its name | `operation_time.server_zone` and `.zone_name` (the same objects), `team_server.TeamAccess.headers`, `server_clock` |
| `text(instant, seconds=False)` | `2026-12-24 06:08` | `display_names.local_timestamp`, and through it papers, CSV files, names |
| `day_of`, `midnight`, `day_bounds` | the day of an instant; its first instant; its two bounds | `operation_time.midnight_utc` (`midnight`); `day_of` and `day_bounds` are for batch 4 |
| `file_stamp(instant)` | `2026-12-24_0608` | tests only; for batch 6 |
| `problem()` | `None`, or `unset` / `unknown` with the setting and the zone used instead | `server_clock` |
| `HEADER` | `X-Modu-Site-Zone` | `team_server.TeamAccess.headers`, on every answer under `/api/session/` |

`GET /api/v2/server/clock` (`backend/api/v2/server_clock.py`) answers `timeZone`, `now` and `problem`. Every signed-in role reads it; `problem` is filled only for administrators and for the server without accounts. Its two policy rows are set in the same file because `access.py` and `route_policy.py` are held by other branches.

**Web**:

| Function | Called by |
| --- | --- |
| `clock(zone)`, `wallText` (`domain/clock.ts`, moved out of `operationTime.ts`) | `siteTime.ts`, `operationTime.ts` |
| `siteText`, `siteDay`, `siteFileStamp`, `dayText` | the bodies of `format.ts`; `download.ts`, `organize.ts`, `trends.ts`, `drift.ts`, `operationTime.browserDay`, `useBoxEdits.ts` |
| `setSiteZone` | the demonstration (`Asia/Seoul`) and the unit tests (`testSetup.ts`) |
| `learnSiteZone` | `api/session.ts` with the header of each account answer; `api/siteClock.ts` with `/server/clock` where there is no sign-in |
| `siteClock`, `onSiteClock` | `useSiteClock`, for the notice |

The first zone a page learns stays until it is loaded again. A later answer with another zone changes nothing on the page; the header asks the person to reload. **Until the reload the operation page can show two clocks:** a few times on it are drawn in the zone that comes with the day of the server (`operation-day`) and change at its next read, `OperationOverview.tsx` 1370 (last photo of a line key), 1544 (last photo of a watched folder) and 1634 (last request of the line). The other times wait for the reload. While that day is not read yet, or when reading it fails, four places show UTC and name it; they are in the list, batch 2.

An hour that exists twice carries its offset, `2026-10-25 02:30 (UTC+01:00)`, with the same text on the server and in the web.

### Done here although the plan has it in batch 2

These lines used `format.ts` or named the browser's zone beside its times. Left alone they would have become false with this batch: the names of the zone in the five panels, `browserDay` and the filter of the ledger, `localDayStart` in `organize.ts`, the clock of a saved drawing, and the next backup of the demonstration. `exportFileName` in `download.ts` is row S340 of this batch.

## 3. Places that still use another clock

`site-time-exceptions.json` has 36 entries, 23 of the server and 13 of the web:

| Batch | Entries |
| --- | --- |
| 2, days and hours of the browser, and times that fall back to UTC | 10 |
| 3, papers and mails | 4 |
| 4, days and bounds | 3 |
| 5, stored names | 8 |
| 6, file names and columns | 6 |
| stays, with its reason | 5 |

A new place fails, and so does an entry whose place is gone. The guards: `backend/tests/test_site_time_guard.py` (syntax tree over `backend/`, and calls of `date` in the shell files of `deploy/`, also in those that others source), `web/eslint.site-time.js` in the lint, `web/src/domain/siteTimeGuard.test.ts` for entries left behind. Each checks itself with samples. A place the syntax does not show as a clock is held by a piece of its text.

**The guards will name places of other branches after the merge.** I applied both rules of the server to every open branch, as a script over the committed files. Do not enter these on this branch, because an entry without its place fails; they belong in the merge commit.

| Place | Branches (line) | What to do |
| --- | --- | --- |
| `backend/api/v2/inspection_retention.py`, `_tell` | fx-sitezone-1 and ft-upgradecmp-1 (530), ft-adminops-1 (502), au-manual-a (370) | the host's time in a line of the log: repair with `site_time.text(…, seconds=True)` |
| `backend/backup_rotation.py`, `success_order` | fx-sitezone-1, ft-upgradecmp-1, ft-adminops-1 (38) | UTC for programs: enter as `stays` |
| `backend/backup_schedule.py`, `upgrades_to_remove` | fx-sitezone-1 and ft-upgradecmp-1 (347), ft-adminops-1 (337) | the same |
| `backend/upgrade_comparison.py`, `finish` | fx-sitezone-1, ft-upgradecmp-1 (603) | the same |
| `backend/upgrade_return.py`, `_new_aside` and `_write_again` | fx-sitezone-1, ft-upgradecmp-1 (751, 784) | the same, two entries |
| `backend/team_restore.py`, `_shown_time` | fx-deploy-1 (776) | the host's time, told to a person with its offset: repair or enter with a batch |
| `deploy/install-lock`, `<script>` | fx-deploy-1 (13) | the host's time, told to a person. The file is sourced and has no `#!`; the guard reads it since the second round |
| `deploy/self-signed-cert`, `<script>` | ft-winclient-1 (118) | the host's time, told to a person |
| `web/src/api/fake/lineResponse.ts` | ft-linetime-1 (45) | the browser's zone in the demonstration: use `siteZone()`; the lint names it |

`evaluation_sheets.py` and its page are not in this tree.

## 4. What a person sees

- Empty setting, every administrator: `현장 시간대가 정해지지 않아 서버 시계의 시간대(UTC)로 표시하고 있습니다. 서비스 환경 파일에 MV_TIMEZONE을 적고 서비스를 다시 시작하십시오.`
- Unknown name, every administrator: `현장 시간대 설정(Mars/Olympus)을 읽을 수 없어 서버 시계의 시간대(UTC)로 표시하고 있습니다. 서비스 환경 파일의 MV_TIMEZONE을 고친 뒤 서비스를 다시 시작하십시오.` The server starts and writes one error to its log.
- Zone changed while a page is open, everybody: `현장 시간대가 Asia/Seoul에서 Europe/Berlin(으)로 변경되었으므로 진행 중인 작업을 저장한 뒤 화면을 새로 고치십시오.` with `새로 고침`.
- The server did not say its zone, everybody: `현장 시간대를 확인하지 못해 이 PC의 시간대(…)로 표시하고 있습니다. …`

The notice hangs in `UpgradeCheckNotice.tsx` because `App.tsx` is held.

## 5. Tests

**Backend, on the development server (`mvr`)**, 37 files that use the zone, the changed functions, the account server or the lists of routes: 2,286 passed, 2 skipped, 1 expected failure, 0 failed. The first run had one failure, `backend/tests/test_site_time_2026_12_24.py::test_a_day_begins_with_its_first_instant_and_ends_with_the_next_day[America/Havana-day2-first2-25]`: the newer zone data of that server gives Cuba no end of summer time in 2026. The function was right; the test now uses 2024 and passes. Two hosted runs of the same files gave no result: in run 51458489053 the machine was shut down, and run 51461574570 was cancelled by a call of my own.

**The whole backend suite was not run.**

| What | Lane | Result |
| --- | --- | --- |
| Web: type check, lint, 208 files of unit tests, build | `mvg web`, run 51463029393, and run 51467193020 on the last code | success; 2,089 unit tests passed in the first `mvr` run |
| Whole browser suite with the demonstration | `mvg browser`, run 51463696152, one commit before the last code | 498 passed, 2 failed, 53 skipped; see below |
| `clock-independence`, `field`, `line`, `organize`, `trends`, `review-state` | `mvr` | 69 passed, 2 skipped (drawings for the manual) |
| `admin-setup`, `training-state`, `clock-independence` on the last code | `mvr` | 30 passed; `training-state` passes there |
| Real server: `site-time`, `backup-status`, `alert-mail`, `operations-retry`, `reject-stop`, `trends`, `operation-samples`, `line-review`, `organize`, `upgrade-check`, `admin-setup` | `mvr` | 84 passed, 1 skipped (it needs the original pretrained file) |
| Team server, all of `web/e2e-team` | `mvg team`, run 51465136698 | 77 passed, 1 failed, 2 skipped; see below |

The rest of `web/e2e-http` was not run.

Failures:

- `admin-setup.spec.ts`, `백업: 팀 설치는 다음 예약과 최근 기록(크기·건수·소요 시간)을, 단일 설치는 안내를 보인다`: a consequence of this batch. The demonstration's next backup was 03:00 of the browser and showed as 12:00 in Seoul. It is now 03:00 of the site (last code commit), and its entry left the list of exceptions.
- `training-state.spec.ts`, `불량 위치 검출은 유형 선택과 학습 전에 필요한 것과 품질이 모자랄 때 하는 일을 말한다`: the start button is partly below the window at 1366×768. It fails the same way on the hosted run of the base `b7b1ccc33`, so it is not from this branch.
- Team, `admin-setup.spec.ts`, `관리자: 요약은 서버의 계정·백업·사전 학습 상태와 같고, 구성원은 승인 정보를 읽기만 한다`: the hosted machine has pretrained files switched off and shows another sentence; the lane marks this cause itself.

**The first part of 5.1** is `web/e2e-http/site-time.spec.ts` with its own server (`TZ=UTC`, `MV_TIMEZONE=Asia/Seoul`), the browser in `America/New_York` and every record at `2026-12-23T21:08:00Z`. The start page, the list of inspections, an inspection, the operation page, the administration summary and the backup page show 06:08 of 24 December, and nowhere 21:08, 16:08 or 23 December, in texts, titles and labels for screen readers. The notice on the start page and the backup records are added to the server's answers by the test; everything else is the server's own answer. The same file holds the change of the zone while a page is open, the two wrong settings, and the two places of batch 2 on the start page by name. The server's side alone is `backend/tests/test_site_time_2026_12_24.py`: CSV file, paper, workbook, names, the header on every account answer, and the places of batches 3 and 4 by name.

## 6. Looked at

Captures at 1366×768 and 1920×1080 with the host in UTC, the site in Seoul and the browser in New York; they are outside the repository.

- Operation page: `사진 분류 · 2026-12-24 06:08 (…) · 2026-12-24 06:08에 … 지정`. The time in the model's name and the time of the designation are the same clock.
- Inspection page: `2026-12-24 06:08 검사`.
- Administration, `백업`: all four times 06:08:00, and one sentence naming the zone.
- Administration summary with the notice for an empty and for an unknown zone: one or two lines in the header, nothing cut off. The tile then says `현장 시간대 · UTC` under a header that says the zone is not set; both are true, and the header explains it.

## 7. At the merge

Each hunk is small and in a commit of its own.

| File | Hunk | Branches that hold the file |
| --- | --- | --- |
| `backend/team_server.py` | in `TeamAccess.headers`, three lines added: `if path.startswith('/api/session/'):` … `h[site_time.HEADER] = site_time.zone_name()` | fx-linehard-1, rc-admin-1, ft-linetime-1, rc-explain-1, fx-evalinput-1, fx-evalsplit-1, fx-winline-1, ft-winclient-1 |
| `backend/api/v2/display_names.py` | the body of `local_timestamp`; now `return site_time.text(value, seconds)`, unreadable text returned unchanged | rc-astra-1 |
| `backend/api/v2/__init__.py` | one line after `model_timing_router`: `from .server_clock import router as server_clock_router; router.include_router(server_clock_router)` | ft-lineorig-1, ft-linetime-1, au-manual-a, ft-adminops-1, ft-upgradecmp-1, ft-evalsheet-1, ft-resultcounts-1, ft-labelask-1, ft-winclient-1, fx-classboard-1, fx-secondlabel-1, fx-labelio-1, fx-papers-1, and fx-sitezone-1 through its base |
| `backend/main.py` | one line before `logger.info("Vision AI Studio backend daemon initialized …")`: `from backend import site_time; site_time.warn_unset()` | rc-drift-1, ft-lineorig-1, rc-explain-1, fx-evalinput-1, fx-evalsplit-1, ft-adminops-1, ft-upgradecmp-1, ft-labelask-1, fx-classboard-1, fx-secondlabel-1, fx-labelio-1 |
| `web/src/messages.operation.ts` | line 481: ` (이 컴퓨터 시각)` removed | fx-linehard-1, rc-drift-1, rc-admin-1, rc-perf-1, rc-explain-1, fx-evalinput-1, fx-evalsplit-1, fx-deploy-1, ft-resultcounts-1, au-copy-1, fx-winline-1, ft-winclient-1 |
| `web/src/assistant/RunTimeline.test.ts` | line 1908: old `new Date(2026, 10, 16, 14, 20).toISOString()` new `'2026-11-16T05:20:00Z'` | ft-lineorig-1, rc-guard-1, fx-secondcheck-1, rc-astra-1, ft-resultcounts-1, au-copy-1, fx-undokeys-1, fx-lowwindow-1 |
| `web/src/api/session.ts` | import, and `learnSiteZone(res.headers.get('X-Modu-Site-Zone'));` | ft-winclient-1 |
| `web/eslint.config.js` | import, and `siteTime,` | ft-winclient-1 |
| `AdminSummary.tsx` | old `details.push(M.backup.timeZone(Intl.DateTimeFormat().resolvedOptions().timeZone));` new `details.push(siteZoneNote.short());`, and the import | au-manual-a, ft-adminops-1, ft-upgradecmp-1, ft-winclient-1 |
| `BackupCard.tsx` | old `{M.lead} {M.timeZone(Intl.DateTimeFormat().resolvedOptions().timeZone)}` new `{M.lead} {siteZoneNote.sentence()}`, and the import | ft-lineorig-1, au-manual-a, ft-adminops-1, ft-upgradecmp-1 |
| `WebhookPanel.tsx` | old `L.webhook.attemptTime(Intl.DateTimeFormat().resolvedOptions().timeZone)` new `L.webhook.attemptTime(siteZone())`, and the import | fx-deploy-1 |
| `useBoxEdits.ts` | old `d.toLocaleTimeString('ko-KR', …)` new `export const clockText = (d: Date) => siteText(d).slice(11);`, and the import | fx-labeledit-1 |
| `web/src/api/fake/line.ts` | old `startOfDay` with `setHours(0, 0, 0, 0)` new `const startOfDay = () => Date.parse(browserDay().start);` | fx-deploy-1 |
| `web/src/api/fake/setup.ts` | old `tomorrow3` with `setHours(3, 0, 0, 0)` new `new Date(Date.parse(browserDay().end) + 3 * 3_600_000).toISOString()`, and the import | au-manual-a, ft-adminops-1, ft-upgradecmp-1 |
| `web/e2e/field.spec.ts` | line 31: old `await page.evaluate(() => Intl.DateTimeFormat()…)` new `'Asia/Seoul'` | au-copy-1 |
| `web/e2e-http/backup-status.spec.ts` | line 175: old `'브라우저 시간대 · ' + zone` new `'현장 시간대 · ' + zone` | ft-adminops-1, ft-upgradecmp-1 |
| `apiTypes.ts`, `generated.ts` | generated; run both generators again after the merge | most branches |

From `AdminSummary.tsx` to `backup-status.spec.ts` these are the lines the coordinator allowed, eight of ten. `backend/main.py` and `RunTimeline.test.ts` are the ninth and the tenth; the line of `messages.operation.ts` was ordered by name.

## 8. Sentences for the manual and the update notes

Not changed here, because the manuals are held.

- `administrator.md` 583, 625 and 702, old `브라우저 시간대로 초까지 표시합니다`: `현장 시간대로 초까지 표시합니다`. Line 623, old `브라우저 시간대 기준 시각`: `현장 시간대 기준 시각`. `manual.test.ts` 2148 holds the old words and changes with them.
- `administrator.md` 833, old `승인 시각은 브라우저 기준으로 초와 시간대까지 표시합니다`: `승인 시각은 현장 시간대로 초와 시간대까지 표시합니다`.
- `auto-pass.md` 185, old ``가장 이른 기한`은 서버에 저장된 기한을 이 컴퓨터 시각으로 보여 줍니다`: ``가장 이른 기한`은 서버에 저장된 기한을 현장 시간대로 보여 줍니다`.
- `data-organize.md` 29, about the filter `가져온 날짜`, old `이 컴퓨터의 날짜로 세며`: `현장 시간대의 날짜로 세며`. I found this one in the second round.
- **These seven sentences are false from this batch on.**
- Where the manual explains the setting: `모든 화면, 보고서와 파일의 시각은 현장 시간대를 따릅니다. 다른 지역의 PC에서 접속해도 같은 시각이 표시됩니다. 현장 시간대는 서비스 환경 파일의 MV_TIMEZONE에 적으며, 바꾼 뒤에는 서비스를 다시 시작해야 합니다.` The words about reports are true for all of them after batch 3.
- Update notes: `화면의 시각이 접속한 PC의 시간대가 아니라 현장 시간대로 표시됩니다. 두 시간대가 다르면 이전과 다른 시각이 보이지만 기록된 순간은 바뀌지 않았습니다.` and `현장 시간대가 정해지지 않았거나 읽을 수 없으면 관리자 화면 위쪽에 안내가 표시됩니다.`

Sentences with `서버 시간대`, left as they are by the ruling, to become `현장 시간대` together: `messages.operation.ts` 1056, `messages.field.ts` 33, `messages.trends.ts` 36, `alert_mail.py` 223; `administrator.md` 262, 264, 332, 551; `auto-pass.md` 130; `pilot.md` 47. Until then a page can show both words for the same zone.

## 9. Left for later

- Batches 2 to 6 as listed in section 3. The clock of the start page's `생성` day and of the default project name (batch 2), of alert mails (batch 3) and of a bound that is only a date (batch 4) are held by tests that fail when they are repaired.
- `saved_model_name` does not recognise a time with an offset, so a model finished in an hour that exists twice keeps its old text after a change of the zone (batch 5).
- `messages.adminSetup.ts` 62 and 273 (`브라우저 시간대`) have no reader any more; the file belongs to other branches.
- The policy rows of the clock route can move to `access.py` and `route_policy.py` when those are free.
- The server and the browser each have their own edition of the zone data. Where a country has just changed its rule, an old browser can differ from the server by an hour. Asia/Seoul is not affected. Showing the server's text everywhere would remove it, which is more than these batches.

## 10. State at the end

Nothing of this branch runs on this machine or on the server; the working copy there is removed.

## 11. Second round

| Commit | Subject |
| --- | --- |
| `a1d049820` | The guard reads sourced shell files and the forms that hide the host's clock |
| `8f0979999` | The log of the server says once that the site has no zone |
| `d9a52a82b` | The deadline of the samples is told in the time of the site, as every other time |
| `dbe88ebde` | The unit tests run in a browser whose clock is not that of the site |
| `22add2c9c` | The list names the pages that fall back to UTC and the bounds of a download |

1. **The deadline of the samples.** The words ` (이 컴퓨터 시각)` are gone. `web/e2e-http/site-time.spec.ts` reads the operation page with three clocks: `표본 확인 대기 부품 2개 · 가장 이른 기한 2026-12-24 06:08`, and nothing about this computer. The test adds the deadline to the server's answer. The comment in `organize.ts` and the title of its test say the day of the site. Section 8 has seven false sentences: the four of before, the two named by the examiner, and `data-organize.md` 29.
2. **The unit tests run with the browser in New York** (`web/vite.config.ts`), and one test fails when the two clocks are the same again. Seven tests in four files failed at first:
   - *A place of the product that reads the browser's clock:* two tests in `web/src/api/trainingState.test.ts`, `11월 30일 생성` instead of `12월 1일 생성`. The place is `monthDay` in `web/src/api/http/mapping.ts`, already in the list with batch 2. Nine branches hold the file and the repair takes more than one line, so I did not repair it here. The expectation stays; the file sets its own zone with a note to remove that when the place is repaired.
   - *Tests that computed from the clock of the process:* three in `download.test.ts`, one in `organize.test.ts` and one in `RunTimeline.test.ts`. The instants are written with their offset now. The expected names and times are the same; the bounds of the day are written as midnights with `+09:00`.
   - *Not seen by this change:* a test that both makes and reads a time on the browser's clock passes in every zone. `defaultProjectName` in `format.test.ts` is one; its place is in the list with batch 2.
3. **The guard for scripts** reads every shell file under `deploy/` without an ending or with `.sh` or `.bash`, unless its first line names another interpreter. A test with a sourced file proves it. The server's rule has new forms, each with a sample: `None` as the zone (by position and by name), `utcnow()`, `utcfromtimestamp()`, a part of a time in an f-string (`f"{t.hour}"`, also with a calculation), `"{:%H}".format(t)` and `format(t, "%H")`. The product had one such place, `_quarter` in `operation_trends.py`, a key in UTC; it is entered as `stays`.
4. **`DownloadAction.tsx`** is in the list with batch 4, one entry for each of its two bounds. I also entered four places that show UTC, and name it, while the day of the server is not known: `OperationOverview.tsx`, `inputAlerts.ts`, `PassCopyNotice.tsx` and `ProjectSettings.tsx`, batch 2.
5. **An empty setting** writes one warning at the start: `MV_TIMEZONE is not set. Times are shown in the zone of the host (UTC). Set it in the service environment file and restart the service.` It is written in the start of the server, not where the module is loaded, so a restore or another command does not print it. One backend test (empty, blank, right and unknown name) and the browser test with a real server process hold it.
6. **This report** is corrected in sections 2, 3, 7 and 8.
7. **Runs:** below.

| What | Lane and run | Commit | Result |
| --- | --- | --- | --- |
| `test_site_time_guard.py`, `test_site_time_2026_12_24.py`, `test_display_zone_2026_12_19.py` | `mvg pytest`, 51489288578 and again 51492410654 | `dbe88ebde`, `dd6a4ba63` | 97 passed both times |
| `web/e2e-http`: `site-time`, `backup-status`, `admin-setup`, `operation-samples` | `mvg http`, 51489679251 | `dbe88ebde` | 27 passed, 1 skipped |
| Type check, lint, unit tests, build | `mvg web`, 51490723446 | `dd6a4ba63` | success |
| `web/e2e`: `admin-setup`, `clock-independence`, `field` | `mvg browser`, 51491393943 | `dd6a4ba63` | 31 passed |
| `web/e2e-team/admin-setup.spec.ts` | `mvg team`, 51492813949 | `dd6a4ba63` | 13 passed, 1 failed |
| The three backend files; type check; lint; all unit tests | `mvr` | the working tree of `dbe88ebde` | 97 passed; clean; 2,090 passed in 208 files |
| Four backend files that start the application (`test_team_operational_storage.py`, `test_team_server.py`, `test_team_relocation.py`, `test_labeling_loop_composition.py`) | `mvr` | `dbe88ebde` | 35 passed |
| `web/e2e-http`: `site-time`, `backup-status`, `operation-samples` | `mvr` | `dbe88ebde` | 16 passed |

From `dbe88ebde` to `dd6a4ba63` only this report and the list of exceptions changed.

The failure of the team lane is the one of the first round, `관리자: 요약은 서버의 계정·백업·사전 학습 상태와 같고, 구성원은 승인 정보를 읽기만 한다`: the hosted machine has pretrained files switched off, so the page shows another sentence at line 560. I did not repeat this file on the development server. `backup-status.spec.ts` exists only in `web/e2e-http`, so it ran in the `http` lane and not in `browser`. The whole backend suite, the rest of `web/e2e-http` and of `web/e2e`, and new captures were not run or made in this round.
