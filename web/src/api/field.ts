import type { Http } from './http/client';
import type {
  PhotoPageResponse,
  DriftReport,
  FieldSummary,
  FieldCandidate,
  FieldComparison,
  HoldoutSize,
  Thresholds,
} from './generated';

export function fieldService(http: Http) {
  const project = (id: string) => '/projects/' + encodeURIComponent(id);
  return {
    pending: (id: string, cursor: string) =>
      http.get<PhotoPageResponse>(
        project(id) +
          '/photos?label=&limit=12' +
          (cursor ? '&cursor=' + encodeURIComponent(cursor) : ''),
      ),
    summary: (id: string) => http.get<FieldSummary>(project(id) + '/field'),
    drift: (id: string, days = 30) => http.get<DriftReport>(project(id) + '/drift?days=' + days),
    send: (id: string, decisionId: string, flagged = false) =>
      http.post<FieldCandidate>(project(id) + '/field/candidates', { decisionId, flagged }),
    freeze: (id: string, decisionIds: string[]) =>
      http.post<HoldoutSize>(project(id) + '/field/holdout', { decisionIds }),
    compare: (id: string, model: string) =>
      http.post<FieldComparison>(project(id) + '/field/compare/' + encodeURIComponent(model)),
    save: (id: string, thresholds: Thresholds) =>
      http.json<Thresholds>(project(id) + '/drift/thresholds', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(thresholds),
      }),
  };
}
