import { AllowanceLine } from '../../components/AllowanceLine';
import { Button } from '../../components/Button';
import { ProgressBar } from '../../components/ProgressBar';
import { RichText } from '../../components/RichText';
import { formatBytes } from '../../domain/format';
import { board as B, upload as M } from '../../messages';
import { recorded as recordedMiss } from '../../messages.labelRequests';
import { photoWork as W } from '../../messages.photowork';
import type { Uploader } from './useUpload';
import { FileRows } from './FileRows';

/** 올리는 중의 진행(파일 수·크기·지금 파일)과 취소, 끝난 뒤의 요약(취소·실패·건너뜀). */
export function UploadPanel({
  uploader,
  allowance = true,
  inDrop = false,
  labelFilesHint,
}: {
  uploader: Uploader;
  /** 사진이 없을 때에는 진행 상태를 큰 사진 추가 칸에 표시한다. */
  inDrop?: boolean;
  /** 건너뛴 파일에 박스 파일(JSON·XML·TXT)이 있을 때 건너뜀 목록 위에 보일 안내 (불량 위치 검출) */
  labelFilesHint?: string;
  /** false: 남은 허용량 줄은 화면에서 따로 보인다 (머리에 줄을 하나 더 쌓지 않는다) */
  allowance?: boolean;
}) {
  const quota = allowance ? <AllowanceLine kind="uploads" /> : null;
  const { state, choice } = uploader;
  if (choice) {
    const {
      old,
      destination,
      saved,
      remaining,
      checking,
      uncertain,
      incomparable,
      photos: n,
    } = choice;
    return (
      <div className="upload warn" role="alert">
        <p>
          <b>{choice.reason}</b>
        </p>
        {saved.map(([dest, count]) => (
          <p key={dest}>{M.savedUnder(dest, count)}</p>
        ))}
        {checking ? (
          <p>{M.checkEarlier}</p>
        ) : (
          <>
            {uncertain && !incomparable && <p>{M.stillUnknown}</p>}
            {!incomparable && remaining > 0 && <p>{M.remaining(old, remaining)}</p>}
            {!n && <p>{M.allStored}</p>}
            <div className="acts">
              {incomparable ? (
                <Button size="sm" onClick={uploader.dismiss}>
                  {M.dismiss}
                </Button>
              ) : (
                remaining > 0 && (
                  // 앞의 것이 저장되었는지 모르면, 두 번 들어가지 않는 이어서 보내기를 앞세운다.
                  <Button
                    size="sm"
                    variant={uncertain ? 'primary' : undefined}
                    onClick={uploader.resume}
                  >
                    {M.previousDrop(old)}
                  </Button>
                )
              )}
              <Button
                size="sm"
                variant={uncertain && remaining > 0 ? undefined : 'primary'}
                onClick={uploader.replace}
              >
                {n ? M.newDrop(destination, n) : M.dismiss}
              </Button>
            </div>
          </>
        )}
      </div>
    );
  }
  if (state.phase === 'running') {
    const { done, total, bytesDone, bytesTotal, current, failed, phase } = state.progress;
    const fraction =
      bytesTotal && bytesDone != null ? bytesDone / bytesTotal : total ? done / total : null;
    const progress = (
      <div className="upload" role="region" aria-label={M.regionLabel}>
        <div className="upload-head">
          <b>{M.running}</b>
          <span className="upload-count" aria-live="polite">
            {M.count(done, total || '?')}
            {bytesTotal && bytesDone != null
              ? ` · ${formatBytes(bytesDone)} / ${formatBytes(bytesTotal)}`
              : ''}
          </span>
          <span className="sp" />
          <Button size="sm" onClick={uploader.cancel}>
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
    return inDrop ? <div className="drop">{progress}</div> : progress;
  }
  // 올리기 전에는 이 계정의 남은 허용량을 한 줄로 보인다 (제한이 없으면 아무것도 없다).
  if (state.phase !== 'finished') return quota;
  const { result } = state;
  const failed = result.failed ?? [];
  const skipped = result.skippedLines ?? [];
  // 폴더 이름을 이름표로 쓰지 않은 경우만 알린다 (이름표와 같은 이름이면 늘 하던 대로다)
  const lone = result.loneFolder?.asLabel === false ? result.loneFolder : undefined;
  const recorded = result.recordedDefects ?? 0;
  if (!result.cancelled && failed.length === 0 && skipped.length === 0 && !lone && !recorded)
    return quota;
  const close = (
    <Button size="sm" onClick={uploader.dismiss}>
      {M.dismiss}
    </Button>
  );
  const readList = (
    <Button
      size="sm"
      variant={result.refused ? 'primary' : undefined}
      disabled={uploader.reading}
      onClick={uploader.readList}
    >
      {uploader.reading ? B.readingList : B.readList}
    </Button>
  );
  return (
    <div
      className={failed.length ? 'upload warn' : 'upload warn info'}
      role={failed.length ? 'alert' : 'status'}
    >
      {result.refused !== undefined && (
        <p>
          <b>{M.continueRefused(result.refused)}</b> {failed.length > 0 && M.earlierUnknown}
        </p>
      )}
      {result.cancelled && (
        <p>
          <b>{M.cancelledTitle}</b>{' '}
          {state.count === 'checking'
            ? M.cancelChecking
            : state.count === 'unknown'
              ? result.added > 0
                ? M.cancelPartly(result.added)
                : M.cancelUnknown
              : M.cancelledBody(result.added)}
        </p>
      )}
      {recorded > 0 && <p className="upload-lone">{recordedMiss.imported(recorded)}</p>}
      {lone && result.added > 0 && (
        <p className="upload-lone">{W.import.loneFolder(lone.name, result.added)}</p>
      )}
      {failed.length > 0 && (
        <>
          {/* 결과 한 줄 바로 아래에 다시 보내기. 파일마다의 이유는 접어 두고 펼쳐서 본다. */}
          {result.interrupted && result.refused === undefined && (
            <p>{result.retryOriginal ? M.interruptedUnknown : M.interrupted}</p>
          )}
          <p>
            <b>
              {result.retryOriginal
                ? M.unchecked(failed.length)
                : M.partialSummary(result.added, failed.length)}
            </b>
          </p>
          <div className="acts">
            {/* 답을 잃은 전송이 거절된 뒤에는 다시 보내기보다 확인이 먼저다. */}
            {result.refused !== undefined && readList}
            <Button
              size="sm"
              variant={result.refused === undefined ? 'primary' : undefined}
              onClick={uploader.retryFailed}
            >
              {result.retryOriginal ? M.checkAndRetry : M.retryFailed(failed.length)}
            </Button>
            {close}
          </div>
          {result.interrupted &&
            (result.receivedPaths?.length ? (
              <details>
                <summary>{M.receivedFiles}</summary>
                <FileRows className="upload-list" files={result.receivedPaths} />
              </details>
            ) : (
              <p>{M.noReceivedFiles}</p>
            ))}
          <details>
            <summary>
              {result.retryOriginal
                ? M.checkFiles
                : result.interrupted
                  ? M.resendFiles
                  : M.failedList}
            </summary>
            <FileRows
              className="upload-list"
              files={failed}
              render={(f) => (
                <>
                  <span className="mono">{f.name}</span> — {f.reason}
                </>
              )}
            />
          </details>
        </>
      )}
      {labelFilesHint && skipped.some((line) => /\.(json|xml|txt)`/i.test(line)) && (
        <p>{labelFilesHint}</p>
      )}
      {skipped.length > 0 && (
        <details open={skipped.length <= 20}>
          <summary>{M.skippedTitle(skipped.length)}</summary>
          <FileRows
            className="upload-list"
            files={skipped}
            render={(line) => <RichText text={line} />}
          />
        </details>
      )}
      {!failed.length && (
        <div className="acts">
          {state.count === 'unknown' && readList}
          {close}
        </div>
      )}
    </div>
  );
}
