import { expect, it } from 'vitest';
import { assistant as M } from '../messages';
import { assistantLocal as L } from '../messages.assistantLocal';
import { cancelledAdvice, stopAdvice } from './stopAdvice';
import { call, failed, ok } from './testEvents';
import { emptyTimeline, foldEvents, openApproval, runningTrainingJob } from './timeline';
import type { ServerEvent } from './types';

const approval = (tool: string, watch?: boolean): ServerEvent => ({
  type: 'approval',
  tool,
  requestId: 'request',
  text: '이 작업을 진행하시겠습니까?',
  target: { project_id: 'p', inspection: { watch } },
});
const fold = (...events: ServerEvent[]) => foldEvents(emptyTimeline(), events);
function note(...events: ServerEvent[]) {
  const timeline = fold(...events);
  return stopAdvice(timeline, openApproval(timeline), runningTrainingJob(timeline));
}
const advice = L.stopAdvice;

it('승인 대상에 따라 실시간 검사·묶음 검사·프로젝트 삭제를 구분한다', () => {
  expect(note(approval('delete_project'))).toBe(L.removal.stop);
  expect(note(approval('start_watch'))).toBe(advice.watch);
  expect(note(approval('watch_control'))).toBe(advice.watch);
  expect(note(approval('cancel_inspection', true))).toBe(advice.watch);
  expect(note(approval('cancel_inspection', false))).toBe(advice.inspection);
  expect(note(approval('cancel_inspection'))).toBe(advice.inspection);
  expect(note(approval('inspect_folder'))).toBe(advice.inspection);
  expect(note(approval('inspect_uploaded'))).toBe(advice.inspection);
  expect(note(approval('start_training'))).toBe(M.stopNote);
});

it('실시간 검사 시작 뒤 질문에서 도우미만 멈춘 경우 감시 중지 방법을 남긴다', () => {
  const started = [call('start_watch'), ok('start_watch', { id: 'i' })];
  const question: ServerEvent = { type: 'question', text: '계속하시겠습니까?', requestId: 'q' };
  expect(note(...started, question)).toBe(advice.watch);
  expect(cancelledAdvice(fold(...started, question))).toBe(advice.watch);
  expect(note(...started, approval('delete_project'))).toBe(L.removal.stop);
  expect(cancelledAdvice(fold(...started, approval('delete_project')))).toBeUndefined();
  expect(note(call('start_watch'), failed('start_watch', 409))).toBe(M.stopNote);
  for (const state of ['aborted', 'failed', 'completed']) {
    const ended = [...started, call('inspection_status'), ok('inspection_status', { state })];
    expect(note(...ended)).toBe(M.stopNote);
    expect(cancelledAdvice(fold(...ended))).toBeUndefined();
  }
});

it('진행 중인 학습 단계에만 학습 중지를 안내한다', () => {
  const start = [call('start_training'), ok('start_training', { id: 'j', state: 'queued' })];
  const live = [...start, call('get_job'), ok('get_job', { id: 'j', state: 'running' })];
  expect(note()).toBe(M.stopNote);
  expect(note(...start)).toBe(M.stopNote);
  expect(note(...live)).toBe(advice.training);
  expect(note(...live, call('get_job'), ok('get_job', { id: 'j', state: 'done' }))).toBe(
    M.stopNote,
  );
  expect(note(...live, call('get_project'))).toBe(M.stopNote);
  expect(note(...live, approval('inspect_folder'))).toBe(advice.inspection);
  expect(
    note(
      call('import_photos'),
      ok('import_photos', { id: 'j', state: 'queued' }),
      call('get_job'),
      ok('get_job', { id: 'j', state: 'running' }),
    ),
  ).toBe(M.stopNote);
});
