import { expect, test } from '@playwright/test';
import { assistantLocal as L } from '../src/messages.assistantLocal';

/**
 * 가짜 어댑터의 도우미로 공급자 선택 화면과 패널 표시를 걷는다 (서버 없음).
 * `?assistant-provider=local`은 사내 설치 모델로 설정된 서버, `local-tools=no`는 도구 호출이 없는 모델을 흉내 낸다.
 */
test.use({ viewport: { width: 1366, height: 768 } });

test('도우미가 첨부한 사진 두 장을 판정 예시로 조용히 넘기지 않는다', async ({ page }) => {
  await page.goto('/p/recent-screw/result?fake=fast&assistant=idle');
  const toggle = page.locator('.assistant-toggle');
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
  const dock = page.locator('[data-assistant-panel]');
  const request = dock.getByLabel('도우미에게 요청');
  const send = dock.getByRole('button', { name: '보내기', exact: true });
  await dock.getByRole('button', { name: '사진 첨부', exact: true }).click();
  await dock.getByRole('button', { name: '학습용 사진' }).click();
  const chooser = page.waitForEvent('filechooser');
  await dock.getByRole('button', { name: '사진 선택' }).click();
  await (
    await chooser
  ).setFiles(
    ['앞.png', '뒤.png'].map((name, i) => ({
      name,
      mimeType: 'image/png',
      buffer: Buffer.alloc(1024 + i),
    })),
  );
  await expect(dock).toContainText('사진 2장');
  const files = dock.locator('.cmp-files');
  await files.getByText('파일 목록').click();
  await expect(files.getByText('뒤.png')).toBeInViewport({ ratio: 1 });
  await files.getByText('파일 목록').click();
  const example = dock
    .locator('.ap-chip')
    .filter({ hasText: /사진 한 장/ })
    .first();
  if (!(await example.isVisible())) await dock.locator('.cmp-starters summary').click();
  await example.click();
  await expect(dock.getByRole('button', { name: '판정할 사진 한 장' })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await expect(send).toBeDisabled();
  await expect(dock).toContainText('판정할 사진을 한 장만 선택하십시오.');
  await request.press('Enter');
  await expect(request).toHaveValue('이 사진 한 장을 판정해 주십시오.');
  await expect(dock.getByRole('button', { name: '도우미 멈추기' })).toHaveCount(0);
  await dock.getByRole('button', { name: '학습용 사진' }).click();
  await expect(dock).toContainText('사진 2장');
  await expect(send).toBeEnabled();
  await dock.getByRole('button', { name: '판정할 사진 한 장' }).click();
  await expect(send).toBeDisabled();
  await dock.getByRole('button', { name: '첫 사진만 남기기' }).click();
  await expect(dock).toContainText('사진 1장');
  await expect(dock).toContainText('앞.png');
  await expect(dock).not.toContainText('뒤.png');
  await expect(send).toBeEnabled();
});

test('도우미의 사진 선택·안내·오류가 입력 칸과 보내기 단추를 가리지 않는다', async ({ page }) => {
  await page.goto('/p/recent-screw/data?fake=fast&assistant=idle');
  const toggle = page.locator('.assistant-toggle');
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
  const dock = page.locator('[data-assistant-panel]');
  const input = dock.getByLabel('도우미에게 요청');
  const send = dock.getByRole('button', { name: '보내기', exact: true });
  await input.fill('보내기 전에 확인할 문장입니다.');
  await dock.getByRole('button', { name: '사진 첨부', exact: true }).click();
  const pick = async (name: string) => {
    const chooser = page.waitForEvent('filechooser');
    await dock.getByRole('button', { name: '사진 선택' }).click();
    await (await chooser).setFiles({ name, mimeType: 'image/png', buffer: Buffer.alloc(127) });
  };
  const readable = async () => {
    for (const field of [input, send]) {
      await expect(field).toBeInViewport({ ratio: 1 });
      expect(
        await field.evaluate((el) => {
          const rect = el.getBoundingClientRect();
          return [0.15, 0.5, 0.85].every((part) =>
            el.contains(
              document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height * part),
            ),
          );
        }),
      ).toBe(true);
    }
  };
  await pick('시험.png');
  await expect(dock).toContainText('사진 1장');
  await readable();
  await dock.getByLabel(/단계가 끝날 때마다/).check();
  await readable();
  await pick('시험.csv');
  await expect(send).toBeDisabled();
  await expect(dock).toContainText('사진 파일이 없습니다.');
  await readable();
  await dock.getByRole('button', { name: '첨부 지우기' }).click();
  await expect(send).toBeEnabled();
  await expect(input).toHaveValue('보내기 전에 확인할 문장입니다.');
  await readable();
});

test('검출과 운영에서 해당 화면의 도우미 예시만 보여 준다', async ({ page }) => {
  for (const [path, word] of [
    ['recent-bracket/data', '박스'],
    ['recent-screw/operate/trends', '운영 모델'],
  ] as const) {
    await page.goto('/p/' + path + '?fake=fast&assistant=idle');
    const toggle = page.locator('.assistant-toggle');
    if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
    const dock = page.locator('[data-assistant-panel]');
    const example = dock.locator('.ap-chip').filter({ hasText: word }).first();
    await expect(example).toBeVisible();
    await expect(dock).not.toContainText('양품 이름표');
    await expect(dock.getByLabel('도우미에게 요청')).toHaveAttribute(
      'placeholder',
      new RegExp(word),
    );
    await example.click();
    await expect(dock.getByLabel('도우미에게 요청')).toHaveValue(await example.innerText());
    await expect(dock.getByRole('button', { name: '보내기', exact: true })).toBeEnabled();
    await expect(dock.getByRole('button', { name: '도우미 멈추기' })).toHaveCount(0);
  }
});

test('도우미 입력 중 F1은 뒤쪽 화면이 아니라 요청과 승인 절을 연다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/trends?fake=fast&assistant=idle');
  const toggle = page.locator('.assistant-toggle');
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
  await page.getByLabel('도우미에게 요청').focus();
  const opened = page.context().waitForEvent('page');
  await page.keyboard.press('F1');
  const manual = await opened;
  await expect(manual.getByRole('heading', { name: '도우미', level: 3 })).toBeFocused();
});

test('보기 전용 계정에는 변경 작업 대신 조회 예시를 보인다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/trends?fake=fast&assistant=idle&role=viewer');
  const toggle = page.locator('.assistant-toggle');
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
  await expect(page.getByLabel('도우미에게 요청')).toHaveAttribute(
    'placeholder',
    L.readPlaceholder,
  );
});

test('외부 공급자에서 사내 설치 모델로 바꾸고 연결 시험 결과를 본다', async ({ page }) => {
  await page.goto('/admin/assistant?fake=fast&assistant=idle');
  await expect(page.getByRole('heading', { name: '도우미 설정', level: 1 })).toBeVisible();
  await expect(page.getByRole('radio', { name: /^외부 공급자/ })).toBeChecked();
  await expect(page.getByLabel('새 API 키')).toBeVisible();
  await expect(page.getByLabel('주소', { exact: true })).toHaveCount(0);

  await page.getByRole('radio', { name: /^사내 설치 모델/ }).check();
  await expect(page.getByLabel('새 API 키')).toHaveCount(0);
  const save = page.getByRole('button', { name: '설정 저장' });
  await expect(save).toBeDisabled();
  await expect(page.getByText(L.required)).toBeVisible();

  await page.getByLabel('주소', { exact: true }).fill('model-server:8000/v1');
  await page.getByLabel('모델 이름', { exact: true }).fill('qwen2.5-14b-instruct');
  await expect(page.locator('.as-local [role="alert"]')).toHaveText(L.urlInvalid);
  await expect(save).toBeDisabled();
  await page.getByLabel('주소', { exact: true }).fill('http://model-server:8000/v1');
  await expect(page.getByText(L.plainHttp)).toBeVisible();
  await page.getByLabel(/^사내 인증 기관 인증서/).fill('-----BEGIN CERTIFICATE-----');
  await expect(page.getByText(L.caHttp).first()).toBeVisible();
  await page.getByLabel(/^사내 인증 기관 인증서/).fill('');
  await page.getByLabel('키 (선택)').fill('site-key');
  await save.click();
  await expect(page.getByText('설정과 키를 저장했습니다.', { exact: false })).toBeVisible();
  await expect(page.getByText(L.statusLocal('qwen2.5-14b-instruct'))).toBeVisible();
  await expect(page.getByText(L.toolsUnknown)).toBeVisible();
  await expect(page.getByText(L.keySet)).toBeVisible();

  await page.getByRole('button', { name: '연결 시험', exact: true }).click();
  const result = page.locator('.as-result');
  await expect(result).toContainText(L.testOk('qwen2.5-14b-instruct', 'OK'));
  await expect(result).toContainText(L.toolsYes);
  await expect(page.locator('.as-status')).toContainText(L.toolsYes);

  const remove = page.getByRole('button', { name: L.keyRemove, exact: true });
  const dialog = page.getByRole('alertdialog', { name: L.keyRemoveTitle });
  const keep = dialog.getByRole('button', { name: L.keyKeep });
  await remove.click();
  await expect(keep).toBeFocused();
  await expect(dialog).toContainText(L.keyRemoveEffect);
  await keep.click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText(L.keySet)).toBeVisible();
  await expect(result).toContainText(L.toolsYes);
  await remove.click();
  await dialog.getByRole('button', { name: L.keyRemoveConfirm }).click();
  await expect(page.getByText(L.keyRemoved)).toBeVisible();
  await expect(page.getByText(L.keyNotSet)).toBeVisible();
  await expect(result).toBeEmpty();
  await page.getByRole('button', { name: '연결 시험', exact: true }).click();
  await expect(result).toContainText(L.toolsYes);
  await page.getByLabel('모델 이름', { exact: true }).fill('changed');
  await expect(result).toBeEmpty();
  await expect(page.getByRole('button', { name: '연결 시험', exact: true })).toBeDisabled();
});

test('패널은 사내 설치 모델과 자료가 사내에 머문다는 것을 보인다', async ({ page }) => {
  await page.goto('/?fake=fast&assistant=journey&assistant-provider=local');
  const toggle = page.locator('.assistant-toggle');
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
  const notice = page.getByRole('region', { name: L.providerLabel });
  await expect(notice).toContainText(L.panelLocal('qwen2.5-14b-instruct'));
  await expect(notice).toContainText(L.panelLocalNote);
  await expect(notice).not.toContainText(L.panelToolless);
});

test('도구 호출이 없는 모델이면 패널과 답변이 설명만 한다고 알린다', async ({ page }) => {
  await page.goto('/?fake=fast&assistant-provider=local&local-tools=no');
  const toggle = page.locator('.assistant-toggle');
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
  const panel = page.locator('[data-assistant-panel]');
  await expect(panel.getByRole('region', { name: L.providerLabel })).toContainText(L.panelToolless);
  await expect(panel.getByLabel('도우미에게 요청')).toHaveAttribute(
    'placeholder',
    L.explainPlaceholder,
  );
  await expect(panel.locator('.cmp-clip')).toBeDisabled();
  await expect(panel.getByRole('button', { name: '보내기', exact: true })).toBeInViewport({
    ratio: 1,
  });
  await panel.getByLabel('도우미에게 요청').fill('사진 3장을 삭제해 주십시오.');
  await panel.getByRole('button', { name: '보내기', exact: true }).click();
  const final = panel.locator('.tl-card.final');
  await expect(final).toContainText(L.finalToolless);
  await expect(panel.getByRole('button', { name: '보내기', exact: true })).toBeInViewport({
    ratio: 1,
  });
});

test('외부 공급자는 요약이 외부로 간다고 알리고, 사내 모델 실패는 원인을 말한다', async ({
  page,
}) => {
  await page.goto('/?fake=fast&assistant=local-error');
  const toggle = page.locator('.assistant-toggle');
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
  const panel = page.locator('[data-assistant-panel]');
  await expect(panel.getByRole('region', { name: L.providerLabel })).toContainText(
    L.panelExternalNote,
  );
  await panel.getByLabel('도우미에게 요청').fill('프로젝트 목록을 보여 주십시오.');
  await panel.getByRole('button', { name: '보내기', exact: true }).click();
  await expect(panel.locator('.tl-item.ending')).toContainText(
    L.errors.assistant_local_unreachable!,
  );
});

test('예시 프로젝트 요약은 결과와 같은 시험 장수와 재검 예상량을 보여 준다', async ({ page }) => {
  await page.goto('/p/recent-screw/result?fake=fast');
  const workload = page.locator('[data-figure="review"]');
  await expect(workload).toContainText(
    '시험 40장 중 사람이 확인할 사진 34장(재검 3 + 보류한 합격 후보 31)',
  );
  const toggle = page.locator('.assistant-toggle');
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
  const dock = page.locator('[data-assistant-panel]');
  await dock.getByLabel('도우미에게 요청').fill('현재 프로젝트를 요약해 주십시오.');
  await dock.getByRole('button', { name: '보내기', exact: true }).click();
  const summary = dock.locator('.tl-card.final');
  await expect(summary).toContainText('시험 불량 7장 중 1장 놓침 · 양품 33장 중 1장 과검출');
  await expect(summary).toContainText(
    '시험 사진 40장 중 사람이 확인할 사진 34장(재검 3 + 보류한 합격 후보 31)',
  );
});
