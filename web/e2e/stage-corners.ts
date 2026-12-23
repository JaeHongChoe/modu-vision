import { expect, type Page } from '@playwright/test';

/**
 * 지금 배율에서 사진을 네 모서리 끝까지 옮겨 보고, 끝의 자리(화면 24픽셀)가 전체 사진 그림 밖에 드러나는지 본다.
 * 편집기에서도 되는 방법으로만 옮긴다: 전체 사진 그림을 누르고, 가운데 단추로 끈다.
 */
export async function expectCornersClear(page: Page, patch = 24) {
  const v = page.locator('.zs-viewport');
  const box = (await v.boundingBox())!;
  const middle = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
  for (const right of [true, false])
    for (const bottom of [true, false]) {
      // 사진이 멀리 있으면 먼저 그림을 눌러 가까이 간다
      const nav = await page.locator('.zs-nav').boundingBox();
      if (nav)
        await page.mouse.click(
          right ? nav.x + nav.width - 3 : nav.x + 3,
          bottom ? nav.y + nav.height - 3 : nav.y + 3,
        );
      const seen = () =>
        v.evaluate(
          (el, at) => {
            const all = el.getBoundingClientRect();
            const p = el.querySelector('.zs-content')!.getBoundingClientRect();
            const n = el.querySelector('.zs-nav')?.getBoundingClientRect();
            const left = at.right ? p.right - at.patch : p.left;
            const top = at.bottom ? p.bottom - at.patch : p.top;
            const inside =
              left >= all.left - 1 &&
              top >= all.top - 1 &&
              left + at.patch <= all.right + 1 &&
              top + at.patch <= all.bottom + 1;
            const under =
              !!n &&
              left < n.right &&
              left + at.patch > n.left &&
              top < n.bottom &&
              top + at.patch > n.top;
            return { inside, under };
          },
          { right, bottom, patch },
        );
      // 끝에 닿으면 멈춘다. 크게 키운 큰 사진은 여러 번 끌어야 끝에 닿는다.
      for (let i = 0; i < 12 && !(i > 0 && (await seen()).inside); i++) {
        await page.mouse.move(middle.x, middle.y);
        await page.mouse.down({ button: 'middle' });
        await page.mouse.move(
          middle.x + (right ? -1 : 1) * (box.width / 2 - 4),
          middle.y + (bottom ? -1 : 1) * (box.height / 2 - 4),
          { steps: 2 },
        );
        await page.mouse.up({ button: 'middle' });
      }
      const where = `${await v.getAttribute('data-zoom')}배 ${bottom ? '아래' : '위'} ${right ? '오른쪽' : '왼쪽'}`;
      await expect.poll(seen, { message: where }).toEqual({ inside: true, under: false });
    }
}

/** 맞춤에서 가장 큰 배율까지 단추의 모든 배율, 그리고 맞춤보다 아주 조금 큰 배율에서 본다. 본 배율을 돌려준다. */
export async function cornersAtEveryScale(page: Page) {
  const v = page.locator('.zs-viewport');
  const zoom = async () => Number(await v.getAttribute('data-zoom'));
  const box = (await v.boundingBox())!;
  const bar = page.getByRole('toolbar', { name: '사진 보기 도구' });
  const seen: number[] = [];
  await bar.getByRole('button', { name: '맞춤', exact: true }).click();
  const fitted = await zoom();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.wheel(0, -10);
  await expect.poll(zoom).toBeGreaterThan(fitted);
  await expectCornersClear(page);
  seen.push(await zoom());
  await bar.getByRole('button', { name: '맞춤', exact: true }).click();
  await expect.poll(zoom).toBe(fitted);
  const larger = bar.getByRole('button', { name: '확대', exact: true });
  while (await larger.isEnabled()) {
    const before = await zoom();
    await larger.click();
    await expect.poll(zoom).toBeGreaterThan(before);
    await expectCornersClear(page);
    seen.push(await zoom());
  }
  return seen;
}
