**Do not sign the comparison at `294a77d12f`.** It can accept a lost notice, a reversed verdict and a known miss reported as zero.

## Third reading

Places refer to `scripts/acceptance/customer_api.py` unless otherwise specified. Cases omit `test_` in `backend/tests/test_crosscheck_life_2026_12_30.py`.

| ID | Severity | Place | Input | Accepted as | Required | Case |
|---|---|---|---|---|---|---|
| K40 | MEDIUM | 1673–75,2364–72,2378–83 | Catalogue defaults [0.75,0.25,0] become [0.75,0.25,1e-13]. | Zero under the shared absolute tolerance of 1e-12. | Permit only an exact numeric zero. | nonzero_share |
| K41 | MAJOR | 995–1006 | Same decision and final reject. Receipt changes initialVerdict to 합격, modelVerdict to OK, or humanVerdict from NG to null. | Field present, same decision. | Preserve the recorded verdicts on an unchanged reject. | changed_notice_fact |
| K42 | MAJOR | 1054–63,1122–28,2853–66 | On return a second project's published reject arrives as a pass under a fresh number. This project has no receiver. | Only the journey project's list is consulted. | Check every project's earlier decisions and whether it can send. | other_project_receipt |
| K43 | MAJOR | 2833–40,2917–24 | A pending decision disappears between removal backup and retained snapshot. Its only new attempt times out. An old receipt has the same number. | Counts that earlier receipt at this step. | Record a listener boundary at backup. Require evidence of delivery after it. | stale_receipt_before_removal |
| K44 | MAJOR | 1164–84,1190–98,1223–33 | One unattempted alert, zero first failures in both queues. Page shows one retry at attempt 0. | ID known, within maximum. | Require evidence of first failure as in `alert_retries.py:48–54`. | unattempted_retry |
| K45 | MAJOR | 1930–53 | One test defect and one miss. New modelUse says usable with split null and zero misses, or 2 test misses. | New split selects its own lower bound. No upper bound. | Require the known cohort and a count within its known defect total. | model_use_bounds |
| K46 | MEDIUM | 328–39,2298–2300 | No labelOrder, labels reverse key order on update or return. | Equal dictionaries. | Compare the effective browser order, including fallback in `web/src/api/http/mapping.ts:296`. | implicit_class_order |
| K47 | MAJOR | 2995–3005 | Final update reread changes an NG outside the pass folder to REVIEW. | Only new passes and old pass holds checked. | A published reject remains a reject. | lost_rejection_on_reread |
| K48 | MEDIUM | 607–13 | A held model draws one reject and says toPerson=true. | Boolean equals 1 before normalization. | Require a count before removing the change. | boolean_workload |
| K49 | MAJOR | 2014–35 | Initial 재검 and model OK. Only a partial automaticPass assignment or a date without a time makes the new firstAnswer say 합격. | Accepts that pass. | `operation_trends.py:215–55` and `field_evidence.py:528–41,577–92` give 재검. The author's comparison test replaces the assignment reader. | no_proof_of_initial_pass |
| K50 | MEDIUM | 2223,2305 | Newly added defaults.splitRatios is empty or [1,1,1]. | Every item numeric. | Require three feasible shares summing to one. | new_split_defaults |
| K51 | MAJOR | 2660–62,2833–40,2853–66 | Alert 2 joins after the removal backup. Retained queue and page have one pending. On reinstall both have zero, without attempt or receipt. | Reinstall compares against the earlier empty backup. Only attempts are read from the retained queue. | Reconcile the retained snapshot too. | notice_created_between_backup_and_removal |

### Original cases on the joined code

Closed here means the exact original difference is refused. Related new inputs have separate numbers.

| ID | Status | Place and reason |
|---|---|---|
| K23 | Closed | 2905–16,2927–36 compare the earlier snapshot against the archive for each project. The reverse order is checked at 2833–40,2917–24. See K43 and K51. |
| K24 | Closed | 966–1006 require the queued photo hash and alert value to arrive. See K41 for changes to values. |
| K25 | Closed | 1054–55,2862–63 compare receipts against the known body through return. See K42 for a new number. |
| K26 | Closed | 1164–98,1223–33 require evidence for the ID, type and upper attempt bound. See K44. |
| K27 | Closed | 605–12 round the daily load from the count and recomputed bounds. See K48. |
| K28 | Closed | 2748–57 apply the sample exception only at update and restore. |
| K29 | Closed | 2014–44 derive the original verdict of the run from its model and history. See K49. |
| K30 | Closed | 1886–93,1930–53 bound misclassifications and require the known miss for the supplied split. See K45. |
| K31 | Closed | 322–52,381–89 quote reserved punctuation before classifying a change as an addition. |
| K32 | Closed | 714–30 compare luminance per pixel as well as block means. Section 9.3 documents remaining colour and contrast limits. |
| K33 | Closed | 2418–45,2690–96,2715–17 restrict missing-map reasons by the published photo's evaluated split. |
| K34 | Closed | 1311–16 split the quoted environment into assignments and match the whole name. |
| K35 | Closed | 2579–88,2633–36,2648–49 refuse repeated keys on both sides of a refusal. |
| K36 | Closed | 2995–98 compare verdict, human decision, revision and review flag on return. See K47 for update. |
| K37 | Closed | 2984–3006 the held count survives the separate per-row check. |
| K38 | Closed | 2463–91,2522–30 check the marks in the label files before confirming empty. |
| K39 | Closed | 2187–91,2298–2300 check the exact added order against published browser order. See K46 for absence. |

**Split ratios.** The zero rule starts from an integer zero in the published default list and applies only to the corresponding positions at update and restore. The control accepts 0 → 0.0 there. It rejects a changed nonzero ratio, 1 → 1.0, booleans, null, both length changes, the same conversion in ranges or on another route, and the exception on return or reinstall. K40 is a tolerance error in this position. K50 is the distinct rule for a newly added list. The author's nonzero control uses .01, outside the tolerance.

**Product review.** Classification boards use `/photos/counts` (`routes.py:1733–53`, `web/src/api/http/index.ts:418–19,494–513`). Existing orders stay. For an old catalogue without one, `label_order.py:21–47` places canonical array indices below 4294967295 first, then the stored names. A rename follows only the new log suffix (50–75). A folder upload can leave new names in counts until the next full commit. They are appended on read. The ordinary connection upgrades in a transaction with a second readiness check. The read-only card upgrades a copy (`photo_pages.py:84–106,159–76,187–229`). Skipping `regrouped` outside anomaly projects at 301 does not remove a write. Only anomaly projects use its result at 318–22.

For each of added and name order, I read a four-photo page, removed the synthetic catalogue's order table to represent the published schema, and continued the cursor across migration. Both repeated pages matched exactly, and three pages matched all nine distinct rows of one full read. The board kept 2, 10, 02, appended 1 and 20, and kept 1's place on renaming to 3. No order or page drift reproduced in these sequential requests. The ordinary photo page sorts by (added,id) or (filename,id) (`photo_pages.py:533–73,600–09`). A concurrent change between reads was not simulated.

### Third reading verification

I fast-forwarded to `294a77d12f`, kept the unmarked tests and temporarily restored the checker and both product files together from `670bfeecb0`. I restored all three joined files after the development-server copy was made. This is a group rollback. It proves sensitivity to removal of the repairs together. It does not isolate the necessity of each changed line.

The first mvr invocation rejected the unsupported `-n` option before collection. With the project interpreter and no worker option, **mvr rollback** of the review file had 40 passed, 19 deliberately failed, 0 skipped and 0 xfailed. All 13 cases covering the 11 MAJOR findings and all 6 MEDIUM cases failed with `Silent: wrong answer accepted`. No missing helper or unrelated exception caused a failure.

<details>
<summary>Exact failed rollback node IDs</summary>

```text
backend/tests/test_crosscheck_life_2026_12_30.py::test_ambiguous_refusal
backend/tests/test_crosscheck_life_2026_12_30.py::test_class_order
backend/tests/test_crosscheck_life_2026_12_30.py::test_defect_passes_after_return
backend/tests/test_crosscheck_life_2026_12_30.py::test_explanation_disappears
backend/tests/test_crosscheck_life_2026_12_30.py::test_first_verdict
backend/tests/test_crosscheck_life_2026_12_30.py::test_held_count
backend/tests/test_crosscheck_life_2026_12_30.py::test_impossible_retry
backend/tests/test_crosscheck_life_2026_12_30.py::test_label_ending_in_plus
backend/tests/test_crosscheck_life_2026_12_30.py::test_lost_in_backup
backend/tests/test_crosscheck_life_2026_12_30.py::test_marked_photo_called_empty
backend/tests/test_crosscheck_life_2026_12_30.py::test_missing_notice_fact[photoHash]
backend/tests/test_crosscheck_life_2026_12_30.py::test_missing_notice_fact[value]
backend/tests/test_crosscheck_life_2026_12_30.py::test_missing_speck
backend/tests/test_crosscheck_life_2026_12_30.py::test_more_miscalls_than_defects
backend/tests/test_crosscheck_life_2026_12_30.py::test_reinstall_sample
backend/tests/test_crosscheck_life_2026_12_30.py::test_restriction_inside_value
backend/tests/test_crosscheck_life_2026_12_30.py::test_return_delivery
backend/tests/test_crosscheck_life_2026_12_30.py::test_rounded_daily_load
backend/tests/test_crosscheck_life_2026_12_30.py::test_test_misses
```

</details>

**mvr restored at `e857af200`** ran `backend/tests/test_crosscheck_life_2026_12_30.py`, `backend/tests/test_acceptance_guards_2026_12_30.py` and `backend/tests/test_class_board_2026_12_24.py` together. 645 passed, 18 strict xfailed, 0 skipped and 0 failed. All 59 original cases passed. The K51 case was added after that run began.

**mvr at `2f2fc49fb`** reran the whole review file with K51. 62 passed, 19 strict xfailed, 0 skipped, 0 xpassed and 0 failed. The 19 counterexamples cover 12 findings (8 MAJOR, 4 MEDIUM). Each requires `Silent`, which means a completed comparison reported no difference. K43 isolates the backup-to-snapshot step. It does not establish that the next comparison would also miss the same loss. K51 exercises both comparisons with the alert created in between.

These synthetic answers show gaps in the release evidence. They do not establish that a hosted server gave those answers. I ran no hosted journey, installation, external delivery, real customer backup, browser, training or whole backend suite. All pytest commands, their workers and short-lived children ended. The development checkout and scratch process inventory was empty and `mvr --drop` removed both directories. Only this report and the review tests changed permanently.

**I do not sign the customer life comparison because it can accept a lost notice, a reversed verdict and a known miss reported as zero.**

### Earlier readings


**Do not sign the comparison at `3214ae75cf`.** A backup can lose a pending notice and still serve as the reference for its own restore.

## Second reading

Places refer to `scripts/acceptance/customer_api.py` unless otherwise named. Cases omit `test_` in `backend/tests/test_crosscheck_life_2026_12_30.py`. The inputs below are synthetic.

| ID | Severity | Place | Input | Accepted as | Required | Case |
|---|---|---|---|---|---|---|
| K23 | MAJOR | 2388–90,2556–60,2574–82,2614–21 | Decision 2 waits at snapshot and update. Archive ends at 1, with no attempt or receipt for 2. Restore reports 0 pending. | Archive sets the baseline. Only attempts are read from the earlier queue. | Account for every pending notice from snapshot through backup. | lost_in_backup |
| K24 | MAJOR | 938–44,1076 | Receipt 1 loses the photo hash or a drift alert loses its measured value. | Same notice. Only supplied facts are compared. | Require the queued facts named by `notice_body.py:16–59` to arrive. | missing_notice_fact |
| K25 | MAJOR | 1006–23,2579–82 | Decision 1 waits through update as 불합격. At return its first successful delivery says 합격. | Number and decision match. Return skips receipt contents. | Compare the retained body for this ID even when attempts cannot be replayed. | return_delivery |
| K26 | MAJOR | 1095,1120–29,1179–81 | Only decision 2 arrived. Last number 2. Page says drift alert 99 was tried 88 times. | One possible retry. | Require an alert of that ID and feasible attempts. | impossible_retry |
| K27 | MAJOR | 581–86 | One of two goes to a person. Share .5000000001, daily volume 5. | 3 per day. | Round from the counts. `round(5 × 1/2)` gives 2 under `routing_forecast.py:330`. | rounded_daily_load |
| K28 | MAJOR | 2471–80 | Reinstall the same release with the same two rejects and 5% rule. Sample changes 0 → 1, daily workload 0 → 2. | Update exception. | No new sample on a reinstall of the same records. | reinstall_sample |
| K29 | MAJOR | 1892–95,1999,2030 | Run with history, model NG, initial 불합격. New firstAnswer.verdict says 합격. | Enum is valid. | Require 불합격 under `operation_trends.py:240–54` and `decision_records.py:2173`. | first_verdict |
| K30 | MAJOR | 1775–83,1821–31,2051–55,2068 | Test facts report one defect and one miss. modelUse says usable with zero misses, or misclassifiedDefects is 2. | No validation replay, so both pass. | Preserve at least the known miss (`model_use.py:200–207`) and at most one misclassification. | test_misses, more_miscalls_than_defects |
| K31 | MAJOR | 302–15,2139–48,2527–39 | Existing label `A+` count changes 1 → 0 on return. | Trailing + means addition. No added key reaches the added-field rules. | Compare stored values regardless of the last character of the label. | label_ending_in_plus |
| K32 | MEDIUM | 687–99,2441–43 | A white 64×64 JPEG loses a two-pixel black mark. | Preview within the documented block tolerance. | Flag loss of local evidence even when block means agree. Original bytes are checked separately. | missing_speck |
| K33 | MEDIUM | 2213–31,2417–20 | A readable PNG becomes unavailable for reason `anything`. | Explained, no map fetched. | Require a supported reason that applies to this photo. | explanation_disappears |
| K34 | MEDIUM | 1207–09 | Only a quoted NOTE value contains the space followed by `MODU_SERVICE_WRITE_RESTRICTION=disabled`. | Measured disabled. | Parse environment assignments. This service has no such setting. | restriction_inside_value |
| K35 | MEDIUM | 2303–17,2360–67,2461 | OCR draft 404 gains a second code, forbidden then not_found. | Same permitted refusal by last key. | Reject duplicate keys in refusals as in successful answers. | ambiguous_refusal |
| K36 | MAJOR | 2665–91 | After return, the original pass copy is set aside. A previously NG photo now reads OK on the final reread. | Six expected copies. Verdict check skips return. | Match the published verdict per ID on the return reread. | defect_passes_after_return |
| K37 | MEDIUM | 2668–87 | One held copy, last row NG. | Log omits the held count because the loop overwrites it with False. | Report one held copy. | held_count |
| K38 | MAJOR | 2234–60 | YOLO manifest gains confirmedEmpty=true for a reviewed photo with a box in its unchanged label file. | Provenance only. Marks checked only in annotations.json. | Check the marks for this photo before accepting empty (`label_pairing.py:32–52`). | marked_photo_called_empty |
| K39 | MEDIUM | 2093–95 | Earlier label order 불량, 양품. New labelOrder reverses both. | Sorted lists agree. | Preserve the two keyboard assignments (`label_order.py:1–10`, published `mapping.ts` uses Object.keys). | class_order |

### Disposition of the original inputs at `3214ae75cf`

Closed means the original input is rejected. Adjacent cases are separate findings above.

| ID | Status | Place and reason |
|---|---|---|
| K1 | Closed | 930–44,1071–77 compare the delivered verdict with the queued text or digest during update. See K24–25. |
| K2 | Closed | 1055–70,2556–60,2574–82 subtract attempts already seen when counting new receipts. |
| K3 | Closed | 865–67,1013–15,1031–35 count ended and standing separately by stored verdict. |
| K4 | Closed | 1009–22 require another decision for that record or a counted summary. An alert is insufficient. |
| K5 | Closed | 631–43,653–67,2360–62 reject duplicate keys in the successful JSONL stream. See K35 for refusals. |
| K6 | Closed | 1667–76 keep validationMissed unknown without a replayable policy and photos. |
| K7 | Closed | 1507–16,1527–38 reject a nonempty decision on the new blocked row. |
| K8 | Closed | 2213–31,2417–20 require the exact map URL and a decodable PNG if available. See K33. |
| K9 | Closed | 1155–73,2385–90 count listed projects before filtering moving alerts. |
| K10 | Closed | 2680–86 require a previous and current human pass for an effective OK at the update reread. See K36. |
| K11 | Closed | 1491–95 recompute the full verdict mix even without held passes. |
| K12 | Closed | 769–87 refuse rollover of a day with unreadable records. Line 2038 also rejects a new nonzero unreadable count. |
| K13 | Closed | 551–60,580,1547–49 enforce none at 0% and all at 100%. Intermediate draws are only bounded. See K27–28. |
| K14 | Closed | `customer_life.sh:218–20`, 2597–2603 freeze the listener on stop and check both restores. |
| K15 | Closed | 646–50,678–83,2441–43 require decodable pictures. See K32 for the tolerance. |
| K16 | Closed | 2284–2317,2363–66,2540–41 neither required administrative route allows 403. |
| K17 | Closed | `customer_life.sh:197–213` requires checkout and health to show the published revision before comparing. |
| K18 | Closed | `upgrade_comparison.sh:217–26,228–48` compare names, destinations and hashes with the pre-return manifest. Development script only. |
| K19 | Closed | 1207–09 refuse the prefixed variable name. See K34 for quoted values. |
| K20 | Closed | 884–917,2344–46,2571–94 compare all projects in either queue by project ID. See K23 for an earlier boundary. |
| K21 | Closed | 1600–25,1740 replay held-out counts from the confusion matrix and mistake scores or withhold them without evidence. |
| K22 | Closed | 1254,1587–91,1724–40 handle a changed good class as no line. All points then include every defect called good. |

The K12 control calls `over_midnight` separately. The original K18 case alone fails for a missing manifest on the repaired script. The author's `test_the_copies_after_a_return_are_followed_by_photo_and_content` builds the manifest and changes the file or its contents. The extra K21 and K22 controls provide the missing test matrix and the ordinary threshold point respectively, then change just one missed count.

### Development-server verification

After fast-forwarding to `3214ae75cf`, I kept its 37 unmarked tests and temporarily restored only the three acceptance scripts from `dd69b0bd8`. This removes the repairs as a group. It tests whether the cases detect their absence, without claiming which single line is necessary. I restored the joined scripts after the development copy was made. No change to those scripts is committed.

**mvr rollback, review file only** — 11 passed, 26 intentionally failed, 0 skipped, 0 xfailed. All 18 cases of the 17 MAJOR findings (K3 has two inputs) and all 8 cases of the 5 MEDIUM findings failed specifically with `Silent: wrong answer accepted`. No failure was due to a missing helper, an exception in the comparison or unavailable resources.

<details>
<summary>Exact failed node IDs in the rollback run</summary>

```text
backend/tests/test_crosscheck_life_2026_12_30.py::test_alert_replaces_decision
backend/tests/test_crosscheck_life_2026_12_30.py::test_blocked_pass
backend/tests/test_crosscheck_life_2026_12_30.py::test_changed_good_class_has_no_valid_line
backend/tests/test_crosscheck_life_2026_12_30.py::test_defect_passes_on_reread
backend/tests/test_crosscheck_life_2026_12_30.py::test_delivered_verdict
backend/tests/test_crosscheck_life_2026_12_30.py::test_delivery_during_restore
backend/tests/test_crosscheck_life_2026_12_30.py::test_drift_new_pass
backend/tests/test_crosscheck_life_2026_12_30.py::test_entire_sample
backend/tests/test_crosscheck_life_2026_12_30.py::test_html_instead_of_picture[/inspections/r/photos/1/image]
backend/tests/test_crosscheck_life_2026_12_30.py::test_html_instead_of_picture[/photos/1/preview]
backend/tests/test_crosscheck_life_2026_12_30.py::test_impossible_test_misses
backend/tests/test_crosscheck_life_2026_12_30.py::test_issues_total
backend/tests/test_crosscheck_life_2026_12_30.py::test_missing_required_answer[/capabilities]
backend/tests/test_crosscheck_life_2026_12_30.py::test_missing_required_answer[/server/admin-summary]
backend/tests/test_crosscheck_life_2026_12_30.py::test_noop_return
backend/tests/test_crosscheck_life_2026_12_30.py::test_old_attempt
backend/tests/test_crosscheck_life_2026_12_30.py::test_restriction_substring
backend/tests/test_crosscheck_life_2026_12_30.py::test_second_project
backend/tests/test_crosscheck_life_2026_12_30.py::test_summary_direction[10]
backend/tests/test_crosscheck_life_2026_12_30.py::test_summary_direction[1]
backend/tests/test_crosscheck_life_2026_12_30.py::test_two_json_verdicts
backend/tests/test_crosscheck_life_2026_12_30.py::test_unknown_miss
backend/tests/test_crosscheck_life_2026_12_30.py::test_unreadable_moves_to_tomorrow
backend/tests/test_crosscheck_life_2026_12_30.py::test_wrong_copy_survives
backend/tests/test_crosscheck_life_2026_12_30.py::test_wrong_map[404]
backend/tests/test_crosscheck_life_2026_12_30.py::test_wrong_map[422]
```

</details>

**mvr restored, test code at `0e46262df7`** — 425 passed, 19 strict xfailed, 0 skipped, 0 failed, 0 xpassed on the development server. `backend/tests/test_crosscheck_life_2026_12_30.py` had 37 original passes, 3 new control passes and 19 strict xfails. `backend/tests/test_acceptance_guards_2026_12_30.py` had 385 passes. Only a completed check that misses the specified discrepancy raises `Silent`, the sole exception accepted for an xfail. K24 and K30 have two cases each.

**K1–K22 closed on their original inputs. K23–K39 remain open, 11 MAJOR and 6 MEDIUM.** The comparison can report agreement after a decision is lost in the backup, a receipt reverses its verdict, or a known test miss is reported as zero. These are synthetic counterexamples. They do not show that any of those losses occurred in a hosted run.

I read the changes to all three scripts and the author's guard cases. Only the review file and this report changed permanently. No hosted journey, installation, live service, browser, network delivery, actual customer archive or whole backend suite was run. Both mvr pytest commands, their workers and shell children exited. The checkout and scratch process inventory was empty, no processes needed stopping, and `mvr --drop` removed both directories.

## Original review


**Do not sign.** A receipt for the right decision can report the opposite verdict.

Review of `99d4fd249c`. Places without a filename are in `scripts/acceptance/customer_api.py`. Cases omit `test_` in `backend/tests/test_crosscheck_life_2026_12_30.py`. These are counterexamples to the acceptance evidence, not observed customer incidents.

| ID | Severity | Place | Input | Accepted as | Required | Case |
|---|---|---|---|---|---|---|
| K1 | MAJOR | 711–713,732–745,778–786 | Waiting decision 1 for a says NG. Attempt 1 succeeds, receipt 1 for a says OK. | Delivered unchanged. Only waiting bodies are compared. | Check the delivered verdict against the queued body for that number. | delivered_verdict |
| K2 | MAJOR | 769–777,1682–1684 | One failed attempt before backup, one successful retry, two new receipts for that number. | Both accounted for, including by the old failure. | Match only new attempts to new receipts. | old_attempt |
| K3 | MAJOR | 644–646,736–738 | One counted 재검. Summary says ended 0, standing 1 or 10. | Covered by the sum. | Count each verdict exactly as notice_follow.py:889–898 does. | summary_direction |
| K4 | MAJOR | 734–745 | Decision 1 disappears. Alert 2 of type line_pass_withdrawn cites the same decision. | Replacement decision. | Require a decision or a proven covering summary. | alert_replaces_decision |
| K5 | MAJOR | 483–487,1556–1567 | JSONL row for 불합격 gains an earlier verdict of 합격 under the same key. | Same after JSON decoding. | Refuse ambiguous verdicts as for CSV. | two_json_verdicts |
| K6 | MAJOR | 380,1284–1292 | validationMissed null becomes 0 beside val missed 1, with no replayable policy. | Expected. | Require evidence before supplying a count. | unknown_miss |
| K7 | MAJOR | 1169–1183 | Blocked legacy_history item for an undone reject claims decision OK. | Expected queue, including whatever decision it supplied. | Pending item must have no decision. | blocked_pass |
| K8 | MEDIUM | 399,1433–1440,1533–1538 | Photo explanation 422 or 404 becomes available with mapUrl pointing to home. | Explanation or allowed status change. | Verify a map for this photo on both paths. | wrong_map |
| K9 | MAJOR | 842–858,1501–1503 | Empty alert membership, projectsWithIssues 0 becomes 9. | Both normalized to 0 before comparison. | Validate total against membership before removing moving alerts. | issues_total |
| K10 | MAJOR | 1743–1757 | After a correct snapshot the live page holds the old pass but changes another NG to model-only OK. | Six matching copies, no failure. | Refuse a new pass outside the pass folder too. | defect_passes_on_reread |
| K11 | MAJOR | 1153–1161,1634–1642 | Drift volume 1 and 불합격 1 gain 합격 1. | New field. | Require the entire verdictMix, including absent buckets, as for run counts. | drift_new_pass |
| K12 | MAJOR | 550–568 | Update adds unreadableRecords 1 on the departing zero-volume day. Restore reports it on the new day. | Same after shifting. | Never clone ledger rows into a new day. They are outside volume (drift.py:74). | unreadable_moves_to_tomorrow |
| K13 | MAJOR | 447–463,1191–1202 | Already held, audit 100%, two rejects. Answer draws one and gives consistent bounds and 50 per 100. | Expected sample. | Both must be drawn (field_evidence.py:907–914). Check the draw independently. | entire_sample |
| K14 | MAJOR | 1666–1684 | New decision receipt between restore 1 and 2, before registration. Same frozen queue both times. | Only pre-update prefix checked. | No send after the first restored snapshot while both lack addresses. | delivery_during_restore |
| K15 | MEDIUM | 400–403,1628–1642 | HTTP 200 HTML error replaces a photo preview or inspection image. | Expected bytes. | Require a decodable rendition for that photo even when compression changes. Originals have a separate check. | html_instead_of_picture |
| K16 | MEDIUM | 1480–1489,1517–1539 | Same 403 for capabilities or administrator summary before and after. | Same, skips both mandatory checks. | Require successful answers on these routes for the administrator. | missing_required_answer |
| K17 | MEDIUM | customer_life.sh:197–205,459–463 | Accepted return command exits 0 but HEAD stays new. | Skips old readiness, entire return comparison and re-upgrade, continues to restores. | Require old HEAD and running revision before continuing. | noop_return |
| K18 | MAJOR | upgrade_comparison.sh:213–225,241,261 | Two pass copies become one, but the old pass moves out and the overridden reject stays in 합격. Ten files and expected log. | Copies followed. | Check which photo and digest remain. Separate development script only. | wrong_copy_survives |
| K19 | MEDIUM | 870–881,906–911,1522–1526 | Only OTHER_MODU_SERVICE_WRITE_RESTRICTION=disabled, writable roots, answer disabled. | Measured. | Match the whole assignment. Writable mounts do not distinguish disabled from unrestricted. | restriction_substring |
| K20 | MAJOR | 658–670,1470–1472,1658–1675 | Two projects have queues. Second waiting body changes 불합격 to 합격, same count and attempts. | Only the journey queue is read. | Reconcile each project by ID, including its waiting bodies. | second_project |
| K21 | MAJOR | 211e525f78 customer_api.py:1347–1353,1636–1644 | Real line, correct validation sweep, testDefects 1 and testPassCandidateDefects 2. | Both test fields accepted as additions. | Verify held-out misses separately, at least against their denominator. | impossible_test_misses |
| K22 | MAJOR | 211e525f78 customer_api.py:1340–1352 | Published gate reason normal_label_changed, placeholder 1, defect called good at .85. New preview still claims a line and zero misses at .86. | Threshold sweep accepted. | Invalidated class also means no line (classification_gate.py:104–107,137–138,164). Count one miss throughout and no safe threshold. | changed_good_class_has_no_valid_line |

## A · The repairs

Traced the seven commits against G1–G23 and the earlier cases. G1–G8 reject duplicate CSV names, open locks, known miss changes, decided ordinary holds, missing sweep points, booleans, unavailable recipes and malformed explanations.
G9–G13 compare waiting bodies, replacements, attempts, receipts, restored receivers and alert counts. G14–G19 check dates, departing volume, shared names and service evidence. G20–G23 check whole run counts, earlier passes, hold reasons and intervals.
Several original refusals overlap (G2 missing other gate, G4 decision and warning, G7 engine and weights, G8 flag and URL, G12 address and page). The controls separate those causes.

### Joined preview rule

`02d9b0627b` changes the product and tests. The comparison diff is visible at `211e525f78`. For published no_training_pass_cutoff, every valid score called good on a defect must count at every point and zeroMissThreshold must be null if any were missed (evaluation_charts.py:171–176,226–236). The joined check requires both.
With a usable line the original threshold comparison is correct. A defect called good at .85 counts 1, 1, 0 at .80, .85, .86. Changing any one validation count or the published .86 zero-miss point fails. K21–K22 exercise the unchanged branches. The named policy reason alone misses an invalidated class, and the preview's added noPassLine is never required.

## B · Allowed differences

A held OK left as OK or changed to NG fails on rows, as do NG to OK, a dropped row and a changed retained volume. The independent live read and newly added drift buckets differ (K10–K11).
Shifted two days with a zero-volume first day, recomputed bounds for one of two rejects and added one receipt between restores. K12–K14 show what remains unchecked.

## C · Comparison state

Traced saved URL indices, status files, copy moves, receiver history and the queue reference. The gate result no longer replaces the set of notice URLs. Each matrix job creates its own temporary root.
A timeout calls fail, as do a 503, a changed 403 and a missing or wrongly shaped ordinary field. Matching errors and the rendition allowance bypass useful evidence (K15–K16).

## D · Hosted path

customer-life.yml:35–67 runs A and C on both systems and B only on 22.04. Dispatch can select fewer parts, stop after 6 or 8 or select interruption cases. The workflow never invokes upgrade_comparison.sh, a separate exercise. Its repeated-pass setup prints the result at 78 and checks the log text at 158.
The outer EXIT trap (customer_life.sh:23–38) fails on the shared marker, including for nested work using the same LIFE. Tested the trap with and without the marker. Found no swallowed comparison failure with a writable marker. K17 skips the comparison entirely. Prerequisite exit, admin HTTP output and restore match totals at 147,450–452,213 are diagnostic.

## E · Service and notices

The unit environment and main PID mount table are separate checks. A known applied state with a writable program subtree fails. An update can report unknown, whereas restore and reinstall require a measured value on a successful summary. K19 bypasses the environment check.
Read 9981636f9e and follow-ups, including the missing receiver row and project selection. Two synthetic ledgers show that only the base project's queue is reconciled. Other projects still have ordinary response comparisons (K20).

## F · Author coverage

In the five named files, closed_release_answers checks counts, sweep order, keys and restore equality. held_passes_answers checks changed verdicts, missing or duplicate items, rates and dates, with the live read stubbed. Neither tests K5–K8 or K10–K13.
journey_notices checks kinds, attempts, summary membership, registration and the gate/queue interaction. Its second ledger is intentionally ignored. No case rejects K1–K4, K9, K14 or K19–K20.
acceptance_comparison checks sheet times, model and count. acceptance_old_python checks syntax, receiver startup and early stopping. Neither exercises K15–K18. No named file checks K21–K22. The additional result_facts cases exercise the product directly.

## Verification and limits

**17 MAJOR and 5 MEDIUM.** Only `backend/tests/test_crosscheck_life_2026_12_30.py` ran, in full on the development server. The first mvr launch stopped before collection because bare python was unavailable. With the project interpreter, mvr at `c9b138801b` had 10 passed, 24 strict xfailed, 0 skipped and 0 failed. After the preview follow-up, mvr at `1e395770d4` had **11 passed, 26 strict xfailed, 0 skipped and 0 failed**. Each xfail requires a completed comparison that accepted the wrong answer. The shell cases isolate individual functions with synthetic files and simulated command results.

No product, workflow, script or prior test changed. No full backend suite, author test rerun, live service, installation, hosted journey, browser or network delivery. The joined preview diff was read without merging or running the joined tree. The validation and held-out examples are synthetic. No inference about the contents of an actual backup follows from them.

Both pytest processes and their short-lived shell children exited. The development checkout and temporary directory process inventory was empty. No detached jobs or listeners were started. `mvr --drop` removed the checkout and scratch files.

## Fourth reading · `ffcd016f71`

I fast-forwarded to the joint head and read the fourth repair and sentence change together. Line numbers below refer to `scripts/acceptance/customer_api.py` on that head unless a file is named. The diff of my test file against `675be30ca1` deletes exactly the twelve decorators in §10.7. No input, assertion, fixture or helper changed.

### New counterexamples

All case names below omit `test_` in `backend/tests/test_crosscheck_life_2026_12_30.py`. Each strict mark requires a completed comparison that accepted the input, except K64, which checks coverage after asking both versions of the product.

| ID | Severity | Place | Input | Accepted as | Required | Case |
|---|---|---|---|---|---|---|
| K52 | MAJOR | 2131–49,2185–2200 | Only a test evaluation, 1 miss among 10 defects. New modelUse names val and gives 0 and usable. | The supplied split excludes the test from both bounds. | Require evidence of the selected cohort. A clean invented validation cannot replace a missed test defect (model_use.py:195–208,243–254). | substituted_cohort |
| K53 | MAJOR | 2185–2200 | The published evaluation says countsComplete=false. The new card gives complete test figures and usable. | Internally consistent counts. | model_use.from_evaluation returns unknown counts and too_few. Require measured counts before claiming zero. | incomplete_cohort |
| K54 | MAJOR | 1136–39,1339–41,3172–90 | A model-only pass waits as number 1 at removal. On reinstall it reaches the listener unchanged with HTTP 204. | Only numbers above the backup maximum need a person. | Both installations are closed. An old number cannot authorize a new automatic pass. | old_number_after_reinstall |
| K55 | MAJOR | 1252–63,1272–76 | A summary counts one re-check for b. Its membership adds a with verdict 불합격. The pending pass notice for a disappears. | Membership covers a though neither total counts a. | Require exactly one counted category per covered decision (notice_follow.py:723–24,889–98). | uncounted_summary_member |
| K56 | MAJOR | 1249–50,1261–63 | Two identical queued rejects numbered 1 and 2 become just 2, with an empty attempt history. | Number 2 substitutes for 1. | Require supersession evidence when history is complete. Even a discard records an attempt (decision_records.py:2771–78,2868–89). | existing_number_does_not_replace_a_lost_one |
| K57 | MEDIUM | 1074–75,1100–01 | A known rejectSample or sourceDecisionChanged becomes null on a reject. | Same as adding an empty field. | §10.2 permits only an addition. Preserve existing facts. | missing_known_fact |
| K58 | MEDIUM | 1103–07,1136–39 | Pass becomes 재검 with unchanged OK and its pass sentence. | Equal fields bypass held_reasons. | Require the hold reason even when the sender repeats the old reason. | hold_still_says_ok |
| K59 | MEDIUM | 1066–67,1099,1138–39 | A reason detail acquires an internal field, with unchanged code and message. | Same codes. | Enforce notice_body.decision's nested field list. | hidden_field_in_reason |
| K60 | MAJOR | 1082–83,1119–21 | A field_pass_miss alert's already closed gate changes independentMisses from 1 to 0. | reviewAllNormal is true. | field_evidence.py:433–38,451–64,1817–24 preserves measured misses. Compare the whole transformed gate. | gate_forgets_a_miss |
| K61 | MEDIUM | 3296–3318,3350–61 | On reread a held photo says REVIEW and has the new handoutStop but keeps the old OK reason and pass message. | Each field can independently keep its old value. | Require all of photo_says together, or the coherent replacement triple at continue. | reread_keeps_old_pass_reason |
| K62 | MEDIUM | 2932–46,2993–96 | Open-only STOP in a permitted 422, a mixed Unicode-escape JSON success or the removal snapshot. | Raw byte search on non-save 200 only. | Check decoded text in every new-release answer. A later reinstall might catch the saved form. | open_sentence_outside_plain_success |
| K63 | MEDIUM | 168–77,318–19,512–14 | Same report HTML contains the opened reentry advice from report_cover.py:97. | Excluded as unread. | The journey requests saved report links. Apply §11.2 or identify retained historical documents explicitly. | open_sentence_in_report |
| K64 | MINOR | test_life_sentences_2026_12_30.py:142–62 | OPENED[3] comes from before_training with the fast classifier available. | Source scan accepts the other matching fragment. Neither direct probe asks for this one. | Call pass_line.py:102–17 in both states. The checker itself recognizes the fragment. | open_fragment_before_training |
| K65 | MAJOR | 967–83,999–1002,3221–29 | Directory scan starts at 1. Receipt at 2, timed-out row still waiting at read time 3. Backup drops it at 4. | Time 2 counts after the live snapshot. | Boundary at the project's ledger read, not before listing ledgers. A pre-read receipt cannot discharge a row observed later. | receipt_before_live_queue_read |
| K66 | MEDIUM | 336–40,473–74,3114–23 | One pretrained recipe becomes an empty list. | Expected length change. | The stated reason permits adding recipes. Preserve existing rows. | catalogue_addition_cannot_delete_a_recipe |
| K67 | MEDIUM | 1086–92,1111–14,1308–12 | Published reject with a person's NG and an audit sample. A receipt changes a manual model name or supplies regions in place of the empty list. | Any nonblank name or any regions on the audit stream. | Only a generated clock changes and only an undecided sample hides regions (display_names.py:105–14, decision_records.py:1869–86,2250–58). | unmasked_list_facts |

### Disposition on the joined checker

Closed means the original input fails comparison. Related counterexamples are numbered separately.

| ID | Status | Place | Group rollback failures |
|---|---|---|---|
| K40 | Closed | 349–53,1868–74,2683–88 require exact zero | 2 |
| K41 | Closed | 1020–30,1124–39 compare each carried verdict | 3 |
| K42 | Closed | 1296–1313,3163–74 check each list and receiver | 1 |
| K43 | Closed | 999–1002,3235–38 exclude receipts before removal backup | 1 |
| K44 | Closed | 1203–07,1349–56 require failure evidence | 1 |
| K45 | Closed | 2131–49,2185–2200 reject unknown split and excess misses | 2 |
| K46 | Closed | 375–88,2493–99,3074 compare effective board order | 2 |
| K47 | Closed | 3296–3318,3350–54 compare reread rejects | 1 |
| K48 | Closed | 650–53 exclude boolean loads | 1 |
| K49 | Closed | 2278–2336 verify assignment and timestamp | 2 |
| K50 | Closed | 2368–71 require three shares summing to one, with positive training and validation shares and a nonnegative test share | 2 |
| K51 | Closed | 3186–91 reconcile retained and backup queues separately | 1 |

I kept the unmarked tests and temporarily replaced the checker alone with the copy from `675be30ca1`. This was one group rollback, not an isolation of individual lines. The development server (mvr) gave **62 passed, 19 deliberately failed, 0 xfailed, 0 skipped**. Every failure was `Silent: wrong answer accepted`. The joined checker is restored.

<details>
<summary>Exact failed rollback node IDs</summary>

```text
backend/tests/test_crosscheck_life_2026_12_30.py::test_boolean_workload
backend/tests/test_crosscheck_life_2026_12_30.py::test_changed_notice_fact[change0]
backend/tests/test_crosscheck_life_2026_12_30.py::test_changed_notice_fact[change1]
backend/tests/test_crosscheck_life_2026_12_30.py::test_changed_notice_fact[change2]
backend/tests/test_crosscheck_life_2026_12_30.py::test_implicit_class_order[compare]
backend/tests/test_crosscheck_life_2026_12_30.py::test_implicit_class_order[return]
backend/tests/test_crosscheck_life_2026_12_30.py::test_lost_rejection_on_reread
backend/tests/test_crosscheck_life_2026_12_30.py::test_model_use_bounds[None-0-usable]
backend/tests/test_crosscheck_life_2026_12_30.py::test_model_use_bounds[test-2-misses]
backend/tests/test_crosscheck_life_2026_12_30.py::test_new_split_defaults[shares0]
backend/tests/test_crosscheck_life_2026_12_30.py::test_new_split_defaults[shares1]
backend/tests/test_crosscheck_life_2026_12_30.py::test_no_proof_of_initial_pass[extra0]
backend/tests/test_crosscheck_life_2026_12_30.py::test_no_proof_of_initial_pass[extra1]
backend/tests/test_crosscheck_life_2026_12_30.py::test_nonzero_share[-1e-13]
backend/tests/test_crosscheck_life_2026_12_30.py::test_nonzero_share[1e-13]
backend/tests/test_crosscheck_life_2026_12_30.py::test_notice_created_between_backup_and_removal
backend/tests/test_crosscheck_life_2026_12_30.py::test_other_project_receipt
backend/tests/test_crosscheck_life_2026_12_30.py::test_stale_receipt_before_removal
backend/tests/test_crosscheck_life_2026_12_30.py::test_unattempted_retry
```

</details>

### Rules and limits, §§10.2–10.5

1. **Whole record.** I followed each ON_THE_WAY branch from queue projection through receipt and list matching. Revisions must increase when changed. Ordinary reason codes keep order. Frozen-camera constants are exact. The alert wording exception excludes test and drift_alert. K57–K60 and K67 separate null additions, unchanged hold reasons, nested facts, closed gates and masking. On a photo the earlier server compares whole rows. The new one checks added PHOTO_ROW fields and permits the two obsolete heatmap links to go. K61 shows the gap between the precise page comparison and the second read. I also traced TO_DATE, UPDATED, AGAIN and ADDED. K66 exceeds the stated update exception.
2. **Delivery evidence.** I followed snapshot to archive, archive to removal snapshot, update, return, both restores and reinstall through each_queue, kept_whole and snapshot. Reinstall checks two queues. Restore checks receiver absence and listener history. The earlier-backup limit on return and loss of update-only notices with operator approval are explicit. They do not explain K54–K56 or K65. In particular, K56 needs no attempt outside the twenty-entry window. K65 isolates the live-to-backup comparison.
3. **Conservative verdict.** I checked the product calls behind the grids for initial verdict, assignment, split ratios, board order, model use and its cells (guards 963–993,1038–1087), validation counts (closed-release cases 151–52), intervals and daily yields (held-pass cases 140–48). The grid for model use starts with numbers and calls answer. It omits the earlier choice of whether a measured cohort exists and which one to use. K52–K53 compare with from_evaluation as well.
4. **Remaining limits.** I did not infer loss merely from noncommon list fields, the unknown return-backup time, truncated attempts, absent line traffic, missing test-photo rows, a stricter not_usable code, an unknown normal label, the smaller journey's absent baseline or the documented limits on explanations, estimates and sizes. K67 uses common fields. K52 needs only the published split and miss. K53 uses the explicit lack of measurements.

### Sentences and prior saved answers, §11

I searched the comparison for Korean literals, including fragments and concatenations, and checked the product branches. All twelve new-release entries in QUOTED are accounted for in both states (sentence tests 31–94). Ten read a function result, including the upgrade criterion with reevaluation disabled and the capabilities path with the anomaly engine unavailable. Two read the actual receiver and folder constants directly. The seven response locations and the CSV names use product routes (167–214). The opening probe for those routes switches automatic pass. The separate paired tests switch both locks. The one published sentence is checked against the saved baseline. The training reason is entered by the journey.

Two of the five opening fragments come from the paired probes. Two more come from after_training and model_use.answer. K64 concerns the remaining one. The source scan at 142–52 accepts any matching fragment and exempts report_cover.py. K62–K63 show the limits of the statement that no new answer can contain such a sentence. The HTML probe tests a retained link with matching bytes, without assuming the new server generated the original document.

**Dependence on editing.** I reverted only `held_passes_answers.json` to the parent of `5660e57b3f`, leaving the joined checker and tests in place. The three fixture consumers ran together on the development server (mvr). **588 passed, 268 deliberately failed, 0 xfailed, 0 skipped.** The fixture was restored after synchronization.

- The direct assertion at sentence tests 130–33 that the new side contains STOP and neither side contains opening language depends on the hand edit. The statement about the published side alone does not. The other 61 sentence cases passed with the old fixture.
- The remaining failures were 118 held-pass cases and 149 guard cases. These require a clean positive baseline, including before testing unrelated mutations. They do not establish 267 distinct wording regressions. For example guards 444–46,456–58 first check the whole saved answer. A negative test that only requires some refusal can still pass against stale text.
- The edit makes the saved comparison usable as a constructed expectation. The product calls independently support the two replacements. Neither those calls nor the edited answers are a fresh recording of the complete journey.

<details>
<summary>Exact failed node IDs with only the earlier fixture restored</summary>

```text
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/home-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/home-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/home-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/home-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/decision-search?q=.png&format=csv-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/decision-search?q=.png&format=csv-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/decision-search?q=.png&format=csv-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/decision-search?q=.png&format=csv-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/decision-search?q=.png&format=jsonl-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/decision-search?q=.png&format=jsonl-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/decision-search?q=.png&format=jsonl-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/decision-search?q=.png&format=jsonl-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/decision-search?q=.png-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/decision-search?q=.png-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/decision-search?q=.png-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/decision-search?q=.png-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/decision-summary?start=2026-12-30T00:00:00Z&end=2026-12-31T00:00:00Z-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/decision-summary?start=2026-12-30T00:00:00Z&end=2026-12-31T00:00:00Z-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/decision-summary?start=2026-12-30T00:00:00Z&end=2026-12-31T00:00:00Z-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/decision-summary?start=2026-12-30T00:00:00Z&end=2026-12-31T00:00:00Z-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/drift-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/drift-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/drift-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/drift-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run1-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run1-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run1-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run1-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run2-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run2-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run2-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run2-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run2/photos-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run2/photos-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run2/photos-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run2/photos-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run2/results.csv-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run2/results.csv-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run2/results.csv-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run2/results.csv-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run3-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run3-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run3-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run3-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run3/photos-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run3/photos-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run3/photos-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run3/photos-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run4-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run4-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run4-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run4-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run4/photos-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run4/photos-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run4/photos-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run4/photos-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run4/results.csv-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run4/results.csv-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run4/results.csv-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run4/results.csv-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run4/rows-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run4/rows-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run4/rows-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/inspections/run4/rows-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/calibration-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/calibration-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/calibration-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/calibration-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/designation-preview-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/designation-preview-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/designation-preview-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/designation-preview-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/evaluation-charts-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/evaluation-charts-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/evaluation-charts-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/evaluation-charts-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/results-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/results-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/results-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/results-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/routing-forecast-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/routing-forecast-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/routing-forecast-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/models/job_model1/routing-forecast-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/operation-trends-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/operation-trends-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/operation-trends-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/operation-trends-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/operations-status-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/operations-status-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/operations-status-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/operations-status-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/review-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/review-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/review-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/review-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/review/settings-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/review/settings-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/review/settings-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/review/settings-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/training/catalogue-0]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/training/catalogue-False]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/training/catalogue-None]
backend/tests/test_acceptance_guards_2026_12_30.py::test_a_field_that_nobody_named_is_refused_in_every_answer[held-/projects/project1/training/catalogue-OK]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[compare-a bucket of an inspection]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[compare-a certification that is met]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[compare-a line of the queue]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[compare-a photo that a model of nobody judged]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[compare-a record that nobody can read]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[compare-a verdict of a day]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[compare-a zero that is no number]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[compare-another reason of a photo]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[compare-beside a certification]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[compare-deep in a policy]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[compare-in a point of the chart]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-1-a bucket of an inspection]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-1-a certification that is met]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-1-a line of the queue]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-1-a photo that a model of nobody judged]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-1-a record that nobody can read]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-1-a verdict of a day]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-1-a zero that is no number]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-1-another reason of a photo]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-1-beside a certification]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-1-deep in a policy]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-1-in a point of the chart]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-2-a bucket of an inspection]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-2-a certification that is met]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-2-a line of the queue]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-2-a photo that a model of nobody judged]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-2-a record that nobody can read]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-2-a verdict of a day]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-2-a zero that is no number]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-2-another reason of a photo]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-2-beside a certification]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-2-deep in a policy]
backend/tests/test_acceptance_guards_2026_12_30.py::test_an_addition_with_a_name_has_its_value[restore-2-in a point of the chart]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/home]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/decision-search?q=.png&format=csv]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/decision-search?q=.png&format=jsonl]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/decision-search?q=.png]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/decision-summary?start=2026-12-30T00:00:00Z&end=2026-12-31T00:00:00Z]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/drift]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/inspections/run2/photos]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/inspections/run2/results.csv]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/inspections/run2]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/inspections/run3/photos]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/inspections/run3]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/inspections/run4/photos]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/inspections/run4/results.csv]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/inspections/run4/rows]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/inspections/run4]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/inspections]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/models/job_model1/calibration]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/models/job_model1/designation-preview]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/models/job_model1/evaluation-charts]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/models/job_model1/results]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/models/job_model1/routing-forecast]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/operation-trends]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/operations-status]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/review/settings]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/review]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1/training/catalogue]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects/project1]
backend/tests/test_held_passes_answers_2026_12_30.py::test_an_answer_of_the_version_before_the_update_is_refused[/projects]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-a day lost a photo]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-a held photo is in no queue]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-a held photo is twice in the queue]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-a held photo without its reason]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-a list lost the old verdict]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-a list tells the old verdict]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-a part of a photo]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-a pass is counted twice]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-a pass is in no number]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-a pass is still counted]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-a range that is too narrow]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-a reject is held as well]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-a yield while passes wait]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-an alert appears]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-an opened forecast]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-another photo is in the queue]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-another reason]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-less work than there is]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-no revision]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-nothing says why it may not leave]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-one photo is still passed]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-one photo more is held]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-the candidates are not told]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-the chart still opens]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-the confirmed photos]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-the evidence still opens]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-the number of the queue]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-the period lost a photo]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-the policy still opens]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-the rate of the model is set aside]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-the report of the day]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-the rule still opens]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-the start page counts less]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-the start page leads elsewhere]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-the start page says that passes are open]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-the start page tells an opening]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-the verdict of the day is lost]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-the waiting photos of an inspection]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[compare-the work of a day]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-a day lost a photo]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-a held photo is in no queue]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-a held photo is twice in the queue]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-a held photo without its reason]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-a list lost the old verdict]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-a list tells the old verdict]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-a part of a photo]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-a pass is counted twice]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-a pass is in no number]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-a pass is still counted]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-a range that is too narrow]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-a reject is held as well]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-a yield while passes wait]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-an alert appears]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-an opened forecast]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-another photo is in the queue]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-another reason]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-less work than there is]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-no revision]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-nothing says why it may not leave]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-one photo is still passed]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-one photo more is held]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-the candidates are not told]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-the chart still opens]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-the confirmed photos]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-the evidence still opens]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-the number of the queue]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-the period lost a photo]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-the policy still opens]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-the rate of the model is set aside]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-the report of the day]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-the rule still opens]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-the start page counts less]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-the start page leads elsewhere]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-the start page says that passes are open]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-the start page tells an opening]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-the verdict of the day is lost]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-the waiting photos of an inspection]
backend/tests/test_held_passes_answers_2026_12_30.py::test_any_other_word_about_the_held_passes_is_refused[restore-1-the work of a day]
backend/tests/test_held_passes_answers_2026_12_30.py::test_midnight_between_two_answers_is_no_difference
backend/tests/test_held_passes_answers_2026_12_30.py::test_midnight_excuses_nothing_else[a count-/projects/project1/drift]
backend/tests/test_held_passes_answers_2026_12_30.py::test_midnight_excuses_nothing_else[a count-/projects/project1/operation-trends]
backend/tests/test_held_passes_answers_2026_12_30.py::test_midnight_excuses_nothing_else[a day is missing-/projects/project1/drift]
backend/tests/test_held_passes_answers_2026_12_30.py::test_midnight_excuses_nothing_else[a day is missing-/projects/project1/operation-trends]
backend/tests/test_held_passes_answers_2026_12_30.py::test_midnight_excuses_nothing_else[a day later-/projects/project1/drift]
backend/tests/test_held_passes_answers_2026_12_30.py::test_midnight_excuses_nothing_else[a day later-/projects/project1/operation-trends]
backend/tests/test_held_passes_answers_2026_12_30.py::test_midnight_excuses_nothing_else[it is not midnight yet-/projects/project1/drift]
backend/tests/test_held_passes_answers_2026_12_30.py::test_midnight_excuses_nothing_else[it is not midnight yet-/projects/project1/operation-trends]
backend/tests/test_held_passes_answers_2026_12_30.py::test_midnight_excuses_nothing_else[photos moved with the day-/projects/project1/drift]
backend/tests/test_held_passes_answers_2026_12_30.py::test_midnight_excuses_nothing_else[photos moved with the day-/projects/project1/operation-trends]
backend/tests/test_held_passes_answers_2026_12_30.py::test_the_photos_passed_before_the_update_wait_for_a_person_everywhere
backend/tests/test_life_sentences_2026_12_30.py::test_the_published_version_keeps_its_own_sentence
```

</details>

### Restored verification and scope

With the joined checker and fixture restored, mvr at `9c30e7017a` ran the entire review file and all three fixture consumers together. **937 passed, 0 failed, 19 strict xfailed, 0 skipped.** All 81 existing review cases passed, including all 19 that failed on rollback. The other passes were 649 in `test_acceptance_guards_2026_12_30.py`, 145 in `test_held_passes_answers_2026_12_30.py` and 62 in `test_life_sentences_2026_12_30.py`. The 19 expected failures cover K52–K66.

With both K67 probes added, the entire review file at `ab231dd590` ran again on mvr. **81 passed, 0 failed, 21 strict xfailed, 0 skipped.** The 16 new findings comprise 7 MAJOR, 8 MEDIUM and 1 MINOR. Failed rollback node IDs above include all parameters.

I used synthetic answers, queue histories and product functions. No live installation, hosted journey, external receiver, real backup, browser, training or whole backend suite ran in this review. These are gaps in what the comparison can prove. I did not observe a customer loss. All four mvr pytest commands and their children finished. The development checkout and scratch process inventory was empty. I started no detached listener or service. `mvr --drop` removed the server checkout and scratch folder. Only the review file and this report changed permanently.

**I do not sign the customer-life comparison at `ffcd016f71` because K52–K56, K60 and K65 allow an unproved usable model, a hidden miss, a pass without a person or a lost notice.**

## Fifth reading · `b766914bb6`

I merged the requested joint head and read `b64b7725b2` and §§12–13. The review file lost exactly 16 decorator lines. Places below are in `scripts/acceptance/customer_api.py` on the joint head. Case names omit `test_` in `backend/tests/test_crosscheck_life_2026_12_30.py`.

### Counterexamples

| ID | Severity | Place | Synthetic input | Accepted as | Required | Case |
|---|---|---|---|---|---|---|
| K68 | MAJOR | 1466–76,1490–1506 | Person approves at second 1 and undoes at 2. Listener gets a pass at 0 or 4 with history through 1. | Valid history prefix. | A prefix cannot date its own delivery. In particular no pass can precede the decision. | pass_outside_approval_interval |
| K69 | MAJOR | 231–38,1464–69,3341–43 | The journey rejects new-1, then receives a pass for new-1. | Absent from the published list, hence skipped. | Check the continued inspection and its known human reject before return. | pass_for_the_new_rejected_photo |
| K70 | MAJOR | 264–81,1493–96,1509–16 | Initial review, pass at 2, correction at 3 that names the future rejection at 10. No subsequent correction. | Last receipt has a higher number and revision. | Require the receiver to see the correction after the withdrawal. | correction_before_rejection |
| K71 | MAJOR | 250,270–81,1491–92,3338 | Another pass arrives after the correction poll, before return, as revision 3. | Published pass still matches. | Enforce the withdrawal through the end of the updated server's operation. | pass_repeated_after_correction |
| K72 | MEDIUM | 1490–1506,1543–44 | Earlier published pass changes the actor in the first of two history entries. | A projected prefix matches, then MOVING copies the receipt's history into the expected record. | Compare full original fields for a published prefix. | published_actor_in_a_prefix |
| K73 | MAJOR | 1099–1102,1590–1605 | Pending model-only pass delivered at update, old number, no ledger opening time. | No opening time means no evidence of a new sender, so pass accepted. | Require proof the old server sent it. With an earlier opening timestamp the same receipt is refused. | unproved_old_sender |
| K74 | MEDIUM | 1262–67,1543–44,1587–89,3338–43 | A decision first seen on return contains published-only policy or actor fields identical to the published record. | Equality licenses the raw fields even for the continued run. | Check sender and permitted projection for the interval after compare. Return lacks its attempts, but the listener was still recording. | continued_receipt_with_old_inner_fields |
| K75 | MAJOR | 2394–2417 | Results name test but give no figures, no confusion table and no metrics. New card supplies ten good, ten defects, zero missed and usable. | The checked card supplies its own evidence to the product. | Without numbers model_use.from_evaluation gives too_few and unknown misses. A split name proves no denominator. | split_name_without_counts |
| K76 | MEDIUM | 508,540–42,584–94 | Only one of basis and estimatedSeconds becomes null. | Independent exceptions. | durations.py:68–89 returns the pair together or both null. | only_half_the_estimate_disappears |
| K77 | MEDIUM | 481,550,586–94,1049–54 | Restore replaces a valid backup time with “not a time”. | Another nonempty string. | The new folder has no backup. Allow null there and require an actual timestamp wherever one is claimed. | restore_invents_backup_time |
| K78 | MEDIUM | 554–81,3212–15 | A row has a registered recipe and an invented field only. | The entire new row is removed before comparison. | A registered name only justifies a corresponding registration row. Check its fields too. | new_recipe_with_no_registration_facts |
| K79 | MAJOR | 1094–98,1407–18 | Summary 1 already counts a as re-check. A subsequent human pass for a waits as 2. Only 1 survives. | The unchanged old summary covers the later pass. | Require a summary of that change after the notice, with the right resulting verdict. | summary_already_waited_before_the_new_pass |
| K80 | MAJOR | 1269–76,1587–92 | After the recorded opening time of this closed server, an old gate alert is delivered unchanged with reviewAllNormal=false and verified=true. | Either version's body accepted at compare. | When the sender is known, require field_evidence.notice_now, which closes this gate. | open_gate_from_known_closed_sender |
| K81 | MEDIUM | 270–81 | Only pass and correction, no initial review. | The two receipts suffice, including in the author's positive test. | §13.1 claims all three. Require the first or document when supersession permits two. | no_initial_receipt_before_the_pass |
| K82 | MAJOR | 270–81,1466–69,1493–96,1509–16 | The only correction is typed as a field alert, or records another human OK with the conflict reason alone. | Last row has the right ID, re-check and conflict code. | Require an actual decision correction carrying the withdrawal history and both reasons. | no_decision_correction |

### K52–K67 on the joined head

The last column counts deliberate failures after reverting the checker and the companion sentence test together to the parent of `b64b7725b2`. K64 tests the companion file itself. All 21 failures were `Silent: wrong answer accepted`, with the coverage check using the same signal. The group rollback left all product code at the joined version. Both temporarily restored files were put back.

| ID | Original case | Place on joined head | Failures |
|---|---|---|---|
| K52 | Closed | 2394–2417 supply the published split to model_use.from_evaluation | 1 |
| K53 | Closed | 2386–87,2416–17 preserve countsComplete=false | 1 |
| K54 | Closed | 1288–90,1590–1605 require a person on reinstall | 1 |
| K55 | Closed | 1407–09,1427–33 require a unique counted category | 1 |
| K56 | Closed | 1402–03,1416–18 require a new supersession attempt in a complete history | 1 |
| K57 | Closed | 1224–25,1241–42 allow only an absent field to join empty | 2 |
| K58 | Closed | 1210–21,1253,1282–85 check retained OK reasons too | 1 |
| K59 | Closed | 1180–83,1264–67 reject an extra nested fact | 1 |
| K60 | Closed | 1194–96,1272–76 preserve measured misses in both allowed bodies | 1 |
| K61 | Closed | 3488–99 require the coherent change on a row carrying reasonCode | 2 |
| K62 | Closed | 633–51,3094–96 scan mixed escapes, refusals and the saved removal answer | 3 |
| K63 | Closed | 624–26 include report phrases | 1 |
| K64 | Closed | sentence tests 139–70 ask before_training too | 1 |
| K65 | Closed | 1127–30,1158–62 timestamp each ledger after reading | 1 |
| K66 | Closed | 554–81 preserve all old recipe rows in order | 1 |
| K67 | Closed | 1537–61 ask the product about masking and automatic names | 2 |

### Deliberately wrong products

I temporarily mutated four product files together and ran the seven named §12.2 product tests, including every parameter. The faults affected different branches. The failing assertions below distinguish them. This was one grouped mutation, with no changes to those tests. I restored all four files before running the same nodes on the joined product.

| ID | Fault injected into the product | Observed failure | Cases |
|---|---|---|---|
| K52 | model_use.from_evaluation selected the other split on a classification miss | Wrong split with zero misses instead of one | 2 |
| K53 | Same function skipped the incomplete and unreadable guard | usable instead of too_few | 8 |
| K54 | decision_records._deliver_one emitted 합격 for a model OK held for a person | Receiver observed four passes after restart | 1 |
| K55 | notice_follow._finish subtracted one ended pass from the summary | Four covered rows versus three counted | 1 |
| K56 | decision_records._discard deleted a superseded entry without recording its attempt | No attempt for removed number 2 | 1 |
| K60 | field_evidence.notice_now set independentMisses to zero | Zero versus two across all three kinds in both release states | 6 |
| K65 | decision_records._deliver_one deleted the row on a missing response | The query for the pending row returned None. Indexing it raised TypeError at the intended retention check, before the retry. | 1 |

Only **model_use.from_evaluation** and **field_evidence.notice_now** among the product functions called directly by this checker received deliberate faults in these seven tests. The other faults exercised the delivery and summary machinery. The following calls have no comparable mutation result from this second net. This does not imply the repository lacks ordinary tests for them.

- Notice projection, wording and masking use notice_body.decision and alert, pass_stops.shown, decision_reasons.reason_message and reason_details, decision_records.undecided_sample and hide_pending_prediction, display_names.saved_model_name.
- Evaluation, verdicts and presentation use verdict.validation_counts and called_good_counts, operation_trends.initial_verdict, calibration.interval95, review_counts.rates, routing_forecast.told and label_order.shown_before.
- The checker also imports constants and registries for conflicts, field notices, operational alert wording, upgrade markers, attempt and watch limits and recipe names. The §12.3 substitutions show that checker output follows the changed product. They cannot independently detect an incorrect product rule.

### Route A and the exception tables

The refusal loop no longer shadows the snapshot name. The original detection of a changed body, a missing supersession attempt within a complete list and receipt timestamps per project all hold on the original examples. The evidence still needs an independent time boundary. The only check at continue is a poll. The next full reconciliation follows return, uses the published decisions, and skips receipts_match there. It cannot reconstruct the new inspection from that list. A delayed receipt alone cannot prove a late send. In K68 the receipt *before* approval is decisive, while the late variant shows the absence of timing evidence. The listener timestamp and action times are on the same synthetic clock.

rejected_since requires the named photo's new state, review flag, reason, revision, prior reject, reviewer reset and link to the other inspection. The decision history revision and the transport revision are different. decision_records.py:2766–73 issues a monotonically increasing number with a clock floor. Requiring noticeRevision to equal 1 and 2 literally would be wrong. The missing checks concern the actual action sequence, identity, body and timing. I did not have the author's eighteen original receipts or independently measure the reported delay.

The new duration key explains losing both estimate values. The exception is wider than the pair (K76). A fresh restore explains a missing last-backup time, with the null exception limited to restores. The surrounding time allowance still accepts invalid values (K77). A whole published policy or history can legitimately match its source. A changed full policy is refused when the stored value is available. The prefix and sender exceptions go further (K72, K74). K74 isolates the return comparison. Absence of a continue-end listener boundary prevents proving the sender from that snapshot alone.

I traced TO_DATE, UPDATED, AGAIN, EMPTIED, GROWING, ADDED and ON_THE_WAY through their call sites. Tests of existing rows do not constrain the contents of newly removed rows (K78). The notice exceptions must respect when a summary existed and which release sent the alert (K79–K80). The missing sender timestamp in K73 is an unknown. The model test in K75 uses no sample rows or measured counts as evidence. Supplying facts from the card itself turns that absence into usable.

### What to inspect in hosted run 52792053242

For A on each system I would check the published and returned revisions, the refusal before loss acceptance, successful return and update again, the listener history at compare and continue, the three decision stages for photo 1 and the actual delivery numbers. Both restores must stay silent until registration. The second registration should deliver a test and no old decision. Compare removal backup and retained snapshot queues separately at reinstall. Check measured write restriction against the running service after each registration, including reinstall. Check the receiver and comparison failure markers as well as process exits.

For B check offline restoration and return without assuming any receiver. For C check dirty and low-space refusals with unchanged main process, the fill and occupied-port failures, all three interrupted stages and recovery commands where required, the old revision and settings and all saved records after recovery. A green total alone cannot establish the chronology missing above.

### Development-server results

- mvr group rollback of the review file before adding new cases, **81 passed, 21 deliberately failed, 0 expected failures, 0 skipped**.
- mvr product mutation of the seven named nodes, **0 passed, 20 deliberately failed, 0 expected failures, 0 skipped**.

<details>
<summary>Exact failed node IDs for both deliberate runs, rollback first</summary>

```text
backend/tests/test_crosscheck_life_2026_12_30.py::test_catalogue_addition_cannot_delete_a_recipe
backend/tests/test_crosscheck_life_2026_12_30.py::test_existing_number_does_not_replace_a_lost_one
backend/tests/test_crosscheck_life_2026_12_30.py::test_gate_forgets_a_miss
backend/tests/test_crosscheck_life_2026_12_30.py::test_hidden_field_in_reason
backend/tests/test_crosscheck_life_2026_12_30.py::test_hold_still_says_ok
backend/tests/test_crosscheck_life_2026_12_30.py::test_incomplete_cohort
backend/tests/test_crosscheck_life_2026_12_30.py::test_missing_known_fact[rejectSample-fact0]
backend/tests/test_crosscheck_life_2026_12_30.py::test_missing_known_fact[sourceDecisionChanged-fact1]
backend/tests/test_crosscheck_life_2026_12_30.py::test_old_number_after_reinstall
backend/tests/test_crosscheck_life_2026_12_30.py::test_open_fragment_before_training
backend/tests/test_crosscheck_life_2026_12_30.py::test_open_sentence_in_report
backend/tests/test_crosscheck_life_2026_12_30.py::test_open_sentence_outside_plain_success[mixed]
backend/tests/test_crosscheck_life_2026_12_30.py::test_open_sentence_outside_plain_success[refusal]
backend/tests/test_crosscheck_life_2026_12_30.py::test_open_sentence_outside_plain_success[save]
backend/tests/test_crosscheck_life_2026_12_30.py::test_receipt_before_live_queue_read
backend/tests/test_crosscheck_life_2026_12_30.py::test_reread_keeps_old_pass_reason[compare]
backend/tests/test_crosscheck_life_2026_12_30.py::test_reread_keeps_old_pass_reason[continue]
backend/tests/test_crosscheck_life_2026_12_30.py::test_substituted_cohort
backend/tests/test_crosscheck_life_2026_12_30.py::test_uncounted_summary_member
backend/tests/test_crosscheck_life_2026_12_30.py::test_unmasked_list_facts[change0]
backend/tests/test_crosscheck_life_2026_12_30.py::test_unmasked_list_facts[change1]

backend/tests/test_field_evidence.py::test_a_notice_never_lowers_the_measured_misses[field_gate_closed-False]
backend/tests/test_field_evidence.py::test_a_notice_never_lowers_the_measured_misses[field_gate_closed-True]
backend/tests/test_field_evidence.py::test_a_notice_never_lowers_the_measured_misses[field_gate_opened-False]
backend/tests/test_field_evidence.py::test_a_notice_never_lowers_the_measured_misses[field_gate_opened-True]
backend/tests/test_field_evidence.py::test_a_notice_never_lowers_the_measured_misses[field_pass_miss-False]
backend/tests/test_field_evidence.py::test_a_notice_never_lowers_the_measured_misses[field_pass_miss-True]
backend/tests/test_model_use.py::test_a_model_with_incomplete_counts_is_never_usable[left_out0-anomaly]
backend/tests/test_model_use.py::test_a_model_with_incomplete_counts_is_never_usable[left_out0-classification]
backend/tests/test_model_use.py::test_a_model_with_incomplete_counts_is_never_usable[left_out0-detection]
backend/tests/test_model_use.py::test_a_model_with_incomplete_counts_is_never_usable[left_out0-segmentation]
backend/tests/test_model_use.py::test_a_model_with_incomplete_counts_is_never_usable[left_out1-anomaly]
backend/tests/test_model_use.py::test_a_model_with_incomplete_counts_is_never_usable[left_out1-classification]
backend/tests/test_model_use.py::test_a_model_with_incomplete_counts_is_never_usable[left_out1-detection]
backend/tests/test_model_use.py::test_a_model_with_incomplete_counts_is_never_usable[left_out1-segmentation]
backend/tests/test_model_use.py::test_only_the_evaluated_photos_speak_for_a_model[test-val]
backend/tests/test_model_use.py::test_only_the_evaluated_photos_speak_for_a_model[val-test]
backend/tests/test_notice_follow_2026_12_23.py::test_a_number_counts_each_record_that_it_covers_once
backend/tests/test_release_lock_exits.py::test_no_number_of_an_earlier_version_sends_the_models_pass_after_another_start
backend/tests/test_waiting_pass_outputs_2026_12_22.py::test_a_notice_whose_answer_was_lost_waits_and_is_sent_again_under_its_number
backend/tests/test_waiting_pass_outputs_2026_12_22.py::test_no_number_leaves_the_queue_without_an_attempt_that_says_why
```

</details>

- mvr with the checker, sentence suite and all product code restored, **1,211 passed, 0 failed, 16 strict expected failures, 0 skipped**. I ran the seven product nodes above and all of `test_crosscheck_life_2026_12_30.py`, `test_acceptance_guards_2026_12_30.py`, `test_life_sentences_2026_12_30.py`, `test_held_passes_answers_2026_12_30.py` and `test_journey_notices_2026_12_30.py`. This included the new controls and K68–K80 as committed in `d5e7d60f95`. All 20 product parameters and all 102 original review cases passed.
- mvr with the final review file at `01167fcda8`, **103 passed, 0 failed, 19 strict expected failures, 0 skipped**. This includes the valid chronological control and all cases for **9 MAJOR and 6 MEDIUM** findings. The strict cases fail only on completed acceptance of the synthetic differences.

I did not start a hosted journey, collect real receiver traffic, re-record the fixture, install a service, interrupt an upgrade or run the whole backend suite. I did not verify the result of run 52792053242. These examples establish what the comparison accepts, without establishing an actual customer loss. All four mvr pytest commands and their children exited. No process remained in the development checkout or scratch folder. I started no detached jobs. `mvr --drop` removed both folders. Only the review cases and this report changed permanently.

**I do not sign the customer-life comparison at `b766914bb6` because it can accept a pass before approval, a missing decision correction, an old summary in place of a new notice and zero misses without a measured cohort.**

## Sixth reading · `6b21880bbe`

I fast-forwarded from `a876b01790` through `22938c161c`, `3eab5cf99d` and `6b21880bbe`. The only deletions in my file were the fifteen strict marks. Places below refer to `scripts/acceptance/customer_api.py` unless qualified.

### Deliberately disabled checks

- mvr, group rollback of both acceptance scripts to `a876b01790`, unmarked review file at `6b21880bbe`, **103 passed, 19 failed, 0 expected failures, 0 skipped**. All nineteen raised Silent at the intended assertion.
- mvr, six author nodes at `6b21880bbe`, **0 passed, 6 failed, 0 expected failures, 0 skipped**. Each node saw only its own switch via PYTEST_CURRENT_TEST. In order I returned no objection from out_of_time, always chose published in sender, bypassed reconcile, took any 재검 as a correction, supplied cohort and misses from the card, and skipped TOGETHER in beyond. The respective failures were a premature pass, a wrong sender, an unreported pass, a remaining human OK, usable without measured misses and a half-empty estimate. Both scratch changes were restored.

<details><summary>Exact intentional failures, rollback then switches</summary>

```
backend/tests/test_crosscheck_life_2026_12_30.py::test_continued_receipt_with_old_inner_fields[extra0]
backend/tests/test_crosscheck_life_2026_12_30.py::test_continued_receipt_with_old_inner_fields[extra1]
backend/tests/test_crosscheck_life_2026_12_30.py::test_correction_before_rejection
backend/tests/test_crosscheck_life_2026_12_30.py::test_new_recipe_with_no_registration_facts
backend/tests/test_crosscheck_life_2026_12_30.py::test_no_decision_correction[alert]
backend/tests/test_crosscheck_life_2026_12_30.py::test_no_decision_correction[wrong history]
backend/tests/test_crosscheck_life_2026_12_30.py::test_no_initial_receipt_before_the_pass
backend/tests/test_crosscheck_life_2026_12_30.py::test_only_half_the_estimate_disappears[basis]
backend/tests/test_crosscheck_life_2026_12_30.py::test_only_half_the_estimate_disappears[estimatedSeconds]
backend/tests/test_crosscheck_life_2026_12_30.py::test_open_gate_from_known_closed_sender
backend/tests/test_crosscheck_life_2026_12_30.py::test_pass_for_the_new_rejected_photo
backend/tests/test_crosscheck_life_2026_12_30.py::test_pass_outside_approval_interval[0]
backend/tests/test_crosscheck_life_2026_12_30.py::test_pass_outside_approval_interval[4]
backend/tests/test_crosscheck_life_2026_12_30.py::test_pass_repeated_after_correction
backend/tests/test_crosscheck_life_2026_12_30.py::test_published_actor_in_a_prefix
backend/tests/test_crosscheck_life_2026_12_30.py::test_restore_invents_backup_time
backend/tests/test_crosscheck_life_2026_12_30.py::test_split_name_without_counts
backend/tests/test_crosscheck_life_2026_12_30.py::test_summary_already_waited_before_the_new_pass
backend/tests/test_crosscheck_life_2026_12_30.py::test_unproved_old_sender

backend/tests/test_acceptance_guards_2026_12_30.py::test_rule_1_a_verdict_is_placed_by_the_listener_and_by_no_word_of_the_notice
backend/tests/test_acceptance_guards_2026_12_30.py::test_rule_2_a_receipt_has_a_proven_sender
backend/tests/test_acceptance_guards_2026_12_30.py::test_rule_3_everything_inspected_is_held_against_a_list
backend/tests/test_acceptance_guards_2026_12_30.py::test_rule_4_a_correction_is_a_decision_that_takes_the_pass_back
backend/tests/test_acceptance_guards_2026_12_30.py::test_rule_5_no_number_comes_from_the_card_alone
backend/tests/test_acceptance_guards_2026_12_30.py::test_rule_6_an_exception_is_as_narrow_as_its_cause
```

</details>

### New counterexamples

Each strict test raises Silent only when the checker finishes with no objection. These are examples of what it can accept, not observations of lost production data.

| ID | Severity | Place | Input | Accepted result | Required | Case (test_ prefix) |
|---|---|---|---|---|---|---|
| K83 | MAJOR | 414–433, 1639–50, 3703–5 | The new inspection's initial review has a 204 attempt, no delivery and no supersession. Only the later NG arrives. | The ID is counted as told. | Reconcile the live attempts before return. Require the missing receipt or evidence of supersession. The backup predates both. | new_review_lost_without_supersession |
| K84 | MAJOR | 421–432, 1729–38, 3753–59 | Marked NG on new-1, but both list and receiver stop at its initial review. | They agree and both IDs were told. | Check the continued history against the fifth decision mark. the_order_holds reads only the published records. | new_rejection_missing_in_both_list_and_listener |
| K85 | MAJOR | 385–388, 428, 3703–5, 3739–42 | A rejection and the withdrawal of the old pass share delivery 4, both after compare. | 4 exceeds the old pass number 2. The withdrawal counts as delivered. | A receiver discarding duplicates loses the withdrawal. Require distinct delivery IDs for different bodies within the interval too (decision_records.py:2906–12). | correction_reuses_a_delivery_already_consumed |
| K86 | MAJOR | 1697–1716, 444–451 | The new initial review has its ID but lacks its verdict, or its entire policy. The later NG is complete. | Only common keys compared. The final state masks the incomplete first decision. | Require a decision body, including its verdict and projected policy. Policy loss alone is MEDIUM. | missing_whole_notice_field |
| K87 | MEDIUM | 2840–59, 3118, 3165–73 | A pass is outstanding at the receiver and a withdrawn copy is in the pass folder. Omit either due warning key. | No addition invokes its rule. | Ask both warning rules even when the key is missing. Explicit null when due already fails. | due_status_warning_key_lost |
| K88 | MAJOR | 2686–2706, 2742–46 | Test photos contain ten good and one defect. A conflicting evaluation summary says ten defects and zero missed. | The summary overwrites the measured one. A card for twenty photos is usable. | Reject conflicting denominators. The single defect does not establish the minimum cohort. | defect_count_replaces_measured_cohort |
| K89 | MAJOR | 444–451, 1714–16 | New review revision 3, NG with revision missing, 2 or 3. | Last arrival is NG. | A conforming receiver follows the largest revision. The rejection can be lost. Require an increasing integer for changed content (administrator.md:687,697). | reject_loses_to_earlier_review |
| K90 | MAJOR | 1729–31, 1746–58, 3755–59 | Approval request spans 0.1–3.5 s. Pass arrives at 2 s naming the approval recorded at 3 s on the same clock. | The entire request interval allows OK. | Check the saved approval time as well as listener order. This pass preceded the decision it names. | receipt_inside_request_but_before_decision |
| K91 | MAJOR | 3700, 3765–71 | Second published photo has NG but no initial review or attempt for it. An unrelated drift alert waits. | Any waiting or failed entry disables the complete sequence check for every published photo. | Excuse only the particular pending state. Requiring photo 1 separately does not protect photo 2. | unrelated_alert_hides_missing_published_state |
| K92 | MAJOR | 234–44, 438–45, 1694–1708, 3696–3705 | After the restored hook's test and before removal, a new high revision replays the initial review of new-1. It was rejected, then its entire inspection was discarded on return. | The discarded list still justifies this receipt, and last_word cuts off at return. | Scope the saved list to the server that had the inspection. Refuse a post-registration replay that erases the received NG. | after_registration_replays_discarded_inspection |

### K68–K82 on the repaired checker

All 19 original probes now reject the specified difference. The dispositions below are for those inputs. Separate limitations appear above.

| ID | Status | Place and evidence | Cases |
|---|---|---|---|
| K68 | Closed | 1726–61 reject a pass before or after the approval interval | 2 |
| K69 | Closed | 1701–08, 1735–36, 1748–49 reject the invented OK for new-1. Its marked rejection also protects it before the continued list is read. | 1 |
| K70 | Closed | 386–96, 1750–51 require withdrawal to have begun | 1 |
| K71 | Closed | 1737–38, 1754–61 also check old receipts on return at 3696 | 1 |
| K72 | Closed | 1771–79 compare the history prefix, including the actor when sent | 1 |
| K73 | Closed | 192–224, 1878–80 require proof of the earlier sender for an automatic pass | 1 |
| K74 | Closed | 1487–94, 1714–16 refuse raw nested fields without published provenance. The old examples had no marks. The new matrix supplies them. | 2 |
| K75 | Closed | 2692–2707 need evidence outside the card when only the split name is known | 1 |
| K76 | Closed | 728, 793–99 require the estimate pair to empty together | 2 |
| K77 | Closed | 803–10 distinguish timestamps from other strings | 1 |
| K78 | Closed | 766–70 require registration facts from the empty registry | 1 |
| K79 | Closed | 1636–48 require the summary number to follow the waiting pass | 1 |
| K80 | Closed | 196–202, 1496–99, 1872–74 require the new form of the gate | 1 |
| K81 | Closed | 380–84 require the first review of photo 1 | 1 |
| K82 | Closed | 375, 386–406 require a decision, the withdrawal and both reasons | 2 |

### What the fifth run's 17 lines mean

**Six additions.** The old checker lacked both rules. The status model declares both defaults null in operations_status.py:491–92. Lines 840–50 set them from inPassFolder and notice_corrections. With no stranded copy and no outstanding withdrawal, null is right. The new tests invoke snapshot with both causes present, then both absent. Each field fails for null when due and for the product sentence when unwarranted. K87 shows the remaining omission. The listener approximates the ledger here. decision_records.py:416–25 also covers an attempted pass whose response was lost, which this successful-listener scenario does not measure.

**One photo.** The wording explanation fits the code. The old comparison read the photo without the receipt window. At 3908–11 and 3937–44 the checker now samples around the read. A correction still absent at the end requires the product sentence. If it arrives during the read either state can be valid. Once received and drained, 2878–85 check status, both inspections and both photo pages. The fifth log did not show the actual value. Its exact wording cannot be recovered from that line. The sixth trace supports the timing explanation.

**Ten receipts.** The old comparison at a876b01790:1266,1288–90 used reinstall to classify all earlier receipts. The published dispatcher (888996cf5f, decision_records.py:894–928) sends the queued decision body. This release (decision_records.py:3326–34 and notice_body.py:12–36) projects policy and history. Six initial states plus four changes explain ten policies and four nonempty histories. The reported differences match that projection. They give no evidence of a product error. I had the supplied summaries and the author's example, not the original payloads.

**Receipt matrix.** I ran test_sender_projection_by_stage for each row and field below. For each I added back the published-only inner value (defectThreshold or actor) and separately changed a retained value (reviewThreshold or revision). I also used a complete matching published receipt and then changed its threshold or actor. The matching old form passes in all six stages. K86 concerns a missing whole key.

| Stage at which a previously unreported new receipt is checked | policy | overrideHistory | Call site |
|---|---|---|---|
| compare | reported | reported | 3696, also 3705 for new arrivals |
| continue | reported | reported | 428 |
| return | reported | reported | 3696 |
| restore-1 | reported | reported | 3696 |
| restore-2 | reported | reported | 3696 |
| reinstall | reported | reported | 3696, also 3705 for new arrivals |

The matrix calls against_the_record with each step and a known sender. The examples use the same decision to isolate the stage variable. A continued inspection first exists after compare. Snapshot and remove **save** at 3665–78. They defer body comparison to compare and reinstall respectively. A fresh receipt during restore before re-registration is itself an error at 3730–36. told_once (1815–21) reports each offending receipt at its first comparison only.

### How much the green run shows

- The supplied 536 and 533 RESULT lines, no FAILED and the seven sequences of marks match the planned path. At 3725–28 the server count measures serving intervals, including a stop and hook registration. Seven is compatible with initial registration, update, return, update again, two stops and re-registration. Reinstall does not itself increment that counter. Four decision actions followed by a fifth fit OK, NG, NG, undo and the continued NG. A missing action would reduce that total unless a different action replaced it.
- The six plus six photos give twelve decision IDs. At 432 the second twelve is the size of the intersection with **all** received IDs. The separate last_word check requires a decision for each listed record. Losing every receipt for one usually gives eleven and an explicit failure. Losing only an intermediate state, recording a stale state on both sides or reusing a delivery can leave twelve and twelve. K83–K86 and K89 show the distinction. An entire skipped reconciliation would also remove its RESULT line.
- Twelve published receipts include ten decision states. The new release's cumulative 1, 9, 10, 10, 13, 13 count **all types**. The increase of eight fits six initial reviews or verdicts, a reject and a withdrawal. One fewer without a replacement would give eight at return and twelve at the end. A documented supersession can also reduce the number. The later increase of three spans restored registration, including its test. The supplied totals alone cannot identify each alert or prove delivery of each decision. A duplicate with another body can leave every total unchanged.
- None on both published notices is expected. There is no noticeRevision in that dispatcher. The withdrawal has a separate integer transport revision from decision_records.py:2766–73,3334. The three-state trace demonstrates a review, a pass and a correction seen by the listener. It does not show whether a receiver applying project and delivery deduplication and maximum revision accepted them. The comparison uses the arrival order. The published human approval timestamp also exists independently (888996cf5f, inspection.py:2020), which matters in K90.

### Boundaries and verification

The hosted matrix covers service registration, removal and reinstall on A and interrupted upgrades on C. B is the offline path on the older system only. customer_life.sh:163,249–266,343–380,446–483 gives only A a receiver. Neither the author's development replay nor these hosted routes combines a receiver with interruption or offline recovery, exercises a receiver that deduplicates or loses its acknowledgement, or starts another inspected batch after re-registration and reinstall. The listener at 38–57 logs JSON and answers 204. Those omissions limit the meaning of green. No requested installation step was shown to be missing from both accounts.

I used synthetic answers and queues. The later-stage cases run the actual snapshot queue checks with GET and copy work isolated. I did not run a hosted life, installation, browser, actual upgrade or whole backend suite. I relied on the supplied hosted results. Only my tests and this report differ from the reviewed head.

| Development server via mvr | Passed | Failed | Strict expected failures | Skipped |
|---|---:|---:|---:|---:|
| Review file, group rollback | 103 | 19 | 0 | 0 |
| Six isolated author switches | 0 | 6 | 0 | 0 |
| Review file through K88 | 138 | 0 | 8 | 0 |
| Review file through K91 including subsequent snapshots | 139 | 0 | 13 | 0 |
| Review file through K92 | 139 | 0 | 14 | 0 |
| Final at `192feeb919`, all three files below | 1,022 | 0 | 14 | 0 |

The final mvr run included `test_crosscheck_life_2026_12_30.py`, `test_acceptance_guards_2026_12_30.py` and `test_journey_notices_2026_12_30.py` in full. All 122 original review cases passed. All fourteen strict examples reproduced the ten new findings, nine MAJOR and one MEDIUM. The six pytest commands and children exited. No detached process was started, the process inventory for the development checkout and scratch folder was empty, and `mvr --drop` removed both.

**I do not sign the customer-life comparison at `6b21880bbe` because it can accept a lost rejection or pass withdrawal, a pass before approval and a usable model with conflicting defect counts.**



## Seventh reading

**Do not sign `a0a14abe4e`.** The fourteen old probes for K83–K92 now get objections. In the new probes the comparison accepts a run whose rejection reached the receiver only as review, a run that counts a pass with no supporting photo, and usable cards that contradict other numbers of their evaluation. It also counts a receipt that reverses the final rejection after the last state check. These are differences in prepared answers and logs. I found no evidence that any of them occurred in hosted run `52876155052`.

### What the new tests show

The cases are in `backend/tests/test_crosscheck_life_2026_12_30.py` at `fa14df67ff`. Each strict mark catches only `Silent`, raised when the expected objection is absent. File locations below refer to `scripts/acceptance/customer_api.py` on the reviewed head. I kept the comparison and product unchanged. In the examples, the inspection, ledger, evaluation and listener are independent sources. A discrepancy between them is the injected fault. I did not infer that the current writer produces the discrepancy in normal operation.

| ID | Kind | Case, with `test_` omitted | Evidence the comparison accepts |
|---|---|---|---|
| K93 | 1 | `continued_run_and_its_ledger[weak]` | The continued inspection lists two NGs, one by a person and one automatic. Photo 2 is NG on the photo page too. Its decision list entry and only receipt both say 재검. The ID is present. Lines 461–480 check membership, then use only the list for the verdict. Lines 3032–40 read the run and photos again for warnings alone. |
| K94 | 2 | `continued_run_and_its_ledger[pass]` | The same run counts NG=1, OK=1. Photo 1 is a human NG. Photo 2 is REVIEW without a person, and the ledger and receiver also have no pass. Every photo is accounted for. The run's OK count has no possible owner. The old six copies in `verify_passes` are a different inspection. |
| K95 | 3 | `one_test_evaluation_in_the_model_list[total]` | On the very row that adds the usable card, `metrics.test.total` is 21. The test matrix, result, facts and card have 20. At 2834–46 the checker takes only defects from the listed denominators. The published list does carry total (`888996cf5f`, training_options.py:1394). |
| K96 | 3 | `one_test_evaluation_in_the_model_list[overcalls]` | One good photo was called defective with confidence 1. The matrix, mistake and published overcalls agree. The usable card says all ten good photos passed, zero rejected and zero deferred. Lines 2852–58 supply rejected from the card itself. The published raw count alone need not imply a rejection at a different threshold. Here even the class prediction rules out ten good passes. |
| K97 | 3 | `validation_recount_against_the_same_split[chart]` | The validation matrix, photos and facts give 9 good and 11 defective. The validation chart and counts derived from it give 10 and 10. Both total 20. Lines 2842–49 omit the counts returned by `policy_says` from the agreement test, then use them for the usable card. A separate extra photo against the facts is correctly refused. |
| K101 | 1 | `last_batch_receipt_between_two_reads[True]` | The NG and identical retry have number and revision 104. During the operations-status read a fresh 105 for that decision says review, the same fault as §15.3 P12's “review after” at a later point. Both reads have matching attempt logs. The final receiver follows 105. Calling `last_word` on those final receipts objects. `inspect_last` reads them at 510 but checks only queue, transport and retry after the state check at 473–76. |

The run cases use the two separate answers the comparison actually reads. The product counts buckets in `inspection.py:2814–22,2876` and stores records separately in `decision_records.py:224,432`. For K93–94 compare effective photo verdicts with the complete run counts and the ledger after decisions settle. For K95–97 include the model list total and policy recount, and test the card's cells against known class calls. For K101 use one final sample of queue and listener for the transport and state checks. The same six receipts should have the same outcome regardless of when the status page was read.

**Output with no FAILED line.** K93 and K94 both emitted the first line below. K95–97 all emitted the middle three. K101 emitted the final two. The tests intercept `fail` and inspect its arguments as well as exercising the normal `result` path.

```
RESULT continue: notices since the update: 3 decisions listed, 3 of them told, the last word of each is the one of the list, and no page warns of a correction or a copy any more
RESULT compare: GET 1 {200: 1} differing bodies=1 status changes=0
RESULT compare: /api/v2/projects/*/models added .items[].modelUse+
RESULT compare: listener=0 types={}
RESULT inspect-last: notices since the update: 2 decisions listed, 2 of them told, the last word of each is the one of the list, and no page warns of a correction or a copy any more
RESULT inspect-last: inspected after the reinstall=2 receipts=6 without an answer=1
```

### Not holding the signature

- K98 (list) `reject_before_its_request` was refused before the round. With a saved time 0.4 seconds before the start mark and a receipt 0.2 seconds before it, the one-second tolerance lets the saved clock override the listener's order for NG. The receiver still gets NG.
- K99 (list) `withdrawal_uses_smaller_unused_number` was refused before the round. Delivery 2 withdraws pass 3, with distinct numbers and a rising revision. The receiver takes it. Normal increasing allocation would not produce that sequence.
- K100 (list) `success_before_first_receipt` isolates `every_state_told`. Its range starts at the minimum receipt, so an earlier successful attempt can lie outside it. `receipts_match` objects when invoked on the same log.
- K102 (list) The warning helpers and some counts still use raw arrivals. A stream objection can accompany the wrong warning diagnosis.
- K103 (list) The restore exception at 539–42 omits sorting and permits fewer secondary changes than `decision_records._waited_pass` at 2887–2907, yet requires no evidence that this pass actually waited in the restored backup.
- K104 (list) The lost-answer switch selects the next decision, and the final count checks one unanswered number twice. The RESULT lines alone cannot identify the silent verdict, the number or the two bodies.
- K105 (list) `receiver` flags but saves a first unnumbered new-release decision when nothing is held, despite §15.1 saying it ignores it. The stream objection prevents a silent success.
- K106 (list) K84 and K85 also leave delivery gaps. Their tests can pass when a different rule catches the same input.

### K83–K92 and the evidence for P1–P14

All fourteen original examples now pass as rejection tests. Each “yes” below means the cited tests require a negative result for their bad example, and the named function checks that part of the property. It does not claim that deleting just that function would make every cited test fail. I ran the tests and traced their assertions. I did not reproduce the author's mutation counts. Names below abbreviate the test names in §15.3, in the same order.

| P | Function and negative example | Limits and old cases |
|---|---|---|
| 1 | Yes. `receiver` drops duplicates, compares the bodies and checks the previous answer. K85 reused number and the guard's model matrix both exercise it. | K85 reported. The matrix separately asserts which receipt wins. A restored repeat is an explicit exception, K103. |
| 2 | Yes. `receiver` reports missing, lower and equal revisions on changed new content. | K89 reported in all three forms. The guard also checks retention of the largest revision. The old release has no revision. |
| 3 | Yes. `out_of_time` compares the saved history times and carried review time with arrival. Both the request-interval and whole-body tests make arrivals too early. | K90 reported. The test concerns saved decision times, not every timestamp on a notice. K98 concerns the missing lower bound from the mark. |
| 4 | Yes. `against_the_record` asks for the projected keys and checks values via `as_it_stood`, `as_listed` and `differing`. Both tests remove whole keys. | K86 reported for verdict and policy. The missing-key tests alone do not check substitutions. The earlier stage matrix changes retained fields. |
| 5 | Yes for the lists used. `last_word` compares the winner's verdict and history length. The named guard removes and overwrites the withdrawal and removes the published pass. | The guard does not itself drop a final NG. P12 does. K93 and K101 limit the claim. |
| 6 | Yes. `every_state_told` checks published sequences and matches missing states to distinct intervening supersessions on the new release. Both tests cover omissions. | K83 reported. A 204 cannot substitute for a missing state. §15.4's anonymous supersession limit and K100 remain. |
| 7 | Yes. `decisions_kept` checks histories, timing and missing marked IDs. The named guard independently removes a row, a change or its time and adds an unmarked decision. | K84 reported. Line 471 separately requires membership of the new photos. It does not read their verdicts. |
| 8 | Yes. `data_of` selects the list in `against_the_record`. Both tests replay a discarded inspection. | K92 reported. `last_word` can also object to the new winner. `stands` scopes marked decisions. |
| 9 | Yes for the three cited bad passes through `out_of_time` and record matching. `receipts_match` adds the sender and delivery bound for automatic passes. | The three cited reader tests do not call `receipts_match`. The guard `test_a_pass_under_a_new_number_needs_a_person` tests that part. It is not called at continue. K94 involves a count, without a pass receipt. |
| 10 | Yes. `taken_back_told` and `corrects` require a withdrawal decision after rejection starts, with undo and both reasons. Both reader tests require a complaint. | They also call record matching if necessary. The alert and bad history are distinct cases. This tests the journey's first photo. |
| 11 | Yes. `every_state_told` and `last_word` scope the exemption to a waiting decision ID. The latter also requires an address. | K91 reported. Its missing initial state tests only the former. The P5 guard checks the other ID, alert and missing address. A failed row grants neither exemption. |
| 12 | Yes on the sampled batch. `inspect_last` calls `reconcile`, then `notices_follow` and `receipts_match`, and checks retry multiplicity. | One control and seven bad cases. “Reject lost” also removes the unanswered delivery. “Review after” arrives before reconciliation. K101 moves only the arrival window. |
| 13 | Partial. `usable` compares matrix, cohort, facts and listed defects. The two cited tests require rejection of conflicting denominators. | K88 reported. K95–97 break the broader claim. |
| 14 | Yes. `unnamed` explicitly asks `correction_warned` and `copy_warned` even for missing keys. | K87 reported for both. The author's guard substitutes truth predicates for the warning functions. The reader uses both real predicates and additionally checks due and spurious values. |

### Receiver and deleted checks

The guide at `docs/manual/administrator.md:693–699` gives three steps. The listener reads the delivery header and JSON. It does not authenticate or check timestamp freshness (steps 1–2, excluded in §15.4). For step 3 the model discards repeats keyed by project and delivery and takes the largest integer revision by decision ID. The normal callers split projects first. The model's winner map itself is keyed by ID alone. It processes unnumbered published decisions in arrival order until a numbered winner stands. It also diagnoses sender faults, including a repeated answered delivery and changed content without a rising revision. A receiver following the guide can simply drop a repeat. Reporting it is an additional comparison check. See K103 and K105.

Remaining decisions outside the model are at 417–27 (pre-filtering to one ID before deduplication, then using raw review and pass positions), 479 (count of any mentioned ID, even on an alert), 3000–04 (last arrival per ID for the warning), 3016–19 and 4095–98 (last raw verdict, without project filtering, for correction timing), 3934–47 (history lengths from arrivals, including repeats) and 510–18 (final sample). State and “told” claims need the accepted sequence or winners from a common sample. Transport evidence still needs raw receipts, including attempts, retries, listener continuity, the duplicate prohibition and silence while unregistered. The restored warning also needs the server's own cutoff because that server has no ledger of the discarded run.

| Deleted check in §15.1 | Present coverage and difference |
|---|---|
| Any delivery seen in an earlier snapshot | P1 checks the whole history within each project. Cross-project numbers, unanswered retries and the restore exception can now pass deliberately. The unchanged listener prefix is still checked. |
| Cut off `last_word` at return | P5 and P8 keep receiver state across the boundary and restrict supporting lists. P7 scopes the acts. K92 now fails the comparison. |
| Compare withdrawal numbers with the pass | P1 and P2 protect identity and revision. P5 and P10 check the resulting correction. None requires a larger unused delivery number, K99. |
| Disable all published sequence checks on any pending or failed entry | P6 and P11 narrow that exemption. P5 still checks the winner. K91 now fails the comparison. |
| Require the start mark for the named decision | P3 checks saved time, P7 checks the marked interval with tolerance, P9 still uses approval marks and P10 uses the start of withdrawal. K98 shows the uncovered NG order. |
| Let the summary replace the defect count | P13 rejects conflicting denominators before using measured counts. K88 now fails the comparison. The other sources in K95–97 remain separate. |

I loaded the previous checker from `a9d86169fe` as a separate module in the development checkout's temporary directory. The exact K98 and K99 inputs produced objections there, and neither produces one now. No acceptance file was replaced.

### Hosted evidence and the lines outside §15

I read the five supplied RESULT files of `52876155052`, 1,242 lines in all. The hosted revision is the snapshot `ecf80e2dc5` of `a0a14abe4e` (C line 50), the published one `888996cf5f`. Section 15 describes a different, development-server replay. It does not supply the following hosted values. The ranges count from one in each supplied file and group repeated diagnostics and field inventories by their printed headings. Times, storage sizes, generated identifiers and ordering vary between jobs.

| A 22.04 | A 24.04 | What those lines say and why |
|---|---|---|
| 1–6 | 1–6 | Published install succeeds, unit status 218 triggers the explicit retry without ProtectKernelModules (`customer_life.sh:121–133`). Revision and sign-in succeed. Scheduled backup is enabled, then the script stops the timer at 161 to avoid an interruption. |
| 7–20 | 7–20 | Inspector and key, one hook test, seeded detection/segmentation/anomaly 16/16/4, training, six inspected, pass/reject/undo, no old sheet route, reports, sorting 36/6. Line 12 is a deliberate order difference. `numbered` checks four each of 2, 10 and dent and zero of 02. Browser order 2, 10, 02, dent differs from count key order. `reordered` checks the displayed order (§9.4). |
| 21–35 | 21–35 | Snapshot 1,503 GETs, 1,431 successes, 52 missing and 20 invalid requests. Section 8.3 explains the individual refusals. Twelve receipts are ten decisions, a test and drift. Four marks, six copies, one pass. Published backup has twelve attempts and no wait or failure. |
| 36–52, 228–236 | 36–52, 229–237 | Upgrade twice, exit 0. First admin checks show GPUs 200, readiness 404 then 200 and issues 0→1. The issue ID is absent. Both upgrades print certificate scope, readiness and possible 503 during checks, explicit return instructions, UTC fallback, inactive timer and missing write-restriction measurement. None is a failed receipt. |
| 53–70 | 53–71 | Six label exports retain content with provenance. Twice six maps, two packages with instruction/reference changes, evaluation files absent with unknown misses and noted with 2→2. Forecast unknown without measured cohort, sampled rejects on the held model. Admin, backups and pretrained gain 3/2/2 rows. See the exceptions below. |
| 71–156 | 72–157 | 1,503 GETs, 1,477 successes, six 404s and twenty 422s. The 46 old missing explanation routes now answer. Six refusal groups, 11 “as this release says it”, 43 “added”, 25 “expected”. These are grouped paths, not individual requests. |
| 157–161 | 158–162 | Address present, queues empty. The thirteenth receipt is a certificate alert. The six original decisions and copies still have one pass. |
| 162–175 | 163–176 | Operator moves the old pass aside, then the new run, NG, sheet, report and backup. The first photo moves to revision 2, leaving five reviews and one NG. The warning was present before the correction arrived. The listener trace is review, pass (both unnumbered), withdrawal (numbered). Twelve IDs listed and told after drain. |
| 176–204 | 177–205 | Exit 3 is the required loss preview. It warns of the human NG, six new decisions, one model, sheet and report, two changed jobs, designation and excluded audit/chat data. Acknowledged return exits 0 and runs the published revision. |
| 205–227 | 206–228 | Two packages match. Admin/backup rows +3/+3. Same statuses as the old snapshot, 12 differing bodies from session time, free space, acceleration and backup metadata. No queue wait. Listener 21, including 18 decisions. The return restores the old one-pass record. The operator's move persists. |
| 237–343, 344–450 | 238–345, 346–453 | Each restore succeeds with six matches. Exports, packages, forecasts and pretrained rows +2 repeat. Same GET totals and statuses as compare. Each has 11 release changes, 43 additions and 27 expected groups. Webhook address/owner/enabled and pretrained install directory join the latter. Backup fields now describe a restore. Listener 22 both times, still 18 decisions. The intervening arrival is a second certificate alert before the first disconnected interval. |
| 451–454 | 454–457 | Re-registration shows a certificate alert and test. Removal backup shows zero waiting or failed and **2 attempts on 22.04, 3 on 24.04**. That timing difference is outside §15. The next saved listener has 25 receipts, including four certificate alerts. The two hook-time receipts alone do not account for the increase of three. |
| 455–488 | 458–491 | Removal baseline 1,643 GETs. 1,565 OK, five 409, eighteen 403, forty-six 422 and nine 404 (§8.3). Three 404s are the discarded report and its HTML and spreadsheet. Seven service intervals, five decisions, no pass copy. Units, environments, rollback code and built web assets removed, data, configuration and checkout retained. |
| 489–530 | 492–533 | Reinstall succeeds. Two packages match, same refusal groups and statuses. The 28 changed bodies concern sessions, space, clocks, drift, operation day, acceleration, sheet preview, copy checks/retention and readiness. Empty queue, address present, listener still 25. |
| 531–533 | 534–536 | Final batch after the retained comparison. Eight decisions listed, eight told, two inspected, five receipts, one unanswered. Cleanup inactive. |

The 11 release-change groups cover projects and project detail, drift, operation trends, catalogue, routing forecast, designation preview, charts, results, operations status and review settings. The field inventories at 89–156, 269–338 and 376–445 on 22.04 (90–157, 271–340 and 379–448 on 24.04) are checked by `expected`, `beyond`, `unnamed` and the special file rules. They include session, capabilities, home, project settings, records/exports, folders, labels, inspection images and rows, training, models, reports and server data. The lines identify field names only. Matching groups cannot establish that all values agree.

- **Proposal.** Only 24.04 A lines 63, 248 and 356 swap one train→val and one val→train. That is one different photos response, accounting for 503 versus 502 bodies at each comparison. Lines 3770–75 waive the split field for four anomaly photos with no trained model at the closed-release stages. They do not require the swap to balance. The logs do not identify why the proposal changed.
- **Restored queue.** A 339/446 and 341/449 respectively show 0→1 waiting, zero failed, address false. `notices_follow` allows an unattempted alert and forbids a fresh decision or test without the address (§6.2). The subsequent certificate alert fits. The waiting row's type and ID are absent from RESULT.
- **Write restriction.** A 67/68 show unknown with writable program and data on the inherited unit. After registration 22.04 A 249/356/493 shows applied, program read-only and data writable. Only 24.04 A 251/359/496 shows unrestricted and both writable. `service` and `restriction_told` check the unit and mounts (§6.1).
- **Final receipts.** `customer_life.sh:245–268,483–485` orders the hook, removal, reinstall, retained comparison and final batch. `inspect_last` opens the pass photo and sets the silent flag before NG. The listener records the request and closes without answering. The five receipts fit two initial decisions, OK, NG and its retry. The same P1–7 and P9 rules run on the first sample. K101 and K104 bound what the later count proves. Snapshot and removal save evidence for compare and reinstall. The published sequence check runs at compare, the new sequence checks at the two reconciliations, and the other compared stages run stream and last-word checks.

**B, 22.04 only.** Lines 1–7 repeat the published startup and small eight-photo case. Lines 8–10 are a real publication block, exit 1 and 34 licence flags, with no customer archive. The harness explicitly accepts this only with pre-publication evidence and no archive (shell 404–417). Lines 11–21 show unpacking, loopback-only qualification, offline install and update, sign-in and eight retained verdicts. Revision `null` is what the offline script expects. Lines 22–27 return to the old revision and eight verdicts and show inactive cleanup at all three levels.

**C, both systems.** Line 1 reports prerequisites exit 1, which `first_day` logs and continues past. The reason is absent. Lines 2–17 repeat startup, 218 workaround, role and project setup including numbered labels and a five-project, six-row baseline. Lines 18–21 reject the dirty checkout. Lines 22–27 reject low space before stopping. Lines 28–36 show free space zero, error 28 and a failed backup followed by restart. Lines 37–44, 45–53 and 54–62 show deliberate exits −9 during backup, installation and after migration, offline probes and subsequent recovery. The tails include the old copy warning, test-client import, build chunk advice and certificate warning. Lines 63–73 show the occupied port, incomplete automatic return and recovery command, then the old version and matching model, decisions and CSV again. Neither B nor C connects a receiver. Green here does not clear the licence review or explain the prerequisite failure.

### Checks and limits

All seven pytest runs below used the development server through `mvr`. Zero skips throughout. Two earlier invocations found no bare python or pytest executable and ran no tests. I used the interpreter provided by the project for all seven. The first validation mutation was a correct rejection, so I kept it as a passing control and separately tested the chart discrepancy.

| Run | Passed | Failed | Strict expected failures |
|---|---:|---:|---:|
| First probes | 3 | 1 strict XPASS | 7 |
| Same validation node without mv_free_apps | 0 | 1 strict XPASS | 0 |
| Prior checker, K98 and K99 | 0 | 2 intentional strict XPASS | 0 |
| Prior checker, same two with --runxfail and without mv_free_apps | 2 | 0 | 0 |
| Final 14 probes and controls | 5 | 0 | 9 |
| Whole four files on test commit `fa14df67ff` | 1,076 | 0 | 9 |
| Six signing cases and five controls, stdout enabled, without mv_free_apps | 5 | 0 | 6 |

The whole-file run included `test_crosscheck_life_2026_12_30.py` (153 previous plus five new passed and nine strict expected failures), `test_acceptance_guards_2026_12_30.py`, `test_preview_comparison_2026_12_30.py` (imports the review fixtures) and `test_journey_notices_2026_12_30.py`. Exact development-stage XPASS nodes, the first one twice and the others on the old checker only, follow.

```
backend/tests/test_crosscheck_life_2026_12_30.py::test_validation_recount_against_the_same_split[True]
backend/tests/test_crosscheck_life_2026_12_30.py::test_reject_before_its_request
backend/tests/test_crosscheck_life_2026_12_30.py::test_withdrawal_uses_smaller_unused_number
```

I read existing hosted RESULT lines only. I did not run installations, upgrades, any hosted jobs or life routes, the whole backend suite, web tests, screens, lint or format checks. The new cases use synthetic data. I did not inspect the hosted raw queues, request bodies or headers. All commands and test children exited. No detached processes were started. The checkout and scratch process inventory showed only the inventory shell itself, which exited. `mvr --drop` removed both directories.

## Eighth reading

**Do not sign at `2ab0b5103d`.** The six cases that held the previous signature now draw objections. Five new cases complete without one. A restored rejection can leave the receiver at review. The last complete page read can record either an unannounced rejection or a pass with no approval. A usable card can contradict the calls in its own validation table or the error count of its own test. These are differences in the evidence read by the comparison. The cases do not establish that the hosted product produced any of them.

### Findings that hold the signature

Each test below uses synthetic recorded answers. Each has an unchanged control. The strict marks accept only `Silent`, raised after the comparison has finished with an empty list of objections. The tests collect calls to `fail` and leave `result` printing. Line numbers refer to `customer_api.py` on the reviewed branch.

- **K107 (1)** `test_eighth_restored_word[reject]`. A published review has no human history. After restoration the list gives that same ID an initial and current rejection with model verdict NG, consistently on both reads. Only the old review reached the receiver. At 639–65 `moved_since` checks whether the ID is new or the history length changed. Neither happened. The older entry wins, `every_state_told` finds state zero from before the restore, and only the two new photos get the page check. Both state and transport finish cleanly.
- **K108 (1)** `test_eighth_final_pages[reject]`. At continuation, the second new photo is review in the list, the run, the photo and the receiver. On the final complete read the photo and list both say reject and the run counts two rejects. The listener still has review. The second list at 495–505 is neither saved nor compared with the first list or the receiver. No later check in the replay of return through reinstall objects.
- **K109 (2)** `test_eighth_final_pages[pass]`. On the same final read the second photo and its row say pass. The run counts one reject and one pass. The model and initial verdict say review, there is no human decision, no history, no approval mark and no automatic pass on this release. Agreement among these three fresh answers does not justify the pass. No late receipt is needed for either case.
- **K110 (3)** `test_eighth_two_pages_one_evaluation[val-1]`. The same validation set has ten good photos. The table, one recorded error at confidence 1, overcalls and the model list say one good photo was called defective. At a rejection threshold of 0.6 it cannot have passed. The chart, policy and usable card give ten good passes. In `usable` at 2917–36 a validation recount skips `spread`. Only good, defects and total are compared across these sources.
- **K111 (3)** `test_eighth_two_pages_one_evaluation[test-1]`. The test table has twenty diagonal calls, zero off diagonal and no mistakes. The model list adds `metrics.test.wrong=1` beside the usable card. That field counts unequal truth and prediction (`training_options.py:1763`). At 3388 `among("total")` accepts one. Neither `usable` nor `cards_agree` compares it with the table. Both K110 and K111 include the list and results URLs in the same snapshot, so the six-cell comparison runs.

Relevant stdout from the development server, with the identical K108 and K109 lines given once, follows. No `FAILED` line was produced.

```text
K107
RESULT inspect-last: notices since the update: 3 decisions listed, 3 of them told, the last word of each is the one of the list, and no page warns of a correction or a copy any more
RESULT inspect-last: inspected after the reinstall=2 receipts=5 delivery numbers=4 without an answer=1
RESULT inspect-last: verdicts of 2 photos in 1 inspections were held against the list of decisions and the counts
K108 and K109
RESULT continue: notices since the update: 3 decisions listed, 3 of them told, the last word of each is the one of the list, and no page warns of a correction or a copy any more
RESULT continue: verdicts of 3 photos in 2 inspections were held against the list of decisions and the counts
RESULT reinstall: listener=6 types={'decision': 6}
K110
RESULT compare: GET 2 {200: 2} differing bodies=2 status changes=0
RESULT compare: /api/v2/projects/*/models added .items[].metrics.val.wrong+,.items[].modelUse+
K111
RESULT compare: GET 2 {200: 2} differing bodies=2 status changes=0
RESULT compare: /api/v2/projects/*/models added .items[].metrics.test.wrong+,.items[].modelUse+
RESULT compare: /api/v2/projects/*/models/*/results added .validationPolicy.testCounts+
```

### Not holding the signature

- K112 (list) `test_eighth_answer_during_last_journal_read` prints `RESULT after interruption revision=live` and `RESULT recovery command in journal after 0s` without reporting that the server answered.
- K113 (list) `test_eighth_current_threshold[None]` removes the only statement of the current threshold. The forecast is optional to the comparison. With the field present, 0.6 passes and 0.7 draws an objection.
- K114 (list) Contrary to §16.2, a restored sorting result can use the same exception. The product permits it too. `test_eighth_sorting_repeat` proves the same class passes and a changed one fails.
- K98 (list) The early NG can precede the request within the saved-clock tolerance. The receiver ends at NG.
- K99 (list) The unused lower delivery number carries the later revision. The receiver takes the withdrawal.
- K100 (list) `receipts_match` does object on these data, but continuation does not call it on this queue. The unexplained success identifies no missing rejection or withdrawal.
- K102 (list) The warning helpers still read raw arrivals. The claim that `stream` always objects first is too strong. Permitted retries are dropped and warning checks can precede `stream`. The final winner is checked separately.
- K106 (list) K84 and K85 still draw objections. A second objection about missing delivery numbers can mask loss of the intended check.

### What the earlier cases now prove

The messages below are the hosted failure forms for the test inputs, inferred from the code. They did not appear in the green control. A plus sign belongs to an added field and the trailing shape hides the values.

| Case | Reports it now and second source | Failure line |
|---|---|---|
| K93 | Yes. Effective photo verdict from the inspection against the separate decision ledger. `last_word` checks the listener against that ledger. | `FAILED continue: notices: photo 2 is NG on the page of its inspection and REVIEW in the list of decisions` |
| K94 | Yes. The checker counts each displayed effective verdict itself and compares it with the server's run buckets, processed, total and pending counts. | `FAILED continue: notices: the counts of the inspection are not those of its photos; …` and the equivalent `reviewCount` line |
| K95 | Yes. The model-list total 21 is compared with the same split's table and evaluation facts, both 20. Project labels also count where available. | `FAILED compare: /api/v2/projects/*/models adds .items[].modelUse+ {…}` |
| K96 | Yes. The published table and mistake confidence constrain the test card independently of the card. The result policy fixes the remaining cells when both URLs are present. | Same `FAILED compare` modelUse line as K95 |
| K97 | Yes. The validation chart is recounted and compared with the published table, project labels and evaluation facts. Ten defects disagree with eleven. | Same `FAILED compare` modelUse line as K95 |
| K101 | Yes. The separate listener contains the late review. The settled queue records its attempt and the list still says reject. | `FAILED inspect-last: notices: the last word on photo 2 is not what its record says; verdict 불합격 -> 재검, revision 1 -> 0` |

These are independent observations of a discrepancy at a page, count, card or delivery. Full independence of cause is more limited. K93 reads a ledger (`decision_records.py:1435`) derived from the inspection, and K94's two server counts use the same buckets (`inspection.py:2869–76,2928–31`). Neither proves that the underlying verdict was authorized. K95–97 share a training evaluation and the product's counting and card functions. The chart, table and recorded calls give separate evidence against a wrong summary, while the current card and policy can share a counting error. K101 has a separate witness to delivery in the listening process. The attempt and the ledger alone cannot establish what it heard.

**K94 in isolation.** Disabling one of two objections leaves the other active on the old example. That is a limitation of that test as a mutation check. With the actual rules active `test_eighth_one_count_alone` changes only `counts` or only `reviewCount` and gets exactly the corresponding objection. The author's guard at 2436–65 also separates them and requires missing fields on the whole read. I found no silent pass caused by just one wrong count in a complete response. K109 has perfectly matching counts and a missing basis for the verdict.

### Which read each check uses

- **Inside reconciliation.** `settled` (451–61) takes a queue, the listener and a queue again, up to 30 tries. The first queue must exist and have no waiting row. Only `waiting`, `failed`, `last` and `attempts` must agree. The address, other projects and the full queue bodies are outside that stability test. `reconcile` (506–28) drains once, reads the list, newest run and photos and evaluates `no_warning_left` on the status, runs and photos **before** the second sample. It then saves the list and runs `against_the_record`, `stream`, `last_word`, `every_state_told`, `decisions_kept` and the photo comparison. The notice rules use the second sample. There is no new read for the printed count, which counts distinct IDs in arrivals, including any earlier record of an ID.
- **Final batch.** At 537–60 an earlier pair sets the lower bound and the listener offset. There is a drain before each human action. At 560–76 both transport checks, the lost-answer check and the printed totals consume the pair returned by `reconcile`. K101 is closed within that interval. At 4374 `every_photo("last")` then reads the server again, outside the sample. Continuation does the same at 392 for both runs. Those reads do not update the saved list.
- **Earlier observations.** `mark` (153), `serving` (224) and `hook` (270–76) record positions, ledger opening and registration at their own times. `verify_passes` (4253–55) brackets the photo read with `corrected` and, conditionally, a queue read. `taken_back_told` (418–31) polls its own filtered arrivals, checks the history and withdrawal time before reconciliation. `correction_warned` (3130) and `corrected` (3148) use last raw arrivals. These checks do not all run on the final sample.
- **Snapshots and backups.** Saves mark the listener cutoff, read the queue, check backup continuity where applicable, then read receipts and check their order (3980–89). Comparisons read receipts then the current queue once (3987–4038). They use the resulting pair for transport, stream, ledger, the main project's last word and displayed queue figures. Published states are checked at compare. `receipts_match` runs at compare and reinstall, plus the final batch. `kept_until_the_snapshot` and `keep_notices` (4138–53) have separate listener reads for the intervening periods. There is no global final pair across these operations.

### K103 to K105

**K103 is in.** Lines 586–612 require a decision waiting in the backup with text for the same project and number, an intervening start mark for `NOBODY`, and `decision_records._waited_pass(RESTORED, …)` on the saved text and projected later body. The product checks a releasing verdict, equivalence of the old and new verdict, and every populated `SAME_PASS` field (2967–88). The two projected receipts may differ only in `modelDisplayName`, `overrideHistory` and `reasonDetails`. No pair that fails that product predicate with `RESTORED` supplied gets this exception. The checker infers restoration from the interval and supplies that sentinel itself. It has no independent evidence of the actual sent marker in `queue_of` (1512–28). Sorting is covered by `restored_passes.releases` (89–91), as K114 illustrates.

**K104 is in.** At 563–76 the unanswered delivery must occur exactly twice with equal full digests of the projected bodies, both for the second photo's NG. The result includes the delivery, both verdicts, revisions and 16 hex digits of each digest, and counts distinct numbers separately. It counts unanswered numbers, not individual missing replies. The guard also exercises a silent OK.

**K105 is in.** At 620–22 a new-release decision with a missing or non-integer revision draws an objection and is skipped before it can become a winner. The model guard checks an empty winner for a first unnumbered notice and retains the previous winner where there is one.

### Result pages and interruption checks

The result-page merge (`d57a4bb296`, 35 insertions and three deletions) widens what can be omitted. Lines 2798–2800 require `ordinaryThreshold` to be absent from the results policy where a pass line is missing. Lines 2824–32 factor out the same policy calculation. At 3297–3316 and 3406–10 a supplied `settingsForecast` must have the four named keys, a quoted lowercase 64-hex revision, threshold 0.6, recounted validation figures and the policy's test counts. `unnamed` (3472–89) enforces presence for the warnings only. K113 shows that both locations of the threshold can now be absent. The routing forecast can now add a settings revision of that shape and any listed evaluation ID, without demonstrating newest or the actual settings version. With no published list the ID can be null or a 32-character value matching `digits(32)`. The six-cell and receipt checks themselves did not change.

The script in `37b66aa933` (code `b1412975b8`) bounds its polling, with two qualifications. Lines 337–40 take the journal cutoff immediately before restart. The elapsed timer in `recovery` (67–92) starts **after** the restart command returns. Once the command is found the loop still observes at least four seconds. Otherwise it breaks at 30 elapsed seconds, measured after each probe. A probe may finish beyond that point. Curl has a two-second limit and neither the service command nor journal read has a script timeout. Registration (162–73) allows 15 iterations, breaking on status 218 or a health answer, then reads the status again. These are not hard wall-clock deadlines.

With no matching unit line, the script prints state, an all-journal diagnostic count and the filtered unit tail, then `FAILED <step>: missing recovery command in journal` and sets the failure file. An unrelated journal match cannot rescue it. The old single look would fail a command first printed at five seconds, which now passes intentionally. The earlier 3-second registration look could also miss a later 218. K112 is a different case. An answer first available during the last journal read appears in the final `health` output but never sets `answered`. The old code made another checked health call after printing. A server that stayed up at that point would have failed. The old backup-interruption diagnostic is gone, with `ready` still checking the published version.

The guards in `test_acceptance_guards_2026_12_30.py:418–490` use a simulated clock. They verify second 5, missing at 30 with filtered diagnostics, early command with and without a response by second 3, and registration at 6, 2 or 15 seconds. They do not simulate a transition inside the last journal read or blocking service commands. Section 17.3 is outside this reading.

### Hosted control 52910769936

I read the five supplied RESULT files, 1,248 lines. The control revision is `2d59894d1` (C line 50), the published version `888996cf5f`. The control uses the last green product plus the eighth comparison. It cannot settle the product warning in §16.5, the later result-page changes, the new waits or §17.3. There is no reported failure or skip in these files. The issue count, refusals and deliberate nonzero exits below still matter.

I compared every line with `52876155052` by job, including repeats. For generated names, times and space measurements I compared the kind of value. The seventh reading's field inventories and explanations still apply. The following is an index of what §16 does not enumerate and of the added evidence it describes. Ranges are inclusive, counted from one.

| A 22.04 | A 24.04 | Output in the control |
|---|---|---|
| 1–20 | 1–20 | Published install, status 218 retry, sign-in, backup, role, key and test receipt. Seed 16/16/4, numbers, training, inspection of six, pass, reject, undo, old sheet route absent, reports and sorting. At 12 the board shows the 12 photos in four kinds in a different order from the count keys, as intended by `numbered` and `reordered`. |
| 21–35 | 21–35 | 1,503 GETs, 1,431 OK, 52 missing, 20 invalid. Refusal groups include 46 explanation routes. Twelve arrivals including ten decisions, test and drift. Four decisions marked, six copies, one pass, twelve backup attempts, nothing waiting or failed. |
| 36–52, 229–237 | 36–52, 230–238 | Both updates exit zero. GPU status 200, readiness 404 then 200, projects with issues 0→1 without a named cause. Certificate scope, possible 503 while checking, explicit return, UTC, stopped timer and missing write restriction measurement. |
| 53–161 | 53–162 | Two sets of six maps, two packages differing in instructions and reference program, provenance for six exports, evaluation files unknown or noted with 2→2 misses, unknown forecast and sampled rejects. Admin, backups and pretrained gain 3/2/2 rows. 1,503 GETs, 1,477 OK, 6 missing, 20 invalid, 46 status changes. Six refusal, 11 release, 43 addition and 25 expected groups. Address present, no wait or failure, 13 receipts including a certificate alert. |
| 162–176 | 163–177 | Pass copy moved aside, new training, NG, sheet, original run now five reviews and one NG. The correction warning precedes delivery. Review, pass, then numbered withdrawal. Twelve decisions listed and told. **New 173/174** report twelve photos in two inspections checked against decisions and counts. Report and backup succeed. |
| 177–205 | 178–206 | Exit 3 for loss preview, then accepted return exits zero. Lost NG, six decisions, model, sheet, report, changed jobs, designation and excluded records. Published revision running. |
| 206–228 | 207–229 | Packages match, admin and backup rows +3/+3. Published statuses, twelve differing bodies for session, acceleration, storage and backup fields. Listener 21 with 18 decisions. One pass again, no pass copy. |
| 238–344, 345–451 | 239–346, 347–454 | Each restore matches six. Export, package, forecast and pretrained diagnostics recur. Compare GET totals and release and addition groups recur, with 27 expected groups including webhook settings and installation directory. Address absent, one waiting, no failure. Both listeners show 22, now two certificate alerts. |
| 452–455 | 455–458 | Re-registration sees one test and **one** certificate alert on 22.04, one test and **two** alerts on 24.04. Both removal backups now have **three** attempts and empty queues. Previously both hook logs had two arrivals and the 22.04 backup had two attempts. |
| 456–489 | 459–492 | Removal snapshot 1,643 GETs, 1,565 OK, five 409, eighteen 403, forty-six 422 and nine 404 including the discarded report and downloads. Listener 25, four certificate alerts, seven runs and five decisions. One alert on 22.04 lies outside the registration summary. Service units, environments, rollback code and built assets removed. Data, configuration and checkout retained. |
| 490–531 | 493–534 | Reinstalled, two matching packages, same statuses as removal. The 28 differing bodies cover session, clocks, space, drift, operation day, acceleration, sheet preview, copy status, retention and readiness. Empty queue, address present, listener 25. |
| 532–536 | 535–539 | Eight listed and told. **New 533/536** describe the lost reply and retry. **Changed 534/537** now distinguish four numbers from five receipts for two inspected and one unanswered. **New 535/538** check two photos in one inspection. Cleanup inactive. |

The unanswered delivery on 22.04 was `1830342881331`, both NG at revision `1798902112883` with digest prefix `95a020f2aea54f9f`. On 24.04 it was `1830342964307`, both NG at `1798902154420` with `ae8703d8a36c497a`. Both traces fit the two initial notices, pass, reject and its retry. The output gives the two digest prefixes, not raw bodies. The earlier logs did not establish this pairing.

Three recurring details deserve separate identification. Only 24.04 A at 64, 248, 356 shows one train→validation and one reverse proposal for an untrained anomaly project. It has 503 differing bodies instead of 502 on each comparison. The exception at 3922–31 explains acceptance but the log does not give the cause. At 340/447 and 342/450 respectively the disconnected restores show 0→1 waiting. An unattempted alert fits the rule and the later certificate traffic. Its waiting ID and type are absent. Write restriction is unknown at 67/68 on the inherited service. After registration it is applied on 22.04 at 250, 357, 494 and unrestricted on 24.04 at 252, 360, 497. The recorded program mount is writable only in the latter case after registration. Data stays writable on both.

**B, 22.04.** Lines 1–7 repeat startup and the eight-photo case. Lines 8–10 block publication with exit 1, 34 licence flags and no customer archive. Lines 11–21 qualify an unpacked copy with loopback only, install and update offline with null revision, sign in and retain eight verdicts. Lines 22–27 restore the published revision, verify the model and verdicts and clean up. Green does not authorize publication.

**C, both systems.** Line 1 reports prerequisites exit 1 without the reason. Lines 2–17 repeat startup, 218 retry, numbered labels and the five-project, six-row baseline. Lines 18–27 refuse local changes and low space before stopping. Lines 28–36 fill the volume and show error 28, backup failure and restart. Lines 37–44, 45–53 and 54–62 deliberately interrupt backup, installation and migration with exit −9. Tails include unrecorded copies, a test-client import, build advice and certificate scope. Lines 42, 51 and 60 show offline then published recovery and matching records. Lines 63–73 show an occupied port, incomplete automatic return, a return command, the old revision and matching decisions, model and CSV before cleanup. These files predate the new journal timing line. B and C have no receiver.

### Verification and scope

I fast-forwarded to `2ab0b5103d` and committed only the review tests at `1a0dd954f6` before the full run. The report is a separate change. No product or acceptance file changed. All four pytest invocations used `mvr` on the development server. There were zero skips.

| Run | Passed | Failed | Strict expected failures |
|---|---:|---:|---:|
| First twelve probes and controls with stdout | 6 | 0 | 6 |
| Expanded probes without mv_free_apps | 8 | 1 | 7 |
| Corrected probes without mv_free_apps, stdout enabled | 9 | 0 | 7 |
| Four complete files at the test commit | 1,105 | 0 | 10 |

The sole failed development node was `backend/tests/test_crosscheck_life_2026_12_30.py::test_eighth_sorting_repeat`. My first sample lacked `sorting=True`. The notice projection therefore translated the category to review. I supplied the sorting mode and model classification, then repeated with the plugin still disabled. The final complete run with the normal plugin confirms the same result.

The four files were `test_crosscheck_life_2026_12_30.py`, `test_acceptance_guards_2026_12_30.py`, `test_preview_comparison_2026_12_30.py` (imports the review fixture) and `test_journey_notices_2026_12_30.py`. The ten strict marks are K98–100 and K107–113. I did not repeat the author's rule-disable experiments, run the whole backend suite, hosted jobs, any actual life route, install, removal, real receiver, web, screen, lint or format checks. I read the supplied hosted RESULT files, without access to raw hosted receipts or queues. All pytest and simulated shell processes exited. No detached jobs were started. The final checkout and scratch process inventory showed only the inventory shell itself, which exited. `mvr --drop` removed both directories.

## Reading of R808

**Do not sign R808 at `59b23070a4`.** The new four-sign path preserves decisions made before the switch. The command given for an older unfinished attempt can still remove a new human rejection from live data without listing it, while the receiver continues to hold the rejection (K115). A separate interruption during a return written by the repaired code admits a service start and then moves the newer record out of live data without asking again (K116). Even direct use of the new shell can apply consent for one rejection to a second, unlisted rejection on an old record (K117). All three findings are major. In all three the rejection is recoverable from the folder set aside. The loss is from the operating ledger.

### K115 (major) — the printed command uses the older comparison

I installed `f51ce9ef74` in a scratch clone. Its Python service predates the guard against starting in `switching`. Its `deploy/run` shell already refuses that phase. The fixture controller launches `backend.team_server` directly, so this first trace is specific to that entry point. I used the `2ab0b5103d` upgrade script and target, both before `672c48fb63`. The Git wrapper intercepted the first `checkout --detach`, signalled only its parent PID and saved the number. The test required that PID to equal the upgrade process it had launched and verified exit −9, the old HEAD, `switching`, absence of `installing` and the saved Python module's identity. No product or checked-out source was edited.

This is a real team service, synthetic anomaly model, six synthetic inspection rows and the real backup, comparison and return programs. The interpreter, process controller and package-tool probes use the installation test conventions. The notice transport's final HTTP hop was replaced for the test by a connection to the test's own local listener on the development server. The service prepared the body and delivery header. The recipient passed them to `customer_api.receiver`. There was no external delivery. I restarted the earlier service, used its decision API to reject a photo at review and verified the human NG and the receipt before the second upgrade.

Here is the administrator output from the first runs. Scratch paths, generated backup names, checksums, timestamps, synthetic image name and confirmation digest are abbreviated. The captured streams are stdout followed by stderr. The first command also emitted a repeated-module warning for the retention check and a test-client deprecation warning. The second repeated the retention warning.

```text
first upgrade, exit −9
새 버전을 설치할 구성: 학습 장치 cpu · 선택 구성 없음
검사 사본 · 이 버전부터 서버가 직접 기록한 사본만 보관 기한에 따라 지웁니다. 기록이 없는 이전 사본은 자동으로 지우지 않으므로 직접 지우십시오.
  등록한 출력 폴더가 없습니다.
대조할 사진 · 합성 이상 · 최근 판정한 사진 6장(당시 판정이 불합격·재검인 사진 6장)
Stopping team service to upgrade f51ce9ef74… to 2ab0b5103d….
백업 완료 · <archive> · 크기 69 KiB · 프로젝트 1개 · 사진 0장 · 모델 1개 · 판정 6건 · 소요 8초
SHA-256 · <digest> · 이 값을 백업 파일과 다른 곳에 적어 두고 복원할 때 deploy/restore의 두 번째 값으로 지정하십시오.
Verified pre-upgrade backup: SCRATCH/data/backups/<archive>
이전 버전의 답 기록 · 합성 이상 · 사진 6장
이전 코드와 데이터의 사본을 두었습니다. 여기서부터 실패하면 자동으로 되돌립니다.
업그레이드 뒤 달라지는 점: 이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다. 자동 합격을 사용하던 프로젝트에서는 사람이 확인할 사진이 늘어납니다.

after restart 재검 -> 불합격
second upgrade with 59b23070a4, exit 1
새 버전을 설치할 구성: 학습 장치 cpu · 선택 구성 없음
검사 사본 · 이 버전부터 서버가 직접 기록한 사본만 보관 기한에 따라 지웁니다. 기록이 없는 이전 사본은 자동으로 지우지 않으므로 직접 지우십시오.
  등록한 출력 폴더가 없습니다.
업그레이드 뒤 달라지는 점: 이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다. 자동 합격을 사용하던 프로젝트에서는 사람이 확인할 사진이 늘어납니다.
끝나지 않은 업그레이드가 있습니다. 먼저 이전 버전으로 되돌리십시오.
  MV_DATA=SCRATCH/data SCRATCH/checkout/.team-previous/tools/upgrade --return SCRATCH/checkout SCRATCH/control

printed command, exit 0
이전 커밋 f51ce9ef74f8 · 판정 기록 6건 확인
새 버전에서 기록한 데이터는 SCRATCH/data.after-upgrade-<time>에 남겨 두었습니다. 대조를 마친 뒤 지우십시오.
이전 버전으로 되돌리고 서비스를 시작했습니다: f51ce9ef74…

direct 59b23070a4 --return, exit 3
되돌리면 사람이 불합격으로 판정한 기록 1건이 사라집니다. 이전 데이터에는 같은 부품이 합격으로 남아 있을 수 있으므로 라인 입력을 열기 전에 다시 불합격으로 판정하십시오.
- 합성 이상 · <photo> · <time> · 당시 판정 불합격
되돌리면 다음 기록이 이전 버전의 데이터에 없습니다.
- 기존 판정에 사람이 남긴 확인 1건
- 놓침으로 확인한 불량 1건
  놓침과 보류의 기록이 빠지면 자동 합격의 근거가 실제보다 좋게 계산됩니다. 되돌린 뒤 같은 놓침을 다시 기록하고, 보류했던 모델은 자동 합격을 다시 멈추십시오.
  감사 기록과 도우미 대화의 변경은 세지 않았습니다. 이 변경도 이전 버전에는 없습니다.
전체 목록: SCRATCH/data/backups/upgrades/records/<time>.json
목록을 확인하고 되돌리기로 정했으면 다음 명령을 실행하십시오. 그 사이 기록이 늘면 다시 묻습니다.
  MV_DATA=SCRATCH/data SCRATCH/today --return --accept-loss <digest> SCRATCH/checkout SCRATCH/control
```

The printed command ran verbatim with `MV_DATA` removed from the invoking environment. It showed no list. The live page lost the human decision, the ledger reverted to 재검 and the model receiver held 불합격. The total stayed at six. I used an independent installation for the first control and repeated the direct preview on the very same record before executing the printed command. Immediately after preview the return record was unchanged, the human rejection remained live and the receiver held 불합격. I did not consent to the loss in this case.

Both shells copy and run the **kept** `2ab0b5103d` Python (`deploy/upgrade:440–452`, old shell 402–411). The old shell only previews `opened`. Its Python calls `losses(..., started=False)` in `switching` and sets `asked=[]`. The new shell explicitly previews `switching` at 473–80. The old Python's separate `losses` action defaults to `started=True`. This explains why the control lists the rejection. It does not demonstrate a fresh post-stop digest check by that older Python. Its `put_back` still exempts `switching`.

`switched` and `judging` are shell variables. The persisted phases are `switching` and `starting` respectively, apart from the short interval before the latter is written. For either unfinished record `room` points to the kept command when reached. In `switching`, earlier code may have restarted and recorded work as above. In `starting`, the new process may already have answered requests before confirmation. The old shell has no upfront preview there, but the old Python compares and returns 3 for new decision rows. The shell prints the list and tries the new service again. An `opened` record permits a later upgrade and receives a manual preview. The second upgrade refuses unfinished records before its stop and does not launch the older return automatically. Its administrator-facing command is the problem.

`672c48fb63` first records `installing=False` in `keep` and `True` immediately before installation. The old and new `mark` functions merge fields into the existing dictionary. Later writes update that dictionary and preserve the key. `--from-backup` refuses an existing verified copy and writes a separate `opened`, `install=True` record without `installing` (`return_from_backup.py:199–202,233–38`). This is a new record, never evidence of an unswitched installation.

**Control with the installed launcher.** The final test uses installed `d7cd1b7ff6`, immediately before `f0c04e2278` added the shell guard. I ran that revision's unmodified `deploy/run` at every start. The test controller replaces the service manager. The interpreter shim routes just the serving process through the local transport fixture. The first upgrade remained `2ab0b5103d`. The second tool was from the test commit `459c0ec535`, identical to `59b23070a4` in the product and deployment files. The shell shim verified the exact upgrade PID **before** signalling it. On the same record, the current preview returned 3 and the printed recovery command then returned 0. The three observations matched the first installation. This reproduces the fault even with the installed startup script in the path.

Here are the differing lines from that trace, in the same notation. The certificate warning appeared twice on the first upgrade and once on the second. The preview reported that it could not check the missed defect on this older release, in place of the missed-defect count and advice above. The human rejection was still listed.

```text
Stopping team service to upgrade d7cd1b7ff6… to 2ab0b5103d….
백업 완료 · <archive> · 크기 44 KiB · 프로젝트 1개 · 사진 0장 · 모델 1개 · 판정 6건 · 소요 6초
업그레이드 시 자체 서명 인증서 교체 예정 | 이전 판이 만든 인증서는 다른 사이트의 인증서에도 서명할 수 있습니다. 새 인증서로 바뀌면 이 서버에 접속하는 PC와 라인 PC마다 새 인증서를 신뢰하도록 설치하고 이전 인증서를 제거해야 합니다. 라인 PC는 새 인증서를 받을 때까지 서버에 연결하지 못해 부품을 재검으로 보냅니다.
다음 항목은 비교하지 못했습니다. 바뀐 내용이 있는지 화면에서 확인하십시오.
- 비교하지 못함: 놓침으로 확인한 불량 · 합성 이상 (사람의 의견을 읽지 못함)
이전 커밋 d7cd1b7ff620 · 판정 기록 6건 확인
이전 버전으로 되돌리고 서비스를 시작했습니다: d7cd1b7ff6…
list False live 재검 human None receiver 불합격 aside ['불합격']
```

### K116 (major) — a return can resume past a decision it never compared

I interrupted the first `put_back` with an exception at entry to `_mark`, after an ordinary `opened` return with no differences had published `returning`. Two different Git commits, the account store, ledger, record, seals, startup check, folder exchange and subsequent Git checkout are real. The decision is a synthetic ledger insertion, as in the author's verdict tests. The test suppresses machine-wide sync and uses the admission function directly. It does not simulate a power cut or start another HTTP service.

1. The installed revision is still the newer one. `verify` accepts `returning`, the marker is absent and `require_prepared(starting=True, remember=True)` allows the service to start.
2. I added a rejection. A separate `losses` call identified its ID as a new verdict. That call is an observation by the test. The retry does not make it.
3. `ready` returns immediately. `put_back` at 2235–65 skips the entire `first` block. There is no list, loss acceptance, exit 3 or new note. The old commit returns and the rejection exists only in the aside ledger. The test prints `returning, no marker, start allowed`, `new rejection in live ledger and visible to a fresh comparison` and `resumed without consent, rejection only in aside`.

**Size of the gap.** On the development server via `mvr`, one foreground measurement outside the pytest queue, 12 repetitions with synthetic six-verdict metadata, 11 tool digests and a separate scratch installation. One-minute load went from 33.16 to 32.99. I timestamped completion of each real `os.replace` with `perf_counter_ns` while calling `write_record` then `_mark`. From publication of `return.json` to publication of the marker the range was **71.70–101.67 ms**, median **74.85 ms**. From the final seal rename to the marker it was **35.34–62.13 ms**, median **36.43 ms**. The first interval matters because the preceding seal already accepts the new record. These measure visibility, including intervening writes and flushes. They give no probability of an interruption. Once interrupted the service can run indefinitely before a retry.

### K117 (major) — the new preview can authorize an unlisted rejection

This is a second route through an older `switching` record. On a separate `d7cd1b7ff6` installation I used the current shell directly. Its preview returned 3 and said “그 사이 기록이 늘면 다시 묻습니다.” I saved the command and read the JSON list. I then rejected a different photo through the earlier service, verified the new NG and receipt, and checked that only the first decision ID appeared among the listed decision changes. I ran the exact approval command for that first list. There was no second preview, question or refusal.

```text
after restart 재검 -> 불합격
second rejection outside the consent list
changed 0 이전 커밋 d7cd1b7ff620 · 판정 기록 6건 확인
새 버전에서 기록한 데이터는 SCRATCH/data.after-upgrade-<time>에 남겨 두었습니다. 대조를 마친 뒤 지우십시오.
이전 버전으로 되돌리고 서비스를 시작했습니다: d7cd1b7ff6…
list False live 재검 human None receiver 불합격 aside ['불합격']
```

The observations on the last line concern the **second** photo. A person agreed to lose only the first rejection. Even if `room` names the new shell, that shell skips the preview with `--accept-loss` and the kept Python ignores the digest in `switching`. The same omission applies to a decision arriving after an empty preview and before the stop. I exercised the nonempty preview. This does not require a second interruption.

### Which way the tool goes

`never_switched` (454–66) requires `switching`, literal `installing=False`, earlier HEAD and empty `git status --porcelain --untracked-files=normal`. An absent key or Git error fails the test. All four signs can coexist with newer **data**, including rejection of a photo already in the copy. They imply that the managed upgrade has not yet run the installer. They cannot attest to arbitrary external changes to ignored runtimes. I found no managed sequence ending only the record while leaving the later installation in place.

- The backup, any service timezone prompt and the capture precede `keep`. Between a completed `keep` and `checkout` there are only a message and the shell phase assignment. The service environment update, data migration, address inspection and new comparison follow `installing=True`. There is no intervening backup or migration.
- Manual checkout of the old commit after installation cannot remove `True`. Even a stop just after writing `True` and before invoking the installer takes the full path. New HEAD alone, a tracked change or an untracked file also suffices. A clean manual checkout of the earlier commit before `True` is safe because no installer ran.
- A second upgrade with an unfinished record refuses in `room` if it reaches it. A later `keep` itself will not clear a verified unfinished record. An older record with no flag goes to the full path, with the generation caveat in K115. A first attempt that already reached `opened` can be superseded.
- `end_unswitched` (476–508) reads a net count for the message. Changing an existing verdict need not change the count. It removes the record first, then the entire `.before-upgrade` and `.team-previous` trees, including tools, runtime copies and seal. It creates no aside or new return notes. Existing `.upgrade-returns`, backups, reports and Git exclusions survive. A live earlier process stays up. A stopped one is started and checked by `previous_runs`. After interruption of cleanup, an unrecorded remnant is discarded before a new copy is made. The three verdict cases repeat an upgrade and check the newer entries. A leftover Git lock still needs the stated manual cleanup.

### Who can exchange the data

The production entry is `upgrade_return.py put-back` (2516) through `deploy/upgrade` (240–86). The shell stops the service, then the Python code takes the data lock. I found two calls to that function in the shell.

| Caller | What happens before a first exchange with repaired tools |
|---|---|
| Manual `--return`, line 483 | For `opened` and `switching`, preview while running unless consent was supplied. Any listed difference yields a list, digest command and exit 3. `--from-backup` prepares an independent copy and exits 3 with a separate command. A subsequent actual return rechecks under lock. For `starting` there is no upfront preview. Non-informational changes still block under lock and the shell shows the list and tries the newer service again. |
| `finish` after `switched` or `judging`, line 350 | Unattended. The unswitched shortcut exchanges nothing. In `switching` a recorded difference blocks. In `starting` non-informational differences block, including changed permissions. In the latter case the shell marks the upgrade opened and tries to restart the new service. |
| Resume of either | No fresh list in `returning`. Safe only when no new work can have entered the data to be replaced. See K116. |

The `losses` rows are compared as a whole to the supplied digest if `_asked` is nonempty. For unattended `switching`, only recorded or `KINDS` rows without `told` hold the return. Differences solely in settings can result from migration. A damaged kept ledger also exempts its apparent new verdict and miss rows in that branch. `_more_verdicts` can establish a count increase, not a change at equal count. The damaged ledger is named and the aside retained. This exception is specific to unattended recovery while the upgrade is still in progress. A later first exchange by manual command does not receive it.

For the failed installer with a new verdict the Python tool returns 3. The outer shell preserves the original exit 7. The installed checkout is still the target, possibly incomplete, and **neither service is running**. `records_first` says “되돌리지 않았습니다. 새 버전은 시작하지 않았으나 되돌리기용 사본을 만든 뒤에 남은 기록이 있습니다. 담당자가 아래 목록을 보고 정하십시오.” It gives counts, the full list location and a command with `--return --accept-loss` and the digest. It ends “지금 실행 중인 버전이 없으므로 라인은 모든 부품을 재검으로 보내십시오.” The command suffices after review if the records have not changed. The author's test executes it and checks the earlier version. Stale consent in repaired `switching` gives a fresh list and the same service warning. I found no silent service outage in this stop.

### Interruption points

Here “can start” assumes the process has gone away, the data lock is free, the release is otherwise runnable, and someone or the service manager tries to start it. `switching` alone blocks a start in the new `deploy/prepared.py:199–216`. The earlier Python service in the reproduction does not know that guard. Its launcher must also permit starting. The versions examined respect the restore marker. `write_record` at 123–35 first publishes a seal valid for either record, atomically replaces the record and only then narrows the seal. Until the replacement the preceding row applies. A partially copied folder with no verified record is not a return instruction.

| Last publication and next action | Start permitted and version | Can record? | What a retry does |
|---|---|---|---|
| Precheck, stop, backup and capture, before a new return record | Earlier version, once the lock is free | Yes | No new copy to exchange. A later upgrade takes a new backup and copy. An older opened copy, if still present, retains its own checks. |
| `keep` has written links, tools or first seal only | Earlier version | Yes | No matching new record. A fresh keep removes incomplete folders. No exchange. |
| `switching`, `installing=false`, before checkout | Earlier if it predates the guard, otherwise blocked | Yes on that earlier release | If clean, end without exchange. No list needed. With a pre-repair record the flag is absent and K115 or K117 applies instead. |
| Checkout in progress, before new HEAD | Earlier or mixed files may run if their start code permits it | Possible | A dirty tree fails the four signs. Lock blocks the full return. After clearing it, a manual return checks losses and unattended rollback stops on new records. |
| Checkout complete, before the `installing` write | New guarded release blocked. Manual checkout of old files can restore an older start path. | Only on a runnable earlier version | Different HEAD means full comparison. Clean earlier HEAD and false flag allow ending only the record. Installer has not run. |
| `installing=true`, before install, through environment update, migration and comparison | New guarded release blocked. Earlier code manually checked out may start. | Possible on earlier code | True survives a manual checkout. Full comparison even if the installer did no work. |
| Shell `judging` before writing `starting` | Still `switching`, same guard | As above | Same full comparison. |
| `starting` before start, while confirming and before `opened` | New version | Yes | `put_back` compares before exchange. A new decision yields rc 3, list and new-version restart. Merely informational rows do not hold this phase. |
| `opened` or independent backup preparation complete | Installed version | Yes | Manual preview and fresh post-stop comparison. A new upgrade can supersede the copy only after its own backup. |
| Loss preview, approval, stop, comparison, repairs, notes or two-version seal before publishing `returning` | As for the preceding record | If that release can run | Retry recomputes losses and verifies consent in the repaired Python. Notes alone never authorize an exchange. The older module in K117 lacks this recheck. |
| `returning` visible before marker rename, including the final seal and temporary marker | Installed release, even with the present guard | Yes | **K116**. No fresh comparison. A new rejection goes to the aside folder. |
| `.team-restore-incomplete` visible, including pending copy moves and their updated record | Blocked | No | Only a matching sealed return can resume. No fresh verdict can be recorded. |
| Finish cut checkout, restore earlier code and branch, exchange runtimes and web assets | Blocked across both versions by the marker | No | Repeat under the marker. No decision is admitted during the code change. |
| Create aside directory, publish `asideMade`, exchange data by entry, restore notices, verify counts | Blocked until marker removal | No | Resume skips entries already moved. The marker spans the exchange and count check. |
| Marker removed, before start or before `forget` | Earlier version | Yes | No fresh comparison, but the kept `projects` entry has already moved. `_exchange` skips its absent source. The backup requires this project store (`team_restore.inventory`). This retry cannot reapply the old project ledger. |
| `forget` removes the record and then the folders | Earlier version | Yes | Old exchange cannot be replayed. The next copy is made from live data. |
| Unswitched cleanup before deleting the record | Earlier version if its startup guard allows | Yes if running | May repeat cleanup. No live exchange. |
| Unswitched cleanup after record removal, before folder removal or restart | Earlier version | Yes | No return instruction left. A later keep clears incomplete folders. Nothing overwrites the ledger. |

The evidence for ordinary rows is the write order in `deploy/upgrade:573–641`, `backend/upgrade_return.py:421–508,2223–2359`, the admission checks and the per-entry exchange at 1977–88. A trap that is actually running holds the upgrade lock, and the Python exchange also holds the server's directory lock. When all holders exit, both locks are released. A saved `returning` phase and the marker have different meanings until both exist.

### A checkout interrupted inside Git

I ran one real scratch experiment via `mvr` on the development server, starting one-minute load 29.60. In a shared scratch clone I kept an earlier commit containing `a`. The later commit changes `a` and adds 10,000 small files under `added/`. I launched a single-worker `git checkout --detach`, observed the 501st added path and sent SIGKILL only to my checkout process, PID 3280008. I waited for exit −9.

HEAD and the on-disk index were still old (empty cached diff). File `a` already had the new content, 525 new files were present, and `.git/index.lock` existed. The two porcelain entries were an unstaged change to `a` and `?? added/`. The author's fixture modifies `deploy/install` and adds an untracked `deploy/added`. Its two kinds of dirt and old HEAD/index match. It omits the lock, which the separate lock test supplies on an opened installation. A cut during checkout can expose other intermediate states too.

`never_switched` was false. `ready` said “중단된 git의 잠금 파일이 있어 되돌리지 않았습니다. 아무것도 바꾸지 않았습니다. 다른 git 작업이 없는지 확인하고 이 파일을 지운 뒤 같은 명령을 다시 실행하십시오” and named the lock. Only after reaping my Git process did I remove my scratch lock. I repeated `ready` and ran `put_back`. The earlier HEAD was back, status empty, `added/` absent. `_through_the_cut_checkout` attempts the target first so Git owns those extra files when returning to the old tree. The final check covers HEAD and tracked changes. With an entirely clean old tree and only the lock, unswitched cleanup instead finishes and warns about removing the lock before upgrading.

### The disappearing file

Only `room` at 297 passes `running=True`, for the capacity estimate under live data directories. Its two runtime and web walks are strict. The separate top-level stat and device walk are outside the exception. `_scan` at 250–64 accepts any `FileNotFoundError` from directory traversal or a listed file's `lstat` in that one live walk. It has no suffix test. A journal, WAL, shared-memory file, scratch file or whole vanished subtree qualifies. A WAL may contain committed data, and even a ledger or a decision-bearing run file could disappear. The sole consequence here is missing bytes in a preflight estimate. This list supplies neither the backup nor the record comparison. The stopped backup, `keep` and `losses` read independently. A missing permanent file, unresolved journal, missing decision, unreadable ledger or permissions error cannot be excused in those reads by `_scan`. The preflight does not detect a record deleted before any snapshot.

### K118 (list) — what the life proves

The `before-switch` step occurs at a real point in route C. `customer_run.py:47` starts a new session. The one-command PATH shim in `customer_life.sh:311–345,358–408` intercepts `checkout --detach` before the real Git writes a file. It signals that group. The harness requires 247 (−9), the hook's marker, old HEAD, and a return record. It restarts the earlier service, checks readiness, and calls `meanwhile`. The next upgrade must fail with the explanation and command substring. The test then executes the known kept tool path, checks success and wording, unchanged service PID, removal of both saved folders, absence of a backup-directory aside, readiness, the two site settings and `api records`. It does not parse the whole printed command or enumerate all three possible aside locations.

`customer_api.py:4307–29` compares the initial snapshot, selects the last undecided photo, checks that a decision POST answers NG and saves a new snapshot. The subsequent check binds sorted project names and IDs, the active model ID, every field of every listed photo of one run, and the SHA-256 of that run's CSV. **If NG appears on the page, losing it on return fails this comparison.** The saved snapshot is not itself required to contain NG. No independent decision ledger or receiver is consulted. In the strict case the POST answers NG but both reads still show review. It prints “a verdict recorded between the cut upgrade and its return” and “projects=1 rows=1 model, decisions and CSV match” with no objection.

`9cf7cf5157` is the report. Its literal parent `0fb9ec0539` already has the code and the step. There is no reason to expect that parent to fail this step. The code parent `672c48fb63^` is `2ab0b5103d`. It lacks the step. Applying just the new check to that earlier behavior would fail at least the required explanation on the second upgrade and the return, and the PID check. K115 shows the older command exchanging the data. This is a source comparison, not a hosted replay.

### Manual and changes to existing tests

- **K119 (medium).** `docs/deploy.md:716,736` gives useful directions for the clean four-sign case and the stop with new records. It promises a stop for changed permissions or verdict settings before confirmation without distinguishing unattended `switching`, where a settings-only change is reported and allowed. The unconditional advice to run the printed command also needs qualification for older records and interrupted returns (K115–117).
- **K120 (list).** A retry of the upgrade with checkout debris may stop at `deploy/upgrade:491` with “The installation checkout has local changes.” before `room` can give the recovery command. The explicit return still checks the lock.
- **K121 (list).** `test_upgrade_settings_2026_12_22.py:216` excludes any file starting with either store name. This covers SQLite companions but also hides unrelated suffixes. `test_return_copies_2026_12_24.py:479` permits any number of opinion checks, including zero, so it cannot establish that opinions were actually checked. It still excludes other requests and asserts the copy stayed in place.

The other copies change at 468 properly selects unattended rollback for the damaged-copy case. It no longer exercises the default manual mode there. The exact assertions about displaced passes remain. `test_upgrade_return_2026_12_22.py:442` retains the count and exact terminal suffix and path, now with the more accurate “되돌리기 전의 데이터”. I read that file's change only.

### Verification and scope of this reading

I fast-forwarded to `59b23070a4`, committed the initial cases as `bce44ef90e` and the installed launcher and second rejection as `459c0ec535`. Only the reader's test file and this report changed. No repair was made. All four pytest invocations ran through `mvr` on the development server. The loads below are the starting one-minute averages. No run started above 40. All had zero skips.

| Run | Load | Passed | Failed | Strict expected failures |
|---|---:|---:|---:|---:|
| Initial printed-command and direct-control probes (183 deselected) | 32.02 | 0 | 1 | 1 |
| Direct control with `-p no:mv_free_apps` | 35.27 | 1 | 0 | 0 |
| Four complete files at `bce44ef90e` | 33.86 | 270 | 0 | 13 |
| Complete reader file at `459c0ec535` with the standard launcher | 29.62 | 173 | 0 | 14 |

The sole failed node was `backend/tests/test_crosscheck_life_2026_12_30.py::test_r808_earlier_copy[current]`. I had marked both commands as gaps. The current shell did preview the loss and so produced a strict XPASS. I made that a positive control, identified the list by “전체 목록” and the consent command, and corrected the diagnostic lookup for the sibling aside directory. The control passed with the plugin off and then on. In the final file it runs within both command cases. The `[changed]` case continues by recording the second rejection. The snapshot case originally had the provisional number K117. Its final number is K118.

I ran `test_return_before_switch_2026_12_31.py`, `test_return_copies_2026_12_24.py` and `test_upgrade_settings_2026_12_22.py` once each, and `test_crosscheck_life_2026_12_30.py` twice in full plus the two probes above. The 21 cases of the first file all passed. The final 14 strict marks cover the previous K98–100 and K107–113 plus these four nodes under `backend/tests/test_crosscheck_life_2026_12_30.py`.

| Node | Finding |
|---|---|
| `test_r808_earlier_copy[printed]` | K115 |
| `test_r808_return_record_before_startup_marker` | K116 |
| `test_r808_earlier_copy[changed]` | K117 |
| `test_r808_meanwhile_rechecks_the_record` | K118 |

I ran the separate interrupted checkout once and the 12-pair measurement once. All synthetic installations were confined to scratch folders. The test controllers stopped their own service PIDs, listeners closed and their threads joined. The killed upgrade and Git processes were reaped. Pytest, measurement and scratch commands exited. The final process inventory for the checkout and its temporary directory showed only the inventory shell, which exited. No detached work remains. `mvr --drop` removed both server directories.

I did not run `test_upgrade_return_2026_12_22.py`, the broader related files assigned to the coordinator, the whole backend suite, hosted jobs, the full life routes, actual system service registration, an actual power cut, any page, web, lint or formatting checks, or the ninth comparison round.

## Ninth reading, first part

I read the four changes joined at `97547f5b11` on the joint tree `c3a5ef77c8`. The six new test functions are from `da570273a2` and `037af528be`. None of these reader changes modifies the product.

**R808 remains unsigned for the full return path.** The four original cases now pass, and I found no way for a direct upgrade from the published version to create the legacy record in K124. With an intermediate writer the command supplied by today's tool can still remove a human rejection from live operation without first listing it. The fact that the administrator can recover it from a separate ledger limits the loss, but does not preserve the operating decision.

### What the earlier cases now prove

The author removed the two parameter marks in `2941c611f1`, the startup case's mark in `826c28ee05` and the snapshot case's mark in `23129b2850`. No other lines in those four cases changed.

| Finding | Ruling on the original case |
|---|---|
| K115 | Closed for the sealed `switching` record. `test_r808_earlier_copy[printed]` runs the command from the second upgrade. It asks before exchange and the human NG stays live. The installed service is `d7cd1b7ff6` and the **writer** is `2ab0b5103d`. |
| K116 | Closed for today's writer. `test_r808_return_record_before_startup_marker` cuts at entry to `_mark`. The startup guard now refuses even without the marker. The case can pass there without testing a retry. The author's separate tests insert a new decision before the marker, after it and between moves, and require fresh consent. See K124 for older writers. |
| K117 | Closed for the same `switching` record. `test_r808_earlier_copy[changed]` checks the first list, records a second NG outside it, then uses the original approval. The new comparison stops the exchange and asks again. The reader checks the prompt and surviving NG, without matching every ID in the replacement list. |
| K118 | Closed. `test_r808_meanwhile_rechecks_the_record` still catches two stale reads after a successful POST. `decide_meanwhile` now checks the same photo's decision and CSV verdict before saving the snapshot. The three new controls isolate each read. |
| K119 | Open in part. The manual distinguishes an automatic return before startup with settings changes only from a person's return. Its promise that every resume lists new records, and its assumption that the printed command uses today's tool, still fail in K124. |
| K120 | Closed. A dirty checkout with an unfinished phase gets a Korean explanation and return command before `room`. Unrelated local changes get separate instructions. This fixes the missing direction. Which tool is named still depends on K124. |
| K121 | Closed. The file comparison excludes only the two store names and their exact `-wal`, `-shm` and `-journal` companions. The opinion test now requires a nonempty request list and `check` in every request. |

**R817 is closed by inspection.** `scripts/ci/nowhere.py` removes `LD_LIBRARY_PATH` via `ORDINARY` before looking for unexplained conditions. The test passes it to a child when set. The two history-dependent node IDs are listed separately in `scripts/ci/skipped-everywhere.txt`. I did not run the lane inventory.

### The six added cases

All names below start with `test_ninth_` in `backend/tests/test_crosscheck_life_2026_12_30.py`. Each gap is strict and accepts only the test's `Silent` exception.

| Case | Setup and check | Result |
|---|---|---|
| `returning_without_a_recheck` | Interrupt the writer at the temporary marker, restart, reject a photo through the API and show that today's comparison sees it. Run either the printed command or today's shell. Require a list before removing that decision. Check the actual module digest and the aside ledger on loss. | K124, four expected failures |
| `unsealed_next_step` | Stop the first generation before checkout, restart and reject. Check both refusals, unchanged controller calls, HEAD, health and ledger. Look for the kept folder or directions to the manual. | K125, one expected failure |
| `offline_checkout_omits_earlier_tools` | Read the fixture subtree from a Git archive of HEAD. Fail if it includes the nested tools archive. | K126, one expected failure |
| `comparison_client` | Compare the two clients on a synthetic authenticated prediction and designation preview. Check filename, bytes, sign-in and answers. | Plain passes. Gzip is K127, one expected failure. |
| `meanwhile_needs_both_readings` | POST returns NG. Accept NG and 불합격 together, object to a stale page alone and a stale CSV alone. | Three pass |
| `resume_preview_checks_which_service_runs` | Allow an earlier startup check, restart before the marker and reject. Compare the preview with controller calls, health and a signed-in models request. | K128, one expected failure |

### Remaining findings

**K124 (major).** An interrupted return leaves a sealed `returning` record before the startup marker. The `2ab0b5103d` return from `opened` retains `openedAt` and lacks `installing`. A failed install with the `16984d9803` tools instead leaves `installing=true` and no opening time. Neither records `asked` or `finished`. The earlier startup check lets the installed target run. A person rejects a photo and today's `to_accept` finds its ID. Both forms miss `begun_earlier`. The next upgrade exits 1 with a command naming the earlier tool. Following it or invoking today's `deploy/upgrade --return` directly runs the writer's kept `upgrade_return.py put-back` (digest traced). Its `first` block is skipped. It moves the live ledger aside, puts back the kept data and starts the previous version, exit 0. The current shell copies the kept Python files into staging. It skips `programs_of_this_tool`, and `asks_again` cannot find `to_accept` there. No “전체 목록” or `--accept-loss` comes first. The rejection remains in the named sibling `.after-upgrade-…` directory. The success message gives the folder, without identifying the missing rejection. The author's `test_a_finished_upgrade_and_the_word_are_no_earlier_form` explicitly expects the `openedAt` classification on a `returning` record. Both paths should show the new rows and wait for consent before exchange.

In the four K124 parameters below, `printed` runs the exact command from the refused upgrade and `current` invokes today's shell directly. K125 in the test marks refers to the separate unsealed refusal.

All four runs printed this refusal from `room` after the service accepted the new rejection. The blocks quote the relevant output from the second server run. `SCRATCH` replaces only the temporary root. The commit IDs belong to the synthetic installations.

```text
끝나지 않은 업그레이드가 있습니다. 먼저 이전 버전으로 되돌리십시오.
  MV_DATA='SCRATCH/team data' SCRATCH/checkout/.team-previous/tools/upgrade --return SCRATCH/checkout SCRATCH/checkout/deploy/teamctl
```

| Writer | Command | Exit | Rejection after the return |
|---|---|---:|---|
| `2ab0b5103d` | current | 0 | Only in the named aside, no prompt |
| `2ab0b5103d` | printed | 0 | Only in the named aside, no prompt |
| `16984d9803` | current | 0 | Only in the named aside, no prompt |
| `16984d9803` | printed | 0 | Only in the named aside, no prompt |

With `current` and `2ab0b5103d`, the successful return printed four lines.

```text
검사 출력 사본은 관리 → 저장 공간에서 보관 기한을 다시 저장할 때까지 자동으로 지우지 않습니다.
이전 커밋 95fc86b18ed4 · 판정 기록 6건 확인
새 버전에서 기록한 데이터는 SCRATCH/team data.after-upgrade-20261231T193522Z에 남겨 두었습니다. 대조를 마친 뒤 지우십시오.
이전 버전으로 되돌리고 서비스를 시작했습니다: 95fc86b18ed47790304b0a1cd07400f4cbfdac48
```

With `current` and `16984d9803`, the installer had failed before the upgrade could record `opened`. The return used different wording for the folder and omitted the retention instruction.

```text
이전 커밋 ecfc8092f5d4 · 판정 기록 6건 확인
되돌리기 전의 데이터는 SCRATCH/team data.after-upgrade-20261231T193328Z에 남겨 두었습니다. 대조를 마친 뒤 지우십시오.
이전 버전으로 되돌리고 서비스를 시작했습니다: ecfc8092f5d4ff46445b791a8cb8863b40ff0f12
```

For each writer, `printed` gave the same lines as `current` except for the installation's commit and timestamp. “판정 기록 6건 확인” counts the restored rows. It cannot show that a human changed one of them.

**Recovery.** In each case the test locates the same decision ID (inspection and photo number) with `humanVerdict=NG` in the set-aside `projects/*/v2/line-decisions.sqlite`. The earlier version's live ledger has no human NG for that ID. The ID may still exist with its earlier answer. Keep the folder, reconcile the inspection and photo against the site record and any downstream action, then record and check the rejection again through the service before resuming input. This restores the effective decision, without reconstructing its original history. `docs/deploy.md:779–781` says to keep the folder and compare manually because there is no merge tool. It gives no procedure to find and reapply an unlisted ID. I did not attempt that manual recovery.

**Smallest change.** For `phase=returning`, treat missing `asked` (even an empty list counts as present) as the sign of an earlier writer regardless of `openedAt` or `installing`, in Python, the shell and the startup check.

**K125 (medium).** The `d7cd1b7ff6` writer puts its programs under `.before-upgrade/tools` without a seal. The next upgrade and direct return both exit 1. At `room`, verification stops with “되돌리기용 사본의 기록이나 도구가 만들 때와 달라 아무것도 실행하거나 지우지 않았습니다. 누가 바꾸었는지 확인하십시오.” No command is named. The direct shell cannot find `.team-previous/tools`, so no Python return module copies anything. It says “되돌리기용 사본이 없습니다.” and “이전 버전으로 되돌릴 수 있는 업그레이드 전 백업도 없습니다: SCRATCH/team data/backups”. These messages concern what this tool recognizes. The earlier copy still exists. `return_from_backup.available` excludes backups of the installed commit. The earlier installed commit is still up (HTTP 200), no controller action ran, and the human rejection remains live. There is no exchange or aside. Refusing unauthenticated tools is appropriate. Identify the unsealed copy, say which version is running and point to steps for preserving live work and recovering by hand. `docs/deploy.md` describes ordinary backup recovery and the aside folder, but gives no step-by-step procedure for this record.

**Publication boundary for K124 and K125.** The published `888996cf5f` has no `backend/upgrade_return.py` or `--return` mode. **No direct upgrade from that published tree to this one can write either legacy record.** The shell unpacks the target's programs before checkout (`deploy/upgrade:580,665`). Target `keep` seals the record with `installing=false`. The first `put_back` writes `asked` and `finished=false` in the same record that changes the phase to `returning` (`backend/upgrade_return.py:2347–2356`). Even a return prepared from backup starts at `opened` and uses today's `put_back`. The published service can start without looking at the marker, but that cannot turn today's writer into the earlier one. Both legacy cases require use of an unpublished intermediate upgrade tool, even if the earlier checkout began as the published release. The writer can be exported separately. The earlier checkout alone does not identify it. I exercised `2ab0b5103d` and `16984d9803` for K124. Source comparison extends the second result back to `672c48fb63`, whose return differs only in the free-space scan. I did not execute every revision.

**K126 (list).** Only tests refer to the archive by name. `earlier_tools` extracts one revision with the data filter in the test installation's scratch directory. The product never opens the inner archive and gives no message about it. It travels with the installation anyway. No `export-ignore` applies. `deploy/upgrade:133` stages the entire backend, `deploy/offline/build:57` exports the full checkout and `deploy/offline/install:41` copies it into the destination. The executable tools list does not select the archive. Exclude the fixture from release exports if it belongs only in the test tree.

**K127 (medium).** `cb042f51b2` replaced FastAPI's `TestClient` with a synchronous HTTPX client over `ASGITransport` to remove a developer warning. Both callers still use `X-Vision-Token` from the app, the same project routes, retries, upload and redirect handling. `Answers` uses POST prediction and GET designation preview with app errors returned as responses. `compare_readings` uses POST prediction and GET `photos?limit=1` with exceptions propagated. Ordinary answers agree. With a gzip JSON answer the earlier reader returns NG. The new reader decodes in `aread()`, copies the content-encoding header onto those bytes, then raises `DecodingError` on a second decode. It cannot report that verdict difference. Pass through the raw stream or clear encoding and correct the length after decoding. This is a synthetic compatibility case. I found no gzip middleware on the current routes or evidence of a silent pass.

**K128 (medium).** A return cut before the marker with an earlier startup check allows an actual service restart and another rejection. The resume preview reads the rejection, writes a loss list and exits 3 with the approval command. It also says “지금 실행 중인 버전이 없으므로 라인은 모든 부품을 재검으로 보내십시오.” No stop has occurred. Health and the authenticated models route still answer 200. The author's case explicitly expects that sentence. Check service state or state only what is known about the pending return and the need to keep input closed.

### Development server evidence

One `mvr` pytest run at `037af528be`, one-minute load 23.98 at start, seed 2304368541. All six files ran whole, including the history-dependent parameters. The first launcher attempt had no `python` on PATH and collected nothing. The run below used the project's configured backend interpreter.

| File under `backend/tests` | Passed | Strict expected failures | Failed | Skipped |
|---|---:|---:|---:|---:|
| `test_crosscheck_life_2026_12_30.py` | 181 | 18 | 0 | 0 |
| `test_return_before_switch_2026_12_31.py` | 39 | 0 | 0 | 0 |
| `test_return_goes_on_2026_12_31.py` | 20 | 0 | 0 | 0 |
| `test_return_copies_2026_12_24.py` | 51 | 0 | 0 | 0 |
| `test_upgrade_settings_2026_12_22.py` | 25 | 0 | 0 | 0 |
| `test_in_process_client_2026_12_31.py` | 3 | 0 | 0 | 0 |
| **Total** | **319** | **18** | **0** | **0** |

Ten expected failures are K98–100 and K107–113. The six new functions account for four passes and the other eight expected failures.

The second `mvr` run started at load 33.75. It repeated all four K124 parameters and K125 with output visible, plus two deliberate K121 mutations limited to their own tests. The run had 0 passes, 5 strict expected failures, 2 intended failures, 0 skipped. Each mutation hit the tightened assertion. The unmodified counterparts passed above.

- `backend/tests/test_upgrade_settings_2026_12_22.py::test_a_return_on_a_data_folder_that_is_a_mount_point` failed at line 220. In the fixture's temporary release only, making `put_back` create `.context.sqlite3.extra` after `restore_notices.apply` left exactly that extra file on the returned side. The former prefix test would have hidden it.
- `backend/tests/test_return_copies_2026_12_24.py::test_an_unfinished_upgrade_with_a_whole_copy_moves_nothing` failed at line 480. Replacing `_disputed` in memory with a function returning an empty dictionary left the pass in place and `made.asked == []`. The old `all` check would have accepted that.

I did not run `test_upgrade_return_2026_12_22.py` (the cases import its installation fixture), the whole backend suite, a hosted job, full customer journeys, the offline build, a live installation upgrade from the published commit, a physical power cut or any browser tests. The service tests used synthetic data and local controllers. The fixtures stopped their services and closed the listener. Both pytest processes exited. The final inventory of the checkout and temporary tree found only the inventory shell and its filter, which exited. No detached process remained. `mvr --drop` removed both server directories.
