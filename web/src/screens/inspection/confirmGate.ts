/**
 * 확정 입력 보호. 사람이 보지 않은 사진에 확정이 기록되지 않게 한다.
 *
 * - 사진이 다 그려져 화면에 보인 지 MIN_DWELL_MS(관리자는 더 길게만 정할 수 있다) 이상 지난 뒤의 입력만 받는다.
 * - 누르고 있어 반복되는 키는 받지 않고, 확정에 쓴 키는 뗀 뒤에야 다음 확정을 받는다.
 * - 입력은 누른 순간 화면에 있던 사진(번호와 기록 번호)에 묶인다. 적용할 때 사진이 바뀌었으면 버린다.
 * - 합격은 사진 칸 전체가 보인 지 같은 시간이 지난 뒤에만 받는다. 사진의 일부만 보인다는 이유로 불합격을 막지 않는다.
 *
 * 합격·불합격·종류 확정, 마우스·터치·단축키, 두 사람 확인의 동의·다른 의견이 모두 같은 문을 지난다.
 * 화면 상태(React)와 떨어진 순수 객체라 단위 시험으로 순서를 그대로 재현할 수 있다.
 */

/** 사진이 보인 뒤 확정을 받기까지의 최소 시간. 이보다 짧게 정할 수 없다. */
export const MIN_DWELL_MS = 400;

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
}

/** 입력을 받지 않은 이유. 화면은 'early'와 'part'만 안내한다(나머지는 조용히 버린다). */
export type Refusal = 'hidden' | 'part' | 'early' | 'repeat' | 'held' | 'moved';

/** 불합격으로만 기록되는 누름인가. 말하지 않으면 합격과 같은 조건으로 받는다. */
export interface Press {
  reject?: boolean;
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

  private admit(photo: string, { reject }: Press): Gate {
    if (!this.shown || this.shown.photo !== photo) return { ok: false, reason: 'hidden' };
    const seen = reject ? this.shown : this.full;
    if (!seen) return { ok: false, reason: 'part' };
    const visibleMs = Math.max(0, Math.floor(this.now() - seen.since));
    if (visibleMs < this.dwell) return { ok: false, reason: 'early' };
    const token = { photo, visibleMs };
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
    return this.admit(photo, kind);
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
    return this.admit(photo, kind);
  }

  /** 받은 입력을 적용하기 직전: 그사이 사진이 바뀌었거나, 합격인데 사진의 일부가 가려졌으면 버린다. */
  stillShown(token: ConfirmToken): boolean {
    const seen = this.inputs.get(token);
    return this.shown !== null && seen !== undefined && (seen === this.shown || seen === this.full);
  }
}

/** 사진 식별: 같은 번호라도 판정 기록이 바뀌면 다른 사진으로 본다. */
export function photoKey(rowId: number, revision: number): string {
  return `${rowId}@${revision}`;
}
