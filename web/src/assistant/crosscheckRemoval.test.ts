import { expect, it } from 'vitest';
import { projectRemovalWork, removalStatement } from '../messages.lifecycle';
import { removalPreview } from './removal';
import type { ApprovalItem } from './timeline';

// 독립 검토: 서버가 만든 삭제 카드는 모르는 수가 있어도 승인할 수 있어야 한다.

const removal = {
  photos: 0,
  excluded: 0,
  models: 1,
  snapshots: 0,
  trainingOriginals: 0,
  inspections: 1,
  decisions: 1,
  secondChecks: 0,
  undecided: 0,
  pending: null,
  failed: null,
};
const preview = (counts: Record<string, unknown>) =>
  removalPreview({
    requestId: 'request',
    recoverable: false,
    photoCount: 0,
    modelCount: 1,
    target: {
      projectName: '검사',
      removal: { ...removal, ...counts },
    },
  } as unknown as ApprovalItem);
const lines = (undeliveredCorrections: number | null, correctionMessage: string) =>
  preview({ undeliveredCorrections, correctionMessage });

it('정정 통보 수를 모르면 그 사실과 함께 승인할 수 있다', () => {
  expect(lines(null, '몇 건인지 확인할 수 없습니다.')?.join()).toContain('확인할 수 없습니다');
});

it('W27: 정정 통보가 0건이고 전송 대기 수만 모를 때도 승인할 수 있다', () => {
  expect(lines(0, '')).not.toBeNull();
});

it.each([
  [
    1,
    '두 번째 확인 대기 2건 · 확정하지 않은 재검 3건',
    '두 번째 확인 대기 2장입니다. 판정하지 않은 재검 3장입니다.',
  ],
  [null, '확인할 수 없습니다', '두 번째 확인 대기 건수는 확인하지 못했습니다.'],
])('카드와 화면의 확인 창과 삭제 결과가 같은 세 수를 말한다 (%s)', (n, card, page) => {
  const message = n ? '정정 통보가 1건 있습니다.' : '몇 건인지 확인할 수 없습니다.';
  const counts = {
    secondChecks: n && 2,
    undecided: n && 3,
    undeliveredCorrections: n,
    correctionMessage: message,
  };
  const shown = preview(counts)?.join('\n');
  expect(shown).toContain(card);
  expect(shown).toContain(message);
  for (const said of [projectRemovalWork(counts), removalStatement(counts)]) {
    expect(said).toContain(page);
    expect(said).toContain(message);
  }
});
