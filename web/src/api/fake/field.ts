import type { fieldService } from '../field';
import type { DriftAlert, DriftDay, FieldSummary, PhotoResponse, Thresholds } from '../generated';
import { ApiError, type Dataset, type Photo } from '../types';
import { rng } from './photoArt';

type FieldApi = ReturnType<typeof fieldService>;

/**
 * 현장 학습·변화 감지의 가짜 서버 (합성 값). 장면은 주소의 `field=`로 고른다.
 *   (없음)   30일 기록, 최근 재검률 상승과 사진 밝기 변화로 알림 3건, 재학습 제안
 *   quiet    30일 기록, 모두 허용 범위 안
 *   short    최근 4일만 기록 (사람이 확인한 합격 판정이 아직 없어 변경률은 알 수 없음)
 *   empty    사용할 모델은 있으나 검사 기록이 없음
 *   none     사용할 모델이 없음
 *   loading  응답이 오지 않음
 *   error    서버에 연결하지 못함
 */
export interface FakeFieldDeps {
  scene: string;
  speedUp: number;
  dataset: (projectId: string) => Dataset;
  activeModel: (projectId: string) => string | null;
}

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
const LIMITS = { reviewRate: 0.2, passToFailRate: 0.02, inputRelativeChange: 0.25 };

function photosOf(d: Dataset): Photo[] {
  return Array.isArray(d.photos) ? d.photos : Object.values(d.photos);
}

/** 서버와 같이 세계 표준시 날짜 칸으로 오늘부터 거꾸로 n일 */
function dayKeys(days: number): string[] {
  const today = new Date();
  const base = Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate());
  return Array.from({ length: days }, (_, i) =>
    new Date(base - (days - 1 - i) * 86_400_000).toISOString().slice(0, 10),
  );
}

function emptyDay(day: string): DriftDay {
  return {
    day,
    status: 'unknown',
    volume: 0,
    verdictMix: {},
    reviewRate: null,
    reviewed: 0,
    overrideRate: null,
    passToFailRate: null,
    passToFail: 0,
    failToPass: 0,
    scores: null,
    inputs: {},
    alerts: [],
  };
}

function buildDays(scene: string, keys: string[], t: Thresholds, urls: string[]): DriftDay[] {
  const limits = { ...LIMITS, ...t };
  const r = rng(7);
  return keys.map((key, i) => {
    const fromEnd = keys.length - 1 - i;
    if (scene === 'empty' || scene === 'none') return emptyDay(key);
    if (scene === 'short' && fromEnd > 3) return emptyDay(key);
    const weekday = new Date(key + 'T00:00:00Z').getUTCDay();
    const weekend = weekday === 0 || weekday === 6;
    const volume = Math.round((weekend ? 30 : 110) + r() * 40);
    const loud = scene === '' || scene === 'alert';
    let reviewRate = 0.05 + r() * 0.05;
    if (loud && fromEnd <= 2) reviewRate = [0.26, 0.19, 0.15][fromEnd]!;
    const review = Math.round(volume * reviewRate);
    const fail = Math.round(volume * (0.03 + r() * 0.03));
    const pass = volume - review - fail;
    const reviewed = scene === 'short' ? 0 : Math.round(review + volume * 0.06);
    // 사람이 확인한 합격 판정 수: 평일은 넉넉해 한 장이 바뀌어도 2% 안이다
    const passes = Math.max(1, Math.round(volume * 0.6));
    const passToFail = loud && fromEnd === 9 ? 3 : !weekend && r() < 0.25 ? 1 : 0;
    const passToFailRate = reviewed ? passToFail / passes : null;
    const failToPass = r() < 0.5 ? 1 : 0;
    const overturned = reviewed
      ? Math.min(reviewed, passToFail + failToPass + Math.round(review * 0.3))
      : 0;
    const bright = loud && fromEnd === 0 ? 0.31 : 0.04 + r() * 0.06;
    const inputs = {
      brightness: { mean: 128 * (1 + bright), trainingMean: 128, relativeChange: bright },
      sharpness: { mean: 410, trainingMean: 400, relativeChange: 0.025 + r() * 0.02 },
      pixels: { mean: 307200, trainingMean: 307200, relativeChange: 0 },
    };
    const values: Record<string, number | null> = {
      reviewRate: (volume ? review / volume : null) ?? null,
      passToFailRate,
      brightness: bright,
      sharpness: inputs.sharpness.relativeChange,
      pixels: 0,
    };
    const alerts: DriftAlert[] = [];
    const check = (metric: string, limit: number, count: number) => {
      const v = values[metric];
      if (v != null && v > limit)
        alerts.push({
          metric,
          value: v,
          threshold: limit,
          evidence: Array.from({ length: count }, (_, k) => ({
            decisionId: `${key}-${metric}-${k}`,
            photoHash: null,
            imageUrl: k === 2 ? null : (urls[(i + k) % Math.max(1, urls.length)] ?? null),
          })),
        });
    };
    check('reviewRate', limits.reviewRate, 11);
    check('passToFailRate', limits.passToFailRate, passToFail);
    for (const m of ['brightness', 'sharpness', 'pixels'])
      check(m, limits.inputRelativeChange, Math.min(volume, 6));
    return {
      day: key,
      status: alerts.length ? 'alert' : passToFailRate == null ? 'unknown' : 'within_thresholds',
      volume,
      verdictMix: { 합격: pass, 재검: review, 불합격: fail },
      reviewRate: values.reviewRate ?? null,
      reviewed,
      overrideRate: reviewed ? overturned / reviewed : null,
      passToFailRate,
      passToFail,
      failToPass,
      scores: null,
      inputs,
      alerts,
    } satisfies DriftDay;
  });
}

export function createFakeField(deps: FakeFieldDeps): FieldApi {
  const thresholds = new Map<string, Thresholds>();
  const sent = new Set<string>();
  const scene = deps.scene;
  const gate = async () => {
    await sleep(120 / deps.speedUp);
    if (scene === 'loading') await new Promise(() => undefined);
    if (scene === 'error')
      throw new ApiError('network', '서버에 연결하지 못했습니다. 잠시 후 다시 시도하십시오.');
  };
  const active = (id: string) => (scene === 'none' ? null : (deps.activeModel(id) ?? 'model1'));

  const summary = (id: string): FieldSummary => {
    if (scene === 'empty' || scene === 'none')
      return {
        activeModelId: active(id),
        since: null,
        byDecision: {},
        byAgreement: {},
        confirmed: 0,
        suggestRetraining: false,
        reasons: [],
      };
    return {
      activeModelId: active(id),
      since: Math.floor(Date.UTC(2026, 10, 3, 1, 20) / 1000),
      byDecision: { NG: 9 + sent.size, OK: 3 },
      byAgreement: { disagree: 7, agree: 4, unknown: 1 },
      confirmed: 12,
      suggestRetraining: scene !== 'quiet',
      reasons: scene !== 'quiet' ? ['confirmed_field_photos_at_least_10'] : [],
    };
  };

  return {
    async pending(id) {
      await gate();
      const d = deps.dataset(id);
      const labels =
        d.kind === 'classification'
          ? Object.fromEntries(d.labels.map((l) => [l.name, l.photoIds.length]))
          : {};
      const items: PhotoResponse[] =
        scene === 'empty' || scene === 'none'
          ? []
          : photosOf(d)
              .slice(0, 4)
              .map((p, i) => ({
                id: p.id,
                name: `현장_${String(i + 1).padStart(3, '0')}.jpg`,
                thumbnailUrl: p.url,
                label: null,
                split: null,
                reviewed: false,
                labelSource: 'field',
                pendingLabel: i === 1 ? 'OK' : 'NG',
              }));
      return {
        items,
        counts: { total: items.length, labels },
        nextCursor: null,
        duplicateCount: 0,
      };
    },
    async summary(id) {
      await gate();
      return summary(id);
    },
    async drift(id, days = 30) {
      await gate();
      const t = thresholds.get(id) ?? LIMITS;
      const urls = photosOf(deps.dataset(id)).map((p) => p.url);
      return {
        activeModelId: active(id),
        thresholds: { ...LIMITS, ...t },
        days: buildDays(scene, dayKeys(days), t, urls),
      };
    },
    async send(id, decisionId, flagged = false) {
      await sleep(150 / deps.speedUp);
      sent.add(decisionId);
      const photo = photosOf(deps.dataset(id))[0];
      return {
        photoId: photo?.id ?? 'p1',
        proposedLabel: null,
        provenance: [
          {
            run: 'run-field',
            decisionId,
            decision: 'NG',
            modelDecision: 'OK',
            reviewer: '민수',
            reviewedAt: new Date().toISOString(),
            sentBy: 'admin',
            flagged,
          },
        ],
      };
    },
    async freeze(_id, decisionIds) {
      await sleep(150 / deps.speedUp);
      return { count: decisionIds.length };
    },
    async compare(id, model) {
      await sleep(400 / deps.speedUp);
      const current = active(id) ?? 'model1';
      return {
        activeModelId: current,
        candidateId: model,
        items: Array.from({ length: 10 }, (_, i) => ({
          decisionId: 'd' + i,
          truth: 'NG',
          predictions: { [current]: i < 7 ? 'NG' : 'OK', [model]: i < 9 ? 'NG' : 'OK' },
        })),
        correct: { [current]: 7, [model]: 9 },
      };
    },
    async save(id, t) {
      await sleep(200 / deps.speedUp);
      thresholds.set(id, t);
      return t;
    },
  };
}
