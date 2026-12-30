import { describe, expect, it } from 'vitest';
import { answersFor, emptyDraft, type ReadingDraft } from '../../domain/reading';
import { fromServer, toServer } from './windowDraft';

describe('서버에 두는 영역 초안', () => {
  const draft: ReadingDraft = {
    ...emptyDraft(),
    referencePhotoId: 'p1',
    regions: [
      { id: 'r1', box: [10, 20, 110, 60], rule: { pattern: 'KA-######', expected: '' } },
      { id: 'r2', box: null, rule: { length: 0, allowed: '0123' } },
    ],
    calibration: [
      { photoId: 'p1', texts: ['KA-387600'] },
      { photoId: 'p2', texts: [] },
    ],
    detector: 'server',
  };

  it('입력 중인 빈 규칙 칸과 비어 있는 정답은 보내지 않는다 (서버가 받지 않는다)', () => {
    const body = toServer(draft);
    expect(body.regions![0]!.rule).toEqual({ pattern: 'KA-######' });
    expect(body.regions![1]!.rule).toEqual({ allowed: '0123' });
    expect(body.calibration).toEqual([{ photoId: 'p1', texts: ['KA-387600'] }]);
    expect(body.detector).toBe('server');
  });

  it('서버에서 받은 초안은 화면 모양으로 돌아오고 빠진 칸은 기본값이다', () => {
    const back = fromServer({ ...toServer(draft), recognizer: undefined, enhanced: undefined });
    expect(back.referencePhotoId).toBe('p1');
    expect(back.regions.map((r) => r.box)).toEqual([[10, 20, 110, 60], null]);
    expect(back.recognizer).toBe(emptyDraft().recognizer);
    expect(back.enhanced).toBe(emptyDraft().enhanced);
    expect(fromServer({})).toEqual(emptyDraft());
  });
});

it('예전 순서만 있는 정답은 다시 열어도 확인이 필요하고 영역을 따라간다', () => {
  const draft = fromServer({
    regions: [
      { id: 'first', box: [0, 0, 20, 10] },
      { id: 'last', box: [0, 20, 20, 30] },
    ],
    calibration: [{ photoId: 'p', texts: ['A', 'B', 'C'] }],
  });
  const moved = answersFor(draft, [...draft.regions].reverse());
  const back = fromServer(toServer({ ...draft, ...moved }));
  expect(back.checkAnswers).toBe(true);
  expect(back.answerRegionIds).toEqual(['last', 'first']);
  expect(back.calibration[0]?.texts).toEqual(['B', 'A', 'C']);
});
