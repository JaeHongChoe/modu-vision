# Independent review: when a photo may pass with no person looking

Review date: 2026-12-04. Scope is the code that decides an automatic pass, the documents that state the rule, and the sentences the screens show. This is a review from a reader who did not write the gate.

The stated rule, from `docs/rebuild/quality-defaults.md` and `docs/rebuild/field-evidence.md`: a photo may pass with no person looking only when a one-sided 95 percent upper bound on the miss rate is at most the project target (default 5 percent). With zero misses that first happens at 59 independent defect bundles. After the gate opens, evidence comes from a uniform random audit. A confirmed miss is applied at once and can close the gate. A carried decision is not counted twice. A good-only anomaly project starts unverified.

A wrong automatic pass ships a defect. Findings are ordered by that risk.

## Findings

### 1. Critical, fixed here: detection and segmentation opened an automatic pass with no miss bound

`backend/api/v2/localization_gate.py` built operating facts with `missRateUpper95=None`, `independentDefects=0`, `independentMisses=0`, and `reason="miss_bound_exceeded"` whenever localization recall was above 10 percent and the weights were an approved checkpoint. `field_evidence.configuration` treated any facts dict that contained `missRateUpper95` as a field-evidence config. `field_evidence.permission` then added human confirmations of "NG" to `caught`.

Those confirmations do not record whether the model would have passed the photo. `wouldPass` is stored on the assignment and never read by `summarize`. Fifty-nine people marking photos NG, including photos the model had already sent to review or failed, dropped the bound to 4.95 percent and cleared `reviewAllNormal`. The next empty detection, or the next segmentation score below the review floor, then returned OK.

The same path accepted a manager early release. `current_controls` copied `autoOkOverride` through for `scratch_initialization` even when `prospectiveOnly` was set. A manager could approve a model trained from scratch, with zero recorded defect outcomes, and empty detections would pass.

Reproducing scenario: a detection project whose validation found 90 of 100 defect instances. Inspect 59 unrelated photos, confirm each as NG, then send a photo with no boxes. Before this fix the verdict was OK. After it, the verdict stays REVIEW.

Fix, in this review: `configuration` returns no config when `prospectiveOnly` is set, and `current_controls` no longer copies an override into a prospective-only config. Detection and segmentation stay held until a release records model-would-pass outcomes. Regression: `test_dense_pass_uses_prospective_confirmations_and_localization`.

Cost: detection and segmentation can no longer open an automatic pass from field confirmations. That matches the evidence they actually store. Opening them later needs a recorded score and a recorded would-pass bit per confirmed defect, then the same bound as classification.

### 2. High: the default good-only mode ships passes with no defect evidence

`field_evidence.DEFAULT_GOOD_ONLY_MODE` is `pass_while_unverified`. For an anomaly model with no independent defect, `permission` clears the hold while `observedPassMiss` is false (`field_evidence.py`, the `goodOnly` branch). `anomaly.decision` then returns OK for a score under the pass cutoff. The line and folder workers ship that OK when the stream is `unsampled`.

The audit draw still sends a share to a person, and the first confirmed miss on an automatic pass closes the gate. Every other photo in that interval has already shipped. `docs/rebuild/field-evidence.md` and `web/src/messages.evidence.ts` (`summary.unverified`, settings mode cost) say this plainly, including the VisA replay in which 90 of 480 defects sat under the same cutoff. The code matches the document. The document does not match the product rule that a photo passes automatically only when a miss bound supports it.

A manager or admin can switch to `hold_until_verified` on `PUT /review/field-settings` (`access.py` maps `field_settings` to `manage`). The default is the open mode. Smallest remedy: change `DEFAULT_GOOD_ONLY_MODE` to `hold_until_verified`. Cost is the document's own figure: 59 independent defect confirmations with zero misses, and every low-score good photo reviewed until then.

### 3. High: a line caller chooses the bundle, and can keep a sampled photo out of the evidence forever

`line_inference.infer` sets the group to `bundleId or idempotency_key` (`line_inference.py`). `assign` joins a new photo to the first row with the same group or the same SHA-256 (`field_evidence.py`). `unified_bundles` then unions bundles that share a hash or a group.

A line caller who sends a new request key and a new `bundleId` for each view of the same physical part gets a new bundle. The near-duplicate hash runs only when `group` is empty, and only inside one scope. Renamed files with different bytes are not joined across requests. The document says a multi-angle line must send a part identifier. The code cannot tell that the caller did.

The same caller controls whether a sampled item counts. `review_queue.entries` lists a line decision only while `verdict` is the review label and `fieldImageAvailable` is set. `confirm_line` accepts any inspector, and a missing confirmation leaves `humanVerdict` unset. `summarize` sets `pending` on that bundle and then refuses every later favorable audit catch (`auditEligibleCaught`, `caught`) while any earlier eligible bundle is pending. A miss on a later bundle still counts. So an inspector, or a client that never calls confirmation, can freeze the favorable side of the bound and leave the gate open. There is no expiry.

Two reviewers confirming one line decision are serialized: `confirm_line` takes `begin immediate` and returns 409 on a stale revision. `test_reviewer_revision_race` covers that. It does not cover two photos of one part, or a sampled photo left pending.

### 4. High: optional stopping inflates the miss rate at the moment the gate opens

`permission` opens the first time `upper95(misses, defects) <= target`. `refresh` writes `fieldOpenedAt` on that decision. The bound is the exact Clopper-Pearson one-sided 95 percent interval (`classification_gate.upper95`, `scipy.stats.beta.ppf`). It is not a simultaneous interval over the sequence of looks. `docs/rebuild/field-evidence.md` says so in one sentence. It does not say how large the inflation is.

`scripts/research/optional_stopping_pass_gate.py` replays the rule: open on the first passing bound, close when a later bound exceeds the target, ship every bundle that arrives while open. Four thousand trials, horizon 5,000 bundles, seed 20261204. `at_open` is the miss rate among bundles observed in trials that opened, counted at the opening confirmation.

| True miss rate | Share of trials that opened | Miss rate at opening | Miss rate among shipped bundles | Mean bundles shipped |
|---:|---:|---:|---:|---:|
| 3% | 100% | 3.46% | 3.00% | 4584 |
| 5% | 32.3% | 4.30% | 4.94% | 223 |
| 8% | 1.63% | 1.53% | 7.57% | 0.3 |
| 12% | 0.03% | 0 of 59 | one miss in five shipped | 0.0 |

At the target, about one process in three opens, and the ones that open have seen 4.3 percent misses rather than 5 percent. The shipped rate then sits on the target because a later miss closes the gate; the selection already happened. At 8 percent the gate rarely opens, and when it does the opening sample is far cleaner than the process (1.5 percent against 8 percent). The long-run shipped miss rate is not the inflated quantity. The opening decision is.

Smallest correct remedy: do not open on a repeated look. Require a fixed sample of 59 zero-miss bundles, or spend alpha across looks. A fixed sample costs nothing when the truth is zero misses (59 is already the first passing n) and refuses to open on a path that dipped under the target early and would have failed a fresh sample. An alpha-spending bound costs extra zero-miss bundles; a Pocock-style spend over a few hundred looks roughly doubles the zero-miss sample. The fixed sample is the smaller change and matches the sentence the product already prints ("59 independent defect bundles").

### 5. Medium: training and cutoff photos can re-enter as field evidence when the manifest has no hash

`excluded_inputs` excludes a frozen split only when every input row has `sha256`. If any row lacks it, `known` is false and `assign` is called with `excluded=False`. An anomaly recipe that fails the directory-digest check also contributes no exclusion. A photo used to fit the cutoff, or to pick the checkpoint, then counts as an independent field bundle after someone confirms it.

The opposite leak is open by design. A later model trained on photos that were field evidence for an earlier model starts its own key (`[model, cutoff, normalLabel]`). Nothing stops that retraining. The new model's validation count is whatever its own split says. The document says past decisions are not carried onto a new model. It does not say the new model was not trained on those decisions.

### 6. Medium: a stored permission survives a tighter target until the next confirmation

Tightening `missRateTarget` pops `autoOkOverride` (`routes._patch_project`). It does not recompute `field_summary` and does not rewrite a frozen run policy. `freeze_policy` copies the target into the run. A folder inspection already running keeps shipping on the old target. A line call reads current state, so the next line photo sees the new target. Between the two, a stored OK is not recalled.

`upper95` itself is exact at the edges: no defects returns `None` and the gate stays held; all misses returns 1; zero misses at 59 is 0.0495 and opens; zero misses at 58 is above 0.05 and stays held. Rounding at the threshold uses `<=`. A target of 0.049 holds 59 zero-miss bundles. That part is correct.

### 7. Medium: the segmentation screen promises a pass the server no longer gives

`web/src/messages.ts` `automaticPassOk` says the server allows an automatic pass because every validation defect was found. `SegmentationReview.tsx` shows that sentence whenever `suspensionOf` is null, which is whenever `passEvidence.allowAutomaticPass` is true. After finding 1, that flag is true only when `reviewAllNormal` is false, which the localization gate no longer clears from field confirmations. The sentence is still the wrong claim: finding every validation defect is the 22 percent bound at n=12, not permission to ship. `messages.ts` `zeroMiss` is the accurate sentence and is not what `PassNotice` renders.

`messages.evidence.ts` is more careful. `summary.open` says the count met the target and that this is not a guarantee. `boundNote` says the figure is a one-sided 95 percent upper bound. `settings.missEffect` says a target change recomputes permission and clears a manager release, which is true for the stored override and false for an inspection frozen under the old target (finding 6). `summary.open` does not mention optional stopping (finding 4) or that a pending earlier audit bundle is withholding favorable catches (finding 3).

### 8. Low: concurrency, crash, and restore

Two confirms of one decision are safe (finding 3). `save` writes the decision and then `refresh` updates the summary in the same connection. A crash between them leaves a mismatch that `scripts/rebuild/recompute_field_evidence.py` reports and, with `--repair`, rewrites in one transaction. Restore of the ledger without the summary is the same path. Restore of an old summary with a new ledger is also caught, because recompute compares them.

A model or cutoff change mid-inspection does not rewrite the frozen run. New photos in that run keep the old key. That is the right isolation. It also means the old key keeps accumulating after the project has moved on, and a later recompute will still open that old key.

## What the eight questions do in this code

1. **Bound.** Exact Clopper-Pearson via the beta quantile, not an approximation. Zero defects: no bound, held. Zero misses: opens at 59 for a 5 percent target. All misses: bound 1, held. Comparison is `<=`, so 59 zero misses (bound about 4.95 percent) opens and 58 does not. A tighter target drops a stored manager release. It does not recall an in-flight run (finding 6).

2. **Independence.** A bundle is the first of `bundleId`, request key, folder subpath, then a same-scope 64-bit difference hash within Hamming distance 4. SHA-256 joins across runs through `unified_bundles`. The same physical part is counted again when the caller sends a new bundle id and new bytes (finding 3). Carried decisions are dropped in `summarize` and not counted twice. A revert clears the verdict; a re-confirmation counts once. Two reviewers of one decision cannot both count. Line retries with the same request key replay the stored decision and do not insert a second row.

3. **Leakage.** Frozen inputs with a complete hash list are excluded. A manifest without hashes is not (finding 5). A model retrained on earlier evidence starts a new key with no memory of that use.

4. **Selection.** Before opening, every field photo is held. After opening, the audit draw uses a secret seed and a Blake2b digest, compared with the percent, and does not read the score. The seed is drawn when the bundle is first seen, before the verdict is shown. A reviewer cannot change the draw. A reviewer or a client can skip the confirmation and stall every later favorable catch (finding 3). `secondCheckPercent` can only raise the audit share. `fieldAuditPercent` cannot go below 1.

5. **Sequential use.** The bound is recomputed on every confirmation and opens on the first pass. Inflation at opening is in finding 4. The document admits the interval is not simultaneous and does not quantify it. Smallest remedy: a fixed sample of 59, at no extra cost on the zero-miss path.

6. **Concurrency and persistence.** One-decision races return 409. Summary updates share the decision transaction. Recompute repairs a torn summary. A mid-run model change keeps the frozen key.

7. **Bypasses.** Good-only default (finding 2) is a real automatic pass with no bound. Manager early release is role-gated to manager or admin, bound to the current reason, target, counts, and threshold, and refused for detection and segmentation once `prospectiveOnly` suppresses the override (finding 1). The assistant `anomaly_auto_ok` tool calls that same route. Line inference requires a line key and still passes through `assign`. Bulk move and label import do not write a verdict. Sample share cannot be set to 0. There is no import of previous decisions into a new model key.

8. **Screens.** The segmentation pass sentence over-claims (finding 7). The evidence panel's open sentence is narrower than the statistics (it omits optional stopping and pending-bundle withholding) and does refuse the word "guarantee". The good-only sentence matches the code and contradicts the product rule.

## What held up

- The beta bound matches the printed threshold: 59 zero misses opens at 5 percent, 58 does not, 12 zero misses is about 22 percent and stays held.
- Good confirmations increment `confirmedGood` and do not increment the defect denominator.
- A carried decision is removed before counting, and a random audit draw discards the carried verdict and asks again.
- Training-cutoff selection for classification is separate from the independent count, and a bundle that appears in both is excluded when the manifest has hashes.
- Unsampled confirmations are displayed and kept out of the bound. A miss on an automatic pass closes a good-only gate even though that miss is not in the binomial count.
- Webhook notices fire on open, close, and a pass miss, including a miss that does not close the gate.
- `recompute_field_evidence.py` is a pure comparison plus an optional one-transaction repair.

## Checks run

`python -m pytest backend/tests/test_field_evidence.py -k 'not test_line_review'` — 9 passed, including the new regression. `test_line_review_routing_and_recompute_command` did not run: the environment has no `opentelemetry` module, which that test's fixture imports. `python -m pytest backend/tests/test_quality_review_share.py backend/tests/test_patchcore_policy.py` — 13 passed. The optional-stopping script ran locally with the seed and counts above. No browser was used; this review did not change a rendered flow.

## 후속 구현에서 원본과 대조한 내용

- 발견 1에서 원장의 합격 후보 여부를 집계가 읽지 않는다는 설명은 이 브랜치의 원본과 다르다. `summarize`는 `humanVerdict == "NG" and a["wouldPass"]`로 미검을 셌다. 검출·분할의 사진 단위 점수가 원장에 없었고, 리뷰 수정본에서는 해당 작업의 구성 자체가 차단돼 있었다.
- 발견 5의 두 호출부는 이미 `not known or …`을 제외 사유로 전달했다. 실제로 남은 문제는 입력을 확인할 수 없는 모델이 검증 집계나 담당자 선택으로 열릴 수 있다는 점과, 이전 모델 현장 근거를 재학습한 이력이 새 모델에 연결되지 않는 점이었다.
- 발견 6에서 인용한 폴더 검사의 저장 정책은 동결되어 있지만, 현장 근거를 기록하는 사진마다 `current_controls(field_config, store.metadata(project)[0])`로 현재 목표를 이미 읽었다. 저장된 `field_summary`는 허용 상태가 아니라 목표와 무관한 건수였다. 후속 구현은 판정과 당시 시각·목표를 별도 저장해 목표 변경 및 재계산에서 대조한다.
- 기존 모의실험의 `opened`는 재현됐다. `trial`은 개방을 유발한 당일의 관측도 출하에 넣고 재개방할 때 개방 당시 수를 덮어썼다. 따라서 `at_open`은 최초 개방 시점의 비율이 아니다. 후속 비교는 현재 불량의 결과를 보기 전에 출하 여부를 정한다.

### 수정한 화면 문구

| 메시지 키 | 수정 문구 또는 표시 내용 |
|---|---|
| `automaticPassOk` | 검증 불량은 N장이며 현재 서버 판정 기준에서 자동 합격을 허용합니다. |
| `evidence.summary.held.miss_bound_exceeded`, `reason.miss_bound_exceeded` | 현장 근거의 미검률 상한이 목표를 충족하지 않아 합격 후보도 사람이 확인합니다. 현재 확인량과 놓친 불량 수로는 목표를 충족하지 못했습니다. |
| `summary.held.overdue_audit`, `notice.overdueAudit` | 확인 기한을 넘긴 무작위 표본이 있어 자동 합격을 보류합니다. 대기 중인 표본을 확인하십시오. |
| `summary.held.unverifiable_inputs` | 학습과 기준 설정에 사용한 사진을 확인할 수 없어 자동 합격을 보류합니다. |
| `summary.open`, `summary.openNoCount` | 현장 불량 N묶음으로 미검률 목표를 충족했습니다. 무작위 표본은 사람이 확인하며 나머지 합격 후보는 자동 합격으로 처리합니다. 수가 없으면 서버 허용 여부와 사람이 확인할 사진만 표시합니다. |
| `summary.unverified`, `notice.unverifiedOpened` | 담당자가 미검증 합격을 허용하여 불량 검증 없이 모델이 양품으로 본 사진 중 무작위 표본을 제외한 사진을 자동 합격으로 처리합니다. |
| `settings.mode.*.label`, `notice.defaultHeld` | 저장된 시작 설정이 없으면 불량 검증이 끝날 때까지 자동 합격을 보류합니다. |
| `flag.verified`, `flag.manager_release`, `flag.unverified_pass` | 현장 검증으로 자동 합격 허용 / 담당자 조기 허용 · 미검증 / 불량 검증 없이 자동 합격 허용 |
| `progress`, `fact.neededUnknown` | 불량 N묶음을 더 확인하고 모두 놓치지 않으면 미검률 목표를 충족합니다. 다른 보류 조건이 있어 추가량을 표시하지 않습니다. |
| `fact.checkedAll`, `notice.openedBasis` | 근거로 센 현장 불량. 학습 때 검증한 수는 합계에서 제외합니다. |
| `boundNote` | 현장 근거의 상한은 같은 모델과 합격선을 반복 확인할 때 적용하는 단측 95% 상한입니다. 부품 식별자가 없으면 묶음 수는 근삿값입니다. |
| `settings.auditCaveat` | 표본에서 놓친 불량이 확인되면 즉시 알리고 자동 합격 허용 여부를 다시 계산합니다. |
| `settings.missEffect` | 진행 중인 검사의 남은 사진에도 새 목표를 적용하며 담당자의 조기 허용을 해제합니다. 이미 합격한 사진은 기존 판정을 유지합니다. |
| `reason.scratch_initialization` | 승인된 가중치로 다시 학습한 뒤 현장 검사 결과를 확인하십시오. |
