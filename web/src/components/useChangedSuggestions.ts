import { useLayoutEffect, useRef } from 'react';
import { useOneConfirmPerAct } from './useReducedPhoto';

/** 처음 청한 제안은 바로 채택할 수 있다. 같은 사진에 떠 있던 제안이 다시 읽은 것으로 바뀌면 먼저 살펴본다. */
export function useChangedSuggestions(
  photoId: string | undefined,
  marks: string | undefined,
  say: (text: string) => void,
) {
  const shown = useRef<{ id: string; marks: string } | null>(null);
  const { changed, refused } = useOneConfirmPerAct({
    photoId,
    ready: false,
    marks: 'suggestion',
    say,
  });
  useLayoutEffect(() => {
    if (shown.current?.id !== photoId) shown.current = null;
    if (!photoId || marks === undefined) return;
    const before = shown.current;
    shown.current = { id: photoId, marks };
    if (before?.marks && marks && before.marks !== marks) changed(photoId);
  }, [photoId, marks, changed]);
  return {
    refused,
    // 이 화면에서 채택하거나 거둔 뒤 남을 제안. 다른 사진에서 늦게 도착한 답은 무시한다.
    expectLocal: (next: string) => {
      if (shown.current && shown.current.id === photoId) shown.current.marks = next;
    },
  };
}
