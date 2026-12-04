import { AllowanceLine } from '../../components/AllowanceLine';
import { Button } from '../../components/Button';
import { ProgressBar } from '../../components/ProgressBar';
import { RichText } from '../../components/RichText';
import { formatBytes } from '../../domain/format';
import { upload as M } from '../../messages';
import type { Uploader } from './useUpload';

const SHOWN_FAILED = 5;

/** 올리는 중의 진행(파일 수·크기·지금 파일)과 취소, 끝난 뒤의 요약(취소·실패·건너뜀). */
export function UploadPanel({
  uploader,
  allowance = true,
}: {
  uploader: Uploader;
  /** false: 남은 허용량 줄은 화면의 사진 추가 칸이 직접 보인다 (머리에 줄을 하나 더 쌓지 않는다) */
  allowance?: boolean;
}) {
  const quota = allowance ? <AllowanceLine kind="uploads" /> : null;
  const { state } = uploader;
  if (state.phase === 'running') {
    const { done, total, bytesDone, bytesTotal, current, failed, phase } = state.progress;
    const fraction = bytesTotal ? (bytesDone ?? 0) / bytesTotal : total ? done / total : 0;
    return (
      <div className="upload" role="region" aria-label={M.regionLabel}>
        <div className="upload-head">
          <b>{state.cancelling ? M.cancelling : M.running}</b>
          <span className="upload-count" aria-live="polite">
            {M.count(done, total || '?')}
            {bytesTotal ? ` · ${formatBytes(bytesDone ?? 0)} / ${formatBytes(bytesTotal)}` : ''}
          </span>
          <span className="sp" />
          <Button size="sm" disabled={state.cancelling} onClick={uploader.cancel}>
            {M.cancel}
          </Button>
        </div>
        <div className={phase === 'checking' ? 'upload-bar checking' : 'upload-bar'}>
          <ProgressBar value={fraction} label={M.progressLabel} className="loading-bar" />
        </div>
        <p className="upload-file small muted">
          {phase === 'checking' ? (
            M.checking
          ) : current ? (
            <>
              {M.current} <span className="mono">{current}</span>
            </>
          ) : (
            M.preparing
          )}
          {failed ? <span className="upload-failed"> · {M.failedSoFar(failed)}</span> : null}
        </p>
        <p className="small muted">{M.keepOpen}</p>
      </div>
    );
  }
  // 올리기 전에는 이 계정의 남은 허용량을 한 줄로 보인다 (제한이 없으면 아무것도 없다).
  if (state.phase !== 'finished') return quota;
  const { result } = state;
  const failed = result.failed ?? [];
  const skipped = result.skippedLines ?? [];
  if (!result.cancelled && failed.length === 0 && skipped.length === 0) return quota;
  return (
    <div
      className={failed.length ? 'upload warn' : 'upload warn info'}
      role={failed.length ? 'alert' : 'status'}
    >
      {result.cancelled && (
        <p>
          <b>{M.cancelledTitle}</b> {M.cancelledBody(result.added)}
        </p>
      )}
      {failed.length > 0 && (
        <>
          <p>
            <b>{M.failedTitle(failed.length)}</b> {M.failedBody(result.added)}
          </p>
          <ul className="upload-list">
            {failed.slice(0, SHOWN_FAILED).map((f) => (
              <li key={f.name}>
                <span className="mono">{f.name}</span> — {f.reason}
              </li>
            ))}
            {failed.length > SHOWN_FAILED && <li>{M.more(failed.length - SHOWN_FAILED)}</li>}
          </ul>
        </>
      )}
      {skipped.length > 0 && (
        <details open={skipped.length <= 20}>
          <summary>{M.skippedTitle(skipped.length)}</summary>
          <ul className="upload-list">
            {skipped.slice(0, 50).map((line) => (
              <li key={line}>
                <RichText text={line} />
              </li>
            ))}
            {skipped.length > 50 && <li>{M.more(skipped.length - 50)}</li>}
          </ul>
        </details>
      )}
      <div className="acts">
        {failed.length > 0 && (
          <Button size="sm" variant="primary" onClick={uploader.retryFailed}>
            {M.retryFailed(failed.length)}
          </Button>
        )}
        <Button size="sm" onClick={uploader.dismiss}>
          {M.dismiss}
        </Button>
      </div>
    </div>
  );
}
