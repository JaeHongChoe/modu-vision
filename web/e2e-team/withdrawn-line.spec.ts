import { randomBytes } from 'node:crypto';
import { expect, test } from '@playwright/test';
import { partImage } from '../e2e-http/images';
import { importPhotos, login, saveGoodLabel, send, train } from './two-people';
import { NOTICE, receiverUrl, refuse, standsInView, told, warning, working } from './withdrawn';

/**
 * 라인 기록의 합격을 취소했는데 수신처가 확인하지 않은 때. 이번 버전은 라인 연동을 닫아 두므로 연 시험용 서버에서 걷는다
 * (e2e-http/opened.ts).
 */
test.use({ viewport: { width: 1366, height: 768 }, actionTimeout: 20_000 });

test('라인 사진의 합격을 되돌리면 수신처가 확인할 때까지 그 자리와 운영 현황에 경고가 있다', async ({
  page,
}) => {
  test.setTimeout(600_000);
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const tag = randomBytes(3).toString('hex');
  const created = await send(page, '/projects', 'POST', {
    name: `라인 취소 ${tag}`,
    task: 'classification',
  });
  expect(created.status).toBe(201);
  const id: string = created.value.id;
  const project = '/projects/' + id;
  try {
    for (const [from, defect, label] of [
      [6100, false, '양품'],
      [6500, true, '불량'],
    ] as const)
      await importPhotos(
        page,
        id,
        Array.from({ length: 20 }, (_, i) => ({
          name: `p-${from + i}.png`,
          data: partImage(from + i, defect),
        })),
        label,
      );
    expect((await saveGoodLabel(page, project, '양품')).status).toBe(200);
    const model = await train(page, id, { speed: 'fast' });
    for (const [path, method, body] of [
      ['', 'PATCH', { reviewThreshold: 1 }],
      ['/review/settings', 'PUT', { secondCheckPercent: 0, secondCheckBlind: false }],
      [`/models/${model}/active`, 'PUT', { reason: '라인 취소 시험' }],
      ['/decision-webhook', 'PUT', { url: receiverUrl() }],
    ] as const) {
      const answer = await send(page, project + path, method, body);
      expect(answer.status, `${path} ${JSON.stringify(answer.value?.message)}`).toBe(200);
    }
    const key = await send(page, project + '/inference-keys', 'POST', { name: '표면 검사' });
    const answers = [];
    for (const seed of [7100, 7200]) {
      const response = await page.request.post(
        `/api/v2${project}/models/operating/infer?timeoutSeconds=24&partId=${seed}`,
        {
          headers: { Authorization: 'Bearer ' + key.value.key },
          multipart: {
            file: {
              name: `line-${seed}.png`,
              mimeType: 'image/png',
              buffer: partImage(seed, false),
            },
          },
        },
      );
      expect(response.status()).toBe(200);
      answers.push((await response.json()) as { decisionId: string; verdict: string });
    }
    expect(answers.map((answer) => answer.verdict)).toEqual(['재검', '재검']);
    const decision = answers[0]!.decisionId;

    const claim = { item: 'line/' + decision, action: 'claim' };
    expect((await send(page, project + '/review/actions', 'POST', claim)).status).toBe(200);
    await page.goto(`/p/${id}/operate/inspect/line/${decision}`);
    const review = page.locator('.review');
    const pass = review.getByRole('button', { name: '합격으로 확정', exact: true });
    await expect(pass).toBeEnabled();
    let stored = 0;
    page.on('response', (r) => {
      if (r.request().method() === 'PUT' && r.url().endsWith('/confirmation') && r.ok()) stored++;
    });
    await page.keyboard.press('p');
    const armed = review.getByText('한 번 더');
    await expect.poll(async () => stored > 0 || (await armed.count()) > 0).toBe(true);
    if (!stored) {
      await expect(pass).toBeEnabled();
      await page.keyboard.press('Enter');
    }
    await expect.poll(() => stored).toBe(1);
    await told(decision).toBe('합격');
    const box = warning(page);
    await expect(box).toHaveCount(0);

    refuse(true);
    const undone = page.waitForResponse(
      (r) => r.request().method() === 'PUT' && r.url().endsWith('/confirmation'),
    );
    await page.keyboard.press('z');
    expect(
      ((await (await undone).json()) as { correctionWarning?: string }).correctionWarning,
    ).toBe(NOTICE);
    await expect(box).toContainText(NOTICE);
    await expect(box.locator('button, a, summary, [tabindex]')).toHaveCount(0);
    await standsInView(page, 'correction-line', working(page));
    await page.goto(`/p/${id}/operate`);
    await expect(box).toContainText(NOTICE);
    await expect(page.getByText(NOTICE)).toHaveCount(1);
    refuse(false);
    await told(decision).toBe('재검');
    await expect(box).toHaveCount(0, { timeout: 90_000 });
  } finally {
    refuse(false);
  }
});
