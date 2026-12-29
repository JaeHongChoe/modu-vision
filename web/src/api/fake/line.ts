import { ApiError } from '../types';
import type { InspectionRow, InspectionRun, WatchSettings } from '../inspection';
import type { Decision, DecisionQuery, DeliveryAttempt, KeySummary, LineApi } from '../line';
import type { TrendsApi } from '../trends';
import { friendlyMessage } from '../errors';
import { browserDay } from '../../domain/operationTime';
import { directConfirmation, todayCounts } from '../../domain/operationToday';
import { release } from '../../messages.release';

interface Deps {
  speedUp: number;
  /** 결정 기록을 오늘 0시(이 컴퓨터 시간대)부터 쌓인 것으로 둔다. 없으면 2026-12-01 0시(UTC)부터 */
  today?: boolean;
  /** 이번 버전의 결정 기록: 라인 기록이 없고, 합격은 사람이 확정한 것만 있다 */
  closedRelease?: boolean;
  exportRefused?: boolean;

  /** 복원 뒤 수신 주소를 다시 등록하지 않은 프로젝트(합성): 등록하거나 통보를 끝낼 때까지 보관한 건수 */
  reentry?: { held: number };
  reservations: (id: string) => ReadonlyMap<string, 'training' | 'holdout'>;
  search?: TrendsApi['search'];
  startWatch(projectId: string, watch: WatchSettings): InspectionRun;
  controlWatch(projectId: string, runId: string, action: 'pause' | 'resume'): InspectionRun;
  reviewRegion(...args: Parameters<LineApi['reviewRegion']>): InspectionRow;
}

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
const fail = (code: string) => new ApiError(code, friendlyMessage(code, ''));

/** 파일을 만드는 동안 판정이 계속 바뀐 내려받기를 서버가 거절하는 문장 */
export const changedWhileWritten = () =>
  new ApiError(
    'changed_while_written',
    '파일을 작성하는 동안 판정이나 모델 파일이 계속 바뀌어 내려받지 못했습니다. 진행 중인 판정이 끝난 뒤 다시 내려받으십시오.',
  );

const TOTAL = 230;

const startOfDay = () => Date.parse(browserDay().start);

/**
 * 결정 기록 한 건 (합성): 7번째마다 불합격, 5번째마다 재검.
 * 평소에는 고정한 날짜에 5분 간격이다. `today` 장면에서는 오늘 0시부터 지금까지를 같은 간격으로 나누어
 * 놓으므로, 몇 시에 열어도 오늘의 기록 수가 같다(자정 직후에도 0건이 되지 않는다).
 */
function decisionAt(project: string, i: number, today = false, now = Date.now()): Decision {
  const start = startOfDay();
  const at = today
    ? start + Math.floor(((now - start) * (i + 1)) / TOTAL)
    : Date.UTC(2026, 11, 1, 0, 0, 0) + i * 5 * 60_000;
  const time = new Date(at).toISOString();
  const held = i === 2; // 합격으로 답한 뒤 검사 영역이 바뀐 기록
  const verdict = i % 7 === 6 ? '불합격' : held || i % 5 === 4 ? '재검' : '합격';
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
    // 지금의 판정은 재검이고 당시 판정은 따로 있다
    ...(held
      ? {
          recordedVerdict: '합격',
          reasons: ['inspection_region_changed'],
          handoutStop: {
            code: 'inspection_region_changed',
            message: '검사 영역이 바뀐 뒤 운영 모델을 다시 평가하지 않아 자동 합격을 보류했습니다.',
          },
        }
      : {}),
    // 감시 검사 중 몇 건은 사람이 판정을 바꿨다 (현장에서 배운 것의 '판정한 사진')
    overrideHistory:
      i % 2 === 0 && i % 9 === 0
        ? [{ revision: 1, decision: verdict === '합격' ? 'NG' : 'OK', reviewer: '민수', at: time }]
        : [],
  };
}

/** 서버의 이유 문장 (backend/api/v2/decision_reasons.py) */
const REASON = {
  pass_candidate_held: release.automaticPass,
  low_confidence: '모델의 확신도가 판정 기준에 못 미쳐 사람이 판정합니다.',
  operator_decision: '작업자가 확인한 판정을 적용했습니다.',
  NG: '모델이 불합격으로 판정했습니다.',
} as const;
const because = (code: keyof typeof REASON) => ({
  reasons: [code],
  reasonDetails: [{ code, message: REASON[code] }],
});

/**
 * 이번 버전에서 쌓이는 결정 기록 (합성): 폴더 검사와 실시간 검사뿐이다. 모델은 불합격과 재검만 내고,
 * 합격은 사람이 확정한 뒤에만 있다. 가장 최근 기록 가운데 몇 장은 아직 확인을 기다린다.
 */
function closedReleaseDecisionAt(project: string, i: number): Decision {
  const base = decisionAt(project, i);
  const folder = i % 24 < 12;
  const row: Decision = {
    ...base,
    source: folder ? 'run' : 'watch',
    partId: folder ? `P-${String(i + 1).padStart(4, '0')}` : null,
    overrideHistory: [],
  };
  if (i % 7 === 6) return { ...row, verdict: '불합격', ...because('NG') };
  const held = because(i % 5 === 4 ? 'low_confidence' : 'pass_candidate_held');
  if (i % 11 === 3 || i >= TOTAL - 4) return { ...row, verdict: '재검', ...held };
  const reject = i % 15 === 4;
  return {
    ...row,
    verdict: reject ? '불합격' : '합격',
    ...because('operator_decision'),
    firstAnswer: { verdict: '재검', reasonDetails: held.reasonDetails },
    overrideHistory: [
      {
        revision: 1,
        decision: reject ? 'NG' : 'OK',
        reviewer: i % 3 === 0 ? '관리자' : '민수',
        at: new Date(Date.parse(row.time) + 10 * 60_000).toISOString(),
      },
    ],
  };
}

function page(project: string, q: DecisionQuery, today = false, closedRelease = false) {
  const start = q.start ? Date.parse(q.start) : -Infinity;
  const end = q.end ? Date.parse(q.end) : Infinity;
  const now = Date.now();
  let items = Array.from({ length: TOTAL }, (_, i) =>
    closedRelease ? closedReleaseDecisionAt(project, i) : decisionAt(project, i, today, now),
  ).filter((d) => {
    const t = Date.parse(d.time);
    return t >= start && t < end;
  });
  if (q.reviewedOnly)
    items = items
      .filter(
        (r) => r.source !== 'api' && directConfirmation(r) && r.overrideHistory.at(-1)?.decision,
      )
      .reverse();
  else if (q.newestFirst) items.reverse();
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
  let version = 0;
  const newRevision = () => (++version).toString(16).padStart(64, '0');
  function reviewedKey(project: string, id: string, revision?: string) {
    const item = keys.get(project)?.find((key) => key.id === id);
    if (revision !== undefined && (!item || item.revoked || item.revision !== revision))
      throw fail('line_key_changed');
    if (!item) throw fail('not_found');
    return item;
  }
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
    async createInferenceKey(projectId, settings) {
      await sleep(120 / deps.speedUp);
      seq += 1;
      const id = `key${seq}`.padEnd(32, 'a');
      const list = keys.get(projectId) ?? [];
      list.unshift({
        id,
        ...settings,
        createdBy: 'admin',
        createdAt: new Date().toISOString(),
        scope: 'line_inference',
        // 두 번째 키는 쓴 적이 있는 것으로 보인다 (합성 값)
        lastUsedAt: seq % 2 === 0 ? new Date(Date.now() - 3 * 60_000).toISOString() : null,
        useCount: seq % 2 === 0 ? 42 : 0,
        revoked: false,
        revision: newRevision(),
      });
      keys.set(projectId, list);
      // 합성 값이다. 서버는 무작위 문자열을 준다.
      return { id, key: `fake-line-key-${seq}-AbCdEfGhIjKlMnOpQrStUvWxYz0123456789` };
    },
    async configureInferenceKey(projectId, keyId, settings, revision) {
      const item = reviewedKey(projectId, keyId, revision);
      if (item.revoked) throw fail('not_found');
      if (item.name !== settings.name || item.monitor !== settings.monitor)
        item.revision = newRevision();
      Object.assign(item, settings);
    },
    async resumeInferenceKey(projectId, keyId) {
      if (!keys.get(projectId)?.some((key) => key.id === keyId && !key.revoked))
        throw fail('not_found');
    },
    async revokeInferenceKey(projectId, keyId, revision) {
      await sleep(80 / deps.speedUp);
      const key = reviewedKey(projectId, keyId, revision);
      key.revoked = true;
      key.revision = newRevision();
    },
    async listInferenceKeys(projectId) {
      await sleep(60 / deps.speedUp);
      return (keys.get(projectId) ?? []).map((k) => ({ ...k }));
    },
    async operationDay() {
      return browserDay();
    },
    async decisionSummary(projectId, range) {
      await sleep(80 / deps.speedUp);
      const { items } = page(projectId, { ...range, limit: TOTAL }, deps.today, deps.closedRelease);
      const { pass: passed, fail: failed, lastByRun, ...counts } = todayCounts(items);
      return { ...counts, passed, failed, lastByWatch: Object.fromEntries(lastByRun) };
    },
    async listDecisions(projectId, query) {
      await sleep(80 / deps.speedUp);
      const result = page(projectId, query, deps.today, deps.closedRelease);
      if (query.reviewedOnly) {
        const reservations = deps.reservations(projectId);
        for (const row of result.items) {
          row.reservedTraining = reservations.get(row.decisionId) === 'training';
          row.reservedHoldout = reservations.get(row.decisionId) === 'holdout';
        }
      }
      return result;
    },
    async exportDecisions(projectId, { search, ...query }, format) {
      await sleep(80 / deps.speedUp);
      if (search && !deps.search) throw fail('not_found');
      if (deps.exportRefused) throw changedWhileWritten();
      const { items, nextCursor } =
        search && deps.search
          ? await deps.search(projectId, { ...search, ...query })
          : page(
              projectId,
              { ...query, limit: query.limit ?? 1000 },
              deps.today,
              deps.closedRelease,
            );
      const text =
        format === 'jsonl'
          ? items.map((d) => JSON.stringify(d)).join('\n') + '\n'
          : String.fromCharCode(0xfeff) +
            [
              'decisionId,time,project,source,name,verdict,partId',
              ...items.map((d) =>
                [d.decisionId, d.time, d.project, d.source, d.name, d.verdict, d.partId].join(','),
              ),
            ].join('\n') +
            '\n';
      return {
        blob: new Blob([text], { type: format === 'csv' ? 'text/csv' : 'application/x-ndjson' }),
        filename: `decisions.${format}`,
        nextCursor,
        count: items.length,
      };
    },
    async setWebhook(projectId, url) {
      await sleep(100 / deps.speedUp);
      if (url === null) {
        if (deps.reentry) deps.reentry.held = 0;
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
      if (deps.reentry) deps.reentry.held = 0;
      return { enabled: true, secret: `fake-webhook-secret-${Date.now().toString(36)}` };
    },
    async getWebhook(projectId) {
      await sleep(60 / deps.speedUp);
      const h = hooks.get(projectId);
      if (!h) {
        const held = deps.reentry?.held ?? 0;
        return {
          enabled: false,
          url: null,
          reentryRequired: held > 0,
          pendingCount: held,
          attempts: [],
        };
      }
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
        type: 'test',
        attemptedAt: new Date().toISOString(),
        attempt: 1,
        status: failing ? 503 : 204,
        error: failing ? 'http_error' : null,
      });
      return { deliveryId: delivery };
    },
  };
}
