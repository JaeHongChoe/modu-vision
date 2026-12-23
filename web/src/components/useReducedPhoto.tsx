import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';
import { viewer } from '../messages.viewer';
import { labelEdit as M } from '../messages.labeledit';
import { Button } from './Button';

/** 도구 막대가 100%로 적는 배율부터 100%로 본 것이다 (99.6%도 막대에는 100%로 보인다). */
const isFull = (scale: number) => Math.round(scale * 100) >= 100;

/**
 * 사진을 100% 이상으로 본 적이 있는지 센다. root 안의 사진 보기(ZoomStage)가 `data-zoom`에 적는 배율을 읽으므로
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
  const read = useCallback(() => {
    const zoom = root.current?.querySelector<HTMLElement>('.zs-viewport[data-zoom]')?.dataset.zoom;
    return zoom === undefined ? null : Number(zoom);
  }, [root]);
  const note = useCallback(() => {
    const scale = read();
    if (!photoId || scale === null || !isFull(scale)) return;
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
    queueMicrotask(() => live && note());
    const observer = new MutationObserver(note);
    observer.observe(el, { attributes: true, attributeFilter: ['data-zoom'], subtree: true });
    return () => {
      live = false;
      observer.disconnect();
    };
  }, [ready, note, root]);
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
    /** 도구 막대의 100% 단추와 같은 키(Shift+0)를 사진 보기에 보낸다 */
    toFull: () =>
      root.current?.querySelector<HTMLElement>('.zs-viewport[data-zoom]')?.dispatchEvent(
        new KeyboardEvent('keydown', {
          key: ')',
          code: 'Digit0',
          shiftKey: true,
          bubbles: true,
          cancelable: true,
        }),
      ),
  };
}

/**
 * 줄여 본 사진을 불량 없음으로 확인할 때 한 번 더 묻는다. 확인하는 단추와 키는 저장하기 직전에 `pass()`를 부르고,
 * true일 때만 저장한다. false이면 `notice`가 이유와 `100%로 보기`를 보이고, 같은 사진에서 다시 부르면 true다.
 */
export function useReducedPhoto(options: Parameters<typeof useSeenAtFull>[0]) {
  const { photoId } = options;
  const view = useSeenAtFull(options);
  const [asked, setAsked] = useState<{ id: string; percent: string } | null>(null);
  const askedRef = useRef<string | undefined>(undefined);
  useEffect(() => {
    askedRef.current = undefined;
    setAsked(null);
  }, [photoId]);
  return {
    pass: (): boolean => {
      if (!photoId) return false;
      if (view.seenNow() || askedRef.current === photoId) return true;
      askedRef.current = photoId;
      setAsked({ id: photoId, percent: view.percent() ?? viewer.zoomFit });
      return false;
    },
    notice:
      asked && asked.id === photoId && !view.seen ? (
        <div className="reduced-photo" role="alert">
          <p>{M.reduced(asked.percent)}</p>
          <Button size="sm" onClick={view.toFull}>
            {M.toFull}
          </Button>
        </div>
      ) : null,
  };
}
