import { useCallback, useMemo, useState, type ReactNode, type Ref, type RefObject } from 'react';
import { Link } from 'react-router-dom';
import { useSmallestDefect } from '../../api/smallestDefect';
import { Button } from '../../components/Button';
import type { StageHandle } from '../../components/ZoomStage';
import { neededScale, sightAt } from '../../domain/neededScale';
import type { Box, OriginalNotSeen, StageValues } from '../../domain/stageView';
import { sight as M } from '../../messages.seen';
import { SMALLEST_DEFECT } from '../access/SmallestDefectCard';
import '../../styles/seen.css';

/** 사진 보기(ZoomStage)에 그대로 펼쳐 넘기는 것 */
export interface StageSight {
  stageRef: Ref<StageHandle>;
  needed: { scale: number; area: Box | null } | null;
  onValues: (values: StageValues) => void;
  toolbarEnd: ReactNode;
}

const toStage = (from: HTMLElement) =>
  from
    .closest('.review')
    ?.querySelector<HTMLElement>('.zs-viewport')
    ?.focus({ preventScroll: true });

/**
 * 이 사진에서 가장 작은 불량이 보이는 크기인지 사진의 도구 막대에서 한 줄로 말한다. 지금의 맞춤 배율로 셈하므로 창의 크기를
 * 바꾸면 말도 바뀌고, 막대 안이라 나오고 사라져도 사진이 움직이지 않는다. G는 필요한 배율로, 모델이 표시한 자리가 있으면
 * 그 자리로 간다.
 */
export function useReviewSight({
  projectId,
  stage,
  area = null,
  retry,
}: {
  projectId: string;
  stage: RefObject<StageHandle>;
  /** 모델이 표시한 첫 자리 (원본 픽셀) */
  area?: Box | null;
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

  const scale = needed ?? 1;
  const go = useCallback(
    (from: HTMLElement) => {
      stage.current?.goTo(scale, area);
      toStage(from);
    },
    [stage, scale, area],
  );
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
        {kind && fitted !== null && (
          <span className="sight-note small">
            <span role="status" title={text}>
              {M.short(kind, fitted)}
            </span>
            {kind === 'reduced' && data?.canEdit && (
              <Link title={M.whereTitle} to={`/p/${projectId}/settings#${SMALLEST_DEFECT}`}>
                {M.where}
              </Link>
            )}
            <Button
              size="sm"
              variant="ghost"
              className="sight-mark"
              title={text}
              aria-keyshortcuts="G"
              onClick={(e) => go(e.currentTarget)}
            >
              {M.enlarge(scale)} <kbd aria-hidden="true">G</kbd>
            </Button>
          </span>
        )}
      </>
    ),
  };
  return {
    /** 가장 작은 불량의 크기 (원본 픽셀). 모르면 null */
    smallest: known ? pixels : null,
    stageProps,
  };
}
