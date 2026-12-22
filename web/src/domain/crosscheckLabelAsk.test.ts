import { expect, it } from 'vitest';
import { wrongFromMistake } from '../api/http/mapping';
import { groupWrong } from './wrong';

it('양품 이름을 바꾼 뒤에도 학습 당시 양품으로 본 불량은 같은 묶음에 남는다', () => {
  const row = wrongFromMistake(
    {
      name: 'a.png',
      photo: { id: 'a', name: 'a.png', thumbnailUrl: '', label: '흠집', split: 'test' },
      truth: '흠집',
      prediction: 'OK',
      confidence: 0.99,
      summary: '정답 흠집, 예측 OK',
    },
    undefined,
    undefined,
    { label: '흠집', revision: 1, predictionAvailable: false },
  );
  expect(groupWrong([row], '양품')[0]?.kind).toBe('missed');
});
