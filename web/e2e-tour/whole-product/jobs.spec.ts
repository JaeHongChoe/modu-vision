import { test, type Locator, type Page } from '@playwright/test';
import { cpSync, mkdirSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { calm, open, photos, snap, state, WALK } from './kit';

/** 시연에서 사는 사람이 해 보는 세 가지 일. 누른 것을 차례로 적고 멈춘 자리마다 찍는다. */
test.describe.configure({ mode: 'parallel' });
test.setTimeout(900_000);

function hand(page: Page, job: string) {
  const presses: string[] = [];
  let shots = 0;
  return {
    presses,
    async press(what: Locator, name?: string) {
      const text =
        name ??
        (
          await what
            .first()
            .innerText()
            .catch(() => '')
        )
          .replace(/\s+/g, ' ')
          .slice(0, 60);
      await what.first().click();
      presses.push(`누름 ${text}`);
      await page.waitForTimeout(250);
    },
    async key(k: string) {
      await page.keyboard.press(k);
      presses.push(`키 ${k}`);
    },
    async type(what: Locator, value: string, name: string) {
      await what.fill(value);
      presses.push(`입력 ${name}`);
    },
    async see(name: string) {
      await calm(page);
      await snap(page, `${job}-${String(++shots).padStart(2, '0')}-${name}`, '1366-light');
      presses.push(`  [화면] ${name}`);
    },
    done() {
      writeFileSync(join(process.env.SHOTS!, `${job}.txt`), presses.join('\n') + '\n');
    },
  };
}
const button = (page: Page, name: string | RegExp) =>
  page.getByRole('button', typeof name === 'string' ? { name, exact: true } : { name });

/** 불량 종류가 셋인 폴더: 만든 사진의 '납땜 뭉침'을 반으로 나누어 셋째 종류로 쓴다. */
function threeKinds() {
  const from = join(photos, 'sort');
  const to = join(WALK, 'sort-three');
  rmSync(to, { recursive: true, force: true });
  cpSync(from, to, { recursive: true });
  const names = readdirSync(join(to, '납땜 뭉침')).sort();
  mkdirSync(join(to, '납땜 번짐'));
  for (const name of names.slice(names.length / 2)) {
    cpSync(join(to, '납땜 뭉침', name), join(to, '납땜 번짐', name));
    rmSync(join(to, '납땜 뭉침', name));
  }
  return to;
}

for (const [title, job, name] of [
  ['first-hour', 'job-first', '첫 시간 연습'],
  ['first-hour-three', 'job-three', '첫 시간 연습 · 불량 세 종류'],
] as const)
  test(title, async ({ browser }) => {
    const page = await open(browser, 'quality');
    const h = hand(page, job);
    const source = job === 'job-three' ? threeKinds() : join(photos, 'sort');
    const folder = async (dir: string) => {
      const chooser = page.waitForEvent('filechooser');
      await h.press(button(page, '폴더 선택'));
      await (await chooser).setFiles(dir);
    };
    try {
      await h.see('today');
      if (!(await page.getByText('양품/불량 분류', { exact: true }).first().isVisible()))
        await h.press(button(page, /새 프로젝트/));
      await h.press(page.getByText('양품/불량 분류', { exact: true }), '양품/불량 분류');
      await h.see('new');
      await h.type(page.getByLabel('프로젝트 이름'), name, '프로젝트 이름');
      await h.press(button(page, '프로젝트 만들기'));
      await h.see('empty');
      await folder(source);
      await page.waitForTimeout(700);
      await snap(page, `${job}-uploading`, '1366-light');
      await page
        .getByText(/사진 300장을 가져왔습니다|300장 추가 완료/)
        .first()
        .waitFor({ timeout: 120_000 })
        .catch(() => {});
      // 안내가 뜬 뒤에도 빈 화면이 잠깐 남는다. 물음이나 다음 단추가 나온 다음에 이어 간다.
      const question = page.getByRole('group', { name: /^어느 이름표가 양품입니까/ });
      await question.or(button(page, '다음: 학습')).first().waitFor();
      await page.waitForTimeout(1000);
      await h.see('imported');
      if (await question.count()) await h.press(question.getByRole('button', { name: /^양품/ }));
      await h.see('answered');
      await h.press(button(page, '다음: 학습'));
      await h.see('train');
      await h.press(button(page, '학습 시작'));
      await page.waitForTimeout(6000);
      await h.see('running');
      await page.waitForURL(/\/result$/, { timeout: 600_000 });
      await h.see('result');
    } finally {
      h.done();
      await page.context().close();
    }
  });

for (const way of ['keys', 'mouse'] as const)
  test(`twenty-${way}`, async ({ browser }) => {
    const page = await open(browser, way === 'keys' ? 'inspector' : 'second');
    const h = hand(page, `job-${way}`);
    try {
      await page.goto('/');
      await h.see('today');
      await page.goto(`/p/${state.main}/operate/inspect/${state['twenty_' + way]}`);
      await h.see('run');
      await h.press(button(page, /^확인 시작/));
      await page.locator('.review[data-confirm-photo]').waitFor();
      await h.see('first');
      const began = Date.now();
      let asked = 0;
      const title = page.getByRole('heading', { name: /^한 장씩 확인/ });
      const finished = page.getByText(/장 확인을 마쳤습니다/);
      for (let i = 0; i < 25; i++) {
        await page.locator('.review[data-confirm-photo]').or(finished).first().waitFor();
        if (await finished.isVisible()) break;
        const number = await title.innerText();
        const good = i % 7 !== 3;
        if (way === 'keys') await h.key(good ? 'p' : 'f');
        else await h.press(button(page, good ? /^합격으로 확정/ : /^불합격으로 확정/));
        if (i === 0) {
          await page.waitForTimeout(150);
          await snap(page, `job-${way}-after-one`, '1366-light');
        }
        if (i === 3) await h.see('after-reject');
        // 저장하는 동안에도 확정 단추가 잠긴다. 다음 사진인지는 제목의 번호로 안다.
        const moved = async (timeout: number) => {
          const until = Date.now() + timeout;
          while (Date.now() < until) {
            if (await finished.isVisible()) return true;
            if ((await title.innerText()) !== number) return true;
            await page.waitForTimeout(50);
          }
          return false;
        };
        // 빠르게 이어서 합격시키거나 모델 판단과 다르면 화면이 한 번 더 묻는다: 사람처럼 읽고 한 번 더 누른다
        if (!(await moved(2000))) {
          if (!asked++) await h.see('asked');
          if (way === 'keys') await h.key('Enter');
          else await h.press(button(page, good ? /합격으로 확정/ : /^불합격으로 확정/));
          if (!(await moved(15_000))) throw new Error('다음 사진으로 넘어가지 않았습니다');
        }
      }
      h.presses.push(`확정에 걸린 시간 ${Math.round((Date.now() - began) / 1000)}초`);
      await h.see('end');
    } finally {
      h.done();
      await page.context().close();
    }
  });

test('why-passed', async ({ browser }) => {
  const page = await open(browser, 'viewer');
  const h = hand(page, 'job-why');
  const file = 'D6-004.jpg'; // 어제 확인한 부품
  try {
    await page.goto('/');
    await h.see('today');
    // 운영 중인 프로젝트는 처음 보이는 목록에 없어 이름으로 찾는다
    await h.type(page.getByLabel('이름으로 찾기'), '제어기판', '이름으로 찾기');
    await h.see('filtered');
    await h.press(page.getByText('제어기판 납땜 외관').first(), '프로젝트');
    await h.see('project'); // 운영 중인 프로젝트는 바로 운영 현황으로 열린다
    await h.press(page.getByRole('link', { name: '결정 기록', exact: true }));
    await h.see('records');
    await h.type(page.getByLabel('검색어', { exact: true }), file, '검색어');
    await h.press(button(page, '조회'));
    await h.see('found');
    await h.press(page.getByText(/^확인 · |^수정 \d+회|상세 보기/).first(), '확인');
    await h.see('detail');
    await h.press(page.getByText('검사 사진 보기').first(), '검사 사진 보기');
    await page.waitForTimeout(2000);
    await h.see('photo');
  } finally {
    h.done();
    await page.context().close();
  }
});

test('two-people', async ({ browser }) => {
  // 양품만 모은 프로젝트는 모든 사진을 두 사람이 본다
  const first = await open(browser, 'inspector');
  const h = hand(first, 'job-two');
  const path = `/p/${state.good}/operate/inspect/${state.runs.good!.at(-1)}`;
  try {
    await first.goto(path);
    await h.press(button(first, /^확인 시작/));
    for (let i = 0; i < 3; i++) {
      const now = first.locator('.review[data-confirm-photo]');
      await now.waitFor({ timeout: 15_000 });
      const id = await now.getAttribute('data-confirm-photo');
      await first.waitForTimeout(700);
      await h.key(i === 1 ? 'f' : 'p');
      await first.waitForFunction(
        (old) =>
          document
            .querySelector('.review[data-confirm-photo]')
            ?.getAttribute('data-confirm-photo') !== old,
        id,
        { timeout: 15_000 },
      );
    }
    await h.see('first-person');
  } finally {
    await first.context().close();
  }
  const other = await open(browser, 'second');
  const o = hand(other, 'job-two-second');
  try {
    await other.goto('/');
    await o.see('today');
    await other.goto(path);
    await o.see('run');
    await o.press(button(other, /두 번째 확인|^확인 시작/));
    await other.waitForTimeout(1200);
    await o.see('photo');
  } finally {
    h.done();
    o.done();
    await other.context().close();
  }
});
