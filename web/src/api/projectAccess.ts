import type {
  AccessChange,
  Assignment,
  EffectiveAccess,
  KeyList,
  WebhookState,
  Action,
  Flag,
  LabelCorrection,
  LabelRejection,
  LineConfirmation,
  LinePassBasis,
  LineSettlement as Settlement,
  LineConfirmed,
  LineDecision,
  PassCopyRef,
  ReviewGroup,
  ReviewPacePage,
  ReviewQueueView,
  ReviewSettingsView,
  SettingsChange as CheckSettingsChange,
} from './generated';
import type { QueryClient } from '@tanstack/react-query';
import { permission, settings } from '../messages.access';
import { ApiError } from './types';
import { SERVER_PAGE } from './serverPage';
import type { Http } from './http/client';
import type { SettlementState } from './inspection';
import type { SeenRecord } from '../domain/seenRecord';

/** 라인 사진의 확정. seen은 화면만 말할 수 있는 값이라 서버의 명세(생성된 형식)에는 없다. */
export type LineAnswer = LineConfirmation & { seen?: SeenRecord };

export type Member = {
  userId: string;
  username: string;
  role: EffectiveAccess['role'] | null;
  usesDefault?: boolean;
  /** 현재 소유자가 다른 사람에게 프로젝트를 넘긴 뒤의 실제 권한. */
  roleAfterTransfer?: EffectiveAccess['role'] | null;
};
export type Snapshot = {
  mode: AccessChange['mode'];
  defaultRole?: EffectiveAccess['teamDefaultRole'];
  users: Member[];
  owner?: string | null;
  losingAccess: string[];
  /** 모든 쪽에서 대조한 명단과 적용 권한을 묶는다. */
  revision?: string;
};
export type QueueItem = {
  id: string;
  kind:
    'photo' | 'inspection' | 'line' | 'blocked' | 'proposal' | 'expert' | 'second' | 'correction';
  revision?: number | null;
  originalUrl?: string | null;
  at?: string | null;
  partId?: string | null;
  /** 사진을 보관하지 않았거나 보관한 사진을 읽을 수 없는 라인 기록이면 false. 부품을 직접 확인하고 판정한다. */
  photoAvailable?: boolean | null;
  /** 사진이 없는 라인 기록: 프로젝트가 두 사람 확인을 사용한다 (모든 기록과 모든 사람에게 같은 값) */
  secondCheckOn?: boolean | null;
  /** 보관한 사진을 읽을 수 없는 기록이면 true */
  photoUnreadable?: boolean | null;
  /** 이 기록을 보낸 라인 키와 그때의 장비 이름. 저장하기 전의 기록에는 없다. */
  lineSender?: { id: string; name?: string | null } | null;
  /** 라인 기록이 기다리는 이견: 먼저 기록한 의견과 다른 의견 (담당자가 이견 정리로 정리한다) */
  disagreement?: {
    decision: 'OK' | 'NG';
    opinion?: 'OK' | 'NG' | null;
    settlement?: SettlementState | null;
  } | null;
  /** 사진 없는 라인 기록: 라인에 자동으로 답한 판정과 재검이 된 사유 */
  automaticResult?: '합격' | '불합격' | '재검' | null;
  reasonText?: string | null;
  /** 볼 사진이 없는 라인 기록: 원본을 보관하지 않은 이유 */
  originalNote?: string | null;
  photoId?: string;
  run?: string;
  claimedBy: string | null;
  /** 오늘 화면에서 한 묶음의 첫 항목만 받을 때의 전체 수와 반려 정보. */
  group?: ReviewGroup | null;
  /** 맡은 시각 (UTC ISO). 맡은 지 30분이 지나면 서버가 풀린 것으로 본다. */
  claimedAt?: string | null;
  /** 서버가 정한 자동 해제 시각 (UTC ISO). 유효한 맡음이 없으면 null. 이전 서버는 주지 않는다. */
  claimExpiresAt?: string | null;
  /** 사진·검사 기록의 표시 이름 (이전 응답이나 지운 기록은 없을 수 있다) */
  photoName?: string | null;
  runDisplayName?: string | null;
  trial?: boolean;
  /** 검사 재검의 불량 가능성 (0~1). 서버가 이 값이 큰 항목부터 목록에 놓는다. */
  defectScore?: number | null;
  reason?: string;
  firstReviewer?: string;
  /** 파일에서 가져온 이름표. firstReviewer는 가져온 사람이다 */
  imported?: boolean;
  source?: 'photo' | 'inspection';
  decision?: string;
  /** 첫 확인자의 이름과 의견(firstReviewer·decision)을 보내지 않은 두 사람 확인. 판정을 직접 고른다. */
  blind?: boolean;
  /** 이미 모두에게 불합격인 사진을 두 번째 사람이 확인하는 일. 재검이 아니므로 오늘에 따로 모은다. */
  confirmsReject?: boolean;
  /** 사람들의 의견이 갈린 사진. 오늘에 따로 한 줄로 둔다. */
  disputed?: boolean;
  /** 그 의견을 낸 본인에게만: 이 프로젝트에 판정할 수 있는 다른 사람이 없다. 할 일은 reasonText에 있다. */
  nobodyElse?: boolean;
  /** 종류 분류의 확정 이름은 OK·NG도 판정 코드로 해석하지 않는다. */
  sorting?: boolean;
  /** 두 번째 확인에서 반려되어 다시 확인할 사진 (반려 사유와 반려 전 이름표) */
  rejection?: LabelRejection | null;
  /** 다른 사람이 맡긴 이름표 확인: 원래 이름표와 제안. 확정 전에는 사진이 원래 이름표를 그대로 쓴다. */
  correction?: LabelCorrection | null;
  flaggedBy?: string | null;
};
/** 맡은 지 이 시간이 지나면 서버가 맡기를 자동으로 푼다 (review_claims.CLAIM_TTL) */
export const CLAIM_MINUTES = 30;

/** 다른 담당자의 배정을 바꿀 때는 목록에서 본 사람과 시각이 모두 일치해야 한다. */
export function expectedClaim(item: Pick<QueueItem, 'claimedBy' | 'claimedAt'>) {
  return item.claimedBy && item.claimedAt
    ? { claimedBy: item.claimedBy, claimedAt: item.claimedAt }
    : ('mine' as const);
}

/**
 * 두 번째 확인을 맡는 동안에는 담당자에게도 첫 확인자의 이름과 의견을 보내지 않는다. 맡기 전에 받아 둔 이 프로젝트의 화면 자료를
 * 버려, 이어서 여는 화면이 서버의 답을 다시 읽게 한다.
 */
export function forgetVerdicts(cache: QueryClient, id: string) {
  cache.removeQueries({
    type: 'inactive',
    predicate: ({ queryKey }) => queryKey[0] !== 'review-queue' && queryKey.includes(id),
  });
}

type WorkList = Pick<ReviewQueueView, 'modelStops' | 'modelWarnings'> & { items: QueueItem[] };

export type TodayReview = Pick<ReviewQueueView, 'modelStops' | 'modelWarnings'> & {
  groups: Record<string, QueueItem[]>;
  unavailable: NonNullable<ReviewQueueView['unavailable']>;
  /** 지금 읽을 수 없어 목록과 건수에 넣지 못한 검사와 사진 */
  leftOut?: NonNullable<ReviewQueueView['leftOut']>;
  /** 검사가 파일을 쓰고 있어 조금 전에 읽은 항목을 받은 프로젝트와 그 시각 */
  readAt?: NonNullable<ReviewQueueView['readAt']>;
};

export type Disagreement = {
  who: string;
  firstReviewer: string;
  note: string;
  at: string;
  /** photo: 이름표 확인, inspection: 검사 사진, line: 라인 기록 */
  source?: string;
  item?: string;
  run?: string;
  photoId?: string | number;
  photoName?: string | null;
  runDisplayName?: string | null;
  /** 두 사람의 판정 (담당자·관리자에게만 준다). 말하지 않은 의견은 null */
  firstOpinion?: string | null;
  laterOpinion?: string | null;
  /** 양품으로 정리했지만 이 사람들의 불합격이 남아 있다 */
  settled?: { by: string | null; at: string | null; rejectedBy: string[] };
  /** 의견을 저장할 때까지 첫 확인자의 이름과 의견을 이 계정에 표시하지 않았는가 (저장하지 않은 이전 의견은 없음) */
  firstOpinionHidden?: boolean;
};

export type PassCopyRecord = {
  event: 'pass_copy_acknowledged';
  at: string;
  actor: string;
  note: string;
  items: PassCopyRef[];
  /** 등록을 해제한 폴더에서 사람이 꺼낸 사본 */
  removedCopies?: { run: string; photoId: number; file: string; folder: string }[];
};

/** 두 사람 확인을 켜거나 끄면 이미 내린 판정 중 몇 건에 미치는지 (서버 second_check_raise.preview) */
export type RaisePreview = {
  secondCheckPercent: number;
  current: number;
  /** 한 사람이 합격으로 확정했고, 올린 비율에서 두 번째 확인을 새로 기다리게 되는 판정 */
  waiting: number;
  /** 켤 때 자동 합격의 근거가 빠져 재검이 되는 모델의 합격 */
  fallen: number;
  /** 켤 때 재검이 되는 합격 전체 */
  ended: number;
  /** ended 가운데 삭제한 검사의 기록이라 확인할 수 없는 판정. 이전 서버는 없음 */
  deleted?: number;
  /** 끌 때 다시 합격이 되는 판정 */
  standing: number;
  /** 이 판정들의 사본 중 옮기는 파일. 켜면 합격 폴더에서 재검 폴더로, 끄면 합격 폴더로 옮긴다. null: 출력 폴더를 지금 읽을 수 없다 */
  passFolder: number | null;
  /** 그 판정을 이어받은 다른 검사의 사진 */
  copies: number;
  /** 그 판정을 이어받아 합격으로 답한 라인 기록 */
  lineAnswers: number;
  /** 바꾸면 통보 주소에 보내는 통보. 켜면 이미 합격으로 통보한 판정의 정정, 끄면 새로 확정되는 합격이다 */
  notices: number;
};

export interface ProjectAccessApi {
  /** 오늘 화면의 모든 프로젝트에서 확인할 수량과 먼저 열 사진을 한 번에 읽습니다. */
  today(ids: readonly string[], signal?: AbortSignal): Promise<TodayReview>;
  flag(id: string, body: Flag): Promise<unknown>;
  members(id: string): Promise<Snapshot>;
  passCopyHistory?(id: string): Promise<PassCopyRecord[]>;
  assign(id: string, assignment: Assignment, revision: Snapshot['revision']): Promise<unknown>;
  change(id: string, change: AccessChange, revision: Snapshot['revision']): Promise<unknown>;
  transferOwnership?(id: string, userId: string, revision: Snapshot['revision']): Promise<unknown>;
  connections(id: string): Promise<[KeyList, WebhookState]>;
  /** 이름을 적은 설정만 바꾼다. expected는 바꾸기 전에 읽은 값이고, 그 뒤에 바뀌었으면 서버가 거절한다. */
  secondCheck(id: string, settings: CheckSettingsChange): Promise<unknown>;
  /** 지금 적용된 두 사람 확인 설정 (담당자·관리자) */
  checkSettings?(id: string): Promise<ReviewSettingsView>;
  /** 비율을 percent로 바꾸면 이미 내린 판정 중 몇 건에 미치는지 (담당자·관리자) */
  raisePreview?(id: string, percent: number): Promise<RaisePreview>;
  /** 기간 안의 사람별 판정 수와 1초 안의 판정·측정하지 않은 판정 수 (담당자·관리자). start 포함, end 제외 */
  reviewPace?(id: string, start: string, end: string): Promise<ReviewPacePage>;
  /** 사람들의 의견이 다른 사진: 정리를 기다리는 것과, 양품으로 정리했지만 불합격이 남아 있는 것 */
  disagreements(id: string): Promise<{ items: Disagreement[] }>;
  /** includeClaimed는 다른 사람이 맡은 항목을 포함하며 claimedOnly는 맡은 항목만 받는다. 둘 다 관리 권한이 필요하다. */
  queue(
    id: string,
    options?: {
      includeClaimed?: boolean;
      claimedOnly?: boolean;
      summary?: boolean;
      focus?: string;
      page?: { limit: number; offset: number };
      kind?: QueueItem['kind'];
      source?: QueueItem['source'];
      /** 두 사람 확인 가운데 불합격의 확인만(true) 또는 그것을 빼고(false). 오늘과 그 뒤의 화면이 같은 수를 센다. */
      rejects?: boolean;
      /** 방금 답해 저장 중인 항목: 목록과 남은 수에서 뺀다 */
      without?: readonly string[];
    },
  ): Promise<WorkList>;
  act(id: string, action: Action): Promise<unknown>;
  linePhotoUrl?(id: string, decisionId: string): string;
  /** 업그레이드 확인(이전 검사 기록 다시 읽기)이 진행 중인지와 진행 정도. 확인 중에도 답하는 유일한 요청 */
  startCheck?(id: string): Promise<{
    running: boolean;
    done?: number | null;
    total?: number | null;
    recount?: string | null;
  }>;
  confirmLine?(id: string, decisionId: string, body: LineAnswer): Promise<LineConfirmed>;
  /** 담당자의 이견 정리: 라인 기록에 남길 판정과 사유. 정리할 이견이 없으면 ApiError('nothing_to_settle'). */
  settleLine?(id: string, decisionId: string, body: LineSettlement): Promise<LineDecision>;
  /** 이 기록을 합격으로 확정할 때 부품을 직접 확인했다는 표시가 필요한지. 서버만 정하며 화면은 따로 계산하지 않는다. */
  linePassBasis?(id: string, decisionId: string): Promise<LinePassBasis>;
}
/** 이견 정리. 볼 수 있는 사진이 없는 기록의 합격은 부품을 직접 확인했다는 표시(partChecked)가 있어야 한다. */
export type LineSettlement = Settlement & { seen?: SeenRecord };
/** 서버의 member_revision과 같은 순서. 서버는 저장 잠금 안에서 현재 명단으로 다시 계산한다. */
async function review(snapshot: Snapshot) {
  if (!globalThis.crypto?.subtle) throw new ApiError('access_unavailable', permission.secureReview);
  const users = [...snapshot.users]
    .sort((a, b) => (a.userId < b.userId ? -1 : a.userId > b.userId ? 1 : 0))
    .map((u) => [u.userId, u.username, u.role, u.usesDefault, u.roleAfterTransfer ?? null]);
  const content = JSON.stringify([snapshot.mode, snapshot.defaultRole, snapshot.owner, users]);
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(content));
  return Array.from(new Uint8Array(bytes), (n) => n.toString(16).padStart(2, '0')).join('');
}
const outdated = () => new ApiError('revision_changed', permission.membersChanged);

/** 명단과 이력은 같은 응답에서 따로 쪽을 나눈다. 마지막 사람 뒤에도 확인 기록이 남을 수 있다. */
async function readPassCopyHistory(http: Http, path: string): Promise<PassCopyRecord[]> {
  const records: PassCopyRecord[] = [];
  const invalid = () => new ApiError('invalid_copy_history', settings.copies.failed);
  const limit = SERVER_PAGE;
  for (let offset = 0; offset < 10_000; offset += limit) {
    const { history } = await http.get<{ history?: Partial<PassCopyRecord>[] }>(
      `${path}?limit=${limit}&offset=${offset}`,
    );
    if (!Array.isArray(history)) throw invalid();
    for (const row of history) {
      if (row?.event !== 'pass_copy_acknowledged') continue;
      const { event, at, actor, note, items, removedCopies } = row;
      if (
        typeof at !== 'string' ||
        !Number.isFinite(Date.parse(at)) ||
        typeof actor !== 'string' ||
        !actor ||
        typeof note !== 'string' ||
        !note.trim() ||
        !Array.isArray(items) ||
        !items.length ||
        !items.every(
          (item) => typeof item?.run === 'string' && item.run && Number.isInteger(item.photoId),
        )
      )
        throw invalid();
      records.push({ event, at, actor, note, items, ...(removedCopies && { removedCopies }) });
    }
    if (history.length < limit) break;
  }
  return records.reverse();
}

export function projectAccessHttp(http: Http): ProjectAccessApi {
  const base = (id: string) => '/projects/' + encodeURIComponent(id);
  const line = (id: string, decisionId: string) =>
    base(id) + '/line-decisions/' + encodeURIComponent(decisionId);
  const put = <T = unknown>(path: string, body: unknown, headers: Record<string, string> = {}) =>
    http.json<T>(path, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', ...headers },
      body: JSON.stringify(body),
    });
  const save = async (path: string, body: unknown, revision: Snapshot['revision']) => {
    if (!revision) throw outdated();
    try {
      return await put(path, body, { 'X-MV-Access-Review': revision });
    } catch (error) {
      if (
        error instanceof ApiError &&
        ['revision_changed', 'access_preview_changed', 'unknown_user'].includes(error.code)
      )
        throw outdated();
      throw error;
    }
  };
  return {
    flag: (id, body) => http.post(base(id) + '/review/flag', body),
    passCopyHistory: (id) => readPassCopyHistory(http, base(id) + '/access'),
    members: async (id) => {
      const members: Member[] = [];
      const seen = new Set<string>();
      const losingAccess: string[] = [];
      let defaultRole: Snapshot['defaultRole'];
      let mode: Snapshot['mode'] = 'team';
      let owner: Snapshot['owner'];
      while (true) {
        const offset = members.length;
        const page = await http.get<Snapshot>(
          base(id) + '/access' + (offset ? '?offset=' + offset : ''),
        );
        if (
          offset &&
          (mode !== page.mode || defaultRole !== page.defaultRole || owner !== page.owner)
        )
          throw outdated();
        mode = page.mode;
        defaultRole = page.defaultRole;
        owner = page.owner;
        for (const user of page.users) {
          if (seen.has(user.userId)) throw outdated();
          seen.add(user.userId);
          members.push(user);
        }
        losingAccess.push(...page.losingAccess);
        if (page.users.length < 100) break;
      }
      const snapshot = { mode, defaultRole, owner, users: members, losingAccess };
      return { ...snapshot, revision: await review(snapshot) };
    },
    transferOwnership: (id, userId, revision) =>
      save(base(id) + '/access/owner', { userId }, revision),
    assign: (id, b, revision) => save(base(id) + '/access/assignment', b, revision),
    change: (id, b, revision) => save(base(id) + '/access', b, revision),
    connections: (id) =>
      Promise.all([
        http.collection<KeyList>(base(id) + '/inference-keys'),
        http.get<WebhookState>(base(id) + '/decision-webhook'),
      ]),
    secondCheck: (id, b) => put(base(id) + '/review/settings', b),
    checkSettings: async (id) => {
      const data = await http.get<ReviewSettingsView>(base(id) + '/review/settings');
      const n = data?.secondCheckPercent;
      if (!Number.isInteger(n) || n < 0 || n > 100)
        throw new ApiError('invalid_second_check', settings.second.malformed);
      return data;
    },
    raisePreview: (id, percent) =>
      http.get<RaisePreview>(
        base(id) + '/review/settings/raise?' + new URLSearchParams({ percent: String(percent) }),
      ),
    disagreements: (id) => http.collection(base(id) + '/review/disagreements'),
    reviewPace: (id, start, end) =>
      http.get<ReviewPacePage>(
        base(id) + '/review-pace?' + new URLSearchParams({ start, end }).toString(),
      ),
    async today(ids, signal) {
      const first = ids[0];
      if (!first) return { groups: {}, unavailable: {} };
      const result = await http.get<
        WorkList & {
          otherProjects?: Record<string, QueueItem[]>;
          unavailable?: TodayReview['unavailable'];
          leftOut?: TodayReview['leftOut'];
          readAt?: TodayReview['readAt'];
        }
      >(base(first) + '/review?summary=true&includeOtherProjects=true', signal);
      return {
        groups: { ...result.otherProjects, [first]: result.items },
        unavailable: result.unavailable ?? {},
        modelStops: result.modelStops,
        modelWarnings: result.modelWarnings,
        leftOut: result.leftOut ?? {},
        readAt: result.readAt ?? {},
      };
    },
    queue: (id, options) => {
      const q = new URLSearchParams();
      if (options?.includeClaimed) q.set('includeClaimed', 'true');
      if (options?.claimedOnly) q.set('claimedOnly', 'true');
      if (options?.summary) q.set('summary', 'true');
      if (options?.kind) q.set('kind', options.kind);
      if (options?.source) q.set('source', options.source);
      if (options?.rejects !== undefined) q.set('rejects', String(options.rejects));
      for (const item of options?.without ?? []) q.append('without', item);
      if (options?.focus) q.set('focus', options.focus);
      if (options?.page) {
        q.set('limit', String(options.page.limit));
        q.set('offset', String(options.page.offset));
        return http.get<WorkList>(base(id) + '/review?' + q.toString());
      }
      // 요약을 지원하지 않는 이전 서버도 남은 항목을 빠짐없이 받는다.
      return http.collection(base(id) + '/review' + (q.size ? '?' + q.toString() : ''));
    },
    act: (id, b) =>
      http.post(
        base(id) + '/review/actions',
        // 본인 확인 화면에서 해제할 때 관리 권한으로 다른 사람의 새 배정까지 풀지 않는다.
        b.action === 'release' && !b.expectedClaim ? { ...b, expectedClaim: 'mine' } : b,
      ),
    linePhotoUrl: (id, decisionId) => http.url(line(id, decisionId) + '/photo'),
    startCheck: (id) => http.get(base(id) + '/start-check'),
    confirmLine: (id, decisionId, body) =>
      put<LineConfirmed>(line(id, decisionId) + '/confirmation', body),
    settleLine: (id, decisionId, body) =>
      put<LineDecision>(line(id, decisionId) + '/settlement', body),
    linePassBasis: (id, decisionId) => http.get(line(id, decisionId) + '/pass-basis'),
  };
}
