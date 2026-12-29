import { expect, test, type Page } from '@playwright/test';
import { api } from './site-helpers';
import { pasteText } from './pasteText';

const project = '장비 연결';
const sameName = '최종 검사 장비';
const shown = (page: Page) =>
  page.getByRole('alert').filter({ hasText: '지금 한 번만 볼 수 있습니다' });
const close = (page: Page) =>
  shown(page).getByRole('button', { name: '복사했습니다. 닫기' }).click();
const generate = (page: Page) => page.getByRole('button', { name: '키 발급', exact: true });
const nameField = (page: Page) => page.getByLabel('라인 키 이름', { exact: true });
const settings = { name: '키 설정', exact: true };
const revoke = { name: '회수', exact: true };

async function create(page: Page) {
  const { id } = await api<{ id: string }>('/projects', { name: project, task: 'classification' });
  await page.goto('/admin/line-keys?project=' + id);
  return '/projects/' + id + '/inference-keys';
}

async function issue(page: Page) {
  await nameField(page).fill(sameName);
  await generate(page).click();
  const id = await shown(page).locator('span.mono').innerText();
  expect(id).toMatch(/^[a-f0-9]{32}$/);
  return id;
}

test('장비 이름의 끝 번호와 줄바꿈을 발급 전과 설정 저장 전에 확인한다', async ({ page }) => {
  const path = await create(page);
  const calls: string[] = [];
  page.on('request', (r) => {
    if (r.url().includes(path) && ['POST', 'PUT'].includes(r.method()))
      calls.push(r.postDataJSON().name);
  });
  for (const n of [1, 2]) {
    const field =
      n === 1 ? nameField(page) : page.getByLabel('수정할 라인 키 이름', { exact: true });
    const button = n === 1 ? generate(page) : page.getByRole('button', { name: '키 설정 저장' });
    if (n === 2)
      await page
        .getByRole('row')
        .filter({ hasText: calls[0]! })
        .getByRole('button', settings)
        .click();
    const name = '촬영 위치 '.repeat(20).slice(0, 97) + '🟡-' + n;
    expect([...name]).toHaveLength(100);
    for (const [value, notice] of [
      [name + '끝', /101자.*100자/],
      ['상부 카메라\n하부 카메라', /한 줄/],
      ['\u115f\u3164\u2800', /읽을 수 있는 문자/],
      ['장비\u202e상부', /제어 문자/],
    ] as const) {
      await pasteText(field, value);
      await expect(field).toHaveValue(value);
      await expect(field).toHaveAttribute('aria-invalid', 'true');
      await expect(field).toHaveAccessibleDescription(notice);
      expect(await field.evaluate((el) => el.scrollHeight <= el.clientHeight + 1)).toBe(true);
      await expect(button).toBeDisabled();
      await field.press('Enter');
      await expect(field).toHaveValue(value);
      expect(calls).toHaveLength(n - 1);
    }
    await pasteText(field, '  ' + name + '  ');
    await expect(field).toHaveValue('  ' + name + '  ');
    await expect(field).not.toHaveAttribute('aria-invalid', 'true');
    await expect(button).toBeEnabled();
    await button.click();
    if (n === 1) await close(page);
    else await expect(field).toHaveCount(0);
    expect(calls).toHaveLength(n);
    expect(calls[n - 1]).toBe(name);
    await expect(page.getByRole('row').filter({ hasText: name })).toHaveCount(1);
    expect((await api<{ items: { name: string }[] }>(path)).items.map((it) => it.name)).toEqual([
      name,
    ]);
  }
});

test('한 번만 표시하는 라인 키를 닫기 전에는 새 키를 발급할 수 없다', async ({ page }) => {
  const path = await create(page);
  const kid = await issue(page);
  await nameField(page).fill('다음 장비');
  await expect(generate(page)).toBeDisabled();
  await expect(shown(page)).toContainText(kid);
  await expect(shown(page)).toContainText('다음 키를 발급');
  await close(page);
  await expect(shown(page)).toHaveCount(0);
  await expect(generate(page)).toBeEnabled();
  await expect(nameField(page)).toHaveValue('다음 장비');
  expect((await api<{ items: { id: string }[] }>(path)).items.map((k) => k.id)).toEqual([kid]);
});

test('이름이 같은 라인 키도 번호를 대조하고 선택한 키만 회수한다', async ({ page }) => {
  const path = await create(page);
  const ids = [await issue(page)];
  await close(page);
  ids.push(await issue(page));
  await close(page);
  const rows = page.getByRole('row').filter({ hasText: sameName });
  await expect(rows).toHaveCount(2);
  for (const id of ids) {
    const row = rows.filter({ hasText: id.slice(0, 8) });
    await expect(row).toHaveCount(1);
    await expect(row).toContainText('도착 감시 꺼짐');
    for (const action of [settings, revoke]) {
      await expect(row.getByRole('button', action)).toHaveAccessibleDescription(
        new RegExp(id.slice(0, 8)),
      );
    }
    const details = row.getByText('전체 번호 보기', { exact: true });
    await details.click();
    await expect(row.getByText(id, { exact: true })).toBeVisible();
    await details.click();
    await row.getByRole('button', revoke).click();
    const modal = page.getByRole('alertdialog');
    for (const identity of [project, sameName, id, '재검', '되돌릴 수 없습니다'])
      await expect(modal).toContainText(identity);
    const keep = modal.getByRole('button', { name: '회수하지 않음' });
    await expect(keep).toBeFocused();
    await keep.click();
    await expect(modal).toHaveCount(0);
    await expect(row.getByRole('button', revoke)).toBeFocused();
  }
  const first = rows.filter({ hasText: ids[0]!.slice(0, 8) });
  await first.getByRole('button', revoke).click();
  await page.getByRole('alertdialog').getByRole('button', revoke).click();
  await expect(first).toContainText('회수함');
  await expect(first.getByRole('button', revoke)).toBeDisabled();
  await expect(rows.filter({ hasText: ids[1]!.slice(0, 8) })).toContainText('사용 가능');
  const actual = (await api<{ items: { id: string; revoked: boolean }[] }>(path)).items;
  expect(actual.filter((k) => k.revoked).map((k) => k.id)).toEqual([ids[0]]);
});

test('라인 키를 편집할 때 대상과 초점을 지키고 감시 설정을 다시 확인한다', async ({ page }) => {
  const path = await create(page);
  const existing = await issue(page);
  await close(page);
  const target = await issue(page);
  await close(page);
  const rows = page.getByRole('row').filter({ hasText: sameName });
  await expect(rows).toHaveCount(2);
  const edit = rows.first().getByRole('button', settings);
  await edit.click();
  const name = page.getByLabel('수정할 라인 키 이름');
  await expect(name).toBeFocused();
  const form = page.locator('form').filter({ has: name });
  await expect(form).toContainText(project);
  await expect(form).toContainText(target);
  await expect(edit).toBeDisabled();
  await expect(rows.last().getByRole('button', settings)).toBeDisabled();
  await expect(rows.first().getByRole('button', revoke)).toBeDisabled();
  await name.fill('변경 취소');
  await form.getByRole('button', { name: '취소', exact: true }).click();
  await expect(edit).toBeFocused();
  await edit.click();
  await expect(name).toHaveValue(sameName);
  const renamed = '상단 검사 장비';
  await name.fill(renamed);
  await form.getByLabel('사진 도착 감시').check();
  await form.getByRole('button', { name: '키 설정 저장' }).click();
  const changed = page.getByRole('row').filter({ hasText: renamed });
  await expect(changed).toContainText('도착 감시 중');
  await expect(changed.getByRole('button', settings)).toBeFocused();
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText('도착 감시 꺼짐');
  const actual = (await api<{ items: { id: string; monitor: boolean; name: string }[] }>(path))
    .items;
  expect(actual.find((k) => k.id === target)).toMatchObject({ name: renamed, monitor: true });
  expect(actual.find((k) => k.id === existing)).toMatchObject({ name: sameName, monitor: false });
});

test('다른 사용자가 키 설정을 바꾸면 입력을 보존하고 이전 이름으로 회수하지 않는다', async ({
  page,
}) => {
  const path = await create(page);
  const kid = await issue(page);
  await close(page);
  const row = page.getByRole('row').filter({ hasText: kid.slice(0, 8) });
  await row.getByRole('button', settings).click();
  const name = page.getByLabel('수정할 라인 키 이름');
  const save = page.getByRole('button', { name: '키 설정 저장' });
  await name.fill('새 이름');
  await api(path + '/' + kid, { name: '현재 장비', monitor: true }, 'PUT');
  await save.click();
  const conflict = page.getByRole('alert').filter({ hasText: '설정이 바뀌어 저장하지 않았습니다' });
  await expect(conflict).toContainText('현재 장비 · 도착 감시 중');
  await expect(name).toHaveValue('새 이름');
  await expect(save).toBeDisabled();
  await expect(page.getByLabel('사진 도착 감시', { exact: true })).not.toBeChecked();
  await conflict.getByRole('button', { name: '현재 설정 불러오기' }).click();
  await expect(name).toHaveValue('현재 장비');
  await expect(name).toBeFocused();
  await expect(page.getByLabel('사진 도착 감시', { exact: true })).toBeChecked();
  await name.fill('상단 장비');
  await save.click();
  await expect(row).toContainText('상단 장비');
  await expect(row).toContainText('도착 감시 중');
  await row.getByRole('button', revoke).click();
  const modal = page.getByRole('alertdialog');
  await expect(modal).toContainText('상단 장비');
  await expect(modal).toContainText('도착 감시 중');
  await api(path + '/' + kid, { name: '변경한 장비', monitor: false }, 'PUT');
  await modal.getByRole('button', revoke).click();
  const warning = page.getByRole('alert').filter({ hasText: '바뀌어 회수하지 않았습니다' });
  await expect(warning).toBeFocused();
  await expect(warning).toContainText(kid);
  await expect(warning).toContainText('상단 장비');
  await expect(row).toContainText('변경한 장비');
  await expect(row).toContainText('도착 감시 꺼짐');
  await expect(row.getByRole('button', revoke)).toBeEnabled();
  const actual = await api<{ items: unknown[] }>(path);
  expect(actual.items).toEqual([
    expect.objectContaining({ id: kid, name: '변경한 장비', monitor: false, revoked: false }),
  ]);
  await row.getByRole('button', revoke).click();
  await expect(modal).toContainText('변경한 장비');
  await modal.getByRole('button', revoke).click();
  const receipt = page.getByRole('status').filter({ hasText: '회수했습니다.' });
  await expect(receipt).toContainText('변경한 장비');
  await expect(receipt).toContainText(kid);
  await expect(row).toContainText('회수함');
});

test('다른 사용자가 발급하거나 회수한 키를 다시 읽어도 입력 중인 이름을 보존한다', async ({
  page,
}) => {
  const path = await create(page);
  const kid = await issue(page);
  await close(page);
  const row = page.getByRole('row').filter({ hasText: kid.slice(0, 8) });
  await row.getByRole('button', settings).click();
  const input = page.getByLabel('수정할 라인 키 이름');
  await input.fill('편집 중');
  await nameField(page).fill('발급 대기');
  await api(path, { name: '추가 장비' });
  const read = page.getByRole('button', { name: '발급한 키 다시 읽기' });
  await read.click();
  await expect(page.getByRole('row').filter({ hasText: '추가 장비' })).toBeVisible();
  await expect(nameField(page)).toHaveValue('발급 대기');
  await expect(input).toHaveValue('편집 중');
  await api(path + '/' + kid, undefined, 'DELETE');
  await read.click();
  await expect(row).toContainText('회수함');
  await expect(input).toHaveValue('편집 중');
  await expect(page.getByRole('button', { name: '키 설정 저장' })).toBeDisabled();
  await expect(page.getByRole('alert').filter({ hasText: '이미 회수한 키' })).toBeVisible();
  const edit = page.locator('form').filter({ has: input });
  await expect(edit).toContainText(sameName);
  await expect(edit).toContainText(kid);
});

test('키 설정을 대조할 수 없으면 저장과 회수를 막고 목록을 다시 읽는다', async ({ page }) => {
  const path = await create(page);
  await api(path, { name: sameName, monitor: true });
  await page.route('**' + path, async (route) => {
    const response = await route.fetch();
    const raw = await response.json();
    for (const item of raw.items) delete item.revision;
    await route.fulfill({ response, json: raw });
  });
  await page.reload();
  const row = page.getByRole('row').filter({ hasText: sameName });
  await expect(row.getByRole('button', settings)).toBeDisabled();
  await expect(row.getByRole('button', revoke)).toBeDisabled();
  await page.unrouteAll({ behavior: 'wait' });
  await page.getByRole('button', { name: '발급한 키 다시 읽기' }).click();
  await expect(row.getByRole('button', settings)).toBeEnabled();
  await expect(row.getByRole('button', revoke)).toBeEnabled();
});

test('라인 키 발급과 설정 저장, 회수에서 공간 부족을 알리고 작성 중인 값을 유지한다', async ({
  page,
}) => {
  const path = await create(page);
  const kid = await issue(page);
  await close(page);
  const id = path.split('/')[2]!;
  const row = page.getByRole('row').filter({ hasText: kid.slice(0, 8) });
  const refused: string[] = [];
  await page.route('**' + path + '**', (route) => {
    const method = route.request().method();
    if (method === 'GET') return route.continue();
    refused.push(method);
    return route.fulfill({ status: 507, body: '' });
  });
  const problem = page.getByRole('alert').filter({ hasText: '공간 확보' });
  const link = problem.getByRole('link');
  await row.getByRole('button', settings).click();
  const edit = page.getByLabel('수정할 라인 키 이름');
  await edit.fill('수정 중인 이름');
  await page.getByRole('button', { name: '키 설정 저장' }).click();
  await expect(link).toHaveAttribute('href', '/admin/storage?project=' + id);
  await expect(edit).toHaveValue('수정 중인 이름');
  await page
    .locator('form')
    .filter({ has: edit })
    .getByRole('button', { name: '취소', exact: true })
    .click();
  await row.getByRole('button', revoke).click();
  await page.getByRole('alertdialog').getByRole('button', revoke).click();
  await expect(problem).toContainText(kid);
  await expect(link).toHaveAttribute('href', '/admin/storage?project=' + id);
  await expect(row.getByRole('button', revoke)).toBeEnabled();
  await nameField(page).fill('신규 장비');
  await generate(page).click();
  await expect(link).toHaveAttribute('href', '/admin/storage?project=' + id);
  await expect(nameField(page)).toHaveValue('신규 장비');
  await expect(shown(page)).toHaveCount(0);
  expect(refused).toEqual(['PUT', 'DELETE', 'POST']);
});

test('키를 발급한 뒤 응답이 사라져도 원문을 표시하거나 확인 없이 다시 발급하지 않는다', async ({
  page,
}) => {
  const path = await create(page);
  let issued = 0;
  const errors: string[] = [];
  page.on('pageerror', (err) => errors.push(err.name));
  await page.route('**' + path, async (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    issued += 1;
    const response = await route.fetch();
    expect(response.ok()).toBe(true);
    await route.fulfill({ response, json: {} });
  });
  await nameField(page).fill(sameName);
  await generate(page).click();
  const warning = page
    .getByRole('alert')
    .filter({ hasText: '키 발급 결과를 확인하지 못했습니다.' });
  await expect(warning).toBeVisible();
  await expect(shown(page)).toHaveCount(0);
  await expect(page.getByLabel('키', { exact: true })).toHaveCount(0);
  await expect(nameField(page)).toHaveValue(sameName);
  await expect(generate(page)).toBeDisabled();
  await warning.getByRole('button', { name: '발급한 키 확인' }).click();
  await expect(page.getByRole('heading', { name: '발급한 키', exact: true })).toBeFocused();
  const checked = page.getByRole('button', { name: '발급 내역 확인 완료' });
  await expect(checked).toHaveAccessibleDescription(
    new RegExp(sameName + '.*원문을 받지 못한 새 키'),
  );
  const row = page.getByRole('row').filter({ hasText: sameName });
  await expect(row).toHaveCount(1);
  await row.getByRole('button', revoke).click();
  await page.getByRole('alertdialog').getByRole('button', revoke).click();
  await expect(row).toContainText('회수함');
  await expect(generate(page)).toBeDisabled();
  await checked.click();
  await expect(nameField(page)).toBeFocused();
  await expect(generate(page)).toBeEnabled();
  await expect(warning).toHaveCount(0);
  expect(issued).toBe(1);
  expect((await api<{ items: { revoked: boolean }[] }>(path)).items.map((k) => k.revoked)).toEqual([
    true,
  ]);
  expect(errors).toEqual([]);
});

test('키 설정 저장 결과가 불확실할 때 이름과 감시 상태를 서버 값과 대조한다', async ({ page }) => {
  const path = await create(page);
  const id = await issue(page);
  await close(page);
  const row = page.getByRole('row').filter({ hasText: id.slice(0, 8) });
  const calls: string[] = [];
  let mode = '';
  await page.route('**' + path + '/' + id, async (route) => {
    expect(route.request().method()).toBe('PUT');
    calls.push(mode);
    if (mode === '통신 중단') return route.abort('connectionreset');
    if (mode === '응답 손실') {
      const response = await route.fetch();
      expect(response.ok()).toBe(true);
      return route.fulfill({ response, body: '' });
    }
    return route.fulfill({
      json: mode === '이름 불일치' ? { name: '다른 장비', monitor: true } : {},
    });
  });
  const field = page.getByLabel('수정할 라인 키 이름');
  const save = page.getByRole('button', { name: '키 설정 저장' });
  const draft = '변경할 장비';
  for (mode of ['빈 응답', '이름 불일치', '통신 중단', '응답 손실']) {
    await row.getByRole('button', settings).click();
    await field.fill(draft);
    await page.getByLabel('사진 도착 감시', { exact: true }).check();
    await save.click();
    const notice = page
      .getByRole('alert')
      .filter({ hasText: '키 설정 저장 결과를 확인하지 못했습니다.' });
    const changed = mode === '응답 손실';
    await expect(notice).toContainText(
      changed ? draft + ' · 도착 감시 중' : sameName + ' · 도착 감시 꺼짐',
    );
    await expect(row).toContainText(changed ? '도착 감시 중' : '도착 감시 꺼짐');
    await expect(field).toHaveValue(draft);
    await expect(page.getByLabel('사진 도착 감시', { exact: true })).toBeChecked();
    await expect(page.getByText('키 설정을 저장했습니다.', { exact: true })).toHaveCount(0);
    await expect(page.getByText(/키 설정이 바뀌어 저장하지 않았습니다/)).toHaveCount(0);
    if (changed) await expect(save).toBeDisabled();
    await notice.getByRole('button', { name: '현재 설정 불러오기' }).click();
    await expect(field).toHaveValue(changed ? draft : sameName);
    await expect(notice).toHaveCount(0);
    await page
      .locator('form')
      .filter({ has: field })
      .getByRole('button', { name: '취소', exact: true })
      .click();
  }
  expect(calls).toEqual(['빈 응답', '이름 불일치', '통신 중단', '응답 손실']);
});

test('회수 응답을 확인하지 못하면 키 번호와 다시 읽은 상태를 표시하고 성공을 단정하지 않는다', async ({
  page,
}) => {
  const path = await create(page);
  const id = await issue(page);
  await close(page);
  const row = page.getByRole('row').filter({ hasText: id.slice(0, 8) });
  const calls: string[] = [];
  let mode = '';
  await page.route('**' + path + '/' + id, async (route) => {
    expect(route.request().method()).toBe('DELETE');
    calls.push(mode);
    if (mode === '통신 중단') return route.abort('connectionreset');
    if (mode === '응답 손실') {
      const response = await route.fetch();
      expect(response.ok()).toBe(true);
      return route.fulfill({ response, json: {} });
    }
    return route.fulfill({ json: mode === '거절' ? { revoked: false } : {} });
  });
  for (mode of ['빈 응답', '거절', '통신 중단', '응답 손실']) {
    await row.getByRole('button', revoke).click();
    await page.getByRole('alertdialog').getByRole('button', revoke).click();
    const notice = page
      .getByRole('alert')
      .filter({ hasText: '키 회수 결과를 확인하지 못했습니다.' });
    await expect(notice).toBeFocused();
    await expect(notice).toContainText(id);
    await expect(notice).toContainText(sameName);
    await expect(page.getByText('회수했습니다.', { exact: true })).toHaveCount(0);
    const changed = mode === '응답 손실';
    await expect(row).toContainText(changed ? '회수함' : '팀 서버에서만 사용 가능');
    expect(
      (await api<{ items: { revoked: boolean }[] }>(path)).items.map((k) => k.revoked),
    ).toEqual([changed]);
  }
  expect(calls).toEqual(['빈 응답', '거절', '통신 중단', '응답 손실']);
});

test('회수에 성공한 뒤 목록을 다시 읽지 못해도 이전 키를 사용 가능으로 표시하지 않는다', async ({
  page,
}) => {
  const path = await create(page);
  await issue(page);
  await close(page);
  const row = page.getByRole('row').filter({ hasText: sameName });
  await expect(row).toContainText('사용 가능');
  const pattern = '**' + path;
  let proceed!: () => void;
  const reading = new Promise<void>((resolve) => {
    proceed = resolve;
  });
  await page.route(pattern, async (route) => {
    await reading;
    await route.fulfill({ status: 507, body: '' });
  });
  await row.getByRole('button', revoke).click();
  await page.getByRole('alertdialog').getByRole('button', revoke).click();
  try {
    await expect(page.getByText('회수했습니다.', { exact: true })).toBeVisible();
    await expect(row).toContainText('회수함');
    await expect(row.getByRole('button', revoke)).toBeDisabled();
  } finally {
    proceed();
  }
  await expect(page.getByRole('alert').filter({ hasText: '공간 확보' })).toBeVisible();
  await expect(page.getByText('회수했습니다.', { exact: true })).toBeVisible();
  await expect(row.getByText('사용 가능', { exact: true })).toHaveCount(0);
  await expect(row).toHaveCount(0);
  await expect(page.getByText('팀 서버에서만 사용 가능', { exact: true })).toHaveCount(0);
  await page.unrouteAll({ behavior: 'wait' });
  await page.getByRole('button', { name: '다시 시도', exact: true }).click();
  await expect(row).toContainText('회수함');
  await expect(row.getByRole('button', revoke)).toBeDisabled();
});

test('운영 모델 조회가 끊기거나 학습 전에도 입력 중지와 공간 부족을 표시하고 재개를 막는다', async ({
  page,
}) => {
  const path = await create(page);
  const id = path.split('/')[2]!;
  const ids = ['00000000a', '00000000b'];
  await page.route('**/operations-status', async (route) => {
    const response = await route.fetch();
    const lineKeys = ids.map((k) => ({
      id: k,
      displayName: sameName,
      state: 'stopped',
      stopReason: '장비 연결 확인. 운영 모델을 확인한 뒤 라인 입력을 재개하십시오.',
      canResume: true,
      inputStopped: false,
      modelMismatch: false,
      lastPhotoAt: null,
      modelId: null,
      expectedIntervalSeconds: 60,
    }));
    await route.fulfill({
      response,
      json: { ...(await response.json()), lineKeys, storageIssues: ['low_disk_space'] },
    });
  });
  const models = /\/models(?:\?.*)?$/;
  for (const phase of ['학습 전', '공간 부족']) {
    if (phase === '공간 부족')
      await page.route(models, (r) => r.fulfill({ status: 507, body: '' }));
    await page.goto('/p/' + id + '/operate');
    await expect(
      page.getByText(
        phase === '학습 전' ? '학습을 마친 모델이 없습니다' : '모델 목록을 불러오지 못했습니다.',
        { exact: true },
      ),
    ).toBeVisible();
    await expect(page.getByText('데이터 디스크의 여유 공간이 부족합니다.')).toBeVisible();
    const alerts = page.getByRole('status').filter({ hasText: '장비 연결 확인' });
    await expect(alerts).toHaveCount(2);
    await expect(page.getByText(/운영 모델을 확인한 뒤 라인 입력을 재개하십시오/)).toHaveCount(0);
    for (const key of ids) {
      const alert = alerts.filter({ hasText: key });
      await expect(alert).toContainText(sameName);
      const resume = alert.getByRole('button', { name: '라인 입력 재개' });
      await expect(resume).toBeDisabled();
      await expect(resume).toHaveAccessibleDescription(new RegExp(key));
    }
    await expect(
      page.getByText('운영 모델을 확인한 뒤 입력을 재개할 수 있습니다.', { exact: true }),
    ).toBeVisible();
  }
});

test('혼자 쓰는 설치에서는 발급 전에 팀 서버가 필요하다고 알리고 HTTP 주소를 장비에 넘기지 않는다', async ({
  page,
}) => {
  await create(page);
  const lead = page.getByText(/혼자 쓰는 설치에서는 장비의 판정 요청을 받을 수 없습니다/);
  await expect(lead).toBeVisible();
  await expect(lead).toContainText('팀 서버');
  await issue(page);
  await expect(shown(page)).toContainText('팀 서버');
  await expect(shown(page)).not.toContainText('지금 복사해 장비의 설정에 넣으십시오');
  await close(page);
  const row = page.getByRole('row').filter({ hasText: sameName });
  await expect(row).toContainText('팀 서버에서만 사용 가능');
  const example = page.getByLabel('라인 PC 호출 예 (Python)');
  await expect(example).not.toContainText(new URL(page.url()).origin);
  await expect(example).toContainText('SERVER = os.environ.get("LINE_SERVER", "")');
  await expect(example).toContainText('if not SERVER.startswith("https://")');
  await expect(example.locator('..')).toContainText('LINE_SERVER에 팀 서버의 HTTPS 주소');
});

test('혼자 쓰는 설치의 장비 미도착 경고에서 같은 프로젝트의 감시 설정을 확인한다', async ({
  page,
}) => {
  const path = await create(page);
  const id = path.split('/')[2]!;
  const key = await issue(page);
  await close(page);
  const row = page.getByRole('row').filter({ hasText: key.slice(0, 8) });
  await row.getByRole('button', settings).click();
  const monitor = page.getByLabel('사진 도착 감시');
  await expect(monitor).toHaveAccessibleDescription(/이 설치에서는 장비의 사진을 받을 수 없습니다/);
  await monitor.check();
  await page.getByRole('button', { name: '키 설정 저장' }).click();
  await expect(row).toContainText('도착 감시 중');
  await page.route('**/operations-status', async (route) => {
    const response = await route.fetch();
    const status = await response.json();
    expect(status.lineKeys).toHaveLength(1);
    expect(status.lineKeys[0].id).toBe(key);
    status.lineKeys[0].inputStopped = true;
    await route.fulfill({ response, json: status });
  });
  await page.goto('/p/' + id + '/operate');
  const warning = page.getByRole('status').filter({ hasText: key.slice(0, 8) });
  await expect(warning).toContainText('혼자 쓰는 설치에서는 장비의 사진을 받을 수 없습니다.');
  await expect(warning).not.toContainText('장비가 사진을 보내고');
  await warning.getByRole('link', { name: '라인 키 관리' }).click();
  await expect(page).toHaveURL('/admin/line-keys?project=' + id + '#issued-keys-title');
  await expect(page.locator('#issued-keys-title')).toBeFocused();
  await expect(row).toContainText('도착 감시 중');
});
