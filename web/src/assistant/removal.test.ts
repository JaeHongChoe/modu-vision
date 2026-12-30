import { expect, it } from 'vitest';
import { removedName, savedRemoval } from './removal';
import { emptyTimeline, foldEvents } from './timeline';
import { call, ok, failed } from './testEvents';
import type { ServerEvent } from './types';

const target = '검사';
const requestId = 'request';
const approval: ServerEvent = {
  type: 'approval',
  tool: 'delete_project',
  target: { project_id: target },
  requestId,
  text: '삭제',
};
const decision: ServerEvent = { type: 'decision', approved: true, requestId, text: '승인' };
const result = { deleted: target, complete: true, recoverable: false };

function read(...entries: ServerEvent[]) {
  return savedRemoval(foldEvents(emptyTimeline(), entries), target, requestId);
}

it('같은 승인과 같은 프로젝트의 서버 결과로만 삭제 여부를 확인한다', () => {
  const earlier = [
    approval,
    decision,
    call('get_project'),
    ok('get_project', { id: target }),
    call('delete_project'),
  ];
  expect(read(...earlier, ok('delete_project', result))).toBe(true);
  expect(read(...earlier, ok('delete_project', { ...result, complete: false }))).toBe(false);
  for (const response of [
    {},
    { ...result, complete: 0 },
    { ...result, recoverable: true },
    { ...result, deleted: '다른 곳' },
  ])
    expect(read(...earlier, ok('delete_project', response))).toBeNull();
  expect(read(...earlier, failed('delete_project', 412))).toBeNull();
  expect(read(...earlier, { type: 'final', text: '프로젝트를 삭제했습니다.' })).toBeNull();
  for (const first of [
    [approval],
    [approval, { ...decision, approved: false }],
    [
      { ...approval, requestId: 'other' },
      { ...decision, requestId: 'other' },
    ],
    [{ ...approval, target: { project_id: '다른 곳' } }, decision],
  ]) {
    expect(read(...first, call('delete_project'), ok('delete_project', result))).toBeNull();
  }
});

it('삭제한 뒤에는 마지막 승인 카드에 있던 프로젝트 이름을 쓰고 번호로 대신하지 않는다', () => {
  const card = (projectName?: string, id = requestId): ServerEvent => ({
    ...approval,
    requestId: id,
    target: { project_id: target, ...(projectName === undefined ? {} : { projectName }) },
  });
  const name = (...entries: ServerEvent[]) =>
    removedName(foldEvents(emptyTimeline(), entries).items);
  expect(name(card('표면 점검'))).toBe('표면 점검');
  expect(name(card('이전 이름'), card('바뀐 이름', 'second'))).toBe('바뀐 이름');
  for (const missing of [name(), name(card()), name(card(' '))]) expect(missing).toBeNull();
});
