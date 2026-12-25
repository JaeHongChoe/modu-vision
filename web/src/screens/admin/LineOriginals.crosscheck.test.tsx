import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { Usage } from './LineOriginalsCard';

it('합격 보관을 꺼도 정리 전까지 남아 있는 사진 수를 표시합니다', () => {
  const empty = {
    usedBytes: 0,
    photos: 0,
    oldestAt: null,
    recentWanted: 0,
    recentNotKept: [],
    recentRemovedForSpace: 0,
  };
  const markup = renderToStaticMarkup(
    <Usage
      s={{
        ...empty,
        settings: { days: 30, passes: false, passDays: 7 },
        limitBytes: 1024 ** 3,
        waitingPhotos: 0,
        waitingBytes: 0,
        level: 'ok',
        passes: { ...empty, limitBytes: 0, usedBytes: 1024 ** 2, photos: 1, oldestAt: 1797500000 },
      }}
    />,
  );
  expect(markup.split('합격 사진은 백업에 넣지 않습니다.')[1]).toContain('1장');
});
