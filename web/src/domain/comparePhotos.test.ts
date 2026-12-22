import { describe, expect, it } from 'vitest';
import type { ComparedCall, ComparedPhoto } from '../api/training';
import { comparedCalls, comparedPhotos } from '../api/fake/comparePhotos';
import {
  callEvidence,
  callLabel,
  callOutcome,
  callProblem,
  comparisonEvidence,
  pairMarks,
  pairRows,
  patchRule,
} from './comparePhotos';

const photo = (id: string, defective: boolean | null): ComparedPhoto => ({
  id,
  name: `${id}.jpg`,
  defective,
  truth: [],
  width: 200,
  height: 100,
});
const call = (
  photoId: string,
  modelVerdict: ComparedCall['modelVerdict'],
  extra = {},
): ComparedCall => ({
  photoId,
  verdict: modelVerdict === 'OK' ? 'REVIEW' : modelVerdict,
  modelVerdict,
  score: 0.734,
  ...extra,
});

describe('사진별 두 모델 비교', () => {
  it('확인한 전체 검증·시험 사진에 양품 또는 불량이 없으면 순위를 매기지 않는다', () => {
    const good = photo('a', false);
    const bad = photo('b', true);
    expect(comparisonEvidence([good], 1, true, true)).toEqual({
      noGood: false,
      noDefects: true,
      ranked: false,
    });
    expect(comparisonEvidence([bad], 1, true, true)).toEqual({
      noGood: true,
      noDefects: false,
      ranked: false,
    });
    expect(comparisonEvidence([bad, good], 2, true, true).ranked).toBe(true);
    expect(comparisonEvidence([bad], 1, false, true).ranked).toBe(true);
    expect(comparisonEvidence([bad], 2, true, true).noGood).toBe(false);
    expect(comparisonEvidence([good], 1, true, false)).toEqual({
      noGood: false,
      noDefects: false,
      ranked: false,
    });
    expect(comparisonEvidence([], 0, true, true)).toEqual({
      noGood: false,
      noDefects: false,
      ranked: false,
    });
  });

  it('판정이 다른 사진을 앞에 두고, 자동 합격 보류 전 판정으로 가른다', () => {
    const photos = [photo('a', true), photo('b', true), photo('c', false)];
    const rows = pairRows(
      photos,
      [call('a', 'NG'), call('b', 'OK'), call('c', 'OK')],
      [call('a', 'NG'), call('b', 'NG'), call('c', 'OK')],
    );
    expect(rows.map((r) => [r.photo.id, r.differs])).toEqual([
      ['b', true],
      ['a', false],
      ['c', false],
    ]);
  });

  it('한 모델에 판정이 없는 사진도 다른 판정으로 본다', () => {
    const rows = pairRows([photo('a', true)], [call('a', 'NG')], []);
    expect(rows[0]).toMatchObject({ differs: true, b: null });
  });

  it('불량 사진을 합격으로 본 판정은 놓친 불량, 양품을 불합격으로 본 판정은 과검출이다', () => {
    expect(callOutcome(photo('a', true), call('a', 'OK'))).toBe('miss');
    expect(callOutcome(photo('a', true), call('a', 'REVIEW'))).toBeNull();
    expect(callOutcome(photo('c', false), call('c', 'NG'))).toBe('over');
    expect(callOutcome(photo('d', null), call('d', 'OK'))).toBeNull();
  });

  it('판정이 없는 종류 분류는 예측한 이름표를 비교한다', () => {
    const answer = { ...photo('x', null), truth: ['판형'] };
    const a = call('x', null, { prediction: '판형' });
    const b = call('x', null, { prediction: '원판형' });
    expect(pairRows([answer], [a], [b])[0]?.differs).toBe(true);
    expect(pairRows([answer], [a], [a])[0]?.differs).toBe(false);
    expect(callLabel(a)).toBe('판형');
    expect(callProblem(answer, b, true)).toBe('오분류');
    expect(callProblem(answer, a, true)).toBeNull();
    expect(callProblem({ ...answer, truth: [] }, b, true)).toBeNull();
    expect(callEvidence(b, false)).toBe('분류 확신도 73.4%');
    expect(callEvidence({ ...a, score: null }, false)).toBe('');
  });

  it('이전 기록에서 서버가 놓친 불량으로 집계한 사진은 재검이어도 집계를 그대로 표시한다', () => {
    const held = call('a', 'REVIEW', { prediction: '양품', missed: true });
    expect(callOutcome(photo('a', true), held)).toBe('miss');
    expect(callLabel(held)).toBe('재검');
    expect(callProblem(photo('a', true), held, false)).toBe('놓친 불량');
    expect(callEvidence(held, false)).toBe('판단 양품 · 분류 확신도 73.4%');
  });

  it('두 모델이 모두 재검한 사진에서 불량 오분류와 판정 기준상 합격을 각각 표시한다', () => {
    const a = call('a', 'REVIEW', { prediction: '양품', misclassifiedDefect: true, missed: false });
    const b = call('a', 'OK', { prediction: '양품', misclassifiedDefect: true, missed: true });
    const answer = photo('a', true);
    expect(callOutcome(answer, a)).toBeNull();
    expect(callProblem(answer, a, false)).toBe('불량을 양품으로 오분류');
    expect(callProblem(answer, b, false)).toBe(
      '불량을 양품으로 오분류 · 저장한 판정 기준에서 놓친 불량',
    );
    expect(callProblem(answer, { ...a, misclassifiedDefect: false }, false)).toBeNull();
  });

  it('박스 없음과 보류, 영역 확률, 이상 점수와 기록 없음을 구별한다', () => {
    const empty = call('p', 'OK', { score: 0, boxes: [] });
    expect(callLabel(empty)).toBe('합격 후보 → 재검');
    expect(callEvidence(empty, false)).toBe('박스 없음');
    expect(callEvidence({ ...empty, regions: 0 }, false)).toBe('영역 없음');
    expect(callEvidence({ ...empty, regions: 0 }, true)).toBe('영역 없음 · 이상 점수 기록 없음');
    expect(callEvidence({ ...empty, regions: 0, anomalyScore: 1.3379 }, true)).toBe(
      '영역 없음 · 이상 점수 1.3379',
    );
    expect(callEvidence(call('p', 'NG', { regions: 3, score: 0.99999 }), false)).toBe(
      '영역 3개 · 최고 영역 확률 99.99% 초과',
    );
    expect(callEvidence(call('p', 'NG', { boxes: [{}] }), false)).toBe(
      '박스 1개 · 최고 박스 확신도 73.4%',
    );
  });

  it('원본 패치의 판정은 후보 안의 최고 점수가 아닌 사진 점수로 설명한다', () => {
    const box = { x: 20, y: 10, w: 40, h: 20, confidence: 0.7509 };
    const held = call('p', 'OK', {
      patchScore: 0.54999,
      patchThreshold: 0.55,
      score: 0.7509,
      boxes: [box],
    });
    expect(callLabel(held)).toBe('합격 후보 → 재검');
    expect(callEvidence(held, false)).toBe('사진 점수 0.54999 · 위치 후보 1개');
    expect(callEvidence({ ...held, boxes: [], regions: 0 }, false)).toBe(
      '사진 점수 0.54999 · 위치 후보 없음',
    );
    expect(callEvidence({ ...held, regions: 28 }, false)).toBe(
      '사진 점수 0.54999 · 위치 후보 28개',
    );
    expect(callEvidence({ ...held, boxes: Array(20).fill(box) }, false)).toContain(
      '표시한 위치 후보 20개',
    );
    expect(patchRule('모델 B', [held])).toBe('모델 B는 사진 점수가 0.550 이상이면 불합격입니다.');
    expect(patchRule('모델 A', [call('p', 'NG')])).toBe('');
    expect(pairMarks(photo('a', true), null, held)[0]?.label).toBe('B 0.751');
  });

  it('두 모델의 박스를 사진 크기에 맞춘 퍼센트로 그린다: A는 실선, B는 점선', () => {
    const box = { x: 20, y: 10, w: 40, h: 20, confidence: 0.9 };
    const marks = pairMarks(
      photo('a', true),
      call('a', 'NG', { boxes: [box] }),
      call('a', 'NG', { boxes: [box] }),
    );
    expect(marks).toEqual([
      { shape: 'rect', x: 10, y: 10, w: 20, h: 20, tone: 'bad', label: 'A 90%' },
      { shape: 'rect', x: 10, y: 10, w: 20, h: 20, tone: 'warn', dashed: true, label: 'B 90%' },
    ]);
    expect(
      pairMarks({ ...photo('a', true), width: null }, call('a', 'NG', { boxes: [box] }), null),
    ).toEqual([]);
  });

  it('가짜 서버의 사진별 판정은 표의 놓친 불량·과검출 수와 같다', () => {
    const photos = comparedPhotos(66);
    const row = {
      modelId: 'm',
      missed: 2,
      falseRejects: 3,
      review: 5,
      wrong: null,
      msPerPhoto: null,
      sizeBytes: 1,
    };
    const calls = comparedCalls(photos, row, 1);
    const outcomes = photos.map((p, i) => callOutcome(p, calls[i] ?? null));
    expect(outcomes.filter((o) => o === 'miss')).toHaveLength(2);
    expect(outcomes.filter((o) => o === 'over')).toHaveLength(3);
    expect(calls.filter((c) => c.modelVerdict === 'REVIEW')).toHaveLength(5);
  });
});
