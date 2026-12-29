import { expect, test } from '@playwright/test';
import { designate } from './designate';
import { openTool } from './home';

// 결함 생성: 사진과 이름표의 미리보기 패널, 고급 학습의 합성 전용·혼합 모드, 모델의 기록(수).
// 가짜 어댑터 위에서 돈다. 서버 규칙과의 일치는 e2e-http/synthetic.spec.ts가 실제 백엔드로 확인한다.

test('결함 생성 패널: 양품을 골라 미리보기를 만들고 합성 표지와 마스크를 보며, 이름표로 세지 않는다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/data?fake=fast');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  const countBefore = await page.locator('.strip .thumb, [role=listitem]').count();
  await openTool(page, '불량 사진 합성');
  const panel = page.getByRole('dialog', { name: '불량 사진 합성' });
  // 한계를 숨기지 않는다
  await expect(panel).toContainText('실제 불량을 대신하지 않습니다');
  await expect(panel).toContainText('실제 불량은 모두 표시했지만 양품도 모두 거부');
  // 종류는 서버 스키마의 여덟 가지
  for (const k of ['긁힘', '균열', '반점', '얼룩', '깨짐', '눌림', '변색', '이물'])
    await expect(panel.getByRole('checkbox', { name: k })).toBeChecked();

  // 범위가 틀리면 만들 수 없다
  await panel.getByRole('group', { name: '크기 (원본 픽셀)' }).getByLabel('최대').fill('4');
  await expect(panel.getByRole('button', { name: '미리보기 만들기' })).toBeDisabled();
  await expect(panel.getByText(/크기는 3~1024 사이의 정수/)).toBeVisible();
  await panel.getByRole('group', { name: '크기 (원본 픽셀)' }).getByLabel('최대').fill('36');

  await panel.getByRole('button', { name: '미리보기 만들기' }).click();
  const preview = panel.getByRole('region', { name: '합성 미리보기' });
  await expect(preview).toBeVisible();
  await expect(preview.getByText('합성', { exact: true }).first()).toBeVisible();
  await expect(preview.getByRole('img', { name: /SYNTHETIC 표시/ })).toBeVisible();
  await expect(preview).toContainText('이름표 수, 확인한 사진 수에 세지 않습니다');
  await expect(preview).toContainText('합성 출처가 들어 있어 일반 사진 가져오기는 거절');

  // 마스크를 미리보기 위에 겹쳐 본다
  await expect(preview.locator('.synthetic-mask')).toHaveCount(0);
  await preview.getByRole('checkbox', { name: '달라진 픽셀 보이기' }).check();
  await expect(preview.locator('.synthetic-mask')).toBeVisible();
  await preview.getByRole('checkbox', { name: '달라진 픽셀 보이기' }).uncheck();
  await expect(preview.locator('.synthetic-mask')).toHaveCount(0);

  // 같은 시작값은 같은 결과, 다른 시작값은 새 미리보기
  const first = await preview.getByRole('img', { name: /SYNTHETIC 표시/ }).getAttribute('src');
  await panel.getByRole('button', { name: '다른 시작값' }).click();
  await expect
    .poll(async () => preview.getByRole('img', { name: /SYNTHETIC 표시/ }).getAttribute('src'))
    .not.toBe(first);

  // 합성 사진은 사진 목록에 들어가지 않는다
  expect(await page.locator('.strip .thumb, [role=listitem]').count()).toBe(countBefore);
});

test('고급 학습: 합성 전용·혼합 모드와 규칙, 모델의 기록(양품·실제 불량·생성 결함 수)', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/train/advanced/settings?fake=fast');
  const main = page.locator('#main');
  // 결함 생성은 패치 모델에만 있다
  await expect(main.getByText('불량 사진 합성 학습 (실험)')).toHaveCount(0);
  await main.getByText(/실험용 모델 \d+개 보기/).click();
  await main.getByRole('radio', { name: /원본 패치 경량형/ }).check({ force: true });
  const section = main.locator('.synthesis-training');
  await expect(section).toBeVisible();
  await expect(section).toContainText('실제 불량은 기본적으로 평가에만 쓰입니다.');
  await expect(section.getByRole('radio', { name: /사용 안 함/ })).toBeChecked();
  await expect(section).toContainText(
    '합성은 학습을 보조하는 실험이며 실제 불량을 대신하지 않습니다',
  );

  await section.getByRole('radio', { name: /합성 전용/ }).check({ force: true });
  await expect(section.getByLabel('학습 분할 실제 불량을 직접 쓸 확률')).toHaveCount(0);
  await section.getByRole('radio', { name: /혼합/ }).check({ force: true });
  await expect(section.getByLabel('학습 분할 실제 불량을 직접 쓸 확률')).toBeVisible();
  // 붙여넣기는 영역 분할에서만
  await expect(section.getByLabel('합성에 실제 불량을 붙여넣을 확률')).toBeDisabled();
  await section.getByRole('radio', { name: /합성 전용/ }).check({ force: true });
  await section.getByLabel('양품 타일 하나당 생성 수').fill('0');
  await main.getByRole('button', { name: '이 설정으로 학습' }).click();
  await expect(main.getByText(/양품당 생성 수는 0 초과/)).toBeVisible();
  await section.getByLabel('양품 타일 하나당 생성 수').fill('0.5');

  const posted: string[] = [];
  page.on('request', (r) => {
    if (r.method() === 'POST' && r.url().includes('/training')) posted.push(r.postData() ?? '');
  });
  await main.getByRole('button', { name: '이 설정으로 학습' }).click();
  await expect(page).toHaveURL(/\/result\/model\//, { timeout: 40_000 });
  const line = page.locator('.result-model-line');
  await expect(line).toContainText('운영 모델이 아닙니다');
  await designate(page, line.getByRole('button', { name: '운영 모델로 지정…' }));
  await expect(line).toContainText('운영 중');
  await line.getByRole('link', { name: '운영 모델 결과 보기' }).click();

  // 결과 화면의 사용 모델 아래에 모드와 수가 있다 (가짜 어댑터는 새로 고치면 상태가 사라지므로 같은 화면에서 본다)
  await page.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
  const record = page.getByRole('region', { name: '불량 사진 합성 기록' }).first();
  await expect(record).toContainText('합성 전용');
  await expect(record).toContainText('양품 원본');
  await expect(record).toContainText('실제 불량');
  await expect(record).toContainText('합성한 불량');
  await expect(record).toContainText('합성한 불량은 이름표나 실제 불량으로 세지 않습니다');
  void posted;
});

test('합성 설정을 고치면 이전 결과가 사라지고 시작값은 서버가 받는 정수 범위에 머문다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/data?fake=fast');
  await openTool(page, '불량 사진 합성');
  const panel = page.getByRole('dialog', { name: '불량 사진 합성' });
  const seed = panel.getByLabel('무작위 시작값');
  const next = panel.getByRole('button', { name: '다른 시작값' });
  const make = panel.getByRole('button', { name: '미리보기 만들기' });
  const preview = panel.getByRole('region', { name: '합성 미리보기' });
  await make.click();
  await expect(preview).toBeVisible();
  await panel.getByRole('checkbox', { name: '긁힘' }).uncheck();
  await expect(preview).toHaveCount(0);
  await make.click();
  await expect(preview).toBeVisible();
  await seed.fill('2147483647');
  await expect(preview).toHaveCount(0);
  await expect(make).toBeEnabled();
  await next.click();
  await expect(seed).toHaveValue('0');
  await expect(preview).toBeVisible();
  for (const value of ['2147483648', '-1', '0.5', '']) {
    await seed.fill(value);
    await expect(preview).toHaveCount(0);
    await expect(make).toBeDisabled();
    await expect(seed).toHaveAttribute('aria-invalid', 'true');
    await expect(panel.getByRole('alert')).toContainText('0부터 2,147,483,647까지');
  }
  await next.click();
  await expect(seed).toHaveValue('0');
  await expect(preview).toBeVisible();
});
