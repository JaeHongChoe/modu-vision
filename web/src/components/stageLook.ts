import { common, probePoints, type Box } from '../domain/stageView';

// 지금 이 순간 사진 보기 창에서 정말 드러나 있는 부분. 화면(DOM)을 읽는 일만 여기에 두고, 셈은 domain/stageView.ts가 한다.

/**
 * 사진 위로 온다고 이미 아는 것: 스크롤해도 위에 남는 머리와 운영 탭, 열린 메뉴, 도우미 칸과 좁은 창에서 그 막.
 * 찾을 때까지 기다리지 않고 처음부터 뺀다. 여기 없는 것은 점을 찍어 찾는다(findOver). data-over-photo는 포인터를
 * 받지 않아 점으로 찾을 수 없는 것과 아주 작은 것에 단다.
 */
const PAGE_OVER = 'header.top, .op-tabs, [role="menu"], [data-assistant-panel], .ap-scrim';
const OVER_PHOTO = `[data-over-photo], ${PAGE_OVER}`;
const DIALOG = '[role="dialog"], [role="alertdialog"]';

export interface Look {
  /** 드러난 부분 (보기 창 기준) */
  shown: Box;
  covers: Box[];
  /** 같은 값이면 그사이 드러난 부분이 달라지지 않았다 */
  key: string;
}

/** 점을 찍어 찾은 것의 기억 */
export interface Net {
  turn: number;
  found: Set<Element>;
}
export const newNet = (): Net => ({ turn: 0, found: new Set() });

const empty = (b: Box) => b.w <= 1 || b.h <= 1;

/** 지금 보기 창에서 드러난 부분과 그 위를 가린 것. 아무것도 볼 수 없으면 null */
export function lookAt(
  el: HTMLElement,
  e: IntersectionObserverEntry,
  own: readonly Box[],
  net: Net,
): Look | null {
  if (!e.isIntersecting || document.visibilityState !== 'visible') return null;
  const dialogs = document.querySelectorAll(DIALOG);
  const top = dialogs[dialogs.length - 1];
  if (top && !top.contains(el)) return null;
  const at = el.getBoundingClientRect();
  const local = (r: { left: number; top: number; width: number; height: number }): Box => ({
    x: r.left - at.left,
    y: r.top - at.top,
    w: r.width,
    h: r.height,
  });
  const boxOf = (n: Element) => local(n.getBoundingClientRect());

  const r = e.intersectionRect;
  let shown: Box = {
    x: r.left - e.boundingClientRect.left,
    y: r.top - e.boundingClientRect.top,
    w: r.width,
    h: r.height,
  };
  // 두 손가락으로 페이지를 키우면 창의 일부만 화면에 있다. 창(layout viewport)을 보는 관찰자는 이것을 모른다.
  const v = window.visualViewport;
  if (v)
    shown = common(
      shown,
      local({ left: v.offsetLeft, top: v.offsetTop, width: v.width, height: v.height }),
    );
  if (empty(shown)) return null;

  const within = el.closest(DIALOG);
  const over = [...document.querySelectorAll(OVER_PHOTO)].filter(
    (n) =>
      !n.contains(el) &&
      getComputedStyle(n).visibility !== 'hidden' &&
      // 창(dialog) 안의 사진은 페이지의 머리나 도우미 칸보다 위에 있다
      !(within && n.matches(PAGE_OVER) && !within.contains(n)),
  );
  const mine = el.parentElement?.querySelectorAll(':scope > .zs-float, .zs-notice > *') ?? [];
  const covers = [
    ...own,
    ...[...mine, ...over].map(boxOf).filter((b) => !empty(common(b, shown))),
    ...findOver(el, at, shown, boxOf, net),
  ];
  const key = [shown, ...covers]
    .map((b) => [b.x, b.y, b.w, b.h].map((n) => n.toFixed(1)).join(','))
    .join(';');
  return { shown, covers, key };
}

/**
 * 아무도 표시하지 않은 것을 찾는다: 드러난 부분에 점을 찍어, 맨 위에 있는 것이 사진 보기의 것이 아니면 그것의 자리를
 * 가려진 것으로 본다. 점은 셀 때마다 옮겨 찍고, 한 번 찾은 것은 사진 위를 떠날 때까지 기억한다.
 */
function findOver(
  el: HTMLElement,
  at: DOMRect,
  shown: Box,
  boxOf: (n: Element) => Box,
  net: Net,
): Box[] {
  const hit = (x: number, y: number) => document.elementFromPoint(at.left + x, at.top + y);
  /** 이것의 자리 가운데 사진과 겹친 곳을 세 점으로 물어, 한 점이라도 사진 보기가 맨 위가 아니면 덮고 있다 */
  const lies = (n: Element): Box | null => {
    const box = boxOf(n);
    const part = common(box, shown);
    if (empty(part)) return null;
    const over = [0.5, 0.2, 0.8].some(
      (k) => !el.contains(hit(part.x + part.w * k, part.y + part.h * k)),
    );
    return over ? box : null;
  };
  const covers: Box[] = [];
  for (const n of net.found) {
    const box = n.isConnected ? lies(n) : null;
    if (box) covers.push(box);
    else net.found.delete(n);
  }
  const tried = new Set<Element>(net.found);
  for (const p of probePoints(shown, net.turn)) {
    const top = hit(p.x, p.y);
    if (top && el.contains(top)) continue;
    if (!top || top.contains(el)) {
      // 사진 보기를 담은 것이 맨 위다: 무엇에 가렸는지 모르므로 그 점의 둘레만 뺀다
      covers.push({ x: p.x - 16, y: p.y - 16, w: 32, h: 32 });
      continue;
    }
    // 찾은 것과, 그것을 담아 자리를 잡고 뜬 것(메뉴의 항목이면 메뉴 전체)까지
    for (let n: Element | null = top; n && !n.contains(el); n = n.parentElement) {
      if (tried.has(n)) continue;
      tried.add(n);
      if (n !== top && getComputedStyle(n).position === 'static') continue;
      const box = n === top ? boxOf(n) : lies(n);
      if (!box) continue;
      net.found.add(n);
      covers.push(box);
    }
  }
  net.turn += 1;
  return covers;
}
