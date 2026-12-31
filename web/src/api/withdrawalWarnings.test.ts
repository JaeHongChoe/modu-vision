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
  const NOTICE = '통보가 확인되지 않았습니다.';

  /** 답을 하나씩 보내고 사진마다 남은 표시를 본다. */
  function desk() {
    let answer: object = {};
    const api = withWithdrawals(createHttpApi({ fetch: async () => Response.json(await answer) }));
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
        answer = { passCopyWarning: TEXT, correctionWarning: NOTICE };
        return api.decideInspection('p', 'r', photo, 'NG', { revision: 1, policyRevision: 'x' });
      },
      marks: () => shownAt(book.snapshot(), 'p/run/r').places.sort(),
      notices: () => shownAt(book.snapshot(), 'p').sentences.includes(NOTICE),
      count: () => book.copies('p'),
      recount: () => book.recount('p'),
      unsettled: () => book.unsettled('p'),
      /** 물은 뒤 답을 손으로 보내는 사진 목록 */
      lateRows: (...ids: number[]) => {
        let send = () => {};
        answer = new Promise<object>((resolve) => {
          send = () =>
            resolve({ items: ids.map((id) => ({ id, passCopyWarning: TEXT })), nextCursor: null });
        });
        const done = api.listInspectionRows('p', 'r', {});
        return async () => {
          send();
          await done;
        };
      },
      /** 답을 손으로 보내는 운영 현황 */
      late: () => {
        let send: (body: object) => void = () => {};
        answer = new Promise<object>((resolve) => {
          send = resolve;
        });
        const done = api.operationsStatus('p');
        return async (body: object) => {
          send(body);
          await done;
        };
      },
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

  const second = { ...withdrawn, photoId: 2 };
  const issues = (count: number, items: object[]) => ({
    passCopyWarning: TEXT,
    passCopyIssues: { missing: 0, waiting: items.length, inPassFolder: count, items, next: null },
  });

  it.each([
    ['대기의 행이 더 많은', { waiting: 1, inPassFolder: 2, items: [withdrawn, second] }],
    ['합격 폴더의 행이 더 많은', { waiting: 2, inPassFolder: 1, items: [withdrawn, second] }],
    ['합격 폴더의 행이 더 적은', { waiting: 1, inPassFolder: 2, items: [withdrawn] }],
    [
      '폴더가 달라진 사본의 수가 다른',
      { waiting: 1, inPassFolder: 1, folderChanged: 1, items: [withdrawn] },
    ],
    [
      '다음 쪽이 있는데 행이 더 많은',
      { waiting: 1, inPassFolder: 1, items: [withdrawn, second], next: 20 },
    ],
  ])('%s 답은 어떤 표시도 거두지 않고 그 수도 보이지 않는다', async (_, data) => {
    const d = desk();
    await d.rows(4);
    await d.decide(3);
    await d.status(data);
    expect(d.marks()).toEqual(expect.arrayContaining(['photo/3', 'photo/4']));
    expect([d.notices(), d.count()]).toEqual([true, null]);
  });

  it.each([
    ['다음 쪽', { next: undefined }],
    ['찾지 못한 사본의 수', { missing: undefined }],
    ['대기 사본의 수', { waiting: undefined }],
  ])('반드시 실어야 하는 값을 빠뜨린 답은 맞지 않는 답이다: %s', async (_, lacking) => {
    const d = desk();
    await d.rows(4);
    await d.decide(3);
    const right = { waiting: 1, inPassFolder: 1, items: [withdrawn] };
    await d.status({ ...right, ...lacking });
    expect([d.count(), d.notices(), d.marks()]).toEqual([
      null,
      true,
      ['photo/1', 'photo/3', 'photo/4'],
    ]);
    await d.status({ ...right, ...lacking });
    expect(d.unsettled()).toBe(true);
    await d.status(right);
    expect([d.count(), d.unsettled(), d.marks()]).toEqual([1, false, ['photo/1']]);
  });

  it('빠뜨려도 되는 수가 없는 답은 나머지로 표시를 거둔다', async () => {
    const d = desk();
    await d.decide(3);
    // released와 folderChanged 따위를 싣지 않았고, 합격 폴더의 수도 없으므로 개수는 말하지 않는다.
    await d.status({ waiting: 1, items: [withdrawn] });
    expect([d.count(), d.unsettled(), d.marks()]).toEqual([0, false, ['photo/1']]);
  });

  it('목록에 다음 쪽이 있는 답은 수를 보이고, 쓰기의 사본 표시만 남긴다', async () => {
    const d = desk();
    const items = Array.from({ length: 20 }, (_, i) => ({ ...withdrawn, photoId: i + 101 }));
    await d.decide(1);
    await d.status({ waiting: 21, inPassFolder: 21, items, next: 20 });
    expect([d.count(), d.recount(), d.notices()]).toEqual([21, 0, false]);
    expect(d.marks()).toContain('photo/1');
    await d.rows(2);
    await d.status({ waiting: 0, missing: 21, inPassFolder: 0, items: [], next: 20 }, false);
    expect([d.count(), d.marks()]).toEqual([0, ['photo/1']]);
  });

  it('맞지 않는 답이 잇달아 와도 다시 물을 까닭은 하나이고, 맞는 답이 수와 표시를 바로잡는다', async () => {
    const d = desk();
    await d.status({ waiting: 2, inPassFolder: 2, items: [withdrawn, second] });
    expect([d.count(), d.recount(), d.unsettled()]).toEqual([2, 0, false]);
    await d.status({ waiting: 2, inPassFolder: 1, items: [withdrawn, second] });
    const why = d.recount();
    expect(why).toBeGreaterThan(0);
    expect([d.count(), d.unsettled()]).toEqual([null, false]);
    for (let i = 0; i < 2; i++) {
      await d.status({ waiting: 0, inPassFolder: 1, items: [withdrawn] });
      expect([d.count(), d.recount(), d.unsettled()]).toEqual([null, why, true]);
      expect(d.marks()).toEqual(['photo/1', 'photo/2']);
    }
    await d.status({ waiting: 1, inPassFolder: 1, items: [withdrawn] });
    expect([d.count(), d.recount(), d.unsettled()]).toEqual([1, 0, false]);
    expect(d.marks()).toEqual(['photo/1']);
  });

  it('수를 물은 뒤에 다시 확인한 다른 사진을 합해 그 수보다 많으면 수를 보이지 않는다', async () => {
    const d = desk();
    await d.status(issues(2, [withdrawn, second]).passCopyIssues);
    const early = d.late();
    await d.rows(1, 2);
    await early(issues(1, [withdrawn]));
    expect(d.count()).toBeNull();
    // 다시 확인한 사진이 답이 말한 사진과 겹치지 않으면, 한 장만 확인해도 합은 둘이다.
    const again = d.late();
    await d.rows(2);
    await again(issues(1, [withdrawn]));
    expect(d.count()).toBeNull();
    await d.status(issues(1, [second]).passCopyIssues);
    expect([d.count(), d.marks()]).toEqual([1, ['photo/2']]);
  });

  it('답보다 먼저 물었으나 그 답을 물은 뒤에 도착한 목록의 사진도 합해 견준다', async () => {
    const d = desk();
    await d.status(issues(2, [withdrawn, second]).passCopyIssues);
    const list = d.lateRows(1, 2);
    const early = d.late();
    await list();
    await early(issues(1, [withdrawn]));
    expect([d.marks(), d.count()]).toEqual([['photo/1', 'photo/2'], null]);
    await d.status(issues(1, [withdrawn]).passCopyIssues);
    expect([d.marks(), d.count()]).toEqual([['photo/1'], 1]);
  });

  it('같은 경고를 목록이 거듭 확인해도 맞는 수를 내리지 않는다', async () => {
    const d = desk();
    await d.status(issues(2, [withdrawn, second]).passCopyIssues);
    for (let i = 0; i < 3; i++) {
      const slow = d.late();
      for (let j = 0; j < 4; j++) {
        await d.rows(1, 2);
        expect([d.count(), d.recount()]).toEqual([2, 0]);
      }
      await slow(issues(2, [withdrawn, second]));
      expect([d.count(), d.recount()]).toEqual([2, 0]);
    }
  });

  it('같은 사진에 취소된 사본과 게시 여부를 모르는 사본이 함께 있으면 표시가 남는다', async () => {
    const d = desk();
    const unclear = { ...row, photoId: 1, state: 'unclear', publication: 'b' };
    await d.rows(1);
    await d.status({ waiting: 1, unclear: 1, inPassFolder: 1, items: [unclear, withdrawn] });
    expect([d.marks(), d.count()]).toEqual([['photo/1'], 1]);
  });

  it.each([
    [{ state: 'missing' }, true],
    [{ state: 'released' }, true],
    [{ state: 'unconfirmed' }, true],
    [{ state: 'waiting', place: null, target: '재검', folderChanged: true }, true],
    [{ state: 'waiting', place: '재검', target: '불합격' }, true],
    [{ state: 'found', place: '합격', target: null, finding: 1 }, true],
    [{ state: 'found', place: '재검', target: null, finding: 1 }, false],
    [{ state: 'elsewhere', place: '재검', target: '합격', finding: 1 }, false],
    [{ state: 'waiting', place: '재검', target: '합격' }, false],
    [{ state: 'waiting', place: '합격', target: null }, false],
  ])('목록의 행 %j이 방금 취소한 사진의 표시를 붙드는가: %s', async (item, holds) => {
    const d = desk();
    await d.decide(1);
    const { state, folderChanged } = item as { state: string; folderChanged?: boolean };
    await d.status(
      {
        waiting: 0,
        inPassFolder: 0,
        folderChanged: folderChanged ? 1 : 0,
        [state]: 1,
        items: [{ ...row, photoId: 1, ...item }],
      },
      false,
    );
    expect(d.marks()).toEqual(holds ? ['photo/1'] : []);
    // 읽은 표시는 합격 폴더에 남은 취소 사본만 붙든다.
    const read = desk();
    await read.rows(1);
    await read.status(
      {
        waiting: 0,
        folderChanged: folderChanged ? 1 : 0,
        [state]: 1,
        items: [{ ...row, photoId: 1, ...item }],
      },
      false,
    );
    expect(read.marks()).toEqual([]);
  });
});
