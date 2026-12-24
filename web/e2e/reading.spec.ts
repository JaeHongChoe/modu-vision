import { readFileSync } from 'node:fs';
import { transcriptFile } from '../src/messages.smallrows';
import { checkReportThemes } from './report';
import { expect, test, type Page } from '@playwright/test';
import { chooseTask, openMoreTasks } from './home';

// 문자 읽기: 시작, 영역과 규칙, 정답과 리더 만들기, 읽기 결과, 전사 확정, 폴더 검사. 가짜 어댑터 위에서 돈다.

async function startReading(page: Page, query = 'fake=fast') {
  await page.setViewportSize({ width: 1280, height: 1200 });
  await page.goto(`/?${query}`);
  await chooseTask(page, '문자 읽기');
  await page.getByLabel('프로젝트 이름').fill('로트 번호 읽기');
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  await page.getByRole('button', { name: '폴더 선택' }).first().click();
  await expect(page.getByText('사진 (8장)')).toBeVisible();
}

async function drag(page: Page, from: [number, number], to: [number, number]) {
  const stage = page.getByRole('application', { name: /참조 사진 위의 영역 편집/ });
  const box = await stage.boundingBox();
  if (!box) throw new Error('편집 영역이 없습니다');
  await page.mouse.move(box.x + box.width * from[0], box.y + box.height * from[1]);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * to[0], box.y + box.height * to[1], { steps: 5 });
  await page.mouse.up();
}

test('영역을 끌어 그리고 키보드로 옮기며 규칙을 정한다', async ({ page }) => {
  await startReading(page);
  await expect(page.getByRole('button', { name: '다음: 학습' })).toBeDisabled();
  await expect(page.getByText('읽을 영역이 하나 이상 있어야 합니다.')).toBeVisible();
  await drag(page, [0.06, 0.15], [0.94, 0.52]);
  const region = page.getByRole('button', { name: /^영역 1 왼쪽/ });
  await expect(region).toBeVisible();
  const before = await region.getAttribute('aria-label');
  await region.focus();
  await page.keyboard.press('ArrowRight');
  await page.keyboard.press('Shift+ArrowDown');
  const after = await page.getByRole('button', { name: /^영역 1 왼쪽/ }).getAttribute('aria-label');
  expect(after).not.toBe(before);
  await page.keyboard.press('Control+ArrowLeft');
  // 너무 작은 영역은 만들어지지 않는다
  await drag(page, [0.5, 0.8], [0.51, 0.81]);
  await expect(page.getByRole('button', { name: /^영역 2 왼쪽/ })).toHaveCount(0);
  await page.getByLabel('형식', { exact: true }).fill('KA-######');
  await expect(page.getByText('점수 하한 0.65', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '다음: 학습' })).toBeEnabled();
  // 지우기
  await region.focus();
  await page.keyboard.press('Delete');
  await expect(page.getByRole('button', { name: /^영역 1 왼쪽/ })).toHaveCount(0);
});

test('자동 검출 제안은 채택하기 전까지 영역이 아니다', async ({ page }) => {
  await startReading(page);
  await page.getByRole('button', { name: '자동 검출 제안 받기' }).click();
  await expect(page.getByRole('heading', { name: '자동 검출 제안' })).toBeVisible();
  await expect(page.getByText('KA-387600').first()).toBeVisible();
  await expect(page.getByRole('button', { name: /^영역 1 왼쪽/ })).toHaveCount(0);
  await page.getByRole('button', { name: '영역으로 채택' }).first().click();
  await expect(page.getByRole('button', { name: /^영역 1 왼쪽/ })).toBeVisible();
});

test('설치되지 않은 문자 읽기와 화질 개선은 선택할 수 없다', async ({ page }) => {
  await page.goto('/?fake=fast,ocr-missing,enhancement-engine-missing');
  await openMoreTasks(page);
  await expect(page.getByRole('radio', { name: /^문자 읽기/ })).toBeDisabled();
  await expect(page.getByRole('radio', { name: /^사진 복원/ })).toBeDisabled();
  await expect(page.getByText(/관리자에게 문자 읽기 모델 설치/)).toBeVisible();
});

test('정답으로 리더를 만들고, 읽은 결과와 전사 확정, 폴더 검사까지 걷는다', async ({ page }) => {
  await startReading(page);
  await drag(page, [0.06, 0.15], [0.94, 0.52]);
  await drag(page, [0.06, 0.58], [0.62, 0.86]);
  await page.getByLabel('형식', { exact: true }).first().fill('KA-######');
  await page.getByLabel('기대값').nth(1).fill('LOT 12');
  await page.getByRole('button', { name: '다음: 학습' }).click();
  await expect(page.getByRole('heading', { level: 1, name: '학습', exact: true })).toBeVisible();
  // 정답이 없으면 만들 수 없고 이유를 말한다
  await expect(page.getByRole('button', { name: '리더 만들기' })).toBeDisabled();
  await expect(page.locator('.footbar .why')).toContainText('정답 사진이 없습니다');
  for (let i = 0; i < 6; i++) {
    await page.getByLabel('정답 사진 추가').selectOption({ index: 1 });
  }
  await expect(page.getByText('정답 사진 6장')).toBeVisible();
  await expect(page.locator('.footbar .why')).toContainText('정답이 빈 영역');
  const names = await page.locator('.region-rule .mono').allTextContents();
  expect(names.length).toBeGreaterThanOrEqual(6);
  for (let i = 0; i < 6; i++) {
    await page.getByLabel(`lot-00${i}.png의 영역 1 정답`).fill(`KA-38760${i}`);
    await page.getByLabel(`lot-00${i}.png의 영역 2 정답`).fill('LOT 12');
  }
  await page.getByRole('button', { name: '리더 만들기' }).click();
  await expect(page.getByRole('heading', { name: '리더를 만들었습니다' })).toBeVisible();
  await expect(page.getByText(/점수 0\.900 초과/).first()).toBeVisible();
  await page.getByRole('button', { name: '결과 확인으로 이동' }).click();

  // 읽기: 점수가 낮은 글자가 있으면 가장 낮은 문자를 말하고 재검이다
  await expect(page.getByText(/^결과 확인 · /)).toBeVisible();
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await checkReportThemes(page);
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '사진 고르기' }).click();
  await (
    await chooser
  ).setFiles({
    name: 'lot-weak-387601.png',
    mimeType: 'image/png',
    buffer: Buffer.from('x'),
  });
  await expect(page.getByText(/가장 낮은 문자는 5번째/)).toBeVisible();
  await expect(page.getByRole('heading', { name: /^사진 판정/ }).locator('..')).toContainText(
    '재검',
  );
  const chooser2 = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '사진 고르기' }).click();
  await (
    await chooser2
  ).setFiles({ name: 'lot-387601.png', mimeType: 'image/png', buffer: Buffer.from('x') });
  await expect(page.getByRole('heading', { name: /^사진 판정/ }).locator('..')).toContainText(
    '합격',
  );

  // 학습 정답을 이어 받고, 내용을 바꾸면 임시 저장한 뒤 확정한다.
  await expect(page.getByLabel('영역 1 전사')).toHaveValue('KA-387600');
  await expect(page.getByLabel('영역 2 전사')).toHaveValue('LOT 12');
  await expect(page.getByRole('button', { name: '확정', exact: true })).toBeEnabled();
  await page.getByLabel('영역 1 전사').fill('KA-387699');
  await expect(page.getByRole('button', { name: '확정', exact: true })).toBeDisabled();
  await page.getByRole('button', { name: '임시 저장' }).click();
  await expect(page.getByText('임시 저장했습니다.')).toBeVisible();
  await page.getByRole('button', { name: '확정', exact: true }).click();
  await expect(page.getByText('확정한 전사: KA-387699 · LOT 12')).toBeVisible();
  await expect(page.getByText('학습 때 입력한 정답: KA-387600 · LOT 12')).toBeVisible();
  await expect(page.getByText('학습 때 입력한 정답에서 수정했습니다.')).toBeVisible();
  // 서식은 스프레드시트 프로그램이 UTF-8로 여는 표시로 시작한다
  const saved = page.waitForEvent('download');
  await page.getByRole('button', { name: '현재 사진 목록으로 서식 만들기' }).click();
  const template = readFileSync(await (await saved).path());
  expect([...template.subarray(0, 3)]).toEqual([0xef, 0xbb, 0xbf]);
  // UTF-8이 아니면 CP949로 읽었다고 알리고, 둘 다 아니면 저장할 형식을 알린다
  const pickCsv = async (buffer: Buffer) => {
    const opened = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: 'CSV 파일 고르기' }).click();
    await (await opened).setFiles({ name: 't.csv', mimeType: 'text/csv', buffer });
  };
  const [head, ...lines] = template.toString('utf8').slice(1).trim().split('\n');
  const photoId = lines[lines.length - 1]!.split(',')[0]!;
  const rows = lines.filter((line) => line.startsWith(photoId + ','));
  // CP949의 '검사 똠'. '똠'은 완성형에 없고 CP949에만 있다
  const korean = Buffer.from([0xb0, 0xcb, 0xbb, 0xe7, 0x20, 0x8c, 0x63]);
  await pickCsv(
    Buffer.concat([
      Buffer.from(head + '\n'),
      ...rows.flatMap((line) => {
        const [id, region, , revision] = line.split(',');
        return [Buffer.from(`${id},${region},`), korean, Buffer.from(`,${revision}\n`)];
      }),
    ]),
  );
  await expect(page.getByText(transcriptFile.readAsCp949)).toBeVisible();
  await expect(page.getByText('사진 1장의 전사를 임시 저장했습니다.')).toBeVisible();
  await page.locator('#tr-photo').selectOption(photoId);
  await expect(page.getByLabel('영역 1 전사')).toHaveValue('검사 똠');
  await pickCsv(Buffer.from([0xff, 0xfe, 0x70, 0x00]));
  await expect(page.getByText(transcriptFile.unreadable)).toBeVisible();
  await expect(page.getByText(transcriptFile.readAsCp949)).toHaveCount(0);
  // 잘못된 CSV는 전체를 거절한다
  const csv = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: 'CSV 파일 고르기' }).click();
  await (
    await csv
  ).setFiles({ name: 't.csv', mimeType: 'text/csv', buffer: Buffer.from('a,b\n1,2\n') });
  await expect(
    page.getByRole('alert').filter({ hasText: 'photoId,region,text,revision' }),
  ).toBeVisible();
  await expect(page.getByText(transcriptFile.unreadable)).toHaveCount(0);

  // 같은 리더를 폴더 검사에서 쓴다: 영역별 읽은 글자와 문자별 점수
  await page.getByRole('button', { name: '폴더 검사', exact: true }).click();
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor({ timeout: 30_000 });
  await page.getByRole('button', { name: '확인 시작' }).click();
  await expect(page.locator('.reading-text').first()).toContainText('KA-');
  await expect(page.getByText('글자별 확신도').first()).toBeVisible();
});

test('문자 읽기 모델을 설치하고 추가 학습 환경만 설치하지 않은 경우를 구별한다', async ({
  page,
}) => {
  await startReading(page, 'fake=fast,ocr-training-missing');
  await drag(page, [0.06, 0.15], [0.94, 0.52]);
  await page.getByRole('button', { name: '다음: 학습' }).click();
  await page.getByLabel('정답 사진 추가').selectOption({ index: 1 });
  await page.getByLabel('lot-000.png의 영역 1 정답').fill('KA-387600');
  const create = page.getByRole('button', { name: '리더 만들기' });
  await expect(create).toBeEnabled();
  await page.getByRole('radiogroup', { name: '글자 인식' }).getByText(/서버/).click();
  await expect(create).toBeDisabled();
  const recognizer = page.getByRole('radiogroup', { name: '글자 인식' });
  const clearance = await recognizer.getByText(/서버/).evaluate((label) => {
    const text = document.createRange();
    text.selectNodeContents(label.lastChild!);
    return label.getBoundingClientRect().right - text.getBoundingClientRect().right;
  });
  expect(clearance).toBeGreaterThanOrEqual(8);
  await page
    .getByRole('radiogroup', { name: '글자 인식' })
    .getByText(/모바일/)
    .click();
  await create.click();
  await expect(page.getByRole('heading', { name: '리더를 만들었습니다' })).toBeVisible();
  const tune = page.getByRole('region', { name: '추가 학습', exact: true });
  await expect(tune.getByRole('button', { name: '추가 학습 시작' })).toBeDisabled();
  await expect(tune).toContainText('문자 읽기 추가 학습 환경이 설치되지 않았습니다');
  await expect(page.getByText(/지금은 읽을 수 없습니다/)).toHaveCount(0);
});

test('두 번째 리더의 결과와 전사를 직접 열어도 운영 리더는 그대로다', async ({ page }) => {
  await startReading(page);
  await drag(page, [0.06, 0.15], [0.94, 0.52]);
  await page.getByRole('button', { name: '다음: 학습' }).click();
  await page.getByLabel('정답 사진 추가').selectOption({ index: 1 });
  const answer = page.getByLabel('lot-000.png의 영역 1 정답');
  const create = page.getByRole('button', { name: '리더 만들기' });
  const created = page.locator('[aria-labelledby="created-title"]');
  await answer.fill('처음');
  await create.click();
  await expect(created).toContainText('현재 운영 리더는 새로 만든 리더');
  const rows = page.locator('[aria-labelledby="readers-title"]').getByRole('listitem');
  const current = rows.filter({ hasText: '운영 중' });
  const active = await current.locator('b').innerText();
  await answer.fill('다음');
  await create.click();
  await expect(page.getByRole('button', { name: '운영 리더로 지정' })).toHaveCount(2);
  const other = await rows.filter({ hasNotText: '운영 중' }).locator('b').innerText();
  expect(other).not.toBe(active);
  await expect(created).toContainText(other);
  await expect(created).toContainText(active);
  await expect(created).not.toContainText('만든 리더를 운영 리더로 지정했습니다');
  await created.getByRole('button', { name: '결과 확인으로 이동' }).click();
  await expect(page.getByRole('heading', { name: '검토 중인 리더' })).toBeVisible();
  await expect(page.locator('[aria-labelledby="reader-title"]')).toContainText(other);
  await expect(page.getByLabel('영역 1 전사')).toHaveValue('다음');
  await page.getByRole('button', { name: '운영 리더 결과 보기' }).click();
  await expect(page.getByRole('heading', { name: '운영 리더' })).toBeVisible();
  await expect(page.locator('[aria-labelledby="reader-title"]')).toContainText(active);
  await expect(page.getByLabel('영역 1 전사')).toHaveValue('처음');
});

test('추가 학습과 비교: 부모와 자식 리더를 같은 시험 사진으로 비교한다', async ({ page }) => {
  await startReading(page);
  await drag(page, [0.06, 0.15], [0.94, 0.52]);
  await page.getByRole('button', { name: '다음: 학습' }).click();
  for (let i = 0; i < 4; i++) await page.getByLabel('정답 사진 추가').selectOption({ index: 1 });
  for (let i = 0; i < 4; i++)
    await page.getByLabel(`lot-00${i}.png의 영역 1 정답`).fill(`KA-38760${i}`);
  await page.getByRole('button', { name: '리더 만들기' }).click();
  await page.getByRole('heading', { name: '리더를 만들었습니다' }).waitFor();
  await page.getByRole('button', { name: '추가 학습 시작' }).click();
  await expect(page.getByText('학습을 마쳤습니다. 리더 목록에 새 리더가 생겼습니다.')).toBeVisible({
    timeout: 15_000,
  });
  // 새 리더가 생겼지만 운영 리더는 그대로다
  await expect(
    page.getByRole('list').filter({ hasText: '운영 중' }).getByText('운영 중'),
  ).toHaveCount(1);
  const group = page.getByRole('group', { name: /비교할 리더/ });
  await group.getByRole('checkbox').nth(0).check();
  await group.getByRole('checkbox').nth(1).check();
  await page.getByRole('button', { name: '비교', exact: true }).click();
  await expect(page.getByRole('table', { name: '리더 비교' })).toBeVisible();
  await page
    .getByRole('button', { name: '운영 리더로 지정' })
    .filter({ visible: true })
    .first()
    .click();
  await expect(page.getByRole('alertdialog')).toBeVisible();
});
