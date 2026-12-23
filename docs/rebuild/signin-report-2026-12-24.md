# Report: the next person at the same PC, and the pages where an administrator manages people (branch `fx-signin-1`, 2026-12-24)

Base: `d07536ddf`. Head of the code: `40419074d`. No server file was changed.

In short: a person who signs in after somebody else at the same browser now starts at the start page (오늘) and sees nothing of the earlier person. "사용 중지" asks first and says afterwards whom it stopped. The user list can be used at 150 % scale without scrolling sideways. The new-user form makes a temporary password, explains each field directly under it, and is no longer a password form to the browser.

## 1. The points

Tests without a file name are in `web/e2e-team/signin.spec.ts`. They run in a browser against a real team server with HTTPS.

### S196: the next person starts at 오늘

What happens now:

- **Sign-out** (also "sign out everywhere"), once the server has confirmed it, throws the whole document away and opens `/`. The next person starts at 오늘, and so does the same person signing in again. `web/src/screens/AccountActions.tsx` (`leave`, `tellOtherTabs`, `openToday`).
- **A sign-in that ran out, then another account**: the document is thrown away and `/` is opened. `web/src/screens/TeamSession.tsx` 341 and 438, for the password form and for the first-password page.
- **A sign-in that ran out, then the same account**: the address is kept and the page asks the server again. While nobody is signed in, only the sign-in form is in the document.
- **The back button**: a browser does not let a page delete its history. Each history entry therefore carries a random mark of the sign-in that opened it. An entry with another mark is not drawn; 오늘 opens instead, so no request of the earlier page is sent. `web/src/screens/OwnPages.tsx`, `web/src/screens/signInKeeping.ts`.
- **A page the browser brings back whole from memory** stays invisible until the server has said who is signed in. `TeamSession.tsx` 289 to 305.
- **Other tabs** are told about a sign-out or sign-in, ask the server who is signed in, and drop their page if it is somebody else. `TeamSession.tsx` 294.
- An address opened in a tab where nobody was signed in before still opens after the sign-in, as before.

Tests:

- `admin 다음에 같은 브라우저로 로그인한 inspector은(는) 오늘에서 시작하고 앞사람의 화면을 보지 않는다`, and the same title for inspector then admin, and manager then viewer. Each checks four things: 오늘 is open, no request of the earlier page goes out, no text of it is in the document, and the back button does not bring it. The test first proves that the earlier page really sends the request it later looks for.
- `만료된 로그인에 이어 다른 계정이 로그인하면 오늘이고, 같은 계정이면 보던 주소를 서버에서 다시 읽는다`
- `첫 로그인으로 비밀번호를 정한 다음 사람도 앞사람의 주소가 아니라 오늘에서 시작한다`
- `다른 탭과 사내 계정에서 돌아온 주소: 로그인한 사람이 바뀌면 열려 있던 화면을 버린다`
- `브라우저가 되살린 화면은 누구의 로그인인지 확인할 때까지 가린다`. This test sends the browser's page events itself; it does not make the browser restore a page.
- `web/src/screens/signInKeeping.test.ts` (6 tests)

**Unsaved work.** Two drafts lay in the browser without the name of their owner: the photo pairs for restoration training, and the reading regions. The next person saw them, and the reading regions were even uploaded as that person's own draft. In a team they are now kept per account. A draft of an earlier version has no owner recorded; it is neither shown nor deleted. An installation without sign-in keeps its old keys. Files: `web/src/domain/reading.ts`, `web/src/screens/reading/useDraft.ts`, `web/src/screens/enhancement/usePairDraft.ts`, `web/src/screens/enhancement/PairedTraining.tsx`. Tests: `사진 쌍과 읽기 영역의 초안은 다음 계정에 보이지 않고 그 계정의 초안으로 올라가지 않는다`; `reading.test.ts` (one test added); `usePairDraft.test.ts` (2 tests).

### S192, the question: stopping a person

"사용 중지" opens a question that names the person. It says that the person is signed out everywhere and cannot sign in again, that roles and records stay, that "사용 재개" reverses it, and that held photos are not released at once but 30 minutes after they were taken, or earlier if a manager or administrator takes them over or releases them. "아니요" changes nothing. Afterwards a message names the person and what happened. No number of held photos is given.

Files: `TeamSession.tsx` 743 and 1019 to 1029, `web/src/messages.signin.ts` (`stopUser`). Test: `사용 중지는 묻기 전에는 아무것도 하지 않고, 아니요면 그대로이며, 끝나면 누구를 중지했는지 알린다`.

### S175: the user list at 150 % scale

At a window of 911x512 the list is about 630 px wide, too narrow for one line per person. Below 860 px of list width a person takes two lines: name, role, sign-in method and state above; all controls below. At 1366 and 1920 px the table is as before. File: `web/src/screens/team.css` 428 to the end. Test: `150% 배율(911x512)에서도 사용자 줄의 단추와 입력란이 옆으로 넘기지 않고 모두 창 안에 있다`, with and without the company sign-in column.

### S146: the temporary password and the hints

"임시 비밀번호 만들기" fills the field with four groups of four characters from `crypto.getRandomValues`, without characters that are easily confused (such as 0 and o, 1 and l). After the person is added, the password stands in a box with "비밀번호 복사" and "화면에서 지우기" until it is cleared or the page is left. It is in no storage and no log of the browser. Each hint stands directly under its field.

Files: `web/src/screens/admin/temporaryPassword.ts`, `web/src/screens/admin/UsersNewForm.tsx`. Tests: `temporaryPassword.test.ts`, which gives 1,000 generated passwords to the server's own rule (`backend/password_policy.py`) and checks that two in a row differ; `만든 임시 비밀번호로 추가한 사람이 로그인하고, 비밀번호는 전달할 때까지만 화면에 있다`.

### S203: the browser does not offer to save the other person's password (new-user form only)

**What I set.** The field is now an ordinary text field (`type="text"`, `autocomplete="off"`, no spell check, no automatic capitals), `UsersNewForm.tsx` 285 to 299. The administrator has to read the password to hand it over, so hiding it had no use. The messages for a refused password are now chosen by the name of the field, not by its type (`accountValidation.ts`).

**How I checked it.** I opened Chromium's own page about its password manager (`chrome://password-manager-internals`), added one person with the old field and one with the new field, and compared the logs. With the old field Chromium lists the form as a password form with a user name and a password. With the new field the form is no longer in that list. **What this does not show:** the test server has a self-made certificate, and Chromium saves no password on such a page in either case. So I did not see the "save password?" window itself, neither before nor after. Edge, Firefox and Safari were not checked.

### S222: one line about roles

The new-user form says what the team default role "보기 전용" allows (viewing and downloading reports) and that the roles for judging, labelling and training are given here or in "프로젝트 설정 → 사람과 역할". `messages.signin.ts` (`roleLine`), `UsersNewForm.tsx` 311.

## 2. What the product keeps in the browser

"Next sign-in" means the sign-in of another person in the same browser.

| What | Where | Whose | At the next sign-in |
| --- | --- | --- | --- |
| Answers of the server (query cache), open forms, training settings being edited, zoom and image adjustments, pixel blocks, undo steps | memory | the person | gone with the document |
| History entries of the tab (addresses, mark of the sign-in) | browser history | the person | stay, but the page is not drawn; 오늘 opens |
| `mv-signin`: internal account number, random mark | sessionStorage | the tab | overwritten |
| `mv-signin-person`: internal account number | localStorage | the browser | overwritten |
| `mv-unsaved-action`: kind of the action that was refused, and the time | sessionStorage | the person | shown once to whoever signs in next, without name or content; the manual describes it, unchanged |
| `mv-assistant-run:*`: last assistant run looked at | localStorage | the person | **new: deleted** |
| `mv-field-notice-dismissed`: closed notices of the start page | localStorage | the person | **new: deleted** |
| `mv-reading-draft:…`, reading regions | localStorage (and per person on the server) | the person | **new: per account**, stays for its owner |
| `mv-enh-pairs-…`, `mv-enh-job-…`, photo pairs and the last job | localStorage | the person | **new: per account**, stays for its owner |
| The same three keys from earlier versions, without owner | localStorage | unknown | not shown, not deleted |
| `mv-mask-recovery`: unsaved region drawings | IndexedDB | the person, by account number | stays, shown only to its owner (as before) |
| `mv-first-guide:v1:<account>`: guide seen | localStorage | the person, by account number | stays (as before) |
| `mv-theme`, `mv.thumbSize`, `mv-editor-panels`, `mv-assistant-open`, `mv.drafts.auto.<project>` | localStorage | display settings of the PC | stay; nothing about a person's work |
| `mv-normal-declined:<project>` | localStorage | the PC, only with old servers | stays |
| Session and request-protection cookies | cookies | the sign-in | replaced |
| Device marker (not readable by the page, 400 days) | cookie, one per account | the account on this PC | stays; it only counts failed sign-ins |
| Files of the application (`/assets/`) | browser cache | nobody | stay; every other answer, photos included, is sent with `no-store` |

A draft that stays for its owner can still be read by somebody who opens the browser's developer tools on the same PC user account. The product does not show it.

## 3. What the server does when a person is stopped

`update_user` in `backend/engine/shared_accounts.py` 611 to 649, called by `PATCH /api/session/users/{id}` in `backend/team_server.py`:

1. It refuses to stop the last administrator in use and the last owner of a project.
2. It marks the account as stopped and deletes all of its sessions, so the next request from any device is refused.
3. It writes an entry to the audit log.
4. It does not touch project roles or held photos.

A stopped account can sign in neither with a password nor with the company account (`backend/team_sso.py` 542). Held photos run out 30 minutes after they were taken (`CLAIM_TTL`, `backend/api/v2/review_claims.py` 14). A manager or administrator can take them over or release them earlier (`backend/api/v2/review_queue.py` 935 to 952).

## 4. What ran, and where

Nothing was run on the Mac. "Development server" and "hosted" (GitHub Actions) are named with each count.

| What | Where | Commit | Result |
| --- | --- | --- | --- |
| Typecheck, lint, unit tests, build | hosted, run `51401444750` | `40419074d` (head) | success |
| All unit tests of `web/` | development server | `4be55df59` | 209 files, 2,061 passed |
| All browser specs against a team server (`web/e2e-team`) | hosted, run `51398848905` | `4be55df59` | 88 passed, 1 failed, 2 skipped |
| `signin.spec.ts` | development server | `4be55df59` | 11 passed |
| The draft test of `signin.spec.ts` with text reading offered | development server | `4be55df59` | 1 passed, reading half checked |
| The stop, password and 150 % tests of `signin.spec.ts` | development server | `40419074d` | 3 passed |
| `admin-setup`, `accounts`, `sso` | development server | `40419074d` | 35 passed |
| `e2e-assistant/journey` and `session` (sign-out and expired sign-in) | development server | `40419074d` | 25 passed |
| `e2e-http/reading-draft` (real backend, no sign-in) | development server | `40419074d` | 1 passed |
| `e2e/enhancement` and `e2e/reading-draft` (built bundle, fake backend) | development server | `40419074d` | 6 passed |

`40419074d` differs from `4be55df59` in one sentence only, the message after a person was stopped.

The one failed test is `admin-setup.spec.ts :: 관리자: 요약은 서버의 계정·백업·사전 학습 상태와 같고, 구성원은 승인 정보를 읽기만 한다`. The hosted machine has pretrained files switched off, so another sentence stands on the page than the one the test expects. On the development server the same test passed (in the 35 above).

The two skipped tests are not from this branch: by their conditions they are `manual-capture.spec.ts` (runs only when pictures for the manual are wanted) and `rehearsal.spec.ts` (needs its own installation). The rehearsal signs out and expects the sign-in form; I read that part and it still fits, but I did not run it.

An earlier hosted run, `51395992396` on `25dd94019`, had 51 passed and 8 failed. Seven were mine: two from the narrow layout reaching 1366 px, two from an empty status line in the form, three from mistakes in the new spec. All seven are corrected. The eighth is the test above.

Two existing specs were adapted because the behaviour changed: `accounts.spec.ts` and `admin-setup.spec.ts` now answer the question before stopping a person, and `admin-setup.spec.ts` expects 오늘 for the next person.

The whole backend suite was not run; no backend file was changed.

**One mistake of mine.** My first look on the development server used a port that the test server of another worker (`vw-join-1`) already held. It opened the sign-in page there and sent one sign-in as `admin` with the public test password, which was refused. That server may have counted one failed sign-in. It was not the team demo. The later runs used another port and first checked that it was free.

## 5. What I looked at

I took pictures on the development server and viewed them at full size. They are not in the repository. They show the state of `4be55df59` except for two sentences that changed after them (the effect of stopping, and the message afterwards).

- **Sign-in, 1366x768 and 1920x1080:** the form stands in the middle, nothing is cut off.
- **New-user form, 1366x768 and 1920x1080:** three fields side by side, each hint under its field, the button for the temporary password under the password field. At 1366x768 the button "사용자 추가" is at the lower edge and needs a little scrolling, because the password hint takes five lines. The box with the password to hand over stands above the fields.
- **User list, 1366x768:** as before, one table; "사용 중지" stands on a second line in the last column. At 1920x1080 everything is on one line.
- **User list at 150 % (911x512):** two lines per person, all controls inside the window, no sideways scrolling. The question about stopping fits completely.
- A refusal message sticks to the top of the window while scrolling and covers a strip of the list. It did so before; I left it.

## 6. What I left open, and why

- **Manual.** `docs/manual/administrator.md` is being changed on many other branches, so I did not touch it. Proposed sentences:
  - after step 5 of adding a person: "`임시 비밀번호 만들기`를 누르면 규칙에 맞는 임시 비밀번호가 만들어집니다. 추가한 뒤 화면에 한 번 표시되며, 화면을 떠나면 다시 볼 수 없습니다."
  - at "사용 중지": "`사용 중지`를 누르면 확인 창이 나옵니다. 중지한 사람은 모든 기기에서 로그아웃됩니다. 맡은 사진은 맡은 지 30분이 지나거나 담당자·관리자가 해제할 때 풀립니다."
- **"비밀번호 재설정" in the user list** still uses hidden password fields, so a browser may offer to save that password. The task named the new-user form only.
- **Held photos of a stopped person**: number and immediate release are a later batch.
- **The browser's own history list** (not the back button) still shows addresses and titles of earlier pages. A web page cannot delete them; opening one follows the rights of the person who is signed in.
- **Unused texts**: `usernameHelp`, `displayNameHelp` and `passwordHelp` in `web/src/messages.ts` are no longer used by the form.
- **The reading half of the draft test** needs a server that offers text reading. Elsewhere, the hosted machines included, it records "not available here" and checks only the photo pairs. On the development server I ran it with `MODU_OCR_WEIGHTS` pointing to empty placeholder files, as the backend tests do; no reading model runs in it.

## 7. For the update notes

"이 버전부터 저장하지 않은 작업의 초안은 계정마다 따로 보관하며, 작성자가 기록되지 않은 이전 버전의 초안은 더 이상 표시하지 않습니다."

(From this version unsaved work is kept per account; drafts of earlier versions without an owner are no longer shown.)
