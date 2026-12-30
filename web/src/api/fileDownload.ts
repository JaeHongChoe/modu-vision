import { useMutation } from '@tanstack/react-query';
import { saveBlob } from '../domain/download';
import type { DownloadedFile } from './types';

/**
 * 서버의 파일을 받아 저장한다. 링크로 바로 받으면 서버가 거절한 이유를 브라우저가 화면에 남기지 않으므로,
 * 내용을 먼저 받고 거절이면 `DownloadRefusal`이 단추 옆에 서버의 문장을 보인다.
 */
export function useFileDownload<V, F extends DownloadedFile>(
  receive: (request: V) => Promise<F>,
  nameOf: (file: F, request: V) => string = (file) => file.filename,
) {
  return useMutation({
    mutationFn: receive,
    onSuccess: (file, request) => saveBlob(file.blob, nameOf(file, request)),
  });
}
