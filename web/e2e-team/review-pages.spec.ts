import { expect, test, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { confirmKey } from '../e2e/confirm';
import { partImage } from '../e2e-http/images';
import { importPhotos, login, secondPerson, send, shot, train } from './two-people';

/**
 * 확인 화면이 두 사람에게 하는 말: 무엇이 기록되는지, 아직 무엇이 열려 있는지, 다음에 어디로 가는지.
 * 사진은 시험이 만든 합성 PNG다. MV_LABELASK_SHOTS에 폴더를 주면 두 화면 크기로 남긴다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');
test.use({ viewport: { width: 1366, height: 768 }, actionTimeout: 30_000 });

const PHOTOS = 8;

/** 사진을 화면에서 여는 것과 같게 받아 본다. 합격은 이 계정이 사진을 열어 본 뒤에만 기록된다. */
async function look(page: Page, photo: string) {
  const status = await page.evaluate(async (path) => {
    const response = await fetch(`/api/v2${path}/image?view=${Date.now()}`);
    await response.arrayBuffer();
    return response.status;
  }, photo);
  expect(status).toBe(200);
  await page.waitForTimeout(600);
}

async function bothSizes(page: Page, name: string) {
  if (!process.env.MV_LABELASK_SHOTS) return;
  for (const [width, height] of [
    [1920, 1080],
    [1366, 768],
  ] as const) {
    await page.setViewportSize({ width, height });
    await page.waitForTimeout(300);
    await shot(page, `${name}-${width}`);
  }
}

test('확인 화면은 무엇을 기록하는지, 무엇이 열려 있는지, 다음에 어디로 가는지 말한다', async ({
  page,
  browser,
}) => {
  test.setTimeout(600_000);
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const { context, second, username, userId } = await secondPerson(page, browser);
  await second.setViewportSize({ width: 1366, height: 768 });
  try {
    const name = '확인 화면 ' + randomBytes(3).toString('hex');
    const created = await send(page, '/projects', 'POST', { name, task: 'classification' });
    expect(created.status).toBe(201);
    const id: string = created.value.id;
    const project = '/projects/' + id;
    for (const label of ['OK', 'NG'])
      await importPhotos(
        page,
        id,
        Array.from({ length: 8 }, (_, i) => ({
          name: `${label}-${i}.png`,
          data: partImage(2100 + i, label === 'NG'),
        })),
        label,
      );
    const modelId = await train(page, id, { speed: 'fast' });
    for (const [path, method, body] of [
      ['/access/assignment', 'PUT', { userId, role: 'inspector' }],
      ['/review/settings', 'PUT', { secondCheckPercent: 100, secondCheckBlind: false }],
      ['', 'PATCH', { reviewThreshold: 1 }],
      // 두 사람 확인이 모두를 보는 운영 검사에서는 모델의 불합격도 모두 사람이 확인한다. 비운영 검사에서는 확신도가 꼭 1인
      // 불합격을 모델이 확정하므로, 한 번 학습한 모델이 무어라 하는지에 이 시험이 달리게 된다 (R811).
      [`/models/${modelId}/active`, 'PUT', { reason: '확인 화면 시험' }],
    ] as const)
      expect((await send(page, project + path, method, body)).status).toBe(200);
    const photos = Array.from({ length: PHOTOS }, (_, i) =>
      partImage(3100 + i, false).toString('base64'),
    );
    const sent = await page.evaluate(
      async ({ path, photos }) => {
        const csrf = document.cookie.split('; ').find((p) => p.startsWith('__Host-mv-csrf='));
        const form = new FormData();
        photos.forEach((data, i) => {
          const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
          form.append('files', new Blob([bytes], { type: 'image/png' }), `part-${i + 1}.png`);
        });
        const response = await fetch('/api/v2' + path, {
          method: 'POST',
          headers: { 'X-CSRF-Token': csrf!.split('=')[1]! },
          body: form,
        });
        return { status: response.status, value: await response.json() };
      },
      { path: `${project}/models/${modelId}/inspections/upload`, photos },
    );
    expect(sent.status, JSON.stringify(sent.value)).toBe(202);
    const runId: string = sent.value.id;
    const run = `${project}/inspections/${runId}`;
    const address = `/p/${id}/operate/inspect/${runId}`;
    await expect
      .poll(async () => (await send(page, run)).value?.state, { timeout: 120_000 })
      .toMatch(/^(completed|needs_review)$/);
    // 모델의 답과 관계없이 모든 사진이 사람을 기다린다. 아니면 여기서 누가 무엇으로 정했는지 보이고 멈춘다.
    const asked = (await send(page, run + '/photos')).value.items as Record<string, unknown>[];
    expect(
      asked.filter((photo) => photo.verdict !== 'REVIEW' || photo.decision !== null),
      '사람을 기다리지 않는 사진',
    ).toEqual([]);
    expect(asked).toHaveLength(PHOTOS);
    const policyRevision: string = (await send(page, run)).value.policyRevision;
    const row = async (who: Page, photo: number) =>
      (await send(who, run + '/photos')).value.items.find((r: { id: number }) => r.id === photo);
    const decide = async (who: Page, photo: number, decision: string) => {
      if (decision === 'OK') await look(who, `${run}/photos/${photo}`);
      const answer = await send(who, `${run}/photos/${photo}/decision`, 'POST', {
        decision,
        revision: (await row(who, photo)).decisionRevision,
        policyRevision,
      });
      expect(answer.status, JSON.stringify(answer.value)).toBe(200);
    };
    /** 다른 사람의 확정에 다른 의견을 기록한다 */
    const differ = async (who: Page, photo: number) => {
      const query = new URLSearchParams({
        revision: String((await row(who, photo)).decisionRevision),
        policyRevision,
      });
      expect((await send(who, `${run}/photos/${photo}/decision?${query}`, 'DELETE')).status).toBe(
        200,
      );
    };
    const open = async (who: Page, photo: number) => {
      // 같은 주소를 다시 열면 맡은 사진이 그대로 열린다
      await who.goto('/');
      await who.goto(address);
      await who.locator(`[data-inspection-row="${photo}"]`).getByRole('button').first().click();
      await expect(who.locator('.review h2 .mono')).toHaveText(`No. ${photo}`);
    };
    /** 재검이 끝난 사진까지 모두 보이는 목록 */
    const list = async (who: Page) => {
      await who.goto('/');
      await who.goto(address);
      await expect(who.locator('[data-inspection-row]').first()).toBeVisible();
      const all = who.getByRole('radio', { name: /^전체/ });
      if (await all.count()) await all.check({ force: true });
    };
    const review = page.locator('.review');
    const heading = review.locator('h2 .mono');

    await test.step('두 번째 사람을 기다리는 합격은 확정이라고 적지 않는다 (S6)', async () => {
      await decide(page, 3, 'OK');
      await page.goto(address);
      const waiting = page.locator('[data-inspection-row="3"]');
      await expect(waiting).toContainText('첫 판정: 합격');
      await expect(waiting).toContainText('두 번째 확인 대기');
      await expect(waiting).not.toContainText('합격으로 확정');
      const csv = await page.evaluate(
        async (path) => (await fetch(`/api/v2${path}/results.csv`)).text(),
        run,
      );
      expect(csv.split('\n').find((line) => line.includes('part-3.png'))).toContain('합격');
    });

    for (const photo of [1, 2]) {
      await decide(page, photo, 'NG');
      await differ(second, photo);
    }

    let first = 0;
    await test.step('의견이 갈린 사진은 오늘에 제 줄이 있고 바로 그 사진을 연다 (S87, S443)', async () => {
      await second.goto('/');
      await expect(second.locator('.queue-row', { hasText: name }).first()).toBeVisible();
      await expect(
        second.locator('.queue-row', { hasText: name }).filter({ hasText: '의견이 갈린 사진' }),
      ).toHaveCount(0);
      await page.goto('/');
      const disputed = page
        .locator('.queue-row', { hasText: name })
        .filter({ hasText: '의견이 갈린 사진' });
      await expect(disputed).toHaveCount(1);
      await expect(disputed).toContainText('2장');
      // 둘 중 어느 사진이 먼저인지는 모델의 점수가 정한다
      const text = (await disputed.textContent()) ?? '';
      first = Number(/No\. ([12])/.exec(text)?.[1]);
      expect([1, 2]).toContain(first);
      await bothSizes(page, 'today-disputed');
      await disputed.getByRole('button', { name: /맡고 확인 시작/ }).click();
      await expect(heading).toHaveText(`No. ${first}`);
    });

    await test.step('답할 곳은 하나이고 스크롤 없이 보인다 (S64 a, S6)', async () => {
      const form = review.locator('.settle-form');
      await expect(form).toContainText('먼저 기록한 의견은 불합격');
      for (const button of ['합격으로 확정', '불합격으로 확정', '다른 의견으로 기록'])
        await expect(review.getByRole('button', { name: button, exact: true })).toHaveCount(0);
      expect(await page.evaluate(() => window.scrollY)).toBe(0);
      const submit = form.locator('button[type="submit"]');
      await expect(submit).toBeInViewport({ ratio: 1 });
      await bothSizes(page, 'settle');
      await form.getByRole('radio', { name: '불합격' }).check();
      await form.getByRole('textbox').fill('두 의견을 함께 확인했습니다.');
      await submit.click();
    });

    await test.step('정리한 뒤 남은 장수를 말하고 다음 사진을 연다 (S217)', async () => {
      await expect(review).toContainText('의견이 갈린 사진이 1장 남아 있습니다.');
      await bothSizes(page, 'after-settle');
      await review.getByRole('button', { name: '의견이 갈린 다음 사진' }).click();
      await expect(heading).toHaveText(`No. ${3 - first}`);
      await expect(review.locator('.settle-form')).toBeVisible();
      await expect(review).not.toContainText('직접 다른 의견을 기록했습니다');
    });

    await test.step('다른 의견을 기록한 사람에게만 그 사실을 말하고, 합격 단추는 하는 일을 말한다 (S206 b, S90)', async () => {
      await open(second, 3 - first);
      const theirs = second.locator('.review');
      await expect(theirs).toContainText('이 사진에 직접 다른 의견을 기록했습니다.');
      await expect(
        theirs.getByRole('button', { name: '다른 의견으로 기록', exact: true }),
      ).toBeVisible();
      await expect(theirs.getByRole('button', { name: '합격으로 확정', exact: true })).toHaveCount(
        0,
      );
      await bothSizes(second, 'own-difference');
    });

    await test.step('판정하는 자리에서 불량 정의를 연다 (S195)', async () => {
      const book = await send(page, project + '/defect-book');
      expect(book.status).toBe(200);
      const saved = await send(page, project + '/defect-book/classes/NG', 'PUT', {
        definition: '표면이 패인 곳이 있으면 불량입니다.',
        criteria: '',
        expectedVersion: book.value.version,
      });
      expect(saved.status, JSON.stringify(saved.value)).toBe(200);
      await open(page, 5);
      const definition = review.getByText('표면이 패인 곳이 있으면 불량입니다.');
      await expect(definition).toHaveCount(0);
      await review.getByRole('button', { name: '불량 정의 보기' }).click();
      await expect(definition).toBeInViewport({ ratio: 1 });
      // 사진과 확정 단추는 그대로 보인다
      await expect(review.locator('.decide-buttons')).toBeInViewport({ ratio: 1 });
      await expect(review.locator('.review-image img.zs-photo').first()).toBeInViewport();
      await bothSizes(page, 'definition');
      await review.getByRole('button', { name: '불량 정의 닫기' }).click();
      await expect(definition).toHaveCount(0);
    });

    await test.step('불합격의 두 번째 확인: 저장을 기다리지 않고 다음 사진을 보이고, 끝에 다른 답의 수를 말한다 (S167 b, S206 a)', async () => {
      for (const photo of [4, 5, 6]) await decide(page, photo, 'NG');
      await second.goto('/');
      await second
        .getByRole('region', { name: '불합격 두 번째 확인' })
        .locator('.queue-row', { hasText: name })
        .getByRole('button', { name: /맡고 확인 시작/ })
        .click();
      const theirs = second.locator('.review');
      const no = theirs.locator('h2 .mono');
      await expect(no).toHaveText(/^No\. [456]$/);
      const first = Number(/\d+/.exec(await no.innerText())![0]);
      let answer!: () => void;
      const held = new Promise<void>((resolve) => (answer = resolve));
      let asked = false;
      const actions = /\/review\/actions$/;
      await second.route(actions, async (route) => {
        if ((route.request().postDataJSON() as { action: string }).action === 'agree') {
          asked = true;
          await held;
        }
        await route.continue();
      });
      await confirmKey(second, 'a');
      await expect.poll(() => asked).toBe(true);
      // 답은 아직 오지 않았다: 다음 사진은 열렸고, 저장했다는 말은 없다.
      await expect(no).not.toHaveText(`No. ${first}`);
      await expect(no).toHaveText(/^No\. [456]$/);
      await expect(theirs).not.toContainText('동의로 기록했습니다');
      expect((await row(page, first)).secondCheck).toBe('pending');
      answer();
      await expect.poll(async () => (await row(page, first)).secondCheck).toBe('agreed');
      await second.unroute(actions);
      const middle = await no.innerText();
      await bothSizes(second, 'second-check');
      await confirmKey(second, 'd');
      await expect(no).not.toHaveText(middle);
      await expect(no).toHaveText(/^No\. [456]$/);
      await confirmKey(second, 'a');
      await expect(second.getByText('첫 판정과 다른 답은 1장입니다.')).toBeVisible();
      await bothSizes(second, 'second-done');
    });

    await test.step('동의한 합격의 두 이름은 담당자만 읽는다 (S361)', async () => {
      // 검사자에게는 합격이 기다린다고 알리지 않는다. 그 사진에 직접 답한 것이 두 번째 의견이 된다.
      await decide(second, 3, 'OK');
      await list(page);
      const agreed = page.locator('[data-inspection-row="3"]');
      await expect(agreed).toContainText('admin');
      await expect(agreed).toContainText(username);
      // 검사자의 목록에는 확인할 사진만 있다. 서버도 그들에게는 두 번째 사람의 이름을 보내지 않는다.
      const theirs = await row(second, 3);
      expect(theirs.secondCheck).toBe('agreed');
      expect(theirs.secondReviewer ?? null).toBeNull();
      expect((await row(page, 3)).secondReviewer).toBe(username);
    });

    await test.step('보기 전용은 판정 단추 없이 앞뒤 사진으로 넘어간다 (S209 b)', async () => {
      const viewer = { userId, role: 'viewer' };
      expect((await send(page, project + '/access/assignment', 'PUT', viewer)).status).toBe(200);
      await second.goto('/');
      await second.goto(address);
      // 목록의 순서는 모델의 점수가 정한다: 첫 줄에서 다음 사진으로 갔다가 돌아온다
      const top = second.locator('[data-inspection-row]').first();
      await expect(top).toBeVisible();
      const from = (await top.getAttribute('data-inspection-row'))!;
      await top.getByRole('button').first().click();
      const shown = second.locator('.review strong.mono').first();
      await expect(shown).toHaveText(`No. ${from}`);
      await expect(second.getByRole('button', { name: /으로 확정|다른 의견/ })).toHaveCount(0);
      await second.getByRole('button', { name: /^다음/ }).click();
      await expect(shown).not.toHaveText(`No. ${from}`);
      await bothSizes(second, 'reader');
      await second.keyboard.press('[');
      await expect(shown).toHaveText(`No. ${from}`);
    });

    await test.step('판정이 모두 같은 검사는 첫 줄이 그렇게 말한다 (S133)', async () => {
      const again = await page.evaluate(
        async ({ path, data }) => {
          const csrf = document.cookie.split('; ').find((p) => p.startsWith('__Host-mv-csrf='));
          const form = new FormData();
          const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
          form.append('files', new Blob([bytes], { type: 'image/png' }), 'alone.png');
          const response = await fetch('/api/v2' + path, {
            method: 'POST',
            headers: { 'X-CSRF-Token': csrf!.split('=')[1]! },
            body: form,
          });
          return (await response.json()).id as string;
        },
        {
          path: `${project}/models/${modelId}/inspections/upload`,
          data: partImage(3300, false).toString('base64'),
        },
      );
      const other = `${project}/inspections/${again}`;
      await expect
        .poll(async () => (await send(page, other)).value?.state, { timeout: 120_000 })
        .toMatch(/^(completed|needs_review)$/);
      const [only] = (await send(page, other + '/photos')).value.items;
      const rejected = await send(page, other + '/photos/1/decision', 'POST', {
        decision: 'NG',
        revision: only.decisionRevision,
        policyRevision: (await send(page, other)).value.policyRevision,
      });
      expect(rejected.status).toBe(200);
      await page.goto(`/p/${id}/operate/inspect/${again}`);
      await expect(page.getByRole('heading', { level: 1 })).toHaveText(
        '검사한 사진이 모두 불합격입니다',
      );
      await bothSizes(page, 'all-same');
    });
  } finally {
    await context.close();
  }
});
