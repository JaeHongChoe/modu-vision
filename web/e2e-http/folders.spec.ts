import { mkdirSync, readFileSync, renameSync, rmSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { expect, test } from '@playwright/test';
import { serverFolders } from '../src/messages.inspect';
import { api, shot } from './site-helpers';

type Registry = {
  roots: string[];
  items: { id: string; name: string; input: string | null; output: string | null }[];
};

test('도우미를 연 화면 너비에서도 등록 폴더의 상태와 작업 단추를 한눈에 확인한다', async ({
  page,
}) => {
  // 1366 화면에서 도우미가 차지하는 392픽셀을 뺀 실제 본문 너비다.
  await page.setViewportSize({ width: 974, height: 768 });
  await page.goto('/admin/folders');
  const table = page.locator('table.folder-table');
  const row = table.getByRole('row').filter({ hasText: '라인 1 입고' }).first();
  await expect(row.getByRole('rowheader')).toHaveText('라인 1 입고');
  await page.evaluate(() => document.fonts.ready);
  const width = await table.evaluate((t) => t.parentElement!.clientWidth);
  expect(width).toBeLessThan(736);
  expect(await table.evaluate((t) => t.parentElement!.scrollWidth)).toBe(width);
  for (const name of [/이름 변경/, /등록 해제/]) {
    await expect(row.getByRole('button', { name })).toBeInViewport({ ratio: 1 });
  }
  expect(
    await row
      .locator('th,td')
      .evaluateAll((cells) => cells.map((c) => c.scrollWidth - c.clientWidth)),
  ).toEqual([0, 0, 0, 0, 0]);
  await row.getByRole('button', { name: /이름 변경/ }).click();
  await expect(row.getByRole('button', { name: '취소' })).toBeInViewport({ ratio: 1 });
  expect(await table.evaluate((t) => t.parentElement!.scrollWidth)).toBe(width);
});

/** 관리 · 서버 폴더를 진짜 백엔드의 등록 API로 걷는다. 폴더는 시험 임시 폴더 안에 만든다. */
test('서버 폴더: 기존 설정을 이관해 보이고, 새 폴더를 등록·이름 변경·해제하면 서버 등록이 같다', async ({
  page,
}) => {
  const root = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  const fresh = join(root, 'folders-e2e', '새 입력');
  mkdirSync(fresh, { recursive: true });

  await page.goto('/admin/folders');
  await expect(page.getByRole('heading', { level: 1, name: '서버 폴더' })).toBeVisible();
  const table = page.locator('table.folder-table');
  // 설치 설정(MODU_INSPECTION_FOLDERS)의 이름이 이관되어 보인다
  await expect(table).toContainText('라인 1 입고');
  await expect(table).toContainText('검사 보관');
  const name = table.getByRole('rowheader', { name: '라인 1 입고' });
  expect(
    await name.evaluate((cell) => {
      const range = document.createRange();
      range.selectNodeContents(cell);
      return range.getClientRects().length;
    }),
  ).toBe(1);
  await expect(page.getByText(`등록할 수 있는 경로: ${root}`)).toBeVisible();

  // 허용 경로 밖은 서버가 거절한다
  await page.getByLabel('이름', { exact: true }).fill('e2e 새 입력');
  await page.getByLabel('입력 폴더 경로').fill('/etc');
  await page.getByRole('button', { name: '등록', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText(
    '허용하지 않은 경로입니다. 아래 ‘경로 추가’에서 먼저 허용하십시오.',
  );

  await page.getByLabel('입력 폴더 경로').fill(fresh);
  await page.getByRole('button', { name: '등록', exact: true }).click();
  await expect(page.getByText("'e2e 새 입력'을 등록했습니다.")).toBeVisible();
  let registry = await api<Registry>('/server/inspection-folders');
  const added = registry.items.find((f) => f.name === 'e2e 새 입력');
  expect(added?.input).toBe(fresh);
  // 긴 서버 경로와 함께 보아도 폴더 이름에 한 줄 분량을 확보한다.
  const cell = table.getByRole('rowheader', { name: 'e2e 새 입력' });
  await expect(cell).toBeVisible();
  expect((await cell.boundingBox())?.width).toBeGreaterThanOrEqual(100);
  await shot(page, 'folders-1-registered');

  await page.getByRole('button', { name: "'e2e 새 입력' 이름 변경" }).click();
  await page.getByLabel("'e2e 새 입력'의 새 이름").fill('e2e 입력');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(table).toContainText('e2e 입력');
  // 편집란의 초안도 표 안에 있으므로 저장 후 행 제목이 돌아올 때까지 기다린다.
  await expect(table.getByRole('rowheader', { name: 'e2e 입력', exact: true })).toBeVisible();
  registry = await api<Registry>('/server/inspection-folders');
  expect(registry.items.find((f) => f.id === added?.id)?.name).toBe('e2e 입력');

  await page.getByRole('button', { name: "'e2e 입력' 등록 해제" }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '등록 해제' }).click();
  await expect(page.getByText("'e2e 입력' 등록을 해제했습니다.")).toBeVisible();
  registry = await api<Registry>('/server/inspection-folders');
  expect(registry.items.some((f) => f.id === added?.id)).toBe(false);
});

test('확인 파일이 없어진 복사 폴더는 관리자가 확인해야 다시 쓰고, 처음 번호를 그대로 돌려받는다', async ({
  page,
}) => {
  const mark = join(process.env.MV_E2E_INSPECT_OUT as string, 'modu-vision-folder.txt');
  const first = readFileSync(mark, 'utf8');
  rmSync(mark);
  await page.goto('/admin/folders');
  const row = page.locator('table.folder-table').getByRole('row').filter({ hasText: '검사 보관' });
  await expect(row).toContainText('서버가 넣은 확인 파일(modu-vision-folder.txt)이 없습니다');
  await row.getByRole('button', { name: '복사 폴더 확인' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('먼저 공유 폴더가 연결되어 있는지 확인하고');
  await expect(dialog).toContainText(process.env.MV_E2E_INSPECT_OUT as string);
  await dialog.getByRole('button', { name: '등록한 폴더가 맞음' }).click();
  await expect(page.getByText("'검사 보관'의 복사 폴더를 확인했습니다.")).toBeVisible();
  await expect(row.getByRole('button', { name: '복사 폴더 확인' })).toHaveCount(0);
  expect(readFileSync(mark, 'utf8')).toBe(first);
});

test('등록 성공 안내가 다음 입력이나 거절 사유를 가리지 않는다', async ({ page }) => {
  const root = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  const source = join(root, '안내 확인');
  mkdirSync(source, { recursive: true });
  const list = '/server/inspection-folders';
  const title = '재단 검사';
  const form = page.locator('#folder-name');
  const path = page.locator('#folder-input');
  const add = page.getByRole('button', { name: '등록', exact: true });
  const row = page.locator('.folder-table tbody tr').filter({ hasText: source });
  const success = page.getByText("'재단 검사'를 등록했습니다.", { exact: true });
  const duplicate = page.getByRole('alert').filter({ hasText: '같은 이름의 등록 폴더' });
  const saved = page.getByText("이름을 '표면 검사'로 바꿨습니다.", { exact: true });
  const removed = page.getByText("'표면 검사' 등록을 해제했습니다.", { exact: true });
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/admin/folders');
  try {
    await form.fill(title);
    await path.fill(source);
    await add.click();
    await expect(success).toBeInViewport({ ratio: 1 });
    await form.fill(title);
    expect(await success.count()).toBe(0);
    await path.fill(source);
    await add.click();
    await expect(duplicate).toBeVisible();
    await expect(success).toHaveCount(0);
    await row.getByRole('button', { name: /이름 변경/ }).click();
    await expect(duplicate).toHaveCount(0);
    await row.getByRole('textbox').first().fill('표면 검사');
    await row.getByRole('button', { name: '저장' }).click();
    await expect(saved).toBeInViewport({ ratio: 1 });
    await expect(page.locator('.folder-receipt')).toBeFocused();
    await page.getByRole('button', { name: '목록에서 확인' }).click();
    await expect(row.getByRole('rowheader')).toBeFocused();
    await expect(row).toBeInViewport({ ratio: 1 });
    await row.getByRole('button', { name: /등록 해제/ }).click();
    await expect(page.getByRole('alertdialog')).toBeVisible();
    expect(await saved.count()).toBe(0);
    await page.getByRole('alertdialog').getByRole('button', { name: '등록 해제' }).click();
    await expect(removed).toBeInViewport({ ratio: 1 });
    await expect(page.locator('.folder-receipt')).toBeFocused();
    await expect(row).toHaveCount(0);
    await expect(form).toHaveValue(title);
    await expect(path).toHaveValue(source);
    await add.click();
    await expect(success).toBeInViewport({ ratio: 1 });
    expect(await removed.count()).toBe(0);
  } finally {
    for (const item of (await api<Registry>(list)).items.filter((f) => f.input === source))
      await api(list + '/' + item.id, undefined, 'DELETE');
  }
});

test('변경 직후 다른 곳에서 바꾼 폴더는 현재 목록과 대조해 알린다', async ({ page }) => {
  const root = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  const source = join(root, '등록 대조');
  mkdirSync(source, { recursive: true });
  const list = '/server/inspection-folders';
  const row = page.locator('.folder-table tbody tr').filter({ hasText: source });
  const conflict = page.getByRole('alert').filter({ hasText: '현재 등록 목록과 다릅니다' });
  const jump = page.getByRole('button', { name: '목록에서 확인' });
  const title = '동부 검사대';
  await page.goto('/admin/folders');
  try {
    await page.locator('#folder-name').fill(title);
    await page.locator('#folder-input').fill(source);
    let id = '';
    await page.route('**' + list, async (route) => {
      if (route.request().method() !== 'POST') return route.continue();
      const response = await route.fetch();
      expect(response.status()).toBe(201);
      id = (await response.json()).id;
      await api(list + '/' + id, { name: '현재 검사대' }, 'PATCH');
      await route.fulfill({ response });
    });
    await page.getByRole('button', { name: '등록', exact: true }).click();
    await expect(row.getByRole('rowheader')).toHaveText('현재 검사대');
    await expect(conflict).toBeInViewport();
    await expect(conflict).toContainText(source);
    await expect(page.getByText("'동부 검사대'를 등록했습니다.")).toHaveCount(0);
    await jump.click();
    await expect(row.getByRole('rowheader')).toBeFocused();
    await row.getByRole('button', { name: /이름 변경/ }).click();
    await expect(conflict).toHaveCount(0);
    await row.getByRole('textbox').first().fill('서부 검사대');
    const path = list + '/' + id;
    await page.route('**' + path, async (route) => {
      const response = await route.fetch();
      expect(response.ok()).toBe(true);
      await api(path, undefined, 'DELETE');
      await route.fulfill({ response });
    });
    await row.getByRole('button', { name: '저장' }).click();
    await expect(row).toHaveCount(0);
    await expect(conflict).toContainText(source);
    await expect(conflict).toContainText('서부 검사대');
    await expect(conflict).toContainText('다시 등록하기 전에');
    await expect(page.getByText(/폴더를 추가하려면/)).toHaveCount(0);
    await expect(jump).toHaveCount(0);
    await expect(page.getByText("이름을 '서부 검사대'로 바꿨습니다.")).toHaveCount(0);
    await page.getByRole('button', { name: '상태 새로 고침' }).click();
    await expect(conflict).toHaveCount(0);
  } finally {
    for (const item of (await api<Registry>(list)).items.filter((f) => f.input === source))
      await api(list + '/' + item.id, undefined, 'DELETE');
  }
});

test('같은 폴더의 복사 표시 이름만 바뀌어도 요청한 이름과 현재 이름을 대조한다', async ({
  page,
}) => {
  const root = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  const input = join(root, '보관 대조 원본'),
    output = join(root, '보관 대조 사본');
  for (const path of [input, output]) mkdirSync(path, { recursive: true });
  const list = '/server/inspection-folders';
  const name = '절삭 검사';
  const { id } = await api<{ id: string }>(list, { name, input, output });
  const path = list + '/' + id;
  const row = page.locator('.folder-table tbody tr').filter({ hasText: input });
  try {
    await page.goto('/admin/folders');
    let index = 0;
    for (const requested of ['출하 보관', '']) {
      const current = '검토 사진 ' + ++index;
      await page.route('**' + path, async (route) => {
        const response = await route.fetch();
        expect(response.ok()).toBe(true);
        await api(path, { name, outputName: current }, 'PATCH');
        await route.fulfill({ response });
      });
      await row.getByRole('button', { name: /이름 변경/ }).click();
      await row.getByRole('textbox').nth(1).fill(requested);
      await row.getByRole('button', { name: '저장' }).click();
      await expect(row).toContainText(current);
      const warning = page.getByRole('alert');
      await expect(warning).toContainText('현재 등록 목록과 다릅니다');
      await expect(warning).toContainText(
        '요청한 표시 이름 · ' + (requested || serverFolders.outputFallback(name)),
      );
      await expect(warning).toContainText('현재 표시 이름 · ' + current);
      await expect(warning).toContainText(input);
      await expect(warning).toContainText(output);
      await page.unrouteAll({ behavior: 'wait' });
    }
  } finally {
    await api(path, undefined, 'DELETE');
  }
});

test('해제 직후 같은 이름으로 다른 폴더가 등록되면 해제한 대상과 남은 등록을 구별한다', async ({
  page,
}) => {
  const root = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  const old = join(root, '해제 대상'),
    current = join(root, '새로 등록한 경로');
  for (const path of [old, current]) mkdirSync(path, { recursive: true });
  const list = '/server/inspection-folders';
  const name = '조립 대기';
  const { id } = await api<{ id: string }>(list, { name, input: old });
  const row = page.locator('.folder-table tbody tr').filter({ hasText: name });
  const path = list + '/' + id;
  try {
    await page.goto('/admin/folders');
    await row.getByRole('button', { name: /등록 해제/ }).click();
    await page.route('**' + path, async (route) => {
      expect(route.request().method()).toBe('DELETE');
      const response = await route.fetch();
      expect(response.status()).toBe(204);
      const created = await api<{ id: string }>(list, { name, input: current });
      expect(created.id).not.toBe(id);
      await route.fulfill({ response });
    });
    await page.getByRole('alertdialog').getByRole('button', { name: '등록 해제' }).click();
    await expect(row).toContainText(current);
    const warning = page.getByRole('alert');
    await expect(warning).toContainText('해제한 폴더와 같은 이름의 다른 등록이 있습니다.');
    await expect(warning).toContainText(old);
    await expect(warning).toContainText(name);
    await expect(page.getByText("'조립 대기' 등록을 해제했습니다.")).toHaveCount(0);
    await warning.getByRole('button', { name: '목록에서 확인' }).click();
    await expect(row.getByRole('rowheader')).toBeFocused();
    await expect(row.getByRole('cell').first()).toHaveText(current);
  } finally {
    for (const item of (await api<Registry>(list)).items.filter((f) => f.name === name))
      await api(list + '/' + item.id, undefined, 'DELETE');
  }
});

for (const split of [false, true]) {
  test(
    '해제 직후 복사 표시 이름을 재사용하면 경고한다 · ' +
      (split ? '등록 이름이 다른 행에 남음' : '표시 이름만 남음'),
    async ({ page }) => {
      const root = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
      const original = join(root, '복사 대조 원본');
      const output = join(root, '복사  보관');
      const current = join(root, '복사 보관');
      const added = join(root, '새 원본 대조');
      for (const path of [original, output, current, added]) mkdirSync(path, { recursive: true });
      const list = '/server/inspection-folders';
      const name = '성형 외관',
        outputName = '외관 사진 보관';
      const { id } = await api<{ id: string }>(list, { name, input: original, output, outputName });
      const rows = page.locator('.folder-table tbody tr');
      const path = list + '/' + id;
      try {
        await page.goto('/admin/folders');
        await rows
          .filter({ hasText: original })
          .getByRole('button', { name: /등록 해제/ })
          .click();
        await page.route('**' + path, async (route) => {
          const response = await route.fetch();
          expect(response.status()).toBe(204);
          await api(list, { name: '새 보관 등록', input: added, output: current, outputName });
          if (split) await api(list, { name, input: original });
          await route.fulfill({ response });
        });
        await page.getByRole('alertdialog').getByRole('button', { name: '등록 해제' }).click();
        const destination = rows.filter({ hasText: '새 보관 등록' });
        await expect(destination).toContainText(outputName);
        const warning = page.getByRole('alert');
        await expect(warning).toContainText(
          '같은 표시 이름을 쓰는 다른 판정별 복사 폴더가 있습니다.',
        );
        await expect(warning).toContainText('요청한 표시 이름 · ' + outputName);
        expect(await warning.textContent()).toContain(output);
        expect(await warning.textContent()).toContain('요청한 입력 폴더 · ' + original);
        expect(await warning.textContent()).toContain('요청한 판정별 복사 폴더 · ' + output);
        expect(await destination.getByRole('cell').nth(1).textContent()).toContain(current);
        await expect(page.getByText("'성형 외관' 등록을 해제했습니다.")).toHaveCount(0);
        const jump = warning.getByRole('button', { name: '목록에서 확인' });
        if (split) {
          await expect(warning).toContainText('해제한 폴더와 같은 이름의 다른 등록이 있습니다.');
          await expect(warning).toContainText('여러 등록');
          await expect(jump).toHaveCount(0);
        } else {
          await expect(warning).not.toContainText('해제한 폴더와 같은 이름');
          await jump.click();
          await expect(destination.getByRole('rowheader')).toBeFocused();
        }
      } finally {
        for (const item of (await api<Registry>(list)).items.filter(
          (f) => f.input === original || f.input === added,
        ))
          await api(list + '/' + item.id, undefined, 'DELETE');
      }
    },
  );
}

test('저장한 서버 폴더를 현재 목록과 대조하지 못하면 쓰기를 반복하지 않고 다시 읽는다', async ({
  page,
}) => {
  const root = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  const source = join(root, '저장 확인');
  mkdirSync(source, { recursive: true });
  const list = '/server/inspection-folders';
  const requests: string[] = [];
  const form = page.locator('#folder-name');
  const row = page.locator('.folder-table tbody tr').filter({ hasText: source });
  const add = page.getByRole('button', { name: '등록', exact: true });
  const retry = page.getByRole('button', { name: '다시 시도', exact: true });
  const save = async (action: () => Promise<void>, result: string) => {
    const read = /\/server\/inspection-folders(?:\?.*)?$/;
    await page.route(read, (route) =>
      route.request().method() === 'GET' ? route.abort('connectionreset') : route.continue(),
    );
    const success = page.getByText(result, { exact: true });
    await action();
    await expect(retry).toBeInViewport();
    await expect(page.getByRole('alert')).toContainText('서버에서 요청을 처리했습니다');
    await expect(page.getByRole('alert')).toContainText('서버 폴더 목록을 읽지 못했습니다');
    await expect(add).toBeDisabled();
    await expect(form).toBeDisabled();
    await expect(success).toHaveCount(0);
    await page.unroute(read);
    await retry.click();
    await expect(success).toBeInViewport({ ratio: 1 });
    await expect(page.getByRole('alert')).toHaveCount(0);
  };
  await page.goto('/admin/folders');
  await form.fill('상단 검사');
  await page.locator('#folder-input').fill(source);
  page.on('request', (r) => {
    if (r.url().includes(list) && r.method() !== 'GET') requests.push(r.method());
  });
  try {
    await save(() => add.click(), "'상단 검사'를 등록했습니다.");
    await row.getByRole('button', { name: /이름 변경/ }).click();
    await row.getByRole('textbox').first().fill('상부 검사');
    await save(
      () => row.getByRole('button', { name: '저장' }).click(),
      "이름을 '상부 검사'로 바꿨습니다.",
    );
    await expect(row.getByRole('rowheader')).toHaveText('상부 검사');
    await row.getByRole('button', { name: /등록 해제/ }).click();
    await save(
      () => page.getByRole('alertdialog').getByRole('button', { name: '등록 해제' }).click(),
      "'상부 검사' 등록을 해제했습니다.",
    );
    await expect(row).toHaveCount(0);
    expect(requests).toEqual(['POST', 'PATCH', 'DELETE']);
  } finally {
    for (const item of (await api<Registry>(list)).items.filter((f) => f.input === source))
      await api(list + '/' + item.id, undefined, 'DELETE');
  }
});

test('등록 이름과 판정별 복사 이름이 다른 폴더와 구별되는지 확인한다', async ({ page }) => {
  const root = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  const input = join(root, '겹침 입력'),
    output = join(root, '겹침 사본');
  for (const path of [input, output]) mkdirSync(path, { recursive: true });
  const list = '/server/inspection-folders';
  const original = '소재 1';
  const first = await api<{ id: string }>(list, { name: original, input, output });
  const next = await api<{ id: string }>(list, { name: '소재 2', input, output });
  const fallback = serverFolders.outputFallback(original);
  try {
    await page.goto('/admin/folders');
    const add = page.getByRole('button', { name: '등록', exact: true });
    const name = page.locator('#folder-name');
    const display = page.getByLabel('판정별 복사 폴더 표시 이름 (선택)');
    const error = page.getByRole('alert');
    await page.locator('#folder-input').fill(input);
    await page.locator('#folder-output').fill(output);
    await name.fill(original.normalize('NFD'));
    await add.click();
    await expect(error).toContainText('같은 이름의 등록 폴더');
    await name.fill('소재 3');
    await display.fill(fallback.normalize('NFD'));
    await add.click();
    await expect(error).toContainText('같은 이름의 판정별 복사 폴더');
    await expect(name).toHaveValue('소재 3');
    await expect(display).toHaveValue(fallback.normalize('NFD'));
    await display.clear();
    await expect(error).toHaveCount(0);
    const row = page
      .locator('.folder-table tbody tr')
      .filter({ has: page.getByRole('button', { name: "'소재 2' 등록 해제", exact: true }) });
    await row.getByRole('button', { name: /이름 변경/ }).click();
    await row.getByRole('textbox').nth(1).fill(fallback);
    await row.getByRole('button', { name: '저장' }).click();
    await expect(row.getByRole('alert')).toContainText('같은 이름의 판정별 복사 폴더');
    await row.getByRole('textbox').nth(1).fill('서쪽 보관');
    await row.getByRole('button', { name: '저장' }).click();
    await expect(row).toContainText('서쪽 보관');
    await expect(
      page.getByText("판정별 복사 폴더 표시 이름을 '서쪽 보관'으로 바꿨습니다.", { exact: true }),
    ).toBeVisible();
    await expect(page.getByText("이름을 '소재 2'로 바꿨습니다.", { exact: true })).toHaveCount(0);
    await expect(row).toContainText('사용 가능');
    const registry = await api<Registry>(list);
    expect(registry.items.filter((f) => f.name.startsWith('소재 '))).toHaveLength(2);
    expect(registry.items.find((f) => f.id === next.id)).toMatchObject({ outputName: '서쪽 보관' });
    const edit = row.getByRole('button', { name: /이름 변경/ });
    const save = row.getByRole('button', { name: '저장' });
    await edit.click();
    await save.click();
    await expect(page.getByText('변경한 이름이 없습니다.', { exact: true })).toBeVisible();
    await expect(edit).toBeEnabled();
    await edit.click();
    await row.getByRole('textbox').nth(1).clear();
    await save.click();
    await expect(
      page.getByText(
        "판정별 복사 폴더의 기본 표시 이름 '소재 2 · 판정별 복사 폴더'를 다시 사용합니다.",
        { exact: true },
      ),
    ).toBeVisible();
    await expect(edit).toBeEnabled();
    await edit.click();
    await row.getByRole('textbox').first().fill('소재 4');
    await row.getByRole('textbox').nth(1).fill('동쪽 보관');
    await save.click();
    await expect(
      page.getByText('등록 이름과 판정별 복사 폴더 표시 이름을 바꿨습니다.', { exact: true }),
    ).toBeVisible();
    expect((await api<Registry>(list)).items.find((f) => f.id === next.id)).toMatchObject({
      name: '소재 4',
      outputName: '동쪽 보관',
    });
  } finally {
    for (const id of [first.id, next.id]) await api(list + '/' + id, undefined, 'DELETE');
  }
});

test('이름의 연속 공백과 보이지 않는 문자는 등록과 변경을 막는다', async ({ page }) => {
  await page.goto('/admin/folders');
  const add = page.getByRole('button', { name: '등록', exact: true });
  const name = page.locator('#folder-name');
  const output = page.getByLabel('판정별 복사 폴더 표시 이름 (선택)');
  const root = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  await page.locator('#folder-input').fill(join(root, '수정 입력'));
  await page.locator('#folder-output').fill(join(root, '수정 사본'));
  await name.fill('검사 입력');
  await expect(add).toBeEnabled();
  for (const invalid of [
    '두\n줄',
    '입고  1',
    '\u200b',
    '검\u200b사',
    '\u3164',
    '\u0301',
    '출하\u202e1',
  ]) {
    for (const field of [name, output]) {
      await field.fill(invalid);
      await expect(add).toBeDisabled();
      await expect(page.getByRole('alert')).toContainText('연속 공백');
      await field.fill(field === name ? '검사 입력' : '');
      await expect(add).toBeEnabled();
    }
  }
  const row = page
    .locator('.folder-table tbody tr')
    .filter({ has: page.getByRole('button', { name: "'라인 1 입고' 등록 해제", exact: true }) });
  await row.getByRole('button', { name: /이름 변경/ }).click();
  await row.getByRole('textbox').first().fill('라인  1 입고');
  await expect(row.getByRole('alert')).toContainText('연속 공백');
  await expect(row.getByRole('button', { name: '저장' })).toBeDisabled();
  await row.getByRole('button', { name: '취소' }).click();
  await expect(row).toContainText('라인 1 입고');
});

test('두 이름이 모두 잘못되면 입력란마다 고칠 내용을 따로 알린다', async ({ page }) => {
  await page.goto('/admin/folders');
  const root = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  await page.locator('#folder-input').fill(join(root, '시편'));
  await page.locator('#folder-output').fill(join(root, '보관'));
  const name = page.locator('#folder-name');
  const copy = page.getByLabel('판정별 복사 폴더 표시 이름 (선택)');
  await name.fill('검사기  3');
  await copy.fill('절삭'.repeat(62));
  await expect(page.getByRole('alert')).toHaveCount(2);
  await expect(name).toHaveAccessibleDescription(/연속 공백/);
  await expect(copy).toHaveAccessibleDescription(/120자/);
  await name.fill('검사기 3');
  await expect(page.getByRole('alert')).toHaveCount(1);
  await expect(name).toHaveAccessibleDescription('');
  await expect(copy).toHaveAccessibleDescription(/120자/);
  await expect(page.getByRole('button', { name: '등록', exact: true })).toBeDisabled();
  await copy.clear();
  await expect(page.getByRole('alert')).toHaveCount(0);
  await expect(page.getByRole('button', { name: '등록', exact: true })).toBeEnabled();
});

test('이전 등록의 읽히지 않는 이름은 동작과 해제 창에서 실제 경로로 확인한다', async ({ page }) => {
  // 새 API로는 만들 수 없는 예전 등록을 목록 응답에서만 재현한다.
  const source = process.env.MV_E2E_INSPECT_IN as string;
  const input = join(source, '수집 1'),
    output = join(source, '..', '보관 1');
  await page.route(/\/server\/inspection-folders(?:\?.*)?$/, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    body.items.push({
      id: 'legacy',
      name: '\u200b',
      input,
      output,
      outputName: null,
      issues: { name: '등록 이름의 공백이나 보이지 않는 문자를 확인하십시오.' },
    });
    await route.fulfill({ response, json: body });
  });
  await page.goto('/admin/folders');
  const row = page.locator('.folder-table tbody tr').filter({ hasText: input });
  await expect(row.getByRole('rowheader')).toHaveText('이름 확인 필요');
  const edit = row.getByRole('button', { name: /이름 변경/ });
  const remove = row.getByRole('button', { name: /등록 해제/ });
  for (const action of [edit, remove]) {
    await expect(action).toHaveAccessibleDescription(input + ' ' + output);
  }
  await remove.click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toHaveAccessibleName('이 폴더의 등록을 해제하시겠습니까?');
  await expect(dialog).not.toContainText('이름 확인 필요');
  expect(await dialog.locator('.folder-path').allInnerTexts()).toEqual([input, output]);
  await expect(dialog.getByRole('button', { name: '취소' })).toBeFocused();
  await page.keyboard.press('Escape');
  await edit.click();
  const editName = row.getByRole('textbox').first(),
    editCopy = row.getByRole('textbox').nth(1);
  await expect(editName).toHaveValue('\u200b');
  await editCopy.fill('입'.repeat(121));
  await expect(row.getByRole('alert')).toHaveCount(2);
  await expect(editName).toHaveAccessibleDescription(/연속 공백/);
  await expect(editCopy).toHaveAccessibleDescription(/120자/);
  await expect(row.getByRole('button', { name: '저장' })).toBeDisabled();
  await row.getByRole('button', { name: '취소' }).click();
});

test('등록 해제 확인 창에서 대상의 긴 입력·복사 경로를 원문으로 대조한다', async ({ page }) => {
  const root = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  const input = join(root, '이름  구분', '검사'.repeat(32)),
    output = join(root, '이름  구분', '복사'.repeat(32) + ' ');
  for (const path of [input, output]) mkdirSync(path, { recursive: true });
  const list = '/server/inspection-folders';
  const name = '등록'.repeat(60);
  const { id } = await api<{ id: string }>(list, { name, input, output: output + '/' });
  try {
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.goto('/admin/folders');
    const row = page.locator('.folder-table tbody tr').filter({ hasText: name });
    await row.getByRole('button', { name: /등록 해제/ }).click();
    const dialog = page.getByRole('alertdialog');
    await expect(dialog).toContainText(name);
    await expect(dialog).toContainText('입력 폴더');
    await expect(dialog).toContainText('판정별 복사 폴더');
    const paths = dialog.locator('.folder-path');
    await expect(paths).toHaveCount(2);
    expect(await paths.allInnerTexts()).toEqual([input, output + '/']);
    expect(await dialog.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
    await expect(dialog.getByRole('button', { name: '취소' })).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(row).toContainText('사용 가능');
  } finally {
    await api(list + '/' + id, undefined, 'DELETE');
  }
});

test('붙여 넣은 폴더 이름의 끝을 자르지 않고 등록·변경 한도를 알린다', async ({ page }) => {
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto('/admin/folders');
  const name = page.locator('#folder-name'),
    display = page.getByLabel('판정별 복사 폴더 표시 이름 (선택)');
  const add = page.getByRole('button', { name: '등록', exact: true });
  const input = process.env.MV_E2E_INSPECT_IN as string;
  await page.locator('#folder-input').fill(input);
  await page.locator('#folder-output').fill(join(input, '..', '사본'));
  const tooLong = '가'.repeat(120) + ' 정면';
  await name.fill('길이 확인');
  await page.evaluate((text) => navigator.clipboard.writeText(text), tooLong);
  for (const field of [name, display]) {
    await field.clear();
    await field.focus();
    await page.keyboard.press('Control+v');
    await expect(field).toHaveValue(tooLong);
    await expect(page.getByRole('alert')).toContainText('120자');
    await expect(field).toHaveAttribute('aria-invalid', 'true');
    await expect(add).toBeDisabled();
    await field.fill('가'.repeat(119) + '🔍');
    await expect(field).toHaveValue('가'.repeat(119) + '🔍');
    await expect(add).toBeEnabled();
  }
  const row = page
    .locator('.folder-table tbody tr')
    .filter({ has: page.getByRole('button', { name: "'라인 1 입고' 등록 해제", exact: true }) });
  await row.getByRole('button', { name: /이름 변경/ }).click();
  const edit = row.getByRole('textbox').first();
  await edit.selectText();
  await page.keyboard.press('Control+v');
  await expect(edit).toHaveValue(tooLong);
  await expect(row.getByRole('alert')).toContainText('120자');
  await expect(row.getByRole('button', { name: '저장' })).toBeDisabled();
  await row.getByRole('button', { name: '취소' }).click();
});

test('서버 폴더 경로의 공백과 줄바꿈을 없애 이웃 폴더를 등록하지 않는다', async ({ page }) => {
  const base = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  const path = '/server/inspection-folders';
  const input = join(base, '검사,  두 칸 ');
  const output = join(base, '판정  사본 ');
  for (const folder of [input, output]) {
    mkdirSync(folder, { recursive: true });
    mkdirSync(folder.trimEnd(), { recursive: true });
  }
  await page.goto('/admin/folders');
  const source = page.locator('#folder-input');
  const copy = page.locator('#folder-output');
  const add = page.getByRole('button', { name: '등록', exact: true });
  await page.locator('#folder-name').fill('공백 보존 확인');
  await source.fill(input);
  await expect(add).toBeDisabled();
  await expect(source).toHaveAttribute('aria-invalid', 'true');
  await expect(page.getByRole('alert')).toContainText('공백');
  await source.fill(input + '/');
  await copy.fill(output);
  await expect(add).toBeDisabled();
  await expect(copy).toHaveAttribute('aria-invalid', 'true');
  await copy.fill(output + '\n/');
  await expect(add).toBeDisabled();
  await expect(page.getByRole('alert')).toContainText('한 줄');
  await copy.fill(output + '/');
  await expect(page.getByRole('alert')).toHaveCount(0);
  const added = page.waitForResponse(
    (r) => r.url().endsWith(path) && r.request().method() === 'POST',
  );
  await add.click();
  const reply = await added;
  expect(reply.status()).toBe(201);
  const saved = await reply.json();
  try {
    expect(saved).toMatchObject({ input, output });
    const row = page.locator('.folder-table tbody tr').filter({ hasText: saved.name });
    const cells = row.getByRole('cell');
    await expect(cells.first()).toBeVisible();
    expect(await cells.first().innerText()).toBe(input + '/');
    expect(await cells.nth(1).innerText()).toBe(output + '/');
    await expect(cells.nth(2)).toHaveText('사용 가능');
  } finally {
    await api(path + '/' + saved.id, undefined, 'DELETE');
  }
});

test('줄바꿈과 4,096자가 넘는 경로를 붙여 넣으면 원문을 남기고 등록을 막는다', async ({ page }) => {
  await page.goto('/admin/folders');
  const input = page.locator('#folder-input');
  const output = page.locator('#folder-output');
  const add = page.getByRole('button', { name: '등록', exact: true });
  const root = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  await page.locator('#folder-name').fill('경로 대조');
  await input.fill(root);
  await expect(add).toBeEnabled();
  for (const field of [input, output]) {
    const pasted = root + '/사진\n보관';
    await field.fill(pasted);
    await expect(add).toBeDisabled();
    await expect(field).toHaveValue(pasted);
    await expect(page.getByRole('alert')).toContainText('한 줄');
    const long = root + '/'.repeat(4096 - root.length) + '끝';
    await field.fill(long);
    await expect(field).toHaveValue(long);
    await expect(page.getByRole('alert')).toContainText('4,096자');
    await expect(add).toBeDisabled();
    await field.fill(long.slice(0, -1));
    await expect(add).toBeEnabled();
    await expect(page.getByRole('alert')).toHaveCount(0);
    await field.fill(root);
  }
});

test('허용 경로에 쉼표와 연속 공백이 있어도 실제 경로별로 읽고 복사할 수 있다', async ({
  page,
}) => {
  const base = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  const roots = [join(base, '입력,  앞'), join(base, '입력, 앞'), join(base, '보관')];
  await page.route(/\/server\/inspection-folders(?:\?.*)?$/, async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), roots } });
  });
  await page.goto('/admin/folders');
  const list = page.getByRole('list', { name: '등록할 수 있는 경로' });
  const paths = list.getByRole('listitem');
  await expect(paths).toHaveCount(roots.length);
  expect(await paths.allInnerTexts()).toEqual(roots);
  await expect(page.locator('#folder-input')).toHaveAttribute('placeholder', /허용한 경로/);
});

test('끝 공백 뒤에 빗금을 붙여 등록하다가 응답이 끊겨도 서버 경로와 대조한다', async ({ page }) => {
  const base = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  const path = '/server/inspection-folders';
  const input = join(base, '연결 확인 ');
  mkdirSync(input, { recursive: true });
  await page.goto('/admin/folders');
  const name = page.locator('#folder-name');
  const source = page.locator('#folder-input');
  await name.fill('경로 응답 확인');
  await source.fill(input + '/./');
  await page.route('**' + path, async (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    const response = await route.fetch();
    expect(response.status()).toBe(201);
    await route.abort('connectionreset');
  });
  await source.press('Enter');
  const reload = page.getByRole('button', { name: '목록 다시 읽기', exact: true });
  await expect(reload).toBeVisible();
  await expect(source).toHaveValue(input + '/./');
  const registered = (await api<Registry>(path)).items.filter((row) => row.input === input);
  expect(registered).toHaveLength(1);
  try {
    await page.unrouteAll({ behavior: 'wait' });
    await reload.click();
    await expect(page.getByRole('rowheader', { name: '경로 응답 확인' })).toBeVisible();
    await expect(name).toHaveValue('');
    await expect(source).toHaveValue('');
  } finally {
    await api(path + '/' + registered[0]!.id, undefined, 'DELETE');
  }
});

test('서버 폴더를 고칠 때 오류를 지우고 입력에서 사라진 복사 이름을 보내지 않는다', async ({
  page,
}) => {
  const base = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  const source = join(base, '입력 폴더 확인');
  const output = join(base, '복사 폴더 확인');
  mkdirSync(source, { recursive: true });
  mkdirSync(output, { recursive: true });
  await page.goto('/admin/folders');
  const name = page.locator('#folder-name');
  const add = page.getByRole('button', { name: '등록', exact: true });
  const path = page.locator('#folder-output');
  const display = page.getByLabel('판정별 복사 폴더 표시 이름 (선택)');
  await name.fill('등록 오류 복구');
  await page.locator('#folder-input').fill(source);
  await path.fill(source);
  await add.click();
  await expect(page.getByRole('alert')).toContainText('겹칩니다');
  await path.fill(output);
  await expect(page.getByRole('alert')).toHaveCount(0);
  await display.fill('표시/이름');
  await expect(add).toBeDisabled();
  await expect(page.getByRole('alert')).toContainText('이름');
  await path.clear();
  await expect(display).toHaveCount(0);
  await expect(page.getByRole('alert')).toHaveCount(0);
  const create = page.waitForResponse(
    (r) => r.request().method() === 'POST' && r.url().endsWith('/server/inspection-folders'),
  );
  await add.click();
  const res = await create;
  expect(res.status()).toBe(201);
  expect(res.request().postDataJSON()).toMatchObject({ output: null, outputName: null });
  const item = await res.json();
  expect(item.outputName).toBeNull();
  await expect(page.getByRole('rowheader', { name: '등록 오류 복구' })).toBeVisible();
  await api('/server/inspection-folders/' + item.id, undefined, 'DELETE');
});

test('서버 폴더 편집과 등록 해제는 다른 관리자가 수정한 이름을 덮어쓰지 않는다', async ({
  page,
}) => {
  const base = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  const input = join(base, '동시 등록 입력');
  const output = join(base, '동시 등록 출력');
  mkdirSync(input, { recursive: true });
  mkdirSync(output, { recursive: true });
  const list = '/server/inspection-folders';
  const { id } = await api<{ id: string }>(list, {
    name: '처음 등록',
    input,
    output,
    outputName: '판정 보관',
  });
  const path = list + '/' + id;
  const name = async () => (await api<Registry>(list)).items.find((row) => row.id === id)?.name;
  await page.goto('/admin/folders');
  const row = page.locator('table.folder-table tbody tr').filter({ hasText: input });
  const remove = row.getByRole('button', { name: /등록 해제/ });
  await row.getByRole('button', { name: /이름 변경/ }).click();
  await expect(remove).toBeDisabled();
  await expect(row).toContainText('새 이름');
  await expect(row).toContainText('판정별 복사 폴더 표시 이름');
  const field = row.getByRole('textbox').first();
  const save = row.getByRole('button', { name: '저장' });
  await field.fill('잘못/입력');
  await expect(save).toBeDisabled();
  await expect(row.getByRole('alert')).toContainText('이름');
  await field.fill('편집 중');
  await api(path, { name: '다른 곳의 변경' }, 'PATCH');
  await save.click();
  await expect(row.getByRole('alert')).toContainText('다른 곳에서');
  await expect(field).toHaveValue('편집 중');
  await expect(field).toBeEnabled();
  await expect(field).not.toBeEditable();
  await field.selectText();
  const reload = row.getByRole('button', { name: '목록 다시 읽기' });
  const saveBox = await save.boundingBox();
  const cancelBox = await row.getByRole('button', { name: '취소' }).boundingBox();
  const reloadBox = await reload.boundingBox();
  expect(saveBox!.y).toBe(cancelBox!.y);
  expect(saveBox!.y).toBeGreaterThan(reloadBox!.y + reloadBox!.height);
  await expect(save).toBeDisabled();
  expect(await name()).toBe('다른 곳의 변경');
  await row.getByRole('button', { name: '목록 다시 읽기' }).click();
  await expect(row).toContainText('다른 곳의 변경');
  await expect(remove).toBeEnabled();
  await remove.click();
  await api(path, { name: '최신 이름' }, 'PATCH');
  await page.getByRole('alertdialog').getByRole('button', { name: '등록 해제' }).click();
  await expect(page.getByRole('alert')).toContainText('다른 곳에서');
  expect(await name()).toBe('최신 이름');
  await page.getByRole('button', { name: '목록 다시 읽기' }).click();
  await expect(row).toContainText('최신 이름');
  await remove.click();
  await page.getByRole('alertdialog').getByRole('button', { name: '등록 해제' }).click();
  await expect(row).toHaveCount(0);
  expect(await name()).toBeUndefined();
});

test('서버·프로젝트 목록과 학습 장치를 다시 읽을 수 있고 조회 실패는 빈 상태와 다르다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '오류 복구',
    task: 'classification',
  });
  const cases = [
    ['folders', /\/server\/inspection-folders(?:\?.*)?$/, '서버 폴더'],
    ['storage', /\/server\/disk-usage$/, '저장 공간'],
    ['storage', /\/api\/v2\/projects(?:\?.*)?$/, '프로젝트 목록'],
    ['storage?project=' + id, /\/retention$/, '모델 자동 정리'],
    ['storage?project=' + id, /\/projects\/[^/]+\/disk-usage$/, '저장 공간'],
    ['gpus', /\/server\/gpus(?:\?.*)?$/, 'GPU'],
    ['gpus', /\/server\/queue(?:\?.*)?$/, '대기열'],
  ] as const;
  for (const [path, pattern, area] of cases) {
    await page.route(pattern, (r) => r.abort('connectionreset'));
    await page.goto('/admin/' + path);
    const retry = page.getByRole('button', { name: '다시 시도', exact: true });
    // 앞선 시험이 만든 프로젝트가 백 개를 넘으면 목록이 오는 데 몇 초가 걸린다. 여기서 재는 것은 속도가 아니다.
    await expect(retry, area).toHaveCount(1, { timeout: 30_000 });
    await expect(page.getByRole('alert').filter({ hasText: area }).first()).toBeVisible();
    await expect(page.getByText(/프로젝트가 없습니다/)).toHaveCount(0);
    await page.unroute(pattern);
    await retry.click();
    await expect(retry).toHaveCount(0);
    await expect(page.getByRole('alert').filter({ hasText: area })).toHaveCount(0);
  }
});

test('서버에서 폴더 등록·이름 변경·해제를 끝낸 뒤 응답이 끊기면 목록을 읽을 때까지 재실행을 막는다', async ({
  page,
}) => {
  const root = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  const input = join(root, '응답 중단 확인');
  mkdirSync(input, { recursive: true });
  const list = '/server/inspection-folders';
  const load = async () => (await api<Registry>(list)).items.find((row) => row.input === input);
  const label = page.locator('#folder-name');
  const add = page.getByRole('button', { name: '등록', exact: true });
  const row = page.locator('.folder-table tbody tr').filter({ hasText: input });
  const remove = row.getByRole('button', { name: /등록 해제/ });
  const save = row.getByRole('button', { name: '저장', exact: true });
  const reload = page.getByRole('button', { name: '목록 다시 읽기', exact: true });
  const interrupt = async (method: string, path: string) => {
    await page.route('**' + path, async (route) => {
      if (route.request().method() !== method) return route.continue();
      const response = await route.fetch();
      expect(response.ok()).toBe(true);
      await route.abort('connectionreset');
    });
  };
  await page.goto('/admin/folders');
  await label.fill('응답 확인용');
  await page.locator('#folder-input').fill(input);
  await interrupt('POST', list);
  await add.click();
  await expect(reload).toBeVisible();
  await expect(add).toBeDisabled();
  const original = await load();
  expect(original?.name).toBe('응답 확인용');
  await page.unrouteAll({ behavior: 'wait' });
  await reload.click();
  await expect(row).toContainText('응답 확인용');
  await expect(label).toHaveValue('');
  const path = list + '/' + original?.id;
  await row.getByRole('button', { name: /이름 변경/ }).click();
  const edit = row.getByRole('textbox').first();
  await edit.fill('수정 후');
  await interrupt('PATCH', path);
  await save.click();
  await expect(reload).toBeVisible();
  await expect(edit).toHaveValue('수정 후');
  await expect(save).toBeDisabled();
  expect((await load())?.name).toBe('수정 후');
  await page.unrouteAll({ behavior: 'wait' });
  await reload.click();
  await expect(row).toContainText('수정 후');
  await remove.click();
  await interrupt('DELETE', path);
  await page.getByRole('alertdialog').getByRole('button', { name: '등록 해제' }).click();
  await expect(reload).toBeVisible();
  await expect(remove).toBeDisabled();
  await expect(row).not.toContainText('사용 가능');
  await expect(row).toContainText('상태 미확인');
  expect(await load()).toBeUndefined();
  await page.unrouteAll({ behavior: 'wait' });
  await reload.click();
  await expect(row).toHaveCount(0);
});

test('긴 폴더 이름 옆에서도 사라진 복사 경로의 상태를 읽고 서버 복구를 다시 확인한다', async ({
  page,
}) => {
  const root = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  const base = join(root, '상태 확인');
  const input = join(base, '검사 입력'.repeat(16)),
    output = join(base, '복사 보관'.repeat(16));
  mkdirSync(input, { recursive: true });
  mkdirSync(output, { recursive: true });
  const list = '/server/inspection-folders';
  const name = '측면검사'.repeat(26);
  const folder = await api<{ id: string }>(list, {
    name,
    input,
    output,
    outputName: '판정 보관'.repeat(15),
  });
  const row = page.locator('.folder-table tbody tr').filter({ hasText: name });
  const status = row.getByRole('cell').nth(2);
  const refresh = page.getByRole('button', { name: '상태 새로 고침' });
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/admin/folders');
  await expect(status).toContainText('사용 가능');
  await expect(refresh).toBeEnabled();
  const sourceCell = row.getByRole('cell').first();
  await expect(sourceCell).toHaveText(input);
  expect(await sourceCell.locator('wbr').count()).toBeGreaterThan(1);
  expect(await sourceCell.textContent()).toBe(input);
  const hold = join(base, '임시 보관');
  renameSync(output, hold);
  try {
    await refresh.click();
    await expect(status).toContainText('해당 폴더가 없습니다');
    await expect(status).toContainText('판정별 복사');
    await expect(status).not.toContainText('사용 가능');
    expect(
      await status.evaluate((e) => e.clientWidth / parseFloat(getComputedStyle(e).fontSize)),
    ).toBeGreaterThanOrEqual(9);
    expect(
      await page
        .locator('.folder-table')
        .evaluate((table) => table.parentElement!.scrollWidth - table.parentElement!.clientWidth),
    ).toBeLessThanOrEqual(1);
  } finally {
    renameSync(hold, output);
  }
  const read = /\/server\/inspection-folders(?:\?.*)?$/;
  await page.route(read, (r) => r.abort('connectionreset'));
  await refresh.click();
  await expect(status).toContainText('상태 미확인');
  await expect(status).not.toContainText('해당 폴더가 없습니다');
  await expect(row.getByRole('button', { name: /등록 해제/ })).toBeDisabled();
  await expect(page.locator('#folder-name')).toBeDisabled();
  await page.unroute(read);
  await page.getByRole('button', { name: '다시 시도', exact: true }).click();
  await expect(status).toContainText('사용 가능');
  await expect(row.getByRole('button', { name: /등록 해제/ })).toBeEnabled();
  await api(list + '/' + folder.id, undefined, 'DELETE');
});

test('등록 요청 자체가 도착하지 않으면 목록 복구 후 처음 입력한 값으로 다시 등록할 수 있다', async ({
  page,
}) => {
  const input = join(
    resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..'),
    '전송 실패 확인',
  );
  mkdirSync(input, { recursive: true });
  const list = '/server/inspection-folders';
  const label = page.locator('#folder-name');
  const path = page.locator('#folder-input');
  const add = page.getByRole('button', { name: '등록', exact: true });
  const reload = page.getByRole('button', { name: '목록 다시 읽기' });
  const row = page.locator('.folder-table tbody tr').filter({ hasText: input });
  await page.goto('/admin/folders');
  await label.fill('중단 복구');
  await path.fill(input);
  await page.route('**' + list, (r) => r.abort('connectionreset'));
  await add.click();
  await expect(reload).toBeEnabled();
  await expect(add).toBeDisabled();
  await reload.click();
  await expect(page.getByRole('alert').filter({ hasText: '서버 폴더' })).toBeVisible();
  await expect(add).toBeDisabled();
  await page.unroute('**' + list);
  await page.getByRole('button', { name: '다시 시도', exact: true }).click();
  await expect(add).toBeEnabled();
  await expect(row).toHaveCount(0);
  await expect(label).toHaveValue('중단 복구');
  await expect(path).toHaveValue(input);
  await add.click();
  await expect(row).toContainText('중단 복구');
  const matches = (await api<Registry>(list)).items.filter((x) => x.input === input);
  expect(matches).toHaveLength(1);
  await api(list + '/' + matches[0]!.id, undefined, 'DELETE');
});

test('등록이 많으면 연결이 끊긴 폴더부터 보고 경로와 표시 이름을 찾고 등록란에 바로 간다', async ({
  page,
}) => {
  const base = join(resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..'), '폴더 검색');
  const list = '/server/inspection-folders';
  const ids: string[] = [];
  const gone = join(base, '보관9');
  const moved = join(base, '이동');
  try {
    for (let n = 1; n <= 9; n++) {
      const input = join(base, '소재' + n),
        output = join(base, '보관' + n);
      mkdirSync(input, { recursive: true });
      mkdirSync(output, { recursive: true });
      const row = await api<{ id: string }>(list, {
        name: '폴더 점검 ' + n,
        input,
        output,
        outputName: '결과 모음 ' + n,
      });
      ids.push(row.id);
    }
    renameSync(gone, moved);
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.goto('/admin/folders');
    const rows = page.locator('.folder-table tbody tr');
    await expect(rows.first()).toContainText('폴더 점검 9');
    await expect(rows.first()).toContainText('해당 폴더가 없습니다');
    await expect(rows.first()).toBeInViewport();
    const search = page.getByRole('searchbox', { name: '등록 폴더 찾기' });
    await expect(search).toBeInViewport();
    await expect(page.getByRole('status').filter({ hasText: '확인 필요 1개' })).toBeVisible();
    const issues = page.getByRole('status').filter({ hasText: '확인 필요' });
    await search.fill('폴더 점검 9');
    await expect(issues).toContainText('검색 결과 안에 확인 필요 1개');
    await expect(issues).not.toContainText('검색 결과 밖에');
    for (const [q, n] of [
      ['폴더 점검 1', '1'],
      ['결과 모음 5', '5'],
      ['소재2', '2'],
      ['보관3', '3'],
    ] as const) {
      await search.fill(q.normalize('NFD'));
      await expect(rows).toHaveCount(1);
      await expect(rows).toContainText('폴더 점검 ' + n);
      await expect(issues).not.toContainText('검색 결과 안에');
      expect((await issues.innerText()).match(/확인 필요/g)).toHaveLength(1);
      await expect(
        page.getByRole('status').filter({ hasText: '검색 결과 밖에 확인 필요 1개' }),
      ).toBeVisible();
    }
    await rows.getByRole('button', { name: /이름 변경/ }).click();
    await expect(search).toBeDisabled();
    await rows.getByRole('textbox').first().fill('이름 확인');
    await rows.getByRole('button', { name: '취소', exact: true }).click();
    await expect(search).toHaveValue('보관3'.normalize('NFD'));
    await search.fill('해당 없음');
    await expect(rows).toHaveCount(0);
    await expect(page.getByText('검색 조건에 맞는 폴더가 없습니다.')).toBeInViewport();
    await page.getByRole('button', { name: '전체 보기', exact: true }).click();
    await expect(search).toHaveValue('');
    await expect(search).toBeFocused();
    await expect(rows.first()).toContainText('폴더 점검 9');
    await page.getByRole('button', { name: '폴더 등록으로 이동' }).click();
    await expect(page.locator('#folder-name')).toBeFocused();
    await expect(page.getByText(/등록할 수 있는 경로:/)).toBeInViewport();
    await page.locator('#folder-name').fill('나중에 등록');
    await page.getByRole('button', { name: '등록 목록으로 돌아가기' }).click();
    await expect(search).toBeFocused();
    await expect(search).toBeInViewport();
    await expect(page.locator('#folder-name')).toHaveValue('나중에 등록');
    const last = rows.filter({ hasText: '폴더 점검 8' });
    await last.getByRole('button', { name: /등록 해제/ }).click();
    await api(list + '/' + ids[7], { name: '점검 변경' }, 'PATCH');
    await page
      .getByRole('alertdialog')
      .getByRole('button', { name: '등록 해제', exact: true })
      .click();
    const alert = page.getByRole('alert').filter({ hasText: '다른 곳에서' });
    await expect(alert).toContainText('폴더 점검 8');
    await expect(alert).toBeInViewport({ ratio: 1 });
    await expect(alert).toBeFocused();
    await expect(page.getByText(/확인 필요 1개/)).toHaveCount(0);
    await expect(last.getByRole('button', { name: /등록 해제/ })).toBeDisabled();
    await alert.getByRole('button', { name: '목록 다시 읽기' }).click();
    await expect(rows.filter({ hasText: '점검 변경' })).toHaveCount(1);
    await expect(last).toHaveCount(0);
    await expect(page.locator('#folder-name')).toHaveValue('나중에 등록');
  } finally {
    for (const id of ids) await api(list + '/' + id, undefined, 'DELETE');
  }
});

test('폴더 등록과 이름 변경 및 해제의 저장 공간 부족은 입력을 보존하고 저장 공간을 새 탭에서 연다', async ({
  page,
}) => {
  const base = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  const input = join(base, '저장 공간 확인 입력');
  mkdirSync(input, { recursive: true });
  const list = '/server/inspection-folders';
  const { id } = await api<{ id: string }>(list, { name: '저장 거절 시험', input });
  try {
    await page.goto('/admin/folders');
    const writes: string[] = [];
    await page.route(/\/server\/inspection-folders(?:\/[^?]+)?$/, (r) => {
      const method = r.request().method();
      if (method === 'GET') return r.continue();
      writes.push(method);
      return r.fulfill({ status: 507, json: { code: 'disk_nearly_full', message: '장치 오류' } });
    });
    const check = async () => {
      const alert = page.getByRole('alert').filter({ hasText: '저장 공간이 부족합니다' });
      await expect(alert).toBeInViewport();
      const link = alert.getByRole('link', { name: '저장 공간 확인 (새 탭)' });
      await expect(link).toHaveAttribute('href', '/admin/storage');
      await expect(link).toHaveAttribute('target', '_blank');
      expect(await link.evaluate((a) => a.getClientRects().length)).toBe(1);
      await expect(page.getByText('장치 오류')).toHaveCount(0);
    };
    const field = page.locator('#folder-name');
    await field.fill('등록 보류');
    await page.locator('#folder-input').fill(input);
    await page.getByRole('button', { name: '등록', exact: true }).click();
    await check();
    await expect(field).toHaveValue('등록 보류');
    await field.fill('다시 확인');
    const row = page.locator('.folder-table tbody tr').filter({ hasText: input });
    await row.getByRole('button', { name: /이름 변경/ }).click();
    await row.getByRole('textbox').first().fill('다음 이름');
    await row.getByRole('button', { name: '저장', exact: true }).click();
    await check();
    await expect(row.getByRole('textbox').first()).toHaveValue('다음 이름');
    await row.getByRole('button', { name: '취소', exact: true }).click();
    await row.getByRole('button', { name: /등록 해제/ }).click();
    await page
      .getByRole('alertdialog')
      .getByRole('button', { name: '등록 해제', exact: true })
      .click();
    await check();
    await expect(row).toContainText('저장 거절 시험');
    expect(writes).toEqual(['POST', 'PATCH', 'DELETE']);
  } finally {
    await api(list + '/' + id, undefined, 'DELETE');
  }
});
