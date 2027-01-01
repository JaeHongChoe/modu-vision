import { REREAD_LIMIT_MS } from './within';
import { expect, it, vi } from 'vitest';
import { contentKey, copiedFrom, noteSent, sameContent } from './fileContent';

const photo = (body: string, name = 'a.png') => new File([body], name, { lastModified: 1 });
const key = (...bytes: number[]) => contentKey(new Uint8Array(bytes).buffer);

it('한 바이트가 다르거나 길이만 달라도 다른 값이다', () => {
  const keys = [
    key(),
    key(0),
    key(0, 0),
    key(1),
    key(0, 0, 0, 0),
    key(0, 0, 0, 0, 1),
    key(1, 2, 3, 4),
  ];
  expect(new Set(keys).size).toBe(keys.length);
  expect(key(1, 2, 3, 4, 5)).toBe(key(1, 2, 3, 4, 5));
});

it('이름과 크기, 시각이 같아도 내용이 다르면 같은 사진이 아니다', async () => {
  expect(await sameContent(photo('one'), photo('one'))).toBe(true);
  expect(await sameContent(photo('one'), photo('two'))).toBe(false);
});

it('읽을 수 없는 파일은 무엇과도 같다고 하지 않는다', async () => {
  const gone = Object.assign(photo('one'), {
    arrayBuffer: () => Promise.reject(new Error('gone')),
  });
  expect(await sameContent(gone, photo('one'))).toBe(false);
  expect(await sameContent(photo('one'), gone)).toBe(false);
});

it('보낸 뒤에 같은 자리의 파일이 바뀌어도 보낼 때의 내용과 견준다', async () => {
  let body = 'one';
  const read = () => Promise.resolve(new TextEncoder().encode(body).buffer as ArrayBuffer);
  const file = Object.assign(photo('one'), { arrayBuffer: read });
  noteSent([file]);
  expect(await sameContent(file, photo('one'))).toBe(true);
  body = 'two';
  expect(await sameContent(file, photo('two'))).toBe(false);
  // 바뀐 내용으로 한 번 더 보냈다. 서버가 어느 쪽을 받았는지 모른다.
  noteSent([file]);
  expect(await sameContent(file, photo('one'))).toBe(false);
  expect(await sameContent(file, photo('two'))).toBe(false);
});

it('경로를 붙인 사본을 보냈으면 처음 고른 파일의 내용으로 안다', async () => {
  const file = photo('one');
  const copy = photo('one', 'b.png');
  copiedFrom(copy, file);
  noteSent([copy]);
  file.arrayBuffer = () => Promise.reject(new Error('gone'));
  expect(await sameContent(file, photo('one'))).toBe(true);
});

it('SV23 응답이 없는 파일 뒤에 등록한 사진도 비교할 수 있다', async () => {
  vi.useFakeTimers();
  try {
    const blocked = Object.assign(photo('bad'), {
      arrayBuffer: () => new Promise<ArrayBuffer>(() => undefined),
    });
    const good = photo('two');
    noteSent([blocked]);
    noteSent([good]);
    await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS + 1);
    expect(await sameContent(good, photo('two'))).toBe(true);
    expect(await sameContent(blocked, photo('bad'))).toBe(false);
  } finally {
    vi.useRealTimers();
  }
});
