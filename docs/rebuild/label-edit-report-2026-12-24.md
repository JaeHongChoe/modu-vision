# Report: what makes a photo 확인됨 in the box and area editors, and which box a key changes (branch `fx-labeledit-1`, 2026-12-24)

Base: `d07536ddf`. This is the first half (findings S244, S245, S247, S248, S250, S260, S281). No server file is changed. "Box editor" is the editor for detection, "area editor" the editor for segmentation. Line numbers are those of the head of this branch.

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
- **100 %** means what the tool bar shows as 100 %, so 99.5 % and more.
- **Strip of the area editor** shows the word 영역 instead of a number, because the page does not know how many areas other photos have. The number in the refusal is the count of connected painted regions of each kind.
- **Rotated boxes.** The setting 방향 있음 was shown only while a confirmed photo had a rotated box. A photo with a freshly drawn box is no longer confirmed, so the setting would have disappeared. It now also shows while the selected box is rotated (`RotatedControls.tsx:112`).
- **미확인만.** C opens the next unconfirmed photo at once. The line "현재 사진 확인됨" and the button "다음 미확인 사진" are therefore no longer reached by saving.

## 4. Limits that need the server

- **Photos with a batch of model proposals.** The server refuses `reviewed: true` from a box save there (409 `prelabel_confirmation_required`). An edit or an undo on such a photo still turns a confirmed photo back to 확인 전, so point 2 does not hold for it.
- **Accepting a draft on a confirmed photo** still makes it 확인 전, because the server stores `reviewed: false` when a draft is accepted.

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

**For every later branch:** a spec that draws a box or paints an area and then needs a confirmed photo has to press C.

### Files that waiting branches also change

Compared with `git diff -U0` from the merge base of each branch. No hunk of this branch lies inside a hunk of another one, except the first row.

| File | Branches | Overlap |
| --- | --- | --- |
| `web/e2e/prelabel.spec.ts` | `fx-proposals-1`, `fx-evalsplit-1` | `fx-proposals-1` changes line 243, directly above the two lines added here after line 244. Its version: `page.getByText('이 사진에는 채택한 사전 박스가 없습니다.', { exact: false })`. This branch keeps `page.getByText('이 사진에는 제안이 없습니다.', { exact: false })` and adds, after the first `Shift+N`, `await expect(page.locator('.reduced-photo')).toBeVisible();` and a second `Shift+N`. Take its sentence and both added lines. |
| `web/e2e/oriented.spec.ts` | `fx-evalinput-1` (line 143) | none; line 35 here: `box.focus()` became `box.click()` |
| `web/e2e/apply.spec.ts` | `ft-resultcounts-1`, `au-copy-1`, `fx-startfolders-1` | none |
| `web/e2e-http/journey.spec.ts` | `ds-simple-1`, `ft-evalsheet-1`, `ft-resultcounts-1`, `ft-labelask-1`, `au-copy-1`, `fx-classboard-1`, `fx-secondlabel-1` | none |
| `web/e2e-http/oriented.spec.ts` | `ds-simple-1`, `ft-evalsheet-1`, `ft-resultcounts-1`, `au-copy-1` | none |
| `DetectionEditor.tsx` | `ft-labelask-1`, `fx-classboard-1`, `fx-secondlabel-1` | none; see below |
| `SegmentationEditor.tsx` | `ds-simple-1`, `ft-evalsheet-1`, `ft-resultcounts-1`, `ft-labelask-1`, `au-copy-1`, `fx-classboard-1`, `fx-secondlabel-1` | none |
| `MaskCanvas.tsx` | `fx-secondlabel-1` | none; see below |

Existing files changed here that no other branch changes: `useBoxEdits.ts`, `useMaskProposalHistory.ts`, `KeyHelp.tsx`, `RotatedControls.tsx` (all in `web/src/screens/data/`), `web/src/domain/mask.ts` and its test, `web/src/styles/editor.css`, `web/src/styles/editor-frame.css`, and the specs `web/e2e/assist`, `web/e2e/editor-history`, `web/e2e/editor-input`, `web/e2e-http/editor-history`, `web/e2e-http/label-drafts`, `web/e2e-http/label-timing`, `web/e2e-team/label-quality`. The hunks are in `git diff d07536ddf`.

### `fx-secondlabel-1`

Two insertions of this branch stand close to its hunks: in `DetectionEditor.tsx` the lines after `const boxes`/`selectedBox`, and in `MaskCanvas.tsx` `warning ??` directly before the hint that shows `M.maskHidden`. While a second-label request is open, C, 불량 없음, a number key and an arrow key must not answer it or change a mark by themselves. That has to be looked at when both branches are in.

### `fx-proposals-1`: the confirm button takes the rule of point 9

`useReducedPhoto` returns `pass()`. A caller asks `pass()` right before it saves and saves only when the answer is true; `notice` shows the question. The editor already does this for `Shift+N`, also on a photo with a batch. The button of the proposal panel and the key C in `useProposalReview` call `review.confirm()` directly. Give both one function from `DetectionEditor.tsx`:

```ts
const confirmProposals = () => {
  if (!boxes.length && !reduced.pass()) return;
  void review.confirm();
};
```

The hook `useProposalReview` is called above `useReducedPhoto`, so it needs the function through a ref or as an option that is read when the key is pressed. The question is shown while the photo has no saved box, which is when that button reads "불량 없음으로 확인 완료".

### `fx-stage-1`: "was this photo shown at 100 %?"

The question is answered in one function, `useSeenAtFull` in `web/src/components/useReducedPhoto.tsx`. Its only caller is `useReducedPhoto`, which each editor calls once. It reads the number in `data-zoom` of `.zs-viewport`, never the text of `.zs-zoom`. After the merge, replace its reading by `stage.current.values().largestScaleBrowserPixels >= 1` together with `originalNotSeen === null`, and `toFull` by the stage's own way to go to 100 %. The callers stay as they are.

Letters the two editors bind, all inside the editors:

| Editor | Keys |
| --- | --- |
| Both | `C`, `Shift+N`, `1`-`9`, `O`, `[`, `]`, `,`, `.`, and for drafts `A`, `Shift+A`, `X`, `F` |
| Box editor | `H` (direction of a rotated box), `Enter` and `Esc` for an added box; with a batch of proposals `A`, `R`, `E`, `N`, `P`, `C` |
| Area editor | `B`, `E`, `P`, `R`, `H` (tools), `G` (box to area), `Ctrl+S` |

New in this branch are only `C` in the area editor and `Enter` for an added box.

### Sentences that are no longer used

- `web/src/messages.ts`: `prev` and `next` with arrows (lines 790 and 791) and `exportUnreviewed` (line 2289).
- `web/src/messages.editor.ts`: `keys.classes` and `keys.maskSave`.

The new sentences are in `web/src/messages.labeledit.ts`.

### Manual pages to change

Other branches change these files, so nothing was edited.

- `docs/manual/quality.md:143` says that editing a box after accepting it saves the photo as confirmed. That is no longer true.
- `docs/manual/quality.md:49` and `docs/manual/labelling-guide.md:47`: add that drawing does not confirm, that C does, and that 불량 없음 takes two presses on a reduced photo.
- `docs/manual/quality.md:89-99` (keys): C, the number keys, and Enter and Esc for an added box.
- `docs/manual/quality.md:112`: 저장 and `Ctrl+S` do not confirm.
- `docs/manual/quality.md:218`: the question about a reduced photo on photos without a proposal.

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
- C and 불량 없음 do nothing while a photo is still loading. The buttons are disabled then, but a key pressed that early gives no message.
- `web/e2e-http/label-timing.spec.ts` runs only on request. Its methods `pads-hand` and `seg-assist` fail on the base as well, because the spec draws before the photo has loaded.
- After a click on a tool in the area editor the focus is on a radio button. The single-letter keys, C included, do not act until the photo or the page is clicked. That is how the keys worked before.
- The box editor says 확인됨 and the area editor 확인함 for the same state.
- `maskClasses` in the server's photo list keeps the kinds of a mask that was erased completely. The page therefore decides from `defectPixels`.

## 8. What was run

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

## 9. What was looked at

Synthetic photos of 2400x1800, larger than the stage, on the development server at 1366x768 and 1920x1080. The captures are not in the repository. They were taken before the last two code changes (the rotated-box setting and C right after a stroke), which change no layout.

- **Both editors, five photos.** Photo 1 was marked and confirmed with C. Photo 2 was marked and left without confirming: the leaving line appeared, the strip showed the number (or 영역) without a tick, and the button led back to it. Photo 3 was confirmed with 불량 없음 after the question and "100%로 보기", photo 4 with two presses, photo 5 with C. The strip and the count agreed at each step.
- **Box editor.** The two sentences for the number key, the dashed box of "+ 박스 추가" with its explanation, the list of keys with C in the first row, and the sentence of a photo confirmed as 불량 없음.
- **Bar 내가 맡은 확인.** After the first box it still read 내가 맡은 확인 with 맡기 해제. After C it said that the check of this photo had ended.
- **Seen and left as it is.** The question about the reduced photo covers the lower left of the photo, where the other notices of the stage stand too. "100%로 보기" removes it.
