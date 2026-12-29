import { expect, it } from 'vitest';
import { expertCheck } from './messages.access';
import { question } from './messages.secondlabel';

it('전문가에게 요청하는 단추와 제목은 같은 이름이다', () => {
  expect(expertCheck.send).toBe(expertCheck.title);
  expect(question.send).toBe(expertCheck.title);
});
