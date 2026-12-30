import { expect, test, type Page } from '@playwright/test';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { randomBytes } from 'node:crypto';
import { partImage, writeFolder } from '../e2e-http/images';

/**
 * 두 사람 확인을 켜기 전의 안내: 재검이 되는 합격 가운데 삭제한 검사의 기록이 몇 건이고 확인할 수 없음을 말한다.
 * 켠 뒤와 다른 모델을 지정한 뒤의 운영 화면은 e2e-http/operation-after-changes.spec.ts가 본다. 사진은 합성 PNG다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

async function send(page: Page, path: string, method = 'GET', body?: object) {
  return page.evaluate(
    async ({ path, method, body }) => {
      const csrf = document.cookie.split('; ').find((part) => part.startsWith('__Host-mv-csrf='));
      const response = await fetch('/api/v2' + path, {
        method,
        headers: {
          ...(csrf ? { 'X-CSRF-Token': csrf.split('=')[1]! } : {}),
          ...(body ? { 'Content-Type': 'application/json' } : {}),
        },
        body: body ? JSON.stringify(body) : undefined,
      });
      return { status: response.status, value: await response.json().catch(() => null) };
    },
    { path, method, body },
  );
}

async function upload(page: Page, path: string, files: { name: string; data: string }[]) {
  return page.evaluate(
    async ({ path, files }) => {
      const csrf = document.cookie.split('; ').find((p) => p.startsWith('__Host-mv-csrf='));
      const form = new FormData();
      for (const f of files) {
        const bytes = Uint8Array.from(atob(f.data), (c) => c.charCodeAt(0));
        form.append('files', new Blob([bytes], { type: 'image/png' }), f.name);
      }
      const response = await fetch('/api/v2' + path, {
        method: 'POST',
        headers: { 'X-CSRF-Token': csrf!.split('=')[1]! },
        body: form,
      });
      return { status: response.status, value: await response.json().catch(() => null) };
    },
    { path, files },
  );
}

const SIZES = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
];

/** 두 크기에서 같은 내용을 확인하고 옆으로 넘치지 않는지 본다 */
async function atBothSizes(page: Page, path: string, check: () => Promise<void>) {
  for (const size of SIZES) {
    await page.setViewportSize(size);
    await page.goto(path);
    await check();
    await expect(page.locator('body')).toHaveJSProperty('scrollWidth', size.width);
  }
}

test('두 사람 확인을 켜기 전에 재검이 되는 합격 중 삭제한 검사의 합격은 확인할 수 없다고 말한다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const work = mkdtempSync(join(tmpdir(), 'second-switch-'));
  await page.setViewportSize(SIZES[0]!);
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill('admin');
  await page.getByLabel('비밀번호', { exact: true }).fill(process.env.MV_TEAM_TEST_PASSWORD!);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  try {
    const created = await send(page, '/projects', 'POST', {
      name: '두 사람 확인 전환 ' + randomBytes(3).toString('hex'),
      task: 'classification',
      normalLabel: 'OK',
    });
    expect(created.status).toBe(201);
    const id: string = created.value.id;
    const project = '/projects/' + id;
    await page.goto(`/p/${id}/data`);
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await (await chooser).setFiles(writeFolder(join(work, 'train'), 24, ['OK', 'NG'], false, 4100));
    await expect(page.getByText(/사진 48장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
    const train = async () => {
      const training = await send(page, project + '/training', 'POST', { speed: 'fast' });
      expect(training.status).toBeLessThan(300);
      await expect
        .poll(async () => (await send(page, `${project}/jobs/${training.value.id}`)).value?.state, {
          timeout: 300_000,
          intervals: [2_000],
        })
        .toBe('done');
      const model: string = (await send(page, project)).value.latestModelId;
      const reason = { reason: '두 사람 확인 전환 시험' };
      expect((await send(page, `${project}/models/${model}/active`, 'PUT', reason)).status).toBe(
        200,
      );
      return model;
    };
    const counts = async () => (await send(page, project + '/operation-trends?days=7')).value;
    const first = await train();
    // 모델의 판정은 학습마다 다르다. 모든 사진을 사람에게 보내 그 판정에 기대지 않는다.
    expect((await send(page, project, 'PATCH', { reviewThreshold: 1 })).status).toBe(200);

    // 사람이 모두 확정한 검사: 한 장은 불합격, 나머지는 한 사람의 합격
    const files = Array.from({ length: 6 }, (_, i) => ({
      name: `part-${i}.png`,
      data: partImage(5200 + i, false).toString('base64'),
    }));
    const sent = await upload(page, `${project}/models/${first}/inspections/upload`, files);
    expect(sent.status).toBe(202);
    const run = `${project}/inspections/${sent.value.id}`;
    await expect
      .poll(async () => (await send(page, run)).value?.state, { timeout: 120_000 })
      .toMatch(/^(completed|needs_review)$/);
    const { policyRevision } = (await send(page, run)).value;
    const review = (await send(page, run + '/photos?current=true&verdict=REVIEW')).value.items;
    expect(review).toHaveLength(6);
    // 실제 이 계정으로 사진을 열고 합격을 기록할 수 있는 시점까지 기다린다.
    for (const photo of review)
      expect((await send(page, `${run}/photos/${photo.id}/image`)).status).toBe(200);
    await page.waitForTimeout(500);
    for (const [i, photo] of review.entries())
      expect(
        (
          await send(page, `${run}/photos/${photo.id}/decision`, 'POST', {
            decision: i === 0 ? 'NG' : 'OK',
            revision: photo.decisionRevision,
            policyRevision,
          })
        ).status,
      ).toBe(200);
    const before = await counts();
    expect(before.totals).toMatchObject({ total: 6, passed: 5, failed: 1, pending: 0 });
    expect(before.deletedPhotos).toBe(0);

    expect((await send(page, run + '/archive', 'POST')).status).toBe(200);
    expect((await send(page, run, 'DELETE')).status).toBe(200);
    await atBothSizes(page, `/p/${id}/settings`, async () => {
      await page.locator('#second-check').click();
      await page.getByRole('radio', { name: '모든 합격을 두 사람이 확인' }).check();
      const notice = page.getByTestId('second-raise');
      await expect(notice).toContainText('지금 합격인 판정 5건이 재검이 됩니다.');
      await expect(notice).not.toContainText('이미 재검인 판정');
      await expect(notice).toContainText(
        '이 중 5건 모두 삭제한 검사의 기록이므로 해당 검사에서 확인할 수 없고, 재검으로 남습니다.',
      );
    });
    await page.getByRole('button', { name: '설정 적용' }).click();
    await expect(page.getByText(/두 사람 확인을 켰습니다/)).toBeVisible();
    const after = await counts();
    expect(after.totals).toMatchObject({ total: 6, passed: 0, failed: 1, pending: 5 });
    expect([after.deletedPending, after.openDeletedReviews]).toEqual([5, 5]);
    expect(errors).toEqual([]);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});
