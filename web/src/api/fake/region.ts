import { ApiError } from '../types';
import type {
  InspectionRegionState,
  RegionApi,
  RegionBody,
  RegionChange,
  RegionRecord,
} from '../region';

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export interface FakeRegionDeps {
  speedUp: number;
  /** 화면의 작업 종류 (분류·검출·분할·이상 영역만 검사 영역이 있다) */
  taskOf: (projectId: string) => string;
  activeOf: (projectId: string) => string | null;
  /** 화면에 보일 모델 이름 */
  nameOf?: (projectId: string, modelId: string) => string | null;
  /** 운영 모델을 다시 평가한 횟수 (가짜 어댑터의 다시 평가 기록 수) */
  evaluationsOf: (modelId: string) => number;
  /** 'region-conflict' 장면: 가리면 불량 표시와 겹치는 사진이 있다 */
  conflictScene: boolean;
  /** 담당자가 아니면 바꿀 수 없다 */
  canManage: () => boolean;
}

const SUPPORTED = new Set(['goodbad', 'kinds', 'location', 'segmentation', 'anomaly']);

/** 서버 digest 흉내: 판정에 쓰는 모양과 처리만 (이름·사유는 넣지 않는다) */
function digestOf(r: Pick<RegionRecord, 'include' | 'outside' | 'exclude'>): string {
  const rule = JSON.stringify({
    include: r.include.map((s) => [s.kind, s.points]),
    outside: r.include.length ? r.outside : 'review',
    exclude: r.exclude.map((s) => [s.kind, s.points, s.handling]),
  });
  let h = 2166136261;
  for (let i = 0; i < rule.length; i++) h = Math.imul(h ^ rule.charCodeAt(i), 16777619);
  return (h >>> 0).toString(16).padStart(8, '0').repeat(8);
}

function masked(r: Pick<RegionRecord, 'include' | 'outside' | 'exclude'>) {
  return (
    (r.include.length > 0 && r.outside === 'mask') || r.exclude.some((s) => s.handling === 'mask')
  );
}

function empty(): RegionRecord {
  const r = {
    revision: 0,
    include: [],
    outside: 'review' as const,
    outsideReason: null,
    exclude: [],
    updatedAt: null,
    updatedBy: null,
  };
  return { ...r, digest: digestOf(r), masked: false, whole: true };
}

/**
 * 가짜 검사 영역. 서버와 같은 규칙: 판 번호로 동시 편집을 막고, 가리는 곳에 사유가 있어야 하며,
 * 운영 모델은 학습 때의 영역(판 0)이나 다시 평가한 뒤의 영역으로만 평가된 것으로 본다.
 */
export function createFakeRegion(deps: FakeRegionDeps): RegionApi {
  const regions = new Map<string, RegionRecord>();
  const history = new Map<string, RegionChange[]>();
  /** 모델 → [다시 평가 횟수, 그때의 digest]: 다시 평가하면 그 순간의 영역으로 평가된다 */
  const evaluated = new Map<string, Map<string, number>>();
  const seenEvaluations = new Map<string, number>();

  const statusOf = (projectId: string, r: RegionRecord): InspectionRegionState['activeModel'] => {
    const model = deps.activeOf(projectId);
    if (!model) return null;
    if (!evaluated.has(model)) evaluated.set(model, new Map([[digestOf(empty()), 0]]));
    const found = evaluated.get(model)!;
    const count = deps.evaluationsOf(model);
    if (count > (seenEvaluations.get(model) ?? 0)) {
      seenEvaluations.set(model, count);
      if (!found.has(r.digest)) found.set(r.digest, r.revision);
    }
    const ok = found.has(r.digest);
    return {
      modelId: model,
      modelDisplayName: deps.nameOf?.(projectId, model) ?? null,
      evaluated: ok,
      evaluatedRevisions: [...new Set(found.values())].sort((a, b) => a - b),
      canReevaluate: true,
      passesHeld: !ok,
      approvalBlockedBy: r.masked ? 'inspection_region_hidden' : null,
    };
  };

  const view = (projectId: string): InspectionRegionState => {
    const supported = SUPPORTED.has(deps.taskOf(projectId));
    const r = regions.get(projectId) ?? empty();
    return {
      supported,
      region: r,
      history: [...(history.get(projectId) ?? [])].reverse(),
      activeModel: supported ? statusOf(projectId, r) : null,
      labelConflicts: [],
      labelConflictCount: 0,
      canEdit: supported && deps.canManage(),
    };
  };

  return {
    async getInspectionRegion(projectId) {
      await sleep(120 / deps.speedUp);
      return view(projectId);
    },
    async setInspectionRegion(projectId, body: RegionBody) {
      await sleep(300 / deps.speedUp);
      if (!SUPPORTED.has(deps.taskOf(projectId)))
        throw new ApiError('region_unsupported', '이 검사 유형에는 검사 영역을 정할 수 없습니다.');
      if (!deps.canManage())
        throw new ApiError('forbidden', '프로젝트 담당자만 검사 영역을 바꿀 수 있습니다.');
      const previous = regions.get(projectId) ?? empty();
      if (body.expectedRevision !== previous.revision)
        throw new ApiError(
          'region_changed',
          '확인하는 동안 다른 사람이 검사 영역을 바꿨습니다. 다시 확인하십시오.',
        );
      const include = body.include ?? [];
      const exclude = (body.exclude ?? []).map((s) => ({
        kind: s.kind,
        points: s.points,
        handling: s.handling ?? 'review',
        name: s.name?.trim() || null,
        reason: s.handling === 'mask' ? s.reason?.trim() || null : null,
      }));
      const outside = include.length ? (body.outside ?? 'review') : 'review';
      const outsideReason =
        include.length && outside === 'mask' ? body.outsideReason?.trim() || null : null;
      if (
        (include.length && outside === 'mask' && !outsideReason) ||
        exclude.some((s) => s.handling === 'mask' && !s.reason)
      )
        throw new ApiError('reason_required', '가리는 곳마다 사유를 적으십시오.');
      const shape = { include, outside, exclude } as Pick<
        RegionRecord,
        'include' | 'outside' | 'exclude'
      >;
      if (deps.conflictScene && masked(shape)) {
        throw new ApiError(
          'labels_in_masked_area',
          '가린 영역과 겹치는 불량 표시가 있는 사진이 2장 있습니다: scratch-03.png, scratch-11.png. 영역을 재검으로 바꾸거나 표시를 고친 뒤 다시 하십시오.',
          ['p-scratch-03', 'p-scratch-11'],
        );
      }
      const digest = digestOf(shape);
      if (
        digest === previous.digest &&
        outsideReason === (previous.outsideReason ?? null) &&
        JSON.stringify(exclude) === JSON.stringify(previous.exclude)
      )
        return view(projectId);
      const at = new Date().toISOString();
      const next: RegionRecord = {
        revision: previous.revision + 1,
        include,
        outside,
        outsideReason,
        exclude,
        updatedAt: at,
        updatedBy: '나',
        digest,
        masked: masked(shape),
        whole: !include.length && !exclude.length,
      };
      regions.set(projectId, next);
      const model = deps.activeOf(projectId);
      if (model) {
        // 지금까지의 다시 평가는 이전 영역에 대한 것이다.
        seenEvaluations.set(model, deps.evaluationsOf(model));
        statusOf(projectId, previous);
      }
      history.set(projectId, [
        ...(history.get(projectId) ?? []),
        {
          revision: next.revision,
          digest,
          at,
          actor: '나',
          include: include.length,
          exclude: exclude.length,
          masked: next.masked,
          whole: next.whole,
          note: body.note?.trim() || null,
          activeModelId: model,
          activeModelName: model ? (deps.nameOf?.(projectId, model) ?? null) : null,
        },
      ]);
      return view(projectId);
    },
    regionPreviewUrl: () => null,
  };
}
