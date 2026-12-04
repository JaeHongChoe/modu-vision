import type { EffectiveAccess } from '../generated';
import {
  CLAIM_MINUTES,
  type ProjectAccessApi,
  type Snapshot,
  type QueueItem,
} from '../projectAccess';
import { ApiError, type Dataset } from '../types';

const actions: Record<EffectiveAccess['role'], EffectiveAccess['actions']> = {
  team: ['read', 'label', 'review', 'inspect', 'operate'],
  admin: ['read', 'label', 'review', 'inspect', 'operate', 'manage', 'admin'],
  manager: ['read', 'label', 'review', 'inspect', 'operate', 'manage'],
  labeller: ['label', 'review', 'read'],
  inspector: ['read', 'review', 'inspect'],
  viewer: ['read'],
};
export function simulatedAccess(role: string | null): EffectiveAccess {
  const selected =
    role && Object.hasOwn(actions, role) ? (role as EffectiveAccess['role']) : 'team';
  return { role: selected, actions: actions[selected] };
}
export function fakeProjectAccess(
  access: EffectiveAccess,
  dataset: (id: string) => Dataset,
  inspection: (id: string) => QueueItem[],
  scene?: string,
): ProjectAccessApi {
  const completed = new Set<string>();
  const conflicts = new Map<
    string,
    { who: string; firstReviewer: string; note: string; at: string }[]
  >();
  const percentages = new Map<string, number>();
  const projects = new Map<string, Snapshot>();
  const flags = new Map<string, Map<string, QueueItem>>();
  const claims = new Set<string>();
  /** 맡은 시각 (항목 열쇠 → ISO) */
  const claimedAt = new Map<string, string>();
  /** 다른 사람(민수)이 12분 전에 맡은 항목. 넘겨받으면 내 것이 된다. */
  const heldByOther = new Map<string, string>();
  const mineAt = (key: string) => claimedAt.get(key) ?? null;
  const seededHold = new Set<string>();
  function snapshot(id: string) {
    let s = projects.get(id);
    if (!s) {
      s = {
        mode: 'team',
        users: [
          { username: '관리자', userId: 'admin', role: 'admin' },
          { username: '민수', userId: 'member', role: 'team' },
          // 큰 팀(scene=many): 합성 이름 24명, 몇 명은 역할이 있다
          ...(scene === 'many'
            ? Array.from({ length: 24 }, (_, i) => ({
                username: `작업자 ${String(i + 1).padStart(2, '0')}`,
                userId: `worker${i + 1}`,
                role: (['team', 'labeller', 'inspector', 'viewer'] as const)[i % 4]!,
              }))
            : []),
        ],
        losingAccess: [],
      };
      projects.set(id, s);
    }
    return s;
  }
  function manage() {
    if (!access.actions.includes('manage')) throw Error('이 작업에 필요한 권한이 없습니다.');
  }
  return {
    async flag(id, b) {
      if (!access.actions.includes('label')) throw Error('이 작업에 필요한 권한이 없습니다.');
      const items = flags.get(id) ?? new Map<string, QueueItem>();
      const key = 'expert/' + b.photoId;
      items.set(key, {
        id: key,
        kind: 'expert',
        photoId: b.photoId,
        reason: b.reason,
        claimedBy: null,
      });
      flags.set(id, items);
    },
    async members(id) {
      manage();
      if (scene === 'loading') await new Promise((resolve) => setTimeout(resolve, 3000));
      if (scene === 'error') throw Error('서버에 연결할 수 없습니다.');
      const s = snapshot(id);
      return {
        ...s,
        users: s.users.map((u) => ({ ...u })),
        losingAccess: s.users.filter((u) => u.role === 'team').map((u) => u.userId),
      };
    },
    async assign(id, b) {
      manage();
      const s = snapshot(id);
      const user = s.users.find((u) => u.userId === b.userId);
      if (user) user.role = b.role ?? (s.mode === 'team' ? 'team' : null);
    },
    async change(id, b) {
      manage();
      const s = snapshot(id);
      s.mode = b.mode;
      for (const u of s.users)
        if (!u.role || u.role === 'team') u.role = b.mode === 'team' ? 'team' : null;
    },
    async connections() {
      manage();
      return [{ items: [] }, { enabled: false, url: null, pendingCount: 0, attempts: [] }];
    },
    async secondCheck(id, settings) {
      manage();
      percentages.set(id, settings.secondCheckPercent);
    },
    async checkSettings(id) {
      manage();
      return { secondCheckPercent: percentages.get(id) ?? 0 };
    },
    async disagreements(id) {
      manage();
      return { items: conflicts.get(id) ?? [] };
    },
    async queue(id, options) {
      if (options?.includeClaimed) manage();
      const d = dataset(id);
      const photos = Object.values(d.photos);
      const selected = photos.find((p) =>
        d.kind === 'classification'
          ? !d.unlabeled.includes(p.id)
          : d.kind === 'detection'
            ? d.annotations[p.id]?.reviewed
            : d.masks[p.id]?.reviewed,
      );
      const secondId = 'second/photo/' + selected?.id + '/1';
      const second: QueueItem[] =
        selected &&
        (scene === 'second' || percentages.get(id) === 100) &&
        access.actions.includes('label') &&
        !completed.has(id + '/' + secondId)
          ? [
              {
                kind: 'second',
                id: secondId,
                firstReviewer: '민수',
                source: 'photo',
                decision:
                  d.kind === 'classification'
                    ? (d.labels.find((l) => l.photoIds.includes(selected.id))?.name ?? 'confirmed')
                    : 'confirmed',
                claimedBy: claims.has(id + '/' + secondId) ? '나' : null,
                claimedAt: mineAt(id + '/' + secondId),
              },
            ]
          : [];
      const ids =
        d.kind === 'classification'
          ? d.unlabeled
          : d.photos
              .filter(
                (p) => !(d.kind === 'detection' ? d.annotations[p.id] : d.masks[p.id])?.reviewed,
              )
              .map((p) => p.id);
      // 담당자에게만: 민수가 맡은 이름표 확인 하나 (맡은 지 12분). 다른 사람의 목록에는 나오지 않는다.
      // 맡은 확인 접힘을 처음 열 때 만든다 (오늘의 목록 수는 그대로 둔다).
      const firstOpen = ids[0];
      if (options?.includeClaimed && firstOpen && !seededHold.has(id)) {
        seededHold.add(id);
        heldByOther.set(
          id + '/photo/' + firstOpen,
          new Date(Date.now() - 12 * 60000).toISOString(),
        );
      }
      const all: QueueItem[] = [
        ...second,
        ...(access.actions.includes('manage')
          ? Array.from(flags.get(id)?.values() ?? []).map((item) => ({
              ...item,
              claimedBy: claims.has(id + '/' + item.id) ? '나' : null,
              claimedAt: mineAt(id + '/' + item.id),
            }))
          : []),
        ...(access.actions.includes('inspect')
          ? inspection(id).map((item) => ({
              ...item,
              claimedBy: claims.has(id + '/' + item.id) ? '나' : null,
              claimedAt: mineAt(id + '/' + item.id),
            }))
          : []),
        ...(access.actions.includes('label')
          ? ids.map(
              (photoId) =>
                ({
                  id: 'photo/' + photoId,
                  kind: 'photo',
                  photoId,
                  claimedBy: claims.has(id + '/photo/' + photoId)
                    ? '나'
                    : heldByOther.has(id + '/photo/' + photoId)
                      ? '민수'
                      : null,
                  claimedAt:
                    mineAt(id + '/photo/' + photoId) ??
                    heldByOther.get(id + '/photo/' + photoId) ??
                    null,
                }) satisfies QueueItem,
            )
          : []),
      ];
      return {
        items: all
          .filter(
            (item) => options?.includeClaimed || item.claimedBy === null || item.claimedBy === '나',
          )
          .map((item) => ({
            ...item,
            // 서버처럼 자동 해제 시각을 준다 (맡은 시각 + 30분, 맡지 않았으면 null)
            claimExpiresAt:
              item.claimedBy && item.claimedAt
                ? new Date(Date.parse(item.claimedAt) + CLAIM_MINUTES * 60000).toISOString()
                : null,
            ...(item.photoId && !item.photoName && d.kind === 'classification'
              ? { photoName: d.photos[item.photoId]?.file ?? null }
              : {}),
          })),
      };
    },
    async act(id, b) {
      if (!access.actions.includes('review')) throw Error('이 작업에 필요한 권한이 없습니다.');
      if ((b.action === 'agree' || b.action === 'disagree') && claims.has(id + '/' + b.item)) {
        completed.add(id + '/' + b.item);
        if (b.action === 'disagree')
          conflicts.set(id, [
            ...(conflicts.get(id) ?? []),
            { who: '나', firstReviewer: '민수', note: b.note ?? '', at: new Date().toISOString() },
          ]);
      }
      if (b.action === 'resolve' && claims.has(id + '/' + b.item)) flags.get(id)?.delete(b.item);
      const key = id + '/' + b.item;
      if (b.action === 'takeover') {
        manage();
        if (!heldByOther.has(key))
          throw new ApiError('invalid_review', '다른 사람이 맡은 항목을 선택하십시오.');
        heldByOther.delete(key);
        claims.add(key);
        claimedAt.set(key, new Date().toISOString());
        return;
      }
      if (b.action === 'release' && heldByOther.has(key)) {
        // 서버처럼: 다른 사람의 맡음은 담당자·관리자만 푼다. 그 밖은 403 claim_release_forbidden.
        if (!access.actions.includes('manage'))
          throw new ApiError(
            'claim_release_forbidden',
            '다른 사람이 맡은 확인은 프로젝트 담당자나 관리자만 풀 수 있습니다. 맡은 사람에게 해제를 요청하십시오.',
          );
        heldByOther.delete(key);
        return;
      }
      if (b.action === 'claim') {
        if (heldByOther.has(key)) throw new ApiError('claimed', '다른 사람이 검토 중입니다.');
        claims.add(key);
        if (!claimedAt.has(key)) claimedAt.set(key, new Date().toISOString());
      } else {
        claims.delete(key);
        claimedAt.delete(key);
      }
    },
  };
}
