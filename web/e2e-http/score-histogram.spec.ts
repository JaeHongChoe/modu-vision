import { expect, test } from '@playwright/test';
import type { EvaluationCharts } from '../src/api/generated';
import { fixture } from './site-helpers';

// 점수 분포에서 놓친 불량 막대의 장수는 글꼴이 달라도 '합격' 같은 구역 이름 아래에 있다.
// 학습한 모델의 점수는 실행마다 달라 눈금을 꽉 채운 막대가 나올 때만 겹침이 드러나므로, 장수와 점수를 정해 두고 모두 지나간다.

type Photo = NonNullable<EvaluationCharts['preview']>['photos'][number];

const COUNTS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 20, 100, 250];
const SCORES = [null, 0.01, 0.15, 0.31, 0.39, 0.4, 0.41, 0.75, 0.79];

test('점수 분포: 놓친 불량의 장수와 점수가 어떠하든 막대 위 장수는 구역 이름보다 아래에 있다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const { detection: id } = JSON.parse(await fixture('evaluation_charts_fixture')) as {
    detection: string;
  };
  let count = 0;
  let score: number | null = null;
  await page.route('**/evaluation-charts*', async (route) => {
    const response = await route.fetch();
    const body = (await response.json()) as EvaluationCharts;
    const defect = body.preview!.photos.find((photo) => photo.defective)!;
    body.preview!.photos = Array.from({ length: count }, (_, i): Photo => ({
      ...defect,
      name: `defect-${i}.png`,
      score,
      overflow: null,
    }));
    await route.fulfill({ response, json: body });
  });
  const chart = page.getByTestId('threshold-preview');
  const lane = chart.locator('g[data-lane]').first();
  for (count of COUNTS)
    for (score of SCORES) {
      const at = `놓친 불량 ${count}장, 점수 ${score ?? '없음'}`;
      await page.goto(`/p/${id}/result`);
      await page.locator('[data-testid="threshold-fold"] > summary').click();
      await chart.getByRole('slider', { name: '판정 기준' }).press('End');
      const label = lane.locator('.sh-missed-mark text');
      await expect(label, at).toHaveText(String(count));
      const zoneBottom = await lane
        .locator('.sh-zone-label')
        .evaluateAll((nodes) =>
          Math.max(...nodes.map((node) => node.getBoundingClientRect().bottom)),
        );
      expect(Number.isFinite(zoneBottom), at).toBe(true);
      // oriented.spec.ts와 같은 비교다. 한 경우가 어긋나도 나머지를 끝까지 재어 모두 보고한다.
      expect.soft((await label.boundingBox())!.y, at).toBeGreaterThan(zoneBottom);
    }
});
