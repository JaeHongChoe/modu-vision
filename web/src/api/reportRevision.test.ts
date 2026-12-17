import { expect, it } from 'vitest';
import type { InspectionRun } from './inspection';
import { inspectionReportRevision, modelReportRevision } from './reportRevision';
import type { Project } from './types';

it('같은 모델을 지정하거나 자동 합격 근거가 달라지면 보고서 시점을 구분한다', () => {
  const p: Project = {
    id: 'p',
    name: '시험',
    task: 'goodbad',
    status: 'trained',
    normalLabel: '양품',
    reached: [],
    latestModelId: 'm',
    activeModelId: null,
    settingsRevision: 'r',
  };
  const active = { ...p, activeModelId: 'm' };
  expect(modelReportRevision(p)).not.toBe(modelReportRevision(active));
  expect(modelReportRevision(active)).not.toBe(
    modelReportRevision({ ...active, settingsRevision: 's' }),
  );
  const policy = { reason: null, autoOkOverride: null, releaseRevision: 'a' };
  expect(modelReportRevision({ ...active, anomalyPolicy: policy })).not.toBe(
    modelReportRevision({ ...active, anomalyPolicy: { ...policy, releaseRevision: 'b' } }),
  );
});

it('총계가 같아도 판정 기록이 바뀌면 알리고 사진을 맡기만 했을 때는 유지한다', () => {
  const r: InspectionRun = {
    id: 'r',
    modelId: 'm',
    mode: 'inspection',
    classes: [],
    state: 'completed',
    processed: 2,
    total: 2,
    counts: { NG: 1, REVIEW: 1 },
    reviewCount: 1,
    decisionVersion: 3,
    createdAt: null,
    folder: null,
    uploadedCount: 2,
    policyRevision: 'p',
    policy: null,
  };
  const stamp = inspectionReportRevision(r);
  expect(inspectionReportRevision({ ...r, secondCheckVersion: 0 })).toBe(stamp);
  expect(inspectionReportRevision({ ...r, secondCheckVersion: 1 })).not.toBe(stamp);
  const sample = { pending: 1, agreed: 0, disagreed: 0, unmatched: 0 };
  expect(inspectionReportRevision({ ...r, secondChecks: sample })).not.toBe(stamp);
  expect(inspectionReportRevision({ ...r, secondChecks: { ...sample, pending: 2 } })).not.toBe(
    inspectionReportRevision({ ...r, secondChecks: sample }),
  );
  expect(inspectionReportRevision({ ...r, decisionVersion: 4 })).not.toBe(stamp);
  expect(inspectionReportRevision({ ...r, policyRevision: 'q' })).not.toBe(stamp);
  expect(
    inspectionReportRevision({ ...r, counts: { REVIEW: 1, NG: 1 }, reviewClaims: { a: 'other' } }),
  ).toBe(stamp);
});
