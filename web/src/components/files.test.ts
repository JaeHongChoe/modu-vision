import { describe, expect, it } from 'vitest';
import { collectDropped } from './files';

/** 브라우저의 FileSystemEntry를 흉내 낸 작은 가짜 (폴더 끌어놓기 읽기 시험) */
const fileEntry = (name: string): FileSystemEntry =>
  ({
    isFile: true,
    isDirectory: false,
    name,
    file: (ok: (f: File) => void) => ok(new File(['x'], name)),
  }) as unknown as FileSystemEntry;

const dirEntry = (name: string, children: FileSystemEntry[]): FileSystemEntry => {
  const queue = [children]; // readEntries는 한 번에 일부만 주고, 빈 배열이 끝이다
  return {
    isFile: false,
    isDirectory: true,
    name,
    createReader: () => ({
      readEntries: (ok: (e: FileSystemEntry[]) => void) => ok(queue.shift() ?? []),
    }),
  } as unknown as FileSystemEntry;
};

const dropOf = (entries: (FileSystemEntry | null)[], plain: File[] = []): DataTransfer =>
  ({
    files: plain,
    items: entries.map((e) => ({ kind: 'file', webkitGetAsEntry: () => e })),
  }) as unknown as DataTransfer;

describe('끌어다 놓은 폴더 읽기', () => {
  it('폴더 안쪽 파일을 상대경로와 함께 모은다', async () => {
    const dt = dropOf([
      dirEntry('나사', [
        dirEntry('좋음', [fileEntry('a.png')]),
        dirEntry('나쁨', [fileEntry('b.png'), fileEntry('c.png')]),
        fileEntry('메모.txt'),
      ]),
    ]);
    const files = await collectDropped(dt);
    expect(files.map((f) => f.webkitRelativePath).sort()).toEqual([
      '나사/나쁨/b.png',
      '나사/나쁨/c.png',
      '나사/메모.txt',
      '나사/좋음/a.png',
    ]);
    expect(files.find((f) => f.name === 'a.png')?.size).toBe(1);
  });
  it('폴더 없이 놓인 파일은 상대경로가 비어 있다', async () => {
    const files = await collectDropped(dropOf([fileEntry('a.png')]));
    expect(files.map((f) => [f.name, f.webkitRelativePath || ''])).toEqual([['a.png', '']]);
  });
  it('항목을 읽을 수 없는 브라우저면 dataTransfer.files를 쓴다', async () => {
    const plain = [new File(['x'], 'p.png')];
    expect(await collectDropped(dropOf([null], plain))).toEqual(plain);
  });
});
