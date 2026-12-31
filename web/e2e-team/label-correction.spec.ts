import { expect, test, type Locator, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { png } from '../e2e-http/images';
import { detectionImage } from '../e2e-http/site-helpers';
import { importPhotos, login, secondPerson, send, shot, train } from './two-people';

/**
 * 팀 서버에서 박스와 마스크를 두 사람이 고친다: 담당자가 오판정 사진의 `불량 표시 고치기`를 요청하고,
 * 라벨러가 오늘에서 맡아 편집기에서 표시를 고친 뒤 확정한다. 고친 표시를 저장해도 확정하기 전의 다시 평가는
 * 원래 표시를 쓴다. 분할은 시험 사진으로 이것까지 확인한다. 검출 결과 화면의 오판정은 검증 사진이라 시험 사진만 쓰는
 * 다시 평가에 들어가지 않으므로, 박스에서는 확정하기 전과 뒤의 숫자가 그대로인지 확인한다. 사진은 시험이 만든 합성 PNG이고, 일부는 불량이 보이지 않는 곳에 표시해 모델이 찾지 못하게 한다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');
test.use({ viewport: { width: 1366, height: 900 } });

type Task = 'detection' | 'segmentation';
const NAMES: Record<Task, string> = { detection: '박스', segmentation: '마스크' };
const TITLES: Record<Task, string> = {
  detection: '다른 사람이 편집기에서 고쳐 확정하고, 혼자서는 놓친 불량의 박스를 모두 지울 수 없다',
  segmentation: '다른 사람이 편집기에서 고쳐 확정하고, 그전까지 다시 평가는 원래 표시를 쓴다',
};

/**
 * 앞의 bad장은 찍힘이 보이고, 다음 doubt장은 긁힘이 보이지 않는데 불량으로 표시한다. 나머지는 양품이다.
 * 정한 비율의 분할은 표시 종류별로 사진을 나누므로, 보이지 않는 긁힘 8장 중 2장이 반드시 시험 몫에 들어간다.
 */
const samples = (bad: number, doubt: number, good: number) =>
  Array.from({ length: bad + doubt + good }, (_, i) => ({
    ...detectionImage(i, i < bad),
    name: `plate-${String(i).padStart(2, '0')}.png`,
    marked: i < bad + doubt,
    cls: i < bad ? '찍힘' : '긁힘',
  }));

/** 사진마다 다른 잡음. 표시 종류와 관계가 없어, 모델이 배경을 보고 보이지 않는 긁힘을 짐작하지 못한다. */
const noise = (i: number, x: number, y: number) => {
  let n = Math.imul(i + 1, 73856093) ^ Math.imul(x + 1, 19349663) ^ Math.imul(y + 1, 83492791);
  n = Math.imul(n ^ (n >>> 13), 1274126177);
  return ((n ^ (n >>> 16)) >>> 0) % 29;
};

// 분할은 표시 종류별로 사진을 나눈다. 보이는 찍힘 12장과 보이지 않는 긁힘 4장 중
// 각각 3장과 1장이 시험 몫에 들어간다. 모델은 긁힘 사진에서 양품과 같은 것을 보므로 언제나 놓친다.
const maskSamples = () =>
  Array.from({ length: 28 }, (_, i) => {
    const visible = i < 12;
    const side = visible ? 36 : 5;
    const rect = { x: 12 + ((i * 13) % 32), y: 14 + ((i * 11) % 32), w: side, h: side };
    const buffer = png(96, (x, y) => {
      if (visible && x >= rect.x && x < rect.x + side && y >= rect.y && y < rect.y + side)
        return [240, 40, 20];
      return [20 + noise(i, x, y), 25, 25];
    });
    return {
      name: `plate-${i}.png`,
      buffer,
      rect,
      marked: i < 16,
      cls: visible ? '찍힘' : '긁힘',
    };
  });

async function drag(page: Page, from: { x: number; y: number }, to: { x: number; y: number }) {
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(to.x, to.y, { steps: 6 });
  await page.mouse.up();
}

/** 상자 안의 비율 위치 */
async function at(target: Locator, x: number, y: number) {
  const box = (await target.boundingBox())!;
  return { x: box.x + box.width * x, y: box.y + box.height * y };
}

for (const task of ['detection', 'segmentation'] as const)
  test(`${NAMES[task]} 고치기 요청: ${TITLES[task]}`, async ({ page, browser }) => {
    test.setTimeout(1_200_000);
    page.setDefaultTimeout(60_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    const { context, second, username, userId } = await secondPerson(page, browser);
    second.setDefaultTimeout(60_000);
    second.on('pageerror', (e) => errors.push(e.message));

    try {
      const name = `${NAMES[task]} 고치기 ` + randomBytes(3).toString('hex');
      const created = await send(page, '/projects', 'POST', { name, task });
      expect(created.status).toBe(201);
      const id: string = created.value.id;
      const project = '/projects/' + id;
      expect((await send(page, project + '/labels', 'POST', { name: '긁힘' })).status).toBeLessThan(
        300,
      );
      expect((await send(page, project + '/labels', 'POST', { name: '찍힘' })).status).toBeLessThan(
        300,
      );
      const plates = task === 'segmentation' ? maskSamples() : samples(16, 8, 16);
      await importPhotos(
        page,
        id,
        plates.map(({ name, buffer }) => ({ name, data: buffer })),
      );
      const stored = (await send(page, project + '/photos?limit=100')).value.items as {
        id: string;
        name: string;
        revision: number;
      }[];
      for (const plate of plates) {
        const { id: photo, revision } = stored.find((p) => p.name === plate.name)!;
        const { x, y, w, h } = plate.rect;
        const saved =
          task === 'detection'
            ? await send(page, `${project}/photos/${photo}/annotation`, 'PUT', {
                revision,
                reviewed: true,
                boxes: plate.marked ? [{ id: 'a', cls: plate.cls, x, y, w, h }] : [],
              })
            : await send(page, `${project}/photos/${photo}/mask`, 'PUT', {
                revision,
                reviewed: true,
                base: 'empty',
                strokes: plate.marked
                  ? [
                      {
                        kind: 'rectangle',
                        cls: plate.cls,
                        points: [
                          [x, y],
                          [x + w, y + h],
                        ],
                      },
                    ]
                  : [],
              });
        expect(saved.status, JSON.stringify(saved.value)).toBe(200);
      }
      const given = await send(page, project + '/access/assignment', 'PUT', {
        userId,
        role: 'labeller',
      });
      expect(given.status).toBe(200);
      const model = await train(page, id, {
        advanced: {
          splitRatios: [0.5, 0.25, 0.25],
          ...(task === 'segmentation'
            ? { epochs: 20, inputSize: 256, batchSize: 4, augmentation: 'none', seed: 42 }
            : {
                // 보이는 찍힘은 배우고, 보이지 않는 긁힘은 놓친다. 두 회차로는 아무것도 배우지 못해 서버가 거절한다.
                model: 'yolox_tiny',
                epochs: 60,
                patience: 50,
                inputSize: 320,
                batchSize: 4,
                learningRate: 0.001,
                augmentation: 'none',
                seed: 472,
              }),
        },
      });
      const evaluations = `${project}/models/${model}/evaluations`;
      const reevaluate = async () => {
        const before = ((await send(page, evaluations)).value as unknown[]).length;
        expect((await send(page, evaluations, 'POST')).status).toBeLessThan(300);
        await expect
          .poll(async () => (await send(page, evaluations)).value.length, { timeout: 180_000 })
          .toBe(before + 1);
        const runs = (await send(page, evaluations)).value as {
          id: string;
          evaluatedAt: number;
          labelChanges: { changed: number; openRequests: number; people: unknown[] };
        }[];
        return runs.sort((a, b) => b.evaluatedAt - a.evaluatedAt)[0]!;
      };

      // 검출과 영역 분할 모두 시험 사진으로 평가한다. 화면에 나온 오판정이 그 몫에 속하는지 확인한다.
      const splits = (await send(page, project + '/photos?limit=100')).value.items as {
        id: string;
        name: string;
        split: string;
      }[];
      // 검출은 보이지 않는 긁힘의 사진만 고른다: 양품을 불량으로 본 사진도 같은 자리에 나올 수 있다.
      const unseen = new Set(plates.filter((p) => p.marked && p.cls === '긁힘').map((p) => p.name));
      const picked = splits.filter(
        (p) => p.split === 'test' && (task === 'segmentation' || unseen.has(p.name)),
      );
      const pick = picked.map((p) => `[data-photo="${p.id}"]`).join(',');
      let photo = '';
      await test.step('담당자가 모델이 찾지 못한 불량 사진의 표시 고치기를 요청한다', async () => {
        await page.goto(`/p/${id}/result`);
        await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
        if (task === 'segmentation')
          await page.locator('summary', { hasText: '사진별 판정과 판정 기준' }).click();
        const tile = page
          .locator(task === 'detection' ? '.dm-tile' : '.wrong-group.missed .ph-zoom')
          .and(page.locator(pick))
          .first();
        if (task === 'segmentation') {
          await expect(page.locator('.wrong-group').first()).toBeVisible();
          const groups = await page.locator('.wrong-group-head h3').allTextContents();
          await expect(tile, groups.join(' · ')).toBeVisible();
        }
        await tile.scrollIntoViewIfNeeded();
        photo = (await tile.getAttribute('data-photo'))!;
        await tile.click();
        const viewer = page.locator('.lightbox');
        await viewer.getByRole('button', { name: '이름표 확인 요청', exact: true }).click();
        const dialog = page.getByRole('alertdialog');
        await expect(dialog).toContainText('모델이 찾지 못한 불량');
        await dialog.getByRole('radio', { name: /불량 표시 고치기/ }).check();
        await dialog.getByLabel('요청 사유').fill('표시가 긁힘에서 벗어나 보임');
        await shot(page, `team-${task}-1-ask`);
        await dialog.getByRole('button', { name: '이름표 확인 요청', exact: true }).click();
        await expect(viewer.locator('.label-request')).toContainText('확인 대기');
        await shot(page, `team-${task}-2-open`);
      });
      const saved = async () =>
        ((await send(page, project + '/photos?limit=100')).value.items as Record<string, unknown>[])
          .filter((p) => p.id === photo)
          .map(({ revision, boxes, defectPixels }) => ({ revision, boxes, defectPixels }))[0]!;
      const original = await saved();

      const bar = second.locator('.claim-bar');
      const confirm = bar.getByRole('button', { name: '변경 확정', exact: true });
      await test.step('다른 사람이 오늘에서 맡으면 그 사진의 편집기가 열리고, 고치기 전에는 확정할 수 없다', async () => {
        await second.goto('/');
        const row = second.locator('.queue-row', { hasText: '이름표 확인 요청' });
        await expect(row).toContainText(name);
        await expect(row).toContainText('표시가 긁힘에서 벗어나 보임');
        await shot(second, `team-${task}-3-today`);
        // 사진이 화면에 보이기 전에는 어느 쪽도 결정할 수 없다.
        let show = () => {};
        const shown = new Promise<void>((resolve) => (show = resolve));
        const files = new RegExp(`/photos/${photo}/(preview|original)`);
        await second.route(files, async (route) => {
          await shown;
          await route.continue();
        });
        await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
        await expect(bar).toContainText('불량 표시 고치기');
        await expect(bar).toContainText('모델이 찾지 못한 불량');
        await expect(bar).toContainText('맡은 사진이 화면에 열린 뒤에 결정할 수 있습니다.');
        await expect(confirm).toBeDisabled();
        await expect(bar.getByRole('button', { name: '원래 이름표 유지' })).toBeDisabled();
        show();
        await expect(confirm).toBeEnabled();
        await second.unroute(files);
        await shot(second, `team-${task}-4-editor`);
        await confirm.click();
        await expect(bar.getByRole('alert')).toContainText('사진을 열어 표시를 고쳐 저장한 뒤');
        await shot(second, `team-${task}-5-unchanged`);
        expect(await saved()).toEqual(original);
      });

      await test.step('편집기에서 표시를 고쳐 저장해도 요청은 확인 대기이고, 다시 평가의 이름표는 바뀌지 않는다', async () => {
        if (task === 'detection') {
          const box = second.locator('.stage').getByRole('button', { name: /긁힘 박스/ });
          await box.scrollIntoViewIfNeeded();
          const from = await at(box, 0.5, 0.5);
          await drag(second, from, { x: from.x + 40, y: from.y + 24 });
          await expect(second.locator('.save-line')).toContainText('저장됨');
        } else {
          const stage = second.getByRole('application', { name: /마스크 편집 영역/ });
          await expect(stage).toHaveAttribute('aria-busy', 'false');
          await stage.scrollIntoViewIfNeeded();
          await stage.focus();
          await second.keyboard.press('1');
          await second.keyboard.press('b');
          await drag(second, await at(stage, 0.6, 0.65), await at(stage, 0.75, 0.75));
          await expect(second.getByText(/저장 전 1획/)).toBeVisible();
          // 저장하지 않은 획이 있으면 앞서 저장한 표시로 확정하지 않는다.
          await expect(confirm).toBeDisabled();
          await expect(bar).toContainText('저장하지 않은 표시가 있습니다.');
          await second.keyboard.press('Control+s');
          await expect(second.getByText('저장했습니다.')).toBeVisible();
        }
        await expect.poll(async () => (await saved()).revision).not.toBe(original.revision);
        await expect(bar).toContainText('불량 표시 고치기');
        await expect(bar.getByRole('alert')).toHaveCount(0);
        await expect(confirm).toBeEnabled();
        await shot(second, `team-${task}-6-corrected`);
        const run = await reevaluate();
        expect(run.labelChanges).toMatchObject({ changed: 0, openRequests: 1 });
      });

      await test.step('확정하면 원래 표시와 두 사람을 남기고, 새 평가에 시험 사진의 바뀐 표시가 들어간다', async () => {
        await confirm.click();
        await expect(second.getByRole('heading', { name: '오늘' })).toBeVisible();
        const { items } = (await send(page, project + '/label-requests')).value;
        expect(items).toHaveLength(1);
        expect(items[0]).toMatchObject({
          photoId: photo,
          state: 'confirmed',
          requestedBy: 'admin',
          decidedBy: username,
        });
        const { originalRecord } = (
          await send(page, `${project}/label-requests/${items[0].id as string}`)
        ).value;
        if (task === 'detection')
          expect(originalRecord.boxes[0].x).toBe(
            (original.boxes as { x: number }[] | undefined)?.[0]?.x,
          );
        else expect(originalRecord.defectPixels).toEqual(original.defectPixels);
        const run = await reevaluate();
        expect(run.labelChanges).toMatchObject({
          changed: 1,
          openRequests: 0,
          people: [{ changedBy: 'admin', confirmedBy: username, count: 1 }],
        });
        await page.goto(`/p/${id}/result`);
        await page.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
        const history = page.locator('.record-history');
        await history.locator('summary').first().click();
        await expect(history.locator('tbody tr')).toHaveCount(2);
        await expect(history).toContainText(`admin 요청 · ${username} 확정 1장`);
        await history.scrollIntoViewIfNeeded();
        await shot(page, `team-${task}-7-history`);
      });

      if (task === 'detection')
        await test.step('라벨러 혼자서는 모델이 찾지 못한 불량의 박스를 모두 지워 양품으로 확인할 수 없다', async () => {
          await page.goto(`/p/${id}/result`);
          // 보이지 않는 긁힘 두 장 가운데 몇 장을 놓치는지는 학습한 처리 장치마다 다르다 (R819). 두 장이면 묻지 않은 사진이고,
          // 한 장이면 앞에서 표시를 고친 그 사진이다: 옮긴 표시도 모델은 여전히 찾지 못한다.
          const missed = page.locator('.dm-tile').and(page.locator(pick));
          await expect(missed.first()).toBeVisible();
          const ids = await missed.evaluateAll((tiles) =>
            tiles.map((tile) => tile.getAttribute('data-photo')!),
          );
          const other = ids.find((one) => one !== photo) ?? photo;
          if (other === photo)
            console.log(
              '모델이 보이지 않는 긁힘을 한 장만 놓쳤다. 묻지 않은 두 번째 사진 대신 표시를 고친 사진으로 확인한다.',
            );
          await second.goto(`/p/${id}/data?photo=${other}`);
          const canvas = second.locator('.stage');
          const box = canvas.getByRole('button', { name: /긁힘 박스/ });
          // 키로 지우려면 사진이 열린 뒤 박스를 직접 골라야 한다.
          await expect(box).toBeEnabled();
          await box.click();
          await box.press('Delete');
          await expect(box).toHaveCount(0);
          await expect(second.locator('.save-line')).toContainText('저장됨');
          await second.waitForTimeout(500);
          await second.getByRole('button', { name: /^불량 없음/ }).click();
          await expect(second.locator('.save-line')).toContainText('모델이 찾지 못한 불량');
          await shot(second, 'team-detection-8-refused');
        });
      expect(errors).toEqual([]);
    } finally {
      await context.close();
    }
  });
