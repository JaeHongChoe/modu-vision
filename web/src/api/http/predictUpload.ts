import type { Http } from './client';

type Preview = { originalUrl?: string | null; width?: number; height?: number };

/** 브라우저가 직접 표시하지 못하는 TIFF만 서버에 PNG 미리 보기를 함께 요청한다.
 * 확장자를 바꿔 저장해도 서버는 사진 내용으로 형식을 판별한다. */
export async function predictUpload<T>(http: Http, model: string, file: File) {
  const [a, b, c, d] = new Uint8Array(await file.slice(0, 4).arrayBuffer());
  const tiff =
    (a === 73 && b === 73 && (c === 42 || c === 43) && d === 0) ||
    (a === 77 && b === 77 && c === 0 && (d === 42 || d === 43));
  const form = new FormData();
  form.append('file', file, file.name);
  if (tiff) form.append('preview', 'inline');
  const result = await http.postForm<T & Preview>(
    `${model}/predict${tiff ? '?explain=true' : ''}`,
    form,
  );
  if (result.originalUrl && !result.originalUrl.startsWith('data:image/png;base64,'))
    result.originalUrl = http.url(result.originalUrl.replace(/^\/api\/v2/, ''));
  return result;
}
