import { useEffect, useState } from 'react';
import { ApiError } from '../../api';

/** 권한이나 프로젝트 상태가 바뀐 경우 기존 주소·시험 기록을 다시 보여 주지 않는다. */
export function canKeepDraft(error: unknown) {
  return (
    error == null ||
    (error instanceof ApiError &&
      (error.code === 'unreachable' ||
        error.code === 'disk_nearly_full' ||
        /^http-5\d\d$/.test(error.code)))
  );
}

/** 비교 기준은 처음 읽었거나 사용자가 다시 확인한 설정이다. 5초마다 읽는 전송 상태로 덮어쓰지 않는다. */
export function useReviewedRevision(
  current: string | undefined,
  code: string,
  ...errors: unknown[]
) {
  const [reviewed, accept] = useState(current);
  useEffect(() => {
    if (reviewed === undefined && current !== undefined) accept(current);
  }, [reviewed, current]);
  const stale =
    (reviewed !== undefined && current !== undefined && reviewed !== current) ||
    errors.some((error) => error instanceof ApiError && error.code === code);
  return { stale, accept };
}
