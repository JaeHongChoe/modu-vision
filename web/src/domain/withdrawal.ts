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
 *    싣지 않으므로, 프로젝트 전체를 읽은 답(운영 현황)만 거둔다.
 * 5. 사본의 표시는 종류로 거둔다. 한 종류의 행이 그 종류의 수만큼 실려 있으면, 다음 쪽이 있어도 그 종류에 없는 사진은 그
 *    종류가 아니다. 읽은 표시는 합격 폴더에 남은 사본이 모두 실린 답에 그 사진이 없으면 거두고, 쓰기의 표시는 사람이 볼 다른
 *    종류까지 모두 실린 답에 없으면 거둔다. 사진을 목록과 맞출 수 없는 쓰기(라인 사진, 양품 감시)의 표시는 그 종류의 수가
 *    모두 0인 답이 거둔다. 취소 통보의 경고에는 목록이 없어 그 경고를 싣지 않은 답이 모두 거둔다.
 *    수와 목록이 서로 맞지 않는 답은 사본의 것이든 통보의 것이든 어떤 표시도 거두지 않는다.
 * 6. 알 수 없다는 안내도 그 답이 도착한 뒤에 보낸, 알 수 있다고 한 읽기만 거둔다.
 * 7. 프로젝트의 사본 수는 이 창이 아는 것보다 적게 말하지 않는다. 답의 수와 목록이 맞지 않거나, 답이 세지 않은 사본의 경고가
 *    새로 생겼거나, 답이 적은 사본과 아직 표시가 있는 다른 사진을 합하면 그 수보다 많을 때는 모르는 것으로 한다. 표시를 붙들
 *    수 있는 다른 종류가 있으면 제목에는 수를 적지 않는다. 그 수에 들지 않는 사진에도 표시가 있기 때문이다.
 */
export const WARNING_FIELDS = ['passCopyWarning', 'correctionWarning'] as const;
export type WarningField = (typeof WARNING_FIELDS)[number];
export type Warned = Partial<Record<WarningField, string | null>>;

/** 경고가 딸린 곳. 앞부분이 같으면 그 안에 있다. */
export const place = {
  project: (project: string) => project,
  runs: (project: string) => `${project}/run`,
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
/** 프로젝트를 읽은 답이 사본에 대해 말한 것 */
export interface Copies {
  /** 합격 폴더에 남은 사본의 수. 말하지 않았으면 null */
  count: number | null;
  /** 답의 수와 목록이 서로 맞는가 */
  clear: boolean;
  /** 그 수에 든다고 적힌 사본의 사진과, 그 사본이 모두 실렸는가 */
  inPass: readonly string[];
  passSettled: boolean;
  /** 방금 취소한 사진의 표시를 붙드는 다른 종류의 사진, 그 종류들의 행이 모두 실렸는가, 그 종류들의 수의 합 */
  others: readonly string[];
  othersSettled: boolean;
  otherCount: number;
}
/** 프로젝트를 읽은 마지막 답과 그 답을 물은 순번 */
type Counted = Copies & { began: number };

/** 프로젝트를 읽은 답이 그 안의 사본 표시를 붙드는가 (위의 5) */
function holding(copies: Copies, project: string, item: Withdrawal) {
  const act = item.from === 'act';
  if (!inside(item.place, place.runs(project)))
    return copies.count !== 0 || !copies.othersSettled || copies.otherCount > 0;
  const on = (photos: readonly string[]) => photos.some((at) => inside(at, item.place));
  return (
    !copies.passSettled ||
    on(copies.inPass) ||
    (act && (!copies.othersSettled || on(copies.others)))
  );
}

export class WithdrawalBook {
  private clock = 0;
  private kept: Kept[] = [];
  private shown: readonly Withdrawal[] = [];
  /** 알 수 없다는 마지막 답이 도착한 순번 */
  private unsure = new Map<string, number>();
  private counted = new Map<string, Counted>();
  /** 수와 목록이 맞지 않는 답이 잇달아 온 횟수 */
  private unclear = new Map<string, number>();
  /** 마지막 수를 믿을 수 없게 된 때의 순번. 믿을 수 있게 될 때까지 그대로이므로 바로 다시 묻는 것은 한 번이다. */
  private doubted = new Map<string, number>();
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
        !(from === 'read' && last.inPass.some((one) => inside(one, at)))
          ? Math.max(newest, since)
          : newest,
      0,
    );
  };
  /**
   * 합격 폴더에 남은 사본의 수를 말해도 되는지를 정하는 한 곳. 그 수를 적는 모든 문장이 답의 수를 직접 읽지 않고 이것이나
   * 이것을 쓰는 `copies`를 묻는다. null이면 마지막 답의 수를 지금의 수로 말할 수 없어 다시 세는 중이고, 0이면 남은 사본이
   * 없거나 답이 수를 말하지 않았다.
   */
  inPassFolder = (project: string): number | null =>
    this.recount(project) ? null : (this.counted.get(project)?.count ?? 0);
  /** 프로젝트의 제목에 그대로 적을 수. 그 수에 들지 않는 사진에도 표시가 있을 수 있으면 적지 않는다(0). */
  copies = (project: string): number | null => {
    const last = this.counted.get(project);
    return last?.clear && last.otherCount > 0 ? 0 : this.inPassFolder(project);
  };
  /** 다시 세어야 하면 그 까닭이 생긴 순번. 그 뒤에 보낸 읽기가 답한다. 셀 것이 없으면 0이다. */
  recount = (project: string) => Math.max(this.uncounted(project), this.doubted.get(project) ?? 0);
  /**
   * 수를 정하지 못하는 까닭이 첫 목록에 다 실리지 않은 사본뿐인가. 그 까닭이 생긴 뒤에 물은 답도 맞는 답이면서 같을 때이다. 다시
   * 물어 알 수 있는 것이 없으므로 화면은 확인 중이라고 하지 않는다.
   */
  firstListOnly = (project: string) => {
    const last = this.counted.get(project);
    const doubted = this.doubted.get(project);
    return Boolean(
      last?.clear &&
      !last.passSettled &&
      doubted !== undefined &&
      doubted < last.began &&
      !this.uncounted(project),
    );
  };
  /** 다시 물은 답도 수와 목록이 맞지 않았는가 */
  unsettled = (project: string) => (this.unclear.get(project) ?? 0) > 1;

  /**
   * 마지막 답의 수를, 그 답이 번호로 말한 사본에 아직 표시가 있는 다른 사진을 더한 수와 견준다. 사진을 모르는 검사는 한 장으로
   * 센다. 다른 종류가 있으면 쓰기의 표시는 그 종류의 것일 수 있어 더하지 않는다.
   */
  private weigh(project: string) {
    const last = this.counted.get(project);
    if (!last) return;
    const marked = this.kept.filter(
      (item) =>
        item.field === 'passCopyWarning' &&
        (item.from === 'read' || !last.otherCount) &&
        inside(item.place, place.runs(project)),
    );
    const photos = [...last.inPass, ...marked.map((item) => item.place)];
    const others = marked.filter(
      (item) =>
        !last.inPass.includes(item.place) &&
        !photos.some((one) => one.startsWith(item.place + '/')),
    );
    const known = last.inPass.length + new Set(others.map((item) => item.place)).size;
    if (last.clear && (last.count === null || known <= last.count)) this.doubted.delete(project);
    else if (!this.doubted.has(project))
      this.doubted.set(project, Math.max(last.began, ...others.map((item) => item.at)));
  }
  private said = (project: string) =>
    [
      this.copies(project),
      this.inPassFolder(project),
      this.recount(project),
      this.unsettled(project),
      this.firstListOnly(project),
    ].join();

  /** 읽기를 보내기 직전의 순번 */
  begin = () => ++this.clock;

  /** 쓰기의 답 */
  acted(at: string, answer: Warned | null | undefined) {
    if (this.keep(at, answer, 'act', ++this.clock)) this.changed();
  }

  /**
   * `began`에 보낸 읽기의 답. `known`이 거짓이면 경고가 없어도 거두지 않는다.
   * `named`는 답이 번호로 말한 사진의 경고이다. 답은 일부만 말할 수 있으므로 여기에 없는 사진은 이것으로 거두지 않는다.
   * `copies`는 프로젝트를 읽은 답에만 있다. `clear`가 거짓이면 어떤 표시도 거두지 않는다.
   */
  read(
    began: number,
    answers: readonly (readonly [string, Warned])[],
    known = true,
    named: readonly (readonly [string, Warned])[] = [],
    copies: Copies | null = null,
  ) {
    const arrived = ++this.clock;
    const projects = [...new Set(answers.map(([scope]) => scope.split('/')[0]!))];
    const before = projects.map(this.said).join();
    let changed = false;
    for (const [scope, answer] of answers) {
      changed = this.keep(scope, answer, 'read', arrived) || changed;
      const whole = !scope.includes('/');
      if (whole) {
        // 먼저 물은 답이 늦게 와도 나중에 물은 답의 수를 바꾸지 않는다.
        if (copies && !((this.counted.get(scope)?.began ?? 0) > began)) {
          this.counted.set(scope, { ...copies, began });
          this.unclear.set(scope, copies.clear ? 0 : (this.unclear.get(scope) ?? 0) + 1);
        }
        const said = this.unsure.get(scope);
        if (!known) this.unsure.set(scope, arrived);
        else if (said !== undefined && said < began) this.unsure.delete(scope);
        changed = changed || this.unsure.has(scope) !== (said !== undefined);
      }
      const left = this.kept.filter((item) => {
        if (!inside(item.place, scope)) return true;
        const may =
          known && item.at < began && (item.from === 'read' || whole) && (copies?.clear ?? true);
        const holds =
          copies && item.field === 'passCopyWarning' && item.place !== scope
            ? holding(copies, scope, item)
            : Boolean(answer[item.field]);
        if (holds) item.at = arrived;
        return holds || !may;
      });
      if (left.length === this.kept.length) continue;
      this.kept = left;
      changed = true;
    }
    for (const [at, answer] of named) changed = this.keep(at, answer, 'read', arrived) || changed;
    projects.forEach((project) => this.weigh(project));
    if (changed || projects.map(this.said).join() !== before) this.changed();
  }

  private keep(at: string, answer: Warned | null | undefined, from: Kept['from'], time: number) {
    let changed = false;
    for (const field of WARNING_FIELDS) {
      const text = answer?.[field];
      if (!text) continue;
      const prior = this.kept.find((k) => k.field === field && k.place === at && k.from === from);
      if (!prior)
        this.kept = [
          ...this.kept,
          {
            field,
            place: at,
            text,
            from,
            at: time,
            since: time,
          },
        ];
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
