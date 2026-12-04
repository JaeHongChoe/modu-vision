import { describe, expect, it } from 'vitest';
import { createHttpApi } from './index';
import { projectAccessHttp } from '../projectAccess';
import { Http } from './client';
import { friendlyMessage } from '../errors';
import { inputChangesFromServer } from './evaluationHttp';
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
  it('서버가 알리지 않거나 묻지 못하면 숨긴다', async () => {
    const api = createHttpApi({
      fetch: server(() => ({ status: 500, body: {} })).fetchImpl,
    });
    expect((await api.getSampleInfo()).available).toBe(false);
  });
});

describe('비교와 다시 평가의 202', () => {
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
  });
});

describe('학습 자료와 지금의 차이', () => {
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
    expect(s.calls).toEqual([
      'GET /projects/p1/review?includeClaimed=true',
      'GET /projects/p1/review/settings',
      'POST /projects/p1/review/actions',
    ]);
  });
});

describe('허용량과 통보 주소 거절', () => {
  it('업로드 허용량은 언제 다시 올릴 수 있는지 말한다', () => {
    const text = friendlyMessage('upload_quota', '…', { retryAfterSeconds: 3 * 3600 + 20 * 60 });
    expect(text).toContain('약 3시간 20분 뒤');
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
