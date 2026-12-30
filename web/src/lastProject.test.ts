import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ApiError, type Project } from './api';
import { dropHeader, headerFacts, headerOf, keepHeader } from './lastProject';

const project = {
  id: 'p',
  name: '나사 점검',
  task: 'goodbad',
  status: 'trained',
  latestModelId: 'm1',
  photoCount: 40,
  reached: ['start', 'data', 'train', 'result'],
  access: { role: 'inspector', actions: ['read'] },
} as unknown as Project;
const failed = { data: undefined, error: new ApiError('http-500', '읽지 못했습니다.') };
const missing = { data: undefined, error: new ApiError('project_not_found', '없습니다.') };

beforeEach(() => {
  const kept = new Map<string, string>();
  vi.stubGlobal('sessionStorage', {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
    removeItem: (key: string) => void kept.delete(key),
  });
});
afterEach(() => vi.unstubAllGlobals());

it('프로젝트를 읽지 못하거나 없어도 마지막으로 읽은 이름과 마친 단계가 머리글에 남는다', () => {
  expect(headerOf('one', 'p', failed)).toBeUndefined();
  keepHeader('one', 'p', headerFacts(project));
  for (const read of [failed, missing])
    expect(headerOf('one', 'p', read)).toEqual({
      name: '나사 점검',
      reached: ['start', 'data', 'train', 'result'],
      trained: true,
      photoCount: 40,
      noTrain: true,
      noOperate: false,
    });
});

it('다른 프로젝트나 다른 계정, 로그아웃한 뒤, 접근을 거절했을 때는 남은 값을 쓰지 않는다', () => {
  keepHeader('one', 'p', headerFacts(project));
  expect(headerOf('one', 'q', failed)).toBeUndefined();
  expect(headerOf('two', 'p', failed)).toBeUndefined();
  const refused = { data: undefined, error: new ApiError('forbidden', '권한이 없습니다.') };
  expect(headerOf('one', 'p', refused)).toBeUndefined();
  // 읽는 중에는 이전 값을 앞세우지 않는다
  expect(headerOf('one', 'p', { data: undefined, error: null })).toBeUndefined();
  dropHeader();
  expect(headerOf('one', 'p', failed)).toBeUndefined();
});

it('저장소를 쓸 수 없는 브라우저에서도 읽은 값은 그대로 보인다', () => {
  vi.stubGlobal('sessionStorage', undefined);
  keepHeader('one', 'p', headerFacts(project));
  expect(headerOf('one', 'p', failed)).toBeUndefined();
  expect(headerOf('one', 'p', { data: project, error: null })?.name).toBe('나사 점검');
});
