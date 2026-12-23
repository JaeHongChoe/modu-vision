import { mkdirSync, mkdtempSync, realpathSync, rmSync, symlinkSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { admin } from '../src/messages.admin';
import { api, call, shot } from './site-helpers';

const M = admin.allowed;
const REGISTRY = '/server/inspection-folders';

type Registry = {
  roots: string[];
  items: { id: string; name: string; input: string | null }[];
  allowedFolders: { id: string | null; path: string; fixed: boolean; writable: boolean }[];
};

/** 이 시험이 추가한 허용 경로와 그 안의 등록을 지워, 같은 백엔드를 쓰는 다른 시험의 목록을 바꾸지 않는다. */
async function cleanUp(paths: string[]) {
  const registry = await api<Registry>(REGISTRY);
  for (const item of registry.items)
    if (item.input && paths.some((p) => item.input!.startsWith(p + '/')))
      await api(`${REGISTRY}/${item.id}`, undefined, 'DELETE');
  for (const row of registry.allowedFolders)
    if (row.id && paths.includes(row.path))
      await api(`${REGISTRY}/roots/${row.id}`, undefined, 'DELETE');
}

function card(page: Page) {
  return page
    .locator('.card')
    .filter({ has: page.getByRole('heading', { level: 2, name: M.title, exact: true }) });
}

async function allow(page: Page, path: string) {
  await card(page).getByLabel(M.path).fill(path);
  await card(page).getByLabel(M.password).fill(process.env.MV_E2E_FOLDER_PASSWORD!);
  await card(page).getByRole('button', { name: M.add, exact: true }).click();
}

test('등록할 수 있는 경로: 화면에서 추가하면 다시 시작 없이 그 안의 폴더를 등록하고, 쓰는 등록이 있으면 목록과 함께 해제를 거절한다', async ({
  page,
}) => {
  // 데이터 폴더와 설치 설정의 경로(시험 임시 폴더) 밖의 형제 폴더
  const share = realpathSync(mkdtempSync(join(tmpdir(), 'mv-allowed-')));
  mkdirSync(join(share, '입고'));
  try {
    await page.goto('/admin/folders');
    const allowed = card(page);
    await expect(allowed).toBeVisible();
    // 설치 설정의 경로는 고정으로 보이고 해제 단추가 없다
    const fixed = (await api<Registry>(REGISTRY)).allowedFolders.find((row) => row.fixed)!;
    const fixedRow = allowed.getByRole('row').filter({ hasText: fixed.path });
    await expect(fixedRow).toContainText(M.fixed);
    await expect(fixedRow).toContainText(M.fixedAction);
    await expect(fixedRow.getByRole('button')).toHaveCount(0);
    await expect(allowed.getByLabel(M.password)).toHaveAttribute('type', 'password');

    // 추가하기 전에는 그 안의 폴더를 등록할 수 없다
    await page.getByLabel('이름', { exact: true }).fill('e2e 허용 입고');
    await page.getByLabel('입력 폴더 경로').fill(join(share, '입고'));
    await page.getByRole('button', { name: '등록', exact: true }).click();
    await expect(
      page.getByRole('alert').filter({ hasText: '허용한 경로 안의 폴더' }),
    ).toBeVisible();

    await allow(page, share);
    await expect(allowed.getByRole('status')).toContainText(M.addedNotice(share, true));
    const row = allowed.getByRole('row').filter({ hasText: share });
    await expect(row).toContainText(M.ok);
    await expect(row).toContainText('admin');
    let registry = await api<Registry>(REGISTRY);
    expect(registry.roots).toContain(share);

    // 같은 서버 프로세스에서 바로 등록된다
    await page.getByRole('button', { name: '등록', exact: true }).click();
    await expect(page.getByText(admin.folders.added('e2e 허용 입고'))).toBeVisible();
    await shot(page, 'allowed-folders-1-added');

    // 이 경로를 쓰는 등록이 있으면 해제를 거절하고 무엇이 쓰는지 보인다
    await row.getByRole('button', { name: M.removeAria(share) }).click();
    const dialog = page.getByRole('alertdialog');
    await expect(dialog).toContainText(M.removeBody);
    await dialog.getByRole('button', { name: M.removeYes, exact: true }).click();
    const refusal = allowed.getByRole('alert');
    await expect(refusal).toContainText(M.inUseTitle);
    await expect(refusal).toContainText(M.inUseFolders);
    await expect(refusal).toContainText('e2e 허용 입고');
    await expect(refusal).toContainText(M.inUseNext);
    await shot(page, 'allowed-folders-2-in-use');
    registry = await api<Registry>(REGISTRY);
    expect(registry.roots).toContain(share);

    // 등록을 해제하면 허용도 해제할 수 있고, 그 뒤의 등록은 바로 거절된다
    const folder = registry.items.find((item) => item.name === 'e2e 허용 입고')!;
    await api(`${REGISTRY}/${folder.id}`, undefined, 'DELETE');
    await page.reload();
    await card(page)
      .getByRole('row')
      .filter({ hasText: share })
      .getByRole('button', { name: M.removeAria(share) })
      .click();
    await page
      .getByRole('alertdialog')
      .getByRole('button', { name: M.removeYes, exact: true })
      .click();
    await expect(card(page).getByRole('status')).toContainText(M.removed(share));
    await expect(card(page).getByRole('row').filter({ hasText: share })).toHaveCount(0);
    const again = await call(REGISTRY, {
      method: 'POST',
      json: { name: 'e2e 허용 입고', input: join(share, '입고') },
    });
    expect(again.status).toBe(422);
  } finally {
    await cleanUp([share]);
    rmSync(share, { recursive: true, force: true });
  }
});

test('등록할 수 있는 경로: 위험하거나 겹치는 경로는 서버가 까닭과 함께 거절하고, 링크는 실제 경로로 저장한다', async ({
  page,
}) => {
  const base = realpathSync(mkdtempSync(join(tmpdir(), 'mv-allowed-')));
  const real = join(base, '실제');
  mkdirSync(real);
  symlinkSync(real, join(base, '바로가기'));
  try {
    await page.goto('/admin/folders');
    const allowed = card(page);
    const fixed = (await api<Registry>(REGISTRY)).allowedFolders.find((row) => row.fixed)!;
    for (const [path, reason] of [
      ['/etc', '운영체제 폴더'],
      ['/tmp', '최상위 폴더'],
      [join(base, '없는 폴더'), '서버에 해당 폴더가 없습니다'],
      [process.env.MV_E2E_TMP!, '제품의 데이터 폴더'],
      [fixed.path, '이미 허용한 경로'],
    ] as const) {
      await allow(page, path);
      await expect(allowed.getByRole('alert')).toContainText(reason);
    }
    // 앞뒤 공백은 보내기 전에 막는다
    await allowed.getByLabel(M.path).fill(real + ' ');
    await expect(allowed.getByRole('button', { name: M.add, exact: true })).toBeDisabled();
    await expect(allowed.getByRole('alert')).toContainText(admin.folders.pathSpace);

    await allow(page, join(base, '바로가기'));
    await expect(allowed.getByRole('status')).toContainText(
      M.resolved(join(base, '바로가기'), real),
    );
    await expect(allowed.getByRole('row').filter({ hasText: real })).toBeVisible();
    const registry = await api<Registry>(REGISTRY);
    expect(registry.roots).toContain(real);
    expect(registry.roots).not.toContain(join(base, '바로가기'));
    // 이미 허용한 경로 안은 따로 허용할 필요가 없고, 포함하면 범위를 넓히므로 거절한다
    mkdirSync(join(real, '하위'));
    await allow(page, join(real, '하위'));
    await expect(allowed.getByRole('alert')).toContainText('이미 허용한 경로');
    await allow(page, base);
    await expect(allowed.getByRole('alert')).toContainText('허용 범위를 넓히게 됩니다');
  } finally {
    await cleanUp([real, base]);
    rmSync(base, { recursive: true, force: true });
  }
});
