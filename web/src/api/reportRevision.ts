import type { InspectionRun } from './inspection';
import type { Project } from './types';

/** 이미 만든 보고서는 바뀌지 않는다. 보고서의 근거가 달라지는 값만 비교한다. */
export function modelReportRevision(project?: Project) {
  if (!project) return null;
  const evidence = project.passEvidence;
  return JSON.stringify([
    project.id,
    project.name,
    project.settingsRevision,
    project.activeModelId,
    project.reviewThreshold,
    project.normalLabel,
    project.missRateTarget,
    project.anomalyPolicy?.releaseRevision,
    evidence?.releaseRevision,
    evidence?.reason,
    evidence?.threshold,
    evidence?.defects,
    evidence?.misses,
    evidence?.override?.at,
  ]);
}

export function inspectionReportRevision(run?: InspectionRun) {
  if (!run) return null;
  return JSON.stringify([
    run.id,
    run.modelId,
    run.state,
    run.policyRevision,
    run.decisionVersion,
    run.secondCheckVersion ?? 0,
    run.secondChecks?.pending,
    run.secondChecks?.agreed,
    run.secondChecks?.disagreed,
    run.secondChecks?.unmatched,
    run.processed,
    run.reviewCount,
    run.needsReviewCount,
    Object.entries(run.counts).sort(([a], [b]) => a.localeCompare(b)),
  ]);
}
