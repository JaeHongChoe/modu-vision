/** 바이트 순서 표시(BOM). 이 표시가 있어야 스프레드시트 프로그램이 CSV를 UTF-8로 연다. 서버가 만드는 CSV에도 있다. */
const MARK = '\uFEFF';

/** 내려받는 CSV. 서버의 CSV(utf-8-sig)와 같이 표시를 앞에 둔다. */
export const csvBlob = (lines: readonly string[]): Blob =>
  new Blob([MARK + lines.join('\n') + '\n'], { type: 'text/csv;charset=utf-8' });

export type CsvText = { text: string; encoding: 'utf-8' | 'cp949' };

function decode(label: string, bytes: ArrayBuffer): string | null {
  try {
    return new TextDecoder(label, { fatal: true }).decode(bytes);
  } catch (error) {
    if (error instanceof TypeError) return null;
    throw error;
  }
}

/**
 * 고른 CSV의 글자. 잘못된 바이트를 대체 글자로 바꾸지 않는다: UTF-8이 아니면 CP949로 읽고 그렇게 읽었다고 알리며,
 * 둘 다 아니면 null이다. 앞의 표시는 떼어 낸다.
 */
export function readCsv(bytes: ArrayBuffer): CsvText | null {
  const utf8 = decode('utf-8', bytes);
  if (utf8 !== null) return { text: utf8, encoding: 'utf-8' };
  // 브라우저의 'euc-kr'은 확장 완성형까지 담은 CP949다 (WHATWG Encoding).
  const korean = decode('euc-kr', bytes);
  return korean === null ? null : { text: korean, encoding: 'cp949' };
}
