import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import {
  DisplacedRejectNotice,
  ReturnedNotice,
  UnmatchedNotice,
  WaitingNotice,
} from './RecordNotices';

const waits = {
  since: '2026-12-25T03:00:00Z',
  reason: 'full' as const,
  message: '관리자가 서버의 저장 공간을 확보해야 합니다.',
};

it('기다리는 검사는 이유와 언제부터인지, 할 일을 말하고 운영 현황에서는 검사 번호도 적는다', () => {
  const here = renderToStaticMarkup(<WaitingNotice waits={waits} />);
  expect(here).toContain('서버 저장 공간 부족');
  expect(here).toContain('관리자가 서버의 저장 공간을 확보해야 합니다.');
  expect(here).toMatch(/2026-12-25 \d\d:\d\d부터/);
  expect(here).not.toContain('검사 번호');
  const listed = renderToStaticMarkup(
    <WaitingNotice waits={{ ...waits, reason: 'locked' }} inspections={['a', 'b', 'c', 'd']} />,
  );
  expect(listed).toContain('검사 파일 사용 중');
  expect(listed).toContain('검사 번호 a, b, c 외 1건');
});

const item = { photoId: 2, name: 'two.png', at: '2026-12-25T03:00:00Z' };

it('번호가 바뀐 불합격은 검사와 사진을 적고, 불합격이 유지된다고 말한다', () => {
  const listed = renderToStaticMarkup(
    <MemoryRouter>
      <DisplacedRejectNotice projectId="p1" count={3} items={[{ ...item, run: 'abcdef0123' }]} />
    </MemoryRouter>,
  );
  expect(listed).toContain('불합격으로 판정한 사진 3장');
  expect(listed).toContain('two.png · 검사 abcdef · 사진 2번');
  expect(listed).toContain('href="/p/p1/operate/inspect/abcdef0123"');
  expect(listed).toContain('그 밖에 2건이 더 있습니다.');
  const here = renderToStaticMarkup(
    <DisplacedRejectNotice projectId="p1" count={1} items={[{ ...item, name: null }]} />,
  );
  expect(here).toContain('이름을 알 수 없는 사진 · 사진 2번');
  expect(here).not.toContain('href');
  expect(here).not.toContain('계정');
});

it('운영 현황에서는 판정한 사람의 계정이 닫혔을 때 할 일도 적는다', () => {
  const listed = renderToStaticMarkup(
    <DisplacedRejectNotice projectId="p1" count={1} items={[item]} closedAccount />,
  );
  expect(listed).toContain('그 계정을 다시 사용 허용해 판정하게 하거나, 부품을 다시 촬영해 검사');
});

it('재검으로 되돌린 이어받은 판정은 사진마다 검사를 열 수 있고, 이름을 모르는 나머지는 검사 목록으로 간다', () => {
  const draw = (
    count: number,
    items?: { run: string; photoId: number; name: string; at: string }[],
  ) =>
    renderToStaticMarkup(
      <MemoryRouter>
        <ReturnedNotice projectId="p1" returned={{ count, at: item.at, items }} />
      </MemoryRouter>,
    );
  const known = draw(1, [{ ...item, run: 'abcdef0123' }]);
  expect(known).toContain('two.png · 검사 abcdef · 사진 2번');
  expect(known).toContain('href="/p/p1/operate/inspect/abcdef0123"');
  expect(known).not.toContain('검사 목록 보기');
  expect(draw(3, [{ ...item, run: 'abcdef0123' }])).toContain('목록에 없는 2건은');
  // 이전 버전은 수만 세었다
  const counted = draw(3);
  expect(counted).toContain('href="/p/p1/operate/inspect"');
  expect(counted).not.toContain('목록에 없는');
});

it('기록을 대조할 수 없는 합격은 수를 말하고, 사진은 검사로 라인 기록은 다시 판정하는 곳으로 간다', () => {
  const listed = renderToStaticMarkup(
    <MemoryRouter>
      <UnmatchedNotice
        projectId="p1"
        count={4}
        items={[
          { decisionId: 'abcdef0123-2', run: 'abcdef0123', photoId: 2, name: 'two.png' },
          { decisionId: 'line-7', run: null, photoId: null, name: 'part.png' },
        ]}
      />
    </MemoryRouter>,
  );
  expect(listed).toContain('합격 판정 4건');
  expect(listed).toContain('href="/p/p1/operate/inspect/abcdef0123"');
  expect(listed).toContain('href="/p/p1/operate/inspect/line/line-7"');
  expect(listed).toContain('part.png · 라인 기록');
  expect(listed).toContain('그 밖에 2건이 더 있습니다.');
});
