import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { common } from '../messages';
import { Button } from './Button';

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

export function ErrorBlock({
  message,
  onRetry,
  children,
}: {
  message: string;
  onRetry?: () => void;
  children?: ReactNode;
}) {
  return (
    <div className="err" role="alert">
      <span className="x" aria-hidden="true">
        !
      </span>
      <div>
        <h2>{common.loadFailedTitle}</h2>
        <p>{message}</p>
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
