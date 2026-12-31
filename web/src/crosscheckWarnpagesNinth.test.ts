import { expect, it } from 'vitest';
import { createHttpApi } from './api/http';
import { withdrawalBook, withWithdrawals } from './api/withdrawalWarnings';
import { place, shownAt } from './domain/withdrawal';

const retry = '서버가 다시 시도합니다.';
const remove = '서버에서 옮길 수 없습니다.';
const gone = '부품이 다음 공정으로 넘어갔을 수 있습니다.';
const photo = place.photo('p', 'r', 1);
const row = (photoId: number) => ({
  run: 'r',
  photoId,
  state: 'waiting',
  inPassFolder: true,
  warnsPhoto: true,
  target: '불합격',
});
const twenty = Array.from({ length: 20 }, (_, i) => row(i + 2));
const partial = {
  waiting: 21,
  missing: 0,
  inPassFolder: 21,
  warnsPhoto: 21,
  items: twenty,
  next: 20,
};
const complete = {
  waiting: 1,
  missing: 0,
  inPassFolder: 1,
  warnsPhoto: 1,
  items: [row(2)],
  next: null,
};
function tab() {
  let body: object = {};
  const api = withWithdrawals(createHttpApi({ fetch: async () => Response.json(await body) }));
  const book = withdrawalBook(api);
  return {
    project(issues: object | null, passCopyWarning: string | null) {
      body = { passCopyIssues: issues, passCopyWarning };
      return api.operationsStatus('p');
    },
    read(passCopyWarning: string | null) {
      body = { items: [{ id: 1, passCopyWarning }] };
      return api.listInspectionRows('p', 'r');
    },
    write(passCopyWarning: string) {
      body = { passCopyWarning };
      return api.decideInspection('p', 'r', 1, 'NG', { revision: 0, policyRevision: 'x' });
    },
    later(what: 'project' | 'photo') {
      let done!: (reply: object) => void;
      body = new Promise<object>((resolve) => {
        done = resolve;
      });
      const sent =
        what === 'project' ? api.operationsStatus('p') : api.listInspectionRows('p', 'r');
      return async (reply: object) => {
        done(reply);
        await sent;
      };
    },
    async next() {
      body = { ...partial, items: [row(1)], next: null };
      await api.listPassCopies('p', 20);
    },
    said: (scope = 'p') => shownAt(book.snapshot(), scope).sentences,
    title: () => book.copies('p'),
    marked: () => book.snapshot().some((x) => x.place === photo),
    lists: () => book.lists('p'),
  };
}

// _COPY_ROWS의 행과 합계 두 값을 따로 준다. testCopies가 상태에서 추정하는 값을 쓰지 않는다.
const states = [
  ['missing', false, gone],
  ['missing', false, remove],
  ['missing', false, null],
  ['waiting', true, retry],
  ['waiting', false, null],
  ['waiting', true, retry, 'folder'],
  ['waiting', false, null, 'folder'],
  ['released', true, remove],
  ['released', false, null],
  ['unconfirmed', true, remove],
  ['unconfirmed', false, null],
  ['unclear', false, null],
  ['found', true, remove],
  ['found', false, null],
  ['foreign', false, null],
  ['replaced', false, null],
  ['elsewhere', false, null],
  ['unlisted', false, null],
  ['noted', false, null, 'stage_left'],
  ['noted', false, null, 'copy_name_taken'],
] as const;

it.each(states)(
  '행 %s · 합격 폴더 %s · 경고 %s · %s에서 세 답의 여섯 순서를 대조한다',
  async (state: string, inside: boolean, text: string | null, kind?: string) => {
    const entry = {
      ...row(1),
      state,
      inPassFolder: inside,
      warnsPhoto: !!text,
      folderChanged: kind === 'folder',
      reason: kind,
      place: state === 'found' ? (inside ? '합격' : '재검') : null,
      ...(state === 'unlisted' && { run: '', photoId: 0 }),
      ...(state === 'noted' && { finding: 5 }),
    };
    const issues = {
      waiting: 0,
      missing: 0,
      [state]: 1,
      folderChanged: Number(entry.folderChanged),
      inPassFolder: Number(inside),
      warnsPhoto: Number(!!text),
      items: [entry],
      next: null,
    };
    for (const order of ['prw', 'pwr', 'rpw', 'rwp', 'wpr', 'wrp']) {
      const d = tab();
      for (const step of order) {
        if (step === 'p') await d.project(issues, text);
        if (step === 'r') await d.read(text);
        if (step === 'w') await d.write(text ?? retry);
      }
      const fresh = order.indexOf('w') > order.indexOf('p');
      expect(d.marked(), order).toBe(!!text || fresh);
      expect(d.title(), order).toBe(!inside && text ? 0 : fresh ? null : Number(inside));
      await d.project(issues, text);
      expect(d.marked()).toBe(Boolean(text));
      expect(d.title()).toBe(Number(inside));
      await d.project(null, null);
      expect(d.marked()).toBe(false);

      // 두 읽기를 먼저 보내고 쓰기의 답과 함께 도착 순서만 바꾼다.
      const overlap = tab();
      const projectAnswer = overlap.later('project');
      const photoAnswer = overlap.later('photo');
      for (const step of order) {
        if (step === 'p') await projectAnswer({ passCopyIssues: issues, passCopyWarning: text });
        if (step === 'r') await photoAnswer({ items: [{ id: 1, passCopyWarning: text }] });
        if (step === 'w') await overlap.write(text ?? retry);
      }
      expect(overlap.marked(), order).toBe(true);
      expect(overlap.title(), order).toBe(!inside && text ? 0 : null);
      await overlap.project(issues, text);
      expect(overlap.marked()).toBe(!!text);
    }
  },
);

it('새 서버의 두 수가 없던 이전 서버의 첫 쪽은 읽기와 쓰기의 표시를 모두 남긴다', async () => {
  const d = tab();
  await d.read(remove);
  await d.write(remove);
  const old = {
    waiting: 21,
    missing: 0,
    next: 20,
    items: twenty.map(({ run, photoId, state }) => ({ run, photoId, state })),
  };
  await d.project(old, null);
  expect([d.title(), d.said(photo)]).toEqual([null, [remove]]);
  await d.read(null);
  expect(d.marked()).toBe(true);
});

it.fails(
  'WP16 쓰기보다 먼저 물은 프로젝트 답이 직접 꺼내라는 새 경고를 가리지 않는다',
  async () => {
    const d = tab();
    await d.project(complete, retry);
    const finish = d.later('project');
    await d.write(remove);
    const justWritten = d.said();
    await finish({ passCopyWarning: retry, passCopyIssues: complete });
    expect([justWritten, d.marked(), d.title(), d.said()]).toEqual([
      [retry, remove],
      true,
      null,
      [retry, remove],
    ]);
  },
);

it.fails('WP17 다음 쪽이 다시 확인한 경고를 그보다 먼저 물은 사진 답이 거두지 않는다', async () => {
  const d = tab();
  await d.read(retry);
  await d.project(partial, retry);
  const finish = d.later('photo');
  await d.next();
  const all = d.lists();
  await finish({ items: [{ id: 1 }] });
  const after = d.marked();
  await d.project(partial, retry);
  expect([all?.rows.length, all?.next, after, d.marked()]).toEqual([21, null, true, true]);
});

it.fails(
  'WP21 운영 현황을 못 읽어도 검사 목록이 직접 말한 경고는 프로젝트와 검사에 남는다',
  async () => {
    const api = withWithdrawals(
      createHttpApi({
        fetch: async (url) =>
          String(url).includes('/operations-status')
            ? Response.json({ code: 'record_file_in_use' }, { status: 503 })
            : Response.json({ items: [{ id: 'r', passCopyWarning: remove }] }),
      }),
    );
    const runs = await api.listInspections('p');
    const failed = await api.operationsStatus('p').then(
      () => false,
      () => true,
    );
    const snapshot = withdrawalBook(api).snapshot();
    expect([
      runs[0]?.passCopyWarning,
      failed,
      shownAt(snapshot, 'p').sentences,
      shownAt(snapshot, place.run('p', 'r')).sentences,
    ]).toEqual([remove, true, [remove], [remove]]);
  },
);
