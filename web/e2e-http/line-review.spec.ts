import { expect, test } from '@playwright/test';
import { execFile } from 'node:child_process';
import { join, resolve } from 'node:path';
import { promisify } from 'node:util';
import { api, call } from './site-helpers';

// 진짜 백엔드의 라인 재검 화면: 모델 판단을 보이지 않는 사진을 합격으로 확정하려면 같은 판정 번호에서 두 번 눌러야 하고,
// 첫 누름은 서버에 아무것도 기록하지 않는다. 불합격은 한 번에 기록된다. 라인 사진은 line_review_fixture가 기록한다.

// 비동기로 실행한다: 동기 실행이 이벤트 루프를 막는 동안 서버가 닫은 유휴 연결을 다음 요청이 다시 쓰지 않게 한다.
const seedLine = async (
  project: string,
  count: number,
  withoutPhoto = 0,
  damaged = 0,
  unproven = 0,
  rejected = 0,
) =>
  JSON.parse(
    (
      await promisify(execFile)(
        (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!,
        [
          '-m',
          'web.e2e-http.line_review_fixture',
          join(process.env.MV_E2E_TMP!, 'projects'),
          project,
          String(count),
          String(withoutPhoto),
          String(damaged),
          String(unproven),
          String(rejected),
        ],
        { cwd: resolve('..'), encoding: 'utf8' },
      )
    ).stdout,
  ) as [string, string];

type Queue = { items: { id: string }[] };
type Decisions = {
  items: { decisionId: string; verdict: string; overrideHistory: { decision: string }[] }[];
};

test('라인 재검의 합격은 두 번째 누름에만 서버에 기록됩니다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '라인 재검 확정',
    task: 'classification',
  });
  const [first, second] = await seedLine(id, 2);
  const pending = async () =>
    (await api<Queue>(`/projects/${id}/review?kind=line`)).items.map((item) => item.id);
  const decision = async (decisionId: string) =>
    (await api<Decisions>(`/projects/${id}/decisions`)).items.find(
      (row) => row.decisionId === decisionId,
    )!;
  expect(await pending()).toEqual(['line/' + first, 'line/' + second]);
  const sent: string[] = [];
  page.on('request', (request) => {
    if (request.method() === 'PUT' && request.url().includes('/confirmation'))
      sent.push(request.url());
  });

  await page.goto(`/p/${id}/operate/inspect/line/${first}`);
  const review = page.locator('.review');
  const pass = review.getByRole('button', { name: '합격으로 확정', exact: true });
  const status = review.locator('.decide-status');
  await expect(review.getByRole('img', { name: 'line-review-0.png' })).toBeVisible();
  await expect(pass).toBeEnabled();
  // 아직 누르지 않은 사진에는 확정 안내가 없다.
  await expect(status).toHaveText('');
  await expect(pass).not.toHaveClass(/armed/);

  await pass.click();
  await expect(status).toContainText('한 번 더 누르십시오');
  await expect(status).toContainText('모델의 판단을 표시하지 않으므로');
  await expect(status).not.toContainText('모델 판정 없이');
  await expect(pass).toHaveClass(/armed/);
  expect(sent).toEqual([]);
  expect(await pending()).toEqual(['line/' + first, 'line/' + second]);
  expect((await decision(first)).verdict).toBe('재검');
  expect((await decision(first)).overrideHistory).toEqual([]);

  await pass.click();
  await expect(status).toContainText('합격으로 확정했습니다.');
  await expect(review).toContainText('장비에 이미 보낸 응답은 바뀌지 않습니다.');
  await expect(review).toContainText('같은 요청을 다시 보내면 판정이 달라질 수 있습니다.');
  expect(sent).toHaveLength(1);
  expect(await pending()).toEqual(['line/' + second]);
  const confirmed = await decision(first);
  expect(confirmed.verdict).toBe('합격');
  expect(confirmed.overrideHistory.map((change) => change.decision)).toEqual(['OK']);

  await review.getByRole('button', { name: '다음 사진 확인' }).click();
  await expect(review.getByRole('img', { name: 'line-review-1.png' })).toBeVisible();
  const fail = review.getByRole('button', { name: '불합격으로 확정', exact: true });
  await expect(fail).toBeEnabled();
  await expect(status).toHaveText('');
  await fail.click();
  await expect(status).toContainText('불합격으로 확정했습니다.');
  expect(sent).toHaveLength(2);
  expect(await pending()).toEqual([]);
  expect((await decision(second)).verdict).toBe('불합격');
});

test('두 사람 확인 대상인 라인 사진은 한 사람이 합격으로 판정해도 재검으로 남습니다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '라인 재검 두 사람 확인',
    task: 'classification',
  });
  const [first] = await seedLine(id, 1);
  await api(`/projects/${id}/review/settings`, { secondCheckPercent: 100 }, 'PUT');
  const pending = async () =>
    (await api<Queue>(`/projects/${id}/review?kind=line`)).items.map((item) => item.id);
  const decision = async () =>
    (
      await api<{
        items: {
          decisionId: string;
          verdict: string;
          reasons: string[];
          secondCheck?: string | null;
        }[];
      }>(`/projects/${id}/decisions`)
    ).items.find((row) => row.decisionId === first)!;
  expect(await pending()).toEqual(['line/' + first]);

  await page.goto(`/p/${id}/operate/inspect/line/${first}`);
  const review = page.locator('.review');
  const pass = review.getByRole('button', { name: '합격으로 확정', exact: true });
  const status = review.locator('.decide-status');
  await expect(review.getByRole('img', { name: 'line-review-0.png' })).toBeVisible();
  await pass.click();
  await pass.click();
  // 합격이 된 것처럼 말하지 않는다. 기록은 재검이고, 판정한 사람의 목록에서는 빠진다.
  await expect(status).toContainText(
    '합격으로 판정했습니다. 두 사람 확인 대상이어서 다른 사람이 확인할 때까지 재검으로 남습니다.',
  );
  await expect(status).not.toContainText('합격으로 확정했습니다.');
  expect(await decision()).toMatchObject({
    verdict: '재검',
    reasons: ['second_check_pending'],
    secondCheck: 'pending',
  });
  expect(await pending()).toEqual([]);
  // 같은 사람이 한 번 더 보내도 합격이 되지 않는다.
  const again = await call<{ code: string }>(
    `/projects/${id}/line-decisions/${first}/confirmation`,
    { method: 'PUT', json: { revision: 1, verdict: 'OK' } },
  );
  expect(again.status).toBe(409);
  expect(again.body.code).toBe('second_check_same_person');
  expect((await decision()).verdict).toBe('재검');
  // 되돌리면 처음의 재검으로 돌아가 다시 목록에 나온다.
  await review.getByRole('button', { name: '확정 되돌리기' }).click();
  await expect(status).toHaveText('');
  expect(await pending()).toEqual(['line/' + first]);
  const back = await decision();
  expect(back.verdict).toBe('재검');
  expect(back.secondCheck ?? null).toBeNull();
});

test('사진이 보관되지 않은 라인 기록의 합격은 부품을 직접 확인했다는 표시와 내용이 있어야 기록됩니다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '사진 없는 라인 재검',
    task: 'classification',
  });
  const [photo, part] = await seedLine(id, 1, 1);
  type Listed = {
    id: string;
    photoAvailable?: boolean | null;
    automaticResult?: string | null;
    reason?: string | null;
    group?: { total: number };
  };
  const queue = async (summary = false) =>
    api<{ items: Listed[]; counts?: Record<string, number> }>(
      `/projects/${id}/review?kind=line${summary ? '&summary=true' : ''}`,
    );
  const decision = async () =>
    (
      await api<{
        items: {
          decisionId: string;
          verdict: string;
          partCheck?: { by: string | null; at: string; note: string } | null;
        }[];
      }>(`/projects/${id}/decisions`)
    ).items.find((row) => row.decisionId === part)!;
  // 사진이 있는 기록 다음에, 따로 표시한 묶음으로 나온다.
  const listed = await queue();
  expect(listed.items.map((item) => item.id)).toEqual(['line/' + photo, 'line/' + part]);
  expect(listed.items[1]).toMatchObject({
    photoAvailable: false,
    automaticResult: '합격',
    reason: 'source_decision_changed',
  });
  expect((await queue(true)).counts).toEqual({ line: 1, lineWithoutPhoto: 1 });
  const sent: unknown[] = [];
  page.on('request', (request) => {
    if (request.method() === 'PUT' && request.url().includes('/confirmation'))
      sent.push(request.postDataJSON());
  });

  // 오늘 할 일에서도 사진이 있는 라인 재검과 따로 센다.
  await page.goto('/');
  await expect(page.getByText('사진 없는 라인 재검').first()).toBeVisible();

  await page.goto(`/p/${id}/operate/inspect/line/${part}`);
  const review = page.locator('.review');
  const info = review.getByRole('group', { name: '사진이 보관되지 않은 기록입니다' });
  await expect(info).toContainText('PART-0');
  const { timeZone } = await api<{ timeZone: string }>(`/projects/${id}/operation-day`);
  await expect(info.locator('dt').nth(2)).toContainText(timeZone);
  await expect(info.locator('dd').nth(2)).toHaveText(
    new Intl.DateTimeFormat('sv-SE', {
      timeZone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    }).format(new Date('2026-02-01T00:01:00Z')),
  );
  // 보낸 라인 키를 저장하기 전의 기록에는 기록 없음으로 나온다.
  await expect(info.locator('dt').nth(1)).toHaveText('보낸 라인 키');
  await expect(info.locator('dd').nth(1)).toHaveText('기록 없음');
  await expect(info).toContainText('라인에 자동으로 답한 판정');
  await expect(info).toContainText('합격');
  await expect(review.getByRole('img')).toHaveCount(0);
  const pass = review.getByRole('button', { name: '합격으로 확정', exact: true });
  const status = review.locator('.decide-status');
  await expect(pass).toBeEnabled();

  // 두 사람 확인을 사용하는 동안에만, 앞선 판정이 있는지와 관계없이 양식 위에 같은 안내가 나온다.
  const second = '사진이 없는 기록은 두 번째 확인에서 합격으로 확정할 수 없습니다.';
  await expect(review).not.toContainText(second);
  await api(`/projects/${id}/review/settings`, { secondCheckPercent: 100 }, 'PUT');
  await page.reload();
  await expect(review).toContainText(second);
  await api(`/projects/${id}/review/settings`, { secondCheckPercent: 0 }, 'PUT');
  await page.reload();
  await expect(pass).toBeEnabled();
  await expect(review).not.toContainText(second);

  // 표시와 내용이 없으면 합격은 누를 준비도 되지 않고 서버에 아무것도 보내지 않는다.
  await pass.click();
  await expect(review.getByRole('alert')).toContainText(
    '합격으로 확정하려면 부품을 직접 확인했음을 표시하고 확인한 내용을 입력하십시오.',
  );
  await expect(pass).not.toHaveClass(/armed/);
  await review.getByRole('checkbox', { name: '부품을 직접 확인했습니다' }).check();
  await pass.click();
  await expect(pass).not.toHaveClass(/armed/);
  expect(sent).toEqual([]);
  expect((await decision()).verdict).toBe('재검');

  // 내용을 적으면 다른 라인 사진과 같이 두 번 눌러 확정한다.
  await review
    .getByRole('textbox', { name: '확인한 내용' })
    .fill('  보관함의 부품을 꺼내 외관을 확인함  ');
  await pass.click();
  await expect(status).toContainText('한 번 더 누르십시오');
  await expect(status).toContainText('부품을 직접 확인해');
  await expect(status).not.toContainText('원본');
  expect(sent).toEqual([]);
  await pass.click();
  await expect(status).toContainText('합격으로 확정했습니다.');
  expect(sent).toEqual([
    {
      revision: 0,
      verdict: 'OK',
      visibleMs: expect.any(Number),
      partChecked: true,
      note: '보관함의 부품을 꺼내 외관을 확인함',
    },
  ]);
  expect((sent[0] as { visibleMs: number }).visibleMs).toBeGreaterThanOrEqual(400);
  const confirmed = await decision();
  expect(confirmed.verdict).toBe('합격');
  expect(confirmed.partCheck).toMatchObject({ note: '보관함의 부품을 꺼내 외관을 확인함' });
  expect((await queue()).items.map((item) => item.id)).toEqual(['line/' + photo]);

  // 판정 기록에서도 누가 무엇을 확인했는지 보인다.
  await page.goto(`/p/${id}/operate/records`);
  await expect(page.getByText('부품을 직접 확인함').first()).toBeVisible();
  await expect(page.getByText('보관함의 부품을 꺼내 외관을 확인함').first()).toBeVisible();

  // 직접 요청해도 표시 없는 합격은 받지 않는다. 불합격은 한 번에 기록된다.
  const undone = await call(`/projects/${id}/line-decisions/${part}/confirmation`, {
    method: 'PUT',
    json: { revision: 1, verdict: null },
  });
  expect(undone.status).toBe(200);
  const bare = await call<{ code: string }>(`/projects/${id}/line-decisions/${part}/confirmation`, {
    method: 'PUT',
    json: { revision: 2, verdict: 'OK' },
  });
  expect(bare.status).toBe(422);
  expect(bare.body.code).toBe('part_check_required');
  await page.goto(`/p/${id}/operate/inspect/line/${part}`);
  await review.getByRole('button', { name: '불합격으로 확정', exact: true }).click();
  await expect(status).toContainText('불합격으로 확정했습니다.');
  expect((await decision()).verdict).toBe('불합격');
});

test('보관한 사진을 읽을 수 없는 라인 기록은 목록에 그렇게 표시하고 사진 없는 기록처럼 판정합니다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '사진을 읽을 수 없는 라인 재검',
    task: 'classification',
  });
  const [photo, damaged] = await seedLine(id, 1, 0, 1);
  type Listed = {
    id: string;
    originalUrl?: string | null;
    photoAvailable?: boolean | null;
    photoUnreadable?: boolean | null;
    lineSender?: { id: string; name?: string | null } | null;
  };
  const queue = async (summary = false) =>
    api<{ items: Listed[]; counts?: Record<string, number> }>(
      `/projects/${id}/review?kind=line${summary ? '&summary=true' : ''}`,
    );
  const verdict = async () =>
    (
      await api<{ items: { decisionId: string; verdict: string }[] }>(`/projects/${id}/decisions`)
    ).items.find((row) => row.decisionId === damaged)!.verdict;
  // 숨기지 않는다: 사진이 있는 기록 다음에, 사진 없는 묶음으로 나오고 읽을 수 없다고 밝힌다.
  const listed = await queue();
  expect(listed.items.map((item) => item.id)).toEqual(['line/' + photo, 'line/' + damaged]);
  expect(listed.items[1]).toMatchObject({
    photoAvailable: false,
    photoUnreadable: true,
    lineSender: { id: '0'.repeat(32), name: '검사 라인 1' },
  });
  expect(listed.items[1]?.originalUrl ?? null).toBeNull();
  expect((await queue(true)).counts).toEqual({ line: 1, lineWithoutPhoto: 1 });
  const photoAnswer = await call(`/projects/${id}/line-decisions/${damaged}/photo`);
  expect(photoAnswer.status).toBe(409);
  const sent: unknown[] = [];
  page.on('request', (request) => {
    if (request.method() === 'PUT' && request.url().includes('/confirmation'))
      sent.push(request.postDataJSON());
  });

  await page.goto(`/p/${id}/operate/inspect/line/${damaged}`);
  const review = page.locator('.review');
  const info = review.getByRole('group', { name: '보관한 사진을 읽을 수 없는 기록입니다' });
  await expect(info).toContainText('DAMAGED-0');
  await expect(info).toContainText('보낸 라인 키');
  await expect(info).toContainText('검사 라인 1 (키 번호 ' + '0'.repeat(32) + ')');
  await expect(review.getByRole('img')).toHaveCount(0);
  // 대기 목록에도 사진을 읽을 수 없다고 나온다.
  await review.getByRole('button', { name: '대기 목록 보기' }).click();
  await expect(page.getByText('사진을 읽을 수 없음')).toBeVisible();
  await page.getByRole('button', { name: '대기 목록 닫기' }).first().click();

  // 합격은 부품을 직접 확인했다는 표시와 내용 없이는 서버에 보내지 않는다.
  const pass = review.getByRole('button', { name: '합격으로 확정', exact: true });
  await pass.click();
  await expect(review.getByRole('alert')).toContainText(
    '합격으로 확정하려면 부품을 직접 확인했음을 표시하고 확인한 내용을 입력하십시오.',
  );
  expect(sent).toEqual([]);
  const bare = await call<{ code: string; message: string }>(
    `/projects/${id}/line-decisions/${damaged}/confirmation`,
    { method: 'PUT', json: { revision: 0, verdict: 'OK' } },
  );
  expect(bare.status).toBe(422);
  expect(bare.body.code).toBe('part_check_required');
  expect(bare.body.message).toContain('보관한 사진을 읽을 수 없는 기록입니다.');
  expect(await verdict()).toBe('재검');

  // 불합격은 한 번에 기록된다.
  await review.getByRole('button', { name: '불합격으로 확정', exact: true }).click();
  await expect(review.locator('.decide-status')).toContainText('불합격으로 확정했습니다.');
  expect(sent).toEqual([{ revision: 0, verdict: 'NG', visibleMs: expect.any(Number) }]);
  expect((sent[0] as { visibleMs: number }).visibleMs).toBeGreaterThanOrEqual(400);
  expect(await verdict()).toBe('불합격');
  expect((await queue()).items.map((item) => item.id)).toEqual(['line/' + photo]);
});

test('사진이 그 부품의 것임을 증명할 수 없는 라인 기록의 양품 의견은 저장되어도 합격이 되지 않습니다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '촬영 미증명 라인 재검',
    task: 'classification',
  });
  const [photo, part] = await seedLine(id, 0, 0, 0, 2);
  const decision = async (decisionId: string) =>
    (
      await api<{
        items: { decisionId: string; verdict: string; overrideHistory: { opinion?: string }[] }[];
      }>(`/projects/${id}/decisions`)
    ).items.find((row) => row.decisionId === decisionId)!;
  const review = page.locator('.review');
  const pass = review.getByRole('button', { name: '합격으로 확정', exact: true });
  const status = review.locator('.decide-status');

  await page.goto(`/p/${id}/operate/inspect/line/${photo}`);
  await expect(review.getByRole('img', { name: 'line-unproven-0.png' })).toBeVisible();
  await expect(pass).toBeEnabled();
  await pass.click();
  await expect(pass).toHaveClass(/armed/);
  await pass.click();
  await expect(status).toHaveText(
    '의견을 저장했습니다. 이 기록의 판정은 재검이며 합격으로 바뀌지 않습니다.',
  );
  expect(await decision(photo)).toMatchObject({
    verdict: '재검',
    overrideHistory: [{ opinion: 'OK' }],
  });

  await page.goto(`/p/${id}/operate/inspect/line/${part}`);
  await review.getByRole('checkbox', { name: '부품을 직접 확인했습니다' }).check();
  await review.getByRole('textbox', { name: '확인한 내용' }).fill('외관을 확인함');
  await pass.click();
  await expect(pass).toHaveClass(/armed/);
  await pass.click();
  await expect(status).toHaveText(
    '부품을 직접 확인한 기록을 남겼습니다. 이 기록의 판정은 재검이며 합격으로 바뀌지 않습니다.',
  );
  expect((await decision(part)).verdict).toBe('재검');

  // 판정 기록의 수정 이력도 확정이라고 적지 않는다.
  await page.goto(`/p/${id}/operate/records`);
  await page.getByRole('button', { name: /line-unproven-0\.png.*수정 이력 보기/ }).click();
  await expect(page.getByText('양품 의견 (판정에 반영하지 않음)')).toBeVisible();
  await expect(page.getByText('합격 확정')).toHaveCount(0);
});

test('사진이 없는 라인 기록의 이견을 합격으로 정리하려면 부품을 직접 확인했다는 표시가 있어야 합니다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '사진 없는 라인 이견',
    task: 'classification',
  });
  const [part] = await seedLine(id, 0, 0, 0, 0, 1);
  const line = `/projects/${id}/line-decisions/${part}`;
  const disagrees = await call(`${line}/confirmation`, {
    method: 'PUT',
    json: { revision: 1, verdict: 'OK', partChecked: true, note: '외관을 확인함' },
  });
  expect(disagrees.status).toBe(200);
  const bare = await call<{ code: string }>(`${line}/settlement`, {
    method: 'PUT',
    json: { revision: 2, verdict: 'OK', reason: '확인함' },
  });
  expect([bare.status, bare.body.code]).toEqual([422, 'part_check_required']);
  const sent: unknown[] = [];
  page.on('request', (request) => {
    if (request.method() === 'PUT' && request.url().includes('/settlement'))
      sent.push(request.postDataJSON());
  });

  await page.goto(`/p/${id}/operate/inspect/line/${part}`);
  const panel = page.locator('form.settle-form');
  const statement = panel.getByRole('checkbox', { name: '부품을 직접 확인했습니다' });
  const settle = panel.getByRole('button');
  // 불합격으로 정리할 때에는 표시를 요구하지 않는다.
  await panel.getByRole('radio', { name: '불합격' }).check();
  await panel.getByRole('textbox').fill('부품을 꺼내 표면을 다시 확인함');
  await expect(statement).toHaveCount(0);
  await expect(settle).toBeEnabled();
  await panel.getByRole('radio', { name: '합격', exact: true }).check();
  await expect(
    panel.getByText('부품을 확인한 방법과 결과를 정리 사유에 적으십시오.'),
  ).toBeVisible();
  await expect(settle).toBeDisabled();
  await statement.check();
  await settle.click();
  await expect(panel).toContainText('부품을 직접 확인해 양품이 확실할 때만 한 번 더 누르십시오.');
  await expect(panel).not.toContainText('사진을 다시 보고');
  expect(sent).toEqual([]);
  await settle.click();
  await expect(page.locator('.decide-status')).toContainText('이견 정리(양품)를 저장했습니다.');
  expect(sent).toEqual([
    {
      revision: 2,
      verdict: 'OK',
      reason: '부품을 꺼내 표면을 다시 확인함',
      visibleMs: expect.any(Number),
      partChecked: true,
    },
  ]);
});

test('부품을 직접 확인했다는 표시가 필요한지는 서버가 정하고 화면은 그대로 따릅니다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '라인 합격 확인',
    task: 'classification',
  });
  const [part] = await seedLine(id, 0, 1);
  const told = await call<{ statement: boolean }>(
    `/projects/${id}/line-decisions/${part}/pass-basis`,
  );
  expect(told.body).toEqual({ statement: true });
  const sent: unknown[] = [];
  page.on('request', (request) => {
    if (request.method() === 'PUT' && request.url().includes('/confirmation'))
      sent.push(request.postDataJSON());
  });
  const review = page.locator('.review');
  const statement = review.getByRole('checkbox', { name: '부품을 직접 확인했습니다' });
  await page.route('**/pass-basis', (route) => route.abort('failed'));
  await page.goto(`/p/${id}/operate/inspect/line/${part}`);
  await expect(statement).toBeVisible();
  await page.unroute('**/pass-basis');
  await page.route('**/pass-basis', (route) => route.fulfill({ json: { statement: false } }));
  await page.reload();
  await expect(review).toContainText('라인에 답한 합격이 유효한 기록입니다.');
  await expect(statement).toHaveCount(0);
  // 그 답이 더는 맞지 않으면 서버가 저장하지 않고, 화면은 다시 물어 표시를 요구한다.
  await page.unroute('**/pass-basis');
  const pass = review.getByRole('button', { name: '합격으로 확정', exact: true });
  await pass.click();
  await expect(pass).toHaveClass(/armed/);
  await pass.click();
  await expect(review.getByRole('alert')).toContainText('부품을 직접 확인했음을 표시하고');
  expect(sent).toEqual([{ revision: 0, verdict: 'OK', visibleMs: expect.any(Number) }]);
  await expect(statement).toBeVisible();
});
