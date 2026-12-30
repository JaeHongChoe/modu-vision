import type { Locator, Page } from '@playwright/test';

/** 쪽 위에서 많아야 most 픽셀까지, 글줄이나 표의 줄, 그림, 단추를 가로지르지 않는 높이 */
export async function cleanHeight(page: Page, most: number): Promise<number> {
  return page.evaluate((limit) => {
    const total = document.documentElement.scrollHeight;
    if (total <= limit) return total;
    const lines: { top: number; bottom: number }[] = [];
    const keep = (r: DOMRect) => {
      if (r.width && r.height)
        lines.push({ top: r.top + window.scrollY, bottom: r.bottom + window.scrollY });
    };
    for (const el of document.querySelectorAll(
      'tr, img, svg, canvas, button, input, select, label',
    ))
      keep(el.getBoundingClientRect());
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (walk.nextNode()) {
      if (!walk.currentNode.textContent?.trim()) continue;
      const range = document.createRange();
      range.selectNodeContents(walk.currentNode);
      for (const r of range.getClientRects()) keep(r);
    }
    let y = limit;
    for (;;) {
      const cut = lines.filter((l) => l.top < y - 1 && l.bottom > y + 1);
      if (!cut.length) return y;
      y = Math.floor(Math.min(...cut.map((l) => l.top)));
      if (y < limit / 2) throw new Error('자를 곳을 찾지 못했습니다');
    }
  }, most);
}

/** 창의 테두리 바로 안쪽을 정수 픽셀로 찍어 뒤의 화면이 비치지 않게 한다 */
export async function insideShot(page: Page, target: Locator, path: string) {
  const box = (await target.boundingBox())!;
  const x = Math.ceil(box.x);
  const y = Math.ceil(box.y);
  await page.screenshot({
    path,
    clip: {
      x,
      y,
      width: Math.floor(box.x + box.width) - x,
      height: Math.floor(box.y + box.height) - y,
    },
  });
}
