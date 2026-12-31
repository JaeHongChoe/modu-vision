import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { shownAt, WARNING_FIELDS } from '../domain/withdrawal';
import { createHttpApi } from './http';
import type { Api } from './types';
import { WITHDRAWAL_SOURCES, withdrawalBook, withWithdrawals } from './withdrawalWarnings';

const generated = readFileSync(new URL('./generated.ts', import.meta.url), 'utf8');

/** 두 필드를 실을 수 있는 답의 형식 (직접, 또는 items에 담아) */
function carriers() {
  const types = [...generated.matchAll(/^export type (\w+) = \{\n([\s\S]*?)^\};/gm)].map(
    ([, name, body]) => ({ name: name!, body: body! }),
  );
  const named = (test: (body: string) => boolean) =>
    types.filter(({ body }) => test(body)).map(({ name }) => name);
  const direct = named((body) =>
    WARNING_FIELDS.some((f) => new RegExp(`^ {2}${f}\\?`, 'm').test(body)),
  );
  // 한 단계씩 넓힌다: 그 형식을 담은 형식도 경고를 싣는다
  const all = new Set(direct);
  for (let size = 0; size !== all.size;) {
    size = all.size;
    for (const name of named((body) => [...all].some((t) => new RegExp(`\\b${t}\\b`).test(body))))
      if (name !== 'Operations') all.add(name);
  }
  return all;
}
const operations = () => {
  const types = carriers();
  const blocks = generated.matchAll(
    /^ {2}"((?:GET|POST|PUT|DELETE|PATCH) [^"]+)": \{\n([\s\S]*?)^ {2}\};/gm,
  );
  return [...blocks]
    .filter(([, , body]) => {
      // 200번대 답의 형식 (여러 줄에 걸친 것도)
      const answers = body!.matchAll(/^ {6}"2\d\d": ([\s\S]*?);\n(?= {6}"| {4}\})/gm);
      const names = [...answers].flatMap(([, answer]) => answer!.match(/\w+/g) ?? []);
      return names.some((name) => types.has(name));
    })
    .map(([, name]) => name!.replace('/api/v2/projects/{project_id}', ''));
};

const guard = { revision: 1, policyRevision: 'x' };
const at = '/inspections/{jid}';
/** 답을 받는 화면 쪽의 호출 하나씩 */
const CALLS: Record<string, (api: Api) => Promise<unknown>> = {
  [`POST ${at}/photos/{pid}/decision`]: (a) => a.decideInspection('p', 'r', 3, 'NG', guard),
  [`DELETE ${at}/photos/{pid}/decision`]: (a) => a.undoInspection('p', 'r', 3, guard),
  [`POST ${at}/photos/{pid}/settlement`]: (a) =>
    a.settleInspection('p', 'r', 3, 'NG', '사유', guard),
  [`POST ${at}/photos/{pid}/handled`]: (a) => a.closeInspectionRecord('p', 'r', 3, '사유'),
  [`PUT ${at}/photos/{pid}/regions/{index}/decision`]: (a) =>
    a.site!.reviewRegion('p', 'r', 3, 0, 'confirm', 'h', null),
  [`POST ${at}/cancel`]: (a) => a.cancelInspection('p', 'r'),
  [`POST ${at}/watch/{action}`]: (a) => a.site!.controlWatch('p', 'r', 'pause'),
  'PUT /line-decisions/{decision_id}/confirmation': (a) =>
    a.projectAccess!.confirmLine!('p', 'd', { revision: 1, verdict: null }),
  'PUT /line-decisions/{decision_id}/settlement': (a) =>
    a.projectAccess!.settleLine!('p', 'd', { revision: 1, verdict: 'NG', reason: '사유' }),
  'POST /drift/watch/recheck': (a) => a.field!.recheckPasses('p', 'h'),
  'POST /drift/watch/release': (a) => a.field!.releaseHold('p', '사유', 'h'),
  'POST /drift/watch/reference': (a) => a.field!.buildReference('p'),
  [`GET ${at}`]: (a) => a.getInspection('p', 'r'),
  [`GET ${at}/photos`]: (a) => a.listInspectionRows('p', 'r'),
  'GET /operations-status': (a) => a.operationsStatus('p'),
};
/** 화면이 경고를 읽지 않는 답과 그 까닭 */
const NOT_READ: Record<string, string> = {
  'GET /inspections': '서버가 목록에는 경고를 싣지 않는다',
  'GET /drift/watch': '서버가 다시 읽은 변화 감시에는 경고를 싣지 않는다. 운영 현황이 말한다',
  [`GET ${at}/rows`]: '화면은 같은 답을 /photos로 읽는다',
};

const WARNED = { passCopyWarning: '사본이 남았습니다.', correctionWarning: '확인되지 않았습니다.' };
function server(answer: object) {
  const sent: string[] = [];
  const api = withWithdrawals(
    createHttpApi({
      fetch: async (url, init) => {
        sent.push(`${init?.method ?? 'GET'} ${new URL(String(url), 'http://x').pathname}`);
        return new Response(JSON.stringify(answer), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      },
    }),
  );
  return { api, sent, said: () => shownAt(withdrawalBook(api).snapshot(), 'p').sentences };
}

describe('경고를 실을 수 있는 모든 답', () => {
  it('생성된 API 형식에서 두 필드를 실은 답마다 읽는 곳이 있다', () => {
    const found = operations();
    expect(found.length).toBeGreaterThan(10);
    expect(found.sort()).toEqual([...Object.keys(CALLS), ...Object.keys(NOT_READ)].sort());
    expect(WITHDRAWAL_SOURCES).toHaveLength(Object.keys(CALLS).length);
  });

  it.each(Object.entries(CALLS))('%s의 경고를 그대로 남긴다', async (operation, call) => {
    const { api, sent, said } = server({
      ...WARNED,
      items: operation.endsWith('/photos') ? [{ id: 3, ...WARNED }] : [],
    });
    await call(api);
    const [method, path] = operation.split(' ') as [string, string];
    const address = new RegExp(`^${method} .*/projects/p${path.replace(/\{\w+\}/g, '[^/]+')}$`);
    expect(sent.at(-1)).toMatch(address);
    expect(said()).toEqual([WARNED.passCopyWarning, WARNED.correctionWarning]);
  });

  it('읽지 못한 답은 앞의 경고를 거두지 않는다', async () => {
    let status = 200;
    let body: object = WARNED;
    const api = withWithdrawals(
      createHttpApi({ fetch: async () => new Response(JSON.stringify(body), { status }) }),
    );
    const said = () => shownAt(withdrawalBook(api).snapshot(), 'p').sentences;
    await api.operationsStatus('p');
    [status, body] = [503, { code: 'record_file_in_use', message: '사용 중' }];
    await expect(api.operationsStatus('p')).rejects.toThrow();
    expect(said()).toHaveLength(2);
    [status, body] = [200, { stopped: { reason: 'unreadable' } }];
    await api.operationsStatus('p');
    expect(said()).toHaveLength(2);
    body = { ledgerLoss: { hadAddress: true } };
    await api.operationsStatus('p');
    expect(said()).toHaveLength(2);
    body = {};
    await api.operationsStatus('p');
    expect(said()).toEqual([]);
  });

  it('화면이 받는 답과 함수는 그대로다', async () => {
    const { api } = server({ ...WARNED, id: 'r' });
    expect(await api.getInspection('p', 'r')).toEqual({ ...WARNED, id: 'r' });
    expect(api.getInspection).toBe(api.getInspection);
    expect(api.field).toBe(api.field);
    expect(withWithdrawals(api)).toBe(api);
  });
});

describe('사본의 목록', () => {
  const row = { run: 'r', folder: 'out', name: 'a.png', at: '2026-12-31T00:00:00Z' };
  const withdrawn = { ...row, photoId: 1, state: 'waiting', place: '합격', target: '재검' };
  const planned = { ...row, photoId: 2, state: 'waiting', place: '합격', target: null };
  const TEXT = '사본이 남았습니다.';

  /** 답을 하나씩 보내고 사진마다 남은 표시를 본다. */
  function desk() {
    let answer: object = {};
    const api = withWithdrawals(createHttpApi({ fetch: async () => Response.json(answer) }));
    const book = withdrawalBook(api);
    return {
      status: (issues: object, warned = true) => {
        answer = {
          ...(warned && { passCopyWarning: TEXT }),
          passCopyIssues: { missing: 0, next: null, ...issues },
        };
        return api.operationsStatus('p');
      },
      rows: (...ids: number[]) => {
        answer = { items: ids.map((id) => ({ id, passCopyWarning: TEXT })), nextCursor: null };
        return api.listInspectionRows('p', 'r', {});
      },
      decide: (photo: number) => {
        answer = { passCopyWarning: TEXT };
        return api.decideInspection('p', 'r', photo, 'NG', { revision: 1, policyRevision: 'x' });
      },
      marks: () => shownAt(book.snapshot(), 'p/run/r').places.sort(),
    };
  }

  it('합격이 취소된 사본에만 표시하고, 넣었는지 확인되지 않은 사본에는 표시하지 않는다', async () => {
    const d = desk();
    await d.status({ waiting: 2, inPassFolder: 1, items: [withdrawn, planned] });
    expect(d.marks()).toEqual(['photo/1']);
  });

  it('넣었는지 확인되지 않은 사본은 앞서 남은 표시를 붙들지 않는다', async () => {
    const d = desk();
    await d.rows(1, 2);
    await d.decide(2);
    await d.status({ waiting: 2, inPassFolder: 1, items: [withdrawn, planned] });
    expect(d.marks()).toEqual(['photo/1']);
  });

  it.each(['waiting', 'released', 'missing', 'unclear', 'noted'])(
    '다음 쪽이 없는데 %s의 수보다 목록이 짧으면 표시를 거두지 않는다',
    async (state) => {
      const d = desk();
      await d.rows(1);
      await d.decide(2);
      await d.status({ waiting: 0, inPassFolder: 0, items: [], [state]: 1 }, false);
      expect(d.marks()).toEqual(['photo/1', 'photo/2']);
      await d.status({ waiting: 0, inPassFolder: 0, items: [] }, false);
      expect(d.marks()).toEqual([]);
    },
  );
});
