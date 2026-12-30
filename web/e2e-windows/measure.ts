import { expect, type Page } from '@playwright/test';

export interface TextBox {
  /** 같은 화면에서 이 글이 몇 번째로 나왔는지와 글 */
  key: string;
  lines: number;
  width: number;
}
export interface Measure {
  window: { width: number; height: number; scale: number; usable: number };
  /** 화면이 창보다 넓은 만큼 (0이면 옆으로 밀 일이 없다) */
  overflow: number;
  /** 한글을 실제로 그린 글꼴과 글자 수 */
  fonts: Record<string, number>;
  /** CSS가 정한 글꼴 목록의 첫 이름들 */
  family: string;
  /** 같은 문장의 너비: 본문 15px, 단추 14px 굵게, 제목 26px 굵게 */
  widths: number[];
  texts: TextBox[];
  /** 끝까지 보이지 않는 글. reachable은 전체 글을 읽을 다른 길(title, aria-label)이 있는지 */
  cut: { text: string; by: string; reachable: boolean }[];
  /** 창 밖에 있고 옆으로 미는 영역 안에 있지도 않은 단추·입력 */
  outside: string[];
  /** 표처럼 옆으로 미는 영역 안에서 처음에는 보이지 않는 단추·입력 */
  sideways: string[];
}

export const SENTENCE = '양품과 불량 사진을 확인하고 재검할 사진을 판정하십시오. 부품 12번 합격';

/**
 * 본문이 열리고 요청과 글꼴 읽기가 끝난 뒤, 두 프레임에서 요소·글·문서 크기가 같아야 한다.
 * 도움말의 창 밖 그림은 스크롤해야 읽기 시작하므로 그 그림의 대기 표시는 제외한다.
 * 같은 조건을 글꼴 조사 뒤에도 확인한다. 이미 조사한 요소가 바뀌면 CDP는 오류를 내지 않는다.
 */
async function settled(page: Page, content: string) {
  await expect(page.locator('h1, [role="heading"]').first()).toBeVisible();
  await page.waitForLoadState('networkidle');
  await expect(page.locator(content).first()).toBeVisible();
  return page.waitForFunction(async () => {
    await document.fonts.ready;
    // 운영 현황의 검사 목록과 오늘 판정, 변화 감지 등은 제목이 뜬 뒤 따로 읽는다.
    const pending = () =>
      [...document.querySelectorAll('p[role="status"]')].some((el) =>
        /읽는 중|불러오는 중/.test(el.textContent ?? ''),
      ) ||
      [...document.querySelectorAll('[aria-busy="true"], .state-block .loading-bar')].some(
        (el) => {
          if (!el.matches('.help-enlarge, .help-inline-img')) return true;
          const box = el.getBoundingClientRect();
          return box.bottom > 0 && box.top < innerHeight;
        },
      );
    if (pending()) return false;
    const root = document.documentElement;
    const nodes = document.body.querySelectorAll('*');
    const text = document.body.innerText;
    const { scrollHeight, scrollWidth } = root;
    const same = () => {
      const next = document.body.querySelectorAll('*');
      return (
        !pending() &&
        document.fonts.status === 'loaded' &&
        scrollHeight === root.scrollHeight &&
        scrollWidth === root.scrollWidth &&
        text === document.body.innerText &&
        nodes.length === next.length &&
        [...nodes].every((node, i) => node === next[i])
      );
    };
    await new Promise(requestAnimationFrame);
    return same() ? { same } : false;
  });
}

const ATTEMPTS = 3;

export async function measure(page: Page, name: string, content: string): Promise<Measure> {
  for (let attempt = 1; ; attempt++) {
    const snapshot = await settled(page, content);
    let reason = '측정 중 화면 내용이 바뀌었습니다.';
    try {
      const seen = await measureOnce(page);
      if (await snapshot.evaluate((state) => state && state.same())) return seen;
    } catch (error) {
      if (
        !(error instanceof Error) ||
        !error.message.includes('CSS.getPlatformFontsForNode): Could not find node with given id')
      )
        throw error;
      reason = '글꼴을 확인할 요소가 사라졌습니다.';
    } finally {
      await snapshot.dispose();
    }
    const message = `${name} 화면을 ${attempt}회 측정했습니다. ${reason}`;
    if (attempt === ATTEMPTS) throw new Error(message);
    console.warn(`${message} 화면 전체를 다시 측정합니다.`);
  }
}

/** 화면의 글, 단추, 글꼴을 계산된 값으로 잰다 */
async function measureOnce(page: Page): Promise<Measure> {
  const seen = await page.evaluate((sentence) => {
    const root = document.documentElement;
    const usable = root.clientWidth;
    const hidden = (el: Element) => {
      const style = getComputedStyle(el);
      return (
        style.visibility !== 'visible' ||
        style.opacity === '0' ||
        !el.checkVisibility() ||
        !!el.closest('.sr, [aria-hidden="true"]')
      );
    };
    const clips = (value: string) => value === 'hidden' || value === 'clip';
    const name = (el: Element) =>
      el.tagName.toLowerCase() +
      (typeof el.className === 'string' && el.className.trim()
        ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.')
        : '');
    const label = (el: Element) =>
      (el.getAttribute('aria-label') ?? (el as HTMLElement).innerText ?? '')
        .replace(/\s+/g, ' ')
        .trim()
        .slice(0, 60) || name(el);

    const texts: { key: string; lines: number; width: number }[] = [];
    const cut: { text: string; by: string; reachable: boolean }[] = [];
    const count = new Map<string, number>();
    for (const el of document.body.querySelectorAll<HTMLElement>('*')) {
      if (['SCRIPT', 'STYLE', 'OPTION', 'TITLE', 'NOSCRIPT'].includes(el.tagName)) continue;
      const own = [...el.childNodes].filter((n) => n.nodeType === 3 && n.textContent!.trim());
      if (!own.length || hidden(el)) continue;
      const range = document.createRange();
      const tops = new Set<number>();
      let [left, right, top, bottom] = [Infinity, -Infinity, Infinity, -Infinity];
      for (const node of own) {
        range.selectNodeContents(node);
        for (const box of range.getClientRects()) {
          if (box.width < 1) continue;
          tops.add(Math.round(box.bottom / 4));
          left = Math.min(left, box.left);
          right = Math.max(right, box.right);
          top = Math.min(top, box.top);
          bottom = Math.max(bottom, box.bottom);
        }
      }
      if (!tops.size) continue;
      const text = own
        .map((n) => n.textContent)
        .join(' ')
        .replace(/\s+/g, ' ')
        .trim()
        .slice(0, 90);
      const nth = (count.get(text) ?? 0) + 1;
      count.set(text, nth);
      texts.push({ key: `${nth}#${text}`, lines: tops.size, width: Math.round(right - left) });
      // 넘친 글을 숨기는 조상이 글의 끝을 가리는가
      for (
        let box: HTMLElement | null = el;
        box && box !== document.body;
        box = box.parentElement
      ) {
        const style = getComputedStyle(box);
        const area = box.getBoundingClientRect();
        if (area.width <= 2 || area.height <= 2) break;
        const across = clips(style.overflowX) && (right > area.right + 1 || left < area.left - 1);
        // 글자 상자는 줄 높이보다 클 수 있다. 글자의 4분의 1보다 많이 가려질 때만 센다
        const spare = parseFloat(getComputedStyle(el).fontSize) / 4;
        const down =
          clips(style.overflowY) && (bottom > area.bottom + spare || top < area.top - spare);
        if (across || down) {
          const told = el.closest('[title], [aria-label]');
          cut.push({ text, by: `${name(box)}${down ? ' (down)' : ''}`, reachable: !!told });
          break;
        }
        if (/auto|scroll/.test(style.overflowX + style.overflowY)) break;
      }
    }

    const outside: string[] = [];
    const sideways: string[] = [];
    const controls =
      'a[href], button, input, select, textarea, summary, [role="button"], [role="tab"]';
    for (const el of document.body.querySelectorAll<HTMLElement>(controls)) {
      const box = el.getBoundingClientRect();
      if (hidden(el) || box.width <= 2 || box.height <= 2) continue;
      let scroller: HTMLElement | null = null;
      let fixed = false;
      for (let up: HTMLElement | null = el; up && up !== document.body; up = up.parentElement) {
        const style = getComputedStyle(up);
        if (style.position === 'fixed') fixed = true;
        if (!scroller && up !== el && /auto|scroll/.test(style.overflowX)) scroller = up;
      }
      const area = scroller?.getBoundingClientRect();
      if (scroller && area && (box.right > area.right + 1 || box.left < area.left - 1))
        sideways.push(label(el));
      else if (box.right > usable + 1 || box.left < -1) outside.push(label(el));
      else if (fixed && !scroller && (box.bottom > innerHeight + 1 || box.top < -1))
        outside.push(label(el) + ' (fixed)');
    }

    const widths = [
      [15, 400],
      [14, 600],
      [26, 700],
    ].map(([size, weight]) => {
      const span = document.createElement('span');
      span.textContent = sentence;
      span.style.cssText = `position:absolute;white-space:nowrap;visibility:hidden;font-size:${size}px;font-weight:${weight}`;
      document.body.append(span);
      const width = span.getBoundingClientRect().width;
      span.remove();
      return Math.round(width * 10) / 10;
    });
    return {
      window: { width: innerWidth, height: innerHeight, scale: devicePixelRatio, usable },
      overflow: Math.max(0, root.scrollWidth - usable),
      family: getComputedStyle(document.body).fontFamily,
      widths,
      texts,
      cut,
      outside,
      sideways,
    };
  }, SENTENCE);
  return { ...seen, fonts: await fontsUsed(page) };
}

/** 한글이 든 요소를 실제로 그린 글꼴 (목록에 적힌 이름이 아니라 브라우저가 고른 것) */
async function fontsUsed(page: Page) {
  const session = await page.context().newCDPSession(page);
  const fonts: Record<string, number> = {};
  try {
    await session.send('DOM.enable');
    await session.send('CSS.enable');
    const { root } = await session.send('DOM.getDocument', { depth: 0 });
    const { nodeIds } = await session.send('DOM.querySelectorAll', {
      nodeId: root.nodeId,
      selector: 'h1, h2, h3, p, label, button, a, th, td, summary, strong, b, .mono',
    });
    for (const nodeId of nodeIds.slice(0, 160)) {
      const { fonts: used } = await session.send('CSS.getPlatformFontsForNode', { nodeId });
      for (const font of used)
        fonts[font.familyName] = (fonts[font.familyName] ?? 0) + font.glyphCount;
    }
  } finally {
    await session.detach();
  }
  return fonts;
}
