import { ApiError } from '../../api/types';
import type { RegionDraftBody, RegionDraftState } from '../../api/reading';
import {
  browserStorage,
  cleanRule,
  draftDifferences,
  emptyDraft,
  readAnswered,
  readOldCopy,
  readUnsent,
  removeOldCopy,
  unsentProjects,
  writeAnswered,
  writeUnsent,
  type DraftPart,
  type OldCopy,
  type ReadingDraft,
  type Store,
} from '../../domain/reading';

/** 바꾼 뒤 이만큼 조용하면 서버에 저장한다 */
export const SAVE_DELAY_MS = 600;
/** 저장하거나 읽지 못하면 이 간격부터 두 배씩 늘려 다시 시도한다 */
const RETRY_MS = 2_000;
const RETRY_MAX_MS = 30_000;
/** 누구의 로그인인지 확인하지 못하면 이만큼 다시 해 보고 멈춘다. 그 뒤에는 사람이 눌러야 한다 */
const OWNER_CHECKS = 5;

/** 서버가 받는 모양: 빈 규칙 칸은 보내지 않는다 (서버 규칙은 빈 글자를 받지 않는다) */
export function toServer(d: ReadingDraft): RegionDraftBody {
  return {
    referencePhotoId: d.referencePhotoId,
    regions: d.regions.map((r) => ({ id: r.id, box: r.box, rule: cleanRule(r.rule) })),
    answerRegionIds: d.answerRegionIds ?? null,
    checkAnswers: d.checkAnswers ?? false,
    calibration: d.calibration.filter((c) => c.texts.length > 0),
    detector: d.detector,
    recognizer: d.recognizer,
    enhanced: d.enhanced,
    automatic: d.automatic,
  };
}

export function fromServer(d: NonNullable<RegionDraftState['draft']>): ReadingDraft {
  const empty = emptyDraft();
  return {
    referencePhotoId: d.referencePhotoId ?? null,
    regions: (d.regions ?? []).map((r) => ({
      id: r.id,
      box: (r.box as ReadingDraft['regions'][number]['box']) ?? null,
      // 서버는 비운 칸을 null로 돌려준다
      rule: cleanRule(r.rule ?? {}),
    })),
    answerRegionIds: d.answerRegionIds,
    checkAnswers: d.checkAnswers,
    calibration: d.calibration ?? [],
    detector: d.detector ?? empty.detector,
    recognizer: d.recognizer ?? empty.recognizer,
    enhanced: d.enhanced ?? empty.enhanced,
    automatic: d.automatic ?? empty.automatic,
  };
}

export type Side = 'mine' | 'server';
/** 이 창의 쪽이 온 곳. old: 이전 버전이 브라우저에 남긴 사본. copy: 이 문서가 만들지 않고 창의 저장소에서 찾은 것 */
export type Origin = 'mine' | 'old' | 'copy';

/** 이 창의 내용과 서버의 초안이 다르다. 고를 때까지 보내지 않고 고치지도 않는다 */
export interface DraftQuestion {
  /** 편집기에 보이는 쪽 */
  side: Side;
  mine: ReadingDraft;
  /** null이면 서버에 초안이 없다 */
  server: ReadingDraft | null;
  differs: DraftPart[];
  from: Origin;
  old: boolean;
  /** 묻는 사이에 서버의 초안이 보관 기한이 지나 지워졌다 */
  expired: boolean;
  /** 서버의 초안을 새로 읽는 중이다. 답이 올 때까지 고를 수 없다 */
  busy: boolean;
  /** 고르거나 보려는 사이에 서버의 초안이 바뀌었다 */
  changed: boolean;
  /** 서버의 초안을 새로 읽지 못했다 */
  unread: boolean;
}

export interface DraftSync {
  /**
   * reading, unread: 서버의 초안을 아직 읽지 못했다. 고칠 수 없다.
   * failed: 저장하지 못해 스스로 다시 시도한다. rejected: 서버가 이 내용을 받지 않는다.
   * refused: 이 로그인으로는 초안을 저장할 수 없다.
   */
  state: 'reading' | 'unread' | 'saved' | 'saving' | 'failed' | 'rejected' | 'refused' | 'question';
  /** 이 창에만 있는 내용이 있다 */
  unsent: boolean;
  /** 보내지 않은 내용이 이 창의 저장소에 있어 다시 불러와도 남는다 */
  held: boolean;
  at: number | null;
  expiresAt: string | null;
  reason: string;
  question: DraftQuestion | null;
  /** 스스로 다시 시도하지 않는다. 사람이 눌러야 한다 */
  manual: boolean;
  /** 로그아웃하는 중이다 */
  closing: boolean;
  /** 보이던 이전 버전의 초안을 다른 창에서 이미 처리했다 */
  gone: boolean;
}

/** 편집기가 그리기를 받지 않는 동안 */
export const isLocked = (sync: DraftSync) => sync.closing || !settledContent(sync);
/** 화면의 내용이 정해졌다. 서버를 읽기 전과 고르는 동안에는 통째로 바뀔 수 있다 */
export const settledContent = ({ state }: DraftSync) =>
  state !== 'reading' && state !== 'unread' && state !== 'question';

export interface DraftApi {
  getRegionDraft(projectId: string): Promise<RegionDraftState>;
  putRegionDraft(
    projectId: string,
    revision: string | null,
    draft: RegionDraftBody,
  ): Promise<RegionDraftState>;
}

export interface DraftPlace {
  projectId: string;
  owner?: string;
  /** 이 브라우저의 로그인이 아직 이 계정의 것인가 */
  own: () => Promise<boolean> | boolean;
}

/** unsent: 이 창의 sessionStorage. old: 이전 버전의 사본이 있는 localStorage (읽고 지우기만 한다) */
export interface DraftStores {
  unsent: Store | null;
  old: Store | null;
}
const browserStores = (): DraftStores => ({
  unsent: browserStorage('sessionStorage'),
  old: browserStorage('localStorage'),
});

/** 이 로그인이나 이 서버로는 초안을 두지 못한다 */
const REFUSED = ['session_required', 'forbidden', 'not_found', 'http-403', 'http-404'];
/** 이 내용을 다시 보내도 같은 답이다 */
const REJECTED = ['draft_too_large', 'invalid_request', 'invalid_data', 'http-413', 'http-422'];

const same = (a: ReadingDraft | null, b: ReadingDraft | null) =>
  a && b ? draftDifferences(a, b).length === 0 : a === b;

const retryDelay = (n: number) => Math.min(RETRY_MAX_MS, RETRY_MS * 2 ** n);

const hasContent = (d: ReadingDraft) =>
  Boolean(d.referencePhotoId) || d.regions.length > 0 || d.calibration.length > 0;

/**
 * 한 창이 가진 한 프로젝트의 영역 초안. 화면 밖에 있어 제품 안에서 화면을 옮겨도 남는다.
 *
 * 여러 창이 함께 읽는 초안은 서버의 것 하나다. 보내지 않은 내용은 이 창만 가진다(메모리와 sessionStorage).
 * 쓸 때마다 그 내용이 시작한 판을 함께 보내고, 서버가 낡은 판이라고 거절하면 서버를 다시 읽어 사람에게 묻는다.
 * 스스로 보내는 것은 살아 있는 이 문서가 만든 것뿐이다(made). 다시 불러오거나, 창을 복제하거나, 브라우저가 되살려
 * 찾은 것은 어디서 왔는지 가리지 않고 먼저 보이고 묻는다. 브라우저가 넣어 둔 문서는 살아 있지 않다(putAway).
 * 서버에 하는 일은 하나씩 차례로 한다.
 */
export class WindowDraft {
  private content = emptyDraft();
  private unsent = false;
  /**
   * 보내지 않은 내용을 이 문서에서 사람이 만들었거나 골랐다. 묻지 않고 보낼 권리는 이것뿐이다.
   * 메모리에만 두고 어디에도 적지 않는다. 적으면 복제하거나 되살린 창이 물려받는다.
   */
  private made = false;
  private base: string | null = null;
  private known = false;
  private held = true;
  private old: OldCopy | null = null;
  private oldRead = false;
  /** 이전 버전의 사본 가운데 이 창에서 이미 답한 것 */
  private readonly answered: ReadingDraft[] = [];
  private gone = false;
  private asked:
    (Omit<DraftQuestion, 'differs' | 'old' | 'busy'> & { revision: string | null }) | null = null;
  private busy = false;
  /** 이 창의 초안을 쓰기로 골랐는데 아직 저장되지 않았다 */
  private chosen = false;
  private problem: 'retry' | 'rejected' | 'refused' | null = null;
  private reason = '';
  private at: number | null = null;
  private expiresAt: string | null = null;
  /** 로그인이 끝났다. 같은 사람이 화면을 다시 열 때까지 보내지 않는다 */
  private paused = false;
  private screens = 0;
  private attempt = 0;
  private checks = 0;
  private manual = false;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private queue: Promise<void> = Promise.resolve();
  private readonly listeners = new Set<() => void>();
  private view: { draft: ReadingDraft; sync: DraftSync };

  constructor(
    public api: DraftApi | undefined,
    private readonly place: DraftPlace,
    private readonly stores = browserStores(),
  ) {
    const found = readUnsent(place.projectId, stores.unsent, place.owner);
    if (found) {
      this.content = found.draft;
      this.unsent = true;
    }
    this.view = this.look();
  }

  get owner() {
    return this.place.owner;
  }

  readonly get = () => this.view;
  readonly subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };

  /** 화면이 열렸다. 보내지 않은 내용이 없으면 서버의 초안을 새로 읽는다 */
  open() {
    if (this.screens++ > 0) return;
    this.resume();
    this.gone = this.asked?.from === 'old' && this.oldGone();
    if (this.gone) this.asked = this.old = null;
    if (this.asked) {
      this.emit();
      return this.show(this.asked.side);
    }
    if (!this.unsent || !this.made) this.known = false;
    this.emit();
    this.flush();
  }

  close() {
    this.screens--;
    if (this.unsent) this.flush();
  }

  /** automatic: 사람이 바꾼 것이 아니라 화면이 채운 기본값이다. 그것만으로는 저장할 것이 생기지 않는다 */
  readonly update = (
    patch: Partial<ReadingDraft> | ((d: ReadingDraft) => ReadingDraft),
    { automatic = false } = {},
  ) => {
    // 화면은 로그아웃하는 동안에도 잠긴다. 그래도 들어온 변경은 버리지 않고 떠나기 전에 묻는다
    if (putAway || !settledContent(this.view.sync)) return;
    this.content =
      typeof patch === 'function' ? patch(this.content) : { ...this.content, ...patch };
    if (!automatic || this.unsent) {
      // 찾은 것에 이어서 고쳐도(초안을 받지 않는 로그인) 고른 것은 아니다
      if (!this.unsent) this.made = true;
      this.unsent = true;
      this.gone = false;
      if (signingOut) changedWhileSigningOut = true;
      if (this.problem !== 'refused') {
        this.problem = null;
        this.manual = false;
        this.attempt = this.checks = 0;
      }
      this.keep();
      if (this.problem !== 'refused') {
        this.later(SAVE_DELAY_MS);
      }
    }
    this.emit();
  };

  readonly retry = () => {
    this.resume(true);
    this.wake();
  };

  readonly show = (side: Side) => {
    if (putAway || !this.asked || this.busy || signingOut) return;
    if (side === 'server') return this.readFirst(async () => void (await this.refresh()));
    this.asked = { ...this.asked, side };
    this.emit();
  };

  /** 눌렀을 때 화면에 있던 질문에만 답한다. 서버를 새로 읽는 동안에는 받지 않는다 */
  readonly choose = (side: Side) => {
    const q = this.asked;
    if (putAway || !q || this.busy || signingOut) return;
    if (side === 'server') return this.readFirst(() => this.takeServer());
    if (q.from === 'old') {
      if (this.oldGone()) return this.readFirst(() => this.withdraw());
      this.answered.push(q.mine);
    }
    this.asked = null;
    this.chosen = true;
    this.content = q.mine;
    this.base = q.revision;
    this.unsent = this.made = true;
    this.problem = null;
    this.keep();
    this.emit();
    this.flush();
  };

  private readFirst(job: () => Promise<void>) {
    this.busy = true;
    this.emit();
    this.enqueue(async () => {
      try {
        await job();
      } finally {
        this.busy = false;
        this.emit();
      }
    });
  }

  /** 초안 화면이 열려 있지 않아도 남은 것을 이어서 보낸다 */
  wake() {
    this.resume();
    this.emit();
    this.flush();
  }

  /** 보낼 것이 있으면 바로 보낸다 */
  flush() {
    this.enqueue(() => this.sync());
  }

  /** 지금까지 맡긴 일이 끝나면 풀린다 */
  settled = () => this.queue;

  /** 연결이 돌아왔다 */
  reconnected() {
    if (this.problem !== 'retry') return;
    this.manual = false;
    this.checks = 0;
    this.emit();
    this.flush();
  }

  signedOut() {
    this.paused = true;
    clearTimeout(this.timer);
  }

  /** 문서가 닫힌다. 마지막으로 한 번 보내고, 그 뒤에 남은 것은 찾은 것으로 친다 */
  left() {
    if (this.made) this.flush();
    this.enqueue(async () => {
      clearTimeout(this.timer);
      if (!this.unsent || this.asked) return;
      this.made = this.known = false;
      this.problem = null;
      this.attempt = 0;
      this.emit();
    });
  }

  /** 서버가 받지 않은 내용은 바꾸거나 다시 저장을 누를 때(pressed)만 다시 보낸다 */
  private resume(pressed = false) {
    this.paused = this.manual = false;
    this.attempt = this.checks = 0;
    if (pressed || this.problem !== 'rejected') this.problem = null;
  }

  private enqueue(job: () => Promise<void>) {
    this.queue = this.queue.then(job).catch((e: unknown) => this.fail(e));
  }

  private later(ms: number) {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.flush(), ms);
  }

  private async sync(): Promise<void> {
    if (putAway || this.paused || this.asked) return;
    if (this.problem === 'refused' || this.problem === 'rejected') return;
    if (this.known && !this.unsent) return;
    clearTimeout(this.timer);
    if (!this.api) return this.fail(new ApiError('not_found', ''));
    if (!(await this.place.own())) {
      this.problem = 'retry';
      this.manual = this.checks >= OWNER_CHECKS;
      if (!this.manual && !this.paused) this.later(retryDelay(this.checks++));
      return this.emit();
    }
    // 누구의 로그인인지 묻는 사이에 브라우저가 이 문서를 넣어 두었을 수 있다
    if (putAway) return;
    this.checks = 0;
    this.manual = false;
    if (!this.known || !this.made) return this.read();
    const body = this.content;
    let saved: RegionDraftState;
    try {
      saved = await this.api.putRegionDraft(this.place.projectId, this.base, toServer(body));
    } catch (e) {
      if (putAway) return;
      const code = e instanceof ApiError ? e.code : '';
      if (code === 'revision_conflict') return this.read();
      // 거절은 보낸 내용의 것이다. 그 사이 고친 내용은 아직 보내 보지 않았다
      if (REJECTED.includes(code) && !same(this.content, body)) return this.later(SAVE_DELAY_MS);
      return this.fail(e);
    }
    // 창의 저장소에는 이제 다음 문서의 내용이 있을 수 있다. 늦은 답으로 지우거나 덮지 않는다
    if (putAway) return;
    this.base = saved.revision;
    this.expiresAt = saved.expiresAt;
    this.problem = null;
    this.attempt = 0;
    if (same(this.content, body)) {
      this.stored();
      this.offerOld();
    } else {
      this.keep();
      this.later(SAVE_DELAY_MS);
    }
    this.emit();
  }

  /** 서버를 읽어 이 창의 내용과 견준다 */
  private async read(): Promise<void> {
    const res = await this.fetch();
    if (putAway) return;
    this.known = true;
    this.problem = null;
    this.attempt = 0;
    this.expiresAt = res.expiresAt;
    if (!this.unsent) {
      this.content = res.draft ?? emptyDraft();
      this.base = res.revision;
      this.at = null;
      this.offerOld();
    } else if (same(this.content, res.draft ?? emptyDraft())) {
      this.base = res.revision;
      this.stored();
      this.offerOld();
    } else if (this.made && !res.draft) {
      // 이 문서가 만든 내용이고 서버의 초안은 기한이 지나 지워졌다. 고를 것이 없다
      this.base = null;
      return this.sync();
    } else this.ask(this.content, res.draft, res.revision, this.made ? 'mine' : 'copy');
    this.emit();
  }

  private async fetch() {
    const res = await this.api!.getRegionDraft(this.place.projectId);
    return { ...res, draft: res.draft ? fromServer(res.draft) : null };
  }

  private ask(
    mine: ReadingDraft,
    server: ReadingDraft | null,
    revision: string | null,
    from: Origin,
  ) {
    const fresh = { side: 'mine', expired: false, unread: false } as const;
    this.asked = { ...fresh, mine, server, revision, from, changed: this.chosen };
    this.chosen = false;
  }

  /** 처음 읽은 이전 버전의 사본이 그대로 있지 않다: 다른 창에서 답했거나 이전 버전의 창이 새로 썼다 */
  private oldGone() {
    const { projectId, owner } = this.place;
    return readOldCopy(projectId, this.stores.old, owner)?.raw !== this.old?.raw;
  }

  /**
   * 이전 버전의 사본은 서버를 처음 읽은 뒤 한 번만 읽는다. 사본에 든 초안을 하나씩 묻고, 모두 답한 뒤에 지운다.
   * 비어 있거나 서버와 같은 초안은 묻지 않는다.
   */
  private offerOld() {
    if (this.unsent || this.asked || this.screens === 0) return;
    const { projectId, owner } = this.place;
    const { old, unsent } = this.stores;
    if (!this.oldRead) {
      this.old = readOldCopy(projectId, old, owner);
      this.answered.push(...readAnswered(projectId, unsent, owner));
    }
    this.oldRead = true;
    const copy = this.old;
    if (!copy || this.oldGone()) {
      writeAnswered(projectId, null, unsent, owner);
      return void (this.old = null);
    }
    const server = this.base === null ? null : this.content;
    const real = [...(server && copy.confirmed ? [] : [copy.draft]), ...copy.others].filter(
      hasContent,
    );
    // 서버와 같은 것은 답한 것으로 친다. 다른 것을 골라 서버가 바뀐 뒤에도 묻지 않는다
    const open = (d: ReadingDraft) => !this.answered.some((a) => same(a, d));
    this.answered.push(...real.filter((d) => open(d) && same(d, server)));
    const next = real.find(open);
    // 답은 바로 창의 저장소에 남긴다. 다시 불러와도 버린 것을 또 묻지 않는다
    writeAnswered(projectId, next ? this.answered : null, unsent, owner);
    if (next) return this.ask(next, server, this.base, 'old');
    removeOldCopy(projectId, copy.raw, old, owner);
    this.old = null;
  }

  /** 물은 이전 버전의 초안이 더 없다. 답을 적용하지 않고 서버의 초안으로 돌아간다 */
  private withdraw() {
    this.asked = this.old = null;
    this.gone = true;
    this.known = false;
    return this.read();
  }

  /** 서버의 쪽을 새로 읽어 보인다. 묻던 때와 같으면 true */
  private async refresh(): Promise<boolean> {
    const q = this.asked;
    if (!q || !this.api) return false;
    let res: Awaited<ReturnType<typeof this.fetch>>;
    try {
      res = await this.fetch();
    } catch {
      this.asked = { ...q, unread: true };
      return false;
    }
    if (putAway) return false;
    this.expiresAt = res.expiresAt;
    if (res.draft && same(q.mine, res.draft)) {
      this.settle(q, res.draft, res.revision);
      return false;
    }
    const expired = !res.draft && (q.expired || q.server !== null);
    const changed = !same(q.server, res.draft);
    this.asked = {
      ...q,
      // 서버에 초안이 없으면 볼 쪽은 이 창의 것뿐이다. 고르지 않은 초안을 보내지 않고 다시 묻는다
      side: res.draft ? 'server' : 'mine',
      server: res.draft,
      revision: res.revision,
      changed: changed && !expired,
      expired,
      unread: false,
    };
    return !changed;
  }

  private async takeServer() {
    const unchanged = await this.refresh();
    const q = this.asked;
    if (!unchanged || !q) return;
    if (q.from === 'old' && this.oldGone()) return this.withdraw();
    this.settle(q, q.server, q.revision);
    this.at = null;
  }

  /** 질문이 끝났고 서버의 초안이 이 창의 내용이다 */
  private settle(
    q: NonNullable<typeof this.asked>,
    server: ReadingDraft | null,
    revision: string | null,
  ) {
    this.asked = null;
    this.content = server ?? emptyDraft();
    this.base = revision;
    this.answered.push(q.mine);
    this.stored();
    this.offerOld();
  }

  /** 화면의 내용이 서버에 있다 */
  private stored() {
    this.unsent = this.chosen = false;
    this.problem = null;
    this.at = Date.now();
    this.forget();
  }

  private forget() {
    writeUnsent(this.place.projectId, null, this.stores.unsent, this.place.owner);
  }

  /** 보내지 않은 내용을 이 창의 저장소에 둔다 */
  private keep() {
    const { projectId, owner } = this.place;
    this.held = writeUnsent(projectId, { draft: this.content }, this.stores.unsent, owner);
  }

  private fail(e: unknown) {
    const code = e instanceof ApiError ? e.code : '';
    if (REFUSED.includes(code)) {
      this.problem = 'refused';
      this.known = true;
    } else if (REJECTED.includes(code) && this.known) {
      this.problem = 'rejected';
      this.reason = (e as ApiError).message;
    } else {
      this.problem = 'retry';
      if (!this.paused) this.later(retryDelay(this.attempt++));
    }
    this.emit();
  }

  private state(): DraftSync['state'] {
    if (this.asked) return 'question';
    if (!this.known) return this.problem ? 'unread' : 'reading';
    if (this.problem === 'refused') return 'refused';
    if (!this.unsent) return 'saved';
    if (this.problem) return this.problem === 'retry' ? 'failed' : 'rejected';
    return 'saving';
  }

  private look() {
    const q = this.asked;
    const question = q && {
      ...q,
      old: q.from === 'old',
      busy: this.busy,
      differs: draftDifferences(q.mine, q.server ?? emptyDraft()),
    };
    const { unsent, held, at, expiresAt, reason, manual, gone } = this;
    const state = this.state();
    const rest = { at, expiresAt, reason, question, manual, gone, closing: signingOut };
    return {
      draft: q ? (q.side === 'mine' ? q.mine : (q.server ?? emptyDraft())) : this.content,
      sync: { state, unsent, held, ...rest },
    };
  }

  emit() {
    this.view = this.look();
    this.listeners.forEach((listener) => listener());
    guardExit();
  }
}

/** 이 문서가 가진 초안들 */
const drafts = new Map<string, WindowDraft>();

export function windowDraft(api: DraftApi | undefined, place: DraftPlace): WindowDraft {
  const key = JSON.stringify([place.owner ?? null, place.projectId]);
  let found = drafts.get(key);
  if (!found) {
    listen();
    found = new WindowDraft(api, place);
    drafts.set(key, found);
  }
  found.api = api;
  return found;
}

/**
 * 이 문서가 만든 이 계정의 초안은 다시 로그인한 뒤 화면을 열지 않아도 이어서 보낸다. 창의 저장소에서 찾은 것은
 * 보내지 않는다. 편집기가 물을 때까지 문서를 떠나거나 로그아웃하기 전에 묻도록 여기서 맡아 둔다.
 */
export function wakeDrafts(api: DraftApi | undefined, place: Omit<DraftPlace, 'projectId'>) {
  for (const projectId of unsentProjects(browserStorage('sessionStorage'), place.owner))
    windowDraft(api, { ...place, projectId });
  unsentDrafts().forEach((d) => d.owner === place.owner && d.wake());
}

const unsentDrafts = () => [...drafts.values()].filter((d) => d.get().sync.unsent);

// 이 창에만 있는 내용이 있는 동안에는 문서를 떠나기 전에 브라우저가 묻는다
const warn = (event: BeforeUnloadEvent) => {
  event.preventDefault();
  event.returnValue = true;
};
let released = false;
/**
 * 브라우저가 이 문서를 넣어 두었다(뒤로 가기에 대비한 보관). 그때부터 이 문서는 살아 있지 않다. 아무것도 보내지
 * 않고 창의 저장소에 쓰지도 않는다. 돌아오면 다시 불러와 새 문서로 시작하므로 거짓으로 되돌리지 않는다.
 */
let putAway = false;
function guardExit() {
  if (typeof window === 'undefined') return;
  window.removeEventListener('beforeunload', warn);
  if (!released && !putAway && unsentDrafts().length > 0)
    window.addEventListener('beforeunload', warn);
}

let listening = false;
function listen() {
  if (listening || typeof window === 'undefined') return;
  listening = true;
  // 닫히는 문서는 마지막으로 한 번 보낸다. 넣어 두는 문서는 보내지 않는다. 내용은 창의 저장소에 있고 돌아오면 묻는다
  window.addEventListener('pagehide', (e) => {
    if (!e.persisted) return unsentDrafts().forEach((d) => d.left());
    putAway = true;
    guardExit();
  });
  // 저장된 것도 이 창의 다음 문서가 바꾸었을 수 있다. 보내지 않은 것이 없어도 다시 불러온다
  window.addEventListener('pageshow', (e) => {
    if (e.persisted) window.location?.reload();
  });
  window.addEventListener('online', () => drafts.forEach((d) => d.reconnected()));
  window.addEventListener('mv-expired', () => drafts.forEach((d) => d.signedOut()));
}

// 로그아웃을 누른 때부터 답이 올 때까지 편집기를 잠근다. 그 사이의 변경은 아무도 묻지 않은 것이다
let signingOut = false;
let changedWhileSigningOut = false;
export function lockForSignOut(locked: boolean) {
  signingOut = locked;
  changedWhileSigningOut = false;
  drafts.forEach((d) => d.emit());
}

/** 로그아웃하기 전에 남은 것을 보낸다. 그래도 남으면 그 내용이 이 창의 저장소에 있는지 답한다 */
export async function sendBeforeSignOut(waitMs = 8_000): Promise<{ held: boolean } | null> {
  unsentDrafts().forEach((d) => d.flush());
  await Promise.race([
    Promise.all(unsentDrafts().map((d) => d.settled())),
    new Promise((resolve) => setTimeout(resolve, waitMs)),
  ]);
  const left = unsentDrafts();
  return left.length > 0 ? { held: draftsHeld() } : null;
}

/** 문서를 다시 읽어도 이 창에 남는가. 창의 저장소가 거절한 내용은 문서와 함께 사라진다 */
export const draftsHeld = () => unheldDrafts() === 0;

/** 문서와 함께 사라질 초안의 수 */
export const unheldDrafts = () => unsentDrafts().filter((d) => !d.get().sync.held).length;

/** 사람이 이미 답했거나, 창의 저장소에 있어 잃을 것이 없거나, 다음 사람의 차례다. 문서를 버릴 때 묻지 않는다 */
export function releaseDrafts() {
  released = true;
  guardExit();
}

/** 서버가 로그아웃을 확인했다. 누른 뒤에 들어온 변경을 창의 저장소가 거절했으면 브라우저가 묻게 둔다 */
export function releaseAfterSignOut() {
  if (!changedWhileSigningOut || draftsHeld()) releaseDrafts();
}
