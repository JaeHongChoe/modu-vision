import { describe, expect, it } from 'vitest';
import { buildZip } from '../../domain/zip';
import { ApiError } from '../types';
import { createHttpApi } from './index';

type Handler = (key: string, init: RequestInit) => unknown;

function fakeServer(handler: Handler) {
  const calls: { method: string; url: string; body?: unknown }[] = [];
  const fetchImpl = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input).replace('/api/v2', '');
    const method = init.method ?? 'GET';
    calls.push({
      method,
      url,
      ...(typeof init.body === 'string' ? { body: JSON.parse(init.body) as unknown } : {}),
    });
    const out = handler(`${method} ${url}`, init);
    if (out instanceof Response) return out;
    return new Response(JSON.stringify(out), { status: 200 });
  }) as typeof fetch;
  return { calls, fetchImpl };
}

const trained = (task: string, over: Record<string, unknown> = {}) => ({
  id: 'p1',
  name: 'n',
  task,
  createdAt: null,
  variant: null,
  resume: 'results',
  photoCount: 4,
  labels: [],
  latestJob: { id: 'j1', kind: 'training', state: 'done' },
  latestModelId: 'm1',
  coverUrl: null,
  ...over,
});

const segCounts = {
  total: 2,
  reviewed: 1,
  photosPerClass: { 균열: 1, 휨: 0 },
  train: 1,
  val: 0,
  test: 0,
  ready: false,
  code: 'not_enough_masks',
  reason: '사진 10장 이상을 확인하고 불량 영역을 표시하세요.',
  warnings: [{ cls: '균열', count: 1 }],
};
const segPhoto = (id: string) => ({
  id,
  name: `${id}.png`,
  thumbnailUrl: `/t/${id}`,
  label: null,
  split: null,
  width: 96,
  height: 64,
  originalUrl: `/o/${id}`,
  maskUrl: `/m/${id}`,
  maskClasses: ['균열'],
  revision: 3,
  reviewed: true,
});

describe('영역 분할 어댑터', () => {
  it('프로젝트를 만들 때 task를 segmentation으로 보내고, 목록에 나온다', async () => {
    const s = fakeServer((k) =>
      k.startsWith('POST') ? trained('segmentation') : { items: [trained('segmentation')] },
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const p = await api.createProject({ task: 'segmentation', name: 'x' });
    expect(s.calls[0]?.body).toEqual({ name: 'x', task: 'segmentation' });
    expect(p.task).toBe('segmentation');
    expect((await api.listProjects()).map((x) => x.task)).toEqual(['segmentation']);
  });

  it('문자 읽기와 사진 복원 프로젝트도 목록(오늘의 이어하기)에 나온다', async () => {
    const s = fakeServer(() => ({
      items: [
        trained('text_reading', { id: 'r1' }),
        trained('image_enhancement', { id: 'e1' }),
        trained('something_else', { id: 'x1' }),
      ],
    }));
    const api = createHttpApi({ fetch: s.fetchImpl });
    expect((await api.listProjects()).map((x) => x.task)).toEqual(['reading', 'enhancement']);
  });

  it('사진과 마스크 정보를 데이터셋으로 읽고 준비 상태의 이유를 화면 문장으로 바꾼다', async () => {
    const s = fakeServer((k) =>
      k.includes('/photos/counts')
        ? { counts: segCounts, duplicateCount: 0 }
        : {
            items: [segPhoto('a'), segPhoto('b')],
            nextCursor: null,
            counts: segCounts,
            duplicateCount: 0,
          },
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const ds = await api.getDataset('p1');
    if (ds.kind !== 'segmentation') throw new Error('segmentation 데이터셋이어야 한다');
    expect(ds.classes).toEqual(['균열', '휨']);
    expect(ds.photos[0]?.original).toEqual({ url: '/o/a', width: 96, height: 64 });
    expect(ds.masks.a).toMatchObject({ revision: 3, reviewed: true, classes: ['균열'], width: 96 });
    expect(ds.readiness.reason).toContain('10장 이상');
    expect(ds.readiness.warnings).toEqual([{ cls: '균열', count: 1 }]);
  });

  it('마스크 저장은 PUT이며 서버의 revision·획 그대로 보내고, 응답으로 마스크를 갱신한다', async () => {
    const s = fakeServer((k) =>
      k.startsWith('PUT')
        ? {
            photo: { ...segPhoto('a'), revision: 4, defectPixels: { 균열: 9 } },
            counts: { ...segCounts, reviewed: 2 },
          }
        : {},
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const edit = {
      revision: 3,
      reviewed: true,
      base: 'current' as const,
      strokes: [
        {
          kind: 'brush' as const,
          cls: '균열',
          points: [[1, 2]] as [number, number][],
          diameter: 3,
        },
      ],
    };
    const r = await api.saveMask('p1', 'a', edit);
    expect(s.calls[0]).toMatchObject({
      method: 'PUT',
      url: '/projects/p1/photos/a/mask',
      body: edit,
    });
    expect(r.mask.revision).toBe(4);
    expect(r.mask.defectPixels).toEqual({ 균열: 9 });
    expect(r.readiness.reviewed).toBe(2);
  });

  it('서버가 거절한 revision_conflict는 같은 code의 formal 문장으로 알린다', async () => {
    const s = fakeServer(
      () =>
        new Response(
          JSON.stringify({ code: 'revision_conflict', message: '최신 마스크를 다시 여세요.' }),
          {
            status: 409,
          },
        ),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    await expect(
      api.saveMask('p1', 'a', { revision: 1, reviewed: true, base: 'current', strokes: [] }),
    ).rejects.toMatchObject({
      code: 'revision_conflict',
      message: expect.stringContaining('다시'),
    });
  });

  it('보관한 마스크와 정답 박스를 읽을 때 편집 중인 자료로 대체하지 않습니다', async () => {
    const base = '/api/v2/projects/p1/models/m1/evidence/photos/a';
    for (const task of ['segmentation', 'detection']) {
      const row = { photoId: 'a', name: 'part.png', width: 300, height: 400 };
      const s = fakeServer((k) =>
        k.endsWith('/results')
          ? {
              manifestDigest: 'saved',
              modelId: 'm1',
              stale: false,
              perClass: {},
              split: 'val',
              usedForSelection: true,
              totalPhotos: 1,
              mistakes: [
                {
                  ...row,
                  truthBoxes: [{ id: 'b', cls: '점', x: 75, y: 80, w: 30, h: 40 }],
                  missed: [],
                  false: [],
                },
              ],
              photos: [{ ...row, maskClasses: ['점', '선'], truthMaskClasses: ['선'] }],
            }
          : trained(task),
      );
      const r = await createHttpApi({ fetch: s.fetchImpl }).getResults('p1');
      if (task === 'segmentation')
        expect(r.segmentation?.photos[0]).toMatchObject({
          thumbnailUrl: base + '/thumbnail',
          previewUrl: base + '/preview',
          maskUrl: base + '/mask',
          originalUrl: base + '/original',
          truthMaskClasses: ['선'],
        });
      else {
        const mistake = r.detection?.mistakes[0];
        expect(mistake?.photo).toMatchObject({
          url: base + '/thumbnail',
          preview: base + '/preview',
          original: { url: base + '/original' },
        });
        expect(mistake?.marks).toMatchObject([{ tone: 'accent', x: 25, y: 20, w: 10, h: 10 }]);
      }
      expect(s.calls.filter((c) => c.url.endsWith('/results'))).toHaveLength(1);
      expect(s.calls.some((c) => c.url.includes('/photos'))).toBe(false);
    }
  });

  it('결과의 사진에는 사진 id로 섬네일·크게 보기·정답 마스크 주소를 만든다', async () => {
    const s = fakeServer((k) =>
      k.endsWith('/results')
        ? {
            modelId: 'm1',
            stale: false,
            threshold: 0.6,
            passEvidence: {
              defectiveValidationPhotos: 0,
              falsePasses: 0,
              zeroMissUpper95AtFixedThreshold: null,
              allowAutomaticPass: false,
            },
            perClass: {},
            photos: [
              {
                photoId: 'a',
                name: 'a.png',
                split: 'test',
                defective: true,
                score: 0.2,
                verdictAtThreshold: 'OK',
                verdict: 'REVIEW',
                perClass: {},
                missedRegions: [],
                falseRegions: [],
              },
            ],
          }
        : trained('segmentation'),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const r = await api.getResults('p1');
    const p = r.segmentation?.photos[0];
    expect(p?.thumbnailUrl).toBe('/api/v2/projects/p1/photos/a/thumbnail');
    expect(p?.previewUrl).toBe('/api/v2/projects/p1/photos/a/preview');
    expect(p?.maskUrl).toBe('/api/v2/projects/p1/photos/a/mask');
    expect(r.segmentation?.passEvidence.allowAutomaticPass).toBe(false);
  });
});

describe('폴더 검사 어댑터', () => {
  const run = {
    id: 'r1',
    modelId: 'm1',
    mode: 'inspection',
    classes: ['OK', 'NG'],
    state: 'running',
    total: 10,
    processed: 2,
    counts: { OK: 2 },
    reviewCount: 0,
  };

  it('가장 최근 모델로 등록 폴더 검사를 시작하고, 시작하면 검사 상태를 읽어 돌려준다', async () => {
    const s = fakeServer((k) =>
      k === 'POST /projects/p1/models/m1/inspections/folder'
        ? { id: 'r1', modelId: 'm1', mode: 'inspection' }
        : k === 'GET /projects/p1/inspections/r1'
          ? run
          : trained('classification'),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const r = await api.startInspection('p1', {
      kind: 'folder',
      folder: '2라인 입고',
      folderMark: 'input',
    });
    const post = s.calls.find((c) => c.method === 'POST');
    expect(post?.body).toEqual({ folder: '2라인 입고', folderMark: 'input' });
    expect(r).toMatchObject({ id: 'r1', processed: 2, total: 10 });
  });

  it('화면의 결과와 다른 모델로 개별 판정과 축 정렬을 요청하지 않고 그래프도 같은 모델에서 가져온다', async () => {
    const s = fakeServer((k) =>
      k.endsWith('/evaluation-charts')
        ? { modelId: 'm1' }
        : trained('detection', { activeModelId: 'm2' }),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const input = {
      file: new File(['bytes'], 'part.png'),
      expected: { modelId: 'm1', trial: false },
    };
    await expect(api.judgePhoto('p1', input)).rejects.toMatchObject({
      code: 'inspection_policy_changed',
    });
    await expect(api.alignedCrop('p1', input)).rejects.toMatchObject({
      code: 'inspection_policy_changed',
    });
    await expect(api.evaluationCharts!('p1', 'm1')).resolves.toMatchObject({ modelId: 'm1' });
    expect(s.calls.filter((c) => c.url.includes('/models/')).map((c) => c.url)).toEqual([
      '/projects/p1/models/m1/evaluation-charts',
    ]);
  });

  it('만들기 직전이나 생성 중 운영 모델이 바뀌면 다른 패키지를 제시하지 않는다', async () => {
    let active = 'm2';
    let builds = 0;
    const s = fakeServer((k) => {
      if (k.endsWith('/package')) {
        builds++;
        active = 'm2';
        return new Response(new Blob(['bytes']));
      }
      return trained('classification', { activeModelId: active });
    });
    const api = createHttpApi({ fetch: s.fetchImpl });
    const build = () =>
      api.buildModelPackage('p1', undefined, undefined, { modelId: 'm1', trial: false });
    await expect(build()).rejects.toMatchObject({ code: 'inspection_policy_changed' });
    expect(builds).toEqual(0);
    active = 'm1';
    await expect(build()).rejects.toMatchObject({ code: 'inspection_policy_changed' });
    expect(builds).toEqual(1);
    expect(s.calls.filter((c) => c.url.endsWith('/package')).map((c) => c.url)).toEqual([
      '/projects/p1/models/m1/package',
    ]);
  });

  it('같은 모델도 비운영 검사에서 운영 모델로 바뀌면 다시 확인하고, 확인한 시점으로만 접수한다', async () => {
    const submitted: (string | null)[] = [];
    const s = fakeServer((key, init) => {
      if (key.startsWith('POST')) {
        submitted.push(new Headers(init.headers).get('If-Match'));
        return { id: 'r1' };
      }
      if (key === 'GET /projects/p1/inspections/r1') return run;
      return new Response(JSON.stringify(trained('classification', { activeModelId: 'm1' })), {
        headers: { ETag: '"v2"' },
      });
    });
    const api = createHttpApi({ fetch: s.fetchImpl });
    const source = { kind: 'folder' as const, folder: '검사' };
    const expected = { modelId: 'm1', trial: false, revision: '"v2"' };
    for (const changed of [{ trial: true }, { modelId: 'm2' }, { revision: '"v1"' }]) {
      const old = { ...expected, ...changed };
      await expect(api.startInspection('p1', source, old)).rejects.toMatchObject({
        code: 'inspection_policy_changed',
      });
      await expect(api.site!.startWatch('p1', { folder: '검사' }, old)).rejects.toMatchObject({
        code: 'inspection_policy_changed',
      });
    }
    expect(submitted).toEqual([]);
    await api.startInspection('p1', source, expected);
    await api.startInspection('p1', { kind: 'upload', files: [] }, expected);
    await api.site!.startWatch('p1', { folder: '검사' }, expected);
    expect(submitted).toEqual(['"v2"', '"v2"', '"v2"']);
  });

  it('학습한 모델이 없으면 시작하지 않는다', async () => {
    const s = fakeServer(() => trained('classification', { latestModelId: null, latestJob: null }));
    const api = createHttpApi({ fetch: s.fetchImpl });
    await expect(api.startInspection('p1', { kind: 'folder', folder: 'a' })).rejects.toMatchObject({
      code: 'model-not-ready',
    });
  });

  it('결과 목록은 판정과 다음 쪽 번호를 쿼리로 보낸다', async () => {
    const s = fakeServer(() => ({ items: [], nextCursor: null }));
    const api = createHttpApi({ fetch: s.fetchImpl });
    await api.listInspectionRows('p1', 'r1', { verdict: 'REVIEW', after: 12, limit: 50 });
    expect(s.calls[0]?.url).toBe(
      '/projects/p1/inspections/r1/photos?verdict=REVIEW&after=12&limit=50',
    );
    await api.listInspectionRows('p1', 'r1', { verdict: 'NG', current: true, order: 'defect' });
    expect(s.calls[1]?.url).toBe(
      '/projects/p1/inspections/r1/photos?verdict=NG&current=true&order=defect&after=0&limit=100',
    );
    await api.listInspectionRows('p1', 'r1', { awaitingSecond: true, after: 34, limit: 10 });
    expect(s.calls[2]?.url).toBe(
      '/projects/p1/inspections/r1/photos?awaitingSecond=true&after=34&limit=10',
    );
    await api.listInspectionRows('p1', 'r1', { awaitingSecond: true, before: 85, limit: 10 });
    expect(s.calls[3]?.url).toBe(
      '/projects/p1/inspections/r1/photos?awaitingSecond=true&before=85&after=0&limit=10',
    );
  });

  it('확정 본문에는 사진이 화면에 보인 시간을 정수 밀리초로 넣고, 잴 수 없으면 뺀다', async () => {
    const s = fakeServer(() => ({}));
    const api = createHttpApi({ fetch: s.fetchImpl });
    const policyRevision = 'a'.repeat(64);
    await api.decideInspection('p1', 'r1', 7, 'OK', {
      revision: 0,
      policyRevision,
      visibleMs: 1234.7,
    });
    await api.decideInspection('p1', 'r1', 8, 'NG', {
      revision: 0,
      policyRevision,
      visibleMs: NaN,
    });
    await api.decideInspection('p1', 'r1', 9, 'NG', { revision: 0, policyRevision, visibleMs: -5 });
    await api.decideInspection('p1', 'r1', 10, 'NG', { revision: 0, policyRevision });
    expect(s.calls.map((c) => (c.body as { visibleMs?: number }).visibleMs)).toEqual([
      1234,
      undefined,
      undefined,
      undefined,
    ]);
  });

  it('재검 확정·중지·복사는 서버 경로로 보낸다', async () => {
    const s = fakeServer(() => ({}));
    const api = createHttpApi({ fetch: s.fetchImpl });
    const policyRevision = 'a'.repeat(64);
    await api.decideInspection('p1', 'r1', 7, 'NG', { revision: 0, policyRevision });
    await api.undoInspection('p1', 'r1', 7, { revision: 1, policyRevision });
    await api.undoInspection('p1', 'r1', 7, { revision: 1, policyRevision, records: 'undo' });
    await api.cancelInspection('p1', 'r1');
    await api.copyInspection('p1', 'r1', '검사 보관', 'output');
    expect(s.calls.map((c) => `${c.method} ${c.url}`)).toEqual([
      'POST /projects/p1/inspections/r1/photos/7/decision',
      `DELETE /projects/p1/inspections/r1/photos/7/decision?revision=1&policyRevision=${policyRevision}`,
      // 화면이 알린 기록을 함께 보낸다. 서버는 다른 것을 기록하게 되면 거절한다.
      `DELETE /projects/p1/inspections/r1/photos/7/decision?revision=1&policyRevision=${policyRevision}&records=undo`,
      'POST /projects/p1/inspections/r1/cancel',
      'POST /projects/p1/inspections/r1/copy',
    ]);
    // 확정은 행의 기록 번호와 검사 기준 번호를 함께 보낸다 (오래된 저장은 서버가 409로 거절한다).
    expect(s.calls[0]?.body).toEqual({ decision: 'NG', revision: 0, policyRevision });
    expect(s.calls[4]?.body).toEqual({ folder: '검사 보관', folderMark: 'output' });
  });

  it('확정을 차례로 보내며 먼저 보낸 판정이 지연되거나 거절돼도 사진 조회와 뒤의 확정이 막히지 않는다', async () => {
    const sent: number[] = [];
    const guards: unknown[] = [];
    const release = new Map<number, (response: Response) => void>();
    const started = new Map<number, () => void>();
    const photos = Array.from({ length: 9 }, (_, i) => i + 1);
    const arrival = photos.map((row) => new Promise<void>((resolve) => started.set(row, resolve)));
    const fetch = (async (input, init) => {
      const match = /\/photos\/(\d+)\/decision$/.exec(String(input));
      if (!match) return Response.json({ items: [], nextCursor: null });
      const row = Number(match[1]);
      sent.push(row);
      started.get(row)!();
      guards.push(JSON.parse(String(init?.body)));
      return new Promise<Response>((resolve) => release.set(row, resolve));
    }) as typeof globalThis.fetch;
    const api = createHttpApi({ fetch });
    const guard = { revision: 2, policyRevision: 'a'.repeat(64) };
    const results = Promise.allSettled(
      photos.map((id) => api.decideInspection('p1', 'r1', id, id % 2 ? 'NG' : 'OK', guard)),
    );
    const original = { ...guard };
    guard.revision++;
    guard.policyRevision = 'b'.repeat(64);
    const finish = (id: number) => release.get(id)!(Response.json({ id }));
    expect(sent).toEqual(photos.slice(0, 4));
    // 아직 한 장도 저장되지 않았지만 다음 사진 쪽은 막히지 않는다.
    await expect(api.listInspectionRows('p1', 'r1')).resolves.toMatchObject({ items: [] });
    release.get(2)!(
      Response.json({ code: 'revision_conflict', message: '확인 필요' }, { status: 409 }),
    );
    await arrival[4];
    expect(sent).toEqual(photos.slice(0, 5));
    // 첫 사진은 끝까지 대기시킨다. 응답 순서와 관계없이 요청 본문·순서·대상은 고정된다.
    for (const id of photos.slice(2)) {
      await arrival[id - 1];
      finish(id);
    }
    finish(1);
    const settled = await results;
    expect(sent).toEqual(photos);
    expect(guards).toEqual(photos.map((id) => ({ ...original, decision: id % 2 ? 'NG' : 'OK' })));
    expect(settled[1]).toMatchObject({ status: 'rejected', reason: { code: 'revision_conflict' } });
    expect(settled.filter((r) => r.status === 'fulfilled')).toHaveLength(8);
  });

  it('이미 확정된 재검은 formal 문장과 code를 그대로 알린다', async () => {
    const s = fakeServer(
      () =>
        new Response(JSON.stringify({ code: 'already_decided', message: '재검 대기 중인...' }), {
          status: 409,
        }),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const err = await api
      .decideInspection('p1', 'r1', 7, 'OK', { revision: 0, policyRevision: 'a'.repeat(64) })
      .catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).code).toBe('already_decided');
    expect((err as ApiError).message).toContain('확정');
  });

  it('사진 주소와 결과 파일 주소는 서버 경로다', () => {
    const api = createHttpApi({ fetch: fakeServer(() => ({})).fetchImpl });
    expect(api.inspectionImageUrl('p1', 'r1', 4, true)).toBe(
      '/api/v2/projects/p1/inspections/r1/photos/4/image?overlay=true',
    );
    expect(api.inspectionImageUrl('p1', 'r1', 4, false)).toBe(
      '/api/v2/projects/p1/inspections/r1/photos/4/image',
    );
    expect(api.inspectionCsvUrl('p1', 'r1')).toBe(`/api/v2/projects/p1/inspections/r1/results.csv`);
  });
});

describe('모델 패키지 어댑터', () => {
  const enc = new TextEncoder();
  const zip = buildZip([
    { name: 'model.onnx', data: new Uint8Array(10) },
    {
      name: 'metadata.json',
      data: enc.encode(
        JSON.stringify({
          engine: 'GetiTune',
          classes: ['양품', '불량'],
          input_size: [224, 224],
          mean: [0.5, 0.5, 0.5],
          std: [0.2, 0.2, 0.2],
          policy: { threshold: 0.6, suspendOK: true, normal: ['양품'] },
        }),
      ),
    },
    { name: 'LICENCE.txt', data: enc.encode('가중치 이용 안내') },
  ]);

  it('패키지를 받아 파일 목록, 입력 규격, 이용 안내를 읽는다', async () => {
    const s = fakeServer((k) =>
      k.endsWith('/package')
        ? new Response(zip as BlobPart, {
            status: 200,
            headers: { 'Content-Type': 'application/zip' },
          })
        : trained('classification'),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    const pkg = await api.buildModelPackage('p1');
    expect(s.calls.at(-1)?.url).toBe('/projects/p1/models/m1/package');
    expect(pkg.files.map((f) => f.name)).toEqual(['model.onnx', 'metadata.json', 'LICENCE.txt']);
    expect(pkg.contract).toMatchObject({
      engine: 'GetiTune',
      inputSize: [224, 224],
      classes: ['양품', '불량'],
      threshold: 0.6,
      suspendOK: true,
      normal: ['양품'],
    });
    expect(pkg.licence).toBe('가중치 이용 안내');
    expect(pkg.size).toBe(zip.length);
  });

  it('서버가 ONNX 파일이 없다고 하면(graph_unavailable) 이유를 formal 문장으로 알린다', async () => {
    const s = fakeServer((k) =>
      k.endsWith('/package')
        ? new Response(
            JSON.stringify({ code: 'graph_unavailable', message: 'ONNX 파일을 찾을 수 없습니다.' }),
            {
              status: 409,
            },
          )
        : trained('classification'),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    await expect(api.buildModelPackage('p1')).rejects.toMatchObject({
      code: 'graph_unavailable',
      message: expect.stringContaining('다시 학습'),
    });
  });
});

describe('고급 학습 어댑터', () => {
  it('기본 버튼은 speed만, 고급은 advanced를 함께 보낸다', async () => {
    const s = fakeServer(() => ({
      id: 'j9',
      projectId: 'p1',
      kind: 'training',
      state: 'queued',
      stage: 'waiting',
    }));
    const api = createHttpApi({ fetch: s.fetchImpl });
    await api
      .startTraining('p1', { speed: '빠르게', imageSize: '', device: '' })
      .catch(() => undefined);
    await api
      .startTraining('p1', {
        speed: '빠르게',
        imageSize: '',
        device: '',
        advanced: { epochs: 5, warmStart: 'job_a' },
      })
      .catch(() => undefined);
    const posts = s.calls.filter((c) => c.method === 'POST' && c.url.endsWith('/training'));
    expect(posts[0]?.body).toEqual({ speed: 'fast' });
    expect(posts[1]?.body).toEqual({ speed: 'fast', advanced: { epochs: 5, warmStart: 'job_a' } });
  });

  it('서버가 GPU 메모리 때문에 거절하면 code와 서버 문장을 그대로 알린다', async () => {
    const s = fakeServer(
      () =>
        new Response(
          JSON.stringify({
            code: 'invalid_training_option',
            message: 'GPU 메모리 여유가 부족합니다. 배치 또는 입력 크기를 줄이세요.',
          }),
          { status: 422 },
        ),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    await expect(
      api.startTraining('p1', {
        speed: '빠르게',
        imageSize: '',
        device: '',
        advanced: { batchSize: 32 },
      }),
    ).rejects.toMatchObject({
      code: 'invalid_training_option',
      message: expect.stringContaining('GPU 메모리'),
    });
  });

  it('삭제를 막은 검사 번호는 같은 프로젝트에서 여는 데 쓰고 잘못된 경로는 버린다', async () => {
    const id = 'a'.repeat(32);
    const other = id.slice(0, -1) + 'b';
    const s = fakeServer(() =>
      Response.json(
        {
          code: 'model_inspection_reference',
          details: { inspectionIds: [id, null, '../elsewhere', id, other, 'a'.repeat(33)] },
        },
        { status: 409 },
      ),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    await expect(api.site!.deleteModel('p1', 'job_a')).rejects.toMatchObject({
      code: 'model_inspection_reference',
      details: [id, other],
      message: expect.stringContaining('보관'),
    });
    expect(s.calls.map((c) => c.url)).toEqual(['/projects/p1/models/job_a']);
  });

  it('파일 정리 재시도는 삭제 기록을 확인하고 원래 시각을 그대로 보낸다', async () => {
    const at = '2026-01-01T00:00:00.105003+00:00';
    const receipt = { id: 'job_a', deletedAt: at };
    const s = fakeServer((key) =>
      key.endsWith('/models')
        ? { items: [], activeModelId: null, pendingCleanup: { job_a: at } }
        : key.endsWith('/results')
          ? { modelId: 'job_a', deletedAt: at, cleanupPending: true }
          : receipt,
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    expect((await api.listModels('p1')).pendingCleanup).toEqual({ job_a: at });
    expect(await api.getDeletedModelSummary!('p1', 'job_a')).toMatchObject({
      deletedAt: at,
      cleanupPending: true,
    });
    await api.site!.deleteModel('p1', 'job_a', at);
    await api.site!.deleteInspection('p1', 'run_a', at);
    expect(s.calls.slice(-2)).toEqual([
      { method: 'DELETE', url: '/projects/p1/models/job_a?cleanupOf=' + encodeURIComponent(at) },
      {
        method: 'DELETE',
        url: '/projects/p1/inspections/run_a?cleanupOf=' + encodeURIComponent(at),
      },
    ]);
  });

  it('카탈로그·모델 목록·사용할 모델 지정·비교는 서버 경로로 간다', async () => {
    const s = fakeServer(() => ({ ok: 1, activeModelId: 'job_a', items: [] }));
    const api = createHttpApi({ fetch: s.fetchImpl });
    await api.getTrainingCatalogue('p1');
    await api.listModels('p1');
    expect(await api.setActiveModel('p1', 'job_a')).toBe('job_a');
    await api.compareModels('p1', ['job_a', 'job_b']);
    expect(s.calls.map((c) => `${c.method} ${c.url}`)).toEqual([
      'GET /projects/p1/training/catalogue',
      'GET /projects/p1/models',
      'PUT /projects/p1/models/job_a/active',
      'POST /projects/p1/models/compare',
    ]);
    expect(s.calls[3]?.body).toEqual({ models: ['job_a', 'job_b'] });
  });

  it('후보 시험은 Idempotency-Key를 붙여 시작하고 진행·중지를 작업 경로로 보낸다', async () => {
    let key = '';
    const fetchImpl = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
      if (String(input).endsWith('/training/search'))
        key = (init.headers as Record<string, string>)['Idempotency-Key'] ?? '';
      return new Response(JSON.stringify({ id: 'search_1' }), { status: 200 });
    }) as typeof fetch;
    const urls: string[] = [];
    const wrapped = ((i: RequestInfo | URL, init?: RequestInit) => {
      urls.push(`${init?.method ?? 'GET'} ${String(i).replace('/api/v2', '')}`);
      return fetchImpl(i, init);
    }) as typeof fetch;
    const api = createHttpApi({ fetch: wrapped });
    await api.startSearch('p1', { maxRuns: 2 }, 'key-1');
    await api.getSearch('p1', 'search_1');
    await api.cancelSearch('p1', 'search_1');
    expect(key).toBe('key-1');
    expect(urls).toEqual([
      'POST /projects/p1/training/search',
      'GET /projects/p1/jobs/search_1',
      'POST /projects/p1/jobs/search_1/cancel',
    ]);
  });

  it('결과·검사·패키지는 지정한 모델을 쓰고, 지정하지 않으면 가장 최근 모델을 쓴다', async () => {
    const s = fakeServer((k) =>
      k.endsWith('/package')
        ? new Response(new Uint8Array(4))
        : trained('classification', { activeModelId: 'job_chosen', latestModelId: 'job_new' }),
    );
    const api = createHttpApi({ fetch: s.fetchImpl });
    await api.buildModelPackage('p1');
    expect(s.calls.at(-1)?.url).toBe('/projects/p1/models/job_chosen/package');
    const s2 = fakeServer((k) =>
      k.endsWith('/package')
        ? new Response(new Uint8Array(4))
        : trained('classification', { activeModelId: null, latestModelId: 'job_new' }),
    );
    await createHttpApi({ fetch: s2.fetchImpl }).buildModelPackage('p1');
    expect(s2.calls.at(-1)?.url).toBe('/projects/p1/models/job_new/package');
  });
});
