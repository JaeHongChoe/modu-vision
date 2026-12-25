# What earlier versions of the product really wrote, read by the new one (2026-12-24)

"The new head" is the integration head of the verdict work of 2026-12-24 (the state of `verdictout-report-2026-12-23.md` after its fifth cross-check). Fifteen earlier versions of the product were started on the development server. Each wrote its own records through its own routes. Then the new head read those records twice: in a test, from a small collection of them in JSON, and once in full, by starting on the data folder each version had left.

## 1. The result

| Version (file) | Records | Entries | Entries the reader refuses | Sample assignments | not complete | A, B, C (and D) from the record | A, B, C (and D) by a start | Rows a start writes again | Longest first start |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `2026-12-02-first-ledger` | 1,502 | 653 | 0 | none kept | 0 | 506, 0, 0 | 553, 0, 1 | 305 of 1,502 | 4 s |
| `2026-12-03-first-assignment` | 6,686 | 8,454 | 0 | 3,451 | 0 | 2,854, 0, 0 | 2,980, 0, 12 | 1,619 of 6,686 | 43 s |
| `2026-12-05-assignment-version-2` | 7,148 | 9,182 | 0 | 3,910 | 0 | 2,967, 0, 0 | 3,037, 0, 14 | 1,685 of 7,148 | 34 s |
| `2026-12-09-received-at` | 7,027 | 9,024 | 0 | 3,785 | 0 | 2,954, 0, 0 | 3,024, 0, 14 | 1,647 of 7,027 | 50 s |
| `2026-12-11-stored-pass-held` | 7,152 | 9,083 | 0 | 3,915 | 0 | 2,970, 0, 0 | 3,043, 0, 14 | 1,691 of 7,152 | 56 s |
| `2026-12-13-rejected-stream` | 7,654 | 9,365 | 0 | 4,072 | 0 | 3,148, 0, 0 | 3,106, 0, 14 | 1,683 of 7,310 | 42 s |
| `2026-12-17-released` | 8,058 | 10,810 | 0 | 3,963 | 0 | 3,533, 0, 0 | 3,469, 0, 30 | 1,949 of 7,714 | 29 s |
| `2026-12-18-returned-repeats` | 7,664 | 10,206 | 0 | 3,963 | 0 | 3,117, 0, 0 | 3,056, 0, 0 | 1,682 of 7,320 | 40 s |
| `2026-12-19-acts` | 7,619 | 10,317 | 0 | 3,957 | 0 | 2,645, 0, 36 (10) | 2,637, 0, 36 (10) | 1,032 of 7,273 | 31 s |
| `2026-12-21-time-on-screen` | 7,624 | 10,340 | 0 | 3,962 | 0 | 1,310, 0, 36 (10) | 2,013, 0, 36 (10) | 1,034 of 7,278 | 28 s |
| `2026-12-22-settlement` | 7,496 | 11,722 | 0 | 3,912 | 0 | 375, 0, 36 (32) | 1,014, 0, 36 (32) | 803 of 7,150 | 23 s |
| `2026-12-22-photo-acts` | 7,498 | 11,675 | 92 | 3,916 | 0 | 334, 0, 36 (32) | 985, 0, 36 (32) | 778 of 7,152 | 22 s |
| `2026-12-22-return-with-reason` | 7,378 | 11,472 | 0 | 3,792 | 0 | 204, 0, 36 | 859, 0, 36 | 634 of 7,030 | 22 s |
| `2026-12-23-nothing-carried` | 7,502 | 11,530 | 0 | 3,799 | 0 | 0, 0, 37 | 0, 0, 37 | 38 of 7,155 | 5 s |
| `2026-12-23-recovery` | 7,500 | 11,444 | 0 | 3,789 | 0 | 0, 0, 36 | 0, 0, 36 | 37 of 7,105 | 6 s |
| all | 105,508 | 145,277 | 92 | 54,186 | 0 | B: 0 | B: 0 | of 102,002 | |

How to read it. "Records" are the rows of the ledger one version left in all its projects of this work, "entries" the entries of their decision histories. A: the version showed 합격 and the new head shows 재검, or 불합격 for a line answer that had first been a reject. B: the version showed 재검 or 불합격 and the new head shows 합격. C: the version showed 불합격 and the new head shows something else. D is not in the task: the version showed 재검 and the new head shows 불합격. The columns "from the record" come from one record read alone, as the test does it. The columns "by a start" come from the new head started on the whole folder, where one record can also change another and where the state of the project counts.

- **The reader takes every entry but one form, and every sample assignment is whole.** The one form is a return without its reason, 92 entries of `2026-12-22-photo-acts`; it stays refused (section 5). The question in Python and the question in the database gave the same answer for every assignment.
- **No record became a pass that was none (class B): none in any version, neither from the record nor by a start.**
- **Class D: a line answer that was first a reject** and that the version showed as 재검 after somebody's word is 불합격 now (section 4, family 7).
- **Rejects that are none now (class C) exist, in two families only.** Both are rules of the new head and were accepted by the coordinator as intended (section 4, families 10 and 11).
- **Passes that are none now (class A) are many.** Most have a rule and a sentence (section 4). Three groups of them are faults of the new head and are marked as such in the test (section 3).

## 2. The versions, and what is new in the form each one stores

| File in `backend/tests/data/earlier_records/` | New in what it stores |
| --- | --- |
| `2026-12-02-first-ledger` | the first ledger of decisions; no sample assignment, no two-person check, no route to decide on a line answer; the row does not hold the number of the photo |
| `2026-12-03-first-assignment` | the first sample assignment; the review screen with a second person, whose answer is kept in the project's state and not in the history |
| `2026-12-05-assignment-version-2` | second form of the assignment: linked groups, time and deadline, score, reason, who gave the pass, version of the rule |
| `2026-12-09-received-at` | the assignment keeps when the photo arrived; evidence for a rule that opens again |
| `2026-12-11-stored-pass-held` | the assignment keeps that the stored evaluation holds the pass, and an exception of the manager; a decision can carry the reason for closing a photo |
| `2026-12-13-rejected-stream` | rejects are drawn for the sample too |
| `2026-12-17-released` | **the published version**: revision of the rule, assignments that were withdrawn |
| `2026-12-18-returned-repeats` | the exception of the manager is gone; a repeated decision that is taken back has an entry of its own; a second person's different opinion on a photo stands in the history |
| `2026-12-19-acts` | every entry says which act it was (`act`), what an undo took back and what stands after it; a table of acts in the inspection file |
| `2026-12-21-time-on-screen` | how long the photo was on the screen; the second person's own verdict; the time of arrival in the photo's result; a hold of the change watch in the assignment |
| `2026-12-22-settlement` | the manager's settlement with its reason; what was held and what stood |
| `2026-12-22-photo-acts` | the act of a photo in the ledger too |
| `2026-12-22-return-with-reason` | a repeated decision that is returned keeps its reason |
| `2026-12-23-nothing-carried` | no pass is repeated any more; the entries the update writes when it ends such passes |
| `2026-12-23-recovery` | the forms the recovery of a damaged ledger writes, and a line reject entered by it |

Fifteen, so nothing had to be left out for the number. One more state of the history between the first two (2026-12-02, later the same day) was looked at and left out: its writer files store no form that the first or the second version does not store.

## 3. Faults of the new head, as this work sees them

Each stands in the test as a strict expected failure, so it announces itself when it is repaired.

1. **An agreement of a second person, stored by an earlier version without a verdict of its own, is not taken.** The photo two people had passed is 재검 with "대조 불가". It concerns every version from 2026-12-03 to 2026-12-19. From 2026-12-20 on the second person's own verdict is stored and the agreement is taken. To be repaired by name. (F1)
2. **A different opinion that an earlier version kept only beside the record is not seen as one.** Until 2026-12-17 (the published version included) a second person's "다른 의견" went into the project's state and not into the history of the photo. With the two-person check on, the photo is 재검, but only as "waiting for a second person", and the good of a third person ends it. With the check off the photo is 합격. Nobody is asked to settle it. It must be 재검 with the check on and off, a settlement must be asked for, and a good outside a settlement must not end it. (F2)
3. **One person who takes back their own decision and decides again is shown as a dispute.** The screen asks the manager to settle although nobody disagreed. It concerns versions up to 2026-12-18, whose undo did not say what it took back. (F3, row R114)
4. **The model's own pass in an inspection of a version up to 2026-12-19 is 재검, all of them.** Those versions did not keep the time of arrival in the photo's result. From 2026-12-09 on they kept it in the photo's sample assignment, and the new head does not look there (`pass_basis_unknown`). For the versions before that, and without a field rule, there is no time at all (section 4, family 8). To be repaired by name: the time is taken from the photo's own assignment. Tried on a scratch copy: every such pass of four versions (56, 59, 59, 58) then stands and meets no other stop. The start of the new head changes no assignment. (F4, row R124)

Two more were found by measuring and have no test here:

5. **The first start counts the whole field rule again for each record it writes.** On a folder of 1,616 records and 28 inspections of the published version it took 42 to 49 seconds, on twice as much 85 seconds, and the second start 6.6 seconds. It read about 1,560 assignments 343 times, and about 2,900 assignments 576 times. One count at the end would do (row R117).
6. **Every decision of a person reads the whole field rule once.** At 1,616 records one confirmation of a photo took about 310 ms, at 3,016 records about 355 ms, of which the count was 50 to 115 and 90 to 180 ms. The published version does the same count for every decision (about 205 and 245 ms in all). So this is not new, but it grows with the number of records, and in the new head one count costs about twice as much. All measured on a loaded machine.

## 4. The differences that are rules, each in one sentence

These lines can be handed on as they are. The names in brackets are those of `differences.json`.

1. A pass that only one person gave waits for a second person as soon as the two-person check is on; any share between 1 and 99 % of an earlier version counts as on. [pending]
2. A pass given while another person's reject stands is a disagreement and waits for a settlement. [disagreement, conflicting_decisions]
3. Where an earlier version did not store which act an undo took back, the history says 재검 and never 합격. This is what happens to one person who decides, takes it back and decides 합격 again, in versions up to 2026-12-18. [legacy_history]
4. An undo never brings a pass back; the photo is 재검 until a person says 합격 again. [decision_undone]
5. A region that a person confirmed as a defect keeps the photo from being a pass. [region_defect]
6. A pass that only repeated an earlier decision has ended with the update, for photos and for the line. [repeated_pass, carried_pass_ended]
7. A line answer that was first a reject stays a reject, whatever people said later. [first answer a reject]
8. The model's own pass, of which the record does not keep when the photo arrived, is 재검 until a person decides. This remains after fault 4 is repaired, for inspections without a field rule and for versions before 2026-12-09. [pass_basis_unknown]
9. A photo the model passed is 재검 while something found in the project since then holds it: a person's reject on another photo the same rule had passed closes that rule, and the same picture rejected elsewhere holds it too. This is asked of the project and shows by a start only. [unmeasured_pass_miss, conflicting_decisions]
10. Rejects, first family: what a person had said before the act they took back counts no longer. "불합격, 합격, 되돌림" by one person was 불합격 in the versions from 2026-12-19 to 2026-12-23 and is 재검. [nothing said, decision_undone; class C]
11. Rejects, second family: a reject that an inspection had repeated from another photo ends when its author no longer holds it on the original. One record alone cannot show this, so it is not in the test. It appears by a start only: one or two records in each full folder and eight in each folder of the two families, in versions up to 2026-12-17.

**One person who takes back and decides again.** Rule: `verdicts.py`, `legacy` in the list of acts, "What that version stored after it (`state`) stands, never as a pass", and rule 1 for the versions that name their acts. Published version and 2026-12-18: 합격, 되돌림, 합격 is 재검 now (`legacy_history`). From 2026-12-19 on it is 합격 with the check off and waits for a second person with the check on.

**A pass under the two-person check of the published version, at 0, 30 and 100 %.** Rule: `administrator.md`, "이전 버전에서 저장한 1~99%는 켜짐으로 읽습니다." At 0 % one person's pass stands. At 30 % the published version asked for a second person for a part of the photos; the new head asks for every one. At 100 % it asks for every one, as before, and the word is now 재검 and no longer 합격 with "대기" beside it. The list, the photo, the table of results and its column agree with each other.

**Copies by verdict that an earlier version made** stay in the folder `합격` when the photo is 재검 now: 63 files at 100 % and 27 at 0 %. This is a limit that is to be written into the manual. The copies a watch makes are moved by the start: 18 files with the check off and 26 with it on, all to the right folder, and the operations page names the number.

## 5. The one form that stays refused

For three hours of the evening of 2026-12-22 (19:47 to 22:39) a work branch wrote the return of a repeated decision into the ledger without its reason (`"act": {"kind": "return"}`); the inspection file kept the reason. **No published version and no head of the integration base ever wrote this form**, so no installation has such records and the update notes need no line. The reader refuses it on purpose. Without the reason a repeated decision has not ended.

In `2026-12-22-photo-acts` it is 92 entries of 92 photos. On 28 of them a person had said 합격 after the return; they were 합격 and are 재검 (`record_unmatched`). The other 64 were 재검 and stay it. Nothing fails to load. A start does not write the entries again. One decision of a person on such a photo ends it: the server then writes the whole history of the photo again from its inspection file, with the reason. This was done on 48 of the photos on the server, 14 of them passes that had fallen, and the reader took every record afterwards.

## 6. How the records were made

Each version was unpacked into a folder of its own on the development server and started there with its own server code (`make_app`), on a data folder of its own. A driver logged in as four people (one manager, three inspectors) and used the routes the screens use: create a project, inspect uploaded photos, decide, undo, agree, disagree, settle, close, confirm a region, send a photo from the line, decide on it.

- Projects of each version: two-person check off and on without a field rule (every sequence of acts up to length three, on a photo the model passed, one it rejected and one it held; repeated decisions whose original changes; thirteen longer stories by name), the same with a field rule that people's 110 rejects had opened, a rule that rests on good photos only, a rule for dense defects, and the two families of section 4. For some versions also: a watch that copies photos, automatic passes under an open rule, and a damaged ledger.
- **Replaced in the older version**, and nothing else: the stand-in model is found (`routes._model`); its answer follows from the name of the photo (`routes._predict`); the numbers of its stored evaluation (`routes._validation_policy`, `designation.pass_criterion`: "the stored evaluation allows it"); no photo was used for training (`field_evidence.excluded_inputs`); the model of a watch is loaded (`inspection.load_watch_model`). For `2026-12-03-first-assignment` the good label comes with these numbers (`routes._field_policy`), because that version reads it from the model itself. The finished training was entered into the project's state as the test helper `goodbad` does it. Photos that cannot be processed are cut PNG files. Writes were not forced to the disk, to save time.
- An act that a version refuses was not entered by hand. The first version has no route to decide on a line answer and no two-person check. Versions up to 2026-12-13 let people decide on a line answer only under a field rule. No version before 2026-12-22 has a settlement. The versions up to 2026-12-13 have no address for "the operating model", so the line named the model there. A second person's agreement is refused to the person who decided (404) in every version.
- **Damaged records.** In a project of every version that could be tried (from 2026-12-13 on) rows of the ledger were lost or older than the inspection, and the last entry of some inspections was lost; then the same version was started again. Only the version `2026-12-23-recovery` writes such records again: of 40 rows whose text was cut it wrote all 40 again, and 8 of 39 that were behind. The nine others leave everything as they find it. Two of them (`2026-12-21-time-on-screen`, `2026-12-23-nothing-carried`) were also given a ledger with a text that is no JSON, and did not open it. What a version left as it had been harmed is not in the collection.
- `2026-12-23-recovery` and the new head show a record whose text was lost as 재검 ("결정 기록이 손상되어...") in the list, and 불합격 on the photo's own page when the inspection still holds the reject. Seven records are so. This is not new and was not looked into further.

**The collection.** Names, addresses, hashes and times were replaced by others of the same form and order. Equal records stand once with their number. A record is kept when it brings a history, a verdict or a stored form that no kept record has; the numbers in `differences.json` are those of all records.

## 7. The test

`backend/tests/test_earlier_records_2026_12_24.py` reads the collection alone. It asks for every entry (`history_entries.accepted`, `of_line`), for every assignment (`field_evidence.complete` and the same question in SQL), and for the verdict of every record. A difference that is not in `differences.json` fails, one of class B always. Every cause has the sentence that names it, and a test looks for the sentence in its document. On the development server it took 7 seconds: 62 passed, 28 expected failures. These are the faults of section 3, one for each file they concern: F1 in eight files, F2 in six, F3 in eight, F4 in six. When fault 2 is repaired, the records listed as "pending, answered disagree" get another cause and `differences.json` has to follow.

What it does not ask: stops that depend on the project and not on the record (another photo that was rejected, a field rule that closed). Where the older version itself held a pass for such a reason, the record says so and is not compared further. The starts of section 1 cover these.

## 8. What was not run

- The whole backend suite was not run, and no other test file.
- The driver, the starts and the measurements ran on the development server outside the queue of test runs, with at most eight processes of one thread each.
- No screen was opened. What a page says is what its route answers.
- A clock that was set back, two servers on one folder and a real model were not tried.
- A line of 1,000 photos an hour or a folder larger than about 3,000 records was not tried. The two times of section 3 are from two sizes only.
- Automatic passes without a field rule exist in these folders because the stored evaluation was replaced by "allows it". Whether a real project of the published version holds such passes was read in the code (a model with an image enhancement that is not a learned one) and not driven.
