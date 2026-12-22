import { useLayoutEffect, useRef, useState, type RefObject } from 'react';
import type { StagePx } from '../../domain/boxEdit';

/** 화면에 그려진 사진(편집 무대)의 크기. 키보드 이동을 화면 픽셀로 맞추고 이름표 위치를 정할 때 쓴다. */
export function useStageSize(ref: RefObject<HTMLElement>): {
  size: StagePx | null;
  read: () => StagePx | null;
} {
  const [size, setSize] = useState<StagePx | null>(null);
  const last = useRef<StagePx | null>(null);
  const observed = useRef<{ el: HTMLElement; ro: ResizeObserver } | null>(null);
  // 무대 요소가 바뀔 때만 다시 관찰한다 (끄는 동안의 다시 그리기마다 만들지 않는다).
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || observed.current?.el === el) return;
    observed.current?.ro.disconnect();
    const measure = () => {
      const r = el.getBoundingClientRect();
      const next = { width: r.width, height: r.height };
      if (last.current?.width !== next.width || last.current?.height !== next.height) {
        last.current = next;
        setSize(next);
      }
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    observed.current = { el, ro };
  });
  useLayoutEffect(() => () => observed.current?.ro.disconnect(), []);
  const read = () => {
    const el = ref.current;
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return r.width > 0 ? { width: r.width, height: r.height } : null;
  };
  return { size, read };
}
