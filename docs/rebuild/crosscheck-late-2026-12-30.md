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
