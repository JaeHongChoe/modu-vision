import { describe, expect, it } from 'vitest';
import { ApiError } from '../types';
import { createHttpApi } from './index';
import type { ServerJob, ServerPhotoPage, ServerProject } from './serverTypes';

type Handler = (url: string, init: RequestInit) => unknown | Response;

/** 주소와 메서드로 답을 고르는 가짜 fetch. 불린 호출을 기록한다. */
function fakeServer(handler: Handler) {
  const calls: { method: string; url: string; body?: unknown; headers?: Record<string, string> }[] =
    [];
  const fetchImpl = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input).replace('/api/v2', '');
    const method = init.method ?? 'GET';
    calls.push({
      method,
      url,
      ...(typeof init.body === 'string' ? { body: JSON.parse(init.body) as unknown } : {}),
      ...(init.headers ? { headers: init.headers as Record<string, string> } : {}),
    });
    const out = handler(`${method} ${url}`, init);
    if (out instanceof Response) return out;
    return new Response(JSON.stringify(out), { status: 200 });
  }) as typeof fetch;
  return { calls, fetchImpl };
}

const project = (over: Partial<ServerProject> = {}): ServerProject => ({
  id: 'p1',
  name: 'n',
  task: 'classification',
  createdAt: null,
  variant: 'goodbad',
  resume: 'train',
  photoCount: 4,
  labels: ['양품', '불량'],
  latestJob: { id: 'j1', kind: 'training', state: 'running' },
  latestModelId: null,
  coverUrl: null,
  ...over,
});

const emptyPage: ServerPhotoPage = {
  items: [],
  nextCursor: null,
  duplicateCount: 0,
  counts: { total: 4, train: 3, val: 1, test: 0, unlabeled: 0, labels: { 양품: 2, 불량: 2 } },
};

const page = (items: ServerPhotoPage['items']): ServerPhotoPage => ({
  ...emptyPage,
  items,
});
const ph = (id: string, over: Record<string, unknown> = {}) => ({
  id,
  name: `${id}.png`,
  thumbnailUrl: `/t/${id}`,
  label: '양품',
  split: 'train' as const,
  ...over,
});

describe('HTTP 어댑터: 사진·이름표 관리', () => {
  it('사진 빼기는 한 번의 삭제 호출, 중복 정리는 서버가 고른 중복 사진만 보낸다', async () => {
    const s = fakeServer((k) =>
      k.startsWith('POST')
        ? { deleted: [], counts: emptyPage.counts, labels: [] }
        : k.includes('duplicate=true')
          ? page([ph('b', { duplicateOf: 'a' })])
          : page([ph('a'), ph('b', { duplicateOf: 'a' })]),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    await api.removePhotos('p1', ['a', 'b']);
    const r = await api.removeDuplicates('p1');
    expect(r.removed).toBe(1);
    expect(s.calls.filter((c) => c.method === 'POST').map((c) => [c.url, c.body])).toEqual([
      ['/projects/p1/photos/delete', { ids: ['a', 'b'] }],
      ['/projects/p1/photos/delete', { ids: ['b'] }],
    ]);
  });
  it('이름표 만들기·이름 바꾸기·지우기는 이름으로 부르고, 같은 이름은 duplicate-label', async () => {
    const s = fakeServer((k) => {
      if (k.startsWith('PATCH') && k.includes('/labels?'))
        return new Response(JSON.stringify({ code: 'label_exists', message: '이미 있어요' }), {
          status: 409,
        });
      return k.startsWith('GET') ? emptyPage : {};
    });
    const api = createHttpApi({ fetch: s.fetchImpl });
    await api.addLabel('p1', ' 재검 ');
    await api.deleteLabel('p1', 'l:빈 칸');
    await expect(api.renameLabel('p1', 'l:재검', '양품')).rejects.toMatchObject({
      code: 'duplicate-label',
    });
    expect(s.calls.filter((c) => c.method !== 'GET').map((c) => [c.method, c.url, c.body])).toEqual(
      [
        ['POST', '/projects/p1/labels', { name: '재검' }],
        ['DELETE', '/projects/p1/labels?label=%EB%B9%88%20%EC%B9%B8', undefined],
        ['PATCH', '/projects/p1/labels?label=%EC%9E%AC%EA%B2%80', { name: '양품' }],
      ],
    );
  });
  it('만들 때 양품/불량 구분을 variant로 보내고, 읽을 때 variant에서 되살린다', async () => {
    const s = fakeServer((k) =>
      k.startsWith('POST')
        ? project({ variant: 'goodbad', resume: 'photos', latestJob: null })
        : project({ variant: 'kinds', latestJob: null }),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const p = await api.createProject({ task: 'goodbad', name: 'x' });
    expect(s.calls[0]?.body).toEqual({ name: 'x', task: 'classification', variant: 'goodbad' });
    expect(p.task).toBe('goodbad');
    expect((await api.getProject('p1')).task).toBe('kinds');
  });
});

describe('HTTP 어댑터', () => {
  it('서버가 모르는 기능은 capabilities로 알리고 흉내 내지 않는다', async () => {
    const api = createHttpApi({ fetch: fakeServer(() => ({})).fetchImpl });
    expect(api.capabilities).toMatchObject({
      readFiles: true,
      removePhotos: true,
      removeDuplicates: true,
      emptyLabels: true,
      locationTask: true,
      sampleProject: false,
      trainingEstimate: true,
      inspection: true,
      modelPackage: true,
      segmentationTask: true,
    });
    expect(api.capabilities.speeds).toEqual(['빠르게', '꼼꼼하게']);
    expect(await api.listTestSamples('p1')).toEqual([]);
  });

  it('여러 장 옮기기는 한 번의 이동 요청이고, 칸 이름이 아니라 이름표 이름을 보낸다', async () => {
    const s = fakeServer((k) => (k.startsWith('POST') ? { items: [], counts: {} } : emptyPage));
    const api = createHttpApi({ fetch: s.fetchImpl });
    const seen: string[] = [];
    await api.movePhotos('p1', ['a', 'b'], 'l:불량', (d, t) => seen.push(`${d}/${t}`));
    await api.movePhotos('p1', ['c'], 'unlabeled');
    const posts = s.calls.filter((c) => c.method === 'POST');
    expect(posts.map((c) => [c.url, c.body])).toEqual([
      ['/projects/p1/photos/move', { ids: ['a', 'b'], label: '불량' }],
      ['/projects/p1/photos/move', { ids: ['c'], label: null }],
    ]);
    expect(seen).toEqual(['0/2', '2/2']);
  });

  it('칸은 서버에서 앞쪽만 받고, 더 받을 때는 그 칸만 이어서 받는다', async () => {
    const counts = {
      total: 130,
      train: 0,
      val: 0,
      test: 0,
      unlabeled: 0,
      labels: { ok: 120, ng: 10 },
    };
    const ids = (prefix: string, n: number) =>
      Array.from({ length: n }, (_, i) => ph(`${prefix}${i}`, { label: prefix }));
    const s = fakeServer((k) => {
      if (k.includes('/photos/counts')) return { counts, duplicateCount: 3 };
      const limit = Number(/limit=(\d+)/.exec(k)?.[1] ?? 100);
      const label = /label=([^&]*)/.exec(k)?.[1] ?? '';
      const all = label === 'ok' ? ids('ok', 120) : label === 'ng' ? ids('ng', 10) : [];
      const after = Number(/cursor=(\d+)/.exec(k)?.[1] ?? 0);
      const items = all.slice(after, after + limit);
      return {
        items,
        nextCursor: after + limit < all.length ? String(after + limit) : null,
        counts,
        duplicateCount: 3,
      };
    });
    const api = createHttpApi({ fetch: s.fetchImpl });
    const first = await api.getDataset('p1');
    if (first.kind !== 'classification') throw new Error('kind');
    expect(first.labels.map((l) => [l.name, l.photoIds.length, l.count])).toEqual([
      ['ok', 60, 120],
      ['ng', 10, 10],
    ]);
    expect(first.duplicateCount).toBe(3);
    const more = await api.loadBin?.('p1', 'l:ok', 'all');
    if (more?.kind !== 'classification') throw new Error('kind');
    expect(more.labels[0]?.photoIds).toHaveLength(120);
    // 이름표가 없는 칸은 비어 있으므로 묻지 않는다
    expect(s.calls.some((c) => c.url.includes('label=&'))).toBe(false);
  });

  it('학습 예상 시간은 서버가 같은 조건의 실측을 줄 때만 보인다', async () => {
    let estimate: unknown = { estimatedSeconds: null, basis: null };
    const s = fakeServer((k) =>
      k.includes('/training/estimate') ? estimate : { counts: emptyPage.counts, duplicateCount: 0 },
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    expect((await api.getTrainingPlan('p1', '빠르게')).estimatedMinutes).toBeNull();
    estimate = {
      estimatedSeconds: 130,
      basis: {
        photoCount: 4,
        samples: [
          { jobId: null, seconds: 120 },
          { jobId: 'j', seconds: 140 },
        ],
      },
    };
    const plan = await api.getTrainingPlan('p1', '꼼꼼하게');
    expect(plan).toMatchObject({ estimatedMinutes: 2, estimateRuns: 2 });
    expect(s.calls.at(-1)?.url ?? s.calls.at(-2)?.url).toContain('');
    expect(s.calls.some((c) => c.url.endsWith('/training/estimate?speed=precise'))).toBe(true);
  });

  it('서버 오류는 code와 message를 그대로 ApiError에 담는다', async () => {
    const api = createHttpApi({
      fetch: fakeServer(
        () =>
          new Response(JSON.stringify({ code: 'training_running', message: '학습 중입니다.' }), {
            status: 409,
          }),
      ).fetchImpl,
    });
    await expect(
      api.startTraining('p1', { speed: '빠르게', imageSize: '', device: '' }),
    ).rejects.toMatchObject({
      code: 'training_running',
    });
  });

  it('멈추기: 서버가 stopped라고 하기 전에는 cancelled가 아니다', async () => {
    let state: ServerJob['state'] = 'running';
    const job = (): ServerJob => ({
      id: 'j1',
      projectId: 'p1',
      kind: 'training',
      state,
      stage: 'x',
      epoch: 1,
      epochs: 100,
    });
    const s = fakeServer((k) => {
      if (k.startsWith('POST') && k.endsWith('/cancel')) {
        state = 'stopping';
        return job();
      }
      if (k.includes('/jobs/')) return job();
      return emptyPage;
    });
    const api = createHttpApi({ fetch: s.fetchImpl, pollMs: 5 });
    const seen: string[] = [];
    const stop = api.watchTrainingJob('p1~j1', (j) => seen.push(j.status));
    await new Promise((r) => setTimeout(r, 30));
    const afterCancel = await api.cancelTrainingJob('p1~j1');
    expect(afterCancel.status).toBe('stopping');
    await new Promise((r) => setTimeout(r, 30));
    expect(seen.at(-1)).toBe('stopping');
    expect(seen).not.toContain('cancelled');
    state = 'stopped';
    await new Promise((r) => setTimeout(r, 30));
    expect(seen.at(-1)).toBe('cancelled');
    stop();
    // 끝난 작업은 더 묻지 않는다
    const n = s.calls.length;
    await new Promise((r) => setTimeout(r, 30));
    expect(s.calls.length).toBe(n);
  });

  it('프로젝트를 읽을 때 진행 중이던 작업은 지금 상태를 한 번 더 확인한다', async () => {
    let finished = false;
    const s = fakeServer((k) => {
      if (k.includes('/jobs/')) {
        finished = true;
        return { id: 'j1', projectId: 'p1', kind: 'training', state: 'done', stage: 'completed' };
      }
      return project(
        finished
          ? {
              latestJob: { id: 'j1', kind: 'training', state: 'done' },
              latestModelId: 'j1',
              resume: 'results',
            }
          : {},
      );
    });
    const api = createHttpApi({ fetch: s.fetchImpl });
    const p = await api.getProject('p1');
    expect(p.status).toBe('trained');
    expect(p.reached).toContain('result');
  });

  it('학습 시작: 보통은 보내지 않고, 빠르게/꼼꼼하게를 서버 값으로 바꾼다', async () => {
    const s = fakeServer((k) =>
      k.startsWith('POST')
        ? { id: 'j9', projectId: 'p1', kind: 'training', state: 'queued', stage: 'queued' }
        : emptyPage,
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const opts = { imageSize: '', device: '' };
    await api.startTraining('p1', { speed: '꼼꼼하게', ...opts });
    expect(s.calls.find((c) => c.method === 'POST')?.body).toEqual({ speed: 'precise' });
    await expect(api.startTraining('p1', { speed: '보통', ...opts })).rejects.toMatchObject({
      code: 'unsupported-speed',
    });
  });
});

describe('HTTP 어댑터: 프로젝트 관리와 정상 이름표', () => {
  it('이름 바꾸기는 PATCH, 삭제는 DELETE이며 서버가 지운 양을 돌려준다', async () => {
    const s = fakeServer((k) =>
      k.startsWith('DELETE')
        ? {
            deleted: 'p1',
            name: '나사',
            recoverable: false,
            complete: true,
            removed: { photos: 12, models: 2, trainingRuns: 2, imports: 1, bytes: 10 },
          }
        : project({ name: '새 이름', latestJob: null }),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const p = await api.renameProject('p1', ' 새 이름 ');
    expect(p.name).toBe('새 이름');
    expect(await api.deleteProject('p1')).toEqual({ name: '나사', photos: 12, models: 2 });
    expect(s.calls.map((c) => [c.method, c.url, c.body])).toEqual([
      ['PATCH', '/projects/p1', { name: '새 이름' }],
      ['DELETE', '/projects/p1', undefined],
    ]);
  });
  it('학습 중인 프로젝트를 지우면 무엇을 하면 되는지 알려 준다', async () => {
    const s = fakeServer(
      () =>
        new Response(JSON.stringify({ code: 'training_running', message: 'busy' }), {
          status: 409,
        }),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    await expect(api.deleteProject('p1')).rejects.toMatchObject({
      code: 'training_running',
      message: expect.stringContaining('끝난 뒤에 할 수 있습니다') as string,
    });
  });
  it('정상 이름표는 PATCH normalLabel로 보내고 null이면 지운다', async () => {
    const s = fakeServer((k) =>
      project({ normalLabel: k.includes('PATCH') ? '양품' : null, latestJob: null }),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    expect((await api.setNormalLabel('p1', '양품')).normalLabel).toBe('양품');
    await api.setNormalLabel('p1', null);
    expect(s.calls.filter((c) => c.method === 'PATCH').map((c) => c.body)).toEqual([
      { normalLabel: '양품' },
      { normalLabel: null },
    ]);
  });
  it('프로젝트의 normalLabel을 화면 계약으로 옮긴다 (없으면 null)', async () => {
    const withLabel = createHttpApi({
      fetch: fakeServer(() => project({ normalLabel: '양품', latestJob: null })).fetchImpl,
    });
    expect((await withLabel.getProject('p1')).normalLabel).toBe('양품');
    const without = createHttpApi({
      fetch: fakeServer(() => project({ latestJob: null })).fetchImpl,
    });
    expect((await without.getProject('p1')).normalLabel).toBeNull();
  });
});

describe('HTTP 어댑터: 가져오기 재전송 방지', () => {
  const files = [new File(['x'], 'a.png', { type: 'image/png' })];
  const doneJob = {
    id: 'j9',
    projectId: 'p1',
    kind: 'import',
    state: 'done',
    stage: 'finishing',
    import: { added: 1, skipped: [] },
  };
  const server = (failFirst: number) => {
    let posts = 0;
    return fakeServer((k) => {
      if (k.includes('/imports/reserve')) return { ...doneJob, state: 'queued', stage: 'waiting' };
      if (k.startsWith('POST')) {
        posts += 1;
        if (posts <= failFirst) throw new TypeError('network');
        return { ...doneJob, idempotentReplay: posts > 1 };
      }
      if (k.includes('/jobs/')) return doneJob;
      return emptyPage;
    });
  };
  const keyOf = (c: { headers?: Record<string, string> }) => c.headers?.['Idempotency-Key'];
  const isUpload = (c: { method: string; url: string }) =>
    c.method === 'POST' && c.url.includes('/imports?');

  it('호출마다 키를 하나 보내고, 키를 주면 그 키를 쓴다', async () => {
    const s = server(0);
    const api = createHttpApi({ fetch: s.fetchImpl, pollMs: 1 });
    await api.importPhotos('p1', { files });
    await api.importPhotos('p1', { files, idempotencyKey: 'drop-1' });
    const keys = s.calls.filter(isUpload).map(keyOf);
    // 드롭 하나의 키 끝에 묶음 번호가 붙는다
    expect(keys[0]).toMatch(/^imp-[0-9a-f-]{36}\.0$/);
    expect(keys[1]).toBe('drop-1.0');
  });
  it('연결 오류로 다시 보낼 때는 같은 키를 쓴다', async () => {
    const s = server(2);
    const api = createHttpApi({ fetch: s.fetchImpl, pollMs: 1 });
    const r = await api.importPhotos('p1', { files });
    expect(r.added).toBe(1);
    const keys = s.calls.filter(isUpload).map(keyOf);
    expect(keys).toHaveLength(3);
    expect(new Set(keys).size).toBe(1);
  });
  it('다시 보내도 안 되면 연결 오류를 그대로 알린다', async () => {
    const s = server(99);
    const api = createHttpApi({ fetch: s.fetchImpl, pollMs: 1 });
    await expect(api.importPhotos('p1', { files })).rejects.toMatchObject({ code: 'unreachable' });
    expect(s.calls.filter(isUpload)).toHaveLength(3);
  });
});

describe('HTTP 어댑터: 묶음 업로드', () => {
  const file = (path: string) => {
    const f = new File(['x'], path.split('/').at(-1) ?? path, { type: 'image/png' });
    Object.defineProperty(f, 'webkitRelativePath', { value: path, configurable: true });
    return f;
  };
  const job = (added: number) => ({
    id: 'j9',
    projectId: 'p1',
    kind: 'import',
    state: 'done',
    stage: 'finishing',
    import: { added, skipped: [] },
  });
  const keyOf = (c: { headers?: Record<string, string> }) => c.headers?.['Idempotency-Key'];
  const isUpload = (c: { method: string; url: string }) =>
    c.method === 'POST' && c.url.includes('/imports?');

  it('묶음마다 번호 붙은 키로 차례로 보내고, 계속 실패하는 묶음만 다시 보낼 파일로 남긴다', async () => {
    const s = fakeServer((k, init) => {
      if (k.includes('/imports/reserve')) return { ...job(0), state: 'queued', stage: 'waiting' };
      if (k.startsWith('POST')) {
        const key = (init.headers as Record<string, string>)['Idempotency-Key'] ?? '';
        if (key.endsWith('.1')) throw new TypeError('network');
        return job(1);
      }
      if (k.includes('/jobs/')) return job(1);
      return emptyPage;
    });
    const api = createHttpApi({ fetch: s.fetchImpl, pollMs: 1, uploadBatch: { files: 1 } });
    const seen: string[] = [];
    const r = await api.importPhotos('p1', {
      files: [file('d/ok/a.png'), file('d/ng/b.png'), file('d/ok/c.png')],
      idempotencyKey: 'k',
      onProgress: (p) => seen.push(`${p.done}/${p.total}`),
    });
    expect(s.calls.filter(isUpload).map(keyOf)).toEqual(['k.0', 'k.1', 'k.1', 'k.1', 'k.2']);
    expect(r.added).toBe(2);
    expect(r.failed?.map((f) => f.name)).toEqual(['d/ng/b.png']);
    // 다시 보낼 파일에는 처음 정한 이름표 경로가 붙어 있다
    expect(r.failed?.[0]?.file.webkitRelativePath).toBe('ng/b.png');
    expect(seen.at(-1)).toBe('3/3');
  });

  it('취소하면 서버에 지금 묶음의 중지를 알리고, 남은 묶음을 보내지 않는다', async () => {
    const ctrl = new AbortController();
    let state = 'running';
    const s = fakeServer((k) => {
      if (k.includes('/imports/reserve')) return { ...job(0), id: 'r1', state: 'queued' };
      if (k.endsWith('/cancel')) {
        state = 'stopped';
        return { ...job(0), id: 'r1', state: 'stopping' };
      }
      if (k.startsWith('POST')) {
        ctrl.abort();
        return { ...job(0), id: 'r1', state: 'running', stage: 'indexing' };
      }
      if (k.includes('/jobs/')) return { ...job(0), id: 'r1', state, keptPhotoIds: [] };
      return emptyPage;
    });
    const api = createHttpApi({ fetch: s.fetchImpl, pollMs: 1, uploadBatch: { files: 1 } });
    const r = await api.importPhotos('p1', {
      files: [file('a.png'), file('b.png')],
      signal: ctrl.signal,
    });
    expect(r.cancelled).toBe(true);
    // 중지된 묶음은 서버가 하나도 남기지 않는다
    expect(r.added).toBe(0);
    expect(s.calls.filter(isUpload)).toHaveLength(1);
    expect(s.calls.filter((c) => c.url.endsWith('/cancel')).map((c) => c.url)).toEqual([
      '/projects/p1/jobs/r1/cancel',
    ]);
  });
});

describe('HTTP 어댑터: 학습 시작', () => {
  it('엔진이 설정되지 않은 서버의 503은 관리자에게 문의하라는 문장으로 보여 준다', async () => {
    const message = '서버에 학습 환경(MODU_GETITUNE_PYTHON)을 설정하십시오.';
    const s = fakeServer((k) =>
      k.startsWith('POST')
        ? new Response(JSON.stringify({ code: 'engine_unavailable', message }), { status: 503 })
        : emptyPage,
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const err = await api
      .startTraining('p1', { speed: '빠르게', imageSize: '', device: '' })
      .catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({
      code: 'engine_unavailable',
      message: '서버에 학습 환경이 준비되어 있지 않습니다. 관리자에게 문의하십시오.',
    });
  });

  it('모르는 오류의 서버 문장은 어조만 합니다체로 맞춘다', async () => {
    const s = fakeServer(
      () =>
        new Response(JSON.stringify({ code: 'something_new', message: '경로를 확인하세요.' }), {
          status: 422,
        }),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    await expect(api.getProject('p1')).rejects.toMatchObject({ message: '경로를 확인하십시오.' });
  });
});
