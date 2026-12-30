import { expect, it } from 'vitest';
import type { HomeState } from '../api';
import { server } from '../messages';
import { opensTrial } from './resumeStep';

const row = {
  id: 'p',
  task: 'goodbad' as const,
  resumeAt: 'result' as const,
  badge: { tone: 'plain' as const, text: '' },
};
type Entry = HomeState['next'] extends Map<string, infer V> ? V : never;
const next = (action: Entry['action'], trial = true): HomeState['next'] =>
  new Map([['p', { action, latestRunId: 'run', trial }]]);

it('비운영 검사를 여는 다음 할 일에만 비운영 검사 표시를 붙인다', () => {
  expect(opensTrial(row, next('open_inspection'))).toBe(true);
  expect(opensTrial(row, next('review_inspection'))).toBe(true);
  expect(opensTrial(row, next('review_inspection', false))).toBe(false);
  // 마지막 검사가 비운영이어도 다음 할 일이 검사를 열지 않으면 그 검사의 표시가 아니다.
  expect(opensTrial(row, next('retrain_model'))).toBe(false);
  expect(
    opensTrial(
      { ...row, badge: { tone: 'plain', text: server.status.trainingBadge } },
      next('open_inspection'),
    ),
  ).toBe(false);
  expect(opensTrial(row, new Map())).toBe(false);
});

it('운영 모델을 지정한 프로젝트에는 붙이지 않는다', () => {
  expect(opensTrial({ ...row, activeModelId: 'm' }, next('review_inspection'))).toBe(false);
  expect(opensTrial({ ...row, activeModelId: null }, next('review_inspection'))).toBe(true);
});
