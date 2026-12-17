import { useState } from 'react';

export type CompareMode = 'side' | 'slider' | 'toggle';

/** 다음 사진을 불러오는 중에는 이전 이미지를 지우고 보는 방법만 유지한다. */
export function useComparePreferences() {
  const [mode, setMode] = useState<CompareMode>('side');
  const [cut, setCut] = useState(50);
  const [showOriginal, setShowOriginal] = useState(false);
  const [large, setLarge] = useState(false);
  return { mode, setMode, cut, setCut, showOriginal, setShowOriginal, large, setLarge };
}
