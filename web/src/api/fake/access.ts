import type { EffectiveAccess } from '../generated';
import {
  CLAIM_MINUTES,
  type Disagreement,
  type ProjectAccessApi,
  type TodayReview,
  type Snapshot,
  type QueueItem,
} from '../projectAccess';
import { ApiError, type Dataset } from '../types';
import type { FakeLabelHooks } from './labelQuality';

const actions: Record<EffectiveAccess['role'], EffectiveAccess['actions']> = {
  team: ['read', 'label', 'review', 'inspect', 'export', 'operate'],
  admin: ['read', 'label', 'review', 'inspect', 'export', 'operate', 'manage', 'admin'],
  manager: ['read', 'label', 'review', 'inspect', 'export', 'operate', 'manage'],
  labeller: ['label', 'review', 'read', 'export'],
  inspector: ['read', 'review', 'inspect', 'export'],
  viewer: ['read'],
};
export function simulatedAccess(role: string | null): EffectiveAccess {
  const selected =
    role && Object.hasOwn(actions, role) ? (role as EffectiveAccess['role']) : 'team';
  return {
    role: selected,
    actions: actions[selected],
    canSetTeamDefault: selected === 'admin',
    canDesignate: selected === 'admin' || selected === 'manager',
  };
}
export function fakeProjectAccess(
  access: EffectiveAccess,
  dataset: (id: string) => Dataset,
  inspection: (id: string) => QueueItem[],
  scene?: string,
  labels?: FakeLabelHooks,
  /** 끝낸 확인 (되돌리면 fake/index가 다시 연다) */
  completed = new Set<string>(),
  percentages = new Map<string, number>(),
): ProjectAccessApi {
  const secondPick = new Map<string, string>();
  const conflicts = new Map<string, Disagreement[]>();
  /** 첫 확인자의 이름과 의견을 표시하지 않는 두 번째 확인. 서버와 같이 처음에는 켜져 있다. */
  const blindChecks = new Map<string, boolean>();
  /** 부품 직접 확인만으로 하는 합격. 서버와 같이 처음에는 켜져 있다. */
  const partChecks = new Map<string, boolean>();
  const projects = new Map<string, Snapshot>();
  const flags = new Map<string, Map<string, QueueItem>>();
  let nextFlag = 0;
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
          { username: '민수', userId: 'member', role: 'team', usesDefault: true },
          // 큰 팀(scene=many): 합성 이름 24명, 몇 명은 역할이 있다
          ...(scene === 'many'
            ? Array.from({ length: 24 }, (_, i) => ({
                username: `작업자 ${String(i + 1).padStart(2, '0')}`,
                userId: `worker${i + 1}`,
                role: (['team', 'labeller', 'inspector', 'viewer'] as const)[i % 4]!,
                usesDefault: i % 4 === 0,
              }))
            : []),
        ],
        losingAccess: [],
      };
      projects.set(id, s);
    }
    return s;
  }
  /** 서버처럼: 첫 확인자의 이름과 의견을 표시하지 않는 설정이면 합격·불합격 검사의 첫 의견을 보내지 않는다. 이름은 맡은 뒤에 뺀다. */
  function hideFirst(id: string, item: QueueItem): QueueItem {
    if (item.kind !== 'second' || item.source !== 'inspection' || item.sorting) return item;
    // ?review=second-inspection-shown: 첫 확인자의 이름과 의견을 표시하는 프로젝트
    if ((blindChecks.get(id) ?? scene !== 'second-inspection-shown') === false) return item;
    const rest = { ...item, blind: true };
    delete rest.decision;
    if (rest.claimedBy) delete rest.firstReviewer;
    return rest;
  }
  function manage() {
    if (!access.actions.includes('manage')) throw Error('이 작업에 필요한 권한이 없습니다.');
  }
  const api: ProjectAccessApi = {
    async today(ids) {
      const result: TodayReview = { groups: {}, unavailable: {} };
      for (const id of ids) {
        try {
          result.groups[id] = (await api.queue(id, { summary: true })).items;
        } catch (error) {
          result.unavailable[id] =
            error instanceof ApiError && error.code === 'review_origin_missing'
              ? 'review_origin_missing'
              : 'unavailable';
        }
        // ?review=left-out: 검사 파일 두 개를 읽을 수 없다
        if (scene === 'left-out')
          result.leftOut = { ...result.leftOut, [id]: { inspections: 2, photos: 1284 } };
      }
      return result;
    },
    async flag(id, b) {
      if (!access.actions.includes('label')) throw Error('이 작업에 필요한 권한이 없습니다.');
      const items = flags.get(id) ?? new Map<string, QueueItem>();
      const reason = b.reason.trim();
      if (!reason) throw new ApiError('missing_reason', '확인이 필요한 이유를 입력하십시오.');
      for (const question of items.values()) {
        if (question.photoId === b.photoId && question.reason === reason) return;
      }
      const key = 'expert/' + b.photoId + '/' + ++nextFlag;
      items.set(key, {
        id: key,
        kind: 'expert',
        photoId: b.photoId,
        reason,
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
        losingAccess: s.users
          .filter((u) => s.mode === 'team' && u.usesDefault)
          .map((u) => u.userId),
      };
    },
    async assign(id, b) {
      manage();
      const s = snapshot(id);
      const user = s.users.find((u) => u.userId === b.userId);
      if (user) {
        user.usesDefault = b.role == null;
        user.role = b.role ?? (s.mode === 'team' ? (s.defaultRole ?? 'team') : null);
      }
    },
    async change(id, b) {
      manage();
      const s = snapshot(id);
      s.mode = b.mode;
      if (b.defaultRole) s.defaultRole = b.defaultRole;
      for (const u of s.users)
        if (u.usesDefault) u.role = b.mode === 'team' ? (s.defaultRole ?? 'team') : null;
    },
    async connections() {
      manage();
      return [{ items: [] }, { enabled: false, url: null, pendingCount: 0, attempts: [] }];
    },
    async secondCheck(id, settings) {
      manage();
      // 서버처럼: 읽은 값이 그 사이에 바뀌었으면 아무것도 저장하지 않는다.
      const now = await api.checkSettings!(id);
      const seen = Object.entries(settings.expected ?? {});
      if (seen.some(([name, value]) => value != null && now[name as keyof typeof now] !== value))
        throw new ApiError(
          'review_settings_changed',
          '다른 담당자가 기준을 변경했습니다. 화면을 새로 고친 뒤 변경할 값을 다시 입력하십시오.',
        );
      if (typeof settings.secondCheckPercent === 'number')
        percentages.set(id, settings.secondCheckPercent);
      if (typeof settings.secondCheckBlind === 'boolean')
        blindChecks.set(id, settings.secondCheckBlind);
      if (typeof settings.partCheckAllowed === 'boolean')
        partChecks.set(id, settings.partCheckAllowed);
      return api.checkSettings!(id);
    },
    async checkSettings(id) {
      manage();
      return {
        secondCheckPercent: percentages.get(id) ?? 0,
        secondCheckBlind: blindChecks.get(id) ?? scene !== 'second-inspection-shown',
        partCheckAllowed: partChecks.get(id) ?? true,
      };
    },
    async raisePreview(id, percent) {
      manage();
      const current = percentages.get(id) ?? 0;
      // 데모 프로젝트에는 한 사람이 합격으로 확정한 이전 판정이 없다.
      return {
        secondCheckPercent: percent,
        current,
        waiting: 0,
        fallen: 0,
        ended: 0,
        deleted: 0,
        standing: 0,
        passFolder: 0,
        copies: 0,
        lineAnswers: 0,
        notices: 0,
      };
    },
    async reviewPace(_id, start, end) {
      manage();
      return {
        start,
        end,
        items: [
          { reviewer: '민수', decisions: 42, underOneSecond: 3, unmeasured: 1 },
          { reviewer: '관리자', decisions: 18, underOneSecond: 0, unmeasured: 0 },
        ],
      };
    },
    async disagreements(id) {
      manage();
      return { items: conflicts.get(id) ?? [] };
    },
    async queue(id, options) {
      if (options?.includeClaimed) manage();
      const d = dataset(id);
      const photos = Object.values(d.photos);
      // 표본 사진은 처음 고른 것을 유지한다 (반려로 확인 전 상태가 되어도 다른 사진으로 바뀌지 않는다)
      const picked = secondPick.get(id);
      const selected =
        (picked ? photos.find((p) => p.id === picked) : undefined) ??
        photos.find((p) =>
          d.kind === 'classification'
            ? !d.unlabeled.includes(p.id)
            : d.kind === 'detection'
              ? d.annotations[p.id]?.reviewed
              : d.masks[p.id]?.reviewed,
        );
      if (selected) secondPick.set(id, selected.id);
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
      // 두 번째 확인에서 반려된 사진: 다시 확인할 이름표 확인으로 (반려 사유와 함께)
      const rejected = access.actions.includes('label') ? (labels?.rejected(id) ?? []) : [];
      const rejectedIds = new Set(rejected.map((r) => r.photoId));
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
          ? inspection(id)
              .filter((item) => !completed.has(id + '/' + item.id))
              .map((item) => ({
                ...hideFirst(id, item),
                claimedBy: claims.has(id + '/' + item.id) ? '나' : null,
                claimedAt: mineAt(id + '/' + item.id),
              }))
          : []),
        ...rejected.map(
          (r) =>
            ({
              id: 'photo/' + r.photoId,
              kind: 'photo',
              photoId: r.photoId,
              claimedBy: claims.has(id + '/photo/' + r.photoId) ? '나' : null,
              claimedAt: mineAt(id + '/photo/' + r.photoId),
              rejection: {
                reasons: r.reasons,
                note: r.note,
                by: '나',
                at: r.at,
                firstReviewer: '민수',
                previousLabel: r.previousLabel,
              },
            }) satisfies QueueItem,
        ),
        ...(access.actions.includes('label')
          ? ids
              .filter((photoId) => !rejectedIds.has(photoId))
              .map(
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
          .filter((item) => !options?.source || options.source === item.source)
          .filter(
            (item) =>
              !options?.without?.includes(item.id) &&
              (options?.rejects === undefined ||
                options.rejects === (item.confirmsReject === true)),
          )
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
      const key = id + '/' + b.item;
      const old = b.expectedClaim;
      if (
        old &&
        (old === 'mine'
          ? !claims.has(key)
          : old.claimedBy !== (claims.has(key) ? '나' : heldByOther.has(key) ? '민수' : null) ||
            old.claimedAt !== (mineAt(key) ?? heldByOther.get(key)))
      ) {
        throw new ApiError(
          'review_claim_changed',
          '검토 배정이 바뀌었습니다. 맡은 사람과 시각을 다시 확인하십시오.',
        );
      }
      if (b.item.startsWith('second/inspection/') && claims.has(key)) {
        const first = inspection(id).find((item) => item.id === b.item);
        const blindCheck = !!first && hideFirst(id, first).blind === true;
        if (b.action === 'decide') {
          if (!first || first.sorting || (b.verdict !== 'OK' && b.verdict !== 'NG'))
            throw new ApiError(
              'invalid_review',
              '합격·불합격 검사 사진의 두 사람 확인에서만 판정을 직접 고를 수 있습니다.',
            );
          b = { ...b, action: b.verdict === first.decision ? 'agree' : 'disagree' };
        } else if ((b.action === 'agree' || b.action === 'disagree') && blindCheck) {
          throw new ApiError(
            'blind_second_check',
            '첫 확인자의 이름과 의견을 표시하지 않는 설정입니다. 화면을 다시 열어 판정을 고르십시오.',
          );
        }
      }
      if ((b.action === 'agree' || b.action === 'disagree') && claims.has(key)) {
        labels?.checkDecision(id, b.item, b.action, b.reasons ?? [], b.note ?? '');
        completed.add(key);
        labels?.decided(id, b.item, b.action, b.reasons ?? [], b.note ?? '');
        if (b.action === 'disagree')
          conflicts.set(id, [
            ...(conflicts.get(id) ?? []),
            {
              who: '나',
              firstReviewer: '민수',
              note: b.note ?? '',
              at: new Date().toISOString(),
              source: b.item.split('/')[1],
            },
          ]);
      }
      if (b.action === 'resolve' && claims.has(key)) flags.get(id)?.delete(b.item);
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
        if (
          /^(second\/inspection|inspection|blocked)\//.test(b.item) &&
          (completed.has(key) || !inspection(id).some((item) => item.id === b.item))
        )
          throw new ApiError('not_found', '검토 항목을 찾을 수 없습니다.');
        claims.add(key);
        if (!claimedAt.has(key)) claimedAt.set(key, new Date().toISOString());
      } else {
        claims.delete(key);
        claimedAt.delete(key);
      }
    },
  };
  return api;
}
