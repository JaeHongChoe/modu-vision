import { settleEvaluation } from './http/evaluationHttp';
import type { EvaluationStage } from './types';
import type { Http } from './http/client';
import type {
  PhotoPageResponse,
  DriftReport,
  DriftWatch,
  WatchPassList,
  WatchSettings,
  FieldSummary,
  FieldCandidate,
  FieldComparison,
  HoldoutSize,
  Thresholds,
} from './generated';

export function fieldService(http: Http, pollMs: number) {
  const project = (id: string) => '/projects/' + encodeURIComponent(id);
  return {
    pending: (id: string, cursor: string) =>
      http.get<PhotoPageResponse>(
        project(id) +
          '/photos?label=&fieldPending=true&limit=12' +
          (cursor ? '&cursor=' + encodeURIComponent(cursor) : ''),
      ),
    summary: (id: string) => http.get<FieldSummary>(project(id) + '/field'),
    drift: (id: string, days = 30) => http.get<DriftReport>(project(id) + '/drift?days=' + days),
    send: (id: string, decisionId: string, flagged: boolean, decisionRevision: number) =>
      http.post<FieldCandidate>(project(id) + '/field/candidates', {
        decisionId,
        flagged,
        decisionRevision,
      }),
    freeze: (id: string, decisionIds: string[], decisionRevisions: Record<string, number>) =>
      http.post<HoldoutSize>(project(id) + '/field/holdout', { decisionIds, decisionRevisions }),
    holdoutImage: (id: string, decisionId: string) =>
      http.url(project(id) + '/field/holdout/' + encodeURIComponent(decisionId) + '/image'),
    compare: (id: string, model: string, onWait?: (stage: EvaluationStage) => void) =>
      settleEvaluation<FieldComparison>(
        http,
        id,
        project(id) + '/field/compare/' + encodeURIComponent(model),
        undefined,
        pollMs,
        onWait,
      ),
    watch: (id: string) => http.get<DriftWatch>(project(id) + '/drift/watch'),
    saveWatch: (id: string, settings: WatchSettings) =>
      http.json<WatchSettings>(project(id) + '/drift/watch/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(settings),
      }),
    releaseHold: (id: string, note: string, holdId: string) =>
      http.post<DriftWatch>(project(id) + '/drift/watch/release', { note, holdId }),
    earlierPasses: (id: string) => http.get<WatchPassList>(project(id) + '/drift/watch/passes'),
    recheckPasses: (id: string, holdId: string) =>
      http.post<DriftWatch>(project(id) + '/drift/watch/recheck', { holdId }),
    buildReference: (id: string) =>
      http.post<DriftWatch>(project(id) + '/drift/watch/reference', {}),
    save: (id: string, thresholds: Thresholds) =>
      http.json<Thresholds>(project(id) + '/drift/thresholds', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(thresholds),
      }),
  };
}
