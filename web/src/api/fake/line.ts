import { ApiError } from '../types';
import type { InspectionRow, InspectionRun, WatchSettings } from '../inspection';
import type { Decision, DecisionQuery, DeliveryAttempt, KeySummary, LineApi } from '../line';
import { friendlyMessage } from '../errors';

interface Deps {
  speedUp: number;
  startWatch(projectId: string, watch: WatchSettings): InspectionRun;
  controlWatch(projectId: string, runId: string, action: 'pause' | 'resume'): InspectionRun;
  reviewRegion(...args: Parameters<LineApi['reviewRegion']>): InspectionRow;
}

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
const fail = (code: string) => new ApiError(code, friendlyMessage(code, ''));

/** 결정 기록 한 건 (합성): 5분 간격, 7번째마다 불합격, 5번째마다 재검 */
function decisionAt(project: string, i: number): Decision {
  const time = new Date(Date.UTC(2026, 11, 1, 0, 0, 0) + i * 5 * 60_000).toISOString();
  const verdict = i % 7 === 6 ? '불합격' : i % 5 === 4 ? '재검' : '합격';
  return {
    decisionId: `d${String(i).padStart(5, '0')}`,
    time,
    project,
    source: i % 2 === 0 ? 'watch' : 'api',
    name: `CAM_${String(i + 1).padStart(5, '0')}.jpg`,
    photoHash: i === 3 ? null : `${(i * 2654435761).toString(16).padStart(8, '0')}`.padEnd(64, '0'),
    modelId: 'model1',
    modelVersion: '2026-12-01T05:30:00+00:00',
    policyVersion: 'a1b2c3',
    policy: { reviewThreshold: 0.6 },
    verdict,
    reasons: [verdict === '재검' ? 'low_confidence' : verdict === '합격' ? 'OK' : 'NG'],
    regions: [],
    // 감시 검사 중 몇 건은 사람이 판정을 바꿨다 (현장에서 배운 것의 '판정한 사진')
    overrideHistory:
      i % 2 === 0 && i % 9 === 0
        ? [{ decision: verdict === '합격' ? 'NG' : 'OK', reviewer: '민수', at: time }]
        : [],
  };
}

const TOTAL = 230;

function page(project: string, q: DecisionQuery) {
  const start = q.start ? Date.parse(q.start) : -Infinity;
  const end = q.end ? Date.parse(q.end) : Infinity;
  let items = Array.from({ length: TOTAL }, (_, i) => decisionAt(project, i)).filter((d) => {
    const t = Date.parse(d.time);
    return t >= start && t < end;
  });
  if (q.after) {
    const at = items.findIndex((d) => d.decisionId === q.after);
    if (at < 0) throw fail('invalid_cursor');
    items = items.slice(at + 1);
  }
  const limit = q.limit ?? 100;
  const rows = items.slice(0, limit);
  return {
    items: rows,
    nextCursor: items.length > limit ? (rows.at(-1)?.decisionId ?? null) : null,
  };
}

export function createFakeLine(deps: Deps): LineApi {
  const keys = new Map<string, KeySummary[]>();
  const hooks = new Map<string, { url: string; attempts: DeliveryAttempt[]; pending: number }>();
  let seq = 0;
  let delivery = 0;
  return {
    async reviewRegion(...args) {
      await sleep(60 / deps.speedUp);
      return deps.reviewRegion(...args);
    },
    async startWatch(projectId, options) {
      await sleep(200 / deps.speedUp);
      return deps.startWatch(projectId, {
        folder: options.folder,
        publication: options.publication ?? 'settled',
        quietSeconds: options.quietSeconds ?? 5,
        maxAttempts: options.maxAttempts ?? 3,
        temporaryPattern: options.temporaryPattern ?? '*.tmp*',
        copyTo: options.copyTo ?? null,
      });
    },
    async controlWatch(projectId, runId, action) {
      await sleep(80 / deps.speedUp);
      return deps.controlWatch(projectId, runId, action);
    },
    async createInferenceKey(projectId) {
      await sleep(120 / deps.speedUp);
      seq += 1;
      const id = `key${seq}`.padEnd(32, 'a');
      const list = keys.get(projectId) ?? [];
      list.unshift({
        id,
        createdBy: 'admin',
        createdAt: new Date().toISOString(),
        scope: 'line_inference',
        // 두 번째 키는 쓴 적이 있는 것으로 보인다 (합성 값)
        lastUsedAt: seq % 2 === 0 ? new Date(Date.now() - 3 * 60_000).toISOString() : null,
        useCount: seq % 2 === 0 ? 42 : 0,
        revoked: false,
      });
      keys.set(projectId, list);
      // 합성 값이다. 서버는 무작위 문자열을 준다.
      return { id, key: `fake-line-key-${seq}-AbCdEfGhIjKlMnOpQrStUvWxYz0123456789` };
    },
    async revokeInferenceKey(projectId, keyId) {
      await sleep(80 / deps.speedUp);
      const key = keys.get(projectId)?.find((k) => k.id === keyId);
      if (!key) throw fail('not_found');
      key.revoked = true;
    },
    async listInferenceKeys(projectId) {
      await sleep(60 / deps.speedUp);
      return (keys.get(projectId) ?? []).map((k) => ({ ...k }));
    },
    async listDecisions(projectId, query) {
      await sleep(80 / deps.speedUp);
      return page(projectId, query);
    },
    async exportDecisions(projectId, query, format) {
      await sleep(80 / deps.speedUp);
      const { items, nextCursor } = page(projectId, { ...query, limit: query.limit ?? 1000 });
      const text =
        format === 'jsonl'
          ? items.map((d) => JSON.stringify(d)).join('\n') + '\n'
          : String.fromCharCode(0xfeff) +
            [
              'decisionId,time,project,source,name,verdict',
              ...items.map((d) =>
                [d.decisionId, d.time, d.project, d.source, d.name, d.verdict].join(','),
              ),
            ].join('\n') +
            '\n';
      return {
        blob: new Blob([text], { type: format === 'csv' ? 'text/csv' : 'application/x-ndjson' }),
        filename: `decisions.${format}`,
        nextCursor,
      };
    },
    async setWebhook(projectId, url) {
      await sleep(100 / deps.speedUp);
      if (url === null) {
        hooks.delete(projectId);
        return { enabled: false };
      }
      if (!url.startsWith('https://') || /^https:\/\/[^/]*@/.test(url)) throw fail('invalid_url');
      // 서버 자신(루프백)은 허용 목록에 있어도 거절한다
      if (/^https:\/\/(127\.|localhost|\[::1\])/.test(url))
        throw new ApiError(
          'invalid_url',
          friendlyMessage('invalid_url', '서버 자체 주소 또는 통보 금지 대역입니다.'),
        );
      // 사내망 주소(10.x, 192.168.x, 172.16–31.x)는 설치 관리자의 허용 목록에 없으면 거절한다 (합성: 목록은 비어 있다)
      if (/^https:\/\/(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(url))
        throw new ApiError(
          'invalid_url',
          friendlyMessage('invalid_url', '설치 관리자가 MES 수신처를 허용 목록에 등록해야 합니다.'),
        );
      // 주소를 바꾸면 이전 시도 내역과 대기열은 지워진다. 'fail'이 든 주소는 전달에 실패하는 수신처다(합성).
      hooks.set(projectId, { url, attempts: [], pending: url.includes('fail') ? 2 : 0 });
      return { enabled: true, secret: `fake-webhook-secret-${Date.now().toString(36)}` };
    },
    async getWebhook(projectId) {
      await sleep(60 / deps.speedUp);
      const h = hooks.get(projectId);
      if (!h) return { enabled: false, url: null, pendingCount: 0, attempts: [] };
      return {
        enabled: true,
        url: h.url,
        pendingCount: h.pending,
        attempts: [...h.attempts].reverse().slice(0, 20),
      };
    },
    async testWebhook(projectId) {
      await sleep(80 / deps.speedUp);
      const h = hooks.get(projectId);
      if (!h) throw fail('webhook_disabled');
      delivery += 1;
      const failing = h.url.includes('fail');
      h.attempts.push({
        deliveryId: delivery,
        attemptedAt: new Date().toISOString(),
        attempt: 1,
        status: failing ? 503 : 204,
        error: failing ? 'http_error' : null,
      });
      return { deliveryId: delivery };
    },
  };
}
