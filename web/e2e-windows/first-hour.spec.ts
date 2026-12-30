import { chromium, expect, test, type Locator } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { confirmKey } from '../e2e/confirm';
import { designate } from '../e2e/designate';
import { resultInspection } from '../e2e/result-actions';
import { partImage, writeFolder } from '../e2e-http/images';
import { answerNormal } from '../e2e-http/site-helpers';
import {
  ask,
  BY_NAME,
  BY_NUMBER,
  bytesOnReload,
  connection,
  csvRows,
  NOT_GIVEN,
  outFolder,
  signIn,
  signInAsAdmin,
} from './steps';

for (const [what, address] of [
  ['이름', BY_NAME],
  ['IP 주소', BY_NUMBER],
] as const)
  test(`신뢰한 뒤에는 서버의 ${what}로 열어도 안전한 연결이고 로그인하여 저장할 수 있다`, async ({
    page,
  }) => {
    await page.goto(address);
    await expect(page.getByRole('heading', { name: '로그인' })).toBeVisible();
    expect(await connection(page)).toEqual({
      securityState: 'secure',
      certificateError: undefined,
    });
    await signInAsAdmin(page, address);
    expect(new URL(page.url()).origin).toBe(address);
    // 로그인만이 아니라 바꾸는 요청도 이 주소에서 받는다
    const made = await ask(page, '/projects', 'POST', {
      name: `${what}로 접속 ` + randomBytes(3).toString('hex'),
      task: 'classification',
    });
    expect(made.status).toBeLessThan(300);
  });

test('신뢰한 인증서에 없는 이름으로 열면 이름이 다르다는 경고로 막힌다', async ({ page }) => {
  const failed = await page.goto(NOT_GIVEN).then(
    () => 'opened',
    (error: Error) => error.message,
  );
  expect(/ERR_\w+/.exec(failed)?.[0]).toBe('ERR_CERT_COMMON_NAME_INVALID');
});

test('서버의 개인 키로 서명한 다른 사이트의 인증서는 신뢰하지 않는다', async ({ page }) => {
  // scripts/ci/windows-client/linux_forged.sh가 이 이름의 인증서를 서버의 키로 서명해 열어 두었다
  const failed = await page.goto('https://other.example.internal:8444/').then(
    () => 'opened',
    (error: Error) => error.message,
  );
  const reason = /ERR_\w+/.exec(failed)?.[0];
  console.log(`a site signed with the server's key: ${reason}`);
  // 이름과 날짜는 맞으므로, 막힌 까닭은 서명한 인증서에 그럴 자격이 없다는 것이다
  expect(reason).toMatch(/^ERR_CERT_(AUTHORITY_INVALID|INVALID)$/);
});

/**
 * Windows PC에서 보내는 처음 한 시간: 첫 계정, 프로젝트, 사진, 학습, 검사, 한 장의 판정, 운영 화면, 기록과 보고서.
 * 인증서를 신뢰한 뒤에 돈다. 사진은 모두 시험이 만든 합성 PNG이고, 파일과 폴더 이름에는 한글과 빈칸이 있다.
 */
test('첫 계정부터 보고서까지 Windows의 브라우저에서 이어서 한다', async ({
  browser,
  actionTimeout,
  navigationTimeout,
}, info) => {
  test.setTimeout(1_800_000);
  const tag = randomBytes(3).toString('hex');
  const work = mkdtempSync(join(tmpdir(), '윈도 사진 '));
  const errors: string[] = [];
  // 사람이 쓰는 브라우저처럼 프로필을 디스크에 두고 연다: 닫았다가 다시 열어도 같은 프로필이다
  const profile = mkdtempSync(join(tmpdir(), 'mv-profile-'));
  const { channel, launchOptions, locale } = info.project.use;
  const open = async () => {
    const opened = await chromium.launchPersistentContext(profile, {
      ...launchOptions,
      channel,
      locale,
      viewport: null,
      baseURL: process.env.MV_TEAM_URL!,
      acceptDownloads: true,
    });
    // 직접 연 프로필과 다시 연 프로필에도 시험 설정의 제한 시간을 적용한다.
    opened.setDefaultTimeout(actionTimeout);
    opened.setDefaultNavigationTimeout(navigationTimeout);
    const first = opened.pages()[0] ?? (await opened.newPage());
    first.on('pageerror', (error) => errors.push(error.message));
    return [opened, first] as const;
  };
  let [context, page] = await open();
  /** Windows가 받아들이는 이름으로 저장하고 내용을 돌려준다 */
  const keep = async (button: Locator) => {
    const [file] = await Promise.all([
      page.waitForEvent('download', { timeout: 30_000 }),
      button.click(),
    ]);
    const path = join(outFolder('downloads', info.project.name), file.suggestedFilename());
    await test.step('내려받은 파일 저장', () => file.saveAs(path), { timeout: 30_000 });
    console.log(`saved: ${file.suggestedFilename()}`);
    return { path, bytes: readFileSync(path) };
  };
  const csv = async (button: Locator) => {
    const { bytes } = await keep(button);
    // 바이트 순서 표시(BOM)가 있어야 Windows의 표 계산 프로그램이 UTF-8로 읽는다
    expect([...bytes.subarray(0, 3)]).toEqual([0xef, 0xbb, 0xbf]);
    const text = new TextDecoder('utf-8', { fatal: true }).decode(bytes);
    expect(text).toContain('\r\n');
    return csvRows(text);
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
      await page.getByRole('button', { name: '사용자 추가' }).click();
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
      console.time('사진 16장 가져오기');
      const [chooser] = await Promise.all([
        page.waitForEvent('filechooser', { timeout: 30_000 }),
        page.getByRole('button', { name: '폴더 선택' }).click(),
      ]);
      await chooser.setFiles(writeFolder(work, 8, undefined, false, Date.now() % 100_000));
      await expect(page.getByText(/사진 16장을 가져왔습니다/)).toBeVisible();
      console.timeEnd('사진 16장 가져오기');
    });

    await test.step('사진 목록: 제안한 양품 이름표를 사람이 확인하고 사진을 본다', async () => {
      const normal = page.getByLabel('양품 이름표', { exact: true });
      await expect(page.getByText(/이름으로 보아 ‘정상’을 제안합니다/)).toBeVisible();
      await expect(normal).toHaveCount(0);
      expect((await ask(page, '/projects/' + id)).value.normalLabel).toBeNull();
      await answerNormal(page, '정상');
      await expect(normal).toHaveValue('정상');
      expect((await ask(page, '/projects/' + id)).value.normalLabel).toBe('정상');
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
      console.time('학습 결과 표시');
      await page.getByRole('button', { name: '학습 시작', exact: true }).click();
      await expect(page).toHaveURL(/\/result$/, { timeout: 1_200_000 });
      // 맞힌 장수는 접힌 `기준 적용 전 판정과 상세 수치`에 있다
      await page.locator('.result-figures > summary').click();
      await expect(page.locator('.score')).toBeVisible();
      console.timeEnd('학습 결과 표시');
      await resultInspection(page);
      await designate(
        page,
        page.getByRole('button', { name: '운영 모델로 지정…', exact: true }).first(),
        'Windows PC에서 지정',
      );
      expect((await ask(page, '/projects/' + id)).value.activeModelId).toBeTruthy();
    });

    await test.step('브라우저를 닫았다가 다시 연다: 다시 로그인하지 않고 이어서 저장한다', async () => {
      await context.close();
      [context, page] = await open();
      await page.goto('/');
      await expect(page.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
      // 실패한 단언은 비교한 값을 공개되는 기록에 적는다. 쿠키는 이름과 끝나는 시각만 비교한다.
      const ends = new Map(
        (await context.cookies()).map((cookie) => [cookie.name, cookie.expires] as const),
      );
      expect([...ends.keys()]).toEqual(
        expect.arrayContaining(['__Host-mv-session', '__Host-mv-csrf']),
      );
      expect(Math.abs(ends.get('__Host-mv-session')! - ends.get('__Host-mv-csrf')!)).toBeLessThan(
        2,
      );
      expect((await ask(page, '/projects/' + id, 'PATCH', { reviewThreshold: 1 })).status).toBe(
        200,
      );
    });

    let run = '';
    await test.step('내 컴퓨터의 사진을 검사하고 검사 목록을 본다', async () => {
      const folder = join(work, '검사할 사진');
      mkdirSync(folder);
      const files = Array.from({ length: 6 }, (_, i) => join(folder, `부품 ${i + 1} 앞면.png`));
      // 처음부터 학습한 모델은 합격 후보를 재검하지만 불합격은 그대로 남길 수 있다.
      // 여섯 장 모두 재검에서 시작하도록 흠집 없는 서로 다른 사진을 쓴다.
      files.forEach((file, i) => writeFileSync(file, partImage(7000 + i, false)));
      await page.goto(`/p/${id}/operate/inspect`);
      await page.getByRole('radio', { name: '내 컴퓨터의 사진' }).check({ force: true });
      const [chooser] = await Promise.all([
        page.waitForEvent('filechooser', { timeout: 30_000 }),
        page.getByRole('button', { name: '사진 선택' }).click(),
      ]);
      await chooser.setFiles(files);
      console.time('사진 6장 검사');
      await page.getByRole('button', { name: '검사 시작', exact: true }).click();
      await expect(page).toHaveURL(/\/operate\/inspect\/[^/]+$/);
      run = page.url().split('/').pop()!;
      await expect
        .poll(async () => (await ask(page, `/projects/${id}/inspections/${run}`)).value.state, {
          timeout: 45_000,
        })
        .toMatch(/^(completed|needs_review)$/);
      console.timeEnd('사진 6장 검사');
      expect((await ask(page, `/projects/${id}/inspections/${run}`)).value).toMatchObject({
        processed: 6,
        reviewCount: 6,
        trial: false,
      });
      await page.reload();
      const rows = page.locator('table.run-table tbody tr');
      await expect(rows).toHaveCount(6);
      await expect(rows.filter({ hasText: '부품 1 앞면.png' })).toBeVisible();
    });

    let photo = '';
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
      photo = decided.name;
      console.log(`decided by a person: ${photo}`);
    });

    await test.step('운영 화면: 남은 재검이 보인다', async () => {
      await page.goto(`/p/${id}/operate`);
      await expect(page.getByRole('region', { name: '지금 할 일' })).toContainText('재검 5장');
    });

    const files = page.getByRole('group', { name: '보고서와 CSV', exact: true });
    await test.step('검사 결과와 결정 기록을 CSV로 내려받는다: 확정한 사진의 줄에 불합격과 사람이 있다', async () => {
      await page.goto(`/p/${id}/operate/inspect/${run}`);
      const results = await csv(files.getByRole('link', { name: '결과 파일(CSV) 내려받기' }));
      expect(results).toHaveLength(6);
      expect(results.filter((row) => row['검토자']).map((row) => row['사진'])).toEqual([photo]);
      const result = results.find((row) => row['사진'] === photo)!;
      expect(result).toMatchObject({ '수정 판정': '불합격', '현재 판정': '불합격' });
      expect(result['검토자']).toContain('admin');
      await page.goto(`/p/${id}/operate/records`);
      const records = await csv(page.getByRole('button', { name: 'CSV로 내려받기' }));
      expect(records.map((row) => row['사진']).sort()).toEqual(
        results.map((row) => row['사진']).sort(),
      );
      const record = records.filter((row) => row['사진'] === photo);
      expect(record.map((row) => row['판정'])).toEqual(['불합격']);
      expect(JSON.parse(record[0]!['판정 변경 이력']!).at(-1)).toMatchObject({
        event: 'decision',
        decision: 'NG',
        actor: 'admin',
      });
      // 확정하지 않은 사진에는 사람의 판정이 없다
      for (const row of records.filter((row) => row['사진'] !== photo))
        expect([row['판정'], row['판정 변경 이력']]).toEqual(['재검', '[]']);
    });

    await test.step('보고서를 만들어 열고, 내려받은 파일을 PC에서 연다', async () => {
      await context.addInitScript(() => {
        window.print = () => undefined;
      });
      await page.goto(`/p/${id}/operate/inspect/${run}`);
      const report = files.getByRole('button', { name: '현장 검사 보고서', exact: true });
      await expect(report).toBeVisible();
      await expect(report).toBeEnabled();
      console.time('보고서 만들기');
      await report.click();
      await expect(files.getByText('보고서를 만들었습니다.')).toBeVisible({ timeout: 120_000 });
      console.timeEnd('보고서 만들기');
      const [popup] = await Promise.all([
        page.waitForEvent('popup', { timeout: 30_000 }),
        files.getByRole('button', { name: '인쇄·PDF로 저장' }).click(),
      ]);
      await expect(popup.locator('section.cover').getByRole('heading', { level: 1 })).toContainText(
        '현장 검사 보고서',
      );
      await popup.close();
      const workbook = await keep(files.getByRole('button', { name: 'XLSX로 내려받기' }));
      expect(workbook.bytes.subarray(0, 2).toString()).toBe('PK');
      const saved = await keep(files.getByRole('button', { name: 'HTML로 내려받기' }));
      const local = await context.newPage();
      await local.goto(pathToFileURL(saved.path).href);
      await expect(local.getByRole('heading', { level: 1 })).toContainText('현장 검사 보고서');
      // 보고서는 판정과 검토 이력을 두 표로 나눈다. 사진의 이름으로 판정을, 그 사진의 번호로 사람을 찾는다.
      const read = async (head: string, key: string, value: string) => {
        const table = local
          .locator('main.detail')
          .getByRole('table')
          .filter({ has: local.getByRole('columnheader', { name: head, exact: true }) });
        await expect(table).toHaveCount(1);
        const heads = (await table.getByRole('columnheader').allInnerTexts()).map((text) =>
          text.trim(),
        );
        const rows = await table
          .locator('tbody tr')
          .evaluateAll((lines) =>
            lines.map((line) => [...line.children].map((cell) => cell.textContent!.trim())),
          );
        const named = rows.map((row) => Object.fromEntries(heads.map((name, i) => [name, row[i]])));
        const found = named.filter((row) => row[key] === value);
        expect(found).toHaveLength(1);
        return found[0]!;
      };
      const judged = await read('수정 판정', '사진', photo);
      expect(judged).toMatchObject({ '현재 판정': '불합격', '수정 판정': '불합격' });
      const history = await read('검토 시각', '번호', judged['번호']!);
      expect(history['검토자']).toContain('admin');
      await local.close();
    });

    await test.step('로그아웃한다', async () => {
      await page.getByLabel(/계정 메뉴/).click();
      await page.getByRole('button', { name: '로그아웃', exact: true }).click();
      await expect(page.getByRole('heading', { name: '로그인' })).toBeVisible();
    });

    // 화면을 재는 시험(screens.spec.ts)이 같은 프로젝트와 검사를 연다
    writeFileSync(join(outFolder(), 'place.json'), JSON.stringify({ project: id, run }));
    expect(errors).toEqual([]);
  } finally {
    await context.close();
    rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 500 });
    rmSync(work, { recursive: true, force: true });
  }
});
