import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import type { Api, Project } from '../../api';
import { ApiProvider } from '../../api/context';
import { opened } from '../../api/release.fixture';
import { keys } from '../../api/hooks';
import { fieldLimit } from '../../messages.evidence';
import { operation, overview as M } from '../../messages.operation';
import { todayFigures as T } from '../../messages.sfAdmin';
import { OperationOverview } from './OperationOverview';

// 저장 장치 안내는 브라우저 구독이 있어야 그려진다. 이 시험의 대상이 아니다.
vi.mock('../StorageReadNotice', () => ({ useStorageReadNotice: () => null }));

const DAY = {
  start: '2026-12-23T15:00:00Z',
  end: '2026-12-24T15:00:00Z',
  now: '2026-12-24T03:00:00Z',
  day: '2026-12-24',
  timeZone: 'Asia/Seoul',
  legacy: false,
};
const project = {
  id: 'p1',
  name: '점검',
  task: 'classification',
  latestModelId: 'm1',
  activeModelId: null,
} as unknown as Project;

/** 서버에서 읽은 값을 미리 넣고 한 번 그린다. 정적 렌더링은 요청을 보내지 않는다. */
function render({
  active = null as string | null,
  limit = '',
  open = false,
  trainingHold = '',
  trial = 0,
  inspected = 0,
  alert = false,
  background = false,
  unreadable = [] as string[],
  unreadableLines = [] as string[],
} = {}) {
  const cache = new QueryClient();
  if (limit)
    cache.setQueryData(['results', 'p1', 'routing-forecast', 'm1'], {
      modelId: 'm1',
      held: true,
      progress: { conditions: [{ key: 'training_basis', state: 'blocked', reason: limit }] },
    });
  cache.setQueryData(['operation-day', 'p1'], DAY);
  cache.setQueryData(keys.models('p1'), {
    items: [{ id: 'm1', projectId: 'p1', createdAt: DAY.now }],
    activeModelId: active,
  });
  cache.setQueryData(['operations-status', 'p1'], {
    activeModelId: active,
    ...(limit ? { passCriterion: { minimumDefects: 30, rule: 'held' } } : {}),
    trainingHold,
    failedAlerts: [],
    backgroundFailures: background
      ? [
          { step: '메일 통보 기록', since: DAY.start, cause: '기록 파일에 쓸 수 없습니다.' },
          { step: '운영 변화 감지', since: DAY.now, cause: '저장 공간이 부족합니다.' },
        ]
      : [],
    storageIssues: alert ? ['backup_failed'] : [],
    lineKeys: [],
    watches: [],
    lineCommissioning: { keyName: null, expiresAt: 1_798_000_000 },
  });
  cache.setQueryData(['decisions', 'p1', 'today', DAY.start, DAY.end, DAY.timeZone], {
    counts: {
      inspected,
      pass: inspected,
      fail: 0,
      sorted: 0,
      waiting: 0,
      confirmed: 0,
      trial,
      lineLast: null,
      lastByRun: new Map(),
      unreadable,
      unreadableLines,
      unreadableFailed: unreadableLines,
    },
    day: DAY.day,
    timeZone: DAY.timeZone,
    legacy: false,
    capped: false,
    excluded: false,
    read: inspected + trial,
  });
  const api = { site: {}, capabilities: {} } as unknown as Api;
  const page = (
    <ApiProvider api={api}>
      <QueryClientProvider client={cache}>
        <StaticRouter location="/p/p1/operate">
          <OperationOverview project={{ ...project, task: 'goodbad', activeModelId: active }} />
        </StaticRouter>
      </QueryClientProvider>
    </ApiProvider>
  );
  return renderToStaticMarkup(open ? opened(page) : page);
}

describe('운영 현황', () => {
  it('실패한 작업 두 건을 한 알림에 모으고 다시 성공하면 알리지 않는다', () => {
    const html = render({ background: true });
    expect(html.split(M.backgroundFailures.title)).toHaveLength(2);
    expect(html).toContain('메일 통보 기록');
    expect(html).toContain('운영 변화 감지');
    expect(html).toContain('기록 파일에 쓸 수 없습니다.');
    expect(render()).not.toContain(M.backgroundFailures.title);
  });

  it.each([
    ['normal_label_changed', '현재 양품 이름표를 양품으로 배우지 못했습니다'],
    ['label_added_after_training', '학습에 없던 불량 이름표가 붙은 사진이 있어'],
  ])('운영 모델의 보류 사유와 다시 학습할 방법을 표시한다 (%s)', (trainingHold, note) => {
    const html = render({ active: 'm1', trainingHold });
    expect(html).toContain(note);
    expect(html).toContain('다시 학습하십시오.');
  });

  it.each([
    ['no_field_gate', '이 운영 모델에는 자동 합격에 쓸 합격 기준이 없습니다.'],
    ['no_training_pass_cutoff', '학습할 때 합격 기준을 정하지 못한 모델입니다.'],
    ['trained_from_nothing', '사전 학습 파일 없이 만든 모델이라 합격 기준이 없습니다.'],
    ['model_without_pass_cutoff', '합격 기준을 정하지 않는 종류의 모델입니다.'],
    ['more_than_two_labels', '이름표 3개 이상으로 학습한 모델에는 합격 기준이 없습니다.'],
  ])('자동 합격을 열지 않는 버전은 까닭만 말하고 그 길을 권하지 않는다 (%s)', (limit, note) => {
    const html = render({ active: 'm1', limit });
    expect(html).toContain(note);
    expect(html).not.toMatch(/빠른 분류|다시 학습하십시오/);
    expect(fieldLimit(limit, false)).not.toMatch(/빠른 분류|학습하십시오/);
  });

  it.each([
    ['no_field_gate', '이 운영 모델에는 자동 합격에 쓸 합격 기준이 없습니다'],
    ['more_than_two_labels', '이름표 3개 이상으로 학습한 모델에는 합격 기준이 없습니다'],
  ])(
    '현장 확인으로 풀리지 않는 사유는 현황이 한 번 알리고, 기준은 연 버전에서만 되풀이한다 (%s)',
    (limit, note) => {
      const html = render({ active: 'm1', limit });
      expect(html.split(note)).toHaveLength(2);
      const offered = render({ active: 'm1', limit, open: true });
      expect(offered.split(note)).toHaveLength(3);
      expect(offered).toContain('합격 기준은 ‘빠른 분류’ 모델만 학습하면서 정합니다.');
    },
  );

  it('일부를 읽지 못한 라인 불합격은 결정 번호로 찾습니다', () => {
    const html = render({
      active: 'm1',
      inspected: 1,
      unreadable: ['line-7'],
      unreadableLines: ['line-7'],
    });
    expect(html).toContain('불합격 판정은 불합격으로 셌습니다');
    expect(html).toContain('href="/p/p1/operate/records?field=decision&amp;q=line-7"');
    expect(html).not.toContain('inspect/line');
  });

  it('오늘 읽지 못한 판정은 짧은 검사 번호와 사진 번호를 보이고 전체 번호로 연결합니다', () => {
    const run = 'abcdef0123456789abcdef0123456789';
    const html = render({ active: 'm1', inspected: 2, unreadable: [`${run}-7`, `${run}-12`] });
    for (const photo of [7, 12]) {
      expect(html).toContain(`<span title="${run}-${photo}">abcdef-${photo}</span>`);
    }
    expect(html).toContain(`href="/p/p1/operate/inspect/${run}"`);
  });

  it('알림으로 상태가 보일 때 운영 모델을 지정하지 않았음을 표시합니다', () => {
    const html = render({ alert: true });
    expect(html).toContain(M.alerts.storage.backup_failed);
    expect(html).toContain(`<dt>${M.state.model}</dt><dd><b>지정하지 않음</b>`);
    expect(html).toContain(M.noOperating.title);
  });

  it('운영 모델이 없다는 안내가 다른 운영 알림보다 먼저 나옵니다', () => {
    const html = render();
    const missing = html.indexOf(M.noOperating.title);
    const other = html.indexOf(M.lineCommissioning.title);
    expect(missing).toBeGreaterThan(-1);
    expect(other).toBeGreaterThan(-1);
    expect(missing).toBeLessThan(other);
    expect(render({ active: 'm1' })).not.toContain(M.noOperating.title);
  });

  it('비운영 검사만 한 날은 운영 검사 0장과 비운영 검사 30장을 나란히 셉니다', () => {
    const html = render({ active: 'm1', trial: 30 });
    expect(html).toContain(
      `<div><b>0장</b><span>${T.operating}</span></div><div><b>30장</b><span>${T.trial}</span></div>`,
    );
    expect(html).toContain(T.apart);
    // 비운영 검사가 없으면 칸과 설명을 더하지 않는다.
    const plain = render({ active: 'm1', inspected: 3 });
    expect(plain).toContain(`<div><b>3장</b><span>${T.operating}</span></div>`);
    expect(plain).not.toContain(T.trial);
  });
});

it('라인 재검의 범위와 복구 절차, 양품 확신도 기준을 구체적으로 표시한다', () => {
  expect(M.todo.line(6)).toBe('라인 재검 기록 전체 6건');
  expect(M.todo.linePhotos(5)).toBe('라인 재검 5장');
  expect(M.passCopy.unread(null)).toContain('관리자 안내 → 백업과 다른 경로·서버로 복구');
  expect(operation.dialog.passCutoff('100%')).toContain(
    '100%는 합격 후보가 되기 위한 최소 양품 확신도',
  );
  expect(operation.dialog.passCutoff('100%')).toContain('합격 후보도 사람이 확인합니다');
});
