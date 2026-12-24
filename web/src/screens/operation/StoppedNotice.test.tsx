import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { unnamedStop } from '../../messages.smallrows';
import { StoppedNotice } from './StoppedNotice';

const stopped = {
  noticeKey: '0123456789abcdef',
  projectId: 'p1',
  name: '브래킷 검사',
  since: '2026-12-23T08:00:00Z',
  reason: 'project_settings_unreadable' as const,
  message: '관리자가 백업에서 프로젝트 설정을 복원해야 합니다.',
  inspections: [],
};

it('어느 프로젝트인지, 언제부터인지, 누가 무엇을 해야 하는지 말한다', () => {
  const shown = renderToStaticMarkup(<StoppedNotice stopped={stopped} named />);
  expect(shown).toContain('브래킷 검사: 프로젝트 설정을 읽을 수 없습니다');
  expect(shown).toContain('관리자가 백업에서 프로젝트 설정을 복원해야 합니다.');
  expect(shown).toMatch(/2026-12-\d\d \d\d:\d\d부터/);
  expect(shown).not.toContain('검사 번호');
});

it('역할을 확인할 수 없는 사람에게는 이름 없이 보이고, 읽을 수 없는 검사는 번호를 적는다', () => {
  expect(
    renderToStaticMarkup(<StoppedNotice stopped={{ ...stopped, name: null }} named />),
  ).toContain('이름을 확인할 수 없는 프로젝트: ');
  const runs = renderToStaticMarkup(
    <StoppedNotice
      stopped={{ ...stopped, reason: 'inspections_unreadable', inspections: ['a', 'b', 'c', 'd'] }}
    />,
  );
  expect(runs).toContain('읽을 수 없는 검사가 있습니다');
  expect(runs).toContain('검사 번호 a, b, c 외 1건');
});

it('이름을 받지 못한 사람에게는 누구에게 물을지 말하고, 이름을 읽는 관리자에게는 말하지 않는다', () => {
  const unnamed = renderToStaticMarkup(
    <StoppedNotice stopped={{ ...stopped, projectId: null, name: null }} named />,
  );
  expect(unnamed).toContain(unnamedStop);
  expect(unnamedStop).toContain('관리자');
  expect(unnamed).not.toContain('브래킷');
  const named = renderToStaticMarkup(<StoppedNotice stopped={stopped} named />);
  expect(named).toContain('브래킷 검사: ');
  expect(named).not.toContain(unnamedStop);
});
