import { expect, test } from '@playwright/test';

// 실시간 검사(폴더 감시), 라인 API 키, 결정 기록과 통보. 가짜 어댑터 위에서 돈다.

test('실시간 검사: 들어오는 방식을 쉬운 말로 고르고 시작해 일시 정지·재개·중지한다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/result/inspect?fake=fast');
  await page.getByRole('button', { name: '실시간 검사 시작하기' }).click();
  await expect(page.getByRole('heading', { level: 1, name: '실시간 검사' })).toBeVisible();
  // 세 가지 방식이 모두 문장으로 설명된다
  await expect(page.getByText(/크기와 수정 시각이 정해진 시간 동안 바뀌지 않고/)).toBeVisible();
  await page.getByRole('radio', { name: /이름 바꾸기/ }).check();
  await expect(page.getByRole('textbox', { name: '임시 이름 패턴' })).toBeVisible();
  await page.getByRole('radio', { name: /완료 표시/ }).check();
  await expect(page.getByText(/\.batch\.ready/)).toBeVisible();
  await expect(page.getByRole('textbox', { name: '임시 이름 패턴' })).toHaveCount(0);
  // 범위를 벗어난 숫자는 시작을 막는다
  await page.getByLabel('안정화 대기 시간(초)').fill('0');
  await expect(page.getByRole('button', { name: '실시간 검사 시작', exact: true })).toBeDisabled();
  await page.getByLabel('안정화 대기 시간(초)').fill('2');
  await page.getByLabel('판정한 사진을 복사할 폴더').selectOption('검사 보관');
  await page.getByRole('button', { name: '실시간 검사 시작', exact: true }).click();

  await expect(
    page.getByRole('heading', { level: 1, name: '실시간으로 검사하는 중입니다' }),
  ).toBeVisible();
  const panel = page.locator('.watch-panel');
  await expect(panel).toContainText('결과 복사 검사 보관');
  await expect(panel).toContainText('들어오는 방식 완료 표시');
  // 판정한 사진이 늘어난다
  const processed = panel.locator('.run-counts > div').first().locator('b');
  await expect.poll(async () => Number(await processed.textContent())).toBeGreaterThan(3);

  await panel.getByRole('button', { name: '일시 정지' }).click();
  await expect(
    page.getByRole('heading', { level: 1, name: '실시간 검사를 일시 정지했습니다' }),
  ).toBeVisible();
  await expect(panel).toContainText('새 사진을 판정하지 않습니다');
  const held = Number(await processed.textContent());
  await page.waitForTimeout(800);
  expect(Number(await processed.textContent())).toBe(held);
  await expect(panel).toContainText('대기 중인 파일');

  await panel.getByRole('button', { name: '다시 시작' }).click();
  await expect.poll(async () => Number(await processed.textContent())).toBeGreaterThan(held);

  // 같은 확인 흐름: 재검이 쌓이면 확인 시작이 열린다
  await expect(page.getByRole('button', { name: '확인 시작' })).toBeVisible();

  await panel.getByRole('button', { name: '감시 중지' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '중지', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1, name: /^검사를 중지했/ })).toBeVisible({
    timeout: 10_000,
  });
});

test('라인 연동: 발급하면 키를 한 번만 보이고, 그 뒤에 호출 예를 보이며, 회수한다', async ({
  page,
}) => {
  await page.goto('/admin/line-keys?fake=fast');
  await expect(page.getByRole('heading', { level: 1, name: '라인 연동' })).toBeVisible();
  // 호출 예는 키를 발급한 뒤에만, Python 하나로, 응답 기한은 한 값으로 보인다
  await expect(page.getByText(/requests\.post/)).toHaveCount(0);
  await expect(page.getByText('호출 예는 키를 발급한 뒤에 표시합니다.')).toBeVisible();
  await page.getByRole('button', { name: '키 발급' }).click();
  const example = page.getByLabel('라인 PC 호출 예 (Python)');
  await expect(example).toContainText('requests.post');
  await expect(example).toContainText('TIMEOUT = 5');
  await expect(example).not.toContainText('<모델 번호>');
  await expect(page.getByText(/curl/)).toHaveCount(0);
  await expect(example).not.toContainText('timeout=10');
  const shown = page.getByRole('alert').filter({ hasText: '지금 한 번만 볼 수 있습니다' });
  await expect(shown).toBeVisible();
  const key = await shown.getByLabel('키', { exact: true }).inputValue();
  expect(key.length).toBeGreaterThan(20);
  await shown.getByRole('button', { name: '복사했습니다. 닫기' }).click();
  await expect(page.getByText(key)).toHaveCount(0);
  const issued = page.getByRole('table').first();
  await expect(issued).toContainText('사용 가능');
  // 서버의 키 목록: 발급자·마지막 사용(없음)·사용 횟수
  await expect(issued).toContainText('사용한 적 없음');
  await expect(issued).toContainText('0회');
  await issued.getByRole('button', { name: '회수' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '회수', exact: true }).click();
  await expect(issued).toContainText('회수함');
  await expect(page.getByRole('button', { name: '회수', exact: true })).toHaveCount(1);
  await expect(issued.getByRole('button', { name: '회수' })).toBeDisabled();
});

test('결정 기록: yyyy-mm-dd 기간, 이유는 한국어, 쪽 이동과 내려받기', async ({ page }) => {
  await page.goto('/admin/decisions?fake=fast');
  await expect(page.getByRole('heading', { level: 1, name: '결정 기록' })).toBeVisible();
  await expect(page.getByRole('heading', { name: '조회 기간' })).toBeVisible();
  const table = page.getByRole('table').first();
  await expect(table.locator('tbody tr')).toHaveCount(50);
  await page.getByRole('button', { name: '다음', exact: true }).click();
  await expect(page.getByText('2쪽')).toBeVisible();
  await page.getByRole('button', { name: '이전', exact: true }).click();
  // 이유 코드는 검사 화면과 같은 한국어 문장이고, 시각은 yyyy-mm-dd HH:MM이다
  await expect(table).not.toContainText('low_confidence');
  await expect(table.locator('td').filter({ hasText: /^(OK|NG)$/ })).toHaveCount(0);
  await expect(table.locator('tbody tr').first().locator('td').first()).toHaveText(
    /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/,
  );
  // 기간: yyyy-mm-dd만 받는다
  await expect(page.getByLabel('시작일')).toHaveAttribute('placeholder', 'yyyy-mm-dd');
  await page.getByLabel('시작일').fill('12/01/2026');
  await expect(
    page.getByText('날짜를 yyyy-mm-dd 형식으로 입력하십시오 (예: 2026-12-02).'),
  ).toBeVisible();
  await page.getByLabel('시작일').fill('2026-12-01');
  await page.getByLabel('종료일').fill('2026-12-01');
  await page.getByRole('button', { name: '조회', exact: true }).click();
  // 브라우저 시간대에 따라 건수가 다르므로 범위가 바뀌어 한 쪽 안에 들어오는지만 본다
  await expect(page.getByText(/이 쪽 \d+건/)).toBeVisible();
  const csv = page.waitForEvent('download');
  await page.getByRole('button', { name: 'CSV로 내려받기' }).click();
  expect((await csv).suggestedFilename()).toBe('decisions.csv');
  const jsonl = page.waitForEvent('download');
  await page.getByRole('button', { name: 'JSON 줄로 내려받기' }).click();
  expect((await jsonl).suggestedFilename()).toBe('decisions.jsonl');
  // 통보 설정은 결정 기록 표 아래가 아니라 라인 연동에 있다
  await expect(page.getByLabel('수신 주소')).toHaveCount(0);
});

test('라인 연동: 통보 주소는 API 키 다음에 있다', async ({ page }) => {
  await page.goto('/admin/line-keys?fake=fast');
  // 통보 주소: http는 거절, https는 암호를 한 번만 보인다
  await page.getByLabel('수신 주소').fill('http://mes.example/quality');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByRole('alert').filter({ hasText: 'HTTPS 주소여야 하고' })).toBeVisible();
  // 거절 이유는 서로 다르다: 서버 자신은 허용 목록으로도 못 쓰고, 사내망 주소는 관리자의 허용 목록이 필요하다
  await page.getByLabel('수신 주소').fill('https://127.0.0.1:28445/acceptance');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  const loopback = page.getByRole('alert').filter({ hasText: '127.0.0.1:28445/acceptance' });
  await expect(loopback).toContainText('허용 목록에 등록해도 쓸 수 없으므로');
  await expect(loopback).not.toContainText('사용자 이름이나 암호');
  await page.getByLabel('수신 주소').fill('https://10.24.8.19/quality');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByRole('alert').filter({ hasText: '10.24.8.19' })).toContainText(
    '통보 허용 목록에 등록하고',
  );
  await page.getByLabel('수신 주소').fill('https://mes.example/quality');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(
    page.getByRole('alert').filter({ hasText: '지금 한 번만 볼 수 있습니다' }),
  ).toBeVisible();
  // 서버가 주는 현재 설정과 전달 상태를 읽는다
  await expect(page.getByRole('heading', { name: '전달 상태' })).toBeVisible();
  await expect(page.getByText('https://mes.example/quality', { exact: true })).toBeVisible();
  await expect(page.getByText('아직 전달을 시도한 기록이 없습니다.')).toBeVisible();
  await page.getByRole('button', { name: '시험 전송' }).click();
  await expect(page.getByText('시험 전송을 접수했습니다.')).toBeVisible();
  await expect(page.getByText('성공 (HTTP 204)')).toBeVisible({ timeout: 10_000 });
  await page.getByRole('button', { name: '통보 끄기' }).click();
  await expect(page.getByText('꺼짐', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '시험 전송' })).toBeDisabled();
});
