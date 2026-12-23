import { useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import type { QueueItem } from '../../api/projectAccess';
import type { LabelCorrection } from '../../api/generated';
import { Button } from '../../components/Button';
import { markFrames, type MarkRect } from '../../domain/markOutline';
import { answering as A, removal as M } from '../../messages.secondlabel';
import { ExpertSlot } from './ExpertSlot';
import { READ_FIRST } from './useSeenAtFullSize';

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

/**
 * 지금 연 표시의 자리가 사진 칸 안에 온전히, 연 배율에서 거의 줄지 않고 보이는지(away: 옮기거나 줄여 벗어남).
 * 사진이 그려져 있어야 하고, 원본을 받는 중이면 다 받아야 한다(loading). 원본을 받지 못했다고 알린 사진은 화면에
 * 있는 사진으로 본다.
 */
function frameOnScreen(
  stage: Element | null | undefined,
  frame: MarkRect,
  opened: number,
): 'shown' | 'loading' | 'away' {
  const port = stage?.querySelector<HTMLElement>('.zs-viewport');
  const content = stage?.querySelector('.zs-content')?.getBoundingClientRect();
  const photo = stage?.querySelector<HTMLImageElement>('.zs-photo');
  if (!port || !content || !opened) return 'loading';
  const scale = Number(port.dataset.zoom ?? 0);
  const view = port.getBoundingClientRect();
  // 사진 칸이 낮아져 처음 배율로는 다 들어오지 않으면, 다 들어오는 배율까지 줄여 본 것도 본 것이다
  const fits = Math.min(view.width / frame.width, view.height / frame.height);
  if (scale < Math.min(opened, fits) * 0.9) return 'away';
  const left = Math.max(content.left, content.left + frame.x * scale);
  const top = Math.max(content.top, content.top + frame.y * scale);
  const right = Math.min(content.right, content.left + (frame.x + frame.width) * scale);
  const bottom = Math.min(content.bottom, content.top + (frame.y + frame.height) * scale);
  if (
    left < view.left - 1 ||
    top < view.top - 1 ||
    right > view.right + 1 ||
    bottom > view.bottom + 1
  )
    return 'away';
  const detail =
    stage?.querySelector('.zs-detail:not(.ready)') && !stage.querySelector('.zs-status.warn');
  return photo?.complete && photo.naturalWidth && !detail && !document.hidden ? 'shown' : 'loading';
}

/** 화면에 보이는지 살피는 간격 (ms) */
const WATCH = 100;

/** 연 뒤 이 횟수만큼(WATCH마다) 사진 칸이 낮아지는지 본다 */
const FITTING = 15;

/** 사진 보기가 자리를 열 때 그 자리로 채우는 비율 (domain/zoom.ts frameView) */
const FILLED = 0.65;

const widen = ({ x, y, width, height }: MarkRect, by: number): MarkRect => ({
  x: x - (width * (by - 1)) / 2,
  y: y - (height * (by - 1)) / 2,
  width: width * by,
  height: height * by,
});

/** 맡은 `불량 없음` 요청의 사진인지. 결정할 때까지 그 사진의 표시는 고칠 수 없다. */
export function useMarksHeld(photoId: string | undefined) {
  const state = useLocation().state as { assignment?: QueueItem; photoId?: string } | null;
  const item = state?.assignment;
  return (
    item?.kind === 'correction' &&
    item.correction?.proposal.kind === 'no_defect' &&
    photoId !== undefined &&
    state?.photoId === photoId
  );
}

/** 맡은 질문의 사진인지. 표시가 있으면 표시로 확대해 연다. */
function useAskedPhoto(photoId: string | undefined) {
  const state = useLocation().state as { assignment?: QueueItem; photoId?: string } | null;
  return state?.assignment?.kind === 'expert' && photoId !== undefined && state.photoId === photoId;
}

/**
 * 맡은 `불량 없음` 요청의 사진이 편집기에 열려 있으면, 확정할 때 지워질 표시를 하나씩 확대해 보인다.
 * 맡은 질문의 사진도 불량 표시가 있으면 표시로 확대해 연다. 그 표시는 고칠 수 있으므로 자리는 열 때의 것으로 둔다.
 */
export function useRemovedMarks(photoId: string | undefined, marks: MarkRect[] | null) {
  const on = useMarksHeld(photoId);
  const asked = useAskedPhoto(photoId);
  const opened = useRef<{ photoId: string; key: string } | null>(null);
  const current = marks ? JSON.stringify(marks) : '';
  if (asked && current && opened.current?.photoId !== photoId)
    opened.current = { photoId: photoId!, key: current };
  const known = opened.current;
  const key = !asked ? current : known && known.photoId === photoId ? known.key : '';
  const frames = useMemo(
    () => ((on || asked) && key ? markFrames(JSON.parse(key) as MarkRect[]) : []),
    [on, asked, key],
  );
  const framed = on || (asked && frames.length > 0);
  const [step, setStep] = useState(0);
  const at = Math.min(step, Math.max(0, frames.length - 1));

  // 여러 자리로 나뉜 표시는 하나씩 보인 것만 본 것으로 친다. 지나치기만 한 표시는 남은 것으로 센다.
  const [seen, setSeen] = useState<ReadonlySet<number>>(() => new Set());
  useEffect(() => setSeen(new Set()), [frames]);
  const steps = useRef<HTMLSpanElement>(null);
  // 옮기거나 줄여 표시가 화면을 벗어났으면 같은 표시를 다시 연다
  const [again, setAgain] = useState(0);
  const away = useRef(false);
  const several = on && frames.length > 1;
  const frame = frames[at];
  // 사진 칸은 연 직후 위의 막대에 밀려 낮아질 수 있다. 처음 배율로는 둘레가 잘리므로 다시 연다.
  const [wider, setWider] = useState(1);
  const refits = useRef(0);
  const fitted = framed ? frame : undefined;
  useEffect(() => {
    if (!fitted) return;
    let opened = 0;
    let left = FITTING;
    const timer = setInterval(() => {
      const port = steps.current?.closest('.zs')?.querySelector<HTMLElement>('.zs-viewport');
      opened ||= Number(port?.dataset.zoom ?? 0);
      if (!port || !opened) return;
      const fits = Math.min(port.clientWidth / fitted.width, port.clientHeight / fitted.height);
      const cut = opened > fits && refits.current < 3;
      if (cut) {
        // 낮아진 칸을 재고 다시 열면 대개 맞는다. 열 때마다 낮아지면 그 비율만큼 넓게 연다.
        if (refits.current++) setWider((w) => (w * opened) / (fits * FILLED));
        setAgain((n) => n + 1);
      }
      if (cut || --left === 0) clearInterval(timer);
    }, WATCH);
    return () => clearInterval(timer);
  }, [fitted, again]);
  const watched = several && !seen.has(at) ? frame : undefined;
  useEffect(() => {
    away.current = false;
    if (!watched) return;
    let since: number | null = null;
    let opened = 0;
    const timer = setInterval(() => {
      const stage = steps.current?.closest('.zs');
      opened ||= Number(stage?.querySelector<HTMLElement>('.zs-viewport')?.dataset.zoom ?? 0);
      const now = frameOnScreen(stage, watched, opened);
      away.current = now === 'away';
      if (now !== 'shown') {
        since = null;
        return;
      }
      since ??= performance.now();
      if (performance.now() - since >= READ_FIRST) setSeen((done) => new Set(done).add(at));
    }, WATCH);
    return () => clearInterval(timer);
  }, [watched, at, again]);

  const reportMarks = useContext(ExpertSlot)?.reportMarks;
  const left = frames.map((_, i) => i).filter((i) => !seen.has(i));
  const next = left.find((i) => i >= at) ?? left[0];
  const unseen = key === '' ? null : several ? left.length : 0;
  useLayoutEffect(() => {
    if (!on || !reportMarks) return;
    reportMarks({
      total: frames.length,
      unseen,
      openNext: () => {
        if (next === undefined) return;
        if (next !== at) setStep(next);
        else if (away.current) setAgain((n) => n + 1);
      },
    });
    return () => reportMarks(null);
  }, [on, reportMarks, frames.length, unseen, next, at]);
  return {
    /** 확정할 때 지워질 표시를 보이는 중. 표시를 고칠 수 없다 */
    on,
    /** 표시로 확대해 연 사진. 지난번에 보던 자리로 열지 않는다 */
    framed,
    /** 마스크의 윤곽이 있어야 자리를 정할 수 있다 */
    traced: on || asked,
    /** 사진 보기(ZoomStage)는 처음 열 때만 자리를 잡으므로, 자리가 정해지거나 바뀌면 새로 연다 */
    stageKey: framed ? `removed-${photoId}-${frames.length ? `${at}-${again}` : 'none'}` : 'editor',
    frame: frame && widen(frame, wider),
    steps:
      frames.length > 1 ? (
        <span className="removal-steps" ref={steps}>
          <span role="status">{(on ? M : A).position(at + 1, frames.length)}</span>
          <Button size="sm" disabled={at === 0} onClick={() => setStep(at - 1)}>
            {M.previous}
          </Button>
          <Button size="sm" disabled={at === frames.length - 1} onClick={() => setStep(at + 1)}>
            {M.next}
          </Button>
        </span>
      ) : framed ? (
        <span ref={steps} hidden />
      ) : null,
  };
}
