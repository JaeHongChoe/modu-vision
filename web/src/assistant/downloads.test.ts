import { afterEach, expect, it, vi } from 'vitest';
import { assistantFile, pageAfter, receiveFile } from './downloads';
import { screenPath } from './sync';
import { emptyTimeline, foldEvents, type StepItem } from './timeline';
import { call, ok } from './testEvents';
const project = '1234abcd';
const base = '/api/v2/projects/' + project + '/';
const id = 'ab'.repeat(16);
const items = [
  ['inspection_csv', 'inspections/' + id + '/results.csv', 'csv'],
  ['download_report', 'report-jobs/' + id + '/html', 'html'],
  ['download_report', 'report-jobs/' + id + '/csv', 'csv'],
  ['download_report', 'report-jobs/' + id + '/xlsx', 'xlsx'],
  ['download_model_package', 'models/job_model_' + id + '/package', 'zip'],
  ['export_snapshot', 'snapshots/s_' + id + '/export', 'csv'],
  ['export_labels', 'label-exports/coco', 'zip'],
  ['mask_labelme', 'photos/p_' + id + '/mask/labelme', 'json'],
  ['decisions', 'decisions?format=csv', 'csv'],
  ['decisions', 'decisions?limit=1000&format=jsonl', 'jsonl'],
] as const;

it('일곱 작업의 내려받기 주소는 같은 프로젝트의 같은 도구에만 해당합니다', () => {
  for (const [tool, path, format] of items) {
    const file = assistantFile(project, tool, base + path);
    expect(file?.path).toBe('/projects/' + project + '/' + path);
    expect(file?.format).toBe(format);
    for (const [other] of items)
      if (other !== tool) expect(assistantFile(project, other, base + path)).toBeNull();
    for (const unsafe of [
      path,
      base + path + '#x',
      base + path + '\n',
      '/' + base + path,
      base + '../' + path,
      base + path + '/extra',
      base + '%2E%2E/' + path,
      base + path + '?id=7',
      base + path + '\\',
      null,
      42,
      {},
    ]) {
      expect(assistantFile(project, tool, unsafe)).toBeNull();
    }
    expect(assistantFile('other', tool, base + path)).toBeNull();
    expect(assistantFile('..', tool, base.replace(project, '..') + path)).toBeNull();
  }
  expect(assistantFile(project, 'export_labels', base + 'label-exports/constructor')).toBeNull();
  expect(assistantFile(project, 'export_labels', base + 'label-exports/voc')).toBeNull();
  const results = foldEvents(emptyTimeline(), [
    call('inspection_csv'),
    ok('inspection_csv', { downloadUrl: base + items[0][1] }),
  ]);
  const step = results.items[0] as StepItem;
  expect(screenPath(project, 'operate/inspect', step)).toBe(
    '/p/' + project + '/operate/inspect/' + id,
  );
  expect(screenPath('other', 'operate/inspect', step)).toBe('/p/other/operate/inspect');
});

const decision = (query: string) =>
  assistantFile(project, 'decisions', base + 'decisions?' + query);

it('다음 쪽은 원래 형식과 기간과 한도를 유지하며 이어지는 번호만 바꿉니다', () => {
  const initial = decision(
    'format=csv&start=2026-02-28&end=2026-03-01T01%3A02%3A03.004005%2B09%3A00&limit=150',
  )!;
  expect(initial.records).toEqual({
    limit: 150,
    after: null,
    start: '2026-02-28',
    end: '2026-03-01T01:02:03.004005+09:00',
  });
  const second = pageAfter(initial, id)!;
  expect(second.path).toBe(initial.path + '&after=' + id);
  expect(pageAfter(second, id + '-42')?.path).toBe(initial.path + '&after=' + id + '-42');
  expect(second.records).toEqual({ ...initial.records, after: id });
  expect(pageAfter(second, id)).toBeNull();
  expect(pageAfter(second, 'a&format=json')).toBeNull();
  expect(decision('format=csv')?.records?.limit).toBe(100);
  for (const arg of [
    'end=2026-02-30',
    'start=2026-01-01T23:00:00',
    'format=csv',
    'limit=1&limit=2',
    'limit=0',
    'limit=1001',
    'limit=-3',
    'limit=1.5',
    'after=x',
    'after=' + id + '%26x',
    'key=x',
    'url=x',
  ])
    expect(decision('format=csv&' + arg)).toBeNull();
  for (const q of ['', 'format=json', 'limit=2']) expect(decision(q)).toBeNull();
});

afterEach(() => vi.unstubAllGlobals());

it('다음 쪽의 번호가 빠지거나 손상되면 마지막으로 단정하지 않습니다', async () => {
  const file = decision('format=csv&after=' + id)!;
  const signal = new AbortController().signal;
  const send = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', send);
  for (const after of [null, '', id, 'invalid', id + '-55']) {
    const headers = new Headers({ 'Content-Type': 'text/csv; charset=utf-8' });
    if (after !== null) headers.set('X-Next-Cursor', after);
    send.mockResolvedValueOnce(new Response('data', { headers }));
    const result = await receiveFile(file, signal);
    expect(result.unknown).toBe(after !== '' && after !== id + '-55');
    expect(result.next?.records?.after).toBe(after === id + '-55' ? after : undefined);
    expect(send).toHaveBeenLastCalledWith(
      '/api/v2' + file.path,
      expect.objectContaining({
        cache: 'no-store',
        mode: 'same-origin',
        redirect: 'error',
        signal,
      }),
    );
  }
  const report = assistantFile(project, 'download_report', base + 'report-jobs/' + id + '/html')!;
  send.mockResolvedValueOnce(new Response('login', { headers: { 'Content-Type': 'text/html' } }));
  await expect(receiveFile(report, signal)).rejects.toMatchObject({
    code: 'assistant_download_format',
  });
  send.mockResolvedValueOnce(
    new Response('report', {
      headers: {
        'Content-Type': 'text/html',
        'Content-Disposition': 'attachment; filename=report.html',
      },
    }),
  );
  expect((await receiveFile(report, signal)).unknown).toBe(false);
});
