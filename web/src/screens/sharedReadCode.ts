import { createContext } from 'react';

/** 같은 연결 오류의 재시도를 상위 화면 한 곳에서 맡은 경우에만 사용한다. */
export const SharedReadCode = createContext<((error: unknown) => boolean) | null>(null);
