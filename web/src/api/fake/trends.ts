import { searchText } from '../../domain/searchText';
import type { DecisionRecord, OperationTrends, ParetoItem, TrendDay } from '../generated';
import type { DecisionSearchQuery, TrendsApi } from '../trends';
import { ApiError } from '../types';
import { operationBound } from '../../domain/operationTime';
import { siteDay, siteZone } from '../../domain/siteTime';
import { yieldRange } from '../../domain/trends';
import { rng } from './photoArt';

/**
 * 운영 추이와 결정 기록 검색의 가짜 서버 (합성 값). 장면은 현장 장면(`field=`)을 같이 쓴다.
 *   (없음)·quiet  1년치 기록. 재검률이 보류 초기 35%에서 20% 남짓으로 내려오고, 보류 기간에 놓쳤을 불량 1장
 *   short         최근 4일만 기록
 *   empty·none    기록 없음 (none은 운영 모델도 없음)
 *   loading       응답이 오지 않음
 *   error         서버에 연결하지 못함
 */
export interface FakeTrendsDeps {
  scene: string;
  speedUp: number;
  activeModel: (projectId: string) => string | null;
  photoUrls: (projectId: string) => string[];
}

const TYPES = ['긁힘', '찍힘', '이물', '변색', '버', '균열'];
const TYPE_WEIGHTS = [0.38, 0.24, 0.15, 0.1, 0.07, 0.04];
const UNTYPED = 0.02;
const YEAR = 366;
/** 오늘부터 거꾸로 세어 7일마다 쉬는 날의 자리 (3, 10, 17…일 전). 그 전날은 적게 검사한다 */
const REST_AGE = 3;
const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** 현장 시간대의 오늘부터 거꾸로 n일 */
export function dayList(n: number): string[] {
  const today = Date.parse(siteDay(new Date()) + 'T00:00:00Z');
  return Array.from({ length: n }, (_, i) =>
    new Date(today - (n - 1 - i) * 86_400_000).toISOString().slice(0, 10),
  );
}

function seedOf(id: string): number {
  let h = 2166136261;
  for (const c of id) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  return h >>> 0;
}

interface DayFacts {
  day: string;
  total: number;
  passed: number;
  failed: number;
  pending: number;
  routed: number;
  held: number;
  heldOk: number;
  heldNg: number;
  heldOpen: number;
  types: Record<string, number>;
}

/**
 * 프로젝트마다 같은 1년치 하루 합계. 보류는 1년 전부터 이어진다.
 * 쉬는 날과 적게 검사하는 날은 요일이 아니라 오늘부터 거꾸로 센 날 수로 정한다(7일마다 하루씩).
 * 그래서 어느 요일, 몇 시에 열어도 날짜만 다르고 값의 모양은 같다: 오늘과 어제에는 늘 검사가 있다.
 */
function yearOf(id: string, scene: string): DayFacts[] {
  const r = rng(seedOf(id));
  const days = dayList(YEAR);
  const recent = scene === 'short' ? 4 : YEAR;
  return days.map((day, i) => {
    const facts: DayFacts = {
      day,
      total: 0,
      passed: 0,
      failed: 0,
      pending: 0,
      routed: 0,
      held: 0,
      heldOk: 0,
      heldNg: 0,
      heldOpen: 0,
      types: Object.create(null),
    };
    // 첫날: 오늘 하루만 검사했고 재검 대부분이 아직 확인을 기다린다 (확정분 수율이 낮게 보이는 장면)
    if (scene === 'first-day') {
      if (i !== YEAR - 1) return facts;
      Object.assign(facts, { total: 350, failed: 58, pending: 274, passed: 18, routed: 292 });
      Object.assign(facts, { held: 232, heldOk: 18, heldOpen: 214 });
      facts.types = { '': 58 };
      return facts;
    }
    const age = YEAR - 1 - i;
    const rest = age % 7 === REST_AGE;
    if (i < YEAR - recent || rest) return facts;
    const total = Math.round((age % 7 === REST_AGE + 1 ? 180 : 420) + r() * 140);
    const failRate = 0.018 + r() * 0.012 + (age > 200 && age < 215 ? 0.02 : 0);
    const failed = Math.round(total * failRate);
    const reviewRate = 0.2 + 0.15 * Math.min(1, age / 300) + (r() - 0.5) * 0.04;
    // closed-release: 자동 합격이 없으면 모델이 불합격으로 답한 사진(불량의 약 4분의 3)을 빼고 모두 사람이 본다
    const closed = scene === 'closed-release';
    const routed = closed ? total - Math.round(failed * 0.75) : Math.round(total * reviewRate);
    const pending =
      age === 0
        ? Math.round(routed * (closed ? 0.1 : 0.3))
        : age === 1 && !closed
          ? Math.round(routed * 0.05)
          : 0;
    const held = Math.round(routed * 0.78);
    const heldNg = age === 23 ? 1 : 0;
    // 오늘과 어제의 확인 대기는 모델도 합격으로 보지 못한 사진이다. 합격 후보가 기다리는 장면은 first-day다.
    const heldOpen = 0;
    facts.total = total;
    facts.failed = failed;
    facts.pending = pending;
    facts.passed = total - failed - pending;
    facts.routed = routed;
    facts.held = held;
    facts.heldNg = heldNg;
    facts.heldOpen = heldOpen;
    facts.heldOk = held - heldNg - heldOpen;
    for (let k = 0; k < failed; k++) {
      const roll = r();
      let name = '';
      if (roll >= UNTYPED) {
        let acc = UNTYPED;
        name = TYPES[TYPES.length - 1] as string;
        for (let t = 0; t < TYPES.length; t++) {
          acc += (TYPE_WEIGHTS[t] as number) * (1 - UNTYPED);
          if (roll < acc) {
            name = TYPES[t] as string;
            break;
          }
        }
      }
      facts.types[name] = (facts.types[name] ?? 0) + 1;
    }
    return facts;
  });
}

function counts(
  f: Pick<DayFacts, 'total' | 'passed' | 'failed' | 'pending' | 'routed' | 'heldOpen'>,
) {
  return {
    total: f.total,
    passed: f.passed,
    failed: f.failed,
    pending: f.pending,
    routed: f.routed,
    candidates: f.heldOpen,
    ...yieldRange(f.passed, f.failed, f.heldOpen),
    reviewRate: f.total ? f.routed / f.total : null,
  };
}

/** 검색용 최근 기록 (24일, 하루 36장). 대조의 놓쳤을 불량과 같은 날·시각·이름을 쓴다. */
function recordsOf(id: string, model: string, lastMiss: string | null): DecisionRecord[] {
  const r = rng(seedOf(id) ^ 0x5bd1e995);
  const out: DecisionRecord[] = [];
  const days = dayList(24);
  days.forEach((day, d) => {
    for (let k = 0; k < 36; k++) {
      // 현장의 그날 08:00부터 13분 간격
      const at = new Date(
        Date.parse(operationBound(day, false, siteZone())!) + (8 * 60 + k * 13) * 60_000,
      );
      const roll = r();
      const failed = roll < 0.08;
      const held = !failed && roll < 0.4;
      const miss = day === lastMiss && k === 5;
      const pending = held && d === days.length - 1 && k > 30;
      const verdict = failed || miss ? '불합격' : pending ? '재검' : '합격';
      const type = failed ? (TYPES[Math.floor(r() * 3) + (r() < 0.2 ? 3 : 0)] as string) : null;
      const serial = String(d * 36 + k + 1).padStart(4, '0');
      const stamp = day.replaceAll('-', '');
      out.push({
        decisionId: `fake-${d}-${k}`,
        time: at.toISOString(),
        project: id,
        source: k % 3 === 0 ? 'watch' : 'api',
        modelId: model,
        modelVersion: null,
        modelDisplayName: '모델 1',
        policy: null,
        policyVersion: null,
        photoHash: null,
        name: `cam${(k % 2) + 1}_${stamp}_${serial}.png`,
        partId: k % 3 === 0 ? null : `P${stamp.slice(2)}-${serial}`,
        verdict,
        reasons: held || miss ? ['operator_decision'] : [verdict],
        regions: type ? [{ cls: type }] : [],
        overrideHistory:
          (held || miss) && !pending
            ? [{ actor: 'inspector', at: at.toISOString(), decision: miss ? 'NG' : 'OK' }]
            : [],
        // 보류 중 모델이 합격으로 본 사진 (검색의 `held`)
        ...(held || miss ? { fieldAssignment: { stream: 'held' } } : {}),
      } as DecisionRecord);
    }
  });
  return out.reverse();
}

export function createFakeTrends(deps: FakeTrendsDeps): TrendsApi {
  const { scene } = deps;
  const cache = new Map<string, DayFacts[]>();
  const year = (id: string) => {
    if (!cache.has(id)) cache.set(id, yearOf(id, scene));
    return cache.get(id) as DayFacts[];
  };
  const gate = async () => {
    await sleep(120 / deps.speedUp);
    if (scene === 'loading') await new Promise(() => undefined);
    if (scene === 'error')
      throw new ApiError('network', '서버에 연결하지 못했습니다. 잠시 후 다시 시도하십시오.');
  };
  const active = (id: string) => (scene === 'none' ? null : (deps.activeModel(id) ?? 'model1'));
  const empty = scene === 'empty' || scene === 'none';

  return {
    async trends(id, days): Promise<OperationTrends> {
      await gate();
      const all = empty ? dayList(YEAR).map((day) => ({ ...blank(day) })) : year(id);
      const window = all.slice(-days);
      const sum = window.reduce(
        (a, f) => {
          a.total += f.total;
          a.passed += f.passed;
          a.failed += f.failed;
          a.pending += f.pending;
          a.routed += f.routed;
          a.held += f.held;
          a.heldOk += f.heldOk;
          a.heldNg += f.heldNg;
          a.heldOpen += f.heldOpen;
          for (const [t, n] of Object.entries(f.types)) a.types[t] = (a.types[t] ?? 0) + n;
          return a;
        },
        { ...blank(''), types: Object.create(null) as Record<string, number> },
      );
      const pareto: ParetoItem[] = Object.entries(sum.types)
        .map(([type, count]) => ({ type: type || null, count }))
        .sort((a, b) => b.count - a.count || (a.type === null ? 1 : b.type === null ? -1 : 0));
      const model = active(id);
      const misses = window.filter((f) => f.heldNg > 0);
      const lastMiss = all.filter((f) => f.heldNg > 0).at(-1)?.day ?? null;
      const firstHeld = all.find((f) => f.held > 0)?.day ?? null;
      const urls = deps.photoUrls(id);
      const records = model && !empty ? recordsOf(id, model, lastMiss) : [];
      return {
        timeZone: siteZone(),
        start: window[0]?.day ?? '',
        end: window.at(-1)?.day ?? '',
        activeModelId: model,
        uncertainRecords: 0,
        openLineReviews:
          !empty && model
            ? records.filter((d) => d.source === 'api' && d.verdict === '재검' && !d.trial).length
            : 0,
        days: window.map((f): TrendDay => ({ day: f.day, ...counts(f) })),
        totals: counts(sum),
        pareto,
        failedPhotos: sum.failed,
        hold: model
          ? {
              modelId: model,
              held: sum.held,
              confirmedPass: sum.heldOk,
              confirmedFail: sum.heldNg,
              open: sum.heldOpen,
              basisUnknown: 0,
              firstHeldDay: firstHeld,
              lastMissDay: lastMiss,
              misses: misses.length
                ? records
                    .filter((d) => d.fieldAssignment && d.verdict === '불합격')
                    .map(({ decisionId, name, time }, i) => ({
                      decisionId,
                      name,
                      time,
                      imageUrl: urls[i % Math.max(1, urls.length)] ?? null,
                    }))
                : [],
            }
          : null,
      };
    },
    async search(id, query: DecisionSearchQuery) {
      await gate();
      if (empty) return { items: [], nextCursor: null };
      const model = active(id);
      if (!model || (query.modelId && query.modelId !== model))
        return { items: [], nextCursor: null };
      const all = recordsOf(id, model, year(id).findLast((f) => f.heldNg > 0)?.day ?? null);
      const text = searchText((query.q ?? '').trim());
      const hit = all.filter((d) => {
        if (text) {
          const part = searchText(d.partId ?? '');
          const name = searchText(d.name);
          const field = query.field ?? 'any';
          const ok =
            (field === 'decision' && d.decisionId === text) ||
            ((field === 'any' || field === 'part') && part.startsWith(text)) ||
            ((field === 'any' || field === 'name') && name.includes(text));
          if (!ok) return false;
        }
        const types = d.regions.map((r) => String((r as { cls?: string }).cls ?? ''));
        if (query.defectType !== undefined) {
          if (d.verdict !== '불합격') return false;
          if (query.defectType === '' ? types.length > 0 : !types.includes(query.defectType))
            return false;
        }
        if (query.verdict && d.verdict !== query.verdict) return false;
        if (query.held && !d.fieldAssignment) return false;
        if (query.start && d.time < query.start) return false;
        if (query.end && d.time >= query.end) return false;
        return true;
      });
      const from = query.after ? hit.findIndex((d) => d.decisionId === query.after) + 1 : 0;
      const limit = query.limit ?? 50;
      const items = hit.slice(from, from + limit);
      return {
        items,
        nextCursor: from + limit < hit.length ? (items.at(-1)?.decisionId ?? null) : null,
      };
    },
  };
}

function blank(day: string): DayFacts {
  return {
    day,
    total: 0,
    passed: 0,
    failed: 0,
    pending: 0,
    routed: 0,
    held: 0,
    heldOk: 0,
    heldNg: 0,
    heldOpen: 0,
    types: Object.create(null),
  };
}
