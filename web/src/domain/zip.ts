/**
 * 모델 패키지(zip)를 브라우저에서 읽는다. 서버가 만든 zip의 목록과 설정·이용 안내만 읽고,
 * 내려받는 파일은 서버가 준 바이트 그대로다. 저장(stored)과 deflate 항목을 읽는다.
 */
import type { ModelPackage, PackageContract, PackageFile } from '../api/modelPackage';
import { modelNumber } from './modelNames';

interface Entry {
  name: string;
  method: number;
  compressed: number;
  size: number;
  offset: number;
}

const u16 = (v: DataView, o: number) => v.getUint16(o, true);
const u32 = (v: DataView, o: number) => v.getUint32(o, true);

/** 중앙 디렉터리에서 항목 목록을 읽는다. 읽을 수 없으면 null. */
export function listZip(bytes: Uint8Array): Entry[] | null {
  const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let eocd = -1;
  for (let i = bytes.length - 22; i >= Math.max(0, bytes.length - 22 - 65535); i--) {
    if (u32(v, i) === 0x06054b50) {
      eocd = i;
      break;
    }
  }
  if (eocd < 0) return null;
  const count = u16(v, eocd + 10);
  let o = u32(v, eocd + 16);
  const out: Entry[] = [];
  const decoder = new TextDecoder();
  for (let i = 0; i < count; i++) {
    if (o + 46 > bytes.length || u32(v, o) !== 0x02014b50) return null;
    const nameLen = u16(v, o + 28);
    const extraLen = u16(v, o + 30);
    const commentLen = u16(v, o + 32);
    out.push({
      method: u16(v, o + 10),
      compressed: u32(v, o + 20),
      size: u32(v, o + 24),
      offset: u32(v, o + 42),
      name: decoder.decode(bytes.subarray(o + 46, o + 46 + nameLen)),
    });
    o += 46 + nameLen + extraLen + commentLen;
  }
  return out;
}

async function inflateRaw(data: Uint8Array): Promise<Uint8Array> {
  const stream = new Blob([data as BlobPart])
    .stream()
    .pipeThrough(new DecompressionStream('deflate-raw'));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

export async function readEntry(bytes: Uint8Array, e: Entry): Promise<Uint8Array> {
  const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const start = e.offset + 30 + u16(v, e.offset + 26) + u16(v, e.offset + 28);
  const raw = bytes.subarray(start, start + e.compressed);
  if (e.method === 0) return raw;
  if (e.method === 8) return inflateRaw(raw);
  throw new Error(`지원하지 않는 압축 방식: ${e.method}`);
}

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === 'object' && v !== null && !Array.isArray(v);
const numbers = (v: unknown): number[] | null =>
  Array.isArray(v) && v.every((n) => typeof n === 'number') ? (v as number[]) : null;

function regionEvidence(region: Record<string, unknown>) {
  const held = region.approvalBlockedBy;
  const evaluation = region.latestEvaluation;
  const count = (n: unknown): n is number =>
    typeof n === 'number' && Number.isSafeInteger(n) && n >= 0;
  const result: Pick<
    NonNullable<PackageContract['region']>,
    'latestEvaluation' | 'approvalBlockedBy'
  > = {};
  if (
    held === 'inspection_region_hidden' ||
    held === 'inspection_region_changed' ||
    held === 'inspection_region_incomplete' ||
    held === 'inspection_region_normal_changed' ||
    held === 'inspection_region_missed'
  ) {
    result.approvalBlockedBy = held;
  }
  if (
    isRecord(evaluation) &&
    count(evaluation.evaluated) &&
    count(evaluation.originalTotal) &&
    evaluation.evaluated <= evaluation.originalTotal
  ) {
    const { evaluated, originalTotal } = evaluation;
    const measured = (n: unknown) => (count(n) && n <= evaluated ? n : null);
    result.latestEvaluation = {
      evaluated,
      originalTotal,
      missed: measured(evaluation.missed),
      falseRejects: measured(evaluation.falseRejects),
      review: measured(evaluation.review),
    };
  }
  return result;
}

/** metadata.json에서 화면이 보일 사실만 읽는다. 서버가 주지 않은 값은 비운다. */
export function contractOf(meta: unknown): PackageContract {
  const m = isRecord(meta) ? meta : {};
  const policy = isRecord(m.policy) ? m.policy : {};
  const size = numbers(m.input_size);
  const split = isRecord(m.trainingPhotosBySplit) ? m.trainingPhotosBySplit : {};
  const runtime = isRecord(m.runtimeVersions) ? m.runtimeVersions : {};
  const region = isRecord(m.inspectionRegion) ? m.inspectionRegion : null;
  const splitOrder = ['train', 'val', 'test'];
  const order = (key: string) => {
    const index = splitOrder.indexOf(key);
    return index < 0 ? splitOrder.length : index;
  };
  return {
    modelDisplayName: typeof m.modelDisplayName === 'string' ? m.modelDisplayName : null,
    engine: typeof m.engine === 'string' ? m.engine : null,
    classes: Array.isArray(m.classes) ? m.classes.map(String) : [],
    inputSize: size && size.length === 2 ? [size[0] as number, size[1] as number] : null,
    mean: numbers(m.mean),
    std: numbers(m.std),
    trial: m.trial === true,
    sorting:
      m.task === 'classification' && Array.isArray(policy.normal) && m.engine !== 'patch'
        ? policy.normal.length === 0
        : null,
    region:
      region && typeof region.revision === 'number'
        ? {
            revision: region.revision,
            masked:
              (region.outside === 'mask' &&
                Array.isArray(region.include) &&
                region.include.length > 0) ||
              (Array.isArray(region.exclude) &&
                region.exclude.some((item: unknown) => isRecord(item) && item.handling === 'mask')),
            evaluated: region.evaluated === true,
            ...regionEvidence(region),
          }
        : null,
    threshold: typeof policy.threshold === 'number' ? policy.threshold : null,
    defectThreshold: typeof policy.defectThreshold === 'number' ? policy.defectThreshold : null,
    failThreshold:
      typeof policy.failThreshold === 'number' || policy.failThreshold === null
        ? policy.failThreshold
        : undefined,
    ...(policy.automaticRejectHeld === true ? { automaticRejectHeld: true } : {}),
    suspendOK: typeof policy.suspendOK === 'boolean' ? policy.suspendOK : null,
    normal: Array.isArray(policy.normal) ? policy.normal.map(String) : [],
    trainingPhotosBySplit: Object.fromEntries(
      Object.entries(split)
        .filter(([, n]) => typeof n === 'number')
        .sort(([a], [b]) => order(a) - order(b)),
    ) as Record<string, number>,
    runtimeVersions: Object.fromEntries(
      Object.entries(runtime).filter(([, n]) => typeof n === 'string'),
    ) as Record<string, string>,
    pretrained: typeof m.pretrained === 'boolean' ? m.pretrained : null,
    pretrainedSource: typeof m.pretrained_source === 'string' ? m.pretrained_source : null,
  };
}

/** 받은 zip을 화면이 보일 패키지 정보로 읽는다. 내용을 읽지 못해도 파일은 내려받을 수 있다(files 빈 목록). */
export async function readPackage(modelId: string, blob: Blob): Promise<ModelPackage> {
  const empty: PackageContract = contractOf(null);
  const base = { modelId, filename: `model-${modelNumber(modelId)}.zip`, size: blob.size, blob };
  try {
    const bytes = new Uint8Array(await blob.arrayBuffer());
    const entries = listZip(bytes);
    if (!entries) return { ...base, files: [], contract: empty, licence: '' };
    const files: PackageFile[] = entries.map((e) => ({ name: e.name, size: e.size }));
    const text = async (name: string) => {
      const e = entries.find((x) => x.name === name);
      return e ? new TextDecoder().decode(await readEntry(bytes, e)) : '';
    };
    let meta: unknown = null;
    try {
      if (entries.some((e) => e.name === 'recipe.json')) {
        const recipe: unknown = JSON.parse(await text('recipe.json'));
        if (isRecord(recipe)) meta = { policy: { suspendOK: recipe.suspendOK } };
      } else {
        meta = JSON.parse(await text('metadata.json'));
      }
    } catch {
      /* 설정을 읽지 못하면 규격은 비워 둔다 */
    }
    return {
      ...base,
      files,
      contract: contractOf(meta),
      licence: (await text('LICENCE.txt')) || (await text('Apache-2.0.txt')),
    };
  } catch {
    return { ...base, files: [], contract: empty, licence: '' };
  }
}

/* ---------- 시험·가짜 어댑터용: 저장(stored) 방식 zip 만들기 ---------- */
function crc32(data: Uint8Array): number {
  let c = ~0;
  for (const byte of data) {
    c ^= byte;
    for (let k = 0; k < 8; k++) c = c & 1 ? (c >>> 1) ^ 0xedb88320 : c >>> 1;
  }
  return ~c >>> 0;
}

export function buildZip(files: { name: string; data: Uint8Array }[]): Uint8Array {
  const enc = new TextEncoder();
  const parts: Uint8Array[] = [];
  const central: Uint8Array[] = [];
  let offset = 0;
  for (const f of files) {
    const name = enc.encode(f.name);
    const crc = crc32(f.data);
    const local = new Uint8Array(30 + name.length);
    const lv = new DataView(local.buffer);
    lv.setUint32(0, 0x04034b50, true);
    lv.setUint16(4, 20, true);
    lv.setUint16(6, 0x0800, true);
    lv.setUint32(14, crc, true);
    lv.setUint32(18, f.data.length, true);
    lv.setUint32(22, f.data.length, true);
    lv.setUint16(26, name.length, true);
    local.set(name, 30);
    const head = new Uint8Array(46 + name.length);
    const hv = new DataView(head.buffer);
    hv.setUint32(0, 0x02014b50, true);
    hv.setUint16(4, 20, true);
    hv.setUint16(6, 20, true);
    hv.setUint16(8, 0x0800, true);
    hv.setUint32(16, crc, true);
    hv.setUint32(20, f.data.length, true);
    hv.setUint32(24, f.data.length, true);
    hv.setUint16(28, name.length, true);
    hv.setUint32(42, offset, true);
    head.set(name, 46);
    parts.push(local, f.data);
    central.push(head);
    offset += local.length + f.data.length;
  }
  const dirSize = central.reduce((n, c) => n + c.length, 0);
  const end = new Uint8Array(22);
  const ev = new DataView(end.buffer);
  ev.setUint32(0, 0x06054b50, true);
  ev.setUint16(8, files.length, true);
  ev.setUint16(10, files.length, true);
  ev.setUint32(12, dirSize, true);
  ev.setUint32(16, offset, true);
  const all = [...parts, ...central, end];
  const out = new Uint8Array(all.reduce((n, p) => n + p.length, 0));
  let o = 0;
  for (const p of all) {
    out.set(p, o);
    o += p.length;
  }
  return out;
}
