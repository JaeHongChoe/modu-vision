import { expect, test, type Page } from '@playwright/test';
import { FAKE_PRETRAINED_CONTENT } from '../src/api/fake/setup';
import { chooseTask } from './home';

// 관리 요약(첫 화면), 사전 학습 파일 올리기·승인, 백업 기록, GPU 화면의 모순 제거. 가짜 어댑터 위에서 돈다.

const card = (page: Page, purpose: string) =>
  page.locator('.pretrained-card', { hasText: `${purpose} ·` });

const filePayload = (name: string, text: string) => ({
  name,
  mimeType: 'application/octet-stream',
  buffer: Buffer.from(text),
});

test('관리 화면은 요약으로 열리고, 확인이 필요한 항목이 먼저 오며 각 화면으로 간다', async ({
  page,
}) => {
  await page.goto('/admin?fake=fast,no-pretrained,disk-full&record=team-backups');
  await expect(page.getByRole('heading', { level: 1, name: '관리 요약' })).toBeVisible();
  const nav = page.getByRole('navigation', { name: '관리 구역' });
  await expect(nav.getByRole('link', { name: '요약' })).toHaveAttribute('aria-current', 'page');
  const tiles = page.locator('.summary-tile');
  await expect(tiles).toHaveCount(6);
  // 확인 필요(warn) 타일이 정상·참고보다 먼저 온다
  const tones = await tiles.evaluateAll((els) => els.map((e) => e.getAttribute('data-tone')));
  const firstOther = tones.findIndex((t) => t !== 'warn');
  expect(tones.slice(firstOther).includes('warn')).toBe(false);
  await expect(tiles.and(page.getByLabel('저장 공간', { exact: true }))).toHaveAttribute(
    'data-tone',
    'warn',
  );
  await expect(tiles.and(page.getByLabel('사전 학습 파일', { exact: true }))).toContainText(
    '승인 0 / 2',
  );
  await expect(tiles.and(page.getByLabel('사전 학습 파일', { exact: true }))).toContainText(
    '불량 위치 검출과 영역 분할 모델을 운영에 지정하려면 학습을 시작할 때 쓴 파일이 승인되어 있어야 합니다.',
  );
  await expect(tiles.and(page.getByLabel('사용자', { exact: true }))).toContainText(
    '사용 중 5명 · 관리자 1명',
  );
  await expect(tiles.and(page.getByLabel('백업', { exact: true }))).toContainText('다음 예약');
  const alerts = tiles.and(page.getByLabel('알림', { exact: true }));
  const settings = alerts.getByRole('link', { name: '라인 연동 열기', exact: true });
  await expect(settings).toHaveText('라인 연동 열기');
  await expect(settings).toHaveAttribute('href', '/admin/line-keys');
  await page.getByRole('link', { name: '사전 학습 파일 열기' }).click();
  await expect(page).toHaveURL(/\/admin\/pretrained/);
  await expect(page.getByRole('heading', { level: 1, name: '사전 학습 파일' })).toBeVisible();
  // 모르는 관리 주소는 요약으로 돌아온다
  await page.goto('/admin/nothing-here?fake=fast');
  await expect(page.getByRole('heading', { level: 1, name: '관리 요약' })).toBeVisible();
});

test('사전 학습 파일: 다른 파일은 해시가 달라 설치하지 않고, 원본 파일은 근거를 적어 승인한다', async ({
  page,
}) => {
  await page.goto('/admin/pretrained?fake=fast,no-pretrained');
  const det = card(page, '불량 위치 검출용');
  await expect(det).toContainText('설치되지 않음');
  await expect(det).toContainText('yolox_tiny_8x8.pth');
  // 승인 대상 해시는 전체 64자리를 보인다
  await expect(det.locator('.sha')).toHaveText(/^[0-9a-f]{64}$/);
  const upload = det.locator('.upload-block');

  // 1) 다른 내용의 파일: 끝까지 받지만 승인 때 전체 해시가 달라 거절되고 지워진다
  await upload
    .getByLabel('불량 위치 검출용 사전 학습 파일 선택')
    .setInputFiles(filePayload('yolox_tiny_8x8.pth', 'not the approved file\n'.repeat(5000)));
  await expect(upload.getByText('파일을 모두 받았습니다.', { exact: false })).toBeVisible();
  // 근거 없이 승인할 수 없다
  await upload.getByRole('button', { name: '해시 확인 후 승인' }).click();
  await expect(upload.getByText('라이선스와 승인 근거를 입력하십시오.')).toBeVisible();
  await upload.getByLabel('라이선스와 승인 근거').fill('게시자 표기 확인 (시험)');
  await upload.getByRole('button', { name: '해시 확인 후 승인' }).click();
  await expect(upload.getByText(/승인 대상 파일\(.+\)과 다릅니다/)).toBeVisible();
  await expect(det).toContainText('설치되지 않음');

  // 2) 원본 파일: 이름이 달라도 내용이 같으면 설치·승인한다
  await upload
    .getByLabel('불량 위치 검출용 사전 학습 파일 선택')
    .setInputFiles(filePayload('downloaded.pth', FAKE_PRETRAINED_CONTENT.yolox_tiny!));
  await expect(upload.getByText('고른 파일 · downloaded.pth')).toBeVisible();
  await expect(upload.getByRole('button', { name: '받은 파일 버리기' })).toBeVisible();
  await expect(
    upload.getByText('승인 대상 파일 이름(yolox_tiny_8x8.pth)과 다릅니다'),
  ).toBeVisible();
  await expect(upload.getByText('파일을 모두 받았습니다.', { exact: false })).toBeVisible();
  await upload
    .getByLabel('라이선스와 승인 근거')
    .fill(
      '모델 코드와 가중치, 학습 자료의 사용 조건을 각각 확인한 시험 기록. 사내 검사 모델 학습에만 사용.',
    );
  await upload.getByRole('button', { name: '해시 확인 후 승인' }).click();
  await expect(
    page.getByText(
      '불량 위치 검출용 파일의 전체 SHA-256이 일치해 설치하고 승인 기록을 남겼습니다.',
      {
        exact: false,
      },
    ),
  ).toBeVisible();
  await expect(det).toContainText('승인됨');
  await expect(det).toContainText('모델의 평가 결과와 지정 상태를 확인하십시오.');
  await expect(det).not.toContainText('이 파일로 학습한 모델은 운영 검사에 쓸 수 있습니다.');
  await expect(det).toContainText('화면에서 올림');
  await expect(det).toContainText('사내 검사 모델 학습에만 사용');
  await expect(det.locator('.upload-block')).toHaveCount(0);
  await expect(card(page, '불량 영역 분할용')).toContainText('설치되지 않음');
});

test('서버에 직접 복사하는 길: 파일이 없으면 그 이유를 말한다', async ({ page }) => {
  await page.goto('/admin/pretrained?fake=fast,no-pretrained');
  const seg = card(page, '불량 영역 분할용');
  await seg.getByText('서버에 직접 복사한 파일 승인').click();
  await expect(seg).toContainText('mscan_t_20230227-119e8c9f.pth 이름으로 복사한 뒤');
  await seg.locator('details').getByLabel('라이선스와 승인 근거').fill('게시자 표기 확인 (시험)');
  await seg.getByRole('button', { name: '서버 파일 확인 후 승인' }).click();
  await expect(
    seg.getByText(/설치 폴더에 mscan_t_20230227-119e8c9f\.pth 파일이 없습니다/),
  ).toBeVisible();
  await expect(seg).toContainText('설치되지 않음');
});

test('올리다 멈추면 받은 만큼 남고, 이어 올려 끝낸다', async ({ page }) => {
  // fast를 쓰지 않아 조각 사이에 멈출 틈이 있다
  await page.goto('/admin/pretrained?fake=no-pretrained');
  const upload = card(page, '불량 영역 분할용').locator('.upload-block');
  await upload
    .getByLabel('불량 영역 분할용 사전 학습 파일 선택')
    .setInputFiles(
      filePayload('mscan_t_20230227-119e8c9f.pth', FAKE_PRETRAINED_CONTENT.segnext_t!),
    );
  await expect(upload.getByText(/받음 \([1-9]\d?%\)/)).toBeVisible();
  await upload.getByRole('button', { name: '멈춤' }).click();
  await expect(upload.getByText(/멈췄습니다\. 받은 부분은 서버에 남아 있습니다/)).toBeVisible();
  const paused = Number(
    /\((\d+)%\)/.exec((await upload.getByText(/받음 \(/).textContent()) ?? '')?.[1],
  );
  expect(paused).toBeGreaterThan(0);
  expect(paused).toBeLessThan(100);
  await upload.getByRole('button', { name: '이어 올리기' }).click();
  await expect(upload.getByText('파일을 모두 받았습니다.', { exact: false })).toBeVisible({
    timeout: 10_000,
  });
  await expect(upload.getByText(/받음 \(100%\)/)).toBeVisible();
});

test('검출·분할 프로젝트를 만들 때 승인된 파일이 없으면 경고하고, 등록하면 경고가 사라진다', async ({
  page,
}) => {
  await page.goto('/?fake=fast,no-pretrained');
  await chooseTask(page, '불량 영역 분할');
  const warning = page.getByTestId('pretrained-create-warning');
  await expect(warning).toContainText('승인된 사전 학습 파일이 없습니다');
  await expect(warning).toContainText('영역 분할에 필요한');
  await warning.getByRole('link', { name: '사전 학습 파일 등록' }).click();
  await expect(page).toHaveURL(/\/admin\/pretrained/);
  const upload = card(page, '불량 영역 분할용').locator('.upload-block');
  await upload
    .getByLabel('불량 영역 분할용 사전 학습 파일 선택')
    .setInputFiles(
      filePayload('mscan_t_20230227-119e8c9f.pth', FAKE_PRETRAINED_CONTENT.segnext_t!),
    );
  await upload.getByLabel('라이선스와 승인 근거').fill('게시자 표기 확인 (시험)');
  await upload.getByRole('button', { name: '해시 확인 후 승인' }).click();
  await expect(card(page, '불량 영역 분할용')).toContainText('승인됨');
  // 같은 세션에서 처음 화면으로 돌아가면 영역 분할 경고는 사라지고 검출 경고는 남는다
  await page.locator('a.brand').click();
  await chooseTask(page, '불량 영역 분할');
  await expect(page.getByTestId('pretrained-create-warning')).toHaveCount(0);
  await chooseTask(page, '불량 위치 검출');
  await expect(page.getByTestId('pretrained-create-warning')).toContainText(
    '불량 위치 검출에 필요한',
  );
});

test('백업: 팀 설치는 다음 예약과 최근 기록(크기·건수·소요 시간)을, 단일 설치는 안내를 보인다', async ({
  page,
}) => {
  await page.goto('/admin/storage?fake=fast&record=team-backups');
  const region = page.getByRole('region', { name: '백업' });
  const guide = region.getByRole('link', { name: /백업과 복구/ });
  const tab = page.waitForEvent('popup');
  await guide.click();
  const help = await tab;
  await expect(
    help.getByRole('heading', { name: '백업과 다른 경로·서버로 복구', exact: true }),
  ).toBeInViewport();
  await help.close();
  await expect(region).toContainText(/켜짐 · 다음 \d{4}-\d{2}-\d{2} 03:00/);
  const rows = region.locator('table.backup-history tbody tr');
  await expect(rows).toHaveCount(2);
  await expect(region.getByRole('columnheader', { name: '프로젝트' })).toHaveCSS(
    'white-space',
    'nowrap',
  );
  await expect(rows.nth(0)).toContainText('예약');
  await expect(rows.nth(0)).toContainText('157 MiB');
  await expect(rows.nth(0)).toContainText('2,016장');
  await expect(rows.nth(0)).toContainText('17초');
  await expect(rows.nth(1)).toContainText('수동');
  // 작은 백업도 크기를 MiB 단위로 표시한다.
  await expect(region).not.toContainText('0.1 GB');
  await expect(region).not.toContainText('0.1 GiB');

  await page.goto('/admin/storage?fake=fast');
  await expect(guide).toBeVisible();
  await expect(page.getByRole('region', { name: '백업' })).toContainText(
    '로그인 없는 단일 사용자 설치에는 서버 백업 예약과 기록이 없습니다',
  );
});
