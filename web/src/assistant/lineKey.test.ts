import { QueryClient } from '@tanstack/react-query';
import { expect, it } from 'vitest';
import { approvalPreview } from './approvalPreview';
import { announcements } from './announce';
import { describeApproval, describeStep } from './describe';
import { emptyTimeline, foldEvents, type ApprovalItem } from './timeline';
import { call, failed, ok } from './testEvents';
import { applyKeyReceipts, invalidationsFor } from './sync';
import type { ServerEvent } from './types';

const project = 'line';
const tool = 'revoke_inference_key';
const id = 'e'.repeat(32);
const info = { name: '카메라', revoked: false, monitor: true };
const item: ApprovalItem = {
  kind: 'approval',
  id: 'ask',
  requestId: 'one',
  text: '키를 회수하시겠습니까?',
  tool,
  target: { project_id: project, projectName: '입고 검사', kid: id, lineKey: info },
  photoCount: 0,
  modelCount: 0,
  decision: null,
  recoverable: false,
};

it('라인 키의 회수 영향, 장비 이름, 키 전체 번호와 감시 여부를 승인 전에 안내한다', () => {
  const preview = approvalPreview(item, project);
  const timeline = { ...emptyTimeline(), items: [item] };
  expect(describeApproval(item, timeline)).toEqual(preview.lines);
  const spoken = announcements({}, timeline, project).messages.join(' ');
  expect(spoken).toContain('입고 검사');
  for (const word of ['카메라', id, '도착 감시 중', '재검', '되돌릴 수 없습니다']) {
    expect(preview.lines?.join(' ')).toContain(word);
    expect(spoken).toContain(word);
  }
  const legacy = {
    ...item,
    target: { ...item.target, lineKey: { ...info, name: null, monitor: false } },
  };
  expect(approvalPreview(legacy, project).lines?.join(' ')).toContain('이름 없음');
  expect(approvalPreview(legacy, project).lines).toContain('도착 감시 꺼짐');
});

it('번호나 이름, 감시 여부를 대조하지 못하거나 이미 회수한 키는 승인할 수 없다', () => {
  expect(approvalPreview(item, 'other').warning).toBeTruthy();
  expect(approvalPreview({ ...item, recoverable: true }, project).warning).toBeTruthy();
  for (const change of [
    { kid: id.slice(0, 8) },
    { kid: 12 },
    { projectName: '' },
    { lineKey: undefined },
    { lineKey: [] },
    { lineKey: { ...info, name: ' ' } },
    { lineKey: { ...info, name: '\u3164' } },
    { lineKey: { ...info, name: '1\u202e2' } },
    { lineKey: { ...info, revoked: true } },
    { lineKey: { name: '장비', revoked: false } },
    { lineKey: { ...info, monitor: 'yes' } },
    { lineKey: { ...info, revoked: 0 } },
  ]) {
    const incomplete = { ...item, target: { ...item.target, ...change } } as ApprovalItem;
    expect(approvalPreview(incomplete, project).warning).toBeTruthy();
    expect(
      announcements({}, { ...emptyTimeline(), items: [incomplete] }, project).messages,
    ).toEqual([]);
  }
});

it('승인할 때 확인한 프로젝트에서 회수한 번호만 즉시 바꾸고 현재 목록과 운영 현황을 다시 읽는다', () => {
  const cache = new QueryClient();
  const key = ['inferenceKeys', project];
  const other = ['inferenceKeys', 'other'];
  const initial = [
    { id, revoked: false },
    { id: 'a'.repeat(32), revoked: false },
  ];
  cache.setQueryData(key, initial);
  cache.setQueryData(other, initial);
  const receipt = ok(tool, { id, revoked: true });
  const conflict: ServerEvent = {
    type: 'error',
    tool,
    text: '바뀌었습니다.',
    reason: 'assistant_key_changed',
    status: 412,
  };
  for (const event of [receipt, conflict, failed(tool, 507)]) {
    expect(invalidationsFor([event], project)).toContainEqual(key);
    expect(invalidationsFor([event], project)).toContainEqual(['operations-status', project]);
    expect(invalidationsFor([event], null)).not.toContainEqual(key);
  }
  applyKeyReceipts(
    cache,
    [
      conflict,
      failed(tool, 507),
      ok(tool, { id }),
      ok(tool, { id, revoked: 1 }),
      ok('get_project', { id, revoked: true }),
    ],
    project,
  );
  expect(cache.getQueryData(key)).toEqual(initial);
  applyKeyReceipts(cache, [receipt], project);
  expect(cache.getQueryData(key)).toEqual([{ id, revoked: true }, initial[1]]);
  expect(cache.getQueryData(other)).toEqual(initial);
  cache.clear();
  const timeline = foldEvents(emptyTimeline(), [call(tool), receipt]);
  const step = timeline.items.at(-1);
  if (step?.kind !== 'step') throw Error('회수 결과 없음');
  expect(describeStep(step, timeline).lines.join(' ')).toContain(id);
  expect(announcements({}, timeline, project).messages.join(' ')).toContain(id);
  expect(describeStep({ ...step, result: {} }, timeline).warningLines).toEqual([0]);
});
