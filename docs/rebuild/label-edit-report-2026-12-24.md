# Report: what makes a photo 확인됨 in the box and area editors, and which box a key changes (branch `fx-labeledit-1`, 2026-12-24)

Base: `d07536ddf`. Sections 1 to 9 are the first half (findings S244, S245, S247, S248, S250, S260, S281), with the line numbers of commit `0e1a88a21`. **Section 10 is the second half** (S252, S256 to S259, S261, S270 to S273, S275, S278 and the repair the examiner of the first half asked for). Sections 14 and 15 are the last round; `fx-proposals-1` (b9d584cb8) is merged into this branch since 893cde6f5. Section 6, "At the merge", and section 7, "Left for later", are kept up to date for both halves. The first half changes no server file. "Box editor" is the editor for detection, "area editor" the editor for segmentation. Line numbers are those of the head of this branch.

## 1. What was there before

- **Box editor.** Every save of a photo with at least one box sent `reviewed: true`. Drawing the first box confirmed the photo, and so did moving a box, accepting a draft and undoing a deletion.
- **Area editor.** Every save sent `reviewed: true`: leaving the photo, `Ctrl+S`, the button 저장 and the training button. `Ctrl+S` on a photo that was painted but not confirmed also confirmed it. There was no key C.
- **Strip of photos.** The box editor showed a tick and a number for a confirmed photo and nothing for any other, so a photo with saved boxes that was not confirmed looked like an untouched one. The area editor showed only a tick.

## 2. The eleven points

The rule of points 1 to 3 is `reviewedAfter` and `reviewedToSend` in `web/src/domain/reviewedState.ts`, with `reviewedState.test.ts` for each case. Both editors take the value they send from it. "Spec" below is `web/e2e-http/label-confirm.spec.ts`, which runs against a real server at 1366x768 and 1920x1080 and reads the stored state from the server.

| Point | Where | Proof |
| --- | --- | --- |
| 1. Only C and 불량 없음 confirm | `useBoxEdits.ts:262, 271`; `SegmentationEditor.tsx:307, 340, 389` | unit tests; spec 검출 a, 영역 a |
| 2. An edit leaves a confirmed photo confirmed | `useBoxEdits.ts:262`; `SegmentationEditor.tsx:346` | unit tests; spec 검출 c, 영역 b |
| 3. Undo and redo restore marks and state together | `useBoxEdits.ts:285-292`; `useMaskProposalHistory.ts:59` | unit tests with the history; spec 검출 c, 영역 b, 영역 g, "마지막 박스를 지우면…" |
| 4. C confirms, says so, opens the next photo | `DetectionEditor.tsx:589`; `SegmentationEditor.tsx:389`; `MaskCanvas.tsx:597` | spec 검출 a, 영역 a |
| 5. Leaving an unconfirmed photo says so; strip | `useLeftUnconfirmed.ts`; `DetectionEditor.tsx:332, 368, 773`; `SegmentationEditor.tsx:282, 362, 599` | spec 검출 b, 영역 b |
| 6. "+ 박스 추가" stores nothing by itself | `DetectionEditor.tsx:413-428` | spec 검출 f |
| 7. A key changes only a selected box | `DetectionEditor.tsx:223, 326, 528, 570` | spec 검출 d, 검출 e |
| 8. "다음 사진 ]", "이전 사진 [" | `DetectionEditor.tsx:956, 960` | seen in the captures. The area editor already had no arrow |
| 9. 불량 없음 on a reduced photo takes two presses | `web/src/components/useReducedPhoto.tsx`; `DetectionEditor.tsx:226, 605`; `SegmentationEditor.tsx:277, 370` | spec 검출 g, 영역 g |
| 10. C in the visible part of the key list | `KeyHelp.tsx:47, 65` | spec "단축키 목록의 보이는 줄에…" |
| 11. The bar 내가 맡은 확인 | no change was needed; point 1 is enough | `web/e2e-team/label-claim.spec.ts`: the bar stays through three boxes and ends at C |

Later decisions:

- The empty box list of a photo confirmed as 불량 없음 reads "불량 없음으로 확인한 사진입니다." (`DetectionEditor.tsx:1127`; spec 검출 c). The area editor has no sentence that asks for 불량 없음.
- A number key pressed right after drawing says "다음 박스의 종류는 '이물'입니다. 방금 그린 1번 박스는 '긁힘' 그대로입니다." (`DetectionEditor.tsx:570`; spec 검출 d).
- 불량 없음 never deletes marks. The box editor refuses while boxes exist (spec 검출 g). The area editor refuses and says how many areas there are (`SegmentationEditor.tsx:370`, `countAreas` in `web/src/domain/mask.ts`; spec 영역 b).

## 3. Behaviour chosen where the decision left room

- **Leaving line and C.** The line tells the person to open that photo again and has a button "3번 사진 열기". C never confirms a photo that is not on the screen.
- **Last mark deleted.** Deleting the last box or area of a confirmed photo turns it back to 확인 전, and the page says so. Undo brings both back. A photo without marks is confirmed only by 불량 없음.
- **Leaving line, how often.** It appears once for the same stored content while the editor is open, also when the person goes to another screen, and not for accounts that cannot label. If the boxes change afterwards it appears again, because the content is new.
- **Added box.** Turning it with `,` or `.` stores it, as moving does. C and 불량 없음 are refused while it is not stored, because the photo would be confirmed without a box that is on the screen. The confirmation of model proposals is refused for the same reason. After Enter it counts as just drawn.
- **Selected by the person** means a click on the box or its row, or Enter or Space on it. Reaching a box with Tab is not a selection. Delete and the turning keys follow the same rule as numbers and arrows and say "키로 1번 박스를 바꾸려면 먼저 그 박스나 목록의 줄을 클릭하십시오.".
- **Class chips with the mouse** work as before: they change the just-drawn box too, and the page now names the box.
- **C in the area editor** also saves strokes that are not saved yet. On a confirmed photo it acts only when such strokes exist.
- **A confirmation that fails to save** is not carried into a later edit (spec "저장하지 못한 확인은…").
- **C right after a stroke.** C pressed in the moment a stroke or a polygon ends saves and confirms that area too. An earlier commit of this branch did nothing there, because the page had not drawn the new state yet (spec "다각형을 닫자마자…").
- **100 %** means what the tool bar shows as 100 %. On this branch the bar rounds, so that is 99.5 % and more. With `fx-stage-1` the bar rounds down, and the rule becomes: a part of the photo was drawn from its original at 100 % or more (section 6).
- **Strip of the area editor** shows the word 영역 instead of a number, because the page does not know how many areas other photos have. The number in the refusal is the count of connected painted regions of each kind.
- **Rotated boxes.** The setting 방향 있음 was shown only while a confirmed photo had a rotated box. A photo with a freshly drawn box is no longer confirmed, so the setting would have disappeared. It now also shows while the selected box is rotated (`RotatedControls.tsx:112`).
- **미확인만.** C opens the next unconfirmed photo at once. The line "현재 사진 확인됨" and the button "다음 미확인 사진" are therefore no longer reached by saving.

## 4. Limits that need the server

- **Photos with a batch of model proposals.** The server refuses `reviewed: true` from a box save there (409 `prelabel_confirmation_required`). An edit or an undo on such a photo still turns a confirmed photo back to 확인 전, so point 2 does not hold for it.
- **Accepting a draft on a confirmed photo** still makes it 확인 전, because the server stores `reviewed: false` when a draft is accepted.

Both limits stay. Since the second half the page says so in one line at that moment (section 10).

## 5. Changed expectations of existing tests

<!-- expect -->
S244/S250: only C and 불량 없음 confirm. S247/S248: an added box is stored with Enter, and a key acts on a box only after the person selected it. S245: two presses on a reduced photo. No assertion about what the server stored was dropped: where a drawn mark counted as confirmed, the test now presses C and asserts the same as before. Most of these tests also check that the photo is 확인 전 until then; `label-drafts` and `label-timing` do not. The numbers are the old and the new line.

### `web/e2e/apply.spec.ts`

```diff
@@ -120 +120 @@ S244/S250
-  await expect(page.getByText('확인한 사진 11 / 14장')).toBeVisible();
+  await expect(page.getByText('확인한 사진 10 / 14장')).toBeVisible();
@@ -121,0 +122,5 @@ S244/S250
+  await expect(page.getByText('아직 확인하지 않음', { exact: true })).toBeVisible();
+  // 저장은 확인이 아니다. C로 확인하면 다음 사진이 열리므로 돌아와 상태를 본다.
+  await page.keyboard.press('c');
+  await expect(page.getByText('확인한 사진 11 / 14장')).toBeVisible();
+  await page.keyboard.press('[');
@@ -143 +148,5 @@ S244/S250
-  await expect(page.getByText('저장했습니다.')).toBeVisible();
+  await expect(page.getByText(/^14번 사진은 영역이 저장되었고 확인 전입니다/)).toBeVisible();
+  await expect(page.getByText('확인한 사진 11 / 14장')).toBeVisible();
+  await page.getByRole('button', { name: '14번 사진 열기' }).click();
+  await ready(page);
+  await page.keyboard.press('c');
```

### `web/e2e/assist.spec.ts`

```diff
@@ -51 +51 @@ S247/S248
-        await boxes.first().focus();
+        await boxes.first().click();
```

### `web/e2e/editor-history.spec.ts`

```diff
@@ -25,2 +25,4 @@ S247/S248
-  await page.getByRole('button', { name: '+ 박스 추가', exact: true }).click();
-  await page.getByRole('button', { name: '+ 박스 추가', exact: true }).click();
+  for (let i = 0; i < 2; i++) {
+    await page.getByRole('button', { name: '+ 박스 추가', exact: true }).click();
+    await page.keyboard.press('Enter');
+  }
```

### `web/e2e/editor-input.spec.ts`

```diff
@@ -16 +16 @@ S247/S248
-/** 새 박스를 하나 그리고(키보드 박스) 고른 채로 둔다 */
+/** 새 박스를 하나 추가해 Enter로 저장하고, 클릭해 고른 채로 둔다 (방금 놓은 박스는 키로 바뀌지 않는다) */
@@ -21,0 +22,3 @@ S247/S248
+  await page.keyboard.press('Enter');
+  await box.click();
+  await expect(box).toBeFocused();
@@ -106,0 +110,4 @@ S245
+  // 줄여 본 사진이라 한 번 더 눌러야 기록한다.
+  await page.keyboard.press('Shift+N');
+  await expect(page.locator('.reduced-photo')).toContainText('줄여 보고 있습니다');
+  await expect(position(page)).toHaveText('16 / 24');
@@ -111,0 +119,8 @@ S244/S250
+  // 박스를 그리고 떠난 15번 사진은 확인 전이고, 불량 없음으로 확인한 16번 사진만 확인됨이 되었다.
+  await expect(page.locator('.strip').getByRole('button', { name: /, 확인됨$/ })).toHaveCount(15);
+  const open = page.locator('.strip').getByRole('button', { name: /, 박스 1개, 확인 전$/ });
+  await expect(open).toHaveCount(1);
+  await open.click();
+  await expect(position(page)).toHaveText('15 / 24');
+  await expect(stage(page)).toHaveAttribute('aria-busy', 'false');
+  await page.keyboard.press('c');
@@ -357 +372 @@ S244/S250
-  // 편집기는 첫 미확인 사진에서 열린다. 저장하면 확인한 사진이 하나 는다.
+  // 편집기는 첫 미확인 사진에서 열린다. 획을 저장해도 확인한 사진의 수는 그대로다.
@@ -376,0 +392,7 @@ S244/S250
+  await expect(page.locator('.toast')).toContainText('영역이 저장되었고 확인 전입니다');
+  expect(await reviewed()).toBe(before);
+  // 그 사진을 다시 열고 C를 눌러야 확인한 사진이 하나 는다.
+  await page.locator('.toast').getByRole('button').click();
+  await expect(pos).toHaveText(first);
+  await expect(mask).toHaveAttribute('aria-busy', 'false');
+  await page.keyboard.press('c');
```

### `web/e2e/oriented.spec.ts`

```diff
@@ -35 +35 @@ S247/S248
-  await box.focus();
+  await box.click();
```

### `web/e2e/prelabel.spec.ts`

```diff
@@ -244,0 +245,2 @@ S245
+  await expect(page.locator('.reduced-photo')).toBeVisible();
+  await page.keyboard.press('Shift+N');
```

### `web/e2e-http/editor-history.spec.ts`

```diff
@@ -228,0 +229,7 @@ S244/S250
+  // 저장만으로는 확인한 사진이 되지 않는다. 확인하면 다음 사진이 열리므로 돌아온다.
+  await expect(examples).toContainText('지금은 0장입니다.');
+  await page.getByRole('button', { name: '사진 확인 완료', exact: true }).click();
+  await expect(page.locator('.nav-pos')).toHaveText('2 / 2');
+  await page.keyboard.press('[');
+  await expect(page.locator('.nav-pos')).toHaveText('1 / 2');
+  await expect(mask(page)).toHaveAttribute('aria-busy', 'false');
@@ -256,0 +264 @@ S247/S248
+    await page.keyboard.press('Enter');
@@ -260,0 +269,2 @@ S244/S250
+  await expect(examples).toContainText('지금은 0장입니다.');
+  await page.keyboard.press('c');
@@ -323 +333 @@ S244/S250
-test('마스크를 놓자마자 저장해도 마지막 획이 있는 상태로 확인된다', async ({ page }) => {
+test('마스크를 놓자마자 저장해도 마지막 획까지 저장되고, 확인은 C로 한다', async ({ page }) => {
@@ -337,0 +348,4 @@ S244/S250
+  await expect.poll(async () => (await photosOf(id))[0]!.maskClasses).toEqual(['긁힘']);
+  await expect(page.locator('.save-line')).toContainText('저장됨');
+  expect((await photosOf(id)).some((p) => p.reviewed)).toBe(false);
+  await page.keyboard.press('c');
@@ -341,2 +354,0 @@ S244/S250
-  await expect(page.locator('.save-line')).toContainText('저장됨');
-  await page.keyboard.press(']');
@@ -388,0 +401,4 @@ S244/S250
+  await expect.poll(async () => (await photosOf(id))[0]!.maskClasses).toEqual(['긁힘']);
+  await expect(page.locator('.save-line')).toContainText('저장됨');
+  expect((await photosOf(id)).some((p) => p.reviewed)).toBe(false);
+  await page.keyboard.press('c');
@@ -392 +407,0 @@ S244/S250
-  await expect(page.locator('.save-line')).toContainText('저장됨');
@@ -462 +477,5 @@ S244/S250
-    await page.keyboard.press('Control+s');
+    // 확인한 사진만 내려받는다. C로 확인하면 다음 사진이 열리므로 돌아온다.
+    await page.keyboard.press('c');
+    await expect(page.locator('.nav-pos')).toHaveText('2 / 2');
+    await page.keyboard.press('[');
+    await expect(page.locator('.nav-pos')).toHaveText('1 / 2');
@@ -533,0 +553 @@ S247/S248
+  await page.keyboard.press('Enter');
@@ -549,0 +570 @@ S247/S248
+  await page.keyboard.press('Enter');
@@ -573,0 +595 @@ S247/S248
+  await page.keyboard.press('Enter');
@@ -578 +600,3 @@ S247/S248, S244/S250
-  await expect.poll(async () => (await photosOf(id)).filter((p) => p.reviewed).length).toBe(1);
+  await page.keyboard.press('Enter');
+  const stored = async () => (await photosOf(id)).filter((p) => p.boxes?.length === 1).length;
+  await expect.poll(stored).toBe(1);
@@ -581 +605 @@ S244/S250
-  await expect.poll(async () => (await photosOf(id)).filter((p) => p.reviewed).length).toBe(2);
+  await expect.poll(stored).toBe(2);
@@ -582,0 +607,9 @@ S244/S250
+  const checked = async () => (await photosOf(id)).filter((p) => p.reviewed).length;
+  expect(await checked()).toBe(0);
+  await page.keyboard.press('c');
+  await expect.poll(checked).toBe(1);
+  await page.getByRole('button', { name: new RegExp('^' + first!) }).click();
+  await expect(page.locator('.nav-pos')).toHaveText('1 / 2');
+  await expect(page.locator('.stage')).toHaveAttribute('aria-busy', 'false');
+  await page.keyboard.press('c');
+  await expect.poll(checked).toBe(2);
@@ -587,0 +621 @@ S247/S248
+  await page.keyboard.press('Enter');
@@ -590 +624 @@ S244/S250
-  const first = saved.find((p) => p.reviewed)!;
+  const first = saved.find((p) => p.boxes?.length)!;
@@ -621,0 +656 @@ S247/S248
+    await page.keyboard.press('Enter');
@@ -622,0 +658,2 @@ S247/S248
+    // 방금 추가한 박스는 클릭해 고른 뒤에 Delete로 지운다.
+    if (key === 'Delete') await page.locator('.stage button.box').click();
@@ -669 +706 @@ S247/S248
-    if (task === 'detection')
+    if (task === 'detection') {
@@ -671 +708,2 @@ S247/S248
-    else {
+      await page.keyboard.press('Enter');
+    } else {
@@ -677,3 +715,3 @@ S244/S250
-    await expect(page.locator('.strip .flag')).toHaveCount(0);
-    await expect(page.getByText('현재 사진 확인됨', { exact: true })).toBeVisible();
-    await next.click();
+    await expect(page.getByText('현재 사진 확인됨', { exact: true })).toHaveCount(0);
+    // 저장은 확인이 아니다. C로 확인하면 다음 미확인 사진이 열리고, 확인한 사진은 목록에서 빠진다.
+    await page.keyboard.press('c');
@@ -680,0 +719 @@ S244/S250
+    await expect(page.locator('.strip .flag')).toHaveCount(0);
@@ -739,2 +778,4 @@ S247/S248
-    if (box) await addBox.click();
-    else await page.keyboard.press('Control+s');
+    if (box) {
+      await addBox.click();
+      await page.keyboard.press('Enter');
+    } else await page.keyboard.press('Control+s');
@@ -779,0 +821 @@ S247/S248
+  await page.keyboard.press('Enter');
@@ -908,0 +951,5 @@ S244/S250
+  await expect
+    .poll(async () => (await photosOf(id)).filter((p) => p.maskClasses?.includes('긁힘')))
+    .toHaveLength(1);
+  expect((await photosOf(id)).some((p) => p.reviewed)).toBe(false);
+  await page.keyboard.press('c');
```

### `web/e2e-http/journey.spec.ts`

```diff
@@ -1122,0 +1123 @@ S247/S248
+  await stage.getByRole('button', { name: /긁힘 박스/ }).click();
@@ -1177 +1178 @@ S247/S248
-  await stage.getByRole('button', { name: /긁힘 박스/ }).focus();
+  await stage.getByRole('button', { name: /긁힘 박스/ }).click();
```

### `web/e2e-http/label-drafts.spec.ts`

```diff
@@ -235 +235 @@ S244/S250
-  await page.keyboard.press('Control+s');
+  await page.keyboard.press('c');
```

### `web/e2e-http/label-timing.spec.ts`

```diff
@@ -136 +136 @@ S244/S250
-    await expect.poll(() => reviewed(id, ids[i]!), { intervals: [50] }).toBe(true);
+    await confirmDetection(page, t, id, ids[i]!);
@@ -361 +361 @@ S244/S250
-  await page.keyboard.press('Control+s');
+  await page.keyboard.press('c');
```

### `web/e2e-http/oriented.spec.ts`

```diff
@@ -14,0 +15 @@ S244/S250
+  reviewed: boolean;
@@ -90 +91 @@ S247/S248
-  await box.focus();
+  await box.click();
@@ -144,0 +146,4 @@ S244/S250
+  // 그린 것만으로는 확인되지 않는다. C로 확인해야 이 사진도 학습에 쓰인다.
+  expect((await list())[0]!.reviewed).toBe(false);
+  await page.keyboard.press('c');
+  await expect.poll(async () => (await list())[0]!.reviewed).toBe(true);
```

### `web/e2e-team/label-quality.spec.ts`

```diff
@@ -254,0 +255 @@ S247/S248
+    await labeller.keyboard.press('Enter');
@@ -258,0 +260,3 @@ S244/S250
+    // 박스를 저장해도 맡은 확인은 끝나지 않는다. C로 확인하면 끝난다.
+    await expect(release).toBeVisible();
+    await labeller.keyboard.press('c');
```
<!-- /expect -->

## 6. At the merge

**For every later branch:** a spec that draws a box or paints an area and then needs a confirmed photo has to press C. A spec that presses C, 사진 확인 완료, Shift+N or 불량 없음 as soon as a photo has opened has to wait 0.5 s first: the page counts only a press that began 0.4 s after the photo stood on the screen (section 11).

### Files that waiting branches also change

Compared again after the last round, with `git merge-tree` against the local head of every waiting branch. In files this branch changes, and apart from the two generated files, two branches conflict: `fx-secondlabel-1` in `MaskCanvas.tsx`, `SegmentationEditor.tsx` and `useBoxEdits.ts`, and `fx-sitetime-1` in one line of `useBoxEdits.ts` (both below).

Generated files: `web/src/api/generated.ts` conflicts with `au-copy-1`, `ds-simple-1`, `ft-labelask-1`, `fx-classboard-1`, `fx-evalinput-1`, `fx-evalsplit-1` and `fx-secondlabel-1`, and `src/renderer/services/generated/apiTypes.ts` with the same except `ds-simple-1`. Do not join them by hand; generate both again from the joined server.

| File | Branches | Overlap |
| --- | --- | --- |
| `web/e2e/prelabel.spec.ts` | `fx-evalsplit-1` | none: it adds three lines after line 84 |
| `web/e2e/oriented.spec.ts` | `fx-evalinput-1` (line 143) | none; line 35 here: `box.focus()` became `box.click()` |
| `web/e2e/apply.spec.ts` | `ft-resultcounts-1`, `au-copy-1`, `fx-startfolders-1` | none |
| `web/e2e-http/journey.spec.ts` | `ds-simple-1`, `ft-evalsheet-1`, `ft-resultcounts-1`, `ft-labelask-1`, `au-copy-1`, `fx-classboard-1`, `fx-secondlabel-1` | none |
| `web/e2e-http/oriented.spec.ts` | `ds-simple-1`, `ft-evalsheet-1`, `ft-resultcounts-1`, `au-copy-1` | none |
| `DetectionEditor.tsx` | `ft-labelask-1`, `fx-classboard-1`, `fx-secondlabel-1`, `fx-labelio-1` | merges clean; see below |
| `SegmentationEditor.tsx` | `ds-simple-1`, `ft-evalsheet-1`, `ft-resultcounts-1`, `ft-labelask-1`, `au-copy-1`, `fx-classboard-1`, `fx-labelio-1`, `fx-secondlabel-1` | conflict with `fx-secondlabel-1` only |
| `MaskCanvas.tsx` | `fx-secondlabel-1` | conflict in one line |
| `web/src/screens/access/ReviewAssignment.tsx` | `ft-labelask-1`, `fx-classboard-1`, `fx-labelio-1`, `fx-secondlabel-1` | merges clean: one import and the block that showed `M.noLongerMine` |
| `web/src/api/http/index.ts` (line 1074, and the new method `projectFound` after `getProject`) | many | merges clean |
| `web/src/api/types.ts` (one optional method after `getProject`) | many | merges clean |
| `backend/api/v2/detection.py` (lines 59-108) | `fx-evalsplit-1`, `ft-labelask-1`, `fx-classboard-1`, `fx-secondlabel-1`, `fx-labelio-1` | merges clean; no branch changes these lines |
| `backend/api/v2/label_drafts.py` (`decide_label_drafts` near line 974; `DraftEngine.device`) | `rc-astra-1`, `fx-secondlabel-1` | merges clean |
| `backend/api/v2/smartlabel.py` | `fx-secondlabel-1` | merges clean: two lines at `_refuse_while_busy` in `review_smart_proposal` |
| `web/src/messages.assist.ts` | `au-copy-1` | merges clean: two sentences in `drafts`; this branch changes `assist` |
| `web/src/api/hooks.ts` | `fx-evalsplit-1`, `ds-simple-1`, `au-copy-1`, `fx-secondlabel-1` and eight more | merges clean: `putSaved` and the two `onSuccess` of `useSaveAnnotation` and `useSaveMask` |
| `web/src/screens/data/useBoxEdits.ts` | `fx-sitetime-1`, `fx-secondlabel-1` | conflicts, see below |
| `web/e2e/label-drafts.spec.ts` | `au-copy-1` (line 244) | merges clean; one expected text here |
| `web/src/screens/StartScreen.tsx` | `ds-simple-1`, `ft-evalsheet-1`, `ft-resultcounts-1`, `au-copy-1`, `fx-secondlabel-1` | merges clean: one import and the line `useGoneKeeps(projects.data);` after `useProjects()` |
| `web/e2e/adopt.spec.ts` | `fx-secondcheck-1`, `ft-resultcounts-1`, `au-copy-1`, `fx-startfolders-1`, `fx-undokeys-1`, `fx-lowwindow-1` | merges clean: one wait before 불량 없음으로 저장 |
| `web/e2e-http/data-readiness.spec.ts` | `ds-simple-1` | merges clean: one wait before `Shift+N` |

Existing files changed here that no other waiting branch changes: `useMaskProposalHistory.ts`, `KeyHelp.tsx`, `RotatedControls.tsx` (all in `web/src/screens/data/`), `web/src/domain/mask.ts` and its test, `web/src/styles/editor.css`, `web/src/styles/editor-frame.css`, `AssistEditor.tsx`, `BoxExitGuard.tsx`, `RotatedParts.tsx`, `web/src/api/fake/labelDrafts.ts`, `backend/tests/test_api_v2_label_drafts.py`, and the specs `web/e2e/assist`, `web/e2e/editor-history`, `web/e2e/editor-input`, `web/e2e-http/editor-history`, `web/e2e-http/label-drafts`, `web/e2e-http/label-timing`, `web/e2e-team/label-quality`, `web/e2e-team/label-claim`, `web/e2e-http/assist`, and everything that came with `fx-proposals-1`. The hunks are in `git diff d07536ddf`.

### `fx-sitetime-1`

`useBoxEdits.ts`, imports: keep all three lines (`labelEdit`, `useAccount`, `siteText`). Its new `clockText` then stands alone.

### `fx-secondlabel-1`

- `MaskCanvas.tsx`, `rememberKey`: `removed.framed ? undefined : tools.viewKey({ width, height })`.
- `useBoxEdits.ts`, undo and redo: first its block that begins with `const refused = states.get(photoId)`, then this branch's `setLocal(photoId, { boxes, reviewed: reviewedAfter(…) })` in place of its `setLocal(photoId, res.value)`.
- `MaskCanvas.tsx`: its `disabled = held || removed.locked` also stops a press while it holds the marks. `onRefused` is then called, and `SegmentationEditor.tsx` says nothing, because `early` there is `null`: the reason is on the screen. The same holds in the box editor.
- `SegmentationEditor.tsx`, after `const drafts = …`: keep both blocks.
- `SegmentationEditor.tsx`, `saveStrokes`: keep this branch's call of `send` and its toast. Its sentence `Q.savedOpen` belongs to the case `awaits` with painted areas; without `awaits` this branch's three cases stand.
- `SegmentationEditor.tsx`, `markNoDefect`: first its `if (marksHeld) return toast(RM.decideFirst);`, then this branch's lines. Its guard `if (!checked) return;` goes into this branch's callback, which receives the stored mask: `if (!mask.reviewed) return;`. `confirmPhoto` (the key C) is new here and needs the same `marksHeld` line.
- While a second-label request is open, C, 불량 없음, a number key and an arrow key must not answer it or change a mark by themselves. That has to be looked at when both branches are in.
- `SegmentationEditor.tsx`, `markNoDefect` and `confirmPhoto`: the line `if (act.refused()) return;` (in `markNoDefect` in front of `reduced.pass()`) stays directly before the save.
- Its rule for "shown long enough" is 700 ms (`READ_FIRST`); this branch uses the 400 ms of the review page of an inspection (`MIN_DWELL_MS`). Two numbers for one question: choose one when both are in.
- Its `useSeenAtFullSize` and `useSecondPress` answer the same two questions as `useReducedPhoto` here. Both work side by side; one of them should go later.
- `ClaimEnded.tsx` replaces the sentence `M.noLongerMine` also for its kinds of claim. For an expert or a second check it still shows the old sentence, because the cause cannot be read there.

### `fx-proposals-1`

It is inside this branch since the merge 893cde6f5 and is not merged again. The five rules that stood here are built (section 14).

### `fx-stage-1`: "was this photo shown at 100 %?"

The question is answered in one function, `useSeenAtFull` in `web/src/components/useReducedPhoto.tsx`. Its only caller is `useReducedPhoto`, which each editor calls once. It reads the number in `data-zoom` of `.zs-viewport`, never the text of `.zs-zoom`. The bar of that branch shows the counted scale and rounds down: 99.6 % reads 99 %, and at a browser zoom of 50 % `data-zoom` 1 reads 50 %. The code here would still take both as full size and confirm 불량 없음 without the question. At the merge, in `useReducedPhoto.tsx`:

- `useSeenAtFull` and `useReducedPhoto` get the editor's `stageRef`. Two questions are then asked separately: was the photo seen at 100 %, and which number stands in the sentence.

  ```ts
  /** The share seen at 100 % at the moment the scale left the one the photo opened with */
  const openedShare = useRef(0);
  /** Seen at 100 %: more of the original than at the opening scale, or it stands at 100 % now. */
  const isFull = useCallback(() => {
    const now = stage.current?.values(1);
    const share = now?.shareSeenAtAskedScale?.share ?? 0;
    if (!now || now.originalNotSeen !== null || share === 0) return false;
    return share > openedShare.current || (now.scaleBrowserPixels ?? 0) >= 1;
  }, [stage]);
  /** The number for the sentence only. */
  const read = useCallback(() => stage.current?.values()?.scaleBrowserPixels ?? null, [stage]);
  ```

- What was seen at the opening scale must not count. A photo that opens partly in view at 100 %, the scale of the photo before, has a share above 0 after 0.4 s. Without `openedShare`, "사진 전체 보기" would make `note()` forget the opening scale, `isFull()` would be true, and 불량 없음 would confirm a reduced photo without the question. So `note()` keeps the share of the moment in which the scale leaves `opened.current`, before it sets `opened.current` to `null`. It keeps 0 when the photo did not open partly in view or came wholly into view at that scale. A new photo starts with 0. The test that shows it is `label-confirm.spec.ts` lines 468-477 (area editor).
- Every place that asks `isFull(read())` or `isFull(scale)` today asks `isFull()`. The old `isFull` with its number, and its comment about 99.6 %, go.
- `percent()` says the bar's number: `viewer.zoomValue(Math.floor(scale * 100 + 1e-3) / 100)`.
- `toFull` can use the stage's own way: `stage.current?.goTo(1)`.
- The observer of `data-zoom` stays as the signal to read again; the press reads by itself (`seenNow`).
- `partial()` (is a part of the photo outside the stage?) stays a question of its own. The share does not answer it. It reads the sizes of `.zs-viewport` and its content and should take the stage's own frame.
- "**100 %**" in section 3 of this report changes with it, as written there.

- `Toast.tsx` of that branch chooses the place of a passing notice itself and never puts it on a photo. The line for a dropped change already carries its mark `data-keep-clear`. The rule `.toasts { right: … }` in `editor.css` (section 15) has no effect any more then and can go.

`originalNotSeen === null` alone is not enough. It says `'not-loaded'` only after a part of the original has failed to load; while the original is still on its way it is `null`, like after it has been drawn. A scale of 1 with `originalNotSeen === null` would therefore count a photo above 2,048 px as seen while only its reduced copy is on the screen. The share counts only what has stood on the screen from the original for that branch's own time (`SEEN_MS`), so it is 0 until then. The arrival of the original does not change `data-zoom`; the press asks anew, so a question that is already open goes at the next press or change of zoom. An earlier version of this report had this wrong.

Three tests of `web/e2e-http/label-confirm.spec.ts` compare the text of the bar with the sentence of the question: they read the bar in lines 315, 459 and 947 (306, 446 and 680 at `6559b919b`). With `percent()` left as it is they fail wherever the two round differently; with the replacement they hold, because both texts come from one number.

Letters the two editors bind, all inside the editors:

| Editor | Keys |
| --- | --- |
| Both | `C` (also with a batch of proposals), `Shift+N`, `1`-`9`, `O`, `[`, `]`, `,`, `.`, and for drafts `A`, `Shift+A`, `X`, `F` |
| Box editor | `H` (direction of a rotated box), `Enter` and `Esc` for an added box; with a batch of proposals `A`, `R`, `E`, `N`, `P` |
| Area editor | `B`, `E`, `P`, `R`, `H` (tools), `G` (box to area), `Ctrl+S` |

New in this branch are only `C` in the area editor, `Enter` for an added box, and Shift with a drag in the box editor.

### Specs of other branches

`web/e2e-team/label-correction.spec.ts` (`ft-labelask-1`, `fx-classboard-1`, `fx-secondlabel-1`) draws and may need C. Run it after the merge. A spec that expects a new box to be rotated, a brush of the old size, the brush after a change of photo, or "아직 확인하지 않음" / "확인함" in the area editor has to change.

### Sentences that are no longer used

- `web/src/messages.ts`: `prev` and `next` with arrows (lines 790 and 791) and `exportUnreviewed` (line 2289).
- `web/src/messages.editor.ts`: `keys.classes` and `keys.maskSave`. `keys.proposalConfirm` was removed in section 14; no branch changes that file.

The new sentences are in `web/src/messages.labeledit.ts`.

### Manual pages to change

Other branches change these files, so nothing was edited.

- `docs/manual/quality.md:143` says that editing a box after accepting it saves the photo as confirmed. That is no longer true.
- `docs/manual/quality.md:49` and `docs/manual/labelling-guide.md:47`: add that drawing does not confirm, that C does, and that 불량 없음 takes two presses on a reduced photo.
- `docs/manual/quality.md:89-99` (keys): C, the number keys, and Enter and Esc for an added box.
- `docs/manual/quality.md:112`: 저장 and `Ctrl+S` do not confirm.
- `docs/manual/quality.md:218`: the question about a reduced photo on photos without a proposal.
- C on a photo with pre-drawn boxes now also opens the next photo (section 14), and a box drawn while the page cannot take it is named until 확인 (section 15).
- New in the second half: Shift with a drag, the rectangle by two clicks, the tool and zoom that stay, upright as the first shape, and what happens to boxes of a removed kind.

## 7. Left for later

Other writers of `reviewed`, all unchanged:

| Where | What it sets |
| --- | --- |
| `backend/api/v2/detection.py:73` (box save) | the value of the page |
| `backend/api/v2/segmentation.py`, `put_mask` | the value of the page; false when the strokes leave the mask empty |
| `backend/api/v2/segmentation.py`, `imported` | true for an imported LabelMe annotation |
| `backend/api/v2/labelme.py:68` | true |
| `backend/api/v2/routes.py:1092` (upload) | false; true for a folder taken as good and for a photo with a paired LabelMe file |
| `backend/api/v2/routes.py:1503` (`_review_label`) | whether the label was confirmed |
| `backend/api/v2/routes.py:3592` (index again) | false |
| `backend/api/v2/prelabel.py:653, 659` | false on accept and add, true on confirm |
| `backend/api/v2/label_drafts.py:977` | false on accept, also on a confirmed photo |
| `backend/api/v2/smartlabel.py:295` | false on accept |
| `backend/api/v2/label_quality.py:454` | false on reject |
| `backend/api/v2/label_exchange.py:583-839` | the option of the import; false for incomplete rows |
| `backend/assistant` (label import, photo edits) | the value in the request the person approved |

Also seen:

- 불량 없음 after "100%로 보기" is accepted although only the middle of a large photo was on the screen. That is the decision as written; it does not prove that the whole photo was looked at.
- `web/e2e-http/label-timing.spec.ts` runs only on request. Its methods `pads-hand` and `seg-assist` failed on the base as well (`pads-hand` now and then, section 12), because the spec draws before the photo has loaded.
- `maskClasses` in the server's photo list keeps the kinds of a mask that was erased completely. The page therefore decides from `defectPixels`.

- The photo list with its filters (`web/src/messages.photowork.ts`) still says 확인함. That is another screen.
- In area projects a stored area has no field for its origin, so an accepted draft area cannot stay marked as a draft, and the counter of accepted drafts does not follow an undo there.
- Boxes accepted from 보조 도구 carry no origin. That tool is used by a person for each box, so they count as drawn.
- The origin of a box is stored and is not part of the server's answer to the page.
- When another person has changed the same photo, unsaved boxes are still dropped with the message of the conflict, as before. Only boxes of a kind that is gone are carried over.
- In a photo with a batch of proposals a box added by hand cannot be undone, and the confirmation ends the undo history. Both are older than this branch.
- After C the next photo of the project opens without being taken over. The offer "다음 대기 사진 열기" is therefore seen when a person returns to the ended photo, at the last photo and when a claim ran out.

## 8. What was run (first half)

The head of the code is `dca96054d`; only this report comes after it.

| What | Where | Commit | Result |
| --- | --- | --- | --- |
| Lint, format, type check, production build | development server | `dca96054d` | clean |
| All unit tests of `web` | development server | `dca96054d` | 2,063 passed in 207 files |
| Whole suite `web/e2e` | hosted, run 51429404162 | `dca96054d` | 496 passed, 53 skipped, 1 failed: `training-state.spec.ts` line 158, the known failure of the hosted machines |
| `web/e2e-http`: label-confirm, label-drafts, assist | development server | `dca96054d` | 32 passed, 4 skipped |
| `web/e2e-http`: editor-history, input-upgrade | development server | `dca96054d` | 37 passed |
| `web/e2e-http`: apply, data-readiness, prelabel | development server | `dca96054d` | 13 passed |
| `web/e2e-http`: region, review-state; lifecycle, folders | development server | `dca96054d` | 10 passed; 28 passed |
| `web/e2e-http/journey.spec.ts`, the detection journey | development server | `dca96054d` | 1 passed |
| `web/e2e-http/oriented.spec.ts`, with training | development server | the state just before `b0c1cbee1` | 1 passed; not repeated after `dca96054d` |
| `web/e2e-team`: label-claim, label-quality, roles | development server | `b0c1cbee1` | 13 passed; not repeated after `dca96054d` |
| `web/e2e-http/label-timing.spec.ts`, method `seg-hand` | development server | the content of `dca96054d` without its new test | 3 runs of 8 photos passed |

An earlier hosted run of ten `web/e2e-http` specs (run 51417862321, commit `195fcb1e2`) had 97 passed and 5 failed. Four were expectations of the old behaviour, changed in section 5. The fifth is the journey "이상 영역 찾기", whose training never ends on the hosted machines; it was not run on the development server.

The rest of `web/e2e-http` and `web/e2e-team` was not run. No backend test was run, because no server file changed.

## 9. What was looked at (first half)

Synthetic photos of 2400x1800, larger than the stage, on the development server at 1366x768 and 1920x1080. The captures are not in the repository. They were taken before the last two code changes (the rotated-box setting and C right after a stroke), which change no layout.

- **Both editors, five photos.** Photo 1 was marked and confirmed with C. Photo 2 was marked and left without confirming: the leaving line appeared, the strip showed the number (or 영역) without a tick, and the button led back to it. Photo 3 was confirmed with 불량 없음 after the question and "100%로 보기", photo 4 with two presses, photo 5 with C. The strip and the count agreed at each step.
- **Box editor.** The two sentences for the number key, the dashed box of "+ 박스 추가" with its explanation, the list of keys with C in the first row, and the sentence of a photo confirmed as 불량 없음.
- **Bar 내가 맡은 확인.** After the first box it still read 내가 맡은 확인 with 맡기 해제. After C it said that the check of this photo had ended.
- **Seen and left as it is.** The question about the reduced photo covers the lower left of the photo, where the other notices of the stage stand too. "100%로 보기" removes it.

## 10. Second half

Line numbers are those of the head of this branch. "Tools spec" is `web/e2e-http/label-tools.spec.ts`: it runs against a real server at 1366x768 and 1920x1080 and reads the stored values from the server.

### The repair after the examination (commit `4b562f4e3`)

A question about a reduced photo is answered only by a separate act: the key or button of the first press is released, and the question has stood for 1 second. One act confirms one photo only, so the second click of a double click (within 500 ms) or a held key does nothing on the next photo. Two quick clicks at different places (more than 24 px apart) are two acts, so a person who picks thumbnails and confirms them quickly loses no confirmation. Code: `web/src/components/personAct.ts`, `useReducedPhoto.tsx`. Proof: six tests in `label-confirm.spec.ts`, three for each editor, which fail with the rule switched off.

### The points

| Row | What a person gets | Where | Proof |
| --- | --- | --- | --- |
| S252 | A box from an accepted draft keeps `origin: "draft"` until a person changes position, size or kind. The counter of accepted drafts goes down with an undo and up again with a redo | `detection.py:59-108`, `label_drafts.py:974`; `api/http/index.ts:1074` | `test_accepted_draft_keeps_its_origin_until_a_person_changes_the_box`: through the route, accept, undo, accept again, edit |
| S256 | The rectangle takes two clicks or a drag. After the first click the hint asks for the opposite corner | `MaskCanvas.tsx:586, 758` | tools spec "사각형은 두 번…" |
| S257 | On a box whose shorter side is below 40 screen px the grips and the name stand outside; a drag inside moves it | `RotatedParts.tsx:22`; `editor.css:173` | tools spec "작은 박스 16 px", fitted and at 100 % |
| S258 | Shift with a drag draws a new box anywhere. The first plain drag inside a box says so once for each opening of the editor; the key list has a row | `DetectionEditor.tsx:486, 550`; `KeyHelp.tsx` | tools spec "겹친 불량…" |
| S259 | New boxes are upright unless more than half of the confirmed boxes are rotated. A person's choice holds for that account and project. The warning about a mixture stands under the choice of the shape | `boxShape.ts`; `personChoice.ts`; `DetectionEditor.tsx:157`; `RotatedControls.tsx:61` | unit tests; tools spec "새 박스는 축 정렬이고…" |
| S261 | See "Kinds that change" below | `useBoxEdits.ts:164-304`; `boxKinds.ts`; `boxKeep.ts`; `KindGone.tsx` | unit tests; tools spec "이름이 바뀐 종류…", "없어진 종류…", "저장된 박스가 없던…" |
| Own list (a) | Letter keys of the area editor act after a click on a tool, a slider or a check box. Text fields and dialogs keep their keys. Esc drops an open shape wherever the focus stands | `DetectionEditor.tsx:101` (`isTyping`); `MaskCanvas.tsx:611-644` | tools spec "영역 편집기의 도구…", "사각형은…" |
| Own list (b) | C and 불량 없음 while the photo loads: "사진을 불러오는 중입니다. 사진이 나온 뒤 다시 누르십시오." | `DetectionEditor.tsx:664, 684`; `SegmentationEditor.tsx:397, 419` | tools spec "사진을 불러오는 동안…" |
| Own list (c) | Both editors say 확인됨 and 확인 전 | `SegmentationEditor.tsx:475` | `label-confirm.spec.ts`, `apply.spec.ts` |
| Limits of section 4 | See "Confirmed photos that open again" below | `DetectionEditor.tsx:342, 417`; `SegmentationEditor.tsx:164, 286, 371` | `web/e2e/prelabel.spec.ts` "사전 박스가 있는 확인한 사진은…"; tools spec "확인한 사진에서 초안을…" |
| S270 | Tool and zoom stay from photo to photo while the area editor is open | `useMaskTools.ts:34-48`; `MaskCanvas.tsx:832` | tools spec "영역 편집기의 도구…" |
| S271 | Choosing another tool says "마치지 않은 도형을 지웠습니다. 되돌리기를 누르면 이어서 그릴 수 있습니다." Undo brings tool and corners back and Enter closes the shape | `MaskCanvas.tsx:384, 475` | tools spec "사각형은…" |
| S272 | The brush starts at 8 px and the last size is remembered | `useMaskTools.ts:11-22` | unit test; tools spec "영역 편집기의 도구…" |
| S273 | Without the engine the help tool says so when it is chosen. Its text stands under the photo | `AssistEditor.tsx:71, 373` | tools spec "보조 도구가 없는…" |
| S275 | A drag of less than 3 screen px says once for each photo why nothing was drawn | `DetectionEditor.tsx:577`; `MaskCanvas.tsx:555` | tools spec "너무 짧게…" |
| S278 | The bar of an ended claim is seen only while its photo is open, names one cause and offers the next waiting photo beside "오늘로" | `ClaimEnded.tsx`; `openPhoto.ts` | `web/e2e-team/label-claim.spec.ts`, second test |

Nothing of the ranks 1 to 3 is left out.

### Numbers that were chosen

- **40 px, small box.** A grip reaches 12 px inwards from each edge. Below 40 px less than 16 px would be left between two of them to take hold of the box.
- **8 px, first brush.** In original pixels. The small defects of the task are 4 to 20 px wide, so one stroke covers most of them without covering much good surface. On a photo so small that 8 px is a large part of it the brush starts smaller, at least 3 px. The last size is remembered for the account and the project in this browser.
- **3 px, shortest drag.** The box editor had this limit before and said nothing. The area editor now uses the same one.
- **More than half**, for "most confirmed boxes are rotated". With half and half new boxes are upright.

### Kinds that change while a person draws (S261)

- **Renamed, and the page can know it:** a stored box has the new name in the place of the old one. The unsaved boxes take the new name and are saved, and the page says "종류 '긁힘'의 이름이 '스크래치'로 바뀌어…".
- **Renamed, but no stored box shows it:** the list differs in one place only. That is a guess, so the page offers the new name and the person decides.
- **Removed:** the box stays, a panel at the top of the side column names the kind and asks for another. C is refused with the reason. On another photo the save line has a button that leads back.
- **Leaving:** the boxes are kept in this browser for the account and the project, also over a reload, and stand on the photo when it is opened again. The page says so and does not ask whether to discard them.
- Until the kind is chosen nothing of that photo is saved, also not the other boxes, and the sentence says that.

### Confirmed photos that open again

The page says "3번 사진이 확인 전으로 바뀌었습니다. 내용을 보고 다시 확인하십시오." when

- a photo with a batch of proposals is edited after its confirmation, or an undo leads back to a step that was confirmed. The server stores 확인 전 there, so the undo does not restore the confirmation;
- an undo leads to a step before the confirmation, in both editors;
- a draft or a proposal of 보조 도구 is accepted on a confirmed photo. The sentence then names the draft or the proposal as the reason.

For the last deleted mark the page said it already: `L.emptiedConfirmed` for boxes and `S.emptyMask` for areas.

### Behaviour chosen where the decision left room

- **A new box is stored as rotated only** when the person chose 회전 박스 or most confirmed boxes are rotated. It then starts at 0° or −90° and is turned. Before, the page sent no word about the rotation of an upright box, and the server kept an old 0°; it now sends `rotated: null`.
- **The zoom that stays and 불량 없음.** With S270 a photo can open at 100 % with only its middle in view. That zoom does not count as "seen at 100 %". The first press asks "사진의 일부만 보고 있습니다…" and offers "사진 전체 보기". Without this, S270 would have taken away the second press of S245.
- **Buttons while the photo loads.** 사진 확인 완료 and 불량 없음 look unavailable and carry `aria-disabled`, but a press still says that the photo is loading.
- **Zoom and photo size.** A photo of another size opens fitted, because the same zoom would show another part.
- **Moving the photo** with the middle button or Space no longer drops an open outline.
- **Shift on the round grip** of a rotated box still turns in steps of 15°, and while a proposal is edited Shift does not draw.
- **Ended claim, other tasks.** For classification and for expert and second checks the old sentence stays, because the page cannot read one cause there.

### Changed expectations of existing tests in this half

| Spec | Old | New | Why |
| --- | --- | --- | --- |
| `web/e2e/apply.spec.ts` | `'아직 확인하지 않음'` twice, `'확인함'` once | `'확인 전'`, `'확인됨'` | one word in both editors |
| `web/e2e/label-drafts.spec.ts` | `'아직 확인하지 않음'` | `'확인 전'` | same |
| `web/e2e/apply.spec.ts` (line 54), `web/e2e/label-drafts.spec.ts` (line 181) | the state is looked for as a part of a text | `exact: true` | stricter: "확인 전" also stands inside longer sentences |
| `web/e2e-http/label-confirm.spec.ts`, helper `none` | the button named exactly 불량 없음 | a button whose name starts with 불량 없음 | the helper now serves both editors, and the area editor's button reads 불량 없음으로 저장 |
| `web/e2e-http/label-confirm.spec.ts` | `'아직 확인하지 않음'` twice | `'확인 전'` | same |
| `web/e2e-http/label-confirm.spec.ts`, 영역 g | the next photo opens fitted and asks about the reduced photo | it opens at 100 %, asks about the part in view, then fitted about the reduced photo | S270 |
| `web/e2e-http/label-confirm.spec.ts`, 검출 g and 영역 g | second press at once | second press 1.1 s after the question | repair after the examination |
| `web/e2e/editor-input.spec.ts`, `web/e2e/prelabel.spec.ts` | second `Shift+N` at once | after 1.1 s | same |
| `web/e2e-team/label-quality.spec.ts` | `'확인이 끝났거나 맡은 사람이 바뀌었습니다.'` | `'이 사진의 확인이 끝났습니다.'` | S278 |
| `web/e2e-team/label-claim.spec.ts` | the bar does not contain `'내가 맡은 확인'` | there is no bar, because C opened the next photo | S278 |
| `web/e2e-http/assist.spec.ts`, "보조 도구를 기다리거나…" | the test server has no engine and the tool can be used until the first box | the test answers `label-drafts/engines` with `sam`; the assertions are unchanged | S273 |
| `web/src/api/fake/labelDrafts.ts` (test data) | the fake server has no outline engine | it has `sam`, because its help tool always worked | S273 |
| `web/e2e-http/journey.spec.ts`, detection journey | ten clicks on 불량 없음, each as soon as the count has changed | 0.6 s between them; the counts are unchanged | repair after the examination: two presses on one button within 0.5 s are a double click |
| `web/e2e-http/label-timing.spec.ts` | a comment | a comment | S270 |

### What was run in this half

The last commit with code is `2903e5426`; only this report comes after it.

| What | Where | Commit | Result |
| --- | --- | --- | --- |
| Lint, type check, unit tests, build | hosted, run 51458346497 | `2903e5426` | passed |
| Whole suite `web/e2e` | hosted, run 51463311612 | `2903e5426` | 497 passed, 53 skipped, 1 failed: `training-state.spec.ts` line 158, the known failure of the hosted machines; six repeats passed on the development server at `1c23def43` |
| `web/e2e-http`: label-tools, label-confirm, editor-history, label-drafts, assist, viewer, data-readiness, input-upgrade | hosted, run 51460496911 | `2903e5426` | 110 passed, 4 skipped |
| `label-confirm.spec.ts`; `journey.spec.ts`, the detection journey | development server | the content of `2903e5426` | 31 passed; 1 passed |
| Whole suite `web/e2e-team` | hosted, run 51455562169 | `21a1b4b73` | 79 passed, 2 skipped, 1 failed: `admin-setup.spec.ts` line 560, known (pretrained files are switched off there) |
| `editor-history.spec.ts`; `oriented.spec.ts` with training | development server | after `21a1b4b73`, before the change of the double-click rule | 32 passed; 2 passed |
| 18 specs of `web/e2e-http` | hosted, run 51448611065 | `1c23def43` | 157 passed, 4 skipped, 6 failed; see below |
| Whole suite `web/e2e` | hosted, run 51447381230 | `524121281` | the same result as the last one |
| `test_api_v2_label_drafts.py`; `test_api_v2_detection.py`; the tests of pre-labels, 보조 도구 and nested import | development server | `16c12e0d5`, the last commit with server code | 14, 21 and 20 passed |
| `label-confirm.spec.ts` with the rule of the repair switched off | development server | `4b562f4e3` | its six new tests fail, as they should |

The six failures of run 51448611065:

- Three in `editor-history.spec.ts`: the confirm buttons looked ready while a photo was loading, and a press then only got the message. Repaired in the code with `aria-disabled`; the spec is unchanged and passes.
- The detection journey: ten quick clicks on one button. The spec now waits 0.6 s between them. The search for the cause also showed that quick clicks at different places were counted as one act; that is repaired in the code.
- `oriented.spec.ts` line 248, the place of a number in the chart of a training result. It depends on the model trained in the run and fails at the same assertion in hosted runs of other branches. It passed on the development server.
- The journey "이상 영역 찾기": its training never ends on the hosted machines. It was not run on the development server.

Not run: the other specs of `web/e2e-http`, the rest of the backend suite, and `web/e2e-team` after `21a1b4b73`. The code changed after that commit only in the double-click rule and the look of the two confirm buttons.

### What was looked at in this half

Synthetic photos of 2400x1800 on the development server, at 1366x768 and 1920x1080. The captures are not in the repository. Seen at both sizes: a small box fitted and at 100 %, a box inside a box, the lines about Shift, about a short drag, about a photo that opened again and about a dropped outline, the warning about a mixture, the panel of a removed kind on its photo and the save line on another one, the key list, the hint for the second corner, the question about a part of the photo, the help tool without its engine, and the bar of an ended claim.

Changed after the look: the question about a part of the photo ran under the overview map and now stands beside it; the links of the claim bar stood 5 px above its text; Esc and Enter did not reach an outline that undo had brought back; the sentence about a removed kind counted one box although nothing of the photo was saved.

Seen and left: on a very small box the name of a neighbouring box can cover one of its grips. The other three stay free, and arrow keys with Ctrl change the size too.

## 11. The repair after the examination of the second half

### What changed

| Point | What a person gets | Where | Proof |
| --- | --- | --- | --- |
| 1 | A photo is confirmed only by a press that began 0.4 s after the photo stood on the screen, however long it is held. This holds for C, 사진 확인 완료, Shift+N and 불량 없음 in both editors. The time is `MIN_DWELL_MS` of the review page of an inspection, imported. A press that is not taken says "사진이 방금 바뀌어 이 누름은 세지 않았습니다. 사진을 본 뒤 다시 누르십시오." | `useOneConfirmPerAct` and `refusal` in `useReducedPhoto.tsx`; `presses` in `personAct.ts`; both editors | unit tests in `personAct.test.ts`; `label-confirm.spec.ts`, for each editor: "다음 사진이 나오기 전에 시작한 누름은…", "다음 사진이 나오자마자 누른 C와 Shift+N은…", and the two double-click tests, which now also expect the sentence |
| 2 | Boxes kept in the browser: a stored box that a colleague deleted stays deleted, and a photo that changed is 확인 전. Kept boxes of a photo that is gone are removed; those of a project that is gone after seven days (section 12) | `restoreKept`, `keptProjects`, `projectFound`, `projectNotFound` in `boxKeep.ts`; `useBoxEdits.ts`; `useGoneKeeps.ts`; one line in `StartScreen.tsx` | unit test "사진이 바뀌었으면 저장하지 못한 박스만…"; `label-tools.spec.ts` "…다른 사람이 지운 박스는…" (twice: changed while the person was away, and before the kind is asked) and "없어진 사진에 남긴 박스는 지우고…" |
| 5 | A photo that opened partly in view and is now whole on the screen at 100 % or more counts as seen | `note()` in `useSeenAtFull` | `label-confirm.spec.ts` "일부만 보이며 열린 사진도…" |

Each new test fails without its repair. This was run on the development server with the repair taken out: for point 1 two unit tests and four browser tests in each editor, for point 2 the unit test and all three browser tests (removal of photos and of projects separately), for point 5 its test.

### Behaviour chosen where the points left room

- **When the clock starts.** At the first painted frame in which the photo itself is on the screen; in the area editor its areas must have been read too. This holds also for a photo that is loaded again after a failure and for one opened with 보조 도구 on (section 12). Reading the same photo again does not start it anew.
- **When the sentence comes.** Once for each physical press, so a person who clicks on without a pause sees it at the first click that does not count and at each one after it. A held key says it once, also when the line has disappeared in the meantime. A second click that still falls on the same photo says nothing: that act has confirmed the photo, and "사진이 방금 바뀌어" would be false.
- **Other reasons come first.** A press while the photo loads says that it is loading. A press that could do nothing anyway (boxes under 불량 없음, an open outline, a photo already confirmed) keeps its old answer. In the area editor the second click of a double click on 사진 확인 완료 can fall on the same button of a photo without areas; it is unavailable there and says nothing.
- **An early press does not raise the question** about a reduced photo and does not answer it.
- **Gone photos and projects.** The list alone is not enough: it can be an earlier one, and the server leaves out projects whose settings it cannot read for a moment. So the page asks the server again. The boxes of a photo go when the photo is not in the complete list of its project. The boxes of a project go only when the server has not found the project for seven days, because its "not found" also stands for a project it cannot open at the moment: settings that cannot be read, maintenance, a conflict. Photos are checked when their project is opened, projects on 오늘.
- **A project the account may no longer open** gets the same answer from the server as a deleted one, on purpose. Its kept boxes therefore go after the same seven days. If the account gets the project back within that time, they are shown again.

### Changed expectations of existing tests

All are one added wait of 0.5 s between the opening of a photo and the press that confirms it. No assertion was changed or removed.

| Spec | Places |
| --- | --- |
| `web/e2e-http/label-confirm.spec.ts` | after opening the editor, and in 9 places on a photo that has just opened. The two double-click tests also expect the sentence; the held Enter is held for 4.5 s |
| `web/e2e-http/editor-history.spec.ts` | 11 |
| `web/e2e-http/data-readiness.spec.ts`, `web/e2e-http/journey.spec.ts` (detection journey), `web/e2e-http/label-drafts.spec.ts` | 1 each |
| `web/e2e/editor-input.spec.ts` | 3 |
| `web/e2e/apply.spec.ts` | 2 |
| `web/e2e/adopt.spec.ts`, `web/e2e/prelabel.spec.ts` | 1 each |

`web/e2e-http/label-timing.spec.ts` runs only on request. It needed the same wait; see section 12.

### What was run

The last commit that changes the page is `140ac4584`. After it only specs and this report changed; the last spec commit is `b5dbf2a22`.

| What | Where | Commit | Result |
| --- | --- | --- | --- |
| Lint, type check, unit tests, build | hosted, run 51499320459 | `b5dbf2a22` | passed |
| Whole suite `web/e2e` | hosted, run 51493233692 | `140ac4584` | 497 passed, 53 skipped, 1 failed: `training-state.spec.ts` line 158, the known failure of the hosted machines; this file passes on the development server (5 passed) |
| `web/e2e-http`: label-confirm, label-tools, editor-history, data-readiness, input-upgrade, label-drafts, assist, prelabel, journey | hosted, run 51494271684 | `22e7d2825` | 134 passed, 4 skipped, 2 failed; see below |
| `editor-history.spec.ts` again | hosted, run 51498623106 | `b5dbf2a22` | 32 passed |
| `oriented.spec.ts` with training; detection journey | development server | after `140ac4584` | 2 passed; 1 passed |
| `web/e2e-team`: label-claim, label-quality | development server | after `140ac4584` | 3 passed |

The two failures of run 51494271684:

- The area half of "미확인만에서 확인하면…" in `editor-history.spec.ts` paints, saves and presses C within 0.4 s of the opening. The refused press showed the new sentence each time (10 of 12 repeats on the development server). The spec now waits in this place and in three others of the same kind; 48 repeats passed.
- The journey "이상 영역 찾기": its training never ends on the hosted machines. It was not run on the development server.

Not run: the other specs of `web/e2e-http`. The backend suite and `web/e2e-team` were run as a whole by the coordinator at `6559b919b`; no server file changed since.

### What was looked at

The new sentence in both editors at 1366x768 and 1920x1080, after a real double click on 불량 없음. It stands in one line at the lower right and covers neither the photo's buttons nor the confirm button. At 1366x768 it covers part of the help text below the box list for the 3 seconds it is shown. The captures are not in the repository.

## 12. The repair after the examination of `17f1719f1`

### What changed

| Point | What a person gets | Where | Commit | Proof |
| --- | --- | --- | --- | --- |
| 1 | The 0.4 s run from the moment the photo itself is on the screen, also after "사진 다시 불러오기" and after 보조 도구 was on and is switched off. Before, a press 50 ms after the photo appeared confirmed it in both cases | `ready: image.ready` in `DetectionEditor.tsx`, `ready: !waiting` in `SegmentationEditor.tsx`. `loading` stays for the notice and the buttons | `3815ce233` | `label-confirm.spec.ts`, for each editor: "받지 못해 다시 불러온 사진도…" and "보조 도구를 켠 채 열고 끈 사진도…". Each presses 50 ms after the photo appears: not confirmed, the sentence is shown, the same press after the minimum confirms |
| 2 | Boxes kept for a project stay for seven days after the first "not found" and are not shown meanwhile. When the project is found again the note goes and the boxes are there | `GONE_AFTER_MS`, `projectFound`, `projectNotFound` in `boxKeep.ts`; `useGoneKeeps.ts`; the new method `projectFound` in `web/src/api/http/index.ts`, which asks for the project only and not for its running job | `06c835878` | `label-tools.spec.ts` "없어진 사진에 남긴 박스는 지우고, 프로젝트는 일주일 뒤에도 찾지 못할 때만 지운다"; unit tests in `projectFound.test.ts` |
| 3 | A change of a stored box that is dropped is said, and nothing is sent when no box is added, so the colleague's boxes and confirmation stay | `restoreKept` in `boxKeep.ts` answers `added` and `lost`; `carryOver` and the restoring effect in `useBoxEdits.ts`; `storedDropped` in `messages.labeledit.ts` | `874518bea` | `label-tools.spec.ts` "화면을 떠난 사이에…저장된 박스를 고친 것만 남으면…", "열어 둔 사이에…" (the same) and "저장된 박스를 고치고 새 박스도 그렸으면…"; all three read the server afterwards. Unit test "저장된 박스를 고치거나 지운 것이…" |
| 4 | This report: "seen at 100 %" for `fx-stage-1` uses the share | section 6 | this commit | |

Each new browser test and the unit test of `projectFound` were seen failing on the development server with the repair taken out. For point 3 the open page then said "저장됨", as the examiner had measured.

### Behaviour chosen where the points left room

- **When the sentence of point 3 comes.** It says "이 사진", and a kept photo is often not the one that opens first. So it belongs to that photo; section 13 says how it is shown now. On a page that stays open and has nothing to add, the usual notice of a conflict comes in the save line instead.
- **What counts as a dropped change.** A stored box that the person moved, gave another kind or deleted, and that the server does not have in the person's version. If both did the same, nothing is said.

### Changed expectations of existing tests

A wait of 0.5 s before the press: 1 place in `web/e2e-http/assist.spec.ts`, 3 in `web/e2e-http/label-timing.spec.ts` (`3815ce233`, `d02247f06`). The wall time that the timing spec prints is therefore 0.5 s longer for each photo; its counts of clicks and keys and its estimate do not change. The test about gone photos and projects has a new name, and its project part expects the seven days.

### What was run

The last commit that changes the page is `874518bea`; `d02247f06` changes only `label-timing.spec.ts`.

| What | Where | Commit | Result |
| --- | --- | --- | --- |
| Lint, type check, unit tests, build | hosted, run 51507596691 | `874518bea` | passed |
| `web/e2e-http`: label-confirm, label-tools, assist, editor-history | hosted, run 51507976439 | `874518bea` | 102 passed, 4 skipped: the tests of `assist.spec.ts` that need the separate engine |
| `web/e2e-http/photo-work.spec.ts` alone | hosted, run 51509496582; development server | `d02247f06`; `874518bea` | 22 passed; 22 passed |
| Whole suite `web/e2e` | hosted, run 51510114300 | `d02247f06` | 497 passed, 53 skipped, 1 failed: `training-state.spec.ts` line 158, the known failure of the hosted machines |
| `label-timing.spec.ts`, 8 photos: `seg-hand`, `seg-convert`, `pads-hand` | development server | `d02247f06` | the first two passed. `seg-hand` failed before the added wait. `pads-hand` failed in line 135, where it waits for "저장됨" after drawing and before any confirmation. It fails now and then, on the base as well (1 of 3 runs on both, measured by the examiner) |

**The waits in `assist.spec.ts` line 124 and `label-timing.spec.ts` line 416 have run nowhere:** they stand in tests that need the separate engine, which neither the hosted machines nor the test environment of the development server has.

Not run: the other methods of `label-timing.spec.ts`, the other specs of `web/e2e-http`, `web/e2e-team` and the backend suite. No server file changed.

### What was looked at

The new sentence at 1366x768 and 1920x1080, then still a passing notice; section 13 has the look of its present form. The notice of a conflict on the open page was looked at too; there the message about the changed kind stands over its last line for the rest of its 3 seconds. The captures are not in the repository.

## 13. The repair after the examination of `6cae64965`

### What changed

The sentence about a dropped change was a passing notice, and its record went in the moment it was said. It could be replaced after 45 ms, be over before a slow photo appeared, or never come. Now (commit `fcaad28f5`):

- **It is a line at the save line of the side column**, for the photo it is about, with the button 확인. It is shown as long as that photo is open, also while the photo loads and while 보조 도구 is on.
- **The record goes when 확인 is pressed, not before.** It is the entry that keeps boxes in this browser, with `lost: true`. When a save ends or an edit is given up, `setLocal(photoId, undefined)` writes the entry anew with the server's boxes and revision instead of deleting it. Such an entry may have no boxes, because the photo may have none.
- **It is no unsaved change.** The page leaves without a question, and nothing is sent because of it.
- After 확인, boxes that still wait for a kind stay kept, without the sentence.

Places: `keep`, `setLocal`, the restoring effect, `lostIn` and `seenLost` in `useBoxEdits.ts`; `droppedLine` in `DetectionEditor.tsx`; `valid` in `boxKeep.ts`; `.stored-dropped` in `editor.css`.

### Behaviour chosen where the point left room

- **It stays in view.** With the question for the kind, or with several boxes, the save line lies below the visible part of the side column at 1366x768. The line therefore sticks to the lower edge of the column until the save line is in view.
- **With the side column folded** it has its own row above the photo. In the row of the buttons it broke into five lines.
- **If the photo is changed again** by anybody, the sentence stays until 확인.
- **If the photo itself is gone**, the record goes with it, like kept boxes.

### Tests

In `web/e2e-http/label-tools.spec.ts`; each reads the server and the browser's store:

| Test | What it shows |
| --- | --- |
| "버린 변경의 문장은 다른 사진의 저장 알림에 밀려나지 않고…" | a box on photo 2, then `[` at once: the notice about photo 2 comes, and the sentence stands on photo 1 after 5 s. It is not on photo 2. After 확인 it and the record are gone |
| "버린 변경의 문장은 사진이 5초 늦게 나와도…" | the sentence is there when the photo appears |
| "새 박스가 뒤에서 저장되고 그 사진을 열지 않은 채 떠나도…" | a changed stored box and a new box of a kind that exists: the box is saved from photo 2, the page is left without a question, and the sentence is there at the next opening. After 확인 it does not come back |

The three tests of section 12 now look for the line instead of the notice. The first also leaves and opens the page before 확인. The third also checks that the line lies inside the window at both sizes, with the side column open and folded.

Seen failing on the development server: with the record deleted at the end of a save as before, all three new tests and the first of section 12; with a sentence that ends after 3.2 s, the first two.

### What was run

| What | Where | Commit | Result |
| --- | --- | --- | --- |
| Lint, type check, unit tests, build | hosted, run 51517114555 | `fcaad28f5` | passed |
| `web/e2e-http`: label-tools, label-confirm, editor-history, data-readiness | hosted, run 51517715341 | `fcaad28f5` | 113 passed |
| Whole suite `web/e2e` | hosted, run 51520348414 | `fcaad28f5` | 497 passed, 53 skipped, 1 failed: `training-state.spec.ts` line 158, the known failure of the hosted machines |

Not run: the other specs of `web/e2e-http`, `web/e2e-team` and the backend suite. No server file changed. The line while 보조 도구 is on is built but has no test and was not looked at.

`pads-hand`, from the code only: the method draws directly after its click on the next photo and does not wait until that photo has loaded, and the editor takes no drag while a photo loads. That points to the test, not to the product.

### What was looked at

The sentence at 1366x768 and 1920x1080, with and without the question for the kind, with the side column open and folded. It is whole in all eight, with its button. At 1366x768 with the question it lies directly under 사진 확인 완료 and covers the box list, which is reached by scrolling. The captures are not in the repository.

## 14. The last round: the line that stays, the assist tool, and the join with `fx-proposals-1`

### Item 1. The line about a dropped change keeps its place (commit `b7b21852c`, `4b486dad9`)

After 확인 the line stays 0.5 s with its button off, so the second press of a double click ends there and not on what lies below. 확인 also no longer removes boxes that another window has kept for a missing kind. Two new tests in `label-tools.spec.ts`; both fail without the repair.

### Item 2. The assist tool (commit `b276ecf8b`)

| Point | What the page does now |
| --- | --- |
| A proposal that has become void | It is withdrawn on the server, the page says so, and the person can go on. It is not accepted on leaving the photo |
| Waiting for a proposal | Nothing is locked: the tool can be turned off and the photo left. After 5 s the page says that it takes longer. One time limit on the server, 120 s, covers the wait for the turn and the work |
| The sentence about the CPU | It stands only when the engine really runs on the CPU (`DraftEngine.device`) |
| Kinds that a proposal would replace | The area editor names them before the person accepts (`SmartProposal.replaces`) |

Tests: `web/e2e-http/assist-orders.spec.ts` (12), three in `test_api_v2_smartlabel.py`, and the two repairs the task gave for `assist.spec.ts` and `label-timing.spec.ts`. With the old page files 11 of the 12 fail; the twelfth is the counterpart that holds on both. The three server tests fail without the server repair.

The time limit covers the wait for the engine's answer. It does not cover the write of a request into the pipe of an engine that no longer reads. Requests are small, so this was not seen; it is named here because the limit does not catch it.

### Item 3. The join (merge `893cde6f5`, commit `3001ab5c7`)

**One path for every confirmation of a photo with pre-drawn boxes.** C belongs to the editor alone and calls `review.confirmByKey()`; the panel's button calls the same function of the editor with `review.confirm()`. Both end in `store()` of `useProposalReview.ts`, which asks in this order: does the press count (`act.refused()`), may it be stored as 불량 없음 (`reduced.pass()`), and then spends the act. `settle` asks `unfinished()`, so a box that is still being drawn stops it.

**The confirm button stands above the line.** `reveal()` in `ProposalViews.tsx` ends at the upper edge of `.stored-dropped` when that line is there, and moves again when the line appears later.

Where the two branches disagreed, each settled so that less is stored without a person:

| Question | Now |
| --- | --- |
| What happens after a confirmation | Both C and the button open the next photo and say what was stored, as on photos without pre-drawn boxes |
| C on a photo that is already confirmed | Nothing is sent again. With the side column folded one line answers |
| The page shows boxes and the server has none, or the other way round | Nothing is stored; the page reads again and says that they differ. Since section 17 the same holds when the number is equal and the state is another one |
| "Shown long enough" | One constant, `MIN_DWELL_MS` (0.4 s), also for the drawer 초안 한꺼번에 확인, which had 0.3 s |
| A box still being drawn | The proposals' confirmation is refused as well |
| C on a photo with a batch | One binding, in the editor; the hook's own key and its notice are gone |

**Changed expectations.** `proposal-boxes.spec.ts`: case (a), the folded column and the deleted box wait 0.5 s before a confirmation and press a second time for 불량 없음 on a reduced photo. `web/e2e/prelabel.spec.ts` and `web/e2e-http/prelabel.spec.ts`: the next photo opens after C, so they go back before they read the answer.

**New tests** in `proposal-boxes.spec.ts`: two and four refused boxes with a kept entry `lost: true` at 1366x768 (the examiner's condition), and the button on a reduced photo and during a drag. Seen failing: without the change in `reveal()` both cases of the condition; without the questions in `store()` the third. With the 0.5 s of item 1 taken out the condition still holds, because the button no longer lies under the line. The 0.5 s has its own tests (item 1).

**The look at 1366x768**, with two and with four boxes: the whole button and the sentence that says what is stored stand above the line; the line and its button are whole.

## 15. The last round, item 4: a drawn box is never dropped silently

From the investigation in `label-box-arrival-2026-12-24.md`. The tests were taken with two cherry-picks, the repair is the commit after them, and the three marks `test.fail()` went in that commit.

### Taken unchanged

`putSaved` in `web/src/api/hooks.ts`, for boxes and for areas. I looked for an order that it does not cover:

- The other writers of the list (accepting a draft, a proposal of the assist tool, a decision about pre-drawn boxes) put their answer in and read the list again at once. That new read ends the old one, so an old list cannot arrive after them.
- **One order is not covered.** A save is on its way and its answer is slow; another person saves the same photo after it; the page reads the list, gets that newer state, and then the slow answer puts the older state on the screen. Nothing the person drew is lost: the next save is refused by its revision and goes the way of any change by another person. I left it. On a photo with pre-drawn boxes a confirmation in that moment stored the newer state, which the person had not seen; section 17 (R1) refuses it.

### Changed in the patch, and why

| In the patch | Now | Why |
| --- | --- | --- |
| One sentence for three causes | The cause that applied: the photo was loading, its pre-drawn boxes were loading, a proposal was being made, the work before was being saved, a file was being exported. The area editor says 영역 | Five short phrases, one place (`messages.labeledit.ts`) |
| State and line inside `DetectionEditor.tsx`, a second copy of the drag test in `AssistEditor.tsx` | `useDrawnEarly.tsx`: the line and the recognition of a refused drag, used by both editors and the assist tool | The area editor needed the same |
| One photo at a time; a later one replaced the sentence before it was seen | They wait their turn and are shown one after another | "Until it is seen" would not hold otherwise. **Replaced in section 18**: the newest is told at once |
| Only a drag that began while the stage was closed | Also a drag that began while it was open and ended when it was closed | It was dropped just as silently |
| Box editor: the photo loads | Also while pre-drawn boxes load and while a decision about them is being saved | The stage takes no drag then either, and said nothing |

The area editor tells at the press, because one press with the brush already paints. The box editor and the assist tool tell at the end of a drag of 3 px or more in both directions; a click is not a box.

**Before telling.** Over a stage that takes no press the pointer is "not allowed" and not the crosshair, also in the assist tool. It hangs on `aria-busy` in `editor.css`.

**A fault found on the way.** On leaving a photo with unconfirmed boxes a passing notice appears at the lower right. At 1366x768 it lay on this line and took the presses meant for its 확인 for 8 s. The line about a dropped change had the same fault. While the line stands in the side column, the notice now stands left of the column, over the lower edge of the photo.

### Tests

`label-box-arrival.spec.ts` has the five tests of the investigation and nine new ones: at both sizes the box editor, the area editor and the assist tool in each editor, and once a late list in the area editor. They read the exact sentence, the pointer, the sentence on another photo, the 0.5 s, the second sentence after the first, the folded side column and the place of the passing notice. `proposal-boxes.spec.ts` has one more: a drag while a decision is being saved, and the confirm button above this line.

Seen failing on the development server: with the old `hooks.ts` both tests of the late list; with the crosshair back the tests of the pointer; with the telling switched off two of the investigation's tests, the sentence tests at 1366x768 and the one in `proposal-boxes.spec.ts`. The case of the passing notice failed before its repair.

### The look

| | 1366x768 | 1920x1080 |
| --- | --- | --- |
| Box editor, side column open | The line lies on the lower edge of the column. It covers the help sentence, 회전 박스와 머리 방향 and 키보드 사용법 보기, all reached by scrolling. 박스 추가, 불량 없음, the box list of a photo without boxes and the save line are free | In its own place; covers nothing |
| Photo with four refused pre-drawn boxes | Under the confirm button, three lines of text; covers nothing the person needs for the decision | Seen by the examiner, not by me: the line covers 새 박스 모양, + 박스 추가 and 불량 없음 |
| Area editor, side column open | In its own place under the save line; covers nothing. The export part moves down | the same |
| Area editor, side column folded | Its own row between the buttons and the mask tools; the photo is 40 px lower while it is there | its own row; the mask tools, which stand in the first row at this width, have a row of their own meanwhile |
| Assist tool, both editors | High in the column, whole; covers nothing | the same |

With several boxes in the list the line covers rows of that list at 1366x768, as the line for a dropped change does (section 13); they are reached by scrolling.

### Left as it is

A drag that the person ends by going to another photo with a key, or by a second finger on the photo, is given up without a sentence. The person did that with their own hand. Not built, as ordered: keeping a drag that was made while the assist tool works.

## 16. What was run in the last round

| What | Where | Commit | Result |
| --- | --- | --- | --- |
| Lint, type check, unit tests, build | hosted, run 51549108757 | `efddf0f90` | passed |
| `web/e2e-http`: label-tools, label-confirm, editor-history, data-readiness, label-drafts, assist, assist-orders, label-box-arrival, prelabel, proposal-boxes, label-timing, oriented, journey | hosted, run 51550016311 | `efddf0f90` | 196 passed, 4 skipped (the tests of `assist` that need the real engine; run on the development server, below), 1 failed: `journey` "이상 영역 찾기", the known failure of the hosted machines |
| Whole suite `web/e2e` | hosted, run 51554604227 | `efddf0f90` | 497 passed, 53 skipped, 1 failed: `training-state.spec.ts` line 158, the known failure of the hosted machines |
| Backend: detection, label drafts, prelabel, smart label, adoption undo and counts, cold start, region drafts | hosted, run 51540519702 | `3b6f16539` | 64 passed, 3 skipped. No server file changed after it |
| `label-box-arrival`, three times | development server | before the commit of item 4 | every test passed three times. Two tests were extended after their first three runs and then ran three times again |
| `label-box-arrival` 14, `assist-orders` 12, `web/e2e` prelabel and assist 17 | development server | `efddf0f90` | passed |
| The assist tool with the real engine on the CPU: `assist` 6, `assist-orders` 12 | development server | `3b6f16539` | passed. In item 2 both had run three times |
| `label-timing` with the engine on the CPU, 8 photos: seg-assist, pads-assist | development server | item 2 | passed, 8 of 8 areas and 32 of 32 pads |

**The first hosted run of `web/e2e-http`** (run 51541321408, `3b6f16539`) had five failures: the known one and four of this round, repaired in `efddf0f90`.

- Two in `label-confirm`: a fault of item 4. On a server without the engine the assist tool's stage called itself ready while its photo was still loading. It was not seen before because `label-confirm` had not been run again after item 4.
- Two in `proposal-boxes`: the spec pressed C within 0.4 s of the photo, and the page answered as it should. The spec waits now.

**Not run:** `web/e2e-team`, the other specs of `web/e2e-http` and the rest of the backend suite. The assist tool was not run on a GPU. `label-timing` measures only on request, so it has no test in the hosted run. After a refused drag in a photo whose pre-drawn boxes are still loading, and during an export, the sentence is built but has no test.

## 17. The three repairs after the examination of `13f750902`, and two suggestions

| Point | What the page does now | Commit | Test |
| --- | --- | --- | --- |
| R1 | A confirmation of a photo with pre-drawn boxes is stored only when the page and the review have the same revision of the photo. Otherwise nothing is stored, the page reads again and says why | `58c68ad2d` | `proposal-boxes.spec.ts`: another person moved the box; another person changed only its kind; the slow answer of an own save |
| R2 | When a new proposal comes, the sentence about the void one ends. The kinds that the new one would replace are named, and going on accepts it | `f12fe0d2d` | `assist-orders.spec.ts`: "거둔 뒤 새로 온 제안" (area editor) |
| R3 | That sentence ends when the tool is switched off, not when it is switched on | `f12fe0d2d` | `assist-orders.spec.ts`: "다시 켜면 앞 제안을 거두었다고 말한다" |
| S1 | With the side column folded, a drag refused because a pre-drawn box is being edited, or because the pre-drawn boxes could not be loaded, gets a passing notice with the reason. With the column open the reason stands there and no notice comes | `58c68ad2d` | `proposal-boxes.spec.ts`: "편집 칸을 접은 채 끈 박스", both sizes |
| S2 | Over the photo only the button of a notice takes presses; a drag that begins on its text draws a box | `6bf7b4e8b` | `label-box-arrival.spec.ts`: the box test and "단추만 누름을 받는다", both sizes |

`d0a75e199` moves two comments. All new tests, and the box test with the added part, failed on the development server with the repairs taken out.

**The fake server** (`web/src/api/fake/prelabel.ts`) counted the revision of a photo with pre-drawn boxes apart from the list's. The real server has one. The fake now uses the list's too; without that R1 would refuse confirmations in `web/e2e` that the real server takes.

**S2 is a rule of this branch alone** (`editor.css`, said in its comment); `Toast.tsx` of `fx-stage-1` replaces it at the merge. It applies where the notice lies over the photo: beside the line in the side column, and with the column folded. It does not apply over the open column or while the assist tool is on: there a press through the notice would reach buttons that cannot be seen.

**Left as it was in this round, changed in section 18.** After R1 had refused, a second press of C confirmed the newer boxes as soon as they were on the page.

**The look**, at 1366x768 and 1920x1080, folded and open: the notice of S1 is one line at the lower right, whole, over the lower edge of the photo and the empty end of the folded column. When the person then opens the column, the notice stays over its lower part until its time is over; the button 사전 박스 다시 불러오기 is free at both sizes.

| What was run, on `d0a75e199` | Where | Result |
| --- | --- | --- |
| Lint, type check, unit tests, build | hosted, run 51564364138 | passed |
| `web/e2e-http`: proposal-boxes, assist-orders, prelabel, label-box-arrival | hosted, run 51566376328 | 62 passed |
| `web/e2e`: prelabel, assist, label-drafts | hosted, run 51569494017 | 24 passed |

No server file changed, so the backend was not run again.

## 18. Dropped boxes told at once, and the second press after a refusal

### A dropped box is told at once, also while an older sentence stands

From the run with the real engine: while the first sentence stood without 확인, a box dropped later showed nothing new. Commit `f522d589a`.

| Rule | What the page does now |
| --- | --- |
| Told at once | The sentence names the photo of the newest dropped mark, whatever stood there before |
| Nothing told is lost | The photos before it follow in the same sentence: "앞서 사진 7장(4, 5, 6, 7, 8번 외 2장)에 표시한 것도 반영하지 않았습니다." Five numbers at most. One 확인 is for all photos that stand there with a number. Photos that were only counted come with their numbers after it |
| A new drop is noticed | The line has a red ground for 0.5 s, which fades in 1 s. With reduced motion it does not fade but ends. The text is put in anew, so the alert is said again, also when the same photo is named twice |
| 확인 confirms only what could be read | For 0.5 s after every change the button is off, also when the line first appears. A mark dropped in the 0.5 s after 확인 stays told |
| No 확인 needed to go on | The line locks nothing, as before |

A photo stands in the sentence once, with the cause of its newest drop.

**The same fault in a second place.** In the box editor the line about a dropped change of another person's photo took the place of this line and hid it. Both now stand in one line with one 확인, the newest dropped box first. The second state and timer in `DetectionEditor.tsx` for the same purpose are gone. When the sentence changes, the confirm button of a photo with pre-drawn boxes is moved above the line again, because the line can have grown.

**Tests.** `droppedMarks.test.ts` (7) for the order of telling. It tests the rules behind the hook as a function; the hook itself is covered in the browser. `label-box-arrival.spec.ts`: nine photos at both sizes, with a press right after a change, the long list and the place of the line; and the two sentences together. On the page code of `b0b1bb85e` all three browser cases fail: after the drop on photo 3 the page still names photo 2, and beside the line of another person's change the dropped box is not named at all. With the wait of 0.5 s taken out, three unit tests and the browser case fail at the press.

**Changed expectations.** The area editor's test read two causes on one photo one after another; the second now comes at once and one 확인 ends both. `label-tools.spec.ts` and the helper of `label-box-arrival.spec.ts` wait until 확인 is on before they press by position.

**The look** at 1366x768 and 1920x1080 with eight dropped photos: with the column open the text has four rows; the photo, + 박스 추가, 불량 없음 and the box list of a photo without boxes are free. At 1366x768 the line covers the save line (변경하면 자동으로 저장합니다) and what follows, reached by scrolling; at 1920x1080 it covers nothing. With the column folded it is one row above the photo.

### The second press after a refusal (commit `f30947690`)

After R1 has refused and the newer boxes have come, a press counts only when it begins 0.4 s after they are on the screen. It is the count the editor already has for a photo that has just appeared (`MIN_DWELL_MS` in `useOneConfirmPerAct`); it starts again there, so there is no new number. A held key and the second half of a double press began earlier and never count. The page says "박스가 방금 바뀌어 이 누름은 세지 않았습니다. 박스를 본 뒤 다시 누르십시오." The same holds when the server refuses a decision about a pre-drawn box as out of date and the page reads the photo again.

This and the 0.5 s of the line above stay two mechanisms. The line switches its own button off; a confirmation also comes by key and is judged by when the press began. One helper for both would have been the larger change.

Test in `proposal-boxes.spec.ts`: "이어 누른 C". It presses C again and again for 0.25 s from the moment the refusal shows; nothing is sent and the photo stays unconfirmed; one press after the wait is stored. On the page code of `b0b1bb85e` it fails: one confirmation was sent. **Changed expectation:** the test of the box that another person deleted pressed at once after the refusal; it waits now.

On photos without pre-drawn boxes a changed photo is refused by the server on another way. That was not part of this point and I did not test a second press there.

| What was run, on `f30947690` | Where | Result |
| --- | --- | --- |
| Lint, type check, unit tests, build | hosted, run 51581919152 | passed |
| `web/e2e-http`: label-box-arrival, label-tools, proposal-boxes, prelabel, label-confirm | hosted, run 51582584396 | 124 passed, 1 failed (below) |
| `web/e2e-http`: prelabel, again | development server | 1 passed |

**The one failure** is in `prelabel`, before the page code of this round is reached. The test trains a small model on the CPU from random weights; four trainings in a row gave no usable threshold, and the test stops there by its own rule. Its comment describes this outcome. Because the review behind that step was not reached in the hosted run, the test ran once more on the development server and passed whole.

No spec of `web/e2e` was touched, so `mvg browser` was not run. `web/e2e/prelabel.spec.ts` ran on the development server before the last correction (11 passed), and its two tests of a refused decision once more after it. The assist tool was not run with the real engine again.

## 19. After the examination of `49d39eabc`

Two repairs, both in commit `d70a9b313` with their tests. Both faults are older than section 18.

### After a refused save a second C does not confirm what was just put in view (R4)

Another person changes a photo after the page read its list; C is refused by the server and the page shows the newer boxes or areas. A second C within 0.4 s of that was stored as a confirmation. Now it is not sent, and the page says why: "박스가 방금 바뀌어 이 누름은 세지 않았습니다. 박스를 본 뒤 다시 누르십시오." The area editor says 영역. The red line about the other person's change stays. The count is the one of section 18 (`changed` in `useOneConfirmPerAct`, `MIN_DWELL_MS`).

| Editor | When the count starts again |
| --- | --- |
| Boxes | When another person's boxes take the place of a change this page wanted to save: a refused save, or a list read again while a change was open. `useBoxEdits.ts` counts these (`renewals`) and the editor watches the number, not the status. So it also holds where an own new box is carried over and no conflict is shown |
| Areas | When a save was refused and the newer mask is on the screen, because the mask comes later than the list |
| Both | After 다시 불러오기, when the newer state could not be read at first |

### The save line names the newest conflict (R5)

A changed status goes to the end and the line takes the last error. The order of kinds is as before: a failed reload first, then the open photo's own error, then other errors, then conflicts. So a save that failed for another reason on an older photo still stands before a newer conflict. When the newest conflict is dismissed on its photo, the line names the one before it.

The notice "박스 N개가 저장되었고 확인 전입니다" no longer comes for a photo while its conflict stands in the save line or waits behind another error. After 확인 on that line it comes as before.

### Tests and look

In `label-confirm.spec.ts`: for each editor the refusal at both sizes and the case with 다시 불러오기, with C pressed again and again for 0.25 s from the moment the newer state is in view; one C after the wait is stored. And two conflicts on two photos. On the page code of `49d39eabc` all seven fail: 4 or 5 saves were sent in the box editor and 2 in the area editor where 1 is right, and the line still named the first photo. No expectation of an older test changed.

The look at 1366x768 and 1920x1080: the sentence is one line at the lower right, whole. The photo keeps its place and size (the tests compare it). At 1366x768 the notice touches the lower edge of 확인 under the red line until its time is over; the button can be pressed.

| What was run, on `d70a9b313` | Where | Result |
| --- | --- | --- |
| Lint, type check, unit tests, build | hosted, run 51609385543 | passed |
| `web/e2e-http`: label-box-arrival, label-confirm, label-tools, editor-history | hosted, run 51609893018 | 131 passed |
| The seven new tests, with the repair and without | development server | 7 passed; 7 failed |

**Not run or tested:** `proposal-boxes.spec.ts`, which uses the same count, was not run again; its text and rule are unchanged. The carried-over new box has no test of a second C. `web/e2e` and the assist tool were not run. Newer boxes that come with a list read again, without any change of one's own, are confirmed by a C in the 0.4 s after it, as before; that is a point for later.
