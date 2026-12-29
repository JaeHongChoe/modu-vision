import { ownFetch } from '../api/ownSignIn';
import { Http } from '../api/http/client';
import type { StepItem, Timeline } from './timeline';
import { ApiError } from '../api/types';
import { modelNumber } from '../domain/modelNames';
import { exchange } from '../messages.site';
import { assistantLocal as L } from '../messages.assistantLocal';

const D = L.download;
const formats = {
  csv: 'text/csv',
  jsonl: 'application/x-ndjson',
  zip: 'application/zip',
  json: 'application/json',
  html: 'text/html',
  xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
};

type Format = keyof typeof formats;
type Records = { limit: number; start: string | null; end: string | null; after: string | null };

export type AssistantFile = {
  path: string;
  format: Format;
  kind: { name: string; receive: (format: string) => string };
  description?: string;
  records?: Records;
  run?: string;
};

const cursor = (s: string) => /^[0-9a-f]{32}(?:-\d{1,20})?$/.test(s);

function bound(value: string) {
  if (!/^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2}))?$/.test(value))
    return false;
  const day = new Date(value.slice(0, 10));
  return (
    Number.isFinite(Date.parse(value)) &&
    Number.isFinite(day.getTime()) &&
    day.toISOString().slice(0, 10) === value.slice(0, 10)
  );
}

function decisions(base: string, raw: string): AssistantFile | null {
  const query = new URLSearchParams(raw);
  for (const key of query.keys()) {
    if (
      !['format', 'start', 'end', 'limit', 'after'].includes(key) ||
      query.getAll(key).length !== 1
    )
      return null;
  }
  const format = query.get('format'),
    start = query.get('start'),
    end = query.get('end'),
    after = query.get('after') || null;
  const limit = query.get('limit') ?? '100';
  if (
    (format !== 'csv' && format !== 'jsonl') ||
    !/^[1-9]\d{0,3}$/.test(limit) ||
    Number(limit) > 1000 ||
    (start !== null && !bound(start)) ||
    (end !== null && !bound(end)) ||
    (after !== null && !cursor(after))
  )
    return null;
  return {
    path: base + 'decisions?' + query.toString(),
    format,
    kind: D.records,
    records: { limit: Number(limit), start, end, after },
  };
}

/** 지난 요청도 현재 프로젝트·도구와 일치하는 서버의 다운로드 경로만 허용한다. */
export function assistantFile(
  project: string,
  tool: string,
  url: unknown,
  names: Record<string, string> = {},
): AssistantFile | null {
  const base = '/projects/' + project + '/';
  const prefix = '/api/v2' + base;
  if (
    !/^[A-Za-z0-9_-]{1,128}$/.test(project) ||
    typeof url !== 'string' ||
    !url.startsWith(prefix) ||
    url.length > 1024 ||
    /[\\\s#\p{Cc}]/u.test(url)
  )
    return null;
  const part = url.slice(prefix.length);
  if (tool === 'decisions' && part.startsWith('decisions?'))
    return decisions(base, part.slice('decisions?'.length));
  const path = base + part;
  switch (tool) {
    case 'inspection_csv': {
      const id = /^inspections\/([a-f0-9]{32})\/results\.csv$/.exec(part)?.[1];
      return id
        ? {
            path,
            format: 'csv',
            kind: D.inspection,
            run: id,
            description: names[id] ?? L.unnamed.run,
          }
        : null;
    }
    case 'download_model_package': {
      const id = /^models\/([A-Za-z0-9_-]{1,100})\/package$/.exec(part)?.[1];
      return id && modelNumber(id)
        ? { path, format: 'zip', kind: D.model, description: names[id] ?? L.unnamed.model }
        : null;
    }
    case 'download_report': {
      const match = /^report-jobs\/([a-f0-9]{32})\/(html|xlsx|csv)$/.exec(part);
      return match
        ? {
            path,
            format: match[2] as Format,
            kind: D.report,
          }
        : null;
    }
    case 'export_labels': {
      const id = /^label-exports\/([a-z_]+)$/.exec(part)?.[1];
      return id && Object.hasOwn(exchange.exportLabel, id)
        ? { path, format: 'zip', kind: D.labels, description: exchange.formats[id] }
        : null;
    }
    case 'mask_labelme': {
      const id = /^photos\/p_([a-f0-9]{32})\/mask\/labelme$/.exec(part)?.[1];
      return id
        ? {
            path,
            format: 'json',
            kind: D.labelMe,
            description: names['p_' + id] ?? L.unnamed.photo,
          }
        : null;
    }
    case 'export_snapshot': {
      const id = /^snapshots\/s_([a-f0-9]{32})\/export$/.exec(part)?.[1];
      return id
        ? {
            path,
            format: 'csv',
            kind: D.snapshot,
            description: names['s_' + id] ?? L.unnamed.snapshot,
          }
        : null;
    }
    default:
      return null;
  }
}

const FILE_TOOLS = new Set([
  'inspection_csv',
  'download_model_package',
  'download_report',
  'export_labels',
  'mask_labelme',
  'export_snapshot',
]);

/** 일반 단계와, 주소가 없거나 대조할 수 없는 파일 단계를 구분한다. */
export function stepFile(step: StepItem, project: string | null, timeline: Timeline) {
  if (
    step.status !== 'done' ||
    step.result?.readProblem ||
    (!FILE_TOOLS.has(step.tool) && !(step.result && Object.hasOwn(step.result, 'downloadUrl')))
  )
    return undefined;
  if (
    !project ||
    timeline.items.some(
      (i) => i.kind === 'step' && i.tool === 'delete_project' && i.status === 'done',
    )
  )
    return null;
  return assistantFile(project, step.tool, step.result?.downloadUrl, timeline.names);
}

export function pageAfter(file: AssistantFile, value: string): AssistantFile | null {
  if (!file.records || !cursor(value) || value === file.records.after) return null;
  const [path, raw] = file.path.split('?');
  const query = new URLSearchParams(raw);
  query.set('after', value);
  return {
    ...file,
    path: path + '?' + query.toString(),
    records: { ...file.records, after: value },
  };
}

/** 서버에서 현재 권한을 다시 확인한다. 파일과 다음 쪽의 번호는 공급자에게 보내지 않는다. */
export async function receiveFile(file: AssistantFile, signal: AbortSignal) {
  const http = new Http({
    fetch: (path, options) =>
      ownFetch(path, {
        ...options,
        signal,
        cache: 'no-store',
        redirect: 'error',
        mode: 'same-origin',
      }),
  });
  const { blob, headers } = await http.blobWithHeaders(file.path);
  if (blob.type.split(';')[0] !== formats[file.format] || (!blob.size && file.format !== 'jsonl'))
    throw new ApiError('assistant_download_format', D.badFile);
  if (
    file.format === 'html' &&
    !headers.get('Content-Disposition')?.toLowerCase().startsWith('attachment;')
  )
    throw new ApiError('assistant_download_format', D.badFile);
  const after = headers.get('X-Next-Cursor');
  const next = file.records && after ? pageAfter(file, after) : null;
  return { blob, next, unknown: !!file.records && after !== '' && !next };
}
