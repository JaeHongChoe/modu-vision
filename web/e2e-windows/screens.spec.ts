import { expect, test, type Page } from '@playwright/test';
import { readFileSync, writeFileSync } from 'node:fs';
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
const SCREENS: [name: string, open: (page: Page, project: string, run: string) => Promise<void>][] =
  [
    ['오늘', async (page) => void (await page.goto('/'))],
    ['사용자 관리', async (page) => void (await page.goto('/admin/users'))],
    ['관리 요약', async (page) => void (await page.goto('/admin'))],
    ['사진 목록', async (page, id) => void (await page.goto(`/p/${id}/data`))],
    ['학습 결과', async (page, id) => void (await page.goto(`/p/${id}/result`))],
    ['운영 현황', async (page, id) => void (await page.goto(`/p/${id}/operate`))],
    ['검사 시작', async (page, id) => void (await page.goto(`/p/${id}/operate/inspect`))],
    [
      '검사 목록과 보고서',
      async (page, id, run) => {
        await page.goto(`/p/${id}/operate/inspect/${run}`);
        await openRunFolds(page);
      },
    ],
    [
      '한 장씩 확인',
      async (page, id, run) => {
        await page.goto(`/p/${id}/operate/inspect/${run}`);
        await page.getByRole('button', { name: '확인 시작' }).click();
        await page.locator('.review[data-confirm-photo]').waitFor();
      },
    ],
    ['결정 기록', async (page, id) => void (await page.goto(`/p/${id}/operate/records`))],
    ['도움말', async (page) => void (await page.goto('/help/quick-start'))],
  ];

/** 화면이 자리를 잡을 때까지: 높이가 두 번 이어서 같고 읽는 중 표시가 없다 */
async function settled(page: Page) {
  await expect(page.locator('h1, [role="heading"]').first()).toBeVisible();
  await page.waitForLoadState('networkidle', { timeout: 5_000 }).catch(() => undefined);
  let before = -1;
  await expect
    .poll(async () => {
      const height = await page.evaluate(() => document.documentElement.scrollHeight);
      const same = height === before;
      before = height;
      return same;
    })
    .toBe(true);
}

for (const round of [1,2,3]) test.describe('round '+round, () => {
test('화면마다 글꼴, 잘린 글, 창 밖의 단추를 잰다', async ({ page }, info) => {
  const { project, run } = JSON.parse(readFileSync(join(outFolder(), 'place.json'), 'utf8'));
  const { width, height, scale } = info.project.metadata as Record<
    'width' | 'height' | 'scale',
    number
  >;
  const wide = Math.floor(width / scale);
  const screens: Record<string, Measure & { confirm?: object }> = {};
  await page.goto('/');
  await expect(page.getByRole('heading', { name: '로그인' })).toBeVisible();
  await test.step(
    '창 크기 맞추기',
    () => fitWindow(page, wide, Math.floor(height / scale) - TASKBAR - TOOLBARS),
    { timeout: 30_000 },
  );
  const measureScreen = (name: string) =>
    test.step(`${name} 화면 측정`, async () => {
      const probe = await page.evaluateHandle(() => {
        const q = 'h1, h2, h3, p, label, button, a, th, td, summary, strong, b, .mono';
        const nodes = [...document.querySelectorAll(q)].slice(0,160);
        const desc = nodes.map(n => [n.parentElement?.className, n.tagName, n.className, n.textContent?.match(/.{0,10}(?:중입니다|불러오는 중|읽는 중|준비 중|로딩).{0,8}/)?.[0]]);
        const text = document.body.innerText;
        return () => {
          const gone = nodes.map((n,i) => n.isConnected ? null : [i, desc[i]]).filter(Boolean);
          return gone.length ? [text === document.body.innerText, nodes.length, document.querySelectorAll(q).length, gone.length, gone.slice(0,5)] : null;
        }
      });
      try { return await measure(page) }
      catch(e) { console.log('RESULT FAIL', info.project.name, round, name); throw e }
      finally {
        const changes = await probe.evaluate(f => f());
        if (changes) console.log('RESULT DOM', info.project.name, round, name, JSON.stringify(changes));
      }
    }, { timeout: 30_000 });
  screens['로그인'] = await measureScreen('로그인');
  await signInAsAdmin(page);
  for (const [name, open] of SCREENS) {
    await open(page, project, run);
    await settled(page);
    screens[name] = await measureScreen(name);
    if (name === '한 장씩 확인') screens[name]!.confirm = await confirmControls(page);
  }
  writeFileSync(
    join(outFolder(round === 1 ? 'screens' : 'screens'+round), `${info.project.name}.json`),
    JSON.stringify({ project: info.project.name, screens }),
  );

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
  const { screens } = JSON.parse(
    readFileSync(join(outFolder(round === 1 ? 'screens' : 'screens'+round), `${info.project.name}.json`), 'utf8'),
  );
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
