import { expect, it } from 'vitest';
import { ApiError } from '../types';
import { createHttpApi } from './index';

const answering = (status: number, body: unknown) => {
  const calls: string[] = [];
  const api = createHttpApi({
    fetch: async (input) => {
      calls.push(new URL(String(input), 'https://team.test').pathname);
      return Response.json(body, { status });
    },
  });
  return { calls, found: () => api.projectFound!('0a1b2c3d') };
};

it('프로젝트가 있는지는 그 프로젝트만 묻는다: 없어진 학습 작업은 프로젝트가 없다는 답이 아니다', async () => {
  const running = { id: '0a1b2c3d', latestJob: { id: 'job', state: 'running' } };
  const { calls, found } = answering(200, running);
  expect(await found()).toBe(true);
  expect(calls).toHaveLength(1);
  expect(calls[0]).toMatch(/\/projects\/0a1b2c3d$/);
});

it('찾지 못했다는 답만 false이고, 다른 실패는 답이 아니다', async () => {
  const gone = { code: 'not_found', message: '프로젝트를 찾을 수 없습니다.' };
  expect(await answering(404, gone).found()).toBe(false);
  const busy = { code: 'project_unreadable', message: '읽는 중' };
  await expect(answering(503, busy).found()).rejects.toBeInstanceOf(ApiError);
});
