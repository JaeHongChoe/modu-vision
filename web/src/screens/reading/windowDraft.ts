import { ApiError } from '../../api/types';
import type { RegionDraftBody, RegionDraftState } from '../../api/reading';
import {
  browserStorage,
  cleanRule,
  draftDifferences,
  emptyDraft,
  readOldCopy,
  readUnsent,
  removeOldCopy,
  unsentProjects,
  writeUnsent,
  type DraftPart,
  type ReadingDraft,
  type Store,
} from '../../domain/reading';

/** 바꾼 뒤 이만큼 조용하면 서버에 저장한다 */
export const SAVE_DELAY_MS = 600;
/** 저장하거나 읽지 못하면 이 간격부터 두 배씩 늘려 다시 시도한다 */
const RETRY_MS = 2_000;
const RETRY_MAX_MS = 30_000;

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

/** 이 창의 내용과 서버의 초안이 다르다. 고를 때까지 보내지 않고 고치지도 않는다 */
export interface DraftQuestion {
  /** 편집기에 보이는 쪽 */
  side: Side;
  mine: ReadingDraft;
  /** null이면 서버에 초안이 없다 (이전 버전의 사본을 쓸지 묻는 때) */
  server: ReadingDraft | null;
  differs: DraftPart[];
  /** 이 창의 쪽이 이전 버전이 브라우저에 남긴 사본이다 */
  old: boolean;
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
}

/** 편집기가 그리기를 받지 않는 동안 */
export const isLocked = ({ state }: DraftSync) =>
  state === 'reading' || state === 'unread' || state === 'question';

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

const hasContent = (d: ReadingDraft) =>
  Boolean(d.referencePhotoId) || d.regions.length > 0 || d.calibration.length > 0;

/**
 * 한 창이 가진 한 프로젝트의 영역 초안. 화면 밖에 있어 제품 안에서 화면을 옮겨도 남는다.
 *
 * 여러 창이 함께 읽는 초안은 서버의 것 하나다. 보내지 않은 내용은 이 창만 가진다(메모리와 sessionStorage).
 * 쓸 때마다 그 내용이 시작한 판을 함께 보내고, 서버가 낡은 판이라고 거절하면 서버를 다시 읽어 사람에게 묻는다.
 * 서버에 하는 일은 하나씩 차례로 한다.
 */
export class WindowDraft {
  private content = emptyDraft();
  private unsent = false;
  private base: string | null = null;
  private known = false;
  private held = true;
  private old: string | undefined;
  private oldRead = false;
  private asked:
    | (Omit<DraftQuestion, 'differs' | 'old'> & {
        revision: string | null;
        old?: string;
      })
    | null = null;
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
  private timer: ReturnType<typeof setTimeout> | undefined;
  private queue: Promise<void> = Promise.resolve();
  private readonly listeners = new Set<() => void>();
  private view: { draft: ReadingDraft; sync: DraftSync };

  constructor(
    public api: DraftApi | undefined,
    private readonly place: DraftPlace,
    private readonly stores = browserStores(),
  ) {
    const mine = readUnsent(place.projectId, stores.unsent, place.owner);
    if (mine) {
      this.content = mine.draft;
      this.base = mine.base;
      this.old = mine.old;
      this.unsent = this.known = true;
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
    if (this.asked) return this.show(this.asked.side);
    if (!this.unsent) this.known = false;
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
    if (isLocked(this.view.sync)) return;
    this.content =
      typeof patch === 'function' ? patch(this.content) : { ...this.content, ...patch };
    if (!automatic || this.unsent) {
      this.unsent = true;
      this.keep();
      if (this.problem !== 'refused') {
        this.problem = null;
        this.attempt = 0;
        this.later(SAVE_DELAY_MS);
      }
    }
    this.emit();
  };

  readonly retry = () => this.wake();

  readonly show = (side: Side) => {
    if (!this.asked) return;
    if (side === 'server') return this.enqueue(async () => void (await this.refresh()));
    this.asked = { ...this.asked, side };
    this.emit();
  };

  readonly choose = (side: Side) => {
    if (side === 'server') return this.enqueue(() => this.takeServer());
    const q = this.asked;
    if (!q) return;
    this.asked = null;
    this.chosen = true;
    this.content = q.mine;
    this.base = q.revision;
    this.old = q.old ?? this.old;
    this.unsent = true;
    this.problem = null;
    this.keep();
    this.emit();
    this.flush();
  };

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
    if (this.problem === 'retry') this.flush();
  }

  signedOut() {
    this.paused = true;
    clearTimeout(this.timer);
  }

  private resume() {
    this.paused = false;
    this.problem = null;
    this.attempt = 0;
  }

  private enqueue(job: () => Promise<void>) {
    this.queue = this.queue.then(job).catch((e: unknown) => this.fail(e));
  }

  private later(ms: number) {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.flush(), ms);
  }

  private async sync(): Promise<void> {
    if (this.paused || this.asked || this.problem === 'refused') return;
    if (this.known && !this.unsent) return;
    clearTimeout(this.timer);
    if (!this.api) return this.fail(new ApiError('not_found', ''));
    if (!(await this.place.own())) {
      this.signedOut();
      this.problem = 'retry';
      return this.emit();
    }
    if (!this.known) return this.read();
    const body = this.content;
    let saved: RegionDraftState;
    try {
      saved = await this.api.putRegionDraft(this.place.projectId, this.base, toServer(body));
    } catch (e) {
      if (e instanceof ApiError && e.code === 'revision_conflict') return this.read();
      return this.fail(e);
    }
    this.base = saved.revision;
    this.expiresAt = saved.expiresAt;
    this.problem = null;
    this.attempt = 0;
    if (same(this.content, body)) this.stored();
    else {
      this.keep();
      this.later(SAVE_DELAY_MS);
    }
    this.emit();
  }

  /** 서버를 읽어 이 창의 내용과 견준다 */
  private async read(): Promise<void> {
    const res = await this.fetch();
    this.known = true;
    this.problem = null;
    this.attempt = 0;
    this.expiresAt = res.expiresAt;
    if (!this.unsent) {
      this.content = res.draft ?? emptyDraft();
      this.base = res.revision;
      this.at = null;
      this.askAboutOldCopy(res.draft, res.revision);
    } else if (!res.draft) {
      // 서버의 초안은 기한이 지나 지워졌다. 고를 것이 없다
      this.base = null;
      this.keep();
      return this.sync();
    } else if (same(this.content, res.draft)) {
      this.base = res.revision;
      this.stored();
    } else this.ask(this.content, res.draft, res.revision);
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
    old?: string,
  ) {
    this.asked = { side: 'mine', mine, server, revision, old, changed: this.chosen, unread: false };
    this.chosen = false;
  }

  /** 이전 버전의 사본은 서버를 처음 읽은 뒤 한 번만 읽는다 */
  private askAboutOldCopy(server: ReadingDraft | null, revision: string | null) {
    if (this.oldRead) return;
    this.oldRead = true;
    const { projectId, owner } = this.place;
    const copy = readOldCopy(projectId, this.stores.old, owner);
    if (!copy) return;
    const needless = server ? copy.confirmed || same(copy.draft, server) : !hasContent(copy.draft);
    if (needless) removeOldCopy(projectId, copy.raw, this.stores.old, owner);
    else this.ask(copy.draft, server, revision, copy.raw);
  }

  /** 서버의 쪽을 새로 읽어 보인다. 묻던 때와 같으면 true */
  private async refresh(): Promise<boolean> {
    const q = this.asked;
    if (!q || !this.api) return false;
    let res: Awaited<ReturnType<typeof this.fetch>>;
    try {
      res = await this.fetch();
    } catch {
      if (this.asked === q) this.asked = { ...q, unread: true };
      this.emit();
      return false;
    }
    // 기다리는 동안 이 창의 초안을 골랐거나 이 창의 쪽으로 돌아갔다
    if (this.asked !== q) return false;
    this.expiresAt = res.expiresAt;
    if (res.draft ? same(q.mine, res.draft) : q.old === undefined) {
      // 두 쪽이 같아졌거나, 서버의 초안이 기한이 지나 지워졌다. 물을 것이 없다
      this.asked = null;
      this.base = res.revision;
      if (res.draft) {
        this.content = res.draft;
        this.old = q.old ?? this.old;
        this.stored();
      } else {
        this.keep();
        await this.sync();
      }
      this.emit();
      return false;
    }
    const changed = !same(q.server, res.draft);
    this.asked = {
      ...q,
      side: 'server',
      server: res.draft,
      revision: res.revision,
      changed,
      unread: false,
    };
    this.emit();
    return !changed;
  }

  private async takeServer() {
    if (!(await this.refresh()) || !this.asked) return;
    const q = this.asked;
    this.asked = null;
    this.content = q.server ?? emptyDraft();
    this.base = q.revision;
    this.old = q.old ?? this.old;
    this.stored();
    this.at = null;
    this.emit();
  }

  /** 화면의 내용이 서버에 있다 */
  private stored() {
    const { projectId, owner } = this.place;
    this.unsent = this.chosen = false;
    this.problem = null;
    this.at = Date.now();
    writeUnsent(projectId, null, this.stores.unsent, owner);
    if (this.old !== undefined) removeOldCopy(projectId, this.old, this.stores.old, owner);
    this.old = undefined;
  }

  /** 보내지 않은 내용을 이 창의 저장소에 둔다 */
  private keep() {
    const { projectId, owner } = this.place;
    const value = { draft: this.content, base: this.base, old: this.old };
    this.held = writeUnsent(projectId, value, this.stores.unsent, owner);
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
      if (!this.paused) this.later(Math.min(RETRY_MAX_MS, RETRY_MS * 2 ** this.attempt++));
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
      old: q.old !== undefined,
      differs: draftDifferences(q.mine, q.server ?? emptyDraft()),
    };
    const { unsent, held, at, expiresAt, reason } = this;
    return {
      draft: q ? (q.side === 'mine' ? q.mine : (q.server ?? emptyDraft())) : this.content,
      sync: { state: this.state(), unsent, held, at, expiresAt, reason, question },
    };
  }

  private emit() {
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

/** 이 창에 남은 이 계정의 초안을 화면을 열지 않아도 이어서 보낸다 (다시 불러온 뒤, 다시 로그인한 뒤) */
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
function guardExit() {
  if (typeof window === 'undefined') return;
  window.removeEventListener('beforeunload', warn);
  if (!released && unsentDrafts().length > 0) window.addEventListener('beforeunload', warn);
}

let listening = false;
function listen() {
  if (listening || typeof window === 'undefined') return;
  listening = true;
  // 떠나기로 했으면 마지막으로 한 번 보낸다
  window.addEventListener('pagehide', () => unsentDrafts().forEach((d) => d.flush()));
  window.addEventListener('online', () => drafts.forEach((d) => d.reconnected()));
  window.addEventListener('mv-expired', () => drafts.forEach((d) => d.signedOut()));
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
export const draftsHeld = () => unsentDrafts().every((d) => d.get().sync.held);

/** 사람이 이미 답했거나, 창의 저장소에 있어 잃을 것이 없거나, 다음 사람의 차례다. 문서를 버릴 때 묻지 않는다 */
export function releaseDrafts() {
  released = true;
  guardExit();
}
