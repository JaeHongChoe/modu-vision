import { describe, expect, it } from 'vitest';
import { Http } from './client';
import { createHttpSetup } from './setupHttp';
import type { PendingUpload } from '../setup';

/** 서버 흉내: 받은 바이트 수만 기억하고, offset이 어긋나면 409 offset_mismatch를 준다. */
function server(opts: { pending?: PendingUpload | null; dropAt?: number } = {}) {
  const calls: string[] = [];
  let received = opts.pending?.receivedBytes ?? 0;
  let dropped = false;
  let uploadId = opts.pending?.uploadId ?? 'u1';
  const meta = (size: number): PendingUpload => ({
    uploadId,
    recipe: 'yolox_tiny',
    fileName: 'yolox_tiny_8x8.pth',
    sizeBytes: size,
    receivedBytes: received,
    chunkBytes: 4,
    startedAt: '2026-12-12T00:00:00+00:00',
  });
  let size = opts.pending?.sizeBytes ?? 0;
  const f = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input).replace('/api/v2', '');
    const method = init.method ?? 'GET';
    calls.push(`${method} ${url}`);
    const ok = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });
    if (method === 'GET' && url === '/server/pretrained')
      return ok({
        enabled: true,
        items: [{ recipe: 'yolox_tiny', pendingUpload: opts.pending ?? null }],
      });
    if (method === 'POST' && url.endsWith('/uploads')) {
      // 새 전송을 시작할 때 직전 파일의 전송 번호와 수신량을 이어받지 않는다.
      uploadId = 'u1';
      received = 0;
      size = (JSON.parse(String(init.body)) as { sizeBytes: number }).sizeBytes;
      return ok(meta(size));
    }
    if (method === 'GET' && url.startsWith('/server/pretrained/uploads/')) return ok(meta(size));
    if (method === 'PUT') {
      const offset = Number(new URL(url, 'http://x').searchParams.get('offset'));
      if (opts.dropAt !== undefined && offset === opts.dropAt && !dropped) {
        dropped = true;
        throw new TypeError('network');
      }
      if (offset !== received)
        return new Response(JSON.stringify({ code: 'offset_mismatch', message: '어긋남' }), {
          status: 409,
        });
      received += (init.body as Blob).size;
      return ok(meta(size));
    }
    return new Response('{}', { status: 404 });
  }) as typeof fetch;
  return { calls, setup: createHttpSetup(new Http({ fetch: f })) };
}

const file = (text: string, name = 'yolox_tiny_8x8.pth') => new File([text], name);

describe('사전 학습 파일 올리기 (HTTP 어댑터)', () => {
  it('조각으로 나누어 보내고 진행을 알린다', async () => {
    const { setup, calls } = server();
    const seen: number[] = [];
    const done = await setup.uploadPretrained('yolox_tiny', file('0123456789'), (p) =>
      seen.push(p.receivedBytes),
    );
    expect(done.receivedBytes).toBe(10);
    expect(seen).toEqual([0, 4, 8, 10]);
    expect(calls.filter((c) => c.startsWith('PUT')).map((c) => c.split('?')[1])).toEqual([
      'offset=0',
      'offset=4',
      'offset=8',
    ]);
  });

  it('같은 이름·크기의 끝나지 않은 업로드가 있으면 받은 곳부터 이어 올린다', async () => {
    const pending: PendingUpload = {
      uploadId: 'old',
      recipe: 'yolox_tiny',
      fileName: 'yolox_tiny_8x8.pth',
      sizeBytes: 10,
      receivedBytes: 8,
      chunkBytes: 4,
      startedAt: '2026-12-12T00:00:00+00:00',
    };
    const { setup, calls } = server({ pending });
    await setup.uploadPretrained('yolox_tiny', file('0123456789'), () => undefined);
    expect(calls).not.toContain('POST /server/pretrained/yolox_tiny/uploads');
    expect(calls.filter((c) => c.startsWith('PUT'))).toEqual([
      'PUT /server/pretrained/uploads/old?offset=8',
    ]);
  });

  it('다른 파일이면 새 업로드를 시작한다', async () => {
    const pending: PendingUpload = {
      uploadId: 'old',
      recipe: 'yolox_tiny',
      fileName: 'other.pth',
      sizeBytes: 10,
      receivedBytes: 8,
      chunkBytes: 4,
      startedAt: '2026-12-12T00:00:00+00:00',
    };
    const { setup, calls } = server({ pending: { ...pending } });
    await expect(
      setup.uploadPretrained('yolox_tiny', file('01234'), () => undefined),
    ).resolves.toBeTruthy();
    expect(calls).toContain('POST /server/pretrained/yolox_tiny/uploads');
    expect(calls.filter((c) => c.startsWith('PUT'))).toEqual([
      'PUT /server/pretrained/uploads/u1?offset=0',
      'PUT /server/pretrained/uploads/u1?offset=4',
    ]);
  });

  it('연결이 끊기면 서버가 받은 위치를 다시 읽고 이어 간다', async () => {
    const { setup, calls } = server({ dropAt: 4 });
    const done = await setup.uploadPretrained('yolox_tiny', file('0123456789'), () => undefined);
    expect(done.receivedBytes).toBe(10);
    expect(calls).toContain('GET /server/pretrained/uploads/u1');
  });

  it('시작·전송·재조회 응답의 파일과 받은 위치가 맞아야 다음 조각을 보낸다', async () => {
    const original = {
      uploadId: 'new',
      recipe: 'yolox_tiny',
      fileName: '자료.bin',
      sizeBytes: 10,
      receivedBytes: 0,
      chunkBytes: 4,
      startedAt: '2026-12-12T00:00:00Z',
    };
    const cases: [string, unknown][] = [
      ['시작', {}],
      ['다른 자료', original],
      ['시작', { ...original, uploadId: '' }],
      ['시작', { ...original, uploadId: '..' }],
      ['시작', { ...original, fileName: '첫 자료.bin' }],
      ['시작', { ...original, sizeBytes: 20 }],
      ['시작', { ...original, chunkBytes: 0 }],
      ['시작', { ...original, chunkBytes: 2 ** 24 }],
      ['시작', { ...original, receivedBytes: 5 }],
      ['시작', { ...original, recipe: 'segnext_t' }],
      ['기존', { ...original, chunkBytes: 0 }],
      ['기존', { ...original, receivedBytes: 10.5 }],
      ['전송', {}],
      ['전송', original],
      ['전송', { ...original, receivedBytes: 3 }],
      ['전송', { ...original, receivedBytes: 5 }],
      ['전송', { ...original, receivedBytes: 11 }],
      ['전송', { ...original, receivedBytes: 4, uploadId: 'other' }],
      ['전송', { ...original, receivedBytes: 4, chunkBytes: 5 }],
      ['재조회', { ...original, receivedBytes: -1 }],
      ['재조회', { ...original, uploadId: 'old' }],
      ['재조회', { ...original, receivedBytes: 11 }],
    ];
    for (const [phase, reply] of cases) {
      let sent = 0;
      const seen: number[] = [];
      const fetcher = async (url: RequestInfo | URL, init?: RequestInit) => {
        if (String(url).endsWith('/server/pretrained'))
          return Response.json({
            items: [
              {
                recipe: original.recipe,
                pendingUpload:
                  phase === '기존'
                    ? reply
                    : phase === '다른 자료'
                      ? { ...original, fileName: '이전 자료.bin' }
                      : null,
              },
            ],
          });
        if (init?.method === 'POST') return Response.json(phase === '시작' ? reply : original);
        if (init?.method === 'PUT') {
          // 잘못된 성공 응답에 같은 조각을 계속 전송한다면 두 번째 전송에서 시험을 중단한다.
          if (++sent > 1) throw new Error('duplicate');
          if (phase === '재조회') throw new TypeError('network');
        }
        return Response.json(reply);
      };
      const setup = createHttpSetup(new Http({ fetch: fetcher }));
      await expect(
        setup.uploadPretrained(original.recipe, file('0123456789', original.fileName), (p) =>
          seen.push(p.receivedBytes),
        ),
        phase,
      ).rejects.toMatchObject({ code: 'upload_unconfirmed' });
      const started = phase === '전송' || phase === '재조회';
      expect(sent).toBe(started ? 1 : 0);
      expect(seen).toEqual(started ? [0] : []);
    }
  });

  it('목록이 손상됐거나 받은 파일이 해당 항목과 맞지 않으면 승인 가능한 상태로 표시하지 않는다', async () => {
    const pending = {
      recipe: 'segnext_t',
      uploadId: 'left',
      fileName: '자료.bin',
      sizeBytes: 12,
      receivedBytes: 12,
      chunkBytes: 4,
      startedAt: '2026-12-12T00:00:00Z',
    };
    const item = {
      recipe: pending.recipe,
      task: 'segmentation',
      fileName: pending.fileName,
      sha256: 'a'.repeat(64),
      state: 'missing',
      pendingUpload: pending,
    };
    const get = (raw: unknown) =>
      createHttpSetup(new Http({ fetch: async () => Response.json(raw) })).getPretrainedFiles();
    const list = (items: unknown[]) => ({ enabled: true, items });
    await expect(get(list([item]))).resolves.toEqual(list([item]));
    for (const body of [
      {},
      list([]),
      list([item, item]),
      list([null]),
      list([{ ...item, state: 'other' }]),
      list([{ ...item, state: 'approved', sizeBytes: 12 }]),
      list([{ ...item, sha256: 'x' }]),
      list([{ ...item, sizeBytes: -1 }]),
    ]) {
      await expect(get(body)).rejects.toMatchObject({ code: 'pretrained_unconfirmed' });
    }
    for (const pendingUpload of [
      {},
      { ...pending, recipe: 'yolox_tiny' },
      { ...pending, receivedBytes: -1 },
      { ...pending, receivedBytes: 13 },
    ]) {
      await expect(get(list([{ ...item, pendingUpload }]))).rejects.toMatchObject({
        code: 'pretrained_unconfirmed',
      });
    }
  });

  it('멈추면 aborted로 끝나고 더 보내지 않는다', async () => {
    const { setup, calls } = server();
    const stop = new AbortController();
    const run = setup.uploadPretrained(
      'yolox_tiny',
      file('0123456789'),
      (p) => {
        if (p.receivedBytes >= 4) stop.abort();
      },
      stop.signal,
    );
    await expect(run).rejects.toMatchObject({ code: 'aborted' });
    expect(calls.filter((c) => c.startsWith('PUT'))).toHaveLength(1);
  });
});
