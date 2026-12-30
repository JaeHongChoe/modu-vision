import { expect, test, type Page } from '@playwright/test';
import { confirmKey } from './confirm';
import { openFaultApp, openRunList, readNow } from './fault-app';

/**
 * 한 장씩 확인의 작은 여덟 가지: 불합격 사진을 이어서 확인하기, 조절 칸을 쓴 뒤의 단축키, 한글 입력 상태의 단축키,
 * 목록을 읽기 전의 장수, '방금 확정' 줄의 자리, 재검으로 돌아온 합격의 사유, 검사 영역의 경계.
 */
const heading = (page: Page) => page.locator('.review h2 .mono');
const remaining = (page: Page) => page.locator('.review-remaining');
const closing = (page: Page) => page.locator('.review-done');
const ready = (page: Page) => page.locator('.review[data-confirm-photo]').waitFor();

async function startRun(page: Page, query = '') {
  await openFaultApp(page, '/p/recent-screw/operate/inspect?fake=fast' + query);
  const helper = page.locator('.assistant-toggle[aria-expanded="true"]');
  if (await helper.count()) await helper.click();
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('heading', { level: 1, name: /^(검사를 마쳤|자동 검사 후)/ }).waitFor();
}

/** 목록에서 그 번호의 사진을 연다 */
async function open(page: Page, id: number, filter?: RegExp) {
  if (filter) await page.getByRole('radio', { name: filter }).check({ force: true });
  await page.locator(`tr[data-inspection-row="${id}"] .row-open`).click();
  await expect(heading(page)).toHaveText(`No. ${id}`);
  await ready(page);
}

for (const [name, filter] of [
  ['재검·불합격', undefined],
  ['불합격', /^불합격/],
] as const)
  test(`불합격 사진을 확정하면 다음 불합격이 열리고 끝에서 마침을 말한다 (${name} 목록)`, async ({
    page,
  }) => {
    await startRun(page);
    // 14번은 다른 사람이 맡았고, 재검은 모두 확정한 뒤다.
    await page.evaluate(async () => {
      const { api, change } = window.runFaults;
      const id = location.pathname.split('/').pop()!;
      const run = await api.getInspection('recent-screw', id);
      const { items } = await api.listInspectionRows('recent-screw', id, { verdict: 'REVIEW' });
      for (const row of items.filter((r) => r.decision === null))
        await api.decideInspection('recent-screw', id, row.id, 'NG', {
          revision: row.decisionRevision,
          policyRevision: run.policyRevision,
          closureReason: '시험',
        });
      change.getInspection = (value: object) => ({ ...value, reviewClaims: { 14: 'other' } });
    });
    await readNow(page);
    await open(page, 7, filter);
    for (const [id, left] of [
      [7, 5],
      [21, 4],
      [28, 3],
      [35, 2],
    ] as const) {
      await expect(heading(page)).toHaveText(`No. ${id}`);
      await expect(remaining(page)).toHaveText(`남은 사진 ${left}장`);
      await expect(closing(page)).toHaveCount(0);
      await confirmKey(page, 'f');
    }
    // 합격으로 처리한 사진과 다른 사람이 맡은 사진은 열지 않는다.
    await expect(closing(page)).toContainText('4장 확인을 마쳤습니다(합격 0 · 불합격 4)');
    await expect(closing(page)).toContainText('다른 사람이 맡아 확인하는 불합격 사진 1장');
    await expect(heading(page)).toHaveText('No. 35');
    await expect(remaining(page)).toHaveText('남은 사진 1장');
  });

test('마지막 사진을 확정하면 장수를 말하고, 기다리는 다른 검사의 확인을 바로 연다', async ({
  page,
}) => {
  await startRun(page);
  const other = await page.evaluate(async () => {
    const { api } = window.runFaults;
    const now = location.pathname.split('/').pop()!;
    const waits = await api.startInspection('recent-screw', {
      kind: 'folder',
      folder: '2라인 입고',
    });
    // 앞 검사에서 이어받은 사진이 있으면 끝난 검사도 completed가 아니다.
    while (
      !['completed', 'needs_review'].includes(
        (await api.getInspection('recent-screw', waits.id)).state,
      )
    )
      await new Promise((resolve) => setTimeout(resolve, 100));
    // 이 검사에는 10번만 남긴다.
    const run = await api.getInspection('recent-screw', now);
    const { items } = await api.listInspectionRows('recent-screw', now, { verdict: 'REVIEW' });
    for (const row of items.filter((r) => r.decision === null && r.id !== 10))
      await api.decideInspection('recent-screw', now, row.id, 'NG', {
        revision: row.decisionRevision,
        policyRevision: run.policyRevision,
        closureReason: '시험',
      });
    return waits.id;
  });
  await readNow(page);
  await open(page, 10);
  await expect(closing(page)).toHaveCount(0);
  await confirmKey(page, 'f');
  await expect(closing(page)).toContainText('1장 확인을 마쳤습니다(합격 0 · 불합격 1)');
  // 마침 안내는 확정 단추의 자리에 있고 사진을 가리지 않는다.
  await expect(page.locator('.review-decide .review-done')).toHaveCount(1);
  await expect(page.getByRole('button', { name: '불합격으로 확정', exact: true })).toHaveCount(0);
  await page.waitForTimeout(450);
  await closing(page).getByRole('button', { name: '다음 검사 확인' }).click();
  await expect(page).toHaveURL(new RegExp(`/operate/inspect/${other}$`));
  await ready(page);
  await expect(closing(page)).toHaveCount(0);
});

test('불합격 사진에서 넘어온 사진도 다 그려져 보인 지 0.4초 뒤에만 확정을 받는다', async ({
  page,
}) => {
  await startRun(page);
  await open(page, 7, /^불합격/);
  await page.keyboard.press('f');
  await expect(heading(page)).toHaveText('No. 14');
  await page.evaluate(() => {
    const review = document.querySelector('.review')!;
    if (review.hasAttribute('data-confirm-photo')) return;
    // 아직 받지 않는 동안의 누름
    for (const type of ['keydown', 'keyup'])
      window.dispatchEvent(new KeyboardEvent(type, { key: 'f', code: 'KeyF', cancelable: true }));
  });
  await ready(page);
  await expect(heading(page)).toHaveText('No. 14');
  await expect(page.locator('.review-last')).toContainText('No. 7 · 불합격으로 확정');
});

test('지도의 스위치와 진하기 막대를 쓴 뒤에도 F가 확정하고, 막대의 화살표는 막대의 것이다', async ({
  page,
}) => {
  await startRun(page, '&record=auto-pass-open');
  await open(page, 10);
  const map = page.getByRole('checkbox', { name: '모델이 본 곳 표시' });
  await map.click();
  await expect(map).toBeFocused();
  const strength = page.getByRole('slider', { name: /표시 진하기/ });
  await strength.focus();
  const before = await strength.inputValue();
  await page.keyboard.press('ArrowLeft');
  await expect(strength).not.toHaveValue(before);
  await expect(heading(page)).toHaveText('No. 10');
  await confirmKey(page, 'f');
  await expect(page.locator('.review-last')).toContainText('No. 10 · 불합격으로 확정');
  // 스위치에 초점이 있을 때의 글자: O는 표시를 끄고, 스페이스는 스위치의 것이다.
  await expect(heading(page)).not.toHaveText('No. 10');
  await ready(page);
  if (await map.count()) {
    const now = await heading(page).innerText();
    await map.focus();
    await page.keyboard.press('Space');
    await expect(map).toBeChecked();
    await expect(heading(page)).toHaveText(now);
    await page.keyboard.press('o');
    await expect(map).not.toBeChecked();
    await confirmKey(page, 'f');
    await expect(page.locator('.review-last')).toContainText(`${now} · 불합격으로 확정`);
  }
});

test('한글 입력 상태의 글자 키도 자리로 알아듣는다', async ({ page }) => {
  await startRun(page, '&record=auto-pass-open');
  await open(page, 10);
  const press = (key: string, code: string, isComposing = false) =>
    page.evaluate(
      (init) => {
        const at = document.activeElement ?? document.body;
        for (const type of ['keydown', 'keyup'])
          at.dispatchEvent(new KeyboardEvent(type, { ...init, bubbles: true, cancelable: true }));
      },
      { key, code, isComposing },
    );
  await press('Process', 'KeyF');
  await expect(page.locator('.review-last')).toContainText('No. 10 · 불합격으로 확정');
  await expect(heading(page)).not.toHaveText('No. 10');
  const next = await heading(page).innerText();
  await ready(page);
  await press('ㄹ', 'KeyF');
  await expect(page.locator('.review-last')).toContainText(`${next} · 불합격으로 확정`);
});

test('목록을 읽기 전에는 장수와 순서를 말하지 않고, 읽은 뒤에도 자리가 그대로다', async ({
  page,
}) => {
  // 목록 화면에서 시작한다: 이 검사의 사진 목록은 아직 한 번도 읽지 않았다.
  await openRunList(page, 'inspector');
  await page.evaluate(() => {
    const { change } = window.runFaults;
    const held = new Promise<void>((resolve) => {
      (window as unknown as { release: () => void }).release = resolve;
    });
    // 맡은 사진 한 장(limit 1)은 바로 답하고 목록만 늦게 답한다.
    change.listInspectionRows = (async (value: unknown, ...args: unknown[]) => {
      if ((args[2] as { limit?: number } | undefined)?.limit !== 1) await held;
      return value;
    }) as never;
  });
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  const row = page.locator('.queue-row', { hasText: '재검' }).first();
  await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
  await ready(page);
  const place = () =>
    page.evaluate(() =>
      ['.review-nav', '.review-image', '.decide-btn.fail'].map((selector) => {
        const node = document.querySelector(selector);
        if (!node) return selector;
        const box = node.getBoundingClientRect();
        return [box.x + scrollX, box.y + scrollY, box.width, box.height].map(Math.round).join();
      }),
    );
  const review = page.locator('.review');
  await expect(remaining(page)).toHaveText('');
  await expect(review.getByText('재검, 불합격, 확정한 재검, 합격 순서입니다.')).toBeHidden();
  await expect(review.getByText('바로 연 사진')).toHaveCount(0);
  const before = await place();
  await page.evaluate(() => (window as unknown as { release: () => void }).release());
  await expect(remaining(page)).toHaveText(/^남은 사진 \d+장$/);
  expect(await place()).toEqual(before);
});

for (const height of [668, 620])
  test(`낮은 창(${height}): '방금 확정' 줄의 자리가 처음부터 있어 확정해도 아무것도 움직이지 않는다`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1366, height });
    await startRun(page, '&record=auto-pass-open');
    await open(page, 10);
    const place = () =>
      page.evaluate(() =>
        ['.review-last', '.review-info', '.decide-btn.pass', '.decide-btn.fail'].map((selector) => {
          const box = document.querySelector(selector)!.getBoundingClientRect();
          return [selector, box.y + scrollY, box.height].map(String).join(' ');
        }),
      );
    const before = await place();
    for (let i = 0; i < 3; i++) {
      const no = await heading(page).innerText();
      await confirmKey(page, 'f');
      await expect(heading(page)).not.toHaveText(no);
      expect(await place()).toEqual(before);
      await expect(page.locator('.review-last')).toContainText(`${no} · 불합격으로 확정`);
      expect(await place()).toEqual(before);
      await ready(page);
    }
  });

test('재검으로 돌아온 합격은 기록에 있는 사유를 말하고, 없으면 없다고 한다', async ({ page }) => {
  await startRun(page, '&record=auto-pass-open');
  await page.evaluate(() => {
    const passed = { verdict: 'REVIEW', recordedVerdict: 'OK', decisionRevision: 5 };
    const person = { ...passed, decision: 'REVIEW', reviewer: 'minsu', undoRecords: 'undo' };
    const stop = (message: string) => ({ handoutStop: { code: 'x', message } });
    const rows: Record<number, object> = {
      10: { ...person, ...stop('같은 사진에 합격이 아니라는 사람의 판정이 있습니다.') },
      20: person,
      30: { ...passed, decision: null, ...stop('판정한 뒤 양품 이름표가 바뀌었습니다.') },
    };
    window.runFaults.change.listInspectionRows = ((value: { items: { id: number }[] }) => ({
      ...value,
      items: value.items.map((row) => ({ ...row, ...rows[row.id] })),
    })) as never;
  });
  await readNow(page);
  await page.getByRole('radio', { name: /^재검 / }).check({ force: true });
  await open(page, 10);
  const status = page.locator('.decide-status');
  await expect(status).toContainText(
    '합격 의견을 냈습니다 · 같은 사진에 합격이 아니라는 사람의 판정이 있습니다 · ',
  );
  await page.keyboard.press('Escape');
  await open(page, 20);
  await expect(status).toContainText('합격 의견을 냈습니다 · 재검이 된 사유가 기록에 없습니다');
  await expect(page.locator('.review')).not.toContainText('지금은 재검입니다');
});

test('검사 영역의 경계는 지도와 확대에서도 사진의 같은 자리에 있고 끌 수 있다', async ({
  page,
}) => {
  await startRun(page, '&record=auto-pass-open');
  await page.evaluate(() => {
    const { api } = window.runFaults;
    const view = api.inspectionPhotoView.bind(api);
    api.inspectionPhotoView = async (...args) => {
      const info = await view(...args);
      return (
        info && {
          ...info,
          region: {
            include: [
              {
                kind: 'rect',
                points: [
                  [0.1, 0.2],
                  [0.6, 0.9],
                ],
              },
            ],
            exclude: [
              {
                kind: 'polygon',
                points: [
                  [0.2, 0.3],
                  [0.4, 0.3],
                  [0.3, 0.5],
                ],
              },
            ],
          },
        }
      );
    };
  });
  await open(page, 10);
  const line = page.locator('.review-image .zs-region');
  /** 사진에서 놓인 자리 (사진의 너비와 높이를 1로) */
  const where = () =>
    page.evaluate(() => {
      const photo = document.querySelector('.review-image .zs-photo')!.getBoundingClientRect();
      return ['rect', 'polygon'].map((shape) => {
        const box = document
          .querySelector(`.review-image .zs-region .line ${shape}`)!
          .getBoundingClientRect();
        return [
          (box.left - photo.left) / photo.width,
          (box.top - photo.top) / photo.height,
          (box.right - photo.left) / photo.width,
          (box.bottom - photo.top) / photo.height,
        ].map((n) => Math.round(n * 100) / 100);
      });
    });
  const drawn = [
    [0.1, 0.2, 0.6, 0.9],
    [0.2, 0.3, 0.4, 0.5],
  ];
  expect(await where()).toEqual(drawn);
  // 찾은 영역의 표시와 모양이 다르다: 이어진 선이 아니다
  for (const kind of ['include', 'exclude'])
    await expect(line.locator(`[data-region="${kind}"] .line`)).not.toHaveCSS(
      'stroke-dasharray',
      'none',
    );
  await page.getByRole('checkbox', { name: '모델이 본 곳 표시' }).check();
  await expect(page.locator('.review-image img.explanation-layer')).toBeVisible();
  expect(await where()).toEqual(drawn);
  await page.getByRole('button', { name: '확대', exact: true }).click();
  await page.getByRole('button', { name: '확대', exact: true }).click();
  await expect.poll(where).toEqual(drawn);
  const legend = page.locator('.region-legend');
  await expect(legend).toHaveCount(1);
  await expect(legend).toHaveText('검사 영역의 경계 (점선은 제외 영역)');
  // 확인란, 선의 본보기, 이름이 한 줄에 있다
  expect((await legend.boundingBox())!.height).toBeLessThan(30);
  await legend.getByRole('checkbox').uncheck();
  await expect(line).toHaveCount(0);
});

test('검사 영역이 없으면 경계도 범례도 없다', async ({ page }) => {
  await startRun(page, '&record=auto-pass-open');
  await open(page, 10);
  await expect(page.locator('.zs-region')).toHaveCount(0);
});
