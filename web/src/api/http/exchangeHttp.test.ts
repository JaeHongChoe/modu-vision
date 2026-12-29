import { describe, expect, it } from 'vitest';
import { createHttpApi } from './index';
import type { LabelPreview } from '../exchange';

const preview: LabelPreview = {
  previewToken: 'tok1',
  photos: 2,
  labelsPerClass: { scratch: 2 },
  unmatchedFiles: [],
  boxesClipped: 0,
  clippedFiles: [],
  boxesDropped: 0,
  boxesOutsideImage: [],
  emptyLabels: [],
  duplicatePhotos: [],
  classCollisions: {},
};

function server() {
  const calls: { method: string; url: string; body?: unknown; form?: boolean }[] = [];
  const fetchImpl = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input).replace('/api/v2', '');
    const method = init.method ?? 'GET';
    calls.push({
      method,
      url,
      ...(typeof init.body === 'string' ? { body: JSON.parse(init.body) as unknown } : {}),
      ...(init.body instanceof FormData ? { form: true } : {}),
    });
    let out: unknown = {};
    if (url.endsWith('/imports/reserve')) out = { id: 'job1' };
    else if (url.includes('/label-imports?')) out = { preview, job: null };
    else if (url.endsWith('/label-imports/folder'))
      out =
        typeof init.body === 'string' && init.body.includes('previewToken')
          ? { preview, job: { id: 'job1', state: 'done', import: { added: 2, skipped: [] } } }
          : { preview, job: null };
    else if (url.endsWith('/label-imports/apply'))
      out = { preview, job: { id: 'job1', state: 'done', import: { added: 2, skipped: [] } } };
    return new Response(JSON.stringify(out), { status: 200 });
  }) as typeof fetch;
  return { calls, fetchImpl };
}

describe('이름표 가져오기: 올려 둔 자료로 적용', () => {
  const file = new File(['{}'], 'a.json', { type: 'application/json' });
  const options = { format: 'coco' as const, reviewed: false, mapping: { scratch: null } };

  it('미리보기에서 올린 파일을 적용에서 다시 올리지 않는다 (토큰만 보낸다)', async () => {
    const s = server();
    const api = createHttpApi({ fetch: s.fetchImpl }).site;
    if (!api) throw new Error('site');
    const source = { kind: 'upload' as const, files: [file] };
    const p = await api.previewLabels('p1', source, options);
    const done = await api.importLabels('p1', source, options, p.previewToken, () => undefined);
    expect(done).toMatchObject({ state: 'done', added: 2 });
    const uploads = s.calls.filter((c) => c.url.includes('/label-imports?'));
    expect(uploads).toHaveLength(1);
    const apply = s.calls.find((c) => c.url === '/projects/p1/label-imports/apply');
    expect(apply?.method).toBe('POST');
    expect(apply?.form).toBeUndefined();
    expect(apply?.body).toEqual({
      format: 'coco',
      reviewed: false,
      mapping: { scratch: null },
      previewToken: 'tok1',
      jobId: 'job1',
    });
  });

  it('기존 이름표를 바꾸는 선택은 두 가지를 모두 골랐을 때만 확인한 이름표까지 보낸다', async () => {
    const s = server();
    const api = createHttpApi({ fetch: s.fetchImpl }).site;
    if (!api) throw new Error('site');
    const source = { kind: 'folder' as const, folder: '입고' };
    await api.previewLabels('p1', source, { ...options, replaceConfirmed: true });
    const both = { replaceExisting: true, replaceConfirmed: true, leaveOutFaulty: true };
    await api.previewLabels('p1', source, { ...options, ...both });
    const [first, second] = s.calls.map((c) => c.body);
    expect(first).not.toHaveProperty('replaceConfirmed');
    expect(second).toMatchObject(both);
  });

  it('예약 응답 전에 취소한 작업에는 적용 요청을 보내지 않는다', async () => {
    const s = server();
    const api = createHttpApi({ fetch: s.fetchImpl }).site!;
    const abort = new AbortController();
    const request = api.importLabels(
      'p1',
      { kind: 'upload', files: [file] },
      options,
      'tok1',
      () => undefined,
      abort.signal,
    );
    abort.abort();
    await expect(request).rejects.toMatchObject({ code: 'import_cancelled' });
    expect(s.calls.map((c) => c.url)).toEqual([
      '/projects/p1/imports/reserve',
      '/projects/p1/jobs/job1/cancel',
    ]);
  });

  it.each(['stopped', 'unknown', 'done'] as const)(
    '가져오기 응답이 끊기면 적용을 반복하지 않고 작업 기록으로 판별한다 (%s)',
    async (state) => {
      const s = server();
      let writes = 0;
      const api = createHttpApi({
        fetch: async (input, init) => {
          if (String(input).endsWith('/apply')) {
            writes++;
            throw Error('offline');
          }
          if (String(input).endsWith('/jobs/job1')) {
            if (state === 'unknown') throw Error('offline');
            return new Response(
              JSON.stringify({ id: 'job1', state, import: { added: 2, skipped: [] } }),
            );
          }
          return s.fetchImpl(input, init);
        },
      }).site!;
      const result = api.importLabels(
        'p1',
        { kind: 'upload', files: [file] },
        options,
        'tok1',
        () => undefined,
      );
      if (state === 'done') await expect(result).resolves.toMatchObject({ state, added: 2 });
      else
        await expect(result).rejects.toMatchObject({
          code: state === 'stopped' ? 'import_cancelled' : 'label_import_unknown',
        });
      expect(writes).toBe(1);
    },
  );

  it('등록 폴더는 올린 파일이 없으므로 같은 폴더를 두 번 읽는다', async () => {
    const s = server();
    const api = createHttpApi({ fetch: s.fetchImpl }).site;
    if (!api) throw new Error('site');
    const source = { kind: 'folder' as const, folder: 'labels', folderMark: 'input' };
    await api.previewLabels('p1', source, options);
    await api.importLabels('p1', source, options, 'tok1', () => undefined);
    const reads = s.calls.filter((c) => c.url.endsWith('/label-imports/folder'));
    expect(reads).toHaveLength(2);
    for (const read of reads) expect(read.body).toMatchObject({ folderMark: 'input' });
    expect(s.calls.some((c) => c.url.endsWith('/label-imports/apply'))).toBe(false);
  });
});
