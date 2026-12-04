import { isEditable } from './sync';

/**
 * 사용자가 지금 화면에서 일하는 중인가. 도우미가 화면을 옮기거나 초점을 건드려도 되는지 판단하는 근거다.
 * 패널 안의 조작은 세지 않는다 (패널을 쓰는 것은 방해받는 일이 아니다).
 */
let lastInput = 0;
let installed = false;
const WINDOW_MS = 4000;

function inPanel(target: EventTarget | null): boolean {
  return target instanceof Element && target.closest('[data-assistant-panel]') !== null;
}

function install() {
  if (installed || typeof document === 'undefined') return;
  installed = true;
  const mark = (e: Event) => {
    if (!inPanel(e.target)) lastInput = Date.now();
  };
  document.addEventListener('keydown', mark, true);
  document.addEventListener('pointerdown', mark, true);
}

export function watchActivity(): void {
  install();
}

export function userIsBusy(now = Date.now()): boolean {
  const active = typeof document === 'undefined' ? null : document.activeElement;
  if (active && !inPanel(active) && isEditable(active)) return true;
  return now - lastInput < WINDOW_MS;
}
