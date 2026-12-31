import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { errorReferences } from '../../api/errors';
import { copyResult } from '../../messages.inspect';
import { NotCopied } from './RunView';

const first = {
  id: 1,
  name: 'a.png',
  message: '판정한 뒤 파일이 바뀌어 복사하지 않았습니다.',
};
const rows = [
  first,
  { id: 2, name: 'b.png', message: '서버에 보관한 파일이 없어 복사하지 않았습니다.' },
  { id: 3, name: 'c.png', message: '판정한 사진인지 확인할 수 없어 복사하지 않았습니다.' },
  { id: 4, name: 'd.png', message: '판정한 뒤 파일이 바뀌어 복사하지 않았습니다.' },
];

it('전부 거절된 복사도 사진마다 이름과 까닭을 모두 보여 준다', () => {
  const told = errorReferences('photo_changed', { notCopied: rows });
  const html = renderToStaticMarkup(<NotCopied photos={told} />);
  expect(html).toContain(copyResult.notCopiedAll(4));
  for (const row of rows) expect(html).toContain(`‘${row.name}’ ${row.message}`);
});

it('이름이나 까닭이 없는 줄은 건너뛴다', () => {
  expect(errorReferences('photo_changed', { notCopied: [null, { name: 'a.png' }, first] })).toEqual([
    copyResult.notCopiedOne(first.name, first.message),
  ]);
});
