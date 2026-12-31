import type { PassCriterion, PassLineAdvice, ReentryEvidence } from './generated';

/**
 * 자동 합격의 근거. 서버의 validationPolicy(분류: 결과·프로젝트, 이상 영역: 결과 사실·프로젝트)를 화면 모양으로 옮긴다.
 * 서버 계약: docs/rebuild/quality-defaults.md "분류 결과와 화면 계약", backend/api/v2/classification_gate.py.
 * 숫자를 지어내지 않는다: 서버가 주지 않은 값은 null로 두고 화면은 그 줄을 말하지 않는다.
 */

/** 검증 순위의 상위 구간에서 찾은 불량 (경계 동점은 모두 포함). 현장 보증값이 아니다. */
export interface CaptureRow {
  /** 0.05 · 0.10 · 0.25 · 0.50 */
  fraction: number;
  /** 상위 구간에서 사람이 본 사진 수 */
  reviewed: number;
  /** 순위에 든 전체 사진 수 */
  total: number;
  defectsFound: number;
  totalDefects: number;
}

/** 자동 합격을 보류한 이유 (서버 code). 모르는 code도 그대로 둔다. */
export type HoldReason =
  | 'miss_bound_exceeded'
  | 'independent_defect_missed'
  | 'no_independent_defect_check'
  | 'calibration_defect_missed'
  | 'normal_label_changed'
  | 'no_training_pass_cutoff'
  | 'trained_from_nothing'
  | 'model_without_pass_cutoff'
  | 'label_added_after_training'
  | 'more_than_two_labels'
  | 'redesignation_confirmation_required'
  | (string & {});

/** 다시 학습해 자동 합격을 열 수 있는 모델. null이면 이 프로젝트에서는 열 수 없다 */
export type CutoffRemedy = 'fast_classifier' | null;

export interface PassEvidence {
  /** 허용 창을 열 때 확인한 정책·판정 이력·현장 근거의 버전입니다. */
  releaseRevision?: string;
  regionRevision?: number;
  passCriterion?: Pick<PassCriterion, 'rule'> & Partial<PassCriterion>;
  /** 합격선이 없는 모델: 원인과 할 일을 서버가 문장으로 준다. 다시 학습해도 열 수 없으면 retrain이 false다. */
  passLine?: PassLineAdvice;
  /** 근거를 계산한 모델. 조기 허용은 이 모델(가장 최근 모델)에만 보낸다. */
  modelId: string | null;
  /** 자동 합격 판단에 쓴 합격 기준 (0~1). 조기 허용 요청에 그대로 보낸다. */
  threshold: number | null;
  /** 보류 이유. null이면 자동 합격이 열려 있다. */
  reason: HoldReason | null;
  /** 합격 기준을 정하지 못하는 모델의 자동 합격을 여는 길 (서버 classification_gate.cutoff_remedy). 없으면 열 길이 없다 */
  remedy?: CutoffRemedy;
  /** 담당자가 근거 부족을 알고 먼저 허용한 기록 (감사 기록). 기준·근거가 바뀌면 서버가 지운다. */
  override: { actor: string; at: number; writtenReason?: string } | null;
  /** 보류 사유를 확인할 수 없거나 전수 재검과 모순되어 허용으로 단정할 수 없는 정책 */
  incompleteOpenPolicy?: true;
  /** 프로젝트의 놓친 불량 비율 목표 (0~1) */
  missRateTarget: number;
  /** 기본값과 서버에서 읽은 목표를 구별한다. */
  missRateTargetKnown?: boolean;
  /** 자동 합격의 근거로 센 불량 부품 수. 현장 근거를 쓰는 서버는 현장 부품만 센다. */
  defects: number | null;
  /** 그중 합격 기준을 넘어 합격으로 빠져나간 묶음 수 */
  misses: number | null;
  /** 미검률의 단측 95% 상한 (0~1). 불량이 없으면 null */
  upper95: number | null;
  /** 이후 놓치는 불량이 없을 때 자동 합격을 열기까지 더 필요한 불량 묶음 수 */
  needed: number | null;
  /** 이상 영역: 양품만으로 기준을 정해 불량 검증이 없다 */
  onlyGood: boolean;
  /** 이상 영역: 재검으로 보낼 양품 비율 (0~1) */
  targetReviewShare: number | null;
  /** 재검 목록(사람이 볼 사진)의 상위 구간에서 찾은 불량. 서버가 주지 않으면 빈 목록 */
  reviewRanking: CaptureRow[];
  /**
   * 근거 중 학습 때 검증한 몫 (validationDefects·validationMisses). defects·misses는 현장에서 확인한 불량만 센다.
   * 현장 근거 계약이 없는 이전 서버는 없음(undefined).
   */
  validation?: { defects: number; misses: number | null } | null;
  /** 현장에서 사람이 확인한 근거 (fieldEvidence). 이전 서버는 없음 */
  field?: FieldCounts | null;
  /** 운영 모델 재지정 뒤 새로 접수한 독립 묶음의 확인 결과 */
  reentry?: ReentryEvidence | null;
  /** 검증된 허용인가. 양품만으로 시작한 모델은 열려 있어도 false다. 이전 서버는 없음 */
  verified?: boolean | null;
  /** 다시 닫힌 이유 (confirmed_pass_miss, field_pass_miss, field_gate_closed). 닫히지 않았으면 null */
  closedAgainReason?: string | null;
  /** 이 프로젝트에 등록된 모델·합격선 단위 수와 그중 현장 검증으로 열린 수 (registeredUnits·verifiedOpenedUnits). 이전 서버는 없음 */
  units?: { registered: number; opened: number } | null;
}

/**
 * 현장 확인의 근거 (서버 fieldEvidence). 같은 부품의 사진은 한 묶음으로 센다.
 * 계약: docs/rebuild/api-v2.md "모델 결과의 operatingEvidence", docs/rebuild/field-evidence.md.
 */
export interface FieldCounts {
  /** 삭제한 검사의 미확인 기록으로 근거를 모두 대조할 수 없다. */
  deletedReview?: boolean;
  /** 삭제한 검사에서 한 사람이 합격으로 확정했으나 두 번째 확인을 받을 수 없는 사진 수 */
  deletedSecondChecks?: number;
  /** 마지막 판정에 필요한 동의가 없어 막은 불량으로 셀 수 없는 사진 수 */
  secondChecksPending?: number;
  waitingForReview?: {
    runId: string | null;
    rowId: string | null;
    decisionId: string | null;
    secondCheck?: boolean;
    /** 이 사진이 사람을 기다리는 까닭 (검사 사진의 returnedFor와 같은 값). 아직 아무도 판정하지 않았으면 없다 */
    returnedFor?: string;
    /** 이 사진 때문에 caught에 아직 들어가지 않은 불량 부품 수 (이 사진의 부품도 불량이면 포함). 서버가 세지 않으면 없다 */
    heldCaught?: number;
  };
  /** 모델이 막은 불량 묶음 (도착 순서로 앞선 확인이 모두 끝난 것만) */
  caught: number;
  /** 모델이라면 합격시켰을 불량 묶음 */
  missed: number;
  /** 양품으로 확인한 묶음 (작업량이지 근거가 아니다) */
  confirmedGood: number;
  /** 부품 식별자 없이 비슷한 사진으로 묶었다 (실제 부품 수와 다를 수 있다) */
  approximateUnits: boolean;
  /** 자동 합격을 연 뒤 무작위로 뽑은 표본 */
  auditBundles: number;
  auditCaught: number;
  /** 표본 적중 중 상한에 실제로 넣은 수 */
  auditEligibleCaught: number;
  auditMissed: number;
  auditGood: number;
  auditPending: number;
  /** 표본 대기는 사진 수가 아닌 묶음 수다. 값이 손상되거나 없으면 비어 있다고 단정하지 않는다. */
  auditPendingKnown?: boolean;
  /** 프로젝트 상세의 대기 표본 중 가장 이른 기한(Unix 초). 추첨 뒤 설정을 바꿔도 유지된다. */
  pendingDeadline?: number | null;
  auditUpper95: number | null;
  /** 연 뒤 표본 밖에서 사람이 확인한 수 (근거에 넣지 않는다) */
  unsampledConfirmations: number;
  unsampledGood: number;
  unsampledDefects: number;
  /** 열려 있는 동안 합격으로 빠져나간 불량이 사람 확인으로 드러났다 */
  observedPassMiss: boolean;
  /** 마지막 확인 변경 시각 (UTC ISO) */
  lastChange: string | null;
}

const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);

function rows(v: unknown): CaptureRow[] {
  if (!Array.isArray(v)) return [];
  const out: CaptureRow[] = [];
  for (const r of v as Record<string, unknown>[]) {
    const fraction = num(r?.fraction);
    const reviewed = num(r?.reviewed);
    const total = num(r?.total);
    const found = num(r?.defectsFound);
    const all = num(r?.totalDefects);
    if (fraction === null || reviewed === null || total === null || found === null || all === null)
      continue;
    out.push({ fraction, reviewed, total, defectsFound: found, totalDefects: all });
  }
  return out;
}

const int = (v: unknown): number => num(v) ?? 0;

/** 서버 fieldEvidence → 화면 모양. 모양이 아니면 null */
export function fieldCounts(v: unknown): FieldCounts | null {
  if (!v || typeof v !== 'object') return null;
  const f = v as Record<string, unknown>;
  if (num(f.caught) === null || num(f.missed) === null) return null;
  const deadline = num(f.pendingDeadline);
  const waiting = f.waitingForReview as Record<string, unknown> | null | undefined;
  return {
    ...(f.deletedReview === true ? { deletedReview: true } : {}),
    ...(int(f.deletedSecondChecks) > 0 ? { deletedSecondChecks: int(f.deletedSecondChecks) } : {}),
    ...(waiting && typeof waiting === 'object'
      ? {
          waitingForReview: {
            ...(waiting.secondCheck === true ? { secondCheck: true } : {}),
            ...(typeof waiting.returnedFor === 'string'
              ? { returnedFor: waiting.returnedFor }
              : {}),
            ...(int(waiting.heldCaught) > 0 ? { heldCaught: int(waiting.heldCaught) } : {}),
            runId: typeof waiting.runId === 'string' ? waiting.runId : null,
            rowId:
              typeof waiting.rowId === 'string' || typeof waiting.rowId === 'number'
                ? String(waiting.rowId)
                : null,
            decisionId: typeof waiting.decisionId === 'string' ? waiting.decisionId : null,
          },
        }
      : {}),
    ...(typeof f.secondChecksPending === 'number' &&
    Number.isSafeInteger(f.secondChecksPending) &&
    f.secondChecksPending > 0
      ? { secondChecksPending: f.secondChecksPending }
      : {}),
    caught: int(f.caught),
    missed: int(f.missed),
    confirmedGood: int(f.confirmedGood),
    approximateUnits: f.approximateUnits === true,
    auditBundles: int(f.auditBundles),
    auditCaught: int(f.auditCaught),
    auditEligibleCaught: int(f.auditEligibleCaught),
    auditMissed: int(f.auditMissed),
    auditGood: int(f.auditGood),
    auditPending: int(f.auditPending),
    auditPendingKnown: Number.isSafeInteger(f.auditPending) && int(f.auditPending) >= 0,
    pendingDeadline:
      deadline !== null && deadline > 0 && Number.isFinite(new Date(deadline * 1000).getTime())
        ? deadline
        : null,
    auditUpper95: num(f.auditUpper95),
    unsampledConfirmations: int(f.unsampledConfirmations),
    unsampledGood: int(f.unsampledGood),
    unsampledDefects: int(f.unsampledDefects),
    observedPassMiss: f.observedPassMiss === true,
    lastChange: typeof f.lastChange === 'string' ? f.lastChange : null,
  };
}

/** 누적 현장 근거와 따로 센 재지정 이후의 묶음이다. 모르는 수를 0으로 보이지 않는다. */
function readReentry(value: unknown): ReentryEvidence | null {
  if (!value || typeof value !== 'object') return null;
  const { since, caught, missed, confirmedGood, missRateUpper95, additionalZeroMissDefectsNeeded } =
    value as Partial<ReentryEvidence>;
  const count = (v: unknown): v is number =>
    typeof v === 'number' && Number.isSafeInteger(v) && v >= 0;
  if (
    typeof since !== 'number' ||
    since < 0 ||
    !Number.isFinite(new Date(since * 1000).getTime()) ||
    !count(caught) ||
    !count(missed) ||
    !count(confirmedGood) ||
    !(additionalZeroMissDefectsNeeded === null || count(additionalZeroMissDefectsNeeded)) ||
    (missRateUpper95 !== null &&
      !(typeof missRateUpper95 === 'number' && missRateUpper95 >= 0 && missRateUpper95 <= 1))
  )
    return null;
  return { since, caught, missed, confirmedGood, missRateUpper95, additionalZeroMissDefectsNeeded };
}

/** 현장 근거 계약의 몫: 서버가 그 필드를 보냈을 때만 값이 있다 (보내지 않은 필드는 결과에 넣지 않는다). */
function fieldParts(p: Record<string, unknown>): Partial<PassEvidence> {
  const out: Partial<PassEvidence> = {};
  if (typeof p.releaseRevision === 'string') out.releaseRevision = p.releaseRevision;
  if (typeof p.regionRevision === 'number') out.regionRevision = p.regionRevision;
  const line = p.passLine as Partial<PassLineAdvice> | null | undefined;
  if (
    (line?.cause === 'model_kind' || line?.cause === 'training_photos') &&
    typeof line.retrain === 'boolean' &&
    typeof line.advice === 'string'
  )
    out.passLine = { cause: line.cause, retrain: line.retrain, advice: line.advice };
  const criterion = p.passCriterion as Partial<PassCriterion> | null | undefined;
  if (
    criterion?.rule &&
    ['held', 'stored_evaluation', 'legacy_allowance', 'manager_exception'].includes(criterion.rule)
  )
    out.passCriterion = {
      rule: criterion.rule,
      reason: criterion.reason,
      ...(typeof criterion.approvalRevision === 'string'
        ? { approvalRevision: criterion.approvalRevision }
        : {}),
      ...(criterion.ruleRevision == null ? {} : { ruleRevision: criterion.ruleRevision }),
      ...(criterion.exceptionEnabled == null
        ? {}
        : { exceptionEnabled: criterion.exceptionEnabled }),
      minimumDefects: criterion.minimumDefects,
      exceptionReason: criterion.exceptionReason,
      facts: criterion.facts,
    };
  const config = (p.fieldConfig ?? null) as Record<string, unknown> | null;
  const vd = num(p.validationDefects) ?? num(config?.validationDefects);
  const vm = num(p.validationMisses) ?? num(config?.validationMisses);
  if (vd !== null && Number.isSafeInteger(vd) && vd >= 0)
    out.validation = {
      defects: vd,
      misses: vm !== null && Number.isSafeInteger(vm) && vm >= 0 && vm <= vd ? vm : null,
    };
  if ('fieldEvidence' in p) out.field = fieldCounts(p.fieldEvidence);
  if ('reentryEvidence' in p) out.reentry = readReentry(p.reentryEvidence);
  if ('verified' in p) out.verified = typeof p.verified === 'boolean' ? p.verified : null;
  if ('closedAgainReason' in p)
    out.closedAgainReason = typeof p.closedAgainReason === 'string' ? p.closedAgainReason : null;
  const registered = num(p.registeredUnits);
  if (registered !== null) out.units = { registered, opened: num(p.verifiedOpenedUnits) ?? 0 };
  return out;
}

/**
 * 서버 정책 → 근거. 위험 상한을 계산하는 정책(분류의 학습 합격선, 이상 영역 정책 3판)이거나
 * 양품만으로 정한 이상 영역일 때만 근거를 만든다. 이전 정책이면 null (기존 보류 안내를 쓴다).
 */
export function passEvidenceFromPolicy(
  policy: Record<string, unknown> | null | undefined,
  modelId: string | null = null,
): PassEvidence | null {
  if (!policy || typeof policy !== 'object') return null;
  const onlyGood = policy.onlyGoodCalibration === true;
  if (!('missRateUpper95' in policy) && !onlyGood) return null;
  const target = num(policy.missRateTarget);
  const reason = typeof policy.reason === 'string' ? policy.reason : null;
  const expectsReviewFlag = 'reviewAllNormal' in policy || 'fieldEvidence' in policy;
  const incompleteOpenPolicy =
    !reason && (policy.reason !== null || (expectsReviewFlag && policy.reviewAllNormal !== false));
  const rawOverride = policy.autoOkOverride as Record<string, unknown> | null | undefined;
  const override =
    rawOverride && rawOverride.enabled !== false && typeof rawOverride.actor === 'string'
      ? {
          actor: rawOverride.actor,
          at: num(rawOverride.at) ?? 0,
          ...(typeof rawOverride.writtenReason === 'string'
            ? { writtenReason: rawOverride.writtenReason }
            : {}),
        }
      : null;
  return {
    modelId: typeof policy.modelId === 'string' ? policy.modelId : modelId,
    // 분류는 effectiveThreshold, 이상 영역은 threshold(= 합격 기준)
    threshold: num(policy.effectiveThreshold) ?? num(policy.threshold),
    reason,
    ...(policy.remedy === 'fast_classifier' ? { remedy: policy.remedy } : {}),
    override,
    ...(incompleteOpenPolicy ? { incompleteOpenPolicy: true as const } : {}),
    missRateTarget: target ?? 0.05,
    missRateTargetKnown: target !== null,
    defects: num(policy.independentDefects),
    misses: num(policy.independentMisses),
    upper95: num(policy.missRateUpper95),
    needed: num(policy.additionalZeroMissDefectsNeeded),
    onlyGood,
    targetReviewShare: num(policy.targetReviewShare),
    reviewRanking: rows(policy.validationReviewRanking),
    ...fieldParts(policy),
  };
}

/**
 * 결과 응답의 operatingEvidence(요청한 모델 + 지금 프로젝트 목표) → 근거. 서버 계약: docs/rebuild/api-v2.md.
 * status가 no_evidence이고 양품만으로 정한 모델도 아니면 근거가 없다(null): 검증 수치를 짐작하지 않는다.
 */
export function passEvidenceFromOperating(oe: unknown): PassEvidence | null {
  if (!oe || typeof oe !== 'object') return null;
  const o = oe as Record<string, unknown>;
  const onlyGood = o.onlyGoodCalibration === true;
  if (o.status === 'no_evidence' && !onlyGood) return null;
  return passEvidenceFromPolicy(
    {
      modelId: o.modelId,
      threshold: o.threshold,
      // 담당자 허용은 사유를 남긴 채 열린다 (사유 + 허용 기록 = 담당자 허용)
      reason:
        o.reason ??
        (o.status === 'open' || o.status === 'unverified_pass' ? null : 'miss_bound_exceeded'),
      remedy: o.remedy,
      // 운영 근거는 프로젝트의 전수 재검 필드 대신 status로 허용 여부를 보낸다.
      reviewAllNormal: o.status !== 'open' && o.status !== 'unverified_pass',
      autoOkOverride: o.autoOkOverride,
      missRateTarget: o.missRateTarget,
      independentDefects: o.independentDefects,
      independentMisses: o.independentMisses,
      missRateUpper95: o.missRateUpper95 ?? null,
      additionalZeroMissDefectsNeeded: o.additionalZeroMissDefectsNeeded,
      onlyGoodCalibration: onlyGood,
      targetReviewShare: o.targetReviewShare,
      validationReviewRanking: o.validationReviewRanking,
      ...Object.fromEntries(
        (
          [
            'validationDefects',
            'validationMisses',
            'fieldEvidence',
            'reentryEvidence',
            'verified',
            'closedAgainReason',
            'passCriterion',
            'passLine',
            'registeredUnits',
            'verifiedOpenedUnits',
          ] as const
        )
          .filter((k) => k in o && (k !== 'reentryEvidence' || readReentry(o[k]) != null))
          .map((k) => [k, o[k]]),
      ),
    },
    typeof o.modelId === 'string' ? o.modelId : null,
  );
}
