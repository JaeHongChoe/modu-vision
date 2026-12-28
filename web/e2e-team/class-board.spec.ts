import { expect, test, type Page } from '@playwright/test';
import { detectionImage } from '../e2e-http/site-helpers';
import { importPhotos, login, secondPerson, send } from './two-people';

/**
 * 두 사람이 한 프로젝트의 사진을 종류로 나눈다. 오늘에서 맡은 사진이 칸의 첫 60장 밖에 있어도 첫 종류를 만든 뒤
 * 오류 화면으로 바뀌지 않고, 보는 동안 다른 사람이 종류를 더해도 숫자 키의 뜻은 그대로다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

const shot = async (page: Page, name: string) => {
  const dir = process.env.MV_BOARD_SHOTS;
  if (dir) await page.screenshot({ path: `${dir}/${name}-${page.viewportSize()!.width}.png` });
};
const title = (n: number) => `p-${String(n).padStart(2, '0')}.png`;

for (const viewport of [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
])
  test(`맡은 사진에서 첫 종류를 만들고, 다른 사람이 종류를 더해도 키가 그대로다 (${viewport.width}x${viewport.height})`, async ({
    page,
    browser,
  }) => {
    await page.setViewportSize(viewport);
    await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    const { context, second, userId } = await secondPerson(page, browser);
    let made: string | undefined;
    try {
      const name = `종류 나누기 ${viewport.width}`;
      const created = await send(page, '/projects', 'POST', {
        name,
        task: 'classification',
        variant: 'kinds',
      });
      expect(created.status).toBe(201);
      const id = created.value.id as string;
      const path = `/projects/${id}`;
      made = path;
      const given = await send(page, `${path}/access/assignment`, 'PUT', {
        userId,
        role: 'manager',
      });
      expect(given.status).toBe(200);
      await importPhotos(
        page,
        id,
        Array.from({ length: 70 }, (_, i) => ({
          name: title(i),
          data: detectionImage(i, i % 4 === 0).buffer,
        })),
      );
      const listed = async () =>
        (await send(page, `${path}/photos?limit=100`)).value.items as {
          id: string;
          name: string;
          label: string | null;
        }[];
      const photo = (await listed())[65]!;
      const flagged = await send(second, `${path}/review/flag`, 'POST', {
        photoId: photo.id,
        reason: '종류를 정하십시오.',
      });
      expect(flagged.status).toBe(200);

      await page.goto('/');
      await page
        .getByRole('button', { name: new RegExp(`‘${name}’ 전문가 확인 맡고 확인 시작`) })
        .click();
      const lightbox = page.locator('.lightbox');
      await expect(lightbox.locator('.lb-title')).toHaveText(photo.name);
      await page.keyboard.press('Escape');
      await expect(lightbox).toHaveCount(0);

      const missing = page.getByText('요청한 사진을 찾을 수 없습니다');
      for (const kind of ['긁힘', '양품', '이물']) {
        await page.getByRole('button', { name: /이름표 추가/ }).click();
        await page.getByRole('textbox', { name: '새 이름표 이름' }).fill(kind);
        await page.getByRole('button', { name: '추가', exact: true }).last().click();
        await expect(page.getByRole('region', { name: new RegExp(`^${kind}`) })).toBeVisible();
        await expect(missing).toHaveCount(0);
      }
      await shot(page, 'f-first-kind');

      await page.getByRole('button', { name: `${title(0)} 크게 보기` }).click();
      const key = (kind: string) =>
        lightbox.locator('.lb-acts button', { hasText: new RegExp(`^${kind}(으로|로) 이동`) });
      const pressed: Record<string, string> = {};
      const keys = { 긁힘: '1', 양품: '2', 이물: '3' };
      for (let i = 0; i < 30; i++) {
        if (i === 10)
          expect((await send(second, `${path}/labels`, 'POST', { name: '기포' })).status).toBe(201);
        const kind = (['긁힘', '양품', '이물'] as const)[i % 3]!;
        await expect(key(kind)).toBeEnabled();
        await expect(key(kind).locator('kbd')).toHaveText(keys[kind]);
        const file = await lightbox.locator('.lb-title').innerText();
        pressed[file] = kind;
        await page.keyboard.press(keys[kind]);
        await expect(lightbox.locator('.lb-title')).not.toHaveText(file);
        if (i === 10) {
          await expect(lightbox).toContainText(
            "새 종류 '기포'가 추가되었습니다. 단축키는 4입니다.",
          );
          await shot(page, 'f-new-kind');
        }
      }
      expect(Object.keys(pressed)).toHaveLength(30);
      const stored = Object.fromEntries(
        (await listed()).filter((p) => p.label).map((p) => [p.name, p.label]),
      );
      expect(stored).toEqual(pressed);
      await expect(missing).toHaveCount(0);
      await page.keyboard.press('Escape');
      await shot(page, 'f-board');
    } finally {
      await context.close();
      // 남은 확인 대기가 같은 서버를 쓰는 다음 시험의 '오늘' 목록(앞 5줄)을 채우지 않게 지운다.
      if (made) expect((await send(page, made, 'DELETE')).status).toBe(200);
    }
  });
