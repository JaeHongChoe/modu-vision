import { Link } from 'react-router-dom';
import { Button } from '../../components/Button';
import { ErrorBlock } from '../../components/StateMessage';
import { common } from '../../messages';
import { readError } from '../../messages.sfRun';
import { operatePath } from '../operation/paths';
import { missingRun, runErrorMessage } from './keepRead';
import './run-read-error.css';

/** 검사를 한 번도 읽지 못했거나 더는 볼 수 없는 화면. 모든 역할이 같은 문장과 같은 길을 본다. */
export function RunReadError({
  projectId,
  error,
  onRetry,
}: {
  projectId: string;
  error: unknown;
  onRetry: () => void;
}) {
  return (
    <section className="screen">
      <ErrorBlock message={runErrorMessage(error)} {...(missingRun(error) ? {} : { onRetry })}>
        <Link className="btn" to={operatePath(projectId, 'inspect')}>
          {readError.toList}
        </Link>
      </ErrorBlock>
    </section>
  );
}

/**
 * 읽어 둔 화면 위의 한 줄 안내. 열어 둔 확인과 목록은 그대로 둔다.
 * 자리를 차지하지 않으므로 나타나거나 사라질 때 누르려던 단추가 움직이지 않는다.
 * `tabs`: 운영 탭이 있는 화면은 탭의 빈 오른쪽에, 없는 화면은 제목 아래 빈 오른쪽에 놓는다.
 */
export function RunReadNotice({
  error,
  onRetry,
  tabs = true,
}: {
  error: unknown;
  onRetry: () => void;
  tabs?: boolean;
}) {
  return (
    <div className={tabs ? 'run-read-notice in-tabs' : 'run-read-notice'}>
      <div role="alert">
        <span>
          {runErrorMessage(error)} {readError.kept}
        </span>
        <Button size="sm" onClick={onRetry}>
          {common.retry}
        </Button>
      </div>
    </div>
  );
}
