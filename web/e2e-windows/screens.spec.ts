import { expect, test, type Page } from '@playwright/test';
import { existsSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { measure, type Measure } from './measure';
import { fitWindow, openRunFolds, outFolder, signInAsAdmin } from './steps';

/** 최대화한 창에서 화면이 쓰지 못하는 높이: Windows 작업 표시줄, 브라우저의 탭과 주소 표시줄 */
const TASKBAR = 48;
const TOOLBARS = 87;

/**
 * 처음 한 시간에 지나는 화면마다: 한글을 그린 글꼴과 글의 너비, 잘린 글, 창 밖의 단추.
 * 화면 크기 두 가지와 Windows 배율 세 가지에서 최대화한 창으로 잰다. 그림은 남기지 않고 숫자만 쓴다.
 * 같은 시험을 Linux에서도 돌려 compare.mjs가 나란히 놓는다.
 */
const SCREENS: [
  name: string,
  content: string,
  open: (page: Page, project: string, run: string) => Promise<void>,
][] = [
  ['오늘', '.recent-row', async (page) => void (await page.goto('/'))],
  [
    '사용자 관리',
    '.team-user-list tbody tr',
    async (page) => void (await page.goto('/admin/users')),
  ],
  ['관리 요약', '.admin-summary', async (page) => void (await page.goto('/admin'))],
  ['사진 목록', '.board-summary', async (page, id) => void (await page.goto(`/p/${id}/data`))],
  [
    '학습 결과',
    '.result-page:has(.use-actions button) .result-figures > summary',
    async (page, id) => void (await page.goto(`/p/${id}/result`)),
  ],
  [
    '운영 현황',
    '.op-overview:has([aria-labelledby="op-today"] .row .small:not(:empty)) .drift-watch-state',
    async (page, id) => void (await page.goto(`/p/${id}/operate`)),
  ],
  [
    '검사 시작',
    '.inspect-start .inspection-source',
    async (page, id) => void (await page.goto(`/p/${id}/operate/inspect`)),
  ],
  [
    '검사 목록과 보고서',
    'details.run-fold[open]',
    async (page, id, run) => {
      await page.goto(`/p/${id}/operate/inspect/${run}`);
      await openRunFolds(page);
    },
  ],
  [
    '한 장씩 확인',
    '.review[data-confirm-photo]',
    async (page, id, run) => {
      await page.goto(`/p/${id}/operate/inspect/${run}`);
      await page.getByRole('button', { name: '확인 시작' }).click();
    },
  ],
  [
    '결정 기록',
    '.decision-position',
    async (page, id) => void (await page.goto(`/p/${id}/operate/records`)),
  ],
  ['도움말', '.help-tools', async (page) => void (await page.goto('/help/quick-start'))],
];

/** 단계 이름이 생략되는 줄 단위 보고서에도 화면이 남게 한다. */
async function screenStep<T>(name: string, action: () => Promise<T>) {
  try {
    return await test.step(`${name} 화면`, action, { timeout: 60_000 });
  } catch (error) {
    throw new Error(`${name} 화면에서 실패했습니다. ${String(error)}`, { cause: error });
  }
}

test('화면마다 글꼴, 잘린 글, 창 밖의 단추를 잰다', async ({ page }, info) => {
  const { width, height, scale } = info.project.metadata as Record<
    'width' | 'height' | 'scale',
    number
  >;
  const wide = Math.floor(width / scale);
  const screens: Record<string, Measure & { confirm?: object }> = {};
  const { project, run, file } = await screenStep('로그인', async () => {
    const file = join(outFolder('screens'), `${info.project.name}.json`);
    rmSync(file, { force: true });
    const place = JSON.parse(readFileSync(join(outFolder(), 'place.json'), 'utf8'));
    await page.goto('/');
    await expect(page.getByRole('heading', { name: '로그인' })).toBeVisible();
    await fitWindow(page, wide, Math.floor(height / scale) - TASKBAR - TOOLBARS);
    screens['로그인'] = await measure(page, '로그인', '.login-card input');
    await signInAsAdmin(page);
    return { project: place.project, run: place.run, file };
  });
  for (const [name, content, open] of SCREENS) {
    await screenStep(name, async () => {
      await open(page, project, run);
      screens[name] = await measure(page, name, content);
      if (name === '한 장씩 확인') screens[name]!.confirm = await confirmControls(page);
    });
  }
  await screenStep('전체', async () => {
    writeFileSync(file, JSON.stringify({ project: info.project.name, screens }));
  });

  const windows = info.project.name.startsWith('screens-');
  for (const [name, seen] of Object.entries(screens)) {
    expect(seen.window.scale, name).toBe(scale);
    expect(Math.abs(seen.window.width - wide), name).toBeLessThanOrEqual(2);
    expect.soft(seen.overflow, `${name}: 화면이 창보다 넓다`).toBe(0);
    expect.soft(seen.outside, `${name}: 창 밖의 단추`).toEqual([]);
    expect
      .soft(
        seen.cut.filter((text) => !text.reachable),
        `${name}: 끝까지 읽을 길이 없는 글`,
      )
      .toEqual([]);
    if (!windows) continue;
    expect.soft(Object.keys(seen.fonts), `${name}: 한글 글꼴`).toContain('Malgun Gothic');
    // 고정폭 글꼴에 한글이 없으면 Windows는 옛 비트맵 글꼴(굴림체)로 그린다
    expect
      .soft(
        Object.keys(seen.fonts).filter((font) => /gulim|dotum|batang/i.test(font)),
        `${name}: 옛 글꼴로 그린 글`,
      )
      .toEqual([]);
  }
});

/**
 * S170: 한 장씩 확인을 열면 작은 화면에서 배율을 올려도 스크롤 없이 확정 단추가 온전히 보여야 한다.
 * 값은 위 시험이 잰 것을 읽는다: 여기서 실패할 수 있는 것은 단추가 보이는지뿐이다.
 */
test('S170 한 장씩 확인을 열면 확정 단추가 모두 온전히 보인다', () => {
  const info = test.info();
  const file = join(outFolder('screens'), `${info.project.name}.json`);
  if (!existsSync(file))
    throw new Error(
      `${info.project.name}의 화면 측정 결과가 없습니다. 첫 번째 화면 측정 시험의 실패를 확인하십시오.`,
    );
  const { screens } = JSON.parse(readFileSync(file, 'utf8'));
  // "합격 P: 35%"
  const buttons = Object.fromEntries(
    (screens['한 장씩 확인'].confirm.buttons as string[]).map((text) => [
      /^(합격|불합격|.*?(?=:))/.exec(text)![0],
      Number(/(\d+)%$/.exec(text)![1]),
    ]),
  );
  if (Object.keys(buttons).sort().join() !== '불합격,합격')
    throw new Error('확정 단추를 찾지 못했습니다: ' + JSON.stringify(buttons));
  console.log(`${info.project.name}: ${JSON.stringify(buttons)}`);
  expect(buttons).toEqual({ 합격: 100, 불합격: 100 });
});

/** 확인 화면을 연 그대로에서 사진과 확정 단추가 창 안에 얼마나 보이는가 */
async function confirmControls(page: Page) {
  return page.evaluate(() => {
    const header = document.querySelector('header')?.getBoundingClientRect().bottom ?? 0;
    const inWindow = (el: Element | null) => {
      if (!el) return null;
      const box = el.getBoundingClientRect();
      const height = Math.min(box.bottom, innerHeight) - Math.max(box.top, header);
      return Math.round((100 * Math.max(0, height)) / Math.max(1, box.height));
    };
    const photo = document.querySelector('.review img.zs-photo');
    const size = photo?.getBoundingClientRect();
    return {
      photo: inWindow(photo),
      photoWidth: size && Math.round(size.width),
      photoHeight: size && Math.round(size.height),
      buttons: [...document.querySelectorAll('.review button[aria-keyshortcuts]')].map(
        (button) =>
          `${(button as HTMLElement).innerText.replace(/\s+/g, ' ')}: ${inWindow(button)}%`,
      ),
      page: document.documentElement.scrollHeight,
    };
  });
}

test('같은 학습 결과를 다시 읽을 때 첫 동작 단추의 초점과 위치를 확인한다', async ({ page }, info) => {
  const { project } = JSON.parse(readFileSync(join(outFolder(), 'place.json'), 'utf8'));
  await signInAsAdmin(page);
  const path = '**/routing-forecast';
  const first = page.waitForResponse(path);
  await page.goto(`/p/${project}/result`);
  const response = await first;
  expect(response.status()).toBe(200);
  const body = await response.body();
  const strip = page.locator('.decision');
  const inspect = page.locator('.use-actions button').first();
  await measure(page, '학습 결과', '.result-page:has(.use-actions button) .result-figures > summary');
  await inspect.focus();
  await expect(inspect).toBeFocused();
  const before = await inspect.evaluateHandle(el => {
    const rect = el.getBoundingClientRect();
    const label = el.textContent;
    return () => {
      const next = [...document.querySelectorAll('.use-actions button')].find(n => n.textContent === label);
      return {
      start: label === '폴더 검사 시작', present: !!next, 
      sameNode: next === el, connected: el.isConnected, focused: next === document.activeElement,
      dx: next && Math.round(next.getBoundingClientRect().x - rect.x),
      dy: next && Math.round(next.getBoundingClientRect().y - rect.y),
    }};
  });
  let release!: () => void;
  const held = new Promise<void>(resolve => { release = resolve });
  await page.route(path, async route => { await held; await route.fulfill({contentType:'application/json', body}); });
  try {
    const reading = page.waitForRequest(path);
    await page.evaluate(() => {
      window.dispatchEvent(new Event('offline'));
      window.dispatchEvent(new Event('online'));
    });
    await reading;
    await expect(strip).toHaveAttribute('aria-busy','true');
    console.log('RESULT pending',info.project.name, JSON.stringify(await before.evaluate(fn => fn())));
  } finally {release()}
  await expect(strip).not.toHaveAttribute('aria-busy','true');
  await measure(page, '학습 결과', '.result-page:has(.use-actions button) .result-figures > summary');
  console.log('RESULT replay',info.project.name, JSON.stringify(await before.evaluate(fn => fn())));
});
