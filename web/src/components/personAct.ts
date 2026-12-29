/**
 * 사람의 동작 하나를 센다. 브라우저는 단추에서 Enter를 누르고 있으면 되풀이마다 click을 보내고, 두 번 클릭에도 click을
 * 두 번 보낸다. 그 click은 모두 한 동작이다: 새 동작은 키를 떼었다 다시 누르거나 포인터를 따로 누를 때 시작한다.
 */
export interface PersonAct {
  /** 누른 때 (performance.now와 같은 시계) */
  readonly at: number;
  /** 누른 키나 포인터를 떼었는가 */
  released: boolean;
  /** 실제로 누른 횟수 (두 번 클릭은 2, 누르고 있는 키의 되풀이는 세지 않는다) */
  presses: number;
}

/** 이 시간 안에 이어서 누른 포인터는 두 번 클릭의 뒷부분으로 본다 (터치와 느린 두 번 클릭 설정까지) */
export const DOUBLE_CLICK_MS = 500;
/** 두 번 클릭은 같은 자리를 누른다. 이보다 떨어진 곳은 다른 것을 누른 것이다 (화면 픽셀, 손가락의 흔들림까지) */
export const SAME_PLACE_PX = 24;

/** 누름과 뗌에서 지금 동작을 정한다. 창의 이벤트와 떼어 시험한다. */
export class ActTracker {
  current: PersonAct = { at: -Infinity, released: true, presses: 0 };
  private held = new Map<string, PersonAct>();
  /** 마지막으로 포인터를 누른 동작과 때 */
  private pointer: PersonAct | null = null;
  private pointerAt = -Infinity;
  private place = { x: 0, y: 0 };
  /** 마지막 click 뒤에 누른 것이 있는가. 없으면 화면 읽기 프로그램 등이 보낸 click이다. */
  private pressed = false;

  private start(at: number, input: string) {
    this.current = { at, released: false, presses: 1 };
    this.held.set(input, this.current);
  }
  keyDown(code: string, repeat: boolean, at: number) {
    this.pressed = true;
    if (!repeat) this.start(at, code);
  }
  pointerDown(clicks: number, at: number, place = this.place) {
    this.pressed = true;
    const near = Math.hypot(place.x - this.place.x, place.y - this.place.y) <= SAME_PLACE_PX;
    const soon = clicks > 1 || (near && at - this.pointerAt < DOUBLE_CLICK_MS);
    this.pointerAt = at;
    this.place = place;
    // 사이에 키를 눌렀으면 이어 누른 것이 아니다.
    if (soon && this.pointer === this.current) {
      this.current.presses += 1;
      return;
    }
    this.start(at, 'pointer');
    this.pointer = this.current;
  }
  up(input: string) {
    const act = this.held.get(input);
    if (act) act.released = true;
    this.held.delete(input);
  }
  /** 창을 떠나면 뗌이 오지 않는다 */
  releaseAll() {
    for (const input of [...this.held.keys()]) this.up(input);
  }
  click(clicks: number, at: number) {
    if (!this.pressed && clicks <= 1) this.current = { at, released: true, presses: 1 };
    this.pressed = false;
  }
}

const tracker = new ActTracker();
if (typeof window !== 'undefined') {
  const on = <K extends keyof WindowEventMap>(type: K, run: (e: WindowEventMap[K]) => void) =>
    window.addEventListener(type, run, { capture: true, passive: true });
  on('keydown', (e) => tracker.keyDown(e.code || e.key, e.repeat, e.timeStamp));
  on('keyup', (e) => tracker.up(e.code || e.key));
  on('mousedown', (e) =>
    tracker.pointerDown(e.detail, e.timeStamp, { x: e.clientX, y: e.clientY }),
  );
  on('mouseup', () => tracker.up('pointer'));
  on('click', (e) => tracker.click(e.detail, e.timeStamp));
  on('blur', () => tracker.releaseAll());
}

/**
 * 지금 누르고 있는 키의 되풀이를 뗄 때까지 버린다. 단추가 창이나 다른 단추를 열고 초점을 옮기면, 떼지 않은 Enter의
 * 되풀이가 새로 연 곳의 단추를 계속 누른다. 한 번의 누름은 한 번의 일이다.
 */
export function dropHeldKey() {
  const onKey = (e: KeyboardEvent) => {
    if (!e.repeat) return end();
    e.preventDefault();
    e.stopImmediatePropagation();
  };
  const end = () => {
    window.removeEventListener('keydown', onKey, true);
    window.removeEventListener('keyup', end, true);
    window.removeEventListener('blur', end);
  };
  window.addEventListener('keydown', onKey, true);
  window.addEventListener('keyup', end, true);
  window.addEventListener('blur', end);
}

/** 지금 처리하는 click이나 키가 속한 동작 */
export const personAct = (): PersonAct => tracker.current;
