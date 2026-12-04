import type {
  AccessChange,
  Assignment,
  EffectiveAccess,
  KeyList,
  WebhookState,
  Action,
  Flag,
  backend__api__v2__review_queue__Settings as CheckSettings,
} from './generated';
import type { Http } from './http/client';

export type Member = { userId: string; username: string; role: EffectiveAccess['role'] | null };
export type Snapshot = { mode: AccessChange['mode']; users: Member[]; losingAccess: string[] };
export type QueueItem = {
  id: string;
  kind: 'photo' | 'inspection' | 'blocked' | 'proposal' | 'expert' | 'second';
  photoId?: string;
  run?: string;
  claimedBy: string | null;
  /** 맡은 시각 (UTC ISO). 맡은 지 30분이 지나면 서버가 풀린 것으로 본다. */
  claimedAt?: string | null;
  /** 서버가 정한 자동 해제 시각 (UTC ISO). 유효한 맡음이 없으면 null. 이전 서버는 주지 않는다. */
  claimExpiresAt?: string | null;
  /** 사진·검사 기록의 표시 이름 (이전 응답이나 지운 기록은 없을 수 있다) */
  photoName?: string | null;
  runDisplayName?: string | null;
  /** 검사 재검의 불량 가능성 (0~1). 서버가 이 값이 큰 항목부터 목록에 놓는다. */
  defectScore?: number | null;
  reason?: string;
  firstReviewer?: string;
  source?: 'photo' | 'inspection';
  decision?: string;
};
/** 맡은 지 이 시간이 지나면 서버가 맡기를 자동으로 푼다 (review_claims.CLAIM_TTL) */
export const CLAIM_MINUTES = 30;

export interface ProjectAccessApi {
  flag(id: string, body: Flag): Promise<unknown>;
  members(id: string): Promise<Snapshot>;
  assign(id: string, assignment: Assignment): Promise<unknown>;
  change(id: string, change: AccessChange): Promise<unknown>;
  connections(id: string): Promise<[KeyList, WebhookState]>;
  secondCheck(id: string, settings: CheckSettings): Promise<unknown>;
  /** 지금 적용된 두 사람 확인 비율 (담당자·관리자) */
  checkSettings?(id: string): Promise<CheckSettings>;
  disagreements(
    id: string,
  ): Promise<{ items: { who: string; firstReviewer: string; note: string; at: string }[] }>;
  /** includeClaimed: 다른 사람이 맡은 항목까지 (담당자·관리자만) */
  queue(id: string, options?: { includeClaimed?: boolean }): Promise<{ items: QueueItem[] }>;
  act(id: string, action: Action): Promise<unknown>;
}
export function projectAccessHttp(http: Http): ProjectAccessApi {
  const base = (id: string) => '/projects/' + encodeURIComponent(id);
  const put = (path: string, body: unknown) =>
    http.json(path, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
  return {
    flag: (id, body) => http.post(base(id) + '/review/flag', body),
    members: async (id) => {
      const members: Member[] = [];
      const losingAccess: string[] = [];
      let mode: Snapshot['mode'] = 'team';
      for await (const page of http.pages<Snapshot>(base(id) + '/access', (p) => p.users.length)) {
        mode = page.mode;
        members.push(...page.users);
        losingAccess.push(...page.losingAccess);
      }
      return { mode, users: members, losingAccess };
    },
    assign: (id, b) => put(base(id) + '/access/assignment', b),
    change: (id, b) => put(base(id) + '/access', b),
    connections: (id) =>
      Promise.all([
        http.collection<KeyList>(base(id) + '/inference-keys'),
        http.get<WebhookState>(base(id) + '/decision-webhook'),
      ]),
    secondCheck: (id, b) => put(base(id) + '/review/settings', b),
    checkSettings: (id) => http.get<CheckSettings>(base(id) + '/review/settings'),
    disagreements: (id) => http.collection(base(id) + '/review/disagreements'),
    queue: (id, options) =>
      http.collection(
        base(id) + '/review' + (options?.includeClaimed ? '?includeClaimed=true' : ''),
      ),
    act: (id, b) => http.post(base(id) + '/review/actions', b),
  };
}
