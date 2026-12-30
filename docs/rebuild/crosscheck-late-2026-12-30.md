# Late requests and label meaning · 2026-12-30
**Do not sign.** A new defect and a corrected test defect both received OK under the open fixture.
Joint tree `90cb2ecc0e` · 5 MAJOR, 10 MEDIUM, 2 MINOR. The shipped automatic pass and line switches are off. Draft loss also affects the closed release.

Server paths are relative to `backend/api/v2` and reading paths to `web/src/screens/reading` unless qualified. Test names omit `test_` in `backend/tests/test_crosscheck_late_2026_12_30.py`. All numbered server cases are strict expected failures.

| ID | Severity | Place | Input | Answer | Required | Evidence |
|---|---|---|---|---|---|---|
| Q1 | MAJOR | label_names.py:190–191, classification_gate.py:93–97 | Legacy catalogue has two defect classes with the same NFC text. Only the first has training data. Add a photo to the second. | OK, no new-class hold. Both map to one key, even if both resemble good (same NUL suffix). | Require the active model to know this distinct class before any pass. | another_defect_class |
| Q2 | MEDIUM | routes.py:1797 | Good is normal and good is a separate defect. Send good with expectedNormal=false. | 409 label_role_changed, current=true. | Accept the correct role and reject true. | destination_agrees_with_verdict |
| Q3 | MEDIUM | verdict.py:65–69, inspection_region.py:341 | Only NFC 정상 registered, NFD model output with no other owner | Verdict finds no good class while evaluation calls it good. | Use one answer, conservatively hold if uncertain. | one_spelling |
| Q4 | MEDIUM | project_removal.py:151–171, routes.py:1059–60 | Log append raises OSError, or truncate the only deletion line. Restart and resend. | Complete deletion, then HTTP 201 with the deleted project ID in both cases. | Preserve a durable receipt or refuse replay. | lost_project_record |
| Q5 | MEDIUM | defect_book.py:200–208 | Same member and number, NG then 점 | Looks in second class only, adds another reference. | 409 on changed input. | reference_number_changes_class |
| Q6 | MEDIUM | defect_book.py:196–208 | Delete the class and definition, retry before restoring the label | Missing class 404 masks the deleted receipt. | 410 naming the deleted reference. | reference_class_gone |
| Q7 | MEDIUM | routes.py:1292–99 | Same files and number from another member after upgrade of a bare import receipt | Same job ID, idempotentReplay=true. No write on behalf of the other member shown. | Separate jobs by owner. | same_legacy_import |
| Q8 | MEDIUM | routes.py:67,1514 | 500 newer keyed imports anywhere in that project, then retry oldest | New job adds the same two photos again. | Keep a used number or state the limit and refuse expired retries. | evicted_import (seeded intervening entries) |
| Q9 | MAJOR | input_answers.py:81–97,202–225 | Restore a whole earlier BASE row after a good test photo becomes a defect. Change a different photo's revision. | REVIEW becomes OK. The incremental count accepts zero while a full recount finds one. | Detect that it predates the edit and recount one changed label. | previous_base |
| Q10 | MEDIUM | routes.py:4703–13, evaluation_jobs.py:612 | Retry completed reevaluation after deleting a nonactive model | Old rankingAllowed result with no deletion indication. Purge clears kept, not receipts. | Refuse or identify deleted model. | removed_model_receipt (scorer stub, deletion mark and forget) |
| Q11 | MEDIUM | unseen_comparison.py:626, evaluation_jobs.py:90–104 | Retry same key with new unseen revision | 409 idempotency_conflict. | Recompute as for ordinary comparison. | new_unseen_revision (scorer stub) |
| Q12 | MEDIUM | evaluation_jobs.py:104–109 | Retry failed job, including one interrupted by restart | 202 running, waiting, even though polling reports failed. | Report failure or start another attempt. | failed_receipt |
| Q13 | MAJOR | web/src/screens/reading/useDraft.ts:107–113,177,276 | Two tabs edit offline, or a closed tab’s delayed save resolves after another tab saved locally | One shared slot, last writer wins. A drawing disappears despite browser storage success. | Preserve both pending edits or warn before replacement. | crosscheckLate.test.tsx, two Q13 cases |
| Q14 | MAJOR | useDraft.ts:181,256–63,276–294, DraftSaveLine.tsx:24–32 | Load online, fill storage, lose connection, edit then leave before reply | Only ‘서버에 저장하는 중…’ shown. Flush fails after exit and region disappears. | Warn immediately when local write fails until server confirms. | web Q14 |
| Q15 | MAJOR | useDraft.ts:135,155–159,207–211 | Offline, clear regions then draw a new one. Neither PUT arrives. Another device independently clears regions. Reopen. | The matching empty list in sent is taken as proof of ownership. The offline drawing replaces the newer empty revision without asking. | Require a confirmed revision or choice. | web Q15 |
| Q16 | MINOR | scripts/ci/related_checks.py:67–76 | Add sample_test.py with a pytest case | No backend matrix file. | Include both default pytest patterns or enforce the narrower convention. | suffix_file |
| Q17 | MINOR | scripts/ci/suite.py:55–59,91–106 | import backend.tests.support as support and skipif(not support.ENGINE) | Engine job misses the file. Guard repeats the same incomplete scan. | Schedule it with engine. | module_import |

## A · Names and verdicts

Q1 uses 균열 and its NFD form as two defects, then 정상 as good with NFD and a partly decomposed form as two separate defects. Both tests use the original reader’s synthetic three-class model record, score 1 for good, cutoff 0.91 and simulated field evidence. The extra defect label was empty at training and the newly labelled picture went through the real predict endpoint. A fresh training rejects ambiguous populated classes (training_preparation.py:197), so these cases need old data.

Recorded spelling wins both ways in the stable sorted list. Outer spaces are cleaned, inner spaces and full-width letters differ, and a logged rename maps to its owner. A single distinct twin holds a model that lacks it. The gate relies on the active model’s class list alone (designation.py:1755–69). A different model's class list cannot clear that check. Training comparisons, evidence, later measurements and report policy now use the distinction for one good and one defect. The report’s saved role comparison uses it too. Besides Q2–3, label_requests.py:391 conservatively groups lookalikes for pending confirmations and missed_evidence.py:1155 compares historical good keys. For the original two-label move, the results API requires evaluation for changed labels, supplies no current evaluation and report_tables.model_rows suspends passes with zero OK rows. Later saved evaluations are checked against evaluationInputs at model_binding.py:340. I did not independently generate a second evaluation, render a report or replay an exported file.

## B · Late requests

Traced one_press and raw header consumers. Creation uses actor and request kind, with per-project storage except project creation itself. Snapshots and references keep usedRequests in metadata, training keeps training_keys and deleted jobs, inspections consult archive IDs after ledger lookup. No age expiry found there. The log plus renamed folder handles interruption before logging if the folder survives. The log and catalogue are listed for backup. After a real backup and restore the deleted project and deleted snapshot both gave 410 while the same snapshot key in another project returned its own live snapshot. Older deletions without receipts stay outside the repair.

Other consumers include training search (username), OCR, enhancement, prelabel, drafts, smart labeling, sheets, reports, measurements, acceleration, copy, upgrade check and evaluation jobs. Line requests have their own ledger. Only selected routes were replayed. A missing usedRequests map also looks empty (one_press.py:71). No protection against loss of an entire valid record was apparent.

## C · Kept counts

The proof covers the row name and exact serialized answer, including form, tallies, manifest keys and whatever context was stored. A changed digit, broken proof or another row name is rejected. It does not bind the live photos, current label text, change journal, project identity or commit. Byte-for-byte transfer to another database passes the loader. Reuse of an individual tally still needs a matching manifest digest and name history. Q9 requires a partial recovery or comparable row substitution. It does not arise from an isolated bit flip.

## D · Corrections and replay

asked_now reads one transaction. Cases cover unchanged data, label, split, normal revision, region, threshold, class list and deletion. It also includes photo revision, group, reviewed, file digest, calibrations and rename history. Annotation changes rely on revision bumps. Defect-book prose is outside the score. Field comparisons add live holdout truths. The newest 200 receipts plus running work survive cleanup. Unseen carries a digest of model bindings, settings and candidate content including labels (unseen_comparison.py:300–304). Its replay returns a revision only, with displayed numbers checked separately. Q10–12 concern replay responses. No operating pass was demonstrated there.

## E · Reading drafts

The hook compares server revision and local origin, offers both choices for a different unseen body and exposes failure after a refused local write while already offline. ReadingData and ReadingTrain use the same save line for conflict and loss. Cases use independent hook instances, shared browser storage, simulated requests and the real rendered notice, following the author’s harness. No actual browser was launched. Other devices here use the same account, since storage and the server draft are per owner.

## F · Other changes

Q16–17 are synthetic discovery counterexamples. No present missing file was established. Direct and imported from-style markers in the author's examples are followed. Inspection status removes copies before expanding the recipe (inspection.py:2666,2834), while the copy handler reads the stored receipt directly. No page or script reading that response field found. RuntimeError during space worker start releases the reservation for the next request and returns the previous notice or none.

Upgrade changes classify usedRequests as records (backend/upgrade_changes.py:180,427), so no specific administrator notice for lost replay protection. Snapshot changes are listed separately by backend/upgrade_return.py:840–905 and defectBook is a compared setting. Form 2 caches are disposable. A normal return restores the kept pre-update data, so the earlier server reads its own format. Running old code on newer live data would ignore new tombstones and look up bare import keys. No binary downgrade performed.

## G · What the repair tests establish

Compared the original three probes at `6b117330b0` with `3745589be0`. Only the decorators changed. Each still demands an initial OK control and final REVIEW for the challenged photo, using a synthetic classifier and field evidence. Explicit opening preserves that question. REVIEW alone can pass for another reason. For example the twin move also introduces an unlearned class. The independent result/report case therefore checks the changed-label reason.

The label matrix omits the unlisted spelling when testing the verdict and never uses two distinct lookalike defects. The interrupted deletion test raises outside write_record instead of failing its append, its damaged line has a valid twin, and the class test restores the name before retry. Old import tests change the files for the second member. The byte test samples offsets and swaps row names, never complete older rows. Comparison tests change a label list only. Draft cases allow unannounced loss before an answer (useDraft.cases.test.ts:188–195), never overlap two active tabs, and trust matching sent content. CI examples all use from-import syntax. The copy and space cases directly check their original failures.

## Verification record

Development server only, one mvr invocation at a time. The first shell lacked a python command and collected nothing. Using the configured interpreter, `-m pytest -q -rx --tb=short backend/tests/test_crosscheck_late_2026_12_30.py` at `a8e39ef42` (start load 47.98) gave 8 passed, 15 xfailed, 0 skipped and 1 failed. `backend/tests/test_crosscheck_late_2026_12_30.py::test_reference_class_gone` hit 409 class_in_use during setup. The sequence fixture can put a photo in that class. I switched to a fresh empty class.

Final backend file at `c4cbcde14`, same command with `-s -p no:mv_free_apps` (mvr start load 44.15) gave 8 passed, 16 xfailed, 0 skipped and 0 failed. Q6 then reached the intended 404. The fixture changed between runs, so no plugin effect can be inferred. No full backend suite, hosted checks, physical equipment, actual training or browser runs. Only review files changed.

Web file at `a18536adc`, mvr start load 43.52, `cd web && npm ci --no-audit --no-fund --prefer-offline && npm test -- src/crosscheckLate.test.tsx --reporter=verbose` gave 1 passed, 4 expected failures, 0 skipped and 0 failed. Both tabs showed saved. Only the right-hand addition survived. In the delayed-response case the earlier tab's copy replaced the later edit. The ordinary conflict control waited for a choice.

The test shells, pytest, dependency install and Vitest all exited. A process check by checkout directory found only the checking shell. No detached jobs or services were started, nothing remained to stop, and `mvr --drop` removed the checkout and temporary directory.
