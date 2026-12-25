import { expect, test } from '@playwright/test';
import type { ArchivedInspection, InspectionPage } from '../src/api/generated';
import { partImage } from './images';
import {
  api,
  call,
  openPhotos,
  requirePassCandidates,
  trainFast,
  until,
  upload,
  uploadGoodAndBad,
} from './site-helpers';

test('운영과 비운영 검사에 재검이 남으면 운영 검사부터 열고 비운영 검사 수를 표시합니다', async ({
  page,
}) => {
  test.setTimeout(300_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '재검 순서 확인',
    task: 'classification',
    normalLabel: '양품',
  });
  const base = '/projects/' + id;
  await uploadGoodAndBad(id);
  const model = await trainFast(id);
  await api(base + '/models/' + model + '/active', { reason: '검사 순서 대조' }, 'PUT');
  const second = await trainFast(id);
  expect(second).not.toBe(model);
  // 두 모델이 '부품.png'를 합격 후보로 보아야 그 사진이 재검이다.
  await requirePassCandidates(id, model, { '운영 검사의 부품': partImage(90, false) });
  await requirePassCandidates(id, second, { '비운영 검사의 부품': partImage(91, false) });
  const inspect = async (modelId: string, trial: boolean) => {
    const form = new FormData();
    // 원본을 읽을 수 없는 한 장은 예측값에 관계없이 사람이 확인해야 한다.
    form.append('files', new Blob([new Uint8Array(partImage(trial ? 91 : 90, false))]), '부품.png');
    form.append('files', new Blob([new Uint8Array([137, 80, 78, 71])]), '미완료.png');
    const { status, body } = await call<{ id: string; trial: boolean }>(
      base + '/models/' + modelId + '/inspections/upload',
      { method: 'POST', body: form },
    );
    expect(status).toBe(202);
    expect(body.trial).toBe(trial);
    const result = await until(
      '재검 대기',
      () => api<{ state: string; reviewCount: number }>(base + '/inspections/' + body.id),
      (v) => ['completed', 'needs_review', 'aborted', 'failed'].includes(v.state),
    );
    expect(['completed', 'needs_review']).toContain(result.state);
    expect(result.reviewCount).toBeGreaterThan(0);
    return { id: body.id, n: result.reviewCount };
  };
  const live = await inspect(model, false);
  const trial = await inspect(second, true);
  const path = '/p/' + id + '/operate';
  const todo = page.getByRole('region', { name: '지금 할 일' });
  await page.goto(path);
  await expect(todo).toContainText('재검 ' + (live.n + trial.n) + '장');
  await expect(todo).toContainText(
    '이 중 비운영 검사 ' + trial.n + '장 · 운영 검사부터 확인합니다.',
  );
  await todo.getByRole('button', { name: '재검 ' + (live.n + trial.n) + '장 확인 시작' }).click();
  await expect(page).toHaveURL(path + '/inspect/' + live.id);
  const record = base + '/inspections/' + live.id;
  await api(record + '/archive', {});
  await page.goto(path);
  await expect(todo).toContainText('재검 ' + (live.n + trial.n) + '장');
  await expect(todo).not.toContainText('삭제한 검사');
  // 보관해도 현장 근거에 필요한 원본은 재검을 마칠 때까지 삭제할 수 없다.
  const refused = await call<{ code: string }>(record, { method: 'DELETE' });
  expect(refused.status).toBe(409);
  expect(refused.body.code).toBe('inspection_evidence_pending');
  expect((await api<ArchivedInspection>(record + '/archive')).deletedAt).toBeNull();
  const review = () => api<InspectionPage>(record + '/photos?verdict=REVIEW');
  const { items } = await review();
  expect(items).toHaveLength(live.n);
  const part = items.find((row) => row.name === '부품.png');
  expect(part).toBeDefined();
  const { policyRevision } = await api<{ policyRevision: string }>(record);
  await openPhotos(record, [part!.id]);
  await api(`${record}/photos/${part!.id}/decision`, {
    decision: 'OK',
    revision: part!.decisionRevision,
    policyRevision,
  });
  // 처리하지 못한 파일은 확정하지 않는다. 삭제 후에도 이 재검은 결정 기록에 남아야 한다.
  const checked = (await review()).items;
  expect(checked.find((row) => row.id === part!.id)?.decision).toBe('OK');
  const pending = checked.filter((row) => row.decision === null);
  expect(pending.map((row) => row.name)).toEqual(['미완료.png']);
  expect((await api<ArchivedInspection>(record, undefined, 'DELETE')).deletedAt).toBeTruthy();
  await page.goto(path);
  await expect(todo).toContainText('재검 ' + trial.n + '장');
  await expect(todo).toContainText('모두 비운영 검사입니다. 운영 추이에 포함되지 않습니다.');
  const warning = '삭제한 검사에 남은 재검 ' + pending.length + '장';
  await expect(todo).toContainText(warning);
  await expect(todo).toContainText('출하 전에 결정 기록을 현장 기록 및 백업과 대조하십시오.');
  const summary = page.getByRole('region', { name: '운영 추이' });
  const note = '확인 대기 중 ' + pending.length + '장은 삭제한 검사의 기록입니다.';
  // 삭제한 검사의 재검은 확정할 수 없다고 알린다.
  const closed = note + ' 해당 검사에서 사진을 열거나 판정을 확정할 수 없습니다.';
  await expect(summary).toContainText(closed);
  await expect(page.getByRole('region', { name: '오늘 검사' })).toContainText(
    '삭제한 검사의 결정 기록도 포함합니다.',
  );
  await todo.getByRole('button', { name: '비운영 검사 재검 ' + trial.n + '장 확인 시작' }).click();
  await expect(page).toHaveURL(path + '/inspect/' + trial.id);
  const trialPath = base + '/inspections/' + trial.id;
  await api(trialPath + '/archive', {});
  await api(trialPath, undefined, 'DELETE');
  await page.goto(path);
  await expect(todo).toContainText(warning);
  await expect(todo).not.toContainText('검사 목록에 확인할 사진이 없습니다');
  await expect(todo.getByText('폴더 검사 시작')).toBeVisible();
  await expect(todo.getByRole('button', { name: /확인 시작/ })).toHaveCount(0);
  await todo.getByRole('link', { name: '전체 재검 기록 보기' }).click();
  await expect(page).toHaveURL(path + '/records?verdict=' + encodeURIComponent('재검'));
  await expect(page.getByText('검색 조건: 판정 재검', { exact: true })).toBeVisible();
  const records = page.getByRole('table', { name: '결정 기록과 통보' }).locator('tbody tr');
  await expect(records).toHaveCount(pending.length + trial.n);
  await expect(records.filter({ hasText: '비운영 검사' })).toHaveCount(trial.n);
  await page.goto(path + '/trends');
  await expect(page.locator('.trends-kpis > div').last().locator('b')).toHaveText(
    pending.length + '장',
  );
  await expect(page.getByTestId('yield-caution')).toContainText(closed);
});
