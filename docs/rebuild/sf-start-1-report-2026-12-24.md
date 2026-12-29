# Screen-fix batch sf-start-1: the start page, the assistant panel and the frame of the assistant settings

Date: 2026-12-24. Branch base: 33d72e021. Five commits, one for each row of the screen-fix plan:
S8, S145, S353, S48/13-42 (with S17) and S48/13-21. Only the web client changed. No backend code, no
manual page and no generated file was touched. All five rows are built. What a later batch still has to do
is listed under "What is left".

All new sentences are in one new file, `web/src/messages.sfStart.ts`.

## S8: a member without a project reads whom to ask

**Before.** On a team server, a member who has no role in any project saw the start page with the cards for
a new project and nothing else. Nothing said that the projects of the team exist and that a role is needed
to see them. People made a new project of their own instead.

**Now.** The cards stay, because a member may create the first project. One sentence stands below the lead:
"이미 있는 프로젝트에서 일할 예정이면 관리자나 프로젝트 담당자에게 역할을 요청하십시오. 새 프로젝트는
직접 관리할 때만 만드십시오." It appears only on a team server, only for a member who is not an
administrator, and only when the list of projects was read and is empty. It does not appear while the list
is loading or when the list could not be read. It also stands there while the first guide is open; the two
do not contradict each other.

**Files.** `web/src/domain/startJoin.ts` (new, the condition), `web/src/screens/StartScreen.tsx:142`,
`web/src/messages.sfStart.ts`.

**Tests.** `web/src/domain/startJoin.test.ts` for the condition, and `web/e2e-team/start-join.spec.ts` with
a real team server, a member without a project and an administrator.

**Seen.** The start page of a member without a project at 1366x768 and 1920x1080.

## S145: the trial mark stands beside the step that opens the trial inspection

**Before.** In the list "이어하기" the mark "비운영 검사 · 현장 판정 아님" stood beside the name of the
project. It read as a property of the project, and it stayed after an operating model had been designated.

**Now.** The mark stands beside the next step, and only when that step opens the trial inspection it speaks
of. It is gone when an operating model is designated, when the next step is something else (for example a new
training), and when the summary of the project could not be read. The row in "재검 확인" keeps its own mark,
because that row is the trial inspection itself.

**Files.** `web/src/domain/resumeStep.ts:77` (`opensTrial`), `web/src/screens/StartScreen.tsx:787`,
`web/src/styles/start.css:353`.

**Tests.** `web/src/domain/opensTrial.test.ts`, and the first test of `web/e2e-http/start-rows.spec.ts`,
which trains a small model on a real backend, runs a trial inspection, reads the row, designates the model
and reads the row again.

**Seen.** The row with the mark at both sizes, and the row after the designation at both sizes. The first
version of the mark stood about 3 pixels above its text; this is corrected in the same commit.

## S353: a picture that cannot be read leaves the empty place

**Before.** When the small picture of a project could not be read, the browser drew its broken-picture sign
in the row.

**Now.** The row shows the same empty bordered place as a project without a photo, in the same size.

**Files.** `web/src/screens/StartScreen.tsx:596` and `:756` (`RowPicture`).

**Test.** The second test of `web/e2e-http/start-rows.spec.ts`: the picture is refused with status 503, no
picture element is left, and the place keeps its size.

**Seen.** The row without its picture at both sizes.

## S48/13-42 with S17: the assistant panel starts closed

**Before.** From a window width of 1360 pixels the panel opened by itself for everybody who had never chosen,
and took 392 pixels from the page.

**Now.** The panel starts closed for everybody who never chose. A person who opens it finds it open the next
time, and a person who closes it finds it closed (`mv-assistant-open` in the browser, as before). Below
1180 pixels, where the panel lies over the page, it always starts closed, as before. The constant of 1360
pixels is gone.

**S17 closes with this row.** S17 asked for a boundary of 1600 pixels for the self-opening. No panel opens by
itself any more, so no boundary is needed and none was built.

**Finding the closed button.** I looked at the closed panel at both sizes. On the pages of a project the
button said "도우미". On the start page, in the administration and in the manual it was only a speech bubble
without a word, and that was not easy to find once the panel no longer opened by itself. The button now
carries its name on every page in a window of 1201 pixels or more. At 1200 pixels and below only the bubble shows,
because an older rule (`web/src/screens/help/help.css:30`) hides the word on every page that has the help button.
The pages of the manual have no help button; there the name shows from 901 pixels.

**The approval buttons at 1366x768.** With three photos to delete, "거절" and "승인하고 실행" were below the
visible part of the panel. This was a matter of `assistant.css` alone, so it is repaired: in windows up to
820 pixels high the photos stand in three columns instead of two. A request with more content still has to be
scrolled. That is intended by the existing design, which shows the target first and offers
"승인 내용 더 보기", so I did not fix the buttons to the edge of the panel.

**Files.** `web/src/assistant/dockStart.ts` (new), `web/src/assistant/AssistantDock.tsx:18` and `:68`,
`web/src/styles/assistant.css:22` and `:982`.

**Tests.** `web/src/assistant/dockStart.test.ts` and `web/e2e/assistant-start.spec.ts` (closed start, the
named button in the window, the kept choice, and the approval buttons, each at both sizes).

**A test that relied on the panel opening by itself.** Only `web/e2e-assistant/local.spec.ts` did. It is
repaired in one place, its `signIn`: the person of that file has left the panel open earlier. No assertion
of that file changed.

**Seen.** The start page and the data page with the closed panel, and the approval card, before and after.

## S48/13-21: the assistant settings use the frame of the other administration pages

**Before.** The page of the assistant settings was 720 pixels wide with its own heading sizes and spacing, so
the page jumped when a person moved from one entry of the administration menu to the next. The queue on the
GPU page was called "서버의 학습 대기열", although inspections run on a GPU are in that list too.

**Now.** Width, title, lead and card of the assistant settings stand exactly where they stand on the storage
page. Only the input fields keep a width of 720 pixels, because longer fields are hard to read. The queue is
called "서버의 학습 대기열(검사 포함)".

**Files.** `web/src/assistant/AssistantSettings.tsx:263`, `web/src/styles/assistant.css:738-744`,
`web/src/screens/admin/GpuPanel.tsx:452`, `web/src/messages.sfStart.ts`.

**Test.** `web/e2e/admin-frame.spec.ts` compares the positions, widths and heading sizes of the two pages at
both sizes and reads the title of the queue.

**Seen.** The settings with an external provider at 1366x768 and with a local provider at 1920x1080, the
storage page for comparison, and the GPU page at both sizes.

The wrapped button of the user list (S308) and the cut restore command belong to other rows and are unchanged.

## What is left

**Sentences of the manual.** The rules of this round keep the manual unchanged. These places need new text:

- `docs/manual/quality.md:250` says that the start page, the administration and the manual show only the speech
  bubble. This is no longer true. Proposed: "머리글의 `도우미` 단추를 누릅니다. 창 너비가 1200픽셀 이하이면
  말풍선만 보이고, 사용 설명서에서는 900픽셀 이하일 때 말풍선만 보입니다. 도우미는 처음에 닫혀 있습니다. 연 채로 두면 다음에도
  열린 채 시작합니다. 창 너비가 1180픽셀보다 좁으면 항상 닫힌 채 시작합니다." The test
  `web/src/screens/help/manual.test.ts:1769-1770` asserts the old sentence and has to change in the same commit.
- `docs/manual/administrator.md:855` and `docs/manual/pilot.md:74` name the queue "서버의 학습 대기열". The
  screen now says `서버의 학습 대기열(검사 포함)`. Add to the first place: "GPU로 실행하는 검사도 이 목록에
  나옵니다."

**Files that waiting branches hold.** I did not change them. Nothing in them fails:

- `web/e2e/work-layout.spec.ts:69`: a comment says that the panel starts open with the stand-in adapter. It no
  longer does.
- `web/e2e-assistant/journey.spec.ts:183`: a comment says that the start page shows only the icon. It now shows
  the name too.
- `web/src/App.tsx`: still passes `compact` for the pages without a project. It still hides the
  word in the manual, in windows of 900 pixels and below.
- `web/src/screens/help/manual.test.ts`, `web/src/messages.trainingState.ts:113`, `web/src/messages.line.ts` and
  the two `review-state.spec.ts` files use the words "서버의 학습 대기열". This is why the new title keeps them
  and only adds "(검사 포함)". A later batch can choose a smoother name when all these places are free.

**Existing files I changed that the batches do not name.** `web/src/domain/resumeStep.ts`,
`web/src/styles/start.css` and `web/e2e-assistant/local.spec.ts`. No waiting branch changed them when I asked
the tool for this.

**Joining.** I compared a trial merge of this branch and of its base with every work branch of the last three
days. This branch adds no conflict to any of them.

`AGENTS.md` is not in the tree of this base. I read it from the branch that carries it, together with
`CONTRIBUTING.md`.

## What I ran, and where

Nothing was run on the Mac. The hosted runs are on commit 502de3153, the last commit with code.

| Where | What | Result |
|---|---|---|
| Hosted lane `mvg web`, run 51580144366 | typecheck, lint, unit tests, build | success, 2058 unit tests in 209 files passed, among them the three new files |
| Hosted lane `mvg browser`, run 51580734150 | 35 specs of `web/e2e`: the two new ones, those that use a window of 1360 pixels or more, and `smoke`, `narrow` and `admin-setup` | 297 passed, 1 failed (see below) |
| Hosted lane `mvg assistant`, run 51587412945 | the whole folder `web/e2e-assistant`, one run | 46 passed |
| Development server, real backend | `start-rows`, `today-single`, `photo-work` of `web/e2e-http` | 27 passed |
| Development server, team server | `start-join`, `first-guide`, `team-start`, `roles` of `web/e2e-team` | 22 passed |
| Development server, old product code with the new browser specs | `start-rows`, `start-join`, `admin-frame`, `assistant-start` | 2, 1, 3 and 4 failed, as they must |

The two runs of real servers were made on the commit before the last tidying. The only difference to 502de3153
is the place of two import lines in `StartScreen.tsx`, moved so that the branch does not conflict with
fx-secondlabel-1.

**The one failed test** is `training-state.spec.ts › 불량 위치 검출은 유형 선택과 학습 전에 필요한 것과 품질이
모자랄 때 하는 일을 말한다` (line 158). It is case 6c of `hosted-only-failures-2026-12-24.md`: with the fonts of
the hosted machine the start button of the training page stands 8 pixels too low. The measured share in view is
0.826, the same as in the earlier run named there. It does not come from this branch: the test opens the page at a
width of 1280 pixels, where the panel started closed before too, and on the development server the test passed
5 of 5 times with this branch and 5 of 5 times with the old panel code. The repair is assigned there to ds-simple-1
(page) and fx-smallrows-1 (test), so I changed nothing.

**A limit of the check with the old code.** The two cases of `assistant-start.spec.ts` for the approval buttons
fail there because their click closes the panel that had opened by itself, not because of the cut buttons. The proof
for the cut buttons is an earlier run with the new start and without the change of the photo columns: at 1366x768 the
buttons were outside the window. At 1920x1080 they were in view before the change as well.

**Not run.** The whole backend suite (no backend code changed), the whole browser sets of `web/e2e-http` and
`web/e2e-team`, and the specs of `web/e2e` outside the 35 named above.

The pictures of the screens are not in the repository.

No process of mine is left on the development server, and its working copy of this branch is deleted.

## After the examiner

The examiner accepted the code and asked for one correction of text (R1). No behaviour changed.

**The width at which the button shows its name.** The first form of this report, the proposed manual sentence and
the comment in `web/src/assistant/AssistantDock.tsx` said "wider than 900 pixels". That was wrong. I had not seen the
older rule in `help.css:30`. All three places are corrected above. I measured it again on the development server with
the stand-in adapter:

| Page | 900 | 901 | 1200 | 1201 |
|---|---|---|---|---|
| Start page, data page, storage page of the administration | bubble | bubble | bubble | name |
| Manual | bubble | name | name | name |

**The three missing looks.** I made new pictures of the present code and looked at them.

- S353 at 1920x1080: the row without its picture shows the empty bordered place. It has the size of the picture in the
  row below, and the text of both rows starts at the same line.
- S145 after the designation at 1366x768: the row in "이어하기" shows only "다음: 남은 재검 확인", without the mark. The
  row in "재검 확인" keeps its mark. Nothing wraps.
- The GPU page at 1366x768: "서버의 학습 대기열(검사 포함)" stands on one line, and the table below it fits its card.

Nothing had to be changed. The same run repeated `start-rows.spec.ts`: 2 passed. The hosted web lane runs on the commit
that contains this section, so its run number is in the closing message to the coordinator and not here.

**What the examiner forwarded to others.** The case at `web/e2e/work-layout.spec.ts:69` is more than a stale comment: it
was written for the page beside the open panel and now measures the page with the panel closed. The builder stores the
open panel before that test loads the page. A project picture that failed once stays empty until the page is opened
again; that is row S383.
