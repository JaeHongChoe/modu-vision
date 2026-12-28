# Backups and the database files of the server: what is copied, how, and what a running writer does to it

Report of 2026-12-24 for row R34. The trunk is `JaeHongChoe/int-20261222` at `c29e95103`. The branch adds one test,
`backend/tests/test_backup_while_writing_2026_12_24.py`, and this report. No product code is changed.

## 1. The finding

A backup copies two kinds of database file through SQLite: `assistant/assistant.sqlite` and every project's
`line-decisions.sqlite`. All other database files are read as plain files, with their journal read at another moment.
If somebody commits to such a file while it is being read, the backup is not sound. **Eleven of the thirteen stores that
a small installation has after a short use fail this way.** The two that go through SQLite are always whole.

| Store that fails | Journal mode of the product | Failed without any help, rounds of 5 |
| --- | --- | --- |
| `accounts/accounts.sqlite` | rollback journal | 3 |
| `inspection-folders.sqlite` | rollback journal | 3 |
| `line-keys.sqlite` | write-ahead log, kept open | 0 (see below) |
| `projects/.context.sqlite3` | rollback journal | 1 |
| `projects/dataset_index.sqlite3` | write-ahead log | 3 |
| `projects/*/v2/catalog.sqlite` | rollback journal | 1 |
| `projects/*/v2/upload-receipts.sqlite` | rollback journal | 4 |
| `projects/*/v2/label-drafts.sqlite` | rollback journal | 1 |
| `projects/*/v2/reading-drafts.sqlite` | rollback journal | 2 |
| `state/jobs/ledger.sqlite3` | write-ahead log | 3 |
| `state/resource_leases.sqlite3` | write-ahead log | 3 |

What a failure looks like:

- The backup ends with `FileNotFoundError` for a `-journal`, `-wal` or `-shm` file that was there when the folder was
  listed and gone when it was to be read. This is the failure that `rc-drift-1` met with `drift-watch.sqlite`.
- The backup succeeds, the restore succeeds and reports that everything matches, and the restored store holds one row of a
  transaction without the other. Nothing tells the person who restores. This is the serious one.
- For the accounts and the photo list, the backup or the restore sometimes notices and refuses.

**How much this matters today: little, but not nothing.** The product stops the service before every backup (section 2),
so the server is not writing. One product command does write without the lock that keeps server and backup apart:
`python -m backend.accounts_cli --unlock`, which the manual tells the administrator to run on the server
(`docs/manual/administrator.md:80`). Run at the moment of the nightly backup, it writes `accounts/accounts.sqlite`. The
time in which that hurts is very short.

### The smallest change I would make

1. Give `accounts/accounts.sqlite` an entry in `SECRET_STORES`. It is the one store with a writer that can really meet a
   backup.
2. For the other ten, one rule instead of ten entries: `_archive_tree` copies every database file through
   `_scrubbed_copy`, with an empty list of statements unless `SECRET_STORES` names some. A store that a later branch adds
   is then right without anybody remembering it.

I tried the entries, not the general rule. With an entry for each of the eleven stores, in a scratch copy of the test on
the development server, all eleven cases pass (section 6). On the trunk an entry needs a non-empty value, because the
code asks `if statements`; the form `()` works only with the three `is not None` conditions of `rc-drift-1`.

Two things to look at before the change, both read in the code and not tested:

- `VACUUM INTO` may number the rows of a table anew if the table has no integer primary key. The job ledger uses such
  numbers as positions in its list of events (`backend/engine/job_store.py:355` to `375`), and the folder registry, the
  line keys and the accounts use them to shorten their audit lists.
- The copy lies uncompressed in the backup folder for a moment, so the largest photo list needs that much more free space.

The decision is the coordinator's. Until then the eleven cases are strict expected failures: when a store is repaired,
its case passes, the run reports that as a failure, and the entry has to leave the list `PLAIN` in the test.

## 2. When the product makes a backup, and what the manual promises

| Way | What it does with the service |
| --- | --- |
| `deploy/backup ARCHIVE` | Does not stop it. `team_restore` waits up to 30 seconds for the lock on the data folder, which the server holds as long as it runs, and then refuses. I started its command beside a running server, with the wait set to zero: it was refused. |
| `deploy/backup --stop-service ARCHIVE` | Stops the unit, makes the backup, starts the unit again. |
| `deploy/backup-scheduled`, from the timer at 03:00 | Uses `--stop-service` (line 16). |
| `deploy/upgrade` | Stops the service (line 71), then makes the backup (line 82). |
| A page | On the trunk no page makes a backup. On `ft-upgradecmp-1` the administrator has a button (`backend/api/v2/server_care.py:370`). It starts the unit of the timer, so the service is stopped as well. |
| `/project/backup`, the older export of one project | Runs beside the server, but is a separate mechanism that takes its own SQLite snapshots. It is not covered here. |

The manual says the same: back up in a maintenance period (line 735 of `docs/manual/administrator.md`), the service is
interrupted during a backup (line 740), and a manual backup is made with the service stopped (line 743). It promises
nothing about a backup beside a running service, so the finding contradicts no promise.

`team_restore.backup` itself takes no lock. The lock is taken by its command line. The test calls the function, because
the command would refuse.

## 3. Every store on the trunk

"After the run" says whether the small installation of the test has the file. Those are the stores that were tested. The
others need a model, a training or an older version; for them the way of copying is read from the code.

| File | Written by | After the run | Copied |
| --- | --- | --- | --- |
| `assistant/assistant.sqlite` | `assistant/runtime.py` | yes | through SQLite |
| `projects/*/v2/line-decisions.sqlite` | `api/v2/decision_records.py` | yes | through SQLite |
| `accounts/accounts.sqlite` | `engine/shared_accounts.py` | yes | plain |
| `inspection-folders.sqlite` | `api/v2/inspection_folders.py` | yes | plain |
| `line-keys.sqlite` | `api/v2/line_keys.py` | yes | plain |
| `projects/.context.sqlite3` | `contracts/context.py` | yes | plain |
| `projects/dataset_index.sqlite3` | `engine/dataset_index.py` | yes | plain |
| `projects/*/v2/catalog.sqlite` | `api/v2/photo_pages.py` | yes | plain |
| `projects/*/v2/upload-receipts.sqlite` | `api/v2/receiving.py` | yes | plain |
| `projects/*/v2/label-drafts.sqlite` | `api/v2/label_drafts.py` | yes | plain |
| `projects/*/v2/reading-drafts.sqlite` | `api/v2/region_drafts.py` | yes | plain |
| `state/jobs/ledger.sqlite3` | `engine/job_store.py` | yes | plain |
| `state/resource_leases.sqlite3` | `engine/shared_scheduler.py` | yes | plain |
| `projects/.v2-training-times.sqlite` | `api/v2/durations.py` | no | plain |
| `projects/inspection_run_index.sqlite3` | `api/routes_inspections.py` | no | plain |
| `projects/*/v2/acceleration.sqlite` | `api/v2/acceleration.py` | no | plain |
| `projects/*/v2/evaluation-jobs.sqlite` | `api/v2/evaluation_jobs.py` | no | plain |
| `projects/*/v2/training-requests/*.sqlite` | `api/v2/training_preparation.py` | no | plain |
| `projects/*/v2/inspections/*/run.sqlite` | `api/v2/inspection.py` | no | plain |
| `projects/*/inspection_history.sqlite3` | `api/routes_inspections.py` | no | plain |
| `projects/*/configuration_changes.sqlite3` | `engine/config_audit.py` | no | plain |
| `projects/*/model_deployments.sqlite3` | `api/routes_model_deployments.py` | no | plain |
| `projects/*/reports/comparison_jobs.sqlite3` | `engine/comparison_jobs.py`, `engine/evaluation_history.py` | no | plain |
| `projects/*/delivery/observability.sqlite3` | `engine/observability.py` | no | plain |
| `projects/*/.retention/retention.sqlite3` | `engine/artifact_retention.py` | no | plain |
| `projects/*/fleet/agents.sqlite3`, `projects/*/delivery/operator_reviews.sqlite3`, `projects/*/runtime_service/runtime_deployments.sqlite3`, `projects/*/runtime_service/state/inspection_service.sqlite3` | earlier versions; now only read | no | plain |

Not data of a team server: `registrations.sqlite3` and `backup-jobs.sqlite3` belong to the app for a single computer, and
the project export makes temporary copies that it removes. `Thumbs.db` comes from an operating system.

## 4. Names that the waiting branches add (part A)

I ran the reading of `ft-upgradecmp-1` (its names test, at `972d20487`) over the trunk and over the 154 branches that were
not in the trunk at 07:05, on the development server in scratch copies. No branch was changed. On the trunk its list
misses nothing. At 07:29 I searched all unmerged branches again for names of database files only: no new name.

"In" means: add the name to the list of that level in `backend/team_contents.py`. "Out" means: add it to `LEFT_OUT`.

### Database files

| Name | Level | Waiting branches | Where the code names it | Proposal |
| --- | --- | --- | --- | --- |
| `anomaly-score-maps.sqlite` | v2 | `rc-explain-1`, `rc-perf-1`, `fx-evalinput-1`, `fx-evalsplit-1` | `backend/api/v2/anomaly_scores.py:15`, opened in 22 | **In.** It keeps the digest of each score map of earlier evaluations. Without it a changed map would be accepted as the first one. **No branch lists it, not even the rehearsal of the whole merge.** |
| `drift-watch.sqlite` | v2 | `rc-drift-1` | `backend/api/v2/drift_gate.py:30`, opened in 51 | **In**, and its entry in `SECRET_STORES` stays (section 5). |
| `photo-pixels.sqlite` | v2 | `ft-evalsheet-1`, `ft-resultcounts-1`, also `fx-papers-1`, `ds-timebasis-1`, `vw-live-3` | `backend/api/v2/evaluation_newness.py:42` (38 on the other four) | **In.** For a photo of which no original was kept it cannot be made again. |
| `line-timing.sqlite` | root | `ft-linetime-1` | `backend/line_timing.py:38`, opened in 385 | **In.** Measurements that cannot be repeated. |
| `shown.sqlite` | v2 | `rc-guard-1`, `fx-secondcheck-1`, `fx-lowwindow-1`, `fx-undokeys-1`, also `fx-stagepages-1` | `backend/api/v2/shown.py:46`, opened in 80 | **In**, as in the rehearsal. Losing it only means that a photo has to be opened again before a pass. |
| `index.sqlite` | inside `v2/line-originals`, which is kept whole | `ft-lineorig-1` | `backend/kept_line_photos.py:38`, opened in `backend/api/v2/line_originals.py:110` | **In**, through the folder `line-originals` below. |

### Other files and folders

| Name | Level | Waiting branches | Where the code names it | Proposal |
| --- | --- | --- | --- | --- |
| `evaluation-sheets` | v2 | `ft-evalsheet-1`, `ft-resultcounts-1`, also `fx-papers-1`, `ds-timebasis-1`, `vw-live-3` | `backend/api/v2/evaluation_sheets.py:83` (80 on the other four) | **In.** Written once and kept as evidence. |
| `line-originals`, `line-passes` | v2 | `ft-lineorig-1` | `backend/kept_line_photos.py:39`, `backend/api/v2/lifecycle.py:325` | **In.** That branch decides itself, photo by photo, which automatic passes stay out. |
| `deleted-projects.jsonl` | projects | `ft-lineorig-1` | `backend/api/v2/project_removal.py:42` | **In.** The only record of a deleted project. |
| `upright` | v2 | `fx-evalinput-1` | `backend/api/v2/model_manifests.py:23` | **In.** Training inputs use these copies. |
| `photo-orientation.jsonl` | v2 | `fx-evalinput-1` | `backend/api/v2/evaluation_orientation.py:51` | **Out**: progress of a check that is removed at its end and starts again without it. |
| `.server.lock` | projects | `rc-drift-1`, also `ds-driftgate-1`, `ds-driftsimple-1` | `backend/server_lock.py:21` | **Out**: a lock of a running server; made only on Windows. |
| `.team-restore-awaiting.json` | root | `fx-deploy-1` | `backend/team_restore.py:29` | **Out**: the mark of a restore that waits for an answer. The backup of that branch does not refuse such a folder; its author should say whether it should. |
| `.spool` | inside an inspection | `rc-explain-1`, `rc-perf-1`, `fx-evalinput-1`, `fx-evalsplit-1` | `backend/api/v2/watch.py:90` | Already kept with its folder, and needed: it holds received photos that are not judged yet. Name it under `INSIDE` in the names test. |
| `*.scores.npy` | inside a model | `ft-regionalign-1` | `backend/engine/getitune_adapter.py:309` writes, `backend/api/v2/training_options.py:1245` reads | Already kept. Name it under `INSIDE`. |
| `classifier.onnx`, `best_model.pt` | inside a model | `fx-evalinput-1`; the first also `rc-explain-1`, `fx-evalsplit-1` | `backend/api/v2/evaluation_orientation.py:133` and `142` (99 on the other two) | Already kept. Name them under `INSIDE`. |
| `.*.part` | inside `line-originals` | `ft-lineorig-1` | `backend/api/v2/line_originals.py:421` | A half-written photo; the code clears it up. Name it under `INSIDE`. |
| `aside`, `names`, `newer.json`, `plan.json`, `present`, `stores` | the scratch folder of the older return tool | `au-manual-a`, `ft-adminops-1` | `backend/team_rollback.py:45` to `50` | Nothing to do if the return tool of `ft-upgradecmp-1` replaces that one. Its `last-return.json` lies in `backups`, which is left out already. |

`.rename-*` and `classifier-cam.onnx` appear only on old review branches that do not wait for the merge.

What this reading cannot see: a name made only of variables, such as `ref + ".sqlite"` for the training requests; folder
names in `backend/engine`, of which it reads only the databases; and a name that is in the list, but at another level.

## 5. For the builder of turn 17 (part C)

| Store | Trunk | `ft-upgradecmp-1` | `rc-drift-1` | After both are merged |
| --- | --- | --- | --- | --- |
| `assistant/assistant.sqlite`, `line-decisions.sqlite` | through SQLite, secrets removed | the same | the same | unchanged |
| `drift-watch.sqlite` | does not exist | not in the list: **no backup would hold it** | through SQLite, entry `()` | name in `V2`, entry `()` in `SECRET_STORES`, and the conditions below |
| `inspection-folders.sqlite` | plain | plain, in the list | plain | `rc-admin-1` copies it through SQLite and suspends the permissions in the copy; that entry stays |
| `inspection-copies.sqlite` | does not exist | plain, in the list | does not exist | plain, unless the coordinator decides on section 1 |
| the other ten stores of section 1 | plain | plain, in the list | plain | the same |
| the stores of section 3 that the run does not reach | plain | plain, in the list or inside a folder that is kept whole | plain | the same |
| the new names of section 4 | do not exist | not in the list | do not exist, except `drift-watch.sqlite` | each in the list or in `LEFT_OUT` |

What has to hold after the merge:

1. **The three conditions of `rc-drift-1` have to survive in `_archive_tree`.** `ft-upgradecmp-1` still has
   `if statements and ...` and `... and _secret_store(...)`. An empty entry `()` counts as "no" there. If the entry is
   merged without `is not None`, the drift watch's store is silently copied as a plain file again.
2. The entry `"drift-watch.sqlite": ()` stays. The rehearsal of the whole merge (`int-rehearsal-1` at `45da12d5c`) does
   not have it: that rehearsal was made before the entry existed (`96dcdb50c`). Do not take `SECRET_STORES` from there.
3. Every name of section 4 is in the list or in `LEFT_OUT`. `anomaly-score-maps.sqlite` is missing in the rehearsal too.
4. `ft-upgradecmp-1` records a SHA-256 of every plain store and reads the file a second time for the archive. By the code,
   a commit in between makes the later restore refuse the whole backup. That is better than a silent half transaction,
   but it is noticed only at the restore. I did not run this.
5. **The new test will ask for a case for every new store that a short run creates.** Its last test compares the files on
   disk with its cases and says what to add: a line in `THROUGH_SQLITE` or `PLAIN`, and a way to open the store. Expect
   this after the merge for stores such as `drift-watch.sqlite`.

## 6. The test, and what ran

**How it works.** A small team server runs in its own process: three projects, eight photos, a label, a folder
registration, a line key, a decision. It stops, and that process then writes to one store at a time, through the
product's own opener, in small transactions of two rows at the two ends of the file. Three times,
`team_restore.backup` makes an archive meanwhile and `team_restore.restore` restores it into a new folder. The restored
store must pass `pragma integrity_check`, hold both rows or none of each transaction, hold everything that was committed
before the backup began, and have no gap.

A round counts only if the writer committed during the backup. Otherwise it is repeated, and after eight attempts the
case fails as "not proven", which is not an expected failure.

**What I had to arrange.** Whether a commit falls into the few milliseconds in which a file is read is chance: without
help the stores failed in 0 to 4 rounds of 5, and a strict expected failure must fail every time. So the test holds the
archive when half of the store has been read, until the writer has committed more. A larger file or a slower disk does
the same by itself. The writer also makes three larger transactions in that wait, because a write-ahead log reaches the
file only after about 1000 pages. **For `line-keys.sqlite` the failure was seen only with this arrangement**: 13 of 13
rounds without it were whole.

**The test fails when it should.** Two scratch copies on the development server, never committed and removed afterwards:

- With the SQLite copy of the assistant's store switched off, its case fails:
  `NotWhole: the backup ended with an error: FileNotFoundError: ... assistant.sqlite-journal`. With it switched off for
  all stores, the case of the decision store fails too: `the restore refused the backup: ValueError: 재확인 필요 · 복원한
  결정 기록 파일 SHA-256 불일치`. That one is the product's own check noticing that a hash is missing.
- With an entry in `SECRET_STORES` for each of the eleven stores, all eleven cases are reported as `XPASS(strict)`.

| Where | What | Result |
| --- | --- | --- |
| Hosted lane, run 51452410755, commit `89620fc69` | the new test file | 3 passed, 11 expected failures |
| Hosted lane, run 51453640406, commit `8e6571c6d`, the last one of the test | the new test file | 3 passed, 11 expected failures |
| Development server | the new test file, before the first commit | 3 passed, 11 expected failures, 38 seconds |
| Development server | the new test file, commit `8e6571c6d`, the last one of the test | 3 passed, 11 expected failures, 55 seconds beside other work |
| Development server, scratch copies | the two demonstrations above | 1 failed; 2 failed and 1 passed; 11 failed and 3 passed. All failures intended. |
| Development server, scripts | three explorations: 8, 5 and 4 rounds for each of the 13 stores | figures in section 1 are from the second |

**One thing I could not explain.** In the first exploration, with a writer that hardly paused, one of eight backups of the
decision store ended with `OperationalError: database is locked`. Twenty-five more rounds with the same writer did not
repeat it. The likely place is the count of decisions before the archive, which waits five seconds for the store; I did
not catch it in the act. The writer of the committed test leaves the store free half of the time.

**Not reached.** The stores marked "no" in section 3 were not written during a backup. Only one store is written at a
time, not several. The server itself is stopped while its stores are written. The new test did not run on
`ft-upgradecmp-1` or `rc-drift-1`; section 5 is read from their code. The whole backend suite was not run.

**Running time.** With all eleven stores repaired, no case ends early and the file takes longer: 105 seconds on the
development server with a second run beside it. `ROUNDS = 2` in the test would shorten that.

**The names test.** Before the brief was corrected I had written a test of names: 717 lines, 6 of its 7 tests passing on
the development server, the seventh failing on a mistake in a test string. None of it is on the branch. No test on the
trunk or on `ft-upgradecmp-1` covers a backup beside a writer. The nearest is
`backend/tests/test_review_verdict_third_2026_12_19.py`, around line 250: one reject made during one backup.
