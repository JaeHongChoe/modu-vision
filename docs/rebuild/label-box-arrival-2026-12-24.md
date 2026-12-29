# A drawn box that does not arrive (R132)

**Verdict: both. The failure the examiner saw is the test's fault: `label-timing.spec.ts` pressed on the stage before the photo had arrived, and the editor takes no press while a photo loads. Forcing the orders showed three faults of the product as well: on a slow line a person can meet the same refusal on a photo that is already partly visible, and nothing is said; the assist tool drops a drag made while it saves the box before, and says nothing afterwards; and a box that was saved can vanish from the screen when an older list answer comes late, after which the next drawn box is thrown away.**

The two candidates, each forced 3 of 3:

| a drag … | boxes drawn by hand | assist tool |
|---|---|---|
| while the photo loads | **lost.** The person sees a black stage or the upper part of the photo with a small "사진을 불러오는 중…"; about the box nothing is said, then or later | **lost** in the same way |
| while the save of the box before is on its way | **not lost.** The box appears at once, the save line says that it is saving, and every box is on the server afterwards | **lost.** Below the photo stands "제안을 확인하고 있습니다." until the save is answered; about the box nothing is said, then or later |

Base: the trunk at bc0197d88. All runs were made on the development server (`mvr`), http set, a real backend, synthetic photos. No hosted run, no GPU. The base has no `AGENTS.md` and no `web/e2e-http/shared-test.ts`; the specs import from `@playwright/test`. No route of these probes was withdrawn or limited to one use, so the tool's loss of requests at the end of a last route cannot have played a part.

## 1. Which drag fails

A probe repeated `pads-hand` and wrote down every pointer event on the window with the state of the page at that moment, every load of the photo and every change of the box count.

| | round 1 | round 2 | round 3 | together |
|---|---|---|---|---|
| drags | 114 | 114 | 117 | 345 |
| drags without a box | 2 | 2 | 1 | 5 |
| of these: first drag of a photo, pressed before the photo's `load` | 2 | 2 | 1 | 5 |
| first drags pressed after `load`, box drawn and saved | 28 | 28 | 29 | 85 of 85 |
| second to fourth drags, box drawn and saved | 84 | 84 | 87 | 255 of 255 |

(After a miss the probe went on with the next photo, so there are fewer than 360 drags.)

- Photo and pad: always the first pad; the first photo of the page in each of the three rounds, and photos 18 and 27.
- Pointer down, five moves and up reached the stage each time. The press came 34 to 78 ms after the click on the list and 7 to 239 ms before the photo's `load`. The stage had `aria-busy="true"`.
- No box was made, no save was sent. The save line kept "변경하면 자동으로 저장합니다.", the sentence the examiner saw.
- In two of the five the photo arrived between down and up; the drag was lost all the same, because the press had not been taken.
- The probe's own recording slows the page, so its rate (5 of 90 first drags) is higher than that of the plain spec (about 1 of 90).

The place: `web/src/screens/data/DetectionEditor.tsx`, `onPointerDown`: `if (stageLocked || …) return;`. `stageLocked` holds while `useStagePhoto` has not seen the photo's `load`.

## 2. The orders, forced

| order | base | what happens |
|---|---|---|
| photo held back, drag, photo let go | no box, 3 of 3 | nothing sent, nothing said, nothing on the server |
| pressed while held, photo let go, released | no box, 3 of 3 | the same |
| the same script, drag after the photo is there | box drawn and saved, 3 of 3 | save answered 200, box on the server |
| drag two more boxes while the save of the first is on its way, then let its answer go | all three boxes drawn and saved, 3 of 3 | the save line says "저장 중" |
| pointer up aimed at the moment after a save's answer, when an old box list might be drawn for one frame | both boxes kept, 3 of 3 | no such frame: the box count never fell, neither here nor in the 345 drags |
| list read again while a save is on its way, its answer (made before the save) delivered after the save's answer | **saved box gone from the screen, 3 of 3** | see section 4 |

The first three rows decide the examiner's failure: seen in free runs and forced.

## 3. Can a person meet the refused press?

What a person sees while a photo loads: the earlier photo is gone at once, the stage is black, a small sign "사진을 불러오는 중…" stands at its lower left, and the buttons are greyed. The pointer stays a crosshair and the side panel still says "사진 위에서 끌어 박스를 그리거나 …". The box cannot land on the earlier photo or on a wrong one: none was made, and the server had none on either photo.

- **Small photos, quick server:** the photo arrives within about a tenth of a second of the click; a person cannot aim at anything on a black stage in that time. This is the examiner's case, and it is the script's.
- **Large photos on a slow line:** the photo appears from the top downwards. With a preview of 0.88 MB (2048 px) at 250 kB per second the photo was complete after 3.9 s. After 2.2 s more than half of it could be seen, defects included. A drag around a visible defect at that moment gave no box, 2 of 2: no save, no sentence, no box on the server. A reload brings nothing back, because nothing was ever kept. The only sign is the one about loading, which stood there before the drag and goes away by itself.

So one need not be fast: one only has to begin before the lower edge of the photo has come. This breaks the rule "a drawn box is never dropped silently", although the stage does say that it is loading. It counts as a fault of the product of the lesser kind: the person sees no box appear.

## 4. The second fault: a saved box that vanishes

Order: a box is drawn, its save is on its way; the photo list is read again and the server answers that read before it stores the save; that answer comes after the answer of the save. `useSaveAnnotation` (`web/src/api/hooks.ts`) stops running reads before it sends, but not reads that begin while it waits, and the old list then replaces the new one.

Seen 3 of 3 on the base:

1. The saved box disappears from the screen and the save line goes back to "변경하면 자동으로 저장합니다.". The box is on the server.
2. The next box is sent with the old revision, is refused (409) and is dropped. The screen says that **another editor** changed the photo, which is not true, and shows the first box again. The second box is nowhere.

What reads the list again while a person draws: the browser's connection coming back (used to force it), the end of an upload started with "사진 더 넣기", the end of a label import, and the answer of a proposal review. The first was run; the others are from reading the code. The save must be on its way at that moment, so it needs a slow line or a loaded server. A reload shows the true state. It is rarer than the case of section 3 and worse, because the screen shows a labelled photo as unlabelled.

This is not what the examiner saw: nothing in `pads-hand` reads the list again, and in the misses above no save had been sent.

## 5. The tip of `fx-labeledit-1`

Read and run at **893cde6f5** (its tip on 2026-12-24, the merge of `fx-proposals-1` with the reworked assist tool) in a scratch checkout on the development server. The two tips before it, e5ff977a3 and 4b486dad9, gave the same results where they were run.

- The refused press is there unchanged: no box and no lasting sentence, 3 of 3. What has changed there: drawing no longer confirms a photo, so a photo with a missing box is looked at once more before `C`.
- The late list is there unchanged, 3 of 3. The branch's new handling of a conflict keeps only boxes whose kind has gone, so the second box is dropped there too.
- A drag during a save: by hand all boxes are saved, 3 of 3; with the assist tool the drag is lost without a word, 3 of 3. The rework lets a person leave the tool or the photo while a proposal is made; a drag is still not taken in that time.
- With the patch below and the expected-failure marks taken out, `label-box-arrival.spec.ts` passed 15 of 15 (five tests, three times).

## 6. The other two methods

**`seg-hand` (a drawn region): the same refusal, with one difference that matters.** (The tip runs of this method were made at e5ff977a3.) While the photo is held back the canvas takes no press (`MaskCanvas.tsx`, `if (blocked) return;`). The pointer turns to "not allowed" and the save line says "사진과 마스크를 불러온 뒤 불량을 확인하십시오.", so more is said than in the box editor.

- All 12 corners before the photo: no region, 3 of 3 on the base and on the tip.
- **Six corners before the photo and six after: a region from the last six is closed and saved, 3 of 3 on the base and on the tip. It covers 0.35 of the ellipse; with the photo waited for it covers 0.98.** On the base this save also confirms the photo. The person can see the wrong shape, but nothing says that corners were left out.
- The late list, on the base and on the tip: the mask stays on the screen, the editor says that the mask was changed elsewhere (it was not) and takes no more strokes until "마스크 다시 불러오기" is pressed, 3 of 3. With the patch on the tip the second stroke is drawn and saved, 3 of 3.

**`pads-assist`: the same refusal while the photo loads, and a second one of its own while it works.**

- While the photo is held back no request is sent, 3 of 3; with the photo there it is sent, 3 of 3.
- **While the tool saves an accepted box, a drag is lost: no request, no box, 3 of 3 on the base and on the tip.** The first box is on the server at that moment. During the wait the status below the photo says "제안을 확인하고 있습니다." and the buttons are greyed; the pointer does not change. When the answer comes the status goes back to its usual sentence. Nothing ever says that a drag was not taken, and a reload brings nothing back, since nothing was kept.
- The cause (`AssistEditor.tsx`, `blocked`): the stage takes no press while the tool is busy or an edit is being saved. The same rule covers the time in which a proposal is computed, seconds long on a processor without a graphics card; that part is from reading.
- A person who works quickly can meet this: the tool itself says that drawing the next box accepts the one before. It fits the one box in 360 that another run on the trunk drew again; that run was not repeated here, so this is the likely cause, not a proven one.

This lane has no engine for the tool (the request is answered 503, `smartlabel_unavailable`). For the second point the test stands in for the engine: the proposal is the dragged box itself, and accepting it stores the box on the real server. `pads-assist` as a whole was therefore not run. The spec's assist methods wait for "첫 제안은 …", which stands only when the photo is there, so they do not act before the photo.

## 7. The repair of the test

`web/e2e-http/label-timing.spec.ts`: `open()` now waits until the chosen photo is on the stage, "사진을 불러오는 중…" is gone and nothing in the editor is `aria-busy`. No longer time and no retry. `pads-hand` with 30 photos: 5 of 5 runs green, 120 of 120 pads and 30 of 30 photos confirmed in each. The change merges with that branch's own changes to the file without a conflict.

Left as it is: for the second to fourth pad the line "저장됨" may still be that of the box before, so a later drag that drew nothing would only show in the count of pads that the method prints, which nothing checks.

The same early act in other specs (not changed):

- `web/e2e-http/journey.spec.ts`, `draw` (line 1094): waits for the name of the stage, not for the photo.
- `web/e2e/oriented.spec.ts`, first test (line 14): draws right after the page opens (sample photos in the bundle, so the time is short).
- In `label-timing.spec.ts` itself, `pads-similar`, `pads-examples`, `seg-hand` and `seg-convert` acted early through the same `open()` and are repaired with it; only `pads-hand` was run.

Looked at and in order: `oriented`, `label-drafts`, `apply` and `editor-history` of the http set, `editor-input` and `label-drafts` of the bundle set, `label-quality` and `photo-work` of the team set (they wait for `aria-busy`, for the drawing mode, or for a box button that is enabled only when the photo is there).

## 8. The smallest repair of the product

A patch against `fx-labeledit-1` at 893cde6f5, handed to the coordinator as `reports/iv-boxarrival-1.patch` (not in the repository). The rule it follows: a drawn box is never dropped silently; it is kept and saved, or the person is told at that moment and the sentence stays until seen.

| file | what | owner |
|---|---|---|
| `web/src/api/hooks.ts` (`useSaveAnnotation` 589, `useSaveMask` 828) | a list read that began while a save was on its way is thrown away, the save's answer is put in, and the list is read again: the box is **kept** | not changed by `fx-labeledit-1`; other waiting branches change other places of the file; this part also applies to `fx-secondlabel-1` at 116558307 |
| `web/src/screens/data/DetectionEditor.tsx` (`onPointerDown`, `onPointerUp`, `droppedLine`, the use of `AssistEditor`) | a drag refused while the photo loads is **told** when it ends, with the number of the photo, beside the save line until 확인 is pressed, also on the next photo | `fx-labeledit-1` |
| `web/src/screens/data/AssistEditor.tsx` (`onPointerDown`, `onPointerUp`) | a drag refused while the photo loads, a proposal is made or a box is saved is **told** in the same place; not when the reason is already on the screen (no engine, photo not received) | `fx-labeledit-1` (the only branch that changes the file) |
| `web/src/messages.labeledit.ts` | the sentence: "2번 사진에서 앞 작업(사진 불러오기, 제안, 저장)이 끝나기 전에 그리거나 옮긴 박스는 반영하지 않았습니다. 끝난 뒤 다시 하십시오." | `fx-labeledit-1` |

The patch uses the place and the button that branch made for its own dropped change. A press without a drag says nothing. After 확인 the line keeps its place for half a second, like the branch's own. The sentence is kept in the page only: a reload before 확인 loses it. Telling was chosen for the assist tool, not keeping: a kept drag would have to wait for a proposal the person has not seen.

Seen at 1366x768 and 1920x1080, while the photo loads and after it: the sentence stands under the save line with its button; at 1366x768 it is fixed to the lower edge of the side panel and covers the line below.

Not in the patch: the same sentence for the region editor (`MaskCanvas.tsx`, `onPointerDown`, owner `fx-secondlabel-1`), and for the assist tool when it is used there: `SegmentationEditor.tsx` does not pass the new callback. For the region the first corner after the photo should not begin a shape whose earlier corners were refused without the person being told.

## 9. The new test

`web/e2e-http/label-box-arrival.spec.ts`, five tests. On this branch: 15 of 15 as expected (five tests, three times), the three marked ones failing at the statement they are marked for.

1. 사진이 나온 뒤에 끈 박스는 저장되고, 나오기 전의 화면은 불러오는 중이라고 말한다: passes.
2. 사진이 다 나오기 전에 끈 박스는 넣거나, 넣지 않았다고 말하고 그 말을 볼 때까지 둔다: fails today, marked `test.fail()` with R132.
3. 저장하는 동안 다시 읽은 목록이 늦게 와도 저장한 박스가 화면에 남고 다음 박스도 저장된다: fails today, marked `test.fail()` with R132.
4. 앞 박스를 저장하는 동안 손으로 그린 박스는 모두 저장된다: passes.
5. 보조 도구가 앞 박스를 저장하는 동안 끈 박스는 받거나, 받지 않았다고 말하고 그 말을 둔다: fails today, marked `test.fail()` with R132.

The mark is set after the preparation, so a fault in the preparation is a real failure. When the repair is merged the three marks must go; until then the run turns red by itself ("expected to fail, but passed").

## 10. Not checked

- The backend suite, the other browser specs and the hosted lanes were not run. Run on this branch: type check and lint of `web/`. Run on the tip with the patch: type check, lint and format of `src`, the web unit tests (2,091 passed in 211 files) and the specs `label-tools` and `assist-orders` of the http set (45 passed).
- `pads-assist` with the real engine was not run, with or without the patch.
- The other causes of a second list read (upload, label import, proposal review) are from reading.
- The time a photo takes on a loaded server was not measured; the slow line was one speed (250 kB per second, 60 ms delay) on two photos.
- Touch and pen were not tried.
- Projects of more than 500 photos, where the list comes in parts, were not tried.
