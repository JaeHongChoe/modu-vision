import { serverFolders } from '../messages.inspect';

const hidden = /[\p{Cf}\p{Cc}\p{Zl}\p{Zp}\u034f\u115f\u1160\u2800\u3164\uffa0]/gu;

/** 브라우저에서 같아 보이는 등록 이름을 찾는다. 경로나 실제 등록 값은 바꾸지 않는다. */
export function folderNameKey(name: string) {
  return name
    .replace(/\p{White_Space}/gu, ' ')
    .replace(hidden, '')
    .replace(/\p{Variation_Selector}/gu, '')
    .trim()
    .replace(/ +/gu, ' ')
    .normalize('NFC');
}

export function folderNameProblem(value: string) {
  const name = value.trim();
  if (/[\\/]/u.test(name)) return 'invalidName';
  if (name.length > 120 && Array.from(name).length > 120) return 'nameLength';
  if (
    value.search(hidden) >= 0 ||
    name.includes('  ') ||
    (name && !/[\p{L}\p{N}\p{P}\p{S}]/u.test(name))
  )
    return 'unsafeName';
  return undefined;
}

export function folderDestination(row: {
  name: string;
  output?: string | null;
  outputName?: string | null;
}) {
  return row.output ? row.outputName || serverFolders.outputFallback(row.name) : null;
}
