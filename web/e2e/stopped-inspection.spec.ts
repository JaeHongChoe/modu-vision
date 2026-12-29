import { readFile } from 'node:fs/promises';
import { expect, test, type Page } from '@playwright/test';

// 판정을 멈춘 운영 모델, 중지한 검사, 서버가 거절한 내려받기, 비교하지 못한 확인은 그 사실과 다음 행동을 말한다.

const SIZES = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
] as const;

async function shot(page: Page, name: string) {
  const folder = process.env.MV_E2E_SHOTS;
  if (folder)
    await page.screenshot({ path: `${folder}/${name}-${page.viewportSize()!.width}.png` });
}

const changed = (path: string, more = '') => `${path}?fake=fast&record=files-changed${more}`;
const notice = (page: Page) => page.getByTestId('files-changed');

for (const size of SIZES) {
  test.describe(`${size.width}x${size.height}`, () => {
    test.use({ viewport: size });

    test('파일이 바뀐 운영 모델은 어느 화면에서도 운영 중이 아니고, 다시 지정하면 돌아온다', async ({
      page,
    }) => {
      // 오늘
      await page.goto(changed('/'));
      const line = page.getByTestId('files-changed-line').first();
      await expect(line).toContainText('자동 판정 중지');
      await expect(line).toBeInViewport();
      await shot(page, 's425-today');

      // 결과, 모델 목록, 폴더 검사, 실시간 검사
      for (const [name, path] of [
        ['result', '/p/recent-screw/result'],
        ['models', '/p/recent-screw/operate/model'],
        ['start', '/p/recent-screw/operate/inspect'],
        ['watch', '/p/recent-screw/operate/inspect/watch'],
      ] as const) {
        await page.goto(changed(path));
        await expect(notice(page), name).toHaveCount(1);
        await expect(notice(page), name).toContainText(
          '확인된 전체 사본을 되돌려 놓은 뒤 운영 모델을 다시 지정하십시오',
        );
        await expect(
          notice(page).getByRole('button', { name: '운영 모델 다시 지정…' }),
          name,
        ).toBeInViewport();
        await expect(page.locator('.pill.ok', { hasText: '운영 ' }), name).toHaveCount(0);
        await shot(page, `s425-${name}`);
      }

      // 운영 현황: 알림은 하나이고, 이 화면으로 가라는 말이 없다
      await page.goto(changed('/p/recent-screw/operate'));
      await expect(notice(page)).toBeInViewport();
      await expect(notice(page).getByText('운영 모델 파일이 없거나 바뀌었습니다.')).toHaveCount(1);
      await expect(page.locator('#main')).not.toContainText('운영 → 현황에서');
      await shot(page, 's425-operate');

      // 다시 지정: 같은 모델과 견주는 칸이 없고, 사유는 한 번만 요구한다
      await notice(page).getByRole('button', { name: '운영 모델 다시 지정…' }).click();
      const dialog = page.getByRole('alertdialog');
      await expect(dialog.getByRole('heading', { name: '운영 모델 다시 지정' })).toBeVisible();
      await expect(dialog.getByRole('columnheader', { name: '지금 운영 모델' })).toHaveCount(0);
      await expect(dialog).not.toContainText('지정하려면 사유를 적으십시오');
      await expect(dialog.getByText('지정 사유를 두 글자 이상 적으십시오.')).toHaveCount(1);
      await shot(page, 's433-dialog');
      await dialog.getByRole('textbox').fill('파일을 확인했습니다.');
      await dialog.getByRole('button', { name: '운영 모델로 지정', exact: true }).click();
      await expect(notice(page)).toHaveCount(0);
      await expect(notice(page).getByText('운영 모델 파일이 없거나 바뀌었습니다.')).toHaveCount(0);
    });

    test('지정할 수 없는 사람에게는 요청할 사람을 알린다', async ({ page }) => {
      await page.goto(changed('/p/recent-screw/operate', '&role=viewer'));
      await expect(notice(page)).toContainText('프로젝트 소유자 또는 관리자에게');
      await expect(notice(page).getByRole('button')).toHaveCount(0);
      await shot(page, 's427-viewer');
    });

    test('중지한 검사는 판정하지 않은 사진의 이름을 보인다', async ({ page }) => {
      await page.goto('/p/recent-screw/operate/inspect');
      await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
      await page.getByRole('button', { name: '검사 시작', exact: true }).click();
      await page.getByRole('button', { name: '검사 중지' }).click();
      await page.getByRole('button', { name: '중지', exact: true }).click();
      await expect(page.getByRole('heading', { level: 1 })).toContainText('검사를 중지했', {
        timeout: 20_000,
      });
      const tile = page.locator('.run-counts > div').filter({ hasText: '처리하지 못한 사진' });
      const count = Number((await tile.locator('b').innerText()).replaceAll(',', ''));
      expect(count).toBeGreaterThan(0);
      await expect(tile).toHaveText('처리하지 못한 사진 ' + count.toLocaleString('ko-KR') + '장');
      const list = page.getByTestId('unjudged-photos');
      await expect(list.getByRole('listitem')).toHaveCount(0);
      await list.locator('summary').click();
      await expect(list.getByRole('listitem')).toHaveCount(Math.min(100, count));
      await expect(list.getByRole('listitem').last()).toHaveText(/\.(jpg|png)$/);
      await expect(page.getByText(/이름의 사진만 올리십시오/)).toBeVisible();
      await shot(page, 's426-list');
    });

    test('결과 파일을 거절한 이유는 단추 아래에 보이고, 받은 파일은 저장된다', async ({ page }) => {
      const start = async (record: string) => {
        await page.goto(`/p/recent-screw/operate/inspect?fake=fast&record=${record}`);
        await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
        await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
        await page.getByRole('button', { name: '검사 시작', exact: true }).click();
        await expect(page.getByRole('heading', { level: 1 })).toContainText('검사를 마쳤', {
          timeout: 15_000,
        });
        await page.locator('details.run-fold > summary').last().click();
      };
      const link = page.getByRole('link', { name: '결과 파일(CSV) 내려받기' });

      await start('csv-refused');
      await link.click();
      const refusal = page.getByRole('alert').filter({
        hasText: '파일을 작성하는 동안 판정이나 모델 파일이 계속 바뀌어 내려받지 못했습니다',
      });
      await expect(refusal).toBeInViewport();
      await shot(page, 's469-refused');

      await start('auto-pass-open');
      const received = page.waitForEvent('download');
      await link.click();
      const file = await received;
      expect(file.suggestedFilename()).toMatch(/검사 결과\.csv$/);
      expect((await readFile(await file.path())).toString('utf8')).toContain('verdict');
      await expect(link).toBeVisible();
      await expect(page.locator('.outputs').getByRole('alert')).toHaveCount(0);
      await shot(page, 's469-received');
    });

    test('결과를 내기 전에 사진을 비교하는 동안 그 사실을 알린다', async ({ page }) => {
      await page.goto('/p/recent-screw/result?fake=fast&record=results-checking');
      const state = page.getByRole('status').filter({ hasText: '결과를 확인하고 있습니다' });
      await expect(state).toBeInViewport();
      await expect(state).toContainText('화면을 닫아도 확인은 계속됩니다');
      await shot(page, 'r232-checking');
      await expect(state).toHaveCount(0, { timeout: 10_000 });
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    });

    test('동등성 확인의 진행과 결과는 첫 화면에 있다', async ({ page }) => {
      await page.goto('/p/recent-screw/operate/model/acceleration?fake=fast&accel=refuse');
      const latest = page.getByTestId('accel-latest');
      await expect(latest).toHaveCount(0);
      await page
        .getByRole('table', { name: '이 서버에서 측정할 수 있는 실행 방식' })
        .getByRole('row')
        .filter({ hasText: 'OpenVINO' })
        .getByRole('button', { name: '동등성 확인' })
        .click();
      await page.evaluate(() => window.scrollTo(0, 0));
      await expect(page.getByRole('progressbar')).toBeInViewport();
      await shot(page, 's432-running');
      await expect(latest).toContainText('기준 미충족', { timeout: 20_000 });
      await expect(latest).toBeInViewport({ ratio: 1 });
      await shot(page, 's432-result');
      await latest.getByRole('button', { name: '결과 자세히 보기' }).click();
      await expect(page.getByRole('heading', { name: /동등성 확인 결과/ })).toBeFocused();
    });

    test('한 장도 비교하지 못한 확인은 기준 미충족이라고 하지 않는다', async ({ page }) => {
      await page.goto('/p/recent-screw/operate/model/acceleration?fake=fast&accel=not-compared');
      await expect(page.getByTestId('accel-latest')).toContainText('비교하지 못함');
      await expect(page.locator('.pill', { hasText: '기준 미충족' })).toHaveCount(0);
      await expect(page.locator('#main')).not.toContainText('먼저 위의 조치로');
      await shot(page, 's432-not-compared');
    });
  });
}
