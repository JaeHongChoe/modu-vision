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

## Second reading: the drafts — **Do not sign Q13–Q15**

Joint head `5d3d80eb06`. Paths below start in `web/src/screens/reading` unless qualified. Five MAJOR and five MEDIUM findings, including the known mixed-version loss. The original four regressions pass. The focused cases are in `web/src/crosscheckLate.test.tsx`.

| ID | Severity | Place | Input | Answer | Required | Evidence |
|---|---|---|---|---|---|---|
| Q18 | MAJOR | useDraft.ts:460–477, 164–172, 403–415 | Two pending drafts. Edit the displayed one with storage full, preview the other, free space, edit that one, leave before choosing. | The first edit lives only in the choice list. The new write sets kept=true without storing that list. The warning and leave guard disappear and the first edit is lost. | Persist all unchosen edits or keep the guard until the person chooses. | Q18, both warnings gone after recovery |
| Q19 | MAJOR | useDraft.ts:178–187, 225–237, 316–345 | A fails to send a clear, draws again offline and closes. B independently clears the same draft online. Reopen. | B's receipt advances A's base by matching the clear in A's sent list. The older drawing replaces B's new empty draft automatically. | Only a receipt for A's actual edit chain can authorize its continuation. | Q19, two writers |
| Q20 | MAJOR | useDraft.ts:377–391, 432–448, 320–345 | Offline A adds, B clears. A reconnects and picks the server's original region. Deliver the storage event to B, close both, reopen. | B restores the discarded clear with unchanged base. Reopening silently removes the chosen region from the server. | Retain the choice or ask again before the clear can run. | Q20, real listener with synthetic event |
| Q21 | MEDIUM | useDraft.ts:434–448 | Change the server on another device while the picker is open. Select the server draft. | Shows the old region and claims another PC will see the same. The server holds a different region. | Recheck the revision or say that this is an earlier copy. | Q21, rendered line |
| Q22 | MAJOR, known | b8c357bfea^ domain/reading.ts:309–323 and useDraft.ts:113–114, 177 | Close two new offline drafts. An old tab opened before upgrade finishes saving a copy in the same slot. | Both pending branches disappear without notice. | Keep incompatible writers separate or retire old tabs before taking new edits. | Q22, simulated old-format write |
| Q23 | MEDIUM | useDraft.ts:472–477, DraftExitGuard.tsx:18–34 | Block writes after two drafts are stored. Preview the other without editing. | Warns of loss and arms both exit prompts. Both drafts survive unchanged. | A failed reorder alone puts no drawing at risk. | Q23, refused write and reopen |
| Q24 | MEDIUM | ReadingTrain.tsx:173–211 | Save fails after a successful local write. | Training omits the failure and retry button shown on Data. | Tell the operator that only the browser holds the change and offer retry. | Q24, rendered training screen |
| Q25 | MEDIUM | ../TeamSession.tsx:269–284, 402–465 and useDraft.ts:355–375 | Storage refuses an edit, then session expiry removes the workspace. | The existing line warns of loss. There is no leave question. Cleanup cannot send after expiry. Signing back in restores the old draft. | Preserve same-user recovery through forced exits or warn in time to save before expiry. | Q25, component path by inspection and direct cleanup with rejected save |
| Q26 | MAJOR | useDraft.ts:309–311, 338–345, 272 | Server copy expired. A waits for GET. B edits the browser copy offline and closes. A receives empty GET, then edits. | A uploads B's drawing without displaying it, claims saved and then replaces it with A's stale view plus the new edit. B's region is gone. | Display what was adopted or recheck intervening edits before saving. | Q26, delayed GET |
| Q27 | MEDIUM | useDraft.ts:192–200, 414 and DraftSaveLine.tsx:31–39 | While choosing between a local drawing and an empty server draft, clear the drawing too. | Says the two still differ, reports 0 and 0, and hides the server option. | Recognize the now identical bodies. | Q27, equal payloads and rendered line |

### A. Drafts across tabs

Three stored branches with 4, 3 and 2 regions and a server copy with 1 exercise the counts, preview order and closing before choosing. The storage keys separate projects and accounts (domain/reading.ts:241–244). DataScreen.tsx:67 and TrainScreen.tsx:109 both key the reading child by project. Data and Train intentionally use the same project and owner slot, so a choice in either can trigger Q20. When Train picks its own answer and writes a new revision while Data keeps drawing on that photo, Data retains the extra region and asks again. The hook tests dispatch individual storage events and control the order of responses. They do not assume an atomic read and write across tabs.

### B. Limits of the repair

Picking one branch explicitly warns of deletion. There is no merge, so the operator must redraw the rest. A lost reply followed by more drawing now prompts on a different revision. That extra question is appropriate. Q19 concerns a reply that actually arrived for a different writer. In Q22 the old Data tab still shows the ordinary saving then saved line, or browser-only on a failed send. It gives no upgrade warning. An open new tab may restore its own pending body on a storage event. Closed branches cannot do so. Reload old tabs before starting new edits.

### C. Leaving

DraftExitGuard.tsx:18–36 installs beforeunload for a normal close, reload or full-document redirect while lost. Browser policy and prior interaction govern whether a dialog appears. Router links, journey buttons, Data → Train, Train → Data/result and in-app Back to a different path use the blocker. Saving while blocked resumes navigation. Same-path changes do not block. The reading shortcuts undo and redo in place (ReadingData.tsx:126–139). The shortcut sheet opens in place. I found no reading shortcut that directly leaves the page.

A fetch redirect alone does not navigate the document. Replacement by a parent is different. Besides expiry (Q25), a project error can render RouteState or TrainingStatusUnknown in place of the editor (../access/ProjectRoute.tsx:186–204). Explicit sign-out requests logout before openToday replaces the document (../AccountActions.tsx:30–49). A browser prompt then cannot undo logout. A different account in another tab hides the old screen and schedules its removal even if the user stays (../TeamSession.tsx:255–266, 311–358). Q23 is the opposite error, a prompt for a safe preview.

### D. Training

Both pages share the hook and mount the exit guard on the editor and on photo failure. Photo failure hides the save line on both. Photo loading returns before the guard. With no photos Data shows upload instead of the line. Train still shows a choice or a failed local write without a reference. In the editor, Data shows every status. Train shows only a choice or kept=false, omitting saving, saved, browser-only and retryable failures with a local copy. It shows rules and coordinates, with crops for answer photos, without Data's full region overlay. Submit uses the displayed draft and does not require resolving a choice first (ReadingTrain.tsx:134–154, 215–228, 480–493).

### E. Wording

The eight additions (messages.editorFrame.ts:62–74) use formal, understandable Korean. savingOnlyHere and loadingOnlyHere describe a genuine missing copy, although loss is possible, not certain, if the exit flush succeeds. chooseOthers counts the displayed and remaining branches in button order. viewOther numbers those buttons when needed. The deletion promise fails in Q20. leaveTitle and leaveBody describe the risk, and leaveStay and leaveGo distinguish the actions. Q18 and Q23 invalidate the condition for showing them. Q27 concerns the existing two-way sentence.

### F. Coverage

useDraft.cases.test.ts:339–568 covers three branches, reloading before deciding, one live peer after choosing mine, restoration after an overwritten slot, equal contents, blocked writes, old input, delayed receipts and a lost reply. The live peer case changes the revision. Q20 keeps the original revision. It never confirms the same failed intermediate edit from a separate writer. The old-input test reads once, with no subsequent old writer. The quota cases do not recover space mid-preview. No author case covers Q21 or Q24–Q27.

web/e2e-http/reading-draft.spec.ts:154–284 exercises Data in two tabs and checks reload, a home link, staying and automatic departure on confirmation. Its Storage.prototype.setItem stub throws QuotaExceededError and retains the previous value as a refused replacement would. It also refuses smaller writes and session storage, with no actual quota boundary or recovery. It cannot test Q18 or a real space-saving rewrite.

### Second reading checks

On the development server, mvr ran `cd web && npm test -- src/crosscheckLate.test.tsx src/screens/reading/useDraft.cases.test.ts --reporter=verbose`. First run 54 passed and 10 expected failures. With the same-photo control added, 55 passed and 10 expected failures. After formatting at `2e9606292`, 55 passed and 10 expected failures again, with Prettier passing on the test file. All three had 0 skipped and 0 unexpected failures. The verbose logs showed each Q18–Q27 observation before its expected assertion failure. No product files changed.

These are hook, storage, element key and static rendering checks with simulated requests. Q25 exercises the consequence of unmounting, with the expiry event path checked in source. I did not run live browsers, two installed versions, an actual quota fill, account changes, network redirects, the full web or backend suite, or a separate typecheck. I inspected the author's browser cases in source. The dependency install, test runs, formatter and diff exited. Only the checking shell appeared in the checkout process list. There were no services or detached processes to stop. `mvr --drop` removed the checkout and temporary directory.

## Third reading: the drafts built anew

**Do not sign.** Five MAJOR, four MEDIUM and one MINOR. Reviewed joint head `f2572c36f39e` including `f3107069b7`. A server choice can discard the current drawing unseen or publish the very drawing the operator meant to discard.
Bare file names refer to `web/src/screens/reading`. App, messages, domain and api paths start at `web/src`. Cases in `web/src/crosscheckDraftsThird.test.tsx` use the production object, controlled replies and separate stores.

| ID | Severity | Place | Input | Answer | Required | Evidence |
|---|---|---|---|---|---|---|
| Q28 | MAJOR | windowDraft.ts:233–242, 408–430, DraftSaveLine.tsx:76–92 | Server changes during a conflict. Press server preview and then use server before preview returns. | The first reply updates the question. The queued second action accepts that new question and deletes the only local drawing with no new consent. | Bind clicks to the question shown when pressed or wait for the preview. | Q28 delayed GET |
| Q29 | MAJOR | windowDraft.ts:393–406, 421–428 | Pick the server after its draft expires during a conflict. | The window sends its own rejected drawing with null base and reports saved. | Explain expiry and ask again before sending the opposite choice. | Q29 captured PUT |
| Q30 | MAJOR | windowDraft.ts:176–182, 445–449, 512–515 and domain/reading.ts:324–336 | Clear while offline, undo the clear when storage fills, reload and reconnect. | The warning covers losing the last edit. The older pending clear remains and silently deletes the original server region even though the last screen matched it. | Invalidate an obsolete pending write if its replacement fails. | Q30 restored session and wakeDrafts |
| Q31 | MINOR | windowDraft.ts:206–209, 296–313, 456–458 | Server rejects the body as too large. Navigate away. | A second identical PUT runs despite state 6 promising only an edit or explicit retry. | Keep the rejection until a change or retry. | Q31 PUT count |
| Q32 | MEDIUM | DraftSaveLine.tsx:43–61, messages.editorFrame.ts:56–66,78–80 | Close with a pending send or unanswered conflict and working session storage. | The line says saving or choose. Neither mentions losing the window copy on close. The browser handler is present. | Include the promised close warning in both states. | Q32 rendered lines |
| Q33 | MEDIUM | ../AccountActions.tsx:36–58 and windowDraft.ts:525–529,557–559 | Start logout clean. Edit while awaiting its reply with storage blocked. | The line warns, but a successful reply disables the guard and redirects without a leave question about the new work. | Prevent new edits during logout or preserve the guard for changes made after the check. | Q33 logout hook, delayed reply |
| Q34 | MAJOR | windowDraft.ts:512–515, domain/reading.ts:309–318, App.tsx:68 | A newly opened tab inherits a snapshot containing a pending clear. The original undoes the clear. Start the app in the copy, outside the editor. | The copy sends the obsolete clear without review and deletes the server region. | Distinguish a reload from an inherited snapshot or require review before publishing a copy. | Q34 simulates copied session storage, no browser claim |
| Q35 | MEDIUM | windowDraft.ts:272–285,301–305, api/ownSignIn.ts:35–44 | Ownership check temporarily cannot complete. Restore connectivity and wait past the retry limit. | The line promises automatic retry, but the object is paused and sends nothing. | Recheck after a transient failure or tell the person a manual retry is needed. | Q35 controlled ownership result |
| Q36 | MAJOR | domain/reading.ts:358–362, windowDraft.ts:366–375 | Legacy slot has two real pending branches. First matches server, second is unique. | Migration ignores others and silently removes the entire slot. The unique region has no remaining copy. | Preserve all outstanding branches or ask before deleting unseen ones. | Q36 legacy payload |
| Q37 | MEDIUM | windowDraft.ts:197–201, 366–375, 421–430 | Two windows offer the same old copy. A discards it. Close and reopen B's reading page. | B still offers the discarded copy although the old slot is gone. | Check that the offered legacy copy is still current before offering it again. | Q37 two independent windows with shared old store |

### A. What the rewritten cases establish

Q13 now tests two open windows and a reply that never arrives. It no longer closes both and expects recovery, an accepted loss. Q14 checks the line before and after failure. Q15 and Q19 still test independent matching edits. Q18 and Q23 use locked previews instead of editable shared branches. Q20 adds a revision change, so it no longer tests an unchanged base. There is no operation to discard a peer's edit now.
Q21 covers one completed refresh at a time (Q28–29). Q22 covers an old writer after a new window opens, not migration of multiple old branches. Q24 checks training including retry. Q25 checks reuse of the in-memory object, not actual login or reload. Q26 keeps the other window alive. Q27 changes the server side since local edits are locked. These changes mostly follow the new ruling.

### B. Window lifetime

The registry separates accounts and projects. Expiry pauses the document. An edit made without session space can resume in that same document for the same person. Reload is different (Q30).
Two flushes during one slow successful PUT do not duplicate the accepted write. A newer edit follows with the returned revision. No choice is displayed during that send. Q28 instead concerns queued reads, and Q31 a rejected write.

### C. Accepted losses and warnings

The failure, rejection and unsupported-login lines warn about closing. The browser handler covers ordinary departure with unsent edits, subject to browser interaction rules. Saving and unresolved choice miss the promised line (Q32). A full store adds a reload warning, including before an account change or external sign-in. Expiry alone need not discard memory. Explicit logout has a gap (Q33).
A fresh offline window is locked and says why. A crash or power loss cannot prompt. Saved drafts show dates when rendered within seven days of expiry. No timer refreshes a long-open line. Photo errors hide both lines and Data also omits it with no photos (ReadingData.tsx:166–168,197–209, ReadingTrain.tsx:180–183).

### D. Background sends

App mounts useUnsentDrafts inside the signed-in workspace. It enumerates the current owner's entries and sends even off the project page, without rechecking project access locally. A simulated 403 gets one PUT, no automatic repeat, and retains the draft. This tests the client contract only.
There is no provenance check distinguishing a copied session from a reload (Q34). A temporarily inconclusive ownership check also differs from losing the connection during PUT (Q35).

### E. Old copies

A failed initial read leaves old storage alone. Team keys ignore ownerless copies and other accounts. The raw-value check preserves a newer legacy write. Once per object is not once per installation (Q37). A confirmed copy with no server draft still gets an explicit offer.
The migration notes specify newest only. Q36 is a silent loss outside the accepted list. The author's multi-entry fixture uses an empty secondary draft (useDraft.cases.test.ts:311–325), so it misses this loss.

### Third reading checks and limits

On mvr, both focused Vitest runs (`8bc6243e52` and formatted `b9b8f86ec`) of `web/src/crosscheckDraftsThird.test.tsx` and `web/src/crosscheckLate.test.tsx` had 22 passes, 10 expected failures (Q28–Q37), 0 skips and 0 unexpected failures each. I checked each logged observation against the table. Prettier passed on the new file. My first standalone TypeScript check omitted the project's ES2023 library and reported TS2339 and TS7006 at thresholdPreview.ts:209. The focused check passed with the configured ES2023 and DOM libraries.

I did not run live browsers, login or access changes, actual storage exhaustion or cloning, the full web or backend suite. Q34 assumes a duplicated session store. Q33 uses the logout hook with a simulated reply and redirect. The storage, document events, revisioned API and clock were simulated. The installer, test runners, formatter, diff and compiler exited. Only the checking shell remained in the checkout process list. No services or detached processes needed stopping. `mvr --drop` removed the checkout and temporary directory.

## Repair of the third reading: Q28–Q37

All ten are repaired. Their cases in `web/src/crosscheckDraftsThird.test.tsx` pass as written and carry no mark. Bare file names refer to `web/src/screens/reading`. The rules and states are in [the note on the drafts](reading-drafts-2026-12-30.md).

| ID | What happens now | Further cases |
|---|---|---|
| Q28 | From the press until the server's copy has been read, neither choice nor preview can be pressed. A press that still arrives is dropped. If the copy changed, the new question is shown. | useDraft.cases: a choice during the reading is not taken |
| Q29 | If the server's copy is gone when it is chosen, nothing is sent. The line says it expired and offers to use or discard this window's draft. | both answers after expiry |
| Q30 | If the replacement of a pending write cannot be stored, the older one is removed before the line changes. | the case itself |
| Q31 | A refusal for size is kept with the draft, across pages and a reload, until the content changes or retry is pressed. | reload, then retry |
| Q32 | The saving line and the choosing line both say that closing loses the content. | the case itself |
| Q33 | The editor is locked from the press on sign-out to the reply, and opens again on a refusal, an error or an open question. | lock and refusal |
| Q34 | Each window has a name and writes it with its pending draft. A copied window gets a new name, so an inherited draft is never sent before a person chooses it in the editor. If the window that made it answers, the inherited draft is dropped and the server's is shown. | reload, maker open, maker closed (both answers), one browser case |
| Q35 | The owner check is repeated five times at 2, 4, 8, 16 and 30 seconds. Then the line says a press is needed. A returning connection also starts it again. | the limit and the press |
| Q36 | Every real branch that differs from the server is asked in turn. The old slot stays until all are answered. | two real branches, asked one by one |
| Q37 | The old slot is read again before an offer is shown and before its answer is applied. If it is gone or rewritten, the offer is withdrawn and the line says so. | both answers after the copy went |

**Q33.** The case adds an edit to the object directly, past the locked editor. The object therefore still takes such an edit and keeps the browser's leave question if the window's storage refused it.

**Q34, first window closed before the copy starts.** Nobody answers within one second. Nothing is sent from outside the editor, and the editor asks with the inherited draft beside the server's. No loss is added. If the closing window's last write did reach the server, both are equal and nothing is asked.

### Accepted losses

The list in the note had six points and has seven now; the ruling speaks of nine, so please check that the same list is meant. None was removed.

- Q30 adds one: when the window's storage refuses new content, the older stored content goes too, so a reload loses everything unsent in that window. The line says so.
- Q32 makes the line announce the first loss (closing with unsent or unanswered content) in every state.
- Q36 ends the silent loss of other branches, which was never on the list.

### Findings of my own

| ID | Severity | Finding | State |
|---|---|---|---|
| Q38 | MEDIUM | A click that only selected a region counted as a move by zero (`RegionCanvas.tsx`). It wrote the unchanged draft, gave the server a new revision, added an empty undo step, and could make another window with unsent work ask for no reason. | Repaired: an unchanged box is not a change. The browser case for copied windows clicks a region and expects no write. |
| Q39 | MINOR | A window the browser has put to sleep cannot answer within one second. Its copy then asks as if it were closed. Nothing is sent unseen, and the sleeping window's own later write is refused as stale and asks. | Left, by reasoning only; not tried in a browser |
| Q40 | MINOR | A reload in the middle of answering several old branches asks again about those already discarded, because the old slot is never rewritten. | Left, stated in the note |

### Changes to existing cases

- `crosscheckLate.test.tsx`, Q23: the assertion that the line before the choice does not say 사라집니다 is removed. Q32 now requires that warning.
- The same file reads the question's text from its new place in the messages.
- `crosscheckDraftsThird.test.tsx`: besides the marks, one type annotation changed. ESLint (`consistent-type-imports`) failed on the file as merged.

`web/src/domain/reading.ts` also changed. It is outside the folders named in the limits, but holds the storage functions that Q30, Q31, Q34 and Q36 concern.

### Checks

All on the development server through `mvr`.

| Lane | Result |
|---|---|
| prettier, ESLint, tsc | passed on the final files |
| Vitest, 30 files (drafts, domain/reading, the crosscheck files that use them, messages, manual phrases) | 285 passed |
| Browser, real server, `reading-draft` | 8 passed; the copied-window case 4 more times, 4 passed |
| Browser, real server, `reading` | 1 passed |
| Browser, simulated server, `reading-draft` and `reading` | 8 passed |
| Browser, team server, `signin` | 20 passed |

The Vitest, `reading`, simulated-server and team runs came before the last two edits of `reading-draft.spec.ts`; nothing else changed after them.

Failures on the way:

- The first unit run had two failures: a branch equal to the server was asked about later (repaired), and a new case of mine counted the window's name as a draft.
- `복제한 창은 따라온 옛 변경을 보내지 않고, 남긴 창이 닫혔으면 편집기에서 묻는다` failed in three runs. The first failure was Q38. The others came from the test: the closing window's last write reached the server after the test's network block had ended with its page, as a log of the requests and of the server's draft showed. The case now cuts the network inside that document. It also keeps the second copy offline until then. No assertion was weakened.

Looked at in 1366x768 and 1920x1080: question from another window and from another PC, server changed meanwhile, old copy alone and beside a server draft, copied window, storage refused, not saved, not read, and not saved on the training page. The lines for an expired server copy, a stopped owner check, a withdrawn old copy and the sign-out lock were checked by unit cases only, not looked at.

Not run: the whole web suite, the backend suite, other browsers than Chromium, a real full disk. The copied window was made with `window.open`, not with the browser's own duplicate command. No process of mine is left; the servers ended with their test runs, and `mvr --drop` removed the checkout.

## Fourth reading: late requests and window drafts

**A · Do not sign.** At `ab8749a584`, matching write counts can still hide a corrected defect from the pass rule (Q41). Only the test fixture opened the release. Both shipped locks remain closed.
**B · Do not sign.** An unanswered expiry and a copied session can still publish a draft without consent (Q44, Q45).

### A · Server decisions

In `backend/tests/test_crosscheck_late_2026_12_30.py` the fourteen marks came off without changing the assertions. Case names below omit `test_`.

| Finding | Decision | Code and case |
|---|---|---|
| Q1 | Closed | `classification_gate.unlearned_defect` checks the actual learned class, including rename history. `another_defect_class` covers two defect spellings and three spellings of good. |
| Q2 | Closed | `routes.check_destination` uses the same good role as the verdict. `destination_agrees_with_verdict`. |
| Q3 | Closed | `label_names.called_good` distinguishes a real competing spelling. `one_spelling`, `recorded_role_wins`. |
| Q4 | Closed | Registry records deletion before folder removal. `lost_project_record` covers write failure and truncation. |
| Q5 | Closed | `defect_book.add_defect_reference` searches the whole book. `reference_number_changes_class`. |
| Q6 | Closed | Same lookup precedes class validation. `reference_class_gone`. |
| Q7 | Closed | `routes._sent_by` checks the earlier sender, including excluded photos. `same_legacy_import`. |
| Q8 | Closed on this version | `routes._import_receipt` searches overflow receipts. `evicted_import`. |
| Q9 | Open | `input_answers._current` rejects a different write number in `previous_base`. Equal numbers can still return OK in Q41. |
| Q10 | Closed | `evaluation_jobs.require_models` checks existence before replay. `removed_model_receipt`. |
| Q11 | Closed | `compare_unseen` distinguishes inspection revisions. `new_unseen_revision`. |
| Q12 | Closed | `evaluation_jobs.previous` reports failure and reason. `failed_receipt`. |
| Q16 | Closed for hosted discovery | `_pytest_files` takes the union of both filename forms. `suffix_file` and new `discovery_and_shards`. |
| Q17 | Closed for the reported import | `suite.skips` follows module attributes. `module_import`. Implicit fixtures still escape this check (Q42). |

### Further findings

| ID | Severity | Place | Input and observed answer | Required result and evidence |
|---|---|---|---|---|
| Q41 | MAJOR | `backend/api/v2/input_answers.py:103–108,130–134,198–204,235–272` | Correct a good test photo to 균열. Either the previous row in `photo_changes` wrongly contains its new body, or only the base row comes from another save of the same backup with the same write count. After another unrelated edit, both catalogues keep the unchanged evaluation digest and predict OK. | Recount or hold for REVIEW. A full comparison gives one label change. In the second case the real correction already gave REVIEW before substituting the genuine sibling base. `test_same_count_other_input[previous-photo]` and `[sibling-base]`. These require inconsistent stored evidence. A normal restore of a whole catalogue was not enough. |
| Q42 | MINOR | `scripts/ci/suite.py:142–178` | A test takes a fixture by argument from `conftest.py`. Only that fixture skips without the engine. Engine selection is empty in this small tree. | Include the caller in the engine lane. CPU discovery alone leaves its body skipped. `test_conftest_engine_fixture`. |
| Q43 | MINOR | `scripts/ci/related_checks.py:87–126` | Change `backend/tests/helper.py` used via `from .helper import VALUE`. The related selection is empty in the small package. | Include the caller. `test_related_relative_helper`. In the real tree mandatory and AST guard cases still run, so a nonempty list can conceal the omission. |
| Q44 | MAJOR | `windowDraft.ts:202–207,418–426,489–516,555–559` | Pick server after it expires during a conflict. The fresh expiry question stays unanswered. Reload in the same window. The stored draft lacks the question. A stale PUT conflicts, GET returns no draft, a second PUT with null base saves the local drawing. | Preserve the decision across reload and background wake. The server should stay empty. Fourth Q44. |
| Q45 | MAJOR | `windowDraft.ts:203,615–625,666–670,691–697` | Leave the document offline with a pending clear. Copy that session after pagehide, e.g. while away from the editor document. A copy with the `left:` marker takes the original identity and `wakeDrafts` publishes the unseen clear. | Ask before sending inherited work. Fourth Q45 copies storage into another document explicitly. This proves the consequence of the marker, not which browser commands copy it. |
| Q46 | MEDIUM | `windowDraft.ts:377–383,567–570` | Edit to a smaller draft while the first PUT is pending. Its delayed size refusal labels the smaller draft rejected, persists the refusal and stops saving. | Apply the refusal to the sent body only. Send the correction or tell the person that it has never been tried. Fourth Q46. |

**Selection.** In the hosted full backend lane a nested `test_a.py`, `b_test.py` and `test_c_test.py` each occur exactly once across four parts. Each selects itself on change. No complete omission there. A focused line or browser selection can be empty by design. The separate development-server script `scripts/rebuild/run_backend_tests.sh:27` uses two top-level globs. It misses subdirectories and lists a double match twice. Q42 and Q43 are small counterexamples for future tests, with no identified current production test stranded.

**Return to the previous release.** `backend/upgrade_changes.py:98–101,180,340–351` treats both tables as known without a separate loss entry. `photo_writes` is derived bookkeeping. `import_receipts` retains a human request's result beyond 500, which the old code cannot replay from this table. A supported return restores the earlier snapshot, including any then-current `import_keys`. Later photo and job work can disappear and is reported separately (`backend/upgrade_return.py:844–850,909ff`). Neither table holds the only photo or human label. The general return warning does not explain that a late import number absent from the restored set can run again. No live downgrade exercised.

**Order-dependent hosted failure.** I found no new write in the read-only assistant preview that would directly increase the failure rate of `test_assistant_reads_change_nothing_2026_12_22.py::test_no_tool_moves_a_log_that_was_left_beside_a_store`. The changed destination check uses labels already in memory. Old catalogues have extra repair work at preparation (`photo_pages.py:208–212`, `input_answers.py:497–548`), and file additions can change shard order. Those could shift timing. No frequency measurement or cause claimed.

### B · Draft decisions

The original numbered cases in `web/src/crosscheckDraftsThird.test.tsx` retain their assertions. “Fourth” identifies the new file `web/src/crosscheckDraftsFourth.test.tsx`. Locations below are in `web/src/screens/reading/windowDraft.ts` unless named.

| Finding | Decision | Code and case |
|---|---|---|
| Q28 | Closed | 277–314 lock preview and choice together. Third Q28 delays the read and presses again. |
| Q29 | Open across reload | 489–525 re-ask in Third Q29. Fourth Q44 loses that question. |
| Q30 | Closed | `domain/reading.ts:329–341` removes the previous unsent value on failure. Third Q30 checks the server, Fourth Q30 checks removal immediately. |
| Q31 | Closed for a rejected body | 347–366, 555–570 retain the refusal across page changes. Third Q31. A later body is different (Q46). |
| Q32 | Closed | `DraftSaveLine.tsx:48–61` includes the close warning while saving and choosing. Third Q32. |
| Q33 | Closed | `AccountActions.tsx` and 708–740 lock the editor and check late changes. Third Q33 also injects a late change directly. |
| Q34 | Open for copied departure state | 202–204, 400–421 distinguish a new owner for Third Q34. Fourth Q45 retains the old identity instead. |
| Q35 | Closed | 368–375 retry checks at 2, 4, 8, 16 and 30 seconds, then require a press. Third Q35 and `useDraft.cases`. |
| Q36 | Closed | 461–478 examine other branches even when the first matches the server. Third Q36. |
| Q37 | Closed | 230, 290, 523 recheck the legacy slot on open and choice. Third Q37. |
| Q38 | Closed | `RegionCanvas.tsx:68` suppresses the identical box. Fourth Q38 dispatches pointer-up for zero movement and for one pixel. |
| Q39 | Open, MEDIUM for wording | 631–648 treat silence as no owner. Fourth Q39 simulates silence beyond one second. No unseen PUT, but `messages.editorFrame.ts:83` says “닫힌 다른 창” without knowing it closed. Say “다른 창” instead. The extra question alone is minor. |
| Q40 | Open, MINOR | 461–478 keep answers in memory until all are given. Fourth Q40 discards A, sees B and reloads to A again. No automatic write. Point 5 omits the repetition. |

**Q23.** The remaining equality in `crosscheckLate.test.tsx:211–221` detects a new warning on preview but allows a false warning on both sides. Q32 requires a close warning even before preview. Fourth Q23 adds `expect(before).not.toContain(RS.notHeld);`, checks `RS.closeUnanswered`, and checks that the content stays held. This distinguishes a safe reload from closing the window. The old product exit prompt no longer applies.

**Q24.** Yes. Lines 261–276 still check the rendered training failure, retry and conflict state. `RS.origin.mine.differs` carries the same sentence “이 창의 초안과 서버의 초안이 다릅니다.” for this origin.

### Seven limits and the line manual

The list is the seven bullets under “사라지는 것” in `reading-drafts-2026-12-30.md`. The point numbers below refer to `docs/manual/quality.md:142–145`.

| Limit | Customer decision | Does the manual explain it? |
|---|---|---|
| Close before save or choice | Accept with warning. | Yes, points 3–4 say what disappears. |
| Login cannot save, then close | Accept only if the operator knows this login cannot save. | Partial. The live refusal says so. Point 4 suggests a retry will follow. |
| New window offline | Accept. Preventing edits protects a server draft the operator has not seen. | Point 2 says editing waits for a read. Points 3–5 do not explicitly say a new offline window cannot display it either. |
| Crash or restart | Accept as best effort. | Missing. Point 4 describes ordinary reload only. |
| Server expiry after 30 days | Accept expiry with a fresh choice for pending work. | Points 2–3 explain retention and expiry clearly. Q44 breaks the fresh choice on reload. |
| No window storage, then account switch or external login | Unacceptable without a warning before leaving the document. | Point 4 promises resumption. The storage line mentions reload, not the login exception. |
| Replacement refused, previous pending copy removed too | Accept deleting the obsolete write to avoid a stale clear, conditional on warning. | Point 4 promises reload recovery. The live line warns of loss. The purge concerns this account and project key, not every project in the window. |

Suggested addition to point 4 for the last two limits: “브라우저 저장 공간을 쓸 수 없다는 안내가 나오면 이 프로젝트에서 아직 보내지 못한 내용은 앞서 그린 영역까지 이 화면에만 남습니다. ‘서버에 저장됨’이 나올 때까지 새로고침하거나 계정을 바꾸거나 사내 계정으로 다시 로그인하지 마십시오.”

### Regression checks on the development server

All runs used `mvr`. Temporary reversions were confined to this checkout and restored before the final runs. New open findings have expected-failure cases, with no repair to revert.

**A, without the two MAJOR repairs.** Restored `classification_gate.py` from the first parent of `87a3fc66a6` and bypassed just the commit comparison in `input_answers._current`. Three failed as intended, zero passed or skipped. Both Q1 cases received OK without a hold. Q9 returned OK with an unchanged digest.

- `backend/tests/test_crosscheck_late_2026_12_30.py::test_previous_base`
- `backend/tests/test_crosscheck_late_2026_12_30.py::test_another_defect_class[three-spellings-of-good]`
- `backend/tests/test_crosscheck_late_2026_12_30.py::test_another_defect_class[two-defects]`

**B, without the draft repairs.** Restored only `domain/reading.ts` and `screens/reading/windowDraft.ts` from the first parent of `4523b7ff21`, keeping today's cases. Five failed as intended, zero passed, ten filtered out. In order the outcomes were a discarded local draft, a published local draft, two unwanted clears and a missing second legacy branch.

- `src/crosscheckDraftsThird.test.tsx > Q28 서버 보기의 답이 오기 전에 누른 선택으로 새 판을 확정하지 않는다`
- `src/crosscheckDraftsThird.test.tsx > Q29 서버 쪽을 고를 때 기한이 지났으면 이 창의 초안을 보내지 않는다`
- `src/crosscheckDraftsThird.test.tsx > Q30 저장소가 나중에 가득 차도 취소한 지우기를 다시 불러와 보내지 않는다`
- `src/crosscheckDraftsThird.test.tsx > Q34 새 창에 복사된 옛 편집을 그 창에서 보지도 않고 전송하지 않는다`
- `src/crosscheckDraftsThird.test.tsx > Q36 옛 사본의 첫 초안이 서버와 같아도 함께 남은 다른 영역을 버리지 않는다`

**Q30 alone.** Removing only the cleanup call from `writeUnsent` gave one failure, one pass and 21 filtered out. Third Q30 still passed. Its simulated reload has a new window identity so Q34 prevents sending the old clear. Fourth Q30 caught one item left instead of zero.

- `src/crosscheckDraftsFourth.test.tsx > Q30 새 내용이 들어가지 않으면 앞서 남긴 지우기도 그 자리에서 없어진다`

**Restored A.** 184 passed, four strict expected failures, zero skipped or failed. Files under `backend/tests`: `test_crosscheck_late_fourth_2026_12_30.py`, `test_crosscheck_late_2026_12_30.py`, `test_late_requests_second_2026_12_30.py`, `test_opened_server.py`, `test_service_text_encoding.py`, `test_release_gate.py`. The initial invocation using plain `python` ran no tests. The server's configured interpreter ran the checks. Expected failures in the fourth file:

- `backend/tests/test_crosscheck_late_fourth_2026_12_30.py::test_same_count_other_input[previous-photo]`
- `backend/tests/test_crosscheck_late_fourth_2026_12_30.py::test_same_count_other_input[sibling-base]`
- `backend/tests/test_crosscheck_late_fourth_2026_12_30.py::test_related_relative_helper`
- `backend/tests/test_crosscheck_late_fourth_2026_12_30.py::test_conftest_engine_fixture`

After removing one trailing blank line, I reran the fourth server file and the three required checks (`test_opened_server`, `test_service_text_encoding`, `test_release_gate`) at `72728a3c1`. The result was 69 passed, the same four expected failures, zero skipped or failed.

**Restored B.** Both runs of `src/crosscheckDraftsFourth.test.tsx`, `src/crosscheckDraftsThird.test.tsx`, `src/crosscheckLate.test.tsx`, `src/screens/reading/useDraft.cases.test.ts` gave 101 passes, five expected failures, zero skipped or failed per run. The final run followed the isolated Q30 experiment. Prettier and ESLint passed on the new reader file and `tsc --noEmit` passed on the web project. I checked the observed values for all five expected failures, including the saved local branch in Q44 and the empty server region list in Q45.

- `src/crosscheckDraftsFourth.test.tsx > Q40 다음 옛 초안을 고르던 중 다시 불러와도 버린 것을 또 묻지 않는다`
- `src/crosscheckDraftsFourth.test.tsx > Q44 서버 초안이 만료되어 다시 물은 뒤 다시 불러와도 답을 기다린다`
- `src/crosscheckDraftsFourth.test.tsx > Q39 답이 늦은 다른 창을 이미 닫혔다고 단정하지 않는다`
- `src/crosscheckDraftsFourth.test.tsx > Q45 다른 문서로 떠난 뒤 복제한 창도 따라온 내용을 몰래 보내지 않는다`
- `src/crosscheckDraftsFourth.test.tsx > Q46 앞서 보낸 내용의 거절을 그 뒤 고친 초안에 붙이지 않는다`

**Scope.** No full backend or web suite, hosted run, live upgrade or return, engine training, browser run, real quota exhaustion or real sleeping or duplicated tab. No product or existing test changes. The configured Python checks, Node tools and temporary test processes all exited. The checkout process list showed only the listing shell, which exited too. No detached job to stop. `mvr --drop` removed the checkout.

## Fifth reading

Joint head `aa97f133591e`. **A — Do not sign as a whole.** The verdict repair holds, but an engine test can still run nowhere with its engine. **B — Do not sign.** A restored document can send without asking or erase a more recent local drawing. Two MAJOR, one MEDIUM, three MINOR.

**First observation.** On the development server through `mvr`, three repetitions of `second-label.spec.ts:264` at 1366×768 (region) passed unchanged, zero failed or skipped. The test waits two seconds after the shortcuts. The region editor can put up a 3.2 second warning at the shortcuts themselves. An earlier warning can therefore still be on the screen when the operator presses the button. The hosted run did not read the stored decision after the toast assertion failed.

### A · Server

I found no new path from a stored count to a missed defect after a normal save. The startup backfill has an additional cost. No claim about unsupported catalogue edits before a save.

| ID | Decision | Evidence |
|---|---|---|
| Q41 | Closed | `input_answers.py:134–168,193–205,365–398,519–541` compares the base with the prior photo content reconstructed from the change journal, checks the previous misses as a prefix and checks each saved evidence answer. Both `test_same_count_other_input` cases reject the old base and give REVIEW with one label change. |
| Q42 | Closed for the original fixture | `scripts/ci/suite.py:90–115,181–196` follows ancestor conftests. `test_conftest_engine_fixture` now includes the caller. Q50 is a different fixture registration. |
| Q43 | Closed for direct relative imports | `scripts/ci/related_checks.py:103–114,126–138` expands relative names. `test_related_relative_helper` selects the caller. Q51 covers an indirect use. |
| Server runner | Closed for nested and overlapping names | `scripts/rebuild/run_backend_tests.sh:25–28,47–49` now takes the sorted union and uses each index once. `test_discovery_and_shards` covers a nested overlap. Fewer than eight files would still give empty shard arguments and let pytest discover tests by default. The production tree is larger. |
| Return note | Closed for committed imports | `routes.py:1545–1562` commits an import job, the number when supplied, and photos together. `upgrade_return.py:584–596,1641,1819` gives the warning for any lost new job except a successful training, including jobs with no import number. It is conditional, so harmless but sometimes unnecessary. `test_every_kind_brings_its_own_sentence_and_no_other` and `test_an_import_since_the_update_says_that_its_number_can_run_again`. |

The previous snapshot retains its own numbers. A changed existing job, a successful model, a photo edit or a project row alone does not create an import number. New projects also go through the job comparison. Images, labels, part keys, requests and reading drafts have separate comparisons. I found no additional unreported human edit in the two new tables. A new ledger of photo writes can be rebuilt. This is a review of the supported return path, not a live downgrade.

**Where a number or time remains.** I agree none of the following alone authorizes a pass. There are three qualifications to “every save.” The content check covers photo IDs, splits and serialized bodies, not original file bytes or a separately damaged part index. The append and split-publishing paths (`photo_pages.py:677–769,857–879`) can commit without rebuilding the answers. Their changes are journaled for the next comparison. Preparation also calls `_proven` but stores derived rows, not corrected settings by itself.

| Location in `backend/api/v2` | What the comparison actually decides |
|---|---|
| `input_answers.edits/sums`, `photo_rows.note` | Lists of edits and counts of marks. A cached row must match its base. Outside the commit `note` now calls `kept` and reads all photos, stronger and costlier than the report suggests. |
| `photo_rows.reading`, `store.catalogue_mark` | Reject a stale lazy reader, reuse one job reading, or cancel background preparation. Preparation also rechecks current photo content. |
| `inspection_region._normal_changed`, `search_jobs._role_changed` | A different revision holds or stops resume. Equal revisions still compare good-class names when roles exist. The legacy case with no explicit role uses original classes. |
| `inspection_region.approval/check_approval` | Release exceptions are ignored. Other records depend on the rule revision and any scoped region digest. The precondition checks the displayed revision, then checks field evidence, good class and region holds. No independent comparison of the entire pass rule. |
| `inspection_region._verified_region` | The file signature selects a previously verified manifest under its digest. A hit reuses the parsed answer. |
| `evaluation_jobs.asked_now/_failure_marks`, `unseen_comparison.stamp` | Replay identity, retry of a failed computation and freshness of comparison details. Box and mask changes rely on a revision bump for replay. |
| `training_options.split_digest` | Training split and comparison compatibility. Mark edits likewise require a revision bump. |
| `field_learning.record/_line_record`, photo edits | Concurrency checks against what the person saw. The line path separately checks the recorded human verdict and standing. |

**Work per batch.** In `test_move_many_is_one_save` the real move route for 20 of 48 synthetic photos made two full passes in classification, three in anomaly detection. The move plan commits once after the loop (`moves.py:202–239`). The import appends once and the label request uses one transaction. Separate individual edits pay separately. I found no per-photo call in those batch routes. Q52 is quadratic across fixed-size chunks.

**Discovery.** On the development server with one Python process, one-minute load 19.02 at start and 18.75 at finish, the product tree before adding these cases had 1,127 backend files (0.02 s), 39 engine (13.31 s), 16 anomaly (5.80 s) and one smart label (5.84 s). Eight parts per lane had exactly the discovered union without duplicates. Later lanes shared a warm AST cache. Related selection for `input_answers.py`, test `conftest.py` and `suite.py` together took 0.69 s for 41 references. This was an inline read-only measurement through `mvr`, outside the test queue. No minutes-long scan observed. Mandatory cases and source guards keep the real backend selection nonempty even when the affected case is absent.

### B · Window drafts

**Do not sign B.** The right to send is in memory, not in the restored data. A browser can restore memory itself. An unfinished leave and edits in another document of the same tab expose two gaps in that case. These are simulated lifecycle events, not claims about how often a browser caches a particular page.

| ID | Decision | Code and case |
|---|---|---|
| Q39 | Closed | `messages.editorFrame.ts:82–88` no longer asserts a closed window. Fourth Q39 sees the neutral copy origin. |
| Q40 | Closed with a storage exception | `windowDraft.ts:466–490` and `domain/reading.ts:392–419` retain answers by account and project through reload. Fourth Q40 returns to B after discarding A. If that write fails, the same question can return. Manual point 5 omits this exception. |
| Q44 | Closed | `windowDraft.ts:206–210,389,426–435` reconstructs the choice before writing after reload. Fourth Q44 leaves the server empty. The question can become a generic “no server draft” instead of the earlier expiry notice. |
| Q45 | Closed for the copied session | The constructor reads only draft content. Fourth Q45 copies the complete session and starts background wake. No inherited clear is sent. Q48 concerns an actual surviving document. |
| Q46 | Closed | `windowDraft.ts:392–400` retries changed content after an earlier rejection. Fourth Q46 saves the smaller draft. |

Removing the window key, sender field, departure marker and channel also removed any reliable “who made this” or live-maker preference. A remaining local draft comes first, even if its maker is still alive. Authentication and account/project keys remain separate. The restored object no longer has a base or a prior rejection. Choosing it uses the revision just read. A stored refusal can be offered again, without an automatic retry. The independent `held` flag still drives the reload-loss warning. A same-document sign-in may resume a self-made pending edit. A new document asks.

**Customer limits** (`docs/manual/quality.md:142–149`). The instructions are readable. I would accept (1) loss on close before save or choice, including closing before reopening the project, (2) loss on a login unable to save, (3) a blank offline new window and read-only surviving copy, (4) no guarantee after a crash, and (5) 30-day expiry with a new choice. Points 2–4 cover them except that the offline copy being view-only is implicit. I would accept (6) losing memory-only work on an explicitly confirmed account change or company sign-in and (7) removal of the older unsent copy after replacement fails. Point 4 explains the affected project's loss and the actions to avoid.

I would not rely on the browser alone for the two exceptions. An account change in another tab hides this screen and schedules its removal even on staying (`TeamSession.tsx:265–278`). Linking a company account from the menu leaves without the specific draft dialog. A generic browser prompt cannot describe the lost project and may be suppressed. Point 4 does not name these paths. Suggested addition — “다른 창에서 계정을 바꾸거나 계정 메뉴에서 사내 계정을 연결할 때는 브라우저에서만 물을 수 있습니다. 먼저 이 창의 초안이 서버에 저장됐는지 확인하십시오.”

### Findings

| ID | Severity | Place | Input, observation and expected result | Case |
|---|---|---|---|---|
| Q47 | MEDIUM | `web/src/screens/access/ReviewAssignment.tsx:214–236`, `web/src/screens/data/SegmentationEditor.tsx:482,504` | At 1366×768 press the locked editor shortcuts, drag, then confirm with a reason. Delay only the follow-up queue GET after a successful POST. The old warning expires and the screen stays silent about the stored decision through 15 seconds. Show the decision when the POST succeeds, independently of list refresh. | `web/e2e-team/crosscheck-decision-fifth.spec.ts` |
| Q48 | MAJOR | `windowDraft.ts:347–355,380–393,666–670` | The pagehide flush awaits ownership. Restore the document before the answer. Revocation of `made` waits in the same queue as the flush. The first PUT begins **after** restoration with no question. Ask before starting a send after restoration. | Fifth Q48, controlled ownership response |
| Q49 | MAJOR | `windowDraft.ts:206–211,568–571,666–670` | A clean editor is cached. The next document in that tab leaves a newer unsent region in session storage while offline. Back restores the first editor as saved. Its next edit silently replaces the later copy and then deletes it on save. Check the current slot before allowing editing. | Fifth Q49, two documents sharing one session |
| Q50 | MINOR | `scripts/ci/suite.py:181–193` | A conftest imports an autouse fixture that skips without the engine. No test argument names it. The CPU lane finds the test, engine discovery returns nothing. Follow the imported fixture's decorator. The author's `imported` parametrization skips decorators. | `test_imported_autouse` |
| Q51 | MINOR | `scripts/ci/related_checks.py:121–139` | Change a fixture or the helper imported relatively by its conftest. Neither selects the only consumer in the small package. Follow the fixture dependency. The conftest half was already disclosed. | `test_changed_fixture[conftest]`, `[support]` |
| Q52 | MINOR | `backend/api/v2/duplicate_labels.py:125–171`, `photo_pages.py:395–396` | The startup backfill of 301 missing pixel hashes scans all 301 photos four times. Work grows as catalogue size times the number of 100-photo commits. Avoid a fresh whole-catalogue scan per chunk if possible without weakening verification. | `test_historical_photos_are_not_all_read_per_chunk` |

**Q47, evidence and limit.** In all three controlled runs the warning was already present before the drag. The observer saw warning → empty → success, never success → warning. The decision POST returned 200. The other person read `confirmed` with the supplied reason and no remaining defect pixels before the refresh was released. The only write to the project was `review/actions`. No mask write and no second refusal. The button is disabled for unsaved changes (`ExpertSlot.ts:35`). The editor warning is page-scoped. The successful callback awaits multiple invalidations before displaying the outcome. A stalled read can leave a person without that answer, and leaving the document during that interval loses the pending message. On releasing the read in this case, the correct line appeared and the application returned to Today. The reading draft code has no role in this sequence. This gives a reproducible third explanation. It cannot prove the hosted transaction was stored or that the hosted queue stalled. That would require that run's network or catalogue evidence.

### Checks for the fifth reading

The fifth cases are in `backend/tests/test_crosscheck_late_fifth_2026_12_30.py`, `web/src/crosscheckDraftsFifth.test.tsx` and `web/e2e-team/crosscheck-decision-fifth.spec.ts`. All checks ran through `mvr` on the development server. No product or existing test edits were retained.

- **Mutation A.** With only `input_answers.py` restored from `aa97f13359^1`, both cases failed by returning OK under `opened_release` (two failed, zero passed or skipped). Restored code gave REVIEW in both. Shipped gates remain closed.
  - `backend/tests/test_crosscheck_late_fourth_2026_12_30.py::test_same_count_other_input[previous-photo]`
  - `backend/tests/test_crosscheck_late_fourth_2026_12_30.py::test_same_count_other_input[sibling-base]`
- **Mutation B.** With `windowDraft.ts` and `domain/reading.ts` from `00a917810c^1`, Q44 published the local drawing and Q45 cleared the server. Removing only the reading screen keys from `DataScreen.tsx:67` and `TrainScreen.tsx:109` in the same run made the existing project transition case return two null keys instead of two project IDs. Three failed, zero passed, 22 filtered. All temporary changes were restored.
  - `src/crosscheckDraftsFourth.test.tsx > Q44 서버 초안이 만료되어 다시 물은 뒤 다시 불러와도 답을 기다린다`
  - `src/crosscheckDraftsFourth.test.tsx > Q45 다른 문서로 떠난 뒤 복제한 창도 따라온 내용을 몰래 보내지 않는다`
  - `src/crosscheckLate.test.tsx > 사진과 만들기 모두 다음 프로젝트에서는 새 화면을 연다`
- **Restored Python.** 149 passed, four expected failures, zero skipped or failed. Files under `backend/tests/` were `test_crosscheck_late_fourth_2026_12_30.py`, `test_crosscheck_late_fifth_2026_12_30.py`, `test_label_save_form_2026_12_29.py`, `test_opened_server.py`, `test_service_text_encoding.py`, `test_release_gate.py` and `test_upgrade_return_losses_2026_12_24.py`. The save-form guard still checks the code and now expects form 4 and the new functions.
  - `backend/tests/test_crosscheck_late_fifth_2026_12_30.py::test_historical_photos_are_not_all_read_per_chunk`
  - `backend/tests/test_crosscheck_late_fifth_2026_12_30.py::test_imported_autouse`
  - `backend/tests/test_crosscheck_late_fifth_2026_12_30.py::test_changed_fixture[conftest]`
  - `backend/tests/test_crosscheck_late_fifth_2026_12_30.py::test_changed_fixture[support]`
- **Author's Python cases.** `backend/tests/test_late_requests_second_2026_12_30.py` selected by `-k "an_old_row_that_is_not_the_old_one or evidence_in_the_settings or photos_are_compared or an_answer_beside or record_of_misses or corrected_photo_holds or fixture_of_a_conftest or relative_import"`. 45 passed, eight parametrized combinations skipped by the author, 92 deselected, zero failed.
- **Web.** Both runs of `src/crosscheckDraftsFifth.test.tsx`, `src/crosscheckDraftsFourth.test.tsx`, `src/crosscheckDraftsThird.test.tsx`, `src/crosscheckLate.test.tsx`, `src/screens/reading/useDraft.cases.test.ts` had 114 passes, two expected failures, no unexpected failures or skips per run. The new passing cases covered restored storage, the wrong account, offline wake and a second writer replacing the legacy slot. In Q48 PUT count went from zero to one after restoration. In Q49 the new slot disappeared and only the earlier document's edit reached the server. Final Prettier and ESLint passed for both new TypeScript files, and project `tsc --noEmit` passed. The initial formatting comparison found one multiline call in the browser case, reformatted before the final checks.
  - `src/crosscheckDraftsFifth.test.tsx > Q48 떠날 때 시작한 본인 확인이 뒤로 가기 뒤에 끝나면 보내기 전에 묻는다`
  - `src/crosscheckDraftsFifth.test.tsx > Q49 되살린 문서가 같은 창의 다음 문서에 남긴 영역을 확인 없이 덮지 않는다`
- **Team browser, real server, synthetic photo, 1366×768.** Original case three passes, then two Q47 expected failures, then one original pass and one Q47 expected failure together after formatting. Four ordinary passes and three expected failures, zero unexpected failures or skips. Playwright includes expected failures in its passing total. The original and controlled cases were:
  - `e2e-team/second-label.spec.ts:264:5 › 표시를 지우는 요청 1366×768 영역: 지울 표시로 확대해 열고, 사유 없이는 지울 수 없다`
  - `e2e-team/crosscheck-decision-fifth.spec.ts:20:1 › Q47 확정 답을 받은 뒤 목록을 기다리는 동안에도 결정을 알린다`

**Limits.** No full suites, hosted replay, real browser cache eviction or OS crash, real full storage, company sign-in journey, live downgrade, large-mask timing or GPU work. The historical hosted failure's cause remains unverified. No product screens changed. The browser, isolated team servers and identity provider ran under the team wrapper and exited with it. The build, Python, measurement, Node and test processes ended. The final listing found only the checking shell and no listener on either test port. No detached work to stop. `mvr --drop` removed the checkout.

## Sixth reading

Reviewed joint head `0278251968c7`, including `cf7513eb87` and `294a77d12f`.
**A — Do not sign.** Q50–52 are closed, but the guard misses tests skipped in every lane (Q53, Q54, Q56).
**B — Sign.** The confirmation now precedes the list refresh and cached documents can no longer send or overwrite newer drafts, with only a delayed undo message left on the test-only line screen (Q57).

### Server and CI

| Finding | Severity | Place | Input, observed result and required result | Strict case in `backend/tests/test_crosscheck_late_sixth_2026_12_30.py` |
|---|---|---|---|---|
| Q53 | MAJOR | `scripts/ci/nowhere.py:169–181` | An unconditional `pytest.skip('waiting')` precedes an assertion. Collection sees no mark. The function names no variable and is not a fixture, so the guard reports nothing. The assertion cannot run in any lane. Require an explicit exception or report it. This is the documented blind spot. | `test_body_that_always_skips` |
| Q54 | MAJOR | `scripts/ci/nowhere.py:28,150–151` | A legal bare `@pytest.mark.skip` never reaches the collector because the text filter requires an opening parenthesis. Discovery lists the file and the guard gives an empty answer. Report this skip as for a mark with parentheses. | `test_plain_skip_mark` |
| Q55 | MEDIUM | `backend/api/v2/duplicate_labels.py:153–158,217–228`, `moves.py:230–239` | Move an older photo to another label. Between the rename and catalogue commit both file reads use the old path. The label and file digest survive, but the pixel hash is missing and a different PNG of the same pixels under the other label escapes the duplicate conflict check. After a second fill both hash and conflict appear. Resolve the new path after the move commits. No verdict change demonstrated. | `test_fill_during_rename` |
| Q56 | MAJOR | `scripts/ci/nowhere.py:155–168` | Without the engine, pytest skips an entire module. With it, the module opens and one test runs, but a second test still has an unconditional skip mark. Both collectors report the skips. The guard checks only the original module name against the engine results and reports nothing. Check the newly visible tests individually. | `test_module_opens_but_test_stays_closed` |

**Before and after, development server.** The only three lines deleted in the fifth Python file were its three expected-failure decorators. In one group rollback to `cf7513eb87^1` of `suite.py`, `related_checks.py` and `duplicate_labels.py`, two controls passed and these four failed in `backend/tests/test_crosscheck_late_fifth_2026_12_30.py`. With those files restored all six passed.

- Q50 closed. `backend/tests/test_crosscheck_late_fifth_2026_12_30.py::test_imported_autouse` missed the engine file before. Discovery now follows the imported fixture to its decorator.
- Q51 closed. `backend/tests/test_crosscheck_late_fifth_2026_12_30.py::test_changed_fixture[support]` and `backend/tests/test_crosscheck_late_fifth_2026_12_30.py::test_changed_fixture[conftest]` selected nothing before. The consumer walk now includes the package, conftest and its imports.
- Q52 closed. `backend/tests/test_crosscheck_late_fifth_2026_12_30.py::test_historical_photos_are_not_all_read_per_chunk` counted four full comparisons over 301 rows before and two now. Chunks update current rows under the project lock only for matching file digests and missing pixel hashes. A full save settles dependent data at the end and can also run earlier for new duplicates. I found no label overwrite or cross-photo hash assignment. Q55 concerns a hash never filled during this run.

**Time limit.** A real overrun ends red. `ci-fast.yml:69–121` gives each of four parts 25 minutes. `suite.py:252–327` uses estimated seconds only to distribute files. It waits for every nonempty process and returns a failure for a nonzero exit. A wait timeout prints progress and continues waiting. There is no cutoff that counts the unrun remainder as passed. I did not time a hosted run.

**Five skips.** All five belong to `backend/tests/test_late_requests_second_2026_12_30.py::test_a_fixture_of_a_conftest_is_followed`. None reaches the discovery assertion in any lane. Line 802 skips these parameter combinations unconditionally, before even creating the fixture package. Other placements exercise their individual features. The fifth placement adds an intermediate fixture. All five independent checks in `test_five_omitted_combinations` passed. These deliberate omissions are distinguishable from a silently missing test if someone reads the pytest skips. A green guard alone cannot establish coverage.

| Parameter suffix | Runs in any lane in the author's case? | Independent check |
|---|---|---|
| `[through-another--import pytest\n@pytest.fixture\ndef train(): pass\ndef test_it(train): pass\n-False]` | No | `shadowed` |
| `[through-another--import pytest\n@pytest.fixture\ndef model(train): pass\ndef test_it(model): pass\n-True]` | No | `nested` |
| `[through-another-(autouse=False)-def test_it(): pass\n-False]` | No | `manual` |
| `[through-another-(autouse=True)-def test_it(): pass\n-True]` | No | `auto` |
| `[through-another-(name='engine')-def test_it(engine): pass\n-True]` | No | `named` |

### Pages

| Finding | Severity | Place | Input, observed result and required result | Strict case |
|---|---|---|---|---|
| Q57 | MEDIUM | `web/src/screens/inspection/LineReview.tsx:111–132,167,542–547` | With the line gate opened for testing, reject a photo, wait for the next button, press Z and hold the new queue GET. The PUT succeeds and a separate queue read already contains the photo again. The page still says “확정을 되돌리는 중입니다.” until refresh finishes. Acknowledge the stored undo immediately and keep navigation locked separately. The distinction added for a saved verdict excludes undo (`verdict: null`). | `web/e2e-http/crosscheck-decision-sixth.spec.ts:6:1 › Q57 되돌림을 저장한 뒤의 안내 @opened` |

**Rollback evidence on mvr.** I restored the production files from `294a77d12f^1` separately for the decision and for the two draft tests together. The assertions stayed intact. All temporary rollbacks were undone.

- Q47 closed. `e2e-team/crosscheck-decision-fifth.spec.ts:20:1 › Q47 확정 답을 받은 뒤 목록을 기다리는 동안에도 결정을 알린다` failed once on rollback. Both versions returned 200 and an independent read confirmed the change. Previously the warning cleared and the success appeared only when I released the queue. Now `ReviewAssignment.tsx:220–242` shows success before invalidation. The controlled case and all nine cases in `web/e2e-team/second-label.spec.ts` passed, including the region at 1366×768 and 1920×1080.
- Q48 closed. `src/crosscheckDraftsFifth.test.tsx > Q48 떠날 때 시작한 본인 확인이 뒤로 가기 뒤에 끝나면 보내기 전에 묻는다` sent one PUT after restoration on rollback. `windowDraft.ts:375–405,679–686` now checks the permanent flag both before and after waiting for the owner, and ignores a late write answer.
- Q49 closed. `src/crosscheckDraftsFifth.test.tsx > Q49 되살린 문서가 같은 창의 다음 문서에 남긴 영역을 확인 없이 덮지 않는다` erased the next document's copy and put the earlier edit on the server on rollback. The cached document now refuses edits, reads cannot clear a newer copy, and restoration requests a reload even for a previously clean editor. Normal sign-out needs no warning on the sign-in page about unknown windows under the stated ruling. The account-link text and manual points 4–5 cover the browser-only question and repeated questions if answers could not be saved.

### Box editor follow-up

The unchanged `web/e2e-http/editor-history.spec.ts:535` case passed five times at `0278251968c7`. Neither a silent retry nor a false confirmation occurred. Four new browser controls in `web/e2e-http/crosscheck-decision-sixth.spec.ts` count every annotation PUT and independently read both server records. The original spec resets **before** forwarding.

| Reset or intervention | Server and screen |
|---|---|
| Before forwarding | One PUT attempt, both original records unchanged, first photo still open, retry visible. Clicking it made the second attempt with the same original revision. Only the first photo became reviewed and its revision rose once. No saved time appeared on the next photo. |
| After a successful commit | One PUT. A fresh read found a newer revision with the same drawing and confirmation. Only then did the editor advance. The second photo remained untouched. |
| Hold only the following counts GET | The hosted symptom is reproducible. After 16 seconds there was one attempted PUT, no button, “저장 중…”, the first photo still open and neither photo reviewed. Releasing the read exposed the button. Manual retry then worked as above. |
| A second editor saves a box before retry | The retry still carried revision zero. The server refused the stale write, the page reported the conflict, the other editor's box survived at revision one and the second photo stayed unchanged. |

`useBoxEdits.ts:389–449,471–491` waits for the read on an uncertain outcome and stops the flush on failure. `api/hooks.ts:659–681` and `api/http/index.ts:414–420,457–467` read counts and photos. The request has no application deadline (`api/http/client.ts:224–245`). A pending read can therefore delay retry until the network answers or fails. It does not mark the work saved. The button is the error state, not evidence that a write began. Check the attempted PUT, then the completed verification GETs before asserting the retry. The pre-send key guard can also decline early input. The hosted log alone cannot identify which event occurred. These controls pass and do not assert a new 15-second product deadline.

`detection.py:106–120` checks the submitted revision inside the transaction in `routes.py:4236–4250`. `DetectionEditor.tsx:854–883` checks the current photo ID and the saved confirmation and boxes before moving. Save status belongs to the photo and revision (`useBoxEdits.ts:716–731`). These paths have no dependency on the reading draft lifecycle. I did not delay a successful answer across a separate manual navigation.

### Sixth reading runs

Development server (`mvr`) only, synthetic projects and isolated pytest trees. Each row is a separate run. Counts separate expected failures from ordinary passes.

| Scope | Passed | Failed | Expected failures | Skipped |
|---|---:|---:|---:|---:|
| Fifth Python file on the group rollback | 2 | 4 | 0 | 0 |
| Fifth draft file on rollback, Q48 and Q49 only | 0 | 2 | 0 | 2 filtered |
| Controlled Q47 on rollback | 0 | 1 | 0 | 0 |
| Restored team browser, controlled Q47 and second-label | 10 | 0 | 0 | 0 |
| Fifth and sixth Python files plus three static guards, before adding Q56 and five controls | 74 | 0 | 3 | 0 |
| Author's second late-request file, selected fixture, dependency, fallback, runner and concurrent fill tests | 50 | 0 | 0 | 5 (116 deselected) |
| Final fifth and sixth Python files with `test_opened_server.py`, `test_service_text_encoding.py`, `test_release_gate.py` | 79 | 0 | 4 | 0 |
| Vitest, `crosscheckDraftsFifth`, `useDraft.cases`, `decisionTold`, `LineReview`, `crosscheckListread` | 87 | 0 | 1 | 0 |
| Opened HTTP line screen, Q57 initial probe | 0 | 0 | 1 | 0 |
| Opened HTTP line screen, Q57 after formatting and allowing time for a render | 0 | 0 | 1 | 0 |
| Unchanged editor-history case at line 535, five repeats | 5 | 0 | 0 | 0 |
| Final HTTP reader file, four box controls and Q57 | 4 | 0 | 1 | 0 |

Across the final runs, counting each selected case once except the five requested repeats, **235 passed, 0 unexpected failures, 6 expected failures and 5 skipped**. Playwright counts Q57 in its passing total. Vitest's existing expected failure was `src/crosscheckListread.test.tsx > Y9 미리 읽은 뒤 더 앞선 불합격이 도착하면 현재 첫 사진을 맡고 연다`. The rollback failures and their exact names appear above. An intermediate Python collection stopped at a stray period in the added controls before running tests. I removed it. The first formatting and lint checks flagged a tuple layout and an unused initializer. After correction and again after the box additions, Prettier and ESLint passed for the reader spec and project `tsc --noEmit` passed.

No full backend or web suite, hosted jobs, engine training, private data, actual browser crash or forced cache eviction. The draft checks used simulated lifecycle events. The team and HTTP cases used real isolated servers. All pytest, Node, browser and test-server processes finished. A final process listing found only the checking shell and neither fixed port listening. The development checkout was dropped.

## Seventh reading — server

**Do not sign.** The joined check can say every test ran even though pytest deselected one parameter or an expected failure in setup prevented the body from running.

Reviewed `847b6f0b92`, including `661fe3ac35`. **Q53–56 close on their original cases.** The four deleted lines in `backend/tests/test_crosscheck_late_sixth_2026_12_30.py` are exactly the four strict expected-failure decorators.

### Before and after

One group rollback of `scripts/ci/{nowhere,related_checks,suite}.py` and `backend/api/v2/duplicate_labels.py` to `847b6f0b92^1` left all five fixture controls passing and produced exactly the four failures below. I restored those files. The reader's nine cases and the author's 21 joined-outcome cases then passed together on mvr.

| Closed | Failing node on rollback, passing on the repair | Why |
|---|---|---|
| Q53 | `backend/tests/test_crosscheck_late_sixth_2026_12_30.py::test_body_that_always_skips` | `nowhere.py:145–161,192` checks the unconditional call. An actual skip inside a test produces a skipped XML record even for a conditional call. |
| Q54 | `backend/tests/test_crosscheck_late_sixth_2026_12_30.py::test_plain_skip_mark` | The collection filter accepts “skip” without parentheses. The joined result also sees the bare decorator. |
| Q55 | `backend/tests/test_crosscheck_late_sixth_2026_12_30.py::test_fill_during_rename` | After a missing file or a digest mismatch, `duplicate_labels.py:153–171` takes the project lock, checks the current record and reads its file before unlocking. The original rename interval now produces the hash on that fill. |
| Q56 | `backend/tests/test_crosscheck_late_sixth_2026_12_30.py::test_module_opens_but_test_stays_closed` | `nowhere.py:186–196` includes newly exposed items. `outcomes.py:83–88` ignores the whole-file skip once an item appears and checks each emitted item. |

### What is joined

- `.github/workflows/ci.yml:66–74,167–175,221–254,288–296,382–390,425–458` covers eight backend shards with three XMLs each, three engine shards and one each for anomaly, smartlabel and Linux integrations, plus two XMLs for Windows. That is 15 named downloads and 32 XML files. The last job needs all six jobs or matrices and runs after failures unless cancelled. A missing download or wrong count fails the join. With no matches the download itself can fail. A cancelled workflow is not a completed success. A prior failure can leave useful XML and a green join while the parent workflow still fails.
- Each upload uses a stable name, overwrite and seven days' retention. A retry that uploads replaces that name. The download uses the run ID, with no attempt check in `outcomes.py`. Other, untouched shards can therefore contribute an earlier attempt. The join cannot detect a stale artifact if a new attempt didn't replace it. A failed job still fails its workflow. For separate runs `related_checks.py:264–281` accepts **any** completed success among the exact commit's returned runs, even alongside a later failure. I checked that rule with supplied records, without using a hosted account.
- The join covers Python in `backend/tests` and `integrations/tests`. It reads the emitted identities, including class and parameter, not an inventory from before deselection. It rejects a listed test when it runs again or disappears, including a rename. Passing or failing counts as execution. A normal expected failure counts and an explicit `run=False` with the pytest `[NOTRUN]` prefix does not. A fixture error counts as a failure and the producer job goes red. That is different from a fixture reporting an expected failure.
- Keep a nonpublished fixture exception in a separate local overlay read by the local check only. In the published tree default to no extra exceptions and validate that any loaded overlay names an existing local test.

### Ten lines checked against the tests

| Lines in `scripts/ci/skipped-everywhere.txt` | Result |
|---|---|
| 6 | Matches. `test_api_v2_segmentation.py:282–285` requires an explicit GPU smoke run. |
| 7, 8, 9 | Match. The cancellation and both journeys take the CUDA fixture in `test_getitune_cuda.py:14–43`, which checks Linux, the interpreter and a visible device. |
| 10 | Incorrect. `test_getitune_cuda.py:93–106` needs the interpreter and deliberately hides the devices. `suite.py:39,247` excludes that whole file from the engine lane. The specific test passed on mvr with devices hidden. |
| 11 | Matches. `test_smartlabel_cold_start.py:13–18` asks for a CUDA interpreter and weights. The hosted job sets the CPU variant only. |
| 42, 43, 44 | Match. `test_ocr_family.py:263–272,395–403,326–334` checks installed assets and, for training, a separate worker. |
| 47 | Matches. `test_v2_enhancement.py:271–282` requires the optional restoration interpreter. |

The five old `through-another` combinations are no longer generated by the author's matrix. The reader still runs those five controls. I checked prerequisites for these ten lines, not whether every promised manual run happened.

### New findings

The cases below are strict expected failures in `backend/tests/test_crosscheck_late_seventh_2026_12_30.py`. The first two used real pytest runs on small synthetic trees. They did not require a failing producer job.

| Number | Severity | Place | Input, result and required distinction | Case |
|---|---|---|---|---|
| Q58 | MAJOR | `scripts/ci/outcomes.py:68–75,102–114` | A collection hook deselects the second of two parameters and reports the deselection to pytest. Only the first runs. The XML contains only that one. A single emitted case covers the entire file for the join, which reports success. Compare against the identities collected before deselection, including each parameter. | `test_deselected_parameter` |
| Q59 | MAJOR | `scripts/ci/outcomes.py:56–65,85–88` | A device fixture calls `pytest.xfail` during setup. The body never writes its entry marker. Pytest emits an expected failure without the NOTRUN prefix and the join counts the body as executed. Record whether the call phase was entered. This is separate from an expected failure inside the body. | `test_setup_xfail` |
| Q60 | MEDIUM | `scripts/ci/outcomes.py:30–40,77–88`, `skipped-everywhere.txt:10` | The list says a free GPU is needed for a case that hides all devices. The reason is never consulted after parsing. Even a fixture with an exception for a GPU and an actual skip for a camera passes the join. Recheck the reason when a prerequisite changes. | `test_hidden_devices_reason`, `test_wrong_prerequisite` |
| Q61 | MEDIUM | `scripts/ci/outcomes.py:95–104` | Replace a missing engine result with valid XML containing zero test cases. With the same file covered by the ordinary lane, the join changes from red to green and prints “nothing” for the engine. Require evidence from each expected producer. A normal pytest invocation with nothing collected ordinarily exits nonzero, so this demonstrates a false green **join**, not a successful full workflow. | `test_empty_lane_result` |
| Q62 | MEDIUM | `backend/api/v2/duplicate_labels.py:205–217,275–292` | The author disclosed a reused pathname. I moved a rotated older photo and then moved its already upright copy, under the same filename, into the vacated place. The cheap header check reads the second photo and sees no rotation, so it never asks `_content` to validate the first. The scan records completion without its upright digest. Even a second fill misses the conflicting labels on those identical upright pixels. Check identity before accepting a negative header result. No incorrect verdict demonstrated. | `test_reused_name_at_orientation_check` |

**Controls.** `test_names_and_parameters` uses two same-named files and the same test name in different directories. Their records remain distinct. A skipped parameter with `::` in its ID is still required even when its sibling with a dot runs. Listed cases that ran or were renamed fail the join. That is why Q58 specifically needs a case missing from the XML altogether.

### Upload contents

I inspected the shape of the rollback XML and generated one controlled failure with synthetic values (`test_result_fields`). Besides names, timings and failure text there were suite counts, timestamp, hostname, properties, a failure message attribute, assertion detail, captured standard output and an absolute temporary path. Skip reasons also travel in the XML. An assertion, print or property containing a credential could therefore carry it into the upload. The workflow uploads the XML unchanged. I found no actual credential in the probe, used no real credential as input and did not inspect any credential files. The workflow token shown in `ci.yml:455` is scoped to the later download step. The test jobs disable checkout credential persistence. These choices do not sanitize test output.

### Fast run and merge

On mvr, `test_real_fast_selection` used `backend/api/v2/store.py` as the changed path with the seventh reader file excluded from the estimate. It selected **475 files**, about **74 minutes** for the longest part. These are predictions from `seconds.json`, not measurements of a hosted run.

1. `ci-fast.yml:111–129` checks generated files on shard one. Each shard plans the same selection across four parts with three processes each. `suite.py:269–288,346–348` compares the longest estimated process to 18 minutes, emits `fits=false` and exits successfully. The log and summary state the count, estimated time, budget, that none started and that full regression decides. The backend test step is skipped, including the source guards in that step. The fast workflow can be green. The legacy comparison excludes skipped steps from its successful baselines (`related_checks.py:230–244`).
2. `CONTRIBUTING.md:36–39` calls for a maintainer to dispatch `ci.yml` on the PR head in this repository, then rerun Merge readiness. `ci-merge-gate.yml:16–40` checks out the base implementation and passes the PR head SHA to the full-regression command. A fast result alone never satisfies its query.
3. The statement that merging is impossible without that success assumes the repository actually requires this gate and does not allow a bypass for the merge in question. I could not verify that setting. The workflow file alone supplies a check result.

### Photo saves, moves and deletions

In addition to the rename interval in Q55, I ran these nodes in `backend/tests/test_late_requests_second_2026_12_30.py` on mvr.

- `test_a_photo_that_gets_another_label_in_between_has_its_hash_too` moves one and deletes another while filling. The remaining rows have hashes.
- `test_a_photo_that_moves_twice_while_it_is_looked_for_has_its_hash` exercises repeated moves during a read.
- `test_the_name_that_a_moved_photo_left_can_be_another_photos` checks a wrong path, missing ID and changed bytes.
- `test_an_older_photo_that_moves_has_its_upright_hash_in_the_same_fill` covers a vacated path without reuse.
- `test_a_save_in_between_and_a_changed_file_are_kept` checks an intervening note, changed bytes and changed catalogue digest.

I saw no lost label, duplicate row or assignment of another photo's hash. `_keep_pixels` reads the current row under lock and only updates an existing ID with the same byte digest and no pixel hash. Q62 loses the opportunity to derive a needed digest before that safeguard is reached.

### Seventh reading runs

All runs used `mvr` on the development server. These counts are for the outer pytest invocations. The nested tiny trees deliberately generate XML for passes, skips, errors and failures, including `backend/tests/test_one.py::test_example` for the upload inspection.

| Scope | Passed | Failed | Expected failures | Skipped |
|---|---:|---:|---:|---:|
| Sixth reader file on group rollback | 5 | 4 | 0 | 0 |
| Restored sixth reader file and `test_joined_outcomes_2026_12_30.py` | 30 | 0 | 0 | 0 |
| Five listed photo cases and `backend/tests/test_getitune_cuda.py::test_cuda_request_with_hidden_devices_fails_before_admission`, devices hidden | 6 | 0 | 0 | 0 (164 deselected) |
| Initial seventh reader and guards | 91 | 1 | 4 | 0 |
| Repeat of the one setup failure with `-p no:mv_free_apps` | 0 | 1 | 0 | 0 |
| Final seventh reader, `test_repository_checks.py`, `test_opened_server.py`, `test_service_text_encoding.py`, `test_release_gate.py` | 91 | 0 | 6 | 0 |
| `test_every_test_has_a_lane_2026_12_30.py` | 16 | 0 | 0 | 0 |

**Final focused runs total 143 passes, 0 unexpected failures, 6 strict expected failures and 0 skips.** The initial `backend/tests/test_crosscheck_late_seventh_2026_12_30.py::test_reused_name_at_orientation_check` failed its setup assertion both with and without the plugin. The synthetic project placed the first photo in a legacy folder, so the second move could not reuse its path. I gave the first row the storage folder used by current moves and verified actual pathname reuse before checking the missing hash. The six expected failures cover five findings, including two checks of Q60.

No whole backend suite, hosted workflow, real job retry, Windows run, browser, GPU or model training. No product changes. I did not verify repository settings, the entire exceptions list, the author's unrelated failures or the outcome of the new hosted run. All pytest processes and their children ended. The final process listing showed only the checking shell. I dropped the development checkout.

## Eighth reading — the server and the record of each test

**Do not sign.** On `cda253aaba` (including `87261304ce`) the five original reproductions are fixed. The photo change holds. The join still certifies a skipped parameter combination and a test whose decorator never called it. Both examples use ordinary pytest runs, unmodified recorder output and an empty exceptions list. These are synthetic counterexamples. I did not inspect hosted results.

| Finding | Severity | Place | Input, actual answer and required answer | Strict case in `test_crosscheck_late_eighth_2026_12_31.py` |
|---|---|---|---|---|
| Q63 | MAJOR | `scripts/ci/record.py:50–51,84–91`, `outcomes.py:71–81` | Stack two parameter decorators. The pairs (`a-b`, `c`) and (`a`, `b-c`) both display as `a-b-c`. The first skips in setup and the second passes. Of four collected combinations only three reach the XML, all passes. The join says all ran. Refuse ambiguous names or preserve distinct identities through collection and join. | `test_two_combinations_one_name` |
| Q64 | MAJOR | `scripts/ci/record.py:33–35,63–71` | A conditional decorator without `__wrapped__` returns when a camera is absent. Its wrapper is credited with `entered=yes` and the join goes green. The original test never wrote its entry marker. Require an identifiable original function or reject opaque decorators from this proof. | `test_decorator_without_wrapped` |
| Q65 | MEDIUM | `scripts/ci/record.py:21–30,79–82`, `outcomes.py:115–132` | An absolute path with a space in its first directory survives in the skip reason, the XML and the printed exception report. The promised removal should work for that directory too. | `test_spaces_in_skip_path` |
| Q66 | MEDIUM | `scripts/ci/related_checks.py:270–275` | Start a run after a green result on the same commit. During that run and after cancellation the gate still uses the older success. This follows the author's documented exception. Under the literal newest-run ruling the gate must wait for a new success. | `test_latest_start_after_success[None]`, `[cancelled]` |
| Q67 | MINOR | `scripts/ci/outcomes.py:84–87` | One lane said “camera” and the other “driver”. Both now say “camera / driver”. The list still passes because joining the old set prints the new sentence. Compare a set of distinct reasons with unambiguous boundaries. The test remains visibly listed. Both a combined reason and ordinary prose containing this separator occur in the current list (lines 10 and 46). | `test_skip_words` |

### Which repairs held

- **Q58 closed for distinct IDs.** `test_deselected_parameter` shows collection precedes deselection and the missing result turns the join red. Q63 occurs earlier, when two collected items share an ID.
- **Q59 closed for setup.** `test_setup_xfail` and `test_setup_and_inside_body` distinguish an expected failure in setup (`no`) from one inside the test (`yes`). An ordinary skip inside still needs a list entry. The author's decorator with `functools.wraps` is detected. Q64 has no link for `inspect.unwrap` to follow.
- **Q60 closed for the reported mismatch.** `test_wrong_prerequisite` rejects a different reason. The device-hiding case left the list, `suite.discover` now selects its file for the engine and the case ran with devices hidden. The list checks the normalized words, subject to Q67. It cannot establish that those words are true.
- **Q61 closed.** `test_empty_lane_result` and the joined-outcomes cases reject a missing or empty file even with coverage elsewhere. `test_partial_retry_and_full_retry` wrote a failure in attempt 1. That body counts as executed but pytest returned 1. Replacing only the failed producer in attempt 2 left the join red with “Run all jobs again”. Replacing both turned it green. A third join with both old files failed. The join checks execution, while each producer must independently succeed.
- **Q62 closed.** `test_reused_name_at_orientation_check` moved the rotated original and then its upright copy onto the vacated path. Both new labels remained, and the upright digest was recorded. `duplicate_labels.py:153–176,282–298` looks up the current ID and byte digest and reads the header under the same lock. For rotation it checks the bytes and retries a moved file. A missing or changed row leaves the scan incomplete. `_keep_pixels` updates existing matching rows only, and `settle` merges hashes into current state. Neither reapplies old labels or inserts a row. I found no lost or doubled label. A file replaced outside the catalogue with a plain header remains outside this guarantee.

### Gate and changes to the seventh file

I compared `d54929d662` with the join. Only the six strict marks, the helper, two local JUnit path assignments and the final gate assertion changed. The helper sets the repository import path, drops the JUnit prefix, keeps JUnit separately and puts the plugin's record in the lane directory. No assertion was dropped. `test_result_fields` still demonstrates why publishing raw JUnit would be unsafe. The author's `test_a_record_holds_four_fields_and_nothing_else` checks the new upload.

The reversed assertion is right for its ordered input of a failure followed by an older success. Both dates are absent, so that case alone tests a tie. With explicit start times and the older result first, `test_latest_red_and_no_completed_run` independently rejects a newer failure, an empty history, a running job alone and a cancellation alone. The implementation picks the newest **completed, non-cancelled** result among the 50 returned for that commit. Q66 records the difference from “newest run” and conflicts intentionally with the author's two fallback expectations. For a pull request, `ci-merge-gate.yml` uses the base branch's checker and the proposed head SHA. Recheck after a new run. The workflow does not itself require the check in repository settings.

### What is public and what to check on the hosted run

The XML has one attempt number and per collected item a name, with outcome and entry status if decided, plus an optional reason. No ordinary failure message, captured output, JUnit property or machine field. Names include relative filenames and raw parameter IDs. Skip text is its first normalized line up to 200 characters with a host substitution and limited path removal. Q65 shows why this is insufficient. Words in either field can reach the artifact and the join log or summary. Separately, `suite.py:295–316` prints filenames and pytest logs including failures and skips. Integration jobs also print pytest output. Do not put sensitive values in names, skips or failure output. The unpublished fixture exception now lives beside its source. Its absence from the public tree depends on omitting both files.

For the same commit and attempt, check all of the following.

1. **Backend** 1–8 must each finish three pytest processes with exit 0 and upload three XML files under `outcomes-backend-1` through `-8`.
2. **Engine** 1–3 must each pass and upload one XML under `outcomes-engine-1` through `-3`. Check the selected device file and its hidden-device case for `passed` and `entered=yes` in the record. **Anomaly** and **smartlabel** must each pass and upload one XML.
3. **Integrations** must pass with one XML. **Line PC Windows** needs both the full integration run and the separate client run to pass, with two XML files. A cancelled producer or cancelled join provides no proof.
4. **Every test ran in some lane** must download all 15 artifacts (32 XML files). Check every producer's counts, no missing, empty, older-attempt, uncollected, unlisted or stale entries, the line ending `109 on the list of what no lane runs` on this tree, and `Every test ran in at least one lane or is on the list.` Require the whole workflow to pass. A green join alone permits a failed body. Re-run all jobs together when retrying the proof.

Even that output proves only recorded pytest identities, subject to Q63 and Q64. It excludes browser and web unit jobs, cases never collected inside an otherwise collected file and the 109 listed exceptions. It cannot attest that the assertions were reached.

### Eighth reading runs

Development server via `mvr`, one invocation per row, each with `-p scripts.ci.record --record`. Counts are for the outer pytest jobs. The small child packages deliberately produce failures, skips and expected failures to exercise the recorder.

| Scope | Passed | Failed | Strict expected failures | Skipped | Deselected |
|---|---:|---:|---:|---:|---:|
| Seventh reader and `test_joined_outcomes_2026_12_30.py` | 43 | 0 | 0 | 0 | 0 |
| Eighth reader, `test_opened_server.py`, `test_release_gate.py`, `test_service_text_encoding.py`, `test_repository_checks.py`, `test_every_test_has_a_lane_2026_12_30.py` | 109 | 0 | 6 | 0 | 0 |
| Six photo cases and one device case with devices hidden | 7 | 0 | 0 | 0 | 164 |
| **Total** | **159** | **0** | **6** | **0** | **164** |

The last row of tests selected `test_fill_during_rename` from the sixth reader, `test_cuda_request_with_hidden_devices_fails_before_admission` from `test_getitune_cuda.py`, and five from `test_late_requests_second_2026_12_30.py` — `test_a_photo_that_gets_another_label_in_between_has_its_hash_too` (also deletes a row), `test_a_photo_that_moves_twice_while_it_is_looked_for_has_its_hash`, `test_a_save_in_between_and_a_changed_file_are_kept`, `test_an_older_photo_that_moves_has_its_upright_hash_in_the_same_fill` and `test_the_name_that_a_moved_photo_left_can_be_another_photos`.

I read the three outer records. All 159 passes and six expected failures had `entered=yes`. The 164 deselections had names only. The Q63 child record contained exactly three passes. I also confirmed 109 entries in the current list. No whole backend suite, hosted workflow or real job rerun, repository settings, Windows, full engine lane, model training, GPU or browser checks. I did not reproduce the four unrelated failures. All test processes ended, the final process list showed only the checking shell, and I dropped the development checkout. Only this report and the eighth reader file changed.

## Ninth reading — what the hosted checks can prove

**Do not sign.** I reviewed `00deefb7d7` with `4554b61995` and `f51e8b5854`. The five original cases are repaired. Two synthetic collections still pass the join without the intended work. One credits a different parameter combination from another lane. The other credits a function from a different module. The refined output rule also leaves machine identifiers in public text. Q75 affects the author’s own tests on this tree, even when pytest exits successfully. These examples show what the checks allow, without claiming any particular hosted test was missed or any actual account exposed.

| Finding | Severity | Place | Input and observation | Strict case in `test_crosscheck_late_ninth_2026_12_31.py` |
|---|---|---|---|---|
| Q68 | MAJOR | `scripts/ci/record.py:139–156,211–218,269–279`, `scripts/ci/outcomes.py:92–101` | Same source, different available devices. One lane collects only (`a-b`, `c`) and skips. Another collects only (`a`, `b-c`) and passes. Each collects exactly one `test_pair[a-b-c]`. Both guards accept it. The join says all ran. Preserve parameter boundaries across records or refuse the ambiguous identity. | `test_distinct_pairs_in_separate_collections` |
| Q69 | MAJOR | `scripts/ci/record.py:159–166,182–191` | A camera decorator returns an imported stand-in called `test_image` from a different directory's `test_sample.py`. Only the stand-in writes its marker. Equal basenames and qualified names earn `entered=yes` and a green join. Verify the defining source before crediting a call. | `test_decorator_uses_standin_from_another_directory` |
| Q70 | MEDIUM | `scripts/ci/record.py:52–66,93–121` | A synthetic user survives in a role's suffix and as a plain value in captured failure output or a skip. Only the special pytest temporary directory handles the user. Protect the machine identity independently of folder substitution. | `test_user_in_output` (two inputs), `test_failure_printing_environment` |
| Q71 | MEDIUM | `scripts/ci/record.py:99–110,202–215`, `scripts/ci/outcomes.py:130–153` | An environment-derived parameter contains an outside mount or a host. The XML preserves it, a missing-case line repeats it and pytest can protect the parameter from filtering as if it were a literal route. Test authors can supply public stable IDs. The recorder cannot infer from brackets that a string is public source. | `test_runtime_parameter_in_record_and_summary`, `test_dynamic_host_in_id` |
| Q72 | MEDIUM | `scripts/ci/record.py:81,104–106` | Under a recognized work directory, `test files/../../other-mount/data` survives after `<work>/`. The space stops the check for parent components. This path leaves the run folder and should cut the line. | `test_space_before_parent_segments` |
| Q73 | MINOR | `scripts/ci/related_checks.py:274–279` | A queued run with no start time says “started” at its creation time. Waiting is correct. Say “created” or “queued” when only creation is known. | `test_unstarted_queue_entry` |
| Q74 | MEDIUM | `scripts/ci/related_checks.py:287–290` | Mock history ordered by original creation, 51 runs on one commit. The oldest has a later failed retry. All rows give Refused. The single page of 50 returns Passed. Follow the remaining pages before declaring the newest start. This is conditional on pagination order and history size. I did not observe it on the hosted service. | `test_later_retry_on_an_older_page` |
| Q75 | MEDIUM | `scripts/ci/record.py:202–218,237–243,256–263`, `backend/tests/test_joined_outcomes_2026_12_30.py:179–203` | Six real passing cases change `_known` while running. The recorder recomputes each name. The original row has no outcome. A new row says `passed` with `entered=no`. A green pytest process can therefore make the join red. Freeze each identity at collection. Explicit stable IDs keep the role tests from triggering it. | `test_identity_across_changes_of_roles` |

### Collection and body entry

**Q63 closed within a collection.** The developer sees exit 4, “two collected tests have one name. Give their parameters ids that differ”, the file and node, and both tuples `('a-b', 'c')` and `('a', 'b-c')`. No body runs. That is actionable. Give unambiguous IDs to the component values. The recorder also emits `doubled`, which cannot be excused by another lane or a list entry. I checked a local definition, an inherited method and an imported test with the real backend hook.

| Selection with the collision in one file | What happens |
|---|---|
| Directory with `-k pair` or `-k plain` | Both stop. The hook runs before keyword deselection, even when the keyword excludes the bad test. |
| The offending file, or the colliding full node ID | Both stop. |
| Another file, a plain test in the offending file, or a unique parameter ID there | The requested test runs. The other combinations did not reach the hook. |

Equal function names in two different modules have different node IDs. Two ordinary definitions of the same function in one module leave only the last binding before pytest starts collecting. That is outside this check. Selecting the same item twice is allowed. The Linux integration hook imports the backend hook. Windows declares its own equivalent.

**Q64 closed for the original opaque wrapper.** For methods inherited from a base class, two linked decorators produce `yes`. With one opaque layer in either position, the status is `unknown` and the join reports “its own function cannot be identified”. Normal imported functions and aliases are covered by the author's tests. The same-basename exception in Q69 needs no modified record or forged metadata.

### What reaches public text

**Q65 closed for an ordinary outside path with spaces.** I used synthetic values. No actual account, machine environment dump or credentials were inspected.

| Input | Result and where it can appear |
|---|---|
| Two files beneath known roots on the same line | `<work>/a == <tmp>/b` and `<home>/a != <python>/tool`. The comparison survives. A recognized pytest temporary directory containing the user is itself rewritten. |
| An unrelated absolute path, including a first directory with a space, or an immediate parent escape | `<path>` ends the line. Q72 gives a missed escape. A neighboring name starting with a known root followed by a space also leaves its suffix. |
| Plain machine host, user and environment values | A standalone exact host becomes `<host>`. A username and arbitrary non-path values remain, including in public failure text. I saw the host replaced and the synthetic account retained in a child test's captured output. The XML excludes failure text. It can still contain such values through the first 200 normalized characters of a skip or a test ID. The join repeats fields from the record without another identity check. |
| Product routes, HTTP URLs and parameter IDs | Routes and URLs stay readable. IDs substitute some known roots, then preserve path-like values including ones produced at runtime. A bracketed host can bypass even the ordinary host replacement. See Q71. |
| Windows test base under the common application-data folder | Today it becomes `<path>` and the rest is lost. I support adding just the dedicated, resolved pytest base as `<tmp>` in the recorder and the output filter. Exclude the shared parent and require component boundaries and containment, including with spaces and parent components. |

The terminal writer filters pytest text, and `suite.run` filters the completed log once more. That second filter is absent from the direct integration commands. Step headers, direct writes outside pytest's writer there and non-test steps are outside this check.

### Gate, skip reasons and earlier expectations

**Q66 closed for the two fallbacks.** On the same SHA a later queued or running job gives Waiting, a cancellation, failure or timeout gives Refused, and only a completed success gives Passed. An empty history or only another SHA gives Refused. A second attempt with a later start beats a newer creation. The run number, attempt and selected timestamp agree for known starts. Equal start times favor the first returned entry, even when reversing the order reverses the verdict. This is the documented tie break. A timestamp alone cannot establish an order within that second. See Q73 and Q74 for limits.

**Q67 closed.** One bracket containing `camera / driver` accepts that one sentence and rejects two distinct skips. Adjacent brackets for camera and driver accept the two. The comparison uses a set of normalized strings. It does not establish whether a stated reason is true.

My eighth file lost exactly five marks, leaving all assertions intact. The two later-cancellation and in-progress fallbacks in the joined tests and the cancellation assertion in `test_source_ci_model_lanes.py` now reject older green results. None is weaker than the ruling. The model-lanes example lacks dates and therefore checks input order. The separate dated examples matter.

### What the next hosted run can establish

The five proposed observations are useful checks on a run. They cannot by themselves prove the five rules.

1. **Names.** Look for successful producers and join, with no duplicate diagnostic. Logs show detected collisions only. Q68 has none even in the two records considered separately.
2. **Bodies.** A zero count of `not provable` and no identification warning can be checked in the job output. Also check `not entered`, skipped and deselected records against other lanes and the list. A wrongly credited body such as Q69 looks like an ordinary pass. Q75 instead produces both an orphan and “passed before its body”, with no `not provable` count.
3. **Latest run.** Waiting and Passed need separate gate invocations. Compare against the history of that SHA, including retries, cancellations and failures. The printed winner alone cannot show which runs were omitted.
4. **Public output.** Inspect actual downloads as well as step logs and the summary. Searching for only three root prefixes cannot find a user, host or arbitrary mount elsewhere. Check both sides of comparisons and exercise synthetic examples without publishing real identifiers.
5. **Reasons.** The line with 109 exceptions, the final success sentence and no stale entries are visible. For independent confirmation compare each listed name and set of reasons with the actual records. Require all 15 producer artifacts and 32 nonempty records from the same attempt, and passing producers. The join measures entry even for a failed body.

### Ninth reading runs and the unexpected join result

Development server via `mvr`, once per row, with the recorder active. The last row repeats the first two scopes together and includes the added Q75 case. Counts refer to the outer pytest processes. Their small synthetic children deliberately produce collection errors, failures and skips.

| Scope | Passed | Failed | Strict expected failures | Skipped |
|---|---:|---:|---:|---:|
| Eighth reader and `test_joined_outcomes_2026_12_30.py` on `00deefb7d7` | 162 | 0 | 0 | 0 |
| Ninth reader on `dcdd1d8996` and the guards below | 89 | 0 | 10 | 0 |
| Final combined rerun on `f959996a1` with `-p no:mv_free_apps` | 251 | 0 | 11 | 0 |

The guards were `test_opened_server.py`, `test_service_text_encoding.py`, `test_release_gate.py` and `test_source_ci_model_lanes.py::test_exact_head_gate_passes_only_for_a_successful_full_regression_on_that_commit`. The final ninth file itself had 20 passes and 11 strict expected failures.

**Q75 is visible in both real recordings.** I read the XML and ran `outcomes.join` on each focused record with the list restricted to collected names. The first and last runs each produced 12 unresolved names, all belonging to `backend/tests/test_joined_outcomes_2026_12_30.py::test_a_folder_of_this_run_becomes_its_role_and_the_line_goes_on`. Six say “collected, and then deselected or never started” and six say “passed before its body”. In the final record 245 passes and all 11 expected failures had `entered=yes`. The other six passes had `entered=no`. The six additional rows had no outcome. The terminal showed no failed or deselected case. Disabling the app cleanup plugin did not change these diagnostics.

In my initial ninth run the path parameter of `test_user_in_output` also produced one extra name. I gave its two inputs explicit IDs and reproduced the split in an isolated child. The final join had zero unresolved names from this reader. Check the hosted join specifically for the author's role cases even when the backend job passes. I did not run the actual hosted workflow, inspect its artifacts, check repository settings, start a real retry, or run Windows, integration suites, the full backend suite, engine lanes or browser tests. All test processes ended. Only the checking shell remained at the final listing, and I dropped the development checkout.

## Tenth reading — recorder and hosted regression

**Sign the recorder repairs on `495be83486` under the tenth-round rule.** I found no real repository test credited to the wrong lane or credited without running, and no real machine identity or parent path in the Python output I examined. This signature covers the recorder only. The hosted workflow still failed, including one of my older tests. The green join measures entry even for failed tests. It cannot supply missing diagnostic text or prove that every possible runtime parameter is public. The permitted Q71 path case remains open.

| Finding | Decision | Place | What happened | Strict case in `test_crosscheck_late_tenth_2026_12_31.py` |
|---|---|---|---|---|
| Q76 | list | `test_crosscheck_late_eighth_2026_12_31.py:28–40,119–124` | Rewrite the same child test from `camera` to `driver` within one timestamp second with bytecode writes enabled. Both lane records say `camera`. The join correctly refuses the missing reason. The actual reader ran and failed. Its generated child is synthetic. | `test_skip_words_with_one_timestamp[True]` |
| Q77 | list | `test_v2_synthetic_defects.py:138–139`, `scripts/ci/suite.py:298` | The failed job dictionary is abbreviated before the filter sees it. The printed assertion loses the cause. Include the safe failure code explicitly when checking the state. | `test_training_error_visible_in_quiet_output` |
| Q78 | list | `scripts/ci/record.py:104–113,170–172,250–259` | A synthetic whole account name becomes `<user>` in a skip reason but stays in the public parameter name and the XML `ids` field. The detailed Korean note says this. The English summary promises too much. I found no actual identity in the collected names. | `test_account_in_parameter_id` |

### Q68–Q75 on this tree

The ninth file lost exactly nine mark lines. The cases and assertions are intact.

- **Q68 closed.** For one displayed name, `["a-b", "c"]` in one lane and `["a", "b-c"]` in another make the join refuse both, including when listed. The two lists travel in `ids`. Equal lists cannot distinguish values assigned the same IDs.
- **Q69 closed.** The stand-in has the same qualified name and basename but a different resolved file. It no longer earns entry. A named import can count when the collecting module lacks its own definition. An opaque decorator gives `unknown` even if it does call the underlying function.
- **Q70 closed for the three reports.** The whole synthetic account is replaced in a temporary-folder suffix, in plain text and in a captured failure. The standalone host is masked. See Q78 for IDs.
- **Q71 host case closed.** A synthetic runtime host in a parameter is replaced. The outside-path case still exposes the value in a collected name and the join can repeat it. Its strict mark stays by ruling.
- **Q72 closed.** A parent escape after a directory containing a space now cuts the line at `<path>`. The explicit pytest base becomes `<tmp>`. The parent and a hyphenated sibling are cut.
- **Q73 closed.** A queued entry with only creation time says Waiting and “created”. The known start still says “started”.
- **Q74 closed.** The more recent failed retry of an older run on page two beats a first-page success. Ten full pages of 50 trigger a refusal instead of a partial decision. These histories are simulated.
- **Q75 closed.** Changing the role map during a test leaves its collected name intact. The isolated child yields a single entered pass. The six role tests no longer create the twelve unresolved entries.

### Hosted run 52839452172

I read the join log (job 163667609891), the eight backend logs, the three engine logs, anomaly, smartlabel and the two integration logs. The join printed 15 producer summaries, `29349 tests, 109 on the list of what no lane runs` and `Every test ran in at least one lane or is on the list.` There is no Q75 line, no unrun section, no cross-lane ID conflict and no `not provable` count. The summaries include failed bodies. The per-lane counts are printed before `outcomes.report` replaces ambiguous results, so check the separate conflict heading and the exit result too.

- Backend 1 selected the published comparisons, 2 the older-Python checks, 3 the approval cases and 6 the recorder cases. The three old groups are absent from the unresolved output. The 23 published comparisons and three Python cases now have their prerequisites. The eleven impossible nested settings are excluded at parameter creation. They did not become eleven passes.
- All eight backend logs show CPython 3.10.22 installed and the pinned commit `888996cf5f` fetched. The first step **installs** the interpreter with environment updates off. Despite its title, the step does not read acceptance scripts. The selected tests later locate the interpreter, compile the scripts and exercise the receiver. A setup failure stops the job there. A syntax failure shows in the pytest step. The fetch step reads the pin, fetches just that commit and verifies its type with `git cat-file -e`. A missing pin, failed fetch or invalid commit gives a failing shell step before pytest. These failure paths were read, not induced.
- Windows reported 1,160 passes in the first Python run and four more in the client run. No pytest line showed the common application-data base. Nor did these successful tests print a `<tmp>` example. The substitution is covered by the separate fixture test. Setup, service and compiler output did contain machine paths outside the ruled Python-test boundary. I did not download the hosted XML archives.

### The two hosted failures

**Backend 3/8, job 163569102590.** The expectation of two distinct reasons is correct only if both generated sources actually run. My eighth reader rewrites one file with equal byte length. Pytest's rewritten bytecode can remain valid by size and timestamp second. Disabling the pytest cache provider does not disable Python bytecode. The development interpreter reports `sys.dont_write_bytecode=True`. The hosted workflow does not set that option. Both use Python 3.13.18 and pytest 9.0.3.

I ran the actual node `backend/tests/test_crosscheck_late_eighth_2026_12_31.py::test_skip_words` in two child processes with fixed child-source timestamps. With writes off it passed. With writes on it failed at line 124 exactly as hosted. I checked that the source now said `driver`, a rewritten cache existed, and both XML files said `camera`. That is a reproducible explanation for the hosted difference. Its log did not retain the two child files, so I cannot read their timestamps directly. Give each lane its own module directory or disable bytecode writes for these children. The join reports the actual recorded skips consistently.

**Anomaly, job 163569095600.** The only failure was `backend/tests/test_v2_synthetic_defects.py::test_synthesis_model_record[patch_resnet18-syntheticOnly]` at line 139, with 603 passes. The printed dictionary ends with `'device': 'cpu', ...}`. Pytest's assertion rewriter calls `saferepr` for a non-string assertion message. Its dictionary limit is four entries. Here those are `cancel`, `createdAt`, `createdBy` and `device`. Everything later, including any error field, is omitted. My synthetic failure gave the same assertion line with and without the recorder, and passing the plain line through `record.public` left it unchanged. A path cut would have left `<path>`. The hosted log establishes the failed state and where it was noticed. It does not establish why training failed. There is no basis to assign a particular training cause from that output.

### What the proposed Q71 refusal would reject

With the recorder enabled I collected **28,157** backend cases at the local join before adding this reader. Applying `record.names` to the complete recorded names returned **602 across 48 files**. The 46 published file counts matched exactly (599), with three more across the two omitted files. All 602 produced a path cut. Testing each component of `ids` on its own instead gives **600 across 47 files**. For example a lone slash becomes path-like when followed by the closing bracket. Thus 602 is correct for a whole-name check. There is no enabled refusal to count directly. The author's earlier denominator was 28,102. I did not rerun that earlier tree.

| Collected example | What the filter saw |
|---|---|
| `test_a_body_of_its_kind_is_read` | The `/access` route. |
| `test_a_folder_of_this_run_becomes_its_role_and_the_line_goes_on` | A comparison with a fabricated home directory. |
| `test_a_file_that_still_tells_the_pass_is_refused` | A synthetic project decision-search route and CSV query. |
| `test_a_fixture_of_a_conftest_is_followed` | A Python input string containing escaped newlines. |
| `test_malformed_or_encoded_traversal_is_refused` | Two encoded request paths from a rejection case. |
| `test_administrator_routes_refuse_member` | A DELETE route for a synthetic inference key. |
| `test_a_page_costs_the_same_whatever_was_decided_before` | The `/review/disagreements` route. |
| `test_task_specific_model_routes` | The `/results` route for an enhancement model. |
| `test_assistant_store_no_space_is_a_507_on_reads` | The `/runs` route. |
| `test_service_counter_is_optional` | The root group `/` in a bracketed ID. |

### Limits of the statement

The entry, hidden-wrapper and identical-ID qualifications hold for the cases reviewed. Entry says nothing about assertion quality. Parameter identity comes from the displayed parts, not the values. Ordinary output masks exact whole host and account words longer than two characters. Short names, embedded strings, accounts in IDs (Q78), outside paths in IDs (Q71), short root spellings and the documented neighboring directory remain exceptions. A skip reason and its parameter ID can therefore show different text. No collected backend name changed under an additional whole-account or host substitution on the development server.

The exclusions for step headers and non-Python work are material. Direct integration commands on **Linux too**, including the fast workflow, lack the second pass through `suite.run`. Text bypassing pytest's writer there also bypasses its filter. An ordinary failure message may be abbreviated even before filtering (Q77). The 109 exceptions are explicit. The printed total does not prove their prerequisites are genuine. None of these qualifications by itself demonstrated either condition that would hold this signature.

### Tenth reading runs

I used `mvr` on the development server. One collection-only invocation on `495be83486` produced 28,157 names. One focused pytest invocation on `49b8c74ac` with the recorder enabled gave **283 passed, 4 strict expected failures, 0 failed and 0 skipped**.

| Scope | Passed | Strict expected failures |
|---|---:|---:|
| Eighth reader | 9 | 0 |
| Ninth reader | 30 | 1 (Q71) |
| Tenth reader | 2 | 3 (Q76–Q78) |
| `test_joined_outcomes_2026_12_30.py` | 174 | 0 |
| `test_opened_server.py`, `test_service_text_encoding.py`, `test_release_gate.py` | 68 | 0 |

The focused XML had 287 entries with `entered=yes`, including all 22 role cases. Joining that record against the relevant list entries found zero unresolved, stale or ambiguous identities. The totals count outer pytest cases. In addition to the ordinary eighth file, the tenth reader invoked its skip-word node twice as described above, compared one synthetic job failure with and without the plugin, repeated the recorded failure once for Q77 and exercised one synthetic account ID. The child assertion failures are intentional.

I read the existing hosted logs. I did not start a hosted run, induce workflow setup failures, rerun training, run Windows, the engine lanes, integrations, browsers or the whole backend suite, or repeat the author's rollbacks. Only this report and the new reader test changed. All test processes ended. The final listing showed only the checking shell and I dropped the development checkout.

### Q76 closed after the tenth reading

Commit `49c5aaf330` starts each generated-package child with `-B`, so the next rewrite cannot reuse its bytecode. The assertions in `test_skip_words` are unchanged. Both fixed-timestamp variants now require success.

On the development server, one `mvr` pytest run with bytecode writes enabled and `--keep-duplicates` ran each reader file 20 times. The XML confirmed 20 passes each for `test_skip_words` and both timestamp variants. The eighth file had **180 passes**. The tenth had **60 passes and 40 strict expected failures** (20 each for Q77 and Q78). The three static guards passed once each (68 cases). Total **308 passed, 40 expected failures, 0 failed, 0 skipped**. I did not rerun the hosted workflow or the whole suite. All test processes ended, only the checking shell remained, and I dropped the development checkout.
