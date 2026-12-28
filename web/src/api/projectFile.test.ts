import { expect, it } from 'vitest';
import { ApiError } from './types';
import { retainedProject } from './projectFile';

it('이미 열린 프로젝트의 파일을 읽지 못한 경우에만 화면을 유지한다', () => {
  const error = new ApiError('project_file_unavailable', '일시 중지');
  expect(retainedProject({ data: {}, error })).toBe(true);
  expect(retainedProject({ data: undefined, error })).toBe(false);
  for (const code of ['not_found', 'forbidden', 'unauthorized'])
    expect(retainedProject({ data: {}, error: new ApiError(code, '거절') })).toBe(false);
});
