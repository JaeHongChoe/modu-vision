import type { InspectionChoice, InspectionRow, InspectionRun } from '../inspection';
import type {
  DecisionPage,
  DecisionQuery,
  DeliveryQueued,
  InferenceKey,
  KeySettings,
  LineApi,
  WebhookConfigured,
  WebhookState,
} from '../line';
import type { DecisionSummary, KeyList, OperationDay } from '../generated';
import { searchParams, recordHeaders } from '../trends';
import type { Http } from './client';
import { ApiError } from '../types';
import { line as L } from '../../messages.line';
import { overview } from '../../messages.operation';

const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}`;
const enc = encodeURIComponent;
const reviewed = (revision?: string): Record<string, string> =>
  revision === undefined ? {} : { 'X-Modu-Line-Key-Revision': revision };

function params(query: DecisionQuery, extra: Record<string, string> = {}): string {
  const p = new URLSearchParams(extra);
  if (query.start) p.set('start', query.start);
  if (query.end) p.set('end', query.end);
  if (query.after) p.set('after', query.after);
  if (query.reviewedOnly) p.set('reviewedOnly', 'true');
  if (query.newestFirst) p.set('newestFirst', 'true');
  if (query.limit) p.set('limit', String(query.limit));
  return p.toString();
}

/** `resolveModel`: 운영 모델(없으면 가장 최근 학습한 모델)의 번호 */
export function createHttpLine(
  http: Http,
  resolveModel: (projectId: string, expected?: InspectionChoice) => Promise<string>,
): LineApi {
  const run = (projectId: string, id: string) =>
    http.get<InspectionRun>(`${base(projectId)}/inspections/${enc(id)}`);
  return {
    reviewRegion: (projectId, runId, rowId, index, decision, evidenceHash, shown) =>
      http.json<InspectionRow>(
        `${base(projectId)}/inspections/${enc(runId)}/photos/${rowId}/regions/${index}/decision`,
        {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ decision, evidenceHash, expectedDecision: shown }),
        },
      ),
    async startWatch(projectId, options, expected, act) {
      const modelId =
        act?.retry && expected?.modelId
          ? expected.modelId
          : await resolveModel(projectId, expected);
      const headers: Record<string, string> = {};
      if (expected?.revision) headers['If-Match'] = expected.revision;
      if (act) headers['Idempotency-Key'] = act.key;
      const started = await http.post<{ id: string }>(
        `${base(projectId)}/models/${enc(modelId)}/inspections/watch`,
        options,
        headers,
      );
      return run(projectId, started.id);
    },
    // 서버는 일시 정지·재개에 검사 상태를 그대로 돌려준다.
    controlWatch: (projectId, runId, action, expectedStop) =>
      http.post<InspectionRun>(
        `${base(projectId)}/inspections/${enc(runId)}/watch/${action}` +
          (expectedStop == null ? '' : `?expectedStop=${expectedStop}`),
      ),
    async listInferenceKeys(projectId) {
      return (await http.collection<KeyList>(`${base(projectId)}/inference-keys`)).items;
    },
    async createInferenceKey(projectId, settings) {
      const issued = await http.post<InferenceKey>(`${base(projectId)}/inference-keys`, settings);
      // 발급 응답은 한 번뿐이다. 확인하지 못한 원문은 캐시에 넣거나 사용자에게 보여 주지 않는다.
      if (
        typeof issued?.id !== 'string' ||
        !/^[a-f0-9]{32}$/.test(issued.id) ||
        typeof issued.key !== 'string' ||
        !/^[A-Za-z0-9_-]{43}$/.test(issued.key)
      ) {
        throw new ApiError('line_key_unconfirmed', L.keys.createUnknown);
      }
      return { id: issued.id, key: issued.key };
    },
    async configureInferenceKey(projectId, keyId, settings, revision) {
      const stored = await http.json<KeySettings>(
        `${base(projectId)}/inference-keys/${enc(keyId)}`,
        {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json', ...reviewed(revision) },
          body: JSON.stringify(settings),
        },
      );
      if (stored?.name !== settings.name.trim() || stored.monitor !== settings.monitor) {
        throw new ApiError('line_key_unconfirmed', L.keys.settingsUnknown);
      }
    },
    async resumeInferenceKey(projectId, keyId, expectedError) {
      const resumed = await http.post<boolean>(
        `${base(projectId)}/inference-keys/${enc(keyId)}/resume` +
          (expectedError == null ? '' : `?expectedError=${expectedError}`),
      );
      if (resumed !== true)
        throw new ApiError('line_key_unconfirmed', overview.alerts.resumeUnknown);
    },
    async revokeInferenceKey(projectId, keyId, revision) {
      const result = await http.json<{ revoked: boolean }>(
        `${base(projectId)}/inference-keys/${enc(keyId)}`,
        {
          method: 'DELETE',
          headers: reviewed(revision),
        },
      );
      if (result?.revoked !== true)
        throw new ApiError('line_key_unconfirmed', L.keys.revokeUnknown);
    },
    operationDay: (projectId) => http.get<OperationDay>(`${base(projectId)}/operation-day`),
    decisionSummary: (projectId, range) =>
      http.get<DecisionSummary>(`${base(projectId)}/decision-summary?${params(range)}`),
    listDecisions: (projectId, query) =>
      http.json<DecisionPage>(
        `${base(projectId)}/decisions?${params(query)}`,
        recordHeaders(query.timeZone),
      ),
    async exportDecisions(projectId, { search, ...query }, format) {
      const path = search
        ? `decision-search?format=${format}&${searchParams({ ...search, ...query })}`
        : `decisions?${params(query, { format })}`;
      const { blob, headers } = await http.blobWithHeaders(
        `${base(projectId)}/${path}`,
        recordHeaders(query.timeZone),
      );
      const count = headers.get('X-Record-Count');
      return {
        blob,
        count: count && /^\d+$/.test(count) ? Number(count) : null,
        filename: `decisions.${format === 'csv' ? 'csv' : 'jsonl'}`,
        nextCursor: headers.get('X-Next-Cursor') || null,
      };
    },
    setWebhook: (projectId, url, revision, queueRevision) =>
      http.json<WebhookConfigured>(`${base(projectId)}/decision-webhook`, {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
          ...(revision && { 'X-Modu-Webhook-Revision': revision }),
          ...(queueRevision && { 'X-Modu-Queue-Revision': queueRevision }),
        },
        body: JSON.stringify({ url }),
      }),
    async getWebhook(projectId) {
      const { data, headers } = await http.getWithHeaders<WebhookState>(
        `${base(projectId)}/decision-webhook`,
      );
      const revision = headers.get('X-Modu-Webhook-Revision');
      const queueRevision = headers.get('X-Modu-Queue-Revision') ?? 'unknown';
      return { ...data, revision: revision ?? 'unknown', queueRevision };
    },
    testWebhook: (projectId, revision) =>
      http.json<DeliveryQueued>(`${base(projectId)}/decision-webhook/test`, {
        method: 'POST',
        headers: revision ? { 'X-Modu-Webhook-Revision': revision } : {},
      }),
  };
}
