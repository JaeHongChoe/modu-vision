/**
 * 큰 폴더를 여러 번에 나눠 올리기 위한 계획. 서버(/api/v2 imports)의 규칙을 브라우저에서 먼저 적용한다.
 *
 * 서버 규칙: 각 파일 상대경로의 첫 폴더가 이름표다. 사진 파일의 경로가 모두 세 부분 이상이고 첫 폴더가 하나뿐이면
 * 그 상위 폴더를 벗긴다. 이 판단은 요청 하나 안의 파일로만 하므로, 묶음으로 나눠 보내면 묶음마다 결과가 달라질 수 있다.
 * 그래서 여기서 드롭 전체로 이름표를 정한 뒤 `이름표/파일명`(두 부분, 서버가 벗기지 않음) 또는 `파일명`으로 보낸다.
 * 서버가 어차피 건너뛸 파일(숨김, 사진이 아닌 확장자, 50 MiB 초과)은 보내지 않고 바로 건너뜀으로 센다.
 */

import { copiedFrom, originalFile } from './fileContent';

/** backend/engine/dataset_loaders.py SUPPORTED_IMAGE_EXTENSIONS와 같다. */
export const IMAGE_EXTENSIONS: ReadonlySet<string> = new Set([
  '.png',
  '.jpg',
  '.jpeg',
  '.bmp',
  '.tiff',
  '.tif',
  '.webp',
]);
/** backend/api/v2/routes.py MAX_FILE_BYTES */
export const MAX_FILE_BYTES = 50 * 1024 * 1024;
/**
 * 한 번에 보내는 파일 수와 크기의 상한. 실패하면 이 묶음만 다시 보낸다.
 * 묶음을 작게 하면 안 된다: 서버는 요청마다 프로젝트의 사진 폴더 전체를 다시 색인하고(약 4초 + 사진당 35ms,
 * 2026-12-01 개발 서버 실측), 색인 중에는 다음 요청을 받지 않는다. 25장씩 보내면 438장이 38초에서 294초가 됐다.
 * 서버 한도는 요청당 파일 5,000개, 전송 정보 포함 256 MiB다. 파일 이름, 경로 및 헤더에 16 MiB를 남긴다.
 */
export const BATCH_FILES = 500;
export const BATCH_BYTES = 240 * 1024 * 1024;

export type SkipReason = 'hidden' | 'not_image' | 'too_large' | 'unpaired_json';

export interface PlannedFile {
  file: File;
  /** 서버에 보낼 상대경로: `이름표/파일명` 또는 `파일명` */
  path: string;
  /** 화면에 보일 이름 (원래 상대경로) */
  name: string;
  size: number;
  /** 사진에 딸린 LabelMe JSON (사진 수에는 세지 않는다) */
  sidecar?: boolean;
}

export interface UploadPlan {
  batches: PlannedFile[][];
  /** 보낼 파일 수 (사진 + 짝인 JSON) */
  files: number;
  /** 보낼 사진 수 */
  photos: number;
  bytes: number;
  skipped: { name: string; reason: SkipReason }[];
  /**
   * 사진이 모두 하위 폴더 없는 폴더 하나에 있었다 (`폴더/사진`). loneFolder 판단을 받았으면 그 결과:
   * asLabel이 거짓이면 폴더 이름을 이름표로 쓰지 않고 이름표 없이 보낸다.
   */
  loneFolder?: { name: string; asLabel: boolean };
}

const extOf = (name: string) => {
  const i = name.lastIndexOf('.');
  return i <= 0 ? '' : name.slice(i).toLowerCase();
};

/** 서버가 거절하는 `:`과 경로 구분자를 이름에서 바꾼다 (요청 전체가 422가 되지 않게). */
const safePart = (s: string) => s.replace(/[:\\/]/g, '_');

export function relativePathOf(file: File): string {
  return file.webkitRelativePath || file.name;
}

/** 폴더 하나를 골랐을 때만 그 이름을 표시한다. 여러 폴더를 놓았다면 첫 폴더로 대표하지 않는다. */
export function selectedFolder(files: readonly File[]): string | null {
  const root = files[0]?.webkitRelativePath?.split('/')[0];
  if (!root) return null;
  return files.every((f) => f.webkitRelativePath?.startsWith(root + '/')) ? root : null;
}

/**
 * sidecars가 참이면 사진과 같은 폴더·같은 이름(확장자만 .json)의 LabelMe JSON을 함께 보낸다.
 * 서버는 한 요청 안에서 사진과 JSON을 짝지으므로 짝은 같은 묶음에 둔다 (묶음 크기를 조금 넘을 수 있다).
 */
export function planUpload(
  files: readonly File[],
  opts: {
    flat?: boolean;
    /** 상하위 폴더의 이름표가 달라 지정하지 않을 원래 상대경로. */
    unlabeledPaths?: ReadonlySet<string>;
    sidecars?: boolean;
    /** 이상 영역은 사진 경로에 포함된 모든 폴더에서 역할을 정한다. */
    folderLabel?: (folders: readonly string[]) => string;
    batchFiles?: number;
    batchBytes?: number;
    /**
     * 하위 폴더 없는 폴더 하나만 넣었을 때 그 폴더 이름을 이름표로 쓸지 정한다. 없으면 예전처럼 이름표로 쓴다.
     * 양품/불량 프로젝트는 이미 있는 이름표와 이름이 같을 때만 참을 돌려준다 (`사진` 폴더가 세 번째 이름표가 되지 않게).
     */
    loneFolder?: (name: string) => boolean;
  } = {},
): UploadPlan {
  const batchFiles = opts.batchFiles ?? BATCH_FILES;
  const batchBytes = opts.batchBytes ?? BATCH_BYTES;
  const skipped: UploadPlan['skipped'] = [];
  const entries: { file: File; parts: string[]; name: string }[] = [];
  const jsons: { file: File; parts: string[]; name: string }[] = [];
  for (const file of files) {
    const rel = relativePathOf(file);
    const parts = rel.split(/[\\/]+/).filter((p) => p !== '' && p !== '.');
    const last = parts.at(-1) ?? file.name;
    if (last.startsWith('.')) skipped.push({ name: rel, reason: 'hidden' });
    else if (opts.sidecars && extOf(last) === '.json' && file.size <= MAX_FILE_BYTES)
      jsons.push({ file, parts: parts.length ? parts : [file.name], name: rel });
    else if (!IMAGE_EXTENSIONS.has(extOf(last))) skipped.push({ name: rel, reason: 'not_image' });
    else if (file.size > MAX_FILE_BYTES) skipped.push({ name: rel, reason: 'too_large' });
    else entries.push({ file, parts: parts.length ? parts : [file.name], name: rel });
  }
  // 사진과 같은 폴더·같은 이름의 JSON만 짝으로 보낸다. 짝이 없는 JSON은 건너뛴다.
  const stemKey = (parts: string[]) => {
    const last = parts.at(-1) ?? '';
    return [...parts.slice(0, -1), last.slice(0, last.length - extOf(last).length)].join('/');
  };
  const sidecarOf = new Map<string, (typeof jsons)[number]>();
  for (const j of jsons) sidecarOf.set(stemKey(j.parts), j);
  const paired = new Set<string>();
  for (const e of entries) {
    const k = stemKey(e.parts);
    if (sidecarOf.has(k)) paired.add(k);
  }
  for (const j of jsons)
    if (!paired.has(stemKey(j.parts))) skipped.push({ name: j.name, reason: 'unpaired_json' });
  const strip =
    entries.length > 0 &&
    entries.every((e) => e.parts.length >= 3) &&
    new Set(entries.map((e) => e.parts[0])).size === 1;

  const lone =
    !opts.flat &&
    !strip &&
    entries.length > 0 &&
    entries.every((e) => e.parts.length === 2) &&
    new Set(entries.map((e) => e.parts[0])).size === 1
      ? (entries[0]?.parts[0] ?? null)
      : null;
  const loneFolder =
    lone !== null && opts.loneFolder ? { name: lone, asLabel: opts.loneFolder(lone) } : undefined;
  const flat = opts.flat || loneFolder?.asLabel === false;

  const plan = (
    { file, parts, name }: { file: File; parts: string[]; name: string },
    sidecar = false,
  ): PlannedFile => {
    const p = strip ? parts.slice(1) : parts;
    const base = safePart(p.at(-1) ?? file.name);
    const label = opts.folderLabel
      ? safePart(opts.folderLabel(parts.slice(0, -1)))
      : !flat && !opts.unlabeledPaths?.has(name) && p.length >= 2
        ? safePart(p[0] ?? '')
        : '';
    return {
      file,
      name,
      size: file.size,
      path: label ? `${label}/${base}` : base,
      ...(sidecar ? { sidecar } : {}),
    };
  };
  // 한 단위 = 사진 하나(와 짝인 JSON). 묶음은 단위 사이에서만 나눈다.
  const units: PlannedFile[][] = entries.map((e) => {
    const side = sidecarOf.get(stemKey(e.parts));
    return side ? [plan(e), plan(side, true)] : [plan(e)];
  });
  const planned = units.flat();

  const batches: PlannedFile[][] = [];
  let cur: PlannedFile[] = [];
  let curBytes = 0;
  for (const unit of units) {
    const unitBytes = unit.reduce((n, f) => n + f.size, 0);
    if (
      cur.length &&
      (cur.length + unit.length > batchFiles || curBytes + unitBytes > batchBytes)
    ) {
      batches.push(cur);
      cur = [];
      curBytes = 0;
    }
    cur.push(...unit);
    curBytes += unitBytes;
  }
  if (cur.length) batches.push(cur);
  return {
    batches,
    files: planned.length,
    photos: entries.length,
    bytes: planned.reduce((n, f) => n + f.size, 0),
    skipped,
    ...(loneFolder ? { loneFolder } : {}),
  };
}

/**
 * 서버가 건너뛴 파일의 이름(파일 이름만, 또는 사진 개선의 `폴더_파일`)을 사용자가 넣은 상대경로로 바꾼다.
 * 이름이 겹치면 전송 순번으로 찾는다. 순번을 보내지 않던 서버의 응답은 경로가 분명할 때만 바꾼다.
 */
export function originalNames<T extends { name: string; sourceIndex?: number }>(
  batch: readonly PlannedFile[],
  skipped: readonly T[],
): T[] {
  const byName = new Map<string, string[]>();
  const add = (key: string, original: string) => {
    const list = byName.get(key);
    if (list) list.push(original);
    else byName.set(key, [original]);
  };
  for (const f of batch) {
    if (f.sidecar) continue;
    const parts = f.path.split('/');
    add(parts.at(-1) ?? f.path, f.name);
    if (parts.length === 2) add(parts.join('_'), f.name);
  }
  const counts = new Map<string, number>();
  for (const s of skipped) counts.set(s.name, (counts.get(s.name) ?? 0) + 1);
  for (const [key, names] of byName)
    if (names.length > 1 && names.length !== counts.get(key)) byName.delete(key);
  return skipped.map((s) => {
    if (s.sourceIndex !== undefined) {
      const file = Number.isSafeInteger(s.sourceIndex) ? batch[s.sourceIndex] : undefined;
      if (!file || file.sidecar) return s;
      const parts = file.path.split('/');
      return s.name === parts.at(-1) || (parts.length === 2 && parts.join('_') === s.name)
        ? { ...s, name: file.name }
        : s;
    }
    const original = byName.get(s.name)?.shift();
    return original ? { ...s, name: original } : s;
  });
}

/**
 * 서버는 같은 이름이 여럿이면 건너뛴 파일의 전송 순번(sourceIndex)을 돌려준다.
 * 그 순번을 빼고 접수된 수와 남은 수가 맞는 경로만 그 묶음의 파일로 확정한다.
 */
export function receivedFiles(
  batch: readonly PlannedFile[],
  paths: readonly string[],
  skipped: readonly { sourceIndex?: number; name: string }[],
): File[] {
  const omitted = new Set(skipped.map((s) => s.sourceIndex));
  const candidates = new Map<string, File[]>();
  batch.forEach((item, index) => {
    if (item.sidecar || omitted.has(index)) return;
    const group = candidates.get(item.path) ?? [];
    group.push(originalFile(item.file));
    candidates.set(item.path, group);
  });
  const count = new Map<string, number>();
  for (const path of paths) count.set(path, (count.get(path) ?? 0) + 1);
  return [...candidates].flatMap(([path, files]) =>
    count.get(path) === files.length ? files : [],
  );
}

/** 보낸 바이트 수로 지금 올라가는 파일을 찾는다 (multipart 안에서 파일은 순서대로 간다). */
export function fileAtBytes(batch: readonly PlannedFile[], loaded: number): number {
  let sum = 0;
  for (let i = 0; i < batch.length; i++) {
    sum += batch[i]?.size ?? 0;
    if (loaded < sum) return i;
  }
  return Math.max(0, batch.length - 1);
}

/**
 * 다시 보낼 파일에 이번에 정한 상대경로를 붙인다. 일부만 다시 보내도 이름표가 처음과 같게 정해진다.
 * (`이름표/파일명`은 두 부분이라 서버도, planUpload도 벗기지 않는다.)
 */
export function pinPath(f: PlannedFile): File {
  // 전체 묶음을 같은 키로 다시 보낼 때에는 처음 선택한 경로가 그대로 필요하다.
  const { file } = f;
  const copy = new File([file], file.name, { type: file.type, lastModified: file.lastModified });
  Object.defineProperty(copy, 'webkitRelativePath', { value: f.path, configurable: true });
  copiedFrom(copy, file);
  return copy;
}

/** 묶음 안의 사진 수 (짝인 JSON은 세지 않는다) */
export const photosIn = (batch: readonly PlannedFile[]): number =>
  batch.reduce((n, f) => n + (f.sidecar ? 0 : 1), 0);
