import { mkdirSync, mkdtempSync, realpathSync, renameSync, rmSync, symlinkSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import type { FolderRegistry } from '../src/api/generated';
import { admin } from '../src/messages.admin';
import { overview } from '../src/messages.operation';
import { api, call, fixture, shot } from './site-helpers';

const M = admin.allowed;
const REGISTRY = '/server/inspection-folders';

type Registry = {
  roots: string[];
  items: { id: string; name: string; input: string | null }[];
  allowedFolders: {
    id: string | null;
    path: string;
    fixed: boolean;
    writable: boolean;
    pending?: boolean;
  }[];
  grantsReview?: FolderRegistry['grantsReview'];
};

/** 이 시험이 추가한 허용 경로와 그 안의 등록을 지워, 같은 백엔드를 쓰는 다른 시험의 목록을 바꾸지 않는다. */
async function cleanUp(paths: string[]) {
  const registry = await api<Registry>(REGISTRY);
  for (const item of registry.items)
    if (item.input && paths.some((p) => item.input!.startsWith(p + '/'))) {
      const reply = await call<{ code?: string; details?: { copies: string } }>(
        `${REGISTRY}/${item.id}`,
        { method: 'DELETE' },
      );
      // 시험이 도중에 멈춰 사본이 남은 등록도 해제한다. 남겨 두면 뒤의 시험이 이 폴더를 고른다
      if (reply.body?.code === 'withdrawn_copies_remain')
        await api(`${REGISTRY}/${item.id}/release`, {
          password: process.env.MV_E2E_FOLDER_PASSWORD!,
          statement: '시험이 만든 사본입니다.',
          copies: reply.body.details!.copies,
        });
      else expect(reply.status).toBeLessThan(400);
    }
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
      page.getByRole('alert').filter({ hasText: admin.folders.outsideAllowed }),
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
    await expect(card(page).locator('[data-remove]:focus, #allowed-folder-path:focus')).toHaveCount(
      1,
    );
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

test('변경할 수 없는 접속에는 입력란 대신 관리자 로그인이 필요하다고 안내한다', async ({
  page,
}) => {
  await page.route('**/api/v2/server/inspection-folders*', async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), changeable: false } });
  });
  await page.goto('/admin/folders');
  await expect(page.getByText(admin.folders.readOnly)).toBeVisible();
  await expect(page.locator('table.folder-table')).toContainText('라인 1 입고');
  await expect(card(page).getByRole('table')).toBeVisible();
  await expect(page.getByLabel(M.password)).toHaveCount(0);
  await expect(page.getByRole('heading', { name: admin.folders.addTitle })).toHaveCount(0);
  for (const button of await page.getByRole('button', { name: /이름 변경|등록 해제/ }).all())
    await expect(button).toBeDisabled();
});

test('등록 해제: 합격을 거둔 사진의 사본이 남아 있으면 목록과 함께 거절하고, 비밀번호와 처리 내용을 적어 해제해도 운영 현황에는 꺼냈다고 기록할 때까지 남는다', async ({
  page,
}) => {
  const W = admin.folders.withdrawn;
  const N = overview.passCopy;
  const name = 'e2e 사본 남은 폴더';
  const share = realpathSync(mkdtempSync(join(tmpdir(), 'mv-allowed-')));
  for (const sub of ['입고', '출력']) mkdirSync(join(share, sub));
  try {
    await page.goto('/admin/folders');
    await allow(page, share);
    await expect(card(page).getByRole('status')).toContainText(M.addedNotice(share, true));
    await api(REGISTRY, { name, input: join(share, '입고'), output: join(share, '출력') });
    const project = await api<{ id: string }>('/projects', {
      name: 'e2e 거둔 합격의 사본',
      task: 'classification',
    });
    const left = async (n: number) =>
      JSON.parse(await fixture('withdrawn_copy_fixture', project.id, name, String(n))) as {
        file: string;
        name: string;
      };
    const first = await left(1);
    renameSync(join(share, '출력'), join(share, '연결 끊김')); // 공유 폴더의 연결이 끊겼다

    await page.reload();
    const row = page.locator('table.folder-table').getByRole('row').filter({ hasText: name });
    await row.getByRole('button', { name: admin.folders.removeAria(name) }).click();
    await page
      .getByRole('alertdialog')
      .getByRole('button', { name: admin.folders.removeYes, exact: true })
      .click();
    const refusal = page.getByRole('alert').filter({ hasText: W.title(name, 1) });
    await expect(refusal).toContainText('e2e 거둔 합격의 사본');
    await expect(refusal).toContainText(first.file);
    await expect(refusal.getByRole('link')).toHaveAttribute(
      'href',
      new RegExp(`/p/${project.id}/operate/inspect/c{32}$`),
    );
    await expect(refusal.getByLabel(W.password)).toHaveAttribute('type', 'password');
    const submit = page.getByRole('button', { name: W.submit, exact: true });
    await expect(submit).toBeDisabled();
    await shot(page, 'withdrawn-copies-1-refused');

    // 비밀번호가 틀리면 등록이 남는다
    await page.getByLabel(W.statement).fill('현장에서 파일을 꺼내 재검 구역에 두었습니다.');
    await refusal.getByLabel(W.password).fill('wrong-password-1');
    await submit.click();
    await expect(page.getByText('비밀번호가 맞지 않습니다')).toBeVisible();

    // 그사이 사본이 늘었으면 본 목록이 아니므로 다시 확인하게 한다
    const second = await left(2);
    await refusal.getByLabel(W.password).fill(process.env.MV_E2E_FOLDER_PASSWORD!);
    await submit.click();
    const changed = page.getByRole('alert').filter({ hasText: W.title(name, 2) });
    await expect(changed).toContainText(W.changed);
    await expect(changed).toContainText(second.file);
    expect((await api<Registry>(REGISTRY)).items.map((item) => item.name)).toContain(name);
    await changed.getByLabel(W.password).fill(process.env.MV_E2E_FOLDER_PASSWORD!);
    await submit.click();
    await expect(page.getByText(admin.folders.removed(name))).toBeVisible();
    expect((await api<Registry>(REGISTRY)).items.map((item) => item.name)).not.toContain(name);

    // 해제는 프로젝트의 기록을 대신하지 않는다. 폴더와 파일이 그대로 보인다
    await page.goto(`/p/${project.id}/operate`);
    const notice = page.getByRole('group', { name: N.title });
    await expect(notice).toContainText(N.released(2));
    await expect(notice).toContainText(N.file(join(share, '출력'), first.file));
    await shot(page, 'withdrawn-copies-2-notice');
    await notice
      .getByRole('listitem')
      .filter({ hasText: first.file })
      .getByRole('button', { name: N.acknowledgeRemoval })
      .click();
    await notice.getByLabel(N.noteLabel).fill('합격 폴더에서 꺼냈습니다.');
    await notice.getByRole('button', { name: N.submit, exact: true }).click();
    await expect(notice.getByText(N.removalRequired)).toBeVisible();
    await notice.getByLabel(N.removalLabel).check();
    await notice.getByRole('button', { name: N.submit, exact: true }).click();
    await expect(notice).toContainText(N.released(1));
    await expect(notice).not.toContainText(first.file);
    await expect(notice).toContainText(second.file);
  } finally {
    await cleanUp([share]);
    rmSync(share, { recursive: true, force: true });
  }
});

test('운영 현황: 사본을 넣었던 폴더가 아닌 폴더가 연결되어 있으면 그렇게 알리고, 확인했다고 기록하는 버튼을 주지 않는다', async ({
  page,
}) => {
  const N = overview.passCopy;
  const name = 'e2e 바뀐 복사 폴더';
  const share = realpathSync(mkdtempSync(join(tmpdir(), 'mv-allowed-')));
  for (const sub of ['입고', '출력']) mkdirSync(join(share, sub));
  try {
    await page.goto('/admin/folders');
    await allow(page, share);
    await expect(card(page).getByRole('status')).toContainText(M.addedNotice(share, true));
    const { id } = await api<{ id: string }>(REGISTRY, {
      name,
      input: join(share, '입고'),
      output: join(share, '출력'),
    });
    const project = await api<{ id: string }>('/projects', {
      name: 'e2e 바뀐 복사 폴더의 사본',
      task: 'classification',
    });
    const { file } = JSON.parse(
      await fixture('withdrawn_copy_fixture', project.id, name, '1', 'output_changed'),
    ) as { file: string };

    await page.goto(`/p/${project.id}/operate`);
    const notice = page.getByRole('group', { name: N.titleWaiting });
    await expect(notice).toContainText(N.waiting(1));
    await expect(notice).toContainText(N.folderChanged(1));
    const item = notice.getByRole('listitem');
    await expect(item).toContainText(N.stateFolderChanged);
    await expect(item).toContainText(name);
    await expect(notice.getByRole('button')).toHaveCount(0);
    await shot(page, 'withdrawn-copies-3-other-folder');

    // 화면을 거치지 않아도 기록할 수 없다
    const refused = await call<{ code: string }>(
      `/projects/${project.id}/operations-status/pass-copies/acknowledge`,
      {
        method: 'POST',
        json: { items: [{ run: 'c'.repeat(32), photoId: 1 }], note: '확인함', removed: true },
      },
    );
    expect([refused.status, refused.body.code]).toEqual([409, 'pass_copy_changed']);

    // 원래 폴더를 되살릴 수 없으면 비밀번호와 처리 내용을 적은 등록 해제만 남는다
    const kept = await call<{ code: string; details: { copies: string } }>(`${REGISTRY}/${id}`, {
      method: 'DELETE',
    });
    expect([kept.status, kept.body.code]).toEqual([409, 'withdrawn_copies_remain']);
    await api(`${REGISTRY}/${id}/release`, {
      password: process.env.MV_E2E_FOLDER_PASSWORD!,
      statement: '부품을 찾아 재검 구역에 두었습니다.',
      copies: kept.body.details.copies,
    });
    await page.reload();
    const left = page.getByRole('group', { name: N.title });
    await expect(left).toContainText(N.released(1));
    await expect(left).toContainText(file);
  } finally {
    await cleanUp([share]);
    rmSync(share, { recursive: true, force: true });
  }
});

test('등록할 수 있는 경로: 업그레이드·복원 뒤에 유지한 수와 승인 대기로 바꾼 수를 까닭과 함께 알린다', async ({
  page,
}) => {
  const at = '2026-12-22T08:00:00Z';
  let pending = false;
  let review: Registry['grantsReview'] = { at, result: 'kept', kept: 3, waiting: 0 };
  await page.route(/\/server\/inspection-folders(\?.*)?$/, async (route) => {
    const reply = await route.fetch();
    const body = (await reply.json()) as Registry;
    if (pending)
      body.allowedFolders.push({
        id: 'x',
        path: '/srv/vision/line1',
        fixed: false,
        writable: false,
        pending,
      });
    await route.fulfill({ response: reply, json: { ...body, grantsReview: review } });
  });
  await page.goto('/admin/folders');
  await expect(card(page)).toContainText('허용 유지 3개, 승인 대기 0개');
  await expect(card(page)).toContainText('업그레이드한 뒤에도 그대로 사용합니다');
  await expect(card(page)).not.toContainText(M.reviewWaiting);
  await shot(page, 'allowed-folders-3-kept');

  pending = true;
  review = { at, result: 'copied', kept: 0, waiting: 1 };
  await page.reload();
  await expect(card(page)).toContainText('허용 유지 0개, 승인 대기 1개');
  await expect(card(page)).toContainText('허용 경로를 승인한 데이터 폴더가 아니어서');
  await expect(card(page)).toContainText(M.reviewWaiting);
  await shot(page, 'allowed-folders-4-waiting');
});
