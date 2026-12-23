import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { RestoredPasses } from './RestoredPasses';

it('복원 뒤 보류한 합격을 이름과 판정 번호로 말하고, 보내거나 숨기는 단추는 두지 않는다', () => {
  const shown = renderToStaticMarkup(
    <RestoredPasses
      held={{
        count: 21,
        reason: 'restored_pass_held',
        message: '복원한 백업에 있던 판정 21건',
        items: [
          { decisionId: 'run-1-3', name: 'part.png' },
          { decisionId: 'run-1-4', name: null },
        ],
      }}
    />,
  );
  expect(shown).toContain('복원 뒤 합격 통보를 보류했습니다');
  expect(shown).toContain('복원한 백업에 있던 판정 21건');
  expect(shown).toContain('part.png · 판정 번호 run-1-3');
  expect(shown).toContain('<li>판정 번호 run-1-4</li>');
  expect(shown).toContain('그 밖에 19건');
  expect(shown).not.toContain('<button');
});
