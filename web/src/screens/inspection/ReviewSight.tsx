import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
  type Ref,
  type RefObject,
} from 'react';
import { Link } from 'react-router-dom';
import { useSmallestDefect } from '../../api/smallestDefect';
import { Button } from '../../components/Button';
import type { StageHandle } from '../../components/ZoomStage';
import { neededScale, sightAt, worse, type Sight } from '../../domain/neededScale';
import type { Box, OriginalNotSeen, StageValues } from '../../domain/stageView';
import { sight as M } from '../../messages.seen';
import { SMALLEST_DEFECT } from '../access/SmallestDefectCard';
import { useMedia } from '../../useNarrow';
import '../../styles/seen.css';

/** 사진 보기(ZoomStage)에 그대로 펼쳐 넘기는 것 */
export interface StageSight {
  stageRef: Ref<StageHandle>;
  needed: { scale: number; area: Box | null } | null;
  onValues: (values: StageValues) => void;
  toolbarEnd: ReactNode;
}

/**
 * 두 사람 확인과 라인 확인은 사진마다 화면을 새로 연다. 이 시간 안에 이어 열면 같은 검토로 보고 안내를 되풀이하지 않는다.
 */
const SAME_REVIEW_MS = 30_000;
/** 검토마다 이미 한 말 가운데 가장 나쁜 것과, 화면을 닫은 시각 (열려 있으면 Infinity) */
const spoken = new Map<string, { said: Sight; until: number }>();

/**
 * 사진과 옆 칸을 나란히 둔 낮은 창(workscreen.css의 같은 조건)에서는 안내를 옆 칸의 글에 둔다: 사진 위에 한 줄을 두면
 * 사진 칸이 그만큼 낮아지고, 이견 정리의 안내와 단추가 함께 들어오지 않는다.
 */
const LOW = '(min-width: 600px) and (max-height: 560px)';

const toStage = (from: HTMLElement) =>
  from
    .closest('.review')
    ?.querySelector<HTMLElement>('.zs-viewport')
    ?.focus({ preventScroll: true });

/**
 * 이 검토에서 가장 작은 불량이 보이는 크기인지 말한다: 열 때 한 번 안내(note)하고, 해당하는 사진마다 도구 막대에
 * 표시를 남긴다. G는 필요한 배율로, 모델이 표시한 자리가 있으면 그 자리로 간다.
 */
export function useReviewSight({
  projectId,
  photo,
  stage,
  area = null,
  continues,
  retry,
}: {
  projectId: string;
  photo: string | number | null;
  stage: RefObject<StageHandle>;
  /** 모델이 표시한 첫 자리 (원본 픽셀) */
  area?: Box | null;
  /** 사진마다 새로 열리는 화면: 이어지는 검토의 이름 */
  continues?: string;
  /** 원본 크기를 받지 못했을 때 다시 묻는 함수 (묻는 중이면 주지 않는다) */
  retry?: (() => void) | null;
}) {
  const { data, isPending, isError } = useSmallestDefect(projectId);
  // 아직 재는 중이고 아는 크기가 없으면 모른다고 말하지 않고 기다린다.
  const known = isError || (!isPending && (data.complete || data.pixels !== null));
  const pixels = data?.pixels ?? null;
  const needed = known ? neededScale(pixels) : null;
  const [values, setValues] = useState<{ fitted: number | null; original: OriginalNotSeen }>({
    fitted: null,
    original: null,
  });
  const onValues = useCallback(
    (v: StageValues) =>
      setValues((old) =>
        old.fitted === v.fittedScaleBrowserPixels && old.original === v.originalNotSeen
          ? old
          : { fitted: v.fittedScaleBrowserPixels, original: v.originalNotSeen },
      ),
    [],
  );
  const { fitted, original } = values;
  const kind = known ? sightAt(pixels, fitted) : null;

  // 안내는 검토를 열 때 한 번, 그 사진에서만 보인다. 뒤의 사진이 더 나쁠 때만 다시 말한다.
  const [note, setNote] = useState<{ photo: string | number; kind: Sight } | null>(null);
  const said = useRef<Sight | null>(null);
  useEffect(() => {
    if (!continues) return;
    const before = spoken.get(continues);
    if (before && Date.now() < before.until) said.current = before.said;
    return () => {
      if (said.current)
        spoken.set(continues, { said: said.current, until: Date.now() + SAME_REVIEW_MS });
    };
  }, [continues]);
  useEffect(() => setNote((old) => (old?.photo === photo ? old : null)), [photo]);
  useEffect(() => {
    if (photo === null || kind === null || !worse(kind, said.current)) return;
    said.current = kind;
    setNote({ photo, kind });
  }, [photo, kind]);

  const scale = needed ?? 1;
  const go = useCallback(
    (from: HTMLElement) => {
      stage.current?.goTo(scale, area);
      toStage(from);
    },
    [stage, scale, area],
  );
  const low = useMedia(LOW);
  const open = note !== null && note.photo === photo && fitted !== null;
  const text = kind && fitted !== null ? M.sentence(kind, fitted) : '';
  const stageProps: StageSight = {
    stageRef: stage,
    needed: useMemo(() => (known ? { scale, area } : null), [known, scale, area]),
    onValues,
    toolbarEnd: (
      <>
        {original === 'size-unknown' && retry && (
          <Button size="sm" title={M.retryTitle} onClick={retry}>
            {M.retry}
          </Button>
        )}
        {kind && (
          <Button
            size="sm"
            variant="ghost"
            className="sight-mark"
            title={text}
            aria-label={`${text} ${M.enlarge(scale)}`}
            aria-keyshortcuts="G"
            onClick={(e) => go(e.currentTarget)}
          >
            {M.mark[kind]} <kbd aria-hidden="true">G</kbd>
          </Button>
        )}
      </>
    ),
  };
  const line = open && (
    <div className="sight-note small" role="status">
      <p>
        {M.sentence(kind ?? note.kind, fitted)}
        {(kind ?? note.kind) === 'reduced' && data?.canEdit && (
          <>
            {' '}
            {M.whereBefore}
            <Link to={`/p/${projectId}/settings#${SMALLEST_DEFECT}`}>{M.whereLink}</Link>
            {M.whereAfter}
          </>
        )}
      </p>
      <Button size="sm" aria-keyshortcuts="G" onClick={(e) => go(e.currentTarget)}>
        {M.enlarge(scale)} <kbd aria-hidden="true">G</kbd>
      </Button>
      <Button
        size="sm"
        variant="ghost"
        onClick={(e) => {
          toStage(e.currentTarget);
          setNote(null);
        }}
      >
        {M.close}
      </Button>
    </div>
  );
  return {
    /** 가장 작은 불량의 크기 (원본 픽셀). 모르면 null */
    smallest: known ? pixels : null,
    stageProps,
    /** 여는 안내: 사진 위의 줄 */
    note: !low && line,
    /** 낮은 창의 여는 안내: 옆 칸에서 판정과 그 이유 아래에 둔다 */
    sideNote: low && line,
  };
}
