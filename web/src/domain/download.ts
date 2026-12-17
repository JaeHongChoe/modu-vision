/** 받은 내용을 브라우저의 파일로 내려받게 한다. */
export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.append(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** 보고서 표지의 문서 번호와 맞춘다 (report_tables.document_number). */
export function reportNumber(jobId: string): string | null {
  return /^[a-f0-9]{32}$/i.test(jobId) ? `RPT-${jobId.slice(0, 10).toUpperCase()}` : null;
}

/** 확장자를 뺀 파일 이름 */
export const stemOf = (file: string): string => file.replace(/\.[^./\\]+$/, '') || file;

/**
 * 내려받는 파일의 이름: "프로젝트 이름_종류_2026-12-12_0148.확장자".
 * 같은 폴더에 여러 번 받아도 구별되고, 파일 탐색기에서 무엇인지 알 수 있게 한다.
 * 운영체제가 막는 글자(\\ / : * ? " < > |)와 제어 문자는 밑줄로 바꾼다.
 */
export function exportFileName(
  project: string,
  kind: string,
  ext: string,
  at: Date | string | null = new Date(),
): string {
  const safe = (text: string) =>
    text
      // eslint-disable-next-line no-control-regex
      .replace(/[\\/:*?"<>|\u0000-\u001f]/g, '_')
      .replace(/\s+/g, ' ')
      .trim()
      .slice(0, 80);
  const when = at ? new Date(at) : null;
  const pad = (n: number) => String(n).padStart(2, '0');
  const stamp =
    when && !Number.isNaN(when.getTime())
      ? `_${when.getFullYear()}-${pad(when.getMonth() + 1)}-${pad(when.getDate())}_${pad(when.getHours())}${pad(when.getMinutes())}`
      : '';
  // 긴 한글 이름이 문서 번호, 시각이나 확장자를 밀어내지 않도록 앞부분만 줄인다.
  const tail = `_${safe(kind)}${stamp}.${ext.replace(/^\./, '')}`;
  const encoder = new TextEncoder();
  let available = 255 - encoder.encode(tail).length;
  let prefix = '';
  for (const char of safe(project) || 'project') {
    available -= encoder.encode(char).length;
    if (available < 0) break;
    prefix += char;
  }
  return prefix.trimEnd() + tail;
}
