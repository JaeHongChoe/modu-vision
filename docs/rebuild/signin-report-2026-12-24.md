# Report: the next person at the same PC, and the pages where an administrator manages people (branch `fx-signin-1`, 2026-12-24)

Base: `d07536ddf`. Head of the code: `61cca72c2` (first round: `40419074d`). No server file was changed.

In short: a person who signs in after somebody else at the same browser now starts at the start page (오늘) and sees nothing of the earlier person. "사용 중지" asks first and says afterwards whom it stopped. The user list can be used at 150 % scale without scrolling sideways. The new-user form makes a temporary password, explains each field directly under it, and is no longer a password form to the browser.

Sections 1 to 7 describe the state after both rounds. The second round, point by point, is in section 8; what the merge has to know is in section 9.

## 1. The points

Tests without a file name are in `web/e2e-team/signin.spec.ts`. They run in a browser against a real team server with HTTPS.

### S196: the next person starts at 오늘

What happens now:

- **Sign-out** (also "sign out everywhere"), once the server has confirmed it, throws the whole document away and opens `/`. The next person starts at 오늘, and so does the same person signing in again. `web/src/screens/AccountActions.tsx` (`leave`, `tellOtherTabs`, `openToday`).
- **A sign-in that ran out, then another account**: the document is thrown away and `/` is opened. `web/src/screens/TeamSession.tsx` 473 to 478 for the password form and 374 for the first-password page.
- **A sign-in that ran out, then the same account**: the address is kept and the page asks the server again. While nobody is signed in, only the sign-in form is in the document.
- **The back button**: a browser does not let a page delete its history. Each history entry therefore carries a random mark of the sign-in that opened it. An entry with another mark is not drawn; 오늘 opens instead, so no request of the earlier page is sent. `web/src/screens/OwnPages.tsx`, `web/src/screens/signInKeeping.ts`.
- **A page the browser brings back whole from memory** stays invisible until the server has said who is signed in. `TeamSession.tsx` 292 to 339.
- **Other tabs** are told about a sign-out or sign-in, ask the server who is signed in, and drop their page if it is somebody else. `TeamSession.tsx` 299 and 324. A tab with unsaved work: section 8, point 1.
- An address opened in a tab where nobody was signed in before still opens after the sign-in, as before.

Tests:

- `admin 다음에 같은 브라우저로 로그인한 inspector은(는) 오늘에서 시작하고 앞사람의 화면을 보지 않는다`, and the same title for inspector then admin, and manager then viewer. Each checks four things: 오늘 is open, no request of the earlier page goes out, no text of it is in the document, and the back button does not bring it. The test first proves that the earlier page really sends the request it later looks for.
- `만료된 로그인에 이어 다른 계정이 로그인하면 오늘이고, 같은 계정이면 보던 주소를 서버에서 다시 읽는다`
- `첫 로그인으로 비밀번호를 정한 다음 사람도 앞사람의 주소가 아니라 오늘에서 시작한다`
- `다른 탭과 사내 계정에서 돌아온 주소: 로그인한 사람이 바뀌면 열려 있던 화면을 버린다`
- `브라우저가 되살린 화면은 누구의 로그인인지 확인할 때까지 가린다`. This test sends the browser's page events itself; it does not make the browser restore a page.
- `web/src/screens/signInKeeping.test.ts` (7 tests)

**Unsaved work.** Two drafts lay in the browser without the name of their owner: the photo pairs for restoration training, and the reading regions. The next person saw them, and the reading regions were even uploaded as that person's own draft. In a team they are now kept per account. A draft of an earlier version has no owner recorded; it is neither shown nor deleted. An installation without sign-in keeps its old keys. Files: `web/src/domain/reading.ts`, `web/src/screens/reading/useDraft.ts`, `web/src/screens/enhancement/usePairDraft.ts`, `web/src/screens/enhancement/PairedTraining.tsx`. Tests: `사진 쌍과 읽기 영역의 초안은 다음 계정에 보이지 않고 그 계정의 초안으로 올라가지 않는다`; `reading.test.ts` (one test added); `usePairDraft.test.ts` (2 tests).

### S192, the question: stopping a person

"사용 중지" opens a question that names the person. It says that the person is signed out everywhere and cannot sign in again, that roles and records stay, that "사용 재개" reverses it, and that held photos are not released at once but 30 minutes after they were taken, or earlier if a manager or administrator takes them over or releases them. "아니요" changes nothing. Afterwards a message names the person and what happened. No number of held photos is given.

Files: `TeamSession.tsx` (`UsersScreen`, the dialog at 1078), `web/src/messages.signin.ts` (`stopUser`). Test: `사용 중지는 묻기 전에는 아무것도 하지 않고, 아니요면 그대로이며, 끝나면 누구를 중지했는지 알린다`.

### S175: the user list at 150 % scale

At a window of 911x512 the list is about 630 px wide, too narrow for one line per person. Below 860 px of list width a person takes two lines: name, role, sign-in method and state above; all controls below. At 1366 and 1920 px the table is as before. File: `web/src/screens/team.css` 428 to the end. Test: `150% 배율(911x512)에서도 사용자 줄의 단추와 입력란이 옆으로 넘기지 않고 모두 창 안에 있다`, with and without the company sign-in column.

### S146: the temporary password and the hints

"임시 비밀번호 만들기" fills the field with four groups of four characters from `crypto.getRandomValues`, without characters that are easily confused (such as 0 and o, 1 and l). After the person is added, the password stands in a box with "비밀번호 복사" and "화면에서 지우기" until it is cleared or the page is left. It is in no storage and no log of the browser. Each hint stands directly under its field; the rule for passwords opens with "규칙 보기".

Files: `web/src/screens/admin/temporaryPassword.ts`, `web/src/screens/admin/UsersNewForm.tsx` 94 and 263, `web/src/screens/admin/Handover.tsx`. Tests: `temporaryPassword.test.ts`, which gives 1,000 generated passwords to the server's own rule (`backend/password_policy.py`) and checks that two in a row differ; `만든 임시 비밀번호로 추가한 사람이 로그인하고, 비밀번호는 전달할 때까지만 화면에 있다`.

### S203: the browser does not offer to save the other person's password

**What I set.** The field is now an ordinary text field (`type="text"`, `autocomplete="off"`, no spell check, no automatic capitals), `UsersNewForm.tsx` 245 to 262. The reset field of the user list follows in section 8, point 4. The administrator has to read the password to hand it over, so hiding it had no use. The messages for a refused password are now chosen by the name of the field, not by its type (`accountValidation.ts`).

**How I checked it.** I opened Chromium's own page about its password manager (`chrome://password-manager-internals`), added one person with the old field and one with the new field, and compared the logs. With the old field Chromium lists the form as a password form with a user name and a password. With the new field the form is no longer in that list. **What this does not show:** the test server has a self-made certificate, and Chromium saves no password on such a page in either case. So I did not see the "save password?" window itself, neither before nor after. Edge, Firefox and Safari were not checked.

### S222: one line about roles

The new-user form says what the team default role "보기 전용" allows (viewing and downloading reports) and that the roles for judging, labelling and training are given here or in "프로젝트 설정 → 사람과 역할". `messages.signin.ts` (`roleLine`), `UsersNewForm.tsx` 286.

## 2. What the product keeps in the browser

"Next sign-in" means the sign-in of another person in the same browser.

| What | Where | Whose | At the next sign-in |
| --- | --- | --- | --- |
| Answers of the server (query cache), open forms, training settings being edited, zoom and image adjustments, pixel blocks, undo steps | memory | the person | gone with the document |
| History entries of the tab (addresses, mark of the sign-in) | browser history | the person | stay, but the page is not drawn; 오늘 opens |
| `mv-signin`: internal account number, random mark | sessionStorage | the tab | overwritten |
| `mv-signin-person`: internal account number | localStorage | the browser | overwritten; the change tells the other tabs |
| `mv-unsaved-action`: kind of the action that was refused, and the time | sessionStorage | the person | shown once to whoever signs in next, without name or content; the manual describes it, unchanged |
| `mv-assistant-run:*`: last assistant run looked at | localStorage | the person | **new: deleted** |
| `mv-field-notice-dismissed`: closed notices of the start page | localStorage | the person | **new: deleted** |
| `mv-reading-draft:…`, reading regions; `unsent` in the copy marks a change the server has not confirmed | localStorage (and per person on the server) | the person | **new: per account**, stays for its owner; an unsent change is saved when its owner opens the page again |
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

## 4. What ran in the first round, and where

The runs of the second round are in section 8.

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

## 5. What I looked at in the first round

I took pictures on the development server and viewed them at full size. They are not in the repository. They show the state of `4be55df59` except for two sentences that changed after them (the effect of stopping, and the message afterwards).

- **Sign-in, 1366x768 and 1920x1080:** the form stands in the middle, nothing is cut off.
- **New-user form, 1366x768 and 1920x1080:** three fields side by side, each hint under its field, the button for the temporary password under the password field. At 1366x768 the button "사용자 추가" was at the lower edge; section 8, point 5 changed that. The box with the password to hand over stands above the fields.
- **User list, 1366x768:** as before, one table; "사용 중지" stands on a second line in the last column. At 1920x1080 everything was on one line. Since the second round each person has one more button; see section 8, point 6.
- **User list at 150 % (911x512):** two lines per person, all controls inside the window, no sideways scrolling. The question about stopping fits completely.
- A refusal message sticks to the top of the window while scrolling and covers a strip of the list. It did so before; I left it.

## 6. What I left open, and why

- **Manual.** `docs/manual/administrator.md` is being changed on many other branches, so I did not touch it. Proposed sentences:
  - after step 5 of adding a person: "`임시 비밀번호 만들기`를 누르면 규칙에 맞는 임시 비밀번호가 만들어집니다. 추가한 뒤 화면에 한 번 표시되며, 화면을 떠나면 다시 볼 수 없습니다."
  - at "사용 중지": "`사용 중지`를 누르면 확인 창이 나옵니다. 중지한 사람은 모든 기기에서 로그아웃됩니다. 맡은 사진은 맡은 지 30분이 지나거나 담당자·관리자가 해제할 때 풀립니다."
- **The administrator's own row in the user list** keeps a hidden password field and its confirmation. That is the administrator's own password, so an offer of the browser to save it is right, and there is nothing to hand over.
- **Held photos of a stopped person**: number and immediate release are a later batch.
- **The browser's own history list** (not the back button) still shows addresses and titles of earlier pages. A web page cannot delete them; opening one follows the rights of the person who is signed in.
- **Unused texts**: `usernameHelp`, `displayNameHelp` and `passwordHelp` in `web/src/messages.ts` are no longer used by the form.
- **The reading half of the draft test** needs a server that offers text reading. Elsewhere, the hosted machines included, it records "not available here" and checks only the photo pairs. On the development server I ran it with `MODU_OCR_WEIGHTS` pointing to empty placeholder files, as the backend tests do; no reading model runs in it.

## 7. For the update notes

"이 버전부터 저장하지 않은 작업의 초안은 계정마다 따로 보관하며, 작성자가 기록되지 않은 이전 버전의 초안은 더 이상 표시하지 않습니다."

(From this version unsaved work is kept per account; drafts of earlier versions without an owner are no longer shown.)

## 8. The second round

Tests without a file name are in `web/e2e-team/signin.spec.ts`.

### Point 1: the tab of the earlier person that stays open

When a tab learns that somebody else is signed in, it hides its page and sends no further request. Only then does it try to open 오늘. If the browser asks because of unsaved work and the person stays, the earlier page is taken out of the document. What stands there is "로그인한 사람이 바뀌었습니다", one sentence, and the button "오늘 열기". The unsaved work is lost at that moment; it is not sent under the new person's sign-in.

- Files: `web/src/screens/TeamSession.tsx` 242 to 252 (`giveUp`) and 340; `web/src/screens/OtherPerson.tsx`; `web/src/api/ownSignIn.ts`; `web/src/main.tsx` 21 and 32.
- How a late request is held back: the cookie that protects requests changes at every sign-in and can be read by the page. Before each request the page compares it. If it changed, the page asks the server once who is signed in, and sends nothing if it is somebody else.
- Test: `저장하지 않은 박스가 있는 앞사람의 탭에 남기로 해도 앞사람의 화면과 요청은 없다`; `web/src/api/ownSignIn.test.ts` (5 tests).

### Point 2: the reading draft that was not sent yet

The draft is sent only while its owner is signed in. Otherwise it stays in the browser under its owner's key, marked as unsent. When the owner opens the page again and the server's draft has not changed since, it is saved on. If the server's draft did change in the meantime (another PC), the server's draft is shown and the unsent change is dropped, as before.

- Files: `web/src/screens/reading/useDraft.ts` 80 to 125 and 145 to 180; `web/src/domain/reading.ts` 225 to 270.
- Test: `저장하지 못한 읽기 초안은 다음 사람의 로그인으로 보내지 않고, 본인이 다시 열면 이어서 저장한다` (needs a server that offers text reading; elsewhere it is skipped with a note); `web/src/domain/reading.test.ts` (one test added).
- **Photo pairs have no such late send.** They are kept only in the browser and reach the server only when the person presses the training button.

### Point 3: a company sign-in tells the other tabs

The page that comes back from the company sign-in learns who it is when it first enters the product. If that is somebody other than the last person of this browser, it tells the other tabs there.

- File: `web/src/screens/signInKeeping.ts` 52 to 65.
- Test: `사내 계정으로 다른 사람이 로그인해도 열려 있던 다른 탭이 곧바로 오늘을 연다`.
- If the browser gives the page no storage, the tabs are not told. They then notice at the next focus, at the next request, or within 60 seconds.

### Point 4: "비밀번호 재설정" in the user list

For every other person the field is an ordinary text field with the button "임시 비밀번호 만들기", which uses the same function as the new-user form. After the reset the password stands in the same box above the list until it is cleared or the page is left.

- Files: `web/src/screens/admin/ResetPassword.tsx` 31 and 62 to 86; `web/src/screens/admin/Handover.tsx`; `TeamSession.tsx` 721 and 873.
- Test: `사용자 목록에서 재설정한 임시 비밀번호로 그 사람이 로그인하고, 비밀번호는 전달할 때까지만 화면에 있다`. It also checks that the field is no password field and that the password is in no storage and no console message.

### Point 5: "사용자 추가" in view at 1366x768

The hint under the password is one line. The rest of the earlier text (the rule, and why the password is shown) opens with "규칙 보기" beside the button for the temporary password.

- File: `UsersNewForm.tsx` 243 to 283.
- Test: `1366x768에서 새 사용자 양식의 추가 단추가 화면을 내리지 않아도 보인다`.

### Point 6: the look

Pictures from the development server, viewed at full size, outside the repository, in the state of `8f24fd74c`:

- The form at 1366x768: "사용자 추가" and the lower edge of the card are in view. At 1920x1080 the list begins below it. At 911x512 the form needs scrolling.
- The question before stopping at 1366x768, 1920x1080 and 911x512: complete, with both buttons.
- The message afterwards at the same three sizes: one line at 1920x1080, two lines at the others, nothing cut off.
- The page "로그인한 사람이 바뀌었습니다" at the same three sizes.
- The box after a reset at 911x512: password, both buttons and the row of the person are in view.
- **The cost of point 4:** a person takes two lines at 1920x1080 and three at 1366x768 (four with a connected company account), because of the additional button. A long list becomes longer.

### S279: signing in at an administration address

Done, not dropped. The case in the row (an administrator signs out on an administration page, an inspector signs in in that window) already opened 오늘 since the first round, because signing out opens `/`. What remained: a person who is no administrator opens an administration address in a fresh tab and signs in there with a password. That now opens 오늘 as well. An administrator gets the address. A person who is already signed in and types such an address still reads why it is refused.

- File: `TeamSession.tsx` 192 to 195, 374 and 475.
- Test: `관리 화면의 주소에서 로그인해도 관리자가 아니면 오늘이고, 관리자면 그 화면이다`.
- Not covered: the same in a fresh tab with the **company** sign-in. It returns to the address, and the refusal page appears.

### Found on the way: the company sign-in button could disappear

If several requests were refused at the same moment when a sign-in ended, the sign-in page could stay without the button "사내 계정으로 로그인" until it was reloaded. This was in the product before this branch. The second refusal threw away the list of sign-in methods while it was being read again. That list is now kept (`signInKeeping.ts`, `dropAnswers`).

The company test repeated: before the change 7 of 24 and 6 of 16 runs failed; after it, 48 of 48 passed (16 rounds of three tests). Test: `로그인이 끝날 때 여러 요청이 함께 거절되어도 사내 계정 단추가 남는다`.

### What this round leaves open

- **Photo uploads** do not go through the check of point 1; they use a separate way of sending in `web/src/api/http/client.ts`, which six other branches hold. An upload in several parts, running in a tab where the earlier person chooses to stay, could go on under the new sign-in. The remedy is the same check before each part, a small change in that file after the merge.
- **Account requests** are checked in the user list and in the new-user form, not in general; the general place is `web/src/api/session.ts`, which `ft-winclient-1` holds.

### Runs of the second round

Nothing was run on the Mac. `61cca72c2` differs from `8f24fd74c` in one statement of `web/src/domain/reading.ts` (how the stored reading draft is read); the specs that use it ran again.

| What | Where | Commit | Result |
| --- | --- | --- | --- |
| Typecheck, lint, unit tests, build | hosted, run `51415809035` | `61cca72c2` (head) | success |
| Typecheck, lint, all unit tests of `web/` | development server | `61cca72c2` | no finding; 210 files, 2,068 passed |
| All browser specs against a team server (`web/e2e-team`) | hosted, run `51411740874` | `8f24fd74c` | 94 passed, 1 failed, 3 skipped |
| `signin.spec.ts`, with text reading offered (placeholder files) | development server | `61cca72c2` | 18 passed |
| `e2e-http/reading-draft` (real backend, no sign-in) | development server | `61cca72c2` | 1 passed |
| `e2e/enhancement` and `e2e/reading-draft` (built bundle, fake backend) | development server | `61cca72c2` | 6 passed |
| `admin-setup`, `accounts`, `sso` | development server | `8f24fd74c` | 35 passed |
| `e2e-assistant/journey` and `session` | development server | `8f24fd74c` | 25 passed |

The failed test is the same as in the first round, `admin-setup.spec.ts :: 관리자: 요약은 서버의 계정·백업·사전 학습 상태와 같고, 구성원은 승인 정보를 읽기만 한다`, for the same reason: pretrained files are switched off on the hosted machine. It passed on the development server (in the 35). The hosted run does not name its three skipped tests. By their conditions they are the two of section 4 and the reading-draft test of point 2, which needs text reading; that one passed on the development server.

An earlier hosted run, `51414231940`, failed at lint with one unused variable of mine. My own lint command on the development server had not checked any file, because of a mistake in my script. Both are corrected.

The whole backend suite was not run; no backend file was changed.

## 9. At the merge

- **Two existing specs were changed.** `web/e2e-team/accounts.spec.ts`: one answer to the question before stopping. `web/e2e-team/admin-setup.spec.ts`: the same answer at three places; 오늘 instead of the refusal page for the next person; the reset field is found by its name (`input[name=password]`), because it is no password field any more; one more click on "화면에서 지우기", because the password stays until it is handed over. A branch that changes these files, or stops a person or resets a password in its own spec, needs the same.
- **The rule for every later branch:** a new key in the browser's storage with content of a person carries the account in its name, or it stands in `DROPPED` in `web/src/screens/signInKeeping.ts`. Otherwise the next person at the same PC sees it.
- **A new way of sending requests** that does not use the product's API client has to use `ownFetch` or `ownSignIn` from `web/src/api/ownSignIn.ts`.
- **Run together** with `reopen.spec.ts` of `ft-winclient-1`: `signin`, `accounts`, `admin-setup` and `sso` (all in `web/e2e-team`). Both branches decide what a window shows when it opens again. I did not run them together.
