import { expect, type Browser, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';

/** 팀 서버에서 두 사람이 함께 일하는 시험의 공통 도구. 계정과 비밀번호는 실행할 때마다 새로 만든다. */
export const shot = async (page: Page, name: string) => {
  const dir = process.env.MV_LABELASK_SHOTS;
  if (dir) await page.screenshot({ path: `${dir}/${name}.png` });
};

export async function send(
  page: Page,
  path: string,
  method = 'GET',
  body?: object,
  headers: Record<string, string> = {},
) {
  return page.evaluate(
    async ({ path, method, body, headers }) => {
      const csrf = document.cookie.split('; ').find((part) => part.startsWith('__Host-mv-csrf='));
      const response = await fetch(path.startsWith('/api/') ? path : '/api/v2' + path, {
        method,
        headers: {
          ...(csrf ? { 'X-CSRF-Token': csrf.split('=')[1]! } : {}),
          ...(body ? { 'Content-Type': 'application/json' } : {}),
          ...headers,
        },
        body: body ? JSON.stringify(body) : undefined,
      });
      return {
        status: response.status,
        value: await response.json().catch(() => null),
        etag: response.headers.get('etag'),
      };
    },
    { path, method, body, headers },
  );
}

/** 양품 이름표를 정한다. 화면처럼 방금 읽은 설정의 판번호를 함께 보낸다. */
export async function saveGoodLabel(page: Page, project: string, label: string) {
  const { etag } = await send(page, project);
  return send(page, project, 'PATCH', { normalLabel: label }, { 'If-Match': etag! });
}

export async function login(page: Page, username: string, password: string) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호', { exact: true }).fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

/** 관리자로 들어간 page 옆에 새 계정 하나를 만들어 첫 비밀번호까지 바꾼 두 번째 창을 연다. */
export async function secondPerson(page: Page, browser: Browser) {
  const username = 'labeller-' + randomBytes(4).toString('hex');
  const temporary = 'harbour ' + randomBytes(10).toString('hex');
  const password = 'lantern ' + randomBytes(10).toString('hex');
  const user = await send(page, '/api/session/users', 'POST', { username, password: temporary });
  expect(user.status).toBeLessThan(300);
  const context = await browser.newContext({
    baseURL: new URL(page.url()).origin,
    ignoreHTTPSErrors: true,
    viewport: { width: 1366, height: 900 },
  });
  const second = await context.newPage();
  await login(second, username, temporary);
  await second.getByLabel('새 비밀번호', { exact: true }).fill(password);
  await second.getByLabel('새 비밀번호 확인').fill(password);
  await second.getByRole('button', { name: '비밀번호 바꾸기' }).click();
  await expect(second.getByRole('heading', { name: '오늘' })).toBeVisible();
  return { context, second, username, userId: user.value.id as string };
}

/** 사진을 올리고 서버가 다 넣을 때까지 기다린다. folder가 있으면 폴더 이름이 이름표가 된다. */
export async function importPhotos(
  page: Page,
  id: string,
  photos: { name: string; data: Buffer }[],
  folder?: string,
) {
  const job = await page.evaluate(
    async ({ id, folder, photos }) => {
      const csrf = document.cookie.split('; ').find((p) => p.startsWith('__Host-mv-csrf='));
      const form = new FormData();
      for (const { name, data } of photos) {
        const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
        form.append('files', new Blob([bytes], { type: 'image/png' }), name);
      }
      if (folder) for (const { name } of photos) form.append('relativePaths', `${folder}/${name}`);
      const response = await fetch(`/api/v2/projects/${id}/imports`, {
        method: 'POST',
        headers: { 'X-CSRF-Token': csrf!.split('=')[1]! },
        body: form,
      });
      return { status: response.status, value: await response.json() };
    },
    { id, folder, photos: photos.map((p) => ({ ...p, data: p.data.toString('base64') })) },
  );
  expect([200, 202]).toContain(job.status);
  if (job.status === 202) await jobDone(page, id, job.value.id, 60_000);
}

export async function jobDone(page: Page, id: string, job: string, timeout: number) {
  let result = '';
  await expect
    .poll(
      async () => {
        const { value } = await send(page, `/projects/${id}/jobs/${job}`);
        result =
          value?.state === 'failed' ? `failed (${value.failure?.code ?? 'unknown'})` : value?.state;
        return result;
      },
      {
        timeout,
        intervals: [1_000],
      },
    )
    .toMatch(/^(done|failed|stopped)/);
  expect(result).toBe('done');
}

/** 학습을 시작하고, 그 학습의 모델이 프로젝트의 최근 모델이 되면 그 번호를 돌려준다. */
export async function train(page: Page, id: string, body: object) {
  const training = await send(page, `/projects/${id}/training`, 'POST', {
    ...body,
    confirmations: ['pretrained_required'],
  });
  expect(training.status, JSON.stringify(training.value)).toBeLessThan(300);
  const model: string = training.value.id;
  await jobDone(page, id, model, 600_000);
  await expect
    .poll(async () => (await send(page, `/projects/${id}`)).value?.latestModelId, {
      timeout: 60_000,
    })
    .toBe(model);
  return model;
}
