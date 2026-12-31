import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import { ApiProvider, type Api } from '../../api';
import { opened } from '../../api/release.fixture';
import type { LineResponseGap } from '../../api/generated';
import type { LineResponse, LineResponseCounts } from '../../api/lineResponse';
import { LineResponseLink, LineResponseView } from './LineResponseScreen';

const counts = (over: Partial<LineResponseCounts>): LineResponseCounts => ({
  requests: 0,
  judged: 0,
  late: 0,
  busy: 0,
  timeout: 0,
  resent: 0,
  limited: 0,
  failed: 0,
  timed: 0,
  medianMs: null,
  p95Ms: null,
  maxMs: null,
  spacingMs: null,
  ...over,
});
const base: LineResponse = {
  state: 'ready',
  hours: 24,
  start: '2026-12-21T00:00:00Z',
  end: '2026-12-22T00:00:00Z',
  timeZone: 'Asia/Seoul',
  assumedSeconds: 5,
  withoutDeadline: 0,
  retentionDays: 30,
  retentionRows: 100_000,
  minimumMedian: 5,
  minimumP95: 20,
  keyLimitPerMinute: 120,
  incomplete: [],
  commissioning: 0,
  totals: null,
  lines: [],
};
const gap = (
  reason: LineResponseGap['reason'],
  start = '2026-12-21T00:00:00Z',
  end = '2026-12-21T00:00:30Z',
) => ({ start, end, reason });
const show = (over: Partial<LineResponse>) =>
  renderToStaticMarkup(<LineResponseView data={{ ...base, ...over }} />).replace(/<[^>]+>/g, '|');

it('바로 답한 바쁨은 시간에 넣지 않고, 한도 거절과 늦은 판정은 따로 센다', () => {
  const text = show({
    totals: counts({ requests: 10, judged: 2, late: 1, busy: 4, limited: 3, timed: 3, maxMs: 900 }),
  });
  expect(text).toContain('제시간에 판정하지 못한 요청이 있습니다');
  expect(text).toContain('전체 요청 10건 중 2건');
  expect(text).toMatch(/서버가 바빠 재검\|+4건\|+40\.0%/);
  expect(text).toMatch(/요청 한도 초과\|+3건\|+30\.0%/);
  expect(text).toMatch(/늦게 판정\|+1건\|+10\.0%/);
  expect(text).toContain('라인 키를 더 발급해도 동시에 판정하는 장수는 늘지 않습니다');
  expect(text).toMatch(/표본 부족\|+중앙값\|+판정 5건부터 표시 \(현재 3건\)/);
  expect(text).toMatch(/900 ms\|+최대/);
});

it('판정이 하나도 없으면 시간은 0이 아니라 측정 안 됨이다', () => {
  const text = show({ totals: counts({ requests: 3, busy: 3 }) });
  expect(text).toMatch(/측정 안 됨\|+최대/);
  expect(text).not.toContain('0 ms');
});

it('간격이 라인 키의 1분 한도에 들어가지 않는 라인만 경고한다', () => {
  const totals = counts({ requests: 2, judged: 2, timed: 2 });
  const line = (keyId: string, cycleMs: number | null) => ({
    ...totals,
    keyId,
    keyName: keyId,
    cycleMs,
  });
  const text = show({ totals, lines: [line('빠름', 400), line('맞음', 500), line('짧음', null)] });
  expect(text).toContain('빠름: 가장 바쁜 구간의 평균 요청 간격이 400 ms입니다.');
  expect(text).toContain('1분에 150건이 되어 라인 키 하나의 한도 120건에 들어가지 않습니다');
  expect(text).not.toContain('맞음: ');
  expect(text).not.toContain('짧음: ');
  expect(show({ totals, lines: [line('하나', 400)] })).toContain('하나: 가장 바쁜');
});

it('겹친 요청이 기다렸을 때를 추정한 값은 어디에도 없다', () => {
  const text = show({ totals: counts({ requests: 9, judged: 1, busy: 8, timed: 1, maxMs: 300 }) });
  expect(text).toMatch(/서버가 바빠 재검\|+8건/);
  expect(text).not.toMatch(/추정|기다렸다면/);
});

it('기한을 보내지 않은 요청이 있을 때만 가정한 기한을 밝힌다', () => {
  const totals = counts({ requests: 3, judged: 3, timed: 3 });
  expect(show({ totals })).not.toContain('가정');
  expect(show({ totals, withoutDeadline: 2, assumedSeconds: 1.5 })).toContain(
    '기한이 없는 판정 2건은 1.5초로 가정',
  );
});

const REASONS = ['start', 'expired', 'unwritten', 'cut', 'stopped', 'clock', 'writing'] as const;

it('기록이 빠졌을 수 있으면 비율도 전체 수도 전부 제시간이라는 말도 없이 언제 왜인지 적는다', () => {
  const totals = counts({ requests: 9, judged: 9, timed: 9, maxMs: 10 });
  const line = { ...totals, keyId: 'a', keyName: '첫째', cycleMs: null };
  const lines = [line, { ...line, keyId: 'b', keyName: '둘째' }];
  const whole = show({ totals, lines });
  expect(whole).toContain('모든 요청을 제시간에 판정했습니다');
  expect(whole).toContain('100.0%');
  expect(whole).not.toContain('완전하지 않아');
  const said = REASONS.map((reason) => {
    // 서버는 전체 수를 비워 보낸다. 수가 있더라도 화면은 쓰지 않는다.
    for (const requests of [null, 9]) {
      const text = show({
        totals: { ...totals, requests },
        lines: lines.map((row) => ({ ...row, requests })),
        incomplete: [gap(reason)],
      });
      expect(text).not.toMatch(/모든 요청을 제시간에|\d%|전체 요청 (중|\d)|\|요청\|/);
      expect(text).toContain('모두 제시간에 판정했는지 알 수 없습니다');
      expect(text).toContain('비율과 전체 수를 보이지 않습니다');
      expect(text).toContain('제시간에 판정 · 기록된 요청 9건');
      if (requests === null) return text.slice(0, text.indexOf('기록이 완전하지 않아 모두'));
    }
    return '';
  });
  expect(new Set(said).size).toBe(REASONS.length);
});

it('빠졌을 수 있는 구간은 사유마다 묶고, 많으면 나머지 수를 적는다', () => {
  const many = [0, 1, 2, 3, 4].map((i) =>
    gap('cut', `2026-12-21T0${i}:00:00Z`, `2026-12-21T0${i}:01:00Z`),
  );
  const text = show({
    totals: counts({ requests: null, judged: 1, busy: 3, timed: 1 }),
    incomplete: [gap('stopped', '2026-12-21T10:00:00Z', '2026-12-21T11:00:00Z'), ...many],
  });
  expect(text.match(/끊긴 요청이 있습니다/g)).toHaveLength(1);
  expect(text).toContain('외 2곳');
  expect(text).toMatch(/19:00.* ~ .*20:00/);
  expect(text).toMatch(/기록된 요청만 보면 \|?가장 많은 원인은 겹친 요청입니다/);
});

it('기록이 없음, 기간에 없음, 기록이 완전하지 않음을 구분해 말한다', () => {
  const unused = show({ state: 'none', incomplete: [gap('start')] });
  expect(unused).toContain('아직 기록한 라인 요청이 없습니다');
  expect(unused).not.toContain('완전하지 않아');
  expect(show({ state: 'empty' })).toContain('이 기간에 라인 요청이 없습니다');
  for (const over of [
    { state: 'empty', incomplete: [gap('unwritten')] },
    { state: 'empty', incomplete: [gap('start')] },
    { state: 'none', incomplete: [gap('unwritten')] },
  ] as const) {
    const lost = show({ ...over, incomplete: [...over.incomplete] });
    expect(lost).toContain('받은 요청이 없었다고 말할 수 없습니다');
    expect(lost).not.toContain('이 기간에 라인 요청이 없습니다');
  }
});

it('서버가 제공할 때만 화면으로 잇는다', () => {
  const link = (api: Partial<Api>) =>
    renderToStaticMarkup(
      opened(
        <StaticRouter location="/">
          <ApiProvider api={api as Api}>
            <LineResponseLink projectId="p" />
          </ApiProvider>
        </StaticRouter>,
      ),
    );
  expect(link({ lineResponse: {} as Api['lineResponse'] })).toContain(
    'href="/p/p/operate/line-response"',
  );
  expect(link({})).toBe('');
  // 나가는 값(라인 연동 없음)에서는 서버가 제공해도 잇지 않는다
  expect(
    renderToStaticMarkup(
      <StaticRouter location="/">
        <ApiProvider api={{ lineResponse: {} } as unknown as Api}>
          <LineResponseLink projectId="p" />
        </ApiProvider>
      </StaticRouter>,
    ),
  ).toBe('');
});

it('기록하지 못한 요청이 있으면 전부 제시간에 판정했다고 단정하지 않는다', () => {
  const text = show({
    incomplete: [gap('unwritten')],
    totals: counts({ requests: 1, judged: 1, timed: 1, maxMs: 10 }),
  });
  expect(text).not.toContain('모든 요청을 제시간에 판정했습니다');
});

it('라인마다 늦은 판정, 기한 초과, 실패, 재전송을 구별할 수 있다', () => {
  const text = show({
    totals: counts({ requests: 10, late: 1, timeout: 2, failed: 3, resent: 4, timed: 1 }),
    lines: [
      {
        ...counts({ requests: 3, late: 1, timeout: 2, timed: 1 }),
        keyId: 'a',
        keyName: '첫째',
        cycleMs: null,
      },
      {
        ...counts({ requests: 7, failed: 3, resent: 4 }),
        keyId: 'b',
        keyName: '둘째',
        cycleMs: null,
      },
    ],
  });
  const table = text.slice(text.indexOf('라인별 결과'));
  expect(table.slice(0, table.indexOf('첫째'))).toMatch(
    /늦게 판정.*기한 초과.*처리 실패·거절.*재전송/,
  );
});

it('반올림 때문에 한도와 같은 수치를 한도 초과라고 안내하지 않는다', () => {
  const totals = counts({ requests: 63, judged: 63, timed: 63 });
  const text = show({
    totals,
    lines: [{ ...totals, keyId: 'a', keyName: '첫째', cycleMs: 499.9 }],
  });
  expect(text).not.toContain('1분에 120건이 되어 라인 키 하나의 한도 120건에 들어가지 않습니다');
  expect(text).toContain('499.9 ms입니다. 이 간격이 이어지면 1분에 120.1건이 되어');
});

it('비율을 반올림해 합이 100%와 다르면 그 이유를 알린다', () => {
  const text = show({
    totals: counts({ requests: 3, judged: 1, busy: 1, limited: 1, timed: 1 }),
  });
  const results = text.slice(text.indexOf('요청 결과'), text.indexOf('판정한 요청의 응답 시간'));
  const thirds = results.match(/33\.3%/g) ?? [];
  expect(thirds.length !== 3 || text.includes('반올림')).toBe(true);
});

it('기간 첫 30초의 기록이 사라졌으면 전부 제시간이라고 표시하지 않는다', () => {
  const text = show({
    incomplete: [gap('expired')],
    totals: counts({ requests: 2, judged: 2, timed: 2 }),
  });
  expect(text).not.toMatch(/모든 요청을 제시간에|100(\.0)?%/);
});

it('쓰지 못한 수를 모르면 관측된 수를 전체 요청 수로 단정하지 않는다', () => {
  const text = show({
    incomplete: [gap('writing')],
    totals: counts({ requests: 2, judged: 2, timed: 2 }),
  });
  expect(text).not.toContain('전체 요청 2건 중 2건');
});
