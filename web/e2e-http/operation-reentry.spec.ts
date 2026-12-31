import { expect, test } from '@playwright/test';
import { execFile } from 'node:child_process';
import { join, resolve } from 'node:path';
import { promisify } from 'node:util';
import { partImage } from './images';
import { OPENED } from './opened';
import {
  api,
  call,
  requirePassCandidates,
  switchableRoute,
  trainFast,
  until,
  uploadGoodAndBad,
} from './site-helpers';

const LOCKED = '이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다.';

for (const line of [false, true]) {
  const title =
    '운영 현황에 지정한 모델 번호와 재지정 이후의 독립 확인 조건을 표시한다' +
    (line ? ' (라인 연동을 연 서버)' : '');
  test(title, { tag: line ? OPENED : [] }, async ({ page }) => {
    test.setTimeout(300_000);
    const held = line ? '재지정 후' : '다시 지정한 뒤 처음 들어온 부품만 따로 셉니다.';
    const { id } = await api<{ id: string }>('/projects', {
      name: '운영 모델 재지정',
      task: 'classification',
      normalLabel: '양품',
    });
    const path = '/projects/' + id;
    await uploadGoodAndBad(id);
    const designate = async (model: string) =>
      api(
        path + '/models/' + model + '/active',
        { reason: '재지정 후 자동 합격 보류 확인' },
        'PUT',
      );
    const first = await trainFast(id);
    await designate(first);
    // 다시 지정한 뒤 이 모델로 검사하는 사진이 합격 후보여야 자동 합격 없이 재검으로 간다.
    await requirePassCandidates(id, first, { 재지정: partImage(700, false) });
    const last = await trainFast(id);
    expect(last).not.toEqual(first);
    await designate(last);
    // 키 이름과 번호로 상태 영역의 설명 너비가 좁아져도 링크를 두 줄로 나누지 않는다.
    if (line) await api(path + '/inference-keys', { name: '수신 대조', monitor: false });
    const status = page.getByRole('region', { name: '상태', exact: true });
    const number = (m: string) => '모델 ' + m.replace(/^job_/, '').slice(0, 6);
    const overview = '/p/' + id + '/operate';
    await page.clock.install();
    await page.goto(overview);
    await expect(status).toBeVisible();
    await expect.soft(status).toContainText(number(last));
    await expect(status).not.toContainText('재지정');
    const initial = page.viewportSize()!;
    const evidence = status.getByRole('link', { name: '근거 보기', exact: true });
    await expect(evidence).toBeVisible();
    for (const width of [1366, 1050, 1170, 1280, 1440]) {
      await page.setViewportSize({ width, height: 768 });
      expect
        .soft(
          await evidence.evaluate((el) => {
            const label = document.createRange();
            label.selectNodeContents(el);
            return label.getClientRects().length;
          }),
          '근거 보기 너비 ' + width,
        )
        .toBe(1);
    }
    await page.setViewportSize(initial);
    await designate(first);
    await page.clock.fastForward(16_000);
    const changed = page.getByRole('alert').filter({ hasText: '운영 모델이 변경되었습니다' });
    await expect(changed).toBeVisible();
    await expect.soft(status).not.toContainText(number(last));
    await expect.soft(status.getByRole('link', { name: '근거 보기' })).toHaveCount(0);
    await changed.getByRole('button', { name: '다시 시도' }).click();
    await expect(changed).toHaveCount(0);
    await expect(status).toContainText(number(first));
    await expect(status).toContainText(held);
    await page.reload();
    await expect(status).toBeVisible();
    await expect.soft(status).toContainText(number(first));
    await expect(status).toContainText('보류');
    await expect(status).toContainText(held);
    if (line) {
      await expect(status).toContainText('불량 부품 97개');
      await expect(status).toContainText('양품 부품 1개');
    } else {
      // 자동 합격을 열지 않는 버전은 몇 개가 더 필요한지 말하지 않는다. 확인한 수는 남는다.
      await expect(status).toContainText('막은 불량 부품 0개');
      await expect(page.locator('.op-criterion')).toContainText(LOCKED);
      await expect(status).not.toContainText(/97개|더 확인해야/);
    }
    await expect(status.getByRole('link', { name: '누적 근거 보기' })).toHaveAttribute(
      'href',
      '/p/' + id + '/result#pass-evidence',
    );
    await status.getByRole('link', { name: '재지정 확인 기준' }).click();
    const section = page.getByRole('heading', { name: '이전 운영 모델을 다시 지정할 때' });
    await expect(section).toBeFocused();
    await expect(section).toBeInViewport();
    // 권한이 낮은 역할의 화면. 단일 사용자 서버는 역할을 내지 않으므로(역할은 팀 서버에서만 생긴다) 실제 프로젝트 응답의
    // 접근 정보만 바꾼다. 재지정 근거는 아직 확인한 사진이 없어 놓칠 수 있는 비율을 계산할 수 없다.
    const projectUrl = '**/api/v2' + path;
    const setProject = await switchableRoute(page, projectUrl);
    for (const role of ['viewer', 'inspector'] as const) {
      setProject(async (route) => {
        const response = await route.fetch();
        const data = await response.json();
        data.access = {
          role,
          canDesignate: false,
          canSetTeamDefault: false,
          teamDefaultRole: 'viewer',
          actions: role === 'viewer' ? ['read'] : ['read', 'inspect', 'review', 'export'],
        };
        await route.fulfill({ response, json: data });
      });
      await page.goto(overview);
      await expect(status).toContainText(held);
      await expect(status.getByRole('link', { name: '누적 근거 보기' })).toHaveCount(0);
      await status.locator('summary').filter({ hasText: '누적 근거 보기' }).click();
      await expect(status).toContainText('현장에서 확인한 불량');
      if (line) {
        await expect(status).toContainText('놓칠 수 있는 비율');
        await expect(status).toContainText('계산할 수 없음');
      } else await expect(status).not.toContainText('놓칠 수 있는 비율');
      await expect(status.getByRole('link', { name: '자동 합격 기준 읽기' })).toHaveAttribute(
        'href',
        /\/help\/auto-pass/,
      );
      await expect(page.getByText('기준 변경', { exact: true })).toHaveCount(0);
    }
    setProject();

    // 별도 세션의 재검을 반영하되 새 조회가 실패하면 오래된 합격 근거를 현재 상태로 보이지 않는다.
    await page.goto(overview);
    await expect(status).toContainText(line ? '불량 부품 97개' : '막은 불량 부품 0개');
    await expect(page.locator('[aria-labelledby="op-todo"]')).toContainText(
      '확인할 사진이 없습니다',
    );
    // 다른 세션에서 사람이 재지정 뒤의 사진을 확인했다(reentry_fixture): 보류한 사진 둘은 불량, 모델이 합격으로 본 사진
    // 하나는 불량(놓친 불량), 하나는 양품. 서버가 이 기록으로 재지정 근거를 다시 센다. 서버는 도착 순서로 앞선 확인이
    // 모두 끝난 묶음까지만 잡은 불량과 양품으로 세므로(놓친 불량은 바로 센다), 아래의 확인하지 않은 검사보다 먼저 기록한다.
    await promisify(execFile)(
      (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!,
      ['-m', 'web.e2e-http.reentry_fixture', join(process.env.MV_E2E_TMP!, 'projects'), id, first],
      { cwd: resolve('..'), encoding: 'utf8' },
    );
    // 다시 지정한 모델로 검사한 사진은 자동 합격 없이 사람에게 간다.
    const form = new FormData();
    for (const i of [0, 1])
      form.append(
        'files',
        new Blob([new Uint8Array(partImage(700 + i, false))]),
        '재지정' + i + '.png',
      );
    const started = await call<{ id: string }>(path + '/models/' + first + '/inspections/upload', {
      method: 'POST',
      body: form,
    });
    expect(started.status).toBeLessThan(300);
    const run = await until(
      '재지정 뒤 검사',
      () =>
        api<{ state: string; processed: number; reviewCount: number }>(
          path + '/inspections/' + started.body.id,
        ),
      (r) => r.processed === 2 && r.state !== 'running' && r.state !== 'accepted',
    );
    expect(run.reviewCount).toBeGreaterThan(0);
    type Reentry = {
      caught: number | null;
      missed: number | null;
      confirmedGood: number | null;
      missRateUpper95: number | null;
    };
    const reentry = (await api<{ validationPolicy: { reentryEvidence: Reentry } }>(path))
      .validationPolicy.reentryEvidence;
    expect(reentry).toMatchObject({ caught: 2, missed: 1, confirmedGood: 1 });
    expect(reentry.missRateUpper95).toBeGreaterThan(0.05);
    await page.clock.fastForward(31_000);
    if (line) await expect.soft(status).toContainText('놓친 불량이 있어');
    await expect(status).toContainText('놓친 불량 부품 1개');
    await expect(status).not.toContainText('현장 확인 누적');
    await expect(status).not.toContainText(/불량 부품 \d+개를 더/);
    await expect
      .soft(page.locator('[aria-labelledby="op-todo"]'))
      .toContainText('재검 ' + run.reviewCount + '장');
    setProject((route) => route.abort('connectionreset'));
    await page.clock.fastForward(31_000);
    const retryEvidence = status
      .getByRole('alert')
      .filter({ hasText: '자동 합격 근거를 다시 읽지 못했습니다' });
    await expect.soft(retryEvidence).toBeVisible();
    await expect.soft(status).not.toContainText('놓친 불량 부품 1개');
    await expect(status.locator('a[href*="#pass-evidence"]')).toHaveCount(0);
    setProject();
    await retryEvidence.getByRole('button', { name: '다시 시도' }).click();
    await expect(retryEvidence).toHaveCount(0);
    await expect(status).toContainText(line ? '놓친 불량이 있어' : '놓친 불량 부품 1개');
    await expect(status).toContainText('보류');

    // 서버가 보내지 않는 응답 모양: 확인 수를 읽지 못한 기록과, 놓침 없이 필요한 불량을 모두 채운 경계값. 실제 응답의 재지정
    // 근거만 바꿔 화면이 보류를 유지하는지 확인한다.
    for (const [change, message] of [
      [{ missed: null }, '확인 수를 불러오지 못했습니다'],
      [
        {
          caught: 97,
          missed: 0,
          confirmedGood: 0,
          additionalZeroMissDefectsNeeded: 0,
          missRateUpper95: 0.0499,
        },
        line ? '양품 부품 1개' : '막은 불량 부품 97개',
      ],
    ] as const) {
      setProject(async (route) => {
        const response = await route.fetch();
        const data = await response.json();
        Object.assign(data.validationPolicy.reentryEvidence, change);
        await route.fulfill({ response, json: data });
      });
      await page.goto(overview);
      await expect(status).toContainText(message);
      await expect(status).toContainText('보류');
      await expect(status).not.toContainText(/불량 부품 (97|200)개를 더/);
    }
    await page.unrouteAll({ behavior: 'wait' });
  });
}
