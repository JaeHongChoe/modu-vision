/**
 * 고른 파일이 앞서 보낸 파일과 같은 내용인지 본다. 이름, 크기, 수정 시각, 경로가 모두 같아도 다른 사진일 수 있다.
 * 보안 연결이 아닌 주소에서도 써야 하므로 브라우저의 SHA-256(crypto.subtle)을 쓰지 않는다. 남을 속이려는 파일을 가려내는
 * 값이 아니라, 이미 이름과 크기가 같은 두 사진을 구별하는 값이다.
 */
import { REREAD_LIMIT_MS, within } from './within';

const rotate = (x: number, by: number) => (x << by) | (x >>> (32 - by));
const finish = (x: number) => {
  let h = x ^ (x >>> 16);
  h = Math.imul(h, 0x85ebca6b);
  h ^= h >>> 13;
  h = Math.imul(h, 0xc2b2ae35);
  return (h ^ (h >>> 16)) >>> 0;
};

/** 내용의 64비트 요약 (곱하는 수가 다른 MurmurHash3 두 줄) */
export function contentKey(data: ArrayBuffer): string {
  const words = new Uint32Array(data, 0, data.byteLength >>> 2);
  let a = 0x9747b28c;
  let b = 0x3c6ef372;
  const mix = (w: number) => {
    a = Math.imul(rotate(a ^ Math.imul(rotate(Math.imul(w, 0xcc9e2d51), 15), 0x1b873593), 13), 5);
    a = (a + 0xe6546b64) | 0;
    b = Math.imul(rotate(b ^ Math.imul(rotate(Math.imul(w, 0x239b961b), 16), 0xab0e9789), 17), 5);
    b = (b + 0x561ccd1b) | 0;
  };
  for (let i = 0; i < words.length; i++) mix(words[i]!);
  let tail = 0;
  for (const byte of new Uint8Array(data, words.length * 4)) tail = (tail << 8) | byte;
  mix(tail);
  return `${data.byteLength}.${finish(a ^ data.byteLength)}.${finish(b ^ data.byteLength)}`;
}

/** 읽지 못하면 undefined. 그런 파일은 무엇과도 같다고 하지 않는다. */
const read = async (file: File): Promise<string | undefined> => {
  try {
    return contentKey(await file.arrayBuffer());
  } catch {
    return undefined;
  }
};

/** 보낼 때의 내용. 고른 뒤에 같은 자리의 파일이 바뀌어도 서버가 받은 것과 비교한다. */
type Key = Promise<string | undefined>;
const sent = new WeakMap<File, { bounded: Key; complete: Key }>();
function consistent(before: Key | undefined, now: Key) {
  return before ? Promise.all([before, now]).then(([a, b]) => (a === b ? a : undefined)) : now;
}
/** 다시 보내려고 경로를 붙인 사본과 처음 고른 파일 */
const chosen = new WeakMap<File, File>();
export const originalFile = (file: File) => chosen.get(file) ?? file;
export const copiedFrom = (copy: File, file: File) => chosen.set(copy, chosen.get(file) ?? file);

/** 큰 폴더에서도 한 번에 한 장만 읽는다. */
let reading: Promise<unknown> = Promise.resolve();

/** 이제 보내는 파일들. 두 번 보낸 파일의 내용이 서로 달랐으면 서버가 어느 쪽을 받았는지 모르므로 비교하지 않는다. */
export function noteSent(files: readonly File[]) {
  for (const file of files) {
    // 원격 파일이 끝나지 않아도 다음 파일은 한도 뒤에 읽기 시작한다.
    // 다음 파일의 차례와 이 파일의 결과를 분리한다. 늦게라도 읽히면 진행 중인 대조에서 쓴다.
    const complete = reading.then(() => read(file));
    const bounded = reading.then(() => within(REREAD_LIMIT_MS, () => complete));
    reading = bounded;
    const key = chosen.get(file) ?? file;
    const before = sent.get(key);
    sent.set(key, {
      bounded: consistent(before?.bounded, bounded),
      complete: consistent(before?.complete, complete),
    });
  }
}

/** 앞서 보낸(보내려던) 파일과 새로 고른 파일의 내용이 같다. 확인할 수 없으면 같다고 하지 않는다. */
export async function sameContent(
  before: File,
  next: File,
  unread?: () => void,
  wait: 'bounded' | 'complete' = 'bounded',
): Promise<boolean> {
  if (before === next) return true;
  if (before.size !== next.size) return false;
  const was = await (sent.get(originalFile(before))?.[wait] ?? read(before));
  const now = was === undefined ? undefined : await read(next);
  if (now === undefined) unread?.();
  return now !== undefined && was === now;
}
