import { expect, test } from '@playwright/test';
import {
  BOX,
  DEFECT,
  SIZES,
  claim,
  drag,
  onScreen,
  plateProject,
  stored,
  twoPeople,
} from './small-defect';
import { send } from './two-people';

test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

const warning = '이 사진의 이름표 확인 요청이 열려 있습니다. 요청을 먼저 결정하십시오.';
const receipt = 'plate.png: 이름표 변경을 확정했습니다. 불량 표시 1개를 삭제했습니다.';

test('Q47 확정 답을 받은 뒤 목록을 기다리는 동안에도 결정을 알린다', async ({ page, browser }) => {
  const errors: string[] = [];
  const { context, second, userId } = await twoPeople(page, browser, SIZES[0], errors);
  let release!: () => void;
  const wait = new Promise<void>((done) => {
    release = done;
  });
  try {
    const plate = await plateProject(page, userId, 'segmentation', [BOX], 0);
    const before = await stored(page, plate);
    const asked = await send(page, plate.project + '/label-requests', 'POST', {
      photos: [{ photoId: plate.photo, revision: before.revision }],
      proposal: { kind: 'no_defect' },
      reason: '조명 반사로 보임',
    });
    expect(asked.status).toBeLessThan(300);
    await claim(second, plate.name, /^이름표 확인 요청/);
    const bar = second.locator('.claim-bar');
    const confirm = bar.getByRole('button', { name: '변경 확정', exact: true });
    await expect(confirm).toBeEnabled();
    await expect(second.locator('.zs-detail.ready')).toHaveCount(1, { timeout: 60_000 });
    const notices: string[] = [];
    const writes: string[] = [];
    second.on('request', (r) => {
      if (['PUT', 'PATCH', 'POST'].includes(r.method()) && r.url().includes(plate.project))
        writes.push(new URL(r.url()).pathname.split('/').pop()!);
    });
    await second.exposeFunction('recordNotice', (s: string) => notices.push(s));
    await second.evaluate(() => {
      let last = '';
      new MutationObserver(() => {
        const s = document.querySelector('.toast')?.textContent || '';
        if (last !== s) {
          last = s;
          void (window as unknown as { recordNotice(s: string): void }).recordNotice(s);
        }
      }).observe(document.body, { subtree: true, childList: true, characterData: true });
    });
    const middle = await onScreen(second, DEFECT.x + 6, DEFECT.y + 6);
    await second.mouse.click(middle.x, middle.y);
    for (const key of ['c', '1', 'ArrowRight', 'Shift+ArrowDown', 'Delete', ' ', 'Shift+N'])
      await second.keyboard.press(key);
    const toast = second.locator('.toast');
    await expect(toast).toHaveText(warning);
    await drag(second, [DEFECT.x + 2, DEFECT.y + 2], [DEFECT.x + 20, DEFECT.y + 8]);
    await second.waitForTimeout(2_000);
    expect((await stored(page, plate)).revision).toBe(before.revision);
    await confirm.click();
    await expect(bar.getByRole('alert')).toContainText('사유를 두 글자 이상');
    await bar.getByLabel('의견 (필수)').fill('확대하여 보니 반사광임');
    // Hold only the follow-up queue read. The real decision and its response go straight through.
    let delayed = false;
    await second.route('**/review?**', async (route) => {
      delayed = true;
      await wait;
      await route.continue();
    });
    const action = second.waitForResponse('**/review/actions');
    await confirm.click();
    const answer = await action;
    expect(answer.ok()).toBe(true);
    await expect.poll(() => delayed).toBe(true);
    const { items } = (await send(page, plate.project + '/label-requests')).value;
    expect(items[0]).toMatchObject({ state: 'confirmed', note: '확대하여 보니 반사광임' });
    const after = await stored(page, plate);
    expect(Object.values(after.defectPixels ?? {}).filter(Boolean)).toEqual([]);
    expect(writes).toEqual(['actions']);
    console.info('Q47', answer.status(), items[0].state, writes, notices);
    const timely = await expect(toast)
      .toHaveText(receipt, { timeout: 15_000 })
      .then(
        () => true,
        () => false,
      );
    console.info('Q47 before refresh', notices);
    release();
    if (!timely) await expect(toast).toHaveText(receipt);
    await expect(second.locator('#main h1')).toHaveText('오늘');
    console.info('Q47 after refresh', notices);
    expect(errors).toEqual([]);
    test.fail(true, 'Q47 확정한 결정을 목록 응답 뒤에야 알립니다.');
    expect(timely).toBe(true);
  } finally {
    release();
    await context.close();
  }
});
