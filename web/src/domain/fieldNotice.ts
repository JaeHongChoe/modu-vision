/**
 * 홈 요약의 latestFieldNotice → 화면의 알림 하나. 서버는 field_notices 표의 마지막 기록을 그대로 준다:
 * {type, time, modelId, decisionId, runId, rowId, lineDecisionId, goodOnlyUnverified, goodOnlyFirstMiss, gate, previousGate}.
 * gate·previousGate는 그 확인 전후의 허용 판단(reviewAllNormal = 보류, reason, verified, independentDefects …)이다.
 * 계약: docs/rebuild/api-v2.md "현장 검증과 무작위 확인". runId·rowId·lineDecisionId·goodOnly* 가 없는(null) 이전 기록만
 * 결정 번호의 꼴과 전후 판단으로 짐작한다.
 */

export type FieldNoticeKind =
  /** 양품만으로 시작해 미검증 합격을 허용하던 프로젝트에서 처음 놓친 불량이 확인됐다 */
  | 'goodOnlyFirstMiss'
  /** 열린 자동 합격이 놓친 불량 확인으로 다시 닫혔다 */
  | 'closedByMiss'
  /** 확인 결과로 자동 합격이 닫혔다 (놓침이 아닌 근거 변화) */
  | 'closed'
  /** 놓친 불량이 확인됐지만 근거가 아직 목표 안이라 열린 채다 */
  | 'missStillOpen'
  /** 이미 보류 중일 때 표본에서 놓친 불량이 또 확인됐다 */
  | 'missWhileHeld'
  /** 현장 확인으로 자동 합격이 열렸다 (field_gate_opened) */
  | 'opened'
  | 'overdueAudit'
  | 'defaultHeld'
  | 'unverifiedOpened';

export interface FieldNotice {
  kind: FieldNoticeKind;
  missSource?: 'audit' | 'automatic' | 'held';
  /** 기록 시각 (UTC ISO). 없으면 null */
  time: string | null;
  decisionId: string | null;
  /** 검사 사진이면 그 사진을 여는 곳 (서버의 runId·rowId, 이전 기록은 결정 번호의 꼴) */
  photo: { runId: string; photoId: string } | null;
  /** 라인 결정이면 저장된 사진의 주소 (어댑터가 lineDecisionId로 만든다) */
  linePhotoUrl: string | null;
  /** 열림의 근거: 현장에서 확인한 불량과 그중 놓친 수 (gate의 independentDefects·independentMisses) */
  basis: { defects: number; misses: number } | null;
  /** 같은 알림을 다시 띄우지 않기 위한 열쇠 */
  key: string;
}

type Gate = {
  reviewAllNormal?: unknown;
  reason?: unknown;
  verified?: unknown;
  independentDefects?: unknown;
  independentMisses?: unknown;
} | null;

const gateOf = (v: unknown): Gate => (v && typeof v === 'object' ? (v as NonNullable<Gate>) : null);
const str = (v: unknown): string | null => (typeof v === 'string' && v ? v : null);
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);

/**
 * 이전 기록(runId·rowId가 null)만: 검사 사진의 결정 번호는 "검사 번호-사진 번호"다 (decision_records.run_record).
 * 라인 결정은 다른 꼴이라 사진을 열 수 없다.
 */
export function photoOfDecision(id: string | null): FieldNotice['photo'] {
  const m = id ? /^([A-Za-z0-9]+)-(\d+)$/.exec(id) : null;
  return m ? { runId: m[1] as string, photoId: m[2] as string } : null;
}

export function fieldNotice(raw: unknown): FieldNotice | null {
  if (!raw || typeof raw !== 'object') return null;
  const n = raw as Record<string, unknown>;
  const type = typeof n.type === 'string' ? n.type : '';
  const gate = gateOf(n.gate);
  const before = gateOf(n.previousGate);
  const heldNow = gate?.reviewAllNormal === true;
  const heldBefore = before?.reviewAllNormal === true;
  // 계약 값이 있으면 그대로 쓴다. null(이전 기록)이면 전후 판단으로 짐작한다:
  // 미검증 허용 = 보류가 아니고 사유가 없지만 검증되지 않았다 (양품만으로 시작한 모델만 이렇게 열린다)
  const firstMiss =
    typeof n.goodOnlyFirstMiss === 'boolean'
      ? n.goodOnlyFirstMiss
      : !!before && !heldBefore && !before.reason && before.verified === false;
  let kind: FieldNoticeKind | null = null;
  if (type === 'field_pass_miss') {
    kind = firstMiss
      ? 'goodOnlyFirstMiss'
      : !heldNow
        ? 'missStillOpen'
        : heldBefore
          ? 'missWhileHeld'
          : 'closedByMiss';
  } else if (type === 'field_gate_closed') kind = 'closed';
  else if (type === 'field_gate_opened')
    kind = gate?.verified === false ? 'unverifiedOpened' : 'opened';
  else if (type === 'overdue_audit') kind = 'overdueAudit';
  else if (type === 'good_only_default_held') kind = 'defaultHeld';
  if (!kind) return null;
  const time = str(n.time);
  const decisionId = str(n.decisionId);
  const runId = str(n.runId);
  const rowId = typeof n.rowId === 'number' ? String(n.rowId) : str(n.rowId);
  const line = str(n.lineDecisionId);
  const defects = num(gate?.independentDefects);
  const misses = num(gate?.independentMisses);
  return {
    kind,
    missSource:
      n.missSource === 'audit' || n.missSource === 'automatic' || n.missSource === 'held'
        ? n.missSource
        : undefined,
    time,
    decisionId,
    photo:
      n.deletedRun === true
        ? null
        : runId && rowId
          ? { runId, photoId: rowId }
          : line
            ? null
            : photoOfDecision(decisionId),
    linePhotoUrl: line ? str(n.linePhotoUrl) : null,
    basis: kind === 'opened' && defects !== null && misses !== null ? { defects, misses } : null,
    key: [type, decisionId ?? '', time ?? ''].join('|'),
  };
}
