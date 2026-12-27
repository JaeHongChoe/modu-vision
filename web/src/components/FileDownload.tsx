import { ApiError } from '../api/types';

/** 누른 단추가 창의 맨 아래에 있으면 그 아래의 이유는 창 밖에 나타난다. 나타날 때 한 번 화면 안으로 옮긴다. */
const reveal = (line: HTMLElement | null) => line?.scrollIntoView({ block: 'nearest' });

/** 파일을 주지 않은 이유. 서버가 이유를 주지 않았으면 `fallback`을 보인다. */
export function DownloadRefusal({ error, fallback }: { error: Error | null; fallback: string }) {
  if (!error) return null;
  return (
    <p ref={reveal} role="alert" className="form-error">
      {error instanceof ApiError ? error.message : fallback}
    </p>
  );
}
