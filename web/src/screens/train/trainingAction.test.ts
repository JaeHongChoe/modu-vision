import { expect, it } from 'vitest';
import { trainingAction, trainingPhotos } from './trainingAction';

it.each([
  [undefined, false, false, 'result', 0],
  [undefined, true, false, 'new', 0],
  [undefined, true, true, 'result', 0],
  [{ count: 0, added: 0 }, true, false, 'new', 0],
  [{ count: 1, added: 0 }, false, false, 'retrain', 0],
  [{ count: 5, added: 3 }, true, false, 'retrain', 3],
] as const)(
  '학습 자료 변화 %j, 더 최근 모델 %s, 이미 지정 %s',
  (changes, newer, designated, primary, added) => {
    expect(trainingAction(changes, newer, designated)).toEqual({ primary, added });
  },
);

it('이전 학습 장수는 당시 학습·검증·시험을 합하고 기록이 없으면 추정하지 않는다', () => {
  expect(trainingPhotos({ train: 29, val: 5, test: 6 })).toBe(40);
  expect(trainingPhotos(null)).toBeNull();
});
