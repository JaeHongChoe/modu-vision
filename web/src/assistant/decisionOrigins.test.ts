import { expect, it } from 'vitest';
import { decisionOrigins } from '../screens/admin/DecisionsPanel';

it('공개된 판정 이력에서 도우미 승인만 세며 취소와 가려진 항목은 빼 둔다', () => {
  expect(
    decisionOrigins([
      {
        overrideHistory: [
          { decision: 'NG', viaAssistant: true },
          { decision: null, viaAssistant: true },
          { revision: 3 },
          { decision: 'OK' },
          { decision: 'NG', viaAssistant: 'true' },
        ],
      },
    ]),
  ).toEqual({ assisted: 1, unmarked: 2 });
});
