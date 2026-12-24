// 가짜 어댑터 위의 각 화면을 밝게·어둡게 찍어 docs/fake-*.png로 저장한다.
// 실행: npm run build 한 뒤  node scripts/capture-screens.ts
// (진짜 백엔드 화면은 npm run test:e2e:http가 docs/http-*.png로 저장한다.)
import { chromium, type Page } from '@playwright/test';
import { spawn } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { resolve } from 'node:path';

const root = resolve(import.meta.dirname, '..');
const out = resolve(root, 'docs');
mkdirSync(out, { recursive: true });
// 같은 서버에서 다른 작업이 4174를 쓰고 있으면 CAPTURE_PORT로 바꾼다.
const PORT = process.env.CAPTURE_PORT ?? '4174';
const BASE = `http://127.0.0.1:${PORT}`;

// npx를 거치지 않고 vite를 직접 띄운다. npx로 띄우면 끝에 npx만 꺼지고 vite preview가 남는다.
const preview = spawn(
  process.execPath,
  [
    resolve(root, 'node_modules/vite/bin/vite.js'),
    'preview',
    '--host',
    '127.0.0.1',
    '--port',
    PORT,
    '--strictPort',
  ],
  { cwd: root, stdio: 'ignore' },
);

const ready = async () => {
  for (let i = 0; i < 50; i++) {
    try {
      if ((await fetch(BASE)).ok) return;
    } catch {
      /* 아직 안 떴다 */
    }
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error('vite preview가 뜨지 않았습니다');
};

const toResult = async (p: Page) => {
  await p.goto(`${BASE}/?fake=fast`);
  await p.locator('.recent-open').first().click();
  await p.getByRole('heading', { level: 1 }).waitFor();
};

const sampleData = async (p: Page) => {
  await p.goto(`${BASE}/?fake=fast`);
  await p.getByRole('button', { name: '샘플로 시작' }).click();
  await p.getByRole('heading', { name: '사진과 이름표' }).waitFor();
};

const segmentationEditor = async (p: Page) => {
  await p.goto(`${BASE}/?fake=fast`);
  await p.getByRole('radio', { name: /^불량 영역 분할/ }).check({ force: true });
  await p.locator('#main').getByRole('button', { name: '시작', exact: true }).click();
  await p.getByRole('button', { name: '폴더 선택' }).click();
  await p.getByRole('application', { name: /마스크 편집 영역/ }).waitFor();
  await p.waitForTimeout(500);
};

const drawStroke = async (p: Page) => {
  await p.keyboard.press('b');
  const box = await p.getByRole('application', { name: /마스크 편집 영역/ }).boundingBox();
  if (!box) return;
  await p.mouse.move(box.x + box.width * 0.25, box.y + box.height * 0.3);
  await p.mouse.down();
  await p.mouse.move(box.x + box.width * 0.55, box.y + box.height * 0.5, { steps: 6 });
  await p.mouse.up();
};

const segmentationResult = async (p: Page) => {
  await segmentationEditor(p);
  await p.getByRole('button', { name: /다음: 학습/ }).click();
  await p.getByRole('button', { name: '학습 시작', exact: true }).click();
  await p.waitForURL(/\/result$/, { timeout: 20_000 });
  await p.getByRole('heading', { level: 1 }).waitFor();
  await p.locator('.wrong-group').first().waitFor();
};

/** 실험용 패치 모델로 학습해 결과 화면까지 간다 */
const trainPatch = async (p: Page) => {
  await p.goto(`${BASE}/p/recent-screw/train/advanced/settings?fake=fast`);
  await p.getByLabel(/실험용 모델도 표시/).check();
  await p.locator('.model-card').filter({ hasText: '원본 패치 경량형' }).click();
  await p.getByRole('button', { name: '이 설정으로 학습' }).click();
  await p.waitForURL(/\/result$/, { timeout: 30_000 });
  await p.getByRole('heading', { level: 1, name: /실험용 모델의 결과/ }).waitFor();
};

const judgeUpload = async (p: Page, scope: string) => {
  const [chooser] = await Promise.all([
    p.waitForEvent('filechooser'),
    p.locator(scope).getByRole('button', { name: '사진 선택' }).click(),
  ]);
  await chooser.setFiles({
    name: 'x.png',
    mimeType: 'image/png',
    buffer: Buffer.from('x'.repeat(2400)),
  });
};

const shots: {
  name: string;
  setup: (p: Page) => Promise<void>;
  /** 기본 1280×900. 휴대전화·태블릿 폭도 찍는다. */
  widths?: number[];
  fullPage?: boolean;
}[] = [
  {
    name: '1-start',
    setup: async (p) => {
      await p.goto(`${BASE}/?fake=fast`);
      await p.getByRole('radio', { name: /^양품\/불량 분류/ }).check({ force: true });
      await p.locator('.recent-open').first().waitFor();
    },
  },
  {
    name: '2-data',
    setup: async (p) => {
      await p.goto(`${BASE}/?fake=fast`);
      await p.getByRole('button', { name: '샘플로 시작' }).click();
      await p.getByRole('heading', { name: '사진과 이름표' }).waitFor();
      await p.locator('.thumb').first().click();
    },
  },
  {
    name: '2-data-location',
    setup: async (p) => {
      await p.goto(`${BASE}/?fake=fast`);
      await p.locator('.recent-open').nth(2).click();
      await p.getByRole('heading', { name: '사진과 이름표' }).waitFor();
    },
  },
  {
    name: '3-train',
    setup: async (p) => {
      await p.goto(`${BASE}/?fake=fast`);
      await p.getByRole('button', { name: '샘플로 시작' }).click();
      await p.getByRole('button', { name: /다음: 학습/ }).click();
      await p.getByRole('heading', { name: '학습 시작', level: 1 }).waitFor();
    },
  },
  {
    name: '3-train-running',
    setup: async (p) => {
      await p.goto(`${BASE}/`);
      await p.getByRole('button', { name: '샘플로 시작' }).click();
      await p.getByRole('button', { name: /다음: 학습/ }).click();
      await p.getByRole('button', { name: '학습 시작', exact: true }).click();
      await p.getByRole('heading', { name: '모델 학습 중' }).waitFor();
      await p.waitForTimeout(4500);
    },
  },
  {
    name: '4-result',
    setup: async (p) => {
      await toResult(p);
      await p.getByRole('button', { name: '예시 사진 3로 판정' }).click();
      await p.locator('.vbadge').waitFor();
    },
  },
  {
    name: '2-data-selection',
    widths: [1280, 820, 390],
    setup: async (p) => {
      await sampleData(p);
      const thumbs = p.locator('[id^="bin-"]').first().locator('button.thumb');
      await thumbs.nth(1).click();
      await thumbs.nth(6).click({ modifiers: ['Shift'] });
    },
  },
  {
    name: '2-data-lightbox',
    widths: [1280, 390],
    fullPage: false,
    setup: async (p) => {
      await sampleData(p);
      await p.locator('[id^="bin-"] button.thumb').first().dblclick();
      await p.getByRole('dialog').waitFor();
    },
  },
  {
    name: '2-data-upload',
    setup: async (p) => {
      await p.goto(`${BASE}/?fake=slow`);
      await p.getByText('양품/불량 분류', { exact: true }).click();
      await p.locator('#main').getByRole('button', { name: '시작', exact: true }).click();
      await p.getByRole('button', { name: '폴더 선택' }).click();
      await p.getByRole('region', { name: '사진 업로드' }).waitFor();
      await p.waitForTimeout(1500);
    },
  },
  {
    name: '4-result-missed-first',
    widths: [1280, 390],
    setup: async (p) => {
      // 샘플은 '양품'을 정상 이름표로 알아보므로 놓친 불량이 먼저 묶인다.
      await sampleData(p);
      await p.getByRole('button', { name: /다음: 학습/ }).click();
      await p.getByRole('button', { name: '학습 시작', exact: true }).click();
      await p.waitForURL(/\/result$/, { timeout: 20_000 });
      await p.locator('.wrong-group').first().waitFor();
    },
  },
  {
    name: '0-not-found',
    setup: async (p) => {
      await p.goto(`${BASE}/no/such/page`);
      await p.getByRole('heading', { level: 1 }).waitFor();
    },
  },
  {
    name: '4-result-inspect',
    setup: async (p) => {
      await toResult(p);
      await p.getByRole('button', { name: '폴더 검사 시작' }).click();
      await p.getByRole('heading', { name: '폴더 검사', level: 1 }).waitFor();
      await p.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await p.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
      await p.getByRole('button', { name: '검사 시작', exact: true }).click();
      await p.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor();
    },
  },
  {
    name: 'seg-1-editor',
    widths: [1280, 820],
    setup: async (p) => {
      await segmentationEditor(p);
      await p.getByRole('button', { name: /IMG_011/ }).click();
      await p.getByRole('application', { name: /마스크 편집 영역/ }).focus();
      await p.keyboard.press('1');
      await drawStroke(p);
    },
  },
  {
    name: 'seg-2-result',
    widths: [1280, 820],
    setup: async (p) => {
      await segmentationResult(p);
    },
  },
  {
    name: 'seg-3-overlay',
    fullPage: false,
    setup: async (p) => {
      await segmentationResult(p);
      await p.locator('button.ph-zoom').first().click();
      await p.getByRole('dialog').locator('.mask-compare canvas').waitFor();
    },
  },
  {
    name: 'inspect-1-start',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/operate/inspect?fake=fast`);
      await p.getByRole('heading', { name: '폴더 검사', level: 1 }).waitFor();
    },
  },
  {
    name: 'inspect-2-run',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/operate/inspect?fake=fast`);
      await p.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await p.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
      await p.getByRole('button', { name: '검사 시작', exact: true }).click();
      await p.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor();
      await p.locator('table.run-table tbody tr').first().waitFor();
    },
  },
  {
    // 보통의 검사: 합격·불합격·재검이 섞여 있고, 불합격 사진에는 찾은 영역이 그려져 있다
    name: 'inspect-3-review',
    fullPage: false,
    widths: [1280, 820],
    setup: async (p) => {
      await segmentationResult(p);
      await p.getByRole('button', { name: '폴더 검사 시작' }).click();
      await p.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await p.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
      await p.getByRole('button', { name: '검사 시작', exact: true }).click();
      await p.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor();
      await p.getByRole('radio', { name: /^불합격/ }).check({ force: true });
      await p.locator('table.run-table tbody tr').first().getByRole('button').click();
      await p.getByLabel('한 장씩 확인').waitFor();
      await p.locator('.review-image img').first().waitFor();
      await p.getByLabel('한 장씩 확인').scrollIntoViewIfNeeded();
      await p.waitForTimeout(400);
    },
  },
  {
    name: 'inspect-4-list-mixed',
    setup: async (p) => {
      await segmentationResult(p);
      await p.getByRole('button', { name: '폴더 검사 시작' }).click();
      await p.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await p.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
      await p.getByRole('button', { name: '검사 시작', exact: true }).click();
      await p.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor();
      await p.getByRole('radio', { name: /^전체/ }).check({ force: true });
      await p.locator('table.run-table tbody tr').nth(8).waitFor();
    },
  },
  {
    name: 'package-ready',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/operate/model/package?fake=fast`);
      await p.getByRole('button', { name: '패키지 만들기' }).click();
      await p.getByRole('heading', { name: '패키지를 만들었습니다' }).waitFor();
    },
  },
  {
    name: 'package-failed',
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/operate/model/package?fake=fast,package-fail`);
      await p.getByRole('button', { name: '패키지 만들기' }).click();
      await p.getByRole('alert').waitFor();
    },
  },
  {
    name: 'train-0-main',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/train?fake=fast`);
      await p.getByRole('button', { name: '고급 학습 열기' }).waitFor();
    },
  },
  {
    name: 'train-1-advanced',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/train/advanced/settings?fake=fast`);
      await p.locator('.model-card').first().waitFor();
    },
  },
  {
    name: 'train-2-refused',
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/train/advanced/settings?fake=fast`);
      await p.getByLabel('한 번에 보는 사진 수').fill('32');
      await p.getByLabel('입력 크기', { exact: true }).selectOption('320');
      await p.getByRole('button', { name: '이 설정으로 학습' }).click();
      await p.getByRole('alert').filter({ hasText: '시작 전 점검 결과' }).waitFor();
    },
  },
  {
    name: 'train-3-models-compare',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/operate/model?fake=fast`);
      await p.getByRole('button', { name: '사용할 모델로 지정' }).first().click();
      await p.getByText('사용할 모델로 지정했습니다.').waitFor();
      await p
        .getByRole('checkbox', { name: /비교에 넣기/ })
        .nth(0)
        .check();
      await p
        .getByRole('checkbox', { name: /비교에 넣기/ })
        .nth(1)
        .check();
      await p.getByRole('button', { name: '선택한 모델 비교' }).click();
      await p.getByRole('table', { name: '모델별 비교' }).waitFor();
    },
  },
  {
    // 확정은 즉시 기록되고, 방금 확정은 되돌릴 수 있다 (되돌리기도 기록으로 남는다)
    name: 'inspect-6-undo',
    fullPage: false,
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/operate/inspect?fake=fast`);
      await p.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await p.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
      await p.getByRole('button', { name: '검사 시작', exact: true }).click();
      await p.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor();
      await p.getByRole('button', { name: '확인 시작' }).click();
      await p.getByLabel('한 장씩 확인').waitFor();
      await p.keyboard.press('f');
      await p.getByText('불합격으로 확정해 서버에 기록했습니다.').first().waitFor();
      await p.getByLabel('한 장씩 확인').scrollIntoViewIfNeeded();
      await p.waitForTimeout(400);
    },
  },
  {
    // 다른 곳에서 검사 기준이 바뀐 뒤의 오래된 확정은 서버가 409로 거절하고, 화면이 이유를 알린다
    name: 'inspect-7-stale',
    fullPage: false,
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/operate/inspect?fake=fast,stale-policy`);
      await p.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await p.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
      await p.getByRole('button', { name: '검사 시작', exact: true }).click();
      await p.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor();
      await p.getByRole('button', { name: '확인 시작' }).click();
      await p.getByLabel('한 장씩 확인').waitFor();
      await p.keyboard.press('f');
      await p
        .getByText(/판정 기준이 다른 곳에서 바뀌어 확정을 기록하지 않았습니다/)
        .first()
        .waitFor();
      await p.getByLabel('한 장씩 확인').scrollIntoViewIfNeeded();
      await p.waitForTimeout(300);
    },
  },
  {
    name: 'train-5-preflight',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/train/advanced/settings?fake=fast`);
      await p.getByLabel('한 번에 보는 사진 수').fill('4');
      await p.getByRole('button', { name: '시작 전 점검' }).click();
      await p.getByText(/GPU 메모리에 들어갑니다/).waitFor();
      await p.getByText(/GPU 메모리에 들어갑니다/).scrollIntoViewIfNeeded();
    },
  },
  {
    // 후보 시험이 만든 모델은 '후보'로 구별되고, 기록된 평가·설정·이름이 목록에 있다
    name: 'train-6-models-candidates',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/train/advanced/search?fake=fast`);
      await p.getByRole('button', { name: '후보 시험 시작' }).click();
      await p.getByRole('heading', { name: '후보 시험을 마쳤습니다' }).waitFor({ timeout: 20_000 });
      await p.getByRole('link', { name: '모델 목록과 비교' }).click();
      await p.getByRole('table', { name: '완료한 모델' }).waitFor();
      await p.getByRole('button', { name: '기록된 설정 보기' }).first().click();
      await p.getByLabel('이름', { exact: true }).fill('라인 2 시험 모델');
      await p.getByLabel('메모').fill('조명을 바꾼 뒤 학습');
      await p.getByRole('button', { name: '저장', exact: true }).click();
      await p.getByText('이름과 메모를 저장했습니다.').waitFor();
    },
  },
  {
    name: 'seg-6-overlays',
    fullPage: false,
    setup: async (p) => {
      await segmentationResult(p);
      await p.locator('button.ph-zoom').first().click();
      const d = p.getByRole('dialog');
      await d.getByRole('checkbox', { name: /모델이 찾은 영역 \(예측 마스크\)/ }).check();
      await d.getByRole('checkbox', { name: /정답에 맞은 영역/ }).check();
      const next = d.getByRole('button', { name: '다음 사진' });
      for (let i = 0; i < 12 && (await d.locator('rect[stroke="#14b8a6"]').count()) === 0; i++) {
        await next.click();
        await p.waitForTimeout(100);
      }
      await d.locator('.mask-compare canvas').waitFor();
      await p.waitForTimeout(300);
    },
  },
  {
    name: 'seg-7-export',
    fullPage: false,
    setup: async (p) => {
      await segmentationEditor(p);
      await p.getByRole('button', { name: '결함 없음으로 저장' }).click();
      await p.getByRole('button', { name: '이전' }).click();
      await p.getByRole('button', { name: 'LabelMe JSON' }).waitFor();
      await p.getByRole('button', { name: 'LabelMe JSON' }).scrollIntoViewIfNeeded();
      await p.waitForTimeout(300);
    },
  },
  {
    name: 'patch-1-result',
    widths: [1280, 820],
    setup: async (p) => {
      await trainPatch(p);
      await judgeUpload(p, '#patchdrop');
      await p.locator('.patch-evidence').waitFor();
      await p.waitForTimeout(400);
    },
  },
  {
    name: 'patch-2-inspect-review',
    fullPage: false,
    setup: async (p) => {
      await trainPatch(p);
      await p.getByRole('button', { name: '폴더 검사 시작' }).click();
      await p.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await p.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
      await p.getByRole('button', { name: '검사 시작', exact: true }).click();
      await p.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor({ timeout: 20_000 });
      await p.getByRole('radio', { name: /^불합격/ }).check({ force: true });
      await p.locator('table.run-table tbody tr').first().getByRole('button').click();
      await p.getByLabel('한 장씩 확인').waitFor();
      await p.getByLabel('한 장씩 확인').scrollIntoViewIfNeeded();
      await p.waitForTimeout(400);
    },
  },
  // 진입과 이동 구조 (오늘 · 도구 메뉴 · 학습의 고급 입구 · 관리)
  {
    name: 'ia-1-home',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/?fake=fast`);
      await p.getByRole('heading', { level: 1, name: '오늘' }).waitFor();
    },
  },
  {
    name: 'ia-2-home-review',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/operate/inspect?fake=fast`);
      await p.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await p.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
      await p.getByRole('button', { name: '검사 시작', exact: true }).click();
      await p.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor({ timeout: 20_000 });
      await p.getByRole('link', { name: /처음 화면/ }).click();
      await p.getByRole('heading', { name: '재검 대기' }).waitFor();
    },
  },
  {
    name: 'ia-3-home-attached',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/?fake=fast`);
      await p.locator('#main .taskcard', { hasText: '양품/불량 분류' }).click();
      await p.getByLabel('프로젝트 이름').waitFor();
    },
  },
  {
    name: 'ia-4-home-more',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/?fake=fast`);
      await p.locator('#main details.more-tasks summary').click();
      await p.locator('#main .taskcard', { hasText: '문자 읽기' }).click();
      await p.getByLabel('프로젝트 이름').waitFor();
    },
  },
  {
    name: 'ia-5-data-tools',
    widths: [1280, 820],
    fullPage: false,
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/data?fake=fast`);
      await p.getByRole('heading', { level: 1, name: '사진과 이름표' }).waitFor();
      await p.locator('#main').getByRole('button', { name: '도구' }).click();
      await p.getByRole('menu').waitFor();
    },
  },
  {
    name: 'ia-6-data-drawer',
    widths: [1280, 820],
    fullPage: false,
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-bracket/data?fake=fast`);
      await p.getByRole('heading', { level: 1, name: '사진과 이름표' }).waitFor();
      await p.locator('#main').getByRole('button', { name: '도구' }).click();
      await p.getByRole('menuitem', { name: '이름표 가져오기' }).click();
      await p.getByRole('dialog', { name: '이름표 가져오기' }).waitFor();
      await p.waitForTimeout(300);
    },
  },
  {
    name: 'ia-7-train-first',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-parts/train?fake=fast`);
      await p.getByRole('button', { name: '학습 시작', exact: true }).waitFor();
    },
  },
  {
    name: 'ia-8-train-built',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/train?fake=fast`);
      await p.getByRole('heading', { name: '결과가 만족스럽지 않으면' }).waitFor();
    },
  },
  {
    name: 'ia-9-advanced-models',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/train/advanced/settings?fake=fast`);
      await p.locator('.model-card').first().waitFor();
      await p.locator('details.admin-check summary').click();
    },
  },
  {
    name: 'ia-10-inspect-start',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/operate/inspect?fake=fast`);
      await p.getByRole('heading', { level: 1, name: '폴더 검사' }).waitFor();
    },
  },
  {
    name: 'ia-11-admin-gpus',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/admin/gpus?fake=fast`);
      await p.getByLabel('동시에 돌 학습 수').waitFor();
      await p.waitForTimeout(400);
    },
  },
  {
    name: 'ia-12-admin-line',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/admin/line-keys?fake=fast`);
      await p.getByRole('button', { name: '키 발급' }).click();
      await p.getByText(/지금 한 번만 볼 수 있습니다/).waitFor();
      await p.waitForTimeout(400);
    },
  },
  {
    name: 'ia-13-admin-decisions',
    widths: [1280, 820],
    setup: async (p) => {
      await p.goto(`${BASE}/admin/decisions?fake=fast`);
      await p.locator('table tbody tr').first().waitFor();
    },
  },
  {
    name: 'train-4-search-running',
    setup: async (p) => {
      await p.goto(`${BASE}/p/recent-screw/train/advanced/search`);
      await p.getByLabel('학습 횟수(예산)').selectOption('3');
      await p.getByRole('button', { name: '후보 시험 시작' }).click();
      await p.getByRole('heading', { name: '후보 시험 진행 중' }).waitFor();
      await p.waitForTimeout(3500);
    },
  },
];

const browser = await chromium.launch();
try {
  await ready();
  const only = process.argv.slice(2);
  for (const s of shots) {
    if (only.length && !only.includes(s.name)) continue;
    for (const width of s.widths ?? [1280]) {
      const page = await browser.newPage({
        viewport: { width, height: width < 600 ? 844 : 900 },
      });
      await s.setup(page);
      const suffix = width === 1280 ? '' : `-${width}`;
      for (const scheme of ['light', 'dark'] as const) {
        await page.emulateMedia({ colorScheme: scheme });
        await page.waitForTimeout(300);
        const name = `fake-${s.name}${suffix}-${scheme}.png`;
        await page.screenshot({ path: resolve(out, name), fullPage: s.fullPage ?? true });
        console.log('saved', `docs/${name}`);
      }
      await page.close();
    }
  }
} finally {
  await browser.close();
  preview.kill();
}
