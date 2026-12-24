import { isEditable } from './sync';

/**
 * 사용자가 지금 화면에서 일하는 중인가. 도우미가 화면을 옮기거나 초점을 건드려도 되는지 판단하는 근거다.
 * 패널 안의 조작은 세지 않는다 (패널을 쓰는 것은 방해받는 일이 아니다).
 */
const PANEL = '[data-assistant-panel]';
let lastInput = 0;
let installed = false;
const WINDOW_MS = 4000;

function inside(target: EventTarget | null): boolean {
  return target instanceof Element && target.closest(PANEL) !== null;
}

/**
 * 도우미 안에서 일어난 입력인가. 처리하는 동안 누른 단추가 화면에서 사라져도 누른 순간의 자리로 답한다.
 * 도우미가 연 큰 사진은 화면 전체를 덮는 창이므로 패널 안이 아니다. 그 창의 키는 그 창이 받는다.
 */
export function inPanel(e: Event): boolean {
  return e.composedPath().some((node) => node instanceof Element && node.matches(PANEL));
}

/**
 * 도우미 안에서 누른 키는 도우미의 것이다. 화면의 키 처리는 `window`나 `document`에서 듣는다. 도우미의 처리가 끝난
 * 뒤(React는 그 아래에서 듣는다) 여기서 멈추므로 화면마다 따로 묻지 않는다. 화면보다 먼저 받으려고 capture로 듣는
 * 처리는 `inPanel`을 직접 묻는다. 뗀 키는 막지 않는다: 화면에서 누르고 도우미에서 뗀 키도 화면이 뗀 것으로 알아야 한다.
 * 처리마다의 답은 activity.test.ts의 표에 있다.
 */
function keepKeys(e: KeyboardEvent) {
  if (inPanel(e)) e.stopPropagation();
}

function install() {
  if (installed || typeof document === 'undefined') return;
  installed = true;
  const mark = (e: Event) => {
    if (!inPanel(e)) lastInput = Date.now();
  };
  document.addEventListener('keydown', mark, true);
  document.addEventListener('pointerdown', mark, true);
  document.body.addEventListener('keydown', keepKeys);
}

export function watchActivity(): void {
  install();
}

export function userIsBusy(now = Date.now()): boolean {
  const active = typeof document === 'undefined' ? null : document.activeElement;
  if (active && !inside(active) && isEditable(active)) return true;
  return now - lastInput < WINDOW_MS;
}
