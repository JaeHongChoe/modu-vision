import { ApiError } from '../api/types';

/** 파일을 주지 않은 이유. 서버가 이유를 주지 않았으면 `fallback`을 보인다. */
export function DownloadRefusal({ error, fallback }: { error: Error | null; fallback: string }) {
  if (!error) return null;
  return (
    <p role="alert" className="form-error">
      {error instanceof ApiError ? error.message : fallback}
    </p>
  );
}
