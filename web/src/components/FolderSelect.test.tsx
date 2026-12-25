import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { folderChoice as M } from '../messages.folders';
import { FolderSelect } from './FolderSelect';

const nothing = () => undefined;

it('고르지 않은 폴더는 그렇게 보이고, 폴더를 고르라는 안내 한 줄이 선택 상자에 연결된다', () => {
  const shown = renderToStaticMarkup(
    <FolderSelect value="" onChange={nothing}>
      <option disabled value="">
        복사할 폴더를 다시 선택하십시오.
      </option>
      <option>1라인</option>
    </FolderSelect>,
  );
  expect(shown).toContain(`>${M.none}</option>`);
  expect(shown).not.toContain('다시 선택');
  expect(shown.match(new RegExp(M.required, 'g'))).toHaveLength(1);
  const hint = /aria-describedby="([^"]+)"/.exec(shown)?.[1];
  expect(shown).toContain(`<span id="${hint}"`);
});

it('폴더를 고르면 안내가 없다', () => {
  const shown = renderToStaticMarkup(
    <FolderSelect value="1라인" onChange={nothing}>
      {false}
      <option>1라인</option>
    </FolderSelect>,
  );
  expect(shown).not.toContain(M.required);
  expect(shown).not.toContain('aria-describedby');
});

it('비워 두는 것도 선택인 목록에는 안내하지 않는다', () => {
  const shown = renderToStaticMarkup(
    <FolderSelect value="" onChange={nothing}>
      <option value="">복사하지 않음</option>
      <option>1라인</option>
    </FolderSelect>,
  );
  expect(shown).toContain('복사하지 않음');
  expect(shown).not.toContain(M.required);
});
