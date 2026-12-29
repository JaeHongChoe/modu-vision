import { useEffect, useRef, useSyncExternalStore } from 'react';
import { useLocation } from 'react-router-dom';

/** 박스·영역 편집기가 지금 연 사진. 편집기 밖의 막대(맡은 확인)가 그 사진의 일인지 안다. */
let opened: string | null = null;
const listeners = new Set<() => void>();
const set = (id: string | null) => {
  opened = id;
  listeners.forEach((fn) => fn());
};

export const useOpenPhoto = () =>
  useSyncExternalStore(
    (fn) => {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    () => opened,
  );

/** 편집기: 연 사진을 알리고, 이 화면에 있는 채로 다른 사진을 열라는 이동(다음 대기 사진)을 따른다. */
export function useEditorPhoto(photoId: string | undefined, open: (id: string) => void) {
  useEffect(() => {
    set(photoId ?? null);
    return () => set(null);
  }, [photoId]);
  const { key, state } = useLocation();
  const followed = useRef(key);
  const openRef = useRef(open);
  openRef.current = open;
  useEffect(() => {
    if (followed.current === key) return;
    followed.current = key;
    const requested = (state as { photoId?: string } | null)?.photoId;
    if (requested) openRef.current(requested);
  }, [key, state]);
}
