import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import type { Api } from '../../api';
import { ApiProvider } from '../../api/context';
import type { LineOriginal, LineOriginalStatus } from '../../api/lineOriginals';
import { LineOriginalsNotice } from '../operation/LineOriginalsNotice';
import { keepsLess, LineOriginalsCard, readDraft, Usage } from './LineOriginalsCard';
import { LinePhotoView } from './LinePhotoView';

const GIB = 1024 ** 3;
const status: LineOriginalStatus = {
  settings: { days: 30, gigabytes: null, passes: true, passDays: 7, passGigabytes: null },
  passes: {
    limitBytes: 15 * GIB,
    usedBytes: 14 * GIB,
    photos: 4700,
    oldestAt: 1_797_500_000,
    recentWanted: 10368,
    recentNotKept: [],
    recentRemovedForSpace: 0,
  },
  limitBytes: 20 * GIB,
  usedBytes: 5 * GIB,
  photos: 1700,
  oldestAt: 1_797_000_000,
  waitingPhotos: 12,
  waitingBytes: 40 * 1024 ** 2,
  level: 'ok',
  recentWanted: 1152,
  recentNotKept: [],
  recentRemovedForSpace: 0,
};
const text = (node: ReactNode) =>
  renderToStaticMarkup(<>{node}</>)
    .replace(/<[^>]+>/g, ' ')
    .replace(/\s+/g, ' ');

/** 조회가 끝난 화면을 그린다. 요청은 보내지 않는다. */
function shown(node: ReactNode, key: string[], data: unknown) {
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  client.setQueryData(key, data);
  const api = {
    lineOriginals: { photoUrl: () => '/photo' },
    capabilities: { simulatedAdministrator: false },
  } as unknown as Api;
  return renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <ApiProvider api={api}>
        <MemoryRouter>{node}</MemoryRouter>
      </ApiProvider>
    </QueryClientProvider>,
  );
}

describe('라인 사진 보관 현황', () => {
  it('최근 하루의 보관 속도로 한도까지 남은 기간을 두 화면에서 알린다', () => {
    const card = (daysToLimit?: number) =>
      shown(<LineOriginalsCard projectId="p" targetKnown />, ['lineOriginals', 'p', 'status'], {
        ...status,
        level: 'near',
        daysToLimit,
      });
    expect(card(3)).toContain('지금 속도로 약 3일');
    expect(card(0)).toContain('하루 안에 한도에 도달합니다');
    expect(card()).not.toMatch(/지금 속도로|하루 안에|약 0일/);
    const notice = shown(
      <LineOriginalsNotice projectId="p" admin />,
      ['lineOriginals', 'p', 'status'],
      { ...status, level: 'filling', daysToLimit: 2 },
    );
    expect(notice).toContain('지금 속도로 약 2일');
  });

  it('보관하지 못한 수는 보관 대상 수와 이유를 함께 적는다', () => {
    expect(text(<Usage s={status} />)).toContain('보관 대상 1,152장을 모두 보관했습니다.');
    const missed = text(
      <Usage
        s={{
          ...status,
          recentNotKept: [
            { reason: 'limit_reached', message: '한도에 도달했습니다.', count: 30 },
            { reason: 'write_failed', message: '저장하지 못했습니다.', count: 7 },
          ],
          recentRemovedForSpace: 3,
        }}
      />,
    );
    expect(missed).toContain('보관 대상 1,152장 중 37장을 보관하지 못했습니다.');
    expect(missed).toContain('한도에 도달했습니다. (30장)');
    expect(missed).toContain('저장하지 못했습니다. (7장)');
    expect(missed).toContain('보관 기간이 남은 사진 3장을 먼저 삭제했습니다.');
  });

  it('기다리는 사진을 세지 못했으면 0장으로 적지 않는다', () => {
    const html = text(<Usage s={{ ...status, waitingPhotos: null, waitingBytes: null }} />);
    expect(html).toContain('사람을 기다리는 사진 미확인');
    expect(text(<Usage s={{ ...status, waitingPhotos: 0, waitingBytes: 0 }} />)).toContain('0장');
  });

  it('합격 사진의 수와 실패는 재검·불합격 사진과 섞지 않는다', () => {
    const html = text(
      <Usage
        s={{
          ...status,
          passes: {
            ...status.passes,
            recentNotKept: [{ reason: 'disk_low', message: '여유 공간이 부족합니다.', count: 12 }],
            recentRemovedForSpace: 900,
          },
        }}
      />,
    );
    const [review, pass] = html.split('합격 사진은 백업에 넣지 않습니다.');
    expect(review).toContain('보관 대상 1,152장을 모두 보관했습니다.');
    expect(pass).toContain('보관 대상 10,368장 중 12장을 보관하지 못했습니다.');
    expect(pass).toContain('보관 기간이 남은 사진 900장을 먼저 삭제했습니다.');
    expect(html).toContain('19.0 GiB / 한도 20.0 GiB');
    const off = text(<Usage s={{ ...status, settings: { ...status.settings, passes: false } }} />);
    expect(off).toContain('합격 사진을 보관하지 않도록 설정했습니다.');
    expect(off).not.toContain('10,368');
  });

  it('받은 사진이 없는 날을 모두 보관했다고 적지 않는다', () => {
    const html = text(
      <Usage
        s={{
          ...status,
          recentWanted: 0,
          oldestAt: null,
          passes: { ...status.passes, recentWanted: 0 },
        }}
      />,
    );
    expect(html).toContain('보관 대상 사진이 없습니다.');
    expect(html).not.toContain('모두 보관했습니다');
  });
});

describe('라인 사진 정리', () => {
  const check = {
    at: 1_797_500_000,
    ledgerRead: true,
    heldPhotos: 0,
    unknownPhotos: 0,
    unknownBytes: 0,
  };
  it('정리한 적이 없거나 판정 기록을 읽지 못했으면 대조했다고 적지 않는다', () => {
    expect(text(<Usage s={status} />)).toContain('아직 정리하지 않았습니다.');
    expect(text(<Usage s={{ ...status, check }} />)).toContain('판정 기록과 대조했습니다.');
    const unread = text(<Usage s={{ ...status, check: { ...check, ledgerRead: false } }} />);
    expect(unread).toContain('마지막 정리 미확인');
    expect(unread).not.toContain('대조했습니다');
  });

  it('읽을 수 없는 기록이 있으면 어느 프로젝트의 정리를 왜 멈췄고 무엇을 할지 적는다', () => {
    const card = (off: NonNullable<LineOriginalStatus['check']>['off']) =>
      shown(<LineOriginalsCard projectId="p" targetKnown />, ['lineOriginals', 'p', 'status'], {
        ...status,
        check: { ...check, ledgerRead: false, off },
      });
    const message = '결정 기록 1건을 읽을 수 없습니다. 백업에서 이 기록을 복원하십시오.';
    const off = card({ project: '하우징', records: 1, decisions: ['d1'], message });
    expect(off).toContain('프로젝트 &#x27;하우징&#x27;의 라인 사진 정리를 멈췄습니다');
    expect(off).toContain(message);
    expect(off).not.toContain('판정 기록을 읽지 못해');
    expect(card(null)).toContain('판정 기록을 읽지 못해 라인 사진을 정리하지 않았습니다');
  });

  it('없는 파일, 삭제를 보류한 사진, 알 수 없는 파일을 수와 함께 적는다', () => {
    expect(text(<Usage s={status} />)).not.toContain('찾을 수 없는 사진');
    const found = text(
      <Usage
        s={{
          ...status,
          missingPhotos: 3,
          check: { ...check, heldPhotos: 2, unknownPhotos: 5, unknownBytes: 5 * 1024 ** 2 },
        }}
      />,
    );
    expect(found).toContain('찾을 수 없는 사진 3장');
    expect(found).toContain(
      '사진 2장은 판정 기록에서 해당 결정을 찾지 못했거나 기록의 사진과 달라, 보관 기간이 지나도 삭제하지 않습니다.',
    );
    expect(found).toContain('알 수 없는 파일 5개');
  });
});

describe('확정하지 않은 채 삭제하는 사진', () => {
  it('곧 삭제할 수와 삭제한 수를 종류와 원인별로 적는다', () => {
    const html = text(
      <Usage
        s={{
          ...status,
          undecidedSoon: { days: 7, rejected: 42, unscored: 3 },
          undecidedRemoved: [
            { kind: 'rejected', cause: 'space', count: 210 },
            { kind: 'unscored', cause: 'expired', count: 5 },
          ],
        }}
      />,
    );
    expect(html).toContain('자동 불합격 42장, 점수 없는 재검 3장');
    expect(html).toContain('자동 불합격 210장을 공간을 확보하려고 삭제했습니다.');
    expect(html).toContain('점수 없는 재검 5장을 보관 기간이 지나 삭제했습니다.');
  });

  it('세지 못했으면 없다고 적지 않는다', () => {
    const none = '보관 기간이 끝나는 사진이 없습니다.';
    expect(text(<Usage s={{ ...status, undecidedSoon: null }} />)).not.toContain(none);
    expect(
      text(<Usage s={{ ...status, undecidedSoon: { days: 7, rejected: 0, unscored: 0 } }} />),
    ).toContain(none);
  });

  it('판정 기록을 읽지 못한 동안에는 남은 합격 사진의 삭제를 약속하지 않는다', () => {
    const off = { ...status, settings: { ...status.settings, passes: false } };
    const check = { at: 1, heldPhotos: 0, unknownPhotos: 0, unknownBytes: 0 };
    const unread = text(<Usage s={{ ...off, check: { ...check, ledgerRead: false } }} />);
    expect(unread).toContain('판정 기록을 읽을 수 있을 때까지 삭제하지 않습니다.');
    expect(unread).not.toContain('다음 정리');
    expect(text(<Usage s={{ ...off, check: { ...check, ledgerRead: true } }} />)).toContain(
      '다음 정리(1시간마다)에서 삭제합니다.',
    );
  });
});

describe('라인 사진 보관 설정', () => {
  const fields = { days: '30', limit: '', passes: true, passDays: '7', passLimit: '' };
  it('빈 한도는 기본값이고 잘못된 값은 저장하지 않는다', () => {
    expect(readDraft(fields)).toEqual({
      next: status.settings,
      daysValid: true,
      passDaysValid: true,
      limitValid: true,
      passLimitValid: true,
    });
    for (const days of ['0', '3651', '1.5', '', '-3', 'x']) {
      expect(readDraft({ ...fields, days }).daysValid, days).toBe(false);
      expect(readDraft({ ...fields, passDays: days }).passDaysValid, days).toBe(false);
    }
    for (const limit of ['0', '100001', '2.5', '-1']) {
      expect(readDraft({ ...fields, limit }).limitValid, limit).toBe(false);
      expect(readDraft({ ...fields, passLimit: limit }).passLimitValid, limit).toBe(false);
    }
  });

  it('보관한 사진이 지워질 수 있는 변경만 다시 묻는다', () => {
    const less = (change: Partial<typeof status.settings>, from = status) =>
      keepsLess({ ...from.settings, ...change }, from);
    expect(less({ days: 29 })).toBe(true);
    expect(less({ gigabytes: 19 })).toBe(true);
    expect(less({ passDays: 6 })).toBe(true);
    expect(less({ passGigabytes: 14 })).toBe(true);
    expect(less({ passes: false })).toBe(true);
    expect(less({})).toBe(false);
    expect(less({ days: 60, gigabytes: 100, passDays: 14, passGigabytes: 80 })).toBe(false);
    const chosen = {
      ...status,
      settings: { ...status.settings, gigabytes: 100 },
      limitBytes: 100 * GIB,
    };
    expect(less({ gigabytes: null }, chosen)).toBe(true);
    const off = { ...status, settings: { ...status.settings, passes: false } };
    expect(less({ passes: true, passDays: 1 }, off)).toBe(false);
  });
});

describe('라인 사진 보기', () => {
  const view = (original: LineOriginal) =>
    shown(
      <LinePhotoView projectId="p" decisionId="d" name="part.png" />,
      ['lineOriginals', 'p', 'original', 'd'],
      original,
    );
  it('보관한 사진은 그대로 보이고 없는 사진은 이유를 적는다', () => {
    const kept = view({ state: 'kept', reason: null, message: null });
    expect(kept).toContain('src="/photo"');
    const removed = view({ state: 'removed', reason: 'expired', message: '기간이 지났습니다.' });
    expect(removed).toContain('기간이 지났습니다.');
    expect(removed).not.toContain('<img');
    const damaged = view({ state: 'kept', reason: 'damaged', message: '사진으로 열 수 없습니다.' });
    expect(damaged).toContain('사진으로 열 수 없습니다.');
    expect(damaged).not.toContain('<img');
  });
});

describe('운영 현황의 라인 사진 알림', () => {
  const notice = (level: LineOriginalStatus['level'], admin = true) =>
    shown(<LineOriginalsNotice projectId="p" admin={admin} />, ['lineOriginals', 'p', 'status'], {
      ...status,
      level,
    });
  it('새 사진을 보관하지 못할 때 알리고 판정은 계속한다고 적는다', () => {
    expect(notice('ok')).toBe('');
    expect(notice('near')).toBe('');
    for (const level of ['full', 'disk_low'] as const)
      expect(notice(level)).toContain('라인 판정은 계속합니다.');
    expect(notice('filling')).toContain('기다리는 사진은 삭제하지 않습니다.');
    expect(notice('full')).toContain('/admin/storage?project=p#line-photos-title');
    expect(notice('full', false)).not.toContain('/admin/storage');
  });
});
