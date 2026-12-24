import { useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '../../components/Button';
import { ErrorBlock } from '../../components/StateMessage';
import { common } from '../../messages';
import { readError } from '../../messages.sfRun';
import { operatePath } from '../operation/paths';
import { missingRun, runErrorMessage } from './keepRead';
import { usePressAfterMove } from './movedUnder';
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
 * 운영 탭이 있는 화면 위의 한 줄 안내. 열어 둔 확인과 목록은 그대로 둔다. 탭의 빈 오른쪽에 놓이고 자리를 차지하지
 * 않으므로 나타나거나 사라질 때 누르려던 단추가 움직이지 않는다.
 */
export function RunReadNotice({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  return (
    <div className="run-read-notice in-tabs">
      <div role="alert">
        <Sentence error={error} />
        <Button size="sm" onClick={onRetry}>
          {common.retry}
        </Button>
      </div>
    </div>
  );
}

const Sentence = ({ error }: { error: unknown }) => (
  <span>
    {runErrorMessage(error)} {readError.kept}
  </span>
);

/**
 * 링크로 연 사진 위의 안내. 탭이 없으므로 확인 위에 자기 줄을 차지한다. 다시 읽은 뒤에도 화면을 떠날 때까지 그 줄의
 * 높이를 지킨다: 확정을 다시 받는 순간에 단추가 움직이지 않는다. 처음 나타날 때는 아래가 모두 내려가므로
 * 포인터 밑으로 온 단추의 누름을 잠시 받지 않는다. 오류가 없을 때도 화면에 늘 둔다.
 */
export function LinkedReadNotice({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const line = useRef<HTMLDivElement>(null);
  const [last, setLast] = useState<unknown>(null);
  if (error && error !== last) setLast(error);
  usePressAfterMove(line);
  if (!error && !last) return null;
  return (
    <div className="run-read-notice" ref={line}>
      {error ? (
        <div role="alert">
          <Sentence error={error} />
          <Button size="sm" onClick={onRetry}>
            {common.retry}
          </Button>
        </div>
      ) : (
        <div className="read-again">
          <div className="held" aria-hidden="true">
            <Sentence error={last} />
            <Button size="sm" disabled>
              {common.retry}
            </Button>
          </div>
          <p className="small muted" role="status">
            {readError.again}
          </p>
        </div>
      )}
    </div>
  );
}
