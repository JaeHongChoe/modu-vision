/**
 * 확정 입력 보호. 사람이 보지 않은 사진에 확정이 기록되지 않게 한다.
 *
 * - 사진이 다 그려져 화면에 보인 지 MIN_DWELL_MS(관리자는 더 길게만 정할 수 있다) 이상 지난 뒤의 입력만 받는다.
 * - 누르고 있어 반복되는 키는 받지 않고, 확정에 쓴 키는 뗀 뒤에야 다음 확정을 받는다.
 * - 입력은 누른 순간 화면에 있던 사진(번호와 기록 번호)에 묶인다. 적용할 때 사진이 바뀌었으면 버린다.
 * - 합격은 사진 칸 전체가 보인 지 같은 시간이 지난 뒤에만 받는다. 사진의 일부만 보인다는 이유로 불합격을 막지 않는다.
 *
 * - 포인터로 기록하거나 되돌린 바로 그 자리에서, 포인터를 옮기지 않은 채 다른 단추를 누르면 받지 않는다 (LastAct).
 *
 * 합격·불합격·종류 확정, 마우스·터치·단축키, 두 사람 확인의 동의·다른 의견이 모두 같은 문을 지난다.
 * 화면 상태(React)와 떨어진 순수 객체라 단위 시험으로 순서를 그대로 재현할 수 있다.
 */

/** 사진이 보인 뒤 확정을 받기까지의 최소 시간. 이보다 짧게 정할 수 없다. */
export const MIN_DWELL_MS = 400;

/** 화면에 나온 물음이나 안내를 읽었다고 보기까지의 시간 (ms) */
export const QUESTION_READ_MS = 1000;

/** 마우스·펜이 이보다 멀리 가면 앞서 누른 자리를 떠난 것이다 (화면 픽셀) */
export const STAY_PX = 8;
/** 터치는 이 거리 안을 다시 누르면 같은 자리다 (화면 픽셀, 손가락의 흔들림까지) */
export const TOUCH_PLACE_PX = 24;

/** 관리자가 정한 값. 최소값보다 짧거나 숫자가 아니면 최소값을 쓴다. */
export function dwellFor(configured: number | null | undefined): number {
  return typeof configured === 'number' && Number.isFinite(configured)
    ? Math.max(MIN_DWELL_MS, Math.round(configured))
    : MIN_DWELL_MS;
}

/** 확정 입력이 묶인 사진과 그 사진이 보인 시간 */
export interface ConfirmToken {
  /** 사진 식별(행 번호와 기록 번호) */
  photo: string;
  /** 입력을 시작한 순간까지 사진이 보인 시간 (ms) */
  visibleMs: number;
  /**
   * 한 번 더 확인하는 합격을 기록할 수 있는 누름인가: Enter 키와 단추의 누름. 합격·동의의 글자 키는 아니다. 박자를
   * 타고 같은 키를 두 번 누른 것은 다시 본 것이 아니다.
   */
  confirms: boolean;
}

/** 단추를 누르는 키. 글자 키와 달리 한 번 더 확인하는 합격을 기록한다. */
const PRESSES_BUTTON = /^(Enter|NumpadEnter|Space| )$/;

/** 입력을 받지 않은 이유. 화면은 'early'와 'part'만 안내한다(나머지는 조용히 버린다). */
export type Refusal = 'hidden' | 'part' | 'early' | 'repeat' | 'held' | 'moved';

/** 불합격으로만 기록되는 누름인가. 말하지 않으면 합격과 같은 조건으로 받는다. */
export interface Press {
  reject?: boolean;
}

/**
 * 이 창에서 마지막으로 기록하거나 되돌린 일과 그 누름의 자리. 확정하면 다음 사진이 열리고, 앞 단추가 있던 자리에 다른
 * 단추가 놓일 수 있다. 다음 세 가지가 모두 맞으면 그 누름을 받지 않는다:
 *
 * 1. 마지막으로 기록하거나 되돌린 일을 포인터(마우스·펜·터치)로 했다.
 * 2. 포인터가 그 자리를 떠나지 않았다: 마우스·펜은 STAY_PX를 넘게 옮기지 않았고, 터치는 TOUCH_PLACE_PX 안을 눌렀다.
 * 3. 지금 누른 단추가 다른 일이다 (다른 판정, 다른 종류, 마감·이견 정리·되돌리기 같은 다른 단추).
 *
 * 마우스와 펜은 옮겨야만 풀린다: 시간이 지나거나 여러 번 눌러도 풀리지 않는다. 터치는 옮길 것이 없으므로 안내가
 * QUESTION_READ_MS 동안 보인 뒤의 누름을 받는다. 키와 보조 기술의 누름에는 자리가 없으므로 해당하지 않는다.
 * 한 번 더 누르기를 기다리게 한 첫 누름은 기록이 아니다.
 */
export class LastAct {
  /** 마지막으로 누른 포인터의 자리. left: 그 뒤에 그 자리를 떠났다 */
  private pointer: { type: string; x: number; y: number; left: boolean } | null = null;
  /** 지금 처리하는 입력이 포인터의 누름인가 */
  private pointed = false;
  /** read: 이 사진에서 안내를 읽은 뒤 받은 터치의 일. 기록한 일(act)과 함께 이 자리에서 받는다 */
  private last: {
    act: string;
    read: Set<string>;
    press: NonNullable<LastAct['pointer']>;
  } | null = null;
  /** 받지 않았다는 안내가 보이기 시작한 때 */
  private said: number | null = null;

  constructor(private readonly now: () => number = () => performance.now()) {}

  down(type: string, x: number, y: number) {
    this.move(type, x, y);
    this.pointer = { type, x, y, left: false };
    this.pointed = true;
  }

  move(type: string, x: number, y: number) {
    if (type === 'touch') return;
    for (const press of [this.pointer, this.last?.press])
      if (press && Math.hypot(x - press.x, y - press.y) > STAY_PX) press.left = true;
  }

  key() {
    this.pointed = false;
  }

  /** click의 detail은 키와 보조 기술이 보낸 누름에서 0이다. */
  click(detail: number) {
    this.pointed = detail > 0;
  }

  /** act를 기록했거나 되돌렸다. */
  acted(act: string) {
    this.last = this.pointed && this.pointer ? { act, read: new Set(), press: this.pointer } : null;
  }

  /** 다른 사진이 열렸다: 앞 사진에서 안내를 읽고 받은 터치는 잊고, 마지막으로 기록한 일의 자리만 남긴다. */
  turned() {
    this.last?.read.clear();
  }

  /** 받지 않았다는 안내가 보이기 시작했거나 사라졌다. */
  shown(on: boolean) {
    this.said = on ? (this.said ?? this.now()) : null;
  }

  /** 지금의 누름을 act로 받지 않으면 누른 포인터의 종류, 받으면 null */
  refuses(act: string): 'mouse' | 'touch' | null {
    const { last, pointer } = this;
    if (!this.pointed || !pointer || !last) return null;
    if (last.act === act || last.read.has(act)) return null;
    if (pointer.type !== 'touch') return last.press.left ? null : 'mouse';
    if (Math.hypot(pointer.x - last.press.x, pointer.y - last.press.y) > TOUCH_PLACE_PX)
      return null;
    if (this.said === null || this.now() - this.said < QUESTION_READ_MS) return 'touch';
    // 안내를 읽고 누른 단추다: 이 사진에서는 한 번 더 눌러야 하는 합격의 두 번째 누름도 받는다.
    last.read.add(act);
    return null;
  }
}

export type Gate = { ok: true; token: ConfirmToken } | { ok: false; reason: Refusal };

export class ConfirmGate {
  private shown: { photo: string; since: number } | null = null;
  /** 사진 칸 전체가 보이기 시작한 때. 일부라도 가려지면 비운다. */
  private full: { since: number } | null = null;
  private readonly held = new Set<string>();
  private readonly inputs = new WeakMap<ConfirmToken, object>();
  private dwell: number;

  constructor(
    dwell: number = MIN_DWELL_MS,
    private readonly now: () => number = () => performance.now(),
  ) {
    this.dwell = dwellFor(dwell);
  }

  setDwell(ms: number | null | undefined) {
    this.dwell = dwellFor(ms);
  }

  get dwellMs() {
    return this.dwell;
  }

  /**
   * 지금 화면에 다 그려져 보이는 사진. 같은 사진을 다시 알리면 처음 보인 시각을 유지한다.
   * whole은 사진 칸 전체가 보이는지다: 일부만 보이면 불합격만 받는다.
   */
  show(photo: string, whole = true) {
    if (this.shown?.photo !== photo) {
      this.shown = { photo, since: this.now() };
      this.full = null;
    }
    this.whole(whole);
  }

  /** 사진이 바뀌는 중이거나 화면이 가려졌다. */
  hide() {
    this.shown = null;
    this.full = null;
  }

  /** 사진 칸 전체가 화면에 보이는가. 다시 다 보이면 처음부터 잰다. */
  whole(on: boolean) {
    if (!on || !this.shown) this.full = null;
    else this.full ??= { since: this.now() };
  }

  /** 지금 보이는 사진 (없으면 null) */
  get current(): string | null {
    return this.shown?.photo ?? null;
  }

  private admit(photo: string, { reject }: Press, confirms: boolean): Gate {
    if (!this.shown || this.shown.photo !== photo) return { ok: false, reason: 'hidden' };
    const seen = reject ? this.shown : this.full;
    if (!seen) return { ok: false, reason: 'part' };
    const visibleMs = Math.max(0, Math.floor(this.now() - seen.since));
    if (visibleMs < this.dwell) return { ok: false, reason: 'early' };
    const token = { photo, visibleMs, confirms };
    this.inputs.set(token, seen);
    return { ok: true, token };
  }

  /**
   * 확정 키를 눌렀다. code는 물리 키(KeyboardEvent.code), photo는 그 키가 적용될 사진이다.
   * 반복 입력, 아직 떼지 않은 확정 키가 있을 때의 입력, 사진이 보인 지 짧은 입력은 받지 않는다.
   */
  press(code: string, repeat: boolean, photo: string, kind: Press = {}): Gate {
    if (repeat) return { ok: false, reason: 'repeat' };
    const busy = this.held.size > 0;
    this.held.add(code);
    if (busy) return { ok: false, reason: 'held' };
    return this.admit(photo, kind, PRESSES_BUTTON.test(code));
  }

  /** 키를 뗐다. */
  release(code: string) {
    this.held.delete(code);
  }

  /** 창이 초점을 잃으면 뗀 것을 알 수 없으므로 모두 뗀 것으로 본다 (다음 입력은 다시 시간을 잰다). */
  releaseAll() {
    this.held.clear();
  }

  /** 마우스·터치로 확정 단추를 누르기 시작했다. 확정 키를 누르고 있으면 받지 않는다. */
  point(photo: string, kind: Press = {}): Gate {
    if (this.held.size > 0) return { ok: false, reason: 'held' };
    return this.admit(photo, kind, true);
  }

  /** 받은 입력을 적용하기 직전: 그사이 사진이 바뀌었거나, 합격인데 사진의 일부가 가려졌으면 버린다. */
  stillShown(token: ConfirmToken): boolean {
    const seen = this.inputs.get(token);
    return this.shown !== null && seen !== undefined && (seen === this.shown || seen === this.full);
  }
}

/**
 * 받지 않은 이른 누름의 안내를 사진이 열린 뒤에도 두는가. 앞 사진을 떠날 때는 지우고, 다음 사진을 그리는 동안(null)의
 * 누름은 그 사진이 나온 뒤에도 말한다.
 */
export const keepsEarly = (left: string | null, opened: string | null): boolean =>
  left === null || left === opened;

/** 사진 식별: 같은 번호라도 판정 기록이 바뀌면 다른 사진으로 본다. */
export function photoKey(rowId: number, revision: number): string {
  return `${rowId}@${revision}`;
}
