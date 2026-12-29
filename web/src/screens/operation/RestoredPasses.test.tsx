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
