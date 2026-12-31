import { describe, expect, it, vi } from 'vitest';
import { ApiError, ConfirmationRequired } from '../types';
import { createFakeApi } from '../fake';
import { isHeld } from '../../screens/result/PassEvidence';
import { REREAD_LIMIT_MS } from '../../domain/within';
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
        ? { deleted: ['b'], counts: emptyPage.counts, labels: [] }
        : k.includes('duplicate=true')
          ? page([
              ph('b', {
                duplicateOf: 'a',
                duplicateOriginal: {
                  name: 'a.png',
                  label: '양품',
                  stamp: 'same',
                  protected: false,
                },
              }),
            ])
          : page([ph('a'), ph('b', { duplicateOf: 'a' })]),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    await api.removePhotos('p1', ['a', 'b']);
    const pairs = await api.listDuplicates('p1');
    expect(pairs[0]?.first).toEqual({ id: 'a', file: 'a.png', label: '양품' });
    const r = await api.removeDuplicates('p1', { pairs });
    expect(r.removed).toBe(1);
    expect(s.calls.filter((c) => c.method === 'POST').map((c) => [c.url, c.body])).toEqual([
      ['/projects/p1/photos/delete', { ids: ['a', 'b'] }],
      ['/projects/p1/photos/delete', { ids: ['b'], duplicateChecks: { b: 'same' } }],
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
  it('사용 중지한 모델은 이전 수만 남기고 현재 성능이나 합격 근거를 계산하지 않는다', async () => {
    const evaluationFacts = { split: 'test', total: 24, defects: 12, missed: 1, overcalls: 3 };
    const s = fakeServer((key) =>
      key.includes('/results')
        ? {
            inputFormatBlocked: true,
            evaluationFacts,
            accuracy: 0.93,
            validationPolicy: { verified: true },
          }
        : project({ latestModelId: 'old', latestJob: null, blockedModelIds: ['old'] }),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    expect((await api.getProject('p1')).blockedModelIds).toEqual(['old']);
    const result = await api.getResults('p1');
    expect(result).toMatchObject({
      inputFormatBlocked: true,
      evaluationFacts,
      score: null,
      wrong: [],
    });
    expect(result.passEvidence).toBeUndefined();
  });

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
    expect(api.capabilities.speeds).toEqual(['빠르게', '보통', '꼼꼼하게']);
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
      if (k.includes('photoId=ok119&limit=1'))
        return {
          items: [ph('ok119', { label: 'ok' })],
          nextCursor: null,
          counts,
          duplicateCount: 3,
        };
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
    const linked = await api.getDataset('p1', 'ok119');
    if (linked.kind !== 'classification') throw new Error('kind');
    expect(linked.labels[0]?.photoIds).toEqual(['ok119', ...first.labels[0]!.photoIds]);
    expect(linked.labels[0]?.count).toBe(120);
    expect(s.calls.some((c) => c.url.includes('limit=120'))).toBe(false);
    const expanded = await api.loadBin?.('p1', 'l:ok', 'all', 'ok119');
    if (expanded?.kind !== 'classification') throw new Error('kind');
    expect(expanded.labels[0]?.photoIds).toEqual(['ok119', ...ids('ok', 119).map((p) => p.id)]);
    expect(s.calls.filter((c) => c.url.includes('photoId='))).toHaveLength(1);
    const more = await api.loadBin?.('p1', 'l:ok', 'all');
    if (more?.kind !== 'classification') throw new Error('kind');
    expect(more.labels[0]?.photoIds).toHaveLength(120);
    expect(more.labels[0]?.photoIds).toEqual(ids('ok', 120).map((p) => p.id));
    // 이름표가 없는 칸은 비어 있으므로 묻지 않는다
    expect(s.calls.some((c) => c.url.includes('label=&'))).toBe(false);
  });

  it('첫 쪽 밖의 형식 오류도 사진과 학습 화면에서 차단한다', async () => {
    const issue = { id: 'unseen', name: '한 장.tif', reason: 'unsupported_depth' };
    const inputIssues = { total: 1, samples: [issue], excludableCount: 0, excludableIds: [] };
    const counts = { ...emptyPage.counts, total: 10, labels: { 양품: 5, 불량: 5 } };
    const s = fakeServer((k) =>
      k.includes('/training/estimate')
        ? { estimatedSeconds: null, basis: null }
        : k.includes('/photos/counts')
          ? { counts, duplicateCount: 0, inputIssues }
          : page([ph('first')]),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const ds = await api.getDataset('p1');
    expect(ds.inputIssues).toEqual(inputIssues);
    expect((await api.getTrainingPlan('p1', '빠르게')).blockedReason).toContain('사진 1장');
  });

  it('검출 학습의 불량 종류에는 확인한 사진에서 찾은 박스만 포함한다', async () => {
    const counts = {
      total: 20,
      reviewed: 15,
      boxesPerClass: { 찍힘: 1, 얼룩: 5, 기타: 0 },
      reviewedBoxesPerClass: { 찍힘: 0, 얼룩: 4, 기타: 0 },
    };
    const s = fakeServer((k) =>
      k.includes('/training/estimate') ? { estimatedSeconds: null } : { counts, duplicateCount: 0 },
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    expect(await api.getTrainingPlan('p1', '빠르게')).toMatchObject({
      photoCount: 15,
      classCount: 1,
    });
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
    expect(plan.estimateRange).toEqual({ shortest: 120, longest: 140 });
    expect(plan).toMatchObject({ estimatedMinutes: 2, estimateRuns: 2, estimatedSeconds: 130 });
    estimate = {
      estimatedSeconds: 10.4,
      basis: { photoCount: 4, samples: [{ jobId: 'k', seconds: 10.4 }] },
    };
    expect(await api.getTrainingPlan('p1', '빠르게')).toMatchObject({
      estimatedSeconds: 10.4,
      estimateRuns: 1,
    });
    expect(s.calls.some((c) => c.url.endsWith('/training/estimate?speed=fast'))).toBe(true);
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

  it('학습 준비 중에는 이전 프로젝트 장수를 쓰지 않고, 준비 뒤에도 해당 작업이 고정한 분할만 쓴다', async () => {
    const old = { train: 50, val: 16, test: 0 };
    const actual = { train: 148, val: 49, test: 0 };
    let submitted = false;
    const s = fakeServer((k) =>
      k.includes('/photos/counts')
        ? { counts: old }
        : {
            projectId: 'p1',
            id: 'j1',
            kind: 'training',
            state: 'running',
            stage: 'preparing',
            ...(submitted ? { splitCounts: actual, validationOnly: true } : {}),
          },
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const pending = await api.getTrainingJob('p1~j1');
    expect(pending.splitCounts).toBeUndefined();
    expect(pending.trainCount).not.toBe(old.train);
    submitted = true;
    expect(await api.getTrainingJob('p1~j1')).toMatchObject({
      trainCount: 148,
      validationCount: 49,
      splitCounts: actual,
      validationOnly: true,
    });
    expect(s.calls.some((c) => c.url.includes('/photos/counts'))).toBe(false);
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

  it('직접 학습의 속도와 기본 화면의 자동 후보 예산을 서버에 전달한다', async () => {
    const s = fakeServer((k) =>
      k.startsWith('POST')
        ? { id: 'j9', projectId: 'p1', kind: 'training', state: 'queued', stage: 'queued' }
        : emptyPage,
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const opts = { imageSize: '', device: '' };
    await api.startTraining('p1', { speed: '꼼꼼하게', ...opts });
    expect(s.calls.find((c) => c.method === 'POST')?.body).toEqual({ speed: 'precise' });
    await api.startTraining('p1', { speed: '보통', ...opts });
    for (const maxRuns of [2, 4]) {
      await api.startSearch('p1', { automatic: true, maxRuns }, 'budget-' + maxRuns);
      expect(s.calls.at(-1)?.body).toEqual({
        candidateBudget: maxRuns,
        speed: maxRuns === 2 ? 'fast' : 'precise',
      });
    }
  });

  it('후보를 직접 고르는 후보 시험도 화면이 받은 확인을 서버에 그대로 전달한다', async () => {
    const s = fakeServer((k) =>
      k.startsWith('POST')
        ? { id: 'j9', projectId: 'p1', kind: 'search', state: 'queued', stage: 'queued' }
        : emptyPage,
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const candidates = [{ epochs: 5 }];
    await api.startSearch(
      'p1',
      { maxRuns: 1, candidates, confirmations: ['pretrained_required'] },
      'manual-1',
    );
    const sent = s.calls.at(-1);
    expect(sent?.url).toContain('/projects/p1/training/search');
    expect(sent?.body).toMatchObject({ confirmations: ['pretrained_required'] });
  });

  it('확인이 필요하다는 거절은 무엇을 확인할지와 등록 방법을 함께 전한다', async () => {
    const blocker = {
      code: 'pretrained_required',
      message: '운영 검사에 지정할 수 없습니다.',
      howToRegister: '파일을 등록하십시오.',
    };
    const answer = (details: object) =>
      createHttpApi({
        fetch: fakeServer(
          () =>
            new Response(
              JSON.stringify({ code: 'confirmation_required', message: '확인하십시오.', details }),
              { status: 409, headers: { 'Content-Type': 'application/json' } },
            ),
        ).fetchImpl,
      })
        .startSearch('p1', { maxRuns: 1 }, 'manual-2')
        .catch((error: unknown) => error);
    const refused = await answer({ required: [blocker.code], designationBlocker: blocker });
    expect(refused).toBeInstanceOf(ConfirmationRequired);
    expect((refused as ConfirmationRequired).blocker).toEqual(blocker);
    // 이전 서버는 무엇을 확인할지 보내지 않는다: 서버의 문장만 보인다
    const older = await answer({ required: [blocker.code] });
    expect(older).not.toBeInstanceOf(ConfirmationRequired);
    expect(older).toMatchObject({ code: 'confirmation_required', message: '확인하십시오.' });
  });
});

describe('HTTP 어댑터: 프로젝트 관리와 양품 이름표', () => {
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
  it('삭제 승인에는 확인한 전체 판정의 식별값과 예시만 보낸다', async () => {
    const s = fakeServer(() => ({ name: '나사', removed: { photos: 0, models: 1 } }));
    const api = createHttpApi({ fetch: s.fetchImpl });
    const ids = Array.from({ length: 200 }, (_, i) => `inspection-${i + 1}`);
    const correctionSet = 'a'.repeat(64);
    await api.deleteProject('p1', {
      name: '나사',
      photos: 0,
      models: 1,
      excluded: 0,
      holds: { pictures: 1, fileNames: 0, unidentified: 0, correctionSet },
      undeliveredCorrections: null,
      correctionSet,
      correctionIds: ids.slice(0, 5),
      allCorrectionIds: ids,
    });
    const params = new URLSearchParams(s.calls.at(-1)?.url.split('?')[1]);
    expect(JSON.parse(params.get('expectedHolds')!).correctionSet).toBe(correctionSet);
    expect(JSON.parse(params.get('expectedCorrectionIds')!)).toEqual(ids.slice(0, 5));
    expect(params.toString()).not.toContain('inspection-200');
  });
  it('삭제 응답에서 전송하지 못한 정정 건수를 읽는다', async () => {
    const s = fakeServer(() => ({
      name: '나사',
      removed: {
        photos: 12,
        models: 2,
        secondChecks: null,
        undecided: 4,
        undeliveredCorrections: 3,
        correctionIds: ['abc'],
        correctionMessage: '판정 번호 abc 외 2건',
      },
    }));
    const api = createHttpApi({ fetch: s.fetchImpl });
    for (const n of [3, null]) {
      const result = await api.deleteProject('p1', {
        name: '나사',
        photos: 12,
        models: 2,
        excluded: 0,
        holds: null,
        secondChecks: null,
        undecided: 4,
        undeliveredCorrections: n,
        correctionIds: ['abc'],
      });
      expect(result).toMatchObject({
        secondChecks: null,
        undecided: 4,
        undeliveredCorrections: 3,
        correctionIds: ['abc'],
        correctionMessage: '판정 번호 abc 외 2건',
      });
      const params = new URLSearchParams(s.calls.at(-1)?.url.split('?')[1]);
      expect(JSON.parse(params.get('expectedHolds')!)).toEqual({
        secondChecks: null,
        undecided: 4,
      });
      expect(params.get('expectedUndeliveredCorrections')).toBe(JSON.stringify(n));
      expect(params.get('expectedCorrectionIds')).toBe('["abc"]');
    }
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
  it('양품 이름표는 PATCH normalLabel로 보내고 null이면 지운다', async () => {
    const s = fakeServer((k) =>
      project({ normalLabel: k.includes('PATCH') ? '양품' : null, latestJob: null }),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    expect((await api.setNormalLabel('p1', '양품', '"seen"')).normalLabel).toBe('양품');
    await api.setNormalLabel('p1', null, '"seen"');
    expect(s.calls.filter((c) => c.method === 'PATCH').map((c) => c.body)).toEqual([
      { normalLabel: '양품' },
      { normalLabel: null },
    ]);
  });
  it('확인을 기다리는 사진이 있어 거절되면 두 장수를 나누어 알리고, 확인한 장수를 함께 보낸다', async () => {
    const s = fakeServer((k) =>
      k.includes('PATCH')
        ? new Response(
            JSON.stringify({
              code: 'good_label_waiting',
              message: '확인을 기다리는 사진이 있습니다.',
              details: { openRequests: 0, unsettledMisses: 3 },
            }),
            { status: 409 },
          )
        : project({ latestJob: null }),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    await expect(api.setNormalLabel('p1', '양품', '"seen"', 2)).rejects.toMatchObject({
      code: 'good_label_waiting',
      openRequests: 0,
      unsettledMisses: 3,
    });
    expect(s.calls.find((c) => c.method === 'PATCH')?.body).toEqual({
      normalLabel: '양품',
      unsettledMisses: 2,
    });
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
    expect((await without.getProject('p1')).normalLabelCleared).toBeUndefined();
    const cleared = createHttpApi({
      fetch: fakeServer(() =>
        project({ normalLabel: null, normalLabelCleared: true, latestJob: null }),
      ).fetchImpl,
    });
    expect((await cleared.getProject('p1')).normalLabelCleared).toBe(true);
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
      if (k.includes('/jobs/')) return posts > failFirst ? doneJob : { state: 'running' };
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
    await expect(api.importPhotos('p1', { files })).resolves.toMatchObject({
      interrupted: true,
      retryOriginal: true,
      added: 0,
    });
    expect(s.calls.filter(isUpload)).toHaveLength(3);
  });
});

describe('HTTP 어댑터: 묶음 업로드', () => {
  const file = (path: string) => {
    const f = new File(['x'], path.split('/').at(-1) ?? path, { type: 'image/png' });
    Object.defineProperty(f, 'webkitRelativePath', { value: path, configurable: true });
    return f;
  };
  it.each([
    ['good', { calibrationGood: 0 }],
    ['l:good', { photosPerClass: {} }],
  ] as const)(
    '불량 경로가 뒤쪽에 섞인 폴더를 %s로 보내기 전에 모두 막는다',
    async (labelId, counts) => {
      const s = fakeServer(() => ({ ...emptyPage, counts: { ...emptyPage.counts, ...counts } }));
      const api = createHttpApi({ fetch: s.fetchImpl, uploadBatch: { files: 1 } });
      await expect(
        api.importPhotos('p1', {
          labelId,
          files: [file('good/a.png'), file('good/NG/b.png')],
        }),
      ).rejects.toThrow('불량 폴더');
      expect(s.calls.filter((c) => c.method !== 'GET')).toEqual([]);
    },
  );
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

  it('첫 묶음 뒤 양품을 지정해도 같은 드롭의 두 번째 묶음을 끝낸다', async () => {
    let good = '';
    const s = fakeServer((route) => {
      if (route.includes('/imports/reserve')) return job(0);
      if (route.includes('/imports?')) {
        const query = new URLSearchParams(route.split('?')[1]);
        if (query.has('expectedNormalLabel') && query.get('expectedNormalLabel') !== good)
          return new Response(JSON.stringify({ code: 'label_role_changed' }), { status: 409 });
        good = '양품';
        return job(1);
      }
      return route.includes('/jobs/') ? job(1) : emptyPage;
    });
    const api = createHttpApi({ fetch: s.fetchImpl, pollMs: 1, uploadBatch: { files: 1 } });
    const result = await api.importPhotos('p1', {
      files: [file('양품/a.png'), file('양품/b.png')],
      labelId: 'l:양품',
      expectedNormalLabel: '',
    });
    expect(result.added).toBe(2);
    const sent = s.calls.filter(isUpload);
    expect(sent).toHaveLength(2);
    expect(sent[0]?.url).toContain('&expectedNormalLabel=');
    expect(sent[1]?.url).not.toContain('expectedNormalLabel');
  });

  it('모두 건너뛴 묶음이 연속해도 다음 사진을 가져오고 처음 경로와 장별 이유를 유지한다', async () => {
    let batch = 0;
    const s = fakeServer((route) => {
      if (route.includes('/imports/reserve'))
        return { ...job(0), state: 'queued', stage: 'waiting' };
      if (route.startsWith('POST')) {
        batch += 1;
        if (batch === 1) {
          const skipped = [
            { name: 'a.tif', reason: 'unsupported_depth' },
            { name: 'b.tif', reason: 'multiple_frames' },
          ];
          return new Response(JSON.stringify({ code: 'unsupported_depth', details: { skipped } }), {
            status: 422,
          });
        }
        if (batch === 2)
          return new Response(JSON.stringify({ code: 'no_images' }), { status: 422 });
        return job(1);
      }
      if (route.includes('/jobs/')) return job(1);
      return emptyPage;
    });
    const api = createHttpApi({ fetch: s.fetchImpl, pollMs: 1, uploadBatch: { files: 2 } });
    const files = ['a.tif', 'b.tif', 'c.jpg', 'd.jpg', 'e.png'].map((name) =>
      file('선택/불량/' + name),
    );
    const r = await api.importPhotos('p1', { files });
    expect(r.added).toBe(1);
    expect(r.failed).toEqual([]);
    expect(r.skipped).toBe(4);
    expect(r.skippedLines?.[0]).toMatch(/선택\/불량\/a.tif.+8비트/);
    expect(r.skippedLines?.[1]).toMatch(/선택\/불량\/b.tif.+한 장씩/);
    expect(r.skippedLines?.[2]).toContain('읽을 수 없는');
  });

  it('묶음마다 번호 붙은 키로 차례로 보내고, 계속 실패하는 묶음만 다시 보낼 파일로 남긴다', async () => {
    const s = fakeServer((k, init) => {
      if (k.includes('/imports/reserve')) return { ...job(0), state: 'queued', stage: 'waiting' };
      if (k.startsWith('POST')) {
        const key = (init.headers as Record<string, string>)['Idempotency-Key'] ?? '';
        if (key.endsWith('.1'))
          return new Response(JSON.stringify({ code: 'import_running' }), { status: 409 });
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

  it('중단된 업로드는 저장한 파일과 다시 보낼 파일을 나눠 알려 준다', async () => {
    let reservation = 0;
    const committed = { ...job(1), id: 'r1', receivedPaths: ['ok/a.png'] };
    const s = fakeServer((key) => {
      if (key.includes('/imports/reserve')) return { id: `r${++reservation}` };
      if (key.includes('/imports?jobId=r1') || key.includes('/jobs/r1')) return committed;
      if (key.includes('/imports?jobId=r2')) throw new TypeError('network');
      if (key.includes('/jobs/r2'))
        return { state: 'failed', code: 'upload_interrupted', error: '저장되지 않았습니다.' };
      return emptyPage;
    });
    const api = createHttpApi({ fetch: s.fetchImpl, pollMs: 1, uploadBatch: { files: 1 } });
    const result = await api.importPhotos('p1', { files: [file('ok/a.png'), file('ng/b.png')] });
    expect(result).toMatchObject({
      added: 1,
      receivedPaths: ['ok/a.png'],
      interrupted: true,
      retryOriginal: false,
      failed: [{ name: 'ng/b.png' }],
    });
  });

  it('끊긴 전송의 접수가 계속 대기 중이면 다음 묶음도 처리한다', async () => {
    let reservation = 0;
    const s = fakeServer((key, init) => {
      if (key.includes('/imports/reserve')) return { id: `r${++reservation}` };
      if (key.includes('/imports?')) {
        const batchKey = (init.headers as Record<string, string>)['Idempotency-Key'] ?? '';
        if (batchKey.endsWith('.1')) throw new TypeError('network');
        return job(1);
      }
      if (key.includes('/jobs/j9')) return job(1);
      if (key.includes('/jobs/r')) return { state: 'queued', stage: 'waiting' };
      return emptyPage;
    });
    const api = createHttpApi({ fetch: s.fetchImpl, pollMs: 1, uploadBatch: { files: 1 } });
    const result = await api.importPhotos('p1', {
      files: [file('a.png'), file('b.png'), file('c.png')],
    });
    expect(result.added).toBe(2);
    expect(result.failed?.map((entry) => entry.name)).toEqual(['b.png']);
    expect(result.interrupted).toBeFalsy();
  });

  it('끊긴 묶음의 접수 내역이 답하지 않으면 정한 시간 뒤에 저장되었는지 모른다고 끝난다', async () => {
    vi.useFakeTimers();
    try {
      const s = fakeServer((key) => {
        if (key.includes('/imports/reserve')) return { id: 'r1' };
        if (key.includes('/imports?')) throw new TypeError('network');
        return emptyPage;
      });
      const hanging = ((input: RequestInfo | URL, init?: RequestInit) =>
        String(input).includes('/jobs/')
          ? new Promise<Response>(() => undefined)
          : s.fetchImpl(input, init)) as typeof fetch;
      const api = createHttpApi({ fetch: hanging, pollMs: 1 });
      let result: object | undefined;
      void api.importPhotos('p1', { files: [file('a.png')] }).then((r) => (result = r));
      await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS - 1);
      expect(result).toBeUndefined();
      await vi.advanceTimersByTimeAsync(100);
      expect(result).toMatchObject({ added: 0, interrupted: true, retryOriginal: true });
      expect(s.calls.filter(isUpload)).toHaveLength(1);
    } finally {
      vi.useRealTimers();
    }
  });

  /** 첫 전송의 답을 잃은 뒤 같은 번호로 이어서 보낸다. step에서 서버가 답하지 않는다. */
  async function continued(step: '사진 수' | '예약' | '전송' | '작업 조회', alive = false) {
    let again = false;
    const s = fakeServer((key) => {
      if (key.includes('/imports/reserve')) return { id: again ? 'r2' : 'r1' };
      if (key.includes('/imports?')) {
        if (!again) throw new TypeError('network');
        return { ...job(0), id: 'r2', state: 'running' };
      }
      if (key.includes('/jobs/r2') && alive)
        return { id: 'r2', state: 'running', stage: 'indexing' };
      if (key.includes('/jobs/')) throw new TypeError('network');
      return emptyPage;
    });
    const at = { 사진_수: '/photos', 예약: '/reserve', 전송: '/imports?', 작업_조회: '/jobs/' };
    const held = at[step.replace(' ', '_') as keyof typeof at];
    const hanging = ((input: RequestInfo | URL, init?: RequestInit) =>
      again && String(input).includes(held)
        ? new Promise<Response>(() => undefined)
        : s.fetchImpl(input, init)) as typeof fetch;
    const api = createHttpApi({ fetch: hanging, pollMs: 1 });
    const input = { files: [file('a.png')], idempotencyKey: 'drop' };
    let first: object | undefined;
    void api.importPhotos('p1', input).then((r) => (first = r));
    await vi.advanceTimersByTimeAsync(5_000);
    expect(first).toMatchObject({ added: 0, interrupted: true, retryOriginal: true });
    again = true;
    const end: { result?: object; error?: ApiError } = {};
    void api.importPhotos('p1', input).then(
      (r) => (end.result = r),
      (e: ApiError) => (end.error = e),
    );
    return end;
  }

  it.each(['사진 수', '예약', '전송', '작업 조회'] as const)(
    '이어서 보낸 묶음도 %s의 답이 없으면 정한 시간 뒤에 저장되었는지 모른다고 끝난다',
    async (step) => {
      vi.useFakeTimers();
      try {
        const at = await continued(step);
        await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS - 1);
        expect(at).toEqual({});
        await vi.advanceTimersByTimeAsync(10);
        if (step === '사진 수') expect(at.error).toMatchObject({ code: 'unreachable' });
        else expect(at.result).toMatchObject({ added: 0, interrupted: true, retryOriginal: true });
      } finally {
        vi.useRealTimers();
      }
    },
  );

  it.each([undefined, 'failed', 'done'] as const)(
    '이어서 보내는 예약이 거절되어도 앞의 전송은 그 작업을 읽어서만 정한다 (읽은 상태: %s)',
    async (state) => {
      let again = false;
      const s = fakeServer((key) => {
        if (key.includes('/imports/reserve')) return { id: 'r1' };
        if (key.includes('/jobs/r1') && again && state)
          return { ...job(1), id: 'r1', state, receivedPaths: ['a.png'] };
        if (key.includes('/imports?') || key.includes('/jobs/')) throw new TypeError('network');
        return emptyPage;
      });
      const full = { code: 'disk_nearly_full', message: '공간 부족' };
      const refusing = (async (input: RequestInfo | URL, init?: RequestInit) =>
        again && String(input).includes('/reserve')
          ? Response.json(full, { status: 507 })
          : s.fetchImpl(input, init)) as typeof fetch;
      const api = createHttpApi({ fetch: refusing, pollMs: 1 });
      const receipts: unknown[] = [];
      const input = {
        files: [file('a.png')],
        idempotencyKey: 'drop',
        onReceipt: (_: number, value: unknown) => void receipts.push(value),
      };
      expect(await api.importPhotos('p1', input)).toMatchObject({ retryOriginal: true });
      const sent = s.calls.filter(isUpload).length;
      again = true;
      const next = api.importPhotos('p1', input);
      if (state === 'failed') {
        await expect(next).rejects.toMatchObject({ code: 'disk_nearly_full' });
        expect(receipts.at(-1)).toEqual([]);
      } else {
        const result = await next;
        const unknown = state === undefined;
        expect(result.added).toBe(unknown ? 0 : 1);
        expect(result.retryOriginal ?? false).toBe(unknown);
        expect(!!result.refused).toBe(unknown);
      }
      expect(s.calls.filter(isUpload)).toHaveLength(sent);
    },
  );

  it('이어서 보낸 묶음을 서버가 처리하고 있다고 답하는 동안은 한도를 넘겨도 끊지 않는다', async () => {
    vi.useFakeTimers();
    try {
      const at = await continued('전송', true);
      await vi.advanceTimersByTimeAsync(5 * REREAD_LIMIT_MS);
      expect(at).toEqual({});
    } finally {
      vi.useRealTimers();
    }
  });

  it('취소한 묶음의 작업 조회가 아직 답하지 않아도, 이어서 보낸 것은 정한 시간 뒤에 끝난다', async () => {
    vi.useFakeTimers();
    try {
      let sent = 0;
      const s = fakeServer((k) => {
        if (k.includes('/imports/reserve')) return { ...job(0), id: `r${sent}`, state: 'queued' };
        return k.includes('/imports?') ? { ...job(0), id: 'r0', state: 'running' } : emptyPage;
      });
      const hanging = ((input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.includes('/imports?')) sent++;
        return url.includes('/jobs/') || (url.includes('/imports?') && sent > 1)
          ? new Promise<Response>(() => undefined)
          : s.fetchImpl(input, init);
      }) as typeof fetch;
      const api = createHttpApi({ fetch: hanging, pollMs: 1 });
      const input = { files: [file('a.png')], idempotencyKey: 'drop' };
      const ctrl = new AbortController();
      void api.importPhotos('p1', { ...input, signal: ctrl.signal });
      await vi.advanceTimersByTimeAsync(100);
      ctrl.abort();
      let result: object | undefined;
      void api.importPhotos('p1', input).then((r) => (result = r));
      await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS - 1);
      expect(result).toBeUndefined();
      await vi.advanceTimersByTimeAsync(10);
      expect(sent).toBe(2);
      expect(result).toMatchObject({ added: 0, interrupted: true, retryOriginal: true });
    } finally {
      vi.useRealTimers();
    }
  });

  it.each([
    ['접수 내역을 읽지 못하면 저장된 장수를 모른다고 한다', false],
    ['작업이 중지되었다고 답하면 0장이라고 한다', true],
  ] as const)('취소한 묶음의 %s', async (_, answers) => {
    const ctrl = new AbortController();
    const s = fakeServer((k) => {
      if (k.includes('/imports/reserve')) return { ...job(0), id: 'r1', state: 'queued' };
      if (k.endsWith('/cancel')) return {};
      if (k.includes('/imports?')) {
        ctrl.abort();
        return { ...job(0), id: 'r1', state: 'running' };
      }
      if (k.includes('/jobs/')) {
        if (!answers) throw new TypeError('network');
        return { ...job(0), id: 'r1', state: 'stopped' };
      }
      return emptyPage;
    });
    const receipts: unknown[] = [];
    const result = await createHttpApi({ fetch: s.fetchImpl, pollMs: 1 }).importPhotos('p1', {
      files: [file('a.png')],
      signal: ctrl.signal,
      onReceipt: (b, receipt) => receipts.push([b, typeof receipt]),
    });
    expect(result).toMatchObject({ added: 0, cancelled: true });
    expect(result.uncounted ?? false).toBe(!answers);
    // 모르는 묶음은 나중에 다시 물을 수 있게 남긴다.
    expect(receipts).toEqual(answers ? [] : [[0, 'function']]);
  });

  it('사진이 들어간 뒤의 사진 수를 읽지 못해도 가져오기를 실패했다고 하지 않는다', async () => {
    let stored = false;
    const s = fakeServer((k) => {
      if (k.includes('/imports/reserve')) return { id: 'j9' };
      if (k.startsWith('POST')) {
        stored = true;
        return job(1);
      }
      if (k.includes('/jobs/')) return job(1);
      if (stored) throw new TypeError('network');
      return emptyPage;
    });
    const api = createHttpApi({ fetch: s.fetchImpl, pollMs: 1 });
    expect(await api.importPhotos('p1', { files: [file('a.png')] })).toMatchObject({
      added: 1,
      unlabeled: 0,
      cancelled: false,
    });
  });

  it.each(['movePhotos', 'removePhotos'] as const)(
    '%s: 저장된 뒤의 목록이 끊겨도 변경은 저장되었다고 말한다',
    async (action) => {
      const api = createHttpApi({
        fetch: (async (_: unknown, init?: RequestInit) => {
          if (init?.method === 'POST') return new Response('{}', { status: 200 });
          throw new TypeError('network');
        }) as typeof fetch,
      });
      const change =
        action === 'movePhotos'
          ? api.movePhotos('p1', ['a', 'b'], 'l:양품')
          : api.removePhotos('p1', ['a', 'b'], { a: 1, b: 1 });
      await expect(change).rejects.toMatchObject({ code: 'photo_list_unread' });
    },
  );

  it.each(['movePhotos', 'removePhotos'] as const)(
    '%s: 저장된 뒤의 목록이 답하지 않으면 변경은 저장되었고 목록만 읽지 못했다고 말한다',
    async (action) => {
      vi.useFakeTimers();
      try {
        const answer = async () => new Response('{}', { status: 200 });
        const api = createHttpApi({
          fetch: ((_: unknown, init?: RequestInit) =>
            init?.method === 'POST' ? answer() : new Promise(() => undefined)) as typeof fetch,
        });
        let code = '';
        void (
          action === 'movePhotos'
            ? api.movePhotos('p1', ['a', 'b'], 'l:양품')
            : api.removePhotos('p1', ['a', 'b'], { a: 1, b: 1 })
        ).catch((error: ApiError) => (code = error.code));
        await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS - 1);
        expect(code).toBe('');
        await vi.advanceTimersByTimeAsync(1);
        expect(code).toBe('photo_list_unread');
      } finally {
        vi.useRealTimers();
      }
    },
  );

  it('다음 묶음 예약 중 연결이 끊겨도 이전 접수 내역을 보존한다', async () => {
    let reservations = 0;
    const committed = { ...job(1), id: 'r1', receivedPaths: ['ok/a.png'] };
    const s = fakeServer((key) => {
      if (key.includes('/imports/reserve')) {
        if (++reservations === 1) return { id: 'r1' };
        throw new TypeError('network');
      }
      if (key.includes('/imports?jobId=r1') || key.includes('/jobs/r1')) return committed;
      if (reservations > 1) throw new TypeError('network');
      return emptyPage;
    });
    const api = createHttpApi({ fetch: s.fetchImpl, pollMs: 1, uploadBatch: { files: 1 } });
    const result = await api.importPhotos('p1', { files: [file('ok/a.png'), file('ng/b.png')] });
    expect(result).toMatchObject({
      added: 1,
      receivedPaths: ['ok/a.png'],
      interrupted: true,
      retryOriginal: false,
      failed: [{ name: 'ng/b.png' }],
    });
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

describe('사이트 기능', () => {
  it('가짜 서버와 실제 서버 어댑터가 설치 준비·검사 영역·메일 알림 기능을 모두 낸다', () => {
    const names = [
      'getPretrainedFiles',
      'uploadPretrained',
      'completePretrainedUpload',
      'cancelPretrainedUpload',
      'approveInstalledPretrained',
      'getAdminSummary',
      'getHeldWork',
      'getInspectionRegion',
      'setInspectionRegion',
      'regionPreviewUrl',
      'getAlertMail',
      'setAlertMail',
      'testAlertMail',
      'failedAlertMail',
      'retryAlertMail',
    ] as const;
    const adapters = {
      fake: createFakeApi().site,
      http: createHttpApi({ fetch: fakeServer(() => ({})).fetchImpl }).site,
    };
    for (const [adapter, site] of Object.entries(adapters))
      for (const name of names) expect(typeof site?.[name], `${adapter}.${name}`).toBe('function');
  });

  it('두 어댑터가 서버가 제공할 때만 있는 기능 묶음을 빠짐없이 낸다', () => {
    // 병합 때 가짜 어댑터의 마지막 return이 둘로 남아 학습 곡선 묶음이 빠진 적이 있다
    const parts = [
      'prelabel',
      'site',
      'organize',
      'acceleration',
      'trainingInsight',
      'labelQuality',
      'labelRequests',
      'projectAccess',
      'drafts',
    ] as const;
    const adapters = {
      fake: createFakeApi(),
      http: createHttpApi({ fetch: fakeServer(() => ({})).fetchImpl }),
    };
    for (const [adapter, api] of Object.entries(adapters))
      for (const part of parts) expect(api[part], `${adapter}.${part}`).toBeTruthy();
  });
});

it.each(['unknown', 'held'] as const)(
  '평가가 없는 운영 모델의 자동 합격 상태(%s)를 근거와 따로 읽는다',
  async (automaticPassState) => {
    const s = fakeServer(() => project({ latestModelId: 'j1', automaticPassState }));
    const read = await createHttpApi({ fetch: s.fetchImpl }).getProject('p1');
    expect(read.passState).toBe(automaticPassState);
    expect(isHeld(read)).toBe(automaticPassState === 'held');
  },
);

it('나중에 프로젝트를 다시 읽어도 허용을 요청한 창에서 확인한 근거만 보낸다', async () => {
  const shown = '"release-first"';
  const s = fakeServer((request) =>
    request.startsWith('GET')
      ? new Response(
          JSON.stringify(
            project({
              latestJob: { id: 'j1', kind: 'training', state: 'done' },
              latestModelId: 'j1',
              validationPolicy: {
                releaseRevision: shown,
                missRateUpper95: null,
                reason: 'miss_bound_exceeded',
                effectiveThreshold: 0.8,
              },
            }),
          ),
          { headers: { etag: '"changed"' } },
        )
      : {},
  );
  const api = createHttpApi({ fetch: s.fetchImpl });
  const before = await api.getProject('p1');
  const releaseRevision = before.passEvidence?.releaseRevision;
  expect(releaseRevision).toBe(shown);
  await api.getProject('p1');
  const input = {
    enabled: true,
    reason: 'miss_bound_exceeded' as const,
    threshold: 0.8,
    writtenReason: '검증 기준을 확인했습니다.',
  };
  await api.setAnomalyOverride!('p1', 'j1', { ...input, releaseRevision });
  const call = s.calls.at(-1)!;
  expect(new Headers(call.headers).get('if-match')).toBe(shown);
  expect(call.body).toEqual(input);
});

it('잘못 분류한 사진을 볼 때 사진 판 번호가 없으면 수정 요청을 보내지 않는다', async () => {
  const s = fakeServer(() => ({}));
  const api = createHttpApi({ fetch: s.fetchImpl });
  await expect(
    api.resolveWrongPhoto('p', 'f', 'relabel', { label: '흠', revision: Number.NaN }),
  ).rejects.toMatchObject({ code: 'revision_required' });
  expect(s.calls).toHaveLength(0);
});

it('SV22 영역 제안의 재전송이 거절되면 현황을 읽고 같은 번호로 다시 누를 때까지 기다린다', async () => {
  vi.useFakeTimers();
  try {
    let sends = 0;
    const { calls, fetchImpl } = fakeServer(() => {
      if (++sends === 1) throw new TypeError('끊김');
      if (sends <= 3)
        return Response.json(
          { code: 'refused', message: '제안을 만들 수 없습니다.' },
          { status: 409 },
        );
      return { id: 'answer' };
    });
    const refreshViews = vi.fn(async () => {});
    const api = createHttpApi({ fetch: fetchImpl, refreshViews });
    const start = () => api.smart!.prompt('p', 'a', { positive: [[1, 1]] });
    const unknown = {
      code: 'outcome_unknown',
      message: expect.stringMatching(/제안을 만들 수 없습니다.*확인하지 못했습니다/),
    };
    const first = expect(start()).rejects.toMatchObject(unknown);
    await vi.advanceTimersByTimeAsync(1000);
    await first;
    expect(sends).toBe(2);
    await expect(start()).rejects.toMatchObject(unknown);
    expect(refreshViews).toHaveBeenCalledTimes(2);
    expect(refreshViews).toHaveBeenCalledWith('/projects/p/photos/a/smart-proposal');
    expect(await start()).toMatchObject({ id: 'answer' });
    const keys = calls.map((c) => new Headers(c.headers).get('Idempotency-Key'));
    expect(keys[0]).toBeTruthy();
    expect(new Set(keys).size).toBe(1);
  } finally {
    vi.useRealTimers();
  }
});
