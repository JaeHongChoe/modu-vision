import { expect, test, type Page } from '@playwright/test';
import { openFaultApp } from './fault-app';
import { chooseTask } from './home';

// 박스 편집기의 입력 모델과 키표 (상호작용 검토 문제 2·3·6·8). 가짜 어댑터 위에서 돈다.
// slow-save: 저장이 300 ms 걸려 저장 중에 들어온 입력을 버리지 않는지 볼 수 있다.

const stage = (page: Page) => page.getByRole('group', { name: /마우스로 드래그/ });
const position = (page: Page) => page.locator('.det-main .navrow .nav-pos');

async function bracket(page: Page, flags = 'fast,slow-save') {
  await page.goto(`/p/recent-bracket/data?fake=${flags}`);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await expect(stage(page)).toBeVisible();
}

/** 새 박스를 하나 추가해 Enter로 저장하고, 클릭해 고른 채로 둔다 (방금 놓은 박스는 키로 바뀌지 않는다) */
async function addBox(page: Page) {
  await page.getByRole('button', { name: '+ 박스 추가', exact: true }).click();
  const box = stage(page).locator('button.box:not(.proposal)').last();
  await expect(box).toHaveClass(/sel/);
  await expect(box).toBeFocused();
  await page.keyboard.press('Enter');
  await box.click();
  await expect(box).toBeFocused();
  return box;
}

test('화살표 10번을 빠르게 누르면 화면에서 10 px 옮겨지고 저장 중에도 입력을 버리지 않는다', async ({
  page,
}) => {
  await bracket(page);
  const box = await addBox(page);
  await expect(page.locator('.save-line')).toContainText('저장됨');
  const before = (await box.boundingBox())!;
  for (let i = 0; i < 10; i++) await page.keyboard.press('ArrowRight');
  await expect.poll(async () => (await box.boundingBox())!.x - before.x).toBeCloseTo(10, 0);
  // Shift+화살표는 10 px
  await page.keyboard.press('Shift+ArrowDown');
  await expect.poll(async () => (await box.boundingBox())!.y - before.y).toBeCloseTo(10, 0);
  // 저장이 끝난 뒤에도(서버 값) 그 자리이고, 다른 사진을 갔다 와도 그대로다
  await expect(page.locator('.save-line')).toContainText('저장됨');
  await page.keyboard.press(']');
  await page.keyboard.press('[');
  const again = stage(page).locator('button.box').last();
  await expect.poll(async () => (await again.boundingBox())!.x - before.x).toBeCloseTo(10, 0);
  // Ctrl·Alt+화살표는 크기 (오른쪽 경계)
  await again.click();
  const w0 = (await again.boundingBox())!.width;
  await page.keyboard.press('Control+ArrowRight');
  await expect.poll(async () => (await again.boundingBox())!.width - w0).toBeCloseTo(1, 0);
});

test('Ctrl+Z로 지운 박스를 되살리고 Ctrl+Shift+Z로 다시 지운다. 연달아 옮긴 것은 한 번에 되돌린다', async ({
  page,
}) => {
  await bracket(page);
  const boxes = stage(page).locator('button.box:not(.proposal)');
  const box = await addBox(page);
  const start = (await box.boundingBox())!;
  for (let i = 0; i < 5; i++) await page.keyboard.press('ArrowLeft');
  await expect.poll(async () => start.x - (await box.boundingBox())!.x).toBeCloseTo(5, 0);
  await page.keyboard.press('Control+z');
  await expect.poll(async () => (await box.boundingBox())!.x).toBeCloseTo(start.x, 0);

  await box.focus();
  await page.keyboard.press('Delete');
  await expect(boxes).toHaveCount(0);
  await page.keyboard.press('Control+z');
  await expect(boxes).toHaveCount(1);
  await page.keyboard.press('Control+Shift+z');
  await expect(boxes).toHaveCount(0);
  // 측면의 되돌리기 단추도 같다
  await page.getByRole('button', { name: '되돌리기', exact: true }).click();
  await expect(boxes).toHaveCount(1);
  await expect(page.locator('.save-line')).toContainText('저장됨');
});

test('[ ]로 사진을 넘기고(박스를 고른 채로도), 1–9로 종류를 고르고, Shift+N으로 불량 없음 확인 후 다음 사진', async ({
  page,
}) => {
  await bracket(page, 'fast');
  await expect(position(page)).toHaveText('15 / 24');
  const box = await addBox(page);
  await page.keyboard.press('2');
  await expect(box).toHaveAccessibleName(/^찍힘 박스/);
  await expect(page.locator('.boxlist')).toContainText('1. 찍힘');
  await page.keyboard.press(']');
  await expect(position(page)).toHaveText('16 / 24');
  await page.keyboard.press('[');
  await expect(position(page)).toHaveText('15 / 24');
  await expect(page.locator('.boxlist')).toContainText('1. 찍힘');
  await page.keyboard.press('Escape');
  await expect(stage(page).locator('button.box.sel')).toHaveCount(0);
  // 박스 표시 켜고 끄기
  await page.keyboard.press('o');
  await expect(box).toBeHidden();
  await expect(page.getByRole('button', { name: /박스 추가/ }).first()).toBeDisabled();
  await expect(page.locator('.boxlist button').first()).toBeDisabled();
  const countBefore = await stage(page).locator('button.box').count();
  await page.keyboard.press('Control+z');
  await page.keyboard.press('Shift+N');
  await expect(position(page)).toHaveText('15 / 24');
  await expect(stage(page).locator('button.box')).toHaveCount(countBefore);
  await page.keyboard.press('o');
  await expect(box).toBeVisible();
  // 16번 사진: 원본이 보인 뒤 불량 없음으로 확인하고 다음 사진
  await page.keyboard.press(']');
  await expect(position(page)).toHaveText('16 / 24');
  await expect(page.getByRole('button', { name: '불량 없음', exact: true })).toBeEnabled();
  await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  // 줄여 본 사진이라 한 번 더 눌러야 기록한다.
  await page.keyboard.press('Shift+N');
  await expect(page.locator('.reduced-photo')).toContainText('줄여 보고 있습니다');
  await expect(position(page)).toHaveText('16 / 24');
  await page.waitForTimeout(1100); // 물음을 읽을 시간이 지난 뒤의 누름만 답이다
  await page.keyboard.press('Shift+N');
  await expect(
    page.getByText('16번 사진을 불량 없음으로 표시했습니다.', { exact: true }),
  ).toBeVisible();
  await expect(position(page)).toHaveText('17 / 24');
  // 박스를 그리고 떠난 15번 사진은 확인 전이고, 불량 없음으로 확인한 16번 사진만 확인됨이 되었다.
  await expect(page.locator('.strip').getByRole('button', { name: /, 확인됨$/ })).toHaveCount(15);
  const open = page.locator('.strip').getByRole('button', { name: /, 박스 1개, 확인 전$/ });
  await expect(open).toHaveCount(1);
  await open.click();
  await expect(position(page)).toHaveText('15 / 24');
  await expect(stage(page)).toHaveAttribute('aria-busy', 'false');
  await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  await page.keyboard.press('c');
  await expect(page.locator('.strip').getByRole('button', { name: /, 확인됨$/ })).toHaveCount(16);
});

test('박스 색은 종류별이고 겹선의 바깥 검정은 중간 회색 사진 위에서 3:1 이상이며, 이름표는 박스 바깥 위에 있다', async ({
  page,
}) => {
  const lum = (c: number[]) => {
    const ch = (v: number) => {
      const s = v / 255;
      return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
    };
    return 0.2126 * ch(c[0]!) + 0.7152 * ch(c[1]!) + 0.0722 * ch(c[2]!);
  };
  for (const scheme of ['dark', 'light'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await bracket(page, 'fast');
    // 앞의 14장은 박스가 있다. 긁힘 박스가 있는 사진까지 넘긴다.
    await page.getByRole('textbox', { name: '번호로 가기' }).fill('1');
    await page.getByRole('textbox', { name: '번호로 가기' }).press('Enter');
    await page.locator('h1').click();
    const scratch = stage(page)
      .getByRole('button', { name: /^긁힘 박스/ })
      .first();
    const dent = stage(page)
      .getByRole('button', { name: /^찍힘 박스/ })
      .first();
    for (let i = 0; i < 14 && (await scratch.count()) === 0; i++) await page.keyboard.press(']');
    const style = async (l: typeof scratch) =>
      l.evaluate((el) => {
        const s = getComputedStyle(el);
        return { border: s.borderTopColor, shadow: s.boxShadow };
      });
    const a = await style(scratch);
    // 종류마다 다른 색 (테마와 상관없는 classColor: 긁힘 #e5484d, 찍힘 #3b82f6)
    expect(a.border).toBe('rgb(229, 72, 77)');
    if ((await dent.count()) > 0) expect((await style(dent)).border).toBe('rgb(59, 130, 246)');
    const halo = /rgba\(0, 0, 0, ([\d.]+)\)/.exec(a.shadow);
    expect(halo, a.shadow).not.toBeNull();
    const alpha = Number(halo![1]);
    const grey = 0x9a;
    const composite = Math.round(grey * (1 - alpha));
    const ratio =
      (lum([grey, grey, grey]) + 0.05) / (lum([composite, composite, composite]) + 0.05);
    expect(ratio).toBeGreaterThanOrEqual(3);
    // 이름표는 박스 바깥 위쪽 (작은 결함을 가리지 않는다)
    const b = (await scratch.boundingBox())!;
    const label = (await scratch.locator('.bl').boundingBox())!;
    expect(label.y + label.height).toBeLessThanOrEqual(b.y + 1);
  }
});

test('사진 5,000장: 첫 미확인 사진에서 바로 열리고, 띠는 보이는 섬네일만 그리며, 미확인만·번호로 가기가 된다', async ({
  page,
}) => {
  const started = Date.now();
  await bracket(page, 'fast,many');
  expect(Date.now() - started).toBeLessThan(10_000);
  await expect(position(page)).toHaveText('4,001 / 5,000');
  await expect(page.locator('.strip [aria-pressed="true"]')).toHaveAccessibleName(/IMG_04001/);
  expect(await page.locator('.strip-slot').count()).toBeLessThan(80);
  // 나머지 쪽은 배경에서 받는다
  await expect(page.getByText(/사진 목록을 받는 중/)).toHaveCount(0, { timeout: 15_000 });
  expect(await page.locator('.strip-slot').count()).toBeLessThan(80);

  await page.getByRole('button', { name: '미확인만', exact: true }).click();
  await expect(page.locator('.strip-slot').first()).toContainText('');
  await expect(page.locator('.strip-slot [aria-label]').first()).toHaveAccessibleName(/IMG_04001/);

  await page.getByRole('textbox', { name: '번호로 가기' }).fill('120');
  await page.getByRole('textbox', { name: '번호로 가기' }).press('Enter');
  await expect(position(page)).toHaveText('120 / 5,000');
  await expect(page.locator('.strip [aria-pressed="true"]')).toHaveAccessibleName(/IMG_00120/);
  // 띠 안에서 보이는 자리로 옮겨 와 있다
  const strip = (await page.locator('.strip').boundingBox())!;
  const pressed = (await page.locator('.strip [aria-pressed="true"]').boundingBox())!;
  expect(pressed.y).toBeGreaterThanOrEqual(strip.y);
  expect(pressed.y + pressed.height).toBeLessThanOrEqual(strip.y + strip.height);
  const jump = page.getByRole('textbox', { name: '번호로 가기' });
  await expect(jump).toHaveAttribute('placeholder', '1–5,000');
  const fits = await jump.evaluate((el: HTMLInputElement) => {
    const style = getComputedStyle(el);
    const ctx = document.createElement('canvas').getContext('2d')!;
    ctx.font = style.font;
    return (
      ctx.measureText(el.placeholder).width <=
      el.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)
    );
  });
  expect(fits).toBe(true);
  const go = page.getByRole('button', { name: '사진 열기' });
  expect((await go.boundingBox())!.y).toBe((await jump.boundingBox())!.y);
  await jump.fill('1.2');
  await jump.press('Enter');
  await expect(jump).toHaveValue('1.2');
  await expect(jump).toHaveAttribute('aria-invalid', 'true');
  await expect(position(page)).toHaveText('120 / 5,000');
  await jump.fill('1,020');
  await jump.press('Enter');
  await expect(position(page)).toHaveText('1,020 / 5,000');
  await expect(page.locator('.strip [aria-pressed="true"]')).toHaveAccessibleName(/IMG_01020/);
  await page.getByRole('textbox', { name: '번호로 가기' }).fill('9999');
  await page.getByRole('textbox', { name: '번호로 가기' }).press('Enter');
  await expect(page.getByText('1부터 5,000 사이의 번호를 입력하십시오.')).toBeVisible();
  await page.getByRole('button', { name: '미확인만', exact: true }).click();
  await expect(position(page)).toHaveText('4,001 / 5,000');
  await expect(page.locator('.strip [aria-pressed="true"]')).toHaveAccessibleName(/IMG_04001/);
  await expect(page.getByText('미확인 사진 1,000장')).toBeVisible();
  await expect(page.locator('.strip [aria-label$=", 확인됨"]')).toHaveCount(0);
  expect(await page.locator('.strip-slot').count()).toBeLessThan(80);
});

test('820 폭: 종류 선택만 사진 위에 붙어 있고 나머지 편집 막대는 사진 아래에 있다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 820, height: 1000 });
  await bracket(page, 'fast');
  const chips = page.locator('.det-toolbar .chips');
  await expect(chips).toBeVisible();
  const s = (await stage(page).boundingBox())!;
  expect((await chips.boundingBox())!.y).toBeLessThan(s.y);
  const add = page.getByRole('button', { name: '+ 박스 추가', exact: true });
  expect((await add.boundingBox())!.y).toBeGreaterThan(s.y + s.height);
  // 종류 칩은 한 벌만 보인다
  await expect(page.getByRole('button', { name: '긁힘', exact: true })).toHaveCount(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(820);
});

test('빈 검출 프로젝트: 끌어다 놓기 옆의 한 단추로 박스가 있는 폴더를 가져온다 (형식 이름은 누른 뒤에)', async ({
  page,
}) => {
  await page.goto('/?fake=fast');
  await chooseTask(page, '불량 위치 검출');
  await page.getByLabel('프로젝트 이름').fill('편집기 시험');
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await expect(page.getByText('COCO')).toHaveCount(0);
  await page.getByRole('button', { name: '박스가 있는 폴더 가져오기' }).click();
  // 도구 메뉴의 이름표 가져오기 서랍이 열린다
  const drawer = page.getByRole('dialog', { name: '이름표 가져오기' });
  await expect(drawer).toBeVisible();
  await expect(drawer.getByText(/COCO/).first()).toBeVisible();
});

test('마스크 편집기도 같은 키: [ ] 사진, 쉼표·마침표 브러시 크기, Shift+N 불량 없음', async ({
  page,
}) => {
  await page.goto('/?fake=fast');
  await chooseTask(page, '불량 영역 분할');
  await page.getByLabel('프로젝트 이름').fill('편집기 시험');
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await page.getByRole('button', { name: '폴더 선택' }).click();
  const mask = page.getByRole('application', { name: /마스크 편집 영역/ });
  await expect(mask).toHaveAttribute('aria-busy', 'false', { timeout: 15_000 });
  const pos = page.locator('.det-main .navrow .nav-pos');
  const first = await pos.innerText();
  await mask.focus();
  await page.keyboard.press(']');
  await expect(pos).not.toHaveText(first);
  await page.keyboard.press('[');
  await expect(pos).toHaveText(first);
  const size = page.getByLabel('브러시 크기');
  const before = Number(await size.inputValue());
  await mask.focus();
  await page.keyboard.press('.');
  await expect.poll(async () => Number(await size.inputValue())).toBeGreaterThan(before);
  const grown = Number(await size.inputValue());
  await page.keyboard.press(',');
  await expect.poll(async () => Number(await size.inputValue())).toBeLessThan(grown);
  // 편집 영역 밖에 초점이 있어도 같은 키가 동작한다
  await page.locator('h1').click();
  await page.keyboard.press(']');
  await expect(pos).not.toHaveText(first);
  // 단축키 목록의 도구·브러시 크기·표시 키도 밖에서 같은 일을 한다
  const tool = (name: string) => page.getByRole('radiogroup', { name: '도구' }).getByLabel(name);
  await expect(tool('브러시')).toBeChecked();
  for (const [key, name] of [
    ['e', '지우개'],
    ['p', '다각형'],
    ['r', '사각형'],
    ['h', '화면 이동'],
    ['b', '브러시'],
  ] as const) {
    await page.locator('h1').click();
    await page.keyboard.press(key);
    await expect(tool(name)).toBeChecked();
  }
  const small = Number(await size.inputValue());
  await page.keyboard.press('.');
  await expect.poll(async () => Number(await size.inputValue())).toBeGreaterThan(small);
  const shown = page.getByLabel('마스크 표시');
  await expect(shown).toBeChecked();
  await page.keyboard.press('o');
  await expect(shown).not.toBeChecked();
  await expect(mask).toHaveAttribute('aria-busy', 'false');
  await expect(page.locator('.zs-notice')).toContainText('마스크와 초안을 숨겼습니다');
  const now = await pos.innerText();
  await mask.click({ position: { x: 80, y: 80 } });
  await page.keyboard.press('Shift+N');
  await expect(pos).toHaveText(now);
  await expect(page.getByRole('button', { name: '불량 없음으로 저장' })).toBeDisabled();
  await page.keyboard.press('o');
  await expect(page.getByText('저장 전 1획')).toHaveCount(0);
  await expect(page.getByRole('button', { name: '저장', exact: true })).toBeDisabled();
  await expect(shown).toBeChecked();
  await mask.click({ position: { x: 80, y: 80 } });
  await expect(page.getByRole('button', { name: '저장', exact: true })).toBeEnabled();
  await page.keyboard.press('o');
  await expect(page.locator('.footbar')).toContainText('마스크 표시를 켜고 변경 사항을 확인');
  await page.keyboard.press(']');
  await expect(pos).toHaveText(now);
  await page.keyboard.press('o');
  await page.keyboard.press('Control+z');
  await expect(page.getByRole('button', { name: '저장', exact: true })).toBeDisabled();
  // 글자를 쓰는 동안 편집기가 계속 보이는 칸에서 단축키가 작동하지 않는지 확인한다.
  const jump = page.getByRole('textbox', { name: '번호로 가기' });
  await jump.press('e');
  await expect(tool('브러시')).toBeChecked();
  await jump.press('p');
  await expect(jump).toHaveValue('ep');
  await expect(tool('브러시')).toBeChecked();
  // 검색어가 바뀌면 이전 사진을 편집할 수 없다. 결과가 없으면 검색을 지워야 편집기가 돌아온다.
  await page.getByRole('button', { name: '사진 찾기' }).click();
  const search = page
    .locator('#organize-bar input[type="search"], #organize-bar input[type="text"]')
    .first();
  await search.fill('e');
  await search.press('p');
  await expect(search).toHaveValue('ep');
  await expect(page.getByText(/조건에 맞는 사진이 없습니다/)).toBeVisible();
  await expect(mask).toHaveCount(0);
  await search.clear();
  await expect(mask).toHaveAttribute('aria-busy', 'false');
  await expect(tool('브러시')).toBeChecked();
});

test('마스크 편집기: 획을 놓자마자 ]를 눌러도 그 획을 저장하고 다음 사진으로 간다', async ({
  page,
}) => {
  await page.goto('/?fake=fast');
  await chooseTask(page, '불량 영역 분할');
  await page.getByLabel('프로젝트 이름').fill('빠른 넘김 시험');
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await page.getByRole('button', { name: '폴더 선택' }).click();
  const mask = page.getByRole('application', { name: /마스크 편집 영역/ });
  await expect(mask).toHaveAttribute('aria-busy', 'false', { timeout: 15_000 });
  // 편집기는 첫 미확인 사진에서 열린다. 획을 저장해도 확인한 사진의 수는 그대로다.
  const reviewed = async () =>
    Number((await page.locator('#main').innerText()).match(/확인한 사진 (\d+) \//)?.[1]);
  const before = await reviewed();
  const pos = page.locator('.det-main .navrow .nav-pos');
  const first = await pos.innerText();
  await page.locator('h1').click();
  await page.keyboard.press('1');
  // 사진 보기 도구 막대가 사진 위에 있어 사진 가운데를 화면 안으로 가져온다
  await page.locator('.mask-stage').evaluate((el) => el.scrollIntoView({ block: 'center' }));
  const box = (await page.locator('.mask-stage').boundingBox())!;
  const x = box.x + box.width * 0.4;
  const y = box.y + box.height * 0.4;
  // 마우스를 놓는 것과 ]를 거의 동시에 한다 (다시 그리기 전)
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + 40, y + 10, { steps: 6 });
  await page.mouse.up();
  await page.keyboard.press(']');
  await expect(pos).not.toHaveText(first);
  await expect(page.locator('.toast')).toContainText('영역이 저장되었고 확인 전입니다');
  expect(await reviewed()).toBe(before);
  // 그 사진을 다시 열고 C를 눌러야 확인한 사진이 하나 는다.
  await page.locator('.toast').getByRole('button').click();
  await expect(pos).toHaveText(first);
  await expect(mask).toHaveAttribute('aria-busy', 'false');
  await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  await page.keyboard.press('c');
  await expect.poll(reviewed).toBe(before + 1);
});

test('원본 크기를 모르는 사진은 배율을 말하지 않고, 읽은 뒤 다시 누르면 불량 없음으로 확인한다', async ({
  page,
}) => {
  // 지금 서버는 모든 검출 사진의 크기를 보낸다. 크기 없이 온 목록은 시험이 만든다.
  await openFaultApp(page, '/?fake=fast');
  await page.evaluate(() => {
    const { api } = window.runFaults;
    const read = api.getDataset;
    api.getDataset = async (...args) => {
      const data = await read(...args);
      if (data.kind !== 'detection') return data;
      const photos = data.photos.map((made) => {
        const photo = { ...made };
        delete photo.original;
        return photo;
      });
      return { ...data, photos };
    };
    history.pushState({ usr: null, key: 'unsized', idx: 9 }, '', '/p/recent-bracket/data');
    dispatchEvent(new PopStateEvent('popstate', { state: history.state }));
  });
  await page
    .getByRole('button', { name: /IMG_016/ })
    .first()
    .click();
  await expect(position(page)).toHaveText('16 / 24');
  await expect(stage(page)).toHaveAttribute('aria-busy', 'false');
  await expect(page.locator('.zs')).toHaveAttribute('data-original-not-seen', 'size-unknown');
  await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  await page.keyboard.press('Shift+N');
  const question = page.locator('.reduced-photo');
  await expect(question).toHaveText(
    '이 사진의 원본 크기를 알 수 없어, 작은 불량이 보이는 배율인지 확인할 수 없습니다. 그대로 불량 없음으로 확인하려면 한 번 더 누르십시오.',
  );
  await expect(question.getByRole('button')).toHaveCount(0);
  await page.keyboard.press('Shift+N');
  await page.waitForTimeout(400);
  await expect(position(page)).toHaveText('16 / 24');
  await page.waitForTimeout(900);
  await page.keyboard.press('Shift+N');
  await expect(
    page.getByText('16번 사진을 불량 없음으로 표시했습니다.', { exact: true }),
  ).toBeVisible();
  await expect(position(page)).toHaveText('17 / 24');
});
