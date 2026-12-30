import { MemoryRouter } from 'react-router-dom';
import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { RestoredPasses } from './RestoredPasses';

it('복원 뒤 보류한 합격을 이름과 판정 번호로 말하고, 보내거나 숨기는 단추는 두지 않는다', () => {
  const shown = renderToStaticMarkup(
    <RestoredPasses
      projectId="p"
      held={{
        count: 21,
        reason: 'restored_pass_held',
        message: '복원 전의 사진 21건',
        items: [
          { decisionId: 'run-1-3', name: 'part.png' },
          { decisionId: 'run-1-4', name: null },
        ],
      }}
    />,
  );
  expect(shown).toContain('복원 뒤 합격을 보류했습니다');
  expect(shown).toContain('복원 전의 사진 21건');
  expect(shown).toContain('part.png · 판정 번호 run-1-3');
  expect(shown).toContain('<li>판정 번호 run-1-4</li>');
  expect(shown).toContain('그 밖에 19건');
  expect(shown).not.toContain('<button');
});

it('보류한 라인 판정에서 그 부품의 검토 화면을 연다', () => {
  const shown = renderToStaticMarkup(
    <MemoryRouter>
      <RestoredPasses
        projectId="p"
        held={{
          count: 1,
          reason: 'restored_pass_held',
          message: '라인 1건',
          items: [{ decisionId: 'part-9', name: 'part.png', line: true }],
        }}
      />
    </MemoryRouter>,
  );
  expect(shown).toContain('href="/p/p/operate/inspect/line/part-9"');
  expect(shown).toContain('다시 판정');
});

it('보류한 사진 다섯 건만 먼저 보여 주고 나머지 열다섯 건은 한 번에 펼친다', () => {
  const shown = renderToStaticMarkup(
    <RestoredPasses
      projectId="p"
      held={{
        count: 23,
        reason: 'restored_pass_held',
        message: '보류한 사진 23건',
        items: Array.from({ length: 20 }, (_, i) => ({ decisionId: String(i + 1) })),
      }}
    />,
  );
  const [first = '', rest = ''] = shown.split('<details>');
  expect(first.match(/<li>/g)).toHaveLength(5);
  expect(first).toContain('판정 번호 5</li>');
  expect(rest!.match(/<li>/g)).toHaveLength(15);
  expect(rest).toContain('보류한 사진 15건 더 보기');
  expect(rest).toContain('그 밖에 3건');
});

it('검사와 사진이 모두 확인된 보류 건만 그 검사로 연결한다', () => {
  const shown = renderToStaticMarkup(
    <MemoryRouter>
      <RestoredPasses
        projectId="p"
        held={{
          count: 3,
          reason: 'restored_pass_held',
          message: '보류한 사진 3건',
          items: [
            { decisionId: 'a-1', run: 'a', photoId: 1 },
            { decisionId: 'b-2', run: 'b' },
            { decisionId: 'c-3', photoId: 3 },
          ],
        }}
      />
    </MemoryRouter>,
  );
  expect(shown).toContain('href="/p/p/operate/inspect/a"');
  expect(shown.match(/다시 판정/g)).toHaveLength(1);
});
