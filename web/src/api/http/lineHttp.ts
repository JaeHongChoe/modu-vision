import type { InspectionRow, InspectionRun } from '../inspection';
import type {
  DecisionPage,
  DecisionQuery,
  DeliveryQueued,
  InferenceKey,
  LineApi,
  WebhookConfigured,
  WebhookState,
} from '../line';
import type { KeyList } from '../generated';
import type { Http } from './client';

const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}`;
const enc = encodeURIComponent;

function params(query: DecisionQuery, extra: Record<string, string> = {}): string {
  const p = new URLSearchParams(extra);
  if (query.start) p.set('start', query.start);
  if (query.end) p.set('end', query.end);
  if (query.after) p.set('after', query.after);
  if (query.limit) p.set('limit', String(query.limit));
  return p.toString();
}

/** `resolveModel`: 사용 중인 모델(없으면 가장 최근 학습한 모델)의 번호 */
export function createHttpLine(
  http: Http,
  resolveModel: (projectId: string) => Promise<string>,
): LineApi {
  const run = (projectId: string, id: string) =>
    http.get<InspectionRun>(`${base(projectId)}/inspections/${enc(id)}`);
  return {
    reviewRegion: (projectId, runId, rowId, index, decision, evidenceHash) =>
      http.json<InspectionRow>(
        `${base(projectId)}/inspections/${enc(runId)}/photos/${rowId}/regions/${index}/decision`,
        {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ decision, evidenceHash }),
        },
      ),
    async startWatch(projectId, options) {
      const modelId = await resolveModel(projectId);
      const started = await http.post<{ id: string }>(
        `${base(projectId)}/models/${enc(modelId)}/inspections/watch`,
        options,
      );
      return run(projectId, started.id);
    },
    // 서버는 일시 정지·재개에 검사 상태를 그대로 돌려준다.
    controlWatch: (projectId, runId, action) =>
      http.post<InspectionRun>(`${base(projectId)}/inspections/${enc(runId)}/watch/${action}`),
    async listInferenceKeys(projectId) {
      return (await http.collection<KeyList>(`${base(projectId)}/inference-keys`)).items;
    },
    createInferenceKey: (projectId) => http.post<InferenceKey>(`${base(projectId)}/inference-keys`),
    async revokeInferenceKey(projectId, keyId) {
      await http.delete(`${base(projectId)}/inference-keys/${enc(keyId)}`);
    },
    listDecisions: (projectId, query) =>
      http.get<DecisionPage>(`${base(projectId)}/decisions?${params(query)}`),
    async exportDecisions(projectId, query, format) {
      const { blob, headers } = await http.blobWithHeaders(
        `${base(projectId)}/decisions?${params(query, { format })}`,
      );
      return {
        blob,
        filename: `decisions.${format === 'csv' ? 'csv' : 'jsonl'}`,
        nextCursor: headers.get('X-Next-Cursor') || null,
      };
    },
    setWebhook: (projectId, url) =>
      http.json<WebhookConfigured>(`${base(projectId)}/decision-webhook`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url }),
      }),
    getWebhook: (projectId) => http.get<WebhookState>(`${base(projectId)}/decision-webhook`),
    testWebhook: (projectId) =>
      http.post<DeliveryQueued>(`${base(projectId)}/decision-webhook/test`),
  };
}
