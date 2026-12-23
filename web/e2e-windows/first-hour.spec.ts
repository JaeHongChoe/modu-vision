import { expect, test, type Download } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { confirmKey } from '../e2e/confirm';
import { designate } from '../e2e/designate';
import { resultInspection } from '../e2e/result-actions';
import { partImage, writeFolder } from '../e2e-http/images';
import {
  ask,
  bytesOnReload,
  connection,
  openRunFolds,
  outFolder,
  signIn,
  signInAsAdmin,
} from './steps';

test('신뢰한 뒤에도 서버의 번호 주소로 열면 이름이 다르다는 경고로 막힌다', async ({ page }) => {
  const { port } = new URL(process.env.MV_TEAM_URL!);
  const failed = await page.goto(`https://${process.env.MV_WINCLIENT_ADDRESS}:${port}/`).then(
    () => 'opened',
    (error: Error) => error.message,
  );
  expect(/ERR_\w+/.exec(failed)?.[0]).toBe('ERR_CERT_COMMON_NAME_INVALID');
});

/**
 * Windows PC에서 보내는 처음 한 시간: 첫 계정, 프로젝트, 사진, 학습, 검사, 한 장의 판정, 운영 화면, 기록과 보고서.
 * 인증서를 신뢰한 뒤에 돈다. 사진은 모두 시험이 만든 합성 PNG이고, 파일과 폴더 이름에는 한글과 빈칸이 있다.
 */
test('첫 계정부터 보고서까지 Windows의 브라우저에서 이어서 한다', async ({
  page,
  browser,
  context,
}, info) => {
  test.setTimeout(1_800_000);
  const tag = randomBytes(3).toString('hex');
  const work = mkdtempSync(join(tmpdir(), '윈도 사진 '));
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  /** Windows가 받아들이는 이름으로 저장하고 내용을 돌려준다 */
  const keep = async (download: Promise<Download>) => {
    const file = await download;
    const path = join(outFolder('downloads', info.project.name), file.suggestedFilename());
    await file.saveAs(path);
    console.log(`saved: ${file.suggestedFilename()}`);
    return { path, bytes: readFileSync(path) };
  };
  const csv = async (download: Promise<Download>, ...words: string[]) => {
    const { bytes } = await keep(download);
    // 바이트 순서 표시(BOM)가 있어야 Windows의 표 계산 프로그램이 UTF-8로 읽는다
    expect([...bytes.subarray(0, 3)]).toEqual([0xef, 0xbb, 0xbf]);
    const text = new TextDecoder('utf-8', { fatal: true }).decode(bytes);
    for (const word of words) expect(text).toContain(word);
  };
  try {
    await test.step('신뢰한 인증서: 경고 없이 열리고 안전한 연결이다', async () => {
      console.log(`${info.project.name}: ${browser.version()}`);
      await page.goto('/');
      await expect(page.getByRole('heading', { name: '로그인' })).toBeVisible();
      expect(await connection(page)).toEqual({
        securityState: 'secure',
        certificateError: undefined,
      });
      await signInAsAdmin(page);
      console.log(`program files fetched again on a reload: ${await bytesOnReload(page)} bytes`);
    });

    await test.step('첫 계정: 관리자가 추가하고 본인이 새 비밀번호를 정한다', async () => {
      const username = 'windows-' + tag;
      const temporary = 'harbour ' + randomBytes(8).toString('hex');
      const own = 'lantern ' + randomBytes(8).toString('hex');
      await page.goto('/admin/users');
      await page.getByLabel('로그인 아이디').fill(username);
      await page.getByLabel('표시 이름', { exact: true }).fill('검사 담당 ' + tag);
      await page.getByLabel('비밀번호', { exact: true }).fill(temporary);
      await page.getByRole('button', { name: '사용자 추가' }).click();
      await expect(page.getByRole('row').filter({ hasText: username })).toBeVisible();
      const other = await browser.newContext({ baseURL: process.env.MV_TEAM_URL! });
      const person = await other.newPage();
      await signIn(person, username, temporary);
      await person.getByLabel('새 비밀번호', { exact: true }).fill(own);
      await person.getByLabel('새 비밀번호 확인').fill(own);
      await person.getByRole('button', { name: '비밀번호 바꾸기' }).click();
      await expect(person.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
      await other.close();
    });

    let id = '';
    await test.step('프로젝트를 만들고 한글 이름의 폴더에서 사진을 넣는다', async () => {
      await page.goto('/');
      await page.locator('.taskcard').getByText('양품/불량 분류', { exact: true }).click();
      await page.getByLabel('프로젝트 이름').fill('윈도 첫 검사 ' + tag);
      await page
        .locator('#main')
        .getByRole('button', { name: '프로젝트 만들기', exact: true })
        .click();
      await expect(page).toHaveURL(/\/data$/);
      id = /\/p\/([^/]+)/.exec(page.url())![1]!;
      const chooser = page.waitForEvent('filechooser');
      await page.getByRole('button', { name: '폴더 선택' }).click();
      await (await chooser).setFiles(writeFolder(work, 8, undefined, false, Date.now() % 100_000));
      await expect(page.getByText(/사진 16장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
    });

    await test.step('사진 목록: 폴더 이름이 이름표가 되고 사진이 보인다', async () => {
      await expect(page.getByLabel('양품 이름표', { exact: true })).toHaveValue('정상');
      const photos = page.locator('.thumb img');
      await expect(photos).toHaveCount(16);
      await expect
        .poll(() =>
          photos
            .first()
            .evaluate((image: HTMLImageElement) => image.complete && image.naturalWidth),
        )
        .toBeGreaterThan(0);
    });

    await test.step('학습하고 결과에서 운영 모델로 지정한다', async () => {
      await page.getByRole('button', { name: /다음: 학습/ }).click();
      await page.getByRole('button', { name: '학습 시작', exact: true }).click();
      await expect(page).toHaveURL(/\/result$/, { timeout: 1_200_000 });
      await expect(page.locator('.score')).toBeVisible();
      await resultInspection(page);
      await designate(
        page,
        page.getByRole('button', { name: '운영 모델로 지정…', exact: true }).first(),
        'Windows PC에서 지정',
      );
      expect((await ask(page, '/projects/' + id)).value.activeModelId).toBeTruthy();
      // 판정할 사진이 남도록 모든 사진을 사람이 보게 한다
      expect((await ask(page, '/projects/' + id, 'PATCH', { reviewThreshold: 1 })).status).toBe(
        200,
      );
    });

    let run = '';
    await test.step('내 컴퓨터의 사진을 검사하고 검사 목록을 본다', async () => {
      const folder = join(work, '검사할 사진');
      mkdirSync(folder);
      const files = Array.from({ length: 6 }, (_, i) => join(folder, `부품 ${i + 1} 앞면.png`));
      files.forEach((file, i) => writeFileSync(file, partImage(7000 + i, i % 3 === 2)));
      await page.goto(`/p/${id}/operate/inspect`);
      await page.getByRole('radio', { name: '내 컴퓨터의 사진' }).check({ force: true });
      const chooser = page.waitForEvent('filechooser');
      await page.getByRole('button', { name: '사진 선택' }).click();
      await (await chooser).setFiles(files);
      await page.getByRole('button', { name: '검사 시작', exact: true }).click();
      await expect(page).toHaveURL(/\/operate\/inspect\/[^/]+$/, { timeout: 60_000 });
      run = page.url().split('/').pop()!;
      await expect
        .poll(async () => (await ask(page, `/projects/${id}/inspections/${run}`)).value.state, {
          timeout: 180_000,
        })
        .toMatch(/^(completed|needs_review)$/);
      await page.reload();
      const rows = page.locator('table.run-table tbody tr');
      await expect(rows).toHaveCount(6);
      await expect(rows.filter({ hasText: '부품 1 앞면.png' })).toBeVisible();
    });

    await test.step('한 장씩 확인: 사진을 보고 F 키로 한 장을 불합격으로 확정한다', async () => {
      await page.getByRole('button', { name: '확인 시작' }).click();
      const review = page.getByLabel('한 장씩 확인');
      await expect(review.locator('img.zs-photo').first()).toBeVisible();
      const shown = Number(/No\. (\d+)/.exec(await review.getByRole('heading').innerText())![1]);
      await confirmKey(page, 'f');
      await expect(page.getByText('불합격으로 확정해 서버에 기록했습니다.').first()).toBeVisible();
      const decided = (
        await ask(page, `/projects/${id}/inspections/${run}/photos?limit=100`)
      ).value.items.find((row: { id: number }) => row.id === shown);
      expect(decided).toMatchObject({ decision: 'NG', decisionRevision: 1 });
    });

    await test.step('운영 화면: 남은 재검이 보인다', async () => {
      await page.goto(`/p/${id}/operate`);
      await expect(page.getByRole('region', { name: '지금 할 일' })).toContainText('재검 5장');
    });

    await test.step('검사 결과와 결정 기록을 CSV로 내려받는다', async () => {
      await page.goto(`/p/${id}/operate/inspect/${run}`);
      await openRunFolds(page);
      let file = page.waitForEvent('download');
      await page.getByRole('link', { name: '결과 파일(CSV) 내려받기' }).click();
      await csv(file, '사진', '부품 1 앞면.png', '불합격', '\r\n');
      await page.goto(`/p/${id}/operate/records`);
      file = page.waitForEvent('download');
      await page.getByRole('button', { name: 'CSV로 내려받기' }).click();
      await csv(file, '부품 1 앞면.png', '\r\n');
    });

    await test.step('보고서를 만들어 열고, 내려받은 파일을 PC에서 연다', async () => {
      await context.addInitScript(() => {
        window.print = () => undefined;
      });
      await page.goto(`/p/${id}/operate/inspect/${run}`);
      await openRunFolds(page);
      const card = page.getByRole('heading', { name: '검사 보관' }).locator('..');
      await card.getByRole('button', { name: '현장 검사 보고서', exact: true }).click();
      await expect(card.getByText('보고서를 만들었습니다.')).toBeVisible({ timeout: 120_000 });
      const opened = context.waitForEvent('page');
      await card.getByRole('button', { name: '인쇄·PDF로 저장' }).click();
      const popup = await opened;
      await expect(popup.locator('section.cover').getByRole('heading', { level: 1 })).toContainText(
        '현장 검사 보고서',
      );
      await popup.close();
      let file = page.waitForEvent('download');
      await card.getByRole('button', { name: 'XLSX로 내려받기' }).click();
      expect((await keep(file)).bytes.subarray(0, 2).toString()).toBe('PK');
      file = page.waitForEvent('download');
      await card.getByRole('button', { name: 'HTML로 내려받기' }).click();
      const saved = await keep(file);
      const local = await context.newPage();
      await local.goto(pathToFileURL(saved.path).href);
      await expect(local.getByRole('heading', { level: 1 })).toContainText('현장 검사 보고서');
      await expect(local.locator('main.detail')).toContainText('부품 1 앞면.png');
      await local.close();
    });

    // 화면을 재는 시험(screens.spec.ts)이 같은 프로젝트와 검사를 연다
    writeFileSync(join(outFolder(), 'place.json'), JSON.stringify({ project: id, run }));
    expect(errors).toEqual([]);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});
