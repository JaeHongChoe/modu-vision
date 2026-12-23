import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';
import { viewer } from '../messages.viewer';
import { labelEdit as M } from '../messages.labeledit';
import { Button } from './Button';
import { personAct, type PersonAct } from './personAct';

/**
 * 줄여 본 사진의 물음이 화면에 나온 뒤 이만큼 지나야 답으로 받는다. 물음이 나온 것을 알아보고 읽기 시작하는 시간이며,
 * 두 번 클릭(보통 0.5초)보다 길다. 그보다 이른 누름은 물음을 그대로 두고 아무것도 하지 않는다.
 */
export const QUESTION_READ_MS = 1000;

/** 도구 막대가 100%로 적는 배율부터 100%로 본 것이다 (99.6%도 막대에는 100%로 보인다). */
const isFull = (scale: number) => Math.round(scale * 100) >= 100;

/**
 * 사진을 100% 이상으로 본 적이 있는지 센다. 앞 사진에서 이어진 배율로 열려 일부만 보이면 그 배율은 세지 않는다: 이
 * 사진에서 배율을 바꿔야 센다. root 안의 사진 보기(ZoomStage)가 `data-zoom`에 적는 배율을 읽으므로
 * ZoomStage를 바꾸지 않고 쓴다. 다른 사진을 열면 처음부터 다시 센다.
 */
export function useSeenAtFull({
  root,
  photoId,
  ready,
}: {
  root: RefObject<HTMLElement | null>;
  photoId: string | undefined;
  /** 이 사진이 화면에 나왔다. 불러오는 동안의 배율은 앞 사진의 것일 수 있어 세지 않는다. */
  ready: boolean;
}) {
  const [seenId, setSeenId] = useState<string>();
  const seenRef = useRef<string | undefined>(undefined);
  /** 사진이 열렸을 때 일부만 보이던 배율 */
  const opened = useRef<number | null>(null);
  const viewport = useCallback(
    () => root.current?.querySelector<HTMLElement>('.zs-viewport[data-zoom]') ?? null,
    [root],
  );
  const read = useCallback(() => {
    const zoom = viewport()?.dataset.zoom;
    return zoom === undefined ? null : Number(zoom);
  }, [viewport]);
  const partial = useCallback(() => {
    const frame = viewport()?.getBoundingClientRect();
    const photo = viewport()?.querySelector('.zs-content')?.getBoundingClientRect();
    return Boolean(
      frame && photo && (photo.width > frame.width + 1 || photo.height > frame.height + 1),
    );
  }, [viewport]);
  const note = useCallback(() => {
    const scale = read();
    if (!photoId || scale === null || scale === opened.current) return;
    opened.current = null;
    if (!isFull(scale)) return;
    seenRef.current = photoId;
    setSeenId(photoId);
  }, [read, photoId]);
  // 다른 사진을 보고 돌아오면 다시 센다.
  useEffect(() => {
    seenRef.current = undefined;
    setSeenId(undefined);
  }, [photoId]);
  useEffect(() => {
    const el = root.current;
    if (!ready || !el) return;
    let live = true;
    // 사진이 준비된 그리기에서는 맞춤 배율이 아직 적히지 않았을 수 있다. 그 그리기가 끝난 뒤에 읽는다.
    queueMicrotask(() => {
      if (!live) return;
      opened.current = partial() ? read() : null;
      note();
    });
    const observer = new MutationObserver(note);
    observer.observe(el, { attributes: true, attributeFilter: ['data-zoom'], subtree: true });
    return () => {
      live = false;
      observer.disconnect();
    };
  }, [ready, note, root, partial, read]);
  /** 도구 막대의 단추와 같은 키를 사진 보기에 보낸다 */
  const press = (key: string, shiftKey: boolean) =>
    viewport()?.dispatchEvent(
      new KeyboardEvent('keydown', {
        key,
        code: 'Digit0',
        shiftKey,
        bubbles: true,
        cancelable: true,
      }),
    );
  return {
    seen: seenId !== undefined && seenId === photoId,
    /** 지금 보는 배율까지 넣어 답한다 (누른 순간의 판단에 쓴다) */
    seenNow: () => {
      if (ready) note();
      return seenRef.current !== undefined && seenRef.current === photoId;
    },
    /** 도구 막대와 같은 표기의 지금 배율 */
    percent: () => {
      const scale = read();
      return scale === null ? null : viewer.zoomValue(scale);
    },
    /** 100% 이상이지만 이 사진에서 고른 배율이 아니고 사진의 일부만 보인다 */
    partialNow: () => {
      const scale = read();
      return scale !== null && isFull(scale) && partial();
    },
    toFull: () => press(')', true),
    toFit: () => press('0', false),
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
 * true일 때만 저장한다. false이면 `notice`가 이유와 `100%로 보기`를 보인다. 같은 사진에서 사람이 따로 다시 누르면
 * true다: 누르고 있는 키의 되풀이, 두 번 클릭의 둘째 클릭, 물음을 읽기 전의 누름은 답이 아니다(`answers`).
 */
export function useReducedPhoto(options: Parameters<typeof useSeenAtFull>[0]) {
  const { photoId } = options;
  const view = useSeenAtFull(options);
  const [asked, setAsked] = useState<{ id: string; percent: string; partial: boolean } | null>(
    null,
  );
  const question = useRef<{ id: string; by: PersonAct; shownAt: number | null } | null>(null);
  useEffect(() => {
    question.current = null;
    setAsked(null);
  }, [photoId]);
  const shown = Boolean(asked && asked.id === photoId && !view.seen);
  useEffect(() => {
    if (shown && question.current) question.current.shownAt ??= performance.now();
  }, [shown, asked]);
  return {
    pass: (): boolean => {
      if (!photoId) return false;
      if (view.seenNow()) return true;
      const act = personAct();
      const before = question.current;
      if (before?.id === photoId) return answers(act, before);
      question.current = { id: photoId, by: act, shownAt: null };
      setAsked({
        id: photoId,
        percent: view.percent() ?? viewer.zoomFit,
        partial: view.partialNow(),
      });
      return false;
    },
    notice:
      asked && shown ? (
        <div className={`reduced-photo${asked.partial ? ' beside-map' : ''}`} role="alert">
          <p>{asked.partial ? M.partial : M.reduced(asked.percent)}</p>
          <Button
            size="sm"
            onClick={() => {
              if (!asked.partial) return view.toFull();
              // 사진 전체를 보게 되면 물음은 끝난다. 다시 누르면 그때의 배율로 묻는다.
              view.toFit();
              question.current = null;
              setAsked(null);
            }}
          >
            {asked.partial ? M.toWhole : M.toFull}
          </Button>
        </div>
      ) : null,
  };
}

/**
 * 한 동작은 한 사진만 확인한다. 확인하면 다음 사진이 열리므로, 두 번 클릭의 둘째 클릭이나 누르고 있는 키가 그 사진까지
 * 확인할 수 있다. 확인하는 단추와 키는 먼저 `spent()`를 물어 true면 아무것도 하지 않고, 저장하기 직전에 `spend()`를 부른다.
 */
export function useOneConfirmPerAct() {
  const used = useRef<PersonAct | null>(null);
  return {
    spent: () => used.current === personAct(),
    spend: () => {
      used.current = personAct();
    },
  };
}
