import { expect, it } from 'vitest';
import { pretrained, pretrainedPath } from './messages.adminSetup';
import { pretrainedOnServer } from './messages.smallrows';

it.each(['missing', 'invalid', 'unapproved'] as const)(
  '설치 상태와 권한에 맞는 안내 %s',
  (state) => {
    expect(pretrainedPath.title(state)).toContain(pretrained.state[state]);
    expect(pretrainedOnServer.state[state]).toBe(pretrained.state[state]);
    expect(pretrainedPath.action[state][1]).toContain('서버 관리자에게');
    expect(pretrainedPath.action[state][0]).toContain(
      { missing: '등록', invalid: '바꾸', unapproved: '승인' }[state],
    );
  },
);
