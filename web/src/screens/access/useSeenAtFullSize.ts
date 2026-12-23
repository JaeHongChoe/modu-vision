import { useEffect, useState, type RefObject } from 'react';

/**
 * 사진 보기(ZoomStage)의 지금 배율과, 연 뒤로 원본 픽셀을 100% 이상으로 본 적이 있는지.
 * ZoomStage는 배율을 `data-zoom`으로 알리고, 원본 해상도 사진을 다 받으면 그 그림에 `ready`를 붙인다.
 * 원본을 따로 받는 사진(needsDetail)은 원본을 받기 전에는 확대해도 줄인 사진이므로 본 것으로 치지 않는다.
 */
export function useSeenAtFullSize(ref: RefObject<HTMLElement>, needsDetail: boolean) {
  const [scale, setScale] = useState(0);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const read = () => {
      const zoom = Number(el.querySelector<HTMLElement>('.zs-viewport')?.dataset.zoom ?? 0);
      if (!zoom) return;
      setScale(zoom);
      const photo = el.querySelector<HTMLImageElement>('.zs-photo');
      const drawn = needsDetail
        ? el.querySelector('.zs-detail.ready') !== null
        : Boolean(photo?.complete && photo.naturalWidth);
      if (zoom >= 1 && drawn) setSeen(true);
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
    return () => {
      watch.disconnect();
      el.removeEventListener('load', read, true);
    };
  }, [ref, needsDetail]);
  /** 도구 막대의 100%와 같은 키를 눌러 가운데를 100%로 보이고, 방향키로 옮길 수 있게 초점을 둔다 */
  const showActual = () => {
    window.dispatchEvent(
      new KeyboardEvent('keydown', { key: '0', code: 'Digit0', shiftKey: true, cancelable: true }),
    );
    ref.current?.querySelector<HTMLElement>('.zs-viewport')?.focus({ preventScroll: true });
  };
  return { scale, seen, showActual };
}
