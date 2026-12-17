import { createContext } from 'react';

/** 배정 사진을 크게 보는 동안 같은 확인란을 창 안으로 옮기되 입력한 의견은 보존한다. */
export type ExpertHost = { node: HTMLDivElement; ready: boolean };
export const ExpertSlot = createContext<{
  kind: 'expert' | 'photo';
  photoId: string;
  attach: (host: ExpertHost | null) => void;
} | null>(null);
