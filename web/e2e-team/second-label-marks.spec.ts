import { expect, test, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import {
  BOX,
  DEFECT,
  SIZES,
  capture,
  claim,
  drag,
  onScreen,
  plain,
  plate,
  plateProject,
  stored,
  submitEmpty,
  twoPeople,
  zoom,
  zoomToDefect,
} from './small-defect';
import { importPhotos, saveGoodLabel, send } from './two-people';

/**
 * 보이지 않은 표시는 지워지지 않고, 다 그리지 않은 표시는 말없이 사라지지 않는다 (팀 서버의 두 사람).
 * MV_SECONDLABEL_SHOTS에 폴더를 주면 화면을 남긴다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

// 서로 640×320 픽셀보다 멀리 떨어진 세 불량: 한 화면에 담으면 보이지 않아 하나씩 연다
const APART = [{ x: 500, y: 420, w: 12, h: 12 }, { x: 2500, y: 1800, w: 14, h: 10 }, DEFECT];
const boxes = APART.map((spot) => ({ cls: '긁힘', ...spot }));
/** 표시 하나를 보았다고 치는 시간(400 ms)보다 넉넉한 틈 */
const LOOK = 1_200;
/** 화면의 읽는 시간 (useReducedPhoto.tsx QUESTION_READ_MS). 멈춘 시계의 누르는 간격은 모두 이 값에서 나온다 */
const READ = 1_000;
const TOO_SOON =
  '지울 표시를 모두 보았습니다. 이어서 빠르게 누른 것은 확정으로 받지 않습니다. 확정하려면 잠시 뒤 한 번 더 누르십시오.';

/** 원본 픽셀 자리를 차례로 눌러 영역의 꼭짓점을 찍는다 */
async function corners(page: Page, points: [number, number][]) {
  for (const [x, y] of points) {
    const at = await onScreen(page, x, y);
    await page.mouse.click(at.x, at.y);
  }
}
const around = (r: typeof DEFECT, by = 0): [number, number][] => [
  [r.x - by, r.y - by],
  [r.x + r.w + by, r.y - by],
  [r.x + r.w + by, r.y + r.h + by],
  [r.x - by, r.y + r.h + by],
];

const OPEN_REQUEST = '이 사진의 이름표 확인 요청이 열려 있습니다. 요청을 먼저 결정하십시오.';

/** 긁힘으로 확인한 큰 사진 한 장의 분류 프로젝트. 관리자가 정상으로 바꾸자고 요청해 두었다 */
async function sortedPlate(page: Page, userId: string) {
  const name = '양품 요청 ' + randomBytes(4).toString('hex');
  const id: string = (await send(page, '/projects', 'POST', { name, task: 'classification' })).value
    .id;
  const project = '/projects/' + id;
  for (const label of ['정상', '긁힘'])
    expect((await send(page, project + '/labels', 'POST', { name: label })).status).toBeLessThan(
      300,
    );
  await importPhotos(page, id, [{ name: 'sorted.png', data: plate() }]);
  expect((await saveGoodLabel(page, project, '정상')).status).toBe(200);
  await send(page, project + '/access/assignment', 'PUT', { userId, role: 'labeller' });
  await send(page, project + '/review/settings', 'PUT', { secondCheckPercent: 0 });
  const [photo] = (await send(page, project + '/photos')).value.items;
  const labelled = await send(page, `${project}/photos/${photo.id}`, 'PATCH', {
    label: '긁힘',
    revision: photo.revision ?? 0,
  });
  expect(labelled.status, JSON.stringify(labelled.value)).toBeLessThan(300);
  const asked = await send(page, project + '/label-requests', 'POST', {
    photos: [{ photoId: photo.id, revision: labelled.value.photo.revision }],
    proposal: { kind: 'label', label: '정상' },
    reason: '조명 반사로 보임',
  });
  expect(asked.status, JSON.stringify(asked.value)).toBeLessThan(300);
  return { name, id, project, photo: photo.id as string };
}

for (const size of SIZES) {
  const at = `${size.width}×${size.height}`;

  for (const task of ['detection', 'segmentation'] as const)
    test(`표시 여럿을 지우는 요청 ${at} ${task === 'detection' ? '박스' : '영역'}: 보지 않은 표시가 남아 있으면 확정되지 않는다`, async ({
      page,
      browser,
    }) => {
      test.setTimeout(240_000);
      const errors: string[] = [];
      const { context, second, userId } = await twoPeople(page, browser, size, errors);
      const bar = second.locator('.claim-bar');
      try {
        const plateOf = await plateProject(page, userId, task, boxes, 0, { spots: APART });
        const before = await stored(page, plateOf);
        const asked = await send(page, plateOf.project + '/label-requests', 'POST', {
          photos: [{ photoId: plateOf.photo, revision: before.revision }],
          proposal: { kind: 'no_defect' },
          reason: '조명 반사로 보임',
        });
        expect(asked.status, JSON.stringify(asked.value)).toBeLessThan(300);
        const untouched = async () => {
          expect((await stored(page, plateOf)).revision).toBe(before.revision);
          const { items } = (await send(page, plateOf.project + '/label-requests')).value;
          expect(items[0].state).toBe('open');
        };
        await claim(second, plateOf.name, /^이름표 (변경 확인|확인 요청)/);
        const confirm = bar.getByRole('button', { name: '변경 확정', exact: true });
        const steps = second.locator('.removal-steps');
        await expect(confirm).toBeEnabled();
        await expect(steps).toContainText('지울 표시 1/3');
        const previous = steps.getByRole('button', { name: '이전 표시' });
        const next = steps.getByRole('button', { name: '다음 표시' });
        await expect(previous).toBeDisabled();
        await expect(next).toBeEnabled();
        /** 그 표시가 사진 칸 안에서 알아볼 크기로 보인다 */
        const inView = async (spot: typeof DEFECT) => {
          const from = await onScreen(second, spot.x, spot.y);
          const to = await onScreen(second, spot.x + spot.w, spot.y + spot.h);
          const port = (await second.locator('.zs-viewport').boundingBox())!;
          expect(to.x - from.x).toBeGreaterThan(48);
          expect(from.x).toBeGreaterThan(port.x);
          expect(from.y).toBeGreaterThan(port.y);
          expect(to.x).toBeLessThan(port.x + port.width);
          expect(to.y).toBeLessThan(port.y + port.height);
        };
        await inView(APART[0]!);
        await expect(second.locator('.zs-detail.ready')).toHaveCount(1, { timeout: 60_000 });
        await second.waitForTimeout(LOOK);
        await capture(second, `apart-${task}-1-first`);

        if (task === 'segmentation') {
          // 표시가 잠긴 까닭을 말한다. 지울 수 없는 영역을 지우라고 하지 않는다
          await second.locator('.zs-viewport').focus();
          await second.keyboard.press('Shift+N');
          await expect(second.locator('.toast')).toHaveText(
            '이 사진의 이름표 확인 요청이 열려 있습니다. 요청을 먼저 결정하십시오.',
          );
          await capture(second, 'apart-segmentation-locked');
        }

        // Enter를 누르고 있어도 다음 표시를 한 번 열 뿐, 지나쳐 확정하지 않는다
        await bar.getByLabel('의견 (필수)').fill('확대하여 보니 반사광임');
        await confirm.focus();
        for (let i = 0; i < 40; i++) {
          await second.keyboard.down('Enter');
          await second.waitForTimeout(60);
        }
        await second.keyboard.up('Enter');
        await expect(steps).toContainText('지울 표시 2/3');
        await untouched();
        await inView(APART[1]!);
        await capture(second, `apart-${task}-2-second`);
        await second.waitForTimeout(LOOK);

        // 첫 표시로 돌아가 다시 누르면, 이미 본 표시를 지나 남은 표시를 연다
        await previous.click();
        await expect(steps).toContainText('지울 표시 1/3');
        await confirm.click();
        await expect(steps).toContainText('지울 표시 3/3');
        await untouched();
        await expect(next).toBeDisabled();
        await inView(APART[2]!);

        await expect(bar.getByRole('alert')).toContainText(
          '지울 표시를 모두 보았습니다. 확정하려면 다시 누르십시오.',
          { timeout: 60_000 },
        );
        await capture(second, `apart-${task}-3-all-seen`);
        await second.waitForTimeout(LOOK);
        await untouched();
        await confirm.click();
        await expect(second.locator('.toast')).toHaveText(
          'plate.png: 이름표 변경을 확정했습니다. 불량 표시 3개를 삭제했습니다.',
        );
        const after = await stored(page, plateOf);
        if (task === 'detection') expect(after.boxes).toEqual([]);
        else expect(Object.values(after.defectPixels ?? {}).filter(Boolean)).toEqual([]);
        expect(errors).toEqual([]);
      } finally {
        await context.close();
      }
    });

  test(`표시 여럿을 지우는 요청 ${at}: 1/3에서 누르면 남은 수를 말하고 두 번째 표시를 연다`, async ({
    page,
    browser,
  }) => {
    const errors: string[] = [];
    const { context, second, userId } = await twoPeople(page, browser, size, errors);
    const bar = second.locator('.claim-bar');
    try {
      const plateOf = await plateProject(page, userId, 'detection', boxes, 0, { spots: APART });
      const { revision } = await stored(page, plateOf);
      await send(page, plateOf.project + '/label-requests', 'POST', {
        photos: [{ photoId: plateOf.photo, revision }],
        proposal: { kind: 'no_defect' },
        reason: '조명 반사로 보임',
      });
      await claim(second, plateOf.name, /^이름표 (변경 확인|확인 요청)/);
      const confirm = bar.getByRole('button', { name: '변경 확정', exact: true });
      const steps = second.locator('.removal-steps');
      await expect(confirm).toBeEnabled();
      await bar.getByLabel('의견 (필수)').fill('확대하여 보니 반사광임');
      await expect(second.locator('.zs-detail.ready')).toHaveCount(1, { timeout: 60_000 });
      await second.waitForTimeout(LOOK);
      await confirm.click();
      await expect(steps).toContainText('지울 표시 2/3');
      await expect(bar.getByRole('alert')).toContainText(
        /지울 표시 3개 가운데 [12]개를 아직 보지 않아 확정하지 않았습니다\./,
      );
      await capture(second, 'apart-stopped');
      expect((await stored(page, plateOf)).revision).toBe(revision);

      // 지나치기만 한 표시는 본 것이 아니다: 바로 넘긴 두 번째가 남는다
      await steps.getByRole('button', { name: '이전 표시' }).click();
      await second.reload();
      await expect(confirm).toBeEnabled();
      await bar.getByLabel('의견 (필수)').fill('확대하여 보니 반사광임');
      await steps.getByRole('button', { name: '다음 표시' }).click();
      await steps.getByRole('button', { name: '다음 표시' }).click();
      await expect(steps).toContainText('지울 표시 3/3');
      await expect(second.locator('.zs-detail.ready')).toHaveCount(1, { timeout: 60_000 });
      await second.waitForTimeout(LOOK);
      await confirm.click();
      await expect(steps).toContainText(/지울 표시 [12]\/3/);
      expect((await stored(page, plateOf)).revision).toBe(revision);
      expect(errors).toEqual([]);
    } finally {
      await context.close();
    }
  });

  /**
   * 표시 셋을 지우는 요청을 맡아, 화면의 시계를 멈추고 같은 자리를 누른다. 포인터는 단추 위에 그대로 있다.
   * 누를 때마다 단추가 제자리에 있는지, 읽는 중인 표시가 몇째인지, 결정이 서버로 갔는지 본다.
   */
  const held = (
    title: string,
    run: (on: {
      page: Page;
      second: Page;
      /** 시계를 맞추고 한 번 누른 뒤 몇째 표시인지 돌려준다. handled는 화면이 늦게 처리한 때 */
      press: (ms: number, handled?: number) => Promise<string>;
      /** 결정을 보낸 누르기의 때 */
      sent: number[];
      alert: ReturnType<Page['locator']>;
      revision: () => Promise<number>;
    }) => Promise<void>,
  ) =>
    test(`표시 여럿을 지우는 요청 ${at}: ${title}`, async ({ page, browser }) => {
      test.setTimeout(180_000);
      const errors: string[] = [];
      const { context, second, userId } = await twoPeople(page, browser, size, errors);
      const bar = second.locator('.claim-bar');
      try {
        const plateOf = await plateProject(page, userId, 'detection', boxes, 0, { spots: APART });
        const { revision } = await stored(page, plateOf);
        await send(page, plateOf.project + '/label-requests', 'POST', {
          photos: [{ photoId: plateOf.photo, revision }],
          proposal: { kind: 'no_defect' },
          reason: '조명 반사로 보임',
        });
        await claim(second, plateOf.name, /^이름표 (변경 확인|확인 요청)/);
        const confirm = bar.getByRole('button', { name: '변경 확정', exact: true });
        const steps = second.locator('.removal-steps');
        // 표시를 연 뒤 사진 칸이 낮아져 다시 여는 동안(1.5초)까지 기다린다
        const settle = async () => {
          await expect(second.locator('.zs-detail.ready')).toHaveCount(1, { timeout: 60_000 });
          await second.waitForTimeout(1_800);
        };
        await expect(confirm).toBeEnabled();
        await bar.getByLabel('의견 (필수)').fill('확대하여 보니 반사광임');
        await settle();
        await second.evaluate(() => {
          const start = Math.ceil(performance.now());
          const page = window as unknown as { pressed: number; handled: number };
          page.pressed = page.handled = 0;
          performance.now = () => start + page.handled;
          Object.defineProperty(Event.prototype, 'timeStamp', {
            get: () => start + page.pressed,
          });
        });
        const box = (await confirm.boundingBox())!;
        await second.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
        const sent: number[] = [];
        let now = 0;
        second.on('request', (request) => {
          const body = request.method() === 'POST' ? (request.postData() ?? '') : '';
          if (body.includes('"action":"agree"')) sent.push(now);
        });
        let mark = '1/3';
        const press = async (ms: number, handled = ms) => {
          now = ms;
          await second.evaluate(
            ([pressed, handled]) => Object.assign(window, { pressed, handled }),
            [ms, handled],
          );
          // 보았는지는 0.1초마다 살핀다
          await second.waitForTimeout(250);
          expect(sent, `${ms} ms 앞의 누르기가 기록했다`).toEqual([]);
          expect(await confirm.boundingBox(), `${ms} ms의 단추 자리`).toEqual(box);
          await second.mouse.down();
          await second.mouse.up();
          await second.waitForTimeout(200);
          if (sent.length) return mark;
          const shown = /[1-3]\/3/.exec((await steps.textContent()) ?? '')![0];
          if (shown !== mark) await settle();
          expect(await confirm.boundingBox(), `${ms} ms 뒤의 단추 자리`).toEqual(box);
          return (mark = shown);
        };
        await run({
          page,
          second,
          press,
          sent,
          alert: bar.getByRole('alert'),
          revision: async () => (await stored(page, plateOf)).revision - revision,
        });
        await expect(second.locator('.toast')).toHaveText(
          'plate.png: 이름표 변경을 확정했습니다. 불량 표시 3개를 삭제했습니다.',
        );
        expect((await stored(page, plateOf)).boxes).toEqual([]);
        expect(errors).toEqual([]);
      } finally {
        await context.close();
      }
    });

  held('이어서 빠르게 누른 끝은 확정이 되지 않는다', async (on) => {
    const marks: string[] = [];
    for (let ms = 0; ms <= 5_000; ms += 100) marks.push(await on.press(ms));
    // 읽는 시간마다 한 표시씩 넘어간다
    const opened = ['2/3', '3/3'].map((mark) => marks.indexOf(mark) * 100);
    expect(opened).toEqual([0, READ]);
    expect(marks.at(-1)).toBe('3/3');
    await expect(on.alert).toHaveText(TOO_SOON);
    await capture(on.second, 'apart-too-soon');
    // 화면이 멈춘 동안 쌓였다가 늦게 처리된 누르기도 이어 누른 것이다
    await on.press(5_100, 9_000);
    expect(on.sent).toEqual([]);
    await expect(on.alert).toHaveText(TOO_SOON);
    expect(await on.revision()).toBe(0);
    // 쉬었다가 한 번 누르면 확정한다
    await on.press(9_000 + READ);
    await expect.poll(() => on.sent).toEqual([9_000 + READ]);
  });

  held('읽는 시간을 두고 누르면 더 누르지 않아도 확정한다', async (on) => {
    const apart = READ + 50;
    expect(await on.press(0)).toBe('2/3');
    expect(await on.press(apart)).toBe('3/3');
    await on.press(2 * apart);
    await expect.poll(() => on.sent).toEqual([2 * apart]);
  });

  held('조금 빠르게 누르면 두 번에 한 번 넘어가고, 쉬었다 눌러야 확정한다', async (on) => {
    const apart = READ - 200;
    const marks: string[] = [];
    for (let i = 0; i < 10; i++) marks.push(await on.press(i * apart));
    expect(marks).toEqual(['2/3', '2/3', ...Array<string>(8).fill('3/3')]);
    await expect(on.alert).toHaveText(TOO_SOON);
    expect(await on.revision()).toBe(0);
    await on.press(9 * apart + READ);
    await expect.poll(() => on.sent).toEqual([9 * apart + READ]);
  });

  test(`그리다 만 영역 ${at}: 제출하지 않고 점을 남기며, 두 사람이 하나씩 놓치면 둘 다 알린다`, async ({
    page,
    browser,
  }) => {
    test.setTimeout(240_000);
    const errors: string[] = [];
    const { context, second, userId } = await twoPeople(page, browser, size, errors);
    const bar = second.locator('.claim-bar');
    try {
      const other = { cls: '긁힘', x: 3390, y: 2430, w: 14, h: 14 };
      const plateOf = await plateProject(page, userId, 'segmentation', [other], 100, {
        labels: ['긁힘', '찍힘'],
        spots: [other],
      });
      await claim(second, plateOf.name, /^두 사람 확인/);
      const submit = second.getByRole('button', { name: '내 표시 제출' });
      await expect(submit).toBeEnabled();
      await zoomToDefect(second, 4);
      const points = second.locator('.lq-point');
      const refusal = second.locator('.lq-input').getByRole('alert');

      // 다른 영역이 없을 때
      await corners(second, around(DEFECT, 2));
      await expect(points).toHaveCount(4);
      await submit.click();
      await expect(refusal).toContainText(
        '그리던 영역이 닫히지 않아 제출하지 않았습니다 (점 4개).',
      );
      await expect(second.getByRole('alertdialog')).toHaveCount(0);
      await expect(points).toHaveCount(4);
      await capture(second, 'open-area-1-alone');
      await second.keyboard.press('Enter');
      await expect(points).toHaveCount(0);
      await expect(second.getByText('내 표시 1개')).toBeVisible();
      await expect(refusal).toHaveCount(0);

      // 닫은 영역이 하나 있을 때: 점 하나도 말없이 버리지 않는다
      await corners(second, [[DEFECT.x + 60, DEFECT.y - 20]]);
      await expect(points).toHaveCount(1);
      await submit.click();
      await expect(refusal).toContainText('(점 1개)');
      await expect(second.getByRole('alertdialog')).toHaveCount(0);
      await expect(points).toHaveCount(1);
      await capture(second, 'open-area-2-beside');
      // 점이 모자란 영역은 Enter로 사라지지 않고 Esc로만 버린다
      await second.keyboard.press('Enter');
      await expect(points).toHaveCount(1);
      await second.keyboard.press('Escape');
      await expect(points).toHaveCount(0);
      const [check] = (await send(second, plateOf.project + '/review')).value.items;
      expect(
        (
          await send(
            second,
            `${plateOf.project}/review/label-check?item=${encodeURIComponent(check.id)}`,
          )
        ).value.result ?? null,
      ).toBeNull();

      // 먼저 확인한 사람의 영역을 읽지 못하면 다시 시도하게 한다
      const mask = new RegExp(`/photos/${plateOf.photo}/mask`);
      await second.route(mask, (route) => route.abort());
      await submit.click();
      await second.getByRole('alertdialog').getByRole('button', { name: '제출' }).click();
      const broken = second.locator('.editor-photo-error');
      await expect(broken).toContainText('먼저 확인한 사람의 영역을 불러오지 못했습니다.');
      await expect(bar.getByRole('button', { name: '동의', exact: true })).toBeDisabled();
      await second.screenshot({
        ...(process.env.MV_SECONDLABEL_SHOTS
          ? { path: `${process.env.MV_SECONDLABEL_SHOTS}/${size.width}-mask-failed.png` }
          : {}),
      });
      await second.unroute(mask);
      await broken.getByRole('button', { name: '다시 시도' }).click();
      await expect(broken).toHaveCount(0);

      // 서로 하나씩 놓쳤다: 두 알림이 함께 보인다
      const told = second.locator('.lq-result');
      await expect(told).toContainText(
        '먼저 확인한 사람이 찾은 불량이 내 표시에 없습니다. 사진을 다시 보십시오.',
      );
      await expect(told).toContainText('먼저 표시에 없는 불량이 1건 있습니다.');
      await expect(bar.getByRole('button', { name: '동의', exact: true })).toBeEnabled();
      await plain(bar.getByRole('button', { name: '동의', exact: true }));
      await capture(second, 'both-missed');

      // 영역 프로젝트에서 내 표시를 더할지 묻는다
      await bar.getByLabel('의견 (필수)').fill('둘 다 불량입니다.');
      await bar.getByRole('button', { name: '동의', exact: true }).click();
      await expect(bar).toContainText('먼저 확인한 이름표에 없는 불량을 1개 표시했습니다 (긁힘).');
      await capture(second, 'area-question');
      await bar.getByRole('button', { name: '이름표에 더하기' }).click();
      await expect(second.locator('#main h1')).toHaveText('오늘');
      const after = await stored(page, plateOf);
      expect(after.defectPixels['긁힘']).toBeGreaterThan(14 * 14 + 100);
      expect(errors).toEqual([]);
    } finally {
      await context.close();
    }
  });

  for (const task of ['detection', 'segmentation'] as const)
    test(`확인 요청이 열린 사진 ${at} ${task === 'detection' ? '박스' : '영역'}: 요청 밖에서는 아무도 표시를 고치지 못한다`, async ({
      page,
      browser,
    }) => {
      const errors: string[] = [];
      const { context, second, userId } = await twoPeople(page, browser, size, errors);
      try {
        const plateOf = await plateProject(page, userId, task, [BOX], 0);
        const before = await stored(page, plateOf);
        const asked = await send(page, plateOf.project + '/label-requests', 'POST', {
          photos: [{ photoId: plateOf.photo, revision: before.revision }],
          proposal: { kind: 'no_defect' },
          reason: '조명 반사로 보임',
        });
        expect(asked.status, JSON.stringify(asked.value)).toBeLessThan(300);
        for (const person of [second, page]) {
          await person.goto(`/p/${plateOf.id}/data`);
          const told = person.getByRole('list', { name: '이 사진의 이름표 확인 요청' });
          await expect(told).toContainText(OPEN_REQUEST);
          await expect(told).toContainText('조명 반사로 보임');
          await expect(told).toBeInViewport({ ratio: 1 });
          await expect(person.locator('.zs-viewport')).toBeVisible();
          if (task === 'detection') {
            await expect(person.getByRole('button', { name: /^불량 없음/ })).toBeDisabled();
            await zoomToDefect(person, 4);
            await expect(person.getByRole('button', { name: '+ 박스 추가' })).toBeDisabled();
            const boxes = person.locator('.stage .box');
            const at = await boxes.first().boundingBox();
            await drag(person, [DEFECT.x + 6, DEFECT.y + 6], [DEFECT.x + 40, DEFECT.y + 40]);
            // 저장이 거절되기 전에 화면에서도 옮겨지지 않는다
            expect(await boxes.first().boundingBox()).toEqual(at);
          } else {
            await person.locator('.zs-viewport').focus();
            await person.keyboard.press('Shift+N');
            await expect(person.locator('.toast')).toHaveText(OPEN_REQUEST);
            await drag(person, [1_000, 1_000], [2_000, 1_600]);
            await expect(person.getByRole('button', { name: '저장', exact: true })).toBeDisabled();
          }
          await person.waitForTimeout(1_500);
          expect((await stored(page, plateOf)).revision).toBe(before.revision);
          await capture(person, `open-request-${task}-${person === page ? 'asker' : 'other'}`);
        }
        // 요청한 사람은 요청을 취소하고 고칠 수 있다
        const own = page.getByRole('list', { name: '이 사진의 이름표 확인 요청' });
        await own.getByRole('button', { name: '요청 취소' }).click();
        await expect(own).toHaveCount(0);
        if (task === 'detection') {
          await zoomToDefect(page, 4);
          await drag(page, [DEFECT.x + 6, DEFECT.y + 6], [DEFECT.x + 40, DEFECT.y + 40]);
          await expect
            .poll(async () => (await stored(page, plateOf)).revision)
            .toBeGreaterThan(before.revision);
        }
        expect(errors).toEqual([]);
      } finally {
        await context.close();
      }
    });

  test(`확인 요청이 열린 사진 ${at} 분류: 크게 보기와 사진 목록에서 옮겨지지 않는다`, async ({
    page,
    browser,
  }) => {
    const errors: string[] = [];
    const { context, second, userId } = await twoPeople(page, browser, size, errors);
    try {
      const plateOf = await sortedPlate(page, userId);
      await second.goto(`/p/${plateOf.id}/data?photo=${plateOf.photo}`);
      const lightbox = second.locator('.lightbox');
      await expect(
        lightbox.getByRole('list', { name: '이 사진의 이름표 확인 요청' }),
      ).toContainText(OPEN_REQUEST);
      await lightbox.getByRole('button', { name: /^정상/ }).click();
      await expect(lightbox.getByRole('alert')).toContainText(OPEN_REQUEST);
      await capture(second, 'open-request-viewer');
      await second.keyboard.press('Escape');
      await expect(lightbox).toHaveCount(0);
      await second.getByRole('button', { name: 'sorted.png', exact: true }).click();
      const chosen = second.getByRole('region', { name: '선택한 사진' });
      await chosen.getByRole('button', { name: '→ 정상' }).click();
      await expect(second.locator('.toast')).toContainText(OPEN_REQUEST);
      await capture(second, 'open-request-board');
      expect((await stored(page, plateOf)).label).toBe('긁힘');
      expect(errors).toEqual([]);
    } finally {
      await context.close();
    }
  });

  test(`내 영역의 자리에 다른 종류가 있으면 ${at}: 더하지 않고 까닭을 말한다`, async ({
    page,
    browser,
  }) => {
    const errors: string[] = [];
    const { context, second, userId } = await twoPeople(page, browser, size, errors);
    const bar = second.locator('.claim-bar');
    try {
      const plateOf = await plateProject(page, userId, 'segmentation', [BOX], 100, {
        labels: ['긁힘', '찍힘'],
      });
      const first = (await stored(page, plateOf)).defectPixels;
      await claim(second, plateOf.name, /^두 사람 확인/);
      await expect(second.getByRole('button', { name: '내 표시 제출' })).toBeEnabled();
      await second.getByRole('radio', { name: /찍힘/ }).check();
      await zoomToDefect(second, 4);
      await corners(second, around(DEFECT));
      await second.keyboard.press('Enter');
      await second.getByRole('button', { name: '내 표시 제출' }).click();
      await second.getByRole('alertdialog').getByRole('button', { name: '제출' }).click();
      await bar.getByLabel('의견 (필수)').fill('종류를 다시 보십시오.');
      await bar.getByRole('button', { name: '동의', exact: true }).click();
      await bar.getByRole('button', { name: '이름표에 더하기' }).click();
      await expect(bar.getByRole('alert')).toContainText(
        '내 영역의 자리에 다른 종류의 영역이 있어 더할 수 없습니다.',
      );
      await capture(second, 'area-other-kind');
      expect((await stored(page, plateOf)).defectPixels).toEqual(first);
      expect(errors).toEqual([]);
    } finally {
      await context.close();
    }
  });

  test(`작은 박스와 받는 중인 원본 ${at}: 까닭을 말한다`, async ({ page, browser }) => {
    const errors: string[] = [];
    const { context, second, userId } = await twoPeople(page, browser, size, errors);
    try {
      const plateOf = await plateProject(page, userId, 'detection', [BOX], 100);
      let pass = () => {};
      const held = new Promise<void>((resolve) => (pass = resolve));
      await second.route(/\/full\.jpg/, async (route) => {
        await held;
        await route.continue().catch(() => undefined);
      });
      await claim(second, plateOf.name, /^두 사람 확인/);
      const submit = second.getByRole('button', { name: '내 표시 제출' });
      await expect(submit).toBeEnabled();
      const input = second.locator('.lq-input');

      // 맞춤에서 불량 크기로 끌면 화면에서 4픽셀이 되지 않는다
      expect(await zoom(second)).toBeLessThan(0.3);
      await drag(second, [DEFECT.x, DEFECT.y], [DEFECT.x + 10, DEFECT.y + 10]);
      await expect(input.getByRole('alert')).toHaveText(
        '박스가 너무 작아 만들지 않았습니다. 사진을 확대한 뒤 다시 그리십시오.',
      );
      await capture(second, 'box-too-small');
      // 누르기만 한 것은 그리려던 것이 아니다
      const empty = await onScreen(second, DEFECT.x - 400, DEFECT.y);
      await second.mouse.click(empty.x, empty.y);
      await expect(input.getByRole('alert')).toHaveCount(0);

      // 100%로 보아도 원본을 받는 중이면 본 것이 아니다
      await second.getByRole('button', { name: '100%', exact: true }).click();
      await submit.click();
      await expect(input.getByRole('alert')).toContainText(
        '원본 해상도의 사진을 아직 불러오지 못했습니다.',
      );
      await expect(second.getByRole('alertdialog')).toHaveCount(0);
      if (process.env.MV_SECONDLABEL_SHOTS)
        await second.screenshot({
          path: `${process.env.MV_SECONDLABEL_SHOTS}/${size.width}-original-loading.png`,
        });
      pass();
      await expect(input.getByRole('alert')).toHaveCount(0, { timeout: 60_000 });
      await submitEmpty(second);
      expect(errors).toEqual([]);
    } finally {
      await context.close();
    }
  });

  test(`불량을 양품으로 바꾸는 요청 ${at}: 사유가 있어야 확정되고, 그 전에는 권하지 않는다`, async ({
    page,
    browser,
  }) => {
    const errors: string[] = [];
    const { context, second, userId } = await twoPeople(page, browser, size, errors);
    const bar = second.locator('.claim-bar');
    try {
      const plateOf = await sortedPlate(page, userId);
      const photo = () => stored(page, plateOf);
      await claim(second, plateOf.name, /^이름표 (변경 확인|확인 요청)/);
      const confirm = bar.getByRole('button', { name: '변경 확정', exact: true });
      await expect(confirm).toBeEnabled();
      await plain(confirm);
      await confirm.click();
      await expect(bar.getByRole('alert')).toHaveText(
        '불량을 양품으로 바꾸는 사유를 두 글자 이상 적으십시오.',
      );
      await capture(second, 'to-good-1-reason');
      expect((await photo()).label).toBe('긁힘');
      await bar.getByLabel('의견 (필수)').fill('확대하여 보니 반사광임');
      await expect(confirm).toHaveClass(/primary/);
      await capture(second, 'to-good-2-ready');
      // 줄여 본 사진을 한 번에 양품으로 확정하지 않는다. 불량 자리를 100% 이상으로 본 뒤에는 한 번에 확정한다
      expect(await zoom(second)).toBeLessThan(0.5);
      await confirm.click();
      await expect(bar.getByRole('alert')).toContainText(
        /사진을 \d+%로 줄여 보고 있습니다\. .* 그대로 확정하려면 한 번 더 누르십시오\./,
      );
      await expect(bar.getByRole('button', { name: '100%로 보기' })).toBeInViewport({ ratio: 1 });
      await capture(second, 'to-good-3-reduced');
      await second.waitForTimeout(1_500);
      expect((await photo()).label).toBe('긁힘');
      await zoomToDefect(second, 1);
      await expect(second.locator('.zs-detail.ready')).toHaveCount(1, { timeout: 60_000 });
      await expect(bar.getByRole('alert')).toHaveCount(0);
      await capture(second, 'to-good-4-seen');
      await confirm.click();
      await expect(second.locator('#main h1')).toHaveText('오늘');
      expect((await photo()).label).toBe('정상');
      expect(errors).toEqual([]);
    } finally {
      await context.close();
    }
  });
}

test('줄여 본 사진을 양품으로 확정하면 그 배율이 기록에 보인다', async ({ page, browser }) => {
  const errors: string[] = [];
  const { context, second, userId } = await twoPeople(page, browser, SIZES[0], errors);
  const bar = second.locator('.claim-bar');
  try {
    const plateOf = await sortedPlate(page, userId);
    await claim(second, plateOf.name, /^이름표 (변경 확인|확인 요청)/);
    const confirm = bar.getByRole('button', { name: '변경 확정', exact: true });
    await expect(confirm).toBeEnabled();
    await bar.getByLabel('의견 (필수)').fill('전체 사진에서 불량이 보이지 않음');
    await confirm.click();
    const warning = (await bar.getByRole('alert').textContent())!;
    const percent = Number(/사진을 (\d+)%로/.exec(warning)![1]);
    expect(percent).toBeLessThan(50);
    await second.waitForTimeout(LOOK);
    // 안내가 나오며 사진 칸이 낮아져 배율이 달라졌을 수 있다. 확정하는 누르기의 배율을 남긴다
    const now = Math.floor((await zoom(second)) * 100);
    await confirm.click();
    await expect(second.locator('#main h1')).toHaveText('오늘');
    const [request] = (await send(page, plateOf.project + '/label-requests')).value.items;
    expect(request).toMatchObject({ state: 'confirmed', reducedScale: now });
    await page.setViewportSize(SIZES[0]);
    await page.goto(`/p/${plateOf.id}/label-quality?view=requests`);
    const row = page.getByRole('row', { name: /sorted\.png/ }).filter({ hasText: '변경 확정' });
    await expect(row).toContainText(`축소 화면(${now}%)에서 확정`);
    await row.scrollIntoViewIfNeeded();
    await capture(page, 'to-good-5-record');
    await page.setViewportSize(SIZES[1]);
    await row.scrollIntoViewIfNeeded();
    await capture(page, 'to-good-5-record');
    expect(errors).toEqual([]);
  } finally {
    await context.close();
  }
});

test('그리는 사이에 확인 요청이 열리면: 거절된 박스 변경을 되돌릴 수 있다', async ({
  page,
  browser,
}) => {
  test.setTimeout(120_000);
  const errors: string[] = [];
  const { context, second, userId } = await twoPeople(page, browser, SIZES[0], errors);
  try {
    const plateOf = await plateProject(page, userId, 'detection', [BOX], 0);
    const { revision } = await stored(page, plateOf);
    await second.goto(`/p/${plateOf.id}/data`);
    const line = second.locator('.save-line');
    const undo = second.getByRole('button', { name: /^되돌리기/ });
    await expect(second.locator('.stage .box')).toHaveCount(1);
    await zoomToDefect(second, 4);
    const asked = await send(page, plateOf.project + '/label-requests', 'POST', {
      photos: [{ photoId: plateOf.photo, revision }],
      proposal: { kind: 'no_defect' },
      reason: '조명 반사로 보임',
    });
    expect(asked.status, JSON.stringify(asked.value)).toBeLessThan(300);
    // 안내가 나오면 사진 칸이 옮겨 가므로 박스의 자리는 사진 안에서 잰다
    const place = () => second.locator('.stage .box').first().getAttribute('style');
    const drawn = await place();
    // 두 번 옮겨 되돌릴 것이 두 단계가 되게 한다
    await drag(second, [DEFECT.x + 6, DEFECT.y + 6], [DEFECT.x + 26, DEFECT.y + 26]);
    await second.waitForTimeout(1_100);
    await drag(second, [DEFECT.x + 26, DEFECT.y + 26], [DEFECT.x + 46, DEFECT.y + 6]);
    await expect(line).toContainText(OPEN_REQUEST);
    // 화면이 요청을 알게 되면(30초마다 읽는다) 표시가 잠긴다
    await expect(second.getByRole('button', { name: '+ 박스 추가' })).toBeDisabled({
      timeout: 45_000,
    });
    expect(await place()).not.toBe(drawn);
    await capture(second, 'refused-box-1-locked');
    await expect(undo).toBeEnabled();
    await undo.click();
    await expect(line).toContainText(OPEN_REQUEST);
    await second.keyboard.press('Control+z');
    await expect(line).not.toContainText(OPEN_REQUEST);
    expect(await place()).toBe(drawn);
    await expect(undo).toBeDisabled();
    await capture(second, 'refused-box-2-undone');
    await second.waitForTimeout(1_000);
    await expect(line).not.toContainText(OPEN_REQUEST);
    expect((await stored(page, plateOf)).revision).toBe(revision);
    expect(errors).toEqual([]);
  } finally {
    await context.close();
  }
});

test('거절된 영역 저장은 다음 사진에서 말하지 않는다', async ({ page, browser }) => {
  test.setTimeout(120_000);
  const errors: string[] = [];
  const { context, second, userId } = await twoPeople(page, browser, SIZES[0], errors);
  try {
    second.setDefaultTimeout(20_000);
    const plateOf = await plateProject(page, userId, 'segmentation', [BOX], 0);
    await importPhotos(page, plateOf.id, [{ name: 'other.png', data: plate([APART[0]!]) }]);
    const photo = (await send(page, plateOf.project + '/photos')).value.items.find(
      (p: { id: string }) => p.id === plateOf.photo,
    );
    await second.goto(`/p/${plateOf.id}/data?photo=${plateOf.photo}`);
    await expect(second.locator('.zs-viewport')).toBeVisible();
    await expect(second.locator('.editor-file, #main')).toContainText(['plate.png']);
    const asked = await send(page, plateOf.project + '/label-requests', 'POST', {
      photos: [{ photoId: plateOf.photo, revision: photo.revision }],
      proposal: { kind: 'no_defect' },
      reason: '조명 반사로 보임',
    });
    expect(asked.status, JSON.stringify(asked.value)).toBeLessThan(300);
    const line = second.locator('.save-line');
    await drag(second, [1_000, 1_000], [2_000, 1_600]);
    await second.getByRole('button', { name: '저장', exact: true }).click();
    await expect(line).toContainText(OPEN_REQUEST);
    await second.getByRole('button', { name: /^되돌리기/ }).click();
    await expect(line).toContainText(OPEN_REQUEST);
    await second.getByRole('button', { name: /(이전|다음) 사진/, disabled: false }).click();
    await expect(second.getByText('other.png', { exact: true }).first()).toBeVisible();
    await expect(line).toBeVisible();
    await expect(line).not.toContainText(OPEN_REQUEST);
    await capture(second, 'refused-area-next');
    expect(errors).toEqual([]);
  } finally {
    await context.close();
  }
});
