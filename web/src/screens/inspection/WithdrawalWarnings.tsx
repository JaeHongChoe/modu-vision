import { useEffect, useLayoutEffect, useMemo, useRef, useSyncExternalStore } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { keys, ROW_PAGE, useApi, type InspectionRun } from '../../api';
import { useWithdrawalStatus, WITHDRAWAL_READ_MS } from '../../api/withdrawalHooks';
import { withdrawalBook } from '../../api/withdrawalWarnings';
import { Pill } from '../../components/Tag';
import { beyond, place, shownAt } from '../../domain/withdrawal';
import { formatShortId } from '../../domain/format';
import { inspection, withdrawal as M } from '../../messages';
import { fitNow } from '../data/useFitHeight';
import { operatePath } from '../operation/paths';
import { ReadFailure } from '../StorageReadNotice';
import './withdrawal.css';

function useShown(scope: string) {
  const book = withdrawalBook(useApi());
  const kept = useSyncExternalStore(book.subscribe, book.snapshot, book.snapshot);
  return { book, kept, shown: useMemo(() => shownAt(kept, scope), [kept, scope]) };
}

/** 이 화면의 범위. run: 검사 하나, line: 라인 기록, drift: 변화 감지, 없으면 프로젝트 전체 */
type Scope = { projectId: string; run?: string; line?: string; drift?: boolean };
const placeOf = ({ projectId, run, line, drift }: Scope) =>
  run !== undefined
    ? place.run(projectId, run)
    : line !== undefined
      ? place.lines(projectId)
      : drift
        ? place.drift(projectId)
        : place.project(projectId);

/**
 * 합격을 취소했지만 부품이 아직 양품으로 나갈 수 있다는 경고. 서버의 문장을 그대로 보이고, 닫거나 접는 단추가 없다.
 * 언제 나타나고 없어지는지는 domain/withdrawal.ts가 정한다. 여기서는 프로젝트 전체의 답을 정해진 간격으로 읽고
 * (withdrawalHooks.ts), 경고가 생기거나 없어지면 범위 전체를 다시 읽는다. 연 범위에 없고 프로젝트에만 있는 경고는
 * 프로젝트의 경고로 보이고 운영 현황으로 가는 길을 함께 둔다.
 */
export function WithdrawalWarnings(scope: Scope) {
  const { projectId, run, line } = scope;
  const api = useApi();
  const qc = useQueryClient();
  const at = placeOf(scope);
  const { book, kept, shown } = useShown(at);
  const { sentences, acts, places } = shown;
  const whole = at === projectId;

  // 운영 현황은 스스로 읽고 프로젝트의 경고를 맨 위에 보인다. 그 안의 변화 감지는 쓰기가 남긴 경고가 있을 때만 읽는다.
  const alone = !whole && !scope.drift;
  const { query: project } = useWithdrawalStatus(projectId, {
    enabled: alone || (!whole && acts.length > 0),
  });
  const others = alone ? beyond(kept, projectId, at) : [];
  // 확인 중에는 목록을 다시 받지 않으므로 표시가 있는 사진만 번호로 다시 읽는다.
  const photos = places.flatMap((path) => /^photo\/(\d+)$/.exec(path)?.[1] ?? []).map(Number);
  photos.sort((a, b) => a - b);
  const marked = useQuery({
    queryKey: ['withdrawnPhotos', projectId, run, photos.join()],
    queryFn: async () => {
      let read = 0;
      for (const id of photos) {
        if (id <= read) continue;
        const page = await api.listInspectionRows(projectId, run!, {
          after: id - 1,
          limit: ROW_PAGE,
        });
        read = page.items.at(-1)?.id ?? id;
      }
      return true;
    },
    enabled: run !== undefined && photos.length > 0,
    refetchInterval: WITHDRAWAL_READ_MS,
    gcTime: 0,
  });

  const state = [at, ...sentences, ...places].join('\n');
  const before = useRef(state);
  useEffect(() => {
    if (before.current === state) return;
    before.current = state;
    if (run === undefined) return;
    void qc.invalidateQueries({ queryKey: keys.inspection(projectId, run) });
    void qc.invalidateQueries({ queryKey: ['inspectionRows', projectId, run] });
  }, [state, projectId, run, qc]);

  const unknown = !scope.drift && book.unknown(projectId);
  const failed = [project, marked].find((query) => query.isError);
  // 차지하는 높이가 달라지면 사진의 자리를 바로 다시 맞춘다.
  const height = [state, ...others.map((item) => item.field), unknown, !!failed].join('\n');
  useLayoutEffect(fitNow, [height]);
  if (!sentences.length && !others.length && !unknown && !failed) return null;
  // 방금 취소한 곳을 적는다. 다음 사진으로 넘어간 뒤에도 어느 부품의 경고인지 알 수 있어야 한다.
  const names = acts.flatMap((path) => {
    const id = path.split('/').at(-1)!;
    if (run !== undefined) return path.startsWith('photo/') ? inspection.rowNo(Number(id)) : [];
    return line !== undefined && id !== line ? formatShortId(id) : [];
  });
  const copies = others.some((item) => item.field === 'passCopyWarning')
    ? (project.data?.passCopyIssues?.inPassFolder ?? 0)
    : 0;
  return (
    <div className="stack-sm" data-withdrawal="">
      {(sentences.length > 0 || (whole && unknown)) && (
        <div className="warn" role="alert">
          <b>{[M.mark, names.join(', ')].filter(Boolean).join(' · ')}</b>
          {sentences.map((text) => (
            <p key={text}>{text}</p>
          ))}
          {whole && unknown && <p>{M.unknown}</p>}
        </div>
      )}
      {others.length > 0 && (
        <div className="warn" role="alert">
          <b>{M.project(copies)}</b>
          {others.map(({ field, text }) => (
            <p key={field}>{text}</p>
          ))}
        </div>
      )}
      {!whole && (others.length > 0 || unknown) && (
        <p className="small">
          {unknown && <span role="status">{M.unknown} </span>}
          <Link to={operatePath(projectId)}>{M.toStatus}</Link>
        </p>
      )}
      {failed && (
        <ReadFailure
          error={failed.error}
          message={M.readFailed}
          onRetry={() => void failed.refetch()}
          projectId={projectId}
        />
      )}
    </div>
  );
}

/**
 * 프로젝트 전체의 첫 답이 오기 전의 한 줄. 바로 위에 있는 칸의 아래 여백에 놓이고 자리를 차지하지 않으므로, 답이 와서
 * 없어져도 아래의 사진과 단추가 움직이지 않는다 (withdrawal.css).
 */
export function WithdrawalWait({ projectId }: { projectId: string }) {
  const { waiting } = useWithdrawalStatus(projectId);
  return waiting ? <span className="withdrawal-wait small muted">{M.waiting}</span> : null;
}

/** 경고가 있는 사진의 짧은 표시. 까닭과 할 일은 같은 화면 위의 경고가 말한다. */
export function WithdrawalMark({
  projectId,
  run,
  photo,
}: {
  projectId: string;
  run: string;
  photo: number;
}) {
  const { shown } = useShown(place.photo(projectId, run, photo));
  return shown.sentences.length ? <Pill tone="warn">{M.mark}</Pill> : null;
}

/**
 * 접힌 두 번째 확인 대기 목록의 제목에 붙는 표시. 검사에 경고가 있을 때만 대기 사진을 읽어, 경고가 있는 사진만 센다.
 * 다 읽기 전에는 수를 적지 않고, 읽지 못하면 0장처럼 보이지 않도록 확인하지 못했다고 적는다.
 */
export function WithdrawalAmong({ projectId, run }: { projectId: string; run: InspectionRun }) {
  const api = useApi();
  const at = place.run(projectId, run.id);
  const { shown } = useShown(at);
  const warned = shown.sentences.length > 0;
  const waiting = useQuery({
    queryKey: [
      'withdrawnAmongPending',
      projectId,
      run.id,
      run.decisionVersion,
      run.secondCheckVersion,
      run.secondChecks,
    ],
    queryFn: async () => {
      const ids: number[] = [];
      for (let after: number | null | undefined = 0; after != null;) {
        const page = await api.listInspectionRows(projectId, run.id, {
          awaitingSecond: true,
          after,
          limit: ROW_PAGE,
        });
        ids.push(...page.items.map((row) => row.id));
        after = page.nextCursor;
      }
      return ids;
    },
    enabled: warned,
    // 같은 검사를 새로 읽는 동안에는 앞서 읽은 수를 그대로 둔다.
    placeholderData: (last, query) => (query?.queryKey[2] === run.id ? last : undefined),
    refetchInterval: WITHDRAWAL_READ_MS,
    gcTime: 0,
  });
  if (!warned) return null;
  if (waiting.isError) return <span className="small">{M.amongFailed}</span>;
  const marked = waiting.data?.filter((id) => shown.places.includes(`photo/${id}`)) ?? [];
  return marked.length ? <Pill tone="warn">{M.among(marked.length)}</Pill> : null;
}
