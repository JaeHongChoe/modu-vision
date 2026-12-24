# The assistant as a second door: is an act approved on a card as safe as the same act on its page? (2026-12-24)

Read on `23b3eb90f` (head of rc-astra-1, with the joined verdict rules). No product file was changed. `AGENTS.md` does not exist in this tree; `CONTRIBUTING.md`, `UX-CONTRACT.md`, `DESIGN.md` and `docs/CODE_GUIDE.md` were read instead.

**Closed since on rc-astra-1 (ruling R148):** AD-1, AD-2, AD-3, AD-4, AD-5, AD-7, AD-8, AD-10, AD-11 and the 0.4 s row of rank 2. AD-6 was closed one round later (W2, ruling AD-15). AD-9 stays marked until fx-labelio-1 is joined. What was done, with file and line, is in the sections "AD 회차" and "After the live walk" of `crosscheck-astra-join-final-2026-12-23.md`. The text below is the state that was read then.

## Result

1. What the **server** decides is as strict on a card as on a page, often stricter: rights, claims, the proof that the photo was sent for a pass, the two-person check, the settlement, the part statement, and "the record changed meanwhile". No rights gap was found.
2. What only the **browser page** asks or says is where the card is weaker: ten rank 1 rows. A pass card does not say that the photo was rejected before (AD-1) or that the model marked a place (AD-2). A pass rule can be loosened that the page never loosens (AD-7).
3. The **model's own sentence** satisfies every reason the page makes a person type, and is stored under the person's name (AD-4). `set_access` and `assign_role` already compare the request with the person's words; no other reason does.
4. Cards that make training truth say too little: a bulk change names no photo (AD-5) and hides missed defects among them (AD-6), "no defect" is never said (AD-3, AD-9).
5. A second person's opinion, a settlement and a part-checked pass cannot be given on a card on this head. Four waiting branches with an older base lack one of these refusals; the join must keep it (see "Two people").

## How the two doors work

* The card is built by the server from the stored record (`Runtime.action`, `sensitive_target`), is bound to a digest, and is read and compared again after the press. The write runs through the ordinary route with the rights of the person who pressed.
* A pass needs the server's own record that the whole photo was sent to this account at least 0.4 s earlier (`shown.require`). The card's own picture creates that record as the page's picture does.
* The list of values on a card is folded whenever the card also has sentences (`RunTimeline.tsx`, `WriteValues expanded={!summary.length ...}`). Below, "only in the folded list" means that a person can approve without having had it on the screen.

## Table: verdicts, labels, models in operation, automatic pass, rights, deletions

"S" = enforced by the server for both doors, "B" = only the page in the browser. The proof column names the test of this branch, an existing test, or "read".

| Tool | Twin on a page | The page requires | The card requires and shows | Card is | Proof |
|---|---|---|---|---|---|
| `review_inspection` | One-by-one review | S: photo sent, revision, claim, second person, failed photo never passes. B: a second press that names its reason (`passAsksTwice`) | Same S. Photo, tick box, approve, 0.4 s in browser and server. No reason named | **weaker**: AD-1, AD-2, AD-4 (closure reason), AD-11 | AD-1, AD-2; `test_assistant_decision_preview.py` |
| `review_region` | Area list in the review | S: area hash, revision, claim | Same, with the area drawn, enlargeable, and "ends the pass" said | same | `test_assistant_decision_preview.py` |
| `confirm_line` | Line review | S: photo sent, revision, claim, part statement. B: always a second press for a pass | Tick box and approve. A pass without a kept photo is refused | same or stricter; AD-11 applies | read |
| `undo_inspection` | Undo button | S: an undo of someone else's decision is a disagreement. B: second press | The card says what will be recorded, and the server binds that word | same | `test_assistant_decision_preview.py` |
| `accept` (reading text) | Reading check on the result page | S: revision of the draft | Thumbnail, every text, every replaced text, revision bound | same | read (page not compared in detail) |
| `review_action` | Today's queue, `ReviewAssignment` | S: claim. B: note typed; an expert question shows its photo | Opinions refused. `resolve` of an expert question: number of the item only, no photo, no question; note may be the model's | **weaker**: AD-4 (note); photo: rank 2 | read |
| `patch_photo` | Result page, board | S: reason for a missed defect. B: `RelabelGoodDialog`, reason typed | Photo, old and new class. Reason from the model | **weaker**: AD-4 | AD-4 |
| `bulk_move` | Classification board | As above; the chosen thumbnails are on the screen; the dialog counts missed defects | Counts only. Photo numbers only in the folded list | **weaker**: AD-4, AD-5, AD-6 | AD-4, AD-5, AD-6 |
| `put_annotation` | Box editor | B: boxes drawn on the photo; a button called "no defect" | Thumbnail without boxes, coordinates as text; "no defect" not said | **weaker**: AD-3 | AD-3 |
| `review_prelabel` | Box editor, proposals | B: all boxes drawn | The one proposal is drawn; "no defect" is said. `confirm` with boxes: the count, not drawn | same; `confirm` rank 2 | read |
| `import_staged_labels`, `import_labels_folder` | Label exchange | B: the person ticks "photos without a mark are free of defects" and reads the count and file names | Counts. That choice only in the folded list | **weaker**: AD-9 | AD-9 |
| `import_photos` | Upload | B: label chosen by the person | File names and label | same | read |
| `rename_label`, `delete_label`, `create_label` | Label list | S: no merge, no deletion while in use | Same refusals, affected photos counted | same | read |
| `flag_expert` | "Ask an expert" | S: a reason. B: typed | Thumbnail; reason from the model | **weaker**: AD-4 | AD-4 |
| `exclude_photos`, `restore_photos` | Board | B: thumbnails on the screen; undo in the notice | Counts per label; numbers in the folded list | rank 2 | read |
| `activate_model` | `DesignateDialog` | S: right, reason when warned, evidence digest, field comparison, pretrained file. B: reason typed; figures of both models; note about different photos; held region | Same S. Figures of the new model only. Reason from the model | **weaker**: AD-4, AD-8 | AD-4, AD-8 |
| `create_reader` | Region setup | S: right to designate | Says that the reader is put into operation when there is none | same | read |
| `anomaly_auto_ok` | Release dialog, shown only when a release is available | S: every release is refused (`exception_policy`) | A release card is offered, approved, then refused. A withdrawal is recorded | safe; rank 2 | read |
| `patch_project` | Threshold preview, project settings, board | S: rights, floor of 5 % missed, training cutoff. B: **never a looser threshold, never more missed defects**; confirmation with both counts; effect of a new good label | Old and new value. No effect said for the threshold or the good label | **weaker**: AD-7, AD-10 | AD-7, AD-10 |
| `review_settings`, `field_settings`, `drift_thresholds` | Project settings | S: rights, values | Old and new value, waiting decisions counted, risk of a wider limit said | same or stricter | read |
| `set_recipe` | Enhancement | S: rights | Old and new recipe, "next training and inspection" | same | read |
| `start_watch`, `watch_control` | Live inspection | S: model in operation, folder free | Folder, model, timing, copy folder; bound to the folder's state | same | read |
| `set_access`, `assign_role` | Project settings | S: manager | Names of everybody who gains or loses; **the person's own words are required** | stricter | read |
| `revoke_inference_key`, `configure` | Line keys, notices | S: administrator | Name of the key, both addresses, waiting notices | same | read |
| `delete_project` | Project settings | S: manager, not busy | Counts of everything that goes | same or stricter | read |
| `delete_model` | Model list | S: not in use | Model number only, not its name | rank 2 | read |
| `delete_inspection`, `archive_inspection` | Run page | S: archived first | Counts of photos and decisions | stricter | read |
| `delete_photo`, `delete_photos` | Board | S: own photos or manager | Names and thumbnails | same or stricter | read |
| `set_retention`, `delete_region_draft` | Storage, region setup | S: rights, revision | What goes and what stays | same | read |

Other tools, read only, no gap of rank 1 seen: `send_candidate` and `freeze_holdout` (decision numbers only, no photo: rank 2), `compare_field`, `compare_models`, `measure_model_timing`, `reevaluate`, `reindex_photos`, `cancel_job`, `start_training`, `search_models`, `start_prelabel`, `fine_tune`, `paired_training`, `start_embeddings`, `cancel_embeddings`, `audit_enhancement`, `inspect_folder`, `inspect_uploaded`, `copy_inspection`, `cancel_inspection`, `set_gpu_settings`, `apply_photo_info`, `assign_photos`, `create_project`, `create_snapshot`, `describe_model`, `create_inspection_report`, `create_model_report`, `create_smart_proposal`, `propagate_smart_prompt` (one target photo, a proposal only), `generate_synthetic_preview`, `put_region_draft`, `reserve_import`. Their pages were not compared line by line.

## Findings of rank 1

"All heads" = this head, fx-lowwindow-1 `cfd8aea94`, fx-secondcheck-1 `b4e72033c`, fx-stagepages-1 `707686198`, fx-undokeys-1 `0cd99977f`, fx-secondlabel-1 `d8d47700f`, fx-labelio-1 `24f9bb8bd`, fx-classboard-1 `0fdf5cb0d`, rc-guard-1 `e9e2f3991`. The tests ran on this head only; the other heads were read.

**AD-1. The card of a pass does not say that somebody rejected the photo before.** The page asks twice and names the reason: rejected before, why it is a re-check, a changed good label, a model that could not judge. The card shows "now" and "after" only. All heads. Repair: put `rejectedBefore` (as `attach_earlier` computes it; it is the same for every reader and tells nobody who it was) and the reason of the re-check into `view` at `decision_preview.py:374`, and a line for each in `decisionApproval.ts` near line 364. Author: rc-astra-1.

**AD-2. The card of a pass does not mention the places the model marked.** The page draws them on the photo; the card shows the bare photo. All heads. Repair: `view["regions"]` with size and points beside the line above, drawn by the `mark` that `DecisionCheck.tsx` already has; at the least their number as a sentence. Author: rc-astra-1.

**AD-3. "No defect" is not said.** `put_annotation` with `reviewed` and no box makes the photo defect-free training truth. The card says "분류는 바뀌지 않습니다" and "확인 완료". All heads (on fx-secondlabel-1 and its successors a photo with a missed defect is refused before the card; every other photo is not). Repair, `classChange.ts:65`:

```diff
-  if (box && target.reviewed === true) lines.push(C.reviewed);
+  if (box && target.reviewed === true)
+    lines.push(boxCount === 0 ? '남은 박스가 없어 불량 없음으로 확인합니다.' : C.reviewed);
```

Author: fx-secondlabel-1. The boxes to be saved should be drawn, too (rank 2).

**AD-4. The model writes the reason that the page makes a person type.** It satisfies the server's check and is stored under the person's name: `activate_model` (designation history), `patch_photo` and `bulk_move` (label corrections), `flag_expert`, and by reading also the closure reason of `review_inspection` and the note of `review_action`. The card shows the text but not who wrote it. All heads; on fx-secondlabel-1 and its successors missed to good is refused altogether, so there the label half is only a remark on ordinary relabels. Repair: beside `require_access_request` (`runtime.py:1807`), refuse a reason that does not occur in `words` (the request and the answers), so that the model has to ask; about ten lines in `project_creation.py` for one table of tool and field. Author: rc-astra-1.

**AD-5. The card of `bulk_move` names no photo.** "사진 40장" can be any forty. `delete_photos` already shows names and thumbnails. All heads. Repair: `photoNames` in the result of `class_change_preview` (`photo_edits.py:284`), and `bulk_move` in the branch of `approvalPreview.ts` that lists photos. Author: fx-secondlabel-1.

**AD-6. The card of `bulk_move` does not say that missed defects become good.** The server knows it (`missed_corrections`) and uses it only to ask for a reason. This head, fx-lowwindow-1, fx-secondcheck-1, fx-stagepages-1, fx-undokeys-1, rc-guard-1. **Repaired by refusal** on fx-secondlabel-1, fx-labelio-1, fx-classboard-1. No own repair needed once they are joined; the test then passes and its mark goes. (The task named row R145 with a number of missed defects on fx-secondlabel-1. No such text was found on that branch; what it has is the refusal and the request to a second person.)

**AD-7. A card stores a looser pass rule.** The page refuses every threshold that makes a pass easier or lets more defects through (`saveBlock`, `thresholdPreview.ts:156`), but only in the browser. The server refuses only what is looser than the training cutoff of a classification model. On a card a manager stores 0.9 to 0.6, and the card shows the two numbers without a word. It holds for any API client, too. All heads. Repair: the same comparison on the server in `_patch_project`, beside `_refuse_looser_than_training` (`routes.py:527`), for classification (higher is stricter) and detection (lower is stricter); that closes both doors. Until then one line on the card (`projectChanges.ts:59`). Author: coordinator to choose; `routes.py` is changed by many branches, `projectChanges.ts` by none. **To decide by the owner:** whether a manager may loosen the rule at all.

**AD-8. The card of a designation leaves out what the dialog compares.** Not the present model's figures, not that the two were measured on different photos, not a held region. The card is word for word the same whether the present model misses 0 or 9 of 20 defects. All heads. Repair: `designation_preview.lines`, after line 45: the counts of `view.current` and `view.currentTest`, and `passCriterion.regionHold`. Author: rc-astra-1.

**AD-9. An import that declares photos free of defects does not say so.** With `reviewEmpty` the photos without a mark become confirmed, defect-free. The card counts "이름표가 없는 사진"; the choice is only in the folded list. This head and all others **except fx-labelio-1**, which counts them in a sentence. No own repair needed once it is joined.

**AD-10. Changing the good label says nothing of its effect.** The page says that every other class is then a defect and that running inspections must be checked. The card says "‘양품’ → ‘긁힘’". All heads. Repair: one sentence in `projectChanges.ts:59`, as `missRateTarget` has. Nobody else changes that file.

**AD-11. After fx-stagepages-1: a pass on a card without the needed scale.** Not a gap on this head, where the page asks for no scale either; hence no test here. On `707686198` the page asks a second time when a part or the original was not seen, and stores `seen` with the decision. The card shows a copy 140 to 260 px high (22 % of the window, about 169 px at 768; the page has up to 720 px), enlarging is optional, its copy is at most 2048 px, and nothing asks.

* `request_decision` is the only place that validates `Review` for the assistant, and there `seen` is refused. A card therefore stores no proof. Confirmed as the coordinator's pointer says.
* Readers of `seen` today: only the decision history hands it on (`decision_records.py:456`) and `record_recovery.py` keeps it. No verdict, refusal, count, folder or report reads it. fx-lowwindow-1 and fx-secondcheck-1 have no such field. A decision without it means "not measured", also for an older page or an API client, so a later reader must not take it for "seen".
* Recommended: do not offer a pass on a card where the page would ask for `part` or `original`; say so and link to the photo in the review. Collecting the same proof means putting the page's photo view into a panel 392 px wide, which is the larger and weaker repair. A reject stays on the card. Author: fx-stagepages-1 with rc-astra-1. Test for that branch: a pass proposed for a photo larger than the card can show at the needed scale ends without an approval event.

## Rank 2 and 3

* A card without a picture (designation, bulk change, deletions, rights) takes the first press at once, also when it appears under the pointer. A page needs two: open the dialog, then confirm, with the focus on "keep". fx-lowwindow-1 refuses only a press at the place of the act before. Suggested: the 0.4 s of the photo cards for every card. Rank 2.
* `anomaly_auto_ok`: do not offer a card for a release that the server always refuses. Rank 2.
* The record does not tell card from page. Both name the person; neither history, count, folder, report nor second person treats them differently, so nothing breaks. It should be told: with AD-4 open nobody can find later which reasons a model wrote. One field `via` in the decision, designation and correction entries. Rank 2.
* `delete_model` without the model's name; `exclude_photos`, `send_candidate`, `freeze_holdout` without pictures; `review_prelabel` `confirm` and `put_annotation` without the saved boxes drawn; `review_action` `resolve` without the question and its photo. Rank 2.
* fx-secondlabel-1: renaming a defect label to an earlier name of the good label is refused there; on this head it is open on both doors alike. Rank 3 here.

## Two people

| Act of the second person | On this head, fx-lowwindow-1, fx-secondcheck-1, fx-stagepages-1, fx-undokeys-1, rc-guard-1 | What the person is told |
|---|---|---|
| Agree, disagree, blind decision in the queue | No card: 409 before it (`require_own_screen`) | To look at the photo and decide on the review screen |
| Settlement (photo, line) | No tool | The assistant does not know the act |
| Part-checked statement | Refused in the request | That the assistant does not record it |
| An ordinary pass on a photo that waits for them | Refused; somebody from whom the first opinion is hidden gets an ordinary card, and their word is stored as the second opinion | The card says that a pass needs two people, not that somebody was first |

A photo or line record taken by somebody else is refused at the card, after the press and under the project lock.

**For the join:** `require_own_screen` is missing on fx-secondlabel-1, fx-labelio-1, fx-classboard-1 and ft-lineorig-1 `79989645c`, which have an older base. The first three add their own refusal for label requests (`decides_label_request`, `runtime.py:1507`) at the same place in `sensitive_target`. Both must stay.

## Rights

Rights are read when the card is made (`refresh_access`), again after the press (`get_project`, then `visible`), and by the route inside its transaction with the rights of the person who pressed. A role taken away in between ends in 403, a changed member list in 412. Only the account that started the run can press, and a card of one project cannot write to another. A manager can lower their own role through either door with the same words; only a manager can give roles, so nobody raises themselves; server administrators are no project role, so the last one cannot be removed here. By reading; no test of this branch covers it.

## What a card leaves out

`approval_values._PRECONDITIONS` hides revisions and digests from the list of values, never a setting; all of them are part of the approved digest. `visibleMs` from the model is dropped. Tool texts and titles come from the server. Free text of the model reaches a card only as a value of the call: names, notes and the reasons of AD-4.

## Tests

`backend/tests/test_assistant_approval_door_2026_12_24.py`: ten cases, all strict expected failures with their own exception, so that an error in the preparation counts as a failure. `web/src/assistant/approvalDoor.test.ts`: four strict expected failures (`it.fails`) and three controls that pass.

* `mvg pytest`, run 51546547315, commit `20e7a12f1`: this file with `test_assistant_decision_preview.py`, `test_assistant_photo_edits.py` and `test_assistant_project_changes.py`: 86 passed, 10 expected failures, 0 failed, 0 skipped.
* `mvg web`, run 51547840277, same commit: failed at the format check of the new test file; no unit test had run. Repaired in `cca9ce484`.
* `mvg web`, run 51548517836, commit `cca9ce484`: type check, lint, unit tests and build succeeded. Unit tests: 2,084 passed, 4 expected failures, in 209 files.

Every rank 1 row but AD-11 has a test. Not covered by a test: the closure reason and the queue note of AD-4 (read), and the drawn half of AD-2. The whole backend suite, the browser specs and the assistant panel's specs were not run. Nothing was run on the Mac or on the development server.
