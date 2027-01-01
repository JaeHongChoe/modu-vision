/**
 * 합격 취소의 두 경고: 사본이 합격 폴더에 남았거나, 수신처가 취소 통보를 받았는지 확인되지 않았다.
 * 불량 부품이 양품으로 나갈 수 있는 상태이므로 무엇을 보이고 언제 거두는지를 이 파일 하나가 정한다.
 *
 * 1. 경고를 실은 답은 쓰기이든 읽기이든 그 자리에 경고를 남긴다.
 * 2. 쓰기의 답은 경고를 거두지 않는다. 경고가 없는 답도 이상이 없다는 뜻이 아니다.
 * 3. 경고를 거둘 수 있는 답은 `read`의 `may` 한 곳이 정한다. 서버가 알 수 있다고 한 답이어야 하고(프로젝트 중지와 기록
 *    유실의 답은 아니다). 같은 자리는 마지막에 물은 답을 따른다. 다른 범위의 답은 경고를 싣거나 다시 확인한 답이
 *    도착한 뒤에 물어야 거둔다.
 * 4. 쓰기가 남긴 경고는 그 순간의 말이다. 쓰기의 답은 같은 사진의 다른 검사에 남은 사본도 말할 수 있고 어느 검사인지는
 *    싣지 않으므로, 프로젝트 전체를 읽은 답(운영 현황)만 거둔다.
 * 5. 어느 사본이 사진에 경고를 띄우는지는 서버가 행마다 말한다(warnsPhoto). 사진이나 검사의 표시는 읽은 것이든 쓴 것이든
 *    그런 행에 그 사진이 있거나, 실린 그런 행이 답이 말한 수보다 적은 동안 남는다. 사진을 목록과 맞출 수 없는 표시(라인 사진,
 *    양품 감시)는 그 수가 0인 답이 거둔다. 취소 통보의 경고에는 목록이 없어 그 경고를 싣지 않은 답이 모두 거둔다.
 *    수와 목록이 서로 맞지 않는 답과 그 수를 말하지 않는 답(이전 서버)은 사본의 것이든 통보의 것이든 어떤 표시도 거두지 않는다.
 * 6. 알 수 없다는 안내도 그보다 나중에 물은, 알 수 있다고 한 읽기만 거둔다.
 * 7. 프로젝트의 사본 수는 이 창이 아는 것보다 적게 말하지 않는다. 답의 수와 목록이 맞지 않거나, 답이 세지 않은 사본의 경고가
 *    새로 생겼거나, 답이 적은 사본과 아직 표시가 있는 다른 사진을 합하면 그 수보다 많을 때는 모르는 것으로 한다. 경고를
 *    띄우는 사본이 합격 폴더의 사본보다 많으면 제목에는 수를 적지 않는다. 그 수에 들지 않는 사진에도 표시가 있기 때문이다.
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
  /** 쓰기 뒤에 물은 유효한 프로젝트 답을 기다리는 동안 틀에 남길 쓰기 원문. */
  pending?: string;
  /** 같은 문장을 마지막으로 물은 순번과 처음 물은 순번. 쓰기는 답을 받은 순번이다. */
  asked?: number;
  wording?: number;
  /** 경고를 싣거나 다시 확인한 마지막 답이 도착한 순번 */
  at: number;
}
/**
 * since: 경고가 이곳에 처음 생긴 순번. 쓰기의 답은 올 때마다 새 일이다.
 * told: 이 경고를 직접 실은 마지막 답이 도착한 순번. 목록이 모자라 남겨 두기만 한 답은 세지 않는다.
 */
type Kept = Withdrawal & { since: number; told: number; direct?: number };
/** 첫 목록과 사람이 이어 읽은 목록. 두 답이 맞는지는 목록의 모양을 아는 api/withdrawalWarnings.ts가 정한다. */
export interface CopyLists {
  /** 첫 목록을 실은 답의 내용. 같은 내용을 다시 받으면 이어 읽은 목록을 그대로 둔다. */
  key: string;
  /** 뒤 목록을 읽은 시각. 다시 읽지 못하면 그때의 행과 시각을 함께 둔다. */
  readAt?: string;
  failed?: boolean;
  replacing?: boolean;
  first: object;
  rows: readonly object[];
  /** 다음 목록의 자리. null이면 모두 읽었다. */
  next: number | null;
}
/** 프로젝트를 읽은 답이 사본에 대해 말한 것 */
export interface Copies {
  lists: CopyLists | null;
  /** 합격 폴더에 남은 사본의 수. 말하지 않았으면 null */
  count: number | null;
  /** 답의 수와 목록이 서로 맞는가 */
  clear: boolean;
  /** 그 수에 드는 사본이 모두 실렸는가 */
  passSettled: boolean;
  /** 사진에 경고를 띄우는 사본의 수(말하지 않았으면 null)와 그 사진, 그 사본이 모두 실렸는가. 합격 폴더에 남은 사본을 포함한다. */
  warned: number | null;
  warns: readonly string[];
  warnsSettled: boolean;
}
/** 프로젝트를 읽은 마지막 답과 그 답을 물은 순번 */
type Counted = Copies & { began: number };

/** 프로젝트를 읽은 답이 그 안의 사본 표시를 붙드는가 (위의 5) */
function holding(copies: Copies, project: string, item: Withdrawal) {
  if (!inside(item.place, place.runs(project))) return copies.warned !== 0;
  return !copies.warnsSettled || copies.warns.some((at) => inside(at, item.place));
}

export class WithdrawalBook {
  private clock = 0;
  private kept: Kept[] = [];
  private shown: readonly Withdrawal[] = [];
  /** 같은 자리를 나중에 물어 경고가 끝난 뒤에도 앞선 답이 되살리지 못하게 한다. */
  private latest = new Map<string, Partial<Record<WarningField, number>>>();
  private outdated(at: string, field: WarningField, began: number) {
    return (this.latest.get(at)?.[field] ?? 0) > began;
  }
  /** 늦게 올 수 있는 답이 없으면 경고가 없던 사진 번호까지 기억할 필요가 없다. */
  private pendingReads = 0;
  track<T>(answer: Promise<T>) {
    this.pendingReads++;
    return answer.finally(() => {
      if (--this.pendingReads === 0) this.latest.clear();
    });
  }
  /** 마지막 답이 알 수 없다고 한 프로젝트 */
  private unsure = new Set<string>();
  private counted = new Map<string, Counted>();
  /** 수와 목록이 맞지 않는 답이 잇달아 온 횟수 */
  private unclear = new Map<string, number>();
  /** 마지막 수를 믿을 수 없게 된 때의 순번. 믿을 수 있게 될 때까지 그대로이므로 바로 다시 묻는 것은 한 번이다. */
  private doubted = new Map<string, number>();
  /** 읽은 목록과 그것이 마지막으로 달라진 순번 */
  private listed = new Map<string, { lists: CopyLists; at: number }>();
  /** 이어 읽은 답이 첫 목록과 맞지 않은 순번. 그 뒤에 물은 답이 올 때까지 어떤 수도 말하지 않는다. */
  private relisting = new Map<string, number>();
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
        !(from === 'read' && last.warns.some((one) => inside(one, at)))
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
    return last?.clear && last.warned !== last.count ? 0 : this.inPassFolder(project);
  };
  /** 다시 세어야 하면 그 까닭이 생긴 순번. 그 뒤에 보낸 읽기가 답한다. 셀 것이 없으면 0이다. */
  recount = (project: string) =>
    Math.max(
      this.uncounted(project),
      this.doubted.get(project) ?? 0,
      this.relisting.get(project) ?? 0,
    );
  /** 지금까지 읽은 목록 */
  lists = (project: string) => this.listed.get(project)?.lists ?? null;
  /** 이어 읽은 답이 맞지 않아 첫 목록을 새로 기다리는가. 남은 수와 다음 목록의 자리도 믿을 수 없다. */
  listsStale = (project: string) => this.relisting.has(project);
  /** 뒤 목록이 맞지 않거나 마지막 합계에 들지 않은 새 경고가 도착했다. */
  sumsStale = (project: string) => this.listsStale(project) || this.uncounted(project) > 0;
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
      !this.relisting.has(project) &&
      !this.lists(project)?.replacing &&
      doubted !== undefined &&
      doubted < last.began &&
      !this.uncounted(project),
    );
  };
  /** 그때 사람이 더 읽을 목록이 있는가('more'), 모두 읽었는가('every'). 수를 말하거나 다시 묻는 중이면 null이다. */
  listLimit = (project: string): 'more' | 'every' | null =>
    !this.firstListOnly(project) ? null : this.lists(project)?.next == null ? 'every' : 'more';
  /** 다시 물은 답도 수와 목록이 맞지 않았는가 */
  unsettled = (project: string) => (this.unclear.get(project) ?? 0) > 1;

  /**
   * 경고를 띄운다고 답이 말한 사본의 수를, 그 답이 번호로 말한 그런 사본에 아직 표시가 있는 다른 사진을 더한 수와 견준다. 사진을
   * 모르는 검사는 한 장으로 센다. 합격 폴더의 사본이 모두 실렸으면 그 답을 묻기 전의 표시는 그 폴더의 수와 관계가 없다.
   */
  private weigh(project: string) {
    const last = this.counted.get(project);
    if (!last) return;
    const marked = this.kept.filter(
      (item) =>
        item.field === 'passCopyWarning' &&
        (!last.passSettled || item.told > last.began) &&
        inside(item.place, place.runs(project)),
    );
    const photos = [...last.warns, ...marked.map((item) => item.place)];
    const others = marked.filter(
      (item) =>
        !last.warns.includes(item.place) && !photos.some((one) => one.startsWith(item.place + '/')),
    );
    const known = last.warns.length + new Set(others.map((item) => item.place)).size;
    if (last.clear && (last.warned === null || known <= last.warned)) this.doubted.delete(project);
    else if (!this.doubted.has(project))
      this.doubted.set(project, Math.max(last.began, ...others.map((item) => item.at)));
  }
  private said = (project: string) =>
    [
      this.copies(project),
      this.inPassFolder(project),
      this.recount(project),
      this.unsettled(project),
      this.listLimit(project),
      this.listed.get(project)?.at,
      this.listsStale(project),
      // 문장이 그대로여도 어느 답이 나중인지에 따라 보이는 것이 달라진다.
      ...frameSentences(this.kept, project).map(({ text, earlier }) =>
        JSON.stringify([text, earlier]),
      ),
    ].join();

  /** 읽기를 보내기 직전의 순번 */
  begin = () => ++this.clock;

  /** 쓰기의 답 */
  acted(at: string, answer: Warned | null | undefined) {
    const time = ++this.clock;
    if (this.keep(at, answer, 'act', time, time)) this.changed();
  }

  /**
   * `began`에 보낸 읽기의 답. `known`이 거짓이면 경고가 없어도 거두지 않는다.
   * `named`는 답이 번호로 말한 사진의 경고이다. 답은 일부만 말할 수 있으므로 여기에 없는 사진은 이것으로 거두지 않는다.
   * `copies`는 프로젝트를 읽은 답에만 있다. `clear`가 거짓이면 어떤 표시도 거두지 않는다.
   */
  read(
    began: number,
    answers: readonly (readonly [string, Warned])[],
    known: boolean | 'copies' = true,
    named: readonly (readonly [string, Warned])[] = [],
    copies: Copies | null = null,
  ) {
    const arrived = ++this.clock;
    const projects = [...new Set(answers.map(([scope]) => scope.split('/')[0]!))];
    const before = projects.map(this.said).join();
    let changed = false;
    for (const [scope, answer] of answers) {
      changed = this.keep(scope, answer, 'read', arrived, began) || changed;
      const whole = !scope.includes('/');
      if (whole && this.outdated(scope, 'passCopyWarning', began)) continue;
      const latest = this.latest.get(scope) ?? {};
      for (const field of WARNING_FIELDS) {
        if (known === true || (known === 'copies' && field === 'passCopyWarning') || whole)
          latest[field] = Math.max(began, latest[field] ?? 0);
      }
      this.latest.set(scope, latest);
      if (whole) {
        // 먼저 물은 답이 늦게 와도 나중에 물은 답의 수를 바꾸지 않는다.
        if (copies) {
          this.counted.set(scope, { ...copies, began });
          this.unclear.set(scope, copies.clear ? 0 : (this.unclear.get(scope) ?? 0) + 1);
          this.relist(scope, copies.lists, began, arrived);
        }
        const said = this.unsure.has(scope);
        if (!known) this.unsure.add(scope);
        else this.unsure.delete(scope);
        changed = changed || this.unsure.has(scope) !== said;
      }
      const left = this.kept.filter((item) => {
        if (
          !inside(item.place, scope) ||
          this.outdated(item.place, item.field, began) ||
          this.outdated(scope, item.field, began)
        )
          return true;
        // 같은 자리의 직접 답끼리는 물은 순서다. 다른 범위나 뒷장이 확인한 표시에는 도착 순번도 필요하다.
        const older =
          item.at < began ||
          (item.place === scope && item.from === 'read' && item.at === item.direct);
        const verified = known === true || (known === 'copies' && item.field === 'passCopyWarning');
        const may = verified && older && (item.from === 'read' || whole) && (copies?.clear ?? true);
        const holds =
          copies && item.field === 'passCopyWarning' && item.place !== scope
            ? holding(copies, scope, item)
            : Boolean(answer[item.field]);
        if (whole && verified && (copies?.clear ?? true) && item.pending && item.since < began) {
          delete item.pending;
          changed = true;
        }
        if (holds) item.at = arrived;
        // 그 뒤에 바로 그곳을 다시 읽은 답이 다른 문장을 말하면 쓰기의 문장도 그것으로 바뀐다.
        const text = answer[item.field];
        if (text && older && item.place === scope && item.text !== text) {
          item.text = text;
          changed = true;
        }
        return holds || !may;
      });
      if (left.length === this.kept.length) continue;
      this.kept = left;
      changed = true;
    }
    // 이 문장은 프로젝트의 것이므로, 그 사진의 답이 말한 문장이 있으면 바꾸지 않는다.
    for (const [at, answer] of named)
      if (!this.outdated(at.split('/')[0]!, 'passCopyWarning', began))
        changed = this.keep(at, answer, 'read', arrived, began, false) || changed;
    projects.forEach((project) => this.weigh(project));
    if (changed || projects.map(this.said).join() !== before) this.changed();
  }

  /** 첫 목록을 새로 읽었다. 내용이 그대로이면 이어 읽은 목록을 버리지 않는다. */
  private relist(project: string, lists: CopyLists | null, began: number, arrived: number) {
    const stale = this.relisting.get(project);
    if (stale !== undefined && stale < began) this.relisting.delete(project);
    if (!lists) this.listed.delete(project);
    else {
      const prior = this.lists(project);
      if (stale === undefined && prior?.key === lists.key) return;
      // 첫 쪽이 달라져도 펼친 행 전체를 새로 받기 전까지 이전 행을 함께 둔다.
      // 새 첫 쪽과 옛 뒷장을 잇거나, 그 행들로 남은 수를 세지 않는다.
      const keepRows = stale === undefined && lists.next !== null && prior?.readAt;
      const shown =
        keepRows && prior
          ? { ...prior, key: lists.key, first: lists.first, replacing: true }
          : lists;
      this.listed.set(project, { lists: shown, at: arrived });
    }
  }

  /** 사람이 열어 둔 범위가 그대로일 때만 뒤 목록을 한꺼번에 바꾼다. */
  refreshed(project: string, prior: CopyLists, result: CopyLists | 'failed' | null) {
    if (this.lists(project) !== prior || this.sumsStale(project)) return;
    const at = ++this.clock;
    if (result === null) this.relisting.set(project, at);
    else {
      const lists =
        result === 'failed'
          ? { ...prior, failed: true }
          : { ...result, readAt: new Date().toISOString() };
      this.listed.set(project, { lists, at });
    }
    this.changed();
  }

  /**
   * `began`에 보낸, `offset`부터의 다음 목록의 답. `join`은 읽은 목록에 그 답을 이은 것이거나, 맞지 않으면 null이다. 맞지 않으면
   * 첫 목록을 새로 읽는다(recount). 어떤 표시도 거두지 않는다.
   */
  followed(
    project: string,
    began: number,
    offset: number,
    join: (held: CopyLists) => CopyLists | null,
    confirmed: readonly string[] = [],
  ) {
    // 합계가 달라졌어도 이 답이 직접 지목한 사진의 경고는 다시 확인한 것이다.
    const arrived = ++this.clock;
    for (const item of this.kept) {
      if (
        item.field === 'passCopyWarning' &&
        !this.outdated(item.place, item.field, began) &&
        confirmed.some((at) => inside(at, item.place))
      )
        item.at = item.told = arrived;
    }
    const held = this.listed.get(project);
    if (!held || held.at > began || held.lists.next !== offset || this.relisting.has(project))
      return;
    const lists = join(held.lists);
    if (lists)
      this.listed.set(project, {
        lists: { ...lists, readAt: lists.readAt ?? new Date().toISOString() },
        at: arrived,
      });
    else this.relisting.set(project, arrived);
    this.weigh(project);
    this.changed();
  }

  private keep(
    at: string,
    answer: Warned | null | undefined,
    from: Kept['from'],
    time: number,
    began: number,
    own = true,
  ) {
    let changed = false;
    for (const field of WARNING_FIELDS) {
      const text = answer?.[field];
      if (!text) continue;
      const prior = this.kept.find((k) => k.field === field && k.place === at && k.from === from);
      // 프로젝트가 직접 지목한 사본은 다른 범위의 증거다. 사진 답에 경고가 없더라도
      // 표시하되, 사진 자체가 더 나중에 한 말과 시각은 건드리지 않는다.
      if (this.outdated(at, field, began) && (own || prior)) continue;
      if (own) {
        const latest = this.latest.get(at) ?? {};
        latest[field] = began;
        this.latest.set(at, latest);
      }
      if (!prior)
        this.kept = [
          ...this.kept,
          {
            field,
            place: at,
            text,
            from,
            at: time,
            asked: began,
            wording: began,
            direct: own ? time : undefined,
            ...(from === 'act' && { pending: text }),
            since: time,
            told: time,
          },
        ];
      else {
        prior.at = prior.told = time;
        if (own) {
          prior.direct = time;
          prior.asked = began;
        }
        if (from === 'act') {
          prior.since = time;
          prior.pending = text;
        } else if (prior.text === text || !own) continue;
        prior.wording = began;
        prior.text = text;
      }
      changed = true;
    }
    return changed;
  }

  private changed() {
    this.shown = this.kept.map(({ field, place, text, from, at, pending, asked, wording }) => ({
      asked,
      wording,
      ...(pending && { pending }),
      field,
      place,
      text,
      from,
      at,
    }));
    for (const listener of [...this.listeners]) listener();
  }
}

export interface Shown {
  /**
   * 서버의 문장 그대로, 종류마다. 이 범위를 읽은 답의 문장이 그 안의 모든 사진을 대표한다(서버가 가장 급한 것을 고른다). 그 답
   * 뒤의 쓰기가 다른 말을 했으면 다음 답까지 함께 적는다. 이 범위를 읽은 답이 없으면 안에 있는 서로 다른 문장을 모두 적는다.
   */
  sentences: string[];
  /** 이 범위 안에서 사람이 방금 취소한 곳 (범위를 뺀 나머지 주소) */
  acts: string[];
  /** 이 범위 안에서 경고가 있는 곳 */
  places: string[];
  /** 이 범위의 경고가 모두 쓰기의 답에서 왔으면 그 종류. 서버가 이 범위에 남았다고 말한 적은 없다. */
  onlyActs: WarningField[] | null;
}

/** 현황과 검사 목록이 같은 말을 다시 확인할 때에는 그 문장을 처음 물은 순서를 유지한다. */
function speakers(here: readonly Withdrawal[], scope: string) {
  return WARNING_FIELDS.flatMap((field) => {
    const said = here.filter((item) => item.field === field);
    const own = said.find((item) => item.place === scope && item.from === 'read');
    const project = !scope.includes('/');
    const after = said.filter(
      (item) =>
        !own ||
        (item.from === 'act' && (project ? item.pending : item.at > own.at)) ||
        // 이전 현황을 읽은 뒤 검사 목록에서 더 급한 경고가 올 수도 있다.
        (project &&
          item.from === 'read' &&
          (item.wording ?? item.at) > (own.wording ?? own.at) &&
          /^([^/]+)\/run\/[^/]+$/.test(item.place)),
    );
    return own ? [own, ...after] : after;
  });
}

/** 한 범위에서 보일 것. 그 안의 어느 한 곳에라도 경고가 있으면 범위에도 있다. */
export function shownAt(kept: readonly Withdrawal[], scope: string): Shown {
  const here = kept.filter((item) => inside(item.place, scope));
  const rest = (items: readonly Withdrawal[]) => [
    ...new Set(items.map((item) => item.place.slice(scope.length + 1)).filter(Boolean)),
  ];
  return {
    sentences: [
      ...new Set(
        speakers(here, scope).map((item) => (!scope.includes('/') && item.pending) || item.text),
      ),
    ],
    acts: rest(here.filter((item) => item.from === 'act')),
    places: rest(here),
    onlyActs: here.some((item) => item.from === 'read')
      ? null
      : WARNING_FIELDS.filter((field) => here.some((item) => item.field === field)),
  };
}

/** 같은 종류의 두 문장이 다르면 쓰기의 지시를 먼저, 앞선 조회의 말은 그 뒤에 둔다. */
export function frameSentences(kept: readonly Withdrawal[], project: string) {
  const pending = kept.filter((item) => item.pending && inside(item.place, project));
  const first = new Set(pending.map((item) => item.pending!));
  const rest = speakers(
    kept.filter((item) => inside(item.place, project)),
    project,
  ).filter((item) => !item.pending && !first.has(item.text));
  const texts = new Set([...first, ...rest.map((item) => item.text)]);
  return [...texts].map((text) => ({
    text,
    // 같은 말이 여러 곳에서 왔다면 쓰기 뒤에 물은 답도 말한 것을 지난 안내로 돌리지 않는다.
    earlier:
      !first.has(text) &&
      rest
        .filter((item) => item.text === text)
        .every((item) =>
          pending.some(
            (act) => act.field === item.field && (item.asked ?? item.at) < (act.asked ?? act.at),
          ),
        ),
  }));
}
