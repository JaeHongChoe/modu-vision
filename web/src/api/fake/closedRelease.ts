import type { Calibration } from '../calibration';
import type { EvaluationCharts } from '../evaluationCharts';
import type { RoutingForecast } from '../generated';
import type { PassEvidence } from '../passEvidence';

/**
 * 라인 연동과 자동 합격을 열지 않는 서버의 답 흉내 (backend/api/v2/release_answers.py).
 * 더 필요한 수, 예상 시점, 연 뒤의 양은 비우고 확인한 수와 놓친 수는 남긴다. `?fake=opened`에서는 쓰지 않는다.
 */
const NOT_OFFERED = 'automatic_pass_not_offered' as const;

export const closedEvidence = (e: PassEvidence): PassEvidence => ({
  ...e,
  reason: e.reason ?? NOT_OFFERED,
  override: null,
  needed: null,
  ...(e.verified === undefined ? {} : { verified: false }),
  ...(e.reentry
    ? { reentry: { ...e.reentry, additionalZeroMissDefectsNeeded: null, notShown: NOT_OFFERED } }
    : {}),
});

export const closedForecast = (f: RoutingForecast): RoutingForecast => ({
  ...f,
  held: true,
  remedy: null,
  defectPhotosToAdd: null,
  fastest: [],
  stored: f.stored && { ...f.stored, minimum: null, needed: null },
  field: f.field && { ...f.field, needed: null },
  progress: f.progress && {
    conditions: [],
    target: f.progress.target,
    fieldMissed: f.progress.fieldMissed,
    notShown: NOT_OFFERED,
  },
  notShown: NOT_OFFERED,
});

export const closedCharts = (charts: EvaluationCharts): EvaluationCharts => ({
  ...charts,
  preview: charts.preview && {
    ...charts.preview,
    automaticPassHeld: true,
    sweep: charts.preview.sweep.map((point) => ({
      ...point,
      opened: null,
      testDefects: point.testDefects ?? point.test?.defects ?? null,
      testPassCandidateDefects: point.testPassCandidateDefects ?? point.test?.missed ?? null,
      test: null,
    })),
  },
});

export const closedCalibration = (c: Calibration): Calibration => ({
  ...c,
  before: c.before && { ...c.before, opened: null },
  after: c.after && { ...c.after, opened: null },
  notShown: NOT_OFFERED,
});
