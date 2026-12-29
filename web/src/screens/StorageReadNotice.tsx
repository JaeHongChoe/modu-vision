import { useContext, useCallback, useEffect, useMemo, useSyncExternalStore } from 'react';
import { useQueryClient, type QueryFilters } from '@tanstack/react-query';
import { Link, useLocation } from 'react-router-dom';
import { SharedReadCode } from './sharedReadCode';
import { common } from '../messages';
import { ApiError, useCanAdminister } from '../api';
import { spaceWarning, storageWarning, type ActionProblem } from '../api/storageWarning';
import { Button } from '../components/Button';
import { ErrorBlock, RetryNotice } from '../components/StateMessage';
import { overview as M } from '../messages.operation';
import { storageText } from '../messages.lifecycle';

/** 여러 상태 조회가 함께 실패해도 경고는 한 번만 표시한다. 저장 요청은 다시 보내지 않는다. */
export function useStorageReadNotice(projectId?: string) {
  const client = useQueryClient();
  const cache = client.getQueryCache();
  const subscribe = useCallback((notify: () => void) => cache.subscribe(notify), [cache]);
  const filter = useMemo<QueryFilters>(
    () => ({
      type: 'active',
      predicate: ({ state, queryKey }) => {
        if (projectId) return queryKey[1] === projectId && !!storageWarning(state.error);
        // 직접 열 수 있는 설정·백업 화면은 그 위치에 별도로 원인과 재시도를 표시한다.
        return (
          ![
            'alertMail',
            'webhook',
            'assistant',
            'inferenceKeys',
            'models',
            'serverBackups',
            'copyReports',
            'pretrainedFiles',
          ].includes(String(queryKey[0])) && !!storageWarning(state.error)
        );
      },
    }),
    [projectId],
  );
  const detail = useSyncExternalStore(subscribe, () => {
    const failures = cache.findAll(filter);
    // 이름표 수만 읽지 못했으면 운영 준비 칸에서 안내한다. 함께 실패했을 때는 한 번에 다시 읽는다.
    if (
      !failures.length ||
      (projectId &&
        failures.every(({ queryKey }) => queryKey[0] === 'organize' && queryKey[2] === 'facets'))
    )
      return null;
    const generic = spaceWarning();
    return (
      failures
        .map(({ state }) => storageWarning(state.error))
        .find((warning) => warning && warning !== generic) ?? generic
    );
  });
  const blocked = detail !== null;
  const retry = useCallback(() => {
    void client.refetchQueries(filter, { cancelRefetch: false });
  }, [client, filter]);
  useEffect(() => {
    if (!blocked) return;
    const timer = window.setInterval(retry, 10000);
    return () => window.clearInterval(timer);
  }, [blocked, retry]);
  if (!blocked) return null;
  return <StorageProblem projectId={projectId} onRetry={retry} detail={detail} aggregate />;
}

export function StorageReadNotice() {
  return useStorageReadNotice();
}

export function StorageLink({ projectId }: { projectId?: string | null }) {
  const { pathname, search } = useLocation();
  const selected = projectId ?? new URLSearchParams(search).get('project');
  const storage = '/admin/storage';
  if (pathname.replace(/\/$/, '') === storage) return null;
  return (
    <Link
      className="link small storage-route"
      to={selected ? storage + '?project=' + encodeURIComponent(selected) : storage}
      target="_blank"
      rel="noopener"
    >
      {M.checkSpace}
    </Link>
  );
}

/** 쓰기를 자동으로 되풀이하지 않는다. 관리자는 입력을 남겨 두고 새 탭에서 여유 공간을 확인한다. */
export function ActionMessage({
  problem,
  admin,
  project,
}: {
  problem: ActionProblem;
  admin: boolean;
  project?: string | null;
}) {
  if (typeof problem === 'string') return problem;
  return (
    <>
      {storageText(admin, problem.storage)} {admin && <StorageLink projectId={project} />}
    </>
  );
}

function StorageProblem({
  projectId,
  onRetry,
  aggregate,
  message,
  home,
  detail,
}: {
  projectId?: string;
  onRetry: () => void;
  aggregate?: boolean;
  message?: string;
  home?: boolean;
  detail?: string;
}) {
  const admin = useCanAdminister();
  return (
    <div className="row warn" role="alert">
      <span>
        {message ?? M.statusUnknown} {storageText(admin, detail)}
      </span>
      <div className="row">
        {admin && <StorageLink projectId={projectId} />}
        <Button size="sm" onClick={onRetry}>
          {aggregate ? M.readAgain : common.retry}
        </Button>
        {home && (
          <Link className="link small" to="/">
            {common.home}
          </Link>
        )}
      </div>
    </div>
  );
}

/** 이 버전이 제공하지 않는 기능은 고장이 아니다. 서버의 문장만 보이고 다시 읽기를 권하지 않는다. */
export const notOffered = (error: unknown): error is ApiError =>
  error instanceof ApiError && error.code === 'line_not_offered';
export function NotOffered({ error }: { error: ApiError }) {
  return (
    <p className="small muted" role="status">
      {error.message}
    </p>
  );
}

/** 공통 상태 경고에 다시 읽기 단추가 있으므로 해당 구역에는 읽지 못한 내용만 표시한다. */
export function ReadFailure({
  error,
  message,
  retryLabel,
  onRetry,
  block = false,
  standalone,
  projectId,
}: {
  error: unknown;
  message: string;
  retryLabel?: string;
  onRetry: () => void;
  block?: boolean;
  /** 공통 상태 경고 범위 밖의 조회는 이 자리에서 원인과 재시도를 제공한다. */
  standalone?: boolean;
  projectId?: string;
}) {
  const warning = storageWarning(error);
  const shared = useContext(SharedReadCode);
  if (notOffered(error)) return <NotOffered error={error} />;
  if (shared && shared(error))
    return (
      <p className="small muted" role="status">
        {message}
      </p>
    );
  if (standalone && warning)
    return (
      <StorageProblem
        projectId={projectId}
        onRetry={onRetry}
        home={block}
        message={message === warning ? undefined : message}
        detail={warning}
      />
    );
  if (warning)
    return (
      <p className="small muted" role="status">
        <span>{message}</span>
        {block && (
          <>
            {' '}
            <Link className="link" to="/">
              {common.home}
            </Link>
          </>
        )}
      </p>
    );
  if (block) return <ErrorBlock message={message} onRetry={onRetry} />;
  return <RetryNotice message={message} onRetry={onRetry} retryLabel={retryLabel} />;
}
