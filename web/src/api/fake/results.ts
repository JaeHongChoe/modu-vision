import type {
  JudgeResult,
  Mark,
  Photo,
  Results,
  TaskKind,
  WrongAction,
  WrongPhoto,
} from '../types';
import { confidencePercent } from '../../domain/num';
import { accuracyText, outcomeHeadline, resultMetrics } from '../../domain/resultOutcome';
import { binaryEvaluation } from './binaryEvaluation';
import { fake as F } from './messages';
import { photoDataUrl, type PhotoSpec, type PlateDefect } from './photoArt';
import { fakeExplanationUrl } from './explanation';

const photo = (id: string, spec: PhotoSpec, file = `${id}.jpg`): Photo => ({
  id,
  file,
  url: photoDataUrl(spec),
});

interface WrongSeed {
  spec: PhotoSpec;
  truth: WrongPhoto['truth'];
  ai: WrongPhoto['ai'];
  confidence: number;
  reason: string;
  marks: Mark[];
  suspectLabel?: boolean;
  actions: WrongPhoto['actions'];
}

const similar = (label: string): WrongPhoto['actions'][number] => ({ action: 'similar', label });

/**
 * 가짜 결과. open이면 자동 합격이 열린 예시(검증 불량 60장을 모두 막음)이고, 근거(./evidence OPEN_GATE)는 현장에서 확인한 97묶음이다.
 * 기본 예시는 검증 불량 7장 중 1장을 놓친 결과로 HELD_GATE와 같다.
 */
export function buildResults(
  task: TaskKind,
  resolved: Record<string, string>,
  open = false,
): Results {
  const make = (seeds: WrongSeed[]): WrongPhoto[] =>
    seeds.map((s, i) => {
      const id = `wrong-${i}`;
      const w: WrongPhoto = {
        id,
        photo: photo(`${id}-photo`, s.spec, F.wrongFile(i + 1)),
        marks: s.marks,
        truth: s.truth,
        ai: s.ai,
        confidence: s.confidence,
        reason: s.reason,
        actions: s.actions,
      };
      if (s.suspectLabel) w.suspectLabel = true;
      // 분류 모델이 본 곳: 둘째 사진은 지도가 없는 경우(이유만 보인다)를 보인다.
      if (task === 'goodbad' || task === 'kinds')
        w.explanationUrl = fakeExplanationUrl(id, s.ai.label, i !== 1);
      const done = resolved[id];
      if (done) w.resolution = done;
      return w;
    });

  if (task === 'goodbad') {
    const G = F.results.goodbad;
    const { total, correct, defects, misses, overcalls, wrong, labels, counts } =
      binaryEvaluation(open);
    const detected = defects - misses;
    const outcome = { defects, missed: misses, errors: null, goods: total - defects, overcalls };
    const score = accuracyText({ correct, total, usedForSelection: false });
    return {
      score,
      cohort: 'test',
      tally: { correct, total },
      outcome,
      headline: { before: outcomeHeadline('시험', outcome), highlight: '', after: '' },
      facts: [
        { tone: 'ok', text: G.detected(defects, detected) },
        ...(misses ? [{ tone: 'bad' as const, text: G.missed(misses) }] : []),
        { tone: 'bad', text: G.overcalls(total - defects, overcalls) },
      ],
      advice: open ? F.results.goodbadOpen.advice : G.advice,
      wrong: make(
        wrong.map(({ spec, truth, predicted, score, defective }) => ({
          spec,
          truth: { label: truth, tone: defective ? 'bad' : 'ok' },
          ai: { label: predicted, tone: defective ? 'ok' : 'bad' },
          confidence: confidencePercent(score),
          reason: G.wrongs[defective ? 0 : 1].reason,
          marks: defective
            ? [{ shape: 'ellipse', x: 39, y: 38, w: 22, h: 24, tone: 'bad', dashed: true }]
            : [],
          actions: defective
            ? [{ action: 'relabel', label: '이름표 바꾸기' }]
            : [similar(G.wrongs[1].action)],
        })),
      ),
      metrics: resultMetrics('시험', { correct, total }, score, outcome),
      confusion: { labels, cells: counts },
    };
  }

  if (task === 'kinds') {
    const K = F.results.kinds;
    return {
      // 검증 사진은 모델을 고르는 데도 썼으므로 어느 칸에도 비율을 적지 않는다
      score: null,
      cohort: 'val',
      tally: { correct: 42, total: 45 },
      headline: { before: K.headline(45, 42), highlight: '', after: '' },
      facts: [
        { tone: 'ok', text: K.facts[0] },
        { tone: 'bad', text: K.facts[1] },
      ],
      advice: K.advice,
      wrong: make([
        {
          spec: { kind: 'washer', seed: 711 },
          truth: { label: F.labels.washer },
          ai: { label: F.labels.nut },
          confidence: 58,
          reason: K.wrongs[0].reason,
          marks: [],
          actions: [similar(K.similar[0])],
        },
        {
          spec: { kind: 'washer', seed: 714 },
          truth: { label: F.labels.washer },
          ai: { label: F.labels.nut },
          confidence: 54,
          reason: K.wrongs[1].reason,
          marks: [],
          actions: [similar(K.similar[1])],
        },
        {
          spec: { kind: 'nut', seed: 622 },
          truth: { label: F.labels.nut },
          ai: { label: F.labels.bolt },
          confidence: 51,
          reason: K.wrongs[2].reason,
          marks: [],
          actions: [similar(K.similar[2])],
        },
      ]),
      metrics: [
        { value: '42 / 45', ...K.metrics[0] },
        { value: '2 / 4', ...K.metrics[1] },
        { value: '40 / 41', ...K.metrics[2] },
      ],
      confusion: {
        labels: [F.labels.bolt, F.labels.nut, F.labels.washer],
        cells: [
          [22, 0, 0],
          [1, 18, 0],
          [0, 2, 2],
        ],
      },
    };
  }

  const L = F.results.location;
  return {
    score: null,
    cohort: 'val',
    headline: { before: L.headline, highlight: '', after: '' },
    facts: [
      { tone: 'ok', text: L.facts[0] },
      { tone: 'bad', text: L.facts[1] },
      { tone: 'bad', text: L.facts[2] },
    ],
    advice: L.advice,
    wrong: make([
      {
        spec: { kind: 'plate', seed: 951, defects: [{ t: '긁힘', x: 60, y: 60, w: 10, h: 6 }] },
        truth: { label: L.wrongs[0].truth },
        ai: { label: L.wrongs[0].ai },
        confidence: 0,
        reason: L.wrongs[0].reason,
        marks: [{ shape: 'rect', x: 57, y: 57, w: 16, h: 12, tone: 'bad', dashed: true }],
        actions: [similar(L.similar)],
      },
      {
        spec: { kind: 'plate', seed: 952, defects: [] },
        truth: { label: L.wrongs[1].truth },
        ai: { label: L.wrongs[1].ai },
        confidence: 64,
        reason: L.wrongs[1].reason,
        marks: [{ shape: 'rect', x: 15, y: 26, w: 14, h: 12, tone: 'accent' }],
        actions: [similar(L.similar)],
      },
    ]),
    metrics: [
      { value: '8 / 9', ...L.metrics[0] },
      { value: '8 / 9', ...L.metrics[1] },
    ],
    metricsNote: L.metricsNote,
  };
}

export function resolutionText(action: WrongAction): string {
  if (action === 'relabel') return F.resolution.relabel;
  if (action === 'keep') return F.resolution.keep;
  return F.resolution.similar;
}

/* ---------- 새 사진 즉시 판정 ---------- */
export function testSampleSpecs(task: TaskKind): PhotoSpec[] {
  if (task === 'goodbad')
    return [
      { kind: 'bolt', seed: 2001 },
      { kind: 'bolt', defect: 'crack', seed: 2002 },
      { kind: 'bolt', defect: 'scratch', seed: 2003 },
      { kind: 'bolt', defect: 'fine', seed: 2004 },
    ];
  if (task === 'kinds')
    return [
      { kind: 'bolt', seed: 2101 },
      { kind: 'nut', seed: 2102 },
      { kind: 'washer', seed: 2103 },
    ];
  return [
    { kind: 'plate', seed: 2201, defects: [{ t: '찍힘', x: 30, y: 60, w: 9, h: 8 }] },
    { kind: 'plate', seed: 2202, defects: [] },
    {
      kind: 'plate',
      seed: 2203,
      defects: [
        { t: '긁힘', x: 60, y: 30, w: 16, h: 9 },
        { t: '찍힘', x: 44, y: 62, w: 8, h: 7 },
      ],
    },
  ];
}

const PART_NAMES: Record<string, string> = {
  bolt: F.labels.bolt,
  nut: F.labels.nut,
  washer: F.labels.washer,
};

export function judgeSpec(task: TaskKind, spec: PhotoSpec): Omit<JudgeResult, 'photo'> {
  const base = { seconds: 0.2 };
  const J = F.judge;
  if (task === 'goodbad') {
    if (!spec.defect)
      return {
        ...base,
        marks: [],
        verdict: J.ok.verdict,
        tone: 'ok',
        confidence: 97,
        reason: J.ok.reason,
      };
    if (spec.defect === 'fine')
      return {
        ...base,
        marks: [{ shape: 'ellipse', x: 39, y: 38, w: 22, h: 24, tone: 'warn' }],
        verdict: J.recheck.verdict,
        tone: 'recheck',
        confidence: 58,
        reason: J.recheck.reason,
      };
    return {
      ...base,
      marks: [{ shape: 'ellipse', x: 34, y: 32, w: 32, h: 32, tone: 'bad' }],
      verdict: J.bad.verdict,
      tone: 'bad',
      confidence: 94,
      reason: J.bad.reason(J.defectWords[spec.defect] ?? J.bad.fallback),
    };
  }
  if (task === 'kinds') {
    const confidence = spec.kind === 'washer' ? 67 : 96;
    return {
      ...base,
      marks: [],
      verdict: PART_NAMES[spec.kind] ?? J.unknownKind,
      tone: 'kind',
      confidence,
      reason: confidence > 80 ? J.kindsSure : J.kindsUnsure,
    };
  }
  const ds: PlateDefect[] = spec.defects ?? [];
  if (ds.length === 0)
    return {
      ...base,
      marks: [],
      verdict: J.locOk.verdict,
      tone: 'ok',
      confidence: 95,
      reason: J.locOk.reason,
    };
  return {
    ...base,
    marks: ds.map((d) => ({
      shape: 'rect' as const,
      x: d.x - 2,
      y: d.y - 2,
      w: d.w + 4,
      h: d.h + 4,
      tone: 'accent' as const,
      label: d.t,
    })),
    verdict: J.locBad(ds.length),
    tone: 'bad',
    confidence: 91,
    reason: J.locReason(ds.map((d) => d.t).join(', ')),
  };
}
