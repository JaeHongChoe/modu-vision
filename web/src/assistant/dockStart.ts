export const DOCK_KEY = 'mv-assistant-open';
/** 이 너비보다 좁으면 패널이 본문 위에 막과 함께 겹친다. 저장한 열림 상태를 따르지 않고 늘 닫힌 채 연다. */
const OVERLAY = 1180;

/**
 * 화면을 처음 열 때 도우미 패널을 열어 둘지. 스스로 열리지 않는다: 사용자가 연 채로 둔 적이 있을 때만 연다.
 * 패널은 본문에서 392px을 가져가므로, 도우미를 찾지 않은 사람의 작업 자리를 줄이지 않는다.
 */
export function dockStartsOpen(): boolean {
  if (typeof window === 'undefined' || window.innerWidth < OVERLAY) return false;
  try {
    return localStorage.getItem(DOCK_KEY) === '1';
  } catch {
    return false;
  }
}
