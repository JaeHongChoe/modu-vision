import { expect, type Page } from '@playwright/test';

/** "실험용 검사 유형" 접힘 안의 실험용 유형 */
const MORE = ['문자 읽기', '사진 복원', '양품 사진으로 이상 영역 찾기'];

const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\/]/g, '\\$&');

/**
 * 첫 화면(오늘)에서 검사 유형을 고른다. 실험용 유형은 "실험용 검사 유형"을 펼쳐서 고르고,
 * 종류 분류는 분류 카드를 고른 뒤 분류 방식 "여러 종류"를 고른다.
 */
export async function chooseTask(page: Page, task: string) {
  const main = page.locator('#main');
  const pick = async (title: RegExp) => {
    // 카드(라벨)를 누른다. 강제로 누르지 않아 자리가 움직이는 동안에는 기다린다.
    await main.locator('.taskcard', { has: page.locator('.t', { hasText: title }) }).click();
    await expect(main.getByRole('radio', { name: title })).toBeChecked();
  };
  if (task === '종류 분류') {
    await pick(/^양품\/불량 분류/);
    await main.getByText('여러 종류', { exact: true }).click();
    await expect(main.getByRole('radio', { name: /^여러 종류/ })).toBeChecked();
    return;
  }
  if (MORE.includes(task)) await openMoreTasks(page);
  await pick(new RegExp(`^${escape(task)}`));
}

/** "실험용 검사 유형" 접힘을 연다 (이미 열려 있으면 그대로 둔다) */
export async function openMoreTasks(page: Page) {
  const more = page.locator('#main details.more-tasks');
  if (!(await more.evaluate((d) => (d as HTMLDetailsElement).open)))
    await more.locator('summary').click();
}

/** 첫 화면에서 새 검사를 만들고 사진과 이름표 화면으로 간다. 프로젝트 번호를 돌려준다. */
export async function startProject(page: Page, name: string, task = '양품/불량 분류') {
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('오늘');
  await chooseTask(page, task);
  await page.getByLabel('프로젝트 이름').fill(name);
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  return /\/p\/([^/]+)\//.exec(page.url())?.[1] as string;
}

/** 사진과 이름표 제목 줄의 도구 메뉴에서 하나를 고른다 (서랍이 열린다). */
export async function openTool(
  page: Page,
  name: '이름표 가져오기' | '이름표 내보내기' | '불량 사진 합성',
) {
  await page.locator('#main').getByRole('button', { name: '도구', exact: true }).click();
  await page.getByRole('menuitem', { name: new RegExp(`^${escape(name)}`) }).click();
  await expect(page.getByRole('dialog', { name })).toBeVisible();
}
