import { PageHead } from '../../components/PageHeading';
import { useRef, useState } from 'react';
import { Button } from '../../components/Button';
import { ErrorBlock } from '../../components/StateMessage';
import { formatShortId } from '../../domain/format';
import { runStart } from '../../messages.review';
import { common } from '../../messages';
import { readError } from '../../messages.sfRun';
import { operatePath } from '../operation/paths';
import { missingRun, runErrorMessage } from './keepRead';
import { disconnected } from './unsaved';
import { usePressAfterMove } from './movedUnder';
import { WithdrawalWait, WithdrawalWarnings } from './WithdrawalWarnings';
import './run-read-error.css';

/** 검사를 한 번도 읽지 못했거나 더는 볼 수 없는 화면. 모든 역할이 같은 문장과 같은 길을 본다. */
export function RunReadError({
  projectId,
  runId,
  error,
  onRetry,
}: {
  projectId: string;
  runId: string;
  error: unknown;
  onRetry: () => void;
}) {
  return (
    <section className="screen">
      <PageHead
        back={{ to: operatePath(projectId, 'inspect'), label: readError.toList }}
        title={runStart.runIdTitle(formatShortId(runId))}
      >
        <WithdrawalWait projectId={projectId} />
      </PageHead>
      <WithdrawalWarnings projectId={projectId} run={runId} />
      <ErrorBlock message={runErrorMessage(error)} {...(missingRun(error) ? {} : { onRetry })} />
    </section>
  );
}

/**
 * 운영 탭이 있는 화면 위의 한 줄 안내. 열어 둔 확인과 목록은 그대로 둔다. 탭의 빈 오른쪽에 놓이고 자리를 차지하지
 * 않으므로 나타나거나 사라질 때 누르려던 단추가 움직이지 않는다.
 */
interface NoticeProps {
  error: unknown;
  onRetry: () => void;
  readOnly?: boolean;
}

export function RunReadNotice({ error, onRetry, readOnly }: NoticeProps) {
  return (
    <div className="run-read-notice in-tabs">
      <div role="alert">
        <Sentence error={error} readOnly={readOnly} />
        <Button size="sm" onClick={onRetry}>
          {common.retry}
        </Button>
      </div>
    </div>
  );
}

const Sentence = ({ error, readOnly }: Pick<NoticeProps, 'error' | 'readOnly'>) => (
  <span>
    {runErrorMessage(error)} {readError.kept}{' '}
    {!readOnly && disconnected(error) && readError.disconnected}
  </span>
);

/**
 * 링크로 연 사진 위의 안내. 탭이 없으므로 확인 위에 자기 줄을 차지한다. 다시 읽은 뒤에도 화면을 떠날 때까지 줄을 남긴다.
 * 줄의 높이는 문장의 길이와 관계없이 같다(run-read-error.css): 문장이 바뀌어도 아래의 단추가 움직이지 않는다.
 * 처음 나타날 때는 아래가 모두 내려가므로 포인터 밑으로 온 단추의 누름을 잠시 받지 않는다. 오류가 없을 때도 화면에 늘 둔다.
 */
export function LinkedReadNotice({ error, onRetry, readOnly }: NoticeProps) {
  const line = useRef<HTMLDivElement>(null);
  const [shown, setShown] = useState(false);
  if (error && !shown) setShown(true);
  usePressAfterMove(line);
  if (!error && !shown) return null;
  return (
    <div className="run-read-notice own-line" ref={line}>
      {error ? (
        <div role="alert">
          <Sentence error={error} readOnly={readOnly} />
          <Button size="sm" onClick={onRetry}>
            {common.retry}
          </Button>
        </div>
      ) : (
        <p className="small muted" role="status">
          {readError.again}
        </p>
      )}
    </div>
  );
}
