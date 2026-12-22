import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import type { LineOriginalStatus } from '../../api/lineOriginals';
import { Usage } from './LineOriginalsCard';

const empty = {
  usedBytes: 0,
  photos: 0,
  oldestAt: null,
  recentWanted: 0,
  recentNotKept: [],
  recentRemovedForSpace: 0,
};
const status: LineOriginalStatus = {
  ...empty,
  settings: { days: 31, passes: false, passDays: 8 },
  limitBytes: 1024 ** 3,
  waitingPhotos: 0,
  waitingBytes: 0,
  level: 'ok',
  passes: {
    ...empty,
    limitBytes: 0,
    photos: 1,
    usedBytes: 512,
    recentWanted: 3,
    recentNotKept: [{ reason: 'disk_low', message: '여유 공간이 부족합니다.', count: 2 }],
  },
};

it.fails('합격 보관을 꺼도 직전 24시간의 실패 수와 이유를 표시합니다', () => {
  const markup = renderToStaticMarkup(<Usage s={status} />);
  expect(markup).toContain('여유 공간이 부족합니다. (2장)');
});

it.fails('원장 오류로 정리를 보류하면 한 시간 내 삭제를 약속하지 않습니다', () => {
  const check = {
    at: 1_797_500_000,
    ledgerRead: false,
    heldPhotos: 0,
    unknownPhotos: 0,
    unknownBytes: 0,
  };
  const markup = renderToStaticMarkup(<Usage s={{ ...status, check }} />);
  expect(markup).not.toContain('1시간 안에 삭제합니다.');
});
