import { resultInspection } from './result-actions';
import { expect, test, type Locator, type Page } from '@playwright/test';

// 현장 근거: 보류 → 현장 확인으로 열림 → 표본에서 놓친 불량으로 다시 닫힘. 가짜 어댑터의 record=field-evidence 장면.
// 검증 불량 60개·앞선 현장 확인 100묶음(놓침 0)·목표 4.8%로 보류에서 시작해 불량 1묶음을 더 확인하면 열리고(서버 규칙 101묶음), 연 뒤 20장마다 1장(1번)이 표본이다.
// 가짜 어댑터의 상태는 한 번 연 화면 안에서만 이어지므로 한 시험 안에서는 주소를 다시 열지 않고 눌러서 옮긴다.

const SCENE = '?fake=fast&record=field-evidence';
const evidence = (page: Page) => page.getByRole('region', { name: '자동 합격' });
const h1 = (page: Page) => page.getByRole('heading', { level: 1 });

/** 사진 n장을 올려 검사를 시작하고 끝날 때까지 기다린다 */
async function inspectUploads(page: Page, n: number) {
  await expect(h1(page)).toHaveText('폴더 검사');
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    page.getByRole('button', { name: '사진 선택' }).click(),
  ]);
  await chooser.setFiles(
    Array.from({ length: n }, (_, i) => ({
      name: `LOT7_${i + 1}.png`,
      mimeType: 'image/png',
      buffer: Buffer.from('x'.repeat(2400 + i)),
    })),
  );
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(h1(page)).toHaveText('검사를 마쳤지만 확인할 사진이 남아 있습니다', {
    timeout: 15_000,
  });
}

/** 이어하기의 이 프로젝트 줄 (위 확인 목록에 나온 프로젝트는 모두 보기에서만 보인다) */
async function openResume(page: Page) {
  await expect(page.locator('.recent-foot, .recent-row').first()).toBeVisible();
  const all = page
    .getByRole('region', { name: '이어하기' })
    .getByRole('button', { name: /^프로젝트 모두 보기/ });
  if (await all.count()) await all.click();
}
const resumeRow = (page: Page) => page.locator('.recent-row', { hasText: '2라인 나사 검사' });

/** 한 장씩 확인에서 지금 사진을 확정한다 (다음 사진으로 넘어가면 번호가 바뀐다) */
async function decide(page: Page, heading: Locator, choice: '합격' | '불합격', last = false) {
  const before = await heading.innerText();
  const button = page.getByRole('button', { name: `${choice}으로 확정`, exact: true });
  await button.click();
  // 모델이 불량으로 본 사진의 합격은 한 번 더 눌러야 기록된다
  if (choice === '합격' && (await page.locator('.decide-armed').count()) > 0) await button.click();
  if (!last) await expect(heading).not.toHaveText(before);
  else await expect(page.locator('.decide-status')).toContainText(`확정함: ${choice}`);
}

test('결과 화면에 다시 들어오면 새 근거를 받기 전까지 이전 허용 상태를 표시하지 않는다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result?fake=slow&record=field-evidence&role=manager');
  await expect(evidence(page)).toBeVisible();
  await page.getByRole('button', { name: '운영', exact: true }).click();
  await expect(h1(page)).toHaveText('운영 현황');
  await page.getByRole('button', { name: '결과 확인', exact: true }).click();
  await expect(page.getByText('결과를 불러오는 중…')).toBeVisible();
  await expect(evidence(page)).toHaveCount(0);
  await expect(evidence(page).getByText('보류', { exact: true })).toBeVisible();
});

test('보류 → 현장 확인으로 열림 → 표본에서 놓친 불량으로 다시 닫힘: 근거·알림·사진이 같은 이야기를 한다', async ({
  page,
}) => {
  await page.goto(`/p/recent-screw/result${SCENE}&role=manager`);
  const box = evidence(page);
  // 1. 보류: 한 줄은 그대로 짧다 (현장 확인도 센다)
  await expect(box.getByText('보류', { exact: true })).toBeVisible();
  await expect(box).toContainText(
    '불량 부품 1개를 더 확인하고 하나도 놓치지 않으면 자동 합격이 열립니다',
  );
  await expect(box.getByRole('progressbar')).toHaveAttribute(
    'aria-label',
    '자동 합격에 필요한 불량 부품 101개 중 100개 확인',
  );
  const height = (await box.boundingBox())?.height ?? 999;
  expect(height).toBeLessThan(240);
  await box.getByRole('button', { name: /근거 보기/ }).click();
  await expect(box).toContainText('학습 때 검증한 불량 중 독립 표본');
  await expect(box).toContainText('모델 선택에 쓴 검증 사진은 독립 표본에서 제외합니다');
  await expect(box).toContainText('60개 (모두 막음)');
  await expect(box).toContainText('현장에서 확인한 불량');
  await expect(box).toContainText('부품 100개 (모두 막음)');
  // 처음 열기 전에는 표본 줄이 없다
  await expect(box).not.toContainText('연 뒤의 표본 확인');

  // 2. 보류 중 검사: 모든 사진을 사람이 확인한다
  await (await resultInspection(page)).click();
  await inspectUploads(page, 5);
  await expect(page.locator('.held-note').first()).toContainText('자동 합격 보류 중');
  await page.getByRole('button', { name: '확인 시작' }).click();
  const heading = page.locator('.review h2');
  // 불량 가능성이 가장 높은 사진(5번)이 먼저: 불량으로 확정. 앞선 사진이 확인되기 전에는 근거에 더하지 않는다.
  await expect(heading).toHaveText(/No\. 5$/);
  await expect(page.locator('.audit-mark')).toHaveCount(0);
  await decide(page, heading, '불합격');
  for (let i = 0; i < 3; i++) await decide(page, heading, '합격');
  await decide(page, heading, '합격', true);
  await page.getByRole('button', { name: '목록으로' }).click();

  // 3. 열림: 결과의 근거는 현장 확인 1개를 따로 센다
  await page.locator('.held-note').first().getByRole('link', { name: '근거 보기' }).click();
  await expect(box.getByText('허용', { exact: true })).toBeVisible();
  await expect(box.getByRole('progressbar')).toHaveCount(0);
  await expect(box).toContainText('현장에서 확인한 불량');
  await expect(box).toContainText('부품 101개 (모두 막음)');
  await expect(box).toContainText('양품으로 확인한 4개는 작업량에는 들어가지만');
  await expect(box).toContainText('아직 뽑힌 사진이 없습니다');
  // 3-1. 오늘: 열림 알림(field_gate_opened)이 무엇에 근거했는지 말한다
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  const opened = page.locator('.field-notice');
  await expect(opened).toContainText('자동 합격을 열었습니다');
  await expect(opened).toContainText('근거: 현장에서 확인한 불량 부품 101개, 놓친 것 없음.');
  await opened.getByRole('link', { name: '근거 보기' }).click();
  await expect(box.getByText('허용', { exact: true })).toBeVisible();

  // 4. 연 뒤의 검사: 1번이 표본 확인, 나머지는 자동 합격
  await (await resultInspection(page)).click();
  await inspectUploads(page, 3);
  const sampled = page.locator('table.run-table tbody tr', { hasText: '표본 확인' });
  await expect(sampled).toHaveCount(1);
  await expect(sampled.locator('.suspicion')).toHaveCount(0);
  await expect(page.locator('.held-note')).toHaveCount(0);
  await page.getByRole('button', { name: '확인 시작' }).click();
  const mark = page.locator('.audit-mark');
  await expect(mark).toContainText('표본 확인');
  await expect(mark).toContainText('무작위로 뽑은 사진입니다. 불량으로 보여서 고른 것이 아닙니다.');
  // 표본이라고 모델 판정을 더 드러내지 않는다: 다른 재검과 같은 도장 하나, 모델이 양품으로 봤다는 문장 없음
  const side = page.locator('.review-side');
  await expect(side.locator('.review-verdict')).toContainText('재검');
  await expect(side).toContainText('표본 확인 사진이므로 모델 판단을 보이지 않습니다.');
  await expect(side).not.toContainText('모델은 합격으로 보았습니다');
  await expect(side).not.toContainText(/(양품|불량) · 확신도/);
  await expect(side).not.toContainText('불량 가능성');
  await expect(page.locator('.review-notes')).not.toContainText('불량 가능성이 높은 순서');
  await expect(side.locator('.suspicion')).toHaveCount(0);
  await expect(side.getByRole('checkbox')).toHaveCount(0);
  await decide(page, heading, '불합격', true);
  await page.getByRole('button', { name: '목록으로' }).click();

  // 5. 오늘: 담당자에게 알림 한 줄, 이어하기에 보류 표시
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  const notice = page.locator('.field-notice');
  await expect(notice).toHaveCount(1);
  await expect(notice).toContainText(
    '표본 확인에서 놓친 불량이 확인되어 자동 합격을 다시 닫았습니다',
  );
  // 보류는 재검 목록 위나 자동 합격 목록 가운데 한 곳에서만 말한다 (이어하기 줄은 되풀이하지 않는다)
  const held = page.locator('.queue-held, .pass-line').filter({ hasText: '2라인 나사 검사' });
  await expect(held).toHaveCount(1);
  await expect(held).toContainText('보류');
  await openResume(page);
  await expect(resumeRow(page)).not.toContainText('자동 합격 보류');

  // 6. 근거 보기: 쉬운 이유, 날짜, 그 사진으로
  await notice.getByRole('link', { name: '근거 보기' }).click();
  await expect(box.getByText('보류', { exact: true })).toBeVisible();
  await expect(box).toContainText('현장 확인에서 놓친 불량이 나와 자동 합격을 다시 닫았습니다');
  const closed = box.locator('.evidence-closed');
  await expect(closed).toContainText(
    '표본 확인에서 놓친 불량 1개가 확인되어 자동 합격을 닫았습니다',
  );
  await expect(closed).toContainText(/\d{4}-\d{2}-\d{2} \d{2}:\d{2}에 확인/);
  await expect(box).toContainText('1개 뽑음 · 불량 0개 막음 · 1개 놓침 · 양품 0개');
  await closed.getByRole('link', { name: '그 사진 보기' }).click();
  await expect(page.getByRole('heading', { level: 1, name: '검사 기록의 사진' })).toHaveCount(1);
  await expect(heading).toHaveText(/No\. 1$/);
  await expect(mark).toContainText('표본 확인');
  await expect(page.locator('.decide-status')).toContainText('확정함: 불합격');

  // 7. 알림을 닫으면 다시 뜨지 않는다
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  await notice.getByRole('button', { name: '알림 닫기' }).click();
  await expect(notice).toHaveCount(0);
});

test('담당자가 아니면 알림이 없고, 일하는 화면의 보류 한 줄은 요약의 값을 쓴다', async ({
  page,
}) => {
  await page.goto(`/p/recent-screw/result${SCENE}&role=team`);
  await expect(evidence(page).getByText('보류', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  await expect(page.locator('.field-notice')).toHaveCount(0);
  await openResume(page);
  await expect(resumeRow(page)).toContainText('자동 합격 보류');
});

test('프로젝트 설정: 표본 비율의 뜻과 한계, 양품만 시작의 두 방식과 그 대가', async ({ page }) => {
  await page.goto('/p/recent-screw/settings?fake=fast&role=manager');
  const card = page.getByRole('region', { name: '자동 합격 기준' });
  const share = card.getByRole('spinbutton', { name: '표본 확인 비율 (%)' });
  await expect(share).toHaveValue('5');
  await expect(card).toContainText('무작위로 뽑아 사람이 확인합니다');
  await expect(card).toContainText('표본에서 놓친 불량이 확인되면 즉시 알리고');
  await expect(card).toContainText('아주 많은 사진을 검사한 뒤에야 드러납니다');
  // 양품/불량 분류에는 양품만 시작 방식이 없다
  await expect(card.getByRole('radio')).toHaveCount(0);
  const save = card.getByRole('button', { name: '저장', exact: true });
  await expect(save).toBeDisabled();
  await share.fill('0');
  await expect(card).toContainText('1~100 사이의 정수로 입력하십시오.');
  await expect(save).toBeDisabled();
  await share.fill('10');
  await save.click();
  await expect(card).toContainText('저장했습니다: 표본 확인 비율.');

  await page.goto('/p/sample-anomaly/settings?fake=fast&role=manager');
  const anomaly = page.getByRole('region', { name: '자동 합격 기준' });
  const review = anomaly.getByRole('spinbutton', { name: '확인으로 보낼 양품 비율 (%)' });
  const original = await review.inputValue();
  await review.fill('4.5');
  await expect(review).toHaveAttribute('aria-invalid', 'true');
  await expect(anomaly).toContainText('0~100 사이의 정수로 입력하십시오.');
  await expect(anomaly.getByRole('button', { name: '저장', exact: true })).toBeDisabled();
  await review.fill(original);
  const pass = anomaly.getByRole('radio', { name: /불량 검증 없음/ });
  const hold = anomaly.getByRole('radio', { name: /검증될 때까지 보류/ });
  // 기본은 검증될 때까지 보류이고, 그 대가는 서버 규칙의 수(목표 5%에서 놓침 없이 97묶음)로 말한다
  await expect(hold).toBeChecked();
  // 이상 영역에는 불량 검증 없이 합격을 허용하는 시작 방식이 없고, 그 이유를 화면이 말한다
  await expect(pass).toHaveCount(0);
  await expect(anomaly).toContainText(
    '불량 검증 없이 합격을 허용하는 시작 방식은 제공하지 않습니다',
  );
  const offset = await hold.evaluate((input) => {
    const hint = document.getElementById(input.getAttribute('aria-describedby')!);
    return hint!.getBoundingClientRect().top - input.getBoundingClientRect().bottom;
  });
  expect(offset).toBeGreaterThan(0);
  await expect(hold).toHaveAccessibleName('검증될 때까지 보류 (기본)');
  await expect(hold).toHaveAccessibleDescription(/놓친 불량 없이 불량 부품 97개/);
  const target = anomaly.getByRole('spinbutton', { name: '목표 미검률 (%)' });
  await target.fill('0.1');
  await expect(hold).toHaveAccessibleDescription(/불량 부품 4,990개.*목표 미검률 0\.1% 기준/);
  await target.fill('0.15');
  await expect(hold).toHaveAccessibleDescription(/목표 미검률을 올바르게 입력하면/);
  await target.fill('5');
  await expect(anomaly).toContainText(
    '놓친 불량 없이 불량 부품 97개를 확인해야 자동 합격이 열립니다',
  );
});

test('담당자가 아니면 프로젝트 설정 자체가 열리지 않는다 (표본 설정도 없다)', async ({ page }) => {
  await page.goto('/p/recent-screw/settings?fake=fast&role=team');
  await expect(page.getByRole('spinbutton', { name: '표본 확인 비율 (%)' })).toHaveCount(0);
});

test('근거에 들어가지 않은 놓침은 판정 정정과 모델 지정 두 곳을 안내한다', async ({ page }) => {
  await page.goto(`/p/recent-screw/result${SCENE},unmeasured-miss&role=manager`);
  const box = evidence(page);
  await expect(box.getByRole('link', { name: '잘못 기록한 판정 바로잡기' })).toHaveAttribute(
    'href',
    '/p/recent-screw/operate/records',
  );
  await expect(box.getByRole('link', { name: '새 운영 모델 지정' })).toHaveAttribute(
    'href',
    '/p/recent-screw/operate/model',
  );
  await expect(box.getByRole('progressbar')).toHaveCount(0);
});
