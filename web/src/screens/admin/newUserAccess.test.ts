import { createHash } from 'node:crypto';
import { expect, it } from 'vitest';
import type { ProjectSummary } from '../../api';
import {
  changes,
  projectDigest,
  projectReview,
  projectRoleList,
  roleCounts,
  roleLimit,
  roleRequest,
  reviewedRoles,
} from './newUserAccess';

const shared = {
  name: '자재 확인 "검사"',
  task: 'goodbad',
  access: { role: 'admin', actions: ['manage'], newUserMode: 'team', teamDefaultRole: 'inspector' },
  id: 'ba20',
} satisfies Pick<ProjectSummary, 'id' | 'name' | 'task' | 'access'>;
const closed = {
  ...shared,
  id: 'aa10',
  access: { ...shared.access, newUserMode: 'assigned' as const },
};

it('표의 순서를 유지하고 번호를 기준으로 모든 접근 설정을 대조한다', async () => {
  const first = projectReview([shared, closed])!;
  expect(first.rows.map((r) => r.id)).toEqual([shared.id, closed.id]);
  expect(first.rows.every((r) => r.duplicate)).toBe(true);
  const encoded = JSON.stringify([
    [closed.id, closed.name, 'assigned', 'inspector'],
    [shared.id, shared.name, 'team', 'inspector'],
  ]);
  expect(first.content).toBe(encoded);
  expect(projectReview([closed, shared])?.content).toBe(first.content);
  expect(await projectDigest(first.content)).toBe(
    createHash('sha256').update(encoded).digest('hex'),
  );
  expect(projectReview([])?.content).toBe('[]');
});

it('용량 안에서는 기존 방식으로 보내고, 한도를 넘으면 검토 순서를 기준으로 500개를 모두 보낸다', async () => {
  const projects = Array.from({ length: 501 }, (_, i) => ({
    ...shared,
    id: i.toString(16).padStart(8, '0'),
  }));
  const first = projectReview([...projects].reverse())!;
  const small = {
    username: 'member',
    password: '예'.repeat(12),
    projectReview: await projectDigest(first.content),
  };
  expect(roleRequest(first, {}, small)).toEqual(small);
  const one = { [projects[0]!.id]: 'viewer' as const };
  expect(roleRequest(first, one, small)).toEqual({ ...small, projectRoles: one });
  const options = ['viewer', 'manager', 'labeller', 'inspector'] as const;
  const chosen = Object.fromEntries(projects.slice(1).map(({ id }, i) => [id, options[i % 4]!]));
  const large = { ...small, password: '🌐'.repeat(1024), display_name: '공'.repeat(80) };
  const size = (body: unknown) => new TextEncoder().encode(JSON.stringify(body)).length;
  expect(size({ ...large, projectRoles: chosen })).toBeGreaterThan(8192);
  const body = roleRequest(first, chosen, large);
  expect(size(body)).toBeLessThanOrEqual(8192);
  expect(body).toEqual({
    ...large,
    projectRoleIndices: Object.fromEntries(
      options.map((role, i) => [role, Array.from({ length: 125 }, (_, j) => 1 + i + 4 * j)]),
    ),
  });
  expect(roleRequest(projectReview(projects)!, chosen, large)).toEqual(body);
  expect(roleLimit(500)).toBe('');
  expect(roleLimit(501)).toContain('500개');
  expect(() => roleRequest(first, { ...chosen, ...one }, large)).toThrow();
  expect(() => roleRequest(first, { ...chosen, gone: 'viewer' }, large)).toThrow();
  expect(() => roleRequest(first, { gone: 'viewer' }, small)).toThrow();
});

it('문자가 같아도 전송할 바이트 수에 따라 확인한 역할을 빠짐없이 묶어 보낸다', async () => {
  const projects = Array.from({ length: 200 }, (_, i) => ({
    ...closed,
    id: i.toString(16).padStart(8, '0'),
  }));
  const review = projectReview(projects)!;
  const body = {
    username: 'member',
    password: 'a'.repeat(1024),
    projectReview: await projectDigest(review.content),
  };
  const chosen = Object.fromEntries(projects.map(({ id }) => [id, 'inspector' as const]));
  expect(roleRequest(review, chosen, body)).toEqual({ ...body, projectRoles: chosen });
  const full = { ...body, password: '🌐'.repeat(1024) };
  expect(roleRequest(review, chosen, full)).toEqual({
    ...full,
    projectRoleIndices: { inspector: projects.map((_, i) => i) },
  });
});

it('같은 번호나 읽지 못한 접근 설정은 기본 역할로 간주하지 않는다', () => {
  expect(projectReview([shared, shared])).toBeUndefined();
  expect(projectReview([{ ...shared, access: undefined }])).toBeUndefined();
  expect(
    projectReview([{ ...shared, access: { ...shared.access, newUserMode: undefined } }]),
  ).toBeUndefined();
  expect(
    projectReview([{ ...shared, access: { ...shared.access, teamDefaultRole: undefined } }]),
  ).toBeUndefined();
});

it('한글 조합과 공백만 다른 프로젝트는 번호로 구별하고 저장할 때는 원문을 대조한다', () => {
  const names = ['현장 검사', '현장  검사', '현장 검사'.normalize('NFD')];
  const review = projectReview(names.map((name, i) => ({ ...shared, id: 'id' + i, name })))!;
  const result = projectRoleList(review, new Set(), {}, names[2]!);
  expect(result.rows.map(result.label)).toEqual(names.map((_, i) => '현장 검사 · id' + i));
  expect(JSON.parse(review.content).map((row: string[]) => row[1])).toEqual(names);
  const single = projectReview([{ ...shared, name: names[0]! }])!;
  const found = projectRoleList(single, new Set(), {}, shared.id);
  expect(found.rows.map(found.label)).toEqual(['현장 검사 · ' + shared.id]);
});

it('개별 선택은 기본 역할이나 접근 불가에 다시 포함하지 않는다', () => {
  const first = projectReview([shared, closed])!;
  expect(roleCounts(first, {})).toEqual({
    inherited: { team: 0, viewer: 0, inspector: 1, labeller: 0 },
    excluded: 1,
  });
  expect(roleCounts(first, { [shared.id]: 'inspector', [closed.id]: 'viewer' })).toEqual({
    inherited: { team: 0, viewer: 0, inspector: 0, labeller: 0 },
    excluded: 0,
  });
});

it('추가 시 확인한 역할은 기본값과 개별 선택을 합쳐 한 번씩만 센다', () => {
  const review = projectReview([shared, closed])!;
  expect(reviewedRoles(review, {})).toBe('검사자 1개 · 접근 불가 1개');
  expect(reviewedRoles(review, { [closed.id]: 'inspector' })).toBe('검사자 2개');
  expect(reviewedRoles(review, { [shared.id]: 'manager', [closed.id]: 'viewer' })).toBe(
    '담당자 1개 · 보기 전용 1개',
  );
  expect(reviewedRoles(projectReview([])!, {})).toBe('');
});

it('이름과 번호로 찾을 때 목록 밖 선택도 세고 변경된 행을 숨기지 않는다', () => {
  const extra = { ...shared, id: 'ca31', name: '부품 검사' };
  const review = projectReview([shared, closed, extra])!;
  const chosen = { [closed.id]: 'inspector' as const, [extra.id]: 'viewer' as const };
  const visible = (filter: string, ids: string[] = []) => {
    const { rows, hiddenChoices } = projectRoleList(review, new Set(ids), chosen, filter);
    return [rows.map((r) => r.id), hiddenChoices];
  };
  expect(visible(' 자재 ')).toEqual([[shared.id, closed.id], 1]);
  expect(visible('AA10')).toEqual([[closed.id], 1]);
  expect(visible('검사'.normalize('NFD'))).toEqual([[shared.id, closed.id, extra.id], 0]);
  expect(visible('결과 없음')).toEqual([[], 2]);
  expect(visible('   ')).toEqual([[shared.id, closed.id, extra.id], 0]);
  expect(visible('자재', [extra.id, closed.id])).toEqual([[closed.id, extra.id, shared.id], 0]);
  expect(review.rows.map((r) => r.id)).toEqual([shared.id, closed.id, extra.id]);
  expect(reviewedRoles(review, chosen)).toBe('보기 전용 1개 · 검사자 2개');
});

it('사라진 선택과 동시에 바뀐 다른 접근 설정도 찾아낸다', () => {
  const first = projectReview([shared, closed])!;
  expect(changes(first, projectReview([shared])!)).toEqual({ changed: new Set(), deleted: 1 });
  for (const update of [
    { ...shared, name: '변경' },
    { ...shared, access: closed.access },
    { ...shared, access: { ...shared.access, teamDefaultRole: 'team' as const } },
  ]) {
    const current = projectReview([update, { ...shared, id: 'bb10' }])!;
    expect(changes(first, current)).toEqual({ changed: new Set([shared.id, 'bb10']), deleted: 1 });
  }
});
