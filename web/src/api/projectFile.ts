import { ApiError } from './types';

/** 이미 열린 프로젝트의 파일만 일시적으로 읽지 못했다. 권한 거절과 삭제는 여기에 해당하지 않는다. */
export function retainedProject(query: { data: unknown; error: unknown }) {
  return (
    !!query.data &&
    query.error instanceof ApiError &&
    query.error.code === 'project_file_unavailable'
  );
}
