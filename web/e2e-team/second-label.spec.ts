import { expect, test } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import {
  DEFECT,
  BOX,
  plate,
  SIZES,
  plateProject,
  stored,
  claim,
  viewport,
  zoom,
  onScreen,
  defectPixels,
  zoomToDefect,
  drag,
  capture,
  plain,
  twoPeople,
  submitEmpty,
  todayRow,
} from './small-defect';
import { importPhotos, saveGoodLabel, send } from './two-people';

/**
 * 팀 서버에서 두 사람이 큰 사진의 작은 불량을 확인한다: 보지 않고 확정하는 일이 없고, 한 사람이라도 찾은 불량은
 * 남기거나 틀렸다고 답하기 전에는 사라지지 않는다. 사진은 시험이 만든 4,900×3,700 합성 PNG이고 불량은 12픽셀이다.
 * MV_SECONDLABEL_SHOTS에 폴더를 주면 화면을 남긴다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

test('브라우저를 50%로 줄인 화면: 사진의 100%를 원본 크기로 본 것으로 치지 않는다', async ({
  page,
  browser,
}) => {
  const errors: string[] = [];
  const { context, second, userId } = await twoPeople(page, browser, SIZES[0], errors);
  try {
    // 브라우저의 축소는 devicePixelRatio로 드러난다
    await second.addInitScript(() =>
      Object.defineProperty(window, 'devicePixelRatio', { get: () => 0.5 }),
    );
    const plate = await plateProject(page, userId, 'detection', [BOX], 100);
    await claim(second, plate.name, /^두 사람 확인/);
    const submit = second.getByRole('button', { name: '내 표시 제출' });
    await expect(submit).toBeEnabled();
    await zoomToDefect(second, 1);
    expect(await zoom(second)).toBeLessThan(2);
    await expect(second.locator('.zs-detail.ready')).toHaveCount(1, { timeout: 60_000 });
    const percent = Math.floor((await zoom(second)) * 50 + 1e-6) + '%';
    await submit.click();
    const notice = second.getByRole('alert').filter({ hasText: '줄여 보고 있습니다' });
    await expect(notice).toContainText(`사진을 ${percent}로 줄여 보고 있습니다.`);
    await expect(second.getByRole('alertdialog')).toHaveCount(0);
    await zoomToDefect(second, 2);
    await expect(notice).toHaveCount(0);
    await submit.click();
    await expect(second.getByRole('alertdialog')).toContainText('표시한 불량이 없습니다.');
    expect(errors).toEqual([]);
  } finally {
    await context.close();
  }
});

for (const size of SIZES) {
  const at = `${size.width}×${size.height}`;

  test(`두 번째 확인 ${at}: 줄여 본 사진은 두 번 눌러야 제출되고, 찾은 불량은 답하기 전에 사라지지 않는다`, async ({
    page,
    browser,
  }) => {
    test.setTimeout(600_000);
    const errors: string[] = [];
    const { context, second, username, userId } = await twoPeople(page, browser, size, errors);
    const bar = second.locator('.claim-bar');
    const agree = bar.getByRole('button', { name: '동의', exact: true });
    const reject = bar.getByRole('button', { name: '반려…', exact: true });
    try {
      await test.step('먼저 사람만 찾은 불량: 배율이 보이고, 줄여 본 채로는 제출되지 않는다', async () => {
        const plate = await plateProject(page, userId, 'detection', [BOX], 100);
        await claim(second, plate.name, /^두 사람 확인/);
        const submit = second.getByRole('button', { name: '내 표시 제출' });
        await expect(submit).toBeEnabled();
        await expect(second.locator('.lq-mark.first')).toHaveCount(0);
        const { scale } = await onScreen(second, 0, 0);
        expect(scale).toBeLessThan(1);
        const percent = Math.floor((await zoom(second)) * 100 + 1e-6) + '%';
        // 막대는 사진 단계의 변경이 합쳐지기 전에는 반올림한다. 합친 뒤에는 percent와 같다
        await expect(second.locator('.zs-zoom')).toHaveText(
          new RegExp(`^(${percent}|${Math.round((await zoom(second)) * 100)}%)$`),
        );
        await expect(second.locator('.zs-viewport')).toBeInViewport({ ratio: 1 });
        await expect(submit).toBeInViewport({ ratio: 1 });
        await capture(second, 'box-1-open');
        // 같은 프로젝트의 이름표 화면보다 작게 보이지 않는다
        const labelling = await context.newPage();
        await labelling.setViewportSize(size);
        await labelling.goto(`/p/${plate.id}/data`);
        await expect(viewport(labelling)).toHaveAttribute('data-zoom', /\d/);
        await expect(labelling.locator('.stage')).toHaveAttribute('aria-busy', 'false');
        const there = await zoom(labelling);
        console.log(`${at}: second check ${scale.toFixed(4)}, labelling page ${there.toFixed(4)}`);
        expect(scale).toBeGreaterThan(there - 0.02);
        await labelling.close();

        const sent: string[] = [];
        second.on('request', (r) => {
          if (r.method() === 'POST' && r.url().endsWith('/review/label-check')) sent.push(r.url());
        });
        // 두 번 누르기 한 번으로도 제출되지 않는다
        await submit.dblclick();
        const notice = second.getByRole('alert').filter({ hasText: '줄여 보고 있습니다' });
        await expect(notice).toContainText(
          `사진을 ${percent}로 줄여 보고 있습니다. 작은 불량은 보이지 않을 수 있습니다. 그대로 제출하려면 한 번 더 누르십시오.`,
        );
        await expect(second.getByRole('alertdialog')).toHaveCount(0);
        expect(sent).toEqual([]);
        await capture(second, 'box-2-reduced');
        await notice.getByRole('button', { name: '100%로 보기' }).click();
        await expect(viewport(second)).toHaveAttribute('data-zoom', '1.0000');
        await expect(second.locator('.zs-zoom')).toHaveText('100%');
        await expect(second.locator('.zs-detail.ready')).toHaveCount(1, { timeout: 60_000 });
        await expect(notice).toHaveCount(0);
        await submitEmpty(second);
        expect(sent).toHaveLength(1);

        // 어느 단추도 권하지 않고, 사진을 다시 보게 한다
        await expect(second.locator('.lq-result')).toContainText(
          '먼저 확인한 사람이 찾은 불량이 내 표시에 없습니다. 사진을 다시 보십시오.',
        );
        await plain(agree);
        await plain(reject);
        await expect(bar.locator('.btn.primary')).toHaveCount(0);
        // 비교 그림은 맞춤으로 열려 먼저 표시의 윤곽이 바로 보인다
        await expect(second.getByRole('button', { name: '맞춤', exact: true })).toHaveAttribute(
          'aria-pressed',
          'true',
        );
        await expect(second.locator('.lq-mark.first')).toHaveCount(1);
        await expect(second.locator('.lq-mark.first')).toBeInViewport();
        await capture(second, 'box-3-missed-by-me');
        await zoomToDefect(second, 4);
        await capture(second, 'box-3-missed-by-me-close');
        const covered = await defectPixels(second);
        await second.keyboard.press('o');
        await expect(second.locator('.lq-mark')).toHaveCount(0);
        expect((await defectPixels(second)).equals(covered)).toBe(true);
        await second.keyboard.press('o');
        await reject.click();
        await bar.getByRole('checkbox', { name: '위치·크기 부정확' }).check();
        await bar.getByRole('button', { name: '반려 확정' }).click();
        await expect(second.locator('.toast')).toHaveText(/^plate\.png: 이름표를 반려했습니다\./);
        await expect(second.locator('#main h1')).toHaveText('오늘');
      });

      await test.step('줄여 본 채로 두 번째로 누르면 제출된다', async () => {
        const plate = await plateProject(page, userId, 'detection', [], 100);
        await claim(second, plate.name, /^두 사람 확인/);
        const submit = second.getByRole('button', { name: '내 표시 제출' });
        await submit.click();
        await expect(second.getByRole('button', { name: '100%로 보기' })).toBeVisible();
        await second.waitForTimeout(1_100);
        await submit.click();
        await expect(second.getByRole('heading', { level: 1 })).toHaveText('종류별 일치 점수');
        // 두 사람이 같으면 동의를 권한다
        await expect(agree).toHaveClass(/primary/);
        await agree.click();
        await expect(second.locator('.toast')).toHaveText(
          'plate.png: 먼저 확인한 이름표에 동의했습니다.',
        );
        expect((await stored(page, plate)).boxes).toEqual([]);
      });

      for (const answer of ['add', 'wrong'] as const)
        await test.step(`나만 찾은 불량: ${answer === 'add' ? '이름표에 더한다' : '내 표시가 틀렸다고 답한다'}`, async () => {
          const plate = await plateProject(page, userId, 'detection', [], 100);
          await claim(second, plate.name, /^두 사람 확인/);
          await expect(second.getByRole('button', { name: '내 표시 제출' })).toBeEnabled();
          await zoomToDefect(second, 6);
          await expect(second.locator('.zs-detail.ready')).toHaveCount(1, { timeout: 60_000 });
          await drag(second, [DEFECT.x, DEFECT.y], [DEFECT.x + DEFECT.w, DEFECT.y + DEFECT.h]);
          await expect(second.getByText('내 표시 1개')).toBeVisible();
          if (answer === 'add') await capture(second, 'box-4-drawn');
          await second.getByRole('button', { name: '내 표시 제출' }).click();
          await second.getByRole('alertdialog').getByRole('button', { name: '제출' }).click();
          await expect(second.locator('.lq-result')).toContainText('놓친 불량일 수 있습니다');
          await plain(agree);
          await plain(reject);
          await agree.click();
          await expect(bar).toContainText('의견을 적으십시오.');
          await bar.getByLabel('의견 (필수)').fill('확대하여 확인했습니다.');
          await agree.click();
          await expect(bar).toContainText(
            '먼저 확인한 이름표에 없는 불량을 1개 표시했습니다 (긁힘). 어떻게 하시겠습니까?',
          );
          await expect(bar.locator('.btn.primary')).toHaveCount(0);
          await capture(second, 'box-5-question');
          expect((await stored(page, plate)).boxes).toEqual([]);
          await bar
            .getByRole('button', {
              name: answer === 'add' ? '이름표에 더하기' : '내 표시가 틀렸습니다',
            })
            .click();
          await expect(second.locator('.toast')).toHaveText(
            answer === 'add'
              ? 'plate.png: 먼저 확인한 이름표에 동의하고 내 표시 1개를 더했습니다. 다른 사람이 한 번 더 확인합니다.'
              : 'plate.png: 먼저 확인한 이름표에 동의했습니다. 내 표시 1개는 틀린 것으로 기록했습니다.',
          );
          await expect(second.locator('#main h1')).toHaveText('오늘');
          if (answer === 'add') await capture(second, 'box-6-today');

          const { boxes, boxAuthors, reviewedBy } = await stored(page, plate);
          if (answer === 'add') {
            expect(boxes).toHaveLength(1);
            expect(boxes[0].cls).toBe('긁힘');
            expect(boxAuthors[boxes[0].id].createdBy).toBe(username);
            expect(Math.abs(boxes[0].x - DEFECT.x)).toBeLessThan(1.5);
            expect(Math.abs(boxes[0].w - DEFECT.w)).toBeLessThan(2);
            expect(reviewedBy).toBe(username);
          } else expect(boxes).toEqual([]);
          const { recent } = (await send(page, plate.project + '/label-quality')).value;
          expect(recent).toHaveLength(1);
          expect(recent[0]).toMatchObject({ decision: 'agree', extraMarks: answer, secondOnly: 1 });
          await page.goto(`/p/${plate.id}/label-quality?view=agreement`);
          const table = page.getByRole('region', { name: '최근 독립 표시' });
          await expect(table).toContainText(
            answer === 'add'
              ? '두 번째 확인의 표시 1개를 이름표에 더함'
              : '두 번째 확인의 표시 1개는 틀렸다고 답함',
          );
          await table.scrollIntoViewIfNeeded();
          await capture(page, `quality-${answer}`);
          await table.getByRole('link', { name: 'plate.png' }).click();
          await expect(page.locator('.stage')).toHaveAttribute('aria-label', /plate\.png/);
        });

      await test.step('영역: 비교 그림은 윤곽만 그리고, 채우기는 켤 때만 보인다', async () => {
        const plate = await plateProject(page, userId, 'segmentation', [BOX], 100);
        await claim(second, plate.name, /^두 사람 확인/);
        await submitEmpty(second);
        await expect(second.locator('.lq-result')).toContainText(
          '먼저 확인한 사람이 찾은 불량이 내 표시에 없습니다. 사진을 다시 보십시오.',
        );
        await zoomToDefect(second, 4);
        await expect(second.locator('.lq-mark.first')).toHaveCount(1);
        const outlined = await defectPixels(second);
        await capture(second, 'area-1-missed-by-me');
        await second.getByRole('checkbox', { name: '영역 채우기' }).check();
        expect((await defectPixels(second)).equals(outlined)).toBe(false);
        await second.getByRole('checkbox', { name: '영역 채우기' }).uncheck();
        await second.getByRole('checkbox', { name: /윤곽 보기/ }).uncheck();
        await expect(second.locator('.lq-mark')).toHaveCount(0);
        expect((await defectPixels(second)).equals(outlined)).toBe(true);
        await bar.getByRole('button', { name: '맡기 해제' }).click();
        await expect(second.locator('#main h1')).toHaveText('오늘');
      });
      expect(errors).toEqual([]);
    } finally {
      await context.close();
    }
  });

  for (const task of ['detection', 'segmentation'] as const)
    test(`표시를 지우는 요청 ${at} ${task === 'detection' ? '박스' : '영역'}: 지울 표시로 확대해 열고, 사유 없이는 지울 수 없다`, async ({
      page,
      browser,
    }) => {
      const errors: string[] = [];
      const { context, second, userId } = await twoPeople(page, browser, size, errors);
      const bar = second.locator('.claim-bar');
      try {
        const plate = await plateProject(page, userId, task, [BOX], 0);
        const before = await stored(page, plate);
        const asked = await send(page, plate.project + '/label-requests', 'POST', {
          photos: [{ photoId: plate.photo, revision: before.revision }],
          proposal: { kind: 'no_defect' },
          reason: '조명 반사로 보임',
        });
        expect(asked.status, JSON.stringify(asked.value)).toBeLessThan(300);
        await claim(second, plate.name, /^이름표 변경 확인/);
        const confirm = bar.getByRole('button', { name: '변경 확정', exact: true });
        await expect(confirm).toBeEnabled();
        await expect(bar).toContainText('윤곽 안의 불량 표시를 지우는 요청입니다.');
        const outline =
          task === 'detection'
            ? second.locator('.box[data-box-id]')
            : second.getByTestId('removed-marks');
        await expect(outline).toBeVisible();

        // 불량이 사진 칸 안에 크게 보인다
        const from = await onScreen(second, DEFECT.x, DEFECT.y);
        const to = await onScreen(second, DEFECT.x + DEFECT.w, DEFECT.y + DEFECT.h);
        const frame = (await viewport(second).boundingBox())!;
        expect(to.x - from.x).toBeGreaterThan(48);
        expect(from.x).toBeGreaterThan(frame.x);
        expect(from.y).toBeGreaterThan(frame.y);
        expect(to.x).toBeLessThan(frame.x + frame.width);
        expect(to.y).toBeLessThan(frame.y + frame.height);
        await expect(second.locator('.zs-detail.ready')).toHaveCount(1, { timeout: 60_000 });
        await capture(second, `remove-${task}-1-open`);

        // 윤곽은 표시를 덮지 않는다: O로 숨긴 사진과 안쪽 픽셀이 같고, 바깥은 다르다
        const ring = {
          x: from.x - 12,
          y: from.y - 12,
          width: to.x - from.x + 24,
          height: to.y - from.y + 24,
        };
        const shown = await defectPixels(second);
        const around = await second.screenshot({ clip: ring });
        await second.keyboard.press('o');
        await expect(outline).toBeHidden();
        expect((await defectPixels(second)).equals(shown)).toBe(true);
        expect((await second.screenshot({ clip: ring })).equals(around)).toBe(false);
        await capture(second, `remove-${task}-2-hidden`);
        await second.keyboard.press('o');
        await expect(outline).toBeVisible();

        // 맡은 동안 편집기의 키는 요청을 정하지도, 표시를 바꾸지도 않는다
        const middle = await onScreen(second, DEFECT.x + 6, DEFECT.y + 6);
        await second.mouse.click(middle.x, middle.y);
        for (const key of ['c', '1', 'ArrowRight', 'Shift+ArrowDown', 'Delete', ' ', 'Shift+N']) {
          await second.keyboard.press(key);
          await expect(confirm).toBeEnabled();
        }
        await drag(second, [DEFECT.x + 2, DEFECT.y + 2], [DEFECT.x + 20, DEFECT.y + 8]);
        // 박스는 잠시 모았다가 저장하므로 저장할 시간을 준 뒤 서버에서 읽는다
        await second.waitForTimeout(2_000);
        await expect(outline).toBeVisible();
        // 고른 박스에도 표시를 덮는 손잡이가 없다
        if (task === 'detection') expect((await defectPixels(second)).equals(shown)).toBe(true);
        expect((await stored(page, plate)).revision).toBe(before.revision);
        const open = (await send(page, plate.project + '/label-requests')).value.items;
        expect(open).toHaveLength(1);
        expect(open[0].state).toBe('open');

        await plain(confirm);
        await expect(bar.locator('.btn.primary')).toHaveCount(0);
        await confirm.click();
        await expect(bar.getByRole('alert')).toContainText(
          '불량 표시를 지우는 사유를 두 글자 이상 적으십시오.',
        );
        await capture(second, `remove-${task}-3-reason`);
        expect((await stored(page, plate)).revision).toBe(before.revision);
        await bar.getByLabel('의견 (필수)').fill('확대하여 보니 반사광임');
        await confirm.click();
        await expect(second.locator('.toast')).toHaveText(
          'plate.png: 이름표 변경을 확정했습니다. 불량 표시 1개를 삭제했습니다.',
        );
        await expect(second.locator('#main h1')).toHaveText('오늘');
        await capture(second, `remove-${task}-4-today`);
        const after = await stored(page, plate);
        if (task === 'detection') expect(after.boxes).toEqual([]);
        else expect(Object.values(after.defectPixels ?? {}).filter(Boolean)).toEqual([]);
        const { items } = (await send(page, plate.project + '/label-requests')).value;
        expect(items[0]).toMatchObject({ state: 'confirmed', note: '확대하여 보니 반사광임' });
        expect(errors).toEqual([]);
      } finally {
        await context.close();
      }
    });

  test(`종류 분류의 반려 ${at}: 먼저 확인한 사람의 오늘에 사유, 의견, 반려 전 이름표가 남는다`, async ({
    page,
    browser,
  }) => {
    const errors: string[] = [];
    const { context, second, username, userId } = await twoPeople(page, browser, size, errors);
    try {
      const name = '분류 반려 ' + randomBytes(4).toString('hex');
      const created = await send(page, '/projects', 'POST', { name, task: 'classification' });
      const id: string = created.value.id;
      const project = '/projects/' + id;
      for (const label of ['정상', '긁힘'])
        expect(
          (await send(page, project + '/labels', 'POST', { name: label })).status,
        ).toBeLessThan(300);
      await importPhotos(page, id, [{ name: 'sorted.png', data: plate() }]);
      expect((await saveGoodLabel(page, project, '정상')).status).toBe(200);
      await send(page, project + '/access/assignment', 'PUT', { userId, role: 'labeller' });
      await send(page, project + '/review/settings', 'PUT', { secondCheckPercent: 100 });
      const [photo] = (await send(page, project + '/photos')).value.items;
      const labelled = await send(page, `${project}/photos/${photo.id}`, 'PATCH', {
        label: '긁힘',
        revision: photo.revision ?? 0,
      });
      expect(labelled.status, JSON.stringify(labelled.value)).toBeLessThan(300);

      await claim(second, name, /^두 사람 확인/);
      await second.getByRole('radio', { name: '정상', exact: true }).check();
      await second.getByRole('button', { name: '내 이름표 제출' }).click();
      await second.getByRole('alertdialog').getByRole('button', { name: '제출' }).click();
      const bar = second.locator('.claim-bar');
      await expect(second.locator('.lq-result')).toBeVisible();
      await plain(bar.getByRole('button', { name: '동의', exact: true }));
      await plain(bar.getByRole('button', { name: '반려…', exact: true }));
      await capture(second, 'class-1-result');
      await bar.getByRole('button', { name: '반려…', exact: true }).click();
      await bar.getByRole('checkbox', { name: '정의서 기준과 다름' }).check();
      await bar.getByLabel(/^의견/).fill('반사광입니다.');
      await bar.getByRole('button', { name: '반려 확정' }).click();
      await expect(second.locator('.toast')).toHaveText(/^sorted\.png: 이름표를 반려했습니다\./);
      const [returned] = (await send(page, project + '/photos')).value.items;
      expect(returned.label ?? null).toBeNull();
      expect(returned.reviewed ?? false).toBe(false);

      const row = await todayRow(page, 'home-labels', name);
      await expect(row).toContainText('반려 1건');
      await expect(row).toContainText('정의서 기준과 다름');
      await row.scrollIntoViewIfNeeded();
      await capture(page, 'class-2-today');
      await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
      const told = page.locator('.lightbox .lq-rejection');
      await expect(told).toContainText(username);
      await expect(told).toContainText('반려 사유: 정의서 기준과 다름');
      await expect(told).toContainText('반사광입니다.');
      await expect(told).toContainText('반려 전 이름표: 긁힘');
      await capture(page, 'class-3-photo');
      expect(errors).toEqual([]);
    } finally {
      await context.close();
    }
  });
}
