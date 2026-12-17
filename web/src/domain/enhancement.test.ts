import { describe, expect, it } from 'vitest';
import { enhancement as messages } from '../messages.enhancement';
import type { EnhancementAudit, EnhancementComparison } from '../api/enhancement';
import type { CatalogueModel } from '../api/training';
import {
  bodyFromResolved,
  draftFor,
  emptyGrid,
  impactRows,
  impactPhotos,
  inconsistentNewMisses,
  isLearned,
  pairProblems,
  readImpact,
  recipeBody,
  recipeProblem,
  sceneCount,
  type PairDraft,
} from './enhancement';

const entry = (ranges: Record<string, number[]>, defaults: Record<string, number> = {}) =>
  ({ ranges, defaults }) as unknown as CatalogueModel;
const labels = { strength: '강도', gamma: '감마', scale: '배율' };

describe('검사 전처리 설정', () => {
  it('카탈로그의 기본값으로 시작하고 그 방법의 매개변수만 보낸다', () => {
    const d = draftFor(
      'sharpen',
      entry({ sigma: [0.3, 5], strength: [0, 2] }, { sigma: 1, strength: 0.5 }),
    );
    expect(recipeBody(d, '선명화')).toEqual({
      name: '선명화',
      method: 'sharpen',
      sigma: 1,
      strength: 0.5,
    });
    const g = draftFor('illumination', entry({ gamma: [0.3, 3] }, { gamma: 0.7 }));
    expect(recipeBody({ ...g, name: ' 어두운 사진 ' }, 'x')).toEqual({
      name: '어두운 사진',
      method: 'illumination',
      gamma: 0.7,
    });
  });

  it('서버 범위를 먼저 검사한다: 강도는 0 초과, 배율은 정수', () => {
    const e = entry({ strength: [0, 16] }, { strength: 4 });
    const d = draftFor('denoise', e);
    expect(recipeProblem(d, e, labels)).toBeNull();
    expect(recipeProblem({ ...d, values: { strength: 0 } }, e, labels)).toMatch(/0 초과 16 이하/);
    expect(recipeProblem({ ...d, values: { strength: 17 } }, e, labels)).toMatch(/16 이하/);
    const s = entry({ scale: [2, 4] }, { scale: 2 });
    const up = draftFor('bicubic', s);
    expect(recipeProblem({ ...up, values: { scale: 2.5 } }, s, labels)).toMatch(/정수/);
    expect(recipeProblem({ ...up, values: { scale: 5 } }, s, labels)).toMatch(/4 이하/);
  });

  it('평탄장은 교정 밝기 9칸이 모두 1~255여야 하고, 복원은 모델이 있어야 한다', () => {
    const d = draftFor('flat_field', undefined);
    expect(recipeProblem(d, undefined, labels)).toMatch(/9칸/);
    const full = { ...d, grid: Array.from({ length: 9 }, () => '128') };
    expect(recipeProblem(full, undefined, labels)).toBeNull();
    expect(recipeBody(full, 'x').referenceGrid).toEqual(Array(9).fill(128));
    expect(
      recipeProblem({ ...full, grid: [...full.grid.slice(0, 8), '300'] }, undefined, labels),
    ).toMatch(/1~255/);
    expect(recipeProblem(draftFor('restoration', undefined), undefined, labels)).toMatch(
      /복원 모델/,
    );
    expect(emptyGrid()).toHaveLength(9);
  });

  it('서버가 확정해 준 설정에서 요청 본문을 되돌릴 때 서버 필드를 빼고 쓰지 않는 scale도 뺀다', () => {
    const body = bodyFromResolved({
      name: '어두운 사진',
      method: 'illumination',
      gamma: 0.7,
      scale: 1,
      version: 1,
    });
    expect(body).toEqual({ name: '어두운 사진', method: 'illumination', gamma: 0.7 });
    const up = bodyFromResolved({ name: '확대', method: 'bicubic', scale: 2, version: 1 });
    expect(up.scale).toBe(2);
    expect(
      bodyFromResolved({
        name: '복원',
        method: 'restoration',
        modelId: 'job_enhance_a',
        graphSha256: 'x',
        scale: 1,
      }),
    ).toEqual({ name: '복원', method: 'restoration', modelId: 'job_enhance_a' });
  });

  it('학습형은 realesrnet과 사진 쌍 복원이다', () => {
    expect(isLearned('realesrnet')).toBe(true);
    expect(isLearned('restoration')).toBe(true);
    expect(isLearned('clahe')).toBe(false);
  });
});

describe('사진 쌍', () => {
  const pair = (i: number, low: string | null = `low${i}`): PairDraft => ({
    highPhotoId: `high${i}`,
    lowPhotoId: low,
    scene: `장면 ${i}`,
  });
  const six = Array.from({ length: 6 }, (_, i) => pair(i));

  it('장면 6개가 모이면 문제가 없다', () => {
    expect(pairProblems('real', six)).toEqual([]);
    expect(sceneCount(six)).toBe(6);
  });

  it('장면 수는 대소문자·공백을 무시한다', () => {
    const dup = [...six.slice(0, 5), { ...pair(9), scene: ' 장면 1 ' }];
    expect(sceneCount(dup)).toBe(5);
    expect(pairProblems('real', dup).join(' ')).toMatch(/6개 이상/);
  });

  it('입력 사진이 없거나 같은 사진이면 알린다', () => {
    expect(pairProblems('real', [...six.slice(0, 5), pair(5, null)]).join(' ')).toMatch(
      /복원할 사진이 필요/,
    );
    expect(
      pairProblems('real', [...six.slice(0, 5), { ...pair(5), lowPhotoId: 'high5' }]).join(' '),
    ).toMatch(/서로 다른 사진/);
    // 합성 열화에서는 입력 사진이 필요 없다
    expect(
      pairProblems(
        'synthetic',
        six.map((p) => ({ ...p, lowPhotoId: null })),
      ),
    ).toEqual([]);
  });

  it('같은 사진이 다른 장면에 있으면 알린다', () => {
    const clash = [...six.slice(0, 5), { ...pair(5), highPhotoId: 'high0' }];
    expect(pairProblems('real', clash).join(' ')).toMatch(/서로 다른 장면/);
  });
});

const counts = (missed: number, falseRejects: number, review: number) => ({
  total: 17,
  defects: 5,
  missed,
  falseRejects,
  review,
  meanMs: 3,
});
const comparison = (
  before: [number, number, number],
  after: [number, number, number],
  newMisses = 0,
): EnhancementComparison => ({
  before: counts(...before),
  after: counts(...after),
  changed: 0,
  newMisses,
  recoveredMisses: 0,
});
const audit = (over: Partial<EnhancementAudit>): EnhancementAudit => ({
  modelId: 'm',
  recipe: { name: 'x', method: 'illumination' },
  validation: comparison([1, 12, 0], [0, 11, 0]),
  test: comparison([1, 12, 0], [1, 11, 0]),
  recommended: true,
  reason: 'frozen_cohort_improved',
  ...over,
});

describe('검사 영향 확인', () => {
  it('시간 기록이 없으면 0으로 바꾸지 않고 장치·사진 크기와 준비 판정 조건을 알린다', () => {
    for (const value of [undefined, null, NaN, -1, Infinity])
      expect(messages.impactMsValue(value)).toBe('기록 없음');
    expect(messages.impactMsValue(0.021)).toBe('0.1 ms 미만');
    expect(messages.impactMsValue(51.829)).toBe('51.8 ms');
    expect(messages.impactMsContext({})).toBe(
      '판정 장치 기록 없음 · 원본 사진 크기 기록 없음 · 준비 판정 기록 없음',
    );
    expect(
      messages.impactMsContext({
        device: { kind: 'cpu', provider: 'CPUExecutionProvider' },
        photoSizesVary: true,
        warmupPerMethod: 1,
      }),
    ).toBe('CPU · 원본 사진 크기가 서로 다름 · 보정 전후 각각 준비 판정 1장 제외');
    expect(messages.impactMsContext({ photoSize: { width: 1260, height: 375 } })).toContain(
      '원본 사진 1,260×375',
    );
  });

  it('늘어난 쪽을 나쁨, 줄어든 쪽을 좋음으로 센다', () => {
    expect(impactRows(comparison([0, 12, 1], [2, 10, 1])).map((r) => [r.id, r.direction])).toEqual([
      ['missed', 'worse'],
      ['falseRejects', 'better'],
      ['review', 'same'],
    ]);
  });

  it('장수가 비거나 같은 사진이라고 볼 수 없으면 비교와 추천을 보류한다', () => {
    const missing = audit({});
    delete missing.test.after.missed;
    expect(impactRows(missing.test)).toEqual([]);
    expect(readImpact(missing)).toEqual({
      recommended: false,
      why: 'incomplete',
      contradiction: true,
    });
    for (const bad of [
      { total: 16 },
      { defects: 6 },
      { missed: -1 },
      { review: 0.5 },
      { falseRejects: 13 },
      { total: undefined },
      { defects: undefined },
      { review: undefined },
      { falseRejects: undefined },
    ]) {
      const row = audit({});
      Object.assign(row.validation.after, bad);
      expect(readImpact(row)).toEqual({
        recommended: false,
        why: 'incomplete',
        contradiction: true,
      });
    }
    const recorded = audit({});
    delete recorded.test.before.meanMs;
    expect(readImpact(recorded).recommended).toBe(true);
  });

  it('검증과 시험 중 한 쪽이라도 재검이나 과검출이 늘거나 아무것도 줄지 않으면 서버의 추천을 막는다', () => {
    for (const row of [
      audit({ test: comparison([1, 11, 0], [1, 12, 0]) }),
      audit({ validation: comparison([1, 12, 0], [0, 11, 1]) }),
      audit({
        validation: comparison([0, 12, 0], [0, 12, 0]),
        test: comparison([1, 12, 0], [1, 12, 0]),
      }),
    ])
      expect(readImpact(row)).toEqual({
        recommended: false,
        why: 'no_benefit',
        contradiction: true,
      });
    expect(readImpact(audit({ reason: 'unknown' })).recommended).toBe(false);
  });

  it('모두 줄거나 같으면 서버의 추천을 그대로 받는다', () => {
    expect(readImpact(audit({}))).toEqual({ recommended: true, why: null, contradiction: false });
  });

  it('미검이 늘면 서버가 추천이라고 해도 추천으로 보이지 않고 모순을 알린다', () => {
    const r = readImpact(
      audit({
        validation: comparison([0, 12, 1], [1, 12, 1]),
        recommended: true,
        reason: 'frozen_cohort_improved',
      }),
    );
    expect(r).toEqual({ recommended: false, why: 'missed_increased', contradiction: true });
  });

  it('새로 놓친 불량이 있으면 놓친 수가 같아도 추천하지 않는다', () => {
    const r = readImpact(
      audit({
        test: comparison([1, 12, 0], [1, 12, 0], 1),
        recommended: false,
        reason: 'new_missed_defects',
      }),
    );
    expect(r).toMatchObject({ recommended: false, why: 'new_misses', contradiction: false });
  });

  it('판정이 바뀐 사진은 시험에서 새로 놓친 불량도 검증의 과검출보다 먼저 보인다', () => {
    const row = audit({});
    row.validation.changes = [{ photoId: 'first', before: 'OK', after: 'NG', defective: false }];
    row.test.changes = [{ photoId: 'second', before: 'REVIEW', after: 'OK', defective: true }];
    expect(impactPhotos(row)).toEqual([
      { ...row.test.changes[0], split: 'test', missed: true },
      { ...row.validation.changes[0], split: 'validation', missed: false },
    ]);
    expect(impactPhotos(audit({}))).toEqual([]);
  });

  it('재검으로 보낸 불량도 보정 후 처음으로 양품으로 분류했다면 먼저 알리고 추천하지 않는다', () => {
    const row = audit({});
    const review = { before: 'REVIEW', after: 'REVIEW', defective: true } as const;
    row.test.changes = [
      { ...review, photoId: 'returned', missedBefore: true, missedAfter: false },
      { ...review, photoId: 'lost', missedBefore: false, missedAfter: true },
      { ...review, photoId: 'released', missedBefore: true, missedAfter: true, after: 'OK' },
    ];
    row.test.changed = 3;
    expect(inconsistentNewMisses(row.test)).toBe(true);
    expect(inconsistentNewMisses({ ...row.test, newMisses: 2 })).toBe(false);
    expect(impactPhotos(row).map((item) => [item.photoId, item.missed])).toEqual([
      ['lost', true],
      ['released', true],
      ['returned', false],
    ]);
    expect(readImpact(row)).toEqual({ recommended: false, why: 'new_misses', contradiction: true });
  });

  it('학습형 보정은 서버가 추천하더라도 자동 판정에 쓰도록 안내하지 않는다', () => {
    expect(readImpact(audit({ recipe: { name: '복원', method: 'restoration' } }))).toEqual({
      recommended: false,
      why: 'learned',
      contradiction: true,
    });
  });

  it('서버의 사유를 이유로 옮긴다: 학습형, 이득 없음', () => {
    expect(
      readImpact(audit({ recommended: false, reason: 'learned_enhancement_requires_review' })).why,
    ).toBe('learned');
    expect(readImpact(audit({ recommended: false, reason: 'no_consistent_benefit' })).why).toBe(
      'no_benefit',
    );
    expect(readImpact(audit({ recommended: false, reason: '이상한_코드' })).why).toBe(
      'server_declined',
    );
  });
});
