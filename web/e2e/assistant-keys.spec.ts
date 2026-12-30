import { expect, test, type Page } from '@playwright/test';
import { chooseTask } from './home';

/**
 * 도우미 패널 안에서 누른 키는 뒤의 화면에 아무 일도 하지 않는다 (src/assistant/activity.ts). 확정하는 네 화면은 진짜
 * 서버로 e2e-assistant/keys.spec.ts가 걷는다. 여기서는 나머지 작업 화면을 가짜 어댑터 위에서 하나씩 걷는다.
 * 키를 듣는 화면의 전체 표는 src/assistant/activity.test.ts에 있다.
 */
test.use({ viewport: { width: 1600, height: 900 } });
test.beforeEach(({ page }) =>
  page.addInitScript(() => {
    localStorage.setItem('mv-assistant-open', '1');
    localStorage.setItem('mv.drafts.auto.recent-bracket', 'off');
  }),
);

interface Case {
  name: string;
  open(page: Page): Promise<void>;
  /** 이 화면이 듣는 키 */
  keys: string[];
  /** 화면을 누른 뒤에는 다시 듣는다: 이 키는 화면을 바꾼다 */
  works: string;
  /** 화면의 제목을 눌러 도우미에서 나온다. 제목이 보이지 않는 화면은 누를 자리를 따로 적는다. */
  leave?: string;
}

const drag = async (page: Page, stage: string, from: [number, number], to: [number, number]) => {
  await page.locator(stage).scrollIntoViewIfNeeded();
  const box = (await page.locator(stage).boundingBox())!;
  const at = ([x, y]: [number, number]) => [box.x + x * box.width, box.y + y * box.height] as const;
  await page.mouse.move(...at(from));
  await page.mouse.down();
  await page.mouse.move(...at([(from[0] + to[0]) / 2, (from[1] + to[1]) / 2]), { steps: 4 });
  await page.mouse.move(...at(to), { steps: 4 });
  await page.mouse.up();
};

const bracket = async (page: Page) => {
  await page.goto('/p/recent-bracket/data?fake=fast&assistant=idle');
  await page.getByRole('button', { name: 'IMG_001.jpg, 확인됨' }).click();
  await page.locator('.stage button.box:not(.proposal)').first().click();
};

const inspectFolder = async (page: Page, heading: string | RegExp) => {
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible({
    timeout: 30_000,
  });
};

const CASES: Case[] = [
  {
    name: '한 장씩 확인의 찾은 영역',
    open: async (page) => {
      await page.goto('/p/recent-screw/operate/inspect?fake=fast&assistant=idle');
      await inspectFolder(page, /^검사를 마쳤/);
      await page.getByRole('button', { name: '검사 목록', exact: true }).click();
      await inspectFolder(page, '자동 검사 후 다시 판정할 사진이 있습니다');
      await page.getByRole('button', { name: /^9번 / }).click();
      await expect(page.getByText('영역 2 · 아직 정하지 않음', { exact: true })).toBeVisible();
    },
    keys: ['n', 'b', 'u', 'p', 'f', '[', ']'],
    works: 'n',
    leave: '.review h2',
  },
  {
    name: '사진과 이름표: 고른 사진',
    open: async (page) => {
      await page.goto('/p/recent-screw/data?fake=fast&assistant=idle');
      await page
        .getByRole('button', { name: /사진 전체 선택$/ })
        .first()
        .click();
    },
    keys: ['Escape'],
    works: 'Escape',
  },
  {
    name: '박스 편집기와 사진 보기',
    open: bracket,
    keys: [
      '[',
      ']',
      '1',
      '2',
      '9',
      'c',
      'o',
      'n',
      'Shift+N',
      'Delete',
      'Control+z',
      '+',
      '-',
      '0',
      'Escape',
    ],
    works: ']',
  },
  {
    name: '라벨링 보조',
    open: bracket,
    keys: ['f', 'g', 'a', 'Shift+A', 'x', 'Escape'],
    works: 'f',
  },
  {
    name: '마스크 편집기',
    open: async (page) => {
      await page.goto('/?fake=fast&assistant=idle');
      await chooseTask(page, '불량 영역 분할');
      await page
        .locator('#main')
        .getByRole('button', { name: '프로젝트 만들기', exact: true })
        .click();
      await page.locator('#main').getByRole('button', { name: '폴더 선택' }).click();
      await expect(page.getByRole('application', { name: /마스크 편집 영역/ })).toHaveAttribute(
        'aria-busy',
        'false',
        { timeout: 15_000 },
      );
    },
    keys: [
      'b',
      'e',
      'p',
      'r',
      'g',
      'f',
      'o',
      ',',
      '.',
      '[',
      ']',
      '1',
      '2',
      'Shift+N',
      'Control+s',
      'Control+z',
      '0',
    ],
    // 도우미가 열려 있으면 편집 칸이 접혀 도구의 이름이 보이지 않는다. 사진이 넘어가는 것을 본다.
    works: ']',
  },
  {
    name: '검사 영역',
    open: async (page) => {
      await page.goto('/p/recent-screw/settings/region?fake=fast&assistant=idle');
      await page.getByRole('button', { name: '검사 영역 □' }).click();
      await drag(page, '[data-testid="region-stage"]', [0.2, 0.2], [0.8, 0.8]);
      await page.getByRole('button', { name: '검사 영역 1 · 사각형 고르기' }).click();
    },
    keys: ['Delete', 'Backspace', 'Escape', 'Control+z'],
    works: 'Delete',
  },
  {
    name: '두 사람 확인의 이름표',
    open: async (page) => {
      await page.goto('/?fake=fast&role=manager&review=second&assistant=idle');
      await page.getByRole('radio', { name: /^두 사람 확인/ }).check({ force: true });
      await page
        .locator('.queue-row', { hasText: '2라인 나사 검사' })
        .getByRole('button', { name: /맡고 확인 시작/ })
        .click();
      await expect(page.locator('.lq-photo .zs-photo')).toBeVisible();
    },
    // 마지막 키는 사진을 바꾸는 '+'이다. '0'으로 끝나면 처음 크기로 돌아가 샌 키를 볼 수 없다.
    keys: ['1', '2', '3', 'o', '-', '0', '+'],
    works: '+',
  },
  {
    name: '사전 박스 검수',
    open: async (page) => {
      await page.addInitScript(() => localStorage.removeItem('mv.drafts.auto.recent-bracket'));
      await page.goto('/p/recent-bracket/data?fake=fast&assistant=idle');
      const main = page.locator('#main');
      await main.getByRole('button', { name: '다음: 학습' }).click();
      await main.getByRole('button', { name: '학습 시작', exact: true }).click();
      await expect(page).toHaveURL(/\/result$/, { timeout: 30_000 });
      await page
        .getByRole('button', { name: /사진과 이름표/ })
        .first()
        .click();
      await page.locator('.prelabel-panel > summary').click();
      await main.getByRole('button', { name: '초안 정확도 맞추기', exact: true }).click();
      const start = main.getByRole('button', { name: /^사전 박스 만들기 \(.*권장\)/ });
      await expect(start).toBeVisible({ timeout: 20_000 });
      await start.click();
      await expect(main.getByText(/사진 \d+장을 처리했습니다/)).toBeVisible({ timeout: 20_000 });
      await expect(page.locator('.box.proposal').first()).toBeVisible({ timeout: 20_000 });
    },
    keys: ['a', 'e', 'r', 'n', 'p', 'c', 'Shift+N', 'Escape'],
    works: 'n',
  },
  {
    name: '읽을 영역',
    open: async (page) => {
      await page.goto('/?fake=fast&assistant=idle');
      await chooseTask(page, '문자 읽기');
      await page
        .locator('#main')
        .getByRole('button', { name: '프로젝트 만들기', exact: true })
        .click();
      await page.locator('#main').getByRole('button', { name: '폴더 선택' }).first().click();
      const stage = '[role="application"][aria-label*="참조 사진 위의 영역 편집"]';
      await expect(page.locator(stage)).toBeVisible();
      await drag(page, stage, [0.06, 0.15], [0.94, 0.52]);
      await expect(page.getByRole('button', { name: /^영역 1 왼쪽/ })).toBeVisible();
    },
    keys: ['Control+z', 'Control+y', 'Delete', 'ArrowRight'],
    works: 'Control+z',
  },
];

for (const { name, open, keys, works, leave } of CASES)
  test(`${name}: 도우미에서 누른 키는 화면을 바꾸지 않는다`, async ({ page }) => {
    test.setTimeout(120_000);
    await open(page);
    const panel = page.locator('[data-assistant-panel]');
    const toggle = page.locator('.assistant-toggle');
    if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
    await expect(panel).toBeVisible();
    // 사진 위의 포인터 좌표는 화면의 글자다. 포인터를 먼저 도우미로 옮긴다.
    await panel.getByRole('heading', { name: '도우미', exact: true }).hover();
    const screen = () => page.locator('#main').evaluate((main) => location.href + main.innerHTML);
    // 화면이 다 그려져 스스로 바뀌지 않을 때부터 비교한다.
    let still = '';
    await expect
      .poll(
        async () => {
          const before = still;
          still = await screen();
          return still === before;
        },
        { intervals: [600] },
      )
      .toBe(true);

    const inPanel = () =>
      page.evaluate(() => !!document.activeElement?.closest('[data-assistant-panel]'));
    const places: [string, () => Promise<void>][] = [
      ['단추', () => panel.getByRole('button', { name: '사진 첨부', exact: true }).focus()],
      ['빈 곳', () => panel.getByRole('heading', { name: '도우미', exact: true }).click()],
      ['접힌 목록', () => panel.locator('.ap-past > summary').focus()],
    ];
    for (const [place, go] of places) {
      await go();
      expect(await inPanel(), place).toBe(true);
      for (const key of [...keys, '?']) await page.keyboard.press(key);
      expect(await inPanel(), place).toBe(true);
      await page.waitForTimeout(200);
      expect(await screen(), place).toBe(still);
      await expect(page.getByRole('dialog')).toHaveCount(0);
    }

    // 요청 칸의 글자는 그대로 요청이 된다.
    const input = panel.getByLabel('도우미에게 요청');
    await input.click();
    await page.keyboard.type('fan1');
    await expect(input).toHaveValue('fan1');
    expect(await screen()).toBe(still);

    // 화면을 누르면 화면의 키가 다시 듣는다.
    const main = page.locator('#main');
    await (leave ? main.locator(leave) : main.getByRole('heading', { level: 1 })).click();
    expect(await inPanel()).toBe(false);
    await page.keyboard.press(works);
    await expect.poll(screen).not.toBe(still);
  });

/** 뒤의 화면이 사진을 새로 열어도 도우미에 적던 사람의 초점을 가져가면 이어서 누른 키가 판정이 된다 (R731). */
test('도우미에 적는 동안 뒤의 사진이 바뀌어도 초점은 도우미에 남고 키가 판정을 기록하지 않는다', async ({
  page,
}) => {
  test.setTimeout(120_000);
  await page.goto('/p/recent-screw/operate/inspect?fake=fast&assistant=idle');
  await inspectFolder(page, /^검사를 마쳤|^자동 검사 후/);
  await page.getByRole('button', { name: '확인 시작' }).first().click();
  const photo = page.locator('.review h2 .mono');
  await expect(page.locator('.review[data-confirm-photo]')).toBeVisible();
  const first = await photo.innerText();
  const panel = page.locator('[data-assistant-panel]');
  const input = panel.getByLabel('도우미에게 요청');
  await input.click();
  // 초점을 옮기지 않고 사진만 바꾼다: 늦게 열린 사진과 같은 일이다.
  await page
    .locator('.review')
    .getByRole('button', { name: /^다음/ })
    .first()
    .evaluate((button: HTMLElement) => button.click());
  await expect(photo).not.toHaveText(first);
  await page.waitForTimeout(1_000);
  await expect(input).toBeFocused();
  const second = await photo.innerText();
  await page.keyboard.type('pf');
  await expect(input).toHaveValue('pf');
  await expect(photo).toHaveText(second);
  // 화면으로 돌아온 뒤에는 넘긴 사진 보기가 다시 초점을 받는다.
  await page.locator('.review h2').click();
  await page.keyboard.press(']');
  await expect(photo).not.toHaveText(second);
  await expect(page.locator('.review .zs-viewport')).toBeFocused();
});
