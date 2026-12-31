import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import type { Api, InspectionRun, Project } from '../../api';
import type { WatchProgress } from '../../api/generated';
import { ApiProvider } from '../../api/context';
import { watchProgress as M } from '../../messages.watchProgress';
import { RunWatchProgress, WatchDelay } from './WatchDelay';

const progress = (more: Partial<WatchProgress> = {}): WatchProgress => ({
  seen: 10,
  unsecured: 0,
  unjudged: 0,
  oldestWaitingAt: null,
  lastLookAt: null,
  receivedPerMinute: null,
  finishedPerMinute: null,
  lost: 0,
  behindLimitSeconds: 300,
  behind: false,
  ...more,
});
const waiting = { unsecured: 1, unjudged: 3, oldestWaitingAt: '2026-12-01T05:00:00Z' };

/** 서버에서 읽은 값을 넣고 한 번 그린다. 정적 렌더링은 요청을 보내지 않는다. */
function render(watches: { state: string; watchProgress: WatchProgress }[]) {
  const cache = new QueryClient();
  cache.setQueryData(['operations-status', 'p1'], {
    watchBehindLimitSeconds: 300,
    watches: watches.map((w, i) => ({ id: `w${i}`, displayName: `입고 ${i}`, ...w })),
  });
  return renderToStaticMarkup(
    <ApiProvider api={{ site: {}, capabilities: {} } as unknown as Api}>
      <QueryClientProvider client={cache}>
        <StaticRouter location="/p/p1/operate">
          <WatchDelay project={{ id: 'p1' } as Project} />
        </StaticRouter>
      </QueryClientProvider>
    </ApiProvider>,
  );
}
const run = (state: string, more: Partial<WatchProgress>, stopReason: string | null = null) =>
  renderToStaticMarkup(
    <RunWatchProgress
      run={
        { state, stopReason, watch: {}, watchProgress: progress(more) } as unknown as InspectionRun
      }
    />,
  );

describe('멈춘 감시가 가진 사진', () => {
  it('운영 현황은 도는 감시의 사진과 합해 세고 멈춘 감시의 몫을 따로 말한다', () => {
    const html = render([
      { state: 'running', watchProgress: progress({ unjudged: 2 }) },
      { state: 'stopped', watchProgress: progress(waiting) },
    ]);
    expect(html).toContain(M.summary(1, 5, 4));
    expect(html).toContain(`${M.stoppedTitle} · 입고 1`);
    expect(html).toContain(M.stoppedWaiting(4));
    expect(html).toContain(` · ${M.stopped}`);
    expect(html).not.toContain(M.summary(0, 0));
  });

  it('가진 사진이 없는 멈춘 감시는 알리지 않는다', () => {
    const html = render([{ state: 'stopped', watchProgress: progress() }]);
    expect(html).not.toContain(M.stoppedTitle);
    expect(html).toContain(M.summary(0, 0));
  });

  it('검사 화면도 멈춘 검사의 수를 보이고, 끝난 검사와 도는 검사에는 이 알림이 없다', () => {
    const html = run('failed', waiting, 'input_folder_missing');
    expect(html).toContain(M.stoppedTitle);
    expect(html).toContain(M.summary(1, 3, 4));
    expect(run('running', waiting)).not.toContain(M.stoppedTitle);
    expect(run('running', waiting)).toContain(M.summary(1, 3));
    expect(run('cancelled', waiting)).toBe('');
  });

  it('덮어썼는지 알 수 없는 파일이 있으면 유실 0장으로만 말하지 않고, 셀 수 있는 두 방식을 알린다', () => {
    const html = render([{ state: 'running', watchProgress: progress({ lostUnknown: 2 }) }]);
    expect(html).toContain(M.lostUnknown(2));
    expect(html).toContain(M.lostValue(0, 2));
    expect(html).not.toContain(M.lostLink);
    expect(M.lostUnknown(2)).toMatch(/‘이름 바꾸기’나 ‘완료 표시’/);
    expect(run('running', { lost: 1, lostUnknown: 2 })).toContain(M.lost(1));
    expect(run('cancelled', { lostUnknown: 2 })).toContain(M.lostUnknown(2));
    expect(run('running', { lostUnknown: null })).not.toContain('data-watch-lost');
  });

  it('지우지 않고 남긴 사본은 두 화면에서 알리고, 끝난 검사에서도 알린다', () => {
    const kept = { keptCopies: 3 };
    expect(render([{ state: 'running', watchProgress: progress(kept) }])).toContain(
      M.keptCopies(3),
    );
    expect(run('cancelled', kept)).toContain(M.keptCopies(3));
    expect(run('running', { keptCopies: 0 })).not.toContain('data-watch-kept');
  });

  it('판정했으나 결과 폴더에 넣지 못한 사진을 두 화면에서 이름과 결과로 가는 길과 함께 알린다', () => {
    const missing = {
      uncopied: { count: 21, recent: [{ id: 7, name: 'a.png', message: '까닭 문장' }] },
    };
    const all = render([{ state: 'running', watchProgress: progress(missing) }]);
    expect(all).toContain(M.uncopied(21));
    expect(all).toContain(M.uncopiedNames(1, 21));
    expect(all).toContain('까닭 문장');
    expect(all).toMatch(/href="\/p\/p1\/operate\/inspect\/w0"[^>]*>a\.png</);
    const own = renderToStaticMarkup(
      <StaticRouter location="/p/p1/operate/inspect/w0">
        <RunWatchProgress
          run={
            {
              state: 'cancelled',
              watch: {},
              watchProgress: progress(missing),
            } as unknown as InspectionRun
          }
        />
      </StaticRouter>,
    );
    expect(own).toMatch(/href="\/p\/p1\/operate\/inspect\/w0"[^>]*>a\.png</);
    expect(run('running', { uncopied: null })).not.toContain('data-watch-uncopied');
  });

  it('기다리는 사진이 합격했다고 읽히지 않는다', () => {
    expect(M.stoppedTitle + M.stoppedWaiting(4) + M.summary(1, 3, 4)).not.toMatch(
      /합격|정상|양품|이상 없/,
    );
  });
});
