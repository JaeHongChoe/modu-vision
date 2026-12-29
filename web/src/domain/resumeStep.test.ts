import { describe, expect, it } from 'vitest';
import type { HomeState } from '../api';
import { simulatedAccess } from '../api/fake/access';
import { server } from '../messages';
import { trainingState as TS } from '../messages.trainingState';
import { canTrain, nextStep, orderTrainingAlerts, resumeStep, splitByAge } from './resumeStep';

it('최근 실패 한 건을 먼저 보이고 접은 학습만 실패와 중지로 나누어 셉니다', () => {
  const job = (state: 'failed' | 'stopped', day: number | null) => ({
    lastTraining: {
      id: 'job',
      state,
      kind: 'quick' as const,
      createdBy: null,
      createdAt: null,
      durationSeconds: null,
      finishedAt: day ? `2025-01-0${day}T01:30:00Z` : null,
    },
  });
  const old = job('failed', 1);
  const latest = job('failed', 3);
  const stopped = job('stopped', 5);
  const noTime = job('failed', null);
  const original = [noTime, stopped, old, latest];
  const ordered = orderTrainingAlerts(original);
  expect(ordered.ordered).toEqual([latest, old, noTime, stopped]);
  expect(ordered.rest).toEqual([old, noTime, stopped]);
  expect(original[0]).toBe(noTime);
  expect(TS.home.more(ordered.failed, ordered.stopped)).toBe(
    '학습 실패 2건 · 학습 중지 1건 더 보기',
  );
  expect(TS.home.more(0, 2)).toBe('학습 중지 2건 더 보기');
  expect(TS.home.more(3, 0)).toBe('학습 실패 3건 더 보기');
  expect(TS.home.stoppedRow('')).toBe('학습 중지');
  expect(TS.home.failedRow('')).toBe('학습 실패');
});

it('하루가 지난 학습 실패만 아래로 보내고 시각을 모르는 실패는 위에 남긴다', () => {
  const at = (finishedAt: string | null) => ({
    lastTraining: { state: 'failed', createdAt: null, finishedAt } as never,
  });
  const old = at('2026-01-01T00:00:00Z');
  const fresh = at('2026-01-02T00:00:01Z');
  const unknown = at(null);
  const now = Date.parse('2026-01-03T00:00:00Z');
  expect(splitByAge([old, unknown, fresh], now)).toEqual({ fresh: [unknown, fresh], old: [old] });
});

const row = {
  task: 'goodbad' as const,
  id: 'p',
  resumeAt: 'train' as const,
  badge: { tone: 'plain' as const, text: '' },
};
type Entry = HomeState['next'] extends Map<string, infer V> ? V : never;
const next = (action: Entry['action']): HomeState['next'] =>
  new Map([['p', { action, latestRunId: action === 'review_inspection' ? '1' : null }]]);

describe('이어하기는 실제 할 수 있는 일로 보낸다', () => {
  it('확인 목록이 이미 권한 프로젝트에는 다른 검사를 또 권하지 않는다', () => {
    expect(resumeStep(row, next('review_inspection'), false).path).toBe('/p/p/operate/inspect/1');
    expect(resumeStep(row, next('review_inspection'), true)).toEqual({
      text: '프로젝트 열기',
      path: '/p/p/operate',
    });
    expect(resumeStep(row, next('train_model'), true).path).toBe('/p/p/train');
  });
  for (const role of ['inspector', 'labeller', 'viewer']) {
    it(role + '에게 학습과 검사 시작을 권하지 않는다', () => {
      const p = { ...row, access: simulatedAccess(role) };
      expect(canTrain(p)).toBe(false);
      for (const t of ['', server.status.trainingBadge]) {
        const item = { ...p, badge: { ...p.badge, text: t } };
        for (const n of [new Map(), next('train_model')])
          expect(nextStep(item, n)).toEqual({
            text: '다음: 사진과 이름표 보기',
            path: '/p/p/data',
          });
      }
      for (const action of ['start_inspection', 'retrain_model'] as const)
        expect(nextStep(p, next(action))).toEqual({ text: '다음: 결과 확인', path: '/p/p/result' });
      for (const action of ['label_photos', 'add_photos'] as const)
        expect(nextStep(p, next(action)).text.includes('보기')).toBe(role !== 'labeller');
      expect(nextStep(p, next('review_inspection'))).toEqual({
        text: role === 'inspector' ? '다음: 확인 대기 사진 확인' : '다음: 최근 검사 결과 보기',
        path: '/p/p/operate/inspect/1',
      });
    });
  }
  it('양품 지정이 끝나면 지정할 수 있는 역할에만 답하는 곳을 안내한다', () => {
    const p = { ...row, normalLabelRequired: true };
    for (const role of [undefined, 'manager', 'admin', 'team', 'labeller', 'inspector', 'viewer']) {
      const item = { ...p, access: role ? simulatedAccess(role) : undefined };
      expect(nextStep(item, next('start_inspection'))).toEqual(
        !role || role === 'manager' || role === 'admin'
          ? { text: '다음: 양품 이름표 확인', path: '/p/p/data#normal-label' }
          : { text: '다음: 결과 확인', path: '/p/p/result' },
      );
      expect(nextStep(item, next('review_inspection')).path).toBe('/p/p/operate/inspect/1');
    }
  });
  it('사진 복원에는 지원하지 않는 운영 검사 대신 복원 결과를 안내한다', () => {
    expect(nextStep({ ...row, task: 'enhancement' }, next('start_inspection'))).toEqual({
      text: '다음: 결과 확인',
      path: '/p/p/result',
    });
    expect(nextStep(row, next('start_inspection')).text).toBe('다음: 결과 확인 후 검사 시작');
  });
  it('학습하는 역할과 단일 설치에서는 서버가 안내한 다음 행동을 유지한다', () => {
    for (const role of [undefined, 'manager', 'admin', 'team']) {
      const p = { ...row, access: role ? simulatedAccess(role) : undefined };
      expect(canTrain(p)).toBe(true);
      expect(nextStep(p, next('train_model')).path).toBe('/p/p/train');
      expect(nextStep(p, next('retrain_model')).text).toBe('다음: 결과 확인 후 다시 학습');
      expect(
        nextStep({ ...p, badge: { ...p.badge, text: server.status.trainingBadge } }, new Map())
          .text,
      ).toBe('다음: 학습 진행 확인');
    }
  });
});

it('마친 검사 뒤에는 새 검사, 다시 학습, 새 모델 확인 중 한 곳을 연다', () => {
  const project = { ...row, activeModelId: 'a', latestModelId: 'b' };
  const finished = (action: Entry['action']): HomeState['next'] =>
    new Map([['p', { action, latestRunId: '1' }]]);
  expect(nextStep(project, finished('start_inspection')).path).toBe('/p/p/operate/inspect');
  expect(nextStep(project, finished('retrain_model')).path).toBe('/p/p/train');
  expect(nextStep(project, finished('review_model')).path).toBe('/p/p/operate/model?compare=a,b');
  expect(nextStep(row, finished('review_model')).path).toBe('/p/p/result');
});
