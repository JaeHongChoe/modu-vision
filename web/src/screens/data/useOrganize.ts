import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useState,
  useRef,
} from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import {
  organizeKeys,
  useApi,
  usePhotoBins,
  usePhotoFacets,
  usePhotoMatch,
  type Dataset,
  type PhotoMatch,
  type PhotoSelection,
  type Project,
} from '../../api';
import { labelSize, UNLABELED, unlabeledSize } from '../../domain/dataset';
import type { PhotoWork } from './PhotoWork';
import { BIN_FIRST_PAGE } from '../../domain/selection';
import {
  binsDataset,
  cleanFilter,
  dayIssue,
  EMPTY_FILTER,
  filterFromParams,
  filterKey,
  filterPhotoList,
  isActive,
  writeParams,
  type DayField,
  type OrganizeFilter,
} from '../../domain/organize';

/** 태그·촬영 정보 편집 창을 여는 대상 */
export interface InfoTarget {
  selection: PhotoSelection;
  /** 창 머리의 대상: 고른 사진, 조건에 맞는 사진 모두, 편집기의 지금 사진 */
  kind: 'selected' | 'matches' | 'one';
}

/** 편집기의 사진 띠와 분류 칸이 정리 상태를 읽고 편집 창을 여는 통로 (DataScreen이 준다) */
export interface OrganizeContextValue {
  projectId: string;
  active: boolean;
  matched: number;
  canEdit: boolean;
  clear: () => void;
  editInfo: (target: InfoTarget) => void;
  /** 조건이 있는 칸 방식: 칸에서 n장(또는 모두)까지 서버에서 받는다 */
  loadBin?: (bin: string, count: number | 'all') => void;
  /** 조건이 있는 칸 방식: 칸에서 맞는 사진 번호 모두 */
  binIds?: (bin: string) => Promise<string[]>;
  /** 칸의 사진을 받는 중 */
  loadingBins?: boolean;
  /** 일괄 작업 (제외·맡기기). 정리 기능이 없는 어댑터는 null */
  work?: PhotoWork | null;
  reviewCopy?: (id: string) => void;
  editorHeld: boolean;
  holdEditor: (pending: boolean) => void;
}

export const OrganizeContext = createContext<OrganizeContextValue | null>(null);
export const useOrganizeContext = () => useContext(OrganizeContext);

/** 변경을 저장하거나 되돌리기 전에 검색으로 편집기가 닫히지 않게 한다. */
export function useHoldEditor(pending: boolean) {
  const hold = useOrganizeContext()?.holdEditor;
  useLayoutEffect(() => {
    if (!hold || !pending) return;
    hold(true);
    return () => hold(false);
  }, [pending, hold]);
}

/** 이름표·사진이 바뀌면 조건 결과도 다시 읽는다. 검출·분할을 배경에서 받는 동안에는 바뀌지 않는다. */
function membership(ds: Dataset | undefined): string {
  if (!ds) return '';
  if (ds.kind === 'classification')
    return `${ds.labels.map((l) => `${l.id}:${labelSize(l)}`).join('|')}|${unlabeledSize(ds)}`;
  const reviewed = ds.kind === 'detection' ? (ds.readiness?.reviewed ?? 0) : 0;
  return `${ds.more?.total ?? ds.photos.length}|${reviewed}`;
}

/**
 * 자료 정리 상태: 조건은 주소에 두고(뒤로 가기·주소 공유), 이름 검색은 입력이 멈춘 뒤 찾는다.
 * 조건이 있으면 화면에 줄 데이터는 맞는 사진만 남긴 것이다.
 */
export function useOrganize(
  projectId: string,
  project: Project | undefined,
  dataset: Dataset | undefined,
) {
  const available = Boolean(useApi().organize);
  const [params, setParams] = useSearchParams();
  const filter = useMemo(() => filterFromParams(params, { keepDayInputs: true }), [params]);
  const [dayDraft, setDayDraft] = useState<Partial<Pick<OrganizeFilter, DayField>>>({});
  const days = { ...filter, ...dayDraft };
  const issue = dayIssue(days);
  const [typed, setTyped] = useState(filter.q);
  // 주소가 바뀌면(뒤로 가기, 조건 지우기) 입력 칸을 맞춘다.
  useEffect(() => setTyped(filter.q), [filter.q]);
  // 조건은 주소에 둔다. react-router의 함수형 갱신은 그 렌더 때의 주소를 받으므로, 연달아 바꿀 때
  // (이름 입력의 지연 반영, 조건 지우기 직후의 선택) 앞의 변경을 덮지 않도록 마지막에 쓴 주소를 들고 있는다.
  const latest = useRef({ seen: params, params });
  if (latest.current.seen !== params) latest.current = { seen: params, params };
  const write = (change: (now: OrganizeFilter) => OrganizeFilter) => {
    const prev = latest.current.params;
    const next = writeParams(prev, change(filterFromParams(prev, { keepDayInputs: true })));
    latest.current = { ...latest.current, params: next };
    setParams(next, { replace: true });
  };
  const setFilter = (next: OrganizeFilter) => {
    setTyped(next.q);
    setDayDraft({});
    write(() => next);
  };
  /** 지금 조건에 바꿀 것만 더한다. */
  const patchFilter = (patch: Partial<OrganizeFilter>) => write((now) => ({ ...now, ...patch }));
  // 네 칸을 모두 확인한 뒤 한 번에 주소에 반영한다. 그 전에는 이전 조회를 일괄 작업에 쓸 수 없다.
  const editDay = (field: DayField, value: string) => {
    const patch = { ...dayDraft, [field]: value };
    if (dayIssue({ ...filter, ...patch })) {
      setDayDraft(patch);
      return;
    }
    setDayDraft({});
    patchFilter(patch);
  };
  useEffect(() => {
    if (typed === filter.q) return;
    const t = setTimeout(() => patchFilter({ q: typed }), 250);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [typed]);

  // 검색어를 반영하기 전이나 새 검색의 응답을 기다릴 때도 직전 사진을 변경할 수 없게 한다.
  const typing = typed.trim() !== filter.q.trim();
  const active = available && (typing || Boolean(issue) || isActive(filter));
  const ready = active && !issue && !typing;
  const key = filterKey(filter);
  const board = dataset?.kind === 'classification';
  const organize = useApi().organize;
  // 검출·분할: 맞는 사진 번호를 받아 편집기의 사진 목록을 거른다.
  const match = usePhotoMatch(projectId, cleanFilter(filter), key, {
    enabled: ready && Boolean(dataset) && !board,
    withPhotos: false,
  });
  // 칸 방식: 칸별 수는 서버가 세고 사진은 칸마다 보일 만큼만 받는다. 조건이 바뀌면 다시 첫 쪽부터.
  const [depths, setDepths] = useState<{ key: string; bins: Record<string, number> }>({
    key,
    bins: {},
  });
  const depthOf = (bin: string) => (depths.key === key ? depths.bins[bin] : undefined);
  const binKeys = board && dataset ? [...dataset.labels.map((l) => l.id), UNLABELED] : [];
  const bins = usePhotoBins(
    projectId,
    cleanFilter(filter),
    key,
    Object.fromEntries(binKeys.map((b) => [b, depthOf(b) ?? BIN_FIRST_PAGE])),
    ready && board,
  );
  const facets = usePhotoFacets(projectId, available && Boolean(dataset));

  const qc = useQueryClient();
  const signature = membership(dataset);
  useEffect(() => {
    if (!signature) return;
    void qc.invalidateQueries({ queryKey: [...organizeKeys.all(projectId), 'match'] });
    void qc.invalidateQueries({ queryKey: organizeKeys.facets(projectId) });
  }, [qc, projectId, signature]);

  /** 칸 방식의 결과를 PhotoMatch 모양으로 (수만 쓴다: 번호 목록은 받지 않는다) */
  const counted = bins.counts.data;
  const boardMatch = useMemo(
    (): PhotoMatch | undefined =>
      counted
        ? {
            total: counted.total,
            matched: counted.matched,
            selectionRevision: counted.selectionRevision,
            ids: [],
            labelOf: {},
            photos: {},
          }
        : undefined,
    [counted],
  );
  const result = board ? boardMatch : match.data;
  const placeholder = board ? bins.counts.isPlaceholderData : match.isPlaceholderData;
  // 저장 중에 재조회한 목록에서 사진이 사라져도 편집 중인 목록은 유지한다.
  const [held, setHeld] = useState<{ match?: PhotoMatch } | null>(null);
  const heldMatch = held ? held.match : match.data;
  const holdEditor = useCallback(
    (pending: boolean) => setHeld(pending ? { match: heldMatch } : null),
    [heldMatch],
  );
  const failed = !held && ready && (board ? bins.failed : match.isError);
  /** 지금 조건의 결과 (조건을 바꾼 직후 직전 결과면 아직 없다고 본다) */
  const current: PhotoMatch | undefined = held
    ? held.match
    : ready && !placeholder && !failed
      ? result
      : undefined;
  const pages = bins.photos;
  const shown = useMemo((): Dataset | undefined => {
    if (!dataset || !active) return dataset;
    if (dataset.kind === 'classification')
      return counted ? binsDataset(dataset, counted, pages) : dataset;
    return heldMatch ? filterPhotoList(dataset, heldMatch) : dataset;
  }, [dataset, active, counted, pages, heldMatch]);

  const loadBin = (bin: string, count: number | 'all') => {
    let want = count === 'all' ? 0 : count;
    if (count === 'all' && shown?.kind === 'classification') {
      const label = shown.labels.find((l) => l.id === bin);
      want = bin === UNLABELED ? unlabeledSize(shown) : label ? labelSize(label) : 0;
    }
    setDepths((d) => ({
      key,
      bins: { ...(d.key === key ? d.bins : {}), [bin]: Math.max(want, BIN_FIRST_PAGE) },
    }));
  };

  const canEdit = Boolean(project && (project.access?.actions.includes('label') ?? true));
  return {
    available,
    editorHeld: Boolean(held),
    holdEditor,
    filter,
    days,
    dayIssue: issue,
    editDay,
    typed,
    setTyped,
    setFilter,
    patchFilter,
    clear: () => setFilter(EMPTY_FILTER),
    active,
    current,
    searching: typing || (ready && (board ? bins.fetching : match.isFetching)),
    failed,
    retry: () => (board ? bins.retry() : void match.refetch()),
    facets: facets.data,
    dataset: shown,
    canEdit,
    board,
    loadBin: board ? loadBin : undefined,
    binIds:
      board && organize
        ? (bin: string) => organize.binIds(projectId, cleanFilter(filter), bin)
        : undefined,
    loadingBins: ready && board && bins.fetching,
  };
}

export type Organize = ReturnType<typeof useOrganize>;
