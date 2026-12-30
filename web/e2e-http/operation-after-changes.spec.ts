import { expect, test, type Page } from '@playwright/test';
import type { OperationTrends } from '../src/api/generated';
import { partImage } from './images';
import { OPENED } from './opened';
import { api, call, fixture, openPhotos, trainFast, until, upload } from './site-helpers';

/**
 * 진짜 백엔드의 운영 현황과 운영 추이가 무엇을 센 수인지 말하는 세 경우: 판정을 마친 검사를 삭제한 뒤, 두 사람 확인을
 * 켠 뒤, 다른 모델을 운영 모델로 지정한 뒤. 화면의 수는 서버의 답과 견준다. 사진은 시험이 만든 합성 PNG다.
 */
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

interface Inspected {
  id: string;
  first: string;
  run: string;
  policyRevision: string;
  review: { id: number; decisionRevision: number }[];
}

const designateTrained = async (id: string) => {
  const model = await trainFast(id);
  await api(`/projects/${id}/models/${model}/active`, { reason: '운영 수의 범위 시험' }, 'PUT');
  return model;
};
const countsOf = (id: string) => api<OperationTrends>(`/projects/${id}/operation-trends?days=7`);

/** 양품 여섯 장을 검사한 프로젝트. 그 여섯 장을 모델이 모두 합격으로 보았으나 보류되어 사람에게 왔는지는 답에 있다. */
async function inspected(seed: number): Promise<Inspected> {
  const { id } = await api<{ id: string }>('/projects', {
    name: '운영 수의 범위',
    task: 'classification',
    normalLabel: '양품',
  });
  await upload(
    id,
    Array.from({ length: 48 }, (_, i) => ({
      name: i + '.png',
      path: (i < 24 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(seed + i, i >= 24),
    })),
  );
  const first = await designateTrained(id);
  const form = new FormData();
  for (let i = 0; i < 6; i++)
    form.append(
      'files',
      new Blob([new Uint8Array(partImage(seed + 100 + i, false))]),
      `part-${i}.png`,
    );
  const sent = await call<{ id: string }>(`/projects/${id}/models/${first}/inspections/upload`, {
    method: 'POST',
    body: form,
  });
  expect(sent.status).toBe(202);
  const run = `/projects/${id}/inspections/${sent.body.id}`;
  const { policyRevision } = await until(
    '운영 검사',
    () => api<{ state: string; policyRevision: string }>(run),
    (r) => /^(completed|needs_review)$/.test(r.state),
  );
  const { items: review } = await api<{ items: Inspected['review'] }>(
    run + '/photos?current=true&verdict=REVIEW',
  );
  return { id, first, run, policyRevision, review };
}

// 앞선 합격이 현장 근거에서 빠지는 것을 보려면 저장 평가로 열린 기준이 있어야 한다: 자동 합격을 연 서버에서 돈다.
test(
  '삭제·두 사람 확인·모델 지정 뒤에도 운영 현황과 운영 추이가 무엇을 센 수인지 말한다',
  { tag: OPENED },
  async ({ page }) => {
    test.setTimeout(900_000);
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    // 짧게 학습한 모델은 양품을 모두 불량으로 보기도 한다. 보류된 합격이 있어야 하는 시험이므로 그때는 다른 사진으로
    // 새 프로젝트에서 다시 시작한다. 화면의 기대는 어느 경우에도 같다.
    let start = await inspected(4100);
    for (let n = 1; n < 6 && (await countsOf(start.id)).hold!.held < 6; n++)
      start = await inspected(4100 + n * 1000);
    const { id, first, run, policyRevision, review } = start;
    const counts = () => countsOf(id);
    expect(review).toHaveLength(6);
    // 사람이 모두 확정한다: 한 장은 불합격, 나머지는 한 사람의 합격
    await openPhotos(
      run,
      review.map((photo) => photo.id),
    );
    for (const [i, photo] of review.entries())
      await api(`${run}/photos/${photo.id}/decision`, {
        decision: i === 0 ? 'NG' : 'OK',
        revision: photo.decisionRevision,
        policyRevision,
      });
    const before = await counts();
    expect(before.totals).toMatchObject({ total: 6, passed: 5, failed: 1, pending: 0 });
    expect(before.deletedPhotos).toBe(0);
    const held = before.hold!.held;
    expect([held > 0, before.hold!.confirmedFail]).toEqual([true, 1]);

    const overview = `/p/${id}/operate`;
    const trends = `/p/${id}/operate/trends?days=7`;
    const card = page.getByRole('region', { name: '운영 추이' });

    await test.step('검사를 삭제한 뒤: 그 사진이 수에 들어 있다고 말한다', async () => {
      await api(run + '/archive', {});
      expect((await call(run, { method: 'DELETE' })).status).toBe(200);
      const after = await counts();
      expect(after.totals).toEqual(before.totals);
      expect(after.deletedPhotos).toBe(6);
      await atBothSizes(page, overview, async () => {
        await expect(card).toContainText('삭제한 검사 6장 포함');
      });
      await atBothSizes(page, trends, async () => {
        await page.getByText('세는 방법', { exact: true }).click();
        await expect(page.getByText('삭제한 검사의 결정 기록은 포함합니다.')).toBeVisible();
      });
      // 대조할 확정이 있는 기간에는 자동 합격 기준으로 가는 길이 있다
      await page.getByRole('link', { name: '자동 합격 기준 보기' }).click();
      const criterion = page.getByRole('heading', { name: '자동 합격 기준', exact: true });
      await expect(criterion).toBeFocused();
      await expect(criterion).toBeInViewport();
    });

    await test.step('두 사람 확인을 켠 뒤: 기다리는 합격을 세고, 운영 현황은 원인을 말한다', async () => {
      // 뒤에 다른 사진에서 불량을 확인했다. 앞선 합격이 기다리는 동안 현장 근거로 세지 못한다.
      await fixture('open_gate_fixture', id, first, '--catches', '1');
      await fixture('second_check_fixture', id, '100');
      const after = await counts();
      expect(after.totals).toMatchObject({ passed: 0, pending: 5 });
      expect([after.deletedPending, after.openDeletedReviews]).toEqual([5, 5]);
      const waiting = page.getByText('확인 대기 중 5장은 삭제한 검사의 기록입니다.');
      await atBothSizes(page, overview, async () => {
        await expect(card.getByText('확인 대기 중 5장은 삭제한 검사의 기록입니다.')).toBeVisible();
        await expect(
          page.getByText(
            '삭제한 검사에 두 번째 확인을 받을 수 없는 합격이 5장 있어 현장 근거를 모두 반영할 수 없습니다.',
          ),
        ).toBeVisible();
      });
      await atBothSizes(page, trends, async () => {
        await expect(waiting.first()).toBeVisible();
      });
    });

    await test.step('다른 모델을 지정한 뒤: 어느 모델의 수인지, 이전 모델이 놓쳤을 불량이 몇 장인지 말한다', async () => {
      const second = await designateTrained(id);
      expect(second).not.toBe(first);
      const { hold } = await counts();
      expect(hold).toMatchObject({ modelId: second, held: 0, confirmedFail: 0 });
      expect(hold!.earlier).toEqual({ models: 1, held, confirmedFail: 1 });
      const earlier = `이전 운영 모델의 보류 기간 대조: 합격으로 판단한 사진 ${held}장 중 1장을 사람이 불합격으로 확정했습니다.`;
      const excluded = '이전 운영 모델의 기록은 이 수에 포함하지 않습니다.';
      await atBothSizes(page, trends, async () => {
        await expect(page.getByText(earlier)).toBeVisible();
        await expect(
          page.getByText(
            /자동 합격을 보류한 상태에서 현재 운영 모델\(.+ 지정\)이 합격으로 판단한 사진이 없습니다\./,
          ),
        ).toContainText(excluded);
      });
      await atBothSizes(page, overview, async () => {
        await expect(card).toContainText(earlier);
        await expect(
          page
            .getByText(/현재 운영 모델\(.+ 지정\)에 대해 현장에서 확인한 불량 부품이 아직/)
            .first(),
        ).toContainText(excluded);
      });
    });
    expect(errors).toEqual([]);
  },
);
