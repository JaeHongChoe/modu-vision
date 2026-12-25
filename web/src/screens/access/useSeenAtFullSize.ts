import { useEffect, useState, type RefObject } from 'react';

/**
 * 보았다고 치는 가장 짧은 시간 (ms). 줄여 본 사진의 안내를 읽을 틈과, 지울 표시 하나를 보이는 시간이 같다.
 * 이보다 빨리 이어 누른 것은 따로 한 누르기로 치지 않는다.
 */
export const READ_FIRST = 700;

/**
 * 모니터 픽셀로 센 배율. 브라우저를 줄인 화면의 100%는 곱하면 0.9999…가 될 수 있어(0.9 × 1/0.9) 1로 본다.
 * 브라우저가 확대된 만큼은 더 쳐주지 않는다.
 */
export const shownScale = (zoom: number, pixelRatio: number) => {
  const scale = zoom * Math.min(1, pixelRatio || 1);
  return scale >= 1 - 1e-4 ? Math.max(1, scale) : scale;
};

/**
 * 사진 보기(ZoomStage)의 지금 배율과, 연 뒤로 원본 픽셀을 100% 이상으로 본 적이 있는지.
 * ZoomStage는 배율을 브라우저 픽셀로 센 `data-zoom`으로 알리고, 원본 해상도 사진을 다 받으면 그 그림에 `ready`를 붙인다.
 * 브라우저를 100%보다 줄이면 모니터의 픽셀은 그보다 적으므로 그만큼 낮춘 배율로 본다. 반대로 더 쳐주지는 않는다.
 * 원본을 따로 받는 사진(needsDetail)은 원본을 받기 전에는 확대해도 줄인 사진이므로 본 것으로 치지 않는다.
 */
export function useSeenAtFullSize(
  ref: RefObject<HTMLElement>,
  needsDetail: boolean,
  /** 묻는 사진이 화면에 보이는 동안만 본다. 같은 화면의 다른 사진을 본 것으로 치지 않는다 */
  active = true,
) {
  const [scale, setScale] = useState(0);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || !active) return;
    const read = () => {
      const zoom = Number(el.querySelector<HTMLElement>('.zs-viewport')?.dataset.zoom ?? 0);
      if (!zoom) return;
      const counted = shownScale(zoom, window.devicePixelRatio);
      setScale(counted);
      const photo = el.querySelector<HTMLImageElement>('.zs-photo');
      const drawn = needsDetail
        ? el.querySelector('.zs-detail.ready') !== null
        : Boolean(photo?.complete && photo.naturalWidth);
      if (counted >= 1 && drawn) setSeen(true);
    };
    read();
    const watch = new MutationObserver(read);
    watch.observe(el, {
      subtree: true,
      childList: true,
      attributes: true,
      attributeFilter: ['data-zoom', 'class'],
    });
    el.addEventListener('load', read, true);
    // 브라우저의 확대·축소를 바꾸면 창의 크기가 바뀐다
    window.addEventListener('resize', read);
    return () => {
      window.removeEventListener('resize', read);
      watch.disconnect();
      el.removeEventListener('load', read, true);
    };
  }, [ref, needsDetail, active]);
  /** 도구 막대의 100%와 같은 키를 눌러 가운데를 100%로 보이고, 방향키로 옮길 수 있게 초점을 둔다 */
  const showActual = () => {
    window.dispatchEvent(
      new KeyboardEvent('keydown', { key: '0', code: 'Digit0', shiftKey: true, cancelable: true }),
    );
    ref.current?.querySelector<HTMLElement>('.zs-viewport')?.focus({ preventScroll: true });
  };
  return { scale, seen, showActual };
}

/** 줄여 본 사진이면 첫 번째 누르기에는 알리기만 하고, 안내를 읽은 뒤 한 번 더 누르면 보낸다. */
export function useSecondPress(unseen: boolean) {
  const [warnedAt, setWarnedAt] = useState<number | null>(null);
  useEffect(() => {
    if (!unseen) setWarnedAt(null);
  }, [unseen]);
  return {
    warned: unseen && warnedAt !== null,
    press: (send: () => void) => {
      if (!unseen) return send();
      if (warnedAt === null) return setWarnedAt(performance.now());
      if (performance.now() - warnedAt >= READ_FIRST) send();
    },
  };
}
