import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react';
import type { StageHandle } from '../../components/ZoomStage';
import { neededScale } from '../../domain/neededScale';
import { passReasons, type PassReason } from '../../domain/passReasons';
import type { PassButton } from '../../domain/reviewOpinion';
import { seenRecord, type SeenRecord } from '../../domain/seenRecord';
import type { OriginalNotSeen } from '../../domain/stageView';
import { passNotice } from '../../messages.seen';
import { usePendingPass } from './useConfirmGate';

/** 합격을 기다리는 동안 보기가 움직였는지, 사유가 달라졌는지 살피는 간격 */
const CHECK_MS = 150;

/** 사진 보기가 있는 화면이 넘기는 것. 사진 보기가 없는 화면은 null을 넘긴다. */
export interface SeenSource {
  stage: RefObject<StageHandle | null>;
  /** 사진 보기를 담은 칸 (확정 보호가 재는 칸과 같다) */
  viewport: RefObject<HTMLElement | null>;
  /** 가장 작은 불량의 크기 (원본 픽셀). 모르면 null */
  smallest: number | null;
  /** 사진 위에 박스·영역이나 모델이 본 곳이 겹쳐 있다 */
  overlay: boolean;
}

/** 보는 자리. frame이 같을 때만 at의 차이가 사람이 움직인 것이다. */
export interface Place {
  /** 칸의 크기, 크기가 달라진 횟수, 원본 크기를 아는가 */
  frame: string;
  at: string;
}
const moved = (from: Place | null, to: Place | null) =>
  from !== null && to !== null && from.frame === to.frame && from.at !== to.at;

function placeOn(viewport: HTMLElement | null, original: boolean, resizes: number): Place | null {
  const frame = viewport?.querySelector('.zs-viewport');
  const photo = frame?.querySelector<HTMLElement>('.zs-content');
  if (!frame || !photo) return null;
  const { width, height } = frame.getBoundingClientRect();
  // 창 크기가 바뀌거나 원본 크기가 늦게 오면 사진이 다시 놓인다. 이것은 사람이 움직인 것이 아니다. 도구 막대의 줄 수가
  // 잠깐 바뀌면 칸은 처음 크기로 돌아와도 사진은 다른 자리에 놓이므로, 크기가 달라진 횟수도 견준다.
  // 밝기·대비와 표시는 자리가 아니다: 놓인 자리와 크기만 견준다.
  const { transform, left, top, width: size } = photo.style;
  return {
    frame: `${width}x${height}:${resizes}:${original}`,
    at: [transform, left, top, size].join(),
  };
}

/** 합격을 기다리는 동안 지켜보는 자리 */
export interface Watch {
  /** 견줄 자리. 칸이 달라져 새 자리를 아직 정하지 못했으면 null */
  start: Place | null;
  /** 달라진 칸에서 마지막으로 살핀 자리. moved: 그 칸에서 자리가 이미 한 번 달라졌다 */
  next?: Place & { moved?: boolean };
}

/**
 * 살핀 자리 하나를 더한다. 사람이 사진을 움직였으면 null이다. 칸이 달라지면 사진은 조금 뒤에 다시 놓이므로,
 * 이어서 두 번 같은 자리일 때 그 자리를 새로 견줄 자리로 삼는다. 다시 놓이는 일은 칸마다 한 번이다: 같은 칸에서
 * 자리가 두 번 달라졌으면 사람이 움직인 것이다.
 */
export function follow({ start, next }: Watch, now: Place | null): Watch | null {
  if (!now) return { start, next };
  if (start?.frame === now.frame) return moved(start, now) ? null : { start };
  if (next?.frame !== now.frame) return { start: null, next: now };
  if (next.at === now.at) return { start: now };
  return next.moved ? null : { start: null, next: { ...now, moved: true } };
}

const sizeOf = (frame: Element) => {
  const { width, height } = frame.getBoundingClientRect();
  return `${width}x${height}`;
};

/** 사진 칸의 크기가 달라진 횟수와 마지막으로 달라진 때. 사진 보기는 그 조금 뒤에 사진을 다시 놓는다. */
function useResizes(viewport: RefObject<HTMLElement | null> | null) {
  const seen = useRef({ frame: null as Element | null, size: '', count: 0, at: 0 }).current;
  const watch = useRef<ResizeObserver | null>(null);
  // 사진마다 칸이 새로 생길 수 있어 그릴 때마다 같은 칸인지 본다.
  useEffect(() => {
    const frame = viewport?.current?.querySelector('.zs-viewport') ?? null;
    if (frame === seen.frame) return;
    watch.current?.disconnect();
    seen.frame = frame;
    if (!frame) return;
    watch.current = new ResizeObserver(() => {
      const size = sizeOf(frame);
      if (size === seen.size) return;
      Object.assign(seen, { size, count: seen.count + 1, at: performance.now() });
    });
    watch.current.observe(frame);
  });
  useEffect(
    () => () => {
      watch.current?.disconnect();
      seen.frame = null;
    },
    [seen],
  );
  return seen;
}

interface Asked {
  reasons: PassReason[];
  original: OriginalNotSeen;
  /** 안내에 새 사유가 더해진 횟수: 그때마다 읽을 시간을 다시 준다 */
  round: number;
}

/**
 * 합격을 누른 순간 사진 보기의 값을 읽어, 한 번 더 물을지 정한다 (사유는 domain/passReasons.ts).
 * 물은 상태는 화면이 이미 가진 하나(armed)를 쓰고, 이 훅은 그 상태를 끝내는 일과 안내 문장을 맡는다:
 * 사진을 움직이거나 판정을 되돌리면(ended) 끝나고, 원본이 도착해 물을 사유가 모두 없어져도 끝난다.
 */
export function useSeenPass(
  source: SeenSource | null,
  armed: boolean,
  disarm: () => void,
  ended = false,
) {
  const [asked, setAsked] = useState<Asked | null>(null);
  /** 화면에 낸 안내. 다시 그리기 전의 누름도 이것과 견준다. */
  const shown = useRef<Asked | null>(null);
  const tell = useCallback((next: Asked) => {
    shown.current = next;
    setAsked(next);
  }, []);
  const first = useRef<{ judgement: boolean; watch: Watch; at: number } | null>(null);
  const latest = useRef({ source, disarm });
  latest.current = { source, disarm };
  const resizes = useResizes(source?.viewport ?? null);

  const look = useCallback(() => {
    const now = latest.current.source;
    return now
      ? (now.stage.current?.values(neededScale(now.smallest) ?? undefined) ?? null)
      : undefined;
  }, []);

  const place = useCallback(
    (view: ReturnType<typeof look>) =>
      placeOn(
        latest.current.source?.viewport.current ?? null,
        view?.scaleBrowserPixels != null,
        resizes.count,
      ),
    [resizes],
  );

  /** 지금 화면에 있는 것을 확정 기록에 남길 모양으로. 사진 보기가 없으면 undefined */
  const record = useCallback(
    (pass: boolean): SeenRecord | undefined => {
      const from = latest.current.source;
      const view = look();
      if (!from || !view) return undefined;
      const told = armed ? shown.current : null;
      return seenRecord({
        view,
        pixels: from.smallest,
        overlay: from.overlay,
        pass,
        reasons: told?.reasons ?? [],
        betweenPressesMs:
          told && first.current ? Math.round(performance.now() - first.current.at) : null,
      });
    },
    [armed, look],
  );

  /** 확정을 눌렀다. pass는 이 누름이 합격을 기록하는가, judgement는 판정의 사유가 있는가. */
  const press = useCallback(
    (pass: boolean, judgement: boolean): { ask: boolean; seen?: SeenRecord } => {
      if (!pass) return { ask: false, seen: record(false) };
      const view = look();
      const reasons = passReasons({ view, judgement });
      const at = place(view);
      // 물은 뒤 아직 살피지 못한 사이에 움직였으면 처음 누른 것이고, 말하지 않은 사유가 생겼으면 그 말을 먼저 한다.
      const told =
        armed && !moved(first.current?.watch.start ?? null, at)
          ? reasons.every((reason) => shown.current?.reasons.includes(reason))
          : !reasons.length;
      if (told) return { ask: false, seen: record(true) };
      first.current = {
        judgement,
        // 칸이 막 달라졌으면 사진이 아직 옛 자리에 있을 수 있다: 견줄 자리는 뒤에 정한다.
        watch:
          at && performance.now() - resizes.at < CHECK_MS
            ? { start: null, next: at }
            : { start: at },
        at: performance.now(),
      };
      tell({
        reasons,
        original: view?.originalNotSeen ?? null,
        round: armed && shown.current ? shown.current.round + 1 : 0,
      });
      return { ask: true };
    },
    [armed, look, place, tell, record, resizes],
  );

  useLayoutEffect(() => {
    if (armed && ended) latest.current.disarm();
  }, [armed, ended]);

  useEffect(() => {
    if (!armed) return;
    const check = () => {
      const start = first.current;
      const old = shown.current;
      if (!start || !old) return;
      const view = look();
      const watch = follow(start.watch, place(view));
      const reasons = passReasons({ view, judgement: start.judgement });
      if (!watch || !reasons.length) return latest.current.disarm();
      start.watch = watch;
      const original = view?.originalNotSeen ?? null;
      if (old.reasons.join() === reasons.join() && old.original === original) return;
      const more = reasons.some((reason) => !old.reasons.includes(reason));
      tell({ reasons, original, round: old.round + (more ? 1 : 0) });
    };
    const timer = window.setInterval(check, CHECK_MS);
    return () => window.clearInterval(timer);
  }, [armed, look, place, tell]);

  const round = armed && asked ? asked.round : 0;
  // 기다리는 동안 새 사유가 더해지면 그 문장도 읽을 시간을 준다.
  const ready = usePendingPass(round > 0 ? round : null);
  /** 안내 하나. judgement는 판정의 사유 문장 (그 사유가 없으면 쓰지 않는다) */
  const notice = (judgement: string | null, button: PassButton) =>
    passNotice(
      asked?.reasons ?? [],
      asked?.original ?? null,
      asked?.reasons.includes('judgement') ? judgement : null,
      button,
    );
  return { press, record, notice, ready };
}
