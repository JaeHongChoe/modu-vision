// 초심자 흐름 점검의 세 사람을 같은 단계로 다시 걷고 잰다.
// 가짜 어댑터 빌드 위에서 돈다. 고치기 전 판과 고친 뒤 판을 같은 스크립트로 잰다.
//   PERSONA_WEB=http://127.0.0.1:4391 PERSONA_TAG=after node scripts/audit/personas.ts
// 결과: $PERSONA_DIR(기본 $TMPDIR/personas)/personas-<TAG>.json
// 클릭은 사람이 누르는 것(단추·카드·링크·메뉴)만 센다. 글자는 본문(#main)에서 공백을 뺀 수다.
import { chromium, type Locator, type Page } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const WEB = process.env.PERSONA_WEB ?? 'http://127.0.0.1:4391';
const TAG = process.env.PERSONA_TAG ?? 'after';
const DIR = process.env.PERSONA_DIR ?? `${process.env.TMPDIR ?? '/tmp'}/personas`;
mkdirSync(DIR, { recursive: true });

interface Walk {
  clicks: number;
  chars: Record<string, number>;
  notes: string[];
  counts: Record<string, number | string>;
}

function walker(): Walk & { click: (l: Locator) => Promise<void> } {
  const w: Walk = { clicks: 0, chars: {}, notes: [], counts: {} };
  return {
    ...w,
    get clicks() {
      return w.clicks;
    },
    chars: w.chars,
    notes: w.notes,
    counts: w.counts,
    async click(l: Locator) {
      await l.click();
      w.clicks += 1;
    },
  };
}

const chars = (page: Page) =>
  page.locator('#main').evaluate((m) => (m as HTMLElement).innerText.replace(/\s+/g, '').length);
const visible = async (l: Locator) => (await l.count()) > 0 && (await l.first().isVisible());
const home = (page: Page) => page.getByRole('link', { name: /처음 화면/ }).first();

/** 품질 담당: 빈 프로젝트 → 예제 정리 → 학습 → 결과 → 폴더 검사 시작 */
async function quality(page: Page) {
  const w = walker();
  await page.goto(`${WEB}/?fake=fast`);
  await page.getByRole('heading', { level: 1 }).waitFor();
  w.chars.home = await chars(page);
  w.counts.cardsVisible = await page.locator('#main .taskcard:visible').count();
  await w.click(page.locator('#main .taskcard', { hasText: '양품/불량 분류' }).first());
  w.counts.choicesAfterCard = await page.locator('#main input[type=radio]:visible').count();
  await w.click(page.locator('#main').getByRole('button', { name: '시작', exact: true }));
  await page.waitForURL(/\/data$/);
  await page.getByRole('heading', { level: 1, name: '사진과 이름표' }).waitFor();
  w.chars.empty = await chars(page);
  await w.click(home(page));
  await page.getByRole('heading', { level: 1 }).waitFor();
  await w.click(page.getByRole('button', { name: '샘플로 시작' }));
  await page.waitForURL(/\/data$/);
  await page
    .getByText(/이름표 없는 사진/)
    .first()
    .waitFor();
  w.chars.arrange = await chars(page);
  w.counts.dataButtonsAbovePhotos = await page
    .locator('#main .exchange-bar button:visible, #main .title-row button:visible')
    .count();
  await w.click(page.getByRole('button', { name: /다음: 학습/ }));
  await page.waitForURL(/\/train$/);
  await page.getByRole('button', { name: '학습 시작', exact: true }).waitFor();
  w.chars.train = await chars(page);
  w.counts.trainButtons = await page.locator('#main button:visible').count();
  w.counts.trainAdvancedBeforeFirstModel = (await visible(
    page.getByRole('button', { name: /고급 학습 열기|화질 개선 열기|^고급$/ }),
  ))
    ? '보임'
    : '없음';
  await w.click(page.getByRole('button', { name: '학습 시작', exact: true }));
  await page.waitForURL(/\/result$/, { timeout: 60_000 });
  await page.getByRole('heading', { level: 1 }).waitFor();
  await page.waitForTimeout(500);
  w.chars.result = await chars(page);
  w.counts.resultButtons = await page.locator('#main button:visible').count();
  await w.click(page.getByRole('button', { name: '폴더 검사 시작' }));
  await page.getByRole('heading', { level: 1, name: '폴더 검사' }).waitFor();
  w.chars.inspect = await chars(page);
  w.counts.defaultSource = (await page.getByRole('radio', { name: '내 컴퓨터의 사진' }).isChecked())
    ? '내 컴퓨터의 사진'
    : '서버 폴더';
  w.counts.contradiction = (await visible(page.getByText(/폴더 감시는 제공하지 않습니다/)))
    ? '있음'
    : '없음';
  return w;
}

/** 작업자: 아침 검사에 남은 재검을 한 장씩 확정한다. 검사는 미리 돌려 둔다(세지 않음). */
async function worker(page: Page) {
  await page.goto(`${WEB}/p/recent-screw/operate/inspect?fake=fast`);
  const folder = page.getByRole('radio', { name: '서버 폴더' });
  if (await folder.count()) {
    await folder.check({ force: true });
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  }
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page
    .getByRole('heading', { level: 1, name: /확인할 사진이 남아/ })
    .waitFor({ timeout: 30_000 });
  await home(page).click();
  await page.getByRole('heading', { level: 1 }).waitFor();
  await page.waitForTimeout(800);

  const w = walker();
  w.chars.home = await chars(page);
  const queue = page
    .locator('.review-item, .queue-row', { hasText: '2라인 나사 검사' })
    .filter({ hasText: '재검' });
  if (await visible(queue)) {
    w.notes.push('첫 화면의 재검 대기에서 바로 연다');
    w.counts.homeFirstBlock = await page.locator('#main .home-block h2').first().innerText();
    await w.click(queue.getByRole('button', { name: /확인 시작/ }));
  } else {
    w.notes.push('최근 프로젝트 → 결과 → 폴더 검사 → 검사 기록 → 열기 → 확인 시작');
    w.counts.homeFirstBlock = '검사 유형 카드';
    await w.click(page.locator('.recent-open', { hasText: '2라인 나사 검사' }));
    await page.waitForURL(/\/result$/);
    await w.click(page.getByRole('button', { name: '폴더 검사 시작' }));
    await page.getByRole('heading', { level: 1, name: '폴더 검사' }).waitFor();
    const open = page.locator('.inspector-runs tbody tr').getByRole('link', { name: '열기' });
    if (!(await visible(open))) await w.click(page.getByRole('button', { name: /검사 기록/ }));
    await w.click(open.first());
    await page.getByRole('heading', { level: 1, name: /확인할 사진이 남아/ }).waitFor();
    w.chars.runList = await chars(page);
    await w.click(page.getByRole('button', { name: '확인 시작' }));
  }
  await page.getByRole('button', { name: '합격으로 확정', exact: true }).waitFor();
  w.chars.review = await chars(page);
  w.counts.clicksToFirstPhoto = w.clicks;
  await w.click(page.getByRole('button', { name: '합격으로 확정', exact: true }));
  return w;
}

/** 관리자: 라인 PC용 키를 발급하고 호출 예를 얻고, 결정 기록과 GPU 설정을 본다. 계정 메뉴 두 번은 따로 더한다. */
async function administrator(page: Page) {
  const w = walker();
  await page.goto(`${WEB}/admin?fake=fast`);
  await page.getByRole('heading', { level: 1 }).waitFor();
  const keysLink = page
    .getByRole('navigation', { name: '관리 구역' })
    .getByRole('link', { name: /API 키|라인 연동/ });
  await w.click(keysLink);
  await page.getByRole('button', { name: '키 발급' }).waitFor();
  await page.waitForTimeout(300);
  w.chars.keysBefore = await chars(page);
  w.counts.exampleBeforeIssue = (await visible(page.getByText(/requests\.post/))) ? '보임' : '없음';
  await w.click(page.getByRole('button', { name: '키 발급' }));
  await page.getByText(/지금 한 번만 볼 수 있습니다/).waitFor();
  await page.waitForTimeout(300);
  w.chars.keysAfter = await chars(page);
  const code = await page.locator('pre.code-block').allInnerTexts();
  w.counts.exampleLanguages = code.length;
  w.counts.timeoutValues = new Set(
    code.join('\n').match(/timeoutSeconds=\d+|timeout=\d+|TIMEOUT = \d+/g) ?? [],
  ).size;
  w.counts.modelPlaceholder = code.join('\n').includes('<모델 번호>') ? '있음' : '없음';
  w.counts.webhookOnKeysPage = (await visible(page.getByLabel('수신 주소'))) ? '있음' : '없음';
  await w.click(
    page.getByRole('navigation', { name: '관리 구역' }).getByRole('link', { name: '결정 기록' }),
  );
  await page.locator('table tbody tr').first().waitFor();
  w.chars.decisions = await chars(page);
  w.counts.englishReasons = await page.locator('table').getByText('low_confidence').count();
  w.counts.dateInput =
    (await page.locator('#main input[type=datetime-local]').count()) > 0
      ? 'datetime-local (브라우저 형식)'
      : (await page.locator('#main input[placeholder="yyyy-mm-dd"]').count()) > 0
        ? 'yyyy-mm-dd'
        : '없음';
  await w.click(
    page.getByRole('navigation', { name: '관리 구역' }).getByRole('link', { name: 'GPU' }),
  );
  await page.getByLabel('동시에 돌 학습 수').waitFor();
  await page.waitForTimeout(300);
  w.counts.gpuDefault = await page.getByLabel('동시에 돌 학습 수').inputValue();
  w.counts.folderSection = (await visible(page.getByRole('link', { name: /감시 폴더/ })))
    ? '있음'
    : '없음';
  return w;
}

const browser = await chromium.launch();
const result: Record<string, unknown> = { web: WEB, tag: TAG };
for (const [name, walk] of [
  ['quality', quality],
  ['worker', worker],
  ['administrator', administrator],
] as const) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const page = await ctx.newPage();
  try {
    const w = await walk(page);
    result[name] = { clicks: w.clicks, chars: w.chars, counts: w.counts, notes: w.notes };
  } catch (e) {
    result[name] = { error: String(e) };
  }
  await ctx.close();
}
await browser.close();
writeFileSync(join(DIR, `personas-${TAG}.json`), JSON.stringify(result, null, 2));
console.log(JSON.stringify(result, null, 2));
