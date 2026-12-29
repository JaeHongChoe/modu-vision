// 팀 서버를 새로 띄우는 first-two-days.sh에서 실행합니다.
import console from 'node:console';
import process from 'node:process';
import { chromium } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { loadavg } from 'node:os';

import { copyFileSync, writeFileSync } from 'node:fs';

const { OWNER, INITIAL, ENGINEER, TEMPORARY, WALK, SHOTS, URL } = process.env;
const secret = () => randomBytes(24).toString('base64');
const password = secret();
const colleague = 'c' + randomBytes(4).toString('hex');
const temporary = secret();
const replacement = secret();
const reset = secret();
const browser = await chromium.launch();
const small = { width: 1366, height: 768 };
const large = { width: 1920, height: 1080 };
const viewport = process.env.WIDTH === '1920' ? large : small;
const p = await browser.newPage({ ignoreHTTPSErrors: true, viewport });
p.setDefaultTimeout(30000);
const wait = (ms) => p.waitForTimeout(ms);
const t = (name) => p.getByText(name, { exact: true }).filter({ visible: true });
const b = (name) => p.getByRole('button', { name, exact: true });
const q = (s) => p.locator(s);
const body = () => q('body').innerText();
const input = (i) => q('input:visible').nth(i);
let n = 0,
  total = 0;

const rx = (re) => p.getByRole('button', { name: re });
const key = (k) => step(() => p.keyboard.press(k));
const shot = async (name) => {
  await wait(500);
  const save = () =>
    p.screenshot({ path: SHOTS + '/' + name + '-' + p.viewportSize().width + '.png' });
  await save();
  if (
    viewport === small &&
    [
      'again',
      'running',
      'corrected',
      'settled',
      'review',
      'score',
      'firstop',
      'files',
      'compare',
      'unseen',
      'switch',
      'history',
      'recorded',
      'operating',
      'keys',
    ].includes(name)
  ) {
    await p.setViewportSize(large);
    await wait(250);
    await save();
    await p.setViewportSize(small);
    await wait(250);
  }
};
async function download(label, name) {
  const event = p.waitForEvent('download', { timeout: 60000 });
  await c(label);
  await (await event).saveAs(WALK + '/' + p.viewportSize().width + '-' + name);
}
async function put(i, name) {
  const source = i === -1 ? 'first/양품/broken.png' : 'arrivals/' + i + '.png';
  copyFileSync(WALK + '/' + source, WALK + '/inputs/feed/' + name + '.png');
  await wait(8500);
}

async function step(f) {
  const start = Date.now();
  await f();
  await wait(300);
  total += Date.now() - start;
  console.log(++n, total, Math.round(loadavg()[0]));
}
const c = async (l) => {
  const target = typeof l === 'string' ? t(l) : l;
  const box = await target.boundingBox();
  if (box && (box.y < 0 || box.y + box.height > p.viewportSize().height))
    console.log('화면 밖', n + 1, Math.round(box.y));
  await step(() => target.click());
};
const fill = (l, v) =>
  step(async () => {
    try {
      await l.fill(v);
    } catch {
      // 오류 기록에도 입력값을 남기지 않습니다.
      throw Error('입력 위치를 확인하십시오.');
    }
  });
async function folder(name) {
  const pick = p.waitForEvent('filechooser');
  await c('폴더 선택');
  const choice = await pick;
  await step(() => choice.setFiles(WALK + '/' + name));
}
async function signin(user, pass) {
  await fill(input(0), user);
  await fill(input(1), pass);
  await c(b('로그인'));
}
async function logout(user) {
  await c(t(user).first());
  await c('로그아웃');
  await b('로그인').waitFor();
}
async function train(label, end) {
  const start = Date.now();
  await c(b(label));
  if (label === '다시 학습') {
    await wait(5000);
    await shot('running');
  }
  const ready = p
    .getByText(/^(새 모델 )?결과 보기$/)
    .filter({ visible: true })
    .first();
  await Promise.race([
    ready.waitFor({ timeout: 1800000 }),
    p.getByText(end).first().waitFor({ timeout: 1800000 }),
  ]);
  console.log('완료', Date.now() - start);
  await p.getByText(end).first().waitFor({ timeout: 1800000 });
  console.log('학습 대기(ms)', Date.now() - start, loadavg());
}
async function files(stage) {
  if (!(await t('결과 파일(CSV) 내려받기').isVisible())) await c('보고서·파일');
  for (const kind of ['CSV', 'HTML', 'XLSX']) {
    if (kind === 'HTML') await c(p.getByRole('button', { name: /^현장 검사 보고서/ }));
    const name = kind === 'CSV' ? '결과 파일(CSV) 내려받기' : kind + '로 내려받기';
    await download(name, stage + '.' + kind.toLowerCase());
  }
}
async function review() {
  const seen = new Set();
  await c(rx(/^확인 시작/).first());
  await rx(/^합격으로 확정/)
    .first()
    .waitFor();
  await shot('review');
  await t('확인 단축키 보기').click();
  await shot('keys');
  await t('확인 단축키 보기').click();
  while (seen.size < 20) {
    const text = await body();
    if (await t('검사 결과로 돌아가기').isVisible()) break;
    if (await t('남은 사진 없음').isVisible()) break;
    const file = text.match(/inspect\d+\.png/)?.[0];
    if (!file || seen.has(file)) throw Error('다음 사진을 확인하십시오.');
    seen.add(file);
    const good = /[02468]\.png/.test(file);
    await q('.review[data-confirm-photo]').waitFor();
    await c(rx(good ? /^합격으로 확정/ : /^불합격으로 확정/).first());
    await wait(400);
  }
  await c((await t('남은 사진 없음').isVisible()) ? '목록으로' : '검사 결과로 돌아가기');
  await wait(600);
  await c(p.getByRole('radio', { name: '전체', exact: true }));
}
async function dayOne() {
  await p.goto(URL);
  await b('로그인').waitFor();

  await signin(ENGINEER, TEMPORARY);
  await b('비밀번호 바꾸기').waitFor();

  await fill(input(0), password);
  await fill(input(1), password);
  await c(b('비밀번호 바꾸기'));
  await t('샘플로 시작').waitFor();
  await shot('today');
  await c('확인했습니다');
  await c('샘플로 시작');
  await c('다음: 학습');
  await train('학습 시작', /샘플 결과입니다/);
  await shot('sample');
  await c('오늘로');
  await c('양품/불량 분류');
  await fill(p.getByRole('textbox'), '원판 표면');
  await c('프로젝트 만들기');
  await folder('first');
  await t('양품 · 21장').waitFor();
  await shot('photos');
  await c(t('닫기').first());
  await c('양품 · 21장');
  await c('중복 확인');
  await c('사본 1장 삭제');
  await c('영구 삭제');
  await c('다음: 학습');
  await train('학습 시작', /^운영 준비$/);
  await wait(800);
  await shot('score');
  await c('운영 준비로 이동');
  await c('운영 모델로 지정…');
  await shot('firstop');
  await fill(p.getByRole('textbox'), '합성 사진에 한하여 전수 확인 연습');
  await c(b('운영 모델로 지정'));
  await wait(400);
  await c(b('운영'));
  await c('검사');
  await folder('inspect');
  const start = Date.now();
  await c(b('검사 시작'));
  await rx(/^확인 시작/)
    .first()
    .waitFor({ timeout: 120000 });
  console.log('첫 검사 대기', Date.now() - start);
  await p.getByText(/검사를 마쳤지만 확인할 사진이 남아 있습니다/).waitFor({ timeout: 120000 });
  await shot('inspect');
  await files('before');
  await t('수량과 확인으로 돌아가기').scrollIntoViewIfNeeded();
  await shot('files');
  await c('수량과 확인으로 돌아가기');
  await review();
  await files('after');
  await c('수량으로 돌아가기');
  await c('검사 목록');
  await c('현황');
  await wait(850);
  await logout(ENGINEER);
}

async function dayTwo() {
  await signin(ENGINEER, password);
  await wait(800);
  await shot('day2');
  await c(t('원판 표면').first());
  await c(b('사진과 이름표'));
  await folder('more');
  await b('more00.png').waitFor({ timeout: 60000 });
  await fill(p.getByRole('searchbox'), 'more0');
  await wait(400);
  await c(b('more00.png'));
  await c(b('more02.png'));
  await c('→ 양품');
  await fill(p.getByRole('searchbox'), '');
  await wait(900);
  await shot('corrected');
  await p
    .getByText(/평가에 쓸 불량 사진/)
    .first()
    .waitFor();
  await shot('settled');
  await c('다음: 학습');
  await b('다시 학습').waitFor();
  await shot('again');
  await train('다시 학습', /^새 모델 결과 보기$/);
  await shot('trained');
  const comparedAt = Date.now();
  await c(rx(/두 모델이 학습하지 않은 사진 .*으로 비교/));
  await p
    .getByRole('region', { name: '학습하지 않은 사진 비교 결과' })
    .waitFor({ timeout: 120000 });
  console.log('비교 대기', Date.now() - comparedAt);
  await shot('unseen');
  await c(b('학습'));
  await c('새 모델 결과 보기');
  await t('모델 목록').waitFor();
  await wait(1000);
  await shot('new-score');
  await c('모델 목록');
  await b('선택한 모델 비교').waitFor();
  await shot('compare');
  await c('다른 후보 숨기기');
  const boxes = p.getByRole('checkbox', { name: /비교에 넣기/ });
  await c(boxes.first());
  await c(boxes.last());
  await c('고정한 사진으로 모델 비교');
  await shot('fixed');
  await c('모델');
  await c(b('운영 모델로 지정…'));
  await p.getByRole('textbox').waitFor();
  await p.getByRole('alertdialog').getByTestId('unseen').getByRole('table').waitFor();
  await shot('switch');
  await fill(p.getByRole('textbox'), '합성 사진의 복귀 연습에만 사용');
  await c(b('운영 모델로 지정'));
  await p.getByRole('alertdialog').waitFor({ state: 'hidden' });
  await wait(600);
  await c(t('이전 모델로 되돌리기…').first());
  await fill(p.getByRole('textbox'), '교체 연습을 마치고 첫 모델로 복귀');
  await c(b('이전 모델로 되돌리기'));
  await p.getByText('교체 연습을 마치고 첫 모델로 복귀').first().waitFor();
  await c('결정 기록');
  for (const [label, suffix] of [
    ['CSV', 'csv'],
    ['JSON 줄', 'jsonl'],
  ]) {
    const got = p.waitForEvent('download');
    await c(label + '로 내려받기');
    await (await got).saveAs(WALK + '/' + p.viewportSize().width + '-record.' + suffix);
  }
  await fill(p.getByLabel('검색어', { exact: true }), 'inspect14.png');
  await c(b('조회'));
  await c('판정 1회');
  await shot('history');
  await c('검사 사진 보기');
  await q('.lightbox .lb-title').filter({ hasText: 'inspect14.png' }).waitFor();
  await shot('recorded');
  await key('Escape');
  await c(b('판정 이력 닫기'));
}

async function watchAndSheet() {
  await c('모델');
  await q('.in-use').getByRole('link', { name: '품목 평가표' }).scrollIntoViewIfNeeded();
  await shot('operating');
  await c('품목 평가표');
  await c('검사');
  await c('실시간 검사 시작하기');
  await step(() => p.getByRole('combobox').first().selectOption({ label: '원판 입고' }));
  await c(b('실시간 검사 시작'));
  await b('일시 정지').waitFor();
  await put(0, 'part');
  await put(-1, 'error');
  await put(1, 'mark');
  await put(1, 'repeat');
  await put(3, 'part');
  await c('일시 정지');
  await put(2, 'pause');
  await c('다시 시작');
  await wait(11500);
  await shot('live');
  await c('감시 중지');
  await c('중지');
  await wait(900);
  await files('live');
  await c('모델');
  await c('품목 평가표');
  await c('한도 정하기');
  await fill(input(2), '8');
  await fill(input(3), '50');
  await c('한도 저장');
  await c('평가표 만들기');
  await shot('sheet');
  await c('품목 평가표 보고서');
  for (const kind of ['HTML', 'XLSX']) {
    await download(kind + '로 내려받기', 'sheet.' + kind.toLowerCase());
  }
  await c('검사');
}

async function batch(name) {
  await folder(name);
  await c(b('검사 시작'));
  await p.getByText(/검사를 마쳤지만 확인할 사진이 남아 있습니다/).waitFor({ timeout: 180000 });
  await wait(700);
  await files(name + '-in');
}

async function admin() {
  await logout(ENGINEER);
  await signin(OWNER, INITIAL);
  await c(p.getByRole('button', { name: /샘플 .*부품 외관 분류.*열기/ }));
  await c('오늘로');
  await c('사용자 관리 열기');
  await b('사용자 추가').waitFor();
  await c(b('사용자 추가'));
  await c(p.getByText(/프로젝트별 역할 선택/));
  await fill(input(0), colleague);
  await fill(input(2), temporary);
  await step(() =>
    p.getByRole('combobox', { name: /원판 표면/ }).selectOption({ label: '검사자' }),
  );
  await c('사용자 추가');
  await p
    .getByText(/추가 시 확인한 권한/)
    .first()
    .waitFor();
  await c('화면에서 지우기');
  writeFileSync(
    WALK + '/team/backups/last-scheduled-failure',
    '예약 백업 도중 저장 공간이 부족했습니다.',
  );
  await c('요약');
  await shot('summary');
  await c(p.getByRole('link', { name: '백업 열기' }));
  await shot('backup');
  await c(t('사용자 관리').first());
  const row = p.getByRole('row').filter({ hasText: colleague });
  await c(row.getByRole('button', { name: / 관리$/ }));
  await fill(row.locator('input').last(), reset);
  await c(row.getByText('비밀번호 재설정'));
  await c('화면에서 지우기');
  await logout(OWNER);
  await signin(colleague, reset);
  await fill(input(0), replacement);
  await fill(input(1), replacement);
  await c(b('비밀번호 바꾸기'));
  await c('확인했습니다');
  await c(t('원판 표면').last());
  await p.getByText(/내 역할: 검사자/).waitFor();
  await logout(colleague);
}

// 매번 재검 수와 현재 사진을 다시 읽어 다른 사진을 판정하지 않습니다.
async function morning(name, keyboard) {
  await logout(ENGINEER);
  const start = Date.now(),
    before = n;
  await signin(colleague, replacement);
  await wait(450);
  await c(t('원판 표면').last());
  await p
    .getByText(/확인 대기 50장|남은 사진 50장/)
    .first()
    .waitFor();
  await c(rx(/^확인 시작/).first());
  await rx(/^합격으로 확정/)
    .first()
    .waitFor();
  const seen = new Set();
  let undo = true;
  await wait(480);
  while (seen.size < 50) {
    const photo = (await body()).match(new RegExp(name + '(\\d+)\\.png'));
    if (!photo || seen.has(photo[1])) throw Error('현재 사진과 대기 수를 확인하십시오.');
    const i = Number(photo[1]);
    if (i >= 48) {
      seen.add(photo[1]);
      if (seen.size === 50) break;
      if (keyboard) await key(']');
      else await c(rx(/^다음/).first());
    } else {
      if (keyboard) await key(i % 2 ? 'f' : 'p');
      else await c(rx(i % 2 ? /^불합격으로 확정/ : /^합격으로 확정/).first());
      if (undo) {
        await wait(400);
        if (keyboard) await key('z');
        else await c(rx(/확정 되돌리기/));
        await p
          .getByText(/확정을 되돌렸습니다/)
          .first()
          .waitFor();
        undo = false;
      } else seen.add(photo[1]);
    }
    await wait(340);
  }
  console.log(name, n - before, Date.now() - start);
  await p
    .getByText(/확인 대기 2장|남은 사진 2장/)
    .first()
    .waitFor();
  await shot(name);
  if (!keyboard) await wait(600000);
  await c('목록으로');
  await p
    .getByText(/확인 대기 2장/)
    .first()
    .waitFor();
  await logout(colleague);
  await signin(ENGINEER, password);
  await wait(600);
  await c(t('원판 표면').last());
  await c('검사');
  await c(t('열기').first());
  await files(name + '-out');
  await c('검사 목록');
}

try {
  await dayOne();
  console.log('첫날 합계', n, total);
  const dayOnePresses = n;
  await dayTwo();
  console.log('둘째 날 합계', n - dayOnePresses, total);
  await watchAndSheet();
  if (viewport === small) {
    for (const name of ['mouse', 'click']) {
      await batch(name);
      await c('검사 목록');
    }
    await admin();
    await signin(ENGINEER, password);
    await wait(600);
    await c(t('원판 표면').last());
    await c('검사');
    for (const name of ['point', 'board']) {
      await batch(name);
      await morning(name, name === 'board');
    }
    await logout(ENGINEER);
  } else {
    await admin();
  }
} catch (error) {
  console.log('중단', n, error.name);
  if (n >= 7 && n < 126)
    await p.screenshot({ path: SHOTS + '/stop.png', mask: [q('input,textarea,code,pre')] });
  // 계정과 입력값은 실패 기록에 남기지 않습니다.
  console.log(
    error.stack
      .split('\n')
      .filter((line) => line.includes('first-two-days.mjs:'))
      .join('\n'),
  );
  console.log(
    (await q('h1:visible,h2:visible,button:visible').allTextContents())
      .filter((s) => /^[가-힣]/.test(s) && !/[a-zA-Z0-9]{6}/.test(s))
      .slice(0, 35),
  );
  process.exitCode = 1;
} finally {
  await browser.close();
}
