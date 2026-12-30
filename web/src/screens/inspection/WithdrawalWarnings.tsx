import { useEffect, useLayoutEffect, useMemo, useRef, useSyncExternalStore } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { keys, ROW_PAGE, useApi } from '../../api';
import { withdrawalBook } from '../../api/withdrawalWarnings';
import { Pill } from '../../components/Tag';
import { place, shownAt } from '../../domain/withdrawal';
import { formatShortId } from '../../domain/format';
import { inspection, withdrawal as M } from '../../messages';
import { fitNow } from '../data/useFitHeight';
import { ReadFailure } from '../StorageReadNotice';
import './withdrawal.css';

/** 경고가 있는 동안 다시 읽는 간격. 사본의 이동과 수신 확인은 서버가 알려 주지 않는다. */
const AGAIN_MS = 15_000;

function useShown(scope: string) {
  const book = withdrawalBook(useApi());
  const kept = useSyncExternalStore(book.subscribe, book.snapshot, book.snapshot);
  return { book, shown: useMemo(() => shownAt(kept, scope), [kept, scope]) };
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
 * 언제 나타나고 없어지는지는 domain/withdrawal.ts가 정한다. 여기서는 경고가 있는 동안 그 범위를 다시 읽고,
 * 경고가 생기거나 없어지면 범위 전체를 다시 읽는다.
 */
export function WithdrawalWarnings(scope: Scope) {
  const { projectId, run, line } = scope;
  const api = useApi();
  const qc = useQueryClient();
  const at = placeOf(scope);
  const { book, shown } = useShown(at);
  const { sentences, acts, places } = shown;
  const whole = at === projectId;

  // 쓰기가 남긴 경고는 프로젝트 전체를 읽은 답만 거둔다. 운영 현황은 스스로 읽는다.
  const project = useQuery({
    queryKey: ['operations-status', projectId],
    queryFn: () => api.operationsStatus(projectId),
    enabled: !whole && acts.length > 0,
    refetchInterval: AGAIN_MS,
  });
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
    refetchInterval: AGAIN_MS,
    gcTime: 0,
  });

  const state = [at, ...sentences, ...places].join('\n');
  const before = useRef(state);
  useLayoutEffect(fitNow, [state]);
  useEffect(() => {
    if (before.current === state) return;
    before.current = state;
    if (run === undefined) return;
    void qc.invalidateQueries({ queryKey: keys.inspection(projectId, run) });
    void qc.invalidateQueries({ queryKey: ['inspectionRows', projectId, run] });
  }, [state, projectId, run, qc]);

  const unknown = whole && book.unknown(projectId);
  if (!sentences.length && !unknown) return null;
  // 방금 취소한 곳을 적는다. 다음 사진으로 넘어간 뒤에도 어느 부품의 경고인지 알 수 있어야 한다.
  const names = acts.flatMap((path) => {
    const id = path.split('/').at(-1)!;
    if (run !== undefined) return path.startsWith('photo/') ? inspection.rowNo(Number(id)) : [];
    return line !== undefined && id !== line ? formatShortId(id) : [];
  });
  const failed = [project, marked].find((query) => query.isError);
  return (
    <div className="stack-sm" data-withdrawal="">
      <div className="warn" role="alert">
        <b>{[M.mark, names.join(', ')].filter(Boolean).join(' · ')}</b>
        {sentences.map((text) => (
          <p key={text}>{text}</p>
        ))}
        {unknown && <p>{M.unknown}</p>}
      </div>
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
