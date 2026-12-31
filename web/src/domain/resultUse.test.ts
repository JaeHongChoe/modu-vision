import { expect, it } from 'vitest';
import type { ModelUse } from '../api/generated';
import { statementOf } from './resultUse';

const BAN = '이 모델로 검사하지 마십시오.';
const use = (over: Partial<ModelUse>) =>
  ({
    code: 'not_usable',
    name: '운영 검사 불가',
    sentence: '승인된 사전 학습 파일을 확인할 수 없습니다.',
    defects: 6,
    missed: 0,
    noPassLine: false,
    ...over,
  }) as ModelUse;
const said = (one: ModelUse) => Object.values(statementOf(one)).join(' ');

it.each([null, 0, 1, 6])(
  '승인된 사전 학습 파일이 없는 모델은 놓친 불량이 %s장이어도 금지와 까닭을 한 번씩 말한다 (R777)',
  (missed) => {
    const text = said(use({ missed }));
    expect(text.split(BAN)).toHaveLength(2);
    expect(text).toContain('승인된 사전 학습 파일을 확인할 수 없습니다.');
    if (missed) expect(text).toContain(`불량 6장 중 ${missed}장을 놓쳤습니다.`);
  },
);

it('서버가 이미 말한 금지는 되풀이하지 않고, 금지가 아닌 판단에는 붙이지 않는다', () => {
  const sentence = `${BAN} 불량 6장 중 6장을 놓쳤습니다.`;
  expect(said(use({ missed: 6, sentence })).split(BAN)).toHaveLength(2);
  expect(
    said(use({ code: 'misses', missed: 1, sentence: '불량 1장을 놓쳤습니다.' })),
  ).not.toContain(BAN);
});
