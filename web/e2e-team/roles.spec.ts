import { expect, test, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { OPENED } from '../e2e-http/opened';
import { permission } from '../src/messages.access';

test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

async function send(page: Page, path: string, method = 'GET', body?: object) {
  return page.evaluate(
    async ({ path, method, body }) => {
      const csrf = document.cookie.split('; ').find((part) => part.startsWith('__Host-mv-csrf='));
      const response = await fetch(path.startsWith('/api/session/') ? path : '/api/v2' + path, {
        method,
        headers: {
          ...(csrf ? { 'X-CSRF-Token': csrf.split('=')[1]! } : {}),
          ...(body ? { 'Content-Type': 'application/json' } : {}),
        },
        body: body ? JSON.stringify(body) : undefined,
      });
      return { status: response.status, value: await response.json().catch(() => null) };
    },
    { path, method, body },
  );
}

async function login(page: Page, username: string, password: string) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호', { exact: true }).fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

for (const [role, line] of [
  ['team', false],
  ['labeller', false],
  ['inspector', false],
  ['viewer', false],
  ['manager', false],
  ['owner', false],
  ['admin', false],
  ['owner', true],
] as const) {
  const title = `${role} 프로젝트 권한` + (line ? ' (라인 연동을 연 서버)' : '');
  test(title, { tag: line ? OPENED : [] }, async ({ page, browser }) => {
    const username = 'role-' + randomBytes(4).toString('hex');
    const temporary = 'harbour ' + randomBytes(10).toString('hex');
    const password = 'lantern ' + randomBytes(10).toString('hex');
    await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    const ctx = await browser.newContext({
      baseURL: new URL(page.url()).origin,
      ignoreHTTPSErrors: true,
    });
    try {
      const person = role === 'admin' ? page : await ctx.newPage();
      let userId: string | undefined;
      if (role !== 'admin') {
        const user = await send(page, '/api/session/users', 'POST', {
          username,
          password: temporary,
        });
        userId = user.value.id;
        expect(userId).toBeTruthy();
        await login(person, username, temporary);
        await person.getByLabel('새 비밀번호', { exact: true }).fill(password);
        await person.getByLabel('새 비밀번호 확인').fill(password);
        await person.getByRole('button', { name: '비밀번호 바꾸기' }).click();
        await expect(person.getByRole('heading', { name: '오늘' })).toBeVisible();
      }

      if (role === 'owner') {
        // 이 시험만 실행해도 두 번째 쪽과 이름 검색을 검사할 수 있도록 사용자 열 명을 더 만든다.
        for (let i = 0; i < 10; i++) {
          const extra = await send(page, '/api/session/users', 'POST', {
            username: `${username}-${i}`,
            password: 'harbour ' + randomBytes(10).toString('hex'),
          });
          expect(extra.status).toBeLessThan(300);
        }
      }
      // 보기만 맡은 프로젝트밖에 없는 사람은 새로 만들 수 없다. 연 서버에는 앞선 시험이 그런 프로젝트만 남긴다.
      if (line)
        await send(page, '/projects', 'POST', {
          name: '팀이 함께 쓰는 검사',
          task: 'classification',
          teamDefaultRole: 'team',
        });
      const creator = role === 'owner' ? person : page;
      const created = await send(creator, '/projects', 'POST', {
        name: '역할 확인',
        task: 'classification',
        teamDefaultRole: 'team',
      });
      expect(created.status).toBe(201);
      const id = created.value.id;
      const project = '/projects/' + id;
      if (role !== 'admin' && role !== 'owner' && role !== 'team') {
        expect(
          (await send(page, project + '/access/assignment', 'PUT', { userId, role })).status,
        ).toBe(200);
      }
      const effective = (await send(person, project)).value.access;
      expect(effective.role).toBe(role === 'owner' ? 'manager' : role);
      const canDesignate = role === 'admin' || role === 'owner';
      const operate = canDesignate || role === 'team' || role === 'manager';
      await person.goto(`/p/${id}/operate/model`);
      const head = person.locator('.adv-screen .page-head');
      await expect(head.locator('.lead')).toContainText(
        canDesignate
          ? '운영 모델을 지정하거나 되돌립니다.'
          : operate
            ? '모델별 검증 결과를 비교하고 운영 모델의 지정 이력을 확인합니다.'
            : '운영 모델이 언제, 왜 바뀌었는지 지정 이력에서 확인합니다.',
      );
      await expect(head.getByText(/운영 모델은 운영 권한이 있는/)).toHaveCount(
        canDesignate ? 0 : 1,
      );
      await expect(person.getByRole('heading', { name: '모델 목록' })).toHaveCount(operate ? 1 : 0);
      await expect(person.getByRole('heading', { name: '운영 모델 지정 이력' })).toBeVisible();
      if (role === 'viewer' || role === 'labeller' || role === 'inspector') {
        await person.goto(`/p/${id}/operate/inspect`);
        const card = person.getByRole('region', { name: '검사 기록' });
        await expect(card).toContainText(
          '폴더 검사를 시작하려면 팀원이나 담당자에게 요청하십시오.',
        );
        await expect(card).toContainText(
          role === 'inspector' ? '재검할 사진을 확인하십시오' : '판정을 확정할 권한은 없습니다',
        );
        await expect(person.getByRole('button', { name: '검사 시작', exact: true })).toHaveCount(0);
        if (role === 'inspector') {
          const url = `**/api/v2/projects/${id}/inspections?**`;
          await person.route(url, (route) => route.abort());
          await card.getByRole('button', { name: '검사 기록 다시 불러오기' }).click();
          await expect(card.getByRole('alert')).toContainText('불러오지 못했습니다');
          await person.unroute(url);
          await card.getByRole('button', { name: '다시 시도' }).click();
          await expect(card).toContainText('재검할 사진을 확인하십시오');
        }
      }
      if (role === 'team') {
        const recipe = { name: '조명 보정', method: 'illumination', gamma: 0.7 };
        const setting = project + '/enhancement/recipe';
        expect((await send(page, setting, 'PUT', { recipe })).status).toBe(200);
        await person.goto(`/p/${id}/train/enhancement`);
        const current = person.getByRole('region', { name: '검사 전처리' });
        await expect(current).toContainText('감마 0.7');
        await expect(current.getByRole('button', { name: '검사 전처리 끄기' })).toBeDisabled();
        await expect(current).toContainText(permission.manage);
        await expect(
          person.getByRole('button', { name: '이 방법을 검사 전처리로 설정' }),
        ).toBeDisabled();
        expect((await send(person, setting, 'PUT', { recipe: null })).status).toBe(403);
        expect((await send(person, setting)).value.recipe).toMatchObject(recipe);
      }
      await person.goto(`/p/${id}/operate`);
      await expect(person.getByText('학습을 마친 모델이 없습니다', { exact: true })).toBeVisible();
      const add = person
        .locator('.op-overview')
        .getByRole('button', { name: '사진 추가', exact: true });
      if (['admin', 'owner', 'manager', 'team'].includes(role)) {
        await expect(add).toBeVisible();
        await person.getByText('사진을 준비한 뒤', { exact: true }).click();
        if (role === 'manager' || role === 'team')
          await expect(
            person.getByText(/소유자나 관리자에게 운영 모델 지정을 요청하십시오/),
          ).toBeVisible();
        else
          await expect(person.getByText(/검증 결과를 보고 운영 모델을 지정합니다/)).toBeVisible();
        await add.click();
        await expect(person).toHaveURL(`/p/${id}/data`);
      } else {
        await expect(add).toHaveCount(0);
        await expect(person.getByText('사진을 준비한 뒤', { exact: true })).toHaveCount(0);
      }
      if (role === 'inspector') {
        await person.goto(`/p/${id}/operate`);
        await expect(
          person.getByText(/프로젝트 담당자에게 모델 학습과 운영 준비 상태를 확인/),
        ).toBeVisible();
        await expect(person.getByRole('button', { name: '학습으로' })).toHaveCount(0);
      }
      if (role === 'viewer' || role === 'labeller') {
        const screen = person.locator('.op-overview');
        await expect(screen).toContainText('검사 기록과 확인 대기 장수를 볼 수 있습니다.');
        await expect(screen).not.toContainText('재검할 사진을 확인할 수 있습니다');
        expect(effective.actions).toContain('read');
        expect(effective.actions).not.toContain('inspect');
        // 실제 역할은 그대로 두고 재검이 남은 검사 목록만 바꿔 연결할 검사와 열람 안내를 대조한다.
        const runs = '**/api/v2/projects/' + id + '/inspections?archive=available*';
        const held = (id: string, day: number, trial: boolean) => ({
          id,
          trial,
          reviewCount: 2,
          state: 'needs_review',
          createdAt: `2026-03-0${day}T12:00:00Z`,
        });
        const sample = held('sample', 3, true);
        let items = [sample, held('earlier', 1, false), held('latest', 2, false)];
        // 다음 화면으로 이동해도 처리 중인 조회가 남지 않도록 같은 계정으로 먼저 읽는다.
        const currentRuns = await send(person, project + '/inspections?archive=available');
        expect(currentRuns.status).toBe(200);
        await person.route(runs, (route) =>
          route.fulfill({ json: { ...currentRuns.value, items } }),
        );
        const todo = person.getByRole('region', { name: '지금 할 일' });
        const path = `/p/${id}/operate`;
        for (const trial of [false, true]) {
          if (trial) items = [sample];
          await person.goto(path);
          await expect(todo).toContainText(trial ? '재검 2장' : '재검 6장');
          await expect(todo).toContainText('현재 역할로는 판정을 확정할 수 없습니다.');
          await expect(todo.getByRole('button', { name: /확인 시작/ })).toHaveCount(0);
          const link = todo.getByRole('link', {
            name: trial ? '재검이 남은 최근 비운영 검사 보기' : '재검이 남은 최근 운영 검사 보기',
            exact: true,
          });
          await expect(link).toBeVisible();
          await expect(link).toHaveAttribute(
            'href',
            path + '/inspect/' + (trial ? 'sample' : 'latest'),
          );
        }
        await person.unroute(runs);
      }
      if (role === 'inspector' || role === 'viewer') {
        expect(effective.actions).not.toContain('operate');
        const runs = '**/api/v2/projects/' + id + '/inspections?archive=available*';
        const current = await send(person, project + '/inspections?archive=available');
        expect(current.status).toBe(200);
        const interrupted = {
          id: 'a'.repeat(32),
          state: 'aborted',
          total: 0,
          processed: 0,
          reviewCount: 0,
          queueLength: 2,
          watch: { folder: '중지 확인' },
          archivedAt: '2026-03-01T12:30:00Z',
        };
        await person.route(runs, (route) =>
          route.fulfill({ json: { ...current.value, items: [interrupted] } }),
        );
        await person.goto(`/p/${id}/operate`);
        const notice = person.getByRole('group', { name: '검사 당시 미처리 내역' });
        await expect(notice).toContainText('보관함');
        await expect(notice).toContainText('판정하지 않은 파일 2개');
        await expect(notice).toContainText('담당자에게 다시 검사를 요청하십시오.');
        await expect(notice).toContainText('검사 기록에 사진이 없어도');
        await expect(notice).not.toContainText('다시 검사하십시오.');
        await expect(
          notice.getByRole('link', { name: '검사 기록 보기 · 검사 번호 aaaaaa' }),
        ).toHaveAttribute('href', `/p/${id}/operate/inspect/${interrupted.id}`);
        await expect(person.getByRole('region', { name: '지금 할 일' })).not.toContainText(
          '폴더 검사 시작',
        );
        await person.unroute(runs);
      }
      // 같은 모델이라도 검사를 맡은 사람에게 학습이나 관리자 설정을 요구하지 않는다.
      const models = '**/api/v2/projects/' + id + '/models*';
      const currentModels = await send(person, project + '/models');
      expect(currentModels.status).toBe(200);
      await person.route(models, (route) =>
        route.fulfill({
          json: {
            ...currentModels.value,
            items: [
              { id: 'job_d4aa30', pretrainedWeights: { used: false, reason: 'file_missing' } },
            ],
          },
        }),
      );
      await person.goto(`/p/${id}/operate`);
      const overview = person.locator('.op-overview');
      await expect(overview).toContainText(
        '승인된 사전 학습 파일 없이 학습한 모델은 운영 검사에 사용할 수 없습니다.',
      );
      if (['inspector', 'labeller', 'viewer'].includes(role)) {
        await expect(overview).toContainText(
          '프로젝트 담당자에게 사전 학습 파일을 사용한 재학습과 운영 준비를 요청하십시오.',
        );
        await expect(overview).not.toContainText('다시 학습하십시오');
      } else {
        await expect(overview).toContainText('다시 학습하십시오');
      }
      await expect(overview.getByRole('link', { name: '사전 학습 파일 등록' })).toHaveCount(
        role === 'admin' ? 1 : 0,
      );
      await person.unroute(models);
      if (role === 'owner') {
        await person.goto(`/p/${id}/settings`);
        const card = person.locator('details').filter({
          has: person.locator('summary').filter({ hasText: line ? '라인 연동' : '통보 설정' }),
        });
        await card.locator(':scope > summary').click();
        await expect(card.getByRole('table').first()).toBeVisible();
        await expect(card).not.toContainText('관리 화면에서');
        await expect(card.getByRole('heading', { name: '통보(메일)', exact: true })).toBeVisible();
        const jump = card.getByRole('link', { name: '라인 키', exact: true });
        await jump.click();
        await expect(person.locator('#line-key-title')).toBeFocused();
        await expect(person.locator('#line-key-title')).toBeInViewport();
        const keys = card
          .getByRole('table')
          .first()
          .getByRole('row')
          .filter({ hasText: '라인 키' });
        if (line) {
          await expect(keys).toContainText('없음');
          await person.getByLabel('라인 키 이름', { exact: true }).fill('입고 카메라');
          await person.getByRole('button', { name: '키 발급', exact: true }).click();
          await person.getByRole('button', { name: '복사했습니다. 닫기' }).click();
          await expect(keys).toContainText('사용 중 1개');
          // 프로젝트 설정에서는 이 목록 자체도 접혀 있다. 안쪽 화살표는 해당 항목을 따라야 한다.
          const number = person.getByText('전체 번호 보기', { exact: true });
          const direction = () =>
            number.evaluate(
              (el) => new DOMMatrixReadOnly(getComputedStyle(el, '::before').transform).b,
            );
          const full = person.locator('.line-key-label details .mono');
          await expect(number).toBeVisible();
          await expect(full).toBeHidden();
          await expect.poll(direction).toBeLessThan(0);
          await number.press('Enter');
          await expect(full).toBeVisible();
          await expect.poll(direction).toBeGreaterThan(0);
          await number.press('Enter');
          await expect(full).toBeHidden();
          await expect.poll(direction).toBeLessThan(0);
          await person
            .getByRole('row')
            .filter({ hasText: '입고 카메라' })
            .getByRole('button', { name: '회수' })
            .click();
          await person
            .getByRole('alertdialog')
            .getByRole('button', { name: '회수', exact: true })
            .click();
          await expect(keys).toContainText('없음');
        } else {
          await expect(
            person.getByText('이번 버전은 라인 연동을 제공하지 않습니다.'),
          ).toBeVisible();
          await expect(keys).toHaveCount(0);
          await expect(person.getByRole('button', { name: '키 발급', exact: true })).toHaveCount(0);
        }
        await person.goto(`/p/${id}/settings#alert-mail-title`);
        await expect(person.locator('#alert-mail-title')).toBeFocused();
        await expect(person.locator('#alert-mail-title')).toBeInViewport();
      }
      const alertStatus = await send(person, project + '/operations-status');
      expect(alertStatus.status).toBe(200);
      expect(alertStatus.value.failedAlerts).toEqual([]);
      const alertRetry = await send(person, project + '/operations-status/alerts/42/retry', 'POST');
      expect(alertRetry.status).toBe(role === 'admin' ? 404 : 403);
      if (role === 'admin') {
        const status = await person.evaluate(async (url) => {
          const response = await fetch('/api/v2' + url, { method: 'POST' });
          return response.status;
        }, project + '/operations-status/alerts/42/retry');
        expect(status).toBe(403);
      }
      if (role === 'viewer') {
        await person.goto(`/p/${id}/operate/model/package`);
        await expect(person.getByText(permission.export)).toBeVisible();
        expect((await send(person, project + '/models/missing/package')).status).toBe(403);
        await person.goto(`/p/${id}/operate/records`);
        expect((await send(person, project + '/decisions')).status).toBe(200);
        await person.goto(`/p/${id}/settings#project-members`);
        const check = person.getByRole('button', { name: '내 권한 다시 확인' });
        const people = person.getByRole('region', { name: '사람과 역할' });
        await expect(person.getByRole('alert')).toContainText('보기 전용');
        await check.click();
        await expect(check).toBeEnabled();
        await expect(people).toHaveCount(0);
        expect((await send(person, project + '/access')).status).toBe(403);
        expect(
          (await send(page, project + '/access/assignment', 'PUT', { userId, role: 'manager' }))
            .status,
        ).toBe(200);
        await check.click();
        await expect(people).toBeFocused();
        await expect(person.locator('.page-head')).toContainText('역할 확인');
        await expect(person.getByLabel(permission.defaultRole)).toBeDisabled();
        await expect(person.getByRole('button', { name: '소유권 이전' })).toHaveCount(0);
      } else if (role === 'team' || role === 'labeller' || role === 'inspector') {
        await person.goto(`/p/${id}/operate/inspect/watch`);
        await expect(person.getByText(permission.manage)).toBeVisible();
        expect((await send(person, project, 'PATCH', { reviewThreshold: 0.75 })).status).toBe(403);
        await person.goto(`/p/${id}/operate/model/package`);
        await expect(person.getByText(permission.export)).toHaveCount(0);
        if (role === 'inspector') {
          const empty = person
            .getByRole('status')
            .filter({ hasText: '학습을 마친 모델이 없습니다' });
          await expect(empty).toContainText('품질 담당자에게 모델 학습을 요청하십시오.');
          await expect(empty).not.toContainText('운영 모델 지정을 요청하십시오.');
          await expect(empty.getByRole('button')).toHaveCount(0);
        }
        expect((await send(person, project + '/label-exports/coco')).status).toBe(200);
      } else {
        await person.goto(`/p/${id}/settings`);
        const field = person.getByLabel(permission.defaultRole);
        if (role === 'manager') {
          await expect(field).toBeDisabled();
          await expect(person.getByText(permission.defaultRoleRestricted)).toBeVisible();
          expect(
            (
              await send(person, project + '/access', 'PUT', {
                mode: 'team',
                defaultRole: 'viewer',
              })
            ).status,
          ).toBe(403);
        } else {
          if (role === 'owner') {
            // 개별 역할이 없는 소유자는 담당자이고 선택 상자가 없다.
            // 작은 팀과 열 명씩 쪽이 나뉘는 큰 팀 모두 이름으로 찾아 그 줄을 연다.
            await expect(person.getByRole('searchbox', { name: '이름으로 찾기' })).toBeVisible();
            await person.getByRole('searchbox', { name: '이름으로 찾기' }).fill(username);
            const own = person.getByRole('row').filter({ hasText: '프로젝트 소유자' });
            await expect(own).toContainText('담당자');
            await expect(own.getByRole('combobox')).toHaveCount(0);
          }
          await field.selectOption('viewer');
          await person.getByRole('button', { name: permission.saveDefaultRole }).click();
          await expect(person.getByText(permission.defaultRoleSaved)).toBeVisible();
          const noKey = await send(person, project + '/models/missing/infer', 'POST', {});
          expect(noKey.status).toBe(line ? 401 : 403);
        }
        expect((await send(person, project, 'PATCH', { reviewThreshold: 0.75 })).status).toBe(200);
      }
    } finally {
      await ctx.close();
    }
  });
}

async function openCriteria(page: Page, manager: Page) {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const username = 'manager-' + randomBytes(4).toString('hex');
  const temporary = 'harbour ' + randomBytes(10).toString('hex');
  const password = 'lantern ' + randomBytes(10).toString('hex');
  const user = await send(page, '/api/session/users', 'POST', { username, password: temporary });
  expect(user.value.id).toBeTruthy();
  const created = await send(page, '/projects', 'POST', {
    name: '자동 합격 기준 확인',
    task: 'classification',
    variant: 'goodbad',
    teamDefaultRole: 'viewer',
  });
  expect(created.status).toBe(201);
  const id = created.value.id;
  const path = '/projects/' + id;
  expect(
    (
      await send(page, path + '/access/assignment', 'PUT', {
        userId: user.value.id,
        role: 'manager',
      })
    ).status,
  ).toBe(200);
  await login(manager, username, temporary);
  await manager.getByLabel('새 비밀번호', { exact: true }).fill(password);
  await manager.getByLabel('새 비밀번호 확인').fill(password);
  await manager.getByRole('button', { name: '비밀번호 바꾸기' }).click();
  await expect(manager.getByRole('heading', { name: '오늘' })).toBeVisible();
  const open = async (p: Page) => {
    await p.goto('/p/' + id + '/settings');
    const card = p.getByRole('region', { name: '자동 합격 기준' });
    const miss = card.getByLabel('놓친 불량 비율 목표 (%)');
    const audit = card.getByLabel('표본 확인 비율 (%)');
    const hours = card.getByLabel('표본 확인 기한 (시간)');
    const save = card.getByRole('button', { name: '저장', exact: true });
    await expect(miss).toHaveValue('5');
    await expect(audit).toHaveValue('5');
    return { card, miss, audit, hours, save };
  };
  return { admin: await open(page), quality: await open(manager), path };
}

test('표본 비율과 기한만 바꿀 때 다른 담당자의 더 엄격한 미검률을 유지한다', async ({
  page,
  browser,
}) => {
  const manager = await browser.newPage({
    baseURL: process.env.MV_TEAM_URL,
    ignoreHTTPSErrors: true,
  });
  try {
    const { admin, quality, path } = await openCriteria(page, manager);
    await quality.miss.fill('0.1');
    await quality.save.click();
    await expect(quality.card).toContainText('지금 목표 0.1%');
    const targetWrites: string[] = [];
    page.on('request', (r) => {
      if (r.method() === 'PATCH' && r.url().endsWith(path)) targetWrites.push(r.method());
    });
    await admin.audit.fill('30');
    await admin.save.click();
    await expect(admin.card).toContainText('저장했습니다: 표본 확인 비율.');
    await expect(admin.card).toContainText('지금 목표 0.1%');
    await admin.hours.fill('12');
    await admin.save.click();
    await expect(admin.card).toContainText('저장했습니다:');
    await expect(admin.save).toBeDisabled();
    expect((await send(page, path)).value.missRateTarget).toBe(0.001);
    expect(targetWrites).toEqual([]);
    await expect(admin.miss).toHaveValue('0.1');
    await expect(admin.card).toContainText('저장했습니다: 표본 확인 기한.');
    expect((await send(page, path + '/review/field-settings')).value).toMatchObject({
      fieldAuditPercent: 30,
      fieldPendingHours: 12,
    });
  } finally {
    await manager.close();
  }
});

test('미검률과 표본을 함께 바꾸다 충돌하면 두 기준 모두 그대로 두고 새 기준을 다시 본다', async ({
  page,
  browser,
}) => {
  const manager = await browser.newPage({
    baseURL: process.env.MV_TEAM_URL,
    ignoreHTTPSErrors: true,
  });
  try {
    const { admin, quality, path } = await openCriteria(page, manager);
    await quality.audit.fill('90');
    await quality.save.click();
    await expect(quality.card).toContainText('저장했습니다: 표본 확인 비율.');
    // 기본값 5%보다 느슨한 목표는 입력에서 막히므로 더 엄격한 2%로 충돌을 만든다.
    await admin.miss.fill('2');
    await admin.audit.fill('20');
    await expect(admin.save).toBeEnabled();
    const blocked = page.waitForResponse(
      (r) => r.request().method() === 'PATCH' && r.url().endsWith('/api/v2' + path),
    );
    await admin.save.click();
    const response = await blocked;
    expect(response.status()).toBe(409);
    expect(response.request().postDataJSON()).toMatchObject({
      missRateTarget: 0.02,
      fieldSettings: { fieldAuditPercent: 20, expected: { fieldAuditPercent: 5 } },
    });
    expect((await send(page, path)).value.missRateTarget).toBe(0.05);
    expect((await send(page, path + '/review/field-settings')).value.fieldAuditPercent).toBe(90);
    await expect(admin.miss).toHaveValue('2');
    await expect(admin.audit).toHaveValue('20');
    await expect(admin.save).toBeDisabled();
    const refresh = admin.card.getByRole('button', { name: '입력을 지우고 현재 기준 불러오기' });
    await page.route('**/api/v2' + path, (r) => r.abort(), { times: 1 });
    await refresh.click();
    await expect(admin.card).toContainText(
      '현재 기준을 불러오지 못했습니다. 입력은 그대로 남아 있습니다.',
    );
    await expect(admin.miss).toHaveValue('2');
    await expect(admin.audit).toHaveValue('20');
    await expect(admin.save).toBeDisabled();
    await refresh.click();
    await expect(admin.miss).toHaveValue('5');
    await expect(admin.audit).toHaveValue('90');
    await admin.miss.fill('0.1');
    await admin.hours.fill('12');
    await admin.save.click();
    await expect(admin.card).toContainText('저장했습니다: 놓친 불량 비율 목표, 표본 확인 기한.');
    expect((await send(page, path)).value.missRateTarget).toBe(0.001);
    expect((await send(page, path + '/review/field-settings')).value).toMatchObject({
      fieldAuditPercent: 90,
      fieldPendingHours: 12,
    });
  } finally {
    await manager.close();
  }
});

test('표본 설정을 불러오지 못하면 목표를 보존하고 설정 카드에서 재시도한다', async ({ page }) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const created = await send(page, '/projects', 'POST', {
    name: '표본 설정 다시 불러오기',
    task: 'anomaly',
  });
  expect(created.status).toBe(201);
  await page.route('**/review/field-settings', (r) => r.abort(), { times: 1 });
  await page.goto('/p/' + created.value.id + '/settings');
  const card = page.getByRole('region', { name: '자동 합격 기준' });
  const miss = card.getByLabel('놓친 불량 비율 목표 (%)');
  await miss.fill('0.1');
  const save = card.getByRole('button', { name: '저장', exact: true });
  await expect(card).toContainText('표본 설정을 불러오지 못했습니다.');
  await expect(save).toBeDisabled();
  await card.getByRole('button', { name: '표본 설정 다시 불러오기' }).click();
  await expect(card.getByLabel('표본 확인 비율 (%)')).toHaveValue('5');
  await expect(card.getByLabel('표본 확인 기한 (시간)')).toHaveValue('24');
  await expect(card.getByRole('radio', { name: /합격 후보를 사람이 확인/ })).toBeChecked();
  await expect(miss).toHaveValue('0.1');
  await expect(save).toBeEnabled();
});

test('통보 설정에서 열던 프로젝트를 관리 화면으로 넘기고 연결 조회 중단을 복구한다', async ({
  page,
}) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const created = await send(page, '/projects', 'POST', {
    name: '상단 표면',
    task: 'classification',
  });
  expect(created.status).toBe(201);
  const { id } = created.value;
  const other = await send(page, '/projects', 'POST', {
    name: '하단 표면',
    task: 'classification',
  });
  expect(other.status).toBe(201);
  const path = '**/projects/' + id + '/inference-keys**';
  await page.route(path, (r) => r.abort('connectionreset'));
  await page.goto(`/p/${id}/settings`);
  const card = page
    .locator('details')
    .filter({ has: page.locator('summary').filter({ hasText: '통보 설정' }) });
  await card.locator(':scope > summary').click();
  await expect(card.getByRole('alert')).toContainText('통보 설정을 읽지 못했습니다.');
  await expect(card.getByRole('table')).toHaveCount(0);
  await page.unroute(path);
  await card.getByRole('button', { name: '다시 시도' }).click();
  await expect(card.getByRole('table')).toBeVisible();
  await card.getByRole('link', { name: '관리 화면에서 바꾸기' }).click();
  await expect(page).toHaveURL('/admin/line-keys?project=' + id + '#webhook-title');
  await expect(page.getByRole('heading', { name: '통보 설정', level: 1 })).toBeVisible();
  await expect(page.getByRole('combobox', { name: '프로젝트', exact: true })).toHaveValue(id);
  await expect(page.locator('#webhook-title')).toBeFocused();
  await expect(page.locator('[aria-labelledby="webhook-title"]')).toContainText(
    '프로젝트 · 상단 표면',
  );
  await expect(page.locator('[aria-labelledby="alert-mail-title"]')).toContainText(
    '프로젝트 · 상단 표면',
  );
});
