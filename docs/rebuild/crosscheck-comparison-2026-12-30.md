# Customer acceptance comparison · 2026-12-30
**No. The release cannot rely on this comparison alone.** A file can still say 합격 for a model-only pass and the comparison can accept an open gate.
These are counterexamples to the comparison at `9ff3fd62d7`. They do not establish that a deployed product returns these answers.

Places below refer to `scripts/acceptance/customer_api.py`. Evidence names omit `test_` in `backend/tests/test_crosscheck_comparison_2026_12_30.py`. Each strict xfail requires a completed check that returned no error. The tests use hand-built answers, including sparse published schemas where indicated.

| ID | Severity | Place | Accepted answer | Required answer | How shown |
|---|---|---|---|---|---|
| G1 | MAJOR | customer_api.py:483,492,1396 | CSV appends another 판정. The first still says 합격, the last says 재검. DictReader keeps the last and rewriting replaces both. | One unambiguous verdict of 재검. Reject duplicate headers before rewriting. | first_csv_verdict |
| G2 | MAJOR | customer_api.py:957,965,1171,1224,1256,1467 | Added capabilities advertise automatic pass or line input with empty lineKeys. Absent old fields also admit newly open home, designation, calibration or evidence. | Both offered flags false independently of key count. Validate new gate fields even when absent at publication. | capabilities_must_close, new_lock_fields |
| G3 | MEDIUM | customer_api.py:377-382 | Held criterion enables an exception or designation validationMissed falls from 1 to 0 while missed stays 1. | Require exceptionEnabled false and verify replayed misses against evidence. These paths have unconditional exceptions. | operations_enables, designation_erases |
| G4 | MEDIUM | customer_api.py:1055-1068 | Correct new queue ID carries decision OK and earlierPass false. | Pending model-only release hold has no decision and needs its earlier-pass warning (review_queue.py:748). | review_entry |
| G5 | MEDIUM | customer_api.py:856,1219 | Both sweeps empty despite a 0.99 defect prediction of good. No current point or miss is checked. | Require a current point, including its missed defect (evaluation_charts.py:227). Requires an incomplete baseline. | no_point |
| G6 | MEDIUM | customer_api.py:1078,1268 | True as a perfect yield or False as a sample count. | Numeric rates and whole sample counts must exclude booleans. | yield_is_not, sample_is_not |
| G7 | MEDIUM | customer_api.py:1103 | A recipe without available weights gains a pretrained choice and default. | Check that recipe's file availability (training_options.py:192). | unavailable_recipe |
| G8 | MINOR | customer_api.py:1291 | A 422 becomes 200 with available as text "false" and mapUrl true. | Require a boolean and a meaningful URL or reason. | an_explanation |
| G9 | MAJOR | customer_api.py:608-615,685 | Stored 불합격 becomes 합격 under the same ID. With an address, even the queued decision ID can change. | Preserve the decision and comparable body, or prove an authorized revision. A boolean address and four queue columns lose evidence. | restore_keeps, waiting_number |
| G10 | MAJOR | customer_api.py:651,681-690 | A zero-change passes_changed notice excuses a missing decision. A failed alert of another kind also suffices. Attempts jump from 0 to 8 without evidence or start at 8 in a short history. | Prove coverage of each changed decision and reconcile counters, failures and consecutive attempts. | unrelated_summary, failed_instead, waiting_attempt, new_number |
| G11 | MAJOR | customer_api.py:677-686,1509 | Two new receipts for one success, a receipt without an attempt, the wrong decision, or a success still waiting. | Match each new receipt once to the right attempt and decision. Only the saved prefix is protected against repeats. | new_receipts |
| G12 | MAJOR | customer_api.py:414-416,564,662,699 | Restore claims reentryRequired but enabled stays true with a different receiver. Accepted with or without an address in the current ledger. | Before re-registration require no address, disabled delivery and no sender identity. | restore_still_offers |
| G13 | MEDIUM | customer_api.py:706-713,733-741 | An already delivered ID permits pendingCount 1 across two empty queues. A restored alert can lack both its count and project. | Count genuinely possible intermediate entries. Require held alert totals and names. | already_delivered, held_alert |
| G14 | MEDIUM | customer_api.py:529-536 | At noon UTC a newly added UTC+14 zone advances published drift to tomorrow. An unchanged window ending yesterday also passes. | Use the installed zone (customer_life.sh:102 sets UTC) and recorded request times on both sides. Validate unchanged windows too. | answer_chooses, yesterday |
| G15 | MEDIUM | customer_api.py:531-536 | A day with volume 0 but otherModels 4 is cloned into a new empty day on restore. That counter was absent at publication. | Account for all models (drift.py:86). A new empty day must have no photos. | restore_clones |
| G16 | MEDIUM | customer_api.py:554-557 | Restore changes the affected project's name for an unrelated alert. The restored row overwrites the expected row by ID. | Preserve shared project metadata when rebuilding alert membership. | restore_replaces |
| G17 | MEDIUM | customer_api.py:1360 | Admin summary omits writeRestriction on both versions despite a known confined or unrestricted unit. | Require the field on the closed release before checking its value. | silent_admin |
| G18 | MEDIUM | customer_api.py:775,795 | Permission failure reading the running unit plus unknown counts as success. | In the service journey report missing evidence. Keep intentional manual starts distinct. | running_unit |
| G19 | MEDIUM | customer_api.py:778-789,801 | Read-only program root and writable data yield applied even with a writable backend mount. | Check unexpected writable program subtrees as well as the two roots. | program_subtree |
| G20 | MEDIUM | customer_api.py:935,1181,1467 | One processed NG stays NG, but run detail adds OK 1 or REVIEW 1. The list still totals one. | Zero held still requires the same verdict histogram, including absent buckets. | zero_bucket |
| G21 | MAJOR | customer_api.py:1551,1576-1585 | The live re-read accepts decision null and verdict OK both before and after moving the copy. After moving there is no verdict check outside 합격. | On closed steps and continuation require the prior model-only pass to await a person on every read. A consistently wrong snapshot fails separately. | live_copy_check |
| G22 | MEDIUM | customer_api.py:427-431 | Cleared facts plus met false and a notice of true, spaces or “자동 합격이 가능합니다.” | Require a meaningful explanation of the hold. | removed_proof |
| G23 | MEDIUM | customer_api.py:448-460 | One sampled reject out of ten gives 120 to 110 reviews per 100 photos. | Require ordered bounds within 0–100% consistent with the counted sample. | impossible_sample |

## A · Closed release

The final comparison still checks unchanged ruled 200 answers. It refuses unchanged model-only passes on photos and rows, a dropped JSONL row, a non-true home hold replacing false, and a policy incompatible with the active model's photos. Missing indexed values return the absent marker. G2 concerns additions and G5 starts empty. Shortening an existing sweep fails.

## B · Delivery after restore

A frozen queue rejects removal of a waiting row or a changed attempt list. A second logged attempt after a known success fails. The address can legitimately disappear and an upgrade can combine notices, but the script never proves which decisions the summary covered. G9 reads a synthetic SQLite queue through keep_notices and notices_in. G11 and G12 include snapshot's final listener and restore checks. No receiver was contacted.

## C · Calendar and restore

For drift and operation trends the script shifts days, advances start and end and uses the first departing row as a template. It checks the new last date at comparison time or ten minutes earlier in the reported zone. It rejects a departing nonzero total or volume and changed retained volume, passToFail and yield. Drift generatedAt is separately exempt. Other restore allowances include backup and disk state, request times, paths, service measurements, copy and evidence timestamps, acceleration, and webhook state (TO_DATE, AGAIN and between). The move marker permits removing the single unlisted copy alert. G16 needs no midnight.

## D · Write confinement

Explicit wrong states fail for a measured confined unit. The deepest mount wins for the queried path. A legacy registration without a recorded result can legitimately say unknown (server_setup.py:715). still leaves writeRestriction intact, but AGAIN exempts it on restore and snapshot checks only a present field. Tests simulate service output and mounts.

## E · Held passes

With a known model-only pass, both zero and two reviews instead of one fail. A human OK is excluded, a prior revision is recognized, and a hold with no certification fails on removal of proof. The operator move preserves the digest and changes the expected path to 재검. File identity does not prove the page still holds the pass.

## F · Coverage in the four existing files

- `test_closed_release_answers_2026_12_30.py` catches replayed counts, changed sweep length/order, openings at known points, and lost keys when line service is offered. It lacks G1–G8's duplicate columns, absent gates, allowed scalar changes, mixed types and already empty sweep. The published capabilities model at `888996cf5f` has neither offered flag. Its webhook has no reentryRequired field.
- `test_held_passes_answers_2026_12_30.py` catches changed existing verdicts, missing, doubled or misnamed queue entries, an extra pass when holds exist, and a nonintegral sample. Its midnight mutations test retained counts and dates. They do not cover G4, G6, G14–G15 or G20–G23. The shared snapshot fixture replaces verify_passes.
- `test_journey_notices_2026_12_30.py` catches missing attempts, duplicated logged successes, outright loss, wrong explicit measurements and wrong mount selection. It expressly permits substitution by a summary and tests unknown for a manual start. It lacks G9–G13's body, attribution, receipt and receiver checks and G17–G19's silent or unreadable service and writable subtree. The restore tests in closed_release_answers require reentryRequired but do not reject a new receiver or G16.
- `test_acceptance_comparison_2026_12_30.py` checks an evaluation sheet timestamp exception while rejecting a changed defect count and model. It provides no independent check for the gaps above.

First five-file mvr run at `30d45fa7c` had 254 passed, 43 strict xfailed, 0 skipped and two setup failures in this review. `backend/tests/test_crosscheck_comparison_2026_12_30.py::test_live_copy_check_accepts_a_model_pass[True]` needed the destination directory. `backend/tests/test_crosscheck_comparison_2026_12_30.py::test_restore_keeps_the_wrong_verdict_in_the_queue` needed the backup step for logging. Both fixtures were corrected. Earlier mvr launches with bare python and pytest exited before collection.

At `26ffa42f0c` the development server ran the four files above plus `test_crosscheck_comparison_2026_12_30.py` in full. Both mvr runs had **254 passed, 45 strict xfailed, 0 failed, 0 skipped**. The first used `-p no:mv_free_apps` and the second used the default plugin. All 45 accepted wrong answers are in the new file. They cover 7 MAJOR, 15 MEDIUM and 1 MINOR findings. No product, script or prior test changed. No full backend suite, real installation, live unit, external delivery or browser was exercised.

The two unsuccessful launch shells and all three pytest processes exited. No listener, detached process or service was started. The final checkout process inventory was empty and `mvr --drop` removed the development checkout and temporary files.
