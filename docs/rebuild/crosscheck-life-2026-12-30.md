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
