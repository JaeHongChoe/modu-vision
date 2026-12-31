import { expect, it } from 'vitest';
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
const lines = (undeliveredCorrections: number | null, correctionMessage: string) =>
  removalPreview({
    requestId: 'request',
    recoverable: false,
    photoCount: 0,
    modelCount: 1,
    target: {
      projectName: '검사',
      removal: { ...removal, undeliveredCorrections, correctionMessage },
    },
  } as unknown as ApprovalItem);

it('정정 통보 수를 모르면 그 사실과 함께 승인할 수 있다', () => {
  expect(lines(null, '몇 건인지 확인할 수 없습니다.')?.join()).toContain('확인할 수 없습니다');
});

it.fails('W27: 정정 통보가 0건이고 전송 대기 수만 모를 때도 승인할 수 있다', () => {
  expect(lines(0, '')).not.toBeNull();
});
