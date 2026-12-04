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

/** 확장자를 뺀 파일 이름 */
export const stemOf = (file: string): string => file.replace(/\.[^./\\]+$/, '') || file;
