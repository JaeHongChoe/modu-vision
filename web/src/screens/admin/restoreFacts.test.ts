import { expect, it } from 'vitest';
import type { BackupOverview } from '../../api/setup';
import { restoreFacts } from './restoreFacts';

const receipt = {
  finishedAt: '2026-12-22T01:00:00+00:00',
  verified: true,
  projects: 1,
  photos: 0,
  models: 0,
  decisions: 0,
} as NonNullable<BackupOverview['lastRestore']>;
const missing = (count: number | null, decisions: string[]) =>
  restoreFacts({
    ...receipt,
    warnings: [{ kind: 'line_photos_missing', project: 'a1b2c3d4', count, decisions }],
  }).warnings.at(-1);

it('복원한 자료에 없는 라인 사진은 건수와 결정 번호를 적고, 확인하지 못한 것을 0건으로 적지 않습니다', () => {
  expect(restoreFacts(receipt).warnings.join()).not.toContain('라인');
  expect(missing(2, ['d1', 'd2'])).toContain(
    '라인 기록 2건의 보관한 사진이 없거나 검사 당시와 다릅니다.',
  );
  expect(missing(2, ['d1', 'd2'])).toMatch(/결정 번호 d1, d2$/);
  const many = Array.from({ length: 100 }, (_, i) => `d${i}`);
  expect(missing(240, many)).toMatch(/결정 번호 d0, d1, d2, d3, d4 외 235건$/);
  expect(missing(null, [])).toContain('확인하지 못했습니다');
});
