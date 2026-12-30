import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { common } from '../messages';
import { usePageTitle } from '../usePageTitle';
import { Button } from './Button';
import { PageHead, type Back } from './PageHeading';

/** 일부 정보만 읽지 못했을 때는 현재 화면에서 해당 정보만 다시 요청한다. */
export function RetryNotice({
  message,
  onRetry,
  retryLabel,
}: {
  message: string;
  onRetry: () => void;
  retryLabel?: string;
}) {
  return (
    <div className="row warn" role="alert">
      <span>{message}</span>
      <Button size="sm" onClick={onRetry}>
        {retryLabel ?? common.retry}
      </Button>
    </div>
  );
}

/** 기다림의 한 모양. 내용이 놓일 높이를 먼저 잡아 두어 자료가 들어와도 아래쪽이 덜 움직인다. */
export function LoadingBlock({ text = common.loading }: { text?: string }) {
  return (
    <div className="center state-block" role="status" aria-live="polite">
      <div className="loading-bar">
        <i style={{ width: '40%' }} />
      </div>
      <p className="muted">{text}</p>
    </div>
  );
}

/** 서버가 까닭을 말하지 않은 실패의 문장. 화면에서는 할 일만 보인다. */
const NO_REASON: readonly string[] = [common.serverFailed, common.requestFailed];

/**
 * 실패의 한 모양. 서버가 보낸 까닭이 있으면 그대로 보이고, 그 문장에 할 일이 없으면 다시 시도하고 관리자에게
 * 알리라는 문장을 붙인다. 저장한 자료가 무사한지는 서버가 말하지 않았으므로 약속하지 않는다.
 */
export function ErrorBlock({
  message,
  onRetry,
  children,
}: {
  message: string;
  onRetry?: () => void;
  children?: ReactNode;
}) {
  const reason = NO_REASON.includes(message.trim()) ? '' : message;
  const advice = onRetry && !reason.includes('십시오') ? common.loadFailedAdvice : '';
  return (
    <div className="err" role="alert">
      <span className="x" aria-hidden="true">
        !
      </span>
      <div>
        <h2>{common.loadFailedTitle}</h2>
        {(reason || advice) && <p>{[reason, advice].filter(Boolean).join(' ')}</p>}
        <div className="row acts">
          {children}
          {onRetry && <Button onClick={onRetry}>{common.retry}</Button>}
          <Link className="btn" to="/">
            {common.home}
          </Link>
        </div>
      </div>
    </div>
  );
}

/**
 * 화면 전체를 아직 읽지 못했거나 읽기에 실패했을 때. 제목과 돌아갈 길은 그대로 두고 그 아래에 기다림이나 실패를 놓는다.
 * `error`를 주면 실패, 주지 않으면 기다림이다.
 */
export function PageState({
  title,
  project,
  back,
  above,
  text,
  error,
  onRetry,
  children,
}: {
  title: string;
  /** 탭 제목에 넣을 프로젝트 이름 */
  project?: string;
  back?: Back;
  above?: ReactNode;
  text?: string;
  error?: string;
  onRetry?: () => void;
  children?: ReactNode;
}) {
  usePageTitle(title, project);
  return (
    <section className="screen" aria-busy={error === undefined || undefined}>
      <PageHead back={back} above={above} title={title} />
      {error === undefined ? (
        <LoadingBlock text={text} />
      ) : (
        <ErrorBlock message={error} onRetry={onRetry}>
          {children}
        </ErrorBlock>
      )}
    </section>
  );
}
