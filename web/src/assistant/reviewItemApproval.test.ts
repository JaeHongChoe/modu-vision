import { expect, it } from 'vitest';
import { approvalPreview } from './approvalPreview';
import type { ApprovalItem } from './timeline';

const at = '2026-12-29T01:00:00.123456+00:00';
const mine = { who: 'admin', at, mine: true };
const asked = {
  kind: 'expert',
  listed: true,
  photoName: 'a.png',
  photoId: 'p_1',
  holder: mine,
  question: { text: '긁힘입니까?', askedBy: 'member', askedAt: at },
};
const card = (action: string, reviewItem: unknown, project = 'demo') =>
  approvalPreview(
    {
      kind: 'approval',
      tool: 'review_action',
      target: { project_id: project, item: 'expert/p_1/0a1b2c', action, reviewItem },
      decision: null,
    } as unknown as ApprovalItem,
    'demo',
    (name) => (name === 'member' ? '김검사' : name),
  );

it('질문을 끝내는 카드는 사진과 물은 사람, 시각, 질문 전체와 답이 없다는 사실을 보인다', () => {
  const { lines, verification, warning } = card('resolve', asked);
  const text = lines!.join('\n');
  expect(warning).toBeUndefined();
  expect(text).toContain('사진 · a.png');
  expect(text).toMatch(/김검사님이 2026.*에 물었습니다\./);
  expect(text).toContain('질문: 긁힘입니까?');
  expect(text).toContain('답은 보내지 않습니다.');
  expect(text).not.toMatch(/expert\/|p_1|0a1b2c|resolve/);
  expect(verification!.url).toBe('/api/v2/projects/demo/photos/p_1/preview');
});

it('질문을 끝내는 카드에 빠진 내용이 있으면 승인할 수 없다', () => {
  for (const part of [
    { question: undefined },
    { question: { ...asked.question, text: ' ' } },
    { question: { ...asked.question, askedBy: null } },
    { question: { ...asked.question, askedAt: '언젠가' } },
    { photoId: undefined },
    { photoId: '../other' },
    { holder: null },
    { holder: { ...mine, mine: false } },
    { kind: 'inspection' },
    { kind: 'toString' },
  ])
    expect(card('resolve', { ...asked, ...part }).warning).toBeTruthy();
  for (const value of [undefined, null, 'x', []]) expect(card('claim', value).warning).toBeTruthy();
});

it('맡기와 해제는 사진, 목록, 검사와 지금 맡은 사람을 말한다', () => {
  const row = { kind: 'inspection', listed: true, photoName: 'a.png', inspection: '오전 검사' };
  const other = { who: 'member', at, mine: false };
  expect(card('claim', { ...row, holder: null }).lines).toEqual([
    '사진 · a.png',
    '목록 · 재검',
    '검사 · 오전 검사',
    '지금 맡은 사람 · 없음',
    expect.stringContaining('본인이 이 항목을 맡습니다'),
  ]);
  expect(card('claim', { ...row, holder: other }).warning).toBeTruthy();
  expect(card('release', { ...row, holder: other }).lines!.join()).toContain(
    '김검사님의 맡기를 해제',
  );
  expect(card('release', { ...row, holder: null }).warning).toBeTruthy();
  expect(card('takeover', { ...row, holder: other }).lines!.join()).toContain(
    '김검사님에서 본인으로',
  );
  expect(card('takeover', { ...row, holder: mine }).warning).toBeTruthy();
});

it('이름이 없으면 번호 대신 이름이 없다고 말한다', () => {
  const bare = {
    kind: 'inspection',
    listed: true,
    photoName: null,
    inspection: null,
    holder: null,
  };
  expect(card('claim', bare).lines!.slice(0, 3)).toEqual([
    '사진 · 이름을 확인할 수 없는 사진',
    '목록 · 재검',
    '검사 · 이름을 확인할 수 없는 검사',
  ]);
  expect(card('release', { kind: 'photo', listed: false, holder: mine }).lines!.join()).toContain(
    '목록에 없는 항목',
  );
});
