import { common, PROBE_TURNS, probeGap, probePoints, rowsOf, type Box } from '../domain/stageView';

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
  /**
   * covers 가운데 점을 찍어 이번에 새로 찾은 것. 앞서 셀 때에도 있었을 수 있다.
   * 표시된 것 안에 든 것(열린 메뉴의 항목)은 넣지 않는다: 표시된 것은 나타난 때부터 뺐다.
   */
  fresh: Box[];
  /** 같은 값이면 그사이 드러난 부분이 달라지지 않았다 */
  key: string;
}

/** 점을 찍어 찾은 것의 기억 */
export interface Net {
  turn: number;
  found: Set<Element>;
  /**
   * 가려졌는데 찾은 것의 상자에 들지 않는 점 (보기 창 기준). 가려져 있는 동안 셀 때마다 그 점을 다시 묻는다.
   * 지금의 드러난 부분(shown)에 놓는 점만 담으므로, 점이 한 바퀴 도는 동안에 묻는 수를 넘지 않는다.
   */
  places: Map<string, { x: number; y: number }>;
  shown: string;
  /** 이 횟수까지는 드러난 부분을 모두 가려진 것으로 본다 */
  allUntil: number;
}
export const newNet = (): Net => ({
  turn: 0,
  found: new Set(),
  places: new Map(),
  shown: '',
  allUntil: 0,
});

const empty = (b: Box) => b.w <= 1 || b.h <= 1;
const holds = (b: Box, p: { x: number; y: number }) =>
  p.x >= b.x && p.x <= b.x + b.w && p.y >= b.y && p.y <= b.y + b.h;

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
  const known = [...own, ...[...mine, ...over].map(boxOf).filter((b) => !empty(common(b, shown)))];
  const { still, fresh } = findOver(el, at, shown, boxOf, net);
  const covers = [...known, ...still, ...fresh];
  const key = [shown, ...covers]
    .map((b) => [b.x, b.y, b.w, b.h].map((n) => n.toFixed(1)).join(','))
    .join(';');
  const marked = (b: Box) =>
    known.some((k) => holds(k, b) && holds(k, { x: b.x + b.w, y: b.y + b.h }));
  return { shown, covers, fresh: fresh.filter((b) => !marked(b)), key };
}

/**
 * 아무도 표시하지 않은 것을 찾는다: 드러난 부분에 점을 찍어, 맨 위에 있는 것이 사진 보기의 것이 아니면 그것의 자리를
 * 가려진 것으로 본다. 점은 셀 때마다 옮겨 찍고, 한 번 찾은 것은 사진 위를 떠날 때까지 기억한다.
 *
 * 찾은 것의 상자에 그 점이 들지 않을 수 있다: ::after로 그린 것, 상자 밖으로 흐른 글, 크기 없는 자리에 단 shadow root.
 * 그때는 어디까지 가렸는지 모르므로 그 점의 둘레를 점 사이의 거리만큼 빼고, 그 점을 기억한다. 먼저 찾은 점의 둘레 안에 든
 * 점도 빠짐없이 기억한다: 가려진 곳은 그 둘레 끝을 지나 이어질 수 있다. 드러난 부분이 달라지면 점의 자리도 모두 달라지므로,
 * 그런 것이 덮고 있었으면 새 자리의 점을 한 바퀴 다 물을 때까지 전체를 가려진 것으로 본다.
 */
function findOver(
  el: HTMLElement,
  at: DOMRect,
  shown: Box,
  boxOf: (n: Element) => Box,
  net: Net,
): { still: Box[]; fresh: Box[] } {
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
  /** 찾은 것들의 상자 */
  const boxes: Box[] = [];
  const fresh: Box[] = [];
  for (const n of net.found) {
    const box = n.isConnected ? lies(n) : null;
    if (box) boxes.push(box);
    else net.found.delete(n);
  }
  const gap = probeGap(shown);
  const around = (p: { x: number; y: number }): Box => ({
    x: p.x - gap.w / 2,
    y: p.y - gap.h / 2,
    w: gap.w,
    h: gap.h,
  });
  const now = [shown.x, shown.y, shown.w, shown.h].join();
  if (net.shown !== now) {
    if (net.places.size > 0 || net.turn < net.allUntil) net.allUntil = net.turn + PROBE_TURNS;
    net.places.clear();
    net.shown = now;
  }
  for (const [key, p] of net.places) if (el.contains(hit(p.x, p.y))) net.places.delete(key);
  const still = [...boxes, ...rowsOf([...net.places.values()].map(around))];
  if (net.turn < net.allUntil) still.push(shown);
  const late: Box[] = [];
  const tried = new Set<Element>(net.found);
  for (const p of probePoints(shown, net.turn)) {
    const top = hit(p.x, p.y);
    if (top && el.contains(top)) continue;
    // 찾은 것과, 그것을 담아 자리를 잡고 뜬 것(메뉴의 항목이면 메뉴 전체)까지. 사진 보기를 담은 것은 빼지 않는다.
    for (let n: Element | null = top; n && !n.contains(el); n = n.parentElement) {
      if (tried.has(n)) continue;
      tried.add(n);
      if (n !== top && getComputedStyle(n).position === 'static') continue;
      const box = n === top ? boxOf(n) : lies(n);
      if (!box) continue;
      net.found.add(n);
      boxes.push(box);
      fresh.push(box);
    }
    const key = `${p.x},${p.y}`;
    if (net.places.has(key) || boxes.some((b) => holds(b, p))) continue;
    net.places.set(key, p);
    late.push(around(p));
  }
  net.turn += 1;
  return { still, fresh: [...fresh, ...rowsOf(late)] };
}
