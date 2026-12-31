/**
 * 합격 취소의 두 경고: 사본이 합격 폴더에 남았거나, 수신처가 취소 통보를 받았는지 확인되지 않았다.
 * 불량 부품이 양품으로 나갈 수 있는 상태이므로 무엇을 보이고 언제 거두는지를 이 파일 하나가 정한다.
 *
 * 1. 경고를 실은 답은 쓰기이든 읽기이든 그 자리에 경고를 남긴다.
 * 2. 쓰기의 답은 경고를 거두지 않는다. 경고가 없는 답도 이상이 없다는 뜻이 아니다.
 * 3. 읽기는 그 범위에서 읽은 경고만 거둔다. 경고를 싣거나 다시 확인한 마지막 답이 도착한 뒤에 보낸 읽기여야 한다.
 *    그때 이미 가고 있던 읽기는 거두지 않는다. 늦게 온 답이 끝난 경고를 잠시 되살리는 일은 있어도 먼저 거두지는 않는다.
 * 4. 쓰기의 답은 같은 사진의 다른 검사에 남은 사본도 말할 수 있고, 어느 검사인지는 싣지 않는다. 그래서 쓰기가 남긴
 *    경고는 프로젝트 전체를 읽은 답(운영 현황)만 거둔다.
 * 5. 서버가 알 수 없다고 한 읽기(프로젝트 중지, 기록 유실)는 아무것도 거두지 않는다. 알 수 없다는 안내도 3과 같이
 *    그 답이 도착한 뒤에 보낸 읽기만 거둔다.
 */
export const WARNING_FIELDS = ['passCopyWarning', 'correctionWarning'] as const;
export type WarningField = (typeof WARNING_FIELDS)[number];
export type Warned = Partial<Record<WarningField, string | null>>;

/** 경고가 딸린 곳. 앞부분이 같으면 그 안에 있다. */
export const place = {
  project: (project: string) => project,
  run: (project: string, run: string) => `${project}/run/${run}`,
  photo: (project: string, run: string, photo: number) => `${project}/run/${run}/photo/${photo}`,
  lines: (project: string) => `${project}/line`,
  line: (project: string, decision: string) => `${project}/line/${decision}`,
  drift: (project: string) => `${project}/drift`,
};
const inside = (at: string, scope: string) => at === scope || at.startsWith(scope + '/');

export interface Withdrawal {
  field: WarningField;
  place: string;
  text: string;
  from: 'act' | 'read';
}
/** at: 경고를 싣거나 다시 확인한 마지막 답이 도착한 순번 */
type Kept = Withdrawal & { at: number };

export class WithdrawalBook {
  private clock = 0;
  private kept: Kept[] = [];
  private shown: readonly Withdrawal[] = [];
  /** 알 수 없다는 마지막 답이 도착한 순번 */
  private unsure = new Map<string, number>();
  private listeners = new Set<() => void>();

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };
  /** 보이는 것이 바뀔 때만 새 목록이다. */
  snapshot = () => this.shown;
  /** 마지막으로 읽은 답이 경고를 알 수 없는 상태였는가 */
  unknown = (project: string) => this.unsure.has(project);

  /** 읽기를 보내기 직전의 순번 */
  begin = () => ++this.clock;

  /** 쓰기의 답 */
  acted(at: string, answer: Warned | null | undefined) {
    if (this.keep(at, answer, 'act', ++this.clock)) this.changed();
  }

  /**
   * `began`에 보낸 읽기의 답. `known`이 거짓이면 경고가 없어도 거두지 않는다.
   * `named`는 답이 번호로 말한 사진의 경고이다. 답은 일부만 말할 수 있으므로 여기에 없는 사진은 거두지 않는다.
   */
  read(
    began: number,
    answers: readonly (readonly [string, Warned])[],
    known = true,
    named: readonly (readonly [string, Warned])[] = [],
  ) {
    const arrived = ++this.clock;
    let changed = false;
    for (const [scope, answer] of answers) {
      changed = this.keep(scope, answer, 'read', arrived) || changed;
      const whole = !scope.includes('/');
      if (whole) {
        const said = this.unsure.get(scope);
        if (!known) this.unsure.set(scope, arrived);
        else if (said !== undefined && said < began) this.unsure.delete(scope);
        changed = changed || this.unsure.has(scope) !== (said !== undefined);
      }
      const left = this.kept.filter((item) => {
        if (!inside(item.place, scope)) return true;
        if (answer[item.field]) {
          item.at = arrived;
          return true;
        }
        return !known || item.at >= began || (item.from === 'act' && !whole);
      });
      if (left.length === this.kept.length) continue;
      this.kept = left;
      changed = true;
    }
    for (const [at, answer] of named) changed = this.keep(at, answer, 'read', arrived) || changed;
    if (changed) this.changed();
  }

  private keep(at: string, answer: Warned | null | undefined, from: Kept['from'], time: number) {
    let changed = false;
    for (const field of WARNING_FIELDS) {
      const text = answer?.[field];
      if (!text) continue;
      const prior = this.kept.find((k) => k.field === field && k.place === at && k.from === from);
      if (!prior) this.kept = [...this.kept, { field, place: at, text, from, at: time }];
      else {
        prior.at = time;
        if (prior.text === text) continue;
        prior.text = text;
      }
      changed = true;
    }
    return changed;
  }

  private changed() {
    this.shown = this.kept.map(({ field, place, text, from }) => ({ field, place, text, from }));
    for (const listener of [...this.listeners]) listener();
  }
}

export interface Shown {
  /** 서버의 문장 그대로, 종류마다 한 번 */
  sentences: string[];
  /** 이 범위 안에서 사람이 방금 취소한 곳 (범위를 뺀 나머지 주소) */
  acts: string[];
  /** 이 범위 안에서 경고가 있는 곳 */
  places: string[];
}

/** 한 범위에서 보일 것. 그 안의 어느 한 곳에라도 경고가 있으면 범위에도 있다. */
export function shownAt(kept: readonly Withdrawal[], scope: string): Shown {
  const here = kept.filter((item) => inside(item.place, scope));
  const rest = (items: readonly Withdrawal[]) => [
    ...new Set(items.map((item) => item.place.slice(scope.length + 1)).filter(Boolean)),
  ];
  return {
    sentences: WARNING_FIELDS.flatMap(
      (field) => here.find((item) => item.field === field)?.text ?? [],
    ),
    acts: rest(here.filter((item) => item.from === 'act')),
    places: rest(here),
  };
}

/** 이 범위 밖에만 있는 종류의 경고. 범위 안에 같은 종류가 있으면 그 문장이 이미 말하므로 다시 적지 않는다. */
export function beyond(kept: readonly Withdrawal[], project: string, scope: string) {
  return WARNING_FIELDS.flatMap((field) => {
    const items = kept.filter((item) => item.field === field && inside(item.place, project));
    if (!items.length || items.some((item) => inside(item.place, scope))) return [];
    return [{ field, text: items[0]!.text }];
  });
}
