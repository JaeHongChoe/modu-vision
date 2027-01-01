import { useLayoutEffect, useMemo, useSyncExternalStore } from 'react';
import { Link } from 'react-router-dom';
import { useApi } from '../api';
import { useWithdrawalStatus } from '../api/withdrawalHooks';
import { withdrawalBook } from '../api/withdrawalWarnings';
import { frameSentences } from '../domain/withdrawal';
import { withdrawal as M } from '../messages';
import { fitNow } from './data/useFitHeight';
import { operatePath } from './operation/paths';
import { useStatusFailureTold } from './statusFailure';
import { ReadFailure } from './StorageReadNotice';
import './project-warnings.css';

/**
 * 합격을 취소했지만 부품이 아직 양품으로 나갈 수 있다는 프로젝트의 경고. 프로젝트의 모든 화면이 서는 틀(App.tsx)이
 * 한 번 그리므로 화면마다 넣지 않고, 새로 만든 화면에도 있다. 서버의 문장은 여기에서만 말한다. 검사의 화면은 그 검사의
 * 사진에 관한 것만 더한다(inspection/WithdrawalWarnings.tsx). 관리자의 판정 기록은 고른 프로젝트의 것을 그린다.
 * 닫거나 접는 단추가 없고, 언제 나타나고 없어지는지는 domain/withdrawal.ts가 정한다.
 */
export function ProjectWarnings({ projectId, page }: { projectId: string; page: string }) {
  const { query, waiting } = useWithdrawalStatus(projectId, page);
  const book = withdrawalBook(useApi());
  const kept = useSyncExternalStore(book.subscribe, book.snapshot, book.snapshot);
  const sentences = useMemo(() => frameSentences(kept, projectId), [kept, projectId]);
  const unknown = book.unknown(projectId);
  const failed = query.isError;
  // 화면이 같은 조회의 실패를 이미 말하면 문장과 단추를 더하지 않는다.
  const told = useStatusFailureTold(projectId);
  const unsettled = !failed && !unknown && book.unsettled(projectId);
  // 다시 읽지 못했으면 앞의 답에 있던 개수는 지금의 수가 아니다.
  const copies = failed ? 0 : book.copies(projectId);
  const limit = copies === null ? book.listLimit(projectId) : null;
  const tell = failed && !told;
  const status = operatePath(projectId);
  const line = unknown || unsettled || limit !== null;
  const link = page.replace(/\/$/, '') !== status && (sentences.length > 0 || line);
  // 차지하는 높이가 달라지면 사진의 자리를 바로 다시 맞춘다.
  useLayoutEffect(fitNow, [
    [JSON.stringify(sentences), unknown, unsettled, limit, tell].join('\n'),
  ]);
  return (
    <div className="project-warnings">
      {/* 위 여백에 놓여 자리를 차지하지 않는다. 답이 와서 없어져도 아래의 사진과 단추가 움직이지 않는다. */}
      {waiting && <span className="withdrawal-wait small muted">{M.waiting}</span>}
      {(sentences.length > 0 || line || tell) && (
        <div className="stack-sm" data-withdrawal="">
          {sentences.length > 0 && (
            <div className="warn" role="alert">
              <b>{M.project(limit ? 0 : copies)}</b>
              {sentences.map(({ text, earlier }) => (
                <p key={text}>
                  {earlier && <strong>{M.earlier} </strong>}
                  {text}
                </p>
              ))}
            </div>
          )}
          {(line || link) && (
            <p className={line ? undefined : 'small'}>
              {unknown && <span role="status">{M.unknown} </span>}
              {unsettled && <span role="status">{M.unsettled} </span>}
              {limit && <span role="status">{limit === 'more' ? M.firstList : M.everyList} </span>}
              {link && <Link to={status}>{M.toStatus}</Link>}
            </p>
          )}
          {tell && (
            <ReadFailure
              error={query.error}
              message={M.readFailed}
              onRetry={() => void query.refetch()}
              projectId={projectId}
            />
          )}
        </div>
      )}
    </div>
  );
}
