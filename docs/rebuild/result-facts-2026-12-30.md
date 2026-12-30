# Four numbers of the result page that the server gave wrongly (P2, P3, P4, R730) · 2026-12-30

Findings: `crosscheck-resultpage-2026-12-30.md` (P1 to P4) and R730, found by the page worker. Cases: the second reader's
`backend/tests/test_crosscheck_resultpage_2026_12_30.py` (their three expected failures now pass as written) and
`backend/tests/test_result_facts_2026_12_30.py`. "Example" is the reader's: ten test photos, five good and five defective, all
classified rightly, 10 % of the rejects sampled, automatic pass closed.

## P3 · re-checks after an evaluation was made again

Wrong: the rows of such an evaluation keep the verdict of the day they were scored. Classification scored from stored
predictions did not apply the hold of this release, so passes counted as passes. Now the forecast and the report route the rows
by the rule in force. Evaluations stored by earlier versions are told the same way; the stored record is not rewritten.

`GET /models/{id}/routing-forecast`: no field is new.

| Field (example) | before | now |
|---|---|---|
| `evaluation.passed` / `review` / `rejected` | 5 / 0 / 5 | 0 / 5 / 5 |
| `evaluation.reviewGood` / `reviewDefects` / `reviewUnknown` | 0 / 0 / 0 | 5 / 0 / 0 |
| `evaluation.rejectSample` / `toPerson` / `personShare` | 0.5 / 0.5 / 0.05 | 0.5 / 5.5 / 0.55 |
| `evaluation.personShareLow` / `personShareHigh` | 0.1 / 0.3776 | 0.2684 / 0.8316 |
| `daily.toPerson` / `toPersonLow` / `toPersonHigh` of 1,000 | 50 / 100 / 378 | 550 / 268 / 832 |

`currentEvaluation.metrics` (results, list of models, start page) and `metrics` of `GET /models/{id}/evaluations`:
`review` 0 → 5. New and optional: `recordedReview`, the stored number, only where it differs from `review` (an evaluation of an
earlier version: 0). `review` is null where the single calls are not readable. `modelUse` is unchanged. Report: "재검" 0장 → 5장 in
the table and on the cover.

With automatic pass open and not suspended for the model, the numbers are the old ones (5 / 0 / 5, toPerson 0.5, report 0장). A
model that is suspended for a reason of its own gets the held numbers in an open release too: inspection passes nothing of it.

## R730 · misses of a model without a pass line at other thresholds

Wrong: away from the current threshold only defects called good at least so surely were counted. Now the rule of
`verdict.called_good_counts` holds at every threshold, for `opened`, `test`, `passCandidateDefects` and
`testPassCandidateDefects`. Example (one defective photo called good at 55 %, review threshold 60 %):

| `preview` of `GET /models/{id}/evaluation-charts` | before | now |
|---|---|---|
| `sweep[].passCandidateDefects` at 0 to 0.55 / 0.56 to 0.59 / 0.60 / 0.61 to 1 | 1 / 0 / 1 / 0 | 1 / 1 / 1 / 1 |
| `zeroMissThreshold` | 0.56 | null |
| `noPassLine` (new, boolean, false for every other model) | absent | true |

**Does the slider change anything for such a model? No.** `held` and the misses are the same at every threshold, every photo it
called good goes to a person whatever the threshold, the reject side is fixed, and no threshold can be saved
(`adjustable` false). Only `opened`, which this release does not send, would move good photos between "recognised" and "unsure",
and no inspection acts on that. The page can take the slider away where `noPassLine` is true. `fixedReason` is not enough for
that: `training_cutoff` is also said of a model with a line that met a new label.

The comparison of the customer journey (`scripts/acceptance/customer_api.py`) expected the old numbers and now expects these. In
its fixture `closed_release_answers.json` the chart after the update was changed by hand to the new answer; it was not recorded
again from an installation.

## P4 · "no good photo" where the answer was not known

Wrong: the rows had no `defective`, and an unknown answer was counted as "not good". Now a new evaluation stores `defective`
(true, false, null) with each call. For a stored one it is read from the photos frozen with that evaluation, if they give its
sums. `evaluation.good`, `goodRejected` and `goodRejectUpper95` (example): 0 / 0 / null → 5 / 0 / 0.4507. Where no photo is known
to be good and at least one answer is unknown, all three are null (they could be null before). `good` 0 now means that there is none.
An earlier case (`test_crosscheck_resultcounts_2026_12_22.py::test_unknown_truth_cannot_be_counted_as_reviewed_good`) expected 0 for
one photo without an answer; it now expects null and one unknown.

## P2 · charts of a test with other photos

Wrong: the charts replayed the test without asking whether its photos are those set apart at training. Now they ask as the
designation does. Example (one defective test photo with another number):

| Field of `preview` | before | now |
|---|---|---|
| `sweep[].testDefects` / `testPassCandidateDefects` (at 0.60) | 1 / 1 | null / null |
| `testUnavailable` (new, null when the test can be replayed or there is none) | absent | `{"reason": "manifest_mismatch", "rows": 1, "unmatched": 1}` |

`testUnavailable` has the form and the reasons of `HeldOutReplay` in the designation preview, for which the page already has the
sentence `heldOutNotRecomputed(rows, unmatched, reason)`. It is also set for the other reasons (a missing score, a double photo).
`confusion` is null when the photos are not those of the training: the table of the results stays, without photos behind it.

## P1 · what the page needs from the closed release

For the missed defects nothing has to be counted by the page: `passCandidateDefects` of `held.defects`, `held.rejected`,
`held.review`, and for the test `testPassCandidateDefects` of `testDefects`. Missing was only which rule the misses follow, so
that the page shows the right photos and words: `noPassLine` says it (true: every defective photo whose `predicted` is in
`normalLabels`). Not given on purpose: how many good photos would pass (`opened`), which this release keeps to itself.

## Not done

- The comparison of models (`POST /models/compare`) scores stored predictions by the same function and still leaves the hold of
  this release out of `review` and `heldPasses`. No finding named it, and its `flaggedGood` ranks candidates by that verdict.
- No page was changed or looked at. No real model and no real installation was run.
