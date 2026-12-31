import { expect, test, type Page } from '@playwright/test';

test.use({ viewport: { width: 1366, height: 768 } });

async function sample(page: Page) {
  await page.goto('/?fake=fast');
  await page.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
}

async function segmentation(page: Page) {
  await page.goto('/?fake=fast');
  await page.getByRole('radio', { name: /^불량 영역 분할/ }).check({ force: true });
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await page.getByRole('button', { name: '폴더 선택' }).click();
  const mask = page.getByRole('application', { name: /마스크 편집 영역/ });
  await expect(mask).toHaveAttribute('aria-busy', 'false', { timeout: 15_000 });
  return mask;
}

test('A4 다른 탭에서 한 획을 취소해도 먼저 닫힌 탭의 복구본이 남는다', async ({
  page,
  context,
}) => {
  const first = await context.newPage();
  const a = await segmentation(first);
  const b = await segmentation(page);
  expect(first.url()).toBe(page.url());
  await a.focus();
  await first.keyboard.press('1');
  await first.keyboard.press('b');
  await a.click();
  await expect(first.getByText('저장 전 1획')).toBeVisible();
  await first.waitForTimeout(500);
  // The same sample opens on the same photo. Verify that recovery already works before undo.
  const probe = await context.newPage();
  await segmentation(probe);
  await expect(probe.getByRole('button', { name: '획 복원' })).toBeVisible();
  await probe.close();
  await first.close();
  await b.focus();
  await page.keyboard.press('1');
  await page.keyboard.press('b');
  await b.click({ position: { x: 120, y: 120 } });
  await expect(page.getByText('저장 전 1획')).toBeVisible();
  await page.keyboard.press('Control+z');
  await expect(page.getByText('저장 전 1획')).toHaveCount(0);
  const reopened = await context.newPage();
  await segmentation(reopened);
  await expect(reopened.getByRole('button', { name: '획 복원' })).toBeVisible();
});

test('A5 회전 박스의 머리 방향은 각도 입력을 마친 뒤에도 유지된다', async ({ page }) => {
  await page.goto('/p/recent-bracket/data?fake=fast');
  await page.getByRole('radio', { name: '회전 박스' }).check({ force: true });
  const stage = page.getByRole('group', { name: /마우스로 드래그/ });
  const b = (await stage.boundingBox())!;
  await page.mouse.move(b.x + b.width * 0.25, b.y + b.height * 0.4);
  await page.mouse.down();
  await page.mouse.move(b.x + b.width * 0.6, b.y + b.height * 0.5, { steps: 6 });
  await page.mouse.up();
  await expect(page.locator('button.box.rotated').first()).toHaveAttribute('data-angle', '0');
  await page.getByRole('checkbox', { name: '방향 있음' }).click();
  await page.getByRole('button', { name: /머리 방향 정하기/ }).click();
  await expect(page.locator('.head-arrow.fwd')).toBeVisible();
  const angle = page.getByLabel('각도 (도)');
  await angle.fill('180');
  await angle.press('Enter');
  await expect(page.locator('.head-arrow.back')).toBeVisible();
  await expect(angle).toHaveValue('0');
  await angle.press('Tab');
  await expect(page.locator('.head-arrow.back')).toBeVisible();
});

test('A6 늦은 CSV 미리보기는 새로 고른 파일의 적용 단추를 열지 않는다', async ({ page }) => {
  await page.addInitScript(() => {
    const read = File.prototype.text;
    File.prototype.text = async function () {
      if (this.name === 'first.csv') {
        await new Promise<void>((resolve) => {
          window.addEventListener('finish-preview', () => resolve(), { once: true });
          document.documentElement.dataset.reading = 'first';
        });
      }
      return read.call(this);
    };
  });
  await sample(page);
  await page.locator('#main').getByRole('button', { name: '도구', exact: true }).click();
  await page.getByRole('menuitem', { name: '촬영 정보 불러오기(CSV)' }).click();
  const drawer = page.getByRole('dialog');
  const input = drawer.locator('input[type="file"]');
  const choose = (name: string, line: string) =>
    input.setInputFiles({ name, mimeType: 'text/csv', buffer: Buffer.from('파일,태그\n' + line) });
  await choose('first.csv', 'IMG_001.jpg,처음');
  await drawer.getByRole('button', { name: '미리 보기' }).click();
  await page.waitForSelector('html[data-reading="first"]');
  if (await input.isEnabled()) await choose('second.csv', 'IMG_002.jpg,다음\nIMG_003.jpg,다음');
  await page.evaluate(() => window.dispatchEvent(new Event('finish-preview')));
  await expect(drawer.getByRole('button', { name: '미리 보기' })).toBeEnabled();
  const mixed =
    (await drawer.innerText()).includes('second.csv') &&
    (await drawer
      .getByRole('button', { name: '1장에 적용' })
      .isEnabled({ timeout: 1000 })
      .catch(() => false));
  expect(mixed).toBe(false);
});

test('A8 모델이 보는 사진을 확인하고 돌아와도 그리던 제외 영역이 남는다', async ({ page }) => {
  await page.goto('/p/recent-screw/settings?fake=fast');
  await page
    .locator('[aria-labelledby="region-card-title"]')
    .getByRole('link', { name: '검사 영역 설정' })
    .click();
  await page.getByRole('button', { name: '제외 영역 ⬠' }).click();
  const stage = page.getByTestId('region-stage');
  await stage.scrollIntoViewIfNeeded();
  const b = (await stage.boundingBox())!;
  for (const [x, y] of [
    [0.3, 0.3],
    [0.6, 0.3],
    [0.4, 0.6],
  ] as const)
    await page.mouse.click(b.x + b.width * x, b.y + b.height * y);
  const points = stage.locator('.rg-handle.point');
  await expect(points).toHaveCount(3);
  const preview = page.getByLabel('모델이 보는 사진');
  if (await preview.isEnabled()) {
    await preview.check();
    await preview.uncheck();
  }
  await expect(points).toHaveCount(3);
});

async function unreviewed(page: Page) {
  await segmentation(page);
  await page.getByRole('button', { name: '사진 찾기', exact: true }).click();
  await page.getByLabel('이름표 상태', { exact: true }).selectOption('unreviewed');
  const status = page.getByRole('region', { name: '자료 정리' }).getByRole('status');
  await expect(status).toHaveText('조건에 맞는 사진 4장 · 전체 14장');
  await expect(page.getByRole('application', { name: /마스크 편집 영역/ })).toHaveAttribute(
    'aria-busy',
    'false',
  );
  return status;
}

test('B1 확인 전 사진 네 장의 진행률은 100%를 넘지 않는다', async ({ page }) => {
  await unreviewed(page);
  const meter = page.locator('.meter').filter({ has: page.locator('i') });
  await expect(meter.first()).toBeAttached();
  const text = await page.getByText(/^확인한 사진 \d+ \/ \d+장$/).innerText();
  expect(text).toBe('확인한 사진 0 / 4장');
});

test('B2 마스크 확인을 마치면 확인 전 검색 결과에서 한 장 빠진다', async ({ page }) => {
  const status = await unreviewed(page);
  await page.waitForTimeout(700);
  const noDefect = page.getByRole('button', { name: '불량 없음으로 저장' });
  await noDefect.click();
  if (await page.locator('.reduced-photo').isVisible()) {
    await page.waitForTimeout(1100);
    await noDefect.click();
  }
  await expect(page.locator('.toasts')).toContainText('불량 없음으로 표시했습니다.');
  await expect(status).toHaveText('조건에 맞는 사진 3장 · 전체 14장');
});

test('B3 같은 사진을 두 줄에 쓴 CSV는 두 장으로 안내하지 않는다', async ({ page }) => {
  await sample(page);
  await page.locator('#main').getByRole('button', { name: '도구', exact: true }).click();
  await page.getByRole('menuitem', { name: '촬영 정보 불러오기(CSV)' }).click();
  const drawer = page.getByRole('dialog');
  await drawer.locator('input[type="file"]').setInputFiles({
    name: 'two.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from('파일,태그\nIMG_001.jpg,첫째\nIMG_001.jpg,둘째'),
  });
  await drawer.getByRole('button', { name: '미리 보기' }).click();
  await expect(drawer).toContainText('2줄 중 2줄이 사진과 맞습니다.');
  await expect(drawer.getByRole('button', { name: '1장에 적용' })).toBeEnabled();
});

test('C5 분류 칸에 넣은 긴 이름의 끝이 잘린 채로 저장되지 않는다', async ({ page }) => {
  await sample(page);
  await page.getByText('+ 이름표 추가', { exact: true }).click();
  const field = page.getByLabel('새 이름표 이름');
  const name = '가장자리 표면 미세 균열 7';
  const over = '균'.repeat(101);
  await field.fill(over);
  await expect(field).toHaveValue(over);
  await expect(page.getByRole('alert').filter({ hasText: '100자' })).toBeVisible();
  await field.fill(name);
  await field.press('Enter');
  await expect(page.locator('.toasts')).toContainText('이름표를 생성했습니다.');
  await expect(page.locator('.toasts')).toContainText(name);
});

test('D1 내보내기 창에서 A를 눌러도 사전 박스는 채택되지 않는다', async ({ page }) => {
  await page.goto('/p/recent-bracket/data?fake=fast');
  await page.getByRole('button', { name: '다음: 학습' }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 30_000 });
  await page.getByRole('button', { name: /사진과 이름표/ }).click();
  await page.locator('.prelabel-panel > summary').click();
  await page.getByRole('button', { name: '초안 정확도 맞추기', exact: true }).click();
  await page
    .getByRole('button', { name: /^사전 박스 만들기 \(잘못된 박스 사진당 평균 3개 이하/ })
    .click();
  await expect(
    page.getByText(/사진 \d+장을 처리했습니다. 사전 박스가 없는 사진도 직접 확인하십시오/),
  ).toBeVisible({ timeout: 20_000 });
  const proposals = page.locator('.box.proposal');
  const saved = page.locator('.boxlist li button[data-key^="bs-"]');
  await expect(proposals).toHaveCount(2);
  const count = await saved.count();
  await page.locator('#main').getByRole('button', { name: '도구', exact: true }).click();
  await page.getByRole('menuitem', { name: /이름표 내보내기/ }).click();
  const close = page.getByRole('dialog').locator('.drawer-head button');
  await expect(close).toBeFocused();
  await page.keyboard.press('a');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.waitForTimeout(700);
  const after = [await proposals.count(), await saved.count()];
  expect(after).toEqual([2, count]);
});

/** 이 브라우저에 남은 복구본의 획 수를 모두 더한 값 */
const recordedStrokes = (page: Page) =>
  page.evaluate(
    () =>
      new Promise<number>((resolve, reject) => {
        const open = indexedDB.open('mv-mask-recovery');
        open.onerror = () => reject(open.error);
        open.onsuccess = () => {
          const all = open.result.transaction('strokes').objectStore('strokes').getAll();
          all.onerror = () => reject(all.error);
          all.onsuccess = () => {
            open.result.close();
            resolve(all.result.reduce((n: number, copy) => n + copy.strokes.length, 0));
          };
        };
      }),
  );

test('A4 두 탭의 복구본을 최신순으로 제안하고 옛 형식도 읽는다', async ({ page, context }) => {
  const other = await context.newPage();
  const a = await segmentation(page);
  const b = await segmentation(other);
  for (const [tab, stage] of [
    [page, a],
    [other, b],
  ] as const) {
    await stage.focus();
    await tab.keyboard.press('1');
    await tab.keyboard.press('b');
    await stage.click();
    if (tab === other) await stage.click({ position: { x: 120, y: 120 } });
    // 복구본은 잠시 뒤에 기록된다. 정해진 시간이 아니라 기록된 획의 수를 기다린다.
    await expect.poll(() => recordedStrokes(page)).toBe(tab === other ? 3 : 1);
  }
  await page.evaluate(async () => {
    const open = indexedDB.open('mv-mask-recovery');
    await new Promise<void>((resolve, reject) => {
      open.onsuccess = () => {
        const tx = open.result.transaction('strokes', 'readwrite');
        const store = tx.objectStore('strokes');
        // 탭의 번호는 무작위라 키의 차례는 실행마다 다르다. 첫 탭의 획 1개를 옛 형식으로 옮겨 적는다.
        const cursor = store.openCursor();
        cursor.onsuccess = () => {
          const found = cursor.result;
          if (!found) return;
          if (found.value.strokes.length !== 1) return found.continue();
          const old = String(found.key).split('/').slice(0, -2).join('/');
          store.put({ ...found.value, at: 1 }, old);
        };
        tx.oncomplete = () => resolve();
        tx.onabort = () => reject(tx.error);
      };
    });
  });
  const probe = await context.newPage();
  await segmentation(probe);
  for (const n of [2, 1, 1]) {
    await expect(probe.getByText(new RegExp('칠한 획 ' + n + '개'))).toBeVisible();
    await probe.getByRole('button', { name: '버리기', exact: true }).click();
  }
  await expect(probe.getByRole('button', { name: '획 복원' })).toHaveCount(0);
});
