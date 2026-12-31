import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { StageHandle } from './ZoomStage';
import type { StageValues } from '../domain/stageView';
import { neededScale } from '../domain/neededScale';
import { REREAD_LIMIT_MS } from '../domain/within';
import { useSmallestDefect } from '../api/smallestDefect';
import { viewer } from '../messages.viewer';
import { labelEdit as M } from '../messages.labeledit';
import { MIN_DWELL_MS } from '../screens/inspection/confirmGate';
import { Button } from './Button';
import { personAct, type PersonAct } from './personAct';

/**
 * 줄여 본 사진의 물음이 화면에 나온 뒤 이만큼 지나야 답으로 받는다. 물음이 나온 것을 알아보고 읽기 시작하는 시간이며,
 * 두 번 클릭(보통 0.5초)보다 길다. 그보다 이른 누름은 물음을 그대로 두고 아무것도 하지 않는다.
 */
export const QUESTION_READ_MS = 1000;

/**
 * 본 것으로 세지 않은 사진을 지금 어떻게 보고 있는가. 물음의 말은 이것과 맞아야 한다.
 * - reduced: 필요한 배율보다 작게 보인다
 * - partial: 필요한 배율 이상으로 확대해 일부만 보인다
 * - waiting: 전체가 필요한 배율 이상으로 보이지만, 화면이 아직 다 표시하지 못해 본 것으로 세지 않았다
 * - lost: 전체가 필요한 배율 이상으로 보이지만, 원본을 받지 못했다
 * - coarse: 전체가 필요한 배율 이상으로 보이지만, 그려진 것보다 선명한 그림이 없다
 * - unsized: 원본 크기를 몰라 배율도 모른다
 */
export type UnseenView = 'reduced' | 'partial' | 'waiting' | 'lost' | 'coarse' | 'unsized';
/**
 * 화면에 띄운 물음. `waiting`이 한도(REREAD_LIMIT_MS)를 넘기면 바뀐다.
 * - late: 청한 원본의 답이 아직 없다
 * - uncounted: 기다리는 원본은 없는데 본 것으로 세지 못했다
 */
export type Asked = UnseenView | 'late' | 'uncounted';
type Shown = Pick<StageValues, 'scaleBrowserPixels' | 'enlarged' | 'originalNotSeen'> & {
  /** 이 배율에 필요한 그림이 더 올 것이 없다 (StageHandle) */
  nothingSharper: boolean;
};
export function unseenView(now: Shown, needed: number): UnseenView {
  if (now.originalNotSeen === 'size-unknown') return 'unsized';
  if (now.scaleBrowserPixels !== null && now.scaleBrowserPixels < needed) return 'reduced';
  if (now.enlarged) return 'partial';
  if (stillShowing(now)) return 'waiting';
  return now.originalNotSeen === 'not-loaded' ? 'lost' : 'coarse';
}
/** 기다리면 본 것으로 세게 되는가. 원본을 받지 못했거나 더 올 그림이 없으면 아니다. */
const stillShowing = (now: Shown) =>
  !now.nothingSharper && (now.originalNotSeen === null || now.originalNotSeen === 'loading');

/**
 * 줄여 본 물음을 띄운 채 필요한 배율까지 확대했고, 그 배율의 사진을 아직 다 표시하지 못했는가. 이때는 물음을 지우지
 * 않고 말만 바꾼다. 물음이 사라지는 것은 본 것으로 세었다는 뜻이어서, 그 뒤의 한 번이 확인이 된다.
 */
export const enlargedAndShowing = (now: Shown, needed: number) =>
  unseenView(now, needed) === 'partial' && stillShowing(now);

/**
 * 지금 보는 상태에 맞는 물음의 말. 물음이 열린 채로 보는 상태가 바뀌면 이것으로 바꾼다.
 * open: 지금 띄운 물음 (없으면 null). 일부만 본다는 물음은 그대로 일부를 보는 동안 원본을 더 받아도 그대로다.
 * askedAgo: 기다리는 원본을 청한 지 얼마나 되었는가 (ms). 기다리는 원본이 없으면 null
 */
export function sentenceFor(
  open: Asked | null,
  now: { view: UnseenView; enlargedAndShowing: boolean; askedAgo: number | null },
): Asked {
  const showing =
    now.view === 'waiting' || (now.enlargedAndShowing && open !== null && open !== 'partial');
  if (!showing) return now.view;
  if (now.askedAgo !== null) return now.askedAgo >= REREAD_LIMIT_MS ? 'late' : 'waiting';
  return open === 'uncounted' ? 'uncounted' : 'waiting';
}

/** 필요한 배율로 실제로 본 자리가 있어야 한다. 앞 사진에서 이어진 확대 배율은 세지 않는다. */
function useSeenAtScale(photoId: string | undefined, ready: boolean, scale: number) {
  const stage = useRef<StageHandle>(null);
  const [seenId, setSeenId] = useState<string>();
  const opened = useRef<number | null>(null);
  const read = useCallback(() => stage.current?.values(scale), [scale]);
  const shownNow = () => {
    const now = read();
    return now && { ...now, nothingSharper: stage.current?.nothingSharper() ?? false };
  };
  const note = useCallback(() => {
    const now = read();
    if (!ready || !photoId || !now) return false;
    // 열린 채로 일부만 보았으면 그 사진에서 다시 확대하거나 전체가 들어온 때부터 센다.
    if (opened.current !== null) {
      if ((now.scaleBrowserPixels ?? 0) < scale) {
        // 처음과 배율이 달라졌다. 다시 확대하기 전에는 처음에 보인 일부를 세지 않는다.
        opened.current = 0;
        return false;
      }
      if (now.enlarged && now.scaleBrowserPixels === opened.current) return false;
      opened.current = null;
    }
    const seen =
      now.originalNotSeen === null &&
      now.shareSeenAtAskedScale !== null &&
      now.shareSeenAtAskedScale.share > 0;
    setSeenId(seen ? photoId : undefined);
    return seen;
  }, [photoId, read, ready, scale]);
  useEffect(() => {
    setSeenId(undefined);
    if (!ready) return;
    let live = true;
    queueMicrotask(() => {
      if (!live) return;
      const now = read();
      opened.current =
        now?.enlarged && (now.scaleBrowserPixels ?? 0) >= scale ? now.scaleBrowserPixels : null;
      note();
    });
    return () => {
      live = false;
    };
  }, [note, read, ready, scale]);
  return {
    stageProps: { stageRef: stage, onValues: note, needed: { scale } },
    seen: ready && seenId !== undefined && seenId === photoId,
    seenNow: note,
    percent: () => {
      const scale = read()?.scaleBrowserPixels;
      return scale == null ? null : viewer.zoomValue(Math.floor(scale * 100 + 1e-3) / 100);
    },
    unseenNow: (): UnseenView => {
      const now = shownNow();
      return now ? unseenView(now, scale) : 'waiting';
    },
    enlargedAndShowing: () => {
      const now = shownNow();
      return Boolean(now && enlargedAndShowing(now, scale));
    },
    originalAskedAt: () => stage.current?.originalAskedAt() ?? null,
    // 빠르게 줄였다가 같은 배율로 돌아오면 확대 화면이 같은 값을 다시 알리지 않는다.
    // 단추로 바꾼 직후에도 화면의 실제 배율과 원본을 본 면적을 읽는다.
    toScale: () => {
      if (stage.current?.goTo(scale)) note();
    },
    toFit: () => {
      stage.current?.fit();
      note();
    },
  };
}

/** 이 동작이 물음에 대한 답인가: 물은 동작의 키나 포인터를 뗀 뒤에, 읽을 시간이 지나 따로 누른 것만 답이다. */
export const answers = (act: PersonAct, asked: { by: PersonAct; shownAt: number | null }) =>
  act !== asked.by &&
  asked.by.released &&
  asked.shownAt !== null &&
  act.at - asked.shownAt >= QUESTION_READ_MS;

/**
 * 줄여 본 사진을 불량 없음으로 확인할 때 한 번 더 묻는다. 확인하는 단추와 키는 저장하기 직전에 `pass()`를 부르고,
 * true일 때만 저장한다. false이면 `notice`가 이유와 `필요한 배율로 보기`를 보인다. 같은 사진에서 사람이 따로 다시 누르면
 * true다: 누르고 있는 키의 되풀이, 두 번 클릭의 둘째 클릭, 물음을 읽기 전의 누름은 답이 아니다(`answers`).
 * 화면이 사진을 아직 다 표시하지 못한 것(`waiting`)이면 그렇다고만 말하고 다시 눌러도 false다. 한도가 지나도 본 것으로
 * 세지 못하면 무엇을 확인하지 못했는지 말하고, 그 말을 읽은 뒤의 누름은 받는다. 끝내 확인할 수 없는 사진은 없다.
 */
export function useReducedPhoto(options: {
  projectId: string;
  photoId: string | undefined;
  ready: boolean;
}) {
  const { projectId, photoId, ready } = options;
  const { data } = useSmallestDefect(projectId);
  const needed = neededScale(data?.pixels ?? null) ?? 1;
  // 이름표에서 잰 크기는 지금 붙이는 이름표가 정한다. 큰 불량만 표시된 동안 줄여 보게 두면 놓친 작은 불량이 끝내
  // 재지지 않는다. 그래서 담당자가 찾아야 하는 크기를 정했을 때만 100%보다 줄여도 되고, 잰 크기는 배율을 높이기만 한다.
  const scale = data?.stated == null ? Math.max(1, needed) : needed;
  const target = viewer.zoomValue(scale);
  const view = useSeenAtScale(photoId, ready, scale);
  const [asked, setAsked] = useState<{ id: string; percent: string; view: Asked } | null>(null);
  const question = useRef<{
    id: string;
    by: PersonAct;
    shownAt: number | null;
    view: Asked;
    /** `waiting`이 된 때. 화면이 원본을 청한 때를 알면 한도는 그때부터 센다. */
    since: number;
    /** 말에 적힌 배율 */
    percent: string;
  } | null>(null);
  const percentNow = () => view.percent() ?? viewer.zoomFit;
  const sentenceNow = (open: Asked | null): Asked => {
    const since = view.originalAskedAt();
    return sentenceFor(open, {
      view: view.unseenNow(),
      enlargedAndShowing: view.enlargedAndShowing(),
      askedAgo: since === null ? null : performance.now() - since,
    });
  };
  /** 물음을 지우지 않고 말을 바꾼다. 바뀐 말을 읽을 시간은 새로 센다. */
  const turn = (to: Asked, percent = percentNow()) => {
    const open = question.current;
    if (!open) return;
    question.current = {
      ...open,
      view: to,
      shownAt: null,
      percent,
      since: to === 'waiting' && open.view !== 'waiting' ? performance.now() : open.since,
    };
    setAsked({ id: open.id, percent, view: to });
  };
  /** 열린 물음은 늘 지금 보는 상태를 말한다. 상태나 말하는 배율이 달라졌으면 새로 묻는 것과 같다. */
  const follow = () => {
    const open = question.current;
    if (!open || open.id !== photoId) return;
    const to = sentenceNow(open.view);
    const percent = percentNow();
    if (to !== open.view || (to === 'reduced' && percent !== open.percent)) turn(to, percent);
  };
  useEffect(() => {
    question.current = null;
    setAsked(null);
  }, [photoId, scale]);
  const shown = Boolean(asked && asked.id === photoId && !view.seen);
  const partial = asked?.view === 'partial';
  // 본 것으로 세면 물음은 끝난다. 남겨 두면 나중에 다시 나왔을 때 읽지 않은 물음을 읽은 것으로 센다.
  useEffect(() => {
    if (!view.seen) return;
    question.current = null;
    setAsked(null);
  }, [view.seen]);
  useEffect(() => {
    if (shown && question.current) question.current.shownAt ??= performance.now();
  }, [shown, asked]);
  const waiting = shown && asked?.view === 'waiting';
  const { originalAskedAt } = view;
  const expire = useRef(() => {});
  expire.current = () => {
    if (view.seenNow()) return;
    follow();
    if (question.current?.view === 'waiting')
      turn(originalAskedAt() === null ? 'uncounted' : 'late');
  };
  // 다 표시하기를 한도까지만 기다린다. 창이 보이지 않는 동안에는 세지 않으므로 한도도 없다.
  useEffect(() => {
    if (!waiting) return;
    let timer = 0;
    const wait = () => {
      window.clearTimeout(timer);
      const open = question.current;
      if (document.hidden || open?.view !== 'waiting') return;
      const left = (originalAskedAt() ?? open.since) + REREAD_LIMIT_MS - performance.now();
      if (left > 0) timer = window.setTimeout(wait, left);
      else expire.current();
    };
    const onVisible = () => {
      // 다시 보인 때부터 새로 센다. 원본을 청한 때를 알면 그대로 그때부터다.
      if (!document.hidden && question.current) question.current.since = performance.now();
      wait();
    };
    wait();
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [waiting]); // eslint-disable-line react-hooks/exhaustive-deps
  const says: Record<Asked, () => string> = {
    reduced: () => M.reduced(asked?.percent ?? '', target),
    partial: () => M.partial,
    waiting: () => M.notShownYet,
    late: () => M.originalLate,
    uncounted: () => M.notCounted,
    lost: () => M.originalLost,
    coarse: () => M.nothingSharper,
    unsized: () => M.sizeUnknown,
  };
  return {
    stageProps: {
      ...view.stageProps,
      onValues: () => {
        if (!view.seenNow()) follow();
      },
    },
    pass: (): boolean => {
      if (!photoId) return false;
      if (view.seenNow()) return true;
      follow();
      const act = personAct();
      const before = question.current;
      if (before?.id === photoId) return before.view !== 'waiting' && answers(act, before);
      const unseen = sentenceNow(null);
      const percent = percentNow();
      question.current = {
        id: photoId,
        by: act,
        shownAt: null,
        view: unseen,
        since: act.at,
        percent,
      };
      setAsked({ id: photoId, percent, view: unseen });
      return false;
    },
    notice:
      asked && shown ? (
        <div className={`reduced-photo${partial ? ' beside-map' : ''}`} role="alert">
          <p>{says[asked.view]()}</p>
          {(partial || asked.view === 'reduced') && (
            <Button
              size="sm"
              onClick={() => {
                if (partial) view.toFit();
                else view.toScale();
                follow();
              }}
            >
              {partial ? M.toWhole : M.toScale(target)}
            </Button>
          )}
        </div>
      ) : null,
  };
}

/** 누름을 왜 세지 않는가: 이미 한 장을 확인한 동작인지(`used`), 사진이 나온 뒤 볼 시간이 지나기 전에 시작했는지(`early`) */
export function refusal(
  act: PersonAct,
  shown: { id: string; since: number } | null,
  spent: { by: PersonAct; id: string } | null,
): 'used' | 'early' | null {
  // 저장하는 동안 같은 사진에 이어진 누름이다. 이미 센 동작이라 알릴 것이 없다.
  if (spent?.by === act && spent.id === shown?.id) return 'used';
  if (spent?.by === act || !shown || act.at < shown.since + MIN_DWELL_MS) return 'early';
  return null;
}

/**
 * 한 동작은 한 사진만 확인하고, 사진이 화면에 나온 지 `MIN_DWELL_MS`가 지난 뒤에 시작한 동작만 센다. 확인하면 다음
 * 사진이 열리므로, 두 번 클릭의 둘째 클릭이나 앞 사진에서 누르기 시작한 키가 보지 않은 사진을 확인할 수 있다. 확인하는
 * 단추와 키는 먼저 `refused()`를 물어 true면 아무것도 하지 않고(이유는 여기서 한 번 알린다), 저장하기 직전에
 * `spend()`를 부른다. 같은 사진의 박스나 영역이 다른 사람의 것으로 바뀌었으면 `changed()`를 불러 그것이 나온 때부터 다시 센다.
 */
export function useOneConfirmPerAct({
  photoId,
  ready,
  marks,
  say,
}: {
  photoId: string | undefined;
  /** 이 사진이 화면에 나왔다. 받지 못했거나 보조 도구가 대신 떠 있는 동안은 나온 것이 아니다. */
  ready: boolean;
  /** 이 편집기가 확인하는 것 (바뀌었다고 말할 때의 이름) */
  marks: keyof typeof M.marksTooSoon;
  say: (message: string) => void;
}) {
  const shown = useRef<{ id: string; since: number; renewed?: boolean } | null>(null);
  const spent = useRef<{ by: PersonAct; id: string } | null>(null);
  const said = useRef<{ by: PersonAct; press: number } | null>(null);
  useLayoutEffect(() => {
    // 분류와 제안은 첫 누름을 바로 받되, 열린 채로 바뀐 표시만 다시 본다.
    shown.current =
      (marks === 'label' || marks === 'suggestion') && photoId
        ? { id: photoId, since: -Infinity }
        : null;
  }, [photoId, marks]);
  // 사진을 바꾼 첫 그리기에서는 ready가 앞 사진의 것일 수 있다. 화면이 그려질 때까지 그대로인 때부터 세고, 같은 사진을
  // 보는 동안 다시 읽어도 처음 나온 때를 지킨다.
  useEffect(() => {
    if (!ready || !photoId) return;
    const frame = requestAnimationFrame(() => {
      shown.current ??= { id: photoId, since: performance.now() };
    });
    return () => cancelAnimationFrame(frame);
  }, [photoId, ready]);
  const changed = useCallback((id: string) => {
    if (shown.current?.id !== id) return;
    const now = { id, since: Infinity, renewed: true };
    shown.current = now;
    // 다시 읽은 것은 다음 그리기에 나온다. 그 그리기가 화면에 나온 때부터 센다.
    requestAnimationFrame(() =>
      requestAnimationFrame(() => {
        now.since = performance.now();
      }),
    );
  }, []);
  return {
    refused: (): boolean => {
      const act = personAct();
      const reason = refusal(act, shown.current, spent.current);
      // 누르고 있는 키는 click을 되풀이한다. 한 번 누른 것은 한 번만 알린다.
      if (reason === 'early' && !(said.current?.by === act && said.current.press === act.presses)) {
        said.current = { by: act, press: act.presses };
        say(shown.current?.renewed ? M.marksTooSoon[marks] : M.tooSoon);
      }
      return reason !== null;
    },
    spend: () => {
      if (photoId) spent.current = { by: personAct(), id: photoId };
    },
    changed,
  };
}
