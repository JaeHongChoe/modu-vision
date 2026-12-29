import { expect, it } from 'vitest';
import { ApiError } from './types';
import { isUnknownOutcome } from './unknownOutcome';

it.each(['unreachable', 'upload_interrupted', 'http-502', 'http-503', 'http-504'])(
  '응답 유실 가능성 %s',
  (code) => expect(isUnknownOutcome(new ApiError(code, ''))).toBe(true),
);

it('읽지 못한 응답과 명시적인 거절을 구분한다', () => {
  expect(isUnknownOutcome(new SyntaxError())).toBe(true);
  expect(isUnknownOutcome(new TypeError())).toBe(true);
  for (const code of ['http-409', 'idempotency_conflict', 'aborted', 'training_running'])
    expect(isUnknownOutcome(new ApiError(code, ''))).toBe(false);
});
