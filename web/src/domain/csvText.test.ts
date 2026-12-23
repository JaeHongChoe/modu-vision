import { describe, expect, it } from 'vitest';
import { csvBlob, readCsv } from './csvText';

const TEXT = 'photoId,region,text,revision\np1,1,검사 7,0\n';
const utf8 = [...new TextEncoder().encode(TEXT)];
const bytes = (values: number[]) => new Uint8Array(values).buffer;
const ascii = (text: string) => [...text].map((c) => c.charCodeAt(0));
// 한국어 Windows에서 저장한 같은 내용. 완성형에 없고 CP949에만 있는 글자('똠')는 브라우저만 읽으므로(Node의 해독기는
// 그 앞 바이트를 버린다) e2e/reading.spec.ts가 확인한다.
const cp949 = [
  ...ascii('photoId,region,text,revision\np1,1,'),
  ...[0xb0, 0xcb, 0xbb, 0xe7],
  ...ascii(' 7,0\n'),
];

describe('전사 CSV의 글자', () => {
  it('UTF-8은 바이트 순서 표시가 있어도 없어도 같은 글자다', () => {
    const read = { text: TEXT, encoding: 'utf-8' };
    expect(readCsv(bytes(utf8))).toEqual(read);
    expect(readCsv(bytes([0xef, 0xbb, 0xbf, ...utf8]))).toEqual(read);
  });

  it('CP949로 저장한 파일은 한글을 그대로 읽고 그렇게 읽었다고 말한다', () => {
    expect(readCsv(bytes(cp949))).toEqual({ text: TEXT, encoding: 'cp949' });
  });

  it('둘 다 아닌 바이트는 대체 글자로 바꾸지 않고 거절한다', () => {
    expect(readCsv(bytes([...utf8, 0xff]))).toBeNull();
    // 스프레드시트의 "유니코드 텍스트"(UTF-16)
    expect(readCsv(bytes([0xff, 0xfe, 0x70, 0x00, 0x80, 0xac]))).toBeNull();
  });

  it('서식은 바이트 순서 표시로 시작하고, 그대로 다시 읽힌다', async () => {
    const made = await csvBlob(['photoId,region,text,revision', 'p1,1,,0']).arrayBuffer();
    expect([...new Uint8Array(made).slice(0, 3)]).toEqual([0xef, 0xbb, 0xbf]);
    expect(readCsv(made)?.text).toBe('photoId,region,text,revision\np1,1,,0\n');
  });
});
