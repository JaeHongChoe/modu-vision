import { expect, test, type Locator, type Page } from '@playwright/test';
import {
  openFaultApp,
  openLinkedPhoto,
  openRunList,
  readNow,
  setConnection,
  setRefused,
  startFolderRun,
  UNREACHABLE,
} from './fault-app';

// 시험마다 자기 화면과 가짜 서버를 쓴다.
test.describe.configure({ mode: 'parallel' });
test.use({ actionTimeout: 20_000 });

test('검사를 읽지 못하는 동안 5초, 10초로 간격을 늘려 다시 읽는다', async ({ page }) => {
  await startFolderRun(page);
  await expect(page.getByRole('button', { name: '확인 시작' }).first()).toBeEnabled({
    timeout: 20_000,
  });
  const from = await page.evaluate((refused) => {
    window.runFaults.refuse = { getInspection: refused };
    return performance.now();
  }, UNREACHABLE);
  const refusals = () =>
    page.evaluate((t) => window.runFaults.asked.getInspection.filter((at) => at > t), from);
  // 끝난 검사는 10초마다 읽는다. 첫 거절에서 5초 뒤, 그다음 10초 뒤에 읽는다.
  await expect.poll(async () => (await refusals()).length, { timeout: 35_000 }).toBe(3);
  const [first, second, third] = (await refusals()) as [number, number, number];
  expect(second - first).toBeGreaterThan(4_800);
  expect(second - first).toBeLessThan(7_000);
  expect(third - second).toBeGreaterThan(9_800);
  expect(third - second).toBeLessThan(12_000);
  await setRefused(page, {});
});

for (const arrived of [false, true])
  test(`사진 번호가 건너뛴 감시의 마지막 구간: 사진 ${arrived ? '있음' : '없음'}`, async ({
    page,
  }) => {
    await startFolderRun(page);
    await expect(page.getByRole('button', { name: '확인 시작' }).first()).toBeEnabled({
      timeout: 20_000,
    });
    await page.evaluate((withPhoto) => {
      // 서버를 복원하면 다음 사진의 번호가 10,000,000 뒤로 건너뛴다. 접수한 장수는 36장 그대로다.
      const model = { previousModelId: 'job_abcdef123', modelId: 'job_abcdef123' };
      window.runFaults.change = {
        getInspection: (run: object) => ({
          ...run,
          watch: { folder: '2라인 입고' },
          modelSwitches: [
            { ...model, at: '2026-12-24T01:00:00+00:00', lastPhotoNumber: 10 },
            { ...model, at: '2026-12-24T02:00:00+00:00', lastPhotoNumber: 10_000_036 },
          ],
        }),
        listInspectionRows: (rows: { items: object[] }, ...args: { after?: number }[]) =>
          withPhoto && args[2]?.after === 10_000_036
            ? { ...rows, items: [{ id: 10_000_037, name: '37.png' }] }
            : rows,
      };
    }, arrived);
    await page.getByText('운영 모델 및 검사 기준 변경 기록').click({ timeout: 20_000 });
    const periods = page
      .locator('details', { hasText: '운영 모델 및 검사 기준 변경 기록' })
      .locator('li');
    await expect(periods).toHaveCount(3);
    await expect(periods.nth(1)).toContainText('사진 11번부터');
    await expect(periods.nth(2)).toContainText(arrived ? '이 시각부터 접수한 사진' : '접수 없음');
    await expect(periods.nth(2)).not.toContainText('10,000,037번');
  });

test('검사 목록: 이름을 눌러도 ‘열기’와 같은 검사가 열린다', async ({ page }) => {
  const id = await openRunList(page, 'inspector');
  const row = page.locator('.inspector-runs tbody tr');
  await expect(row).toHaveCount(1);
  await row
    .getByRole('rowheader')
    .getByRole('link', { name: /검사 번호/ })
    .click();
  await expect(page).toHaveURL(new RegExp(`/operate/inspect/${id}$`));
  await expect(page.locator('.inspector-results tbody tr').first()).toBeVisible();
});

test('검사 삭제 확인은 남은 재검 장수를 말한다', async ({ page }) => {
  await startFolderRun(page);
  // 진행 중에는 장수가 바뀐다. 끝난 뒤의 장수를 읽는다.
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/^검사를 마쳤지만/, {
    timeout: 20_000,
  });
  const left = await page.locator('.run-counts > div').last().locator('b').innerText();
  await page.locator('details.run-fold > summary').last().click();
  await page.getByRole('button', { name: '보관', exact: true }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '보관', exact: true }).click();
  await page.getByRole('button', { name: '검사 삭제' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText(`남은 재검 ${left}장이 있습니다.`);
  await expect(dialog).toContainText('이 사진의 판정을 확정할 수 없습니다.');
  await dialog.getByRole('button', { name: '삭제하지 않음' }).click();
  await expect(page.getByRole('button', { name: '검사 삭제' })).toBeVisible();
});

/** 도우미 칸을 열거나 접어 둔 사람으로 화면을 연다. 이 칸이 화면의 너비를 바꾼다. */
const setAssistant = (page: Page, open: boolean) =>
  page.addInitScript((value) => localStorage.setItem('mv-assistant-open', value), open ? '1' : '0');

const KEPT = '화면에는 마지막으로 읽은 내용을 표시합니다.';
const heading = (page: Page) => page.locator('.review h2').first();

/**
 * 확인을 연 채 연결이 끊겼다가 돌아온다. 보던 사진이 그대로여야 한다. 안내는 운영 탭 줄에서는 단추를 옮기지 않고,
 * 탭이 없는 링크 화면(`linked`)에서는 확인 위에 자기 줄을 차지한다. 연결이 돌아올 때는 어느 화면에서도 단추가 움직이지 않는다.
 */
async function dropDuringReview(page: Page, linked = false) {
  const photo = await heading(page).innerText();
  const reject = page.getByRole('button', { name: /^불합격으로 (확정|마감)/ });
  const place = await reject.boundingBox();
  await setConnection(page, false);
  const notice = page.getByRole('alert').filter({ hasText: KEPT });
  await expect(notice).toBeVisible({ timeout: 20_000 });
  await expect(notice).toContainText(UNREACHABLE.message);
  await expect(heading(page)).toHaveText(photo);
  if (linked) {
    const box = (await notice.boundingBox())!;
    expect(box.y + box.height).toBeLessThanOrEqual(
      (await page.locator('.review').boundingBox())!.y,
    );
  } else expect(await reject.boundingBox()).toEqual(place);
  // 끊긴 동안 확정을 눌러도 확인을 닫지 않는다. 확정 뒤 다시 읽는 프로젝트도 이 화면을 바꾸지 않는다.
  if (await reject.isEnabled()) {
    await reject.click();
    await page.waitForTimeout(4_000);
  }
  await expect(notice).toBeVisible();
  await expect(page.locator('.review')).toBeVisible();
  await expect(page.getByText('불러오지 못했습니다', { exact: true })).toHaveCount(0);
  // 확정하면 다음 사진으로 넘어가 옆 칸의 글이 달라진다. 연결이 돌아오기 직전의 자리와 견준다.
  const shown = await heading(page).innerText();
  const during = await reject.boundingBox();
  await setConnection(page, true);
  await notice.getByRole('button', { name: '다시 시도' }).click();
  await expect(notice).toHaveCount(0);
  await expect(page.locator('.review')).toBeVisible();
  await expect(heading(page)).toHaveText(shown);
  expect(await reject.boundingBox()).toEqual(during);
}

test('연결이 끊겨도 열어 둔 확인을 닫지 않는다: 관리자', async ({ page }) => {
  await startFolderRun(page);
  await page.getByRole('button', { name: '확인 시작' }).first().click();
  await page.getByRole('button', { name: /^다음/ }).click();
  await dropDuringReview(page);
});

test('연결이 끊겨도 열어 둔 확인을 닫지 않는다: 검사자', async ({ page }) => {
  await openRunList(page, 'inspector');
  await page.getByRole('link', { name: /열기/ }).click();
  await page.getByRole('button', { name: '라인1/IMG_0005.jpg 확인' }).click();
  await dropDuringReview(page);
});

test('연결이 끊겨도 링크로 연 사진을 닫지 않는다', async ({ page }) => {
  await startFolderRun(page);
  await expect(page.getByRole('button', { name: '확인 시작' }).first()).toBeEnabled({
    timeout: 20_000,
  });
  await openLinkedPhoto(page, '5');
  await expect(heading(page)).toContainText('No. 5');
  await dropDuringReview(page, true);
});

/**
 * 종류를 고르는 검사로 바꾸어 링크로 연 사진을 본다. 예시 자료에는 그런 검사가 없으므로 종류의 확정은 시험이 받아 적는다
 * (`document.body.dataset.decided`).
 */
async function openLinkedKinds(page: Page, count: number) {
  await startFolderRun(page);
  await expect(page.getByRole('button', { name: '확인 시작' }).first()).toBeEnabled({
    timeout: 20_000,
  });
  await page.evaluate((n) => {
    const { api, change, instead } = window.runFaults;
    const classes = Array.from({ length: n }, (_, i) => `종류 ${i + 1}`);
    change.getInspection = (run: object) => ({ ...run, mode: 'sorting', classes });
    instead.decideInspection = (async (...args: Parameters<typeof api.decideInspection>) => {
      document.body.dataset.decided = (document.body.dataset.decided ?? '') + `[${args[3]}]`;
      return { ...(await api.decideInspection(args[0], args[1], args[2], 'NG', args[4])) };
    }) as never;
  }, count);
  await openLinkedPhoto(page, '5');
  await expect(heading(page)).toContainText('No. 5');
  await expect(page.locator('.decide-btn.kind')).toHaveCount(count);
  await expect(page.locator('.decide-btn.kind').first()).toBeEnabled();
}

// 움직임 보호만 따로 시험한다. 연결이 끊기면 0.4초 뒤에도 모든 판정이 잠긴다.
const READ_WARNING = { code: 'integrity_pending', message: '검사 기록을 확인하고 있습니다.' };

for (const viewport of [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
])
  for (const count of [4, 12])
    test(`연결 안내가 나타나고 사라지는 순간에 고르지 않은 종류가 확정되지 않는다: ${viewport.width}, 종류 ${count}`, async ({
      page,
    }) => {
      await page.setViewportSize(viewport);
      await setAssistant(page, false);
      await openLinkedKinds(page, count);
      const kinds = page.locator('.decide-btn.kind');
      const places = () =>
        kinds.evaluateAll((buttons) =>
          buttons.map((button) => {
            const { x, y, width, height } = button.getBoundingClientRect();
            return { x, y, width, height };
          }),
        );
      const middle = (box: { x: number; y: number; width: number; height: number }) =>
        [box.x + box.width / 2, box.y + box.height / 2] as const;
      const decided = () => page.evaluate(() => document.body.dataset.decided ?? '');
      /**
       * 안내의 역할이 바뀌어 그려진 바로 그때, 멈춰 있는 포인터의 자리를 누른다. 손이 떨려 2픽셀 움직인 것으로 한다.
       * `then`이 있으면 이어서 그 이름의 단추로 옮겨 곧바로 한 번 누르고, 0.5초마다 받을 때까지 다시 누른다. 느린
       * 기계에서는 안내가 그려진 뒤 0.4초를 재기 시작하는 때가 늦다. 처음 자리에 있던 단추의 이름을 돌려준다.
       */
      const pressWhen = (
        role: 'alert' | 'status',
        [x, y]: readonly [number, number],
        then?: string,
      ) =>
        page.evaluate(
          ([wanted, left, top, next]) =>
            new Promise<string>((resolve) => {
              const press = (at: Element, clientX: number, clientY: number) => {
                const init = { bubbles: true, cancelable: true, clientX, clientY, detail: 1 };
                for (const type of ['pointermove', 'pointerdown', 'pointerup', 'click'])
                  at.dispatchEvent(new PointerEvent(type, { ...init, pointerType: 'mouse' }));
              };
              const look = () => {
                if (!document.querySelector(`.run-read-notice [role="${wanted}"]`))
                  return requestAnimationFrame(look);
                const at = document.elementFromPoint(left, top)!;
                press(at, left + 2, top);
                const other = document.querySelector(`.decide-btn[aria-label="${next}"]`);
                if (other) {
                  const box = other.getBoundingClientRect();
                  const aim = () => press(other, box.x + box.width / 2, box.y + box.height / 2);
                  aim();
                  const again = () => {
                    if (document.body.dataset.decided) return;
                    aim();
                    setTimeout(again, 500);
                  };
                  setTimeout(again, 500);
                }
                resolve(at.closest('button')?.getAttribute('aria-label') ?? '');
              };
              look();
            }),
          [role, x, y, then ?? ''] as const,
        );

      const before = await places();
      const photo = await heading(page).innerText();
      // 종류를 고르려고 포인터를 올려 둔다. 안내가 나타나면 사진 칸이 그만큼 줄어 단추는 제자리에 남는다.
      const labels = await kinds.evaluateAll((all) =>
        all.map((b) => b.getAttribute('aria-label')!),
      );
      const target = middle(before[2]!);
      await page.mouse.move(...target);
      await page.evaluate((refused) => {
        window.runFaults.refuse = { getInspection: refused };
      }, READ_WARNING);
      // 그 누름은 버린다. 고른 종류로 옮겨 곧바로 누른 것도 버리고, 0.5초 뒤의 누름은 받는다.
      expect(await pressWhen('alert', target, labels[2])).toBe(labels[2]);
      // 종류가 많은 낮은 창에서는 단추도 줄어든 칸에 맞춰 조금 낮아진다. 그 밖에는 자리와 크기가 그대로다.
      if (count === 4 || viewport.width === 1920) expect(await places()).toEqual(before);
      await expect.poll(decided).toBe('[종류 3]');
      await expect(heading(page)).not.toHaveText(photo);
      await expect(kinds.first()).toBeEnabled();

      // 연결이 돌아와도 단추는 제자리에 있다. 그 순간의 누름은 고른 종류로 받는다.
      const during = await places();
      const aimed = middle(during[1]!);
      await page.mouse.move(...aimed);
      await page.evaluate(() => {
        window.runFaults.refuse = {};
      });
      expect(await pressWhen('status', aimed)).toBe(labels[1]);
      await expect.poll(decided).toBe('[종류 3][종류 2]');
      expect((await places()).map((box) => box.y)).toEqual(during.map((box) => box.y));
      await expect(page.locator('.run-read-notice')).toHaveText(/최신 내용을 다시 불러왔습니다\.$/);
    });

/** 안내가 나타난 지 이보다 빨리 누른 것은 0.4초 안의 누름이다. 더 늦게 눌린 시도는 세지 않고 다시 한다. */
const IN_TIME = 380;
const WINDOWS = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
];
type Point = readonly [number, number];

/** 누른 때(안내가 처음 그려진 뒤 몇 ms)와 그 자리에 있던 단추를 `document.body.dataset`에 적는다. */
const notePresses = (page: Page) =>
  page.evaluate(() => {
    const { dataset } = document.body;
    const note = (e: Event) => {
      dataset.at = dataset.notice ? String(performance.now() - Number(dataset.notice)) : '0';
      const button = (e.target as Element).closest?.('button');
      dataset.on = button?.getAttribute('aria-label') ?? button?.textContent ?? '';
    };
    for (const type of ['pointerdown', 'keydown']) addEventListener(type, note, true);
  });

/** 안내가 없는 새 화면으로 사진을 연다. 사진이 보인 지 0.4초가 지나 확정을 받을 수 있을 때 돌아온다. */
async function openWithoutNotice(page: Page, photo: string) {
  await setRefused(page, {});
  const notice = page.locator('.run-read-notice');
  if (await notice.count()) {
    await readNow(page);
    await expect(notice.getByRole('status')).toBeVisible();
  }
  await page.evaluate(() => {
    for (const name of ['notice', 'at', 'on', 'decided']) delete document.body.dataset[name];
  });
  await openLinkedPhoto(page, photo);
  await expect(notice).toHaveCount(0);
  await expect(heading(page)).toContainText(new RegExp(`No\\. ${photo}(?!\\d)`));
  await expect(page.locator('.decide-btn').first()).toBeEnabled();
  await page.waitForTimeout(500);
}

/** 안내가 나타나 처음 그려질 때 돌아온다. `frames`가 있으면 첫 두 프레임에 그 자리를 누른다. */
const showNotice = (page: Page, frames?: Point) =>
  page.evaluate(
    ([refused, at]) =>
      new Promise<void>((resolve) => {
        const press = () => {
          if (!at) return;
          const under = document.elementFromPoint(at[0], at[1])!;
          const init = { bubbles: true, cancelable: true, clientX: at[0], clientY: at[1] };
          for (const type of ['pointerdown', 'pointerup', 'click'])
            under.dispatchEvent(new PointerEvent(type, { ...init, detail: 1 }));
        };
        const look = () => {
          if (!document.querySelector('.run-read-notice [role="alert"]'))
            return requestAnimationFrame(look);
          document.body.dataset.notice = String(performance.now());
          press();
          requestAnimationFrame(() => {
            press();
            resolve();
          });
        };
        look();
        window.runFaults.refuse = { getInspection: refused };
        dispatchEvent(new Event('offline'));
        dispatchEvent(new Event('online'));
      }),
    [READ_WARNING, frames ?? null] as const,
  );

/** 안내가 처음 그려진 지 `ms`가 될 때까지 기다린다. */
const afterNotice = (page: Page, ms: number) =>
  page.evaluate(
    (wait) =>
      new Promise((resolve) =>
        setTimeout(resolve, Number(document.body.dataset.notice) + wait - performance.now()),
      ),
    ms,
  );

for (const viewport of WINDOWS)
  test(`안내가 나타난 지 0.4초 안의 누름은 포인터가 어디에 있었든 받지 않는다: ${viewport.width}`, async ({
    page,
  }) => {
    test.setTimeout(150_000);
    await page.setViewportSize(viewport);
    await setAssistant(page, false);
    await openLinkedKinds(page, 12);
    await notePresses(page);
    const { mouse, keyboard } = page;
    const middle = async (selector: string, nth = 0): Promise<Point> => {
      const box = (await page.locator(selector).nth(nth).boundingBox())!;
      return [box.x + box.width / 2, box.y + box.height / 2];
    };
    // 안내가 나타나도 종류 3은 제자리에 있다.
    const kind = await middle('.decide-btn.kind', 2);
    const photo = await middle('.review-image');
    const labels = await page
      .locator('.decide-btn.kind')
      .evaluateAll((all) => all.map((b) => b.getAttribute('aria-label')!));
    const click = async () => {
      await mouse.down();
      await mouse.up();
    };
    const tap = () =>
      page.evaluate(([x, y]) => {
        const init = { bubbles: true, cancelable: true, clientX: x, clientY: y, detail: 1 };
        const under = document.elementFromPoint(x, y)!;
        for (const type of ['pointerdown', 'pointerup', 'click'])
          under.dispatchEvent(new PointerEvent(type, { ...init, pointerType: 'touch' }));
      }, kind);

    let left = ['5', '10', '15', '20', '25', '30'];
    const decided = () => page.evaluate(() => document.body.dataset.decided ?? '');
    /** 포인터를 `from`에 두고 안내를 나타나게 한 뒤 `act`를 한다. `late`가 아니면 0.4초 안에 누른 시도만 센다. */
    const attempt = (
      name: string,
      from: Point,
      act: () => Promise<unknown>,
      { records = '', on = labels[2], late = false, frames = false, before = async () => {} } = {},
    ) =>
      test.step(name, async () => {
        for (let tries = 1; ; tries++) {
          await openWithoutNotice(page, left[0]!);
          await mouse.move(...from);
          await before();
          await showNotice(page, frames ? kind : undefined);
          await act();
          const { at, on: pressed } = await page.evaluate(() => ({ ...document.body.dataset }));
          const inTime = Number(at) < IN_TIME;
          if (late || inTime) {
            expect(pressed, name).toBe(on);
            if (records) await expect.poll(decided, name).toBe(records);
            else await page.waitForTimeout(300);
            expect.soft(await decided(), name).toBe(records);
          }
          if (await decided()) left = left.slice(1);
          if (late || inTime) return;
          expect(tries, `${name}: 0.4초 안에 누르지 못했습니다.`).toBeLessThan(4);
        }
      });

    await attempt('종류로 가던 포인터, 0.13초', photo, async () => {
      await mouse.move(...kind);
      await afterNotice(page, 130);
      await click();
    });
    await attempt('종류로 가던 포인터, 0.25초', photo, async () => {
      await mouse.move(...kind, { steps: 3 });
      await afterNotice(page, 250);
      await click();
    });
    await attempt('단추를 벗어났다가 돌아온 포인터', kind, async () => {
      await mouse.move(...photo);
      await mouse.move(...kind);
      await afterNotice(page, 130);
      await click();
    });
    await attempt('멈춰 있던 포인터', kind, async () => {
      await afterNotice(page, 100);
      await click();
    });
    await attempt('첫 두 프레임', photo, async () => {}, { frames: true });
    await attempt('손가락', photo, async () => {
      await afterNotice(page, 80);
      await tap();
    });
    await attempt('누른 채 0.4초를 넘겨 뗀 포인터', photo, async () => {
      await mouse.move(...kind);
      await mouse.down();
      await afterNotice(page, 700);
      await mouse.up();
    });
    await attempt('잇따른 두 번', photo, async () => {
      await mouse.move(...kind);
      await click();
      await click();
    });
    await attempt('안내보다 먼저 누르고 나중에 뗀 포인터', kind, () => mouse.up(), {
      before: () => mouse.down(),
      records: '[종류 3]',
    });

    // 0.5초가 지난 누름과 자리와 관계없는 누름은 받는다.
    await attempt(
      '종류로 가던 포인터, 0.5초',
      photo,
      async () => {
        await mouse.move(...kind);
        await afterNotice(page, 500);
        await click();
      },
      { late: true, records: '[종류 3]' },
    );
    await attempt(
      '손가락, 0.55초',
      photo,
      async () => {
        await afterNotice(page, 550);
        await tap();
      },
      { late: true, records: '[종류 3]' },
    );
    await attempt('숫자 키', photo, () => keyboard.press('3'), { records: '[종류 3]', on: '' });
    await attempt('초점이 있는 단추의 Enter', photo, () => keyboard.press('Enter'), {
      before: () => page.locator('.decide-btn.kind').nth(1).focus(),
      records: '[종류 2]',
      on: labels[1]!,
    });
  });

/** 검사가 끝나 어느 사진이든 링크로 열 수 있을 때 돌아온다. */
async function startFinishedRun(page: Page) {
  await startFolderRun(page);
  await expect(page.getByRole('button', { name: '확인 시작' }).first()).toBeEnabled({
    timeout: 20_000,
  });
}

/** 안내를 볼 수 있는 화면마다 사진을 열고, 반드시 있어야 하는 단추의 이름을 돌려준다. */
const SCENES: Record<string, (page: Page) => Promise<string[]>> = {
  '합격과 불합격': async (page) => {
    await startFinishedRun(page);
    await openLinkedPhoto(page, '5');
    return ['합격으로 확정', '불합격으로 확정', '근거 보기'];
  },
  '종류 12': async (page) => {
    await openLinkedKinds(page, 12);
    return Array.from({ length: 12 }, (_, i) => `종류 ${i + 1}`);
  },
  '이견 정리': async (page) => {
    await startFinishedRun(page);
    await page.evaluate(() => {
      window.runFaults.change.listInspectionRows = (rows: { items: { id: number }[] }) => ({
        ...rows,
        items: rows.items.map((row) =>
          row.id === 5
            ? {
                ...row,
                disputedDecision: 'NG',
                disputedOpinion: 'OK',
                settlement: { canSettle: true, toSettle: true },
              }
            : row,
        ),
      });
    });
    await openLinkedPhoto(page, '5');
    return ['합격', '불합격', '사유', '정리'];
  },
  '보기 전용': async (page) => {
    await openRunList(page, 'viewer');
    await page.getByRole('link', { name: /열기/ }).click();
    await expect(page.locator('.inspector-results tbody tr').first()).toBeVisible();
    await openLinkedPhoto(page, '5');
    return [];
  },
  '두 사람 확인': async (page) => {
    await openFaultApp(
      page,
      '/p/recent-screw/operate/inspect?fake=fast&review=second-inspection-shown',
    );
    await page.getByRole('radio', { name: '서버 폴더' }).waitFor({ state: 'attached' });
    await page.evaluate(async () => {
      const { api } = window.runFaults;
      const run = await api.startInspection('recent-screw', {
        kind: 'folder',
        folder: '2라인 입고',
      });
      const read = () => api.getInspection('recent-screw', run.id);
      while ((await read()).state !== 'completed')
        await new Promise((resolve) => setTimeout(resolve, 100));
      const { policyRevision } = await read();
      const { items } = await api.listInspectionRows('recent-screw', run.id, { verdict: 'REVIEW' });
      for (const row of items.filter((r) => r.decision === null && r.id % 5 === 0).slice(0, 3))
        await api.decideInspection('recent-screw', run.id, row.id, 'NG', {
          revision: row.decisionRevision,
          policyRevision,
        });
    });
    await page.getByRole('link', { name: /^모두비전 오늘로/ }).click();
    await page
      .locator('.queue-row', { hasText: '두 사람 확인' })
      .first()
      .getByRole('button', { name: /맡고 확인 시작/ })
      .click();
    return ['동의', '다른 의견'];
  },
};

interface Control {
  name: string;
  /** 안내와 함께 자리가 바뀌었다 */
  moved: boolean;
  /** 안내와 같은 부모 안에서 안내보다 뒤에 있다 */
  below: boolean;
  /** 누름과 click이 화면까지 갔다 */
  taken: boolean;
}

/**
 * 안내가 처음 그려진 프레임과 0.15초 뒤에, 그 직전까지 화면에 있던 단추·입력·링크를 모두 한 번씩 누른다. 화면이 실제로
 * 바뀌지 않도록 누름을 문서에서 멈추고 거기까지 왔는지만 적는다. 없어진 것의 이름은 `gone`에 적는다.
 */
const pressEverything = (page: Page) =>
  page.evaluate(
    (refused) =>
      new Promise<{ first: Control[]; second: Control[]; at: number; gone: string[] }>(
        (resolve) => {
          let before = new Map<Element, DOMRect>();
          let arrived = 0;
          const arrive = (e: Event) => {
            arrived++;
            e.preventDefault();
            e.stopImmediatePropagation();
          };
          const nameOf = (e: Element) =>
            (e.getAttribute('aria-label') ?? (e.textContent!.trim() || e.tagName)).slice(0, 40);
          const pressAll = () => {
            const line = document.querySelector('.run-read-notice')!;
            for (const type of ['pointerdown', 'click'])
              document.addEventListener(type, arrive, true);
            const table = [...before].map(([e, was]) => {
              const now = e.getBoundingClientRect();
              arrived = 0;
              for (const type of ['pointerdown', 'click'])
                e.dispatchEvent(
                  new PointerEvent(type, { bubbles: true, cancelable: true, detail: 1 }),
                );
              return {
                name: nameOf(e),
                moved: (['x', 'y', 'width', 'height'] as const).some(
                  (side) => Math.abs(now[side] - was[side]) > 0.5,
                ),
                below:
                  line.parentElement!.contains(e) &&
                  !line.contains(e) &&
                  !!(line.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING),
                taken: arrived > 0,
              };
            });
            for (const type of ['pointerdown', 'click'])
              document.removeEventListener(type, arrive, true);
            return table;
          };
          const look = () => {
            if (!document.querySelector('.run-read-notice [role="alert"]')) {
              const all = document.querySelectorAll(
                'button, a[href], input, select, textarea, label, summary',
              );
              before = new Map(
                [...all]
                  .map((e) => [e, e.getBoundingClientRect()] as const)
                  .filter(([, box]) => box.width > 0 && box.height > 0),
              );
              return requestAnimationFrame(look);
            }
            const start = performance.now();
            const gone = [...before.keys()].filter((e) => !e.isConnected).map(nameOf);
            const first = pressAll();
            setTimeout(() => {
              const at = performance.now() - start;
              resolve({ first, second: pressAll(), at, gone });
            }, 150);
          };
          look();
          window.runFaults.refuse = { getInspection: refused };
          dispatchEvent(new Event('offline'));
          dispatchEvent(new Event('online'));
        },
      ),
    UNREACHABLE,
  );

const ABOVE = '줄보다 앞에 있는 단추';
for (const viewport of WINDOWS.map((size) => dockSize(size, true)))
  for (const [scene, open] of Object.entries(SCENES))
    test(`안내 아래의 단추는 움직이지 않은 것도 0.4초 동안 받지 않고 그 밖의 단추는 받는다: ${scene}, ${viewport.width}`, async ({
      page,
    }) => {
      await page.setViewportSize(viewport);
      await setAssistant(page, true);
      const wanted = await open(page);
      await expect(page.locator('.review')).toBeVisible({ timeout: 20_000 });
      await expect(page.getByRole('button', { name: '도우미 접기' }).first()).toBeVisible();
      for (const button of await page.locator('.decide-btn').all())
        await expect(button).toBeEnabled();
      // 안내와 같은 부모 안에 줄보다 앞에 있는 단추를 하나 둔다. 지금 화면에는 그런 단추가 없다.
      await page.evaluate((name) => {
        const button = document.createElement('button');
        button.textContent = name;
        document.querySelector('.screen:has(.review)')!.before(button);
      }, ABOVE);
      await page.waitForTimeout(500);

      const { first, second, at, gone } = await pressEverything(page);
      expect(gone).toEqual([]);
      const names = (all: Control[], below: boolean) =>
        all.filter((c) => c.below === below).map((c) => c.name);
      const below = names(first, true);
      for (const name of wanted)
        expect(
          below.some((m) => m.includes(name)),
          name,
        ).toBe(true);
      expect(names(first, false)).toEqual(expect.arrayContaining([ABOVE, '도우미 접기']));
      expect(first.filter((c) => c.moved && !c.below)).toEqual([]);
      const wrong = (all: Control[]) => all.filter((c) => c.below === c.taken);
      expect.soft(wrong(first)).toEqual([]);
      if (at < IN_TIME) expect.soft(wrong(second)).toEqual([]);
      const still = names(first, false);
      const description =
        `안내 아래 ${below.length}: ${below.join(', ')} / 그 밖 ${still.length}: ${still.join(', ')}` +
        ` / 두 번째 누름 ${Math.round(at)} ms`;
      test.info().annotations.push({ type: '누른 단추', description });
    });

for (const viewport of WINDOWS)
  test(`안내가 나타난 순간에도 도우미 칸의 단추는 곧바로 받는다: ${viewport.width}`, async ({
    page,
  }) => {
    await page.setViewportSize(viewport);
    await setAssistant(page, true);
    await startFinishedRun(page);
    await notePresses(page);
    await openWithoutNotice(page, '5');
    if (viewport.width === 1366) await page.locator('.assistant-toggle').click();
    const fold = page.getByRole('button', { name: '도우미 접기' }).first();
    const box = (await fold.boundingBox())!;
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await showNotice(page);
    await page.mouse.down();
    await page.mouse.up();
    await expect(fold).toBeHidden();
    expect(Number(await page.locator('body').getAttribute('data-at'))).toBeLessThan(IN_TIME);
  });

for (const open of [false, true])
  test(`${open ? 1367 : 1366}×768에서 연결 안내는 링크로 연 사진의 문장과 단추를 가리지 않는다: 도우미 칸 ${open ? '열림' : '닫힘'}`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: open ? 1367 : 1366, height: 768 });
    await setAssistant(page, open);
    await startFolderRun(page);
    await expect(page.getByRole('button', { name: '확인 시작' }).first()).toBeEnabled({
      timeout: 20_000,
    });
    await openLinkedPhoto(page, '5');
    await expect(heading(page)).toContainText('No. 5');
    await setConnection(page, false);
    const notice = page.getByRole('alert').filter({ hasText: KEPT });
    await expect(notice).toBeVisible({ timeout: 20_000 });
    const covered = () =>
      notice.evaluate((alert) => {
        const box = alert.getBoundingClientRect();
        const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        const under: string[] = [];
        while (texts.nextNode()) {
          const text = texts.currentNode;
          if (!text.textContent?.trim() || alert.contains(text)) continue;
          const range = document.createRange();
          range.selectNodeContents(text);
          for (const r of range.getClientRects())
            if (
              r.right > box.left &&
              r.left < box.right &&
              r.bottom > box.top &&
              r.top < box.bottom
            )
              under.push(text.textContent.trim());
        }
        return under;
      });
    expect(await covered()).toEqual([]);
    await expect(page.locator('.review .held-note').first()).toContainText(
      '이번 버전은 자동 합격을 열지 않습니다.',
    );
    await page.locator('.review').getByText('근거 보기').first().click({ trial: true });
    // 확정 단추는 안내가 있어도 첫 화면에 다 보인다.
    for (const name of ['합격으로 확정', '불합격으로 확정'])
      await expect(page.getByRole('button', { name, exact: true })).toBeInViewport({ ratio: 1 });
  });

/** 서버가 줄 수 있는 긴 문장. 도우미 칸을 연 1367×768에서 두 줄이 된다. */
const LONG = {
  code: 'disk_nearly_full',
  message:
    '서버의 저장 공간이 부족하여 검사 기록을 읽지 못했습니다. 관리자에게 저장 공간을 확보하도록 요청한 뒤 다시 시도하십시오.',
};

for (const viewport of [
  { width: 1367, height: 768 },
  { width: 1920, height: 1080 },
])
  test(`안내의 문장이 바뀌거나 도우미 칸을 여닫아도 그 줄의 높이가 같다: ${viewport.width}`, async ({
    page,
  }) => {
    await page.setViewportSize(viewport);
    await setAssistant(page, true);
    await startFolderRun(page);
    await expect(page.getByRole('button', { name: '확인 시작' }).first()).toBeEnabled({
      timeout: 20_000,
    });
    await openLinkedPhoto(page, '5');
    await expect(heading(page)).toContainText('No. 5');
    const line = page.locator('.run-read-notice');
    const alert = line.getByRole('alert');
    const sentence = alert.locator('span');
    const again = line.getByRole('status');
    const reject = page.getByRole('button', { name: '불합격으로 확정', exact: true });
    const place = async () => [(await line.boundingBox())!.height, await reject.boundingBox()];
    /** 다음 읽기를 기다리지 않고 바로 읽는다 */
    const retry = () => alert.getByRole('button', { name: '다시 시도' }).click();

    await setRefused(page, { getInspection: READ_WARNING });
    await expect(sentence).toContainText(READ_WARNING.message, { timeout: 20_000 });
    const short = await place();
    const oneLine = (await sentence.boundingBox())!.height;
    await setRefused(page, { getInspection: LONG });
    await retry();
    await expect(sentence).toContainText(LONG.message);
    expect(await place()).toEqual(short);
    if (viewport.width === 1367)
      expect((await sentence.boundingBox())!.height).toBeGreaterThan(1.5 * oneLine);
    // 두 줄까지는 스크롤 없이 다 보인다.
    expect(await sentence.evaluate((e) => e.scrollHeight - e.clientHeight)).toBeLessThanOrEqual(0);
    await setRefused(page, {});
    await retry();
    await expect(again).toBeVisible();
    expect(await place()).toEqual(short);

    // 칸을 접거나 창을 좁혀도 줄의 높이는 같고, 그 너비에서도 문장에 따라 단추가 움직이지 않는다.
    await page.getByRole('button', { name: '도우미 접기' }).first().click();
    expect((await place())[0]).toBe(short[0]);
    await page.setViewportSize({ width: 1000, height: viewport.height });
    await page.waitForTimeout(300);
    const narrow = await place();
    expect(narrow[0]).toBe(short[0]);
    await setRefused(page, { getInspection: LONG });
    await expect(sentence).toContainText(LONG.message, { timeout: 20_000 });
    expect(await place()).toEqual(narrow);
  });

/**
 * 재검 `left`장만 남긴 검사를 연다. 남은 재검이 없어지면 검사 상태가 바뀌어 목록을 다시 읽는다.
 * 그때 재검 목록이 먼저 답하고 불합격 목록은 늦게 답한다.
 */
async function openWithLateRejects(
  page: Page,
  role: 'inspector' | 'viewer' | 'manager',
  left: number,
) {
  let id: string;
  if (role === 'manager') {
    await startFolderRun(page, '?fake=fast&role=manager');
    await expect(page.getByRole('heading', { level: 1, name: /^검사를 마쳤/ })).toBeVisible({
      timeout: 30_000,
    });
    id = page.url().split('/').pop()!;
  } else id = await openRunList(page, role);
  await page.evaluate(
    async ([runId, keep]) => {
      const { api, change } = window.runFaults;
      const run = await api.getInspection('recent-screw', runId);
      const { items } = await api.listInspectionRows('recent-screw', runId, { verdict: 'REVIEW' });
      // 번호가 앞선 보통 재검(5번부터)만 남기고 처리하지 못한 사진(13, 26번)도 닫는다.
      const waiting = items.filter((row) => row.decision === null).sort((a, b) => b.id - a.id);
      for (const row of waiting.slice(0, waiting.length - keep))
        await api.decideInspection('recent-screw', runId, row.id, 'NG', {
          revision: row.decisionRevision,
          policyRevision: run.policyRevision,
          closureReason: '시험',
        });
      change.getInspection = (value: { reviewCount: number }) =>
        value.reviewCount > 0 ? { ...value, state: 'needs_review' } : value;
    },
    [id, left] as const,
  );
  if (role === 'manager') {
    await readNow(page);
  } else {
    await page.getByRole('link', { name: /열기/ }).click();
    await expect(page.locator('.inspector-results tbody tr').first()).toBeVisible();
  }
  return id;
}

/** 이제부터 불합격 목록만 늦게 답한다. 열어 둔 사진 화면에 표시를 남겨 다시 만들어지면 알 수 있게 한다. */
const delayRejects = (page: Page) =>
  page.evaluate(() => {
    document.querySelector('.review')!.setAttribute('data-kept', '');
    window.runFaults.change.listInspectionRows = async (
      rows: object,
      ...args: { verdict?: string }[]
    ) => {
      const { verdict } = args[2] ?? {};
      if (verdict === 'NG') await new Promise((resolve) => setTimeout(resolve, 1_500));
      if (verdict) document.body.dataset.answers = (document.body.dataset.answers ?? '') + verdict;
      return rows;
    };
  });
/** 재검 목록이 답한 뒤에 불합격 목록이 답했다. */
const rejectsAnswered = (page: Page) =>
  expect(page.locator('body')).toHaveAttribute('data-answers', /REVIEW.*NG/, { timeout: 25_000 });

test('시작한 사진을 불합격으로 확정해도 검사자의 확인은 보던 사진에 머문다', async ({ page }) => {
  await openWithLateRejects(page, 'inspector', 3);
  await page.getByRole('button', { name: '확인 시작', exact: true }).click();
  const remaining = page.locator('.review-remaining');
  const reject = page.getByRole('button', { name: '불합격으로 확정', exact: true });
  const first = await heading(page).innerText();
  await delayRejects(page);
  for (const left of [3, 2, 1]) {
    await expect(remaining).toHaveText(`남은 사진 ${left}장`);
    await expect(reject).toBeEnabled();
    if (left > 1) await reject.click();
  }
  const last = await heading(page).innerText();
  expect(last).not.toBe(first);
  await reject.click();
  await rejectsAnswered(page);
  const done = page.locator('.review-done');
  await expect(done).toContainText('모델이 불합격으로 본 사진 5장은 사람이 확인하지 않았습니다.');
  await expect(done.getByRole('link', { name: '불합격 사진 확인' })).toBeVisible();
  await expect(page.locator('.review[data-kept]')).toBeVisible();
  await expect(heading(page)).toHaveText(last);
  // 마지막 확정을 되돌릴 수 있다.
  await page.keyboard.press('z');
  await expect(remaining).toHaveText('남은 사진 1장');
  await expect(done).toHaveCount(0);
  await expect(heading(page)).toHaveText(last);
  await expect(reject).toBeEnabled();
});

test('다른 사람이 불합격으로 확정해도 보기 전용의 사진은 닫히지 않는다', async ({ page }) => {
  const id = await openWithLateRejects(page, 'viewer', 1);
  await page
    .locator('.inspector-results tbody tr', { hasText: '확인 대기' })
    .getByRole('button')
    .click();
  const photo = page.locator('.review');
  await expect(photo).toBeVisible();
  await delayRejects(page);
  await page.evaluate(async (runId) => {
    const { api } = window.runFaults;
    const run = await api.getInspection('recent-screw', runId);
    const { items } = await api.listInspectionRows('recent-screw', runId, { verdict: 'REVIEW' });
    const row = items.find((r) => r.decision === null)!;
    await api.decideInspection('recent-screw', runId, row.id, 'NG', {
      revision: row.decisionRevision,
      policyRevision: run.policyRevision,
    });
  }, id);
  await rejectsAnswered(page);
  await expect(page.locator('.review[data-kept]')).toBeVisible();
  await expect(photo.locator('.review-verdict')).toContainText('불합격');
});

test('다른 사람이 확정한 사진이 읽은 불합격 목록에 없으면 보기 전용의 사진을 닫는다', async ({
  page,
}) => {
  const id = await openWithLateRejects(page, 'viewer', 1);
  await page
    .locator('.inspector-results tbody tr', { hasText: '확인 대기' })
    .getByRole('button')
    .click();
  await expect(page.locator('.review-verdict')).toContainText('재검');
  await page.evaluate(async (runId) => {
    const { api, change } = window.runFaults;
    const run = await api.getInspection('recent-screw', runId);
    const { items } = await api.listInspectionRows('recent-screw', runId, { verdict: 'REVIEW' });
    const row = items.find((r) => r.decision === null)!;
    // 그 사진은 불합격 목록의 다음 쪽에 있다.
    change.listInspectionRows = (
      rows: { items: { id: number }[] },
      ...args: { verdict?: string }[]
    ) =>
      args[2]?.verdict === 'NG'
        ? { ...rows, items: rows.items.filter((r) => r.id !== row.id), nextCursor: 10_000 }
        : rows;
    await api.decideInspection('recent-screw', runId, row.id, 'NG', {
      revision: row.decisionRevision,
      policyRevision: run.policyRevision,
    });
  }, id);
  await expect(page.locator('.review')).toHaveCount(0, { timeout: 25_000 });
  await expect(page.locator('.inspector-results tbody tr').first()).toBeVisible();
  await expect(page.getByRole('button', { name: '더 보기' })).toBeVisible();
});

test('없는 검사는 두 역할이 같은 문장과 목록으로 가는 단추를 본다', async ({ page }) => {
  for (const role of ['admin', 'inspector']) {
    await openFaultApp(page, `/p/recent-screw/operate/inspect/run-none?fake=fast&role=${role}`);
    const block = page.getByRole('alert').filter({ hasText: '불러오지 못했습니다' });
    await expect(page.getByRole('heading', { name: '검사 번호 run-no' })).toBeVisible();
    await expect(block).toContainText('이 검사를 찾을 수 없습니다. 검사 목록에서 다시 여십시오.');
    await expect(block.getByRole('button', { name: '다시 시도' })).toHaveCount(0);
    await page.locator('.page-head').getByRole('link', { name: '검사 목록', exact: true }).click();
    await expect(page).toHaveURL(/\/operate\/inspect$/);
  }
});

test('한 번도 읽지 못한 검사는 관리자에게도 서버의 문장을 보인다', async ({ page }) => {
  const reason = '검사 파일을 확인하는 중입니다.';
  await openFaultApp(page, '/p/recent-screw/operate/inspect?fake=fast');
  await page.evaluate((message) => {
    window.runFaults.refuse.getInspection = { code: 'integrity_pending', message };
    history.pushState({ key: 'other', idx: 9 }, '', location.pathname + '/run-other');
    dispatchEvent(new PopStateEvent('popstate', { state: history.state }));
  }, reason);
  const block = page.getByRole('alert').filter({ hasText: reason });
  await expect(block).toBeVisible();
  await expect(block.getByRole('button', { name: '다시 시도' })).toBeVisible();
  await expect(page.getByText('이 검사를 불러오지 못했습니다.')).toHaveCount(0);
});

for (const viewport of [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
])
  test(`검사가 끝나도 ‘확인 시작’이 움직이지 않는다: ${viewport.width}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await setAssistant(page, false);
    await startFolderRun(page, '?fake=fast', (run) => ({
      ...run,
      state: 'running',
      processed: Math.min(run.processed, run.total - 1),
      pace: { basis: 'measured', photosPerMinute: 60, remainingSeconds: 5 },
    }));
    const start = page.getByRole('button', { name: '확인 시작' }).first();
    await expect(start).toBeEnabled({ timeout: 20_000 });
    await expect(page.getByText('36장 중 35장 처리')).toBeVisible();
    await expect(page.getByTestId('inspection-pace')).toBeVisible();
    const before = await start.boundingBox();
    await page.evaluate(() => {
      window.runFaults.change = {};
    });
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(
      '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    );
    expect(await start.boundingBox()).toEqual(before);
    await expect(start).toBeInViewport({ ratio: 1 });
    // 같은 카드가 끝난 상태를 말한다. 중지 단추는 없다.
    await expect(page.getByText('36장 중 36장 처리')).toBeVisible();
    await expect(page.getByText('사진을 모두 처리했습니다.')).toBeVisible();
    await expect(page.getByRole('progressbar', { name: '검사 진행' })).toHaveAttribute(
      'aria-valuenow',
      '100',
    );
    await expect(page.getByRole('button', { name: '검사 중지' })).toHaveCount(0);
    // 끝난 뒤에 연 검사에는 진행 카드를 두지 않는다.
    await page.getByRole('button', { name: '검사 목록', exact: true }).click();
    // 주소가 먼저 바뀐다. 목록이 그려져 검사 화면이 닫힌 뒤에 돌아온다.
    await expect(page.getByRole('button', { name: '검사 시작', exact: true })).toBeVisible();
    await page.goBack();
    await expect(start).toBeEnabled();
    await expect(page.getByText('사진을 모두 처리했습니다.')).toHaveCount(0);
  });

/**
 * 진행 중인 검사를 연다. 목록에는 불량 가능성이 가장 낮은 재검 두 장만 있다. 검사가 끝나면 볼 재검의 번호를 순서대로 돌려준다.
 */
async function openEnding(page: Page, role: 'admin' | 'manager' | 'inspector', scene = '') {
  await openFaultApp(page, `/p/recent-screw/operate/inspect?fake=fast${scene}&role=${role}`);
  await page.getByRole('link', { name: '검사', exact: true }).first().waitFor();
  return page.evaluate(async () => {
    const { api, change } = window.runFaults;
    const run = await api.startInspection('recent-screw', { kind: 'folder', folder: '2라인 입고' });
    while ((await api.getInspection('recent-screw', run.id)).state !== 'completed')
      await new Promise((resolve) => setTimeout(resolve, 100));
    const { items } = await api.listInspectionRows('recent-screw', run.id, {
      verdict: 'REVIEW',
      order: 'defect',
    });
    change.getInspection = (value: { total: number }) => ({
      ...value,
      state: 'running',
      processed: value.total - 1,
    });
    change.listInspectionRows = (rows: { items: object[] }) => ({
      ...rows,
      items: rows.items.slice(-2),
    });
    history.pushState({ key: 'ending', idx: 9 }, '', location.pathname + '/' + run.id);
    dispatchEvent(new PopStateEvent('popstate', { state: history.state }));
    return items.filter((row) => row.decision === null).map((row) => row.id);
  });
}
const WAITING = '확인할 사진을 불러오는 중입니다. 잠시 후 확인을 시작할 수 있습니다.';

for (const role of ['admin', 'inspector'] as const) {
  test(`검사가 끝나면 목록을 다시 읽은 뒤에 첫 재검부터 확인을 시작한다: ${role}`, async ({
    page,
  }) => {
    const ids = await openEnding(page, role);
    expect(ids.length).toBeGreaterThan(2);
    const start = page.getByRole('button', { name: '확인 시작', exact: true });
    await expect(start).toBeEnabled();
    await page.evaluate(() => {
      const { change } = window.runFaults;
      const answered = new Promise((resolve) =>
        addEventListener('list-answers', resolve, { once: true }),
      );
      delete change.getInspection;
      change.listInspectionRows = async (rows: object) => {
        await answered;
        return rows;
      };
    });
    await expect(page.getByText(/36장 중 36장|36 \/ 36장/).first()).toBeVisible();
    await expect(start).toBeDisabled();
    await expect(page.getByText(WAITING)).toBeVisible();
    const waiting = await start.boundingBox();
    await page.waitForTimeout(1_500);
    await expect(start).toBeDisabled();
    await page.evaluate(() => dispatchEvent(new Event('list-answers')));
    await expect(start).toBeEnabled();
    await expect(page.getByText(WAITING)).toHaveCount(0);
    expect(await start.boundingBox()).toEqual(waiting);
    await start.click();
    await expect(heading(page)).toContainText(new RegExp(`No\\. ${ids[0]}(?!\\d)`));
  });

  test(`끝난 뒤의 목록을 읽지 못하면 기다림을 끝내고 오류를 보인다: ${role}`, async ({ page }) => {
    const ids = await openEnding(page, role);
    const start = page.getByRole('button', { name: '확인 시작', exact: true });
    await expect(start).toBeEnabled();
    await page.evaluate((refused) => {
      window.runFaults.change = {};
      window.runFaults.refuse = { listInspectionRows: refused };
    }, UNREACHABLE);
    const error = page.getByRole('alert').filter({ hasText: UNREACHABLE.message });
    await expect(error).toBeVisible();
    await expect(page.getByText(WAITING)).toHaveCount(0);
    // 관리자의 단추는 꺼져 있고, 검사자의 단추는 오류가 있는 동안 없다.
    if (role === 'admin') await expect(start).toBeDisabled();
    else await expect(start).toHaveCount(0);
    await setRefused(page, {});
    await error.getByRole('button', { name: '다시 시도' }).click();
    await expect(start).toBeEnabled();
    await start.click();
    await expect(heading(page)).toContainText(new RegExp(`No\\. ${ids[0]}(?!\\d)`));
  });
}

/** 이 화면에 함께 나올 수 있는 안내를 모두 켠다: 검사 영역, 두 사람 확인, 자동 합격과 자동 불합격의 보류 */
const showEveryNote = (page: Page) =>
  page.evaluate(() => {
    const { change } = window.runFaults;
    const running = change.getInspection as (run: object) => object;
    change.getInspection = (run: object) => ({
      ...(document.body.dataset.ended ? run : running(run)),
      ...(document.body.dataset.ended
        ? {}
        : { pace: { basis: 'measured', photosPerMinute: 60, remainingSeconds: 5 } }),
      appliedRegion: { revision: 3, masked: true, whole: false },
      secondChecks: { pending: 2, agreed: 1, disagreed: 1, unmatched: 0 },
      heldRejectReviewCount: 4,
    });
  });

// 도우미를 열고 본문을 조작하는 검사는 두 칸을 함께 쓰는 가장 작은 폭에서 한다.
function dockSize(viewport: (typeof WINDOWS)[number], open: boolean) {
  return open && viewport.width === 1366 ? { ...viewport, width: 1367 } : viewport;
}

for (const role of ['admin', 'manager', 'inspector'] as const)
  for (const viewport of WINDOWS)
    for (const open of [false, true])
      test(`안내가 모두 있어도 ‘확인 시작’은 첫 화면의 같은 자리에 있다: ${role}, ${dockSize(viewport, open).width}, 도우미 칸 ${open ? '열림' : '닫힘'}`, async ({
        page,
      }) => {
        await page.setViewportSize(dockSize(viewport, open));
        await setAssistant(page, open);
        await openEnding(page, role);
        await showEveryNote(page);
        const start = page.getByRole('button', { name: '확인 시작', exact: true });
        const region = page.getByRole('note').filter({ hasText: '검사 영역' });
        await expect(region).toBeVisible();
        await expect(page.getByText('두 사람 확인 대기 사진')).toBeVisible();
        await expect(page.locator('.held-note')).toHaveCount(1);
        await expect(start).toBeEnabled();
        await expect(start).toBeInViewport({ ratio: 1 });
        const running = await start.boundingBox();

        // 검사가 끝나고 목록을 다시 읽는 동안
        await page.evaluate(() => {
          const answered = new Promise((resolve) =>
            addEventListener('list-answers', resolve, { once: true }),
          );
          document.body.dataset.ended = 'yes';
          window.runFaults.change.listInspectionRows = async (rows: object) => {
            await answered;
            return rows;
          };
        });
        await expect(page.getByText(WAITING)).toBeVisible();
        await expect(start).toBeDisabled();
        await expect(start).toBeInViewport({ ratio: 1 });
        expect(await start.boundingBox()).toEqual(running);

        // 목록을 읽은 뒤. 안내 문장은 처리하지 못한 사진의 말이 붙어 가장 길다.
        await page.evaluate(() => dispatchEvent(new Event('list-answers')));
        await expect(start).toBeEnabled();
        if (role !== 'inspector')
          await expect(page.locator('.review-start')).toContainText('불합격으로만 마감');
        await expect(region).toBeVisible();
        await expect(start).toBeInViewport({ ratio: 1 });
        expect(await start.boundingBox()).toEqual(running);
      });

/** 실시간 검사를 시작해 재검이 생긴 화면을 연다. `notes`면 이 화면에 함께 나올 수 있는 안내를 모두 켠다. */
async function openWatch(page: Page, role: 'admin' | 'manager', notes: boolean) {
  await openFaultApp(page, `/p/recent-screw/operate/inspect?fake=fast&role=${role}`);
  await page.getByRole('link', { name: '검사', exact: true }).first().waitFor();
  await page.evaluate(async (every) => {
    const { api, change } = window.runFaults;
    const run = await api.site!.startWatch('recent-screw', { folder: '2라인 입고' });
    const more = {
      appliedRegion: { revision: 3, masked: true, whole: false },
      secondChecks: { pending: 2, agreed: 1, disagreed: 1, unmatched: 0 },
      heldRejectReviewCount: 4,
      unconfirmedPassCount: 1,
      duplicateFrames: { skipped: 3, consecutive: 1, recentNames: ['CAM_1.jpg', 'CAM_2.jpg'] },
      replacedPhotos: {
        count: 1,
        recent: [
          {
            name: 'CAM_3.jpg',
            receivedAt: '2026-12-24T01:00:00+00:00',
            replacedAt: '2026-12-24T01:00:03+00:00',
          },
        ],
      },
    };
    const read = <T extends object>(value: T): T => ({
      ...value,
      ...(every ? more : {}),
      ...(document.body.dataset.checked ? { reviewCount: 0, unconfirmedPassCount: 0 } : {}),
    });
    change.getInspection = read;
    // 서버는 일시 정지와 중지에도 읽을 때와 같은 상태 전체로 답한다.
    const { controlWatch } = api.site!;
    api.site!.controlWatch = async (...args) => read(await controlWatch.apply(api.site, args));
    const { cancelInspection } = api;
    api.cancelInspection = async (...args) => read(await cancelInspection.apply(api, args));
    history.pushState({ key: 'watch', idx: 9 }, '', location.pathname + '/' + run.id);
    dispatchEvent(new PopStateEvent('popstate', { state: history.state }));
  }, notes);
  await expect(page.getByRole('button', { name: '확인 시작', exact: true })).toBeEnabled({
    timeout: 20_000,
  });
}

/** 누른 자리에 지금 있는 단추·링크·입력의 이름. 없으면 빈 글이다. */
const controlAt = (page: Page, [x, y]: Point) =>
  page.evaluate(
    ([left, top]) => {
      const at = document
        .elementFromPoint(left, top)
        ?.closest('button, a[href], input, select, textarea, label, summary');
      return at ? (at.getAttribute('aria-label') ?? at.textContent!.trim()) : '';
    },
    [x, y] as const,
  );
/** 판정을 기록하거나 되돌리는 단추, 검사의 기록을 바꾸는 단추 */
const RECORDS = /확정|합격|마감|되돌|처리 완료|이견|삭제|보관|복사/;

for (const role of ['admin', 'manager'] as const)
  for (const viewport of WINDOWS)
    for (const open of [false, true])
      for (const notes of [false, true])
        test(`실시간 검사를 멈추고 중지해도 ‘확인 시작’은 첫 화면의 같은 자리에 있다: ${role}, ${dockSize(viewport, open).width}, 도우미 칸 ${open ? '열림' : '닫힘'}, 안내 ${notes ? '모두' : '없음'}`, async ({
          page,
        }) => {
          await page.setViewportSize(dockSize(viewport, open));
          await setAssistant(page, open);
          await openWatch(page, role, notes);
          const title = page.getByRole('heading', { level: 1 });
          const start = page.getByRole('button', { name: '확인 시작', exact: true });
          const panel = page.locator('.watch-panel');
          await expect(
            page.getByText('화면을 닫아도 서버가 폴더를 계속 지켜봅니다.'),
          ).toBeVisible();
          if (notes) {
            await expect(page.getByRole('note').filter({ hasText: '검사 영역' })).toBeVisible();
            await expect(page.getByText('두 사람 확인 대기 사진')).toBeVisible();
            await expect(page.locator('.replaced-photos')).toBeVisible();
            await expect(page.locator('.skipped-frames')).toBeVisible();
            await expect(page.locator('.held-note')).toHaveCount(1);
          }
          await expect(start).toBeInViewport({ ratio: 1 });
          const watching = (await start.boundingBox())!;
          expect((await panel.boundingBox())!.y).toBeGreaterThan(watching.y + watching.height);
          /** 스크롤하지 않은 첫 화면에서 진짜 포인터로 누르고 그 자리를 돌려준다. */
          const press = async (scope: Locator, name: string): Promise<Point> => {
            const button = scope.getByRole('button', { name, exact: true });
            await expect(button).toBeInViewport({ ratio: 1 });
            const box = (await button.boundingBox())!;
            const at: Point = [box.x + box.width / 2, box.y + box.height / 2];
            await page.mouse.move(...at);
            await page.mouse.down();
            await page.mouse.up();
            return at;
          };

          const paused = await press(panel, '일시 정지');
          await expect(title).toHaveText('실시간 검사를 일시 정지했습니다');
          await expect(panel.getByRole('button', { name: '다시 시작' })).toBeEnabled();
          await expect(start).toBeInViewport({ ratio: 1 });
          expect(await start.boundingBox()).toEqual(watching);
          // 같은 카드의 같은 자리다. 판정에는 손대지 않는다.
          expect(await controlAt(page, paused)).toBe('다시 시작');

          const stopped = await press(panel, '감시 중지');
          const dialog = page.getByRole('alertdialog');
          await expect(dialog).toBeVisible();
          const confirmed = await press(dialog, '중지');
          await expect(title).toHaveText('검사를 중지했고 확인할 사진이 남아 있습니다');
          await expect(panel).toHaveCount(0);
          await expect(dialog).toHaveCount(0);
          await expect(start).toBeEnabled();
          await expect(
            page.getByRole('note').filter({ hasText: '마지막으로 폴더를' }),
          ).toBeVisible();
          await expect(start).toBeInViewport({ ratio: 1 });
          expect(await start.boundingBox()).toEqual(watching);
          const under = {
            '일시 정지': await controlAt(page, paused),
            '감시 중지': await controlAt(page, stopped),
            '창의 중지': await controlAt(page, confirmed),
          };
          for (const [pressed, name] of Object.entries(under))
            expect(name, pressed).not.toMatch(RECORDS);
          test.info().annotations.push({ type: '누른 자리', description: JSON.stringify(under) });
        });

test('다른 사람이 마지막 재검을 확정해도 ‘일시 정지’가 ‘확인 시작’의 자리로 올라오지 않는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await setAssistant(page, false);
  await openWatch(page, 'admin', false);
  const start = page.getByRole('button', { name: '확인 시작', exact: true });
  const panel = page.locator('.watch-panel');
  await panel.getByRole('button', { name: '일시 정지' }).click();
  await expect(panel.getByRole('button', { name: '다시 시작' })).toBeEnabled();
  const aimed = (await start.boundingBox())!;
  const place = await panel.boundingBox();
  await page.evaluate(() => {
    document.body.dataset.checked = 'yes';
  });
  await expect(start).toHaveCount(0);
  expect(await panel.boundingBox()).toEqual(place);
  expect(await controlAt(page, [aimed.x + 4, aimed.y + aimed.height / 2])).toBe('');
});

for (const role of ['admin', 'manager'] as const)
  for (const viewport of WINDOWS)
    for (const open of [false, true])
      test(`비운영 검사를 도중에 중지해도 ‘확인 시작’은 첫 화면의 같은 자리에 있다: ${role}, ${dockSize(viewport, open).width}, 도우미 칸 ${open ? '열림' : '닫힘'}`, async ({
        page,
      }) => {
        await page.setViewportSize(dockSize(viewport, open));
        await setAssistant(page, open);
        await openEnding(page, role);
        await page.evaluate(() => {
          window.runFaults.change = {
            getInspection: (run: { total: number }) => ({
              ...run,
              state: document.body.dataset.ended ? 'aborted' : 'running',
              processed: run.total - 6,
              trial: true,
              appliedRegion: { revision: 3, masked: true, whole: false },
              secondChecks: { pending: 2, agreed: 1, disagreed: 1, unmatched: 0 },
              unconfirmedPassCount: 1,
            }),
          };
        });
        const start = page.getByRole('button', { name: '확인 시작', exact: true });
        const again = page.getByRole('button', { name: '새 검사 준비' });
        await expect(page.getByText('비운영 검사 · 현장 판정 아님').first()).toBeVisible();
        await expect(start).toBeEnabled();
        await expect(start).toBeInViewport({ ratio: 1 });
        const running = (await start.boundingBox())!;
        await page.evaluate(() => {
          document.body.dataset.ended = 'yes';
        });
        await expect(page.getByRole('heading', { level: 1 })).toHaveText(
          '검사를 중지했고 확인할 사진이 남아 있습니다',
        );
        await expect(start).toBeEnabled();
        await expect(start).toBeInViewport({ ratio: 1 });
        expect(await start.boundingBox()).toEqual(running);
        await expect(page.getByText('처리하지 못한 사진 6장').first()).toBeVisible();
        expect((await again.boundingBox())!.y).toBeGreaterThan(running.y + running.height);
      });

/**
 * 확인을 바로 여는 단추가 있는 두 화면. 첫 화면은 맡을 사진을 나누지 않는 설치의 재검 목록이다.
 * 사진을 나누는 설치의 단추는 이미 정한 사진 한 장을 연다.
 */
const ENTRIES = {
  '첫 화면': ['admin', ',gpu-off'],
  '검사자의 운영 현황': ['inspector', ''],
} as const;

/**
 * 진행 중에 본 검사를 떠난다. 그사이 검사가 끝난다. ‘재검 N장 · 확인 시작’으로 돌아오면 앞서 읽어 둔 진행 중인 검사와
 * 끝나기 전의 목록이 아직 남아 있다.
 */
async function leaveEnding(page: Page, from: keyof typeof ENTRIES) {
  const [role, scene] = ENTRIES[from];
  const ids = await openEnding(page, role, scene);
  await expect(page.getByRole('button', { name: '확인 시작', exact: true })).toBeEnabled();
  const path = await page.evaluate(() => location.pathname);
  if (from !== '첫 화면') await page.getByRole('link', { name: '현황', exact: true }).click();
  else {
    await page.evaluate(() => {
      delete window.runFaults.api.projectAccess;
    });
    await page.locator('header a[href="/"]').first().click();
  }
  const open = page.getByRole('button', { name: /재검 \d+장 확인 시작$/ });
  await expect(open).toBeVisible();
  return {
    first: new RegExp(`No\\. ${ids[0]}(?!\\d)`),
    enter: async () => {
      await open.click();
      await expect(page).toHaveURL(new RegExp(path + '$'));
    },
  };
}

for (const from of ['첫 화면', '검사자의 운영 현황'] as const) {
  test(`바로 여는 확인은 끝난 뒤의 목록을 읽고 나서 첫 재검에서 열린다: ${from}`, async ({
    page,
  }) => {
    const { first, enter } = await leaveEnding(page, from);
    await page.evaluate(() => {
      const { change } = window.runFaults;
      const answered = new Promise((resolve) =>
        addEventListener('list-answers', resolve, { once: true }),
      );
      delete change.getInspection;
      change.listInspectionRows = async (rows: object) => {
        await answered;
        return rows;
      };
    });
    await enter();
    await expect(page.getByText(WAITING)).toBeVisible();
    await page.waitForTimeout(1_500);
    await expect(page.locator('.review')).toHaveCount(0);
    await expect(page.getByRole('button', { name: '확인 시작', exact: true })).toBeDisabled();
    await page.evaluate(() => dispatchEvent(new Event('list-answers')));
    await expect(heading(page)).toContainText(first);
  });

  test(`바로 여는 확인은 목록을 읽지 못하면 열리지 않고, 다시 읽으면 첫 재검에서 열린다: ${from}`, async ({
    page,
  }) => {
    const { first, enter } = await leaveEnding(page, from);
    await page.evaluate((refused) => {
      window.runFaults.change = {};
      window.runFaults.refuse = { listInspectionRows: refused };
    }, UNREACHABLE);
    await enter();
    const error = page.getByRole('alert').filter({ hasText: UNREACHABLE.message });
    await expect(error).toBeVisible();
    await page.waitForTimeout(1_000);
    await expect(page.locator('.review')).toHaveCount(0);
    await setRefused(page, {});
    await error.getByRole('button', { name: '다시 시도' }).click();
    await expect(heading(page)).toContainText(first);
  });

  test(`검사를 읽지 못해 예전 목록에서 열린 확인도 보이는 사진만 확정한다: ${from}`, async ({
    page,
  }) => {
    const { enter } = await leaveEnding(page, from);
    await page.evaluate((refused) => {
      const { change } = window.runFaults;
      const answered = new Promise((resolve) =>
        addEventListener('list-answers', resolve, { once: true }),
      );
      delete change.getInspection;
      change.listInspectionRows = async (rows: object) => {
        await answered;
        return rows;
      };
      change.decideInspection = (answer: object, ...args: unknown[]) => {
        document.body.dataset.decided = (document.body.dataset.decided ?? '') + `[${args[2]}]`;
        return answer;
      };
      window.runFaults.refuse = { getInspection: refused };
    }, UNREACHABLE);
    await enter();
    await expect(page.getByRole('alert').filter({ hasText: KEPT })).toBeVisible();
    const reject = page.getByRole('button', { name: '불합격으로 확정', exact: true });
    const shown = async () => /No\. (\d+)/.exec(await heading(page).innerText())![1]!;
    await expect(reject).toBeDisabled();
    await setRefused(page, {});
    await page.locator('.run-read-notice button').click();
    await expect(reject).toBeEnabled();
    const first = await shown();
    await reject.click();
    await expect(page.locator('body')).toHaveAttribute('data-decided', `[${first}]`);
    await expect(heading(page)).not.toContainText(new RegExp(`No\\. ${first}(?!\\d)`));
    // 그사이 새 목록이 와도 보던 사진에 머물고, 확정은 보이는 사진에 남는다.
    const second = await shown();
    await page.evaluate(() => dispatchEvent(new Event('list-answers')));
    await page.waitForTimeout(1_000);
    expect(await shown()).toBe(second);
    await expect(reject).toBeEnabled();
    await reject.click();
    await expect(page.locator('body')).toHaveAttribute('data-decided', `[${first}][${second}]`);
  });
}

for (const role of ['admin', 'inspector', 'viewer'] as const)
  test(`검사한 사진 목록은 작은 사진과 재검 이유를 보이고 표본 확인 사진의 이유는 감춘다: ${role}`, async ({
    page,
  }) => {
    const hideReason = () =>
      page.evaluate(() => {
        // 5번을 표본 확인 사진으로 받는다.
        window.runFaults.change.listInspectionRows = (rows: { items: { id: number }[] }) => ({
          ...rows,
          items: rows.items.map((row) =>
            row.id === 5 ? { ...row, fieldAssignment: { stream: 'audit', percent: 5 } } : row,
          ),
        });
      });
    if (role === 'admin') {
      await openFaultApp(page, '/p/recent-screw/operate/inspect?fake=fast');
      await hideReason();
      await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
      await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    } else {
      await openRunList(page, role);
      await hideReason();
      await page.getByRole('link', { name: /열기/ }).click();
    }
    const row = (id: number) => page.locator(`tr[data-inspection-row="${id}"]`);
    const reason = '모델의 확신도가 판정 기준에 못 미쳐 사람이 판정합니다.';
    await expect(row(10)).toContainText(reason, { timeout: 20_000 });
    await expect(row(10).locator('img.run-thumb')).toBeVisible();
    await expect(row(13).getByRole('img')).toHaveAccessibleName(/./);
    await expect(row(5)).toBeVisible();
    await expect(row(5)).not.toContainText('모델의 확신도');
    await expect(row(5).locator('img.run-thumb')).toBeVisible();
  });

for (const role of ['manager', 'inspector', 'viewer']) {
  test(`읽을 수 없는 검사도 번호를 표시한다 · ${role}`, async ({ page }) => {
    await page.goto(`/p/recent-screw/operate/inspect?fake=fast&role=${role}&record=unreadable-run`);
    await expect(page.getByText(/지금 읽을 수 없는 검사 · 번호 abcdef/)).toBeVisible();
  });
}

for (const role of ['manager', 'inspector'] as const)
  test(`재검을 마친 뒤 첫 미확인 불합격부터 끝까지 확인한다 (${role})`, async ({ page }) => {
    await openWithLateRejects(page, role, 1);
    await page.getByRole('button', { name: '확인 시작', exact: true }).first().click();
    const reject = page.getByRole('button', { name: '불합격으로 확정', exact: true });
    await expect(page.locator('.review-remaining')).toHaveText('남은 사진 1장');
    await reject.click();
    const done = page.locator('.review-done');
    const link = done.getByRole('link', { name: '불합격 사진 확인' });
    await expect(done).toContainText('모델이 불합격으로 본 사진 5장은 사람이 확인하지 않았습니다.');
    await expect(done).toHaveClass(/waiting/);
    await link.click();
    // 첫 불합격을 확정하면 목록으로 돌아가지 않고 다음 불합격이 열린다.
    for (const [i, id] of [7, 14, 21, 28, 35].entries()) {
      await expect(heading(page)).toContainText(`No. ${id}`);
      await expect(page.locator('.review-remaining')).toHaveText(`남은 사진 ${5 - i}장`);
      await expect(done).toHaveCount(0);
      await reject.click();
    }
    await expect(done).toContainText('5장 확인을 마쳤습니다(합격 0 · 불합격 5)');
    await expect(page.locator('.review-remaining')).toHaveText('남은 사진 없음');
    await expect(link).toHaveCount(0);
    await expect(done).not.toHaveClass(/waiting/);
    await expect(done).not.toContainText('사람이 확인하지 않았습니다');
  });

test('보기 전용은 재검 사진만 골라 가린 곳 때문에 재검한 이유를 본다', async ({ page }) => {
  await openRunList(page, 'viewer');
  await page.evaluate(() => {
    window.runFaults.change = {
      listInspectionRows: (rows: { items: { verdict?: string }[] }) => ({
        ...rows,
        items: rows.items.map((row, index) =>
          row.verdict === 'REVIEW'
            ? {
                ...row,
                reason:
                  index === rows.items.findIndex((r) => r.verdict === 'REVIEW')
                    ? 'too_large'
                    : 'inspection_region_hidden',
              }
            : row,
        ),
      }),
    };
  });
  await page.getByRole('link', { name: /열기/ }).click();
  await page.getByRole('radio', { name: /^재검 / }).check();
  const rows = page.locator('.inspector-results tbody tr');
  // 여러 사진에 같은 사유는 표 위에 한 번 있고, 사유가 다른 사진은 자기 행에 적는다
  const shared = page.getByText(
    /^확인 대기 사진의 사유: .*가린 곳의 불량은 모델이 볼 수 없습니다\./,
  );
  await expect(shared).toHaveCount(1);
  await expect(shared).toBeInViewport();
  await expect(rows.first()).toContainText('사진이 너무 커서 판정하지 못했습니다.');
  await expect(rows.filter({ hasText: '가린 곳의 불량은' })).toHaveCount(0);
  await expect(rows.filter({ hasNotText: '재검' })).toHaveCount(0);
  await rows.nth(1).getByRole('button').click();
  await expect(page.locator('.review-side')).toContainText(
    '가린 곳의 불량은 모델이 볼 수 없습니다.',
  );
  await expect(page.getByRole('button', { name: '합격', exact: true })).toHaveCount(0);
});
