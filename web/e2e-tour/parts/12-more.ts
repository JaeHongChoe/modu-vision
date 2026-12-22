import { expect, type Page } from '@playwright/test';
import { must, upload, type Tour } from '../tour';
import { part } from '../photos';

/** 앞 부분이 지나친 것: 보관한 라인 사진의 여러 상태, 라인 응답 시간, 다른 유형의 프로젝트, 변화 감지의 유예 */
export default async function more(t: Tour) {
  await t.step('line originals', () => lineOriginals(t));
  await t.step('line response', () => lineResponse(t));
  await t.step('other types', () => otherTypes(t));
}

async function lineOriginals(t: Tour) {
  const admin = await t.as('admin');
  if (!t.state.ids.linePhotos) {
    const { id } = await must(admin, '/projects', 'POST', {
      name: '라인 사진 보관',
      task: 'classification',
    });
    for (const role of ['manager', 'inspector', 'viewer'] as const)
      await must(admin, `/projects/${id}/access/assignment`, 'PUT', {
        userId: t.state.people[role]!.id,
        role,
      });
    t.log('line', 'originals', await t.fixture('line_originals_fixture', id, 'seed'));
    t.remember('linePhotos', id);
  }
  const id = t.id('linePhotos');
  // 재검 4건(점수 2, 시간 초과 1, 보관하지 못함 1), 불합격 1건, 합격 2건: 첫 화면·현황·기록의 수를 견준다
  await t.stop('inspector', 'line-home', (q) => q.goto('/'));
  await t.stop('inspector', 'line-operate', (q) => q.goto(`/p/${id}/operate`));
  await t.stop('admin', 'line-records', (q) => q.goto(`/p/${id}/operate/records`));
  await t.stop('manager', 'line-trends', (q) => q.goto(`/p/${id}/operate/trends`));
  // 시험 자료의 합격 기록에는 모델 번호가 없어, 관리자가 아닌 사람의 결정 기록은 열리지 않는다
  const record = async (q: Page, name: string) => {
    await q.goto(`/p/${id}/operate/records`);
    await q
      .getByRole('row')
      .filter({ hasText: name })
      .getByRole('button', { name: /상세 보기|수정 이력 보기/ })
      .click();
    await expect(q.getByRole('button', { name: '판정 상세 닫기' })).toBeVisible();
    await q.waitForTimeout(1200);
  };
  for (const name of [
    'line-pass',
    'line-timeout',
    'line-reject',
    'line-refused',
    'line-pass-refused',
  ])
    await t.stop('admin', 'record-' + name, (q) => record(q, name + '.png'), {
      brief: name !== 'line-pass',
      full: false,
    });
  await t.stop('inspector', 'line-review-kept', async (q) => {
    await q.goto(`/p/${id}/operate`);
    await q
      .getByRole('button', { name: /라인 재검 .*확인 시작/ })
      .first()
      .click();
    await expect(q.locator('.review')).toBeVisible();
    await q.waitForTimeout(1500);
  });
  await t.stop('admin', 'admin-line-storage', async (q) => {
    await q.goto('/admin/storage?project=' + id);
    await q.waitForTimeout(1000);
  });
}

async function lineResponse(t: Tour) {
  const id = t.id('main');
  if (!t.state.ids.lineTimes) {
    await t.fixture('line_response_fixture', id, t.id('lineKey'));
    await t.fixture('line_response_fixture', id, t.id('lineKey'), 'bare');
    t.remember('lineTimes', 'yes');
  }
  await t.stop('manager', 'line-response-filled', (q) => q.goto(`/p/${id}/operate/line-response`));
  await t.stop('inspector', 'line-response', (q) => q.goto(`/p/${id}/operate/line-response`), {
    brief: true,
  });
}

/** 위치 검출과 영역 분할은 앞 부분이 걷는다. 이상 탐지는 자료와 학습 앞까지 본다. */
async function otherTypes(t: Tour) {
  const p = await t.as('manager');
  if (!t.state.ids.anomaly) {
    const { id } = await must(p, '/projects', 'POST', { name: '표면 이상 탐지', task: 'anomaly' });
    t.remember('anomaly', id);
    await t.stop('manager', 'anomaly-empty', (q) => q.goto(`/p/${id}/data`));
    await upload(
      p,
      id,
      Array.from({ length: 24 }, (_, i) => ({
        name: `surface-${i}.png`,
        path: `${i < 20 ? '양품' : '불량'}/surface-${i}.png`,
        data: part(30_000 + i, i < 20 ? '양품' : '긁힘').data,
      })),
    );
  }
  const id = t.id('anomaly');
  await t.stop('manager', 'anomaly-data', (q) => q.goto(`/p/${id}/data`));
  await t.stop('manager', 'anomaly-train', (q) => q.goto(`/p/${id}/train`));
}
