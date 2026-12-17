import { expect, test, type Page } from '@playwright/test';
import { FAKE_PRETRAINED_CONTENT } from '../src/api/fake/setup';

// 설치 안내 (가짜 어댑터): 검사 판정 장치와 가속 실행 프로그램 설치 방법, 사전 학습 파일의 공식 배포처와
// 받는 절차, 모두 받았지만 승인 전에 화면을 떠난 업로드를 다시 열어 승인하는 길.

const installCard = (page: Page) => page.getByRole('region', { name: '가속 실행 프로그램 설치' });
const card = (page: Page, purpose: string) =>
  page.locator('.pretrained-card', { hasText: `${purpose} ·` });

test('CPU로 판정하는 서버: 까닭과 조치, 빠진 실행 프로그램의 사용 조건과 설치 명령을 보인다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/model/acceleration?fake=fast&accel=none');
  const install = installCard(page);
  await expect(install.getByTestId('inspection-device')).toContainText('검사 판정 장치 · CPU');
  await expect(install.getByTestId('inspection-device')).toContainText(
    'NVIDIA GPU를 찾지 못해 검사 판정은 CPU에서 실행합니다.',
  );
  await expect(install.getByTestId('inspection-device')).toContainText('조치');
  const openvino = install.getByTestId('runtime-install-openvino');
  await expect(openvino).toContainText('설치되지 않음');
  await expect(openvino.getByRole('link', { name: /OpenVINO Apache-2\.0/ })).toHaveAttribute(
    'href',
    'https://github.com/intel/onnxruntime/blob/main/LICENSE',
  );
  await expect(openvino.getByLabel('OpenVINO 설치 명령')).toHaveText(
    /deploy\/install-runtime openvino\s+deploy\/teamctl restart/,
  );
  const tensorrt = install.getByTestId('runtime-install-tensorrt');
  await expect(tensorrt).toContainText(
    '검사 판정이 GPU에서 실행되고 있지 않아 TensorRT를 쓸 수 없습니다.',
  );
  await expect(tensorrt.getByLabel('TensorRT 설치 명령')).toHaveCount(0);
});

test('GPU로 판정하는 서버: 장치와 설치된 실행 프로그램을 보인다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/model/acceleration?fake=fast&accel=gpu');
  const install = installCard(page);
  await expect(install.getByTestId('inspection-device')).toContainText('검사 판정 장치 · GPU');
  await expect(install.getByTestId('inspection-device')).toContainText('GPU 0(NVIDIA RTX A2000)');
  await expect(install.getByTestId('runtime-install-tensorrt')).toContainText('설치됨');
  await expect(install.getByTestId('runtime-install-openvino')).toContainText(
    'GPU 판정과 OpenVINO를 같은 환경에서 사용할 수 없습니다.',
  );
  await expect(install.locator('pre')).toHaveCount(0);
});

test('사전 학습 파일: SHA-256 옆에 공식 배포처·사용 조건과 받는 명령을 보인다', async ({
  page,
}) => {
  await page.goto('/admin/pretrained?fake=fast,no-pretrained');
  const det = card(page, '불량 위치 검출용');
  await expect(
    det.getByRole('link', { name: /storage\.openvinotoolkit\.org.*yolox_tiny_8x8\.pth$/ }),
  ).toBeVisible();
  await expect(
    det.getByRole('link', {
      name: 'https://github.com/Megvii-BaseDetection/YOLOX/blob/main/LICENSE',
    }),
  ).toBeVisible();
  await expect(det).toContainText('COCO로 학습한 파일입니다');
  await det.getByText('파일을 받아 등록하는 방법').click();
  const commands = det.getByLabel('yolox_tiny_8x8.pth 받기와 확인 명령');
  await expect(commands).toContainText(
    'curl -fL -o yolox_tiny_8x8.pth https://storage.openvinotoolkit.org/',
  );
  await expect(commands).toContainText('sha256sum yolox_tiny_8x8.pth');
  expect(await commands.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
  await expect(det.getByText(/8 MiB씩 나누어/)).toBeVisible();
});

test('모두 보낸 뒤 승인하지 않고 떠났다가 돌아오면 다시 올리지 않고 승인한다', async ({ page }) => {
  await page.goto('/admin/pretrained?fake=fast,no-pretrained');
  const seg = () => card(page, '불량 영역 분할용');
  await seg()
    .locator('.upload-block')
    .getByLabel('불량 영역 분할용 사전 학습 파일 선택')
    .setInputFiles({
      name: 'mscan_t_20230227-119e8c9f.pth',
      mimeType: 'application/octet-stream',
      buffer: Buffer.from(FAKE_PRETRAINED_CONTENT.segnext_t!),
    });
  await expect(seg().getByText(/받음 \(100%\)/)).toBeVisible({ timeout: 10_000 });
  // 승인하지 않고 다른 관리 화면으로 갔다가 돌아온다 (같은 가짜 서버 상태를 쓰도록 화면 안에서 이동)
  const nav = page.getByRole('navigation', { name: '관리 구역' });
  await nav.getByRole('link', { name: 'GPU', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1, name: '서버 GPU' })).toBeVisible();
  await nav.getByRole('link', { name: '사전 학습 파일', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1, name: '사전 학습 파일' })).toBeVisible();
  const received = seg().getByTestId('pretrained-received');
  await expect(received).toContainText(
    '파일을 모두 받았습니다. 확인 내용을 적어 승인하면 등록이 끝납니다.',
  );
  await expect(seg()).not.toContainText('이전에 올리다');
  await received.getByLabel('라이선스와 승인 근거').fill('게시자 표기 확인 (시험)');
  await received.getByRole('button', { name: '해시 확인 후 승인' }).click();
  await expect(seg()).toContainText('승인됨');
  await expect(seg().getByTestId('pretrained-received')).toHaveCount(0);
});
