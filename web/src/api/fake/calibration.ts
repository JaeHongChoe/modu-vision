import type {
  Calibration,
  CalibrationApi,
  CalibrationEntry,
  CalibrationRouted,
  CalibrationSetting,
} from '../calibration';
import type { CalibrationOutcome } from '../generated';
import { ApiError } from '../types';
import { closedCalibration } from './closedRelease';

/**
 * 가짜 어댑터의 첫날 기준 맞춤. 사람이 확인한 현장 사진 340장(양품 300, 불량 40)의 합성 묶음 하나로,
 * 불합격 기준 60% → 86%를 제안한다. 숫자는 설명서 그림과 화면 시험용이며 서버 규칙(backend/api/v2/calibration.py)을
 * 다시 계산하지 않는다. 적용하면 지금 기준이 바뀌고 이력이 쌓이며, 되돌리면 이전 기준으로 돌아간다.
 */
const TRAINING: CalibrationSetting = { passCutoff: 0.98, rejectCutoff: 0.6, automaticReject: true };
const PROPOSED: CalibrationSetting = {
  passCutoff: 0.98,
  rejectCutoff: 0.86,
  automaticReject: true,
};

const routed = (
  review: number,
  rejected: number,
  goodRejected: number,
  low: number,
  high: number,
): CalibrationRouted => ({
  photos: 340,
  good: 300,
  defects: 40,
  passed: 340 - review - rejected,
  rejected,
  review,
  sample: (340 - review) * 0.05,
  personShare: 0.05 + (0.95 * review) / 340,
  personShareLow: low,
  personShareHigh: high,
  goodRejected,
  goodRejectedUnreviewed: Math.round(goodRejected * 9.5) / 10,
  goodRejectShare: goodRejected / 300,
  defectPassed: 0,
  defectPassCandidates: 0,
});

type Outcome = Required<{ [K in keyof CalibrationOutcome]: CalibrationOutcome['held'] }>;

const OUTCOME: Record<'current' | 'proposed', Outcome> = {
  // 보류 중: 합격 후보도 사람이 본다. 불합격 기준을 올리면 불합격이 재검으로 옮겨 확인 비율은 조금 오른다.
  current: {
    held: routed(272, 68, 29, 0.7658, 0.8492),
    opened: routed(36, 68, 29, 0.1215, 0.1864),
  },
  proposed: {
    held: routed(300, 40, 2, 0.8511, 0.9189),
    opened: routed(64, 40, 2, 0.1907, 0.2722),
  },
};

/** 서버처럼 맞춘 기준의 수치에는 95% 범위를 두지 않는다 (같은 사진으로 맞춘 값) */
const fitted = (o: Outcome): Outcome => ({
  held: { ...o.held, personShareLow: null, personShareHigh: null },
  opened: { ...o.opened, personShareLow: null, personShareHigh: null },
});

const same = (a: CalibrationSetting, b: CalibrationSetting) =>
  a.passCutoff === b.passCutoff &&
  a.rejectCutoff === b.rejectCutoff &&
  a.automaticReject === b.automaticReject;

export function createFakeCalibration(
  activeModel: (projectId: string) => string | null,
  stopped = false,
  closed = false,
): CalibrationApi {
  const state = new Map<string, { current: CalibrationSetting; history: CalibrationEntry[] }>();
  const of = (projectId: string) => {
    let s = state.get(projectId);
    if (!s) state.set(projectId, (s = { current: TRAINING, history: [] }));
    return s;
  };
  const view = (projectId: string, modelId: string): Calibration => {
    const answer = openedView(projectId, modelId);
    return closed ? closedCalibration(answer) : answer;
  };
  const openedView = (projectId: string, modelId: string): Calibration => {
    const s = of(projectId);
    const changed = !same(s.current, PROPOSED);
    const before = OUTCOME[same(s.current, PROPOSED) ? 'proposed' : 'current'];
    return {
      modelId,
      previewRevision: String(s.history.length),
      rollbackTargetId: changed ? null : (s.history.at(-1)?.id ?? null),
      available: activeModel(projectId) === modelId,
      unavailableReason: activeModel(projectId) === modelId ? null : 'not_designated',
      held: true,
      auditPercent: 5,
      minimumPhotos: 100,
      minimumRejectCandidates: 10,
      overturnLimit: 0.05,
      reviewShareLimit: 0.3,
      trainingPassCutoff: TRAINING.passCutoff,
      confirmed: 340,
      confirmedGood: 300,
      confirmedDefects: 40,
      confirmedRejectCandidates: 68,
      ready: true,
      current: s.current,
      proposed: PROPOSED,
      changed,
      rejectReason: 'fitted',
      passReason: 'no_defect_passes',
      before,
      after: fitted(OUTCOME.proposed),
      suggestRetrain: false,
      retrainReason: null,
      canApply: changed,
      canRollback: !changed,
      rejectSafety: {
        modelId,
        since: 0,
        samples: 3,
        overturned: 0,
        overturnLower95: 0,
        limit: 0.05,
        suspended: false,
        suspendedAt: null,
        calibrationHold: false,
      },
      history: [...s.history].reverse(),
    };
  };
  const record = (
    projectId: string,
    modelId: string,
    action: 'apply' | 'rollback',
    reason: string,
    after: CalibrationSetting,
  ) => {
    if (!reason.trim()) throw new ApiError('reason_required', '사유를 입력하십시오.');
    const s = of(projectId);
    s.history.push({
      id: `cal-${s.history.length + 1}`,
      at: new Date().toISOString(),
      actor: 'admin',
      action,
      modelId,
      reason: reason.trim(),
      before: s.current,
      after,
      photos: 340,
      personShareBefore:
        OUTCOME[same(s.current, PROPOSED) ? 'proposed' : 'current'].held.personShare,
      personShareAfter: OUTCOME[same(after, PROPOSED) ? 'proposed' : 'current'].held.personShare,
      goodRejectedBefore:
        OUTCOME[same(s.current, PROPOSED) ? 'proposed' : 'current'].held.goodRejected,
      goodRejectedAfter: OUTCOME[same(after, PROPOSED) ? 'proposed' : 'current'].held.goodRejected,
    });
    s.current = after;
  };
  return {
    async calibration(projectId, modelId) {
      return view(projectId, modelId);
    },
    async applyCalibration(projectId, modelId, input) {
      if (
        !same(PROPOSED, input.expected) ||
        input.expectedPreviewRevision !== view(projectId, modelId).previewRevision
      )
        throw new ApiError('calibration_changed', '기준이 바뀌었습니다. 다시 읽으십시오.');
      if (same(of(projectId).current, PROPOSED))
        throw new ApiError('calibration_unchanged', '바꿀 것이 없습니다.');
      record(projectId, modelId, 'apply', input.reason, PROPOSED);
      return view(projectId, modelId);
    },
    async rollbackCalibration(projectId, modelId, { reason, expectedApplyId }) {
      const last = of(projectId).history.at(-1);
      if (!last?.before || last.action !== 'apply')
        throw new ApiError('nothing_to_roll_back', '되돌릴 기준이 없습니다.');
      if (expectedApplyId !== last.id)
        throw new ApiError(
          'calibration_changed',
          '되돌릴 기준이 바뀌었습니다. 이력을 다시 확인하십시오.',
        );
      record(projectId, modelId, 'rollback', reason, last.before);
      return view(projectId, modelId);
    },
    async rejectSafety(projectId) {
      const modelId = activeModel(projectId);
      if (stopped && modelId)
        return {
          items: [
            {
              modelId,
              since: 0,
              samples: 5,
              overturned: 3,
              limit: 0.05,
              suspended: true,
              suspendedAt: '2026-12-01T05:10:00Z',
            },
          ],
        };
      return { items: [] };
    },
  };
}
