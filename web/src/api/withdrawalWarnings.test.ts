import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { place, shownAt, WARNING_FIELDS } from '../domain/withdrawal';
import { servedCopies, servedStatus } from '../testCopies';
import { createHttpApi } from './http';
import type { Api } from './types';
import {
  firstLists,
  followed,
  listsOf,
  remaining,
  WITHDRAWAL_SOURCES,
  withdrawalBook,
  withWithdrawals,
} from './withdrawalWarnings';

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
  'GET /inspections': (a) => a.listInspections('p'),
  [`GET ${at}`]: (a) => a.getInspection('p', 'r'),
  [`GET ${at}/photos`]: (a) => a.listInspectionRows('p', 'r'),
  'GET /operations-status': (a) => a.operationsStatus('p'),
};
/** 화면이 경고를 읽지 않는 답과 그 까닭 */
const NOT_READ: Record<string, string> = {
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
    // 사본의 다음 목록은 경고를 싣지 않고 앞 목록에 이어지기만 한다.
    const warned = WITHDRAWAL_SOURCES.filter((source) => !('follows' in source));
    expect(warned).toHaveLength(Object.keys(CALLS).length);
  });

  it.each(Object.entries(CALLS))('%s의 경고를 그대로 남긴다', async (operation, call) => {
    const { api, sent, said } = server({
      ...WARNED,
      items:
        operation === 'GET /inspections'
          ? [{ id: 'r', ...WARNED }]
          : operation.endsWith('/photos')
            ? [{ id: 3, ...WARNED }]
            : [],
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
  const waiting = { ...row, state: 'waiting', place: '합격' };
  const withdrawn = { ...waiting, photoId: 1, target: '재검', inPassFolder: true };
  const planned = { ...waiting, photoId: 2, target: null, inPassFolder: false };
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
          passCopyIssues: servedCopies({ missing: 0, next: null, ...issues }),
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
      inPass: () => book.inPassFolder('p'),
      lines: () => shownAt(book.snapshot(), place.lines('p')).sentences,
      line: async () => book.acted(place.line('p', 'd'), { passCopyWarning: TEXT }),
      recount: () => book.recount('p'),
      unsettled: () => book.unsettled('p'),
      firstListOnly: () => book.firstListOnly('p'),
      /** 다음 목록을 읽는다 */
      follow: (issues: object, offset = 20) => {
        answer = servedCopies({ missing: 0, next: null, ...issues });
        return api.listPassCopies('p', offset);
      },
      async refresh(issues: object) {
        const prior = listsOf(book, 'p')!;
        const start = firstLists(prior.first);
        answer = servedCopies({ missing: 0, next: null, ...issues });
        const page = await api.listPassCopies('p', start.next!);
        book.refreshed('p', prior, followed(start, page));
      },
      replacing: () => !!listsOf(book, 'p')?.replacing,
      limit: () => book.listLimit('p'),
      stale: () => book.listsStale('p'),
      read: () => listsOf(book, 'p')!.rows.length,
      rest: () => remaining(listsOf(book, 'p')!, book.listsStale('p')),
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
          send(servedStatus(body));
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
    ['경고를 띄우는 사본의 수', { warnsPhoto: undefined }],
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
    // released 따위를 싣지 않았고, 합격 폴더의 수가 없으면 0이다.
    await d.status({ waiting: 0, missing: 1, items: [{ ...row, photoId: 1, state: 'missing' }] });
    expect([d.count(), d.unsettled(), d.marks()]).toEqual([0, false, ['photo/1']]);
  });

  it('목록에 다음 쪽이 있는 답은 수를 보이고, 쓴 것이든 읽은 것이든 사본의 표시를 남긴다', async () => {
    const d = desk();
    const items = Array.from({ length: 20 }, (_, i) => ({ ...withdrawn, photoId: i + 101 }));
    await d.decide(1);
    await d.status({ waiting: 21, inPassFolder: 21, items, next: 20 });
    expect([d.count(), d.recount(), d.notices()]).toEqual([21, 0, false]);
    expect(d.marks()).toContain('photo/1');
    await d.rows(2);
    await d.status({ waiting: 0, missing: 21, inPassFolder: 0, items: [], next: 20 }, false);
    expect([d.count(), d.marks()]).toEqual([0, expect.arrayContaining(['photo/1', 'photo/2'])]);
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
    [
      {
        state: 'waiting',
        place: null,
        target: '재검',
        folderChanged: true,
        inPassFolder: true,
        warnsPhoto: true,
      },
      true,
    ],
    // 합격 폴더에 들어간 적이 없는 재검 사본
    [
      {
        state: 'waiting',
        place: null,
        target: '불합격',
        folderChanged: true,
        inPassFolder: false,
        warnsPhoto: false,
      },
      false,
    ],
    // 합격 폴더를 떠났다고 확인된 사본은 옮길 일이 남았어도 표시를 붙들지 않는다.
    [{ state: 'waiting', place: '재검', target: '불합격' }, false],
    [{ state: 'waiting', place: null, target: '합격', folderChanged: true }, false],
    [{ state: 'found', place: '합격', target: null, finding: 1 }, true],
    [{ state: 'found', place: '재검', target: null, finding: 1 }, false],
    [{ state: 'elsewhere', place: '재검', target: '합격', finding: 1 }, false],
    [{ state: 'waiting', place: '재검', target: '합격' }, false],
    [{ state: 'waiting', place: '합격', target: null }, false],
  ])('목록의 행 %j이 방금 취소한 사진의 표시를 붙드는가: %s', async (item, holds) => {
    const d = desk();
    await d.decide(1);
    const { state, folderChanged } = item as { state: string; folderChanged?: boolean };
    const page = {
      waiting: 0,
      folderChanged: folderChanged ? 1 : 0,
      [state]: 1,
      items: [{ ...row, photoId: 1, ...item }],
    };
    await d.status(page, holds);
    expect(d.marks()).toEqual(holds ? ['photo/1'] : []);
    const read = desk();
    await read.rows(1);
    await read.status(page, holds);
    expect(read.marks()).toEqual(holds ? ['photo/1'] : []);
  });

  const others = (from: number, length: number, over: object = {}) =>
    Array.from({ length }, (_, i) => ({ ...withdrawn, photoId: from + i, ...over }));
  const NONE = { released: 0, unconfirmed: 0, found: 0, folderChanged: 0 };
  const plans = (length: number) => others(200, length, { target: null, inPassFolder: false });

  it('W13 21건 가운데 20건만 싣고 다음 쪽을 알리지 않은 답은 중지된 프로젝트가 아니어도 21번의 두 표시를 거두지 않는다', async () => {
    const d = desk();
    await d.decide(21);
    const items = others(1, 20);
    await d.status({ waiting: 21, inPassFolder: 21, items });
    // 사본의 표시는 종류가 정해지지 않은 것만으로도 남는다. 통보의 표시는 수와 목록을 견주는 규칙만 지킨다.
    expect([d.marks().includes('photo/21'), d.notices()]).toEqual([true, true]);
    await d.status({ waiting: 20, inPassFolder: 20, items });
    expect([d.marks().includes('photo/21'), d.notices()]).toEqual([false, false]);
  });

  it('이동이 확인되지 않은 사본은 있는 곳이 재검이어도 서버가 센 대로 표시하고 센다', async () => {
    const d = desk();
    const moved = { ...withdrawn, place: '재검', target: '불합격' };
    await d.decide(1);
    await d.status({ waiting: 2, inPassFolder: 2, items: [moved, second] });
    expect([d.count(), d.marks()]).toEqual([2, ['photo/1', 'photo/2']]);
    // 새 창에서도 그 행만으로 표시가 생긴다.
    const other = desk();
    await other.status({ waiting: 1, inPassFolder: 1, items: [moved] });
    expect([other.count(), other.marks()]).toEqual([1, ['photo/1']]);
  });

  it('행이 합격 폴더의 사본인지 말하지 않는 이전 서버의 답은 없다고 읽지 않고 맞지 않는 답으로 본다', async () => {
    const d = desk();
    await d.rows(1);
    await d.decide(3);
    for (const count of [0, 1]) {
      const old = { ...withdrawn, photoId: 9, inPassFolder: undefined };
      const more = { warnsPhoto: undefined, inPassFolder: count, items: [old] };
      await d.status({ waiting: 1, ...more }, count > 0);
      expect([d.count(), d.notices(), d.marks()]).toEqual([null, true, ['photo/1', 'photo/3']]);
    }
    expect(d.unsettled()).toBe(true);
    await d.status({ waiting: 1, inPassFolder: 1, items: [{ ...withdrawn, photoId: 9 }] });
    expect([d.count(), d.unsettled(), d.marks()]).toEqual([1, false, ['photo/9']]);
  });

  it('다음 쪽이 있어도 합격 폴더의 사본이 모두 실린 답은 끝난 사진의 읽은 표시와 쓰기의 표시를 거둔다', async () => {
    const d = desk();
    await d.status({ waiting: 2, inPassFolder: 2, items: [withdrawn, second] });
    await d.decide(3);
    const page = { ...NONE, waiting: 40, next: 20 };
    // 경고를 띄우는 사본이 다음 쪽에 하나 더 있으면 그것이 3번인지 알 수 없다.
    await d.status({
      ...page,
      warnsPhoto: 2,
      inPassFolder: 1,
      items: [withdrawn, ...plans(19)],
    });
    expect(d.marks()).toEqual(['photo/1', 'photo/2', 'photo/3']);
    await d.status({ ...page, inPassFolder: 1, items: [withdrawn, ...plans(19)] });
    expect([d.count(), d.marks()]).toEqual([1, ['photo/1']]);
    await d.decide(3);
    await d.status({ ...page, inPassFolder: 0, items: plans(20) }, false);
    expect([d.count(), d.marks()]).toEqual([0, []]);
  });

  it('목록과 맞출 수 없는 쓰기의 표시는 표시를 붙드는 종류의 수가 모두 0인 답이 거둔다', async () => {
    const d = desk();
    const page = { ...NONE, waiting: 40, items: plans(20), next: 20, inPassFolder: 0 };
    for (const spoiled of [
      { ...page, items: [withdrawn, ...plans(19)], inPassFolder: 1 },
      ...['missing', 'released', 'unconfirmed', 'found', 'folderChanged'].map((kind) => ({
        ...page,
        [kind]: 1,
        inPassFolder: Number(kind !== 'missing'),
      })),
    ]) {
      await d.line();
      await d.status(spoiled, spoiled.inPassFolder > 0);
      expect(d.lines(), JSON.stringify(Object.keys(spoiled))).toEqual([TEXT]);
      await d.status(page, false);
      expect(d.lines()).toEqual([]);
    }
  });

  it('물은 뒤에 도착한 쓰기의 표시는 그 종류가 모두 실린 답도, 끝까지 실은 답도 거두지 않는다', async () => {
    for (const next of [20, null]) {
      const d = desk();
      const page = next
        ? { ...NONE, waiting: 40, next, inPassFolder: 1, items: [withdrawn, ...plans(19)] }
        : { waiting: 1, next, inPassFolder: 1, items: [withdrawn] };
      const early = d.late();
      await d.decide(3);
      await d.line();
      await early({ passCopyWarning: TEXT, passCopyIssues: { missing: 0, ...page } });
      expect([d.marks(), d.count()]).toEqual([['photo/1', 'photo/3'], null]);
      expect(d.lines()).toEqual([TEXT]);
      await d.status(page);
      expect([d.marks(), d.count()]).toEqual([['photo/1'], 1]);
    }
  });

  it.each(['missing', 'released', 'unconfirmed', 'found', 'folderChanged'])(
    '%s도 합격 폴더에 포함되면 제목에 함께 세고 미발견이면 알림에서만 센다',
    async (kind) => {
      const d = desk();
      await d.decide(3);
      const state = kind === 'folderChanged' ? 'waiting' : kind;
      const item = {
        ...second,
        photoId: 3,
        state,
        inPassFolder: kind !== 'missing',
        folderChanged: kind === 'folderChanged',
      };
      const items = [item, withdrawn, ...plans(18)];
      const page = { ...NONE, waiting: 40, inPassFolder: 1, next: 20 };
      const missing = kind === 'missing';
      await d.status({ ...page, [kind]: 1, items, inPassFolder: missing ? 1 : 2 });
      expect([d.count(), d.inPass(), d.recount()]).toEqual([missing ? 0 : 2, missing ? 1 : 2, 0]);
      expect(d.marks()).toEqual(['photo/1', 'photo/3']);
      await d.status({ ...page, items: [withdrawn, ...plans(19)] });
      expect([d.count(), d.marks()]).toEqual([1, ['photo/1']]);
    },
  );

  it('남는 한계: 합격 폴더의 사본이 20건을 넘으면 끝난 사진의 표시가 남고, 표시가 수보다 많으면 수를 말하지 않는다', async () => {
    const d = desk();
    await d.rows(1, 2);
    const items = others(101, 20);
    await d.status({ waiting: 22, inPassFolder: 22, items, next: 20 });
    expect([d.count(), d.marks().length]).toEqual([22, 22]);
    // 1번이 끝났으나 답은 1번과 2번 가운데 누구인지 말하지 않는다.
    await d.status({ waiting: 21, inPassFolder: 21, items, next: 20 });
    const why = d.recount();
    expect([d.count(), d.marks().length, d.unsettled()]).toEqual([null, 22, false]);
    // 처음 의심한 뒤에는 바로 다시 묻는다. 그 답도 같으면 다시 물어 알 것이 없다.
    expect(d.firstListOnly()).toBe(false);
    await d.status({ waiting: 21, inPassFolder: 21, items, next: 20 });
    expect([d.count(), d.recount(), d.firstListOnly()]).toEqual([null, why, true]);
    // 그 뒤에 새로 취소한 사진은 다음 답이 센다. 그때까지는 실제로 다시 확인하는 중이다.
    await d.decide(3);
    expect([d.count(), d.firstListOnly()]).toEqual([null, false]);
    await d.status({ waiting: 21, inPassFolder: 21, items, next: 20 });
    expect(d.firstListOnly()).toBe(true);
    // 맞지 않는 답은 첫 목록의 탓이 아니다.
    await d.status({ waiting: 21, inPassFolder: 19, items, next: 20 });
    expect([d.count(), d.firstListOnly()]).toEqual([null, false]);
    // 20건이 되면 모두 실리므로 끝난다.
    await d.status({ waiting: 20, inPassFolder: 20, items });
    expect([d.count(), d.recount(), d.marks().length]).toEqual([20, 0, 20]);
    expect(d.firstListOnly()).toBe(false);
  });

  describe('이어 읽은 목록도 수를 말해도 되는지를 함께 정한다 (WP11, WP14)', () => {
    const first = { waiting: 21, inPassFolder: 21, items: others(101, 20), next: 20 };
    const last = { ...first, items: others(121, 1), next: null };

    it('다음 목록이 있으면 남은 수를 말하고, 모두 읽으면 합계만 말한다', async () => {
      const d = desk();
      await d.status(first);
      expect([d.count(), d.rest(), d.limit()]).toEqual([21, 1, null]);
      await d.follow(last);
      expect([d.count(), d.rest(), d.limit(), d.read()]).toEqual([21, 0, null, 21]);
      // WP25 첫 쪽이 바뀌어도 이미 연 뒷장을 다시 읽을 때까지 지난 행을 둔다.
      await d.status(first);
      expect(d.read()).toBe(21);
      await d.status({ ...first, moved: 1 });
      expect([d.read(), d.rest(), d.replacing()]).toEqual([21, 0, true]);
      await d.refresh(last);
      expect([d.read(), d.rest(), d.replacing()]).toEqual([21, 0, false]);
    });

    it('수를 정할 수 없으면 읽을 목록이 있는지에 따라 까닭을 나누고, 표시는 그대로 둔다', async () => {
      const d = desk();
      await d.rows(1, 2);
      await d.status(first);
      await d.status(first);
      expect([d.count(), d.limit()]).toEqual([null, 'more']);
      const marks = d.marks();
      await d.follow(last);
      expect([d.count(), d.limit(), d.marks()]).toEqual([null, 'every', marks]);
      await d.status(first);
      expect([d.count(), d.limit(), d.read()]).toEqual([null, 'every', 21]);
      // 이어 읽은 답이 맞지 않으면 다시 묻는 중이므로 까닭도 말하지 않는다.
      await d.status({ ...first, moved: 1 });
      expect([d.limit(), d.replacing()]).toEqual([null, true]);
      await d.refresh({ ...last, items: [] });
      expect([d.limit(), d.stale()]).toEqual([null, true]);
      await d.status(first);
      expect(d.limit()).toBe('more');
      // 새 취소는 다시 묻는 중이다.
      await d.decide(3);
      expect(d.limit()).toBeNull();
    });

    it.each([
      ['합계가 줄고 비었다', { waiting: 20, inPassFolder: 20, items: [], next: null }],
      ['비었는데 합계는 그대로이다', { ...last, items: [] }],
      ['끝이 아니라고 한다', { ...last, next: 40, items: [] }],
      ['자리가 나아가지 않는다', { ...last, next: 20 }],
      ['이미 읽은 행을 다시 싣는다', { ...last, items: others(120, 1) }],
      ['행이 합계보다 많다', { ...last, items: others(121, 2) }],
      ['종류가 달라졌다', { ...last, waiting: 20, missing: 1 }],
    ])('첫 목록과 맞지 않으면 새 답까지 어떤 수도 말하지 않는다: %s', async (_, page) => {
      const d = desk();
      await d.rows(101);
      await d.status(first);
      const marks = d.marks();
      const early = d.late();
      await d.follow(page);
      expect([d.count(), d.inPass(), d.rest(), d.stale(), d.limit(), d.read()]).toEqual([
        null,
        null,
        0,
        true,
        null,
        20,
      ]);
      expect(d.recount()).toBeGreaterThan(0);
      expect(d.marks()).toEqual(marks);
      // 그 전에 물은 답은 새 첫 목록이 아니다.
      await early({ passCopyWarning: TEXT, passCopyIssues: { missing: 0, ...first } });
      expect([d.count(), d.stale()]).toEqual([null, true]);
      await d.status(first);
      expect([d.count(), d.rest(), d.stale(), d.recount()]).toEqual([21, 1, false, 0]);
    });

    it('이전 서버의 답은 끝의 수를 견주지 않고 다음 목록을 잇되 남은 수는 말하지 않는다', async () => {
      const d = desk();
      const old = (items: object[]) => items.map((item) => ({ ...item, inPassFolder: undefined }));
      const unsaid = { warnsPhoto: undefined };
      await d.status({ ...first, ...unsaid, items: old(first.items) });
      expect(d.rest()).toBe(0);
      await d.follow({ ...last, ...unsaid, items: old(last.items) });
      expect([d.read(), d.stale(), d.count()]).toEqual([21, false, null]);
    });

    it('다른 자리의 목록은 잇지 않는다', async () => {
      const d = desk();
      await d.status(first);
      await d.follow(last, 0);
      expect([d.read(), d.stale()]).toEqual([20, false]);
    });
  });

  it.each([
    ['경고를 띄우는 행이 그 수보다 적은', { warnsPhoto: 2 }],
    ['경고를 띄우는 행이 그 수보다 많은', { warnsPhoto: 0 }],
    [
      '합격 폴더의 사본인데 경고를 띄우지 않는',
      {
        missing: 1,
        warnsPhoto: 1,
        items: [
          { ...withdrawn, warnsPhoto: false },
          { ...second, state: 'missing', inPassFolder: false },
        ],
      },
    ],
    [
      '합격 폴더의 수가 경고를 띄우는 수보다 많은',
      { inPassFolder: 3, warnsPhoto: 2, waiting: 3, next: 20 },
    ],
  ])('%s 답은 맞지 않는 답이다', async (_, over) => {
    const d = desk();
    await d.rows(4);
    await d.decide(3);
    await d.status({ waiting: 1, inPassFolder: 1, items: [withdrawn], ...over });
    expect([d.count(), d.notices()]).toEqual([null, true]);
    expect(d.marks()).toEqual(expect.arrayContaining(['photo/3', 'photo/4']));
  });

  it('제목의 수는 경고를 띄우는 사본이 모두 합격 폴더의 사본일 때만 적고, 종류와는 관계가 없다', async () => {
    const d = desk();
    const taken = { ...second, state: 'released', place: null };
    await d.status({ waiting: 1, released: 1, inPassFolder: 2, items: [taken, withdrawn] });
    expect([d.count(), d.inPass(), d.marks()]).toEqual([2, 2, ['photo/1', 'photo/2']]);
    const gone = { ...second, state: 'missing', inPassFolder: false };
    await d.status({ waiting: 1, missing: 1, inPassFolder: 1, items: [withdrawn, gone] });
    expect([d.count(), d.inPass(), d.marks()]).toEqual([0, 1, ['photo/1', 'photo/2']]);
  });

  it('합격 폴더의 사본이 모두 실렸으면, 다른 사본이 다음 쪽에 있어 남은 옛 표시가 그 수를 흐리지 않는다', async () => {
    const d = desk();
    await d.rows(1, 2, 3, 4);
    const lost = Array.from({ length: 19 }, (_, i) => ({
      ...row,
      photoId: i + 50,
      state: 'missing',
    }));
    const page = {
      waiting: 1,
      missing: 20,
      inPassFolder: 1,
      items: [withdrawn, ...lost],
      next: 20,
    };
    await d.status(page);
    // 2, 3, 4번 가운데 많아도 하나만 목록 밖에 있지만 누구인지 모른다. 합격 폴더의 사본은 1번 하나이다.
    expect([d.inPass(), d.count(), d.recount(), d.marks().length]).toEqual([1, 0, 0, 23]);
  });

  it('먼저 물은 답이 늦게 와도 나중에 물은 답의 수를 바꾸지 않는다', async () => {
    const d = desk();
    const early = d.late();
    await d.status(issues(2, [withdrawn, second]).passCopyIssues);
    await early({});
    expect(d.count()).toBe(2);
  });
});

it('WP21 목록이 생략한 검사의 두 경고는 그 목록으로 거두지 않는다', async () => {
  const { api, said } = server({ items: [{ id: 'other' }] });
  const book = withdrawalBook(api);
  book.read(book.begin(), [[place.run('p', 'r'), WARNED]]);
  await api.listInspections('p');
  expect(said()).toEqual([WARNED.passCopyWarning, WARNED.correctionWarning]);
});

it('WP21 이전 현황보다 급한 검사 경고를 함께 보이고 목록으로 수신 확인을 단정하지 않는다', async () => {
  const { api, said } = server({ items: [{ id: 'r', passCopyWarning: '새 안내' }] });
  const book = withdrawalBook(api);
  book.read(book.begin(), [['p', { passCopyWarning: '앞 안내' }]]);
  book.read(book.begin(), [[place.run('p', 'r'), { correctionWarning: '통보 대기' }]]);
  await api.listInspections('p');
  expect(said()).toEqual(['앞 안내', '새 안내', '통보 대기']);
});

it('WP20 모순된 답은 첫 쪽의 미발견 총수와 합격 폴더를 찾지 못한 수로도 표시를 거두지 않는다', async () => {
  const { api, said } = server({
    passCopyIssues: {
      missing: 1,
      passFolderMissing: 1,
      waiting: 20,
      inPassFolder: 0,
      warnsPhoto: 0,
      next: 20,
      items: [
        {
          state: 'missing',
          passFolderMissing: false,
          warnsPhoto: false,
          inPassFolder: false,
          run: 'r',
          photoId: 2,
        },
      ],
    },
  });
  const book = withdrawalBook(api);
  book.acted(place.photo('p', 'r', 1), WARNED);
  await api.operationsStatus('p');
  expect(said()).toEqual([WARNED.passCopyWarning, WARNED.correctionWarning]);
});
