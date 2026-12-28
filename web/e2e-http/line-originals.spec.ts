import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { api, call, fixture } from './site-helpers';

// 진짜 백엔드: 사람에게 보낸 라인 사진을 다시 열고, 확정한 사진을 이름표 후보로 보내고,
// 원본이 없는 사진은 화면과 서버가 모두 거절한다. 사진은 line_originals_fixture가 제품의 기록 경로로 만든다.

type Ids = Record<
  'first' | 'second' | 'unnumbered' | 'timeout' | 'reject' | 'refused' | 'passed' | 'passRefused',
  string
>;

/** MV_LINE_SHOTS를 준 실행에서만 화면을 저장한다 (저장소 밖에서 확인할 캡처). */
async function capture(page: Page, name: string, part?: Locator) {
  const folder = process.env.MV_LINE_SHOTS;
  if (!folder) return;
  mkdirSync(folder, { recursive: true });
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await (part ?? page).screenshot({
      path: join(folder, `${name}-${scheme}.png`),
      animations: 'disabled',
    });
  }
  await page.emulateMedia({ colorScheme: 'light' });
}

async function loaded(page: Page, name: string) {
  const image = page.getByRole('img', { name });
  await expect(image).toBeVisible();
  await expect
    .poll(() => image.evaluate((el) => (el as HTMLImageElement).naturalWidth))
    .toBeGreaterThan(0);
}

test('사람에게 보낸 라인 사진을 다시 열고 확정한 사진만 이름표 후보로 보냅니다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '라인 사진 보관 확인',
    task: 'classification',
  });
  const ids = JSON.parse(await fixture('line_originals_fixture', id, 'seed')) as Ids;

  // 결정 기록: 시간 초과로 점수가 없는 사진과 자동 불합격, 자동 합격 사진도 볼 수 있다.
  await page.goto(`/p/${id}/operate/records`);
  const details = (name: string) =>
    page
      .getByRole('row')
      .filter({ hasText: name })
      .getByRole('button', { name: /상세 보기|수정 이력 보기/ });
  for (const name of ['line-timeout.png', 'line-reject.png', 'line-pass.png']) {
    await details(name).click();
    await loaded(page, `${name} 라인 사진`);
    await capture(page, 'record-' + name.replace('.png', ''));
    await page.getByRole('button', { name: '판정 상세 닫기' }).click();
  }
  await details('line-refused.png').click();
  const drawer = page.getByRole('region', { name: '라인 사진' });
  await expect(drawer).toContainText('라인 사진 보관 한도에 도달해 원본을 보관하지 못했습니다.');
  await expect(drawer.getByRole('img')).toHaveCount(0);
  await capture(page, 'record-not-kept');
  await page.getByRole('button', { name: '판정 상세 닫기' }).click();
  await details('line-pass-refused.png').click();
  await expect(drawer).toContainText(
    '서버의 디스크 여유 공간이 부족해 원본을 보관하지 못했습니다.',
  );
  await page.getByRole('button', { name: '판정 상세 닫기' }).click();

  // 보관하지 못한 재검은 사라지지 않는다. 이유를 보이고 부품 확인 양식으로 판정한다.
  await page.goto(`/p/${id}/operate/inspect/line/${ids.refused}`);
  const form = page.getByRole('group', { name: '사진이 보관되지 않은 기록입니다' });
  await expect(form).toContainText('원본 보관');
  await expect(form).toContainText('라인 사진 보관 한도에 도달해 원본을 보관하지 못했습니다.');
  await capture(page, 'review-not-kept');

  // 확정하기 전에는 보낼 수 있는 라인 사진이 없고, 서버도 거절한다.
  await page.goto(`/p/${id}/operate/model/field`);
  await page
    .locator('summary')
    .filter({ hasText: /^판정한 사진 보내기/ })
    .click();
  await page.getByRole('radio', { name: '라인', exact: true }).check();
  await expect(page.getByText('확정한 라인 사진이 없습니다')).toBeVisible();
  await capture(page, 'field-none', page.locator('main'));
  const early = await call<{ code: string }>(`/projects/${id}/field/candidates`, {
    method: 'POST',
    json: { decisionId: ids.first, decisionRevision: 0 },
  });
  expect([early.status, early.body.code]).toEqual([409, 'line_not_confirmed']);
  // 합격 사진은 되짚어 보기 위한 것이다. 사람이 확정하지 않았으므로 후보가 될 수 없다.
  const pass = await call<{ code: string }>(`/projects/${id}/field/candidates`, {
    method: 'POST',
    json: { decisionId: ids.passed, decisionRevision: 0 },
  });
  expect([pass.status, pass.body.code]).toEqual([409, 'line_not_confirmed']);

  for (const decision of [ids.first, ids.second, ids.unnumbered])
    expect(
      (
        await call(`/projects/${id}/line-decisions/${decision}/confirmation`, {
          method: 'PUT',
          json: { revision: 0, verdict: 'NG' },
        })
      ).status,
    ).toBe(200);
  await fixture('line_originals_fixture', id, 'lose', ids.second);

  await page.reload();
  await page
    .locator('summary')
    .filter({ hasText: /^판정한 사진 보내기/ })
    .click();
  await page.getByRole('radio', { name: '라인', exact: true }).check();
  const pick = page.getByLabel('사람이 판정한 사진');
  const toCandidate = page.getByRole('button', { name: '이름표 후보로 보내기' });
  const toHoldout = page.getByRole('button', { name: '평가 목록에 담기' });

  // 원본이 없는 사진: 이유를 보이고 두 단추를 모두 막는다. 서버도 같은 이유로 거절한다.
  await pick.selectOption(ids.second);
  await expect(page.getByText(/이 사진은 보낼 수 없습니다\. 보관한 원본 파일을/)).toBeVisible();
  await expect(toCandidate).toBeDisabled();
  await expect(toHoldout).toBeDisabled();
  await capture(page, 'field-no-original', page.locator('main'));
  for (const [path, body] of [
    ['candidates', { decisionId: ids.second, decisionRevision: 1 }],
    ['holdout', { decisionIds: [ids.second], decisionRevisions: { [ids.second]: 1 } }],
  ] as const) {
    const refused = await call<{ code: string }>(`/projects/${id}/field/${path}`, {
      method: 'POST',
      json: body,
    });
    expect([refused.status, refused.body.code]).toEqual([409, 'original_unavailable']);
  }

  // 부품 번호 없이 받은 사진: 이름표 후보로만 보낼 수 있고, 그 이유를 보인다. 서버도 거절한다.
  await pick.selectOption(ids.unnumbered);
  await expect(page.getByText(/부품 번호 없이 받은 사진이라 고정 평가에 넣을 수/)).toBeVisible();
  await expect(toCandidate).toBeEnabled();
  await expect(toHoldout).toBeDisabled();
  await capture(page, 'field-unnumbered', page.locator('main'));
  const unnumbered = await call<{ code: string }>(`/projects/${id}/field/holdout`, {
    method: 'POST',
    json: { decisionIds: [ids.unnumbered], decisionRevisions: { [ids.unnumbered]: 1 } },
  });
  expect([unnumbered.status, unnumbered.body.code]).toEqual([409, 'part_unnumbered']);

  await pick.selectOption(ids.first);
  await loaded(page, 'line-first.png 라인 사진');
  await expect(toHoldout).toBeEnabled();
  await capture(page, 'field-picked', page.locator('main'));
  await toCandidate.click();
  const sent = page.getByRole('status').filter({ hasText: '이름표 후보로 보냈습니다.' });
  await expect(sent).toContainText('제안한 판정: 불합격');
  await expect(sent.getByRole('link', { name: '결정 기록 보기' })).toBeVisible();
  await capture(page, 'field-sent', page.locator('main'));
  const { items } = await api<{
    items: { pendingLabel: string; label: string | null; reviewed?: boolean }[];
  }>(`/projects/${id}/photos?label=&fieldPending=true`);
  expect(items).toHaveLength(1);
  // 제안일 뿐이다. 사람이 이름표를 확인하기 전에는 학습에 쓰지 않는다.
  expect(items[0]).toMatchObject({ pendingLabel: 'NG', label: null });
  expect(items[0]!.reviewed ?? false).toBe(false);

  // 저장 공간: 보관량과 보관하지 못한 수를 대상 수와 함께 보이고, 줄이는 변경은 다시 묻는다.
  await page.goto(`/admin/storage?project=${id}#line-photos-title`);
  const card = page.locator('[aria-labelledby="line-photos-title"]');
  await expect(card.getByRole('region', { name: '재검·불합격 사진' })).toContainText(
    '보관 대상 6장 중 1장을 보관하지 못했습니다.',
  );
  await expect(card).toContainText('앞으로 7일 안에 보관 기간이 끝나는 사진이 없습니다.');
  const passes = card.getByRole('region', { name: '합격 사진', exact: true });
  await expect(passes).toContainText('보관 대상 2장 중 1장을 보관하지 못했습니다.');
  await expect(passes).toContainText('서버의 디스크 여유 공간이 부족해');
  await expect(page.getByRole('row', { name: /^라인 사진/ }).last()).toBeVisible();
  await capture(page, 'storage', card);
  await card.getByLabel('재검·불합격 보관 기간 (일)').fill('7');
  await card.getByRole('button', { name: '보관 설정 저장' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('되돌릴 수 없습니다');
  await capture(page, 'storage-confirm');
  expect(
    (await api<{ settings: { days: number } }>(`/projects/${id}/line-originals`)).settings.days,
  ).toBe(30);
  await dialog.getByRole('button', { name: '줄여서 저장' }).click();
  await expect(card.getByText('저장했습니다.')).toBeVisible();
  expect(
    (await api<{ settings: { days: number } }>(`/projects/${id}/line-originals`)).settings.days,
  ).toBe(7);

  // 합격 사진 보관을 끄는 것도 지우는 변경이므로 다시 묻는다.
  await card.getByLabel('합격 사진도 보관').uncheck();
  await expect(card.getByLabel('합격 보관 기간 (일)', { exact: true })).toBeDisabled();
  await card.getByRole('button', { name: '보관 설정 저장' }).click();
  await dialog.getByRole('button', { name: '줄여서 저장' }).click();
  await expect(passes).toContainText('합격 사진을 보관하지 않도록 설정했습니다.');
  // 보관을 꺼도 지난 24시간에 보관하지 못한 사진과 그 이유는 계속 보인다.
  await expect(passes).toContainText('서버의 디스크 여유 공간이 부족해');
  await capture(page, 'storage-passes-off', card);
});

test('사람을 기다리는 라인 사진이 한도를 채우면 운영 현황과 저장 공간이 같은 이유를 알립니다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '라인 사진 한도 알림',
    task: 'classification',
  });
  // 1 GiB 이상을 실제로 채우는 대신 서버의 현황 응답에서 단계와 예상 기간을 바꾼다.
  let level = 'full';
  await page.route(`**/projects/${id}/line-originals`, async (route) => {
    const response = await route.fetch();
    await route.fulfill({
      response,
      json: {
        ...(await response.json()),
        level,
        daysToLimit: level === 'near' ? 3 : 0,
        waitingPhotos: null,
        waitingBytes: null,
      },
    });
  });
  const title = '라인 사진 보관 한도에 도달해 새 사진을 보관하지 못합니다';
  await page.goto(`/p/${id}/operate`);
  await expect(page.getByText(title)).toBeVisible();
  await expect(page.getByText(/라인 판정은 계속합니다\./)).toBeVisible();
  await capture(page, 'overview-full');
  await page.getByRole('link', { name: '저장 공간에서 확인' }).click();
  const card = page.locator('[aria-labelledby="line-photos-title"]');
  await expect(card.getByText(title)).toBeVisible();
  await expect(card).toContainText('미확인');
  await capture(page, 'storage-full', card);
  for (level of ['near', 'filling', 'disk_low']) {
    await page.reload();
    await expect(card.locator('.warn').first()).toBeVisible();
    if (level === 'near') await expect(card).toContainText('지금 속도로 약 3일');
    if (level === 'filling') await expect(card).toContainText('하루 안에 한도에 도달합니다.');
    if (level === 'disk_low') await expect(card).not.toContainText('하루 안에');
    await capture(page, 'storage-' + level.replace('_', '-'), card);
  }
});
