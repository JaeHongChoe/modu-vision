import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { openTool } from './home';

// 이름표 가져오기·내보내기. 가짜 어댑터 위에서 돈다.

async function open(page: Page, tool: '이름표 가져오기' | '이름표 내보내기' = '이름표 가져오기') {
  await page.goto('/p/recent-bracket/data?fake=fast');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  // 도구 메뉴는 제목 줄에 있고, 고른 도구는 페이지를 밀지 않고 서랍으로 열린다
  const before = await page.locator('#main').evaluate((m) => m.scrollHeight);
  await openTool(page, tool);
  expect(await page.locator('#main').evaluate((m) => m.scrollHeight)).toBe(before);
}

async function pick(page: Page, count = 8) {
  const dir = mkdtempSync(join(tmpdir(), 'mv-exchange-'));
  for (let i = 0; i < count; i++) writeFileSync(join(dir, `f${i}.txt`), '0 0.5 0.5 0.2 0.2');
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '폴더 고르기' }).click();
  await (await chooser).setFiles(dir);
}

test('미리보기는 프로젝트에 등록하지 않고, 매핑을 바꾸면 다시 미리보기를 해야 가져올 수 있다', async ({
  page,
}) => {
  await open(page);
  await expect(
    page.getByText(/미리보기 결과를 확인하고 가져오기를 누르면 프로젝트에 등록합니다/),
  ).toBeVisible();
  await expect(page.getByRole('button', { name: '미리보기', exact: true })).toBeDisabled();
  await pick(page);
  await expect(page.getByText('파일 8개를 골랐습니다.')).toBeVisible();
  await expect(page.getByText(/미리보기 때마다 사진과 이름표 파일을 다시 전송/)).toBeVisible();
  await expect(page.getByText(/미리보기용 원본은 서버에 임시 보관합니다.*30분/)).toBeVisible();
  await page.getByRole('radio', { name: 'YOLO', exact: true }).check({ force: true });
  await expect(page.getByText(/classes\.txt 또는 data\.yaml/)).toBeVisible();
  await expect(page.getByRole('radio', { name: /확인하지 않은 이름표로 가져오기/ })).toBeChecked();
  await pick(page);
  await page.getByRole('button', { name: '미리보기', exact: true }).click();
  const report = page.getByRole('group', { name: '미리보기 결과' });
  await expect(report).toContainText('사진과 이름표를 프로젝트에 아직 등록하지 않았습니다.');
  await expect(report).toContainText('사진 8장');
  await expect(report.getByText('scratch · 8개')).toBeVisible();
  await expect(report.getByText(/짝을 찾지 못한 파일 1개/)).toBeVisible();
  // 적용 전에 사진 밖 도형의 수와 파일 이름을 말한다
  await expect(report.getByText(/사진 밖으로 나간 도형이 있습니다/)).toBeVisible();
  await expect(report.getByText(/잘라 가져옵니다 \(파일 2개\)/)).toBeVisible();
  await expect(report.getByText('images/IMG_0003.png')).toBeVisible();
  await expect(report.getByText(/완전히 벗어나거나 면적이 없는 도형 1개/)).toBeVisible();
  await expect(report.getByText('images/IMG_0004.png')).toBeVisible();
  await expect(report.getByText(/이미 있는 사진과 같은 사진 1장/)).toBeVisible();
  const importButton = page.getByRole('button', { name: '가져오기', exact: true });
  await expect(importButton).toBeEnabled();

  await expect(report.getByRole('radio', { name: /^중복 사진 건너뛰기/ })).toBeChecked();
  await expect(report).toContainText('추가할 사진 7장 · 건너뛸 사진 1장');
  await expect(report).toContainText('확인 0장 · 미확인 7장');
  await report.getByRole('radio', { name: '중복 사진도 별도 사진으로 추가' }).check();
  await expect(importButton).toBeDisabled();

  const rename = page.getByLabel('scratch의 새 이름');
  await rename.fill('불'.repeat(101));
  await expect(rename).toHaveAttribute('aria-invalid', 'true');
  await expect(report.getByRole('alert')).toContainText('1~100자로 입력');
  await expect(report.getByRole('button', { name: '매핑을 적용해 다시 미리보기' })).toBeDisabled();
  await expect(report.getByText('scratch · 8개')).toHaveCount(0);
  await rename.fill('불'.repeat(100));
  await expect(report.getByRole('alert')).toHaveCount(0);
  await expect(report.getByRole('button', { name: '매핑을 적용해 다시 미리보기' })).toBeEnabled();

  // 이름 바꾸기, 합치기, 건너뛰기
  await page.getByLabel('scratch의 새 이름').fill('긁힘');
  await page.getByLabel('dent의 새 이름').fill('긁힘');
  await page.getByLabel('crack 건너뛰기').check();
  await expect(page.getByText(/매핑을 바꿨습니다/)).toBeVisible();
  await expect(importButton).toBeDisabled();
  await expect(page.getByText('scratch, dent → 긁힘')).toBeVisible();
  await page.getByRole('button', { name: '매핑을 적용해 다시 미리보기' }).click();
  await expect(report.getByText('긁힘 · 14개')).toBeVisible();
  await expect(report.getByText(/crack ·/)).toHaveCount(0);
  await expect(report.getByText('‘scratch’ 이름표를 기존 ‘긁힘’ 이름표와 합칩니다.')).toBeVisible();
  await expect(report.getByText('‘dent’ 이름표를 기존 ‘긁힘’ 이름표와 합칩니다.')).toBeVisible();
  await expect(importButton).toBeEnabled();
  await importButton.click();
  await expect(
    page.getByText(
      '사진 8장을 가져왔습니다. 아직 확인하지 않은 이름표이므로 사진마다 확인하십시오.',
    ),
  ).toBeVisible();
  // 적용한 뒤에는 미리보기를 닫고, 무엇이 어디로 들어갔는지와 다시 누르면 어떻게 되는지를 말한다
  const done = page.getByRole('status', { name: '가져오기를 마쳤습니다' });
  await expect(done).toContainText('긁힘 · 14개');
  await expect(done).toContainText('사진과 이름표 화면');
  await expect(done).toContainText('이 화면의 가져오기 단추는 다시 누를 수 없습니다');
  await expect(page.getByText('사진과 이름표를 프로젝트에 아직 등록하지 않았습니다.')).toHaveCount(
    0,
  );
  await expect(page.getByRole('button', { name: '가져오기', exact: true })).toHaveCount(0);
  await done.getByRole('button', { name: '다른 자료 가져오기' }).click();
  await expect(done).toHaveCount(0);
  await expect(page.getByRole('button', { name: '미리보기', exact: true })).toBeDisabled();
});

test('같게 보이는 이름표는 철자와 개수를 보여 주고, 사람이 정하기 전에는 가져오지 않는다', async ({
  page,
}) => {
  await page.goto('/p/recent-bracket/data?fake=fast&record=label-spellings');
  await openTool(page, '이름표 가져오기');
  await pick(page, 2);
  await page.getByRole('button', { name: '미리보기', exact: true }).click();
  const report = page.getByRole('group', { name: '미리보기 결과' });
  // 빈칸은 가운데점으로 보이고, 철자마다 개수가 따로 있다
  await expect(report.getByRole('rowheader', { name: '긁힘·' })).toBeVisible();
  await expect(report.getByRole('rowheader', { name: '긁힘', exact: true })).toBeVisible();
  const alert = report.getByRole('alert');
  await expect(alert).toContainText('같게 보이는 이름표는 자동으로 합치지 않습니다.');
  await expect(alert).toContainText('‘긁힘·’ 이름표 1개는 ‘긁힘’ 이름표와 같게 보입니다.');
  const importButton = page.getByRole('button', { name: '가져오기', exact: true });
  await expect(importButton).toBeDisabled();
  const rename = page.getByLabel('긁힘·의 새 이름');
  await expect(rename).toHaveValue('');
  await expect(rename).not.toHaveAttribute('aria-invalid', 'true');

  await rename.fill('긁힘');
  await page.getByRole('button', { name: '매핑을 적용해 다시 미리보기' }).click();
  await expect(report.getByRole('alert')).toHaveCount(0);
  await expect(report.getByText('‘긁힘·’ 이름표를 기존 ‘긁힘’ 이름표와 합칩니다.')).toBeVisible();
  await expect(report.getByText('긁힘 · 2개')).toBeVisible();
  await expect(importButton).toBeEnabled();
  await importButton.click();
  await expect(page.getByRole('status', { name: '가져오기를 마쳤습니다' })).toContainText(
    '긁힘 · 2개',
  );
});

test('Label Studio나 CVAT 파일은 미리보기에서 한 문장으로 거절한다', async ({ page }) => {
  await page.goto('/p/recent-bracket/data?fake=fast&record=foreign-labels');
  await openTool(page, '이름표 가져오기');
  await pick(page, 2);
  await page.getByRole('button', { name: '미리보기', exact: true }).click();
  await expect(page.getByRole('alert')).toHaveText(
    '이 형식은 지원하지 않습니다. 해당 도구에서 COCO 또는 YOLO로 내보낸 뒤 그 파일을 가져오십시오.',
  );
  await expect(page.getByRole('group', { name: '미리보기 결과' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: '가져오기', exact: true })).toHaveCount(0);
});

test('가져오는 중에 취소하면 프로젝트에 등록하지 않았다고 말한다', async ({ page }) => {
  await open(page);
  await pick(page);
  await page.getByRole('button', { name: '미리보기', exact: true }).click();
  await page.getByRole('button', { name: '가져오기', exact: true }).click();
  await page.getByRole('button', { name: '취소', exact: true }).click();
  await expect(
    page.getByText('가져오기를 취소했습니다. 프로젝트에 사진과 이름표를 등록하지 않았습니다.'),
  ).toBeVisible();
});

test('분류의 YOLO 내보내기는 사진별 이름표 번호와 이름 목록을 안내한다', async ({ page }) => {
  await page.goto('/p/recent-screw/data?fake=fast');
  await openTool(page, '이름표 내보내기');
  const dialog = page.getByRole('dialog', { name: '이름표 내보내기' });
  await expect(dialog).toContainText(/photos\.json.*images\/.*classId.*classes\.txt.*data\.yaml/);
  await expect(dialog).toContainText('이름표별 폴더와 사진별 .txt 파일은 만들지 않습니다.');
});

test('내보내기: COCO와 YOLO zip을 내려받는다', async ({ page }) => {
  await open(page, '이름표 내보내기');
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'COCO로 내보내기' }).click();
  expect((await download).suggestedFilename()).toBe('labels-coco.zip');
  await expect(page.getByText('‘labels-coco.zip’ 파일 내려받기를 시작했습니다.')).toBeVisible();
  const second = page.waitForEvent('download');
  await page.getByRole('button', { name: 'YOLO로 내보내기' }).click();
  expect((await second).suggestedFilename()).toBe('labels-yolo.zip');
  await expect(page.getByText('‘labels-yolo.zip’ 파일 내려받기를 시작했습니다.')).toBeVisible();
  await expect(page.getByText(/labels-coco\.zip/)).toHaveCount(0);
});
