import { expect, test, type Locator } from '@playwright/test';
import { dialogHelp } from './dialog-help';

// 실시간 검사(폴더 감시), 라인 키, 결정 기록과 통보. 가짜 어댑터 위에서 돈다.

test('실시간 검사: 들어오는 방식을 쉬운 말로 고르고 시작해 일시 정지·재개·중지한다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await page.getByRole('button', { name: '실시간 검사 시작하기' }).click();
  await expect(page.getByRole('heading', { level: 1, name: '실시간 검사' })).toBeVisible();
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  // 골라야 하는 것은 폴더뿐이다. 나머지는 고급 설정에 있고, 세 가지 방식이 모두 문장으로 설명된다
  await page.locator('summary', { hasText: '고급 설정' }).click();
  await expect(page.getByText(/크기와 수정 시각이 정해진 시간 동안 바뀌지 않고/)).toBeVisible();
  await page.getByRole('radio', { name: /이름 바꾸기/ }).check();
  await expect(page.getByRole('textbox', { name: '임시 이름 패턴' })).toBeVisible();
  await page.getByRole('textbox', { name: '임시 이름 패턴' }).fill('');
  await expect(page.getByRole('alert')).toContainText('임시 이름 패턴을 입력하십시오.');
  await expect(page.getByRole('alert')).not.toContainText('범위 안의 숫자');
  await expect(page.getByRole('button', { name: '실시간 검사 시작', exact: true })).toBeDisabled();
  await page.getByRole('radio', { name: /완료 표시/ }).check();
  await expect(page.getByRole('button', { name: '실시간 검사 시작', exact: true })).toBeEnabled();
  await expect(page.getByText(/\.batch\.ready/)).toBeVisible();
  await expect(page.getByRole('textbox', { name: '임시 이름 패턴' })).toHaveCount(0);
  // 범위를 벗어난 숫자는 시작을 막는다
  await page.getByLabel('안정화 대기 시간(초)').fill('0');
  await expect(page.getByRole('button', { name: '실시간 검사 시작', exact: true })).toBeDisabled();
  await page.getByLabel('안정화 대기 시간(초)').fill('2');
  await page.getByLabel('판정한 사진을 복사할 폴더').selectOption('검사 보관');
  await expect(
    page.getByText(
      /확정하면 사본도 그 판정의 폴더로 옮기고, 합격이 취소되면 재검 폴더로 되돌립니다/,
    ),
  ).toBeVisible();
  await page.getByRole('button', { name: '실시간 검사 시작', exact: true }).click();

  await expect(
    page.getByRole('heading', { level: 1, name: '실시간으로 검사하는 중입니다' }),
  ).toBeVisible();
  const panel = page.locator('.watch-panel');
  // 판정별 복사 폴더는 입력 폴더처럼 보이지 않게 등록 이름 뒤에 쓰임을 붙인다 (관리자가 표시 이름을 정하지 않은 경우)
  await expect(panel).toContainText('결과 복사 검사 보관 · 판정별 복사 폴더');
  await expect(panel).toContainText('들어오는 방식 완료 표시');
  // 판정한 사진이 늘어난다
  await expect(panel.getByText('처리한 사진 (재검 포함)')).toBeVisible();
  const processed = panel.locator('.watch-counts > div').first().locator('b');
  await expect.poll(async () => Number(await processed.textContent())).toBeGreaterThan(3);
  // 숫자 칸은 판정 한 줄뿐이고, 0장인 칸에는 판정색 테두리가 없다
  const tiles = page.locator('.run-counts > div');
  const drawn = await tiles.evaluateAll((all) =>
    all.map((tile) => ({
      top: Math.round(tile.getBoundingClientRect().top),
      zero: tile.querySelector('b')?.textContent === '0',
      edge: getComputedStyle(tile).borderLeftColor,
    })),
  );
  expect(new Set(drawn.map((tile) => tile.top)).size).toBe(1);
  const plain = await page.evaluate(() => {
    const tile = document.createElement('div');
    tile.className = 'n';
    document.querySelector('.run-counts')!.append(tile);
    const edge = getComputedStyle(tile).borderLeftColor;
    tile.remove();
    return edge;
  });
  expect(drawn.filter((tile) => tile.zero && tile.edge !== plain)).toEqual([]);
  await expect(panel.locator('.run-counts')).toHaveCount(0);

  await panel.getByRole('button', { name: '일시 정지' }).click();
  await expect(
    page.getByRole('heading', { level: 1, name: '실시간 검사를 일시 정지했습니다' }),
  ).toBeVisible();
  await expect(panel).toContainText('새 사진을 판정하지 않습니다');
  await expect(panel).toContainText('일시 정지 중에 들어온 파일은 다시 시작하면 확인합니다.');
  await expect(panel).toContainText('완료 표시를 기다리는 파일 수를 확인하지 못했습니다.');
  await expect(
    panel
      .getByText(/완료 표시 대기 .*마지막 확인 기준/)
      .locator('..')
      .locator('b'),
  ).toHaveText('—');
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
  await expect(page.getByText('감시 중지를 요청했습니다.')).toBeVisible();
  await expect(page.getByRole('heading', { level: 1, name: /^검사를 중지했/ })).toBeVisible({
    timeout: 10_000,
  });
  // 실시간 검사는 접수한 사진을 모두 판정한 채 멈춘다: 처리하지 못한 사진 대신, 멈출 때 폴더에 와 있어
  // 판정하지 않은 파일(가짜 서버는 1개)을 말한다. 그 파일은 판정이 없으므로 다시 검사하라고 한다.
  await expect(
    page.getByText(/폴더에 들어왔지만 판정하지 않은 파일 1개는 판정 결과가 없으므로/),
  ).toBeVisible();
  await expect(page.getByText(/처리하지 못한/)).toHaveCount(0);
});

test('라인 연동: 발급하면 키를 한 번만 보이고, 그 뒤에 호출 예를 보이며, 회수한다', async ({
  page,
}) => {
  await page.goto('/admin/line-keys?fake=fast,opened');
  await expect(page.getByRole('heading', { level: 1, name: '라인 연동' })).toBeVisible();
  // 호출 예는 키를 발급한 뒤에만, Python 하나로, 응답 기한은 한 값으로 보인다
  await expect(page.getByText(/requests\.post/)).toHaveCount(0);
  await expect(page.getByText('호출 예는 키를 발급한 뒤에 표시합니다.')).toBeVisible();
  // 이름이 비어 있으면 발급 단추가 왜 꺼져 있는지 말하고, 이름을 넣으면 그 말이 사라진다
  const issue = page.getByRole('button', { name: '키 발급' });
  const needed = page.getByText('장비나 공정을 알아볼 이름을 입력하면 발급할 수 있습니다.');
  await expect(issue).toBeDisabled();
  await expect(needed).toBeVisible();
  // 항목 이름은 입력 칸 옆에서 한 줄로 읽힌다
  const lines = await page
    .locator('label.field-inline', { hasText: '라인 키 이름' })
    .evaluate((el) => {
      const range = document.createRange();
      range.selectNodeContents(el.firstChild!);
      return range.getClientRects().length;
    });
  expect(lines).toBe(1);
  await page.getByLabel('라인 키 이름', { exact: true }).fill('입고 라인');
  await expect(needed).toHaveCount(0);
  await issue.click();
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
  await page.getByRole('link', { name: '통보(메일)', exact: true }).click();
  await expect(page.locator('#alert-mail-title')).toBeFocused();
  await issued.getByRole('button', { name: '회수' }).click();
  await dialogHelp(page, '회수하지 않음', '4-라인-키와-장비-연결');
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
  const scroller = table.locator('..');
  expect(await scroller.evaluate((node) => node.scrollWidth <= node.clientWidth)).toBe(true);
  await expect(page.locator('.decision-position')).toContainText('최신 기록부터');
  // R605: 관리 화면의 좁은 표에서도 시각, 출처, 판정은 온전히 보인다
  const usual = page.viewportSize()!;
  await page.setViewportSize({ width: 1366, height: 768 });
  for (const column of [1, 4, 5])
    expect(
      await table
        .locator(`tr > :nth-child(${column})`)
        .evaluateAll((cells) =>
          cells.filter((c) => c.scrollWidth > c.clientWidth).map((c) => c.textContent),
        ),
    ).toEqual([]);
  await page.setViewportSize(usual);
  await expect(
    table.locator('tbody tr').first().getByRole('button', {
      name: 'CAM_00230.jpg · 결정 번호 d00229 · 상세 보기',
    }),
  ).toBeVisible();
  await page.getByRole('button', { name: '오래된 순으로 보기' }).click();
  await expect(page.locator('.decision-position')).toContainText('오래된 기록부터');
  // 합격으로 답한 뒤 검사 영역이 바뀐 기록: 지금의 판정은 재검이고, 당시 판정과 이유를 한 번씩 적는다 (표와 상세)
  const stopped = table.locator('tbody tr').filter({ hasText: 'CAM_00003.jpg' });
  await expect(stopped.getByRole('cell', { name: '재검', exact: true })).toBeVisible();
  await expect(stopped.getByRole('cell', { name: '합격', exact: true })).toHaveCount(0);
  const why = '검사 영역이 바뀐 뒤 운영 모델을 다시 평가하지 않아 자동 합격을 보류했습니다.';
  const once = async (place: Locator) => {
    for (const said of ['당시 판정: 합격', why])
      expect((await place.innerText()).split(said)).toHaveLength(2);
  };
  await expect(stopped).toContainText(why);
  await once(stopped);
  await stopped.getByRole('button', { name: /상세 보기|이력 보기/ }).click();
  await expect(page.getByRole('dialog')).toContainText(why);
  await expect(page.getByRole('dialog')).toContainText('현재 결과 · 재검');
  await once(page.getByRole('dialog'));
  await page.keyboard.press('Escape');
  const details = table.getByRole('button', {
    name: 'CAM_00002.jpg · 결정 번호 d00001 · 상세 보기',
  });
  await details.click();
  const result = page.getByRole('dialog', { name: '판정 상세' });
  await expect(result).toContainText('결정 번호 · d00001');
  await expect(result).toContainText('이 검사에 사람이 남긴 판정 이력이 없습니다.');
  await expect(result.getByRole('listitem')).toHaveCount(0);
  await result.getByText('사진 해시 (SHA-256)').click();
  await expect(result.locator('details p')).toHaveText(/^[a-f0-9]{64}$/);
  await page.keyboard.press('Escape');
  await expect(details).toBeFocused();
  const history = table.getByRole('button', { name: /이력 보기/ }).first();
  await history.click();
  const dialog = page.getByRole('dialog', { name: '판정 이력' });
  await expect(dialog.getByRole('listitem').first()).toContainText(/(불)?합격 확정/);
  // 누가, 언제(초까지) 바꾸었는지를 한 줄로 적는다
  await expect(dialog.getByRole('listitem').first()).toContainText(
    /민수 · \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}/,
  );
  await page.keyboard.press('Escape');
  await expect(history).toBeFocused();
  await page.getByRole('button', { name: '다음', exact: true }).click();
  await expect(page.getByText('2쪽')).toBeVisible();
  await expect(page.getByText('2쪽')).toBeFocused();
  await expect(table.locator('tbody tr').first()).toBeInViewport();
  await page.getByRole('button', { name: '이전', exact: true }).click();
  await expect(page.getByText('1쪽')).toBeFocused();
  await expect(table.locator('tbody tr').first()).toBeInViewport();
  // 이유 코드는 검사 화면과 같은 한국어 문장이고, 시각은 yyyy-mm-dd HH:MM이다
  await expect(table).not.toContainText('low_confidence');
  await expect(table.locator('td').filter({ hasText: /^(OK|NG)$/ })).toHaveCount(0);
  await expect(table.locator('tbody tr').first().locator('td').first()).toHaveText(
    /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/,
  );
  // 무엇을 세는지와 날짜 쓰는 법은 찾기 칸 아래에 접혀 있다
  await page.locator('details.decision-help > summary').click();
  await expect(page.getByText(/삭제한 검사의 결정 기록도 포함합니다/)).toBeVisible();
  await page.getByLabel('시작일').fill('2099-01-01');
  await page.getByRole('button', { name: '조회', exact: true }).click();
  await expect(
    page.getByText(/현장 시간대 .* 기준으로 오늘은 \d{4}-\d{2}-\d{2}입니다/),
  ).toBeVisible();
  // 기간: yyyy-mm-dd만 받는다
  const queryBox = await page.getByRole('searchbox', { name: '검색어' }).boundingBox();
  const whereBox = await page.getByRole('combobox', { name: '찾을 곳' }).boundingBox();
  expect(queryBox?.y).toBeCloseTo(whereBox?.y as number, 0);
  expect(queryBox?.height).toBeCloseTo(whereBox?.height as number, 0);
  await expect(page.getByLabel('시작일')).toHaveAttribute('placeholder', 'yyyy-mm-dd');
  await page.getByLabel('시작일').fill('12/01/2026');
  await expect(
    page.getByText('날짜를 yyyy-mm-dd 형식으로 입력하십시오 (예: 2026-12-02).'),
  ).toBeVisible();
  await expect(page.getByRole('button', { name: 'CSV로 내려받기' })).toBeDisabled();
  await expect(page.getByText(/이 쪽 \d+건/)).toHaveCount(0);
  await page.getByLabel('시작일').fill('2026-12-02');
  await page.getByLabel('종료일').fill('2026-12-01');
  await expect(page.getByText('시작일이 종료일보다 늦습니다.')).toBeVisible();
  await expect(page.getByRole('button', { name: '조회', exact: true })).toBeDisabled();
  await page.getByLabel('시작일').fill('2026-12-01');
  await page.getByLabel('종료일').fill('2026-12-01');
  await page.getByRole('button', { name: '조회', exact: true }).click();
  // 브라우저 시간대에 따라 건수가 다르므로 범위가 바뀌어 한 쪽 안에 들어오는지만 본다
  await expect(page.getByText(/이 쪽 \d+건/)).toBeVisible();
  const csv = page.waitForEvent('download');
  await page.getByRole('button', { name: 'CSV로 내려받기' }).click();
  const saved = (await csv).suggestedFilename();
  expect(saved).toMatch(/_결정 기록 2026-12-01_\d{4}-\d{2}-\d{2}_\d{4}\.csv$/);
  // 주소로 바로 연 화면에서도 목록에서 고른 프로젝트의 이름을 적는다
  const project = page.getByRole('combobox', { name: '프로젝트' }).locator('option:checked');
  expect(saved.split('_')[0]).toBe(await project.innerText());
  const jsonl = page.waitForEvent('download');
  await page.getByRole('button', { name: 'JSON 줄로 내려받기' }).click();
  expect((await jsonl).suggestedFilename()).toMatch(
    /_결정 기록 2026-12-01_\d{4}-\d{2}-\d{2}_\d{4}\.jsonl$/,
  );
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
  // 서버가 주는 현재 설정과 전송 상태를 읽는다
  await expect(page.getByRole('heading', { name: '전송 상태', exact: true })).toBeVisible();
  await expect(page.getByText('https://mes.example/quality', { exact: true })).toBeVisible();
  await expect(page.getByText('아직 전송을 시도한 기록이 없습니다.')).toBeVisible();
  await page.getByRole('button', { name: '시험 전송' }).click();
  await expect(page.getByText('시험 전송을 접수했습니다.')).toBeVisible();
  await expect(page.getByText('성공 (HTTP 204)')).toBeVisible({ timeout: 10_000 });
  await page.getByRole('button', { name: '통보 끄기', exact: true }).click();
  const offDialog = page.getByRole('alertdialog');
  await expect(offDialog).toContainText('전송 대기');
  await expect(offDialog.getByRole('button', { name: '유지', exact: true })).toBeFocused();
  await dialogHelp(page, '유지', '통보웹훅');
  await offDialog.getByRole('button', { name: '통보 끄기', exact: true }).click();
  // 같은 화면의 메일 통보 카드에도 '꺼짐'이 있으므로 통보 카드의 상태만 본다
  await expect(
    page
      .locator('[aria-labelledby="webhook-title"]')
      .getByRole('definition')
      .filter({ hasText: /^꺼짐$/ }),
  ).toBeVisible();
  await expect(page.getByRole('button', { name: '시험 전송' })).toBeDisabled();
});

test('복원한 프로젝트는 수신 주소를 다시 등록할 때까지 알리고, 통보를 끝낼 수 있다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate?fake=fast&record=receiver-reentry');
  const notice = page.locator('.warn').filter({ hasText: '판정 통보 수신 주소 재등록 필요' });
  await expect(notice).toContainText(
    '판정 통보 수신 주소가 복원되지 않았습니다. 주소와 서명 암호를 다시 등록해 주십시오.',
  );
  await expect(notice).toContainText('보관 중 4건');
  await expect(notice.getByRole('link', { name: '통보 주소 등록' })).toHaveAttribute(
    'href',
    '/admin/line-keys?project=recent-screw#webhook-title',
  );
  await page.goto('/admin/line-keys?fake=fast&project=recent-screw&record=receiver-reentry');
  const card = page.locator('[aria-labelledby="webhook-title"]');
  await expect(card).toContainText('통보 4건을 보관하고 있으며');
  await expect(
    card.getByRole('definition').filter({ hasText: '수신 주소 재등록 필요' }),
  ).toBeVisible();
  // 주소를 저장하면 보관한 통보가 그 주소로 간다고 먼저 확인한다
  await card.getByLabel('수신 주소').fill('https://mes.example/quality');
  await card.getByRole('button', { name: '저장', exact: true }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('보관한 통보 4건을 접수한 순서대로 보냅니다');
  await dialog.getByRole('button', { name: '유지', exact: true }).click();
  // 더 이상 통보하지 않는다고 기록한다
  await card.getByRole('button', { name: '통보 끝내기' }).click();
  await expect(dialog).toContainText('더 이상 통보를 보내지 않습니다');
  await dialog.getByRole('button', { name: '통보 끝내기', exact: true }).click();
  await expect(card.getByRole('definition').filter({ hasText: /^꺼짐$/ })).toBeVisible();
  await expect(card).not.toContainText('수신 주소 재등록 필요');
  // 복원하지 않은 프로젝트는 아무 말도 하지 않는다
  await page.goto('/p/recent-screw/operate?fake=fast');
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await expect(page.getByText('판정 통보 수신 주소 재등록 필요')).toHaveCount(0);
});

test('라인 연동: 카드마다 설명서 링크가 있고, F1은 초점이 있는 카드의 절을 연다', async ({
  page,
  context,
}) => {
  await page.goto('/admin/line-keys?fake=fast');
  const links = page.getByRole('link', { name: /^설명서의 '.+' 절을 새 탭에서 엽니다/ });
  await expect(links).toHaveCount(3);
  await expect(page.getByRole('link', { name: /'통보\(웹훅\)' 절/ })).toHaveAttribute(
    'href',
    /\/help\/administrator#/,
  );
  // 통보 카드의 입력 칸에 초점을 두고 F1: 통보(웹훅) 절이 열린다. 저장된 주소를 읽기 전의 칸은 초점을 받지 않는다.
  await expect(page.getByLabel('수신 주소')).toBeEnabled();
  await page.getByLabel('수신 주소').focus();
  const opened = context.waitForEvent('page');
  await page.keyboard.press('F1');
  const manual = await opened;
  await expect(manual.getByRole('heading', { level: 3, name: '통보(웹훅)' })).toBeInViewport();
  await manual.close();
  // 메일 카드 안의 칸이면 메일 통보 절
  await page.locator('[data-help] input, [data-help] textarea').last().focus();
  const mail = context.waitForEvent('page');
  await page.keyboard.press('F1');
  const mailManual = await mail;
  await expect(mailManual).toHaveURL(new RegExp(encodeURIComponent('통보메일')));
  await mailManual.close();
});
