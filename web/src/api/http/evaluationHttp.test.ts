import { describe, expect, it } from 'vitest';
import { createHttpApi } from './index';
import { projectAccessHttp, expectedClaim } from '../projectAccess';
import { Http } from './client';
import { ApiError } from '../types';
import { friendlyMessage } from '../errors';
import { inputChangesFromServer, settledResults } from './evaluationHttp';
import { buildTiles, defaultTiles } from '../../domain/training';

type Handler = (key: string) => { status?: number; body: unknown };

function server(handler: Handler) {
  const calls: string[] = [];
  const fetchImpl = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input).replace('/api/v2', '');
    const key = `${init.method ?? 'GET'} ${url}`;
    calls.push(key);
    const out = handler(key);
    return new Response(JSON.stringify(out.body), { status: out.status ?? 200 });
  }) as typeof fetch;
  return { calls, fetchImpl };
}

const projectBody = {
  id: 'p1',
  name: '샘플 · 부품 외관 분류',
  task: 'classification',
  createdAt: null,
  variant: 'goodbad',
  resume: 'train',
  photoCount: 24,
  labels: ['OK', 'NG'],
  latestJob: null,
  latestModelId: null,
  coverUrl: null,
};

describe('샘플 프로젝트', () => {
  it('서버가 알릴 때만 보이고, 만들면 샘플로 표시한다', async () => {
    const s = server((k) =>
      k === 'GET /capabilities'
        ? { body: { sampleProject: true } }
        : k === 'POST /sample-project'
          ? { body: { ...projectBody, name: '내 샘플' } }
          : { status: 404, body: {} },
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    expect((await api.getSampleInfo()).available).toBe(true);
    const p = await api.createSampleProject();
    expect(p.sample).toBe(true);
    expect(s.calls).toContain('POST /sample-project');
  });
  it('설치 상태를 읽지 못하면 샘플과 선택 설치 유형을 만들 수 없다', async () => {
    const api = createHttpApi({
      fetch: server(() => ({ status: 500, body: {} })).fetchImpl,
    });
    const info = await api.getSampleInfo();
    expect(info.available).toBe(false);
    expect(info.unavailableTasks?.reading).toBeTruthy();
    expect(info.unavailableTasks?.enhancement).toBeTruthy();
    expect(info.unavailableTasks?.anomaly).toBeTruthy();
  });
});

describe('비교와 다시 평가의 202', () => {
  it('사진이 많은 모델의 결과는 작업이 끝난 뒤 다시 읽는다', async () => {
    let asked = 0;
    const s = server((k) =>
      k === 'GET /projects/p1/jobs/eval_7'
        ? { body: { state: 'done', result: { modelId: 'm' } } }
        : ++asked === 1
          ? { status: 202, body: { id: 'eval_7', state: 'running', stage: 'evaluating' } }
          : { body: { modelId: 'm', total: 1600 } },
    );
    const stages: string[] = [];
    await expect(
      settledResults(
        new Http({ fetch: s.fetchImpl }),
        'p1',
        '/projects/p1/models/m/results',
        1,
        (st) => stages.push(st),
      ),
    ).resolves.toEqual({ modelId: 'm', total: 1600 });
    expect(stages).toEqual(['evaluating']);
    expect(s.calls).toEqual([
      'GET /projects/p1/models/m/results',
      'GET /projects/p1/jobs/eval_7',
      'GET /projects/p1/models/m/results',
    ]);
  });
  it('사진이 학습 당시와 다르면 어느 사진인지 말하는 응답까지 읽는다', async () => {
    let asked = 0;
    const s = server((k) =>
      k.includes('/jobs/')
        ? { body: { state: 'failed', code: 'photo_integrity', error: '서버 문장' } }
        : ++asked === 1
          ? { status: 202, body: { id: 'eval_8', state: 'running', stage: 'waiting' } }
          : {
              status: 409,
              body: {
                code: 'photo_integrity',
                message: '서버 문장',
                details: { evaluationPhoto: 'a.png', changed: 'photo' },
              },
            },
    );
    await expect(
      settledResults(new Http({ fetch: s.fetchImpl }), 'p1', '/projects/p1/models/m/results', 1),
    ).rejects.toMatchObject({
      code: 'photo_integrity',
      message: expect.stringContaining('a.png') as string,
    });
    expect(s.calls).toHaveLength(3);
  });
  it('작업이 거듭 실패하면 그 이유로 끝난다', async () => {
    const s = server((k) =>
      k.includes('/jobs/')
        ? { body: { state: 'failed', code: 'engine_error', error: '평가에 실패했습니다.' } }
        : { status: 202, body: { id: 'eval_9', state: 'running', stage: 'waiting' } },
    );
    await expect(
      settledResults(new Http({ fetch: s.fetchImpl }), 'p1', '/projects/p1/models/m/results', 1),
    ).rejects.toBeInstanceOf(ApiError);
    expect(s.calls).toHaveLength(3);
  });
  it('끝난 작업 뒤에 같은 모델이 다시 202이면 평가하지 못한 것으로 끝낸다', async () => {
    let jobs = 0;
    const s = server((k) =>
      k.includes('/jobs/')
        ? { body: { state: 'done', result: { modelId: 'm' } } }
        : {
            status: 202,
            body: { id: `eval_${++jobs}`, state: 'running', stage: 'waiting', modelId: 'm' },
          },
    );
    await expect(
      settledResults(new Http({ fetch: s.fetchImpl }), 'p1', '/projects/p1/models/m/results', 1),
    ).rejects.toMatchObject({ code: 'evaluation_failed', message: '평가하지 못했습니다.' });
    expect(s.calls).toHaveLength(3);
  });
  it('어느 조회든 작업을 기다리고, 모델 두 개의 평가는 차례로 기다린다', async () => {
    const models = ['now', 'next'];
    const s = server((k) => {
      if (k.includes('/jobs/')) return { body: { state: 'done', result: {} } };
      const modelId = models.shift();
      return modelId
        ? {
            status: 202,
            body: {
              id: `eval_${modelId}`,
              projectId: 'p1',
              state: 'running',
              stage: 'waiting',
              modelId,
            },
          }
        : { body: { warning: null } };
    });
    const path = '/projects/p1/models/next/designation-preview';
    await expect(new Http({ fetch: s.fetchImpl, pollMs: 1 }).get(path)).resolves.toEqual({
      warning: null,
    });
    expect(s.calls).toEqual([
      `GET ${path}`,
      'GET /projects/p1/jobs/eval_now',
      `GET ${path}`,
      'GET /projects/p1/jobs/eval_next',
      `GET ${path}`,
    ]);
  });
  it('고정한 사진의 비교도 작업 번호를 받은 뒤 결과까지 기다린다', async () => {
    const result = {
      activeModelId: 'a',
      candidateId: 'b',
      items: [{ decisionId: 'd', truth: 'NG', predictions: { a: 'OK', b: 'REVIEW' } }],
      correct: { a: 0, b: 0 },
    };
    const s = server((k) =>
      k.startsWith('POST')
        ? { status: 202, body: { id: 'eval_2', state: 'running', stage: 'evaluating' } }
        : { body: { state: 'done', result } },
    );
    const api = createHttpApi({ fetch: s.fetchImpl, pollMs: 1 });
    const stages: string[] = [];
    await expect(api.field!.compare('p1', 'b', (st) => stages.push(st))).resolves.toEqual(result);
    expect(stages).toEqual(['evaluating']);
    expect(s.calls).toEqual(['POST /projects/p1/field/compare/b', 'GET /projects/p1/jobs/eval_2']);
  });
  it.each(['failed', 'stopped', 'disk_nearly_full'])(
    '고정한 사진 비교 중 %s 응답을 안내한다',
    async (state) => {
      const s = server((k) =>
        k.startsWith('POST')
          ? { status: 202, body: { id: 'eval_3', state: 'running', stage: 'waiting' } }
          : state === 'disk_nearly_full'
            ? { status: 507, body: { code: state } }
            : { body: { state, code: 'original_changed', error: '평가 원본이 변경되었습니다.' } },
      );
      const api = createHttpApi({ fetch: s.fetchImpl, pollMs: 1 });
      await expect(api.field!.compare('p1', 'b')).rejects.toMatchObject({
        code: state === 'disk_nearly_full' ? state : 'original_changed',
        message: expect.stringMatching(state === 'disk_nearly_full' ? /공간/ : /원본/) as string,
      });
      expect(s.calls).toHaveLength(2);
    },
  );
  it('202이면 작업을 조회해 끝난 결과를 돌려주고 단계를 알린다', async () => {
    let polls = 0;
    const s = server((k) => {
      if (k === 'POST /projects/p1/models/compare')
        return {
          status: 202,
          body: {
            id: 'e1',
            projectId: 'p1',
            kind: 'comparison',
            state: 'running',
            stage: 'waiting',
          },
        };
      if (k === 'GET /projects/p1/jobs/e1') {
        polls += 1;
        return polls < 2
          ? { body: { id: 'e1', kind: 'comparison', state: 'running', stage: 'evaluating' } }
          : {
              body: {
                id: 'e1',
                kind: 'comparison',
                state: 'done',
                stage: 'done',
                result: { split: 'test', comparability: 'same_photos', models: [] },
              },
            };
      }
      return { status: 404, body: {} };
    });
    const api = createHttpApi({ fetch: s.fetchImpl, pollMs: 1 });
    const stages: string[] = [];
    const r = await api.compareModels('p1', ['a', 'b'], (st) => stages.push(st));
    expect(r.comparability).toBe('same_photos');
    expect(stages).toEqual(['waiting', 'evaluating']);
  });
  it('작업이 실패하면 서버가 말한 이유로 알린다', async () => {
    const s = server((k) =>
      k.startsWith('POST')
        ? {
            status: 202,
            body: {
              id: 'e2',
              projectId: 'p1',
              kind: 'reevaluation',
              state: 'running',
              stage: 'waiting',
            },
          }
        : {
            body: {
              id: 'e2',
              kind: 'reevaluation',
              state: 'failed',
              stage: 'failed',
              code: 'no_test_photos',
              error: '학습 때 분리한 시험 사진이 없습니다.',
            },
          },
    );
    const api = createHttpApi({ fetch: s.fetchImpl, pollMs: 1 });
    await expect(api.evaluations!.run('p1', 'm1')).rejects.toMatchObject({
      code: 'no_test_photos',
      message: expect.stringContaining('다시 평가할 수 없습니다') as string,
    });
  });
  it('바로 끝나면(201) 기록 한 건을 화면의 모양으로 준다', async () => {
    const s = server(() => ({
      status: 201,
      body: {
        id: 'r1',
        modelId: 'm1',
        manifestDigest: 'd2',
        trainingManifestDigest: 'd1',
        label: '현재 이름표로 다시 평가',
        evaluatedAt: 1_700_000_000,
        evaluatedBy: '민수',
        originalTotal: 20,
        evaluated: 17,
        excluded: 3,
        exclusions: { a: 'removed', b: 'replaced', c: 'unlabelled' },
        coverage: 0.85,
        partial: true,
        rankingAllowed: false,
        metrics: { modelId: 'm1', total: 17, correct: 15 },
      },
    }));
    const api = createHttpApi({ fetch: s.fetchImpl, pollMs: 1 });
    const r = await api.evaluations!.run('p1', 'm1');
    expect(r).toMatchObject({ evaluated: 17, partial: true, metrics: { total: 17, correct: 15 } });
    expect(s.calls).toEqual(['POST /projects/p1/models/m1/evaluations']);
    await api.evaluations!.run('p1', 'm1', undefined, 0);
    expect(s.calls[1]).toBe('POST /projects/p1/models/m1/evaluations?expectedRegionRevision=0');
  });
});

describe('다시 평가한 사진', () => {
  it.each([true, false])(
    '저장한 모델의 사진만 요청하고 원본 내보내기 허용 여부를 따른다 (%s)',
    async (canExport) => {
      const s = server(() => ({
        body: {
          total: 52,
          canExport,
          items: [
            {
              id: 'p',
              name: '확인.png',
              truth: ['점'],
              width: 4096,
              height: 2048,
              modelVerdict: 'OK',
              verdict: 'REVIEW',
            },
          ],
        },
      }));
      const api = createHttpApi({ fetch: s.fetchImpl });
      const result = await api.evaluations!.missedPhotos!('a', 'm', 'old', 50, 1);
      expect(s.calls).toEqual([
        'GET /projects/a/models/m/evaluations/old/missed?offset=50&limit=1',
      ]);
      await api.evaluations!.missedPhotos!('a', 'm', 'old', 50, 1, 'wrong');
      expect(s.calls[1]).toBe(
        'GET /projects/a/models/m/evaluations/old/missed?offset=50&limit=1&metric=wrong',
      );
      const prefix = '/api/v2/projects/a/models/m/evidence/photos/p/';
      expect(result.items[0]).toMatchObject({
        id: 'p',
        file: '확인.png',
        truth: ['점'],
        modelVerdict: 'OK',
        verdict: 'REVIEW',
        url: prefix + 'thumbnail',
        preview: prefix + 'preview',
        original: { url: prefix + (canExport ? 'original' : 'preview') },
      });
    },
  );
});

describe('학습 자료와 지금의 차이', () => {
  it('배정만 바뀐 장수는 수정 장수에 포함하고 구별할 수 없는 경우와 0장을 나눈다', () => {
    for (const splitOnlyCount of [1, 0, null]) {
      expect(
        inputChangesFromServer([
          {
            modelId: 'm',
            manifestDigest: 'd',
            running: false,
            active: true,
            added: [],
            removed: [],
            edited: ['a', 'b'],
            splitOnlyCount,
            count: 2,
          },
        ])?.[0],
      ).toMatchObject({ edited: 2, splitOnlyCount, count: 2 });
    }
  });
  it('사진 id 목록을 장수로 바꾼다', () => {
    expect(
      inputChangesFromServer([
        {
          modelId: 'm',
          manifestDigest: 'd',
          running: true,
          active: false,
          added: ['a'],
          removed: [],
          edited: ['b', 'c'],
          count: 3,
        },
      ]),
    ).toEqual([
      { modelId: 'm', running: true, active: false, added: 1, removed: 0, edited: 2, count: 3 },
    ]);
    expect(inputChangesFromServer(undefined)).toBeUndefined();
  });
});

describe('맡은 확인', () => {
  it('맡기 해제는 기본적으로 내 배정만 풀고, 관리자는 목록에 표시된 사람과 시각을 함께 보낸다', async () => {
    const sent: unknown[] = [];
    const access = projectAccessHttp(
      new Http({
        fetch: async (_input, init) => {
          sent.push(JSON.parse(String(init?.body)));
          return new Response('{}', { status: 200 });
        },
      }),
    );
    const self = { item: 'photo/q', action: 'release' as const };
    const claim = { claimedBy: '담당자', claimedAt: '2026-01-23T12:42:13.720090Z' };
    await access.act('p', self);
    await access.act('p', { ...self, expectedClaim: expectedClaim(claim) });
    expect(sent).toEqual([
      { ...self, expectedClaim: 'mine' },
      { ...self, expectedClaim: claim },
    ]);
  });

  it('라인 사진 한 장을 찾아 같은 결정 번호의 원본과 확정 경로를 사용한다', async () => {
    const s = server(() => ({ body: { items: [], counts: {} } }));
    const access = projectAccessHttp(new Http({ fetch: s.fetchImpl }));
    await access.queue('p1', { kind: 'line', summary: true, focus: 'line/old-2' });
    await access.queue('p1', { kind: 'second', summary: true, source: 'inspection' });
    await access.queue('p1', { claimedOnly: true });
    await access.queue('p1', { kind: 'line', page: { offset: 12, limit: 13 } });
    expect(access.linePhotoUrl!('p1', 'old-2')).toBe(
      '/api/v2/projects/p1/line-decisions/old-2/photo',
    );
    await access.confirmLine!('p1', 'old-2', { revision: 3, verdict: null });
    expect(s.calls).toEqual([
      'GET /projects/p1/review?summary=true&kind=line&focus=line%2Fold-2',
      'GET /projects/p1/review?summary=true&kind=second&source=inspection',
      'GET /projects/p1/review?claimedOnly=true',
      'GET /projects/p1/review?kind=line&limit=13&offset=12',
      'PUT /projects/p1/line-decisions/old-2/confirmation',
    ]);
  });

  it('담당자는 다른 사람이 맡은 항목까지 묻고, 넘겨받기와 지금 비율을 쓴다', async () => {
    const s = server((k) =>
      k === 'GET /projects/p1/review/settings'
        ? { body: { secondCheckPercent: 30 } }
        : k.startsWith('GET /projects/p1/review')
          ? { body: { items: [], counts: {} } }
          : { body: { item: 'photo/a', claimedBy: '나', claimedAt: '2026-12-03T05:00:00Z' } },
    );
    const access = projectAccessHttp(new Http({ fetch: s.fetchImpl }));
    await access.queue('p1', { includeClaimed: true });
    expect((await access.checkSettings!('p1')).secondCheckPercent).toBe(30);
    await access.act('p1', { item: 'photo/a', action: 'takeover', note: '교대' });
    await access.reviewPace!('p1', '2026-12-01T00:00:00.000Z', '2026-12-08T00:00:00.000Z');
    expect(s.calls).toEqual([
      'GET /projects/p1/review?includeClaimed=true',
      'GET /projects/p1/review/settings',
      'POST /projects/p1/review/actions',
      'GET /projects/p1/review-pace?start=2026-12-01T00%3A00%3A00.000Z&end=2026-12-08T00%3A00%3A00.000Z',
    ]);
  });
});

describe('허용량과 통보 주소 거절', () => {
  it('업로드 허용량은 언제 다시 올릴 수 있는지 말한다', () => {
    const text = friendlyMessage('upload_quota', '…', { retryAfterSeconds: 3 * 3600 + 20 * 60 });
    expect(text).toContain('약 3시간 20분 뒤');
    expect(text).toContain('파일 수나 용량');
    expect(text).not.toContain('하루');
    expect(friendlyMessage('upload_quota', '…', { retryAfterSeconds: null })).toContain(
      '폴더를 나눠',
    );
    expect(friendlyMessage('job_quota', '…')).toContain('작업이 하나 끝나면');
  });
  it('사내망 수신 주소는 허용 목록 등록을 요청하라고 한다', () => {
    expect(
      friendlyMessage('invalid_url', '설치 관리자가 MES 수신처를 허용 목록에 등록해야 합니다.'),
    ).toContain('통보 허용 목록에 등록');
    expect(friendlyMessage('invalid_url', '인증 정보 없는 HTTPS 주소를 입력하십시오.')).toContain(
      '사용자 이름이나 암호',
    );
    // 서버 자신은 허용 목록에 넣어도 쓸 수 없고, 이름을 찾지 못한 것은 또 다르다
    const loop = friendlyMessage('invalid_url', '서버 자체 주소 또는 통보 금지 대역입니다.');
    expect(loop).toContain('허용 목록에 등록해도 쓸 수 없으므로');
    expect(loop).not.toContain('사용자 이름이나 암호');
    expect(friendlyMessage('invalid_url', '수신 주소를 확인할 수 없습니다.')).toContain(
      '이름을 찾지',
    );
    expect(friendlyMessage('invalid_url', '새 이유')).toContain('이유: 새 이유');
  });
});

describe('작은 결함용 타일', () => {
  const ranges = { tileSize: [0, 256, 512, 640, 768, 1024], tileOverlap: [0, 384] };
  it('켤 때 검출은 1024/256, 분할은 512/128에서 시작한다', () => {
    expect(defaultTiles('location', ranges)).toEqual({ size: '1024', overlap: '256' });
    expect(defaultTiles('segmentation', ranges)).toEqual({ size: '512', overlap: '128' });
  });
  it('겹침은 타일보다 작고 서버 범위 안이어야 한다', () => {
    expect(buildTiles({ size: '512', overlap: '128' }, ranges)).toEqual({
      options: { tileSize: 512, tileOverlap: 128 },
      error: null,
    });
    expect(buildTiles({ size: '256', overlap: '300' }, ranges).error).not.toBeNull();
    expect(buildTiles({ size: '1024', overlap: '400' }, ranges).error).not.toBeNull();
    expect(buildTiles({ size: '0', overlap: '0' }, ranges).error).not.toBeNull();
  });
});
