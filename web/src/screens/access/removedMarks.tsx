import { useMemo, useState } from 'react';
import { useLocation } from 'react-router-dom';
import type { QueueItem } from '../../api/projectAccess';
import type { LabelCorrection } from '../../api/generated';
import { Button } from '../../components/Button';
import { markFrames, type MarkRect } from '../../domain/markOutline';
import { removal as M } from '../../messages.secondlabel';

/**
 * `불량 없음` 요청을 확정하면 지워지는 표시 수. 요청할 때 세어 둔 수가 없으면(이전 기록) 박스는 종류별 개수를 더하고,
 * 마스크의 종류별 수는 픽셀이라 null(표시는 있으나 수를 모름)이다.
 */
export function removedMarks({
  original,
  proposal,
}: Pick<LabelCorrection, 'original' | 'proposal'>) {
  if (proposal.kind !== 'no_defect') return 0;
  if (original.marks != null) return original.marks;
  return Object.values(original.classes ?? {}).some((n) => n > 0) ? null : 0;
}

/** 맡은 `불량 없음` 요청의 사진이 편집기에 열려 있으면, 확정할 때 지워질 표시를 하나씩 확대해 보인다. */
export function useRemovedMarks(photoId: string | undefined, marks: MarkRect[] | null) {
  const state = useLocation().state as { assignment?: QueueItem; photoId?: string } | null;
  const item = state?.assignment;
  const on =
    item?.kind === 'correction' &&
    item.correction?.proposal.kind === 'no_defect' &&
    photoId !== undefined &&
    state?.photoId === photoId;
  const key = marks ? JSON.stringify(marks) : '';
  const frames = useMemo(
    () => (on && key ? markFrames(JSON.parse(key) as MarkRect[]) : []),
    [on, key],
  );
  const [step, setStep] = useState(0);
  const at = Math.min(step, Math.max(0, frames.length - 1));
  return {
    on,
    /** 사진 보기(ZoomStage)는 처음 열 때만 자리를 잡으므로, 자리가 정해지거나 바뀌면 새로 연다 */
    stageKey: on ? `removed-${photoId}-${frames.length ? at : 'none'}` : 'editor',
    frame: frames[at],
    steps:
      frames.length > 1 ? (
        <span className="removal-steps">
          <span role="status">{M.position(at + 1, frames.length)}</span>
          <Button size="sm" disabled={at === 0} onClick={() => setStep(at - 1)}>
            {M.previous}
          </Button>
          <Button size="sm" disabled={at === frames.length - 1} onClick={() => setStep(at + 1)}>
            {M.next}
          </Button>
        </span>
      ) : null,
  };
}
