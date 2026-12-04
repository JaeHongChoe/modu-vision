import { describe, expect, it } from 'vitest';
import type { WrongPhoto } from '../api/types';
import { groupWrong, wrongKind } from './wrong';

const w = (id: string, truth: string, ai: string, confidence = 50): WrongPhoto => ({
  id,
  photo: { id, file: `${id}.jpg`, url: '' },
  marks: [],
  truth: { label: truth },
  ai: { label: ai },
  confidence,
  reason: '',
  actions: [],
});

describe('오판정 묶기', () => {
  it('정상 이름표를 알면 불량을 양품으로 본 사진(놓친 불량)을 가장 먼저 둔다', () => {
    const groups = groupWrong(
      [w('a', 'ok', 'ng', 90), w('b', 'ng', 'ok', 40), w('c', 'ng', 'ok', 80)],
      'ok',
    );
    expect(groups.map((g) => g.kind)).toEqual(['missed', 'falseAlarm']);
    expect(groups[0]?.items.map((x) => x.id)).toEqual(['c', 'b']);
  });
  it('이름표는 대소문자와 앞뒤 공백을 구별하지 않는다', () => {
    expect(wrongKind(w('a', 'NG', ' OK '), 'ok')).toBe('missed');
  });
  it('정상 이름표가 없으면(종류 분류) 한 묶음으로 둔다', () => {
    expect(groupWrong([w('a', '나사', '너트')], null).map((g) => g.kind)).toEqual(['other']);
    expect(groupWrong([], 'ok')).toEqual([]);
  });
});
