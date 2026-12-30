import { expect, test } from '@playwright/test';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import type { InspectionRun } from '../src/api/inspection';
import { partImage } from './images';
import { api, switchableRoute, trainFast, until, upload } from './site-helpers';

test('운영 현황은 미판정 파일을 재검과 구별하고 보관과 삭제 뒤에도 조회 당시 내역을 보인다', async ({
  page,
}) => {
  test.setTimeout(300_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '중지한 검사 확인',
    task: 'classification',
    normalLabel: '양품',
  });
  await upload(
    id,
    Array.from({ length: 20 }, (_, i) => ({
      name: i + '.png',
      path: (i < 10 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(i + 10, i >= 10),
    })),
  );
  const model = await trainFast(id);
  const base = '/projects/' + id;
  const selected = base + '/models/' + model;
  await api(selected + '/active', { reason: '판정 대기와 중지 내역 대조' }, 'PUT');
  const folder = '미판정 대조';
  const input = mkdtempSync(join(dirname(process.env.MV_E2E_INSPECT_IN!), 'op-queue-'));
  const registry = '/server/inspection-folders';
  let registration: string | undefined;
  let live: string | undefined;
  const home = '/p/' + id + '/operate';
  const todo = page.getByRole('region', { name: '지금 할 일' });
  const inputs = page.getByRole('region', { name: '입력' });
  const row = inputs.getByRole('listitem').filter({ hasText: folder });
  const list = '**/projects/' + id + '/inspections?archive=available';
  const deleted = '**/projects/' + id + '/inspections?archive=deleted';
  const stop = async (path: string) => {
    await api(path + '/cancel', {});
    const result = await until(
      '감시 중지',
      () => api<InspectionRun>(path),
      (r) => r.state === 'aborted',
    );
    live = undefined;
    return result;
  };
  try {
    registration = (await api<{ id: string }>(registry, { name: folder, input })).id;
    // 파일이 들어와도 안정화를 기다리는 동안은 판정 기록이 없다.
    const watch = await api<{ id: string }>(selected + '/inspections/watch', {
      folder,
      quietSeconds: 300,
    });
    const path = base + '/inspections/' + watch.id;
    live = path;
    const read = () => api<InspectionRun>(path);
    await until('실시간 검사', read, (r) => r.state === 'running' && r.queueLength === 0);
    await page.goto(home);
    await expect(row).toBeVisible();
    await expect(row).toContainText('대기 중인 파일 0개');
    for (const n of [1, 2]) writeFileSync(join(input, n + '.png'), partImage(90 + n, false));
    const waiting = await until('판정 대기', read, (r) => r.queueLength === 2);
    expect(waiting.total).toBe(0);
    expect(waiting.reviewCount).toBe(0);
    await expect(row).toContainText('대기 중인 파일 2개');
    await expect(row).toContainText('오늘 판정 기록 없음');
    await expect(row).not.toContainText('오늘 받은 사진 없음');
    await expect(todo).not.toContainText('확인할 사진이 없습니다');

    const setList = await switchableRoute(page, list);
    setList(async (route) => {
      const response = await route.fetch();
      const body = await response.json();
      delete body.items[0].queueLength;
      await route.fulfill({ response, json: body });
    });
    await page.reload();
    await expect(row).toContainText('대기 중인 파일 수 미확인');
    await expect(row).not.toContainText('파일 0개');
    setList();
    const ended = await stop(path);
    expect(ended.queueLength).toBe(2);
    expect(ended.processed).toBe(0);
    const number = watch.id.slice(0, 6);
    const open = todo.getByRole('link', { name: '검사 기록 보기 · 검사 번호 ' + number });
    for (const archived of [false, true]) {
      if (archived) await api(path + '/archive', {});
      await page.goto(home);
      await expect(inputs).toContainText('실행 중인 실시간 검사가 없습니다.');
      await expect(todo).not.toContainText('확인할 사진이 없습니다');
      await expect(todo).toContainText('판정하지 않은 파일 2개');
      await expect(todo).toContainText('다시 검사하십시오.');
      if (archived) await expect(todo).toContainText('보관함');
      await expect(open).toHaveAttribute('href', home + '/inspect/' + watch.id);
      await open.click();
      await expect(page.locator('.inspection .lead')).toContainText('판정하지 않은 파일 2개');
    }
    // 실제 보관 기록에 손상된 수량과 여러 쪽의 과거 항목을 더해 확인한다.
    setList(async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const older = Array.from({ length: 7 }, (_, i) => ({
        ...ended,
        id: 'a' + String(i).padStart(5, '0') + 'b'.repeat(26),
        createdAt: new Date(Date.now() - (i + 1) * 86400000).toISOString(),
        state: i === 0 ? 'failed' : 'aborted',
        watch: null,
        folder: i === 0 ? '폴더'.repeat(50) : '폴더 ' + (i + 1),
        reviewCount: i === 1 ? null : i === 3 ? 1 : 0,
        total: 30,
        processed: i === 0 ? 31 : 24 - i,
        trial: i === 5,
      }));
      await route.fulfill({ response, json: { ...data, items: [...data.items, ...older] } });
    });
    await page.goto(home);
    await expect(todo).toContainText('일부 검사의 재검 장수를 확인할 수 없습니다.');
    await expect(todo).toContainText('재검 1장');
    await expect(todo).toContainText('장수를 확인한 검사만 합산했습니다.');
    await expect(todo.getByRole('link', { name: '검사 목록 보기' })).toHaveAttribute(
      'href',
      home + '/inspect',
    );
    const group = todo.getByRole('group', { name: '검사 당시 미처리 내역' });
    await expect(group).toContainText('판정하지 않은 파일 2개');
    await expect(group).toContainText('보관함');
    await expect(group).toContainText('접수 ');
    await group.getByText('다른 미처리 내역 7건 보기').click();
    await expect(group).toContainText('미처리 수량 미확인');
    await expect(group).toContainText('처리하지 못한 사진 7장');
    await expect(group).not.toContainText('처리하지 못한 사진 -');
    await expect(group.getByRole('link')).toHaveCount(6);
    const previous = group.getByRole('button', { name: '이전 쪽' });
    const next = group.getByRole('button', { name: '다음 쪽' });
    await expect(previous).toBeDisabled();
    await expect(group).toContainText('1 / 2쪽');
    const links = group.getByRole('link');
    const xs = await links.evaluateAll((elements) =>
      elements.map((el) => el.getBoundingClientRect().right),
    );
    expect(Math.max(...xs) - Math.min(...xs)).toBeLessThan(2);
    await next.click();
    await expect(group).toContainText('2 / 2쪽');
    await expect(group).toContainText('비운영 검사');
    await expect(links).toHaveCount(3);
    await expect(links.last()).toHaveAttribute('href', home + '/inspect/a00005' + 'b'.repeat(26));
    await expect(next).toBeDisabled();
    await previous.click();
    await expect(group).toContainText('1 / 2쪽');
    await page.unrouteAll({ behavior: 'wait' });
    await page.goto(home);
    await expect(todo).toContainText('판정하지 않은 파일 2개');
    await expect(todo).not.toContainText('다른 미처리 내역');
    await api(path, undefined, 'DELETE');
    await page.goto(home);
    await expect(todo).toContainText('삭제됨');
    await expect(todo).toContainText('검사 번호 ' + number);
    await expect(todo).toContainText('판정하지 않은 파일 2개');
    await expect(todo).toContainText('백업');
    await expect(todo).not.toContainText('확인할 사진이 없습니다');
    await expect(open).toHaveCount(0);
    await page.route(deleted, (route) => route.abort('connectionreset'));
    await page.reload();
    await expect(todo).toContainText('삭제한 검사의 미처리 내역을 확인하지 못했습니다.');
    await expect(todo).not.toContainText('확인할 사진이 없습니다');
    // 화면도 같은 목록을 스스로 다시 읽는다. 그때마다 단추가 바뀌고, 연결이 돌아온 뒤에는 누르기 전에 내용이 먼저 올 수 있다.
    // 그래서 끊긴 동안에 단추가 목록을 다시 묻는지 보고, 이어진 뒤에는 어느 쪽이 읽었든 내용이 돌아오는지 본다.
    const retry = todo.getByRole('button', { name: '다시 시도' });
    await expect(async () => {
      await Promise.all([
        page.waitForRequest(deleted, { timeout: 3000 }),
        retry.click({ timeout: 3000 }),
      ]);
    }).toPass({ timeout: 30_000 });
    await expect(todo).toContainText('삭제한 검사의 미처리 내역을 확인하지 못했습니다.');
    await page.unroute(deleted);
    await expect(async () => {
      if (await retry.isVisible()) await retry.click({ timeout: 3000 });
      await expect(todo).toContainText('판정하지 않은 파일 2개', { timeout: 3000 });
    }).toPass({ timeout: 20_000 });
    await expect(retry).toHaveCount(0);
  } finally {
    if (live) await stop(live);
    if (registration) await api(registry + '/' + registration, undefined, 'DELETE');
    rmSync(input, { recursive: true, force: true });
  }
});
