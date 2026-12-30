import { test, type Page } from '@playwright/test';
import { button, open, scene, state, type Who } from './kit';

/**
 * 자료를 조금 더 만드는 장면: 도우미, 품목 평가표, 모델 비교, 두 번째 확인, 새 사용자, 검사 영역.
 * 서버는 ASSISTANT=1로 띄운다. 도우미의 답은 이 서버 안의 모의 공급자가 만들고, 밖으로 나가는 요청은 없다.
 */
const main = `/p/${state.main}`;
const radio = (p: Page, name: string | RegExp) =>
  p.getByRole('radio', { name }).first().click({ force: true });
const panel = async (p: Page) => {
  const toggle = p.locator('.assistant-toggle');
  await toggle.waitFor();
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
  return p.locator('#assistant-panel');
};
const ask = async (p: Page, text: string) => {
  const box = await panel(p);
  await box.getByLabel('도우미에게 요청').fill(text);
  await box.getByRole('button', { name: '보내기', exact: true }).click();
  await p.waitForTimeout(6000);
};

const before: [string, Who, string, (p: Page) => Promise<unknown>][] = [
  [
    'compare-unseen',
    'quality',
    `${main}/operate/model`,
    async (p) => {
      const boxes = p.getByRole('checkbox', { name: /비교에 넣기/ });
      // 사진 구성이 다른 두 모델
      await boxes.nth(1).check();
      await boxes.nth(2).check();
      await button(p, /학습하지 않은 사진 .*으로 비교/).click();
      await p
        .getByRole('region', { name: '학습하지 않은 사진 비교 결과' })
        .waitFor({ timeout: 90_000 });
      await p
        .getByRole('region', { name: '학습하지 않은 사진 비교 결과' })
        .scrollIntoViewIfNeeded();
    },
  ],
  [
    'sheet-made',
    'quality',
    `${main}/operate/model/evaluation`,
    async (p) => {
      await button(p, '평가표 만들기').click();
      await p.waitForTimeout(4000);
    },
  ],
  ['label-agreement', 'quality', `${main}/label-quality`, (p) => radio(p, '일치 점수')],
  ['label-workload', 'quality', `${main}/label-quality`, (p) => radio(p, '사람별 작업량')],
  [
    'label-asks',
    'labeller',
    '/',
    async (p) => {
      await button(p, /맡고 확인 시작/).click();
      await p.waitForTimeout(2500);
    },
  ],
  [
    'region-drawn',
    'quality',
    `${main}/settings/region`,
    async (p) => {
      await button(p, /^검사 영역/).click();
      const box = (await p.locator('.zs-viewport').first().boundingBox())!;
      await p.mouse.move(box.x + box.width * 0.3, box.y + box.height * 0.25);
      await p.mouse.down();
      await p.mouse.move(box.x + box.width * 0.7, box.y + box.height * 0.75, { steps: 8 });
      await p.mouse.up();
    },
  ],
  [
    'user-temporary',
    'admin',
    '/admin/users',
    async (p) => {
      await button(p, '사용자 추가').click();
      await p.getByLabel('로그인 아이디').first().fill('new.person');
      await button(p, '임시 비밀번호 만들기').click();
      // 만든 비밀번호는 캡처에 남기지 않는다
      await p.locator('input').evaluateAll((all) =>
        all.forEach((i) => {
          if (/비밀번호/.test((i as HTMLInputElement).labels?.[0]?.textContent ?? ''))
            (i as HTMLElement).style.filter = 'blur(6px)';
        }),
      );
    },
  ],
  ['tools-menu', 'quality', `${main}/data`, async (p) => button(p, /^도구/).click()],
  [
    'import-labelled',
    'quality',
    `/p/${state.long}/data`,
    async (p) => button(p, '이름표가 있는 폴더 가져오기').click(),
  ],
  [
    'delete-project',
    'admin',
    '/',
    async (p) => {
      await button(p, /더보기$/).click();
      await p.getByRole('menuitem').last().click();
      await p.waitForTimeout(1500);
    },
  ],
  ['result-explain', 'quality', `${main}/result`, async (p) => button(p, /근거 보기/).click()],
  [
    'records-detail',
    'quality',
    `${main}/operate/records`,
    async (p) =>
      button(p, /상세 보기/)
        .or(p.getByText('상세 보기'))
        .first()
        .click(),
  ],
];
for (const [name, ...rest] of before) test(name, ({ browser }) => scene(browser, name, ...rest));

test.describe('도우미', () => {
  test.describe.configure({ mode: 'serial' });
  test('assistant-connect', async ({ browser }) => {
    const page = await open(browser, 'admin');
    await page.goto('/admin/assistant');
    const token = (await page.context().cookies()).find((c) => c.name.endsWith('mv-csrf'))!.value;
    const put = await page.request.put('/api/v2/assistant/settings', {
      headers: { 'X-CSRF-Token': token, Origin: process.env.URL! },
      data: { key: 'sk-test-placeholder' },
    });
    if (!put.ok()) throw new Error(`도우미를 연결하지 못했습니다: ${put.status()}`);
    await page.context().close();
  });
  // 승인을 기다리는 요청이 있으면 새로 물을 수 없어 승인은 물음 뒤에 둔다
  const talks: [string, Who, string, (p: Page) => Promise<unknown>][] = [
    ['assistant-settings', 'admin', '/admin/assistant', async (p) => p.waitForTimeout(500)],
    ['assistant-open', 'quality', `${main}/data`, panel],
    ['assistant-list', 'quality', '/', (p) => ask(p, '[프로젝트 목록] 프로젝트를 보여 주십시오.')],
    [
      'assistant-question',
      'quality',
      `${main}/result`,
      (p) => ask(p, '[질문] 어느 모델을 볼까요?'),
    ],
    [
      'assistant-approve',
      'quality',
      `${main}/settings`,
      (p) => ask(p, '[목표 변경] 놓친 불량 비율 목표를 바꿔 주십시오.'),
    ],
    ['assistant-operate', 'inspector', `${main}/operate`, panel],
  ];
  for (const [name, ...rest] of talks) test(name, ({ browser }) => scene(browser, name, ...rest));
});

/** 새 학습의 진행. 자료를 바꾸는 유일한 장면이라 마지막에 둔다. */
test('train-running', async ({ browser }) => {
  await scene(browser, 'train-running', 'quality', `/p/${state.broken}/train`, async (p) => {
    await button(p, '다시 학습').click();
    await p.waitForTimeout(5000);
  });
});
