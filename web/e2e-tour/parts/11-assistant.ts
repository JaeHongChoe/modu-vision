import { expect, type Page } from '@playwright/test';
import { type Tour } from '../tour';

/** 도우미 창은 넓은 화면에서 처음부터 열려 있다. 닫혀 있을 때만 연다 */
async function open(q: Page) {
  const box = q.getByLabel('도우미에게 요청');
  if (
    !(await box.waitFor({ timeout: 4_000 }).then(
      () => true,
      () => false,
    ))
  )
    await q
      .getByRole('banner')
      .getByRole('button', { name: /^도우미 열기/ })
      .click();
}

/** 도우미. 백엔드의 시험용 공급자가 문장 속 표지로 정해진 답을 한다 (MV_TOUR_ASSISTANT=1로 띄운 서버). */
export default async function assistant(t: Tour) {
  const id = t.id('main');
  await t.stop('admin', 'assistant-settings', (q) => q.goto('/admin/assistant'));
  // 시험용 공급자가 답하므로 이 자리표시 값은 어디에도 보내지 않는다. 값이 있어야 화면에 도우미가 나온다
  await t.step('placeholder key', async () => {
    const q = await t.as('admin');
    await q.getByLabel('새 API 키').fill('sk-test-placeholder');
    await q.getByRole('button', { name: '설정 저장', exact: true }).click();
    await q.waitForTimeout(1500);
  });
  await t.stop('admin', 'assistant-connected', (q) => q.goto('/admin/assistant'), { brief: true });
  await t.stop('admin', 'assistant-panel', async (q) => {
    await q.goto(`/p/${id}/data`);
    await open(q);
    await expect(q.getByLabel('도우미에게 요청')).toBeVisible();
  });
  const ask = async (text: string) => {
    const q = await t.as('admin');
    await q.getByLabel('도우미에게 요청').fill(text);
    await q.getByRole('button', { name: '보내기', exact: true }).click();
    await q.waitForTimeout(5000);
  };
  await t.stop('admin', 'assistant-question', () =>
    ask('[질문] 이 프로젝트에 필요한 다음 작업을 알려 주십시오.'),
  );
  await t.step('answer', async () => {
    const q = await t.as('admin');
    await q.getByRole('button', { name: '도우미 멈추기' }).click();
  });
  await t.stop('admin', 'assistant-approval', () =>
    ask('[사진 삭제] 불필요한 사진 2장을 삭제해 주십시오.'),
  );
  await t.step('refuse', async () => {
    const q = await t.as('admin');
    await q.locator('[data-approval]').getByRole('button', { name: '거절' }).click();
  });
  await t.stop('admin', 'assistant-refused', async (q) => q.waitForTimeout(2500), { brief: true });
  await t.stop(
    'labeller',
    'assistant-panel',
    async (q) => {
      await q.goto(`/p/${id}/data`);
      await open(q);
      await q.waitForTimeout(1000);
    },
    { brief: true },
  );
}
