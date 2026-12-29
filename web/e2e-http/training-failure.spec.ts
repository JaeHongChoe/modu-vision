import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { writeFolder } from './images';
import { answerNormal, confirmScratchStart } from './site-helpers';

/**
 * 진짜 백엔드에서 학습 프로세스가 도중에 죽으면 (서비스 준비 감사 B3) 학습 화면과 오늘 화면이 실패를 숨기지 않는다.
 * 시험은 자기가 시작한 학습의 작업 기록(local_jobs/*.json)에 적힌 프로세스 묶음만 끝낸다. 다른 프로세스는 건드리지 않는다.
 * MV_CAPTURE_DIR을 주면 화면을 그 폴더(저장소 밖)에 남긴다.
 */
const CAPTURE = process.env.MV_CAPTURE_DIR;

async function capture(page: Page, name: string) {
  if (!CAPTURE) return;
  mkdirSync(CAPTURE, { recursive: true });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: join(CAPTURE, `http-${name}.png`), fullPage: true });
}

type Journal = { job_id: string; owner_pid: number; owner_session: number; status?: string };

/** 이 시험의 데이터 폴더에 있는 학습 작업 기록 중 아직 끝내지 않은 것의 프로세스 묶음을 끝낸다 */
function killOwnWorkers(killed: Set<string>): number {
  const dir = join(process.env.MV_E2E_TMP as string, 'data', 'local_jobs');
  if (!existsSync(dir)) return 0;
  let count = 0;
  for (const name of readdirSync(dir).filter((n) => n.endsWith('.json'))) {
    let journal: Journal;
    try {
      journal = JSON.parse(readFileSync(join(dir, name), 'utf8')) as Journal;
    } catch {
      continue; // 쓰는 중인 파일은 다음 차례에 읽는다
    }
    if (killed.has(journal.job_id) || !journal.owner_session) continue;
    // 작업 기록의 프로세스가 정말 학습 일꾼인지 확인한 뒤에만 끝낸다
    const cmdline = `/proc/${journal.owner_pid}/cmdline`;
    if (!existsSync(cmdline) || !readFileSync(cmdline, 'utf8').includes('basic-execute')) continue;
    try {
      process.kill(-journal.owner_session, 'SIGKILL');
      killed.add(journal.job_id);
      count += 1;
    } catch {
      // 이미 끝난 프로세스
    }
  }
  return count;
}

let work: string;
test.beforeAll(() => {
  work = mkdtempSync(join(tmpdir(), 'mv-web-http-train-fail-'));
});
test.afterAll(() => rmSync(work, { recursive: true, force: true }));

test.use({ actionTimeout: 90_000 });

test('학습 프로세스가 죽으면 학습 화면과 오늘 화면이 실패 시각·까닭·다시 학습을 보이고 모델 완성이라 하지 않는다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));

  await page.goto('/');
  await page.locator('.taskcard').getByText('양품/불량 분류', { exact: true }).click();
  await page.getByLabel('프로젝트 이름').fill('e2e 학습 중단');
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  const projectId = /\/p\/([^/]+)\//.exec(page.url())?.[1] as string;
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '폴더 선택' }).click();
  await (await chooser).setFiles(writeFolder(work, 10, ['정상', '불량']));
  await expect(page.getByText(/사진 20장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
  await answerNormal(page, '정상');
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await confirmScratchStart(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('모델 학습 중');

  // 자동 학습의 후보 학습이 시작되는 대로 끝낸다: 모든 후보가 실패해야 학습 전체가 실패한다
  const killed = new Set<string>();
  const heading = page.getByRole('heading', { level: 1 });
  await expect(async () => {
    killOwnWorkers(killed);
    expect(killed.size).toBeGreaterThan(0);
    await expect(heading).toHaveText('학습에 실패했습니다', { timeout: 1_000 });
  }).toPass({ timeout: 600_000, intervals: [500] });

  const main = page.locator('#main');
  const note = main.locator('.training-note');
  await expect(note.getByText(/학습 프로세스가 결과를 남기기 전에 끝났습니다\./)).toBeVisible();
  await expect(
    note.getByText(/아직 사용할 수 있는 모델이 없습니다|이전에 만든 모델/),
  ).toBeVisible();
  await expect(main.getByText(/^실패 시각 \d{4}-\d{2}-\d{2} \d{2}:\d{2}/)).toBeVisible();
  await expect(main.getByRole('button', { name: '다시 학습', exact: true })).toBeEnabled();
  await expect(main.getByText(/Owned worker|Traceback/)).toBeHidden();
  const history = main.locator('.training-history');
  await expect(history.locator('tbody tr').first()).toContainText('실패');
  await capture(page, 'train-killed');

  // 새로 고쳐도 같은 실패가 보인다 (서버가 기록한 상태)
  await page.reload();
  await expect(heading).toHaveText('학습에 실패했습니다');
  const again = page.getByRole('button', { name: '다시 학습', exact: true });
  await page.route(/\/training(?:\/search)?$/, (route) => route.abort('connectionreset'), {
    times: 4,
  });
  await again.click();
  await expect(page.getByText(/시작되었는지 확인하고 있습니다/)).toBeVisible();
  await expect(page.getByRole('button', { name: '시작하는 중…', exact: true })).toBeDisabled();
  await expect(
    page.getByRole('alert').filter({ hasText: '접수 여부를 확인하지 못했습니다' }),
  ).toBeVisible({ timeout: 30000 });
  await expect(page.getByText('학습을 시작하지 못했습니다', { exact: false })).toHaveCount(0);
  await expect(again).toBeEnabled();

  // 오늘 화면: 확인이 필요한 학습에 적히고 이어하기 줄이 모델 완성이라 하지 않는다
  await page.getByRole('link', { name: '모두비전 오늘로' }).click();
  await expect(heading).toHaveText('오늘');
  const block = main.locator('section[aria-labelledby="home-training"]');
  await expect(block).toContainText('e2e 학습 중단 · 학습 실패');
  await expect(block).toContainText('학습 프로세스가 결과를 남기기 전에 끝났습니다.');
  const row = main.locator('.recent-row', { hasText: 'e2e 학습 중단' });
  const resume = main.getByRole('region', { name: '이어하기' });
  await expect(resume).toHaveAttribute('aria-busy', 'false');
  if ((await row.count()) === 0)
    await resume.getByRole('button', { name: /^프로젝트 모두 보기/ }).click();
  await expect(row).toBeVisible();
  await expect(row).not.toContainText('모델 완성');
  await capture(page, 'home-killed');
  await block.getByRole('button', { name: 'e2e 학습 중단: 학습 화면 열기' }).click();
  await expect(page).toHaveURL(new RegExp(`/p/${projectId}/train`));
  expect(errors).toEqual([]);
});
