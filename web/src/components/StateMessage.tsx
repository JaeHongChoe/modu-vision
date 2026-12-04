import { Link } from 'react-router-dom';
import { common } from '../messages';
import { Button } from './Button';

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

export function ErrorBlock({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="err" role="alert">
      <span className="x" aria-hidden="true">
        !
      </span>
      <div>
        <h2>{common.loadFailedTitle}</h2>
        <p>{message}</p>
        <div className="row acts">
          {onRetry && <Button onClick={onRetry}>{common.retry}</Button>}
          <Link className="btn" to="/">
            {common.home}
          </Link>
        </div>
      </div>
    </div>
  );
}
