import { useSyncExternalStore } from 'react';

/** 좁은 화면(기본 720px 이하)인지. 표를 카드로 바꾸는 화면이 쓴다. */
export const useNarrow = (maxWidth = 720): boolean => useMedia(`(max-width: ${maxWidth}px)`);

/** 화면이 이 조건에 맞는가. matchMedia가 없으면 맞지 않는 것으로 본다. */
export function useMedia(query: string): boolean {
  return useSyncExternalStore(
    (notify) => {
      if (typeof window === 'undefined' || !window.matchMedia) return () => {};
      const list = window.matchMedia(query);
      list.addEventListener('change', notify);
      return () => list.removeEventListener('change', notify);
    },
    () =>
      typeof window !== 'undefined' && window.matchMedia ? window.matchMedia(query).matches : false,
    () => false,
  );
}
