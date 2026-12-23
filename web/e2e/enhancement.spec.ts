import { checkReportThemes } from './report';
import { expect, test, type Page } from '@playwright/test';
import { chooseTask } from './home';

// 화질 개선: 사진 복원 프로젝트(시작·사진·만들기·결과), 방법과 미리보기, 검사 전처리, 사진 쌍 학습,
// 검사 영향 확인. 가짜 어댑터 위에서 돈다. 서버 규칙과의 일치는 e2e-http/enhancement.spec.ts가 실제 백엔드로 확인한다.

async function startRestoration(page: Page, query = 'fake=fast') {
  await page.setViewportSize({ width: 1280, height: 1400 });
  await page.goto(`/?${query}`);
  await chooseTask(page, '사진 복원');
  await page.getByLabel('프로젝트 이름').fill('복원 시험');
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  // 사진을 넣는 자리의 제목과 단추가 같은 말을 두 번 하지 않는다
  await expect(page.locator('#dropzone')).toContainText('사진 추가');
  await expect(page.getByText('폴더 선택', { exact: true })).toHaveCount(1);
  await page.getByRole('button', { name: '폴더 선택' }).click();
  await expect(page.getByText('올린 사진 12장')).toBeVisible();
}

test('사진 복원: 방법 목록(설치 상태), 원본과 파생 사진 비교, 원본은 한 번에 볼 수 있다', async ({
  page,
}) => {
  await startRestoration(page);
  await page.getByRole('button', { name: '다음: 학습에서 사진 쌍을 고릅니다' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('화질 개선');
  // 사진 복원 프로젝트는 복원 학습 탭으로 열린다. 방법과 미리보기는 첫 탭에 있다.
  await expect(page.getByRole('tab', { name: '사진 쌍 복원 학습' })).toHaveAttribute(
    'aria-selected',
    'true',
  );
  await page.getByRole('tab', { name: '전처리·미리보기' }).click();
  const methods = page.getByRole('group', { name: '방법과 미리보기' });
  // 확대·학습형 방법은 접혀 있다
  await page.getByText('확대·학습형 방법').click();
  await expect(methods.getByRole('radio')).toHaveCount(10);
  await expect(
    methods.getByRole('radio', { name: /Lanczos 확대.*검사 전처리로는 분류에만/ }),
  ).toBeEnabled();
  // 서버가 설치하지 않은 학습형은 고를 수 없고 이유를 말한다
  const learned = methods.getByRole('radio', { name: /RealESRNet 4배 확대/ });
  await expect(learned).toBeDisabled();
  await expect(methods).toContainText('이 서버에 설치되어 있지 않습니다');
  // 사진 쌍 복원은 모델이 생기기 전에는 고를 수 없다
  await expect(methods.getByRole('radio', { name: /사진 쌍 복원/ })).toBeDisabled();
  await expect(methods).toContainText('‘사진 쌍 복원 학습’에서 먼저 학습하십시오.');
  await expect(methods).toContainText('감마가 1보다 작으면 밝아지고 크면 어두워집니다.');
  // 한계를 숨기지 않고 검사가 좋아진다고 약속하지 않는다
  await expect(page.locator('#main')).toContainText('검사 결과가 좋아졌다고 판단할 수 없습니다');
  await expect(page.locator('#main')).not.toContainText('정확도가 높아집니다');

  await methods.getByRole('radio', { name: /잡음 제거/ }).check({ force: true });
  await expect(page.getByRole('spinbutton', { name: '강도' })).toHaveValue('4');
  await expect(page.getByText('0 초과 16 이하', { exact: true })).toBeVisible();
  await page.getByRole('spinbutton', { name: '강도' }).fill('0');
  await expect(
    page.getByText('강도는 0 초과 16 이하로 입력하십시오.', { exact: true }),
  ).toBeVisible();
  await expect(page.getByRole('button', { name: '미리보기', exact: true })).toBeDisabled();
  await page.getByRole('spinbutton', { name: '강도' }).fill('4');
  await page.getByRole('button', { name: '미리보기', exact: true }).click();

  const compare = page.getByRole('region', { name: '원본과 파생 사진 비교' });
  await expect(compare.getByRole('img', { name: /원본/ })).toBeVisible();
  await expect(compare.getByRole('img', { name: /보정한 사진 \(파생\)/ })).toBeVisible();
  await expect(compare.getByText('파생', { exact: true }).first()).toBeVisible();
  await expect(compare.locator('p[title*="화질 개선 · 파생 사진"]')).toHaveCount(1);

  const toggle = compare.getByRole('radio', { name: /원본 보기 \/ 파생 사진 보기/ });
  expect(
    await toggle.evaluate((el) => {
      const label = el.closest('label')!;
      return label.scrollWidth <= label.clientWidth;
    }),
  ).toBe(true);
  // 슬라이더: 경계를 움직인다
  await compare.getByRole('radio', { name: '슬라이더' }).check({ force: true });
  const slider = compare.getByRole('slider', { name: '원본과 파생 사진의 경계' });
  await slider.focus();
  await page.keyboard.press('ArrowRight');
  await expect(slider).toHaveValue('51');
  // 번갈아 보기: 원본 보기로 바꾸면 파생 표지가 사라지고 원본 표지가 붙는다
  await compare.getByRole('radio', { name: /원본 보기 \/ 파생 사진 보기/ }).check({ force: true });
  await expect(compare.getByText('파생', { exact: true })).toBeVisible();
  await compare.getByRole('button', { name: '원본 보기' }).click();
  await expect(compare.getByRole('button', { name: '파생 사진 보기' })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await expect(compare.getByText('원본', { exact: true })).toBeVisible();
  await expect(compare.getByText('파생', { exact: true })).toHaveCount(0);
  await page.getByRole('spinbutton', { name: '강도' }).fill('5');
  await expect(compare).toHaveCount(0);
  await page.getByRole('button', { name: '미리보기', exact: true }).click();
  await expect(compare).toBeVisible();
  await expect(compare.getByRole('button', { name: '파생 사진 보기' })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await compare.getByRole('radio', { name: '슬라이더' }).check({ force: true });
  await expect(slider).toHaveValue('51');
  await compare.getByRole('button', { name: '크게 보기' }).click();
  await page.getByRole('combobox', { name: '미리볼 사진' }).selectOption({ index: 1 });
  await expect(compare).toHaveCount(0);
  await page.getByRole('button', { name: '미리보기', exact: true }).click();
  await expect(slider).toHaveValue('51');
  await expect(compare.getByRole('button', { name: '화면에 맞추기' })).toBeVisible();
});

test('사진 쌍 학습: 장면이 모자라면 시작할 수 없고, 기준 사진과 합성 열화로 학습해 전후 수치를 본다', async ({
  page,
}) => {
  await startRestoration(page);
  await page.getByRole('button', { name: '다음: 학습에서 사진 쌍을 고릅니다' }).click();
  const section = page.getByRole('region', { name: '사진 쌍 학습' });
  await section.getByRole('radio', { name: /기준 사진 \+ 합성 열화/ }).check({ force: true });
  await expect(section).toContainText('실제 불량·실제 촬영 조건을 대신하지 않습니다');
  const start = section.getByRole('button', { name: '복원 학습 시작' });
  await expect(start).toBeDisabled();
  // 다섯 장: 장면 5개는 모자란다
  const pick = section.getByRole('group', { name: '여러 장 한꺼번에 추가' });
  for (let i = 0; i < 5; i++) await pick.getByRole('checkbox').nth(i).check({ force: true });
  await section.getByRole('button', { name: '고른 5장 추가' }).click();
  await expect(section).toContainText('서로 다른 장면이 6개 이상 필요합니다. 지금 5개입니다.');
  await expect(start).toBeDisabled();
  await pick.getByRole('checkbox').nth(5).check({ force: true });
  await section.getByRole('button', { name: '고른 1장 추가' }).click();
  await expect(section.getByRole('heading', { name: '고른 쌍 6개 · 장면 6개' })).toBeVisible();
  await expect(start).toBeEnabled();
  // 합성 열화 범위가 틀리면 시작할 수 없다
  await section.getByLabel('밝기 비율').fill('0.1');
  await expect(start).toBeDisabled();
  await section.getByLabel('밝기 비율').fill('0.65');
  await start.click();
  // 서버는 상태만 알려 준다: 회차·진행률을 지어내지 않는다
  const status = section.getByRole('status').last();
  await expect(status).toContainText(/대기 중|학습하는 중|학습을 마쳤습니다/);
  await expect(section).toContainText('학습을 마쳤습니다');
  const results = page.getByRole('region', { name: '복원 결과' });
  await expect(results.getByText('합성 열화로 학습했습니다')).toBeVisible();
  await expect(results.getByRole('table').first()).toContainText('15.73');
  await expect(results.getByRole('table').first()).toContainText('26.33');
  await expect(results).toContainText('검사 정확도를 뜻하지 않습니다');
  // 결과 확인에서도 같은 수치
  await page.getByRole('button', { name: '결과 확인으로 이동' }).click();
  await expect(page).toHaveURL(/\/result$/);
  await expect(page.getByRole('heading', { level: 1 })).toContainText(
    '복원 후 기준 사진과의 차이가',
  );
  await expect(
    page.getByRole('region', { name: '복원 결과' }).getByRole('table').first(),
  ).toContainText('26.33');
  await expect(page.locator('.verdict-hero')).toContainText('검증 사진 쌍 1개 · PSNR');
  await expect(page.locator('.verdict-hero')).toContainText(
    '검증 1장 · 시험 1장 중 복원 후 PSNR이 낮아진 사진 0장',
  );
  await checkReportThemes(page);
  await page.getByRole('button', { name: '모델 패키지 열기' }).click();
  await expect(page).toHaveURL(/\/result\/package$/);
});

test('검사 전처리: 기본은 꺼짐이고 학습형은 꺼 두는 이유를 말하며, 설정하고 끌 수 있다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 1400 });
  await page.goto('/p/recent-screw/train/enhancement?fake=fast');
  const status = page.getByRole('region', { name: '검사 전처리' });
  await expect(status.getByText('꺼짐 (기본)')).toBeVisible();
  await expect(status).toContainText('쓰지 않습니다. 원본을 그대로 검사합니다');
  await page.getByRole('radio', { name: /조명 보정/ }).check({ force: true });
  await expect(page.getByRole('spinbutton', { name: '감마' })).toHaveValue('0.7');
  await page.getByRole('button', { name: '이 방법을 검사 전처리로 설정' }).click();
  await expect(
    page.getByText('검사 전처리를 설정했습니다. 다음 학습부터 적용됩니다.'),
  ).toBeVisible();
  await expect(status.getByText('켜짐', { exact: true })).toBeVisible();
  await expect(status).toContainText('조명 보정');
  const apply = page.getByRole('button', { name: '이 방법을 검사 전처리로 설정' });
  await expect(apply).toBeDisabled();
  await page.getByRole('spinbutton', { name: '감마' }).fill('1.8');
  await expect(apply).toBeEnabled();
  await expect(page.getByText('검사 전처리를 설정했습니다. 다음 학습부터 적용됩니다.')).toHaveCount(
    0,
  );
  await page.getByRole('spinbutton', { name: '감마' }).fill('0.7');
  await expect(apply).toBeDisabled();
  await status.getByRole('button', { name: '검사 전처리 끄기' }).click();
  await expect(status.getByText('꺼짐 (기본)')).toBeVisible();
  await expect(status).toContainText('이미 학습한 모델은 학습할 때의 설정을 계속 씁니다.');
  await expect(page.getByText('검사 전처리를 설정했습니다. 다음 학습부터 적용됩니다.')).toHaveCount(
    0,
  );
  await expect(apply).toBeEnabled();
  // 검사 전처리로 설정하기 전에 영향을 확인하라고 안내한다
  await expect(page.locator('#main')).toContainText('검사 영향 확인');
});

test('검출 프로젝트는 크기를 바꾸는 방법을 검사 전처리로 설정할 수 없고 이유를 말한다', async ({
  page,
}) => {
  await page.goto('/p/recent-bracket/train/enhancement?fake=fast');
  await page.getByText('확대·학습형 방법').click();
  await page.getByRole('radio', { name: /바이큐빅 확대/ }).check({ force: true });
  await expect(page.getByRole('button', { name: '이 방법을 검사 전처리로 설정' })).toBeDisabled();
  await expect(page.locator('#main')).toContainText('사진을 확대하는 방법을 쓸 수 없습니다');
});

test('검사 영향 확인: 미검 위험이 커진 불량을 가장 먼저 보이고, 양품으로 본 불량이 늘면 추천하지 않는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 1600 });
  await page.goto('/p/recent-screw/result/enhancement?fake=fast');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('검사 영향 확인');
  await expect(page.locator('#main')).toContainText(
    '보정 없이 판정할 때와 보정해서 판정할 때를 비교',
  );
  await page.getByLabel('설정 이름').fill('대비');
  await page.getByRole('combobox', { name: '보정 방법' }).selectOption('clahe');
  await page.getByRole('button', { name: '검사 영향 확인 실행' }).click();
  const verdict = page.locator('.enh-verdict');
  await expect(verdict).toContainText('이 보정을 추천하지 않습니다');
  await expect(verdict).toContainText('양품으로 본 불량이 늘었습니다');
  const report = page.locator('.enh-impact');
  // 미검 위험이 커진 불량이 표보다 먼저 나온다
  const order = await report.evaluate((el) => {
    const newly = el.querySelector('.enh-new');
    const table = el.querySelector('table');
    return Boolean(
      newly && table && newly.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING,
    );
  });
  expect(order).toBe(true);
  await expect(report.locator('.enh-new')).toContainText('검증: 미검 위험이 커진 불량 2장');
  await expect(report.locator('.enh-new')).toContainText('시험: 미검 위험이 커진 불량 1장');
  await expect(report).toContainText('바뀐 사진의 목록은 나오지 않고 장수만 표시됩니다');
  await expect(report).toContainText('해당 모델을 학습할 때 정한 보정이 적용됩니다');
  await expect(
    page.getByText(/이 비교에서는 원본 사진과 모델에 저장된 보정 설정을 바꾸지 않습니다/),
  ).toBeVisible();
  await expect(report.getByRole('table').first()).toContainText('▲ +2 · 늘었습니다');
  await expect(page.getByText('추천', { exact: true })).toHaveCount(0);

  // 미검 위험이 커진 불량만 있어도 양품으로 본 불량 수가 같아도 추천하지 않는다
  await page.getByRole('combobox', { name: '보정 방법' }).selectOption('sharpen');
  await page.getByRole('button', { name: '검사 영향 확인 실행' }).click();
  await expect(page.locator('.enh-verdict')).toContainText('미검 위험이 커진 불량이 있습니다');
  await expect(page.locator('.enh-verdict')).toContainText('이 보정을 추천하지 않습니다');

  // 학습형은 추천 대상이 아니다
  // 줄어드는 방법은 추천 표시와 함께 한계를 말한다
  await page.getByRole('combobox', { name: '보정 방법' }).selectOption('illumination');
  await page.getByRole('button', { name: '검사 영향 확인 실행' }).click();
  await expect(page.locator('.enh-verdict')).toContainText('늘지 않고 일부 줄었습니다');
  await expect(page.locator('.enh-verdict')).toContainText('새 사진에서도 같다는 보장은 없습니다');
  // 같은 방법이어도 수치를 바꾸면 새 설정의 근거가 될 수 없다.
  await page.getByLabel('감마').fill('2.9');
  await expect(report).toHaveCount(0);
  await expect(page.getByRole('button', { name: '검사 영향 확인 실행' })).toBeEnabled();
});
