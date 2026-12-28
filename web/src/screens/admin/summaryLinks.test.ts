import { describe, expect, it } from 'vitest';
import { alertLinks } from './summaryLinks';

const one = { projectsWithIssues: 1, affectedProjects: [{ id: 'p1', name: '점검' }] };

describe('관리 요약의 할 일', () => {
  it('확인할 프로젝트가 하나면 그 일을 하는 칸으로 갑니다', () => {
    const go = alertLinks(one);
    expect(go.notices('중지')).toEqual({ text: '중지', to: '/p/p1/operate#op-notices' });
    expect(go.folders('복사 폴더')).toEqual({ text: '복사 폴더', to: '/admin/folders' });
    expect(go.inputs('멈춤')).toEqual({ text: '멈춤', to: '/p/p1/operate#op-status' });
    expect(go.mail('메일')).toEqual({
      text: '메일',
      to: '/admin/line-keys?project=p1#alert-mail-title',
    });
    expect(go.webhook('보류')).toEqual({
      text: '보류',
      to: '/admin/line-keys?project=p1#webhook-title',
    });
  });

  it('여럿이거나 다 확인하지 못했으면 한 프로젝트로 단정하지 않고 목록을 엽니다', () => {
    const two = {
      projectsWithIssues: 2,
      affectedProjects: [...one.affectedProjects, { id: 'p2', name: '검사' }],
    };
    for (const alerts of [
      two,
      { ...one, nextOffset: 200 },
      { ...one, unreadableFolders: 1 },
      { ...one, projectsWithIssues: 2 },
      { ...one, unavailableProjects: [{ id: 'p3', name: '미확인' }] },
    ])
      expect(alertLinks(alerts).notices('중지')).toEqual({ text: '중지', choose: true });
    expect(alertLinks(two).folders('복사 폴더')).toEqual({
      text: '복사 폴더',
      to: '/admin/folders',
    });
    expect(alertLinks({ projectsWithIssues: 1 }).notices('중지')).toBe('중지');
  });

  it('서버 저장 공간의 일은 백업 칸과 디스크 칸으로 나뉘고, 모르는 종류는 글로만 보입니다', () => {
    const go = alertLinks({});
    expect(go.storage('backup_failed', '실패')).toEqual({
      text: '실패',
      to: '/admin/storage#backup-title',
    });
    expect(go.storage('low_disk_space', '부족')).toEqual({ text: '부족', to: '/admin/storage' });
    expect(go.storage('designation_removed', '해제')).toBe('해제');
  });
});

it('종류마다 해당하는 프로젝트만 열고 여러 곳이면 그 목록만 보인다', () => {
  const go = alertLinks({
    projectsWithIssues: 3,
    affectedProjects: [
      ...one.affectedProjects,
      { id: 'p2', name: '검사' },
      { id: 'p3', name: '기록' },
    ],
    projectIdsByAlert: { failedAlerts: ['p1', 'p3'], stoppedInputs: ['p2'] },
  });
  expect(go.inputs('중지')).toEqual({ text: '중지', to: '/p/p2/operate#op-status' });
  expect(go.notices('실패', 'failedAlerts')).toEqual({
    text: '실패',
    choose: true,
    targets: [
      { name: '점검', to: '/p/p1/operate#op-notices' },
      { name: '기록', to: '/p/p3/operate#op-notices' },
    ],
  });
});
