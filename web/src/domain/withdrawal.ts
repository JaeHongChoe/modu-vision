/**
 * 합격 취소의 두 경고: 사본이 합격 폴더에 남았거나, 수신처가 취소 통보를 받았는지 확인되지 않았다.
 * 불량 부품이 양품으로 나갈 수 있는 상태이므로 무엇을 보이고 언제 거두는지를 이 파일 하나가 정한다.
 *
 * 1. 경고를 실은 답은 쓰기이든 읽기이든 그 자리에 경고를 남긴다.
 * 2. 쓰기의 답은 경고를 거두지 않는다. 경고가 없는 답도 이상이 없다는 뜻이 아니다.
 * 3. 경고를 거둘 수 있는 답은 `read`의 `may` 한 곳이 정한다. 서버가 알 수 있다고 한 답이어야 하고(프로젝트 중지와 기록
 *    유실의 답은 아니다), 경고를 싣거나 다시 확인한 마지막 답이 도착한 뒤에 보낸 읽기여야 한다. 늦게 온 답이 끝난 경고를
 *    잠시 되살리는 일은 있어도 먼저 거두지는 않는다.
 * 4. 쓰기가 남긴 경고는 그 순간의 말이다. 쓰기의 답은 같은 사진의 다른 검사에 남은 사본도 말할 수 있고 어느 검사인지는
 *    싣지 않으므로, 프로젝트 전체를 읽은 답(운영 현황)만 거둔다. 그 가운데 사본의 표시는 사본의 목록을 끝까지 실은 답에 그
 *    사진이 어떤 상태로도 없을 때만 거둔다. 프로젝트의 경고가 없는 답이라도 목록에 그 사진이 있으면 남는다.
 * 5. 읽은 경고는 그 종류의 경고를 싣지 않은 답이 거둔다. 사본의 경고는 끝까지 실은 목록에 그 검사나 사진이 없어도 거둔다.
 *    취소 통보의 경고에는 목록이 없어, 다른 사진의 통보가 남아 있으면 통보가 끝난 사진의 표시도 남을 수 있다.
 *    수와 목록이 서로 맞지 않는 답은 확인할 수 없으므로 쓰기가 남긴 것이든 읽은 것이든 사본의 표시를 거두지 않는다.
 * 6. 알 수 없다는 안내도 그 답이 도착한 뒤에 보낸, 알 수 있다고 한 읽기만 거둔다.
 * 7. 프로젝트의 사본 수는 그 수를 말한 답이 세지 않은 사본의 경고가 더 있으면 지금의 수가 아니다.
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
/**
 * at: 경고를 싣거나 다시 확인한 마지막 답이 도착한 순번.
 * since: 경고가 이곳에 처음 생긴 순번. 쓰기의 답은 올 때마다 새 일이다.
 */
type Kept = Withdrawal & { at: number; since: number };
/** 프로젝트를 읽은 마지막 답의 사본 수, 그 답을 물은 순번, 답이 번호로 말한 사진 */
type Counted = { count: number; began: number; named: readonly string[] };

export class WithdrawalBook {
  private clock = 0;
  private kept: Kept[] = [];
  private shown: readonly Withdrawal[] = [];
  /** 알 수 없다는 마지막 답이 도착한 순번 */
  private unsure = new Map<string, number>();
  private counted = new Map<string, Counted>();
  private listeners = new Set<() => void>();

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };
  /** 보이는 것이 바뀔 때만 새 목록이다. */
  snapshot = () => this.shown;
  /** 마지막으로 읽은 답이 경고를 알 수 없는 상태였는가 */
  unknown = (project: string) => this.unsure.has(project);

  /**
   * 마지막 답의 사본 수에 들지 않은 사본의 경고 가운데 가장 늦게 생긴 것의 순번. 없거나 아직 센 답이 없으면 0이다.
   * 그 답을 물은 뒤에 생겼고, 그 답이 번호로 말하지도 않은 경고이다. 쓰기의 경고는 번호가 같아도 새 일로 본다.
   */
  uncounted = (project: string) => {
    const last = this.counted.get(project);
    if (!last) return 0;
    return this.kept.reduce(
      (newest, { field, place: at, from, since }) =>
        field === 'passCopyWarning' &&
        at !== project &&
        inside(at, project) &&
        since > last.began &&
        !(from === 'read' && last.named.some((one) => inside(one, at)))
          ? Math.max(newest, since)
          : newest,
      0,
    );
  };
  /** 프로젝트의 합격 폴더에 남은 사본의 수. null이면 새로 생긴 경고가 있어 다시 세는 중이다. */
  copies = (project: string): number | null =>
    this.uncounted(project) ? null : (this.counted.get(project)?.count ?? 0);

  /** 읽기를 보내기 직전의 순번 */
  begin = () => ++this.clock;

  /** 쓰기의 답 */
  acted(at: string, answer: Warned | null | undefined) {
    if (this.keep(at, answer, 'act', ++this.clock)) this.changed();
  }

  /**
   * `began`에 보낸 읽기의 답. `known`이 거짓이면 경고가 없어도 거두지 않는다.
   * `named`는 답이 번호로 말한 사진의 경고이다. 답은 일부만 말할 수 있으므로 여기에 없는 사진은 거두지 않는다.
   * `listed`는 사본의 목록을 끝까지 실은 답에만 있고, 그 목록에 어떤 상태로든 적힌 사진들이다.
   * `copies`는 프로젝트의 사본 수이다. `clear`가 거짓이면 수와 목록이 맞지 않아 사본의 표시를 거두지 않는다.
   */
  read(
    began: number,
    answers: readonly (readonly [string, Warned])[],
    known = true,
    named: readonly (readonly [string, Warned])[] = [],
    listed: readonly string[] | null = null,
    copies: { count: number; clear: boolean } = { count: 0, clear: true },
  ) {
    const arrived = ++this.clock;
    let changed = false;
    for (const [scope, answer] of answers) {
      changed = this.keep(scope, answer, 'read', arrived) || changed;
      const whole = !scope.includes('/');
      const before = whole ? this.copies(scope) : null;
      if (whole) {
        this.counted.set(scope, { count: copies.count, began, named: named.map(([at]) => at) });
        changed = changed || this.copies(scope) !== before;
        const said = this.unsure.get(scope);
        if (!known) this.unsure.set(scope, arrived);
        else if (said !== undefined && said < began) this.unsure.delete(scope);
        changed = changed || this.unsure.has(scope) !== (said !== undefined);
      }
      const left = this.kept.filter((item) => {
        if (!inside(item.place, scope)) return true;
        const copyOfAct = item.from === 'act' && item.field === 'passCopyWarning';
        const complete = listed !== null;
        const may =
          known &&
          item.at < began &&
          (item.from === 'read' || whole) &&
          (complete || !copyOfAct) &&
          (copies.clear || item.field !== 'passCopyWarning');
        const onList =
          complete && item.field === 'passCopyWarning' && item.place.startsWith(scope + '/run/')
            ? listed.some((at) => inside(at, item.place))
            : null;
        const said = Boolean(answer[item.field]);
        const holds = onList === null ? said : onList && (said || copyOfAct);
        if (holds) item.at = arrived;
        return holds || !may;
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
      if (!prior)
        this.kept = [...this.kept, { field, place: at, text, from, at: time, since: time }];
      else {
        prior.at = time;
        if (from === 'act') prior.since = time;
        else if (prior.text === text) continue;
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
  /** 이 범위의 경고가 모두 쓰기의 답에서 왔으면 그 종류. 서버가 이 범위에 남았다고 말한 적은 없다. */
  onlyActs: WarningField[] | null;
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
    onlyActs: here.some((item) => item.from === 'read')
      ? null
      : WARNING_FIELDS.filter((field) => here.some((item) => item.field === field)),
  };
}
