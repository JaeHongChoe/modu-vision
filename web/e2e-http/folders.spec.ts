import { mkdirSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { expect, test } from '@playwright/test';
import { api, shot } from './site-helpers';

type Registry = {
  roots: string[];
  items: { id: string; name: string; input: string | null; output: string | null }[];
};

/** 관리 · 감시 폴더를 진짜 백엔드의 등록 API로 걷는다. 폴더는 시험 임시 폴더 안에 만든다. */
test('감시 폴더: 기존 설정을 이관해 보이고, 새 폴더를 등록·이름 변경·해제하면 서버 등록이 같다', async ({
  page,
}) => {
  const root = resolve(process.env.MV_E2E_INSPECT_IN as string, '..', '..');
  const fresh = join(root, 'folders-e2e', '새 입력');
  mkdirSync(fresh, { recursive: true });

  await page.goto('/admin/folders');
  await expect(page.getByRole('heading', { level: 1, name: '감시 폴더' })).toBeVisible();
  const table = page.locator('table.folder-table');
  // 설치 설정(MODU_INSPECTION_FOLDERS)의 이름이 이관되어 보인다
  await expect(table).toContainText('라인 1 입고');
  await expect(table).toContainText('검사 보관');
  await expect(page.getByText(`등록할 수 있는 경로: ${root}`)).toBeVisible();

  // 허용 경로 밖은 서버가 거절한다
  await page.getByLabel('이름', { exact: true }).fill('e2e 새 입력');
  await page.getByLabel('입력 폴더 경로').fill('/etc');
  await page.getByRole('button', { name: '등록', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('허용한 경로 안의 폴더');

  await page.getByLabel('입력 폴더 경로').fill(fresh);
  await page.getByRole('button', { name: '등록', exact: true }).click();
  await expect(page.getByText("'e2e 새 입력'을(를) 등록했습니다.")).toBeVisible();
  let registry = await api<Registry>('/server/inspection-folders');
  const added = registry.items.find((f) => f.name === 'e2e 새 입력');
  expect(added?.input).toBe(fresh);
  await shot(page, 'folders-1-registered');

  await page.getByRole('button', { name: "'e2e 새 입력' 이름 변경" }).click();
  await page.getByLabel("'e2e 새 입력'의 새 이름").fill('e2e 입력');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(table).toContainText('e2e 입력');
  registry = await api<Registry>('/server/inspection-folders');
  expect(registry.items.find((f) => f.id === added?.id)?.name).toBe('e2e 입력');

  await page.getByRole('button', { name: "'e2e 입력' 등록 해제" }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '등록 해제' }).click();
  await expect(page.getByText("'e2e 입력' 등록을 해제했습니다.")).toBeVisible();
  registry = await api<Registry>('/server/inspection-folders');
  expect(registry.items.some((f) => f.id === added?.id)).toBe(false);
});
