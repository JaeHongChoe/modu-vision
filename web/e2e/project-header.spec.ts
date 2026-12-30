import { expect, test, type Page } from '@playwright/test';
import { checkProjectHeader } from './project-header-check';

test('프로젝트 이름이 설정이나 단계 위로 나오지 않는다', async ({ page }) => {
  await page.goto('/p/recent-screw/data?fake=fast&role=manager');
  await checkProjectHeader(page);
});

test('진행 단계가 없는 작은 화면에서도 설정과 도구는 한 줄에 표시한다', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/p/recent-screw/data?fake=fast&role=manager');
  await entrance(page).click();
  await expect(entrance(page)).toHaveAttribute('aria-current', 'page');
  for (const width of [320, 390, 681, 740, 768, 1366]) {
    await page.setViewportSize({ width, height: 844 });
    const box = await page.locator('header.top').evaluate((header) => {
      const center = (selector: string) => {
        const rect = header.querySelector(selector)!.getBoundingClientRect();
        return rect.top + rect.height / 2;
      };
      const tools = header.querySelector('.top-tools > :first-child')!.getBoundingClientRect();
      const gear = header.querySelector('.project-settings-link')!.getBoundingClientRect();
      return {
        offset: Math.abs(center('.brand') - center('.top-tools')),
        gap: tools.left - gear.right,
      };
    });
    expect(box.offset, `머리글 ${width}px`).toBeLessThan(2);
    expect(box.gap, `설정과 도구 ${width}px`).toBeGreaterThanOrEqual(0);
  }
});

// 프로젝트 머리글의 설정 입구: 프로젝트를 관리하는 사람(관리자·담당자)에게만 보이고,
// 어느 폭에서도 진행 단계 표시를 덮지 않는다. 톱니바퀴만 보이고 이름은 링크 이름과 도움말에 있다.
const entrance = (page: Page) =>
  page.locator('header.top .top-left').getByRole('link', { name: /프로젝트 설정$/ });

for (const role of ['admin', 'manager', 'team', 'labeller', 'inspector', 'viewer']) {
  test(`${role}: 머리글의 프로젝트 설정 입구`, async ({ page }) => {
    await page.goto('/p/recent-screw/data?fake=fast&role=' + role);
    await expect(page.locator('#main h1')).toBeVisible();
    if (role === 'admin' || role === 'manager') {
      await expect(entrance(page)).toBeVisible();
      await expect(entrance(page)).not.toHaveAttribute('aria-current', 'page');
      const projectName = await page.locator('header .brand .proj').innerText();
      expect(projectName).toBeTruthy();
      await entrance(page).click();
      await expect(page).toHaveURL(/\/p\/recent-screw\/settings/);
      await expect(page.getByRole('heading', { name: '프로젝트 설정', level: 1 })).toBeVisible();
      await expect(entrance(page)).toHaveAttribute('aria-current', 'page');
      await expect(page.locator('header .brand .proj')).toHaveText(projectName);
      await expect(page.locator('header .brand .proj')).toBeVisible();
    } else {
      await expect(entrance(page)).toHaveCount(0);
    }
  });
}

for (const scheme of ['light', 'dark'] as const) {
  test(`설정 입구는 진행 단계와 겹치지 않는다 (${scheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.goto('/p/recent-screw/data?fake=fast&role=manager');
    await expect(entrance(page)).toBeVisible();
    for (const width of [1024, 1100, 1180, 1280, 1366, 1440, 1920]) {
      await page.setViewportSize({ width, height: 800 });
      const [container, brand, gear, nav, tools] = await Promise.all(
        [
          'header .top-in',
          'header .brand',
          'header .project-settings-link',
          'header .top-in > nav',
          'header .top-tools > :first-child',
        ].map((s) => page.locator(s).boundingBox()),
      );
      expect(container && brand && gear && nav && tools, `머리글 요소 (${width}px)`).toBeTruthy();
      // 이름 → 톱니바퀴 → 진행 단계 → 도구 순서로 겹치지 않는다
      expect(brand!.x + brand!.width, `이름과 톱니바퀴 (${width}px)`).toBeLessThanOrEqual(
        gear!.x + 1,
      );
      expect(gear!.x + gear!.width, `톱니바퀴와 단계 (${width}px)`).toBeLessThanOrEqual(nav!.x + 1);
      // 도구(단축키·도움말·도우미·화면 밝기)는 어느 폭에서도 단계를 덮지 않는다
      expect(nav!.x + nav!.width, `단계와 도구 (${width}px)`).toBeLessThanOrEqual(tools!.x + 1);
      // 진행 단계는 머리글 가운데에 둔다. 도구가 제 절반보다 넓어 가운데 자리까지 필요할 때만 왼쪽으로 비킨다
      // (도우미 시험의 머리글 규칙과 같다). 설정 입구는 이름 옆에 있어 도구 칸을 넓히지 않는다.
      const toolsEnd = await page
        .locator('header .top-tools > :last-child')
        .evaluate((e) => e.getBoundingClientRect().right);
      const half = container!.width / 2 - nav!.width / 2 - 12;
      const fits = toolsEnd - tools!.x <= half - 24;
      if (width >= 1280) expect(fits, `도구가 제 절반에 든다 (${width}px)`).toBe(true);
      if (fits)
        expect(
          Math.abs(nav!.x + nav!.width / 2 - (container!.x + container!.width / 2)),
          `단계 가운데 (${width}px)`,
        ).toBeLessThan(2);
      // 글자 없는 작은 아이콘 단추이고, 이름은 링크 이름과 도움말에 있다
      expect(gear!.width, `톱니바퀴 폭 (${width}px)`).toBeLessThanOrEqual(36);
      await expect(entrance(page)).toHaveAttribute('title', /프로젝트 설정$/);
    }
  });
}

test('프로젝트가 없어져도 머리글에 이름과 마친 단계가 남는다', async ({ page }) => {
  await page.goto('/?fake=fast');
  await page.locator('.sample-line').getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data/);
  const name = page.locator('header .brand .proj');
  await expect(name).not.toBeEmpty();
  const before = await name.innerText();
  // 새로 열면 가짜 서버가 비워져 방금 만든 프로젝트가 없다.
  // 지금 보는 단계의 단추는 늘 눌리지 않으므로, 마친 단계는 다음 단계의 주소에서 본다.
  await page.goto(`${new URL(page.url()).pathname.replace(/\/data.*$/, '/train')}?fake=fast`);
  await expect(page.locator('#main').getByRole('alert')).toBeVisible();
  await expect(name).toHaveText(before);
  await expect(
    page.locator('header.top').getByRole('button', { name: '사진과 이름표', exact: true }),
  ).toBeEnabled();
});
