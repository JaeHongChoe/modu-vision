import { useEffect, useMemo, useRef, useSyncExternalStore } from 'react';
import { focusManager, useQueryClient } from '@tanstack/react-query';
import { useQuery } from '../../api/cacheWrite';
import { keys, useApi, type InspectionRun } from '../../api';
import { SERVER_PAGE } from '../../api/serverPage';
import { withdrawalBook } from '../../api/withdrawalWarnings';
import { Pill } from '../../components/Tag';
import { place, shownAt, type WarningField } from '../../domain/withdrawal';
import { formatShortId, formatTimeOfDay } from '../../domain/format';
import { inspection, withdrawal as M } from '../../messages';

/**
 * 합격 취소의 경고 가운데 한 검사나 라인 사진에 딸린 것. 서버의 문장과 할 일은 프로젝트의 틀이 말하고
 * (ProjectWarnings.tsx) 여기서는 그 문장을 되풀이하지 않는다. 경고 때문에 정해진 간격으로 읽는 것도 틀의 조회 하나뿐이다.
 */
function useShown(scope: string) {
  const book = withdrawalBook(useApi());
  const kept = useSyncExternalStore(book.subscribe, book.snapshot, book.snapshot);
  return useMemo(() => shownAt(kept, scope), [kept, scope]);
}

/** 이 검사에 취소가 끝나지 않은 사진이 있다는 한 줄. 다음 사진으로 넘어간 뒤에도 방금 취소한 사진의 번호가 남는다. */
export function WithdrawalOfRun({ projectId, run }: { projectId: string; run: string }) {
  const qc = useQueryClient();
  const at = place.run(projectId, run);
  const { sentences, acts, places, onlyActs } = useShown(at);
  const state = [at, ...sentences, ...places].join('\n');
  const before = useRef(state);
  // 경고가 생기거나 없어지면 검사와 사진 목록을 다시 읽는다.
  useEffect(() => {
    if (before.current === state) return;
    before.current = state;
    void qc.invalidateQueries({ queryKey: keys.inspection(projectId, run) });
    void qc.invalidateQueries({ queryKey: ['inspectionRows', projectId, run] });
  }, [state, projectId, run, qc]);
  if (!sentences.length) return null;
  const photos = acts
    .flatMap((path) => /^photo\/(\d+)$/.exec(path)?.[1] ?? [])
    .map((id) => inspection.rowNo(Number(id)));
  return (
    <p className="small warn-text" data-withdrawal-here="">
      {onlyActs ? justNow('사진', photos, onlyActs) : M.ofRun(photos)}
    </p>
  );
}

const justNow = (what: '사진' | '라인 사진', photos: string[], fields: WarningField[]) =>
  M.justNow(what, photos, fields.includes('passCopyWarning'), fields.includes('correctionWarning'));

/** 방금 취소한 라인 사진의 번호. 라인 사진의 경고는 쓰기의 답에만 있다. */
export function WithdrawalOfLine({ projectId }: { projectId: string }) {
  const { places, onlyActs } = useShown(place.lines(projectId));
  if (!places.length) return null;
  return (
    <p className="small warn-text" data-withdrawal-here="">
      {justNow('라인 사진', places.map(formatShortId), onlyActs ?? [])}
    </p>
  );
}

/** 검사 목록에서는 검사 전체, 사진 목록에서는 그 사진의 표시 */
export function WithdrawalMark({
  projectId,
  run,
  photo,
}: {
  projectId: string;
  run: string;
  photo?: number;
}) {
  const { sentences } = useShown(
    photo === undefined ? place.run(projectId, run) : place.photo(projectId, run, photo),
  );
  return sentences.length ? <Pill tone="warn">{M.mark}</Pill> : null;
}

/**
 * 접힌 두 번째 확인 대기 목록의 제목에 붙는 표시. 대기 목록은 읽지 않는다. 서버에는 번호 몇 개만 물을 길이 없지만 사진
 * 목록의 답에는 경고와 두 번째 확인이 함께 있다. 그래서 답 하나에 다 들어오는 검사만 읽어 센 수를 센 시각과 함께 적고,
 * 그보다 큰 검사는 읽지 않고 검사에 그런 사진이 있다고만 한다. 다 세지 않은 수는 적지 않는다. 버전이 바뀔 때, 목록을 펼칠
 * 때(`open`), 탭이 다시 보일 때, 보이는 동안 5분마다 다시 센다.
 */
export const AMONG_COUNT_MS = 300_000;
export function WithdrawalAmong({
  projectId,
  run,
  open,
}: {
  projectId: string;
  run: InspectionRun;
  open: boolean;
}) {
  const api = useApi();
  const { sentences } = useShown(place.run(projectId, run.id));
  const warned = sentences.length > 0;
  const small = run.total <= SERVER_PAGE;
  const rows = useQuery({
    queryKey: [
      'withdrawnAmongPending',
      projectId,
      run.id,
      run.total,
      run.decisionVersion,
      run.secondCheckVersion,
      run.secondChecks,
    ],
    queryFn: async () => {
      // 서버가 세는 때보다 늦은 시각을 적지 않는다.
      const at = new Date().toISOString();
      const page = await api.listInspectionRows(projectId, run.id, { limit: SERVER_PAGE });
      const pending = page.items.filter((row) => row.secondCheck === 'pending');
      const marked = pending.filter((row) => row.passCopyWarning || row.correctionWarning);
      return {
        at,
        pending: pending.length,
        marked: marked.length,
        whole: page.nextCursor == null,
      };
    },
    enabled: warned && small,
    staleTime: AMONG_COUNT_MS,
    refetchInterval: AMONG_COUNT_MS,
  });
  const { refetch } = rows;
  const counts = warned && small;
  useEffect(() => {
    if (counts && open) void refetch();
  }, [counts, open, refetch]);
  useEffect(
    () => (counts ? focusManager.subscribe((visible) => void (visible && refetch())) : undefined),
    [counts, refetch],
  );
  if (!warned) return null;
  if (small && rows.isError) return <span className="small">{M.amongFailed}</span>;
  if (small && !rows.data) return <Pill tone="warn">{M.amongCounting}</Pill>;
  // 검사의 대기 수와 맞지 않으면 그사이에 바뀐 답이다.
  const time = formatTimeOfDay(rows.data?.at);
  if (!rows.data?.whole || rows.data.pending !== run.secondChecks?.pending || !time)
    return <Pill tone="warn">{M.amongRun}</Pill>;
  if (!rows.data.marked) return null;
  return (
    <>
      <Pill tone="warn">{M.among(rows.data.marked)}</Pill>{' '}
      <span className="small muted">{M.amongAt(time)}</span>
    </>
  );
}
